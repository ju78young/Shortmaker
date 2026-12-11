# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.5 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh shots_v215.py 1440x900 96
    sh /workspace/work/sm148_env.sh shots_v215.py 1050x760 96

  찍는 것 (shots_v215/)
    1_찾기_체크박스.png   — [✓ 기사/음성] [✓ 얼굴/화면] [⚙ 모델 · 세부 설정]
    2_3단_경계선.png      — 3단 화면 전체(칸 내용과 경계선 사이 여백)
    3_모델_세부설정.png   — 모델·세부 설정 창(얼굴·TransNetV2·음성·세부 값)
    4_뉴스데스크_번호.png — 큐시트 목록(NO·소요·누적·자를 번호)
    5_얼굴_뽑기.png       — 영상에서 얼굴 뽑기 창(후보 그림·체크)
    6_끝화면_뽑기.png     — 영상에서 끝 화면 뽑기 창
    7_앱안_재생.png       — 미리보기 칸 안에서 재생 중(별도 창 없음)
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
OUT0 = Path(os.environ.get("SHOTS_V215_OUT") or (HERE / "shots_v215"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V215_SIZE", "1440x900")
DPI = sys.argv[2] if len(sys.argv) > 2 else "96"
OUT = OUT0 / f"{SIZE}_{DPI}dpi"
OUT.mkdir(parents=True, exist_ok=True)
FFMPEG = "ffmpeg"


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm215_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm215_shots", loader)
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
    """합성 영상 — 앵커(파란 바탕) 10초 + 현장(초록) 10초 + 로고(회색) 3초"""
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

    tmp = Path(tempfile.mkdtemp(prefix="sm215_shots_"))
    state = tmp / "창설정.json"
    # 좁은 창(1050×760)은 2단으로 — 3단은 최소 폭(380+380+340) 때문에 1190 아래로 못 내려갑니다
    layout = "3" if SIZE.startswith("1440") else "2"
    state.write_text('{"tab": "land", "layout": "%s"}' % layout, encoding="utf-8")
    mod.STATE_FILE = state
    sm.설정파일 = tmp / "설정.ini"
    sm.invalidate_settings_cache()
    lm.save_land_settings({"복합판단": True, "얼굴단독": False, "얼굴시작앞당김": 0.8})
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
        """스크롤 칸 안의 위젯이면 그 자리로 스크롤"""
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
        x0, y0 = max(0, x - pad), max(0, y - pad)
        pb = pad if pad_b is None else pad_b
        x1, y1 = min(im.size[0], right + pad), min(im.size[1], bottom + pb)
        im = im.crop((x0, y0, max(x0 + 2, x1), max(y0 + 2, y1)))
        path = OUT / name
        im.save(path)
        print("saved", path, im.size)
        return path

    # 1) 찾기 체크박스 줄
    try:
        shot("1_찾기_체크박스.png", lp.mode_box, pad=8, pad_b=10)
    except Exception as e:
        print("mode row shot failed:", e)
    # 2) 3단 화면 전체
    try:
        shot("2_3단_경계선.png", root, pad=0, pad_b=0)
    except Exception as e:
        print("window shot failed:", e)
    # 3) 모델·세부 설정 창
    try:
        import mode_ui as mu
        d = mu.ModelSettingsDialog(lp)
        pump(root, 50)
        shot("3_모델_세부설정.png", d, pad=4)
        d.destroy()
    except Exception as e:
        print("settings shot failed:", e)
    # 4) 뉴스데스크 — 누적/번호
    try:
        import mode_ui as mu
        d = mu.NewsDeskDialog(lp)
        pump(root, 30)
        items = [
            {"순번": 1, "제목": "오프닝 · 전타이틀", "구분": "기타", "배지": "–",
             "길이": 15, "누적": 0, "본문": "오프닝"},
            {"순번": 3, "제목": "부산항 신항 물류 대란", "구분": "리포트", "배지": "R",
             "길이": 75, "누적": 120, "본문": "앵커 멘트입니다. 부산항 신항 물류 대란 소식."},
            {"순번": 5, "제목": "기장군 겨울 축제", "구분": "리포트", "배지": "R",
             "길이": 60, "누적": 240, "본문": "기장군 겨울 축제가 열렸습니다."},
            {"순번": 6, "제목": "울산 산업 현장", "구분": "리포트", "배지": "A/VCR R",
             "길이": 90, "누적": 300, "본문": "울산 산업 현장을 다녀왔습니다."},
            {"순번": 7, "제목": "오늘의 날씨", "구분": "리포트", "배지": "R",
             "길이": 45, "누적": 390, "본문": "오늘의 날씨입니다."},
        ]
        d.show_items(items, {"날짜": "2026-12-12", "뉴스": "모닝와이드"})
        d.numbers.set("3, 5, 6, 7")
        pump(root, 30)
        shot("4_뉴스데스크_번호.png", d, pad=4)
        d.destroy()
    except Exception as e:
        print("newsdesk shot failed:", e)
    # 5) 영상에서 얼굴 뽑기
    try:
        import mode_ui as mu
        d = mu.ExtractDialog(lp, kind="얼굴")
        pump(root, 20)
        dlg_tmp = tmp / "cand"
        dlg_tmp.mkdir(exist_ok=True)
        cands = []
        for i in range(1, 5):
            p = dlg_tmp / f"얼굴_{i}.jpg"
            im = Image.new("RGB", (168, 95), (40 + i * 20, 60, 90))
            im.save(p)
            cands.append({"순번": i, "인물": 1 if i < 3 else 2, "시간": 5.0 * i,
                          "사진": str(p), "점수": 0.4, "수": 6, "박스": [10, 10, 40, 40],
                          "면적비": 0.06})
        d.video.set(str(vid))
        d.show_items(cands)
        pump(root, 30)
        shot("5_얼굴_뽑기.png", d, pad=4)
        d.destroy()
    except Exception as e:
        print("face extract shot failed:", e)
    # 6) 끝 화면 뽑기
    try:
        import mode_ui as mu
        d = mu.ExtractDialog(lp, kind="끝화면")
        pump(root, 20)
        dlg_tmp = tmp / "endcand"
        dlg_tmp.mkdir(exist_ok=True)
        cands = []
        for i in range(1, 5):
            p = dlg_tmp / f"끝_{i}.jpg"
            im = Image.new("RGB", (168, 95), (90, 90, 90 + i * 10))
            im.save(p)
            cands.append({"순번": i, "시간": 200 + 5 * i, "사진": str(p),
                          "왜": "장면 전환 직후" if i % 2 else "후반부 화면"})
        d.video.set(str(vid))
        d.show_items(cands)
        pump(root, 30)
        shot("6_끝화면_뽑기.png", d, pad=4)
        d.destroy()
    except Exception as e:
        print("end extract shot failed:", e)
    # 7) 앱 안 재생 — 미리보기 칸에 프레임이 뜨는지
    try:
        lp.play_inline(vid, 10.0, 5.0, which="구간", row=1)
        pump(root, 40)
        _t.sleep(0.6)
        pump(root, 20)
        shot("7_앱안_재생.png", app.pv_label.master, pad=8, pad_b=10)
        lp.stop_clip(quiet=True)
        pump(root, 20)
    except Exception as e:
        print("inline playback shot failed:", e)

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
    try:
        for f in _all(root):
            if f.__class__.__name__ == "FlowRow":
                info = []
                for k in getattr(f, "_items", []):
                    try:
                        t = str(k.cget("text"))[:12]
                    except Exception:
                        t = "?"
                    info.append((t, int(k.winfo_reqwidth())))
                if any("크" in t for t, _w in info):
                    print("FLOW", f.winfo_width(), "master", f.master.winfo_width(), info)
                    print("rows", len(f.rows(max(40, f.winfo_width()))))
    except Exception as e:
        print("flow debug failed", e)
    print("---- 단추 잘림 의심", len(bad))
    for b in bad:
        print("  ", b)
    root.destroy()
    print("done", SIZE)


def _all(w, out=None):
    out = [] if out is None else out
    try:
        for c in w.winfo_children():
            out.append(c)
            _all(c, out)
    except Exception:
        pass
    return out


if __name__ == "__main__":
    main()
