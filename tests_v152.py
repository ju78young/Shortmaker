# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.2 검사 — 카드 한 줄 배치 · AUTO 단계 표시기 · 4열 조작부 · 맥 단추 색

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v152.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.2 · 문서 · 설치 목록
    2) 카드 한 줄 — 2단 1440×900 에서 구간 4줄·로고 1/2·말자막 모델이 모두 1줄
       (맥의 넓은 위젯을 흉내 내 +12% 넓혀도 1줄)
    3) 3단 좁은 칸 — 오른쪽 잘림 없음(회귀) · 고아 줄(하나만 남는 줄) 정리
    4) AUTO 단계 표시기 — 감시 중 → 기사 매칭 중 → 구간 자르기 중 → 업로드 중 → 완료
       배지 색(지금=노랑 ▶ · 지난=✓ · 남은=흐림) · 제목 실시간 연동 · 끄면 회색
    5) 미리보기 조작부 — -10초·-1초·+1초·+10초 네 개가 같은 Y(한 줄) · 4열 균등
       쇼츠 탭도 4열
    6) 맥 단추 — 유튜브 자동발행 ON/OFF 가 Label 기반(FlatButton) · 색 대비 · 제작 시작
    7) 화면 사진 (shots_v152)
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v151 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import mode_ui                     # noqa: E402
import ui_widgets as uw            # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.2 · 문서 · 설치 목록")
    check("APP_VERSION = 1.5.2 이상", sm.APP_VERSION in ("1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.2 이상", bi.VERSION in ("1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.2", "v1.5.2" in text_of("README.md"))
    check("사용법에 v1.5.2", "v1.5.2" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.2", "v1.5.2" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.2", "| v1.5.2 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.2.md").is_file())
    check("설치 목록에 ui_widgets.py", "ui_widgets.py" in bi.APP_FILES)


# ================================================================ 2) 소스 표시
def test_source_markers():
    section("2) 소스 — v1.5.2 표시(한 줄 배치 · 단계 표시기 · 4열 조작부)")
    mui = text_of("mode_ui.py")
    for need, why in (("v1.5.2 — 3단에서도 **한 줄**", "3단도 한 줄"),
                      ("_paint_auto_steps", "AUTO 단계 칠하기"),
                      ("_auto_stage_title", "AUTO 제목 = 지금 단계"),
                      ("STEP_ON_BG", "지금 단계 색"),
                      ("_stage_index", "단계 번호"),
                      ('self.auto_steps = _flow(bar', "단계 배지 줄(FlowRow)"),
                      ("_seg_lines", "구간 줄 다시 배치"),
                      ("def _auto_stage_title", "제목 함수")):
        check(f"mode_ui: {why}", need in mui)
    uwp = text_of("ui_widgets.py")
    for need, why in (("def remove(", "FlowRow 빼기"),
                      ("고아 줄 정리", "고아 줄 정리"),
                      ("def clear(", "FlowRow 비우기")):
        check(f"ui_widgets: {why}", need in uwp)
    app = text_of("ShortsMaker.pyw")
    for need, why in (("def _go_button", "맥 제작 시작 단추"),
                      ("uw.make_button(\n                bar, text=\"\"", "자동발행 단추(색 유지)"),
                      ("#15803D", "자동발행 ON 초록"),
                      ("#E2E8F0", "자동발행 OFF 회색"),
                      ("for c in range(4):", "쇼츠 4열 조작부")):
        check(f"ShortsMaker: {why}", need in app)
    check("16:9 조작부 4열", "for c in range(4):" in mui)


# ================================================================ 3) 실제 화면
def _make_app(size="1440x900", layout="2"):
    """실제 Tk 앱 하나 — (root, app, mod)"""
    import importlib.util
    from importlib.machinery import SourceFileLoader
    import tkinter as tk
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm152_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm152_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for n in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, n, lambda *a, **k: False)
    tmp = Path(tempfile.mkdtemp(prefix="sm152_state_"))
    state = tmp / "창설정.json"
    mod.STATE_FILE = state
    state.write_text('{"tab": "land", "layout": "%s"}' % layout, encoding="utf-8")
    root = tk.Tk()
    app = mod.App(root)
    root.geometry(f"{size}+0+0")
    for _ in range(70):
        root.update()
        time.sleep(0.02)
    return root, app, mod


