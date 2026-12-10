# -*- coding: utf-8 -*-
"""스튜디오(앵커) 화면 감지 — 기사 구간의 시작·끝 경계를 화면으로 보정합니다 (v1.5.6)

뉴스는 리포트가 끝나면 늘 **스튜디오 앵커 화면**으로 돌아옵니다.
  · 리포트 끝: "… ○○ 뉴스 ○○○입니다" 뒤 **스튜디오 화면으로 바뀌는 첫 순간 '직전'** 에 자르고,
  · 다음 리포트 시작: 앵커가 다음 기사를 소개하는 **스튜디오 화면이 시작되는 순간**부터.

그래서 말(음성 인식)로 잡은 시작·끝을, 화면에서 스튜디오가 시작/끝나는 순간에 맞춰 줍니다.

무엇으로 알아보나 (외부 모델 없이 — numpy·Pillow 만)
  · **사람이 화면 높이의 큰 비중(기본 50% 이상)** 을 차지한다 (상반신 전경 덩어리)
  · 그 사람이 **좌측이나 중앙**에 있다 (오른쪽 끝 그래픽·로고는 사람으로 보지 않음)
  · **얼굴·손(피부톤)** 이 그 안에 있다
  · **배경이 고정** 되어 있다 (앞뒤 프레임의 변화가 적다) · 배경색이 고르다 (스튜디오 배경)

한계: 인터뷰 클로즈업처럼 사람이 크게 잡힌 리포트 화면도 스튜디오로 볼 수 있습니다.
      그래서 보정한 구간은 진행 기록에 '무엇을 얼마나 옮겼는지' 남기고, 화면에서 끌 수 있게 했습니다.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

W, H = 320, 180                 # 분석용 크기 (16:9 고정)
MIN_SHARE = 0.50                # 사람이 차지해야 하는 '화면 높이' 비중 (기본 50%)
SKIN_MIN = 0.006                # 사람 상자 안 피부톤 비중 하한
STATIC_MIN = 0.55               # 배경 고정 정도 하한 (1 = 앞 프레임과 똑같음)
UNIFORM_MIN = 0.30              # 배경색이 고른 정도 하한 (스튜디오 배경)
NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


# ------------------------------------------------------------------ 프레임
def _np():
    import numpy as np
    return np


def load_rgb(path):
    """그림 파일 → (H,W,3) uint8 numpy (분석용 크기로 줄여서)"""
    np = _np()
    from PIL import Image
    im = Image.open(path)
    im = im.convert("RGB").resize((W, H))
    return np.asarray(im, dtype=np.uint8)


def grab_frames(ffmpeg, video, t0, t1, fps=2.0, size=(W, H), timeout=None):
    """영상의 [t0, t1] 구간을 초당 fps 장으로 뽑아 [(시각, (H,W,3) uint8)] 로 (v1.5.6)

    ffmpeg 한 번으로 rawvideo 를 받아 메모리에서 바로 씁니다 (파일 수십 장을 만들지 않음).
    """
    np = _np()
    t0 = max(0.0, float(t0))
    dur = max(0.0, float(t1) - t0)
    if dur <= 0.02:
        dur = 0.02
    w, h = int(size[0]), int(size[1])
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
           "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
           "-an", "-vf", f"fps={float(fps):g},scale={w}:{h}",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, creationflags=NOWIN, timeout=timeout)
    except Exception:
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    raw = np.frombuffer(r.stdout, dtype=np.uint8)
    n = raw.size // (w * h * 3)
    out = []
    for i in range(n):
        img = raw[i * w * h * 3:(i + 1) * w * h * 3].reshape(h, w, 3)
        out.append((t0 + i / float(fps), img))
    return out


# ------------------------------------------------------------------ 한 장 분석
def skin_mask(rgb):
    """피부톤 마스크 — R·G·B 규칙 (조명이 달라도 얼굴·손을 잡습니다)"""
    np = _np()
    a = rgb.astype(np.int16)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    mask = ((r > 95) & (g > 40) & (b > 20) & ((mx - mn) > 15)
            & (abs(r - g) > 15) & (r > g) & (r > b))
    # 어두운 조명 — YCbCr 규칙도 함께
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    mask2 = ((y > 40) & (cb >= 77) & (cb <= 135) & (cr >= 133) & (cr <= 180)
             & (r > g) & (r >= b - 10))
    return mask | mask2


def _background(rgb):
    """화면 가장자리(위·양옆 띠)에서 배경색을 뽑음 — 스튜디오 배경은 대체로 고르다"""
    np = _np()
    top = rgb[: max(2, int(H * 0.10)), :, :].reshape(-1, 3)
    left = rgb[:, : max(2, int(W * 0.06)), :].reshape(-1, 3)
    right = rgb[:, int(W * 0.94):, :].reshape(-1, 3)
    edge = np.concatenate([top, left, right], axis=0)
    return np.median(edge, axis=0)


def _runs(flags):
    """True 가 이어지는 (시작, 끝) 목록 — 끝 포함"""
    out, start = [], None
    for i, f in enumerate(flags):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(flags) - 1))
    return out


def analyze_frame(rgb, prev=None, min_share=MIN_SHARE):
    """한 장면이 '스튜디오(앵커)' 인지 — 점수와 근거를 함께 돌려줍니다 (v1.5.6)

    돌려주는 값: {'studio', 'share'(사람 높이 비중), 'width'(사람 폭 비중),
                 'region'('left'/'center'/'right'), 'skin', 'static', 'uniform', 'score'}
    """
    np = _np()
    bg = _background(rgb)
    dist = np.abs(rgb.astype(np.int16) - bg.reshape(1, 1, 3).astype(np.int16)).sum(axis=2)
    skin = skin_mask(rgb)
    fg = (dist > 28) | skin                          # 배경과 다른 곳 = 사람·그래픽
    # 색이 배경과 비슷해도(어두운 정장 등) 결·윤곽이 있으면 사람으로 봅니다
    gray = (rgb.astype(np.int16) * np.array([299, 587, 114], np.int16)).sum(axis=2) // 1000
    edge = np.zeros(gray.shape, dtype=bool)
    edge[:, 1:] |= np.abs(np.diff(gray, axis=1)) > 16
    edge[1:, :] |= np.abs(np.diff(gray, axis=0)) > 16
    fg = fg | edge
    # 배경색이 고른 정도 — 가장자리에서 뽑은 배경색과 가까운 픽셀의 비중
    uniform = float((dist <= 60).mean())
    cols = fg.sum(axis=0)
    col_on = cols > (H * 0.18)
    share, width, region = 0.0, 0.0, "center"
    box_skin = 0.0
    best = None
    for a, b in _runs(col_on):
        width_f = (b - a + 1) / float(W)
        if width_f < 0.10:                            # 너무 가는 세로선은 사람이 아님
            continue
        band = fg[:, a:b + 1]
        rows = band.sum(axis=1) > max(2, int((b - a + 1) * 0.18))
        rr = _runs(rows)
        if not rr:
            continue
        r0 = min(x[0] for x in rr)
        r1 = max(x[1] for x in rr)
        h_f = (r1 - r0 + 1) / float(H)
        area = float(band.sum()) / float(band.size)
        cand = (h_f, width_f, a, b, r0, r1, area)
        if best is None or (cand[0] * 0.7 + cand[6] * 0.3) > (best[0] * 0.7 + best[6] * 0.3):
            best = cand
    if best is not None:
        share, width, a, b, r0, r1, area = best
        mid = ((a + b) / 2.0) / float(W)
        region = "left" if mid < 0.45 else ("center" if mid < 0.72 else "right")
        box = skin[r0:r1 + 1, a:b + 1]
        box_skin = float(box.mean()) if box.size else 0.0
    static = 1.0
    if prev is not None:
        diff = np.abs(rgb.astype(np.int16) - prev.astype(np.int16)).sum(axis=2)
        static = 1.0 - float((diff > 70).mean())
    score = (0.40 * min(1.0, share / max(0.05, float(min_share)))
             + 0.20 * (1.0 if region in ("left", "center") else 0.0)
             + 0.15 * min(1.0, box_skin / 0.03)
             + 0.15 * max(0.0, (static - 0.4) / 0.6)
             + 0.10 * min(1.0, uniform / 0.6))
    studio = (share >= float(min_share) and region in ("left", "center")
              and box_skin >= SKIN_MIN and static >= STATIC_MIN and uniform >= UNIFORM_MIN)
    return {"studio": bool(studio), "share": round(float(share), 3),
            "width": round(float(width), 3), "region": region,
            "skin": round(float(box_skin), 4), "static": round(float(static), 3),
            "uniform": round(float(uniform), 3), "score": round(float(score), 3)}


def detect(ffmpeg, video, t0, t1, fps=2.0, min_share=MIN_SHARE, timeout=None):
    """구간을 초당 fps 장으로 보며 [(시각, 분석결과)] (v1.5.6)"""
    frames = grab_frames(ffmpeg, video, t0, t1, fps=fps, timeout=timeout)
    out = []
    prev = None
    for t, rgb in frames:
        out.append((t, analyze_frame(rgb, prev, min_share=min_share)))
        prev = rgb
    return out


def studio_flags(rows):
    """[(시각, 분석결과)] → [(시각, 스튜디오인가)]"""
    return [(t, bool(r.get("studio"))) for t, r in rows]


def runs(flags):
    """[(시각, True/False)] → [{'studio':bool, 'start':, 'end':}] — 같은 값이 이어지는 구간"""
    out = []
    for t, f in flags:
        if out and out[-1]["studio"] == bool(f):
            out[-1]["end"] = t
        else:
            out.append({"studio": bool(f), "start": t, "end": t})
    return out


# ------------------------------------------------------------------ 경계 찾기
def _refine(ffmpeg, video, t, want_studio, window=1.6, fps=25.0, min_share=MIN_SHARE):
    """t 둘레를 촘촘히(1/fps 초) 보며 '스튜디오가 시작(want_studio) 되는 첫 순간' (v1.5.6)"""
    rows = detect(ffmpeg, video, max(0.0, t - window), t + window, fps=fps,
                  min_share=min_share, timeout=120)
    if len(rows) < 2:
        return None
    for i in range(1, len(rows)):
        cur, prev = rows[i][1]["studio"], rows[i - 1][1]["studio"]
        if want_studio and cur and not prev:
            return rows[i][0]
        if (not want_studio) and prev and not cur:     # 스튜디오가 끝나는 첫 순간
            return rows[i][0]
    return None


def boundary(ffmpeg, video, t, kind="studio_start", window=4.0, coarse_fps=4.0,
             min_share=MIN_SHARE):
    """t 근처에서 스튜디오 화면이 시작/끝나는 시각 (없으면 None) (v1.5.6)"""
    want = (kind == "studio_start")
    rows = detect(ffmpeg, video, max(0.0, t - window), t + window, fps=coarse_fps,
                  min_share=min_share, timeout=180)
    if len(rows) < 2:
        return None
    hit = None
    for i in range(1, len(rows)):
        cur, prev = rows[i][1]["studio"], rows[i - 1][1]["studio"]
        if want and cur and not prev:
            hit = rows[i][0]
            break
        if (not want) and prev and not cur:
            hit = rows[i][0]
            break
    if hit is None:
        return None
    fine = _refine(ffmpeg, video, hit, want, window=max(0.6, 1.5 / max(1.0, coarse_fps)),
                   fps=25.0, min_share=min_share)
    return fine if fine is not None else hit


def _studio_runs_near(ffmpeg, video, lo, hi, fps=4.0, min_share=MIN_SHARE):
    """[lo, hi] 를 훑어 '스튜디오인가' 가 이어지는 구간 목록 (0.25초 간격)"""
    rows = detect(ffmpeg, video, max(0.0, lo), max(0.0, hi), fps=fps, min_share=min_share)
    return runs(studio_flags(rows)) if rows else []


def refine_segments(found, ffmpeg, video, total=None, min_share=MIN_SHARE,
                    include_start=True, end_window=10.0, start_window=12.0,
                    min_len=5.0, progress=None, should_stop=None, bounds=None):
    """찾은 구간의 시작·끝을 스튜디오 화면 경계에 맞춥니다 (v1.5.6)

    끝  : 기사 마지막 문장 뒤 **스튜디오가 시작되는 순간 직전**으로 당깁니다
          (앵커 얼굴·다음 기사 소개가 꼬리에 붙지 않게)
    시작: 바로 앞에 스튜디오 화면(앵커 소개)이 있으면 **그 화면이 시작되는 순간**으로 당깁니다
          (`include_start=False` 면 스튜디오가 끝나고 리포트가 시작되는 순간으로)

    v1.5.7 — 보정 결과가 **앞 구간 끝·뒤 구간 시작을 절대 침범하지 않습니다**.
      (경계를 넘으면 그 보정은 버립니다) 마지막에 tidy_found 로 한 번 더 다듬습니다.

    돌려주는 값: (found, [사람이 읽을 설명 줄])
    """
    lines = []
    if not found or not ffmpeg:
        return found or [], lines
    # 시간 순서로 보며 경계를 넘겨받습니다 — bounds 를 직접 주면 그 값을 먼저 씁니다
    order = sorted([f for f in found if f.get("찾음")],
                   key=lambda x: float(x.get("start") or 0.0))
    limits = dict(bounds or {})
    prev_end = 0.0
    for i, f in enumerate(order):
        if id(f) in limits:
            lo, hi = limits[id(f)]
        else:
            lo = prev_end
            hi = (float(order[i + 1].get("start") or 0.0) if i + 1 < len(order) else None)
        f["_경계앞"], f["_경계뒤"] = lo, hi
    for f in found:
        if should_stop and should_stop():
            break
        if not f.get("찾음"):
            continue
        try:
            a = float(f["start"])
            b = float(f["end"])
        except (KeyError, TypeError, ValueError):
            continue
        prev_end = float(f.get("_경계앞") or 0.0)
        nxt = f.get("_경계뒤")
        nxt = None if nxt is None else float(nxt)
        moved = []
        floor_len = max(float(min_len), min(8.0, max(0.0, (b - a)) * 0.5))
        lo = max(0.0, a - start_window - 1.0)
        hi = (min(float(total), b + end_window) if total else b + end_window)
        run_list = []
        try:
            run_list = _studio_runs_near(ffmpeg, video, lo, hi, min_share=min_share)
        except Exception:
            run_list = []
        # ── 끝: 기사 끝 뒤(또는 끝이 이미 스튜디오 안이면 그 앞) 스튜디오가 시작되는 순간 직전
        try:
            cand = None
            for r in run_list:
                if not r.get("studio"):
                    continue
                if r["start"] - 0.25 <= b <= r["end"] + 0.35:      # 끝이 이미 스튜디오 안
                    cand = r
                    break
                if b < r["start"] <= b + end_window:               # 뒤에 스튜디오가 옴
                    cand = r
                    break
            if cand is not None:
                st = _refine(ffmpeg, video, max(0.0, cand["start"] - 0.2), True,
                             window=1.6, fps=25.0, min_share=min_share)
                st = st if st is not None else cand["start"]
                new_b = max(a + floor_len, st - 0.06)
                if nxt is not None:                      # v1.5.7 — 뒤 구간 시작을 칮범하지 않음
                    new_b = min(new_b, nxt - 0.2)
                if abs(new_b - b) >= 0.08 and new_b - a >= floor_len:
                    f["끝보정"] = round(new_b - b, 3)
                    f["end"] = new_b
                    b = new_b
                    moved.append(f"끝 {st:.2f}초(스튜디오 시작) 직전")
        except Exception:
            pass
        # ── 시작: 바로 앞(또는 시작이 들어 있는) 스튜디오(앵커 소개) 화면
        try:
            cand = None
            for r in run_list:
                if not r.get("studio"):
                    continue
                if r["start"] - 0.25 <= a <= r["end"] + 0.35:      # 시작이 이미 스튜디오 안
                    cand = r
                    break
                if a - start_window <= r["end"] <= a + 1.0:        # 바로 앞이 스튜디오
                    cand = r
                    break
            if cand is not None and a - cand["start"] <= start_window + 0.5:
                if include_start:
                    new_a = _refine(ffmpeg, video, max(0.0, cand["start"] - 0.2), True,
                                    window=1.6, fps=25.0, min_share=min_share)
                    new_a = new_a if new_a is not None else cand["start"]
                    how = "스튜디오 화면부터"
                else:
                    new_a = _refine(ffmpeg, video, cand["end"] + 0.2, False,
                                    window=1.6, fps=25.0, min_share=min_share)
                    new_a = new_a if new_a is not None else cand["end"]
                    how = "스튜디오가 끝나는 순간부터"
                new_a = max(new_a, float(prev_end or 0.0))     # v1.5.7 — 앞 구간 끝을 침범 금지
                if 0.0 <= new_a < b and abs(new_a - a) >= 0.08 and b - new_a >= min_len:
                    f["시작보정"] = round(new_a - a, 3)
                    f["start"] = new_a
                    moved.append(f"시작 {new_a:.2f}초({how})")
        except Exception:
            pass
        if moved:
            f["스튜디오보정"] = moved
            lines.append(f"  · 구간 {f.get('no')}: 스튜디오 경계 보정 — " + " · ".join(moved))
        else:
            lines.append(f"  · 구간 {f.get('no')}: 스튜디오 경계 그대로")
        if progress:
            progress(lines[-1])
    # v1.5.7 — 마지막 보루: 어떤 보정이 있었더라도 겹치는 구간은 남기지 않습니다
    for f in found or []:
        f.pop("_경계앞", None)
        f.pop("_경계뒤", None)
    try:
        from article_segments import tidy_found
        found = tidy_found(found, total=total, min_len=min_len)
    except Exception:
        pass
    return found, lines


def summary_line(found):
    """보정 결과 한 줄 — 화면·기록용"""
    n = len([f for f in found or [] if f.get("스튜디오보정")])
    if not n:
        return "스튜디오 화면 경계 보정: 옮긴 구간 없음"
    return f"스튜디오 화면 경계 보정: {n}개 구간의 시작·끝을 화면 전환에 맞춤"


# ================================================================ v2.0.3 복합 판단용
SCAN_CHUNK = 240.0          # 한 번에 훑는 길이(초) — 1시간 영상도 메모리를 적게 씁니다


def scan_video(ffmpeg, video, total, fps=2.0, chunk=SCAN_CHUNK, min_share=MIN_SHARE,
               progress=None, should_stop=None):
    """영상 전체를 초당 fps 장으로 훑어 [(시각, 분석결과)] (v2.0.3)

    240초씩 나눠 봅니다 — 긴 녹화본에서도 프레임을 한꺼번에 메모리에 올리지 않습니다.
    각 결과에는 `단신`(파란 배경)과 `리포트앵커`(사람 + 파란 배경 아님)가 함께 들어,
    스튜디오 신호만으로도 리포트 구간을 찾을 수 있게 됩니다.
    """
    out = []
    try:
        total = float(total or 0.0)
    except (TypeError, ValueError):
        total = 0.0
    if total <= 0:
        return out
    t = 0.0
    while t < total - 0.05:
        if should_stop and should_stop():
            break
        end = min(total, t + float(chunk))
        try:
            frames = grab_frames(ffmpeg, video, t, end, fps=fps)
        except Exception:
            frames = []
        prev = None
        for tt, rgb in frames:
            if out and float(tt) <= float(out[-1][0]) + 1e-6:
                continue
            try:
                r = classify_frame(rgb, prev, min_share=min_share)
            except Exception:
                r = {"studio": False, "score": 0.0, "단신": False, "비율": 0.0}
            r["리포트앵커"] = bool(r.get("studio")) and not bool(r.get("단신"))
            out.append((float(tt), r))
            prev = rgb
        if progress and end < total:
            progress(f"스튜디오 화면 확인 중… {int(end)}초 / {int(total)}초")
        t = end
    return out


def scene_runs(rows, min_len_r=60.0, min_len_s=3.0):
    """훑은 결과 → (리포트 구간, 스튜디오 구간)

    · 리포트 구간 = 스튜디오가 **아닌** 화면이 min_len_r 초 이상 이어진 자리
    · 스튜디오 구간 = 앵커 화면이 min_len_s 초 이상 이어진 자리
    """
    flags = studio_flags(rows)
    out_r, out_s = [], []
    for r in runs(flags):
        length = float(r["end"]) - float(r["start"])
        if r["studio"]:
            if length >= float(min_len_s):
                out_s.append({"시작": round(float(r["start"]), 2),
                              "끝": round(float(r["end"]), 2),
                              "길이": round(length, 2)})
        elif length >= float(min_len_r):
            out_r.append({"시작": round(float(r["start"]), 2),
                          "끝": round(float(r["end"]), 2),
                          "길이": round(length, 2), "최고": 0.0})
    return out_r, out_s


def pct_score(v):
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return "0.00"


def best_score(rows, lo=None, hi=None):
    """그 시각 범위에서 가장 높았던 스튜디오 점수 → (시각, 점수)"""
    best = (None, 0.0)
    for t, r in rows or []:
        try:
            t = float(t)
            sc = float((r or {}).get("score") or 0.0)
        except (TypeError, ValueError):
            continue
        if lo is not None and t < float(lo):
            continue
        if hi is not None and t > float(hi):
            continue
        if sc > best[1]:
            best = (round(t, 2), round(sc, 3))
    return best


def studio_signal(rows, a, b, span=25.0, ok_score=0.55):
    """구간 [a, b] → 스튜디오 신호 (복합 판단용)

    · 시작 무렵: 앵커가 소개하는 스튜디오 화면이 있었는가 (점수)
    · 끝 무렵  : 리포트가 끝나고 스튜디오로 돌아오는가 (점수)
    """
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return {"값": 0.0, "글자": "확인 못 함", "맞음": False, "있음": False}
    _ts, start_sc = best_score(rows, lo=a - float(span), hi=a + 8.0)
    _te, end_sc = best_score(rows, lo=b - 6.0, hi=b + float(span))
    _tm, mid_sc = best_score(rows, lo=a, hi=b)
    top = max(start_sc, end_sc)
    value = min(1.0, top / max(0.01, float(ok_score)))
    # 구간 안이 거의 내내 스튜디오면 리포트가 아닐 가능성이 큽니다 — 감점
    if mid_sc >= 0.75:
        value *= 0.5
    text = f"시작 {pct_score(start_sc)} · 끝 {pct_score(end_sc)}"
    return {"값": round(value, 3), "글자": text, "맞음": bool(top >= float(ok_score)
                                                             and mid_sc < 0.75),
            "있음": bool(rows), "시작점수": start_sc, "끝점수": end_sc, "안점수": mid_sc}


def studio_diag(rows, ok_score=0.55):
    """진행 기록 한 줄 — "스튜디오 점수 최고 0.71 (기준 0.55)"""
    t, best = best_score(rows)
    if not rows:
        return "스튜디오 진단: 훑은 장면이 없습니다"
    where = f" ({int(float(t) // 60)}:{int(float(t) % 60):02d} 부근)" if t is not None else ""
    return f"스튜디오 점수 최고 {pct_score(best)} (기준 {pct_score(ok_score)})" + where


