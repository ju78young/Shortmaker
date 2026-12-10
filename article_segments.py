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
# v1.5.1 — 앞뒤 15프레임(±0.5초) 여유를 **없앴습니다**(기본 0프레임).
#   여유를 주면 구간 끝 뒤에 다음 화면(다음 뉴스·CG)이 잠깐 비쳐 사용자가 빼 달라고 했습니다.
#   이제 매칭된 첫 낱말·끝 낱말의 시각과 화면 전환 경계에 정확히 맞춰 자릅니다.
#   (`frame_pad_seconds(fps, frames)` 는 다른 계산·검사 호환용으로 남겨 둡니다)
FRAME_PAD = 0
MIN_RATIO = 0.5                # 문장이 이만큼은 맞아야 '찾았다'로 봄
# v1.5.0 — 앵커(문장) 후보로 인정할 최소 일치율. 화면의 '일치율 하한'으로 바꿔
#   다시 판정할 수 있습니다(음성 인식은 다시 하지 않고 저장된 결과로만).
HIT_RATIO = 0.34
HIT_RATIO_MIN = 0.15
HIT_RATIO_MAX = 0.85
# v1.5.3 — 다음 기사를 찾을 때 직전 구간 끝에서 이만큼(초)까지 물러나 검색합니다.
#   1번 끝이 몇 초 늦게 잡혀도 2번 첫 문장이 검색 범위에서 빠지지 않습니다.
FLOOR_BACKUP = 15.0
# v1.5.7 — 구간 겹침 차단. 방송 리포트는 **한 번에 한 기사**만 나가므로, 앞 기사에서
#   찾은 시간대를 다음 기사가 다시 차지하면 그건 잘못 찾은 것입니다(사용자 보고:
#   "매칭에서 중복시간 체크되고 있네"). 그래서 다음 기사 후보가 앞 구간과
#   이만큼(초) 넘게, 또는 짧은 구간에서 이 비율 넘게 겹치면 채택하지 않습니다.
OVERLAP_TOL = 5.0            # 겹침 허용(초) — 이보다 크면 다른 자리로 봅니다
OVERLAP_RATIO = 0.20         # 구간 길이의 20% 넘게 겹쳐도 다른 자리로 봅니다
OVERLAP_EPS = 0.2            # 경계를 맞출 때 남기는 틈(초) — 붙어 있는 것도 겹침으로 봄
# v2.1.0 — 구간 경계 최소 간격(초). 사용자 보고:
#   "첫번째 끝 3:20 == 두번째 시작 3:20" — 앞 구간 끝에서 0.06초만 빼고 자르면
#   초 단위 표시·컷에서 두 구간이 같은 시각에 물려, 앞 기사 끝과 다음 기사 시작이 겹칩니다.
#   이제 앞 구간 끝과 뒤 구간 시작을 **최소 1초** 떨어뜨립니다(표시도 3:19 / 3:20 처럼 갈립니다).
MIN_BOUNDARY_GAP = 0.1
# 구간이 이보다 짧아지면 차라리 뒤 구간을 '못 찾음'으로 내립니다(4초 토막 방지)
MIN_ALIVE = 4.0


def frame_pad_seconds(fps=None, frames=FRAME_PAD):
    """15프레임 = 몇 초인가 — 실제 fps 를 쓰고, 모르면 30fps 로 봅니다 (v1.4.9)"""
    try:
        f = float(fps or 0.0)
    except (TypeError, ValueError):
        f = 0.0
    if f <= 0.0:
        f = 30.0
    return float(frames) / max(1.0, f)


def overlap_seconds(a_start, a_end, b_start, b_end):
    """두 구간이 겹치는 길이(초) — 안 겹치면 0 (v1.5.7)"""
    try:
        lo = max(float(a_start), float(b_start))
        hi = min(float(a_end), float(b_end))
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, hi - lo)


def find_overlap(start, end, used, tol=OVERLAP_TOL, ratio=OVERLAP_RATIO):
    """이 자리가 앞서 확정한 구간(used)과 '너무' 겹치는지 → 겹친 구간 dict 또는 None

    돌려주는 값: {'구간': (앞구간 시작, 끝), '겹침': 초, '비율': 0~1, '이유': 한 줄}
    · tol 초를 넘게 겹치거나, 구간 길이의 ratio 를 넘게 겹치면 '너무 겹친다'로 봅니다.
    """
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return None
    span = max(0.1, end - start)
    worst = None
    for rng in used or []:
        try:
            rs, re_ = float(rng[0]), float(rng[1])
        except (TypeError, ValueError, IndexError):
            continue
        ov = overlap_seconds(start, end, rs, re_)
        if ov <= 0.0:
            continue
        share = ov / span
        if ov > float(tol) or share > float(ratio):
            if worst is None or ov > worst["겹침"]:
                worst = {"구간": (rs, re_), "겹침": round(ov, 2), "비율": round(share, 3)}
    if worst is not None:
        a, b = worst["구간"]
        worst["이유"] = (f"앞 구간({clock(a)} ~ {clock(b)})과 {worst['겹침']:.0f}초 겹쳐 "
                         "제외됨 — 다른 시간대에서 찾지 못했습니다")
    return worst


def words_outside(words, used, pad=0.3):
    """음성 낱말 중 앞서 확정한 구간(used) 안에 든 것을 뺀 목록 (v1.5.7)

    낱말 시각은 절대 시각이므로, 이 목록으로 다시 찾은 결과도 그대로 쓸 수 있습니다.
    """
    blocked = []
    for rng in used or []:
        try:
            blocked.append((float(rng[0]) - float(pad), float(rng[1]) + float(pad)))
        except (TypeError, ValueError, IndexError):
            continue
    if not blocked:
        return list(words or [])
    out = []
    for w in words or []:
        try:
            t = float(w[0])
        except (TypeError, ValueError, IndexError):
            continue
        if any(a <= t <= b for a, b in blocked):
            continue
        out.append(w)
    return out


def free_candidates(cands, used):
    """후보 목록에서 앞 구간과 겹치는 자리만 걸러 냅니다 (v1.5.7)"""
    out = []
    for c in cands or []:
        try:
            a = float(c.get("start"))
            b = float(c.get("end"))
        except (TypeError, ValueError):
            continue
        if find_overlap(a, b, used):
            continue
        out.append(c)
    return out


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


# ================================================================ 기사 칸 나누기 (v1.5.3)
# 왜 나눴나
#   v1.5.2 까지는 기사 입력이 큰 글칸 하나였고 '첫 줄 = 유튜브 제목, 나머지 = 본문'
#   규칙이었습니다. 그래서 아나운서 첫 멘트 + 끝 멘트 **두 줄만** 넣으면 첫 줄이
#   제목으로 빠져 끝 멘트 한 줄만 남았고, 그 한 문장이 말해진 3초만 구간으로 잡혔습니다.
#   이제 화면에서 칸을 나누고, 저장하는 글에도 표를 붙여 어느 줄이 무엇인지 남깁니다.
TITLE_TAG = "[유튜브 제목]"
START_TAG = "[시작 문장]"
END_TAG = "[끝 문장]"
BODY_TAG = "[기사 본문]"

_ATAG = re.compile(r"^\s*[\[【]\s*(유튜브\s*제목|제목|시작\s*문장|첫\s*멘트|시작|"
                   r"끝\s*문장|마지막\s*멘트|끝|기사\s*본문|본문)\s*[\]】]\s*(.*)$")
_ATAG_KEY = {"유튜브제목": "제목", "제목": "제목", "시작문장": "시작", "첫멘트": "시작",
             "시작": "시작", "끝문장": "끝", "마지막멘트": "끝", "끝": "끝",
             "기사본문": "본문", "본문": "본문"}


def article_fields(text):
    """기사 글 → {'제목','시작','끝','본문','구조'} (v1.5.3)

    · 화면에서 저장한 글은 `[유튜브 제목]`·`[시작 문장]`·`[끝 문장]`·`[기사 본문]` 표로
      어느 칸의 글인지 남깁니다 — 프로그램이 다시 읽을 때 헷갈리지 않습니다.
    · 표가 없는 예전 글은 지금까지의 규칙 그대로(첫 줄 = 제목, 나머지 = 본문) 읽습니다.
    """
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return {"제목": "", "시작": "", "끝": "", "본문": "", "구조": False}
    parts = {"제목": [], "시작": [], "끝": [], "본문": []}
    cur, seen = None, False
    for line in raw.split("\n"):
        m = _ATAG.match(line)
        if m:
            cur, seen = _ATAG_KEY[re.sub(r"\s+", "", m.group(1))], True
            if m.group(2).strip():
                parts[cur].append(m.group(2).strip())
            continue
        if cur is None:
            continue                    # 표 앞에 붙은 줄은 무시 (제목·머리말)
        parts[cur].append(line.rstrip())
    if not seen:
        title, body = article_lines(raw)
        return {"제목": title, "시작": "", "끝": "", "본문": body, "구조": False}
    out = {}
    for k, rows in parts.items():
        if k == "본문":
            out[k] = "\n".join(rows).strip()
        else:
            out[k] = " ".join(x.strip() for x in rows if x.strip())
    out["구조"] = True
    return out


def format_article_text(title="", start="", end="", body=""):
    """나뉜 칸 → 저장할 글 (v1.5.3) — 빈 칸은 표를 만들지 않습니다."""
    def flat(v):
        return " ".join(str(v or "").split())
    rows = []
    if flat(title):
        rows.append(f"{TITLE_TAG} {flat(title)}")
    if flat(start):
        rows.append(f"{START_TAG} {flat(start)}")
    if flat(end):
        rows.append(f"{END_TAG} {flat(end)}")
    body = str(body or "").strip()
    if body:
        rows.append(BODY_TAG)
        rows.append(body)
    return "\n".join(rows)