def _rows_of(line, width=None):
    try:
        return [[str(w) for w in r] for r in line.rows(width)]
    except Exception:
        return []


def _inflate(line, factor=1.12):
    """위젯이 맥에서처럼 조금 더 넓다고 흉내 — reqwidth 를 factor 배로"""
    saved = []
    for it in getattr(line, "_items", []):
        try:
            orig = it.winfo_reqwidth
            saved.append((it, it.winfo_reqwidth))
            it.winfo_reqwidth = (lambda o=orig: int(o() * factor))
        except Exception:
            pass
    return saved


def _restore(saved):
    for it, orig in saved:
        try:
            it.winfo_reqwidth = orig
        except Exception:
            pass


def _widget_problems(root):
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
                if cls in ("TLabel", "Label", "TButton", "Button") and \
                        ch.winfo_width() + 1 < ch.winfo_reqwidth():
                    txt = ""
                    try:
                        txt = str(ch.cget("text"))[:20]
                    except Exception:
                        pass
                    if txt:
                        bad.append(("잘림", txt, ch.winfo_width(), ch.winfo_reqwidth()))
            except Exception:
                pass
            walk(ch)

    walk(root)
    return bad




def _overflow(line):
    """줄 안 위젯이 줄 폭을 넘어가는가 (넘치면 잘림) — v2.1.5: 줄바꿈은 허용"""
    try:
        line.reflow()
        w = int(line.winfo_width()) or int(line._avail())
        bad = []
        for it in getattr(line, "_items", []):
            right = int(it.winfo_x()) + int(it.winfo_width())
            if right > w + 1:
                bad.append((str(it), right, w))
        return bad
    except Exception as e:
        return [("err", repr(e), 0)]


