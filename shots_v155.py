# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.5 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh python shots_v155.py 1440x900

  찍는 것 (shots_v155/<폭>/ 폴더)
    1_쇼츠_2단_Cohere.png        — 쇼츠 말자막 카드, Cohere Nano 를 골랐을 때
    2_쇼츠_3단_Cohere.png        — 3단(좁은 칸)에서도 줄이 넘치지 않는지
    3_가로_2단_Cohere.png        — 16:9 말자막 카드
    4_가로_3단_Cohere.png        — 3단 가운데 칸
    5_쇼츠_2단_Whisper.png       — Whisper 로 되돌리면 모델 칸이 다시 열림
    6_쇼츠_2단_Cohere_전체.png   — 화면 전체(배치가 깨지지 않았는지)
    7_가로_3단_전체.png          — 16:9 3단 화면 전체
"""
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V155_OUT") or (HERE / "shots_v155"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V155_SIZE", "1440x900")
OUT = OUT / SIZE.split("x")[0]
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm155_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm155_shots", loader)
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
    import cohere_stt as stt
    import shorts_maker as sm

    tmp = OUT / "state"
    tmp.mkdir(parents=True, exist_ok=True)
    state = tmp / "창설정.json"
    if state.exists():
        state.unlink()
    mod.STATE_FILE = state
    state.write_text('{"tab": "shorts", "layout": "2"}', encoding="utf-8")
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")
    pump(root, 60)

    def shot(name, crop_window=True):
        pump(root, 30)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        if crop_window:
            x, y = root.winfo_rootx(), root.winfo_rooty()
            im = im.crop((x, y, x + root.winfo_width(), y + root.winfo_height()))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    def shot_widget(widget, name, pad=6):
        pump(root, 20)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        w, h = widget.winfo_width(), widget.winfo_height()
        path = OUT / name
        im.crop((max(0, x - pad), max(0, y - pad), x + w + pad, y + h + pad)).save(path)
        print("saved", path)
        return path

    def scroll_to(widget):
        try:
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
            y = widget.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
            c.yview_moveto(max(0.0, min(0.98, (y - 30) / total)))
            pump(root, 25)
        except Exception as e:
            print("scroll fail", e)

    def card_widget(key, ref=None):
        def has(w, target, depth=0):
            if w is target:
                return True
            if depth > 6:
                return False
            try:
                for child in w.winfo_children():
                    if has(child, target, depth + 1):
                        return True
            except Exception:
                pass
            return False
        for row in (getattr(app, "_cards_ui", {}) or {}).get(key) or []:
            outer = row.get("outer") if isinstance(row, dict) else None
            if outer is None:
                continue
            if ref is None or has(outer, ref):
                return outer
        return None

    def wait_env():
        for _ in range(40):
            if "확인 중" not in (app.l_model_note.cget("text") if hasattr(app, "l_model_note") else ""):
                break
            pump(root, 10)

    saved = []
    # 1) 쇼츠 2단 — Cohere Nano
    app.v_engine.set(stt.LABEL["cohere-nano"])
    app.on_engine()
    pump(root, 40)
    wait_env()
    card = card_widget("subtitle", app.cb_engine)
    if card is not None:
        scroll_to(card)
        saved.append(shot_widget(card, "1_쇼츠_2단_Cohere.png"))
    saved.append(shot("6_쇼츠_2단_Cohere_전체.png"))

    # 2) 쇼츠 3단 (좁은 칸)
    app.layout = "3"
    try:
        app.v_layout.set("3")
    except Exception:
        pass
    app._rebuild_mode_ui()
    pump(root, 80)
    wait_env()
    card = card_widget("subtitle", app.cb_engine)
    if card is not None:
        scroll_to(card)
        saved.append(shot_widget(card, "2_쇼츠_3단_Cohere.png"))

    # 3) 가로 2단
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("land")
    app._rebuild_mode_ui()
    pump(root, 80)
    p = app.land_panel
    if p is not None:
        card = card_widget("subtitle", p.cb_engine)
        if card is not None:
            scroll_to(card)
            saved.append(shot_widget(card, "3_가로_2단_Cohere.png"))
    # 4) 가로 3단
    app.layout = "3"
    try:
        app.v_layout.set("3")
    except Exception:
        pass
    app._rebuild_mode_ui()
    pump(root, 90)
    p = app.land_panel
    if p is not None:
        try:
            app.split3_land = [0.30, 0.72]
            app._place_sash(redraw=False)
            pump(root, 60)
        except Exception as e:
            print("split fail", e)
        card = card_widget("subtitle", p.cb_engine)
        if card is not None:
            scroll_to(card)
            saved.append(shot_widget(card, "4_가로_3단_Cohere.png"))
        saved.append(shot("7_가로_3단_전체.png"))

    # 5) Whisper 로 되돌리기
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("shorts")
    app._rebuild_mode_ui()
    pump(root, 80)
    app.v_engine.set(stt.LABEL["whisper"])
    app.on_engine()
    pump(root, 60)
    card = card_widget("subtitle", app.cb_engine)
    if card is not None:
        scroll_to(card)
        saved.append(shot_widget(card, "5_쇼츠_2단_Whisper.png"))

    print(f"사진 {len(saved)}장 → {OUT}")
    try:
        root.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    main()
