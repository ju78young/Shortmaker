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
    p.studio_text = FakeVar("")
    for n in range(1, lm.STUDIO_SLOTS + 1):
        p.v[f"stu{n}"] = FakeVar("")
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
    check("창 상태에 길이 칸이 들어감", "s1_len" in st and "stu1" in st, str(sorted(st))[:120])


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
def test_studio_reference():
    section("6) 기준 스튜디오 화면 — 진짜 스튜디오 / 파란 그래픽 / 리포트 분리")
    if not _have_images():
        check("검사용 사진 6장이 있음", False, str(IMAGES))
        return
    refs = lm.load_studio_refs([STUDIO_1])
    check("기준 화면 1장을 읽음", len(refs) == 1, str(len(refs)))

    def judge(path, ref=None):
        ok, dist, how = lm.is_studio_screen(_img(path), refs if ref is None else ref)
        return ok, round(float(dist), 2)

    ok, d = judge(STUDIO_1)
    check("등록한 스튜디오 화면 → 스튜디오", ok and d < 2, f"{ok}/{d}")
    ok, d = judge(STUDIO_2)
    check("같은 스튜디오(다른 앵커)도 스튜디오", ok and d <= lm.STUDIO_MAE, f"{ok}/{d}")
    ok, d = judge(HEADLINE)
    check("주요단신 파란 그래픽 → 스튜디오 아님", not ok and d > lm.STUDIO_MAE, f"{ok}/{d}")
    for name, path in (("리포트1", REPORT_1), ("리포트2", REPORT_2), ("리포트3", REPORT_3)):
        ok, d = judge(path)
        check(f"{name} 그림 배경 → 스튜디오 아님", not ok and d > 40, f"{ok}/{d}")

    # 예전(파랑 비율만) 방식은 주요단신을 스튜디오로 오인 — 기준 화면 비교가 고친다
    old_ok, ratio, _ = lm.is_studio_screen(_img(HEADLINE), None)
    check("예전 방식은 주요단신을 스튜디오로 오인", old_ok and ratio > 0.6, f"{old_ok}/{ratio:.2f}")
    check("기준 화면 비교는 같은 화면을 스튜디오로 보지 않음", not judge(HEADLINE)[0])

    # 기준을 두 장 등록하면 주요단신은 '스튜디오 계열' 로, 리포트는 그대로 걸러짐
    refs2 = lm.load_studio_refs([STUDIO_1, HEADLINE])
    ok, d, _ = lm.is_studio_screen(_img(HEADLINE), refs2)
    check("주요단신 기준을 함께 등록하면 주요단신도 스튜디오 계열", ok and d <= lm.STUDIO_MAE,
          f"{ok}/{d}")
    ok, d, _ = lm.is_studio_screen(_img(REPORT_2), refs2)
    check("그래도 리포트 화면은 여전히 걸러짐", not ok and d > 40, f"{ok}/{d}")

    # 기준이 없으면 예전처럼 파랑 비율로 (폴백)
    ok, ratio, how = lm.is_studio_screen(_img(STUDIO_1), None)
    check("기준이 없으면 파랑 비율로 판단(폴백)", ok and how == "파랑", f"{ok}/{how}")
    ok, ratio, how = lm.is_studio_screen(_img(REPORT_3), None)
    check("폴백에서도 리포트는 스튜디오 아님", not ok and ratio < 0.35, f"{ok}/{ratio:.2f}")

    # 파란 하늘 사진(가짜) — 파랑 비율은 높지만 기준 화면과 색 배치가 다름
    import numpy as np
    sky = np.zeros((90, 160, 3), dtype=np.uint8)
    for y in range(90):
        t = y / 89.0
        sky[y, :, 0] = int(70 + 60 * t)
        sky[y, :, 1] = int(140 + 50 * t)
        sky[y, :, 2] = 245
    sky[18:32, 56:88] = 250                       # 흰 구름 — 좌·우 모서리 밖 가운데
    old_ok, ratio, _ = lm.is_studio_screen(sky, None)
    ok, d, _ = lm.is_studio_screen(sky, refs)
    check("파란 하늘은 예전 방식이면 스튜디오로 오인", old_ok, f"{old_ok}/{ratio:.2f}")
    check("기준 화면 비교는 파란 하늘을 스튜디오로 보지 않음", not ok and d > lm.STUDIO_MAE,
          f"{ok}/{d:.1f}")

    # 서명은 몇십 개 숫자 — 느려지지 않게 작게
    sig = lm.studio_signature(_img(STUDIO_1))
    check("서명은 좌·우 두 곳", len(sig) == 2, str(len(sig)))
    check("서명 한 곳은 16×16×3", sig[0].shape == (16, 16, 3), str(sig[0].shape))
    check("같은 사진끼리 차이 0", lm.signature_distance(sig, sig) == 0.0)
    check("없는 파일은 조용히 건너뜀", lm.load_studio_refs(["/no/such.png"]) == [])

    # 설정.ini 저장·읽기
    old = sm.설정파일
    with tempfile.TemporaryDirectory(prefix="studio_") as td:
        sm.설정파일 = Path(td) / "설정.ini"
        lm._LAND_CACHE.clear()
        sm.invalidate_settings_cache()
        try:
            S = lm.load_land_settings()
            check("기본 설정에 기준 화면 칸 4개", all(f"스튜디오기준{n}" in S for n in range(1, 5)),
                  str([k for k in S if k.startswith("스튜디오")]))
            lm.save_land_settings(dict(S, 스튜디오기준1=str(STUDIO_1), 스튜디오기준2=str(STUDIO_2)))
            S2 = lm.load_land_settings()
            check("설정.ini 에 기준 화면이 남음", S2["스튜디오기준1"] == str(STUDIO_1),
                  S2["스튜디오기준1"])
        finally:
            sm.설정파일 = old
            lm._LAND_CACHE.clear()
            sm.invalidate_settings_cache()


