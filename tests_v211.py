# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.1 검사 — 구간 끝 0.1초 · 로고 단추 여백 · 미리보기 재생 복구 ·
수익 창출 기본 체크 · 받기 폴더 지정 + 링크 지우기

  쓰는 법:  xvfb-run -a python tests_v211.py

  확인하는 것
    1) 버전 v2.1.1은 tests_v210의 test_version_docs가 봅니다 (버전이 올라가면
       그 검사의 기대값도 함께 올리는 것이 이 저장소의 관례입니다).
    2) 미리보기 재생 — ffplay 명령에 -nostdin 없음 · 실제 재생 · 바로 꺼지면 폴백
    3) 16:9 로고 — 찾기·✕·▾ 단추 폭이 넉넉한지
    4) 수익 창출 — 기본 켜짐 · 설정.ini 저장/읽기 · 올린 뒤 스튜디오 안내
    5) 받기 폴더 + 목록 지우기 — 폴더 지정 · 지우면 링크 칸도 빔
"""
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v210 as prev          # noqa: E402
import tests_v201 as t201          # noqa: E402  (load_app·pump가 여기 있음)

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import preview_play as pp          # noqa: E402

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _make_short_video(tmp):
    """소리 있는 10초 테스트 영상 (ffplay 재생 확인용)"""
    video = tmp / "preview_src.mp4"
    cmd = [FFMPEG, "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "testsrc=duration=10:size=320x180:rate=25",
           "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
           "-c:v", "libx264", "-c:a", "aac", "-shortest", str(video)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return video, r.returncode


# ================================================================ 2) 미리보기 재생 복구
def test_ffplay_fix():
    section("2) 미리보기 재생 — ffplay -nostdin 제거 · 실제 재생 · 바로 꺼지면 폴백")
    src = inspect.getsource(pp.play)
    check("ffplay 명령에 -nostdin 없음", '"-nostdin"' not in src, src[:200])
    check("ffplay stdin DEVNULL", "stdin=subprocess.DEVNULL" in src)
    check("바로 꺼지면 잘라서 열기", "잘라서 엽니다" in src)

    if not (shutil.which("ffmpeg") and shutil.which("ffplay")):
        check("ffmpeg·ffplay 없음 — 실제 재생은 건너뜀", True, "이 환경에 없음")
        return
    tmp = Path(tempfile.mkdtemp(prefix="sm211_pp_"))
    video, rc = _make_short_video(tmp)
    check("재생용 영상", rc == 0 and video.is_file(), rc)
    if rc != 0:
        return
    old_env = os.environ.get("SDL_AUDIODRIVER")
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    try:
        logs = []
        handle = pp.play("ffmpeg", video, 2.0, 5.0, base=tmp, title="검사",
                         log=logs.append)
        check("ffplay로 재생", handle.get("방법") == "ffplay", handle.get("방법"))
        proc = handle.get("프로세스")
        # 5초짜리면 play()가 돌아온 뒤에도 아직 재생 중이어야 합니다.
        check("재생 중(바로 꺼지지 않음)", proc is not None and proc.poll() is None,
              proc.poll() if proc is not None else None)
        if proc is not None:
            pp.stop(handle)
            time.sleep(0.3)
            check("정지하면 끝남", proc.poll() is not None, proc.poll())
    finally:
        if old_env is None:
            os.environ.pop("SDL_AUDIODRIVER", None)
        else:
            os.environ["SDL_AUDIODRIVER"] = old_env

    # ffplay가 바로 에러로 꺼지면 잘라서 기본 플레이어로 떨어집니다.
    opened = {}
    fake = tmp / "ffplay"
    fake.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake.chmod(0o755)
    old_open, old_fp = pp.open_default, pp.ffplay_path
    pp.open_default = lambda p: opened.setdefault("path", str(p)) or True
    pp.ffplay_path = lambda ffmpeg=None: str(fake)
    try:
        res = pp.play("ffmpeg", video, 1.0, 2.0, base=tmp)
        check("고장 난 ffplay → 기본 플레이어로 폴백", res["방법"] == "기본 플레이어",
              res["방법"])
        check("폴백 클립 경로", opened.get("path") and Path(opened["path"]).is_file(),
              opened.get("path"))
    finally:
        pp.open_default, pp.ffplay_path = old_open, old_fp


# ================================================================ 3) 16:9 로고 단추
def _walk_buttons(widget, out):
    try:
        for w in widget.winfo_children():
            try:
                if w.winfo_class() == "TButton":
                    out.append(w)
            except Exception:
                pass
            _walk_buttons(w, out)
    except Exception:
        pass


def test_logo_buttons():
    section("3) 16:9 로고 — 찾기·✕·▾ 단추 폭이 넉넉한지")
    import tkinter as tk

    mod = t201.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm211_logo_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        t201.pump(root, 60)
        app.set_mode("land")
        t201.pump(root, 40)
        lp = app.land_panel
        btns = []
        _walk_buttons(lp, btns)
        by_text = {}
        for b in btns:
            try:
                by_text.setdefault(str(b.cget("text")), []).append(b)
            except Exception:
                pass
        find = by_text.get("찾기", [])
        check("찾기 단추 있음", len(find) >= 1, len(find))
        if find:
            # v2.1.5 — 고정 폭 대신 글자에 맞는 여백(잘리지 않으면 충분)
            w = int(find[0].winfo_reqwidth())
            check("찾기 단추 — 글자가 들어갈 폭", w >= 60, w)
        cross = by_text.get("✕", [])
        check("✕ 단추 있음", len(cross) >= 1, len(cross))
        if cross:
            w = int(cross[0].winfo_reqwidth())
            check("✕ 단추 폭 충분", w >= 20, w)
        toggles = by_text.get("▾", []) + by_text.get("▸", [])
        check("펼침 단추 있음", len(toggles) >= 1, len(toggles))
        if toggles:
            w = int(toggles[0].cget("width"))
            check("펼침 단추 폭 3 이상", w >= 3, w)
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


# ================================================================ 4) 수익 창출 기본 체크
def test_monetize_default():
    section("4) 수익 창출 — 기본 켜짐 · 설정.ini 저장/읽기 · 올린 뒤 스튜디오 안내")
    check("기본값 — 수익창출 = True", "수익창출 = True" in sm.DEFAULT_INI)
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm211_mon_"))
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        check("읽기 — 기본 켜짐", S.get("유튜브수익창출") is True, S.get("유튜브수익창출"))
        opts = sm.youtube_options(S)
        check("옵션 — 수익창출 True", opts.get("수익창출") is True, opts.get("수익창출"))
        # 껐다 저장하면 꺼진 채로 읽힙니다.
        opts2 = dict(opts)
        opts2["수익창출"] = False
        sm.save_youtube_settings(opts2)
        sm.invalidate_settings_cache()
        S2 = sm.load_settings()
        check("저장 뒤 읽기 — 꺼짐 유지", S2.get("유튜브수익창출") is False,
              S2.get("유튜브수익창출"))
    finally:
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()

    check("발행 확인 창에 수익 창출 줄", "수익 창출" in text_of("ShortsMaker.pyw")
          and "스튜디오에서 켜야 합니다" in text_of("ShortsMaker.pyw"))
    check("유튜브 탭에 수익 창출 체크", "수익 창출" in text_of("youtube_panel.py"))

    # 올린 뒤 안내 — App 없이 log만 흉내 내어 확인합니다.
    import tkinter as tk
    mod = t201.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm211_mon2_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "shorts"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        t201.pump(root, 30)
        check("앱 기본값 — 수익 창출 켜짐", bool(app.v_monetize.get()) is True,
              app.v_monetize.get())
        lines = []
        app.log = lambda *a: lines.append(" ".join(str(x) for x in a))
        app.log_monetize_note("https://www.youtube.com/watch?v=abc123XYZ")
        joined = "\n".join(lines)
        check("안내 — 스튜디오 언급", "스튜디오" in joined, joined)
        check("안내 — 스튜디오 영상 주소",
              "studio.youtube.com/video/abc123XYZ/edit" in joined, joined)
        lines.clear()
        app.v_monetize.set(False)
        app.log_monetize_note("https://www.youtube.com/watch?v=abc123XYZ")
        check("끄면 안내 없음", not lines, lines)
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


# ================================================================ 5) 받기 폴더 + 링크 지우기
def test_download_folder_and_clear():
    section("5) 받기 폴더 + 목록 지우기 — 폴더 지정 · 지우면 링크 칸도 빔")
    tmp = Path(tempfile.mkdtemp(prefix="sm211_dl_"))
    custom = tmp / "내려받은영상"
    got = sm.download_dir(folder=str(custom))
    check("폴더 지정 — 그 폴더를 씀", got == custom and custom.is_dir(), str(got))
    default = sm.download_dir(base=tmp)
    check("기본 — base/유튜브", default == tmp / "유튜브", str(default))

    import tkinter as tk
    mod = t201.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp2 = Path(tempfile.mkdtemp(prefix="sm211_dl2_"))
        mod.STATE_FILE = tmp2 / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp2 / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        t201.pump(root, 60)
        check("앱 기본 — 받기 폴더 표시가 기본", app.v_ytdl_dir_text.get() == "입력/유튜브",
              app.v_ytdl_dir_text.get())
        # 폴더 바꾸기 — 대화상자를 흉내 냅니다.
        real_askdir = mod.filedialog.askdirectory
        picked = tmp2 / "받은곳"
        mod.filedialog.askdirectory = lambda **kw: str(picked)
        try:
            app.pick_ytdl_dir()
        finally:
            mod.filedialog.askdirectory = real_askdir
        check("폴더 바꾸기 — 값이 바뀜", app.v_ytdl_dir.get() == str(picked),
              app.v_ytdl_dir.get())
        check("폴더 바꾸기 — 표시도 바뀜(끝부분만 짧게)",
              app.v_ytdl_dir_text.get().endswith("받은곳"),
              app.v_ytdl_dir_text.get())
        check("폴더 바꾸기 — 받은 곳으로 받음",
              sm.download_dir(folder=(app.v_ytdl_dir.get() or "").strip() or None) == picked)

        # 16:9 탭 — 목록 지우기 때 링크 칸도 빕니다.
        app.set_mode("land")
        t201.pump(root, 40)
        lp = app.land_panel
        lp.v["video"].set(str(tmp2 / "원본.mp4"))
        lp.v["url"].set("https://youtu.be/abc123")
        lp.clear_video()
        check("16:9 지우기 — 영상 칸 빔", lp.v["video"].get() == "", lp.v["video"].get())
        check("16:9 지우기 — 링크 칸 빔", lp.v["url"].get() == "", lp.v["url"].get())

        # 쇼츠 탭 — App 목록 지우기 때 링크 칸도 빕니다.
        app.set_mode("shorts")
        t201.pump(root, 40)
        app.v_video.set(str(tmp2 / "원본2.mp4"))
        app.v_url.set("https://youtu.be/def456")
        ok = app.clear_video_list(quiet=True)
        check("쇼츠 지우기 — 됨", ok is True, ok)
        check("쇼츠 지우기 — 영상 칸 빔", app.v_video.get() == "", app.v_video.get())
        check("쇼츠 지우기 — 링크 칸 빔", app.v_url.get() == "", app.v_url.get())
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


def main():
    print("쇼츠 메이커 v2.1.1 검사")
    prev.main()
    print()
    test_ffplay_fix()
    test_logo_buttons()
    test_monetize_default()
    test_download_folder_and_clear()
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