# 기사 칸의 옛 이름 — 화면(mode_ui)이 같은 이름으로 읽고 씁니다
def split_fields(text):
    """기사 글 → (제목, 시작, 끝, 본문) — 화면이 칸을 채울 때 (v1.5.3)"""
    f = article_fields(text)
    return f["제목"], f["시작"], f["끝"], f["본문"]


def article_title(text):
    """제목 — [유튜브 제목] 칸, 없으면 본문 첫 문장·시작 문장. 예전 글은 첫 줄."""
    f = article_fields(text)
    if f.get("구조"):
        got = (f.get("제목") or "")
        if not got and f.get("본문"):
            ss = sentences(f["본문"])
            got = ss[0] if ss else ""
        if not got:
            got = f.get("시작") or f.get("끝") or ""
        return " ".join(got.split())[:100]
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
    """제목 줄(첫 줄)을 뺀 본문 — 제목은 영상에서 읽지 않으므로 대조하지 않습니다

    v1.5.3 — 칸을 나눠 저장한 글은 [기사 본문] 칸만 씁니다(없으면 시작·끝 문장).
    """
    f = article_fields(text)
    if f.get("구조"):
        return (f.get("본문")
                or " ".join(x for x in (f.get("시작"), f.get("끝")) if x))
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
                   sequential=True, fps=None, pad_frames=FRAME_PAD, hit_ratio=None,
                   progress=None):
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
                                hit_ratio=hit_ratio, progress=progress)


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
                max_sents=6, candidates=4, hit_ratio=HIT_RATIO, sents=None):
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
    sents = list(sents)[:max_sents] if sents else sentences(_body(text))[:max_sents]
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

    v1.5.3 — 화면에서 칸을 나눠 저장한 글(제목·시작·끝·본문)은 `_plan_structured` 로
             먼저 잡습니다. 시작 칸과 끝 칸이 따로 있으면 첫 줄을 제목으로 날리지 않고
             각각의 문장을 그대로 앵커로 씁니다.

    돌려주는 값은 v1.4.7 과 같습니다 — 찾음/start/end/score/첫문장찾음/끝문장찾음/후보/이유
    """
    hit_ratio = HIT_RATIO if hit_ratio is None else max(HIT_RATIO_MIN, min(HIT_RATIO_MAX,
                                                                          float(hit_ratio)))
    fields = article_fields(text)
    if fields.get("구조"):
        got = _plan_structured(fields, words, floor=floor, min_len=min_len,
                               max_len=max_len, max_sents=max_sents,
                               candidates=candidates, hit_ratio=hit_ratio)
        if got is not None:
            return got
    anchor = _plan_anchors(text, words, floor=floor, max_len=max_len, hit_ratio=hit_ratio)
    chain = _plan_chain(text, words, floor=floor, min_len=min_len, max_len=max_len,
                        max_sents=max_sents, candidates=candidates, hit_ratio=hit_ratio)
    if anchor and (not chain.get("찾음") or
                   anchor["score"] >= float(chain.get("score") or 0.0) - 0.06):
        return anchor
    return chain


def _short_guard(min_len=8.0):
    """이보다 짧은 구간은 확정하지 않습니다 — 끝 멘트 몇 초만 잘리는 것을 막는 하한

    뉴스 리포트 한 꼭지는 보통 30초~3분입니다. 5초짜리 구간은 시작을 못 찾고 끝 문장만
    잡힌 경우이므로, 구간으로 확정하지 않고 후보로 돌려 사용자가 고르게 합니다 (v1.5.3).
    """
    try:
        return max(5.0, float(min_len) * 0.6)
    except (TypeError, ValueError):
        return 5.0


def _fields_miss(why, head="", tail="", cands=(), start=None, end=None,
                 score=0.0, hit=0.0):
    """나뉜 기사 칸 → '못 찾음' 결과 (같은 모양) — 후보·이유를 함께"""
    return {"찾음": False, "start": start, "end": end, "score": round(float(score), 3),
            "첫문장찾음": False, "끝문장찾음": False, "문장": [],
            "후보": list(cands or []), "문장수": 0, "전체문장": 0,
            "앵커": "나뉜 입력(제목·시작·끝·본문)", "시작앵커": head, "끝앵커": tail,
            "시작일치": round(float(hit), 3), "끝일치": 0.0, "경쟁": None,
            "이유": why}


def _end_only_candidates(tail, body, words, floor=0.0, hit_ratio=HIT_RATIO):
    """끝 문장만 아는 자리 → 본문 길이만큼 앞을 잡은 후보 (3초짜리 대신)

    시작 문장을 못 찾았을 때 쓰는 **후보**입니다. 구간으로 확정하지는 않습니다.
    """
    span = am.estimate_duration(body or tail, minimum=25.0, maximum=180.0)
    out = []
    for hs, he, hr in phrase_hits(tail, words, min_ratio=hit_ratio, limit=4):
        if float(he) < float(floor) - 1.0:
            continue
        out.append({"start": round(max(float(floor), float(he) - span), 2),
                    "end": round(float(he), 2), "score": round(float(hr), 3),
                    "왜": (f"끝 문장 {int(round(float(hr) * 100))}% 일치 — 끝 자리만 찾았습니다"
                           f"(시작은 본문 길이로 어림)")})
        if len(out) >= 3:
            break
    return out


def _plan_structured(fields, words, floor=0.0, min_len=8.0, max_len=300.0,
                     max_sents=6, candidates=4, hit_ratio=HIT_RATIO):
    """나뉜 기사 칸(제목·시작·끝·본문) → 구간 (v1.5.3)

    · [시작 문장]과 [끝 문장]을 **각각 따로** 찾아 [시작의 시작 ~ 끝의 끝] 로 잡습니다.
      두 번째 줄을 제목으로 빼먹지 않습니다.
    · [시작 문장]을 못 찾았으면 **끝 문장만으로 짧은 구간을 확정하지 않습니다.**
      본문이 있으면 본문 문장이 차례대로 이어지는 자리만 대신 쓰고, 아니면 후보로 넘깁니다.
    · [기사 본문]만 넣어도 되고, 본문 + 시작·끝을 함께 넣으면 시작·끝을 앵커로 씁니다.
    돌려주는 값은 plan_article 과 같습니다. 쓸 칸이 아예 없으면 None(예전 방식으로).
    """
    body = str(fields.get("본문") or "").strip()
    head = str(fields.get("시작") or "").strip()
    tail = str(fields.get("끝") or "").strip()
    ss = [s for s in sentences(body) if len(normalize(s)) >= 2] if body else []
    if not head and ss:
        head = ss[0] if len(ss) < 3 else " ".join(ss[:2])
    if not tail and ss:
        tail = ss[-1] if len(ss) < 3 else " ".join(ss[-2:])
    if not normalize(head) and not normalize(tail):
        return None                      # 아무 칸도 안 썼다 — 예전 방식으로
    guard = _short_guard(min_len)
    if not normalize(head):
        # 시작 문장이 비었다 → 구간을 확정하지 않고 후보만 (끝 멘트 3초 구간 방지)
        return _fields_miss("시작 문장이 없어 구간을 확정하지 않았습니다 — "
                            "[시작 문장] 칸에 아나운서 첫 멘트를 넣어 주세요",
                            head=head, tail=tail,
                            cands=_end_only_candidates(tail, body, words, floor=floor,
                                                       hit_ratio=hit_ratio))

    got = _anchor_plan(head, tail or head, words, floor=floor, max_len=max_len,
                       hit_ratio=hit_ratio)
    chain = None
    if len(ss) >= 2:
        chain = _plan_chain(body, words, floor=floor, min_len=min_len, max_len=max_len,
                            max_sents=max_sents, candidates=candidates,
                            hit_ratio=hit_ratio, sents=ss)
    hr = float(got.get("첫") or 0.0) if got else 0.0
    tr = float(got.get("끝") or 0.0) if got else 0.0
    tail_found = bool(got.get("끝문장")) if got else False

    if got and hr >= 0.40:
        start0 = max(float(floor), float(got["start"]) - 0.4) if floor else \
            max(0.0, float(got["start"]) - 0.4)
        end0 = float(got["end"])
        if not tail_found:
            # 시작만 찾았거나 시작=끝이면 본문 글자 수로 끝을 어림
            est = am.estimate_duration(body or tail or head, minimum=15.0,
                                      maximum=max_len)
            end0 = max(end0, start0 + est)
        if (not tail_found and chain and chain.get("찾음")
                and chain.get("첫문장찾음") is not False
                and abs(float(chain.get("start") or 0.0) - start0) <= 12.0
                and float(chain.get("end") or 0.0) > end0):
            end0 = float(chain["end"])          # 본문 문장이 이어지면 그 끝을 씁니다
        if end0 - start0 < guard and not (tail_found and hr >= 0.55):
            return _fields_miss(
                f"구간이 {max(0.0, end0 - start0):.0f}초로 너무 짧게 잡혔습니다 — "
                "시작·끝 문장을 확인하거나 기사 본문을 넣어 주세요",
                head=head, tail=tail, cands=_end_only_candidates(tail or head, body, words,
                                                                 floor=floor,
                                                                 hit_ratio=hit_ratio),
                start=round(start0, 2), end=round(end0, 2), hit=hr)
        score = 0.55 * hr + 0.35 * tr + (0.10 if tail_found else 0.0)
        rival = got.get("경쟁")
        out = {"찾음": True, "start": round(start0, 2), "end": round(end0, 2),
               "score": round(score, 3), "첫문장찾음": True, "끝문장찾음": tail_found,
               "문장": [], "후보": [], "문장수": 0, "전체문장": len(ss),
               "앵커": "나뉜 입력(제목·시작·끝·본문)", "시작앵커": head, "끝앵커": tail or head,
               "시작일치": round(hr, 3), "끝일치": round(tr, 3) if tail_found else 0.0,
               "경쟁": rival, "최소길이예외": bool(tail_found and hr >= 0.40)}
        cands = []
        for (hs, he, h2) in (got.get("모든시작") or []):
            if any(abs(float(hs) - float(c["start"])) <= 3.0 for c in cands):
                continue
            cands.append({"start": round(float(hs), 2), "end": round(float(he), 2),
                          "score": round(float(h2), 3),
                          "왜": f"시작 문장 {int(round(float(h2) * 100))}% 일치"})
            if len(cands) >= 3:
                break
        out["후보"] = cands
        return out

    # 시작 문장을 못 찾았거나 일치율이 낮다 — 본문 문장이 이어지는 자리만 대신 사용
    if chain and chain.get("찾음") and int(chain.get("문장수") or 0) >= 2:
        out = dict(chain)
        out["앵커"] = "나뉜 입력 — 시작 문장을 못 찾아 본문 문장으로 잡음"
        out["시작앵커"], out["끝앵커"] = head, tail or head
        out["첫문장찾음"] = bool(chain.get("첫문장찾음"))
        out["시작일치"] = round(float(chain.get("시작일치") or 0.0), 3)
        out["끝일치"] = round(float(chain.get("끝일치") or 0.0), 3)
        out.setdefault("이유", "")
        return out
    if got and (got.get("모든시작") or []):
        cands = [{"start": round(float(a), 2), "end": round(float(b), 2),
                  "score": round(float(c), 3),
                  "왜": f"시작 문장 {int(round(float(c) * 100))}% 일치(약함)"}
                 for a, b, c in (got.get("모든시작") or [])[:3]]
        return _fields_miss("시작 문장의 일치율이 너무 낮습니다 — 문장을 실제 멘트와 "
                            "비슷하게 고쳐 보세요", head=head, tail=tail, cands=cands,
                            hit=hr)
    return _fields_miss("시작 문장을 영상 음성에서 찾지 못했습니다 — 문장을 실제 멘트와 "
                        "비슷하게 고쳐 보세요", head=head, tail=tail,
                        cands=_end_only_candidates(tail or head, body, words, floor=floor,
                                                   hit_ratio=hit_ratio), hit=hr)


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
           "경쟁": best.get("경쟁"),
           # v1.5.3 — 시작·끝 두 앵커를 모두 찾았으면 짧은 구간도 진짜 구간일 수 있음
           "최소길이예외": bool(best["끝문장"] and float(best["첫"]) >= 0.40)}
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
                         sequential=True, fps=None, pad_frames=FRAME_PAD, hit_ratio=None,
                         progress=None):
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
    # v1.5.3 — 직전 끝에서 **15초 앞까지만** 물러나 찾습니다(예전에는 0.5초).
    #   1번 끝이 2~3초 늦게 잡혀도 2번 첫 문장이 검색 범위에서 빠지지 않습니다.
    # v1.5.7 — 그래도 앞 기사 시간대에 걸리면 **그 대역을 뺀 음성으로만** 다시 찾고,
    #   다른 시간대가 없으면 억지로 겹쳐 넣지 않고 '찾지 못함'으로 내립니다.
    found, floor, search_from = [], 0.0, 0.0
    used = []                     # 확정된 앞 기사 구간 — 겹치는 자리는 다음 기사로 쓰지 않음
    used_rows = []                # 그 구간의 결과 행 (앞 구간 끝을 당겨야 할 때 함께 고칩니다)
    for no, text in rows:
        plan = plan_article(text, words, floor=search_from, min_len=min_len,
                            max_len=max_len, hit_ratio=hit_ratio)
        retried = False
        overlap_why = ""
        if not plan.get("찾음") and sequential and (search_from > 0.5 or used):
            # 직전 구간 둘레에서 못 찾았으면 0.0(전체 영상)에서 한 번 더 찾되, 앞 구간과
            #   겹치는 대역은 뺍니다(_plan_outside). 그래도 없으면 겹쳐 넣지 않고 못 찾음.
            alt = _plan_outside(text, words, used, min_len=min_len, max_len=max_len,
                                hit_ratio=hit_ratio)
            if alt.get("찾음"):
                plan, retried = alt, True
            elif used:
                # 전체 영상에서는 보이는데 앞 구간과 겹치는 자리뿐인지 확인 — 이유를 그대로 알려 줍니다
                probe = plan_article(text, words, floor=0.0, min_len=min_len,
                                     max_len=max_len, hit_ratio=hit_ratio)
                if probe.get("찾음"):
                    p_s = max(0.0, float(probe["start"]) - pad_start)
                    p_e = float(probe["end"]) + pad_end
                    if _trim_prev_for_nested(used, used_rows, p_s, p_e, min_len):
                        plan, retried = probe, True     # 앞 구간 끝을 당겨 이 자리를 살립니다
                    else:
                        clash = find_overlap(p_s, p_e, used)
                        if clash:
                            plan = dict(probe)
                            plan["찾음"] = False    # 겹치는 자리뿐 — 확정하지 않음
                            overlap_why = clash["이유"]
        if not plan.get("찾음"):
            cands = free_candidates(plan.get("후보") or [], used)
            found.append({"no": no, "start": None, "end": None, "score": 0.0,
                          "제목": article_title(text), "찾음": False,
                          "이유": overlap_why or plan.get("이유")
                          or "영상 음성에서 기사를 찾지 못했습니다",
                          "겹침제외": bool(overlap_why),
                          "후보": [{"start": c["start"], "end": c["end"],
                                    "score": c["score"]} for c in cands],
                          "후보이유": [c.get("왜") for c in cands]})
            if overlap_why and progress:
                progress(f"  · 구간 {no}: {overlap_why}")
            continue
        start = max(0.0, float(plan["start"]) - pad_start)
        end = float(plan["end"]) + pad_end
        if sequential and not retried and search_from > 0.5 and start < search_from:
            start = search_from
        # v1.5.7 — 앞 기사와 겹치면 그 대역을 뺀 음성으로 다시 찾고, 그래도 겹치면 못 찾음
        if used:
            last_end = used[-1][1]
            clash = None
            # 머리만 살짝 물린 경우(앵커 소개가 앞 기사 끝 멘트와 겹침)는 잘라서 씁니다.
            #   잘라 낸 뒤에도 기사로 볼 만큼 길 때만입니다(짧은 토막은 중복으로 봅니다).
            if start < last_end < end and (end - last_end) >= max(8.0, float(min_len) * 2):
                start = last_end
            elif _trim_prev_for_nested(used, used_rows, start, end, min_len):
                last_end = used[-1][1]
            else:
                clash = find_overlap(start, end, used)
            if clash:
                alt = _plan_outside(text, words, used, min_len=min_len, max_len=max_len,
                                    hit_ratio=hit_ratio)
                a_s = max(0.0, float(alt["start"]) - pad_start) if alt.get("찾음") else None
                a_e = float(alt["end"]) + pad_end if alt.get("찾음") else None
                if alt.get("찾음") and not find_overlap(a_s, a_e, used):
                    plan, retried = alt, True
                    start, end = a_s, a_e
                else:
                    cands = free_candidates(plan.get("후보") or [], used)
                    found.append({"no": no, "start": None, "end": None, "score": 0.0,
                                  "제목": article_title(text), "찾음": False,
                                  "이유": clash["이유"], "겹침제외": True,
                                  "겹친구간": [clash["구간"][0], clash["구간"][1]],
                                  "후보": [{"start": c["start"], "end": c["end"],
                                            "score": c["score"]} for c in cands],
                                  "후보이유": [c.get("왜") for c in cands]})
                    if progress:
                        progress(f"  · 구간 {no}: {clash['이유']}")
                    continue
        if end <= start + 1.0:
            end = start + am.estimate_duration(text)
        if end - start > max_len:
            end = start + max_len
        if end - start < _short_guard(min_len) and not plan.get("최소길이예외"):
            # 시작을 못 찾고 끝 문장 몇 초만 잡힌 구간은 확정하지 않습니다 (v1.5.3)
            if int(plan.get("전체문장") or 0) <= 1:
                why = ("기사가 한 문장뿐이라 구간을 확정하지 않았습니다 — "
                       "[시작 문장]과 [끝 문장]을 나눠 넣어 주세요")
            else:
                why = (f"구간이 {max(0.0, end - start):.0f}초로 너무 짧게 잡혔습니다 — "
                       "시작·끝 문장을 함께 넣어 주세요")
            found.append({"no": no, "start": None, "end": None, "score": 0.0,
                          "제목": article_title(text), "찾음": False,
                          "이유": why,
                          "후보": [{"start": c["start"], "end": c["end"],
                                    "score": c["score"]} for c in (plan.get("후보") or [])],
                          "후보이유": [c.get("왜") for c in (plan.get("후보") or [])]})
            continue
        start, end, moved = am.snap_range(start, end, cuts, silences, tol=tol,
                                          min_gap=min_len)
        # v1.5.1 — 여유 프레임 없음(기본 0). pad_frames 를 직접 준 검사·옛 호출만 계산합니다
        pad = frame_pad_seconds(fps, pad_frames) if pad_frames else 0.0
        if pad:
            start = max(0.0, start - pad)
            end = end + pad
        if total:
            end = min(float(total), end)
        # v1.5.7 — 화면 전환 스냅(±4초)으로 시작이 다시 물릴 수 있으니 확정 전에 한 번 더 막습니다
        if used:
            last_end = used[-1][1]
            if start < last_end < end:
                start = last_end
            if end <= start + 1.0:
                end = start + am.estimate_duration(text)
        if sequential:
            floor = max(floor, end - FLOOR_BACKUP)
            search_from = max(search_from, floor)
        # v1.5.7 — 경계를 맞춘 뒤(앞 구간 끝으로 밀린 뒤) 너무 짧아졌으면 확정하지 않습니다.
        #   1번 끝에 붙은 5초짜리 '토막'이 2번으로 올라가던 것을 막습니다.
        if end - start < _short_guard(min_len) and not plan.get("최소길이예외"):
            why = (f"앞 구간과 겹쳐 남는 구간이 {max(0.0, end - start):.0f}초로 너무 짧습니다 — "
                   "다른 시간대에서 찾지 못했습니다")
            found.append({"no": no, "start": None, "end": None, "score": 0.0,
                          "제목": article_title(text), "찾음": False, "이유": why,
                          "겹침제외": True,
                          "후보": [{"start": c["start"], "end": c["end"],
                                    "score": c["score"]}
                                   for c in free_candidates(plan.get("후보") or [], used)],
                          "후보이유": [c.get("왜") for c in (plan.get("후보") or [])]})
            if progress:
                progress(f"  · 구간 {no}: {why}")
            continue
        used.append((float(start), float(end)))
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
                      "재탐색": bool(retried),
                      # v1.5.0 — 신뢰도 판정에 쓰는 값 (시작·끝 앵커 일치율 · 경쟁 후보)
                      "시작일치": float(plan.get("시작일치") or 0.0),
                      "끝일치": float(plan.get("끝일치") or 0.0),
                      "경쟁": plan.get("경쟁"),
                      "후보": plan.get("후보", [])})
        used_rows.append(found[-1])
    return tidy_found(found, total=total, min_len=min_len, max_len=max_len)


def _trim_prev_for_nested(used, used_rows, start, end, min_len=8.0):
    """앞 구간이 너무 길게 잡혀 그 안에 **짧은 다음 기사**가 들어 있으면 앞 끝을 당깁니다 (v1.5.7)

    · 끝 멘트가 늦게 한 번 더 들려 1번이 300초까지 늘어난 경우, 그 안쪽의 짧은 2번을 살립니다.
    · 반대로 1번 안쪽에서 거의 같은 길이로 잡힌 2번(1:10~2:40 / 1:12~2:45)은 중복이므로 건드리지 않습니다.
    돌려주는 값: 당겼으면 True
    """
    if not used or not used_rows:
        return False
    prev_start, prev_end = used[-1]
    if not (float(start) >= float(prev_start) and float(end) <= float(prev_end)):
        return False
    prev_span = max(0.1, float(prev_end) - float(prev_start))
    span = max(0.1, float(end) - float(start))
    if span >= prev_span * 0.25:
        return False
    if (float(start) - float(prev_start)) < max(8.0, float(min_len)):
        return False
    cut = round(float(start) - MIN_BOUNDARY_GAP, 2)
    if cut - float(prev_start) < max(4.0, float(min_len) * 0.5):
        return False
    row = used_rows[-1]
    try:
        row["겹침정리"] = round(float(row.get("겹침정리", 0.0)) + max(0.0, prev_end - cut), 2)
        row["end"] = cut
    except Exception:
        pass
    used[-1] = (float(prev_start), cut)
    return True


def _plan_outside(text, words, used, min_len=8.0, max_len=300.0, hit_ratio=None,
                  floor=0.0):
    """앞 기사 구간(used)을 뺀 음성만으로 기사 자리를 다시 찾습니다 (v1.5.7)

    · 겹치지 않는 대역에서만 찾으므로, 결과는 원래 구간과 겹치지 않습니다.
    · 뺀 뒤 남은 낱말이 너무 적으면 '찾지 못함'을 돌려줍니다.
    """
    free = words_outside(words, used)
    if len(free) < 6:
        return {"찾음": False, "후보": [],
                "이유": "앞 기사 구간을 뺀 뒤 남은 음성이 없어 다른 시간대를 찾지 못했습니다"}
    return plan_article(text, free, floor=floor, min_len=min_len, max_len=max_len,
                        hit_ratio=hit_ratio)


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


def separate_boundaries(found, gap=None, min_len=8.0):
    """앞 구간 끝과 뒤 구간 시작을 **최소 gap 초**(기본 1초) 떨어뜨립니다 (v2.1.0)

    왜 필요한가
      예전에는 앞 구간 끝을 `다음 시작 - 0.2`(스튜디오·얼굴 보정은 `- 0.06`)로 잘랐습니다.
      그러면 3:19.94 에 끝나고 3:20.00 에 시작해 **둘 다 3:20 으로 보이고**, 잘라 낸 영상도
      앞 기사 끝에 다음 기사 첫 화면이 1프레임 붙습니다. 이제 최소 1초를 띄웁니다.

    순서
      1) 앞 구간 끝을 당길 수 있으면(남는 길이가 MIN_ALIVE 이상) 당깁니다.
      2) 앞 구간이 이미 짧으면 뒤 구간 시작을 1초 뒤로 밀어 봅니다.
      3) 둘 다 안 되면 뒤 구간을 '찾지 못함'으로 내립니다(같은 시각 두 구간 방지).
    돌려주는 값: 같은 목록(행을 고쳐 돌려줍니다)
    """
    rows = list(found or [])
    try:
        gap = float(MIN_BOUNDARY_GAP if gap is None else gap)
    except (TypeError, ValueError):
        gap = MIN_BOUNDARY_GAP
    if gap <= 0:
        return rows
    try:
        alive = max(MIN_ALIVE, min(float(min_len or 8.0), 8.0))
    except (TypeError, ValueError):
        alive = MIN_ALIVE
    ok = [f for f in rows if f.get("찾음")]
    ok.sort(key=lambda f: (float(f.get("start") or 0.0), int(f.get("no") or 0)))
    for i, prev in enumerate(ok[:-1]):
        cur = ok[i + 1]
        if not cur.get("찾음"):
            continue
        try:
            ps, pe = float(prev["start"]), float(prev["end"])
            cs, ce = float(cur["start"]), float(cur["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if cs - pe >= gap - 1e-6:
            continue
        # 1) 앞 구간 끝을 당긴다
        cut = round(cs - gap, 2)
        if cut - ps >= alive:
            prev["겹침정리"] = round(float(prev.get("겹침정리", 0.0)) + max(0.0, pe - cut), 2)
            prev["경계분리"] = round(pe - cut, 2)
            prev["end"] = cut
            continue
        # 2) 뒤 구간 시작을 민다 — 뒤 구간이 살아남고, 그 다음 구간도 침범하지 않을 때만
        push = round(pe + gap, 2)
        later = None
        for nxt in ok:
            if nxt is cur or not nxt.get("찾음"):
                continue
            try:
                ns = float(nxt["start"])
            except (KeyError, TypeError, ValueError):
                continue
            if ns > cs and (later is None or ns < later):
                later = ns
        room = (ce - push >= alive) and (later is None or later - push >= gap - 1e-6)
        if room:
            cur["시작분리"] = round(push - cs, 2)
            cur["start"] = push
            continue
        # 3) 자리가 없다 — 뒤 구간을 내린다
        cur["원래구간"] = [cur.get("start"), cur.get("end")]
        cur["찾음"] = False
        cur["겹침제외"] = True
        cur["start"], cur["end"] = None, None
        cur["score"] = 0.0
        cur["이유"] = (f"앞 구간({clock(ps)} ~ {clock(pe)})과 경계가 {gap:g}초 안에 붙어 "
                     "제외됨 — 다른 시간대에서 찾지 못했습니다")
        cur["후보"] = free_candidates(cur.get("후보") or [], [(ps, pe)])
    return rows


def tidy_found(found, total=None, min_len=8.0, max_len=300.0, drop_overlaps=True,
               gap=None):
    """찾은 구간 다듬기 — 겹치지 않게 · 영상 밖으로 안 나가게 · 너무 짧/긴 구간 정리

    경계 스냅 뒤에 한 번 더 부를 수 있게 따로 두었습니다(v1.4.2).
    v1.5.7 — **겹침을 확실히 막습니다.** 예전에는 앞 구간 끝을 `nxt - 0.2` 로 자를 때
    `start + min_len` 을 하한으로 두어, 그 하한이 다음 구간 시작을 넘으면 끝이 다음 구간을
    뚫고 나갔습니다(‘1:10~2:40’ 다음에 ‘1:12~2:45’). 이제는
      · 끝만 살짝 물렸으면 다음 구간 시작 - 0.2 로 깔끔히 자르고,
      · 시작점 자체가 겹쳐 자를 수 없으면 **뒤 기사를 '찾지 못함'** 으로 내립니다.
    v2.1.0 — 자르는 틈을 `MIN_BOUNDARY_GAP`(1초)으로 넓혔습니다. 마지막에 separate_boundaries
      로 한 번 더 확인해, 초 단위 표시에서도 두 구간이 같은 시각(3:20 == 3:20)에 물리지 않게 합니다.
    """
    rows = list(found or [])
    ok = [f for f in rows if f.get("찾음")]
    ok.sort(key=lambda f: (float(f.get("start") or 0.0), int(f.get("no") or 0)))
    keep = []
    for f in ok:
        # 너무 짧게 잡힌 구간만 살짝 늘림 — 멀쩡히 찾은 구간을 늘리지는 않습니다(v1.4.2)
        f["end"] = max(f["start"] + min(4.0, min_len), f["end"])
        if drop_overlaps and keep:
            prev = keep[-1]
            want_gap = float(MIN_BOUNDARY_GAP if gap is None else gap)
            if f["start"] - want_gap < prev["end"] - OVERLAP_EPS:
                cut = f["start"] - want_gap
                # 자로 후 앞 구간이 살아남는 길이 — 4초(또는 최소길이)를 못 넘기면 중복으로 봄
                alive = max(4.0, min(float(min_len), 8.0))
                if cut - prev["start"] >= alive:
                    prev["겹침정리"] = round(float(prev.get("겹침정리", 0.0))
                                                + max(0.0, prev["end"] - cut), 2)
                    prev["end"] = round(cut, 2)
                else:
                    f["원래구간"] = [f.get("start"), f.get("end")]
                    f["찾음"] = False
                    f["겹침제외"] = True
                    f["start"], f["end"] = None, None
                    f["score"] = 0.0
                    f["이유"] = (f"앞 구간({clock(prev['start'])} ~ {clock(prev['end'])})과 "
                                 "시작점이 겹쳐 제외됨 — 다른 시간대에서 찾지 못했습니다")
                    f["후보"] = free_candidates(f.get("후보") or [],
                                               [(prev["start"], prev["end"])])
                    continue
        if f["end"] - f["start"] > max_len:
            f["end"] = f["start"] + max_len
        if total:
            f["start"] = max(0.0, min(f["start"], max(0.0, float(total) - min_len)))
            f["end"] = max(f["start"] + min(4.0, min_len), min(f["end"], float(total)))
        f["start"] = round(f["start"], 2)
        f["end"] = round(f["end"], 2)
        keep.append(f)
    if drop_overlaps and len(keep) > 1:
        before = list(keep)
        keep = [f for f in separate_boundaries(keep, gap=gap, min_len=min_len) if f.get("찾음")]
        dropped = [f for f in before if not f.get("찾음")]     # 분리 자리가 없어 내린 구간
    else:
        dropped = []
    keep.sort(key=lambda f: int(f.get("no") or 0))
    misses = [f for f in rows if not f.get("찾음")] + dropped
    return keep + misses


# ================================================================ 2차 검증 (v1.5.4)
# 왜 필요한가
#   1차 매칭은 기사 문장과 음성이 **가장 잘 맞는 자리**를 잡습니다. 그런데 방송 리포트는
#   같은 문구를 예고·중간·클로징에서 되풀이하고, 받아쓰기가 조금 어긋나면 시작이나 끝이
#   옆 문장으로 밀립니다. 그래서 25초짜리 짧은 구간이나, 두 기사가 한 구간으로 붙은
#   4~5분짜리 구간이 생깁니다. 뉴스 리포트는 보통 1분 20초 안팎이므로, 1차 결과를
#   **리포트 길이 기준으로 한 번 더 따져** 시작점·끝지점을 다시 찾습니다.
#
#   a) 끝지점 — 짧거나(최소 미만) 길거나(최대 초과) 끝 앵커 일치율이 낮으면,
#      start + 최소×0.8 이후 ~ 다음 구간 시작 전(또는 start+최대)에서 끝 문장을 다시 찾습니다.
#   b) 시작점 — 앞 구간과 겹치거나 짧으면,
#      max(앞 구간 끝, end-300) ~ end - 최소×0.8 에서 시작 문장을 다시 찾습니다.
#   c) 그래도 부족하면 `재인식필요` 표시 → landscape_maker 가 그 대역만 정밀 모델로 다시 읽습니다.
#   d) 보정 결과는 f['2차검증']·f['원래시작']·f['원래끝'] 에 남아 진행 기록에 그대로 찍힙니다.
REPORT_MIN_LEN = 80.0        # 기본 리포트 최소 길이(초) — 화면에서 바꿀 수 있습니다
REPORT_MAX_LEN = 300.0       # 기본 리포트 최대 길이(초) — 두 기사가 붙는 것을 거릅니다
REPORT_MIN_RATIO = 0.8       # 끝 문장은 start + 최소×0.8 이후에서 다시 찾습니다
REPORT_TAIL_LOW = 0.45       # 끝 앵커 일치율이 이보다 낮으면 끝자리를 다시 봅니다
REPORT_LOOK_BACK = 300.0     # 시작을 되짚어 볼 최대 거리(초)


def _pick_hit(hits, early=True, same=0.05):
    """후보 중 가장 잘 맞는 자리 — 점수가 비슷하면 앞(early)/뒤 자리"""
    if not hits:
        return None
    best = max(float(h[2]) for h in hits)
    near = [h for h in hits if float(h[2]) >= best - float(same)]
    near.sort(key=lambda h: float(h[0]) if early else -float(h[0]))
    return near[0]


def _band(lo, hi):
    """검색 대역 — 뒤집히면 None (찾을 필요 없음)"""
    try:
        lo, hi = float(lo), float(hi)
    except (TypeError, ValueError):
        return None
    if hi <= lo + 0.5:
        return None
    return lo, hi


def verify_and_refine_segments(found, words, total=None, min_report_sec=REPORT_MIN_LEN,
                               max_report_sec=REPORT_MAX_LEN, hit_ratio=HIT_RATIO,
                               min_len=8.0):
    """1차로 찾은 구간들의 시작점·끝지점 2차 검증 (v1.5.4)

    · 모든 '찾은' 구간을 차례로 보며, 리포트 길이 기준에 어긋난 곳만 다시 찾습니다.
    · min_report_sec 가 0 이하이면 검증을 하지 않고 그대로 돌려줍니다(옵션 끄기).
    · 보정한 구간에는 f['보정']=True, f['2차검증']=[설명…], f['원래시작']/f['원래끝'] 이 붙습니다.
    · 아직 짧거나·길거나·한쪽 앵커가 없으면 f['재인식필요']=True (정밀 재인식 대상).
    돌려주는 값: found (같은 목록 — 행을 고쳐 돌려줍니다)
    """
    rows = list(found or [])
    try:
        min_sec = max(0.0, float(min_report_sec or 0.0))
    except (TypeError, ValueError):
        min_sec = 0.0
    try:
        max_sec = max(0.0, float(max_report_sec or 0.0))
    except (TypeError, ValueError):
        max_sec = 0.0
    if max_sec and max_sec < min_sec:
        max_sec = min_sec
    # v1.5.7 — 앞 구간 끝(prev_end)·뒤 구간 시작(next_start)은 **시간**으로 정합니다(번호 순서로 처리).
    ok = sorted([f for f in rows if f.get("찾음")],
                key=lambda f: (int(f.get("no") or 0), float(f.get("start") or 0.0)))
    for f in ok:                        # 이번에 다시 판정하므로 지난 표시는 지웁니다
        f["2차검증"] = []
        f["보정"] = False
        f["재인식필요"] = False
        f["재인식범위"] = None
    if not ok or min_sec <= 0.0 or not words:
        return rows
    lim = max(HIT_RATIO_MIN, min(HIT_RATIO_MAX, float(hit_ratio or HIT_RATIO)))
    for i, f in enumerate(ok):
        # 앞·뒤는 **번호 순서**로 봅니다 (기사 1 → 2 → 3). 남는 겹침은 마지막 tidy_found 가 정리합니다.
        prev_end = float(ok[i - 1].get("end") or 0.0) if i else 0.0
        nxt = float(ok[i + 1].get("start") or 0.0) if i + 1 < len(ok) else None
        if nxt is None and total:
            nxt = float(total)
        # v1.5.7 — 앞 구간 끝과 뒤 구간 시작을 절대 넘지 않게 (마지막 보루)
        # v2.1.0 — 틈을 1초로 (같은 시각에 물리지 않게)
        limit_hi = (nxt - MIN_BOUNDARY_GAP) if nxt is not None else None
        start0 = float(f.get("start") or 0.0)
        end0 = float(f.get("end") or 0.0)
        start, end = start0, end0
        head = str(f.get("시작앵커") or "").strip()
        tail = str(f.get("끝앵커") or "").strip()
        notes = []
        for _round in range(2):          # 끝 → 시작 → (길이가 바뀌었으면) 끝 한 번 더
            moved = False
            dur = end - start
            short = dur < min_sec - 0.5
            long = bool(max_sec) and dur > max_sec + 0.5
            weak_tail = ((not f.get("끝문장찾음"))
                         or float(f.get("끝일치") or 0.0) < REPORT_TAIL_LOW)
            if (short or long or weak_tail) and normalize(tail):
                lo = start + min_sec * REPORT_MIN_RATIO
                hi = nxt - 0.2 if nxt else None
                if max_sec:
                    hi = min(hi, start + max_sec) if hi else start + max_sec
                band = _band(lo, hi)
                if band:
                    hits = _phrase_anywhere(phrase_variants(tail), words, floor=band[0],
                                            ceil=band[1], hit_ratio=lim)
                    pick = _pick_hit(hits, early=True)
                    if pick and abs(float(pick[1]) - end) > 1.0:
                        new_end = float(pick[1])
                        if limit_hi is not None:
                            new_end = min(new_end, limit_hi)
                        if new_end - start >= min_sec * REPORT_MIN_RATIO:
                            notes.append(f"끝 {clock(end)} → {clock(new_end)}"
                                         f"(끝 문장 {_pct(pick[2])})")
                            end = new_end
                            f["끝일치"] = round(float(pick[2]), 3)
                            f["끝문장찾음"] = True
                            moved = True
            dur = end - start
            short = dur < min_sec - 0.5
            overlap = start < prev_end - 0.2
            if (short or overlap) and normalize(head):
                lo = max(prev_end, end - REPORT_LOOK_BACK)
                hi = end - min_sec * REPORT_MIN_RATIO
                band = _band(lo, hi)
                if band:
                    hits = _phrase_anywhere(phrase_variants(head), words, floor=band[0],
                                            ceil=band[1], hit_ratio=lim)
                    pick = _pick_hit(hits, early=True)
                    if pick and abs(float(pick[0]) - start) > 1.0:
                        new_start = max(float(pick[0]), float(prev_end))
                        if end - new_start >= min_sec * REPORT_MIN_RATIO:
                            notes.append(f"시작 {clock(start)} → {clock(new_start)}"
                                         f"(시작 문장 {_pct(pick[2])})")
                            start = new_start
                            f["시작일치"] = round(float(pick[2]), 3)
                            f["첫문장찾음"] = True
                            moved = True
            if not moved:
                break
        # v1.5.7 — 마지막 확인: 앞 구간 끝·뒤 구간 시작을 넘지 않게 다듬고, 넘어서면 되돌립니다
        if nxt is not None and end > nxt - MIN_BOUNDARY_GAP:
            end = max(start + 1.0, nxt - MIN_BOUNDARY_GAP)
        if prev_end and start < prev_end:
            start = prev_end
        if end - start < 1.0:                      # 경계에 깔려 설 자리가 없으면 원래 값으로
            start, end = start0, end0
        if abs(end - end0) > 0.01 or abs(start - start0) > 0.01:
            f["원래시작"], f["원래끝"] = round(start0, 2), round(end0, 2)
            f["start"], f["end"] = round(max(0.0, start), 2), round(max(0.0, end), 2)
            f["보정"] = True
            f["2차검증"] = notes
        dur = float(f.get("end") or 0.0) - float(f.get("start") or 0.0)
        why = []
        if dur < min_sec - 0.5:
            why.append(f"{min_sec:.0f}초 미만")
        if max_sec and dur > max_sec + 0.5:
            why.append(f"{max_sec:.0f}초 초과")
        if not f.get("첫문장찾음"):
            why.append("시작 앵커 없음")
        if not f.get("끝문장찾음"):
            why.append("끝 앵커 없음")
        f["재인식필요"] = bool(why)
        f["재인식이유"] = why
    # 길이 상한으로 끝을 **잘라 내지 않습니다** — 앵커 없이 끝을 지어내면 그게 더 위험합니다.
    #   최대 초과는 그대로 두고 '재인식필요/검토 필요'로 남깁니다.
    return tidy_found(rows, total=total, min_len=min_len, max_len=REVIEW_MAX_LEN)


def report_recheck_windows(found, total=None, min_report_sec=REPORT_MIN_LEN,
                           max_report_sec=REPORT_MAX_LEN, pad=15.0):
    """정밀 모델로 다시 읽을 대역 — 2차 검증 뒤에도 부족한 구간 주변 (v1.5.4)

    · 시작 조금 앞 ~ (구간 끝, 또는 시작+최소길이) 뒤까지를 한 창으로 잡습니다.
    · 겹치는 창은 하나로 합칩니다. 영상 밖으로 나가지 않습니다.
    """
    out = []
    for f in found or []:
        if not (f.get("찾음") and f.get("재인식필요")):
            continue
        a = float(f.get("start") or 0.0)
        b = float(f.get("end") or 0.0)
        want = max(float(min_report_sec or 0.0), b - a)
        if max_report_sec:
            want = min(want, float(max_report_sec))
        lo = max(0.0, a - float(pad))
        hi = max(b + float(pad), a + want + float(pad))
        if total:
            hi = min(float(total), hi)
        if hi - lo >= 5.0:
            out.append((round(lo, 2), round(hi, 2)))
    out.sort()
    merged = []
    for a, b in out:
        if merged and a <= merged[-1][1] + 0.5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def verify_report_lines(found, min_report_sec=REPORT_MIN_LEN,
                        max_report_sec=REPORT_MAX_LEN):
    """2차 검증 결과 → 진행 기록 줄 (v1.5.4)

    예) '· 2차 검증 보정: 구간 2 (1:05~1:30 → 1:05~2:25) — 끝 1:30 → 2:25(끝 문장 91%)'
    """
    out = []
    rows = sorted([f for f in found or [] if f.get("찾음")],
                  key=lambda f: int(f.get("no") or 0))
    for f in rows:
        notes = f.get("2차검증") or []
        if f.get("보정") and notes:
            out.append(
                f"  · 2차 검증 보정: 구간 {f.get('no')} "
                f"({clock(f.get('원래시작', f.get('start')))}~{clock(f.get('원래끝', f.get('end')))} → "
                f"{clock(f.get('start'))}~{clock(f.get('end'))}) — " + " · ".join(notes))
        if f.get("재인식필요"):
            dur = float(f.get("end") or 0.0) - float(f.get("start") or 0.0)
            out.append(f"  · 2차 검증: 구간 {f.get('no')} ({dur:.0f}초) 이 아직 기준에 못 미칩니다"
                       f" ({' · '.join(f.get('재인식이유') or [])}) — 주변 대역을 정밀 모델로 "
                       "다시 확인합니다")
    return out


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
                     margin=REVIEW_MARGIN, prev_end=None,
                     min_report_sec=0.0, max_report_sec=0.0):
    """구간 하나 → (자동 진행 가능?, 이유 목록, 판정에 쓴 값)

    · 시작·끝 앵커 일치율이 설정 하한(기본 60%) 이상
    · 구간 길이가 정상 범위(기본 5초~10분)
    · 시작 < 끝, 앞 구간과 겹치지 않음
    · 시작 앵커가 여러 곳에서 들렸다면 고른 자리가 다른 자리보다 분명히 높음
    · v1.5.4 — 리포트 최소 길이(기본 80초)보다 짧거나 최대 길이(기본 300초)보다 길면
      자동 업로드에서 빼고 '검토 필요'로 남깁니다(0 이면 그 기준은 쓰지 않음).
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
    # 2b) v1.5.4 — 리포트 길이 기준 (뉴스 리포트는 보통 80초 안팎)
    try:
        rep_min = max(0.0, float(min_report_sec or 0.0))
    except (TypeError, ValueError):
        rep_min = 0.0
    try:
        rep_max = max(0.0, float(max_report_sec or 0.0))
    except (TypeError, ValueError):
        rep_max = 0.0
    if end > start and rep_min and vals["길이"] < rep_min - 0.5:
        reasons.append(f"리포트 {rep_min:.0f}초 미만 — 시작/끝 확인 필요 "
                       f"({vals['길이']:.0f}초)")
    if end > start and rep_max and vals["길이"] > rep_max + 0.5:
        reasons.append(f"리포트 {rep_max:.0f}초 초과 — 두 기사가 분여 있는지 확인 필요 "
                       f"({vals['길이']:.0f}초)")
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
                max_len=REVIEW_MAX_LEN, margin=REVIEW_MARGIN, video=None,
                min_report_sec=0.0, max_report_sec=0.0):
    """찾은 구간 전체 → 각 구간에 자동 진행 여부를 붙이고 검토 목록을 만든다

    돌려주는 값: (found, 검토목록) — 검토목록은 자동 진행이 안 되는 구간만
    v1.5.4 — `min_report_sec`/`max_report_sec` 를 주면 리포트 길이 기준도 함께 판정합니다.
    """
    rows = list(found or [])
    reviews = []
    ok_rows = sorted([f for f in rows if f.get("찾음")],
                     key=lambda x: float(x.get("start") or 0.0))
    prev_end = None
    for f in ok_rows:
        ok, reasons, vals = judge_confidence(f, lower=lower, min_len=min_len,
                                            max_len=max_len, margin=margin,
                                            prev_end=prev_end,
                                            min_report_sec=min_report_sec,
                                            max_report_sec=max_report_sec)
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
    """Whisper initial_prompt — 기사에 나온 고유명사를 미리 알려 오타를 줄입니다.

    v1.5.3 — 칸을 나눠 저장한 글은 표(`[유튜브 제목]`…)를 빼고 실제 읽는 글만 넘깁니다.
    """
    chunks = []
    for _no, t in articles or []:
        f = article_fields(t)
        if f.get("구조"):
            chunks.append(" ".join(x for x in (f.get("제목"), f.get("본문"),
                                             f.get("시작"), f.get("끝")) if x))
        else:
            chunks.append(str(t or ""))
    text = " ".join(" ".join(chunks).split())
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


