# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.1 검사 — 16인치 노트북 UI · 표 잘림 · [🧹 목록 지우기]

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v201.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v2.0.1 · 릴리즈 노트 · 버전 이력 · README
    2) 표(Treeview) 줄 높이 — 96dpi·150% 배율 모두에서 글자 높이보다 큰지
    3) 완성 목록 — 8줄 이상 · 세로 스크롤바 · 카드를 채우는지
    4) 화면 잘림 — 1280×800(작은 창)에서 위 막대·탭 줄·아래 줄·카드에 잘린 글자가 없는지
    5) [🧹 목록 지우기] — 두 탭에서 원본만 놓고 기사·구간은 그대로 두는지
    6) [⚙ 레이아웃] 창 크기가 화면 배율을 따라가는지
    7) 사진(shots_v201) — 네 해상도 폴더에 파일이 있는지
"""
import importlib
import importlib.util
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v200 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402

SHOTS = HERE / "shots_v201"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm201_test", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm201_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def pump(root, n=30, pause=0.02):
    for _ in range(n):
        root.update()
        time.sleep(pause)


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.0.1 · 릴리즈 노트 · 버전 이력 · README")
    check("APP_VERSION = 2.0.1 이상", sm.APP_VERSION in ("2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    notes = HERE / "docs/release-notes-v2.0.1.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        check("노트 — 16인치·배율", "16인치" in t and "150%" in t)
        check("노트 — 표 줄 높이", "줄 높이" in t or "rowheight" in t)
        check("노트 — 목록 지우기", "목록 지우기" in t)
        check("노트 — 완성 목록", "완성된 쇼츠" in t)
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.0.1", "| v2.0.1 |" in vh)
    check("버전 이력 — UI 잘림", "줄 높이" in vh)
    readme = text_of("README.md")
    check("README 제목 v2.0.1 이상", readme.splitlines()[0].rstrip().endswith(("v2.0.1", "v2.0.2", "v2.0.3", "v2.0.4", "v2.1.0", "v2.1.1", "v2.1.2", "v2.1.3", "v2.1.4", "v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README — 목록 지우기", "목록 지우기" in readme)
    code = text_of("ShortsMaker.pyw")
    check("코드 — 표 줄 높이 계산", 'tv_font.metrics("linespace")' in code)
    check("코드 — 목록 지우기 함수", "def clear_video_list" in code)
    mui = text_of("mode_ui.py")
    check("mode_ui — 목록 지우기 단추", "목록 지우기" in mui and "def clear_video" in mui)
    le = text_of("layout_editor.py")
    check("배치 편집 — 배율 창 크기", "int(900 * u)" in le)


# ================================================================ 4) 잘림 점검 도구
def clipped(root, skip_texts=()):
    """화면에 보이는 글자 위젯 중 필요한 크기보다 배정된 크기가 작은 것"""
    bad = []

    def walk(w):
        try:
            if not w.winfo_ismapped():
                return
            cls = w.winfo_class()
            txt = ""
            try:
                txt = str(w.cget("text"))
            except Exception:
                txt = ""
            if cls in ("Label", "Button", "TButton", "Checkbutton", "TCheckbutton",
                       "Radiobutton", "TRadiobutton", "Entry", "TEntry"):
                if txt and not any(s in txt for s in skip_texts):
                    if (w.winfo_reqheight() - w.winfo_height() >= 3 or
                            w.winfo_reqwidth() - w.winfo_width() >= 3):
                        bad.append((cls, txt[:40], f"{w.winfo_width()}x{w.winfo_height()}",
                                    f"{w.winfo_reqwidth()}x{w.winfo_reqheight()}"))
            for c in w.winfo_children():
                walk(c)
        except Exception:
            pass

    walk(root)
    return bad


# ================================================================ 2·3·5·6) 화면
def test_screen():
    section("2) 표 줄 높이 · 3) 완성 목록 · 4) 잘림 · 5) 목록 지우기 · 6) 배치 편집")
    import tkinter as tk
    from tkinter import ttk
    import tkinter.font as tkfont

    mod = load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm201_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "yt", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        pump(root, 60)
        check("앱이 뜸", app.mode == "yt", app.mode)

        # ---- 2) 표 줄 높이 (지금 배율)
        style = ttk.Style()
        rh = int(float(str(style.lookup("Treeview", "rowheight")).replace("pixels", "").strip() or 0))
        f12 = tkfont.Font(family="맑은 고딕", size=12)
        line = int(f12.metrics("linespace"))
        check("표 줄 높이 ≥ 글자 높이 + 여백", rh >= line + app.px(6), f"rowheight={rh} line={line}")
        check("표 글꼴이 잡혀 있음", bool(style.lookup("Treeview", "font")), style.lookup("Treeview", "font"))
        heading_pad = str(style.lookup("Treeview.Heading", "padding"))
        check("표 머리 여백", heading_pad not in ("", "0"), heading_pad)

        # 화면 배율을 150% 로 바꾸면 줄 높이도 커지는지
        old_scaling = root.tk.call("tk", "scaling")
        try:
            root.tk.call("tk", "scaling", 144 / 72.0)
            app._styles()
            pump(root, 5)
            rh150 = int(float(str(style.lookup("Treeview", "rowheight"))
                               .replace("pixels", "").strip() or 0))
            line150 = int(f12.metrics("linespace"))
            check("150% — 줄 높이도 커짐", rh150 > rh or rh150 >= 45, f"{rh} → {rh150}")
            check("150% — 줄 높이 ≥ 글자 높이", rh150 >= line150 + 4, f"{rh150} vs {line150}")
        finally:
            try:
                root.tk.call("tk", "scaling", old_scaling)
                app._styles()
                pump(root, 5)
            except Exception:
                pass

        # ---- 3) 완성 목록
        tree = app.tree_yt
        check("완성 목록 있음", tree is not None)
        check("기본 8줄", int(float(tree.cget("height"))) >= 8, tree.cget("height"))
        check("세로 스크롤바", getattr(app, "sb_yt", None) is not None and
              bool(app.sb_yt.winfo_manager()))
        for i in range(1, 8):
            iid = tree.insert("", "end", values=(f"{3 + i}분_아나운서 (여러드 것)_{i}.mp4",
                                                 "완성 (업로드 전)", "-"))
            app.yt_paths[iid] = f"/tmp/x{i}.mp4"
        pump(root, 20)
        app._size_yt_cols()
        pump(root, 10)
        cols = {c: tree.column(c, "width") for c in ("file", "state", "link")}
        check("파일 칸이 넓음", cols["file"] >= app.px(150), cols)
        check("칸 합이 표 폭을 넘지 않음", sum(cols.values()) <= tree.winfo_width() + app.px(6),
              f"{sum(cols.values())} vs {tree.winfo_width()}")
        fnt = tkfont.Font(family="맑은 고딕", size=12)
        need_state = fnt.measure("완성 (업로드 전)") + 20
        check("상태 칸이 글자를 담음", cols["state"] >= need_state or cols["file"] > tree.winfo_width() * 0.5,
              f"{cols['state']} vs {need_state}")
        check("표가 카드를 채움", tree.winfo_height() >= app.px(8 * 30), 
              f"{tree.winfo_height()} ({tree.winfo_height() / max(1, rh):.1f}줄)")

        # ---- 4) 잘림 (유튜브 탭)
        bad = clipped(root)
        check("유튜브 탭 — 잘린 글자 없음", not bad, bad[:4])
        for mode in ("shorts", "land", "thumb"):
            app.set_mode(mode)
            pump(root, 40)
            bad = clipped(root)
            check(f"{mode} 탭 — 잘린 글자 없음", not bad, bad[:4])

        # 창을 조금 더 좁혀도(960 논리폭) 위 막대가 깨지지 않는지
        root.geometry("1100x700+0+0")
        pump(root, 40)
        app.set_mode("yt")
        pump(root, 30)
        bad = clipped(root)
        check("좁은 창 — 잘린 글자 없음", not bad, bad[:4])
        check("좁은 창 — [⚙ 레이아웃] 이 살아 있음", app.b_layout_open.winfo_ismapped() == 1)
        root.geometry("1280x800+0+0")
        pump(root, 30)

        # ---- 5) 목록 지우기
        app.busy = True
        app.setup_running = False
        check("제작 중에는 막힘", app.clear_video_list(quiet=True) is False)
        app.busy = False
        app.set_mode("shorts")
        pump(root, 40)
        fake = str(tmp / "원본.mp4")
        app.v_video.set(fake)
        app.cmd.delete("1.0", "end")
        app.cmd.insert("1.0", "0:10-0:40 첫 구간")
        pump(root, 20)
        ok = app.clear_video_list(quiet=True)
        pump(root, 20)
        check("쇼츠 — 지우기 성공", ok is True)
        check("쇼츠 — 원본 경로 비움", app.v_video.get() == "", app.v_video.get())
        check("쇼츠 — 길이 표시 비움", app.v_dur.get() == "", app.v_dur.get())
        check("쇼츠 — 제작 목록은 그대로", "0:10-0:40" in app.cmd.get("1.0", "end"),
              app.cmd.get("1.0", "end")[:20])
        # 두 탭이 같은 파일을 잡으면 둘 다 놓는지
        app.v_video.set(fake)
        app.set_mode("land")
        pump(root, 40)
        lp = app.land_panel
        lp.v["video"].set(fake)
        pump(root, 10)
        app.set_mode("shorts")
        pump(root, 30)
        app.clear_video_list(quiet=True)
        pump(root, 20)
        check("같은 파일 — 쇼츠도 비움", app.v_video.get() == "", app.v_video.get())
        check("같은 파일 — 가로도 비움", lp.v["video"].get() == "", lp.v["video"].get())
        # 가로 탭에서 지우기
        app.set_mode("land")
        pump(root, 40)
        lp.v["video"].set(fake)
        pump(root, 10)
        ok = app.clear_video_list(quiet=True)
        pump(root, 20)
        check("가로 — 지우기 성공", ok is True)
        check("가로 — 원본 경로 비움", lp.v["video"].get() == "", lp.v["video"].get())

        # 단추가 화면에 있는지
        found = []

        def walk(w):
            try:
                t = str(w.cget("text"))
            except Exception:
                t = ""
            if "목록 지우기" in t and w.winfo_ismapped():
                found.append(t)
            for c in w.winfo_children():
                walk(c)
        walk(root)
        check("가로 탭에 [목록 지우기] 단추", bool(found), found)
        app.set_mode("shorts")
        pump(root, 30)
        found.clear()
        walk(root)
        check("쇼츠 탭에 [목록 지우기] 단추", bool(found), found)

        # ---- 6) 배치 편집 창 크기
        win = app.open_layout_editor()
        pump(root, 40)
        check("배치 편집 창 열림", win is not None)
        if win is not None:
            pump(root, 20)
            gw = int(win.winfo_width())
            check("배치 편집 — 배율만큼 큰 창", gw >= int(900 * app.ui) - 8,
                  f"{gw} (ui={app.ui:.2f})")
            try:
                win.destroy()
            except Exception:
                pass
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


# ================================================================ 8) ffmpeg 두 번째 길
def test_ffmpeg_fallback():
    section("8) ffmpeg — 사내망 대비 릴리즈 파일(두 번째 길)")
    import zipfile
    import bootstrap as bs
    check("릴리즈 자산 주소", "releases/latest/download" in bs.FFMPEG_ASSET_URL, bs.FFMPEG_ASSET_URL)
    check("자산 두 개(ffmpeg·ffprobe)", [a for a, _ in bs.FFMPEG_ASSETS] ==
          ["ffmpeg-only.zip", "ffprobe-only.zip"], bs.FFMPEG_ASSETS)

    tmp = Path(tempfile.mkdtemp(prefix="sm201_ff_"))
    real_dir, real_fetch = bs.FFMPEG_DIR, bs._fetch
    calls = []

    def fake_fetch(url, dest, log, tag="ffmpeg"):
        calls.append(url)
        if "gyan.dev" in url:
            raise OSError("사내망에서 막힘")
        name = "ffmpeg.exe" if "ffmpeg-only" in url else "ffprobe.exe"
        with zipfile.ZipFile(dest, "w") as z:
            z.writestr("bin/" + name, b"MZ" + name.encode())

    try:
        bs.FFMPEG_DIR = tmp / "ffmpeg"
        bs._fetch = fake_fetch
        bs.install_ffmpeg(lambda _m: None)
        check("gyan 실패 뒤 릴리즈로 받음", len(calls) == 3 and "gyan.dev" in calls[0],
              calls)
        check("ffmpeg.exe 놓임", (bs.FFMPEG_DIR / "ffmpeg.exe").is_file())
        check("ffprobe.exe 놓임", (bs.FFMPEG_DIR / "ffprobe.exe").is_file())

        # 둘 다 실패하면 이유를 모아 알려 주는지
        calls.clear()

        def fail_fetch(url, dest, log, tag="ffmpeg"):
            calls.append(url)
            raise OSError("연결 실패")

        bs.FFMPEG_DIR = tmp / "ffmpeg2"
        bs._fetch = fail_fetch
        err = ""
        try:
            bs.install_ffmpeg(lambda _m: None)
        except Exception as e:
            err = str(e)
        check("둘 다 실패 — 오류로 알림", "받지 못했습니다" in err, err[:60])
        check("두 길을 모두 시도", any("gyan.dev" in c for c in calls) and
              any("ffmpeg-only" in c for c in calls), calls)
    finally:
        bs.FFMPEG_DIR, bs._fetch = real_dir, real_fetch


# ================================================================ 7) 사진
def test_shots():
    section("7) 사진 (shots_v201)")
    dirs = ["1440x900_96dpi", "1280x800_96dpi", "1920x1080_120dpi", "1920x1200_144dpi"]
    for d in dirs:
        folder = SHOTS / d
        files = sorted(folder.glob("*.png")) if folder.is_dir() else []
        big = [f for f in files if f.stat().st_size > 5000]
        check(f"사진 {d} — 6장", len(big) >= 6, [f.name for f in files])


def main():
    print("쇼츠 메이커 v2.0.1 검사")
    prev.main()
    print()
    test_version_docs()
    test_screen()
    test_ffmpeg_fallback()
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
