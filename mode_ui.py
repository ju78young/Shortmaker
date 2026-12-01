# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.1.0 — 새 탭 화면 (가로 16:9 · 썸네일 제작)

ShortsMaker.pyw 가 이 파일의 두 패널을 불러 씁니다.
  · LandscapePanel — 16:9 가로 영상 편집 (구간·로고 2개·말자막·유튜브)
  · ThumbnailPanel — 썸네일 제작 (장면 뽑기·템플릿 14종·글자·모델·저장)
  · ModelDialog    — 로컬 모델 선택·설치 (rembg / SDXL-Turbo / 프레임만)
"""
import json
import os
import threading
import time
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
import tkinter as tk

import shorts_maker as sm
import landscape_maker as lm
import thumbnail_maker as tm
import youtube_uploader as yu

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


def card(parent, title, hint=None):
    outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
    outer.pack(fill="x", padx=2, pady=(0, 11))
    head = tk.Frame(outer, bg=CARD_HEAD)
    head.pack(fill="x")
    tk.Label(head, text="■ " + title, bg=CARD_HEAD, fg=HEAD, font=F_HEAD,
             anchor="w").pack(side="left", padx=(13, 0), pady=(8, 7))
    if hint:
        tk.Label(head, text=hint, bg=CARD_HEAD, fg=MUTED, font=F_SMALL,
                 anchor="w", justify="left", wraplength=320).pack(side="left", padx=(10, 12),
                                                                  pady=(10, 2))
    tk.Frame(outer, bg=CARD_LINE, height=1).pack(fill="x")
    body = tk.Frame(outer, bg=CARD)
    body.pack(fill="x", padx=14, pady=(10, 13))
    body.grid_columnconfigure(1, weight=1)
    return body


def label(body, r, text):
    tk.Label(body, text=text, bg=CARD, fg=TEXT, font=F_BOLD, anchor="w",
             justify="left").grid(row=r, column=0, sticky="w", padx=(0, 12), pady=5)


def hint(body, r, text):
    tk.Label(body, text=text, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
             wraplength=430).grid(row=r, column=0, columnspan=4, sticky="ew", pady=(2, 4))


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


class LandscapePanel(tk.Frame):
    """16:9 가로 영상 편집 탭"""
    POSITIONS = lm.POSITIONS

    def __init__(self, master, app, state=None):
        super().__init__(master, bg=BG)
        self.app = app
        S = lm.load_land_settings()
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
        self.v["start"] = sv("start", f"{S['구간시작']:g}")
        self.v["end"] = sv("end", f"{S['구간끝']:g}")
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
        self.v["style"] = tk.StringVar(value=STYLE_LABELS.get(S["자막스타일"], list(STYLE_LABELS)[0]))
        self.v["size"] = sv("size", S["글자크기"])
        self.v["color"] = sv("color", S["글자색"])
        self.v["bar"] = sv("bar", S["박스색"])
        self.v["hi"] = sv("hi", S["강조색"])
        self.v["gap"] = sv("gap", f"{S['자막여백']:g}")
        self.v["react"] = bv("react", S["반응형"])
        self.v["maxchars"] = sv("maxchars", S["최대글자"])
        self.v["yt"] = bv("yt", bool(st.get("yt", False)))
        self.v["privacy"] = tk.StringVar(value=PRIVACY_LABELS.get(st.get("privacy", S["유튜브공개"]),
                                                                  PRIVACY_LABELS["private"]))
        self.v["desc"] = sv("desc", st.get("desc", S["유튜브설명"]))
        self.v["tags"] = sv("tags", st.get("tags", S["유튜브태그"]))
        self.v["size_out"] = tk.StringVar(value=st.get("size_out", S["출력크기"]))
        self.status = tk.StringVar(value="영상을 고르고 구간을 정한 뒤 [16:9 제작 시작]을 누르세요.")
        self._build()
        self._watch()

    # ------------------------------------------------------------ 화면
    def _build(self):
        v = self.v
        b = card(self, "원본 영상", "16:9 비율·해상도를 그대로 지킵니다")
        f = tk.Frame(b, bg=CARD)
        f.grid(row=0, column=1, sticky="ew", pady=5)
        ttk.Entry(f, textvariable=v["video"], font=F_INPUT).pack(side="left", fill="x", expand=True)
        ttk.Button(f, text="찾기", width=6, command=self.pick_video).pack(side="left", padx=(8, 0))
        self.l_dur = tk.Label(b, text="", bg=CARD, fg=ACCENT, font=F_BOLD, anchor="w")
        self.l_dur.grid(row=1, column=1, sticky="w")
        if v["video"].get():
            self.show_duration()

        b = card(self, "구간 자르기", "끝을 0 으로 두면 영상 끝까지")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=4, sticky="ew")
        for i, (key, name) in enumerate((("start", "시작(초)"), ("end", "끝(초)"))):
            box = tk.Frame(row, bg=CARD)
            box.pack(side="left", padx=(0, 14))
            tk.Label(box, text=name, bg=CARD, fg=TEXT, font=F_BOLD).pack(anchor="w")
            ttk.Entry(box, textvariable=v[key], width=10, font=F_INPUT).pack(anchor="w", pady=(3, 0))
        ttk.Button(row, text="전체 구간", command=self.reset_range).pack(side="left", pady=(18, 0))
        hint(b, 1, "예) 시작 30 · 끝 75 → 30초부터 45초 길이. 영상 길이를 넘는 값은 자동으로 줄입니다.")
        hint(b, 2, "말자막을 끄면 Whisper 음성 인식을 하지 않아 훨씬 빨리 만들고, 미리보기에도 예시 자막이 나오지 않습니다.")

        for i in (1, 2):
            b = card(self, f"로고 {i}", "위치 6가지 + 가로·세로 미세 이동(px)")
            tk.Checkbutton(b, text="사용", variable=v[f"l{i}_on"], bg=CARD, fg=TEXT, font=F_BODY,
                           activebackground=CARD, selectcolor="#ffffff",
                           highlightthickness=0, bd=0).grid(row=0, column=0, sticky="w", pady=4)
            f = tk.Frame(b, bg=CARD)
            f.grid(row=0, column=1, columnspan=3, sticky="ew", pady=5)
            ttk.Entry(f, textvariable=v[f"l{i}_path"], font=F_INPUT).pack(side="left", fill="x", expand=True)
            ttk.Button(f, text="찾기", width=6,
                       command=lambda i=i: self.pick_logo(i)).pack(side="left", padx=(8, 0))
            ttk.Button(f, text="✕", width=3, command=lambda i=i: v[f"l{i}_path"].set("")).pack(
                side="left", padx=(4, 0))
            row = tk.Frame(b, bg=CARD)
            row.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(4, 4))
            tk.Label(row, text="크기%", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=10, to=300, increment=5, width=6, textvariable=v[f"l{i}_scale"],
                        font=F_INPUT).pack(side="left", padx=(4, 12))
            tk.Label(row, text="위치", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Combobox(row, textvariable=v[f"l{i}_pos"], values=list(self.POSITIONS), width=9,
                         state="readonly", font=F_BODY).pack(side="left", padx=(4, 12))
            tk.Label(row, text="가로", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=-800, to=800, increment=10, width=6,
                        textvariable=v[f"l{i}_x"], font=F_INPUT).pack(side="left", padx=(4, 10))
            tk.Label(row, text="세로", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
            ttk.Spinbox(row, from_=-800, to=800, increment=10, width=6,
                        textvariable=v[f"l{i}_y"], font=F_INPUT).pack(side="left", padx=(4, 0))

        b = card(self, "말자막", "쇼츠와 같은 음성 인식·스타일·글꼴")
        tk.Checkbutton(b, text="말자막 넣기 (끄면 음성 인식 없이 빠르게 제작)", variable=v["sub"], bg=CARD, fg=TEXT,
                       font=F_BODY, activebackground=CARD, selectcolor="#ffffff",
                       highlightthickness=0, bd=0).grid(row=0, column=1, sticky="w", pady=4)
        label(b, 1, "스타일")
        ttk.Combobox(b, textvariable=v["style"], values=list(STYLE_LABELS.values()), state="readonly",
                     font=F_BODY).grid(row=1, column=1, sticky="w", pady=5)
        row = tk.Frame(b, bg=CARD)
        row.grid(row=2, column=1, sticky="ew", pady=4)
        tk.Label(row, text="크기", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row, from_=24, to=200, increment=4, width=5, textvariable=v["size"],
                    font=F_INPUT).pack(side="left", padx=(4, 12))
        tk.Label(row, text="아래 여백", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row, from_=0, to=300, increment=4, width=5, textvariable=v["gap"],
                    font=F_INPUT).pack(side="left", padx=(4, 12))
        tk.Label(row, text="최대 글자", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left")
        ttk.Spinbox(row, from_=8, to=60, width=5, textvariable=v["maxchars"],
                    font=F_INPUT).pack(side="left", padx=(4, 0))
        row = tk.Frame(b, bg=CARD)
        row.grid(row=3, column=1, sticky="ew", pady=4)
        for text, key in (("글자색", "color"), ("박스색", "bar"), ("강조색", "hi")):
            box = tk.Frame(row, bg=CARD)
            box.pack(side="left", padx=(0, 10))
            ttk.Button(box, text=text, width=7,
                       command=lambda key=key: ask_color(self, v[key], text)).pack(side="left")
            sw = tk.Label(box, text="  ", bg="#" + (v[key].get() or "FFFFFF"), width=2,
                          relief="solid", bd=1)
            sw.pack(side="left", padx=(4, 0))
            v[key].trace_add("write", lambda *_a, sw=sw, key=key: self._swatch(sw, v[key].get()))
        tk.Checkbutton(b, text="반응형 (지금 말하는 단어 강조)", variable=v["react"], bg=CARD,
                       fg=TEXT, font=F_BODY, activebackground=CARD, selectcolor="#ffffff",
                       highlightthickness=0, bd=0).grid(row=4, column=1, sticky="w", pady=4)

        b = card(self, "유튜브", "16:9 는 #Shorts 태그를 붙이지 않습니다")
        tk.Checkbutton(b, text="제작 후 유튜브에 올리기", variable=v["yt"], bg=CARD, fg=TEXT,
                       font=F_BODY, activebackground=CARD, selectcolor="#ffffff",
                       highlightthickness=0, bd=0).grid(row=0, column=1, sticky="w", pady=4)
        label(b, 1, "공개")
        ttk.Combobox(b, textvariable=v["privacy"], values=list(PRIVACY_LABELS.values()),
                     state="readonly", width=18, font=F_BODY).grid(row=1, column=1, sticky="w", pady=4)
        label(b, 2, "설명")
        ttk.Entry(b, textvariable=v["desc"], font=F_INPUT).grid(row=2, column=1, sticky="ew", pady=4)
        label(b, 3, "태그")
        ttk.Entry(b, textvariable=v["tags"], font=F_INPUT).grid(row=3, column=1, sticky="ew", pady=4)
        self.l_thumb = tk.Label(b, text=self._thumb_text(), bg=CARD, fg=MUTED, font=F_SMALL,
                                anchor="w", justify="left", wraplength=420)
        self.l_thumb.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        b = card(self, "출력", "완성 폴더에 MP4 로 저장")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Combobox(row, textvariable=v["size_out"], values=list(lm.SIZES), width=12,
                     state="readonly", font=F_BODY).pack(side="left")
        tk.Label(row, text="해상도", bg=CARD, fg=MUTED, font=F_SMALL).pack(side="left", padx=(6, 12))
        ttk.Entry(row, textvariable=v["out"], font=F_INPUT).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="찾기", width=6, command=self.pick_out).pack(side="left", padx=(6, 0))
        tk.Label(b, textvariable=self.status, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left", wraplength=440).grid(row=1, column=0, columnspan=4, sticky="ew",
                                                      pady=(6, 0))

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

    def _watch(self):
        for var in self.v.values():
            var.trace_add("write", lambda *_a: self.app.schedule_preview())

    # ------------------------------------------------------------ 값
    def pick_video(self):
        p = filedialog.askopenfilename(title="가로 영상 고르기", filetypes=[
            ("동영상", " ".join("*" + e for e in sorted(sm.VIDEO_EXT))), ("모든 파일", "*.*")])
        if p:
            self.v["video"].set(p)
            self.show_duration()

    def pick_logo(self, i):
        p = filedialog.askopenfilename(title=f"로고 {i} 고르기",
                                       filetypes=[("이미지", " ".join("*" + e for e in sm.IMAGE_EXT))])
        if p:
            self.v[f"l{i}_path"].set(p)
            self.v[f"l{i}_on"].set(True)

    def pick_out(self):
        p = filedialog.askdirectory(title="저장 폴더")
        if p:
            self.v["out"].set(p)

    def reset_range(self):
        self.v["start"].set("0")
        self.v["end"].set("0")

    def show_duration(self):
        p = self.v["video"].get().strip()
        if not p or not Path(p).is_file():
            self.l_dur.configure(text="")
            return
        total = sm.video_duration(self.app.ffprobe, Path(p))
        size = sm.probe_size(self.app.ffprobe, Path(p)) if self.app.ffprobe else None
        self.l_dur.configure(text=(f"길이 {sm.fmt_time(total)}" if total else "길이 확인 중")
                             + (f" · {size[0]}x{size[1]}" if size else ""))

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
        S.update({
            "출력크기": self.v["size_out"].get() or "1920x1080",
            "구간시작": num(self.v["start"].get(), 0, 10 ** 6, 0),
            "구간끝": num(self.v["end"].get(), 0, 10 ** 6, 0),
            "자막사용": bool(self.v["sub"].get()), "자막스타일": style,
            "글자크기": int(num(self.v["size"].get(), 24, 300, 96)),
            "글자색": self.v["color"].get().strip().lstrip("#") or "FFFFFF",
            "박스색": self.v["bar"].get().strip().lstrip("#") or "FFFFFF",
            "강조색": self.v["hi"].get().strip().lstrip("#") or "FFE400",
            "테두리두께": 14, "반응형": bool(self.v["react"].get()),
            "자막여백": num(self.v["gap"].get(), 0, 300, 56),
            "최대글자": int(num(self.v["maxchars"].get(), 8, 60, 24)),
            "유튜브공개": next((k for k, v in PRIVACY_LABELS.items() if v == self.v["privacy"].get()),
                             "private"),
            "유튜브설명": self.v["desc"].get().strip(),
            "유튜브태그": self.v["tags"].get().strip(),
            "썸네일": getattr(self.app, "thumb_file", "") or "",
        })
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
        return {"video": video, "start": num(self.v["start"].get(), 0, 10 ** 6, 0),
                "logos": self.logos(), "S": self.settings()}

    def render_snapshot(self, snap, out, size):
        return lm.render_preview(self.app.ffmpeg, self.app.ffprobe, snap["video"], snap["start"],
                                 snap["logos"], snap["S"], out, size=size)

    def render_preview(self, out, size):
        return self.render_snapshot(self.snapshot(), out, size)

    # ------------------------------------------------------------ 제작
    def start(self):
        video = self.video_path()
        if video is None:
            messagebox.showwarning("가로 영상", "원본 영상을 고르세요.")
            return
        S = self.settings()
        try:
            lm.save_land_settings(S)
        except Exception as e:
            self.app.log(f"※ 설정.ini 에 저장하지 못했습니다: {e}")
        out_dir = Path(self.v["out"].get().strip() or sm.완성)
        out_dir.mkdir(parents=True, exist_ok=True)
        start, end = S["구간시작"], S["구간끝"]
        total = sm.video_duration(self.app.ffprobe, video)
        if total and start >= total:
            messagebox.showwarning("가로 영상", f"시작 시간이 영상 길이({sm.fmt_time(total)})보다 깁니다.")
            return
        tag = "가로" if not start else f"가로_{int(start)}s"
        out = out_dir / f"{video.stem}_{tag}.mp4"
        i = 1
        while out.exists():
            out = out_dir / f"{video.stem}_{tag}_{i}.mp4"
            i += 1
        self.app.stop_flag.clear()
        self.app.set_busy(True, "16:9 제작 중…")
        self.status.set("제작 중…")
        self.app.log(f"━━ 16:9 제작 시작: {video.name} → {out.name}")

        def work():
            try:
                res = lm.make_landscape(self.app.ffmpeg, self.app.ffprobe, video, out, S,
                                        self.logos(), start, end,
                                        progress=lambda m: self.app.q.put(f"  {m}"),
                                        should_stop=self.app.stop_flag.is_set)
                if res is None:
                    self.app.q.put("  중지했습니다.")
                    self.app.q.put(("call", lambda: self.done(None, None)))
                    return
                up = None
                if self.v["yt"].get():
                    self.app.q.put("  ▶ 유튜브 업로드 중… (#Shorts 태그 없이)")
                    up = yu.upload_video(str(out), title=out.stem, description=S["유튜브설명"],
                                         tags=S["유튜브태그"], privacy=S["유튜브공개"],
                                         category="22", add_shorts=False,
                                         thumbnail=(self.app.thumb_file or None),
                                         base=sm.BASE)
                self.app.q.put(("call", lambda: self.done(res, up)))
            except Exception as e:
                self.app.q.put(f"✖ 실패: {e}")
                self.app.q.put(("call", lambda: self.done(None, None)))

        threading.Thread(target=work, daemon=True).start()

    def done(self, path, upload):
        self.app.set_busy(False)
        if path:
            self.status.set(f"완료: {path}")
            self.app.log(f"  ✔ 저장: {path}")
            self.app.v_status.set("16:9 완료")
            self.app.refresh_finished()
            try:
                self.app.open_output_folder(quiet=True)
            except Exception:
                pass
        else:
            self.status.set("제작을 마치지 못했습니다 — 진행 기록을 확인하세요.")
        if upload:
            if upload.get("ok"):
                self.app.log(f"  ✔ 유튜브 업로드: {upload.get('url')}")
            else:
                self.app.log(f"  ✖ 유튜브 업로드 실패: {upload.get('error')}")


class ThumbnailPanel(tk.Frame):
    """썸네일 제작 탭 — 장면 고르기 · 템플릿 14종 · 글자 · 모델 · 저장"""

    def __init__(self, master, app, state=None):
        super().__init__(master, bg=BG)
        self.app = app
        st = dict(state or {})
        S = sm.load_settings()
        self.v = {
            "kind": tk.StringVar(value=st.get("kind", "video")),
            "source": tk.StringVar(value=st.get("source", app.v_video.get() or "")),
            "frame": tk.StringVar(value=st.get("frame", "")),
            "template": tk.StringVar(value=st.get("template", tm.DEFAULT_TEMPLATE)),
            "title": tk.StringVar(value=st.get("title", "제목을 적어 주세요")),
            "subtitle": tk.StringVar(value=st.get("subtitle", "")),
            "badge": tk.StringVar(value=st.get("badge", "속보")),
            "accent": tk.StringVar(value=st.get("accent", "FF2B2B")),
            "fontkey": tk.StringVar(value=st.get("fontkey", "")),
            "cutout": tk.BooleanVar(value=bool(st.get("cutout", False))),
            "format": tk.StringVar(value=st.get("format", "PNG")),
        }
        self.cands = []
        self.cand_imgs = []
        self.cut_img = None
        self.status = tk.StringVar(value="영상이나 사진을 고르고 [장면 뽑기] → 템플릿을 고르세요.")
        self._tpl_imgs = {}
        fonts = getattr(app, "fonts", {}) or {}
        if not self.v["fontkey"].get() and fonts:
            self.v["fontkey"].set(next(iter(fonts)))
        self._build()
        self._watch()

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

        b = card(self, "템플릿 14종", "누르면 바로 미리보기에 적용")
        self.tpl_holder = tk.Frame(b, bg=CARD)
        self.tpl_holder.grid(row=0, column=0, columnspan=3, sticky="ew")
        self._fill_templates()

        b = card(self, "글자·색", "제목은 두 줄까지 자동으로 맞춤")
        label(b, 0, "제목")
        ttk.Entry(b, textvariable=v["title"], font=F_INPUT).grid(row=0, column=1, columnspan=2,
                                                                  sticky="ew", pady=4)
        label(b, 1, "부제")
        ttk.Entry(b, textvariable=v["subtitle"], font=F_INPUT).grid(row=1, column=1, columnspan=2,
                                                                     sticky="ew", pady=4)
        label(b, 2, "배지")
        ttk.Entry(b, textvariable=v["badge"], font=F_INPUT).grid(row=2, column=1, columnspan=2,
                                                                  sticky="ew", pady=4)
        row = tk.Frame(b, bg=CARD)
        row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=4)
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
            v["fontkey"].set(keys[0])

        b = card(self, "모델", "기본은 누끼(rembg) — 설치 전에도 프레임·템플릿은 바로")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=2)
        self.l_model = tk.Label(row, text="", bg=CARD, fg=TEXT, font=F_BODY, anchor="w")
        self.l_model.pack(side="left")
        ttk.Button(row, text="모델 선택·설치", command=self.open_models).pack(side="right")
        tk.Checkbutton(b, text="누끼 따기 (인물 배경 지우기 — rembg 설치 필요)", variable=v["cutout"],
                       bg=CARD, fg=TEXT, font=F_BODY, activebackground=CARD, selectcolor="#ffffff",
                       highlightthickness=0, bd=0).grid(row=1, column=0, columnspan=3, sticky="w",
                                                        pady=(6, 0))
        hint(b, 2, "누끼는 [인물 누끼 팝업] 템플릿에서 크게 보입니다. 설치가 안 되어 있으면 사진을 그대로 씁니다.")
        self.refresh_model()

        b = card(self, "저장", "1280x720 · 유튜브 썸네일 규격")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=2)
        tk.Label(row, text="형식", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        ttk.Combobox(row, textvariable=v["format"], values=["PNG", "JPG"], width=6, state="readonly",
                     font=F_BODY).pack(side="left", padx=(6, 16))
        ttk.Button(row, text="💾 썸네일 저장", command=self.save).pack(side="left")
        ttk.Button(row, text="📺 유튜브 썸네일로 지정", command=self.set_for_upload).pack(
            side="left", padx=(8, 0))
        tk.Label(b, textvariable=self.status, bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                 justify="left", wraplength=440).grid(row=1, column=0, columnspan=3, sticky="ew",
                                                      pady=(6, 0))

    def _swatch(self):
        try:
            self.sw.configure(bg="#" + (self.v["accent"].get().strip().lstrip("#") or "FF2B2B"))
        except Exception:
            pass

    def _fill_templates(self):
        for i, t in enumerate(tm.TEMPLATES):
            p = sm.BASE / "썸네일_템플릿" / f"{t['id']}.png"
            try:
                if not p.exists():
                    tm.render(t["id"], None, title="", subtitle="", badge="", out=p,
                              size=(180, 101))
                img = tk.PhotoImage(file=p)
            except Exception:
                continue
            self._tpl_imgs[t["id"]] = img
            cell = tk.Frame(self.tpl_holder, bg=CARD, highlightthickness=2,
                            highlightbackground=(ACCENT if t["id"] == self.v["template"].get() else CARD_LINE))
            cell.grid(row=i // 5, column=i % 5, padx=2, pady=2)
            lb = tk.Label(cell, image=img, bg=CARD, cursor="hand2")
            lb.pack()
            name = tk.Label(cell, text=t["name"], bg=CARD, fg=TEXT, font=(FONT_NAME, 9))
            name.pack()
            for w in (cell, lb, name):
                w.bind("<Button-1>", lambda _e, tid=t["id"], c=cell: self.pick_template(tid, c))

    def pick_template(self, tid, cell):
        self.v["template"].set(tid)
        for c in self.tpl_holder.winfo_children():
            try:
                c.configure(highlightbackground=CARD_LINE)
            except Exception:
                pass
        try:
            cell.configure(highlightbackground=ACCENT)
        except Exception:
            pass
        self.app.schedule_preview()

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
                self.app.q.put(("call", lambda: self.status.set(f"장면을 뽑지 못했습니다: {e}")))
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
                im = tk.PhotoImage(file=c["path"])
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

    # ------------------------------------------------------------ 모델
    def refresh_model(self):
        key = tm.read_model_config()
        st = tm.model_status()
        m = tm.model_by_key(key)
        mark = "설치됨" if st.get(key) else ("설치 안 됨" if key != "none" else "기본")
        self.l_model.configure(text=f"{m['order']}. {m['name']} — {mark}")

    def open_models(self):
        ModelDialog(self, self.app)

    # ------------------------------------------------------------ 미리보기·저장
    def summary(self):
        t = next((x for x in tm.TEMPLATES if x["id"] == self.v["template"].get()), tm.TEMPLATES[0])
        img = "사진" if self.current_image() else "바탕색"
        return f"썸네일 1280x720 · {t['name']} · {img} · 강조 #{self.v['accent'].get()}"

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
        return tm.render(self.v["template"].get(), img, title=self.v["title"].get(),
                         subtitle=self.v["subtitle"].get(), badge=self.v["badge"].get(),
                         accent=self.v["accent"].get(), font_path=self.font_path(),
                         cutout=cut, out=out)

    def render_preview(self, out, size):
        tmp = sm.BASE / "썸네일_미리보기.png"
        self.render_big(tmp)
        from PIL import Image
        with Image.open(tmp) as im:
            im.convert("RGB").resize((max(1, size[0]), max(1, size[1])), Image.LANCZOS).save(out)
        return out

    def save(self):
        frame = self.render_big(sm.BASE / "썸네일_저장.png")
        ext = ".jpg" if self.v["format"].get().upper() == "JPG" else ".png"
        default = sm.완성 / ("썸네일" + ext)
        p = filedialog.asksaveasfilename(title="썸네일 저장", defaultextension=ext,
                                         initialdir=str(sm.완성),
                                         initialfile=default.name,
                                         filetypes=[("PNG", "*.png"), ("JPG", "*.jpg"),
                                                    ("모든 파일", "*.*")])
        if not p:
            return
        from PIL import Image
        with Image.open(frame) as im:
            im.convert("RGB").save(p, quality=92) if p.lower().endswith((".jpg", ".jpeg")) else im.save(p)
        self.status.set(f"저장했습니다: {p}")
        self.app.log(f"  ✔ 썸네일 저장: {p}")
        messagebox.showinfo("썸네일", f"저장했습니다.\n{p}")

    def set_for_upload(self):
        p = sm.BASE / "썸네일.png"
        self.render_big(p)
        self.app.thumb_file = str(p)
        self.app.save_state()
        try:
            self.app.land_panel.refresh_thumb()
        except Exception:
            pass
        self.status.set("유튜브 썸네일로 지정했습니다 — 16:9·9:16 업로드 때 함께 올라갑니다.")
        self.app.log(f"  ✔ 유튜브 썸네일 지정: {p}")


class ModelDialog(tk.Toplevel):
    """로컬 모델 선택 & 설치 — 1 rembg(기본) · 2 SDXL-Turbo · 3 프레임만"""

    def __init__(self, panel, app):
        super().__init__(panel)
        self.panel = panel
        self.app = app
        self.title("로컬 모델 선택·설치")
        self.configure(bg=BG)
        self.geometry("720x620")
        self.resizable(True, True)
        self.choice = tk.StringVar(value=tm.read_model_config())
        self.state_text = tk.StringVar(value="")
        self.build()
        self.refresh()
        self.transient(app.root)

    def build(self):
        top = tk.Frame(self, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        top.pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(top, text="썸네일 모델", bg=CARD, fg=HEAD, font=(FONT_NAME, 16, "bold")).pack(
            side="left", padx=12, pady=10)
        tk.Label(top, text="모두 이 PC 안에서만 동작합니다 (외부 AI API 없음)", bg=CARD, fg=MUTED,
                 font=F_SMALL).pack(side="left", pady=(14, 0))
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12)
        self.rows = {}
        for m in tm.MODELS:
            box = tk.Frame(body, bg=CARD, highlightbackground=CARD_LINE, highlightthickness=1)
            box.pack(fill="x", pady=5)
            row = tk.Frame(box, bg=CARD)
            row.pack(fill="x", padx=10, pady=(8, 2))
            rb = tk.Radiobutton(row, text=f"{m['order']}. {m['name']}", value=m["key"],
                                variable=self.choice, command=self.pick, bg=CARD, fg=TEXT,
                                font=F_BOLD, activebackground=CARD, selectcolor="#ffffff",
                                highlightthickness=0, bd=0)
            rb.pack(side="left")
            tk.Label(row, text=m["size"], bg=CARD, fg=MUTED, font=F_SMALL).pack(side="right")
            tk.Label(box, text=m["desc"], bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                     justify="left", wraplength=640).pack(fill="x", padx=34)
            st = tk.Label(box, text="", bg=CARD, fg=ACCENT, font=F_SMALL, anchor="w")
            st.pack(fill="x", padx=34, pady=(2, 8))
            self.rows[m["key"]] = (box, st, rb)
        foot = tk.Frame(self, bg=BG)
        foot.pack(fill="x", padx=12, pady=8)
        self.b_install = ttk.Button(foot, text="⬇ 모델 설치", command=self.install)
        self.b_install.pack(side="left")
        ttk.Button(foot, text="닫기", command=self.destroy).pack(side="right")
        self.pb = ttk.Progressbar(foot, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=(10, 0))
        self.l_state = tk.Label(self, textvariable=self.state_text, bg=BG, fg=MUTED, font=F_SMALL,
                                anchor="w", justify="left", wraplength=680)
        self.l_state.pack(fill="x", padx=16, pady=(0, 10))

    def refresh(self):
        st = tm.model_status()
        for key, (box, label, rb) in self.rows.items():
            ok = bool(st.get(key))
            if key == "none":
                label.configure(text="✔ 바로 쓸 수 있습니다 (설치 없음)", fg=GO)
            elif ok:
                label.configure(text="✔ 이 PC에 설치되어 있습니다", fg=GO)
            else:
                label.configure(text="○ 아직 설치되지 않았습니다 — [모델 설치]를 누르세요", fg=MUTED)
        self.pick()

    def pick(self):
        key = self.choice.get()
        m = tm.model_by_key(key)
        cmd = tm.install_command(key)
        pkgs = tm.model_by_key(key).get("packages") or []
        self.state_text.set(("설치 명령: pip install " + " ".join(pkgs)) if pkgs
                            else "설치할 것이 없습니다.")
        try:
            self.b_install.configure(state=("disabled" if (not cmd or tm.model_status().get(key)) else "normal"))
        except Exception:
            pass

    def install(self):
        key = self.choice.get()
        m = tm.model_by_key(key)
        if not tm.install_command(key):
            self.state_text.set(f"{m['name']} — 설치할 것이 없습니다.")
            return
        if not messagebox.askyesno("모델 설치",
                                   f"{m['name']} ({m['size']}) 을(를) 이 PC에 받을까요?\n"
                                   "인터넷에서 내려받으며, 잠시 걸립니다.", parent=self):
            return
        self.b_install.configure(state="disabled")
        self.pb.start(12)
        self.state_text.set("설치 중… 창을 닫지 말고 기다려 주세요.")

        def work():
            res = tm.install_model(key, progress=lambda m: self.app.q.put(f"  {m}"))
            def fin():
                self.pb.stop()
                self.refresh()
                if res.get("ok"):
                    self.state_text.set("설치 완료 — 이제 고른 모델로 썸네일을 만들 수 있습니다.")
                else:
                    self.state_text.set("설치하지 못했습니다: " + str(res.get("error") or "")[-300:])
            self.app.q.put(("call", fin))
        threading.Thread(target=work, daemon=True).start()
