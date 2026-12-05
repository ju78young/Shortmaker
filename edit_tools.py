# -*- coding: utf-8 -*-
"""영상 손질 도구 — 무음 컷 · 음량 정규화 · 얼굴 추적 크롭 · 출력 검증 · 안전영역 (v1.4.0)

쇼츠 메이커의 본체(shorts_maker.py)와 16:9 편집기(landscape_maker.py)가 함께 쓰는
작은 도구 모음입니다. 이 파일은 shorts_maker 를 import 하지 않습니다 — 반대로
본체가 이 파일을 import 합니다. (테스트에서 혼자 불러 쓰기 쉽게 하려고)

  · probe_media     : 입력 영상의 해상도·FPS·회전·오디오 유무·HDR 여부를 정확히 읽음
  · detect_silences : ffmpeg silencedetect 로 긴 무음 구간을 찾음
  · keep_ranges     : 무음을 뺀 나머지 구간(앞뒤 여백 포함)을 계산
  · compact_silence : 무음을 잘라 이어 붙인 임시 영상을 만듦 (trim + concat)
  · loudnorm_filter : 유튜브 표준 음량(-14 LUFS) 필터 문자열
  · verify_output   : 만든 MP4 의 길이·해상도·오디오·용량을 확인
  · safe_zone_*     : 쇼츠·릴스·틱톡 UI 를 피하는 안전영역 계산
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 쇼츠(9:16) 안전영역 — 유튜브 쇼츠·인스타 릴스·틱톡의 화면 위 UI 자리
#   오른쪽: 좋아요·댓글·공유 버튼 (약 13%) / 아래: 제목·설명·음악 (약 22%) / 위: 뒤로·검색 (약 10%)
SAFE_RIGHT_PCT = 13.0
SAFE_BOTTOM_PCT = 22.0
SAFE_TOP_PCT = 10.0


# ---------------------------------------------------------------- 입력 읽기
def _run(cmd, cwd=None, timeout=180):
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True,
                          creationflags=NOWIN, timeout=timeout)


def probe_media(ffprobe, path):
    """영상 정보를 dict 로 돌려줍니다. 읽지 못하면 {} (예외를 던지지 않음).

    width·height   : 회전을 반영한 '실제로 보이는' 크기 (세로로 찍은 폰 영상은 바뀜)
    fps            : 평균 FPS (모르면 0)
    rotation       : 회전 각도 (0/90/180/270)
    has_audio      : 소리 스트림이 있는지
    duration       : 길이(초)
    hdr            : HDR(HLG·PQ) 인지 — 색이 바래지 않게 tonemap 이 필요
    """
    out = {}
    if not ffprobe or not path:
        return out
    try:
        r = _run([ffprobe, "-v", "error", "-print_format", "json",
                  "-show_streams", "-show_format", str(path)], timeout=90)
        if r.returncode != 0:
            return out
        data = json.loads((r.stdout or b"{}").decode("utf-8", "replace") or "{}")
    except Exception:
        return out
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") or {}
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        for side in (v.get("side_data_list") or []):
            try:
                if "rotation" in side:
                    rot = int(round(float(side["rotation"]))) % 360
            except Exception:
                pass
        try:
            rot = rot or (int(float((v.get("tags") or {}).get("rotate", 0))) % 360)
        except Exception:
            rot = rot or 0
        if rot in (90, 270):
            w, h = h, w
        fps = 0.0
        for key in ("avg_frame_rate", "r_frame_rate"):
            txt = str(v.get(key) or "")
            if "/" in txt:
                try:
                    num, den = txt.split("/", 1)
                    if float(den):
                        fps = float(num) / float(den)
                        break
                except Exception:
                    continue
        out.update({
            "width": w, "height": h, "rotation": rot, "fps": round(fps, 3),
            "vcodec": v.get("codec_name") or "", "pix_fmt": v.get("pix_fmt") or "",
            "color_transfer": (v.get("color_transfer") or "").lower(),
            "color_primaries": (v.get("color_primaries") or "").lower(),
            "hdr": (v.get("color_transfer") or "").lower() in ("smpte2084", "arib-std-b67"),
        })
    if a:
        out["has_audio"] = True
        out["audio_codec"] = a.get("codec_name") or ""
        try:
            out["audio_channels"] = int(a.get("channels") or 0)
        except Exception:
            out["audio_channels"] = 0
        try:
            out["sample_rate"] = int(a.get("sample_rate") or 0)
        except Exception:
            out["sample_rate"] = 0
    else:
        out["has_audio"] = False
        out["audio_codec"] = ""
        out["audio_channels"] = 0
    try:
        out["duration"] = float(fmt.get("duration") or 0.0)
    except Exception:
        out["duration"] = 0.0
    return out


def probe_size_exact(ffprobe, path):
    """회전까지 반영한 (가로, 세로) — probe_size 와 같은 값을 돌려주되 실패하면 None"""
    info = probe_media(ffprobe, path)
    if info.get("width") and info.get("height"):
        return (info["width"], info["height"])
    return None


# ---------------------------------------------------------------- 무음 찾기 / 컷
_SIL_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SIL_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def parse_silencedetect(text):
    """silencedetect 의 stderr 글 → [(시작, 끝), …] (끝을 못 찾은 마지막 무음은 버림)"""
    spans, start = [], None
    for line in str(text or "").splitlines():
        m = _SIL_START.search(line)
        if m:
            try:
                start = max(0.0, float(m.group(1)))
            except ValueError:
                start = None
            continue
        m = _SIL_END.search(line)
        if m and start is not None:
            try:
                end = max(start, float(m.group(1)))
            except ValueError:
                start = None
                continue
            spans.append((start, end))
            start = None
    return spans


def detect_silences(ffmpeg, video, start=0.0, dur=None, threshold_db=-35.0,
                    min_len=0.8, timeout=600):
    """구간 안의 긴 무음을 찾아 [(시작, 끝), …] — 구간 시작을 0초로 한 상대 시간.

    ffmpeg silencedetect 는 결과를 stderr 에 글로 남기므로 그 글을 읽습니다.
    """
    if not ffmpeg or not video:
        return []
    cmd = [str(ffmpeg), "-hide_banner", "-nostats", "-loglevel", "info"]
    if start and start > 0:
        cmd += ["-ss", f"{float(start):.3f}"]
    if dur:
        cmd += ["-t", f"{float(dur):.3f}"]
    cmd += ["-i", str(video), "-vn",
            "-af", f"silencedetect=noise={float(threshold_db):g}dB:d={float(min_len):g}",
            "-f", "null", "-"]
    try:
        r = _run(cmd, timeout=timeout)
    except Exception:
        return []
    return parse_silencedetect((r.stderr or b"").decode("utf-8", "replace"))


def keep_ranges(silences, start, end, margin=0.15, min_keep=0.10, min_gap=0.06):
    """무음 (시작,끝) 목록 → 남길 구간 [(시작,끝), …] (원본 시각 기준).

    · 앞뒤로 margin 초를 남겨 말이 잘리지 않게 함
    · 아주 짧게 남는 조각(min_keep 미만)은 버림
    · 여백 때문에 붙은 조각은 하나로 합침
    """
    start, end = float(start), float(end)
    if end <= start:
        return []
    cuts = []
    for a, b in sorted(silences or []):
        a, b = max(start, float(a)), min(end, float(b))
        if b - a <= 0:
            continue
        cuts.append((a, b))
    kept = []
    cur = start
    for a, b in cuts:
        a2 = min(b, a + max(0.0, margin))          # 무음 앞쪽은 조금 남김
        b2 = max(a2, b - max(0.0, margin))         # 무음 뒤쪽도 조금 남김
        if a2 > cur:
            kept.append((cur, a2))
        cur = max(cur, b2)
    if cur < end:
        kept.append((cur, end))
    # 짧은 조각 정리 + 붙은 조각 합치기
    out = []
    for a, b in kept:
        if b - a < min_keep:
            continue
        if out and a - out[-1][1] <= min_gap:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    # 여백만 남은 가장자리 조각은 버림 (예: 클립 전체가 무음일 때)
    def edge_margin(r):
        edge = r[0] <= start + 1e-6 or r[1] >= end - 1e-6
        return edge and (r[1] - r[0]) <= margin + 1e-6

    out = [r for r in out if not edge_margin(r)]
    return out


def ranges_duration(ranges):
    return round(sum(max(0.0, b - a) for a, b in ranges or []), 3)


def compact_silence(ffmpeg, video, out, ranges, has_audio=True, crf=18, preset="veryfast",
                    log=None):
    """남길 구간만 이어 붙인 임시 영상을 만듭니다 (소리·영상 함께).

    돌려주는 값: 만든 파일의 길이(초). 실패하면 예외.
    """
    ranges = [(round(float(a), 3), round(float(b), 3)) for a, b in (ranges or []) if b - a > 0.02]
    if not ranges:
        raise ValueError("남길 구간이 없습니다.")
    parts, pairs = [], []
    for i, (a, b) in enumerate(ranges):
        parts.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]")
        if has_audio:
            parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{i}]")
            pairs.append(f"[v{i}][a{i}]")
        else:
            pairs.append(f"[v{i}]")
    n = len(ranges)
    if has_audio:
        parts.append("".join(pairs) + f"concat=n={n}:v=1:a=1[v][a]")
        maps = ["-map", "[v]", "-map", "[a]"]
    else:
        parts.append("".join(pairs) + f"concat=n={n}:v=1:a=0[v]")
        maps = ["-map", "[v]"]
    graph = ";".join(parts)
    cmd = [str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(video), "-filter_complex", graph, *maps,
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-r", "30"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"] if has_audio else ["-an"]
    cmd += ["-movflags", "+faststart", str(out)]
    r = _run(cmd, timeout=1800)
    if r.returncode != 0 or not Path(out).exists():
        msg = (r.stderr or b"").decode("utf-8", "replace").strip()[-400:]
        raise RuntimeError("무음 컷 실패" + (f": {msg}" if msg else ""))
    total = ranges_duration(ranges)
    if log:
        log(f"  무음 컷: {n}구간 {total:.1f}초로 이어 붙였습니다")
    return total


# ---------------------------------------------------------------- 음량 정규화
def loudnorm_filter(lufs=-14.0, tp=-1.0, lra=11.0):
    """유튜브·스트리밍 표준 음량 필터 (한 번에 적용 — single pass)

    I = 통합 음량(LUFS) · TP = 최대 순간 음량(dBTP) · LRA = 음량 범위
    """
    try:
        lufs = max(-70.0, min(-5.0, float(lufs)))
        tp = max(-9.0, min(0.0, float(tp)))
        lra = max(1.0, min(50.0, float(lra)))
    except (TypeError, ValueError):
        lufs, tp, lra = -14.0, -1.0, 11.0
    return f"loudnorm=I={lufs:g}:TP={tp:g}:LRA={lra:g}"


def loudnorm_args(lufs=-14.0, tp=-1.0, lra=11.0):
    return ["-af", loudnorm_filter(lufs, tp, lra)]


def measure_loudness(ffmpeg, path, lufs=-14.0, tp=-1.0, lra=11.0):
    """loudnorm 1단계 측정값 — 확인·보고용 (실패하면 {})"""
    try:
        cmd = [str(ffmpeg), "-hide_banner", "-nostats", "-i", str(path), "-vn",
               "-af", loudnorm_filter(lufs, tp, lra) + ":print_format=json",
               "-f", "null", "-"]
        r = _run(cmd, timeout=600)
        text = (r.stderr or b"").decode("utf-8", "replace")
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S)
        return json.loads(m.group(0)) if m else {}
    except Exception:
        return {}


# ---------------------------------------------------------------- 출력 검증
def verify_output(ffprobe, path, expect_duration=None, width=None, height=None,
                  need_audio=None, min_bytes=10_000, duration_tolerance=0.6):
    """만든 MP4 가 제대로 나왔는지 확인.

    돌려주는 값: {"ok": bool, "problems": [글…], "info": probe 결과, "size": 파일 크기}
    """
    path = Path(path)
    res = {"ok": False, "problems": [], "info": {}, "size": 0}
    if not path.exists():
        res["problems"].append("파일이 없습니다")
        return res
    size = path.stat().st_size
    res["size"] = size
    if size < min_bytes:
        res["problems"].append(f"파일이 너무 작습니다 ({size:,}바이트)")
    info = probe_media(ffprobe, path)
    res["info"] = info
    if not info:
        res["problems"].append("영상 정보를 읽지 못했습니다")
        return res
    w, h = info.get("width") or 0, info.get("height") or 0
    if not w or not h:
        res["problems"].append("영상 스트림이 없습니다")
    if width and int(width) != w:
        res["problems"].append(f"가로 {w}px (기대 {int(width)}px)")
    if height and int(height) != h:
        res["problems"].append(f"세로 {h}px (기대 {int(height)}px)")
    dur = float(info.get("duration") or 0.0)
    if expect_duration:
        tol = max(float(duration_tolerance), float(expect_duration) * 0.02)
        if abs(dur - float(expect_duration)) > tol:
            res["problems"].append(f"길이 {dur:.2f}초 (기대 {float(expect_duration):.2f}초)")
    if need_audio is True and not info.get("has_audio"):
        res["problems"].append("소리 스트림이 없습니다")
    res["ok"] = not res["problems"]
    return res


# ---------------------------------------------------------------- 안전영역
def safe_zone(width=1080, height=1920, right_pct=SAFE_RIGHT_PCT,
              bottom_pct=SAFE_BOTTOM_PCT, top_pct=SAFE_TOP_PCT):
    """쇼츠·릴스·틱톡 UI 를 피하는 안전영역 — 픽셀 사각형 3개.

    반환: {"right": px, "bottom": px, "top": px,
           "safe": (x, y, w, h)  ← 이 안에 제목·자막을 두면 UI 에 가리지 않음}
    """
    width, height = max(1, int(width)), max(1, int(height))
    right = int(round(width * right_pct / 100.0))
    bottom = int(round(height * bottom_pct / 100.0))
    top = int(round(height * top_pct / 100.0))
    return {"right": right, "bottom": bottom, "top": top,
            "safe": (0, top, width - right, height - top - bottom)}


def clamp_subtitle_y(y, height=1920, font_size=56, enabled=True,
                     bottom_pct=SAFE_BOTTOM_PCT, margin=10):
    """자막 세로 위치를 안전영역 안으로 — 아래 UI 에 글자가 가리지 않게.

    y = 글자 가운데(px) · 반환 = 조정된 가운데(px)
    """
    if not enabled:
        return y
    height = max(1, int(height))
    limit = height - int(round(height * bottom_pct / 100.0)) - int(font_size * 0.62) - margin
    return min(y, max(font_size, limit))


def draw_safe_zone(png_path, width=1080, height=1920, enabled=True, color=(255, 210, 40)):
    """미리보기 PNG 위에 안전영역 점선을 그립니다 (쇼츠 9:16 전용)."""
    if not enabled:
        return png_path
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return png_path
    png_path = Path(png_path)
    try:
        im = Image.open(png_path).convert("RGBA")
    except Exception:
        return png_path
    W, H = im.size
    z = safe_zone(W, H)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    lw = max(2, W // 220)
    dash = max(6, W // 90)
    col = tuple(color) + (210,)

    def dashed(p0, p1):
        x0, y0 = p0
        x1, y1 = p1
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 0:
            return
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        t = 0.0
        while t < length:
            e = min(t + dash, length)
            d.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * e, y0 + uy * e)], fill=col, width=lw)
            t = e + dash

    # 위·아래·오른쪽 경계
    dashed((0, z["top"]), (W, z["top"]))
    dashed((0, H - z["bottom"]), (W, H - z["bottom"]))
    dashed((W - z["right"], 0), (W - z["right"], H))
    try:
        from PIL import ImageFont
        font = ImageFont.load_default()
        d.text((8, max(2, z["top"] - lw - 12)), "안전영역 (쇼츠·릴스·틱톡 UI 피하기)",
               font=font, fill=col)
    except Exception:
        pass
    out = Image.alpha_composite(im, layer).convert("RGB")
    out.save(png_path)
    return png_path


def hdr_tonemap_chain():
    """HDR(HLG·PQ) → SDR(yuv420p) 변환 사슬 — 색이 바래거나 하얗게 뜨는 것을 막음"""
    return ("zscale=t=linear:npl=100,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


def has_filter(ffmpeg, name):
    """ffmpeg 에 그 필터가 있는지 (zscale 등) — 없으면 안전한 길로"""
    try:
        r = _run([str(ffmpeg), "-hide_banner", "-filters"], timeout=60)
        text = (r.stdout or b"").decode("utf-8", "replace")
        return re.search(rf"\s{re.escape(name)}\s", text) is not None
    except Exception:
        return False