# ============================================== 파란 배경 단신 화면 (v2.0.3 · 실제 뉴스 화면 기준)
# 사용자가 보내온 실제 화면 5장에서 확인한 규칙
#   · 리포트 시작(자르는 자리) : 아나운서 1명(좌측) 또는 2명(좌우 투샷) + **회색·사진 리포트 그래픽 배경**
#   · 단신(자르지 않고 제외)   : 아나운서 1명이 정중앙 + **화면 전체가 선명한 파란색 세계지도 그래픽**
#     (R 은 낮고 B 는 매우 높아, 배경 띠에서 파란 픽셀이 절반을 훌쩍 넘습니다)
#   · 우측 하단(x>0.80, y>0.68)에는 **수어 통역사**가 늘 있어 사람·얼굴 판단에서 빼야 합니다.
BLUE_BG_MIN = 0.55          # 배경 띠에서 파란 픽셀 비율이 이 이상이면 '파란 단신 화면'
BLUE_INTERP = (0.80, 0.68)  # 수어 통역사 창 시작점 (가로, 세로 비율)
BLUE_TITLE_TOP = 0.86       # 이 아래는 자막바·플레이어라 배경 판정에서 뺍니다


def blue_mask(rgb):
    """파란 배경 마스크 — 세계지도 그래픽처럼 B가 R·G보다 크게 높은 픽셀"""
    np = _np()
    a = rgb.astype(np.int16)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    return (b >= 90) & ((b - r) >= 45) & ((b - g) >= 20) & (r <= 145)


