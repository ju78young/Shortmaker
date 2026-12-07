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

MAX_PROMPT_CHARS = 150          # Whisper initial_prompt 길이 (v1.4.9 — 길면 잘리거나 환각이 생김)
FRAME_PAD = 15                  # 기사 구간 앞뒤 여유 프레임 수 (v1.4.9)
MIN_RATIO = 0.5                # 문장이 이만큼은 맞아야 '찾았다'로 봄
# v1.5.0 — 앵커(문장) 후보로 인정할 최소 일치율. 화면의 '일치율 하한'으로 바꿔
#   다시 판정할 수 있습니다(음성 인식은 다시 하지 않고 저장된 결과로만).
HIT_RATIO = 0.34
HIT_RATIO_MIN = 0.15
HIT_RATIO_MAX = 0.85


def frame_pad_seconds(fps=None, frames=FRAME_PAD):
    """15프레임 = 몇 초인가 — 실제 fps 를 쓰고, 모르면 30fps 로 봅니다 (v1.4.9)"""
    try:
        f = float(fps or 0.0)
    except (TypeError, ValueError):
        f = 0.0
    if f <= 0.0:
        f = 30.0
    return float(frames) / max(1.0, f)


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
    for i, ch in enumerate(body):
        nxt = body[i + 1] if i + 1 < len(body) else " "
        cur += ch
        if ch in ".!?。！？" and len(cur.strip()) > 1:
            # v1.4.7 — '4.2킬로미터'·'1.5배'처럼 숫자 사이나 숫자 앞의 점은 문장 끝이 아님
            if ch == "." and (nxt.isdigit() or body[i - 1:i].isdigit()):
                continue
            out.append(cur.strip())
            cur = ""
            continue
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
    """비교용 — 공백·문장부호를 지우고 소문자로 (v1.4.9: 방송사·숫자 표기도 맞춤)"""
    return _DROP.sub("", am.normalize_text(text)).lower()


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


def match_articles(articles, words, total=None, min_len=8.0, pad_start=0.0,
                   pad_end=0.0, max_len=300.0, cuts=(), silences=(), tol=4.0,
                   sequential=True, fps=None, pad_frames=FRAME_PAD, hit_ratio=None):
    """기사 목록 → [{'no','start','end','score','제목','찾음'}]

    v1.4.7 — 첫 구간을 놓치던 문제를 고쳤습니다. 예전에는 첫 문장의 낱말이 한 창에
    들어오기만 하면 점수가 1.0 이 되어, 앵커 예고(헤드라인)처럼 앞부분에서 기사 낱말을
    한 번만 흘린 자리가 첫 구간으로 잡혔습니다. 이제는 **문장 단위로 차례차례** 맞춰
    보고(첫 문장 → 둘째 문장 → … → 마지막 문장), 기사 내용이 실제로 이어지는 자리를
    고릅니다. 첫 문장을 조금 다르게 받아썼어도 뒤 문장들이 이어지면 그 자리를 씁니다.
    """
    return _match_articles_v147(articles, words, total=total, min_len=min_len,
                                pad_start=pad_start, pad_end=pad_end, max_len=max_len,
                                cuts=cuts, silences=silences, tol=tol,
                                sequential=sequential, fps=fps, pad_frames=pad_frames,
                                hit_ratio=hit_ratio)


# ================================================================ 문장 단위 맞춤 (v1.4.7)
# 왜 바꿨나
#   v1.4.2 의 '낱말 창(window)' 방식은 첫 문장의 낱말이 한 창 안에 들어오기만 하면
#   점수가 1.0 이 되었습니다. 그래서 앵커 오프닝·예고(헤드라인)처럼 기사 낱말을 잠깐
#   흘린 자리가 첫 구간으로 잡혔고('1분대 첫 구간이 빠지고 3:24 부터 잡힘'), 첫 문장을
#   조금 다르게 받아쓰면 통째로 놓쳤습니다.
#   이제는 문장마다 **글자 단위 유사도**로 말해진 자리를 모두 찾고, 첫 문장부터
#   차례대로 이어지는 자리(순서·간격이 맞는 자리)를 골라 구간을 만듭니다.
_TR_CACHE = {}