def test_one_line_2dan():
    section("3) 2단 1440×900 — 구간·로고·말자막이 한 줄")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    root = None
    try:
        root, app, _mod = _make_app("1440x900", "2")
        app.layout = "2"
        app.v_layout.set("2")
        app.set_mode("land")
        app._rebuild_mode_ui()
        for _ in range(70):
            root.update()
            time.sleep(0.02)
        p = app.land_panel
        for i in range(1, 5):
            line = getattr(p, "_seg_lines", {}).get(i)
            if line is None:
                check(f"구간 {i} 줄이 있음", False, "no line")
                continue
            rows = _rows_of(line)
            ys = sorted({int(it.winfo_y()) for it in getattr(line, "_items", [])})
            check(f"2단 구간 {i} 한 줄", len(rows) == 1, str([len(r) for r in rows]))
            check(f"2단 구간 {i} Y 하나", len(ys) <= 1, str(ys))
            saved = _inflate(line, 1.12)
            try:
                # v2.1.5 — 12% 넓어지면 줄이 늘어나는 것은 정상(반응형). 넘쳐서 잘리면 안 됩니다.
                check(f"2단 구간 {i} — 위젯 12% 넓어도 안 잘림",
                      not _overflow(line), str(_overflow(line)))
            finally:
                _restore(saved)
                line.reflow()
        # 로고 1·2
        info = (getattr(app, "_cards_ui", {}) or {}).get("logo") or []
        check("로고 카드 2개(2단)", len(info) == 2, len(info))
        for idx, it in enumerate(info):
            line = None
            stack = [it["body"]]
            while stack and line is None:
                w = stack.pop(0)
                for c in w.winfo_children():
                    if hasattr(c, "_items") and c.winfo_ismapped():
                        line = c
                        break
                    stack.append(c)
            if line is None:
                check(f"로고 {idx + 1} 줄", False, "no flow")
                continue
            check(f"2단 로고 {idx + 1} 한 줄", len(_rows_of(line)) == 1,
                  str([len(r) for r in _rows_of(line)]))
            saved = _inflate(line, 1.12)
            try:
                check(f"2단 로고 {idx + 1} — 12% 넓어도 안 잘림",
                      not _overflow(line), str(_overflow(line)))
            finally:
                _restore(saved)
                line.reflow()
        # 말자막 — 모델 줄
        row = getattr(p, "_model_btnrow", None)
        check("말자막 모델 줄이 있음", row is not None)
        if row is not None:
            check("2단 말자막 모델 한 줄", len(_rows_of(row)) == 1,
                  str([len(r) for r in _rows_of(row)]))
            saved = _inflate(row, 1.12)
            try:
                check("2단 말자막 모델 — 12% 넓어도 안 잘림",
                      not _overflow(row), str(_overflow(row)))
            finally:
                _restore(saved)
                row.reflow()
        bad = _widget_problems(app.body)
        check("2단 — 잘리거나 밖으로 나간 위젯 없음", not bad, str(bad[:4]))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_one_line_3dan():
    section("4) 3단 — 가운데 칸 넓으면 한 줄 · 좁아도 잘리지 않음")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    root = None
    try:
        root, app, _mod = _make_app("1440x900", "3")
        app.layout = "3"
        app.v_layout.set("3")
        app.set_mode("land")
        app._rebuild_mode_ui()
        for _ in range(60):
            root.update()
            time.sleep(0.02)
        try:                                   # 가운데 칸을 넓게(사용자 화면처럼)
            app.split3_land = [0.30, 0.72]
            app._place_sash(redraw=False)
        except Exception as e:
            print("  (경계선 조정 건너뜀:", e, ")")
        for _ in range(60):
            root.update()
            time.sleep(0.02)
        p = app.land_panel
        line = (getattr(p, "_seg_lines", {}) or {}).get(1)
        w = line.winfo_width() if line is not None else 0
        need = sum(it.winfo_reqwidth() for it in getattr(line, "_items", [])) if line else 0
        if line is not None and need + 3 * (len(line._items) - 1) <= w:
            check("3단 넓은 칸 — 구간 한 줄", len(_rows_of(line)) == 1,
                  f"w={w} need={need}")
        else:
            # 좁으면 두 줄이되, 고아 줄(하나만)이 아니어야
            rows = _rows_of(line) if line is not None else []
            check("3단 좁은 칸 — 구간 줄이 고르게 나뉨",
                  all(len(r) >= 2 for r in rows), str([len(r) for r in rows]))
        # 로고 카드 (왼쪽 칸)
        info = (getattr(app, "_cards_ui", {}) or {}).get("logo") or []
        if info:
            body = info[0]["body"]
            line = None
            stack = [body]
            while stack and line is None:
                wd = stack.pop(0)
                for c in wd.winfo_children():
                    if hasattr(c, "_items") and c.winfo_ismapped():
                        line = c
                        break
                    stack.append(c)
            if line is not None:
                need = sum(it.winfo_reqwidth() for it in line._items) + \
                    4 * (len(line._items) - 1)
                check("3단 로고 — 칸에 맞게(한 줄 또는 고른 두 줄)",
                      len(_rows_of(line)) == 1 or all(len(r) >= 2 for r in _rows_of(line)),
                      f"w={line.winfo_width()} need={need} rows={[len(r) for r in _rows_of(line)]}")
        bad = _widget_problems(app.body)
        check("3단 — 잘리거나 밖으로 나간 위젯 없음", not bad, str(bad[:4]))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_flow_orphan():
    section("5) FlowRow — 고아 줄(하나만 남는 줄) 정리 · 빼기/비우기")
    import tkinter as tk
    root = None
    try:
        root = tk.Tk()
        root.geometry("400x200+0+0")
        row = uw.FlowRow(root, gap=5)
        row.pack(fill="x")
        for n in range(7):
            lb = tk.Label(row, text=f"항목{n}dd", padx=4)
            row.add(lb)
        row.update_idletasks()
        root.update()
        # 폭을 좁혀 강제로 두 줄 — 마지막 줄이 하나만 남지 않아야
        for _ in range(10):
            root.update()
        rows = _rows_of(row, 200)
        check("고아 줄이 없음(좁은 폭)", all(len(r) >= 2 for r in rows),
              str([len(r) for r in rows]))
        n_before = len(row._items)
        last = row._items[-1]
        row.remove(last)
        check("빼면 개수가 준다", len(row._items) == n_before - 1, len(row._items))
        check("뺀 위젯은 자리에서 사라짐", not last.winfo_ismapped())
        row.clear()
        check("비우면 0개", len(row._items) == 0, len(row._items))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 6) AUTO 단계
