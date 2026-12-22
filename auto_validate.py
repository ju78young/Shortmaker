# -*- coding: utf-8 -*-
"""기사 없이 자동으로 나눈 구간 검증 — 화면·얼굴·음성을 함께 따져 경계를 확정합니다 (v2.3.1)

왜
  find_auto_segments 는 얼굴 → 화면 → 발화 순으로 "먼저 잡히는 것"을 구간으로 씁니다.
  그래서 얼굴이 한 번 스친 자리(인터뷰·예고·앵커 재등장)만으로 경계를 확정하거나,
  화면 분석이 실패한 구간을 멀쩡한 구간처럼 자동 업로드할 수 있었습니다.

무엇을 하나
  · 구간마다 **시작 경계**와 **끝 경계**를 화면(앵커·단신) · 얼굴(아나운서) · 발화(말·끝멘트·침묵)
    세 신호로 따로 점수(0~1)를 매기고, 쓴 신호의 가중 평균을 신뢰도로 냅니다.
  · **얼굴 검출만으로 경계를 확정하지 않습니다** — 시작·끝 어느 한쪽이 얼굴 신호 하나만
    맞으면 자동 진행하지 않고 검토 대상으로 보냅니다.
  · 종류를 나눕니다 — 리포트 / 단신(파란 배경) / 예고·광고 / 인터뷰·현장 / 앵커 재등장 / 음성만.
  · 저신뢰·분석 실패·단신·예고·인터뷰·앵커 재등장 구간은 `자동진행=False` 와 `검토이유` 를 붙여
    자동 업로드 대신 검토 대상으로 남깁니다.
  · 구간마다 `시작신뢰도` · `끝신뢰도` · `판단근거` · `종류` 를 남깁니다.
"""
from __future__ import annotations

AUTO_MIN_CONF = 0.55            # 이 이상이어야 그 경계를 믿습니다
SIGNAL_OK = 0.60                # 신호 하나가 '맞음'으로 세어지는 기준

PREVIEW_WORDS = ("예고", "광고", "다음 소식", "잠시 후", "이어서", "헤드라인",
                 "다음 시간", "주요 뉴스", "오늘의 주요", "미리 보는")
CLOSING_WORDS = ("기자입니다", "기자 입니다", "뉴스입니다", "뉴스였습니다",
                 "리포트입니다", "리포트였습니다", "리포트 마칩니다", "뉴스 마칩니다")


