# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.2 검사 — 구간 UI 통일 · 기사 매칭 엔진 · 미리보기 조작부 · 모델 받기

  쓰는 법:  python3 tests_v142.py

  확인하는 것
    1) 버전 v1.4.2 · 문서
    2) 쇼츠 탭 구간 입력 — 시작/끝/길이 + ▶, '1221' → '12:21', 세 칸 양방향 계산
    3) 가로 탭 구간 줄 — 한 줄 + 📝 기사(붙여넣기·.txt), 기사 넣으면 표시가 바뀜
    4) 음성 모델 — 기본 large-v3-turbo · 직접 고른 값 존중 · 받아졌는지 표시 · 내려받기
    5) 미리보기 조작부 — 3열 그리드 · 글자 잘림 0 (Xvfb 실제 Tk 로 폭 측정)
    6) 진행 기록 — 기본 비율 0.58 · 예전 값에서 한 번 옮김 · 경계선 조절
    7) 기사 매칭 엔진 — 순차 제약 · 핵심 낱말 가중치 · 화면 전환/무음 스냅
    8) 고속 인식 — VAD · beam 1 · 소리 한 번만 뽑기
    9) 기사로 찾기(수동) — Auto 모드가 꺼져 있어도 시작·끝·길이 칸이 채워짐
   10) 편집용 XML — 가로 탭에서도 구간마다 XML(+SRT) 생성
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v141 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import article_match as am         # noqa: E402
import nle_export as nle           # noqa: E402
import build_installer as bi       # noqa: E402
import tests_v124 as v124          # noqa: E402  (화면 없는 패널 껍데기)


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def fake_var(value=""):
    """화면 없이 쓰는 변수 (진짜 Tk 변수는 창이 있어야 만들 수 있음)"""
    try:
        import tkinter as tk
        if tk._default_root is not None:
            return tk.StringVar(value=value)
    except Exception:
        pass
    return v124.base.FakeVar(value)


class W:
    """화면 없이 위젯을 흉내 냅니다 (검사용)"""

    def __init__(self, master=None, **kw):
        self.master, self.kw = master, dict(kw)
        self._text = kw.get("text", "")

    def pack(self, *a, **k):
        return self

    def grid(self, *a, **k):
        return self

    def grid_columnconfigure(self, *a, **k):
        return None

    def configure(self, **k):
        self.kw.update(k)
        if "text" in k:
            self._text = k["text"]

    config = configure

    def cget(self, k):
        return self.kw.get(k) if k != "text" else self._text

    def invoke(self):
        cmd = self.kw.get("command")
        return cmd() if cmd else None

    def winfo_reqwidth(self):
        return 10

    def winfo_width(self):
        return 10


class Var:
    def __init__(self, value=None, **_k):
        self._v = value
        self._traces = []

    def get(self):
        return self._v

    def set(self, value):
        self._v = value
        for fn in list(self._traces):
            try:
                fn("", "", "write")
            except Exception:
                pass

    def trace_add(self, _mode, fn):
        self._traces.append(fn)
        return "t1"


# ================================================================ 1) 버전 · 문서
def test_version():
    section("1) 버전 v1.4.2 · 문서")
    check("APP_VERSION = 1.4.2 이상", tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 2), sm.APP_VERSION)
    check("updater.CURRENT 와 같음", prev.updater.CURRENT == sm.APP_VERSION,
          f"{prev.updater.CURRENT}/{sm.APP_VERSION}")
    check("README 에 v1.4.2", "v1.4.2" in text_of("README.md"))
    check("사용법에 v1.4.2", "v1.4.2" in text_of("사용법.txt"))
    check("버전 이력에 v1.4.2", "v1.4.2" in text_of("docs/version-history.md"))
    check("설치 목록에 article_match.py", "article_match.py" in bi.APP_FILES)
    check("article_match.py 파일이 있음", (HERE / "article_match.py").is_file())
    check("빌드 버전 1.4.2 이상", tuple(int(x) for x in bi.VERSION.split(".")) >= (1, 4, 2), bi.VERSION)


# ================================================================ 2) 쇼츠 구간 입력
def _shorts_panel():
    """쇼츠 탭 구간 칸만 흉내 낸 앱 (화면 없이 시간 계산만)"""
    import ShortsMaker as _  # noqa: F401
    return None


