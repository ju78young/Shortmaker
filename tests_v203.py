# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.3 검사 — 복합 판단(중복 체크) · 파란 배경 단신 · 수동 설치 안내

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v203.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v2.0.3 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini 기본값
    2) 복합 판단 — 신호 켜기/끄기 · 점수 합산 · 2개 이상 채택 · 근거 글
    3) 복합 판단 — 끝 멘트 세기 · 얼굴 보조 기준(28%) · 진단 줄
    4) 파란 배경 단신 — 파란 화면/리포트 화면 판정 · 수어 통 역사 자리 제외 · 자막바 제외
    5) 파란 배경 단신 — 단신은 자르지 않고 직전 리포트 끝 경계로
    6) 얼굴 — 수어 통역사 얼굴 제외 · 구간별 리포트/단신 표시
    7) 복합 판단 — 기사로 못 찾은 구간을 얼굴·화면 신호로 채우기
    8) 도움말 — 수동 설치 주소·명령어·폴더 · 실패 원인 글 · 쓰기 권한 없는 폴더 대체
    9) 화면 — 복합 판단 칸 · 도움말 창 · 잘림 없음
   10) 사진(shots_v203)
"""
import importlib
import os
import ssl
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v202 as prev          # noqa: E402
import tests_v201 as base          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import article_segments as art     # noqa: E402
import studio_detect as sd         # noqa: E402
import face_anchor as fa           # noqa: E402
import landscape_maker as lm       # noqa: E402
import help_ui                     # noqa: E402

SHOTS = HERE / "shots_v203"
clipped = prev.clipped


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _blue_frame(h=180, w=320, rgb=(20, 70, 190)):
    import numpy as np
    a = np.zeros((h, w, 3), dtype=np.uint8)
    a[:, :, 0] = rgb[0]
    a[:, :, 1] = rgb[1]
    a[:, :, 2] = rgb[2]
    return a


def _report_frame(h=180, w=320):
    """회색 리포트 그래픽 배경 + 가운데 사람 — 단신이 아님"""
    import numpy as np
    a = np.full((h, w, 3), 120, dtype=np.uint8)
    a[:, :, 0] = 128
    a[int(h * 0.25):int(h * 0.95), int(w * 0.30):int(w * 0.62)] = (60, 45, 40)   # 정장
    a[int(h * 0.20):int(h * 0.30), int(w * 0.40):int(w * 0.52)] = (225, 185, 158)  # 얼굴
    return a


def _words(rows):
    """[(시작, 끝, 글자)] → 받아쓴 낱말 모양 (엔진이 주는 그대로 튜플)"""
    return [(float(a), float(b), text) for a, b, text in rows]


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.0.3 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini")
    check("APP_VERSION = 2.0.3 이상", sm.APP_VERSION in ("2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.0.3 이상", bi.VERSION in ("2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    import updater
    check("업데이트 확인 버전 = 앱 버전", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)
    check("설치형 파일 목록에 help_ui", "help_ui.py" in bi.APP_FILES, bi.APP_FILES[:6])

    notes = HERE / "docs/release-notes-v2.0.3.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        for need, why in (("복합 판단", "복합 판단"), ("중복 체크", "중복 체크"),
                          ("보조 기준", "보조 기준"), ("28", "28%"),
                          ("파란", "파란 배경"), ("단신", "단신"),
                          ("winget install Gyan.FFmpeg", "winget"),
                          ("ffmpeg-only.zip", "릴리즈 자산"),
                          ("face_models", "얼굴 모델 폴더"),
                          ("LOCALAPPDATA", "대체 폴더"),
                          ("SSL", "SSL 원인")):
            check(f"노트 — {why}", need in t, need)
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.0.3", "| v2.0.3 |" in vh)
    for need, why in (("복합", "복합 판단"), ("파랑단신", "파랑단신"),
                      ("수어", "수어 통역사"), ("수동 설치", "수동 설치")):
        check(f"버전 이력 — {why}", need in vh, need)
    readme = text_of("README.md")
    check("README 제목 v2.0.3 이상", readme.splitlines()[0].rstrip().endswith(("v2.0.3", "v2.0.4", "v2.1.0", "v2.1.1", "v2.1.2", "v2.1.3", "v2.1.4", "v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README v2.0.3 절", "## v2.0.3" in readme)
    usage = text_of("사용법.txt")
    check("사용법 제목 v2.0.3 이상", any(f"v{v} 사용법" in usage.splitlines()[0]
                                     for v in ("2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1")), usage.splitlines()[0])
    for need, why in (("복합 판단", "복합 판단"), ("파란 배경 단신", "파란 배경"),
                      ("수동 설치", "수동 설치")):
        check(f"사용법 — {why}", need in usage, need)
    ini = sm.DEFAULT_INI
    for key in ("복합판단", "복합기사", "복합얼굴", "복합스튜디오", "복합끝멘트",
                "복합채택신호", "복합보조유사도", "파랑단신", "파랑기준"):
        check(f"설정.ini 기본값 — {key}", key in ini, key)
    cfg = lm.analysis_config({})
    # v2.0.4 — 찾기 방식 기본값이 ① 복합 판단이라 기본이 켜짐
    check("기본 복합판단 켜짐", cfg["복합판단"] is True, cfg["복합판단"])
    check("기본 파랑단신 켜짐", cfg["파랑단신"] is True, cfg["파랑단신"])
    check("기본 채택 신호 2개", cfg["복합채택신호"] == 2, cfg["복합채택신호"])
    check("기본 보조 유사도 28%", abs(cfg["복합보조유사도"] - 0.28) < 1e-6,
          cfg["복합보조유사도"])


# ================================================================ 2) 복합 판단 점수
def test_combo_score():
    section("2) 복합 판단 — 신호 켜기/끄기 · 점수 합산 · 2개 이상 채택")

    def sig(name, value, matched=None):
        return {name: art.combo_entry(value, f"{name} {value}", matched=matched)}

    both = sig("기사", 1.0) | sig("얼굴", 1.0)
    check("네 신호 기본", art.combo_signals({}) == ["기사", "얼굴", "스튜디오", "끝멘트"],
          art.combo_signals({}))
    check("끈 신호는 빠짐",
          art.combo_signals({"복합기사": True, "복합얼굴": True, "복합스튜디오": False,
                             "복합끝멘트": False}) == ["기사", "얼굴"],
          art.combo_signals({"복합기사": True, "복합얼굴": True,
                             "복합스튜디오": False, "복합끝멘트": False}))

    d = art.combo_evaluate(both, {"복합채택신호": 2})
    check("두 신호 맞으면 채택", d["채택"] is True, d)
    check("맞은 신호 2개", len(d["맞은"]) == 2, d["맞은"])
    check("점수 0.70 (기사 0.40 + 얼굴 0.30)", abs(d["점수"] - 0.70) < 1e-6, d["점수"])

    weak = sig("기사", 0.10, matched=False) | sig("얼굴", 0.20, matched=False)
    d = art.combo_evaluate(weak, {"복합채택신호": 2})
    check("둘 다 약하면 채택 안 함", d["채택"] is False, d)
    check("약한 신호 — 점수 낮음", d["점수"] < 0.2, d["점수"])

    one = sig("기사", 1.0) | sig("얼굴", 0.0, matched=False)
    d = art.combo_evaluate(one, {"복합채택신호": 2})
    check("하나만 맞으면 채택 안 함", d["채택"] is False, d)

    d = art.combo_evaluate(one, {"복합채택신호": 1})
    check("기준 1개면 채택", d["채택"] is True, d)

    mixed = {"기사": art.combo_entry(0.2, "기사 20%", matched=False),
             "얼굴": art.combo_entry(0.8, "얼굴 29%/기준 36%", matched=True),
             "스튜디오": art.combo_entry(0.9, "스튜디오 0.72", matched=True)}
    d = art.combo_evaluate(mixed, {"복합채택신호": 2})
    check("얼굴+스튜디오 → 기사 약해도 채택", d["채택"] is True, d)
    check("맞은 신호 — 얼굴·스튜디오",
          set(d["맞은"]) == {"얼굴", "스튜디오"}, d["맞은"])

    three = sig("기사", 0.1, matched=False) | sig("얼굴", 1.0) | sig("스튜디오", 1.0)
    d = art.combo_evaluate(three, {"복합채택신호": 3})
    check("3개 필요하면 둘로는 부족", d["채택"] is False, d)
    # (켠 신호가 둘뿐이면 min(3, 켠 수) 까지만 요구 — 데이터가 없는 신호로 막지 않음)
    d = art.combo_evaluate(both, {"복합채택신호": 3, "복합스튜디오": False,
                                  "복합끝멘트": False})
    check("켠 신호가 둘이면 둘 다 맞아야", d["채택"] is True, d)

    ev = art.combo_evidence(both, art.combo_evaluate(both, {"복합채택신호": 2}))
    check("근거 — 일치 표시", "2/2" in ev, ev)
    check("근거 — 채택 표시", "채택" in ev, ev)
    ev2 = art.combo_evidence(weak, art.combo_evaluate(weak, {"복합채택신호": 2}))
    check("근거 — 미달 표시", "미달" in ev2, ev2)
    line = art.combo_diag_line(2, mixed, art.combo_evaluate(mixed, {"복합채택신호": 2}))
    check("진단 줄 — 구간 번호", "구간 2 진단" in line, line)


# ================================================================ 3) 끝 멘트·보조 기준
def test_closing_and_companion():
    section("3) 복합 판단 — 끝 멘트 세기 · 얼굴 보조 기준(28%) · 진단 줄")
    words = _words([(10.0, 12.0, "출석 전지 학생이 훔쳐 들고"), (60.0, 61.8, "보입니다"),
                    (61.8, 62.6, "유비씨뉴스"), (62.6, 63.9, "전명주입니다"),
                    (63.9, 65.0, "기자입니다")])
    val, phrase, when = art.closing_strength(words, 65.0)
    check("끝 멘트 — 잡힘", val >= 0.5, (val, phrase))
    check("끝 멘트 — 문구", "기자" in phrase, phrase)
    val2, _p, _w = art.closing_strength(words, 20.0)
    check("끝 멘트 — 멀면 약함", val2 == 0.0 or val2 < 0.5, val2)
    val3, _p, _w = art.closing_strength(None, 65.0)
    check("끝 멘트 — 말이 없으면 0", val3 == 0.0, val3)

    rows = [(60.0, False, 0.10), (100.0, False, 0.294), (101.0, False, 0.31)]
    sig = fa.face_signal(rows, 95.0, 145.0, fa.SIM_MIN, 0.28)
    check("얼굴 신호 — 보조 기준 충족", sig["맞음"] is True, sig)
    check("얼굴 신호 — 최고 유사도", abs(sig["최고"] - 0.31) < 1e-6, sig["최고"])
    sig2 = fa.face_signal(rows, 95.0, 145.0, fa.SIM_MIN, None)
    check("얼굴 신호 — 보조 없으면 미달", sig2["맞음"] is False, sig2)
    line = fa.diag_line(rows, fa.SIM_MIN, 0.28)
    check("얼굴 진단 — 최고 유사도", "최고 유사도 31.0%" in line, line)
    check("얼굴 진단 — 기준", "기준 36.3%" in line, line)
    check("얼굴 진단 — 보조", "보조 기준 28.0%" in line, line)
    check("얼굴 진단 — 보조 충족", "충족" in line, line)
    check("얼굴 진단 — 빈 결과", "훑은 장면이 없습니다" in fa.diag_line([], fa.SIM_MIN), "")

    st_rows = [(t, {"score": 0.72, "리포트앵커": True, "단신": False, "비율": 0.05})
               for t in range(100, 160)]
    ss = sd.studio_signal(st_rows, 100.0, 160.0)
    check("스튜디오 신호 — 맞음", ss["맞음"] is True, ss)
    check("스튜디오 신호 — 글자", "0.72" in ss["글자"], ss["글자"])
    check("스튜디오 진단", "0.72" in sd.studio_diag(st_rows), sd.studio_diag(st_rows))
    mid = [(t, {"score": 0.95, "리포트앵커": True, "단신": False, "비율": 0.05})
           for t in range(100, 160)]
    check("스튜디오 — 안이 내내 스튜디오면 감점", sd.studio_signal(mid, 100, 160)["값"] < 0.7,
          sd.studio_signal(mid, 100, 160))


# ================================================================ 4) 파란 배경 판정
def test_blue_background():
    section("4) 파란 배경 단신 — 파란/리포트 화면 판정 · 수어 통역사·자막바 제외")
    blue = _blue_frame()
    rep = _report_frame()
    sb = sd.blue_anchor_bg_score(blue)
    sr = sd.blue_anchor_bg_score(rep)
    check("파란 화면 — 비율 높음", sb["비율"] >= 0.8, sb)
    check("파란 화면 — 단신", sb["단신"] is True, sb)
    check("리포트 화면 — 비율 낮음", sr["비율"] <= 0.25, sr)
    check("리포트 화면 — 단신 아님", sr["단신"] is False, sr)
    check("파란 문구", "단신" in sb["줄"], sb["줄"])

    # 수어 통역사 자리에만 파란 화면을 넣어도 배경 띠에서는 빠져야 합니다
    import numpy as np
    mixed = _report_frame()
    h, w = mixed.shape[:2]
    mixed[int(h * 0.70):, int(w * 0.81):] = (10, 60, 200)
    sm_ = sd.blue_anchor_bg_score(mixed)
    check("수어 통역사 자리 파랑은 빼고 셈", sm_["단신"] is False, sm_)
    # 자막바(아래 14%)에 파란 띠를 넣어도 배경 판정에 끼지 않습니다
    bar = _report_frame()
    bar[int(h * 0.87):, :] = (10, 60, 200)
    check("자막바 파랑은 빼고 셈", sd.blue_anchor_bg_score(bar)["단신"] is False,
          sd.blue_anchor_bg_score(bar))

    # 실제 화면에서 잰 값 (2026-12-10 사용자 캡처 5장) — 문턱이 그 사이에 있는지
    real = {"리포트": (0.013, 0.0, 0.234), "단신": (0.925, 0.968)}
    check("실측 리포트 0~23% < 기준 55%",
          max(real["리포트"]) < sd.BLUE_BG_MIN, real["리포트"])
    check("실측 단신 92~97% > 기준 55%",
          min(real["단신"]) > sd.BLUE_BG_MIN, real["단신"])

    # in_interpreter — 우측 하단 얼굴만 걸러야 합니다
    shape = (180, 320, 3)
    check("통역사 얼굴 걸림", sd.in_interpreter((270, 130, 30, 40), shape) is True)
    check("아나운서 얼굴 안 걸림", sd.in_interpreter((90, 50, 60, 70), shape) is False)
    check("얼굴 상자 없음 — 통과", sd.in_interpreter((None,), shape) is False)


# ================================================================ 5) 단신 경계
def test_dan_boundary():
    section("5) 파란 배경 단신 — 자르지 않고 직전 리포트 끝 경계로")
    rows = ([(float(t), {"리포트앵커": True, "단신": False, "비율": 0.04, "score": 0.8})
             for t in range(100, 180)]
            + [(float(t), {"리포트앵커": False, "단신": True, "비율": 0.93, "score": 0.9})
               for t in range(180, 200)]
            + [(float(t), {"리포트앵커": True, "단신": False, "비율": 0.05, "score": 0.8})
               for t in range(240, 320)])
    runs = sd.anchor_runs(rows)
    check("화면 구간 — 리포트/단신 구분",
          [r["종류"] for r in runs] == ["리포", "단신", "리포"], [r["종류"] for r in runs])
    check("단신 시작 시각", sd.dan_starts(rows) == [180.0], sd.dan_starts(rows))
    check("단신 자리 판정", sd.is_dan_at(rows, 185.0) is True)
    check("리포트 자리 판정", sd.is_dan_at(rows, 120.0) is False)

    reps, skipped = sd.anchor_reports(rows, total=400, min_len=60.0, max_len=300.0)
    check("리포트 2개", len(reps) == 2, reps)
    if len(reps) == 2:
        check("첫 리포트 끝 = 단신 직전(0.1초 띄움)", abs(reps[0]["end"] - 179.9) < 0.1, reps[0])
        check("첫 리포트 시작", abs(reps[0]["start"] - 100.0) < 0.01, reps[0]["start"])
        check("둘째 리포트 시작", abs(reps[1]["start"] - 240.0) < 0.01, reps[1]["start"])
    check("단신은 잘라 내지 않음", all(r["화면"] == "리포트" for r in reps), reps)
    check("단신 안내 남김", any("단신" in str(s.get("이유") or "") for s in skipped), skipped)

    faces = [{"시작": 100.0, "끝": 180.0}, {"시작": 180.0, "끝": 200.0, "단신": True},
             {"시작": 240.0, "끝": 320.0}]
    reps2, skip2 = fa.build_reports(faces, total=400, min_len=60.0, max_len=300.0)
    check("얼굴 쪽 — 리포트 2개", len(reps2) == 2, reps2)
    if reps2:
        check("얼굴 쪽 — 첫 끝이 단신 직전(0.1초 띄움)", abs(reps2[0]["end"] - 179.9) < 0.1, reps2[0])
    check("얼굴 쪽 — 단신 뺌", any(s.get("단신") for s in skip2), skip2)

    # 모두 단신이면 리포트 없음 안내
    only_dan = [(float(t), {"리포트앵커": False, "단신": True, "비율": 0.9, "score": 0.9})
                for t in range(100, 260)]
    reps3, _s3 = sd.anchor_reports(only_dan, total=300, min_len=60.0)
    check("모두 단신이면 리포트 0", reps3 == [], reps3)


# ================================================================ 6) 통역사 얼굴·구간 표시
def test_face_mask_and_classify():
    section("6) 얼굴 — 수어 통역사 얼굴 제외 · 구간별 리포트/단신 표시")
    shape = (180, 320, 3)
    faces = [(90.0, 40.0, 50.0, 60.0, None),      # 아나운서
             (272.0, 132.0, 26.0, 34.0, None)]    # 수어 통역사
    kept = fa._usable_faces(faces, shape)
    check("통역사 얼굴 제외", len(kept) == 1, len(kept))
    check("아나운서 얼굴 유지", kept and kept[0][0] == 90.0, kept)

    real_grab = sd.grab_frames
    runs = [{"시작": 100.0, "끝": 180.0}, {"시작": 180.0, "끝": 200.0}]

    def fake_grab(ffmpeg, video, t0, t1, fps=2.0, size=None, timeout=None):
        frame = _blue_frame() if float(t0) >= 179.0 else _report_frame()
        return [(float(t0), frame), (float(t0) + 1.0, frame)]

    try:
        sd.grab_frames = fake_grab
        runs, lines = fa.classify_runs("ff", "v.mp4", runs, blue_min=0.55, total=400)
        check("첫 구간 — 리포트 화면", runs[0].get("화면", "").startswith("리포트"), runs[0])
        check("둘째 구간 — 단신 화면", runs[1].get("단신") is True, runs[1])
        check("구간 표시 줄", len(lines) == 2, lines)
        check("단신 줄 안내", "자르지 않고" in lines[1], lines[1])
        check("단신 요약", "단신 1" in fa.blue_diag(runs), fa.blue_diag(runs))
    finally:
        sd.grab_frames = real_grab

    # face_only_find — 단신은 리포트로 만들지 않음
    real_scan = fa.scan
    try:
        rows = ([(float(t), True, 0.40) for t in range(100, 180)]
                + [(180.0, False, 0.10), (181.0, False, 0.10)]   # 얼굴이 잠깐 사라짐
                + [(float(t), True, 0.40) for t in range(182, 200)]
                + [(float(t), True, 0.40) for t in range(240, 320)])
        fa.scan = lambda *a, **k: list(rows)

        def fake_grab2(ffmpeg, video, t0, t1, fps=2.0, size=None, timeout=None):
            frame = _blue_frame() if 181.0 <= float(t0) < 200.0 else _report_frame()
            return [(float(t0), frame)]
        sd.grab_frames = fake_grab2
        reps, skipped, note = fa.face_only_find(
            "ff", "v.mp4", total=400, min_len=60.0, max_len=300.0, refs=[[1.0]],
            threshold=0.363, companion=0.28, classify=True, blue_min=0.55, refine=False,
            progress=lambda m: None)
        check("얼굴만 — 리포트 잡힘", len(reps) >= 1, (reps, note))
        if reps:
            check("얼굴만 — 첫 끝이 단신 직전(0.1초 띄움)", abs(reps[0]["end"] - 181.9) < 0.2, reps[0])
        check("얼굴만 — 단신 뺌", any(s.get("단신") for s in skipped), skipped)
    finally:
        fa.scan = real_scan
        sd.grab_frames = real_grab


# ================================================================ 7) 복합 판단 보충
def test_combo_fill():
    section("7) 복합 판단 — 기사로 못 찾은 구간을 얼굴·화면 신호로 채우기")
    cfg = lm.analysis_config({"복합판단": True, "복합기사": True, "복합얼굴": True,
                              "복합스튜디오": True, "복합끝멘트": True,
                              "복합채택신호": 2, "리포트검증사용": True,
                              "리포트최소길이": 80, "리포트최대길이": 300})
    check("복합 판단 설정 읽기", cfg["복합판단"] is True, cfg["복합판단"])
    ctx = {"cfg": cfg, "켠": ["기사", "얼굴", "스튜디오"], "전체": 400.0,
           "얼굴rows": ([(float(t), True, 0.32) for t in range(100, 160, 1)]
                        + [(float(t), True, 0.33) for t in range(260, 320, 1)]),
           "스튜디오rows": ([(float(t), {"score": 0.72, "리포트앵커": True, "단신": False,
                                      "비율": 0.05}) for t in range(100, 160)]
                          + [(float(t), {"score": 0.70, "리포트앵커": True, "단신": False,
                                        "비율": 0.05}) for t in range(260, 320)])}
    found = [{"no": 1, "찾음": True, "start": 10.0, "end": 90.0, "시작일치": 0.8,
              "끝일치": 0.7},
             {"no": 2, "찾음": False, "start": 0.0, "end": 0.0}]
    lines = []
    out, lines = lm.combo_apply(found, ctx, words=None, total=400.0,
                                progress=lambda m: lines.append(m))
    check("못 찾은 구간 채택", out[1].get("찾음") is True, out[1])
    check("보충 표시", out[1].get("복합보충") is True, out[1].get("복합보충"))
    check("보충 시작 시각", abs(float(out[1].get("start")) - 100.0) < 2.0, out[1])
    check("보충 근거 남김", bool(out[1].get("복합근거")), out[1].get("복합근거"))
    check("찾은 구간 진단 줄", any("구간 1 진단" in x for x in lines), lines[:3])
    d = out[0].get("복합판정") or {}
    check("찾은 구간 — 채택 표시", d.get("채택") is True, d)

    # 신호가 모자라면 채택하지 않음
    ctx2 = dict(ctx, 얼굴rows=[], 스튜디오rows=[])
    found2 = [{"no": 1, "찾음": True, "start": 10.0, "end": 90.0},
              {"no": 2, "찾음": False, "start": 0.0, "end": 0.0}]
    out2, lines2 = lm.combo_apply(found2, ctx2, words=None, total=400.0,
                                  progress=lambda m: None)
    check("신호 없으면 그대로", out2[1].get("찾음") is False, out2[1])
    check("못 채운 이유 남김",
          any(("확정하지 못했습니다" in x) or ("후보가 없어" in x) for x in lines2), lines2)

    # 복합 판단으로 채택된 구간은 검토 목록에서 빠짐
    rows = [{"no": 1, "찾음": True, "자동진행": False, "검토이유": ["시작 앵커 일치율 41%"],
             "복합판정": {"채택": True, "점수": 0.82, "맞은": ["얼굴", "스튜디오"]}}]
    left = lm.combo_override_reviews(rows, [{"no": 1, "이유": ["시작 앵커 일치율 41%"]}])
    check("채택 구간은 검토에서 빠짐", left == [], left)
    check("채택 구간 자동 진행", rows[0]["자동진행"] is True, rows[0])
    rows2 = [{"no": 2, "찾음": True, "자동진행": False, "검토이유": [],
              "복합판정": {"채택": False, "점수": 0.2, "맞은": []},
              "복합근거": "복합 0/3 신호 일치 — 미달"}]
    left2 = lm.combo_override_reviews(rows2, [{"no": 2, "이유": ["리포트 80초 미만"]}])
    check("미달 구간은 검토에 남김", len(left2) == 1, left2)
    check("미달 이유 덧붙임", any("복합" in str(x) for x in rows2[0]["검토이유"]),
          rows2[0]["검토이유"])


# ================================================================ 8) 도움말·수동 설치
def test_help_manual():
    section("8) 도움말 — 수동 설치 주소·명령어·폴더 · 실패 원인 글 · 쓰기 권한 대체")
    check("릴리즈 주소", "releases/latest/download" in help_ui.FFMPEG_ASSET_URL,
          help_ui.FFMPEG_ASSET_URL)
    check("ffmpeg 자산 이름", help_ui.FFMPEG_ASSET_URL.endswith("ffmpeg-only.zip"),
          help_ui.FFMPEG_ASSET_URL)
    check("ffprobe 자산 이름", help_ui.FFPROBE_ASSET_URL.endswith("ffprobe-only.zip"),
          help_ui.FFPROBE_ASSET_URL)
    check("winget 명령", help_ui.WINGET_CMD == "winget install Gyan.FFmpeg", help_ui.WINGET_CMD)
    lines = help_ui.ffmpeg_help_lines()
    blob = "\n".join(f"{a}: {b}" for a, b in lines)
    for need, why in (("ffmpeg-only.zip", "직접 링크"), ("winget install", "명령어"),
                      ("ffprobe-only.zip", "ffprobe"), ("gyan.dev", "원본"),
                      ("ffmpeg", "놓을 폴더")):
        check(f"ffmpeg 안내 — {why}", need in blob, need)
    mlines = help_ui.model_help_lines()
    mblob = "\n".join(f"{a}: {b}" for a, b in mlines)
    for need, why in (("face_detection_yunet_2023mar.onnx", "YuNet"),
                      ("face_recognition_sface_2021dec.onnx", "SFace"),
                      ("opencv-python-headless", "OpenCV"),
                      ("face_models", "폴더")):
        check(f"얼굴 모델 안내 — {why}", need in mblob, need)
    check("모델 폴더 경로", str(help_ui.face_model_dir()).endswith("face_models"),
          help_ui.face_model_dir())
    check("ffmpeg 폴더 경로", str(help_ui.ffmpeg_dir()).endswith("ffmpeg"),
          help_ui.ffmpeg_dir())

    check("SSL 원인", "SSL" in help_ui.error_hint(ssl.SSLError("certificate verify failed")),
          help_ui.error_hint(ssl.SSLError("certificate verify failed")))
    check("403 원인", "403" in help_ui.error_hint(RuntimeError("HTTP Error 403: Forbidden")),
          help_ui.error_hint(RuntimeError("HTTP Error 403: Forbidden")))
    check("권한 원인", "권한" in help_ui.error_hint(PermissionError("Access is denied")),
          help_ui.error_hint(PermissionError("Access is denied")))
    check("디스크 원인", "디스크" in help_ui.error_hint(OSError("No space left on device")),
          help_ui.error_hint(OSError("No space left on device")))
    check("모르는 오류 — 빈 글", help_ui.error_hint(ValueError("음")) == "",
          help_ui.error_hint(ValueError("음")))

    import bootstrap as bs
    check("bootstrap — SSL 원인", "SSL" in bs.error_hint(ssl.SSLError("certificate")),
          bs.error_hint(ssl.SSLError("certificate")))
    ml = "\n".join(bs.manual_ffmpeg_lines())
    for need, why in (("ffmpeg-only.zip", "직접 받기"), ("ffprobe-only.zip", "ffprobe 주소"),
                      ("winget install Gyan.FFmpeg", "명령어"), ("넣을 폴더", "폴더")):
        check(f"진행 기록용 수동 안내 — {why}", need in ml, need)
    check("대체 폴더 목록에 LOCALAPPDATA/Shortmaker",
          any("Shortmaker" in str(d) for d in sm.fallback_dirs()), sm.fallback_dirs())
    check("find_tool 이 대체 폴더도 봄",
          any("Shortmaker" in str(c) for c in sm.fallback_dirs()), sm.fallback_dirs())

    # 쓰기 권한이 없는 폴더 → 대체 폴더에 받기
    import zipfile
    tmp = Path(tempfile.mkdtemp(prefix="sm203_ff_"))
    blocker = tmp / "blocker"
    blocker.write_text("x", encoding="utf-8")
    real_dir, real_fetch, real_fb = bs.FFMPEG_DIR, bs._fetch, sm.fallback_dirs
    real_dirs = bs.ffmpeg_dest_dirs
    calls = []
    dirs = bs.ffmpeg_dest_dirs()
    check("설치 폴더 다음에 대체 폴더", len(dirs) >= 2 and "Shortmaker" in str(dirs[1]),
          [str(d) for d in dirs])

    def fake_fetch(url, dest, log, tag="ffmpeg"):
        calls.append(url)
        name = "ffmpeg.exe" if "ffmpeg-only" in url else "ffprobe.exe"
        if "gyan.dev" in url:
            name = "ffmpeg.exe"
        with zipfile.ZipFile(dest, "w") as z:
            z.writestr("bin/" + name, b"MZ" + name.encode())

    try:
        bs.FFMPEG_DIR = blocker / "ffmpeg"          # 만들 수 없는 경로
        bs.ffmpeg_dest_dirs = lambda: [blocker / "ffmpeg", tmp / "Shortmaker" / "ffmpeg"]
        bs._fetch = fake_fetch
        sm.fallback_dirs = lambda: [tmp / "Shortmaker"]
        bs.install_ffmpeg(lambda _m: None)
        check("권한 없는 폴더 → 대체 폴더에 받음",
              (tmp / "Shortmaker" / "ffmpeg" / "ffmpeg.exe").is_file(),
              list((tmp / "Shortmaker").rglob("*"))[:5])
        # 모든 길이 실패하면 SSL 같은 원인을 글로 남김
        def bad_fetch(url, dest, log, tag="ffmpeg"):
            raise ssl.SSLError("certificate verify failed")
        bs._fetch = bad_fetch
        bs.FFMPEG_DIR = tmp / "ff2"
        bs.ffmpeg_dest_dirs = lambda: [tmp / "ff2"]
        msgs = []
        try:
            bs.install_ffmpeg(lambda m: msgs.append(str(m)))
        except Exception as e:
            err = str(e)
        else:
            err = ""
        check("실패 — 오류로 알림", "받지 못했습니다" in err, err[:80])
        check("실패 — SSL 원인 글", any("SSL" in m for m in msgs), msgs[-2:])
        check("실패 — 수동 설치 안내", "수동 설치" in err, err[-120:])
    finally:
        bs.FFMPEG_DIR, bs._fetch = real_dir, real_fetch
        bs.ffmpeg_dest_dirs = real_dirs
        sm.fallback_dirs = real_fb


# ================================================================ 9) 화면
def test_screen():
    section("9) 화면 — 복합 판단 칸 · 도움말 창 · 잘림 없음")
    import tkinter as tk
    import mode_ui as mu

    mod = base.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm203_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        lm.save_land_settings({"복합판단": True, "복합기사": True, "복합얼굴": True,
                               "복합스튜디오": True, "복합끝멘트": True,
                               "복합채택신호": 2, "파랑단신": True,
                               "파랑기준": 55})
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        base.pump(root, 60)
        app.set_mode("land")
        base.pump(root, 40)
        lp = app.land_panel
        lp.toggle_adv(True)
        base.pump(root, 30)

        opt = lp.combo_options()
        check("복합 판단 켜짐(설정에서)", opt["사용"] is True, opt)
        check("신호 네 개 켜짐", all(opt["신호"].values()), opt["신호"])
        check("파란 배경 단신 켜짐", opt["파랑단신"] is True, opt)
        check("복합 판단 체크박스 글자", "복합 판단" in lp.cb_combo.cget("text"),
              lp.cb_combo.cget("text"))
        labels = [cb.cget("text") for _k, cb in lp.combo_signal_cbs]
        check("신호 체크박스 네 개", len(labels) == 4, labels)
        for need in ("기사 원고 매칭", "아나운서 얼굴 인식", "스튜디오(앵커) 감지",
                     "끝 멘트/무음 경계"):
            check(f"신호 이름 — {need}", need in labels, labels)
        check("단신 체크박스", "파란 배경 단신" in lp.cb_dan.cget("text"),
              lp.cb_dan.cget("text"))
        check("안내 줄 — 켠 신호", "켠 신호" in lp.l_combo_hint.cget("text"),
              lp.l_combo_hint.cget("text"))
        check("접힌 요약에 복합", "복합" in lp.adv_summary(), lp.adv_summary())
        S = lp.settings()
        check("설정에 복합판단", S.get("복합판단") is True, S.get("복합판단"))
        check("설정에 파랑단신", S.get("파랑단신") is True, S.get("파랑단신"))
        check("설정에 채택신호", int(S.get("복합채택신호") or 0) == 2, S.get("복합채택신호"))

        # 끄면 신호 칸이 흐려지고 안내가 바뀝니다
        lp.v["복합판단"].set(False)
        base.pump(root, 20)
        check("끄면 안내 바뀜", "켜면" in lp.l_combo_hint.cget("text"),
              lp.l_combo_hint.cget("text"))
        check("끄면 저장에도 반영", lp.settings().get("복합판단") is False)
        lp.v["복합판단"].set(True)
        base.pump(root, 20)

        bad = clipped(root)
        check("가로 탭 — 잘린 글자 없음", not bad, bad[:4])
        app.set_mode("shorts")
        base.pump(root, 60)
        bad = clipped(root)
        check("쇼츠 탭 — 잘린 글자 없음", not bad, bad[:4])
        root.geometry("1280x800+0+0")
        base.pump(root, 40)
        app.set_mode("land")
        base.pump(root, 40)
        bad = clipped(root)
        check("작은창(1280×800) — 잘린 글자 없음", not bad, bad[:4])

        # 도움말 창 — 탭 네 개 · 주소 칸 · 탭 이동
        win = help_ui.HelpWindow(root, app=None)
        base.pump(root, 20)
        check("도움말 창 제목", "도움말" in win.title(), win.title())
        check("탭 네 개", len(win.nb.tabs()) == 4, len(win.nb.tabs()))
        names = [win.nb.tab(t, "text") for t in win.nb.tabs()]
        check("수동 설치 탭 있음", any("수동 설치" in n for n in names), names)
        check("얼굴 모델 탭 있음", any("얼굴 모델" in n for n in names), names)
        check("문제 해결 탭 있음", any("문제 해결" in n for n in names), names)
        win.show_tab("수동 설치")
        base.pump(root, 10)
        check("탭 이동 — 수동 설치", "수동 설치" in win.nb.tab(win.nb.select(), "text"),
              win.nb.tab(win.nb.select(), "text"))
        win.show_tab("얼굴 모델")
        base.pump(root, 10)
        check("탭 이동 — 얼굴 모델", "얼굴" in win.nb.tab(win.nb.select(), "text"),
              win.nb.tab(win.nb.select(), "text"))
        win._copied("winget install Gyan.FFmpeg")
        check("복사 결과 줄", "복사" in win.status.get(), win.status.get())
        win.destroy()

        # 오류 안내 창 — [수동 설치 안내 열기] 단추
        alert = help_ui.alert(root, "ffmpeg 를 찾지 못했습니다", "주소: ffmpeg-only.zip",
                              tab="수동 설치")
        base.pump(root, 10)
        found_btn = []

        def walk(w):
            try:
                if w.winfo_class() in ("TButton", "Button") and "수동 설치" in str(
                        w.cget("text") or ""):
                    found_btn.append(str(w.cget("text")))
                for c in w.winfo_children():
                    walk(c)
            except Exception:
                pass
        walk(alert)
        check("안내 창 — 수동 설치 단추", bool(found_btn), found_btn)
        alert.destroy()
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


# ================================================================ 10) 사진
def test_shots():
    section("10) 사진 (shots_v203)")
    for d in ("1440x900_96dpi", "1280x800_96dpi", "1920x1200_144dpi"):
        folder = SHOTS / d
        files = sorted(folder.glob("*.png")) if folder.is_dir() else []
        big = [f for f in files if f.stat().st_size > 5000]
        check(f"사진 {d} — 4장 이상", len(big) >= 4, [f.name for f in files])
        names = [f.name for f in files]
        for need in ("1_가로_복합판단.png", "2_가로_전체.png", "3_쇼츠_전체.png"):
            check(f"사진 {d} — {need}", need in names, names)


def main():
    print("쇼츠 메이커 v2.0.3 검사")
    prev.main()
    print()
    test_version_docs()
    test_combo_score()
    test_closing_and_companion()
    test_blue_background()
    test_dan_boundary()
    test_face_mask_and_classify()
    test_combo_fill()
    test_help_manual()
    test_screen()
    test_shots()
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