def blue_anchor_bg_score(rgb):
    """한 장면의 파란 배경 정도 → {'비율','단신','줄'}

    · **배경 띠만** 봅니다 — 위 18%, 왼쪽 22%, 오른쪽(수어 창 위쪽) 22%.
      가운데 아나운서(정장·원피스)는 배경이 아니므로 뺍니다.
    · 하단 자막바·플레이어(y>0.86)와 수어 통역사 창(x>0.80, y>0.68)은 뺍니다.
    """
    np = _np()
    h, w = int(rgb.shape[0]), int(rgb.shape[1])
    if h < 8 or w < 8:
        return {"비율": 0.0, "단신": False, "줄": "화면이 너무 작습니다"}
    m = blue_mask(rgb)
    keep = np.ones((h, w), dtype=bool)
    keep[int(h * BLUE_TITLE_TOP):, :] = False
    keep[int(h * BLUE_INTERP[1]):, int(w * BLUE_INTERP[0]):] = False
    ring = np.zeros((h, w), dtype=bool)
    ring[:max(2, int(h * 0.18)), :] = True
    ring[:, :max(2, int(w * 0.22))] = True
    ring[:int(h * BLUE_INTERP[1]), int(w * 0.78):] = True
    sel = ring & keep
    ratio = float(m[sel].mean()) if sel.any() else 0.0
    dan = bool(ratio >= BLUE_BG_MIN)
    return {"비율": round(ratio, 3), "단신": dan,
            "줄": f"파란 배경 {ratio * 100:.0f}% " + ("→ 단신 화면" if dan else "→ 리포트 화면")}