def test_shorts_segment_fields():
    section("2) 쇼츠 탭 구간 입력 — 시작·끝·길이 + ▶ · 숫자만 입력")
    src = text_of("ShortsMaker.pyw")
    check("시작·끝·길이 칸을 만든다", all(k in src for k in ('self.v_s_start', 'self.v_s_end',
                                                           'self.v_s_len')))
    # v1.4.6 — 시각 칸마다 ▶ (칸 묶음 안), 시작·끝 두 개
    check("시작·끝 옆에 ▶ 바로가기", "self.b_s_start" in src and "self.b_s_end" in src
          and src.count("_nav_button(") >= 2)
    check("칸을 나가면 '12:21' 로 정리(_fmt_shorts)", "def _fmt_shorts" in src)
    check("길이 → 끝 계산(_len_to_end)", "def _len_to_end" in src)
    check("시작·끝 → 길이 계산(_len_from_range)", "def _len_from_range" in src)
    check("▶ 는 미리보기 시각을 바꿈(_pv_at)", "_pv_at" in src and "def goto_shorts" in src)
    check("미리보기 시각이 있으면 그 시각으로 그린다",
          "if self.mode == \"shorts\" and getattr(self, \"_pv_at\", None) is not None" in src)
    # 숫자만 적어도 시간으로 읽는지 (파서)
    check("'1221' → 12:21", lm.fmt_clock(lm.parse_timecode("1221")) == "12:21")
    check("'1020.' → 10:20", lm.fmt_clock(lm.parse_timecode("1020.")) == "10:20")
    check("길이 칸도 같은 규칙('130' → 1분30초)", lm.fmt_length(lm.parse_length("130")) == "01:30",
          lm.fmt_length(lm.parse_length("130")))
    check("시작 + 길이 = 끝", lm.fmt_clock(lm.end_from_length(60, 90, 600)) == "2:30",
          lm.fmt_clock(lm.end_from_length(60, 90, 600)))


# ================================================================ 3) 가로 구간 줄 · 기사
def test_land_rows_and_article():
    section("3) 가로 탭 구간 줄 — 한 줄 + 📝 기사(붙여넣기·.txt)")
    src = text_of("mode_ui.py")
    check("한 줄에 시작·끝·길이·기사", "def _add_seg_row" in src and "_article_button" in src)
    check("기사 단추가 붙여넣기 창을 연다", "def edit_article" in src and "ArticleDialog(self, i)" in src)
    check("창에 붙여넣기 단추", "📋 붙여넣기" in src)
    check("창에 .txt 파일 단추", "📄 .txt 파일" in src)
    check("첫 줄은 제목으로 안내", "첫 줄은 유튜브 제목으로도 쓰입니다" in src)
    check("기사가 있으면 단추 글자가 바뀜", "_paint_article_button" in src and "📝 " in src)
    # v2.0.4 — 머리 단추는 [🔍 구간 찾기] 하나 (무엇으로 찾을지는 위 '찾기 방식' 콤보)
    check("구간 카드 머리에 '🔍 구간 찾기'", 'action=(self.FIND_BTN, self.find_segments)' in src)

    # set_article → 단추 표시
    p = object.__new__(v124.make_panel().__class__)
    p = v124.make_panel(total=300.0)
    p.art_buttons = {1: W()}
    p._articles = {}
    p.v["art1"] = Var("")
    p.v["yt1_title"] = Var("")
    p.refresh_article_note = lambda: None
    p.set_article(1, "부산 앞바다 어선 침몰\n어제 밤 침몰했습니다.")
    check("기사 넣으면 단추에 제목", "부산 앞바다" in p.art_buttons[1].cget("text"),
          p.art_buttons[1].cget("text"))
    p.set_article(1, "")
    check("기사 지우면 '📝 기사'", p.art_buttons[1].cget("text") == "📝 기사",
          p.art_buttons[1].cget("text"))


