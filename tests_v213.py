# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.3 검사 — 구간 자르기 행 ▶ 단추 잘림 수정 · 끝 화면 여유 1.0초

  쓰는 법:  xvfb-run -a python tests_v213.py

  확인하는 것
    1) 버전 v2.1.3은 tests_v210의 test_version_docs가 봅니다 (버전이 올라가면
       그 검사의 기대값도 함께 올리는 것이 이 저장소의 관례입니다).
    2) 구간 자르기 행 — 16:9 3단에서 구간 1~4행(시작·끝·길이에 '1:04.3' 같은
       0.1초 단위 값, 4행은 빈 칸)에 ▶ 단추가 입력칸을 덮지 않고, 어떤 그룹도
       줄 밖으로 나가지 않으며, 입력칸 폭이 값 길이에 맞는지.
       원인: fmt_clock_fine 값은 6~7자인데 기본 폭이 5자라 값이 들어올 때마다
       칸이 늦게 늘어났고, 그 사이 FlowRow가 낡은 폭으로 ▶를 놓아 겹쳤습니다.
    3) 끝 화면 여유 — 기본 1.0초(0.1~3.0초, 설정.ini '끝화면여유'·화면의
       '여유' 칸). 끝 화면 첫 프레임의 여유 앞을 구간 끝으로 자릅니다.
       기사 경로·얼굴 단독 경로 둘 다, 다음 구간과의 0.1초 최소 간격 유지,
       얼굴·스튜디오로 이미 옮긴 끝은 건드리지 않음, 단신 묶기·얼굴 끝 판정은
       그대로(끝 화면 여유만 바뀝니다).
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v212 as prev          # noqa: E402
import tests_v201 as t201          # noqa: E402  (load_app·pump가 여기 있음)

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import end_screen as es            # noqa: E402
import landscape_maker as lm       # noqa: E402
import shorts_maker as sm          # noqa: E402

FFMPEG = "ffmpeg"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 2) 끝 화면 여유 — 기본·범위
def test_end_margin_default():
    section("2) 끝 화면 여유 — 기본 0.0초(v2.1.8) · 0.0~3.0초 범위 · 설정")
    check("기본 여유 0.0초", abs(es.END_MARGIN - 0.0) < 1e-9, es.END_MARGIN)
    check("여유 하한 0.0초", abs(es.END_MARGIN_MIN - 0.0) < 1e-9, es.END_MARGIN_MIN)
    check("여유 상한 3.0초", abs(es.END_MARGIN_MAX - 3.0) < 1e-9, es.END_MARGIN_MAX)
    check("clamp — 0.05 그대로 (v2.1.8 하한 0.0)", abs(es.clamp_end_margin(0.05) - 0.05) < 1e-9,
          es.clamp_end_margin(0.05))
    check("clamp — 5 → 3.0", abs(es.clamp_end_margin(5.0) - 3.0) < 1e-9,
          es.clamp_end_margin(5.0))
    check("clamp — 0.5 그대로", abs(es.clamp_end_margin(0.5) - 0.5) < 1e-9,
          es.clamp_end_margin(0.5))
    check("clamp — 글자면 기본 0.0 (v2.1.8)", abs(es.clamp_end_margin("abc") - 0.0) < 1e-9,
          es.clamp_end_margin("abc"))
    check("clamp — None이면 기본 0.0 (v2.1.8)", abs(es.clamp_end_margin(None) - 0.0) < 1e-9,
          es.clamp_end_margin(None))
    check("clamp — 0.0 허용", abs(es.clamp_end_margin(0.0) - 0.0) < 1e-9,
          es.clamp_end_margin(0.0))
    cfg = lm.analysis_config({})
    check("cfg 끝화면여유 0.0초 (v2.1.8)", abs(cfg["끝화면여유"] - 0.0) < 1e-9,
          cfg["끝화면여유"])
    check("cfg 끝화면여유 5 → 3.0",
          abs(lm.analysis_config({"끝화면여유": "5"})["끝화면여유"] - 3.0) < 1e-9,
          lm.analysis_config({"끝화면여유": "5"})["끝화면여유"])
    check("cfg 끝화면여유 0 → 0.0 (v2.1.8)",
          abs(lm.analysis_config({"끝화면여유": "0"})["끝화면여유"] - 0.0) < 1e-9,
          lm.analysis_config({"끝화면여유": "0"})["끝화면여유"])
    check("DEFAULT 끝화면여유 0.0 (v2.1.8)",
          abs(float(lm.DEFAULT.get("끝화면여유") or 0) - 0.0) < 1e-9,
          lm.DEFAULT.get("끝화면여유"))
    check("설정.ini 기본값 — 끝화면여유", "끝화면여유 = 0.0" in sm.DEFAULT_INI)
    # 예전 설정.ini(여유 키 없음)도 새 기본값 0.0초로 읽힙니다 (v2.1.8)
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm213_ini_"))
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        S = lm.load_land_settings()
        check("예전 설정 — 여유 기본 0.0초 (v2.1.8)",
              abs(float(S.get("끝화면여유") or 0) - 0.0) < 1e-9, S.get("끝화면여유"))
        lm.save_land_settings({"끝화면여유": 2.5})
        sm.invalidate_settings_cache()
        S2 = lm.load_land_settings()
        check("저장 뒤 읽기 — 여유 2.5초 유지",
              abs(float(S2.get("끝화면여유") or 0) - 2.5) < 1e-9, S2.get("끝화면여유"))
    finally:
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