def _transcript_cached(words):
    """받아쓴 단어 → (정규화 글, 글자마다 단어 번호) — 한 번만 만든다"""
    key = id(words)
    got = _TR_CACHE.get(key)
    if got is not None and got[0] is words:
        return got[1], got[2]
    text, owner = _transcript(words)
    _TR_CACHE.clear()
    _TR_CACHE[key] = (words, text, owner)
    return text, owner


def phrase_hits(phrase, words, min_ratio=HIT_RATIO, limit=12, size_floor=5, gap_ok=5):
    """문장 하나가 영상에서 말해진 자리들 → [(시작초, 끝초, 비율)] — 여러 곳

    · 글자 단위로 겹치는 덩어리(get_matching_blocks)를 모두 모아, **가까이 붙은
      덩어리는 한 자리로 묶습니다**. 앵커가 숫자를 다르게 읽어도('11시' ↔ '열한 시')
      가운데가 끊길 뿐 나머지가 이어지므로 한 자리로 잡힙니다.
    · 같은 문장을 여러 번 말한 경우(클로징 멘트 등)에는 앞자리를 지나 다시 찾아
      **말해진 자리마다** 하나씩 돌려줍니다.
    · 비율 = 문장 글자 중 겹친 글자 비율(0~1). 앵커 예고의 짧은 인용은 비율이 낮아
      본문과 구별됩니다.
    """
    p = normalize(phrase)
    if len(p) < size_floor or not words:
        return []
    text, owner = _transcript_cached(words)
    if len(text) < size_floor:
        return []
    need = max(size_floor, int(len(p) * min_ratio))
    out, pos = [], 0
    for _pass in range(3):                 # 같은 문장을 두세 번 말해도 자리마다 찾기
        if pos >= len(text) - size_floor or len(out) >= limit:
            break
        sub = text[pos:]
        matcher = difflib.SequenceMatcher(None, p, sub, autojunk=False)
        blocks = [b for b in matcher.get_matching_blocks() if b.size]
        if not blocks:
            break
        groups, cur = [], [blocks[0]]
        for b in blocks[1:]:
            prev = cur[-1]
            if (b.b - (prev.b + prev.size) <= gap_ok
                    and b.a - (prev.a + prev.size) <= gap_ok + 2):
                cur.append(b)
            else:
                groups.append(cur)
                cur = [b]
        groups.append(cur)
        last_end = pos
        for g in groups:
            span = sum(b.size for b in g)
            last_end = max(last_end, pos + g[-1].b + g[-1].size)
            if span < need:
                continue
            i0 = owner[max(0, min(pos + g[0].b, len(owner) - 1))]
            i1 = owner[max(0, min(pos + g[-1].b + g[-1].size - 1, len(owner) - 1))]
            out.append((round(float(words[i0][0]), 2), round(float(words[i1][1]), 2),
                        round(span / max(1, len(p)), 3)))
        if last_end <= pos:
            break
        pos = last_end + 1
    out.sort(key=lambda r: (-r[2], r[0]))
    return out[:limit]


def anchor_candidates(text):
    """기사 → (시작 앵커, 끝 앵커) 후보들 (v1.4.9)

    사용자는 기사 전문 대신 **'첫 멘트 + 끝 멘트' 두 줄**만 넣기도 합니다.
    예)   여러분 안녕하십니까
         ubc뉴스 홍길동입니다
    그래서 글을 두 가지로 읽어 봅니다.
      · 첫 줄 = 시작, 끝 줄 = 종료   (2줄 요약)
      · 첫 문장 = 시작, 마지막 문장 = 종료  (한 덩어리 원고)
      · 첫 줄이 제목인 원고는 제목을 빼고 본문의 첫·끝 문장
    어느 쪽이 영상과 잘 맞는지는 실제로 대조해 보고 고릅니다(plan_article).
    """
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    out = []

    def _add(why, head, tail):
        head, tail = (head or "").strip(), (tail or "").strip()
        if not normalize(head) or not normalize(tail):
            return
        item = {"설명": why, "head": head, "tail": tail,
                "single": normalize(head) == normalize(tail)}
        if all(o["head"] != item["head"] or o["tail"] != item["tail"] for o in out):
            out.append(item)

    if len(lines) >= 2:
        _add("첫 줄·끝 줄", lines[0], lines[-1])
    ss = sentences(raw)
    if len(ss) >= 2:
        head = " ".join(ss[:2]) if len(ss) >= 3 else ss[0]
        tail = " ".join(ss[-2:]) if len(ss) >= 3 else ss[-1]
        _add("첫 문장·끝 문장", head, tail)
    if len(lines) >= 3:                       # 첫 줄을 제목으로 보고 본문만 쓰는 원고
        body = sentences(" ".join(lines[1:]))
        if len(body) >= 2:
            _add("제목+본문", " ".join(body[:2]), " ".join(body[-2:]))
        elif body:
            _add("제목+본문", body[0], body[-1])
    return out


