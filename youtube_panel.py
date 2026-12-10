# -*- coding: utf-8 -*-
"""유튜브 연결 탭 — 계정 연결 · 업로드 기본 설정 · 완성 영상 발행 (v1.4.1)

예전에는 쇼츠 탭(자동 업로드 줄)과 가로영상 탭(유튜브 카드)에 흩어져 있던
유튜브 관련 설정을 한 탭에 모았습니다. 값은 앱(App)의 변수를 그대로 빌려 쓰므로
어느 탭에서 바꾸든 같은 값이 됩니다.
"""
import threading
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import shorts_maker as sm
import landscape_maker as lm
import youtube_uploader as yu
import ui_widgets as uw
from mode_ui import (CARD, CARD_LINE, CARD_HEAD, BG, LINE, TEXT, MUTED, HEAD, ACCENT,
                     FONT_NAME, F_BODY, F_BOLD, F_HEAD, F_SMALL, F_INPUT, PRIVACY_LABELS,
                     card, label, hint, _flow)


class YouTubePanel(tk.Frame):
    """📺 유튜브 연결 — 연결 상태·업로드 기본값·완성 목록"""

    def __init__(self, master, app, state=None):
        super().__init__(master, bg=BG)
        self.app = app
        self._state = dict(state or {})
        self._build()

    # ------------------------------------------------------------ 화면
    def _build(self):
        app = self.app
        b = card(self, "유튜브 계정 연결", "처음 한 번만")
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
        tk.Label(row, text="연결 상태", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        self.l_yt_badge = tk.Label(row, textvariable=app.v_yt_badge, bg="#eef1f6", fg=MUTED,
                                   font=(FONT_NAME, 11, "bold"), padx=10, pady=4)
        self.l_yt_badge.pack(side="left", padx=(10, 0))
        app.l_yt_badge = self.l_yt_badge
        # v1.4.9 — 단추가 다섯 개라 좁은 창에서는 마지막 단추가 잘렸습니다.
        #   FlowRow 로 놓아 폭이 모자라면 아래 줄로 내려가게 합니다(단추는 늘 다 보임).
        row2 = _flow(b, gap=8)
        row2.grid(row=1, column=0, columnspan=4, sticky="ew")
        row2.add(ttk.Button(row2, text="유튜브 연결", command=app.youtube_connect))
        row2.add(ttk.Button(row2, text="📁 인증키 찾기", command=app.pick_youtube_key))
        row2.add(ttk.Button(row2, text="인증키 발급 방법", command=app.youtube_help))
        row2.add(ttk.Button(row2, text="라이브러리 설치", command=app.install_youtube_libs))
        row2.add(ttk.Button(row2, text="연결 상태 새로고침", command=app.refresh_youtube))
        # v1.4.9 — 지금 쓰는 인증키 파일이 어디에 있는지 한 줄로 보여 줍니다
        self.l_key_path = tk.Label(b, text=self._key_line(), bg=CARD, fg=MUTED,
                                   font=F_SMALL, anchor="w", justify="left", wraplength=620)
        self.l_key_path.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        self.l_yt_note = tk.Label(b, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                  justify="left", wraplength=520)
        self.l_yt_note.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        self.refresh_note()

        # ---------------- 업로드 기본 설정
        b = card(self, "업로드 기본 설정", "모든 제작에 적용")
        self.ub_paint = []
        row = tk.Frame(b, bg=CARD)
        row.grid(row=0, column=0, columnspan=6, sticky="ew")
        self.chk_upload = uw.BigCheck(row, text="📺 제작 완료 후 유튜브 자동 업로드",
                                      variable=app.v_yt, command=self.on_toggle,
                                      bg=CARD, fg=TEXT, font=(FONT_NAME, 12, "bold"))
        self.chk_upload.pack(side="left")
        app.chk_upload = self.chk_upload
        self.l_ub_state = tk.Label(row, textvariable=app.v_yt_state, bg="#65717f", fg="#ffffff",
                                   font=(FONT_NAME, 10, "bold"), padx=9, pady=3)
        self.l_ub_state.pack(side="left", padx=(12, 0))
        app.l_ub_state = self.l_ub_state
        self.ub_outer = self
        self.ub_paint = [self.chk_upload]

        # v2.1.1 — FlowRow로: 좁은 창에서는 [수익 창출]이 아래 줄로 내려가 잘리지 않습니다.
        row = _flow(b, gap=8)
        row.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(9, 0))
        row.add(tk.Label(row, text="공개 상태", bg=CARD, fg=TEXT, font=F_BOLD))
        self.cb_privacy = ttk.Combobox(row, textvariable=app.v_privacy, width=16,
                                       state="readonly", font=F_BODY,
                                       values=list(PRIVACY_LABELS.values()))
        row.add(self.cb_privacy)
        app.cb_privacy = self.cb_privacy
        self.chk_shorts = uw.BigCheck(row, text="#Shorts 태그 자동 추가", variable=app.v_hashtag,
                                      bg=CARD, fg=TEXT, font=F_BODY)
        row.add(self.chk_shorts)
        # v2.1.1 — 수익 창출 (기본 켜짐 · API로는 올릴 때 켤 수 없어 스튜디오에서 켭니다)
        self.chk_monetize = uw.BigCheck(row, text="수익 창출", variable=app.v_monetize,
                                        bg=CARD, fg=TEXT, font=F_BODY)
        row.add(self.chk_monetize)
        tk.Label(b, text="수익 창출은 유튜브 API로 올릴 때 켤 수 없어서, 체크만 해 두고 올린 뒤 스튜디오에서 켜야 합니다.",
                 bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                 wraplength=520).grid(row=2, column=0, columnspan=6, sticky="ew", pady=(6, 0))

        row = tk.Frame(b, bg=CARD)
        row.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(8, 0))
        tk.Label(row, text="설명", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left", anchor="n",
                                                                      pady=(6, 0))
        self.txt_desc = tk.Text(row, height=3, font=F_INPUT, wrap="word", relief="solid", bd=1,
                                bg="#ffffff", fg=TEXT, insertbackground=TEXT, padx=8, pady=5,
                                highlightthickness=1, highlightbackground=LINE)
        self.txt_desc.pack(side="left", fill="x", expand=True, padx=(8, 0))
        app.txt_desc = self.txt_desc
        desc = self._state.get("desc") or getattr(app, "yt_desc", "")
        if desc:
            self.txt_desc.insert("1.0", desc)
        tk.Label(b, text="설명은 여러 줄 가능 · 비우면 영상 제목만 올라갑니다", bg=CARD, fg=MUTED,
                 font=F_SMALL, anchor="w").grid(row=4, column=0, columnspan=6, sticky="ew",
                                                pady=(3, 0))

        row = tk.Frame(b, bg=CARD)
        row.grid(row=5, column=0, columnspan=6, sticky="ew", pady=(8, 0))
        tk.Label(row, text="태그", bg=CARD, fg=TEXT, font=F_BOLD).pack(side="left")
        self.e_tags = ttk.Entry(row, textvariable=app.v_tags, font=F_INPUT)
        self.e_tags.pack(side="left", fill="x", expand=True, padx=(8, 8))
        app.e_tags = self.e_tags
        ttk.Button(row, text="설정.ini에 저장",
                   command=app.save_yt_defaults).pack(side="left")

        # ---------------- 16:9 도 같이 올리기
        b = card(self, "가로영상(16:9) 업로드", "선택")
        self.chk_land = uw.BigCheck(
            b, text="16:9 제작이 끝나도 유튜브에 올리기", variable=app.v_land_yt,
            command=self.on_land_toggle, bg=CARD, fg=TEXT, font=F_BODY)
        self.chk_land.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        self.l_land_note = tk.Label(
            b, text="가로영상편집 탭의 구간별 제목·썸네일이 그대로 올라갑니다.", bg=CARD, fg=MUTED,
            font=F_SMALL, anchor="w", justify="left", wraplength=520)
        self.l_land_note.grid(row=1, column=0, columnspan=4, sticky="ew")
        self.refresh_note()

        # ---------------- 검토 필요 구간 (v1.5.0)
        # Auto 모드에서 신뢰도가 낮아 업로드하지 않은 구간입니다. 사람이 한 번 보고
        # [확인 후 업로드] 또는 [제외]로 처리합니다.
        b = card(self, "검토 필요 구간", "신뢰도가 낮아 자동 업로드에서 뺀 구간")
        self.rev_host = tk.Frame(b, bg=CARD)
        self.rev_host.grid(row=0, column=0, columnspan=4, sticky="ew")
        self.l_rev_note = tk.Label(b, text="", bg=CARD, fg=MUTED, font=F_SMALL, anchor="w",
                                   justify="left", wraplength=520)
        self.l_rev_note.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        row = _flow(b, gap=8)
        row.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        row.add(ttk.Button(row, text="목록 새로고침", command=self.refresh_review))
        row.add(ttk.Button(row, text="보류 폴더 열기", command=self.open_review_folder))
        self.refresh_review()

    # ------------------------------------------------------------ 검토 필요 (v1.5.0)
    def _set_rev_note(self, text):
        try:
            self.l_rev_note.configure(text=str(text or ""))
        except Exception:
            pass

    def refresh_review(self):
        """검토 필요 목록을 다시 그리기 — 프로그램 폴더의 검토필요.json"""
        host = getattr(self, "rev_host", None)
        if host is None:
            return
        for w in host.winfo_children():
            w.destroy()
        try:
            items = lm.load_review()
        except Exception:
            items = []
        if not items:
            tk.Label(host, text="없음 — Auto 모드에서 신뢰도가 낮은 구간이 생기면 여기에 쌓입니다.",
                     bg=CARD, fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                     wraplength=520).pack(fill="x", pady=2)
            self._set_rev_note("")
            return
        self._set_rev_note(f"{len(items)}개 — 완성 폴더의 파일을 확인한 뒤 올리거나 제외하세요.")
        for it in list(items)[-8:][::-1]:
            try:
                head = (f"구간 {it.get('no')} · {lm.fmt_clock(it.get('start') or 0)} ~ "
                        f"{lm.fmt_clock(it.get('end') or 0)}")
            except Exception:
                head = f"구간 {it.get('no')}"
            box = tk.Frame(host, bg="#fbfcfe", highlightbackground=CARD_LINE,
                           highlightthickness=1)
            box.pack(fill="x", pady=3)
            tk.Label(box, text=head + ("  · " + str(it.get("제목") or "") if it.get("제목") else ""),
                     bg="#fbfcfe", fg=HEAD, font=F_BOLD, anchor="w", justify="left",
                     wraplength=520).pack(fill="x", padx=10, pady=(7, 1))
            why = " · ".join(it.get("이유") or []) or "신뢰도가 낮습니다"
            tk.Label(box, text=why, bg="#fbfcfe", fg="#b45309", font=F_SMALL, anchor="w",
                     justify="left", wraplength=520).pack(fill="x", padx=10)
            path = Path(str(it.get("파일") or ""))
            exists = bool(str(it.get("파일") or "")) and path.is_file()
            tk.Label(box, text=("파일: " + path.name if exists
                                else "파일 없음 — 완성 폴더에서 지워졌거나 옮겨졌습니다"),
                     bg="#fbfcfe", fg=MUTED, font=F_SMALL, anchor="w", justify="left",
                     wraplength=520).pack(fill="x", padx=10, pady=(0, 2))
            row = _flow(box, gap=8)
            row.pack(fill="x", padx=10, pady=(0, 7))
            b_up = ttk.Button(row, text="확인 후 업로드",
                             command=lambda it=it: self.upload_review(it))
            if not exists:
                b_up.configure(state="disabled")
            row.add(b_up)
            row.add(ttk.Button(row, text="제외",
                               command=lambda it=it: self.drop_review_item(it)))
            if exists:
                row.add(ttk.Button(row, text="파일 열기",
                                   command=lambda it=it: self.open_review_file(it)))

    def upload_review(self, item):
        """검토한 구간 하나를 유튜브에 올리기 (v1.5.0)"""
        path = Path(str(item.get("파일") or ""))
        if not path.is_file():
            messagebox.showwarning("확인 후 업로드",
                                   "올릴 파일이 없습니다 — 완성 폴더를 확인해 주세요.", parent=self)
            return
        title = str(item.get("제목") or path.stem)
        thumb = str(item.get("썸네일") or "")
        S = self.app.settings()
        self.app.log(f"  ▶ 검토 후 업로드: {path.name} — {title}")

        def work():
            try:
                res = yu.upload_video(
                    str(path), title=title, description=S.get("유튜브설명", ""),
                    tags=S.get("유튜브태그", ""), privacy=S.get("유튜브공개", "private"),
                    category=str(S.get("유튜브카테고리") or "22"), add_shorts=False,
                    thumbnail=(thumb if (thumb and Path(thumb).is_file()) else None),
                    base=sm.BASE)
            except Exception as e:
                res = {"ok": False, "error": str(e)}
            self.app.q.put(("call", lambda r=res: self._review_uploaded(item, r)))

        threading.Thread(target=work, daemon=True).start()

    def _review_uploaded(self, item, res):
        if res.get("ok"):
            try:
                lm.drop_review([item.get("id")])
            except Exception:
                pass
            self.app.log(f"  ✔ 검토 후 업로드 완료: {res.get('url') or ''}")
            self.app.log_monetize_note(res.get("url") or "")
            self.refresh_review()
            self._set_rev_note("올렸습니다 — 목록에서 뺐습니다.")
        else:
            self.app.log(f"  ✖ 검토 후 업로드 실패: {res.get('error')}")
            self._set_rev_note(f"업로드하지 못했습니다: {res.get('error')}")

    def drop_review_item(self, item):
        """검토 목록에서 빼기 — 이 구간은 올리지 않습니다"""
        if not messagebox.askyesno("제외", "이 구간을 목록에서 뺄까요? (영상 파일은 지우지 않습니다)",
                                   parent=self):
            return
        try:
            lm.drop_review([item.get("id")])
        except Exception as e:
            self.app.log(f"  ※ 검토 목록에서 빼지 못했습니다: {e}")
            return
        self.app.log(f"  · 검토 목록에서 제외: 구간 {item.get('no')} "
                     f"{Path(str(item.get('파일') or '')).name}")
        self.refresh_review()

    def open_review_file(self, item):
        p = Path(str(item.get("파일") or ""))
        if p.is_file():
            try:
                sm.open_target(p)
            except Exception:
                pass

    def open_review_folder(self):
        p = Path(str(lm.review_path()))
        try:
            sm.open_target(p.parent)
        except Exception:
            pass

    def _key_line(self):
        """인증키 파일 위치 한 줄 (없으면 넣는 방법 안내)"""
        try:
            found = yu.find_client(sm.BASE)
        except Exception:
            found = None
        if found:
            return f"인증키: {found}"
        return "인증키: 아직 없습니다 — [📁 인증키 찾기]로 받아 둔 JSON 파일을 고르세요."

    def refresh_key_line(self):
        try:
            self.l_key_path.configure(text=self._key_line())
        except Exception:
            pass

    # ------------------------------------------------------------ 값
    def desc_text(self):
        try:
            return self.txt_desc.get("1.0", "end").strip()
        except Exception:
            return ""

    def state(self):
        return {"desc": self.desc_text()}

    def on_toggle(self):
        self.app.on_upload_toggle()
        self.refresh_note()

    def on_land_toggle(self):
        try:
            self.app._mode_state.setdefault("land", {})["yt"] = bool(self.app.v_land_yt.get())
        except Exception:
            pass
        try:
            if self.app.land_panel is not None:
                self.app.land_panel.v["yt"].set(bool(self.app.v_land_yt.get()))
        except Exception:
            pass
        self.app.save_state()
        self.refresh_note()

    def refresh_note(self):
        self.refresh_key_line()
        try:
            on = bool(self.app.v_yt.get())
            self.l_ub_state.configure(bg=("#c62828" if on else "#65717f"))
        except Exception:
            pass
        try:
            st = getattr(self.app, "yt_state", {}) or {}
            state = str(st.get("state") or "")
            if state == "연결됨":
                note = "연결됨 — 이제 자동 업로드를 켤 수 있습니다."
            elif state:
                note = f"지금은 올릴 수 없습니다 ({state}) — [유튜브 연결] 을 눌러 확인하세요."
            else:
                note = ("[유튜브 연결] 을 누르면 브라우저에서 구글 로그인·허용을 한 번 합니다 "
                        "(유튜브_인증키.json 필요).")
            self.l_yt_note.configure(text=note)
        except Exception:
            pass
