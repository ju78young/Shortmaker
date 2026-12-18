# -*- coding: utf-8 -*-
"""녹화 중 실시간 화면·얼굴 분석 — MKV 가 커지는 동안 미리 2fps rows 를 쌓습니다 (v2.3.0)

왜
  녹화가 끝난 뒤에야 얼굴·화면을 훑으면 30분 녹화에 몇 분이 걸립니다.
  OBS 가 쓰고 있는 MKV·TS·분할 MP4 는 쓰는 동안에도 앞부분을 읽을 수 있으니,
  실시간 받아쓰기(live_stt)와 나란히 30초씩 잘라 **화면(스튜디오·파란 단신)** 과
  **아나운서 얼굴** rows 를 미리 만들어 둡니다. 녹화가 끝나면 남은 끝부분만 마저
  훑어 find_articles / find_auto_segments 에 그대로 넘깁니다 → 녹화 뒤 재스캔 0.

어떻게 (live_stt 와 같은 방식 · 같은 파일 성장 판정)
  · 파일 크기를 2초마다 보고, 커지고 있으면 = 녹화 중.
  · 아직 쓰이는 중일 수 있는 끝부분 LAG(2.5초)는 남겨 두고 그 앞까지 30초씩 훑습니다.
  · 크기가 SETTLE(4초) 동안 그대로면 녹화가 끝난 것으로 보고 남은 끝부분까지 마저 훑습니다.
  · 화면 rows = studio_detect.classify_frame 결과 [(시각, {'studio','단신','비율','리포트앵커',...})]
  · 얼굴 rows = face_anchor.scan_frames 결과 [(시각, 있음, 유사도)] — 등록 얼굴·엔진이 있을 때만
  · ffmpeg 자식은 studio_detect.child_kwargs() 로 낮은 우선순위(nice 5 / BELOW_NORMAL) — OBS·화면과 경합 최소
  · 읽다 실패하거나 끝까지 못 훑었으면 result()['ok']=False → 부른 쪽이 녹화 뒤 일반 스캔으로 폴백

자세한 사용
    lv = LiveVideoAnalyzer(path, ffmpeg, S, ffprobe=ffprobe, log=print)
    lv.start()
    ...                         # 녹화가 끝나면
    res = lv.wait_result(120)   # {'ok', '얼굴rows', '스튜디오rows', '커버리지', '영상', ...}
"""
from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import shorts_maker as sm
import live_stt

CHUNK = 30.0            # 한 번에 훑는 길이(초)
LAG = 2.5               # 아직 쓰이는 중일 수 있는 끝부분 여유(초)
POLL = 2.0              # 파일 크기를 다시 보는 간격(초)
SETTLE = 4.0            # 크기가 이 시간 동안 그대로면 녹화 끝
MIN_BYTES = 128 * 1024  # 이보다 작으면 아직 시작도 안 한 파일
SCAN_FPS = 2.0          # 화면(스튜디오·단신) 스캔 간격(초당 장) — combo_context 와 같은 값
MIN_USABLE = 8.0        # 아직 자라는 파일에서 한 토막으로 훑을 최소 길이(초)
MAX_FAILS = 5           # 연달아 이만큼 읽지 못하면 실시간 분석을 그만두고 폴백


