# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.9 검사 — v2.1.8 정밀 분석에서 찾은 핵심 버그 13건 수정 확인

  쓰는 법:  Xvfb(1440×900 이상) 에서  python3 tests_v219.py
            (화면이 필요한 몇 가지는 DISPLAY 가 없으면 건너뜁니다)

  확인하는 것
    H-1  bootstrap._fetch 의 net_ssl import — NameError 해소(실제 호출 경로)
    H-2  ffplay 포함(설치형·bootstrap·맥 spec) · UI 스레드 sleep(0.4) 제거 ·
         ffplay 없을 때 클립 만들기를 작업 스레드에서 + [⏹ 정지] 취소
    H-3/M-5  작업 스레드에서 Tk 변수·위젯 접근 없음(실제 StrictVar 로 확인)
    M-1  탭 이동·원본 영상 변경 시 미리보기 재생 정리
    M-2  다른 구간 재클릭 때 선행 stop_clip 이 미리보기 되돌림을 예약하지 않음
    M-3  감시 스레드 세대별 Event — 이중 감시 방지
    M-4  처리 표시는 작업이 실제로 시작된 뒤에만 남김 (defer_seen · mark_handled)
    M-6  창 닫기(업데이트 경로 포함) — 자식 프로세스 종료 · 임시폴더 정리
    M-7  edit_bridge 타임아웃 · open_editor 예외 시 ev.set()
    M-8  설정·창설정·토큰 원자적 저장(os.replace) · 캐시 무효화
    M-9  OAuth 로그인·토큰 갱신 타임아웃/취소
    M-10 16:9 자막이 음성엔진(Cohere) 설정을 따름