# ================================================================ 3) 끝 화면 여유 — 자르기
def test_end_margin_cut():
    section("3) 끝 화면 여유로 자르기 — 기본 1.0초 · 0.1초·3.0초 지정 · 최소 간격 유지")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        base = tmp / "prog"
        base.mkdir()
        video, rc = prev._make_end_video(tmp)
        check("합성 영상 만듦", rc == 0 and video.is_file(), rc)
        added, failed = prev._register_blue_frame(tmp, base)
        check("파란 화면 등록됨", len(added) == 1 and not failed, (added, failed))

        # 기본 여유는 v2.1.8 부터 0.0초 — 여유를 줬을 때 자르는지와 기본값을 함께 봅니다
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out_def, _ld = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                          base=base, end_window=25.0,
                                          threshold=None, min_len=5.0)
        check("기본 여유 0.0초 — 끝 그대로(v2.1.8)",
              abs(float(out_def[0]["end"]) - 10.0) < 0.15, out_def[0]["end"])
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0, end_margin=1.0)
        check("여유 1초 — 끝이 9.0초로 잘림", abs(float(out[0]["end"]) - 9.0) < 0.15,
              out[0]["end"])
        check("여유 1초 — 보정 기록에 1초 앞",
              out[0].get("끝화면보정") and "1초 앞" in str(out[0]["끝화면보정"]),
              out[0].get("끝화면보정"))
        # 여유를 0.1초로 줄이면 예전처럼 9.9초로 자름 (설정으로 되돌릴 수 있음)
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0, end_margin=0.1)
        check("여유 0.1초 — 끝이 9.9초로 잘림", abs(float(out[0]["end"]) - 9.9) < 0.15,
              out[0]["end"])
        # 여유 3.0초면 7.0초로 자름
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0, end_margin=3.0)
        check("여유 3.0초 — 끝이 7.0초로 잘림", abs(float(out[0]["end"]) - 7.0) < 0.15,
              out[0]["end"])
        # 범위 밖 여유는 0.1~3.0으로 clamped
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0, end_margin=9.0)
        check("여유 9초 → 3.0초로 clamped", abs(float(out[0]["end"]) - 7.0) < 0.15,
              out[0]["end"])
        # 얼굴 단독 경로 — 여유 1.0초를 주면 9.0초로 잘림
        reports = [{"no": 1, "start": 0.0, "end": 12.0, "길이": 12.0}]
        out3, _l3 = es.apply_end_screen_face_only(
            reports, FFMPEG, video, total=15.0, base=base,
            threshold=None, min_len=5.0, end_margin=1.0)
        check("얼굴 단독 여유 1초 — 끝이 9.0초로 잘림", abs(float(out3[0]["end"]) - 9.0) < 0.15,
              out3[0]["end"])
        reports = [{"no": 1, "start": 0.0, "end": 12.0, "길이": 12.0}]
        out3d, _l3d = es.apply_end_screen_face_only(
            reports, FFMPEG, video, total=15.0, base=base,
            threshold=None, min_len=5.0)
        check("얼굴 단독 기본 여유 0.0 — 끝 화면 자리에서 바로 자름(v2.1.8)",
              abs(float(out3d[0]["end"]) - 10.0) < 0.15, out3d[0]["end"])
        reports = [{"no": 1, "start": 0.0, "end": 12.0, "길이": 12.0}]
        out3b, _l3b = es.apply_end_screen_face_only(
            reports, FFMPEG, video, total=15.0, base=base,
            threshold=None, min_len=5.0, end_margin=0.1)
        check("얼굴 단독 여유 0.1초 — 9.9초", abs(float(out3b[0]["end"]) - 9.9) < 0.15,
              out3b[0]["end"])
        # 다음 구간 시작과의 최소 간격 0.1초는 유지 — 다음 시작 9.05초면 8.95초까지만
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True},
                 {"no": 2, "start": 9.05, "end": 14.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0)
        check("다음 구간과 0.1초 간격 유지", abs(float(out[0]["end"]) - 8.95) < 0.15,
              out[0]["end"])
        # 자르면 너무 짧아지면 그대로 (여유가 커져도 구간을 망가뜨리지 않음)
        found = [{"no": 1, "start": 9.5, "end": 10.0, "찾음": True}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0)
        check("너무 짧아지면 그대로", abs(float(out[0]["end"]) - 10.0) < 1e-6,
              out[0]["end"])
        # 얼굴·스튜디오로 이미 옮긴 끝은 여유가 커져도 건드리지 않음
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True,
                  "스튜디오보정": ["끝 10.00초(스튜디오 시작) 직전"]}]
        out, _l = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                      base=base, end_window=25.0,
                                      threshold=None, min_len=5.0)
        check("이미 옮긴 끝은 그대로", abs(float(out[0]["end"]) - 10.0) < 1e-6,
              out[0]["end"])
        # 얼굴 끝 판정(0.1초)은 그대로 — 끝 화면 여유만 바뀐 것입니다
        import face_anchor as fa
        check("얼굴 끝 여유 그대로 0.1초", abs(float(fa.EPS) - 0.1) < 1e-9, fa.EPS)
        check("face_only_find에 여유 인자", "end_margin" in
              __import__("inspect").signature(fa.face_only_find).parameters)
        lm_src = text_of("landscape_maker.py")
        check("기사 경로에 여유 전달", 'end_margin=float(cfg.get("끝화면여유")' in lm_src)
        check("얼굴 경로에 여유 전달", 'end_margin=float(cfg.get("끝화면여유")' in lm_src
              or "end_margin=" in lm_src)


