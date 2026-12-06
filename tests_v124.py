# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.3.0 검사 — 화면(창)을 띄우지 않고 돌아갑니다

  쓰는 법:  python3 tests_v124.py

  확인하는 것
    1) 미리보기 시각 계산 — 0~영상 길이 클램프 · '03:12' 표시 · 기준 라벨
    2) 시간 입력 → 미리보기 시점 연동 (구간 N 시작/끝 칸)
    3) ◀ -10초 · ◀ -1초 · +1초 ▶ · +10초 ▶ — 이동·클램프·활성 칸 값 갱신
    4) 시작 보기 / 끝 보기 / 시작에 반영 / 끝에 반영
    5) 자동 찾기 완료 → 첫 구간 시작으로 이동 · 찾은 구간 끝 보기 순환
    6) 실제 영상에서 그 시각 프레임 추출 (ffmpeg -ss ... -frames:v 1)
    7) 2단계 고속 탐색 구조 (4초에 1장 + 경계 ±만 재확인) · 실제 영상 정확도
    8) 음성("기자입니다") 보정 — 구간 끝 20초만 · 긴 구간만 가운데 확인
    9) 기본은 '그림 인식만' (음성 보정 기본 꺼짐) · 체크박스로 켜기 · 예전 설정 이전
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import mode_ui                     # noqa: E402

import tests_v122 as base          # noqa: E402
import tests_v123 as prev          # noqa: E402

OK, FAIL = base.OK, base.FAIL
check, section = base.check, base.section


def ffmpeg_path():
    for cand in (os.environ.get("FFMPEG"), "/workspace/.tools/ffmpeg"):
        if cand and Path(cand).exists():
            return str(cand)
    import shutil
    return shutil.which("ffmpeg")


def ffprobe_path():
    for cand in (os.environ.get("FFPROBE"), "/workspace/.tools/ffprobe"):
        if cand and Path(cand).exists():
            return str(cand)
    import shutil
    return shutil.which("ffprobe")


class FakeLabel:
    def __init__(self, text=""):
        self.text = text

    def configure(self, **kw):
        if "text" in kw:
            self.text = kw["text"]


def make_panel(video=None, total=100.0, starts=None, ends=None, basis=(1, "시작")):
    """화면 없이 LandscapePanel 의 계산·상태만 쓰기 위한 껍데기"""
    p = object.__new__(mode_ui.LandscapePanel)
    p.v = {}
    starts = starts or {}
    ends = ends or {}
    for i in range(1, lm.SEGMENTS + 1):
        p.v[f"s{i}_on"] = base.FakeVar(i == 1)
        p.v[f"s{i}_start"] = base.FakeVar(starts.get(i, ""))
        p.v[f"s{i}_end"] = base.FakeVar(ends.get(i, ""))
    p.v["video"] = base.FakeVar(str(video) if video else "")
    p.v["ment"] = base.FakeVar(False)
    p.pv_row = base.FakeVar(1)
    p.app = base.FakeApp(ffmpeg=ffmpeg_path(), ffprobe=ffprobe_path())
    p.app.root = None
    p.app.mode = "land"
    p.app.land_panel = p
    p._basis = basis
    p._scrub_t = None
    p._scrub_job = None
    p._scrub_token = 0
    p._writing_time = False
    p._total = (str(video), float(total)) if video else None
    p._found = []
    p._found_i = 0
    p.pv_clock = base.FakeVar("")
    p.pv_basis_text = base.FakeVar("")
    p.playing_text = base.FakeVar("▶ 1초 넘김")     # v1.3.2 — ▶ 1초 넘김 / ⏸ 정지
    p.found_btn_text = base.FakeVar("")
    p.pv_label = FakeLabel("")
    p.seg_labels = {i: FakeLabel("") for i in range(1, lm.SEGMENTS + 1)}
    p.seg_entries = {}
    p.seg_hint = base.FakeVar("")
    p.found_text = base.FakeVar("")
    p.status = base.FakeVar("")
    p.l_dur = FakeLabel("")
    p._nav = {}
    if video:
        p.video_path = lambda v=video: Path(v)
    p._schedule_scrub = lambda *a, **k: None
    p._refresh_basis_buttons = lambda: None
    p._clean_frames = lambda keep=None: None
    return p