def _anchor_plan(head, tail, words, floor=0.0, max_len=300.0, hit_ratio=HIT_RATIO):
    """시작 앵커 → 끝 앵커 순서로 찾아 한 구간을 만든다 (v1.4.9)

    · 시작 앵커가 말해진 자리를 모두 찾고, 각 자리마다 **그 뒤에서** 끝 앵커를 찾습니다.
    · 끝 앵커를 못 찾으면 시작 앵커 자리 + 남은 글자 길이로 끝을 어림합니다.
    v1.5.0 — 시작 앵커가 여러 곳이면 두 번째 자리(경쟁)의 일치율도 함께 돌려줍니다.
    """
    same = normalize(head) == normalize(tail)
    h_hits = [h for h in phrase_hits(head, words, min_ratio=hit_ratio)
              if h[0] >= float(floor) - 1.0]
    if not h_hits and not same:
        return None
    best = None
    for hs, he, hr in h_hits[:4]:
        end, tr, tail_found = None, 0.0, False
        if not same:
            t_hits = [h for h in phrase_hits(tail, words, min_ratio=hit_ratio)
                      if h[0] >= hs + 0.8 and h[1] > he - 2.0]
            if t_hits:
                near = [h for h in t_hits if h[1] - hs <= max_len] or t_hits
                t = max(near, key=lambda h: (round(h[2] * 50) / 50, -h[0]))
                end, tr, tail_found = float(t[1]), float(t[2]), True
        if end is None:
            rest = tail if not same else head
            end = he + am.estimate_duration(rest, minimum=8.0, maximum=max_len)
        span = end - hs
        if span < 4.0:
            continue
        if span > max_len:
            end = hs + max_len
        score = 0.55 * hr + 0.35 * tr + (0.10 if tail_found else 0.0)
        rival = max([float(h[2]) for h in h_hits
                     if abs(float(h[0]) - float(hs)) > 3.0], default=None)
        cand = {"start": round(hs, 2), "end": round(end, 2),
                "score": round(score, 3), "첫": float(hr), "끝": float(tr),
                "끝문장": tail_found, "단일": same, "경쟁": (None if rival is None
                                                          else round(float(rival), 3)),
                "모든시작": [(round(float(a), 2), round(float(b), 2), round(float(c), 3))
                         for a, b, c in h_hits[:4]]}
        if best is None or cand["score"] > best["score"] + 1e-9:
            best = cand
        elif abs(cand["score"] - best["score"]) < 0.02 and cand["start"] < best["start"]:
            best = cand
    return best


