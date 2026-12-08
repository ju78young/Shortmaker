# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.2 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh python shots_v152.py 1440x900

  찍는 것 (shots_v152/<폭>/ 폴더)
    1_구간카드_2단.png          — 2단에서 구간 줄이 한 줄
    1b_구간카드_2단_카드만.png
    2_구간카드_3단_넓은칸.png   — 3단 가운데 칸을 넓혀 구간·로고·말자막이 한 줄
    2b_로고카드_3단.png
    2c_말자막카드_3단.png
    3_AUTO_감시중.png  … 7_AUTO_꺼짐.png — 단계 표시기(▶ 노랑 · ✓ · 흐림)
    8_미리보기조작부_4열_16-9.png
    8b_미리보기조작부_4열_쇼츠.png
"""
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V152_OUT") or (HERE / "shots_v152"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V152_SIZE", "1440x900")
OUT = OUT / SIZE.split("x")[0]
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm152_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm152_shots", loader)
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
    tmp = OUT / "state"
    tmp.mkdir(parents=True, exist_ok=True)
    state = tmp / "창설정.json"
    if state.exists():
        state.unlink()
    mod.STATE_FILE = state
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")

    def shot(name, crop_window=True):
        pump(root, 30)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        if crop_window:
            x, y = root.winfo_rootx(), root.winfo_rooty()
            w, h = root.winfo_width(), root.winfo_height()
            im = im.crop((x, y, x + w, y + h))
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
            c = None
            w = widget
            while c is None and w is not None:
                if w.winfo_class() == "Canvas":
                    c = w
                    break
                w = getattr(w, "master", None)
            if c is None or widget is None:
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

    def card_widget(key, idx=0):
        info = (getattr(app, "_cards_ui", {}) or {}).get(key) or []
        if isinstance(info, dict):
            info = [info]
        if len(info) > idx:
            return info[idx].get("outer")
        return None

    def use_layout(layout):
        app.layout = layout
        try:
            app.v_layout.set(layout)
        except Exception:
            pass
        app.set_mode("land")
        app._rebuild_mode_ui()
        pump(root, 70)
        return app.land_panel

    saved = []
    # ---- 1) 2단 구간 카드 — 한 줄
    p = use_layout("2")
    if p is not None:
        card = card_widget("segment")
        if card is not None:
            scroll_to(card)
            saved.append(shot_widget(card, "1b_구간카드_2단_카드만.png"))
        saved.append(shot("1_구간카드_2단.png"))

    # ---- 2) 3단 — 가운데 칸을 넓게(0.30 / 0.72) 잡아 한 줄로 보이는지
    p = use_layout("3")
    try:
        app.split3_land = [0.30, 0.72]
        app._place_sash(redraw=False)
        pump(root, 60)
    except Exception as e:
        print("split fail", e)
    if p is not None:
        for key, name in (("segment", "2_구간카드_3단_넓은칸.png"),
                          ("logo", "2b_로고카드_3단.png"),
                          ("subtitle", "2c_말자막카드_3단.png")):
            card = card_widget(key)
            if card is None:
                print("no card", key)
                continue
            if key == "segment":
                scroll_to(card)
            saved.append(shot_widget(card, name))
        saved.append(shot("2d_3단_전체.png"))

    # ---- 3~7) AUTO 단계 표시기 (2단 — 넓은 바)
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("land")
    app._rebuild_mode_ui()
    pump(root, 70)
    p = app.land_panel
    if p is not None:
        try:
            p.v["watch"].set(True)
            app.v_watch.set(True)
        except Exception as e:
            print("watch set fail", e)
        for stage, name in (("감시 중", "3_AUTO_감시중.png"),
                            ("기사 매칭 중", "4_AUTO_기사매칭중.png"),
                            ("구간 자르기 중", "5_AUTO_구간자르기중.png"),
                            ("업로드 중", "6_AUTO_업로드중.png"),
                            ("완료", "7_AUTO_완료.png")):
            try:
                app.set_auto_status(stage, "20261208_저녁뉴스_본방송.mp4" if stage != "감시 중" else "")
            except Exception as e:
                print("set stage fail", stage, e)
            pump(root, 25)
            bar = getattr(p, "auto_bar", None)
            if bar is not None:
                saved.append(shot_widget(bar, name))
                saved.append(shot(f"{name[:-4]}_전체.png"))
        # 끄기
        try:
            app.v_watch.set(False)
            p.v["watch"].set(False)
            p.refresh_auto_bar()
        except Exception:
            pass
        pump(root, 25)
        saved.append(shot_widget(p.auto_bar, "8_AUTO_꺼짐.png"))

    # ---- 8·9) 미리보기 조작부 — 4열
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("land")
    app._rebuild_mode_ui()
    pump(root, 70)
    p = app.land_panel
    if p and p._nav.get("frame") is not None:
        saved.append(shot_widget(p._nav["frame"], "9_미리보기조작부_4열_16-9.png"))
        saved.append(shot("9b_16-9_전체.png"))
    app.set_mode("shorts")
    pump(root, 90)
    nav = getattr(app, "_shorts_nav", None)
    if nav is not None:
        saved.append(shot_widget(nav, "10_미리보기조작부_4열_쇼츠.png"))

    root.destroy()
    print("done", len(saved))


if __name__ == "__main__":
    main()