# ================================================================ 4) 음성 모델
def test_model_choice():
    section("4) 음성 인식 모델 — 기본 터보 · 직접 선택 존중 · 받기")
    real = sm.has_fast_gpu
    try:
        sm.has_fast_gpu = lambda: False
        check("CPU PC 도 기본 large-v3-turbo", sm.whisper_settings({"모델": "자동"})[0]
              == "large-v3-turbo", str(sm.whisper_settings({"모델": "자동"})))
        check("CPU PC beam 은 2 (속도)", sm.whisper_settings({"모델": "자동"})[1] == 2)
        check("직접 고른 모델은 그대로", sm.whisper_settings({"모델": "large-v3"})[0]
              == "large-v3", str(sm.whisper_settings({"모델": "large-v3"})))
        check("'자동'은 기본 모델로 풀림", sm.model_target("자동") == "large-v3-turbo",
              sm.model_target("자동"))
        sm.has_fast_gpu = lambda: True
        check("GPU PC 기본값도 large-v3-turbo", sm.whisper_settings({"모델": ""})[0]
              == "large-v3-turbo")
    finally:
        sm.has_fast_gpu = real

    check("고를 수 있는 모델 목록", "large-v3-turbo" in sm.MODEL_CHOICES
          and "tiny" in sm.MODEL_CHOICES, str(sm.MODEL_CHOICES))
    check("모델마다 크기 안내", sm.MODEL_MB.get("large-v3-turbo", 0) >= 1000)
    check("받아졌는지 한 줄로", "받음" in sm.model_status_text("small")
          or "없음" in sm.model_status_text("small"), sm.model_status_text("small"))
    check("내려받기 함수", callable(getattr(sm, "download_model", None)))
    check("모델 폴더 찾기", callable(getattr(sm, "model_dir", None)))
    check("진행률(받은 MB)", callable(getattr(sm, "model_downloaded_mb", None)))

    src = text_of("ShortsMaker.pyw")
    check("화면에 '⬇ 모델 받기'", "⬇ 모델 받기" in src)
    check("고르면 상태·저장 갱신", "def refresh_model_note(self, save=False)" in src)
    check("받는 동안 진행률을 기록에", "def on_model_progress" in src)
    check("기본 모델이 없으면 시작할 때 받음", "def ensure_default_model" in src)
    check("검사에서는 자동 내려받기 끔", "SHORTMAKER_NO_AUTOMODEL" in src)
    mui = text_of("mode_ui.py")
    check("가로 탭에도 모델 상태·받기", "⬇ 모델 받기" in mui and "model_status_text" in mui)

    # 고른 모델을 설정.ini [자막] 에 남기는지 (다른 줄은 그대로)
    with tempfile.TemporaryDirectory(prefix="t142i_") as td:
        ini = Path(td) / "설정.ini"
        ini.write_text(sm.DEFAULT_INI, encoding="utf-8")
        sm.save_model_setting("large-v3", ini)
        text = ini.read_text(encoding="utf-8")
        sec = text.split("[자막]")[1].split("\n[")[0]
        check("설정.ini [자막] 모델 저장", "모델 = large-v3" in sec, sec[:60])
        check("언어 줄은 그대로", "언어 = ko" in sec)
        check("다른 절도 남아 있음", "[유튜브]" in text)


