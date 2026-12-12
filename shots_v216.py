# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.6 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh shots_v216.py 1440x900 96
    sh /workspace/work/sm148_env.sh shots_v216.py 1050x760 96

  찍는 것 (shots_v216/<해상도>/)
    1_보정_설정.png       — [⚙ 모델 · 세부 설정] 의 시작·끝 보정 줄(◀ -1초 … +1초 ▶)
    2_큐시트_세가지.png   — 뉴스데스크 창: 🌐 서버 접속 · 📷 사진 선택 · 📂 파일 불러오기 (XML)
    3_사진_읽은표.png     — 사진에서 읽은 표(인쇄 누적·리포트 표시)
    4_줄_고치기.png       — 줄을 두 번 눌렀을 때 고치기 창
    5_화면전체.png        — 앱 전체(가로 영상 편집 탭)
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT0 = Path(os.environ.get("SHOTS_V216_OUT") or (HERE / "shots_v216"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V216_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else "96"
OUT = OUT0 / f"{SIZE}_{DPI}dpi"
OUT.mkdir(parents=True, exist_ok=True)
FFMPEG = "ffmpeg"


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm216_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm216_shots", loader)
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


def make_video(path):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=0x1b3a6b:s=640x360:r=25:d=10",
                    "-f", "lavfi", "-i", "color=c=0x2e7d32:s=640x360:r=25:d=10",
                    "-f", "lavfi", "-i", "color=c=0x555555:s=640x360:r=25:d=3",
                    "-filter_complex",
                    "[0:v]drawbox=x=240:y=90:w=160:h=180:color=0xe0b090:t=fill[a];"
                    "[a][1:v][2:v]concat=n=3:v=1:a=0[out]",
                    "-map", "[out]", "-pix_fmt", "yuv420p", str(path)], check=False)