# ================================================================ 첫 구간 오프닝 규칙 (v1.5.1)
# 왜 필요한가
#   방송 뉴스는 늘 같은 차례로 시작합니다.
#       (1) 광고·예고가 끝난 뒤  (2) "현재시각을 알려드립니다" 시보
#       (3) "여러분 안녕하십니까" 앵커 첫 인사  →  (4) 첫 기사
#   음성 인식이 첫 구간의 시작을 몇 초 늦게 잡거나 예고·헤드라인 자리를 잡으면,
#   잘라 낸 영상이 인사말 중간부터 시작하거나 5초쯤 어긋납니다.
#   그래서 **조건 세 가지**를 각각 켜고 끄며 첫 구간의 시작을 정합니다.
#       ① 최소 시작 시각 이후부터 찾기   (기본 1:05 — 앞 1분 5초의 광고·예고를 건너뜀)
#       ② 선행 문구 직후                 (기본 '현재시각을 알려드립니다' → '현재시간…' 도 같은 것으로)
#       ③ 시작 인사 지점                 (기본 '여러분 안녕하십니까')
#   켜진 조건을 **모두** 지켜 첫 구간의 시작을 잡습니다.
#     · ②가 켜져 있고 문구를 찾음 → 그 문구가 끝난 직후(③도 켜져 있으면 ③ 문구 시작)부터
#     · ②를 못 찾고 ③만 켜짐     → ③ 문구가 처음 나오는 자리(① 이후)부터
#     · ①만 켜짐                 → 첫 구간이 ①보다 앞이면 ①로 밀어 줌
OPENING_CUE = "현재시각을 알려드립니다"      # 시보·시각 고지 (거의 고정)
OPENING_CUE_ALT = "현재시간을 알려드립니다"   # 방송사에 따라 '시간'으로 읽기도 함
OPENING_GREET = "여러분 안녕하십니까"         # 앵커 첫 인사 (거의 고정)
OPENING_MIN = 65.0                          # 기본 최소 시작 시각 1:05
OPENING_WINDOW = 240.0                      # 최소 시각 이후 이만큼 안에서 시보를 찾습니다
OPENING_GREET_SPAN = 40.0                   # 시보가 끝난 뒤 이만큼 안에서 인사를 찾습니다
OPENING_LEAD = 0.25                         # 시작보다 조금 앞에서 자르기 (숨소리 여유)