def test_model_download_flow():
    section("4-2) ⬇ 모델 받기 — 반응·진행률·완료 기록")
    import queue
    import time as _t
    from importlib.machinery import SourceFileLoader
    import importlib.util
    loader = SourceFileLoader("sm_app_for_test", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm_app_for_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    app = object.__new__(mod.App)
    app.q = queue.Queue()
    app.logs = []
    app.log = lambda m, *a, **k: app.logs.append(str(m))
    app._model_dl = None
    app.land_panel = None
    app.thumb_panel = None
    app.l_model_note = W()
    app.v_model = Var("자동")
    app.save_state = lambda: None

    real_cached, real_dl = sm.model_cached, sm.download_model
    try:
        sm.model_cached = lambda name: False
        sm.download_model = lambda name, on_progress=None, should_stop=None: (
            on_progress(200) if on_progress else None)
        app.start_model_download("자동")
        for _ in range(80):
            if app._model_dl is None:
                break
            _t.sleep(0.02)
        got = []
        while not app.q.empty():
            got.append(app.q.get())
        check("기본 모델('자동' → turbo)로 받기 시작", any("large-v3-turbo" in m for m in app.logs),
              str(app.logs)[:120])
        check("진행률 메시지를 큐로 보냄", any(isinstance(g, tuple) and g[0] == "model_dl_done"
                                              for g in got), str(got)[:100])
        done = [g for g in got if isinstance(g, tuple) and g[0] == "model_dl_done"][0]
        app.on_model_done(*done[1])
        check("완료 기록", any("준비 완료" in m for m in app.logs), str(app.logs)[-1])
        check("받는 중 표시 해제", app._model_dl is None)

        # 이미 받아져 있으면 내려받지 않고 알려 줌
        app.logs.clear()
        sm.model_cached = lambda name: True
        app.start_model_download("small")
        check("이미 받았으면 안내", any("이미 받아져" in m for m in app.logs), str(app.logs))
    finally:
        sm.model_cached, sm.download_model = real_cached, real_dl


# ================================================================ 5) 조작부 (실제 Tk)
def test_nav_real_tk():
    section("5) 미리보기 조작부 — 3열 그리드 · 글자 잘림 0 (실제 Tk)")
    import tkinter as tk
    try:
        root = tk.Tk()
    except Exception as e:
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    try:
        import mode_ui
        root.geometry("1600x1000+0+0")
        host = tk.Frame(root)
        host.pack(fill="both", expand=True)
        panel = object.__new__(mode_ui.LandscapePanel)
        panel.app = type("A", (), {"start_preview": lambda *a, **k: None,
                                   "schedule_preview": lambda *a, **k: None,
                                   "log": lambda *a, **k: None,
                                   "goto_thumb": lambda *a, **k: None,
                                   "b_play": None})()
        panel._nav = {}
        panel.pv_clock = tk.StringVar(value="03:01")
        panel.pv_basis_text = tk.StringVar(value="")
        panel.found_btn_text = tk.StringVar(value="찾은 구간 끝 보기")
        panel._basis = (1, "시작")
        panel._found = []
        panel._playing = False
        panel.refresh_clock_text = lambda: None
        panel._sync_play_label = lambda: None
        panel.pv_clock.set("03:01")
        mode_ui.LandscapePanel.build_nav(panel, host)
        for _ in range(20):
            root.update()
        btns = panel._nav_buttons
        check("단추 13개", len(btns) == 13, str(len(btns)))
        # v1.5.2 — 4열: 시간 이동 네 개가 한 줄, 나머지는 아래 줄(지금 미리보기는 네 칸)
        widths = [b.winfo_width() for b in btns[:4]]
        check("4열 단추 폭이 같음(±1px)", max(widths) - min(widths) <= 1, str(sorted(widths)))
        wide = [b.winfo_width() for b in btns[4:8]]
        check("긴 이름 단추는 두 칸", max(wide) - min(wide) <= 1 and wide[0] > widths[0] * 1.5,
              str(sorted(wide)))
        check("지금 미리보기는 네 칸 전체", btns[-1].winfo_width() > widths[0] * 2,
              str((btns[-1].winfo_width(), widths[0])))
        ya = {(b.winfo_rooty()) for b in btns[:4]}
        check("-10초·-1초·+1초·+10초가 한 줄", len(ya) == 1, str(ya))
        clipped = [(b.cget("text"), b.winfo_reqwidth(), b.winfo_width())
                   for b in btns if b.winfo_reqwidth() > b.winfo_width() + 1]
        check("글자가 잘린 단추 0개", not clipped, str(clipped))
        texts = [b.cget("text") for b in btns]
        for want in ("-10초", "-1초", "+1초", "+10초", "시작 위치 보기", "끝 위치 보기",
                     "현재를 시작으로", "현재를 끝으로", "지금 미리보기"):
            check(f"이름표에 '{want}'", any(want in t for t in texts), str(texts))
        check("'시작에 반영' 같은 옛 이름이 없음",
              not any("시작에 반영" in t for t in texts))
        check("강조 단추는 하나(지금 미리보기)",
              sum(1 for b in btns if b.cget("bg") == panel.NAV_ACCENT) == 1)
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 6) 진행 기록 비율
def test_log_ratio():
    section("6) 진행 기록 — 기본 0.58 · 예전 값에서 한 번 옮김")
    src = text_of("ShortsMaker.pyw")
    check("기본값 0.58", "self._log_ratio = 0.58" in src)
    check("예전 값(log_sash_v<2)은 한 번 새 값으로", "if self._log_sash_v < 2" in src)
    check("경계선을 끌면 기억", "self._log_sash_v = 2" in src and "def _on_log_sash" in src)
    check("창설정에 log_ratio 저장", '"log_ratio": round(float(self._log_ratio), 3)' in src)
    check("가로 탭도 미리보기 ↕ 기록 분할", "self._split_right(self.right)" in src)


# ================================================================ 7) 매칭 엔진
def _transcript():
    """앵커가 원고를 살짝 바꿔 읽고, 뒤 꼭지에 비슷한 낱말이 있는 영상"""
    words, t = [], 0.0
    def add(sentence, gap=0.0):
        nonlocal t
        t += gap
        for w in sentence.split():
            words.append((t, t + 0.4, " " + w))
            t += 0.4
    add("오늘은 부산 기장의 주요 뉴스입니다")
    a_start = t
    add("어제 밤 열한 시쯤 부산 기장군 앞바다에서 스무 톤급 어선이 침몰했습니다", gap=1.0)
    add("해경이 구조에 나섰지만 선원 세 명은 아직 찾지 못했습니다")
    add("해경은 야간 수색을 이어가고 있습니다")
    a_end = t
    add("다음 소식입니다", gap=3.0)
    b_start = t
    add("기장군이 내년도 예산안을 조 항 원 규모로 편성했습니다")
    add("예산안은 다음 달 의회 심사를 거칩니다")
    b_end = t
    add("다시 부산 소식입니다", gap=4.0)
    add("부산시는 어선 안전 대책을 내놓았습니다")
    return words, a_start, a_end, b_start, b_end, t