def test_studio_detect_video():
    section("7) 진짜 영상에서 — 기준 화면 비교로 구간 나누기")
    if not _have_images() or not FFMPEG:
        check("ffmpeg 와 사진이 있어 건너뜀", True, f"ffmpeg={FFMPEG}")
        return
    with tempfile.TemporaryDirectory(prefix="studio_vid_") as td:
        td = Path(td)
        vid = td / "mix.mp4"
        # 스튜디오(4초) → 리포트1(4초) → 스튜디오(4초) → 리포트2(4초)
        seq = [STUDIO_1, REPORT_1, STUDIO_2, REPORT_2]
        args = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        for p in seq:
            args += ["-loop", "1", "-t", "4", "-i", str(p)]
        filt = "".join(f"[{i}:v]scale=320:180,setsar=1,fps=5[v{i}];" for i in range(len(seq)))
        filt += "".join(f"[v{i}]" for i in range(len(seq))) + f"concat=n={len(seq)}:v=1:a=0[out]"
        args += ["-filter_complex", filt, "-map", "[out]", "-c:v", "libx264", "-preset", "ultrafast",
                 "-pix_fmt", "yuv420p", str(vid)]
        r = subprocess.run(args, capture_output=True, text=True)
        if r.returncode != 0:
            check("검사용 영상을 만듦", False, (r.stderr or "")[-200:])
            return
        check("검사용 영상을 만듦", vid.is_file() and vid.stat().st_size > 0)

        refs = lm.load_studio_refs([STUDIO_1])
        segs = lm.detect_non_blue_segments(FFMPEG, vid, ffprobe=FFPROBE,
                                           min_duration=2.0, two_stage=False,
                                           studio_refs=refs, mae_thr=lm.STUDIO_MAE)
        check("그림 배경 구간 2개를 찾음", len(segs) == 2, str([(s['start'], s['end']) for s in segs]))
        if len(segs) == 2:
            a, b = segs
            check("첫 구간은 4~8초(리포트1)", 3.0 <= a["start"] <= 5.0 and 7.0 <= a["end"] <= 9.0,
                  f"{a['start']}~{a['end']}")
            check("둘째 구간은 12~16초(리포트2)",
                  11.0 <= b["start"] <= 13.0 and 15.0 <= b["end"] <= 16.1,
                  f"{b['start']}~{b['end']}")
            check("찾은 구간에 기준과의 차이가 함께 남음", all("mae" in s for s in segs),
                  str([s.get("mae") for s in segs]))

        # 기준을 안 주면 예전 파랑 방식 — 이 영상은 사진이라 파랑이 없어 4개가 다 잡힘
        segs_old = lm.detect_non_blue_segments(FFMPEG, vid, ffprobe=FFPROBE,
                                               min_duration=2.0, two_stage=False)
        check("기준이 없으면 예전처럼 파랑 비율로 찾음", len(segs_old) >= 1,
              str(len(segs_old)))