def _plan_chain(text, words, floor=0.0, min_len=8.0, max_len=300.0,
                max_sents=6, candidates=4, hit_ratio=HIT_RATIO):
    """기사 하나 → 가장 그럴듯한 (시작, 끝)과 후보 목록 (v1.4.7)

    문장마다 말해진 자리를 모두 찾아 두고(hits), **어느 문장이든** 닻으로 삼아
    앞뒤로 차례차례 이어지는 자리를 만듭니다.
      · 첫 문장이 잘 맞는 자리 — 1순위 (앵커 예고가 아니라 본문이 이어지는 자리)
      · 첫 문장을 못 찾았으면 둘째·셋째 문장에서 시작해 **앞으로 거슬러** 채웁니다
        (첫 문장을 Whisper 가 통째로 놓친 영상에서도 1번 구간을 잡도록)

    돌려주는 값:
      {'찾음':bool, 'start','end','score', '첫문장찾음','끝문장찾음',
       '문장':[(번호, 시작, 끝, 비율)], '후보':[{'start','end','score','왜'}], '이유':str}
    """
    sents = sentences(_body(text))[:max_sents]
    sents = [s for s in sents if len(normalize(s)) >= 4]
    if not sents:
        return {"찾음": False, "이유": "기사 본문이 너무 짧습니다", "후보": []}
    ests = [am.estimate_duration(s, minimum=3.0, maximum=120.0) for s in sents]
    hits = [[h for h in phrase_hits(s, words, min_ratio=hit_ratio)
             if h[0] >= float(floor) - 1.0]
            for s in sents]
    if not any(hits):
        return {"찾음": False,
                "이유": "영상 음성에서 기사 문장을 찾지 못했습니다 — 일치율이 낮습니다",
                "후보": []}

    anchors = []
    for k in range(min(3, len(sents))):        # 첫 문장 → 둘째 → 셋째 순으로 닻
        for h in hits[k][:candidates]:
            anchors.append((k, h))
    if not anchors:
        return {"찾음": False,
                "이유": "영상 음성에서 기사 문장을 찾지 못했습니다 — 일치율이 낮습니다",
                "후보": []}

    best = None
    for k, h in anchors:
        rows = [(k, h[0], h[1], h[2])]
        cursor = h[1] - 1.0
        for j in range(k + 1, len(sents)):     # 뒤로 이어지는 문장
            nxt = _next_hit_of(hits[j], cursor, 45.0)
            if not nxt:
                continue
            if nxt[0] > h[0] + max_len:
                break
            if nxt[0] < cursor - 2.0:
                continue
            rows.append((j, nxt[0], nxt[1], nxt[2]))
            cursor = max(cursor, nxt[1] - 1.0)
        back = []
        cursor = h[0]
        for j in range(k - 1, -1, -1):         # 앞으로 거슬러 올라가는 문장
            prv = _prev_hit_of(hits[j], cursor, 45.0)
            if not prv or cursor - prv[1] > 45.0:
                break
            back.insert(0, (j, prv[0], prv[1], prv[2]))
            cursor = prv[0]
        rows = back + rows

        lead = sum(ests[j] for j in range(0, rows[0][0]))   # 못 찾은 앞 문장 길이만큼 앞으로
        start0 = max(float(floor), rows[0][1] - lead) if lead else rows[0][1]
        cover = sum(r[3] for r in rows) / len(sents)
        tail_ok = rows[-1][0] == len(sents) - 1
        gaps = [max(0.0, rows[i][1] - rows[i - 1][2]) for i in range(1, len(rows))]
        jump = max(gaps) if gaps else 0.0
        penalty = min(0.35, max(0.0, jump - 25.0) / 200.0) + 0.06 * rows[0][0]
        score = 0.34 * h[2] + 0.46 * cover + (0.16 if tail_ok else 0.0) + 0.04 \
            - penalty
        cand = {"start": start0, "end": rows[-1][2], "score": round(score, 3),
                "첫": h[2] if rows[0][0] == 0 else 0.0,
                "문장": round(cover, 3), "끝문장": tail_ok, "줄": len(rows),
                "rows": rows}
        if best is None or cand["score"] > best["score"]:
            best = cand
        elif abs(cand["score"] - best["score"]) < 0.02 and cand["start"] < best["start"]:
            best = cand                    # 점수가 비슷하면 앞선 자리 (방송은 앞에서부터)

    rows = best.get("rows") or []
    start = max(0.0, float(best["start"]) - 0.4)
    end = rows[-1][2] + 1.2 if rows else best["end"]
    if not best.get("끝문장") and rows:
        # 마지막 문장을 못 찾았으면 남은 글자 수로 끝을 어림한다
        rest = " ".join(sents[rows[-1][0] + 1:])
        if rest:
            end = max(end, rows[-1][2] + am.estimate_duration(rest, minimum=6.0,
                                                              maximum=180.0))
    if end <= start + 1.0:
        end = start + am.estimate_duration(text)
    if end - start > max_len:
        end = start + max_len
    accepted = bool(best["score"] >= 0.30 and
                    (best["첫"] >= 0.45 or (best["문장"] >= 0.50 and best["줄"] >= 2)))
    cands = []
    for h in hits[0][:candidates]:
        cands.append({"start": round(h[0], 2), "end": round(h[1], 2),
                      "score": round(h[2], 3),
                      "왜": f"첫 문장 {int(round(h[2] * 100))}% 일치"})
    if not cands:                          # 첫 문장을 못 찾았으면 둘째 문장 자리를 후보로
        for h in hits[1][:candidates]:
            cands.append({"start": round(max(0.0, h[0] - ests[0]), 2),
                          "end": round(h[1], 2), "score": round(h[2], 3),
                          "왜": f"둘째 문장 {int(round(h[2] * 100))}% 일치"})
    rival = max([float(h[2]) for h in hits[0]
                 if abs(float(h[0]) - float(start)) > 3.0], default=None)
    out = {"찾음": accepted, "start": round(start, 2), "end": round(end, 2),
           "score": round(best["score"], 3), '첫문장찾음': best["첫"] >= 0.45,
           '끝문장찾음': bool(best.get("끝문장")), "문장": rows, "후보": cands,
           "문장수": len(rows), "전체문장": len(sents),
           "시작일치": round(float(best["첫"]), 3),
           "끝일치": round(float(rows[-1][3]) if (rows and best.get("끝문장")) else 0.0, 3),
           "경쟁": (None if rival is None else round(float(rival), 3))}
    if not accepted:
        out["이유"] = (f"기사 문장과 영상 음성의 일치율이 낮습니다 — "
                     f"첫 문장 {int(round(best['첫'] * 100))}% · "
                     f"문장 {len(rows)}/{len(sents)}개만 이어짐")
    return out