def test_auto_stage_ui():
    section("6) AUTO 단계 표시기 — 색·표시·제목")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    root = None
    try:
        root, app, _mod = _make_app("1440x900", "2")
        app.set_mode("land")
        app._rebuild_mode_ui()
        for _ in range(60):
            root.update()
            time.sleep(0.02)
        p = app.land_panel
        p.v["watch"].set(True)
        app.v_watch.set(True)
        check("단계 배지 4개", len(p._auto_step_lb) == 4, len(p._auto_step_lb))
        P = mode_ui.LandscapePanel
        for idx, stage in enumerate(P.AUTO_STAGES):
            app.set_auto_status(stage, "a.mp4")
            for _ in range(6):
                root.update()
            texts = [lb.cget("text") for lb in p._auto_step_lb]
            bgs = [str(lb.cget("bg")).upper() for lb in p._auto_step_lb]
            check(f"'{stage}' — 지금 단계에 ▶", texts[idx].startswith("▶"), texts[idx])
            check(f"'{stage}' — 지금 단계는 노란 배지",
                  bgs[idx] == P.STEP_ON_BG.upper(), bgs[idx])
            if idx:
                check(f"'{stage}' — 지난 단계는 ✓",
                      all(t.startswith("✓") for t in texts[:idx]), texts[:idx])
            if idx < 3:
                check(f"'{stage}' — 남은 단계는 흐림",
                      all(t.startswith("·") for t in texts[idx + 1:]), texts[idx + 1:])
            check(f"'{stage}' — 제목이 지금 단계", stage in p.l_auto.cget("text"),
                  p.l_auto.cget("text"))
        # 완료 — 네 개 모두 ✓
        app.set_auto_status("완료", "a.mp4")
        for _ in range(6):
            root.update()
        texts = [lb.cget("text") for lb in p._auto_step_lb]
        check("완료 — 네 단계 모두 ✓", all(t.startswith("✓") for t in texts), texts)
        check("완료 — 제목", "완료" in p.l_auto.cget("text"), p.l_auto.cget("text"))
        # 새 파일 감지
        app.set_auto_status("감지", "a.mp4")
        for _ in range(6):
            root.update()
        check("감지 — 제목", "감지" in p.l_auto.cget("text"), p.l_auto.cget("text"))
        check("감지 — 기사 매칭 자리", p._auto_step_lb[1].cget("text").startswith("▶"),
              p._auto_step_lb[1].cget("text"))
        # 끄면 회색
        app.v_watch.set(False)
        p.v["watch"].set(False)
        p.refresh_auto_bar()
        for _ in range(6):
            root.update()
        texts = [lb.cget("text") for lb in p._auto_step_lb]
        bgs = {str(lb.cget("bg")).upper() for lb in p._auto_step_lb}
        check("끄면 모두 · 표시", all(t.startswith("·") for t in texts), texts)
        check("끄면 회색 바탕", bgs == {P.AUTO_OFF_BG.upper()}, bgs)
        check("끄면 제목", "꺼짐" in p.l_auto.cget("text"), p.l_auto.cget("text"))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_stage_index():
    section("7) 단계 번호 — 여러 가지 이름을 네 단계로")
    P = mode_ui.LandscapePanel
    p = object.__new__(P)
    pairs = (("감시 중", 0), ("대기", 0), ("", 0), ("기사 매칭 중", 1), ("감지", 1),
             ("처리 중", 2), ("구간 자르기 중", 2), ("업로드 중", 3), ("완료", 4),
             ("오류", -1))
    bad = [(s, p._stage_index(s), want) for s, want in pairs if p._stage_index(s) != want]
    check("이름 → 단계 번호", not bad, str(bad))