def test_match_engine():
    section("7) 기사 매칭 — 순차 제약 · 핵심 낱말 · 경계 스냅")
    text = """[단독] 부산 앞바다 어선 침몰

어제 밤 11시쯤 부산 기장군 앞바다에서 20톤급 어선이 침몰했습니다. 해경이 구조에 나섰지만 선원 3명은 아직 찾지 못했습니다. 해경은 야간 수색을 이어가고 있습니다.
---
[속보] 기장군 내년 예산 1조 돌파

기장군이 내년도 예산안을 1조 원 규모로 편성했습니다. 예산안은 다음 달 의회 심사를 거칩니다.
"""
    arts = art.split_articles(text)
    words, a_start, a_end, b_start, b_end, total = _transcript()
    found = art.match_articles([(1, arts[0]), (2, arts[1])], words, total=total)
    ok = [f for f in found if f.get("찾음")]
    check("기사 2개 모두 찾음", len(ok) == 2, str(found))
    if len(ok) == 2:
        a, b = ok[0], ok[1]
        check("1번 시작이 첫 문장 근처", abs(a["start"] - a_start) < 3.0, str(a))
        check("1번 끝이 마지막 문장 근처", abs(a["end"] - a_end) < 3.0, str(a))
        check("2번이 뒤 꼭지(순차 제약)", b["start"] >= a_end - 1.0, f"{b['start']} / {a_end}")
        check("2번 시작이 둘째 기사 근처", abs(b["start"] - b_start) < 3.5, str(b))
        check("2번 끝이 둘째 기사 끝 근처", abs(b["end"] - b_end) < 3.5, str(b))

    # 순차 제약을 끄면 뒤 꼭지의 비슷한 말에 끌릴 수 있다 → 켜면 안 끌린다
    looser = art.match_articles([(2, arts[1]), (1, arts[0])], words, total=total,
                                sequential=False)
    ok2 = [f for f in looser if f.get("찾음")]
    check("번호 순서대로 찾음(입력 순서 무관)", ok2 and ok2[0]["no"] == 1, str(looser))

    # 숫자 가중치 — 숫자만 다른 두 기사에서 숫자 쪽을 고름
    b1 = am.bag_of("부산 앞바다 어선 침몰 선원 3명")
    check("숫자 낱말 무게가 더 큼", am.token_weight("3명은") > am.token_weight("어선"),
          f"{am.token_weight('3명은')} / {am.token_weight('어선')}")
    check("핵심 낱말 묶음", "어선" in b1 and "3명" in b1, str(b1))

    # 앞머리·끝머리 낱말 묶음은 서로 다른 문장에서 (두 문장짜리 기사에서도)
    two = ("[속보] 기장군 내년 예산 1조 돌파\n"
           "기장군이 내년도 예산안을 조 원 규모로 편성했습니다. 의회 심사를 거칩니다.")
    head_b = art._cue_bag(two, True)
    tail_b = art._cue_bag(two, False)
    check("앞머리 낱말은 첫 문장", "편성했습니다" in head_b)
    check("끝머리 낱말은 마지막 문장", "거칩니다" in tail_b)
    check("앞머리와 끝머리가 다름", head_b != tail_b, f"{head_b} / {tail_b}")

    # 낱말 위치와 단어 위치가 어긋나지 않는지 — 내용 없는 말(음·그)이 섞여도
    mixed = [(0.0, 0.4, " 음"), (0.4, 0.8, " 그"), (0.8, 1.2, " 저"),
             (10.0, 10.5, " 기장군이"), (10.5, 11.0, " 예산안을"),
             (11.0, 11.5, " 편성했습니다"), (20.0, 20.5, " 다음"),
             (20.5, 21.0, " 의회"), (21.0, 21.5, " 심사를"), (21.5, 22.0, " 거칩니다")]
    w2 = am.best_window(am.bag_of("기장군 예산안 편성했습니다"), mixed, after=0.0)
    check("섞인 말이 있어도 시작 시각 정확", w2 and abs(w2["start"] - 10.0) < 0.6, str(w2))

    # 화면 전환·무음 스냅
    s, e, moved = am.snap_range(101.0, 160.0, cuts=[98.6], silences=[162.2], tol=4.0)
    check("시작을 화면 전환에 맞춤", s == 98.6, str(s))
    check("끝을 무음 경계에 맞춤", e == 162.2, str(e))
    check("바뀐 횟수", moved == 2, str(moved))
    s2, e2, moved2 = am.snap_range(100.0, 160.0, cuts=[80.0], silences=[], tol=4.0)
    check("4초 밖 경계로는 안 옮김", (s2, e2, moved2) == (100.0, 160.0, 0), str((s2, e2, moved2)))
    s3, e3, _ = am.snap_range(100.0, 101.0, cuts=[100.2], silences=[], tol=4.0, min_gap=8.0)
    check("너무 짧아지면 원래 값", (s3, e3) == (100.0, 101.0), str((s3, e3)))
    check("경계 후보 정리", am.spread_cuts([1.0, 1.2, 9.0], tol=1.0) == [1.0, 9.0],
          str(am.spread_cuts([1.0, 1.2, 9.0], tol=1.0)))

    # 짧은 영상에서 창이 영상 전체를 덮어 1.0 이 되던 문제
    short = [(i * 0.4, i * 0.4 + 0.4, w)
             for i, w in enumerate("가방 시계 자동차 나무 school 종이 컵".split())]
    got = am.best_window(am.bag_of("가방 시계 자동차 나무"), short)
    check("짧은 영상 창 길이 제한", got is not None and got["end"] - got["start"] <= 3.2,
          str(got))


