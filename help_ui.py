# -*- coding: utf-8 -*-
"""도움말 · 수동 설치 복구 센터 (v2.0.3)

사용자 요청
    "윈도우에서 FFmpeg 설치 오류가 나서 터미널로 따로 실행해야 했는데, 매번 다운로드 주소와
     명령어를 찾기 힘들다 → 도움말/오류 창에 다 넣어 달라."

그래서 `[? 도움말]` 창에 **수동 설치 · 다운로드 주소** 탭을 두고, ffmpeg·ffprobe 와
얼굴 모델(YuNet·SFace)을 손으로 받아 넣을 수 있는 주소·명령어·폴더를 한자리에 모았습니다.
자동 내려받기가 실패하면(사내망 SSL·방화벽, 쓰기 권한) 그 이유와 함께 이 창을 바로 엽니다.

무엇이 들어 있나
  · FFmpeg / FFprobe
      - 프로그램 릴리즈에 함께 올려 둔 직접 링크(ffmpeg-only.zip · ffprobe-only.zip)
      - `winget install Gyan.FFmpeg` 명령어와 [명령어 복사]
      - [설치 폴더 열기] — 실제로 ffmpeg.exe 가 놓이는 폴더
  · 얼굴 모델 (YuNet / SFace)
      - OpenCV Zoo 의 ONNX 직접 주소와 [URL 복사]
      - [face_models 폴더 열기]
  · 실패 이유 해석 — SSL 인증서 · 방화벽/403 · 쓰기 권한 · 디스크 부족
"""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import shorts_maker as sm

APP_TITLE = "쇼츠 메이커 도움말"

# 프로그램 릴리즈에 함께 올려 둔 ffmpeg·ffprobe (사내망에서 gyan.dev 가 막혀도 받을 수 있게)
RELEASE_BASE = "https://github.com/ju78young/Shortmaker/releases/latest/download/"
FFMPEG_ASSETS = (("ffmpeg-only.zip", "ffmpeg.exe"), ("ffprobe-only.zip", "ffprobe.exe"))
FFMPEG_ASSET_URL = RELEASE_BASE + FFMPEG_ASSETS[0][0]
FFPROBE_ASSET_URL = RELEASE_BASE + FFMPEG_ASSETS[1][0]
FFMPEG_GYAN_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
WINGET_CMD = "winget install Gyan.FFmpeg"
BREW_CMD = "brew install ffmpeg"
# OpenCV Zoo — 얼굴 탐지(YuNet 0.2MB) · 얼굴 인식(SFace 37MB)
MODEL_URLS = {
    "YuNet (얼굴 탐지)": ("face_detection_yunet_2023mar.onnx",
                       "https://github.com/opencv/opencv_zoo/raw/main/models/"
                       "face_detection_yunet/face_detection_yunet_2023mar.onnx"),
    "SFace (얼굴 인식)": ("face_recognition_sface_2021dec.onnx",
                       "https://github.com/opencv/opencv_zoo/raw/main/models/"
                       "face_recognition_sface/face_recognition_sface_2021dec.onnx"),
}
OPENCV_PIP = "pip install opencv-python-headless numpy"
# v2.1.0 — 정밀 엔진(InsightFace): onnxruntime + SCRFD(탐지) + ArcFace(인식)
INSIGHT_PIP = "pip install onnxruntime"
INSIGHT_URLS = {
    "SCRFD det_10g.onnx (얼굴 탐지 16MB)":
        ("det_10g.onnx",
         "https://huggingface.co/public-data/insightface/resolve/main/models/buffalo_l/det_10g.onnx"),
    "ArcFace w600k_r50.onnx (얼굴 인식 166MB)":
        ("w600k_r50.onnx",
         "https://huggingface.co/public-data/insightface/resolve/main/models/buffalo_l/w600k_r50.onnx"),
}
INSIGHT_ZIP = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"

CARD = "#ffffff"
HEAD = "#1f4e79"
TEXT = "#20242a"
MUTED = "#6b7684"
BG = "#f4f6f9"


