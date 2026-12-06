# -*- coding: utf-8 -*-
"""기사 원고로 16:9 구간 찾기 (v1.4.0)

방송 리포트 원고(기사) 4개를 넣으면, 각 기사의 **첫 문장**과 **마지막 문장**을
영상 음성(Whisper 인식 결과)과 대조해 시작·끝 시각을 찾아 줍니다.

  · parse_articles   : .txt 글 → 기사 목록 (--- / === / *** 로 구분, 없으면 빈 줄 2개)
  · split_slots      : 기사 목록 → 구간 1~4 칸 (제목 = 첫 줄)
  · normalize        : 비교용 글자 (공백·문장부호 제거)
  · find_phrase      : 한 문장이 영상 어디에서 말해졌는지 (단어 시각까지)
  · match_articles   : 기사 4개 → [(번호, 시작, 끝, 점수, 제목)]

표준 라이브러리만 씁니다 (difflib).
"""
from __future__ import annotations

import difflib
import re

import article_match as am

# 비교할 때 지우는 글자 — 띄어쓰기·문장부호·따옴표
_DROP = re.compile(r"[\s\.\,\!\?\;:\(\)\[\]\{\}<>\"'`~…·、。！？‘’“”「」『』<>《》\-–—/\\|]+")
_SENT_END = re.compile(r"[\.\!\?。！？](?=\s|$)")
# 마지막 문장을 고를 때 쓰는 흔한 끝맺음
_ENDING = re.compile(r"(습니다|입니다|했습니다|했습니다|됩니다|있습니다|없습니다|밝혔습니다|"
                     r"전했습니다|말했습니다|보도했습니다|기자입니다|기잡니다)[\.\!\?。]?\s*$")

MAX_PROMPT_CHARS = 700          # Whisper initial_prompt 길이 (토큰 한도가 있어 짧게)
MIN_RATIO = 0.5                # 문장이 이만큼은 맞아야 '찾았다'로 봄


def split_articles(text):
    """글 한 덩어리 → 기사 목록. 구분선(---, ===, ***, ###) 또는 빈 줄 2개로 나눕니다."""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    parts = re.split(r"(?m)^\s*(?:-{3,}|={3,}|\*{3,}|#{3,})\s*$", raw)
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) <= 1:
        # 구분선이 없으면 빈 줄 2개(문단 띄어쓰기)로 나눠 봅니다
        parts = [p.strip() for p in re.split(r"\n\s*\n\s*\n+", raw) if p.strip()]
    return parts


def article_lines(text):
    """기사 글 → (제목, 본문) — 첫 줄이 제목, 나머지가 본문 (제목이 없으면 빈 값)"""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return "", ""
    if len(lines) == 1:
        return "", lines[0]
    return lines[0], "\n".join(lines[1:])


def article_title(text):
    """제목 — 첫 줄. 대괄호 머리표([단독]·[속보])는 그대로 둡니다."""
    title, _ = article_lines(text)
    if title:
        return title[:100]
    body = str(text or "").strip().splitlines()
    return (body[0][:100] if body else "")


def sentences(text):
    """글 → 문장 목록 (문장부호·줄바꿈으로 나누고, 아주 짧은 조각은 붙임)"""
    body = " ".join(str(text or "").split())
    out, cur = [], ""
    for ch in body:
        cur += ch
        if ch in ".!?。！？" and len(cur.strip()) > 1:
            out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    # 문장부호가 거의 없는 원고: 길이로 나눔
    if len(out) <= 1 and len(body) > 80:
        out = [s.strip() for s in re.split(r"(?<=다)\s+", body) if s.strip()]
    return [s for s in out if len(normalize(s)) >= 2]


def _body(text):
    """제목 줄(첫 줄)을 뺀 본문 — 제목은 영상에서 읽지 않으므로 대조하지 않습니다"""
    title, body = article_lines(text)
    return body or title or str(text or "")


def first_sentence(text):
    ss = sentences(_body(text))
    if ss:
        return ss[0]
    body = " ".join(_body(text).split())
    return body[:60]


def last_sentence(text):
    ss = sentences(_body(text))
    if ss:
        return ss[-1]
    body = " ".join(_body(text).split())
    return body[-60:]


def cue_phrases(text, size=28):
    """첫 문장·마지막 문장 → 실제로 대조할 짧은 구절 (앞/뒤 조각).

    Whisper 는 고유명사를 틀리게 적기도 하므로, 문장 전체가 아니라
    '앞머리 28자'와 '끝머리 28자'를 따로 찾아 더 잘 맞는 쪽을 씁니다.
    """
    first, last = first_sentence(text), last_sentence(text)
    out = []
    for sent in (first, last):
        norm = normalize(sent)
        if not norm:
            continue
        if len(norm) <= size:
            out.append(norm)
        else:
            out.extend([norm[:size], norm[-size:]])
    return out


