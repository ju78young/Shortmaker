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

import sys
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
            # v2.1.5 — 켜짐/꺼짐이 한눈에: 꺼진 항목의 글자는 조금 흐리게(그래도 읽히게)
            if self._state != "normal":
                fg = DISABLED
            elif on:
                fg = self._fg
            else:
                fg = mix(self._fg, self._bg, 0.32)
            self._label.configure(fg=fg)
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


# ---------------------------------------------------------------- 색 대비 (v1.4.4)
def _to_rgb(color) -> tuple:
    c = str(color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0)
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (0, 0, 0)


def relative_luminance(color) -> float:
    """WCAG 상대 휘도 (0=검정, 1=흰색)"""
    vals = []
    for v in _to_rgb(color):
        v = v / 255.0
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(fg, bg) -> float:
    """두 색의 대비비 — 4.5:1 이상이면 본문 글씨로 읽기 좋다"""
    a, b = relative_luminance(fg), relative_luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def is_dark(color) -> bool:
    return relative_luminance(color) < 0.30


def mix(color, other, ratio: float) -> str:
    """color 에 other 를 ratio 만큼 섞은 색 (0 = color, 1 = other)"""
    a, b = _to_rgb(color), _to_rgb(other)
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * ratio)) for x, y in zip(a, b))


def readable_on(bg, prefer_light: str = "#ffffff", prefer_dark: str = "#1e232b") -> str:
    """그 바탕에서 더 잘 읽히는 글자색"""
    return (prefer_light if contrast_ratio(prefer_light, bg) >= contrast_ratio(prefer_dark, bg)
            else prefer_dark)


