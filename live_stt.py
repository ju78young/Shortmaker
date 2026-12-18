# -*- coding: utf-8 -*-
"""녹화 중 실시간 받아쓰기 — OBS 가 파일을 쓰는 동안 미리 받아적습니다 (v1.5.6)

왜: 지금까지는 녹화가 **끝나고** 파일이 다 쓰인 뒤에야 음성 인식을 시작해서,
    30분 녹화면 분석·자르기가 몇 분씩 늦었습니다. 이제는 파일이 커지는 동안
    30초씩 미리 받아적어 두었다가, 녹화가 끝나면 **남은 몇 초만** 마저 읽고
    곧바로 기사 매칭 → 구간 자르기로 넘어갑니다.

어떻게 (외부 라이브러리 없이 — ffmpeg + 지금 쓰는 음성 엔진 그대로)
  · 파일 크기·수정시각을 2초마다 봅니다. 커지고 있으면 = **녹화 중**.
  · 아직 쓰이는 중일 수 있는 **끝부분 2.5초는 남겨 두고** 그 앞까지만 30초씩 잘라 받아씁니다
    (잘린 파일 끝을 읽다 실패하지 않도록).
  · 크기가 SETTLE(4초) 동안 그대로면 녹화가 끝난 것으로 보고 남은 끝부분까지 마저 읽습니다.
  · 받아쓴 낱말은 [(시작, 끝, 글자)] 로 쌓아 두었다가 기사 매칭에 그대로 넘깁니다.

어떤 녹화 형식이 되나
  · **MKV** — 가장 좋습니다 (OBS 기본 · 쓰는 중에도 읽힘)
  · **TS** — 됩니다
  · **분할 MP4(fragmented)** — 됩니다
  · 보통 MP4(moov 가 끝에 있음) — 녹화가 끝나야만 읽힙니다. 그래서 OBS 에서
    '출력 → 녹화 → 형식' 을 **mkv** 로 두는 것을 권합니다(설정.ini 에 안내).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

import shorts_maker as sm

LIVE_EXT = {".mkv", ".ts", ".mp4", ".mov", ".m4v", ".webm", ".avi", ".mts", ".mpg", ".mpeg"}
CHUNK = 30.0            # 한 번에 받아쓰는 길이(초)
LAG = 2.5               # 아직 쓰이는 중일 수 있는 끝부분 여유(초)
POLL = 2.0              # 파일 크기를 다시 보는 간격(초)
SETTLE = 4.0            # 크기가 이 시간 동안 그대로면 녹화 끝
MIN_BYTES = 128 * 1024  # 이보다 작으면 아직 시작도 안 한 파일
NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

# 녹화 형식 안내 (화면·기록·사용법에 같은 말로)
FORMAT_HINT = ("녹화 형식은 OBS 에서 '출력 → 녹화 → 녹화 형식' 을 **mkv** 로 두면 "
               "녹화 중에도 읽어 바로 분석합니다 (ts·분할 mp4 도 됩니다). "
               "보통 mp4 는 녹화가 끝난 뒤에만 읽을 수 있습니다.")


def file_size(path):
    try:
        return int(Path(path).stat().st_size)
    except OSError:
        return 0


def wav_seconds(path):
    """WAV 길이(초) — 없거나 깨졌으면 0"""
    try:
        with wave.open(str(path), "rb") as w:
            rate = w.getframerate() or 16000
            return float(w.getnframes()) / float(rate)
    except Exception:
        return 0.0


def media_seconds(ffprobe, path):
    """영상 길이(초) — 녹화 중이라 아직 모르면 None"""
    if not ffprobe:
        return None
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, creationflags=NOWIN, timeout=20)
        v = float((r.stdout or "0").strip().splitlines()[0])
        return v if v > 0.05 else None
    except Exception:
        return None


class Growth:
    """파일이 커지고 있는지 재는 자 — (크기, 마지막으로 커진 시각, 처음 본 시각)"""

    def __init__(self, path, poll=POLL, settle=SETTLE):
        self.path = Path(path)
        self.poll = float(poll)
        self.settle = float(settle)
        self.size = 0
        self.started = time.time()
        self.last_change = time.time()
        self.first_size = None

    def sample(self):
        """한 번 재기 → {'size','grew','growing','stable_for','elapsed'}"""
        now = time.time()
        size = file_size(self.path)
        grew = size != self.size
        if grew:
            self.size = size
            self.last_change = now
        if self.first_size is None and size > 0:
            self.first_size = size
        stable_for = now - self.last_change
        return {"size": size, "grew": bool(grew), "elapsed": now - self.started,
                "stable_for": stable_for,
                "growing": bool(stable_for < self.settle)}


class LiveTranscriber(threading.Thread):
    """녹화 중인 파일을 30초씩 미리 받아쓰는 스레드 (v1.5.6)

    쓰는 법
        lt = LiveTranscriber(path, ffmpeg, S, on_progress=cb, log=print)
        lt.start()
        ...
        words = lt.wait(120)      # 녹화가 끝나면 남은 끝부분까지 읽고 멈춤
    """

    def __init__(self, path, ffmpeg, S, on_progress=None, log=None, stop=None,
                 chunk=CHUNK, lag=LAG, poll=POLL, settle=SETTLE, tmp=None,
                 ffprobe=None):
        super().__init__(daemon=True)
        self.path = Path(path)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.S = dict(S or {})
        self.on_progress = on_progress
        self.log = log or (lambda _m: None)
        self.stop = stop or (lambda: False)
        self.chunk = float(chunk)
        self.lag = float(lag)
        self.poll = float(poll)
        self.growth = Growth(path, poll=poll, settle=settle)
        self._own_tmp = tmp is None
        self.tmp = Path(tmp) if tmp else Path(tempfile.mkdtemp(prefix="shortmaker_live_"))
        if self._own_tmp:
            # v2.1.9 — 창을 닫을 때 스레드가 못 지운 임시폴더도 지울 수 있게 기억해 둡니다
            try:
                sm.register_tempdir(self.tmp)
            except Exception:
                pass
        self.words = []
        self.pos = 0.0            # 여기까지 받아쓰기 완료
        self.audio_sec = 0.0      # 지금까지 확인된 소리 길이
        self.chunks = 0
        self.note = ""
        self.error = ""
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._last_report = 0.0
        self._fail = 0

    # ---------------------------------------------------------- 바깥에서 보는 값
    def done(self):
        return self._done.is_set()

    def wait(self, timeout=180.0):
        """끝날 때까지(녹화 종료 + 남은 끝부분) 기다렸다가 낱말 목록"""
        self._done.wait(max(0.0, float(timeout)))
        return self.words_now()

    def words_now(self):
        with self._lock:
            return list(self.words)

    def state(self):
        return {"pos": round(self.pos, 2), "audio": round(self.audio_sec, 2),
                "words": len(self.words), "chunks": self.chunks, "note": self.note,
                "error": self.error}

    def describe(self):
        """화면·기록용 한 줄 — '04:30까지 · 누적 512단어'"""
        return (f"{sm.fmt_time(self.pos)}까지 · 누적 {len(self.words)}단어"
                + (f" · {self.note}" if self.note else ""))

    # ---------------------------------------------------------- 안
    def _report(self, force=False):
        now = time.time()
        if not force and (now - self._last_report) < 1.0:
            return
        self._last_report = now
        if not self.on_progress:
            return
        try:
            self.on_progress(self.state())
        except Exception:
            pass

    def _grab(self, pos, dur, out):
        """[pos, pos+dur] 소리를 WAV 로 — 실제로 들어 있는 길이를 돌려줌"""
        try:
            if out.exists():
                out.unlink()
        except OSError:
            pass
        try:
            ok = sm.extract_audio(self.ffmpeg, self.path, out, start=pos, dur=dur)
        except Exception:
            ok = False
        if not ok:
            return 0.0
        return wav_seconds(out)

    def _say(self, pos, dur, wav):
        """한 토막 받아쓰기 → 누적. 성공하면 True"""
        sub = self.S
        if not sub:
            return False
        try:
            part = sm.transcribe(self.ffmpeg, self.path, 0.0, dur, self.tmp, dict(sub),
                                 wav=wav, fast=True) or []
        except Exception as e:
            self.note = f"받아쓰기 실패 ({e})"
            self.log(f"  ※ 실시간 받아쓰기 실패: {e}")
            return False
        with self._lock:
            self.words += [(float(a) + pos, float(b) + pos, t) for a, b, t in part]
            self.words.sort(key=lambda w: w[0])
        self.chunks += 1
        return True

    def _consume(self, final=False):
        """지금 파일에서 받아쓸 수 있는 만큼 받아씀 → 더 읽을 것이 있었는지"""
        progressed = False
        big = self.chunk if not final else 3600.0
        while not self.stop():
            got = self._grab(self.pos, big, self.tmp / f"live_{int(self.pos * 10)}.wav")
            if got <= 0.05:
                self._fail += 1
                break
            self._fail = 0
            self.audio_sec = max(self.audio_sec, self.pos + got)
            if final:
                if got >= 1.0:
                    if self._say(self.pos, got, self.tmp / f"live_{int(self.pos * 10)}.wav"):
                        self.pos += got
                        progressed = True
                break
            if got >= self.chunk - 0.05:                 # 가득 찬 토막 — 그대로 받아씀
                if not self._say(self.pos, self.chunk,
                                 self.tmp / f"live_{int(self.pos * 10)}.wav"):
                    break
                self.pos += self.chunk
                progressed = True
                continue
            # 아직 끝이 자라고 있는 중 — 끝부분 여유를 남기고 그 앞까지만
            usable = got - self.lag
            if usable >= max(8.0, self.chunk * 0.4):
                if self._say(self.pos, usable, self.tmp / f"live_{int(self.pos * 10)}.wav"):
                    self.pos += usable
                    progressed = True
            break
        return progressed

    def run(self):
        try:
            self._run()
        except Exception as e:                      # 어떤 실패도 조용히 끝나지 않게
            self.error = str(e)
            self.log(f"  ※ 실시간 받아쓰기를 마치지 못했습니다: {e}")
        finally:
            self._report(force=True)
            self._cleanup()
            self._done.set()

    def _cleanup(self):
        '''이 스레드가 만든 임시 폴더(WAV 조각)를 지웁니다 — 사용자 폴더에 쌓이지 않게'''
        if not getattr(self, "_own_tmp", False):
            return
        try:
            shutil.rmtree(self.tmp, ignore_errors=True)
        except Exception:
            pass
        try:
            sm.unregister_tempdir(self.tmp)
        except Exception:
            pass

    def _run(self):
        self.growth.sample()
        if self.growth.size < MIN_BYTES:
            for _ in range(int(30 / max(0.5, self.poll))):     # 파일이 생길 때까지 조금 기다림
                if self.stop():
                    return
                time.sleep(self.poll)
                if self.growth.sample()["size"] >= MIN_BYTES:
                    break
        self.log(f"  ▶ 실시간 받아쓰기 시작: {self.path.name} — 녹화 중 미리 받아적습니다 "
                 f"(30초씩 · 끝 {self.lag:g}초는 남겨 둠)")
        idle = 0
        seen_growth = False
        grace = time.time() + max(self.growth.settle * 1.5, self.poll * 3)
        while not self.stop():
            info = self.growth.sample()
            if info["grew"]:
                seen_growth = True
            if info["size"] > 0:
                self._consume()
            self._report()
            # 크기가 SETTLE 동안 그대로 → 녹화 끝.
            #   단, 시작하자마자(잠금만 풀린 파일 등) 바로 끝내지 않도록 잠깐은 기다립니다.
            if not info["growing"] and time.time() >= grace \
                    and (seen_growth or info["elapsed"] > 10.0):
                break
            if self._fail >= 3 and info["size"] == 0:
                break
            if info["grew"]:
                idle = 0
            else:
                idle += 1
                if idle > int(600 / max(1.0, self.poll)):   # 10분 넘게 안 커지면 포기
                    self.note = "파일이 더 커지지 않아 마칩니다"
                    break
            time.sleep(self.poll)
        # 마지막 — 남은 끝부분까지 (여기서는 여유를 두지 않음)
        if not self.stop():
            self._consume(final=True)
        self._report(force=True)
        total = media_seconds(self.ffprobe, self.path)
        tail = (f" · 영상 {sm.fmt_time(total)}" if total else "")
        self.log(f"  ✓ 실시간 받아쓰기 끝: {self.path.name} — "
                 f"{sm.fmt_time(self.pos)}까지 · 누적 {len(self.words)}단어{tail}")


def live_session(path, ffmpeg, S, on_progress=None, log=None, stop=None, ffprobe=None):
    """LiveTranscriber 를 만들어 바로 시작 — (스레드, 안내문)"""
    lt = LiveTranscriber(path, ffmpeg, S, on_progress=on_progress, log=log, stop=stop,
                         ffprobe=ffprobe)
    lt.start()
    return lt


def merge_tail(words, extra, from_sec):
    """미리 받아쓴 낱말 + 마지막에 다시 읽은 낱말 → 시간 순 (겹치는 앞부분은 새 것만)"""
    rows = [tuple(w) for w in (words or []) if float(w[0]) < float(from_sec) - 0.05]
    rows += [tuple(w) for w in (extra or [])]
    rows.sort(key=lambda w: float(w[0]))
    return rows