# ================================================================ 8) 고속 인식
def test_fast_pipeline():
    section("8) 고속 인식 — VAD · beam 1 · 소리 한 번만 뽑기")
    opts = sm.fast_options()
    check("VAD 로 무음 건너뛰기", opts.get("vad_filter") is True)
    check("beam 1", opts.get("beam_size") == 1)
    check("앞 문장 문맥 잇기 끔", opts.get("condition_on_previous_text") is False)
    check("낱말 시각은 켬", opts.get("word_timestamps") is True)
    src = text_of("shorts_maker.py")
    check("전체 소리 한 번 뽑기(extract_audio)", "def extract_audio(" in src)
    check("WAV 에서 필요한 구간만 읽기", "def read_wav_audio(" in src)
    check("transcribe 가 wav·fast 를 받음", "def transcribe(ffmpeg, video, start, dur, tmp, S, wav=None, fast=False)" in src)
    check("VAD·문맥 옵션을 transcribe 에 넘김", "vad_filter" in src and "condition_on_previous_text" in src)
    lsrc = text_of("landscape_maker.py")
    check("구간 찾기가 소리를 한 번만 뽑음", "whole = tmp / \"whole.wav\"" in lsrc)
    check("구간 찾기가 고속 인식 사용", "wav=whole if got_wav else None, fast=True" in lsrc)

    ff = sm.find_tool("ffmpeg")
    if not ff:
        print("  (ffmpeg 가 없어 실제 소리 검사를 건너뜀)")
        return
    with tempfile.TemporaryDirectory(prefix="t142_") as td:
        td = Path(td)
        wav = td / "a.wav"
        ok = sm.extract_audio(ff, _tiny_video(td), wav)
        check("소리를 WAV 로 뽑음", ok and wav.stat().st_size > 1000, str(wav))
        audio = sm.read_wav_audio(wav, 1.0, 1.0)
        check("1초 구간만 읽으면 16000 샘플", audio is not None and len(audio) == 16000,
              str(None if audio is None else len(audio)))


def _tiny_video(td, seconds=6, scene_at=3.0):
    """검사용 영상 — 화면이 한 번 바뀌고 중간에 무음이 있는 짧은 mp4"""
    ff = sm.find_tool("ffmpeg")
    out = Path(td) / "test.mp4"
    vf = (f"color=c=blue:s=320x180:d={scene_at}[a];"
          f"color=c=red:s=320x180:d={seconds - scene_at}[b];[a][b]concat=n=2:v=1:a=0[v];"
          f"sine=frequency=440:duration={scene_at}[s1];"
          f"anullsrc=r=44100:cl=mono:d=1[s2];"
          f"sine=frequency=660:duration={seconds - scene_at - 1}[s3];"
          f"[s1][s2][s3]concat=n=3:v=0:a=1[a]")
    import subprocess
    r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-filter_complex", vf,
                        "-map", "[v]", "-map", "[a]", "-t", str(seconds),
                        "-pix_fmt", "yuv420p", str(out)],
                       capture_output=True)
    if r.returncode != 0 or not out.exists():
        return Path("/nonexistent.mp4")
    return out