def interpreter_box(rgb_shape):
    """수어 통역사 창 (x0, y0, x1, y1) 픽셀 좌표 — 얼굴·사람 판단에서 뺄 자리"""
    h, w = int(rgb_shape[0]), int(rgb_shape[1])
    return (int(w * BLUE_INTERP[0]), int(h * BLUE_INTERP[1]), w, h)


def in_interpreter(face, rgb_shape, box=None):
    """얼굴 상자(x,y,w,h[, …])가 수어 통역사 자리에 있는지 (v2.0.3)

    실제 화면에서 통역사 얼굴은 늘 우측 하단에 있어, 그대로 두면 '아나운서 얼굴'로
    잘못 잡혀 리포트 시작·끝이 어긋납니다.
    """
    try:
        x, y, ww, hh = [float(v) for v in face[:4]]
    except (TypeError, ValueError, IndexError):
        return False
    h, w = int(rgb_shape[0]), int(rgb_shape[1])
    cx, cy = (x + ww / 2.0) / max(1, w), (y + hh / 2.0) / max(1, h)
    x0, y0, _x1, _y1 = box or interpreter_box(rgb_shape)
    return cx >= (x0 / max(1, w)) and cy >= (y0 / max(1, h))


def classify_frame(rgb, prev=None, min_share=MIN_SHARE):
    """한 장면 → 스튜디오 분석 + 파란 배경 판정을 한 번에 (v2.0.3)

    리포트 시작 화면은 '사람(앵커) + 파란 배경 아님', 단신 화면은 '사람 + 파란 배경'입니다.
    통역사 얼굴은 사람 덩어리 판단에서 빼려고, 그 자리를 배경색으로 채워 넣습니다.
    """
    np = _np()
    img = rgb
    h, w = int(rgb.shape[0]), int(rgb.shape[1])
    x0, y0, _x1, _y1 = interpreter_box(rgb.shape)
    try:
        patched = np.array(rgb, copy=True)
        patched[y0:, x0:] = _background(rgb).astype(np.uint8).reshape(1, 1, 3)
        img = patched
    except Exception:
        img = rgb
    out = analyze_frame(img, prev, min_share=min_share)
    out.update(blue_anchor_bg_score(rgb))
    return out


