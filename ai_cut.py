# -*- coding: utf-8 -*-
"""외부 AI(클로드·제미나이)로 자르기 구간 정하기

API 키 없이 씁니다.
  1) 영상에서 시간이 적힌 '장면표' 그림을 만들고, 부탁 글을 클립보드에 복사
  2) 사용자가 AI 채팅창에 장면표와 부탁 글을 올림
  3) AI 답변을 붙여넣으면 구간 1~4 칸을 채움
numpy 없이 ffmpeg + Pillow 만 씁니다.
"""
import math
import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageFont

import landscape_maker as lm
import shorts_maker as sm

COLS, ROWS = 5, 8
CELL_W, CELL_H, LABEL_H = 320, 180, 30
MAX_SHEETS = 10          # AI 채팅창에 한 번에 올리기 좋은 장수
MIN_STEP = 5             # 가장 촘촘한 간격(초)


def pick_step(total):
    return max(MIN_STEP, int(math.ceil(total / float(COLS * ROWS * MAX_SHEETS))))


def make_sheets(ffmpeg, video, out_dir, total):
    """step 초마다 한 장면씩 뽑아 시각을 적은 장면표(JPG)들을 만듭니다 → (파일 목록, step)"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("장면표_*.jpg"):
        old.unlink()
    step = pick_step(total)
    vf = (f"fps=1/{step}:round=up,"
          f"scale={CELL_W}:{CELL_H}:force_original_aspect_ratio=decrease,"
          f"pad={CELL_W}:{CELL_H}:(ow-iw)/2:(oh-ih)/2")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video), "-an", "-sn",
           "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        font = ImageFont.load_default(size=22)
    except TypeError:                       # 예전 Pillow
        font = ImageFont.load_default()
    files, sheet, count = [], None, 0

    def save():
        if sheet is not None:
            p = out_dir / f"장면표_{len(files) + 1:02d}.jpg"
            sheet.save(p, quality=85)
            files.append(p)

    size = CELL_W * CELL_H * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=sm.NOWIN)
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size or count * step >= total:
                break
            k = count % (COLS * ROWS)
            if k == 0:
                save()
                sheet = Image.new("RGB", (COLS * CELL_W, ROWS * (CELL_H + LABEL_H)), "black")
            x, y = (k % COLS) * CELL_W, (k // COLS) * (CELL_H + LABEL_H)
            ImageDraw.Draw(sheet).text((x + 8, y + 3), lm.fmt_clock(count * step),
                                       fill="yellow", font=font)
            sheet.paste(Image.frombytes("RGB", (CELL_W, CELL_H), buf), (x, y + LABEL_H))
            count += 1
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    save()
    if not files:
        raise RuntimeError("영상에서 장면을 읽지 못했습니다.")
    return files, step


def build_prompt(total, step, want):
    return (
        f"첨부한 그림은 길이 {lm.fmt_clock(total)} 영상에서 {step}초마다 뽑은 장면표야. "
        "각 장면 위의 노란 숫자가 그 장면의 시각이고, 왼쪽에서 오른쪽, 위에서 아래 순서야.\n\n"
        f"찾을 구간: {want}\n\n"
        "답은 설명 없이 한 줄에 한 구간씩, 아래 형식으로만 적어 줘.\n"
        "시작-끝 제목\n"
        "예) 02:15-04:00 첫 번째 리포트"
    )


_T = r"\d{1,2}(?::\d{2}){1,2}(?:\.\d+)?"
_LINE = re.compile(rf"({_T})\s*(?:-|~|–|—|〜|～|부터)\s*({_T})(.*)")


def parse_reply(text, total=None):
    """AI 답변에서 '시작-끝 제목' 줄만 골라냄 → [(시작초, 끝초, 제목)]"""
    out = []
    for line in str(text or "").splitlines():
        m = _LINE.search(line.replace("*", "").replace("`", ""))
        if not m:
            continue
        a, b = sm.parse_time(m.group(1)), sm.parse_time(m.group(2))
        if total:
            b = min(b, total)
        if b <= a:
            continue
        title = m.group(3).strip(" \t|:-–—]),.\"'")
        out.append((a, b, title))
    return out


def apply_segments(panel, segs):
    """구간 1~4 칸 채우기"""
    panel.stop_play()
    panel._writing_time = True
    try:
        for i in range(1, lm.SEGMENTS + 1):
            seg = segs[i - 1] if i <= len(segs) else None
            panel.v[f"s{i}_on"].set(seg is not None)
            panel.v[f"s{i}_start"].set(lm.fmt_clock(seg[0]) if seg else "")
            panel.v[f"s{i}_end"].set(lm.fmt_clock(seg[1]) if seg else "")
            if f"s{i}_len" in panel.v and not seg:
                panel.v[f"s{i}_len"].set("")
        panel.pv_row.set(1)
    finally:
        panel._writing_time = False
    for i in range(1, min(len(segs), lm.SEGMENTS) + 1):
        panel._update_len_from_range(i)
    panel._update_seg_labels()
    if segs:
        panel.set_basis(1, "시작")


def _open_folder(path):
    try:
        if os.name == "nt":
            os.startfile(str(path))                       # noqa
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
    except Exception:
        pass


def open_dialog(panel):
    video = panel.video_path()
    if video is None:
        messagebox.showwarning("AI로 구간 정하기", "먼저 원본 영상을 고르세요.")
        return
    total = panel.video_total()
    if not panel.app.ffmpeg or not total:
        messagebox.showwarning("AI로 구간 정하기", "ffmpeg 가 없거나 영상 길이를 읽지 못했습니다.")
        return

    win = tk.Toplevel(panel)
    win.title("AI(클로드·제미나이)로 구간 정하기")
    win.columnconfigure(0, weight=1)
    pad = dict(padx=12, pady=(8, 0), sticky="ew")

    tk.Label(win, text="① 어떤 부분을 잘라야 하는지 적고 장면표를 만드세요",
             anchor="w").grid(row=0, column=0, **pad)
    want = tk.Text(win, height=3, width=70, wrap="word")
    want.insert("1.0", "앵커가 스튜디오에서 말하는 장면은 빼고, 1분 이상인 리포트 구간")
    want.grid(row=1, column=0, **pad)
    status = tk.StringVar(value="")

    def done(files, step, request):
        win.clipboard_clear()
        win.clipboard_append(build_prompt(total, step, request))
        status.set(f"장면표 {len(files)}장 완성 · 부탁 글을 복사했습니다.\n"
                   "AI 채팅창에 열린 폴더의 그림을 모두 올리고 Ctrl+V 로 붙여넣으세요.")
        btn.configure(state="normal")
        _open_folder(files[0].parent)

    def failed(e):
        status.set(f"만들지 못했습니다: {e}")
        btn.configure(state="normal")

    def make():
        request = want.get("1.0", "end").strip()
        btn.configure(state="disabled")
        status.set("장면표를 만드는 중… 긴 영상은 몇 분 걸릴 수 있습니다.")
        out_dir = sm.BASE / "AI장면표"
        result = {}

        def work():
            try:
                result["ok"] = make_sheets(panel.app.ffmpeg, video, out_dir, total)
            except Exception as e:
                result["err"] = e

        thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def wait():                          # 화면 갱신은 Tk 쪽에서만
            if not win.winfo_exists():
                return
            if thread.is_alive():
                win.after(200, wait)
            elif "ok" in result:
                done(*result["ok"], request)
            else:
                failed(result.get("err"))

        wait()

    btn = ttk.Button(win, text="장면표 만들고 부탁 글 복사", command=make)
    btn.grid(row=2, column=0, **pad)
    tk.Label(win, textvariable=status, anchor="w", justify="left").grid(row=3, column=0, **pad)

    tk.Label(win, text="② AI 답변을 여기에 붙여넣으세요 (예: 02:15-04:00 제목)",
             anchor="w").grid(row=4, column=0, **pad)
    reply = tk.Text(win, height=10, width=70, wrap="word")
    reply.grid(row=5, column=0, **pad)

    def apply():
        segs = parse_reply(reply.get("1.0", "end"), total)
        if not segs:
            messagebox.showwarning("AI로 구간 정하기", "'02:15-04:00' 모양의 구간을 찾지 못했습니다.",
                                   parent=win)
            return
        apply_segments(panel, segs)
        for n, (a, b, title) in enumerate(segs, 1):
            panel.app.log(f"  · AI 구간 {n}: {lm.fmt_clock(a)} ~ {lm.fmt_clock(b)} {title}")
        if len(segs) > lm.SEGMENTS:
            messagebox.showinfo(
                "AI로 구간 정하기",
                f"구간 {len(segs)}개 중 앞의 {lm.SEGMENTS}개만 넣었습니다.\n"
                "제작한 뒤 넣은 줄을 지우고 다시 [구간 칸에 넣기]를 누르세요.", parent=win)
        else:
            win.destroy()

    ttk.Button(win, text="구간 칸에 넣기", command=apply).grid(row=6, column=0, padx=12,
                                                          pady=10, sticky="ew")
    return win
