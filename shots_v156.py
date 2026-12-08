# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.6 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh shots_v156.py 1440x900

  찍는 것 (shots_v156/<폭>/ 폴더)
    1_가로_AUTO_녹화중.png      — AUTO 바: 🔴 녹화 중 실시간 받아적기 (4:30까지 · 누적 512단어)
    2_가로_AUTO_기사분석.png    — 이어서 📄 기사 분석 중 → 🔍 2차 검증 중
    3_가로_스튜디오보정.png     — 구간 카드의 스튜디오 화면 경계 보정 줄
    4_가로_3단_스튜디오.png     — 3단(좁은 칸)에서도 줄이 잘리지 않는지
    5_가로_전체.png             — 화면 전체(배치가 깨지지 않았는지)
"""
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V156_OUT") or (HERE / "shots_v156"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V156_SIZE", "1440x900")
OUT = OUT / SIZE.split("x")[0]
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm156_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm156_shots", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        _t.sleep(pause)


def scroll_into_view(widget, root):
    c = widget
    while c is not None and c.winfo_class() != "Canvas":
        c = getattr(c, "master", None)
    if c is None:
        return
    c.update_idletasks()
    bbox = c.bbox("all")
    total = (bbox[3] - bbox[1]) if bbox else 0
    if total <= 0:
        return
    ay = widget.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
    c.yview_moveto(max(0.0, min(0.9, (ay - 120) / total)))
    pump(root, 30)


def main():
    import tkinter as tk
    from PIL import ImageGrab

    mod = load_app()
    import shorts_maker as sm
    import landscape_maker as lm

    tmp = OUT / "state"
    tmp.mkdir(parents=True, exist_ok=True)
    state = tmp / "창설정.json"
    if state.exists():
        state.unlink()
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()

    root = None
    try:
        root = tk.Tk()
        app = mod.App(root)
        root.geometry(f"{SIZE}+0+0")
        pump(root, 70)
        app.set_mode("land")
        pump(root, 60)
        p = app.land_panel
        p.v["watch"].set(True)
        app.v_watch.set(True)
        p.refresh_auto_bar()
        pump(root, 12)

        shots = {}

        def grab(name, top=None, bottom=None, pad=8):
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            if top is None:
                x0, y0, x1, y1 = 0, 0, im.width, im.height
            else:
                bottom = bottom or top
                x = min(top.winfo_rootx(), bottom.winfo_rootx())
                y = top.winfo_rooty()
                x2 = max(top.winfo_rootx() + top.winfo_width(),
                         bottom.winfo_rootx() + bottom.winfo_width())
                y2 = bottom.winfo_rooty() + bottom.winfo_height()
                x0, y0 = max(0, x - pad), max(0, y - pad)
                x1, y1 = min(im.width, x2 + pad), min(im.height, y2 + pad)
            path = OUT / name
            im.crop((x0, y0, x1, y1)).save(path)
            shots[name] = path
            print("  ·", path)

        app.set_auto_status("녹화 중", "실시간 받아적기 (4:30까지 · 누적 512단어)",
                            "2026-12-09 06-30-00.mkv")
        pump(root, 14)
        grab("1_가로_AUTO_녹화중.png", p.auto_bar)
        app.set_auto_status("📄 기사 분석 중", "2026-12-09 06-30-00.mkv · 기사 3개",
                            "2026-12-09 06-30-00.mkv")
        pump(root, 12)
        grab("2_가로_AUTO_기사분석.png", p.auto_bar)
        scroll_into_view(p.cb_studio, root)
        grab("3_가로_스튜디오보정.png", p.cb_studio, p.l_stu_hint)
        grab("5_가로_전체.png")
        root.destroy()
        root = None
        # 3단
        state3 = tmp / "창설정3.json"
        state3.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
        mod.STATE_FILE = state3
        root = tk.Tk()
        app3 = mod.App(root)
        root.geometry(f"{SIZE}+0+0")
        pump(root, 80)
        p3 = app3.land_panel
        if p3 is not None:
            scroll_into_view(p3.cb_studio, root)
            grab("4_가로_3단_스튜디오.png", p3.cb_studio, p3.l_stu_hint)
        print("사진", len(shots), "장 →", OUT)
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
