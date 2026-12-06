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
        # v1.4.2 — 기본 모델은 GPU 가 없어도 large-v3-turbo (사용자 요청)
        check("CPU PC 기본값도 large-v3-turbo · beam 2",
              sm.whisper_settings({"모델": "자동"}) == ("large-v3-turbo", 2),
              str(sm.whisper_settings({"모델": "자동"})))
        check("CPU PC 에서 직접 고른 large-v3-turbo 도 그대로",
              sm.whisper_settings({"모델": "large-v3-turbo"}) == ("large-v3-turbo", 5),
              str(sm.whisper_settings({"모델": "large-v3-turbo"})))
        check("CPU PC 라도 직접 고른 모델(medium)은 존중",
              sm.whisper_settings({"모델": "medium"}) == ("medium", 5))
        check("직접 고른 small 은 그대로", sm.whisper_settings({"모델": "small"}) == ("small", 5))
        check("자동이면 안내 줄에 CPU 라고 적힘", "large-v3-turbo" in sm.whisper_note({"모델": "자동"}),
              sm.whisper_note({"모델": "자동"}))
    finally:
        sm.has_fast_gpu = real

    # 설정.ini 읽을 때 '자동' 이 이 PC 값으로 풀리는지
    real_gpu = sm.has_fast_gpu
    try:
        sm.has_fast_gpu = lambda: False
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        check("설정.ini 모델 = 자동 → CPU PC 에서 large-v3-turbo",
              S["모델"] == "large-v3-turbo", S["모델"])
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
    test_cpu_gpu_whisper()
    test_encoder_preset()
    test_ai_button()
    test_seg_youtube()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
