# -*- coding: utf-8 -*-
"""미리보기 안에서 바로 재생 — 쇼츠 메이커 v2.1.5

왜 바꿨나
  v2.1.4 까지는 [▶ 구간]을 누르면 `ffplay` 가 **따로 창**을 띄웠습니다. 화면이 따로 뜨고,
  원본 화질로 재생하느라 무겁고, 창을 닫으면 포커스가 프로그램 밖으로 나갔습니다.
  이제는 **프로그램 안의 미리보기 칸**에 바로 그립니다.

어떻게
  · 영상: ffmpeg 로 그 대역만 `-re`(실시간 속도) 로 읽어 **720p 이하로 줄인 RGB 프레임**을
    파이프로 받습니다. 화면 쪽은 `poll()` 로 가장 최근 프레임만 그립니다(밀린 프레임은 버림).
  · 소리: `ffplay -nodisp -autoexit` — 창 없이 소리만 같은 시각부터 냅니다.
    ffplay 가 없으면 조용히 영상만 재생합니다.
  · 멈춤: [⏹ 정지]·다른 구간 누름·창 닫기에서 `stop()` — 두 프로세스를 모두 끝내고
    파이프를 닫습니다(자원 해제).

이 모듈은 Tk 를 모릅니다 — 화면 갱신은 부르는 쪽(패널)이 `after()` 로 합니다.
그래서 화면 없는 검사 환경에서도 시작·프레임 축소·정지·자원 해제를 그대로 시험할 수 있습니다.
"""
from __future__ import annotations

import subprocess
import threading
import time
from collections import deque
from pathlib import Path

NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
MAX_H = 720                  # 미리보기 프레임 높이 상한 (이 이상 줄이지 않음)
DEFAULT_FPS = 25.0
MIN_FPS = 15.0
MAX_FPS = 30.0
MIN_DUR = 0.2


# ---------------------------------------------------------------- 크기·명령
def target_size(vw, vh, max_h=MAX_H, max_w=None):
    """원본 (vw, vh) → 미리보기 프레임 크기 (짝수 · 비율 유지 · 확대 안 함)

    높이가 max_h 보다 크면 그만큼 줄입니다(가로도 같은 비율). 작은 영상은 그대로.
    """
    try:
        vw, vh = int(vw or 0), int(vh or 0)
    except (TypeError, ValueError):
        vw, vh = 0, 0
    if vw <= 0 or vh <= 0:
        vw, vh = 1280, 720
    max_h = int(max(120, min(2160, int(max_h or MAX_H))))
    scale = 1.0
    if vh > max_h:
        scale = max_h / float(vh)
    if max_w and vw * scale > int(max_w):
        scale = min(scale, float(max_w) / float(vw))
    w = max(2, int(round(vw * scale / 2.0)) * 2)
    h = max(2, int(round(vh * scale / 2.0)) * 2)
    return w, h


def probe_size(ffprobe, video, timeout=20):
    """영상 원본 크기 → (w, h) (모르면 (0, 0))"""
    if not ffprobe:
        return 0, 0
    cmd = [str(ffprobe), "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(video)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NOWIN,
                           timeout=timeout)
        line = (r.stdout or "").strip().splitlines()[0] if (r.stdout or "").strip() else ""
        w, h = [int(float(x)) for x in line.replace(",", "x").split("x")[:2]]
        return w, h
    except Exception:
        return 0, 0