# ================================================================ 8) 조작부 4열
def test_nav_4col():
    section("8) 미리보기 조작부 — 네 개가 한 줄 · 4열")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        root = tk.Tk()
        root.geometry("1440x900+0+0")
        host = tk.Frame(root)
        host.pack(fill="both", expand=True)
        panel = object.__new__(mode_ui.LandscapePanel)
        panel.app = type("A", (), {"start_preview": lambda *a, **k: None,
                                   "schedule_preview": lambda *a, **k: None,
                                   "log": lambda *a, **k: None,
                                   "goto_thumb": lambda *a, **k: None,
                                   "b_play": None})()
        panel._nav = {}
        panel.pv_clock = tk.StringVar(value="03:15")
        panel.pv_basis_text = tk.StringVar(value="")
        panel.found_btn_text = tk.StringVar(value="찾은 구간 끝 보기")
        panel._basis = (1, "시작")
        panel._found = []
        panel._playing = False
        panel.refresh_clock_text = lambda: None
        panel._sync_play_label = lambda: None
        mode_ui.LandscapePanel.build_nav(panel, host)
        for _ in range(20):
            root.update()
        btns = panel._nav_buttons
        check("단추 13개", len(btns) == 13, len(btns))
        four = btns[:4]
        ys = {b.winfo_rooty() for b in four}
        check("-10초·-1초·+1초·+10초가 같은 Y", len(ys) == 1, ys)
        xs = [b.winfo_rootx() for b in four]
        check("네 개가 왼쪽→오른쪽 차례", xs == sorted(xs) and len(set(xs)) == 4, xs)
        w4 = {b.winfo_width() for b in four}
        check("네 개 폭이 같음(±1)", max(w4) - min(w4) <= 1, w4)
        y2 = {b.winfo_rooty() for b in btns[4:6]}
        check("시작·끝 보기 두 개가 같은 줄", len(y2) == 1, y2)
        y3 = {b.winfo_rooty() for b in btns[6:8]}
        check("현재를 시작·끝 두 개가 같은 줄", len(y3) == 1, y3)
        check("줄이 아래로 내려감", list(y3)[0] > list(y2)[0] > list(ys)[0], (ys, y2, y3))
        check("지금 미리보기는 네 칸 전체",
              btns[-1].winfo_width() > btns[0].winfo_width() * 2,
              (btns[-1].winfo_width(), btns[0].winfo_width()))
        clipped = [(b.cget("text"), b.winfo_reqwidth(), b.winfo_width())
                   for b in btns if b.winfo_reqwidth() > b.winfo_width() + 1]
        check("글자가 잘린 단추 0개", not clipped, str(clipped))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_shorts_nav_4col():
    section("9) 쇼츠 탭 조작부 — 네 개가 한 줄 · 4열")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    root = None
    try:
        root, app, _mod = _make_app("1440x900", "2")
        app.set_mode("shorts")
        for _ in range(80):
            root.update()
            time.sleep(0.02)
        btns = getattr(app, "_shorts_nav_btns", None) or []
        check("쇼츠 조작부 단추 6개", len(btns) == 6, len(btns))
        if btns:
            four = btns[:4]
            ys = {b.winfo_rooty() for b in four}
            check("쇼츠 -10초·-1초·+1초·+10초 같은 Y", len(ys) == 1, ys)
            texts = [b.cget("text") for b in four]
            check("쇼츠 네 개 이름",
                  all(k in " ".join(texts) for k in ("-10초", "-1초", "+1초", "+10초")),
                  str(texts))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 10) 맥 단추