def plan_article(text, words, floor=0.0, min_len=8.0, max_len=300.0,
                 max_sents=6, candidates=4, hit_ratio=None):
    """기사 하나 → 가장 그럴듯한 (시작, 끝) — v1.4.9 부터 두 방식 중 잘 맞는 쪽

    1) **앵커 방식** — 첫 멘트(시작 앵커)와 끝 멘트(끝 앵커)를 각각 찾아
       [시작 앵커 start ~ 끝 앵커 end] 로 자릅니다. 2줄만 넣어도 됩니다.
    2) **문장 차례차례 방식**(v1.4.7) — 문장이 이어지는 자리를 따라갑니다.
       첫 문장을 통째로 놓친 영상처럼 앵커만으로는 약할 때를 받쳐 줍니다.

    돌려주는 값은 v1.4.7 과 같습니다 — 찾음/start/end/score/첫문장찾음/끝문장찾음/후보/이유
    """
    hit_ratio = HIT_RATIO if hit_ratio is None else max(HIT_RATIO_MIN, min(HIT_RATIO_MAX,
                                                                          float(hit_ratio)))
    anchor = _plan_anchors(text, words, floor=floor, max_len=max_len, hit_ratio=hit_ratio)
    chain = _plan_chain(text, words, floor=floor, min_len=min_len, max_len=max_len,
                        max_sents=max_sents, candidates=candidates, hit_ratio=hit_ratio)
    if anchor and (not chain.get("찾음") or
                   anchor["score"] >= float(chain.get("score") or 0.0) - 0.06):
        return anchor
    return chain