# ================================================================ 4) 끝 화면 여유 — 화면
def test_end_margin_ui():
    section("4) 끝 화면 여유 — 화면의 여유 칸 · 범위 · 저장")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — xvfb-run 으로 실행하면 검사합니다)")
        return
    import tkinter as tk
    mod = t201.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm213_endui_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        t201.pump(root, 60)
        app.set_mode("land")
        t201.pump(root, 40)
        lp = app.land_panel
        check("여유 입력칸 있음", hasattr(lp, "e_end_margin") and lp.e_end_margin is not None)
        check("여유 기본값 0초 (v2.1.8)", lp.v["끝화면여유"].get().strip() == "0",
              lp.v["끝화면여유"].get())
        check("end_options 여유 0.0", abs(lp.end_options()["여유"] - 0.0) < 1e-9,
              lp.end_options())
        lp.v["끝화면여유"].set("5")
        check("여유 5 → 3.0으로 clamped", abs(lp.end_options()["여유"] - 3.0) < 1e-9,
              lp.end_options())
        lp.v["끝화면여유"].set("0")
        check("여유 0 → 0.0 (v2.1.8 허용)", abs(lp.end_options()["여유"] - 0.0) < 1e-9,
              lp.end_options())
        lp.v["끝화면여유"].set("2.5")
        check("여유 2.5 그대로", abs(lp.end_options()["여유"] - 2.5) < 1e-9,
              lp.end_options())
        # 저장하면 설정.ini에 남습니다
        lp._save_end_opts()
        sm.invalidate_settings_cache()
        S = lm.load_land_settings()
        check("저장 뒤 읽기 — 여유 2.5초",
              abs(float(S.get("끝화면여유") or 0) - 2.5) < 1e-9, S.get("끝화면여유"))
        ui = text_of("mode_ui.py")
        for need, why in (("끝화면여유", "여유 설정 키"), ("여유", "여유 칸 글자"),
                          ('"여유":', "end_options 여유")):
            check(f"mode_ui — {why}", need in ui, need)
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