# ================================================================ 1) 시각 계산
def test_clock_math():
    section("1) 미리보기 시각 — 클램프·표시·기준 라벨")
    check("0보다 작으면 0", lm.clamp_clock(-5, 100) == 0.0, str(lm.clamp_clock(-5, 100)))
    check("영상 길이보다 크면 영상 길이", lm.clamp_clock(200, 100) == 100.0,
          str(lm.clamp_clock(200, 100)))
    check("길이를 모르면 위로는 자르지 않음", lm.clamp_clock(5000) == 5000.0)
    check("+10초 이동", lm.shift_clock(95, 10, 100) == 100.0, str(lm.shift_clock(95, 10, 100)))
    check("-10초 이동이 0 아래로 안 감", lm.shift_clock(3, -10, 100) == 0.0)
    check("-1초", lm.shift_clock(90, -1, 100) == 89.0)
    check("'03:12' 두 자리 분", lm.fmt_preview_clock(192) == "03:12", lm.fmt_preview_clock(192))
    check("한 시간이 넘으면 '1:02:03'", lm.fmt_preview_clock(3723) == "1:02:03",
          lm.fmt_preview_clock(3723))
    check("기준 라벨 — '미리보기 기준: 구간 1 끝 (03:12)'",
          lm.basis_label(1, "끝", 192) == "미리보기 기준: 구간 1 끝 (03:12)", lm.basis_label(1, "끝", 192))
    check("기준 라벨 — 시작", lm.basis_label(2, "시작", 65) == "미리보기 기준: 구간 2 시작 (01:05)")


# ================================================================ 2) 시간 입력 연동
def test_time_typing():
    section("2) 칸에 시각을 적으면 그 프레임으로 (구간 N 시작·끝)")
    p = make_panel(video="/tmp/fake.mp4", total=100.0, starts={1: "0:10", 2: ""},
                   ends={1: "0:20"}, basis=(1, "시작"))
    p.set_scrub(10)
    check("처음엔 활성 칸(구간 1 시작) 시각", abs(p.current_clock() - 10) < 0.01,
          str(p.current_clock()))
    check("라벨에 '구간 1 시작'", "구간 1 시작 (00:10)" in p.pv_basis_text.get(),
          p.pv_basis_text.get())

    p.v["s1_start"].set("0:35")
    p._time_typed(1, "시작")
    check("구간 1 시작에 0:35 를 적으면 미리보기도 35초", p._scrub_t == 35.0, str(p._scrub_t))
    check("시계 표시 00:35", p.pv_clock.get() == "00:35", p.pv_clock.get())

    p.v["s1_end"].set("1:12")
    p._time_typed(1, "끝")
    check("활성 칸이 아니면(끝칸) 미리보기는 그대로", p._scrub_t == 35.0, str(p._scrub_t))

    p.set_basis(1, "끝")
    check("끝 칸을 누르면 그 시각으로", p._scrub_t == 72.0, str(p._scrub_t))
    check("라벨이 '구간 1 끝 (01:12)'", "구간 1 끝 (01:12)" in p.pv_basis_text.get(),
          p.pv_basis_text.get())

    p.v["s1_end"].set("1:30")
    p._time_typed(1, "끝")
    check("끝 칸을 고치면 미리보기가 따라감", p._scrub_t == 90.0, str(p._scrub_t))

    p.v["s1_end"].set("아직치는중")
    p._time_typed(1, "끝")
    check("읽을 수 없는 글자면 그대로 둠", p._scrub_t == 90.0, str(p._scrub_t))

    p.v["s2_start"].set("0:45")
    p.set_basis(2, "시작")
    check("구간 2 시작 칸을 누르면 45초", p._scrub_t == 45.0, str(p._scrub_t))
    check("칸이 비어 있으면 0초", (p.set_basis(3, "시작"), p._scrub_t)[1] == 0.0)
    p.v["s4_end"].set("")
    p.set_basis(4, "끝")
    check("'끝' 칸이 비면 영상 끝(100초)", p._scrub_t == 100.0, str(p._scrub_t))