def _plan_anchors(text, words, floor=0.0, max_len=300.0, hit_ratio=HIT_RATIO):
    """첫 멘트·끝 멘트 앵커로 구간 잡기 (v1.4.9) — 가장 잘 맞는 후보 하나"""
    best = None
    for cand in anchor_candidates(text):
        got = _anchor_plan(cand["head"], cand["tail"], words, floor=floor, max_len=max_len,
                           hit_ratio=hit_ratio)
        if not got:
            continue
        hr, tr = float(got["첫"]), float(got["끝"])
        # 시작 앵커가 약하면(0.34 미만) 그 후보는 쓰지 않습니다
        if hr < 0.34:
            continue
        got["설명"] = cand["설명"]
        got["head"], got["tail"] = cand["head"], cand["tail"]
        got["찾음"] = bool(hr >= 0.40 and (got["끝문장"] or hr >= 0.55 or got["단일"]))
        if best is None or got["score"] > best["score"]:
            best = got
    if not best:
        return None
    out = {"찾음": bool(best["찾음"]), "start": round(max(0.0, best["start"] - 0.0), 2),
           "end": round(best["end"], 2), "score": round(float(best["score"]), 3),
           "첫문장찾음": float(best["첫"]) >= 0.40,
           "끝문장찾음": bool(best["끝문장"]), "문장": [], "후보": [],
           "문장수": 0, "전체문장": 0, "앵커": best.get("설명") or "",
           "시작앵커": best.get("head") or "", "끝앵커": best.get("tail") or "",
           "시작일치": round(float(best["첫"]), 3),
           "끝일치": round(float(best["끝"]), 3) if best["끝문장"] else 0.0,
           "경쟁": best.get("경쟁")}
    # v1.5.0 — 시작 앵커가 여러 곳에서 들리면 **자리마다** 후보로 보여 줍니다.
    #   (못 찾은 구간에서 사용자가 후보를 눌러 시작·끝을 채울 수 있게)
    cands = []
    for (hs, he, hr) in (best.get("모든시작") or []):
        if any(abs(float(hs) - float(c["start"])) <= 3.0 for c in cands):
            continue
        cands.append({"start": round(float(hs), 2), "end": round(float(he), 2),
                      "score": round(float(hr), 3),
                      "왜": f"첫 멘트 {int(round(float(hr) * 100))}% 일치"})
        if len(cands) >= 3:
            break
    if not cands:
        cands = [{"start": out["start"], "end": out["end"], "score": out["score"],
                  "왜": (f"시작 앵커 {int(round(float(best['첫']) * 100))}% · "
                        f"끝 앵커 {int(round(float(best['끝']) * 100))}%")}]
    out["후보"] = cands
    if not out["찾음"]:
        out["이유"] = (f"첫 멘트와 영상 음성의 일치율이 낮습니다 — "
                       f"시작 앵커 {int(round(float(best['첫']) * 100))}%")
    return out

def _next_hit_of(hits, cursor, max_gap=150.0):
    """이미 구해 둔 문장 후보들에서 cursor 뒤의 알맞은 자리"""
    got = [h for h in hits or [] if h[0] >= float(cursor) - 1.5]
    if not got:
        return None
    best = None
    for h in got:
        gap = max(0.0, h[0] - float(cursor))
        if gap > max_gap and best is not None:
            continue
        rank = h[2] - min(0.25, gap / 600.0)
        if best is None or rank > best[0]:
            best = (rank, h)
        if h[2] >= 0.62 and gap <= 40.0:
            return h
    return best[1] if best else None


def _prev_hit_of(hits, cursor, max_gap=150.0):
    """cursor 앞에서 이 문장이 말해진 가장 가까운 자리"""
    got = [h for h in hits or [] if h[1] <= float(cursor) + 1.5]
    if not got:
        return None
    best = None
    for h in got:
        gap = max(0.0, float(cursor) - h[1])
        if gap > max_gap:
            continue
        rank = h[2] - min(0.25, gap / 600.0)
        if best is None or rank > best[0]:
            best = (rank, h)
    return best[1] if best else None