# ---------------------------------------------------------------- 경로·글자
def ffmpeg_dir():
    """ffmpeg.exe 를 두는 폴더 — 프로그램 폴더의 ffmpeg/ (없으면 만들지 않고 경로만)"""
    try:
        return Path(sm.BASE) / "ffmpeg"
    except Exception:
        return Path("ffmpeg")


def face_model_dir():
    try:
        import face_anchor as fa
        return Path(fa.model_dir())
    except Exception:
        try:
            return Path(sm.BASE) / "face_models"
        except Exception:
            return Path("face_models")


def localappdata_dir():
    """설치 폴더에 쓸 수 없을 때 쓰는 대체 폴더 (%LOCALAPPDATA%\\Shortmaker)"""
    base = os.environ.get("LOCALAPPDATA") or ""
    if base:
        return Path(base) / "Shortmaker"
    return Path.home() / ".shortmaker"


def ffmpeg_help_lines():
    """FFmpeg 수동 설치 안내 → [(갈래, 주소/명령)]"""
    return [
        ("① 프로그램 릴리즈에서 바로 받기 (권장 · 사내망에서도 됨)", FFMPEG_ASSET_URL),
        ("   (ffprobe 따로)", FFPROBE_ASSET_URL),
        ("② 윈도우 터미널 명령 (winget)", WINGET_CMD),
        ("   (맥)", BREW_CMD),
        ("③ gyan.dev 원본 압축", FFMPEG_GYAN_URL),
        ("④ 놓을 폴더", str(ffmpeg_dir())),
        ("   (설치 폴더에 쓸 수 없으면)", str(localappdata_dir() / "ffmpeg")),
    ]


def model_help_lines():
    """얼굴 모델 수동 다운로드 안내 → [(이름, 주소)] — v2.1.0 정밀 엔진 포함"""
    out = [("① 정밀 엔진(권장) — 라이브러리", INSIGHT_PIP),
           ("   (OpenCV 가 없으면)", OPENCV_PIP)]
    for label, (name, url) in INSIGHT_URLS.items():
        out.append((label, url))
    out.append(("   (통째로 받기: buffalo_l.zip)", INSIGHT_ZIP))
    out.append(("② 가벼운 엔진(폴백) — YuNet·SFace",
                "아래 주소 또는 [⚙ 얼굴 인식 준비]로 자동 다운로드"))
    for label, (name, url) in MODEL_URLS.items():
        out.append((f"{label} · {name}", url))
    out.append(("놓을 폴더", str(face_model_dir())))
    return out


def copy_text(widget, text):
    """클립보드에 넣기 — 실패해도 창이 죽지 않게"""
    try:
        widget.clipboard_clear()
        widget.clipboard_append(str(text or ""))
        widget.update_idletasks()
        return True
    except Exception:
        return False


def open_folder(path):
    """폴더 열기 — 없으면 만들고 연다 (윈도우·맥·리눅스)"""
    p = Path(path)
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    try:
        if os.name == "nt":
            os.startfile(str(p))                      # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return True
    except Exception:
        return False