"""
import inspect
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v218 as prev          # noqa: E402
import tests_v124 as t124          # noqa: E402
import tests_v122 as base122       # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import mode_ui                     # noqa: E402
import bootstrap as bs             # noqa: E402
import build_installer as bi       # noqa: E402
import preview_play as pp          # noqa: E402
import watcher as wt               # noqa: E402
import youtube_uploader as yu      # noqa: E402
import gdrive_copy as gd           # noqa: E402
import live_stt as lstt            # noqa: E402

APP_MOD = base122.mode_ui_shorts


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm219_{name}_"))


class StrictVar(base122.FakeVar):
    """Tk 변수 흉내 — 작업 스레드에서 get() 하면 바로 실패 (H-3/M-5 검사용)"""

    def __init__(self, value="", name=""):
        super().__init__(value)
        self.name = name
        self.get_threads = []

    def get(self):
        self.get_threads.append(threading.current_thread())
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError(f"Tk 변수 '{self.name}' 를 작업 스레드에서 읽었습니다")
        return self.value


# ================================================================ H-1
def test_h1_net_ssl():
    section("1) H-1 — bootstrap._fetch 의 net_ssl import (NameError 해소)")
    src = inspect.getsource(bs)
    check("bootstrap 에 try: import net_ssl 추가", "import net_ssl" in src and "net_ssl = None" in src)
    check("bootstrap.net_ssl 속성 있음", hasattr(bs, "net_ssl"))
    check("저장소 net_ssl 모듈을 불러옴", bs.net_ssl is not None and hasattr(bs.net_ssl, "urlretrieve"))

    d = _tmp("h1")
    out = d / "ffmpeg.zip"
    calls, logs = [], []

    def fake_urlretrieve(url, dest, hook=None):
        calls.append((url, str(dest)))
        Path(dest).write_bytes(b"zip" * 20)
        if hook:
            hook(1, 40, 40)

    old_ssl = bs.net_ssl
    old_url = bs.urllib.request.urlretrieve
    try:
        # ① net_ssl 이 없는 PC (import 실패) — urllib 로 내려받아야 한다
        bs.net_ssl = None
        bs.urllib.request.urlretrieve = fake_urlretrieve
        bs._fetch("https://example.invalid/a.zip", out, logs.append, tag="ffmpeg")
        check("net_ssl=None 이어도 NameError 없이 내려받음", out.exists() and len(calls) == 1, calls)
        check("진행률 콜백 동작", any("ffmpeg 100%" in x for x in logs), logs)
        # ② net_ssl 이 있는 환경 — net_ssl.urlretrieve 를 쓴다
        if old_ssl is not None:
            called = []
            old_ssl_fn = old_ssl.urlretrieve
            try:
                old_ssl.urlretrieve = lambda url, dest, hook=None: (called.append(url),
                                                                    Path(dest).write_bytes(b"z"))
                bs.net_ssl = old_ssl
                bs._fetch("https://example.invalid/b.zip", d / "b.zip", logs.append)
            finally:
                old_ssl.urlretrieve = old_ssl_fn
            check("net_ssl 이 있으면 net_ssl.urlretrieve 사용", called == ["https://example.invalid/b.zip"], called)
    finally:
        bs.net_ssl = old_ssl
        bs.urllib.request.urlretrieve = old_url


# ================================================================ H-2
def test_h2_ffplay():
    section("2) H-2 — ffplay 포함 · UI 스레드 sleep(0.4) 제거 · ffplay 없을 때 비동기 클립")
    check("build_installer.FFMPEG_TOOLS 에 ffplay.exe", bi.FFMPEG_TOOLS ==
          ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe"), bi.FFMPEG_TOOLS)
    bi_src = text_of("build_installer.py")
    check("build_installer — NSIS 종료 대상에 ffplay.exe", "'ffplay.exe'" in bi_src)
    check("build_installer — verify 필수 목록에 bin/ffplay.exe", "bin/ffplay.exe" in bi_src)
    spec = text_of("ShortsMaker-mac.spec")
    check("맥 spec — ffplay 까지 묶도록", 'for tool in ("ffmpeg", "ffprobe", "ffplay")' in spec, "")

    # bootstrap._unzip_tools 가 ffplay.exe 도 푼다
    import zipfile
    d = _tmp("h2")
    z = d / "ffmpeg.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("ffmpeg-9.1-essentials_build/bin/ffmpeg.exe", b"ffmpeg")
        zf.writestr("ffmpeg-9.1-essentials_build/bin/ffprobe.exe", b"ffprobe")
        zf.writestr("ffmpeg-9.1-essentials_build/bin/ffplay.exe", b"ffplay")
        zf.writestr("ffmpeg-9.1-essentials_build/readme.txt", b"doc")
    dest = d / "dest"
    got = bs._unzip_tools(z, dest)
    check("_unzip_tools — ffmpeg·ffprobe·ffplay 셋 다 풂",
          sorted(got) == ["ffmpeg.exe", "ffplay.exe", "ffprobe.exe"], got)
    check("_unzip_tools — ffplay.exe 파일 있음", (dest / "ffplay.exe").is_file())

    # preview_play — UI 스레드 sleep(0.4) 제거
    play_src = inspect.getsource(pp.play)
    check("preview_play.play — time.sleep(0.4) 없음", "time.sleep(0.4)" not in play_src, "")
    check("preview_play 전체에 sleep(0.4) 없음", "time.sleep(0.4)" not in text_of("preview_play.py"), "")
    check("preview_play.play — clip_fallback 인자", "clip_fallback=True" in play_src, "")
    check("make_clip — cancel 인자", "cancel=None" in inspect.getsource(pp.make_clip), "")
    check("preview_play.stop_all 있음", callable(getattr(pp, "stop_all", None)))

    video = d / "v.mp4"
    video.write_bytes(b"x" * 100)
    old_fp, old_make, old_open = pp.ffplay_path, pp.make_clip, pp.open_default
    try:
        pp.ffplay_path = lambda ffmpeg=None: None

        def bomb(*a, **k):
            raise AssertionError("clip_fallback=False 인데 make_clip 을 불렀습니다")
        pp.make_clip = bomb
        res = pp.play("ffmpeg", video, 0.0, 2.0, clip_fallback=False)
        check("ffplay 없음 + clip_fallback=False → 클립을 만들지 않고 돌려줌",
              res.get("방법") == "클립필요", res)

        clip = d / "clip.mp4"
        clip.write_bytes(b"v" * 2000)
        pp.make_clip = lambda *a, **k: clip
        pp.open_default = lambda p: True
        res2 = pp.play("ffmpeg", video, 0.0, 2.0)
        check("기본 호출은 예전처럼 기본 플레이어로 (하위 호환)",
              res2.get("방법") == "기본 플레이어", res2)
    finally:
        pp.ffplay_path, pp.make_clip, pp.open_default = old_fp, old_make, old_open

    # make_clip(cancel=...) — [⏹ 정지] 로 돌고 있는 ffmpeg 를 끊는다
    if os.name != "nt":
        fake = d / "slow_ffmpeg"
        fake.write_text("#!/bin/sh\nsleep 10\n", encoding="utf-8")
        fake.chmod(0o755)
        ev = threading.Event()
        out = {}
        t0 = time.time()

        def worker():
            try:
                pp.make_clip(str(fake), video, 0.0, 2.0, cancel=ev)
            except Exception as e:
                out["err"] = str(e)
        th = threading.Thread(target=worker, daemon=True)
        th.start()
        time.sleep(0.2)
        ev.set()
        th.join(timeout=3)
        check("make_clip — cancel 이면 바로 멈춤", (not th.is_alive()) and
              "멈췄" in out.get("err", "") and time.time() - t0 < 4, (out, time.time() - t0))

    # stop_all — preview_play 가 띄운 프로세스 정리
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    pp._track(proc)
    n = pp.stop_all()
    try:
        rc = proc.wait(timeout=3)
    except Exception:
        rc = None
    check("stop_all — 돌고 있는 프로세스 종료", n >= 1 and rc is not None, (n, rc))

    # mode_ui — ffplay 없으면 작업 스레드에서 클립 · 정지에서 취소
    ui = text_of("mode_ui.py")
    seg = ui.split("def _play_window_clip", 1)[1].split("def play_inline", 1)[0]
    check("play_window — ffplay 없으면 _play_window_clip", "if not ffplay:" in ui
          and "_play_window_clip(video, start, dur)" in ui)
    check("클립 준비를 작업 스레드에서", "threading.Thread(target=work" in seg
          and "pp.make_clip(" in seg and "cancel=cancel" in seg)
    check("stop_clip — 준비 중 클립 작업 취소", 'clip_job.get("cancel").set()' in ui)
    check("play_window — 선행 stop_clip 은 되둘림 금지", "_restore_after_stop = False" in ui)


# ================================================================ H-3 / M-5
def test_h3_m5_thread_tk():
    section("3) H-3 & M-5 — 작업 스레드에서 Tk 변수 접근 없음")
    d = _tmp("h3")
    video = d / "news.mp4"
    video.write_bytes(b"x" * 100)
    out_dir = d / "완성"
    (out_dir / "썸네일").mkdir(parents=True)

    p = t124.make_panel(video=str(video), total=10.0)
    p.v["out"] = StrictVar(str(out_dir), "out")
    p.v["l1_scale"] = StrictVar("100", "l1_scale")
    p.v["l1_on"] = StrictVar(False, "l1_on")
    p.v["l1_path"] = StrictVar("", "l1_path")
    p.v["l2_on"] = StrictVar(False, "l2_on")
    p.v["l2_path"] = StrictVar("", "l2_path")
    for i in range(1, lm.SEGMENTS + 1):
        p.v[f"yt{i}_title"] = StrictVar(f"제목{i}", f"yt{i}_title")
        p.v[f"yt{i}_thumb"] = StrictVar("", f"yt{i}_thumb")
    p.app.thumb_file = ""
    p.app.stop_flag = type("S", (), {"is_set": staticmethod(lambda: False)})()
    p.app.refresh_review_list = lambda: None
    p._gate_upload = False
    p._found_all = []

    snap = mode_ui.LandscapePanel._work_snapshot(p, video=video, out_dir=out_dir)
    check("_work_snapshot — 영상·출력·제목 스냅숏", snap.get("video") == video
          and snap.get("out") == str(out_dir) and snap.get("yt", {}).get(1, ("", ""))[0] == "제목1",
          (snap.get("video"), snap.get("yt", {}).get(1)))
    check("_work_snapshot — auto_flags·gate 포함", isinstance(snap.get("flags"), dict)
          and snap.get("gate") is False, snap.get("gate"))

    # 여기서부터는 작업 스레드에서 화면 값을 읽으면 실패하게 만든다
    def boom(*a, **k):
        raise AssertionError("화면 스레드 밖에서 화면(Tk) 값을 읽었습니다")
    p.video_path = boom

    old_ext, old_thumb = lm.extract_frame, mode_ui.tm.news_thumb_from_frame
    old_upload = mode_ui.yu.upload_video
    uploaded = []

    def fake_extract(ff, vid, t, out_png, size=None, total=None):
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(b"png")
        return out_png

    def fake_thumb(frame, title, out, logo=None):
        Path(out).write_bytes(b"jpg")
        return out

    def fake_upload(path, **kw):
        uploaded.append((Path(path).name, kw.get("title")))
        return {"ok": True, "url": "https://youtu.be/x"}

    lm.extract_frame = fake_extract
    mode_ui.tm.news_thumb_from_frame = fake_thumb
    mode_ui.yu.upload_video = fake_upload
    err, res = [], {}
    made = [{"no": 1, "path": out_dir / "news_구간1.mp4", "start": 1.0, "end": 3.0}]
    try:
        def work():
            try:
                mode_ui.LandscapePanel.ensure_thumbnails(p, made, snap=snap)
                res["ups"] = mode_ui.LandscapePanel.upload_made(
                    p, made, {"유튜브설명": "", "유튜브태그": ""}, snap=snap)
            except Exception as e:
                import traceback
                err.append(repr(e) + " :: " + traceback.format_exc()[-400:])
        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(10)
        check("작업 스레드에서 ensure_thumbnails·upload_made — Tk 접근 0회", not err, err)
        check("스냅숏 제목으로 업로드", uploaded == [("news_구간1.mp4", "제목1")], uploaded)
        check("썸네일 자동 생성(스냅숏)", bool(made[0].get("thumb"))
              and Path(made[0]["thumb"]).is_file(), made[0].get("thumb"))
    finally:
        lm.extract_frame, mode_ui.tm.news_thumb_from_frame = old_ext, old_thumb
        mode_ui.yu.upload_video = old_upload
    bad = [v.name for v in p.v.values() if isinstance(v, StrictVar)
           for t in v.get_threads if t is not threading.main_thread()]
    check("StrictVar 를 작업 스레드에서 읽은 적 없음", not bad, bad)

    # 나머지 작업 스레드 Tk 접근 — 소스 확인
    app_src = text_of("ShortsMaker.pyw")
    launch = app_src.split("def _launch", 1)[1].split("def stop(self)", 1)[0]
    work_part = launch.split("def work():", 1)[1]
    check("_launch — v_out·v_edit 를 시작 전 캡처",
          "out_dir=out_dir" in work_part and "out_dir=self.v_out.get()" not in work_part
          and "self.v_edit.get()" not in work_part and "use_edit" in launch, "")
    check("upload_bridge — watch·thumb 인자", "def upload_bridge(self, path, title, opts, watch=None, thumb=None)" in app_src
          and "if watch:" in app_src and "thumbnail=(thumb or None)" in app_src, "")
    du = app_src.split("def download_update", 1)[1].split("def on_update_progress", 1)[0]
    du_work = du.split("def work():", 1)[1]
    check("download_update — 작업 스레드에서 self.log 대신 q", "self.log(" not in du_work
          and "받은 파일 확인" in du_work and "self.q.put" in du_work, "")

    ui_src = text_of("mode_ui.py")
    ls = ui_src.split("def load_server", 1)[1].split("def load_folder", 1)[0]
    check("load_server — types·skip_skip 미리 캡처", "types = tuple(self._types() or ())" in ls
          and "skip_skip = bool(self.skip_skip.get())" in ls
          and "types=self._types()" not in ls and "skip_skip=self.skip_skip.get()" not in ls, "")
    lp = ui_src.split("def load_photo", 1)[1].split("def show_photo", 1)[0]
    check("load_photo OCR 콜백 — q 로 기록", 'progress=lambda m: self.app.q.put("  " + str(m))' in lp
          and "progress=lambda m: self.app.log" not in lp, "")
    ms = ui_src.split("def _run(self, title, fn):", 1)[1].split("def prepare_face", 1)[0]
    check("ModelSettingsDialog._run — after 대신 q call", 'self.app.q.put(("call", self.refresh))' in ms
          and "self.after(0, self.refresh)" not in ms, "")


# ================================================================ M-1
def test_m1_tab_stop():
    section("4) M-1 — 탭 이동·원본 변경 시 미리보기 재생 정지")
    hit = {"inline": 0, "play": 0}

    class Panel:
        def _stop_inline_all(self):
            hit["inline"] += 1

        def stop_play(self, silent=False):
            if silent:
                hit["play"] += 1

    fake = SimpleNamespace(land_panel=Panel())
    APP_MOD.App._stop_preview_playback(fake)
    check("_stop_preview_playback — _stop_inline_all·stop_play 호출",
          hit == {"inline": 1, "play": 1}, hit)
    src = text_of("ShortsMaker.pyw")
    smode = src.split("def set_mode", 1)[1].split("def _view_alive", 1)[0]
    check("set_mode — _stash_view 뒤 _stop_preview_playback",
          "_stash_view(self.mode)" in smode and "_stop_preview_playback()" in smode
          and smode.index("_stash_view") < smode.index("_stop_preview_playback"), "")

    d = _tmp("m1")
    video = d / "v.mp4"
    video.write_bytes(b"x" * 10)
    p = t124.make_panel(video=str(video))
    got = {"clip": 0, "play": 0}
    p.stop_play = lambda *a, **k: got.__setitem__("play", got["play"] + 1)
    p.stop_clip = lambda *a, **k: got.__setitem__("clip", got["clip"] + 1)
    p.show_duration = lambda: None
    p.set_basis = lambda *a, **k: None
    mode_ui.LandscapePanel.on_video_changed(p)
    check("on_video_changed — stop_clip(quiet=True) 호출", got["clip"] == 1, got)


# ================================================================ M-2
def _stop_fake():
    class Label:
        def configure(self, **k):
            pass

    class Root:
        def __init__(self):
            self.cancelled = []

        def after_cancel(self, job):
            self.cancelled.append(job)

    class Var:
        def __init__(self):
            self.vals = []

        def set(self, v):
            self.vals.append(v)

    class App:
        def __init__(self):
            self.root = Root()
            self.pv_label = Label()
            self.preview_calls = []

        def schedule_preview(self, force=False):
            self.preview_calls.append(force)

    return SimpleNamespace(app=App(), seg_hint=Var(), _pv_player=None, _clip_handle=None,
                           _clip_info=None, _clip_job=None, _clip_token=0, _pv_job=None,
                           _pv_photo=None)


class _FakePlayer:
    def __init__(self, had=True):
        self.had = had

    def stop(self):
        return self.had


def test_m2_stop_restore():
    section("5) M-2 — 선행 정지가 미리보기 되돌림을 예약하지 않음")
    p = _stop_fake()
    p._pv_player = _FakePlayer(True)
    mode_ui.LandscapePanel.stop_clip(p, quiet=True)
    check("최종 정지 — 원래 미리보기 되돌림 예약", p.app.preview_calls == [True], p.app.preview_calls)

    p = _stop_fake()
    p._pv_player = _FakePlayer(True)
    mode_ui.LandscapePanel.stop_clip(p, quiet=True, restore=False)
    check("restore=False — 되돌림 예약 없음", p.app.preview_calls == [], p.app.preview_calls)

    p = _stop_fake()
    p._pv_player = _FakePlayer(True)
    p._restore_after_stop = False
    mode_ui.LandscapePanel.stop_clip(p, quiet=True)
    check("_restore_after_stop=False — 되돌림 없음 · 깃발 복귀",
          p.app.preview_calls == [] and p._restore_after_stop is True,
          (p.app.preview_calls, p._restore_after_stop))

    p = _stop_fake()
    p._pv_player = _FakePlayer(True)
    p.app._pv_job = "예약된미리보기"
    mode_ui.LandscapePanel.stop_clip(p, quiet=True, restore=False)
    check("선행 정지 — 예약된 미리보기 작업 취소", "예약된미리보기" in p.app.root.cancelled
          and p.app._pv_job is None, p.app.root.cancelled)

    p = _stop_fake()
    ev = threading.Event()
    p._clip_job = {"cancel": ev, "token": 1}
    p._clip_token = 1
    mode_ui.LandscapePanel.stop_clip(p, quiet=True, restore=False)
    check("준비 중 클립 작업 — 취소 신호", ev.is_set() and p._clip_job is None, ev.is_set())

    src = text_of("mode_ui.py")
    pw = src.split("def play_window", 1)[1].split("def _play_window_clip", 1)[0]
    pi = src.split("def play_inline", 1)[1].split("def _inline_log", 1)[0]
    check("play_window·play_inline — 선행 정지는 _restore_after_stop=False",
          pw.index("_restore_after_stop = False") < pw.index("self.stop_clip(quiet=True)")
          and pi.index("_restore_after_stop = False") < pi.index("self.stop_clip(quiet=True)"), "")
    check("preview_playing 있음", hasattr(mode_ui.LandscapePanel, "preview_playing"))

    # 재생 중에는 정지 미리보기가 칸을 덮지 않는다
    class Panel2:
        def preview_playing(self):
            return True

    obj = SimpleNamespace(mode="land", land_panel=Panel2(),
                          log=lambda *a, **k: (_ for _ in ()).throw(AssertionError("덮어썼습니다")))
    ok = True
    try:
        APP_MOD.App.apply_preview(obj, "/no/such/file.png", False, None)
    except Exception as e:
        ok = False
        detail = repr(e)
    else:
        detail = ""
    check("apply_preview — 칸 안 재생 중이면 정지 미리보기 무시", ok, detail)


# ================================================================ M-3 / M-4
def test_m3_m4_watcher():
    section("6) M-3 & M-4 — 감시 세대 Event · 처리 표시는 시작된 뒤에만")
    d = _tmp("m34")
    folder = d / "watch"
    folder.mkdir()
    f = folder / "new.mp4"
    f.write_bytes(b"x" * 2048)

    # defer_seen=True — 콜백이 불려도 표시 전이면 다음 차례에 다시 잡힘
    stop = threading.Event()
    calls = []
    fw = wt.FolderWatcher(folder, on_file=lambda p: calls.append(Path(p).name),
                          log=lambda m: None, stop=stop.is_set, wait=0.1, poll=0.1,
                          seen={}, defer_seen=True)
    th = threading.Thread(target=fw.run, daemon=True)
    th.start()
    deadline = time.time() + 4
    while time.time() < deadline and calls.count("new.mp4") < 2:
        time.sleep(0.05)
    stop.set()
    th.join(timeout=3)
    check("defer_seen — 새 파일 알림", calls and calls[0] == "new.mp4", calls)
    check("defer_seen — 아직 처리 표시 없음", not wt.is_seen(fw.seen, f))
    check("defer_seen — 감시기록.json 에도 없음", wt.load_seen(folder) == {})
    check("defer_seen — 표시 전에는 다시 잡힘(건너뛰지 않음)", calls.count("new.mp4") >= 2, calls)
    fw.mark_handled(f)
    check("mark_handled — 처리 표시·파일 저장", wt.is_seen(fw.seen, f)
          and wt.is_seen(wt.load_seen(folder), f))
    check("mark_handled 뒤 다시 안 잡힘", wt.scan(folder, fw.seen) == [])

    # 콜백이 False 를 돌려주면 표시를 남기지 않는다 (예전 호출도 보호)
    d2 = _tmp("m34b")
    f2 = d2 / "x.mp4"
    f2.write_bytes(b"y" * 2048)
    calls2 = []
    stop2 = threading.Event()

    def reject(p):
        calls2.append(Path(p).name)
        return False
    fw2 = wt.FolderWatcher(d2, on_file=reject, log=lambda m: None, stop=stop2.is_set,
                           wait=0.1, poll=0.1, seen={})
    th2 = threading.Thread(target=fw2.run, daemon=True)
    th2.start()
    deadline = time.time() + 4
    while time.time() < deadline and not calls2:
        time.sleep(0.05)
    stop2.set()
    th2.join(timeout=3)
    check("on_file=False — 처리 표시 안 남김", bool(calls2) and not wt.is_seen(fw2.seen, f2)
          and wt.load_seen(d2) == {}, calls2)

    # _stop_watchers — 세대별 Event 모두 세움
    obj = APP_MOD.App.__new__(APP_MOD.App)
    e1, cur = threading.Event(), threading.Event()
    obj._watch_events = [e1]
    obj.watch_flag = cur
    obj._watch_threads = []
    APP_MOD.App._stop_watchers(obj, wait=0.05)
    check("_stop_watchers — 이전 세대·현재 세대 Event 모두 set", e1.is_set() and cur.is_set(), "")
    check("_stop_watchers — 죽은 Event 정리", obj._watch_events == [], obj._watch_events)

    # 실제 감시 스레드가 이벤트를 보고 끝나는지 (옛 스레드가 살아 남지 않음)
    ended = []
    ev_th = threading.Event()

    def loop(ev):
        while not ev.is_set():
            time.sleep(0.02)
        ended.append(True)
    th = threading.Thread(target=loop, args=(ev_th,), daemon=True)
    th.start()
    time.sleep(0.05)
    obj_t = APP_MOD.App.__new__(APP_MOD.App)
    obj_t._watch_events = []
    obj_t._watch_threads = [th]
    obj_t.watch_flag = ev_th
    APP_MOD.App._stop_watchers(obj_t, wait=0.5)
    check("_stop_watchers — 감시 스레드 실제 종료(join)", (not th.is_alive()) and ended == [True],
          (th.is_alive(), ended))

    src = text_of("ShortsMaker.pyw")
    tw = src.split("def toggle_watch", 1)[1].split("def _watch_loop", 1)[0]
    check("toggle_watch — 세대별 threading.Event 새로 만듦", "stop_ev = threading.Event()" in tw
          and "self.watch_flag = stop_ev" in tw, "")
    rw = src.split("def restart_watch", 1)[1].split("# ------------------------------------------------------------ AUTO", 1)[0]
    check("restart_watch — sleep(0.4) 없이 _stop_watchers",
          "time.sleep(0.4)" not in rw and "self._stop_watchers()" in rw, "")
    check("_watch_loop — stop_ev.is_set · defer_seen=True",
          "stop=stop_ev.is_set" in src and "defer_seen=True" in src, "")
    wb = src.split("def _watch_begin", 1)[1].split("def show_duration", 1)[0]
    check("_watch_begin — 시작된 뒤에만 _mark_watch_seen",
          len(re.findall(r"if self\.busy:\s+self\._mark_watch_seen\(path\)", wb)) >= 2, wb[-300:])

    # _watch_begin — 오래 기다려 건너뛸 때 _begun 에서 뺌 (다음에 다시 잡히게)
    obj3 = APP_MOD.App.__new__(APP_MOD.App)
    obj3._lives = {}
    obj3._begun = {str(f)}
    obj3.busy = True
    obj3.log = lambda *a, **k: None
    obj3.set_auto_status = lambda *a, **k: None
    APP_MOD.App._watch_begin(obj3, f, waited=2000.0)
    check("_watch_begin — 건너뛸 때 _begun 에서 제거", str(f) not in obj3._begun, obj3._begun)

    # _mark_watch_seen — 감시기에 처리 표시 위임
    class FakeW:
        def __init__(self):
            self.folder = folder
            self.got = None

        def mark_handled(self, path):
            self.got = path
            return True
    w = FakeW()
    obj4 = SimpleNamespace(_watch_watcher=w)
    APP_MOD.App._mark_watch_seen(obj4, f)
    check("_mark_watch_seen — 감시기 mark_handled 호출", w.got == f, w.got)


# ================================================================ M-6
def test_m6_close_cleanup():
    section("7) M-6 — 창 닫기 시 자식 프로세스 종료 · 임시폴더 정리")
    # tracked_popen + cleanup_active_work
    tmpp = Path(tempfile.mkdtemp(prefix="sm219_m6_"))
    sm.register_tempdir(tmpp)
    proc = sm.tracked_popen([sys.executable, "-c", "import time; time.sleep(30)"])
    n_proc, n_dir = sm.cleanup_active_work()
    try:
        rc = proc.wait(timeout=3)
    except Exception:
        rc = None
    check("cleanup_active_work — 자식 프로세스 종료", rc is not None and n_proc >= 1, (rc, n_proc))
    check("cleanup_active_work — 임시폴더 삭제", (not tmpp.exists()) and n_dir >= 1, (tmpp.exists(), n_dir))
    check("cleanup 뒤 추적 목록 비움", not sm._ACTIVE_PROCS and not sm._TEMP_DIRS, "")

    # tracked_tempdir — 끝나면 스스로 지움
    with sm.tracked_tempdir("sm219_td_") as td:
        td_path = Path(td)
        (td_path / "x").write_text("x", encoding="utf-8")
        check("tracked_tempdir — 작동 중 기억", str(td_path) in sm._TEMP_DIRS)
    check("tracked_tempdir — 끝나면 삭제·기억 해제", not td_path.exists()
          and str(td_path) not in sm._TEMP_DIRS, "")

    # live_stt — 자기 임시폴더 등록·정리
    d = _tmp("m6")
    lv = lstt.LiveTranscriber(d / "a.mkv", "ffmpeg", {})
    check("LiveTranscriber — 임시폴더 등록", str(lv.tmp) in sm._TEMP_DIRS and lv.tmp.is_dir(),
          str(lv.tmp))
    lv._cleanup()
    check("LiveTranscriber — 정리 시 삭제·등록 해제", not lv.tmp.exists()
          and str(lv.tmp) not in sm._TEMP_DIRS, "")

    # App._shutdown_cleanup — 흐름
    hit = []
    obj = APP_MOD.App.__new__(APP_MOD.App)
    obj._shutdown_done = False
    obj._save_job = None
    obj.stop_flag = threading.Event()
    obj._stop_watchers = lambda wait=1.0: hit.append("watchers")
    obj._stop_preview_playback = lambda: hit.append("preview")
    obj.save_state = lambda: hit.append("save")
    holder, ev = {}, threading.Event()
    obj._edit_waits = [(holder, ev)]
    old_clean = sm.cleanup_active_work
    old_pp_all = pp.stop_all
    import cohere_stt
    old_cohere = cohere_stt.close_workers
    try:
        sm.cleanup_active_work = lambda: (hit.append("clean"), (0, 0))[1]
        pp.stop_all = lambda: hit.append("pp_all") or 0
        cohere_stt.close_workers = lambda: hit.append("cohere")
        APP_MOD.App._shutdown_cleanup(obj, save=True)
        APP_MOD.App._shutdown_cleanup(obj, save=True)
    finally:
        sm.cleanup_active_work = old_clean
        pp.stop_all = old_pp_all
        cohere_stt.close_workers = old_cohere
    check("_shutdown_cleanup — stop_flag set", obj.stop_flag.is_set())
    check("_shutdown_cleanup — 감시·미리보기·저장·프로세스·임시폴더·워커 정리",
          set(hit) == {"save", "watchers", "preview", "clean", "pp_all", "cohere"}, hit)
    check("_shutdown_cleanup — 기다리던 자막 수정 풀어 줌", ev.is_set() and holder.get("result") is None)
    check("_shutdown_cleanup — 두 번 불러도 한 번만", hit.count("clean") == 1, hit)

    # on_close — 저장·정리 후 destroy
    obj2 = APP_MOD.App.__new__(APP_MOD.App)
    obj2.busy = False
    called = []
    obj2._shutdown_cleanup = lambda save=False: called.append(("cleanup", save))

    class Root2:
        def destroy(self):
            called.append(("destroy", None))
    obj2.root = Root2()
    APP_MOD.App.on_close(obj2)
    check("on_close — cleanup(save=True) 뒤 root.destroy", called == [("cleanup", True), ("destroy", None)], called)

    # _on_root_destroy — 업데이트 경로(root.destroy 직접)에서도 정리
    obj3 = APP_MOD.App.__new__(APP_MOD.App)
    obj3.root = object()
    obj3._closing_for_update = True
    seen = []
    obj3._shutdown_cleanup = lambda save=False: seen.append(save)
    APP_MOD.App._on_root_destroy(obj3, SimpleNamespace(widget=obj3.root))
    APP_MOD.App._on_root_destroy(obj3, SimpleNamespace(widget=object()))
    check("_on_root_destroy — root 일 때만 · 업데이트 닫기면 save=True", seen == [True], seen)

    src = text_of("ShortsMaker.pyw")
    check("on_update_done — _closing_for_update 표시(800·1200)",
          src.count("self._closing_for_update = True") >= 2, "")
    check("on_update_done 기존 root.destroy 줄 유지(tests_v143)",
          "self.root.after(800, self.root.destroy)" in src, "")


# ================================================================ M-7
def test_m7_edit_bridge():
    section("8) M-7 — edit_bridge 타임아웃 · open_editor 예외 시 ev.set()")
    obj = APP_MOD.App.__new__(APP_MOD.App)
    obj.q = queue.Queue()
    obj._edit_waits = []
    obj.EDIT_WAIT_TIMEOUT = 0.15
    t0 = time.time()
    r = APP_MOD.App.edit_bridge(obj, 1, 1, "label", 0.0, 1.0, [], False)
    dt = time.time() - t0
    check("편집 창이 응답 없으면 타임아웃으로 None", r is None and 0.1 <= dt < 3.0, (r, round(dt, 2)))

    holder, ev = {}, threading.Event()
    logs = []
    obj2 = APP_MOD.App.__new__(APP_MOD.App)
    obj2.log = logs.append
    orig_ed = APP_MOD.SubtitleEditor
    try:
        APP_MOD.SubtitleEditor = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("창 실패"))
        APP_MOD.App.open_editor(obj2, ((1, 1, "l", 0.0, 1.0), [], False, holder, ev))
    finally:
        APP_MOD.SubtitleEditor = orig_ed
    check("open_editor 예외 — ev.set() + 결과 None", ev.is_set() and holder.get("result") is None,
          (ev.is_set(), holder))
    check("open_editor 예외 — 기록 남김", any("열지 못했습니다" in str(x) for x in logs), logs)

    holder2, ev2 = {}, threading.Event()

    class FakeEditor:
        def __init__(self, root, info, chunks, from_cache, done):
            done([[0.0, 1.0, "자막"]])

    try:
        APP_MOD.SubtitleEditor = FakeEditor
        APP_MOD.App.open_editor(SimpleNamespace(root=None, log=lambda *a: None),
                                ((1, 1, "l", 0.0, 1.0), [], False, holder2, ev2))
    finally:
        APP_MOD.SubtitleEditor = orig_ed
    check("open_editor 정상 — 결과 전달", ev2.is_set() and holder2.get("result") == [[0.0, 1.0, "자막"]],
          holder2)
    check("edit_bridge — EDIT_WAIT_TIMEOUT 사용",
          "EDIT_WAIT_TIMEOUT" in inspect.getsource(APP_MOD.App.edit_bridge), "")


# ================================================================ M-8
def test_m8_atomic_writes():
    section("9) M-8 — 설정·창설정·토큰 원자적 저장 · 캐시 무효화")
    d = _tmp("m8")
    target = d / "x.txt"
    target.write_text("OLD", encoding="utf-8")
    sm.atomic_write_text(target, "NEW")
    check("atomic_write_text — 내용 교체", target.read_text(encoding="utf-8") == "NEW")
    check("atomic_write_text — 임시파일 남지 않음",
          [p.name for p in d.iterdir()] == ["x.txt"], [p.name for p in d.iterdir()])

    target.write_text("OLD2", encoding="utf-8")
    old_replace = sm.os.replace
    try:
        sm.os.replace = lambda *a, **k: (_ for _ in ()).throw(OSError("교체 실패"))
        raised = False
        try:
            sm.atomic_write_text(target, "NEW2")
        except OSError:
            raised = True
    finally:
        sm.os.replace = old_replace
    check("atomic_write_text — 실패해도 원본 보존", raised and target.read_text(encoding="utf-8") == "OLD2",
          target.read_text(encoding="utf-8"))
    check("atomic_write_text — 실패 시 임시파일 정리",
          [p.name for p in d.iterdir()] == ["x.txt"], [p.name for p in d.iterdir()])

    # 설정.ini — save_youtube_settings 가 캐시를 바로 무효화
    old_ini = sm.설정파일
    try:
        ini = d / "설정.ini"
        ini.write_text(sm.DEFAULT_INI, encoding="utf-8")
        sm.설정파일 = ini
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        opts = sm.youtube_options(S)
        opts["설명"] = "새 설명 v219"
        opts["태그"] = "태그219"
        sm.save_youtube_settings(opts)
        S2 = sm.load_settings()                 # invalidate 를 따로 부르지 않아도 새 값
        check("save_youtube_settings — 캐시 즉시 무효화", S2.get("유튜브설명") == "새 설명 v219",
              S2.get("유튜브설명"))
        check("설정.ini 저장 후 임시파일 없음", not list(d.glob(".*.tmp")) and not list(d.glob("*.tmp")),
              [p.name for p in d.iterdir()])
        sm.save_model_setting("small")
        check("save_model_setting — 원자적 저장", sm.load_settings().get("모델") == "small",
              sm.load_settings().get("모델"))
        sm.save_speech_engine("cohere")
        check("save_speech_engine — 원자적 저장", sm.load_settings().get("음성엔진") == "cohere",
              sm.load_settings().get("음성엔진"))
    finally:
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()

    # landscape_maker.save_land_settings — sm.atomic_write_text 사용
    old_atomic = sm.atomic_write_text
    used = []
    try:
        ini2 = d / "land.ini"
        ini2.write_text(sm.DEFAULT_INI, encoding="utf-8")
        def spy(path, text, encoding="utf-8", mode=None):
            used.append(str(path))
            return old_atomic(path, text, encoding=encoding, mode=mode)
        sm.atomic_write_text = spy
        lm.save_land_settings({"미리보기재생방식": "별도창"}, path=ini2)
    finally:
        sm.atomic_write_text = old_atomic
    check("save_land_settings — atomic_write_text 사용", used == [str(ini2)], used)
    check("save_land_settings — 저장 확인",
          lm.load_land_settings(path=ini2).get("미리보기재생방식") == "별도창", "")

    app_src = text_of("ShortsMaker.pyw")
    check("save_state — sm.atomic_write_text 사용", "sm.atomic_write_text(STATE_FILE" in app_src, "")

    # 토큰 저장 — 임시파일 + os.replace
    class Cred:
        def to_json(self):
            return json.dumps({"refresh_token": "r", "token": "t", "expiry": "2099-01-01T00:00:00Z"})

    for mod, name in ((yu, "youtube"), (gd, "gdrive")):
        td = _tmp(f"m8_{name}")
        tp = td / "tok.json"
        tp.write_text('{"old":1}', encoding="utf-8")
        old_rep = mod.os.replace
        replaced = []
        def spy_rep(a, b):
            replaced.append((str(a), str(b)))
            return old_rep(a, b)
        mod.os.replace = spy_rep
        try:
            mod.save_token(Cred(), tp)
        finally:
            mod.os.replace = old_rep
        check(f"{name}.save_token — os.replace 사용", len(replaced) == 1 and replaced[0][1] == str(tp),
              replaced)
        check(f"{name}.save_token — 새 내용·임시파일 없음",
              json.loads(tp.read_text(encoding="utf-8")).get("refresh_token") == "r"
              and not list(td.glob(".*.tmp")), [p.name for p in td.iterdir()])
        if os.name != "nt":
            check(f"{name}.save_token — 권한 600", (tp.stat().st_mode & 0o777) == 0o600,
                  oct(tp.stat().st_mode & 0o777))
        # 실패해도 원본 보존
        tp.write_text('{"keep":1}', encoding="utf-8")
        old_rep = mod.os.replace
        mod.os.replace = lambda *a, **k: (_ for _ in ()).throw(OSError("실패"))
        raised = False
        try:
            mod.save_token(Cred(), tp)
        except OSError:
            raised = True
        finally:
            mod.os.replace = old_rep
        check(f"{name}.save_token — 실패 시 원본 보존·임시파일 없음",
              raised and json.loads(tp.read_text(encoding="utf-8")).get("keep") == 1
              and not list(td.glob(".*.tmp")), [p.name for p in td.iterdir()])


# ================================================================ M-9
def test_m9_oauth_timeout():
    section("10) M-9 — OAuth 로그인·토큰 갱신 타임아웃/취소")

    class Flow:
        def __init__(self):
            self.kw = None
            self.calls = 0

        def run_local_server(self, **kw):
            self.calls += 1
            self.kw = kw
            return "CREDS"

    f = Flow()
    out = yu._run_local_server(f, timeout_seconds=180, port=0, open_browser=True)
    check("youtube _run_local_server — timeout_seconds=180", out == "CREDS"
          and f.kw.get("timeout_seconds") == 180, f.kw)

    class OldFlow:
        def __init__(self):
            self.attempts = []

        def run_local_server(self, *args, **kw):
            self.attempts.append(dict(kw))
            if "timeout_seconds" in kw:
                raise TypeError("unexpected keyword argument 'timeout_seconds'")
            return "OLD"

    of = OldFlow()
    out2 = yu._run_local_server(of, timeout_seconds=180, port=0)
    check("timeout_seconds 를 모르는 옛 라이브러리 — 빼고 재시도", out2 == "OLD"
          and len(of.attempts) == 2 and "timeout_seconds" not in of.attempts[1],
          (out2, of.attempts))

    # 취소 — should_stop 이 True 가 되면 대기하지 않고 바로 멈춤
    ev = threading.Event()
    ticks = {"n": 0}

    class SlowFlow:
        def run_local_server(self, **kw):
            ev.wait(3.0)
            return "LATE"

    def should_stop():
        ticks["n"] += 1
        return ticks["n"] >= 3       # 첫 확인(시작 전)은 False, 대기 중 True
    t0 = time.time()
    cancelled = False
    try:
        yu._run_local_server(SlowFlow(), should_stop=should_stop, timeout_seconds=180, port=0)
    except yu.YouTubeError as e:
        cancelled = "취소" in str(e)
    finally:
        ev.set()
    check("youtube _run_local_server — should_stop 이면 바로 취소",
          cancelled and time.time() - t0 < 2.0, (cancelled, round(time.time() - t0, 2)))

    # gdrive — 같은 안전장치
    f2 = Flow()
    out3 = gd._run_local_server(f2, timeout_seconds=180, port=0)
    check("gdrive _run_local_server — timeout_seconds=180", out3 == "CREDS"
          and f2.kw.get("timeout_seconds") == 180, f2.kw)
    cancelled2 = False
    ticks2 = {"n": 0}
    ev2 = threading.Event()

    class SlowFlow2:
        def run_local_server(self, **kw):
            ev2.wait(3.0)
            return "LATE"

    try:
        gd._run_local_server(SlowFlow2(), should_stop=lambda: ticks2.__setitem__("n", ticks2["n"] + 1)
                             or ticks2["n"] >= 3, timeout_seconds=180, port=0)
    except gd.DriveError as e:
        cancelled2 = "취소" in str(e)
    finally:
        ev2.set()
    check("gdrive _run_local_server — should_stop 취소", cancelled2, cancelled2)

    # 토큰 갱신 Request — 요청마다 기본 timeout
    try:
        import requests
        seen = {}
        orig_req = requests.Session.request

        def spy(self, method, url, **kw):
            seen.update(kw)
            return "RESP"
        requests.Session.request = spy
        try:
            req_y = yu._timeout_request(20)
            req_g = gd._timeout_request(20)
        finally:
            requests.Session.request = orig_req
        seen.clear()
        req_y.session.request("GET", "https://example.invalid/token", timeout=None)
        check("youtube _timeout_request — 기본 timeout 20초", seen.get("timeout") == 20, seen)
        seen.clear()
        req_g.session.request("GET", "https://example.invalid/token")
        check("gdrive _timeout_request — 기본 timeout 20초", seen.get("timeout") == 20, seen)
    except Exception as e:
        check("_timeout_request 검사", False, repr(e))

    # connect 실제 경로 — timeout_seconds=180 이 흐름에 넘어감
    import google_auth_oauthlib.flow as gflow
    old_cls = gflow.InstalledAppFlow

    class FakeCreds:
        def to_json(self):
            return json.dumps({"refresh_token": "r", "token": "t",
                               "expiry": "2099-01-01T00:00:00Z"})

    class FakeFlow:
        last = None

        @classmethod
        def from_client_secrets_file(cls, path, scopes):
            obj = cls()
            obj.kw = None
            FakeFlow.last = obj
            return obj

        def run_local_server(self, **kw):
            self.kw = kw
            return FakeCreds()

    gflow.InstalledAppFlow = FakeFlow
    try:
        tb = _tmp("m9_yt")
        (tb / "유튜브_인증키.json").write_text("{}", encoding="utf-8")
        logs = []
        st = yu.connect(tb, log=logs.append)
        check("yu.connect — 흐름에 timeout_seconds=180", FakeFlow.last is not None
              and FakeFlow.last.kw.get("timeout_seconds") == 180, FakeFlow.last and FakeFlow.last.kw)
        check("yu.connect — 토큰 저장·연결됨", st.get("state") == "연결됨"
              and (tb / "유튜브_토큰.json").is_file(), st.get("state"))

        tb2 = _tmp("m9_gd")
        (tb2 / "유튜브_인증키.json").write_text("{}", encoding="utf-8")
        st2 = gd.connect(tb2, log=lambda m: None)
        check("gd.connect — 흐름에 timeout_seconds=180", FakeFlow.last.kw.get("timeout_seconds") == 180,
              FakeFlow.last.kw)
        check("gd.connect — 토큰 저장", (tb2 / "gdrive_token.json").is_file()
              and st2.get("state") == "연결됨", st2.get("state"))
    finally:
        gflow.InstalledAppFlow = old_cls

    src_y, src_g = text_of("youtube_uploader.py"), text_of("gdrive_copy.py")
    check("youtube_uploader — refresh(_timeout_request(20))", "creds.refresh(_timeout_request(20))" in src_y)
    check("gdrive_copy — refresh(_timeout_request(20))", "creds.refresh(_timeout_request(20))" in src_g)


# ================================================================ M-10
def test_m10_sub_engine():
    section("11) M-10 — 16:9 자막이 음성엔진(Cohere) 설정을 따름")
    S = {"모델": "large-v3-turbo", "언어": "ko", "음성엔진": "cohere",
         "음성엔진폴백": False, "Cohere창초": 90}
    sub = lm.subtitle_settings(S)
    for key, want in (("모델", "large-v3-turbo"), ("언어", "ko"), ("음성엔진", "cohere"),
                      ("음성엔진폴백", False), ("Cohere창초", 90)):
        check(f"subtitle_settings — {key}", sub.get(key) == want, sub.get(key))
    check("subtitle_settings — 기본은 whisper", lm.subtitle_settings({}).get("음성엔진") == "whisper")
    check("subtitle_settings — 기본 Cohere창초 120", lm.subtitle_settings({}).get("Cohere창초") == 120.0)
    check("subtitle_settings — cohere_stt 엔진 판별", sm.stt.engine_key(sub) == "cohere"
          and sm.stt.is_cohere(sub) is True, sm.stt.engine_key(sub))
    lsrc = text_of("landscape_maker.py")
    check("make_landscape — subtitle_settings 사용", "sub_S = subtitle_settings(S)" in lsrc, "")


def main():
    print("쇼츠 메이커 v2.1.9 검사")
    prev.main()
    print()
    test_h1_net_ssl()
    test_h2_ffplay()
    test_h3_m5_thread_tk()
    test_m1_tab_stop()
    test_m2_stop_restore()
    test_m3_m4_watcher()
    test_m6_close_cleanup()
    test_m7_edit_bridge()
    test_m8_atomic_writes()
    test_m9_oauth_timeout()
    test_m10_sub_engine()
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