def normalize(text):
    """비교용 — 공백·문장부호를 지우고 소문자로"""
    return _DROP.sub("", str(text or "")).lower()


def _transcript(words):
    """[(시작, 끝, 글자)] → (정규화 글, 글자마다 단어 번호)"""
    chars, owner = [], []
    for i, w in enumerate(words or []):
        frag = normalize(w[2])
        for ch in frag:
            chars.append(ch)
            owner.append(i)
    return "".join(chars), owner


def find_phrase(phrase, words, min_ratio=MIN_RATIO):
    """한 구절이 영상 어디에서 말해졌는지 → (시작초, 끝초, 점수) 또는 None"""
    p = normalize(phrase)
    if len(p) < 4 or not words:
        return None
    text, owner = _transcript(words)
    if len(text) < 4:
        return None
    matcher = difflib.SequenceMatcher(None, p, text, autojunk=False)
    block = matcher.find_longest_match(0, len(p), 0, len(text))
    if not block.size:
        return None
    ratio = block.size / max(1, len(p))
    if block.size < max(4, int(len(p) * min_ratio)):
        return None
    i0 = owner[max(0, min(block.b, len(owner) - 1))]
    i1 = owner[max(0, min(block.b + block.size - 1, len(owner) - 1))]
    return float(words[i0][0]), float(words[i1][1]), round(ratio, 3)


def _cue_variants(sent, size=24):
    """한 문장 → 대조할 조각들 (앞 12자·앞 24자·끝 24자·문장 전체)

    숫자·고유명사 하나가 틀려도 앞부분만 맞으면 찾도록 짧은 조각도 넣습니다.
    """
    norm = normalize(sent)
    if not norm:
        return []
    if len(norm) <= size:
        return [norm]
    out = [norm[:12], norm[:size], norm[-size:], norm]
    return [x for i, x in enumerate(out) if x and x not in out[:i]]


def _best_phrase(variants, words):
    """여러 조각을 시도해 가장 잘 맞는 (시작, 끝, 점수) — 없으면 None"""
    best = None
    for phrase in variants:
        got = find_phrase(phrase, words)
        if not got:
            continue
        score = got[2] + (0.06 if len(normalize(phrase)) >= 12 else 0)
        if best is None or score > best[2]:
            best = (got[0], got[1], round(score, 3))
    return best


def estimate_duration(text, chars_per_sec=5.2, minimum=20.0, maximum=240.0):
    """끝 문장을 못 찾았을 때 — 본문 글자 수로 대략의 길이(초)를 어림합니다."""
    n = len(normalize(text))
    return max(minimum, min(maximum, n / chars_per_sec + 4.0))


def _cue_bag(text, head=True, limit=30):
    """기사의 **첫 문장**(또는 **마지막 문장**) → {낱말: 무게} (v1.4.2)

    처음에는 두 문장을 함께 썼는데, 두 문장짜리 짧은 기사에서는 앞머리와 끝머리가
    같아져 시작 시각이 뒤 문장으로 밀렸습니다. 이제 한 문장만 쓰고, 낱말이 너무 적으면
    옆 문장을 보탭니다.
    """
    ss = sentences(_body(text))
    if not ss:
        return am.bag_of(_body(text) or text, limit=limit)
    if head:
        parts = [ss[0]] + ([ss[1]] if len(ss) > 1 else [])
    else:
        parts = [ss[-1]] + ([ss[-2]] if len(ss) > 1 else [])
    bag = am.bag_of(parts[0], limit=limit)
    if len(bag) < 4 and len(parts) > 1:
        bag = am.bag_of(" ".join(parts), limit=limit)
    return bag


