# -*- coding: utf-8 -*-
"""자막 패턴으로 자동 구간 찾기 (v1.4.5)

기사 원고(.txt)를 넣지 않아도, 이미 받아쓴 음성(Whisper 단어 시각)에서
  · 시작 문구 — "여러분 안녕하십니까", "시청자 여러분" …
  · 끝 문구   — "뉴스 ○○○입니다", "리포트 ○○○입니다", "기자입니다" …
를 찾아 IN/OUT 을 채웁니다. 글자 대조만 하므로 받아쓰기가 끝난 뒤에는
0.1초 안에 끝납니다(영상 길이와 무관).

  · split_keywords : "a, b, c" → ['a', 'b', 'c']
  · keyword_regex  : ○ · * 는 아무 글자 1~10 — '뉴스 ○○○입니다'
  · find_matches   : 그 문구가 말해진 시각들 (단어 시각 기준)
  · pair_segments  : 시작 문구 → 그 뒤 첫 끝 문구로 구간 짝짓기 (최대 limit 개)
  · snap_segment   : 시작은 문구 직전, 끝은 문구 직후의 화면 전환·무음으로 맞춤

회사 이름은 코드에 넣지 않습니다 — 기본값은 일반 뉴스 문구이고, 사용자가 화면에서
자기 방송 문구를 쉼표로 적어 설정.ini 에 저장합니다.
"""
from __future__ import annotations

import re

from article_segments import normalize

# 기본값 — 어느 방송사에나 있는 일반적인 뉴스 문구 (회사명 없음)
DEFAULT_START_KEYWORDS = "여러분 안녕하십니까, 시청자 여러분, 안녕하십니까"
DEFAULT_END_KEYWORDS = "뉴스 ○○○입니다, 리포트 ○○○입니다, 기자입니다, 지금까지"

# 아무 글자(이름·지명) 하나로 보는 표시 — ○ ◯ ● *
_WILD = re.compile(r"[○◯●*]+")
# 끝 문구가 문장을 닫는 말로 끝나면 조금만, 아니면 문장 끝까지 여유를 준다
_CLOSED = re.compile(r"(입니다|습니다|였습니다|했다|였다)$")
MAX_WILD = 10


def split_keywords(text, default=""):
    """쉼표·줄바꿈·세미콜론으로 나눈 키워드 목록 (빈 값이면 default)"""
    raw = str(text or "").replace("\r", "\n")
    out = []
    for part in re.split(r"[,;\n、]+", raw):
        part = " ".join(part.split()).strip()
        if part and part not in out:
            out.append(part)
    if out:
        return out
    default = str(default or "").strip()
    if not default or default == str(text or "").strip():
        return []
    return split_keywords(default)


def start_keywords(S=None):
    """설정 → 시작 키워드 목록 (비어 있으면 기본값)"""
    return split_keywords((S or {}).get("시작키워드") or "", DEFAULT_START_KEYWORDS)


def end_keywords(S=None):
    """설정 → 끝(클로징) 키워드 목록 (비어 있으면 기본값)"""
    return split_keywords((S or {}).get("끝키워드") or "", DEFAULT_END_KEYWORDS)


def keyword_regex(keyword):
    """키워드 → 정규식. ○ · * 는 아무 글자 1~10자, 나머지는 그대로(공백·문장부호 무시)."""
    norm = normalize(keyword)
    if not norm:
        return None
    core = _WILD.sub("", norm)
    if len(core) < 2:               # '○' 하나처럼 단서가 없는 것은 버린다
        return None
    parts = [re.escape(p) for p in _WILD.split(norm) if p]
    if not parts:
        return None
    try:
        return re.compile(f".{{1,{MAX_WILD}}}".join(parts))
    except re.error:
        return None


def transcript_of(words):
    """[(시작, 끝, 글자)] → (정규화 글, 글자마다 단어 번호)"""
    chars, owner = [], []
    for i, w in enumerate(words or []):
        frag = normalize(w[2] if len(w) > 2 else w)
        for ch in frag:
            chars.append(ch)
            owner.append(i)
    return "".join(chars), owner


def find_matches(words, keywords, min_gap=2.0):
    """문구가 말해진 자리들 → [{'t0','t1','keyword','길이'}]

    같은 자리에서 두 키워드가 겹치면(예: '안녕하십니까' ⊂ '여러분 안녕하십니까')
    더 긴 쪽을 남깁니다.
    """
    if not words or not keywords:
        return []
    text, owner = transcript_of(words)
    if len(text) < 3 or not owner:
        return []
    out = []
    for kw in keywords:
        rx = keyword_regex(kw)
        if rx is None:
            continue
        for m in rx.finditer(text):
            a = max(0, min(m.start(), len(owner) - 1))
            b = max(0, min(m.end() - 1, len(owner) - 1))
            out.append({"t0": float(words[owner[a]][0]), "t1": float(words[owner[b]][1]),
                        "keyword": kw, "길이": len(m.group(0))})
    out.sort(key=lambda r: (r["t0"], -r["길이"]))
    picked = []
    for row in out:
        same = [i for i, p in enumerate(picked) if abs(row["t0"] - p["t0"]) < min_gap]
        if not same:
            picked.append(row)
            continue
        i = same[0]
        if row["길이"] > picked[i]["길이"]:
            picked[i] = row
    picked.sort(key=lambda r: r["t0"])
    return picked