# 문구를 글자 그대로만 찾으면 방송사·받아쓰기 차이로 놓칩니다 — 흔한 차이를 바꿔 본 변형들
_SWAPS = (("시각", "시간"), ("시간", "시각"), ("알려드립니다", "알려 드립니다"),
          ("알려 드립니다", "알려드립니다"))


def phrase_variants(phrase):
    """한 문구 → 받아쓰기 차이를 흡수한 변형 목록 (중복 없이 · 원래 문구가 맨 앞)

    '현재시각을 알려드립니다' ↔ '현재시간을 알려드립니다' 처럼 방송사마다 다르게 읽는
    말을 같은 것으로 봅니다. (normalize 가 띄어쓰기는 이미 지웁니다)
    """
    out = []
    base = str(phrase or "").strip()
    if not base:
        return out
    cands = [base]
    for a, b in _SWAPS:
        for c in list(cands):
            if a in c:
                cands.append(c.replace(a, b))
    for c in cands:
        c = re.sub(r"\s+", " ", c).strip()
        if c and normalize(c) and c not in out:
            out.append(c)
    return out[:6]


def clock(sec):
    """초 → '1:05' (진행 기록·검사용)"""
    try:
        t = max(0, int(round(float(sec))))
    except (TypeError, ValueError):
        return "0:00"
    return f"{t // 60}:{t % 60:02d}"


