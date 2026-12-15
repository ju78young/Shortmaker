# -*- coding: utf-8 -*-
"""미리보기 구간 재생 — 쇼츠 메이커 v2.1.8

무엇을 하나
  구간의 **시작 5초 / 끝 5초 / 구간 전체**를 소리 포함으로 바로 재생합니다.
  (원본 영상에서 그 대역만 잘라 시스템 기본 플레이어로 넘기거나, ffplay 가 있으면
   자르지 않고 그 자리에서 바로 재생합니다.)

어떻게
  · ffplay 가 있으면(ffmpeg 와 같은 폴더 · PATH) `ffplay -ss 시작 -t 길이` 로 즉시 재생
  · 없으면 ffmpeg 로 그 대역만 작은 mp4 로 잘라(`완성/미리보기_재생/`) 기본 플레이어로 엽니다
      - 윈도우: os.startfile · 맥: open · 리눅스: xdg-open
  · 재생 중에 [⏹ 정지]를 누르면 ffplay 프로세스를 끝냅니다.

v2.1.8 — '별도 창' 재생 방식
  설정 `미리보기재생방식 = 별도창` 이면 이 모듈의 `play()` 로 **ffplay 한 프로세스**가
  영상과 소리를 함께 띄웁니다(ffplay 가 스스로 맞추는 A/V 싱크 · 원본 화질).
  칸 안 재생과 달리 프레임을 파이썬으로 받아 그리지 않으므로 무겁지 않습니다.
  `window_cmd()` 가 그 명령을 만듭니다 — 영상은 `-ss`/`-t` 로 그 구간만, 창 하나에 소리까지.
표준 라이브러리만 씁니다.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
CLIP_DIR_NAME = "미리보기_재생"
CLIP_MIN = 1.0                 # 이보다 짧은 구간은 이만큼은 재생
CLIP_MAX = 300.0               # 너무 긴 구간 전체 재생은 막습니다(5분)
_CACHE = []                    # 만든 클립 파일 (오래된 것부터 지움)


def _base(base=None):
    if base is not None:
        return Path(base)
    try:
        import shorts_maker as sm
        return Path(sm.BASE)
    except Exception:
        return Path(__file__).resolve().parent


def clip_dir(base=None):
    d = _base(base) / CLIP_DIR_NAME
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path(_base(base))
    return d


def ffplay_path(ffmpeg=None):
    """ffplay 실행파일 — ffmpeg 와 같은 폴더 → 프로그램 ffmpeg 폴더 → PATH"""
    names = ("ffplay.exe", "ffplay") if os.name == "nt" else ("ffplay",)
    cands = []
    if ffmpeg:
        p = Path(str(ffmpeg))
        cands += [p.parent / n for n in names]
    try:
        b = _base()
        cands += [b / "ffmpeg" / n for n in names]
    except Exception:
        pass
    for n in names:
        got = shutil.which(n)
        if got:
            cands.append(Path(got))
    for c in cands:
        try:
            if Path(c).is_file():
                return str(c)
        except OSError:
            continue
    return None


def make_clip(ffmpeg, video, start, dur, out=None, base=None, timeout=180):
    """원본의 [start, start+dur] 만 mp4 로 자릅니다 → Path (소리 포함 · ultrafast)"""
    if not ffmpeg:
        raise RuntimeError("ffmpeg 가 없어 미리보기를 만들 수 없습니다")
    video = Path(str(video))
    if not video.is_file():
        raise RuntimeError(f"원본 영상을 찾지 못했습니다: {video}")
    start = max(0.0, float(start or 0.0))
    dur = max(CLIP_MIN, min(CLIP_MAX, float(dur or CLIP_MIN)))
    out = Path(out) if out else (clip_dir(base) / f"재생_{int(time.time() * 1000)}.mp4")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    cmd = [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
           "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
           "-map", "0:v:0?", "-map", "0:a:0?",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN,
                          timeout=timeout)
    except Exception as e:
        raise RuntimeError(f"미리보기 영상을 만들지 못했습니다: {e}")
    if r.returncode != 0 or not out.is_file() or out.stat().st_size < 1000:
        msg = (r.stderr or r.stdout or "").strip().splitlines()
        raise RuntimeError("미리보기 영상을 만들지 못했습니다"
                           + (f": {msg[-1]}" if msg else ""))
    _CACHE.append(out)
    while len(_CACHE) > 6:                     # 오래된 클립은 지웁니다
        old = _CACHE.pop(0)
        try:
            if Path(old).is_file() and Path(old) != out:
                Path(old).unlink()
        except OSError:
            pass
    return out


def open_default(path):
    """시스템 기본 플레이어로 열기 → True/False"""
    p = str(path)
    try:
        if os.name == "nt":
            os.startfile(p)                       # noqa: S606 (윈도우 기본 연결 프로그램)
            return True
        if sys_platform() == "darwin":
            subprocess.Popen(["open", p])
            return True
        for opener in ("xdg-open", "gio"):
            if shutil.which(opener):
                args = [opener, p] if opener == "xdg-open" else [opener, "open", p]
                subprocess.Popen(args)
                return True
    except Exception:
        return False
    return False


def sys_platform():
    import sys
    return sys.platform


def window_cmd(ffplay, video, start, dur, title=None):
    """별도 창 재생 명령 — ffplay **한 프로세스**가 영상과 소리를 함께 (v2.1.8)

    · `-ss`/`-t` 로 그 구간만 · `-autoexit` 로 끝나면 스스로 닫힘 · `-window_title`
    · `-nodisp` 를 넣지 않으므로 창이 뜨고, `-vn`/`-an` 도 넣지 않으므로 소리도 함께 납니다.
      (ffplay 가 A/V 싱크를 직접 맞추므로 칸 안 재생보다 소리·화면이 정확합니다)
    · ffplay 8 부터 `-nostdin` 이 없어져 넣으면 바로 꺼집니다 — 넣지 않고
      부르는 쪽에서 stdin 을 DEVNULL 로 넘깁니다.
    """
    start = max(0.0, float(start or 0.0))
    dur = max(CLIP_MIN, float(dur or CLIP_MIN))
    return [str(ffplay), "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
            "-autoexit", "-window_title", str(title or "미리보기")]


def play(ffmpeg, video, start, dur, base=None, title=None, prefer_ffplay=True, log=None):
    """그 대역을 소리와 함께 재생 → {'방법','경로','프로세스','길이','시작'}

    · ffplay 가 있으면 자르지 않고 그 자리에서 재생(가장 빠름 · 영상+소리 한 창)
    · 없으면 mp4 로 잘라 기본 플레이어로 열기
    """
    start = max(0.0, float(start or 0.0))
    dur = max(CLIP_MIN, min(CLIP_MAX, float(dur or CLIP_MIN)))
    if prefer_ffplay:
        fp = ffplay_path(ffmpeg)
        if fp:
            # ffplay 8부터 -nostdin 옵션이 없어져서(8.1.2에서 확인)
            # 명령에 넣으면 ffplay가 바로 꺼지고 재생이 안 됩니다.
            # 대신 stdin을 DEVNULL로 넘겨 키 입력을 막습니다.
            cmd = window_cmd(fp, video, start, dur, title=title)
            try:
                proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                        creationflags=NOWIN)
                # ffplay가 바로 꺼졌으면(옵션 오류 등) 잘라서 엽니다.
                time.sleep(0.4)
                if proc.poll() is not None and proc.returncode != 0:
                    if log:
                        log("  · ffplay가 바로 꺼져서 잘라서 엽니다")
                else:
                    if log:
                        log(f"  · 미리보기 재생(ffplay 별도 창): {start:.1f}초부터 {dur:.1f}초")
                    return {"방법": "ffplay", "경로": str(video), "프로세스": proc,
                            "길이": dur, "시작": start, "창": True}
            except Exception as e:
                if log:
                    log(f"  · ffplay 재생이 안 되어 잘라서 엽니다: {e}")
    out = make_clip(ffmpeg, video, start, dur, base=base)
    ok = open_default(out)
    if not ok:
        raise RuntimeError(f"미리보기 영상은 만들었지만 재생할 플레이어를 찾지 못했습니다: {out}")
    if log:
        log(f"  · 미리보기 재생(기본 플레이어): {start:.1f}초부터 {dur:.1f}초 → {out.name}")
    return {"방법": "기본 플레이어", "경로": str(out), "프로세스": None,
            "길이": dur, "시작": start}


def stop(handle):
    """재생 중인 ffplay 프로세스 끝내기 → True/False (기본 플레이어는 끄지 않음)"""
    try:
        proc = (handle or {}).get("프로세스")
        if proc is None:
            return False
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
        return True
    except Exception:
        return False


def span_text(start, dur):
    """'1:05 ~ 1:10 (5초)' — 화면 안내용"""
    def mmss(v):
        try:
            v = max(0, int(round(float(v))))
        except (TypeError, ValueError):
            return "0:00"
        return f"{v // 60}:{v % 60:02d}"
    return f"{mmss(start)} ~ {mmss(float(start) + float(dur))} ({float(dur):g}초)"
