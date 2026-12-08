# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.1 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh python shots_v151.py 1440x900
    sh /workspace/work/sm150_env1920.sh python shots_v151.py 1920x1200

  찍는 것 (shots_v151/<크기>/ 폴더)
    1_첫구간규칙_2단.png      — 첫 구간 오프닝 규칙(조건 3개: 최소 시각·선행 문구·시작 인사)
    2_첫구간규칙_3단.png      — 좁은 3단에서도 잘리지 않는지
    3_썸네일_2줄_폰트.png     — 제목 1줄·2줄 입력칸 + 글꼴(배달의민족 주아체) 드롭다운
    4_원본영상_파일명_2단.png — 고른 파일 이름이 크게(경로만 보이던 문제)
    5_원본영상_파일명_3단.png — 3단에서도 파일 이름이 잘리지 않는지
"""
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V151_OUT") or (HERE / "shots_v151"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V151_SIZE", "1440x900")
OUT = OUT / SIZE.split("x")[0]
OUT.mkdir(parents=True, exist_ok=True)

LONG_NAME = "20261208_울산방송_저녁뉴스_본방송_녹화본_최종.mp4"
LONG_PATH = "/Users/a2/Documents/Shortmaker/입력/" + LONG_NAME


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm151_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm151_shots", loader)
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

    def scroll_to(widget, canvas=None):
        try:
            c = canvas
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

    def card_widget(key):
        info = (getattr(app, "_cards_ui", {}) or {}).get(key) or []
        if isinstance(info, dict):
            info = [info]
        for it in info:
            outer = it.get("outer") or it.get("body")
            if outer is not None:
                return outer
        return None

    saved = []
    # 1·2) 첫 구간 오프닝 규칙 — 2단 / 3단
    for layout, name in (("2", "1_첫구간규칙_2단.png"), ("3", "2_첫구간규칙_3단.png")):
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
        try:
            p.v["첫규칙"].set(True)
            p.v["첫규칙최소사용"].set(True)
            p.v["첫규칙최소시각"].set("1:05")
            p.v["첫규칙시보사용"].set(True)
            p.v["첫규칙시보"].set("현재시각을 알려드립니다")
            p.v["첫규칙멘트사용"].set(True)
            p.v["첫규칙멘트"].set("여러분 안녕하십니까")
            p._sync_opening_rule()
        except Exception as e:
            print("rule set fail", e)
        pump(root, 30)
        vcard = card_widget("segment")
        if vcard is not None:
            if layout == "2":
                scroll_to(vcard, getattr(app, "lcanvas", None))
            saved.append(shot_widget(vcard, f"1b_구간카드_규칙_{layout}단.png"))
        saved.append(shot(name))
        if layout == "3":
            try:
                scroll_to(getattr(p, "e_open_min", p.seg_host))
                saved.append(shot("2b_규칙_3단_확대.png"))
            except Exception as e:
                print("scroll3 fail", e)

    # 3) 썸네일 — 제목 1줄·2줄 + 글꼴
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("thumb")
    pump(root, 80)
    tp = getattr(app, "thumb_panel", None)
    if tp is not None:
        try:
            keys = list(getattr(app, "fonts", {}) or {})
            zua = next((k for k in keys if "주아" in k or "BMJUA" in k.upper()), keys[0] if keys else "")
            if zua:
                tp.v["fontkey"].set(zua)
            tp.v["title1"].set("부산 앞바다 어선 침몰")
            tp.v["title2"].set("해경 구조 현장")
            tp._sync_title_fit()
        except Exception as e:
            print("thumb set fail", e)
        pump(root, 60)
        holder = getattr(tp, "e_title1", None)
        if holder is not None:
            scroll_to(holder, getattr(app, "lcanvas", None))
        saved.append(shot("3_썸네일_2줄_폰트.png"))
        try:
            card = holder.master if holder is not None else None
            if card is not None:
                saved.append(shot_widget(card, "3b_제목칸_글꼴.png"))
        except Exception as e:
            print("thumb crop fail", e)

    # 4·5) 원본 영상 — 파일 이름 크게 (2단 / 3단)
    for layout, name in (("2", "4_원본영상_파일명_2단.png"), ("3", "5_원본영상_파일명_3단.png")):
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
        try:
            p.v["video"].set(LONG_PATH)          # 파일이 없어도 이름 표시는 그대로 보입니다
            p._sync_video_name()
            p.l_dur.configure(text="길이 16:28 · 1920x1080")
        except Exception as e:
            print("video set fail", e)
        pump(root, 40)
        card = card_widget("video")
        if card is not None:
            if layout == "2":
                scroll_to(card, getattr(app, "lcanvas", None))
            saved.append(shot_widget(card, f"4b_원본영상카드_{layout}단.png"))
        saved.append(shot(name))

    # 6) 쇼츠 탭(9:16) 파일 카드도 같은 방식인지
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("shorts")
    pump(root, 80)
    try:
        app.v_video.set(LONG_PATH)
        app._sync_video_name()
    except Exception as e:
        print("shorts video set fail", e)
    pump(root, 30)
    try:
        card = (getattr(app, "_cards_ui", {}) or {}).get("files") or []
        outer = (card[0] or {}).get("outer") if card else None
        if outer is not None:
            saved.append(shot_widget(outer, "6b_쇼츠_파일카드.png"))
    except Exception as e:
        print("shorts card shot fail", e)
    saved.append(shot("6_쇼츠_파일명.png"))

    # 7) 유튜브 자동발행 단추 — 쇼츠 탭(ON) · 16:9 탭(OFF)
    app.set_mode("shorts")
    pump(root, 80)
    try:
        app.v_yt.set(True)
        app._paint_autopub()
    except Exception as e:
        print("autopub on fail", e)
    pump(root, 20)
    try:
        bar = app.bottombar
        saved.append(shot_widget(bar, "7_자동발행_단추_쇼츠.png"))
    except Exception as e:
        print("autopub shot fail", e)
    saved.append(shot("7_자동발행_ON_쇼츠.png"))
    app.set_mode("land")
    pump(root, 80)
    try:
        app.v_yt.set(False)
        app._paint_autopub()
    except Exception as e:
        print("autopub off fail", e)
    pump(root, 20)
    try:
        saved.append(shot_widget(app.bottombar, "7b_자동발행_단추_16-9_OFF.png"))
    except Exception as e:
        print("autopub off shot fail", e)
    saved.append(shot("7c_자동발행_OFF_16-9.png"))

    # 8) AUTO 모드 상태 — 감시 중 → 새 파일 감지 → 처리 중
    import shutil
    import watcher as _w
    real_wait, real_poll = _w.DEFAULT_WAIT, _w.DEFAULT_POLL
    try:
        _w.DEFAULT_WAIT, _w.DEFAULT_POLL = 0.4, 0.3
        wd = OUT / "state" / "감시"
        wd.mkdir(parents=True, exist_ok=True)
        for f in wd.glob("*"):
            if f.is_file():
                f.unlink()
        app.v_watch_dir.set(str(wd))
        app.v_watch.set(True)
        app.toggle_watch()
        pump(root, 30)
        saved.append(shot_widget(app.land_panel.auto_bar, "8a_AUTO_감시중.png"))
        saved.append(shot("8_AUTO_감시중.png"))
        try:
            app.land_panel.start = lambda *a, **k: app.log("  · (사진용) 16:9 제작은 시작하지 않았습니다")
        except Exception:
            pass
        shutil.copy2(HERE / "아이콘.png", wd / "20261208_저녁뉴스_본방송.mp4")
        for _ in range(120):
            root.update()
            _t.sleep(0.1)
            if "처리 중" in app.v_watch_state.get():
                break
        pump(root, 20)
        saved.append(shot_widget(app.land_panel.auto_bar, "8b_AUTO_처리중.png"))
        saved.append(shot("8c_AUTO_처리중.png"))
        app.v_watch.set(False)
        app.toggle_watch()
        pump(root, 10)
    except Exception as e:
        print("auto shot fail", e)
    finally:
        _w.DEFAULT_WAIT, _w.DEFAULT_POLL = real_wait, real_poll

    root.destroy()
    print("done", len(saved))


if __name__ == "__main__":
    main()
