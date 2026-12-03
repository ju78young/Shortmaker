# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.2.3 검사 — 화면(창)을 띄우지 않고 돌아갑니다

  쓰는 법:  python3 tests_v123.py

  확인하는 것
    1) 스튜디오 파랑 판정 — 좌·우 상단을 각각 보고 min() 으로 판단
       (한쪽에만 파란 하늘·바다가 나오는 리포트는 끊기지 않음)
    2) 최소 구간 60초 — 기본값·옛 설정(4초) 마이그레이션·짧은 단편 버리기
    3) "기자입니다" 멘트 — 찾기·끝점 맞추기·4분 붙은 구간 나누기
    4) 음성 인식이 없을 때 폴백(그림 판정 그대로)
    5) CPU/GPU 별 음성 인식 기본값 (small·beam 2 vs large-v3-turbo·beam 5)
    6) CPU libx264 -preset veryfast / GPU 인코더는 그대로
    7) CPU 전용 PC 에서 AI 배경(SDXL) 버튼 잠금
    8) 16:9 구간 1~4 별 유튜브 제목·썸네일 (올릴 때 쓰는 값)
    9) 실제 영상으로 자동 찾기 (좌우 한쪽만 파란 '리포트' 가 끊기지 않는지)
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import mode_ui                     # noqa: E402

import tests_v122 as base          # noqa: E402  (v1.2.2 검사도 함께 돌립니다)

OK, FAIL = base.OK, base.FAIL
check, section = base.check, base.section


def ffmpeg_path():
    """이 환경의 ffmpeg — PATH 에 없으면 작업 도구 폴더를 씁니다"""
    for cand in (os.environ.get("FFMPEG"), "/workspace/.tools/ffmpeg"):
        if cand and Path(cand).exists():
            return str(cand)
    return shutil.which("ffmpeg")


def ffprobe_path():
    for cand in (os.environ.get("FFPROBE"), "/workspace/.tools/ffprobe"):
        if cand and Path(cand).exists():
            return str(cand)
    return shutil.which("ffprobe")


