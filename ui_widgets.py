# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.2.1 — 큰 체크·라디오 단추와 창 크기 자동 맞춤

왜 만들었나
  윈도우 고해상도(125~200%) 화면에서는 기본 tk/ttk 체크·라디오 표시가 10px 남짓으로
  그려져 무엇을 눌러야 하는지 찾기 어렵고, 창·대화상자도 글자가 잘리거나 아래 단추가
  화면 밖으로 나갔습니다. 그래서
    · 모든 체크·라디오를 24px(화면 배율에 맞춰 커짐) 그림 아이콘 + 큰 글씨로 그리는
      위젯(BigCheck · BigRadio)으로 바꾸고,
    · 창·대화상자는 내용이 요구하는 크기를 계산해 화면(작업 영역) 안에서 가운데로 엽니다.

쓰는 법
    from ui_widgets import BigCheck, BigRadio, fit_window, screen_workarea
    BigCheck(parent, text="말자막 넣기", variable=self.v_sub, bg=CARD, font=F_BODY)
    BigRadio(parent, text="3단", variable=self.v_layout, value="3", command=...)
"""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

ACCENT = "#1565c0"
LINE = "#8795a8"
TEXT = "#1e232b"
MUTED = "#65717f"
DISABLED = "#b6bfca"

_ICON_SIZE = 24          # 기본 아이콘 크기(96dpi 기준 px)
_SS = 4                  # 4배로 그린 뒤 줄여서 테두리를 매끈하게


# ---------------------------------------------------------------- 아이콘 그림
_pil_cache: dict = {}


def _dpi_scale(widget) -> float:
    """화면 배율 — 96dpi 를 1.0 으로 (윈도우 150% → 1.5)"""
    try:
        return max(1.0, float(widget.winfo_fpixels("1i")) / 96.0)
    except Exception:
        return 1.0


def _round_line(draw, pts, fill, width):
    draw.line(pts, fill=fill, width=width, joint="curve")
    for x, y in (pts[0], pts[-1]):
        draw.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=fill)


def check_image(px: int, on: bool, accent: str = ACCENT, box: str = "#ffffff",
                line: str = LINE) -> Image.Image:
    """네모 칸 체크 아이콘 (RGBA)"""
    key = ("check", px, bool(on), accent, box, line)
    if key in _pil_cache:
        return _pil_cache[key]
    n = px * _SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = max(2, int(round(n * 0.055)))
    radius = int(round(n * 0.22))
    edge = max(2, int(round(n * 0.075)))
    if on:
        d.rounded_rectangle([m, m, n - 1 - m, n - 1 - m], radius=radius, fill=accent,
                            outline=accent, width=edge)
        w = max(2, int(round(n * 0.115)))
        _round_line(d, [(n * 0.27, n * 0.53), (n * 0.43, n * 0.70), (n * 0.74, n * 0.31)],
                    "#ffffff", w)
    else:
        d.rounded_rectangle([m, m, n - 1 - m, n - 1 - m], radius=radius, fill=box,
                            outline=line, width=edge)
    out = img.resize((px, px), Image.LANCZOS)
    _pil_cache[key] = out
    return out


def radio_image(px: int, on: bool, accent: str = ACCENT, box: str = "#ffffff",
                line: str = LINE) -> Image.Image:
    """동그라미 라디오 아이콘 (RGBA)"""
    key = ("radio", px, bool(on), accent, box, line)
    if key in _pil_cache:
        return _pil_cache[key]
    n = px * _SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ring = max(2, int(round(n * 0.10)))
    s = ring / 2.0 + 1
    box_rect = [s, s, n - 1 - s, n - 1 - s]
    if on:
        d.ellipse(box_rect, fill=box, outline=accent, width=ring)
        c = n / 2.0
        dot = n * 0.26
        d.ellipse([c - dot, c - dot, c + dot, c + dot], fill=accent)
    else:
        d.ellipse(box_rect, fill=box, outline=line, width=ring)
    out = img.resize((px, px), Image.LANCZOS)
    _pil_cache[key] = out
    return out


def icon_photo(widget, kind: str, on: bool, px: int, accent: str = ACCENT,
               box: str = "#ffffff", line: str = LINE):
    """tk.PhotoImage 로 — 위젯이 살아 있는 동안 참조를 들고 있어야 한다"""
    pil = (check_image if kind == "check" else radio_image)(px, on, accent, box, line)
    return ImageTk.PhotoImage(pil, master=widget)


# ---------------------------------------------------------------- 공통 뼈대
class _ToggleBase(tk.Frame):
    """아이콘 + 글씨 — 어디를 눌러도 눌린다 (고해상도에서도 큰 표시)"""

    kind = "check"

    def __init__(self, master, text: str = "", variable=None, command=None, font=None,
                 bg: str = "#ffffff", fg: str = TEXT, accent: str = ACCENT, size: int = _ICON_SIZE,
                 padx: int = 0, pady: int = 3, wraplength: int = 0, takefocus: bool = True,
                 **kw):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, cursor="hand2", takefocus=takefocus)
        self._bg = bg
        self._fg = fg
        self._accent = accent
        self._size = size
        self._font = font or ("맑은 고딕", 13)
        self._text = text
        self._wrap = wraplength
        self._cmd = command
        self._state = "normal"
        self._on = False
        self._var = variable
        if self._var is None:
            self._var = tk.BooleanVar(master=self, value=False)
        self._activebg = kw.get("activebackground") or bg

        outer_pad = kw.get("outer_pad", 0)
        self._icon = tk.Label(self, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self._icon.pack(side="left", padx=(outer_pad, 0), pady=pady)
        self._label = tk.Label(self, text=text, bg=bg, fg=fg, font=self._font, anchor="w",
                               justify="left", cursor="hand2",
                               wraplength=wraplength or 0)
        if text:
            self._label.pack(side="left", padx=(6 + padx, 0), pady=pady)
        else:
            self._label.pack_forget()

        self._photo = None
        self._trace = None
        self._bind_all(self)
        self._draw()
        self._watch()

    # ---------------------------------------------------- 모양
    def _px(self) -> int:
        return max(12, int(round(self._size * _dpi_scale(self))))

    def _draw(self):
        px = self._px()
        on = bool(self._is_on())
        self._on = on
        accent = self._accent if self._state == "normal" else DISABLED
        line = LINE if self._state == "normal" else "#cdd4dd"
        try:
            self._photo = icon_photo(self, self.kind, on, px, accent=accent, line=line)
            self._icon.configure(image=self._photo)
        except Exception:
            pass
        try:
            self._label.configure(fg=(self._fg if self._state == "normal" else DISABLED))
        except Exception:
            pass

    def _is_on(self) -> bool:
        try:
            v = self._var.get()
        except Exception:
            return False
        if isinstance(v, bool):
            return v
        try:
            return int(v) == 1
        except Exception:
            return str(v) not in ("", "0", "False", "false", "None")

    def _watch(self):
        try:
            self._trace = self._var.trace_add("write", lambda *_a: self._draw())
        except Exception:
            self._trace = None

    def _bind_all(self, widget):
        widget.bind("<Button-1>", self._click)
        for child in widget.winfo_children():
            self._bind_all(child)

    # ---------------------------------------------------- 동작
    def _click(self, _e=None):
        if self._state != "normal":
            return "break"
        self._toggle()
        return "break"

    def _toggle(self):          # BigCheck 가 채운다
        raise NotImplementedError

    def refresh(self):
        self._on = bool(self._is_on())
        self._draw()

    def set_state(self, state):
        self._state = "disabled" if str(state) == "disabled" else "normal"
        try:
            self.configure(cursor=("arrow" if self._state == "disabled" else "hand2"))
        except Exception:
            pass
        self._draw()

    def get_state(self):
        return self._state

    # ---------------------------------------------------- tk 호환 configure
    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        bg = kw.pop("bg", kw.pop("background", None))
        fg = kw.pop("fg", kw.pop("foreground", None))
        font = kw.pop("font", None)
        text = kw.pop("text", None)
        state = kw.pop("state", None)
        if "activebackground" in kw:
            self._activebg = kw.pop("activebackground")
        kw.pop("selectcolor", None)          # tk.Checkbutton 흉내 — 그림에는 영향 없음
        kw.pop("indicatoron", None)
        self._wrap = kw.pop("wraplength", self._wrap)
        if bg:
            self._bg = bg
            super().configure(bg=bg)
            for w in (self._icon, self._label):
                try:
                    w.configure(bg=bg)
                except Exception:
                    pass
        if fg:
            self._fg = fg
        if font:
            self._font = font
            try:
                self._label.configure(font=font)
            except Exception:
                pass
        if text is not None:
            self._text = text
            try:
                self._label.configure(text=text)
                if text and not self._label.winfo_ismapped():
                    self._label.pack(side="left", padx=(6, 0), pady=3)
            except Exception:
                pass
        if self._wrap:
            try:
                self._label.configure(wraplength=self._wrap)
            except Exception:
                pass
        if state is not None:
            self.set_state(state)
            return
        if kw:
            for k in list(kw):
                if k in ("highlightthickness", "bd", "borderwidth", "cursor", "padx", "pady",
                         "height", "width", "relief", "takefocus"):
                    try:
                        super().configure(**{k: kw[k]})
                    except Exception:
                        pass
        self._draw()

    config = configure

    def cget(self, key):
        if key in ("bg", "background"):
            return self._bg
        if key in ("fg", "foreground"):
            return self._fg
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def invoke(self):
        self._toggle()


class BigCheck(_ToggleBase):
    """큰 체크 단추 — tk.Checkbutton 대신 쓴다 (variable 두 갈래로 이어짐)"""

    kind = "check"

    def _toggle(self):
        on = not self._is_on()
        try:
            self._var.set(bool(on) if isinstance(self._var, tk.BooleanVar) else int(on))
        except Exception:
            self._var.set(on)
        self._draw()
        if callable(self._cmd):
            self._cmd()

    def bind_space(self):
        self.bind("<space>", lambda _e: self._click())
        self.bind("<Return>", lambda _e: self._click())


class BigRadio(_ToggleBase):
    """큰 라디오 단추 — 같은 variable 을 쓰는 것끼리 저절로 하나만 켜진다"""

    kind = "radio"

    def __init__(self, master, text: str = "", variable=None, value=None, command=None,
                 font=None, bg: str = "#ffffff", fg: str = TEXT, accent: str = ACCENT,
                 size: int = _ICON_SIZE, **kw):
        self._value = value
        super().__init__(master, text=text, variable=variable, command=command, font=font,
                         bg=bg, fg=fg, accent=accent, size=size, **kw)
        var = self._var
        group = getattr(var, "_big_radio_group", None)
        if group is None:
            group = []
            try:
                setattr(var, "_big_radio_group", group)
            except Exception:
                pass
        group.append(self)

    def _is_on(self) -> bool:
        try:
            v = self._var.get()
        except Exception:
            return False
        return str(v) == str(self._value)

    def _toggle(self):
        try:
            cur = self._var.get()
            if isinstance(cur, int) and not isinstance(cur, bool):
                self._var.set(int(self._value))
            else:
                self._var.set(self._value)
        except Exception:
            self._var.set(self._value)
        group = getattr(self._var, "_big_radio_group", [])
        for r in group:
            try:
                r._draw()
            except Exception:
                pass
        if callable(self._cmd):
            try:
                self._cmd()
            except Exception:
                pass

    def select(self):
        self._toggle()


# ---------------------------------------------------------------- 창 크기
def ui_scale(widget) -> float:
    """화면 배율 (96dpi = 1.0) — 창 프로그램·대화상자가 같은 비율로 커지게"""
    return max(1.0, min(2.6, _dpi_scale(widget)))


def size_dialog(win, parent=None, base_w: int = 800, base_h: int = 560,
                max_frac: float = 0.94):
    """대화상자를 화면 배율에 맞춰 키우고 부모 창 가운데로 연다"""
    u = ui_scale(win)
    wa_w, wa_h = screen_workarea(win)
    w = int(min(base_w * u, wa_w * max_frac))
    h = int(min(base_h * u, wa_h * max_frac))
    x = max(0, (wa_w - w) // 2)
    y = max(0, (wa_h - h) // 3)
    if parent is not None:
        try:
            pw, ph = int(parent.winfo_width()), int(parent.winfo_height())
            px, py = int(parent.winfo_rootx()), int(parent.winfo_rooty())
            if pw > 1 and ph > 1:
                x = px + max(0, (pw - w) // 2)
                y = py + max(0, (ph - h) // 2)
        except Exception:
            pass
    x = max(0, min(int(x), wa_w - w))
    y = max(0, min(int(y), wa_h - h))
    win.geometry(f"{w}x{h}+{x}+{y}")
    return w, h


def screen_workarea(widget) -> tuple:
    """작업 표시줄을 뺀 화면 크기 (윈도우) — 그 밖의 OS 는 화면 크기"""
    try:
        sw, sh = int(widget.winfo_screenwidth()), int(widget.winfo_screenheight())
    except Exception:
        sw, sh = 1920, 1080
    if sw <= 0 or sh <= 0:
        sw, sh = 1920, 1080
    try:
        import ctypes
        import sys
        if sys.platform.startswith("win"):
            class _RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                            ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
            r = _RECT()
            ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
            w, h = r.right - r.left, r.bottom - r.top
            if ok and 320 <= w <= sw + 8 and 240 <= h <= sh + 8:
                return w, h
    except Exception:
        pass
    return sw, sh


def fit_window(win, parent=None, min_w: int = 640, min_h: int = 420,
               pad_w: int = 16, pad_h: int = 16, max_frac: float = 0.96,
               center: bool = True, allow_grow: bool = True):
    """내용이 요구하는 크기만큼 창을 넓히고, 화면 안에서 가운데로 — 잘림 없이.

    win.winfo_reqwidth() 는 안의 글·단추가 필요로 하는 폭이라, 이보다 작게 열면
    글자가 잘리거나 아래 단추가 숨는다. 그래서 요구 크기 + 여백을 쓰되
    화면(작업 영역)을 넘지 않게 줄입니다.
    """
    try:
        win.update_idletasks()
    except Exception:
        pass
    need_w = max(min_w, int(win.winfo_reqwidth()) + pad_w)
    need_h = max(min_h, int(win.winfo_reqheight()) + pad_h)
    wa_w, wa_h = screen_workarea(win)
    max_w, max_h = int(wa_w * max_frac), int(wa_h * max_frac)
    if not allow_grow:
        need_w, need_h = min(need_w, max_w), min(need_h, max_h)
    w, h = min(need_w, max_w), min(need_h, max_h)
    x = y = None
    if parent is not None and center:
        try:
            pw, ph = int(parent.winfo_width()), int(parent.winfo_height())
            px, py = int(parent.winfo_rootx()), int(parent.winfo_rooty())
            if pw <= 1 or ph <= 1:            # 아직 화면에 안 올라온 부모
                pw, ph = int(parent.winfo_reqwidth()), int(parent.winfo_reqheight())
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
    return w, h


def bind_wrap(label, margin: int = 40, lo: int = 240):
    """부모 폭이 바뀌면 글 줄바꿈 폭도 따라 바꿈 (글자가 잘리지 않게)"""
    holder = label.master

    def _on_configure(e):
        try:
            label.configure(wraplength=max(lo, int(e.width) - margin))
        except Exception:
            pass
    holder.bind("<Configure>", _on_configure, add="+")