# ---------------------------------------------------------------- 맥에서 색을 지키는 단추 (v1.4.4)
# macOS Aqua Tk 의 tk.Button 은 bg·fg 를 무시합니다. 그래서 어두운 남색 패널 위 버튼이
# 밝은 회색 바탕 + 흰 글씨로 그려져 글자가 보이지 않았습니다. Label 로 단추를 그리면 색이
# 그대로 나오므로, 클릭·hover·눌림·비활성·키보드(Tab/Space/Return)를 직접 구현합니다.
# 윈도우·리눅스에서는 지금처럼 tk.Button 을 그대로 씁니다(make_button).
class FlatButton(tk.Label):
    """색을 그대로 쓰는 단추 — tk.Button 과 같은 방식으로 만들고 부를 수 있게"""

    def __init__(self, master, text: str = "", command=None, bg: str = "#334155", fg=None,
                 activebackground=None, activeforeground=None, disabledforeground=None,
                 font=None, padx: int = 12, pady: int = 6, width=None, anchor: str = "center",
                 takefocus: bool = True, cursor: str = "hand2", textvariable=None,
                 highlightbackground=None, highlightcolor=None, relief=None, bd=None,
                 highlightthickness=None, state: str = "normal", **kw):
        self._text = text
        self._bg = bg
        self._fg = fg or readable_on(bg)
        self._active = activebackground or mix(bg, "#ffffff" if is_dark(bg) else "#000000", 0.14)
        self._active_fg = activeforeground or self._fg
        self._command = command
        self._state = "disabled" if str(state) == "disabled" else "normal"
        self._disabled_fg = disabledforeground or mix(self._fg, bg, 0.38)
        if contrast_ratio(self._disabled_fg, bg) < 4.5:      # 비활성 글씨도 읽히게
            self._disabled_fg = mix(readable_on(bg), bg, 0.25)
        if contrast_ratio(self._disabled_fg, bg) < 4.5:
            self._disabled_fg = readable_on(bg)
        self._ring = highlightcolor or ("#ffffff" if is_dark(bg) else "#0d47a1")
        self._hover = False
        self._pressed = False
        super().__init__(master, text=text, textvariable=textvariable, bg=bg, fg=self._fg,
                         font=font or ("맑은 고딕", 11, "bold"), padx=padx, pady=pady,
                         width=width, anchor=anchor, justify="center", cursor=cursor,
                         highlightthickness=1, highlightbackground=bg, highlightcolor=bg,
                         bd=0, takefocus=1 if takefocus else 0, state="normal")
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus)
        self.bind("<FocusOut>", self._on_blur)
        self.bind("<space>", self._on_key)
        self.bind("<Return>", self._on_key)
        self._paint()

    # ---------------------------------------------------- 상태에 맞춰 그리기
    def _paint(self):
        on = self._state == "normal"
        bg = self._bg
        fg = (self._active_fg if (self._hover and not self._pressed) else self._fg) if on \
            else self._disabled_fg
        try:
            super().configure(bg=bg, fg=fg, cursor=("hand2" if on else "arrow"), state="normal")
        except tk.TclError:
            pass

    def _on_enter(self, _e=None):
        if self._state != "normal":
            return
        self._hover = True
        try:
            super().configure(bg=self._active)
        except tk.TclError:
            pass

    def _on_leave(self, _e=None):
        self._hover = False
        self._pressed = False
        self._paint()

    def _on_press(self, _e=None):
        if self._state != "normal":
            return "break"
        self._pressed = True
        try:
            self.focus_set()
            super().configure(bg=mix(self._active, "#000000", 0.18))
        except tk.TclError:
            pass
        return "break"

    def _inside(self, e) -> bool:
        try:
            x, y = int(e.x_root), int(e.y_root)
            return (self.winfo_rootx() <= x <= self.winfo_rootx() + self.winfo_width()
                    and self.winfo_rooty() <= y <= self.winfo_rooty() + self.winfo_height())
        except Exception:
            return True

    def _on_release(self, e=None):
        if self._state != "normal":
            return "break"
        was = self._pressed
        self._pressed = False
        self._paint()
        if was and (e is None or self._inside(e)):
            self.invoke()
        return "break"

    def _on_key(self, _e=None):
        if self._state != "normal":
            return "break"
        self.invoke()
        return "break"

    def _on_focus(self, _e=None):
        try:
            super().configure(highlightbackground=self._ring, highlightcolor=self._ring)
        except tk.TclError:
            pass

    def _on_blur(self, _e=None):
        try:
            super().configure(highlightbackground=self._bg, highlightcolor=self._bg)
        except tk.TclError:
            pass

    def invoke(self):
        """누른 것과 같은 일 — tk.Button 처럼"""
        if self._state != "normal" or not callable(self._command):
            return None
        return self._command()

    # ---------------------------------------------------- tk.Button 호환
    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        redraw = False
        color = kw.pop("bg", None) or kw.pop("background", None)
        if color:
            self._bg = color
            self._active = mix(color, "#ffffff" if is_dark(color) else "#000000", 0.14)
            self._ring = "#ffffff" if is_dark(color) else "#0d47a1"
            self._paint()
            redraw = True
        color = kw.pop("fg", None) or kw.pop("foreground", None)
        if color:
            self._fg = color
            redraw = True
        for key in ("activebackground", "activeforeground", "disabledforeground",
                    "command", "state"):
            if key in kw:
                val = kw.pop(key)
                if key == "activebackground":
                    self._active = val
                elif key == "activeforeground":
                    self._active_fg = val
                elif key == "disabledforeground":
                    self._disabled_fg = val
                elif key == "command":
                    self._command = val
                else:
                    self._state = "disabled" if str(val) == "disabled" else "normal"
                    redraw = True
        for key in ("relief", "bd", "borderwidth"):
            kw.pop(key, None)          # Label 에 없는 값 — 무시 (테두리는 두껍게 그리지 않음)
        if kw.get("text") is not None:
            self._text = kw.get("text")
        if kw:
            try:
                super().configure(**kw)
            except tk.TclError:
                pass
        if redraw:
            self._paint()

    config = configure

    def cget(self, key):
        if key in ("bg", "background"):
            try:
                return super().cget("bg")      # 지금 보이는 색(hover·눌림 포함)
            except tk.TclError:
                return self._bg
        if key in ("fg", "foreground"):
            try:
                return super().cget("fg")
            except tk.TclError:
                return self._fg
        if key == "state":
            return self._state
        if key == "command":
            return self._command
        if key == "text":
            return self._text
        return super().cget(key)


def make_button(parent, text: str = "", command=None, tk_module=None, **kw):
    """[맥] 색을 지키는 FlatButton · [그 밖] 지금까지의 tk.Button 그대로

    tk_module 을 주면 그 모듈의 Button 을 씁니다 — 검사에서 tk/ttk 를 흉내 위젯으로
    바꿔 끼울 때도 그대로 돌아가게 하기 위해서입니다.
    """
    mod = tk_module or tk
    if mod is tk and sys.platform == "darwin":
        return FlatButton(parent, text=text, command=command, **kw)
    return mod.Button(parent, text=text, command=command, **kw)


