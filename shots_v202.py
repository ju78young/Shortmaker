# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.2 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm_env.sh 1440x900 96 shots_v202.py 1440x900 96

  찍는 것 (shots_v202/<폭>x<높이>_<dpi>dpi/ 폴더)
    1_가로_얼굴영역.png  — 세부 옵션을 펼친 얼굴 칸 (등록 장수 · 엔진 상태 · 결과 줄 · 사진)
    2_가로_전체.png      — 가로 영상 편집 탭 전체
    3_쇼츠_전체.png      — 쇼츠 제작 탭 전체
"""
import importlib
import importlib.util
import os
import sys
import tempfile
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT0 = Path(os.environ.get("SHOTS_V202_OUT") or (HERE / "shots_v202"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V202_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else "96"
TAG = f"{SIZE}_{DPI}dpi"
OUT = OUT0 / TAG
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm202_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm202_shots", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        _t.sleep(pause)


def _sample_faces(tmp):
    """미리보기용 얼굴 사진 3장 (tests_v202 의 그림 그리기 재사용)"""
    sys.path.insert(0, str(HERE))
    import tests_v202 as t
    from PIL import Image
    out = []
    for i, shade in enumerate(((232, 190, 160), (225, 185, 158), (238, 196, 166))):
        im = t._draw_face((240, 240), r=70)
        im = Image.blend(im, Image.new("RGB", im.size, shade), 0.15)
        p = tmp / f"아나운서_{i + 1}.jpg"
        im.save(p, quality=92)
        out.append(p)
    return out


def main():
    import tkinter as tk
    from PIL import ImageGrab

    mod = load_app()
    import shorts_maker as sm
    import face_anchor as fa

    tmp = Path(tempfile.mkdtemp(prefix="sm202_shots_"))
    state = tmp / "창설정.json"
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()

    # 화면에 보일 등록 3장 (실제 얼굴 폴더는 건드리지 않습니다)
    faces = _sample_faces(tmp)
    fa.count = lambda base=None: len(faces)
    fa.registered_photos = lambda base=None: list(faces)

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")
    pump(root, 80)
    print("ui scale", app.ui, "screen", sw, sh)

    app.set_mode("land")
    pump(root, 60)
    lp = app.land_panel
    lp.toggle_adv(True)
    pump(root, 50)
    lp._set_face_status("✔ 3장 등록 — [아나운서 얼굴 인식]을 켜면 씁니다.")
    pump(root, 30)
    print("count:", lp.face_count.get())
    print("engine:", lp.face_engine.get())

    def ensure_visible(w):
        """스크롤 칸(Canvas) 안의 위젯이 화면에 보이게 그 칸을 굴립니다"""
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
            pump(root, 60)                       # 스크롤 뒤 화면이 자리를 잡을 때까지
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        x, y = w.winfo_rootx(), w.winfo_rooty()
        # 위젯에 담긴 마지막 자식까지 다 들어오게 (Tk 는 자식이 틀 밖으로 조금 나올 수 있음)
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
        x1, y1 = max(x0 + 2, x1), max(y0 + 2, y1)
        im = im.crop((x0, y0, x1, y1))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    shot("1_가로_얼굴영역.png", lp.face_thumbs.master, pad=12, pad_b=90)
    shot("2_가로_전체.png")
    app.set_mode("shorts")
    pump(root, 70)
    shot("3_쇼츠_전체.png")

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
