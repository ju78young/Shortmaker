# -*- coding: utf-8 -*-
"""마우스 휠·트랙패드 스크롤 — 쇼츠 메이커 v1.5.1

맥에서 무슨 일이 있었나
    · 맥(Tk)은 휠 한 칸을 `event.delta = ±1` 처럼 **작은 수**로 보냅니다.
      윈도우는 `±120` 입니다. 그래서 `int(-event.delta / 120)` 은 맥에서 늘 `0` 이 되어
      화면이 조금도 내려가지 않았습니다(옆 스크롤바를 끌어야 했던 이유).
    · 또 맥 Tk 는 휠 사건을 '마우스 아래 위젯'이 아니라 '포커스가 있는 위젯'으로 보내는
      경우가 있어, 칸 안쪽의 새 위젯(안내 글·단추)이 생기면 그 위에서 휠이 먹지 않았습니다.

여기서 하는 일
    `wheel_units(event)`      — 운영체제에 맞는 스크롤 칸 수(+아래 / −위). 0 이면 움직이지 않음.
    `WheelRouter(root)`       — 창 전체에 휠을 한 번만 걸고, **마우스 아래** 위젯에서
                                위로 올라가 스크롤 칸(캔버스)을 찾아 그 칸을 내립니다.
                                (위젯마다 하나씩 걸던 예전 방식은 나중에 생긴 위젯을 놓쳤습니다)

검사(tests_v151)에서 확인하는 것
    · 윈도우 delta ±120 → ∓1칸, 맥 delta ±1~±5 → ∓1칸, 리눅스 Button-4/5 → ∓1칸
    · 마우스 아래 위젯이 등록된 스크롤 칸 안이면 그 칸을 움직이고 'break'
    · 글상자(Text)·목록(Treeview)·스크롤바 위에서는 가로채지 않음
"""
from __future__ import annotations

import sys

# 휠을 가로채면 안 되는 위젯 — 스스로 스크롤하거나 값이 바뀌는 것들
_SELF_SCROLLERS = ("Text", "Listbox", "Treeview", "Scrollbar", "TScrollbar")


def is_mac(platform=None):
    p = (platform or sys.platform or "").lower()
    return p.startswith("darwin") or p == "mac"


def wheel_units(event, platform=None):
    """휠 사건 → 스크롤 칸 수 (음수 = 위로, 양수 = 아래로, 0 = 그대로)

    · 맥   : delta 가 ±1~±5 라 **부호**만 씁니다(트랙패드는 사건이 아주 많이 옵니다).
             큰 delta(±6 이상)를 보내는 마우스는 조금 더 내려 줍니다(최대 3칸).
    · 그 밖: delta ÷ 120 (윈도우 한 칸 = 120). 0 이면 ±1칸으로 보정합니다.
    · 리눅스 Button-4/5 : num 이 4면 위(-1), 5면 아래(+1)
    """
    num = getattr(event, "num", None)
    if num in (4, 5):
        return -1 if num == 4 else 1
    try:
        d = float(getattr(event, "delta", 0) or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d == 0:
        return 0
    if is_mac(platform):
        step = -1 if d > 0 else 1
        n = 1
        if abs(d) >= 6:
            n = max(1, min(3, int(abs(d) // 3)))
        return step * n
    n = int(round(abs(d) / 120.0)) or 1
    return -n if d > 0 else n


def mark(widget, canvas=None):
    """이 위젯(과 그 안쪽)이 어느 캔버스를 스크롤하는지 표시

    캔버스에 `_sm_scroll` 을 달아 두면, WheelRouter 가 마우스 아래 위젯에서
    master 를 따라 올라가며 찾아 씁니다.
    """
    target = canvas if canvas is not None else widget
    try:
        widget._sm_scroll = target
    except Exception:
        pass
    return target


def scroll_target_of(widget):
    """위젯 → 위로 올라가며 찾은 스크롤 캔버스 (없으면 None)"""
    w = widget
    seen = 0
    while w is not None and seen < 40:
        seen += 1
        target = getattr(w, "_sm_scroll", None)
        if target is not None:
            return target
        w = getattr(w, "master", None)
    return None


def widget_class(widget):
    try:
        return str(widget.winfo_class() or "")
    except Exception:
        return ""


def is_self_scroller(widget):
    cls = widget_class(widget)
    return any(cls == c or cls.endswith(c) for c in _SELF_SCROLLERS)


def scroll_canvas(canvas, units):
    """캔버스를 units 칸 움직입니다 — 움직였으면 True"""
    if canvas is None or not units:
        return False
    try:
        first, last = canvas.yview()
        if first <= 0.0 and last >= 1.0:      # 스크롤할 것이 없음
            return False
        canvas.yview_scroll(int(units), "units")
        return True
    except Exception:
        return False


class WheelRouter:
    """창 하나에 휠을 한 번만 걸고, 마우스 아래 칸을 찾아 스크롤합니다 (v1.5.1)

    · 위젯별 bind 는 그대로 두어도 됩니다 — 위젯 bind 가 'break' 를 돌려주면
      여기까지 오지 않습니다(이중 스크롤 없음).
    · 맥에서 포커스 위젯으로 사건이 가도 `winfo_containing(x_root, y_root)` 로
      **마우스 아래 위젯**을 직접 찾으므로 칸이 제대로 내려갑니다.
    """

    SEQUENCES = ("<MouseWheel>", "<Button-4>", "<Button-5>")

    def __init__(self, root, platform=None):
        self.root = root
        self.platform = platform
        self.installed = False
        self.last = None

    def install(self):
        if self.installed:
            return self
        for seq in self.SEQUENCES:
            try:
                self.root.bind_all(seq, self.on_wheel, add="+")
            except Exception:
                continue
        self.installed = True
        return self

    def widget_under(self, event):
        try:
            w = self.root.winfo_containing(int(event.x_root), int(event.y_root))
        except Exception:
            w = None
        return w or getattr(event, "widget", None)

    def on_wheel(self, event):
        widget = self.widget_under(event)
        if widget is None:
            return None
        if is_self_scroller(widget):
            return None                      # 글상자·목록·스크롤바는 그대로
        units = wheel_units(event, self.platform)
        self.last = (widget, units)
        if not units:
            return None
        if scroll_canvas(scroll_target_of(widget), units):
            return "break"
        return None


def bind_wheel(widget, canvas, skip=None, platform=None):
    """예전 방식 — 위젯(과 그 안쪽)마다 직접 휠을 겁니다 (다이얼로그 등 좁은 곳용)

    새 화면은 `WheelRouter` 를 쓰고, 이미 만들어진 위젯 트리에는 이 함수를 씁니다.
    """
    if skip is None:
        skip = (("Treeview", "Text", "Scrollbar", "ScrolledText"))
    try:
        cls = widget_class(widget)
        if not any(s in cls for s in skip):
            mark(widget, canvas)
            widget.bind("<MouseWheel>", lambda e, c=canvas: _on_wheel(c, e, platform), add="+")
            widget.bind("<Button-4>", lambda e, c=canvas: _on_wheel(c, e, platform), add="+")
            widget.bind("<Button-5>", lambda e, c=canvas: _on_wheel(c, e, platform), add="+")
        for child in widget.winfo_children():
            bind_wheel(child, canvas, skip, platform)
    except Exception:
        pass


def _on_wheel(canvas, event, platform=None):
    units = wheel_units(event, platform)
    return "break" if scroll_canvas(canvas, units) else None
