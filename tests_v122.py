# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.2.2 검사 — 화면(창)을 띄우지 않고 돌아갑니다

  쓰는 법:  python3 tests_v122.py

  확인하는 것
    1) 설정 읽기 — 기본 설정 파서 재사용·설정.ini 캐시 (빠르고, 파일이 바뀌면 다시 읽음)
    2) ffprobe/ffmpeg 호출 줄이기 — 그림 크기는 Pillow 로, 영상 길이·크기는 캐시
    3) 썸네일 17종 전수 — 빈 사진 / 1x1 / 아주 넓은 사진 / 깨진 사진 / 긴 제목 / 로고 2개
    4) 분할화면 — 제목만 적었을 때 같은 글이 두 번 그려지지 않는지(오른쪽 절반 픽셀 비교)
    5) 16:9 탭 유튜브 링크 — 원본 영상으로 잡히는지(핸들러·라우팅·상태)
    6) 썸네일 미리보기 — 화면 스레드가 아니라 백그라운드 스레드에서 그리는지
    7) 화면 갱신 큐 상한·기록 창 줄 수 상한
    8) 모델(AI 배경) — 설치 전에는 안내만 하고 실패하지 않는지
"""
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import thumbnail_maker as tm       # noqa: E402
import mode_ui                     # noqa: E402


import importlib.machinery  # noqa: E402
import importlib.util       # noqa: E402


def load_app_module():
    """ShortsMaker.pyw(창 프로그램)를 모듈처럼 읽어 옵니다 — 창은 띄우지 않습니다"""
    name = "shorts_app"
    loader = importlib.machinery.SourceFileLoader(name, str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


mode_ui_shorts = load_app_module()

OK, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        OK.append(name)
        print("  OK  " + name)
    else:
        FAIL.append((name, detail))
        print("  NG  " + name + (f"   [{detail}]" if detail else ""))


def section(title):
    print()
    print("■ " + title)


# ---------------------------------------------------------------- 도움말
class FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def trace_add(self, *_a, **_k):
        return ""


class FakeApp:
    def __init__(self, **kw):
        self.logs = []
        self.q = queue.Queue()
        self.thumb_file = ""
        self.fonts = {}
        self.ffmpeg = None
        self.ffprobe = None
        self.land_panel = None
        self.thumb_panel = None
        self.dl_running = False
        self.dl_target = "shorts"
        self.busy = False
        self.saved = 0
        self.preview_calls = 0
        for k, v in kw.items():
            setattr(self, k, v)

    def log(self, line):
        self.logs.append(line)

    def schedule_preview(self, force=False):
        self.preview_calls += 1

    def save_state(self):
        self.saved += 1

    def set_busy(self, *_a):
        pass


def font_path():
    for p in sorted((HERE / "글꼴").glob("*.ttf")) + sorted((HERE / "글꼴").glob("*.otf")):
        return str(p)
    return None


def make_image(path, size=(800, 600), color=(70, 100, 150)):
    from PIL import Image
    Image.new("RGB", size, color).save(path)
    return str(path)


# ================================================================ 1) 설정 읽기
def test_settings():
    section("1) 설정 읽기 — 파서 재사용·캐시")
    S1 = sm.load_settings()
    S2 = sm.load_settings()
    check("같은 설정.ini 는 같은 결과", S1 == S2)
    check("기본 설정 파서는 하나만", sm.default_cp() is sm.default_cp())

    t = time.perf_counter()
    for _ in range(100):
        sm.load_settings()
    avg = (time.perf_counter() - t) / 100 * 1000
    check(f"load_settings 한 번에 {avg:.2f}ms (예전 약 19ms)", avg < 5.0, f"{avg:.2f}ms")

    t = time.perf_counter()
    for _ in range(100):
        lm.load_land_settings()
    avg2 = (time.perf_counter() - t) / 100 * 1000
    check(f"load_land_settings 한 번에 {avg2:.2f}ms", avg2 < 5.0, f"{avg2:.2f}ms")

    with tempfile.TemporaryDirectory(prefix="set_") as td:
        p = Path(td) / "설정.ini"
        p.write_text(sm.DEFAULT_INI, encoding="utf-8")
        old = sm.설정파일
        sm.설정파일 = p
        try:
            sm.invalidate_settings_cache()
            lm._LAND_CACHE.clear()
            a = sm.load_settings()["글자크기"]
            txt = p.read_text(encoding="utf-8").replace("글자크기 = 56", "글자크기 = 74")
            p.write_text(txt, encoding="utf-8")
            b = sm.load_settings()["글자크기"]
            check("설정.ini 가 바뀌면 다시 읽음", a != b and b == 74, f"{a} → {b}")
            s = lm.load_land_settings()
            lm.save_land_settings(dict(s, 유튜브설명="캐시검사"))
            check("가로영상 설정 저장 뒤 다시 읽음",
                  lm.load_land_settings()["유튜브설명"] == "캐시검사")
        finally:
            sm.설정파일 = old
            sm.invalidate_settings_cache()
            lm._LAND_CACHE.clear()


# ================================================================ 2) ffprobe 줄이기
def test_probe_cache():
    section("2) ffprobe·ffmpeg 호출 줄이기")
    calls = {"n": 0}
    real = sm.subprocess.run

    def counting(*a, **kw):
        calls["n"] += 1
        return real(*a, **kw)

    with tempfile.TemporaryDirectory(prefix="probe_") as td:
        img = make_image(Path(td) / "a.png", (640, 480))
        calls["n"] = 0
        sm.subprocess.run = counting
        try:
            size = sm.probe_size("ffprobe", img)
        finally:
            sm.subprocess.run = real
        check("그림 크기는 ffprobe 없이 Pillow 로", size == (640, 480) and calls["n"] == 0,
              f"{size} · 호출 {calls['n']}")

        # 영상 길이 — 같은 파일이면 두 번째는 외부 프로그램을 부르지 않는다
        vid = Path(td) / "v.mp4"
        vid.write_bytes(b"\x00" * 32)
        stub = {"n": 0}

        class _R:
            stdout = "12.5\n"
            stderr = b""
            returncode = 0

        def fake_run(*a, **kw):
            stub["n"] += 1
            return _R()
        real_run = sm.subprocess.run
        sm.subprocess.run = fake_run
        try:
            d1 = sm.video_duration("ffprobe", vid)
            d2 = sm.video_duration("ffprobe", vid)
        finally:
            sm.subprocess.run = real_run
        check("영상 길이는 한 번만 ffprobe", d1 == 12.5 and d2 == 12.5 and stub["n"] == 1,
              f"{d1}/{d2} · 호출 {stub['n']}")

        # 크기 캐시도 같은 파일이면 두 번 묻지 않는다
        vid2 = Path(td) / "w.mp4"
        vid2.write_bytes(b"\x01" * 32)
        stub["n"] = 0

        class _R2:
            stdout = "1920x1080\n"

        def fake_run2(*a, **kw):
            stub["n"] += 1
            return _R2()
        sm.subprocess.run = fake_run2
        try:
            s1 = sm.probe_size("ffprobe", vid2)
            s2 = sm.probe_size("ffprobe", vid2)
        finally:
            sm.subprocess.run = real_run
        check("영상 크기도 한 번만 ffprobe", s1 == (1920, 1080) and s2 == s1 and stub["n"] == 1,
              f"{s1}/{s2} · 호출 {stub['n']}")


# ================================================================ 3) 썸네일 전수
def test_templates():
    section("3) 썸네일 17종 전수 (빈 사진·작은 사진·긴 제목·로고)")
    fp = font_path()
    long_title = "아주 긴 제목 " * 30
    with tempfile.TemporaryDirectory(prefix="thumb_") as td:
        td = Path(td)
        tiny = make_image(td / "tiny.png", (1, 1))
        wide = make_image(td / "wide.png", (4000, 100))
        normal = make_image(td / "normal.png", (1280, 720))
        broken = td / "broken.png"
        broken.write_bytes(b"not an image")
        logo1 = make_image(td / "l1.png", (300, 80), (255, 255, 255))
        logo2 = make_image(td / "l2.png", (120, 120), (0, 0, 0))
        logos = [{"on": True, "path": logo1, "scale": 100, "pos": "우상단", "dx": 0, "dy": 0},
                 {"on": True, "path": logo2, "scale": 100, "pos": "좌하단", "dx": 0, "dy": 0}]

        cases = [("빈 사진", None, ""), ("1x1 사진", tiny, "짧은 제목"),
                 ("아주 넓은 사진", wide, "제목"), ("깨진 사진", str(broken), "제목"),
                 ("정상 사진", normal, "정상 제목"), ("긴 제목", normal, long_title),
                 ("제목 없음", normal, "")]
        bad = []
        for tid in tm.TEMPLATE_IDS:
            for label, img, title in cases:
                out = td / f"{tid}_{abs(hash((label, title)))}.png"
                try:
                    p = tm.render(tid, img, title=title, subtitle="", badge="속보",
                                  accent=tm.template_accent(tid), font_path=fp, out=out,
                                  logos=logos)
                    from PIL import Image
                    with Image.open(p) as im:
                        if im.size != (1280, 720):
                            bad.append(f"{tid}/{label} 크기 {im.size}")
                except Exception as e:
                    bad.append(f"{tid}/{label}: {e}")
        check(f"17종 × 7가지 경우 = {len(tm.TEMPLATE_IDS) * len(cases)}장 모두 정상",
              not bad, " / ".join(bad[:3]))

        # 작은 미리보기 크기에서도 깨지지 않는지
        bad2 = []
        for tid in tm.TEMPLATE_IDS:
            for size in ((320, 180), (180, 101), (64, 36)):
                try:
                    tm.render(tid, normal, title="제목", subtitle="부제", badge="속보",
                              accent=tm.template_accent(tid), font_path=fp,
                              out=td / f"{tid}_{size[0]}.png", size=size)
                except Exception as e:
                    bad2.append(f"{tid}/{size}: {e}")
        check("작은 미리보기 크기(320·180·64)도 정상", not bad2, " / ".join(bad2[:3]))

        check("글꼴 없이도 그려짐",
              bool(tm.render("news_breaking", None, title="제목", out=td / "nofont.png",
                             font_path=None)))


# ================================================================ 4) 분할화면
def test_split():
    section("4) 분할화면 — 같은 글이 두 번 나오지 않는지")
    check("제목만 → 오른쪽 글 없음", tm.split_screen_texts("제목", "") == ("제목", ""))
    check("부제만 → 왼쪽 글 없음", tm.split_screen_texts("", "부제") == ("", "부제"))
    check("둘 다 → 각각", tm.split_screen_texts("제목", "부제") == ("제목", "부제"))

    fp = font_path()
    with tempfile.TemporaryDirectory(prefix="split_") as td:
        td = Path(td)
        img = make_image(td / "p.png", (1280, 720))
        a = tm.render("two_split", img, title="제목 하나만", subtitle="", badge="",
                      accent=tm.template_accent("two_split"), font_path=fp, out=td / "a.png")
        b = tm.render("two_split", img, title="", subtitle="", badge="",
                      accent=tm.template_accent("two_split"), font_path=fp, out=td / "b.png")
        from PIL import Image, ImageChops
        with Image.open(a) as ia, Image.open(b) as ib:
            ia = ia.convert("RGB")
            ib = ib.convert("RGB")
            w, h = ia.size
            right_a = ia.crop((w // 2, 0, w, h))
            right_b = ib.crop((w // 2, 0, w, h))
            box = ImageChops.difference(right_a, right_b).getbbox()
        check("제목만 적으면 오른쪽 절반은 그대로(글이 안 그려짐)", box is None, str(box))

        # 부제를 적으면 오른쪽이 달라져야 한다
        c = tm.render("two_split", img, title="제목 하나만", subtitle="부제는 여기",
                      accent=tm.template_accent("two_split"), font_path=fp, out=td / "c.png")
        with Image.open(c) as ic, Image.open(b) as ib:
            right_c = ic.convert("RGB").crop((w // 2, 0, w, h))
            right_b = ib.convert("RGB").crop((w // 2, 0, w, h))
            box2 = ImageChops.difference(right_c, right_b).getbbox()
        check("부제를 적으면 오른쪽에 그려짐", box2 is not None)

        # 대각선 분할도 제목/부제를 따로 쓴다
        d = tm.render("split_diag", img, title="왼쪽 제목", subtitle="", badge="",
                      accent="FF2B2B", font_path=fp, out=td / "d.png")
        check("대각선 분할 — 제목만으로 정상", Path(d).is_file())

    # 강조색이 실제로 반영되는지 (민트형·핫이슈형)
    with tempfile.TemporaryDirectory(prefix="acc_") as td:
        td = Path(td)
        from PIL import Image, ImageChops
        p1 = tm.render("news_mint_2line", None,
                       title="아주 긴 제목이 두 줄로 나뉘어 표시되는지 보는 검사입니다 정말로",
                       subtitle="", accent="00F0FF", font_path=fp, out=td / "m1.png")
        p2 = tm.render("news_mint_2line", None,
                       title="아주 긴 제목이 두 줄로 나뉘어 표시되는지 보는 검사입니다 정말로",
                       subtitle="", accent="FF6B00", font_path=fp, out=td / "m2.png")
        with Image.open(p1) as i1, Image.open(p2) as i2:
            diff = ImageChops.difference(i1.convert("RGB"), i2.convert("RGB")).getbbox()
        check("민트형도 강조색이 바뀌면 그림이 바뀜", diff is not None)


# ================================================================ 5) 16:9 유튜브
def test_land_youtube():
    section("5) 16:9 탭 유튜브 링크 다운로드")
    calls = {}

    class App(FakeApp):
        def begin_youtube(self, url, target="shorts", focus_widget=None):
            calls["url"], calls["target"] = url, target
            return True

    panel = object.__new__(mode_ui.LandscapePanel)
    panel.app = App()
    panel.v = {"url": FakeVar("https://youtu.be/abcd1234"), "video": FakeVar("")}
    panel.status = FakeVar("")
    panel.dl_text = FakeVar("")

    import tkinter.messagebox as mb
    real_info = mb.showinfo
    shown = []
    mb.showinfo = lambda *a, **k: shown.append(a)
    try:
        mode_ui.LandscapePanel.download_youtube(panel)
    finally:
        mb.showinfo = real_info
    check("16:9 [⬇️ 유튜브 받기] → 16:9 원본 영상으로 받기",
          calls.get("target") == "land" and calls.get("url", "").endswith("abcd1234"), str(calls))

    calls.clear()
    panel.v["url"].set("")
    mb.showinfo = lambda *a, **k: shown.append(a)
    try:
        mode_ui.LandscapePanel.download_youtube(panel)
    finally:
        mb.showinfo = real_info
    check("주소가 비면 안내만 하고 받지 않음", not calls and shown)

    # 받은 영상이 원본 영상으로 잡히는지
    shown2 = []

    class P2(mode_ui.LandscapePanel):
        def show_duration(self):
            shown2.append("dur")

    p2 = object.__new__(P2)
    p2.app = FakeApp()
    p2.v = {"video": FakeVar("")}
    p2.dl_text = FakeVar("")
    p2.status = FakeVar("")
    p2.seg_hint = FakeVar("")
    P2.take_downloaded(p2, "/tmp/받은영상.mp4", "받은 제목")
    check("받은 영상이 16:9 원본 영상으로 들어감",
          p2.v["video"].get().endswith("받은영상.mp4") and shown2 == ["dur"])

    # App.begin_youtube 라우팅
    app = object.__new__(mode_ui_shorts.App)
    app.dl_running = False
    app.logs = []
    app.log = lambda line: app.logs.append(line)
    started = {}
    app._start_yt_download = lambda url: started.update(url=url)
    real_ok, real_avail = sm.youtube_url_ok, sm.ytdlp_available
    sm.youtube_url_ok = lambda u: True
    sm.ytdlp_available = lambda: True
    try:
        r = mode_ui_shorts.App.begin_youtube(app, "https://youtu.be/x", target="land")
    finally:
        sm.youtube_url_ok, sm.ytdlp_available = real_ok, real_avail
    check("begin_youtube(target=land) 가 다운로드를 시작", r is True and started.get("url") ==
          "https://youtu.be/x" and app.dl_target == "land", str(started))

    app2 = object.__new__(mode_ui_shorts.App)
    app2.dl_running = False
    app2.log = lambda line: None
    started2 = {}
    app2._start_yt_download = lambda url: started2.update(url=url)
    real_warn = mode_ui_shorts.messagebox.showwarning
    mode_ui_shorts.messagebox.showwarning = lambda *a, **k: None
    sm.youtube_url_ok = lambda u: False
    try:
        r2 = mode_ui_shorts.App.begin_youtube(app2, "https://example.com/x")
    finally:
        sm.youtube_url_ok = real_ok
        mode_ui_shorts.messagebox.showwarning = real_warn
    check("유튜브 주소가 아니면 받지 않음", r2 is False and not started2)


# ================================================================ 6) 미리보기 스레드
def test_preview_thread():
    section("6) 썸네일 미리보기 — 백그라운드 스레드")
    app = object.__new__(mode_ui_shorts.App)
    app.ready = True
    app.pv_running = False
    app.pv_pending = False
    app.pv_w, app.pv_h = 360, 203
    app.mode = "thumb"
    app.q = queue.Queue()
    app._pv_job = None
    app.update_summary = lambda *a: None
    app._fit_preview_size = lambda: (360, 203)
    app.log = lambda line: None
    app.pv_failed = lambda msg, big: app.q.put(("pv_err_seen", msg))
    snap_calls = []
    thread_names = []

    class Panel:
        def snapshot(self):
            snap_calls.append(1)
            return {"x": 1}

        def render_snapshot(self, snap, out, size):
            thread_names.append(threading.current_thread().name)
            Path(out).write_bytes(b"x")
            return out

    app.thumb_panel = Panel()
    mode_ui_shorts.App.start_preview(app, big=False)
    kinds = []
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            kind, val = app.q.get(timeout=0.5)
        except queue.Empty:
            break
        kinds.append(kind)
        if kind == "pv_done":
            break
    check("미리보기는 다른 스레드에서 그림",
          bool(thread_names) and thread_names[0] != threading.current_thread().name,
          str(thread_names))
    check("미리보기 결과가 화면 큐로 돌아옴", "pv_img" in kinds and "pv_done" in kinds, str(kinds))

    # 썸네일 스냅숏만으로 그리기 (화면 없이)
    with tempfile.TemporaryDirectory(prefix="snap_") as td:
        out = Path(td) / "p.png"
        mode_ui.ThumbnailPanel.render_from(
            {"template": "two_split", "image": "", "cutout": False, "title": "제목",
             "subtitle": "", "badge": "", "accent": "FF2B2B", "font": font_path(),
             "tcol1": "", "tcol2": "", "ocol": "", "owidth": "", "tsize": "100",
             "pip": True, "logos": []}, out)
        from PIL import Image
        with Image.open(out) as im:
            check("스냅숏으로 썸네일 그리기", im.size == (1280, 720), str(im.size))


# ================================================================ 7) 큐·기록 상한
def test_pump_log():
    section("7) 화면 갱신 큐 상한 · 기록 줄 수 상한")
    app = object.__new__(mode_ui_shorts.App)
    app.q = queue.Queue()
    for i in range(100):
        app.q.put(f"줄 {i}")
    logged = []
    app.log = lambda line: logged.append(line)
    after = []
    app.root = type("R", (), {"after": staticmethod(lambda ms, fn: after.append(ms))})()
    mode_ui_shorts.App.pump(app)
    check(f"pump 한 번에 {mode_ui_shorts.App.PUMP_BATCH}개까지만",
          len(logged) == mode_ui_shorts.App.PUMP_BATCH, str(len(logged)))
    check("남은 게 있으면 곧바로 다시 돎", after and after[0] < 100, str(after))

    # 기록 창 줄 수 상한 — Tk Text 를 흉내 내어 검사
    lines = []

    class Text:
        def configure(self, **kw):
            pass

        def insert(self, _idx, text):
            lines.extend(text.rstrip("\n").split("\n"))

        def index(self, _idx):
            return f"{max(1, len(lines))}.0"

        def delete(self, a, b):
            start = int(float(a)) - 1
            end = int(float(b.split(".")[0])) - 1
            del lines[start:end]

        def see(self, _idx):
            pass

    app.logbox = Text()
    app.log = lambda line: mode_ui_shorts.App.log(app, line)
    for i in range(mode_ui_shorts.App.LOG_MAX_LINES + 500):
        app.log(f"기록 {i}")
    check(f"기록 창은 {mode_ui_shorts.App.LOG_MAX_LINES}줄까지만 남김",
          len(lines) <= mode_ui_shorts.App.LOG_MAX_LINES + 1, str(len(lines)))
    check("가장 최근 줄이 남아 있음", lines[-1] == f"기록 {mode_ui_shorts.App.LOG_MAX_LINES + 499}",
          lines[-1] if lines else "")


# ================================================================ 8) 모델·AI 배경
def test_models():
    section("8) 모델(window) · AI 배경")
    check("모델 세 가지 키", tm.MODEL_KEYS == ["rembg", "sdxl", "none"], str(tm.MODEL_KEYS))
    err = None
    real = tm._importable
    tm._importable = lambda mod: False if mod in ("diffusers", "torch") else real(mod)
    try:
        tm.generate_background("비 오는 밤", Path(tempfile.gettempdir()) / "x.png")
    except Exception as e:
        err = e
    finally:
        tm._importable = real
    check("AI 배경 — 설치 전에는 안내 오류(조용히 죽지 않음)",
          isinstance(err, RuntimeError) and "모델" in str(err), str(err))

    # 모델 창 문구·현재 모델 표시
    panel = object.__new__(mode_ui.ThumbnailPanel)
    panel.v = {}
    panel.app = FakeApp()
    label = FakeVar("")
    panel.l_model = type("L", (), {"configure": staticmethod(lambda **kw: label.set(kw.get("text", "")))})()
    real_cfg, real_st = tm.read_model_config, tm.model_status
    tm.read_model_config = lambda base=None: "rembg"
    tm.model_status = lambda: {"rembg": True, "sdxl": False, "none": True, "selected": "rembg"}
    try:
        mode_ui.ThumbnailPanel.refresh_model(panel)
    finally:
        tm.read_model_config, tm.model_status = real_cfg, real_st
    check("모델 카드에 '지금 쓰는 모델' 표시", "지금 쓰는 모델" in label.get(), label.get())

    # 프롬프트가 비면 안내만
    shown = []
    panel.v = {"aiprompt": FakeVar("")}
    import tkinter.messagebox as mb
    real_info = mb.showinfo
    mb.showinfo = lambda *a, **k: shown.append(a)
    try:
        mode_ui.ThumbnailPanel.make_ai_background(panel)
    finally:
        mb.showinfo = real_info
    check("AI 배경 — 프롬프트가 비면 안내", bool(shown))


# ================================================================ 9) 자동차단 아님
def main():
    print("쇼츠 메이커 v1.2.2 검사")
    test_settings()
    test_probe_cache()
    test_templates()
    test_split()
    test_land_youtube()
    test_preview_thread()
    test_pump_log()
    test_models()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
