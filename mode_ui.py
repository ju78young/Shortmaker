# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.2.2 — 새 탭 화면 (가로 16:9 · 썸네일 제작)

ShortsMaker.pyw 가 이 파일의 두 패널을 불러 씁니다.
  · LandscapePanel — 16:9 가로 영상 편집 (구간·로고 2개·말자막·유튜브·유튜브 링크 받기)
  · ThumbnailPanel — 썸네일 제작 (장면 뽑기·템플릿 17종·내 템플릿 저장·글자·모델·저장)
  · ModelDialog    — 로컬 모델 선택·설치 (rembg / SDXL-Turbo / 프레임만)

v1.2.1 — 체크·라디오는 모두 ui_widgets 의 큰 단추(BigCheck · BigRadio)를 씁니다.
v1.2.2 — 16:9 탭 유튜브 링크 받기 · 분할화면 템플릿 안내 · 썸네일 미리보기 백그라운드
         · AI 배경 그림 단추 · 모델 창 앞으로 올리기
v1.3.0 — 미리보기 시간 탐색(±1·±10초 · 시작/끝 보기·반영) · 시각을 적으면 그 프레임을 바로
         · 자동 찾기는 '그림(화면) 인식'만 기본(음성 보정은 필요할 때만 켜는 체크박스)
"""
import json
import os
import re
import threading
import time
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
import tkinter as tk

import shorts_maker as sm
import landscape_maker as lm
import cohere_stt as cohere_stt      # v1.5.5 — 선택형 음성 엔진(Cohere 2.0 / Nano)
import article_segments as art
import thumbnail_maker as tm
import youtube_uploader as yu
import gdrive_copy as gd             # v2.0.0 — 제작 뒤 구글 드라이브로 자동 복사
import ui_widgets as uw
import layout_prefs
import newsdesk_sync as nd          # v2.1.0 — 뉴스데스크(Auto-News) 큐시트 불러오기
import preview_play as pp           # v2.1.0 — 미리보기 구간 재생

FONT_NAME = "맑은 고딕"
F_BODY = (FONT_NAME, 13)
F_BOLD = (FONT_NAME, 13, "bold")
F_HEAD = (FONT_NAME, 14, "bold")
F_SMALL = (FONT_NAME, 11)
F_INPUT = (FONT_NAME, 13)
F_GO = (FONT_NAME, 16, "bold")
BG, CARD, CARD_LINE, CARD_HEAD = "#e7ecf3", "#ffffff", "#b7c5d8", "#e8f0f9"
LINE, TEXT, MUTED, HEAD, ACCENT = "#d8dee8", "#1e232b", "#65717f", "#0d3c6b", "#1565c0"
GO, GO_HOVER, PREVIEW_BG = "#17803d", "#0f6a30", "#12161c"
STYLE_LABELS = {"박스": "박스 (글자 길이에 맞춤)", "바": "바 (화면 폭 전체)", "테두리": "테두리만"}
PRIVACY_LABELS = {"private": "비공개 (private)", "unlisted": "일부공개 (unlisted)",
                  "public": "공개 (public)"}
# 모델 키 → 짧은 이름 (화면에 보여 줄 때)
MODEL_SHORT = {"rembg": "누끼 (rembg)", "sdxl": "AI 배경 (SDXL-Turbo)", "none": "프레임 추출만"}
# v1.2.3 — 썸네일을 16:9 구간 1~4 중 어느 구간의 올리기 썸네일로 꽂을지
SEG_TARGET_COMMON = "(공통 — 모든 구간)"
# v2.1.5 — 화면 여백 격자 (8 · 12 · 16px). 새 화면 요소는 이 값을 씁니다.
SP_S, SP_M, SP_L = 8, 12, 16
NSEG = lm.MAX_SEGMENTS      # v1.4.1 — 구간 칸 상한 (화면엔 기본 4개, [+ 구간 추가] 로 8개까지)
# v2.0.0 — 기사 없이 얼굴로 찾으면 찾은 리포트만큼 저절로 늘어납니다 (최대 20개)
NSEG_MAX = lm.MAX_SEGMENTS_FACE
SEG_TARGETS = [SEG_TARGET_COMMON] + [f"구간 {i}" for i in range(1, NSEG + 1)]
# v1.4.1 — 음성 인식 모델 (다시 화면에서 고를 수 있게)
MODEL_CHOICES = ("자동", "tiny", "base", "small", "medium", "large-v3-turbo", "large-v3")


def card(parent, title, hint=None, action=None, compact=False, toggle=None):
    """카드 한 장. action=(글자, 명령) 을 주면 머리 오른쪽에 눈에 띄는 단추가 붙습니다.

    compact=True 면 3단 보기처럼 좁은 칸에서 높이를 아끼도록 여백을 줄입니다.
    """
    outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
    outer.pack(fill="x", padx=2, pady=(0, 5 if compact else 11))
    head = tk.Frame(outer, bg=CARD_HEAD)
    head.pack(fill="x")
    # v1.4.7 — 제목·안내 글자보다 오른쪽 단추를 **먼저 자리 잡게** 합니다. 예전에는
    #   글자를 먼저 붙여 좁은 칸에서 [🔍 기사로 찾기] 단추가 카드 밖으로 잘렸습니다.
    #   (만드는 순서는 제목 → 단추 그대로 두어 화면 검사·접힘 단추가 제목을 먼저 찾습니다)
    title_lb = tk.Label(head, text="■ " + title, bg=CARD_HEAD, fg=HEAD, font=F_HEAD,
                        anchor="w")
    _tbtn = None
    btn = None
    if action:
        text, command = action
        # v2.1.5 — 카드의 주 동작은 더 진한 파랑 + 넉넉한 여백으로 시선이 먼저 가게
        btn = uw.make_button(head, text=text, command=command, relief="flat", bd=0,
                             highlightthickness=0, cursor="hand2", bg="#0d47a1", fg="#ffffff",
                             activebackground="#0b3d8c", activeforeground="#ffffff",
                             disabledforeground="#dbe7ff",
                             font=(FONT_NAME, 13, "bold"), padx=(11 if compact else 14),
                             pady=(5 if compact else 6), tk_module=tk)
        btn.pack(side="right", padx=(4, 8), pady=4)
    if toggle:
        text, command = toggle
        _tbtn = tk.Button(head, text=text, command=command, relief="flat", bd=0,
                          highlightthickness=1, highlightbackground=CARD_LINE, bg="#f2f4f7",
                          fg=TEXT, activebackground="#e3e7ee", cursor="hand2",
                          font=F_SMALL, padx=8, pady=2)
        _tbtn.pack(side="right", padx=(4, 8), pady=4)
    title_lb.pack(side="left", padx=(13 if not compact else 10, 0),
                  pady=((5, 4) if compact else (8, 7)))

    # v2.1.5 — 카드 제목이 좁은 칸에서 잘리지 않게: 남는 폭에서 줄을 바꿉니다
    def _fit_title(_e=None):
        try:
            if not head.winfo_exists():
                return
            avail = int(head.winfo_width()) - 24
            for ch in head.winfo_children():
                if ch is title_lb or not ch.winfo_manager():
                    continue
                avail -= int(ch.winfo_reqwidth())
            avail = max(110, avail)
            cur = int(float(title_lb.cget("wraplength") or 0))
            if cur != avail:
                title_lb.configure(wraplength=avail, justify="left")
        except Exception:
            pass

    try:
        head.bind("<Configure>", _fit_title, add="+")
        _fit_title()
    except Exception:
        pass
    if hint:
        # v2.0.1 — 설명 칸이 남는 폭을 다 쓰고 그 폭에서 줄을 바꿉니다(배율 150% 노트북 대응)
        lb = tk.Label(head, text=hint, bg=CARD_HEAD, fg=MUTED, font=F_SMALL,
                      anchor="w", justify="left", wraplength=_wrap_len(320))
        lb.pack(side="left", padx=(10, 12), pady=((7, 2) if compact else (10, 2)),
                fill="x", expand=True)
        _auto_wrap(lb)
    tk.Frame(outer, bg=CARD_LINE, height=1).pack(fill="x")
    body = tk.Frame(outer, bg=CARD)
    body.pack(fill="x", padx=(10 if compact else 14), pady=((4, 5) if compact else (10, 13)))
    body.grid_columnconfigure(1, weight=1)
    body._toggle_btn = _tbtn
    body._action_btn = btn       # v2.0.0 — [🔍 기사로 찾기] 글자를 얼굴 찾기로 바꾸기 위해
    body._outer = outer          # v1.4.6 — 배치 편집(숨김·접힘)이 쓰는 틀
    body._head = head
    return body


def _mmss_text(sec) -> str:
    """초 → '0:15' (큐시트 소요·누적 칸 글자)"""
    try:
        sec = max(0, int(round(float(sec or 0))))
    except (TypeError, ValueError):
        sec = 0
    return f"{sec // 60}:{sec % 60:02d}"


def _offset_text(value) -> str:
    """보정 값 글자를 '-0.8' 처럼 다듬기 (v2.1.6 시작·끝 보정 칸)

    '−1' · '＋0.5' · '1초' 처럼 사람이 적은 것도 숫자로 바꿔 줍니다.
    """
    raw = str(value or "").strip()
    raw = raw.replace("초", "").replace("−", "-").replace("－", "-")
    raw = raw.replace("＋", "+").replace("ㅡ", "-").strip()
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = 0.0
    return f"{v:g}"


def _preview_mode(value) -> str:
    """미리보기 재생 방식 글자 → '칸안' / '별도창' (v2.1.8)

    · 칸안(기본) = 프로그램 안 미리보기 칸에 프레임을 그립니다
    · 별도창 = ffplay 한 프로세스가 영상+소리를 한 창에 띄웁니다
    모르는 값·빈 값은 기본인 '칸안' 으로 봅니다.
    """
    raw = str(value or "").strip()
    return "별도창" if raw in ("별도창", "별도", "창", "window") else "칸안"


def _wrap_len(base: int) -> int:
    """화면 배율만큼 키운 줄바꿈 폭 (v2.0.1)"""
    try:
        return max(120, int(round(base * uw.ui_scale(tk._default_root))))
    except Exception:
        return int(base)


def _auto_wrap(label):
    """설명 글자가 자기 칸의 실제 폭에서 줄을 바꾸게 (v2.0.1)

    제목·단추가 자리를 다 써서 설명 칸이 아주 좁으면 접어 둡니다.
    """
    head = label.master
    opts = {"side": "left", "padx": (10, 12), "pady": (10, 2), "fill": "x", "expand": True}
    state = {"on": True}

    def fit(_e=None):
        try:
            if not head.winfo_exists() or not label.winfo_exists():
                return
            avail = head.winfo_width() - 30
            for ch in head.winfo_children():
                if ch is label or not ch.winfo_manager():
                    continue
                avail -= ch.winfo_reqwidth()
            if avail < 150:
                if state["on"]:
                    state["on"] = False
                    label.pack_forget()
            else:
                if not state["on"]:
                    state["on"] = True
                    label.pack(**opts)
                cur = int(str(label.cget("wraplength") or 0).strip() or 0)
                if abs(cur - int(avail)) > 6:
                    label.configure(wraplength=int(avail))
        except Exception:
            pass

    try:
        head.bind("<Configure>", fit, add="+")
        fit()
    except Exception:
        pass
    return label


def _flow(parent, gap=8):
    """좁은 칸에서 줄을 바꾸는 줄 — 검사에서 tk 를 흉내 낼 때는 보통 Frame 으로 (v1.4.6)"""
    if getattr(tk, "__name__", "") == "tkinter":
        return uw.FlowRow(parent, gap=gap)
    f = tk.Frame(parent, bg=CARD)

    def _add(widget, **kw):
        widget.pack(side="left", padx=(gap, 0))
        return widget

    def _remove(widget):
        try:
            widget.pack_forget()
        except Exception:
            pass
    f.add = _add
    f.remove = _remove
    f.clear = lambda: None
    f.reflow = lambda: None
    f.rows = lambda width=None: [[w] for w in f.winfo_children()]
    return f


def label(body, r, text):
    tk.Label(body, text=text, bg=CARD, fg=TEXT, font=F_BOLD, anchor="w",
             justify="left").grid(row=r, column=0, sticky="w", padx=(0, 12), pady=5)


def hint(body, r, text):
    tk.Label(body, text=text, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
             wraplength=_wrap_len(430)).grid(row=r, column=0, columnspan=4, sticky="ew",
                                             pady=(2, 4))


def num(v, lo, hi, default=0.0):
    try:
        return max(lo, min(hi, float(str(v).strip())))
    except (TypeError, ValueError):
        return default


def ask_color(parent, var, title):
    cur = var.get().strip().lstrip("#") or "FFFFFF"
    rgb, _ = colorchooser.askcolor(color="#" + cur, parent=parent, title=title)
    if rgb:
        var.set("%02X%02X%02X" % tuple(int(c) for c in rgb))


def top_window(widget):
    """대화상자 부모 창 — 위젯이 아니면 None(검사·특수 상황에서도 안전하게)"""
    try:
        return widget.winfo_toplevel()
    except Exception:
        return None


class LandscapePanel(tk.Frame):
    """16:9 가로 영상 편집 탭"""
    POSITIONS = lm.POSITIONS

    def _app_var(self, name, var_type, default):
        """앱이 쓰는 값을 그대로 빌려 씁니다 (없으면 여기서 만듦) — v1.5.1 유튜브 자동발행 공유"""
        var = getattr(self.app, name, None)
        if var is None:
            var = var_type(value=default)
            try:
                setattr(self.app, name, var)
            except Exception:
                pass
        return var

    def __init__(self, master, app, state=None, mid=None, conf=None, deferred=False):
        super().__init__(master, bg=BG)
        self.app = app
        # v1.4.6 — 카드 배치(layout.json): 어느 단에 어떤 순서로 놓을지
        self.conf = conf
        self.hosts = None
        self._deferred = bool(deferred)
        # v1.4.5 — 3단 보기에서는 구간 카드·구간별 제목/썸네일을 2단(mid)에 따로 둡니다.
        #   mid 가 None 이면(2단 보기) 모든 카드를 이 패널 한 칸에 세로로 쌓습니다.
        self.mid_host = mid
        S = lm.load_land_settings()
        # v1.4.5 — 3단 보기: 좁은 칸에서도 스크롤 없이 보이도록 카드를 콤팩트하게
        self._compact = str(getattr(app, "layout", "2")) == "3"
        st = dict(state or {})
        self.v = {}

        def sv(key, default=""):
            self.v[key] = tk.StringVar(value=str(st.get(key, default)))
            return self.v[key]

        def bv(key, default=False):
            self.v[key] = tk.BooleanVar(value=bool(st.get(key, default)))
            return self.v[key]

        video = st.get("video") or app.v_video.get()
        self.v["video"] = sv("video", video)
        self.v["url"] = sv("url", st.get("url", ""))
        for row in lm.segment_rows(S):
            i = row["no"]
            self.v[f"s{i}_on"] = bv(f"s{i}_on", row["on"])
            self.v[f"s{i}_start"] = sv(f"s{i}_start", row["start"])
            self.v[f"s{i}_end"] = sv(f"s{i}_end", row["end"])
            # v1.3.2 — 길이 칸 (시작·끝에서 계산되거나, 길이에서 끝을 계산)
            self.v[f"s{i}_len"] = sv(f"s{i}_len", st.get(f"s{i}_len", ""))
        self.pv_row = tk.IntVar(value=int(st.get("pv_row", 1) or 1))
        self.v["out"] = sv("out", st.get("out", str(sm.완성)))
        for i in (1, 2):
            self.v[f"l{i}_on"] = bv(f"l{i}_on", S[f"로고{i}사용"])
            self.v[f"l{i}_path"] = sv(f"l{i}_path", S[f"로고{i}파일"])
            self.v[f"l{i}_scale"] = sv(f"l{i}_scale", f"{S[f'로고{i}크기']:g}")
            self.v[f"l{i}_pos"] = sv(f"l{i}_pos", S[f"로고{i}위치"])
            self.v[f"l{i}_x"] = sv(f"l{i}_x", f"{S[f'로고{i}가로']:g}")
            self.v[f"l{i}_y"] = sv(f"l{i}_y", f"{S[f'로고{i}세로']:g}")
            self.v[f"l{i}_pos"].set(self.v[f"l{i}_pos"].get() if self.v[f"l{i}_pos"].get() in self.POSITIONS
                                    else self.POSITIONS[i - 1])
        self.v["sub"] = bv("sub", S["자막사용"])
        # v1.4.1 — 음성 인식 모델 (자동 / tiny / base / small / medium / large-v3-turbo / large-v3)
        self.v["model"] = sv("model", str(S.get("모델") or "자동"))
        # v1.5.5 — 음성 엔진 (설정.ini [자막] 한 곳 · 쇼츠 탭과 같은 값)
        self.v["engine"] = sv("engine", cohere_stt.LABEL.get(
            cohere_stt.normalize(st.get("engine", S.get("음성엔진"))),
            cohere_stt.LABEL["whisper"]))
        self.v["style"] = tk.StringVar(value=STYLE_LABELS.get(S["자막스타일"], list(STYLE_LABELS)[0]))
        self.v["size"] = sv("size", S["글자크기"])
        self.v["color"] = sv("color", S["글자색"])
        self.v["bar"] = sv("bar", S["박스색"])
        self.v["hi"] = sv("hi", S["강조색"])
        self.v["gap"] = sv("gap", f"{S['자막여백']:g}")
        self.v["react"] = bv("react", S["반응형"])
        self.v["maxchars"] = sv("maxchars", S["최대글자"])
        # v1.5.1 — 유튜브 자동발행은 **한 값**입니다. 유튜브 탭의 '자동 업로드' 체크,
        #   두 탭의 [유튜브 자동발행] 단추, 16:9 제작 뒤 업로드가 모두 같은 변수를 봅니다.
        #   (예전에는 이 탭에만 있는 숨은 값이라, 유튜브 탭에서 켜 둬도 16:9 는 올리지 않았습니다)
        self.v["yt"] = self._app_var("v_yt", tk.BooleanVar, bool(st.get("yt", False)))
        self.v["privacy"] = tk.StringVar(value=PRIVACY_LABELS.get(st.get("privacy", S["유튜브공개"]),
                                                                  PRIVACY_LABELS["private"]))
        self.v["desc"] = sv("desc", st.get("desc", S["유튜브설명"]))
        self.v["tags"] = sv("tags", st.get("tags", S["유튜브태그"]))
        self.v["size_out"] = tk.StringVar(value=st.get("size_out", S["출력크기"]))
        # v1.4.9 — '패턴으로 찾기' 화면은 없앴습니다 (작동이 불안정해 사용자 요청으로 삭제).
        #   저장돼 있던 예전 키워드 값은 설정.ini 읽기에서만 남겨 두고 화면에는 쓰지 않습니다.
        # v1.4.0 — 구간 1~4 기사 원고 (첫 줄 = 제목) — 창설정.json 에 남습니다
        self._articles = {}
        _rows = lm.segment_rows(S)
        self._row_ids = [r["no"] for r in _rows]
        for i in range(1, NSEG_MAX + 1):
            text = ""
            saved = st.get("articles") or {}
            if isinstance(saved, dict):
                text = str(saved.get(str(i), saved.get(i, "")) or "")
            if not text:
                text = str(S.get(f"기사{i}") or "")
            self._articles[i] = text
            self.v[f"art{i}"] = sv(f"art{i}", art.article_title(text) if text else "")
        # v2.3.0 — 기사 없이 자동으로 나눈 구간이 받아쓴 내용으로 채운 기사 표시
        self._articles_auto = set()
        try:
            for _x in (st.get("articles_auto") or []):
                self._articles_auto.add(int(_x))
        except Exception:
            self._articles_auto = set()
        self._articles_auto_for = str(st.get("articles_auto_for") or "")
        self._seg_desc = {}
        self._confirm_only = False
        self._auto_titles = set()
        self._auto_title_values = {}
        self._seg_desc_auto = {}
        # v2.3.1 — 작업 시작 시점의 설정 스냅숏 (중간에 화면 값을 바꿔도 이번 작업에 영향 없게)
        self._job = None
        try:
            _atv = st.get("auto_title_values") or {}
            if isinstance(_atv, dict):
                self._auto_title_values = {int(k): str(v) for k, v in _atv.items()}
            _sda = st.get("seg_desc_auto") or {}
            if isinstance(_sda, dict):
                self._seg_desc_auto = {int(k): str(v) for k, v in _sda.items()}
        except Exception:
            self._auto_title_values = {}
            self._seg_desc_auto = {}
        try:
            for _x in (st.get("auto_titles") or []):
                self._auto_titles.add(int(_x))
        except Exception:
            self._auto_titles = set()
        # v1.2.3 — 구간 1~4 마다 유튜브 제목·썸네일을 따로 지정 (올릴 때 그대로 사용)
        for i in range(1, NSEG_MAX + 1):
            self.v[f"yt{i}_title"] = sv(f"yt{i}_title", "")
            self.v[f"yt{i}_thumb"] = sv(f"yt{i}_thumb", "")
        # 예전 저장값(auto_titles 만 있고 값 기록이 없을 때)은 지금 제목을 자동 제목으로 기억
        for _no in list(self._auto_titles):
            _k = f"yt{_no}_title"
            if _no not in self._auto_title_values and _k in self.v:
                self._auto_title_values[int(_no)] = str(self.v[_k].get() or "").strip()
        # v1.4.1 — 화면에는 기본 4개만. 값이 들어 있는 칸이 더 있으면 그만큼 보여 줍니다.
        #   v2.0.0 — 얼굴 단독 찾기로 늘어난 9~20번 자리도 함께 셉니다.
        busy = 0
        for i in (self._row_ids or list(range(1, NSEG + 1))):
            if (bool(self.v[f"s{i}_on"].get()) or self.v[f"s{i}_start"].get().strip()
                    or self.v[f"s{i}_end"].get().strip()
                    or self.v.get(f"yt{i}_title").get().strip()
                    or self.v.get(f"yt{i}_thumb").get().strip()
                    or (self._articles.get(i) or "").strip()):
                busy = i
        self.nseg = max(4, min(NSEG_MAX, busy))
        self._thumb_photos = {}
        self.article_note = tk.StringVar(value="")
        self.face_note = tk.StringVar(value="")     # v2.0.0 — 얼굴 단독 찾기 안내
        # v2.0.4 — 찾기 방식(복합 판단 · 얼굴·화면만 · 기사 원고만) — 복합판단/얼굴단독 값에서 나옵니다
        self.v["찾기방식"] = sv("찾기방식", "")
        self.mode_hint = tk.StringVar(value="")
        self._mode_guard = False
        # v1.3.2 — ▶ 1초 넘김 (느린 재생) 상태
        self.playing_text = tk.StringVar(value=lm.PLAY_LABEL_OFF)
        self._playing = False
        self._play_job = None
        self._syncing_len = False
        self._len_guard = False
        self.status = tk.StringVar(value="영상을 고르고 구간을 정한 뒤 [16:9 제작 시작]을 누르세요.")
        self.seg_hint = tk.StringVar(
            value=("끝을 비우면 영상 끝까지입니다." if str(getattr(app, "layout", "2")) == "3"
                   else "구간을 켜고 시작·끝을 적으세요. 끝을 비우면 영상 끝까지입니다."))
        self.found_text = tk.StringVar(value="")
        self._found = []
        # v1.5.0 — 못 찾은 구간 후보 목록 · 일치율 하한 · 마지막 분석(음성 인식) 결과
        try:
            _floor = float(S.get("후보일치하한") or 34)
        except (TypeError, ValueError):
            _floor = 34.0
        self.v["cand_floor"] = sv("cand_floor", f"{_floor:g}")
        self.v["범위지정"] = bv("범위지정", bool(st.get("범위지정", False)))
        # v1.5.1 — 첫 구간 오프닝 규칙 (시보 → 시작 멘트). 설정.ini [가로영상] 값을 그대로
        self.v["첫규칙"] = bv("첫규칙", lm._b(S.get("첫구간규칙"), True))
        self.v["첫규칙최소사용"] = bv("첫규칙최소사용", lm._b(S.get("첫구간최소사용"), True))
        self.v["첫규칙최소시각"] = sv("첫규칙최소시각",
                                     str(S.get("첫구간최소시각") or "").strip() or "1:05")
        self.v["첫규칙시보사용"] = bv("첫규칙시보사용", lm._b(S.get("첫구간시보사용"), True))
        self.v["첫규칙시보"] = sv("첫규칙시보",
                                  str(S.get("첫구간시보") or "").strip() or art.OPENING_CUE)
        self.v["첫규칙멘트사용"] = bv("첫규칙멘트사용", lm._b(S.get("첫구간멘트사용"), True))
        self.v["첫규칙멘트"] = sv("첫규칙멘트",
                                  str(S.get("첫구간멘트") or "").strip() or art.OPENING_GREET)
        # v1.5.4 — 2차 검증 (리포트 최소·최대 길이 · 부족 시 정밀 재인식). 값은 설정.ini 에 저장.
        try:
            _rep_min = float(S.get("리포트최소길이") or art.REPORT_MIN_LEN)
        except (TypeError, ValueError):
            _rep_min = art.REPORT_MIN_LEN
        try:
            _rep_max = float(S.get("리포트최대길이") or art.REPORT_MAX_LEN)
        except (TypeError, ValueError):
            _rep_max = art.REPORT_MAX_LEN
        self.v["검증사용"] = bv("검증사용", lm._b(S.get("리포트검증사용"), True))
        self.v["리포트최소"] = sv("리포트최소", f"{_rep_min:g}")
        self.v["리포트최대"] = sv("리포트최대", f"{_rep_max:g}")
        self.v["정밀재인식"] = bv("정밀재인식", lm._b(S.get("리포트정밀재인식"), True))
        # v1.5.6 — 스튜디오(앵커) 화면 경계 보정 (값은 설정.ini [가로영상] 에 저장)
        try:
            _stu = float(S.get("스튜디오비중") or 50)
        except (TypeError, ValueError):
            _stu = 50.0
        self.v["스튜디오보정"] = bv("스튜디오보정", lm._b(S.get("스튜디오보정"), True))
        self.v["스튜디오비중"] = sv("스튜디오비중", f"{_stu:g}")
        self.v["스튜디오시작포함"] = bv("스튜디오시작포함",
                                       lm._b(S.get("스튜디오시작포함"), True))
        # v1.5.7 — 아나운서 얼굴 등록·인식 (값은 설정.ini [가로영상] 에 저장)
        try:
            _face_sim = float(S.get("얼굴유사도") or 36.3)
        except (TypeError, ValueError):
            _face_sim = 36.3
        self.v["얼굴인식"] = bv("얼굴인식", lm._b(S.get("얼굴인식"), True))
        self.v["얼굴유사도"] = sv("얼굴유사도", f"{_face_sim:g}")
        # v2.1.0 — 얼굴 엔진(정밀 InsightFace / 가벼움 YuNet+SFace)과 정밀 기준
        try:
            _face_sim_p = float(S.get("얼굴유사도정밀") or 42)
        except (TypeError, ValueError):
            _face_sim_p = 42.0
        self.v["얼굴유사도정밀"] = sv("얼굴유사도정밀", f"{_face_sim_p:g}")
        _eng_raw = str(S.get("얼굴엔진") or "").strip().lower()
        self.v["얼굴엔진UI"] = sv("얼굴엔진UI",
                                   "가벼움 (OpenCV)" if _eng_raw in ("opencv", "sface", "yunet", "가벼움")
                                   else "정밀 (InsightFace)")
        self._face_save_job = None
        # v2.1.2 — 끝 화면 등록 (로고 등 · 값은 설정.ini [가로영상] 에 저장)
        try:
            _end_sim = float(S.get("끝화면유사도") or 80)
        except (TypeError, ValueError):
            _end_sim = 80.0
        self.v["끝화면"] = bv("끝화면", lm._b(S.get("끝화면"), False))
        self.v["끝화면유사도"] = sv("끝화면유사도", f"{_end_sim:g}")
        # v2.1.8 — 끝 화면 여유(초, 0.0~3.0 · 기본 0.0 = 여유 없이 그 프레임에서 자름)
        try:
            _end_margin = float(S.get("끝화면여유") if S.get("끝화면여유") not in (None, "")
                                else 0.0)
        except (TypeError, ValueError):
            _end_margin = 0.0
        self.v["끝화면여유"] = sv("끝화면여유", f"{max(0.0, min(3.0, _end_margin)):g}")
        self._end_save_job = None
        # v2.0.0 — 기사 없이 얼굴만으로 리포트 찾기 (값은 설정.ini [가로영상] 에 저장)
        try:
            _face_min = float(S.get("얼굴최소길이") or 60)
        except (TypeError, ValueError):
            _face_min = 60.0
        self.v["얼굴단독"] = bv("얼굴단독", lm._b(S.get("얼굴단독"), False))
        self.v["얼굴최소"] = sv("얼굴최소", f"{_face_min:g}")
        self.v["얼굴단독늘리기"] = bv("얼굴단독늘리기", lm._b(S.get("얼굴단독늘리기"), True))
        self._face_opt_job = None
        # v2.0.3 — 복합 판단(중복 체크) · 파란 배경 단신 제외
        try:
            _need = int(float(S.get("복합채택신호") or 2))
        except (TypeError, ValueError):
            _need = 2
        self.v["복합판단"] = bv("복합판단", lm._b(S.get("복합판단"), True))   # v2.0.4 — 기본 켬
        self.v["복합기사"] = bv("복합기사", lm._b(S.get("복합기사"), True))
        self.v["복합얼굴"] = bv("복합얼굴", lm._b(S.get("복합얼굴"), True))
        self.v["복합스튜디오"] = bv("복합스튜디오", lm._b(S.get("복합스튜디오"), True))
        self.v["복합끝멘트"] = bv("복합끝멘트", lm._b(S.get("복합끝멘트"), True))
        self.v["복합채택신호"] = sv("복합채택신호", str(max(1, min(4, _need))))
        self.v["파랑단신"] = bv("파랑단신", lm._b(S.get("파랑단신"), True))
        # v2.1.5 — 상단 찾기 체크박스 2개 ([✓ 기사/음성] [✓ 얼굴/화면])
        #   기존 복합판단·얼굴단독 값에서 출발해 100% 호환되게 이어집니다.
        self.v["찾기기사"] = bv("찾기기사", True)
        self.v["찾기얼굴"] = bv("찾기얼굴", True)
        _combo0 = lm._b(S.get("복합판단"), True)
        _face0 = lm._b(S.get("얼굴단독"), False)
        self.v["찾기기사"].set(True if _combo0 else not _face0)
        self.v["찾기얼굴"].set(True if (_combo0 or _face0) else False)
        for _k in ("복합판단", "얼굴단독"):
            try:      # 세부 옵션에서 복합판단·얼굴단독을 바꾸면 위 체크박스도 따라갑니다
                self.v[_k].trace_add("write", lambda *_a: self._refresh_mode_label())
            except Exception:
                pass
        # v2.1.2 — 단신 따로 자르기 (기본 꺼짐) · 단신 최소 길이 (기본 30초)
        try:
            _dan_min = float(S.get("단신최소길이") or 30)
        except (TypeError, ValueError):
            _dan_min = 30.0
        self.v["단신따로자르기"] = bv("단신따로자르기", lm._b(S.get("단신따로자르기"), False))
        self.v["단신최소"] = sv("단신최소", f"{_dan_min:g}")
        self._combo_job = None
        # v2.0.0 — 제작 뒤 구글 드라이브로 자동 복사
        self.v["드라이브복사"] = bv("드라이브복사", lm._b(S.get("드라이브자동복사"), False))
        self.v["드라이브폴더"] = sv("드라이브폴더", str(S.get("드라이브폴더") or gd.DEFAULT_FOLDER))
        self._drive_save_job = None
        self.drive_text = tk.StringVar(value="")
        # v1.5.7 — 세부 검증·얼굴 인식 옵션은 기본으로 접어 둡니다 (구간 카드가 길어짐)
        self._adv_open = bool(st.get("adv_open", False))
        self._stu_save_job = None
        self._rep_save_job = None
        self._found_all = []
        self._words = None
        self._articles_used = []
        self._cue_windows = []      # v2.1.5 — 뉴스데스크 큐시트의 예상 시간대(누적~누적+소요)
        self._hit_ratio = None
        self._gate_upload = False
        self._misses = []
        # v1.3.0 — 미리보기 시점 탐색(±10초·±1초) · 지금 어느 칸을 보고 있는지
        self.pv_clock = tk.StringVar(value="00:00")
        self.pv_basis_text = tk.StringVar(value="")
        self.found_btn_text = tk.StringVar(value="찾은 구간 끝 보기")
        self._basis = (1, "시작")      # (구간 번호, '시작'/'끝')
        self._scrub_t = None           # 미리보기 시각(초) — None 이면 구간 시작
        self._scrub_job = None
        self._scrub_token = 0
        self._writing_time = False
        self._total = None             # (영상 경로, 길이) 캐시
        self._found_i = 0
        self._nav = {}
        if not self._deferred:
            self._build()
        self._watch()
        self.refresh_article_note()
        # v1.3.2 — 세 칸이 서로 맞춰지도록 지금 값으로 한 번 계산
        for _i in self._seg_ids():
            self._update_len_from_range(_i)
        # 창·탭이 사라지면 느린 재생을 안전하게 멈춥니다
        try:
            self.bind("<Destroy>", self._on_destroy)
        except Exception:
            pass

    # ------------------------------------------------------------ 화면
    def build_cards(self, hosts):
        """정해진 단(호스트)에 카드를 놓습니다 (v1.4.6)

        hosts = {"1": 틀, "2": 틀, "3": 틀} (2단은 "L"/"R"). 없는 단은 이 패널에 놓습니다.
        """
        self.hosts = dict(hosts or {})
        self.mid_host = self.hosts.get("2") if str(getattr(self.app, "layout", "2")) == "3" else None
        self._build(self.hosts)

    def _card_order(self):
        if self.conf:
            return list(self.conf.get("order") or [])
        return [key for key, _lbl, _c3, _c2 in layout_prefs.CARDS["land"]]

    def _host_for(self, key, hosts=None):
        hosts = hosts if hosts is not None else (self.hosts or {})
        if not hosts:
            mid = getattr(self, "mid_host", None)
            return mid if (mid is not None and key in ("segment", "segup", "output")) else self
        props = (self.conf or {}).get("cards", {}).get(key) or {}
        return hosts.get(props.get("col")) or self

    def _build(self, hosts=None):
        for key in self._card_order():
            props = ((self.conf or {}).get("cards", {}).get(key) or {})
            if props.get("hidden"):
                continue
            host = self._host_for(key, hosts)
            try:
                self._build_one(key, host)
            except Exception as e:
                import traceback
                errs = getattr(self, "_build_errors", None)
                if errs is None:
                    errs = self._build_errors = {}
                errs[key] = traceback.format_exc()[-600:]
                try:
                    self.app.log(f"※ {key} 카드를 만들지 못했습니다: {e}")
                except Exception:
                    pass
        self._update_seg_labels()

    def _build_one(self, key, host):
        if key == "auto":
            self._build_auto_bar(host)
        elif key == "video":
            self._build_video_card(host)
        elif key == "tools":
            self._build_tools_card(host)
        elif key == "logo":
            if self._compact:
                self._build_logo_cards(host)
            else:
                self._build_logo_card(1, host)
                self._build_logo_card(2, host)
        elif key == "subtitle":
            self._build_subtitle_card(host)
        elif key == "segment":
            self._build_segment_card(host)
        elif key == "segup":
            self._build_seg_upload_card(host)
        elif key == "output":
            self._build_output_card(host)

    def _register(self, key, body):
        try:
            self.app._register_card(key, getattr(body, "_outer", None), body,
                                    getattr(body, "_head", None), tab="land")
        except Exception:
            pass

    # ---- 0) AUTO 모드 상태 바 — 빨강(켜짐) / 회색(꺼짐) (v1.4.1)
    AUTO_ON_BG, AUTO_ON_LINE = "#DC2626", "#8f1414"
    AUTO_OFF_BG, AUTO_OFF_LINE = "#454c57", "#2c3139"

    def _build_auto_bar(self, host=None):
        self.v["watch"] = self._app_var("v_watch", tk.BooleanVar, False)
        self.v["watch_dir"] = self._app_var("v_watch_dir", tk.StringVar, str(sm.입력))
        bar = tk.Frame(host if host is not None else self, bg=self.AUTO_OFF_BG,
                       highlightbackground=self.AUTO_OFF_LINE, highlightthickness=2)
        bar.pack(fill="x", padx=2, pady=(0, 7 if self._compact else 9))
        self.auto_bar = bar
        row = tk.Frame(bar, bg=self.AUTO_OFF_BG)
        row.pack(fill="x", padx=10, pady=(6, 2))
        self.auto_row = row
        self.l_auto = tk.Label(row, text="", bg=self.AUTO_OFF_BG, fg="#ffffff",
                               font=(FONT_NAME, 14, "bold"), anchor="w")
        self.l_auto.pack(side="left")
        self.b_auto = ttk.Button(row, text="Auto 모드 켜기", command=self.toggle_auto)
        self.b_auto.pack(side="right")
        frow = tk.Frame(bar, bg=self.AUTO_OFF_BG)
        self.auto_frow = frow
        self.l_auto_folder = tk.Label(frow, text="감시 폴더", bg=self.AUTO_OFF_BG, fg="#e8ecf2",
                                      font=F_BOLD)
        self.l_auto_folder.pack(side="left")
        # v2.1.5 — 단추를 먼저 오른쪽에 붙여야 좁은 칸에서 글자가 안 잘립니다
        #   (입력칸이 남는 폭을 다 쓰도록 나중에 붙임)
        self.b_watch_dir = ttk.Button(frow, text="찾기", command=self.pick_watch_dir,
                                      cursor="hand2")
        self.b_watch_dir.pack(side="right")
        self.e_watch_dir = ttk.Entry(frow, textvariable=self.v["watch_dir"], font=F_INPUT,
                                     width=10)
        self.e_watch_dir.pack(side="left", fill="x", expand=True, padx=(8, 6))
        self.l_auto_state = tk.Label(bar, text="", bg=self.AUTO_OFF_BG, fg="#e8ecf2",
                                     font=F_SMALL, anchor="w", justify="left")
        try:
            uw.bind_wrap(self.l_auto_state, margin=26, lo=200)
        except Exception:
            pass
        # v1.5.2 — 단계 표시기: 지금 단계는 노란 배지(▶), 지난 단계는 ✓, 남은 단계는 흐리게
        #   좁은 칸(3단)에서는 배지가 아래 줄로 흘러내려 잘리지 않게 FlowRow 로
        # v1.5.6 — 녹화 중 실시간 받아쓰기 켜기/끄기 (AUTO 켜져 있을 때만 보입니다)
        self.auto_live_row = _flow(bar, gap=6)
        self.v["live"] = self._app_var("v_live", tk.BooleanVar, True)
        self.cb_live = uw.BigCheck(self.auto_live_row, text="녹화 중 실시간 받아쓰기",
                                   variable=self.v["live"], bg=self.AUTO_ON_BG, fg="#ffffff",
                                   font=F_SMALL, pady=1)
        self.auto_live_row.add(self.cb_live)
        # v2.3.0 — 녹화 중 화면·얼굴 실시간 분석 켜기/끄기
        self.v["live_video"] = self._app_var("v_livevideo", tk.BooleanVar, True)
        self.cb_live_video = uw.BigCheck(self.auto_live_row,
                                         text="녹화 중 실시간 화면·얼굴 분석",
                                         variable=self.v["live_video"], bg=self.AUTO_ON_BG,
                                         fg="#ffffff", font=F_SMALL, pady=1)
        self.auto_live_row.add(self.cb_live_video)
        # v2.3.0 — Auto 동작 선택: 끝까지 자동(자르기+유튜브) / 구간만 찾기(확인 후 제작)
        self.auto_mode_row = tk.Frame(bar, bg=self.AUTO_OFF_BG)
        self.l_auto_mode = tk.Label(self.auto_mode_row, text="Auto 동작", bg=self.AUTO_OFF_BG,
                                    fg="#e8ecf2", font=F_BOLD)
        self.l_auto_mode.pack(side="left")
        _am0 = "full"
        try:
            _am0 = str(self._app_var("v_auto_mode", tk.StringVar, "full").get() or "full")
        except Exception:
            _am0 = "full"
        self.v["auto_mode"] = self._app_var("v_auto_mode", tk.StringVar, _am0)
        self.auto_mode_label = tk.StringVar(
            value=(self.AUTO_MODE_SEG_LABEL if _am0 == "segments" else self.AUTO_MODE_FULL_LABEL))
        self.cb_auto_mode = ttk.Combobox(self.auto_mode_row, textvariable=self.auto_mode_label,
                                         values=(self.AUTO_MODE_FULL_LABEL, self.AUTO_MODE_SEG_LABEL),
                                         state="readonly", font=F_SMALL, width=28)
        self.cb_auto_mode.pack(side="left", padx=(8, 0))
        self.cb_auto_mode.bind("<<ComboboxSelected>>", lambda _e: self._auto_mode_changed())
        self.l_auto_mode_note = tk.Label(self.auto_mode_row, text="", bg=self.AUTO_OFF_BG,
                                         fg="#ffe4e6", font=F_SMALL)
        self.l_auto_mode_note.pack(side="left", padx=(8, 0))
        self._sync_auto_mode_note()
        self.auto_steps = _flow(bar, gap=5)
        self._auto_step_lb = []
        for n in self.AUTO_STAGES:
            lb = tk.Label(self.auto_steps, text="· " + n, bg=self.AUTO_OFF_BG, fg="#c3c9d1",
                          font=(FONT_NAME, 11, "bold"), padx=8, pady=3)
            self.auto_steps.add(lb)
            self._auto_step_lb.append(lb)
        # 옛 이름 — 글자만 들고 있는 숨은 라벨(예전 검사·호환)
        self.l_auto_steps = tk.Label(bar, text="", bg=self.AUTO_OFF_BG, fg="#ffffff",
                                     font=(FONT_NAME, 11, "bold"), anchor="w",
                                     justify="left")
        self._auto_parts_order()
        self.refresh_auto_bar()

    def _auto_parts_order(self):
        """AUTO 바 줄 순서 — 꺼짐(콤팩트)이면 감시 폴더·상태 줄을 감춰 높이를 아낀다"""
        on = False
        try:
            on = bool(self.v["watch"].get())
        except Exception:
            pass
        show = on or not self._compact
        for w in (self.auto_frow, self.auto_live_row, self.auto_mode_row, self.l_auto_state,
                  self.l_auto_steps, self.auto_steps):
            try:
                w.pack_forget()
            except Exception:
                pass
        if show:
            self.auto_frow.pack(fill="x", padx=10, pady=(0, 4 if self._compact else 8))
            self.auto_live_row.pack(fill="x", padx=11, pady=(0, 2))
            self.auto_mode_row.pack(fill="x", padx=11, pady=(0, 2))
            self.l_auto_state.pack(fill="x", padx=11, pady=(0, 2))
            self.auto_steps.pack(fill="x", padx=11, pady=(0, 6 if self._compact else 8))

    AUTO_STAGES = ("감시 중", "기사 매칭 중", "구간 자르기 중", "업로드 중")
    # v2.3.0 — Auto 동작 선택 (기존 동작은 끝까지 자동 — 설정이 없으면 이 값)
    AUTO_MODE_FULL_LABEL = "끝까지 자동 (자르기+유튜브)"
    AUTO_MODE_SEG_LABEL = "구간만 찾기 (확인 후 제작)"
    # v1.5.2 — 단계 배지 색 (AUTO 바가 빨간색이라 그 위에서 읽히는 색으로)
    STEP_ON_BG, STEP_ON_FG = "#FDE047", "#7a2e00"      # 지금 단계 — 밝은 노랑
    STEP_DONE_BG, STEP_DONE_FG = "#9F1239", "#FFE4E6"  # 지난 단계 — ✓
    STEP_WAIT_FG = "#F5B5B5"                            # 아직 오지 않은 단계 — 흐림
    STEP_OFF_FG = "#c3c9d1"                             # AUTO 꺼짐

    def _stage_index(self, stage):
        """지금 단계가 몇 번째인가 — 0~3, 다 끝났으면(완료) 4, 모르면 0 (v1.5.2)"""
        s = str(stage or "").strip()
        if s in self.AUTO_STAGES:
            return self.AUTO_STAGES.index(s)
        if s == "완료":
            return 4
        if s in ("오류", "취소"):
            return -1
        if s in ("", "대기", "감시"):
            return 0
        if "구간 찾기 완료" in s:
            return 4
        if s == "감지" or "기사" in s or "매칭" in s or "인식" in s:
            return 1
        if "자르기" in s or "제작" in s or "처리" in s:
            return 2
        if "검증" in s or "분석" in s or "스튜디오" in s:
            return 1
        if "업로드" in s or "올리" in s:
            return 3
        return 0

    def _auto_stage_title(self, stage=None, on=None):
        """AUTO 바 제목 — 지금 무엇을 하는지 그대로 (v1.5.2)"""
        if on is None:
            try:
                on = bool(self.v["watch"].get())
            except Exception:
                on = False
        if not on:
            s0 = str(stage or "").strip()
            if s0 and s0 not in ("대기", "감시 중", "감시"):
                return f"🤖 AUTO 모드 꺼짐 — {s0}"
            return "🤖 AUTO 모드 꺼짐"
        s = str(stage or "").strip()
        idx = self._stage_index(s)
        # 좁은 칸(3단)은 제목을 짧게 — 오른쪽 [AUTO 끄기] 단추를 밀지 않게
        head = "AUTO" if getattr(self, "_compact", False) else "🤖 AUTO 모드"
        if idx >= 4:
            if "구간 찾기 완료" in s:
                return f"{head} — ✅ 구간 찾기 완료"
            return f"{head} — 완료 ✓"
        if idx < 0:
            if s == "취소":
                return f"{head} — 취소됨"
            return f"{head} — {s or '오류'} ✕"
        if s in ("감지", "대기 중", "처리 중", "오류"):     # 단계 사이의 상태
            return f"{head} — {s}"
        if "녹화" in s:                                      # v1.5.6 — 녹화 중 실시간 받아쓰기
            return f"{head} — 🔴 녹화 중"
        if s and s not in self.AUTO_STAGES:                  # v1.5.6 — '2차 검증 중'처럼 세분화된 단계
            return f"{head} — {s}"
        return f"{head} — {self.AUTO_STAGES[idx]}"

    def _paint_auto_steps(self, stage=None, on=None):
        """단계 표시기 색·글자 — 지금(▶ 노랑) · 지난(✓) · 남은(흐림) (v1.5.2)"""
        labels = getattr(self, "_auto_step_lb", None) or []
        if on is None:
            try:
                on = bool(self.v["watch"].get())
            except Exception:
                on = False
        idx = self._stage_index(stage)
        for i, lb in enumerate(labels):
            name = self.AUTO_STAGES[i]
            try:
                if not on:
                    lb.configure(text="· " + name, bg=self.AUTO_OFF_BG, fg=self.STEP_OFF_FG)
                elif idx >= 4:                       # 완료 — 네 단계 모두 ✓
                    lb.configure(text="✓ " + name, bg=self.STEP_DONE_BG, fg=self.STEP_DONE_FG)
                elif idx < 0:                        # 오류 — 어느 단계인지 모름
                    lb.configure(text="· " + name, bg=self.AUTO_ON_BG, fg=self.STEP_WAIT_FG)
                elif i < idx:                        # 지난 단계
                    lb.configure(text="✓ " + name, bg=self.STEP_DONE_BG,
                                 fg=self.STEP_DONE_FG)
                elif i == idx:                       # 지금 단계
                    lb.configure(text="▶ " + name, bg=self.STEP_ON_BG, fg=self.STEP_ON_FG)
                else:                                # 아직 남은 단계
                    lb.configure(text="· " + name, bg=self.AUTO_ON_BG,
                                 fg=self.STEP_WAIT_FG)
            except Exception:
                pass
        return self._auto_stage_title(stage, on)

    def set_auto_stage(self, stage=None, detail=None):
        """AUTO 진행 단계 — 감시 중 → 기사 매칭 중 → 구간 자르기 중 → 업로드 중 (v1.4.2)

        v1.5.1 — AUTO 모드가 켜져 있으면 앱의 상태 줄·진행 기록에도 같은 단계를 남깁니다.
        """
        self._auto_stage = stage
        if detail is not None:
            self._auto_detail = str(detail)
        try:
            if bool(self.v["watch"].get()) and hasattr(self.app, "set_auto_status"):
                self.app.set_auto_status(stage or "처리 중", detail or "")
                return
        except Exception:
            pass
        try:
            self.refresh_auto_bar()
        except Exception:
            pass

    def _stage_line(self, cur):
        out = []
        for n in self.AUTO_STAGES:
            out.append(("▶ " + n) if n == cur else ("· " + n))
        return "    ".join(out)

    def refresh_auto_bar(self):
        """AUTO 모드 켜짐 = 빨간 바 · 흰 굵은 글씨 / 꺼짐 = 잿빛 바"""
        on = False
        try:
            on = bool(self.v["watch"].get())
        except Exception:
            pass
        bg, line = ((self.AUTO_ON_BG, self.AUTO_ON_LINE) if on
                    else (self.AUTO_OFF_BG, self.AUTO_OFF_LINE))
        for w in (getattr(self, "auto_bar", None), getattr(self, "auto_row", None),
                  getattr(self, "auto_frow", None), getattr(self, "auto_steps", None),
                  getattr(self, "auto_live_row", None), getattr(self, "auto_mode_row", None)):
            try:
                w.configure(bg=bg)
            except Exception:
                pass
        try:
            self.auto_bar.configure(highlightbackground=line, highlightthickness=2)
        except Exception:
            pass
        for w in (getattr(self, "l_auto_folder", None), getattr(self, "l_auto_state", None),
                  getattr(self, "l_auto_mode", None), getattr(self, "l_auto_mode_note", None)):
            try:
                w.configure(bg=bg, fg=("#ffffff" if on else "#d5dae1"))
            except Exception:
                pass
        stage = getattr(self, "_auto_stage", None)
        try:
            app_stage = ""
            try:
                app_stage = self.app.v_auto_stage.get()
            except Exception:
                app_stage = ""
            stage = app_stage or stage
            try:
                name = self.app.v_auto_file.get()
            except Exception:
                name = ""
            # v1.5.2 — 제목도 지금 단계를 그대로 (감시 중 → 기사 매칭 중 → 자르기 → 업로드 → 완료)
            head = self._auto_stage_title(stage, on)
            self.l_auto.configure(text=head, bg=bg, fg="#ffffff")
        except Exception:
            pass
        try:                       # v1.5.2 — 네 단계 배지(지금/지난/남은)
            self._paint_auto_steps(stage or "감시 중", on)
        except Exception:
            pass
        try:                       # 옛 이름 — 숨은 라벨에도 같은 글자를 남겨 둔다(예전 검사·호환)
            steps = getattr(self, "l_auto_steps", None)
            if steps is not None:
                steps.configure(bg=bg, fg="#ffffff",
                                text=(self._stage_line(stage or "감시 중") if on else ""))
        except Exception:
            pass
        try:                       # ttk.Button 은 bg/fg 를 받지 않는다 — 글자만 바꾼다
            narrow = bool(getattr(self, "_compact", False))
            if on:
                label = "■ AUTO 끄기" if narrow else "■ AUTO 모드 끄기"
            else:
                label = "AUTO 켜기" if narrow else "Auto 모드 켜기"
            self.b_auto.configure(text=label)
        except Exception:
            pass
        try:
            self._auto_parts_order()
        except Exception:
            pass
        try:
            folder = self.v["watch_dir"].get().strip() or str(sm.입력)
            detail = getattr(self, "_auto_detail", "")
            if on:
                # v1.5.1 — 앱이 들고 있는 AUTO 상태(폴더·대기·감지·처리 중·마지막 확인)를 그대로
                text = ""
                try:
                    text = self.app.auto_status_text()
                except Exception:
                    text = ""
                if not text:
                    text = (f"● {stage or '감시 중'}" + (f" — {detail}" if detail else "")
                            + f"   ·   감시 폴더 {folder}")
            else:
                text = "새 녹화를 자동으로 자르려면 위 [Auto 모드 켜기]를 누르세요"
            self.l_auto_state.configure(text=text)
        except Exception:
            pass

    def _auto_mode_changed(self):
        """Auto 동작 콤보 변경 — 'full' / 'segments' 를 저장하고 설정.ini 에도 (v2.3.0)"""
        try:
            key = "segments" if self.auto_mode_label.get() == self.AUTO_MODE_SEG_LABEL else "full"
            self.v["auto_mode"].set(key)
            lm.save_land_settings({"Auto동작": key})
            self.app.log("  · Auto 동작: " + ("구간만 찾기 (확인 후 제작)" if key == "segments"
                                              else "끝까지 자동 (자르기+유튜브)"))
        except Exception as e:
            try:
                self.app.log(f"※ Auto 동작을 저장하지 못했습니다: {e}")
            except Exception:
                pass
        self._sync_auto_mode_note()
        try:
            if hasattr(self.app, "_schedule_save_state"):
                self.app._schedule_save_state()
        except Exception:
            pass

    def _sync_auto_mode_note(self):
        try:
            key = "segments" if self.auto_mode_label.get() == self.AUTO_MODE_SEG_LABEL else "full"
            self.v["auto_mode"].set(key)
            txt = ("녹화 뒤 구간 카드만 띄움" if key == "segments"
                   else "녹화 뒤 자르기·유튜브까지")
            self.l_auto_mode_note.configure(text=txt)
        except Exception:
            pass

    def auto_mode(self):
        """Auto 동작 — 'full'(끝까지 자동) / 'segments'(구간만 찾기, 확인 후 제작)"""
        try:
            key = str(self.v["auto_mode"].get() or "full")
        except Exception:
            key = "full"
        return "segments" if key == "segments" else "full"

    def pick_watch_dir(self):
        p = filedialog.askdirectory(title="감시 폴더", initialdir=self.v["watch_dir"].get() or None)
        if p:
            self.v["watch_dir"].set(p)
            # v1.5.1 — 켜 둔 채 폴더를 바꾸면 **새 폴더로 감시를 다시 시작** (예전엔 옛 폴더를 계속 봄)
            try:
                if bool(self.v["watch"].get()) and hasattr(self.app, "restart_watch"):
                    self.app.restart_watch()
            except Exception as e:
                self.app.log(f"※ 감시 폴더를 바꾸지 못했습니다: {e}")
            self.refresh_auto_bar()

    def toggle_auto(self):
        on = not bool(self.v["watch"].get())
        self.v["watch"].set(on)
        try:
            self.app.toggle_watch()
        except Exception as e:
            self.app.log(f"※ Auto 모드를 바꾸지 못했습니다: {e}")
        self.refresh_auto_bar()

    # ---- 0-2) 영상 손질 — v1.4.0 기능을 첫 화면에 (v1.4.1)
    def _build_tools_card(self, host=None):
        b = card(host if host is not None else self, "영상 손질 · 가이드", "v1.4.0 기능",
                 compact=self._compact)
        self._register("tools", b)
        b.grid_columnconfigure(0, weight=1)
        self.v_silence = self._app_var("v_silence", tk.BooleanVar, False)
        self.v_loud = self._app_var("v_loud", tk.BooleanVar, True)
        self.v_safezone = self._app_var("v_safezone", tk.BooleanVar, False)
        self.v_subfx = self._app_var("v_subfx", tk.StringVar, "팝")
        # v1.4.6 — 좁은 단에서도 잘리지 않게 폭이 모자라면 자동으로 아래 줄로
        row = _flow(b, gap=10)
        row.grid(row=0, column=0, columnspan=8, sticky="ew")
        self.chk_silence = uw.BigCheck(row, text="무음 컷", variable=self.v_silence, bg=CARD,
                                       fg=TEXT, font=F_BODY, command=self._tool_changed)
        row.add(self.chk_silence)
        self.chk_loud = uw.BigCheck(row, text="음량 -14 LUFS", variable=self.v_loud, bg=CARD,
                                    fg=TEXT, font=F_BODY, command=self._tool_changed)
        row.add(self.chk_loud)
        self.chk_safezone = uw.BigCheck(row, text="쇼츠 안전영역", variable=self.v_safezone,
                                        bg=CARD, fg=TEXT, font=F_BODY,
                                        command=self._tool_changed)
        row.add(self.chk_safezone)
        fx = tk.Frame(row, bg=CARD)
        tk.Label(fx, text="자막 효과", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        self.cb_subfx = ttk.Combobox(fx, textvariable=self.v_subfx, width=7, state="readonly",
                                     values=["없음", "팝", "카라오케"], font=F_SMALL)
        self.cb_subfx.pack(side="left", padx=(6, 0))
        self.cb_subfx.bind("<<ComboboxSelected>>", lambda _e: self._tool_changed())
        row.add(fx)
        # v1.4.2 — 후반작업용 편집 XML 내보내기 (쇼츠 탭과 같은 설정을 함께 씁니다)
        self.v_nle = self._app_var("v_nle", tk.BooleanVar, False)
        if self._compact:
            self.chk_nle = uw.BigCheck(row, text="편집용 XML", variable=self.v_nle, bg=CARD,
                                       fg=TEXT, font=F_SMALL, command=self._tool_changed)
            row.add(self.chk_nle)
        else:
            self.chk_nle = uw.BigCheck(b, text="편집용 XML 내보내기 (XML + SRT · 다빈치·프리미어)",
                                       variable=self.v_nle, bg=CARD, fg=TEXT, font=F_BODY,
                                       command=self._tool_changed)
            self.chk_nle.grid(row=1, column=0, sticky="w", pady=(8, 0))

    def _tool_changed(self):
        try:
            self.app.save_state()
        except Exception:
            pass
        try:
            self.app.schedule_preview(force=True)
        except Exception:
            pass

    # ---- 1) 원본 영상 — [📂 파일 선택] 이 맨 위에 또렷하게 (v1.4.1)
    def _build_video_card(self, host=None):
        """원본 영상 카드 — 고른 파일 이름이 **한눈에 크게** 보이게 (v1.5.1)

        예전에는 [📁 파일 선택] 옆 좁은 한 줄에 경로·길이·해상도를 다 넣어
        `/Users/a2` 만 보이고 파일 이름과 해상도 끝(`1920x108`)이 잘렸습니다.
          · 1행: [📁 파일 선택] … [✕]
          · 2행: 🎬 파일 이름만 (굵게 · 전체 폭 · 길어도 줄바꿈)
          · 3행: 길이 · 해상도
          · 4행: 전체 경로(작게, 직접 고쳐 넣을 수도 있음 — 마우스를 올리면 전체 경로)
        """
        v = self.v
        b = card(host if host is not None else self, "원본 영상", "16:9 그대로",
                 compact=self._compact)
        self._register("video", b)
        b.grid_columnconfigure(0, weight=1)
        f = tk.Frame(b, bg=CARD)
        f.grid(row=0, column=0, sticky="ew")
        # v2.0.1 — [✕] 대신 눈에 띄는 [🧹 목록 지우기] (사용자 요청)
        self.b_clear_video = ttk.Button(f, text="🧹 목록 지우기",
                                        command=self.clear_source)
        self.b_clear_video.pack(side="right", padx=(4, 0))
        self.b_pick = ttk.Button(f, text="📁 파일 선택", command=self.pick_video)
        self.b_pick.pack(side="left")
        self.b_name = tk.Label(b, text="", bg=CARD, fg=TEXT,
                               font=(FONT_NAME, 14, "bold"), anchor="w", justify="left")
        self.b_name.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.l_dur = tk.Label(b, text="", bg=CARD, fg=ACCENT, font=F_SMALL,
                              anchor="w", justify="left")
        self.l_dur.grid(row=2, column=0, sticky="ew", pady=(1, 0))
        self.e_video = ttk.Entry(b, textvariable=v["video"], font=F_SMALL)
        self.e_video.grid(row=3, column=0, sticky="ew", pady=(3, 0))
        v["video"].trace_add("write", lambda *_a: self._sync_video_name())
        b.bind("<Configure>", lambda e: self._sync_name_wrap(e.width), add="+")
        self._sync_video_name()
        # 유튜브 주소로 받아 바로 원본 영상으로
        uf = tk.Frame(b, bg=CARD)
        uf.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        tk.Label(uf, text="유튜브", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        self.b_ytdl = ttk.Button(uf, text="⬇️ 받기", command=self.download_youtube)
        self.b_ytdl.pack(side="right", padx=(6, 0))
        ttk.Entry(uf, textvariable=v["url"], font=F_INPUT, width=6).pack(side="left", fill="x",
                                                                        expand=True, padx=(6, 0))
        self.dl_text = tk.StringVar(value="")
        self.l_dl = tk.Label(b, textvariable=self.dl_text, bg=CARD, fg=ACCENT, font=F_SMALL,
                             anchor="w")
        self.l_dl.grid(row=5, column=0, sticky="ew")
        # v2.1.1 — 받는 폴더 표시 + 바꾸기 (유튜브 받기 폴더 지정)
        #   단추를 먼저 pack 해야 좁은 칸에서도 단추가 자기 폭을 다 받습니다.
        df = tk.Frame(b, bg=CARD)
        df.grid(row=6, column=0, sticky="ew", pady=(4, 0))
        tk.Label(df, text="받는 폴더", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Button(df, text="📁 바꾸기",
                   command=self.app.pick_ytdl_dir).pack(side="right")
        tk.Label(df, textvariable=self.app.v_ytdl_dir_text, bg=CARD, fg=TEXT,
                 font=F_SMALL, anchor="w").pack(side="left", fill="x", expand=True,
                                                padx=(4, 0))
        if self._compact:
            self.l_dl.grid_remove()          # 받는 중일 때만 한 줄 (세로 아낌)
            self.dl_text.trace_add("write", lambda *_a: self._sync_dl_label())
        if v["video"].get():
            self.show_duration()

    def _sync_video_name(self):
        """고른 파일 이름을 크게 — 이름이 길면 카드 폭에 맞춰 줄바꿈(잘리지 않음)"""
        p = ""
        try:
            p = str(self.v["video"].get() or "").strip()
        except Exception:
            p = ""
        name = Path(p).name if p else ""
        if not name:
            text = "📁 파일 선택을 누르면 여기에 파일 이름이 크게 보입니다"
            fg = MUTED
        else:
            text = f"🎬 {name}"
            fg = TEXT
        try:
            self.b_name.configure(text=text, fg=fg)
        except Exception:
            pass
        try:
            self._sync_name_wrap(self.b_name.master.winfo_width())
        except Exception:
            pass

    def _sync_name_wrap(self, width=None):
        """카드 폭이 바뀌면 파일 이름 줄바꿈 폭도 다시 (잘리지 않게 · 되부름 없이)"""
        try:
            w = int(width or 0)
            if w <= 40:
                return
            wrap = max(200, w - 40)
            if abs(int(float(self.b_name.cget("wraplength") or 0)) - wrap) > 6:
                self.b_name.configure(wraplength=wrap)
        except Exception:
            pass

    def _sync_dl_label(self):
        """내려받기 안내 줄 — 글자가 있을 때만 보이게 (v1.4.5)"""
        try:
            if (self.dl_text.get() or "").strip():
                self.l_dl.grid()
            elif self._compact:
                self.l_dl.grid_remove()
        except Exception:
            pass

    def _build_segment_card(self, parent=None):
        host = parent if parent is not None else self
        b = card(host, "구간 자르기", "기본 4개 · ＋ 로 추가",
                 action=(self.FIND_BTN, self.find_segments))
        self._register("segment", b)
        self.b_find_head = getattr(b, "_action_btn", None)   # v2.0.0 — 글자를 바꿔 씁니다
        b.grid_columnconfigure(0, weight=1)
        # v2.0.4 — "무엇으로 찾을지"를 맨 위에서 고릅니다 (수동 찾기·Auto 모드 공통)
        self._build_search_mode_row(b)
        self.seg_host = tk.Frame(b, bg=CARD)
        self.seg_host.grid(row=1, column=0, sticky="ew")
        self.seg_labels = {}
        self.seg_entries = {}
        self.art_labels = {}
        self.art_buttons = {}
        self._seg_rows = {}
        self._seg_lines = {}           # v1.5.2 — 구간 한 줄(FlowRow) — 칸이 넓어지면 다시 배치
        for i in range(1, self.nseg + 1):
            self._add_seg_row(i)
        tools = _flow(b, gap=6)      # v1.4.6 — 폭이 모자라면 아래 줄로
        tools.grid(row=2, column=0, columnspan=8, sticky="ew", pady=(5, 0))
        self.b_add_seg = ttk.Button(tools, text="＋ 구간 추가", cursor="hand2",
                                    command=self.add_segment)
        tools.add(self.b_add_seg)
        tools.add(ttk.Button(tools, text="전체 구간", cursor="hand2", command=self.reset_range))
        tools.add(ttk.Button(tools, text="✕ 지우기", cursor="hand2", command=self.clear_segments))
        self.b_find_tools = None
        if self._compact:               # 좁은 칸 — 한 줄에 짧게 (찾기는 카드 머리 단추)
            tools.add(ttk.Button(tools, text="📄 기사 여러 개", cursor="hand2",
                                 command=self.load_articles_bundle))
            tools.add(ttk.Button(tools, text="📰 뉴스데스크", cursor="hand2",
                                 command=self.open_newsdesk))
        else:
            self.b_find_tools = ttk.Button(tools, text=self.FIND_BTN, cursor="hand2",
                                           command=self.find_segments)
            tools.add(self.b_find_tools)
            tools.add(ttk.Button(tools, text="📄 기사 여러 개", cursor="hand2",
                                 command=self.load_articles_bundle))
            tools.add(ttk.Button(tools, text="📰 뉴스데스크 불러오기", cursor="hand2",
                                 command=self.open_newsdesk))
        self._build_face_only_line(tools)   # v2.0.0 — 찾기 단추 바로 앞 한 줄
        tools.add(uw.BigCheck(tools, text="범위 지정 인식", variable=self.v["범위지정"],
                              bg=CARD, fg=TEXT, font=F_SMALL, pady=1))
        self._build_adv_group(b)
        tk.Label(b, textvariable=self.seg_hint, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left").grid(row=4, column=0, sticky="ew", pady=(3, 0))
        self.l_art_note = tk.Label(b, textvariable=self.article_note, bg=CARD, fg=ACCENT,
                                   font=F_SMALL, anchor="w", justify="left")
        self.l_art_note.grid(row=5, column=0, sticky="ew")
        self.l_found = tk.Label(b, textvariable=self.found_text, bg=CARD, fg=ACCENT,
                                font=F_SMALL, anchor="w", justify="left")
        self.l_found.grid(row=6, column=0, sticky="ew")
        self.l_face_only = tk.Label(b, textvariable=self.face_note, bg=CARD, fg=MUTED,
                                    font=F_SMALL, anchor="w", justify="left")
        self.l_face_only.grid(row=7, column=0, sticky="ew")
        for var, lb in ((self.article_note, self.l_art_note), (self.found_text, self.l_found)):
            var.trace_add("write", lambda *_a, lb=lb, var=var: self._hide_if_empty(lb, var))
            try:
                uw.bind_wrap(lb, margin=40, lo=200)
            except Exception:
                pass
        self._hide_if_empty(self.l_art_note, self.article_note)
        self._hide_if_empty(self.l_found, self.found_text)
        self._build_cand_panel(b)
        self._update_add_button()

    def _build_adv_group(self, parent):
        """세부 검증·얼굴 인식 옵션 — 하나로 묶어 기본은 접어 둡니다 (v1.5.7)

        구간 카드가 너무 길어졌습니다(오프닝 규칙 · 2차 검증 · 스튜디오 보정 · 얼굴 등록).
        평소에는 **한 줄 요약 + 열기 단추만** 보이고, 누르면 아래에 펼쳐집니다.
        접혀 있어도 값은 그대로 적용되고 설정.ini 에 저장됩니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=3, column=0, sticky="ew", pady=(3, 0))
        self.adv_box = box
        self.b_adv = ttk.Button(box, text=self.ADV_CLOSED, command=self.toggle_adv)
        self.b_adv.pack(fill="x")
        self.l_adv = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                              justify="left")
        self.l_adv.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_adv, margin=40, lo=200)
        except Exception:
            pass
        self.adv_detail = tk.Frame(box, bg=CARD)
        self.adv_detail.grid_columnconfigure(0, weight=1)   # 카드 폭까지 늘어나게 (v1.5.7)
        self._build_report_verify(self.adv_detail)
        self._build_combo_judge(self.adv_detail)
        self._build_opening_rule(self.adv_detail)
        self._build_studio_boundary(self.adv_detail)
        self._build_face_anchor(self.adv_detail)
        self._build_end_screen(self.adv_detail)
        self._apply_adv_state()
        self._sync_adv_summary()

    ADV_CLOSED = "▶ 세부 검증·얼굴 인식 옵션 열기"
    ADV_OPEN = "▼ 세부 검증·얼굴 인식 옵션 접기"

    def toggle_adv(self, force=None):
        """접기/펼치기 — 고른 상태는 창설정.json 에 남습니다"""
        self._adv_open = (not bool(self._adv_open)) if force is None else bool(force)
        self._apply_adv_state()
        try:
            if hasattr(self.app, "_schedule_save_state"):
                self.app._schedule_save_state()
        except Exception:
            pass

    def _apply_adv_state(self):
        try:
            if self._adv_open:
                self.adv_detail.pack(fill='x', pady=(2, 0))
                self.b_adv.configure(text=self.ADV_OPEN)
            else:
                self.adv_detail.pack_forget()
                self.b_adv.configure(text=self.ADV_CLOSED)
        except Exception:
            pass

    def adv_summary(self):
        """접혀 있을 때 보여 줄 한 줄 — 지금 켜진 상태 그대로 (v1.5.7)"""
        parts = ["오프닝 " + ("ON" if self.v["첫규칙"].get() else "OFF")]
        if self.v["검증사용"].get():
            parts.append(f"2차검증 {self.v['리포트최소'].get()}~{self.v['리포트최대'].get()}초")
        else:
            parts.append("2차검증 OFF")
        parts.append("스튜디오 " + ("ON" if self.v["스튜디오보정"].get() else "OFF"))
        n = 0
        try:
            import face_anchor as fa
            n = fa.count()
        except Exception:
            n = 0
        parts.append(f"얼굴 {n}장" + ("" if self.v["얼굴인식"].get() else " (OFF)"))
        try:
            import end_screen as es
            n_end = es.count()
        except Exception:
            n_end = 0
        parts.append(f"끝화면 {n_end}장" + ("" if self.v["끝화면"].get() else " (OFF)"))
        try:
            co = self.combo_options()
            if co["사용"]:
                names = [k for k, v in co["신호"].items() if v]
                parts.append("복합 " + "/".join(names))
            else:
                parts.append("복합 OFF")
        except Exception:
            pass
        return " · ".join(parts)

    def _sync_adv_summary(self):
        try:
            self.l_adv.configure(text=self.adv_summary())
        except Exception:
            pass

    # ------------------------------------------------------------ v2.0.0 얼굴만으로 찾기
    #   v2.0.4 — 찾기 단추는 늘 **🔍 구간 찾기** 하나입니다(무엇으로 찾을지는 위 "찾기 방식"에서 고름)
    FIND_BTN = "🔍 구간 찾기"
    FIND_FACE_TEXT = "🔍 구간 찾기"          # (예전 '🔍 얼굴로 구간 찾기')
    FIND_ARTICLE_TEXT = "🔍 구간 찾기"       # (예전 '🔍 기사로 구간 찾기')
    FIND_FACE_HEAD = "🔍 구간 찾기"          # (예전 '🔍 얼굴로 찾기' — 카드 머리 파란 단추)
    FIND_ARTICLE_HEAD = "🔍 구간 찾기"       # (예전 '🔍 기사로 찾기' — 카드 머리 파란 단추)
    # v2.0.4 — 상단 '찾기 방식' 세 가지 (복합판단 · 얼굴단독 설정과 바로 연동)
    FIND_MODES = ("복합 판단 (기사+얼굴+화면)", "얼굴·화면만 (기사 없이)", "기사 원고만")
    FIND_MODE_COMPLEX, FIND_MODE_FACE, FIND_MODE_ARTICLE = FIND_MODES
    FIND_MODE_HINTS = {
        FIND_MODES[0]: "복합 판단 — 기사·얼굴·스튜디오·끝 멘트를 함께 보고, 켠 신호 중 정한 개수 이상 맞으면 잡습니다",
        FIND_MODES[1]: "얼굴·화면만 — 기사 원고 없이 등록한 아나운서 얼굴·화면 신호만으로 잡습니다",
        FIND_MODES[2]: "기사 원고만 — 기사 문장으로만 잡습니다 (얼굴·화면 신호는 쓰지 않음)",
    }
    FACE_ONLY_HINT = (
        "기사 원고를 한 줄도 넣지 않아도 됩니다 — 등록한 아나운서 얼굴이 나오면 시작, "
        "현장 화면 뒤 다시 나오면 끝 바로 직전에서 잘라 리포트를 채웁니다.")

    def _build_search_mode_row(self, parent):
        """구간 카드 맨 윗줄 — [✓ 기사/음성] [✓ 얼굴/화면] [⚙ 모델 · 세부 설정] (v2.1.5)

        v2.0.4 까지는 콤보상자(복합 판단 / 얼굴·화면만 / 기사 원고만)를 썼습니다.
        v2.1.5 — 콤보 대신 **체크박스 2개**로 바꿈:
          · 둘 다 체크  → 복합 판단 (기사·얼굴·화면을 함께)
          · 기사만 체크 → 기사 원고만
          · 얼굴만 체크 → 얼굴·화면만 (기사 없이)
        기존 설정 키(복합판단·얼굴단독)와 100% 호환되게, 체크를 바꾸면 그 값을 같이 바꿉니다.
        줄은 FlowRow 라 창이 좁아지면 단추가 **아래 줄로自然而然** 내려가고 글자가 안 잘립니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=0, column=0, columnspan=8, sticky="ew", pady=(0, SP_M))
        self.mode_box = box
        row = _flow(box, gap=SP_S)     # v2.1.5 — 8px 격자 (넓으면 1줄, 좁으면 아래로)
        row.pack(fill="x")
        row.add(tk.Label(row, text="찾기", bg=CARD, fg=HEAD, font=F_BOLD))
        self.cb_find_art = uw.BigCheck(row, text="기사/음성", variable=self.v["찾기기사"],
                                       bg=CARD, fg=TEXT, font=F_BOLD, pady=3,
                                       cursor="hand2")
        row.add(self.cb_find_art)
        self.cb_find_face = uw.BigCheck(row, text="얼굴/화면", variable=self.v["찾기얼굴"],
                                        bg=CARD, fg=TEXT, font=F_BOLD, pady=3,
                                        cursor="hand2")
        row.add(self.cb_find_face)
        self.b_model_settings = ttk.Button(row, text="⚙ 모델 · 세부 설정",
                                           command=self.open_model_settings, cursor="hand2")
        row.add(self.b_model_settings)
        # 안내는 아래 줄에 (좁은 칸에서 카드 밖으로 넘치지 않게 줄바꿈)
        self.l_mode = tk.Label(box, textvariable=self.mode_hint, bg=CARD, fg=MUTED,
                               font=F_SMALL, anchor="w", justify="left")
        self.l_mode.pack(fill="x", pady=(SP_S // 2, 0))
        try:
            uw.bind_wrap(self.l_mode, margin=40, lo=200)
        except Exception:
            pass
        for key in ("찾기기사", "찾기얼굴"):
            try:
                self.v[key].trace_add("write", lambda *_a: self._on_find_checks_change())
            except Exception:
                pass
        try:      # v2.1.5 — 예전처럼 '찾기방식' 글자를 바꿔도 체크박스가 따라가게(호환)
            self.v["찾기방식"].trace_add("write", lambda *_a: self._on_mode_var_change())
        except Exception:
            pass
        self._refresh_mode_label(force=True)

    def _on_mode_var_change(self):
        """`찾기방식` 값을 직접 바꿨을 때 (검사·옛 코드 호환) → 체크박스도 맞춤"""
        if getattr(self, "_mode_guard", False) or getattr(self, "_mode_var_busy", False):
            return
        label = str(self.v["찾기방식"].get() or "").strip()
        if label not in self.FIND_MODES:
            return
        self._mode_var_busy = True
        try:
            if label == self.FIND_MODE_COMPLEX:
                self._set_find_checks(True, True)
            elif label == self.FIND_MODE_FACE:
                self._set_find_checks(False, True)
            else:
                self._set_find_checks(True, False)
            self._on_find_checks_change()
        finally:
            self._mode_var_busy = False

    def search_mode(self):
        """화면의 '찾기 방식' — FIND_MODES 중 하나 (체크박스 2개의 조합에서)"""
        return self._mode_from_settings()

    def _mode_from_settings(self):
        """[✓ 기사] [✓ 얼굴] → 찾기 방식 (복합판단·얼굴단독 값과 100% 호환)"""
        try:
            if "찾기기사" in self.v and "찾기얼굴" in self.v:
                art_on = bool(self.v["찾기기사"].get())
                face_on = bool(self.v["찾기얼굴"].get())
                if art_on and face_on:
                    return self.FIND_MODE_COMPLEX
                if face_on:
                    return self.FIND_MODE_FACE
                return self.FIND_MODE_ARTICLE
        except Exception:
            pass
        try:
            if bool(self.v["복합판단"].get()):
                return self.FIND_MODE_COMPLEX
            if bool(self.v["얼굴단독"].get()):
                return self.FIND_MODE_FACE
        except Exception:
            pass
        return self.FIND_MODE_ARTICLE

    def _set_find_checks(self, art_on, face_on):
        """체크박스 2개를 안전하게 맞춤 (되부름 없이)"""
        self._mode_guard = True
        try:
            self.v["찾기기사"].set(bool(art_on))
            self.v["찾기얼굴"].set(bool(face_on))
        finally:
            self._mode_guard = False

    def _refresh_mode_label(self, force=False):
        """설정값(복합판단·얼굴단독) → 체크박스·안내 — 다른 곳에서 체크를 바꿔도 따라감"""
        if getattr(self, "_mode_guard", False) and not force:
            return
        try:
            combo = bool(self.v["복합판단"].get())
            face_only = bool(self.v["얼굴단독"].get())
        except Exception:
            return
        if combo:
            want, art_on, face_on = self.FIND_MODE_COMPLEX, True, True
        elif face_only:
            want, art_on, face_on = self.FIND_MODE_FACE, False, True
        else:
            want, art_on, face_on = self.FIND_MODE_ARTICLE, True, False
        self._set_find_checks(art_on, face_on)
        try:
            self.v["찾기방식"].set(want)
            self.mode_hint.set(self.FIND_MODE_HINTS.get(want, ""))
        except Exception:
            pass

    def _on_find_checks_change(self):
        """체크박스를 바꾸면 → 복합판단 · 얼굴단독 값과 설정.ini 를 함께 바꿉니다

        둘 다 끄면 찾을 것이 없어지므로 **마지막 하나는 남겨 둡니다**(얼굴/화면).
        """
        if getattr(self, "_mode_guard", False):
            return
        art_on = bool(self.v["찾기기사"].get())
        face_on = bool(self.v["찾기얼굴"].get())
        if not art_on and not face_on:
            face_on = True
            self._set_find_checks(False, True)
            try:
                self.mode_hint.set("하나는 켜 두어야 합니다 — [얼굴/화면]으로 찾습니다")
            except Exception:
                pass
        label = (self.FIND_MODE_COMPLEX if (art_on and face_on) else
                 (self.FIND_MODE_FACE if face_on else self.FIND_MODE_ARTICLE))
        self._mode_guard = True
        try:
            self.v["복합판단"].set(label == self.FIND_MODE_COMPLEX)
            self.v["얼굴단독"].set(label == self.FIND_MODE_FACE)
        finally:
            self._mode_guard = False
        try:
            self.v["찾기방식"].set(label)
            self.mode_hint.set(self.FIND_MODE_HINTS.get(label, ""))
        except Exception:
            pass
        try:
            lm.save_land_settings({"복합판단": label == self.FIND_MODE_COMPLEX,
                                   "얼굴단독": label == self.FIND_MODE_FACE})
        except Exception:
            pass
        try:
            self.app.log(f"  · 찾기 방식 — {label}")
        except Exception:
            pass
        try:
            self.refresh_face_note()
        except Exception:
            pass

    def cue_windows(self):
        """뉴스데스크 큐시트 예상 시간대 (없으면 빈 목록) — v2.1.5"""
        try:
            return [dict(w) for w in (getattr(self, "_cue_windows", None) or [])]
        except Exception:
            return []

    def cue_ranges(self):
        """예상 시간대 → 음성 인식 범위 [(시작, 끝)] (없으면 None)"""
        wins = self.cue_windows()
        if not wins:
            return None
        return [(float(w.get("예상시작") or 0.0), float(w.get("예상끝") or 0.0)) for w in wins]

    def find_segments(self, auto_start=False, prewords=None):
        """[🔍 구간 찾기] — 위에서 고른 '찾기 방식'대로 찾습니다 (v2.0.4)

        ① 복합 판단 — 기사·얼굴·스튜디오·끝 멘트 중복 체크 (기사가 없으면 얼굴·화면으로)
        ② 얼굴·화면만 — 기사 원고 없이 등록한 얼굴·화면 신호로
        ③ 기사 원고만 — 순수 기사 텍스트 매칭
        """
        mode = self.search_mode()
        if mode == self.FIND_MODE_FACE:
            return self.find_by_face(auto_start=auto_start)
        return self.find_by_articles(auto_start=auto_start, prewords=prewords,
                                     face_only=(mode == self.FIND_MODE_FACE))

    def _build_face_only_line(self, row):
        """[☐ 기사 없이 얼굴로만 찾기] 최소 [60]초 [☐ 찾은 만큼 늘리기] — 찾기 단추 옆 한 줄 (v2.0.0)"""
        self.cb_face_only = uw.BigCheck(row, text="기사 없이 얼굴로만 찾기",
                                        variable=self.v["얼굴단독"], bg=CARD, fg=TEXT,
                                        font=F_SMALL, pady=1, cursor="hand2")
        row.add(self.cb_face_only)
        row.add(tk.Label(row, text="최소", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_face_min = ttk.Entry(row, textvariable=self.v["얼굴최소"], width=3,
                                    font=F_SMALL, justify="center")
        row.add(self.e_face_min)
        row.add(tk.Label(row, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        self.cb_face_grow = uw.BigCheck(row, text="찾은 만큼 늘리기",
                                        variable=self.v["얼굴단독늘리기"], bg=CARD, fg=TEXT,
                                        font=F_SMALL, pady=1)
        row.add(self.cb_face_grow)
        for key in ("얼굴단독", "얼굴최소", "얼굴단독늘리기"):
            try:
                self.v[key].trace_add("write", lambda *_a: self._on_face_only_change())
            except Exception:
                pass
        self._sync_face_only()

    def face_only_options(self):
        """화면의 얼굴 단독 찾기 값 → {'사용','최소','늘리기'} (범위 안으로)"""
        try:
            mn = float(str(self.v["얼굴최소"].get()).strip().replace("초", ""))
        except (TypeError, ValueError):
            mn = lm.FACE_MIN_LEN if hasattr(lm, "FACE_MIN_LEN") else 60.0
        return {"사용": bool(self.v["얼굴단독"].get()),
                "최소": max(5.0, min(600.0, mn)),
                "늘리기": bool(self.v["얼굴단독늘리기"].get())}

    def _make_find_exclusive(self, keep):
        """복합 판단과 얼굴·화면만은 함께 켜지지 않게 — 마지막에 켠 쪽을 살립니다 (v2.0.4)

        둘 다 켜지면 실제 동작은 얼굴·화면만(얼굴단독)이라 화면의 '찾기 방식'과
        값이 어긋나 보입니다. 사용자가 직접 켜고 끔 때만 서로를 끄고,
        예전 설정.ini 에 둘 다 켜져 있던 경우는 그대로 둡니다(처음에는 둘 다 인정).
        """
        if getattr(self, "_mode_guard", False):
            return
        try:
            if not (bool(self.v["얼굴단독"].get()) and bool(self.v["복합판단"].get())):
                return
            self._mode_guard = True
            try:
                if keep == "얼굴":
                    self.v["복합판단"].set(False)
                else:
                    self.v["얼굴단독"].set(False)
            finally:
                self._mode_guard = False
        except Exception:
            pass

    def _on_face_only_change(self):
        self._make_find_exclusive("얼굴")
        self._sync_face_only()
        try:
            if self._face_opt_job is not None:
                self.after_cancel(self._face_opt_job)
            self._face_opt_job = self.after(700, self._save_face_only)
        except Exception:
            self._save_face_only()

    def _save_face_only(self):
        self._face_opt_job = None
        opt = self.face_only_options()
        try:
            lm.save_land_settings({"얼굴단독": opt["사용"], "얼굴최소길이": opt["최소"],
                                   "얼굴단독늘리기": opt["늘리기"]})
        except Exception as e:
            try:
                self.app.log(f"※ 얼굴 단독 찾기 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def _sync_face_only(self):
        """옵션 상태에 맞춰 찾기 단추 글자·입력 칸·안내를 바꿉니다"""
        on = False
        try:
            on = bool(self.v["얼굴단독"].get())
        except Exception:
            return
        for btn, (face_text, art_text) in (
                (getattr(self, "b_find_head", None), (self.FIND_FACE_HEAD, self.FIND_ARTICLE_HEAD)),
                (getattr(self, "b_find_tools", None), (self.FIND_FACE_TEXT, self.FIND_ARTICLE_TEXT))):
            try:
                btn.configure(text=(face_text if on else art_text))
            except Exception:
                pass
        for w in (getattr(self, "e_face_min", None), getattr(self, "cb_face_grow", None)):
            try:
                w.configure(state=("normal" if on else "disabled"))
            except Exception:
                pass
        try:
            self.cb_face_only.configure(fg=(HEAD if on else TEXT))
        except Exception:
            pass
        note = ""
        if on:
            st = {"등록": 0, "준비": False, "안내": ""}
            try:
                import face_anchor as fa
                st = fa.engine_state()
            except Exception as e:
                st = {"등록": 0, "준비": False, "안내": f"얼굴 인식을 불러오지 못했습니다: {e}"}
            note = self.FACE_ONLY_HINT + " " + (st.get("안내") or "")
        try:
            self.face_note.set(note)
        except Exception:
            pass
        try:
            self.l_face_only.grid() if note else self.l_face_only.grid_remove()
        except Exception:
            pass
        self._refresh_mode_label()          # v2.0.4 — 찾기 방식 콤보도 함께

    # ------------------------------------------------------------ v2.0.0 드라이브 자동 복사
    def drive_options(self):
        """화면의 구글 드라이브 값 → {'사용','폴더'} (설정.ini 저장 모양)"""
        try:
            use = bool(self.v["드라이브복사"].get())
        except Exception:
            use = False
        folder = str(self.v["드라이브폴더"].get() or "").strip() or gd.DEFAULT_FOLDER
        return {"사용": use, "폴더": folder}

    def _save_drive_options(self):
        self._drive_save_job = None
        opt = self.drive_options()
        try:
            lm.save_land_settings({"드라이브자동복사": opt["사용"], "드라이브폴더": opt["폴더"]})
        except Exception as e:
            try:
                self.app.log(f"※ 드라이브 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def _on_drive_option_change(self):
        try:
            if self._drive_save_job is not None:
                self.after_cancel(self._drive_save_job)
            self._drive_save_job = self.after(700, self._save_drive_options)
        except Exception:
            self._save_drive_options()
        self.refresh_drive_note()

    def refresh_drive_note(self):
        """연결 상태·폴더 이름을 한 줄로"""
        try:
            st = gd.state()
            label = st.get("label") or ""
            note = f"{label} · {gd.folder_label(self.drive_options()['폴더'])}"
        except Exception as e:
            note = f"드라이브 상태를 읽지 못했습니다: {e}"
        try:
            self.drive_text.set(note)
        except Exception:
            pass
        return note

    def connect_drive(self, quiet=False):
        """[구글 드라이브 연결] — 브라우저 로그인 1회 (유튜브 토큰과 따로 저장)"""
        if getattr(self.app, "busy", False):
            if not quiet:
                messagebox.showinfo("구글 드라이브", "지금 다른 작업이 돌고 있습니다 — 끝난 뒤에 눌러 주세요.")
            return False
        st = gd.state()
        if st.get("missing"):
            messagebox.showwarning("구글 드라이브", st.get("detail") or "구글 라이브러리가 없습니다.")
            return False
        ok = {"done": False, "error": ""}

        def work():
            try:
                gd.connect(log=lambda m: self.app.q.put(f"  {m}"))
                ok["done"] = True
            except Exception as e:
                ok["error"] = str(e)
                self.app.q.put(f"  ✖ 구글 드라이브 연결 실패: {e}")
            self.app.q.put(("call", lambda: self._after_drive_connect(ok, quiet)))

        self.app.log("━━ 구글 드라이브 연결 (브라우저 로그인)")
        threading.Thread(target=work, daemon=True).start()
        return True

    def _after_drive_connect(self, res, quiet=False):
        self.refresh_drive_note()
        if res.get("done"):
            self.app.log("  ✔ 구글 드라이브 연결 완료 — 로그인 기록은 gdrive_token.json")
            if not quiet:
                try:
                    messagebox.showinfo("구글 드라이브",
                                        "드라이브 연결이 끝났습니다.\n제작이 끝나면 "
                                        "지정한 폴더로 MP4 를 복사합니다.")
                except Exception:
                    pass
        elif not quiet:
            try:
                messagebox.showwarning("구글 드라이브", res.get("error") or "연결하지 못했습니다.")
            except Exception:
                pass

    def copy_to_drive(self, made, S=None):
        """제작 결과 → 구글 드라이브 (켜져 있을 때만) — 작업 스레드에서 부릅니다"""
        S = S if S is not None else self.settings()
        if not S.get("드라이브자동복사"):
            return []
        try:
            self.app.q.put(("call", lambda: self.set_auto_stage("드라이브 복사 중",
                                                               f"{len(made or [])}개 파일")))
        except Exception:
            pass
        res = gd.auto_copy(made, S=S, log=lambda m: self.app.q.put(f"  {m}"),
                           progress=lambda m: self.app.q.put(f"  {m}"),
                           should_stop=self.app.stop_flag.is_set)
        if res:
            self.app.q.put(f"  · {gd.summary_line(res)}")
        return res

    def _build_face_anchor(self, parent):
        """[✓] 아나운서 얼굴로 시작·끝 맞추기 · [아나운서 얼굴 등록…] (v1.5.7)

        등록한 아나운서 얼굴이 **나오는 순간**을 기사 시작, 현장 화면 뒤 **다시 나오는
        순간 바로 직전**을 기사 끝으로 맞춥니다. 사진은 프로그램 폴더
        `아나운서_얼굴/` 에만 두고 배포 파일에는 넣지 않습니다.

        v2.0.2 — 등록 장수(N / 40장 · 권장 3~10장), 엔진 준비 상태(OpenCV · YuNet · SFace),
        마지막 등록 결과·실패 이유를 이 자리에서 바로 보이게 했습니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=9, column=0, sticky="ew", pady=(3, 0))
        row = _flow(box, gap=6)
        row.pack(fill="x")
        self.cb_face = uw.BigCheck(row, text="아나운서 얼굴 인식",
                                   variable=self.v["얼굴인식"], bg=CARD, fg=TEXT,
                                   font=F_SMALL, pady=1)
        row.add(self.cb_face)
        # v2.1.0 — 엔진 선택 (정밀 InsightFace / 가벼움 YuNet+SFace)
        row.add(tk.Label(row, text="엔진", bg=CARD, fg=MUTED, font=F_SMALL))
        self.cb_face_engine = ttk.Combobox(row, textvariable=self.v["얼굴엔진UI"],
                                           values=["정밀 (InsightFace)", "가벼움 (OpenCV)"],
                                           state="readonly", width=(16 if self._compact else 18),
                                           font=F_SMALL)
        row.add(self.cb_face_engine)
        row.add(tk.Label(row, text="유사도", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_face_sim = ttk.Entry(row, textvariable=self.v["얼굴유사도"], width=4,
                                    font=F_SMALL, justify="center")
        row.add(self.e_face_sim)
        try:                    # v2.1.0 — 고른 엔진의 기준값을 보여 줍니다
            if self.face_engine_key() == "정밀":
                self.e_face_sim.configure(textvariable=self.v["얼굴유사도정밀"])
        except Exception:
            pass
        row.add(tk.Label(row, text="% 이상", bg=CARD, fg=MUTED, font=F_SMALL))
        row2 = _flow(box, gap=6)
        row2.pack(fill="x", pady=(2, 0))
        self.b_face_reg = ttk.Button(row2, text="🖼 아나운서 얼굴 등록…",
                                    command=self.open_face_register)
        row2.add(self.b_face_reg)
        self.b_face_prep = ttk.Button(row2, text="⚙ 얼굴 인식 준비",
                                     command=self.prepare_face_engine)
        row2.add(self.b_face_prep)
        self.b_face_clear = ttk.Button(row2, text="🧹 모두 지우기",
                                      command=self.clear_face_photos)
        row2.add(self.b_face_clear)
        row2.add(ttk.Button(row2, text="↻", width=3, command=self.refresh_face_note))
        # 등록 장수 — "등록됨: 3 / 40장 (방송 캡처 3~10장 권장)"
        self.face_count = tk.StringVar(value="")
        self.l_face_count = tk.Label(box, textvariable=self.face_count, bg=CARD, fg=TEXT,
                                     font=F_BOLD, anchor="w", justify="left")
        self.l_face_count.pack(fill="x", pady=(2, 0))
        # 엔진 상태 — "엔진 상태: OpenCV ✓ · 얼굴탐지(YuNet) ✓ 0.2MB · 얼굴인식(SFace) ✓ 36.9MB"
        self.face_engine = tk.StringVar(value="")
        self.l_face_engine = tk.Label(box, textvariable=self.face_engine, bg=CARD, fg=MUTED,
                                      font=F_SMALL, anchor="w", justify="left")
        self.l_face_engine.pack(fill="x", pady=(1, 0))
        # 마지막 등록·준비 결과 — 실패한 파일과 이유를 여기에 남깁니다
        self.face_status = tk.StringVar(value="")
        self.l_face_status = tk.Label(box, textvariable=self.face_status, bg=CARD, fg="#b00020",
                                      font=F_SMALL, anchor="w", justify="left")
        self.l_face_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL,
                                    anchor="w", justify="left")
        self.l_face_hint.pack(fill="x", pady=(2, 0))
        for lb in (self.l_face_count, self.l_face_engine, self.l_face_status, self.l_face_hint):
            try:
                uw.bind_wrap(lb, margin=40, lo=200)
            except Exception:
                pass
        # 등록한 사진 미리보기 — [✕] 로 한 장씩 지웁니다
        self.face_thumbs = tk.Frame(box, bg=CARD)
        self.face_thumbs.pack(fill="x", pady=(2, 0))
        self._face_photos = []
        for key in ("얼굴인식", "얼굴유사도", "얼굴유사도정밀", "얼굴엔진UI"):
            self.v[key].trace_add("write", lambda *_a: self._on_face_opt_change())
        try:
            self.cb_face_engine.bind("<<ComboboxSelected>>",
                                     lambda _e: self._on_face_engine_change())
        except Exception:
            pass
        self.refresh_face_note()

    def face_engine_key(self):
        """화면의 엔진 콤보 → 설정 값 ('정밀' / '가벼움')"""
        label = str(self.v["얼굴엔진UI"].get() or "")
        return "가벼움" if "OpenCV" in label or "가벼움" in label else "정밀"

    def _on_face_engine_change(self):
        """엔진을 바꾸면 유사도 칸을 그 엔진의 기준으로 바꿔 보여 줍니다 (v2.1.0)"""
        try:
            if self.face_engine_key() == "정밀":
                self.e_face_sim.configure(textvariable=self.v["얼굴유사도정밀"])
            else:
                self.e_face_sim.configure(textvariable=self.v["얼굴유사도"])
        except Exception:
            pass
        self.refresh_face_note(save=True)

    def face_options(self):
        """화면의 얼굴 인식 값 → {'사용','유사도','엔진','유사도정밀'} (범위 안으로)"""
        def _num(var, default):
            try:
                return float(str(self.v[var].get()).strip().replace("%", ""))
            except (TypeError, ValueError):
                return default
        sim = _num("얼굴유사도", 36.3)
        sim_p = _num("얼굴유사도정밀", 42.0)
        eng = self.face_engine_key()
        return {"사용": bool(self.v["얼굴인식"].get()),
                "엔진": eng,
                "유사도": max(20.0, min(90.0, sim if eng == "가벼움" else sim_p)),
                "유사도정밀": max(20.0, min(90.0, sim_p)),
                "유사도가벼움": max(20.0, min(90.0, sim))}

    def _on_face_opt_change(self):
        self.refresh_face_note(save=True)

    def _save_face_opts(self):
        self._face_save_job = None
        opt = self.face_options()
        try:
            lm.save_land_settings({"얼굴인식": opt["사용"],
                                   "얼굴엔진": opt["엔진"],
                                   "얼굴유사도": opt["유사도가벼움"],
                                   "얼굴유사도정밀": opt["유사도정밀"]})
        except Exception as e:
            try:
                self.app.log(f"※ 얼굴 인식 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    # ------------------------------------------------------------ v2.1.2 끝 화면 등록
    def _build_end_screen(self, parent):
        """[✓] 끝 화면으로 끝 자르기 · [끝 화면 등록…] (v2.1.2)

        리포트가 끝나고 스튜디오가 아닌 로고·단신 화면이 나올 때가 있습니다.
        그 화면을 사진으로 등록해 두면, 영상에서 같은 화면이 나올 때 그 직전을
        구간 끝으로 자릅니다. 사진은 프로그램 폴더 `끝화면/` 에만 두고
        배포 파일에는 넣지 않습니다. 등록이 없으면 아무것도 하지 않습니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=10, column=0, sticky="ew", pady=(3, 0))
        row = _flow(box, gap=6)
        row.pack(fill="x")
        self.cb_end = uw.BigCheck(row, text="끝 화면으로 끝 자르기",
                                  variable=self.v["끝화면"], bg=CARD, fg=TEXT,
                                  font=F_SMALL, pady=1)
        row.add(self.cb_end)
        row.add(tk.Label(row, text="유사도", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_end_sim = ttk.Entry(row, textvariable=self.v["끝화면유사도"], width=4,
                                   font=F_SMALL, justify="center")
        row.add(self.e_end_sim)
        row.add(tk.Label(row, text="% 이상", bg=CARD, fg=MUTED, font=F_SMALL))
        # v2.1.3 — 끝 화면 여유(초): 끝 화면 첫 프레임에서 이만큼 앞을 구간 끝으로
        row.add(tk.Label(row, text="여유", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_end_margin = ttk.Entry(row, textvariable=self.v["끝화면여유"], width=4,
                                      font=F_SMALL, justify="center")
        row.add(self.e_end_margin)
        row.add(tk.Label(row, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        row2 = _flow(box, gap=6)
        row2.pack(fill="x", pady=(2, 0))
        self.b_end_reg = ttk.Button(row2, text="🖼 끝 화면 등록…",
                                    command=self.open_end_register)
        row2.add(self.b_end_reg)
        self.b_end_clear = ttk.Button(row2, text="🧹 모두 지우기",
                                      command=self.clear_end_photos)
        row2.add(self.b_end_clear)
        row2.add(ttk.Button(row2, text="↻", width=3, command=self.refresh_end_note))
        self.end_count = tk.StringVar(value="")
        self.l_end_count = tk.Label(box, textvariable=self.end_count, bg=CARD, fg=TEXT,
                                    font=F_BOLD, anchor="w", justify="left")
        self.l_end_count.pack(fill="x", pady=(2, 0))
        self.end_status = tk.StringVar(value="")
        self.l_end_status = tk.Label(box, textvariable=self.end_status, bg=CARD, fg="#b00020",
                                     font=F_SMALL, anchor="w", justify="left")
        self.l_end_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL,
                                   anchor="w", justify="left")
        self.l_end_hint.pack(fill="x", pady=(2, 0))
        for lb in (self.l_end_count, self.l_end_status, self.l_end_hint):
            try:
                uw.bind_wrap(lb, margin=40, lo=200)
            except Exception:
                pass
        # 등록한 끝 화면 목록 — [✕] 로 한 장씩 지웁니다
        self.end_list = tk.Frame(box, bg=CARD)
        self.end_list.pack(fill="x", pady=(2, 0))
        for key in ("끝화면", "끝화면유사도", "끝화면여유"):
            self.v[key].trace_add("write", lambda *_a: self._on_end_opt_change())
        self.refresh_end_note()

    def end_options(self):
        """화면의 끝 화면 값 → {'사용','유사도','여유'} (범위 안으로 · v2.1.3)"""
        try:
            sim = float(str(self.v["끝화면유사도"].get()).strip().replace("%", ""))
        except (TypeError, ValueError):
            sim = 80.0
        try:
            margin = float(str(self.v["끝화면여유"].get()).strip().replace("초", ""))
        except (TypeError, ValueError):
            margin = 0.0
        return {"사용": bool(self.v["끝화면"].get()),
                "유사도": max(50.0, min(99.0, sim)),
                "여유": max(0.0, min(3.0, margin))}

    def _on_end_opt_change(self):
        self.refresh_end_note(save=True)

    def _save_end_opts(self):
        self._end_save_job = None
        opt = self.end_options()
        try:
            lm.save_land_settings({"끝화면": opt["사용"],
                                   "끝화면유사도": opt["유사도"],
                                   "끝화면여유": opt["여유"]})
        except Exception as e:
            try:
                self.app.log(f"※ 끝 화면 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def refresh_end_note(self, save=False):
        """등록 장수·목록을 다시 그리고 (0.7초 뒤 설정 저장) — v2.1.2"""
        if save:
            try:
                if getattr(self, "_end_save_job", None) is not None:
                    self.after_cancel(self._end_save_job)
                self._end_save_job = self.after(700, self._save_end_opts)
            except Exception:
                self._save_end_opts()
        try:
            on = bool(self.v["끝화면"].get())
            for w in (getattr(self, "cb_end", None), getattr(self, "b_end_reg", None)):
                try:
                    w.configure(fg=(TEXT if on else "#a8b2bf"))
                except Exception:
                    pass
            try:
                self.e_end_sim.configure(state=("normal" if on else "disabled"))
                self.e_end_margin.configure(state=("normal" if on else "disabled"))
            except Exception:
                pass
            import end_screen as es
            n = es.count()
            rule = ("등록한 끝 화면이 나오면 그 여유(기본 0.0초) 앞을 구간 끝으로 "
                    "자릅니다 (로고·주요 단신 화면 등).")
            note = rule if on else \
                "끝 화면 자르기를 끄면 얼굴·스튜디오 보정 결과만 씁니다."
            self.l_end_hint.configure(text=note)
            try:
                self.end_count.set(
                    f"등록됨: {n} / {es.END_KEEP}장 (로고 화면 캡처 1~3장 권장)")
                self.l_end_count.configure(fg=(TEXT if n else MUTED))
            except Exception:
                pass
            self._draw_end_list()
        except Exception:
            pass
        self._sync_adv_summary()

    def _set_end_status(self, text, error=False):
        """끝 화면 영역의 결과 줄 — 등록 실패 이유를 화면에 남깁니다 (v2.1.2)"""
        text = str(text or "").strip()
        try:
            self.end_status.set(text)
            if text:
                self.l_end_status.configure(fg=("#b00020" if error else GO))
                if not self.l_end_status.winfo_manager():
                    try:
                        self.l_end_status.pack(fill="x", pady=(1, 0), after=self.l_end_count)
                    except Exception:
                        self.l_end_status.pack(fill="x", pady=(1, 0))
            else:
                self.l_end_status.pack_forget()
        except Exception:
            pass

    def _draw_end_list(self):
        """등록한 끝 화면 이름 목록 — [✕] 로 지우기"""
        try:
            for w in self.end_list.winfo_children():
                w.destroy()
            import end_screen as es
            items = es.load_registry()
            if not items:
                tk.Label(self.end_list, text="등록한 끝 화면이 없습니다", bg=CARD,
                         fg=MUTED, font=F_SMALL).pack(side="left")
                return
            for it in items:
                name = it.get("이름") or it.get("파일") or ""
                cell = tk.Frame(self.end_list, bg=CARD)
                cell.pack(side="left", padx=(0, 8))
                tk.Label(cell, text=f"🖼 {name}", bg=CARD, fg=TEXT,
                         font=F_SMALL).pack(side="left")
                tk.Button(cell, text="✕", font=F_SMALL, bd=0, bg=CARD, fg="#b00020",
                          cursor="hand2",
                          command=lambda n=name: self.remove_end_photo(n)).pack(side="left")
        except Exception:
            pass

    def open_end_register(self):
        """[끝 화면 등록…] — 로고·단신 화면 캡처 여러 장을 한 번에 고릅니다"""
        paths = filedialog.askopenfilenames(
            title="끝 화면 사진 고르기 (여러 장 가능)",
            filetypes=[("사진", "*.jpg *.jpeg *.png *.bmp *.webp"), ("모든 파일", "*.*")])
        if not paths:
            return
        self.register_end_photos(list(paths))

    def register_end_photos(self, paths):
        """고른 사진들을 끝 화면으로 등록 (백그라운드)"""
        try:
            import end_screen as es
            n_left = max(0, int(es.END_KEEP) - int(es.count()))
        except Exception as e:
            messagebox.showwarning("끝 화면", f"끝 화면을 불러오지 못했습니다: {e}")
            self._set_end_status(f"끝 화면을 불러오지 못했습니다: {e}", error=True)
            return
        self._set_end_status(f"끝 화면 등록 중… (사진 {len(paths)}장 · 남은 자리 {n_left}장)")
        self.app.log(f"  · 끝 화면 등록 중… (사진 {len(paths)}장)")

        def done(added, failed):
            """화면 스레드 — 결과를 상태 줄과 안내 창으로"""
            n = len(added)
            if failed:
                head = failed[:3]
                why = " · ".join(f"{Path(p).name}: {w}" for p, w in head)
                if len(failed) > len(head):
                    why += f" … 외 {len(failed) - len(head)}장"
                self._set_end_status(f"{n}장 등록 · {len(failed)}장 실패 — {why}", error=True)
            elif n:
                self._set_end_status(f"✔ {n}장 등록 — [끝 화면으로 끝 자르기]를 켜면 씁니다.")
            else:
                self._set_end_status("등록한 사진이 없습니다.", error=True)
            self.refresh_end_note()
            if failed:
                detail = "\n".join(f"· {Path(p).name}: {w}" for p, w in failed[:6])
                more = f"\n… 외 {len(failed) - 6}장" if len(failed) > 6 else ""
                try:
                    messagebox.showwarning("끝 화면 등록",
                                           f"{len(failed)}장은 등록하지 못했습니다.\n\n"
                                           f"{detail}{more}")
                except Exception:
                    pass

        def work():
            try:
                import end_screen as es2
                added, failed = es2.register(paths,
                                             log=lambda m: self.app.q.put("  " + m.strip()))
                self.app.q.put(f"  · 끝 화면 {len(added)}장 등록"
                               + (f" · {len(failed)}장 실패" if failed else ""))
                for p, why in failed[:4]:
                    self.app.q.put(f"    ✖ {Path(p).name}: {why}")
                self.app.q.put(("call", lambda a=added, f=failed: done(a, f)))
            except Exception as e:
                self.app.q.put(f"  ※ 끝 화면 등록 실패: {e}")
                self.app.q.put(("call", lambda m=str(e): (
                    self._set_end_status(f"끝 화면 등록 실패 — {m}", error=True),
                    self.refresh_end_note())))

        threading.Thread(target=work, daemon=True).start()

    def clear_end_photos(self):
        """[🧹 모두 지우기] — 등록한 끝 화면 사진과 목록을 모두 지웁니다"""
        try:
            import end_screen as es
            n = es.count()
        except Exception as e:
            self._set_end_status(f"등록한 끝 화면을 확인하지 못했습니다: {e}", error=True)
            return
        if n <= 0:
            self._set_end_status("지울 등록 끝 화면이 없습니다.")
            return
        try:
            yes = messagebox.askyesno("끝 화면",
                                      f"등록한 끝 화면 {n}장을 모두 지울까요?\n"
                                      "(사진 파일과 목록이 함께 지워집니다. 되돌릴 수 없습니다.)")
        except Exception:
            yes = True
        if not yes:
            return
        try:
            gone = es.clear()
            self._set_end_status(f"등록한 끝 화면 {gone}장을 지웠습니다.")
            self.app.log(f"  · 등록한 끝 화면 {gone}장을 모두 지웠습니다")
        except Exception as e:
            self._set_end_status(f"끝 화면을 지우지 못했습니다: {e}", error=True)
        self.refresh_end_note()

    def remove_end_photo(self, name):
        try:
            import end_screen as es
            if es.remove(name):
                self.app.log(f"  · 등록한 끝 화면을 지웠습니다: {name}")
        except Exception as e:
            self.app.log(f"  ※ 끝 화면을 지우지 못했습니다: {e}")
        self.refresh_end_note()

    def refresh_face_note(self, save=False):
        """등록 장수·엔진 상태·미리보기를 다시 그리고 (0.7초 뒤 설정 저장) — v2.0.2"""
        if save:
            try:
                if getattr(self, "_face_save_job", None) is not None:
                    self.after_cancel(self._face_save_job)
                self._face_save_job = self.after(700, self._save_face_opts)
            except Exception:
                self._save_face_opts()
        fa = None
        try:
            import face_anchor as fa
            st = fa.engine_state(engine=self.face_engine_key())
        except Exception as e:
            st = {"등록": 0, "준비": False, "안내": f"얼굴 인식을 불러오지 못했습니다: {e}",
                  "줄": "엔진 상태: 확인하지 못했습니다", "항목": [], "문제": ["확인 실패"]}
        try:
            on = bool(self.v["얼굴인식"].get())
            for w in (getattr(self, "cb_face", None), getattr(self, "b_face_reg", None)):
                try:
                    w.configure(fg=(TEXT if on else "#a8b2bf"))
                except Exception:
                    pass
            try:
                self.e_face_sim.configure(state=("normal" if on else "disabled"))
            except Exception:
                pass
            rule = ("등록한 얼굴이 화면에 나오면 시작, 현장 화면 뒤 다시 나오면 "
                    "끝 바로 직전에서 자릅니다.")
            note = st.get("안내") or ""
            if not on:
                note = "얼굴 인식을 끄면 v1.5.6 스튜디오 화면 보정 결과를 그대로 씁니다."
            else:
                note = rule + " " + note
            self.l_face_hint.configure(text=note)
            try:
                self.b_face_prep.configure(state=("normal" if not st.get("준비") else "disabled"))
            except Exception:
                pass
        except Exception:
            pass
        # ---- 등록 장수 · 엔진 상태 (v2.0.2)
        n = int(st.get("등록") or 0)
        keep = int(getattr(fa, "FACE_KEEP", 40) or 40)
        lo, hi = getattr(fa, "FACE_RECOMMEND", (3, 10))
        try:
            self.face_count.set(f"등록됨: {n} / {keep}장 (방송 캡처 {lo}~{hi}장 권장)")
            self.l_face_count.configure(fg=(TEXT if n else MUTED))
        except Exception:
            pass
        try:
            line = st.get("줄") or "엔진 상태: 확인하지 못했습니다"
            self.face_engine.set(line)
            ok_all = bool(st.get("cv2_ok") and st.get("준비"))
            self.l_face_engine.configure(fg=(GO if ok_all else "#a35200"))
        except Exception:
            pass
        self._draw_face_thumbs()
        self._sync_adv_summary()

    def _set_face_status(self, text, error=False):
        """얼굴 영역의 결과 줄 — 등록·준비 실패 이유를 화면에 남깁니다 (v2.0.2)"""
        text = str(text or "").strip()
        try:
            self.face_status.set(text)
            if text:
                self.l_face_status.configure(fg=("#b00020" if error else GO))
                if not self.l_face_status.winfo_manager():
                    try:
                        self.l_face_status.pack(fill="x", pady=(1, 0), after=self.l_face_engine)
                    except Exception:
                        self.l_face_status.pack(fill="x", pady=(1, 0))
            else:
                self.l_face_status.pack_forget()
        except Exception:
            pass

    def _draw_face_thumbs(self):
        """등록한 얼굴 사진 작은 미리보기 (최대 12장) — [✕] 로 지우기"""
        try:
            for w in self.face_thumbs.winfo_children():
                w.destroy()
            self._face_photos = []
            import face_anchor as fa
            photos = fa.registered_photos()
            if not photos:
                tk.Label(self.face_thumbs, text="등록한 얼굴 사진이 없습니다", bg=CARD,
                         fg=MUTED, font=F_SMALL).pack(side="left")
                return
            try:
                from PIL import Image, ImageTk
            except Exception:
                Image = ImageTk = None
            for p in photos[:12]:
                cell = tk.Frame(self.face_thumbs, bg=CARD)
                cell.pack(side="left", padx=(0, 6))
                img = None
                if ImageTk is not None:
                    try:
                        im = Image.open(p).convert("RGB")
                        im.thumbnail((64, 64))
                        img = ImageTk.PhotoImage(im)
                    except Exception:
                        img = None
                if img is not None:
                    self._face_photos.append(img)
                    lb = tk.Label(cell, image=img, bg=CARD, bd=1, relief="solid")
                else:
                    lb = tk.Label(cell, text="🖼", bg=CARD, fg=TEXT, font=F_SMALL,
                                  width=6, height=2)
                lb.pack()
                tk.Button(cell, text="✕", font=F_SMALL, bd=0, bg=CARD, fg="#b00020",
                          cursor="hand2",
                          command=lambda n=p.name: self.remove_face_photo(n)).pack()
            if len(photos) > 12:
                tk.Label(self.face_thumbs, text=f"+{len(photos) - 12}", bg=CARD,
                         fg=MUTED, font=F_SMALL).pack(side="left")
        except Exception:
            pass

    def open_face_register(self):
        """[아나운서 얼굴 등록…] — 사진 여러 장을 한 번에 고릅니다"""
        paths = filedialog.askopenfilenames(
            title="아나운서 얼굴 사진 고르기 (여러 장 가능)",
            filetypes=[("사진", "*.jpg *.jpeg *.png *.bmp *.webp"), ("모든 파일", "*.*")])
        if not paths:
            return
        self.register_face_photos(list(paths))

    def register_face_photos(self, paths):
        """고른 사진들을 등록 — 사진마다 얼굴 특징을 뽑습니다 (백그라운드, v2.0.2 결과 표시)"""
        try:
            import face_anchor as fa
            st = fa.engine_state()
        except Exception as e:
            messagebox.showwarning("아나운서 얼굴", f"얼굴 인식을 불러오지 못했습니다: {e}")
            self._set_face_status(f"얼굴 인식을 불러오지 못했습니다: {e}", error=True)
            return
        if not st.get("cv2") or not st.get("모델"):
            lack = " · ".join(st.get("문제") or ["OpenCV·모델"])
            self._set_face_status(f"얼굴 등록 전에 준비가 필요합니다 ({lack}) — "
                                 "[⚙ 얼굴 인식 준비]를 먼저 눌러 주세요.", error=True)
            if messagebox.askyesno("얼굴 인식 준비",
                                   "얼굴 인식에 필요한 OpenCV·모델이 아직 없습니다.\n"
                                   "지금 준비할까요? (약 60MB, 한 번만)"):
                self.prepare_face_engine()
            return
        n_left = max(0, int(getattr(fa, "FACE_KEEP", 40)) - int(st.get("등록") or 0))
        self._set_face_status(f"얼굴 등록 중… (사진 {len(paths)}장 · 남은 자리 {n_left}장)")
        self.app.log(f"  · 아나운서 얼굴 등록 중… (사진 {len(paths)}장)")

        def done(added, failed):
            """화면 스레드 — 결과를 상태 줄과 안내 창으로 (v2.0.2)"""
            n = len(added)
            if failed:
                head = failed[:3]
                why = " · ".join(f"{Path(p).name}: {w}" for p, w in head)
                if len(failed) > len(head):
                    why += f" … 외 {len(failed) - len(head)}장"
                self._set_face_status(f"{n}장 등록 · {len(failed)}장 실패 — {why}", error=True)
            elif n:
                self._set_face_status(f"✔ {n}장 등록 — [아나운서 얼굴 인식]을 켜면 씁니다.")
            else:
                self._set_face_status("등록한 사진이 없습니다.", error=True)
            self.refresh_face_note()
            if failed:
                detail = "\n".join(f"· {Path(p).name}: {w}" for p, w in failed[:6])
                more = f"\n… 외 {len(failed) - 6}장" if len(failed) > 6 else ""
                try:
                    messagebox.showwarning("아나운서 얼굴 등록",
                                           f"{len(failed)}장은 등록하지 못했습니다.\n\n"
                                           f"{detail}{more}")
                except Exception:
                    pass

        def work():
            try:
                import face_anchor as fa2
                added, failed = fa2.register(paths,
                                             log=lambda m: self.app.q.put("  " + m.strip()))
                self.app.q.put(f"  · 아나운서 얼굴 {len(added)}장 등록"
                               + (f" · {len(failed)}장 실패" if failed else ""))
                for p, why in failed[:4]:
                    self.app.q.put(f"    ✖ {Path(p).name}: {why}")
                self.app.q.put(("call", lambda a=added, f=failed: done(a, f)))
            except Exception as e:
                self.app.q.put(f"  ※ 얼굴 등록 실패: {e}")
                self.app.q.put(("call", lambda m=str(e): (
                    self._set_face_status(f"얼굴 등록 실패 — {m}", error=True),
                    self.refresh_face_note())))

        threading.Thread(target=work, daemon=True).start()

    def clear_face_photos(self):
        """[🧹 모두 지우기] — 등록한 얼굴 사진과 특징을 모두 지웁니다 (v2.0.2)"""
        try:
            import face_anchor as fa
            n = fa.count()
        except Exception as e:
            self._set_face_status(f"등록한 얼굴을 확인하지 못했습니다: {e}", error=True)
            return
        if n <= 0:
            self._set_face_status("지울 등록 얼굴이 없습니다.")
            return
        try:
            yes = messagebox.askyesno("아나운서 얼굴",
                                      f"등록한 얼굴 {n}장을 모두 지울까요?\n"
                                      "(사진 파일과 목록이 함께 지워집니다. 되돌릴 수 없습니다.)")
        except Exception:
            yes = True
        if not yes:
            return
        try:
            gone = fa.clear()
            self._set_face_status(f"등록한 얼굴 {gone}장을 지웠습니다.")
            self.app.log(f"  · 등록한 아나운서 얼굴 {gone}장을 모두 지웠습니다")
        except Exception as e:
            self._set_face_status(f"얼굴을 지우지 못했습니다: {e}", error=True)
        self.refresh_face_note()

    def remove_face_photo(self, name):
        try:
            import face_anchor as fa
            if fa.remove(name):
                self.app.log(f"  · 등록한 얼굴 사진을 지웠습니다: {name}")
        except Exception as e:
            self.app.log(f"  ※ 얼굴 사진을 지우지 못했습니다: {e}")
        self.refresh_face_note()

    def prepare_face_engine(self):
        """[⚙ 얼굴 인식 준비] — OpenCV 설치 + 모델 내려받기 (백그라운드, v2.0.2 진행률·실패 표시)"""
        self.b_face_prep.configure(state="disabled")
        self._set_face_status("얼굴 인식 준비 중… (OpenCV·모델 내려받기, 한 번만)")
        self.app.log("  · 얼굴 인식 준비를 시작합니다 (OpenCV·모델, 한 번만)")

        def say(msg):
            """진행 기록 + 화면 상태 줄 (v2.0.2)"""
            self.app.q.put(msg)
            text = str(msg or "").strip()
            if text:
                bad = text.startswith("✖") or "실패" in text
                self.app.q.put(("call", lambda m=text, b=bad: self._set_face_status(m, error=b)))

        def work():
            try:
                import bootstrap
                failed = bootstrap.run(["face"], "tiny", say)
                if failed:
                    try:
                        import face_anchor as fa
                        where = str(fa.model_dir())
                    except Exception:
                        where = "face_models"
                    self.app.q.put("  ※ 얼굴 인식 준비가 끝나지 않았습니다 — 위 안내를 확인하세요.")
                    self.app.q.put(("call", lambda w=where: self._set_face_status(
                        "얼굴 인식 준비가 끝나지 않았습니다 — 위 기록의 이유를 확인하세요. "
                        f"사내망이면 모델(ONNX 2개)을 직접 넣어도 됩니다: {w}", error=True)))
                else:
                    self.app.q.put(("call", lambda: self._set_face_status(
                        "✔ 얼굴 인식 준비 완료 — 이제 [🖼 아나운서 얼굴 등록…]으로 사진을 넣으세요.")))
            except Exception as e:
                self.app.q.put(f"  ※ 얼굴 인식 준비 실패: {e}")
                self.app.q.put(("call", lambda m=str(e): self._set_face_status(
                    f"얼굴 인식 준비 실패 — {m}", error=True)))
            self.app.q.put(("call", self.refresh_face_note))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ v2.0.3 복합 판단
    COMBO_HEAD = "🧩 복합 판단 (중복 체크)"

    def _build_combo_judge(self, parent):
        """[✓] 복합 판단(중복 체크) — 켜 둔 신호를 함께 따져 구간을 확정합니다 (v2.0.3)

        사용자 요청
            "얼굴 인식으로도, 기사 인식으로도 구간을 못 찾았다. 중복 체크(복합 판단)는 안 되나."
        한 가지 신호만 쓰지 않고, 아래 네 신호를 **함께** 봅니다.
            ☑ 기사 원고 매칭       ☑ 아나운서 얼굴 인식
            ☑ 스튜디오(앵커) 감지  ☑ 끝 멘트/무음 경계("… 기자입니다")
        신호 두 개 이상이 맞으면 채택하고, 얼굴 유사도는 보조 기준(28%)까지 받아 줍니다.
        실제 방송 화면에서 확인한 규칙도 함께 씁니다.
            · 아나운서 + 회색·사진 그래픽 배경 → 리포트 시작(자름)
            · 아나운서 + 선명한 파란 세계지도 배경 → 단신(자르지 않고 직전 리포트 끝)
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=6, column=0, sticky="ew", pady=(3, 0))
        row = _flow(box, gap=6)
        row.pack(fill="x")
        self.cb_combo = uw.BigCheck(row, text=self.COMBO_HEAD, variable=self.v["복합판단"],
                                    bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        row.add(self.cb_combo)
        row.add(tk.Label(row, text="신호", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_combo_need = ttk.Entry(row, textvariable=self.v["복합채택신호"], width=2,
                                      font=F_SMALL, justify="center")
        row.add(self.e_combo_need)
        row.add(tk.Label(row, text="개 이상 맞으면 채택", bg=CARD, fg=MUTED, font=F_SMALL))
        # 신호 네 개 — 켜고 끕니다
        row2 = _flow(box, gap=8)
        row2.pack(fill="x", pady=(2, 0))
        self.combo_signal_cbs = []
        for key, label in (("복합기사", "기사 원고 매칭"), ("복합얼굴", "아나운서 얼굴 인식"),
                           ("복합스튜디오", "스튜디오(앵커) 감지"),
                           ("복합끝멘트", "끝 멘트/무음 경계")):
            cb = uw.BigCheck(row2, text=label, variable=self.v[key], bg=CARD, fg=TEXT,
                             font=F_SMALL, pady=1)
            row2.add(cb)
            self.combo_signal_cbs.append((key, cb))
        # 파란 배경 단신 — 실제 뉴스 화면 기준 (기본 켬)
        row3 = _flow(box, gap=6)
        row3.pack(fill="x", pady=(2, 0))
        self.cb_dan = uw.BigCheck(row3, text="파란 배경 단신 제외 / 직전 자르기",
                                  variable=self.v["파랑단신"], bg=CARD, fg=TEXT,
                                  font=F_SMALL, pady=1)
        row3.add(self.cb_dan)
        # v2.1.2 — 단신 화면도 따로 자르기 (기본 꺼짐) · 단신 최소 길이
        self.cb_dan_sep = uw.BigCheck(row3, text="단신 화면도 따로 자르기",
                                      variable=self.v["단신따로자르기"], bg=CARD, fg=TEXT,
                                      font=F_SMALL, pady=1)
        row3.add(self.cb_dan_sep)
        row3.add(tk.Label(row3, text="단신 최소", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_dan_min = ttk.Entry(row3, textvariable=self.v["단신최소"], width=4,
                                   font=F_SMALL, justify="center")
        row3.add(self.e_dan_min)
        row3.add(tk.Label(row3, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        self.l_combo_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL,
                                     anchor="w", justify="left")
        self.l_combo_hint.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_combo_hint, margin=40, lo=200)
        except Exception:
            pass
        for key in ("복합판단", "복합기사", "복합얼굴", "복합스튜디오", "복합끝멘트",
                    "복합채택신호", "파랑단신", "단신따로자르기", "단신최소"):
            self.v[key].trace_add("write", lambda *_a: self._on_combo_change())
        self._sync_combo()

    def combo_options(self):
        """화면의 복합 판단 값 → {'사용','신호':{...},'채택신호','파랑단신',
        '단신따로자르기','단신최소'}"""
        try:
            need = int(float(str(self.v["복합채택신호"].get()).strip().replace("개", "")))
        except (TypeError, ValueError):
            need = 2
        try:
            dan_min = float(str(self.v["단신최소"].get()).strip().replace("초", ""))
        except (TypeError, ValueError):
            dan_min = 30.0
        return {"사용": bool(self.v["복합판단"].get()),
                "신호": {"기사": bool(self.v["복합기사"].get()),
                       "얼굴": bool(self.v["복합얼굴"].get()),
                       "스튜디오": bool(self.v["복합스튜디오"].get()),
                       "끝멘트": bool(self.v["복합끝멘트"].get())},
                "채택신호": max(1, min(4, need)),
                "파랑단신": bool(self.v["파랑단신"].get()),
                "단신따로자르기": bool(self.v["단신따로자르기"].get()),
                "단신최소": max(5.0, min(600.0, dan_min))}

    def _on_combo_change(self):
        """값을 바꾸면 안내 줄을 갱신하고 0.7초 뒤 설정.ini 에 저장 (v2.0.3)"""
        self._make_find_exclusive("복합")
        self._sync_combo()
        try:
            if self._combo_job is not None:
                self.after_cancel(self._combo_job)
            self._combo_job = self.after(700, self._save_combo_opts)
        except Exception:
            self._save_combo_opts()

    def _save_combo_opts(self):
        self._combo_job = None
        opt = self.combo_options()
        try:
            lm.save_land_settings({"복합판단": opt["사용"],
                                   "복합기사": opt["신호"]["기사"],
                                   "복합얼굴": opt["신호"]["얼굴"],
                                   "복합스튜디오": opt["신호"]["스튜디오"],
                                   "복합끝멘트": opt["신호"]["끝멘트"],
                                   "복합채택신호": opt["채택신호"],
                                   "파랑단신": opt["파랑단신"],
                                   "단신따로자르기": opt["단신따로자르기"],
                                   "단신최소길이": opt["단신최소"]})
        except Exception as e:
            try:
                self.app.log(f"※ 복합 판단 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def _sync_combo(self):
        """켜고 끈 상태·안내를 화면에 반영 (v2.0.3)"""
        self._refresh_mode_label()          # v2.0.4 — 찾기 방식 콤보도 함께
        try:
            on = bool(self.v["복합판단"].get())
            for _key, cb in getattr(self, "combo_signal_cbs", []):
                try:
                    cb.configure(fg=(TEXT if on else "#a8b2bf"))
                except Exception:
                    pass
            try:
                self.cb_combo.configure(fg=(HEAD if on else TEXT))
                self.e_combo_need.configure(state=("normal" if on else "disabled"))
                self.cb_dan.configure(fg=(TEXT if on else "#a8b2bf"))
                self.cb_dan_sep.configure(fg=(TEXT if on else "#a8b2bf"))
                self.e_dan_min.configure(state=("normal" if on else "disabled"))
            except Exception:
                pass
            opt = self.combo_options()
            names = [k for k, v in opt["신호"].items() if v]
            if not on:
                self.l_combo_hint.configure(
                    text="복합 판단을 켜면 기사·얼굴·스튜디오·끝 멘트를 함께 보고, "
                         "두 개 이상 맞으면 구간을 잡습니다.")
                return
            msg = (f"켠 신호 {len(names)}개({', '.join(names)}) 중 {opt['채택신호']}개 이상이 "
                   "맞으면 채택합니다")
            if opt["신호"]["얼굴"]:
                msg += " · 얼굴은 보조 기준 28%까지 받아 줍니다"
            if opt["파랑단신"]:
                msg += " · 파란 배경 단신은 자르지 않고 직전 리포트 끝에서 끊습니다"
            if opt["단신따로자르기"]:
                msg += (f" · 단신 화면은 이어진 블록 하나로 따로 자릅니다"
                        f"(단신 최소 {opt['단신최소']:g}초)")
            self.l_combo_hint.configure(text=msg + ".")
        except Exception:
            pass
        self._sync_adv_summary()

    def _build_report_verify(self, parent):
        """[✓] 2차 검증 — 리포트 최소·최대 길이 · 부족 시 정밀 재인식 (v1.5.4)

        1차로 구간을 찾은 뒤, 리포트는 보통 1분 20초 안팎이라는 점을 기준으로 **시작점과
        끝지점을 한 번 더 따집니다.** 두 기사가 붙어 너무 길거나, 중간 문장에 걸려 너무
        짧게 잎힌 구간을 다시 찾고, 그래도 부족하면 옵션에 따라 그 대역만 정밀 모델로
        다시 읽습니다. 값은 바꾸는 즉시 설정.ini 에 저장됩니다(다음 실행에도 그대로).
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        row = _flow(box, gap=6)
        row.pack(fill="x")
        self.cb_report = uw.BigCheck(row, text="2차 검증", variable=self.v["검증사용"],
                                     bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        row.add(self.cb_report)
        row.add(tk.Label(row, text="리포트 최소", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_rep_min = ttk.Entry(row, textvariable=self.v["리포트최소"], width=4,
                                   font=F_SMALL, justify="center")
        row.add(self.e_rep_min)
        row.add(tk.Label(row, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        row.add(tk.Label(row, text="최대", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_rep_max = ttk.Entry(row, textvariable=self.v["리포트최대"], width=4,
                                   font=F_SMALL, justify="center")
        row.add(self.e_rep_max)
        row.add(tk.Label(row, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        row2 = _flow(box, gap=6)
        row2.pack(fill="x", pady=(1, 0))
        self.cb_rep_precise = uw.BigCheck(row2, text="부족 시 정밀 재인식",
                                          variable=self.v["정밀재인식"],
                                          bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        row2.add(self.cb_rep_precise)
        self.l_rep_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                   justify="left")
        self.l_rep_hint.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_rep_hint, margin=40, lo=200)
        except Exception:
            pass
        for key in ("검증사용", "리포트최소", "리포트최대", "정밀재인식"):
            self.v[key].trace_add("write", lambda *_a: self._on_report_opt_change())
        self._sync_report_verify()

    def report_options(self):
        """화면의 2차 검증 값 → {'사용','최소','최대','정밀'} (범위 안으로 다듬어서)"""
        def num(key, default):
            try:
                return float(str(self.v[key].get()).strip().replace("%", ""))
            except (TypeError, ValueError):
                return float(default)
        lo = max(5.0, min(600.0, num("리포트최소", art.REPORT_MIN_LEN)))
        hi = max(30.0, min(1800.0, num("리포트최대", art.REPORT_MAX_LEN)))
        if hi < lo:
            hi = lo
        return {"사용": bool(self.v["검증사용"].get()), "최소": lo, "최대": hi,
                "정밀": bool(self.v["정밀재인식"].get())}

    def _on_report_opt_change(self):
        """값을 바꾸면 안내 줄을 갱신하고 0.7초 뒤 설정.ini 에 저장 (v1.5.4)"""
        self._sync_report_verify()
        try:
            if self._rep_save_job is not None:
                self.after_cancel(self._rep_save_job)
            self._rep_save_job = self.after(700, self._save_report_opts)
        except Exception:
            self._save_report_opts()

    def _save_report_opts(self):
        """2차 검증 옵션을 설정.ini [가로영상] 에 바로 저장 — 다음 실행에도 그대로"""
        self._rep_save_job = None
        opt = self.report_options()
        try:
            lm.save_land_settings({"리포트검증사용": opt["사용"],
                                   "리포트최소길이": opt["최소"],
                                   "리포트최대길이": opt["최대"],
                                   "리포트정밀재인식": opt["정밀"]})
        except Exception as e:
            try:
                self.app.log(f"※ 2차 검증 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def _sync_report_verify(self):
        """켜고 끈 상태·입력값을 안내 줄에 반영 (v1.5.4)"""
        try:
            on = bool(self.v["검증사용"].get())
            precise = bool(self.v["정밀재인식"].get())
            lo, hi = self.report_options()["최소"], self.report_options()["최대"]
            for w in (self.cb_report, self.cb_rep_precise):
                try:
                    w.configure(fg=(TEXT if on else "#a8b2bf"))
                except Exception:
                    pass
            for w in (self.e_rep_min, self.e_rep_max):
                w.configure(state=("normal" if on else "disabled"))
            if not on:
                self.l_rep_hint.configure(
                    text="2차 검증을 끄면 1차로 찾은 시작·끝을 그대로 씁니다.")
                return
            msg = (f"리포트가 {lo:g}초보다 짧거나 {hi:g}초보다 길면 구간의 시작·끝을 "
                   f"다시 찾습니다")
            if precise:
                msg += " · 그래도 부족하면 그 대역만 정밀 모델로 한 번 더 확인합니다."
            else:
                msg += " (정밀 재인식은 꺼져 있습니다)."
            self.l_rep_hint.configure(text=msg)
        except Exception:
            pass
        self._sync_adv_summary()

    def _build_studio_boundary(self, parent):
        """[✓] 스튜디오 화면 경계 보정 — 앵커 화면을 알아보고 기사 끝·시작을 화면에 맞춥니다 (v1.5.6)

        뉴스는 리포트가 끝나면 늘 스튜디오 앵커 화면으로 돌아옵니다.
            · 기사 끝  → “○○ 뉴스 ○○○입니다” 뒤 **스튜디오로 바뀌는 순간 직전**
            · 다음 기사 → 앵커가 소개하는 **스튜디오 화면이 시작되는 순간**부터
        음성으로 잡은 시작·끝을 화면 전환에 맞춰 몇 초씩 다듬습니다.
        값은 바꾸는 즉시 설정.ini [가로영상] 에 저장됩니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=8, column=0, sticky="ew", pady=(3, 0))
        row = _flow(box, gap=6)
        row.pack(fill="x")
        self.cb_studio = uw.BigCheck(row, text="스튜디오 화면 경계 보정",
                                    variable=self.v["스튜디오보정"],
                                    bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        row.add(self.cb_studio)
        row.add(tk.Label(row, text="사람 비중", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_stu_share = ttk.Entry(row, textvariable=self.v["스튜디오비중"], width=4,
                                     font=F_SMALL, justify="center")
        row.add(self.e_stu_share)
        row.add(tk.Label(row, text="% 이상", bg=CARD, fg=MUTED, font=F_SMALL))
        row2 = _flow(box, gap=6)
        row2.pack(fill="x", pady=(1, 0))
        self.cb_stu_start = uw.BigCheck(row2, text="시작도 스튜디오 화면부터",
                                       variable=self.v["스튜디오시작포함"],
                                       bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        row2.add(self.cb_stu_start)
        self.l_stu_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                   justify="left")
        self.l_stu_hint.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_stu_hint, margin=40, lo=200)
        except Exception:
            pass
        for key in ("스튜디오보정", "스튜디오비중", "스튜디오시작포함"):
            self.v[key].trace_add("write", lambda *_a: self._on_studio_opt_change())
        self._sync_studio_boundary()

    def studio_options(self):
        """화면의 스튜디오 경계 보정 값 → {'사용','비중','시작포함'} (범위 안으로 다듬어서)"""
        try:
            share = float(str(self.v["스튜디오비중"].get()).strip().replace("%", ""))
        except (TypeError, ValueError):
            share = 50.0
        share = max(30.0, min(90.0, share))
        return {"사용": bool(self.v["스튜디오보정"].get()), "비중": share,
                "시작포함": bool(self.v["스튜디오시작포함"].get())}

    def _on_studio_opt_change(self):
        """값을 바꾸면 안내 줄을 갱신하고 0.7초 뒤 설정.ini 에 저장 (v1.5.6)"""
        self._sync_studio_boundary()
        try:
            if self._stu_save_job is not None:
                self.after_cancel(self._stu_save_job)
            self._stu_save_job = self.after(700, self._save_studio_opts)
        except Exception:
            self._save_studio_opts()

    def _save_studio_opts(self):
        self._stu_save_job = None
        opt = self.studio_options()
        try:
            lm.save_land_settings({"스튜디오보정": opt["사용"],
                                   "스튜디오비중": opt["비중"],
                                   "스튜디오시작포함": opt["시작포함"]})
        except Exception as e:
            try:
                self.app.log(f"※ 스튜디오 경계 보정 설정을 저장하지 못했습니다: {e}")
            except Exception:
                pass

    def _sync_studio_boundary(self):
        """켜고 끈 상태·값을 안내 줄에 반영 (v1.5.6)"""
        try:
            on = bool(self.v["스튜디오보정"].get())
            opt = self.studio_options()
            for w in (getattr(self, "cb_studio", None), getattr(self, "cb_stu_start", None)):
                try:
                    w.configure(fg=(TEXT if on else "#a8b2bf"))
                except Exception:
                    pass
            try:
                self.e_stu_share.configure(state=("normal" if on else "disabled"))
            except Exception:
                pass
            if not on:
                self.l_stu_hint.configure(text="스튜디오 화면 경계 보정을 끄면 음성으로 찾은 시작·끝을 그대로 씁니다.")
                return
            msg = (f"앵커 화면(사람이 화면 높이의 {opt['비중']:g}% 이상)을 알아보고, 기사 끝은 "
                   "스튜디오로 바뀌는 순간 직전, "
                   + ("다음 기사 시작은 스튜디오 화면부터" if opt["시작포함"]
                      else "다음 기사 시작은 리포트 화면부터") + " 맞춥니다.")
            self.l_stu_hint.configure(text=msg)
        except Exception:
            pass
        self._sync_adv_summary()

    def _build_opening_rule(self, parent):
        """[✓] 첫 구간 오프닝 규칙 — 조건 세 가지를 각각 켜고 끕니다 (v1.5.1)

        방송 뉴스는 늘 같은 차례로 시작합니다.
            ① 광고·예고 (앞 1분 남짓)  →  ② "현재시각을 알려드립니다" 시보
            →  ③ "여러분 안녕하십니까" 앵커 인사  →  ④ 첫 기사
        그래서 첫 구간의 시작을 정하는 조건을 셋으로 나눴습니다.
            ① 최소 시작 시각 (기본 1:05) 이후부터 찾기 — 앞의 광고·예고를 건너뜀
            ② 선행 문구 직후 — 기본 '현재시각을 알려드립니다' ('현재시간…' 도 같은 것으로)
            ③ 시작 인사 지점 — 기본 '여러분 안녕하십니까'
        켜 둔 조건을 **모두** 지켜 첫 구간을 자릅니다. 값은 설정.ini 에 저장됩니다.
        """
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=7, column=0, sticky="ew", pady=(3, 0))
        top = _flow(box, gap=6)
        top.pack(fill="x")
        top.add(uw.BigCheck(top, text="첫 구간 오프닝 규칙", variable=self.v["첫규칙"],
                            bg=CARD, fg=TEXT, font=F_SMALL, pady=1))
        # ① 최소 시작 시각
        r1 = _flow(box, gap=5)
        r1.pack(fill="x", pady=(2, 0))
        self.cb_open_min = uw.BigCheck(r1, text="최소", variable=self.v["첫규칙최소사용"],
                                       bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        r1.add(self.cb_open_min)
        self.e_open_min = ttk.Entry(r1, textvariable=self.v["첫규칙최소시각"], width=6,
                                    font=F_SMALL, justify="center")
        r1.add(self.e_open_min)
        self.l_open_min = tk.Label(r1, text="이후부터 찾기 (예: 1:05)", bg=CARD, fg=MUTED,
                                   font=F_SMALL)
        r1.add(self.l_open_min)
        # ② 선행 문구
        r2 = _flow(box, gap=5)
        r2.pack(fill="x", pady=(1, 0))
        self.cb_open_cue = uw.BigCheck(r2, text="선행 문구", variable=self.v["첫규칙시보사용"],
                                       bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        r2.add(self.cb_open_cue)
        self.e_open_cue = ttk.Entry(r2, textvariable=self.v["첫규칙시보"], width=18,
                                    font=F_SMALL)
        r2.add(self.e_open_cue)
        self.l_open_cue = tk.Label(r2, text="직후부터", bg=CARD, fg=MUTED, font=F_SMALL)
        r2.add(self.l_open_cue)
        # ③ 시작 인사
        r3 = _flow(box, gap=5)
        r3.pack(fill="x", pady=(1, 0))
        self.cb_open_greet = uw.BigCheck(r3, text="시작 인사", variable=self.v["첫규칙멘트사용"],
                                         bg=CARD, fg=TEXT, font=F_SMALL, pady=1)
        r3.add(self.cb_open_greet)
        self.e_open_greet = ttk.Entry(r3, textvariable=self.v["첫규칙멘트"], width=18,
                                      font=F_SMALL)
        r3.add(self.e_open_greet)
        self.l_open_greet = tk.Label(r3, text="지점", bg=CARD, fg=MUTED, font=F_SMALL)
        r3.add(self.l_open_greet)
        self.l_open_hint = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                    justify="left")
        self.l_open_hint.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_open_hint, margin=40, lo=200)
        except Exception:
            pass
        for key in ("첫규칙", "첫규칙최소사용", "첫규칙시보사용", "첫규칙멘트사용"):
            self.v[key].trace_add("write", lambda *_a: self._sync_opening_rule())
        self._sync_opening_rule()

    def _sync_opening_rule(self):
        """켜고 끈 상태를 화면에 반영 — 꺼진 조건의 칸은 흐리게(고칠 수 없게)"""
        def on(key):
            try:
                return bool(self.v[key].get())
            except Exception:
                return False
        master = on("첫규칙")
        use_min, use_cue, use_greet = on("첫규칙최소사용"), on("첫규칙시보사용"), on("첫규칙멘트사용")
        try:
            for widget, active in ((self.e_open_min, master and use_min),
                                   (self.e_open_cue, master and use_cue),
                                   (self.e_open_greet, master and use_greet)):
                widget.configure(state=("normal" if active else "disabled"))
            for widget, active in ((self.l_open_min, master and use_min),
                                   (self.l_open_cue, master and use_cue),
                                   (self.l_open_greet, master and use_greet)):
                widget.configure(fg=(MUTED if active else "#a8b2bf"))
            for widget, active in ((self.cb_open_min, master and use_min),
                                   (self.cb_open_cue, master and use_cue),
                                   (self.cb_open_greet, master and use_greet)):
                try:
                    widget.configure(fg=(TEXT if active else "#a8b2bf"))
                except Exception:
                    pass
            if not master:
                self.l_open_hint.configure(
                    text="꺼 두면 첫 구간도 기사 문장이 맞은 자리에서 자릅니다.")
            elif not (use_min or use_cue or use_greet):
                self.l_open_hint.configure(
                    text="조건을 하나도 안 켰습니다 — 켠 조건이 없으면 첫 구간을 그대로 둡니다.")
            else:
                picks = []
                if use_min:
                    picks.append(f"{self.v['첫규칙최소시각'].get() or '1:05'} 이후")
                if use_cue:
                    picks.append(f"'{self.v['첫규칙시보'].get() or art.OPENING_CUE}' 직후")
                if use_greet:
                    picks.append(f"'{self.v['첫규칙멘트'].get() or art.OPENING_GREET}'")
                self.l_open_hint.configure(
                    text="첫 구간을 " + " → ".join(picks) + " 에서 자릅니다 "
                         "(‘현재시간…’처럼 조금 다르게 읽어도 같은 문구로 봅니다).")
        except Exception:
            pass
        self._sync_adv_summary()

    def opening_rule(self):
        """화면의 오프닝 규칙 → 조건 세 가지 (켜기·문구·시각)"""
        def txt(key, default):
            try:
                return str(self.v[key].get() or "").strip() or default
            except Exception:
                return default

        def on(key, default=True):
            try:
                return bool(self.v[key].get())
            except Exception:
                return default
        return {"켜기": on("첫규칙", True),
                "최소사용": on("첫규칙최소사용", True),
                "최소시각": txt("첫규칙최소시각", "1:05"),
                "시보사용": on("첫규칙시보사용", True),
                "시보": txt("첫규칙시보", art.OPENING_CUE),
                "멘트사용": on("첫규칙멘트사용", True),
                "멘트": txt("첫규칙멘트", art.OPENING_GREET)}

    def _hide_if_empty(self, label, var):
        """안내 줄 — 글자가 있을 때만 자리를 차지 (v1.4.5, 세로 아낌)"""
        try:
            if (var.get() or "").strip():
                label.grid()
            elif self._compact:
                label.grid_remove()
        except Exception:
            pass

    # ---- v1.5.0 못 찾은 구간 후보 · 일치율 하한 ----
    def _ui_scale(self):
        try:
            return float(getattr(self.app, "ui", 1.0) or 1.0)
        except Exception:
            return 1.0

    def _build_cand_panel(self, parent):
        """못 찾은 구간의 후보 3개(시각·일치율·인식된 말) + 일치율 하한 (v1.5.0)"""
        box = tk.Frame(parent, bg=CARD)
        box.grid(row=6, column=0, sticky="ew", pady=(4, 0))
        head = _flow(box, gap=6)
        head.pack(fill="x")
        head.add(tk.Label(head, text="후보", bg=CARD, fg=TEXT, font=F_BOLD))
        head.add(tk.Label(head, text="일치율 하한", bg=CARD, fg=MUTED, font=F_SMALL))
        ent = ttk.Entry(head, textvariable=self.v["cand_floor"], width=4, font=F_SMALL)
        head.add(ent)
        head.add(tk.Label(head, text="%", bg=CARD, fg=MUTED, font=F_SMALL))
        self.b_rejudge = ttk.Button(head, text="다시 판정", command=self.rejudge)
        head.add(self.b_rejudge)
        self.cand_host = tk.Frame(box, bg=CARD)
        self.cand_host.pack(fill="x", pady=(2, 0))
        self.cand_note = tk.Label(box, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                  justify="left")
        self.cand_note.pack(fill="x")
        try:
            uw.bind_wrap(self.cand_note, margin=40, lo=200)
        except Exception:
            pass
        self.refresh_candidates([])

    def _set_cand_note(self, text):
        lbl = getattr(self, "cand_note", None)
        if lbl is None:
            return
        try:
            lbl.configure(text=str(text or ""))
        except Exception:
            pass

    def _miss_reason(self, f):
        """못 찾은 이유 한 줄 — 후보가 없으면 짐작되는 이유까지 (v1.5.0)"""
        why = str(f.get("이유") or "찾지 못함").strip()
        if not (f.get("후보") or []):
            n = len(getattr(self, "_words", None) or [])
            if n and n < 25:
                why += " · 음성이 거의 잡히지 않았습니다"
            elif n:
                why += " · 기사와 다른 내용일 수 있습니다"
        return why

    def refresh_candidates(self, found=None):
        """못 찾은 구간마다 후보 3개를 목록으로 — 누르면 미리보기 이동 (v1.5.0)"""
        host = getattr(self, "cand_host", None)
        if host is None:
            return
        for w in host.winfo_children():
            w.destroy()
        rows = list(found if found is not None else (getattr(self, "_found_all", []) or []))
        misses = [f for f in rows if not f.get("찾음")]
        self._misses = misses
        wrap = max(180, int(520 * self._ui_scale()))
        shown = 0
        for f in misses[:NSEG]:
            no = f.get("no")
            tk.Label(host, text=f"구간 {no} — {self._miss_reason(f)}", bg=CARD, fg=ACCENT,
                     font=F_SMALL, anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x", pady=(3, 1))
            cands = list(f.get("후보") or [])[:3]
            if not cands:
                tk.Label(host, text="  · 후보 없음 — 기사 첫 줄을 실제 멘트로 바꾸면 잡히기도 합니다",
                         bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                         wraplength=wrap).pack(fill="x")
                continue
            for c in cands:
                shown += 1
                line = _flow(host, gap=4)
                line.pack(fill="x", pady=1)
                pct = int(round(float(c.get("score") or 0) * 100))
                line.add(uw.make_button(
                    line, text=f"▸ {lm.fmt_clock_fine(c.get('start'))} · {pct}%",
                    command=lambda no=no, t=c.get("start"): self.preview_candidate(no, t),
                    relief="flat", bd=0, highlightthickness=1, highlightbackground=CARD_LINE,
                    bg="#eef4fd", fg=HEAD, activebackground="#dfeafc", cursor="hand2",
                    font=F_SMALL, padx=7, pady=3, tk_module=tk))
                line.add(ttk.Button(line, text="시작", width=4,
                                    command=lambda no=no, t=c.get("start"):
                                    self.fill_candidate(no, "시작", t)))
                line.add(ttk.Button(line, text="끝", width=4,
                                    command=lambda no=no, t=c.get("end"):
                                    self.fill_candidate(no, "끝", t)))
                text = (c.get("text") or "").strip()
                if text:
                    line.add(tk.Label(line, text=f'"{text[:26]}"', bg=CARD, fg=MUTED,
                                      font=F_SMALL))
        if not misses:
            self._set_cand_note("")
        elif not shown:
            self._set_cand_note("후보가 없습니다 — 음성이 잡히지 않았거나 기사와 다른 내용일 수 있습니다.")
        else:
            self._set_cand_note("후보를 누르면 미리보기가 그 시각으로 갑니다 · "
                                "[시작]/[끝] 단추로 바로 채우세요.")

    def preview_candidate(self, no, t):
        """후보 시각으로 미리보기 이동 (v1.5.0)"""
        try:
            no, t = int(no), float(t)
        except (TypeError, ValueError):
            return
        try:
            self.pv_row.set(no)
        except Exception:
            pass
        self.set_basis(no, "시작", move=False)
        self.set_scrub(t, schedule=True)
        self.status.set(f"구간 {no} 후보 {lm.fmt_preview_clock(t)} 지점의 화면입니다")

    def fill_candidate(self, no, which, t):
        """후보 시각을 그 구간의 시작/끝 칸에 넣기 (v1.5.0)"""
        try:
            no, t = int(no), float(t)
        except (TypeError, ValueError):
            return
        which = "끝" if str(which).strip() == "끝" else "시작"
        var = self.v.get(f"s{no}_{'end' if which == '끝' else 'start'}")
        if var is None:
            return
        t = lm.clamp_clock(t, self.video_total())
        self._writing_time = True
        try:
            self.v[f"s{no}_on"].set(True)
            var.set(lm.fmt_clock_fine(t))
        finally:
            self._writing_time = False
        self._update_len_from_range(no)
        self._update_seg_labels()
        self.found_text.set(f"구간 {no} {which} = {lm.fmt_clock_fine(t)} (후보에서 넣었습니다 — "
                            f"미리보기로 확인하세요)")
        self.status.set(f"구간 {no} {which} 칸을 채웠습니다.")
        self.app.log(f"  · 구간 {no} {which} = {lm.fmt_clock_fine(t)} — 후보에서 넣었습니다")
        try:
            self.pv_row.set(no)
            self.set_basis(no, which, move=False)
            self.set_scrub(t, schedule=True)
        except Exception:
            pass
        try:
            self.app.schedule_preview()
        except Exception:
            pass

    def rejudge(self):
        """일치율 하한을 바꿔 다시 판정 — 음성 인식은 다시 하지 않습니다 (v1.5.0)"""
        try:
            floor = float(str(self.v["cand_floor"].get()).replace("%", "").strip())
        except (TypeError, ValueError):
            floor = 34.0
        floor = max(15.0, min(85.0, floor))
        self.v["cand_floor"].set(f"{floor:g}")
        self._hit_ratio = floor / 100.0
        if not self.articles():
            messagebox.showwarning("다시 판정", "구간 카드에 기사 원고를 먼저 넣어 주세요.")
            return
        self.app.log(f"━━ 다시 판정: 일치율 하한 {floor:g}% (음성 인식은 건너뜁니다)")
        words = getattr(self, "_words", None)
        if words:
            found = lm.rematch(self._articles_used or self.articles(), words, self.settings(),
                               hit_ratio=self._hit_ratio, total=self.video_total() or None)
            self.apply_articles(found, dialog=False, from_rejudge=True)
            return
        # 아직 받아쓴 결과가 없으면 [기사로 찾기]와 같은 길로 — 같은 영상이면 캐시라 즉시 끝납니다
        self.find_by_articles()

    def _scope_ranges(self):
        """'범위 지정 인식' — 적어 둔 시작·끝 시각 주변만 인식 (v1.5.0)"""
        var = self.v.get("범위지정")
        if var is None or not bool(var.get()):
            return None
        out = []
        total = self.video_total() or None
        for i in self._seg_ids():
            s = self.v[f"s{i}_start"].get().strip()
            e = self.v[f"s{i}_end"].get().strip()
            if not s:
                continue
            try:
                a = lm.parse_timecode(s)
            except ValueError:
                continue
            try:
                b = lm.parse_timecode(e) if e else a + 600.0
            except ValueError:
                b = a + 600.0
            if total:
                b = min(float(total), b)
            if b - a >= 3.0:
                out.append((a, b))
        return out or None

    def _keep_words(self, words):
        """받아쓴 결과를 들고 있는다 — [다시 판정]이 음성 인식 없이 돌도록 (v1.5.0)"""
        try:
            self._words = list(words or [])
        except Exception:
            self._words = None

    def _auto_width_entry(self, ent, var, base=None):
        """시간 칸 폭 — 글자가 길어지면 칸도 늘어 숫자가 잘리지 않게 (v1.4.7)

        '13:48'·'01:47' 다섯 자리는 기본 폭에서 넉넉히 보이고, '1:23:45' 일곱 자리가
        들어오면 그만큼 넓힙니다. 지우면 기본 폭으로 돌아갑니다.
        """
        if base is None:
            try:
                base = int(ent.cget("width"))
            except Exception:
                base = 6

        def sync(*_a):
            try:
                need = len((var.get() or "").strip()) + 1
                w = max(int(base), need)
                if int(ent.cget("width")) != w:
                    ent.configure(width=w)
                    # v1.5.2 — 칸이 넓어지면 그 줄을 다시 배치(넘치면 아래 줄로)
                    # v2.1.3 — 폭을 바꾼 직후에는 reqwidth 가 아직 낡은 값이라 바로
                    #   reflow 하면 ▶ 단추가 입력칸 위에 겹쳐 놓입니다. 한 틱 뒤에도
                    #   다시 배치해 늦게 늘어난 폭을 반영합니다 (FlowRow 검증과 함께).
                    for line in (getattr(self, "_seg_lines", {}) or {}).values():
                        try:
                            if line.winfo_exists():
                                line.reflow()
                                line.after_idle(line.reflow)
                        except Exception:
                            pass
            except Exception:
                pass
        try:
            var.trace_add("write", sync)
        except Exception:
            return ent
        sync()
        return ent

    def _add_seg_row(self, i):
        """구간 한 줄 — ☑ 구간 1 ○ 시작 [00:00] ▶ 끝 [00:00] ▶ 길이 [00:00] 📝 ✕

        v1.4.5 — 3단(가운데 칸)에서도 한 줄에 들어가게 폭을 줄였습니다.
        v1.4.6 — 그래도 폭이 모자라면 오른쪽 단추가 아래 줄로 내려갑니다(FlowRow).
        v1.4.7 — 시간 칸이 좁아 '13:48'·'01:47' 끝자리가 잘리던 문제.
        v1.5.2 — 3단에서도 **한 줄**로 놓고, 폭이 모자랄 때만 FlowRow 가 아래로 내립니다.
          (v1.4.7 은 3단을 무조건 두 줄로 갈라, 가운데 칸이 넓어도 두 줄이었습니다)
          시간 칸 폭은 글자 수에 맞춰 늘어나므로 숫자가 잘리지 않습니다.
        v2.1.3 — 구간 1~4행에서 ▶ 단추가 입력칸을 덮던 문제: fmt_clock_fine 값은
          '1:04.3'처럼 6~7자인데 기본 폭이 5자라 값이 들어올 때마다 칸이 늦게
          늘어나고, 그 사이 FlowRow 가 낡은 폭으로 ▶ 를 놓아 겹쳤습니다.
          좁은 칸(3단)에서는 기본 폭을 7자(시작·끝)·6자(길이)로 넓혀 값이 들어와도
          칸 폭이 그대로이고, ▶ 단추 폭도 2자로 고정해 글자가 잘리지 않게 했습니다.
          2단은 기본 폭을 그대로 두고 FlowRow 검증이 늦게 늘어나는 폭을 잡습니다
          (기본 폭을 넓히면 2단 한 줄 여유 검사가 깨집니다). 그래도 폭이
          모자라면 FlowRow 가 아래 줄로 내립니다.
        """
        v = self.v
        # v2.0.0 — 9번 이후 칸은 처음 만들 때 없으므로 그때 값을 만듭니다
        for _key, _cls, _dflt in (("on", tk.BooleanVar, False), ("start", tk.StringVar, ""),
                                  ("end", tk.StringVar, ""), ("len", tk.StringVar, "")):
            _sk = f"s{i}_{_key}"
            if _sk not in v:
                v[_sk] = _cls(value=_dflt)
        row = tk.Frame(self.seg_host, bg=CARD)
        row.pack(fill="x", pady=(0, 1))
        self._seg_rows[i] = row
        line1 = _flow(row, gap=2 if self._compact else 5)
        line1.pack(fill="x")
        self._seg_lines[i] = line1
        chk = uw.BigCheck(line1, text=(f"{i}" if self._compact else f"구간 {i}"),
                          variable=v[f"s{i}_on"], bg=CARD, fg=TEXT,
                          font=(F_BOLD if self._compact else F_BOLD), pady=1)
        line1.add(chk)
        radio = uw.BigRadio(line1, text="", variable=self.pv_row, value=i, bg=CARD, size=18,
                            pady=1, command=self.on_pv_row)
        line1.add(radio)
        # v2.1.3 — '1:04.3' 6~7자 기본 폭은 좁은 칸(3단)에만: 2단은 값이 들어와도
        #   칸이 늦게 늘어나는 일을 FlowRow 검증이 잡아 주고, 기본 폭을 넓히면
        #   2단 한 줄 여유(12% 흉내 검사)가 깨집니다. 3단은 어차피 좁아 아래로 내립니다.
        narrow_w = (7, 7, 6) if self._compact else (5, 5, 5)
        for text, key, width in (("시작", "start", narrow_w[0]), ("끝", "end", narrow_w[1]),
                                 ("길이", "len", narrow_w[2])):
            line1.add(self._seg_entry_group(line1, i, text, key, width))
        line1.add(self._article_button(line1, i))
        line1.add(self._clear_button(line1, i))
        # v2.1.0 — 이 구간을 소리까지 들으며 바로 재생 (사용자 요청)
        line1.add(self._nav_button(line1, ("▶" if self._compact else "▶ 재생"),
                                   lambda i=i: self.play_clip("구간", row=i),
                                   padx=(3 if self._compact else 5),
                                   pady=(3 if self._compact else 4),
                                   width=(2 if self._compact else None)))
        lb = tk.Label(line1, text="", bg=CARD, fg=ACCENT, font=F_SMALL, anchor="w")
        line1.add(lb)
        self.seg_labels[i] = lb
        self._bind_seg(i)

    def _seg_entry_group(self, parent, i, text, key, width):
        """'시작 [3:24] ▶' 한 묶음 — 폭은 글자 수에 맞춰 늘어난다 (v1.4.7)"""
        v = self.v
        grp = tk.Frame(parent, bg=CARD)
        tk.Label(grp, text=text, bg=CARD, fg=TEXT, font=F_SMALL).pack(side="left")
        ent = ttk.Entry(grp, textvariable=v[f"s{i}_{key}"], width=width,
                        font=(F_SMALL if self._compact else F_INPUT))
        ent.pack(side="left", padx=(2, 0))
        self.seg_entries[(i, text)] = ent
        self._auto_width_entry(ent, v[f"s{i}_{key}"], width)
        if key != "len":
            # v1.4.9 — 좁은 3단에서도 [▶] 를 빼지 않습니다. 폭이 모자라면
            #   FlowRow 가 줄을 바꿔 아래로 내려갈 뿐, 단추는 늘 있습니다.
            # v1.5.2 — 여백을 줄여 한 줄에 더 잘 맞게
            # v2.1.3 — 단추 폭 2자로 고정(좁은 칸에서만): 글꼴에 따라 ▶ 글자가
            #   reqwidth 보다 넓게 그려져 검은 네모처럼 입력칸을 덮던 일을 막습니다.
            #   2단은 여유가 적어 폭 고정(+5px씩)이 한 줄 검사를 깨뜨리므로 그대로 둡니다.
            self._nav_button(grp, "▶",
                             lambda i=i, w=text: self.goto_seg(i, w),
                             padx=(2 if self._compact else 4),
                             pady=(3 if self._compact else 4),
                             width=(2 if self._compact else None)).pack(
                side="left", padx=(2, 0), pady=1)
        return grp

    def _article_button(self, parent, i):
        """📝 기사 — 누르면 붙여넣기 창(우선) 또는 .txt 파일 중에서 고릅니다"""
        btn = uw.make_button(parent, text="", command=lambda i=i: self.edit_article(i),
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=CARD_LINE, cursor="hand2",
                             font=F_SMALL, padx=(4 if self._compact else 6), pady=3,
                             tk_module=tk)
        self.art_buttons[i] = btn
        self._paint_article_button(i)
        return btn

    def _clear_button(self, parent, i):
        return uw.make_button(parent, text="✕", command=lambda i=i: self.clear_article(i),
                              relief="flat", bd=0, highlightthickness=1,
                              highlightbackground=CARD_LINE, bg="#f2f4f7", fg=MUTED,
                              activebackground="#e3e7ee", cursor="hand2",
                              font=F_SMALL, padx=(4 if self._compact else 5), pady=3,
                              tk_module=tk)

    def _paint_article_button(self, i):
        """기사가 들어간 구간은 색으로 표시 — '📝 기사 2줄' / '📝 기사 없음'"""
        btn = (getattr(self, "art_buttons", {}) or {}).get(i)
        if btn is None:
            return
        text = (self._articles.get(i) or "").strip()
        n = len(text.splitlines()) if text else 0
        try:
            if text:
                title = art.article_title(text)
                if getattr(self, "mid_host", None) is not None:   # 3단 가운데 칸 — 아이콘만
                    label = "📝"
                else:
                    label = "📝 " + (title[:12] + "…" if len(title) > 12 else title or f"기사 {n}줄")
                btn.configure(text=label, bg="#e8f1fd", fg=HEAD,
                              activebackground="#d8e8fb",
                              highlightbackground=ACCENT)
            else:
                btn.configure(text=("📝" if getattr(self, "mid_host", None) is not None
                                    else "📝 기사"), bg="#f2f4f7", fg=TEXT,
                              activebackground="#e3e7ee", highlightbackground=CARD_LINE)
            # v1.5.2 — 글자 길이가 바뀌면 그 줄을 다시 배치
            line = (getattr(self, "_seg_lines", {}) or {}).get(i)
            if line is not None:
                line.reflow()
        except Exception:
            pass

    def edit_article(self, i):
        """📝 기사 — 붙여넣기 창을 엽니다 (.txt 파일도 같은 창에서 불러옴, v1.4.2)"""
        ArticleDialog(self, i)

    def _bind_seg(self, i):
        v = self.v
        start_e = self.seg_entries.get((i, "시작"))
        end_e = self.seg_entries.get((i, "끝"))
        len_e = self.seg_entries.get((i, "길이"))
        for entry, which in ((start_e, "시작"), (end_e, "끝")):
            if entry is None:
                continue
            entry.bind("<FocusIn>", lambda _e, i=i, w=which: self.set_basis(i, w))
            entry.bind("<Button-1>", lambda _e, i=i, w=which: self.set_basis(i, w))
            entry.bind("<FocusOut>", lambda _e, i=i, w=which: self._format_field(i, w))
            entry.bind("<Return>", lambda _e, i=i, w=which: self._format_field(i, w))
        if len_e is not None:
            len_e.bind("<FocusOut>", lambda _e, i=i: self._format_field(i, "길이"))
            len_e.bind("<Return>", lambda _e, i=i: self._format_field(i, "길이"))
        for key in (f"s{i}_start", f"s{i}_end"):
            v[key].trace_add("write", lambda *_a: self._update_seg_labels())
        for which, sfx in (("시작", "start"), ("끝", "end")):
            v[f"s{i}_{sfx}"].trace_add(
                "write", lambda *_a, i=i, w=which: self._time_typed(i, w))
        for key in (f"s{i}_start", f"s{i}_end"):
            v[key].trace_add("write", lambda *_a, i=i: self._update_len_from_range(i))
        v[f"s{i}_len"].trace_add("write", lambda *_a, i=i: self._apply_len_to_end(i))

    def add_segment(self):
        """[＋ 구간 추가] — 구간 칸을 하나 더 (최대 MAX_SEGMENTS_FACE=20개)

        v2.0.0 — 기사 없이 얼굴로 찾으면 찾은 리포트만큼 저절로 늘어납니다.
        """
        self.ensure_seg_rows(self.nseg + 1, force=True)

    def ensure_seg_rows(self, n, force=False):
        """구간 칸을 n개까지 늘립니다 → 새로 만든 번호 목록 (최대 20개)"""
        n = max(1, min(NSEG_MAX, int(n)))
        added = []
        while self.nseg < n:
            self.nseg += 1
            self._add_seg_row(self.nseg)
            self._build_seg_upload_rows(self.nseg)
            added.append(self.nseg)
        self._update_add_button()
        self._update_seg_labels()
        for _i in range(1, self.nseg + 1):
            self._update_len_from_range(_i)
        if added:
            self.app.log(f"  · 구간 {', '.join(str(a) for a in added)} 칸을 추가했습니다.")
            try:
                self.app.save_state()
            except Exception:
                pass
        elif force and self.nseg >= NSEG_MAX:
            self.app.log(f"  · 구간은 {NSEG_MAX}개까지입니다.")
        return added

    def _update_add_button(self):
        try:
            full = self.nseg >= NSEG_MAX
            self.b_add_seg.configure(state=("disabled" if full else "normal"),
                                     text=(f"구간 {NSEG_MAX}개 — 최대" if full else "＋ 구간 추가"))
        except Exception:
            pass

    # ---- 3) 로고 — 2단은 한 줄(1열)로, 3단은 두 줄로 (v1.4.1)
    def _build_logo_card(self, i, parent=None):
        """로고 카드 — 2단 보기: 로고마다 카드 하나 (예전 그대로)"""
        v = self.v
        host = parent if parent is not None else self
        b = card(host, f"로고 {i}", "6자리 · 이동(px)", compact=self._compact)
        self._register("logo", b)
        b.grid_columnconfigure(0, weight=1)
        self._logo_detail = getattr(self, "_logo_detail", {})
        self._logo_toggle = getattr(self, "_logo_toggle", {})
        nums = self._logo_row(b, i, 0, expanded=True)
        if self._compact:
            nums.grid_remove()

    def _build_logo_cards(self, parent=None):
        """3단 보기 — 로고 1·2 를 한 카드에 두 줄로 (세부는 ▸ 로 펼침)"""
        host = parent if parent is not None else self
        b = card(host, "로고", "1 · 2 · 6자리", compact=True)
        self._register("logo", b)
        b.grid_columnconfigure(0, weight=1)
        self._logo_detail = getattr(self, "_logo_detail", {})
        self._logo_toggle = getattr(self, "_logo_toggle", {})
        for i in (1, 2):
            nums = self._logo_row(b, i, (i - 1) * 3, expanded=False)
            nums.grid_remove()

    def _logo_row(self, b, i, row, expanded=False):
        """로고 한 줄 — 로고 1 [ ] 사용 [파일 .......] [찾기] [✕] [▾]

        v1.4.6 — 폭이 모자라면 오른쪽 [찾기]·[✕]·크기 칸이 자동으로 아래 줄로 내려갑니다.
        v1.5.2 — 3단에서도 **한 줄**(로고·사용·칸·찾기·✕·▾)로 놓고, 크기·위치 줄은
          늘 아래 한 줄로 따로 둡니다. 가운데 칸처럼 넓으면 첫 줄에 다 들어갑니다.
        """
        v = self.v
        compact = bool(self._compact)
        # v2.1.1 — 한글 글자가 ttk 폭 단위보다 넓어서 [찾기]·[✕]·[▾] 글자가 잘렸습니다.
        # 단추 폭을 넓히고 간격을 조금 벌립니다.
        gap = 6 if compact else 10
        line = _flow(b, gap=gap)
        line.grid(row=row, column=0, columnspan=8, sticky="ew", pady=(0, 1))
        line.add(tk.Label(line, text=f"로고 {i}", bg=CARD, fg=TEXT, font=F_BOLD))
        line.add(uw.BigCheck(line, text="사용", variable=v[f"l{i}_on"], bg=CARD, fg=TEXT,
                             font=F_SMALL, pady=0))
        line.add(ttk.Entry(line, textvariable=v[f"l{i}_path"], font=F_INPUT,
                           width=(6 if compact else 12)))
        fbtn = ttk.Button(line, text="찾기", command=lambda i=i: self.pick_logo(i))
        fbtn.configure(width=(5 if compact else 6))
        line.add(fbtn)
        line.add(ttk.Button(line, text="✕", width=2,
                            command=lambda i=i: v[f"l{i}_path"].set("")))
        # 세부(크기·위치) 펼침 단추 — 첫 줄 맨 끝에 (v1.5.2)
        btn = ttk.Button(line, text=("▾" if expanded else "▸"), width=3,
                         command=lambda i=i: self._toggle_logo_detail(i))
        line.add(btn)
        self._logo_toggle[i] = btn
        nums = _flow(b, gap=6)
        nums.grid(row=row + 1, column=0, columnspan=8, sticky="ew", pady=(2, 3))
        items = [("크기%", v[f"l{i}_scale"], 10, 300, 4),
                 ("위치", None, None, None, None),
                 ("가로", v[f"l{i}_x"], -800, 800, 4),
                 ("세로", v[f"l{i}_y"], -800, 800, 4)]
        for text, var, lo, hi, w in items:
            grp = tk.Frame(nums, bg=CARD)
            tk.Label(grp, text=text, bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            if var is None:
                ttk.Combobox(grp, textvariable=v[f"l{i}_pos"], values=list(self.POSITIONS),
                             width=6, state="readonly",
                             font=F_SMALL).pack(side="left", padx=(2, 0))
            else:
                ttk.Spinbox(grp, from_=lo, to=hi, increment=5, width=w, textvariable=var,
                            font=F_SMALL).pack(side="left", padx=(2, 0))
            nums.add(grp)
        self._logo_detail[i] = nums
        if not expanded:
            try:
                nums.grid_remove()
            except Exception:
                pass
        return nums

    def _toggle_logo_detail(self, i):
        """[▸] — 로고 크기·위치·px 보정 줄을 펼치고 접습니다 (v1.4.5)"""
        nums = (getattr(self, "_logo_detail", {}) or {}).get(i)
        btn = (getattr(self, "_logo_toggle", {}) or {}).get(i)
        if nums is None or btn is None:
            return
        if nums.winfo_ismapped():
            nums.grid_remove()
            btn.configure(text="▸")
        else:
            nums.grid()
            btn.configure(text="▾")

    def _build_subtitle_card(self, host=None):
        v = self.v
        b = card(host if host is not None else self, "말자막",
                 ("끄면 자막 없이 · 인식은 그대로" if self._compact
                  else "쇼츠와 같은 음성 인식"), compact=self._compact)
        b.grid_columnconfigure(1, weight=1)
        if self._compact:
            sub_row = tk.Frame(b, bg=CARD)
            sub_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
            uw.BigCheck(sub_row, text="말자막", variable=v["sub"], bg=CARD, fg=TEXT,
                        font=F_BODY).pack(side="left")
            uw.BigCheck(sub_row, text="반응형", variable=v["react"], bg=CARD, fg=TEXT,
                        font=F_BODY).pack(side="left", padx=(12, 0))
        else:
            uw.BigCheck(b, text="말자막 넣기 (끄면 영상엔 자막 없이 · 구간 찾기용 인식은 그대로)",
                        variable=v["sub"],
                        bg=CARD, fg=TEXT, font=F_BODY).grid(row=0, column=0, columnspan=2,
                                                            sticky="w", pady=(0, 2))
            uw.BigCheck(b, text="반응형 (말하는 단어 강조)", variable=v["react"], bg=CARD,
                        fg=TEXT, font=F_BODY).grid(row=1, column=0, columnspan=2, sticky="w",
                                                   pady=(0, 4))
        # 음성 인식 모델 — 고르면 '받아졌는지'를 바로 보여 주고, 없으면 [⬇ 모델 받기] (v1.4.2)
        # v1.5.5 — 그위에 음성 엔진 줄 (Whisper / Cohere 2.0 / Cohere 2.0 Nano)
        erow = _flow(b, gap=6)
        erow.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        erow.add(tk.Label(erow, text="음성 엔진", bg=CARD, fg=TEXT, font=F_BOLD))
        v["engine"].set(cohere_stt.cb_label(self.engine_key(), self._compact))
        self.cb_engine = ttk.Combobox(erow, textvariable=v["engine"], state="readonly",
                                      width=(20 if self._compact else 34), font=F_SMALL,
                                      values=cohere_stt.cb_labels(self._compact))
        erow.add(self.cb_engine)
        self.cb_engine.bind("<<ComboboxSelected>>", lambda _e: self.on_engine())
        self.b_cohere_install = ttk.Button(erow, text="Cohere 환경 설치",
                                           command=self.install_cohere_env)
        self._cohere_btn_row = erow
        mrow = tk.Frame(b, bg=CARD)
        mrow.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        # v1.5.2 — 한 줄로: 모델 [small] [⬇ 모델 받기] (폭이 모자라면 FlowRow 가 아래 줄로)
        btnrow = _flow(mrow, gap=6)
        btnrow.pack(fill="x")
        self._model_btnrow = btnrow
        self.l_model_caption = tk.Label(btnrow, text="모델", bg=CARD, fg=TEXT, font=F_BOLD)
        btnrow.add(self.l_model_caption)
        self.cb_model = ttk.Combobox(btnrow, textvariable=v["model"],
                                     width=(12 if self._compact else 15), font=F_BODY,
                                     values=list(MODEL_CHOICES))
        btnrow.add(self.cb_model)
        self.cb_model.bind("<<ComboboxSelected>>", lambda _e: self.refresh_model_note(save=True))
        self.b_model_dl = ttk.Button(btnrow, text="⬇ 모델 받기",
                                     command=lambda: self.app.start_model_download(
                                         self.v["model"].get().strip(), self))
        btnrow.add(self.b_model_dl)
        self.b_model_cancel = ttk.Button(btnrow, text="취소", width=5,
                                         command=getattr(self.app, "cancel_model_download",
                                                         lambda: None))
        self._model_btnrow_remove = btnrow.remove
        self.b_model_cancel_row = btnrow
        self.l_model_note = tk.Label(b, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                     justify="left", wraplength=400)
        self.l_model_note.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        uw.bind_wrap(self.l_model_note, margin=60, lo=240)
        self._model_cancel_shown = False
        try:
            self.app._model_cancel_btn = self.b_model_cancel   # 앱이 진행 중에 보이고 감춤
        except Exception:
            pass
        self.refresh_model_note()

        # v1.4.5 — 모양·크기·색은 [▸ 자막 모양] 으로 접어 둔다 (3단은 기본 접힘)
        self._style_box = tk.Frame(b, bg=CARD)
        self._style_box.grid(row=5, column=0, columnspan=2, sticky="ew")
        row1 = tk.Frame(self._style_box, bg=CARD)
        row1.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        tk.Label(row1, text="모양", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        cb = ttk.Combobox(row1, textvariable=v["style"], values=list(STYLE_LABELS.values()),
                          width=16, state="readonly", font=F_BODY)
        cb.pack(side="left", padx=(6, 12))
        cb.bind("<<ComboboxSelected>>", lambda _e: self.on_style())

        row2 = tk.Frame(self._style_box, bg=CARD)
        row2.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        tk.Label(row2, text="크기", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row2, from_=24, to=200, increment=4, width=5, textvariable=v["size"],
                    font=F_INPUT).pack(side="left", padx=(3, 10))
        tk.Label(row2, text="아래 여백", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row2, from_=0, to=300, increment=4, width=5, textvariable=v["gap"],
                    font=F_INPUT).pack(side="left", padx=(3, 10))
        tk.Label(row2, text="최대 글자", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row2, from_=8, to=60, width=5, textvariable=v["maxchars"],
                    font=F_INPUT).pack(side="left", padx=(3, 0))

        row3 = tk.Frame(self._style_box, bg=CARD)
        row3.grid(row=2, column=0, columnspan=2, sticky="ew")
        for text, key in (("글자색", "color"), ("박스색", "bar"), ("강조색", "hi")):
            box = tk.Frame(row3, bg=CARD)
            box.pack(side="left", padx=(0, 10))
            ttk.Button(box, text=text, width=6,
                       command=lambda key=key, text=text: ask_color(self, v[key], text)).pack(side="left")
            sw = tk.Label(box, text="  ", bg="#" + (v[key].get() or "FFFFFF"), width=2,
                          relief="solid", bd=1)
            sw.pack(side="left", padx=(4, 0))
            v[key].trace_add("write", lambda *_a, sw=sw, key=key: self._swatch(sw, v[key].get()))

        if self._compact:
            self.b_style = tk.Button(b, text="▸ 자막 모양", command=self._toggle_style_box,
                                     relief="flat", bd=0, highlightthickness=1,
                                     highlightbackground=CARD_LINE, bg="#f2f4f7", fg=TEXT,
                                     activebackground="#e3e7ee", cursor="hand2",
                                     font=F_SMALL, padx=8, pady=2)
        else:
            self.b_style = ttk.Button(b, text="▾ 자막 모양 접기", width=14,
                                      command=self._toggle_style_box)
        self.b_style.grid(row=6, column=0, columnspan=2, sticky="w", pady=(2, 0))
        if self._compact:
            self._style_box.grid_remove()
        self._register("subtitle", b)

    def _toggle_style_box(self):
        """[▸ 자막 모양] — 모양·크기·색 줄을 펼치고 접습니다 (v1.4.5)"""
        box = getattr(self, "_style_box", None)
        btn = getattr(self, "b_style", None)
        if box is None or btn is None:
            return
        if box.winfo_ismapped():
            box.grid_remove()
            btn.configure(text="▸ 자막 모양")
        else:
            box.grid()
            btn.configure(text="▾ 자막 모양 접기")

    def refresh_model_note(self, save=False):
        """지금 어떤 모델이 어느 엔진으로 도는지 + 받아져 있는지 한 줄로 (v1.4.4)"""
        try:
            raw = self.v["model"].get().strip()
            eng_key = self.engine_key()
            if cohere_stt.is_cohere({"음성엔진": eng_key}):         # v1.5.5
                rows = cohere_stt.status_lines({"음성엔진": eng_key}, allow_probe=False)
                if cohere_stt.cached_env() is None:
                    cohere_stt.probe_async(
                        done=lambda: self.app.q.put(("call", self.refresh_model_note)))
                if rows:
                    head, ok, tail = rows
                    self.l_model_note.configure(text=f"{head}\n{tail}",
                                                fg=(GO if ok else HEAD))
                self._show_cohere_ui()
            self.refresh_model_buttons()
            if eng_key != "whisper":
                if save:
                    self.save_engine(save_state=True)
                return
            self._show_whisper_ui()
            accel = getattr(self.app, "_model_accel", lambda: "자동")()
            st = sm.model_state(raw, {"모델": raw, "가속": accel})
            pick = "자동" if raw.lower() in sm.AUTO_WORDS else "직접 선택"
            if self._compact:
                # 좁은 칸(v1.4.9) — 모델과 실제 장치를 짧게 두 줄로 (이유가 있으면 한 줄 더)
                line = f"{st['model']} · {st['engine_label']}\n{st['label']}"
            else:
                # v1.4.9 — 실제 실행 장치(CUDA/MLX/CPU)와 모델을 그대로 보여 줍니다
                device = st["engine_label"]
                if st.get("gpu") and "GPU" in device:
                    device = f"{device} · {st['gpu']}"
                line = (f"지금: {st['model']} · {pick}\n"
                        f"{device} · {st['beam_text']}\n"
                        f"{st['label']}")
            if st.get("reason"):
                line += (f"\n   ↳ {st['reason']}" if not self._compact else f"\n{st['reason']}")
            self.l_model_note.configure(text=line, fg=(GO if st["installed"] else HEAD))
            self.refresh_model_buttons()
            if save:
                try:
                    self.app.save_state()
                    self.app.log(f"  · 모델 상태: {sm.model_status_text(raw)}")
                except Exception:
                    pass
        except Exception:
            pass

    def refresh_model_buttons(self):
        """[⬇ 모델 받기] ↔ [다시 받기], 진행 중이면 [취소] (v1.4.4)"""
        try:
            failed = bool(getattr(self.app, "_model_failed", False))
            self.b_model_dl.configure(text=("⬇ 다시 받기" if failed else "⬇ 모델 받기"))
        except Exception:
            pass
        try:
            busy = bool(getattr(self.app, "_model_dl", None))
            row = getattr(self, "b_model_cancel_row", None)
            if row is not None and hasattr(row, "add"):
                shown = self.b_model_cancel in getattr(row, "_items", [])
                if busy and not shown:
                    row.add(self.b_model_cancel)
                elif (not busy) and shown:
                    row.remove(self.b_model_cancel)
        except Exception:
            pass

    def on_style(self):
        self.app.schedule_preview()
        self.app.sync_style_controls()

    # ---- v1.5.5 음성 엔진 (Whisper / Cohere 2.0 / Cohere 2.0 Nano)
    def engine_key(self):
        try:
            return cohere_stt.key_of(self.v["engine"].get())
        except Exception:
            return "whisper"

    def save_engine(self, save_state=False):
        """고른 엔진을 설정.ini [자막] 에 바로 저장 — 쇼츠 탭과 같은 값 (v1.5.5)"""
        key = self.engine_key()
        try:
            sm.save_speech_engine(key)
        except Exception as e:
            try:
                self.app.log(f"  ※ 설정.ini 에 음성 엔진을 저장하지 못했습니다: {e}")
            except Exception:
                pass
        if save_state:
            try:
                self.app.save_state()
            except Exception:
                pass

    def on_engine(self):
        """음성 엔진 콤보를 바꿨을 때"""
        key = self.engine_key()
        try:
            self.v["engine"].set(cohere_stt.cb_label(key, self._compact))
        except Exception:
            pass
        try:
            self.app.log(f"  · 음성 엔진: {cohere_stt.LABEL.get(key, key)}"
                         + ("" if key == "whisper" else " — 기사 힌트 프롬프트 미지원 · CUDA GPU 권장"))
        except Exception:
            pass
        self.save_engine(save_state=True)
        self.refresh_model_note()
        try:                    # 쇼츠 탭의 콤보도 같은 값으로
            app_engine = getattr(self.app, "v_engine", None)
            if app_engine is not None:
                app_engine.set(cohere_stt.cb_label(key, getattr(self.app, "_engine_narrow", False)))
            self.app.refresh_model_note()
        except Exception:
            pass

    def sync_engine(self, label):
        """쇼츠 탭에서 엔진을 바꿨을 때 이 탭도 따라 바꿉니다 (v1.5.5)"""
        try:
            self.v["engine"].set(cohere_stt.cb_label(cohere_stt.key_of(label), self._compact))
            self.refresh_model_note()
        except Exception:
            pass

    def _show_cohere_ui(self):
        """Cohere — Whisper 모델 칸·[모델 받기]는 잠그고 [Cohere 환경 설치] 보임 (v1.5.5)"""
        try:
            self.cb_model.configure(state="disabled")
        except Exception:
            pass
        try:
            self.l_model_caption.configure(text="모델 (Whisper 전용)")
        except Exception:
            pass
        try:
            row = getattr(self, "_model_btnrow", None)
            if row is not None and hasattr(row, "remove") and \
                    self.b_model_dl in getattr(row, "_items", [self.b_model_dl]):
                row.remove(self.b_model_dl)
        except Exception:
            pass
        try:
            row = getattr(self, "_cohere_btn_row", None)
            if row is not None and hasattr(row, "add"):
                if self.b_cohere_install not in getattr(row, "_items", [self.b_cohere_install]):
                    row.add(self.b_cohere_install)
        except Exception:
            pass

    def _show_whisper_ui(self):
        """Whisper — 잠갔던 모델 칸·[⬇ 모델 받기]를 되살립니다 (v1.5.5)"""
        try:
            self.cb_model.configure(state="normal")
        except Exception:
            pass
        try:
            self.l_model_caption.configure(text="모델")
        except Exception:
            pass
        try:
            row = getattr(self, "_model_btnrow", None)
            if row is not None and hasattr(row, "add"):
                if self.b_model_dl not in getattr(row, "_items", [self.b_model_dl]):
                    row.add(self.b_model_dl)
        except Exception:
            pass
        try:
            row = getattr(self, "_cohere_btn_row", None)
            if row is not None and hasattr(row, "remove"):
                if self.b_cohere_install in getattr(row, "_items", []):
                    row.remove(self.b_cohere_install)
        except Exception:
            pass

    def install_cohere_env(self):
        """[Cohere 환경 설치] — torch·transformers(main)·torchaudio 를 venv 에 (v1.5.5)"""
        app = self.app
        if getattr(app, "_cohere_install", None) is not None:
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
        app._cohere_install = {"stop": threading.Event()}
        try:
            self.b_cohere_install.configure(text="설치 중… (진행 기록)")
        except Exception:
            pass
        app.log(f"━━ Cohere 환경 설치 시작 — {vd}")

        def done(res):
            def ui():
                app._cohere_install = None
                try:
                    self.b_cohere_install.configure(text="Cohere 환경 설치")
                except Exception:
                    pass
                if res.get("ok"):
                    app.log("✔ Cohere 환경 준비 완료 — " + cohere_stt.describe({"음성엔진": self.engine_key()}))
                else:
                    app.log(f"✖ Cohere 환경 설치 실패: {res.get('error') or ''}")
                self.refresh_model_note()
            try:
                app.q.put(("call", ui))
            except Exception:
                pass
        cohere_stt.install_async(say=app.log, done=done,
                                 should_stop=app._cohere_install["stop"].is_set)

    def pick_sub_font(self):
        self.app.pick_font(self.v_sfont, "자막")

    # ---- 5) 구간별 제목·썸네일 — 라벨 '제목' + 큰 썸네일 미리보기 (v1.4.1)
    def _build_seg_upload_card(self, parent=None):
        host = parent if parent is not None else self
        b = card(host, "구간별 제목 · 썸네일", "비우면 공통 값", compact=self._compact,
                 action=(("🧹 비우기" if self._compact else "🧹 제목·썸네일 비우기"),
                         self.clear_seg_titles),
                 toggle=(("▸ 펼치기" if self._compact else "▾ 접기"), self._toggle_segup))
        self._register("segup", b)
        b.grid_columnconfigure(0, weight=1)
        self._segup_box = tk.Frame(b, bg=CARD)
        self._segup_box.grid(row=0, column=0, sticky="ew")
        bd = self._segup_box
        self.seg_thumb_label = {}
        self._segup_host = bd
        self._segup_cols = 1 if self._compact else 2
        for c in range(self._segup_cols):
            bd.grid_columnconfigure(c, weight=1, uniform="segup")
        old_w, old_h = self.THUMB_W, self.THUMB_H
        if self._compact:
            self.THUMB_W, self.THUMB_H = 64, 36
        for i in range(1, self.nseg + 1):
            self._build_seg_upload_rows(i)
        self.refresh_seg_thumbs()
        self.l_thumb = tk.Label(bd, text=self._thumb_text(), bg=CARD, fg=MUTED, font=F_SMALL,
                                anchor="w", justify="left")
        self.l_thumb.grid(row=(NSEG + self._segup_cols - 1) // self._segup_cols + 1, column=0,
                          columnspan=self._segup_cols, sticky="ew", pady=(2, 0))
        self.THUMB_W, self.THUMB_H = old_w, old_h
        # v1.4.5 — 3단은 기본 접힘 (머리 단추로 펼침)
        self.b_segup = getattr(b, "_toggle_btn", None)
        if self._compact:
            self._segup_box.grid_remove()

    def clear_seg_titles(self):
        """[🧹 제목·썸네일 비우기] — 모든 구간의 유튜브 제목·썸네일 지정값을 한 번에 지움 (v2.1.0)

        사용자 요청: 제목·썸네일 영역 위에 목록을 한 번에 지우는 단추.
        기사·시작·끝 같은 다른 값은 건드리지 않습니다.
        """
        n = 0
        for i in range(1, NSEG_MAX + 1):
            if self.v.get(f"yt{i}_title") is None or self.v.get(f"yt{i}_thumb") is None:
                continue
            if (self.v[f"yt{i}_title"].get() or "").strip() or \
                    (self.v[f"yt{i}_thumb"].get() or "").strip():
                n += 1
        if not n:
            try:
                self.app.log("  · 비울 구간별 제목·썸네일이 없습니다.")
            except Exception:
                pass
            return
        try:
            if not messagebox.askyesno(
                    "제목·썸네일 비우기",
                    f"구간별 유튜브 제목·썸네일 지정값 {n}개를 모두 비웁니다.\n"
                    "기사·시작·끝은 그대로 둡니다.\n\n계속할까요?", parent=self):
                return
        except Exception:
            pass
        for i in range(1, NSEG_MAX + 1):
            for key in (f"yt{i}_title", f"yt{i}_thumb"):
                try:
                    if self.v.get(key) is not None:
                        self.v[key].set("")
                except Exception:
                    pass
        try:
            self.refresh_seg_thumbs()
        except Exception:
            pass
        try:
            self.app.log(f"  · 구간별 제목·썸네일 {n}개를 비웠습니다.")
            self.seg_hint.set(f"구간별 제목·썸네일 {n}개를 비웠습니다.")
        except Exception:
            pass

    def _toggle_segup(self):
        """[▸ 펼치기] — 구간별 제목·썸네일 줄을 펼치고 접습니다 (v1.4.5)"""
        box = getattr(self, "_segup_box", None)
        btn = getattr(self, "b_segup", None)
        if box is None:
            return
        if box.winfo_ismapped():
            box.grid_remove()
            text = "▸ 펼치기"
        else:
            box.grid()
            text = "▾ 접기"
        if btn is not None:
            try:
                btn.configure(text=text)
            except Exception:
                pass

    def _build_seg_upload_rows(self, i):
        b = self._segup_host
        v = self.v
        cols = self._segup_cols
        if self._compact:
            # 한 줄 — [구간 i] [썸네일] [제목 ........................] [🖼][✨][✕]
            row = tk.Frame(b, bg=CARD)
            row.grid(row=i - 1, column=0, sticky="ew", pady=(0, 3))
            row.grid_columnconfigure(2, weight=1)
            tk.Label(row, text=f"구간 {i}", bg=CARD, fg=HEAD, font=F_SMALL, width=5,
                     anchor="w").grid(row=0, column=0, sticky="w")
            box = tk.Frame(row, bg="#0f1115", width=self.THUMB_W + 2, height=self.THUMB_H + 2,
                           highlightbackground=CARD_LINE, highlightthickness=1)
            box.grid(row=0, column=1, padx=(0, 5))
            box.pack_propagate(False)
            lb = tk.Label(box, bg="#0f1115", fg="#8b96a3", font=(FONT_NAME, 8),
                          text="없음", justify="center")
            lb.pack(fill="both", expand=True)
            self.seg_thumb_label[i] = lb
            ttk.Entry(row, textvariable=v[f"yt{i}_title"], font=F_SMALL).grid(
                row=0, column=2, sticky="ew", padx=(0, 4))
            ttk.Button(row, text="🖼", width=3,
                       command=lambda i=i: self.pick_seg_thumb(i)).grid(row=0, column=3)
            ttk.Button(row, text="✨", width=3,
                       command=lambda i=i: self.auto_seg_thumb(i)).grid(row=0, column=4,
                                                                       padx=(2, 0))
            ttk.Button(row, text="✕", width=3,
                       command=lambda i=i: self.clear_seg_thumb(i)).grid(row=0, column=5,
                                                                        padx=(2, 0))
            v[f"yt{i}_thumb"].trace_add("write", lambda *_a: self.refresh_seg_thumbs())
            return
        r, c = divmod(i - 1, cols)
        cell = tk.Frame(b, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1,
                        padx=10, pady=7)
        cell.grid(row=r, column=c, sticky="nsew", padx=(0, 8), pady=(0, 8))
        try:
            cell.grid_columnconfigure(0, weight=1)
        except Exception:
            pass
        tk.Label(cell, text=f"구간 {i}", bg=CARD, fg=HEAD, font=F_BOLD, anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="ew")
        tr = tk.Frame(cell, bg=CARD)
        tr.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 4))
        tk.Label(tr, text="제목", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Entry(tr, textvariable=v[f"yt{i}_title"], font=F_INPUT).pack(
            side="left", fill="x", expand=True, padx=(6, 0))
        box = tk.Frame(cell, bg="#0f1115", width=self.THUMB_W + 2, height=self.THUMB_H + 2,
                       highlightbackground=CARD_LINE, highlightthickness=1)
        box.grid(row=2, column=0, sticky="w")
        try:
            box.pack_propagate(False)
        except Exception:
            pass
        lb = tk.Label(box, bg="#0f1115", fg="#8b96a3", font=F_SMALL, text="썸네일 없음",
                      justify="center")
        lb.pack(fill="both", expand=True)
        self.seg_thumb_label[i] = lb
        side = tk.Frame(cell, bg=CARD)
        side.grid(row=2, column=1, sticky="nw", padx=(8, 0))
        ttk.Button(side, text="🖼 선택", width=8,
                   command=lambda i=i: self.pick_seg_thumb(i)).pack(anchor="w")
        ttk.Button(side, text="✨ 자동", width=8,
                   command=lambda i=i: self.auto_seg_thumb(i)).pack(anchor="w", pady=(3, 0))
        ttk.Button(side, text="✕ 지우기", width=8,
                   command=lambda i=i: self.clear_seg_thumb(i)).pack(anchor="w", pady=(3, 0))
        v[f"yt{i}_thumb"].trace_add("write", lambda *_a: self.refresh_seg_thumbs())

    THUMB_W, THUMB_H = 150, 84

    def _thumb_photo(self, path):
        """썸네일 그림 — 칸 비율에 맞춰 **찌그러지지 않게** 줄입니다 (v1.4.9)

        세로 그림(9:16)은 칸 높이에 맞춰 세로로 길게, 가로 그림(16:9)은 가로로 넓게
        보여 주고, 칸 크기도 그림에 맞춰 바꿉니다(검은 여백이 남지 않게).
        """
        try:
            from PIL import Image, ImageTk
            im = Image.open(path).convert("RGB")
            size = tm.fit_size(im.width, im.height, self.THUMB_W, self.THUMB_H)
            self._thumb_fit = size
            return ImageTk.PhotoImage(im.resize(size, Image.LANCZOS))
        except Exception:
            return None

    def _thumb_box_size(self, lb, size):
        """썸네일 칸 크기를 그림 비율에 맞춤 — 남는 검은 여백 없이 (v1.4.9)"""
        try:
            box = lb.master
            if not size:
                return
            w, h = int(size[0]) + 2, int(size[1]) + 2
            box.configure(width=w, height=h)
        except Exception:
            pass

    def auto_seg_thumb(self, i):
        """구간 i 의 첫 화면으로 썸네일을 지금 만들어 바로 보여 줍니다"""
        video = self.video_path()
        if video is None:
            messagebox.showwarning("썸네일", "먼저 원본 영상을 고르세요.")
            return
        try:
            txt = self.v[f"s{i}_start"].get().strip()
            start = lm.parse_timecode(txt) if txt else 0.0
        except ValueError:
            start = 0.0
        title = (self.v.get(f"yt{i}_title").get() or self.v.get(f"art{i}").get() or "").strip()
        out_dir = Path(self.v["out"].get().strip() or sm.완성) / "썸네일"
        self.app.log(f"  · 구간 {i} 썸네일을 만드는 중…")

        def work():
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
                out = out_dir / f"{Path(video).stem}_구간{i}_썸네일.jpg"
                frame = out_dir / f".구간{i}_frame.png"
                # v1.4.9 — 프레임은 **원본 비율 그대로** 뽑고(찌그러짐 없이),
                #   썸네일(16:9)에는 잘라 내지 않고 전체를 넣습니다.
                size = None
                try:
                    vsize = sm.probe_size(getattr(self.app, "ffprobe", None), str(video))
                except Exception:
                    vsize = None
                if vsize and vsize[0] > 0 and vsize[1] > 0:
                    k = min(1280 / vsize[0], 720 / vsize[1])
                    size = (max(2, int(round(vsize[0] * k))), max(2, int(round(vsize[1] * k))))
                lm.extract_frame(self.app.ffmpeg, video, start, frame, size=size)
                tm.news_thumb_from_frame(frame, title, out, fit="contain")
                try:
                    frame.unlink()
                except OSError:
                    pass
                self.app.q.put(("call", lambda: self._seg_thumb_made(i, out)))
            except Exception as e:
                self.app.q.put(f"  ※ 구간 {i} 썸네일을 만들지 못했습니다: {e}")

        threading.Thread(target=work, daemon=True).start()

    def _seg_thumb_made(self, i, path):
        self.v[f"yt{i}_thumb"].set(str(path))
        self.refresh_seg_thumbs()
        self.app.log(f"  · 구간 {i} 썸네일: {Path(path).name}")

    # ---- 6) 출력
    def _build_output_card(self, parent=None):
        host = parent if parent is not None else self
        b = card(host, "출력", "완성 폴더에 MP4", compact=self._compact,
                 toggle=(("▸ 설정" if self._compact else "▾ 접기"), self._toggle_out))
        self._register("output", b)
        b.grid_columnconfigure(1, weight=1)
        row = tk.Frame(b, bg=CARD)
        self._out_box = row
        row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=2)
        ttk.Combobox(row, textvariable=self.v["size_out"], values=list(lm.SIZES), width=11,
                     state="readonly", font=F_BODY).pack(side="left")
        tk.Label(row, text="해상도", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left", padx=(6, 12))
        # v2.1.5 — [찾기] 단추를 먼저 붙여 좁은 칸에서도 글자가 잘리지 않게
        ttk.Button(row, text="찾기", command=self.pick_out,
                   cursor="hand2").pack(side="right", padx=(6, 0))
        ttk.Entry(row, textvariable=self.v["out"], font=F_INPUT).pack(side="left", fill="x",
                                                                     expand=True)
        _st = tk.Label(b, textvariable=self.status, bg=CARD, fg=MUTED, font=F_SMALL,
                       anchor="w", justify="left")
        _st.grid(row=1, column=0, columnspan=2, sticky="ew",
                 pady=((2, 0) if self._compact else (6, 0)))
        try:      # v2.1.5 — 폭이 모자라면 줄을 바꿔 끝 글자가 잘리지 않게
            uw.bind_wrap(_st, margin=40, lo=200)
        except Exception:
            pass
        self._build_drive_line(b, row=2)
        self.b_out = getattr(b, "_toggle_btn", None)
        if self._compact:
            self._out_box.grid_remove()

    def _build_drive_line(self, parent, row=2):
        """[☐ 제작 완료 후 구글 드라이브로 자동 복사] 폴더 [ ] [구글 드라이브 연결] (v2.0.0)

        폴더 칸에는 **이름**(없으면 만들어 줌) 또는 드라이브에서 복사한 **폴더 주소/ID**를 넣습니다.
        """
        line = tk.Frame(parent, bg=CARD)
        line.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        head = _flow(line, gap=6)
        head.pack(fill="x")
        self.cb_drive = uw.BigCheck(head, text="제작 완료 후 구글 드라이브로 자동 복사",
                                    variable=self.v["드라이브복사"], bg=CARD, fg=TEXT,
                                    font=F_SMALL, pady=1)
        head.add(self.cb_drive)
        row2 = _flow(line, gap=6)
        row2.pack(fill="x", pady=(2, 0))
        row2.add(tk.Label(row2, text="폴더", bg=CARD, fg=MUTED, font=F_SMALL))
        self.e_drive = ttk.Entry(row2, textvariable=self.v["드라이브폴더"], font=F_SMALL, width=22)
        row2.add(self.e_drive)
        self.b_drive = ttk.Button(row2, text="구글 드라이브 연결", command=self.connect_drive)
        row2.add(self.b_drive)
        row2.add(ttk.Button(row2, text="↻", width=3, command=self.refresh_drive_note))
        self.l_drive = tk.Label(line, textvariable=self.drive_text, bg=CARD, fg=MUTED,
                                font=F_SMALL, anchor="w", justify="left")
        self.l_drive.pack(fill="x", pady=(2, 0))
        try:
            uw.bind_wrap(self.l_drive, margin=40, lo=200)
        except Exception:
            pass
        for key in ("드라이브복사", "드라이브폴더"):
            try:
                self.v[key].trace_add("write", lambda *_a: self._on_drive_option_change())
            except Exception:
                pass
        self.refresh_drive_note()

    def _toggle_out(self):
        """[▸ 설정] — 출력 해상도·폴더 줄을 펼치고 접습니다 (v1.4.5)"""
        box = getattr(self, "_out_box", None)
        if box is None:
            return
        if box.winfo_ismapped():
            box.grid_remove()
        else:
            box.grid()

    def _swatch(self, sw, value):
        try:
            sw.configure(bg="#" + (value.strip().lstrip("#") or "FFFFFF"))
        except Exception:
            pass

    def _thumb_text(self):
        p = getattr(self.app, "thumb_file", "")
        return f"유튜브 썸네일: {Path(p).name if p else '없음 — [썸네일 제작] 탭에서 [유튜브 썸네일로 지정]'}"

    def refresh_thumb(self):
        try:
            self.l_thumb.configure(text=self._thumb_text())
        except Exception:
            pass

    # ------------------------------------------------------------ 구간별 썸네일 (v1.2.3)
    def pick_seg_thumb(self, i):
        """구간 i 의 유튜브 썸네일 고르기"""
        p = filedialog.askopenfilename(
            title=f"구간 {i} 썸네일 고르기",
            filetypes=[("이미지", " ".join("*" + e for e in sm.IMAGE_EXT))])
        if p:
            self.v[f"yt{i}_thumb"].set(p)
            self.refresh_seg_thumbs()

    def clear_seg_thumb(self, i):
        self.v[f"yt{i}_thumb"].set("")
        self.refresh_seg_thumbs()

    def refresh_seg_thumbs(self):
        """구간별 썸네일 — 고른(또는 자동으로 만든) 그림을 칸 안에 바로 보여 줍니다"""
        photos = getattr(self, "_thumb_photos", None)
        if photos is None:
            photos = self._thumb_photos = {}
        for i, lb in list(getattr(self, "seg_thumb_label", {}).items()):
            var = self.v.get(f"yt{i}_thumb")
            p = (var.get() if var is not None else "").strip()
            ok = bool(p) and Path(p).is_file()
            if ok:
                self._thumb_fit = None
                ph = self._thumb_photo(p)
                if ph is not None:
                    photos[i] = ph
                    lb.configure(image=ph, text="", fg=ACCENT)
                    self._thumb_box_size(lb, self._thumb_fit)
                else:
                    lb.configure(image="", text=f"썸네일\n{Path(p).name}", fg=ACCENT)
            else:
                photos.pop(i, None)
                if p:
                    lb.configure(image="", text=f"파일 없음\n{Path(p).name}", fg=MUTED)
                else:
                    lb.configure(image="", text="썸네일 없음\n(올릴 때 자동)", fg="#8b96a3")

    def _watch(self):
        for key, var in self.v.items():
            if key in ("url", "desc", "tags", "privacy", "out", "model"):
                continue                # 미리보기와 무관한 칸 (v1.2.2 · v1.3.0)
            if key.startswith("yt") or key.startswith("art"):   # 올리기·기사 값 — 미리보기와 무관
                continue
            var.trace_add("write", lambda *_a: self.app.schedule_preview())
    # ------------------------------------------------------------ 값
    def pick_video(self):
        p = filedialog.askopenfilename(title="가로 영상 고르기", filetypes=[
            ("동영상", " ".join("*" + e for e in sorted(sm.VIDEO_EXT))), ("모든 파일", "*.*")])
        if p:
            self.v["video"].set(p)
            self.on_video_changed()

    def pick_logo(self, i):
        p = filedialog.askopenfilename(title=f"로고 {i} 고르기",
                                       filetypes=[("이미지", " ".join("*" + e for e in sm.IMAGE_EXT))])
        if p:
            self.v[f"l{i}_path"].set(p)
            self.v[f"l{i}_on"].set(True)

    # ------------------------------------------------------------ 유튜브 링크 받기 (v1.2.2)
    def download_youtube(self):
        """[⬇️ 유튜브 받기] — 받은 영상을 이 탭의 '원본 영상'으로 바로 잡습니다"""
        url = self.v["url"].get().strip()
        if not url:
            messagebox.showinfo("16:9 가로 영상", "유튜브 주소를 먼저 붙여넣어 주세요.\n"
                                            "예) https://youtu.be/abcd1234",
                                parent=top_window(self))
            return
        self.app.begin_youtube(url, target="land")

    def set_download_state(self, text, busy=None, error=False):
        """받는 중 진행 문구 — 단추를 잠그고 상태 줄에 보여 줌"""
        try:
            self.dl_text.set(text)
            self.status.set(text)
            self.l_dl.configure(fg=("#c62828" if error else ACCENT))
        except Exception:
            pass
        if busy is not None:
            try:
                self.b_ytdl.configure(state=("disabled" if busy else "normal"))
            except Exception:
                pass

    def take_downloaded(self, path, title=""):
        """받은 영상을 원본 영상으로 잡고 미리보기·길이까지 갱신"""
        self.v["video"].set(str(path))
        self.dl_text.set(f"✔ 받음 — {Path(path).name}")
        self.status.set("유튜브 영상 준비 완료 — 구간을 정하고 [16:9 제작 시작]을 누르세요.")
        self.on_video_changed()
        if title:
            self.seg_hint.set(f"받은 영상: {title[:80]}")
        try:
            self.app.log(f"  · 16:9 원본 영상으로 잡음: {Path(path).name}")
        except Exception:
            pass

    def pick_out(self):
        p = filedialog.askdirectory(title="저장 폴더")
        if p:
            self.v["out"].set(p)

    def reset_range(self):
        for i in self._seg_ids():
            self.v[f"s{i}_on"].set(i == 1)
            self.v[f"s{i}_start"].set("")
            self.v[f"s{i}_end"].set("")
        self.pv_row.set(1)
        self.found_text.set("")
        self._found = []
        self._found_i = 0
        self._scrub_t = 0.0
        self._refresh_found_button()
        self._update_seg_labels()

    def clear_segments(self):
        for i in self._seg_ids():
            self.v[f"s{i}_on"].set(False)
            self.v[f"s{i}_start"].set("")
            self.v[f"s{i}_end"].set("")
            if f"s{i}_len" in self.v:
                self.v[f"s{i}_len"].set("")
        self.found_text.set("")
        self._found = []
        self._found_i = 0
        self._scrub_t = None
        self._refresh_found_button()
        self._update_seg_labels()

    def segment_settings(self):
        """화면의 구간 칸 → 설정 모양 dict (파일을 읽지 않아 빠름)

        v2.0.4 — 화면에 없는 9~20번 키도 False/빈 값으로 채웁니다.
        (예전에는 구간이 8개뿐이면 `구간9사용` 키가 없어 KeyError: '구간9사용' 이 났습니다)
        """
        S = {}
        ids = set(self._seg_ids())
        for i in range(1, NSEG_MAX + 1):
            if i in ids:
                S[f"구간{i}사용"] = bool(self.v[f"s{i}_on"].get())
                S[f"구간{i}시작"] = self.v[f"s{i}_start"].get().strip()
                S[f"구간{i}끝"] = self.v[f"s{i}_end"].get().strip()
            else:
                S.setdefault(f"구간{i}사용", False)
                S.setdefault(f"구간{i}시작", "")
                S.setdefault(f"구간{i}끝", "")
        return S

    def segments(self, total=None):
        """켜 둔 구간 [(번호, 시작초, 끝초)] — 잘못 적은 값은 ValueError"""
        return lm.enabled_segments(self.segment_settings(), total)

    def _seg_ids(self):
        """지금 값이 있는 구간 번호 — 화면(기본 4·최대 20)과 검사용 껍데기(1~5) 모두"""
        have = sorted(int(m.group(1)) for m in
                      (re.fullmatch(r"s(\d+)_on", str(k)) for k in list(self.v)) if m)
        return have or list(range(1, lm.SEGMENTS + 1))

    def _seg_text(self, i):
        s = self.v[f"s{i}_start"].get().strip()
        e = self.v[f"s{i}_end"].get().strip()
        if not s and not e:
            return "—"
        try:
            a = lm.parse_timecode(s)
            b = lm.parse_timecode(e) if e else 0.0
        except ValueError:
            return "⚠ 형식 확인"
        if b and b <= a:
            return "⚠ 끝<시작"
        if not b:
            return "끝까지"
        dur = b - a
        return f"{int(dur // 60)}분 {int(round(dur % 60))}초" if dur >= 60 else f"{dur:.0f}초"

    def _update_seg_labels(self):
        for i, lb in getattr(self, "seg_labels", {}).items():
            try:
                text = self._seg_text(i)
                # v1.3.2 — 길이 칸이 생겼으니 라벨은 경고(⚠)만 보여 줍니다
                lb.configure(text=(text if str(text).startswith("⚠") else ""))
            except Exception:
                pass
        try:
            n = len(self.segments())
        except ValueError as e:
            self.seg_hint.set(f"⚠ {e}")
            self.refresh_clock_text()
            return
        if n == 0:
            self.seg_hint.set("켜진 구간이 없습니다 — 구간을 하나 이상 켜고 시작·끝을 적으세요.")
        elif n == 1:
            self.seg_hint.set("구간 1개 — 파일 하나로 만들어집니다.")
        else:
            self.seg_hint.set(f"켜진 구간 {n}개 — 파일이 {n}개(_구간1.mp4 …) 만들어집니다.")
        self.refresh_clock_text()

    # ------------------------------------------------------------ 미리보기 시점 탐색 (v1.3.0)
    def video_total(self):
        """원본 영상 길이(초) — 영상마다 한 번만 ffprobe"""
        p = self.video_path()
        if p is None:
            return 0.0
        key = str(p)
        if isinstance(getattr(self, "_total", None), tuple) and self._total[0] == key:
            return float(self._total[1] or 0.0)
        total = 0.0
        try:
            if getattr(self.app, "ffprobe", None):
                total = sm.video_duration(self.app.ffprobe, p) or 0.0
        except Exception:
            total = 0.0
        self._total = (key, float(total))
        return float(total)

    def basis_key(self, i=None, which=None):
        i = self._basis[0] if i is None else i
        which = self._basis[1] if which is None else which
        return f"s{int(i)}_{'start' if which == '시작' else 'end'}"

    def basis_value(self, i=None, which=None):
        """활성 칸의 시각 — '끝'이 비어 있으면 영상 끝(전체)으로 봅니다"""
        which = self._basis[1] if which is None else which
        var = self.v.get(self.basis_key(i, which))
        text = var.get().strip() if var is not None else ""
        if not text:
            return self.video_total() if which == "끝" else 0.0
        try:
            return lm.clamp_clock(lm.parse_timecode(text), self.video_total())
        except ValueError:
            return None

    def current_clock(self):
        """지금 미리보기 시각(초)"""
        if getattr(self, "_scrub_t", None) is not None:
            return float(self._scrub_t)
        try:
            return lm.clamp_clock(self.preview_start(), self.video_total())
        except Exception:
            return 0.0

    def refresh_clock_text(self):
        clock = getattr(self, "pv_clock", None)
        if clock is None:
            return
        t = self.current_clock()
        try:
            clock.set(lm.fmt_preview_clock(t))
            self.pv_basis_text.set(lm.basis_label(*self._basis, t))
        except Exception:
            pass

    def set_basis(self, i, which, move=True):
        """'구간 N 시작/끝' 칸을 미리보기 기준으로 — 칸을 누르면 그 시각으로 이동"""
        try:
            i = max(1, min(NSEG, int(i)))
        except (TypeError, ValueError):
            i = 1
        which = "끝" if str(which).strip() == "끝" else "시작"
        self._basis = (i, which)
        self._refresh_basis_buttons()
        if not move:
            self.refresh_clock_text()
            return
        t = self.basis_value(i, which)
        if t is None:
            self.refresh_clock_text()
            return
        self.set_scrub(t)

    def set_scrub(self, t, apply_to_field=False, schedule=True):
        """미리보기 시각을 t 로 — 라벨·프레임·(원하면) 활성 칸 값을 함께 갱신"""
        total = self.video_total()
        t = lm.clamp_clock(t, total)
        self._scrub_t = t
        if apply_to_field:
            self.write_basis(t)
        self.refresh_clock_text()
        if schedule:
            try:
                self.app.schedule_preview()
            except Exception:
                pass
            self._schedule_scrub()

    def write_basis(self, t=None):
        """지금 미리보기 시각을 활성 칸(구간 N 시작/끝)에 적기"""
        if t is None:
            t = self.current_clock()
        var = self.v.get(self.basis_key())
        if var is None:
            return
        self._writing_time = True
        try:
            var.set(lm.fmt_clock_fine(lm.clamp_clock(t, self.video_total())))
        finally:
            self._writing_time = False
        # v1.3.2 — 칸에 적으면 길이 칸도 함께 (창 없이 쓰는 검사·이벤트 순서 차이 대비)
        self._update_len_from_range(self._basis[0])

    def _time_typed(self, i, which):
        """칸에 시각을 적으면 그 칸이 기준이 되어 미리보기가 따라감"""
        if getattr(self, "_writing_time", False) or (i, which) != self._basis:
            return
        var = self.v.get(self.basis_key(i, which))
        text = var.get().strip() if var is not None else ""
        if not text:
            return
        try:
            t = lm.parse_timecode(text)
        except ValueError:
            return                      # 아직 치는 중 — 다음 글자에서 다시
        self.set_scrub(t)

    # ------------------------------------------------------------ 기사 원고 (v1.4.0)
    def articles(self):
        """넣어 둔 기사 [(구간번호, 글)] — 빈 칸은 뺌"""
        out = []
        for i in self._seg_ids():
            text = (self._articles.get(i) or "").strip()
            if text:
                out.append((i, text))
        return out

    def set_article(self, i, text, quiet=False, auto=False):
        """구간 i 의 기사 — 첫 줄은 그 구간 유튜브 제목이 비었을 때 자동으로 채웁니다

        v2.3.0 — `auto=True` 는 받아쓴 내용으로 자동 채운 기사 (다음 녹화 때 지웁니다)
        """
        text = str(text or "").strip()
        self._articles[i] = text
        try:
            if auto and text:
                self._articles_auto.add(int(i))
            else:
                self._articles_auto.discard(int(i))
        except Exception:
            pass
        self.v[f"art{i}"].set(art.article_title(text) if text else "")
        self._paint_article_button(i)
        key = f"yt{i}_title"
        if text and key in self.v and not self.v[key].get().strip():
            self.v[key].set(art.article_title(text))
        self.refresh_article_note()
        if text and not quiet:
            self.app.log(f"  · 구간 {i} 기사: {art.article_title(text)[:40]} ({len(text)}자)")

    def clear_auto_articles(self):
        """기사 없이 자동으로 채운 기사·제목·설명을 지웁니다 — 새 녹화 파일이 들어왔을 때 (v2.3.0)

        사용자가 직접 적거나 고친 기사·제목·설명(auto=False · 값이 바뀐 것)은 지우지 않습니다.
        v2.3.1 — 자동으로 넢은 제목·설명은 «그 값 그대로일 때만» 지웁니다.
        """
        for i in list(getattr(self, "_articles_auto", set()) or []):
            self.set_article(i, "", quiet=True)
            if i in (getattr(self, "_seg_desc_auto", {}) or {}):
                self._seg_desc.pop(i, None)
                self._seg_desc_auto.pop(i, None)
            else:
                try:
                    self._seg_desc.pop(i, None)
                except Exception:
                    pass
        self._articles_auto = set()
        self._articles_auto_for = ""
        for no in list(getattr(self, "_auto_titles", set()) or []):
            try:
                key = f"yt{no}_title"
                if key in self.v:
                    cur = str(self.v[key].get() or "").strip()
                    prev = (getattr(self, "_auto_title_values", {}) or {}).get(int(no))
                    if prev is None or cur == prev:
                        self.v[key].set("")
                    # 값이 바뀌었으면 사용자가 고친 제목 — 남깁니다
            except Exception:
                pass
        self._auto_titles = set()
        self._auto_title_values = {}
        for no in list(getattr(self, "_seg_desc_auto", {}) or {}):
            prev = (getattr(self, "_seg_desc_auto", {}) or {}).get(no)
            cur = (getattr(self, "_seg_desc", {}) or {}).get(no)
            if cur is None or cur == prev:
                try:
                    self._seg_desc.pop(no, None)
                except Exception:
                    pass
        self._seg_desc_auto = {}

    def clear_article(self, i):
        self.set_article(i, "", quiet=True)

    def load_article_file(self, i):
        """구간 i 의 기사 .txt 고르기"""
        path = filedialog.askopenfilename(
            title=f"구간 {i} 기사 원고 (.txt)", filetypes=[("텍스트", "*.txt *.md"), ("모든 파일", "*.*")])
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace").strip()
        except Exception as e:
            messagebox.showwarning("기사 원고", f"파일을 읽지 못했습니다:\n{e}")
            return
        if not text:
            messagebox.showwarning("기사 원고", "빈 파일입니다.")
            return
        self.set_article(i, text)
        self.app.save_state()

    def open_newsdesk(self):
        """[📰 뉴스데스크 불러오기] — 큐시트의 리포트를 구간으로 한 번에 (v2.1.0)"""
        NewsDeskDialog(self)

    def open_model_settings(self):
        """[⚙ 모델 · 세부 설정] — 모델 상태·바로 받기·세부 값 (v2.1.5)"""
        ModelSettingsDialog(self)

    def open_face_extract(self):
        """[🎞 영상에서 얼굴 뽑기] — 수어 자리는 가리고 큰 얼굴만 골라 등록 (v2.1.5)"""
        ExtractDialog(self, kind="얼굴")

    def open_end_extract(self):
        """[🎞 영상에서 끝 화면 뽑기] — 마지막 2분·장면 전환 직후에서 골라 등록 (v2.1.5)"""
        ExtractDialog(self, kind="끝화면")

    def apply_newsdesk(self, items, info=None, offset=0.0):
        """뉴스데스크 항목들 → 구간 수·기사 본문·유튜브 제목을 한 번에

        · 비어 있던 칸을 먼저 모두 비우고(남은 지난 큐시트 값 삭제) 채웁니다.
        · 시작·끝 시각은 지우지 않고 그대로 둡니다 — [🔍 구간 찾기]가 다시 채웁니다.
        · v2.1.5 — 항목의 누적·소요를 `_cue_windows` 에 기억해 두고, 찾을 때
          그 예상 시간대만 보게 합니다(전체 훑기보다 훨씬 빠르고 정확).
        """
        import newsdesk_sync as nd
        items = list(items or [])[:NSEG_MAX]
        if not items:
            return 0
        self.ensure_seg_rows(len(items), force=True)
        for i in range(1, NSEG_MAX + 1):
            try:
                self.v[f"yt{i}_title"].set("")
                self.v[f"yt{i}_thumb"].set("")
                self.v[f"s{i}_on"].set(False)
                self._articles[i] = ""
                self.v[f"art{i}"].set("")
            except Exception:
                pass
        filled = 0
        for k, it in enumerate(items, 1):
            try:
                self.v[f"s{k}_on"].set(True)
                self.v[f"yt{k}_title"].set(str(it.get("제목") or "")[:100])
                self.set_article(k, nd.item_article_text(it), quiet=True)
                self._paint_article_button(k)
                filled += 1
            except Exception:
                continue
        try:
            self.refresh_article_note()
            self.refresh_seg_thumbs()
            self._update_seg_labels()
            self.seg_hint.set(nd.summary_line(items, info))
        except Exception:
            pass
        try:
            # v2.1.5 — 예상 시간대(누적~누적+소요)를 분석기에 넘길 모양으로
            self._cue_windows = nd.windows_from_items(items, offset=offset)
        except Exception:
            self._cue_windows = []
        try:
            self.app.log("  · " + nd.summary_line(items, info))
            for it in items[:6]:
                self.app.log(f"    구간 {it.get('순번')}: [{it.get('배지') or '-'}] "
                             f"{str(it.get('제목') or '')[:40]}"
                             + ("" if str(it.get("본문") or "").strip() else "  (본문 없음)"))
            self.app.save_state()
        except Exception:
            pass
        return filled

    def load_articles_bundle(self):
        """기사 4개를 한 파일에 --- 로 구분해 넣은 .txt — 구간 1~4 에 차례로 채웁니다"""
        path = filedialog.askopenfilename(
            title="기사 여러 개 한 번에 (.txt · --- 로 구분)",
            filetypes=[("텍스트", "*.txt *.md"), ("모든 파일", "*.*")])
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        except Exception as e:
            messagebox.showwarning("기사 원고", f"파일을 읽지 못했습니다:\n{e}")
            return
        parts = art.split_articles(text)
        if not parts:
            messagebox.showwarning("기사 원고", "기사가 없습니다.")
            return
        for n, part in enumerate(parts[:NSEG], 1):
            self.set_article(n, part, quiet=True)
        self.app.log(f"  · 기사 {min(len(parts), NSEG)}개를 구간 1~{min(len(parts), NSEG)} 에 넣었습니다"
                     f" ({Path(path).name})")
        if len(parts) > NSEG:
            messagebox.showinfo("기사 원고", f"기사 {len(parts)}개 중 앞 4개만 구간에 넣었습니다.")
        self.app.save_state()

    def refresh_article_note(self):
        n = len(self.articles())
        if getattr(self, "_compact", False):   # 3단 — 한 줄로 짧게 (칸 폭에 맞춤)
            if n:
                self.article_note.set(f"기사 {n}개 — [🔍 기사로 찾기]로 시작·끝을 채웁니다.")
            else:
                self.article_note.set("구간 줄의 [📝] 로 기사를 넣으면 시작·끝을 찾습니다.")
            return
        if n:
            self.article_note.set(f"기사 {n}개 넣음 — 위 [🔍 기사로 찾기]를 누르면 "
                                  f"각 구간의 시작·끝·길이가 자동으로 채워집니다.")
        else:
            self.article_note.set("기사 원고가 없습니다 — 구간 줄의 [📝 기사]를 눌러 붙여넣거나, "
                                  "[📄 기사 여러 개]로 한 파일(--- 구분)을 채우세요.")

    # ------------------------------------------------------------ ▶ 1초 넘김 (v1.3.2)
    def toggle_play(self):
        """재생 중이면 멈추고, 아니면 1초씩 넘기기 시작"""
        if getattr(self, "_playing", False):
            self.stop_play()
        else:
            self.start_play()

    def start_play(self):
        if self.video_path() is None:
            messagebox.showwarning("1초 넘김", "먼저 원본 영상을 고르세요.")
            return
        self._playing = True
        self.playing_text.set(lm.PLAY_LABEL_ON)
        self._sync_play_label()
        self._play_tick()

    def _play_tick(self):
        """1초 뒤 시점으로 옮기고 다시 예약 — 영상 끝이면 스스로 멈춥니다"""
        self._play_job = None
        if not getattr(self, "_playing", False):
            return
        total = self.video_total()
        nxt = lm.next_play_clock(self.current_clock(), total, lm.NUDGE_SMALL)
        if nxt is None:
            self.stop_play()
            return
        self.set_scrub(nxt, apply_to_field=True)
        root = getattr(self.app, "root", None)
        if root is None:
            self.stop_play()
            return
        try:
            self._play_job = root.after(lm.PLAY_INTERVAL_MS, self._play_tick)
        except Exception:
            self._play_job = None
            self.stop_play()

    def stop_play(self, silent=False):
        """느린 재생 정지 — 예약된 것까지 지웁니다"""
        self._playing = False
        job = getattr(self, "_play_job", None)
        self._play_job = None
        if job:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
        try:
            self.playing_text.set(lm.PLAY_LABEL_OFF)
            self._sync_play_label()
        except Exception:
            pass

    def _on_destroy(self, event=None):
        """창·탭이 사라질 때 예약된 느린 재생을 정리"""
        if event is not None and getattr(event, "widget", None) is not self:
            return
        self.stop_play(silent=True)
        try:                       # v2.1.5 — 앱 안 미리보기 재생도 함께 정리(프로세스·파이프 닫기)
            self.stop_clip(quiet=True)
        except Exception:
            pass

    def nudge(self, delta):
        """◀ -10초 · ◀ -1초 · +1초 ▶ · +10초 ▶ — 활성 칸과 미리보기가 함께 움직입니다"""
        t = lm.shift_clock(self.current_clock(), delta, self.video_total())
        self.set_scrub(t, apply_to_field=True)

    # ------------------------------------------------------------ 길이 칸 (v1.3.2)
    def _update_len_from_range(self, i, total=None):
        """시작·끝 → 길이 칸을 '02:00' 으로 맞춥니다 (끝이 비면 영상 끝까지)"""
        if getattr(self, "_syncing_len", False) or getattr(self, "_len_guard", False):
            return
        var = self.v.get(f"s{i}_len")
        if var is None:
            return
        stext = self.v[f"s{i}_start"].get().strip()
        etext = self.v[f"s{i}_end"].get().strip()
        try:
            a = lm.parse_timecode(stext) if stext else 0.0
            b = lm.parse_timecode(etext) if etext else 0.0
        except ValueError:
            return                       # 아직 치는 중 — 다음 글자에서 다시
        total = self.video_total() if total is None else total
        if not b:
            if not total or a >= total:
                return
            b = total
        if b <= a:
            return
        text = lm.fmt_length(b - a)
        if var.get().strip() == text:
            return
        self._len_guard = True
        try:
            var.set(text)
        finally:
            self._len_guard = False

    def _apply_len_to_end(self, i):
        """길이 칸에 적은 값 → 시작 + 길이 = 끝 (영상 끝을 넘으면 멈춤) + 미리보기 이동"""
        if getattr(self, "_syncing_len", False) or getattr(self, "_len_guard", False):
            return
        var = self.v.get(f"s{i}_len")
        if var is None:
            return
        text = var.get().strip()
        if not text:
            return
        try:
            length = lm.parse_length(text)
        except ValueError:
            return                       # 아직 치는 중
        stext = self.v[f"s{i}_start"].get().strip()
        try:
            start = lm.parse_timecode(stext) if stext else 0.0
        except ValueError:
            return
        if length <= 0:
            return
        total = self.video_total()
        end = lm.end_from_length(start, length, total)
        if end <= start:
            return
        self._syncing_len = True          # 끝 칸을 쓰는 동안에는 길이를 되짚지 않음(무한 반복 방지)
        try:
            self._basis = (int(i), "끝")
            self.v[f"s{i}_end"].set(lm.fmt_clock_fine(end))
        finally:
            self._syncing_len = False
        self._refresh_basis_buttons()
        # v1.4.0 — 치는 중인 '길이' 글자를 '02:00' 으로 덮어쓰지 않습니다.
        #   (칸을 나가거나 Enter 를 누를 때 _format_field 가 정리)
        self._update_seg_labels()
        self.set_scrub(end, schedule=True)

    def _format_field(self, i, which):
        """칸을 나가거나 Enter — '1020' → '10:20' 처럼 보기 좋게 정리"""
        if getattr(self, "_syncing_len", False) or getattr(self, "_len_guard", False):
            return
        key = {"시작": "start", "끝": "end", "길이": "len"}[which]
        var = self.v.get(f"s{i}_{key}")
        if var is None:
            return
        text = var.get().strip()
        if not text:
            return
        try:
            sec = lm.parse_timecode(text)
        except ValueError:
            return
        new = lm.fmt_length(sec) if which == "길이" else lm.fmt_clock_fine(sec)
        if new == text:
            self._update_len_from_range(i)
            return
        self._len_guard = True
        try:
            var.set(new)
        finally:
            self._len_guard = False
        self._update_len_from_range(i)
        self._update_seg_labels()

    def goto_seg(self, i, which):
        """구간 i 의 시작/끝 지점으로 미리보기를 옮깁니다 (행의 ▶시작 · ▶끝)"""
        self.set_basis(i, which)
        try:
            t = self.basis_value(int(i), which)
        except Exception:
            t = None
        if t is not None:
            self.status.set(f"구간 {i} {which} 지점({lm.fmt_preview_clock(t)})의 화면입니다")
            self.set_scrub(t, schedule=True)

    def on_pv_row(self):
        """'미리' 구간을 바꾸면 그 구간 시작 지점으로 미리보기도 이동"""
        try:
            i = int(self.pv_row.get() or 1)
        except (TypeError, ValueError):
            i = 1
        self.set_basis(i, "시작")
        try:
            self.app.schedule_preview()
        except Exception:
            pass

    def show_start(self):
        """[시작 보기] — 보고 있는 구간의 시작으로"""
        self.set_basis(self.pv_row.get(), "시작")

    def show_end(self):
        """[끝 보기] · 구간 끝으로 이동 — 보고 있는 구간의 끝으로"""
        self.set_basis(self.pv_row.get(), "끝")

    def apply_to(self, which):
        """[시작에 반영]/[끝에 반영] — 지금 시각을 그 칸에 적기"""
        self.set_basis(self.pv_row.get(), which, move=False)
        self.write_basis(self.current_clock())
        self.refresh_clock_text()
        try:
            self.app.schedule_preview()
        except Exception:
            pass

    def _refresh_basis_buttons(self):
        """[▶ 시작 보기]/[▶ 끝 보기] — 지금 기준을 앞의 ▶ 로 보여 줌"""
        nav = getattr(self, "_nav", {}) or {}
        for which, key, text in (("시작", "show_start", "시작 위치 보기"),
                                 ("끝", "show_end", "끝 위치 보기")):
            b = nav.get(key)
            if b is None:
                continue
            try:
                mark = "● " if self._basis[1] == which else ""
                b.configure(text=mark + text)
            except Exception:
                pass

    def _refresh_found_button(self):
        found = list(getattr(self, "_found", []) or [])[:NSEG]
        if not found:
            self.found_btn_text.set("찾은 구간 끝 보기")
            state = "disabled"
        else:
            i = max(0, min(len(found) - 1, int(getattr(self, "_found_i", 0))))
            self.found_btn_text.set(f"찾은 구간 {i + 1}/{len(found)} 끝 보기")
            state = "normal"
        btn = getattr(self, "found_btn", None)
        if btn is None:
            return
        try:
            btn.configure(state=state)
        except Exception:
            pass

    def jump_found_end(self):
        """찾은 구간들의 끝을 차례로 — 누를 때마다 다음 구간"""
        found = list(getattr(self, "_found", []) or [])[:NSEG]
        if not found:
            return
        idx = max(0, min(len(found) - 1, int(getattr(self, "_found_i", 0))))
        seg = found[idx] if isinstance(found[idx], dict) else {}
        end = float(seg.get("end") or 0.0)
        self.set_basis(idx + 1, "끝", move=False)
        self.set_scrub(end, apply_to_field=True)
        self._found_i = (idx + 1) % len(found)
        self._refresh_found_button()

    # v1.4.2 — 미리보기 아래 조작부 디자인
    NAV_BG = "#1f2937"          # 짙은 슬레이트 카드
    NAV_BTN = "#334155"
    NAV_HOVER = "#475569"
    NAV_TXT = "#e8eef6"
    NAV_ACCENT = "#2563eb"
    NAV_ACCENT_HOVER = "#1d4ed8"
    NAV_MUTED = "#9aa8b8"

    def _nav_button(self, parent, text, command, accent=False, padx=6, pady=5, width=None):
        """3열 그리드에 꼭 맞는 단추 — 글자가 잘리지 않게 글꼴·여백을 넉넉히

        v1.4.4 — 맥(Aqua Tk)에서는 tk.Button 이 bg·fg 를 무시해 어두운 패널 위 글씨가
        보이지 않습니다. 맥에서는 ui_widgets.make_button 이 Label 로 그린 단추를 씁니다.
        v1.5.2 — padx·pady 를 줄 수 있게 (구간 줄의 작은 [▶]).
        v2.1.3 — width 를 주면 단추 폭을 글자 수로 고정합니다 (구간 줄 [▶] width=2).
        """
        kw = {}
        if width is not None:
            kw["width"] = width
        btn = uw.make_button(parent, text=text, command=command, relief="flat", bd=0,
                             highlightthickness=0, cursor="hand2",
                             bg=(self.NAV_ACCENT if accent else self.NAV_BTN),
                             fg="#ffffff", activebackground=(self.NAV_ACCENT_HOVER if accent
                                                             else self.NAV_HOVER),
                             activeforeground="#ffffff",
                             disabledforeground="#c7d2e0",
                             font=(FONT_NAME, 10, "bold"), padx=padx, pady=pady,
                             tk_module=tk, **kw)
        btn.configure(takefocus=1)
        return btn

    def build_nav(self, parent):
        """16:9 미리보기 아래 시간 탐색 — 4열 그리드로 반듯하게 (v1.5.2)

        1줄  ◀ -10초 · ◀ -1초 · +1초 ▶ · +10초 ▶   ← 시간 이동 네 개는 꼭 한 줄
        2줄  시작 위치 보기 (두 칸) · 끝 위치 보기 (두 칸)
        3줄  현재를 시작으로 (두 칸) · 현재를 끝으로 (두 칸)
        4줄  지금 미리보기 (네 칸 전체)

        v1.5.2 — 예전 3열에서는 '+10초 ▶' 만 2줄로 떨어졌습니다. 네 개를 한 줄에 놓고
          나머지 단추를 아래로 내렸습니다. 3단의 좁은 칸에서도 글자가 잘리지 않게
          긴 이름 단추는 두 칸씩 씁니다.
        """
        nav = tk.Frame(parent, bg=self.NAV_BG)
        nav.pack(fill="x", padx=10, pady=(7, 4))
        self._nav = {"frame": nav}

        head = tk.Frame(nav, bg=self.NAV_BG)
        head.pack(fill="x", padx=8, pady=(6, 4))
        tk.Label(head, text="지금 보는 시각", bg=self.NAV_BG, fg=self.NAV_MUTED,
                 font=(FONT_NAME, 10)).pack(side="left")
        tk.Label(head, textvariable=self.pv_clock, bg=self.NAV_BG, fg="#ffffff",
                 font=(FONT_NAME, 15, "bold")).pack(side="left", padx=(6, 10))
        # v2.1.0 — '미리보기 기준'을 머리 줄로 옮겼습니다: 조작부에 재생 줄이 하나 늘어
        #   아래에 두면 좁은 창에서 이 줄이 10px 로 눌렸습니다(글자 잘림).
        # v2.1.5 — 남는 폭을 쓰고 그 폭에서 줄을 바꿉니다(좁은 칸에서 글자 잘림 방지)
        #   v2.1.5 — [찾은 구간 끝 보기] 단추를 **먼저** 붙여 좁은 칸에서도 잘리지 않게 하고,
        #   '미리보기 기준' 줄은 남는 폭에서 스스로 줄을 바꿉니다.
        self.found_btn = uw.make_button(head, textvariable=self.found_btn_text,
                                        command=self.jump_found_end, relief="flat", bd=0,
                                        highlightthickness=0, cursor="hand2",
                                        bg=self.NAV_BTN, fg=self.NAV_TXT,
                                        activebackground=self.NAV_HOVER,
                                        activeforeground="#ffffff",
                                        disabledforeground="#c7d2e0",
                                        font=(FONT_NAME, 10), padx=8, pady=4,
                                        state="disabled", tk_module=tk)
        self.found_btn.pack(side="right")
        self.l_pv_basis = tk.Label(head, textvariable=self.pv_basis_text, bg=self.NAV_BG,
                                   fg=self.NAV_MUTED, font=F_SMALL, anchor="w",
                                   justify="left", wraplength=_wrap_len(120))
        self.l_pv_basis.pack(side="left", padx=(0, 8))

        def _fit_basis(_e=None):
            """남는 폭이 없으면 이 줄을 접습니다 (좁은 3단에서 글자가 눌리지 않게)"""
            try:
                if not head.winfo_exists() or not self.l_pv_basis.winfo_exists():
                    return
                avail = int(head.winfo_width()) - 36
                for ch in head.winfo_children():
                    if ch is self.l_pv_basis or not ch.winfo_manager():
                        continue
                    avail -= int(ch.winfo_reqwidth())
                if avail < 110:
                    if self.l_pv_basis.winfo_manager():
                        self.l_pv_basis.pack_forget()
                    return
                if not self.l_pv_basis.winfo_manager():
                    self.l_pv_basis.pack(side="left", padx=(0, 8), before=self.found_btn)
                cur = int(float(self.l_pv_basis.cget("wraplength") or 0))
                if abs(cur - avail) > 6:
                    self.l_pv_basis.configure(wraplength=avail)
            except Exception:
                pass

        try:
            head.bind("<Configure>", _fit_basis, add="+")
            _fit_basis()
        except Exception:
            pass

        grid = tk.Frame(nav, bg=self.NAV_BG)
        grid.pack(fill="x", padx=8, pady=(0, 2))
        for c in range(4):
            grid.grid_columnconfigure(c, weight=1, uniform="pvbtn")
        rows = [
            [("◀  -10초", lambda: self.nudge(-lm.NUDGE_BIG), False, 1),
             ("◀  -1초", lambda: self.nudge(-lm.NUDGE_SMALL), False, 1),
             ("+1초  ▶", lambda: self.nudge(lm.NUDGE_SMALL), False, 1),
             ("+10초  ▶", lambda: self.nudge(lm.NUDGE_BIG), False, 1)],
            [("시작 위치 보기", self.show_start, False, 2),
             ("끝 위치 보기", self.show_end, False, 2)],
            [("현재를 시작으로", lambda: self.apply_to("시작"), False, 2),
             ("현재를 끝으로", lambda: self.apply_to("끝"), False, 2)],
        ]
        self._nav_buttons = []
        for r, items in enumerate(rows):
            col = 0
            for (text, cmd, accent, span) in items:
                btn = self._nav_button(grid, text, cmd, accent=accent)
                btn.grid(row=r, column=col, columnspan=span, sticky="nsew", padx=2, pady=2)
                col += span
                self._nav_buttons.append(btn)
                if r == 0 and col == 1:
                    self._nav["m10"] = btn
                elif r == 0 and col == 2:
                    self._nav["m1"] = btn
                elif r == 0 and col == 3:
                    self._nav["p1"] = btn
                elif r == 0 and col == 4:
                    self._nav["p10"] = btn
                elif r == 1 and col == 2:
                    self._nav["show_start"] = btn
                elif r == 1 and col == 4:
                    self._nav["show_end"] = btn
                elif r == 2 and col == 2:
                    self._nav["apply_start"] = btn
                elif r == 2 and col == 4:
                    self._nav["apply_end"] = btn
        # v2.1.0 — 구간을 소리까지 들으며 바로 재생 (시작 5초 · 끝 5초 · 구간 전체 · 정지)
        #   v2.1.5 — 네 개를 한 줄에 넣으면 3단 좁은 칸(약 70px)에서 '▶ 시작 5초' 가
        #   잘렸습니다. 두 칸씩 두 줄로 나누어 어떤 폭에서도 글자가 온전히 보이게 합니다.
        clip_row = [("clip_start", "▶ 시작 5초", lambda: self.play_clip("시작")),
                    ("clip_end", "▶ 끝 5초", lambda: self.play_clip("끝")),
                    ("clip_all", "▶ 구간", lambda: self.play_clip("구간")),
                    ("clip_stop", "⏹ 정지", self.stop_clip)]
        for c, (key, text, cmd) in enumerate(clip_row):
            btn = self._nav_button(grid, text, cmd, padx=4, pady=4)
            btn.grid(row=3 + c // 2, column=(c % 2) * 2, columnspan=2, sticky="nsew",
                     padx=2, pady=(3, 2))
            self._nav_buttons.append(btn)
            self._nav[key] = btn
        play = self._nav_button(grid, "지금 미리보기", lambda: self.app.start_preview(),
                               accent=True)
        play.grid(row=5, column=0, columnspan=4, sticky="nsew", padx=2, pady=(4, 2))
        self._nav_buttons.append(play)
        self._nav["preview"] = play

        self._nav["play"] = getattr(self.app, "b_play", None)
        self.pv_basis_text.set(lm.basis_label(1, "시작", 0.0))
        # v2.1.5 — 이 줄은 폭에 맞춰 스스로 줄바꿈(고정 wraplength). _auto_wrap 은 쓰지 않습니다.
        self._refresh_basis_buttons()
        self._refresh_found_button()
        self.refresh_clock_text()
        self._sync_play_label()

    def _seg_range(self, i=None):
        """구간 번호 → (시작, 끝) 초 — 비어 있으면 지금 보는 시각/영상 끝으로 채움 (v2.1.0)"""
        try:
            i = int(i if i is not None else (self.pv_row.get() or 1))
        except Exception:
            i = 1
        start = 0.0
        end = 0.0
        try:
            start = lm.parse_timecode(self.v[f"s{i}_start"].get()) if self.v[
                f"s{i}_start"].get().strip() else 0.0
        except Exception:
            start = 0.0
        try:
            raw_end = self.v[f"s{i}_end"].get().strip()
            end = lm.parse_timecode(raw_end) if raw_end else 0.0
        except Exception:
            end = 0.0
        total = self.video_total()
        if not end:
            end = total if total else start + 5.0
        if end <= start:
            end = start + 5.0
            if total:
                end = min(end, total)
        return float(start), float(end)

    def play_clip(self, which="시작", row=None):
        """[▶ 시작 5초 / ▶ 끝 5초 / ▶ 구간] — 설정한 방식으로 그 구간을 재생 (v2.1.8)

        · `미리보기재생방식 = 칸안`(기본): 프로그램 안 미리보기 칸에서 480p · 20장으로
        · `미리보기재생방식 = 별도창`: ffplay 한 프로세스가 영상+소리를 한 창에(원본 화질)
        """
        video = self.video_path()
        ff = getattr(self.app, "ffmpeg", None)
        if video is None:
            try:
                self.app.log("  · 먼저 원본 영상을 골라 주세요.")
            except Exception:
                pass
            return
        if not ff:
            try:
                self.app.log("  · ffmpeg 가 없어 미리보기를 재생할 수 없습니다.")
            except Exception:
                pass
            return
        a, b = self._seg_range(row)
        span = max(1.0, b - a)
        if which == "시작":
            start, dur = a, min(5.0, span)
        elif which == "끝":
            dur = min(5.0, span)
            start = max(a, b - dur)
        else:
            start, dur = a, min(span, 300.0)
        if self._play_mode() == "별도창":
            self.play_window(video, start, dur, which=which, row=row)
        else:
            self.play_inline(video, start, dur, which=which, row=row)

    def _play_mode(self):
        """미리보기 재생 방식 → '칸안' / '별도창' (v2.1.8 · 모르는 값이면 '칸안')

        [⚙ 모델 · 세부 설정] 에서 고릅니다 (설정.ini `미리보기재생방식`).
        """
        try:
            raw = str(lm.load_land_settings().get("미리보기재생방식") or "").strip()
        except Exception:
            raw = ""
        return "별도창" if raw in ("별도창", "별도", "창", "window") else "칸안"

    def play_window(self, video, start, dur, which="구간", row=None):
        """[▶ …] 별도 창 재생 — ffplay **한 프로세스**로 영상+소리 (v2.1.8)

        칸 안 재생과 달리 프레임을 파이썬으로 받아 그리지 않아 무겁지 않고,
        ffplay 가 A/V 싱크를 직접 맞추므로 소리와 화면이 정확합니다.
        [⏹ 정지]·다른 구간 누름·창 닫기에서 그 프로세스를 정리합니다.
        v2.1.9 — ffplay 가 없으면 클립 만들기(make_clip)를 작업 스레드에서 합니다
        (화면이 수십 초 멈추지 않게). [⏹ 정지]는 그 작업도 바로 끊습니다.
        """
        self._restore_after_stop = False             # 새 재생을 이어 시작하므로 미리보기 되돌림은 건너뜀
        self.stop_clip(quiet=True)                   # 칸 안 재생·앞서 띄운 별도 창을 먼저 정리
        ffmpeg = getattr(self.app, "ffmpeg", None)
        ffplay = None
        try:
            ffplay = pp.ffplay_path(ffmpeg)
        except Exception:
            ffplay = None
        if not ffplay:
            self._play_window_clip(video, start, dur)
            return
        try:
            info = pp.play(ffmpeg, video, start, dur,
                           title=f"쇼츠메이커 미리보기 — {pp.span_text(start, dur)}",
                           log=lambda s: self._inline_log(s), clip_fallback=False)
        except Exception as e:
            self._play_window_clip(video, start, dur, reason=str(e))
            return
        if info.get("방법") == "ffplay":
            self._clip_handle = info.get("프로세스")
            self._clip_info = info
            try:
                self.seg_hint.set(f"▶ 별도 창 재생 — {pp.span_text(start, dur)}"
                                  f" ({info.get('방법')})")
            except Exception:
                pass
            return
        # ffplay 가 바로 꺼졌거나 쓸 수 없음 — 클립을 작업 스레드에서 만들어 기본 플레이어로
        self._play_window_clip(video, start, dur, reason=info.get("오류") or "")

    def _play_window_clip(self, video, start, dur, reason=""):
        """ffplay 없이 별도 창 재생 — 클립 만들기를 작업 스레드에서 (v2.1.9)"""
        self._clip_token = int(getattr(self, "_clip_token", 0)) + 1
        token = self._clip_token
        cancel = threading.Event()
        self._clip_job = {"cancel": cancel, "token": token}
        self._clip_info = None
        self._clip_handle = None
        try:
            self.seg_hint.set(f"▶ 별도 창 준비 중 — {pp.span_text(start, dur)}"
                              f" (ffplay 없음 · 클립을 만드는 중)")
        except Exception:
            pass
        self._inline_log("  · ffplay 가 없어 구간 클립을 만든 뒤 기본 플레이어로 엽니다"
                         + (f" ({reason})" if reason else ""))

        def work():
            try:
                out = pp.make_clip(getattr(self.app, "ffmpeg", None), video, start, dur,
                                   cancel=cancel)
                if cancel.is_set():
                    return
                if not pp.open_default(out):
                    raise RuntimeError(
                        f"미리보기 영상은 만들었지만 재생할 플레이어를 찾지 못했습니다: {out}")
                info = {"방법": "기본 플레이어", "경로": str(out), "프로세스": None,
                        "길이": dur, "시작": start}
                self.app.q.put(("call", lambda: self._play_window_clip_done(token, info)))
            except Exception as e:
                if cancel.is_set():
                    return
                msg = str(e)
                self.app.q.put(("call", lambda m=msg: self._play_window_clip_fail(token, m)))

        threading.Thread(target=work, daemon=True).start()

    def _play_window_clip_done(self, token, info):
        if token != getattr(self, "_clip_token", 0):
            return
        self._clip_job = None
        self._clip_info = info
        try:
            self.seg_hint.set(f"▶ 별도 창 재생 — {pp.span_text(info['시작'], info['길이'])}"
                              f" ({info.get('방법')})")
        except Exception:
            pass
        self._inline_log(f"  · 미리보기 재생(기본 플레이어): {info['시작']:.1f}초부터 "
                         f"{info['길이']:.1f}초")

    def _play_window_clip_fail(self, token, msg):
        if token != getattr(self, "_clip_token", 0):
            return
        self._clip_job = None
        try:
            self.app.log(f"  ※ 별도 창 재생이 안 됩니다(ffmpeg·플레이어 확인): {msg}")
        except Exception:
            pass
        try:
            self.seg_hint.set(f"별도 창 재생 실패: {msg}")
        except Exception:
            pass

    def play_inline(self, video, start, dur, which="구간", row=None):
        """미리보기 칸 안 재생 시작 — 480p 이하 · 소리는 첫 프레임에 맞춰 (v2.1.8)"""
        import preview_player as pv
        self._restore_after_stop = False             # 새 재생을 이어 시작하므로 미리보기 되돌림은 건너뜀
        self.stop_clip(quiet=True)
        # 1초 넘김 재생 중이면 먼저 멈춤 (같은 칸을 둘이 쓰면 깜박입니다)
        try:
            if getattr(self, "_playing", False):
                self.toggle_play()
        except Exception:
            pass
        try:
            S = self.settings()
        except Exception:
            S = {}
        vw, vh = pv.probe_size(getattr(self.app, "ffprobe", None), video)
        # v2.1.8 — 기본 상한 480p · 20장 (설정에 값이 있으면 그 값을 존중)
        max_h = int(min(pv.MAX_H, int(float(S.get("미리보기최대높이") or pv.MAX_H))))
        box_w = 0
        try:
            box_w = max(160, int(self.app.pv_label.winfo_width()))
        except Exception:
            box_w = 0
        size = pv.target_size(vw, vh, max_h=max_h, max_w=box_w or None)
        fps = float(S.get("미리보기초당") or pv.DEFAULT_FPS)
        ffplay = None
        try:
            ffplay = pp.ffplay_path(getattr(self.app, "ffmpeg", None))
        except Exception:
            ffplay = None
        if not ffplay:
            try:
                self._inline_log("  · ffplay 가 없어 소리 없이 재생합니다")
            except Exception:
                pass
        player = pv.PreviewPlayer(log=lambda s: self._inline_log(s))
        try:
            info = player.start(getattr(self.app, "ffmpeg", None), video, start, dur, size,
                                fps=fps, ffplay=ffplay, audio=True)
        except Exception as e:
            try:
                self.app.log(f"  ※ 미리보기 재생이 안 됩니다(ffmpeg 확인): {e}")
            except Exception:
                pass
            self.seg_hint.set(f"미리보기 재생 실패: {e}")
            return
        self._pv_player = player
        self._pv_row = (row, which)
        try:
            self.seg_hint.set(f"▶ 칸 안 재생 — {pp.span_text(start, dur)} "
                              f"({size[0]}×{size[1]}"
                              + (" · 소리" if info.get("소리") else " · 소리 없음") + ")")
        except Exception:
            pass
        self._pump_inline()

    def _inline_log(self, msg):
        try:
            self.app.log(msg if str(msg).startswith("  ") else "  " + str(msg).strip())
        except Exception:
            pass

    def _pump_inline(self):
        """미리보기 칸에 프레임 그리기 — 끝나면 원래 미리보기로 돌아감 (v2.1.5)"""
        import preview_player as pv
        player = getattr(self, "_pv_player", None)
        if player is None:
            return
        got = None
        try:
            got = player.poll()
        except Exception:
            got = None
        if got:
            idx, buf = got
            st = player.state()
            img = pv.frame_image(buf, st.get("크기") or (0, 0))
            if img is not None:
                try:
                    from PIL import ImageTk
                    photo = ImageTk.PhotoImage(img)
                    lbl = self.app.pv_label
                    lbl.configure(image=photo, text="")
                    lbl.image = photo               # 참조를 들고 있어야 사라지지 않습니다
                    self._pv_photo = photo
                except Exception as e:
                    self._inline_log(f"프레임을 그리지 못했습니다: {e}")
        if player.done() and not player.is_running():
            self.stop_clip(quiet=True)
            return
        try:
            self._pv_job = self.app.root.after(40, self._pump_inline)
        except Exception:
            pass

    def stop_clip(self, quiet=False, restore=True):
        """[⏹ 정지] — 미리보기 재생(칸 안·별도 창)을 끝내고 자원을 정리합니다 (v2.1.8)

        v2.1.9 — restore=False 는 다른 구간 재생을 곧바로 이어 시작할 때(선행 정지)에 씁니다.
          그때는 원래 미리보기로 되돌리는 예약(schedule_preview)을 하지 않아
          새 재생 화면을 정지 썸네일이 덮지 않습니다. 최종 정지·재생 끝에서만 되돌립니다.
        """
        if not getattr(self, "_restore_after_stop", True):
            restore = False
            self._restore_after_stop = True
        done = False
        player = getattr(self, "_pv_player", None)
        self._pv_player = None
        if player is not None:
            try:
                done = bool(player.stop())
            except Exception:
                done = False
        # v2.1.8 — 별도 창 재생(ffplay) 프로세스도 함께 끝냅니다
        handle = getattr(self, "_clip_handle", None)
        self._clip_handle = None
        self._clip_info = None
        if handle is not None:
            try:
                if pp.stop(handle):
                    done = True
            except Exception:
                pass
        # v2.1.9 — ffplay 없이 작업 스레드에서 만들던 별도 창 클립 작업도 취소
        clip_job = getattr(self, "_clip_job", None)
        self._clip_job = None
        if clip_job is not None:
            try:
                clip_job.get("cancel").set()
            except Exception:
                pass
            done = True
        self._clip_token = int(getattr(self, "_clip_token", 0)) + 1
        job = getattr(self, "_pv_job", None)
        self._pv_job = None
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
        if not restore:
            # 앞서 예약해 둔 '정지 미리보기' 예약도 취소 — 재생 중 덮어쓰기 방지 (v2.1.9)
            try:
                pv_job = getattr(self.app, "_pv_job", None)
                if pv_job is not None:
                    self.app.root.after_cancel(pv_job)
                    self.app._pv_job = None
            except Exception:
                pass
        try:
            lbl = self.app.pv_label
            lbl.configure(image="")
            lbl.image = None
        except Exception:
            pass
        self._pv_photo = None
        try:
            if done and not quiet:
                self.seg_hint.set("미리보기를 멈췄습니다.")
            elif not quiet:
                self.seg_hint.set("재생 중인 미리보기가 없습니다.")
        except Exception:
            pass
        if done and restore:
            try:      # 원래 미리보기(그 시각 프레임)로 되돌립니다
                self.app.schedule_preview(force=True)
            except Exception:
                pass

    def _stop_inline_all(self):
        """탭을 옮기거나 창을 닫을 때 — 재생과 자원을 깔끔히 정리 (v2.1.5 · 별도 창 v2.1.8)"""
        self.stop_clip(quiet=True)

    def preview_playing(self):
        """미리보기 칸에서 프레임을 재생 중인가 — 정지 미리보기가 덮지 않게 (v2.1.9)"""
        return getattr(self, "_pv_player", None) is not None

    def _sync_play_label(self):
        """[1초 넘김] 단추 글자를 재생 상태에 맞춥니다 (미리보기 머리 줄의 단추)"""
        btn = getattr(self, "_nav", {}).get("play") if hasattr(self, "_nav") else None
        if btn is None:
            btn = getattr(self.app, "b_play", None)
        if btn is None:
            return
        try:
            on = bool(getattr(self, "_playing", False))
            btn.configure(text=("⏸ 정지" if on else "1초 넘김"))
            if getattr(btn, "_navdark", False):
                btn.configure(bg=(self.NAV_ACCENT if on else self.NAV_BTN),
                              activebackground=(self.NAV_ACCENT_HOVER if on else self.NAV_HOVER))
            else:
                btn.configure(bg=("#cfe0f7" if on else CARD_HEAD))
        except Exception:
            pass

    def _goto_thumb(self):
        """[썸네일 지정] — 지금 영상으로 썸네일 만들기"""
        try:
            self.app.goto_thumb()
        except Exception:
            pass

    def _schedule_scrub(self, delay=140):
        """프레임 추출은 조금 기다렸다가 한 번만 (디바운스 140ms)"""
        root = getattr(self.app, "root", None)
        if root is None:
            return
        if getattr(self, "_scrub_job", None):
            try:
                root.after_cancel(self._scrub_job)
            except Exception:
                pass
        try:
            self._scrub_job = root.after(delay, self._fire_scrub)
        except Exception:
            self._scrub_job = None

    def _fire_scrub(self):
        """현재 시각의 실제 프레임을 백그라운드에서 한 장 뽑기"""
        self._scrub_job = None
        video = self.video_path()
        t = getattr(self, "_scrub_t", None)
        ff = getattr(self.app, "ffmpeg", None)
        if video is None or t is None or not ff:
            return
        self._scrub_token = int(getattr(self, "_scrub_token", 0)) + 1
        token = self._scrub_token
        total = self.video_total()
        try:
            size = self.app._fit_preview_size()
        except Exception:
            size = (960, 540)
        out = sm.BASE / f"미리보기_탐색_{token}.png"

        def work():
            try:
                lm.extract_frame(ff, video, t, out, size=size, total=total)
                self.app.q.put(("pv_scrub", (str(out), token)))
            except Exception:
                pass            # 프레임을 못 읽어도 미리보기는 그대로 둡니다

        threading.Thread(target=work, daemon=True).start()

    def show_scrub(self, path, token):
        """탐색 프레임 표시 — 가장 최근 요청 것만 (늦게 온 예전 프레임은 버림)"""
        if token != int(getattr(self, "_scrub_token", 0)):
            self._clean_frames(keep=None)
            return
        app = self.app
        if getattr(app, "land_panel", None) is not self or getattr(app, "mode", "land") != "land":
            self._clean_frames(keep=None)
            return
        try:
            img = tk.PhotoImage(file=path, master=self)
        except Exception:
            return
        try:
            app.preview_img = img
            app.pv_w, app.pv_h = img.width(), img.height()
            app.pv_hold.configure(width=img.width() + 2, height=img.height() + 2)
            app.pv_label.configure(image=img, text="")
        except Exception:
            return
        self._clean_frames(keep=path)

    def _clean_frames(self, keep=None):
        """미리보기_탐색_*.png 중 지금 것만 남기고 정리"""
        try:
            for p in sm.BASE.glob("미리보기_탐색_*.png"):
                if keep is not None and str(p) == str(keep):
                    continue
                try:
                    p.unlink()
                except Exception:
                    pass
        except Exception:
            pass

    def on_video_changed(self):
        """원본 영상이 바뀌면 — 길이·미리보기 시각을 새로"""
        self.stop_play()
        try:                       # v2.1.9 — 다른 영상으로 바꾸면 하던 재생·소리도 정리
            self.stop_clip(quiet=True)
        except Exception:
            pass
        self._scrub_t = None
        self._total = None
        self.show_duration()
        self.set_basis(self.pv_row.get() if hasattr(self, "pv_row") else 1, "시작")

    def preview_start(self):
        """미리보기 장면 — 탐색 시각(있으면) · 아니면 '미리' 표시한 구간의 시작"""
        if getattr(self, "_scrub_t", None) is not None:
            return float(self._scrub_t)
        i = int(self.pv_row.get() or 1)
        try:
            if self.v[f"s{i}_on"].get() or self.v[f"s{i}_start"].get().strip():
                return lm.parse_timecode(self.v[f"s{i}_start"].get())
        except Exception:
            pass
        try:
            segs = self.segments()
            if segs:
                return segs[0][1]
        except Exception:
            pass
        return 0.0

    # ------------------------------------------------------------ 기사로 구간 찾기 (v1.4.0)
    def set_video(self, path):
        """밖(폴더 감시)에서 새 영상을 이 패널의 원본으로 잡을 때"""
        self.v["video"].set(str(path))
        self.on_video_changed()

    def clear_source(self):
        """[🧹 목록 지우기] — 위 창(App)에 맡기고, 못 쓰는 자리면 여기서 놓는다 (v2.0.1)"""
        try:
            if self.app.clear_video_list(from_panel=self):
                return
        except Exception:
            pass
        self.clear_video()

    def clear_video(self):
        """원본 영상 경로·길이·받기 안내를 처음 상태로 (v2.0.1)

        v2.1.1 — 유튜브 링크 칸도 함께 비웁니다 (목록 지우기 때 링크가 남던 문제).
        """
        try:
            self.v["video"].set("")
        except Exception:
            pass
        try:
            self.v["url"].set("")
        except Exception:
            pass
        for name in ("l_dur", "l_dl"):
            try:
                getattr(self, name).configure(text="")
            except Exception:
                pass
        try:
            self.dl_text.set("")
        except Exception:
            pass
        try:
            self._sync_video_name()
        except Exception:
            pass
        try:
            self.on_video_changed()
        except Exception:
            pass

    # ------------------------------------------------------------ v2.3.1 작업 스냅숏
    def _begin_job(self, video, S, auto_start, confirm_only, articles=None, face_opt=None):
        """작업 시작 시점의 설정을 한곳에 박아 둡니다 — 중간에 바꿔도 이번 작업은 그대로

        · auto_mode : 시작할 때의 Auto 동작(full / segments) — '구간만 찾기'면 자르기·업로드를 금지
        · yt        : 시작할 때의 유튜브 자동발행 여부
        · S         : 분석·제작 설정 스냅숏
        · out       : 저장 폴더
        """
        auto_mode = "full"
        try:
            if hasattr(self.app, "v_auto_mode"):
                auto_mode = str(self.app.v_auto_mode.get() or "full")
        except Exception:
            auto_mode = "full"
        try:
            yt = bool(self.v["yt"].get()) if "yt" in self.v else False
        except Exception:
            yt = False
        try:
            out_dir = str(self.v["out"].get().strip()) if "out" in self.v else ""
        except Exception:
            out_dir = ""
        self._job = {
            "video": str(video or ""),
            "S": dict(S or {}),
            "auto_start": bool(auto_start),
            "confirm_only": bool(confirm_only),
            "auto_mode": auto_mode,
            "yt": yt,
            "out": out_dir,
            "articles": [list(x) for x in (articles or [])],
            "face_opt": dict(face_opt or {}),
        }
        return self._job

    def _is_cancelled(self):
        try:
            return bool(self.app.stop_flag.is_set())
        except Exception:
            return False

    def _job_final_S(self, job):
        """작업 스냅숏 S 에 **분석이 채운 구간·기사**만 더합니다 (v2.3.1)

        스냅숏은 분석 시작 시점 값이지만, 구간 시간과 기사는 분석 결과가 채운 값이라
        그대로 시작하면 예전 구간으로 잘리게 됩니다 — 그 칸들만 최신으로 맞춥니다.
        """
        try:
            S = dict((job or {}).get("S") or {})
        except Exception:
            S = {}
        try:
            segs = self.segment_settings()
            for _i in self._seg_ids():
                for _k in ("사용", "시작", "끝"):
                    _key = f"구간{_i}{_k}"
                    if _key in segs:
                        S[_key] = segs.get(_key)
        except Exception:
            pass
        try:
            for _i in self._seg_ids():
                S[f"기사{_i}"] = (self._articles.get(_i) or "")
        except Exception:
            pass
        out = dict(job or {})
        out["S"] = S
        return out

    def _job_auto_allowed(self):
        """이번 작업을 자동으로 이어서 제작해도 되는가 — '구간만 찾기'·취소·확인 후 제작은 금지"""
        job = getattr(self, "_job", None) or {}
        if str(job.get("auto_mode") or "") == "segments":
            return False
        if getattr(self, "_confirm_only", False):
            return False
        if not getattr(self, "_auto_start", False):
            return False
        if self._is_cancelled():
            return False
        return True

    def _finish_cancelled(self, quiet=False):
        """취소된 작업은 완료로 표시하지 않습니다 (v2.3.1)"""
        self._auto_start = False
        self._confirm_only = False
        self._job = None
        try:
            v = self.video_path()
            name = v.name if v is not None else ""
        except Exception:
            name = ""
        try:
            self.status.set("취소했습니다.")
            self.app.log("  · 작업을 취소했습니다 — 완료로 표시하지 않습니다")
            self.app.set_auto_status("취소", "사용자가 취소했습니다", name)
        except Exception:
            pass

    def find_by_articles(self, auto_start=False, prewords=None, face_only=None,
                         precomputed=None, confirm_only=False):
        """기사 원고로 구간 찾기 — v1.5.6부터 녹화 중 미리 받아쓴 낱말(prewords)을 넘길 수 있음

        v2.0.0 — `[기사 없이 얼굴로만 찾기]` 가 켜져 있으면 기사 없이 얼굴만으로 찾습니다.
        """
        video = self.video_path()
        if video is None:
            messagebox.showwarning("가로 영상", "먼저 원본 영상을 고르세요.")
            return
        if not self.app.ffmpeg:
            messagebox.showwarning("가로 영상", "ffmpeg 가 없어 구간을 찾지 못합니다.")
            return
        if getattr(self.app, "busy", False):
            messagebox.showinfo("가로 영상", "지금 다른 작업이 돌고 있습니다 — 끝난 뒤에 눌러 주세요.")
            return
        use_face = (bool(self.v["얼굴단독"].get()) if face_only is None else bool(face_only))
        combo_on = bool(self.combo_options()["사용"])
        if use_face:
            self.find_by_face(auto_start=auto_start, prewords=prewords, precomputed=precomputed,
                              auto_split=True, confirm_only=confirm_only)
            return
        articles = self.articles()
        if not articles:
            if combo_on:
                # v2.0.3 — 복합 판단이면 기사 없이도 화면·얼굴 신호로 찾아봍니다
                self.app.log("  · 기사 없이 복합 판단(중복 체크)으로 구간을 찾습니다")
                self.find_by_face(auto_start=auto_start, prewords=prewords,
                                  precomputed=precomputed, auto_split=True,
                                  confirm_only=confirm_only)
                return
            messagebox.showwarning("기사로 구간 찾기",
                                   "구간 카드에 기사 원고를 먼저 넣어 주세요.\n"
                                   "[📄 .txt] 또는 [📄 기사 여러 개]\n\n"
                                   "기사 없이 찾으려면 [🧩 복합 판단]이나 "
                                   "[기사 없이 얼굴로만 찾기]를 켜세요.")
            return
        S = self.settings()
        if not sm.speech_available(S):
            messagebox.showwarning("기사로 구간 찾기",
                                   lm._no_engine_message(S, "음성 인식을 돌릴 수 없습니다"))
            return
        self._auto_start = bool(auto_start)
        self._confirm_only = bool(confirm_only)
        self._begin_job(video, S, auto_start, confirm_only, articles=articles)
        self._found_source = "기사"
        self._found = []
        self._found_all = []
        self._words = None
        self._articles_used = list(articles)
        self._gate_upload = bool(auto_start)      # Auto 모드에서만 업로드를 미룹니다 (v1.5.0)
        try:
            self._hit_ratio = max(0.15, min(0.85, float(str(self.v["cand_floor"].get()
                                                          or 34)) / 100.0))
        except (TypeError, ValueError):
            self._hit_ratio = 0.34
        scope = self._scope_ranges()
        cue = self.cue_ranges()
        if cue:
            # v2.1.5 — 큐시트 예상 시간대만 받아쓰면 훨씬 빠릅니다(나머지는 아예 안 읽음)
            scope = cue
            try:
                self.app.log(f"  · 큐시트 예상 시간대 {len(cue)}곳만 받아씁니다")
            except Exception:
                pass
        self._found_i = 0
        self.found_text.set("")
        self._refresh_found_button()
        self.seg_hint.set("영상 음성을 받아써 기사의 시작 문장·끝 문장(또는 첫·마지막 문장)과 대조하는 중… "
                          "(영상 길이에 따라 몇 분 걸립니다"
                          + (" · 범위 지정 인식" if scope else "") + ")")
        self.status.set("기사로 구간을 찾는 중…")
        self.set_auto_stage("기사 매칭 중", f"{video.name} · 기사 {len(articles)}개")
        self.app.stop_flag.clear()
        self.app.set_busy(True, "기사로 구간 찾는 중…")
        self.app.log(f"━━ 기사로 구간 찾기: {video.name} (기사 {len(articles)}개)")

        def work():
            def stage(name, detail=""):
                # v1.5.6 — AUTO 바에 지금 단계(기사 분석 → 2차 검증 → 스튜디오 경계)를 보입니다
                try:
                    self.app.q.put(("autostate", {"stage": name, "detail": detail}))
                except Exception:
                    pass
            try:
                segs = lm.find_articles(
                    self.app.ffmpeg, video, S, articles,
                    progress=lambda m: self.app.q.put(f"  {m}"),
                    should_stop=self.app.stop_flag.is_set,
                    ranges=scope, hit_ratio=self._hit_ratio, on_words=self._keep_words,
                    prewords=prewords, on_stage=stage, precomputed_rows=precomputed)
                self.app.q.put(("call", lambda: self.apply_articles(segs)))
            except Exception as e:
                self.app.q.put(f"✖ 기사 구간 찾기 실패: {e}")
                self.app.q.put(("call", lambda err=e: self._detect_failed(err)))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ v2.0.0 얼굴만으로 찾기
    def face_target_slots(self, count):
        """찾은 리포트를 넣을 구간 번호 목록

        · 체크된 구간이 있으면 그 번호부터 차례대로
        · '찾은 만큼 늘리기' 가 켜져 있으면 구간 칸을 count 개까지 늘려 그 자리에
        · 꺼져 있으면 체크된 칸 수만큼만 (나머지 리포트는 넣지 않음)
        """
        opt = (getattr(self, "_job", None) or {}).get("face_opt") or self.face_only_options()
        ids = self._seg_ids()
        checked = [i for i in ids if bool(self.v[f"s{i}_on"].get())]
        count = max(0, int(count))
        if opt["늘리기"]:
            need = max(count, (max(checked) if checked else 0), 1)
            need = min(NSEG_MAX, need)
            self.ensure_seg_rows(need)
            ids = self._seg_ids()
            others = [i for i in ids if i not in checked]
            order = sorted(checked) + others
            return order[:count] if count else []
        if not checked:
            return list(ids)[:count]
        return sorted(checked)[:count]

    def find_by_face(self, auto_start=False, prewords=None, precomputed=None,
                     auto_split=None, confirm_only=False):
        """기사 없이 등록한 아나운서 얼굴만으로 리포트 구간을 찾습니다 (v2.0.0)

        v2.3.0 — `auto_split=True`(Auto 모드 기사 없는 녹화)는 화면(스튜디오·단신)·얼굴·
                 발화를 함께 보고 구간을 나누며 제목·설명을 받아쓴 내용으로 채웁니다.
                 `prewords`·`precomputed` 는 녹화 중 미리 쓴 낱말·rows.
                 `auto_split` 를 주지 않으면 Auto 감시 중일 때만 자동 구간 나눔을 씁니다.
        """
        if auto_split is None:
            try:
                auto_split = bool(self.v["watch"].get())
            except Exception:
                auto_split = False
        auto_split = bool(auto_split)
        video = self.video_path()
        if video is None:
            messagebox.showwarning("얼굴로 구간 찾기", "먼저 원본 영상을 고르세요.")
            return
        if not self.app.ffmpeg:
            messagebox.showwarning("얼굴로 구간 찾기", "ffmpeg 가 없어 영상을 훑지 못합니다.")
            return
        if getattr(self.app, "busy", False):
            messagebox.showinfo("얼굴로 구간 찾기",
                               "지금 다른 작업이 돌고 있습니다 — 끝난 뒤에 눌러 주세요.")
            return
        try:
            import face_anchor as fa
            st = fa.engine_state()
        except Exception as e:
            st = {"준비": False, "안내": f"얼굴 인식을 불러오지 못했습니다: {e}", "등록": 0}
        if not st.get("준비"):
            msg = (st.get("안내") or "아나운서 얼굴 인식을 쓸 수 없습니다.")
            combo_on = bool(self.combo_options()["사용"])
            if not combo_on and not auto_split:
                self.app.log(f"✖ 얼굴로 구간 찾기 — {msg}")
                self.found_text.set(msg)
                if not auto_start:
                    try:
                        messagebox.showwarning("얼굴로 구간 찾기", msg)
                    except Exception:
                        pass
                return
            # v2.0.3 — 복합 판단이면 얼굴 없이 화면(스튜디오·파란 단신)만으로도 찾아봍니다
            self.app.log(f"  · 얼굴 인식을 못 씁니다({msg}) — 화면 신호로 찾아봍니다")
        S = self.settings()
        opt = self.face_only_options()
        self._auto_start = bool(auto_start)
        self._confirm_only = bool(confirm_only)
        self._begin_job(video, S, auto_start, confirm_only, face_opt=opt)
        self._found_source = "자동" if auto_split else "얼굴"
        self._found = []
        self._found_all = []
        self._words = None
        self._articles_used = []
        self._gate_upload = bool(auto_start)
        self._found_i = 0
        self.found_text.set("")
        self._refresh_found_button()
        if auto_split:
            self.seg_hint.set("기사 없이 화면·음성만으로 기사 구간을 나누는 중… "
                              f"(최소 {opt['최소']:.0f}초 · 받아쓴 말로 제목·설명을 채웁니다)")
            self.status.set("기사 없이 구간을 나누는 중…")
            self.set_auto_stage("구간 나누는 중", f"{video.name} · 기사 없이 자동")
            self.app.log(f"━━ 기사 없이 자동 구간 나눔: {video.name} "
                         f"(화면·음성 · 최소 {opt['최소']:.0f}초)")
        else:
            self.seg_hint.set("기사 없이 등록한 아나운서 얼굴만으로 리포트를 찾는 중… "
                              f"(최소 {opt['최소']:.0f}초 · 영상 길이에 따라 몇 분 걸립니다)")
            self.status.set("얼굴로 구간을 찾는 중…")
            self.set_auto_stage("얼굴 찾는 중", f"{video.name} · 기사 없이")
            self.app.log(f"━━ 얼굴로 구간 찾기: {video.name} (기사 없이 · 최소 {opt['최소']:.0f}초)")
        self.app.stop_flag.clear()
        self.app.set_busy(True, "구간 나누는 중…" if auto_split else "얼굴로 구간을 찾는 중…")

        def work():
            try:
                if auto_split:
                    found, info = lm.find_auto_segments(
                        self.app.ffmpeg, self.app.ffprobe, video, S,
                        prewords=prewords, precomputed_rows=precomputed,
                        progress=lambda m: self.app.q.put(f"  {m}"),
                        should_stop=self.app.stop_flag.is_set)
                else:
                    windows = self.cue_windows()
                    found, info = lm.find_face_reports(
                        self.app.ffmpeg, self.app.ffprobe, video, S,
                        progress=lambda m: self.app.q.put(f"  {m}"),
                        should_stop=self.app.stop_flag.is_set,
                        windows=windows or None, precomputed_rows=precomputed)
                self.app.q.put(("call", lambda: self.apply_face_reports(found, info)))
            except Exception as e:
                self.app.q.put(f"✖ 구간 찾기 실패: {e}" if auto_split else f"✖ 얼굴 구간 찾기 실패: {e}")
                self.app.q.put(("call", lambda err=e: self._detect_failed(err)))

        threading.Thread(target=work, daemon=True).start()

    def apply_face_reports(self, found, info=None):
        """얼굴로 찾은 리포트 → 구간 칸 채우기 (찾은 만큼 칸을 늘립니다, v2.0.0)"""
        self.app.set_busy(False)
        info = dict(info or {})
        # v2.3.1 — 분석 도중 사용자가 취소했으면 완료로 표시하지 않고 아무것도 이어가지 않습니다
        if self._is_cancelled():
            self._finish_cancelled()
            return
        rows = list(found or [])
        if not rows:
            self._found_all = []
            self.found_text.set("얼굴로 찾은 리포트가 없습니다 — 최소 길이를 낮추거나 "
                                "아나운서 얼굴 사진을 더 넣어 보세요.")
            self.status.set("찾은 구간이 없습니다.")
            try:
                if bool(self.v.get("watch").get() if self.v.get("watch") is not None else False):
                    self.app.set_auto_status("오류", "구간을 찾지 못했습니다",
                                             Path(str(self.video_path() or "")).name)
            except Exception:
                pass
            self._auto_start = False
            self._confirm_only = False
            self._job = None
            return
        slots = self.face_target_slots(len(rows))
        placed = []
        _auto_arts = []
        _auto_titles_vals = dict(getattr(self, "_auto_title_values", {}) or {})
        _auto_desc_vals = dict(getattr(self, "_seg_desc_auto", {}) or {})
        _wrote_auto = False
        self._writing_time = True
        try:
            for i in self._seg_ids():          # 먼저 비우고
                self.v[f"s{i}_on"].set(False)
                self.v[f"s{i}_start"].set("")
                self.v[f"s{i}_end"].set("")
            for rep, no in zip(rows, slots):
                rep = dict(rep)
                rep["no"] = no
                self.v[f"s{no}_on"].set(True)
                self.v[f"s{no}_start"].set(lm.fmt_clock_fine(rep["start"]))
                self.v[f"s{no}_end"].set(lm.fmt_clock_fine(rep["end"]))
                key = f"yt{no}_title"
                auto_rep = bool(rep.get("자동구간")) or \
                    getattr(self, "_found_source", "") == "자동"
                if key in self.v:
                    cur_title = self.v[key].get().strip()
                    prev_auto = _auto_titles_vals.get(int(no))
                    still_auto = bool(int(no) in getattr(self, "_auto_titles", set())
                                      and (prev_auto is None or cur_title == prev_auto))
                    if auto_rep and rep.get("제목") and (not cur_title or still_auto):
                        val = str(rep.get("제목")).strip()
                        self.v[key].set(val)
                        try:
                            self._auto_titles.add(int(no))
                            self._auto_title_values[int(no)] = val
                            _auto_titles_vals[int(no)] = val
                            _wrote_auto = True
                        except Exception:
                            pass
                    elif auto_rep and cur_title and int(no) in getattr(self, "_auto_titles", set()) \
                            and prev_auto is not None and cur_title != prev_auto:
                        # 사용자가 고친 제목 — 자동으로 보지 않고 남깁니다
                        try:
                            self._auto_titles.discard(int(no))
                            self._auto_title_values.pop(int(no), None)
                            _auto_titles_vals.pop(int(no), None)
                        except Exception:
                            pass
                    elif not cur_title:
                        self.v[key].set(rep.get("제목") or f"리포트 {rep.get('원래번호') or no}")
                art_text = str(rep.get("기사") or "").strip()
                if art_text:
                    _auto_arts.append((no, art_text, str(rep.get("설명") or "")))
                placed.append(rep)
        finally:
            self._writing_time = False
        for no, art_text, desc in _auto_arts:      # v2.3.0 — 받아쓴 내용으로 기사·설명 자동 채움
            try:
                if (not (self._articles.get(no) or "").strip()
                        or no in getattr(self, "_articles_auto", set())):
                    self.set_article(no, art_text, quiet=True, auto=True)
                    self._articles_auto_for = str(self.video_path() or "")
                    _wrote_auto = True
            except Exception:
                pass
            if desc:
                # v2.3.1 — 사용자가 고친 설명(자동 값과 다름)은 보존
                cur_desc = (getattr(self, "_seg_desc", {}) or {}).get(no)
                prev_desc = _auto_desc_vals.get(no)
                if cur_desc is None or cur_desc == prev_desc:
                    self._seg_desc[no] = desc
                    self._seg_desc_auto[no] = desc
                    _auto_desc_vals[no] = desc
                    _wrote_auto = True
                elif no in getattr(self, "_seg_desc_auto", {}):
                    self._seg_desc_auto.pop(no, None)
                    _auto_desc_vals.pop(no, None)
        if _wrote_auto:
            self._articles_auto_for = str(self.video_path() or "")
        for no in slots:
            self._update_len_from_range(no)
        self._found = placed
        self._found_all = placed
        self._update_seg_labels()
        src = getattr(self, "_found_source", "얼굴")
        head_txt = ("기사 없이 자동으로 찾은 구간" if src == "자동" else "얼굴로 찾은 리포트")
        for rep in placed:
            extra = ""
            if rep.get("시작신뢰도") is not None or rep.get("끝신뢰도") is not None:
                extra = (f" · 신뢰 시작 {float(rep.get('시작신뢰도') or 0):.2f}"
                         f"/끝 {float(rep.get('끝신뢰도') or 0):.2f}")
                if rep.get("종류"):
                    extra += f" · {rep.get('종류')}"
            self.app.log(f"  · 구간 {rep['no']}: {lm.fmt_clock_fine(rep['start'])} ~ "
                         f"{lm.fmt_clock_fine(rep['end'])} ({float(rep.get('길이') or 0):.0f}초 · "
                         f"{'자동 ' + str(rep.get('방식') or '') if src == '자동' else '얼굴'}) "
                         f"'{str(rep.get('제목') or '')[:24]}'{extra}")
            for line in (rep.get("판단근거") or []):
                self.app.log(f"      근거 — {line}")
        reviews = [rep for rep in placed if not rep.get("자동진행", True)]
        for rep in reviews:
            self.app.log(f"  ⚠ 구간 {rep.get('no')}: 검토 필요 — "
                         + " · ".join(rep.get("검토이유") or []))
        skipped = info.get("뺀구간") or []
        text = " · ".join(f"{r['no']}: {lm.fmt_clock_fine(r['start'])}~{lm.fmt_clock_fine(r['end'])}"
                          for r in placed[:5])
        if len(placed) > 5:
            text += " …"
        tail = f" · 최소 길이보다 짧아 뺨 {len(skipped)}개" if skipped else ""
        if len(rows) > len(placed):
            tail += f" · 칸이 모자라 {len(rows) - len(placed)}개는 넣지 않음"
        if reviews:
            tail += f" · 검토 필요 {len(reviews)}개(자동 업로드 보류)"
        self.found_text.set(f"{head_txt} {len(placed)}개 — {text}{tail}. "
                            "미리보기로 확인하고 [16:9 제작 시작]을 누르세요.")
        self.status.set(f"구간 {len(placed)}개를 채웠습니다.")
        if placed:
            try:
                self.pv_row.set(int(slots[0]))
                self.set_basis(int(slots[0]), "시작")
                self.set_scrub(float(placed[0]["start"]))
            except Exception:
                pass
        self._refresh_found_button()
        self.app.schedule_preview()
        job = getattr(self, "_job", None) or {}
        segments_mode = str(job.get("auto_mode") or "") == "segments"
        if placed and self._job_auto_allowed():
            self._auto_start = False
            self._job = None
            self.app.log("  · 얼굴로 구간을 찾았습니다 — 16:9 제작을 이어서 시작합니다")
            self.start(job=self._job_final_S(job))
        elif placed and (getattr(self, "_confirm_only", False) or segments_mode):
            self._auto_start = False
            self._confirm_only = False
            self._job = None
            try:
                self.app.set_auto_status("구간 찾기 완료", "확인 후 제작하세요",
                                         Path(str(self.video_path() or "")).name)
            except Exception:
                pass
            self.app.log("  · Auto ✅ 구간 찾기 완료 — 화면에서 확인한 뒤 [16:9 제작 시작]을 누르세요")
        else:
            self._job = None


    def _detect_failed(self, e):
        """받아쓰기·분석이 아예 안 됐을 때 — 이유를 화면·기록에 남기고 직접 입력을 안내 (v1.4.4)"""
        self.app.set_busy(False)
        if self._is_cancelled():
            self._finish_cancelled()
            return
        src = getattr(self, "_found_source", "기사")
        msg = str(e).strip() or repr(e)
        self.status.set("구간을 찾지 못했습니다")
        self.seg_hint.set(f"{src}로 구간을 찾지 못했습니다 — {msg}")
        self.found_text.set("원인을 확인한 뒤 다시 시도하거나, 구간 카드의 시작·끝 칸에 직접 적어 주세요.")
        self.set_auto_stage(None, "구간을 찾지 못했습니다")
        self.app.log(f"✖ {src} 구간 찾기 실패: {msg}")
        self._update_seg_labels()
        confirm_only = bool(getattr(self, "_confirm_only", False))
        if confirm_only:
            self._confirm_only = False
            self._auto_start = False
            self._job = None
            try:
                self.app.set_auto_status("오류", f"구간을 찾지 못했습니다 ({msg})",
                                         Path(str(self.video_path() or "")).name)
            except Exception:
                pass
            return
        if getattr(self, "_auto_start", False):
            # AUTO 모드는 사람이 화면을 보고 있지 않다 — 창을 띄워 멈추지 않고 기록만 남김
            self._auto_start = False
            self._job = None
            return
        self._job = None
        try:
            messagebox.showwarning(f"{src}로 구간 찾기",
                                   msg + "\n\n구간 카드의 시작·끝 칸에 직접 적을 수도 있습니다.",
                                   parent=self.app.root)
        except Exception:
            pass

    def apply_articles(self, found, dialog=True, from_rejudge=False):
        """찾은 기사/패턴 구간 → 구간 1~4 칸에 채우기 (v1.5.0 — 신뢰도·후보 목록)"""
        self.app.set_busy(False)
        if self._is_cancelled():
            self._finish_cancelled()
            return
        src = getattr(self, "_found_source", "기사")
        ok = [f for f in found if f.get("찾음")]
        self._found = ok
        self._found_i = 0
        self._writing_time = True
        try:
            for i in self._seg_ids():
                hit = next((f for f in ok if int(f["no"]) == i), None)
                if hit:
                    self.v[f"s{i}_on"].set(True)
                    self.v[f"s{i}_start"].set(lm.fmt_clock_fine(hit["start"]))
                    self.v[f"s{i}_end"].set(lm.fmt_clock_fine(hit["end"]))
                    # 길이 칸도 바로 (시작·끝에서 계산) — v1.4.2
                    self._update_len_from_range(i)
                    title = hit.get("제목") or ""
                    if title and f"yt{i}_title" in self.v and not self.v[f"yt{i}_title"].get().strip():
                        self.v[f"yt{i}_title"].set(title)
                elif any(int(f["no"]) == i and not f.get("찾음") for f in found):
                    self.v[f"s{i}_on"].set(False)
        finally:
            self._writing_time = False
        for i in self._seg_ids():          # 세 칸(시작·끝·길이)을 한 번 더 맞춤
            self._update_len_from_range(i)
        auto_run = bool(getattr(self, "_auto_start", False))
        self._found_all = list(found or [])
        self.refresh_candidates(self._found_all)
        misses = [f for f in found if not f.get("찾음")]
        review = [f for f in (found or []) if f.get("찾음") and not f.get("자동진행", True)]
        if misses and not auto_run and dialog:
            self.set_auto_stage(None, f"{len(misses)}개 구간을 찾지 못했습니다")
            try:
                CandidateDialog(self, misses)
            except Exception as e:
                self.app.log(f"  ※ 후보 창을 열지 못했습니다: {e}")
        if ok:
            self.pv_row.set(int(ok[0]["no"]))
        self._update_seg_labels()
        for f in found:      # v1.4.7 — 어디서 찾았고 왜 못 찾았는지 자세히 남깁니다
            if f.get("찾음"):
                bits = [f"{f['end'] - f['start']:.0f}초", f"일치 {float(f.get('score') or 0):.2f}"]
                if f.get("전체문장"):
                    bits.append(f"문장 {f.get('문장', 0)}/{f.get('전체문장', 0)}")
                mark = ""
                if any(f.get(k) is False for k in ("첫문장찾음", "끝문장찾음")):
                    mark = " (일부 문장만 찾음 — 미리보기로 확인하세요)"
                if f.get("시작문구") or f.get("끝문구"):
                    mark += (f" — 시작 '{f.get('시작문구') or ''}'"
                             f" → 끝 '{f.get('끝문구') or ''}'")
                self.app.log(f"  · 구간 {f['no']}: {lm.fmt_clock_fine(f['start'])} ~ {lm.fmt_clock_fine(f['end'])}"
                             f" ({' · '.join(bits)}){mark}")
                alts = [c for c in (f.get("후보") or [])
                        if abs(float(c.get("start") or 0) - float(f["start"])) > 3.0][:2]
                if alts:
                    self.app.log("      다른 후보: " + " · ".join(
                        f"{lm.fmt_clock_fine(c['start'])}({int(round(float(c.get('score') or 0) * 100))}%)"
                        for c in alts))
            else:
                cands = f.get("후보") or []
                tail = ""
                if cands:
                    tail = " · 가장 비슷한 곳 " + " · ".join(
                        f"{lm.fmt_clock_fine(c['start'])}({int(round(float(c.get('score') or 0) * 100))}%)"
                        for c in cands[:3])
                self.app.log(f"  · 구간 {f['no']}: {f.get('이유') or '찾지 못함'}{tail}")
        if ok:
            text = " · ".join(f"{f['no']}: {lm.fmt_clock_fine(f['start'])}~{lm.fmt_clock_fine(f['end'])}" for f in ok)
            tail = (f" · 검토 필요 {len(review)}개(자동 업로드 보류)" if review else "")
            self.found_text.set(f"{src}로 찾은 구간 {len(ok)}개 — {text}{tail}. "
                                f"미리보기로 확인하고 [16:9 제작 시작]을 누르세요.")
            self.status.set(f"구간 {len(ok)}개를 채웠습니다.")
            self.set_basis(int(ok[0]["no"]), "시작")
            try:
                self.set_scrub(float(ok[0]["start"]))
            except Exception:
                pass
            self._refresh_found_button()
        else:
            self.found_text.set(f"{src}와 맞는 구간을 찾지 못했습니다 — 키워드나 기사를 바꾸거나 "
                                "시간을 직접 적어 주세요.")
            self.status.set("찾은 구간이 없습니다.")
        for f in review:
            self.app.log(f"  ⚠ 구간 {f.get('no')}: 검토 필요 — "
                         + " · ".join(f.get("검토이유") or []))
        self.app.schedule_preview()
        job = getattr(self, "_job", None) or {}
        segments_mode = str(job.get("auto_mode") or "") == "segments"
        if ok and self._job_auto_allowed():
            self._auto_start = False
            self._job = None
            self.app.log("  · 기사 구간을 찾았습니다 — 16:9 제작을 이어서 시작합니다")
            self.start(job=self._job_final_S(job))
        elif ok and (getattr(self, "_confirm_only", False) or segments_mode):
            self._auto_start = False
            self._confirm_only = False
            self._job = None
            try:
                self.app.set_auto_status("구간 찾기 완료", "확인 후 제작하세요",
                                         Path(str(self.video_path() or "")).name)
            except Exception:
                pass
            self.app.log("  · Auto ✅ 구간 찾기 완료 — 화면에서 확인한 뒤 [16:9 제작 시작]을 누르세요")
        elif not ok:
            was_confirm = bool(getattr(self, "_confirm_only", False))
            self._auto_start = False
            self._confirm_only = False
            self._job = None
            if was_confirm:
                try:
                    self.app.set_auto_status("오류", "구간을 찾지 못했습니다",
                                             Path(str(self.video_path() or "")).name)
                except Exception:
                    pass
        else:
            self._job = None

    def apply_candidate(self, no, start, end):
        """후보 구간을 구간 칸에 넣기 — [이 구간 쓰기] (v1.4.4)"""
        try:
            no = int(no)
        except (TypeError, ValueError):
            return
        self._found = [f for f in (getattr(self, "_found", []) or []) if int(f.get("no", 0)) != no]
        self._writing_time = True
        try:
            self.v[f"s{no}_on"].set(True)
            self.v[f"s{no}_start"].set(lm.fmt_clock_fine(start))
            self.v[f"s{no}_end"].set(lm.fmt_clock_fine(end))
        finally:
            self._writing_time = False
        self._update_len_from_range(no)
        self._update_seg_labels()
        text = f"구간 {no} 후보 {lm.fmt_clock_fine(start)} ~ {lm.fmt_clock_fine(end)}"
        self.found_text.set(text + " 를 넣었습니다 — 미리보기로 확인하세요.")
        self.status.set(f"구간 {no} 후보를 넣었습니다.")
        self.app.log(f"  · {text} 를 넣었습니다 — 미리보기로 확인하세요.")
        try:
            self.pv_row.set(no)
            self.set_basis(no, "시작")
            self.set_scrub(float(start))
        except Exception:
            pass
        self._refresh_found_button()

    def show_duration(self):
        """영상 길이·해상도 표시 — v2.2.0 부터 ffprobe 를 백그라운드에서 (화면 멈춤 없음)

        영상을 고른 순간 화면 스레드에서 ffprobe 를 부르면 0.1~0.5초(네트워크 드라이브는 더)
        멈칫했습니다. 작업 스레드에서 읽어 큐로 화면에 반영합니다.
        """
        p = self.v["video"].get().strip()
        if not p or not Path(p).is_file():
            self.l_dur.configure(text="")
            return
        ffprobe = getattr(self.app, "ffprobe", None)
        if not ffprobe:
            self.l_dur.configure(text="길이 확인 중")
            self._total = (str(Path(p)), 0.0)
            return
        self._dur_gen = getattr(self, "_dur_gen", 0) + 1
        gen = self._dur_gen
        try:
            self.l_dur.configure(text="길이 확인 중")
        except Exception:
            pass

        def work():
            try:
                total = sm.video_duration(ffprobe, Path(p))
                size = sm.probe_size(ffprobe, Path(p)) if ffprobe else None
            except Exception:
                total, size = None, None
            try:
                self.app.q.put(("call", lambda: self._apply_duration(gen, p, total, size)))
            except Exception:
                pass

        try:
            threading.Thread(target=work, daemon=True).start()
        except Exception:
            pass

    def _apply_duration(self, gen, path, total, size):
        """백그라운드에서 읽은 길이를 화면에 반영 — 그새 영상이 바뀌었으면 버림 (v2.2.0)"""
        if gen != getattr(self, "_dur_gen", 0):
            return
        try:
            if str(self.v["video"].get().strip()) != str(path):
                return
        except Exception:
            return
        self._total = (str(Path(path)), float(total or 0.0))
        try:
            self.l_dur.configure(text=(f"길이 {sm.fmt_time(total)}" if total else "길이 확인 중")
                                 + (f" · {size[0]}x{size[1]}" if size else ""))
        except Exception:
            pass

    def video_path(self):
        p = self.v["video"].get().strip()
        return Path(p) if p and Path(p).is_file() else None

    def logos(self):
        out = []
        for i in (1, 2):
            p = self.v[f"l{i}_path"].get().strip()
            out.append(Path(p) if (p and Path(p).is_file() and self.v[f"l{i}_on"].get()) else None)
        return tuple(out)

    def settings(self):
        style = {v: k for k, v in STYLE_LABELS.items()}.get(self.v["style"].get(), "박스")
        S = lm.load_land_settings()
        segs = self.segment_settings()
        first = next((str(segs.get(f"구간{i}시작") or "") for i in range(1, NSEG_MAX + 1)
                      if segs.get(f"구간{i}사용")), "")
        try:
            first_sec = lm.parse_timecode(first) if first else 0.0
        except ValueError:
            first_sec = 0.0
        S.update({
            "출력크기": self.v["size_out"].get() or "1920x1080",
            "구간시작": first_sec,
            "구간끝": 0.0,
            "자막사용": bool(self.v["sub"].get()), "자막스타일": style,
            "글자크기": int(num(self.v["size"].get(), 24, 300, 96)),
            "글자색": self.v["color"].get().strip().lstrip("#") or "FFFFFF",
            "박스색": self.v["bar"].get().strip().lstrip("#") or "FFFFFF",
            "강조색": self.v["hi"].get().strip().lstrip("#") or "FFE400",
            "테두리두께": 14, "반응형": bool(self.v["react"].get()),
            "자막여백": num(self.v["gap"].get(), 0, 300, 56),
            "최대글자": int(num(self.v["maxchars"].get(), 8, 60, 24)),
            "모델": self.v["model"].get().strip() or "자동",
            "음성엔진": self.engine_key(),          # v1.5.5 — Whisper / Cohere 2.0 / Nano
            "유튜브공개": next((k for k, v in PRIVACY_LABELS.items() if v == self.v["privacy"].get()),
                             "private"),
            "유튜브설명": self.v["desc"].get().strip(),
            "유튜브태그": self.v["tags"].get().strip(),
            **{f"기사{i}": (self._articles.get(i) or "") for i in range(1, NSEG_MAX + 1)},
            "썸네일": getattr(self.app, "thumb_file", "") or "",
            "NLE내보내기": bool(getattr(self, "v_nle", None) and self.v_nle.get()),
        })
        # v2.0.4 — 화면에 있는 구간 줄만 덮어씁니다 (화면에 없는 9~20번 값은 그대로)
        for _i in self._seg_ids():
            S[f"구간{_i}사용"] = segs[f"구간{_i}사용"]
            S[f"구간{_i}시작"] = segs[f"구간{_i}시작"]
            S[f"구간{_i}끝"] = segs[f"구간{_i}끝"]
        # v1.5.1 — 첫 구간 오프닝 규칙도 설정.ini 에 남깁니다
        rule = self.opening_rule()
        S["첫구간규칙"] = bool(rule["켜기"])
        S["첫구간최소사용"] = bool(rule["최소사용"])
        S["첫구간최소시각"] = rule["최소시각"]
        S["첫구간시보사용"] = bool(rule["시보사용"])
        S["첫구간시보"] = rule["시보"]
        S["첫구간멘트사용"] = bool(rule["멘트사용"])
        S["첫구간멘트"] = rule["멘트"]
        # v1.5.4 — 2차 검증 옵션도 함께 저장
        rep = self.report_options()
        S["리포트검증사용"] = bool(rep["사용"])
        S["리포트최소길이"] = rep["최소"]
        S["리포트최대길이"] = rep["최대"]
        S["리포트정밀재인식"] = bool(rep["정밀"])
        # v1.5.6 — 스튜디오(앵커) 화면 경계 보정
        stu = self.studio_options()
        S["스튜디오보정"] = bool(stu["사용"])
        S["스튜디오비중"] = stu["비중"]
        S["스튜디오시작포함"] = bool(stu["시작포함"])
        # v1.5.7 — 아나운서 얼굴 인식
        face = self.face_options()
        S["얼굴인식"] = bool(face["사용"])
        S["얼굴엔진"] = face["엔진"]                       # v2.1.0 — 정밀 / 가벼움
        S["얼굴유사도"] = face["유사도가벼움"]
        S["얼굴유사도정밀"] = face["유사도정밀"]
        # v2.1.2 — 끝 화면 등록 · v2.1.3 여유
        end = self.end_options()
        S["끝화면"] = bool(end["사용"])
        S["끝화면유사도"] = end["유사도"]
        S["끝화면여유"] = end["여유"]
        # v2.0.0 — 기사 없이 얼굴만으로 찾기 · 제작 뒤 드라이브 자동 복사
        fo = self.face_only_options()
        S["얼굴단독"] = bool(fo["사용"])
        S["얼굴최소길이"] = fo["최소"]
        S["얼굴단독늘리기"] = bool(fo["늘리기"])
        # v2.0.3 — 복합 판단(중복 체크) · 파란 배경 단신
        co = self.combo_options()
        S["복합판단"] = bool(co["사용"])
        S["복합기사"] = bool(co["신호"]["기사"])
        S["복합얼굴"] = bool(co["신호"]["얼굴"])
        S["복합스튜디오"] = bool(co["신호"]["스튜디오"])
        S["복합끝멘트"] = bool(co["신호"]["끝멘트"])
        S["복합채택신호"] = co["채택신호"]
        S["파랑단신"] = bool(co["파랑단신"])
        S["단신따로자르기"] = bool(co["단신따로자르기"])
        S["단신최소길이"] = co["단신최소"]
        dr = self.drive_options()
        S["드라이브자동복사"] = bool(dr["사용"])
        S["드라이브폴더"] = dr["폴더"]
        # v1.4.0 — 쇼츠 탭의 [편집] 옵션(무음 컷·음량·출력 검증)을 함께 넘깁니다
        try:
            main = self.app.settings() if hasattr(self.app, "settings") else {}
            for k in lm.EDIT_KEYS:
                if k in main:
                    S[k] = main[k]
            for k in ("유튜브공개", "유튜브설명", "유튜브태그", "유튜브쇼츠태그"):
                if k in main:
                    S[k] = main[k]
        except Exception:
            pass
        for i in (1, 2):
            S[f"로고{i}사용"] = bool(self.v[f"l{i}_on"].get())
            S[f"로고{i}파일"] = self.v[f"l{i}_path"].get().strip()
            S[f"로고{i}크기"] = num(self.v[f"l{i}_scale"].get(), 10, 300, 100)
            S[f"로고{i}위치"] = self.v[f"l{i}_pos"].get()
            S[f"로고{i}가로"] = num(self.v[f"l{i}_x"].get(), -800, 800, 0)
            S[f"로고{i}세로"] = num(self.v[f"l{i}_y"].get(), -800, 800, 0)
        return S

    def state(self):
        out = {k: (bool(var.get()) if isinstance(var, tk.BooleanVar) else var.get())
               for k, var in self.v.items()}
        # v1.4.0 — 기사 원고(여러 줄)는 창설정.json 에 그대로 담아 둡니다
        out["articles"] = {str(i): (self._articles.get(i) or "") for i in range(1, NSEG_MAX + 1)}
        # v2.3.0 — 받아쓴 내용으로 자동 채운 기사 표시 (다음 녹화 때 지우려고)
        out["articles_auto"] = sorted(int(i) for i in (getattr(self, "_articles_auto", set()) or set()))
        out["articles_auto_for"] = str(getattr(self, "_articles_auto_for", "") or "")
        out["auto_titles"] = sorted(int(i) for i in (getattr(self, "_auto_titles", set()) or set()))
        out["auto_title_values"] = {str(k): str(v) for k, v in
                                    (getattr(self, "_auto_title_values", {}) or {}).items()}
        out["seg_desc_auto"] = {str(k): str(v) for k, v in
                                (getattr(self, "_seg_desc_auto", {}) or {}).items()}
        # v1.5.7 — 세부 옵션 접기/펴기 상태
        out["adv_open"] = bool(getattr(self, "_adv_open", False))
        return out

    def summary(self):
        S = self.settings()
        return lm.summary(S, lm.compute_layout(S, None, self.logos()), self.logos())

    # ------------------------------------------------------------ 미리보기
    def snapshot(self):
        """미리보기 스레드에 넘길 값 — Tk 변수는 화면 스레드에서만 읽습니다"""
        video = self.video_path()
        if video is None:
            raise RuntimeError("원본 영상을 고르세요")
        return {"video": video, "start": self.preview_start(),
                "logos": self.logos(), "S": self.settings()}

    def render_snapshot(self, snap, out, size):
        return lm.render_preview(self.app.ffmpeg, self.app.ffprobe, snap["video"], snap["start"],
                                 snap["logos"], snap["S"], out, size=size)

    def render_preview(self, out, size):
        return self.render_snapshot(self.snapshot(), out, size)

    # ------------------------------------------------------------ 제작
    def start(self, job=None):
        """16:9 제작 시작 — job 스냅숏을 주면 그 시점의 설정·유튜브 여부를 그대로 씁니다 (v2.3.1)"""
        video = self.video_path()
        if job is not None:
            try:
                jv = str(job.get("video") or "")
                if jv and Path(jv).is_file():
                    video = Path(jv)
            except Exception:
                pass
        if video is None:
            messagebox.showwarning("가로 영상", "원본 영상을 고르세요.")
            return
        if job is not None:
            S = dict(job.get("S") or self.settings())
        else:
            S = self.settings()
        total = sm.video_duration(self.app.ffprobe, video)
        try:
            segs = lm.enabled_segments(S, total)
        except ValueError as e:
            messagebox.showwarning("가로 영상", str(e))
            return
        if not segs:
            messagebox.showwarning("가로 영상", "자를 구간이 없습니다.\n구간을 하나 이상 켜고 시작·끝을 적어 주세요.")
            return
        # v1.5.1 — [유튜브 자동발행] 이 켜져 있으면 시작 전에 올릴 수 있는 상태인지 확인
        #   (쇼츠 탭과 같은 안내: 올릴 수 없으면 '자동발행을 끄고 파일만 저장'을 물어봅니다)
        if job is not None:
            auto_pub = bool(job.get("yt"))
        else:
            auto_pub = bool(self.v["yt"].get())
        if auto_pub and hasattr(self.app, "ensure_youtube_ready"):
            try:
                if not self.app.ensure_youtube_ready():
                    return
            except Exception as e:
                self.app.log(f"※ 유튜브 상태를 확인하지 못했습니다: {e}")
            if job is None:
                auto_pub = bool(self.v["yt"].get())     # 안내에서 끄셨으면 다시 읽음
        try:
            lm.save_land_settings(S)
        except Exception as e:
            self.app.log(f"※ 설정.ini 에 저장하지 못했습니다: {e}")
        if job is not None and str(job.get("out") or "").strip():
            out_dir = Path(str(job.get("out")).strip())
        else:
            out_dir = Path(self.v["out"].get().strip() or sm.완성)
        out_dir.mkdir(parents=True, exist_ok=True)
        self.app.stop_flag.clear()
        self.app.set_busy(True, "16:9 제작 · 유튜브 업로드 중…" if auto_pub else "16:9 제작 중…")
        self.status.set(f"제작 중… (구간 {len(segs)}개)")
        self.app.log(f"━━ 16:9 제작 시작: {video.name} · 구간 {len(segs)}개 → {out_dir}")
        self.set_auto_stage("구간 자르기 중", f"{video.name} · 구간 {len(segs)}개")
        # v2.1.9 — 작업 스레드는 Tk 변수를 직접 읽지 않습니다. 화면 값은 여기서 다 읽어 둡니다.
        snap = self._work_snapshot(video=video, out_dir=out_dir)
        logos = snap["logos"]

        def work():
            try:
                made = lm.make_landscape_segments(
                    self.app.ffmpeg, self.app.ffprobe, video, out_dir, S, logos,
                    segments=segs, progress=lambda m: self.app.q.put(f"  {m}"),
                    should_stop=self.app.stop_flag.is_set)
                if self.app.stop_flag.is_set():
                    # v2.3.1 — 취소된 작업은 썸네일·드라이브·유튜브 업로드로 이어가지 않습니다
                    self.app.q.put("  중지했습니다.")
                    self.app.q.put(("call", lambda: self.done(made, [])))
                    return
                if not made:
                    self.app.q.put("  중지했습니다.")
                    self.app.q.put(("call", lambda: self.done([], [])))
                    return
                self.ensure_thumbnails(made, snap=snap)
                if self.app.stop_flag.is_set():
                    self.app.q.put("  중지했습니다.")
                    self.app.q.put(("call", lambda: self.done(made, [])))
                    return
                if auto_pub:            # 화면 변수는 여기서 읽지 않습니다 (시작할 때 값을 담아 둠)
                    self.app.q.put(("call", lambda: self.set_auto_stage("업로드 중",
                                                                       f"구간 {len(made)}개")))
                # v2.0.0 — 켜져 있으면 제작이 끝난 MP4 를 드라이브로 먼저 복사합니다
                drive_ups = self.copy_to_drive(made, S) if S.get("드라이브자동복사") else []
                if self.app.stop_flag.is_set():
                    self.app.q.put("  중지했습니다.")
                    self.app.q.put(("call", lambda: self.done(made, [])))
                    return
                ups = self.upload_made(made, S, snap=snap) if auto_pub else []
                self.app.q.put(("call", lambda: self.done(made, ups, drive_ups)))
            except Exception as e:
                self.app.q.put(f"✖ 실패: {e}")
                self.app.q.put(("call", lambda: self.done([], [])))

        threading.Thread(target=work, daemon=True).start()

    def _work_snapshot(self, video=None, out_dir=None):
        """제작 작업 스레드에 넘길 화면 값 — Tk 변수는 화면 스레드에서 여기서 읽습니다 (v2.1.9)

        ensure_thumbnails · upload_made · _hold_for_review 는 이 dict 만 봅니다.
        """
        snap = {"video": None, "out": "", "logos": (None, None), "l1_scale": 100.0,
                "total": 0.0, "yt": {}, "common_thumb": "", "flags": {},
                "seg_desc": {},
                "gate": bool(getattr(self, "_gate_upload", False))}
        try:
            v = video if video is not None else self.video_path()
            snap["video"] = Path(v) if (v is not None and Path(v).is_file()) else None
        except Exception:
            snap["video"] = None
        try:
            snap["out"] = str(out_dir) if out_dir is not None else self.v["out"].get().strip()
        except Exception:
            snap["out"] = ""
        try:
            snap["logos"] = self.logos()
        except Exception:
            snap["logos"] = (None, None)
        try:
            snap["l1_scale"] = float(self.v["l1_scale"].get() or 100)
        except Exception:
            snap["l1_scale"] = 100.0
        try:
            snap["total"] = self.video_total()
        except Exception:
            snap["total"] = 0.0
        try:
            snap["common_thumb"] = getattr(self.app, "thumb_file", "") or ""
        except Exception:
            snap["common_thumb"] = ""
        try:
            snap["yt"] = {no: self.seg_youtube(no) for no in range(1, NSEG + 1)}
        except Exception:
            snap["yt"] = {}
        try:
            snap["flags"] = self._auto_flags()
        except Exception:
            snap["flags"] = {}
        try:
            snap["seg_desc"] = dict(getattr(self, "_seg_desc", {}) or {})
        except Exception:
            snap["seg_desc"] = {}
        return snap

    def seg_youtube(self, no):
        """구간 번호 → (유튜브 제목, 썸네일 경로). 비어 있으면 ('', '')."""
        try:
            no = int(no)
        except (TypeError, ValueError):
            no = 1
        no = no if 1 <= no <= NSEG else 1
        tv = self.v.get(f"yt{no}_title")
        hv = self.v.get(f"yt{no}_thumb")
        title = (tv.get() if tv is not None else "").strip()
        thumb = (hv.get() if hv is not None else "").strip()
        if thumb and not Path(thumb).is_file():
            thumb = ""
        return title, thumb

    def upload_plan(self, item, snap=None):
        """구간 하나를 올릴 때 쓸 (제목, 썸네일) — 구간별 값이 비면 공통 값

        v1.2.3 — 구간 1~4 마다 제목·썸네일을 따로 지정할 수 있습니다.
        제목이 비면 예전처럼 파일 이름(path.stem), 썸네일이 비면 [썸네일 제작] 탭의 공통 썸네일.
        v2.1.9 — snap 을 주면 작업 스레드에서 Tk 변수를 읽지 않고 그 값만 씁니다.
        """
        no = int(item.get("no") or 1)
        if snap is not None:
            title, thumb = (snap.get("yt") or {}).get(no, ("", ""))
            common = snap.get("common_thumb", "") or ""
        else:
            title, thumb = self.seg_youtube(no)
            common = getattr(self.app, "thumb_file", "") or ""
        if common and not Path(common).is_file():
            common = ""
        if item.get("thumb"):
            return {"title": title or Path(item["path"]).stem, "thumbnail": item["thumb"]}
        return {"title": title or Path(item["path"]).stem,
                "thumbnail": thumb or common}

    def ensure_thumbnails(self, made, snap=None):
        """v1.4.0 — 구간 썸네일을 따로 고르지 않았으면 '첫 화면 + 뉴스 2줄 민트형'으로 만듭니다.

        만든 파일은 <완성>/썸네일/<영상이름>_썸네일.jpg 에 남아 업로드·미리보기에 바로 쓰입니다.
        v2.1.9 — 작업 스레드에서는 snap(화면 스레드에서 읽어 둔 값)만 씁니다.
        """
        if snap is not None:
            video = snap.get("video")
            if video is not None and not Path(video).is_file():
                video = None
        else:
            video = self.video_path()
        if not made or video is None:
            return made
        if snap is not None:
            base_out = Path(str(snap.get("out") or "").strip() or sm.완성)
            logos = tuple(snap.get("logos") or (None, None))
            l1_scale = snap.get("l1_scale", 100)
            total = snap.get("total", 0.0)
        else:
            base_out = Path(self.v["out"].get().strip() or sm.완성)
        out_dir = base_out / "썸네일"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self.app.q.put(f"  ※ 썸네일 폴더를 만들지 못했습니다: {e}")
            return made
        logo = None
        try:
            if snap is not None:
                first = logos[0] if logos else None
                scale = float(l1_scale or 100)
            else:
                first = self.logos()[0]
                scale = float(self.v["l1_scale"].get() or 100) if first else 100.0
            if first:
                logo = {"on": True, "path": str(first), "pos": "좌상단",
                        "scale": scale, "dx": 0, "dy": 0}
        except Exception:
            logo = None
        for item in made:
            plan = self.upload_plan(item, snap=snap)
            if plan.get("thumbnail"):
                item["thumb"] = plan["thumbnail"]      # 이미 고른 썸네일이 있으면 그대로
                continue
            stem = Path(item["path"]).stem
            out = out_dir / f"{stem}_썸네일.jpg"
            frame = out_dir / f".{stem}_frame.png"
            try:
                lm.extract_frame(self.app.ffmpeg, video, float(item.get("start") or 0.0),
                                 frame, size=(1280, 720),
                                 total=(total if snap is not None else self.video_total()))
                tm.news_thumb_from_frame(frame, plan["title"], out, logo=logo)
                try:
                    frame.unlink()
                except OSError:
                    pass
                item["thumb"] = str(out)
                self.app.q.put(f"  · 썸네일 자동 생성: {out.name}")
            except Exception as e:
                self.app.q.put(f"  ※ 썸네일을 만들지 못했습니다({stem}): {e}")
        return made

    def _auto_flags(self):
        """구간 번호 → (자동 진행 가능?, 검토 이유) — 마지막 기사 찾기 결과 (v1.5.0)"""
        out = {}
        for f in (getattr(self, "_found_all", None) or []):
            try:
                no = int(f.get("no"))
            except (TypeError, ValueError):
                continue
            if not f.get("찾음"):
                continue
            out[no] = (bool(f.get("자동진행", True)), list(f.get("검토이유") or []))
        return out

    def _hold_for_review(self, item, why, S, snap=None):
        """자동 업로드에서 빼고 '검토 필요' 목록에 남기기 (v1.5.0)"""
        video = snap.get("video") if snap is not None else self.video_path()
        plan = self.upload_plan(item, snap=snap)
        entry = {"영상": str(video) if video else "", "no": item.get("no"),
                 "start": item.get("start"), "end": item.get("end"),
                 "제목": plan.get("title") or Path(item["path"]).stem,
                 "썸네일": plan.get("thumbnail") or "",
                 "파일": str(item["path"]), "이유": list(why or []),
                 "남긴시각": time.strftime("%Y-%m-%d %H:%M")}
        try:
            lm.add_review([entry])
        except Exception as e:
            self.app.q.put(f"  ※ 검토 목록에 남기지 못했습니다: {e}")
        return entry

    def upload_made(self, made, S, snap=None):
        """만든 구간들을 유튜브에 차례로 — 한 구간이 실패해도 나머지 구간은 계속 올립니다

        v1.5.0 — 신뢰도가 낮은 구간은 올리지 않고 '검토 필요' 목록으로 넘깁니다.
        v1.5.1 — Auto 모드뿐 아니라 **[제작 시작]을 눌러 만든 경우에도** 기사로 찾은 구간의
                 신뢰도가 낮으면 검토 목록으로 넘깁니다(통과 구간·직접 적은 시각은 바로 올림).
        v2.1.9 — 작업 스레드에서는 snap(화면 스레드에서 읽어 둔 값)만 씁니다.
        """
        ups = []
        if snap is not None:
            flags = dict(snap.get("flags") or {})
            gate = bool(snap.get("gate", False))
        else:
            flags = self._auto_flags()
            gate = bool(getattr(self, "_gate_upload", False))
        allow_low = bool(S.get("검토낮아도올리기"))
        held = []
        for item in made or []:
            if self.app.stop_flag.is_set():
                break
            plan = self.upload_plan(item, snap=snap)
            title, thumb = plan["title"], plan["thumbnail"]
            try:
                no = int(item.get("no"))
            except (TypeError, ValueError):
                no = None
            ok_conf, why = flags.get(no, (True, []))
            if flags and not ok_conf and not allow_low:
                # v1.5.1 — 기사로 찾은 구간의 신뢰도가 낮으면 **수동 제작이어도** 검토 목록으로.
                #   (통과 구간·직접 적은 시각·쇼츠는 그대로 올립니다)
                reason = " · ".join(why) or "신뢰도가 낮습니다"
                held.append(self._hold_for_review(item, why, S, snap=snap))
                self.app.q.put(f"  ⏸ 구간 {no}: 자동 업로드 보류 — {reason} "
                               f"(파일은 완성 폴더에 있고, 유튜브 탭에서 확인 후 올릴 수 있습니다)")
                continue
            self.app.q.put(f"  ▶ 유튜브 업로드 중… {item['path'].name} (#Shorts 태그 없이)")
            try:
                desc = S.get("유튜브설명", "") or ((snap or {}).get("seg_desc") or {}).get(no, "")
                res = yu.upload_video(str(item["path"]), title=title,
                                      description=desc,
                                      tags=S.get("유튜브태그", ""),
                                      privacy=S.get("유튜브공개", "private"), category="22",
                                      add_shorts=False,
                                      thumbnail=(thumb if thumb else None),
                                      base=sm.BASE)
                ups.append(res if isinstance(res, dict) else {"ok": bool(res)})
            except Exception as ue:
                ups.append({"ok": False, "error": str(ue), "path": str(item["path"]),
                            "title": title})
                self.app.q.put(f"  ✖ 업로드 실패({item['path'].name}): {ue} — 다음 구간으로 넘어갑니다")
        if held:
            self.app.q.put(f"  · 검토 필요 {len(held)}개 — 유튜브 연결 탭에서 [확인 후 업로드] 또는 "
                           f"[제외]로 처리하세요")
            self.app.q.put(("call", lambda: self.app.refresh_review_list()))
        self._gate_upload = False
        return ups

    def done(self, made, uploads, drive=None):
        drive = list(drive or [])
        cancelled = self._is_cancelled()
        self._job = None
        # v1.5.1 — AUTO 모드면 결과를 AUTO 바·상태 줄·진행 기록에 남기고 다시 대기로
        # v2.3.1 — 취소·실패 작업은 ‘완료’로 표시하지 않습니다
        try:
            if bool(self.v["watch"].get()):
                if cancelled:
                    self.app.set_auto_status("취소", "사용자가 취소했습니다",
                                             Path(str(self.video_path() or "")).name)
                    self.app.set_busy(False)
                    return
                ok = sum(1 for u in (uploads or []) if u.get("ok"))
                bad = len(uploads or []) - ok
                tail = (f"저장 {len(made or [])}개" if made else "저장된 파일 없음")
                if uploads:
                    tail += f" · 업로드 성공 {ok} · 실패 {bad}"
                if drive:
                    tail += " · " + gd.summary_line(drive)
                if not made:
                    self.app.set_auto_status("오류", tail)
                elif uploads and ok == 0:
                    self.app.set_auto_status("오류", "업로드 실패 — " + tail)
                elif uploads and bad > 0:
                    self.app.set_auto_status("오류", "일부 업로드 실패 — " + tail)
                else:
                    self.app.set_auto_status("완료", tail)
                self.app.set_busy(False)
                return
        except Exception:
            pass
        self.set_auto_stage("감시 중", "")
        self.app.set_busy(False)
        made = list(made or [])
        if cancelled:
            self.status.set("취소했습니다 — 완료하지 않았습니다.")
            self.app.log("  · 중지했습니다 — 완료로 표시하지 않습니다")
            return
        if made:
            if len(made) == 1:
                self.status.set(f"완료: {made[0]['path']}")
            else:
                self.status.set("완료: " + " · ".join(p["path"].name for p in made))
            for item in made:
                self.app.log(f"  ✔ 저장: {item['path']}")
            self.app.v_status.set("16:9 완료")
            self.app.refresh_finished()
            try:
                self.app.open_output_folder(quiet=True)
            except Exception:
                pass
        else:
            self.status.set("제작을 마치지 못했습니다 — 진행 기록을 확인하세요.")
        for up in (uploads or []):
            if up.get("ok"):
                self.app.log(f"  ✔ 유튜브 업로드: {up.get('url')}")
            else:
                self.app.log(f"  ✖ 유튜브 업로드 실패: {up.get('error')}")
        if uploads:
            ok_n = sum(1 for u in uploads if u.get("ok"))
            bad_n = len(uploads) - ok_n
            self.app.log(f"  · 유튜브 업로드 결과: 성공 {ok_n} · 실패 {bad_n}"
                         + (" — 실패한 구간의 파일은 완성 폴더에 그대로 있습니다" if bad_n else ""))
        # v2.0.0 — 드라이브 복사 결과
        if drive:
            ok_n = sum(1 for u in drive if u.get("ok"))
            self.app.log(f"  · {gd.summary_line(drive)}")
            for u in drive:
                if u.get("ok"):
                    self.app.log(f"  ✔ 드라이브 복사: {Path(u.get('path') or '').name}"
                                 + (f" → {u.get('link')}" if u.get("link") else ""))
                else:
                    self.app.log(f"  ✖ 드라이브 복사 실패: {u.get('error')}")
            try:
                self.status.set(self.status.get() + f" · 드라이브 {ok_n}/{len(drive)}")
            except Exception:
                pass
            self.refresh_drive_note()


# v1.5.1 — 썸네일 기본 글꼴: 눈에 띄는 배달의민족 주아체(없으면 검은고딕·도현 같은 굵은 글꼴)
FONT_PREFER = ("주아", "BMJUA", "JUA", "검은고딕", "BlackHanSans", "도현", "DoHyeon",
               "배민", "베이글", "프리텐다드", "SUIT", "나눔고딕")


def default_thumb_font(fonts):
    """{이름: 경로} → 기본으로 고를 글꼴 이름 (v1.5.1)"""
    fonts = fonts or {}
    if not fonts:
        return ""
    for want in FONT_PREFER:
        for name, path in fonts.items():
            if want.lower() in str(name).lower() or want.lower() in str(path).lower():
                return name
    return next(iter(fonts))


class ThumbnailPanel(tk.Frame):
    """썸네일 제작 탭 — 장면 고르기 · 템플릿 17종 · 글자 · 모델 · 저장"""

    def __init__(self, master, app, state=None):
        super().__init__(master, bg=BG)
        self.app = app
        st = dict(state or {})
        self._st = st
        S = sm.load_settings()
        self.v = {
            "kind": tk.StringVar(value=st.get("kind", "video")),
            "source": tk.StringVar(value=st.get("source", app.v_video.get() or "")),
            "frame": tk.StringVar(value=st.get("frame", "")),
            "template": tk.StringVar(value=st.get("template", tm.DEFAULT_TEMPLATE)),
            "title": tk.StringVar(value=st.get("title", "제목을 적어 주세요")),
            # v1.5.1 — 제목 1줄·2줄을 따로 적습니다 (늘 두 줄로 들어가는데 나누는 칸이 없어 밀리던 문제)
            "title1": tk.StringVar(value=""), "title2": tk.StringVar(value=""),
            "subtitle": tk.StringVar(value=st.get("subtitle", "")),
            "badge": tk.StringVar(value=st.get("badge", "속보")),
            "accent": tk.StringVar(value=st.get("accent", "FF2B2B")),
            "fontkey": tk.StringVar(value=st.get("fontkey", "")),
            "tsize": tk.StringVar(value=st.get("tsize", "100")),
            "tcol1": tk.StringVar(value=st.get("tcol1", "")),
            "tcol2": tk.StringVar(value=st.get("tcol2", "")),
            "ocol": tk.StringVar(value=st.get("ocol", "")),
            "owidth": tk.StringVar(value=st.get("owidth", "")),
            "pip": tk.BooleanVar(value=bool(st.get("pip", True))),
            "cutout": tk.BooleanVar(value=bool(st.get("cutout", False))),
            "format": tk.StringVar(value=st.get("format", "PNG")),
            "custom": tk.StringVar(value=st.get("custom", "")),
            "aiprompt": tk.StringVar(value=st.get("aiprompt", "")),
        }
        self.ai_status = tk.StringVar(value="")
        for i in (1, 2):
            self.v[f"l{i}_on"] = tk.BooleanVar(value=bool(st.get(f"l{i}_on", False)))
            self.v[f"l{i}_path"] = tk.StringVar(value=st.get(f"l{i}_path", ""))
            self.v[f"l{i}_scale"] = tk.StringVar(value=st.get(f"l{i}_scale",
                                                              "%g" % tm.LOGO_DEFAULT_SCALE[i - 1]))
            self.v[f"l{i}_pos"] = tk.StringVar(value=st.get(f"l{i}_pos", tm.LOGO_DEFAULT_POS[i - 1]))
            self.v[f"l{i}_x"] = tk.StringVar(value=st.get(f"l{i}_x", "0"))
            self.v[f"l{i}_y"] = tk.StringVar(value=st.get(f"l{i}_y", "0"))
        self.cands = []
        self.cand_imgs = []
        self.cut_img = None
        self.status = tk.StringVar(value="영상이나 사진을 고르고 [장면 뽑기] → 템플릿을 고르세요.")
        self._tpl_imgs = {}
        fonts = getattr(app, "fonts", {}) or {}
        if not self.v["fontkey"].get() and fonts:
            # v1.5.1 — 기본 글꼴은 눈에 띄는 **배달의민족 주아체**(없으면 첫 글꼴)
            self.v["fontkey"].set(default_thumb_font(fonts))
        if not (st.get("title1") or st.get("title2")):
            _old_title = str(st.get("title") or "").strip()
            if _old_title and _old_title != "제목을 적어 주세요":
                _parts = tm.split_title_lines(_old_title, 2)
                self.v["title1"].set(_parts[0] if _parts else "")
                self.v["title2"].set(_parts[1] if len(_parts) > 1 else "")
            else:
                self.v["title1"].set(_old_title or "제목을 적어 주세요")
        self._custom_items = []
        self._render_busy = False
        self._build()
        self._watch()
        self._restore_custom()

    # ------------------------------------------------------------ 화면
    def _build(self):
        v = self.v
        b = card(self, "사진·영상", "영상이면 장면을 골라 썸네일로")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 4))
        ttk.Button(row, text="🎬 영상 고르기", command=self.pick_video).pack(side="left")
        ttk.Button(row, text="🖼 사진 고르기", command=self.pick_photo).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="✨ 장면 뽑기", command=self.extract).pack(side="left", padx=(8, 0))
        ttk.Entry(b, textvariable=v["source"], font=F_INPUT).grid(row=1, column=0, columnspan=3,
                                                                  sticky="ew", pady=4)
        self.l_frame = tk.Label(b, text="고른 장면: 없음 (원본 사진을 그대로 씁니다)", bg=CARD,
                                fg=MUTED, font=F_SMALL, anchor="w")
        self.l_frame.grid(row=2, column=0, columnspan=3, sticky="ew")
        self.grid_holder = tk.Frame(b, bg=CARD)
        self.grid_holder.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 2))

        b = card(self, f"템플릿 {len(tm.TEMPLATES)}종", "누르면 바로 미리보기에 적용")
        self.tpl_holder = tk.Frame(b, bg=CARD)
        self.tpl_holder.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.l_custom = tk.Label(b, text="⭐ 내 템플릿", bg=CARD, fg=HEAD, font=F_HEAD, anchor="w")
        self.l_custom.grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 2))
        self.custom_holder = tk.Frame(b, bg=CARD)
        self.custom_holder.grid(row=2, column=0, columnspan=3, sticky="ew")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Button(row, text="⭐ 지금 설정을 내 템플릿으로 저장",
                   command=self.save_custom).pack(side="left")
        ttk.Button(row, text="🗑 고른 내 템플릿 삭제",
                   command=self.delete_custom).pack(side="left", padx=(8, 0))
        self.l_custom_state = tk.Label(b, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                       justify="left", wraplength=440)
        self.l_custom_state.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        # 지금 고른 템플릿에 '어느 칸에 무엇을 적는지' 안내 — v1.2.2
        self.l_tpl_hint = tk.Label(b, text="", bg=CARD, fg=ACCENT, font=F_SMALL, anchor="w",
                                   justify="left", wraplength=440)
        self.l_tpl_hint.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        self._fill_templates()
        self.tpl_holder.bind("<Configure>", lambda _e: self._grid_cells(), add="+")

        b = card(self, "글자·색", "제목은 1줄·2줄을 따로 — 두 줄이 함께 크기에 맞춰집니다")
        # v1.5.1 — 제목 1줄·2줄 **분리 입력칸** (늘 두 줄인데 나누는 칸이 없어 옆으로 밀리던 문제)
        label(b, 0, "제목 1줄")
        self.e_title1 = ttk.Entry(b, textvariable=v["title1"], font=F_INPUT)
        self.e_title1.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
        label(b, 1, "제목 2줄")
        self.e_title2 = ttk.Entry(b, textvariable=v["title2"], font=F_INPUT)
        self.e_title2.grid(row=1, column=1, columnspan=2, sticky="ew", pady=4)
        self.l_title_fit = tk.Label(b, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                    justify="left")
        self.l_title_fit.grid(row=2, column=0, columnspan=3, sticky="ew")
        for _var in (v["title1"], v["title2"]):
            _var.trace_add("write", lambda *_a: self._sync_title_fit())
        self._sync_title_fit()
        label(b, 3, "부제")
        ttk.Entry(b, textvariable=v["subtitle"], font=F_INPUT).grid(row=3, column=1, columnspan=2,
                                                                     sticky="ew", pady=4)
        label(b, 4, "배지")
        ttk.Entry(b, textvariable=v["badge"], font=F_INPUT).grid(row=4, column=1, columnspan=2,
                                                                  sticky="ew", pady=4)
        row = tk.Frame(b, bg=CARD)
        row.grid(row=5, column=0, columnspan=3, sticky="ew", pady=4)
        tk.Label(row, text="강조색", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Button(row, text="색 고르기", command=lambda: ask_color(self, v["accent"], "강조색")).pack(
            side="left", padx=(8, 4))
        self.sw = tk.Label(row, text="   ", bg="#" + (v["accent"].get() or "FF2B2B"), relief="solid",
                           bd=1, width=3)
        self.sw.pack(side="left")
        v["accent"].trace_add("write", lambda *_a: self._swatch())
        tk.Label(row, text="글꼴", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left", padx=(16, 0))
        fonts = getattr(self.app, "fonts", {}) or {}
        keys = list(fonts)
        self.cb_font = ttk.Combobox(row, textvariable=v["fontkey"], values=keys, width=18,
                                    state="readonly", font=F_BODY)
        self.cb_font.pack(side="left", padx=(6, 0))
        if keys and not v["fontkey"].get():
            v["fontkey"].set(default_thumb_font(fonts))       # v1.5.1 — 기본 배달의민족 주아체

        row = tk.Frame(b, bg=CARD)
        row.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(8, 3))
        tk.Label(row, text="제목 크기", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Spinbox(row, from_=60, to=160, increment=5, width=5, textvariable=v["tsize"],
                    font=F_INPUT).pack(side="left", padx=(6, 1))
        tk.Label(row, text="%", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left", padx=(0, 14))
        tk.Label(row, text="외곽선 굵기", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Spinbox(row, from_=0, to=40, increment=1, width=4, textvariable=v["owidth"],
                    font=F_INPUT).pack(side="left", padx=(6, 0))
        uw.BigCheck(row, text="화면 상자(PIP)", variable=v["pip"], bg=CARD, fg=TEXT,
                    font=F_SMALL, pady=1).pack(side="left", padx=(12, 0))

        def color_row(r, key, text):
            line = tk.Frame(b, bg=CARD)
            line.grid(row=r, column=0, columnspan=3, sticky="ew", pady=2)
            tk.Label(line, text=text, bg=CARD, fg=TEXT, font=F_BOLD, width=8,
                     anchor="w").pack(side="left")
            ttk.Entry(line, textvariable=v[key], width=9, font=F_INPUT).pack(side="left", padx=(4, 4))
            ttk.Button(line, text="색 고르기",
                       command=lambda: ask_color(self, v[key], text)).pack(side="left")
            ttk.Button(line, text="기본", width=5,
                       command=lambda: v[key].set("")).pack(side="left", padx=(4, 0))
            sw = tk.Label(line, text="   ", bg="#dfe6f0", relief="solid", bd=1, width=3)
            sw.pack(side="left", padx=(8, 0))
            v[key].trace_add("write", lambda *_a, sw=sw, key=key: self._swatch2(sw, v[key].get()))
            self._swatch2(sw, v[key].get())

        color_row(7, "tcol1", "1줄 글자")
        color_row(8, "tcol2", "2줄 글자")
        color_row(9, "ocol", "외곽선")
        hint(b, 10, "색을 비우면 템플릿 기본 색을 씁니다(1줄·2줄 색은 모든 템플릿에 적용). "
                    "[뉴스 2줄 민트형]은 흰색+민트, [핫이슈 PIP형]은 흰색+노랑이 기본입니다.")

        b = card(self, "로고 2개", "위치 6가지 + 가로·세로 미세 이동(px) — 가로 영상과 같은 방식")
        for i in (1, 2):
            top = tk.Frame(b, bg=CARD)
            top.grid(row=(i - 1) * 3, column=0, columnspan=3, sticky="ew",
                     pady=(0 if i == 1 else 12, 2))
            uw.BigCheck(top, text=f"로고 {i} 사용", variable=v[f"l{i}_on"], bg=CARD, fg=TEXT,
                        font=F_BOLD).pack(side="left")
            ttk.Entry(top, textvariable=v[f"l{i}_path"], font=F_INPUT).pack(
                side="left", fill="x", expand=True, padx=(10, 6))
            ttk.Button(top, text="찾기", width=6,
                       command=lambda i=i: self.pick_logo(i)).pack(side="left")
            ttk.Button(top, text="✕", width=3,
                       command=lambda i=i: v[f"l{i}_path"].set("")).pack(side="left", padx=(4, 0))
            row = tk.Frame(b, bg=CARD)
            row.grid(row=(i - 1) * 3 + 1, column=0, columnspan=3, sticky="ew", pady=(0, 2))
            tk.Label(row, text="크기%", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=10, to=300, increment=5, width=6,
                        textvariable=v[f"l{i}_scale"], font=F_INPUT).pack(side="left", padx=(4, 12))
            tk.Label(row, text="위치", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Combobox(row, textvariable=v[f"l{i}_pos"], values=list(tm.LOGO_POSITIONS), width=9,
                         state="readonly", font=F_BODY).pack(side="left", padx=(4, 12))
            tk.Label(row, text="가로", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=-800, to=800, increment=10, width=6,
                        textvariable=v[f"l{i}_x"], font=F_INPUT).pack(side="left", padx=(4, 10))
            tk.Label(row, text="세로", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=-800, to=800, increment=10, width=6,
                        textvariable=v[f"l{i}_y"], font=F_INPUT).pack(side="left", padx=(4, 0))
        hint(b, 6, "로고는 1280x720 썸네일 위에 얹혀 저장 파일에도 그대로 들어갑니다. "
                   "‘사용’을 켜고 그림을 골라야 보입니다(가로 30%·세로 22% 틀 안에 비율 그대로).")

        b = card(self, "모델", "누끼·AI 배경은 이 PC 안에서만 — 설치 전에도 프레임·템플릿은 바로")
        self.l_model = tk.Label(b, text="", bg=CARD, fg=HEAD, font=F_BOLD, anchor="w",
                                justify="left", wraplength=430)
        self.l_model.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 2))
        row = tk.Frame(b, bg=CARD)
        row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 4))
        ttk.Button(row, text="🔧 모델 선택·설치 (누끼 · AI 배경)", command=self.open_models).pack(side="left")
        tk.Label(row, text="← 지금 쓰는 모델을 바꾸는 곳", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(8, 0))
        uw.BigCheck(b, text="누끼 따기 (인물 배경 지우기 — rembg 설치 필요)", variable=v["cutout"],
                    bg=CARD, fg=TEXT, font=F_BODY).grid(row=2, column=0, columnspan=3, sticky="w",
                                                       pady=(6, 0))
        hint(b, 3, "누끼는 [인물 누끼 팝업] 템플릿에서 크게 보입니다. 설치가 안 되어 있으면 사진을 그대로 씁니다. "
                   "누끼는 미리보기를 그리는 동안에만(백그라운드에서) 따므로 화면이 멈추지 않습니다.")
        self.refresh_model()

        b = card(self, "AI 배경 그림", "SDXL-Turbo — 글(prompt)로 배경 그림을 만듭니다")
        label(b, 0, "그림 설명")
        ttk.Entry(b, textvariable=v["aiprompt"], font=F_INPUT).grid(row=0, column=1, columnspan=2,
                                                                    sticky="ew", pady=4)
        row = tk.Frame(b, bg=CARD)
        row.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(2, 2))
        self.b_ai = ttk.Button(row, text="🎨 배경 그림 만들기", command=self.make_ai_background)
        self.b_ai.pack(side="left")
        # v1.2.3 — SDXL-Turbo 는 GPU 가 없으면 한 장에 몇십 분이 걸립니다.
        #   CPU 전용 PC 에서는 버튼을 누를 수 없게 하고 이유를 보여 줍니다(기능 삭제 아님).
        self._ai_ok = bool(sm.has_fast_gpu())
        if not self._ai_ok:
            try:
                self.b_ai.configure(state="disabled")
            except Exception:
                pass
            self.ai_status.set("NVIDIA GPU 또는 Apple Silicon 맥에서만 사용 가능합니다")
        tk.Label(row, textvariable=self.ai_status, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left", wraplength=300).pack(side="left", padx=(10, 0))
        hint(b, 2, "만든 그림은 썸네일 사진으로 바로 들어갑니다(영상 위에 놓을 배경으로도 쓸 수 있습니다). "
                   "처음에는 [모델 선택·설치]에서 2번(SDXL-Turbo, 약 7GB)을 받아야 하고, NVIDIA GPU나 "
                   "맥(Apple Silicon)에서 빠릅니다. 예) 비 오는 밤 도시 거리, 파란 네온"
                   + ("" if getattr(self, "_ai_ok", True)
                      else "\n※ 이 PC 에는 NVIDIA GPU / Apple Silicon 이 없어 AI 배경 그림을 쓸 수 없습니다."))

        b = card(self, "저장", "1280x720 · 유튜브 썸네일 규격")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=2)
        tk.Label(row, text="형식", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Combobox(row, textvariable=v["format"], values=["PNG", "JPG"], width=6, state="readonly",
                     font=F_BODY).pack(side="left", padx=(6, 16))
        ttk.Button(row, text="💾 썸네일 저장", command=self.save).pack(side="left")
        ttk.Button(row, text="📺 유튜브 썸네일로 지정", command=self.set_for_upload).pack(
            side="left", padx=(8, 0))
        # v1.2.3 — 만든 썸네일을 16:9 구간 1~4 중 하나의 올리기 썸네일로 바로 꽂기
        row2 = tk.Frame(b, bg=CARD)
        row2.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        tk.Label(row2, text="16:9 구간", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        self.v["seg_target"] = tk.StringVar(value=getattr(self, "_st", {}).get("seg_target", SEG_TARGET_COMMON))
        ttk.Combobox(row2, textvariable=self.v["seg_target"], values=SEG_TARGETS, width=14,
                     state="readonly", font=F_BODY).pack(side="left", padx=(6, 8))
        ttk.Button(row2, text="📌 이 구간 썸네일로 꽂기",
                   command=self.set_segment_thumb).pack(side="left")
        tk.Label(b, textvariable=self.status, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left", wraplength=440).grid(row=2, column=0, columnspan=3, sticky="ew",
                                                      pady=(6, 0))

    def _swatch(self):
        try:
            self.sw.configure(bg="#" + (self.v["accent"].get().strip().lstrip("#") or "FF2B2B"))
        except Exception:
            pass
    def _swatch2(self, sw, value):
        """빈 값이면 '기본' 표시(희색), 아니면 그 색"""
        try:
            h = (value or "").strip().lstrip("#")
            sw.configure(bg="#" + h if len(h) == 6 else "#dfe6f0")
        except Exception:
            pass

    def _fill_templates(self):
        """템플릿 17종 + ⭐ 내 템플릿 — 누르면 바로 적용"""
        for w in self.tpl_holder.winfo_children():
            w.destroy()
        for w in self.custom_holder.winfo_children():
            w.destroy()
        self._tpl_cells = {}
        self._base_list = []
        self._custom_list = []
        cur_t = self.v["template"].get()
        cur_c = self.v["custom"].get().strip()
        # 고해상도(4K 250%)에서는 미리보기 그림도 그만큼 크게 그린다 (작아 보이지 않게)
        ui = max(1.0, min(2.0, float(getattr(self.app, "ui", 1.0) or 1.0)))
        tw, th = int(180 * ui), int(101 * ui)
        self._thumb_w = tw
        for i, t in enumerate(tm.TEMPLATES):
            p = sm.BASE / "썸네일_템플릿" / f"{t['id']}_{tw}.png"
            try:
                if not p.exists():
                    tm.render(t["id"], None, title="", subtitle="", badge="", out=p,
                              size=(tw, th))
                img = tk.PhotoImage(file=p, master=self)
            except Exception:
                continue
            self._tpl_imgs[t["id"]] = img
            on = (t["id"] == cur_t and not cur_c)
            cell = tk.Frame(self.tpl_holder, bg=CARD, highlightthickness=2,
                            highlightbackground=(ACCENT if on else CARD_LINE))
            cell.grid(row=i // 5, column=i % 5, padx=2, pady=2)
            lb = tk.Label(cell, image=img, bg=CARD, cursor="hand2")
            lb.pack()
            name = tk.Label(cell, text=t["name"], bg=CARD, fg=TEXT, font=(FONT_NAME, 9),
                            wraplength=tw, justify="center")
            name.pack()
            for w in (cell, lb, name):
                w.bind("<Button-1>", lambda _e, tid=t["id"], c=cell: self.pick_template(tid, c))
            self._tpl_cells[("base", t["id"])] = cell
            self._base_list.append(cell)

        # ⭐ 내 템플릿 — 저장해 둔 설정이 바로 적용되는 칸
        self._custom_items = tm.load_custom_templates()
        if not self._custom_items:
            self.l_custom.configure(text="⭐ 내 템플릿 — 아직 없습니다")
            tk.Label(self.custom_holder,
                     text="지금 마음에 드는 템플릿·글꼴·색으로 맞춘 뒤\n"
                          "[⭐ 지금 설정을 내 템플릿으로 저장]을 누르면 여기에 쌓입니다.",
                     bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left").grid(
                row=0, column=0, columnspan=5, sticky="w")
            self._grid_cells()
            return
        self.l_custom.configure(text=f"⭐ 내 템플릿 {len(self._custom_items)}개")
        for i, e in enumerate(self._custom_items):
            img = self._custom_thumb(e, i)
            on = (e["name"] == cur_c)
            cell = tk.Frame(self.custom_holder, bg=CARD, highlightthickness=2,
                            highlightbackground=(ACCENT if on else CARD_LINE))
            cell.grid(row=i // 5, column=i % 5, padx=2, pady=2)
            lb = tk.Label(cell, image=img, bg=CARD, cursor="hand2") if img is not None else \
                tk.Label(cell, text="⭐", bg=CARD, fg=ACCENT, font=(FONT_NAME, 28), width=8)
            lb.pack()
            name = tk.Label(cell, text="⭐ " + e["name"], bg=CARD, fg=TEXT, font=(FONT_NAME, 9),
                            wraplength=getattr(self, "_thumb_w", 180), justify="center")
            name.pack()
            for w in (cell, lb, name):
                w.bind("<Button-1>", lambda _e, nm=e["name"], c=cell: self.pick_custom(nm, c))
            self._tpl_cells[("custom", e["name"])] = cell
            self._custom_list.append(cell)
        self._grid_cells()
        if hasattr(self, "l_tpl_hint"):
            self._show_hint()

    def _grid_cells(self):
        """칸 폭에 맞춰 템플릿 칸의 열 수를 다시 잡는다 (고해상도·좁은 창 모두)"""
        tw = getattr(self, "_thumb_w", 180)
        try:
            avail = max(200, self.tpl_holder.winfo_width())
        except Exception:
            avail = 900
        cells_all = list(getattr(self, "_base_list", [])) + list(getattr(self, "_custom_list", []))
        cell_w = tw
        for c in cells_all:
            try:
                cell_w = max(cell_w, int(c.winfo_reqwidth()))
            except Exception:
                pass
        cols = max(2, min(5, int(avail // (cell_w + 8))))
        for cells, holder in ((getattr(self, "_base_list", []), self.tpl_holder),
                              (getattr(self, "_custom_list", []), self.custom_holder)):
            for i, cell in enumerate(cells):
                try:
                    cell.grid(row=i // cols, column=i % cols, padx=2, pady=2)
                except Exception:
                    pass

    def _custom_thumb(self, entry, index):
        """내 템플릿 미리보기 그림 (저장한 색·배지로 작게 그린다)"""
        s = entry.get("settings") or {}
        tw = getattr(self, "_thumb_w", 180)
        p = sm.BASE / "썸네일_템플릿" / f"내것_{index}_{tw}.png"
        try:
            fonts = getattr(self.app, "fonts", {}) or {}
            fp = fonts.get(s.get("fontkey")) or self.font_path()
            tm.render(s.get("template", tm.DEFAULT_TEMPLATE), None, title="", subtitle="",
                      badge=s.get("badge", ""), accent=s.get("accent", "FF2B2B"),
                      font_path=fp, out=p, size=(tw, int(tw * 101 / 180)),
                      title_color=s.get("tcol1", ""), title_color2=s.get("tcol2", ""),
                      stroke_color=s.get("ocol", ""),
                      stroke_width=(num(s.get("owidth"), 0, 40, 0)
                                    if str(s.get("owidth") or "").strip() else None),
                      title_scale=num(s.get("tsize"), 60, 160, 100),
                      pip=bool(s.get("pip", True)))
            self._tpl_imgs[f"custom:{entry['name']}"] = tk.PhotoImage(file=p, master=self)
            return self._tpl_imgs[f"custom:{entry['name']}"]
        except Exception as e:
            self.app.log(f"  ※ 내 템플릿 '{entry.get('name')}' 미리보기를 그리지 못했습니다: {e}")
            return None

    def _mark_cells(self):
        """지금 고른 칸만 파란 테두리로"""
        cur_t = self.v["template"].get()
        cur_c = self.v["custom"].get().strip()
        for (kind, key), cell in getattr(self, "_tpl_cells", {}).items():
            on = (kind == "base" and key == cur_t and not cur_c) or (kind == "custom" and key == cur_c)
            try:
                cell.configure(highlightbackground=(ACCENT if on else CARD_LINE))
            except Exception:
                pass
        if cur_c:
            self.l_custom_state.configure(text=f"지금 고른 내 템플릿: ⭐ {cur_c}")
        else:
            self.l_custom_state.configure(text="")

    def pick_template(self, tid, cell):
        prev = self.v["template"].get()
        self.v["custom"].set("")
        self.v["template"].set(tid)
        self._match_accent(prev, tid)
        self._mark_cells()
        self._show_hint()
        self.app.schedule_preview()

    def _match_accent(self, prev, new):
        """템플릿을 고를 때 그 템플릿의 기본 강조색으로 맞춰 줌
        (직접 고른 색은 두 번 고치지 않게 — 앞 템플릿 기본색과 같을 때만 바꿈)
        """
        cur = (self.v["accent"].get() or "").strip().lstrip("#").upper()
        if cur in ("", "FF2B2B", tm.template_accent(prev)):
            self.v["accent"].set(tm.template_accent(new))

    def _show_hint(self):
        """지금 고른 템플릿에 어느 칸에 무엇을 적는지"""
        tid = self.v["template"].get()
        tip = tm.template_hint(tid)
        try:
            self.l_tpl_hint.configure(text=("💡 " + tip) if tip else "")
        except Exception:
            pass

    # ------------------------------------------------------------ 내 템플릿 (v1.2.1)
    def style_settings(self):
        """지금 화면의 '모양 설정'만 — 제목·부제 글자는 빼고 저장"""
        out = {}
        for k in tm.CUSTOM_STYLE_KEYS:
            var = self.v.get(k)
            if var is None:
                continue
            out[k] = bool(var.get()) if isinstance(var, tk.BooleanVar) else var.get()
        return out

    def _apply_settings(self, s):
        s = tm.normalize_custom_settings(s)
        fonts = getattr(self.app, "fonts", {}) or {}
        if s.get("fontkey") and s["fontkey"] not in fonts:
            s["fontkey"] = self.v["fontkey"].get()          # 지운 글꼴이면 지금 글꼴 그대로
        for k in tm.CUSTOM_STYLE_KEYS:
            if k in self.v and k in s:
                try:
                    self.v[k].set(s[k])
                except Exception:
                    pass

    def pick_custom(self, name, cell=None):
        e = tm.custom_by_name(name)
        if not e:
            self.status.set(f"내 템플릿 '{name}' 을(를) 찾지 못했습니다.")
            self._fill_templates()
            return
        self.v["custom"].set(e["name"])
        self._apply_settings(e["settings"])
        self._mark_cells()
        self.status.set(f"내 템플릿 '⭐ {e['name']}' 을(를) 적용했습니다.")
        self.app.schedule_preview()

    def _restore_custom(self):
        """앱을 다시 열어도 지난번에 고른 내 템플릿이 그대로 적용돼 있게"""
        name = self.v["custom"].get().strip()
        if not name:
            self._mark_cells()
            return
        e = tm.custom_by_name(name)
        if not e:
            self.v["custom"].set("")     # 지워진 템플릿
            self._mark_cells()
            return
        self._apply_settings(e["settings"])
        self._mark_cells()
        self._show_hint()

    def save_custom(self):
        base = next((t for t in tm.TEMPLATES if t["id"] == self.v["template"].get()), tm.TEMPLATES[0])
        cur = self.v["custom"].get().strip()
        name = simpledialog.askstring(
            "내 템플릿으로 저장",
            "지금 썸네일 설정(템플릿·글꼴·크기·색·배지)을 이름 붙여 저장합니다.\n"
            "다음에 템플릿 칸에서 ⭐ 이름을 누르면 그대로 다시 적용됩니다.\n\n이름:",
            parent=self, initialvalue=(cur or f"{base['name']} 내 템플릿"))
        if name is None:
            return
        name = tm.clean_custom_name(name)
        if not name:
            messagebox.showwarning("내 템플릿", "이름을 적어 주세요.", parent=self)
            return
        if tm.custom_by_name(name) and not messagebox.askyesno(
                "내 템플릿", f"'{name}' 이(가) 이미 있습니다. 덮어쓸까요?", parent=self):
            return
        try:
            entry = tm.save_custom_template(name, self.style_settings())
        except Exception as e:
            messagebox.showerror("내 템플릿", f"저장하지 못했습니다:\n{e}", parent=self)
            return
        self.v["custom"].set(entry["name"])
        self._fill_templates()
        self._mark_cells()
        self.status.set(f"내 템플릿으로 저장했습니다: ⭐ {entry['name']}")
        self.app.log(f"  ✔ 내 썸네일 템플릿 저장: {entry['name']}")

    def delete_custom(self):
        name = self.v["custom"].get().strip()
        if not name or not tm.custom_by_name(name):
            messagebox.showwarning("내 템플릿",
                                   "지울 내 템플릿을 먼저 고르세요.\n"
                                   "(템플릿 칸에서 ⭐ 이름을 누르면 골라집니다.)", parent=self)
            return
        if not messagebox.askyesno("내 템플릿 삭제",
                                   f"'⭐ {name}' 을(를) 지울까요?\n이 PC 에 저장된 설정이 지워집니다.",
                                   parent=self):
            return
        tm.delete_custom_template(name)
        self.v["custom"].set("")
        self._fill_templates()
        self._mark_cells()
        self.status.set(f"내 템플릿 '{name}' 을(를) 지웠습니다.")
        self.app.log(f"  ✔ 내 썸네일 템플릿 삭제: {name}")

    def _watch(self):
        for k, var in self.v.items():
            if k in ("kind", "source"):
                continue
            var.trace_add("write", lambda *_a: self.app.schedule_preview())

    # ------------------------------------------------------------ 입력
    def pick_video(self):
        p = filedialog.askopenfilename(title="영상 고르기", filetypes=[
            ("동영상", " ".join("*" + e for e in sorted(sm.VIDEO_EXT))), ("모든 파일", "*.*")])
        if p:
            self.v["kind"].set("video")
            self.v["source"].set(p)
            self.v["frame"].set("")
            self.clear_candidates()
            self.app.schedule_preview()

    def pick_photo(self):
        p = filedialog.askopenfilename(title="사진 고르기", filetypes=[
            ("이미지", " ".join("*" + e for e in sm.IMAGE_EXT)), ("모든 파일", "*.*")])
        if p:
            self.v["kind"].set("image")
            self.v["source"].set(p)
            self.v["frame"].set("")
            self.clear_candidates()
            self.app.schedule_preview()

    def pick_logo(self, i):
        p = filedialog.askopenfilename(title=f"로고 {i} 그림 고르기", parent=self, filetypes=[
            ("이미지", " ".join("*" + e for e in sorted(sm.IMAGE_EXT))), ("모든 파일", "*.*")])
        if p:
            self.v[f"l{i}_path"].set(p)
            self.v[f"l{i}_on"].set(True)
            self.app.schedule_preview()

    def logo_values(self):
        return tm.logos_from_ui({k: var.get() for k, var in self.v.items()})

    def clear_candidates(self):
        self.cands = []
        self.cand_imgs = []
        for w in self.grid_holder.winfo_children():
            w.destroy()
        self.l_frame.configure(text="고른 장면: 없음 (원본 사진을 그대로 씁니다)")

    def extract(self):
        src = self.v["source"].get().strip()
        if self.v["kind"].get() != "video" or not Path(src).is_file():
            messagebox.showwarning("썸네일", "먼저 영상을 고르세요.")
            return
        if not self.app.ffmpeg:
            messagebox.showwarning("썸네일", "ffmpeg 가 없어 장면을 뽑을 수 없습니다. 실행.bat 을 먼저 실행하세요.")
            return
        self.l_frame.configure(text="장면을 고르는 중…")
        self.status.set("영상에서 선명한 장면을 고르는 중…")

        def work():
            try:
                cands = tm.extract_candidates(self.app.ffmpeg, self.app.ffprobe, Path(src), 9,
                                              out_dir=sm.BASE / "썸네일_후보",
                                              progress=lambda m: self.app.q.put(f"  {m}"))
                self.app.q.put(("call", lambda: self.show_candidates(cands)))
            except Exception as e:
                self.app.q.put(f"✖ 장면 뽑기 실패: {e}")
                self.app.q.put(("call", lambda err=e: self.status.set(f"장면을 뽑지 못했습니다: {err}")))
        threading.Thread(target=work, daemon=True).start()

    def show_candidates(self, cands):
        self.cands = list(cands)
        self.cand_imgs = []
        for w in self.grid_holder.winfo_children():
            w.destroy()
        if not cands:
            self.l_frame.configure(text="장면을 찾지 못했습니다.")
            return
        for i, c in enumerate(cands[:9]):
            try:
                im = tk.PhotoImage(file=c["path"], master=self)
                k = max(1, int(im.width() / 150))
                im = im.subsample(k, k)
            except Exception:
                continue
            self.cand_imgs.append(im)
            cell = tk.Frame(self.grid_holder, bg=CARD, highlightthickness=2,
                            highlightbackground=CARD_LINE)
            cell.grid(row=i // 5, column=i % 5, padx=2, pady=2)
            lb = tk.Label(cell, image=im, bg=CARD, cursor="hand2")
            lb.pack()
            tk.Label(cell, text=f"{sm.fmt_time(c['time'])} · 선명 {c['score']:.0f}",
                     bg=CARD, fg=MUTED, font=(FONT_NAME, 9)).pack()
            lb.bind("<Button-1>", lambda _e, c=c, cell=cell: self.choose_frame(c, cell))
        self.l_frame.configure(text=f"후보 {min(9, len(cands))}장 — 마음에 드는 장면을 누르세요")
        self.choose_frame(cands[0], None)

    def choose_frame(self, cand, cell):
        self.v["frame"].set(cand["path"])
        self.l_frame.configure(text=f"고른 장면: {sm.fmt_time(cand['time'])} (선명도 {cand['score']:.0f})")
        self.status.set("장면을 썸네일로 그리는 중…")
        self.app.schedule_preview()

    def current_image(self):
        f = self.v["frame"].get().strip()
        if f and Path(f).is_file():
            return Path(f)
        src = self.v["source"].get().strip()
        if self.v["kind"].get() == "image" and src and Path(src).is_file():
            return Path(src)
        if src and Path(src).is_file() and self.v["kind"].get() == "video":
            return None
        return None

    def font_path(self):
        fonts = getattr(self.app, "fonts", {}) or {}
        return fonts.get(self.v["fontkey"].get()) or next(iter(fonts.values()), None)

    # ---- v1.5.1 제목 1줄·2줄 ----
    def title_lines(self):
        """화면에 적은 제목 두 줄 → ['1줄', '2줄'] (빈 줄은 뺍니다)"""
        out = []
        for key in ("title1", "title2"):
            try:
                t = str(self.v[key].get() or "").strip()
            except Exception:
                t = ""
            if t:
                out.append(t)
        return out

    def title_text(self):
        """제목 두 줄 → 한 글자 (유튜브 제목·기록·저장에 씀)"""
        return " ".join(self.title_lines())

    def _sync_title_fit(self):
        """두 줄 길이 안내 — 둘째 줄이 없으면 한 줄로, 길면 두 줄이 함께 작아진다고 알려 줍니다"""
        try:
            l1, l2 = self.v["title1"].get().strip(), self.v["title2"].get().strip()
        except Exception:
            return
        if not l2:
            msg = "1줄만 씁니다 (2줄을 적으면 두 줄로 들어갑니다)"
        elif max(len(l1), len(l2)) > 18:
            msg = "두 줄이 길어 글자가 조금 작아집니다 — 줄마다 18자 안쪽이 가장 잘 보입니다"
        else:
            msg = "두 줄 그대로 들어갑니다"
        try:
            self.l_title_fit.configure(text=f"1줄 {len(l1)}자 · 2줄 {len(l2)}자 — {msg}")
        except Exception:
            pass

    # ------------------------------------------------------------ 모델
    def refresh_model(self):
        key = tm.read_model_config()
        st = tm.model_status()
        mark = "설치됨" if st.get(key) else ("설치 안 됨" if key != "none" else "기본")
        self.l_model.configure(text=f"지금 쓰는 모델: {MODEL_SHORT.get(key, key)} — {mark}")

    def open_models(self):
        dlg = ModelDialog(self, self.app)
        # v1.4.4 — 창이 본 창 뒤로 숨지 않게 한 번 더 앞으로 (열자마자)
        try:
            dlg.after(120, dlg.lift)
            dlg.after(320, dlg.focus_force)
        except Exception:
            pass
        return dlg

    # ------------------------------------------------------------ 미리보기·저장
    def summary(self):
        t = next((x for x in tm.TEMPLATES if x["id"] == self.v["template"].get()), tm.TEMPLATES[0])
        img = "사진" if self.current_image() else "바탕색"
        col = self.v["tcol1"].get().strip() or "기본"
        lg = [f"로고{i} {self.v[f'l{i}_pos'].get()} {self.v[f'l{i}_scale'].get()}%"
              for i in (1, 2)
              if self.v[f"l{i}_on"].get() and self.v[f"l{i}_path"].get().strip()]
        return (f"썸네일 1280x720 · {t['name']} · {img} · 글자 {self.v['tsize'].get()}% · 1줄 #{col}"
                f" · {' · '.join(lg) if lg else '로고 없음'}")

    def state(self):
        return {k: (bool(var.get()) if isinstance(var, tk.BooleanVar) else var.get())
                for k, var in self.v.items()}

    def render_big(self, out):
        img = self.current_image()
        cut = None
        if self.v["cutout"].get() and img is not None:
            if getattr(self, "_cut_src", "") == str(img) and self.cut_img is not None:
                cut = self.cut_img
            else:
                cut = tm.cutout_subject(img)
                self.cut_img = cut
                self._cut_src = str(img)
                if cut is None:
                    self.app.log("  ※ 누끼(rembg)가 없어 사진을 그대로 씁니다 — [모델 선택·설치]에서 받을 수 있습니다.")
        return tm.render(self.v["template"].get(), img, title=self.title_text(),
                         title_lines=self.title_lines(),
                         subtitle=self.v["subtitle"].get(), badge=self.v["badge"].get(),
                         accent=self.v["accent"].get(), font_path=self.font_path(),
                         cutout=cut, out=out,
                         title_color=self.v["tcol1"].get().strip(),
                         title_color2=self.v["tcol2"].get().strip(),
                         stroke_color=self.v["ocol"].get().strip(),
                         stroke_width=(num(self.v["owidth"].get(), 0, 40, 0)
                                       if self.v["owidth"].get().strip() else None),
                         title_scale=num(self.v["tsize"].get(), 60, 160, 100),
                         pip=bool(self.v["pip"].get()), logos=self.logo_values())

    # ------------------------------------------------------------ 미리보기 (v1.2.2 — 백그라운드)
    def snapshot(self):
        """미리보기 스레드에 넘길 값 — Tk 변수는 화면 스레드에서만 읽습니다"""
        img = self.current_image()
        return {"template": self.v["template"].get(), "image": str(img) if img else "",
                "cutout": bool(self.v["cutout"].get()),
                "title": self.title_text(), "title_lines": self.title_lines(),
                "subtitle": self.v["subtitle"].get(),
                "badge": self.v["badge"].get(), "accent": self.v["accent"].get(),
                "font": self.font_path(),
                "tcol1": self.v["tcol1"].get().strip(), "tcol2": self.v["tcol2"].get().strip(),
                "ocol": self.v["ocol"].get().strip(), "owidth": self.v["owidth"].get().strip(),
                "tsize": self.v["tsize"].get(), "pip": bool(self.v["pip"].get()),
                "logos": self.logo_values()}

    @staticmethod
    def render_from(snap, out):
        """스냅숏만으로 썸네일 한 장 (화면을 건드리지 않음 — 백그라운드 스레드에서 부름)"""
        img = snap.get("image") or None
        cut = tm.cutout_subject(img) if (snap.get("cutout") and img) else None
        w = str(snap.get("owidth") or "").strip()
        return tm.render(snap.get("template") or tm.DEFAULT_TEMPLATE, img,
                         title=snap.get("title") or "", title_lines=snap.get("title_lines"),
                         subtitle=snap.get("subtitle") or "",
                         badge=snap.get("badge") or "", accent=snap.get("accent") or "FF2B2B",
                         font_path=snap.get("font"), cutout=cut, out=out,
                         title_color=snap.get("tcol1") or "", title_color2=snap.get("tcol2") or "",
                         stroke_color=snap.get("ocol") or "",
                         stroke_width=(num(w, 0, 40, 0) if w else None),
                         title_scale=num(snap.get("tsize"), 60, 160, 100),
                         pip=bool(snap.get("pip")), logos=snap.get("logos"))

    def render_snapshot(self, snap, out, size):
        """미리보기 크기로 — 1280x720 으로 그린 뒤 줄여서 글자·여백 비율을 저장 결과와 같게"""
        full = sm.BASE / "썸네일_미리보기.png"
        self.render_from(snap, full)
        from PIL import Image
        with Image.open(full) as im:
            im.convert("RGB").resize((max(1, int(size[0])), max(1, int(size[1]))), Image.LANCZOS).save(out)
        return out

    def render_preview(self, out, size):
        return self.render_snapshot(self.snapshot(), out, size)

    def _render_then(self, busy_text, done):
        """썸네일을 백그라운드에서 그린 뒤 done(임시 그림 경로) 를 화면 스레드에서 부릅니다"""
        if getattr(self, "_render_busy", False):
            self.status.set("지금 썸네일을 그리고 있습니다 — 잠시만 기다려 주세요.")
            return
        self._render_busy = True
        self.status.set(busy_text)
        snap = self.snapshot()
        tmp = sm.BASE / "썸네일_작업.png"

        def work():
            try:
                self.render_from(snap, tmp)
                self.app.q.put(("call", lambda: self._render_done(done, tmp, None)))
            except Exception as e:
                self.app.q.put(("call", lambda err=e: self._render_done(done, None, err)))
        threading.Thread(target=work, daemon=True).start()

    def _render_done(self, done, path, err):
        self._render_busy = False
        if err is not None or path is None:
            self.status.set("썸네일을 그리지 못했습니다 — 진행 기록을 확인하세요.")
            self.app.log(f"✖ 썸네일 그리기 실패: {err}")
            messagebox.showerror("썸네일", f"썸네일을 그리지 못했습니다:\n{err}", parent=top_window(self))
            return
        try:
            done(path)
        except Exception as e:
            self.status.set("썸네일을 저장하지 못했습니다.")
            self.app.log(f"✖ 썸네일 저장 실패: {e}")
            messagebox.showerror("썸네일", f"저장하지 못했습니다:\n{e}", parent=top_window(self))

    def save(self):
        ext = ".jpg" if self.v["format"].get().upper() == "JPG" else ".png"
        default = sm.완성 / ("썸네일" + ext)
        p = filedialog.asksaveasfilename(title="썸네일 저장", defaultextension=ext,
                                         initialdir=str(sm.완성),
                                         initialfile=default.name,
                                         filetypes=[("PNG", "*.png"), ("JPG", "*.jpg"),
                                                    ("모든 파일", "*.*")])
        if not p:
            return
        self._render_then("썸네일 저장 중…", lambda src: self._save_to(src, p))

    def _save_to(self, src, p):
        """그린 그림을 고른 파일로 저장 (누끼 포함 — 화면은 멈추지 않음)"""
        from PIL import Image
        with Image.open(src) as im:
            if p.lower().endswith((".jpg", ".jpeg")):
                im.convert("RGB").save(p, quality=92)
            else:
                im.save(p)
        self.status.set(f"저장했습니다: {p}")
        self.app.log(f"  ✔ 썸네일 저장: {p}")
        messagebox.showinfo("썸네일", f"저장했습니다.\n{p}", parent=top_window(self))

    def set_for_upload(self):
        p = sm.BASE / "썸네일.png"

        def done(src):
            from PIL import Image
            with Image.open(src) as im:
                im.convert("RGB").save(p)
            self.app.thumb_file = str(p)
            self.app.save_state()
            try:
                self.app.land_panel.refresh_thumb()
            except Exception:
                pass
            self.status.set("유튜브 썸네일로 지정했습니다 — 16:9·9:16 업로드 때 함께 올라갑니다.")
            self.app.log(f"  ✔ 유튜브 썸네일 지정: {p}")
        self._render_then("유튜브 썸네일로 지정하는 중…", done)

    def set_segment_thumb(self):
        """지금 썸네일을 16:9 구간 1~4 중 하나의 올리기 썸네일로 꽂습니다 (v1.2.3)"""
        tv = self.v.get("seg_target")
        target = tv.get() if tv is not None else ""
        if not target or target.startswith("("):
            messagebox.showinfo("썸네일", "16:9 구간을 먼저 고르세요.\n"
                                        "(구간을 고르면 그 구간만 이 썸네일로 올립니다)",
                                parent=top_window(self))
            return
        try:
            no = int(str(target).split()[-1])
        except (ValueError, IndexError):
            return
        panel = getattr(self.app, "land_panel", None)
        if panel is None or f"yt{no}_thumb" not in getattr(panel, "v", {}):
            messagebox.showinfo("썸네일", "[가로 영상 편집 (16:9)] 탭을 먼저 열어 주세요.",
                                parent=top_window(self))
            return
        p = sm.BASE / "썸네일_구간" / f"구간{no}_썸네일.png"

        def done(src):
            from PIL import Image
            p.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(src) as im:
                im.convert("RGB").save(p)
            try:
                panel.v[f"yt{no}_thumb"].set(str(p))
                panel.refresh_seg_thumbs()
            except Exception:
                pass
            try:
                self.app.save_state()
            except Exception:
                pass
            self.status.set(f"16:9 구간 {no} 의 올리기 썸네일로 꽂았습니다.")
            self.app.log(f"  ✔ 구간 {no} 썸네일 지정: {p}")
        self._render_then(f"구간 {no} 썸네일로 꽂는 중…", done)

    # ------------------------------------------------------------ AI 배경 그림
    def make_ai_background(self):
        """[🎨 배경 그림 만들기] — 글(prompt)로 배경을 만들어 사진으로 바로 씁니다"""
        if not bool(getattr(self, "_ai_ok", True)):
            messagebox.showinfo("AI 배경", "NVIDIA GPU 또는 Apple Silicon 맥에서만 사용 가능합니다.\n"
                                        "(GPU 가 없는 PC 에서는 그림 한 장에 몇십 분이 걸립니다)",
                                parent=top_window(self))
            return
        prompt = self.v["aiprompt"].get().strip()
        if not prompt:
            messagebox.showinfo("AI 배경", "만들고 싶은 그림을 글로 적어 주세요.\n"
                                        "예) 비 오는 밤 도시 거리, 파란 네온", parent=top_window(self))
            return
        st = tm.model_status()
        if not st.get("sdxl"):
            if messagebox.askyesno("AI 배경",
                                   "로컬 이미지 생성 AI(SDXL-Turbo, 약 7GB)가 아직 설치되어 있지 않습니다.\n"
                                   "지금 [모델 선택·설치] 창을 열까요?", parent=top_window(self)):
                self.open_models()
            return
        out = sm.BASE / "썸네일_AI" / f"배경_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            self.b_ai.configure(state="disabled")
        except Exception:
            pass
        self.ai_status.set("배경 그림을 만드는 중… (처음 한 번은 모델을 읽느라 오래 걸립니다)")
        self.app.log(f"━━ AI 배경 그림 만들기: {prompt}")

        def work():
            try:
                p = tm.generate_background(prompt, out)
                self.app.q.put(("call", lambda: self._ai_done(p, None)))
            except Exception as e:
                self.app.q.put(("call", lambda err=e: self._ai_done(None, err)))
        threading.Thread(target=work, daemon=True).start()

    def _ai_done(self, path, err):
        try:
            self.b_ai.configure(state=("normal" if bool(getattr(self, "_ai_ok", True)) else "disabled"))
        except Exception:
            pass
        if err or not path:
            self.ai_status.set("배경 그림을 만들지 못했습니다 — 진행 기록을 확인하세요.")
            self.app.log(f"✖ AI 배경 그림 실패: {err}")
            return
        self.v["kind"].set("image")
        self.v["source"].set(str(path))
        self.v["frame"].set("")
        self.clear_candidates()
        self.ai_status.set(f"✔ 배경 그림 완성 — {Path(path).name}")
        self.app.log(f"  ✔ AI 배경 그림: {path}")
        self.app.schedule_preview(force=True)


class ModelDialog(tk.Toplevel):
    """로컬 모델 선택·설치 — 1 rembg(기본) · 2 SDXL-Turbo · 3 프레임만

    v1.2.1 — 모델마다 큰 카드(24px 라디오 + 카드 어디를 눌러도 골라짐),
             내용에 맞춰 창 크기를 잡고 화면 가운데로 (글자·아래 단추가 잘리지 않게),
             설치가 끝났을 때 창을 이미 닫았다면 화면을 건드리지 않음
             (예전에는 닫힌 뒤 진행 막대에 손대 'invalid command name … progressbar' 오류).
    """

    def __init__(self, panel, app):
        super().__init__(panel)
        self.panel = panel
        self.app = app
        self.ui = float(getattr(app, "ui", 1.0) or 1.0)
        self._closed = False
        self._after = set()
        self.title("로컬 모델 선택·설치")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.choice = tk.StringVar(value=tm.read_model_config())
        self.state_text = tk.StringVar(value="")
        self.build()
        self.refresh()
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Destroy>", self._on_destroy, add="+")
        try:
            uw.fit_window(self, parent=panel.winfo_toplevel(), min_w=int(780 * self.ui),
                          min_h=int(420 * self.ui), pad_w=int(28 * self.ui),
                          pad_h=int(28 * self.ui), max_frac=0.94)
            self.minsize(int(560 * self.ui), int(360 * self.ui))
        except Exception as e:
            self.app.log(f"  ※ 모델 창 크기를 맞추지 못했습니다: {e}")
            self.geometry(f"{int(780 * self.ui)}x{int(560 * self.ui)}")
        # v1.2.2 — 창이 본 창 뒤로 숨어 '안 열린 것처럼' 보이지 않게 앞으로 올린다
        try:
            self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.after(600, lambda: self._ui(self.attributes, "-topmost", False))
            self.focus_force()
        except Exception as e:
            self.app.log(f"  ※ 모델 창을 앞으로 올리지 못했습니다: {e}")

    # ------------------------------------------------------------ 살아 있는지
    def alive(self):
        if self._closed:
            return False
        try:
            return bool(self.winfo_exists())
        except Exception:
            return False

    def _ui(self, fn, *a, **kw):
        """닫힌 뒤에 부르면 조용히 넘어가는 화면 갱신 (TclError 도 삼킨다)"""
        if not self.alive():
            return None
        try:
            return fn(*a, **kw)
        except tk.TclError:
            return None
        except Exception:
            return None

    def after(self, ms, fn=None, *a):
        if fn is None:
            return super().after(ms)
        job = {}

        def run():
            self._after.discard(job.get("id"))
            self._ui(fn, *a)

        try:
            job["id"] = super().after(ms, run)
            self._after.add(job["id"])
            return job["id"]
        except Exception:
            return None

    def _on_destroy(self, event=None):
        if event is not None and getattr(event, "widget", self) is not self:
            return
        self._closed = True
        for jid in list(self._after):
            try:
                self.after_cancel(jid)
            except Exception:
                pass
        self._after.clear()
        try:
            self.pb.stop()
        except Exception:
            pass

    def close(self):
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------ 화면
    def build(self):
        top = tk.Frame(self, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        top.pack(fill="x", padx=12, pady=(12, 8))
        tk.Label(top, text="썸네일 모델 선택", bg=CARD, fg=HEAD, font=(FONT_NAME, 17, "bold")).pack(
            side="left", padx=14, pady=10)
        sub = tk.Label(top, text="썸네일에서 쓸 모델을 여기서 고릅니다 (클릭하면 바로 선택). "
                                "모두 이 PC 안에서만 동작합니다 — 외부 AI API 없음",
                       bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                       wraplength=int(430 * self.ui))
        sub.pack(side="left", fill="x", expand=True, pady=(14, 10), padx=(0, 12))

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12)
        self.rows = {}
        for m in tm.MODELS:
            box = tk.Frame(body, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=2,
                           cursor="hand2")
            box.pack(fill="x", pady=6)
            head = tk.Frame(box, bg=CARD, cursor="hand2")
            head.pack(fill="x", padx=12, pady=(12, 2))
            rb = uw.BigRadio(head, text=f"{m['order']}. {m['name']}", variable=self.choice,
                             value=m["key"], command=self.pick, bg=CARD, fg=TEXT,
                             font=(FONT_NAME, 15, "bold"), size=26)
            rb.pack(side="left")
            size_lb = tk.Label(head, text=m["size"], bg=CARD, fg=MUTED, font=F_SMALL,
                               cursor="hand2")
            size_lb.pack(side="right")
            desc = tk.Label(box, text=m["desc"], bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                            justify="left", cursor="hand2")
            desc.pack(fill="x", padx=(52, 16), pady=(2, 2))
            st = tk.Label(box, text="", bg=CARD, fg=ACCENT, font=F_SMALL, anchor="w",
                          justify="left", cursor="hand2")
            st.pack(fill="x", padx=(52, 16), pady=(2, 12))
            self.rows[m["key"]] = (box, st, rb, desc)
            for w in (box, head, size_lb, desc, st):
                w.bind("<Button-1>", lambda _e, k=m["key"]: self.select(k))
            box.bind("<Configure>", lambda e, d=desc, s2=st: self._wrap(d, s2, e.width))

        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=12, pady=(10, 2))
        self.b_install = ttk.Button(foot, text="⬇ 모델 설치", command=self.install)
        self.b_install.pack(side="left")
        self.pb = ttk.Progressbar(foot, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=(10, 0))
        ttk.Button(foot, text="닫기", command=self.close).pack(side="right")

        self.l_state = tk.Label(self, textvariable=self.state_text, bg=BG, fg=MUTED,
                                font=F_SMALL, anchor="w", justify="left")
        self.l_state.pack(fill="x", padx=16, pady=(4, 10))
        self.bind("<Configure>", lambda e: self._wrap(self.l_state, None, e.width - 20), add="+")

    @staticmethod
    def _wrap(desc, st, width):
        wrap = max(240, int(width) - 80)
        for w in (desc, st):
            if w is None:
                continue
            try:
                w.configure(wraplength=wrap)
            except Exception:
                pass

    def select(self, key):
        """카드 어디를 눌러도 그 모델이 골라진다"""
        if not self.alive():
            return
        try:
            self.choice.set(key)
        except Exception:
            return
        self.pick()

    # ------------------------------------------------------------ 상태
    def refresh(self):
        if not self.alive():
            return
        st = tm.model_status()
        for key, (box, label, rb, desc) in self.rows.items():
            ok = bool(st.get(key))
            if key == "none":
                self._ui(label.configure, text="✔ 바로 쓸 수 있습니다 (설치 없음)", fg=GO)
            elif ok:
                self._ui(label.configure, text="✔ 이 PC에 설치되어 있습니다", fg=GO)
            else:
                self._ui(label.configure,
                         text="○ 아직 설치되지 않았습니다 — [모델 설치]를 누르세요", fg=MUTED)
        self.pick()

    def pick(self):
        if not self.alive():
            return
        key = self.choice.get()
        pkgs = tm.model_by_key(key).get("packages") or []
        cmd = tm.install_command(key)
        hint = MODEL_SHORT.get(key, key)
        self._ui(self.state_text.set,
                 (f"지금 고른 모델: {hint} · 설치 명령: pip install " + " ".join(pkgs))
                 if pkgs else f"지금 고른 모델: {hint} · 설치할 것이 없습니다.")
        try:
            installed = bool(tm.model_status().get(key))
        except Exception:
            installed = False
        self._ui(self.b_install.configure,
                 state=("disabled" if (not cmd or installed) else "normal"))
        for k, (box, _st, rb, _d) in self.rows.items():
            on = (k == key)
            self._ui(box.configure, highlightbackground=(ACCENT if on else CARD_LINE),
                     highlightthickness=(2 if on else 1))

    # ------------------------------------------------------------ 설치
    def install(self):
        if not self.alive():
            return
        key = self.choice.get()
        m = tm.model_by_key(key)
        if not tm.install_command(key):
            self._ui(self.state_text.set, f"{m['name']} — 설치할 것이 없습니다.")
            return
        if not messagebox.askyesno("모델 설치",
                                   f"{m['name']} ({m['size']}) 을(를) 이 PC에 받을까요?\n"
                                   "인터넷에서 내려받으며, 잠시 걸립니다.", parent=self):
            return
        self._ui(self.b_install.configure, state="disabled")
        self._ui(self.pb.start, 12)
        self._ui(self.state_text.set, "설치 중… 창을 닫지 말고 기다려 주세요.")

        def work():
            res = tm.install_model(key, progress=lambda msg: self.app.q.put(f"  {msg}"))

            def fin():
                # 창을 이미 닫았으면 아무것도 건드리지 않는다 (닫힌 진행 막대 오류 방지)
                if not self.alive():
                    try:
                        self.app.log(f"  ※ {m['name']} 설치 작업이 끝났습니다 (창은 닫힘).")
                    except Exception:
                        pass
                    return
                self._ui(self.pb.stop)
                self.refresh()
                self._ui(self.state_text.set,
                         "설치 완료 — 이제 고른 모델로 썸네일을 만들 수 있습니다." if res.get("ok")
                         else "설치하지 못했습니다: " + str(res.get("error") or "")[-300:])
                try:
                    self.panel.refresh_model()
                except Exception:
                    pass
            self.app.q.put(("call", fin))
        threading.Thread(target=work, daemon=True).start()


# ================================================================ 기사 넣기 창 (v1.5.3)
class ModelSettingsDialog(tk.Toplevel):
    """[⚙ 모델 · 세부 설정] — 얼굴·장면 전환·음성 모델 상태를 한 창에서 보고 바로 받기 (v2.1.5)

    왜 만들었나
      모델 준비는 '세부 검증·얼굴 인식 옵션' 안, 음성 모델은 다시 화면, 끝 화면은
      또 다른 곳에 흩어져 있어 "지금 뭐가 준비됐고 어디를 눌러야 받나" 를 알기 어려웠습니다.
      여기서 세 모델의 **지금 상태**를 한눈에 보여 주고, 이 창에서 바로 내려받습니다.
    """

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.app = panel.app
        self.title("⚙ 모델 · 세부 설정")
        self.configure(bg=CARD)
        try:
            self.transient(panel.winfo_toplevel())
        except Exception:
            pass
        S = lm.load_land_settings()
        # v2.1.6 — 시작·끝 보정 (음수 = 더 이른 쪽, 양수 = 더 늦은 쪽 · 미리보기 ◀/▶ 와 같은 방향)
        self.v_start = tk.StringVar(value=f"{_offset_text(S.get('시작보정', 0.2))}")
        self.v_end = tk.StringVar(value=f"{_offset_text(S.get('끝보정', 0.0))}")
        self.v_tnthr = tk.StringVar(value=f"{float(S.get('장면전환기준') or 0.2):g}")
        self.v_pvh = tk.StringVar(value=str(int(float(S.get('미리보기최대높이') or 480))))
        self.v_pvf = tk.StringVar(value=f"{float(S.get('미리보기초당') or 20):g}")
        # v2.1.8 — 미리보기 재생 방식 (칸안 = 기본 / 별도창 = ffplay 한 창)
        self.v_pvmode = tk.StringVar(value=_preview_mode(S.get('미리보기재생방식')))
        self.status = tk.StringVar(value="")
        self.face_text = tk.StringVar(value="")
        self.tn_text = tk.StringVar(value="")
        self.stt_text = tk.StringVar(value="")
        self._q = __import__("queue").Queue()
        self._busy = False
        self._build()
        self.refresh()
        self._drain()
        try:
            self.grab_set()
        except Exception:
            pass

    # ------------------------------------------------------------ 화면
    def _build(self):
        # v2.1.6 — 내용이 길어져 1050×760 화면에서도 잘리지 않게 스크롤을 넣고,
        #   [💾 값 저장하고 닫기] 는 창 아래에 고정합니다.
        foot_hold = tk.Frame(self, bg=CARD)
        foot_hold.pack(side="bottom", fill="x", padx=16, pady=(0, 10))
        outer = tk.Frame(self, bg=CARD)
        outer.pack(side="top", fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=CARD, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(canvas, bg=CARD, padx=16, pady=12)
        self._canvas = canvas
        self._body = body
        self._foot_hold = foot_hold
        self._body_win = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            self._body_win, width=e.width))
        try:
            import scroll_util as su
            su.bind_wheel(self, canvas)
        except Exception:
            pass
        body.grid_columnconfigure(0, weight=1)
        r = 0
        tk.Label(body, text="모델 · 세부 설정", bg=CARD, fg=HEAD,
                 font=(FONT_NAME, 15, "bold"), anchor="w").grid(row=r, column=0,
                                                                 sticky="ew")
        r += 1
        tk.Label(body, text=("모델은 한 번 받으면 프로그램 폴더에 남습니다 — 다음 실행에도 그대로 씁니다."
                             "\n받지 못해도 예전 방식(OpenCV)으로 안전하게 찾습니다."),
                 bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left").grid(
            row=r, column=0, sticky="ew", pady=(2, 8))
        r += 1

        def section(title):
            nonlocal r
            f = tk.Frame(body, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
            f.grid(row=r, column=0, sticky="ew", pady=(0, 6))
            f.grid_columnconfigure(1, weight=1)
            tk.Label(f, text=title, bg=CARD, fg=HEAD, font=F_BOLD,
                     anchor="w").grid(row=0, column=0, columnspan=2, sticky="ew",
                                        padx=10, pady=(6, 2))
            r += 1
            return f

        # ---- 얼굴
        fb = section("얼굴 모델 (InsightFace · YuNet/SFace)")
        tk.Label(fb, textvariable=self.face_text, bg=CARD, fg=TEXT, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(560)).grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=10)
        fr = _flow(fb, gap=6)
        fr.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 8))
        fr.add(ttk.Button(fr, text="⚙ 얼굴 인식 준비", cursor="hand2",
                          command=self.prepare_face))
        fr.add(ttk.Button(fr, text="🎞 영상에서 얼굴 뽑기", cursor="hand2",
                          command=lambda: self.panel.open_face_extract()))
        fr.add(ttk.Button(fr, text="↻ 상태 새로고침", cursor="hand2", command=self.refresh))

        # ---- 장면 전환
        tb = section("장면 전환 모델 (TransNetV2 ONNX)")
        tk.Label(tb, textvariable=self.tn_text, bg=CARD, fg=TEXT, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(560)).grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=10)
        tr = _flow(tb, gap=6)
        tr.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 8))
        tr.add(ttk.Button(tr, text="⬇ TransNetV2 받기", cursor="hand2",
                          command=self.download_transnet))
        tr.add(tk.Label(tr, text="기준", bg=CARD, fg=MUTED, font=F_SMALL))
        tr.add(ttk.Entry(tr, textvariable=self.v_tnthr, width=5, font=F_SMALL,
                         justify="center"))

        # ---- 음성
        sb = section("음성 모델 (Whisper · Cohere)")
        tk.Label(sb, textvariable=self.stt_text, bg=CARD, fg=TEXT, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(560)).grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=10)
        sr = _flow(sb, gap=6)
        sr.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 8))
        sr.add(ttk.Button(sr, text="⬇ Whisper 모델 받기", cursor="hand2",
                          command=self.install_whisper))
        sr.add(ttk.Button(sr, text="⬇ Cohere 환경 설치", cursor="hand2",
                          command=self.install_cohere))

        # ---- 시작·끝 보정 (v2.1.6) — 미리보기 창처럼 ◀ -1 · -0.5 · 0 · +0.5 · +1 ▶
        ob = section("시작 · 끝 보정 (모든 찾기 방식에 한 번 반영)")
        self._offset_row(ob, 1, "시작 보정", self.v_start)
        self._offset_row(ob, 2, "끝 보정", self.v_end)
        tk.Label(ob, text="-는 더 일찍(앞으로), +는 더 늦게(뒤로) · "
                 "끝 보정 -1초면 다음 앵커 전에서 끊어 물림/디졸브 방지",
                 bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left", wraplength=_wrap_len(680)).grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))

        # ---- 세부 값
        vb = section("세부 설정")
        row = _flow(vb, gap=8)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 8))
        row.add(tk.Label(row, text="미리보기 높이", bg=CARD, fg=TEXT, font=F_BOLD))
        row.add(ttk.Entry(row, textvariable=self.v_pvh, width=5, font=F_SMALL,
                          justify="center"))
        row.add(tk.Label(row, text="px", bg=CARD, fg=MUTED, font=F_SMALL))
        row.add(tk.Label(row, text="  초당", bg=CARD, fg=TEXT, font=F_BOLD))
        row.add(ttk.Entry(row, textvariable=self.v_pvf, width=4, font=F_SMALL,
                          justify="center"))
        row.add(tk.Label(row, text="장", bg=CARD, fg=MUTED, font=F_SMALL))

        # v2.1.8 — 미리보기 재생 방식: 칸 안(기본 · 가벼움) / 별도 창(부드러움 · 소리 정확)
        mrow = _flow(vb, gap=10)
        mrow.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 4))
        mrow.add(tk.Label(mrow, text="재생 방식", bg=CARD, fg=TEXT, font=F_BOLD))
        for val, text, tip in (("칸안", "칸 안 재생", "미리보기 칸에 그립니다 — 가볍습니다 (기본)"),
                               ("별도창", "별도 창 재생", "ffplay 한 창에 영상+소리 — 부드럽고 소리가 정확")):
            rb = ttk.Radiobutton(mrow, text=text, value=val, variable=self.v_pvmode)
            try:
                rb.configure(cursor="hand2")
            except Exception:
                pass
            mrow.add(rb)
        tk.Label(vb, text="칸 안은 미리보기 칸에 480p·초당 20장으로 그려 가볍고, "
                 "별도 창은 ffplay 가 영상과 소리를 한 창에서 직접 맞춥니다(소리가 더 정확).",
                 bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                 wraplength=_wrap_len(680)).grid(row=3, column=0, columnspan=2,
                                                  sticky="ew", padx=12, pady=(0, 8))

        # ---- 끝 화면
        eb = section("끝 화면 (로고 · 엔딩)")
        er = _flow(eb, gap=6)
        er.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 8))
        er.add(ttk.Button(er, text="🎞 영상에서 끝 화면 뽑기", cursor="hand2",
                          command=lambda: self.panel.open_end_extract()))
        er.add(ttk.Button(er, text="🖼 끝 화면 등록…", cursor="hand2",
                          command=self.panel.open_end_register))

        # ---- 바닥
        tk.Label(body, textvariable=self.status, bg=CARD, fg=ACCENT, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(600)).grid(
            row=r, column=0, sticky="ew", pady=(2, 6))
        r += 1
        foot = foot_hold
        ttk.Button(foot, text="💾 값 저장하고 닫기", cursor="hand2",
                   command=self.save_close).pack(side="right")
        ttk.Button(foot, text="닫기", cursor="hand2", command=self.destroy).pack(
            side="right", padx=(0, 6))
        self._fit()

    def _fit(self):
        """창 크기 — 내용에 맞추되 화면보다 커지지 않게 (넘치면 스크롤) v2.1.6"""
        try:
            self.update_idletasks()
            body = getattr(self, "_body", None)
            bw = body.winfo_reqwidth() + 40 if body is not None else self.winfo_reqwidth()
            bh = body.winfo_reqheight() + 30 if body is not None else self.winfo_reqheight()
            foot = getattr(self, "_foot_hold", None)
            if foot is not None:
                bh += foot.winfo_reqheight() + 20
            w = max(520, min(760, bw))
            need = bh
            avail = max(420, int(self.winfo_screenheight()) - 80)
            h = min(need, avail)
            self.geometry(f"{int(w)}x{int(h)}")
            try:
                parent = self.panel.winfo_toplevel()
                x = parent.winfo_rootx() + max(0, (parent.winfo_width() - int(w)) // 2)
                y = parent.winfo_rooty() + max(0, (parent.winfo_height() - int(h)) // 3)
                self.geometry(f"+{x}+{y}")
            except Exception:
                pass
        except Exception:
            pass

    # ------------------------------------------------------------ 상태
    def refresh(self):
        try:
            import face_anchor as fa
            st = fa.engine_state(engine=self.panel.face_engine_key())
            self.face_text.set(st.get("줄") or st.get("안내") or "얼굴 엔진 상태를 보지 못했습니다")
        except Exception as e:
            self.face_text.set(f"얼굴 엔진을 불러오지 못했습니다: {e}")
        try:
            import transnet as tn
            st = tn.model_state()
            self.tn_text.set(tn.lines() + (" — [⬇ TransNetV2 받기] 로 받으세요 (약 31MB)"
                                           if not st.get("있음") else ""))
        except Exception as e:
            self.tn_text.set(f"TransNetV2 상태를 보지 못했습니다: {e}")
        try:
            import bootstrap as bi
            S = self.panel.settings() if hasattr(self.panel, "settings") else {}
            model = str(S.get("모델") or "large-v3-turbo")
            w_ok = bi.has_whisper()
            m_ok = bi.model_cached(model) if w_ok else False
            c_ok, c_note = bi.cohere_state()
            self.stt_text.set(f"Whisper: {'라이브러리 ✓' if w_ok else '없음'} · "
                              f"모델 {model} {'✓' if m_ok else '없음'}   |   "
                              f"Cohere: {c_note}")
        except Exception as e:
            self.stt_text.set(f"음성 모델 상태를 보지 못했습니다: {e}")

    def _say(self, msg):
        self._q.put(str(msg))

    def _drain(self):
        got = []
        try:
            while True:
                got.append(self._q.get_nowait())
        except Exception:
            pass
        if got:
            text = got[-1]
            try:
                self.status.set(text)
                self.app.log("  " + text)
            except Exception:
                pass
        if self._busy:
            try:
                self.after(200, self._drain)
            except Exception:
                pass
        else:
            # 다 끝났으면 상태 한 번 더 그리고 멈춤
            if got:
                self.refresh()

    def _run(self, title, fn):
        if self._busy:
            self.status.set("지금 다른 준비가 돌고 있습니다 — 끝난 뒤에 눌러 주세요.")
            return
        self._busy = True
        self.status.set(title + " 시작…")
        self._drain()

        def work():
            try:
                fn(self._say)
                self._say("✔ " + title + " 끝났습니다")
            except Exception as e:
                self._say("✖ " + title + " 실패: " + str(e))
            finally:
                self._busy = False
                # v2.1.9 — 작업 스레드에서 Tk(self.after)를 부르지 않고 화면 스레드 큐로 넘깁니다
                try:
                    self.app.q.put(("call", self.refresh))
                except Exception:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def prepare_face(self):
        """얼굴 인식 준비 — 패널의 단추와 같은 일(OpenCV 설치 + 모델 받기)"""
        try:
            self.panel.prepare_face_engine()
            self.status.set("얼굴 인식 준비를 시작했습니다 — 진행 기록을 보세요")
        except Exception as e:
            self.status.set(f"얼굴 인식 준비를 시작하지 못했습니다: {e}")
        self.after(1200, self.refresh)

    def download_transnet(self):
        import transnet as tn
        self._run("TransNetV2 모델 받기", lambda say: tn.download(progress=say))

    def install_whisper(self):
        import bootstrap as bi
        self._run("Whisper 설치", lambda say: bi.install_whisper(say))

    def install_cohere(self):
        import bootstrap as bi
        self._run("Cohere 환경 설치", lambda say: bi.install_cohere(say))

    def _offset_row(self, parent, row, label, var):
        """보정 한 줄 — [◀ -1초] [◀ -0.5] [0] [+0.5 ▶] [+1초 ▶] + 값 칸 (v2.1.6)

        미리보기 창과 같은 방향입니다 — `-` 는 더 이른 쪽, `+` 는 더 늦은 쪽.
        누르면 값이 그만큼 더해지고, `0` 은 0으로 되돌립니다.
        """
        fr = _flow(parent, gap=4)
        fr.grid(row=row, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 4))
        fr.add(tk.Label(fr, text=label, bg=CARD, fg=TEXT, font=F_BOLD))
        for text, delta in (("◀-1초", -1.0), ("-0.5", -0.5), ("0", 0.0),
                            ("+0.5", 0.5), ("+1초▶", 1.0)):
            if delta == 0:
                cmd = (lambda v=var: (v.set("0"), self._offset_note()))
            else:
                cmd = (lambda d=delta, v=var: (self._nudge(v, d), self._offset_note()))
            fr.add(ttk.Button(fr, text=text, width=4, cursor="hand2", command=cmd))
        fr.add(ttk.Entry(fr, textvariable=var, width=6, font=F_SMALL, justify="center"))
        fr.add(tk.Label(fr, text="초", bg=CARD, fg=MUTED, font=F_SMALL))

    def _nudge(self, var, delta):
        """보정 값에 delta 를 더합니다 (-5.0 ~ +5.0초)"""
        try:
            cur = float(str(var.get()).strip().replace("초", "") or 0.0)
        except (TypeError, ValueError):
            cur = 0.0
        new = max(-5.0, min(5.0, round(cur + delta, 1)))
        var.set(f"{new:g}")
        return new

    def _offset_note(self):
        try:
            self.status.set(f"시작 보정 {_offset_text(self.v_start.get())}초 · "
                            f"끝 보정 {_offset_text(self.v_end.get())}초 — 저장해야 적용됩니다")
        except Exception:
            pass

    def save_close(self):
        try:
            start_off = max(-5.0, min(5.0, float(_offset_text(self.v_start.get()))) )
        except (TypeError, ValueError):
            start_off = 0.2
        try:
            end_off = max(-5.0, min(5.0, float(_offset_text(self.v_end.get()))))
        except (TypeError, ValueError):
            end_off = 0.0
        try:
            thr = max(0.2, min(0.9, float(str(self.v_tnthr.get()).strip() or 0.2)))
        except (TypeError, ValueError):
            thr = 0.2
        try:
            pvh = int(max(360, min(1080, int(float(str(self.v_pvh.get()).strip() or 480)))))
        except (TypeError, ValueError):
            pvh = 480
        try:
            pvf = max(15.0, min(30.0, float(str(self.v_pvf.get()).strip() or 20)))
        except (TypeError, ValueError):
            pvf = 20.0
        pmode = _preview_mode(self.v_pvmode.get())
        try:
            lm.save_land_settings({"시작보정": start_off, "끝보정": end_off,
                                   "장면전환기준": thr,
                                   "미리보기최대높이": pvh, "미리보기초당": pvf,
                                   "미리보기재생방식": pmode})
            if hasattr(self.panel, "_sync_adv_summary"):
                self.panel._sync_adv_summary()
            self.app.log(f"  · 모델·세부 설정 저장 — 시작 보정 {start_off:+g}초 · "
                         f"끝 보정 {end_off:+g}초 · 장면 기준 {thr:g} · "
                         f"미리보기 {pvh}px/{pvf:g}fps · {pmode}")
        except Exception as e:
            self.status.set(f"저장하지 못했습니다: {e}")
            return
        self.destroy()


class ExtractDialog(tk.Toplevel):
    """[🎞 영상에서 얼굴 뽑기 / 끝 화면 뽑기] — 후보를 그림으로 보여 주고 고른 것만 등록 (v2.1.5)

    얼굴은 우측 하단 수어 통역사 자리를 가리고, 큰 얼굴만 인물별로 묶어 보여 줍니다.
    끝 화면은 마지막 2분과 장면 전환 직후에서 골라 보여 줍니다.
    고른 사진은 기존 저장소(`아나운서_얼굴/` · `끝화면/`)에 그대로 등록되어
    다음 실행에도 계속 쓰입니다.
    """

    PER_ROW = 4
    THUMB_W, THUMB_H = 168, 95

    def __init__(self, panel, kind="얼굴"):
        super().__init__(panel)
        self.panel = panel
        self.app = panel.app
        self.kind = "끝화면" if str(kind).startswith("끝") else "얼굴"
        self.title("🎞 영상에서 " + ("얼굴 뽑기" if self.kind == "얼굴" else "끝 화면 뽑기"))
        self.configure(bg=CARD)
        try:
            self.transient(panel.winfo_toplevel())
        except Exception:
            pass
        self.video = tk.StringVar(value=str(panel.video_path() or ""))
        self.status = tk.StringVar(value="[🎞 뽑기]를 누르면 영상을 훑어 후보를 찾습니다.")
        self.items = []
        self.checks = {}
        self._photos = []
        self._q = __import__("queue").Queue()
        self._busy = False
        self._build()
        self._drain()
        try:
            self.grab_set()
        except Exception:
            pass

    def _build(self):
        body = tk.Frame(self, bg=CARD, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=1)
        tk.Label(body, text=("얼굴 — 수어 자리는 가리고 큰 얼굴만 (인물별 대표 컷)" if self.kind == "얼굴"
                             else "끝 화면 — 마지막 2분 · 장면 전환 직후"),
                 bg=CARD, fg=HEAD, font=F_HEAD, anchor="w").grid(row=0, column=0, sticky="ew")
        top = _flow(body, gap=6)
        top.grid(row=1, column=0, sticky="ew", pady=(6, 4))
        top.add(tk.Label(top, text="영상", bg=CARD, fg=TEXT, font=F_BOLD))
        self.l_video = tk.Label(top, textvariable=self.video, bg=CARD, fg=MUTED,
                                font=F_SMALL, anchor="w")
        top.add(self.l_video)
        top.add(ttk.Button(top, text="📂 다른 영상…", cursor="hand2", command=self.pick_video))
        self.b_pick = ttk.Button(top, text="🎞 뽑기", cursor="hand2", command=self.start)
        top.add(self.b_pick)
        self.grid_frame = tk.Frame(body, bg=CARD)
        self.grid_frame.grid(row=2, column=0, sticky="nsew", pady=(6, 4))
        body.grid_rowconfigure(2, weight=1)
        tk.Label(body, textvariable=self.status, bg=CARD, fg=ACCENT, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(680)).grid(
            row=3, column=0, sticky="ew", pady=(4, 6))
        foot = _flow(body, gap=6)
        foot.grid(row=4, column=0, sticky="ew")
        foot.add(ttk.Button(foot, text=("✔ 선택 얼굴 등록" if self.kind == "얼굴"
                                        else "✔ 선택 끝 화면 등록"), cursor="hand2",
                            command=self.register))
        foot.add(ttk.Button(foot, text="전체 해제", cursor="hand2", command=self.uncheck_all))
        foot.add(ttk.Button(foot, text="닫기", cursor="hand2", command=self.destroy))

    def pick_video(self):
        path = filedialog.askopenfilename(
            title="영상 고르기",
            filetypes=[("영상", "*.mp4 *.mov *.mkv *.mxf *.avi *.ts *.m4v"), ("모든 파일", "*.*")],
            parent=self)
        if path:
            self.video.set(path)

    # ------------------------------------------------------------ 뽑기
    def start(self):
        path = str(self.video.get() or "").strip()
        ff = getattr(self.app, "ffmpeg", None)
        if not path:
            self.status.set("영상을 먼저 고르세요 — [📂 다른 영상…]")
            return
        if not ff:
            self.status.set("ffmpeg 가 없어 영상을 훑지 못합니다.")
            return
        ffprobe = getattr(self.app, "ffprobe", None)
        if self._busy:
            return
        self._busy = True
        self.status.set("영상을 훑는 중…")
        kind = self.kind

        def work():
            import face_extract as fx
            try:
                total = lm.duration_of(ffprobe, path) if ffprobe else 0.0
                if kind == "얼굴":
                    got = fx.face_candidates(ff, path, total=total, count=8,
                                             progress=self._say)
                else:
                    got = fx.end_candidates(ff, path, total=total, count=8,
                                            progress=self._say)
                self._q.put(("done", got))
            except Exception as e:
                self._q.put(("fail", str(e)))

        threading.Thread(target=work, daemon=True).start()
        self.after(250, self._drain)

    def _say(self, msg):
        self._q.put(("log", str(msg)))

    def _drain(self):
        try:
            while True:
                kind, payload = self._q.get_nowait()
                if kind == "log":
                    self.status.set(payload)
                    try:
                        self.app.log("  " + payload)
                    except Exception:
                        pass
                elif kind == "done":
                    self._busy = False
                    self.show_items(payload)
                    return
                elif kind == "fail":
                    self._busy = False
                    self.status.set("⚠ " + payload)
                    return
        except Exception:
            pass
        if self._busy:
            try:
                self.after(250, self._drain)
            except Exception:
                pass

    def show_items(self, items):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.checks = {}
        self._photos = []
        self.items = list(items or [])
        if not self.items:
            self.status.set("후보를 찾지 못했습니다" + (" — 영상 후반이 단순한 화면일 수 있습니다"
                                                    if self.kind == "끝화면" else
                                                    " — 얼굴이 크게 나오는 장면이 없습니다"))
            return
        try:
            from PIL import Image, ImageTk
        except Exception:
            self.status.set("사진을 보여 주려면 Pillow 가 필요합니다 (pip install pillow)")
            return
        for i, it in enumerate(self.items):
            cell = tk.Frame(self.grid_frame, bg=CARD, highlightbackground=CARD_LINE,
                            highlightthickness=1)
            cell.grid(row=i // self.PER_ROW, column=i % self.PER_ROW, padx=4, pady=4)
            try:
                img = Image.open(it["사진"])
                img.thumbnail((self.THUMB_W, self.THUMB_H))
                photo = ImageTk.PhotoImage(img)
                self._photos.append(photo)
                lb = tk.Label(cell, image=photo, bg="#000000", cursor="hand2")
                lb.pack()
            except Exception:
                lb = tk.Label(cell, text="(사진 없음)", bg=CARD, fg=MUTED, font=F_SMALL)
                lb.pack()
            var = tk.BooleanVar(value=True)
            self.checks[it["사진"]] = var
            cap = (f"인물 {it.get('인물')} · {lm.fmt_clock(float(it.get('시간') or 0))}"
                   if self.kind == "얼굴" else
                   f"{lm.fmt_clock(float(it.get('시간') or 0))} · {it.get('왜') or ''}")
            uw.BigCheck(cell, text=cap, variable=var, bg=CARD, fg=TEXT, font=F_SMALL,
                        pady=1, cursor="hand2").pack(pady=(2, 3))
            cell._var = var
            cell.bind("<Button-1>", lambda _e, v=var: v.set(not v.get()))
        self.status.set(f"후보 {len(self.items)}장 — 등록할 것만 체크하고 아래 단추를 누르세요")

    def uncheck_all(self):
        for var in self.checks.values():
            var.set(False)

    # ------------------------------------------------------------ 등록
    def register(self):
        paths = [p for p, var in self.checks.items() if bool(var.get())]
        if not paths:
            self.status.set("등록할 사진을 하나 이상 체크하세요.")
            return
        import face_extract as fx
        try:
            if self.kind == "얼굴":
                added, failed = fx.register_faces(paths, log=self.status.set)
            else:
                added, failed = fx.register_end(paths, log=self.status.set)
        except Exception as e:
            self.status.set(f"등록하지 못했습니다: {e}")
            return
        msg = f"{len(added)}장 등록했습니다"
        if failed:
            msg += " · 실패 " + "; ".join(f"{Path(p).name}({why})" for p, why in failed[:3])
        self.status.set(msg)
        try:
            self.app.log("  · " + msg)
            if self.kind == "얼굴":
                self.panel.refresh_face_note()
            else:
                self.panel.refresh_end_note()
        except Exception:
            pass


class NewsDeskDialog(tk.Toplevel):
    """[📰 뉴스데스크 불러오기] — 큐시트의 리포트를 구간으로 한 번에 채웁니다 (v2.1.0)

    세 가지 길: 서버(HTTP) · 자료 폴더 · 내보낸 JSON/XML 파일.
    불러온 항목은 목록에서 하나씩 체크를 풀어 뺄 수 있고, [구간에 채우기]를 누르면
    구간 수·기사 본문(첫/끝 문장)·유튜브 제목이 한꺼번에 들어갑니다.

    v2.1.5 — **자를 번호**(예: `3, 5, 6, 7`) 칸과 **누적** 칸을 더했습니다.
      · 리포트 항목(R)은 불러올 때 저절로 체크됩니다.
      · 번호를 적고 [번호만 고르기]를 누르면 그 항목만 남습니다.
      · 고른 항목의 누적·소요를 분석기에 넘겨, 영상 전체가 아니라 그 예상 시간대만
        훑어 훨씬 빠르고 정확하게 자릅니다.
    """

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.app = panel.app
        self.title("뉴스데스크 큐시트 불러오기")
        self.configure(bg=CARD)
        try:
            self.transient(panel.winfo_toplevel())
        except Exception:
            pass
        S = lm.load_land_settings()
        self.url = tk.StringVar(value=str(S.get("뉴스데스크주소") or nd.DEFAULT_URL))
        self.folder = tk.StringVar(value=str(S.get("뉴스데스크자료폴더") or ""))
        self.date = tk.StringVar(value=time.strftime("%Y-%m-%d"))
        self.program = tk.StringVar(value=str(S.get("뉴스데스크프로그램") or ""))
        self.name = tk.StringVar(value="")
        self.pin = tk.StringVar(value="")
        self.pw = tk.StringVar(value="")
        self.only_report = tk.BooleanVar(value=lm._b(S.get("뉴스데스크리포트만"), True))
        self.skip_skip = tk.BooleanVar(value=True)
        # v2.1.5 — 자를 번호 · 프로그램 시작 보정(초)
        self.numbers = tk.StringVar(value="")
        self.offset = tk.StringVar(value=f"{float(S.get('뉴스데스크시작보정') or 0.0):g}")
        self.status = tk.StringVar(value="서버에서 [🔄 불러오기]를 누르거나, 자료 폴더·JSON 파일을 고르세요.")
        self.items = []
        self.info = {}
        self.checked = set()
        self._programs = []
        self._build()
        self._fit()
        try:
            self.grab_set()
        except Exception:
            pass

    # ------------------------------------------------------------ 화면
    def _build(self):
        top = tk.Frame(self, bg=CARD, padx=12, pady=10)
        top.pack(fill="both", expand=True)
        top.grid_columnconfigure(1, weight=1)
        r = 0
        tk.Label(top, text="서버 주소", bg=CARD, fg=TEXT, font=F_BOLD).grid(
            row=r, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.url, font=F_INPUT).grid(
            row=r, column=1, sticky="ew", padx=(6, 6))
        ttk.Button(top, text="📁 폴더 고르기", command=self.pick_folder).grid(row=r, column=2)
        r += 1
        tk.Label(top, text="자료 폴더", bg=CARD, fg=TEXT, font=F_BOLD).grid(
            row=r, column=0, sticky="w")
        ff = _flow(top, gap=4)
        ff.grid(row=r, column=1, columnspan=2, sticky="ew", padx=(6, 0))
        ff.add(ttk.Entry(ff, textvariable=self.folder, font=F_SMALL, width=24))
        ff.add(ttk.Button(ff, text="📁 자료 폴더에서", width=15, cursor="hand2",
                          command=self.load_folder))
        r += 1
        tk.Label(top, text="로그인 (데스크 비밀번호 또는 이름+PIN)", bg=CARD, fg=MUTED,
                 font=F_SMALL).grid(row=r, column=0, columnspan=3, sticky="w", pady=(6, 0))
        r += 1
        lf = tk.Frame(top, bg=CARD)
        lf.grid(row=r, column=0, columnspan=3, sticky="ew")
        tk.Label(lf, text="비밀번호", bg=CARD, fg=TEXT, font=F_SMALL).pack(side="left")
        ttk.Entry(lf, textvariable=self.pw, show="●", width=14, font=F_SMALL).pack(
            side="left", padx=(4, 10))
        tk.Label(lf, text="이름", bg=CARD, fg=TEXT, font=F_SMALL).pack(side="left")
        ttk.Entry(lf, textvariable=self.name, width=10, font=F_SMALL).pack(side="left", padx=(4, 8))
        tk.Label(lf, text="PIN", bg=CARD, fg=TEXT, font=F_SMALL).pack(side="left")
        ttk.Entry(lf, textvariable=self.pin, show="●", width=7, font=F_SMALL).pack(
            side="left", padx=(4, 0))
        r += 1
        df = tk.Frame(top, bg=CARD)
        df.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        tk.Label(df, text="날짜", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Entry(df, textvariable=self.date, width=12, font=F_SMALL).pack(side="left", padx=(4, 10))
        tk.Label(df, text="프로그램", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        self.cb_program = ttk.Combobox(df, textvariable=self.program, width=18, font=F_SMALL)
        self.cb_program.pack(side="left", padx=(4, 0))
        r += 1
        # v2.1.6 — 불러오는 길을 세 가지로 (사용자가 정한 차례 그대로)
        #   ① 🌐 서버 접속  ② 📷 사진 선택  ③ 📂 파일 불러오기 (XML·JSON)
        bf = _flow(top, gap=6)
        bf.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.b_load = ttk.Button(bf, text="🌐 서버 접속", width=13, cursor="hand2",
                                 command=self.load_server)
        bf.add(self.b_load)
        bf.add(ttk.Button(bf, text="📷 사진 선택", width=13, cursor="hand2",
                          command=self.load_photo))
        bf.add(ttk.Button(bf, text="📂 파일 불러오기 (XML)", width=20, cursor="hand2",
                          command=self.load_file))
        r += 1
        of = tk.Frame(top, bg=CARD)
        of.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        uw.BigCheck(of, text="리포트만 (단신·대담·스팟 등 빼기)", variable=self.only_report,
                    bg=CARD, fg=TEXT, font=F_SMALL, pady=1).pack(side="left")
        uw.BigCheck(of, text="SKIP 항목 빼기", variable=self.skip_skip,
                    bg=CARD, fg=TEXT, font=F_SMALL, pady=1).pack(side="left", padx=(10, 0))
        ttk.Button(of, text="↻", width=3, command=self.refresh_list_note).pack(side="right")
        r += 1
        # v2.1.5 — 자를 번호(예: 3, 5, 6, 7) · 프로그램 시작 보정(초)
        nf = _flow(top, gap=6)
        nf.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        nf.add(tk.Label(nf, text="자를 번호", bg=CARD, fg=HEAD, font=F_BOLD))
        self.e_numbers = ttk.Entry(nf, textvariable=self.numbers, width=20, font=F_SMALL)
        nf.add(self.e_numbers)
        nf.add(ttk.Button(nf, text="✓ 번호만 고르기", cursor="hand2",
                          command=self.apply_numbers))
        nf.add(ttk.Button(nf, text="리포트만 체크", cursor="hand2",
                          command=self.check_reports))
        nf.add(ttk.Button(nf, text="전체 체크", cursor="hand2", command=self.check_all))
        nf.add(tk.Label(nf, text="시작 보정", bg=CARD, fg=MUTED, font=F_SMALL))
        nf.add(ttk.Entry(nf, textvariable=self.offset, width=5, font=F_SMALL,
                         justify="center"))
        nf.add(tk.Label(nf, text="초", bg=CARD, fg=MUTED, font=F_SMALL))
        r += 1
        box = tk.Frame(top, bg=CARD)
        box.grid(row=r, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        top.grid_rowconfigure(r, weight=1)
        self.tree = ttk.Treeview(box, columns=("chk", "no", "kind", "len", "cum", "title"),
                                 show="headings", height=10)
        for key, text, width in (("chk", "✔", 32), ("no", "NO", 48), ("kind", "구분", 58),
                                 ("len", "소요", 58), ("cum", "누적", 58),
                                 ("title", "기사 제목", 360)):
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, anchor=("center" if key != "title" else "w"),
                             stretch=(key == "title"))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._edit_row)     # v2.1.6 — 사진 인식 오타 고치기
        r += 1
        tk.Label(top, textvariable=self.status, bg=CARD, fg=MUTED, font=F_SMALL,
                 anchor="w", justify="left", wraplength=_wrap_len(620)).grid(
            row=r, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        r += 1
        foot = tk.Frame(top, bg=CARD)
        foot.grid(row=r, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.b_fill = ttk.Button(foot, text="✅ 구간에 채우기", command=self.apply)
        self.b_fill.pack(side="right")
        ttk.Button(foot, text="닫기", command=self.destroy).pack(side="right", padx=(0, 6))

    def _fit(self):
        try:
            self.update_idletasks()
            w = max(720, min(1100, self.winfo_reqwidth()))
            h = max(560, min(900, self.winfo_reqheight()))
            self.geometry(f"{int(w)}x{int(h)}")
            parent = self.panel.winfo_toplevel()
            x = parent.winfo_rootx() + max(0, (parent.winfo_width() - int(w)) // 2)
            y = parent.winfo_rooty() + max(0, (parent.winfo_height() - int(h)) // 3)
            self.geometry(f"+{x}+{y}")
        except Exception:
            pass

    # ------------------------------------------------------------ 입력·불러오기
    def pick_folder(self):
        d = filedialog.askdirectory(title="뉴스데스크 자료 폴더 (cuesheets·articles 가 있는 곳)",
                                    initialdir=self.folder.get() or None, parent=self)
        if d:
            self.folder.set(d)

    def _types(self):
        return nd.REPORT_TYPES if self.only_report.get() else ()

    def load_server(self):
        url = self.url.get().strip()
        date = self.date.get().strip()
        program = self.program.get().strip()
        pw = self.pw.get().strip()
        name = self.name.get().strip()
        pin = self.pin.get().strip()
        self.status.set("뉴스데스크에서 불러오는 중…")
        try:
            self.b_load.configure(state="disabled")
        except Exception:
            pass
        # v2.1.9 — 작업 스레드에서 Tk 변수를 읽지 않게 여기서 미리 캡처합니다
        types = tuple(self._types() or ())
        skip_skip = bool(self.skip_skip.get())

        def work():
            try:
                token = None
                if pw or (name and pin):
                    token, _user = nd.login(url, password=pw, name=name, pin=pin)
                programs = []
                try:
                    programs = nd.list_programs(url, token)
                except Exception:
                    programs = []
                news = program
                if not news and programs:
                    news = programs[0]["id"]
                if not news:
                    cues = nd.list_cuesheets(url, token, date)
                    if cues:
                        news = str(cues[0].get("news_id") or "")
                if not news:
                    raise nd.NewsDeskError("불러올 뉴스(프로그램)를 찾지 못했습니다 — 이름을 적어 주세요")
                items, info = nd.server_items(url, token, date, news, types=types,
                                              skip_skip=skip_skip)
                self.app.q.put(("call", lambda: self.show_items(items, info, programs, news)))
            except Exception as e:
                msg = str(e)
                self.app.q.put(("call", lambda: self.fail(msg)))

        threading.Thread(target=work, daemon=True).start()

    def load_folder(self):
        folder = self.folder.get().strip()
        if not folder:
            messagebox.showinfo("뉴스데스크", "자료 폴더를 먼저 골라 주세요.\n"
                                "(뉴스데스크의 data 폴더 — cuesheets·articles 가 있는 곳)",
                                parent=self)
            return
        try:
            items, info = nd.folder_items(folder, date=self.date.get().strip(),
                                          news=self.program.get().strip(),
                                          types=self._types(),
                                          skip_skip=self.skip_skip.get())
            self.show_items(items, info)
        except Exception as e:
            self.fail(str(e))

    def load_file(self):
        path = filedialog.askopenfilename(
            title="뉴스데스크 큐시트 (JSON · 송출 XML)",
            filetypes=[("큐시트", "*.json *.xml"), ("JSON", "*.json"), ("XML", "*.xml"),
                       ("모든 파일", "*.*")], parent=self)
        if not path:
            return
        try:
            items, info = nd.folder_items(self.folder.get().strip(), path=path,
                                          types=self._types(),
                                          skip_skip=self.skip_skip.get())
            self.show_items(items, info)
            if items and not any(str(i.get("본문") or "").strip() for i in items):
                self.status.set((self.status.get() + "  ※ 이 파일에는 본문이 없습니다 — "
                                 "서버나 자료 폴더로 불러오면 본문(첫/끝 문장)까지 채워집니다."))
        except Exception as e:
            self.fail(str(e))

    def load_photo(self):
        """[📷 사진 선택] — 큐시트를 찍은 사진에서 표(NO·소요·누적·제목)를 읽습니다 (v2.1.6)

        · 표의 가로·세로 줄을 먼저 찾아 칸마다 읽고, 줄을 못 찾으면 글자 상자로 줄을 묶습니다.
        · 읽은 값은 아래 목록에 그대로 올라오고, 틀린 칸은 줄을 두 번 눌러 고칠 수 있습니다.
        · 처음 한 번은 한국어 인식 모델(약 23MB)을 내려받습니다.
        """
        path = filedialog.askopenfilename(
            title="큐시트 사진 (표가 크게 나온 사진)",
            filetypes=[("사진", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
                       ("모든 파일", "*.*")], parent=self)
        if not path:
            return
        self.photo_path = path
        self.status.set("사진에서 큐시트 표를 읽는 중… (처음 한 번은 한국어 모델을 받습니다)")
        try:
            self.b_load.configure(state="disabled")
        except Exception:
            pass
        self.app.log(f"  · 큐시트 사진: {path}")
        # Tk 값은 창(메인 실)에서 미리 읽어 둡니다 — 다른 실에서 Tk 를 건드리지 않게
        types = tuple(self._types() or ())
        skip_skip = bool(self.skip_skip.get())

        def work():
            try:
                import cue_ocr as co
                items, info = co.cue_items_from_image(
                    path, types=types, skip_skip=skip_skip,
                    progress=lambda m: self.app.q.put("  " + str(m)))
                self.app.q.put(("call", lambda: self.show_photo(items, info)))
            except Exception as e:
                msg = str(e)
                self.app.q.put(("call", lambda: self.fail(msg)))

        threading.Thread(target=work, daemon=True).start()

    def show_photo(self, items, info):
        """사진에서 읽은 표 → 목록 (줄을 두 번 누르면 고치기)"""
        try:
            self.b_load.configure(state="normal")
        except Exception:
            pass
        self.show_items(items, info)
        self.items = [it for it in self.items]
        self.status.set(nd.summary_line(items, info)
                        + "  · 사진에서 읽었습니다 — 틀린 칸은 줄을 두 번 눌러 고치세요")

    def _edit_row(self, event=None):
        """줄을 두 번 누르면 NO·소요·누적·제목을 고칩니다 (사진 인식 오타 수정)"""
        try:
            row = self.tree.identify_row(event.y) if event is not None else ""
            if not row:
                return
            no = int(row)
        except Exception:
            return
        it = next((i for i in self.items if int(i.get("순번") or 0) == no), None)
        if it is None:
            return
        CueRowEditDialog(self, it)

    # ------------------------------------------------------------ 목록
    def show_items(self, items, info=None, programs=None, news=None):
        try:
            self.b_load.configure(state="normal")
        except Exception:
            pass
        self.items = list(items or [])
        self.info = dict(info or {})
        self.checked = set()
        for k, it in enumerate(self.items):
            no = int(it.get("순번") or k + 1)
            # v2.1.5 — 리포트(A/VCR R 등)는 불러올 때 저절로 체크
            badge = str(it.get("배지") or "")
            kind = str(it.get("구분") or "")
            if kind == "리포트" or ("R" in badge.upper()) or not badge:
                self.checked.add(no)
        if not self.checked:                      # 리포트 표시가 없으면 전부
            self.checked = {int(i.get("순번") or k + 1) for k, i in enumerate(self.items)}
        if programs:
            self._programs = programs
            try:
                self.cb_program.configure(values=[f"{p['name']} ({p['id']})" for p in programs])
            except Exception:
                pass
        if news and not self.program.get().strip():
            self.program.set(str(news))
        self.refresh_list_note()

    def refresh_list_note(self):
        try:
            for row in self.tree.get_children():
                self.tree.delete(row)
        except Exception:
            pass
        running = 0
        for it in self.items:
            no = int(it.get("순번") or 0)
            dur = int(it.get("길이") or 0)
            cum = it.get("누적")
            if cum in (None, ""):
                cum = running
            running = int(cum) + dur
            if it.get("인쇄누적") not in (None, ""):
                cum = it.get("인쇄누적")      # v2.1.6 — 종이와 같은 값으로 보여 줌
            mark = "✔" if no in self.checked else ""
            # 사진에서 읽은 줄은 본문이 없는 게 당연하므로 표시하지 않습니다 (v2.1.6)
            body = ("" if (str(it.get("본문") or "").strip() or it.get("사진"))
                    else "  (본문 없음)")
            self.tree.insert("", "end", iid=str(no),
                             values=(mark, no, it.get("배지") or it.get("구분") or "",
                                     f"{dur // 60}:{dur % 60:02d}",
                                     nd.cumulative_text(cum),
                                     str(it.get("제목") or "") + body))
        self.status.set(nd.summary_line(self.items, self.info)
                        + ("  · 줄을 누르면 넣고/빼기 · 번호는 쉼표로" if self.items else ""))
        try:
            self.b_fill.configure(state=("normal" if self._picked() else "disabled"))
        except Exception:
            pass

    # ------------------------------------------------------------ 번호 고르기 (v2.1.5)
    def apply_numbers(self):
        """[✓ 번호만 고르기] — '3, 5, 6, 7' 처럼 적은 번호만 남깁니다"""
        nums_all = [int(i.get("순번") or 0) for i in self.items]
        nums = nd.parse_numbers(self.numbers.get(), allowed=nums_all)
        if not nums:
            self.status.set("번호를 읽지 못했습니다 — 예: 3, 5, 6, 7 (없는 번호는 빼고 골랐습니다)")
            return
        self.checked = set(nums)
        self.refresh_list_note()
        picked = [i for i in self.items if int(i.get("순번") or 0) in self.checked]
        cum = ", ".join(f"{i.get('순번')}({nd.cumulative_text(i.get('누적') or 0)})"
                        for i in picked[:8])
        self.status.set(f"고른 번호 {len(nums)}개 — {cum}"
                        + (" …" if len(picked) > 8 else ""))

    def check_reports(self):
        """리포트 항목만 체크 (단신·CM 등 빼기)"""
        self.checked = set()
        for k, it in enumerate(self.items):
            badge = str(it.get("배지") or "").upper()
            if str(it.get("구분") or "") == "리포트" or "R" in badge:
                self.checked.add(int(it.get("순번") or k + 1))
        if not self.checked:
            return self.check_all()
        self.refresh_list_note()

    def check_all(self):
        self.checked = {int(i.get("순번") or k + 1) for k, i in enumerate(self.items)}
        self.refresh_list_note()

    def _picked(self):
        return [i for i in self.items if int(i.get("순번") or 0) in self.checked]

    def _on_click(self, event):
        try:
            row = self.tree.identify_row(event.y)
            if not row:
                return
            no = int(row)
            if no in self.checked:
                self.checked.discard(no)
            else:
                self.checked.add(no)
            self.refresh_list_note()
        except Exception:
            pass

    def fail(self, msg):
        try:
            self.b_load.configure(state="normal")
        except Exception:
            pass
        self.status.set("⚠ " + str(msg))

    def apply(self):
        picked = self._picked()
        if not picked:
            messagebox.showinfo("뉴스데스크", "넣을 항목을 하나 이상 골라 주세요.", parent=self)
            return
        try:
            lm.save_land_settings({"뉴스데스크주소": self.url.get().strip(),
                                   "뉴스데스크자료폴더": self.folder.get().strip(),
                                   "뉴스데스크프로그램": self.program.get().strip(),
                                   "뉴스데스크리포트만": bool(self.only_report.get()),
                                   "뉴스데스크시작보정": self.offset_value()})
        except Exception:
            pass
        n = self.panel.apply_newsdesk(picked, self.info, offset=self.offset_value())
        try:
            self.app.log(f"  · 뉴스데스크에서 {n}개 항목을 구간에 채웠습니다")
            if picked:
                self.app.log("    예상 시간대: " + " · ".join(
                    f"{it.get('순번')} {nd.cumulative_text(it.get('누적') or 0)}"
                    for it in picked[:8]))
        except Exception:
            pass
        self.destroy()

    def offset_value(self):
        """'프로그램 시작 = 영상 몇 초' 보정 값 (음수·이상값은 0)"""
        try:
            return float(str(self.offset.get()).strip() or 0.0)
        except (TypeError, ValueError):
            return 0.0


class CueRowEditDialog(tk.Toplevel):
    """큐시트 줄 하나 고치기 (v2.1.6)

    사진에서 읽은 큐시트는 글자 하나쯤 틀릴 수 있습니다. 그래서 목록에서 줄을 두 번 누르면
    `NO · 소요 · 누적 · 제목 · 구분` 을 그 자리에서 고칩니다.
    · `누적` 은 **종이에 인쇄된 값**(그 줄이 끝나는 시각)입니다. 저장할 때 프로그램이 쓰는
      '시작 시각'(누적 - 소요)으로 바꿔 담습니다.
    """

    def __init__(self, dlg, item):
        super().__init__(dlg)
        self.dlg = dlg
        self.item = item
        self.app = dlg.app
        self.printed = item.get("인쇄누적")
        self.title("큐시트 줄 고치기")
        self.configure(bg=CARD)
        try:
            self.transient(dlg)
        except Exception:
            pass
        dur = int(item.get("길이") or 0)
        cum = int(self.printed) if self.printed not in (None, "") else int(item.get("누적") or 0)
        self.v_no = tk.StringVar(value=str(int(item.get("순번") or 0)))
        self.v_dur = tk.StringVar(value=_mmss_text(dur))
        self.v_cum = tk.StringVar(value=_mmss_text(cum))
        self.v_title = tk.StringVar(value=str(item.get("제목") or ""))
        self.v_kind = tk.StringVar(value=str(item.get("구분") or "리포트"))
        body = tk.Frame(self, bg=CARD, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)
        tk.Label(body, text="큐시트 줄 고치기", bg=CARD, fg=HEAD,
                 font=(FONT_NAME, 14, "bold"), anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="ew")
        tk.Label(body, text="누적은 종이에 인쇄된 값(그 줄이 끝나는 시각)입니다 — 소요를 빼서 시작 시각으로 씁니다.",
                 bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                 wraplength=_wrap_len(430)).grid(row=1, column=0, columnspan=2,
                                                 sticky="ew", pady=(2, 8))
        rows = (("NO", self.v_no, 6), ("소요", self.v_dur, 7),
                ("누적", self.v_cum, 7), ("제목", self.v_title, 30))
        r = 2
        for label, var, width in rows:
            tk.Label(body, text=label, bg=CARD, fg=TEXT, font=F_BOLD, anchor="w").grid(
                row=r, column=0, sticky="w", padx=(0, 8), pady=3)
            ttk.Entry(body, textvariable=var, width=width, font=F_BODY).grid(
                row=r, column=1, sticky="ew", pady=3)
            r += 1
        tk.Label(body, text="구분", bg=CARD, fg=TEXT, font=F_BOLD, anchor="w").grid(
            row=r, column=0, sticky="w", padx=(0, 8), pady=3)
        cb = ttk.Combobox(body, textvariable=self.v_kind, width=10, font=F_SMALL,
                          values=("리포트", "기타"), state="readonly")
        cb.grid(row=r, column=1, sticky="w", pady=3)
        r += 1
        foot = tk.Frame(body, bg=CARD)
        foot.grid(row=r, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(foot, text="저장", cursor="hand2", command=self.save).pack(side="right")
        ttk.Button(foot, text="취소", cursor="hand2", command=self.destroy).pack(
            side="right", padx=(0, 6))
        try:
            self.grab_set()
        except Exception:
            pass

    def save(self):
        import newsdesk_sync as nd
        it = self.item
        try:
            no = int(str(self.v_no.get()).strip() or 0)
        except (TypeError, ValueError):
            no = int(it.get("순번") or 0)
        dur = nd._mmss_to_sec(self.v_dur.get())
        cum = nd._mmss_to_sec(self.v_cum.get())
        if dur is None:
            dur = int(it.get("길이") or 0)
        if cum is None:
            cum = (int(it.get("인쇄누적") or 0) if self.printed not in (None, "")
                   else int(it.get("누적") or 0))
        it["순번"] = no
        it["길이"] = int(dur)
        it["제목"] = str(self.v_title.get()).strip()
        it["구분"] = str(self.v_kind.get()).strip() or "리포트"
        if self.printed not in (None, ""):
            it["인쇄누적"] = int(cum)
            it["누적"] = max(0, int(cum) - int(dur))
        else:
            it["누적"] = int(cum)
        if it["구분"] == "리포트" and not str(it.get("배지") or "").strip():
            it["배지"] = "VCR"
        dlg = self.dlg
        try:
            dlg.items.sort(key=lambda x: int(x.get("순번") or 0))
            dlg.checked = {int(i.get("순번") or 0) for i in dlg.items
                           if int(i.get("순번") or 0) in dlg.checked}
            if no not in dlg.checked:
                dlg.checked.add(no)
            dlg.refresh_list_note()
            dlg.status.set(f"구간 {no} 고침 — {_mmss_text(dur)} · "
                           f"누적 {_mmss_text(cum)} · {it['제목'][:40]}"
                           "  · [✅ 구간에 채우기]를 눌러 적용하세요")
            try:
                dlg.app.log(f"  · 큐시트 줄 {no} 고침 — {it['제목'][:40]}")
            except Exception:
                pass
        except Exception:
            pass
        self.destroy()


class ArticleDialog:
    """구간 기사 — 제목·시작 문장·끝 문장·본문을 칸으로 나눠 받습니다 (v1.5.3)

    왜 나눴나
      v1.5.2 까지는 큰 글칸 하나였고 '첫 줄 = 유튜브 제목, 나머지 = 본문' 규칙이었습니다.
      그래서 아나운서 첫 멘트 + 끝 멘트 **두 줄만** 넣으면 첫 줄이 제목으로 빠져
      끝 멘트 한 줄만 남았고, 그 한 문장이 말해진 3초만 구간으로 잡혔습니다.
      이제 칸이 따로 있어 프로그램이 '어디가 시작이고 어디가 끝인지' 헷갈리지 않습니다.
      (v1.5.3 이전 글은 첫 줄은 유튜브 제목으로도 쓰입니다 — 창을 열 때 그 규칙으로 나눕니다)
    """

    def __init__(self, panel, i):
        self.panel = panel
        self.i = i
        parent = top_window(panel)
        win = tk.Toplevel(parent)
        self.win = win
        win.title(f"구간 {i} · 기사 넣기")
        win.configure(bg=CARD)
        win.transient(parent)
        body = tk.Frame(win, bg=CARD)
        body.grid(row=0, column=0, sticky="nsew", padx=16, pady=14)
        win.grid_rowconfigure(0, weight=1)
        win.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(6, weight=1)

        tk.Label(body, text=f"구간 {i} 기사", bg=CARD, fg=HEAD,
                 font=(FONT_NAME, 15, "bold"), anchor="w").grid(
            row=0, column=0, sticky="ew")
        tk.Label(body, text=(
            "① [시작 문장]·[끝 문장]만 넣어도 시작~끝을 정확히 잡습니다 (2줄만 넣어도 됩니다).\n"
            "② 기사 전문은 [기사 본문 전문]에 붙여넣으세요 — 시작·끝 칸은 비워두셔도 됩니다.\n"
            "③ [유튜브 제목]을 비우면 본문 첫 문장(없으면 시작 문장)으로 채웁니다."),
            bg=CARD, fg=MUTED, font=F_SMALL, justify="left", anchor="w").grid(
            row=1, column=0, sticky="ew", pady=(6, 8))

        # ── [유튜브 제목] — 한 줄
        top = tk.Frame(body, bg=CARD)
        top.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        tk.Label(top, text="유튜브 제목", bg=CARD, fg=TEXT, font=F_BOLD,
                 width=11, anchor="w").pack(side="left")
        self.title_var = tk.StringVar(value="")
        self.title_entry = ttk.Entry(top, textvariable=self.title_var, font=F_BODY)
        self.title_entry.pack(side="left", fill="x", expand=True)
        tk.Label(top, text="비워도 됨", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(6, 0))

        self.start_box = self._sentence_row(body, 3, "시작 문장",
                                            "예: 여러분 안녕하십니까 — 이 자리를 시작으로 잡습니다")
        self.end_box = self._sentence_row(body, 4, "끝 문장",
                                          "예: ○○○뉴스 홍길동입니다 — 이 자리 끝까지 자릅니다")

        # ── [기사 본문 전문] — 여러 줄
        head = tk.Frame(body, bg=CARD)
        head.grid(row=5, column=0, sticky="ew", pady=(8, 4))
        tk.Label(head, text="기사 본문 전문", bg=CARD, fg=TEXT,
                 font=F_BOLD).pack(side="left")
        tk.Label(head, text="긴 원고를 통째로 — 비워도 됨", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(6, 0))
        self.count = tk.StringVar(value="")
        tk.Label(head, textvariable=self.count, bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="right")

        box = tk.Frame(body, bg=CARD)
        box.grid(row=6, column=0, sticky="nsew")
        box.grid_rowconfigure(0, weight=1)
        box.grid_columnconfigure(0, weight=1)
        self.body_box = tk.Text(box, width=64, height=8, font=F_BODY, wrap="word",
                                undo=True, relief="solid", bd=1, bg="#ffffff", fg=TEXT,
                                insertbackground=TEXT, padx=8, pady=6)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.body_box.yview)
        self.body_box.configure(yscrollcommand=bar.set)
        self.body_box.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self.txt = self.body_box              # 예전 이름 — 다른 코드·검사 호환

        tools = tk.Frame(body, bg=CARD)
        tools.grid(row=7, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(tools, text="📋 붙여넣기",
                   command=self.paste).pack(side="left")
        ttk.Button(tools, text="📄 .txt 파일",
                   command=self.load_file).pack(side="left", padx=(6, 0))
        tk.Label(tools, text="붙여넣기는 커서가 있는 칸에 들어갑니다", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(10, 0))

        foot = tk.Frame(body, bg=CARD)
        foot.grid(row=8, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(foot, text="저장", command=self.save).pack(side="right")
        ttk.Button(foot, text="취소", command=win.destroy).pack(side="right", padx=(0, 6))
        ttk.Button(foot, text="지우기", command=self.clear).pack(side="left")
        self.foot = foot
        win.bind("<Escape>", lambda _e: win.destroy())

        # 지금 값 채우기 — 예전에 한 칸으로 저장한 글은 첫 줄=제목 규칙으로 나눠 넣습니다
        f = art.article_fields(panel._articles.get(i) or "")
        self.title_var.set(f.get("제목") or "")
        self._set_box(self.start_box, f.get("시작") or "")
        self._set_box(self.end_box, f.get("끝") or "")
        self._set_box(self.body_box, f.get("본문") or "")
        for w in (self.title_entry, self.start_box, self.end_box, self.body_box):
            w.bind("<FocusIn>", lambda e, ww=w: setattr(self, "_last_focus", ww))
        self._last_focus = self.body_box
        for w in (self.start_box, self.end_box, self.body_box):
            w.bind("<<Modified>>", self._on_change)
        self.body_box.bind("<Control-Return>", lambda _e: (self.save(), "break")[1])
        self._on_change()
        self._fit_on_screen(parent)
        try:
            win.grab_set()
        except Exception:
            pass
        self.start_box.focus_set()

    # ---------------------------------------------------------------- 칸 만들기·읽기
    def _sentence_row(self, body, row, label, hint):
        """시작·끝 문장 — 두 줄까지 보이는 작은 글칸 (v1.5.3)"""
        host = tk.Frame(body, bg=CARD)
        host.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        host.grid_columnconfigure(1, weight=1)
        tk.Label(host, text=label, bg=CARD, fg=TEXT, font=F_BOLD,
                 width=11, anchor="nw").grid(row=0, column=0, sticky="nw")
        box = tk.Text(host, width=52, height=2, font=F_BODY, wrap="word", undo=True,
                      relief="solid", bd=1, bg="#ffffff", fg=TEXT,
                      insertbackground=TEXT, padx=6, pady=3)
        box.grid(row=0, column=1, sticky="ew")
        tk.Label(host, text=hint, bg=CARD, fg=MUTED, font=F_SMALL,
                 anchor="w", justify="left").grid(row=1, column=1, sticky="w",
                                                  pady=(2, 0))
        return box

    @staticmethod
    def _set_box(box, text):
        box.delete("1.0", "end")
        if text:
            box.insert("1.0", text)

    @staticmethod
    def _box_text(box):
        return box.get("1.0", "end").strip()

    def values(self):
        """화면의 네 칸 → (제목, 시작, 끝, 본문) (v1.5.3)"""
        return (self.title_var.get().strip(), self._box_text(self.start_box),
                self._box_text(self.end_box), self._box_text(self.body_box))

    def rendered(self):
        """저장될 글 — 표로 어느 칸인지 남깁니다 (v1.5.3)"""
        return art.format_article_text(*self.values())

    def _fit_on_screen(self, parent=None):
        """창을 화면 작업 영역 안에 맞춰 연다 — 아래 단추가 잘리지 않게 (v1.4.9)

        글이 길어도 창은 화면의 86% 높이를 넘지 않고, 넘는 만큼은 글 칸(스크롤)이
        줄어듭니다. [저장]·[취소] 줄은 늘 보입니다.
        """
        from ui_widgets import ui_scale, screen_workarea
        win = self.win
        try:
            win.update_idletasks()
        except Exception:
            pass
        u = ui_scale(win)
        wa_w, wa_h = screen_workarea(win)
        w = int(min(max(560 * u, win.winfo_reqwidth()), wa_w * 0.94))
        h = int(min(max(520 * u, win.winfo_reqheight()), wa_h * 0.86))
        x = y = None
        try:
            if parent is not None:
                pw, ph = int(parent.winfo_width()), int(parent.winfo_height())
                px, py = int(parent.winfo_rootx()), int(parent.winfo_rooty())
                if pw > 1 and ph > 1:
                    x = px + max(0, (pw - w) // 2)
                    y = py + max(0, (ph - h) // 2)
        except Exception:
            x = y = None
        if x is None or y is None:
            x = max(0, (wa_w - w) // 2)
            y = max(0, (wa_h - h) // 3)
        x = max(0, min(int(x), wa_w - w))
        y = max(0, min(int(y), wa_h - h))
        win.geometry(f"{w}x{h}+{x}+{y}")
        try:
            win.minsize(min(w, int(440 * u)), min(h, int(320 * u)))
        except Exception:
            pass
        return w, h

    def footer_visible(self):
        """[저장]·[취소] 줄이 창 안에 들어와 있는지 — 검사(tests_v149)가 씁니다"""
        try:
            self.win.update_idletasks()
            wh = int(self.win.winfo_height())
            bottom = int(self.foot.winfo_y()) + int(self.foot.winfo_height())
            return 0 <= int(self.foot.winfo_y()) and bottom <= wh + 1
        except Exception:
            return False

    def _on_change(self, _e=None):
        for box in (self.start_box, self.end_box, self.body_box):
            try:
                box.edit_modified(False)
            except Exception:
                pass
        n = len(self.body_box.get("1.0", "end").strip())
        parts = []
        if self._box_text(self.start_box):
            parts.append("시작")
        if self._box_text(self.end_box):
            parts.append("끝")
        if n:
            parts.append(f"본문 {n:,}자")
        self.count.set(" · ".join(parts) if parts else "비어 있음")

    def paste(self):
        """커서가 있던 칸에 붙여넣기 — 시작·끝·본문 어디든"""
        try:
            data = self.win.clipboard_get()
        except Exception:
            data = ""
        if not str(data or "").strip():
            messagebox.showinfo("기사 넣기", "클립보드에 글이 없습니다. 기사를 복사한 뒤 다시 눌러 주세요.",
                                parent=self.win)
            return
        w = getattr(self, "_last_focus", None) or self.body_box
        try:
            w.focus_set()
            w.insert("insert", data)
        except Exception:
            self.body_box.insert("insert", data)
        self._on_change()

    def load_file(self):
        path = filedialog.askopenfilename(
            parent=self.win, title=f"구간 {self.i} 기사 원고 (.txt)",
            filetypes=[("텍스트", "*.txt *.md"), ("모든 파일", "*.*")])
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace").strip()
        except Exception as e:
            messagebox.showwarning("기사 원고", f"파일을 읽지 못했습니다:\n{e}", parent=self.win)
            return
        if not text:
            messagebox.showwarning("기사 원고", "빈 파일입니다.", parent=self.win)
            return
        f = art.article_fields(text)
        self.title_var.set(f.get("제목") or "")
        self._set_box(self.start_box, f.get("시작") or "")
        self._set_box(self.end_box, f.get("끝") or "")
        self._set_box(self.body_box, f.get("본문") or "")
        self._on_change()

    def clear(self):
        self.title_var.set("")
        for box in (self.start_box, self.end_box, self.body_box):
            self._set_box(box, "")
        self._on_change()

    def save(self):
        self.panel.set_article(self.i, self.rendered())
        try:
            self.panel.app.save_state()
        except Exception:
            pass
        self.win.destroy()


class CandidateDialog(tk.Toplevel):
    """기사로 구간을 못 찾았을 때 — 후보 상위 3개에서 고르거나 직접 입력하게 (v1.4.4)

    예전에는 '찾은 구간이 없습니다' 한 줄만 남기고 조용히 끝나, 사용자가 무엇을
    고쳐야 하는지 알 수 없었습니다. 이제 원인(일치율·음성)과 후보 시각을 보여 주고
    [이 구간 쓰기]로 바로 채우거나, 구간 카드의 시작·끝 칸에 직접 적게 안내합니다.
    """

    def __init__(self, panel, misses):
        super().__init__(panel)
        self.panel = panel
        self.app = panel.app
        self.ui = float(getattr(self.app, "ui", 1.0) or 1.0)
        self.title("구간을 찾지 못했습니다 — 후보에서 고르세요")
        self.configure(bg=BG)
        self.transient(panel.winfo_toplevel())
        self.minsize(int(520 * self.ui), int(320 * self.ui))
        self._build(misses)
        try:
            uw.fit_window(self, parent=panel.winfo_toplevel(), min_w=int(640 * self.ui),
                          min_h=int(360 * self.ui), pad_w=int(28 * self.ui),
                          pad_h=int(28 * self.ui), max_frac=0.9)
        except Exception:
            pass
        try:                       # 본 창 뒤로 숨지 않게 (v1.2.2 와 같은 방식)
            self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.after(700, lambda: self._drop_top())
            self.focus_force()
        except Exception:
            pass

    def _drop_top(self):
        try:
            if self.winfo_exists():
                self.attributes("-topmost", False)
        except Exception:
            pass

    def _build(self, misses):
        head = tk.Frame(self, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        head.pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(head, text="구간을 찾지 못했습니다", bg=CARD, fg=HEAD,
                 font=(FONT_NAME, 16, "bold")).pack(side="left", padx=12, pady=9)
        tk.Label(head, text="후보를 고르면 시작·끝이 바로 채워집니다", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(0, 10))
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12)
        for f in list(misses)[:8]:
            box = tk.Frame(body, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
            box.pack(fill="x", pady=5)
            tk.Label(box, text=f"구간 {f.get('no')} — {f.get('이유') or '찾지 못함'}",
                     bg=CARD, fg=TEXT, font=F_BOLD, anchor="w", justify="left",
                     wraplength=int(560 * self.ui)).pack(fill="x", padx=12, pady=(8, 2))
            cands = list(f.get("후보") or [])
            if not cands:
                tk.Label(box, text="후보를 찾지 못했습니다 — 구간 카드에 시작·끝을 직접 적어 주세요.",
                         bg=CARD, fg=MUTED, font=F_SMALL, anchor="w").pack(fill="x", padx=12,
                                                                         pady=(0, 8))
                continue
            for n, c in enumerate(cands, 1):
                row = tk.Frame(box, bg=CARD)
                row.pack(fill="x", padx=12, pady=(0, 6))
                try:
                    label = (f"후보 {n}  {lm.fmt_clock_fine(c.get('start'))} ~ "
                             f"{lm.fmt_clock_fine(c.get('end'))}  · 일치 {float(c.get('score') or 0):.2f}")
                except Exception:
                    label = f"후보 {n}"
                tk.Label(row, text=label, bg=CARD, fg=TEXT, font=F_BODY,
                         anchor="w").pack(side="left", fill="x", expand=True)
                ttk.Button(row, text="이 구간 쓰기",
                           command=lambda no=f.get("no"), cc=c: self.use(no, cc)).pack(side="right")
        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=12, pady=(6, 12))
        tk.Label(foot, text="직접 입력: 구간 카드의 시작·끝 칸에 적으면 길이가 함께 계산됩니다.",
                 bg=BG, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Button(foot, text="닫기", command=self.destroy).pack(side="right")

    def use(self, no, cand):
        try:
            self.panel.apply_candidate(no, cand.get("start"), cand.get("end"))
        except Exception as e:
            try:
                self.app.log(f"  ※ 후보를 넣지 못했습니다: {e}")
            except Exception:
                pass
            return
        try:
            self.destroy()
        except Exception:
            pass