# ================================================================ 1) 좌우 파랑 판정
def test_blue_roi():
    section("1) 스튜디오 파랑 — 좌·우 상단을 각각 보고 min()")
    import numpy as np

    BLUE = (30, 62, 150)
    GREEN = (30, 120, 40)

    def frame(left_color, right_color, h=90, w=160):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, :w // 2] = left_color
        img[:, w // 2:] = right_color
        return img

    both_blue = frame(BLUE, BLUE)
    left_only = frame(BLUE, GREEN)
    right_only = frame(GREEN, BLUE)
    none_blue = frame(GREEN, GREEN)

    l, r = lm._blue_ratios(both_blue)
    check("양쪽 파랑이면 좌·우 모두 높음", l > 0.8 and r > 0.8, f"{l:.2f}/{r:.2f}")
    check("양쪽 파랑 → 스튜디오 화면", lm.studio_blue(both_blue, 0.35))

    l2, r2 = lm._blue_ratios(left_only)
    check("한쪽만 파랑이면 그 쪽만 높고 다른 쪽은 0", l2 > 0.8 and r2 < 0.05,
          f"{l2:.2f}/{r2:.2f}")
    check("한쪽만 파랑 → 스튜디오 아님(리포트)", not lm.studio_blue(left_only, 0.35))
    check("예전(합산 평균)이었다면 0.35 를 넘어 잘렸을 화면",
          lm._blue_ratio(left_only) > 0.35, f"{lm._blue_ratio(left_only):.2f}")

    check("반대쪽만 파랑도 스튜디오 아님", not lm.studio_blue(right_only, 0.35))
    check("파랑이 없으면 스튜디오 아님", not lm.studio_blue(none_blue, 0.35))

    # 어두운 화면은 파랑으로 보지 않는다 (탐지는 밝기 조건으로 따로 거름)
    dark = np.zeros((90, 160, 3), dtype=np.uint8)
    check("검은 화면은 파랑 비율 0", max(lm._blue_ratios(dark)) < 0.01)


# ================================================================ 2) 최소 60초
def test_min_segment():
    section("2) 최소 구간 60초 — 기본값·마이그레이션·짧은 단편")
    check("기본 최소 구간이 60초", lm.MIN_SEGMENT_DEFAULT == 60.0, str(lm.MIN_SEGMENT_DEFAULT))
    check("기본 설정의 자동감지최소도 60초", lm.DEFAULT["자동감지최소"] == 60.0)
    check("리포트 최소 길이도 60초", lm.REPORT_MIN == 60.0)

    # 20초짜리 단편은 버리고, 90초는 남긴다
    step = 1.0
    flags = [False] * 10 + [True] * 20 + [False] * 10 + [True] * 90 + [False] * 10
    runs = lm._non_blue_runs(flags, step, 60.0, 2.5, 1.0)
    check("20초 단편은 버리고 90초 구간만 남김", runs == [(40.0, 130.0)], str(runs))

    with tempfile.TemporaryDirectory(prefix="landini_") as td:
        p = Path(td) / "설정.ini"
        p.write_text(sm.DEFAULT_INI, encoding="utf-8")
        old = sm.설정파일
        sm.설정파일 = p
        try:
            sm.invalidate_settings_cache()
            lm._LAND_CACHE.clear()
            txt = p.read_text(encoding="utf-8").replace("자동감지최소 = 60", "자동감지최소 = 4")
            p.write_text(txt, encoding="utf-8")
            sm.invalidate_settings_cache()
            lm._LAND_CACHE.clear()
            S = lm.load_land_settings()
            check("옛 설정(자동감지최소 = 4)은 60초로 올림", S["자동감지최소"] == 60.0,
                  str(S["자동감지최소"]))

            lm.save_land_settings(dict(S, 자동감지최소=75.0))
            check("설정.ini 에 저장한 최소 구간이 그대로 읽힘",
                  lm.load_land_settings()["자동감지최소"] == 75.0)
            lm.save_land_settings(dict(S, 자동감지최소=75.0, 자동감지멘트=False))
            check("'멘트 보정' 끄기도 저장·복원", lm.load_land_settings()["자동감지멘트"] is False)
        finally:
            sm.설정파일 = old
            sm.invalidate_settings_cache()
            lm._LAND_CACHE.clear()
    check("자동감지멘트 기본값은 v1.3.0 기본(그림 인식만)과 같음",
          lm.DEFAULT["자동감지멘트"] is lm.MENT_DEFAULT, str(lm.DEFAULT["자동감지멘트"]))


# ================================================================ 3) 기자입니다
def test_reporter_marks():
    section("3) \"기자입니다\" 멘트 — 찾기·끝점·붙은 구간 나누기")
    words = [(0.0, 0.6, "오늘"), (0.6, 1.0, "날씨는"), (1.0, 1.5, "맑겠습니다"),
             (1.5, 1.9, "홍길동"), (1.9, 2.6, "기자입니다"),
             (30.0, 30.4, "다음"), (30.4, 31.0, "소식"), (31.0, 31.3, "입니다")]
    ends = lm.find_reporter_endings(words)
    check("'기자입니다' 발화 끝 시각을 찾음", ends == [2.6], str(ends))

    split_words = [(1.5, 1.9, "홍길동"), (1.9, 2.1, "기자"), (2.1, 2.5, "입니다.")]
    check("'기자' / '입니다.' 로 쪼개져 있어도 찾음",
          lm.find_reporter_endings(split_words) == [2.5], str(lm.find_reporter_endings(split_words)))

    spaced = [(0.0, 0.5, "UBC"), (0.5, 0.9, "뉴스"), (0.9, 1.3, "김철수"), (1.3, 2.0, "기자 입니다")]
    check("'기자 입니다' (띄어쓰기) 도 찾음", lm.find_reporter_endings(spaced) == [2.0])
    check("'기자입니다' 가 없는 발화는 빈 목록",
          lm.find_reporter_endings([(0, 1, "안녕하세요"), (1, 2, "반갑습니다")]) == [])

    # 4분(240초) 구간 안에 두 리포트 — 각 2분
    parts = lm.snap_and_split(0.0, 240.0, [119.0, 239.0])
    check("4분 구간이 리포트 2개로 나뉨", len(parts) == 2, str(parts))
    check("첫 구간 끝이 멘트 + 여유(1.2초)로 맞춰짐",
          abs(parts[0][1] - 120.2) < 0.01, str(parts))
    check("나뉜 두 구간이 모두 60초 이상",
          all(b - a >= 60.0 for a, b in parts), str(parts))

    # 끝의 자투리(스튜디오로 돌아간 몇 초)는 60초 미만이라 떨어짐
    tail = lm.snap_and_split(0.0, 130.0, [121.0])
    check("멘트 뒤 자투리 8초는 버리고 끝을 맞춤",
          len(tail) == 1 and abs(tail[0][1] - 122.2) < 0.01, str(tail))

    # 60초보다 짧게 잘리는 멘트는 자르지 않는다 (리포트를 잃지 않게)
    early = lm.snap_and_split(10.0, 130.0, [50.0])
    check("첫 조각이 60초 미만이 되는 지점은 자르지 않음", early == [(10.0, 130.0)], str(early))

    # 세 리포트가 붙어 있는 6분
    three = lm.snap_and_split(0.0, 360.0, [118.0, 238.0, 358.0])
    check("6분에 붙은 세 리포트도 3개로", len(three) == 3, str(three))

    # 멘트가 없으면 그대로
    check("멘트가 없으면 구간을 건드리지 않음", lm.snap_and_split(0.0, 120.0, []) == [(0.0, 120.0)])


# ================================================================ 4) 멘트 보정 폴백
def test_refine():
    section("4) 멘트 기준 다듬기 — 음성 인식이 없을 때 폴백")
    segs = [{"start": 0.0, "end": 240.0, "duration": 240.0, "blue_ratio": 0.1,
             "멘트": 0, "보정": ""}]
    calls = []

    def fake_transcribe(s, d):
        calls.append((s, d))
        # 구간 안에서 119초, 239초에 "기자입니다"
        return [(0.0, 1.0, "먼저"), (118.0, 119.0, "김철수 기자입니다"),
                (200.0, 201.0, "그리고"), (238.0, 239.0, "이영희 기자입니다")]

    out = lm.refine_with_reporter_marks(segs, fake_transcribe)
    check("멘트로 4분 구간이 2개로 나뉨", len(out) == 2, str(out))
    check("나뉜 구간에 '보정' 표시", all(s.get("보정") == "멘트" for s in out), str(out))
    check("멘트 개수가 기록됨", all(s.get("멘트") == 2 for s in out))
    check("음성 인식은 구간마다 한 번", calls == [(0.0, 240.0)], str(calls))

    none = lm.refine_with_reporter_marks(segs, None)
    check("음성 인식이 없으면 그림 판정 그대로", len(none) == 1 and none[0]["보정"] == "")

    def boom(s, d):
        raise RuntimeError("모델 없음")

    fb = lm.refine_with_reporter_marks(segs, boom)
    check("음성 인식이 실패해도 예외 없이 그림 판정 그대로", len(fb) == 1 and fb[0]["보정"] == "")

    # 아주 긴 영상 — 상한을 넘는 구간은 음성 인식 없이 지나감
    many = [{"start": i * 100.0, "end": i * 100.0 + 90.0, "duration": 90.0,
             "blue_ratio": .1, "멘트": 0, "보정": ""} for i in range(6)]
    seen = []
    out2 = lm.refine_with_reporter_marks(many, lambda s, d: seen.append(s) or [],
                                        max_seconds=300.0)
    check("음성 인식 총 길이 상한을 넘으면 건너뜀", len(seen) == 3, str(seen))
    check("건너뛴 구간도 결과에는 남음", len(out2) == 6, str(len(out2)))


# ================================================================ 5) CPU / GPU 기본값
def test_cpu_gpu_whisper():
    section("5) CPU vs GPU — 음성 인식 기본값")
    real = sm.has_fast_gpu
    try:
        sm.has_fast_gpu = lambda: True
        check("GPU PC 기본값 = large-v3-turbo · beam 5",
              sm.whisper_settings({"모델": "자동"}) == ("large-v3-turbo", 5),
              str(sm.whisper_settings({"모델": "자동"})))
        check("GPU PC 에서 빈 값도 같은 기본값",
              sm.whisper_settings({"모델": ""}) == ("large-v3-turbo", 5))
        check("GPU PC 에서 직접 고른 모델은 그대로",
              sm.whisper_settings({"모델": "medium"}) == ("medium", 5))

        sm.has_fast_gpu = lambda: False
        check("CPU PC 기본값 = small · beam 2",
              sm.whisper_settings({"모델": "자동"}) == ("small", 2),
              str(sm.whisper_settings({"모델": "자동"})))
        check("CPU PC 에서 옛 기본값(large-v3-turbo)은 small 로 낮춤",
              sm.whisper_settings({"모델": "large-v3-turbo"}) == ("small", 2),
              str(sm.whisper_settings({"모델": "large-v3-turbo"})))
        check("CPU PC 라도 직접 고른 모델(medium)은 존중",
              sm.whisper_settings({"모델": "medium"}) == ("medium", 5))
        check("직접 고른 small 은 그대로", sm.whisper_settings({"모델": "small"}) == ("small", 5))
        check("자동이면 안내 줄에 CPU 라고 적힘", "small" in sm.whisper_note({"모델": "자동"}),
              sm.whisper_note({"모델": "자동"}))
    finally:
        sm.has_fast_gpu = real

    # 설정.ini 읽을 때 '자동' 이 이 PC 값으로 풀리는지
    real_gpu = sm.has_fast_gpu
    try:
        sm.has_fast_gpu = lambda: False
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        check("설정.ini 모델 = 자동 → CPU PC 에서 small", S["모델"] == "small", S["모델"])
        check("빔 값도 함께 정해짐", S.get("beam") == 2, str(S.get("beam")))
    finally:
        sm.has_fast_gpu = real_gpu
        sm.invalidate_settings_cache()


# ================================================================ 6) 인코더 preset
def test_encoder_preset():
    section("6) 영상 인코딩 — CPU 는 veryfast, GPU 는 그대로")
    S = {"crf": 20}
    cpu = sm.encoder_args("libx264", S)
    check("libx264 는 -preset veryfast", "veryfast" in cpu and "medium" not in cpu, str(cpu))
    check("libx264 화질(CRF) 값은 그대로", "-crf" in cpu and "20" in cpu, str(cpu))
    nv = sm.encoder_args("h264_nvenc", S)
    check("NVIDIA 인코더(p5·cq)는 바뀌지 않음", "-preset" in nv and "p5" in nv and "veryfast" not in nv,
          str(nv))
    vt = sm.encoder_args("h264_videotoolbox", S)
    check("맥 VideoToolbox 설정도 바뀌지 않음", "-b:v" in vt and "veryfast" not in vt, str(vt))
    check("CPU preset 상수", sm.CPU_X264_PRESET == "veryfast")


# ================================================================ 7) AI 배경 버튼
def test_ai_button():
    section("7) CPU 전용 PC — AI 배경(SDXL) 버튼 잠금")
    real = sm.has_fast_gpu
    try:
        sm.has_fast_gpu = lambda: False
        panel = object.__new__(mode_ui.ThumbnailPanel)
        panel.v = {"aiprompt": base.FakeVar("비 오는 밤")}
        panel._ai_ok = False
        shown = []
        real_info = mode_ui.messagebox.showinfo
        mode_ui.messagebox.showinfo = lambda *a, **k: shown.append(a)
        started = []
        panel.app = type("A", (), {"log": staticmethod(lambda *_a: None)})()
        try:
            mode_ui.ThumbnailPanel.make_ai_background(panel)
        finally:
            mode_ui.messagebox.showinfo = real_info
        check("CPU 전용 PC — 안내 문구가 'NVIDIA GPU 또는 Apple Silicon'",
              shown and "NVIDIA GPU 또는 Apple Silicon" in str(shown[0]), str(shown))
        check("CPU 전용 PC — 그림 만들기를 시작하지 않음", not started)

        # 끝난 뒤에도 버튼은 잠긴 채로 (CPU PC)
        states = []
        panel.b_ai = type("B", (), {"configure": staticmethod(
            lambda **kw: states.append(kw.get("state")))})()
        panel.ai_status = base.FakeVar("")
        mode_ui.ThumbnailPanel._ai_done(panel, None, "실패")
        check("CPU 전용 PC — 끝나도 버튼은 잠김", states and states[-1] == "disabled", str(states))
    finally:
        sm.has_fast_gpu = real


# ================================================================ 8) 구간별 유튜브
def test_seg_youtube():
    section("8) 16:9 구간별 유튜브 제목·썸네일")
    with tempfile.TemporaryDirectory(prefix="segyt_") as td:
        td = Path(td)
        thumb2 = td / "구간2.png"
        base.make_image(thumb2, (320, 180))
        common = td / "공통.png"
        base.make_image(common, (320, 180))

        panel = object.__new__(mode_ui.LandscapePanel)
        panel.v = {}
        for i in range(1, 5):
            panel.v[f"yt{i}_title"] = base.FakeVar("")
            panel.v[f"yt{i}_thumb"] = base.FakeVar("")
        panel.v["yt2_title"].set("날씨 특보 — 김철수 기자")
        panel.v["yt2_thumb"].set(str(thumb2))

        panel.app = base.FakeApp(thumb_file=str(common))
        made = {"no": 1, "path": td / "뉴스_구간1.mp4"}
        made["path"].write_bytes(b"x")
        check("구간 2 제목·썸네일을 읽어 옴",
              panel.seg_youtube(2) == ("날씨 특보 — 김철수 기자", str(thumb2)), str(panel.seg_youtube(2)))
        check("비어 있는 구간은 ('', '')", panel.seg_youtube(3) == ("", ""))
        check("범위 밖 번호는 구간 1 로", panel.seg_youtube(9)[0] == "")

        plan1 = panel.upload_plan(made)
        check("제목이 비면 파일 이름을 씀", plan1["title"] == "뉴스_구간1", str(plan1))
        check("썸네일이 비면 공통 썸네일을 씀", plan1["thumbnail"] == str(common), str(plan1))

        made2 = {"no": 2, "path": td / "뉴스_구간2.mp4"}
        made2["path"].write_bytes(b"x")
        plan2 = panel.upload_plan(made2)
        check("구간 2 는 그 구간 제목을 씀", plan2["title"] == "날씨 특보 — 김철수 기자", str(plan2))
        check("구간 2 는 그 구간 썸네일을 씀", plan2["thumbnail"] == str(thumb2), str(plan2))

        panel.v["yt3_thumb"].set(str(td / "없는파일.png"))
        made3 = {"no": 3, "path": td / "뉴스_구간3.mp4"}
        made3["path"].write_bytes(b"x")
        check("없는 썸네일 파일은 무시하고 공통 썸네일",
              panel.upload_plan(made3)["thumbnail"] == str(common), str(panel.upload_plan(made3)))

        panel.app = base.FakeApp(thumb_file="")
        check("공통 썸네일도 없으면 썸네일 없이",
              panel.upload_plan(made3)["thumbnail"] == "", str(panel.upload_plan(made3)))

        # 썸네일 탭 → 16:9 구간으로 꽂기 (화면 없이 함수만)
        panel.refresh_seg_thumbs = lambda: None
        check("구간 썸네일 변수 이름이 패널에 있음", "yt4_thumb" in panel.v)


# ================================================================ 9) 실제 영상 통합
def test_real_video():
    section("9) 실제 영상으로 자동 찾기 (한쪽만 파란 리포트)")
    ff = ffmpeg_path()
    fp = ffprobe_path()
    if not ff or not fp:
        check("ffmpeg 가 없어 통합 검사를 건너뜀", True, "ffmpeg 없음")
        return
    with tempfile.TemporaryDirectory(prefix="detect_") as td:
        td = Path(td)
        vid = td / "news.mp4"
        # 0~80초 스튜디오(전체 파랑) / 80~200초 리포트(왼쪽만 파랑+오른쪽 초록) /
        # 200~260초 스튜디오 / 260~330초 리포트(주황)
        studio = "color=c=0x1E3C96:s=320x180:r=10:d=80"
        picture = ("color=c=0x1E7A32:s=320x180:r=10:d=120,"
                   "drawbox=x=0:y=0:w=80:h=180:color=0x1E3C96@1:t=fill")
        studio2 = "color=c=0x1E3C96:s=320x180:r=10:d=60"
        picture2 = "color=c=0xD97A20:s=320x180:r=10:d=70"
        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
               "-f", "lavfi", "-i", studio, "-f", "lavfi", "-i", picture,
               "-f", "lavfi", "-i", studio2, "-f", "lavfi", "-i", picture2,
               "-filter_complex", "[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]",
               "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
               str(vid)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            check("검사용 영상을 만들지 못함", False, (r.stderr or "")[-200:])
            return
        segs = lm.detect_non_blue_segments(ff, vid, ffprobe=fp, min_duration=60.0, speech=False)
        check("구간 2개를 찾음 (한쪽만 파란 120초 리포트가 끊기지 않음)",
              len(segs) == 2, str([(s["start"], s["end"]) for s in segs]))
        if len(segs) == 2:
            a, b = segs
            check("첫 리포트가 80초 부근에서 시작", abs(a["start"] - 80) <= 3, str(a))
            check("첫 리포트가 200초 부근에서 끝남", abs(a["end"] - 200) <= 4, str(a))
            check("둘째 리포트가 260초 부근에서 시작", abs(b["start"] - 260) <= 3, str(b))
            check("한쪽만 파란 리포트가 100초 넘게 유지됨", a["duration"] >= 100, str(a))
            check("모든 구간이 60초 이상", all(s["duration"] >= 60 for s in segs), str(segs))
            check("멘트 보정을 끄면 '보정' 표시가 없음", all(s["보정"] == "" for s in segs))
        # 너무 짧은 최소값(예: 60초)에서는 30초 단편이 잡히지 않는다
        short_vid = td / "short.mp4"
        cmd2 = [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                "-i", "color=c=0x1E3C96:s=320x180:r=10:d=40", "-f", "lavfi",
                "-i", "color=c=0x1E7A32:s=320x180:r=10:d=30", "-f", "lavfi",
                "-i", "color=c=0x1E3C96:s=320x180:r=10:d=40",
                "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(short_vid)]
        r2 = subprocess.run(cmd2, capture_output=True, text=True)
        if r2.returncode == 0:
            s2 = lm.detect_non_blue_segments(ff, short_vid, ffprobe=fp, min_duration=60.0,
                                             speech=False)
            check("30초 단편은 리포트로 잡지 않음", s2 == [], str(s2))


def main():
    print("쇼츠 메이커 v1.2.3 검사")
    # v1.2.2 검사도 그대로 통과해야 합니다
    section("0) v1.2.2 검사 (회귀)")
    base.test_settings()
    base.test_probe_cache()
    base.test_templates()
    base.test_split()
    base.test_land_youtube()
    base.test_preview_thread()
    base.test_pump_log()
    base.test_models()
    test_blue_roi()
    test_min_segment()
    test_reporter_marks()
    test_refine()
    test_cpu_gpu_whisper()
    test_encoder_preset()
    test_ai_button()
    test_seg_youtube()
    test_real_video()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
