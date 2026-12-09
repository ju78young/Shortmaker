# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.1 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm_env.sh 1920x1200 144 python shots_v201.py 1920x1200

  찍는 것 (shots_v201/<폭>x<높이>/ 폴더)
    1_유튜브_전체.png    — 유튜브 연결 탭 (표가 카드를 채우고 글자가 잘리지 않는지)
    2_유튜브_표.png      — 완성 목록 표만
    3_쇼츠_전체.png      — 쇼츠 제작 탭
    4_가로_전체.png      — 가로 영상 편집 탭
    5_썸네일_전체.png    — 썸네일 제작 탭
    6_레이아웃.png       — 배치 편집 창
"""
import importlib
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT0 = Path(os.environ.get("SHOTS_V201_OUT") or (HERE / "shots_v201"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V201_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else ""
TAG = f"{SIZE}" + (f"_{DPI}dpi" if DPI else "")
OUT = OUT0 / TAG
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm201_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm201_shots", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        _t.sleep(pause)


def main():
    import tkinter as tk
    from PIL import ImageGrab

    mod = load_app()
    import shorts_maker as sm

    tmp = OUT / "state"
    tmp.mkdir(parents=True, exist_ok=True)
    state = tmp / "창설정.json"
    if state.exists():
        state.unlink()
    mod.STATE_FILE = state
    state.write_text('{"tab": "yt", "layout": "2"}', encoding="utf-8")
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")
    pump(root, 80)
    print("ui scale", app.ui, "screen", sw, sh)

    tree = getattr(app, "tree_yt", None)
    if tree is not None:
        for i in range(1, 8):
            iid = tree.insert("", "end", values=(
                f"{3 + i}분_아나운서 (여러드 것)_{i}.mp4", "완성 (업로드 전)", "-"))
            app.yt_paths[iid] = f"/tmp/x{i}.mp4"
        try:
            app._size_yt_cols()
        except Exception:
            pass

    def shot(name, widget=None, pad=6):
        pump(root, 30)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        w = widget or root
        x, y = w.winfo_rootx(), w.winfo_rooty()
        im = im.crop((max(0, x - pad), max(0, y - pad),
                      x + w.winfo_width() + pad, y + w.winfo_height() + pad))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    shot("1_유튜브_전체.png")
    if getattr(app, "tree_yt", None) is not None:
        shot("2_유튜브_표.png", app.tree_yt, pad=10)

    app.set_mode("shorts")
    pump(root, 70)
    shot("3_쇼츠_전체.png")
    app.set_mode("land")
    pump(root, 70)
    shot("4_가로_전체.png")
    app.set_mode("thumb")
    pump(root, 70)
    shot("5_썸네일_전체.png")
    app.set_mode("short" + "s")
    pump(root, 40)
    try:
        win = app.open_layout_editor()
        pump(root, 50)
        top = tk.Toplevel(app.root)
        shot("6_레이아웃.png", win if win is not None else top)
    except Exception as e:
        print("레이아웃 창 사진 실패", e)

    # ---- 잘림 점검
    bad = []

    def walk(w):
        try:
            if not w.winfo_ismapped():
                return
            cls = w.winfo_class()
            txt = ""
            try:
                txt = str(w.cget("text"))[:50]
            except Exception:
                pass
            rw, rh = w.winfo_reqwidth(), w.winfo_reqheight()
            aw, ah = w.winfo_width(), w.winfo_height()
            if cls in ("Label", "Button", "TButton", "Checkbutton", "TCheckbutton",
                       "Radiobutton", "TRadiobutton", "Entry", "TEntry"):
                if rh - ah >= 3 or rw - aw >= 3:
                    bad.append((cls, txt, f"{aw}x{ah}", f"{rw}x{rh}"))
            for c in w.winfo_children():
                walk(c)
        except Exception:
            pass

    walk(root)
    print("---- 잘림 의심", len(bad))
    for b in bad:
        print("  ", b)
    root.destroy()


if __name__ == "__main__":
    main()