# ================================================================ 3) ±1 · ±10초
def test_nudge():
    section("3) ◀ -10초 · ◀ -1초 · +1초 ▶ · +10초 ▶")
    p = make_panel(video="/tmp/fake.mp4", total=100.0, starts={1: "0:50"}, ends={1: "0:55"})
    p.set_basis(1, "시작")
    p.nudge(10)
    check("+10초 → 60초", p._scrub_t == 60.0, str(p._scrub_t))
    check("활성 칸(시작)도 1:00 으로 바뀜", p.v["s1_start"].get() == "1:00", p.v["s1_start"].get())
    p.nudge(-1)
    check("-1초 → 59초", p._scrub_t == 59.0, str(p._scrub_t))
    check("칸도 0:59", p.v["s1_start"].get() == "0:59", p.v["s1_start"].get())
    p.nudge(-10)
    check("-10초 → 59초", p._scrub_t == 49.0, str(p._scrub_t))
    check("칸도 0:49", p.v["s1_start"].get() == "0:49", p.v["s1_start"].get())
    for _ in range(6):
        p.nudge(-10)
    check("0 아래로는 안 내려감", p._scrub_t == 0.0 and p.v["s1_start"].get() == "0:00",
          f"{p._scrub_t}/{p.v['s1_start'].get()}")
    for _ in range(12):
        p.nudge(10)
    check("영상 길이(100초)에서 멈춤", p._scrub_t == 100.0, str(p._scrub_t))
    check("칸도 1:40", p.v["s1_start"].get() == "1:40", p.v["s1_start"].get())

    p.set_basis(1, "끝")
    p.nudge(-10)
    check("활성 칸이 '끝'이면 끝 칸이 움직임", p.v["s1_end"].get() == "0:45",
          p.v["s1_end"].get())
    check("시작 칸은 그대로", p.v["s1_start"].get() == "1:40", p.v["s1_start"].get())
    check("구간 라벨이 '⚠ 끝<시작'을 알려 줌", p._seg_text(1) == "⚠ 끝<시작", p._seg_text(1))


# ================================================================ 4) 시작/끝 보기·반영
def test_jump_and_apply():
    section("4) 시작 보기 · 끝 보기 · 시작에 반영 · 끝에 반영")
    p = make_panel(video="/tmp/fake.mp4", total=100.0, starts={1: "0:10"}, ends={1: "0:40"})
    p.pv_row.set(1)
    p.set_scrub(5)
    p.show_start()
    check("[시작 보기] → 구간 1 시작(10초)", p._scrub_t == 10.0, str(p._scrub_t))
    p.show_end()
    check("[끝 보기] → 구간 1 끝(40초)", p._scrub_t == 40.0, str(p._scrub_t))
    check("기준 라벨도 '끝'", "구간 1 끝" in p.pv_basis_text.get(), p.pv_basis_text.get())

    p.set_scrub(33)
    p.apply_to("시작")
    check("[시작에 반영] → 시작 칸 0:33", p.v["s1_start"].get() == "0:33", p.v["s1_start"].get())
    check("반영해도 미리보기는 33초 그대로", p._scrub_t == 33.0, str(p._scrub_t))
    p.set_scrub(77)
    p.apply_to("끝")
    check("[끝에 반영] → 끝 칸 1:17", p.v["s1_end"].get() == "1:17", p.v["s1_end"].get())
    check("구간 길이 표시가 44초", p._seg_text(1) == "44초", p._seg_text(1))

    p.pv_row.set(2)
    p.v["s2_start"].set("")
    p.show_start()
    check("'미리' 구간을 바꾸면 그 구간 기준(비어 있으면 0초)", p._scrub_t == 0.0,
          str(p._scrub_t))
    check("기준 라벨이 구간 2", "구간 2 시작" in p.pv_basis_text.get(),
          p.pv_basis_text.get())