def test_boundary_detect():
    section("8-2) 화면 전환 · 무음 경계 실제 검출")
    ff = sm.find_tool("ffmpeg")
    if not ff:
        print("  (ffmpeg 가 없어 건너뜀)")
        return
    with tempfile.TemporaryDirectory(prefix="t142b_") as td:
        video = _tiny_video(td)
        if not Path(video).is_file():
            print("  (검사용 영상을 만들지 못해 건너뜀)")
            return
        cuts = lm.detect_scene_cuts(ff, video, 0, 6)
        check("화면이 바뀌는 지점을 찾음", any(abs(c - 3.0) < 0.8 for c in cuts), str(cuts))
        sils = lm.detect_silences(ff, video, 0, 6)
        check("무음 경계를 찾음", any(2.5 < s < 3.9 for s in sils), str(sils))
        c2, s2 = lm.detect_boundaries(ff, video, 2.2, 3.8, pad=2.0)
        check("둘레만 잘라 빨리 찾음", c2 and any(abs(c - 3.0) < 0.8 for c in c2), str(c2))


# ================================================================ 9) 기사로 찾기 (수동)
def test_manual_fill_real_tk():
    section("9) 기사로 찾기(수동) — Auto 꺼짐 상태에서도 세 칸이 채워짐")
    src = text_of("mode_ui.py")
    check("기사 머리에 단추", "🔍 구간 찾기" in src or "FIND_BTN" in src)
    check("수동이어도 apply_articles 로 채움", "def apply_articles" in src)
    check("길이 칸도 다시 계산", "self._update_len_from_range(i)" in src)
    check("Auto 가 아니면 자동 제작은 안 함", "_auto_start" in src)

    import tkinter as tk
    try:
        root = tk.Tk()
    except Exception as e:
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    try:
        import tests_v140
        p = v124.make_panel(total=600.0)
        # 세 칸 Var 를 진짜 Tk 변수로 바꿔 apply_articles 를 그대로 부릅니다
        for i in range(1, lm.MAX_SEGMENTS + 1):
            for key in ("start", "end", "len"):
                p.v[f"s{i}_{key}"] = tk.StringVar(value="")
            p.v[f"s{i}_on"] = tk.BooleanVar(value=False)
        p._update_len_from_range = lambda i, total=None: None
        p._writing_time = False
        p.app.schedule_preview = lambda *a, **k: None
        p.app.log = lambda *a, **k: None
        p.set_basis = lambda *a, **k: None
        p.set_scrub = lambda *a, **k: None
        p._refresh_found_button = lambda: None
        p._seg_ids = lambda: list(range(1, 5))
        p.app.set_busy = lambda *a, **k: None
        p.status = tk.StringVar(value="")
        p.found_text = tk.StringVar(value="")
        p.pv_row = tk.IntVar(value=1)
        p.art_buttons = {}
        p._auto_start = False
        found = [{"no": 1, "start": 33.0, "end": 95.0, "score": 0.9, "제목": "가",
                  "찾음": True, "첫문장찾음": True, "끝문장찾음": True},
                 {"no": 2, "start": 140.0, "end": 205.0, "score": 0.8, "제목": "나",
                  "찾음": True, "첫문장찾음": True, "끝문장찾음": True}]
        p.youtub = None
        p.apply_articles(found)
        check("1번 시작 칸", p.v["s1_start"].get() == "0:33", p.v["s1_start"].get())
        check("1번 끝 칸", p.v["s1_end"].get() == "1:35", p.v["s1_end"].get())
        check("2번 시작 칸", p.v["s2_start"].get() == "2:20", p.v["s2_start"].get())
        check("구간이 켜짐", bool(p.v["s1_on"].get()) and bool(p.v["s2_on"].get()))
        check("찾은 구간 안내 문구", "찾은 구간 2개" in p.found_text.get(), p.found_text.get())
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_manual_fill_length():
    section("9-2) 기사로 찾은 뒤 길이 칸 계산 (진짜 계산 함수)")
    p = v124.make_panel(total=600.0)
    p.v["s1_start"] = fake_var("")
    p.v["s1_end"] = fake_var("")
    p.v["s1_len"] = fake_var("")
    p.video_total = lambda: 600.0
    p._syncing_len = False
    p._len_guard = False
    p.v["s1_start"].set("0:33")
    p.v["s1_end"].set("1:35")
    p._update_len_from_range(1)
    check("시작·끝 → 길이 01:02", p.v["s1_len"].get() == "01:02", p.v["s1_len"].get())