def open_url(url):
    """기본 브라우저로 열기"""
    try:
        import webbrowser
        webbrowser.open(str(url))
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 창
class HelpWindow(tk.Toplevel):
    """[? 도움말] — 사용법 · 수동 설치 · 문제 해결을 탭으로"""

    TABS = ("사용법", "수동 설치 · 다운로드 주소", "얼굴 모델", "문제 해결")

    def __init__(self, master, app=None, tab=None):
        super().__init__(master)
        self.app = app
        self.title(f"{APP_TITLE} v{sm.APP_VERSION}")
        self.configure(bg=BG)
        try:
            self.geometry("960x700")
            self.minsize(700, 520)
        except Exception:
            pass
        self.status = tk.StringVar(value="")
        self._build()
        if tab:
            self.show_tab(tab)

    # ---- 공통 조각
    def _head(self, parent, text, sub=""):
        box = tk.Frame(parent, bg=BG)
        box.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(box, text=text, bg=BG, fg=HEAD, font=("맑은 고딕", 13, "bold"),
                 anchor="w", justify="left").pack(fill="x")
        if sub:
            tk.Label(box, text=sub, bg=BG, fg=MUTED, font=("맑은 고딕", 10),
                     anchor="w", justify="left", wraplength=880).pack(fill="x", pady=(2, 0))
        return box

    def _row(self, parent, label, value, copy_label="복사"):
        """주소·명령 한 줄 — 고칠 수 있는 칸 + [복사] + [열기]"""
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", padx=14, pady=2)
        # v2.1.0 — 정밀 모델 이름(det_10g.onnx · w600k_r50.onnx)이 길어 열을 넓혔습니다
        tk.Label(row, text=label, bg=CARD, fg=TEXT, font=("맑은 고딕", 9),
                 anchor="w", justify="left", width=34, wraplength=300).pack(side="left")
        var = tk.StringVar(value=str(value))
        ent = ttk.Entry(row, textvariable=var, font=("Consolas", 9))
        ent.pack(side="left", fill="x", expand=True, padx=(6, 6))
        ttk.Button(row, text=copy_label, width=7,
                   command=lambda: self._copied(var.get())).pack(side="left")
        self._rows.append(ent)
        return var

    def _copied(self, text):
        ok = copy_text(self, text)
        self.status.set(("복사했습니다: " if ok else "복사하지 못했습니다: ") + text[:70])
        try:
            self.l_status.configure(fg=(HEAD if ok else "#b00020"))
        except Exception:
            pass

    def _button(self, parent, text, command, side="left", width=None):
        b = ttk.Button(parent, text=text, command=command)
        if width:
            b.configure(width=width)
        b.pack(side=side, padx=(0, 6), pady=2)
        return b

    # ---- 화면
    def _build(self):
        self._rows = []
        top = tk.Frame(self, bg=HEAD)
        top.pack(fill="x")
        tk.Label(top, text=f"쇼츠 메이커 v{sm.APP_VERSION}", bg=HEAD, fg="#ffffff",
                 font=("맑은 고딕", 14, "bold")).pack(side="left", padx=14, pady=8)
        tk.Label(top, text="ffmpeg·얼굴 모델을 손으로 받아 넣는 방법까지 여기 있습니다",
                 bg=HEAD, fg="#dbe7f5", font=("맑은 고딕", 10)).pack(side="left", padx=6)
        ttk.Button(top, text="닫기", command=self.destroy).pack(side="right", padx=10, pady=6)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        self.pages = {}
        for name in self.TABS:
            frame = tk.Frame(self.nb, bg=BG)
            self.nb.add(frame, text=name)
            self.pages[name] = frame
        self._build_usage(self.pages[self.TABS[0]])
        self._build_ffmpeg(self.pages[self.TABS[1]])
        self._build_face(self.pages[self.TABS[2]])
        self._build_trouble(self.pages[self.TABS[3]])

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=10, pady=(0, 8))
        self.l_status = tk.Label(bar, textvariable=self.status, bg=BG, fg=HEAD,
                                 font=("맑은 고딕", 9), anchor="w", justify="left")
        self.l_status.pack(side="left", fill="x", expand=True)

    def show_tab(self, key):
        """탭 이름(일부 글자도 됨)으로 그 탭을 펼칩니다 — 오류 창에서 바로 열 때"""
        key = str(key or "").lower()
        for name in self.TABS:
            low = name.lower()
            if key and (key in low or low.startswith(key[:2])):
                try:
                    self.nb.select(self.pages[name])
                    return name
                except Exception:
                    pass
        return None

    def _build_usage(self, page):
        self._head(page, "사용법 · 처음 실행",
                   "처음 쓰면 [구성요소 설치] 한 번만 누르면 됩니다. "
                   "무엇이 없는지 알고 싶으면 [구성요소 확인]을 누르세요.")
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", padx=14, pady=8)
        self._button(row, "📄 사용법 열기", self.open_usage)
        self._button(row, "🍎 맥 사용법 열기", self.open_mac_usage)
        self._button(row, "📁 프로그램 폴더 열기", lambda: self.open_dir(sm.BASE))
        self._head(page, "이번 판(v2.0.3)에서 달라진 것",
                   "· [🧩 복합 판단(중복 체크)] — 기사·얼굴·스튜디오·끝 멘트를 함께 보고 "
                   "두 개 이상 맞으면 구간을 잡습니다.\n"
                   "· [파란 배경 단신 제외 / 직전 자르기] — 아나운서 + 파란 세계지도 화면은 "
                   "단신으로 보고 자르지 않으며, 그 앞에서 직전 리포트를 끊습니다.\n"
                   "· 진행 기록에 '얼굴 최고 유사도 29.4% / 기준 30.0%', '스튜디오 점수 0.71'처럼 "
                   "왜 잡혔는지·왜 못 잡았는지가 그대로 남습니다.\n"
                   "· 자동 설치가 실패하면 이 창의 '수동 설치' 탭이 자동으로 열립니다.")

    def _build_ffmpeg(self, page):
        self._head(page, "FFmpeg / FFprobe 수동 설치",
                   "자동 내려받기가 막히면(사내망 SSL·방화벽·쓰기 권한) 아래 주소에서 직접 받아 "
                   "압축을 풀고 ffmpeg.exe · ffprobe.exe 를 표시된 폴더에 넣으면 됩니다.")
        for label, value in ffmpeg_help_lines():
            self._row(page, label, value)
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", padx=14, pady=(6, 2))
        self._button(row, "📋 명령어 복사", lambda: self._copied(WINGET_CMD))
        self._button(row, "📋 주소 복사", lambda: self._copied(FFMPEG_ASSET_URL))
        self._button(row, "📁 설치 폴더 열기", lambda: self.open_dir(ffmpeg_dir()))
        self._button(row, "🌐 브라우저에서 열기", lambda: open_url(FFMPEG_ASSET_URL))
        tk.Label(page, text="설치 폴더에 쓸 권한이 없으면(예: Program Files) 프로그램이 "
                           "%LOCALAPPDATA%\\Shortmaker\\ffmpeg 를 먼저 찾습니다. "
                           "그 폴더에 넣어도 그대로 인식합니다.",
                 bg=BG, fg=MUTED, font=("맑은 고딕", 9), anchor="w", justify="left",
                 wraplength=880).pack(fill="x", padx=14, pady=(4, 2))

    def _build_face(self, page):
        self._head(page, "얼굴 모델 (InsightFace SCRFD+ArcFace / YuNet+SFace) 수동 다운로드",
                   "v2.1.0 부터 정밀 엔진(InsightFace)을 먼저 씁니다 — onnxruntime(약 20MB)과 "
                   "모델 182MB(SCRFD 16MB + ArcFace 166MB)가 필요합니다. 사내망에서 자동 다운로드가 "
                   "막히면 아래 주소에서 직접 받아 face_models 폴더에 넣으세요. "
                   "정밀 엔진이 안 되면 자동으로 YuNet+SFace(38MB)로 동작합니다.")
        for label, value in model_help_lines():
            self._row(page, label, value)
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", padx=14, pady=(6, 2))
        first = list(INSIGHT_URLS.values())[0][1]
        self._button(row, "📋 정밀 모델 URL 복사", lambda: self._copied(first))
        self._button(row, "📋 onnxruntime 명령 복사", lambda: self._copied(INSIGHT_PIP))
        self._button(row, "📁 face_models 폴더 열기", lambda: self.open_dir(face_model_dir()))
        self._button(row, "🌐 브라우저에서 열기", lambda: open_url(first))
        tk.Label(page, text="파일 이름은 그대로 두어야 합니다 — det_10g.onnx · w600k_r50.onnx "
                           "(가벼운 엔진: face_detection_yunet_2023mar.onnx · "
                           "face_recognition_sface_2021dec.onnx)",
                 bg=BG, fg=MUTED, font=("맑은 고딕", 9), anchor="w", justify="left",
                 wraplength=880).pack(fill="x", padx=14, pady=(4, 2))

    def _build_trouble(self, page):
        self._head(page, "자주 막히는 곳",
                   "진행 기록(아래쪽 기록 창)에 실패한 이유가 그대로 남습니다. "
                   "아래와 같은 글이 보이면 그 줄에 맞춰 처리하세요.")
        tips = [
            ("SSL 인증서 오류", "회사망이 https 를 가로채는 경우입니다. 집·휴대폰 핫스팟에서 "
                              "다시 받거나, 위 수동 설치 주소에서 직접 받아 넣으세요."),
            ("403 Forbidden · 차단", "사내 방화벽이 github.com·gyan.dev 를 막은 경우입니다. "
                                 "수동 설치 탭의 릴리즈 주소가 두 번째 길입니다."),
            ("권한 거부 (Access is denied)", "설치 폴더에 쓸 수 없는 경우입니다. "
                                        "%LOCALAPPDATA%\\Shortmaker\\ffmpeg 에 넣으면 됩니다."),
            ("디스크 공간 부족", "임시 폴더(%TEMP%) 여유를 1GB 이상으로 만든 뒤 다시 시도하세요."),
            ("얼굴이 0건", "진행 기록의 '얼굴 최고 유사도'를 보세요. 정밀 엔진은 기준 42%, "
                        "가벼운 엔진은 36.3% 입니다. 기준보다 조금 낮으면 유사도를 낮추거나 "
                        "[🧩 복합 판단]을 켜면 보조 기준(정밀 35% · 가벼움 28%)으로 잡힙니다. "
                        "우측 하단 수어 통역사 얼굴은 자동으로 빼고 봅니다."),
            ("정밀 엔진이 준비되지 않음", "[⚙ 얼굴 인식 준비]를 누르면 onnxruntime 과 모델을 자동으로 "
                                   "받습니다. 사내망이면 위 탭의 주소에서 det_10g.onnx · "
                                   "w600k_r50.onnx 를 직접 넣어도 됩니다. 준비 전에는 자동으로 "
                                   "YuNet+SFace 로 동작합니다."),
            ("단신이 자꾸 잡힘", "[파란 배경 단신 제외 / 직전 자르기]가 켜져 있는지 보세요. "
                            "파란 세계지도 배경 화면은 단신으로 보고 자르지 않습니다."),
        ]
        for head, body in tips:
            box = tk.Frame(page, bg=CARD, bd=1, relief="solid")
            box.pack(fill="x", padx=14, pady=3)
            tk.Label(box, text="· " + head, bg=CARD, fg=TEXT,
                     font=("맑은 고딕", 10, "bold"), anchor="w").pack(fill="x", padx=8, pady=(4, 0))
            tk.Label(box, text=body, bg=CARD, fg=MUTED, font=("맑은 고딕", 9), anchor="w",
                     justify="left", wraplength=860).pack(fill="x", padx=8, pady=(0, 4))

    # ---- 동작
    def open_usage(self):
        try:
            path = sm.res_path("사용법.txt")
            if self.app is not None and hasattr(self.app, "open_path"):
                self.app.open_path(path)
            else:
                open_url(path.as_uri() if hasattr(path, "as_uri") else str(path))
            return True
        except Exception as e:
            self.status.set(f"사용법 파일을 열지 못했습니다: {e}")
            return False

    def open_mac_usage(self):
        try:
            path = sm.res_path("맥_사용법.txt")
            if self.app is not None and hasattr(self.app, "open_path"):
                self.app.open_path(path)
            else:
                open_url(str(path))
            return True
        except Exception as e:
            self.status.set(f"맥 사용법 파일을 열지 못했습니다: {e}")
            return False

    def open_dir(self, path):
        ok = open_folder(path)
        self.status.set(("폴더를 열었습니다: " if ok else "폴더를 열지 못했습니다: ") + str(path))
        return ok