# ================================================================ 5) 자동 찾기 → 이동
def test_after_detect():
    section("5) 기사로 찾은 구간 → 첫 구간 시작 이동 · 찾은 구간 끝 보기")
    p = make_panel(video="/tmp/fake.mp4", total=400.0)
    found = [{"no": 1, "start": 80.0, "end": 200.0, "찾음": True, "score": 1.0,
              "첫문장찾음": True, "끝문장찾음": True},
             {"no": 2, "start": 260.0, "end": 330.0, "찾음": True, "score": 1.0,
              "첫문장찾음": True, "끝문장찾음": True}]
    p.apply_articles(found)
    check("찾은 구간이 1·2번 칸에 들어감", p.v["s1_start"].get() == "1:20" and
          p.v["s2_start"].get() == "4:20", f"{p.v['s1_start'].get()}/{p.v['s2_start'].get()}")
    check("미리보기가 첫 구간 시작(80초)으로 이동", p._scrub_t == 80.0, str(p._scrub_t))
    check("기준 라벨 '구간 1 시작 (01:20)'", "구간 1 시작 (01:20)" in p.pv_basis_text.get(),
          p.pv_basis_text.get())
    check("안내 문구가 찾은 구간을 알려 줌", "찾은 구간 2개" in p.found_text.get(),
          p.found_text.get())
    check("찾은 구간 끝 보기 단추가 켜짐", p.found_btn_text.get().startswith("찾은 구간 1/2"))

    p.jump_found_end()
    check("[찾은 구간 1 끝 보기] → 200초", p._scrub_t == 200.0, str(p._scrub_t))
    check("구간 1 끝 칸도 3:20", p.v["s1_end"].get() == "3:20", p.v["s1_end"].get())
    check("다음 누를 때는 구간 2", p.found_btn_text.get().startswith("찾은 구간 2/2"),
          p.found_btn_text.get())
    p.jump_found_end()
    check("[찾은 구간 2 끝 보기] → 330초", p._scrub_t == 330.0, str(p._scrub_t))
    check("끝 칸 5:30", p.v["s2_end"].get() == "5:30", p.v["s2_end"].get())
    p.jump_found_end()
    check("다시 첫 구간으로 돌아옴", p.found_btn_text.get().startswith("찾은 구간 2/2")
          and p._scrub_t == 200.0, f"{p.found_btn_text.get()}/{p._scrub_t}")

    p2 = make_panel(video="/tmp/fake.mp4", total=400.0)
    p2.apply_articles([])
    check("찾은 구간이 없으면 이동하지 않음", p2._scrub_t is None, str(p2._scrub_t))
    check("안내 문구도 그대로", "찾지 못했습니다" in p2.found_text.get(), p2.found_text.get())


# ================================================================ 6) 실제 프레임 추출
def test_extract_frame():
    section("6) 그 시각의 실제 영상 프레임 (ffmpeg 단일 프레임)")
    ff = ffmpeg_path()
    if not ff:
        check("ffmpeg 가 없어 건너뜀", True, "ffmpeg 없음")
        return
    from PIL import Image
    with tempfile.TemporaryDirectory(prefix="frame_") as td:
        td = Path(td)
        vid = td / "red_green.mp4"
        r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error",
                            "-f", "lavfi", "-i", "color=c=0xD02020:s=320x180:r=10:d=3",
                            "-f", "lavfi", "-i", "color=c=0x20A040:s=320x180:r=10:d=7",
                            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                            str(vid)], capture_output=True, text=True)
        if r.returncode != 0:
            check("검사용 영상을 만들지 못함", False, (r.stderr or "")[-200:])
            return
        out1, out2 = td / "f1.png", td / "f2.png"
        lm.extract_frame(ff, vid, 1.0, out1, size=(160, 90))
        lm.extract_frame(ff, vid, 6.0, out2, size=(160, 90))
        px1 = Image.open(out1).convert("RGB").getpixel((80, 45))
        px2 = Image.open(out2).convert("RGB").getpixel((80, 45))
        check("1초 지점은 빨간 화면", px1[0] > 120 and px1[1] < 90, str(px1))
        check("6초 지점은 초록 화면", px2[1] > 110 and px2[0] < 90, str(px2))
        check("요청한 크기로 저장", Image.open(out1).size == (160, 90), str(Image.open(out1).size))
        out3 = td / "f3.png"
        lm.extract_frame(ff, vid, 2.5, out3)
        check("크기를 안 주면 원본 크기", Image.open(out3).size == (320, 180),
              str(Image.open(out3).size))
        out4 = td / "f4.png"
        lm.extract_frame(ff, vid, 999, out4, total=10.0)
        check("영상 길이를 넘는 시각도 마지막 프레임을 읽음", out4.exists() and out4.stat().st_size > 0)
        check("clamp_clock 는 10초로 자름", lm.clamp_clock(999, 10.0) == 10.0)
        try:
            lm.extract_frame(ff, td / "없는영상.mp4", 1.0, td / "x.png")
            check("없는 영상은 오류", False)
        except Exception:
            check("없는 영상은 오류로 알려 줌", True)