def start_pad(keyword):
    """시작 문구 앞으로 조금 — 말이 시작되기 직전부터"""
    return 0.25


def end_pad(keyword):
    """끝 문구 뒤로 — 문장이 닫히는 말이면 조금만, 아니면 문장 끝까지"""
    return 0.4 if _CLOSED.search(normalize(keyword)) else 1.4


def pair_segments(starts, ends, total=None, min_len=12.0, max_len=300.0, limit=5):
    """시작 문구 → 그 뒤 첫 끝 문구로 짝지어 구간 만들기 (최대 limit 개)

    · 앞 구간이 끝난 뒤에서만 다음 구간을 찾습니다(방송 순서 그대로).
    · 너무 짧은 끝 문구(예: 바로 앞 리포트의 '기자입니다')는 건너뜁니다.
    """
    starts = sorted([s for s in (starts or []) if s.get("t0") is not None],
                    key=lambda r: r["t0"])
    ends = sorted([e for e in (ends or []) if e.get("t1") is not None],
                  key=lambda r: r["t1"])
    used = set()
    segs = []
    for s in starts:
        if len(segs) >= max(1, int(limit)):
            break
        if segs and s["t0"] < segs[-1]["end"] - 0.05:
            continue                        # 이미 잡은 구간 안의 문구
        pick = None
        for j, e in enumerate(ends):
            if j in used:
                continue
            dur = e["t1"] - s["t0"]
            if dur < min_len:
                if e["t0"] > s["t0"]:
                    used.add(j)             # 너무 가까운 끝 문구 — 이번만 건너뜀
                continue
            pick = (j, e)
            break
        if pick is None:
            continue
        j, e = pick
        used.add(j)
        start = max(0.0, s["t0"] - start_pad(s["keyword"]))
        end = e["t1"] + end_pad(e["keyword"])
        if end - start > max_len:
            end = start + max_len
        if total:
            end = min(end, float(total))
        if end - start < min_len:
            continue
        segs.append({"no": len(segs) + 1, "start": round(start, 2), "end": round(end, 2),
                     "시작문구": s["keyword"], "끝문구": e["keyword"], "찾음": True})
    return segs


def _nearest(edge, cuts, silences, tol, side):
    """edge 근처의 경계 하나 — 시작은 문구를 자르지 않게 앞쪽만, 끝은 뒤쪽만 먼저 본다."""
    best = None
    for prior, cands in ((0, cuts or ()), (1, silences or ())):
        for c in cands:
            try:
                c = float(c)
            except (TypeError, ValueError):
                continue
            d = c - float(edge)
            if side == "in":
                # 시작: edge 보다 앞(문구를 자르지 않음) — 0.15초까지는 뒤도 본다
                if not (-float(tol) <= d <= 0.15):
                    continue
                key = (0 if d <= 0 else 1, abs(d), prior)
            else:
                # 끝: edge 보다 뒤(말이 끝난 뒤) — 0.15초까지는 앞도 본다
                if not (-0.15 <= d <= float(tol)):
                    continue
                key = (0 if d >= 0 else 1, abs(d), prior)
            if best is None or key < best[0]:
                best = (key, c)
    return best[1] if best else float(edge)


def snap_segment(start, end, cuts=(), silences=(), tol=4.0, min_len=8.0):
    """찾은 구간을 화면 전환·무음 경계에 맞춤 → (시작, 끝, 바뀐 횟수)

    · 시작은 문구를 자르지 않도록 **앞쪽** 경계, 끝은 말이 끝난 **뒤쪽** 경계를 먼저 봅니다.
    · 화면 전환(cuts)을 무음(silences)보다 우선합니다.
    · 맞춘 뒤 너무 짧아지면 원래 값을 그대로 씁니다.
    """
    start, end = float(start), float(end)
    if not cuts and not silences:
        return start, end, 0
    ns = _nearest(start, cuts, silences, tol, "in")
    ne = _nearest(end, cuts, silences, tol, "out")
    if ne - ns < max(2.0, float(min_len)):
        return start, end, 0
    moved = int(abs(ns - start) > 1e-6) + int(abs(ne - end) > 1e-6)
    return round(ns, 2), round(ne, 2), moved


def find_segments(words, start_kw=None, end_kw=None, total=None,
                  limit=5, min_len=12.0, max_len=300.0):
    """받아쓴 단어 + 키워드 → 구간 목록 (스냅 전)"""
    starts = find_matches(words, start_kw if start_kw is not None
                          else split_keywords(DEFAULT_START_KEYWORDS))
    ends = find_matches(words, end_kw if end_kw is not None
                        else split_keywords(DEFAULT_END_KEYWORDS))
    return pair_segments(starts, ends, total=total, min_len=min_len,
                         max_len=max_len, limit=limit)
