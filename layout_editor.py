# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.6 — [⚙ 배치 편집] 창

현재 탭의 카드마다
  · 표시 / 숨김
  · 어느 단(1·2·3단, 2단 보기는 왼쪽·오른쪽)
  · 순서(▲ ▼)
  · 기본 접힘
을 정하고, 단 폭·상하 높이·미리보기 크기까지 함께 맞춥니다.
[적용 및 저장] 을 누르면 layout.json 에 남기고 화면을 바로 다시 그립니다.
"""
import json
import copy
import tkinter as tk
from tkinter import ttk

import layout_prefs
import ui_widgets as uw

def _u(win) -> float:
    """화면 배율 (96dpi = 1.0) — 창 크기·칸 폭을 배율만큼 키운다 (v2.0.1)"""
    try:
        return max(1.0, float(uw.ui_scale(win)))
    except Exception:
        return 1.0

FONT_NAME = "맑은 고딕"
F_BODY = (FONT_NAME, 12)
F_BOLD = (FONT_NAME, 12, "bold")
F_HEAD = (FONT_NAME, 14, "bold")
F_SMALL = (FONT_NAME, 10)
BG, CARD, CARD_HEAD, LINE = "#eef2f7", "#ffffff", "#e3ecf7", "#c7d2e0"
TEXT, MUTED, HEAD, ACCENT = "#1e232b", "#65717f", "#0d3c6b", "#1565c0"


class LayoutEditor(tk.Toplevel):
    def __init__(self, app, tab=None):
        super().__init__(app.root)
        self.app = app
        self.tab = tab or ("land" if app.mode == "land" else "shorts")
        self.layout = "3" if str(app.layout) == "3" else "2"
        self.title("배치 편집 — " + layout_prefs.TAB_LABELS.get(self.tab, self.tab))
        self.configure(bg=BG)
        self.resizable(True, True)
        try:
            self.transient(app.root)
        except Exception:
            pass
        self.data = copy.deepcopy(app.layout_data)
        conf = layout_prefs.get(self.data, self.tab, self.layout)
        self.order = list(conf["order"])
        self.cards = copy.deepcopy(conf["cards"])
        self.rows = {}
        self._ratio_job = None
        self._build()
        u = _u(self)
        w, h = int(900 * u), int(760 * u)
        try:                              # 화면 가운데(작업 표시줄 뺀 영역)에 놓는다
            aw, ah = uw.screen_workarea(self)
            x = max(0, (aw - w) // 2)
            y = max(0, (ah - h) // 3)
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            self.geometry(f"{w}x{h}")
        self.minsize(int(760 * u), int(600 * u))
        try:
            self.grab_set()
        except Exception:
            pass

    # ------------------------------------------------------------ 화면
    def _build(self):
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(top, text="⚙ 레이아웃", bg=BG, fg=HEAD, font=(FONT_NAME, 16, "bold")).pack(side="left")
        tk.Label(top, text=layout_prefs.TAB_LABELS.get(self.tab, self.tab),
                 bg=BG, fg=MUTED, font=F_BODY).pack(side="left", padx=(10, 0))
        # 보기 방식 — 2단 / 3단도 여기서 (v1.4.6)
        self.var_layout = tk.StringVar(value=self.layout)
        pick = tk.Frame(top, bg=BG)
        pick.pack(side="left", padx=(18, 0))
        tk.Label(pick, text="보기 방식", bg=BG, fg=TEXT, font=F_BOLD).pack(side="left",
                                                                        padx=(0, 6))
        for val, text in (("2", "2단"), ("3", "3단")):
            ttk.Radiobutton(pick, text=text, value=val, variable=self.var_layout,
                            command=self._switch_layout).pack(side="left", padx=(0, 8))
        tk.Label(top, text="고른 뒤 [적용 및 저장] 을 누르세요.",
                 bg=BG, fg=MUTED, font=F_SMALL).pack(side="right")

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=BG, width=int(300 * _u(self)))
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)

        self._build_cards(left)
        self._build_ratios(right)
        self._build_buttons()

    def _build_cards(self, parent):
        box = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="both", expand=True)
        head = tk.Frame(box, bg=CARD_HEAD)
        head.pack(fill="x")
        widths = (6, 20, 8, 7, 8)
        heads = ["표시", "카드", "단", "순서", "기본"]
        for i, (text, w) in enumerate(zip(heads, widths)):
            tk.Label(head, text=text, bg=CARD_HEAD, fg=MUTED, font=F_SMALL, width=w,
                     anchor="w").grid(row=0, column=i, padx=(10 if i == 0 else 4, 0), pady=6,
                                      sticky="w")
        canvas = tk.Canvas(box, bg=CARD, highlightthickness=0, height=420)
        sb = ttk.Scrollbar(box, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=CARD)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        # v1.5.1 — 맥 휠(±1)에서도 내려가게 (이 창은 자기 캔버스를 표시해 둡니다)
        try:
            import scroll_util
            scroll_util.mark(canvas, canvas)
            scroll_util.mark(inner, canvas)
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                for w in (canvas, inner):
                    w.bind(seq, lambda e, c=canvas: scroll_util._on_wheel(c, e), add="+")
        except Exception:
            pass
        self._inner = inner
        self._paint_rows()

    def _paint_rows(self):
        for w in getattr(self, "_inner", tk.Frame()).winfo_children():
            w.destroy()
        self.rows = {}
        cols = list(layout_prefs.COLS3) if self.layout == "3" else list(layout_prefs.COLS2)
        labels = layout_prefs.COL_LABELS3 if self.layout == "3" else layout_prefs.COL_LABELS2
        for r, key in enumerate(self.order):
            props = self.cards.setdefault(key, {"col": cols[0], "hidden": False,
                                                "collapsed": False})
            if props.get("col") not in cols:
                props["col"] = cols[0]
            var_show = tk.BooleanVar(value=not props.get("hidden"))
            var_col = tk.StringVar(value=labels[props["col"]])
            var_fold = tk.StringVar(value="접힘" if props.get("collapsed") else "펼침")
            bg = CARD if r % 2 == 0 else "#f6f9fd"
            tk.Checkbutton(self._inner, variable=var_show, bg=bg, activebackground=bg,
                           command=lambda k=key: self._toggle_show(k)).grid(
                row=r, column=0, padx=(12, 0), pady=3, sticky="w")
            tk.Label(self._inner, text=layout_prefs.card_label(self.tab, key), bg=bg, fg=TEXT,
                     font=F_BODY, anchor="w").grid(row=r, column=1, sticky="w", padx=(2, 0))
            cb = ttk.Combobox(self._inner, textvariable=var_col, values=list(labels.values()),
                              width=7, state="readonly", font=F_SMALL)
            cb.grid(row=r, column=2, padx=4, pady=3)
            cb.bind("<<ComboboxSelected>>",
                    lambda _e, k=key, c=cols, lab=labels: self._set_col(k, c, lab))
            up = ttk.Button(self._inner, text="▲", width=3,
                            command=lambda k=key: self._move(k, -1))
            up.grid(row=r, column=3, padx=(4, 0), pady=3)
            dn = ttk.Button(self._inner, text="▼", width=3,
                            command=lambda k=key: self._move(k, 1))
            dn.grid(row=r, column=4, padx=(2, 0), pady=3)
            fb = ttk.Combobox(self._inner, textvariable=var_fold, values=["펼침", "접힘"],
                              width=6, state="readonly", font=F_SMALL)
            fb.grid(row=r, column=5, padx=(8, 12), pady=3)
            fb.bind("<<ComboboxSelected>>", lambda _e, k=key: self._set_fold(k))
            self.rows[key] = {"show": var_show, "col": var_col, "fold": var_fold, "bg": bg}

    def _switch_layout(self):
        """2단 ↔ 3단 — 그 배치에 저장된 카드 설정을 다시 불러옵니다 (v1.4.6)"""
        new = self.var_layout.get()
        if new == self.layout:
            return
        self._stash_current()
        self.layout = new
        conf = layout_prefs.get(self.data, self.tab, self.layout)
        self.order = list(conf["order"])
        self.cards = copy.deepcopy(conf["cards"])
        self._paint_rows()
        for w in list(getattr(self, "_ratio_host", tk.Frame()).winfo_children()):
            w.destroy()
        self._build_ratio_box(self._ratio_host)

    def _stash_current(self):
        """지금 화면의 카드 설정을 데이터에 담아 둠 (적용 전에도 배치를 오갈 수 있게)"""
        conf = layout_prefs.get(self.data, self.tab, self.layout)
        conf["order"] = list(self.order)
        conf["cards"] = copy.deepcopy(self.cards)
        self.data["tabs"][self.tab][self.layout] = conf

    def _build_ratios(self, parent):
        self._ratio_host = parent
        self._build_ratio_box(parent)

    def _build_ratio_box(self, parent):
        box = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="both", expand=True)
        head = tk.Frame(box, bg=CARD_HEAD)
        head.pack(fill="x")
        tk.Label(head, text="크기 · 비율", bg=CARD_HEAD, fg=HEAD, font=F_HEAD).pack(
            side="left", padx=12, pady=6)
        self._scales = {}
        inner = tk.Frame(box, bg=CARD)
        inner.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        app = self.app
        if self.layout == "3":
            a, b = app._s3()
            self._add_scale(inner, "1단 폭", int(round(a * 100)), 18, 55, self._ratio_changed)
            self._add_scale(inner, "2단 폭", int(round((b - a) * 100)), 20, 60,
                            self._ratio_changed)
            tk.Label(inner, text="3단은 남은 폭을 씁니다.", bg=CARD, fg=MUTED,
                     font=F_SMALL).pack(anchor="w", pady=(0, 8))
        else:
            self._add_scale(inner, "왼쪽 폭", int(round(app.split_ratio * 100)), 30, 80,
                            self._ratio_changed)
        self._add_scale(inner, "카드 ↕ 진행 기록", int(round(getattr(app, "_mid_ratio", 0.7) * 100)),
                        25, 85, self._ratio_changed)
        self._add_scale(inner, "미리보기 ↕ 진행 기록",
                        int(round(getattr(app, "_log_ratio", 0.58) * 100)), 30, 90,
                        self._ratio_changed)
        self._add_scale(inner, "미리보기 크기", int(round(float(getattr(app, "_pv_scale", 1.0)) * 100)),
                        50, 160, self._ratio_changed)
        btns = tk.Frame(inner, bg=CARD)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="미리보기 창에 맞추기",
                   command=self._fit_preview).pack(side="left")
        tk.Label(inner, text="경계선을 마우스로 끌어 바꾼 값도 여기에 그대로 보입니다.",
                 bg=CARD, fg=MUTED, font=F_SMALL, wraplength=int(250 * _u(self)),
                 justify="left").pack(anchor="w", pady=(10, 0))

    def _add_scale(self, parent, label, value, lo, hi, cmd):
        tk.Label(parent, text=label + " (%)", bg=CARD, fg=TEXT, font=F_BOLD).pack(anchor="w")
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(0, 8))
        var = tk.IntVar(value=max(lo, min(hi, int(value))))
        sc = ttk.Scale(row, from_=lo, to=hi, orient="horizontal", length=int(170 * _u(self)),
                       variable=var, command=lambda _v, f=cmd: f())
        sc.pack(side="left")
        lb = tk.Label(row, text=str(var.get()), bg=CARD, fg=ACCENT, font=F_BOLD, width=4)
        lb.pack(side="left", padx=(6, 0))
        var.trace_add("write", lambda *_a, v=var, l=lb: l.configure(text=str(v.get())))
        self._scales[label] = var

    def _build_buttons(self):
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text="적용 및 저장", command=self.apply).pack(side="left")
        ttk.Button(bar, text="기본값 복원", command=self.restore_defaults).pack(side="left",
                                                                             padx=(8, 0))
        ttk.Button(bar, text="닫기", command=self.close).pack(side="right")
        tk.Label(bar, text="layout.json 에 저장됩니다 · 다음 실행에도 그대로",
                 bg=BG, fg=MUTED, font=F_SMALL).pack(side="right", padx=(0, 12))

    # ------------------------------------------------------------ 조작
    def _toggle_show(self, key):
        self.cards[key]["hidden"] = not bool(self.rows[key]["show"].get())

    def _set_col(self, key, cols, labels):
        picked = self.rows[key]["col"].get()
        for c, text in labels.items():
            if text == picked:
                self.cards[key]["col"] = c
                break
        # 같은 단 안에서 순서를 유지한 채로 다시 그립니다
        conf = {"order": self.order, "cards": self.cards}
        layout_prefs.move(conf, key, 0)
        self._paint_rows()

    def _set_fold(self, key):
        self.cards[key]["collapsed"] = (self.rows[key]["fold"].get() == "접힘")

    def _move(self, key, delta):
        conf = {"order": self.order, "cards": self.cards}
        if layout_prefs.move(conf, key, delta):
            self.order = conf["order"]
            self._paint_rows()

    def _ratio_values(self):
        v = {k: int(var.get()) for k, var in self._scales.items()}
        return v

    def _ratio_changed(self):
        if self._ratio_job:
            try:
                self.after_cancel(self._ratio_job)
            except Exception:
                pass
        self._ratio_job = self.after(120, lambda: self._apply_ratios(live=True))

    def _apply_ratios(self, live=False):
        self._ratio_job = None
        vals = self._ratio_values()
        app = self.app
        if self.layout == "3":
            a = max(0.18, min(0.58, vals.get("1단 폭", 33) / 100.0))
            b = a + max(0.20, min(0.60, vals.get("2단 폭", 33) / 100.0))
            b = min(0.82, max(a + 0.18, b))
            if self.tab == "land":
                app.split3_land = [a, b]
            else:
                app.split3 = [a, b]
        else:
            app.split_ratio = max(0.30, min(0.80, vals.get("왼쪽 폭", 57) / 100.0))
        app._mid_ratio = max(0.25, min(0.85, vals.get("카드 ↕ 진행 기록", 70) / 100.0))
        app._log_ratio = max(0.30, min(0.90, vals.get("미리보기 ↕ 진행 기록", 58) / 100.0))
        app._pv_scale = max(layout_prefs.PREVIEW_SCALE_MIN,
                            min(layout_prefs.PREVIEW_SCALE_MAX,
                                vals.get("미리보기 크기", 100) / 100.0))
        try:
            app._place_sash(redraw=True)
            app._place_col_sashes(redraw=True)
        except Exception:
            pass

    def _fit_preview(self):
        self._scales["미리보기 크기"].set(100)
        self._apply_ratios()

    # ------------------------------------------------------------ 적용
    def apply(self):
        tab = self.tab
        conf = layout_prefs.get(self.data, tab, self.layout)
        conf["order"] = list(self.order)
        conf["cards"] = copy.deepcopy(self.cards)
        self.data["tabs"][tab][self.layout] = conf
        try:
            self.data["preview_scale"][tab] = max(
                layout_prefs.PREVIEW_SCALE_MIN,
                min(layout_prefs.PREVIEW_SCALE_MAX,
                    self._ratio_values().get("미리보기 크기", 100) / 100.0))
        except Exception:
            pass
        self.app.layout_data = self.data
        self.app._save_layout()
        self._apply_ratios()
        layout_changed = (str(getattr(self.app, "layout", "2")) != self.layout)
        if layout_changed:
            self.app.layout = self.layout
            try:
                self.app.v_layout.set(self.layout)
            except Exception:
                pass
        try:
            self.app.save_state()
        except Exception:
            pass
        if self.app.mode == tab:
            try:
                self.app._capture_mode()
                self.app._rebuild_ui()
            except Exception as e:
                try:
                    self.app.log(f"※ 배치를 적용하지 못했습니다: {e}")
                except Exception:
                    pass
        return True

    def restore_defaults(self):
        layout_prefs.reset_tab(self.data, self.tab)
        conf = layout_prefs.get(self.data, self.tab, self.layout)
        self.order = list(conf["order"])
        self.cards = copy.deepcopy(conf["cards"])
        self._paint_rows()
        for name in list(self._scales):
            if "미리보기 크기" in name:
                self._scales[name].set(100)
        self.apply()

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