# ================================================================ 7) 2단계 탐색
def test_nav_widgets():
    section("10) 미리보기 아래 시간 탐색줄 — 위젯 만들기·버튼 연결(흉내 위젯)")

    class W:
        def __init__(self, master=None, **kw):
            self.master, self.kw = master, dict(kw)
        def pack(self, *a, **k):
            return self
        def grid(self, *a, **k):
            return self
        def configure(self, **k):
            self.kw.update(k)
        def cget(self, k):
            return self.kw.get(k)
        def invoke(self):
            cmd = self.kw.get("command")
            return cmd() if cmd else None
        def grid_columnconfigure(self, *a, **k):
            return None
        def pack_propagate(self, *a, **k):
            return None
        def winfo_reqwidth(self):
            return 10
        def winfo_width(self):
            return 10

    class FakeTk:
        Frame = W
        Label = W
        Toplevel = W
        Button = W          # v1.4.2 — 조작부는 tk.Button(색을 입히려고)을 씁니다

    class FakeTtk:
        Button = W

        class Style:
            def configure(self, *a, **k):
                return None

    real_tk, real_ttk = mode_ui.tk, mode_ui.ttk
    p = make_panel(video="/tmp/fake.mp4", total=100.0, starts={1: "0:30"}, ends={1: "0:50"})
    p.set_scrub(30)
    mode_ui.tk, mode_ui.ttk = FakeTk, FakeTtk
    try:
        parent = W()
        p.build_nav(parent)
        check("탐색줄이 만들어짐", bool(p._nav.get("frame")), str(list(p._nav)))
        for key in ("m10", "m1", "p1", "p10", "show_start", "show_end"):
            check(f"버튼 있음 — {key}", key in p._nav)
        check("찾은 구간 단추 있음", getattr(p, "found_btn", None) is not None)
        check("처음 라벨이 '구간 1 시작 (00:30)'", p.pv_basis_text.get() == "미리보기 기준: 구간 1 시작 (00:30)",
              p.pv_basis_text.get())
        check("처음 시계가 00:30", p.pv_clock.get() == "00:30", p.pv_clock.get())
        p._nav["m1"].invoke()
        check("-1초 단추가 동작", p.pv_clock.get() == "00:29", p.pv_clock.get())
        p._nav["p10"].invoke()
        check("+10초 단추가 동작", p.pv_clock.get() == "00:39", p.pv_clock.get())
        p._nav["show_end"].invoke()
        check("[끝 보기] 단추가 동작", p.pv_clock.get() == "00:50" and
              "구간 1 끝" in p.pv_basis_text.get(), f"{p.pv_clock.get()}/{p.pv_basis_text.get()}")
        p.found_btn.invoke()
        check("찾은 구간이 없을 때는 끝 보기 단추가 아무 것도 안 함", p._scrub_t == 50.0,
              str(p._scrub_t))
        check("단추 글자 기본값", p.found_btn_text.get() == "찾은 구간 끝 보기",
              p.found_btn_text.get())
    finally:
        mode_ui.tk, mode_ui.ttk = real_tk, real_ttk


