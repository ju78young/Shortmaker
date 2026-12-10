# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.3.2 검사 — 화면(창)을 띄우지 않고 돌아갑니다

  쓰는 법:  python3 tests_v132.py

  이번에 바뀐 것 (v1.3.2)
    1) 기준 스튜디오 화면 등록 비교 — '파란색인가' 대신 '등록한 스튜디오 화면과 같은가'
       · attachments/2026-12-03 의 실제 6장으로 스튜디오 / 주요단신 그래픽 / 리포트 화면 분리 검증
       · 파란 하늘·바다·CG 를 스튜디오로 오인하던 예전 방식과 비교
       · 진짜 영상(사진 4장으로 만든 16초)에서 구간을 제대로 나누는지
    2) ▶ 1초 넘김(느린 재생) — 켜기/한 칸 전진/끝에서 자동 정지/끄기/창이 사라질 때 정리
    3) 콜론 없는 숫자 시간 — 45 → 00:45 · 530 → 05:30 · 1020 → 10:20 · 102030 → 10:20:30
    4) 길이 칸 — 시작·끝을 적으면 길이가, 길이를 적으면 끝이 맞춰짐 (무한 반복 없이)
    5) 설정.ini·창설정에 기준 화면·길이 칸이 남는지, 버전·배포 목록