def anchor_runs(rows, min_len=1.0):
    """화면에 **아나운서 얼굴/사람이 있는 구간** 목록 → [{'시작','끝','단신','파랑'}]

    · `리포트앵커`(사람 + 파란 배경 아님) → 리포트가 시작되는 자리
    · `단신`(사람 + 선명한 파란 배경)      → 단신이 시작되는 자리 = **직전 리포트 끝**
    """
    out = []
    cur = None
    for t, r in rows or []:
        r = r or {}
        if r.get("리포트앵커"):
            kind = "리포"
        elif r.get("단신"):
            kind = "단신"
        else:
            kind = ""
        if not kind:
            cur = None
            continue
        blue = float(r.get("비율") or 0.0)
        if cur is not None and cur["종류"] == kind:
            cur["끝"] = float(t)
            cur["파랑"].append(blue)
            cur["수"] += 1
            continue
        cur = {"종류": kind, "시작": float(t), "끝": float(t),
               "파랑": [blue], "수": 1}
        out.append(cur)
    keep = []
    for r in out:
        if (r["끝"] - r["시작"]) + 0.5 < float(min_len):
            continue
        keep.append({"시작": round(r["시작"], 2), "끝": round(r["끝"], 2),
                     "종류": r["종류"], "단신": r["종류"] == "단신",
                     "파랑": round(sum(r["파랑"]) / max(1, len(r["파랑"])), 3)})
    return keep