def main():
    import tkinter as tk
    from PIL import Image, ImageGrab

    mod = load_app()
    import shorts_maker as sm
    import landscape_maker as lm
    import newsdesk_sync as nd

    tmp = Path(tempfile.mkdtemp(prefix="sm216_shots_"))
    state = tmp / "창설정.json"
    layout = "3" if SIZE.startswith("1440") else "2"
    state.write_text('{"tab": "land", "layout": "%s"}' % layout, encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()
    lm.save_land_settings({"복합판단": True, "얼굴단독": False,
                           "시작보정": -0.8, "끝보정": -1.0})
    vid = tmp / "샘플.mp4"
    make_video(vid)

    root = tk.Tk()
    app = mod.App(root)
    sw, sh = (int(v) for v in SIZE.split("x"))
    root.geometry(f"{sw}x{sh}+0+0")
    pump(root, 70)
    app.set_mode("land")
    pump(root, 50)
    lp = app.land_panel
    lp.v["video"].set(str(vid))
    try:
        lp.show_duration()
    except Exception:
        pass
    for i in (1, 2):
        lp.v[f"s{i}_on"].set(True)
        lp.v[f"s{i}_start"].set("0:12" if i == 1 else "0:24")
        lp.v[f"s{i}_end"].set("0:20" if i == 1 else "0:33")
        lp.v[f"yt{i}_title"].set("첫 리포트" if i == 1 else "둘째 리포트")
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
                        pump(root, 25)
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
            pump(root, 30)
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
        # 창(Toplevel)은 창 크기까지만 자릅니다 — 넘치는 내용은 스크롤로 봅니다
        if widget is not None and widget.winfo_toplevel() is widget:
            right = min(right, x + w.winfo_width())
            bottom = min(bottom, y + w.winfo_height())
        x0, y0 = max(0, x - pad), max(0, y - pad)
        pb = pad if pad_b is None else pad_b
        x1, y1 = min(im.size[0], right + pad), min(im.size[1], bottom + pb)
        im = im.crop((x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    # 1) 모델·세부 설정 — 시작·끝 보정
    try:
        import mode_ui as mu
        d = mu.ModelSettingsDialog(lp)
        pump(root, 50)
        shot("1_보정_설정.png", d, pad=4)
        d.destroy()
        pump(root, 10)
    except Exception as e:
        print("settings shot failed:", e)

    # 2) 뉴스데스크 — 불러오기 세 가지
    dlg = None
    try:
        import mode_ui as mu
        dlg = mu.NewsDeskDialog(lp)
        pump(root, 40)
        dlg.status.set("서버에서 [🌐 서버 접속]을 누르거나, [📷 사진 선택]·[📂 파일 불러오기 (XML)]로 "
                       "큐시트를 가져오세요.")
        pump(root, 20)
        shot("2_큐시트_세가지.png", dlg, pad=4)
        # 3) 사진에서 읽은 표
        rows = [{"순번": 1, "제목": "시작타이틀", "구분": "기타", "배지": "타이틀",
                 "길이": 15, "누적": 0, "인쇄누적": 15, "사진": True, "본문": ""},
                {"순번": 2, "제목": "오프닝멘트", "구분": "기타", "배지": "타이틀",
                 "길이": 10, "누적": 15, "인쇄누적": 25, "사진": True, "본문": ""},
                {"순번": 3, "제목": "내일 맑음 2~12도 큰 일교차", "구분": "리포트", "배지": "VCR",
                 "길이": 24, "누적": 25, "인쇄누적": 49, "사진": True, "본문": ""},
                {"순번": 4, "제목": "시의회, 시·교육청 8조 원대 예산", "구분": "리포트",
                 "배지": "VCR", "길이": 27, "누적": 49, "인쇄누적": 76, "사진": True, "본문": ""},
                {"순번": 5, "제목": "김 시장, 지방노동감독 인건비", "구분": "리포트",
                 "배지": "VCR", "길이": 37, "누적": 76, "인쇄누적": 113, "사진": True, "본문": ""},
                {"순번": 6, "제목": "움츠러든 헌혈 발길에 마른 혈병", "구분": "리포트",
                 "배지": "A/VCR R", "길이": 135, "누적": 113, "인쇄누적": 248, "사진": True,
                 "본문": ""},
                {"순번": 7, "제목": "수능 성적표 배부..정시 지원", "구분": "리포트",
                 "배지": "VCR", "길이": 28, "누적": 248, "인쇄누적": 276, "사진": True, "본문": ""}]
        items = nd.build_items(rows, types=())
        dlg.show_photo(items, {"날짜": "2026-12-11", "뉴스": "UBC뉴스오후", "형식": "사진"})
        dlg.numbers.set("3, 4, 5, 6, 7")
        dlg.apply_numbers()
        pump(root, 30)
        shot("3_사진_읽은표.png", dlg, pad=4)
        # 4) 줄 고치기 창
        target = next(i for i in dlg.items if int(i.get("순번") or 0) == 6)
        ed = mu.CueRowEditDialog(dlg, target)
        pump(root, 40)
        shot("4_줄_고치기.png", ed, pad=4)
        ed.destroy()
        pump(root, 10)
    except Exception as e:
        print("newsdesk shot failed:", e)
    finally:
        try:
            if dlg is not None:
                dlg.destroy()
        except Exception:
            pass

    # 5) 앱 전체
    try:
        shot("5_화면전체.png", root, pad=0, pad_b=0)
    except Exception as e:
        print("window shot failed:", e)

    # 잘림 점검 — 단추·체크 글자가 자기 폭보다 큰지
    bad = []

    def walk(w):
        try:
            if not w.winfo_ismapped():
                return
            cls = w.winfo_class()
            txt = ""
            try:
                txt = str(w.cget("text"))[:40]
            except Exception:
                pass
            if cls in ("TButton", "Button", "Checkbutton", "TCheckbutton"):
                rw, aw = int(w.winfo_reqwidth()), int(w.winfo_width())
                if rw - aw >= 3:
                    bad.append((cls, txt, aw, rw))
            for c in w.winfo_children():
                walk(c)
        except Exception:
            pass

    walk(root)
    print("---- 단추 잘림 의심", len(bad))
    for b in bad:
        print("  ", b)
    root.destroy()
    print("done", SIZE)


if __name__ == "__main__":
    main()