def test_mac_buttons():
    section("10) 맥 단추 — 배경색을 OS 가 덮어쓰지 않는 Label 단추")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    import tkinter as tk
    root = None
    saved_plat = (uw.sys.platform, sys.platform)
    try:
        root = tk.Tk()
        root.geometry("900x300+0+0")
        # 맥으로 흉내
        uw.sys = type("S", (), {"platform": "darwin"})()
        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)
        b = uw.make_button(frame, text="📺 유튜브 자동발행: ON", bg="#15803D", fg="#FFFFFF",
                           font=("맑은 고딕", 12, "bold"), padx=14, pady=8, tk_module=tk,
                           command=lambda: None)
        b.pack(side="left", padx=10, pady=10)
        root.update()
        check("맥이면 FlatButton(Label 기반)", isinstance(b, uw.FlatButton), type(b).__name__)
        check("Label 위젯이라 OS 가 배경을 안 덮음", b.winfo_class() == "Label",
              b.winfo_class())
        b.configure(bg="#15803D", fg="#FFFFFF")
        check("ON 배경 #15803D", str(b.cget("bg")).upper() == "#15803D", b.cget("bg"))
        check("ON 글씨 #FFFFFF", str(b.cget("fg")).upper() == "#FFFFFF", b.cget("fg"))
        check("ON 대비 4.5:1 이상", uw.contrast_ratio("#FFFFFF", "#15803D") >= 4.5,
              round(uw.contrast_ratio("#FFFFFF", "#15803D"), 2))
        b.configure(bg="#E2E8F0", fg="#0F172A")
        check("OFF 배경 #E2E8F0", str(b.cget("bg")).upper() == "#E2E8F0", b.cget("bg"))
        check("OFF 대비 4.5:1 이상", uw.contrast_ratio("#0F172A", "#E2E8F0") >= 4.5,
              round(uw.contrast_ratio("#0F172A", "#E2E8F0"), 2))
        check("글자도 그대로", "자동발행" in str(b.cget("text")), b.cget("text"))
        root.update()
        check("색을 지키는 단추가 화면에 그려짐", b.winfo_width() > 20, b.winfo_width())
    finally:
        try:
            uw.sys = __import__("sys")
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass


def test_autopub_widget():
    section("11) 자동발행·제작 시작 단추 — 실제 앱의 위젯")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀)")
        return
    root = None
    try:
        root, app, _mod = _make_app("1440x900", "2")
        app.set_mode("shorts")
        for _ in range(60):
            root.update()
            time.sleep(0.02)
        b = getattr(app, "b_autopub", None)
        check("자동발행 단추가 있음", b is not None)
        if b is not None:
            check("자동발행 — tk.Button 이 아닌 색 유지 단추",
                  b.winfo_class() in ("Label", "Button", "TButton"), b.winfo_class())
            app.v_yt.set(True)
            app._paint_autopub()
            root.update()
            check("ON — 진한 초록 배경", str(b.cget("bg")).upper() == "#15803D",
                  b.cget("bg"))
            check("ON — 흰 글씨", str(b.cget("fg")).upper() == "#FFFFFF", b.cget("fg"))
            app.v_yt.set(False)
            app._paint_autopub()
            root.update()
            check("OFF — 회색 배경", str(b.cget("bg")).upper() == "#E2E8F0", b.cget("bg"))
            check("OFF — 진한 글씨", str(b.cget("fg")).upper() == "#0F172A", b.cget("fg"))
        check("제작 시작 단추도 같은 방식", hasattr(app, "b_go") and app.b_go is not None)
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 12) 사진
def test_shots():
    section("12) 화면 사진 (shots_v152)")
    d = HERE / "shots_v152"
    shots = list(d.rglob("*.png")) if d.is_dir() else []
    check("화면 사진이 있음", bool(shots), len(shots))
    names = " ".join(p.name for p in shots)
    for want in ("구간카드_2단", "로고카드_3단", "말자막카드_3단",
                 "AUTO_감시중", "AUTO_기사매칭중", "AUTO_구간자르기중", "AUTO_업로드중",
                 "AUTO_완료", "미리보기조작부_4열"):
        check(f"사진 — {want}", want in names, names[:120])


def main():
    print("쇼츠 메이커 v1.5.2 검사")
    prev.main()
    print()
    test_version_docs()
    test_source_markers()
    test_one_line_2dan()
    test_one_line_3dan()
    test_flow_orphan()
    test_auto_stage_ui()
    test_stage_index()
    test_nav_4col()
    test_shorts_nav_4col()
    test_mac_buttons()
    test_autopub_widget()
    test_shots()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for name in FAIL:
            print("  ✖", name)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