class FlowRow(tk.Frame):
    """좁은 칸에서 오른쪽이 잘릴 것 같으면 다음 줄로 넘기는 줄 (v1.4.6)

    한 줄에 넣고 싶은 위젯을 add() 로 넣기만 하면, 칸 폭이 모자랄 때
    뒤쪽 위젯부터 자동으로 아래 줄로 내려 갑니다(2줄·3줄).
    위젯은 place 로 이 틀 안에 직접 놓습니다 — 줄이 바뀌어도 잘리지 않습니다.

        row = FlowRow(body, gap=8)
        row.add(uw.BigCheck(row, text="무음 컷", ...))
        row.add(uw.BigCheck(row, text="음량 -14 LUFS", ...))
    """

    def __init__(self, parent, gap: int = 8, bg: str = None, line_gap: int = 3, **kw):
        try:
            bg = bg or parent.cget("bg")
        except Exception:
            bg = bg or "#ffffff"
        super().__init__(parent, bg=bg, **kw)
        self._gap = gap
        self._line_gap = line_gap
        self._items = []
        self._breaks = set()
        self._height = 1
        self._width = 0
        self._last_error = None
        self._sig = None          # v2.1.3 — 마지막 배치 때의 폭 지문 (검증용)
        self._verify_job = None
        self._cfg_job = None      # v2.2.0 — 자신의 <Configure> 도 40ms 디바운스
        try:
            self.bind("<Configure>", self._on_configure, add="+")
        except Exception:
            pass
        # 카드 틀이 폭을 정하지 않으므로(칸 0 은 늘어나지 않음) 부모 폭을 따라갑니다
        try:
            self.master.bind("<Configure>", self._on_master_configure, add="+")
        except Exception:
            pass

    def _on_master_configure(self, e=None):
        w = int(getattr(e, "width", 0) or 0)
        if w and abs(w - getattr(self, "_mw", 0)) < 4:
            return
        self._mw = w
        try:
            if getattr(self, "_job", None):
                self.after_cancel(self._job)
        except Exception:
            pass
        self._job = self.after(40, self.reflow)

    def _avail(self):
        w = 0
        try:
            w = int(self.master.winfo_width())
        except Exception:
            w = 0
        if w <= 1:
            try:
                w = int(self.winfo_toplevel().winfo_width())
            except Exception:
                w = 0
        if w <= 1:
            w = int(self.winfo_width())
        return w

    def add(self, widget, newline: bool = False, **place_kw):
        """위젯 하나 추가 — newline=True 면 그 위젯부터 새 줄"""
        self._items.append(widget)
        if newline:
            self._breaks.add(id(widget))
        try:
            widget.place(in_=self, x=0, y=0)
        except Exception:
            # place 를 못 쓰는 환경(검사용 흉내 창)에서는 그냥 한 줄로 붙입니다
            try:
                widget.pack(side="left", padx=(self._gap, 0))
            except Exception:
                pass
        self.after_idle(self.reflow)
        return widget

    def remove(self, widget):
        """넣었던 위젯 하나를 뺍니다 — 자리는 다시 잡습니다 (v1.5.2)"""
        try:
            if widget in self._items:
                self._items.remove(widget)
            self._breaks.discard(id(widget))
            widget.place_forget()
        except Exception:
            pass
        self.reflow()

    def clear(self):
        """넣었던 위젯을 모두 뺍니다 (위젯은 지우지 않음) — v1.5.2"""
        for w in list(getattr(self, "_items", [])):
            try:
                w.place_forget()
            except Exception:
                pass
        self._items = []
        self._breaks = set()
        self.reflow()

    def _on_configure(self, e=None):
        """자신의 폭이 바뀔 때 — 창 리사이즈 중 매번 reflow 하지 않고 40ms 모아서 한 번 (v2.2.0)"""
        w = int(getattr(e, "width", 0) or 0)
        if w and abs(w - getattr(self, "_cw", 0)) < 2:
            return
        self._cw = w
        try:
            if getattr(self, "_cfg_job", None):
                self.after_cancel(self._cfg_job)
        except Exception:
            pass
        try:
            self._cfg_job = self.after(40, self._reflow_configured)
        except Exception:
            self._cfg_job = None
            self.reflow()

    def _reflow_configured(self):
        self._cfg_job = None
        self.reflow()

    def rows(self, width: int = None):
        """폭에 맞춰 나눈 줄 목록 (검사에서도 씁니다)

        v1.5.2 — 마지막 줄에 위젯 하나만 덜렁 남으면(고아) 앞 줄에서 하나를 내려
        줄을 고르게 나눕니다. 넓이가 넘치지 않을 때만 옵니다.
        """
        w = int(width if width is not None else self.winfo_width())
        pairs = []
        for it in self._items:
            try:
                iw = max(1, int(it.winfo_reqwidth()))
            except Exception:
                iw = 1
            pairs.append((it, iw, id(it) in self._breaks))
        rows, cur, curw = [], [], 0
        for it, iw, brk in pairs:
            sep = self._gap if cur else 0
            if cur and (brk or (w > 1 and curw + sep + iw > w)):
                rows.append(cur)
                cur, curw = [(it, iw)], iw
            else:
                cur.append((it, iw))
                curw += sep + iw
        if cur:
            rows.append(cur)
        # 고아 줄 정리 — [여러 개] + [하나] → [여러 개-1] + [둘]
        def _sig(row):
            return sum(1 for _w, iw in row if iw >= 24)

        if len(rows) >= 2 and w > 1:
            widths = [sum(iw for _w, iw in r) + self._gap * (len(r) - 1) for r in rows]
            i = len(rows) - 1
            guard = 0
            while i >= 1 and guard < 20:
                guard += 1
                if _sig(rows[i]) < 2 and _sig(rows[i - 1]) >= 3:
                    it, iw = rows[i - 1][-1]
                    new_w = widths[i] + self._gap + iw
                    if new_w <= w:
                        rows[i - 1].pop()
                        widths[i - 1] -= (iw + self._gap)
                        rows[i].insert(0, (it, iw))
                        widths[i] = new_w
                        continue
                i -= 1
        return [[it for it, _iw in r] for r in rows]

    def reflow(self):
        try:
            self._job = None
            w = int(self.winfo_width())
            if w <= 1:
                w = self._avail()
            rows = self.rows(max(40, w))
            y = 0
            for row in rows:
                x = 0
                h = 0
                for j, it in enumerate(row):
                    iw = max(1, int(it.winfo_reqwidth()))
                    ih = max(1, int(it.winfo_reqheight()))
                    it.place(in_=self, x=x, y=y)
                    x += iw + self._gap
                    h = max(h, ih)
                y += h + self._line_gap
            total = max(1, y - self._line_gap) if rows else 1
            if total != getattr(self, "_height", None):
                self._height = total
                self.configure(height=total)
            self._last_error = None
            # v2.1.3 — 배치 직후에는 아직 폭이 안 잡힌 위젯이 있습니다. 구간 시간칸처럼
            #   글자가 들어와 입력칸 폭이 늘어나는 경우, winfo_reqwidth() 가 낡은 값을
            #   돌려줘서 다음 위젯(▶ 단추)이 입력칸 위에 겹쳐 놓였습니다. 한 틱 뒤에
            #   폭 지문을 다시 재어 달라졌으면 다시 배치합니다 (달라지지 않으면 끝).
            try:
                self._sig = (int(self.winfo_width()),
                             tuple((id(it), int(it.winfo_reqwidth()),
                                    int(it.winfo_reqheight())) for it in self._items))
                if getattr(self, "_verify_job", None) is None:
                    self._verify_job = self.after_idle(self._verify_reflow)
            except Exception:
                pass
        except Exception as e:
            import traceback
            self._last_error = repr(e) + "\n" + traceback.format_exc()

    def _verify_reflow(self):
        """v2.1.3 — 배치 뒤 폭이 바뀌었으면(입력칸이 늦게 늘어남) 다시 배치"""
        self._verify_job = None
        try:
            if not self.winfo_exists():
                return
            sig = (int(self.winfo_width()),
                   tuple((id(it), int(it.winfo_reqwidth()),
                          int(it.winfo_reqheight())) for it in self._items))
            if sig != getattr(self, "_sig", None):
                self.reflow()
        except Exception:
            pass

def bind_wrap(label, margin: int = 40, lo: int = 240):
    """부모 폭이 바뀌면 글 줄바꿈 폭도 따라 바꿈 (글자가 잘리지 않게)"""
    holder = label.master

    def _on_configure(e):
        try:
            label.configure(wraplength=max(lo, int(e.width) - margin))
        except Exception:
            pass
    holder.bind("<Configure>", _on_configure, add="+")