def open_help(master, app=None, tab=None):
    """도움말 창 열기 — 이미 열려 있으면 그 창을 앞으로"""
    win = getattr(app, "_help_win", None) if app is not None else None
    try:
        if win is not None and win.winfo_exists():
            if tab:
                win.show_tab(tab)
            win.deiconify()
            win.lift()
            win.focus_force()
            return win
    except Exception:
        win = None
    win = HelpWindow(master, app=app, tab=tab)
    if app is not None:
        try:
            app._help_win = win
        except Exception:
            pass
    return win


# ---------------------------------------------------------------- 오류 창
def alert(parent, title, message, tab=None, extra="", kind="error"):
    """오류 안내 창 — 메시지 + [수동 설치 안내 열기] + [닫기] (v2.0.3)

    tkinter messagebox 로는 단추를 더 넣을 수 없어, ffmpeg·얼굴 모델 실패에는 이 창을 씁니다.
    """
    try:
        win = tk.Toplevel(parent)
    except Exception:
        return None
    win.title(title or APP_TITLE)
    win.configure(bg=BG)
    try:
        win.geometry("720x420")
    except Exception:
        pass
    head = tk.Frame(win, bg=("#b00020" if kind == "error" else HEAD))
    head.pack(fill="x")
    tk.Label(head, text=title or "안내", bg=head["bg"], fg="#ffffff",
             font=("맑은 고딕", 13, "bold")).pack(side="left", padx=12, pady=8)
    body = tk.Text(win, wrap="word", height=14, font=("맑은 고딕", 10), bg=CARD, fg=TEXT,
                   bd=0, padx=10, pady=8)
    body.pack(fill="both", expand=True, padx=12, pady=10)
    body.insert("1.0", str(message or ""))
    if extra:
        body.insert("end", "\n\n" + str(extra))
    body.configure(state="disabled")
    bar = tk.Frame(win, bg=BG)
    bar.pack(fill="x", padx=12, pady=(0, 10))

    def _manual():
        open_help(win.master if win.master is not None else win, tab=tab or "수동 설치")
        try:
            win.destroy()
        except Exception:
            pass

    ttk.Button(bar, text="🔧 수동 설치 안내 열기", command=_manual).pack(side="left")
    ttk.Button(bar, text="닫기", command=win.destroy).pack(side="right")
    return win