def match_articles(articles, words, total=None, min_len=8.0, pad_start=0.4,
                   pad_end=1.2, max_len=300.0, cuts=(), silences=(), tol=4.0,
                   sequential=True):
    """기사 목록 → [{'no','start','end','score','제목','찾음'}]

    articles : [(번호, 글)] — 번호는 구간 번호(1~8)
    words    : Whisper 단어 [(시작, 끝, 글자)] — 영상 전체 기준
    total    : 영상 길이(초)
    cuts     : 화면 전환 시각 목록(초) — 찾은 시작·끝을 이 지점에 맞춥니다
    silences : 무음 경계 시각 목록(초)
    sequential : True 면 구간 번호 순서대로, 앞 구간이 끝난 뒤에서만 다음 구간을 찾습니다
                 (방송에서 뒤 꼭지에 비슷한 말이 나와도 앞으로 튀지 않게)

    v1.4.2 — 문장 통째 비교 대신 핵심 낱말 가중치 + 순차 제약 + 경계 스냅.
    """
    rows = []
    for no, text in articles or []:
        if not normalize(text):
            continue
        rows.append((int(no), str(text)))
    rows.sort(key=lambda r: r[0])

    found, floor = [], 0.0
    for no, text in rows:
        head = _cue_bag(text, True)
        tail = _cue_bag(text, False)
        h = am.best_window(head, words, after=floor, span_words=42)
        after_tail = floor
        if h:
            after_tail = max(floor, h["start"] + 1.0)
        t = am.best_window(tail, words, after=after_tail, span_words=42)
        if not t and h:                     # 끝을 못 찾으면 시작 근처에서 한 번 더
            t = am.best_window(tail, words, after=floor, span_words=42)

        if not h and not t:
            cands = _merge_candidates(am.top_candidates(head, words, after=floor, limit=3),
                                      am.top_candidates(tail, words, after=floor, limit=3))
            found.append({"no": no, "start": None, "end": None, "score": 0.0,
                          "제목": article_title(text), "찾음": False,
                          "이유": ("영상 음성에서 기사 낱말을 찾지 못함 — 일치율이 낮습니다"
                                 if not cands else
                                 "기사 낱말 일치율이 기준(0.5)보다 낮습니다 — 후보를 골라 보세요"),
                          "후보": cands})
            continue

        if h:
            start = max(0.0, h["start"] - pad_start)
        else:
            start = max(0.0, t["start"] - am.estimate_duration(text) * 0.9)
        if sequential and start < floor:
            start = floor
        if t and t["end"] > start + 1.0:
            end = t["end"] + pad_end
        elif h and h["end"] > start + 1.0:
            end = h["end"] + pad_end
        else:
            end = start + am.estimate_duration(text)
        if end <= start:
            end = start + am.estimate_duration(text)
        if end - start > max_len:
            end = start + max_len

        score = max(h["score"] if h else 0.0, t["score"] if t else 0.0)
        start, end, moved = am.snap_range(start, end, cuts, silences, tol=tol,
                                          min_gap=min_len)
        if sequential:
            floor = max(floor, end - 0.5)
        found.append({"no": no, "start": round(max(0.0, start), 2),
                      "end": round(max(0.0, end), 2), "score": round(score, 3),
                      "제목": article_title(text), "찾음": True,
                      "첫문장찾음": bool(h), "끝문장찾음": bool(t),
                      "스냅": int(moved)})

    return tidy_found(found, total=total, min_len=min_len, max_len=max_len)


def _merge_candidates(*groups, limit=3):
    """여러 후보 묶음 → 점수 높은 순, 서로 겹치는 것은 하나만 (v1.4.4)"""
    out = []
    items = [c for g in groups for c in (g or [])]
    items.sort(key=lambda c: (-float(c.get("score") or 0.0), float(c.get("start") or 0.0)))
    for c in items:
        if all(abs(float(c["start"]) - float(o["start"])) > 8.0
               or abs(float(c["end"]) - float(o["end"])) > 8.0 for o in out):
            out.append(c)
        if len(out) >= limit:
            break
    return out


def tidy_found(found, total=None, min_len=8.0, max_len=300.0):
    """찾은 구간 다듬기 — 겹치지 않게 · 영상 밖으로 안 나가게 · 너무 짧/긴 구간 정리

    경계 스냅 뒤에 한 번 더 부를 수 있게 따로 두었습니다(v1.4.2).
    """
    ok = [f for f in found or [] if f.get("찾음")]
    ok.sort(key=lambda f: f["start"])
    for i, f in enumerate(ok):
        nxt = ok[i + 1]["start"] if i + 1 < len(ok) else None
        # 너무 짧게 잡힌 구간만 살짝 늘림 — 멀쩡히 찾은 구간을 늘리지는 않습니다(v1.4.2)
        f["end"] = max(f["start"] + min(4.0, min_len), f["end"])
        if nxt is not None and f["end"] > nxt - 0.2:
            f["end"] = max(f["start"] + min_len, nxt - 0.2)
        if f["end"] - f["start"] > max_len:
            f["end"] = f["start"] + max_len
        if total:
            f["start"] = max(0.0, min(f["start"], max(0.0, float(total) - min_len)))
            f["end"] = max(f["start"] + min(4.0, min_len), min(f["end"], float(total)))
        f["start"] = round(f["start"], 2)
        f["end"] = round(f["end"], 2)
    ok.sort(key=lambda f: f["no"])
    misses = [f for f in found or [] if not f.get("찾음")]
    return ok + misses


def prompt_for(articles, limit=MAX_PROMPT_CHARS):
    """Whisper initial_prompt — 기사에 나온 고유명사를 미리 알려 오타를 줄입니다."""
    text = " ".join(str(t or "") for _no, t in articles or [])
    text = " ".join(text.split())
    return text[:limit]


def slots_from_articles(articles, limit=4):
    """기사 목록 → 구간 칸에 넣을 값 [{'on','시작','끝','제목'}] (sec 또는 None)"""
    out = []
    by_no = {int(no): text for no, text in articles or []}
    for i in range(1, limit + 1):
        text = by_no.get(i, "")
        out.append({"on": bool(normalize(text)), "글": text, "제목": article_title(text)})
    return out
