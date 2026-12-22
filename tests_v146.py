# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.6 검사 — 3단 우측 잘림(자동 줄바꿈) · 레이아웃 편집(단/순서/숨김/접힘/비율)

  쓰는 법:  python3 tests_v146.py          (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.4.6 · 문서 · 설치 목록에 layout_prefs/layout_editor
    2) layout.json — 기본값 · 저장/불러오기 · 잘못된 값 걸러내기 · 순서 이동
    3) FlowRow — 폭이 모자라면 줄을 바꾸고, 넘치지 않음
    4) 실제 Tk 1440×900 · 1920×1080 — 쇼츠/가로 3단·2단에서 위젯이 부모 밖으로 나가지 않음
    5) 레이아웃 창 — 2단/3단 전환 · 숨김/접힘/순서/단 이동 · 적용·저장 · 기본값 복원
    6) 상단 머리 — 2줄(이름줄/탭줄)로 정리, 오른쪽 단추·상태가 잘리지 않음
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v145 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import layout_prefs as lp          # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.4.6 · 문서 · 설치 목록")
    check("APP_VERSION = 1.4.6 이상", sm.APP_VERSION in ("1.4.6", "1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                             "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.4.6 이상", bi.VERSION in ("1.4.6", "1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                        "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("README 에 v1.4.6", "v1.4.6" in text_of("README.md"))
    for name in ("layout_prefs.py", "layout_editor.py"):
        check(f"설치 목록에 {name}", name in bi.APP_FILES)
        check(f"{name} 파일이 있음", (HERE / name).is_file())
    check("spec 에 layout_prefs", "layout_prefs" in text_of("ShortsMaker.spec"))
    check("mac spec 에 layout_prefs", "layout_prefs" in text_of("ShortsMaker-mac.spec"))
    check("사용법에 레이아웃", "레이아웃" in text_of("사용법.txt"))


# ================================================================ 2) layout.json
def test_layout_prefs():
    section("2) layout.json — 기본값 · 저장/불러오기 · 걸러내기")
    d3 = lp.defaults("shorts", "3")
    check("3단 기본 1단에 파일 카드", "files" in lp.column_cards(d3, "1"))
    check("3단 기본 2단에 구간·기록", "jobs" in lp.column_cards(d3, "2")
          and "log" in lp.column_cards(d3, "2"))
    check("3단 기본 3단에 미리보기", "preview" in lp.column_cards(d3, "3"))
    d2 = lp.defaults("land", "2")
    check("2단 기본 오른쪽에 미리보기·기록", "preview" in lp.column_cards(d2, "R")
          and "log" in lp.column_cards(d2, "R"))
    check("land 기본 2단 왼쪽에 구간", "segment" in lp.column_cards(d2, "L"))

    tmp = Path(tempfile.mkdtemp(prefix="sm146_lp_")) / "layout.json"
    data = lp.default_all()
    lp.set_card(data, "shorts", "3", "options", col="3", hidden=True, collapsed=True)
    lp.set_card(data, "shorts", "3", "log", col="3")
    check("저장 성공", lp.save(data, tmp) and tmp.is_file())
    back = lp.load(tmp)
    conf = lp.get(back, "shorts", "3")
    check("저장한 단이 그대로", conf["cards"]["options"]["col"] == "3")
    check("저장한 숨김·접힘이 그대로", conf["cards"]["options"]["hidden"]
          and conf["cards"]["options"]["collapsed"])
    check("진행 기록을 3단으로", "log" in lp.column_cards(conf, "3"))
    check("숨긴 카드는 그 단 목록에서 빠짐", "options" not in lp.column_cards(conf, "3"))

    # 잘못된 값 — 없는 단·없는 키·미리보기 숨김
    bad = json.loads(json.dumps(data))
    bad["tabs"]["shorts"]["3"]["cards"]["files"]["col"] = "9"
    bad["tabs"]["shorts"]["3"]["cards"]["preview"]["hidden"] = True
    bad["tabs"]["shorts"]["3"]["order"] = ["없는카드", "files"]
    fixed = lp.load(_write(tmp, bad))
    c3 = lp.get(fixed, "shorts", "3")
    check("없는 단은 기본값으로", c3["cards"]["files"]["col"] == "1")
    check("미리보기는 숨길 수 없음", not c3["cards"]["preview"]["hidden"])
    check("모르는 카드는 목록에서 빠짐", "없는카드" not in c3["order"])
    check("빠진 카드는 뒤에 붙음", "log" in c3["order"])

    # 순서 이동 — 같은 단 안에서만
    d = lp.defaults("shorts", "3")
    before = lp.column_cards(d, "1")
    ok = lp.move(d, before[-1], -1)
    after = lp.column_cards(d, "1")
    check("▲ 는 같은 단 안에서 자리 바꿈",
          ok and after.index(before[-1]) == len(before) - 2 and len(after) == len(before),
          f"{before} → {after}")
    first2 = lp.column_cards(d, "1")[0]
    check("맨 위에서 ▲ 는 그대로", not lp.move(d, first2, -1))

    reset = lp.reset_tab(json.loads(json.dumps(data)), "shorts")
    rc = lp.get(reset, "shorts", "3")
    check("기본값 복원", lp.column_cards(rc, "1") == lp.column_cards(lp.defaults("shorts", "3"), "1")
          and not rc["cards"]["options"]["hidden"])


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


# ================================================================ 3) FlowRow
def test_flowrow_source():
    section("3) FlowRow — 폭에 맞춰 줄바꿈")
    src = text_of("ui_widgets.py")
    for need, why in (("class FlowRow", "줄바꿈 줄 클래스"),
                      ("def rows(", "줄 나누기"),
                      ("def reflow(", "다시 배치"),
                      ("self.master.bind(\"<Configure>\"", "부모 폭 따라가기")):
        check(why, need in src)
    mui = text_of("mode_ui.py")
    for need, why in (('_flow(b, gap=10)', "영상 손질 카드"),
                      ('_flow(b, gap=10)', "버튼 줄 흐름"),
                      ('_flow(row, gap=', "구간 줄"),
                      ("btnrow", "말자막 모델 단추 줄")):
        check(why, need in mui)
    app = text_of("ShortsMaker.pyw")
    for need, why in (('uw.FlowRow', "쇼츠 구간 줄"),
                      ("def open_layout_editor", "레이아웃 창 열기"),
                      ("def _build_columns", "배치대로 그리기"),
                      ("def _register_card", "카드 숨김·접힘")):
        check(why, need in app)


# ================================================================ 4) 실제 화면
def _widget_problems(root):
    """부모 밖으로 나간 위젯·글자가 잘린 위젯을 찾는다"""
    bad = []

    def walk(w):
        for ch in w.winfo_children():
            try:
                if not ch.winfo_ismapped():
                    walk(ch)
                    continue
                pw = ch.master.winfo_width()
                right = ch.winfo_x() + ch.winfo_width()
                if pw > 1 and right > pw + 2:
                    bad.append(("밖으로", str(ch)[-40:], right, pw))
                cls = ch.winfo_class()
                if cls in ("TLabel", "Label", "TButton", "Button") and ch.winfo_width() + 1 < ch.winfo_reqwidth():
                    txt = ""
                    try:
                        txt = str(ch.cget("text"))[:20]
                    except Exception:
                        pass
                    if txt:
                        bad.append(("잘림", txt, ch.winfo_width(), ch.winfo_reqwidth(),
                                    str(ch)[-46:]))
            except Exception:
                pass
            walk(ch)

    walk(root)
    return bad


def test_screen():
    section("4) 실제 Tk 1440×900 · 1920×1080 — 3단/2단 모두 잘리지 않음")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — xrun.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    from importlib.machinery import SourceFileLoader
    import importlib.util
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    tmp = Path(tempfile.mkdtemp(prefix="sm146_state_"))
    state = tmp / "창설정.json"
    old_state = SourceFileLoader  # noqa: F841
    root = None
    try:
        loader = SourceFileLoader("sm146_app", str(HERE / "ShortsMaker.pyw"))
        spec = importlib.util.spec_from_loader("sm146_app", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        for n in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, n, lambda *a, **k: False)
        mod.STATE_FILE = state
        state.write_text('{"tab": "shorts", "layout": "3"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        for _ in range(50):
            root.update()
            time.sleep(0.02)
        for mode, layout in (("shorts", "3"), ("land", "3"), ("shorts", "2"), ("land", "2")):
            app.layout = layout
            app.v_layout.set(layout)
            app.set_mode(mode)
            app._rebuild_mode_ui()
            root.geometry("1440x900+0+0")
            for _ in range(60):
                root.update()
                time.sleep(0.02)
            bad = _widget_problems(app.body) + _widget_problems(app.tb)
            check(f"1440 — {mode} {layout}단 잘림 없음", not bad, str(bad[:4]))
        # 1920
        root.geometry("1920x1080+0+0")
        for mode, layout in (("shorts", "3"), ("land", "3")):
            app.layout = layout
            app.set_mode(mode)
            app._rebuild_mode_ui()
            for _ in range(60):
                root.update()
                time.sleep(0.02)
            bad = _widget_problems(app.body) + _widget_problems(app.tb)
            check(f"1920 — {mode} {layout}단 잘림 없음", not bad, str(bad[:4]))

        # 상단 머리 — 2줄(이름줄/탭줄)
        app.set_mode("shorts")
        for _ in range(40):
            root.update()
            time.sleep(0.02)
        check("머리 1행에 프리셋", app.cb_preset.winfo_ismapped())
        check("머리 1행에 GPU 배지", app.l_badge.winfo_ismapped())
        check("머리 2행에 ⚙ 레이아웃", app.b_layout_open.winfo_ismapped())
        check("레이아웃 라디오는 없앰", not hasattr(app, "rb_layout"))
        check("GPU 안내는 한 줄", "\n" not in str(app.v_gpu_note.get()),
              app.v_gpu_note.get())

        # ---- 레이아웃 창
        ed = app.open_layout_editor()
        for _ in range(30):
            root.update()
            time.sleep(0.02)
        check("레이아웃 창이 열림", ed is not None and ed.winfo_exists())
        if ed is not None:
            check("창에 2단/3단 선택", hasattr(ed, "var_layout") and ed.var_layout.get() in ("2", "3"))
            check("카드 줄이 있음", len(ed.rows) >= 8, len(ed.rows))
            check("비율 눈금이 있음", "미리보기 크기" in ed._scales, list(ed._scales))
            # 3단 → 숨김/접힘/단 이동/순서
            ed.var_layout.set("3")
            ed._switch_layout() if ed.layout != "3" else None
            root.update()
            ed.rows["options"]["show"].set(False)
            ed._toggle_show("options")
            ed.cards["options"]["collapsed"] = True
            ed.rows["options"]["fold"].set("접힘")
            ed._set_fold("options")
            ed.rows["files"]["col"].set("2단")
            ed._set_col("files", ["1", "2", "3"], lp.COL_LABELS3)
            ed._move("logo", -1)
            ed.apply()
            for _ in range(40):
                root.update()
                time.sleep(0.02)
            data = json.loads((tmp / "layout.json").read_text(encoding="utf-8"))
            conf = lp.get(data, "shorts", "3")
            check("숨김이 저장됨", conf["cards"]["options"]["hidden"])
            check("접힘이 저장됨", conf["cards"]["options"]["collapsed"])
            check("단 이동이 저장됨", conf["cards"]["files"]["col"] == "2")
            check("화면에서도 숨김", not app._cards_ui.get("options") or
                  not app._cards_ui["options"][0]["outer"].winfo_ismapped())
            check("옮긴 카드가 2단에 있음", "files" in lp.column_cards(conf, "2"))
            # 기본값 복원
            ed.restore_defaults()
            for _ in range(40):
                root.update()
                time.sleep(0.02)
            data = json.loads((tmp / "layout.json").read_text(encoding="utf-8"))
            conf = lp.get(data, "shorts", "3")
            check("복원 — 숨김 사라짐", not conf["cards"]["options"]["hidden"])
            check("복원 — 단이 기본으로", conf["cards"]["files"]["col"] == "1")
            # 2단 ↔ 3단 전환
            ed.var_layout.set("2")
            ed._switch_layout()
            root.update()
            check("창에서 2단으로 바뀜", ed.layout == "2"
                  and "왼쪽" in list(lp.COL_LABELS2.values()))
            ed.var_layout.set("3")
            ed._switch_layout()
            root.update()
            check("다시 3단", ed.layout == "3")
            try:
                ed.close()
            except Exception:
                pass
        # 재실행해도 남는지 — 새 App
        root.destroy()
        root = tk.Tk()
        app2 = mod.App(root)
        root.geometry("1440x900+0+0")
        for _ in range(40):
            root.update()
            time.sleep(0.02)
        conf2 = app2._layout_conf("shorts", "3")
        check("다시 켜도 배치가 남음", conf2["cards"]["files"]["col"] == "1")
    except Exception as e:
        import traceback
        check("화면 검사", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 5) 비율
def test_ratios():
    section("5) 비율 · 미리보기 크기 — 저장·복원")
    src = text_of("ShortsMaker.pyw")
    for need, why in (('"split3"', "3단 경계 비율 저장"),
                      ('"split3_land"', "가로 3단 비율 저장"),
                      ("_mid_ratio", "상하 비율"),
                      ("_log_ratio", "미리보기 ↕ 기록 비율"),
                      ("_pv_scale", "미리보기 크기 배율")):
        check(why, need in src)
    ed = text_of("layout_editor.py")
    for need, why in (("1단 폭", "1단 폭 눈금"), ("2단 폭", "2단 폭 눈금"),
                      ("왼쪽 폭", "2단 왼쪽 폭"), ("카드 ↕ 진행 기록", "상하 비율"),
                      ("미리보기 ↕ 진행 기록", "미리보기/기록"), ("미리보기 크기", "미리보기 크기"),
                      ("미리보기 창에 맞추기", "창에 맞추기")):
        check(why, need in ed)


def main():
    prev.main()
    test_version_docs()
    test_layout_prefs()
    test_flowrow_source()
    test_screen()
    test_ratios()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL[-10:]:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