def anchor_reports(rows, total=None, min_len=60.0, max_len=300.0, eps=0.06):
    """화면만으로 리포트 구간 잡기 (v2.0.3)

    아나운서가 화면에 나오는 자리(리포트 시작) → 다음에 앵커가 다시 나오거나
    **파란 배경 단신**이 시작되는 순간 직전까지가 한 리포트입니다.
    단신 구간은 자르지 않고, 바로 앞 리포트의 끝으로만 씁니다.
    """
    runs = anchor_runs(rows)
    try:
        end_all = float(total or 0.0)
    except (TypeError, ValueError):
        end_all = 0.0
    if end_all <= 0:
        end_all = max([r["끝"] for r in runs] or [0.0])
    reports, skipped = [], []
    for i, r in enumerate(runs):
        if r.get("단신"):
            a = float(r["시작"])
            b = (float(runs[i + 1]["시작"]) - float(eps)
                 if i + 1 < len(runs) else end_all)
            skipped.append({"start": round(a, 2), "end": round(b, 2),
                            "길이": round(max(0.0, b - a), 2),
                            "이유": "파란 배경 단신 화면 — 자르지 않음(직전 리포트 끝 경계)",
                            "단신": True})
            continue
        a = float(r["시작"])
        b = float(runs[i + 1]["시작"]) - float(eps) if i + 1 < len(runs) else end_all
        if b <= a:
            continue
        if b - a < max(1.0, float(min_len)):
            skipped.append({"start": round(a, 2), "end": round(b, 2),
                            "길이": round(b - a, 2),
                            "이유": f"{float(min_len):g}초보다 짧음({r['종류']})"})
            continue
        capped = False
        if max_len and (b - a) > float(max_len):
            b = a + float(max_len)
            capped = True
        reports.append({"no": len(reports) + 1, "start": round(a, 2), "end": round(b, 2),
                        "길이": round(b - a, 2), "화면": "리포트", "상한": capped,
                        "파랑": r.get("파랑")})
        if len(reports) >= 40:
            break
    return reports, skipped


def dan_starts(rows):
    """파란 배경 단신이 시작되는 시각 목록 — 직전 리포트를 여기서 끊습니다"""
    return [float(r["시작"]) for r in anchor_runs(rows) if r.get("단신")]


def is_dan_at(rows, t, span=4.0):
    """그 시각이 파란 배경 단신 화면인지 (후보 고를 때)"""
    best = 0.0
    seen = False
    for tt, r in rows or []:
        try:
            tt = float(tt)
        except (TypeError, ValueError):
            continue
        if abs(tt - float(t)) > float(span):
            continue
        seen = True
        best = max(best, float((r or {}).get("비율") or 0.0))
    return bool(seen) and best >= BLUE_BG_MIN
