# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.3 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh shots_v203.py 1440x900 96

  찍는 것 (shots_v203/<폭>x<높이>_<dpi>dpi/ 폴더)
    1_가로_복합판단.png   — [🧩 복합 판단] 신호 네 개 · 신호 2개 이상 · 파란 배경 단신
    2_가로_전체.png       — 가로 영상 편집 탭 전체
    3_쇼츠_전체.png       — 쇼츠 제작 탭 전체
    4_도움말_수동설치.png — [? 도움말] → 수동 설치 · 다운로드 주소 (ffmpeg 주소·명령어)
    5_도움말_얼굴모델.png — 도움말 → 얼굴 모델 (YuNet·SFace 주소·폴더)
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
OUT0 = Path(os.environ.get("SHOTS_V203_OUT") or (HERE / "shots_v203"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V203_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else "96"
TAG = f"{SIZE}_{DPI}dpi"
OUT = OUT0 / TAG
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm203_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm203_shots", loader)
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
    try:
        import tests_v202 as t
        from PIL import Image
    except Exception:
        return []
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
    import landscape_maker as lm

    tmp = Path(tempfile.mkdtemp(prefix="sm203_shots_"))
    state = tmp / "창설정.json"
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()
    lm.save_land_settings({"복합판단": True, "복합기사": True, "복합얼굴": True,
                           "복합스튜디오": True, "복합끝멘트": True, "파랑단신": True,
                           "복합채택신호": 2})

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
    print("combo:", lp.combo_options())
    print("hint:", lp.l_combo_hint.cget("text"))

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
            pump(root, 60)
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
        x1, y1 = max(x0 + 2, x1), max(y0 + 2, y1)
        im = im.crop((x0, y0, x1, y1))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    # 1) 복합 판단 칸 (신호 네 개 · 파란 배경 단신)
    shot("1_가로_복합판단.png", lp.l_combo_hint.master, pad=10, pad_b=8)
    # 2) 가로 탭 전체
    shot("2_가로_전체.png")
    # 3) 쇼츠 탭 전체
    app.set_mode("shorts")
    pump(root, 70)
    shot("3_쇼츠_전체.png")

    # 4·5) 도움말 창 — 수동 설치 · 얼굴 모델
    try:
        app.open_help()
        pump(root, 40)
        win = getattr(app, "_help_win", None)
        if win is not None:
            win.show_tab("수동 설치")
            pump(root, 30)
            shot("4_도움말_수동설치.png", win, pad=4)
            win.show_tab("얼굴 모델")
            pump(root, 30)
            shot("5_도움말_얼굴모델.png", win, pad=4)
            win.destroy()
    except Exception as e:
        print("help shot failed:", e)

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