def parse_clock(text, default=0.0):
    """'1:05' · '01:05' · '1:02:03' · '65' → 초. 읽을 수 없으면 default"""
    raw = str(text or "").strip().replace("：", ":")
    if not raw:
        return float(default)
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?", raw)
    try:
        if m:
            a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
            return float(a * 3600 + b * 60 + int(c)) if c is not None else float(a * 60 + b)
        if re.fullmatch(r"\d+(\.\d+)?", raw):
            return float(raw)
    except (TypeError, ValueError):
        pass
    return float(default)


def _dedupe_hits(hits, same=1.0):
    """여러 변형에서 찾은 자리 → 시작이 가까운 것은 하나만 (일치율 높은 쪽)"""
    out = []
    for h in sorted(hits or [], key=lambda x: (-float(x[2]), float(x[0]))):
        if all(abs(float(h[0]) - float(o[0])) > same for o in out):
            out.append(h)
    out.sort(key=lambda x: float(x[0]))
    return out


def _phrase_anywhere(phrases, words, floor=0.0, ceil=None, hit_ratio=HIT_RATIO, limit=8):
    """여러 변형 중 하나라도 맞는 자리들 → [(시작, 끝, 일치율)] — floor~ceil 사이"""
    hits = []
    for ph in phrases or []:
        for h in phrase_hits(ph, words, min_ratio=hit_ratio, limit=limit):
            a = float(h[0])
            if a < float(floor) - 1.0:
                continue
            if ceil is not None and a > float(ceil):
                continue
            hits.append(h)
    return _dedupe_hits(hits)