def test_studio_ui():
    section("8) 기준 화면 단추 — 지금 화면 등록·고르기·지우기 (흉내 위젯)")
    p = make_panel(video=str(STUDIO_1), total=10.0)
    logs = p.app.logs
    check("기준이 없으면 빈 목록", p.studio_refs() == [])
    p.refresh_studio_text()
    check("등록 전 안내 문구는 '기준 없음'", "기준 없음" in p.studio_text.get(),
          p.studio_text.get())

    old_q = mode_ui.messagebox.showinfo
    old_cfg = sm.설정파일
    tmpdir = tempfile.mkdtemp(prefix="studio_ui_")
    sm.설정파일 = Path(tmpdir) / "설정.ini"
    lm._LAND_CACHE.clear()
    sm.invalidate_settings_cache()
    mode_ui.messagebox.showinfo = lambda *a, **k: logs.append("info")
    try:
        added = [p._add_studio_ref(str(f)) for f in
                 (STUDIO_1, STUDIO_1, STUDIO_2, HEADLINE, REPORT_1, REPORT_2)]
    finally:
        mode_ui.messagebox.showinfo = old_q
    check("같은 파일은 두 번 넣지 않음", added[1] is True and len(p.studio_refs()) == 4,
          str(added))
    check("자리가 4장까지", added[-1] is False and bool(logs), str(added))
    check("등록한 장수가 안내 문구에", "기준 4장" in p.studio_text.get(), p.studio_text.get())
    p.clear_studio_refs()
    check("지우면 다시 빈 목록", p.studio_refs() == [])
    check("지운 뒤 안내 문구", "기준 없음" in p.studio_text.get(), p.studio_text.get())
    sm.설정파일 = old_cfg
    lm._LAND_CACHE.clear()
    sm.invalidate_settings_cache()


# ================================================================ 9) 설정·버전
def test_settings_and_version():
    section("9) 설정.ini·버전·배포 목록")
    S = {k: v for k, v in lm.DEFAULT.items() if k.startswith("스튜디오")}
    check("설정 기본값에 기준 화면 4칸", len(S) == lm.STUDIO_SLOTS, str(sorted(S)))
    check("기준 화면 기본값은 빈 칸", all(v == "" for v in S.values()), str(S))
    check("임계값은 18~20 사이(실측으로 고른 값)", 18.0 <= lm.STUDIO_MAE <= 20.0, str(lm.STUDIO_MAE))
    check("기준 비교에 쓰는 ROI 는 좌·우 위 모서리", lm.STUDIO_ROIS == (lm.BLUE_ROI_LEFT, lm.BLUE_ROI_RIGHT),
          str(lm.STUDIO_ROIS))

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
        Frame = Label = Canvas = Toplevel = Menu = W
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
    check("길이 칸 이름표가 화면에 있음", texts.count("길이") >= lm.SEGMENTS, str(texts.count("길이")))
    check("스튜디오 기준 화면 등록 단추 3개",
          all(k in p.studio_buttons for k in ("now", "file", "clear")), str(sorted(p.studio_buttons)))
    check("기준 화면 등록 안내 문구", "기준 없음" in p.studio_text.get(), p.studio_text.get())
    check("자동 찾기 단추도 그대로", any("자동 찾기" in t for t in texts))

    real_nav_tk, real_nav_ttk = mode_ui.tk, mode_ui.ttk
    try:
        mode_ui.tk, mode_ui.ttk = FakeTk, FakeTtk
        p.build_nav(W())
    finally:
        mode_ui.tk, mode_ui.ttk = real_nav_tk, real_nav_ttk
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
    prev.test_blue_roi()
    prev.test_min_segment()
    prev.test_reporter_marks()
    prev.test_refine()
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
    v124.test_two_stage_structure()
    v124.test_speech_windows()
    v124.test_default_graphic_only()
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
    test_studio_reference()
    test_studio_detect_video()
    test_studio_ui()
    test_build_smoke()
    test_settings_and_version()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
