# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2 — 창 프로그램 (더블클릭으로 실행)

v2 화면
  - 위: 프리셋 고르기 · 저장/삭제, GPU 가속 상태 배지
  - 왼쪽: 파일 / 구간·제목 / 배경 / 제목 모양 / 말자막 모양 / 옵션·성능 카드
  - 오른쪽: 실시간 미리보기(설정을 바꾸면 0.4초 뒤 저절로 다시 그림) + 진행 기록
"""

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path

import watcher
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

FROZEN = bool(getattr(sys, "frozen", False))
HERE = (Path(getattr(sys, "_MEIPASS", "") or Path(sys.executable).resolve().parent)
        if FROZEN else Path(__file__).resolve().parent)
sys.path.insert(0, str(HERE))


# 창 프로그램(pythonw·.app)은 콘솔이 없어 출력할 곳이 없음 → 쓰는 폴더의 오류기록.txt 로 보냅니다.
# v1.3.1 — 이 설정을 프로그램 파일 import 보다 **먼저** 합니다. (예전에는 import 가 실패하면
#   기록할 곳도 없이 조용히 죽였습니다 — v1.3.0 설치형이 updater.py 가 빠져 안 열리던 사고)
# 맥 .app 은 꾸러미 안이 읽기 전용이라 ~/Documents/Shortmaker 에 씁니다.
def _log_dir():
    """오류기록을 쓸 폴더 — 설치 폴더(윈도우) 또는 ~/Documents/Shortmaker(맥 .app)"""
    if FROZEN and sys.platform == "darwin":
        cands = (Path.home() / "Documents" / "Shortmaker",
                 Path.home() / "Library" / "Application Support" / "Shortmaker")
    elif FROZEN:
        cands = (Path(sys.executable).resolve().parent, HERE)
    else:
        cands = (HERE,)
    for cand in cands:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".쓰기확인"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return cand
        except Exception:
            continue
    return cands[0]


_SINK = None
if sys.stdout is None or sys.stderr is None:
    try:
        _SINK = open(_log_dir() / "오류기록.txt", "a", encoding="utf-8", buffering=1)
    except Exception:
        _SINK = None
    if _SINK is not None:
        sys.stdout = sys.stdout or _SINK
        sys.stderr = sys.stderr or _SINK


def _log_exc_text():
    """마지막 예외를 글자로 — 기록지에 쓰고 창에도 짧게 보여 줍니다"""
    text = traceback.format_exc()
    try:
        print(text, flush=True)
    except Exception:
        pass
    return text


sys.excepthook = lambda tp, val, tb: print("".join(traceback.format_exception(tp, val, tb)), flush=True)

# 프로그램 파일은 하나라도 빠지면 창이 뜨지 않습니다 → 실패하면 이유를 남기고 알려 줍니다
try:
    import shorts_maker as sm  # noqa: E402
    import cohere_stt as cohere_stt  # noqa: E402  v1.5.5 — 선택형 음성 엔진(Cohere 2.0 / Nano)
    import license_manager as lic  # noqa: E402   정품 인증
    import license_ui as lic_ui  # noqa: E402      인증 창·글꼴 안내 창
    import mode_ui  # noqa: E402                  v1.2.2 — 구간 4개 · 썸네일 17종 · 16:9 유튜브 받기
    import ui_widgets as uw  # noqa: E402         v1.2.1 — 큰 체크·라디오 · 창 크기 맞춤
    import layout_prefs  # noqa: E402             v1.4.6 — 카드 배치 편집(layout.json)
    import layout_editor  # noqa: E402            v1.4.6 — [⚙ 배치 편집] 창
    import scroll_util  # noqa: E402              v1.5.1 — 맥 휠/트랙패드 스크롤
except Exception:
    _tb = _log_exc_text()
    try:
        messagebox.showerror(
            "쇼츠 메이커",
            "프로그램을 시작하지 못했습니다.\n\n"
            + _tb.strip().splitlines()[-1] + "\n\n"
            "설치 파일을 다시 받아 덮어쓰기 설치해 주세요.\n"
            "(자세한 내용은 설치 폴더의 오류기록.txt 에 있습니다)")
    except Exception:
        pass
    raise SystemExit(1)

STATE_FILE = sm.BASE / "창설정.json"


def updater_module():
    """업데이트 확인 모듈(updater.py)은 [🔄 업데이트 확인] 을 눌렀을 때만 불러옵니다 — v1.3.1

    파일이 없거나 깨져 있어도 나머지 기능(제작·미리보기)은 그대로 쓸 수 있게 합니다.
    """
    global _UPDATER
    if _UPDATER is None:
        import importlib
        _UPDATER = importlib.import_module("updater")
    return _UPDATER


_UPDATER = None
UPDATE_PAGE = "https://github.com/ju78young/Shortmaker/releases/latest"   # updater.py 가 없어도 보여 줄 주소

# 글씨 크기 — 카드 제목 13pt, 항목 라벨 12pt(주요 라벨 굵게), 입력칸 12pt
FONT_NAME = "맑은 고딕"
F_BODY = (FONT_NAME, 13)              # 항목 라벨·체크박스·라디오
F_BOLD = (FONT_NAME, 13, "bold")      # 주요 라벨(시작·끝·제목, 공개 등)
F_HEAD = (FONT_NAME, 14, "bold")      # 카드 제목(섹션 헤더)
F_SMALL = (FONT_NAME, 11)             # 설명·힌트 글
F_INPUT = (FONT_NAME, 13)             # 입력칸(Entry·Combobox·Spinbox)
F_BIG = (FONT_NAME, 13)               # 시작·끝·제목 입력칸, 제작 목록
F_GO = (FONT_NAME, 16, "bold")        # 제작 시작 버튼
F_APP = (FONT_NAME, 19, "bold")       # 창 제목

BG = "#e7ecf3"
CARD = "#ffffff"
CARD_LINE = "#b7c5d8"          # 카드 테두리 — 배경과 뚜렷이 구분
CARD_HEAD = "#e8f0f9"          # 카드 제목 띠 바탕
LINE = "#d8dee8"
TEXT = "#1e232b"
MUTED = "#65717f"
HEAD = "#0d3c6b"
ACCENT = "#1565c0"
GO = "#17803d"
GO_HOVER = "#0f6a30"
PREVIEW_BG = "#12161c"
PV_W, PV_H = 330, 586
PV_MIN_H = 220            # 미리보기 최소 높이(px) — 이보다 작아지지 않음
LEFT_MIN, RIGHT_MIN = 470, 400   # 좌우 칸 최소 폭 — 경계선을 끌어도 이보다 작아지지 않음
# 3단(32인치 대화면) — 1단 · 2단 · 3단 최소 폭과 처음 3단으로 열 화면 크기
#   v2.1.5 — 칸 안 내용과 경계선 사이에 SASH_GAP 만큼 여백을 두어 단추가 경계선에 닿지 않게
#   (그래서 최소 폭을 조금 넓혔습니다 — 좁아져도 단추 글자가 안 잘리게)
LEFT_MIN3, MID_MIN3, RIGHT_MIN3 = 400, 395, 340
LAYOUT3_SCREEN = (1800, 950)     # 화면이 이보다 크면 처음부터 3단
LOG_MIN_H = 190                  # 3단 오른쪽 '진행 기록' 몫(px) — 미리보기 크기 계산에서 뺀다
SASH_W = 11               # 좌우 경계선(손잡이) 두께
# v2.1.5 — 칸 내용과 경계선(사시) 사이 여백. 버튼에 마우스를 올렸는데 좌우 화살표(폭 조절)
#   커서가 뜨던 문제를 없앱니다 — 단추와 경계선이 바로 붙지 않게 안쪽에 이만큼 띄움.
SASH_GAP = 9
# v1.5.1 — 휠을 가로채지 않을 위젯(스스로 스크롤하는 것들)
_WHEEL_SKIP = (ttk.Treeview, tk.Text, tk.Scrollbar, ttk.Scrollbar, ScrolledText)

# 유튜브 자동 업로드 카드 (켜면 초록 테두리·바탕으로 바뀜)
UB_BG_OFF = "#f4f6fa"
UB_LINE_OFF = "#c7d0dd"
UB_BG_ON = "#e9f7ee"
UB_LINE_ON = "#1f7a3d"
PRIVACY_LABELS = {"private": "비공개 (private)", "unlisted": "일부공개 (unlisted)", "public": "공개 (public)"}

VIDEO_TYPES = [("동영상", " ".join("*" + e for e in sorted(sm.VIDEO_EXT))), ("모든 파일", "*.*")]
IMAGE_TYPES = [("이미지", " ".join("*" + e for e in sm.IMAGE_EXT)), ("모든 파일", "*.*")]

STYLE_LABELS = {"박스": "박스 (글자 길이에 맞춤)", "바": "바 (화면 폭 전체)", "테두리": "테두리만 (박스 없음)"}
MODE_LABELS = {"black": "검정 배경", "blur": "blur 배경", "crop": "꽉 채우기", "image": "사진 배경"}
ACCEL_CHOICES = {"자동": "자동", "GPU": "gpu", "CPU": "cpu"}
ACCEL_BACK = {"gpu": "GPU", "cpu": "CPU", "자동": "자동"}
ENCODER_AUTO, ENCODER_CPU = "자동 (GPU 우선)", "CPU (libx264)"
NO_PRESET = "(직접 설정)"

# v1.4.2 — 미리보기 아래 조작부 (미리보기·가로 탭이 같은 색을 씁니다)
NAV_BG, NAV_BTN, NAV_HOVER = "#1f2937", "#334155", "#475569"
NAV_TXT, NAV_ACCENT, NAV_ACCENT_HOVER, NAV_MUTED = "#e8eef6", "#2563eb", "#1d4ed8", "#9aa8b8"

# ------------------------------------------------------------ 성능 계측 (v1.4.8)
# 탭을 바꿀 때 어디서 시간이 가는지 숫자로 보려고 둡니다.
# 평소에는 아무 일도 하지 않고, 환경변수 SHORTMAKER_PROFILE=1 일 때만 한 줄씩 찍습니다.
PROFILE_ON = str(os.environ.get("SHORTMAKER_PROFILE", "")).strip() not in ("", "0")


class Profile:
    """한 동작(탭 전환 등)의 단계별 소요시간(ms) — SHORTMAKER_PROFILE=1 일 때만"""

    def __init__(self, name):
        self.name = name
        self.t0 = time.perf_counter()
        self._last = self.t0
        self.parts = []

    def mark(self, label):
        now = time.perf_counter()
        self.parts.append((label, (now - self._last) * 1000.0))
        self._last = now
        return now

    def done(self):
        total = (time.perf_counter() - self.t0) * 1000.0
        body = " · ".join(f"{k} {v:.1f}" for k, v in self.parts)
        try:
            print(f"[PROFILE] {self.name}: 합계 {total:.1f}ms" + (f" | {body}" if body else ""),
                  flush=True)
        except Exception:
            pass
        return total


def prof(name):
    """계측을 켰을 때만 Profile 을 돌려줍니다 (아니면 None — 호출부는 if p: p.mark(...))"""
    return Profile(name) if PROFILE_ON else None


# ------------------------------------------------------------ 탭별 화면 참조 (v1.4.8)
# 탭마다 따로 만드는 위젯들 — 처음 만들 때 이 이름들을 그 탭의 dict 에 담아 두고,
# 탭을 바꿀 때 그 탭의 참조로 갈아 끼웁니다. (앱 어트리뷰트 하나를 덮어쓰던 구조를 정리)
VIEW_ATTRS = (
    "body", "bottombar", "pw", "ub_outer", "ub_card", "ub_paint",
    "left", "right", "mid", "lcanvas", "rcanvas", "mcanvas", "cols",
    "_col_panes", "_cards_ui", "_wrap_left", "_wrap_mid", "_wrap_right",
    "_wrap_by_col", "_wrap_cur", "_col3_h", "_sash_placed", "_sash_ok", "_pw_w",
    "_mp_h", "_rp_h", "_pv_pane_h", "_pv_scale", "_nav_holder", "_nav_built",
    "_layout_ready_at", "_shorts_model_btnrow", "_len_guard_s", "_shorts_nav",
    "logbox", "log_pane", "cmd", "txt_desc", "tree_yt",
    "pv_pane", "pv_hold", "pv_label", "pv_hint", "rp", "mp",
    "pv_w", "pv_h", "preview_img",
    "land_panel", "thumb_panel", "yt_panel",
    "b_go", "b_stop", "pb", "b_publish", "b_publish2", "b_play", "b_autopub", "l_status",
    "b_s_start", "b_s_end", "b_model_dl", "b_model_cancel", "b_ytdl",
    "e_start", "e_end", "e_slen", "e_url", "e_title", "e_tags",
    "v_s_start", "v_s_end", "v_s_len",
    "chk_silence", "chk_loud", "chk_safezone", "chk_nle", "chk_open", "chk_upload",
    "cb_model", "cb_privacy", "cb_subfx", "cb_sfont", "cb_tfont",
    "l_model_note", "l_dl", "l_s_pv", "l_ub_state", "l_ub_privacy", "l_ub_tags",
    "l_ub_hint", "l_ub_desc", "l_yt_badge",
    "btn_scolor", "btn_sbar", "btn_tcolor", "btn_shi", "btn_bg",
    "sb_pad", "sb_barh", "_model_cancel_btn",
)
# 새로 만들 때 None 으로 지우지 않는 것 (크기·그림은 그대로 두고 다시 계산됨)
VIEW_KEEP = ("pv_w", "pv_h", "preview_img")


HELP = ("한 줄에 쇼츠 1개 ─ 시작-끝 제목   (시간과 제목 사이는 한 칸 띄우기)\n"
        "30:20-30:50 소치동 개올림픽 · 3분10초~3분40초 반도체 · 1:05:00-1:06:00 시:분:초\n"
        "12:00 → 12분부터 60초 · 제목에 | 를 넣으면 두 줄 · # 으로 시작하는 줄은 무시")

# 프리셋 값을 GUI 칸에 직접 넣는 키 / 나머지는 '덮어쓰기'로 설정에만 반영
GUI_PRESET_KEYS = {
    "화면모드", "배경색", "배경이미지", "세로이동", "위자르기", "아래자르기",
    "원본확대", "가로이동", "원본세로이동",
    "상단크기", "상단가로", "상단세로",
    "하단크기", "하단가로", "하단세로",
    "하단2크기", "하단2가로", "하단2세로",
    "제목", "제목크기", "제목가로비율", "제목색", "제목Y",
    "자막", "자막스타일", "글자크기", "글자색", "박스색", "강조색",
    "바높이", "간격", "테두리두께", "반응형", "모델", "가속", "영상인코더",
}


def privacy_label(value):
    """'unlisted' / '일부공개' / '일부공개 (unlisted)' → 콤보박스에 보여 줄 이름"""
    v = str(value or "").strip()
    if v in PRIVACY_LABELS:
        return PRIVACY_LABELS[v]
    if v in PRIVACY_LABELS.values():
        return v
    low = v.lower()
    if "unlist" in low or "일부" in v:
        return PRIVACY_LABELS["unlisted"]
    if "public" in low or v == "공개":
        return PRIVACY_LABELS["public"]
    return PRIVACY_LABELS["private"]


def privacy_key(value):
    """콤보박스 이름 → 유튜브에 보내는 값(private / unlisted / public)"""
    v = str(value or "").strip()
    for key, label in PRIVACY_LABELS.items():
        if v == label:
            return key
    if v in PRIVACY_LABELS:
        return v
    low = v.lower()
    if "unlist" in low or "일부" in v:
        return "unlisted"
    if "public" in low or v == "공개":
        return "public"
    return "private"


def dpi_aware():
    """Windows 고해상도 화면에서 글자가 뿌옇게 번지는 것 방지 (맥·리눅스에서는 그냥 넘어감)"""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
    except Exception:
        return
    # 1) 화면마다 배율이 다른 모니터(4K 노트북 + 외부 모니터)에도 선명하게
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def ui_scale(root) -> float:
    """화면 배율 (96dpi = 1.0) — 4K 16인치(250%) 화면이면 2.5

    Tk 는 글자 크기(포인트)만 화면 배율을 따르고 창 크기·여백·그림은 픽셀 고정이라,
    배율이 높은 화면에서는 글자만 커지고 칸이 모자라 잘립니다. 그 둘을 같은
    비율로 키우려고 이 값을 씨서 창 크기·최소 폭·미리보기 크기를 함께 늘립니다.
    """
    try:
        s = float(root.winfo_fpixels("1i")) / 96.0
    except Exception:
        s = 1.0
    return max(1.0, min(2.6, s))

class SubtitleEditor(tk.Toplevel):
    """음성 인식 결과를 확인·수정하는 창. on_done(결과): 고친 목록 / [] / 'retry' / None"""

    def __init__(self, master, info, chunks, from_cache, on_done):
        super().__init__(master)
        idx, n, label, start, dur = info
        self.on_done, self.dur, self.finished = on_done, dur, False
        self.title(f"자막 확인·수정  ({idx}/{n})  {label.replace('|', ' ')}")
        uw.size_dialog(self, parent=master, base_w=940, base_h=680)
        self.minsize(int(720 * uw.ui_scale(self)), int(420 * uw.ui_scale(self)))
        self.configure(bg=BG)
        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        head = tk.Frame(self, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        head.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(head, text=f"구간 {sm.fmt_time(start)} ~ {sm.fmt_time(start + dur)}  ({dur:.0f}초)",
                 bg=CARD, fg=HEAD, font=(FONT_NAME, 12, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(head, fg=MUTED, bg=CARD, justify="left", font=F_BODY, text=(
            "• 잘못 인식된 글자를 고치고 [✔ 이 자막으로 제작]을 누르세요.\n"
            "• 글자 칸을 비우면 그 줄은 빠집니다.  • 시간은 이 구간 시작부터의 초 단위입니다.")).pack(
            anchor="w", padx=10, pady=(2, 8))
        if from_cache:
            tk.Label(head, fg=ACCENT, bg=CARD, font=F_SMALL,
                     text="※ 전에 고쳐 둔 자막을 불러왔습니다. 새로 인식하려면 [다시 인식]을 누르세요.").pack(
                anchor="w", padx=10, pady=(0, 8))

        cols = tk.Frame(self, bg=BG)
        cols.pack(fill="x", padx=14)
        for text, w in (("#", 4), ("시작(초)", 9), ("끝(초)", 9), ("자막", 0)):
            tk.Label(cols, text=text, width=w or None, bg=BG, fg=MUTED, font=F_BOLD).pack(side="left", padx=3)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        self.canvas = tk.Canvas(body, highlightthickness=0, bg=BG)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # v1.5.1 — 맥은 delta 가 ±1 이라 int(-delta/120) 이 0 → 예전엔 안 내려갔습니다.
        #   칸에 표시를 해 두면 창 전체에 걸린 WheelRouter 가 '마우스 아래' 칸을 찾습니다.
        scroll_util.mark(self.canvas, self.canvas)
        scroll_util.mark(self.inner, self.canvas)
        scroll_util.bind_wheel(self.inner, self.canvas)

        self.rows = []
        for c in chunks:
            self.add_row(c[0], c[1], c[2], c)
        if not chunks:
            tk.Label(self.inner, text="인식된 말이 없습니다. [＋ 줄 추가]로 직접 넣을 수 있어요.",
                     bg=BG, fg=MUTED, font=F_BODY).pack(pady=20)

        foot = tk.Frame(self, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        foot.pack(fill="x", padx=12, pady=10)
        ttk.Button(foot, text="＋ 줄 추가", command=self.add_empty).pack(side="left", padx=8, pady=8)
        ttk.Button(foot, text="✔ 이 자막으로 제작", style="Go.TButton", command=self.ok).pack(side="right", padx=8, pady=8)
        ttk.Button(foot, text="자막 없이 제작", command=lambda: self.finish([])).pack(side="right", padx=4)
        ttk.Button(foot, text="다시 인식", command=lambda: self.finish("retry")).pack(side="right", padx=4)
        ttk.Button(foot, text="취소 (제작 중지)", command=self.cancel).pack(side="right", padx=4)
        self.lift()
        self.focus_force()
        self.grab_set()

    def add_row(self, a, b, text, orig=None):
        r = tk.Frame(self.inner, bg=BG)
        r.pack(fill="x", pady=1)
        row = {"frame": r, "a": tk.StringVar(value=f"{a:.2f}"), "b": tk.StringVar(value=f"{b:.2f}"),
               "t": tk.StringVar(value=text), "orig": orig}
        tk.Label(r, text=str(len(self.rows) + 1), width=4, bg=BG, fg=MUTED, font=F_BODY).pack(side="left", padx=2)
        ttk.Entry(r, textvariable=row["a"], width=9, font=F_BODY).pack(side="left", padx=2)
        ttk.Entry(r, textvariable=row["b"], width=9, font=F_BODY).pack(side="left", padx=2)
        e = ttk.Entry(r, textvariable=row["t"], font=(FONT_NAME, 12))
        e.pack(side="left", fill="x", expand=True, padx=2)
        ttk.Button(r, text="✕", width=3, command=lambda: row["t"].set("")).pack(side="left", padx=2)
        self.rows.append(row)
        return e

    def add_empty(self):
        last = 0.0
        for row in self.rows:
            try:
                last = max(last, float(row["b"].get()))
            except ValueError:
                pass
        a = min(last, max(0.0, self.dur - 0.5))
        e = self.add_row(a, min(self.dur, a + 2.0), "")
        self.update_idletasks()
        self.canvas.yview_moveto(1.0)
        e.focus_set()

    def ok(self):
        out = []
        for i, row in enumerate(self.rows, 1):
            t = row["t"].get().strip()
            if not t:
                continue
            try:
                a, b = float(row["a"].get()), float(row["b"].get())
            except ValueError:
                messagebox.showwarning("자막 확인", f"{i}번 줄의 시간이 숫자가 아닙니다.", parent=self)
                return
            if not (0 <= a < b):
                messagebox.showwarning("자막 확인", f"{i}번 줄: 끝 시간이 시작 시간보다 커야 합니다.", parent=self)
                return
            o = row["orig"]
            same = (o is not None and t == o[2] and f"{a:.2f}" == f"{o[0]:.2f}" and f"{b:.2f}" == f"{o[1]:.2f}"
                    and len(o) > 3 and o[3])
            words = o[3] if same else sm.retime_words(a, b, t)
            out.append([a, b, t, words])
        out.sort(key=lambda c: c[0])
        self.finish(out)

    def cancel(self):
        if messagebox.askyesno("자막 확인", "제작을 중지할까요?", parent=self):
            self.finish(None)

    def finish(self, result):
        if self.finished:
            return
        self.finished = True
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.on_done(result)


class App:
    def __init__(self, root):
        self.root = root
        # v1.5.1 — 휠 한 번만 창 전체에 걸고 '마우스 아래' 칸을 찾아 스크롤 (맥 대응)
        self._wheel = scroll_util.WheelRouter(root).install()
        self.q = queue.Queue()
        self.stop_flag = threading.Event()
        self.watch_flag = threading.Event()
        # v2.1.9 — 감시 스레드는 세대마다 제 Event 를 따로 갖습니다(이중 감시 방지)
        self._watch_events = []
        self._watch_threads = []
        self._watch_watcher = None
        self._edit_waits = []      # 자막 수정 창을 기다리는 작업 스레드 (닫을 때 풀어 줌)
        self._shutdown_done = False
        self.busy = False
        self.ready = False
        self.preview_img = None
        self.pv_running = False
        self.pv_pending = False
        self._pv_job = None
        self._sum_job = None
        self._save_job = None      # v1.4.8 — 창설정 저장 미루기(디바운스)
        self._fin_job = None       # v1.4.8 — '완성된 쇼츠' 목록 갱신 미루기
        self._layout_job = None    # v1.4.8 — <Configure> 몰아서 한 번
        self._pv_last = {}         # v1.4.8 — 탭별 마지막으로 그린 미리보기(그림·서명)
        self._tab_views = {}       # v1.4.8 — 탭별 화면(위젯 참조) 캐시
        self._tab_hosts = {}       # v1.4.8 — 탭별 담는 틀 (root 아래)
        self._view_host = None
        self._log_lines = []       # v1.4.8 — 진행 기록은 탭과 상관없이 하나의 버퍼
        self._log_seq = 0
        self.overlay = {}          # 프리셋에서 온, 화면에 칸이 없는 설정값
        sm.LOG_HOOK = lambda line: self.q.put(line)
        self.lic_cfg = lic.load_config()   # 정품 인증 설정(배지·인증 정보 창)

        root.title(f"쇼츠 메이커 v{sm.APP_VERSION} · 제작자 Jang Juyoung")
        try:
            sw, sh = int(root.winfo_screenwidth()), int(root.winfo_screenheight())
        except Exception:
            sw, sh = 1920, 1080
        if sw <= 0 or sh <= 0:
            sw, sh = 1920, 1080
        # 화면 배율 — 4K 16인치처럼 배율이 높은 화면에서는 창도 같은 비율로 키운다
        self.ui = ui_scale(root)
        lw, lh = sw / self.ui, sh / self.ui          # 배율을 벗긴 '논리' 화면 크기
        st = self.load_state()
        # v1.4.6 — 카드 배치(layout.json) — 어느 단에 무엇을 둘지, 숨길지, 접을지
        self.layout_file = STATE_FILE.parent / "layout.json"
        self.layout_data = layout_prefs.load(self.layout_file)
        self._cards_ui = {}
        self._col_panes = {}
        self._pv_scale = 1.0
        # 레이아웃 — 화면이 크면(32인치 등) 처음부터 3단, 좁으면 2단. 지난번에 고른 값이 먼저다.
        big = lw >= LAYOUT3_SCREEN[0] and lh >= LAYOUT3_SCREEN[1]
        self.layout = str(st.get("layout") or ("3" if big else "2"))
        if self.layout not in ("2", "3"):
            self.layout = "2"
        # 탭 — 쇼츠(9:16) · 가로(16:9) · 썸네일. 기본은 쇼츠.
        #  ('mode' 는 예전부터 배경 모드(black/blur…)라 저장 키를 'tab' 으로 따로 씁니다)
        self.mode = str(st.get("tab") or "shorts")
        if self.mode not in ("shorts", "land", "thumb", "yt"):
            self.mode = "shorts"
        self._mode_state = st.get("mode_state") if isinstance(st.get("mode_state"), dict) else {}
        self.thumb_file = str(st.get("thumb_for_upload") or "")
        self.land_panel = None
        self.thumb_panel = None
        self.yt_panel = None
        self._yt_rows = []          # 유튜브 탭을 닫아도 '완성 목록' 상태를 지킨다
        # v1.4.2 — 진행 기록이 처음부터 넉넉히 보이게 (미리보기 58 : 기록 42)
        self._log_ratio = 0.58
        self._log_sash_v = 2
        try:
            self._log_ratio = min(0.90, max(0.30, float(st.get("log_ratio", 0.58) or 0.58)))
            self._log_sash_v = int(st.get("log_sash_v", 0) or 0)
        except (TypeError, ValueError):
            self._log_ratio = 0.58
        if self._log_sash_v < 2:
            # 예전 판에서 쓰던 72:28 을 그대로 쓰면 기록이 좁아 보입니다 — 한 번만 새 값으로
            self._log_ratio = 0.58
            self._log_sash_v = 2
        self._pv_pane_h = 0
        self._pv_at = None          # v1.4.2 — 쇼츠 미리보기를 볼 시각(초). None 이면 첫 구간 시작
        self._model_dl = None       # 모델 내려받기 진행 중 표시
        # 창 크기 — 논리 크기로 계산한 뒤 화면 배율을 곱해 연다 (4K 250% 화면에서도
        #  화면을 거의 채우므로 처음 열 때 글자·칸이 모자라지 않는다)
        if self.layout == "3":
            win_w = min(max(1280, lw - 20), 2400)
            win_h = min(max(780, lh - 30), 1400)
            root.minsize(min(int(1150 * self.ui), int(win_w)), min(int(720 * self.ui), int(win_h)))
        else:
            win_w = min(max(1000, lw - 20), 1560)
            win_h = min(max(680, lh - 55), 1040)
            root.minsize(min(int(960 * self.ui), int(win_w)), min(int(640 * self.ui), int(win_h)))
        win_w = int(min(win_w * self.ui, sw))
        win_h = int(min(win_h * self.ui, sh))
        root.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 3)}")
        root.resizable(True, True)
        # 좌우 분할(설정 : 미리보기) 상태 — 지난번에 맞춰 둔 비율을 기억한다
        self.split_ratio = 0.57
        try:
            s3 = [float(v) for v in (st.get("split3") or [0.335, 0.665])][:2]
        except (TypeError, ValueError):
            s3 = [0.335, 0.665]
        self.split3 = [min(0.58, max(0.18, s3[0])), min(0.82, max(0.45, s3[-1]))]
        # v1.4.5 — 16:9 탭 3단은 1단(설정) · 2단(구간+진행기록) · 3단(큰 미리보기) 비율을 따로 기억
        try:
            l3 = [float(v) for v in (st.get("split3_land") or [0.225, 0.60])][:2]
        except (TypeError, ValueError):
            l3 = [0.225, 0.60]
        self.split3_land = [min(0.45, max(0.16, l3[0])), min(0.80, max(0.42, l3[-1]))]
        # 3단 2열의 카드 : 진행 기록 높이 비율 (v1.4.4 — 진행 기록을 2단으로)
        self._mid_ratio = 0.70
        try:
            self._mid_ratio = min(0.85, max(0.25, float(st.get("mid_ratio", 0.70) or 0.70)))
        except (TypeError, ValueError):
            self._mid_ratio = 0.62
        self._mp_h = 0
        self.mp = None
        self.rp = None
        self._sash_placed = False
        self._sash_ok = False
        self._pv_size_job = None
        self._pv_err_last = ""
        self.setup_running = False
        # 오른쪽 미리보기 크기 — 처음엔 여유 있게 잡고, 창이 뜨면 실제 칸 크기로 다시 계산
        self.pv_h = int(max(320 * self.ui, min((PV_H + 120) * self.ui, win_h - 560 * self.ui)))
        self.pv_w = int(self.pv_h * 9 / 16)
        root.configure(bg=BG)
        root.option_add("*Font", F_BODY)
        try:
            root.tk.call("tk", "scaling", max(1.0, root.winfo_fpixels("1i") / 72.0))
        except Exception:
            pass
        self._styles()

        self.ffmpeg = sm.find_tool("ffmpeg")
        self.ffprobe = sm.find_tool("ffprobe")
        sm.ensure_dirs()
        sm.ensure_default_presets()
        S = sm.load_settings()
        try:
            self.split_ratio = min(0.80, max(0.30, float(st.get("split", 0.57) or 0.57)))
        except Exception:
            self.split_ratio = 0.57

        # ---------------------------------------------------------- 값(변수)
        self.v_video = tk.StringVar(value=st.get("video", ""))
        # 화면 배치(2단 / 3단) · 유튜브 링크와 받기 진행 문구
        self.v_layout = tk.StringVar(value=self.layout)
        self.v_url = tk.StringVar(value=str(st.get("yt_url", "")))
        self.v_dl = tk.StringVar(value="")
        self.dl_running = False
        self.dl_target = "shorts"        # "shorts" = 쇼츠 탭, "land" = 16:9 탭 원본 영상으로
        self._dl_pct = -10
        self._pending_url = ""
        self._col3_h = 0
        self.v_top = tk.StringVar(value=st.get("top", S["상단이미지"]))
        self.v_bot = tk.StringVar(value=st.get("bottom", S["하단이미지"]))
        self.v_bot2 = tk.StringVar(value=st.get("bottom2", S["하단이미지2"]))
        # 로고 크기(%)·가로·세로 이동(px) — 상단 1 · 하단 2
        def g(key, val, dflt):
            raw = st.get(key, val)
            try:
                return f"{float(raw):g}"
            except (TypeError, ValueError):
                return f"{dflt:g}"
        self.v_lg_tp = tk.StringVar(value=g("top_pct", S["상단크기"], 100))
        self.v_lg_tx = tk.StringVar(value=g("top_x", S["상단가로"], 0))
        self.v_lg_ty = tk.StringVar(value=g("top_y", S["상단세로"], 0))
        self.v_lg_bp = tk.StringVar(value=g("bot_pct", S["하단크기"], 100))
        self.v_lg_bx = tk.StringVar(value=g("bot_x", S["하단가로"], 0))
        self.v_lg_by = tk.StringVar(value=g("bot_y", S["하단세로"], 0))
        self.v_lg_b2p = tk.StringVar(value=g("bot2_pct", S["하단2크기"], 100))
        self.v_lg_b2x = tk.StringVar(value=g("bot2_x", S["하단2가로"], 0))
        self.v_lg_b2y = tk.StringVar(value=g("bot2_y", S["하단2세로"], 0))
        self.v_out = tk.StringVar(value=st.get("out", str(sm.완성)))
        self.v_dur = tk.StringVar(value="")
        self.v_pv_clock = tk.StringVar(value="00:00")
        self.v_sub = tk.BooleanVar(value=st.get("sub", S["자막"]))
        self.v_title = tk.BooleanVar(value=st.get("title", S["제목"]))
        self.v_job_title = tk.StringVar(value=str(st.get("job_title", "")))
        self.v_mode = tk.StringVar(value=st.get("mode") if st.get("mode") in MODE_LABELS
                                    else S["화면모드"])
        self.v_bgcolor = tk.StringVar(value=st.get("bg_color", S["배경색"] or "000000"))
        self.v_bgimage = tk.StringVar(value=str(st.get("bg_image", S.get("배경이미지") or "")))
        self.v_vshift = tk.StringVar(value=str(st.get("vshift", S["세로이동"])))
        self.v_zoom = tk.StringVar(value=str(st.get("zoom", f"{S['원본확대']:g}")))
        self.v_hpan = tk.StringVar(value=str(st.get("hpan", f"{S['가로이동']:g}")))
        self.v_vpan = tk.StringVar(value=str(st.get("vpan", f"{S['원본세로이동']:g}")))
        self.v_crop_t = tk.StringVar(value=str(st.get("crop_top", f"{S['위자르기']:g}")))
        self.v_crop_b = tk.StringVar(value=str(st.get("crop_bottom", f"{S['아래자르기']:g}")))
        self.v_barh = tk.StringVar(value=str(st.get("bar_h", S["바높이"])))
        self.v_model = tk.StringVar(value=st.get("model", S["모델"]))
        # v1.5.5 — 음성 엔진 (Whisper 기본 / Cohere 2.0 / Cohere 2.0 Nano)
        self.v_engine = tk.StringVar(
            value=cohere_stt.LABEL.get(cohere_stt.normalize(st.get("engine", S.get("음성엔진"))),
                                       cohere_stt.LABEL["whisper"]))
        self.v_edit = tk.BooleanVar(value=st.get("edit_subs", True))
        self.v_srt = tk.BooleanVar(value=st.get("save_srt", S["srt저장"]))
        self.v_watch = tk.BooleanVar(value=bool(st.get("watch", False)))
        # v1.5.6 — AUTO: OBS 가 녹화하는 동안 미리 받아쓰기 (실시간 분석) · 지금 도는 세션
        try:
            import landscape_maker as _lm_live
            _live_default = bool(_lm_live.load_land_settings().get("실시간받아쓰기", True))
        except Exception:
            _live_default = True
        self.v_live = tk.BooleanVar(value=bool(st.get("live_stt", _live_default)))
        # v2.3.0 — 녹화 중 화면·얼굴 실시간 분석 (받아쓰기와 나란히)
        try:
            _livev_default = bool(_lm_live.load_land_settings().get("실시간화면분석", True))
        except Exception:
            _livev_default = True
        self.v_livevideo = tk.BooleanVar(value=bool(st.get("live_video", _livev_default)))
        # v2.3.0 — Auto 동작: 'full' 끝까지 자동(자르기+유튜브) / 'segments' 구간만 찾기(확인 후 제작)
        _am0 = str(st.get("auto_mode") or "")
        if _am0 not in ("full", "segments"):
            try:
                _am0 = str(_lm_live.load_land_settings().get("Auto동작") or "full")
            except Exception:
                _am0 = "full"
        self.v_auto_mode = tk.StringVar(value=("segments" if _am0 == "segments" else "full"))
        self._lives = {}                 # 경로 문자열 → live_stt.LiveTranscriber
        self._live_videos = {}           # 경로 문자열 → live_video.LiveVideoAnalyzer
        self._begun = set()              # 이미 분석을 시작한 파일 (실시간 세션 중복 방지)
        self.v_watch_state = tk.StringVar(value="")
        # v1.5.1 — AUTO 모드가 지금 무엇을 하는지 (상단 AUTO 바·상태 줄·진행 기록)
        self.v_auto_stage = tk.StringVar(value="")      # 대기 / 감지 / 처리 중 / 완료 / 오류
        self.v_auto_detail = tk.StringVar(value="")
        self.v_auto_file = tk.StringVar(value="")
        self.v_auto_seen_at = tk.StringVar(value="")     # 마지막으로 폴더를 살펴본 시각
        self.v_watch_dir = tk.StringVar(value=str(st.get("watch_dir", sm.입력)))
        self.v_open_done = tk.BooleanVar(value=bool(st.get("open_done", True)))
        self.v_react = tk.BooleanVar(value=st.get("reactive", S["반응형"]))
        # v1.4.0 — 영상 손질 옵션 (설정.ini [편집] 값을 창이 기억)
        self.v_silence = tk.BooleanVar(value=bool(st.get("silence_cut", S.get("무음컷", False))))
        self.v_sil_db = tk.StringVar(value=str(st.get("silence_db", S.get("무음임계", -35))))
        self.v_sil_min = tk.StringVar(value=str(st.get("silence_min", S.get("무음최소", 0.8))))
        self.v_loud = tk.BooleanVar(value=bool(st.get("loudnorm", S.get("음량정규화", True))))
        self.v_safezone = tk.BooleanVar(value=bool(st.get("safe_zone", S.get("안전영역", False))))
        self.v_subfx = tk.StringVar(value=str(st.get("sub_fx", S.get("자막효과", "팝"))))
        self.v_nle = tk.BooleanVar(value=bool(st.get("nle_export", S.get("NLE내보내기", False))))
        # v1.4.1 — 16:9 제작 후에도 유튜브에 올리기 (유튜브 연결 탭에서 켜고 끔)
        self.v_land_yt = tk.BooleanVar(value=bool(st.get("land_yt", False)))
        self.v_autopv = tk.BooleanVar(value=st.get("auto_preview", True))
        self.v_summary = tk.StringVar(value="")
        self.v_gpu_note = tk.StringVar(value="")
        self.v_status = tk.StringVar(value="대기 중")
        self.v_preset = tk.StringVar(value=st.get("preset", NO_PRESET))
        self.v_accel = tk.StringVar(value=st.get("accel", ACCEL_BACK.get(S["가속"], "자동")))
        self.v_encoder = tk.StringVar(value=st.get("encoder", ENCODER_CPU if S["영상인코더"] == "cpu" else ENCODER_AUTO))

        # 유튜브 자동 업로드 (창설정.json > 설정.ini 순서로 기억한 값)
        yt = sm.youtube_options(S)
        self.v_yt = tk.BooleanVar(value=bool(st.get("yt_auto", yt["자동"])))
        self.v_yt.trace_add("write", lambda *_a: self._paint_autopub())
        self.v_privacy = tk.StringVar(value=privacy_label(st.get("yt_privacy", yt["공개"])))
        self.v_hashtag = tk.BooleanVar(value=bool(st.get("yt_shorts_tag", yt["쇼츠태그"])))
        # v2.1.1 — 수익 창출 기본 켜짐 · 받기 폴더(비우면 기본)
        self.v_monetize = tk.BooleanVar(value=bool(st.get("yt_monetize", yt["수익창출"])))
        self.v_ytdl_dir = tk.StringVar(value=str(st.get("ytdl_dir", yt["다운로드폴더"]) or ""))
        self.v_ytdl_dir_text = tk.StringVar(value="")
        self.v_ytdl_dir.trace_add("write", lambda *_a: self._sync_ytdl_dir_label())
        self._sync_ytdl_dir_label()
        self.v_tags = tk.StringVar(value=str(st.get("yt_tags", yt["태그"])))
        self.v_yt_state = tk.StringVar(value="")
        self.v_yt_badge = tk.StringVar(value="○ 확인 중…")
        self.yt_desc = str(st.get("yt_desc", yt["설명"]))
        self.yt_state = {}
        self.yt_links = {}
        self.yt_paths = {}
        self.finished = []

        # 글꼴 목록 ('글꼴' 폴더 + 맑은 고딕 + 전에 고른 글꼴)
        t_cur = st.get("title_font_file") or str(sm.resolve(S["제목글꼴파일"]) or "")
        s_cur = st.get("sub_font_file") or str(sm.resolve(S["글꼴파일"]) or "")
        self.fonts = self.scan_fonts([t_cur, s_cur])

        def font_key(path):
            return next((k for k, v in self.fonts.items() if v == path), next(iter(self.fonts), ""))
        self.v_tfont = tk.StringVar(value=font_key(t_cur))
        self.v_sfont = tk.StringVar(value=font_key(s_cur))
        box = st.get("box", S["자막스타일"])
        box = box if box in STYLE_LABELS else "박스"
        self.v_sstyle = tk.StringVar(value=STYLE_LABELS[box])
        self.v_ssize = tk.StringVar(value=str(st.get("sub_size", S["글자크기"])))
        self.v_scolor = tk.StringVar(value=st.get("sub_color", "FFFFFF" if box == "테두리" else (S["글자색"] or "000000")))
        self.v_sbar = tk.StringVar(value=st.get("sub_bar_color", S["박스색"] or "FFFFFF"))
        self.v_shi = tk.StringVar(value=st.get("sub_highlight", sm.highlight_color(dict(S, 자막스타일=box))))
        self.v_sgap = tk.StringVar(value=str(st.get("sub_gap", S["간격"])))
        self.v_spad = tk.StringVar(value=str(st.get("sub_pad", f"{S['테두리두께']:g}")))
        self.v_tsize = tk.StringVar(value=str(st.get("title_size", "자동" if S["제목크기"] is None else f"{S['제목크기']:g}")))
        self.v_tratio = tk.StringVar(value=str(st.get("title_ratio", f"{S['제목가로비율']:g}")))
        self.v_ty = tk.StringVar(value=str(st.get("title_y", "자동" if S["제목Y"] is None else f"{S['제목Y']:g}")))
        self.v_tcolor = tk.StringVar(value=st.get("title_color", (S["제목색"] or "2BFF2B").upper()))

        # ---------------------------------------------------------- 화면
        self.build()
        self.sync_style_controls()
        # v1.4.0 — 16:9·썸네일 탭으로 닫았다 켜면 '제작 목록' 칸이 없어 여기서 멈추던 문제
        if getattr(self, "cmd", None) is not None:
            self.cmd.insert("1.0", st.get("commands", ""))
        self.overlay = st.get("overlay", {}) if isinstance(st.get("overlay"), dict) else {}
        self.refresh_presets(select=self.v_preset.get())
        if not STATE_FILE.exists():
            self.load_preset_by_name("기본_블랙박스", quiet=True)
        if self.v_video.get():
            self.show_duration()
        self.on_upload_toggle(quiet=True)      # 체크 상태에 맞춰 카드 색·문구를 맞춤

        # 설정이 바뀌면 미리보기 다시 (디바운스)
        self.preview_vars = [
            self.v_video, self.v_top, self.v_bot, self.v_bot2, self.v_mode, self.v_bgcolor, self.v_bgimage,
            self.v_vshift,
            self.v_lg_tp, self.v_lg_tx, self.v_lg_ty, self.v_lg_bp, self.v_lg_bx, self.v_lg_by,
            self.v_lg_b2p, self.v_lg_b2x, self.v_lg_b2y,
            self.v_zoom, self.v_hpan, self.v_vpan,
            self.v_crop_t, self.v_crop_b, self.v_title, self.v_job_title,
            self.v_tfont, self.v_tsize, self.v_tratio, self.v_ty,
            self.v_tcolor, self.v_sub, self.v_sstyle, self.v_sfont, self.v_ssize, self.v_scolor,
            self.v_sbar, self.v_barh, self.v_sgap, self.v_spad, self.v_react, self.v_shi, self.v_autopv,
        ]
        for v in self.preview_vars:
            v.trace_add("write", lambda *_a: self.schedule_preview())
        if getattr(self, "cmd", None) is not None:
            self.cmd.bind("<<Modified>>", self._on_cmd_modified)
            self.cmd.edit_modified(False)

        self.ready = True
        self.root.after(80, self.pump)
        # 처음엔 실제 칸 크기로 미리보기 자리를 먼저 잡고, 그 크기로 한 번 그린다
        self.root.after(200, lambda: self._layout_preview(force=True, redraw=False))
        self.root.after(320, lambda: self._place_sash(redraw=False))   # 창이 확실히 뜬 뒤 자리 확정
        self.root.after(1800, self.ensure_default_model)               # v1.4.2 — 기본 모델 확인
        self.root.after(360, lambda: self.schedule_preview(force=True))
        self.root.after(200, self.refresh_gpu)
        self.root.after(900, self.log_engine_note)        # v1.4.4 — 실제 인식 엔진을 기록에
        self.root.after(260, self.refresh_youtube)
        self.root.after(300, self.refresh_finished)
        self.root.after(400, self.check_setup)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        # v2.1.9 — 업데이트 설치로 root.destroy() 를 부르는 길(창 닫기 버튼을 거치지 않음)에서도
        #   하던 일을 정리하고 창설정을 저장합니다.
        try:
            root.bind("<Destroy>", self._on_root_destroy, add="+")
        except Exception:
            pass

    # ------------------------------------------------------------ 스타일
    def _styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=TEXT, font=F_BODY)
        style.configure("TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=TEXT, font=F_BODY)
        style.configure("TButton", font=F_BODY, padding=(14, 7), background="#f4f7fb",
                        bordercolor=LINE, focusthickness=0)
        style.map("TButton", background=[("active", "#e3eaf4"), ("disabled", "#f0f2f5")],
                  foreground=[("disabled", "#9aa3ad")])
        style.configure("Go.TButton", font=F_GO, padding=(28, 13), background=GO,
                        foreground="#ffffff", bordercolor=GO, focusthickness=0)
        style.map("Go.TButton", background=[("active", GO_HOVER), ("disabled", "#a9c6b3")],
                  foreground=[("disabled", "#f2f6f3")])
        style.configure("Pub.TButton", font=(FONT_NAME, 13, "bold"), padding=(18, 9),
                        background="#1565c0", foreground="#ffffff", bordercolor="#1565c0", focusthickness=0)
        style.map("Pub.TButton", background=[("active", "#0d47a1"), ("disabled", "#a8bcd4")],
                  foreground=[("disabled", "#eef2f7")])
        style.configure("TEntry", fieldbackground="#ffffff", padding=(8, 7), bordercolor=LINE)
        # 고해상도에서 선택 화살표가 너무 작아 누르기 어렵다는 지적 → 화살표를 크게
        style.configure("TSpinbox", fieldbackground="#ffffff", padding=(8, 6), bordercolor=LINE,
                        arrowsize=20)
        style.configure("TCombobox", fieldbackground="#ffffff", padding=(8, 6), bordercolor=LINE,
                        arrowsize=20, foreground=TEXT)
        style.map("TCombobox",
                  fieldbackground=[("readonly", "#ffffff"), ("disabled", "#f0f2f5")],
                  foreground=[("disabled", "#9aa3ad")])
        # 드롭다운 목록도 글씨를 여유 있게
        try:
            self.root.option_add("*TCombobox*Listbox.font", F_INPUT)
            self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        except Exception:
            pass
        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=F_BODY, focuscolor=CARD)
        style.map("TCheckbutton", background=[("active", CARD)])
        style.configure("TRadiobutton", background=CARD, foreground=TEXT, font=F_BODY, focuscolor=CARD)
        style.map("TRadiobutton", background=[("active", CARD)])
        style.configure("TProgressbar", background=ACCENT, troughcolor="#dfe5ee", bordercolor=LINE,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        # v2.0.1 — 표(Treeview) 줄 높이를 글자 높이에서 계산합니다.
        #   예전에는 rowheight=30 으로 고정이라, 배율 125~150% 노트북에서는 글자가
        #   위아래로 반쯤 잘렸습니다(16인치 노트북 화면 사진으로 확인).
        try:
            import tkinter.font as _tkfont
            tv_font = _tkfont.Font(family=FONT_NAME, size=12)
            tv_head = _tkfont.Font(family=FONT_NAME, size=12, weight="bold")
            line = int(tv_font.metrics("linespace"))          # 지금 배율의 한 줄 높이
            style.configure("Treeview", font=tv_font,
                            rowheight=max(self.px(30), line + self.px(8)),
                            background="#ffffff", fieldbackground="#ffffff", foreground=TEXT)
            style.configure("Treeview.Heading", font=tv_head,
                            padding=(self.px(8), self.px(5)))
        except Exception:
            style.configure("Treeview", font=(FONT_NAME, 12), rowheight=30,
                            background="#ffffff", fieldbackground="#ffffff", foreground=TEXT)
            style.configure("Treeview.Heading", font=(FONT_NAME, 12, "bold"), padding=(6, 6))

    def px(self, value):
        """96dpi 기준으로 적은 픽셀 값을 지금 화면 배율에 맞춰 키운다 (4K 화면 대비)"""
        try:
            return int(round(float(value) * getattr(self, "ui", 1.0)))
        except Exception:
            return int(value)

    def card(self, parent, title, hint=None):
        """설정 한 묶음 — 제목 띠를 가진 뚜렷한 박스 안에 항목을 담는다"""
        outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
        outer.pack(fill="x", padx=2, pady=(0, 11))
        head = tk.Frame(outer, bg=CARD_HEAD)
        head.pack(fill="x")
        self.card_head(head, title, hint)
        tk.Frame(outer, bg=CARD_LINE, height=1).pack(fill="x")
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="x", padx=14, pady=(10, 13))
        body.grid_columnconfigure(1, weight=1)
        body._outer = outer          # v1.4.6 — 배치 편집(숨김·접힘)이 쓰는 틀
        body._head = head
        return body

    def card_head(self, head, title, hint=None):
        """카드 제목 띠 — ■ 제목 + 짧은 설명 (설명도 띠 안에 넣어 박스로 보이게)"""
        tk.Label(head, text="■ " + title, bg=CARD_HEAD, fg=HEAD, font=F_HEAD,
                 anchor="w").pack(side="left", padx=(13, 0), pady=(8, 7))
        if hint:
            # v2.0.1 — 설명 칸을 남는 폭만큼 늘리고 그 폭에서 줄을 바꿉니다.
            #   예전에는 wraplength=300 고정이라 배율 150% 노트북에서 두 줄로 꺾이며
            #   제목과 겹쳐 보였습니다.
            lb = tk.Label(head, text=hint, bg=CARD_HEAD, fg=MUTED, font=F_SMALL,
                          anchor="w", justify="left", wraplength=self.px(300))
            lb.pack(side="left", padx=(10, 12), pady=(10, 2), fill="x", expand=True)
            self._auto_wrap(lb)
        return head

    def _wrap_self(self, label):
        """칸 너비에 맞춰 저절로 줄을 바꾸는 안내 글 (v2.0.1 — 스크롤칸이 아닌 곳용)"""
        def on_configure(e, lb=label):
            try:
                want = max(self.px(80), int(e.width) - 2)
                cur = int(str(lb.cget("wraplength") or 0).strip() or 0)
                if abs(cur - want) > 6:
                    lb.configure(wraplength=want)
            except Exception:
                pass
        try:
            label.bind("<Configure>", on_configure, add="+")
        except Exception:
            pass
        return label

    def _auto_wrap(self, label):
        """설명 글자가 자기 칸의 실제 폭에 맞춰 줄을 바꾸게 (v2.0.1)

        제목·단추가 자리를 다 써서 설명 칸이 아주 좁으면 두세 줄로 꺾여
        잘리는 대신 설명을 접어 둡니다(창을 다시 넓히면 돌아옵니다).
        """
        head = label.master
        opts = {"side": "left", "padx": (10, 12), "pady": (10, 2), "fill": "x", "expand": True}
        state = {"on": True}

        def fit(_e=None):
            try:
                if not head.winfo_exists() or not label.winfo_exists():
                    return
                avail = head.winfo_width() - self.px(38)
                for ch in head.winfo_children():
                    if ch is label or not ch.winfo_manager():
                        continue
                    avail -= ch.winfo_reqwidth()
                if avail < self.px(150):
                    if state["on"]:
                        state["on"] = False
                        label.pack_forget()
                else:
                    if not state["on"]:
                        state["on"] = True
                        label.pack(**opts)
                    want = max(self.px(90), int(avail) - self.px(8))
                    cur = int(str(label.cget("wraplength") or 0).strip() or 0)
                    if abs(cur - want) > 6:
                        label.configure(wraplength=want)
            except Exception:
                pass

        try:
            head.bind("<Configure>", fit, add="+")
            fit()
        except Exception:
            pass
        return label

    def hint(self, body, r, text, row_span=1):
        """카드 아래쪽 설명글 — 창 폭에 맞춰 저절로 줄바꿈"""
        lb = tk.Label(body, text=text, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left")
        lb.grid(row=r, column=0, columnspan=8, rowspan=row_span, sticky="ew", pady=(0, 2))
        target = getattr(self, "_wrap_cur", None) or self._wrap_left
        target.append(lb)
        return lb

    @staticmethod
    def label(body, r, text, width=None):
        """왼쪽에 이름, 오른쪽에 입력칸인 행의 이름칸"""
        tk.Label(body, text=text, bg=CARD, fg=TEXT, font=F_BOLD, anchor="w", justify="left").grid(
            row=r, column=0, sticky="w", padx=(0, 12), pady=5)

    def orow(self, body, r, ncols, key=None):
        """카드 안에서 n칸을 똑같은 폭으로 나누는 줄 (2열·3열·4열 균등 배치)"""
        row = tk.Frame(body, bg=CARD)
        row.grid(row=r, column=0, columnspan=8, sticky="ew")
        for i in range(ncols):
            row.grid_columnconfigure(i, weight=1, uniform=key or f"row{r}")
        return row

    @staticmethod
    def cell(row, r, c, text, pad=(0, 12)):
        """칸 하나 — 이름을 위에 두고 그 아래에 입력칸을 꽉 채워 넣음

        v1.4.6 — 칸이 좁아지면 이름표가 잘리는 대신 줄을 바꿉니다(2줄).
        """
        box = tk.Frame(row, bg=CARD)
        box.grid(row=r, column=c, sticky="ew", padx=pad, pady=(0, 10))
        lb = tk.Label(box, text=text, bg=CARD, fg=TEXT, font=F_BOLD, anchor="w",
                      justify="left")
        lb.pack(fill="x")
        box.bind("<Configure>",
                 lambda e, lb=lb: lb.configure(wraplength=max(60, int(e.width) - 4))
                 if isinstance(getattr(e, "width", 0), int) and e.width > 20 else None,
                 add="+")
        ctl = tk.Frame(box, bg=CARD)
        ctl.pack(fill="x", pady=(4, 0))
        return ctl

    def _sync_video_name(self, width=None):
        """쇼츠 탭 '파일' 카드 — 고른 파일 이름만 크게 (v1.5.1, 16:9 탭과 같은 방식)"""
        label = getattr(self, "l_video_name", None)
        if label is None:
            return
        try:
            p = str(self.v_video.get() or "").strip()
        except Exception:
            p = ""
        name = Path(p).name if p else ""
        try:
            label.configure(text=(f"🎬 {name}" if name else
                                  "📁 찾기를 누르면 여기에 파일 이름이 크게 보입니다"),
                            fg=(TEXT if name else MUTED))
            w = int(width or 0) or int(label.master.winfo_width() or 0)
            if w > 60:
                wrap = max(200, w - 30)
                if abs(int(float(label.cget("wraplength") or 0)) - wrap) > 6:
                    label.configure(wraplength=wrap)
        except Exception:
            pass

    def path_row(self, body, r, text, var, browse, clear=False, clear_cmd=None,
                 clear_text="🧹 목록 지우기"):
        self.label(body, r, text)
        f = tk.Frame(body, bg=CARD)
        f.grid(row=r, column=1, columnspan=2, sticky="ew", pady=5)
        def _flat(text, cmd, **kw):
            # v2.1.5 — ttk 기본 여백(양옆 14px)이 넓어 좁은 칸에서 글자가 눌렸습니다.
            #   글자에 맞는 여백만 주는 flat 단추로 (자기 폭은 지킵니다)
            return tk.Button(f, text=text, command=cmd, relief="flat", bd=0,
                             highlightthickness=1, highlightbackground=LINE,
                             bg="#f4f7fb", fg=TEXT, activebackground="#e3eaf4",
                             cursor="hand2", font=F_BODY, padx=9, pady=4, **kw)
        if clear_cmd is not None:
            # v2.0.1 — 잡고 있던 원본 영상을 놓아 주는 단추 (사용자 요청)
            _flat(clear_text, clear_cmd).pack(side="right", padx=(5, 0))
        elif clear:
            ttk.Button(f, text="✕", width=3, command=lambda: var.set("")).pack(side="right", padx=(5, 0))
        _flat("찾기", browse).pack(side="right", padx=(8, 0))
        # v2.1.5 — 입력칸을 먼저 줄여 단추 글자가 잘리지 않게 (width 는 최소만)
        ttk.Entry(f, textvariable=var, font=F_INPUT, width=1).pack(side="left", fill="x",
                                                                   expand=True)

    # ------------------------------------------------------------ 화면 구성
    def build(self):
        self._wrap_left, self._wrap_mid, self._wrap_right = [], [], []
        self._wrap_cur = self._wrap_left
        self._topbar()
        self._modebar()
        # v1.4.8 — 탭 화면은 처음 한 번만 만들고, 담을 틀(host)만 보였다 숨겼다 합니다
        self._build_view(self.mode)
        self._show_host(self.mode)
        self._sync_modebar()
        # v2.0.1 — 창 폭이 정해진 뒤 위 막대·탭 줄을 한 번 더 폭에 맞춘다
        try:
            self.root.after(180, self._refit_bars)
        except Exception:
            pass

    # ------------------------------------------------------------ 탭 (v1.2.0)
    def _modebar(self):
        """탭 줄 — v1.4.6: 오른쪽에 레이아웃·배치 편집·상태 안내를 한 줄로 (잘리지 않게)"""
        bar = tk.Frame(self.root, bg="#dfe6f0")
        bar.pack(fill="x", side="top")
        self.modebar = bar
        bar.bind("<Configure>", self._on_topbar_configure)
        inner = tk.Frame(bar, bg="#dfe6f0")
        inner.pack(side="left", padx=(12, 0), pady=4)
        self.mode_buttons = {}
        for key, text, hint in (("shorts", "🎬 쇼츠 제작 (9:16)", "세로 1080x1920"),
                                ("land", "🖥 가로 영상 편집 (16:9)", "자르기 · 로고"),
                                ("thumb", "🖼 썸네일 제작", "1280x720"),
                                ("yt", "📺 유튜브 연결", "계정 · 업로드 설정")):
            b = uw.make_button(inner, text=text, font=(FONT_NAME, 13, "bold"), bd=0,
                               highlightthickness=0, padx=16, pady=7, cursor="hand2",
                               takefocus=True, tk_module=tk, command=lambda k=key: self.set_mode(k))
            b.pack(side="left", padx=(0, 6))
            self.mode_buttons[key] = b
        tk.Label(inner, text=hint, bg="#dfe6f0", fg=MUTED, font=F_SMALL).pack(side="left",
                                                                             padx=(8, 0))
        # v2.0.1 — 탭 설명은 지금 탭 것으로 보여 주고, 좁으면 접습니다
        self.l_tab_hint = inner.winfo_children()[-1]
        self.tab_inner = inner
        self.l_mode_hint = tk.Label(bar, text="", bg="#dfe6f0", fg=HEAD,
                                    font=(FONT_NAME, 11, "bold"))
        # 넓은 창에서만 (좁으면 탭 옆 안내와 겹쳐 오른쪽 단추를 밀어냄) — v1.4.6

        self.b_help = ttk.Button(bar, text="? 도움말", width=9, command=self.open_help)
        self.b_help.pack(side="right", padx=(10, 10), pady=4)
        # ---- 오른쪽: [⚙ 레이아웃] 하나로 (2단/3단·카드 배치·비율을 그 안에서) — v1.4.6
        self.b_layout_open = ttk.Button(bar, text="⚙ 레이아웃", command=self.open_layout_editor)
        self.b_layout_open.pack(side="right", padx=(6, 2), pady=4)
        # 장치·음성·인코딩 상태 — 한 줄로 넉넉히 (줄바꿈 없음)
        self.l_gpu_note = tk.Label(bar, textvariable=self.v_gpu_note, bg="#dfe6f0", fg=MUTED,
                                   font=F_SMALL, anchor="e", justify="right")
        self.l_gpu_note.pack(side="right", padx=(0, 10))
        # v2.0.1 — 상태 글이 나중에 채워져도 폭에 맞춰 다시 접도록
        try:
            self.v_gpu_note.trace_add("write", lambda *a: self.root.after(30, self._refit_bars))
        except Exception:
            pass
        # v2.0.1 — 탭 줄도 창 폭에 맞춰 접었다 펴기 위해 자리를 기억해 둡니다
        self._remember_packs()

    def open_help(self, tab=None):
        """[? 도움말] — 사용법 · 수동 설치 · 문제 해결을 한 창에 (v2.0.3)

        예전에는 사용법 파일만 열었지만, ffmpeg·얼굴 모델 자동 설치가 막혔을 때
        다운로드 주소와 명령어를 매번 찾아야 해서 **수동 설치 · 다운로드 주소** 탭을 넣었습니다.
        맥에서는 '맥_사용법.txt' 를 먼저 엽니다(첫 설치·업데이트 때 나오는
        "손상되었기 때문에 열 수 없습니다" 를 푸는 명령이 그 안에 있습니다).
        """
        try:
            import help_ui
            help_ui.open_help(self.root, self, tab=tab)
        except Exception as e:
            try:
                if sys.platform == "darwin" and sm.res_path("맥_사용법.txt").exists():
                    self.open_path(sm.res_path("맥_사용법.txt"))
                    return
                self.open_path(sm.res_path("사용법.txt"))
            except Exception:
                messagebox.showinfo("도움말", f"사용법 파일을 열지 못했습니다:\n{e}")

    def _sync_modebar(self):
        texts = {"shorts": "🎬 쇼츠 제작 (9:16)", "land": "🖥 가로 영상 편집 (16:9)",
                 "thumb": "🖼 썸네일 제작", "yt": "📺 유튜브 연결"}
        for key, b in getattr(self, "mode_buttons", {}).items():
            on = key == self.mode
            try:
                b.configure(bg=(HEAD if on else "#eef2f7"), fg=("#ffffff" if on else TEXT),
                            activebackground=(HEAD if on else "#e3eaf4"),
                            activeforeground=("#ffffff" if on else TEXT))
            except Exception:
                pass
        hints = {"shorts": "세로 1080x1920", "land": "16:9 원본 비율 · 구간 자르기",
                 "thumb": "로컬 모델 · 외부 AI 없음", "yt": "계정 연결 · 업로드 기본값 · 발행"}
        try:
            self.l_mode_hint.configure(text=hints.get(self.mode, ""))
            self.l_tab_hint.configure(text=hints.get(self.mode, ""))
            self.b_layout_open.configure(
                state="normal" if self.mode in ("shorts", "land") else "disabled")
        except Exception:
            pass

    def set_mode(self, mode):
        """탭을 바꾼다 — 지금 탭 값을 기억하고 그 탭 화면으로 바꿔 ㄲ운다"""
        mode = mode if mode in ("shorts", "land", "thumb", "yt") else "shorts"
        if mode == self.mode and getattr(self, "body", None) is not None:
            return
        p = prof(f"set_mode({mode})")          # v1.4.8 — 단계별 시간(SHORTMAKER_PROFILE=1)
        self._capture_mode()
        self._stash_view(self.mode)
        # v2.1.9 — 탭을 떠나기 전에 돌고 있던 미리보기 재생(칸 안·별도 창)과 소리를 정리
        self._stop_preview_playback()
        if p:
            p.mark("stash")
        self.mode = mode
        self._show_view(mode)
        if p:
            p.mark("show_view")
        # v1.4.8 — 창설정 쓰기는 조금 뒤에 한 번만 (탭을 연달아 바꿔도 그대로)
        self._schedule_save_state()
        if p:
            p.mark("save_state(미룸)")
            p.done()

    def _stop_preview_playback(self):
        """탭을 옮길 때 — 16:9 미리보기 재생(칸 안·별도 창)을 바로 멈춥니다 (v2.1.9)"""
        panel = getattr(self, "land_panel", None)
        if panel is None:
            return
        try:
            panel._stop_inline_all()
        except Exception:
            pass
        try:
            panel.stop_play(silent=True)
        except Exception:
            pass

    # ------------------------------------------------ v1.4.8 탭 화면 캐시
    def _view_alive(self, view):
        """그 탭 화면이 아직 살아 있는가 (배치가 바뀌어 버렸으면 다시 만들어야 함)"""
        try:
            host = view.get("host")
            return bool(host is not None and host.winfo_exists()
                        and view.get("body") is not None and view["body"].winfo_exists())
        except Exception:
            return False

    def _capture_view(self, mode):
        """지금 만들어진 화면의 위젯 참조를 그 탭의 dict 에 담는다"""
        view = {"mode": mode, "host": self._view_host}
        for name in VIEW_ATTRS:
            view[name] = getattr(self, name, None)
        # 새로 만든 기록 칸은 비어 있으므로 '아직 안 맞춤'으로 두고, 보여 줄 때 버퍼에서 채움
        view["log_seq"] = None
        return view

    def _stash_view(self, mode):
        """탭을 떠나기 전 — 지금 참조(그림 크기 등)를 그 탭 dict 에 되쓸니다"""
        view = self._tab_views.get(mode)
        if not view:
            return
        for name in VIEW_ATTRS:
            view[name] = getattr(self, name, None)

    def _load_view(self, view):
        """그 탭의 위젯 참조를 지금 화면 것으로 갈아 끼운다"""
        for name in VIEW_ATTRS:
            setattr(self, name, view.get(name))

    def _build_view(self, mode):
        """그 탭 화면을 (처음 한 번) 만든다 — 틀(host) 안에 버튼줄 + 본문"""
        host = self._tab_hosts.get(mode)
        if host is None or not host.winfo_exists():
            host = tk.Frame(self.root, bg=BG)
            self._tab_hosts[mode] = host
        else:
            for ch in list(host.winfo_children()):
                try:
                    ch.destroy()
                except Exception:
                    pass
        self._view_host = host
        for name in VIEW_ATTRS:               # 새 화면 — 이전 참조를 지우고 만든다
            if name in VIEW_KEEP:
                continue
            setattr(self, name, None)
        self._wrap_left, self._wrap_mid, self._wrap_right = [], [], []
        self._wrap_cur = self._wrap_left
        self._wrap_by_col = {}
        self._cards_ui = {}
        self._col_panes = {}
        self.cols = {}
        self.ub_paint = []
        self._sash_placed = False
        self._sash_ok = False
        self._col3_h = 0
        self._mp_h = 0
        self._rp_h = 0
        self._pv_pane_h = 0
        self._nav_built = False
        self._bottombar()
        self._build_body()
        view = self._capture_view(mode)
        self._tab_views[mode] = view
        return view

    def _show_host(self, mode):
        """그 탭의 틀만 보이게 (나머지는 감춤) — 위젯은 그대로 두고 붙였다 뗐다만 함"""
        for m, host in list(self._tab_hosts.items()):
            if m == mode:
                continue
            try:
                if host.winfo_manager():
                    host.pack_forget()
            except Exception:
                pass
        host = self._tab_hosts.get(mode)
        if host is None:
            return
        try:
            if not host.winfo_manager():
                host.pack(fill="both", expand=True)
        except Exception:
            pass

    def _show_view(self, mode, post=True):
        """그 탭 화면으로 바꿔 ㄲ운다 — 만들어 둔 것이 있으면 붙이기만"""
        view = self._tab_views.get(mode)
        if view is None or not self._view_alive(view):
            view = self._build_view(mode)     # 처음 여는 탭 — 한 번만 만든다
        else:
            self._load_view(view)             # 두 번째부터는 참조만 갈아 끼운다
        self._show_host(mode)
        self._sync_log_to_view(view)
        try:                                  # v1.5.1 — 탭마다 [유튜브 자동발행] 단추 모양을 다시
            self._paint_autopub()
        except Exception:
            pass
        # v1.4.8 — 유튜브 탭은 저장해 둔 연결 상태를 배지·안내에 다시 보여 준다
        if mode == "yt":
            try:
                st = getattr(self, "yt_state", None)
                if st:
                    self.apply_yt_state(st)
                if self.yt_panel is not None:
                    self.yt_panel.refresh_note()
            except Exception:
                pass
        if not post:
            return view
        self._sync_modebar()
        self._layout_preview(force=True, redraw=False)
        # v2.0.1 — 탭을 바꾸면 아래 줄이 새로 만들어지므로 폭에 다시 맞춘다
        try:
            self.root.after(90, self._refit_bars)
        except Exception:
            pass
        # v1.4.8 — 새로 만들었을 때와 같은 자리로 경계선을 다시 잡아 준다
        self.root.after(120, lambda: self._place_sash(redraw=False))
        self.root.after(260, lambda: self._place_log_sash(redraw=False))
        self.root.after(280, lambda: self._place_mid_sash(redraw=False))
        self.root.after(260, lambda: self._place_col_sashes(redraw=False))
        # v1.4.8 — 설정이 그대로면 그렸던 그림을 바로 다시 붙이고, 달라졌을 때만 다시 그린다
        self._pv_show_cached()
        self.schedule_preview(force=True)
        # v1.4.8 — '완성된 쇼츠' 목록은 그 목록이 실제로 보이는 유튜브 탭에서만, 조금 뒤에
        try:
            if mode == "yt" and getattr(self, "tree_yt", None) is not None:
                self._queue_refresh_finished()
        except Exception:
            pass
        return view

    def _drop_view(self, mode):
        """그 탭 화면을 버린다 (배치가 바뀌었을 때·검사용)"""
        view = self._tab_views.pop(mode, None)
        host = self._tab_hosts.pop(mode, None)
        for w in (host, (view or {}).get("host")):
            if w is None:
                continue
            try:
                w.destroy()
            except Exception:
                pass
        if self._view_host is not None and self._view_host is host:
            self._view_host = None

    def _capture_mode(self):
        try:
            if self.mode == "land" and self.land_panel is not None:
                self._mode_state["land"] = self.land_panel.state()
            if self.mode == "thumb" and self.thumb_panel is not None:
                self._mode_state["thumb"] = self.thumb_panel.state()
            if self.mode == "yt":
                if self.yt_panel is not None:
                    self._mode_state["yt"] = self.yt_panel.state()
                    desc = self.yt_panel.desc_text()
                    if desc:
                        self.yt_desc = desc
                self._yt_rows = self._stash_yt_rows()
        except Exception:
            pass

    # ------------------------------------------------ v1.4.8 탭 전환을 가볍게
    def _schedule_save_state(self, delay=800):
        """창설정 저장을 조금 뒤로 — 탭을 연달아 바꿔도 마지막 한 번만 씁니다

        (프로그램을 닫을 때는 on_close 가 곧바로 저장합니다 — 빠지는 값이 없습니다)
        """
        try:
            if getattr(self, "_save_job", None):
                self.root.after_cancel(self._save_job)
        except Exception:
            pass
        try:
            self._save_job = self.root.after(delay, self._flush_save_state)
        except Exception:
            self._save_job = None
            self.save_state()

    def _flush_save_state(self):
        self._save_job = None
        self.save_state()

    def _queue_refresh_finished(self, delay=300):
        """'완성된 쇼츠' 목록 맞추기를 조금 뒤로 (연달아 전환해도 한 번만)"""
        try:
            if getattr(self, "_fin_job", None):
                self.root.after_cancel(self._fin_job)
        except Exception:
            pass
        try:
            self._fin_job = self.root.after(delay, self._run_refresh_finished)
        except Exception:
            self._fin_job = None
            self._run_refresh_finished()

    def _run_refresh_finished(self):
        self._fin_job = None
        try:
            self.refresh_finished(keep_states=True)
        except Exception:
            pass

    def _queue_layout_preview(self, force=False, redraw=True, delay=None):
        """<Configure> 가 연달아 올 때 미리보기 자리 맞추기를 한 번만 (v1.4.8)

        delay 가 없으면 화면 배치가 끝난 뒤(after_idle) 한 번 실행합니다.
        """
        try:
            if getattr(self, "_layout_job", None):
                self.root.after_cancel(self._layout_job)
        except Exception:
            pass
        job = None
        try:
            if delay is None:
                job = self.root.after_idle(
                    lambda: self._run_layout_preview(force, redraw))
            else:
                job = self.root.after(
                    delay, lambda: self._run_layout_preview(force, redraw))
        except Exception:
            job = None
        self._layout_job = job
        if job is None:
            self._layout_preview(force=force, redraw=redraw)

    def _run_layout_preview(self, force=False, redraw=True):
        self._layout_job = None
        self._layout_preview(force=force, redraw=redraw)

    def _rebuild_mode_ui(self):
        """지금 탭 화면을 버리고 다시 만든다 (배치가 바뀌었을 때·검사에서 부를 때)

        v1.4.8 — 탭을 오갈 때는 이 함수를 쓰지 않습니다. _show_view 가 만들어 둔 화면을
        붙였다 뗐다만 합니다. 여기서는 그 탭 화면을 새로 만듭니다.
        """
        p = prof(f"rebuild({self.mode})")      # v1.4.8 — 단계별 시간(SHORTMAKER_PROFILE=1)
        old = self._tab_views.get(self.mode) or {}
        text = ""
        try:
            cmdw = old.get("cmd") or getattr(self, "cmd", None)
            text = cmdw.get("1.0", "end-1c") if cmdw is not None else ""
        except Exception:
            text = ""
        try:
            self._capture_mode()
        except Exception:
            pass
        self._drop_view(self.mode)
        if p:
            p.mark("destroy")
        view = self._build_view(self.mode)
        if p:
            p.mark("build_body")
        if text:
            try:
                view["cmd"].delete("1.0", "end")
                view["cmd"].insert("1.0", text)
                view["cmd"].edit_modified(False)
            except Exception:
                pass
        self._show_view(self.mode)
        if p:
            p.mark("show_view")
            p.done()

    # ------------------------------------------------------------ 본문 (2단 · 3단)
    def _scroll_pane(self, parent=None):
        """세로 스크롤이 되는 칸 하나 — (담는 틀, 캔버스, 카드를 넣을 안쪽 틀)"""
        holder = tk.Frame(parent if parent is not None else self.pw, bg=BG)
        canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, bd=0)
        sb = tk.Scrollbar(holder, orient="vertical", command=canvas.yview, width=14,
                          bg="#c5cfdd", troughcolor=BG, activebackground="#9fb0c6",
                          relief="flat", bd=0, highlightthickness=0, elementborderwidth=0)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 1))
        canvas.pack(side="left", fill="both", expand=True, padx=(SASH_GAP, 0))
        inner = tk.Frame(canvas, bg=BG)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        holder._canvas, holder._inner = canvas, inner      # 나중에 스크롤 연결에 씀
        scroll_util.mark(canvas, canvas)                   # v1.5.1 — 맥 휠이 이 칸을 찾게
        scroll_util.mark(inner, canvas)
        return holder, canvas, inner

    def _on_pane_configure(self, e, canvas, win, wraps):
        """칸 폭이 바뀌면 카드 폭과 긴 설명글의 줄바꿈 폭을 맞춤"""
        item = win if isinstance(win, int) else None
        if item is None:                    # 안쪽 틀 위젯이면 그 창 item 을 찾는다
            try:
                for it in canvas.find_all():
                    if canvas.type(it) == "window":
                        frame = canvas.nametowidget(canvas.itemcget(it, "window"))
                        if frame is win:
                            item = it
                            break
            except Exception:
                item = None
        if item is not None:
            try:
                canvas.itemconfigure(item, width=e.width)
            except Exception:
                pass
        wrap = max(300, e.width - 46)
        for lb in wraps:
            try:
                lb.configure(wraplength=wrap)
            except Exception:
                pass
        if canvas is getattr(self, "rcanvas", None):
            self._queue_layout_preview()   # 오른쪽(미리보기) 칸이면 9:16 크기도 다시 (v1.4.8 몰아서)

    def _on_col3_configure(self, e):
        """3단 오른쪽 칸(미리보기 고정 + 진행 기록) 폭·높이가 바뀌면"""
        self._col3_h = e.height
        wrap = max(240, e.width - 46)
        for lb in self._wrap_right:
            try:
                lb.configure(wraplength=wrap)
            except Exception:
                pass
        self._queue_layout_preview()

    def _build_body(self):
        if self.mode in ("land", "thumb", "yt"):
            self._build_mode_body()
        else:
            self._build_shorts_body()
        # v1.4.8 — 다 만든 뒤에 붙입니다 (만드는 동안 위젯이 하나씩 그려지는 깜빡임을 줄임)
        body = getattr(self, "body", None)
        if body is not None:
            try:
                body.pack(fill="both", expand=True, padx=8, pady=(7, 4))
            except Exception:
                pass

    def _build_shorts_body(self):
        host = self._view_host if self._view_host is not None else self.root
        if getattr(self, "body", None) is not None:
            try:
                self.body.destroy()
            except Exception:
                pass
        # ---------------- 본문 — 경계선을 마우스로 끌어 크기를 바꾸는 분할 창
        body = tk.Frame(host, bg=BG)
        self.body = body
        self.pw = tk.PanedWindow(
            body, orient=tk.HORIZONTAL, sashwidth=SASH_W, sashrelief=tk.RAISED,
            sashcursor="sb_h_double_arrow", showhandle=True, handlesize=14,
            opaqueresize=True, bd=0, relief="flat", bg=LINE, sashpad=0)
        self.pw.pack(fill="both", expand=True)
        self.pw.bind("<Configure>", self._on_pw_configure)
        self.pw.bind("<ButtonRelease-1>", self._on_sash_release)
        self._build_columns("shorts")

    # ============================================================ v1.4.6 카드 배치
    SHORTS_CARDS = {"files": "_card_files", "edit": "_card_edit", "logo": "_card_logo",
                    "title": "_card_title", "subtitle": "_card_subtitle",
                    "background": "_card_background", "options": "_card_options",
                    "jobs": "_card_jobs", "jobs_list": "_card_jobs_list"}

    def _layout_conf(self, tab=None, layout=None):
        """지금 탭·배치의 카드 설정"""
        tab = tab or ("land" if self.mode == "land" else "shorts")
        return layout_prefs.get(self.layout_data, tab, layout or self.layout)

    def _card_props(self, key, tab=None):
        try:
            return self._layout_conf(tab)["cards"].get(key, {}) or {}
        except Exception:
            return {}

    def _register_card(self, key, outer, body=None, head=None, tab=None):
        """카드 틀을 기억 — 숨김·기본 접힘을 한 곳에서 켜고 끕니다 (v1.4.6)

        한 키에 카드가 둘일 수 있습니다 (2단 로고 1·2 카드).
        """
        if outer is None:
            return
        try:
            if head is None:
                head = outer.winfo_children()[0]
        except Exception:
            head = None
        try:
            pack = {k: v for k, v in outer.pack_info().items() if k != "in"}
        except Exception:
            pack = {"fill": "x"}
        bpack = {}
        if body is not None:
            try:
                bpack = {k: v for k, v in body.pack_info().items() if k != "in"}
            except Exception:
                bpack = {"fill": "x"}
        info = {"outer": outer, "body": body, "head": head, "btn": None,
                "pack": pack, "bpack": bpack}
        self._cards_ui.setdefault(key, []).append(info)
        props = self._card_props(key, tab)
        if props.get("collapsed") and body is not None:
            self._set_card_collapsed(key, True)
        self._apply_card_hidden(key)

    def _card_toggle_btn(self, key, idx=0):
        try:
            info = self._cards_ui.get(key, [])[idx]
        except Exception:
            return None
        if info.get("head") is None:
            return None
        if info.get("btn") is not None:
            return info["btn"]
        head = info["head"]
        try:
            bg = head.cget("bg")
        except Exception:
            bg = CARD_HEAD
        btn = tk.Button(head, text="▾", command=lambda k=key, i=idx: self._toggle_card(k, i),
                        relief="flat", bd=0, highlightthickness=1, highlightbackground=LINE,
                        bg=bg, fg=MUTED, activebackground="#e3e7ee", cursor="hand2",
                        font=(FONT_NAME, 10), padx=5, pady=0)
        btn.pack(side="right", padx=(0, 6), pady=3)
        info["btn"] = btn
        return btn

    def _set_card_collapsed(self, key, collapsed, only=None):
        for i, info in enumerate(self._cards_ui.get(key, [])):
            if only is not None and i != only:
                continue
            if info.get("body") is None:
                continue
            btn = self._card_toggle_btn(key, i)
            try:
                if collapsed:
                    info["body"].pack_forget()
                    if btn is not None:
                        btn.configure(text="▸")
                else:
                    info["body"].pack(**info.get("bpack") or {"fill": "x"})
                    if btn is not None:
                        btn.configure(text="▾")
            except Exception:
                pass
        conf = self._layout_conf()
        if key in (conf.get("cards") or {}):
            conf["cards"][key]["collapsed"] = bool(collapsed)

    def _toggle_card(self, key, idx=0):
        try:
            info = self._cards_ui.get(key, [])[idx]
        except Exception:
            return
        if info.get("body") is None:
            return
        now = bool(info["body"].winfo_ismapped())
        self._set_card_collapsed(key, now, only=idx)
        # 한 키에 카드가 둘이면 둘 다 같은 상태로 (로고 1·2)
        for j, other in enumerate(self._cards_ui.get(key, [])):
            if j != idx and other.get("body") is not None:
                self._set_card_collapsed(key, now, only=j)
        self._save_layout()

    def _apply_card_hidden(self, key):
        hidden = bool(self._card_props(key).get("hidden"))
        for info in self._cards_ui.get(key, []):
            try:
                if hidden:
                    info["outer"].pack_forget()
                elif str(info["outer"].winfo_manager()) != "pack":
                    # v1.4.8 — ismapped 대신 manager: body 를 다 만든 뒤에 붙이므로
                    #   (아직 화면에 안 올라간 상태)에도 카드를 다시 늘어놓지 않습니다
                    info["outer"].pack(**info.get("pack") or {"fill": "x"})
            except Exception:
                pass

    def _apply_card_states(self):
        for key in list(self._cards_ui):
            self._apply_card_hidden(key)

    def _save_layout(self):
        try:
            layout_prefs.save(self.layout_data, self.layout_file)
        except Exception:
            pass

    def _build_short_card(self, key, host):
        meth = self.SHORTS_CARDS.get(key)
        if not meth:
            return None
        try:
            body = getattr(self, meth)(host)
        except TypeError:
            body = getattr(self, meth)()
        if body is not None:
            self._register_card(key, getattr(body, "_outer", None), body,
                                getattr(body, "_head", None))
        return body

    def _build_columns(self, tab, panel=None):
        """탭 본문을 카드 설정(layout.json)대로 만든다 (v1.4.6)

        · 각 단은 (미리보기) + (카드 스크롤) + (진행 기록) 을 세로 분할창으로 담습니다.
        · 카드는 정해진 단에 정해진 순서로 놓이고, 좁은 폭은 카드 안에서 줄을 바꿔 견딥니다.
        """
        conf = self._layout_conf(tab)
        three = (self.layout == "3")
        colkeys = list(layout_prefs.COLS3 if three else layout_prefs.COLS2)
        mins3 = {"1": LEFT_MIN3, "2": MID_MIN3, "3": RIGHT_MIN3}
        mins2 = {"L": LEFT_MIN, "R": RIGHT_MIN}
        self.cols = {}
        self._col_panes = {}
        self._cards_ui = {}
        self._wrap_by_col = {}
        self.mp = None
        self.rp = None
        self.log_pane = None
        self.pv_pane = None
        self.right = None
        self.left = None
        self.lcanvas = None
        self.rcanvas = None
        self._pv_scale = float((self.layout_data.get("preview_scale") or {}).get(tab, 1.0) or 1.0)
        pv_col = next((k for k in colkeys if "preview" in layout_prefs.column_cards(conf, k)), None)
        for ck in colkeys:
            keys = layout_prefs.column_cards(conf, ck)
            frame = tk.Frame(self.pw, bg=BG)
            self.pw.add(frame, minsize=self.px(mins3[ck] if three else mins2[ck]),
                        stretch="always", sticky="nsew")
            self.cols[ck] = frame
            if ck == pv_col:
                self.right = frame
            stack = [k for k in keys if k not in ("preview", "log")]
            need = (1 if "preview" in keys else 0) + (1 if (stack or not keys) else 0) \
                + (1 if "log" in keys else 0)
            vp = None
            if need >= 2:
                vp = tk.PanedWindow(frame, orient=tk.VERTICAL, sashwidth=SASH_W,
                                    sashrelief=tk.RAISED, sashcursor="sb_v_double_arrow",
                                    showhandle=True, handlesize=12, opaqueresize=True, bd=0,
                                    relief="flat", bg=LINE, sashpad=0)
                vp.pack(fill="both", expand=True, padx=SASH_GAP)
            host_par = vp if vp is not None else frame
            panes = {}
            # ---- 미리보기
            if "preview" in keys:
                pv = tk.Frame(host_par, bg=BG)
                if vp is not None:
                    vp.add(pv, minsize=self.px(190), stretch="never", sticky="nsew")
                else:
                    pv.pack(fill="both", expand=True, padx=SASH_GAP)
                panes["preview"] = pv
                self.pv_pane = pv if vp is not None else frame
                self.pv_hold = None
                outer = self._card_preview(pv)
                self._register_card("preview", outer)
                pv.bind("<Configure>", self._on_pv_pane_configure)
            # ---- 카드 스크롤
            inner = None
            if stack or not keys:
                holder = tk.Frame(host_par, bg=BG)
                if vp is not None:
                    vp.add(holder, minsize=self.px(220), stretch="always", sticky="nsew")
                else:
                    holder.pack(fill="both", expand=True, padx=SASH_GAP)
                h, canvas, inner = self._scroll_pane(holder)
                h.pack(fill="both", expand=True)
                panes["stack"] = holder
                self._wrap_by_col[ck] = []
                self._wrap_cur = self._wrap_by_col[ck]
                if self.left is None:
                    self.left, self.lcanvas = inner, canvas
                    self._wrap_left = self._wrap_by_col[ck]
                canvas.bind("<Configure>",
                            lambda e, c=canvas, w=inner, ck=ck:
                            self._on_pane_configure(e, c, w, self._wrap_by_col.get(ck, [])))
                self._bind_wheel(inner, canvas)
                if tab == "shorts":
                    for key in stack:
                        self._build_short_card(key, inner)
                    tk.Frame(inner, bg=BG, height=8).pack(fill="x")
            # ---- 진행 기록
            if "log" in keys:
                lg = tk.Frame(host_par, bg=BG)
                if vp is not None:
                    vp.add(lg, minsize=self.px(LOG_MIN_H), stretch="always", sticky="nsew")
                else:
                    lg.pack(fill="both", expand=True, padx=SASH_GAP)
                panes["log"] = lg
                self.log_pane = lg
                self._wrap_cur = []
                outer = self._card_log(lg)
                self._register_card("log", outer)
            if self.left is None:            # 카드 단이 하나도 없으면 첫 단을 기준으로
                self.left, self.lcanvas = frame, None
            self._col_panes[ck] = {"sash": vp, "panes": panes, "frame": frame, "inner": inner}
            if vp is not None:
                vp.bind("<ButtonRelease-1>", self._on_col_sash)
                vp.bind("<Configure>", lambda e, ck=ck: self._on_col_configure(e, ck))
            if "stack" in panes and "log" in panes and "preview" not in panes:
                self.mp = vp
            if "preview" in panes and "log" in panes and "stack" not in panes:
                self.rp = vp
        if getattr(self, "_wrap_mid", None) is None:
            self._wrap_mid = []
        if getattr(self, "_wrap_right", None) is None:
            self._wrap_right = []
        for ck in colkeys:                       # 가로 칸이 하나도 없으면 빈 칸 유지
            if ck not in self._col_panes:
                self._col_panes[ck] = {"sash": None, "panes": {}, "frame": self.cols[ck],
                                       "inner": None}
        if tab == "land":
            self._build_land_cards(colkeys, conf)
        self._apply_card_states()
        self._layout_ready_at = time.time()
        self.root.after_idle(lambda: self._place_col_sashes(redraw=False))
        # 경계선을 잡은 뒤 칸 크기가 정해지면 미리보기를 그 크기에 맞춤 (v1.4.6)
        self.root.after(260, lambda: self._layout_preview(force=True, redraw=False))
        self.root.after(700, lambda: self._layout_preview(force=True, redraw=True))

    def _build_land_cards(self, colkeys, conf):
        """가로(16:9) 탭 — LandscapePanel 이 정해진 단에 카드를 놓습니다 (v1.4.6)"""
        first = colkeys[0]
        info = self._col_panes.get(first) or {}
        host0 = info.get("inner") or self.cols.get(first)
        state = self._mode_state.get("land") if isinstance(self._mode_state, dict) else None
        self.land_panel = mode_ui.LandscapePanel(host0, self, state, conf=conf, deferred=True)
        self.land_panel.pack(fill="both", expand=True)
        hosts = {}
        for ck in colkeys:
            if ck == first:
                hosts[ck] = self.land_panel
            else:
                hosts[ck] = (self._col_panes.get(ck) or {}).get("inner") or self.cols.get(ck)
        try:
            self.land_panel.build_cards(hosts)
        except Exception as e:
            self.log(f"※ 배치를 만들지 못했습니다: {e}")
        self.build_land_nav()

    def _on_col_configure(self, _e, ck):
        self.root.after_idle(lambda: self._place_col_sashes(redraw=False))

    def _place_col_sashes(self, redraw=True):
        """단 안의 세로 경계선 — 미리보기 크기 · (카드 : 진행 기록) 비율"""
        for ck, info in list(getattr(self, "_col_panes", {}).items()):
            vp = info.get("sash")
            panes = info.get("panes") or {}
            if vp is None:
                continue
            try:
                total = vp.winfo_height()
                if not isinstance(total, int) or total < 120:
                    continue
                mins = self.px(LOG_MIN_H) + SASH_W
                if "preview" in panes and "log" in panes and "stack" not in panes:
                    # 2단 오른쪽 — 미리보기 ↕ 진행 기록 (기억한 비율, 단 카드가 다 들어갈 만큼은)
                    want = int(total * float(getattr(self, "_log_ratio", 0.58)))
                    need = (self._preview_fixed_h() +
                            (self.px(220) if self.mode == "shorts" else self.px(120)) + 44)
                    cap = total - self.px(LOG_MIN_H) - SASH_W
                    want = max(self.px(210) + SASH_W, min(max(want, min(need, cap)), cap))
                    vp.sash_place(0, 0, want)
                elif "preview" in panes and "stack" in panes:
                    want = self._preview_wanted_h(info.get("frame"))
                    other = 220 + (self.px(LOG_MIN_H) if "log" in panes else 0)
                    want = max(self.px(190) + SASH_W, min(want, total - other - SASH_W))
                    vp.sash_place(0, 0, want)
                    if "log" in panes:
                        rest = total - want - SASH_W
                        vp.sash_place(1, 0, want + SASH_W + int(rest * self._mid_ratio))
                elif "stack" in panes and "log" in panes:
                    want = int(total * float(self._mid_ratio))
                    want = max(self.px(200), min(want, total - self.px(LOG_MIN_H) - SASH_W))
                    vp.sash_place(0, 0, want)
            except Exception:
                pass
        if redraw:
            self._layout_preview(force=True)

    def _preview_wanted_h(self, frame=None):
        """미리보기 단이 차지할 높이 — 폭과 배율로 계산 (v1.4.6)"""
        try:
            w = frame.winfo_width() if frame is not None else self.pw.winfo_width()
        except Exception:
            w = 500
        if not isinstance(w, int) or w <= 1:
            w = 500
        avail_w = max(140, w - 54)
        scale = float(getattr(self, "_pv_scale", 1.0) or 1.0)
        if self.mode in ("land", "thumb"):
            iw = max(160, min(avail_w, int(avail_w * scale)))
            ih = int(round(iw * 9 / 16))
        else:
            ih = max(PV_MIN_H, int(round(min(avail_w * 16 / 9, 2000) * scale)))
        return self._preview_fixed_h() + ih + 40

    def _on_col_sash(self, _e=None):
        """단 안 경계선을 놓았을 때 비율을 기억"""
        for ck, info in list(getattr(self, "_col_panes", {}).items()):
            vp = info.get("sash")
            panes = info.get("panes") or {}
            if vp is None:
                continue
            try:
                total = vp.winfo_height()
                y = vp.sash_coord(0)
                y = y[1] if isinstance(y, (tuple, list)) else y
                if not isinstance(total, int) or total < 120:
                    continue
                if "preview" in panes and "log" in panes and "stack" not in panes:
                    self._log_ratio = min(0.90, max(0.30, y / total))
                    continue
                if "preview" in panes:
                    continue                     # 미리보기 높이는 '크기'가 정한다
                if "stack" in panes and "log" in panes:
                    self._mid_ratio = min(0.85, max(0.25, y / total))
            except Exception:
                pass
        self._layout_preview(force=True)

    def _build_mid_pane(self, container):
        """2단 — 위: 구간·제작 목록(스크롤), 아래: 진행 기록 (v1.4.4)

        3단 보기에서 진행 기록을 오른쪽(3단)에 두면 2단은 카드만 있어 짧고 3단만 길어
        균형이 안 맞았습니다. 기록을 2단 아래에 붙여 2단·3단이 같은 높이를 쓰게 합니다.
        (2단 보기에서는 예전처럼 왼쪽 카드 + 오른쪽 미리보기 ↕ 진행 기록 그대로)
        """
        mp = tk.PanedWindow(container, orient=tk.VERTICAL, sashwidth=SASH_W,
                            sashrelief=tk.RAISED, sashcursor="sb_v_double_arrow",
                            showhandle=True, handlesize=12, opaqueresize=True, bd=0,
                            relief="flat", bg=LINE, sashpad=0)
        mp.pack(fill="both", expand=True, padx=SASH_GAP)
        self.mp = mp
        top = tk.Frame(mp, bg=BG)
        mp.add(top, minsize=self.px(240), stretch="always", sticky="nsew")
        h2, self.mcanvas, self.mid = self._scroll_pane(top)
        h2.pack(fill="both", expand=True)
        self._wrap_cur = self._wrap_mid
        self._card_jobs(self.mid)
        self._card_jobs_list(self.mid)
        tk.Frame(self.mid, bg=BG, height=8).pack(fill="x")
        self._bind_wheel(self.mid, self.mcanvas)
        self.mcanvas.bind("<Configure>", lambda e, c=self.mcanvas, w=self.mid, wraps=self._wrap_mid:
                          self._on_pane_configure(e, c, w, wraps))
        bot = tk.Frame(mp, bg=BG)
        self.log_pane = bot
        mp.add(bot, minsize=self.px(LOG_MIN_H), stretch="always", sticky="nsew")
        self._card_log(bot)
        mp.bind("<ButtonRelease-1>", self._on_mid_log_sash)
        mp.bind("<Configure>", self._on_mid_configure)
        self.root.after(280, lambda: self._place_mid_sash(redraw=False))

    def _build_land_mid_pane(self):
        """가로(16:9) 3단의 2단 — 위: 구간·구간별 제목/썸네일(스크롤), 아래: 진행 기록

        쇼츠 3단 보기와 같은 모양입니다. 카드는 LandscapePanel 이 mid_host 로 받아
        이 칸에 만듭니다(1단은 AUTO·영상·손질·로고·말자막·출력).
        """
        mid = tk.Frame(self.pw, bg=BG)
        self.pw.add(mid, minsize=self.px(MID_MIN3), stretch="always", sticky="nsew")
        mp = tk.PanedWindow(mid, orient=tk.VERTICAL, sashwidth=SASH_W,
                            sashrelief=tk.RAISED, sashcursor="sb_v_double_arrow",
                            showhandle=True, handlesize=12, opaqueresize=True, bd=0,
                            relief="flat", bg=LINE, sashpad=0)
        mp.pack(fill="both", expand=True, padx=SASH_GAP)
        self.mp = mp
        top = tk.Frame(mp, bg=BG)
        mp.add(top, minsize=self.px(240), stretch="always", sticky="nsew")
        h2, self.mcanvas, self.mid = self._scroll_pane(top)
        h2.pack(fill="both", expand=True)
        self._wrap_cur = self._wrap_mid
        self.mcanvas.bind("<Configure>",
                          lambda e, c=self.mcanvas, w=self.mid, wraps=self._wrap_mid:
                          self._on_pane_configure(e, c, w, wraps))
        bot = tk.Frame(mp, bg=BG)
        self.log_pane = bot
        mp.add(bot, minsize=self.px(LOG_MIN_H), stretch="always", sticky="nsew")
        self._card_log(bot)
        mp.bind("<ButtonRelease-1>", self._on_mid_log_sash)
        mp.bind("<Configure>", self._on_mid_configure)
        self.root.after(280, lambda: self._place_mid_sash(redraw=False))

    def _on_mid_configure(self, e):
        """2단 분할(카드 ↕ 진행 기록) 높이가 바뀌면 기억한 비율로 다시 잡는다"""
        h = getattr(e, "height", 0)
        if h and h >= 240 and abs(h - getattr(self, "_mp_h", 0)) > 24:
            self._mp_h = h
            self.root.after_idle(lambda: self._place_mid_sash(redraw=False))

    def _place_mid_sash(self, redraw=True):
        """2단의 카드 : 진행 기록 비율(기본 62:38)로 경계선을 잡는다"""
        mp = getattr(self, "mp", None)
        if mp is None:
            return
        try:
            total = mp.winfo_height()
            if isinstance(total, int) and total > 240:
                want = int(total * float(self._mid_ratio))
                want = max(self.px(200), min(want, total - self.px(LOG_MIN_H) - SASH_W))
                mp.sash_place(0, 0, want)
        except Exception:
            pass
        if redraw:
            self._layout_preview(force=True)

    def _on_mid_log_sash(self, _e=None):
        """2단 경계선을 놓았을 때 비율을 기억 (다음 실행 때 그대로)"""
        mp = getattr(self, "mp", None)
        if mp is None:
            return
        try:
            total = mp.winfo_height()
            y = mp.sash_coord(0)
            y = y[1] if isinstance(y, (tuple, list)) else y
            if isinstance(total, int) and total > 240:
                self._mid_ratio = min(0.85, max(0.25, y / total))
        except Exception:
            pass
        self._layout_preview(force=True)

    def _build_preview_pane(self, min_w, with_log=True):
        """오른쪽 — 미리보기와 진행 기록 사이 경계선을 위아래로 끌 수 있는 분할 창 (v1.4.1)

        with_log=False 면(3단 쇼츠) 미리보기만 두고 진행 기록은 2단이 맡는다 (v1.4.4).
        """
        self.right = tk.Frame(self.pw, bg=BG)
        self.pw.add(self.right, minsize=min_w, stretch="always", sticky="nsew")
        self._wrap_cur = self._wrap_right
        if not with_log:
            self.pv_pane = self.right
            self.log_pane = None
            self.rp = None
            self._card_preview(self.right)
            self.right.bind("<Configure>", self._on_pv_pane_configure)
            return
        self._split_right(self.right)

    def _split_right(self, container):
        """미리보기 ↕ 진행 기록 — 가로·쇼츠가 같은 방식 (v1.4.2 에서 가로 탭도)"""
        rp = tk.PanedWindow(container, orient=tk.VERTICAL, sashwidth=SASH_W, sashrelief=tk.RAISED,
                            sashcursor="sb_v_double_arrow", showhandle=True, handlesize=12,
                            opaqueresize=True, bd=0, relief="flat", bg=LINE, sashpad=0)
        rp.pack(fill="both", expand=True, padx=SASH_GAP)
        self.rp = rp
        top = tk.Frame(rp, bg=BG)
        self.pv_pane = top
        rp.add(top, minsize=self.px(210), stretch="always", sticky="nsew")
        self._card_preview(top)
        bot = tk.Frame(rp, bg=BG)
        self.log_pane = bot
        rp.add(bot, minsize=self.px(LOG_MIN_H), stretch="always", sticky="nsew")
        self._card_log(bot)
        rp.bind("<ButtonRelease-1>", self._on_log_sash)
        top.bind("<Configure>", self._on_pv_pane_configure)
        rp.bind("<Configure>", self._on_rp_configure)
        self.root.after(260, lambda: self._place_log_sash(redraw=False))

    def _on_pv_pane_configure(self, e):
        self._pv_pane_h = e.height
        self._queue_layout_preview()
        # 경계선을 옮긴 직후에는 칸 크기가 한 박자 늦게 정해집니다 — 한 번 더 맞춤 (v1.4.6)
        if getattr(self, "_pv_fit_job", None):
            try:
                self.root.after_cancel(self._pv_fit_job)
            except Exception:
                pass
        self._pv_fit_job = self.root.after(160, lambda: self._layout_preview(force=True, redraw=False))

    def _on_rp_configure(self, e):
        """오른쪽 분할 창 높이가 바뀌면 기억한 비율로 경계선을 다시 잡는다"""
        h = getattr(e, "height", 0)
        if h < 200:
            return
        if abs(h - getattr(self, "_rp_h", 0)) > 24:
            self._rp_h = h
            self.root.after_idle(lambda: self._place_log_sash(redraw=False))

    def _place_log_sash(self, redraw=True):
        """미리보기 : 진행 기록 비율(기본 72:28)로 경계선을 잡는다"""
        if getattr(self, "rp", None) is None:      # 3단 쇼츠 — 기록은 2단에 있음 (v1.4.4)
            return
        try:
            total = self.rp.winfo_height()
            if isinstance(total, int) and total > 200:
                want = int(total * self._log_ratio)
                min_top = self._preview_fixed_h() + self.px(150) + SASH_W
                want = max(self.px(210) + SASH_W, min_top,
                           min(want, total - self.px(LOG_MIN_H) - SASH_W))
                self.rp.sash_place(0, 0, want)
        except Exception:
            pass
        self._layout_preview(force=True, redraw=redraw)

    def _on_log_sash(self, _e=None):
        """경계선을 놓았을 때 그 비율을 기억(다음 실행 때 그대로)"""
        try:
            total = self.rp.winfo_height()
            y = self.rp.sash_coord(0)
            y = y[1] if isinstance(y, (tuple, list)) else y
            if isinstance(total, int) and total > 200:
                self._log_ratio = min(0.90, max(0.30, y / total))
                self._log_sash_v = 2
        except Exception:
            pass
        self._layout_preview(force=True)

    def _build_mode_body(self):
        """가로(16:9) · 썸네일 탭 — 왼쪽 설정 패널, 오른쪽 미리보기+진행 기록 (16:9)"""
        host = self._view_host if self._view_host is not None else self.root
        if getattr(self, "body", None) is not None:
            try:
                self.body.destroy()
            except Exception:
                pass
        body = tk.Frame(host, bg=BG)
        self.body = body
        self.pw = tk.PanedWindow(
            body, orient=tk.HORIZONTAL, sashwidth=SASH_W, sashrelief=tk.RAISED,
            sashcursor="sb_h_double_arrow", showhandle=True, handlesize=14,
            opaqueresize=True, bd=0, relief="flat", bg=LINE, sashpad=0)
        self.pw.pack(fill="both", expand=True)
        self.pw.bind("<Configure>", self._on_pw_configure)
        self.pw.bind("<ButtonRelease-1>", self._on_sash_release)
        if self.mode == "land":          # v1.4.6 — 가로 탭도 카드 배치를 따릅니다
            self._build_columns("land")
            return
        three = (self.layout == "3" and self.mode == "land")   # v1.4.5 — 16:9 도 3단
        h1, self.lcanvas, self.left = self._scroll_pane()
        self.pw.add(h1, minsize=self.px(LEFT_MIN3 if three else LEFT_MIN),
                    stretch="always", sticky="nsew")
        self._wrap_cur = self._wrap_left
        state = self._mode_state.get(self.mode) if isinstance(self._mode_state, dict) else None
        if three:
            # 2단(가운데) — 위: 구간·제목/썸네일, 아래: 진행 기록 (세로 분할창)
            self._build_land_mid_pane()
        if self.mode == "land":
            self.land_panel = mode_ui.LandscapePanel(self.left, self, state,
                                                     mid=(self.mid if three else None))
            self.land_panel.pack(fill="both", expand=True)
            if three:
                self._bind_wheel(self.mid, self.mcanvas)
        elif self.mode == "yt":
            import youtube_panel
            self.yt_panel = youtube_panel.YouTubePanel(self.left, self, state)
            self.yt_panel.pack(fill="both", expand=True)
        else:
            self.thumb_panel = mode_ui.ThumbnailPanel(self.left, self, state)
            self.thumb_panel.pack(fill="both", expand=True)
        tk.Frame(self.left, bg=BG, height=8).pack(fill="x")
        self._bind_wheel(self.left, self.lcanvas)
        self.lcanvas.bind("<Configure>", lambda e, c=self.lcanvas, w=self.left, wraps=self._wrap_left:
                          self._on_pane_configure(e, c, w, wraps))
        if self.mode == "yt":
            # 유튜브 탭 — 오른쪽은 연결 상태·발행 목록이 넓게 보이도록 둔다
            self.right = tk.Frame(self.pw, bg=BG)
            self.pw.add(self.right, minsize=self.px(RIGHT_MIN), stretch="always", sticky="nsew")
            self._wrap_cur = self._wrap_right
            self._card_upload_results(self.right)
            self._bind_wheel(self.right, self.lcanvas)
        elif self.mode == "land":
            if three:
                # v1.4.5 — 3단: 오른쪽은 미리보기만 (진행 기록은 2단 아래) → 16:9 를 크게
                self.right = tk.Frame(self.pw, bg=BG)
                self.pw.add(self.right, minsize=self.px(RIGHT_MIN3), stretch="always",
                            sticky="nsew")
                self._wrap_cur = self._wrap_right
                self.rp = None
                self.pv_pane = self.right
                self.right.bind("<Configure>", self._on_pv_pane_configure)
                self._card_preview(self.right)
            else:
                # v1.4.2 — 가로 탭도 미리보기 ↕ 진행 기록으로 나눠 기록이 넉넉히 보이게
                self.right = tk.Frame(self.pw, bg=BG)
                self.pw.add(self.right, minsize=self.px(RIGHT_MIN), stretch="always",
                            sticky="nsew")
                self._wrap_cur = self._wrap_right
                self._split_right(self.right)
        else:
            h2, self.rcanvas, self.right = self._scroll_pane()
            self.pw.add(h2, minsize=self.px(RIGHT_MIN), stretch="always", sticky="nsew")
            self._wrap_cur = self._wrap_right
            self._card_preview(self.right)
            self._card_log(self.right)
            self._bind_wheel(self.right, self.rcanvas)
            self.rcanvas.bind("<Configure>", lambda e, c=self.rcanvas, w=self.right, wraps=self._wrap_right:
                              self._on_pane_configure(e, c, w, wraps))

    # ------------------------------------------------------------ 좌우 분할 · 미리보기 크기
    def _on_pw_configure(self, e):
        """처음 창이 뜨거나 창 폭이 바뀔 때 — 기억한 비율(기본 57:43)로 경계선을 잡음"""
        if getattr(e, "width", 0) < 200:
            return
        if not self._sash_placed or not self._sash_ok:
            self._sash_placed = True
            self._pw_w = e.width
            self.root.after_idle(self._place_sash)
            return
        if abs(e.width - getattr(self, "_pw_w", e.width)) > 12:
            self._pw_w = e.width
            self.root.after_idle(self._place_sash)

    def _place_sash(self, redraw=True):
        """기억한 비율로 경계선을 잡는다 — 2단은 하나, 3단은 둘. 최소 폭 안에서만."""
        ok = False
        try:
            total = self.pw.winfo_width()
            if isinstance(total, int) and total > 200:
                if self.layout == "3" and self.mode in ("shorts", "land"):
                    a, b = (self.split3_land if self.mode == "land" else self.split3)
                    x1 = int(total * a)
                    x1 = max(self.px(LEFT_MIN3),
                             min(x1, total - self.px(MID_MIN3 + RIGHT_MIN3) - 2 * SASH_W))
                    x2 = int(total * b)
                    x2 = max(x1 + self.px(MID_MIN3) + SASH_W,
                             min(x2, total - self.px(RIGHT_MIN3) - SASH_W))
                    self.pw.sash_place(0, x1, 0)
                    self.pw.sash_place(1, x2, 0)
                else:
                    x = int(total * self.split_ratio)
                    x = max(self.px(LEFT_MIN), min(x, total - self.px(RIGHT_MIN) - SASH_W))
                    self.pw.sash_place(0, x, 0)
                ok = True
        except Exception:
            ok = False
        self._sash_ok = ok
        self._layout_preview(force=True, redraw=redraw)
        self.root.after(200, lambda: self._layout_preview(force=True, redraw=False))

    def _on_sash_release(self, _e=None):
        """경계선을 놓았을 때 그 비율을 기억(다음 실행 때 그대로)"""
        try:
            total = self.pw.winfo_width()
            if isinstance(total, int) and total > 200:
                if self.layout == "3" and self.mode in ("shorts", "land"):
                    xs = [self.pw.sash_coord(i)[0] for i in (0, 1)]
                    if xs[0] < xs[1]:
                        got = [min(0.58, max(0.18, xs[0] / total)),
                               min(0.82, max(0.45, xs[1] / total))]
                        if self.mode == "land":
                            self.split3_land = [min(0.45, max(0.16, got[0])),
                                                min(0.80, max(0.42, got[1]))]
                        else:
                            self.split3 = got
                else:
                    pos = self.pw.sash_coord(0)
                    x = pos[0] if isinstance(pos, (tuple, list)) else pos
                    self.split_ratio = min(0.80, max(0.30, x / total))
                self._pw_w = total
                self._sash_ok = True
        except Exception:
            pass
        self._layout_preview(force=True)

    def _s3(self):
        """지금 탭의 3단 경계 비율 — 쇼츠와 가로(16:9)를 따로 기억한다 (v1.4.5)"""
        try:
            return self.split3_land if self.mode == "land" else self.split3
        except Exception:
            return [0.335, 0.665]

    def _preview_area(self):
        """미리보기가 차지할 수 있는 폭·높이(px)

        v1.4.2 — 머리·조작부·요약·아래 단추가 실제로 차지하는 높이를 재서 뺍니다.
        (예전에는 숫자를 고정해 두어 조작부가 커지면 마지막 줄이 잘렸습니다)
        """
        pane = getattr(self, "pv_pane", None)
        if pane is not None:
            w = pane.winfo_width()
            h = pane.winfo_height()
            if not isinstance(w, int) or w <= 1:
                w = max(420, self.pv_w + 60)
            if not isinstance(h, int) or h <= 1:
                h = max(460, self.pv_h + 176)
            fixed = self._preview_fixed_h()
            return max(140, w - 54), max(90, h - fixed - 40)
        w, h = self.rcanvas.winfo_width(), self.rcanvas.winfo_height()
        if not isinstance(w, int) or w <= 1:
            w = max(420, self.pv_w + 60)
        if not isinstance(h, int) or h <= 1:
            h = max(560, self.pv_h + 230)
        return max(140, w - 54), max(90, h - self._preview_fixed_h() - 40)

    def _preview_fixed_h(self):
        """미리보기 그림을 뺀 나머지(카드 머리·조작부·요약·아래 단추) 높이"""
        fixed = 0
        try:
            hold = getattr(self, "pv_hold", None)
            if hold is not None:
                outer = hold.master
                for ch in outer.winfo_children():
                    if ch is hold:
                        continue
                    fixed += max(0, ch.winfo_reqheight())
                return fixed + 12
        except Exception:
            pass
        return 268

    def _nav_extra(self):
        """미리보기 아래 조작부가 차지하는 높이 — 그만큼 미리보기를 줄입니다 (v1.4.2)"""
        try:
            if self.mode == "land" and self.land_panel is not None:
                nav = (getattr(self.land_panel, "_nav", {}) or {}).get("frame")
                if nav is not None:
                    return max(0, nav.winfo_reqheight() - 92)
            if self.mode == "shorts":
                nav = getattr(self, "_shorts_nav", None)
                if nav is not None:
                    return max(0, nav.winfo_reqheight() + 4)
        except Exception:
            return 0
        return 0

    def _fit_preview_size(self):
        """미리보기 비율 — 쇼츠는 9:16, 가로·썸네일은 16:9 로 그 칸에 가장 크게

        v1.4.6 — [⚙ 배치 편집] 의 미리보기 크기(%)만큼 줄이거나 키웁니다.
        """
        avail_w, avail_h = self._preview_area()
        scale = float(getattr(self, "_pv_scale", 1.0) or 1.0)
        if self.mode in ("land", "thumb"):
            w = min(avail_w, int(round(avail_h * 16 / 9)))
            w = max(160, min(w, 1600))
            w = max(160, min(avail_w, int(round(w * scale))))
            return max(1, w), max(1, int(round(w * 9 / 16)))
        h = min(avail_h, int(round(avail_w * 16 / 9)))
        h = max(PV_MIN_H, min(h, 2000))
        h = max(PV_MIN_H, min(avail_h, int(round(h * scale))))
        return max(1, int(round(h * 9 / 16))), h

    def _fit_preview_in_card(self):
        """미리보기 카드가 칸 밖으로 넘치지 않게 그림 크기를 마지막으로 맞춤 (v1.4.6)

        위·아래 줄(머리·탐색줄·요약·단추)의 실제 높이를 재서, 남는 만큼만 그림을 그립니다.
        """
        hold = getattr(self, "pv_hold", None)
        pane = getattr(self, "pv_pane", None)
        if hold is None or pane is None:
            return
        try:
            avail_h = int(pane.winfo_height()) - self._preview_fixed_h() - 40
            avail_w = int(pane.winfo_width()) - 54
        except Exception:
            return
        if avail_h <= 0 or avail_w <= 0:
            return
        w, h = self.pv_w, self.pv_h
        if self.mode in ("land", "thumb"):
            if h > avail_h:
                h = avail_h
                w = int(round(h * 16 / 9))
            if w > avail_w:
                w = avail_w
                h = int(round(w * 9 / 16))
            w = max(160, w)
        else:
            if h > avail_h:
                h = max(PV_MIN_H, avail_h)
                w = int(round(h * 9 / 16))
            if w > avail_w:
                w = avail_w
                h = int(round(w * 16 / 9))
        if abs(w - self.pv_w) > 2 or abs(h - self.pv_h) > 2:
            self.pv_w, self.pv_h = w, h
            try:
                hold.configure(width=w + 2, height=h + 2)
            except Exception:
                pass

    def _pv_settings_sig(self):
        """미리보기에 영향을 주는 설정값의 지문 (v1.4.8)

        이 지문이 그대로면 그렸던 그림을 다시 쓰고, 달라졌으면 다시 그립니다.
        """
        try:
            vals = [self.mode]
            for v in getattr(self, "preview_vars", ()) or ():
                try:
                    vals.append(v.get())
                except Exception:
                    vals.append("")
            if self.mode in ("land", "thumb"):
                panel = self.land_panel if self.mode == "land" else self.thumb_panel
                if panel is None:
                    return None
                snap = panel.snapshot()
                vals.append(repr(sorted((str(k), str(v)) for k, v in snap.items())))
            elif self.mode == "shorts":
                # 제목·시작 시각은 '제작 목록' 글자에서 나오고, 그림은 원본 영상에서 나온다
                try:
                    vals.append(self.cmd.get("1.0", "end"))
                except Exception:
                    pass
                vals.append(getattr(self, "_pv_at", None))
                path = self.v_video.get().strip()
                vals.append(path)
                if path:
                    try:
                        vals.append(Path(path).stat().st_mtime)
                    except Exception:
                        pass
            return hash(tuple(str(x) for x in vals))
        except Exception:
            return None

    def _pv_show_cached(self):
        """방금 만든 미리보기 칸에 마지막 그림을 바로 다시 붙임 (v1.4.8)

        탭을 오갈 때 설정이 그대로면 빈 칸이 잠깐 보이지 않고, 그림을 다시 그리지도 않습니다.
        """
        last = (getattr(self, "_pv_last", None) or {}).get(self.mode)
        label = getattr(self, "pv_label", None)
        if not last or label is None:
            return False
        sig = self._pv_settings_sig()
        if sig is None or sig != last.get("ssig"):
            return False
        try:
            img = last.get("img")
            if img is None:
                return False
            label.configure(image=img, text="")
            label.image = img
            self.preview_img = img
            return True
        except Exception:
            return False

    def _layout_preview(self, force=False, redraw=True):
        """칸 크기가 바뀌면 미리보기 자리를 새 크기로 (그림은 조금 뒤에 한 번만)"""
        if getattr(self, "pv_hold", None) is None:
            return
        w, h = self._fit_preview_size()
        # 칸 밖으로 넘치지 않게 마지막으로 한 번 더 (v1.4.6)
        try:
            avail_w, avail_h = self._preview_area()
            if h > avail_h:
                h = max(PV_MIN_H if self.mode == "shorts" else 90, avail_h)
                w = int(round(h * (9 / 16 if self.mode == "shorts" else 16 / 9)))
            if w > avail_w:
                w = avail_w
                h = int(round(w * (16 / 9 if self.mode == "shorts" else 9 / 16)))
        except Exception:
            pass
        changed = abs(w - self.pv_w) > 2 or abs(h - self.pv_h) > 2
        if not changed and not force:
            return
        if changed:
            self.pv_w, self.pv_h = w, h
        try:
            self.pv_hold.configure(width=self.pv_w + 2, height=self.pv_h + 2)
        except Exception:
            pass
        if redraw:
            self._queue_preview_redraw(60 if force else 380)

    def _queue_preview_redraw(self, delay=380):
        """끄는 동안에는 미루고, 손을 멈춘 뒤 한 번만 다시 그린다"""
        if not self.ready:
            return
        if self._pv_size_job:
            try:
                self.root.after_cancel(self._pv_size_job)
            except Exception:
                pass
        self._pv_size_job = self.root.after(delay, self._redraw_after_resize)

    def _redraw_after_resize(self):
        self._pv_size_job = None
        if not self.ready:
            return
        self.start_preview()

    def _bind_wheel(self, widget, canvas, skip=None):
        """칸 안 어디에 포인터를 두고 휠을 돌려도 그 칸이 스크롤되게.

        v1.5.1 — 맥은 `event.delta` 가 ±1~±5 라 `int(-delta/120)` 이 0 이 되어
        아무것도 내려가지 않았습니다. 이제 운영체제별 규칙(`scroll_util.wheel_units`)으로
        칸 수를 정하고, 위젯마다 표시(`scroll_util.mark`)도 남겨 마우스 아래 위젯 기준으로
        찾을 수 있게 합니다. 숫자칸(Spinbox)·드롭다운(Combobox)도 휠을 잡아 칸을 스크롤합니다
        (커서가 얹혀 있다는 이유만으로 값이 바뀌지 않게).
        """
        if skip is None:
            skip = _WHEEL_SKIP
        try:
            if not isinstance(widget, skip):
                scroll_util.mark(widget, canvas)
                widget.bind("<MouseWheel>", lambda e, c=canvas: self._scroll_canvas(c, e), add="+")
                widget.bind("<Button-4>", lambda e, c=canvas: self._scroll_canvas(c, e), add="+")
                widget.bind("<Button-5>", lambda e, c=canvas: self._scroll_canvas(c, e), add="+")
            for child in widget.winfo_children():
                self._bind_wheel(child, canvas, skip)
        except Exception:
            pass

    def _scroll_canvas(self, canvas, event, step=None):
        """휠 사건 하나 → 이 칸을 step 칸 스크롤 (v1.5.1: 맥·리눅스·윈도우 공통)"""
        try:
            if step is None:
                step = scroll_util.wheel_units(event)
            if not step:
                return "break"
            first, last = canvas.yview()
            if first <= 0.0 and last >= 1.0:      # 스크롤할 것이 없으면 그냥 둠
                return "break"
            canvas.yview_scroll(int(step), "units")
        except Exception:
            pass
        return "break"

    def _topbar(self):
        """위 막대 — v1.4.6: 한 줄에 몰아넣지 않고 **1행(이름·프리셋 | 후원·업데이트·GPU 배지)** 만

        레이아웃·상태 안내는 바로 아래 탭 줄 오른쪽으로 내려 두 줄 머리로 정리했습니다.
        """
        bar = tk.Frame(self.root, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        bar.pack(fill="x", side="top")
        self.tb = bar
        bar.bind("<Configure>", self._on_topbar_configure)

        left = tk.Frame(bar, bg=CARD)
        left.pack(side="left", padx=(14, 6), pady=(5, 4))
        self.tb_left = left
        tk.Label(left, text="🎬 쇼츠 메이커", bg=CARD, fg=HEAD, font=F_APP).pack(side="left")
        tk.Label(left, text=f"v{sm.APP_VERSION}", bg=CARD, fg="#8b96a2",
                 font=(FONT_NAME, 12, "bold")).pack(side="left", padx=(6, 10), pady=(9, 0))
        self.l_credit = tk.Label(left, text="제작자 Jang Juyoung", bg=CARD, fg="#5b6b7c",
                                 font=(FONT_NAME, 10, "bold"))
        self.l_credit.pack(side="left", padx=(0, 18), pady=(7, 0))
        # 정품 인증 배지 — 누르면 인증 정보 창
        self.l_license = tk.Label(left, text="정품 인증 확인 중…", bg="#eef1f6", fg=MUTED,
                                  font=(FONT_NAME, 10, "bold"), padx=8, pady=3, cursor="hand2")
        self.l_license.pack(side="left", padx=(0, 18), pady=(6, 0))
        self.l_license.bind("<Button-1>", lambda _e: self.on_badge())
        self.l_preset = tk.Label(left, text="프리셋", bg=CARD, fg=TEXT, font=F_BOLD)
        self.l_preset.pack(side="left")
        self.cb_preset = ttk.Combobox(left, textvariable=self.v_preset, width=14, state="readonly",
                                      font=F_BODY)
        self.cb_preset.pack(side="left", padx=(8, 6))
        self.cb_preset.bind("<<ComboboxSelected>>", lambda _e: self.on_preset_pick())
        self.b_preset_save = ttk.Button(left, text="현재 설정 저장", command=self.save_current_preset)
        self.b_preset_save.pack(side="left", padx=2)
        self.b_preset_del = ttk.Button(left, text="삭제", width=6, command=self.delete_current_preset)
        self.b_preset_del.pack(side="left", padx=2)

        right = tk.Frame(bar, bg=CARD)
        right.pack(side="right", padx=(6, self.px(12)), pady=(5, 4))
        self.tb_right = right
        self.tb_row1 = right
        self.l_badge = tk.Label(right, text="GPU 확인 중…", bg="#eef1f6", fg=MUTED,
                                font=(FONT_NAME, 11, "bold"), padx=12, pady=4)
        self.l_badge.pack(side="right", anchor="e")
        # v1.3.0 — 최신 릴리즈 확인·설치 파일 내려받기
        self.b_update = ttk.Button(right, text="🔄 업데이트 확인", command=self.check_update)
        self.b_update.pack(side="right", padx=(0, 8))
        # 무료 배포(후원) 모드에서만 보이는 [☕ 제작자 후원하기]
        try:
            if lic.is_free_mode(self.lic_cfg) and lic.sponsor_info(self.lic_cfg).get("enabled"):
                self.b_sponsor = ttk.Button(right, text="☕ 제작자 후원하기",
                                            command=self.show_sponsor)
                self.b_sponsor.pack(side="right", padx=(0, 10))
        except Exception:
            pass
        self.b_gpulibs = ttk.Button(right, text="GPU 라이브러리 받기",
                                    command=self.install_gpu_libs)
        # v2.0.1 — 창 폭에 따라 접었다 펴기 위해 지금 놓인 자리를 기억해 둡니다
        self._remember_packs()

    # ------------------------------------------------------------ 업데이트 확인 (v1.3.0)
    def check_update(self):
        """[🔄 업데이트 확인] — GitHub 최신 릴리즈를 백그라운드에서 봅니다"""
        if getattr(self, "_upd_busy", False):
            return
        try:
            updater = updater_module()
        except Exception as e:                      # v1.3.1 — 이 파일이 없거나 깨져도 앱은 뜸
            self.log(f"  ✖ 업데이트 확인 모듈을 불러오지 못했습니다: {e}")
            messagebox.showwarning(
                "업데이트",
                "업데이트 확인 기능을 불러오지 못했습니다.\n"
                "프로그램은 그대로 쓸 수 있습니다.\n\n"
                "새 버전은 아래 주소에서 직접 받으세요.\n"
                "https://github.com/ju78young/Shortmaker/releases/latest",
                parent=self.root)
            return
        self._upd_busy = True
        self._upd_pct = -1
        try:
            self.b_update.configure(state="disabled", text="🔄 확인 중…")
        except Exception:
            pass
        self.log("━━ 업데이트 확인: GitHub 최신 릴리즈를 보고 있습니다…")

        def work():
            try:
                self.q.put(("upd", updater.latest()))
            except Exception as e:
                self.q.put(("upd_err", updater.error_text(e)))

        threading.Thread(target=work, daemon=True).start()

    def update_idle(self, text="🔄 업데이트 확인"):
        self._upd_busy = False
        try:
            self.b_update.configure(state="normal", text=text)
        except Exception:
            pass

    def on_update_info(self, rel):
        updater = updater_module()
        self.update_idle()
        cur = sm.APP_VERSION
        if not updater.is_newer(rel.get("version"), cur):
            self.log(f"  · 지금 버전 v{cur} 이 최신입니다.")
            messagebox.showinfo("업데이트 확인", f"지금 버전(v{cur})이 최신입니다.", parent=self.root)
            return
        asset = updater.pick_asset(rel.get("assets"))
        self.log(f"  · 새 버전 v{rel.get('version')} 이 있습니다 (지금 v{cur}).")
        if not asset:
            if messagebox.askyesno(
                    "업데이트",
                    f"새 버전 v{rel.get('version')} 이 있습니다(지금 v{cur}).\n"
                    "이 PC 에 맞는 설치 파일을 찾지 못했습니다.\n\n내려받기 페이지를 열까요?",
                    parent=self.root):
                self.open_link(rel.get("page") or updater.PAGE_LATEST)
            return
        size = updater.human_size(asset.get("size"))
        mac_update = updater.update_kind() == "mac_update"
        ask = (f"새 버전 v{rel.get('version')} 이 있습니다 (지금 v{cur}).\n\n"
               f"{asset['name']} ({size}) 을 내려받을까요?\n"
               + ("내려받으면 이 앱을 새 판으로 바꿔 넣고 저절로 다시 켭니다.\n"
                  "(이 창은 잠시 닫힙니다 — 다시 열면 새 버전입니다)" if mac_update else
                  "내려받는 동안 이 창에서 진행률이 보입니다."))
        if not messagebox.askyesno("업데이트", ask, parent=self.root):
            return
        self.download_update(rel, asset)

    def open_link(self, url):
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            self.log(f"※ 주소를 열지 못했습니다: {e}")

    def download_update(self, rel, asset):
        updater = updater_module()
        dest = updater.download_dir() / asset["name"]
        self._upd_busy = True
        try:
            self.b_update.configure(state="disabled", text="⬇ 받는 중…")
        except Exception:
            pass
        self.log(f"  · 내려받는 중: {asset['name']} → {dest}")

        def progress(got, total):
            pct = int(got * 100 / total) if total else -1
            if pct // 3 == self._upd_pct // 3 and pct >= 0:
                return                      # 3% 마다만 화면에 (큐가 밀리지 않게)
            self._upd_pct = pct
            self.q.put(("upd_prog", (got, total)))

        def work():
            try:
                path = updater.download(asset["url"], dest, progress=progress)
                # v1.4.1 — 릴리즈의 확인 기록(manifest)과 크기·sha256 이 같은지 보고 넘긴다
                ok, why = updater.verify_download(path, rel.get("assets"), asset["name"])
                # v2.1.9 — 작업 스레드에서 화면 위젯(self.log)을 직접 만지지 않고 q 로 넘깁니다
                self.q.put(f"  · 받은 파일 확인: {why}")
                if not ok:
                    try:
                        Path(path).unlink()
                    except OSError:
                        pass
                    raise RuntimeError(f"받은 설치 파일이 릴리즈 기록과 다릅니다 — {why}")
                self.q.put(("upd_done", (str(path), rel.get("version"))))
            except Exception as e:
                self.q.put(("upd_err", updater.error_text(e)))

        threading.Thread(target=work, daemon=True).start()

    def on_update_progress(self, val):
        updater = updater_module()
        got, total = val
        text = updater.human_size(got) + (f" / {updater.human_size(total)}" if total else "")
        try:
            self.b_update.configure(text=f"⬇ {text}")
        except Exception:
            pass
        self.v_status.set(f"업데이트 내려받는 중… {text}")

    def on_update_done(self, path, version):
        updater = updater_module()
        self.update_idle()
        self.log(f"  ✔ 내려받음: {path}")
        try:
            kind = updater.run_installer(path)
        except Exception as e:
            self.log(f"  ✖ 설치 파일을 열지 못했습니다: {e}")
            messagebox.showerror("업데이트", f"설치 파일을 열지 못했습니다.\n{e}\n\n{path}",
                                 parent=self.root)
            return
        if kind == "installer":
            self.log("  · 설치 창을 열었습니다 — 설치가 끝나면 새 버전으로 다시 열립니다.")
            messagebox.showinfo("업데이트", "설치 창을 열었습니다.\n설치가 끝나면 새 버전으로 다시 열립니다.",
                                parent=self.root)
            try:
                self._closing_for_update = True
                self.root.after(1200, self.root.destroy)   # 파일 잠금을 피하려고 지금 창을 답는다
            except Exception:
                pass
        elif kind == "mac_update":
            # v1.4.3 — 받은 .dmg 로 앱을 바꿔 넣고 서명까지 고친 뒤 저절로 다시 켭니다
            log = updater.mac_update_log_path()
            target = updater.mac_target_app(updater.app_bundle_path())
            self.log(f"  · 새 앱을 '{target}' 에 넣고 서명을 고친 뒤 다시 켭니다.")
            self.log(f"  · 기록: {log}")
            messagebox.showinfo(
                "업데이트",
                "새 버전을 설치합니다.\n\n"
                "이 창은 잠시 닫힙니다. 새 앱으로 바꿔 넣고 서명을 고친 뒤\n"
                "저절로 다시 열립니다 (10~30초).\n\n"
                f"바뀌지 않으면 '응용 프로그램' 에서 Shortmaker 를 직접 열어 주세요.\n기록: {log}",
                parent=self.root)
            try:
                self._closing_for_update = True
                self.root.after(800, self.root.destroy)   # 앱이 끝나야 새 앱으로 바꿀 수 있습니다
            except Exception:
                pass
        else:
            messagebox.showinfo("업데이트",
                                "디스크 이미지를 열었습니다.\n프로그램을 '응용 프로그램' 폴더로 옮겨 주세요.",
                                parent=self.root)

    def on_update_error(self, msg):
        page = UPDATE_PAGE
        try:
            page = updater_module().PAGE_LATEST
        except Exception:
            pass
        self.update_idle()
        self.log(f"  ✖ 업데이트 실패: {msg}")
        messagebox.showwarning("업데이트",
                               f"업데이트를 하지 못했습니다.\n{msg}\n\n"
                               f"인터넷 연결을 확인하거나 아래 주소에서 직접 받으세요.\n{page}",
                               parent=self.root)

    def _on_gpu_note_configure(self, e):
        """상태 안내 — 라벨 폭에 맞춰 줄바꿈 폭을 다시 잡는다 (글자 잘림 방지, v1.4.5)"""
        try:
            w = int(getattr(e, "width", 0)) - 4
            cur = int(float(self.l_gpu_note.cget("wraplength") or 0))
            if w > 80 and abs(w - cur) > 8:
                self.l_gpu_note.configure(wraplength=w)
        except Exception:
            pass

    def _on_topbar_configure(self, e):
        """창이 좁아지면 위 막대 항목을 차례로 접어 아무것도 잘리지 않게 (v1.4.6 → v2.0.1)

        v2.0.1 — 예전에는 1560·1080 같은 기준선만 보고 '레이아웃' 글자를 감추도록
        적어 두었지만 그 값이 실제로는 쓰이지 않아, 배율 125~150% 노트북에서는
        단추 글자가 잘렸습니다. 이제는 실제로 필요한 폭을 재어 모자랄 때만
        덜 중요한 것부터 접습니다.
        """
        w = int(getattr(e, "width", 0) or 0)
        if not w or w < 200 or getattr(self, "_fitting", False):
            return
        self._fitting = True
        try:
            if e.widget is getattr(self, "tb", None):
                self._fit_topbar(w)
            elif e.widget is getattr(self, "modebar", None):
                self._fit_modebar(w)
        except Exception:
            pass
        finally:
            self._fitting = False

    # ------------------------------------------------ v2.0.1 폭에 맞추기
    @staticmethod
    def _save_pack(wdg):
        try:
            info = dict(wdg.pack_info())
            info.pop("in", None)
            wdg._pack_saved = info
        except Exception:
            pass

    def _remember_packs(self):
        """접었다 펴기를 위해 자금 놓인 자리(pack 옵션)를 기억해 둔다"""
        for wdg in (getattr(self, "l_credit", None), getattr(self, "l_license", None),
                    getattr(self, "l_preset", None), getattr(self, "b_preset_save", None),
                    getattr(self, "b_preset_del", None), getattr(self, "l_gpu_note", None),
                    getattr(self, "b_sponsor", None), getattr(self, "b_layout_open", None),
                    getattr(self, "l_tab_hint", None), getattr(self, "l_mode_hint", None),
                    getattr(self, "b_help", None), getattr(self, "cb_preset", None)):
            if wdg is None:
                continue
            self._save_pack(wdg)

    @staticmethod
    def _pack_show(wdg, show):
        """기억해 둔 자리에 그대로 다시 놓거나(show) 접는다"""
        if wdg is None:
            return
        try:
            if not show:
                if wdg.winfo_manager():
                    wdg.pack_forget()
                return
            if wdg.winfo_manager():
                return
            info = getattr(wdg, "_pack_saved", None)
            if info is None:
                return
            nxt = None
            try:
                sibs = wdg.master.winfo_children()
                for s in sibs[sibs.index(wdg) + 1:]:
                    if s.winfo_manager():
                        nxt = s
                        break
            except Exception:
                nxt = None
            opts = dict(info)
            if nxt is not None:
                opts["before"] = nxt
            wdg.pack(**opts)
        except Exception:
            pass

    @staticmethod
    def _pack_w(wdg):
        """그 위젯이 차지하는 폭(바깥 여백 포함)"""
        if wdg is None or not wdg.winfo_manager():
            return 0
        try:
            info = wdg.pack_info()
            pad = info.get("padx", 0)
            pad = sum(int(v) for v in pad) if isinstance(pad, (tuple, list)) else int(pad)
        except Exception:
            pad = 0
        try:
            return int(wdg.winfo_reqwidth()) + pad
        except Exception:
            return 0

    def _refit_bars(self):
        """창 폭이 정해진 뒤 위 막대·탭 줄·아래 줄을 한 번더 폭에 맞춥니다 (v2.0.1)"""
        if getattr(self, "_fitting", False):
            return
        for bar, fn in ((getattr(self, "tb", None), self._fit_topbar),
                        (getattr(self, "modebar", None), self._fit_modebar)):
            try:
                w = int(bar.winfo_width()) if bar is not None else 0
                if w > 200:
                    fn(w)
            except Exception:
                pass
        try:
            bar = getattr(self, "bottombar", None)
            if bar is not None and bar.winfo_width() > 200:
                self._fit_bottombar(bar.winfo_width())
        except Exception:
            pass

    def _fit_topbar(self, width):
        """위 줄 — 폭이 모자라면 덜 중요한 것부터 접는다 (v2.0.1)"""
        left = getattr(self, "tb_left", None)
        right = getattr(self, "tb_right", None)
        if left is None or right is None:
            return
        avail = int(width) - self.px(4)
        # 측정은 늘 '다 보이는 긴 글자' 상태에서 시작합니다(상태가 흔들리지 않게)
        try:
            self.b_update.configure(text="🔄 업데이트 확인")
        except Exception:
            pass
        order = [getattr(self, "l_credit", None), getattr(self, "l_license", None),
                 getattr(self, "b_sponsor", None),
                 getattr(self, "l_preset", None), getattr(self, "b_preset_del", None),
                 getattr(self, "b_preset_save", None)]

        def need():
            """두 틀의 자식 폭을 직접 더합니다 (틀 자체의 reqwidth 는 늦게 갱신되어 부정확)"""
            total = 0
            for frame in (left, right):
                try:
                    pad = frame.pack_info().get("padx", 0)
                    total += sum(int(v) for v in pad) if isinstance(pad, (tuple, list)) else int(pad)
                except Exception:
                    pass
                for ch in frame.winfo_children():
                    if ch.winfo_manager() == "pack":
                        total += self._pack_w(ch)
            return total

        for wdg in order:                    # 다 편 상태에서 재기 시작
            self._pack_show(wdg, True)
        n = need()
        for wdg in order:
            if n <= avail or wdg is None:
                break
            self._pack_show(wdg, False)
            n = need()
        # 그래도 모자라면 단추 글자를 줄입니다
        short = n > avail
        try:
            self.b_update.configure(text="🔄 확인" if short else "🔄 업데이트 확인")
        except Exception:
            pass

    def _fit_modebar(self, width):
        """탭 줄 — 폭이 모자라면 탭 설명부터 접는다 (v2.0.1)"""
        inner = getattr(self, "tab_inner", None)
        if inner is None:
            return
        avail = int(width) - self.px(4)
        self._pack_show(getattr(self, "l_tab_hint", None), True)
        self._pack_show(getattr(self, "l_gpu_note", None), True)
        self._pack_show(getattr(self, "l_mode_hint", None), False)
        try:
            self.b_layout_open.configure(text="⚙ 레이아웃")
        except Exception:
            pass
        for b in getattr(self, "mode_buttons", {}).values():
            try:
                b.configure(padx=16)
            except Exception:
                pass

        def need():
            total = 0
            for b in getattr(self, "mode_buttons", {}).values():
                total += self._pack_w(b)
            total += self.px(14) + self._pack_w(getattr(self, "l_tab_hint", None))
            total += self._pack_w(getattr(self, "b_layout_open", None))
            total += self._pack_w(getattr(self, "b_help", None))
            total += self._pack_w(getattr(self, "l_gpu_note", None))
            return total

        if need() <= avail:
            return
        self._pack_show(getattr(self, "l_tab_hint", None), False)
        if need() <= avail:
            return
        self._pack_show(getattr(self, "l_gpu_note", None), False)
        if need() <= avail:
            return
        try:
            self.b_layout_open.configure(text="⚙")
        except Exception:
            pass
        if need() <= avail:
            return
        # 마지막 수단 — 탭 단추 좌우 여백을 줄입니다(글자는 그대로)
        for b in getattr(self, "mode_buttons", {}).values():
            try:
                b.configure(padx=8)
            except Exception:
                pass

    # ------------------------------------------------------------ 레이아웃 2단 / 3단
    def set_layout(self, mode):
        """레이아웃을 바꾼다 — 화면(카드)을 다시 만들고 고른 값을 창설정.json 에 남긴다"""
        mode = "3" if str(mode) == "3" else "2"
        if self.mode != "shorts":
            self.mode = "shorts"
            self._sync_modebar()
        try:
            self.v_layout.set(mode)
        except Exception:
            pass
        if mode == self.layout and getattr(self, "body", None) is not None:
            self.save_state()
            return
        self.layout = mode
        if mode == "3":
            self.log("레이아웃 3단 — 2단에 구간·제작 목록과 진행 기록, 3단에 미리보기를 크게 둡니다.")
            try:                       # 좁은 창이면 3단이 들어가게 한 번 넓혀 준다
                sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                u = getattr(self, "ui", 1.0)
                if self.root.winfo_width() < 1500 * u:
                    w = min(max(int(1500 * u), sw - 40), int(2400 * u), sw)
                    h = min(max(int(880 * u), sh - 60), int(1400 * u), sh)
                    self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
            except Exception:
                pass
        else:
            self.log("레이아웃 2단 — 설정과 미리보기를 좌우로 나눠 씁니다.")
        self._rebuild_ui()
        self.save_state()
        self.root.after(150, lambda: self._place_sash(redraw=False))

    def build_land_nav(self):
        """가로 탭 시간 탐색줄 — 패널이 준비되면 미리보기 아래 자리(_nav_holder)에 채움"""
        holder = getattr(self, "_nav_holder", None)
        if holder is None or getattr(self, "_nav_built", False):
            return
        if getattr(self, "land_panel", None) is None:
            return
        try:
            if not holder.winfo_exists():
                return
            self.land_panel.build_nav(holder)
            self._nav_built = True
            self.root.after(120, lambda: self._layout_preview(force=True, redraw=False))
        except Exception as e:
            try:
                self.pv_hint.configure(text=f"시간 탐색줄을 만들지 못했습니다: {e}")
            except Exception:
                pass

    def open_layout_editor(self):
        """[⚙ 배치 편집] — 지금 탭의 카드 배치·크기를 직접 맞추는 창 (v1.4.6)"""
        if self.mode not in ("shorts", "land"):
            self.log("배치 편집은 쇼츠 제작·가로 영상 편집 탭에서만 쓸 수 있습니다.")
            return None
        try:
            if getattr(self, "_layout_editor", None) is not None:
                try:
                    self._layout_editor.destroy()
                except Exception:
                    pass
            self._layout_editor = layout_editor.LayoutEditor(self)
            return self._layout_editor
        except Exception as e:
            self.log(f"※ 배치 편집 창을 열지 못했습니다: {e}")
            messagebox.showwarning("배치 편집", f"배치 편집 창을 열지 못했습니다.\n{e}",
                                   parent=self.root)
            return None

    def _rebuild_ui(self):
        """화면(카드)을 통째로 다시 만든다 — 적어 둔 제작 목록·진행 기록·완성 목록은 그대로 살린다

        v1.4.8 — 배치(2단/3단·카드 배치)가 바뀌면 만들어 둔 탭 화면 캐시를 모두 버리고
        지금 탭을 새로 만듭니다.
        """
        texts = self._stash_texts()
        rows = self._stash_yt_rows()
        for m in list(self._tab_views):
            self._drop_view(m)
        self._build_view(self.mode)
        self._restore_texts(texts)
        self._restore_yt_rows(rows)
        # 다시 만든 '제작 목록' 칸에도 고칠 때 미리보기를 다시 그리는 연결을 건다
        try:
            self.cmd.bind("<<Modified>>", self._on_cmd_modified)
            self.cmd.edit_modified(False)
        except Exception:
            pass
        self.sync_style_controls()
        self.on_upload_toggle(quiet=True)
        self._show_view(self.mode)
        try:
            self.refresh_finished(keep_states=True)
        except Exception:
            pass

    def _stash_texts(self):
        out = {}
        for name in ("cmd", "logbox", "txt_desc"):
            w = getattr(self, name, None)
            if w is None:
                continue
            try:
                out[name] = w.get("1.0", "end-1c")
                if name == "cmd":
                    self._last_cmd = out[name]
            except Exception:
                pass
        return out

    def _restore_texts(self, texts):
        if "cmd" in texts:
            try:
                self.cmd.delete("1.0", "end")
                self.cmd.insert("1.0", texts["cmd"])
            except Exception:
                pass
        if "logbox" in texts:
            try:
                self.logbox.configure(state="normal")
                self.logbox.delete("1.0", "end")
                self.logbox.insert("1.0", texts["logbox"])
                self.logbox.see("end")
                self.logbox.configure(state="disabled")
            except Exception:
                pass
        desc = texts.get("txt_desc", self.yt_desc)
        try:
            if desc:
                self.txt_desc.delete("1.0", "end")
                self.txt_desc.insert("1.0", desc)
        except Exception:
            pass

    def _stash_yt_rows(self):
        rows = []
        tree = getattr(self, "tree_yt", None)
        if tree is None:
            return rows
        try:
            for iid in tree.get_children():
                rows.append((list(tree.item(iid, "values")), self.yt_paths.get(iid, ""),
                             self.yt_links.get(iid, "")))
        except Exception:
            rows = []
        return rows

    def _restore_yt_rows(self, rows):
        try:
            self.tree_yt.delete(*self.tree_yt.get_children())
        except Exception:
            pass
        self.yt_paths.clear()
        self.yt_links.clear()
        for vals, path, link in rows:
            try:
                iid = self.tree_yt.insert("", "end", values=vals)
                self.yt_paths[iid] = path
                self.yt_links[iid] = link
            except Exception:
                break
        try:
            self._size_yt_cols()
        except Exception:
            pass

    # ------------------------------------------------------------ 유튜브 자동발행 (v1.5.1)
    def _paint_autopub(self):
        """[유튜브 자동발행: ON/OFF] 단추 색·글자 — ON 은 진한 초록, OFF 는 회색"""
        b = getattr(self, "b_autopub", None)
        if b is None:
            return
        try:
            on = bool(self.v_yt.get())
        except Exception:
            on = False
        try:
            b.configure(text=("📺 유튜브 자동발행: ON" if on else "📺 유튜브 자동발행: OFF"),
                        bg=("#15803D" if on else "#E2E8F0"),
                        fg=("#FFFFFF" if on else "#0F172A"),
                        activebackground=("#0f6a30" if on else "#cfd6e0"),
                        activeforeground=("#FFFFFF" if on else "#0F172A"))
        except Exception:
            pass

    def toggle_auto_publish(self):
        """제작 시작 옆 단추 — 유튜브 자동발행을 켜고 끕니다 (유튜브 탭과 같은 값)"""
        on = not bool(self.v_yt.get())
        self.v_yt.set(on)
        try:
            self.on_upload_toggle(quiet=True)
        except Exception:
            pass
        try:                              # 16:9 탭도 같은 변수를 쓰지만, 혹시 따로 있으면 함께
            if getattr(self, "land_panel", None) is not None:
                self.land_panel.v["yt"].set(on)
        except Exception:
            pass
        self._paint_autopub()
        self.log("📺 유튜브 자동발행 ON — [제작 시작]을 누르면 끝난 뒤 바로 올립니다"
                 if on else "📺 유튜브 자동발행 OFF — 파일만 저장합니다")
        try:
            self.save_state()
        except Exception:
            pass

    def _card_files(self, host=None):
        body = self.card(host if host is not None else self.left, "파일")
        self.path_row(body, 0, "원본 영상", self.v_video, self.pick_video,
                      clear_cmd=self.clear_video_list)
        # v1.5.1 — 고른 파일 이름을 좁은 경로 칸이 아니라 카드 폭 전체에 굵게 (16:9 탭과 같은 방식)
        self.l_video_name = tk.Label(body, text="", bg=CARD, fg=TEXT,
                                     font=(FONT_NAME, 14, "bold"), anchor="w", justify="left")
        self.l_video_name.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(3, 0))
        tk.Label(body, textvariable=self.v_dur, bg=CARD, fg=ACCENT, font=F_BOLD, anchor="w").grid(
            row=2, column=0, columnspan=3, sticky="ew")
        self.v_video.trace_add("write", lambda *_a: self._sync_video_name())
        body.bind("<Configure>", lambda e: self._sync_video_name(width=e.width), add="+")
        self._sync_video_name()
        # 유튜브 주소를 넣으면 그 영상을 받아 원본 영상으로 잡는다
        self.label(body, 3, "유튜브 링크")
        f = tk.Frame(body, bg=CARD)
        f.grid(row=3, column=1, columnspan=2, sticky="ew", pady=5)
        self.e_url = ttk.Entry(f, textvariable=self.v_url, font=F_INPUT, width=8)
        self.e_url.pack(side="left", fill="x", expand=True)
        self.e_url.bind("<Return>", lambda _e: self.download_youtube())
        self.b_ytdl = ttk.Button(f, text="⬇️ 유튜브 받기", command=self.download_youtube)
        self.b_ytdl.pack(side="left", padx=(8, 0))
        self.l_dl = tk.Label(body, textvariable=self.v_dl, bg=CARD, fg=ACCENT, font=F_SMALL,
                             anchor="w", justify="left")
        self.l_dl.grid(row=4, column=1, columnspan=2, sticky="ew")
        self._wrap_cur.append(self.l_dl)
        self.path_row(body, 4, "저장 폴더", self.v_out, self.pick_out)
        # v2.1.1 — 받는 폴더 (유튜브 받기 폴더 지정)
        #   단추를 먼저 pack 해야 좁은 칸에서도 단추가 자기 폭을 다 받습니다.
        df = tk.Frame(body, bg=CARD)
        df.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        tk.Label(df, text="받는 폴더", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Button(df, text="📁 바꾸기", command=self.pick_ytdl_dir).pack(side="right")
        tk.Label(df, textvariable=self.v_ytdl_dir_text, bg=CARD, fg=TEXT,
                 font=F_SMALL, anchor="w").pack(side="left", fill="x", expand=True,
                                                padx=(4, 0))
        return body

    def _card_edit(self, host=None):
        """v1.4.0 기능 — 화면에서 바로 보이고 켜고 끌 수 있게 (v1.4.1)"""
        body = self.card(host if host is not None else self.left, "영상 손질 · 가이드", "v1.4.0 기능")
        narrow = self.layout == "3"
        checks = [("무음 자동 컷", self.v_silence, None),
                  ("음량 -14 LUFS", self.v_loud, None),
                  ("쇼츠 안전영역", self.v_safezone, self._queue_preview_redraw)]
        if narrow:
            # 3단 — 좁은 칸에서도 글자가 잘리지 않게 두 줄로
            for n, (text, var, cmd) in enumerate(checks):
                uw.BigCheck(body, text=text, variable=var, bg=CARD, fg=TEXT, font=F_BODY,
                            command=cmd).grid(row=n, column=0, columnspan=2, sticky="w")
            row2 = tk.Frame(body, bg=CARD)
            row2.grid(row=3, column=0, columnspan=2, sticky="ew")
            tk.Label(row2, text="자막 효과", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
            ttk.Combobox(row2, textvariable=self.v_subfx, width=8, state="readonly",
                         font=F_BODY, values=["없음", "팝", "카라오케"]).pack(side="left",
                                                                          padx=(6, 0))
            row3 = tk.Frame(body, bg=CARD)
            row3.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
            tk.Label(row3, text="무음", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Entry(row3, textvariable=self.v_sil_db, width=5, font=F_INPUT).pack(
                side="left", padx=(3, 2))
            tk.Label(row3, text="dB", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Entry(row3, textvariable=self.v_sil_min, width=4, font=F_INPUT).pack(
                side="left", padx=(6, 2))
            tk.Label(row3, text="초", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            uw.BigCheck(body, text="편집용 XML 내보내기 (XML + SRT)", variable=self.v_nle,
                        bg=CARD, fg=TEXT,
                        font=F_BODY).grid(row=5, column=0, columnspan=2, sticky="w",
                                          pady=(2, 0))
            return body
        row = self.orow(body, 0, 4, key="e0")
        self.chk_silence = uw.BigCheck(row, text="무음 자동 컷", variable=self.v_silence,
                                       bg=CARD, fg=TEXT, font=F_BODY)
        self.chk_silence.grid(row=0, column=0, sticky="w")
        self.chk_loud = uw.BigCheck(row, text="음량 -14 LUFS", variable=self.v_loud,
                                    bg=CARD, fg=TEXT, font=F_BODY)
        self.chk_loud.grid(row=0, column=1, sticky="w")
        self.chk_safezone = uw.BigCheck(row, text="쇼츠 안전영역", variable=self.v_safezone,
                                        bg=CARD, fg=TEXT, font=F_BODY,
                                        command=self._queue_preview_redraw)
        self.chk_safezone.grid(row=0, column=2, sticky="w")
        c = self.cell(row, 0, 3, "자막 효과", pad=(0, 0))
        self.cb_subfx = ttk.Combobox(c, textvariable=self.v_subfx, width=9, state="readonly",
                                     font=F_BODY, values=["없음", "팝", "카라오케"])
        self.cb_subfx.pack(side="left", fill="x", expand=True)
        row2 = self.orow(body, 1, 4, key="e1")
        c = self.cell(row2, 0, 0, "무음 기준 (dB)")
        ttk.Entry(c, textvariable=self.v_sil_db, width=6, font=F_INPUT).pack(side="left")
        c = self.cell(row2, 0, 1, "무음 최소 (초)")
        ttk.Entry(c, textvariable=self.v_sil_min, width=6, font=F_INPUT).pack(side="left")
        self.chk_nle = uw.BigCheck(row2, text="편집용 XML 내보내기 (XML + SRT)",
                                   variable=self.v_nle, bg=CARD, fg=TEXT, font=F_BODY)
        self.chk_nle.grid(row=0, column=2, columnspan=2, sticky="w")
        return body

    def logo_row(self, body, r, text, var, browse, pct, dx, dy):
        """로고 한 칸 — 파일 줄(찾기·✕) + 바로 아래 크기·가로·세로 조절 줄"""
        self.label(body, r, text)
        f = tk.Frame(body, bg=CARD)
        f.grid(row=r, column=1, columnspan=2, sticky="ew", pady=(5, 0))
        # v2.1.5 — 단추를 먼저 오른쪽에 붙여 좁은 칸에서도 글자가 잘리지 않게
        ttk.Button(f, text="✕", width=3, command=lambda: var.set("")).pack(side="right",
                                                                          padx=(5, 0))
        ttk.Button(f, text="찾기", width=6, command=browse,
                   cursor="hand2").pack(side="right", padx=(8, 0))
        ttk.Entry(f, textvariable=var, font=F_INPUT,
                  width=(8 if self.layout == "3" else 20)).pack(side="left", fill="x", expand=True)
        g = tk.Frame(body, bg=CARD)
        g.grid(row=r + 1, column=1, columnspan=2, sticky="ew", pady=(3, 8))
        # v2.1.5 — 크기·가로·세로를 **묶음 단위**로 FlowRow 에 — 좁으면 묶음째 아래 줄로
        row = uw.FlowRow(g, gap=10)
        row.pack(fill="x")
        groups = [("크기", pct, 10, 300, "%"), ("가로", dx, -1080, 1080, "px"),
                  ("세로", dy, -1080, 1080, "px")]
        for lb, v, lo, hi, unit in groups:
            grp = tk.Frame(row, bg=CARD)
            tk.Label(grp, text=lb, bg=CARD, fg=TEXT, font=F_SMALL).pack(side="left")
            ttk.Spinbox(grp, from_=lo, to=hi, increment=5, width=4, textvariable=v,
                        font=F_INPUT).pack(side="left", padx=(4, 1))
            tk.Label(grp, text=unit, bg=CARD, fg=MUTED,
                     font=F_SMALL).pack(side="left", padx=(0, 2))
            row.add(grp)

    def _card_logo(self, host=None):
        body = self.card(host if host is not None else self.left, "로고", "상단 1개 · 하단 2개까지")
        self.logo_row(body, 0, "상단 로고", self.v_top, lambda: self.pick_image(self.v_top, "상단 로고"),
                      self.v_lg_tp, self.v_lg_tx, self.v_lg_ty)
        self.logo_row(body, 2, "하단 로고 1", self.v_bot, lambda: self.pick_image(self.v_bot, "하단 로고 1"),
                      self.v_lg_bp, self.v_lg_bx, self.v_lg_by)
        self.logo_row(body, 4, "하단 로고 2", self.v_bot2, lambda: self.pick_image(self.v_bot2, "하단 로고 2"),
                      self.v_lg_b2p, self.v_lg_b2x, self.v_lg_b2y)
        return body

    def _card_jobs(self, parent=None):
        """구간 자르기 — 가로영상편집과 같은 모양 (v1.4.2)

        시작 [12:21] [▶] · 끝 [13:05] [▶] · 길이 [00:44] · [＋ 목록에 추가]
        숫자만 적어도(1221 · 1020.) '12:21' 로 바꿔 주고, 세 칸이 서로 맞춰집니다.
        [▶] 는 그 시각의 화면을 미리보기에 바로 보여 줍니다.
        v1.4.4 — 3단에서는 구간 카드를 2단(제작 목록 위)에 둡니다.
        """
        body = self.card(parent if parent is not None else self.left, "구간",
                         "한 줄 = 쇼츠 1개 · 숫자만 적어도 됩니다")
        self.v_s_start = tk.StringVar(value="")
        self.v_s_end = tk.StringVar(value="")
        self.v_s_len = tk.StringVar(value="")
        # v1.4.6 — 폭이 모자라면 오른쪽 칸이 아래 줄로 내려갑니다(FlowRow)
        add = uw.FlowRow(body, gap=(6 if str(getattr(self, "layout", "2")) == "3" else 12))
        add.grid(row=0, column=0, columnspan=8, sticky="ew", pady=(0, 6))
        # v1.4.5 — 3단의 2단 칸(좁음)에서는 칸 폭을 줄여 잘리지 않게
        _nw = str(getattr(self, "layout", "2")) == "3"
        w1, w2, w3 = (6, 6, 4) if _nw else (10, 10, 8)
        for text, var, w, goto in (("시작", self.v_s_start, w1, "시작"),
                                   ("끝", self.v_s_end, w2, "끝"),
                                   ("길이", self.v_s_len, w3, None)):
            grp = tk.Frame(add, bg=CARD)
            tk.Label(grp, text=text, bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
            ent = ttk.Entry(grp, width=w, font=F_BIG, textvariable=var)
            ent.pack(side="left", padx=(4 if _nw else 5, 0))
            if text == "시작":
                self.e_start = ent
                self.b_s_start = self._nav_button(grp, "▶",
                                                 lambda: self.goto_shorts("시작"))
                self.b_s_start.pack(side="left", padx=(2 if _nw else 3, 0), pady=1)
            elif text == "끝":
                self.e_end = ent
                self.b_s_end = self._nav_button(grp, "▶", lambda: self.goto_shorts("끝"))
                self.b_s_end.pack(side="left", padx=(2 if _nw else 3, 0), pady=1)
            else:
                self.e_slen = ent
            add.add(grp)

        add2 = uw.FlowRow(body, gap=10)
        add2.grid(row=1, column=0, columnspan=8, sticky="ew", pady=(0, 4))
        add2.add(ttk.Button(add2, text="＋ 목록에 추가", command=self.add_item))
        self.l_s_pv = tk.Label(add2, text="", bg=CARD, fg=ACCENT, font=F_SMALL, anchor="w")
        add2.add(self.l_s_pv)

        for e in (self.e_start, self.e_end):
            e.bind("<Return>", lambda _e: self.add_item())
        self.e_start.bind("<FocusOut>", lambda _e: self._fmt_shorts("시작"))
        self.e_end.bind("<FocusOut>", lambda _e: self._fmt_shorts("끝"))
        self.e_slen.bind("<FocusOut>", lambda _e: self._fmt_shorts("길이"))
        self.e_slen.bind("<Return>", lambda _e: self._fmt_shorts("길이"))
        self._len_guard_s = False
        self.v_s_start.trace_add("write", lambda *_a: self._len_from_range())
        self.v_s_end.trace_add("write", lambda *_a: self._len_from_range())
        self.v_s_len.trace_add("write", lambda *_a: self._len_to_end())
        return body

    # --- 쇼츠 구간: 시간 다루기 (v1.4.2)
    def _fmt_shorts(self, which):
        """'1221' → '12:21' · '1020.' → '10:20' — 칸을 나갈 때 보기 좋게"""
        if getattr(self, "_len_guard_s", False):
            return
        var = {"시작": self.v_s_start, "끝": self.v_s_end, "길이": self.v_s_len}[which]
        text = var.get().strip()
        if not text:
            return
        try:
            import landscape_maker as lm
            sec = lm.parse_timecode(text)
        except Exception:
            return
        new = lm.fmt_length(sec) if which == "길이" else lm.fmt_clock_fine(sec)
        if new != text:
            self._len_guard_s = True
            try:
                var.set(new)
            finally:
                self._len_guard_s = False
        self._len_from_range()

    def _len_from_range(self):
        """시작·끝 → 길이 (영상 길이가 있으면 끝이 비었을 때 영상 끝까지)"""
        if getattr(self, "_len_guard_s", False):
            return
        try:
            import landscape_maker as lm
            a_t = self.v_s_start.get().strip()
            b_t = self.v_s_end.get().strip()
            a = lm.parse_timecode(a_t) if a_t else 0.0
            b = lm.parse_timecode(b_t) if b_t else 0.0
            if not b:
                total = self._video_total_s()
                if not total or a >= total:
                    return
                b = total
            if b <= a:
                return
            text = lm.fmt_length(b - a)
            if self.v_s_len.get().strip() == text:
                return
            self._len_guard_s = True
            try:
                self.v_s_len.set(text)
            finally:
                self._len_guard_s = False
        except Exception:
            pass

    def _len_to_end(self):
        """길이 → 시작 + 길이 = 끝"""
        if getattr(self, "_len_guard_s", False):
            return
        text = self.v_s_len.get().strip()
        if not text:
            return
        try:
            import landscape_maker as lm
            length = lm.parse_length(text)
            a_t = self.v_s_start.get().strip()
            a = lm.parse_timecode(a_t) if a_t else 0.0
            if length <= 0:
                return
            end = lm.end_from_length(a, length, self._video_total_s())
            if end <= a:
                return
            new = lm.fmt_clock_fine(end)
            if self.v_s_end.get().strip() == new:
                return
            self._len_guard_s = True
            try:
                self.v_s_end.set(new)
            finally:
                self._len_guard_s = False
        except Exception:
            pass

    def _video_total_s(self):
        """원본 영상 길이(초) — 없으면 None"""
        try:
            p = Path(self.v_video.get().strip())
            if p.is_file() and self.ffprobe:
                return sm.video_duration(self.ffprobe, p)
        except Exception:
            pass
        return None

    def goto_shorts(self, which):
        """[▶] — 그 시각의 화면을 미리보기에 바로 (v1.4.2)"""
        var = self.v_s_start if which == "시작" else self.v_s_end
        text = var.get().strip()
        if not text:
            self.l_s_pv.configure(text=f"{which} 시각을 적으면 그 화면을 보여 줍니다")
            return
        try:
            import landscape_maker as lm
            t = lm.parse_timecode(text)
        except Exception:
            return
        self._pv_at = float(t)
        self.l_s_pv.configure(text=f"미리보기 {which} {lm.fmt_preview_clock(t)}")
        if self.v_video.get().strip():
            self.schedule_preview(force=True)

    # ------------------------------------------------------------ 미리보기 조작부 (v1.4.2)
    def _nav_button(self, parent, text, command, accent=False):
        """짙은 슬레이트 단추 — 글자가 잘리지 않게 여백을 넉넉히

        v1.4.4 — 맥(Aqua Tk)에서는 tk.Button 이 색을 무시해 글씨가 안 보이므로
        ui_widgets.make_button 이 Label 로 그린 단추를 돌려줍니다(윈도우는 그대로).
        """
        return uw.make_button(parent, text=text, command=command, relief="flat", bd=0,
                              highlightthickness=0, cursor="hand2",
                              bg=(NAV_ACCENT if accent else NAV_BTN), fg="#ffffff",
                              activebackground=(NAV_ACCENT_HOVER if accent else NAV_HOVER),
                              activeforeground="#ffffff", disabledforeground="#c7d2e0",
                              font=(FONT_NAME, 11, "bold"), padx=8, pady=7, takefocus=True,
                              tk_module=tk)

    def _build_shorts_nav(self, parent):
        """쇼츠 미리보기 아래 — 4열로 반듯한 시간 탐색 (v1.5.2)

        1줄  ◀ -10초   ◀ -1초   +1초 ▶   +10초 ▶  ← 네 개는 꼭 한 줄
        2줄  지금 미리보기(두 칸)   크게 보기(두 칸)
        """
        nav = tk.Frame(parent, bg=NAV_BG)
        nav.pack(fill="x", padx=10, pady=(6, 4))
        self._shorts_nav = nav
        head = tk.Frame(nav, bg=NAV_BG)
        head.pack(fill="x", padx=8, pady=(6, 4))
        tk.Label(head, text="지금 보는 시각", bg=NAV_BG, fg=NAV_MUTED,
                 font=(FONT_NAME, 10)).pack(side="left")
        tk.Label(head, textvariable=self.v_pv_clock, bg=NAV_BG, fg="#ffffff",
                 font=(FONT_NAME, 15, "bold")).pack(side="left", padx=(6, 10))
        grid = tk.Frame(nav, bg=NAV_BG)
        grid.pack(fill="x", padx=8, pady=(0, 8))
        for c in range(4):
            grid.grid_columnconfigure(c, weight=1, uniform="pvbtn")
        rows = [[("◀  -10초", lambda: self._shorts_nudge(-10.0), False),
                 ("◀  -1초", lambda: self._shorts_nudge(-1.0), False),
                 ("+1초  ▶", lambda: self._shorts_nudge(1.0), False),
                 ("+10초  ▶", lambda: self._shorts_nudge(10.0), False)],
                [("지금 미리보기", lambda: self.schedule_preview(force=True), True),
                 ("크게 보기", lambda: self.preview_big(), False)]]
        self._shorts_nav_btns = []
        for r, items in enumerate(rows):
            span = 2 if r == 1 else 1        # 둘째 줄은 두 칸씩 넓게
            for c, (text, cmd, accent) in enumerate(items):
                btn = self._nav_button(grid, text, cmd, accent=accent)
                btn.grid(row=r, column=(c * span if r == 1 else c), columnspan=span,
                         sticky="nsew", padx=2, pady=2)
                self._shorts_nav_btns.append(btn)

    def _shorts_nudge(self, delta):
        """쇼츠 미리보기 시각 ± — 그 시각 화면을 다시 그립니다"""
        t = getattr(self, "_pv_at", None)
        if t is None:
            try:
                t = self.preview_start(self.settings())
            except Exception:
                t = 0.0
        total = self._video_total_s()
        t = max(0.0, float(t) + float(delta))
        if total:
            t = min(t, float(total))
        self._pv_at = t
        try:
            import landscape_maker as lm
            self.v_pv_clock.set(lm.fmt_preview_clock(t))
        except Exception:
            pass
        self.l_s_pv.configure(text="")
        self.schedule_preview(force=True)

    def _card_background(self, host=None):
        body = self.card(host if host is not None else self.left, "배경")
        row0 = self.orow(body, 0, 2, key="bg0")
        c = self.cell(row0, 0, 0, "화면 모드")
        modes = tk.Frame(c, bg=CARD)
        modes.pack(fill="x")
        # 화면 모드 — 고해상도(배율 250%)에서도 글자가 겹치지 않게 한 줄에 하나씩
        for i, key in enumerate(("black", "blur", "crop", "image")):
            uw.BigRadio(modes, text=MODE_LABELS[key], variable=self.v_mode, value=key,
                        bg=CARD, fg=TEXT, font=F_BODY).grid(row=i, column=0, sticky="w",
                                                           pady=(0, 3))
        c = self.cell(row0, 0, 1, "배경색", pad=(0, 0))
        self.btn_bg = self.color_button(c, self.v_bgcolor, "배경색", "000000")
        # v1.4.9 — 좁은 칸·큰 글꼴에서도 잘리지 않게 여백을 줄이고 폭에 맞춰 줄바꿈
        _note = tk.Label(c, text="(검정 배경에서)", bg=CARD, fg=MUTED, font=(FONT_NAME, 10),
                         justify="left", wraplength=84)
        _note.pack(side="left", padx=(2, 0))

        row1 = self.orow(body, 1, 3, key="bg1")
        c = self.cell(row1, 0, 0, "원본 확대 (%)")
        ttk.Spinbox(c, from_=100, to=300, increment=10, width=6, textvariable=self.v_zoom,
                    font=F_INPUT).pack(side="left")
        c = self.cell(row1, 0, 1, "가로 이동 (%)")
        ttk.Spinbox(c, from_=-100, to=100, increment=5, width=6, textvariable=self.v_hpan,
                    font=F_INPUT).pack(side="left")
        c = self.cell(row1, 0, 2, "원본 세로 이동 (%)", pad=(0, 0))
        ttk.Spinbox(c, from_=-100, to=100, increment=5, width=6, textvariable=self.v_vpan,
                    font=F_INPUT).pack(side="left")

        row2 = self.orow(body, 2, 3, key="bg2")
        c = self.cell(row2, 0, 0, "위 자르기 (%)")
        ttk.Spinbox(c, from_=0, to=45, increment=1, width=5, textvariable=self.v_crop_t,
                    font=F_INPUT).pack(side="left")
        c = self.cell(row2, 0, 1, "아래 자르기 (%)")
        ttk.Spinbox(c, from_=0, to=45, increment=1, width=5, textvariable=self.v_crop_b,
                    font=F_INPUT).pack(side="left")
        c = self.cell(row2, 0, 2, "영상 위치 (px)", pad=(0, 0))
        ttk.Spinbox(c, from_=-900, to=900, increment=10, width=7, textvariable=self.v_vshift,
                    font=F_INPUT).pack(side="left")

        row3 = self.orow(body, 3, 1, key="bg3")
        c = self.cell(row3, 0, 0, "배경 사진 (사진 배경)", pad=(0, 0))
        line = tk.Frame(c, bg=CARD)
        line.pack(fill="x")
        ttk.Button(line, text="사진 선택", command=self.pick_bg_image).pack(side="right", padx=(6, 0))
        ttk.Button(line, text="✕", width=3,
                   command=lambda: self.v_bgimage.set("")).pack(side="right", padx=(4, 0))
        ttk.Entry(line, textvariable=self.v_bgimage, font=F_INPUT, width=6).pack(
            side="left", fill="x", expand=True)
        return body



    def _card_title(self, host=None):
        body = self.card(host if host is not None else self.left, "제목 모양",
                         "제목을 적으면 미리보기·유튜브 제목에 바로 반영")
        # 제목 글자 + 제목 넣기 칸을 한 줄에 (구간 카드에서 [+ 추가] 하면 이 제목이 함께 들어감)
        top = tk.Frame(body, bg=CARD)
        top.grid(row=0, column=0, columnspan=8, sticky="ew", pady=(0, 8))
        uw.BigCheck(top, text="제목 넣기", variable=self.v_title, bg=CARD, fg=TEXT,
                    font=F_BODY).pack(side="left")
        tk.Label(top, text="제목", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left", padx=(14, 6))
        self.e_title = ttk.Entry(top, textvariable=self.v_job_title, font=F_BIG)
        self.e_title.pack(side="left", fill="x", expand=True)
        self.e_title.bind("<Return>", lambda _e: self.add_item())

        row1 = self.orow(body, 1, 1, key="t1")
        c = self.cell(row1, 0, 0, "글꼴", pad=(0, 0))
        line_a = tk.Frame(c, bg=CARD)
        line_a.pack(fill="x")
        # v1.4.6 — 단추를 먼저 오른쪽에 붙여 좁은 칸에서도 찌그러지지 않게
        ttk.Button(line_a, text="↻", width=3, command=self.refresh_fonts).pack(side="right", padx=(6, 0))
        ttk.Button(line_a, text="다른 글꼴…",
                   command=lambda: self.pick_font(self.v_tfont, "제목")).pack(side="right", padx=(8, 0))
        self.cb_tfont = ttk.Combobox(line_a, textvariable=self.v_tfont, values=list(self.fonts),
                                     state="readonly", font=F_BODY, width=8)
        self.cb_tfont.pack(side="left", fill="x", expand=True)
        line_b = tk.Frame(c, bg=CARD)
        line_b.pack(fill="x", pady=(6, 0))
        ttk.Button(line_b, text="무료 글꼴 더 받기", command=self.open_font_store).pack(side="left")

        row2 = self.orow(body, 2, 4, key="t2")
        c = self.cell(row2, 0, 0, "크기")
        ttk.Combobox(c, textvariable=self.v_tsize, width=6, font=F_BODY,
                     values=["자동", "80", "100", "120", "140", "160", "180", "200"]).pack(
            side="left", fill="x", expand=True)
        c = self.cell(row2, 0, 1, "가로폭 (%)")
        ttk.Spinbox(c, from_=40, to=100, increment=1, width=5, textvariable=self.v_tratio,
                    font=F_INPUT).pack(side="left", fill="x", expand=True)
        c = self.cell(row2, 0, 2, "글자색")
        self.btn_tcolor = self.color_button(c, self.v_tcolor, "제목 글자색", "2BFF2B")
        c = self.cell(row2, 0, 3, "위치 (px)", pad=(0, 0))
        ttk.Combobox(c, textvariable=self.v_ty, width=7, font=F_BODY,
                     values=["자동", "240", "300", "400", "500", "600"]).pack(
            side="left", fill="x", expand=True)
        return body

    def _card_subtitle(self, host=None):
        body = self.card(host if host is not None else self.left, "말자막 모양")
        top = tk.Frame(body, bg=CARD)
        top.grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 8))
        # 긴 글씨 두 개는 줄을 나눠 놓는다 — 좁은 칸에서도 글자가 잘리지 않게
        uw.BigCheck(top, text="말자막 넣기 (끄면 음성 인식 없이 빠르게 제작)",
                    variable=self.v_sub, bg=CARD, fg=TEXT, font=F_BODY).pack(side="top", anchor="w")
        uw.BigCheck(top, text="반응형 (말하는 단어 강조 + 톡 나타나기)", variable=self.v_react,
                    bg=CARD, fg=TEXT, font=F_BODY).pack(side="top", anchor="w", pady=(0, 2))
        # v1.5.5 — 음성 엔진 (Whisper 기본 / Cohere 2.0 / 2.0 Nano)
        erow = tk.Frame(top, bg=CARD)
        erow.pack(side="top", anchor="w", pady=(4, 0))
        tk.Label(erow, text="음성 엔진", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        _narrow = str(getattr(self, "layout", "2")) == "3"
        self._engine_narrow = _narrow
        self.v_engine.set(cohere_stt.cb_label(self.engine_key(), _narrow))
        self.cb_engine = ttk.Combobox(erow, textvariable=self.v_engine, state="readonly",
                                      width=(22 if _narrow else 34), font=F_BODY,
                                      values=cohere_stt.cb_labels(_narrow))
        self.cb_engine.pack(side="left", padx=(8, 0))
        self.cb_engine.bind("<<ComboboxSelected>>", lambda _e: self.on_engine())
        # [환경 설치]/[환경 확인] — Cohere 를 고를 때만 보입니다
        self._cohere_btns = tk.Frame(top, bg=CARD)
        self._cohere_btns.pack(side="top", anchor="w", pady=(3, 0))
        self.b_cohere_install = ttk.Button(self._cohere_btns, text="Cohere 환경 설치",
                                           command=self.install_cohere_env)
        self.b_cohere_install.pack(side="left")
        ttk.Button(self._cohere_btns, text="환경 확인",
                   command=self.check_cohere_env).pack(side="left", padx=(6, 0))
        self._cohere_btns.pack_forget()
        # v1.4.1 — 어떤 모델을 쓰는지 보이고, 직접 고를 수 있게 되살림
        mrow = tk.Frame(top, bg=CARD)
        mrow.pack(side="top", anchor="w", pady=(4, 2))
        # v1.4.6 — 3단(좁은 칸)이면 [⬇ 모델 받기] 를 드롭다운 아래 줄로
        _narrow = str(getattr(self, "layout", "2")) == "3"
        mline = tk.Frame(mrow, bg=CARD) if _narrow else mrow
        if _narrow:
            mline.pack(side="top", anchor="w")
        self.l_model_caption = tk.Label(mline, text="음성 인식 모델", bg=CARD, fg=TEXT, font=F_BOLD)
        self.l_model_caption.pack(side="left")
        self.cb_model = ttk.Combobox(mline, textvariable=self.v_model, width=14, font=F_BODY,
                                     values=list(sm.MODEL_CHOICES))
        self.cb_model.pack(side="left", padx=(8, 6))
        self.cb_model.bind("<<ComboboxSelected>>",
                           lambda _e: self.refresh_model_note(save=True))
        if _narrow:
            self._shorts_model_btnrow = tk.Frame(mrow, bg=CARD)
            self._shorts_model_btnrow.pack(side="top", anchor="w", pady=(3, 0))
            mline = self._shorts_model_btnrow
        self.b_model_dl = ttk.Button(mline, text="⬇ 모델 받기",
                                     command=lambda: self.start_model_download(
                                         self.v_model.get().strip()))
        self.b_model_dl.pack(side="left")
        # 내려받는 동안에만 보이는 [취소] (v1.4.4)
        self.b_model_cancel = ttk.Button(mline, text="취소", width=5,
                                         command=self.cancel_model_download)
        # 상태 줄은 아래에 따로 — 좁은 카드에서도 글자가 잘리지 않게 (v1.4.2)
        self.l_model_note = tk.Label(top, text="", bg=CARD, fg=MUTED, font=F_SMALL,
                                     anchor="w", justify="left", wraplength=380)
        self.l_model_note.pack(side="top", anchor="w", pady=(2, 0))
        uw.bind_wrap(self.l_model_note, margin=60, lo=240)
        self.refresh_model_note()

        row1 = self.orow(body, 1, 2, key="s1")
        c = self.cell(row1, 0, 0, "모양")
        cb = ttk.Combobox(c, textvariable=self.v_sstyle, values=list(STYLE_LABELS.values()),
                          width=18, state="readonly", font=F_BODY)
        cb.pack(side="left", fill="x", expand=True)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.on_sub_style())
        c = self.cell(row1, 0, 1, "글꼴", pad=(0, 0))
        ttk.Button(c, text="다른 글꼴…",
                   command=lambda: self.pick_font(self.v_sfont, "자막")).pack(side="right", padx=(8, 0))
        self.cb_sfont = ttk.Combobox(c, textvariable=self.v_sfont, values=list(self.fonts),
                                     width=8, state="readonly", font=F_BODY)
        self.cb_sfont.pack(side="left", fill="x", expand=True)

        row2 = self.orow(body, 2, 4, key="s2")
        c = self.cell(row2, 0, 0, "크기 (px)")
        ttk.Combobox(c, textvariable=self.v_ssize, width=5, font=F_BODY,
                     values=["40", "48", "52", "56", "64", "72", "80"]).pack(
            side="left", fill="x", expand=True)
        c = self.cell(row2, 0, 1, "글자색")
        self.btn_scolor = self.color_button(c, self.v_scolor, "자막 글자색", "000000")
        c = self.cell(row2, 0, 2, "바·박스색")
        self.btn_sbar = self.color_button(c, self.v_sbar, "자막 바·박스 색", "FFFFFF")
        c = self.cell(row2, 0, 3, "강조색", pad=(0, 0))
        self.btn_shi = self.color_button(c, self.v_shi, "말하는 단어 강조색", "E8251F")

        row3 = self.orow(body, 3, 3, key="s3")
        c = self.cell(row3, 0, 0, "영상 간격 (px)")
        ttk.Spinbox(c, from_=0, to=300, increment=10, width=5, textvariable=self.v_sgap,
                    font=F_INPUT).pack(side="left", fill="x", expand=True)
        c = self.cell(row3, 0, 1, "바 높이 (px)")
        self.sb_barh = ttk.Spinbox(c, from_=40, to=400, increment=5, width=5, textvariable=self.v_barh,
                                   font=F_INPUT)
        self.sb_barh.pack(side="left", fill="x", expand=True)
        c = self.cell(row3, 0, 2, "박스 여백 (px)", pad=(0, 0))
        self.sb_pad = ttk.Spinbox(c, from_=0, to=60, increment=2, width=4, textvariable=self.v_spad,
                                  font=F_INPUT)
        self.sb_pad.pack(side="left", fill="x", expand=True)
        return body

    def _card_options(self, host=None):
        body = self.card(host if host is not None else self.left, "옵션 · 성능")
        row0 = self.orow(body, 0, 3, key="o0")
        c = self.cell(row0, 0, 0, "가속")
        cb = ttk.Combobox(c, textvariable=self.v_accel, width=12, state="readonly", font=F_BODY,
                          values=["자동", "GPU", "CPU"])
        cb.pack(side="left", fill="x", expand=True)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.refresh_gpu())
        c = self.cell(row0, 0, 1, "영상 인코딩", pad=(0, 0))
        cb2 = ttk.Combobox(c, textvariable=self.v_encoder, width=16, state="readonly", font=F_BODY,
                           values=[ENCODER_AUTO, ENCODER_CPU])
        cb2.pack(side="left", fill="x", expand=True)
        cb2.bind("<<ComboboxSelected>>", lambda _e: self.refresh_gpu())

        row1 = self.orow(body, 1, 3, key="o1")
        uw.BigCheck(row1, text="제작 전 자막 확인·수정", variable=self.v_edit, bg=CARD, fg=TEXT,
                    font=F_BODY).grid(row=0, column=0, columnspan=3, sticky="w")
        uw.BigCheck(row1, text=".srt 저장", variable=self.v_srt, bg=CARD, fg=TEXT,
                    font=F_BODY).grid(row=1, column=0, columnspan=3, sticky="w")

        row2 = tk.Frame(body, bg=CARD)
        row2.grid(row=4, column=0, columnspan=8, sticky="ew")
        ttk.Button(row2, text="구성요소 설치", command=lambda: self.check_setup(ask=False)).pack(side="left")
        self.chk_open = uw.BigCheck(row2, text="완료되면 완성 폴더 열기", variable=self.v_open_done,
                                    bg=CARD, fg=TEXT, font=F_BODY)
        self.chk_open.pack(side="left", padx=(16, 0))
        return body

    def ensure_default_model(self):
        """기본 음성 인식 모델(large-v3-turbo)이 없으면 받아 둡니다 (v1.4.2 · v1.4.4 맥 MLX)

        검사·화면 캡처에서는 SHORTMAKER_NO_AUTOMODEL=1 로 끕니다.
        """
        import os as _os
        if _os.environ.get("SHORTMAKER_NO_AUTOMODEL"):
            return
        if getattr(self, "_model_checked", False):
            return
        self._model_checked = True
        try:
            if cohere_stt.is_cohere({"음성엔진": self.engine_key()}):   # v1.5.5 — Cohere 면 Whisper 모델 안 받음
                self.refresh_model_note()
                return
            st = self._model_state()
            if st["installed"]:
                self.refresh_model_note()
                return
            self.log(f"  · 기본 음성 인식 모델 '{st['model']}' 이(가) 아직 없어 내려받기를 시작합니다 "
                     f"({st['engine_label']}).")
            self.start_model_download(st["model"])
        except Exception as e:
            self.log(f"  ※ 모델 확인 중 오류: {e}")

    def _model_accel(self):
        """화면의 가속(자동/GPU/CPU) → 설정.ini 값"""
        try:
            return ACCEL_BACK.get(self.v_accel.get(), "자동")
        except Exception:
            return "자동"

    def _model_state(self, raw=None):
        """지금 모델·엔진의 실제 상태 (v1.4.4 — MLX 인지 CPU 인지 정확히)"""
        raw = self.v_model.get().strip() if raw is None else str(raw or "")
        return sm.model_state(raw, {"모델": raw, "가속": self._model_accel()})

    def log_engine_note(self):
        """시작할 때 실제 음성 인식 엔진을 진행 기록에 한 줄 (v1.4.4)

        맥에서 MLX 를 못 쓰면 그 이유(라이브러리 누락·오류)까지 보여 줍니다 —
        'GPU 라고 표시되는데 왜 느리지'를 사용자가 바로 알아볼 수 있게.
        """
        try:
            st = self._model_state()
            if cohere_stt.is_cohere({"음성엔진": self.engine_key()}):   # v1.5.5
                eng = cohere_stt.engine_note({"음성엔진": self.engine_key()}, allow_probe=False)
                self.log(f"  · 음성 인식 엔진: {eng['label']} · {eng['model']} · {eng['beam_text']}")
                if eng.get("reason"):
                    self.log(f"     ↳ {eng['reason']}")
                return
            self.log(f"  · 음성 인식 엔진: {st['engine_label']} · {st['model']} · {st['beam_text']}"
                     f" · {st['label']}")
            if st.get("reason"):
                self.log(f"     ↳ {st['reason']}")
        except Exception:
            pass

    def engine_key(self):
        """화면에서 고른 음성 엔진 — whisper / cohere / cohere-nano (v1.5.5)"""
        try:
            return cohere_stt.key_of(self.v_engine.get())
        except Exception:
            return "whisper"

    def on_engine(self, save=True):
        """음성 엔진을 바꿈 — 설정.ini [자막] 에 바로 저장하고 안내 줄을 바꿉니다"""
        try:
            key = self.engine_key()
            self.v_engine.set(cohere_stt.cb_label(key, getattr(self, "_engine_narrow", False)))
            self.log(f"  · 음성 엔진: {cohere_stt.LABEL[key]}"
                     + ("" if key == "whisper" else " — 기사 힌트 프롬프트 미지원 · CUDA GPU 권장"))
            if save:
                try:
                    sm.save_speech_engine(key)
                except Exception as e:
                    self.log(f"  ※ 설정.ini 에 음성 엔진을 저장하지 못했습니다: {e}")
                self.save_state()
            self.refresh_model_note()
            try:
                if self.land_panel is not None:
                    self.land_panel.sync_engine(self.v_engine.get())
            except Exception:
                pass
        except Exception as e:
            self.log(f"  ※ 음성 엔진 변경 중 오류: {e}")

    def install_cohere_env(self):
        """[Cohere 환경 설치] — torch·transformers(main)·torchaudio 를 venv 에 받습니다

        (사용자 PC 의 홈 폴더에 한 번만 설치 — 프로그램 안에는 묶지 않습니다)
        """
        if getattr(self, "_cohere_install", None) is not None:
            messagebox.showinfo("Cohere 환경", "이미 설치 중입니다 — 진행 기록을 봐 주세요.")
            return
        vd = cohere_stt.venv_dir()
        size = cohere_stt.MODEL_SIZE_GB.get(self.engine_key(), "수 GB")
        if not messagebox.askyesno(
                "Cohere 환경 설치",
                "Cohere 음성 인식을 쓰려면 torch·transformers 최신판을 한 번 받아야 합니다.\n\n"
                f"· 설치 위치: {vd}\n· 내려받는 양: 약 2~3GB (처음 한 번, 몇 분~십여 분)\n"
                f"· 모델 무게 {size} 는 첫 인식 때 따로 받습니다.\n\n지금 설치할까요?"):
            return
        self._cohere_install = {"stop": threading.Event()}
        self.b_cohere_install.configure(text="설치 중… (진행 기록)")
        self.log(f"━━ Cohere 환경 설치 시작 — {vd}")

        def done(res):
            def ui():
                self._cohere_install = None
                try:
                    self.b_cohere_install.configure(text="Cohere 환경 설치")
                except Exception:
                    pass
                if res.get("ok"):
                    self.log(f"✔ Cohere 환경 준비 완료 — {cohere_stt.describe({'음성엔진': self.engine_key()})}")
                else:
                    self.log(f"✖ Cohere 환경 설치 실패: {res.get('error') or ''}")
                self.refresh_model_note()
            try:
                self.q.put(("call", ui))
            except Exception:
                pass
        cohere_stt.install_async(say=self.log, done=done, should_stop=self._cohere_install["stop"].is_set)

    def _later(self, fn):
        """다른 스레드 → 화면 스레드에서 fn 실행"""
        try:
            self.q.put(("call", fn))
        except Exception:
            pass

    def check_cohere_env(self):
        """[환경 확인] — 설치된 torch·transformers 를 새로 확인합니다 (v1.5.5)"""
        cohere_stt.check_env(force=True)
        self.refresh_model_note()
        self.log("  · " + cohere_stt.describe({"음성엔진": self.engine_key()}))

    def refresh_model_note(self, save=False):
        """지금 어떤 모델이 어느 엔진으로 도는지 + 받아져 있는지 한 줄로 (v1.4.4)"""
        try:
            if cohere_stt.is_cohere({"음성엔진": self.engine_key()}):
                self._show_cohere_note(save=save)
                return
            self._show_whisper_ui()
            raw = self.v_model.get().strip()
            st = self._model_state(raw)
            pick = "자동" if raw.lower() in sm.AUTO_WORDS else "직접 선택"
            line = (f"지금: {st['model']} · {pick}\n"
                    f"{st['engine_label']} · {st['beam_text']}\n"
                    f"{st['label']}")
            if st.get("reason"):
                line += f"\n   ↳ {st['reason']}"
            self.l_model_note.configure(text=line, fg=(GO if st["installed"] else ACCENT))
            try:
                self.b_model_dl.configure(
                    text=("⬇ 다시 받기" if getattr(self, "_model_failed", False) else "⬇ 모델 받기"))
            except Exception:
                pass
            if save:
                self.save_state()
                try:                    # 고른 모델을 설정.ini [자막] 에도 남깁니다 (v1.4.2)
                    sm.save_model_setting(raw or "자동")
                except Exception as e:
                    self.log(f"  ※ 설정.ini 에 모델을 저장하지 못했습니다: {e}")
            try:
                if self.land_panel is not None:
                    self.land_panel.refresh_model_note()
                    self.land_panel.refresh_model_buttons()
            except Exception:
                pass
        except Exception:
            pass

    def _show_whisper_ui(self):
        """Cohere → Whisper 로 돌아왔을 때 모델 칸·[모델 받기]를 되살립니다 (v1.5.5)"""
        try:
            self.cb_model.configure(state="normal")
        except Exception:
            pass
        try:
            self.l_model_caption.configure(text="음성 인식 모델")
        except Exception:
            pass
        try:
            if not self.b_model_dl.winfo_ismapped():
                self.b_model_dl.pack(side="left")
        except Exception:
            pass
        try:
            self._cohere_btns.pack_forget()
        except Exception:
            pass

    def _show_cohere_note(self, save=False):
        """Cohere 를 고를 때의 안내 — 환경·모델·GPU 상태 (v1.5.5)"""
        key = self.engine_key()
        rows = cohere_stt.status_lines({"음성엔진": key}, allow_probe=False)
        if not rows:
            return
        if cohere_stt.cached_env() is None:      # 처음이면 뒤에서 확인하고 다시 그립니다
            cohere_stt.probe_async(done=lambda: self._later(self.refresh_model_note))
        head, ok, tail = rows
        try:
            self.l_model_note.configure(text=f"{head}\n{tail}", fg=(GO if ok else ACCENT))
        except Exception:
            pass
        try:
            self.cb_model.configure(state="disabled")
            self.b_model_dl.pack_forget()
        except Exception:
            pass
        try:
            self.l_model_caption.configure(text="Whisper 모델 (Cohere 는 쓰지 않음)")
        except Exception:
            pass
        try:
            if not self._cohere_btns.winfo_ismapped():
                self._cohere_btns.pack(side="top", anchor="w", pady=(3, 0))
        except Exception:
            pass
        if save:
            self.save_state()
            try:
                sm.save_speech_engine(key)
            except Exception as e:
                self.log(f"  ※ 설정.ini 에 음성 엔진을 저장하지 못했습니다: {e}")
        try:
            if self.land_panel is not None:
                self.land_panel.refresh_model_note()
                self.land_panel.refresh_model_buttons()
        except Exception:
            pass

    def _show_model_cancel(self, show):
        """내려받는 동안만 [취소] 단추를 보인다 (쇼츠·가로 탭 둘 다)"""
        for btn in (getattr(self, "b_model_cancel", None),
                    getattr(self, "_model_cancel_btn", None)):
            if btn is None:
                continue
            try:
                if show:
                    btn.pack(side="left", padx=(6, 0))
                else:
                    btn.pack_forget()
            except Exception:
                pass

    def cancel_model_download(self):
        """[취소] — 지금 받는 파일이 끝나는 대로 멈춥니다 (이어받기 가능)"""
        stop = getattr(self, "_model_dl_stop", None)
        if stop is None or not getattr(self, "_model_dl", None):
            return
        stop.set()
        self.log("  · 모델 내려받기 취소를 요청했습니다 — 지금 받는 파일이 끝나면 멈춥니다.")
        try:
            self.l_model_note.configure(text="취소 요청 — 잠시 기다려 주세요…")
        except Exception:
            pass

    # ------------------------------------------------------------ 모델 내려받기 (v1.4.2)
    def start_model_download(self, raw=None, panel=None):
        """[⬇ 모델 받기] — 진행률(%)·속도·남은 시간·[취소]와 함께 내려받습니다 (v1.4.4)

        맥 Apple Silicon 에서는 실제로 돌 엔진(MLX)의 모델을 받습니다.
        실패하면 이유를 한국어로 진행 기록에 남기고 [⬇ 다시 받기]로 이어받을 수 있게 합니다.
        """
        st = self._model_state(raw)
        name = st["model"]
        if name not in sm.MODEL_NAMES:
            self.log(f"  ※ 알 수 없는 모델입니다: {name}")
            return
        if getattr(self, "_model_dl", None):
            self.log(f"  · {self._model_dl} 모델을 이미 받는 중입니다 — 끝나기를 기다리거나 [취소]를 누르세요.")
            self._show_model_cancel(True)
            return
        if st["installed"]:
            self.log(f"  · '{name}' 모델은 이미 받아져 있습니다 ({st['mb']}MB · {st['engine_label']}) "
                     "— 바로 쓸 수 있습니다.")
            self.refresh_model_note()
            return
        self._model_dl = name
        self._model_dl_stop = threading.Event()
        self._model_dl_last = (time.time(), 0)
        self._model_dl_bucket = -1
        self._model_dl_speed = 0.0
        self._model_dl_total = int(st["size_mb"] or 0)
        self._model_dl_mlx = (st["engine"] == "mlx")
        self._model_failed = False
        self._show_model_cancel(True)
        self.log(f"━━ 음성 인식 모델 '{name}' 내려받기 시작 — {st['engine_label']} · {st['size_text']}"
                 + (f" · {st['repo']}" if st.get("repo") else ""))
        self.log("  · 받는 동안 [취소]로 멈출 수 있습니다 (이미 받은 부분은 남아 다음에 이어받습니다).")
        try:
            self.l_model_note.configure(text=f"{name} 모델 내려받는 중… 0%")
        except Exception:
            pass
        stop = self._model_dl_stop
        mlx = self._model_dl_mlx

        def work():
            def prog(mb):
                self.q.put(("model_dl_prog", (name, int(mb))))
            try:
                if mlx:
                    sm.download_mlx_model(name, on_progress=prog, should_stop=stop.is_set)
                else:
                    sm.download_model(name, on_progress=prog, should_stop=stop.is_set)
                self.q.put(("model_dl_done", (name, None)))
            except Exception as e:
                self.q.put(("model_dl_done", (name, str(e))))

        threading.Thread(target=work, daemon=True).start()

    def on_model_progress(self, name, mb):
        """내려받기 진행 — %·받은 양·속도·남은 시간을 한 줄로 (v1.4.4)"""
        total = int(getattr(self, "_model_dl_total", 0) or 0)
        now = time.time()
        t_last, mb_last = getattr(self, "_model_dl_last", (now, mb))
        dt = now - t_last
        speed = getattr(self, "_model_dl_speed", 0.0)
        if dt >= 0.6:
            speed = max(0.0, (mb - mb_last) / dt)
            self._model_dl_last = (now, mb)
            self._model_dl_speed = speed
        pct = int(min(100, mb * 100 / total)) if total else 0
        eta = int((total - mb) / speed) if (speed > 0.1 and total > mb) else 0
        bits = [f"{name} 모델 내려받는 중… {pct}%",
                f"{mb}MB" + (f" / {total}MB" if total else "")]
        if speed > 0.05:
            bits.append(f"{speed:.1f}MB/s")
        if eta:
            bits.append(f"남은 약 {eta // 60}분 {eta % 60}초" if eta >= 60 else f"남은 약 {eta}초")
        text = " · ".join(bits)
        try:
            self.l_model_note.configure(text=text)
        except Exception:
            pass
        try:
            if self.land_panel is not None:
                self.land_panel.l_model_note.configure(text=text)
        except Exception:
            pass
        bucket = pct // 10
        if bucket != getattr(self, "_model_dl_bucket", -1):
            self._model_dl_bucket = bucket
            self.log(f"  · {text}")

    def on_model_done(self, name, error):
        self._model_dl = None
        self._model_dl_speed = 0.0
        self._show_model_cancel(False)
        if error:
            self._model_failed = True
            if "취소" in str(error):
                self.log("  · 모델 내려받기를 취소했습니다 — 받던 파일은 남아 있어 다음에 이어받습니다.")
            else:
                self.log(f"✖ 모델 내려받기 실패: {sm.describe_download_error(error)}")
                self.log("  ↳ [⬇ 다시 받기]를 누르면 받던 데서 이어받습니다.")
            self.refresh_model_note()
            return
        self._model_failed = False
        st = self._model_state(name)
        self.log(f"✔ '{name}' 모델 준비 완료 ({st['mb']}MB · {st['engine_label']}) "
                 "— 이제 이 모델로 음성 인식을 합니다.")
        self.refresh_model_note()

    def _card_preview(self, parent):
        outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
        outer.pack(fill="x", padx=1, pady=(0, 11))
        head = tk.Frame(outer, bg=CARD_HEAD)
        head.pack(fill="x")
        tk.Label(head, text="■ 미리보기", bg=CARD_HEAD, fg=HEAD, font=F_HEAD).pack(
            side="left", padx=(13, 0), pady=(8, 7))
        # v1.4.6 — 좁은 칸에서는 폭이 모자랄 때만 단추가 아래 줄로 (FlowRow)
        #   v2.1.5 — 2단에서도 머리 줄이 좁아지면 '크게 보기' 가 잘렸습니다.
        #   제목 줄과 단추 줄을 **위아래로** 나누고 단추는 FlowRow 로 — 카드 폭 전체를
        #   쓰므로 어떤 폭에서도 글자가 온전하고, 좁으면 스스로 아래 줄로 내려갑니다.
        _narrow = (str(getattr(self, "layout", "2")) == "3")
        if self.mode == "land":
            # 16:9 는 단추가 셋(크기·크게·1초 넘김) — 제목 줄과 나눠 폭을 넓게 씁니다
            btnhost = uw.FlowRow(outer, gap=4, bg=CARD_HEAD, line_gap=4)
            btnhost.pack(fill="x", padx=(10, 4), pady=(2, 4))
        else:
            # 쇼츠·썸네일·유튜브는 단추가 둘 — 머리 줄 안에 두어 미리보기 높이를 지킵니다
            btnhost = uw.FlowRow(head, gap=4, bg=CARD_HEAD, line_gap=3)
            btnhost.pack(side="right", fill="x", expand=True, pady=3)
        _side = "left"

        def _pbtn(text, cmd):
            b = ttk.Button(btnhost, text=text, command=cmd, cursor="hand2")
            btnhost.add(b)          # v2.1.5 — 언제나 FlowRow (좁으면 아래 줄로)
            return b
        _pbtn(("크기" if _narrow else "◀ 크기 ▶"), self.cycle_preview_zoom)
        _pbtn(("크게" if _narrow else "크게 보기"), self.preview_big)
        if self.mode == "land":
            # v1.4.2 — 1초 넘김은 머리 줄로 (조작부는 3줄로 깔끔하게)
            self.b_play = uw.make_button(btnhost, text=("1초" if _narrow else "1초 넘김"),
                                         command=self.toggle_land_play,
                                         relief="flat", bd=0, highlightthickness=1,
                                         highlightbackground=CARD_LINE, bg=CARD_HEAD, fg=TEXT,
                                         activebackground="#dbe7f7", cursor="hand2",
                                         font=(FONT_NAME, 11), padx=8, pady=3, tk_module=tk)
            btnhost.add(self.b_play)
        self.pv_hint = tk.Label(head,
                                text=("" if _narrow else
                                      ("↔ 끌기" if self.layout == "3" else "↕ 끌기")),
                                bg=CARD_HEAD, fg=MUTED, font=(FONT_NAME, 10))
        if not _narrow:
            self.pv_hint.pack(side="left", padx=(6, 4), pady=(10, 2))
            # v2.0.1 — 머리 줄이 꽉 차면 '↕ 끌기' 가 잘리지 않게 접어 둔다
            self._auto_wrap(self.pv_hint)
        self._wrap_right.append(self.pv_hint)
        tk.Frame(outer, bg=CARD_LINE, height=1).pack(fill="x")

        hold = tk.Frame(outer, bg=PREVIEW_BG, width=self.pv_w + 2, height=self.pv_h + 2)
        hold.pack(pady=(2, 6))
        hold.pack_propagate(False)
        self.pv_hold = hold
        # v2.1.5 — 좁은 칸에서도 글자가 잘리지 않게 짧은 안내 (준비되면 그림으로 바뀝니다)
        self.pv_label = tk.Label(hold, bg=PREVIEW_BG, fg="#8b96a3", font=F_BODY,
                                 text="미리보기 준비 중…", compound="center",
                                 justify="center", wraplength=max(120, self.pv_w - 24))
        self.pv_label.pack(fill="both", expand=True)
        hold.bind("<Configure>", lambda e: self.pv_label.configure(
            wraplength=max(120, int(e.width) - 24)), add="+")

        # v1.3.0 — 16:9 미리보기 아래 시간 탐색줄(±10초·±1초·시작/끝 보기·반영)
        # v1.4.6 — 가로 탭은 패널(구간 카드)이 나중에 만들어져, 그때 이 자리에 채웁니다
        self._nav_holder = tk.Frame(outer, bg=CARD)
        self._nav_holder.pack(fill="x")
        self._nav_built = False
        if self.mode == "land":
            self.root.after_idle(self.build_land_nav)
        elif self.mode == "shorts":
            try:
                self._build_shorts_nav(self._nav_holder)
                self._nav_built = True
            except Exception as e:
                self.pv_hint.configure(text=f"시간 탐색줄을 만들지 못했습니다: {e}")

        sum_lb = tk.Label(outer, textvariable=self.v_summary, bg=CARD, fg=TEXT, font=(FONT_NAME, 11),
                          anchor="w", justify="left", wraplength=380)
        sum_lb.pack(fill="x", padx=14)
        self._wrap_right.append(sum_lb)

        foot = uw.FlowRow(outer, gap=8)      # v1.4.6 — 좁으면 아래 줄로
        foot.pack(fill="x", padx=14, pady=(8, 12))
        foot.add(uw.BigCheck(foot, text="자동 미리보기", variable=self.v_autopv, bg=CARD, fg=TEXT,
                             font=F_BODY))
        foot.add(ttk.Button(foot, text="지금 그리기",
                            command=lambda: self.schedule_preview(force=True)))
        foot.add(ttk.Button(foot, text="🖼 썸네일", command=self.goto_thumb))
        return outer

    def toggle_land_play(self):
        """[1초 넘김] — 가로 탭 느린 재생 켜고 끄기"""
        try:
            if self.land_panel is not None:
                self.land_panel.toggle_play()
        except Exception:
            pass

    def cycle_preview_zoom(self):
        """[◀ 크기 ▶] — 칸을 끌지 않아도 누를 때마다 오른쪽(미리보기) 칸을 넓히고 좁힌다"""
        steps = [0.42, 0.52, 0.62, 0.72]
        if self.layout == "3":
            # 3단 — 2번 경계선을 옮겨 미리보기 칸을 넓히고 좁힌다
            stops = [0.60, 0.65, 0.70, 0.755]
            cur = self._s3()[1]
            nxt = next((v for v in stops if v > cur + 0.005), stops[0])
            pair = [min(self._s3()[0], max(0.20, nxt - 0.24)), nxt]
            if self.mode == "land":
                self.split3_land = pair
            else:
                self.split3 = pair
            self._place_sash()
            return
        cur = self.split_ratio
        self.split_ratio = next((s for s in steps if s > cur + 0.02), steps[0])
        self._place_sash()

    def _card_jobs_list(self, parent):
        body = self.card(parent, "제작 목록", "한 줄 = 쇼츠 1개")
        body.grid_columnconfigure(0, weight=1)
        ttk.Button(body, text="목록 비우기", command=lambda: self.cmd.delete("1.0", "end")).grid(
            row=0, column=0, sticky="e", pady=(0, 6))
        self.cmd = tk.Text(body, height=7 if self.layout == "3" else 4, font=F_BIG, undo=True, wrap="none", relief="solid", bd=1,
                           bg="#fbfcfe", fg=TEXT, insertbackground=TEXT, highlightthickness=1,
                           highlightbackground=LINE, padx=9, pady=6)
        self.cmd.grid(row=1, column=0, sticky="ew")
        return body

    def _card_log(self, parent):
        outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
        outer.pack(fill="both", expand=True, padx=1, pady=(0, 11))
        head = tk.Frame(outer, bg=CARD_HEAD)
        head.pack(fill="x")
        tk.Label(head, text="■ 진행 기록", bg=CARD_HEAD, fg=HEAD, font=F_HEAD).pack(
            side="left", padx=(13, 0), pady=(8, 7))
        ttk.Button(head, text="지우기", command=self.clear_log).pack(side="right", padx=(0, 10), pady=5)
        tk.Frame(outer, bg=CARD_LINE, height=1).pack(fill="x")
        self.logbox = ScrolledText(outer, height=7 if self.layout == "3" else 9, font=(FONT_NAME, 10), state="disabled", wrap="word",
                                   background="#171b21", foreground="#dfe6ee", relief="flat", bd=0,
                                   insertbackground="#dfe6ee", padx=9, pady=7)
        self.logbox.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        return outer

    def _go_button(self, parent, text, command):
        """[제작 시작] 같은 큰 강조 단추 — 맥에서는 색이 그대로 보이게 (v1.5.2)

        맥(Aqua Tk)은 ttk 스타일의 배경색을 무시해 흰 바탕에 흰 글씨가 되곤 합니다.
        그래서 맥에서는 Label 로 그리는 FlatButton 을 씁니다(색·글씨 그대로).
        """
        try:
            mac = (sys.platform == "darwin")
        except Exception:
            mac = False
        if mac:
            return uw.FlatButton(parent, text=text, command=command, bg=GO, fg="#ffffff",
                                 activebackground=GO_HOVER, activeforeground="#ffffff",
                                 font=F_GO, padx=28, pady=13)
        return ttk.Button(parent, text=text, style="Go.TButton", command=command)

    def _bottombar(self):
        host = self._view_host if self._view_host is not None else self.root
        bar = tk.Frame(host, bg=BG)
        bar.pack(fill="x", side="bottom", padx=10, pady=(0, 10))
        self.bottombar = bar
        if self.mode == "land":
            self.b_go = self._go_button(bar, "▶  16:9 제작 시작", self._start_land)
        elif self.mode == "thumb":
            self.b_go = self._go_button(bar, "💾  썸네일 저장", self._save_thumb)
        elif self.mode == "yt":
            self.b_go = self._go_button(bar, "📺  유튜브 연결", self.youtube_connect)
        else:
            self.b_go = self._go_button(bar, "▶  제작 시작", self.start)
        self.b_go.pack(side="left")
        # v1.5.1 — 제작 시작 단추 바로 옆에 [유튜브 자동발행 ON/OFF] — 유튜브 탭 체크와 같은 값
        self.b_autopub = None
        if self.mode in ("shorts", "land"):
            # v1.5.2 — 맥에서도 배경색이 그대로 보이는 단추(맥=FlatButton, 윈도우=tk.Button)
            self.b_autopub = uw.make_button(
                bar, text="", font=(FONT_NAME, 12, "bold"), bd=0, relief="flat",
                padx=14, pady=8, cursor="hand2", command=self.toggle_auto_publish,
                tk_module=tk)
            self.b_autopub.pack(side="left", padx=(10, 0))
            self._paint_autopub()
        if self.mode == "thumb":
            self.b_stop = ttk.Button(bar, text="📺 유튜브 썸네일로 지정",
                                     command=self._thumb_for_upload)
            self.b_stop.pack(side="left", padx=(10, 0))
        elif self.mode == "yt":
            self.b_stop = ttk.Button(bar, text="연결 상태 새로고침",
                                     command=self.refresh_youtube)
            self.b_stop.pack(side="left", padx=(10, 0))
        else:
            self.b_stop = ttk.Button(bar, text="■ 중지", command=self.stop, state="disabled")
            self.b_stop.pack(side="left", padx=(10, 0))
        right = [("📁 완성 폴더", self.open_output_folder),
                 ("가이드", lambda: self.open_path(sm.배경폴더 / "가이드_1080x1920.png")),
                 ("설정.ini", lambda: self.open_path(sm.설정파일)),
                 ("사용법", lambda: self.open_path(sm.res_path("사용법.txt"))),
                 ("프리셋", lambda: self.open_path(sm.프리셋폴더))]
        if self.mode == "shorts":
            # v1.5.1 — ON/OFF 는 제작 시작 옆 큰 [유튜브 자동발행] 단추가 보여 줍니다.
            #   여기(오른쪽)는 유튜브 탭으로 가는 길만 남겨 서로 다른 말이 보이지 않게 합니다.
            right.insert(0, ("📺 유튜브 연결 탭", lambda: self.set_mode("yt")))
        if self.mode == "land":
            right = [("🖼 썸네일 만들기", self.goto_thumb), ("📁 완성 폴더", self.open_output_folder),
                     ("설정.ini", lambda: self.open_path(sm.설정파일)),
                     ("사용법", lambda: self.open_path(sm.res_path("사용법.txt")))]
        elif self.mode == "yt":
            right = [("🎬 쇼츠로", lambda: self.set_mode("shorts")),
                     ("🖥 가로영상으로", lambda: self.set_mode("land")),
                     ("설정.ini", lambda: self.open_path(sm.설정파일)),
                     ("사용법", lambda: self.open_path(sm.res_path("사용법.txt")))]
        elif self.mode == "thumb":
            right = [("📁 완성 폴더", self.open_output_folder),
                     ("🎬 쇼츠로", lambda: self.set_mode("shorts")),
                     ("설정.ini", lambda: self.open_path(sm.설정파일)),
                     ("사용법", lambda: self.open_path(sm.res_path("사용법.txt")))]
        # v1.5.1 — 오른쪽 단추 자리를 먼저 잡고, 남는 곳에 상태 줄·진행 막대를 (긴 AUTO 문구에 밀리지 않게)
        # v2.0.1 — 바로가기는 따로 틀에 담아, 자리가 모자라면 아래 줄로 내려 놓을 수 있게
        self._bottom_right_box = tk.Frame(bar, bg=BG)
        self._bottom_right_box.pack(side="right")
        self._bottom_right = []
        for text, cmd in right:
            b = ttk.Button(self._bottom_right_box, text=text, command=cmd)
            b.pack(side="right", padx=3)
            self._save_pack(b)
            self._bottom_right.append((text, b))
        self.l_status = tk.Label(bar, textvariable=self.v_status, bg=BG, fg=MUTED,
                                 font=F_BOLD, anchor="w")
        self.l_status.pack(side="left", padx=(14, 10))
        self.pb = ttk.Progressbar(bar, mode="indeterminate", length=150)
        self.pb.pack(side="left")
        # v2.0.1 — 좁은 창에서 상태 줄·진행 막대가 오므라들어 글자가 잘리던 것을 막습니다
        self._save_pack(self.l_status)
        self._save_pack(self.pb)
        bar.bind("<Configure>", self._on_bottombar_configure)
        # v2.0.1 — 상태 글자가 길어져도 단추를 밀어내지 않고 폭을 다시 맞춘다
        try:
            self.v_status.trace_add("write", lambda *a: self.root.after(40, self._refit_bars))
        except Exception:
            pass

    def _on_bottombar_configure(self, e):
        """아래 줄 — 폭이 모자라면 진행 막대·상태 글자를 차례로 접는다 (v2.0.1)"""
        w = int(getattr(e, "width", 0) or 0)
        if w < 200 or getattr(self, "_fitting", False):
            return
        self._fitting = True
        try:
            self._fit_bottombar(w)
        finally:
            self._fitting = False

    def _fit_bottombar(self, w):
        """아래 줄 — 모자라면 바로가기를 아래 줄로 내리고, 그래도 모자라면 진행 막대·상태를 접는다 (v2.0.1)"""
        btns = list(getattr(self, "_bottom_right", []))
        box = getattr(self, "_bottom_right_box", None)
        for _text, b in btns:                 # 다 편 상태에서 재기 시작
            self._pack_show(b, True)
        self._pack_show(getattr(self, "l_status", None), True)
        self._pack_show(getattr(self, "pb", None), True)
        if box is not None:
            try:                              # 먼저 한 줄(오른쪽)으로 — 상태 글자보다 먼저 자리를 잡게
                if box.pack_info().get("side") != "right":
                    box.pack_forget()
                    box.pack(side="right", before=getattr(self, "l_status", None))
            except Exception:
                pass

        def box_need():
            """바로가기 틀의 폭 — 틀 자체의 reqwidth 는 늦게 갱신되어 자식 폭을 더한다"""
            if box is None:
                return 0
            return sum(self._pack_w(ch) for ch in box.winfo_children())

        def same_row():
            try:
                return box is not None and box.pack_info().get("side") == "right"
            except Exception:
                return False

        def need():
            return (self._pack_w(getattr(self, "b_go", None))
                    + self._pack_w(getattr(self, "b_autopub", None))
                    + self._pack_w(getattr(self, "b_stop", None))
                    + (box_need() if same_row() else 0)
                    + self._pack_w(getattr(self, "l_status", None))
                    + self._pack_w(getattr(self, "pb", None))
                    + self.px(28))

        avail = int(w)
        if need() <= avail:
            return
        # 두 줄로 — 바로가기를 아래 줄에 깐다 (상태 글자·진행 막대는 그대로 둔다)
        if box is not None:
            try:
                box.pack_forget()
                first = self.bottombar.winfo_children()[0]
                box.pack(side="top", fill="x", pady=(6, 0), before=first)
            except Exception:
                pass
        if need() <= avail:
            return
        self._pack_show(getattr(self, "pb", None), False)
        if need() <= avail:
            return
        self._pack_show(getattr(self, "l_status", None), False)
        if need() <= avail:
            return
        # 그래도 모자라면 거의 안 쓰는 바로가기부터 접는다 (프리셋 → 가이드 → 사용법 → 설정.ini)
        for want in ("프리셋", "가이드", "사용법", "설정.ini"):
            for text, b in btns:
                if text == want:
                    self._pack_show(b, False)
                    if need() <= avail:
                        return

    # ------------------------------------------------------------ 탭별 바로가기
    def goto_thumb(self):
        """지금 영상으로 썸네일 만들기 — 썸네일 탭으로 옮기고 원본을 넘겨 준다"""
        src = ""
        if self.mode == "land" and self.land_panel is not None:
            src = self.land_panel.v["video"].get().strip()
        if not src:
            src = self.v_video.get().strip()
        self.set_mode("thumb")
        if self.thumb_panel is not None and src and Path(src).is_file():
            self.thumb_panel.v["kind"].set("video")
            self.thumb_panel.v["source"].set(src)
            self.thumb_panel.extract()

    def _start_land(self):
        if self.land_panel is not None:
            self.land_panel.start()

    def _save_thumb(self):
        if self.thumb_panel is not None:
            self.thumb_panel.save()

    def _thumb_for_upload(self):
        if self.thumb_panel is not None:
            self.thumb_panel.set_for_upload()

    # ------------------------------------------------------------ 유튜브 자동 업로드
    def _upload_bar(self):
        """제작 시작 버튼 바로 위 — 큰 체크박스 + 공개 설정 + #Shorts + 설명·태그 + 연결 상태"""
        self.ub_paint = []          # 켜고 끌 때 바탕색을 바꿀 위젯들
        self.ub_card = False
        outer = tk.Frame(self.root, bg=UB_BG_OFF, highlightbackground=UB_LINE_OFF, highlightthickness=1)
        outer.pack(fill="x", side="bottom", padx=10, pady=(0, 6))
        self.ub_outer = outer

        row0 = tk.Frame(outer, bg=UB_BG_OFF)
        row0.pack(fill="x", padx=14, pady=(9, 0))
        self.ub_paint += [outer, row0]

        self.chk_upload = uw.BigCheck(
            row0, text="📺 제작 완료 후 유튜브 자동 업로드", variable=self.v_yt,
            command=self.on_upload_toggle, bg=UB_BG_OFF, fg=TEXT,
            font=(FONT_NAME, 12, "bold"))
        self.chk_upload.pack(side="left")
        self.ub_paint.append(self.chk_upload)

        self.l_ub_state = tk.Label(row0, textvariable=self.v_yt_state, bg=UB_LINE_OFF, fg="#ffffff",
                                   font=(FONT_NAME, 10, "bold"), padx=9, pady=3)
        self.l_ub_state.pack(side="left", padx=(10, 18))

        self.l_ub_privacy = tk.Label(row0, text="공개", bg=UB_BG_OFF, fg=TEXT, font=F_BOLD)
        self.l_ub_privacy.pack(side="left")
        self.ub_paint.append(self.l_ub_privacy)
        self.cb_privacy = ttk.Combobox(row0, textvariable=self.v_privacy, width=14, state="readonly",
                                       font=F_BODY, values=list(PRIVACY_LABELS.values()))
        self.cb_privacy.pack(side="left", padx=(7, 14))
        uw.BigCheck(row0, text="#Shorts 태그 자동 추가", variable=self.v_hashtag, bg=UB_BG_OFF,
                    fg=TEXT, font=F_BODY).pack(side="left")
        uw.BigCheck(row0, text="수익 창출", variable=self.v_monetize, bg=UB_BG_OFF,
                    fg=TEXT, font=F_BODY).pack(side="left", padx=(12, 0))

        # 오른쪽 — 연결 상태 배지와 버튼
        ttk.Button(row0, text="인증키 발급 방법", command=self.youtube_help).pack(side="right", padx=(6, 0))
        ttk.Button(row0, text="유튜브 연결", command=self.youtube_connect).pack(side="right", padx=(6, 0))
        self.l_yt_badge = tk.Label(row0, textvariable=self.v_yt_badge, bg="#eef1f6", fg=MUTED,
                                   font=(FONT_NAME, 10, "bold"), padx=10, pady=4)
        self.l_yt_badge.pack(side="right", padx=(10, 4))

        row1 = tk.Frame(outer, bg=UB_BG_OFF)
        row1.pack(fill="x", padx=14, pady=(6, 0))
        self.ub_paint.append(row1)
        self.l_ub_desc = tk.Label(row1, text="유튜브 설명", bg=UB_BG_OFF, fg=TEXT, font=F_BOLD)
        self.l_ub_desc.pack(side="left", anchor="n", pady=(5, 0))
        self.ub_paint.append(self.l_ub_desc)
        self.txt_desc = tk.Text(row1, height=2, width=24, font=F_INPUT, wrap="word", relief="solid", bd=1,
                                bg="#ffffff", fg=TEXT, insertbackground=TEXT, highlightthickness=1,
                                highlightbackground=LINE, padx=8, pady=5)
        self.txt_desc.pack(side="left", fill="x", expand=True, padx=(8, 14))
        if self.yt_desc:
            self.txt_desc.insert("1.0", self.yt_desc)
        self.l_ub_tags = tk.Label(row1, text="태그", bg=UB_BG_OFF, fg=TEXT, font=F_BOLD)
        self.l_ub_tags.pack(side="left", anchor="n", pady=(5, 0))
        self.ub_paint.append(self.l_ub_tags)
        self.e_tags = ttk.Entry(row1, textvariable=self.v_tags, width=18, font=F_INPUT)
        self.e_tags.pack(side="left", anchor="n", padx=(8, 8), pady=(1, 0))
        ttk.Button(row1, text="설정.ini에 저장", command=self.save_yt_defaults).pack(side="left", anchor="n")
        self.b_publish = ttk.Button(row1, text="📤 유튜브 발행", style="Pub.TButton",
                                    command=self.youtube_publish)
        self.b_publish.pack(side="left", anchor="n", padx=(10, 0))

        self.l_ub_hint = tk.Label(
            outer, bg=UB_BG_OFF, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
            text=("제목은 위 '제작 목록'의 제목(없으면 파일 이름)을 그대로 씁니다  ·  "
                  "설명은 여러 줄 가능  ·  태그는 쉼표로 구분 (예: 쇼츠,부산,라디오)\n"
                  "이미 만든 쇼츠만 올리려면 — 오른쪽 '완성된 쇼츠' 목록에서 줄을 고르고 [📤 유튜브 발행] "
                  "(고르지 않으면 파일 선택창이 열립니다)"))
        self.l_ub_hint.pack(fill="x", padx=16, pady=(4, 9))
        self.ub_paint.append(self.l_ub_hint)

    def _card_upload(self, parent):
        """3단용 — 유튜브 자동 업로드·발행을 카드 하나로 (중간 칸에 놓임)"""
        self.ub_paint = []
        self.ub_card = True
        body = self.card(parent, "유튜브 자동 업로드", "켜면 제작이 끝나면 바로 올립니다")
        self.ub_outer = body.master

        row0 = tk.Frame(body, bg=CARD)
        row0.grid(row=0, column=0, columnspan=8, sticky="ew")
        self.chk_upload = uw.BigCheck(
            row0, text="📺 제작 완료 후 자동 업로드", variable=self.v_yt, command=self.on_upload_toggle,
            bg=CARD, fg=TEXT, font=(FONT_NAME, 12, "bold"))
        self.chk_upload.pack(side="left")
        self.l_ub_state = tk.Label(row0, textvariable=self.v_yt_state, bg=UB_LINE_OFF, fg="#ffffff",
                                   font=(FONT_NAME, 10, "bold"), padx=9, pady=3)
        self.l_ub_state.pack(side="left", padx=(10, 0))

        # v2.1.1 — FlowRow로: 좁은 3단 칸에서는 [수익 창출]이 아래 줄로 내려가 잘리지 않습니다.
        row1 = uw.FlowRow(body, gap=7)
        row1.grid(row=1, column=0, columnspan=8, sticky="ew", pady=(9, 0))
        self.l_ub_privacy = tk.Label(row1, text="공개", bg=CARD, fg=TEXT, font=F_BOLD)
        row1.add(self.l_ub_privacy)
        self.cb_privacy = ttk.Combobox(row1, textvariable=self.v_privacy, width=14, state="readonly",
                                       font=F_BODY, values=list(PRIVACY_LABELS.values()))
        row1.add(self.cb_privacy)
        row1.add(uw.BigCheck(row1, text="#Shorts 태그", variable=self.v_hashtag, bg=CARD, fg=TEXT,
                             font=F_BODY))
        row1.add(uw.BigCheck(row1, text="수익 창출", variable=self.v_monetize, bg=CARD, fg=TEXT,
                             font=F_BODY))

        row2 = tk.Frame(body, bg=CARD)
        row2.grid(row=2, column=0, columnspan=8, sticky="ew", pady=(9, 0))
        self.l_ub_desc = tk.Label(row2, text="설명", bg=CARD, fg=TEXT, font=F_BOLD)
        self.l_ub_desc.pack(side="left", anchor="n", pady=(5, 0))
        self.txt_desc = tk.Text(row2, height=2, width=24, font=F_INPUT, wrap="word", relief="solid", bd=1,
                                bg="#ffffff", fg=TEXT, insertbackground=TEXT, highlightthickness=1,
                                highlightbackground=LINE, padx=8, pady=5)
        self.txt_desc.pack(side="left", fill="x", expand=True, padx=(8, 0))
        if self.yt_desc:
            self.txt_desc.insert("1.0", self.yt_desc)

        row3 = tk.Frame(body, bg=CARD)
        row3.grid(row=3, column=0, columnspan=8, sticky="ew", pady=(8, 0))
        self.l_ub_tags = tk.Label(row3, text="태그", bg=CARD, fg=TEXT, font=F_BOLD)
        self.l_ub_tags.pack(side="left")
        self.e_tags = ttk.Entry(row3, textvariable=self.v_tags, font=F_INPUT)
        self.e_tags.pack(side="left", fill="x", expand=True, padx=(8, 8))
        ttk.Button(row3, text="설정.ini에 저장", command=self.save_yt_defaults).pack(side="left")

        row4 = tk.Frame(body, bg=CARD)
        row4.grid(row=4, column=0, columnspan=8, sticky="ew", pady=(10, 0))
        self.l_yt_badge = tk.Label(row4, textvariable=self.v_yt_badge, bg="#eef1f6", fg=MUTED,
                                   font=(FONT_NAME, 10, "bold"), padx=10, pady=4)
        self.l_yt_badge.pack(side="left")
        self.b_publish = ttk.Button(row4, text="📤 유튜브 발행", style="Pub.TButton",
                                    command=self.youtube_publish)
        self.b_publish.pack(side="right")

        row5 = tk.Frame(body, bg=CARD)
        row5.grid(row=5, column=0, columnspan=8, sticky="ew", pady=(8, 0))
        ttk.Button(row5, text="유튜브 연결", command=self.youtube_connect).pack(side="left")
        ttk.Button(row5, text="인증키 발급 방법", command=self.youtube_help).pack(side="left", padx=(6, 0))

        self.l_ub_hint = tk.Label(
            body, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
            text=("제목은 위 '제작 목록'의 제목(없으면 파일 이름)을 그대로 씁니다 · 설명은 여러 줄 가능\n"
                  "이미 만든 쇼츠만 올리려면 아래 '완성된 쇼츠' 목록에서 줄을 고르고 [📤 유튜브 발행]"))
        self.l_ub_hint.grid(row=6, column=0, columnspan=8, sticky="ew", pady=(7, 0))
        self._wrap_cur.append(self.l_ub_hint)

    def on_upload_toggle(self, quiet=False):
        """체크박스를 켜고 끌 때 카드 색·상태 문구를 바로 바꿈"""
        on = bool(self.v_yt.get())
        bg, line = (UB_BG_ON, UB_LINE_ON) if on else (UB_BG_OFF, UB_LINE_OFF)
        for w in getattr(self, "ub_paint", []):
            try:
                w.configure(bg=bg)
            except Exception:
                pass
        try:
            self.ub_outer.configure(bg=bg, highlightbackground=line, highlightthickness=3 if on else 1)
            self.chk_upload.configure(activebackground=bg, selectcolor="#ffffff")
        except Exception:
            pass
        self.v_yt_state.set("ON · 바로 업로드" if on else "OFF · 파일만 저장")
        try:
            self.l_ub_state.configure(bg=line, fg="#ffffff" if on else "#65717f",
                                      textvariable=self.v_yt_state)
        except Exception:
            pass
        if quiet:
            return
        if on:
            self.log("유튜브 자동 업로드 켬 — 제작이 끝나면 바로 올립니다.")
            self.refresh_youtube()
        else:
            self.log("유튜브 자동 업로드 끔 — 완성 파일만 저장합니다.")
        self.save_state()

    def yt_options(self):
        """지금 화면의 유튜브 칸 값 (제목은 여기가 아니라 제작 목록의 제목을 씀)"""
        return sm.youtube_options(self.settings())

    def refresh_review_list(self):
        """검토 필요 목록을 유튜브 연결 탭에 다시 그리기 (v1.5.0)"""
        panel = getattr(self, "yt_panel", None)
        fn = getattr(panel, "refresh_review", None)
        if callable(fn):
            try:
                fn()
            except Exception as e:
                try:
                    self.log(f"  ※ 검토 목록을 새로 고치지 못했습니다: {e}")
                except Exception:
                    pass

    def refresh_youtube(self):
        """유튜브 연결 상태를 배지에 표시 (인터넷 읽기라 따로 돌림)"""
        def work():
            try:
                import youtube_uploader as yu
                st = yu.state(sm.BASE)
            except Exception as e:
                st = {"ok": False, "state": "확인 실패", "label": "○ 확인 실패",
                      "detail": f"유튜브 상태를 확인하지 못했습니다: {e}"}
            self.q.put(("ytstate", st))
        threading.Thread(target=work, daemon=True).start()

    def apply_yt_state(self, st):
        state = str(st.get("state") or "")
        self.v_yt_badge.set(str(st.get("label") or "○ 확인 중"))
        bg_fg = {"연결됨": ("#e6f4ea", "#146c34"), "로그인 필요": ("#fdf0e3", "#a35400"),
                 "인증키 필요": ("#fdeaea", "#a02525"), "라이브러리 없음": ("#fdeaea", "#a02525")}
        color = bg_fg.get(state, ("#eef1f6", MUTED))
        try:
            self.l_yt_badge.configure(bg=color[0], fg=color[1])
        except Exception:
            pass
        before = str(self.yt_state.get("state") or "")
        self.yt_state = st
        if st.get("detail") and state != before:
            self.log("유튜브: " + str(st["detail"]))

    def install_youtube_key(self, src_path):
        """고른 인증키 파일 → 프로그램 폴더의 '유튜브_인증키.json' (v1.4.9)

        확인·복사는 youtube_uploader.install_client 가 합니다(검사에서 그대로 부를 수 있게).
        돌려주는 값: (성공, 안내문, 저장한 경로)
        """
        try:
            import youtube_uploader as yu
        except Exception as e:
            return False, f"유튜브 모듈을 불러오지 못했습니다:\n{e}", None
        ok, msg, dest = yu.install_client(src_path, sm.BASE)
        if ok:
            try:
                self.log(f"  · 유튜브 인증키를 넣었습니다: {dest}")
                self.refresh_youtube()
            except Exception:
                pass
        return ok, msg, dest

    def pick_youtube_key(self):
        """[📁 인증키 찾기] — 받아 둔 인증키 파일을 골라 바로 적용 (v1.4.9)"""
        home = Path.home()
        start = home / "Downloads"
        if not start.is_dir():
            start = home
        path = filedialog.askopenfilename(
            title="유튜브 인증키 파일 고르기 (client_secrets.json)",
            initialdir=str(start),
            filetypes=[("인증키 JSON", "*.json"), ("모든 파일", "*.*")])
        if not path:
            return
        ok, msg, dest = self.install_youtube_key(path)
        if ok:
            messagebox.showinfo("유튜브 인증키", msg)
        else:
            messagebox.showwarning("유튜브 인증키", msg)

    def youtube_help(self):
        steps = (
            "유튜브 자동 업로드 준비 (처음 한 번, 5분)\n\n"
            "1) https://console.cloud.google.com 접속 → 새 프로젝트 만들기\n"
            "2) [API 및 서비스] → [라이브러리] → 'YouTube Data API v3' → 사용 설정\n"
            "3) [사용자 인증 정보] → [사용자 인증 정보 만들기] → [OAuth 클라이언트 ID]\n"
            "     · 애플리케이션 유형: 데스크톱 앱 → 만들기 → JSON 다운로드\n"
            "4) 받은 파일 이름을 '유튜브_인증키.json' 으로 바꿔 프로그램 폴더에 넣기\n"
            f"     {sm.BASE}\n"
            "5) [OAuth 동의 화면] → 테스트 사용자에 본인 구글 계정 추가\n"
            "6) 창의 [유튜브 연결/확인] → 브라우저에서 로그인·허용 (한 번만)\n\n"
            "※ 미검수 상태의 앱은 '비공개(private)'로만 올라갑니다.\n"
            "   공개로 올리려면 구글 검수가 필요합니다 — 사용법.txt [유튜브 자동 업로드]에 자세히 적어 두었습니다.")
        if messagebox.askyesno("인증키 발급 방법", steps + "\n\n사용법.txt 를 열어 볼까요?"):
            self.open_path(sm.res_path("사용법.txt"))

    def install_youtube_libs(self):
        if not messagebox.askyesno("유튜브 업로드", "유튜브 업로드 라이브러리(약 30MB)를 지금 설치할까요?"):
            return False
        self.set_busy(True, "유튜브 라이브러리 설치 중…")
        model = self.v_model.get().strip() or "large-v3-turbo"

        def work():
            import bootstrap
            failed = bootstrap.run(["youtube"], model, lambda s: self.q.put(s))
            self.q.put(("setup", failed))
        threading.Thread(target=work, daemon=True).start()
        return True

    def youtube_connect(self):
        if self.busy:
            return
        try:
            import youtube_uploader as yu
        except Exception as e:
            messagebox.showerror("유튜브 연결", f"유튜브 모듈을 불러오지 못했습니다:\n{e}")
            return
        if not yu.is_installed():
            self.install_youtube_libs()
            return
        st = yu.state(sm.BASE)
        if not st.get("client"):
            if messagebox.askyesno("유튜브 연결",
                                   "먼저 인증키가 필요합니다.\n'유튜브_인증키.json' 을 프로그램 폴더에 넣은 뒤 다시 눌러 주세요.\n\n"
                                   "인증키 발급 방법을 볼까요?"):
                self.youtube_help()
            return
        if not messagebox.askyesno(
                "유튜브 연결",
                "브라우저가 열리면 구글 계정으로 로그인하고 [허용]을 눌러 주세요.\n"
                "(쇼츠를 올릴 수 있는 권한만 요청합니다 — 한 번만 하면 됩니다)\n\n지금 연결할까요?"):
            return
        self.set_busy(True, "유튜브 연결 중… (브라우저에서 로그인)")

        def work():
            try:
                st2 = yu.connect(sm.BASE, log=lambda m: self.q.put("  " + m))
                self.q.put(("ytstate", st2))
                self.q.put("유튜브 연결이 끝났습니다. 이제 자동 업로드를 쓸 수 있습니다.")
            except Exception as e:
                self.q.put(("ytstate", {"ok": False, "state": "로그인 필요", "label": "○ 로그인 필요",
                                         "detail": str(e)}))
                self.q.put(f"✖ 유튜브 연결 실패: {e}")
            finally:
                self.q.put(("ytbusy", False))
        threading.Thread(target=work, daemon=True).start()

    def save_yt_defaults(self):
        """설명·태그·공개 설정을 설정.ini [유튜브]에 저장 (다음 실행에도 그대로)"""
        try:
            p = sm.save_youtube_settings(self.yt_options())
        except Exception as e:
            messagebox.showerror("유튜브 설정", f"설정.ini에 저장하지 못했습니다:\n{e}")
            return
        self.save_state()
        self.log(f"유튜브 설명·태그·공개 설정을 설정.ini [유튜브]에 저장했습니다. ({p})")

    def auto_youtube_ready(self):
        """Auto 모드 시작 전 — 유튜브에 올릴 수 있는 상태인지 (아니면 안내만 하고 자르기만)"""
        try:
            import youtube_uploader as yu
            st = yu.state(sm.BASE)
        except Exception as e:
            st = {"ok": False, "state": "확인 실패", "detail": str(e)}
        try:
            self.apply_yt_state(st)
        except Exception:
            pass
        if st.get("ok"):
            return True
        self.log(f"※ Auto 모드: 유튜브에 올릴 수 없는 상태입니다 ({st.get('state')}) — "
                 "자르기까지만 하고, 완성 파일은 폴더에 남겨 둡니다")
        return False

    def ensure_youtube_ready(self):
        """자동 업로드를 켠 채 시작하기 전 — 올릴 수 없는 상태면 친절히 알리고 막음"""
        try:
            import youtube_uploader as yu
            st = yu.state(sm.BASE)
        except Exception as e:
            st = {"ok": False, "state": "확인 실패", "detail": f"유튜브 상태를 확인하지 못했습니다: {e}"}
        self.apply_yt_state(st)
        if st.get("ok"):
            return True
        state = str(st.get("state") or "로그인 필요")
        self.log(f"※ 유튜브 자동 업로드를 켰지만 지금은 올릴 수 없습니다 ({state})")
        if messagebox.askyesno(
                "유튜브 자동 업로드",
                "유튜브 자동 업로드를 켜 두셨지만 아직 올릴 수 없는 상태입니다.\n\n"
                f"지금 상태: {state}\n{st.get('detail') or ''}\n\n"
                "자동 업로드를 끄고 '파일만 저장'으로 만들까요?\n"
                "([아니오]를 누르면 제작을 시작하지 않습니다 — 먼저 [유튜브 연결/확인]을 눌러 주세요.)"):
            self.v_yt.set(False)
            self.on_upload_toggle(quiet=True)
            return True
        if state == "라이브러리 없음":
            self.install_youtube_libs()
        return False

    def upload_bridge(self, path, title, opts, watch=None, thumb=None):
        """제작 스레드에서 쇼츠를 다 만든 직후 — 유튜브에 올림 (실패해도 파일은 그대로)

        v2.1.9 — watch(자동 감시 중인가)·thumb(썸네일 파일)는 화면 스레드에서 미리 받아 옵니다.
          작업 스레드에서 Tk 변수(self.v_watch)를 읽지 않습니다.
        """
        res = {"ok": False, "error": "", "path": str(path), "url": ""}
        if watch is None:
            try:
                watch = bool(self.v_watch.get())
            except Exception:
                watch = False
        if thumb is None:
            thumb = getattr(self, "thumb_file", "") or ""
        try:
            import youtube_uploader as yu

            def prog(pct, note=""):
                self.q.put(note or f"  유튜브 업로드 {pct}%")
                if watch:
                    self.q.put(("autostate", {"stage": "처리 중",
                                              "detail": f"유튜브 업로드 {pct}%"}))
            res = yu.upload_video(str(path), title, description=opts["설명"], tags=opts["태그"],
                                  privacy=opts["공개"], category=opts["카테고리"],
                                  add_shorts=opts["쇼츠태그"], base=sm.BASE, progress=prog,
                                  log=lambda m: self.q.put(m),
                                  thumbnail=(thumb or None))
        except Exception as e:
            res = {"ok": False, "error": str(e), "path": str(path), "url": ""}
        self.q.put(("yt", res))
        return res

    def _card_upload_results(self, parent):
        body = self.card(parent, "완성된 쇼츠 · 유튜브 발행", "줄을 고르고 [📤 유튜브 발행]")
        body.grid_columnconfigure(0, weight=1)
        # v2.0.1 — 오픈쪽 칸을 꽉 채우는 목록으로 바꿉니다.
        #   예전에는 height=3 고정에 세로 스크롤바도 없어, 16인치 노트북에서
        #   두어 줄만 보이고 아래가 텅 비었습니다. 이제 창을 키우면 목록도 늘어납니다.
        outer = getattr(body, "_outer", None)
        if outer is not None:
            try:
                outer.pack_configure(fill="both", expand=True, pady=(0, 10))
            except Exception:
                pass
        try:
            body.pack_configure(fill="both", expand=True)
        except Exception:
            pass
        body.grid_rowconfigure(0, weight=1)
        box = tk.Frame(body, bg=CARD)
        box.grid(row=0, column=0, columnspan=3, sticky="nsew")
        box.grid_columnconfigure(0, weight=1)
        box.grid_rowconfigure(0, weight=1)
        self.tree_yt = ttk.Treeview(box, columns=("file", "state", "link"), show="headings",
                                    height=8, selectmode="extended")
        for key, text, width, stretch in (("file", "파일", 230, True), ("state", "상태", 150, True),
                                          ("link", "유튜브 주소", 160, True)):
            self.tree_yt.heading(key, text=text)
            self.tree_yt.column(key, width=width, minwidth=80, anchor="w", stretch=stretch)
        self.tree_yt.grid(row=0, column=0, sticky="nsew")
        # v2.0.1 — 칸 폭을 표 폭·파일 이름 길이에 맞춰 나눠 이름이 덜 잘리게
        def _size_cols(_e=None):
            try:
                total = int(self.tree_yt.winfo_width())
                if total < 160:
                    return
                need = 0
                need_state = 0
                try:
                    import tkinter.font as _tkfont
                    fnt = _tkfont.Font(family=FONT_NAME, size=12)   # 표 글꼴(스타일과 같게)
                    for iid in self.tree_yt.get_children():
                        need = max(need, fnt.measure(str(self.tree_yt.set(iid, "file"))) +
                                   self.px(26))
                        need_state = max(need_state,
                                         fnt.measure(str(self.tree_yt.set(iid, "state"))) +
                                         self.px(20))
                except Exception:
                    need = need_state = 0
                try:
                    import tkinter.font as _tkfont2
                    head = _tkfont2.Font(family=FONT_NAME, size=12, weight="bold")
                    link_min = head.measure("유튜브 주소") + self.px(22)
                except Exception:
                    link_min = self.px(120)
                f = min(max(int(total * 0.40), need or 0), int(total * 0.52))
                s = min(max(self.px(90), need_state or 0), int(total * 0.30))
                s = max(s, int(total * 0.18))
                link = max(self.px(90), link_min, int(total - f - s - 4))
                if f + s + link > total:            # 세 칸이 넘치면 파일 칸을 줄여 맞춘다
                    f = max(self.px(120), total - s - link - 4)
                self.tree_yt.column("file", width=f)
                self.tree_yt.column("state", width=s)
                self.tree_yt.column("link", width=link)
            except Exception:
                pass
        self._size_yt_cols = _size_cols
        self.tree_yt.bind("<Configure>", _size_cols, add="+")
        self.sb_yt = ttk.Scrollbar(box, orient="vertical", command=self.tree_yt.yview)
        self.sb_yt.grid(row=0, column=1, sticky="ns")
        self.tree_yt.configure(yscrollcommand=self.sb_yt.set)
        self.tree_yt.bind("<Double-1>", self.open_yt_row)
        self.b_publish2 = ttk.Button(body, text="📤 유튜브 발행", style="Pub.TButton",
                                     command=self.youtube_publish)
        self.b_publish2.grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Button(body, text="새로고침", width=8,
                   command=lambda: self.refresh_finished()).grid(row=1, column=2, sticky="e", pady=(8, 0))
        lb = tk.Label(body, text="줄을 두 번 누르면 그 영상이 열립니다. (고른 줄을 [📤 유튜브 발행] 으로 올림)",
                      bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left")
        lb.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        self._wrap_cur.append(lb)
        self._wrap_self(lb)

    def add_yt_result(self, res):
        res = res if isinstance(res, dict) else {"ok": bool(res)}
        path = str(res.get("path") or "")
        name = Path(path).name if path else "(이름 없음)"
        ok = bool(res.get("ok"))
        url = str(res.get("url") or "")
        status = "업로드 완료" if ok else ("업로드 실패: " + str(res.get("error") or "")[:70])
        try:
            iid = next((k for k, v in self.yt_paths.items() if v == path), None)
            if iid:
                self.tree_yt.item(iid, values=(name, status, url or "-"))
            else:
                iid = self.tree_yt.insert("", "end", values=(name, status, url or "-"))
                self.yt_paths[iid] = path
            self.yt_links[iid] = url
            try:
                self._size_yt_cols()      # v2.0.1 — 파일 이름 길이에 맞춰 칸 폭
            except Exception:
                pass
        except Exception:
            pass
        if ok:
            self.log(f"유튜브 주소: {url}" if url else "유튜브 발행 완료")
            self.log_monetize_note(url)

    # ------------------------------------------------ 완성된 쇼츠 골라서 바로 발행
    def finished_files_list(self, limit=40):
        """저장 폴더(기본 '완성')의 .mp4 — 최근 것부터"""
        folders = []
        for folder in (self.v_out.get().strip(), str(sm.완성)):
            if not folder:
                continue
            p = Path(folder)
            if p.is_dir() and all(p.resolve() != q.resolve() for q in folders):
                folders.append(p)
        out = []
        for folder in folders:
            try:
                out += [f for f in folder.glob("*.mp4") if f.is_file() and f not in out]
            except Exception:
                continue
        out.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return out[:limit]

    def refresh_finished(self, keep_states=True):
        """'완성된 쇼츠' 목록을 지금 저장 폴더와 맞춤 (이미 올린 상태는 지키기)"""
        files = self.finished_files_list()
        self.finished = files
        if not keep_states:
            try:
                self.tree_yt.delete(*self.tree_yt.get_children())
            except Exception:
                pass
            self.yt_paths.clear()
            self.yt_links.clear()
        known = set(v for v in self.yt_paths.values())
        for p in files:
            if str(p) in known:
                continue
            try:
                iid = self.tree_yt.insert("", "end", values=(p.name, "완성 (업로드 전)", "-"))
                self.yt_paths[iid] = str(p)
            except Exception:
                break
        try:
            self._size_yt_cols()          # v2.0.1 — 파일 이름 길이에 맞춰 칸 폭
        except Exception:
            pass
        return files

    def selected_finished(self):
        """목록에서 고른 줄의 파일들 (없으면 빈 목록)"""
        try:
            chosen = self.tree_yt.selection()
        except Exception:
            chosen = None
        paths = []
        for iid in chosen or ():
            p = Path(str(self.yt_paths.get(iid, "")))
            if str(p) and p.is_file() and p not in paths:
                paths.append(p)
        return paths

    def ask_publish_file(self):
        start = Path(self.v_out.get().strip() or sm.완성)
        if not start.is_dir():
            start = sm.완성
        p = filedialog.askopenfilename(title="유튜브에 올릴 완성 쇼츠 고르기", initialdir=start,
                                       filetypes=[("쇼츠 영상", "*.mp4"), ("모든 파일", "*.*")])
        return [Path(p)] if p else []

    def publish_titles(self, files):
        """제목 — '제작 목록'의 항목 제목을 우선, 없으면 빈 값(파일 이름 사용)"""
        try:
            titles = [j[2] for j in sm.parse_commands(self.cmd.get("1.0", "end"),
                                                      sm.load_settings()["기본길이"])]
        except Exception:
            titles = []
        if len(files) == 1 and titles:
            return [titles[0] or self.job_title_text()]
        if len(titles) == len(files):
            return titles
        if len(files) == 1:
            return [self.job_title_text()]        # 목록에 없어도 '제목 모양'의 제목을 쓴다
        return ["" for _ in files]

    def youtube_publish(self):
        """[📤 유튜브 발행] — 이미 만든 쇼츠를 선택(또는 파일 선택)해 지금 바로 올림"""
        if self.busy:
            return False
        files = self.selected_finished() or self.ask_publish_file()
        if not files:
            self.log("유튜브 발행 — 올릴 파일을 고르지 않아 취소했습니다.")
            return False
        return self.start_publish(files)

    def start_publish(self, files, titles=None, opts=None, ask=True):
        if self.busy:
            return False
        files = [Path(f) for f in files]
        if not files:
            return False
        try:
            import youtube_uploader as yu
            st = yu.state(sm.BASE)
        except Exception as e:
            st = {"ok": False, "state": "확인 실패", "detail": str(e)}
        self.apply_yt_state(st)
        if not st.get("ok"):
            self.log(f"※ 지금은 유튜브에 올릴 수 없습니다 ({st.get('state')})")
            if messagebox.askyesno("유튜브 발행",
                                   "지금은 유튜브에 올릴 수 없습니다.\n\n"
                                   f"상태: {st.get('state')}\n{st.get('detail') or ''}\n\n"
                                   "지금 연결해 볼까요? ([아니오]를 누르면 발행하지 않습니다)"):
                self.youtube_connect()
            return False
        opts = opts or self.yt_options()
        titles = titles if titles is not None else self.publish_titles(files)
        titles = list(titles) + [""] * (len(files) - len(titles))
        if ask:
            rows = []
            for f, t in zip(files, titles):
                rows.append(f"· {f.name}  →  제목: {t or '(파일 이름)'} {'#Shorts' if opts['쇼츠태그'] else ''}".rstrip())
            desc = (opts["설명"] or "(없음)").splitlines()
            msg = ("아래 쇼츠를 유튜브에 올립니다.\n\n" + "\n".join(rows)
                   + f"\n\n공개: {PRIVACY_LABELS.get(opts['공개'], opts['공개'])}"
                   + f"  ·  태그: {opts['태그'] or '(없음)'}"
                   + ("  ·  수익 창출: 켜짐 (올린 뒤 스튜디오에서 켜야 합니다)"
                      if opts.get("수익창출") else "  ·  수익 창출: 꺼짐")
                   + f"\n설명: {desc[0][:60] if desc else '(없음)'}"
                   + (" …(여러 줄)" if len(desc) > 1 else "")
                   + "\n\n올릴까요?")
            if not messagebox.askyesno("유튜브 발행", msg):
                return False
        try:
            sm.save_youtube_settings(opts)
        except Exception:
            pass
        self.set_busy(True, "유튜브 발행 중…")

        def work():
            try:
                self._publish_worker(files, titles, opts)
            except Exception as e:
                self.q.put(f"✖ 유튜브 발행 실패: {e}")
            finally:
                self.q.put(("ytbusy", False))
        threading.Thread(target=work, daemon=True).start()
        return True

    def _publish_worker(self, files, titles, opts=None):
        """고른 파일들을 차례로 올림 (테스트에서는 이 함수만 직접 부름)"""
        opts = opts or self.yt_options()
        results = []
        for f, t in zip(files, titles or [""] * len(files)):
            results.append(self.upload_bridge(f, t, opts))
        done = sum(1 for r in results if isinstance(r, dict) and r.get("ok"))
        self.q.put(f"━━ 유튜브 발행: {done}/{len(results)}개 완료")
        self.q.put(("publish_done", results))
        return results

    def open_yt_row(self, _e=None):
        try:
            chosen = self.tree_yt.selection()
        except Exception:
            return
        for iid in chosen or ():
            url = self.yt_links.get(iid, "")
            if url:
                import webbrowser
                webbrowser.open(url)
                continue
            p = Path(str(self.yt_paths.get(iid, "")))
            if str(p) and p.is_file():
                self.open_path(p)

    def clear_yt_results(self):
        try:
            self.tree_yt.delete(*self.tree_yt.get_children())
        except Exception:
            pass
        self.yt_links.clear()

    def _on_wheel(self, event):
        """(예전 호칭) 왼쪽 칸 스크롤"""
        return self._scroll_canvas(self.lcanvas, event)

    # ------------------------------------------------------------ 미리보기
    def _on_cmd_modified(self, _e=None):
        try:
            self.cmd.edit_modified(False)
        except Exception:
            pass
        self.schedule_preview()

    def job_title_text(self):
        """'제목 모양' 카드에 적은 제목 — 목록에 없어도 미리보기·유튜브 제목에 쓰인다"""
        try:
            t = self.v_job_title.get().strip()
        except Exception:
            t = ""
        if not t:
            try:
                t = self.e_title.get().strip()
            except Exception:
                t = ""
        return t

    def preview_title(self, S):
        if not S.get("제목"):
            return ""
        try:
            jobs = sm.parse_commands(self.cmd.get("1.0", "end"), S["기본길이"])
        except Exception:
            jobs = []
        if jobs and jobs[0][2]:
            return jobs[0][2]
        return self.job_title_text() or "제목 예시"

    def preview_start(self, S):
        """쇼츠 미리보기 시각 — [▶] 로 고른 시각이 있으면 그곳 (v1.4.2)"""
        if self.mode == "shorts" and getattr(self, "_pv_at", None) is not None:
            return float(self._pv_at)
        try:
            return sm.parse_commands(self.cmd.get("1.0", "end"), S["기본길이"])[0][0]
        except Exception:
            return 0.0

    def update_summary(self, S=None):
        """미리보기 아래 한 줄 요약 — 자동 미리보기를 꺼 두어도 항상 지금 설정을 보여 줌"""
        try:
            self.v_summary.set(self.summary_text(S))
        except Exception:
            pass

    def summary_text(self, S=None):
        if self.mode == "land" and self.land_panel is not None:
            return self.land_panel.summary()
        if self.mode == "thumb" and self.thumb_panel is not None:
            return self.thumb_panel.summary()
        S = S or self.settings()
        return sm.preview_summary(S, self.preview_title(S))

    def schedule_preview(self, force=False):
        """설정이 바뀌었을 때 — 요약 줄과 미리보기를 조금 뒤에 한 번만 (v1.2.2)

        예전에는 글자를 한 자 침 때마다 곧바로 settings() 를 모아 요약을 만들었습니다.
        이제는 0.2초쯤 기다렸다가 한 번만 만들고, 미리보기는 0.42초 뒤에 그립니다.
        """
        if not self.ready:
            return
        if getattr(self, "_sum_job", None):
            try:
                self.root.after_cancel(self._sum_job)
            except Exception:
                pass
        delay = 30 if force else 220
        try:
            self._sum_job = self.root.after(delay, self._refresh_summary)
        except Exception:
            self._sum_job = None
        if not force and not self.v_autopv.get():
            return
        if self._pv_job:
            try:
                self.root.after_cancel(self._pv_job)
            except Exception:
                pass
        self._pv_job = self.root.after(40 if force else 420, self.start_preview)

    def _refresh_summary(self):
        self._sum_job = None
        self.update_summary()

    def _pv_render_sig(self):
        """이번에 그릴 미리보기의 지문 — (설정 지문, 칸 너비, 칸 높이)"""
        ssig = self._pv_settings_sig()
        if ssig is None:
            return None
        try:
            return (ssig, int(self.pv_w), int(self.pv_h))
        except Exception:
            return None

    def _pv_can_skip(self, sig):
        """방금 그린 그림이 그대로 걸려 있고 설정도 같으면 다시 그리지 않습니다 (v1.4.8)"""
        last = (getattr(self, "_pv_last", None) or {}).get(self.mode)
        if not last or sig is None or last.get("sig") != sig:
            return False
        try:
            ok = (self.pv_label is not None
                  and getattr(self.pv_label, "image", None) is last.get("img"))
        except Exception:
            ok = False
        if ok and PROFILE_ON:
            try:
                print("[PROFILE] 미리보기 그대로 — 다시 그리지 않음", flush=True)
            except Exception:
                pass
        return ok

    def start_preview(self, big=False):
        self._pv_job = None
        if self.pv_running:
            self.pv_pending = True
            return
        if self.mode in ("land", "thumb"):
            panel = self.land_panel if self.mode == "land" else self.thumb_panel
            if panel is None:
                return
            self.update_summary()
            mode = self.mode
            if big:
                size = (1280, 720) if mode == "thumb" else (1920, 1080)
            else:
                self._layout_preview(force=True, redraw=False)
                self._fit_preview_in_card()
                size = (self.pv_w, self.pv_h)
            sig = None if big else self._pv_render_sig()
            if not big and self._pv_can_skip(sig):
                return                   # v1.4.8 — 같은 설정·같은 크기 — 그렸던 그림 그대로
            self._pv_req_sig = sig
            out = sm.BASE / ("미리보기_크게.png" if big else "미리보기.png")
            try:
                snap = panel.snapshot()          # Tk 변수는 화면 스레드에서만 읽는다
                self.pv_running = True

                def work():
                    try:
                        panel.render_snapshot(snap, out, size)
                        self.q.put(("pv_img", (str(out), big, mode)))
                    except Exception as e:
                        self.q.put(("pv_err", (str(e), big)))
                    finally:
                        self.q.put(("pv_done", None))

                threading.Thread(target=work, daemon=True).start()
            except Exception as e:
                self.pv_failed(str(e), big)
            return
        S = self.settings()
        self.update_summary(S)
        title = self.preview_title(S)
        video = Path(self.v_video.get().strip()) if self.v_video.get().strip() else None
        if video and not video.is_file():
            video = None
        if not big and video is None and not self.pil_available():
            # Pillow 설치 전 — 오류 화면 대신 안내만 보여 주고, 설치가 끝나면 저절로 다시 그린다
            self.pv_waiting()
            return
        images = self.current_images(quiet=True)
        start = self.preview_start(S)
        if not big:
            self._fit_preview_in_card()
        sig = None if big else self._pv_render_sig()
        if not big and self._pv_can_skip(sig):
            return                       # v1.4.8 — 같은 설정·같은 크기 — 그렸던 그림 그대로
        self._pv_req_sig = sig
        size = (540, 960) if big else (self.pv_w, self.pv_h)
        out = sm.BASE / ("미리보기_크게.png" if big else "미리보기.png")
        self.pv_running = True
        ffmpeg, ffprobe = self.ffmpeg, self.ffprobe
        mode = self.mode

        def work():
            try:
                sm.render_preview(ffmpeg, video, start, images, title, S, out, ffprobe, size=size)
                self.q.put(("pv_img", (str(out), big, mode)))
            except Exception as e:
                self.q.put(("pv_err", (str(e), big)))
            finally:
                self.q.put(("pv_done", None))

        threading.Thread(target=work, daemon=True).start()

    def apply_preview(self, path, big, mode=None):
        if mode is not None and mode != self.mode:
            return                      # 탭을 바꾼 뒤 늦게 도착한 예전 미리보기 — 버림
        if not big and self.mode == "land" and getattr(self, "land_panel", None) is not None:
            try:
                if self.land_panel.preview_playing():
                    return              # v2.1.9 — 칸 안 재생 중에는 정지 미리보기가 덮지 않게
            except Exception:
                pass
        try:
            img = tk.PhotoImage(file=path)
            # v1.4.6 — 그리는 사이 칸이 좁아졌으면 그 크기로 한 번 더 그립니다
            if (not big and abs(int(img.width()) - int(self.pv_w)) > 3
                    and not getattr(self, "_pv_retry", False)):
                self._pv_retry = True
                # v2.1.5 — 칸보다 큰 그림은 **그리지 않습니다**(잘려 보이지 않게).
                #   곧 칸 크기로 다시 그리고, 그동안에는 지난 그림/안내가 그대로 보입니다.
                self._queue_preview_redraw(220)
                self.root.after(1200, lambda: setattr(self, "_pv_retry", False))
                return
        except Exception as e:
            self.log(f"미리보기를 표시하지 못했습니다: {e}")
            return
        if big:
            win = tk.Toplevel(self.root)
            win.title("미리보기 크게 보기")
            win.configure(bg=PREVIEW_BG)
            win._img = img
            tk.Label(win, image=img, bg=PREVIEW_BG).pack(padx=6, pady=6)
            tk.Label(win, text=self.summary_text(),
                     bg=PREVIEW_BG, fg="#c9d2dc", font=F_SMALL).pack(pady=(0, 6))
            try:                       # 그림 크기대로 열되 화면 밖으로 나가지 않게 가운데로
                win.update_idletasks()
                aw, ah = uw.screen_workarea(win)
                ww = min(win.winfo_reqwidth(), int(aw * 0.96))
                wh = min(win.winfo_reqheight(), int(ah * 0.96))
                win.geometry(f"{ww}x{wh}+{max(0, (aw - ww) // 2)}+{max(0, (ah - wh) // 2)}")
            except Exception:
                pass
        else:
            self.preview_img = img
            # 그려진 그림 크기에 맞춰 자리도 정확히 맞춘다(비율 유지·빈 곳 없음)
            try:
                self.pv_w, self.pv_h = img.width(), img.height()
                self.pv_hold.configure(width=self.pv_w + 2, height=self.pv_h + 2)
            except Exception:
                pass
            self.pv_label.configure(image=img, text="")
            # v1.4.8 — 다음에 같은 설정으로 돌아오면 이 그림을 그대로 씁니다
            sig = getattr(self, "_pv_req_sig", None)
            if getattr(self, "_pv_last", None) is None:
                self._pv_last = {}
            self._pv_last[mode if mode is not None else self.mode] = {
                "sig": sig, "ssig": (sig[0] if sig else None), "img": img}

    def preview_big(self):
        if self.busy:
            return
        self.start_preview(big=True)

    def pv_failed(self, msg, big):
        if not big:
            if self.setup_running:
                self.pv_label.configure(image="", text="구성요소를 설치하는 중입니다…\n"
                                                         "설치가 끝나면 미리보기가 저절로 나타납니다.")
            elif not self.pil_available():
                self.pv_label.configure(image="", text="미리보기에 필요한 구성요소가 아직 없습니다.\n"
                                                         "[옵션·성능] 카드의 [구성요소 설치]를 눌러 주세요.")
            else:
                # v2.0.3 — 좁은 창(1280×800)에서도 잘리지 않게 두 줄로 짧게
                self.pv_label.configure(image="", text="미리보기를 만들지 못했습니다\n(진행 기록 확인)")
        if str(msg) != self._pv_err_last:          # 같은 오류가 쌓이지 않게 한 번만
            self._pv_err_last = str(msg)
            self.log(f"미리보기 실패: {msg}")

    @staticmethod
    def pil_available():
        """Pillow 가 깔려 있는지 — 구성요소 설치 전이면 미리보기는 안내 문구만 보여 준다"""
        try:
            import PIL  # noqa: F401
            return True
        except Exception:
            return False

    def pv_waiting(self):
        """아직 만들 수 없을 때 보여 줄 안내(오류문 대신)"""
        try:
            self.pv_label.configure(image="", text="구성요소를 설치하는 중입니다…\n"
                                                     "설치가 끝나면 미리보기가 저절로 나타납니다.")
        except Exception:
            pass

    # ------------------------------------------------------------ GPU
    def refresh_gpu(self):
        try:
            S = self.settings()
        except Exception:
            S = sm.load_settings()
        ffmpeg = self.ffmpeg

        def work():
            try:
                st = sm.gpu_status(ffmpeg, S)
            except Exception as e:
                st = {"head": "GPU 확인 실패", "summary": str(e), "note": "", "accelerated": False}
            self.q.put(("gpu", st))

        threading.Thread(target=work, daemon=True).start()

    def apply_gpu(self, st):
        acc = bool(st.get("accelerated"))
        head = str(st.get("head", "GPU"))
        self.l_badge.configure(text="● " + head,
                               bg="#e6f4ea" if acc else "#fdf0e3",
                               fg="#146c34" if acc else "#a35400")
        # 배지에 이미 'CPU 모드/GPU 가속'이 있으니 아랫줄은 장치·음성·인코딩만 짧게
        summ = str(st.get("summary", ""))
        detail = summ[len(head):].lstrip(" ·") if summ.startswith(head) else summ
        # v1.4.6 — 한 줄로 시원하게 (좁으면 _on_topbar_configure 가 숨김)
        self.v_gpu_note.set(" · ".join(p.strip() for p in detail.split("·") if p.strip()))
        if st.get("note"):
            self.log("가속: " + str(st.get("summary", "")))
            self.log("  " + str(st["note"]))
        try:
            import bootstrap
            if bootstrap.optional_items():
                self.b_gpulibs.pack(side="left", padx=(0, 8), before=self.l_badge)
            else:
                self.b_gpulibs.pack_forget()
        except Exception:
            pass

    def install_gpu_libs(self):
        if not messagebox.askyesno(
                "GPU 라이브러리",
                "NVIDIA GPU로 음성 인식을 돌리려면 cuBLAS·cuDNN(약 0.8GB)을 내려받아야 합니다.\n"
                "몇 분 걸릴 수 있습니다. 지금 받을까요?"):
            return
        self.setup_running = True        # 설치 중에는 미리보기 오류문 대신 안내를 보여 준다
        self.set_busy(True, "GPU 라이브러리 설치 중…")
        model = self.v_model.get().strip() or "large-v3-turbo"

        def work():
            import bootstrap
            failed = bootstrap.run(["gpu"], model, lambda s: self.q.put(s))
            self.q.put(("setup", failed))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ 처음 실행 준비
    def check_setup(self, ask=True):
        """구성요소 확인 — 음성 인식 라이브러리 import·모델 폴더 확인이 느려서 뒤에서 합니다 (v1.3.0)"""
        import bootstrap
        model = self.v_model.get().strip() or "large-v3-turbo"

        def work():
            try:
                items = bootstrap.missing(model)
            except Exception as e:
                self.q.put(f"※ 구성요소 확인 중 오류: {e}")
                items = []
            self.q.put(("setup_check", (items, model, ask)))

        threading.Thread(target=work, daemon=True).start()

    def on_setup_check(self, items, model, ask=True):
        import bootstrap
        if not items:
            if not ask:
                self.log("필요한 구성요소가 모두 준비되어 있습니다.")
            return
        msg = ("처음 사용하려면 아래 구성요소를 인터넷에서 받아 설치해야 합니다.\n\n"
               + bootstrap.describe(items, model)
               + "\n\n지금 설치할까요? (설치하는 동안 창을 닫지 마세요)")
        if not messagebox.askyesno("쇼츠 메이커 — 처음 실행 준비", msg):
            self.log("※ 구성요소가 없으면 일부 기능이 동작하지 않습니다. [구성요소 설치] 버튼으로 나중에 설치할 수 있어요.")
            return
        self.setup_running = True        # 설치하는 동안 미리보기는 안내 문구만
        self.pv_waiting()
        self.set_busy(True, "구성요소 설치 중…")

        def work():
            failed = bootstrap.run(items, model, lambda s: self.q.put(s))
            self.q.put(("setup", failed))

        threading.Thread(target=work, daemon=True).start()

    def setup_done(self, failed):
        self.ffmpeg = sm.find_tool("ffmpeg")
        self.ffprobe = sm.find_tool("ffprobe")
        self.setup_running = False       # 설치가 끝났으니 이제 진짜 미리보기를 그린다
        self._pv_err_last = ""
        self.set_busy(False)
        if self.v_video.get():
            self.show_duration()
        self.refresh_gpu()
        self._layout_preview(force=True, redraw=False)
        self.schedule_preview(force=True)
        if failed:
            # v2.0.0(재빌드) — 무엇을 못 받았는지 이름으로 보여 준다 (설치형은 ffmpeg 가 함께 들어 있어 보통 여기에 없음)
            # v2.0.3 — ffmpeg·얼굴 모델이면 수동 설치 안내 창을 바로 띄웁니다
            import bootstrap as _bs
            names = "\n".join("  • " + _bs.NAMES.get(k, k) for k in failed)
            why = self.setup_failure_reason()
            if "ffmpeg" in failed or "face" in failed:
                self.component_failed_help(failed, why)
            else:
                messagebox.showwarning("쇼츠 메이커", "아래 구성요소를 설치하지 못했습니다.\n\n" + names +
                                       (("\n\n원인: " + why) if why else "") +
                                       "\n\n진행 기록을 확인하고 [구성요소 설치] 버튼으로 다시 시도하세요.")
        else:
            self.log("━━ 구성요소 준비 완료.")
            messagebox.showinfo("쇼츠 메이커", "설치를 마쳤습니다. 이제 쇼츠를 만들 수 있어요.")

    # ------------------------------------------------------------ 파일 선택
    def pick_video(self):
        start = Path(self.v_video.get()).parent if self.v_video.get() else sm.입력
        p = filedialog.askopenfilename(title="원본 영상 선택", initialdir=start, filetypes=VIDEO_TYPES)
        if p:
            self._pv_at = None          # v1.4.2 — 새 영상이면 미리보기 시각도 처음으로
            if p != self.v_video.get() and (self.v_crop_t.get() not in ("0", "") or self.v_crop_b.get() not in ("0", "")):
                self.v_crop_t.set("0")
                self.v_crop_b.set("0")
                self.log("새 영상이라 '원본 자르기'를 0% 로 되돌렸습니다. 필요하면 다시 맞춰 주세요.")
            self.v_video.set(p)
            self.show_duration()

    def _panel_of(self, mode):
        """탭 화면을 닫아 두었어도 그 패널을 찾는다 (v2.0.1 — 목록 지우기가 두 탭을 함께 놓을 때)"""
        key = {"land": "land_panel", "yt": "yt_panel", "thumb": "thumb_panel"}.get(mode)
        if not key:
            return None
        view = (getattr(self, "_tab_views", {}) or {}).get(mode) or {}
        return view.get(key)

    def clear_video_list(self, quiet=False, from_panel=None):
        """[🧹 목록 지우기] — 잡고 있던 원본 영상을 놓아 줍니다 (v2.0.1 · 사용자 요청)

        원본 영상은 한 번 고르면 경로·길이·미리보기 그림이 그대로 남아, 다른 곳에서
        그 파일을 옮기거나 지울 때 '사용 중'으로 걸립니다. 이 단추는 **지금 탭의 원본
        영상만** 놓아 주고(기사·구간·제목은 그대로), 미리보기·길이·받기 안내를
        처음 상태로 되돌립니다.
        """
        if getattr(self, "busy", False) or getattr(self, "setup_running", False):
            if not quiet:
                messagebox.showinfo("목록 지우기",
                                    "지금 제작·분석이 돌고 있습니다.\n끝난 뒤에 눌러 주세요.",
                                    parent=self.root)
            return False
        land = self._panel_of("land") or getattr(self, "land_panel", None)
        cur = ""
        if self.mode == "land" and land is not None:
            try:
                cur = str(land.v["video"].get() or "").strip()
            except Exception:
                cur = ""
        else:
            cur = str(self.v_video.get() or "").strip()
        if not cur:
            if not quiet:
                self.log("  · 목록에 잡고 있는 원본 영상이 없습니다.")
            return False
        # 지금 탭의 원본 영상을 놓는다
        try:
            if self.mode == "land" and land is not None:
                land.clear_video()
            else:
                self.v_video.set("")
                self.v_url.set("")   # v2.1.1 — 유튜브 링크 칸도 함께 비움
        except Exception:
            pass
        # 다른 탭이 같은 파일을 잡고 있으면 그것도 함께 놓는다
        try:
            if self.mode != "land" and land is not None and \
                    str(land.v["video"].get() or "").strip() == cur:
                land.clear_video()
            elif self.mode == "land" and str(self.v_video.get() or "").strip() == cur:
                self.v_video.set("")
                self.v_url.set("")
        except Exception:
            pass
        # 길이·이름·미리보기·받기 안내를 처음 상태로
        self._pv_at = None
        try:
            self.v_dur.set("")
            self.v_dl.set("")
        except Exception:
            pass
        try:
            self._sync_video_name()
        except Exception:
            pass
        try:
            self.preview_img = None
            self.pv_label.configure(image="", text="영상을 골라 주세요")
            self.pv_label.image = None
        except Exception:
            pass
        try:
            self.schedule_preview(force=True)
        except Exception:
            pass
        try:
            self.v_status.set("원본 영상 목록을 비웠습니다")
        except Exception:
            pass
        self.log(f"  · 원본 영상 목록을 비웠습니다: {Path(cur).name} — 이제 다른 곳에서 옮기거나 지울 수 있습니다.")
        return True

    def pick_image(self, var, where):
        start = Path(var.get()).parent if var.get() else sm.배경폴더
        p = filedialog.askopenfilename(title=f"{where} 이미지 선택 (아무 크기나 가능)", initialdir=start, filetypes=IMAGE_TYPES)
        if p:
            var.set(p)

    def pick_bg_image(self):
        """[사진 선택] — 배경 사진을 고르고 화면 모드를 '사진 배경'으로 바꿔 바로 미리보기에 보여 줌"""
        start = Path(self.v_bgimage.get()).parent if self.v_bgimage.get() else sm.배경폴더
        p = filedialog.askopenfilename(title="배경 사진 선택 (1080x1920 에 꽉 채워 깔립니다)",
                                       initialdir=start, filetypes=IMAGE_TYPES)
        if p:
            self.v_bgimage.set(p)
            self.v_mode.set("image")
            self.schedule_preview(force=True)

    def pick_out(self):
        p = filedialog.askdirectory(title="저장 폴더 선택", initialdir=self.v_out.get() or sm.완성)
        if p:
            self.v_out.set(p)

    # ------------------------------------------------------------ 유튜브 링크 다운로드
    def download_youtube(self):
        """[⬇️ 유튜브 받기] — 링크의 영상을 받아 '원본 영상'으로 잡는다 (쇼츠 탭)"""
        url = self.v_url.get().strip()
        if not url:
            messagebox.showinfo("쇼츠 메이커", "유튜브 주소를 먼저 붙여넣어 주세요.\n"
                                          "예) https://youtu.be/abcd1234")
            self.e_url.focus_set()
            return
        self.begin_youtube(url, target="shorts")

    def begin_youtube(self, url, target="shorts", focus_widget=None):
        """유튜브 주소 하나로 영상 받기 — 쇼츠·16:9 탭이 같이 씁니다 (v1.2.2)

        target: "shorts" = 쇼츠 탭의 원본 영상, "land" = 16:9 탭의 원본 영상
        """
        url = str(url or "").strip()
        if getattr(self, "dl_running", False):
            messagebox.showinfo("쇼츠 메이커", "지금 유튜브에서 받는 중입니다. 끝날 때까지 기다려 주세요.")
            return False
        if not sm.youtube_url_ok(url):
            messagebox.showwarning("쇼츠 메이커", "유튜브 주소가 아닙니다.\n"
                                             "예) https://youtu.be/abcd1234 · "
                                             "https://www.youtube.com/shorts/abcd1234")
            if focus_widget is not None:
                try:
                    focus_widget.focus_set()
                except Exception:
                    pass
            return False
        self.dl_target = target if target in ("shorts", "land") else "shorts"
        if not sm.ytdlp_available():
            if getattr(sys, "frozen", False):
                messagebox.showwarning("유튜브 받기", "유튜브 다운로드 도구가 들어 있지 않은 판입니다.\n"
                                                 "최신 설치 파일로 다시 설치해 주세요.")
                return False
            if not messagebox.askyesno("유튜브 다운로드",
                                       "유튜브에서 영상을 받으려면 'yt-dlp' 도구(약 15MB)가 필요합니다.\n"
                                       "지금 받아서 설치할까요?"):
                self.log("※ 유튜브 다운로드 도구가 없습니다. [옵션·성능] 카드의 [구성요소 설치]로 받을 수 있어요.")
                return False
            self.show_end_ytdlp(url)
            return True
        self._start_yt_download(url)
        return True

    def _dl_buttons(self):
        """받는 동안 잠글 [⬇️ 유튜브 받기] 단추 — 쇼츠 탭·지금 탭(16:9) 것"""
        out = []
        for w in (getattr(self, "b_ytdl", None),
                  getattr(getattr(self, "land_panel", None), "b_ytdl", None)):
            if w is not None:
                out.append(w)
        return out

    def _dl_busy_buttons(self, state):
        for w in self._dl_buttons():
            try:
                w.configure(state=state)
            except Exception:
                pass

    def show_end_ytdlp(self, url):
        """yt-dlp 가 없을 때 — 설치하고 끝나면 받던 주소로 바로 이어 받는다"""
        import bootstrap
        self._pending_url = url
        self.set_busy(True, "유튜브 다운로드 도구 설치 중…")
        model = self.v_model.get().strip() or "large-v3-turbo"

        def work():
            failed = bootstrap.run(["ytdlp"], model, lambda line: self.q.put(line))
            self.q.put(("setup", failed))
            if "ytdlp" not in (failed or []):
                self.q.put(("ytdl_ready", url))
        threading.Thread(target=work, daemon=True).start()

    def _sync_ytdl_dir_label(self):
        """받는 폴더 표시 — 짧게 (좁은 3단 칸에서 글자가 잘리지 않게)

        기본은 `입력/유튜브`, 지정한 폴더는 이름(부모까지 들어가면 부모/이름)으로
        20자까지만 보여 줍니다. 전체 경로는 받기 시작 로그·설정.ini에서 봅니다.
        """
        folder = (self.v_ytdl_dir.get() or "").strip()
        if not folder:
            self.v_ytdl_dir_text.set("입력/유튜브")
            return
        p = Path(folder)
        disp = p.name or str(p)
        parent = p.parent.name if p.parent and p.parent.name else ""
        if parent and len(parent) + 1 + len(disp) <= 20:
            disp = f"{parent}/{disp}"
        if len(disp) > 20:
            disp = "…" + disp[-19:]
        self.v_ytdl_dir_text.set(disp)

    def pick_ytdl_dir(self):
        """[📁 바꾸기] — 유튜브 받기 폴더를 고르고 기억합니다"""
        start = (self.v_ytdl_dir.get() or "").strip() or str(sm.download_dir())
        p = filedialog.askdirectory(title="유튜브 받기 폴더 선택", initialdir=start)
        if not p:
            return
        self.v_ytdl_dir.set(p)
        self._sync_ytdl_dir_label()
        try:
            self.save_state()
        except Exception:
            pass
        self.log(f"  · 유튜브 받기 폴더: {p}")

    def log_monetize_note(self, url):
        """올린 뒤 수익 창출 안내 — API로는 올릴 때 켤 수 없어서 스튜디오에서 켜야 합니다"""
        if not bool(self.v_monetize.get()):
            return
        vid = sm.youtube_video_id(url or "")
        edit = (f"https://studio.youtube.com/video/{vid}/edit" if vid
                else "https://studio.youtube.com")
        self.log("  · 수익 창출: 체크되어 있습니다 — 유튜브 API로는 올릴 때 켤 수 없어서,")
        self.log(f"    올린 뒤 스튜디오에서 켜 주세요: {edit}")

    def _start_yt_download(self, url):
        """실제 다운로드 — 진행률은 큐로 창에 보내고, 끝나면 원본 영상으로 잡는다"""
        # v2.1.1 — 지정한 받기 폴더가 있으면 그곳에 받습니다.
        out = sm.download_dir(folder=(self.v_ytdl_dir.get() or "").strip() or None)
        self.dl_running = True
        self._dl_pct = -10
        if getattr(self, "dl_target", "shorts") == "land" and getattr(self, "land_panel", None):
            self.land_panel.set_download_state("유튜브에서 받는 중… 0%", busy=True)
        else:
            self.v_dl.set("유튜브에서 받는 중… 0%")
            self.v_status.set("유튜브 다운로드 중…")
        try:
            self._dl_busy_buttons("disabled")
            self.pb.start(12)
        except Exception:
            pass
        self.log(f"유튜브 받기 시작: {url}")
        self.log(f"  저장할 곳: {out}")
        ffmpeg = self.ffmpeg or sm.find_tool("ffmpeg")

        def progress(d):
            self.q.put(("ytdl_prog", d))

        def work():
            res = sm.download_youtube(url, out_dir=out, ffmpeg=ffmpeg, progress=progress)
            self.q.put(("ytdl_done", res))
        threading.Thread(target=work, daemon=True).start()

    def on_ytdl_progress(self, d):
        st = str(d.get("status") or "")
        land = (getattr(self, "dl_target", "shorts") == "land"
                and getattr(self, "land_panel", None) is not None)
        if st == "downloading":
            pct = int(d.get("percent") or 0)
            text = f"유튜브에서 받는 중… {pct}%"
            total = d.get("total") or 0
            if total:
                text += f" ({sm.human_size(d.get('done'))} / {sm.human_size(total)})"
            if d.get("speed"):
                text += f" · {sm.human_size(d.get('speed'))}/s"
            if land:
                self.land_panel.set_download_state(text)
            else:
                self.v_dl.set(text)
                self.v_status.set(text)
            if pct // 10 != self._dl_pct // 10:      # 10%마다 진행 기록 한 줄
                self._dl_pct = pct
                eta = d.get("eta")
                self.log(f"  유튜브 {pct}%" + (f" · 남은 시간 약 {max(1, int(eta) // 60)}분" if eta else ""))
        elif st == "processing":
            if land:
                self.land_panel.set_download_state("받기 끝 — mp4 로 마무리하는 중…")
            else:
                self.v_dl.set("받기 끝 — mp4 로 마무리하는 중…")
            self.log("  받기 끝 — mp4 로 마무리하는 중")

    def on_ytdl_done(self, res):
        self.dl_running = False
        land = (getattr(self, "dl_target", "shorts") == "land"
                and getattr(self, "land_panel", None) is not None)
        try:
            self._dl_busy_buttons("normal")
            self.pb.stop()
        except Exception:
            pass
        res = res if isinstance(res, dict) else {}
        if res.get("ok"):
            path = str(res.get("path") or "")
            name = Path(path).name
            if land:
                self.land_panel.take_downloaded(path, res.get("title") or "")
            else:
                self.v_video.set(path)
                self.v_dl.set(f"✔ 받음 — {name}")
                self.v_status.set("유튜브 영상 준비 완료")
                self.show_duration()
            self.log(f"✔ 유튜브 영상 받음: {name}")
            if res.get("title"):
                self.log(f"   제목: {res['title']}")
            self.schedule_preview(force=True)
            self.save_state()
        else:
            err = str(res.get("error") or "알 수 없는 오류")
            if land:
                self.land_panel.set_download_state(f"✖ 받지 못했습니다 — {err[:90]}",
                                                  busy=False, error=True)
            else:
                self.v_dl.set(f"✖ 받지 못했습니다 — {err[:90]}")
                self.v_status.set("유튜브 다운로드 실패")
            self.log(f"✖ 유튜브 받기 실패: {err}")
            messagebox.showwarning("유튜브 받기", "영상을 받지 못했습니다.\n" + err[:400])

    # ------------------------------------------------------------ 글꼴·색
    def on_badge(self):
        """상단 배지 — 무료 모드면 후원 창, 정품 모드면 인증 정보 창"""
        if lic.is_free_mode(self.lic_cfg):
            self.show_sponsor()
        else:
            self.show_license()

    def show_sponsor(self):
        """[☕ 제작자 후원하기] — 카카오페이(토스) QR·송금 링크 + Buy Me a Coffee"""
        try:
            lic_ui.open_sponsor(self.root, self.lic_cfg)
        except Exception as e:
            messagebox.showinfo("후원", f"후원 안내 창을 열지 못했습니다: {e}")

    def show_license(self):
        """상단 '정품 인증됨' 배지 → 인증 정보 창"""
        try:
            dlg = lic_ui.LicenseInfoDialog(self.root, self.lic_cfg)
            self.root.wait_window(dlg)
            self.refresh_license_badge()
        except Exception as e:
            messagebox.showinfo("정품 인증", f"인증 정보를 열지 못했습니다: {e}")

    def open_font_store(self):
        """[무료 글꼴 더 받기] — 프로그램에 없는 인기 글꼴은 원작자 페이지에서"""
        try:
            lic_ui.open_font_store(self.root, on_refresh=self.refresh_fonts, fonts_dir=sm.글꼴폴더)
        except Exception as e:
            messagebox.showinfo("글꼴", f"글꼴 안내 창을 열지 못했습니다: {e}")

    def refresh_license_badge(self):
        """배지 글씨 갱신 — 정품 인증됨 / 미인증"""
        try:
            st = lic.check(self.lic_cfg)
        except Exception:
            st = {"ok": False, "message": "인증 상태를 확인하지 못했습니다."}
        if lic.is_free_mode(self.lic_cfg):
            self.l_license.configure(text="무료 배포판 · 후원으로 응원해 주세요", bg="#fff8e6", fg="#8a5a00")
        elif st.get("ok"):
            who = {"offline": "정품 인증됨", "test": "정품 인증됨 (테스트)",
                   "gumroad": "정품 인증됨", "lemon_squeezy": "정품 인증됨"}
            self.l_license.configure(text="✔ " + who.get(str(st.get("provider")), "정품 인증됨"),
                                     bg="#e9f7ee", fg=GO)
        else:
            self.l_license.configure(text="미인증 — 여기를 눌러 인증", bg="#fdecec", fg="#b3261e")
        # v2.0.1 — 배지 글씨 길이가 바뀌면 위 막대 폭을 다시 맞춘다
        try:
            self.root.after(30, self._refit_bars)
        except Exception:
            pass

    @staticmethod
    def scan_fonts(extras=()):
        """{시 이름: 파일 경로} — '글꼴' 폴더의 글꼴 전부 + 운영체제 기본 글꼴 + 전에 고른 글꼴
        (맥은 /System/Library/Fonts 와 /Library/Fonts 의 AppleSDGothicNeo.ttc 등을 함께 봅니다)"""
        fonts = {}
        folder = sm.글꼴폴더
        files = sorted(p for p in folder.glob("*") if p.suffix.lower() in (".ttf", ".otf", ".ttc")) \
            if folder.exists() else []
        for extra in extras:
            if extra and Path(extra).exists() and Path(extra) not in files:
                files.append(Path(extra))
        for p in files:
            name = sm.font_family_name(p) or p.stem
            if name in fonts:              # 같은 이름표의 다른 굵기 — 파일 이름을 붙여 따로 고를 수 있게
                name = f"{name} · {p.stem}"
            fonts[name] = str(p)
        for name, path in sm.platform_font_files():
            fonts.setdefault(name, path)
        if not fonts:
            fonts["기본 글꼴"] = ""
        return fonts

    def pick_font(self, var, what):
        p = filedialog.askopenfilename(
            title=f"{what} 글꼴 파일 선택", initialdir=sm.글꼴폴더,
            filetypes=[("글꼴", "*.ttf *.otf *.ttc"), ("모든 파일", "*.*")])
        if not p:
            return
        name = sm.font_family_name(p) or Path(p).stem
        if name in self.fonts and self.fonts[name] != p:
            name = f"{name} · {Path(p).stem}"
        self.fonts[name] = p
        for cb in (self.cb_tfont, self.cb_sfont):
            cb.configure(values=list(self.fonts))
        var.set(name)
        self.log(f"{what} 글꼴: {name}  ({p})")

    def refresh_fonts(self):
        """'글꼴' 폴더를 다시 읽어 목록에 채움 (프로그램을 끄지 않고 폰트를 넣었을 때)"""
        cur = [self.fonts.get(self.v_tfont.get(), ""), self.fonts.get(self.v_sfont.get(), "")]
        self.fonts = self.scan_fonts([p for p in cur if p])
        for cb in (self.cb_tfont, self.cb_sfont):
            cb.configure(values=list(self.fonts))
        self.log(f"글꼴 목록을 다시 읽었습니다 — {len(self.fonts)}개")
        return self.fonts

    def color_button(self, parent, var, title, default):
        """색 견본 버튼 + 16진수 표시. 누르면 색상표가 열림"""
        holder = tk.Frame(parent, bg=CARD)
        holder.pack(side="left")
        btn = uw.make_button(holder, width=3, relief="solid", bd=1, highlightthickness=0,
                             cursor="hand2", font=F_SMALL, text="", tk_module=tk)
        btn.pack(side="left")
        lbl = tk.Label(holder, textvariable=var, bg=CARD, fg=MUTED, font=(FONT_NAME, 9), anchor="w")
        lbl.pack(side="left", padx=(3, 0))

        def _fit_color(*_a):
            """칸이 좁으면 16진수 글자는 감추고 색 견본만 (잘림 방지, v1.4.6)"""
            try:
                need = btn.winfo_reqwidth() + lbl.winfo_reqwidth() + 3
                if holder.winfo_width() >= 20 and holder.winfo_width() < need:
                    lbl.pack_forget()
                elif not lbl.winfo_manager():
                    lbl.pack(side="left", padx=(3, 0))
            except Exception:
                pass
        holder.bind("<Configure>", _fit_color, add="+")

        def paint(*_a):
            h = var.get().strip().lstrip("#")
            if len(h) != 6:
                var.set(default)
                h = default
            btn.configure(bg="#" + h, activebackground="#" + h)

        def pick():
            _, hexv = colorchooser.askcolor(color="#" + var.get().strip().lstrip("#"), title=title)
            if hexv:
                var.set(hexv.lstrip("#").upper())
                paint()
        btn.configure(command=pick)
        var.trace_add("write", paint)
        btn.paint = paint
        paint()
        holder.paint = paint
        holder.button = btn
        return holder

    def sub_style_key(self):
        return next((k for k, v in STYLE_LABELS.items() if v == self.v_sstyle.get()), "박스")

    def on_sub_style(self):
        """모양을 바꾸면 그 모양에 어울리는 기본 글자색으로, 관련 칸만 켜기"""
        border = self.sub_style_key() == "테두리"
        self.v_scolor.set("FFFFFF" if border else "000000")
        self.v_shi.set("FFE400" if border else "E8251F")
        self.sync_style_controls()
        self.schedule_preview(force=True)

    def sync_style_controls(self):
        style = self.sub_style_key()
        try:
            self.sb_barh.configure(state="normal" if style == "바" else "disabled")
            self.sb_pad.configure(state="normal" if style == "박스" else "disabled")
        except Exception:
            pass

    # ------------------------------------------------------------ 프리셋
    def refresh_presets(self, select=None):
        names = list(sm.list_presets())
        self.cb_preset.configure(values=[NO_PRESET] + names)
        want = select if select is not None else self.v_preset.get()
        self.v_preset.set(want if want in names else NO_PRESET)

    def load_preset_by_name(self, name, quiet=False):
        try:
            vals = sm.load_preset(name)
        except Exception as e:
            if not quiet:
                messagebox.showwarning("프리셋", f"프리셋을 불러오지 못했습니다:\n{e}")
            return False
        self.apply_preset(vals)
        self.v_preset.set(name)
        if not quiet:
            desc, _ = sm.preset_info(name)
            self.log(f"프리셋 '{name}' 을(를) 불러왔습니다" + (f" — {desc}" if desc else ""))
        return True

    def on_preset_pick(self):
        name = self.v_preset.get()
        if not name or name == NO_PRESET:
            return
        if self.load_preset_by_name(name):
            self.save_state()

    def apply_preset(self, vals):
        def num(key):
            try:
                return f"{float(vals[key]):g}"
            except Exception:
                return None
        if "화면모드" in vals and vals["화면모드"] in MODE_LABELS:
            self.v_mode.set(vals["화면모드"])
        if "배경색" in vals:
            self.v_bgcolor.set(str(vals["배경색"]).lstrip("#").upper())
        if "배경이미지" in vals:
            self.v_bgimage.set("" if vals["배경이미지"] in (None, "") else str(vals["배경이미지"]))
        if num("세로이동"):
            self.v_vshift.set(num("세로이동"))
        if num("위자르기"):
            self.v_crop_t.set(num("위자르기"))
        if num("아래자르기"):
            self.v_crop_b.set(num("아래자르기"))
        if "원본확대" in vals:
            self.v_zoom.set(num("원본확대") or "100")
        if "가로이동" in vals:
            self.v_hpan.set(num("가로이동") or "0")
        if "원본세로이동" in vals:
            self.v_vpan.set(num("원본세로이동") or "0")
        for key, var in (("상단크기", self.v_lg_tp), ("상단가로", self.v_lg_tx), ("상단세로", self.v_lg_ty),
                         ("하단크기", self.v_lg_bp), ("하단가로", self.v_lg_bx), ("하단세로", self.v_lg_by),
                         ("하단2크기", self.v_lg_b2p), ("하단2가로", self.v_lg_b2x), ("하단2세로", self.v_lg_b2y)):
            if key in vals and num(key) is not None:
                var.set(num(key))
        if "제목" in vals:
            self.v_title.set(bool(vals["제목"]))
        if "제목크기" in vals:
            v = vals["제목크기"]
            self.v_tsize.set("자동" if v in (None, "", "자동") else f"{float(v):g}")
        if num("제목가로비율"):
            self.v_tratio.set(num("제목가로비율"))
        if "제목Y" in vals:
            v = vals["제목Y"]
            self.v_ty.set("자동" if v in (None, "", "자동") else f"{float(v):g}")
        if "제목색" in vals:
            self.v_tcolor.set(str(vals["제목색"]).lstrip("#").upper())
        if "자막" in vals:
            self.v_sub.set(bool(vals["자막"]))
        if "자막스타일" in vals and vals["자막스타일"] in STYLE_LABELS:
            self.v_sstyle.set(STYLE_LABELS[vals["자막스타일"]])
        if num("글자크기"):
            self.v_ssize.set(num("글자크기"))
        if "글자색" in vals:
            self.v_scolor.set(str(vals["글자색"]).lstrip("#").upper())
        if "박스색" in vals:
            self.v_sbar.set(str(vals["박스색"]).lstrip("#").upper())
        if "강조색" in vals:
            self.v_shi.set(str(vals["강조색"]).lstrip("#").upper())
        if num("바높이"):
            self.v_barh.set(num("바높이"))
        if num("간격"):
            self.v_sgap.set(num("간격"))
        if num("테두리두께"):
            self.v_spad.set(num("테두리두께"))
        if "반응형" in vals:
            self.v_react.set(bool(vals["반응형"]))
        if "모델" in vals:
            self.v_model.set(str(vals["모델"]))
        if "가속" in vals:
            self.v_accel.set({v: k for k, v in ACCEL_CHOICES.items()}.get(str(vals["가속"]).lower(), "자동"))
        if "영상인코더" in vals:
            self.v_encoder.set(ENCODER_CPU if str(vals["영상인코더"]).lower() == "cpu" else ENCODER_AUTO)
        # 화면에 칸이 없는 값(제목 테두리·최대 크기·위치 등)은 설정에만 덮어쓰기
        self.overlay = {k: v for k, v in vals.items() if k not in GUI_PRESET_KEYS}
        for holder in (self.btn_bg, self.btn_tcolor, self.btn_scolor, self.btn_sbar, self.btn_shi):
            try:
                holder.paint()
            except Exception:
                pass
        self.sync_style_controls()
        self.schedule_preview(force=True)
        self.refresh_gpu()

    def save_current_preset(self):
        cur = self.v_preset.get()
        default = cur if cur and cur != NO_PRESET else "내 설정"
        name = simpledialog.askstring("프리셋 저장", "프리셋 이름을 적어 주세요.\n(같은 이름이 있으면 덮어씁니다)",
                                      initialvalue=default, parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        S = self.settings()
        try:
            sm.save_preset(name, sm.settings_to_preset(S), 설명=sm.preview_summary(S, self.preview_title(S)))
        except Exception as e:
            messagebox.showerror("프리셋 저장", f"저장하지 못했습니다:\n{e}")
            return
        self.refresh_presets(select=name)
        self.log(f"프리셋 '{name}' 을(를) 저장했습니다.  ({sm.프리셋폴더})")
        self.save_state()

    def delete_current_preset(self):
        name = self.v_preset.get()
        if not name or name == NO_PRESET:
            messagebox.showinfo("프리셋", "지울 프리셋을 먼저 목록에서 고르세요.")
            return
        if not messagebox.askyesno("프리셋 삭제", f"프리셋 '{name}' 을(를) 지울까요?"):
            return
        if sm.delete_preset(name):
            self.log(f"프리셋 '{name}' 을(를) 지웠습니다.")
        self.refresh_presets(select=NO_PRESET)
        self.save_state()

    # ------------------------------------------------------------ 설정 모으기
    def settings(self):
        S = sm.load_settings()
        if self.overlay:
            S.update({k: v for k, v in self.overlay.items() if k not in GUI_PRESET_KEYS})
        S["자막"] = self.v_sub.get()
        S["제목"] = self.v_title.get()
        S["모델"] = self.v_model.get().strip() or S["모델"]
        S["음성엔진"] = self.engine_key()          # v1.5.5 — Whisper / Cohere 2.0 / Nano
        S["음성엔진폴백"] = bool(S.get("음성엔진폴백", True))
        S["srt저장"] = self.v_srt.get()
        S["화면모드"] = self.v_mode.get() if self.v_mode.get() in MODE_LABELS else "black"
        S["배경색"] = self.v_bgcolor.get()
        S["배경이미지"] = self.v_bgimage.get().strip()
        S["가속"] = ACCEL_CHOICES.get(self.v_accel.get(), "자동")
        S["영상인코더"] = "cpu" if self.v_encoder.get().startswith("CPU") else "자동"

        def num(var, lo, hi, default=0.0):
            try:
                return max(lo, min(hi, float(var.get())))
            except ValueError:
                return default
        S["세로이동"] = int(num(self.v_vshift, -900, 900))
        S["바높이"] = int(num(self.v_barh, 40, 400, S["바높이"]))
        S["자막스타일"] = self.sub_style_key()
        S["글자색"] = self.v_scolor.get()
        S["박스색"] = self.v_sbar.get()
        S["글자크기"] = int(num(self.v_ssize, 20, 160, S["글자크기"]))
        S["간격"] = int(num(self.v_sgap, 0, 600, S["간격"]))
        S["반응형"] = self.v_react.get()
        S["강조색"] = self.v_shi.get()
        sfile = self.fonts.get(self.v_sfont.get())
        if sfile:
            S["글꼴파일"] = sfile
            S["글꼴이름"] = sm.font_family_name(sfile) or ""
        if S["자막스타일"] == "테두리":
            S["테두리두께"] = max(2, round(S["글자크기"] * 0.08))
        else:
            S["테두리두께"] = num(self.v_spad, 0, 60, S["테두리두께"])   # 박스 여백
        S["위자르기"] = num(self.v_crop_t, 0, 45)
        S["아래자르기"] = num(self.v_crop_b, 0, 45)
        S["원본확대"] = num(self.v_zoom, 100, 300, 100)
        S["가로이동"] = num(self.v_hpan, -100, 100, 0)
        S["원본세로이동"] = num(self.v_vpan, -100, 100, 0)
        S["상단크기"] = num(self.v_lg_tp, 10, 300, 100)
        S["상단가로"] = num(self.v_lg_tx, -1080, 1080, 0)
        S["상단세로"] = num(self.v_lg_ty, -1080, 1080, 0)
        S["하단크기"] = num(self.v_lg_bp, 10, 300, 100)
        S["하단가로"] = num(self.v_lg_bx, -1080, 1080, 0)
        S["하단세로"] = num(self.v_lg_by, -1080, 1080, 0)
        S["하단2크기"] = num(self.v_lg_b2p, 10, 300, 100)
        S["하단2가로"] = num(self.v_lg_b2x, -1080, 1080, 0)
        S["하단2세로"] = num(self.v_lg_b2y, -1080, 1080, 0)
        font_file = self.fonts.get(self.v_tfont.get())
        if font_file:
            S["제목글꼴파일"] = font_file
            S["제목글꼴이름"] = sm.font_family_name(font_file) or ""
        size = self.v_tsize.get().strip()
        S["제목크기"] = None if size in ("", "자동") else num(self.v_tsize, 20, 400)
        ty = self.v_ty.get().strip()
        S["제목Y"] = None if ty in ("", "자동") else num(self.v_ty, 0, 1920, 0)
        S["제목가로비율"] = num(self.v_tratio, 40, 100, S["제목가로비율"])
        S["제목색"] = self.v_tcolor.get()
        # 유튜브 업로드 칸 (설명·태그는 화면에 적은 값이 설정.ini 기본값보다 우선)
        S["유튜브자동"] = bool(self.v_yt.get())
        S["유튜브공개"] = privacy_key(self.v_privacy.get())
        S["유튜브쇼츠태그"] = bool(self.v_hashtag.get())
        # v2.1.1 — 수익 창출 체크 · 받기 폴더
        S["유튜브수익창출"] = bool(self.v_monetize.get())
        S["유튜브다운로드폴더"] = (self.v_ytdl_dir.get() or "").strip()
        # v1.4.2 — 탭을 바꾸면 유튜브 탭의 설명 칸이 사라집니다. 그때 TclError 로
        # 미리보기·제작이 멈추지 않도록 저장된 값을 씁니다.
        S["유튜브설명"] = S.get("유튜브설명", "")
        try:
            if hasattr(self, "txt_desc") and self.txt_desc.winfo_exists():
                S["유튜브설명"] = self.txt_desc.get("1.0", "end").strip()
        except Exception:
            pass
        S["유튜브태그"] = self.v_tags.get().strip()
        # v1.4.0 — 영상 손질 옵션
        S["무음컷"] = bool(self.v_silence.get())
        S["무음임계"] = num(self.v_sil_db, -60, -10, S.get("무음임계", -35))
        S["무음최소"] = num(self.v_sil_min, 0.2, 10, S.get("무음최소", 0.8))
        S["음량정규화"] = bool(self.v_loud.get())
        S["안전영역"] = bool(self.v_safezone.get())
        S["자막효과"] = sm._fx(self.v_subfx.get())
        S["NLE내보내기"] = bool(self.v_nle.get())
        return S

    def current_images(self, quiet=False):
        out = []
        for var, where in ((self.v_top, "상단 로고"), (self.v_bot, "하단 로고 1"), (self.v_bot2, "하단 로고 2")):
            raw = var.get().strip()
            p = Path(raw) if raw else None
            if p and not p.is_file():
                if quiet:
                    p = None
                else:
                    messagebox.showwarning("쇼츠 메이커", f"{where} 이미지를 찾을 수 없습니다:\n{p}")
                    return None
            out.append(p)
        return tuple(out)

    def collect(self):
        if not self.ffmpeg:
            self.ffmpeg_missing_help()
            return None
        video = Path(self.v_video.get().strip() or ".")
        if not video.is_file():
            messagebox.showwarning("쇼츠 메이커", "원본 영상을 선택하세요.")
            return None
        if self.e_start.get().strip():   # 칸에 적고 [추가]를 안 눌렀으면 자동으로 추가
            self.add_item()
            if self.e_start.get().strip():
                return None
        S = self.settings()
        try:
            jobs = sm.parse_commands(self.cmd.get("1.0", "end"), S["기본길이"])
        except ValueError as e:
            messagebox.showwarning("명령어 확인", str(e))
            return None
        images = self.current_images()
        if images is None:
            return None
        self.save_state()
        return video, jobs, S, images

    # ------------------------------------------------------------ 실행
    def start(self):
        if self.busy:
            return
        got = self.collect()
        if not got:
            return
        video, jobs, S, images = got
        self._launch(video, jobs, S, images)

    def _launch(self, video, jobs, S, images):
        """제작 실행 — 창의 [제작 시작]과 폴더 감시가 함께 씁니다"""
        if self.busy:
            return
        yt = {k: v for k, v in sm.youtube_options(S).items()}
        if yt["자동"] and not self.ensure_youtube_ready():
            return
        try:                                  # 창에서 적은 유튜브 값을 설정.ini 에도 기억시킴
            sm.save_youtube_settings(yt)
        except Exception as e:
            self.log(f"※ 유튜브 설정을 설정.ini에 저장하지 못했습니다: {e}")
        self.set_busy(True, "제작 중…" if not yt["자동"] else "제작 · 유튜브 업로드 중…")
        self.stop_flag.clear()
        # v2.1.9 — 작업 스레드가 Tk 변수를 직접 읽지 않게 여기서 값을 읽어 둡니다
        try:
            out_dir = self.v_out.get()
        except Exception:
            out_dir = ""
        try:
            use_edit = bool(self.v_edit.get()) and bool(S.get("자막"))
        except Exception:
            use_edit = False
        try:
            watch_on = bool(self.v_watch.get())
        except Exception:
            watch_on = False
        thumb = getattr(self, "thumb_file", "") or ""

        def work():
            try:
                self.q.put(f"━━ 제작 시작: {video.name} ({len(jobs)}개)")
                if yt["자동"]:
                    self.q.put(f"  제작이 끝나면 유튜브에 올립니다 ({PRIVACY_LABELS.get(yt['공개'], yt['공개'])})")
                made = sm.render_jobs(self.ffmpeg, self.ffprobe, video, jobs, S, images,
                                      out_dir=out_dir, should_stop=self.stop_flag.is_set,
                                      edit_cb=self.edit_bridge if use_edit else None,
                                      upload_cb=(lambda p, t: self.upload_bridge(
                                          p, t, yt, watch=watch_on, thumb=thumb))
                                      if yt["자동"] else None)
                self.q.put(("done", made))
            except Exception as e:
                self.q.put(f"✖ 실패: {e}")
                self.q.put(("done", []))

        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        self.stop_flag.set()
        self.v_status.set("지금 만드는 것까지 끝내고 멈춥니다…")
        self.log("지금 만드는 쇼츠까지 끝내고 멈춥니다...")

    EDIT_WAIT_TIMEOUT = 1800.0      # 자막 수정 창을 기다리는 최대 시간(초) — v2.1.9

    def edit_bridge(self, idx, n, label, start, dur, chunks, from_cache):
        """제작 스레드에서 호출: 화면 쪽에 수정 창을 띄우고 결과가 나올 때까지 기다림

        v2.1.9 — 무한정 기다리지 않습니다(30분 타임아웃). 수정 창을 못 띄우거나 앱을 닫으면
        None(취소)으로 풀어 '제작 중'에 영구히 갇히지 않게 합니다.
        """
        holder, ev = {}, threading.Event()
        try:
            self._edit_waits = [x for x in (getattr(self, "_edit_waits", []) or [])
                                if not x[1].is_set()]
        except Exception:
            self._edit_waits = []
        self._edit_waits.append((holder, ev))
        self.q.put(("edit", ((idx, n, label, start, dur), chunks, from_cache, holder, ev)))
        if not ev.wait(timeout=float(getattr(self, "EDIT_WAIT_TIMEOUT", 1800.0))):
            holder["result"] = None
            try:
                self.q.put("  ※ 자막 확인·수정을 기다리다 시간이 지나 이 구간은 자막 없이 계속합니다.")
            except Exception:
                pass
        try:
            self._edit_waits = [x for x in self._edit_waits if x[1] is not ev]
        except Exception:
            pass
        return holder.get("result")

    def open_editor(self, payload):
        info, chunks, from_cache, holder, ev = payload

        def done(result):
            holder["result"] = result
            ev.set()
        try:
            SubtitleEditor(self.root, info, chunks, from_cache, done)
        except Exception as e:
            # v2.1.9 — 수정 창을 띄우지 못해도 대기 중인 제작 스레드를 반드시 풀어 줍니다
            try:
                self.log(f"※ 자막 확인·수정 창을 열지 못했습니다: {e}")
            except Exception:
                pass
            holder.setdefault("result", None)
            ev.set()

    def pick_watch_dir(self):
        """감시할 폴더 고르기"""
        p = filedialog.askdirectory(title="새 녹화가 쌓이는 폴더 고르기",
                                    initialdir=self.v_watch_dir.get().strip() or str(sm.입력))
        if p:
            self.v_watch_dir.set(p)
            self.save_state()
            if self.v_watch.get():          # 켜 둔 채 폴더를 바꾸면 새 폴더로 다시 시작
                self.restart_watch()
            else:
                self.refresh_auto_bar_all()

    def _stop_watchers(self, wait=1.0):
        """도는 감시 스레드에게 각자의 Event 로 멈추라고 하고 잠깐 기다립니다 (v2.1.9)

        예전에는 watch_flag 하나를 0.4초만 세웠다 끄기 때문에(poll 0.5초 간격) 옛 스레드가
        신호를 놓치면 영원히 살아 남았습니다. 이제 세대마다 Event 를 따로 두고,
        한 번 세운 Event 는 다시 지우지 않습니다.
        """
        events = list(getattr(self, "_watch_events", []) or [])
        try:
            events.append(self.watch_flag)
        except Exception:
            pass
        seen_ids = set()
        for ev in events:
            if ev is None or id(ev) in seen_ids:
                continue
            seen_ids.add(id(ev))
            try:
                ev.set()
            except Exception:
                pass
        threads = list(getattr(self, "_watch_threads", []) or [])
        for t in threads:
            if t is None or t is threading.current_thread():
                continue
            try:
                if t.is_alive():
                    t.join(timeout=max(0.05, float(wait)))
            except Exception:
                pass
        try:
            self._watch_threads = [t for t in threads if t is not None and t.is_alive()]
        except Exception:
            pass
        # 이미 세워 둔(죽은) 세대 Event 는 잊고, 새 세대가 붙일 자리만 남깁니다
        try:
            self._watch_events = [ev for ev in events
                                  if ev is not None and ev is not self.watch_flag
                                  and not ev.is_set()]
        except Exception:
            self._watch_events = []
        # v2.3.1 — 돌고 있는 실시간 화면 분석(ffmpeg 포함)도 바로 끊습니다
        for _lv in list((getattr(self, "_live_videos", {}) or {}).values()):
            try:
                if _lv is not None and hasattr(_lv, "cancel"):
                    _lv.cancel()
            except Exception:
                pass

    def _mark_watch_seen(self, path):
        """Auto 감시로 처리한 파일 표시 — 작업이 실제로 시작된 뒤에만 부릅니다 (v2.1.9)"""
        path = Path(path)
        w = getattr(self, "_watch_watcher", None)
        try:
            if w is not None and Path(w.folder).resolve() == path.parent.resolve():
                w.mark_handled(path)
                return
        except Exception:
            pass
        folder = path.parent
        try:
            seen = watcher.load_seen(folder)
            watcher.mark_seen(seen, path)
            watcher.save_seen(seen, folder)
        except Exception:
            pass

    def restart_watch(self):
        """감시 폴더가 바뀌었을 때 — 예전 스레드를 멈추고 새 폴더로 다시 지켜봅니다 (v1.5.1)

        v2.1.9 — 화면을 멈추던 0.4초 기다림을 없앴습니다. 세대별 Event 로 옛 스레드를
        확실히 끝낸 뒤 새 스레드를 만듭니다(이중 감시 방지).
        """
        was_on = bool(self.v_watch.get())
        self._stop_watchers()
        if was_on:
            self.toggle_watch()
        else:
            self.refresh_auto_bar_all()

    # ------------------------------------------------------------ AUTO 상태 표시 (v1.5.1)
    def auto_status_text(self, short=False):
        """AUTO 바·상태 줄에 보여 줄 한 줄 — 지금 무엇을 하는지 실시간으로

        short=True 이면 하단 상태 줄용 짧은 글(폴더 이름은 AUTO 바에만).
        """
        try:
            on = bool(self.v_watch.get())
        except Exception:
            on = False
        if not on:
            return ""
        stage = (self.v_auto_stage.get() or "대기").strip()
        detail = (self.v_auto_detail.get() or "").strip()
        name = (self.v_auto_file.get() or "").strip()
        if short and len(name) > 18:
            name = name[:16] + "…"
        try:
            folder = Path(self.v_watch_dir.get().strip() or sm.입력)
        except Exception:
            folder = Path(str(sm.입력))
        folder_name = folder.name or str(folder)
        at = self.v_auto_seen_at.get().strip()
        folder_bit = "" if short else f" · 폴더: {folder_name}"
        if stage in ("대기", "감시 중"):
            return (f"🔴 AUTO 감시 중{folder_bit} · 새 파일 대기 중"
                    + (f" (마지막 확인 {at})" if at else ""))
        if stage == "녹화 중":
            return (f"🔴 AUTO 녹화 중: {name or folder_name} — "
                    f"{detail or '실시간 받아적기'}")
        if stage == "구간 찾기 완료":
            return (f"🔴 AUTO ✅ 구간 찾기 완료 — {detail or '확인 후 제작하세요'}"
                    + (f" · {name}" if name else ""))
        if stage == "감지":
            return f"🔴 AUTO · 새 파일 감지: {name} · 복사 완료 대기 중…"
        if stage == "대기 중":
            return f"🔴 AUTO 대기: {name} — {detail or '다른 작업이 끝나기를 기다립니다'}"
        if stage == "처리 중":
            return f"🔴 AUTO 처리 중: {name} — {detail or '작업 중'}"
        if stage == "완료":
            return f"🔴 AUTO 완료: {name}" + (f" — {detail}" if detail else "")
        if stage == "취소":
            return f"🔴 AUTO 취소: {name or folder_name}" + (f" — {detail}" if detail else "")
        if stage == "오류":
            return f"🔴 AUTO 오류: {name or folder_name}" + (f" — {detail}" if detail else "")
        return f"🔴 AUTO · {stage}" + (f" — {detail}" if detail else "")

    def set_auto_status(self, stage, detail="", file=""):
        """AUTO 상태를 바꾸고 화면(상태 줄·AUTO 바·진행 기록)에 바로 보이게 (v1.5.1)"""
        try:
            self.v_auto_stage.set(str(stage or ""))
            if detail is not None:
                self.v_auto_detail.set(str(detail or ""))
            if file is not None and str(file):
                self.v_auto_file.set(str(file))
            text = self.auto_status_text()
            changed = (text != self.v_watch_state.get())
            self.v_watch_state.set(text)
            if text:
                short_text = self.auto_status_text(short=True)
                if len(short_text) > 44:
                    short_text = short_text[:43] + "…"
                self.v_status.set(short_text)
        except Exception:
            return
        # 같은 문구를 여러 번 찍지 않습니다 (감시가 2초마다 도는 것을 기록이 뒤덮지 않게)
        if changed and text:
            self.log(f"  {text}")
        self.refresh_auto_bar_all()

    def refresh_auto_bar_all(self):
        """보이는 탭의 AUTO 바를 다시 그립니다 (없으면 조용히 넘어감)"""
        for name in ("land_panel",):
            panel = getattr(self, name, None)
            if panel is None:
                continue
            try:
                panel.refresh_auto_bar()
            except Exception:
                pass

    def apply_auto_state(self, d):
        """감시 스레드가 보낸 상태 — 화면 스레드에서 반영 (v1.5.1)"""
        d = d or {}
        stage = str(d.get("stage") or "")
        if d.get("at"):
            self.v_auto_seen_at.set(str(d["at"]))
        if stage == "대기":
            # 살펴보기만 한 경우 — 이미 처리 중이면 그 표시를 지우지 않습니다
            if (self.v_auto_stage.get() or "") in ("", "대기", "감시 중", "완료"):
                self.set_auto_status("대기", "")
            else:
                try:
                    self.v_watch_state.set(self.auto_status_text())
                except Exception:
                    pass
            return
        self.set_auto_status(stage, d.get("detail") or "", d.get("file") or "")

    def toggle_watch(self):
        """폴더 감시 켜기/끄기 — 새 녹화가 '다 쓰이면' 지금 탭의 작업을 자동 시작"""
        if self.v_watch.get():
            if not self.ffmpeg:
                self.v_watch.set(False)
                self.ffmpeg_missing_help()
                return
            folder = Path(self.v_watch_dir.get().strip() or sm.입력)
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self.v_watch.set(False)
                messagebox.showerror("쇼츠 메이커", f"감시 폴더를 만들 수 없습니다:\n{folder}\n{e}")
                return
            self._stop_watchers()            # 앞선 감시 스레드는 확실히 끝내고 (v2.1.9)
            stop_ev = threading.Event()
            self.watch_flag = stop_ev        # 이 세대의 정지 Event (live_stt 도 이걸 봅니다)
            self._watch_events = [ev for ev in (getattr(self, "_watch_events", []) or [])
                                  if ev is not None and not ev.is_set()]
            self._watch_events.append(stop_ev)
            self._begun.clear()
            self._watch_waiting = set()
            self.save_state()
            try:                       # v1.5.6 — 실시간 받아쓰기 켜기/끄기를 설정.ini 에도 저장
                import landscape_maker as _lm_w
                _lm_w.save_land_settings({"실시간받아쓰기": bool(self.v_live.get()),
                                          "실시간화면분석": bool(self.v_livevideo.get()),
                                          "Auto동작": str(self.v_auto_mode.get() or "full")})
            except Exception:
                pass
            # v1.4.0 — Auto 모드: 유튜브에 올릴 수 있으면 구간별 자동 업로드까지, 아니면 자르기만
            self._auto_upload = self.auto_youtube_ready()
            if self._auto_upload:
                try:
                    if self.land_panel is not None:
                        self.land_panel.v["yt"].set(True)
                    self.v_yt.set(True)
                    self.on_upload_toggle(quiet=True)
                    self.log("  · Auto 모드: 만든 구간을 유튜브에 차례로 올립니다")
                except Exception:
                    pass
            self.log(f"Auto 모드 시작: {folder} — 새 영상이 다 쓰이면 자동으로 시작합니다")
            self.v_auto_file.set("")
            self.set_auto_status("대기", "")
            th = threading.Thread(target=self._watch_loop, args=(folder, stop_ev), daemon=True)
            self._watch_threads.append(th)
            th.start()
        else:
            self._stop_watchers()
            self.v_auto_stage.set("")
            self.v_auto_detail.set("")
            self.v_watch_state.set("")
            self.refresh_auto_bar_all()
            self.log("Auto 모드를 끕니다 — 폴더 감시를 멈춥니다.")

    def _watch_loop(self, folder, stop_ev=None):
        """감시 스레드 — 파일이 안정되면 화면 스레드에 넘깁니다

        v2.1.9 — 이 세대만의 stop_ev 를 보고, 처리 표시(defer_seen)는 작업이 실제로
        시작된 뒤 화면 쪽이 mark_handled 로 남깁니다.
        """
        stop_ev = stop_ev if stop_ev is not None else self.watch_flag
        w = watcher.FolderWatcher(
            folder, on_file=self._watch_file_seen,
            log=lambda m: self.q.put(m), stop=stop_ev.is_set,
            tick=lambda n, at: self.q.put(("autostate", {"stage": "대기", "at": at})),
            on_state=lambda d: self.q.put(("autostate", d)),
            on_growing=self._watch_growing, defer_seen=True)
        self._watch_watcher = w
        try:
            w.run()
        finally:
            if getattr(self, "_watch_watcher", None) is w:
                self._watch_watcher = None

    def _watch_growing(self, path):
        """감시 스레드에서 호출 — 녹화 중인 파일을 알아봤을 때 (v1.5.6)

        여기서는 직접 일하지 않고 화면 스레드로 넘깁니다 (설정·화면 값은 화면 스레드에서).
        """
        path = Path(path)
        self.q.put(("call", lambda p=path: self._start_live(p)))

    def _live_settings(self):
        """실시간 받아쓰기에 쓸 음성 설정 — 지금 16:9 탭(기사) 설정 그대로 (v1.5.6)"""
        try:
            if self.land_panel is not None:
                S = self.land_panel.settings()
            else:
                S = self.settings()
        except Exception:
            try:
                S = dict(self.settings())
            except Exception:
                S = {}
        S["초기프롬프트"] = ""       # 녹화 중에는 기사 힌트를 넣지 않습니다 (기사가 아직 없을 수 있음)
        return S

    def _start_live(self, path):
        """녹화 중인 파일의 실시간 받아쓰기 + 화면·얼굴 분석 시작 — 화면 스레드 (v1.5.6 · v2.3.0)

        v2.3.0 — 받아쓰기(live_stt.LiveTranscriber)와 나란히 화면 분석(live_video.LiveVideoAnalyzer)을
                 따로 스레드로 돌립니다. 둘 다 녹화가 끝나면 남은 끝부분만 마무리해
                 녹화 종료 직후 구간 찾기(기사·자동)에 그대로 넘깁니다.
        """
        path = Path(path)
        key = str(path)
        try:
            live_on = bool(self.v_live.get())
        except Exception:
            live_on = True
        try:
            livev_on = bool(self.v_livevideo.get())
        except Exception:
            livev_on = True
        if not live_on and not livev_on:
            self.log("  · 실시간 분석이 꺼져 있어, 녹화가 끝난 뒤에 분석합니다")
            return
        if key in self._begun:           # 이미 녹화가 끝나 분석을 시작한 파일
            return
        if not self.ffmpeg:
            self.log("  ※ ffmpeg 가 없어 실시간 분석을 시작하지 못했습니다")
            return
        started = []
        old = (getattr(self, "_lives", {}) or {}).get(key)
        if live_on and not (old is not None and not old.done()):
            try:
                import live_stt
                lt = live_stt.LiveTranscriber(
                    path, self.ffmpeg, self._live_settings(), ffprobe=self.ffprobe,
                    on_progress=lambda d, nm=path.name, p=path: self.q.put(
                        ("autostate", {"stage": "녹화 중", "file": nm,
                                       "detail": self._live_detail_for(p)})),
                    log=lambda m: self.q.put(m),
                    stop=self.watch_flag.is_set)
                self._lives[key] = lt
                lt.start()
                started.append("받아적기")
            except Exception as e:
                self.log(f"  ※ 실시간 받아쓰기를 시작하지 못했습니다: {e} — 녹화가 끝난 뒤 분석합니다")
        if getattr(self, "_live_videos", None) is None:
            self._live_videos = {}
        oldv = self._live_videos.get(key)
        if livev_on and not (oldv is not None and not oldv.done()):
            try:
                import live_video
                lv = live_video.LiveVideoAnalyzer(
                    path, self.ffmpeg, self._live_settings(), ffprobe=self.ffprobe,
                    on_progress=lambda d, nm=path.name, p=path: self.q.put(
                        ("autostate", {"stage": "녹화 중", "file": nm,
                                       "detail": self._live_detail_for(p)})),
                    log=lambda m: self.q.put(m),
                    stop=self.watch_flag.is_set)
                self._live_videos[key] = lv
                lv.start()
                started.append("화면·얼굴 분석")
            except Exception as e:
                self.log(f"  ※ 실시간 화면 분석을 시작하지 못했습니다: {e} — 녹화가 끝난 뒤 분석합니다")
        if started:
            self.set_auto_status("녹화 중", "녹화 중 — 실시간 " + " + ".join(started) + " 시작", path.name)

    def _live_detail_for(self, path):
        """지금 녹화 중인 파일의 실시간 상태 한 줄 — 받아쓰기 + 화면·얼굴 (v2.3.0)"""
        bits = []
        try:
            lt = (getattr(self, "_lives", {}) or {}).get(str(path))
            if lt is not None:
                bits.append(f"실시간 받아적기 ({self._live_text(lt.state())})")
        except Exception:
            pass
        try:
            lv = (getattr(self, "_live_videos", {}) or {}).get(str(path))
            if lv is not None:
                bits.append(f"화면·얼굴 ({self._live_video_text(lv.state())})")
        except Exception:
            pass
        return " · ".join(bits) or "실시간 분석 중"

    @staticmethod
    def _live_text(state):
        """실시간 받아쓰기 상태 → '04:30까지 · 누적 512단어' (v1.5.6)"""
        d = state or {}
        try:
            if "pos" not in d and "words" not in d:
                return "받아적는 중"
            pos = float(d.get("pos") or 0.0)
            words = int(d.get("words") or 0)
            return f"{sm.fmt_time(pos)}까지 · 누적 {words}단어"
        except Exception:
            return "받아적는 중"

    @staticmethod
    def _live_video_text(state):
        """실시간 화면·얼굴 분석 상태 → '04:30까지 · 화면 540줄' (v2.3.0)"""
        d = state or {}
        try:
            if "pos" not in d and "rows" not in d:
                return "화면 분석 중"
            pos = float(d.get("pos") or 0.0)
            rows = int(d.get("rows") or 0)
            face = int(d.get("face") or 0)
            return (f"{sm.fmt_time(pos)}까지 · 화면 {rows}줄"
                    + (f" · 얼굴 {face}줄" if face else ""))
        except Exception:
            return "화면 분석 중"


    def _watch_file_seen(self, path):
        """감시 스레드에서 호출 — **바로** 화면 스레드에 넘깁니다 (여기서 기다리지 않음)

        v1.5.1 — 예전에는 이 함수가 감시 스레드 안에서 `while self.busy` 로 최대 30분을
        기다렸습니다. 그동안 감시가 멈춘 데다 화면에는 아무 말도 없어 '감감무소식'이었습니다.
        """
        path = Path(path)
        # 감시 스레드가 이미 '새 파일 감지'를 알렸습니다 — 여기서는 시작만 예약합니다
        self.q.put(("call", lambda p=path: self._watch_begin(p)))

    def _watch_begin(self, path, waited=0.0):
        """새 영상으로 지금 탭의 작업을 시작 (16:9 탭이면 기사 매칭부터) — v1.5.1 상태 표시

        v1.5.6 — 녹화 중에 미리 받아쓴 낱말이 있으면 그대로 기사 분석에 넘깁니다
                 (음성 인식 대기 없이 바로 기사 대조 → 자르기 → 검증).
        v2.3.0 — 녹화 중 미리 훑어 둔 화면·얼굴 rows 를 그대로 넘겨 비디오 재스캔을 없앱니다.
                 Auto 동작 '구간만 찾기'면 구간 카드만 띄우고 자르기·업로드는 하지 않습니다.
        """
        path = Path(path)
        key = str(path)
        waiting = getattr(self, "_watch_waiting", None)
        if waiting is None:
            waiting = set()
            self._watch_waiting = waiting
        if key in self._begun and not getattr(self, "busy", False):
            # v2.3.1 — 이미 시작한 파일이면 다시 시작하지 않음 (단, 다른 작업이 도는 중이면 아래 대기 흐름 유지)
            return
        if key in self._begun and getattr(self, "busy", False) and waited < 1800:
            return                       # 이미 이 파일로 작업을 시작했습니다 — 중복 예약하지 않음
        if waited == 0 and key in waiting:
            return                       # 이미 끝부분 마무리를 기다리는 체인이 있습니다
        lives = getattr(self, "_lives", None) or {}
        lvids = getattr(self, "_live_videos", None) or {}
        lt = lives.get(key)
        lv = lvids.get(key)
        # v1.5.6 — 미리 받아쓰기/화면 분석이 아직 끝마무리 중이면 조금만 기다렸다가 시작
        pending = (lt is not None and not lt.done()) or (lv is not None and not lv.done())
        if pending and waited < 300:
            waiting.add(key)
            self.set_auto_status("녹화 중",
                                 f"녹화 끝 — 마지막 남은 부분 마무리 중 "
                                 f"({self._live_detail_for(path)})", path.name)
            try:
                self.root.after(700, lambda: self._watch_begin(path, waited + 0.7))
            except Exception:
                pass
            return
        waiting.discard(key)
        if pending:
            # v2.3.1 — 기다려도 끝나지 않았으면 미완료 결과를 쓰지 않고, 돌고 있는 분석은 끕니다
            try:
                if lv is not None and not lv.done() and hasattr(lv, "cancel"):
                    lv.cancel()
            except Exception:
                pass
            self.log("  · 실시간 화면 분석이 제때 끝나지 않아 결과를 쓰지 않습니다 — 녹화가 끝난 뒤 다시 훑습니다")
            try:
                self._live_videos.pop(key, None)
            except Exception:
                pass
            precomputed = None
            lv = None
        self._begun.add(key)
        prewords = None
        if lt is not None:
            try:
                prewords = lt.words_now() or None
            except Exception:
                prewords = None
            try:
                self._lives.pop(key, None)
            except Exception:
                pass
            if prewords:
                tail = (f" · 영상 밖 {lt.state().get('audio', 0):.0f}초까지 확인"
                        if lt.state().get("audio") else "")
                self.log(f"  · 미리 받아쓴 낱말 {len(prewords)}개를 그대로 씁니다 "
                         f"— 음성 인식 대기 없이 바로 기사 분석{tail}")
            else:
                self.log("  · 미리 받아쓴 낱말이 없습니다 — 평소처럼 처음부터 받아씁니다")
        precomputed = None
        if lv is not None:
            try:
                lvid = self._live_videos.pop(key, None)
            except Exception:
                lvid = None
            try:
                res = lv.result() if hasattr(lv, "result") else lvid
            except Exception:
                res = None
            if res and res.get("취소"):
                self.log("  · 실시간 화면 분석이 취소되어 결과를 쓰지 않습니다 — 녹화가 끝난 뒤 다시 훑습니다")
                res = None
            elif res and not res.get("ok"):
                why = " · ".join(str(x) for x in (res.get("이유") or [])) or str(res.get("error") or "")
                self.log(f"  · 미리 훑은 화면 분석이 완성되지 않았습니다"
                         + (f" ({why})" if why else "")
                         + " — 녹화가 끝난 뒤 다시 훑습니다")
                res = None
            if res and res.get("ok") and (res.get("얼굴rows") or res.get("스튜디오rows")):
                precomputed = res
                stv = lv.state() if hasattr(lv, "state") else {}
                self.log(f"  · 미리 훑은 화면·얼굴 분석을 그대로 씁니다 — "
                         f"화면 {len(res.get('스튜디오rows') or [])}줄 · "
                         f"얼굴 {len(res.get('얼굴rows') or [])}줄 "
                         f"(녹화 중 {stv.get('chunks', 0)}토막 · 다시 훑지 않음)")
                # v2.3.1 — 얼굴만 실패했으면 화면 결과는 그대로 쓰고 얼굴만 다시 확인하게 둡니다
                if res.get("얼굴활성") and not res.get("얼굴ok"):
                    self.log(f"  · 얼굴 분석만 실패({res.get('얼굴상태') or '오류'}) — "
                             "화면 결과는 그대로 쓰고 얼굴만 다시 확인합니다")
                if res.get("화면실패프레임"):
                    self.log(f"  · 화면 분류 실패 {res.get('화면실패프레임')}프레임 — "
                             "그 프레임은 경계 판단에서 뺐습니다")
            elif res is not None:
                self.log("  · 미리 훑은 화면 분석이 완성되지 않아 녹화가 끝난 뒤 화면을 다시 훑습니다")
        if self.busy:                       # 다른 제작이 끝나기를 기다렸다가 다시 (화면은 멈추지 않음)
            if waited >= 1800:
                self.log(f"  ※ {path.name}: 다른 작업이 오래 걸려 이번 파일은 건너뜁니다")
                self.set_auto_status("오류", "다른 작업이 길어 건너뜀", path.name)
                self._begun.discard(key)     # v2.1.9 — 처리 표시를 남기지 않아 다음에 다시 잡음
                return
            self.set_auto_status("대기 중", "다른 작업이 끝나기를 기다립니다", path.name)
            try:
                self.root.after(3000, lambda: self._watch_begin(path, waited + 3.0))
            except Exception:
                pass
            return
        self.set_auto_status("처리 중", "원본 영상으로 잡는 중", path.name)
        self.v_video.set(str(path))
        self.show_duration()
        # v2.3.0 — 지난 녹화에서 받아쓴 내용으로 자동 채운 기사·제목·설명은 새 녹화가 오면 지웁니다
        # v2.3.1 — 사용자가 직접 쓰거나 고친 것은 남깁니다 (clear_auto_articles 가 값이 바뀐 것을 보존)
        try:
            if self.land_panel is not None and hasattr(self.land_panel, "clear_auto_articles"):
                af = str(getattr(self.land_panel, "_articles_auto_for", "") or "")
                auto_any = bool(getattr(self.land_panel, "_articles_auto", None)
                                or getattr(self.land_panel, "_auto_titles", None)
                                or getattr(self.land_panel, "_seg_desc_auto", None))
                if auto_any and af != str(path):
                    self.land_panel.clear_auto_articles()
        except Exception:
            pass
        try:
            has_articles = bool(self.land_panel is not None and self.land_panel.articles())
        except Exception as e:
            self.log(f"※ 기사 원고를 읽지 못했습니다: {e}")
            has_articles = False
        # v2.0.0 — 기사가 없어도 '얼굴로만 찾기'가 켜져 있으면 얼굴로 구간을 찾습니다
        # v2.0.4 — '찾기 방식' 콤보(복합 판단/얼굴·화면만/기사 원고만)를 그대로 따릅니다
        face_only = False
        combo = False
        find_mode = ""
        try:
            if self.land_panel is not None:
                face_only = bool(self.land_panel.v["얼굴단독"].get())
                combo = bool(self.land_panel.combo_options()["사용"])
                find_mode = str(self.land_panel.search_mode())
        except Exception:
            face_only, combo, find_mode = False, False, ""
        try:
            auto_mode = str(self.v_auto_mode.get() or "full")
        except Exception:
            auto_mode = "full"
        segments_only = (auto_mode == "segments")
        if self.land_panel is not None and (self.mode == "land" or has_articles):
            if has_articles and self.mode != "land":
                self.set_mode("land")            # Auto 모드 — 기사가 있으면 16:9 기사 흐름
            self.land_panel.set_video(path)      # 원본 영상 칸에 이 파일을 잡습니다
            self.show_duration()
            action = watcher.plan_action("land", has_articles, face_only=face_only,
                                         combo=combo)
            if not has_articles and action == "land_default":
                # v2.3.0 — 기사가 없어도 화면·음성으로 기사 구간을 자동으로 나눕니다
                action = "land_face"
            if find_mode:
                self.log(f"  · 찾기 방식 — {find_mode}")
            self.log("  · Auto 동작 — " + ("구간만 찾기 (확인 후 제작)" if segments_only
                                           else "끝까지 자동 (자르기+유튜브)"))
            self.log(f"  · Auto 모드: {path.name} — "
                     + {"land_articles": "기사로 구간 찾기",
                        "land_face": "기사 없이 화면·음성으로 구간 나누기"
                                     if not has_articles else "얼굴·화면으로 구간 찾기",
                        "land_default": "16:9 제작"}.get(action, action))
            if segments_only and action in ("land_articles", "land_face"):
                self.set_auto_status(
                    "처리 중",
                    "구간 찾는 중 (확인 후 제작)" if has_articles
                    else "기사 없이 구간 나누는 중 (확인 후 제작)", path.name)
            else:
                self.set_auto_status(
                    "처리 중",
                    {"land_articles": "기사로 구간 찾는 중",
                     "land_face": "구간 나누는 중" if not has_articles else "얼굴로 구간 찾는 중",
                     }.get(action, "16:9 제작 중"),
                    path.name)
            try:
                if action == "land_articles":
                    if segments_only or precomputed is not None:
                        self.land_panel.find_by_articles(
                            auto_start=not segments_only, prewords=prewords,
                            precomputed=precomputed, confirm_only=segments_only)
                    else:
                        self.land_panel.find_by_articles(auto_start=True, prewords=prewords)
                elif action == "land_face":
                    if segments_only or precomputed is not None or prewords is not None:
                        self.land_panel.find_by_face(
                            auto_start=not segments_only, prewords=prewords,
                            precomputed=precomputed, auto_split=True, confirm_only=segments_only)
                    else:
                        self.land_panel.find_by_face(auto_start=True)
                else:
                    self.land_panel.start()
            except Exception as e:
                self.log(f"  ✖ Auto 모드: {path.name} — 시작하지 못했습니다: {e}")
                self.set_auto_status("오류", f"시작하지 못했습니다 ({e})", path.name)
                self._begun.discard(key)
                return
            # v2.1.9 — 작업이 실제로 시작된(busy=True) 경우에만 처리 표시를 남깁니다
            if self.busy:
                self._mark_watch_seen(path)
            else:
                self._begun.discard(key)
            return
        if self.mode != "shorts":
            self.set_mode("shorts")          # 썸네일 탭이면 쇼츠 제작으로
        S = self.settings()
        try:
            jobs = sm.parse_commands(self.cmd.get("1.0", "end"), S["기본길이"])
        except ValueError:
            jobs = [(0.0, float(S["기본길이"]), "")]
            self.log(f"  · 제작 목록이 비어 있어 처음 {S['기본길이']:g}초를 만듭니다")
        images = self.current_images(quiet=True)
        if images is None:
            self.set_auto_status("오류", "배경 그림을 읽지 못했습니다", path.name)
            self._begun.discard(key)
            return
        self.log(f"  · 감시 자동 시작: {path.name} ({len(jobs)}개)")
        self.set_auto_status("처리 중", f"쇼츠 제작 중 ({len(jobs)}개)", path.name)
        self._launch(path, jobs, S, images)
        # v2.1.9 — 실제로 제작이 시작된 경우에만 처리 표시를 남깁니다
        if self.busy:
            self._mark_watch_seen(path)
        else:
            self._begun.discard(key)

    def show_duration(self):
        """영상 길이 표시 — v2.2.0 부터 ffprobe 를 백그라운드 스레드에서 (영상 고를 때 멈칫 없음)"""
        v = Path(self.v_video.get().strip() or ".")
        if not (self.ffprobe and v.is_file()):
            self.v_dur.set("")
            return
        self._dur_gen = getattr(self, "_dur_gen", 0) + 1
        gen = self._dur_gen
        ffprobe = self.ffprobe

        def work():
            try:
                d = sm.video_duration(ffprobe, v)
            except Exception:
                d = None

            def apply():
                if gen != getattr(self, "_dur_gen", 0):
                    return
                try:
                    if str(self.v_video.get() or "").strip() != str(v):
                        return
                except Exception:
                    return
                if d:
                    h, rem = divmod(int(d), 3600)
                    m, s = divmod(rem, 60)
                    self.v_dur.set(f"영상 길이 {h}:{m:02d}:{s:02d}" if h else f"영상 길이 {m}:{s:02d}")
            try:
                self.q.put(("call", apply))
            except Exception:
                pass

        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception:
            pass

    def add_item(self):
        a, b = self.e_start.get().strip(), self.e_end.get().strip()
        title = self.job_title_text()
        try:
            start = sm.parse_time(a) if a else None
            if start is None:
                raise ValueError("시작 시간을 적어 주세요.")
            end = sm.parse_time(b) if b else None
            if end is not None and end <= start:
                raise ValueError("끝 시간이 시작 시간보다 빨라요.")
        except ValueError as e:
            messagebox.showwarning("구간 확인", str(e))
            self.e_start.focus_set()
            return
        line = sm.fmt_time(start) + (f"-{sm.fmt_time(end)}" if end is not None else "")
        if title:
            line += f" {title}"
        text = self.cmd.get("1.0", "end").rstrip("\n")
        if text:
            self.cmd.delete("1.0", "end")
            self.cmd.insert("1.0", text + "\n")
        self.cmd.insert("end", line)
        self.cmd.see("end")
        # 제목은 그대로 둔다(여러 구간에 같은 제목 쓰기 쉽게)
        self._len_guard_s = True
        try:
            self.v_s_start.set("")
            self.v_s_end.set("")
            self.v_s_len.set("")
        finally:
            self._len_guard_s = False
        self.e_start.focus_set()
        self.save_state()
        self.schedule_preview()

    @staticmethod
    def open_path(p):
        p = Path(p)
        if p.exists():
            try:
                sm.open_target(p)      # 윈도우 탐색기 · 맥 Finder · 리눅스 파일 관리자
            except Exception as e:
                messagebox.showinfo("쇼츠 메이커", f"열지 못했습니다:\n{p}\n{e}")
        else:
            messagebox.showinfo("쇼츠 메이커", f"찾을 수 없습니다:\n{p}")

    def open_output_folder(self, quiet=True):
        """저장 폴더(기본 '완성') 열기 — 제작이 끝나면 저절로도 열림"""
        folder = Path(self.v_out.get().strip() or sm.완성)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        if not folder.is_dir():
            if not quiet:
                messagebox.showinfo("쇼츠 메이커", f"저장 폴더를 찾을 수 없습니다:\n{folder}")
            return False
        self.open_path(folder)
        return True

    def set_busy(self, on, text=None):
        self.busy = on
        self.b_go.configure(state="disabled" if on else "normal")
        self.b_stop.configure(state="normal" if on else "disabled")
        if on:
            self.pb.start(12)
        else:
            self.pb.stop()
        if text:
            self.v_status.set(text)
        elif not on:
            self.v_status.set("대기 중")

    # ------------------------------------------------------------ 기록
    LOG_MAX_LINES = 2000        # 기록 창이 끝없이 커지지 않게 — 넘으면 오래된 줄부터 지움
    PUMP_BATCH = 40             # 한 번에 처리할 최대 개수 — 몰려도 화면이 멈추지 않게

    def _log_add(self, line):
        """진행 기록 한 줄 — 탭과 상관없이 하나의 버퍼에 담아 둔다 (v1.4.8)"""
        if getattr(self, "_log_lines", None) is None:
            self._log_lines = []
        self._log_lines.append(str(line))
        extra = len(self._log_lines) - self.LOG_MAX_LINES
        if extra > 0:
            del self._log_lines[:extra]
        self._log_seq = getattr(self, "_log_seq", 0) + 1

    def _sync_log_to_view(self, view=None):
        """그 탭의 진행 기록 칸에 지금 버퍼를 보여 준다 (바뀐 게 없으면 그냥 넘어감)"""
        view = view if view is not None else (getattr(self, "_tab_views", {}) or {}).get(self.mode)
        if not view:
            return
        box = view.get("logbox")
        if box is None or view.get("log_seq") == self._log_seq:
            return
        try:
            text = "\n".join(self._log_lines)
            if text:
                text += "\n"
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", text)
            box.see("end")
            box.configure(state="disabled")
            view["log_seq"] = self._log_seq
        except Exception:
            pass

    # ------------------------------------------------ v2.0.3 수동 설치 안내
    def setup_failure_reason(self):
        """마지막 구성요소 실패 이유 → 사람이 읽는 한 줄 (v2.0.3)

        bootstrap 이 남긴 "✖ ... 설치 실패: <예외>" 줄을 잡아, SSL·403·권한을 가려 냅니다.
        """
        text = ""
        try:
            for line in reversed(list(getattr(self, "_log_lines", []) or [])):
                low = str(line)
                if "설치 실패" in low or "받지 못했습니다" in low or "내려받" in low:
                    text = low
                    break
        except Exception:
            text = ""
        try:
            import help_ui
            hint = help_ui.error_hint(text)
        except Exception:
            hint = ""
        return (hint + (" — " if hint and text else "") + text.strip())[:600]

    def ffmpeg_missing_help(self, tab="수동"):
        """ffmpeg 가 없을 때 — 이유·주소·명령어가 든 수동 설치 창을 띄웁니다 (v2.0.3)"""
        try:
            import help_ui
            lines = ["ffmpeg(영상 처리 도구)를 찾지 못했습니다.", "",
                     "아래 주소에서 직접 받아 압축을 풀고, ffmpeg.exe·ffprobe.exe 를",
                     "표시된 폴더에 넣으면 바로 동작합니다.", ""]
            for label, value in help_ui.ffmpeg_help_lines():
                lines.append(f"  {label}: {value}")
            lines += ["", "터미널이 열린다면 이 한 줄로도 됩니다:",
                      f"  {help_ui.WINGET_CMD}", "",
                      "[구성요소 설치]로 자동 설치를 다시 시도할 수도 있습니다."]
            help_ui.alert(self.root, "ffmpeg 를 찾지 못했습니다", "\n".join(lines), tab=tab)
        except Exception:
            messagebox.showerror("쇼츠 메이커", "ffmpeg(영상 처리 도구)를 찾지 못했습니다.\n"
                                 "[옵션·성능] 카드의 [구성요소 설치]를 눌러 주세요.")

    def component_failed_help(self, failed, why=""):
        """구성요소 설치 실패 — ffmpeg·얼굴 모델이면 수동 설치 안내를 함께 (v2.0.3)"""
        try:
            import bootstrap as _bs
            import help_ui
            names = "\n".join("  • " + _bs.NAMES.get(k, k) for k in failed)
            lines = ["아래 구성요소를 설치하지 못했습니다.", "", names, ""]
            if why:
                lines += ["원인: " + str(why), ""]
            if "ffmpeg" in failed:
                lines += ["FFmpeg 수동 설치 주소", ""]
                for label, value in help_ui.ffmpeg_help_lines():
                    lines.append(f"  {label}: {value}")
                lines += ["", f"  터미널 명령: {help_ui.WINGET_CMD}", ""]
            if "face" in failed:
                lines += ["얼굴 모델 수동 다운로드 주소", ""]
                for label, value in help_ui.model_help_lines():
                    lines.append(f"  {label}: {value}")
                lines += [""]
            lines.append("[수동 설치 안내 열기]로 주소를 복사해 붙여 넣을 수 있습니다.")
            help_ui.alert(self.root, "구성요소를 설치하지 못했습니다", "\n".join(lines),
                          tab=("얼굴 모델" if "face" in failed and "ffmpeg" not in failed
                               else "수동 설치"))
        except Exception as e:
            messagebox.showwarning("쇼츠 메이커", "구성요소를 설치하지 못했습니다.\n" + str(e))

    def log(self, line):
        """진행 기록 — 버퍼에 넣고, 지금 보고 있는 탭의 기록 칸에도 넣는다

        v2.2.0 — 버퍼(_log_lines)에 두 번 쌓이던 것을 _log_add 한 곳만 남김
        """
        self._log_add(line)
        box = getattr(self, "logbox", None)
        if box is None:                     # 유튜브 탭처럼 기록 칸이 없는 화면
            return
        try:
            box.configure(state="normal")
            box.insert("end", str(line) + "\n")
            extra = int(box.index("end-1c").split(".")[0]) - self.LOG_MAX_LINES
            if extra > 0:
                box.delete("1.0", f"{extra + 1}.0")
            box.see("end")
            box.configure(state="disabled")
            view = (getattr(self, "_tab_views", {}) or {}).get(self.mode)
            if view is not None and view.get("logbox") is box:
                view["log_seq"] = self._log_seq
        except Exception:
            pass

    def clear_log(self):
        self._log_lines = []
        self._log_seq = getattr(self, "_log_seq", 0) + 1
        box = getattr(self, "logbox", None)
        if box is not None:
            try:
                box.configure(state="normal")
                box.delete("1.0", "end")
                box.configure(state="disabled")
            except Exception:
                pass
        view = (getattr(self, "_tab_views", {}) or {}).get(self.mode)
        if view is not None:
            view["log_seq"] = self._log_seq

    def pump(self):
        # v1.3.0 — 할 일이 없을 때는 200ms 에 한 번만 깨어나게 (idle 10회/초 → 5회/초)
        again = 200
        try:
            for _n in range(self.PUMP_BATCH):
                item = self.q.get_nowait()
                if isinstance(item, tuple):
                    kind, val = item
                    if kind == "pv_img":
                        self.apply_preview(*val)
                    elif kind == "pv_err":
                        self.pv_failed(*val)
                    elif kind == "pv_done":
                        self.pv_running = False
                        if self.pv_pending:
                            self.pv_pending = False
                            self.schedule_preview(force=True)
                    elif kind == "pv_scrub":
                        if self.land_panel is not None:
                            self.land_panel.show_scrub(*val)
                    elif kind == "upd":
                        self.on_update_info(val)
                    elif kind == "upd_err":
                        self.on_update_error(val)
                    elif kind == "upd_prog":
                        self.on_update_progress(val)
                    elif kind == "upd_done":
                        self.on_update_done(*val)
                    elif kind == "gpu":
                        self.apply_gpu(val)
                    elif kind == "ytstate":
                        self.apply_yt_state(val)
                    elif kind == "yt":
                        self.add_yt_result(val)
                    elif kind == "ytbusy":
                        self.set_busy(False)
                    elif kind == "setup":
                        self.setup_done(val)
                    elif kind == "setup_check":
                        self.on_setup_check(*val)
                    elif kind == "model_dl_prog":
                        self.on_model_progress(*val)
                    elif kind == "model_dl_done":
                        self.on_model_done(*val)
                    elif kind == "edit":
                        self.open_editor(val)
                    elif kind == "publish_done":
                        self.refresh_finished()
                    elif kind == "ytdl_prog":
                        self.on_ytdl_progress(val)
                    elif kind == "ytdl_done":
                        self.on_ytdl_done(val)
                    elif kind == "ytdl_ready":
                        self._pending_url = ""
                        self._start_yt_download(str(val))
                    elif kind == "done":
                        self.set_busy(False)
                        self.refresh_finished()
                        try:
                            if bool(self.v_watch.get()):        # v1.5.1 — AUTO 결과 표시
                                self.set_auto_status("완료" if val else "오류",
                                                     f"저장 {len(val)}개" if val else "저장된 파일 없음")
                        except Exception:
                            pass
                        if val:
                            self.v_status.set(f"완료 · {len(val)}개 저장")
                            self.log(f"━━ 완료: {len(val)}개 저장됨")
                            if self.v_open_done.get():
                                self.open_output_folder()
                                self.log(f"완성 폴더를 열었습니다: {self.v_out.get() or sm.완성}")
                        else:
                            self.v_status.set("끝났습니다 (저장된 파일 없음)")
                    elif kind == "autostate":
                        self.apply_auto_state(val)
                    elif kind == "call":
                        try:
                            val()
                        except Exception as e:
                            self.log(f"※ 화면 갱신 중 오류: {e}")
                else:
                    self.log(item)
            else:
                again = 15            # 한 번에 다 처리하지 못했을 수 있으니 곧바로 다시
        except queue.Empty:
            pass
        except Exception as e:
            try:
                self.log(f"※ 화면 갱신 중 오류: {e}")
            except Exception:
                pass
        finally:
            try:
                self.root.after(again, self.pump)     # 어떤 경우에도 다시 돎
            except Exception:
                pass

    # ------------------------------------------------------------ 상태 저장
    def load_state(self):
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_state(self):
        try:
            self._capture_mode()
        except Exception:
            pass
        texts = self._stash_texts()
        cmdw = getattr(self, "cmd", None)
        if cmdw is None:                 # 다른 탭에 있을 때는 '제작 목록' 칸을 그 탭 dict 에서 찾음
            cmdw = (self._tab_views.get("shorts") or {}).get("cmd")
        try:
            cmds = cmdw.get("1.0", "end").rstrip("\n")
            self._last_cmd = cmds
        except Exception:
            cmds = getattr(self, "_last_cmd", "")
        st = {
            "tab": self.mode, "mode_state": self._mode_state,
            "thumb_for_upload": getattr(self, "thumb_file", ""),
            "video": self.v_video.get(), "top": self.v_top.get(), "bottom": self.v_bot.get(),
            "bottom2": self.v_bot2.get(),
            "top_pct": self.v_lg_tp.get(), "top_x": self.v_lg_tx.get(), "top_y": self.v_lg_ty.get(),
            "bot_pct": self.v_lg_bp.get(), "bot_x": self.v_lg_bx.get(), "bot_y": self.v_lg_by.get(),
            "bot2_pct": self.v_lg_b2p.get(), "bot2_x": self.v_lg_b2x.get(), "bot2_y": self.v_lg_b2y.get(),
            "out": self.v_out.get(),
            "sub": self.v_sub.get(), "box": self.sub_style_key(), "title": self.v_title.get(),
            "sub_font_file": self.fonts.get(self.v_sfont.get(), ""), "sub_size": self.v_ssize.get(),
            "sub_color": self.v_scolor.get(), "sub_bar_color": self.v_sbar.get(), "save_srt": self.v_srt.get(),
            "edit_subs": self.v_edit.get(),
            "sub_gap": self.v_sgap.get(), "sub_pad": self.v_spad.get(), "reactive": self.v_react.get(),
            "sub_highlight": self.v_shi.get(),
            "silence_cut": self.v_silence.get(), "silence_db": self.v_sil_db.get(),
            "silence_min": self.v_sil_min.get(), "loudnorm": self.v_loud.get(),
            "safe_zone": self.v_safezone.get(), "sub_fx": self.v_subfx.get(),
            "nle_export": self.v_nle.get(),
            "model": self.v_model.get(), "commands": cmds,
            "engine": self.engine_key(),            # v1.5.5 — 음성 엔진
            "job_title": self.job_title_text(),
            "crop_top": self.v_crop_t.get(), "crop_bottom": self.v_crop_b.get(),
            "zoom": self.v_zoom.get(), "hpan": self.v_hpan.get(), "vpan": self.v_vpan.get(),
            "title_font_file": self.fonts.get(self.v_tfont.get(), ""),
            "title_size": self.v_tsize.get(), "title_ratio": self.v_tratio.get(), "title_y": self.v_ty.get(),
            "title_color": self.v_tcolor.get(),
            "mode": self.v_mode.get(), "bg_color": self.v_bgcolor.get(), "vshift": self.v_vshift.get(),
            "bg_image": self.v_bgimage.get().strip(),
            "bar_h": self.v_barh.get(), "accel": self.v_accel.get(), "encoder": self.v_encoder.get(),
            "auto_preview": self.v_autopv.get(), "preset": self.v_preset.get(),
            "open_done": self.v_open_done.get(), "watch_dir": self.v_watch_dir.get(),
            "yt_auto": self.v_yt.get(), "yt_privacy": privacy_key(self.v_privacy.get()),
            "yt_shorts_tag": self.v_hashtag.get(), "yt_tags": self.v_tags.get(),
            "yt_monetize": self.v_monetize.get(),
            "ytdl_dir": (self.v_ytdl_dir.get() or "").strip(),
            "yt_desc": (texts.get("txt_desc", self.yt_desc) or self.yt_desc),
            "overlay": self.overlay,
            "split": round(float(getattr(self, "split_ratio", 0.57)), 4),
            "layout": self.layout,
            "split3": [round(float(v), 4) for v in self.split3],
            "split3_land": [round(float(v), 4) for v in getattr(self, "split3_land", [0.225, 0.60])],
            "mid_ratio": round(float(getattr(self, "_mid_ratio", 0.62)), 4),
            "log_ratio": round(float(getattr(self, "_log_ratio", 0.72)), 4),
            "land_yt": bool(self.v_land_yt.get()),
            "watch": bool(self.v_watch.get()),
            "live_stt": bool(self.v_live.get()),
            "live_video": bool(self.v_livevideo.get()),
            "auto_mode": str(self.v_auto_mode.get() or "full"),
            "log_ratio": round(float(self._log_ratio), 3),
            "log_sash_v": int(getattr(self, "_log_sash_v", 2)),
            "yt_url": self.v_url.get().strip(),
        }
        try:
            # v2.1.9 — 임시 파일에 다 쓴 뒤 os.replace 로 바꿔 중간에 끊겨도 안 깨지게
            sm.atomic_write_text(STATE_FILE, json.dumps(st, ensure_ascii=False, indent=2))
        except Exception:
            pass

    def on_close(self):
        if self.busy and not messagebox.askyesno("쇼츠 메이커", "제작 중입니다. 그래도 닫을까요?"):
            return
        # v1.4.8 — 미뤄 둔 창설정 저장을 닫기 전에 반드시 한 번 씀니다
        # v2.1.9 — 창설정 저장 + 감시·미리보기·인코딩 자식 프로세스 정리 + 임시폴더 삭제
        self._shutdown_cleanup(save=True)
        try:
            self.root.destroy()
        except Exception:
            pass

    def _on_root_destroy(self, event=None):
        """창이 실제로 사라질 때 — 업데이트 설치로 root.destroy() 하는 경로 포함 정리 (v2.1.9)"""
        try:
            if event is not None and getattr(event, "widget", None) is not self.root:
                return
        except Exception:
            return
        try:
            self._shutdown_cleanup(save=bool(getattr(self, "_closing_for_update", False)))
        except Exception:
            pass

    def _shutdown_cleanup(self, save=False):
        """닫기 전 — 저장 · 감시 중지 · 미리보기/인코딩 자식 프로세스 종료 · 임시폴더 정리 (v2.1.9)"""
        if getattr(self, "_shutdown_done", False):
            return
        self._shutdown_done = True
        if save:
            try:
                if getattr(self, "_save_job", None):
                    try:
                        self.root.after_cancel(self._save_job)
                    except Exception:
                        pass
                    self._save_job = None
                self.save_state()
            except Exception:
                pass
        try:
            self.stop_flag.set()
        except Exception:
            pass
        # 폴더 감시·실시간 받아쓰기 정지 (이번 세대 Event 를 모두 세움)
        try:
            self._stop_watchers(wait=0.6)
        except Exception:
            pass
        # 미리보기 재생(칸 안·별도 창·클립 준비) 정지
        try:
            self._stop_preview_playback()
        except Exception:
            pass
        # 자막 수정 창을 기다리는 제작 스레드 풀기 (영구 '제작 중' 방지)
        for holder, ev in list(getattr(self, "_edit_waits", []) or []):
            try:
                holder.setdefault("result", None)
                ev.set()
            except Exception:
                pass
        self._edit_waits = []
        # Cohere 워커 정리
        try:
            import cohere_stt as _stt
            _stt.close_workers()
        except Exception:
            pass
        # preview_play 가 띄운 ffplay·클립 ffmpeg 정리
        try:
            import preview_play as _pp
            _pp.stop_all()
        except Exception:
            pass
        # 돌고 있는 ffmpeg 등 자식 프로세스 종료 + 작업 임시폴더 삭제
        try:
            sm.cleanup_active_work()
        except Exception:
            pass


def _selftest(target):
    """빌드 직후 '이 .app 이 실제로 뜨는지' 확인하는 검사 (창을 열지 않고 경로만 봅니다)

    쓰는 법:  SHORTSMAKER_SELFTEST=/tmp/selftest.json Shortmaker.app/Contents/MacOS/Shortmaker
    결과를 JSON 으로 적고 끝냅니다 — GitHub Actions 의 맥 빌드 검사에 씁니다."""
    out = {"frozen": FROZEN, "platform": sys.platform,
           "machine": sm.platform_machine(), "BASE": str(sm.BASE), "RES": str(sm.RES),
           "ffmpeg": str(sm.find_tool("ffmpeg") or ""), "ffprobe": str(sm.find_tool("ffprobe") or ""),
           "writable": False, "fonts": 0, "settings": False, "tk": "", "ok": False}
    try:                       # v1.4.4 — .app 안에서 mlx-whisper 가 실제로 불러와지는지
        out["mlx"] = bool(sm.mlx_available())
        out["mlx_hint"] = sm.mlx_import_hint()
    except Exception as e:
        out["mlx"] = False
        out["mlx_hint"] = f"{type(e).__name__}: {e}"
    try:
        import tkinter
        out["tk"] = str(tkinter.TkVersion)
    except Exception as e:
        out["tk"] = f"없음: {e}"
    # v2.1.4 — 꾸러미 안에 OpenCV(cv2)·onnxruntime 이 실제로 들어갔는지.
    #   cv2 가 없으면 [⚙ 얼굴 인식 준비] 가 pip 를 부르게 되어 묶인 .app 에서 실패합니다.
    for key, mod in (("cv2", "cv2"), ("onnx", "onnxruntime")):
        try:
            m = __import__(mod)
            out[key] = str(getattr(m, "__version__", "") or True)
        except Exception as e:
            out[key] = f"없음: {type(e).__name__}: {e}"
    try:
        import face_anchor as _fa
        out["cv2_ok"] = bool(_fa.has_cv2())
    except Exception as e:
        out["cv2_ok"] = f"확인 실패: {type(e).__name__}: {e}"
    try:
        sm.ensure_dirs()
        sm.load_settings()
        probe = sm.BASE / ".쓰기확인"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        out["writable"] = True
        out["fonts"] = len([p for p in sm.글꼴폴더.glob("*")
                            if p.suffix.lower() in (".ttf", ".otf")])
        out["settings"] = sm.설정파일.exists()
    except Exception as e:
        out["error"] = str(e)
    out["ok"] = bool(out["writable"] and out["ffmpeg"] and out["ffprobe"] and out["settings"])
    try:
        Path(target).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


def main():
    dpi_aware()
    sm.ensure_dirs()
    sm.ensure_default_presets()
    cfg = lic.load_config()
    root = tk.Tk()
    # mode 가 licensed 일 때만 정품 인증 창을 띄운다.
    #   free_sponsor(무료 배포) 모드에서는 바로 열리고 상단에 [☕ 제작자 후원하기] 버튼만 보인다.
    if lic.requires_activation(cfg):
        if not lic_ui.ensure_licensed(root, cfg):
            return
    app = App(root)
    app.lic_cfg = cfg
    app.refresh_license_badge()
    root.mainloop()


if __name__ == "__main__":
    _target = os.environ.get("SHORTSMAKER_SELFTEST")
    if _target:
        raise SystemExit(_selftest(_target))
    main()