def _first_word_after(words, t, span=12.0):
    """t 뒤에서 처음 들리는 낱말의 시작 시각 (없으면 None)"""
    lo, hi = float(t) - 0.3, float(t) + float(span)
    for w in words or []:
        try:
            a = float(w[0])
        except (TypeError, ValueError, IndexError):
            continue
        if lo <= a <= hi:
            return a
    return None


def opening_conditions(cue=OPENING_CUE, greet=OPENING_GREET, use_cue=True, use_greet=True,
                       min_start=OPENING_MIN, use_min=True):
    """화면·설정.ini 값 → 조건 묶음 하나 (검사·진행 기록이 함께 씁니다)"""
    return {"시보사용": bool(use_cue), "멘트사용": bool(use_greet), "최소사용": bool(use_min),
            "시보": str(cue or "").strip() or OPENING_CUE,
            "멘트": str(greet or "").strip() or OPENING_GREET,
            "최소": max(0.0, float(parse_clock(min_start, OPENING_MIN)))}


def find_opening(words, cue=OPENING_CUE, greet=OPENING_GREET, use_cue=True, use_greet=True,
                 min_start=OPENING_MIN, use_min=True, window=OPENING_WINDOW,
                 hit_ratio=HIT_RATIO, lead=OPENING_LEAD, start_hint=None):
    """켜진 조건들로 첫 구간의 시작 시각을 찾습니다 (v1.5.1)

    돌려주는 값
        {'찾음': bool, 'start': float|None, '규칙': ['최소 1:05', '선행 문구', '시작 인사'],
         '시보시작','시보끝','시보일치','멘트시작','멘트일치','최소', '어디': 설명, '이유': str}

    · 조건을 하나도 안 켰으면 '찾음': False (아무것도 바꾸지 않음)
    · ①(최소 시각)만 켰으면 start = 최소 시각 — 첫 구간이 그보다 앞일 때만 밀어 줍니다
      (apply_opening_rule 이 start_hint 와 비교해 처리)
    """
    cond = opening_conditions(cue, greet, use_cue, use_greet, min_start, use_min)
    floor = cond["최소"] if cond["최소사용"] else 0.0
    out = {"찾음": False, "start": None, "규칙": [], "시보시작": None, "시보끝": None,
           "시보일치": 0.0, "멘트시작": None, "멘트일치": 0.0, "최소": floor,
           "어디": "", "이유": ""}
    if not (cond["시보사용"] or cond["멘트사용"] or cond["최소사용"]):
        out["이유"] = "켜 둔 조건이 없습니다"
        return out
    if cond["최소사용"]:
        out["규칙"].append(f"최소 {clock(floor)} 이후")
    if not words:
        out["이유"] = "음성 인식 결과가 없습니다"
        return out
    lo = max(HIT_RATIO_MIN, min(HIT_RATIO_MAX, float(hit_ratio or HIT_RATIO)))

    cue_hit = greet_hit = None
    if cond["시보사용"]:
        cues = _phrase_anywhere(phrase_variants(cond["시보"]), words, floor=floor,
                                ceil=floor + float(window), hit_ratio=lo, limit=6)
        if cues:
            cue_hit = cues[0]
            out["시보시작"], out["시보끝"] = round(float(cue_hit[0]), 2), round(float(cue_hit[1]), 2)
            out["시보일치"] = round(float(cue_hit[2]), 3)
            out["규칙"].append(f"선행 문구 '{cond['시보']}'")

    after = float(cue_hit[1]) if cue_hit else floor
    if cond["멘트사용"]:
        greets = _phrase_anywhere(phrase_variants(cond["멘트"]), words, floor=after - 1.0,
                                  ceil=(after + OPENING_GREET_SPAN if cue_hit else None),
                                  hit_ratio=lo, limit=8)
        if greets:
            greet_hit = greets[0]
            out["멘트시작"], out["멘트일치"] = round(float(greet_hit[0]), 2), round(float(greet_hit[2]), 3)
            out["규칙"].append(f"시작 인사 '{cond['멘트']}'")

    start, where = None, ""
    if cue_hit and greet_hit:
        start, where = float(greet_hit[0]), "선행 문구 다음 시작 인사"
    elif cue_hit:
        nxt = _first_word_after(words, float(cue_hit[1]), span=12.0)
        if nxt is not None:
            start, where = float(nxt), "선행 문구 직후 첫 발화"
        else:
            start, where = float(cue_hit[1]), "선행 문구가 끝난 자리"
    elif greet_hit and not cue_hit:
        start, where = float(greet_hit[0]), "시작 인사 지점"
    elif cond["최소사용"] and not (cond["시보사용"] or cond["멘트사용"]):
        start, where = floor, "최소 시작 시각"
    if start is None:
        miss = []
        if cond["시보사용"] and not cue_hit:
            miss.append(f"'{cond['시보']}'")
        if cond["멘트사용"] and not greet_hit:
            miss.append(f"'{cond['멘트']}'")
        out["이유"] = ("조건 문구를 찾지 못했습니다 — " + " · ".join(miss)
                       if miss else "조건에 맞는 자리를 찾지 못했습니다")
        return out
    out.update({"찾음": True, "start": round(max(0.0, start - max(0.0, float(lead))), 2),
                "어디": where})
    return out


