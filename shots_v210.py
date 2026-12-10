# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.0 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh shots_v210.py 1440x900 96

  찍는 것 (shots_v210/)
    1_가로_정밀경계_재생줄.png   — 조작부 [▶ 시작 5초]·[▶ 끝 5초]·[▶ 구간]·[⏹ 정지] + 머리 줄 '미리보기 기준'
    2_가로_얼굴엔진_콤보.png     — 얼굴 인식 카드 `엔진` 콤보(정밀/가벼움)·정밀 상태 줄
    3_뉴스데스크_창.png          — [📰 뉴스데스크 불러오기] 창(목록·리포트만·SKIP 제외)
    4_제목썸네일_비우기.png      — `구간별 제목·썸네일` 카드 머리 [🧹 제목·썸네일 비우기]
    5_도움말_정밀모델.png        — 도움말 → 얼굴 모델(SCRFD·ArcFace 주소·명령)
"""
import importlib.util
import os
import sys
import tempfile
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT0 = Path(os.environ.get("SHOTS_V210_OUT") or (HERE / "shots_v210"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V210_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else "96"
OUT = OUT0 / f"{SIZE}_{DPI}dpi"
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm210_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm210_shots", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: True)
    return mod


def pump(root, n=40, pause=0.02):
    for _ in range(n):
        try:
            root.update()
        except Exception:
            return
        _t.sleep(pause)


def main():
    import tkinter as tk
    from PIL import ImageGrab

    mod = load_app()
    import shorts_maker as sm
    import face_anchor as fa
    import landscape_maker as lm
    import newsdesk_sync as nd

    tmp = Path(tempfile.mkdtemp(prefix="sm210_shots_"))
    state = tmp / "창설정.json"
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()
    lm.save_land_settings({"얼굴엔진": "정밀", "얼굴유사도정밀": 42.0,
                           "뉴스데스크주소": "http://127.0.0.1:8765",
                           "뉴스데스크리포트만": True})
    # 사진용 — 정밀 엔진이 준비된 PC 의 화면을 보여 줍니다(검사는 실제 상태로 합니다)
    real_state = fa.engine_state

    def demo_state(base=None, engine=None):
        st = dict(real_state(base, engine))
        st.update({"엔진": "insightface", "엔진이름": fa.ENGINE_LABEL["insightface"],
                   "정밀준비": True, "준비": True, "등록": 3,
                   "줄": "얼굴 엔진: InsightFace (SCRFD+ArcFace) (정밀 준비 ✓) · OpenCV ✓ · "
                         "YuNet ✓ 227KB · SFace ✓ 36.9MB",
                   "안내": "등록한 얼굴 3장으로 'InsightFace (SCRFD+ArcFace)' — 얼굴이 나오면 "
                          "시작 · 다시 나오면 끝 직전'을 맞춥니다."})
        return st

    fa.engine_state = demo_state
    fa.count = lambda base=None: 3
    faces = []
    try:
        im = __import__("PIL.Image", fromlist=["Image"])
        for i, shade in enumerate(((232, 190, 160), (225, 185, 158), (238, 196, 166))):
            pic = im.new("RGB", (160, 160), shade)
            p = tmp / f"아나운서_{i + 1}.jpg"
            pic.save(p)
            faces.append(p)
    except Exception:
        pass
    fa.registered_photos = lambda base=None: list(faces)

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")
    pump(root, 70)
    app.set_mode("land")
    pump(root, 50)
    lp = app.land_panel
    lp.toggle_adv(True)
    pump(root, 40)

    def ensure_visible(w):
        p = w
        while p is not None:
            try:
                if p.winfo_class() == "Canvas":
                    inner = next((c for c in p.winfo_children()
                                  if c.winfo_class() == "Frame"), None)
                    if inner is not None and inner.winfo_height() > 10:
                        off = w.winfo_rooty() - inner.winfo_rooty()
                        frac = max(0.0, min(1.0, (off - 60) / max(1, inner.winfo_height())))
                        p.yview_moveto(frac)
                        pump(root, 20)
                        return True
                p = p.master
            except Exception:
                break
        return False

    def shot(name, widget=None, pad=6, pad_b=None):
        pump(root, 30)
        w = widget or root
        if widget is not None:
            ensure_visible(widget)
            pump(root, 50)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        x, y = w.winfo_rootx(), w.winfo_rooty()
        right, bottom = x + w.winfo_width(), y + w.winfo_height()

        def deepest(v):
            nonlocal right, bottom
            try:
                right = max(right, v.winfo_rootx() + v.winfo_width())
                bottom = max(bottom, v.winfo_rooty() + v.winfo_height())
                for c in v.winfo_children():
                    if c.winfo_ismapped():
                        deepest(c)
            except Exception:
                pass
        deepest(w)
        x0, y0 = max(0, x - pad), max(0, y - pad)
        pb = pad if pad_b is None else pad_b
        x1, y1 = min(im.size[0], right + pad), min(im.size[1], bottom + pb)
        im = im.crop((x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    # 1) 조작부 — 재생 줄 + 머리 줄 미리보기 기준
    nav = lp._nav.get("frame")
    if nav is not None:
        shot("1_가로_정밀경계_재생줄.png", nav, pad=8, pad_b=8)
    # 2) 얼굴 엔진 콤보
    try:
        shot("2_가로_얼굴엔진_콤보.png", lp.l_face_count.master, pad=10, pad_b=10)
    except Exception as e:
        print("face shot failed:", e)
    # 3) 뉴스데스크 창 — 자료 폴더로 목록을 채워 보여 줌
    try:
        from mode_ui import NewsDeskDialog
        d = NewsDeskDialog(lp)
        pump(root, 40)
        fixture = Path("/workspace/work/sm_newsdesk_data")
        if (fixture / "cuesheets").is_dir():
            items, info = nd.folder_items(fixture, date="2026-12-10", types=nd.REPORT_TYPES,
                                          skip_skip=True)
            d.show_items(items, info)
            d.only_report.set(True)
            d.skip_skip.set(True)
            d.url.set("http://127.0.0.1:8765")
            d.folder.set(str(fixture))
            d.program.set("모닝와이드")
        pump(root, 40)
        shot("3_뉴스데스크_창.png", d, pad=4)
        d.destroy()
    except Exception as e:
        print("newsdesk shot failed:", e)
    # 4) 제목·썸네일 비우기 단추 (카드 머리)
    try:
        body = (getattr(lp, "_card_bodies", {}) or {}).get("segup")
    except Exception:
        body = None
    try:
        if body is None:
            body = lp._segup_box
        head = getattr(body, "_head", None) or (body.master if body is not None else None)
        if head is not None:
            shot("4_제목썸네일_비우기.png", head.master if hasattr(head, "master") else head,
                 pad=6)
    except Exception as e:
        print("clear shot failed:", e)
    # 5) 도움말 — 얼굴 모델
    try:
        app.open_help()
        pump(root, 40)
        win = getattr(app, "_help_win", None)
        if win is not None:
            win.show_tab("얼굴 모델")
            pump(root, 30)
            shot("5_도움말_정밀모델.png", win, pad=4)
            win.destroy()
    except Exception as e:
        print("help shot failed:", e)

    # 잘림 점검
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
                       "Radiobutton", "TRadiobutton", "Entry", "TEntry", "TCombobox"):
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