# ================================================================ 5) 구간 자르기 행 — ▶ 단추 겹침
def _rect(w):
    return (w.winfo_rootx(), w.winfo_rooty(),
            w.winfo_rootx() + w.winfo_width(), w.winfo_rooty() + w.winfo_height())


def _is_ancestor(a, b):
    cur = getattr(b, "master", None)
    while cur is not None:
        if cur is a:
            return True
        cur = getattr(cur, "master", None)
    return False


def _seg_row_problems(lp, i):
    """구간 i행 — ▶ 단추가 입력칸을 덮는지, 줄 밖으로 나가는 위젯이 있는지"""
    bad = []
    line = lp._seg_lines[i]
    items = []

    def walk(w):
        for ch in w.winfo_children():
            items.append(ch)
            walk(ch)
    walk(line)
    entries = [ch for ch in items if ch.winfo_class() == "TEntry"]
    for ch in items:
        if ch.winfo_class() != "Button":
            continue
        try:
            bx1, by1, bx2, by2 = _rect(ch)
        except Exception:
            continue
        for en in entries:
            if _is_ancestor(ch, en) or _is_ancestor(en, ch):
                continue
            try:
                ax1, ay1, ax2, ay2 = _rect(en)
            except Exception:
                continue
            if bx1 < ax2 and ax1 < bx2 and by1 < ay2 and ay1 < by2:
                bad.append(("▶가 입력칸 덮음", str(ch.cget("text")), str(en)))
        # 단추 자체가 잘렸는지 (폭이 필요한 폭보다 작으면)
        try:
            if ch.winfo_width() + 1 < ch.winfo_reqwidth():
                bad.append(("단추 잘림", str(ch.cget("text")),
                            ch.winfo_width(), ch.winfo_reqwidth()))
        except Exception:
            pass
    for ch in items:
        if ch.master is line:
            right = ch.winfo_x() + ch.winfo_width()
            if right > line.winfo_width() + 2:
                bad.append(("줄 밖으로 나감", str(ch), right, line.winfo_width()))
    for ch in entries:
        try:
            if ch.winfo_width() + 1 < ch.winfo_reqwidth():
                bad.append(("입력칸 잘림", ch.winfo_width(), ch.winfo_reqwidth()))
        except Exception:
            pass
    return bad