def apply_opening_rule(found, words, cue=OPENING_CUE, greet=OPENING_GREET,
                       use_cue=True, use_greet=True, min_start=OPENING_MIN, use_min=True,
                       window=OPENING_WINDOW, hit_ratio=HIT_RATIO, min_len=8.0,
                       max_len=300.0, lead=OPENING_LEAD):
    """첫 구간의 시작을 오프닝 규칙 자리로 맞춥니다 (v1.5.1)

    · '찾음' 구간 중 번호가 가장 앞인 구간(보통 1번)의 start 만 바꿉니다.
    · ①(최소 시각)만 켰으면 그보다 **앞일 때만** 밀어 줍니다(뒤로 당기지 않음).
    · 새 시작이 구간 끝보다 2초 이상 앞일 때만 바꿉니다.
    · 바꾼 결과는 f['첫구간규칙']·f['규칙전시작'] 에 남깁니다 — 진행 기록·검사가 읽습니다.
    돌려주는 값: (found, 적용결과 dict)
    """
    rows = list(found or [])
    got = find_opening(words, cue=cue, greet=greet, use_cue=use_cue, use_greet=use_greet,
                       min_start=min_start, use_min=use_min, window=window,
                       hit_ratio=hit_ratio, lead=lead)
    got["적용"] = False
    ok = sorted([f for f in rows if f.get("찾음")], key=lambda f: float(f.get("start") or 0.0))
    if not ok:
        got["이유"] = got.get("이유") or "찾은 구간이 없습니다"
        return rows, got
    # 이 규칙은 **영상의 첫 구간(1번)** 만을 위한 것입니다 —
    #   1번을 못 찾았는데 2번을 1:05 로 당겨 오면 엉뚱한 영상이 됩니다.
    first = [f for f in rows if f.get("찾음") and int(f.get("no") or 0) == 1]
    if not first:
        got["이유"] = "1번 구간을 찾지 못해 그대로 두었습니다"
        return rows, got
    if not got.get("찾음") or got.get("start") is None:
        return rows, got
    f = first[0]
    old = float(f.get("start") or 0.0)
    end = float(f.get("end") or 0.0)
    new_start = float(got["start"])
    # v1.5.7 — 앞에 다른 구간이 있으면 그 끝을 넘지 않게 (오프닝 규칙이 겹침을 만들지 않도록)
    prev_end = max([float(x.get("end") or 0.0) for x in rows
                    if x.get("찾음") and float(x.get("start") or 0.0) < old - 0.5],
                   default=0.0)
    if prev_end and new_start < prev_end:
        new_start = prev_end
    only_min = bool(got.get("최소") is not None and use_min and not (use_cue or use_greet))
    if only_min and old >= new_start:
        got["이유"] = f"첫 구간이 이미 {clock(old)} 부터라 그대로 두었습니다"
        return rows, got
    if not (0.0 <= new_start < end - 2.0):
        got["이유"] = "오프닝 자리가 구간 끝보다 뒤라 그대로 두었습니다"
        return rows, got
    if end - new_start > float(max_len):
        got["이유"] = f"구간이 {int(max_len)}초를 넘어 그대로 두었습니다"
        return rows, got
    f["start"] = round(new_start, 2)
    f["첫구간규칙"] = got.get("어디") or "오프닝 규칙"
    f["규칙전시작"] = round(old, 2)
    got["적용"] = True
    got["이전시작"] = round(old, 2)
    got["구간"] = f.get("no")
    return rows, got


