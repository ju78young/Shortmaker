# -*- coding: utf-8 -*-
"""기사 ↔ 영상 음성 매칭 엔진 (v1.4.2 부터)

방송 원고는 앵커가 그대로 읽지 않습니다. 조사를 바꾸고, 숫자를 조금 다르게 말하고,
문장 순서를 살짝 섞습니다. 그래서 **문장 통째 비교**로는 엉뚱한 곳을 잡기 쉽습니다.

여기서는 세 가지를 함께 씁니다.
  1) 핵심 낱말 가중치 — 숫자·고유명사·긴 낱말에 무게를 더 주고, 흔한 말(있다·밝혔습니다…)은 뺍니다.
     낱말 묶음을 영상 음성 위에서 **창(window)** 으로 밀어 보며 가장 잘 겹치는 자리를 찾습니다.
  2) 순차(단조) 제약 — 구간 1 → 2 → 3 … 순서대로만 찾습니다. 앞 구간이 끝난 뒤에서만
     다음 구간을 찾으므로, 뒤 꼭지에 비슷한 말이 있어도 앞으로 튀지 않습니다.
  3) 경계 스냅 — 찾은 시작·끝에서 가까운 **화면 전환(scene cut)·무음 경계**가 있으면
     그 지점으로 맞춥니다(±4초 안에서만).

표준 라이브러리만 씁니다 — 검사(tests_v142)에서 그대로 부를 수 있게.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 낱말 쪼개기
# 조사 — 낱말 끝에 붙어 뜻을 바꾸지 않는 것들 (긴 것부터)
_PARTICLE = ("으로서", "으로써", "이라고", "라고는", "에서는", "에게서", "부터는",
             "으로", "에서", "에게", "까지", "부터", "보다", "처럼", "라고", "라는",
             "이나", "거나", "하고", "이랑", "랑은",
             "은", "는", "이", "가", "을", "를", "에", "의", "도", "와", "과", "로",
             "만", "랑", "야", "아", "께")
# 흔해서 구간을 가르는 데 도움이 안 되는 말
STOPWORDS = {
    "그리고", "그러나", "하지만", "그런데", "또한", "이제", "지금", "오늘", "어제", "내일",
    "여기", "저기", "거기", "이것", "저것", "그것", "이런", "저런", "그런", "어떤", "무슨",
    "우리", "저희", "여러분", "기자", "앵커", "뉴스", "방송", "보도", "취재", "현장",
    "있다", "없다", "합니다", "했습니다", "입니다", "됩니다", "있습니다", "없습니다",
    "밝혔습니다", "전했습니다", "말했습니다", "보도했습니다", "기자입니다", "했다", "한다",
    "하는", "하고", "해서", "하며", "라고", "면서", "지만", "는데", "것으로", "것이",
    "때문", "대해", "대한", "통해", "위해", "그", "이", "저", "것", "수", "등", "더",
}
# 숫자 + 단위는 아주 좋은 단서입니다 (예: 3명, 120억, 4.5%)
_UNIT = ("명", "건", "개", "억", "만", "천", "원", "달러", "톤", "대", "곳", "차례", "%",
         "퍼센트", "개월", "년", "월", "일", "시간", "분", "초", "킬로", "미터")
_TOKEN_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?[가-힣%]*|[A-Za-z]{2,}[0-9]*|[가-힣]{2,}")

# ---------------------------------------------------------------- 받아쓰기 보정 (v1.4.9)
# Whisper 는 방송사 이름과 숫자를 다르게 적습니다. 기사에는 '120억' 이라 적혀 있는데
# 음성에는 '백이십억' 이라고 말해지거나, 'UBC' 를 '유비씨·유비시' 로 적습니다.
# 그대로 두면 가장 센 단서(숫자·고유명사)를 통째로 놓치므로, **양쪽 글을 같은 표기로**
# 바꾼 뒤 비교합니다. (기사·음성 모두 이 함수를 거치므로 방향은 상관없습니다)
_ALIASES = (
    (re.compile(r"유비씨|유비시|유비 씨|유비\s*씨", re.I), "ubc"),
    (re.compile(r"케이\s*비\s*에스", re.I), "kbs"),
    (re.compile(r"엠\s*비\s*씨", re.I), "mbc"),
    (re.compile(r"에스\s*비\s*에스", re.I), "sbs"),
    (re.compile(r"와이\s*티\s*엔", re.I), "ytn"),
    (re.compile(r"오\s*비\s*에스", re.I), "obs"),
    (re.compile(r"케이\s*엔\s*엔", re.I), "knn"),
)
_NUMERAL = "영일이삼사오육칠팔구십백천만억조"
_NUMERAL_RUN = re.compile("[영일이삼사오육칠팔구십백천만억조]{2,}")
# 숫자 뒤에 올 수 있는 말 — 단위·조사·문장부호. 이 밖의 한글이 붙으면 낱말로 봅니다
# ('천천히'·'이만큼' 같은 말을 숫자로 바꾸지 않도록)
_NUM_FOLLOW = set(" 	\n.,!?%~·…-–—()[]{}<>\"'`/\\|원명건개배위분초시월년일대곳차례톤달러"
                  "퍼센트킬로미터리그루채권층개월주년도까지부터에서은는이가을를의와과로")
_DIGIT = {"영": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7,
          "팔": 8, "구": 9}
_SMALL_UNIT = {"십": 10, "백": 100, "천": 1000}
_BIG_UNIT = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
_STRONG_UNIT = ("십", "백", "천", "억", "조")


def korean_number(run):
    """'백이십억' → 12000000000 · 숫자가 아니면 None (v1.4.9)

    '이만'·'삼삼' 처럼 숫자로 보기 어려운 짧은 낱말은 부르는 쪽에서 거릅니다.
    """
    total, section, cur, used = 0, 0, 0, False
    for ch in str(run or ""):
        if ch in _DIGIT:
            cur = _DIGIT[ch]
        elif ch in _SMALL_UNIT:
            section += (cur or 1) * _SMALL_UNIT[ch]
            cur, used = 0, True
        elif ch in _BIG_UNIT:
            section += cur
            total += (section or 1) * _BIG_UNIT[ch]
            section, cur, used = 0, 0, True
        else:
            return None
    total += section + cur
    return total if used else None


def _replace_numerals(text):
    """한글 숫자 → 아라비아 숫자 ('백이십억 원' → '120억 원') — 애매한 낱말은 그대로"""
    src = str(text or "")
    out, pos = [], 0
    for m in _NUMERAL_RUN.finditer(src):
        run = m.group(0)
        # 앞에 한글이 붙어 있으면 낱말의 일부 ('천천히' 등)
        if m.start() > 0 and re.fullmatch(r"[가-힣]", src[m.start() - 1]):
            continue
        nxt = src[m.end():m.end() + 1]
        if nxt and nxt not in _NUM_FOLLOW and not nxt.isdigit():
            continue
        # '이만'·'삼삼' 처럼 자리 단위(십·백·천·억·조)가 없으면 낱말일 수 있어 그대로
        if not any(u in run for u in _STRONG_UNIT):
            continue
        n = korean_number(run)
        if n is None:
            continue
        # '백이십억' → '120억' (기사에 적힌 '120억' 과 같은 표기로) — 큰 단위는 남깁니다
        text_out = str(n)
        if run[-1] in _BIG_UNIT and run.count(run[-1]) == 1 and not any(
                ch in _BIG_UNIT for ch in run[:-1]):
            head = korean_number(run[:-1])
            if head is None and len(run[:-1]) == 1 and run[0] in _DIGIT:
                head = _DIGIT[run[0]]
            if head is not None and head < 10000:
                text_out = f"{head}{run[-1]}"
        out.append(src[pos:m.start()])
        out.append(text_out)
        pos = m.end()
    out.append(src[pos:])
    return "".join(out)


def normalize_text(text):
    """비교 전 글 다듬기 — 방송사 이름·한글 숫자를 같은 표기로 (v1.4.9)"""
    out = str(text or "")
    for pat, repl in _ALIASES:
        out = pat.sub(repl, out)
    return _replace_numerals(out)


def _strip_particle(tok):
    """'부산시에서는' → '부산시' 처럼 조사를 떼어 냅니다 (2글자 아래로는 안 됨)"""
    if len(tok) <= 2 or not re.fullmatch(r"[가-힣]+", tok):
        return tok
    for end in _PARTICLE:
        if tok.endswith(end) and len(tok) - len(end) >= 2:
            return tok[:-len(end)]
    return tok


def content_tokens(text):
    """글 → 비교할 낱말 목록 (조사 제거 · 흔한 말 제외 · 소문자 · 받아쓰기 보정)"""
    out = []
    for raw in _TOKEN_RE.findall(normalize_text(text)):
        tok = _strip_particle(raw).lower()
        if not tok or tok in STOPWORDS or len(tok) < 2:
            continue
        out.append(tok)
    return out


def token_weight(tok):
    """낱말 무게 — 숫자 3.0 · 고유명사(길고 처음 보는 말) 1.6 · 보통 1.0"""
    tok = str(tok or "")
    if re.search(r"[0-9]", tok):
        return 3.0
    if len(tok) >= 4:
        return 1.6
    return 1.0


def bag_of(text, limit=None):
    """글 → {낱말: 무게} (같은 낱말은 한 번만, 가장 센 무게로)"""
    bag = {}
    toks = content_tokens(text)
    if limit:
        toks = toks[:limit]
    for tok in toks:
        w = token_weight(tok)
        if w > bag.get(tok, 0.0):
            bag[tok] = w
    return bag


def transcript_tokens(words):
    """[(시작, 끝, 글자)] → [낱말], [단어 번호]"""
    toks, owner = [], []
    for i, w in enumerate(words or []):
        for tok in content_tokens(str(w[2] if len(w) > 2 else w)):
            toks.append(tok)
            owner.append(i)
    return toks, owner


def _present(bag, universe):
    """영상 전체에 한 번이라도 나온 기사 낱말만 남깁니다.

    앵커가 숫자를 다르게 읽거나 Whisper 가 고유명사를 틀리면, 그 낱말은 영상 어디에도
    없습니다. 그런 낱말까지 '못 맞았다'로 세면 점수가 바닥나므로 분모에서 뺍니다.
    """
    out = {}
    for tok, weight in bag.items():
        if tok in universe:
            out[tok] = weight
            continue
        for other in universe:
            if len(tok) >= 3 and (tok in other or other in tok):
                out[tok] = weight
                break
    return out


def _hit(bag, window):
    """창 안의 낱말과 기사 낱말이 얼마나 겹치는지 — 앞부분만 겹쳐도 조금 인정"""
    total = sum(bag.values()) or 1.0
    got = 0.0
    matched = []
    for tok, weight in bag.items():
        if tok in window:
            got += weight
            matched.append(tok)
            continue
        # '부산시' 와 '부산' 처럼 한쪽이 다른 쪽을 품는 경우 — 60%만 인정
        for other in window:
            if len(tok) >= 3 and (tok in other or other in tok):
                got += weight * 0.6
                matched.append(tok)
                break
    return got / total, matched


def best_window(bag, words, after=0.0, span_words=None, min_score=0.28):
    """기사 낱말 묶음이 영상 어디에서 말해졌는지 — 가장 잘 겹치는 창

    창 길이는 **기사 낱말 수에 맞춰** 잡습니다(낱말 수 × 1.6, 8~48낱말). 넓게 잡으면
    짧은 영상에서 영상 전체가 한 창에 들어와 엉뚱한 곳이 1.0 점을 받습니다.
    v1.4.2 — 낱말 위치와 단어 위치를 섞지 않도록 고쳤습니다(시작 시각이 뒤로 밀리던 원인).

    돌려주는 값: {'start','end','score','matched','index'} 또는 None
    """
    if not bag or not words:
        return None
    toks, owner = transcript_tokens(words)
    if len(toks) < 3:
        return None
    # after(초) 뒤에서 시작하는 첫 낱말 위치
    start_tok = 0
    for j, w_i in enumerate(owner):
        if float(words[w_i][1]) >= float(after or 0.0):
            start_tok = j
            break
    else:
        return None
    if span_words is None:
        span_words = max(8, min(48, int(len(bag) * 1.6) + 4))
    span = max(6, min(int(span_words), max(6, len(toks) - start_tok)))
    universe = set(toks)
    bag = _present(bag, universe)
    if not bag:
        return None
    fuzzy = [t for t in bag if len(t) >= 3]
    best = None
    for i in range(start_tok, len(toks)):
        hi = min(len(toks), i + span)
        window = set(toks[i:hi])
        if not window:
            break
        ids = []
        for j in range(i, hi):
            tok = toks[j]
            hit = tok in bag
            if not hit:
                for t2 in fuzzy:
                    if t2 in tok or tok in t2:
                        hit = True
                        break
            if hit:
                ids.append(j)
        if not ids:
            continue
        score, matched = _hit(bag, window)
        if score < min_score:
            continue
        if len(matched) < 2 and not any(len(m) >= 4 for m in matched):
            continue
        w0, w1 = owner[ids[0]], owner[ids[-1]]
        cand = {"start": float(words[w0][0]), "end": float(words[w1][1]),
                "score": round(score, 3), "matched": matched, "index": i}
        # 점수가 비슷하면 **앞에 나온 것**을 고릅니다 (방송은 앞에서부터 이어지므로).
        key_new = (round(cand["score"] * 20) / 20, -cand["start"], len(matched))
        if best is None:
            best = cand
        else:
            key_old = (round(best["score"] * 20) / 20, -best["start"], len(best["matched"]))
            if key_new > key_old:
                best = cand
    return best


def estimate_duration(text, chars_per_sec=5.2, minimum=20.0, maximum=240.0):
    """끝 문장을 못 찾았을 때 — 본문 글자 수로 대략의 길이(초)"""
    n = len(re.sub(r"\s", "", str(text or "")))
    return max(minimum, min(maximum, n / chars_per_sec + 4.0))


def top_candidates(bag, words, after=0.0, span_words=None, limit=3, min_score=0.08):
    """기사 낱말과 가장 잘 겹치는 창 상위 N개 — 못 찾았을 때 사용자가 고를 후보 (v1.4.4)

    돌려주는 값: [{'start','end','score'}, ...] (점수 높은 순, 서로 너무 가까운 것은 하나만)
    """
    if not bag or not words:
        return []
    toks, owner = transcript_tokens(words)
    if len(toks) < 3:
        return []
    start_tok = 0
    for j, w_i in enumerate(owner):
        if float(words[w_i][1]) >= float(after or 0.0):
            start_tok = j
            break
    if span_words is None:
        span_words = max(8, min(48, int(len(bag) * 1.6) + 4))
    span = max(6, min(int(span_words), max(6, len(toks) - start_tok)))
    bag = _present(bag, set(toks))
    if not bag:
        return []
    got = []
    for i in range(start_tok, max(start_tok + 1, len(toks) - 1)):
        hi = min(len(toks), i + span)
        window = set(toks[i:hi])
        if not window:
            break
        score, matched = _hit(bag, window)
        if score < float(min_score) or len(matched) < 2:
            continue
        a = float(words[owner[i]][0])
        b = float(words[owner[hi - 1]][1])
        if b - a < 4.0:
            continue
        got.append({"start": round(a, 2), "end": round(b, 2), "score": round(score, 3)})
    got.sort(key=lambda c: (-c["score"], c["start"]))
    out = []
    for c in got:
        if all(abs(c["start"] - o["start"]) > 8.0 or abs(c["end"] - o["end"]) > 8.0 for o in out):
            out.append(c)
        if len(out) >= int(limit):
            break
    return out


# ---------------------------------------------------------------- 경계 스냅
SNAP_TOL = 4.0          # 찾은 시각에서 이만큼 안에 있는 경계로만 옮깁니다


def snap_point(t, candidates, tol=4.0):
    """t 에서 tol 초 안에서 가장 가까운 경계. 없으면 t 그대로."""
    best = None
    for c in candidates or []:
        try:
            c = float(c)
        except (TypeError, ValueError):
            continue
        d = abs(c - float(t))
        if d <= tol and (best is None or d < best[1]):
            best = (c, d)
    return best[0] if best else float(t)


def snap_range(start, end, cuts=(), silences=(), tol=4.0, min_gap=2.0):
    """찾은 시작·끝을 화면 전환·무음 경계에 맞춥니다.

    · 시작·끝 모두 '가장 가까운 경계'로 옮기되 tol 초를 넘지 않습니다.
    · 화면 전환(cuts)을 무음(silences)보다 우선합니다 — 방송은 화면이 바뀌며 꼭지가 시작됩니다.
    · 옮긴 뒤 구간이 min_gap 초보다 짧아지면 원래 값을 그대로 씁니다.
    돌려주는 값: (시작, 끝, 바뀐 횟수)
    """
    start, end = float(start), float(end)
    if not cuts and not silences:
        return start, end, 0
    first = list(cuts) + list(silences)
    new_start = snap_point(start, first, tol)
    # 컷이 tol 안에 있으면 컷을 우선
    snapped_start = snap_point(start, cuts, tol)
    if snapped_start == start and new_start != start:
        snapped_start = new_start
    new_end = snap_point(end, first, tol)
    snapped_end = snap_point(end, cuts, tol)
    if snapped_end == end and new_end != end:
        snapped_end = new_end
    changed = int(abs(snapped_start - start) > 1e-6) + int(abs(snapped_end - end) > 1e-6)
    if snapped_end - snapped_start < min_gap:
        return start, end, 0
    return round(snapped_start, 2), round(snapped_end, 2), changed


def spread_cuts(points, tol=4.0, limit=60):
    """경계 후보가 너무 많으면 tol 간격으로 줄입니다 (먼 곳은 버림)"""
    out = []
    for p in sorted(float(x) for x in points or []):
        if not out or p - out[-1] > tol * 0.5:
            out.append(p)
        if len(out) >= limit:
            break
    return out