class LiveVideoAnalyzer(threading.Thread):
    """녹화 중인 파일을 30초씩 미리 훑어 얼굴·화면 rows 를 쌓는 스레드 (v2.3.0)"""

    def __init__(self, path, ffmpeg, S, on_progress=None, log=None, stop=None,
                 chunk=CHUNK, lag=LAG, poll=POLL, settle=SETTLE, ffprobe=None,
                 base=None, detector=None, embedder=None, refs=None,
                 face=True, studio=True, elapsed_grace=10.0):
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
        self.growth = live_stt.Growth(path, poll=poll, settle=settle)
        # 설정 — 스캔 간격 · 스튜디오 기준 · 얼굴 기준 (find_articles 와 같은 값)
        try:
            import landscape_maker as lm
            self.cfg = lm.analysis_config(self.S)
            self.face_engine, self.face_thr, self.face_comp = lm.face_setup(self.cfg, base)
        except Exception:
            self.cfg = {}
            self.face_engine, self.face_thr, self.face_comp = None, 0.42, 0.35
        self.fps = max(1.0, float(self.cfg.get("얼굴스캔간격") or SCAN_FPS))
        self.scan_fps = SCAN_FPS
        self.min_share = float(self.cfg.get("스튜디오비중") or 0.5)
        # 복합 판단을 켰을 때만 보조 기준까지 '있음'으로 (fa.scan · face_only_find 와 같은 규칙)
        self.face_companion = (self.face_comp if self.cfg.get("복합판단", True) else None)
        self.base = base
        self.detector = detector
        self.embedder = embedder
        self.refs = list(refs) if refs is not None else None
        self.want_face = bool(face)
        self.want_studio = bool(studio)
        self.elapsed_grace = float(elapsed_grace)
        # 결과
        self.face_rows = []        # [(시각, 아나운서인가, 유사도)]
        self.studio_rows = []      # [(시각, {'studio','단신','비율','리포트앵커',...})]
        self.pos = 0.0             # 여기까지 훑음
        self.chunks = 0
        self.frames = 0
        self.note = ""
        self.error = ""
        self.face_active = False
        self.face_ok = False
        self.studio_ok = False
        self._face_error = ""
        self._sd = None
        self._fa = None
        self._prev_rgb = None
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._last_report = 0.0
        self._fail = 0

    # ---------------------------------------------------------- 바깥에서 보는 값
    def done(self):
        return self._done.is_set()

    def wait(self, timeout=180.0):
        self._done.wait(max(0.0, float(timeout)))
        return self.result()

    def wait_result(self, timeout=180.0):
        return self.wait(timeout)

    def rows_now(self):
        with self._lock:
            return list(self.face_rows), list(self.studio_rows)

    def state(self):
        return {"pos": round(self.pos, 2), "rows": len(self.studio_rows),
                "face": len(self.face_rows), "chunks": self.chunks,
                "frames": self.frames, "note": self.note, "error": self.error}

    def describe(self):
        return (f"{sm.fmt_time(self.pos)}까지 · 화면 {len(self.studio_rows)}줄"
                + (f" · 얼굴 {len(self.face_rows)}줄" if self.face_rows else "")
                + (f" · {self.note}" if self.note else ""))

    def result(self):
        """녹화 뒤 넘길 결과 — 완성되지 않았으면 ok=False (부른 쪽이 일반 스캔으로 폴백)"""
        with self._lock:
            face = list(self.face_rows)
            studio = list(self.studio_rows)
        total = 0.0
        try:
            total = float(live_stt.media_seconds(self.ffprobe, self.path) or 0.0)
        except Exception:
            total = 0.0
        ok = not self.error
        if self.frames <= 0:
            ok = False
        if self.face_active and not self.face_ok:
            ok = False                       # 얼굴을 훑겠다고 했는데 실패 → 다시 훑게
        if total > 1.0 and self.pos < total - max(1.0, 2.0 / max(1.0, self.scan_fps)):
            ok = False                       # 끝까지 못 훑음 → 다시 훑게
        return {"ok": bool(ok),
                "얼굴rows": (face if (ok and face and self.face_active) else None),
                "스튜디오rows": (studio if (ok and studio) else None),
                "커버리지": round(self.pos, 2), "영상": round(total, 2),
                "얼굴활성": bool(self.face_active), "얼굴오류": self._face_error,
                "화면간격": self.scan_fps, "얼굴간격": self.fps,
                "chunks": self.chunks, "frames": self.frames,
                "note": self.note, "error": self.error}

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

    # ---------------------------------------------------------- 준비
    def _setup(self):
        try:
            import studio_detect as sd
            self._sd = sd
            self.studio_ok = bool(self.want_studio)
        except Exception as e:
            self.studio_ok = False
            self.note = f"화면 분석 모듈을 불러오지 못했습니다 ({e})"
        if not self.want_face:
            return
        try:
            import face_anchor as fa
            self._fa = fa
            refs = self.refs if self.refs is not None else fa.reference_embeddings(
                self.base, self.face_engine)
            if not refs:
                self.note = (self.note + " · " if self.note else "") + "등록한 얼굴이 없어 화면만 분석"
                self.log("  · 아나운서 얼굴이 등록되지 않아 실시간 화면(스튜디오·단신) 분석만 합니다")
                return
            try:
                st = fa.engine_state(self.base)
            except Exception:
                st = {"준비": True}
            if isinstance(st, dict) and st.get("준비") is False:
                self.note = (self.note + " · " if self.note else "") + "얼굴 엔진 미준비 — 화면만 분석"
                self.log("  · 얼굴 인식 엔진이 준비되지 않아 실시간 화면 분석만 합니다")
                return
            self.refs = list(refs)
            if self.detector is None:
                self.detector = fa.make_detector(self.base, engine=self.face_engine)
            if self.embedder is None:
                self.embedder = fa.make_embedder(self.base, engine=self.face_engine)
            self.face_active = True
            self.face_ok = True
        except Exception as e:
            self._face_error = str(e)
            self.face_active = False
            self.note = (self.note + " · " if self.note else "") + f"얼굴 준비 실패 ({e}) — 화면만 분석"
            self.log(f"  · 실시간 얼굴 분석을 준비하지 못했습니다: {e} — 화면 분석만 합니다")

    # ---------------------------------------------------------- 프레임 뽑기 (녹화 중 파일도 부분 읽기 허용)
    def _grab(self, a, dur, timeout=None):
        """[a, a+dur] 을 초당 scan_fps 장으로 → [(시각, rgb)] — 잘린 끝부분은 버리고 완성된 프레임만"""
        sd = self._sd
        if sd is None or not self.ffmpeg:
            return []
        w, h = int(sd.W), int(sd.H)
        frame_size = w * h * 3
        hw = sd.hwaccel_args(self.ffmpeg, self.path, a, size=(w, h))

        def _cmd(hw_args):
            return [str(self.ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
                    *hw_args, "-ss", f"{float(a):.3f}", "-t", f"{float(dur):.3f}",
                    "-i", str(self.path), "-an",
                    "-vf", f"fps={self.scan_fps:g},scale={w}:{h}",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

        to = float(timeout) if timeout else max(60.0, float(dur) * 3.0 + 30.0)
        try:
            r = subprocess.run(_cmd(hw), capture_output=True, timeout=to,
                               **sd.child_kwargs())
        except Exception:
            return []
        buf = r.stdout or b""
        if (r.returncode != 0 or not buf) and hw:
            # 가속이 안 되면 그 영상은 소프트웨어로 기억하고 바로 다시 (studio_detect 와 같은 규칙)
            try:
                sd._hw_failed(self.path, (w, h))
            except Exception:
                pass
            try:
                r = subprocess.run(_cmd([]), capture_output=True, timeout=to,
                                   **sd.child_kwargs())
            except Exception:
                return []
            buf = r.stdout or b""
        if not buf:
            return []
        n = len(buf) // frame_size
        if n <= 0:
            return []
        np = sd._np()
        out = []
        for i in range(n):
            raw = buf[i * frame_size:(i + 1) * frame_size]
            img = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
            out.append((round(float(a) + i / float(self.scan_fps), 3), img))
        return out

    # ---------------------------------------------------------- 한 토막
    def _append(self, frames, advance=None):
        """프레임 목록 → 화면 rows · 얼굴 rows 누적 (같은 시각은 한 번만)

        v2.3.0 — rows·frames·pos·chunks 를 한 잠금 안에서 한꺼번에 반영합니다.
                 (state() 가 rows 는 보이는데 pos 는 아직 0 인 중간 상태를 읽지 않게)
        """
        sd, fa = self._sd, self._fa
        with self._lock:
            last_t = float(self.studio_rows[-1][0]) if self.studio_rows else -1.0
            last_f = float(self.face_rows[-1][0]) if self.face_rows else -1.0
        new_studio, new_face = [], []
        if self.studio_ok and sd is not None:
            for t, rgb in frames:
                if float(t) <= last_t + 1e-6:
                    continue
                try:
                    r = sd.classify_frame(rgb, self._prev_rgb, min_share=self.min_share)
                except Exception:
                    r = {"studio": False, "score": 0.0, "단신": False, "비율": 0.0}
                r["리포트앵커"] = bool(r.get("studio")) and not bool(r.get("단신"))
                new_studio.append((float(t), r))
                self._prev_rgb = rgb
                last_t = float(t)
        if self.face_ok and self.face_active and fa is not None and self.refs:
            try:
                rows = fa.scan_frames(
                    frames, refs=self.refs, detector=self.detector, embedder=self.embedder,
                    threshold=self.face_thr, base=self.base, companion=self.face_companion,
                    engine=self.face_engine)
            except Exception as e:
                self.face_ok = False
                self._face_error = str(e)
                self.log(f"  ※ 실시간 얼굴 분석을 멈춥니다: {e} — 녹화가 끝나면 다시 훑습니다")
                rows = []
            for row in rows or []:
                try:
                    t, present, score = float(row[0]), bool(row[1]), float(row[2])
                except Exception:
                    continue
                if t <= last_f + 1e-6:
                    continue
                new_face.append((round(t, 3), present, round(score, 3)))
                last_f = t
        with self._lock:
            if new_studio:
                self.studio_rows.extend(new_studio)
            if new_face:
                self.face_rows.extend(new_face)
            self.frames += len(frames)
            if advance is not None:
                self.pos = round(float(advance), 3)
                self.chunks += 1

    def _consume(self, final=False):
        """지금 파일에서 훑을 수 있는 만큼 훑어 쌓음 → 더 훑을 것이 있었는지"""
        progressed = False
        while not self.stop() and not self.error:
            want = self.chunk if not final else 7200.0
            frames = self._grab(self.pos, want, timeout=(None if not final else 1200.0))
            if not frames:
                if final:
                    break
                # 녹화 중인 파일은 쓰는 순간에 잠깐 못 읽을 수 있습니다 — 포기하지 않고 다음 poll 에 다시.
                #   끝까지 못 훑었으면 result()['ok']=False → 녹화 뒤 일반 스캔으로 폴백합니다.
                self._fail += 1
                if self._fail == MAX_FAILS:
                    self.note = "녹화 중인 파일을 잠깐 읽지 못해 다시 시도합니다"
                break
            self._fail = 0
            got = len(frames) / float(self.scan_fps)
            if final:
                commit = frames
            elif got >= self.chunk - 0.05:
                # 가득 찬 토막 — 그대로
                n = int(round(self.chunk * self.scan_fps))
                commit = frames[:n]
            else:
                # 아직 끝이 자라는 중 — 끝부분 여유(LAG)를 남기고 그 앞까지만
                usable = got - self.lag
                if usable < max(MIN_USABLE, self.chunk * 0.4):
                    break
                n = int(usable * self.scan_fps)
                commit = frames[:n]
            if not commit:
                break
            self._append(commit, advance=self.pos + len(commit) / float(self.scan_fps))
            progressed = True
            self._report()
            if final:
                break
            # 파일이 요청보다 짧았으면 다음 poll 에서 이어서 (더 읽을 것 있었음)
            if len(frames) < int(round(self.chunk * self.scan_fps)) - 1:
                break
        return progressed

    # ---------------------------------------------------------- 실행
    def run(self):
        try:
            self._run()
        except Exception as e:
            self.error = str(e)
            self.log(f"  ※ 실시간 화면 분석을 마치지 못했습니다: {e}")
        finally:
            self._report(force=True)
            self._done.set()

    def _run(self):
        self.growth.sample()
        if self.growth.size < MIN_BYTES:
            for _ in range(int(30 / max(0.5, self.poll))):     # 파일이 생길 때까지 조금 기다림
                if self.stop():
                    return
                time.sleep(self.poll)
                if self.growth.sample()["size"] >= MIN_BYTES:
                    break
        self._setup()
        self.log(f"  ▶ 실시간 화면 분석 시작: {self.path.name} — 녹화 중 미리 화면·얼굴을 "
                 f"훑습니다 ({self.chunk:g}초씩 · 끝 {self.lag:g}초는 남겨 둠)")
        idle = 0
        seen_growth = False
        grace = time.time() + max(self.growth.settle * 1.5, self.poll * 3)
        while not self.stop() and not self.error:
            info = self.growth.sample()
            if info["grew"]:
                seen_growth = True
            if info["size"] > 0:
                self._consume()
            self._report()
            if self.error:
                break
            # 크기가 SETTLE 동안 그대로 → 녹화 끝
            if not info["growing"] and time.time() >= grace \
                    and (seen_growth or info["elapsed"] > self.elapsed_grace):
                break
            if self._fail >= 3 and info["size"] == 0:
                break
            if info["grew"]:
                idle = 0
            else:
                idle += 1
                if idle > int(600 / max(1.0, self.poll)):
                    self.note = "파일이 더 커지지 않아 마칩니다"
                    break
            time.sleep(self.poll)
        if not self.stop() and not self.error:
            self._consume(final=True)
        self._report(force=True)
        total = live_stt.media_seconds(self.ffprobe, self.path)
        tail = f" · 영상 {sm.fmt_time(total)}" if total else ""
        self.log(f"  ✓ 실시간 화면 분석 끝: {self.path.name} — {sm.fmt_time(self.pos)}까지 · "
                 f"화면 {len(self.studio_rows)}줄 · 얼굴 {len(self.face_rows)}줄{tail}")


def live_video_session(path, ffmpeg, S, on_progress=None, log=None, stop=None,
                       ffprobe=None, **kw):
    """LiveVideoAnalyzer 를 만들어 바로 시작 — (스레드)"""
    lv = LiveVideoAnalyzer(path, ffmpeg, S, on_progress=on_progress, log=log,
                           stop=stop, ffprobe=ffprobe, **kw)
    lv.start()
    return lv