def _f(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _is_fail(r):
    return isinstance(r, dict) and bool(r.get("분석실패"))


def _studio_available(studio_rows):
    return bool(studio_rows)


def _face_available(face_rows):
    return bool(face_rows)


def _anchor_present(studio_rows, a, b):
    for tt, r in studio_rows or []:
        try:
            t = float(tt)
        except (TypeError, ValueError):
            continue
        if a - 1e-6 <= t <= b + 1e-6 and isinstance(r, dict) and not _is_fail(r):
            if r.get("리포트앵커") or (r.get("studio") and not r.get("단신")):
                return True
    return False


def _dan_present(studio_rows, a, b):
    for tt, r in studio_rows or []:
        try:
            t = float(tt)
        except (TypeError, ValueError):
            continue
        if a - 1e-6 <= t <= b + 1e-6 and isinstance(r, dict) and not _is_fail(r):
            if r.get("단신"):
                return True
    return False


def _face_best(face_rows, a, b):
    best = None
    for row in face_rows or []:
        try:
            t = float(row[0])
            score = float(row[2] or 0.0)
        except (TypeError, ValueError, IndexError):
            continue
        if a - 1e-6 <= t <= b + 1e-6:
            best = score if best is None else max(best, score)
    return best


def _word_rows(words, a, b):
    out = []
    for w in words or []:
        try:
            ws, we, t = float(w[0]), float(w[1]), str(w[2]).strip()
        except (TypeError, ValueError, IndexError):
            continue
        if not t:
            continue
        if we >= float(a) - 1e-6 and ws <= float(b) + 1e-6:
            out.append((ws, we, t))
    out.sort(key=lambda x: x[0])
    return out


def _is_closing(text):
    s = str(text or "").replace(" ", "")
    if not s:
        return False
    return any(pat.replace(" ", "") in s for pat in CLOSING_WORDS) or s.endswith(("뉴스", "리포트"))


def _screen_start(studio_rows, a):
    if not _studio_available(studio_rows):
        return None, ""
    if _dan_present(studio_rows, a - 2.5, a + 6.0):
        return 1.0, "단신 화면 ✓"
    if _anchor_present(studio_rows, a - 2.5, a + 6.0):
        return 1.0, "앵커 화면 ✓"
    if _anchor_present(studio_rows, a - 2.5, a + 11.0):
        return 0.75, "앵커 화면(늦게) ✓"
    return 0.30, "시작 앵커 없음"


def _screen_end(studio_rows, b):
    if not _studio_available(studio_rows):
        return None, ""
    if _anchor_present(studio_rows, b - 1.0, b + 8.0):
        return 1.0, "앵커 복귀 ✓"
    if _dan_present(studio_rows, b - 1.0, b + 8.0):
        return 1.0, "단신 시작 ✓"
    if _anchor_present(studio_rows, b - 8.0, b + 1.0):
        return 0.75, "끝 앵커 ✓"
    return 0.30, "복귀 앵커 없음"


def _face_start(face_rows, a, thr, comp):
    if not _face_available(face_rows):
        return None, "", False
    best = _face_best(face_rows, a - 2.5, a + 8.0)
    if best is None:
        return 0.0, "얼굴 없음", False
    if thr and best >= thr:
        return 1.0, f"얼굴 {best * 100:.0f}% ✓", True
    if comp and best >= comp:
        return 0.60, f"얼굴 {best * 100:.0f}%(보조)", False
    return 0.15, f"얼굴 {best * 100:.0f}%", False


def _face_end(face_rows, b, thr, comp):
    if not _face_available(face_rows):
        return None, "", False
    best = _face_best(face_rows, b - 12.0, b + 8.0)
    if best is None:
        return 0.0, "얼굴 없음", False
    if thr and best >= thr:
        return 1.0, f"얼굴 {best * 100:.0f}% ✓", True
    if comp and best >= comp:
        return 0.60, f"얼굴 {best * 100:.0f}%(보조)", False
    return 0.15, f"얼굴 {best * 100:.0f}%", False


def _speech_start(words, a):
    if not words:
        return None, ""
    near = _word_rows(words, a - 1.5, a + 7.0)
    if near:
        return 1.0, "발화 ✓"
    return 0.15, "시작 발화 없음"


def _speech_end(words, b):
    if not words:
        return None, ""
    near = _word_rows(words, b - 10.0, b + 1.5)
    if near:
        closing = any(_is_closing(t) for ws, we, t in near if we >= b - 9.0)
        if closing:
            return 1.0, "끝 멘트 ✓"
        last_end = max(we for ws, we, t in near if ws <= b + 0.5)
        if last_end <= b - 0.8:
            return 0.75, "말 끊김 ✓"
    after = _word_rows(words, b, b + 8.0)
    before = _word_rows(words, b - 10.0, b + 1.5)
    if before and after:
        if after[0][0] - max(we for ws, we, t in before) >= 1.2:
            return 0.75, "말 끊김 ✓"
    return 0.30, "끝 발화 약함"


def _anchor_reappear(studio_rows, a, b):
    """구간 안쪽(시작·끝 여유를 뺀 가운데)에 앵커 화면이 다시 이어져 나오는가"""
    times = []
    for tt, r in studio_rows or []:
        try:
            t = float(tt)
        except (TypeError, ValueError):
            continue
        if isinstance(r, dict) and not _is_fail(r) and \
                (r.get("리포트앵커") or (r.get("studio") and not r.get("단신"))):
            times.append(t)
    times.sort()
    runs = []
    start = prev = None
    for t in times:
        if prev is None or t - prev > 1.0:
            if start is not None and prev - start >= 1.0:
                runs.append((start, prev))
            start = t
        prev = t
    if start is not None and prev - start >= 1.0:
        runs.append((start, prev))
    for s, e in runs:
        if s >= float(a) + 6.0 and e <= float(b) - 2.0:
            return True
    return False


def _text_of(words, a, b):
    rows = _word_rows(words, a, b)
    return " ".join(t for _ws, _we, t in rows).strip()


def _weighted(parts):
    """parts: [(점수 or None, 가중치)] → 있는 신호만 가중 평균"""
    vals = [(float(s), float(w)) for s, w in parts if s is not None]
    tw = sum(w for _s, w in vals)
    if tw <= 0:
        return 0.0
    return round(sum(s * w for s, w in vals) / tw, 3)


def _satisfied(items):
    return [name for name, score, _text in items
            if score is not None and float(score) >= SIGNAL_OK]


def _kind_for(f, text, studio_rows, face_rows, start_scores, end_scores, face_thr):
    if f.get("단신") or _dan_present(studio_rows, _f(f.get("start")) - 2.0,
                                     _f(f.get("start")) + 6.0):
        return "단신"
    head = text[:80]
    if any(k in head for k in PREVIEW_WORDS):
        # 예고·광고 말이 앞머리에 있고 앵커 화면·얼굴이 확실치 않을 때
        if not ((start_scores.get("화면") or 0) >= 1.0 and (start_scores.get("얼굴") or 0) >= 1.0):
            return "예고·광고"
    if _anchor_reappear(studio_rows, f.get("start"), f.get("end")):
        return "앵커 재등장"
    if not _studio_available(studio_rows) and not _face_available(face_rows):
        return "음성만"
    has_screen_anchor = max(start_scores.get("화면") or 0, end_scores.get("화면") or 0) >= 1.0
    has_face_anchor = max(start_scores.get("얼굴") or 0, end_scores.get("얼굴") or 0) >= 1.0
    if not has_screen_anchor and not has_face_anchor and text:
        return "인터뷰·현장"
    return "리포트"


KIND_REASON = {
    "단신": "파란 배경 단신 화면 — 리포트 구간이 아닙니다",
    "예고·광고": "뉴스 예고·광고로 보이는 말 — 확인이 필요합니다",
    "앵커 재등장": "구간 안에 앵커 화면이 다시 나옴 — 나눌 지점을 확인하세요",
    "인터뷰·현장": "앵커 화면 없이 인터뷰·현장 화면 — 경계 확인이 필요합니다",
    "음성만": "화면·얼굴 분석 없이 발화만으로 나눔 — 경계 확인이 필요합니다",
}


def validate_auto_segments(found, info=None, words=None, face_rows=None, studio_rows=None,
                           total=None, cfg=None, face_thr=None, face_comp=None,
                           progress=None):
    """자동 구간 목록 → 신뢰도·근거·종류를 붙이고 저신뢰 구간을 검토 대상으로 (v2.3.1)

    돌려주는 값: (found, info) — found 의 각 항목에
      '시작신뢰도' · '끝신뢰도' · '판단근거' · '종류' · '시작근거' · '끝근거' ·
      '자동진행' · '검토이유' 가 붙습니다. info 에는 '검토수'·'검토' 가 더해집니다.
    """
    import face_anchor as fa
    info = dict(info or {})
    cfg = cfg or {}
    if face_thr is None:
        try:
            eng = fa.effective_engine(cfg.get("얼굴엔진") or None, None)
            face_thr = (float(cfg.get("얼굴유사도정밀") or fa.SIM_MIN_INSIGHT)
                        if eng == "insightface" else float(cfg.get("얼굴유사도") or fa.SIM_MIN))
        except Exception:
            face_thr = fa.SIM_MIN
    if face_comp is None:
        try:
            eng = fa.effective_engine(cfg.get("얼굴엔진") or None, None)
            face_comp = (float(cfg.get("복합보조유사도정밀") or fa.SIM_MIN_INSIGHT_COMPANION)
                         if eng == "insightface" else
                         float(cfg.get("복합보조유사도") or fa.SIM_MIN_COMPANION))
        except Exception:
            face_comp = fa.SIM_MIN_COMPANION
    rows_out = []
    review = []
    for f in found or []:
        if not isinstance(f, dict):
            rows_out.append(f)
            continue
        f = dict(f)
        a = _f(f.get("start"))
        b = _f(f.get("end"))
        text = _text_of(words, a, b)
        sc_start, stxt_start = _screen_start(studio_rows, a)
        sc_end, stxt_end = _screen_end(studio_rows, b)
        fc_start, ftxt_start, _fstrong = _face_start(face_rows, a, face_thr, face_comp)
        fc_end, ftxt_end, _fstrong2 = _face_end(face_rows, b, face_thr, face_comp)
        sp_start, wtxt_start = _speech_start(words, a)
        sp_end, wtxt_end = _speech_end(words, b)
        start_conf = _weighted([(sc_start, 0.45), (fc_start, 0.30), (sp_start, 0.25)])
        end_conf = _weighted([(sc_end, 0.40), (fc_end, 0.30), (sp_end, 0.30)])
        start_items = [("화면", sc_start, stxt_start), ("얼굴", fc_start, ftxt_start),
                       ("발화", sp_start, wtxt_start)]
        end_items = [("화면", sc_end, stxt_end), ("얼굴", fc_end, ftxt_end),
                     ("발화", sp_end, wtxt_end)]
        ok_s = _satisfied(start_items)
        ok_e = _satisfied(end_items)
        scores = {"화면": sc_start, "얼굴": fc_start}
        kind = _kind_for(f, text, studio_rows, face_rows, scores,
                         {"화면": sc_end, "얼굴": fc_end}, face_thr)
        reasons = []
        if start_conf < AUTO_MIN_CONF:
            reasons.append(f"시작 경계 신뢰도 낮음 ({start_conf:.2f})")
        if end_conf < AUTO_MIN_CONF:
            reasons.append(f"끝 경계 신뢰도 낮음 ({end_conf:.2f})")
        if ok_s == ["얼굴"]:
            reasons.append("얼굴 검출만으로 시작 경계 — 화면·음성 확인 부족")
        if ok_e == ["얼굴"]:
            reasons.append("얼굴 검출만으로 끝 경계 — 화면·음성 확인 부족")
        if not ok_s:
            reasons.append("시작 경계를 확인한 신호가 없습니다")
        if not ok_e:
            reasons.append("끝 경계를 확인한 신호가 없습니다")
        if kind in KIND_REASON:
            reasons.append(KIND_REASON[kind])
        reasons = list(dict.fromkeys(reasons))
        auto_ok = not reasons
        ev_start = " · ".join(t for _n, _s, t in start_items if t)
        ev_end = " · ".join(t for _n, _s, t in end_items if t)
        evidence = [f"시작 [{start_conf:.2f}] {ev_start}",
                    f"끝 [{end_conf:.2f}] {ev_end}",
                    f"종류: {kind}"]
        f["시작신뢰도"] = round(start_conf, 2)
        f["끝신뢰도"] = round(end_conf, 2)
        f["시작근거"] = ev_start
        f["끝근거"] = ev_end
        f["판단근거"] = evidence
        f["종류"] = kind
        f["자동진행"] = bool(auto_ok)
        f["검토이유"] = reasons
        if not auto_ok:
            review.append({"no": f.get("no"), "start": f.get("start"), "end": f.get("end"),
                           "제목": f.get("제목") or "", "이유": reasons, "종류": kind,
                           "시작신뢰도": f["시작신뢰도"], "끝신뢰도": f["끝신뢰도"]})
        if progress:
            progress(f"  · 구간 {f.get('no')}: 시작 {start_conf:.2f} · 끝 {end_conf:.2f} · {kind}"
                     + (" → 자동 진행" if auto_ok else " → 검토 필요 — " + " / ".join(reasons[:2])))
            progress(f"      근거 — 시작: {ev_start} | 끝: {ev_end}")
        rows_out.append(f)
    info["검토수"] = len(review)
    info["검토"] = review
    info["검증"] = True
    return rows_out, info