def _match_articles_v147(articles, words, total=None, min_len=8.0, pad_start=0.0,
                         pad_end=0.0, max_len=300.0, cuts=(), silences=(), tol=4.0,
                         sequential=True, fps=None, pad_frames=FRAME_PAD, hit_ratio=None):
    """문장 단위(차례차례) 맞춤 — v1.4.7 본체"""
    rows = []
    for no, text in articles or []:
        if not normalize(text):
            continue
        rows.append((int(no), str(text)))
    rows.sort(key=lambda r: r[0])

    # v1.4.9 — search_from 은 '직전에 찾은 구간의 끝'만 따라갑니다.
    #   어떤 기사를 못 찾아도 search_from 을 그대로 두어, 다음 기사가
    #   after 제한 때문에 줄줄이 실패하지 않게 합니다.
    found, floor, search_from, last_ok_end = [], 0.0, 0.0, 0.0
    for no, text in rows:
        plan = plan_article(text, words, floor=search_from, min_len=min_len,
                            max_len=max_len, hit_ratio=hit_ratio)
        if not plan.get("찾음"):
            cands = plan.get("후보") or []
            found.append({"no": no, "start": None, "end": None, "score": 0.0,
                          "제목": article_title(text), "찾음": False,
                          "이유": plan.get("이유") or "영상 음성에서 기사를 찾지 못했습니다",
                          "후보": [{"start": c["start"], "end": c["end"],
                                    "score": c["score"]} for c in cands],
                          "후보이유": [c.get("왜") for c in cands]})
            continue
        start = max(0.0, float(plan["start"]) - pad_start)
        end = float(plan["end"]) + pad_end
        if sequential and start < search_from:
            start = search_from
        if end <= start + 1.0:
            end = start + am.estimate_duration(text)
        if end - start > max_len:
            end = start + max_len
        start, end, moved = am.snap_range(start, end, cuts, silences, tol=tol,
                                          min_gap=min_len)
        # v1.4.9 — 앞뒤 15프레임 여유: 시작은 앞당기고 끝은 늘립니다
        pad = frame_pad_seconds(fps, pad_frames)
        start = max(0.0, start - pad)
        end = end + pad
        if total:
            end = min(float(total), end)
        last_ok_end = float(end)
        if sequential:
            floor = max(floor, end - 0.5)
            search_from = max(search_from, floor)
        found.append({"no": no, "start": round(max(0.0, start), 2),
                      "end": round(max(0.0, end), 2), "score": round(plan["score"], 3),
                      "제목": article_title(text), "찾음": True,
                      "첫문장찾음": bool(plan.get("첫문장찾음")),
                      "끝문장찾음": bool(plan.get("끝문장찾음")),
                      "스냅": int(moved), "문장": plan.get("문장수", 0),
                      "전체문장": plan.get("전체문장", 0),
                      "앵커": plan.get("앵커") or "",
                      "시작앵커": plan.get("시작앵커") or "",
                      "끝앵커": plan.get("끝앵커") or "",
                      # v1.5.0 — 신뢰도 판정에 쓰는 값 (시작·끝 앵커 일치율 · 경쟁 후보)
                      "시작일치": float(plan.get("시작일치") or 0.0),
                      "끝일치": float(plan.get("끝일치") or 0.0),
                      "경쟁": plan.get("경쟁"),
                      "후보": plan.get("후보", [])})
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


# ================================================================ 신뢰도 판정 (v1.5.0)
# 자동 업로드는 사람이 화면을 보지 않는 사이에 일어납니다. 그래서 구간을 잘라 올리기 전에
# "이 구간을 정말 믿을 수 있는가"를 따져, 조금이라도 어긋나면 자르기만 하고 업로드는
# 보류합니다(검토 필요 목록). 판정 기준은 설정.ini [가로영상] 에서 조절합니다.
REVIEW_LOWER = 0.60          # 앵커 일치율 하한 (60%)
REVIEW_MIN_LEN = 5.0         # 정상 구간 길이 — 최소(초)
REVIEW_MAX_LEN = 600.0       # 정상 구간 길이 — 최대(초)
REVIEW_MARGIN = 0.10         # 다른 자리 후보보다 이만큼(10%p)은 더 높아야 함


def _pct(v):
    """0~1 → '41%' (판정 이유를 사람이 읽는 말로)"""
    try:
        return f"{int(round(float(v) * 100))}%"
    except (TypeError, ValueError):
        return "0%"