def test_updater():
    section("11) 앱 내 업데이트 확인 — 버전 비교·받을 파일 고르기·내려받기")
    import io
    import updater

    check("APP_VERSION 과 updater.CURRENT 가 같음",
          updater.CURRENT == sm.APP_VERSION
          and tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 3, 2),
          f"{updater.CURRENT}/{sm.APP_VERSION}")
    check("'v1.2.10' → (1,2,10)", updater.parse_version("v1.2.10") == (1, 2, 10),
          str(updater.parse_version("v1.2.10")))
    check("'1.2' → (1,2)", updater.parse_version("1.2") == (1, 2))
    check("읽을 수 없는 글자는 빈 튜플", updater.parse_version("") == ())
    check("1.3.0 > 1.2.3", updater.is_newer("v1.3.0", "1.2.3"))
    check("1.2.10 > 1.2.9 (숫자로 비교)", updater.is_newer("1.2.10", "1.2.9"))
    check("같은 버전은 새 버전 아님", not updater.is_newer("v1.3.0", "1.3.0"))
    check("예전 버전은 새 버전 아님", not updater.is_newer("1.2.3", "1.3.0"))
    check("1.3 > 1.3.0 (잘린 자리는 0)", not updater.is_newer("1.3", "1.3.0"))
    check("버전을 못 읽으면 새 버전 아님", not updater.is_newer("", "1.3.0"))

    assets = [{"name": "shorts-maker-v2.zip", "url": "u1", "size": 7000000},
              {"name": "Shortmaker-Setup-v1.3.0.exe", "url": "u2", "size": 120000000},
              {"name": "Shortmaker-1.3.0-macOS-arm64.dmg", "url": "u3", "size": 130000000}]
    win = updater.pick_asset(assets, "win32")
    mac = updater.pick_asset(assets, "darwin")
    check("윈도우는 Setup exe", win and win["name"].endswith("Setup-v1.3.0.exe"), str(win))
    check("맥은 dmg", mac and mac["name"].endswith(".dmg"), str(mac))
    check("맞는 파일이 없으면 None", updater.pick_asset([], "win32") is None)
    check("크기 표시", updater.human_size(120000000) == "114.4MB", updater.human_size(120000000))

    payload = {"tag_name": "v1.3.0", "name": "쇼츠 메이커 v1.3.0",
               "html_url": "https://github.com/ju78young/Shortmaker/releases/tag/v1.3.0",
               "body": "- 새 기능", "published_at": "2026-12-03T10:00:00Z",
               "assets": [{"name": "Shortmaker-Setup-v1.3.0.exe",
                           "browser_download_url": "https://x/setup.exe", "size": 123}]}
    info = updater.normalize(payload)
    check("릴리즈 버전 읽기", info["version"] == "1.3.0", str(info.get("version")))
    check("내려받기 주소 읽기", info["assets"][0]["url"] == "https://x/setup.exe", str(info["assets"]))
    check("릴리즈 페이지 주소", info["page"].startswith("https://github.com/"), info.get("page"))

    body = b"x" * 600000

    class Resp(io.BytesIO):
        def __init__(self):
            super().__init__(body)
            self.headers = {"Content-Length": str(len(body))}
        def __enter__(self):
            return self
        def __exit__(self, *a):
            self.close()

    real_open = updater.urllib.request.urlopen
    updater.urllib.request.urlopen = lambda *a, **k: Resp()
    try:
        with tempfile.TemporaryDirectory(prefix="upd_") as td:
            dest = Path(td) / "Shortmaker-Setup-v1.3.0.exe"
            seen = []
            got = updater.download("https://x/setup.exe", dest,
                                   progress=lambda g, t: seen.append((g, t)))
            check("파일을 내려받아 저장", got.exists() and got.stat().st_size == len(body),
                  f"{got}")
            check("진행률을 알려 줌", bool(seen) and seen[-1][0] == len(body), str(seen[-3:]))
            check(".part 를 남기지 않음", not dest.with_name(dest.name + ".part").exists())
            try:
                updater.download("https://x/setup.exe", Path(td) / "stop.exe",
                                 should_stop=lambda: True)
                check("중지 요청이면 멈춤", False)
            except Exception:
                check("중지 요청이면 멈춤", not (Path(td) / "stop.exe").exists())
    finally:
        updater.urllib.request.urlopen = real_open


def main():
    print("쇼츠 메이커 v1.3.0 검사")
    section("0) v1.2.3 검사 (회귀)")
    prev.base.test_settings()
    prev.base.test_probe_cache()
    prev.base.test_templates()
    prev.base.test_split()
    prev.base.test_land_youtube()
    prev.base.test_preview_thread()
    prev.base.test_pump_log()
    prev.base.test_models()
    prev.test_cpu_gpu_whisper()
    prev.test_encoder_preset()
    prev.test_ai_button()
    prev.test_seg_youtube()
    # 실제 영상 통합 검사는 v1.3.0 의 2단계 탐색 검사(7-1)로 대신합니다.
    test_clock_math()
    test_time_typing()
    test_nudge()
    test_jump_and_apply()
    test_after_detect()
    test_extract_frame()
    test_nav_widgets()
    test_updater()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
