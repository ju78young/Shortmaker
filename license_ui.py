# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2 — 정품 인증 창 · 인증 정보 창 · 무료 글꼴 안내 창

  ensure_licensed(root)  프로그램 시작 때 부름 — 인증되어 있으면 True,
                         아니면 인증 창을 띄우고, 인증했을 때만 True.
  ActivationDialog       라이선스 키 입력 창
  LicenseInfoDialog      창 위 '정품 인증됨' 배지를 눌렀을 때
  open_font_store()      [무료 폰트 더 받기] — 재배포가 안 되는 인기 글꼴은
                         원작자 공식 페이지에서 직접 받게 안내
"""

from __future__ import annotations

import base64
import os
import sys
import time
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

import license_manager as lm

FONT = "맑은 고딕"
FG = "#1e232b"
MUTED = "#65717f"
HEAD = "#0d3c6b"
ACCENT = "#1565c0"
GO = "#17803d"
BAD = "#b3261e"
CARD = "#ffffff"
BG = "#eef1f6"

# 재배포가 확실하지 않아 프로그램에 넣지 않은 인기 글꼴 — 원작자 공식 페이지
EXTRA_FONTS = [
    ("지마켓 산스 (Gmarket Sans)",
     "지마켓 공식 폰트 페이지 — 내려받기·라이선스 안내",
     "https://corp.gmarket.com/fonts/", "지마켓"),
    ("마포꽃섬 (Mapo Flower Island)",
     "마포구 공식 무료 글꼴 페이지",
     "https://www.mapo.go.kr/site/main/content/font", "마포구"),
    ("배달의민족 글꼴 전체 (한나체·을지로·기랑해랑 등)",
     "우아한형제들 공식 글꼴 페이지",
     "https://www.woowahan.com/fonts", "우아한형제들"),
    ("눈누 — 상업용 무료 한글 글꼴 모음",
     "받고 싶은 글꼴을 찾아 내려받기 (라이선스 표시 확인)",
     "https://noonnu.cc", "눈누"),
    ("Google Fonts — 한국어 글꼴",
     "OFL 라이선스 글꼴을 공식 배포처에서 받기",
     "https://fonts.google.com/?subset=korean", "Google"),
    ("Pretendard · SUIT",
     "개발자 공식 배포 페이지(github)",
     "https://github.com/orioncactus/pretendard", "GitHub"),
]


def _center(win: tk.Toplevel | tk.Tk, w: int, h: int) -> None:
    try:
        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        win.geometry(f"{w}x{h}+{x}+{y}")
    except Exception:
        pass


def _open_url(url: str) -> None:
    if not url:
        messagebox.showinfo("안내", "판매 페이지 주소가 아직 설정되지 않았습니다.\n"
                                    "판매자에게 문의해 주세요.")
        return
    try:
        webbrowser.open(url)
    except Exception:
        messagebox.showinfo("안내", "브라우저를 열지 못했습니다. 주소를 직접 열어 주세요.\n\n" + url)


def _purchase(cfg: dict) -> None:
    url = lm.purchase_url(cfg)
    if not url:
        mail = lm.support_email(cfg)
        messagebox.showinfo("구매 페이지",
                            "구매 페이지 주소가 아직 설정되지 않았습니다.\n\n"
                            + (f"문의: {mail}" if mail else "판매자에게 문의해 주세요."))
        return
    _open_url(url)


# ---------------------------------------------------------------- 인증 창
class ActivationDialog(tk.Toplevel):
    """라이선스 키 입력 창. result_ok 가 True 면 인증 완료."""

    def __init__(self, master: tk.Misc, state: dict | None = None, cfg: dict | None = None):
        super().__init__(master)
        self.cfg = cfg or lm.load_config()
        self.state = state or {}
        self.result_ok = False
        self._busy = False

        self.title("쇼츠 메이커 v2 — 정품 인증")
        self.configure(bg=BG)
        self.resizable(False, False)
        _center(self, 620, 470)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self._quit)

        head = tk.Frame(self, bg=HEAD, padx=22, pady=16)
        head.pack(fill="x")
        tk.Label(head, text="🔑  정품 인증", bg=HEAD, fg="white",
                 font=(FONT, 18, "bold")).pack(anchor="w")
        tk.Label(head, text="쇼츠 메이커 v2 를 쓰시려면 구매하실 때 받은 라이선스 키를 넣어 주세요.",
                 bg=HEAD, fg="#c8d8ea", font=(FONT, 10)).pack(anchor="w", pady=(6, 0))

        body = tk.Frame(self, bg=BG, padx=22, pady=16)
        body.pack(fill="both", expand=True)

        msg = str(self.state.get("message") or "이 프로그램은 정품 인증이 필요합니다.")
        self.l_msg = tk.Label(body, text=msg, bg=BG, fg=FG, font=(FONT, 10),
                              justify="left", wraplength=560, anchor="w")
        self.l_msg.pack(fill="x")

        box = tk.Frame(body, bg=CARD, highlightbackground="#d8dee8", highlightthickness=1)
        box.pack(fill="x", pady=(12, 0))
        inner = tk.Frame(box, bg=CARD, padx=14, pady=14)
        inner.pack(fill="x")
        tk.Label(inner, text="라이선스 키", bg=CARD, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        self.v_key = tk.StringVar()
        self.e_key = tk.Entry(inner, textvariable=self.v_key, font=("Consolas", 16),
                              justify="center", relief="solid", bd=1)
        self.e_key.pack(fill="x", pady=(6, 4), ipady=6)
        self.e_key.bind("<KeyRelease>", self._on_key)
        self.e_key.bind("<Return>", lambda _e: self.do_activate())
        tk.Label(inner, text="예: JM-3F7K-9QMD-2XTB-8HWP    (붙여넣기도 됩니다)",
                 bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w")

        pc_row = tk.Frame(inner, bg=CARD)
        pc_row.pack(fill="x", pady=(10, 0))
        self.l_pc = tk.Label(pc_row, text=f"이 PC 코드:  {self.state.get('machine_code') or lm.machine_code()}",
                             bg=CARD, fg=ACCENT, font=("Consolas", 12, "bold"))
        self.l_pc.pack(side="left")
        ttk.Button(pc_row, text="복사", width=6, command=self._copy_pc).pack(side="left", padx=8)
        tk.Label(inner, text="PC 지정 키를 받으실 때 이 코드를 판매자에게 알려 주세요. (일반 키는 필요 없음)",
                 bg=CARD, fg=MUTED, font=(FONT, 9), justify="left").pack(anchor="w", pady=(2, 0))

        self.l_status = tk.Label(body, text="", bg=BG, fg=BAD, font=(FONT, 10, "bold"),
                                 justify="left", wraplength=560, anchor="w")
        self.l_status.pack(fill="x", pady=(10, 0))

        bar = tk.Frame(body, bg=BG)
        bar.pack(fill="x", side="bottom", pady=(10, 0))
        self.b_go = ttk.Button(bar, text="인증하기", command=self.do_activate)
        self.b_go.pack(side="left")
        ttk.Button(bar, text="구매 페이지 열기", command=lambda: _purchase(self.cfg)).pack(side="left", padx=8)
        ttk.Button(bar, text="종료", command=self._quit).pack(side="right")

        self.e_key.focus_set()

    # ------------------------------------------------------------ 동작
    def _on_key(self, e=None):
        if e is not None and e.keysym in ("BackSpace", "Delete", "Left", "Right", "Home", "End", "Tab"):
            return
        raw = self.v_key.get()
        body = lm.key_chars(raw)
        if body.startswith(lm.KEY_PREFIX):
            body = body[len(lm.KEY_PREFIX):]      # 화면에 붙어 있는 JM 표식
        body = body[:lm.BOUND_CHARS]
        fmt = lm.format_key(body) if body else ""
        if fmt != raw:
            self.v_key.set(fmt)
            try:
                self.e_key.icursor("end")
            except Exception:
                pass

    def _copy_pc(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(lm.machine_code())
            self.l_status.configure(fg=GO, text="이 PC 코드를 복사했습니다.")
        except Exception:
            pass

    def do_activate(self):
        if self._busy:
            return
        key = self.v_key.get().strip()
        if not lm.key_body(key):
            self.l_status.configure(fg=BAD, text="라이선스 키를 입력하세요.")
            return
        self._busy = True
        self.b_go.configure(state="disabled")
        self.l_status.configure(fg=MUTED, text="인증 확인 중…")
        self.update_idletasks()
        res = lm.activate(key, self.cfg)
        self._busy = False
        self.b_go.configure(state="normal")
        if res.get("ok"):
            self.result_ok = True
            self.l_status.configure(fg=GO, text="✔ " + str(res.get("message") or "정품 인증되었습니다."))
            try:
                messagebox.showinfo("정품 인증", "정품 인증이 완료되었습니다.\n프로그램을 시작합니다.", parent=self)
            except Exception:
                pass
            self.destroy()
        else:
            self.l_status.configure(fg=BAD, text="✘ " + str(res.get("message") or "인증하지 못했습니다."))

    def _quit(self):
        self.result_ok = False
        self.destroy()


def ensure_licensed(root: tk.Misc, cfg: dict | None = None) -> bool:
    """시작할 때 — 인증되어 있으면 바로 True, 아니면 인증 창을 띄움"""
    cfg = cfg or lm.load_config()
    st = lm.check(cfg)
    if st.get("ok"):
        return True
    if root is not None:
        try:
            root.withdraw()
        except Exception:
            pass
    dlg = ActivationDialog(root, st, cfg)
    try:
        root.wait_window(dlg)
    except Exception:
        pass
    ok = bool(dlg.result_ok)
    if root is not None:
        try:
            if ok:
                root.deiconify()
            else:
                root.destroy()
        except Exception:
            pass
    return ok


# ---------------------------------------------------------------- 인증 정보
class LicenseInfoDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, cfg: dict | None = None):
        super().__init__(master)
        self.cfg = cfg or lm.load_config()
        self.title("정품 인증 정보")
        self.configure(bg=BG)
        self.resizable(False, False)
        _center(self, 520, 380)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:
            pass

        head = tk.Frame(self, bg=GO, padx=20, pady=14)
        head.pack(fill="x")
        tk.Label(head, text="✔  정품 인증됨", bg=GO, fg="white",
                 font=(FONT, 16, "bold")).pack(anchor="w")

        body = tk.Frame(self, bg=BG, padx=20, pady=16)
        body.pack(fill="both", expand=True)
        st = lm.check(self.cfg)
        method = {"offline": "오프라인 서명 키", "test": "테스트 키",
                  "gumroad": "Gumroad (서버 확인)", "lemon_squeezy": "Lemon Squeezy (서버 확인)"}
        when = st.get("activated_at") or 0
        rows = [
            ("라이선스 키", st.get("key_masked") or "-"),
            ("인증 방식", method.get(str(st.get("provider")), str(st.get("provider") or "-"))),
            ("인증일", time.strftime("%Y-%m-%d %H:%M", time.localtime(when)) if when else "-"),
            ("이 PC 코드", st.get("machine_code") or lm.machine_code()),
        ]
        for name, value in rows:
            r = tk.Frame(body, bg=BG)
            r.pack(fill="x", pady=3)
            tk.Label(r, text=name, bg=BG, fg=MUTED, font=(FONT, 10), width=11, anchor="w").pack(side="left")
            tk.Label(r, text=value, bg=BG, fg=FG, font=("Consolas", 11, "bold"), anchor="w").pack(side="left")
        note = st.get("note") or ""
        if note:
            tk.Label(body, text=note, bg=BG, fg=MUTED, font=(FONT, 9),
                     justify="left", wraplength=460).pack(fill="x", pady=(6, 0))
        tk.Label(body, text="이 컴퓨터에서 인증을 해제한 뒤 다른 컴퓨터에서 같은 키를 쓸 수 있습니다.\n"
                            "(동시에 여러 대에서 쓰는 것은 라이선스 조건에 어긋납니다.)",
                 bg=BG, fg=MUTED, font=(FONT, 9), justify="left", wraplength=460).pack(fill="x", pady=(10, 0))

        bar = tk.Frame(body, bg=BG)
        bar.pack(fill="x", side="bottom", pady=(12, 0))
        ttk.Button(bar, text="구매 페이지 열기", command=lambda: _purchase(self.cfg)).pack(side="left")
        ttk.Button(bar, text="인증 해제", command=self.do_deactivate).pack(side="left", padx=8)
        ttk.Button(bar, text="닫기", command=self.destroy).pack(side="right")

    def do_deactivate(self):
        if not messagebox.askyesno("인증 해제",
                                   "이 컴퓨터에서 인증을 해제할까요?\n해제하면 다시 키를 입력해야 합니다.",
                                   parent=self):
            return
        lm.deactivate(self.cfg)
        messagebox.showinfo("인증 해제", "인증을 해제했습니다. 프로그램을 다시 시작하면 인증 창이 나옵니다.", parent=self)
        self.destroy()


# ---------------------------------------------------------------- 후원
class SponsorDialog(tk.Toplevel):
    """☕ 제작자 후원하기 — 국내(카카오페이·토스 QR/송금 링크) + 해외(Buy Me a Coffee)"""

    def __init__(self, master: tk.Misc, cfg: dict | None = None):
        super().__init__(master)
        self.cfg = cfg or lm.load_config()
        self.sp = lm.sponsor_info(self.cfg)
        self._img = None
        self.title("제작자 후원하기")
        self.configure(bg=BG)
        self.resizable(False, False)
        _center(self, 800, 700)
        try:
            self.transient(master)
            self.grab_set()
        except Exception:
            pass

        head = tk.Frame(self, bg="#5b3a1e", padx=22, pady=16)
        head.pack(fill="x")
        tk.Label(head, text="☕  " + str(self.sp.get("title") or "제작자 후원하기"),
                 bg="#5b3a1e", fg="white", font=(FONT, 17, "bold")).pack(anchor="w")
        tk.Label(head, text=str(self.sp.get("text") or "이 프로그램이 도움이 되셨다면 커피 한 잔으로 응원해 주세요."),
                 bg="#5b3a1e", fg="#f0e3d4", font=(FONT, 10), justify="left",
                 wraplength=680).pack(anchor="w", pady=(6, 0))

        body = tk.Frame(self, bg=BG, padx=18, pady=14)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, uniform="col")
        body.columnconfigure(1, weight=1, uniform="col")
        body.rowconfigure(0, weight=1)
        box_kr = tk.Frame(body, bg=CARD, highlightbackground="#d8dee8", highlightthickness=1)
        box_kr.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._pane_kr(box_kr)
        box_bmc = tk.Frame(body, bg=CARD, highlightbackground="#d8dee8", highlightthickness=1)
        box_bmc.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self._pane_bmc(box_bmc)

        tk.Label(body, text="후원은 자발적으로 해 주시는 것이고, 후원하지 않아도 프로그램의 모든 기능을 그대로 쓰실 수 있습니다.",
                 bg=BG, fg=MUTED, font=(FONT, 9), justify="left", wraplength=700).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))

        bar = tk.Frame(body, bg=BG)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(bar, text="닫기", command=self.destroy).pack(side="right")

    # -------------------------------------------------- 국내
    def _pane_kr(self, box: tk.Frame):
        pad = tk.Frame(box, bg=CARD, padx=14, pady=12)
        pad.pack(fill="both", expand=True)
        tk.Label(pad, text="국내 · 카카오페이 / 토스", bg=CARD, fg=HEAD,
                 font=(FONT, 12, "bold")).pack(anchor="w")
        tk.Label(pad, text="휴대폰으로 QR을 찍거나 송금 링크를 열어 주세요.",
                 bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(2, 8))

        holder = tk.Frame(pad, bg="#f6f8fb", height=320)
        holder.pack(fill="both", expand=True)
        holder.pack_propagate(False)
        if self._show_qr(holder):
            pass
        else:
            _qrn = str(self.sp.get("qr_image") or "후원_QR.png")
            tk.Label(holder, text="QR 그림이 아직 없습니다.\n(프로그램 폴더의 " + _qrn + " 파일)",
                     bg="#f6f8fb", fg=MUTED, font=(FONT, 9), justify="center").pack(expand=True)

        url = str(self.sp.get("kakao_pay_url") or "").strip()
        ttk.Button(pad, text="송금 링크 열기",
                   command=lambda: self._open(url, "카카오페이·토스 송금 링크가 아직 설정되지 않았습니다.\n"
                                                    "판매자에게 문의해 주세요.")).pack(fill="x", pady=(10, 0))
        if url:
            tk.Label(pad, text=url, bg=CARD, fg=ACCENT, font=(FONT, 8),
                     wraplength=280, justify="left").pack(anchor="w", pady=(4, 0))

    # -------------------------------------------------- 해외
    def _pane_bmc(self, box: tk.Frame):
        pad = tk.Frame(box, bg=CARD, padx=14, pady=12)
        pad.pack(fill="both", expand=True)
        tk.Label(pad, text="해외 · 카드 결제", bg=CARD, fg="#7a4b12",
                 font=(FONT, 12, "bold")).pack(anchor="w")
        tk.Label(pad, text="Buy Me a Coffee 에서 카드로 후원할 수 있습니다.",
                 bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(2, 8))
        mid = tk.Frame(pad, bg="#fff8e6", height=320)
        mid.pack(fill="both", expand=True)
        mid.pack_propagate(False)
        tk.Label(mid, text="☕", bg="#fff8e6", fg="#8a5a00", font=(FONT, 44)).pack(expand=True)
        url = str(self.sp.get("buymeacoffee_url") or "").strip()
        ttk.Button(pad, text="☕  Buy Me a Coffee 열기",
                   command=lambda: self._open(url, "Buy Me a Coffee 주소가 아직 설정되지 않았습니다.\n"
                                                   "(license_config.json → sponsor.buymeacoffee_url)")).pack(
            fill="x", pady=(10, 0))
        if url:
            tk.Label(pad, text=url, bg=CARD, fg=ACCENT, font=(FONT, 8),
                     wraplength=280, justify="left").pack(anchor="w", pady=(4, 0))

    # -------------------------------------------------- 도우미
    def _open(self, url: str, empty_msg: str):
        if not url:
            messagebox.showinfo("후원", empty_msg, parent=self)
            return
        _open_url(url)

    def _show_qr(self, holder: tk.Frame) -> bool:
        path = str(self.sp.get("qr_path") or "")
        if not path:
            return False
        # 한글 폴더 이름에서도 안전하도록 파일 경로 대신 그림 내용을 넘깁니다.
        try:
            raw = Path(path).read_bytes()
            img = tk.PhotoImage(data=base64.b64encode(raw).decode("ascii"))
            # 너무 큰 그림은 줄여서 보여 줌
            w = max(1, int(img.width()))
            h = max(1, int(img.height()))
            limit = 300
            k = max(1, -(-max(w, h) // limit))
            if k > 1:
                img = img.subsample(k, k)
            self._img = img
            tk.Label(holder, image=img, bg="#f6f8fb").pack(expand=True)
            return True
        except Exception:
            pass
        try:  # JPG 등 — Pillow 가 있으면 파일 경로로 읽기
            from PIL import Image, ImageTk  # type: ignore

            im = Image.open(path)
            im.thumbnail((210, 210))
            img = ImageTk.PhotoImage(im)
            self._img = img
            tk.Label(holder, image=img, bg="#f6f8fb").pack(expand=True)
            return True
        except Exception:
            return False


def open_sponsor(parent: tk.Misc, cfg: dict | None = None) -> "SponsorDialog":
    return SponsorDialog(parent, cfg)


# ---------------------------------------------------------------- 무료 글꼴
def open_font_store(parent: tk.Misc, on_refresh=None, fonts_dir: Path | None = None):
    """프로그램에 들어 있는 글꼴 + 원작자 페이지에서 직접 받을 인기 글꼴 안내"""
    win = tk.Toplevel(parent)
    win.title("무료 글꼴 더 받기")
    win.configure(bg=BG)
    _center(win, 760, 620)
    try:
        win.transient(parent)
    except Exception:
        pass

    head = tk.Frame(win, bg=HEAD, padx=20, pady=14)
    head.pack(fill="x")
    tk.Label(head, text="🔤  무료 글꼴 더 받기", bg=HEAD, fg="white",
             font=(FONT, 16, "bold")).pack(anchor="w")
    tk.Label(head, text="프로그램에 들어 있는 글꼴은 모두 상업적으로 써도 되는 글꼴입니다. "
                        "더 쓰고 싶은 인기 글꼴은 원작자 공식 페이지에서 직접 받아 주세요.",
             bg=HEAD, fg="#c8d8ea", font=(FONT, 9), justify="left", wraplength=700).pack(anchor="w", pady=(6, 0))

    body = tk.Frame(win, bg=BG, padx=20, pady=14)
    body.pack(fill="both", expand=True)

    box = tk.LabelFrame(body, text=" 더 받을 수 있는 인기 글꼴 ", bg=CARD, fg=HEAD,
                        font=(FONT, 11, "bold"), padx=10, pady=8)
    box.pack(fill="both", expand=True)
    for i, (name, desc, url, who) in enumerate(EXTRA_FONTS):
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=name, bg=CARD, fg=FG, font=(FONT, 10, "bold"), width=36, anchor="w").pack(side="left")
        ttk.Button(row, text="페이지 열기", width=10,
                   command=lambda u=url: _open_url(u)).pack(side="right")
        tk.Label(row, text=desc, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w").pack(side="left", padx=6)

    tip = tk.Frame(body, bg=BG)
    tip.pack(fill="x", pady=(10, 0))
    tk.Label(tip, text="받은 .ttf / .otf 파일을 프로그램 폴더의 '글꼴' 안에 넣고, "
                       "프로그램의 글꼴 목록 옆 [↻] 를 누르면 바로 고를 수 있습니다.",
             bg=BG, fg=FG, font=(FONT, 10), justify="left", wraplength=700).pack(anchor="w")
    tk.Label(tip, text="※ 글꼴 파일 자체를 다시 팔거나 배포하는 것은 대부분의 라이선스가 금지합니다. "
                       "영상·자막에 글자를 써서 쓰는 것은 모두 됩니다.",
             bg=BG, fg=MUTED, font=(FONT, 9), justify="left", wraplength=700).pack(anchor="w", pady=(4, 0))

    bar = tk.Frame(body, bg=BG)
    bar.pack(fill="x", pady=(10, 0))

    def open_folder():
        d = Path(fonts_dir) if fonts_dir else (lm.base_dir() / "글꼴")
        try:
            d.mkdir(exist_ok=True)
            if os.name == "nt":
                os.startfile(str(d))  # type: ignore[attr-defined]
            else:
                webbrowser.open(d.as_uri())
        except Exception:
            messagebox.showinfo("안내", f"글꼴 폴더: {d}", parent=win)

    ttk.Button(bar, text="글꼴 폴더 열기", command=open_folder).pack(side="left")

    def refresh():
        if on_refresh:
            try:
                on_refresh()
            except Exception:
                pass
        messagebox.showinfo("글꼴", "글꼴 목록을 다시 읽었습니다.", parent=win)

    ttk.Button(bar, text="글꼴 목록 새로 읽기", command=refresh).pack(side="left", padx=8)
    ttk.Button(bar, text="닫기", command=win.destroy).pack(side="right")
    return win


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    print("인증 상태:", lm.check().get("message"))
    print("PC 코드:", lm.machine_code())
    dlg = LicenseInfoDialog(root)
    root.wait_window(dlg)