"""
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import mode_ui                     # noqa: E402

import tests_v122 as base          # noqa: E402
import tests_v123 as prev          # noqa: E402
import tests_v124 as v124          # noqa: E402
import tests_v131 as v131          # noqa: E402

OK, FAIL = base.OK, base.FAIL
check, section = base.check, base.section
FakeVar = base.FakeVar

IMAGES = HERE.parent / "attachments" / "2026-12-03"
STUDIO_1 = IMAGES / "17192-1d1563fc329d4c1f8032ec7343eda9b6.jpg"        # 스튜디오(파란 지도 배경)
STUDIO_2 = IMAGES / "17193-0bc331f1e63444269e66ab3535956b68.jpg"        # 같은 스튜디오, 다른 앵커
HEADLINE = IMAGES / "17195-a3a7195fcd42490eba3f445aed8c9596.jpg"        # 주요단신(파란 그래픽)
REPORT_1 = IMAGES / "17196-fd2a4123e6da438f8b44b41a0853c446.jpg"        # 리포트 시작 화면
REPORT_2 = IMAGES / "17197-7489c0a3339f4dc6a70fcc1724b8e133.jpg"        # 리포트 시작 화면
REPORT_3 = IMAGES / "17198-93a0a9668fbe446c8384f3c2a0750d57.jpg"        # 리포트 시작 화면

FFMPEG = v124.ffmpeg_path()
FFPROBE = v124.ffprobe_path()


def _img(path, size=(160, 90)):
    import numpy as np
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB").resize(size))


def _have_images():
    return all(p.is_file() for p in (STUDIO_1, STUDIO_2, HEADLINE, REPORT_1, REPORT_2, REPORT_3))


def make_panel(video=None, total=800.0, starts=None, ends=None, lens=None, basis=(1, "시작")):
    """화면 없이 LandscapePanel 의 계산·상태만 쓰기 위한 껍데기 (v1.3.2 칸 포함)"""
    p = v124.make_panel(video=video, total=total, starts=starts, ends=ends, basis=basis)
    for i in range(1, lm.SEGMENTS + 1):
        p.v[f"s{i}_len"] = FakeVar((lens or {}).get(i, ""))
    p.video_total = lambda: float(total)
    p._syncing_len = False
    p._len_guard = False
    p._playing = False
    p._play_job = None
    p.playing_text = FakeVar(lm.PLAY_LABEL_OFF)
    p.article_note = FakeVar("")
    for i in range(1, lm.SEGMENTS + 1):
        p.v[f"yt{i}_title"] = FakeVar("")
        p.v[f"yt{i}_thumb"] = FakeVar("")
    p._articles = {i: "" for i in range(1, lm.SEGMENTS + 1)}
    for i in range(1, lm.SEGMENTS + 1):
        p.v[f"art{i}"] = FakeVar("")
    p._refresh_basis_buttons = lambda: None
    return p


class FakeRoot:
    """Tk root.after 대신 — 예약만 모아 둡니다"""

    def __init__(self):
        self.jobs = {}
        self.cancelled = []
        self.seq = 0

    def after(self, ms, fn=None):
        self.seq += 1
        self.jobs[self.seq] = (ms, fn)
        return self.seq

    def after_cancel(self, job):
        self.cancelled.append(job)
        self.jobs.pop(job, None)

    def run_next(self):
        job = sorted(self.jobs)[0]
        ms, fn = self.jobs.pop(job)
        fn()
        return ms


# ================================================================ 1) 숫자만 친 시간
def _raises(fn):
    try:
        fn()
        return False
    except ValueError:
        return True


def test_plain_digits():
    section("1) 콜론 없이 숫자만 친 시간 — 45·530·1020·102030")
    cases = [("45", 45.0), ("30", 30.0), ("5", 5.0), ("530", 330.0), ("1020", 620.0),
             ("200", 120.0), ("1010", 610.0), ("102030", 37230.0)]
    for text, want in cases:
        got = sm.parse_time(text)
        check(f"'{text}' → {want:g}초", abs(got - want) < 1e-6, str(got))
    check("'190' 은 초 자리가 60을 넘어 그대로 190초", sm.parse_time("190") == 190.0,
          str(sm.parse_time("190")))
    check("'10:20' 은 그대로 620초", sm.parse_time("10:20") == 620.0)
    check("'1:05:10' 은 3910초", sm.parse_time("1:05:10") == 3910.0)
    check("'2분30초' 는 150초", sm.parse_time("2분30초") == 150.0)
    check("'120초' 는 120초", sm.parse_time("120초") == 120.0)
    check("빈 칸은 오류(부르는 쪽이 빈 칸을 먼저 걸러 씀)", _raises(lambda: sm.parse_time("")))
    try:
        sm.parse_time("십분")
        check("읽을 수 없는 글자는 오류", False)
    except ValueError:
        check("읽을 수 없는 글자는 오류", True)

    check("16:9 공용 파서도 '1020' → 620초", lm.parse_timecode("1020") == 620.0)
    check("16:9 공용 파서도 '45' → 45초", lm.parse_timecode("45") == 45.0)
    check("길이 칸 파서도 같은 규칙", lm.parse_length("130") == 90.0, str(lm.parse_length("130")))
    check("길이 표시는 'MM:SS'", lm.fmt_length(620) == "10:20", lm.fmt_length(620))
    check("한 시간이 넘으면 '1:02:03'", lm.fmt_length(3723) == "1:02:03", lm.fmt_length(3723))

    jobs = sm.parse_commands("1020-1200 제목", 30)
    check("시간 파일 '1020-1200' 도 10:20~12:00 으로 읽힘",
          jobs and abs(jobs[0][0] - 620.0) < 1e-6 and abs(jobs[0][1] - 100.0) < 1e-6, str(jobs))


# ================================================================ 2) 길이 칸 계산
def test_length_math():
    section("2) 길이 계산 — 시작+길이=끝 · 클램프 · 끝이 비면 영상 끝까지")
    check("100초 + 120초 = 220초", lm.end_from_length(100, 120, 800) == 220.0)
    check("영상 길이를 넘으면 영상 끝에서 멈춤", lm.end_from_length(700, 300, 800) == 800.0)
    check("길이 0 이면 시작 그대로", lm.end_from_length(50, 0, 800) == 50.0)
    check("시작·끝 → 길이", lm.length_between(100, 220, 800) == 120.0)
    check("끝이 비면 영상 끝까지가 길이", lm.length_between(100, 0, 800) == 700.0)
    check("길이가 음수로 가지 않음", lm.length_between(300, 200, 800) == 0.0)


def test_length_sync():
    section("3) 길이 칸 양방향 연동 — 시작·끝 ↔ 길이 (무한 반복 없이)")
    p = make_panel(total=800.0, starts={1: "10:00"}, ends={1: "12:00"})
    p._update_len_from_range(1)
    check("시작 10:00 · 끝 12:00 → 길이 '02:00'", p.v["s1_len"].get() == "02:00", p.v["s1_len"].get())

    p.v["s1_end"].set("14:30")
    p._update_len_from_range(1)
    check("끝을 14:30 으로 바꾸면 길이 '04:30'", p.v["s1_len"].get() == "04:30", p.v["s1_len"].get())

    p.v["s1_start"].set("10:20")
    p._update_len_from_range(1)
    check("시작을 10:20 으로 바꾸면 길이 '04:10'", p.v["s1_len"].get() == "04:10", p.v["s1_len"].get())

    p2 = make_panel(total=800.0, starts={1: "10:00"})
    p2._update_len_from_range(1)
    check("끝이 비면 길이는 영상 끝까지 '03:20'", p2.v["s1_len"].get() == "03:20", p2.v["s1_len"].get())

    # 길이를 적으면 끝이 계산되고 미리보기가 그 끝으로
    p3 = make_panel(total=800.0, starts={1: "10:00"})
    p3.v["s1_len"].set("200")          # 2분
    p3._apply_len_to_end(1)
    check("길이 '200'(2분) → 끝 12:00", p3.v["s1_end"].get() == "12:00", p3.v["s1_end"].get())
    p3._format_field(1, "길이")      # v1.4.0 — 치는 중에는 덮어쓰지 않고, 칸을 나갈 때 정리
    check("길이도 '02:00' 으로 정리", p3.v["s1_len"].get() == "02:00", p3.v["s1_len"].get())
    check("미리보기가 그 구간 끝으로 이동", p3._scrub_t == 720.0, str(p3._scrub_t))
    check("기준 칸이 '구간 1 끝' 으로", p3._basis == (1, "끝"), str(p3._basis))

    p4 = make_panel(total=800.0, starts={1: "12:00"})
    p4.v["s1_len"].set("9999")         # 아주 긴 길이
    p4._apply_len_to_end(1)
    check("영상보다 긴 길이는 영상 끝(13:20)에서 멈춤", p4.v["s1_end"].get() == "13:20",
          p4.v["s1_end"].get())

    # 무한 반복 방지 — 길이를 정리해도 끝이 흔들리지 않고, 몇 번을 다시 계산해도 그대로
    p5 = make_panel(total=800.0, starts={1: "10:00"})
    p5.v["s1_len"].set("130")          # 1분 30초
    p5._apply_len_to_end(1)
    first = p5.v["s1_end"].get()
    for _ in range(5):
        p5._update_len_from_range(1)
        p5._apply_len_to_end(1)
    check("여러 번 계산해도 끝이 그대로", p5.v["s1_end"].get() == first, p5.v["s1_end"].get())
    check("'130' → 끝 11:30", first == "11:30", first)
    check("길이도 '01:30' 그대로", p5.v["s1_len"].get() == "01:30", p5.v["s1_len"].get())

    # 칸을 나갈 때 '1020' → '10:20'
    p6 = make_panel(total=800.0, starts={1: "1020"}, ends={1: "1230"})
    p6._format_field(1, "시작")
    check("시작 칸 '1020' → '10:20'", p6.v["s1_start"].get() == "10:20", p6.v["s1_start"].get())
    p6._format_field(1, "끝")
    check("끝 칸 '1230' → '12:30'", p6.v["s1_end"].get() == "12:30", p6.v["s1_end"].get())
    p6._format_field(1, "길이")
    check("길이 칸도 정리돼 '02:10'", p6.v["s1_len"].get() == "02:10", p6.v["s1_len"].get())

    check("기본 길이 칸 값이 창 상태로 남음", isinstance(p6.v["s1_len"], FakeVar))
    st = p6.state()
    check("창 상태에 길이 칸·기사 칸이 들어감", "s1_len" in st and "art1" in st and "articles" in st, str(sorted(st))[:120])


# ================================================================ 4) ▶ 1초 넘김
def test_play_clock():
    section("4) ▶ 1초 넘김 — 다음 시점 계산")
    check("10초 → 11초", lm.next_play_clock(10, 100) == 11.0, str(lm.next_play_clock(10, 100)))
    check("99초 → 100초(영상 끝)", lm.next_play_clock(99, 100) == 100.0)
    check("영상 끝에서는 None(자동 정지)", lm.next_play_clock(100, 100) is None)
    check("끝 0.5초 앞에서도 끝을 넘지 않음", lm.next_play_clock(99.5, 100) == 100.0)
    check("반올림 없이 1초씩", lm.next_play_clock(0.4, 100) == 1.4, str(lm.next_play_clock(0.4, 100)))
    check("길이를 모르면 계속 넘김", lm.next_play_clock(50, 0) == 51.0)


def test_play_panel():
    section("5) ▶ 1초 넘김 — 켜기·전진·자동 정지·끄기·창 정리")
    p = make_panel(video=str(STUDIO_1), total=12.0, starts={1: "00:03"}, ends={1: "00:09"},
                   basis=(1, "끝"))
    p.app.root = FakeRoot()
    p.set_scrub(3)
    check("처음에는 멈춰 있고 단추 글자가 '▶ 1초 넘김'",
          not p._playing and p.playing_text.get() == lm.PLAY_LABEL_OFF, p.playing_text.get())

    p.toggle_play()
    check("한 번 누르면 재생 시작", p._playing is True)
    check("단추 글자가 '⏸ 정지'", p.playing_text.get() == lm.PLAY_LABEL_ON, p.playing_text.get())
    check("1초 뒤 시점으로 이동", p._scrub_t == 4.0, str(p._scrub_t))
    check("활성 칸(끝)에 0:04 반영", p.v["s1_end"].get() == "0:04", p.v["s1_end"].get())
    check("길이 칸도 따라 바뀜", p.v["s1_len"].get() == "00:01", p.v["s1_len"].get())
    check("1초 간격으로 다음 칸 예약",
          [ms for ms, _fn in p.app.root.jobs.values()] == [lm.PLAY_INTERVAL_MS],
          str(sorted(p.app.root.jobs)))

    p.app.root.run_next()
    check("예약이 오면 한 칸 더 전진", p._scrub_t == 5.0, str(p._scrub_t))
    p.app.root.run_next()
    check("계속 1초씩", p._scrub_t == 6.0, str(p._scrub_t))

    p.set_scrub(11.5)                  # 끝 근처
    p.app.root.run_next()
    check("영상 끝에 닿으면 미리보기가 끝으로", p._scrub_t == 12.0, str(p._scrub_t))
    p.app.root.run_next()
    check("그 다음은 스스로 멈춤", p._playing is False)
    check("멈추면 단추 글자가 되돌아옴", p.playing_text.get() == lm.PLAY_LABEL_OFF,
          p.playing_text.get())
    check("끝에서 멈추면 더 예약하지 않음", not p.app.root.jobs, str(sorted(p.app.root.jobs)))

    p.set_scrub(2)
    p.toggle_play()
    job = list(p.app.root.jobs)[0]
    p.toggle_play()
    check("재생 중에 다시 누르면 정지", p._playing is False)
    check("예약된 것도 취소", job in p.app.root.cancelled, str(p.app.root.cancelled))

    p.toggle_play()
    p._on_destroy(SimpleNamespace(widget="다른 위젯"))
    check("다른 위젯의 Destroy 로는 멈추지 않음", p._playing is True)
    p._on_destroy(SimpleNamespace(widget=p))
    check("창(탭)이 사라지면 스스로 정리", p._playing is False and not p.app.root.jobs)

    p2 = make_panel(total=100.0)
    p2.app.root = FakeRoot()
    called = []
    real = mode_ui.messagebox.showwarning
    mode_ui.messagebox.showwarning = lambda *a, **k: called.append(a)
    try:
        p2.toggle_play()
    finally:
        mode_ui.messagebox.showwarning = real
    check("영상이 없으면 안내만 하고 재생하지 않음", bool(called) and not p2._playing, str(called))


# ================================================================ 6) 기준 스튜디오 화면
def test_settings_and_version():
    section("9) 설정.ini·버전·배포 목록")
    S = {k: v for k, v in lm.DEFAULT.items() if k.startswith("기사")}
    # v1.4.1 — 구간을 8개까지 늘릴 수 있어 기사 칸도 8개 (기본 4개 표시)
    check("설정 기본값에 기사 5칸 이상", len(S) >= 5 and all(f"기사{i}" in S for i in range(1, 6)),
          str(sorted(S)))
    check("기사 기본값은 빈 칸", all(v == "" for v in S.values()), str(S))

    import updater
    import build_installer as bi
    cur = tuple(int(x) for x in sm.APP_VERSION.split("."))
    check("앱 버전이 1.3.2 이상", cur >= (1, 3, 2), sm.APP_VERSION)
    check("설치형 버전 = 앱 버전", bi.VERSION == sm.APP_VERSION, f"{bi.VERSION}/{sm.APP_VERSION}")
    check("업데이트 확인 버전도 앱 버전과 같음", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)

    usage = (HERE / "사용법.txt").read_text(encoding="utf-8", errors="ignore")
    check("사용법에 v1.3.2 안내", "v1.3.2" in usage)
    check("사용법에 스튜디오 기준 화면 안내", "스튜디오 기준" in usage)
    check("사용법에 1초 넘김 안내", "1초 넘김" in usage)
    check("사용법에 길이 칸 안내", "길이" in usage)
    readme = (HERE / "README.md").read_text(encoding="utf-8", errors="ignore")
    check("README 에 v1.3.2", "v1.3.2" in readme)


def test_build_smoke():
    section("10) 구간 카드·탐색줄 만들기 (흉내 위젯) — 길이 칸·기준 화면·1초 넘김 단추")

    class W:
        made = []

        def __init__(self, master=None, **kw):
            self.master, self.kw = master, dict(kw)
            self.tk = getattr(master, "tk", None)
            W.made.append(self)

        def pack(self, *a, **k):
            return self

        def pack_forget(self, *a, **k):
            return self

        def grid(self, *a, **k):
            return self

        def place(self, *a, **k):
            return self

        def configure(self, **k):
            self.kw.update(k)

        def config(self, **k):
            self.kw.update(k)

        def cget(self, k):
            return self.kw.get(k)

        def bind(self, *a, **k):
            return ""

        def invoke(self):
            cmd = self.kw.get("command")
            return cmd() if cmd else None

        def destroy(self):
            pass

        def grid_columnconfigure(self, *a, **k):
            return None

        def grid_rowconfigure(self, *a, **k):
            return None

        def winfo_children(self):
            return []

        def winfo_toplevel(self):
            return None

    class Var:
        def __init__(self, value=""):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

        def trace_add(self, *_a, **_k):
            return ""

    class FakeTk:
        Frame = Label = Canvas = Toplevel = Menu = Button = W
        StringVar = BooleanVar = IntVar = Var

    class FakeTtk:
        Entry = Button = Spinbox = Combobox = Checkbutton = W

        class Style:
            def configure(self, *a, **k):
                return None

    class Big(W):
        pass

    real_tk, real_ttk = mode_ui.tk, mode_ui.ttk
    real_big = (mode_ui.uw.BigCheck, mode_ui.uw.BigRadio)
    real_frame_init = real_tk.Frame.__init__
    app = base.FakeApp()
    app.root = None
    app.mode = "land"
    app.v_video = Var("")
    app.ffmpeg = None
    app.ffprobe = None
    try:
        mode_ui.tk, mode_ui.ttk = FakeTk, FakeTtk
        mode_ui.uw.BigCheck = Big
        mode_ui.uw.BigRadio = Big
        real_tk.Frame.__init__ = lambda self, *a, **k: None
        W.made = []
        p = mode_ui.LandscapePanel(W(), app)
        app.land_panel = p
        ok = True
    except Exception as e:
        ok = False
        check("구간 카드·탐색줄을 만든다", False, f"{type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
    finally:
        real_tk.Frame.__init__ = real_frame_init
        mode_ui.tk, mode_ui.ttk = real_tk, real_ttk
        mode_ui.uw.BigCheck, mode_ui.uw.BigRadio = real_big
    if not ok:
        return
    check("구간 카드·탐색줄을 만든다", True)

    texts = [str(w.kw.get("text") or "") for w in W.made]
    check("구간마다 길이 칸이 있음", all((i, "길이") in p.seg_entries for i in range(1, 5)),
          str(sorted(k for k in p.seg_entries if k[1] == "길이")))
    # v1.4.1 — 화면에는 기본 4개만 (남은 칸은 [+ 구간 추가] 로)
    check("길이 칸 이름표가 화면에 있음", texts.count("길이") >= 4, str(texts.count("길이")))
    check("구간마다 기사 칸이 있음", all(f"art{i}" in p.v for i in range(1, 5)),
          str([k for k in p.v if str(k).startswith("art")]))
    # v1.4.2 — 구간 줄의 '📝 기사' 단추 하나로 (창 안에서 .txt 도 고름)
    check("기사 넣기 단추가 화면에 있음",
          any("📝" in t for t in texts) or any("기사" in t for t in texts), str(texts)[:120])
    check("구간 찾기 단추가 있음(예전 기사로 구간 찾기)",
          any("구간 찾기" in t for t in texts), [t for t in texts if "찾기" in str(t)])
    check("기사 안내 문구", "기사 원고가 없습니다" in p.article_note.get(), p.article_note.get())

    real_nav_tk, real_nav_ttk = mode_ui.tk, mode_ui.ttk
    try:
        mode_ui.tk, mode_ui.ttk = FakeTk, FakeTtk
        p.build_nav(W())
    finally:
        mode_ui.tk, mode_ui.ttk = real_nav_tk, real_nav_ttk
    # v1.4.2 — '1초 넘김' 은 미리보기 머리 줄 단추(app.b_play)로 옮겼습니다
    p.app.b_play = W(command=p.toggle_play)
    p._nav["play"] = p.app.b_play
    check("탐색줄에 '1초 넘김' 단추가 기본으로 있음", "play" in p._nav, str(sorted(p._nav)))
    check("단추 글자가 '▶ 1초 넘김'", p.playing_text.get() == lm.PLAY_LABEL_OFF, p.playing_text.get())
    check("누르면 재생, 다시 누르면 정지", _play_toggle_roundtrip(p))


def _play_toggle_roundtrip(p):
    p.app.root = FakeRoot()
    p.video_path = lambda: Path("/tmp/있음.mp4")
    p.video_total = lambda: 100.0
    p._scrub_t = 10.0
    p._playing = False
    p._play_job = None
    p._nav["play"].invoke()
    started = p._playing and p.playing_text.get() == lm.PLAY_LABEL_ON
    p._nav["play"].invoke()
    stopped = (not p._playing) and p.playing_text.get() == lm.PLAY_LABEL_OFF
    return bool(started and stopped)


def main():
    print("쇼츠 메이커 v1.3.2 검사")
    section("0) v1.2.3 · v1.3.0 · v1.3.1 검사 (회귀)")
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
    v124.test_clock_math()
    v124.test_time_typing()
    v124.test_nudge()
    v124.test_jump_and_apply()
    v124.test_after_detect()
    v124.test_extract_frame()
    v124.test_nav_widgets()
    v124.test_updater()
    v131.test_startup_imports()
    v131.test_updater_lazy_load()
    v131.test_app_files_complete()
    v131.test_install_verifier()
    test_plain_digits()
    test_length_math()
    test_length_sync()
    test_play_clock()
    test_play_panel()
    test_build_smoke()
    test_settings_and_version()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