# ================================================================ 10) 편집용 XML
def test_nle_land():
    section("10) 편집용 XML — 가로 탭에서도 구간마다 XML(+SRT)")
    mui = text_of("mode_ui.py")
    check("가로 영상 손질 줄에 XML 체크", "편집용 XML 내보내기 (XML + SRT" in mui)
    check("가로 설정에 NLE내보내기", '"NLE내보내기": bool(' in mui)
    lsrc = text_of("landscape_maker.py")
    check("가로 제작이 XML 을 만듦", "nle.export_nle(" in lsrc)
    check("원본 시각으로 만듦", "orig_video, orig_start, orig_dur = video, start, dur" in lsrc)

    with tempfile.TemporaryDirectory(prefix="t142n_") as td:
        td = Path(td)
        res = nle.export_nle(td / "NLE", "테스트", "/video/src.mp4", [(10, 40)],
                             [[0.5, 2.0, "안녕하세요", []]],
                             fps=30, width=1920, height=1080, source_duration=600)
        check("XML 파일", res["xml"].is_file() and res["xml"].suffix == ".xml", str(res))
        check("SRT 파일", res["srt"] is not None and res["srt"].is_file(), str(res.get("srt")))
        body = res["xml"].read_text(encoding="utf-8")
        check("XML 에 원본 시각", "10" in body and "file://" in body, body[:80])
        srt = res["srt"].read_text(encoding="utf-8-sig")
        check("SRT 에 자막", "안녕하세요" in srt and "-->" in srt, srt[:60])

    ff = sm.find_tool("ffmpeg")
    if not ff:
        print("  (ffmpeg 가 없어 실제 제작 검사를 건너뜀)")
        return
    with tempfile.TemporaryDirectory(prefix="t142m_") as td:
        td = Path(td)
        video = _tiny_video(td, seconds=8, scene_at=4.0)
        if not Path(video).is_file():
            print("  (검사용 영상을 만들지 못해 건너뜀)")
            return
        S = lm.load_land_settings()
        S.update({"자막사용": False, "NLE내보내기": True, "출력검증": False,
                  "음량정규화": False, "무음컷": False, "영상인코더": "CPU (libx264)",
                  "출력크기": "1280x720", "자막스타일": "박스", "로고1사용": False,
                  "로고2사용": False, "제목": False})
        made = lm.make_landscape_segments(ff, sm.find_tool("ffprobe"), video, td / "out",
                                          S, (None, None),
                                          segments=[(1, 1.0, 6.0)], progress=None)
        check("가로 구간 파일", len(made) == 1 and Path(made[0]["path"]).is_file(), str(made))
        xmls = list((td / "out" / "NLE").glob("*.xml")) if (td / "out" / "NLE").is_dir() else []
        check("가로 구간 XML", len(xmls) == 1, str(xmls))


# ================================================================ 11) Auto 단계 표시
def test_auto_stages():
    section("11) AUTO 단계 표시 — 감시 → 기사 매칭 → 자르기 → 업로드")
    src = text_of("mode_ui.py")
    check("단계 이름", 'AUTO_STAGES = ("감시 중", "기사 매칭 중", "구간 자르기 중", "업로드 중")' in src)
    check("단계 바꾸기", "def set_auto_stage" in src)
    check("기사 찾을 때 '기사 매칭 중'", 'self.set_auto_stage("기사 매칭 중"' in src)
    check("제작할 때 '구간 자르기 중'", 'self.set_auto_stage("구간 자르기 중"' in src)
    check("올릴 때 '업로드 중'", 'set_auto_stage("업로드 중"' in src)
    check("끝나면 '감시 중'", 'self.set_auto_stage("감시 중", "")' in src)

    import mode_ui
    p = v124.make_panel(total=100.0)
    p._auto_stage = None
    p._auto_detail = ""
    p.l_auto = W()
    p.l_auto_state = W()
    p.l_auto_steps = W()
    p.auto_bar = W()
    p.auto_row = W()
    p.auto_frow = W()
    p.l_auto_folder = W()
    p.b_auto = W()
    p.v["watch"] = Var(True)
    p.v["watch_dir"] = Var("/tmp/입력")
    p._auto_detail = ""
    try:
        p.set_auto_stage("기사 매칭 중", "a.mp4")
        txt = p.l_auto_steps.cget("text")
        check("단계 줄에 네 단계", all(x in txt for x in mode_ui.LandscapePanel.AUTO_STAGES), txt)
        check("지금 단계에 ▶", "▶ 기사 매칭 중" in txt, txt)
        check("AUTO 제목에 단계", "기사 매칭 중" in p.l_auto.cget("text"), p.l_auto.cget("text"))
    except Exception as e:
        check("단계 표시 동작", False, repr(e))


# ================================================================ 실행
def main():
    print("쇼츠 메이커 v1.4.2 검사")
    prev.main()
    print()
    test_version()
    test_shorts_segment_fields()
    test_land_rows_and_article()
    test_model_choice()
    test_model_download_flow()
    test_nav_real_tk()
    test_log_ratio()
    test_match_engine()
    test_fast_pipeline()
    test_boundary_detect()
    test_manual_fill_real_tk()
    test_manual_fill_length()
    test_nle_land()
    test_auto_stages()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
