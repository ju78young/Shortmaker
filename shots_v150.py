# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.0 화면 사진 — Xvfb 실제 화면을 찍어 눈으로 확인합니다.

  쓰는 법 (Xvfb+X 가 준비된 셸에서)
    sh /workspace/work/sm148_env.sh python shots_v150.py 1440x900
    XRUN_SIZE=1366x768x24 ... python shots_v150.py 1366x768

  찍는 것 (shots_v150/<크기>/ 폴더)
    1_후보_2단.png       — 못 찾은 구간 후보 3개 · [시작]/[끝] · 일치율 하한 (2단)
    2_후보_3단.png       — 좁은 3단에서도 잘리지 않는지
    3_검토필요_유튜브.png — 유튜브 연결 탭 '검토 필요 구간' + [확인 후 업로드]/[제외]
    4_2단계_기록.png     — 진행 기록의 1단계/2단계 소요·줄어든 인식 길이
"""
import importlib.util
import os
import sys
import time as _t
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = Path(os.environ.get("SHOTS_V150_OUT") or (HERE / "shots_v150"))
SIZE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOTS_V150_SIZE", "1440x900")
OUT = OUT / SIZE.split("x")[0]
OUT.mkdir(parents=True, exist_ok=True)


def load_app():
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm150_shots", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm150_shots", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        _t.sleep(pause)


MISSES = [
    {"no": 2, "찾음": False, "이유": "기사 문장과 영상 음성의 일치율이 낮습니다",
     "후보": [{"start": 302.0, "end": 360.0, "score": 0.42,
               "text": "여러분 안녕하십니까 오늘 부산 앞바다 소식부터"},
              {"start": 521.0, "end": 566.0, "score": 0.31,
               "text": "부산 앞바다에서 어선이 침몰했습니다"},
              {"start": 663.0, "end": 702.0, "score": 0.24, "text": "해경이 구조에 나섰습니다"}]},
    {"no": 3, "찾음": False, "이유": "영상 음성에서 기사 문장을 찾지 못했습니다", "후보": []},
]


def main():
    import tkinter as tk
    from PIL import ImageGrab

    import shorts_maker as sm
    import landscape_maker as lm

    mod = load_app()
    tmp = OUT / "state"
    tmp.mkdir(parents=True, exist_ok=True)
    state = tmp / "창설정.json"
    if state.exists():
        state.unlink()
    mod.STATE_FILE = state
    state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
    # 검토 목록 — 완성 폴더에 파일이 있는 것처럼 (사진용)
    real_base = sm.BASE
    sm.BASE = tmp
    fake = tmp / "완성"
    fake.mkdir(exist_ok=True)
    f1 = fake / "20261208_뉴스_2.mp4"
    f2 = fake / "20261208_뉴스_3.mp4"
    for f in (f1, f2):
        f.write_bytes(b"v")
    lm.save_review([
        {"영상": str(tmp / "뉴스.mp4"), "no": 2, "start": 302.0, "end": 360.0,
         "제목": "부산 앞바다 어선 침몰", "파일": str(f1),
         "이유": ["끝 앵커 일치율 41% (하한 60%)"]},
        {"영상": str(tmp / "뉴스.mp4"), "no": 3, "start": 663.0, "end": 742.0,
         "제목": "해경 구조 현장", "파일": str(f2),
         "이유": ["같은 시작 멘트가 다른 곳에서도 들립니다 — 고른 자리 55% · 다른 자리 52%"]},
    ])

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

    def find_canvas(widget):
        """위젯을 감싸는 스크롤 캔버스를 찾는다 (3단 가운데 칸)"""
        w = widget
        while w is not None:
            try:
                if w.winfo_class() == "Canvas":
                    return w
            except Exception:
                pass
            w = getattr(w, "master", None)
        return None

    def scroll_to(widget, canvas=None):
        try:
            canvas = canvas or find_canvas(widget)
            if canvas is None:
                print("scroll skip — canvas 없음")
                return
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
    for layout, name in (("2", "1_후보_2단.png"), ("3", "2_후보_3단.png")):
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
        p.v["s1_start"].set("4:58")
        p.v["s1_end"].set("6:02")
        p._words = [(i * 0.4, i * 0.4 + 0.3, "말") for i in range(60)]
        p.refresh_candidates(MISSES)
        p.found_text.set("기사로 찾은 구간 1개 — 1: 4:58~6:02 · 검토 필요 1개(자동 업로드 보류). "
                         "미리보기로 확인하고 [16:9 제작 시작]을 누르세요.")
        pump(root, 40)
        if layout == "3":
            # 3단 가운데 칸은 스크롤됩니다 — 후보 줄이 보이는 곳까지 내려서 찍습니다
            scroll_to(p.cand_host)
        try:
            info = (app._cards_ui.get("segment") or [])[0]
            outer = info.get("outer") or info.get("body")
            if layout == "2":
                scroll_to(outer, getattr(app, "lcanvas", None))
            saved.append(shot_widget(outer, f"1b_구간카드_후보_{layout}단.png"))
        except Exception as e:
            print("card shot fail", e)
        if layout == "3":
            saved.append(shot(name))
            scroll_to(p.cand_host)
            saved.append(shot("2b_후보_3단_확대.png"))
        else:
            saved.append(shot(name))

    # 진행 기록 — 2단계 소요 (사진용 기록)
    app.layout = "2"
    try:
        app.v_layout.set("2")
    except Exception:
        pass
    app.set_mode("land")
    app._rebuild_mode_ui()
    pump(root, 60)
    try:
        app.clear_log()
    except Exception:
        pass
    for line in ("━━ 기사로 구간 찾기: 뉴스.mp4 (기사 3개)",
                 "  음성 인식 엔진: CPU · large-v3-turbo · beam 2 — CUDA GPU 가 없습니다",
                 "  2단계 인식 — 1단계는 빠른 모델(base)로 전체를 훑어 후보 시각을 찾습니다",
                 "  1단계 음성 인식 76% (10:00 / 13:00) · 남은 약 12초",
                 "  1단계에서 후보 4곳을 찾았습니다 — 전체 13:00 중 2:10만 다시 받아씁니다",
                 "  2단계 인식 완료 — 전체 13:00 중 2:10만 다시 인식 (1단계 88초 · 2단계 61초)",
                 "  기사 3개 중 3개 구간을 찾았습니다",
                 "  검토 필요 1개 — 자동 업로드에서 빼고 [확인 후 업로드]로 넘깁니다",
                 "    · 구간 2: 끝 앵커 일치율 41% (하한 60%)",
                 "  2단계 인식: [1단계(빠른 모델) 88.4초] [2단계(고른 모델) 61.2초]",
                 "  단계별 소요: [1. 음성추출 2.1초] [2. 음성인식(CPU · large-v3-turbo) 149.6초] "
                 "[3. 기사매칭 0.4초] [4. 경계맞춤 1.0초] · 합계 153.1초"):
        try:
            app.log(line)
        except Exception as e:
            print("log fail", e)
    pump(root, 40)
    try:
        app.logbox.yview_moveto(0.0)
    except Exception:
        pass
    pump(root, 20)
    saved.append(shot("4_2단계_기록.png"))
    try:
        saved.append(shot_widget(app.logbox.master, "4b_진행기록_2단계.png"))
    except Exception as e:
        print("log crop fail", e)

    # 유튜브 탭 — 검토 필요 구간
    app.set_mode("yt")
    pump(root, 60)
    try:
        panel = app.yt_panel
        panel.refresh_review()
        pump(root, 30)
        scroll_to(panel.rev_host)
        saved.append(shot_widget(panel.rev_host.master, "3b_검토카드.png"))
    except Exception as e:
        print("review card shot fail", e)
    saved.append(shot("3_검토필요_유튜브.png"))

    sm.BASE = real_base
    root.destroy()
    print("done", len(saved))


if __name__ == "__main__":
    main()