def judge_confidence(f, lower=REVIEW_LOWER, min_len=REVIEW_MIN_LEN, max_len=REVIEW_MAX_LEN,
                     margin=REVIEW_MARGIN, prev_end=None):
    """구간 하나 → (자동 진행 가능?, 이유 목록, 판정에 쓴 값)

    · 시작·끝 앵커 일치율이 설정 하한(기본 60%) 이상
    · 구간 길이가 정상 범위(기본 5초~10분)
    · 시작 < 끝, 앞 구간과 겹치지 않음
    · 시작 앵커가 여러 곳에서 들렸다면 고른 자리가 다른 자리보다 분명히 높음
    """
    reasons = []
    start, end = f.get("start"), f.get("end")
    vals = {"시작일치": float(f.get("시작일치") or 0.0),
            "끝일치": float(f.get("끝일치") or 0.0),
            "경쟁": f.get("경쟁")}
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return False, ["구간 시각을 찾지 못했습니다"], vals
    vals["길이"] = round(max(0.0, end - start), 2)
    # 1) 시작·끝 앵커 일치율
    if vals["시작일치"] < float(lower):
        reasons.append(f"시작 앵커 일치율 {_pct(vals['시작일치'])}"
                       f" (하한 {_pct(lower)})")
    if not f.get("끝문장찾음") and vals["끝일치"] <= 0.0:
        reasons.append("끝 앵커를 찾지 못해 끝 시각을 어림했습니다")
    elif vals["끝일치"] < float(lower):
        reasons.append(f"끝 앵커 일치율 {_pct(vals['끝일치'])} (하한 {_pct(lower)})")
    # 2) 길이·순서
    if end <= start:
        reasons.append("시작이 끝보다 뒤입니다")
    elif vals["길이"] < float(min_len):
        reasons.append(f"구간이 너무 짧습니다 ({vals['길이']:.0f}초 < {float(min_len):.0f}초)")
    elif vals["길이"] > float(max_len):
        reasons.append(f"구간이 너무 깁니다 ({vals['길이']:.0f}초 > {float(max_len):.0f}초)")
    # 3) 앞 구간과 겹침
    try:
        if prev_end is not None and start < float(prev_end) - 0.2:
            reasons.append(f"앞 구간(끝 {float(prev_end):.0f}초)과 겹칩니다")
    except (TypeError, ValueError):
        pass
    # 4) 같은 앵커가 여러 곳 — 고른 자리가 분명히 더 높은가
    rival = vals.get("경쟁")
    try:
        rival = None if rival is None else float(rival)
    except (TypeError, ValueError):
        rival = None
    if rival is not None and rival > 0.0:
        if vals["시작일치"] - rival < float(margin):
            reasons.append(f"같은 시작 멘트가 다른 곳에서도 들립니다 — 고른 자리 "
                           f"{_pct(vals['시작일치'])} · 다른 자리 {_pct(rival)}")
    return (not reasons), reasons, vals


def judge_found(found, lower=REVIEW_LOWER, min_len=REVIEW_MIN_LEN,
                max_len=REVIEW_MAX_LEN, margin=REVIEW_MARGIN, video=None):
    """찾은 구간 전체 → 각 구간에 자동 진행 여부를 붙이고 검토 목록을 만든다

    돌려주는 값: (found, 검토목록) — 검토목록은 자동 진행이 안 되는 구간만
    """
    rows = list(found or [])
    reviews = []
    ok_rows = sorted([f for f in rows if f.get("찾음")],
                     key=lambda x: float(x.get("start") or 0.0))
    prev_end = None
    for f in ok_rows:
        ok, reasons, vals = judge_confidence(f, lower=lower, min_len=min_len,
                                            max_len=max_len, margin=margin,
                                            prev_end=prev_end)
        f["자동진행"] = bool(ok)
        f["검토이유"] = list(reasons)
        f.update(vals)
        prev_end = float(f.get("end") or 0.0)
        if not ok:
            item = {"no": f.get("no"), "start": f.get("start"), "end": f.get("end"),
                    "제목": f.get("제목") or "", "이유": list(reasons), "판정": vals}
            if video:
                item["영상"] = str(video)
            reviews.append(item)
    # 못 찾은 구간은 진행 불가로 표시 (돌려주는 순서는 원래대로 — 찾은 구간 먼저)
    for f in rows:
        if not f.get("찾음"):
            f["자동진행"] = False
            f["검토이유"] = [f.get("이유") or "영상 음성에서 기사를 찾지 못했습니다"]
    reviews.sort(key=lambda r: int(r.get("no") or 0))
    return rows, reviews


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


def snippet_at(words, t, span=5.0, limit=60):
    """그 시각부터 몇 초 동안 인식된 말 — 후보를 눈으로 고를 때 보여 줍니다 (v1.4.9)"""
    try:
        t0 = float(t)
    except (TypeError, ValueError):
        return ""
    out = []
    for w in words or []:
        try:
            a, b, txt = float(w[0]), float(w[1]), str(w[2])
        except (TypeError, ValueError, IndexError):
            continue
        if b < t0:
            continue
        if a > t0 + float(span):
            break
        out.append(txt.strip())
        if sum(len(x) for x in out) >= limit:
            break
    text = " ".join(out).strip()
    return (text[:limit] + "…") if len(text) > limit else text