def video_cmd(ffmpeg, video, start, dur, size, fps=DEFAULT_FPS):
    """프레임 파이프 명령 — 실시간 속도(-re) · 축소 · 25fps · RGB24"""
    w, h = int(size[0]), int(size[1])
    return [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
            "-re", "-ss", f"{max(0.0, float(start)):.3f}",
            "-t", f"{max(MIN_DUR, float(dur)):.3f}", "-i", str(video),
            "-an", "-sn", "-vf", f"fps={float(fps):g},scale={w}:{h}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def audio_cmd(ffplay, video, start, dur, volume=None):
    """소리만 내는 명령 — 창 없이(`-nodisp`) 끝나면 스스로 종료(`-autoexit`)"""
    cmd = [str(ffplay), "-hide_banner", "-loglevel", "error", "-nodisp", "-autoexit",
           "-ss", f"{max(0.0, float(start)):.3f}",
           "-t", f"{max(MIN_DUR, float(dur)):.3f}", "-i", str(video)]
    if volume is not None:
        cmd = cmd[:-1] + ["-volume", str(int(volume)), "-i", str(video)]
    return cmd


def frame_index(elapsed, fps=DEFAULT_FPS, total=None):
    """재생 경과(초) → 지금 보여 줄 프레임 번호 (0부터)"""
    try:
        idx = max(0, int(float(elapsed) * float(fps or DEFAULT_FPS)))
    except (TypeError, ValueError):
        idx = 0
    if total:
        idx = min(idx, max(0, int(total) - 1))
    return idx


def should_show(index, elapsed, fps=DEFAULT_FPS, lag=2):
    """이 프레임을 지금 그려야 하나 — 경과보다 너무 앞선 프레임은 조금 기다립니다"""
    try:
        want = float(elapsed) * float(fps or DEFAULT_FPS)
    except (TypeError, ValueError):
        return True
    return int(index) <= want + float(lag)


# ---------------------------------------------------------------- 재생기
class PreviewPlayer:
    """미리보기 칸 재생기 — 영상 프레임(ffmpeg) + 소리(ffplay)

    spawn 은 검사용으로 갈아 끼울 수 있습니다: spawn(cmd, **kw) → Popen 같은 객체
    (stdout·poll·terminate·kill·wait 를 쓰고, stdout 은 .read(n) 이 있는 객체)
    """

    def __init__(self, spawn=None, clock=None, log=None):
        self.spawn = spawn or (lambda cmd, **kw: subprocess.Popen(cmd, **kw))
        self.clock = clock or time.monotonic
        self.log = log
        self._video = None
        self._audio = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = deque(maxlen=16)    # [(번호, bytes)] — 잠깐 쌓아 두고 때에 맞춰 꺼냅니다
        self._frames = 0
        self._size = (0, 0)
        self._start_at = 0.0
        self._t0 = 0.0
        self._dur = 0.0
        self._fps = DEFAULT_FPS
        self._last_shown = -1
        self._eof = False
        self.error = None
        self.audio = False

    # ------------------------------------------------------------ 시작
    def start(self, ffmpeg, video, start, dur, size, fps=DEFAULT_FPS, ffplay=None,
              audio=True):
        """그 대역 재생을 시작합니다 → {'방법','크기','초당','길이','시작','소리'}"""
        self.stop()
        if not ffmpeg:
            raise RuntimeError("ffmpeg 가 없어 미리보기를 재생할 수 없습니다")
        video = Path(str(video))
        if not video.is_file():
            raise RuntimeError(f"영상 파일을 찾지 못했습니다: {video}")
        w, h = int(size[0]), int(size[1])
        self._size = (w, h)
        self._fps = max(MIN_FPS, min(MAX_FPS, float(fps or DEFAULT_FPS)))
        self._t0 = max(0.0, float(start))
        self._dur = max(MIN_DUR, float(dur))
        self._frames = 0
        self._last_shown = -1
        self._eof = False
        self.error = None
        self._stop.clear()
        with self._lock:
            self._latest.clear()
        cmd = video_cmd(ffmpeg, video, self._t0, self._dur, (w, h), self._fps)
        try:
            self._video = self.spawn(cmd, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL,
                                     stdin=subprocess.DEVNULL, creationflags=NOWIN)
        except Exception as e:
            raise RuntimeError(f"미리보기 재생을 시작하지 못했습니다: {e}")
        self.audio = False
        if audio and ffplay:
            try:
                self._audio = self.spawn(audio_cmd(ffplay, video, self._t0, self._dur),
                                         stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL,
                                         stdin=subprocess.DEVNULL, creationflags=NOWIN)
                self.audio = True
            except Exception as e:
                self._audio = None
                if self.log:
                    self.log(f"  · 소리 없이 재생합니다 (ffplay 실행 실패: {e})")
        self._start_at = self.clock()
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        if self.log:
            self.log(f"  · 미리보기 재생: {self._t0:.1f}초부터 {self._dur:.1f}초 "
                     f"· {w}×{h} · 초당 {self._fps:g}장"
                     + ("" if self.audio else " · 소리 없음"))
        return {"방법": "앱 안 재생", "크기": (w, h), "초당": self._fps,
                "길이": self._dur, "시작": self._t0, "소리": self.audio}

    # ------------------------------------------------------------ 프레임 받기
    def _pump(self):
        proc = self._video
        if proc is None or getattr(proc, "stdout", None) is None:
            return
        w, h = self._size
        need = max(1, w * h * 3)
        n = 0
        try:
            while not self._stop.is_set():
                # 파이프 read() 는 '지금 있는 만큼'만 돌려줍니다 — 한 장을 다 채워 읽습니다
                buf = bytearray()
                while len(buf) < need:
                    chunk = proc.stdout.read(need - len(buf))
                    if not chunk:
                        break
                    buf.extend(chunk)
                if len(buf) < need:
                    break
                n += 1
                with self._lock:
                    self._latest.append((n - 1, bytes(buf)))
        except Exception as e:
            self.error = str(e)
        finally:
            self._eof = True

    def poll(self):
        """새 프레임이 있으면 (번호, bytes) — 없거나 아직 이르면 None

        ffmpeg 가 실시간(-re)보다 조금 빨리 내놓아도, **경과 시간에 맞는 프레임**만
        하나씩 꺼냅니다. 밀린 프레임은 버려 소리와 어긋나지 않게 합니다.
        """
        want = self.elapsed() * self._fps
        with self._lock:
            while self._latest:
                idx, buf = self._latest[0]
                if idx <= self._last_shown:        # 이미 보여 준 프레임
                    self._latest.popleft()
                    continue
                if idx <= want + 0.5:              # 지금 보여 줄 차례
                    self._latest.popleft()
                    self._last_shown = idx
                    return idx, buf
                break                              # 아직 이르다
        return None

    def elapsed(self):
        return max(0.0, self.clock() - self._start_at) if self._start_at else 0.0

    def done(self):
        """영상이 끝났는가 (프로세스 종료 또는 대역 끝)"""
        if self._vid_done():
            return True
        return bool(self._eof and self.elapsed() >= self._dur)

    def _vid_done(self):
        try:
            return self._video is not None and self._video.poll() is not None
        except Exception:
            return True

    def state(self):
        return {"재생중": self.is_running(), "크기": self._size, "초당": self._fps,
                "시작": self._t0, "길이": self._dur, "소리": self.audio,
                "프레임": self._last_shown + 1, "끝": self.done(), "오류": self.error}

    def is_running(self):
        if self._video is None:
            return False
        if self._stop.is_set():
            return False
        return not self._vid_done() or bool(self._latest)

    # ------------------------------------------------------------ 정지
    def stop(self):
        """재생을 끝내고 자원을 정리합니다 → 멈췄으면 True"""
        had = self._video is not None or self._audio is not None
        self._stop.set()
        for name in ("_audio", "_video"):
            proc = getattr(self, name)
            setattr(self, name, None)
            if proc is None:
                continue
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
            except Exception:
                pass
            try:
                stream = getattr(proc, "stdout", None)
                if stream is not None and hasattr(stream, "close"):
                    stream.close()
            except Exception:
                pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            try:
                thread.join(timeout=1.5)
            except Exception:
                pass
        with self._lock:
            self._latest.clear()
        self._start_at = 0.0
        return had


def frame_image(buf, size):
    """raw RGB bytes → PIL.Image (화면 그리기용) — PIL 이 없으면 None"""
    try:
        from PIL import Image
    except Exception:
        return None
    w, h = int(size[0]), int(size[1])
    if not buf or len(buf) < w * h * 3:
        return None
    return Image.frombytes("RGB", (w, h), bytes(buf[:w * h * 3]))