def test_seg_row_no_clip():
    section("5) 구간 자르기 행 — 3단·2단 모두 ▶ 단추가 입력칸을 덮지 않음")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — xvfb-run 으로 실행하면 검사합니다)")
        return
    import tkinter as tk
    mod = t201.load_app()
    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm213_seg_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        t201.pump(root, 60)
        app.set_mode("land")
        t201.pump(root, 40)
        lp = app.land_panel
        # 사용자 제보와 같은 값 — 0.1초 단위 표시(1:04.3) + 빈 4행
        vals = [(1, "0:00", "1:04.3", "1:04.3"), (2, "1:04.4", "2:10.7", "1:06.3"),
                (3, "2:10.8", "3:19.9", "1:09.1"), (4, "", "", "")]
        for i, s, e, ln in vals:
            lp.v[f"s{i}_start"].set(s)
            lp.v[f"s{i}_end"].set(e)
            lp.v[f"s{i}_len"].set(ln)
        t201.pump(root, 80)
        check("3단 — 구간 칸 폭 385 안팎", 300 <= lp.seg_host.winfo_width() <= 500,
              lp.seg_host.winfo_width())
        for i in range(1, 5):
            bad = _seg_row_problems(lp, i)
            check(f"3단 — 구간 {i}행 겹침·넘침 없음", not bad, str(bad[:3]))
            check(f"3단 — 구간 {i}행 시작칸 폭 7자 이상",
                  int(lp.seg_entries[(i, "시작")].cget("width")) >= 7,
                  lp.seg_entries[(i, "시작")].cget("width"))
            check(f"3단 — 구간 {i}행 끝칸 폭 7자 이상",
                  int(lp.seg_entries[(i, "끝")].cget("width")) >= 7,
                  lp.seg_entries[(i, "끝")].cget("width"))
            check(f"3단 — 구간 {i}행 길이칸 폭 6자 이상",
                  int(lp.seg_entries[(i, "길이")].cget("width")) >= 6,
                  lp.seg_entries[(i, "길이")].cget("width"))
            # 0.1초 단위 표시는 그대로 (1:04.3이 1:04로 뭉개지지 않음)
            if i <= 3:
                check(f"3단 — 구간 {i}행 끝 0.1초 단위 유지",
                      "." in lp.v[f"s{i}_end"].get(), lp.v[f"s{i}_end"].get())
        # 값을 지웠다 다시 넣어도 겹치지 않음 (늦게 늘어나는 폭 — 재현 조건)
        for i, s, e, ln in vals:
            lp.v[f"s{i}_start"].set("")
            lp.v[f"s{i}_end"].set("")
            lp.v[f"s{i}_len"].set("")
        t201.pump(root, 40)
        for i, s, e, ln in vals:
            lp.v[f"s{i}_start"].set(s)
            lp.v[f"s{i}_end"].set(e)
            lp.v[f"s{i}_len"].set(ln)
        t201.pump(root, 80)
        for i in range(1, 5):
            bad = _seg_row_problems(lp, i)
            check(f"3단 다시 넣기 — 구간 {i}행 겹침·넘침 없음", not bad, str(bad[:3]))
        # 2단(넓은 칸)에서도 마찬가지
        app.layout = "2"
        app.v_layout.set("2")
        app._rebuild_mode_ui()
        t201.pump(root, 60)
        app.set_mode("land")
        t201.pump(root, 40)
        lp = app.land_panel
        for i, s, e, ln in vals:
            lp.v[f"s{i}_start"].set(s)
            lp.v[f"s{i}_end"].set(e)
            lp.v[f"s{i}_len"].set(ln)
        t201.pump(root, 80)
        for i in range(1, 5):
            bad = _seg_row_problems(lp, i)
            check(f"2단 — 구간 {i}행 겹침·넘침 없음", not bad, str(bad[:3]))
        # 소스 수준 — FlowRow가 배치 뒤 폭 변화를 다시 확인합니다
        uw_src = text_of("ui_widgets.py")
        for need, why in (("_verify_reflow", "배치 뒤 폭 검증"),
                          ("after_idle", "한 틱 뒤 다시 배치")):
            check(f"ui_widgets — {why}", need in uw_src, need)
        mui = text_of("mode_ui.py")
        check("mode_ui — ▶ 단추 폭 고정", "width=2" in mui)
        check("mode_ui — 시작·끝 기본 폭 7자", "(7, 7, 6)" in mui)
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass
        sm.설정파일 = old_ini
        sm.invalidate_settings_cache()


def main():
    print("쇼츠 메이커 v2.1.3 검사")
    prev.main()
    print()
    test_end_margin_default()
    test_end_margin_cut()
    test_end_margin_ui()
    test_seg_row_no_clip()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for item in FAIL:
            print("  ✖", item[0] if isinstance(item, tuple) else item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
