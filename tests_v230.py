# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.3.0 검사 — MKV 실시간 화면·얼굴 분석 · 녹화 종료 즉시 구간 찾기 · 기사 없는 자동 구간 · Auto 동작 선택

  쓰는 법:  sh sm_audit_env.sh /workspace/work/_audit_run.py tests_v230
            (또는 Xvfb 환경에서 python3 tests_v230.py — 앞 검사까지 모두 실행)

  확인하는 것
    1) 배선 — live_video.py · 스펙·설치 목록 · find_articles(precomputed_rows) · find_auto_segments · Auto 동작 UI
    2) 실시간 화면·얼굴 분석 — 녹화 중 성장하는 MKV 를 30초(검사에선 10초)씩 미리 훑어 rows 누적,
       녹화 종료 뒤 남은 끝만 마무리 → ok · 커버리지 · rows 정렬/중복 없음
    3) 실패 폴백 — 읽지 못하는 파일은 ok=False (녹화 뒤 일반 스캔으로)
    4) find_articles(precomputed_rows=) — 얼굴·화면 재스캔 0 · 스튜디오 보정·얼굴 보정이 그 rows 를 그대로 받음
    5) find_auto_segments — 기사 없이 화면 rows + 받아쓴 말로 구간 나누기 · 제목·설명/기사 자동 채움 ·
       rows 없으면 직접 스캔으로 폴백 · 발화만으로도 나눔
    6) Auto '구간만 찾기' — 자르기/업로드 미실행 · '구간 찾기 완료' 안내 · 구간 카드·제목·설명·기사 자동 채움
       · 자동 기사는 새 녹화 때 지워지고 직접 쓴 기사는 남김 · 설정 저장