def error_hint(exc):
    """내려받기 실패 예외 → 사람이 읽을 원인 한 줄 (v2.0.3)

    SSL 인증서 · 403/차단 · 쓰기 권한 · 디스크 부족을 가려내, 진행 기록과 안내 창에
    **정확한 예외 메시지와 함께** 남깁니다.
    """
    text = str(exc or "")
    low = text.lower()
    if "certificate" in low or "ssl" in low or "CERTIFICATE_VERIFY_FAILED" in text:
        return "SSL 인증서를 확인하지 못했습니다 (회사망 프록시·백신). 수동 설치 주소로 받아 넣으세요."
    if "403" in text or "forbidden" in low:
        return "서버가 403 으로 막았습니다 (방화벽·사내망 차단). 수동 설치 주소가 두 번째 길입니다."
    if "404" in text or "not found" in low:
        return "주소가 바뀌었거나 파일이 없습니다 — 도움말의 수동 설치 주소를 확인하세요."
    if "permission" in low or "access is denied" in low or "errno 13" in low:
        return "쓰기 권한이 없습니다 — %LOCALAPPDATA%\\Shortmaker 폴더에 넣으면 인식합니다."
    if "no space" in low or "errno 28" in low:
        return "디스크 공간이 부족합니다 — 임시 폴더 여유를 1GB 이상으로 만드세요."
    if "timed out" in low or "timeout" in low:
        return "내려받다 시간이 끊겼습니다 — 잠시 뒤 다시 시도하거나 수동 설치를 쓰세요."
    if "getaddrinfo" in low or "name or service" in low:
        return "주소를 찾지 못했습니다 (인터넷·DNS 차단). 수동 설치 주소로 받아 넣으세요."
    return ""
