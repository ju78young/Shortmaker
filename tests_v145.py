# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.5 검사 — 자막 패턴 자동 구간 · 말자막 OFF 독립 인식 · 16:9 3단

  쓰는 법:  python3 tests_v145.py          (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.4.5 · 문서 · 설치 목록 · 회사명 하드코딩 없음
    2) 키워드 나누기 · 패턴 정규식 · 시작/끝 문구 찾기
    3) 구간 짝짓기 (최대 5개 · 순서 · 너무 짧은 끝 문구 건너뛰기)
    4) 장면전환/무음 경계 스냅 (시작은 앞쪽, 끝은 뒤쪽, 화면전환 우선)
    5) 분석 캐시 재사용 — 두 번째는 받아쓰기 0회
    6) 말자막 OFF — 구간은 찾고, 영상엔 자막을 넣지 않음 (실제 ffmpeg)
    7) 설정.ini 에 키워드 저장·복원 (실제 Tk 화면에서 저장)
    8) 16:9 3단 — 1단 설정 / 2단 구간+기록 / 3단 큰 미리보기, 2단 보기 그대로
"""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v144 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import pattern_segments as ps      # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def words_of(*pairs):
    """(시작, 끝, '말 말 말') → 단어 목록 (글자마다 시각을 나눠 붙임)"""
    out = []
    for a, b, text in pairs:
        toks = text.split()
        if not toks:
            continue
        step = (b - a) / len(toks)
        for k, t in enumerate(toks):
            out.append((round(a + k * step, 3), round(a + (k + 1) * step, 3), t))
    return out


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.4.5 · 문서 · 설치 목록 · 회사명 없음")
    # v1.4.6 에서는 앱·빌드 버전이 1.4.6 입니다 (이 검사는 계속 현재 판을 봅니다)
    check("APP_VERSION = 현재 판", sm.APP_VERSION in ("1.4.5", "1.4.6", "1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                                     "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 = 현재 판", bi.VERSION in ("1.4.5", "1.4.6", "1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                                     "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("README 에 v1.4.5", "v1.4.5" in text_of("README.md"))
    check("사용법에 v1.4.5", "v1.4.5" in text_of("사용법.txt"))
    check("맥_사용법에 v1.4.5", "v1.4.5" in text_of("맥_사용법.txt"))
    check("버전 이력에 v1.4.5", "v1.4.5" in text_of("docs/version-history.md"))
    check("버전 이력 표에 v1.4.5 행", "| v1.4.5 |" in text_of("docs/version-history.md"))
    check("설치 목록에 pattern_segments.py", "pattern_segments.py" in bi.APP_FILES)
    check("pattern_segments.py 파일이 있음", (HERE / "pattern_segments.py").is_file())

    # 공개 저장소 — 특정 회사명을 코드 기본값에 넣지 않는다
    for name in ("pattern_segments.py", "landscape_maker.py", "mode_ui.py",
                 "ShortsMaker.pyw", "설정.ini", "사용법.txt", "README.md"):
        body = text_of(name).lower()
        for bad in ("ubc", "유비씨", "울산방송"):
            check(f"{name} 에 '{bad}' 없음", bad not in body, name)


# ================================================================ 2) 패턴 찾기
def test_keywords():
    section("2) 키워드 나누기 · 패턴 정규식 · 문구 찾기")
    check("쉼표로 나눔", ps.split_keywords("a, b, c") == ["a", "b", "c"])
    check("줄바꿈도 나눔", ps.split_keywords("a\nb") == ["a", "b"])
    check("빈 항목은 뺌", ps.split_keywords("a,,b, ,c") == ["a", "b", "c"])
    check("같은 말은 한 번", ps.split_keywords("뉴스, 뉴스") == ["뉴스"])
    check("빈 값이면 기본값", ps.split_keywords("", "x, y") == ["x", "y"])
    check("기본 시작 문구에 '안녕하십니까'",
          any("안녕하십니까" in k for k in ps.start_keywords({})), ps.start_keywords({}))
    check("기본 끝 문구에 '입니다'",
          any("입니다" in k for k in ps.end_keywords({})), ps.end_keywords({}))
    check("사용자 키워드가 기본값을 이김",
          ps.start_keywords({"시작키워드": "오늘의 뉴스"}) == ["오늘의 뉴스"])
    check("끝 키워드도 따로", ps.end_keywords({"끝키워드": "마칩니다"}) == ["마칩니다"])

    rx = ps.keyword_regex("뉴스 ○○○입니다")
    check("○ 자리에 이름", bool(rx and rx.search("뉴스김민수입니다")), rx)
    check("○ 없이 붙은 말은 안 맞음", bool(rx and not rx.search("뉴스입니다")), rx)
    check("공백·문장부호는 무시", bool(ps.keyword_regex("여러분, 안녕하십니까?").search(
        "여러분안녕하십니까")), "정규화 실패")
    check("○ 하나뿐이면 버림", ps.keyword_regex("○○○") is None)
    check("* 도 아무 글자", bool(ps.keyword_regex("리포트 *입니다").search("리포트박지영입니다")))

    words = words_of((0, 1.2, "여러분 안녕하십니까"), (5, 8, "오늘은 부산 소식입니다"),
                     (100, 103, "김민수 기자입니다"), (110, 111.2, "시청자 여러분"),
                     (115, 118, "두번째 소식"), (200, 203, "리포트 박지영 입니다"))
    starts = ps.find_matches(words, ps.start_keywords({}))
    ends = ps.find_matches(words, ps.end_keywords({}))
    check("시작 문구 2곳", len(starts) == 2, [(s["t0"], s["keyword"]) for s in starts])
    check("첫 시작은 0초 근처", starts and abs(starts[0]["t0"]) < 0.2, starts[:1])
    check("'여러분 안녕하십니까'로 잡음",
          starts and starts[0]["keyword"] == "여러분 안녕하십니까", starts[:1])
    check("'안녕하십니까'가 겹쳐도 한 번만",
          len([s for s in starts if s["t0"] < 1]) == 1, starts)
    check("끝 문구 2곳", len(ends) == 2, [(e["t1"], e["keyword"]) for e in ends])
    check("'기자입니다'를 끝으로", any(e["keyword"] == "기자입니다" for e in ends), ends)
    check("'리포트 ○○○입니다'도 끝으로",
          any("리포트" in e["keyword"] for e in ends), ends)


# ================================================================ 3) 짝짓기
def test_pairing():
    section("3) 구간 짝짓기 — 순서 · 최대 개수 · 너무 짧은 끝 문구")
    starts = [{"t0": 0.0, "t1": 1.0, "keyword": "여러분 안녕하십니까"},
              {"t0": 120.0, "t1": 121.0, "keyword": "시청자 여러분"},
              {"t0": 240.0, "t1": 241.0, "keyword": "시청자 여러분"}]        # 끝 문구 없음
    ends = [{"t0": 60.0, "t1": 61.0, "keyword": "기자입니다"},
            {"t0": 180.0, "t1": 181.0, "keyword": "기자입니다"}]
    segs = ps.pair_segments(starts, ends, total=600)
    check("끝 문구가 있는 2개만", len(segs) == 2, segs)
    check("첫 구간 0~61초 근처", segs and abs(segs[0]["start"]) < 1 and 60 < segs[0]["end"] < 63,
          segs[:1])
    check("둘째 구간은 120초 뒤", len(segs) > 1 and 118 < segs[1]["start"] < 121, segs[1:2])
    check("번호가 1부터", [s["no"] for s in segs] == [1, 2], segs)
    check("찾음 표시", all(s.get("찾음") for s in segs))

    only = ps.pair_segments(starts, [], total=600)
    check("끝 문구가 없으면 구간 없음", only == [], only)

    tight = ps.pair_segments([{"t0": 0.0, "t1": 1.0, "keyword": "a"}],
                             [{"t0": 2.0, "t1": 3.0, "keyword": "짧은끝"},
                              {"t0": 90.0, "t1": 91.0, "keyword": "진짜끝"}], min_len=12)
    check("너무 가까운 끝 문구는 건너뜀", tight and tight[0]["end"] > 88, tight)

    many = ps.pair_segments([{"t0": i * 60.0, "t1": i * 60.0 + 1, "keyword": "시작"}
                             for i in range(8)],
                            [{"t0": i * 60.0 + 40, "t1": i * 60.0 + 41, "keyword": "끝"}
                             for i in range(8)], limit=5)
    check("최대 5개까지만", len(many) == 5, len(many))

    capped = ps.pair_segments([{"t0": 0.0, "t1": 1, "keyword": "시작"}],
                              [{"t0": 900.0, "t1": 901, "keyword": "끝"}], max_len=300)
    check("너무 긴 구간은 자름", capped and capped[0]["end"] - capped[0]["start"] <= 300.5,
          capped)


# ================================================================ 4) 경계 스냅
def test_snap():
    section("4) 장면전환 · 무음 경계 스냅")
    ns, ne, moved = ps.snap_segment(10.0, 60.0, cuts=[8.0, 62.0], silences=[], tol=4.0)
    check("시작은 앞쪽 화면전환으로", ns == 8.0, ns)
    check("끝은 뒤쪽 화면전환으로", ne == 62.0, ne)
    check("두 곳이 바뀜", moved == 2, moved)

    ns, ne, moved = ps.snap_segment(10.0, 60.0, cuts=[], silences=[9.5, 60.5], tol=4.0)
    check("무음 경계도 씀", (ns, ne) == (9.5, 60.5), (ns, ne))

    ns, ne, _ = ps.snap_segment(10.0, 60.0, cuts=[12.0], silences=[10.5], tol=4.0)
    check("시작 문구를 자르는 경계는 안 씀", ns == 10.0, ns)
    ns, ne, _ = ps.snap_segment(10.0, 60.0, cuts=[9.8], silences=[10.5], tol=4.0)
    check("더 가까운 앞쪽 경계", ns == 9.8, ns)
    ns, ne, _ = ps.snap_segment(10.0, 60.0, cuts=[], silences=[8.0], tol=4.0)
    check("무음이 더 앞이면 그쪽", ns == 8.0, ns)

    ns, ne, moved = ps.snap_segment(10.0, 60.0, cuts=[20.0], silences=[], tol=4.0)
    check("4초 밖이면 그대로", (ns, ne, moved) == (10.0, 60.0, 0), (ns, ne, moved))
    ns, ne, moved = ps.snap_segment(10.0, 14.0, cuts=[9.9, 14.1], silences=[], tol=4.0,
                                    min_len=8.0)
    check("너무 짧아지면 되돌림", (ns, ne) == (10.0, 14.0), (ns, ne))


# ================================================================ 5) 캐시 · 속도
def test_engine_cache():
    section("5) find_by_patterns — 분석 캐시 재사용 · 대조 속도")
    tmp = Path(tempfile.mkdtemp(prefix="sm145_cache_"))
    video = tmp / "news.mp4"
    video.write_bytes(b"x" * 1024)
    real = (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
            sm.whisper_available, sm.whisper_engine, lm.detect_boundaries, sm.자막기록)
    calls = {"n": 0}
    words = words_of((0, 1.5, "여러분 안녕하십니까"),
                     (4, 40, "오늘 부산에서는 큰 행사가 열렸습니다"),
                     (41, 43, "김민수 기자입니다"),
                     (50, 51.5, "시청자 여러분"),
                     (54, 90, "다음 소식입니다 두 번째 이야기"),
                     (91, 93, "박지영 기자입니다"))
    try:
        sm.자막기록 = tmp / "자막기록"
        lm._video_seconds = lambda *a: 120.0
        sm.extract_audio = lambda *a, **k: True
        sm.whisper_available = lambda: True
        sm.whisper_engine = lambda S=None: {"engine": "cpu", "label": "CPU",
                                            "model": "large-v3-turbo", "beam": 2,
                                            "beam_text": "beam 2", "reason": ""}
        lm.detect_boundaries = lambda *a, **k: ([], [])

        def fake_transcribe(*a, **k):
            calls["n"] += 1
            return words
        sm.transcribe = fake_transcribe

        msgs = []
        segs = lm.find_by_patterns("ffmpeg", video, {"모델": "자동", "자막사용": False},
                                   progress=msgs.append)
        check("구간을 찾음", len(segs) == 2, segs)
        check("첫 구간 0초~43초 근처", segs and segs[0]["start"] < 1 and 40 < segs[0]["end"] < 46,
              segs[:1])
        check("말자막 OFF 여도 음성을 읽음", calls["n"] >= 1, calls)
        check("'자막 패턴' 진행 안내", any("자막 패턴" in m for m in msgs), msgs[:3])
        check("찾은 구간을 알림", any("찾았습니다" in m for m in msgs), msgs[-3:])

        calls["n"] = 0
        segs2 = lm.find_by_patterns("ffmpeg", video, {"모델": "자동", "자막사용": False})
        check("두 번째는 받아쓰기 0회(캐시)", calls["n"] == 0, calls)
        check("캐시 결과도 같은 구간",
              [(s["start"], s["end"]) for s in segs2] == [(s["start"], s["end"]) for s in segs],
              (segs2, segs))

        # 패턴 대조 자체는 0.1초 안
        big = words_of(*[(i * 3.0, i * 3.0 + 2.6,
                          ("여러분 안녕하십니까" if i % 40 == 0 else
                           "김민수 기자입니다" if i % 40 == 20 else "보통 문장이 이어집니다"))
                         for i in range(600)])
        t0 = time.time()
        for _ in range(20):
            ps.find_segments(big, limit=5)
        took = (time.time() - t0) / 20
        check("패턴 대조 1회 0.1초 미만", took < 0.1, f"{took * 1000:.1f}ms · 낱말 {len(big)}개")
    finally:
        (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
         sm.whisper_available, sm.whisper_engine, lm.detect_boundaries, _x) = real


# ================================================================ 6) 말자막 OFF
def test_subtitle_off_real():
    section("6) 말자막 OFF — 구간은 찾고, 영상엔 자막 없이 (실제 ffmpeg)")
    ff = sm.find_tool("ffmpeg")
    fp = sm.find_tool("ffprobe")
    if not ff:
        print("  (ffmpeg 가 없어 건너뜀)")
        return
    check("make_landscape 가 말자막 사용일 때만 인식",
          'if S.get("자막사용"):' in text_of("landscape_maker.py"))
    with tempfile.TemporaryDirectory(prefix="sm145_e2e_") as td:
        td = Path(td)
        video = td / "clip.mp4"
        r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error",
                            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=4",
                            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-shortest", str(video)], capture_output=True)
        if r.returncode != 0 or not video.is_file():
            print("  (검사용 영상을 만들지 못해 건너뜀)")
            return
        real = (sm.transcribe, lm.write_ass)
        seen = {"sub": 0, "ass": 0}
        try:
            def no_sub(*a, **k):
                seen["sub"] += 1
                raise AssertionError("말자막 OFF 인데 음성 인식을 했습니다")
            sm.transcribe = no_sub

            def no_ass(*a, **k):
                seen["ass"] += 1
            lm.write_ass = no_ass
            S = {"자막사용": False, "모델": "자동", "출력크기": "1280x720", "출력검증": False,
                 "음량정규화": False, "자막스타일": "박스", "글자크기": 60, "글자색": "000000",
                 "박스색": "FFFFFF", "강조색": "FFE400", "테두리두께": 10, "자막여백": 40,
                 "반응형": False, "최대글자": 20}
            out = td / "out.mp4"
            res = lm.make_landscape(ff, fp, video, out, S, (None, None), 0.0, 3.0)
            check("영상을 만듦", res is not None and Path(res).is_file(), res)
            check("자막 인식 0회", seen["sub"] == 0, seen)
            check("자막 합성(ASS) 0회", seen["ass"] == 0, seen)
        finally:
            sm.transcribe, lm.write_ass = real


# ================================================================ 7) 설정.ini
def test_settings_ini():
    section("7) 설정.ini 에 시작·끝 키워드 저장·복원")
    tmp = Path(tempfile.mkdtemp(prefix="sm145_ini_"))
    ini = tmp / "설정.ini"
    ini.write_text(text_of("설정.ini"), encoding="utf-8")
    real = sm.설정파일
    try:
        sm.설정파일 = ini
        lm._LAND_CACHE.clear()
        S = lm.load_land_settings()
        check("처음엔 빈 값(기본값 사용)", S.get("시작키워드") == "", S.get("시작키워드"))
        S["시작키워드"] = "여러분 안녕하십니까, 오늘의 뉴스"
        S["끝키워드"] = "뉴스 ○○○입니다, 마칩니다"
        lm.save_land_settings(S)
        body = ini.read_text(encoding="utf-8")
        check("설정.ini 에 기록", "시작키워드" in body and "끝키워드" in body, body[-300:])
        lm._LAND_CACHE.clear()
        S2 = lm.load_land_settings()
        check("시작 키워드 복원", S2.get("시작키워드") == "여러분 안녕하십니까, 오늘의 뉴스",
              S2.get("시작키워드"))
        check("끝 키워드 복원", S2.get("끝키워드") == "뉴스 ○○○입니다, 마칩니다",
              S2.get("끝키워드"))
        check("복원한 값이 패턴 목록으로", ps.split_keywords(S2["시작키워드"])[1] == "오늘의 뉴스",
              ps.split_keywords(S2["시작키워드"]))
        check("다른 절(자막)은 그대로", "[자막]" in body and "[가로영상]" in body)
        check("기사 원고는 설정.ini 에 안 씀", "기사1" not in body)
    finally:
        sm.설정파일 = real
        lm._LAND_CACHE.clear()


# ================================================================ 8) 화면 (Tk)
def test_ui_source():
    section("8) 화면 — 키워드 칸 · 패턴 찾기 단추 · 말자막 안내 · 3단 배치")
    mui = text_of("mode_ui.py")
    app = text_of("ShortsMaker.pyw")
    # v1.4.9 — 화면의 '패턴으로 찾기'(칸·단추)는 사용자 요청으로 없앴습니다.
    #   엔진(pattern_segments)은 옛 검사·호환을 위해 그대로 둡니다.
    for gone, why in (('self.v["pat_start"]', "시작 키워드 칸"),
                      ('self.v["pat_end"]', "끝 키워드 칸"),
                      ("🔎 패턴으로 찾기", "패턴 찾기 단추"),
                      ("def save_pattern_keywords", "키워드 저장 함수"),
                      ("_build_pattern_row", "패턴 입력 줄")):
        check(f"화면에서 {why} 사라짐", gone not in mui, why)
    check("말자막 OFF 인식 안내는 그대로", "구간 찾기용 인식은 그대로" in mui)
    check("말자막 끄면 영상엔 자막 없이", "끄면 영상엔 자막 없이" in mui
          or "끄면 자막 없이" in mui)
    check("3단 가로 2단 칸", "_build_land_mid_pane" in app)
    check("가로 3단 경계 비율 따로 저장", "split3_land" in app)
    check("3단 판정에 land 포함", 'self.mode in ("shorts", "land")' in app)
    check("3단 카드는 mid_host 로", "mid_host" in mui)
    check("2단 보기는 예전 구조", "_split_right" in app)
    check("카드 콤팩트 여백", "compact=False, toggle=None" in mui)
    check("로고 세부 접기", "def _toggle_logo_detail" in mui)
    check("자막 모양 접기", "def _toggle_style_box" in mui)
    check("상태 줄 잘림 방지", "def _on_gpu_note_configure" in app)


def test_ui_runtime():
    section("8-2) 실제 Tk 화면 — 16:9 3단 1·2·3단 · 키워드 저장")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — xrun.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    from importlib.machinery import SourceFileLoader
    import importlib.util
    state = Path(tempfile.mkdtemp(prefix="sm145_st_")) / "state.json"
    state.write_text('{"tab": "land", "layout": "3", "split3_land": [0.225, 0.60],'
                     ' "mid_ratio": 0.70}', encoding="utf-8")
    old = os.environ.get("SHORTMAKER_NO_AUTOMODEL")
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    root = None
    try:
        loader = SourceFileLoader("sm145_app", str(HERE / "ShortsMaker.pyw"))
        spec = importlib.util.spec_from_loader("sm145_app", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        for n in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, n, lambda *a, **k: False)
        mod.STATE_FILE = state
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        for _ in range(60):
            root.update()
            time.sleep(0.03)
        lp = app.land_panel
        check("가로 탭 · 3단으로 뜸", app.layout == "3" and lp is not None,
              f"{app.layout}/{lp}")
        check("2단 칸(mid_host)이 있음", lp is not None and lp.mid_host is not None)
        check("3단은 미리보기만 있는 오른쪽 칸", app.rp is None and app.pv_pane is not None,
              f"{app.rp}/{app.pv_pane}")
        check("진행 기록은 2단 아래", app.log_pane is not None and app.mp is not None,
              f"{app.log_pane}/{app.mp}")
        # 1단 = 설정 카드, 2단 = 구간 카드
        left_titles, mid_titles = [], []
        for host, out in ((lp, left_titles), (lp.mid_host, mid_titles)):
            for ch in host.winfo_children():
                try:
                    out.append(ch.winfo_children()[0].winfo_children()[0].cget("text"))
                except Exception:
                    pass
        check("1단에 말자막 카드", any("말자막" in t for t in left_titles), left_titles)
        check("1단에 로고 카드", any("로고" in t for t in left_titles), left_titles)
        check("2단에 구간 카드", any("구간 자르기" in t for t in mid_titles), mid_titles)
        check("2단에 구간별 제목·썸네일", any("구간별" in t for t in mid_titles), mid_titles)
        # v1.4.9 — '패턴으로 찾기' 화면은 없앴습니다(사용자 요청). 칸·단추·저장 함수 모두 없음.
        check("패턴 칸이 없음", not hasattr(lp, "e_pat_start") and not hasattr(lp, "e_pat_end"))
        check("패턴 찾기 단추가 없음", not hasattr(lp, "b_find_pattern"))
        check("키워드 저장 함수도 없음", not hasattr(lp, "save_pattern_keywords"))
        # 토글 — 로고 세부 / 자막 모양
        lp._toggle_logo_detail(1)
        root.update()
        check("로고 세부가 펼쳐짐", bool(lp._logo_detail[1].winfo_ismapped()))
        lp._toggle_logo_detail(1)
        root.update()
        check("로고 세부가 접힘", not lp._logo_detail[1].winfo_ismapped())
        lp._toggle_style_box()
        root.update()
        check("자막 모양이 펼쳐짐", bool(lp._style_box.winfo_ismapped()))
        # 2단 보기로 — 예전 구조(미리보기 ↕ 진행 기록)
        app.set_layout("2")
        for _ in range(50):
            root.update()
            time.sleep(0.03)
        app.set_mode("land")
        for _ in range(50):
            root.update()
            time.sleep(0.03)
        lp2 = app.land_panel
        check("2단은 오른쪽이 미리보기↕기록", app.rp is not None and lp2.mid_host is None,
              f"{app.rp}/{lp2.mid_host}")
        check("2단은 한 칸에 모든 카드", len(lp2.winfo_children()) >= 6,
              len(lp2.winfo_children()))
    except Exception as e:
        import traceback
        check("화면 검사", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        if old is None:
            os.environ.pop("SHORTMAKER_NO_AUTOMODEL", None)
        else:
            os.environ["SHORTMAKER_NO_AUTOMODEL"] = old


# ================================================================ 실행
def main():
    print("쇼츠 메이커 v1.4.5 검사")
    prev.main()
    print()
    test_version_docs()
    test_keywords()
    test_pairing()
    test_snap()
    test_engine_cache()
    test_subtitle_off_real()
    test_settings_ini()
    test_ui_source()
    test_ui_runtime()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