"""
import inspect
import os
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v220 as prev          # noqa: E402
import tests_v122 as base122       # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import studio_detect as sd         # noqa: E402
import face_anchor as fa           # noqa: E402
import live_stt                    # noqa: E402
import live_video                  # noqa: E402
import build_installer as bi       # noqa: E402
import mode_ui                     # noqa: E402

APP_MOD = base122.mode_ui_shorts
FFMPEG = "ffmpeg"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm230_{name}_"))


def _make_mkv(path, sec=20.0):
    """검사용 작은 MKV — 2fps 분석(320×180)과 소리(AAC)가 있는 20초 테스트 영상"""
    cmd = [FFMPEG, "-y", "-v", "error",
           "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=25:duration={sec:g}",
           "-f", "lavfi", "-i", f"sine=frequency=440:duration={sec:g}",
           "-c:v", "libx264", "-preset", "ultrafast", "-g", "25",
           "-c:a", "aac", "-shortest", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not path.is_file():
        raise RuntimeError(f"검사 영상 생성 실패: {r.stderr[-300:]}")
    return path


# ================================================================ 1) 배선
def test_wiring():
    section("1) 배선 — live_video · 스펙/설치 목록 · 새 인자 · Auto 동작 UI")
    check("live_video.py 있음", (HERE / "live_video.py").is_file())
    check("LiveVideoAnalyzer 클래스", hasattr(live_video, "LiveVideoAnalyzer"))
    for name, why in (("_grab", "프레임 뽑기"), ("_append", "rows 누적"), ("_consume", "토막 처리"),
                      ("result", "결과"), ("wait_result", "완료 대기")):
        check(f"LiveVideoAnalyzer — {why}", hasattr(live_video.LiveVideoAnalyzer, name))
    check("spec(윈도우)에 live_video", "live_video" in text_of("ShortsMaker.spec"))
    check("spec(맥)에 live_video", "live_video" in text_of("ShortsMaker-mac.spec"))
    check("build_installer APP_FILES 에 live_video.py", "live_video.py" in bi.APP_FILES)
    check("build_installer 두 번째 목록에도", "live_video.py" in text_of("build_installer.py"))

    check("find_articles — precomputed_rows 인자",
          "precomputed_rows" in inspect.signature(lm.find_articles).parameters)
    check("find_face_reports — precomputed_rows 인자",
          "precomputed_rows" in inspect.signature(lm.find_face_reports).parameters)
    check("find_auto_segments 있음", callable(getattr(lm, "find_auto_segments", None)))
    check("face_only_find — rows 인자", "rows" in inspect.signature(fa.face_only_find).parameters)
    check("face_only_find — studio_rows 인자",
          "studio_rows" in inspect.signature(fa.face_only_find).parameters)
    check("classify_runs — studio_rows 인자",
          "studio_rows" in inspect.signature(fa.classify_runs).parameters)

    lmsrc = text_of("landscape_maker.py")
    for need, why in (("precomputed_rows=None", "find_articles 인자"),
                      ("def find_auto_segments", "기사 없이 자동 구간 함수"),
                      ("def auto_segment_title", "제목 자동 생성"),
                      ("def speech_segments", "발화만으로 나누기"),
                      ("face_rows=pre_face, studio_rows=pre_studio", "combo_context rows 전달")):
        check(f"landscape_maker — {why}", need in lmsrc, need)
    # v2.2.0 검사가 찾는 정확한 식은 그대로 (rows 재사용 경로 유지)
    check("landscape_maker — 얼굴 rows 그대로 쓰는 식 유지",
          "rows=((combo_ctx or {}).get(\"얼굴rows\"))" in lmsrc)
    check("landscape_maker — 스튜디오 rows 그대로 쓰는 식 유지",
          "studio_rows=((combo_ctx or {}).get(\"스튜디오rows\"))" in lmsrc)

    mui = text_of("mode_ui.py")
    for need, why in (("AUTO_MODE_SEG_LABEL", "구간만 찾기 라벨"), ("cb_auto_mode", "Auto 동작 콤보"),
                      ("구간 찾기 완료", "완료 안내"), ("auto_split", "기사 없이 자동 구간"),
                      ("confirm_only", "확인 후 제작"), ("녹화 중 실시간 화면·얼굴 분석", "실시간 화면 체크"),
                      ("clear_auto_articles", "자동 기사 정리"), ("seg_desc", "구간 설명")):
        check(f"mode_ui — {why}", need in mui, need)
    smsrc = text_of("ShortsMaker.pyw")
    for need, why in (("v_auto_mode", "Auto 동작 값"), ("v_livevideo", "실시간 화면 값"),
                      ("LiveVideoAnalyzer", "화면 분석 시작"), ("구간만 찾기 (확인 후 제작)", "안내 문구"),
                      ("precomputed=precomputed", "미리 훑은 rows 넘김"),
                      ("confirm_only=segments_only", "구간만 찾기 전달"),
                      ("구간 찾기 완료", "완료 상태")):
        check(f"ShortsMaker — {why}", need in smsrc, need)


# ================================================================ 2) 실시간 화면 분석
def test_live_video_growth():
    section("2) 실시간 화면 분석 — 녹화 중 성장하는 MKV 를 미리 훑어 rows 누적 → 끝만 마무리")
    tmp = _tmp("live")
    full = _make_mkv(tmp / "full.mkv", sec=20.0)
    data = full.read_bytes()
    rec = tmp / "rec.mkv"
    logs, prog = [], []
    lv = live_video.LiveVideoAnalyzer(
        rec, FFMPEG, {}, ffprobe="ffprobe", log=logs.append, on_progress=prog.append,
        poll=0.25, settle=1.5, chunk=10.0, lag=2.5, face=True, studio=True,
        elapsed_grace=0.5)
    lv.start()
    for frac in (0.30, 0.55, 0.80):
        time.sleep(0.5)
        rec.write_bytes(data[:int(len(data) * frac)])
    t0 = time.time()
    while time.time() - t0 < 8.0 and lv.state()["rows"] <= 0:
        time.sleep(0.05)
    mid = lv.state()
    total = live_stt.media_seconds("ffprobe", full) or 20.0
    check("녹화 중 미리 훑음 (pos>0 · rows>0)", mid["pos"] > 0.5 and mid["rows"] > 0, mid)
    check("녹화 중 선행 분석 비율 ≥ 40%", mid["pos"] / max(1.0, total) >= 0.40,
          (mid["pos"], total))
    time.sleep(0.4)
    rec.write_bytes(data)
    res = lv.wait_result(60)
    check("끝냄", lv.done() is True)
    check("결과 ok", res.get("ok") is True, res.get("error"))
    check("커버리지 ≈ 영상 길이", abs(res["커버리지"] - total) <= 1.2, (res["커버리지"], total))
    rows = res.get("스튜디오rows") or []
    want_n = int(round(res["커버리지"] * 2.0))
    check("화면 rows ≈ 2fps × 길이", abs(len(rows) - want_n) <= 2, (len(rows), want_n))
    check("rows 시각 오름차순·중복 없음",
          all(rows[i][0] < rows[i + 1][0] for i in range(len(rows) - 1)), len(rows))
    check("rows 각 줄에 리포트앵커·단신·비율", all(
        isinstance(r, dict) and "리포트앵커" in r and "단신" in r and "비율" in r
        for _t, r in rows[:5]), rows[0] if rows else None)
    check("진행 알림에 화면 줄 수", any(d.get("rows", 0) > 0 for d in prog), prog[:1])
    check("기록에 시작·끝", any("실시간 화면 분석 시작" in m for m in logs)
          and any("실시간 화면 분석 끝" in m for m in logs), logs[:3])
    check("얼굴 미등록 — 화면만 분석 안내", any("화면만" in m or "얼굴" in m for m in logs), logs[:2])
    check("얼굴rows 없음(등록 안 함)", not res.get("얼굴rows"), type(res.get("얼굴rows")))
    # 녹화 종료 직후 — 이 결과를 그대로 find_auto_segments 에 넘겨 재스캔 없이 구간 도출
    words = []
    for k in range(20):
        t = 0.6 + k * 0.95
        words.append((t, t + 0.6, ("기자입니다" if k in (6, 13) else f"말{k}")))
    words[-1] = (18.6, 19.4, "끝")
    old_scan, old_sdscan = fa.scan, sd.scan_video
    bomb = {"n": 0}

    def _bomb(*a, **k):
        bomb["n"] += 1
        raise AssertionError("재스캔하면 안 됩니다")

    fa.scan, sd.scan_video = _bomb, _bomb
    try:
        S = {"얼굴최소길이": 5.0, "얼굴최대길이": 30.0, "복합판단": True,
             "리포트검증사용": False, "첫구간최소사용": False, "얼굴단독": True}
        found, info = lm.find_auto_segments(FFMPEG, "ffprobe", full, S, prewords=words,
                                            precomputed_rows=res, progress=lambda m: None)
    finally:
        fa.scan, sd.scan_video = old_scan, old_sdscan
    check("미리 훑은 rows — 재스캔 0", bomb["n"] == 0, bomb["n"])
    check("종료 즉시 구간 도출", len(found) >= 1, [(f["start"], f["end"]) for f in found])
    check("구간 제목을 받아쓴 말로", any(f["제목"] and not str(f["제목"]).startswith("리포트")
                                          for f in found), [f["제목"] for f in found])


# ================================================================ 3) 실패 폴백
def test_live_video_fallback():
    section("3) 실패 폴백 — 읽지 못하는 파일은 ok=False")
    tmp = _tmp("bad")
    bad = tmp / "broken.mkv"
    bad.write_bytes(b"not a video " * 20000)       # 200KB > MIN_BYTES, ffmpeg 읽기 실패
    lv = live_video.LiveVideoAnalyzer(bad, FFMPEG, {}, ffprobe="ffprobe",
                                      log=lambda m: None, poll=0.2, settle=0.5,
                                      chunk=10.0, lag=2.5, elapsed_grace=0.5)
    lv.start()
    res = lv.wait_result(30)
    check("끝냄", lv.done() is True)
    check("ok=False (일반 스캔 폴백)", res.get("ok") is False, res.get("ok"))
    check("rows 없음", res.get("스튜디오rows") is None and res.get("얼굴rows") is None)
    check("실패 기록 남음", bool(res.get("error") or res.get("frames") == 0), res.get("error"))


# ================================================================ 4) find_articles rows 재사용
def test_find_articles_precomputed_rows():
    section("4) find_articles(precomputed_rows=) — 얼굴·화면 재스캔 0 · 보정에 rows 그대로")
    tmp = _tmp("art")
    video = _make_mkv(tmp / "v.mkv", sec=12.0)
    face_rows = [(i * 0.5, 4.0 <= i * 0.5 <= 12.0, 0.9 if 4.0 <= i * 0.5 <= 12.0 else 0.1)
                 for i in range(24)]
    studio_rows = [(i * 0.5, {"studio": 2.0 <= i * 0.5 < 4.0, "단신": False, "비율": 0.1,
                              "score": 0.7 if 2.0 <= i * 0.5 < 4.0 else 0.2,
                              "리포트앵커": 2.0 <= i * 0.5 < 4.0}) for i in range(24)]
    calls = {"fa_scan": 0, "sd_scan": 0, "refine": None, "face": None}
    saved = []

    def patch(obj, name, fn):
        saved.append((obj, name, getattr(obj, name)))
        setattr(obj, name, fn)

    def fake_prewords(ff, v, S, prewords, prompt="", progress=None, should_stop=None):
        return ([tuple(w) for w in prewords],
                {"label": "CPU", "engine": "cpu", "model": "t", "gpu": "", "reason": ""},
                {"소리 추출": 0, "받아쓰기": 0, "1단계": 0, "2단계": 0}, 12.0, False)

    def fake_match(articles, words, total=None, fps=30.0, hit_ratio=None, progress=None):
        return [{"no": 1, "start": 3.5, "end": 8.0, "score": 0.8, "찾음": True, "제목": "기사1",
                 "시작일치": 0.8, "끝일치": 0.8, "첫문장찾음": True, "끝문장찾음": True}]

    def spy_refine(found, ffmpeg, video_, **kw):
        calls["refine"] = kw.get("studio_rows")
        return found, []

    def spy_face(found, ffmpeg, video_, **kw):
        calls["face"] = kw.get("rows")
        return found, []

    try:
        patch(fa, "scan", lambda *a, **k: calls.__setitem__("fa_scan", calls["fa_scan"] + 1) or [])
        patch(sd, "scan_video",
              lambda *a, **k: calls.__setitem__("sd_scan", calls["sd_scan"] + 1) or [])
        patch(fa, "engine_state", lambda *a, **k: {"준비": True, "등록": 1, "안내": ""})
        patch(fa, "reference_embeddings", lambda *a, **k: [[1.0, 0.0]])
        patch(lm, "_transcribe_with_prewords", fake_prewords)
        patch(sm, "speech_available", lambda *a, **k: True)
        patch(lm, "_snap_found_rows", lambda ff, vid, found, **k: found)
        patch(sd, "refine_segments", spy_refine)
        patch(fa, "apply_face_anchor", spy_face)
        import article_segments as art
        patch(art, "match_articles", fake_match)
        S = {"복합판단": True, "복합기사": True, "복합얼굴": True, "복합스튜디오": True,
             "복합끝멘트": False, "얼굴인식": True, "스튜디오보정": True, "리포트검증사용": False,
             "첫구간규칙": False, "첫구간최소사용": False, "얼굴스캔간격": 2.0}
        words = [(i * 0.5, i * 0.5 + 0.4, "말") for i in range(22)]
        found = lm.find_articles(FFMPEG, video, S, [(1, "기사1 본문입니다"), (2, "기사2 본문입니다")],
                                 prewords=words, precomputed_rows={"얼굴rows": face_rows,
                                                                   "스튜디오rows": studio_rows})
    finally:
        for obj, name, val in reversed(saved):
            setattr(obj, name, val)
    check("find_articles 결과 있음", bool(found), found)
    check("fa.scan 호출 0", calls["fa_scan"] == 0, calls["fa_scan"])
    check("sd.scan_video 호출 0", calls["sd_scan"] == 0, calls["sd_scan"])
    check("refine_segments 가 스튜디오 rows 그대로 받음", calls["refine"] is studio_rows,
          type(calls["refine"]))
    check("apply_face_anchor 가 얼굴 rows 그대로 받음", calls["face"] is face_rows,
          type(calls["face"]))

    # combo_context 에 rows 를 주면 fa.scan·sd.scan_video 를 부르지 않음 (직접 확인)
    calls["fa_scan"] = calls["sd_scan"] = 0
    saved2 = []

    def patch2(obj, name, fn):
        saved2.append((obj, name, getattr(obj, name)))
        setattr(obj, name, fn)
    try:
        patch2(fa, "scan", lambda *a, **k: calls.__setitem__("fa_scan", calls["fa_scan"] + 1) or [])
        patch2(sd, "scan_video",
               lambda *a, **k: calls.__setitem__("sd_scan", calls["sd_scan"] + 1) or [])
        S = {"복합판단": True, "복합기사": False, "복합얼굴": True, "복합스튜디오": True,
             "복합끝멘트": False}
        ctx = lm.combo_context(FFMPEG, video, S=S, total=12.0, face_rows=face_rows,
                               studio_rows=studio_rows)
    finally:
        for obj, name, val in reversed(saved2):
            setattr(obj, name, val)
    check("combo_context — 재스캔 0", calls["fa_scan"] == 0 and calls["sd_scan"] == 0,
          (calls["fa_scan"], calls["sd_scan"]))
    check("combo_context — rows 그대로", ctx.get("얼굴rows") is face_rows
          and ctx.get("스튜디오rows") is studio_rows)


# ================================================================ 5) 기사 없이 자동 구간
def test_find_auto_segments():
    section("5) find_auto_segments — 기사 없이 화면 rows + 받아쓴 말로 구간·제목·설명")
    tmp = _tmp("auto")
    video = _make_mkv(tmp / "auto.mkv", sec=20.0)
    # 앵커 화면이 0~1.5초, 7~8.5초, 14~15.5초에 나오는 가짜 화면 rows → 리포트 [0,7],[7,14],[14,20]
    srows = []
    for i in range(40):
        t = i * 0.5
        anchor = (0 <= t < 1.5) or (7.0 <= t < 8.5) or (14.0 <= t < 15.5)
        srows.append((t, {"studio": anchor, "단신": False, "비율": 0.08,
                          "score": 0.7 if anchor else 0.2, "리포트앵커": anchor}))
    words = []
    phrases = ["첫번째 기사는 날씨 소식입니다", "두번째 기사는 교통 정보입니다",
               "세번째 기사는 문화 소식입니다"]
    for k, (a, b) in enumerate([(1.5, 7.0), (8.5, 14.0), (15.5, 20.0)]):
        for j in range(10):
            ws = a + j * 0.5
            words.append((ws, min(b, ws + 0.4), phrases[k]))
    words.append((19.8, 20.0, "끝"))
    S = {"얼굴최소길이": 2.0, "얼굴최대길이": 20.0, "복합판단": True,
         "리포트검증사용": False, "첫구간최소사용": False}
    old_scan, old_sdscan = fa.scan, sd.scan_video
    hit = {"n": 0}

    def _bomb(*a, **k):
        hit["n"] += 1
        raise AssertionError("미리 훑은 rows 가 있는데 재스캔하면 안 됩니다")

    fa.scan, sd.scan_video = _bomb, _bomb
    try:
        found, info = lm.find_auto_segments(
            FFMPEG, "ffprobe", video, S, prewords=words,
            precomputed_rows={"스튜디오rows": srows, "얼굴rows": None},
            progress=lambda m: None)
    finally:
        fa.scan, sd.scan_video = old_scan, old_sdscan
    check("재스캔 0", hit["n"] == 0)
    check("구간 3개", len(found) == 3, len(found))
    check("시작 근처 0·7·14초", all(abs(float(f["start"]) - want) <= 0.4
                                 for f, want in zip(found, (0.0, 7.0, 14.0))),
          [f["start"] for f in found])
    check("끝 근처 7·14·20초", all(abs(float(f["end"]) - want) <= 0.4
                                for f, want in zip(found, (7.0, 14.0, 20.0))),
          [f["end"] for f in found])
    check("방식 화면", info.get("방식") == "화면", info.get("방식"))
    check("제목이 받아쓴 내용으로 채워짐", all(f["제목"] and "날씨" in f["제목"] or
                                               "교통" in f["제목"] or "문화" in f["제목"]
                                               for f in found), [f["제목"] for f in found])
    check("설명 자동 채움", all(f.get("설명") for f in found), [f.get("설명") for f in found])
    check("기사 칸 글 = 제목+설명", all((f.get("기사") or "").startswith(f["제목"]) for f in found),
          [f.get("기사", "")[:30] for f in found])
    check("구간 겹침 없음", all(found[i]["end"] <= found[i + 1]["start"]
                                for i in range(len(found) - 1)),
          [(f["start"], f["end"]) for f in found])

    # rows 를 안 주면 직접 스캔 (sd.scan_video) — 폴백 확인
    hit2 = {"sd": 0, "fa": 0}
    old_scan, old_sdscan, old_tr = fa.scan, sd.scan_video, lm._transcribe_for_analysis

    def fake_sdscan(ff, v, total, **k):
        hit2["sd"] += 1
        return srows

    def fake_tr(ff, v, S_, prompt="", progress=None, should_stop=None, **k):
        return (words, {"label": "CPU", "engine": "cpu", "model": "t", "gpu": "",
                        "reason": ""}, {"소리 추출": 0, "받아쓰기": 0}, 20.0, False)

    fa.scan = lambda *a, **k: hit2.__setitem__("fa", hit2["fa"] + 1) or []
    sd.scan_video = fake_sdscan
    lm._transcribe_for_analysis = fake_tr
    try:
        found2, info2 = lm.find_auto_segments(FFMPEG, "ffprobe", video, S,
                                              precomputed_rows=None,
                                              progress=lambda m: None)
    finally:
        fa.scan, sd.scan_video, lm._transcribe_for_analysis = old_scan, old_sdscan, old_tr
    check("rows 없으면 화면 직접 스캔", hit2["sd"] == 1, hit2)
    check("직접 스캔도 구간 3개", len(found2) == 3, len(found2))

    # 화면·얼굴이 모두 안 되면 발화만으로
    reps = lm.speech_segments(
        [(1.0, 2.0, "첫 소식입니다"), (2.5, 3.0, "기자입니다"),
         (8.0, 9.0, "둘째 소식입니다"), (9.5, 10.0, "기자입니다"),
         (15.0, 16.0, "셋째 소식입니다")],
        total=20.0, min_len=5.0, max_len=30.0, gap_sec=3.0)
    check("speech_segments — 발화로 구간 나눔", 2 <= len(reps) <= 4, reps)
    check("speech_segments — 겹침 없음", all(reps[i]["end"] <= reps[i + 1]["start"]
                                              for i in range(len(reps) - 1)), reps)
    check("auto_segment_title — 끝말에서 끊음",
          lm.auto_segment_title("오늘 서울 지역에 많은 비가 내리겠습니다 기상청은") ==
          "오늘 서울 지역에 많은 비가 내리겠습니다",
          lm.auto_segment_title("오늘 서울 지역에 많은 비가 내리겠습니다 기상청은"))
    check("auto_segment_summary — 길면 줄임", lm.auto_segment_summary("가나다 " * 80, 30).endswith("…"))


# ================================================================ 6) Auto 동작 · 화면
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm230_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm230_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def _pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        time.sleep(pause)


class _FakeLive:
    def __init__(self, words, res):
        self._words, self._res = words, res

    def done(self):
        return True

    def words_now(self):
        return list(self._words)

    def state(self):
        return {"pos": 20.0, "words": len(self._words), "audio": 20.0,
                "chunks": 2, "rows": 40, "face": 0}

    def result(self):
        return dict(self._res)


def test_auto_mode_logic():
    section("6) Auto 동작 — '구간만 찾기' 면 자르기·업로드 없이 구간 카드만 · 설정 저장")
    tmp = _tmp("mode")
    # --- 껍데기에서 바로 확인 (DISPLAY 없어도 되는 부분)
    p = object.__new__(mode_ui.LandscapePanel)
    p.v = {"watch": types.SimpleNamespace(get=lambda: True),
           "auto_mode": types.SimpleNamespace(get=lambda: "segments")}
    check("auto_mode() → segments", p.auto_mode() == "segments", p.auto_mode())
    p.v["auto_mode"] = types.SimpleNamespace(get=lambda: "full")
    check("auto_mode() → full", p.auto_mode() == "full", p.auto_mode())
    p.v["auto_mode"] = types.SimpleNamespace(get=lambda: "")
    check("auto_mode() 기본 full", p.auto_mode() == "full", p.auto_mode())

    # --- 실제 App (Xvfb 있으면)
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 화면 검사는 건너뜀 — sm_audit_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    try:
        mod = _load_app()
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 60)
        app.set_mode("land")
        _pump(root, 40)
        pl = app.land_panel
        check("Auto 동작 콤보 있음", getattr(pl, "cb_auto_mode", None) is not None)
        check("기본값 full (기존 동작 유지)", app.v_auto_mode.get() == "full", app.v_auto_mode.get())
        check("콤보 값 두 가지", pl.cb_auto_mode.cget("values") and
              len(list(pl.cb_auto_mode.cget("values"))) == 2, pl.cb_auto_mode.cget("values"))
        check("실시간 화면·얼굴 분석 체크", getattr(pl, "cb_live_video", None) is not None)
        check("실시간 화면·얼굴 기본 켜짐", app.v_livevideo.get() is True)

        # 콤보를 '구간만 찾기'로 바꾸면 app 값·설정.ini 저장
        pl.auto_mode_label.set(pl.AUTO_MODE_SEG_LABEL)
        pl._auto_mode_changed()
        _pump(root, 10)
        check("콤보 바꾸면 app.v_auto_mode = segments", app.v_auto_mode.get() == "segments")
        check("설정.ini Auto동작 저장", str(lm.load_land_settings().get("Auto동작")) == "segments",
              lm.load_land_settings().get("Auto동작"))
        check("안내 줄 바뀜", "구간 카드" in pl.l_auto_mode_note.cget("text"),
              pl.l_auto_mode_note.cget("text"))
        pl.auto_mode_label.set(pl.AUTO_MODE_FULL_LABEL)
        pl._auto_mode_changed()
        _pump(root, 10)
        check("되돌리면 full", app.v_auto_mode.get() == "full")

        # --- apply_face_reports — 확인 후 제작(confirm_only): start() 미호출 + 완료 안내 + 자동 기사/설명
        video = _make_mkv(tmp / "rec2.mkv", sec=6.0)
        pl.v["video"].set(str(video))
        _pump(root, 5)
        app.v_watch.set(True)
        pl.v["watch"].set(True)
        statuses = []
        started = []
        real_status, real_start = app.set_auto_status, pl.start
        app.set_auto_status = lambda stage, detail="", file="": statuses.append((stage, detail, file))
        pl.start = lambda *a, **k: started.append("start")
        try:
            pl._confirm_only = True
            pl._auto_start = False
            pl._found_source = "자동"
            pl.v["yt1_title"].set("예전 녹화의 자동 제목")
            pl._auto_titles = {1}
            reps = [{"no": 1, "start": 1.0, "end": 5.0, "score": 1.0, "찾음": True,
                     "자동진행": True, "자동구간": True, "방식": "화면", "길이": 4.0,
                     "제목": "테스트 기사 제목", "설명": "테스트 기사 설명입니다",
                     "기사": "테스트 기사 제목\n테스트 기사 설명입니다", "검토이유": []}]
            pl.apply_face_reports(reps, {"뺀구간": [], "방식": "화면"})
            _pump(root, 20)
            check("구간만 찾기 — 자르기/제작 미실행", started == [], started)
            check("구간 카드 채워짐", pl.v["s1_on"].get() is True
                  and pl.v["s1_start"].get() != "" and pl.v["s1_end"].get() != "",
                  (pl.v["s1_start"].get(), pl.v["s1_end"].get()))
            check("제목 자동 채움", pl.v["yt1_title"].get() == "테스트 기사 제목",
                  pl.v["yt1_title"].get())
            check("자동 제목은 새 녹화에서 새 제목으로", pl.v["yt1_title"].get() != "예전 녹화의 자동 제목"
                  and 1 in pl._auto_titles, (pl.v["yt1_title"].get(), pl._auto_titles))
            check("기사 칸 자동 채움", "테스트 기사 설명" in (pl._articles.get(1) or ""),
                  pl._articles.get(1))
            check("자동 기사 표시", 1 in getattr(pl, "_articles_auto", set()), pl._articles_auto)
            check("구간 설명 기억", (pl._seg_desc or {}).get(1) == "테스트 기사 설명입니다",
                  pl._seg_desc)
            check("완료 안내 호출", any(s[0] == "구간 찾기 완료" and "확인 후 제작" in s[1]
                                      for s in statuses), statuses[-2:])
            check("_confirm_only 해제", pl._confirm_only is False)
            # 상태 문구
            app.v_watch.set(True)
            app.set_auto_status = real_status
            app.set_auto_status("구간 찾기 완료", "확인 후 제작하세요", video.name)
            _pump(root, 10)
            check("AUTO 상태 줄 — 구간 찾기 완료 안내",
                  "✅ 구간 찾기 완료" in app.v_watch_state.get()
                  and "확인 후 제작하세요" in app.v_watch_state.get(),
                  app.v_watch_state.get())
            check("AUTO 바 제목에도 완료", "구간 찾기 완료" in pl.l_auto.cget("text"),
                  pl.l_auto.cget("text"))
            # 하루 뒤 새 녹화 — 자동 기사는 지움, 직접 쓴 기사는 남김
            pl.set_article(2, "직접 쓴 기사 제목\n직접 쓴 본문", quiet=True)
            check("직접 쓴 기사는 자동 표시 아님", 2 not in pl._articles_auto)
            pl.clear_auto_articles()
            _pump(root, 10)
            check("clear_auto_articles — 자동 기사 지움", (pl._articles.get(1) or "") == "",
                  pl._articles.get(1))
            check("clear_auto_articles — 직접 기사 남김", "직접 쓴 본문" in (pl._articles.get(2) or ""),
                  pl._articles.get(2))
            check("clear_auto_articles — 자동 제목도 비움", pl.v["yt1_title"].get() == "",
                  pl.v["yt1_title"].get())
        finally:
            app.set_auto_status = real_status
            pl.start = real_start
            app.v_watch.set(False)
            pl.v["watch"].set(False)

        # --- _watch_begin — segments_only 와 full 에서 넘기는 값
        for i in range(1, 5):
            try:
                pl.set_article(i, "", quiet=True)
            except Exception:
                pass
        pl._articles_auto = set()
        got = {}

        def stub_face(**kw):
            got.update(kw)
            app.set_busy(True)              # 실제 작업이 시작된 것처럼

        real_face = pl.find_by_face
        pl.find_by_face = stub_face
        try:
            res = {"ok": True, "얼굴rows": None,
                   "스튜디오rows": [(0.0, {"studio": True})], "커버리지": 6.0}
            words = [(0.0, 0.5, "안녕하세요")]
            app.v_auto_mode.set("segments")
            app._lives[str(video)] = _FakeLive(words, res)
            app._live_videos[str(video)] = _FakeLive(words, res)
            app._begun.clear()
            app.busy = False
            app._watch_begin(video)
            _pump(root, 10)
            check("segments — auto_start=False", got.get("auto_start") is False, got)
            check("segments — auto_split=True", got.get("auto_split") is True, got)
            check("segments — confirm_only=True", got.get("confirm_only") is True, got)
            check("segments — prewords 그대로", got.get("prewords") == words, got.get("prewords"))
            check("segments — precomputed rows 그대로",
                  isinstance(got.get("precomputed"), dict) and got["precomputed"].get("ok") is True,
                  type(got.get("precomputed")))
            got.clear()
            app.set_busy(False)
            app.v_auto_mode.set("full")
            app._lives[str(video)] = _FakeLive(words, res)
            app._live_videos[str(video)] = _FakeLive(words, res)
            app._begun.clear()
            app._watch_begin(video)
            _pump(root, 10)
            check("full — auto_start=True", got.get("auto_start") is True, got)
            check("full — confirm_only=False", got.get("confirm_only") is False, got)
        finally:
            pl.find_by_face = real_face
            app.set_busy(False)
            app.v_auto_mode.set("full")
            app._begun.clear()
            app._lives.clear()
            app._live_videos.clear()
    finally:
        try:
            sm.설정파일 = old_ini
            sm.invalidate_settings_cache()
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def main():
    print("쇼츠 메이커 v2.3.0 검사")
    prev.main()
    print()
    test_wiring()
    test_live_video_growth()
    test_live_video_fallback()
    test_find_articles_precomputed_rows()
    test_find_auto_segments()
    test_auto_mode_logic()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for item in FAIL:
            print("  ✖", item[0] if isinstance(item, tuple) else item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