# ================================================================ 복합 판단 — 중복 체크 (v2.0.3)
# 사용자 요청
#   "얼굴 인식으로도, 기사 인식으로도 구간을 못 찾았다. 지금은 한 가지만 쓰는 것 같은데
#    중복 체크(복합 판단) 옵션은 안 되나."
# 무엇을 하나
#   한 가지 신호만으로 시작·끝을 정하지 않고, 켜 둔 신호들을 **함께** 따져 점수를 합산합니다.
#       · 기사 원고 매칭      — 시작·끝 문장이 실제로 말해진 비율
#       · 아나운서 얼굴 인식  — 그 자리에 등록한 얼굴이 나오는가(보조 기준 허용)
#       · 스튜디오(앵커) 감지 — 앵커 화면이 시작되거나 끝나는 자리인가
#       · 끝 멘트·무음 경계   — "… 기자입니다" 같은 끝 멘트와 무음·화면 전환
#   신호 하나가 약해도(옆모습·원거리로 유사도가 낮아도) **두 개 이상이 서로 맞으면**
#   그 구간을 채택합니다. 반대로 신호가 모두 약하면 채택하지 않고 이유를 남깁니다.
COMBO_KEYS = ("기사", "얼굴", "스튜디오", "끝멘트")
COMBO_LABELS = {"기사": "기사 원고 매칭", "얼굴": "아나운서 얼굴 인식",
                "스튜디오": "스튜디오(앵커) 감지", "끝멘트": "끝 멘트·무음 경계"}
# 점수 합산 비중 — 말(기사)이 가장 믿을 만하고, 화면 신호가 그것을 받쳐 줍니다.
COMBO_WEIGHTS = {"기사": 0.40, "얼굴": 0.30, "스튜디오": 0.20, "끝멘트": 0.10}
# 신호 하나가 '맞았다'고 볼 값 (0~1)
COMBO_OK = {"기사": 0.34, "얼굴": 0.0, "스튜디오": 0.55, "끝멘트": 0.50}
COMBO_ADOPT_SCORE = 0.75        # 합산 점수가 이 이상이고 한 신호라도 맞으면 채택
COMBO_ADOPT_SIGNALS = 2         # 또는 '맞은 신호'가 이만큼이면 채택
# 끝 멘트 기본 문구 — 공개 저장소이므로 회사명은 넣지 않고 일반 뉴스 문구만 둡니다.
COMBO_CLOSING = ("기자입니다", "기자 입니다", "뉴스", "리포트", "입니다")


def combo_signals(cfg=None):
    """설정 → 켜 둔 신호 이름 목록 (없으면 기본값: 넷 다 켬)

    cfg 는 landscape_maker.analysis_config() 가 돌려주는 dict 이거나
    {'복합기사':True, '복합얼굴':True, ...} 처럼 직접 만든 dict 입니다.
    """
    cfg = cfg or {}
    keys = {"기사": "복합기사", "얼굴": "복합얼굴",
            "스튜디오": "복합스튜디오", "끝멘트": "복합끝멘트"}
    if not any(k in cfg for k in keys.values()):
        return list(COMBO_KEYS)
    return [name for name in COMBO_KEYS if bool(cfg.get(keys[name], True))]


def closing_strength(words, end, span_before=20.0, span_after=6.0, patterns=None,
                     min_ratio=0.45):
    """구간 끝 무렵에 '끝 멘트'가 들렸는지 → (세기 0~1, 문구, 시각)

    · "… 기자입니다" 같은 마무리 멘트가 끝자리에서 가까울수록 세게 봅니다.
    · 말이 없으면(words 없음) 0 을 돌려줍니다 — 화면 신호만으로 판단합니다.
    """
    pats = [p for p in (patterns or COMBO_CLOSING) if str(p or "").strip()]
    if not words or not pats:
        return 0.0, "", None
    try:
        end = float(end)
    except (TypeError, ValueError):
        return 0.0, "", None
    best = (0.0, "", None)
    for pat in pats:
        try:
            hits = phrase_hits(pat, words, min_ratio=min_ratio, limit=40)
        except Exception:
            hits = []
        for a, b, ratio in hits:
            if b < end - float(span_before) or a > end + float(span_after):
                continue
            # 끝자리와 가까울수록 높게 (같은 자리면 1.0)
            gap = abs(float(b) - end)
            near = max(0.0, 1.0 - gap / max(1.0, float(span_before)))
            strength = max(0.5, min(1.0, float(ratio) * 0.7 + near * 0.5))
            if str(pat).startswith("기자") or "기자" in str(pat):
                strength = min(1.0, strength + 0.2)
            if strength > best[0]:
                best = (strength, str(pat), round(float(b), 2))
    return best


def combo_entry(value, text, matched=None, present=True, count=1):
    """신호 하나를 담는 dict — 화면·기록에 쓸 글자와 '맞았는가'를 함께 둡니다"""
    try:
        value = max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        value = 0.0
    return {"값": round(value, 3), "글자": str(text or ""),
            "맞음": (None if matched is None else bool(matched)),
            "있음": bool(present), "수": int(count)}


def combo_evaluate(signals, cfg=None, need=None, adopt_score=COMBO_ADOPT_SCORE):
    """신호들 → (채택?, 점수, 맞은 신호 목록, 근거 글)

    · 켜 둔 신호만 셉니다(설정에서 끈 신호는 점수를 깎지 않음).
    · 맞은 신호가 `복합채택신호`(기본 2) 이상이거나 합산 점수가 기준 이상이면 채택.
    """
    cfg = cfg or {}
    on = set(combo_signals(cfg))
    try:
        need = int(cfg.get("복합채택신호") or COMBO_ADOPT_SIGNALS) if need is None else int(need)
    except (TypeError, ValueError):
        need = COMBO_ADOPT_SIGNALS
    need = max(1, min(len(COMBO_KEYS), need))
    used, hits, total_w, score = [], [], 0.0, 0.0
    for name in COMBO_KEYS:
        if name not in on:
            continue
        # 켜 둔 신호의 비중은 모두 분모에 넣습니다 — 데이터가 없는 신호는 0점으로 셉니다.
        total_w += COMBO_WEIGHTS.get(name, 0.0)
        sig = signals.get(name)
        if not sig or not sig.get("있음", True):
            continue
        used.append(name)
        value = float(sig.get("값") or 0.0)
        score += COMBO_WEIGHTS.get(name, 0.0) * value
        if sig.get("맞음") is not None:
            ok = bool(sig.get("맞음"))
        else:
            ok = value >= float(cfg.get(f"복합{name}기준") or COMBO_OK.get(name, 0.0))
        if ok:
            hits.append(name)
    norm = (score / total_w) if total_w > 0 else 0.0
    hits = list(dict.fromkeys(hits))
    adopted = bool(used) and (len(hits) >= min(need, len(used))
                              or (float(norm) >= float(adopt_score) and len(hits) >= 1))
    return {"채택": adopted, "점수": round(norm, 3), "맞은": hits, "쓴": used,
            "필요": min(need, len(used)) if used else need}


def combo_evidence(signals, decision):
    """판정 근거를 한 줄로 — "얼굴 최고 29.4% (보조 28.0% ✓) · 스튜디오 0.72 ✓ → 2/3"

    진행 기록에 그대로 남겨, 왜 잡혔는지·왜 못 잡았는지 사용자가 바로 알 수 있게 합니다.
    """
    parts = []
    for name in COMBO_KEYS:
        sig = signals.get(name)
        if not sig or not sig.get("있음", True):
            continue
        mark = "✓" if name in decision.get("맞은", []) else "✗"
        text = str(sig.get("글자") or "").strip()
        parts.append(f"{COMBO_LABELS.get(name, name)[:6]} {text} {mark}".replace("  ", " "))
    head = f"복합 {len(decision.get('맞은', []))}/{len(decision.get('쓴', []))} 신호 일치"
    tail = "채택" if decision.get("채택") else "미달"
    return " · ".join(parts) + f" → {head} — {tail} (점수 {decision.get('점수', 0):.2f})"


def combo_diag_line(no, signals, decision):
    """진행 기록용 한 줄 — '· 구간 2 진단 — …'"""
    return f"  · 구간 {no} 진단 — {combo_evidence(signals, decision)}"
