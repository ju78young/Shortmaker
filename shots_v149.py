# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.9 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/.aptwork/xrun.sh python shots_v149.py            # 기본 1440x900
    XRUN_SIZE=1366x768x24 sh /workspace/.aptwork/xrun.sh python shots_v149.py 1366x768

  찍는 것 (shots_v149/ 폴더)
    1_가로2단.png · 2_가로3단.png      — 구간 줄의 [시작 ▶][끝 ▶] 가 보이는지
    3_기사창_2단.png · 4_기사창_3단.png — 기사 입력창 아래 [저장][취소] 가 다 보이는지
    5_유튜브탭.png                     — [📁 인증키 찾기] 단추
    6_쇼츠탭.png                       — 쇼츠 탭 구간 줄
    7_가로_패턴없음.png                — 패턴 줄이 사라졌는지(카드가 짧아짐)
"""
import importlib.util
import os
import sys
import time
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V149_OUT") or (HERE / "shots_v149"))
OUT.mkdir(parents=True, exist_ok=True)
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V149_SIZE", "1440x900")


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm149_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm149_shots", loader)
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
    state = OUT / "창설정.json"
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
        """위젯 하나가 화면에 보이는 그대로 (구간 카드가 잘리지 않는지)"""
        pump(root, 20)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        w, h = widget.winfo_width(), widget.winfo_height()
        path = OUT / name
        im.crop((max(0, x - pad), max(0, y - pad), x + w + pad, y + h + pad)).save(path)
        print("saved", path)
        return path

    def scroll_to(widget, canvas):
        """왼쪽 칸 캔버스를 그 위젯이 보이게 스크롤"""
        try:
            canvas.update_idletasks()
            bbox = canvas.bbox("all")
            total = (bbox[3] - bbox[1]) if bbox else 0
            if total <= 0:
                return
            y = widget.winfo_rooty() - canvas.winfo_rooty() + canvas.canvasy(0)
            canvas.yview_moveto(max(0.0, min(0.98, (y - 30) / total)))
            pump(root, 25)
        except Exception as e:
            print("scroll fail", e)

    saved = []
    for layout, name in (("2", "1_가로2단.png"), ("3", "2_가로3단.png")):
        app.layout = layout
        try:
            app.v_layout.set(layout)
        except Exception:
            pass
        app.set_mode("land")
        app._rebuild_mode_ui()
        pump(root, 60)
        p = app.land_panel
        if p is not None:
            p.v["s1_start"].set("13:48")
            p.v["s1_end"].set("14:35")
            p.v["s2_start"].set("26:10")
            pump(root, 30)
        saved.append(shot(name))
        # 구간 카드만 크게 — [시작 ▶] [끝 ▶] 가 잘리지 않고 보이는지
        try:
            info = (app._cards_ui.get("segment") or [])[0]
            outer = info.get("outer") or info.get("body")
            if layout == "2":
                scroll_to(outer, getattr(app, "lcanvas", None))
            saved.append(shot_widget(outer, "1b_구간카드_" + layout + "단.png"))
        except Exception as e:
            print("card shot fail", e)
        try:
            if layout == "2" and getattr(app, "lcanvas", None) is not None:
                app.lcanvas.yview_moveto(0.0)
                pump(root, 20)
        except Exception:
            pass

    # 기사 입력창 — 화면 전체를 찍어 아래가 잘리지 않는지 본다
    for layout, name in (("2", "3_기사창_2단.png"), ("3", "4_기사창_3단.png")):
        app.layout = layout
        try:
            app.v_layout.set(layout)
        except Exception:
            pass
        app.set_mode("land")
        app._rebuild_mode_ui()
        pump(root, 60)
        p = app.land_panel
        if p is None:
            continue
        p.set_article(1, "기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다.\n"
                         "ubc뉴스 홍길동입니다")
        try:
            dlg = mod.mode_ui.ArticleDialog(p, 1)
            pump(root, 40)
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            path = OUT / name
            im.save(path)
            print("saved", path, im.size, "footer", dlg.footer_visible())
            saved.append(path)
            dlg.win.destroy()
        except Exception as e:
            print("dialog fail", e)

    # 유튜브 탭
    app.set_mode("yt")
    pump(root, 40)
    saved.append(shot("5_유튜브탭.png"))

    # 쇼츠 탭
    app.set_mode("shorts")
    pump(root, 40)
    saved.append(shot("6_쇼츠탭.png"))

    # 가로 탭 — 패턴 줄이 사라진 모습
    app.set_mode("land")
    pump(root, 40)
    saved.append(shot("7_가로_패턴없음.png"))
    root.destroy()
    print("done", len(saved))


if __name__ == "__main__":
    main()
