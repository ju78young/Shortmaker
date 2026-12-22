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
  · 크기가 SETTLE(4초) 동안 그대로면 녹화가 끝난 것으로 보고, **안전 대기(END_CONFIRM)** 를
    한 번 더 지켜본 뒤에야 마칩니다. 그 사이 파일이 다시 커지면 이어서 훑습니다.
  · 화면 rows = studio_detect.classify_frame 결과 [(시각, {'studio','단신','비율','리포트앵커',...})]
  · 얼굴 rows = face_anchor.scan_frames 결과 [(시각, 있음, 유사도)] — 등록 얼굴·엔진이 있을 때만
  · ffmpeg 자식은 studio_detect.child_kwargs() 로 낮은 우선순위(nice 5 / BELOW_NORMAL) — OBS·화면과 경합 최소
  · 읽다 실패하거나 끝까지 못 훑었으면 result()['ok']=False → 부른 쪽이 녹화 뒤 일반 스캔으로 폴백

v2.3.1 — 안정성
  · 최종 분석도 **30초 청크**로 나눠 읽습니다. 한 번에 7200초를 받아 메모리에 쌓지 않습니다.
  · 한 청크를 다 쓴 뒤 프레임을 바로 놓아줍니다 (피크 메모리 = 청크 하나 분량).
  · 완료 상태를 running / completed / cancelled / failed / incomplete 로 나눠 돌려줍니다.
    대기 시간 초과(timeout)는 정상 완료가 아니고, 미분석 시간대가 남으면 ok=False 입니다.
  · 취소(또는 창 닫기)하면 돌고 있는 ffmpeg 도 바로 끊고, 취소된 분석은 결과를 쓰지 않습니다.
  · 화면 분류 예외와 얼굴 실패는 따로 셉니다 — 얼굴만 실패하면 화면 분석 결과는 그대로 씁니다.
  · HW 디코딩이 실패하면 SW 로 다시 읽고(hw폴백), 어느 쪽인지 결과에 남깁니다.

자세한 사용
    lv = LiveVideoAnalyzer(path, ffmpeg, S, ffprobe=ffprobe, log=print)
    lv.start()
    ...                         # 녹화가 끝나면
    res = lv.wait_result(120)   # {'ok', '상태', '얼굴rows', '스튜디오rows', '커버리지', '영상', ...}
"""
from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path

import shorts_maker as sm
import live_stt

CHUNK = 30.0            # 한 번에 훑는 길이(초)
FINAL_CHUNK = 30.0      # 마지막에 남은 부분도 이 길이씩 나눠 훑습니다 (메모리 상한)
LAG = 2.5               # 아직 쓰이는 중일 수 있는 끝부분 여유(초)
POLL = 2.0              # 파일 크기를 다시 보는 간격(초)
SETTLE = 4.0            # 크기가 이 시간 동안 그대로면 녹화 끝 후보
MIN_BYTES = 128 * 1024  # 이보다 작으면 아직 시작도 안 한 파일
SCAN_FPS = 2.0          # 화면(스튜디오·단신) 스캔 간격(초당 장) — combo_context 와 같은 값
MIN_USABLE = 8.0        # 아직 자라는 파일에서 한 토막으로 훑을 최소 길이(초)
MAX_FAILS = 5           # 연달아 이만큼 읽지 못하면 실시간 분석을 그만두고 폴백
COVER_TOL = 1.0         # 끝 차이 허용 오차(초) — 손상된 마지막 프레임 고려
GRAB_RETRIES = 2        # 최종 분석에서 빈손으로 돌아오면 같은 자리에서 다시 시도
CLASSIFY_FAIL_RATE = 0.05   # 화면 분류 실패가 이 비율 이상이면 화면 분석 오류로 봅니다
CLASSIFY_FAIL_MIN = 3       # 최소 이만큼 실패해야 오류

_PTS_RE = re.compile(r"pts_time:\s*(-?[0-9]+(?:\.[0-9]+)?)")

# 얼굴 상태 — 실패 원인을 구분해서 남깁니다
FACE_OFF = "꺼짐"
FACE_OK = "정상"
FACE_NO_REFS = "등록얼굴없음"
FACE_NO_CV2 = "opencv미설치"
FACE_NO_MODEL = "모델미설치"
FACE_NOT_READY = "엔진미준비"
FACE_INIT_FAIL = "초기화실패"
FACE_INFER_FAIL = "추론실패"
FACE_IMPORT_FAIL = "모듈오류"


def _parse_pts(err):
    """ffmpeg showinfo stderr → 프레임별 pts_time(초) 목록 (없으면 빈 목록)"""
    try:
        text = err.decode("utf-8", "replace") if isinstance(err, (bytes, bytearray)) else str(err or "")
    except Exception:
        return []
    out = []
    for line in text.splitlines():
        if "Parsed_showinfo" not in line or "pts_time:" not in line:
            continue
        m = _PTS_RE.search(line)
        if m:
            try:
                out.append(float(m.group(1)))
            except ValueError:
                pass
    return out


class LiveVideoAnalyzer(threading.Thread):
    """녹화 중인 파일을 30초씩 미리 훑어 얼굴·화면 rows 를 쌓는 스레드 (v2.3.0)"""

    def __init__(self, path, ffmpeg, S, on_progress=None, log=None, stop=None,
                 chunk=CHUNK, lag=LAG, poll=POLL, settle=SETTLE, ffprobe=None,
                 base=None, detector=None, embedder=None, refs=None,
                 face=True, studio=True, elapsed_grace=10.0,
                 final_chunk=None, end_confirm=None, explicit_end=None):
        super().__init__(daemon=True)
        self.path = Path(path)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.S = dict(S or {})
        self.on_progress = on_progress
        self.log = log or (lambda _m: None)
        self.stop = stop or (lambda: False)
        self.chunk = float(chunk)
        self.final_chunk = float(final_chunk) if final_chunk is not None else float(FINAL_CHUNK)
        self.lag = float(lag)
        self.poll = float(poll)
        self.growth = live_stt.Growth(path, poll=poll, settle=settle)
        # 크기가 멈춘 뒤 안전 대기 — 이 동안 다시 커지면 녹화가 이어진 것으로 봅니다
        self.end_confirm = (float(end_confirm) if end_confirm is not None
                            else max(1.5, float(settle)))
        # 명시적 녹화 종료 (콜백 또는 mark_ended()) — 있으면 이걸 먼저 믿습니다
        self.explicit_end = explicit_end if callable(explicit_end) else None
        self._ended = False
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
        self.face_status = FACE_OFF
        self.studio_ok = False
        self.studio_status = "꺼짐"
        self._face_error = ""
        self._studio_error = ""
        self.studio_fail = 0
        self.studio_fail_spans = []
        self._fail_times = []
        self._last_studio_error = ""
        self._studio_fail_logged = False
        self._sd = None
        self._fa = None
        self._prev_rgb = None
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._last_report = 0.0
        self._fail = 0
        # v2.3.1 — 상태·검증
        self._cancel = threading.Event()
        self._proc = None
        self._cancelled = False
        self._eof = False
        self._final_size = None
        self._last_frame_t = None
        self.gaps = []             # [(앞, 뒤)] 미분석/시간 누락
        self.overlaps = 0          # 겹치거나 중복돼 건너뛴 프레임 수
        self.pts_mismatch = 0      # 실제 타임스탬프와 계산 프레임 시각이 어긋난 수
        self.hw_fallback = False
        self._last_error = ""
        self._last_ffmpeg = {}
        self._vfr = None
        self._total_cache = None

    # ---------------------------------------------------------- 바깥에서 보는 값
    def done(self):
        return self._done.is_set()

    def cancel(self):
        """취소 — 돌고 있는 ffmpeg 도 바로 끊습니다"""
        self._cancel.set()
        self._kill_proc()

    def mark_ended(self):
        """녹화가 확실히 끝났다는 명시적 신호"""
        self._ended = True

    def _explicit_ended(self):
        if self._ended:
            return True
        if self.explicit_end is not None:
            try:
                return bool(self.explicit_end())
            except Exception:
                return False
        return False

    def _stop_now(self):
        try:
            if self.stop():
                return True
        except Exception:
            pass
        return self._cancel.is_set()

    def _sleep(self, sec):
        """잘게 나눠 자며 취소에 빨리 반응"""
        left = max(0.0, float(sec))
        while left > 0 and not self._stop_now():
            step = min(0.2, left)
            time.sleep(step)
            left -= step

    def wait(self, timeout=180.0):
        finished = self._done.wait(max(0.0, float(timeout)))
        res = self.result()
        if not finished:
            res["timeout"] = True
            res["ok"] = False
            res["완료"] = False
            res["상태"] = "대기초과"
            why = list(res.get("이유") or [])
            if "대기 시간 초과" not in why:
                why.insert(0, "대기 시간 초과 — 아직 분석 중")
            res["이유"] = why
        return res

    def wait_result(self, timeout=180.0):
        return self.wait(timeout)

    def rows_now(self):
        with self._lock:
            return list(self.face_rows), list(self.studio_rows)

    def state(self):
        return {"pos": round(self.pos, 2), "rows": len(self.studio_rows),
                "face": len(self.face_rows), "chunks": self.chunks,
                "frames": self.frames, "note": self.note, "error": self.error,
                "fail": self.studio_fail, "face_status": self.face_status,
                "studio_status": self.studio_status}

    def describe(self):
        return (f"{sm.fmt_time(self.pos)}까지 · 화면 {len(self.studio_rows)}줄"
                + (f" · 얼굴 {len(self.face_rows)}줄" if self.face_rows else "")
                + (f" · {self.note}" if self.note else ""))

    def _probe_seconds(self):
        try:
            total = float(live_stt.media_seconds(self.ffprobe, self.path) or 0.0)
        except Exception:
            total = 0.0
        self._total_cache = total
        return total

    def _probe_vfr(self):
        """평균 fps 와 기준 fps 가 다르면 VFR (기록·검증용) — 모르면 None"""
        if self._vfr is not None:
            return self._vfr
        if not self.ffprobe:
            self._vfr = False
            return self._vfr
        try:
            r = subprocess.run(
                [self.ffprobe, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=r_frame_rate,avg_frame_rate",
                 "-of", "default=nw=1:nk=1", str(self.path)],
                capture_output=True, text=True, timeout=15)
            nums = []
            for line in (r.stdout or "").splitlines():
                line = line.strip()
                if "/" in line:
                    a, b = line.split("/", 1)
                    try:
                        nums.append(float(a) / max(1e-9, float(b)))
                    except Exception:
                        pass
            self._vfr = bool(len(nums) >= 2 and nums[0] > 0 and abs(nums[0] - nums[1]) > 0.05)
        except Exception:
            self._vfr = False
        return self._vfr

    def _evaluate(self, total=None, done=None):
        """결과를 쓸 수 있는지 → (ok, 이유 목록, 상세)"""
        if done is None:
            done = self._done.is_set()
        if total is None:
            total = self._probe_seconds()
        reasons = []
        if not done:
            reasons.append("아직 분석 중")
        if self.error:
            reasons.append(self.error)
        if self._cancelled:
            reasons.append("취소됨")
        if self.frames <= 0 and done:
            reasons.append("읽은 프레임이 없습니다")
        if self.gaps:
            reasons.append(f"프레임 시간 누락 {len(self.gaps)}곳")
        if total > 1.0:
            if self.pos < total - max(COVER_TOL, 2.0 / max(1.0, self.scan_fps)):
                reasons.append(f"미분석 시간대가 남았습니다 ({sm.fmt_time(self.pos)} / {sm.fmt_time(total)})")
        elif done and not self._eof:
            reasons.append("영상 길이를 확인하지 못했고 끝까지 읽지 못했습니다")
        if self._final_size is not None:
            try:
                cur = live_stt.file_size(self.path)
            except Exception:
                cur = self._final_size
            if cur > self._final_size + 1024:
                reasons.append("마친 뒤 파일이 다시 커졌습니다 — 아직 녹화 중일 수 있습니다")
        studio_usable = bool(self.studio_ok and self.studio_rows and not self._studio_error)
        face_usable = bool(self.face_active and self.face_ok)
        if done and not studio_usable and not face_usable:
            extra = self._studio_error or self._face_error or "분석한 결과가 없습니다"
            if extra not in reasons:
                reasons.append(extra)
        ok = bool(done and not reasons)
        detail = {"화면가능": studio_usable, "얼굴가능": face_usable}
        return ok, reasons, detail

    def status(self):
        if not self._done.is_set():
            return "running"
        if self._cancelled:
            return "cancelled"
        if self.error:
            return "failed"
        ok, _why, _d = self._evaluate()
        return "completed" if ok else "incomplete"

    def result(self, timeout=False):
        """녹화 뒤 넘길 결과 — 완성되지 않았으면 ok=False (부른 쪽이 일반 스캔으로 폴백)"""
        with self._lock:
            face = list(self.face_rows)
            studio = list(self.studio_rows)
        total = self._probe_seconds()
        done = self._done.is_set()
        ok, reasons, detail = self._evaluate(total=total, done=done)
        ok = bool(ok and done)
        if self._cancelled:
            status = "cancelled"
        elif not done:
            status = "running"
        elif self.error:
            status = "failed"
        elif ok:
            status = "completed"
        else:
            status = "incomplete"
        if timeout:
            status = "대기초과"
        return {"ok": ok,
                "상태": status, "완료": bool(ok), "취소": bool(self._cancelled),
                "timeout": bool(timeout), "이유": reasons,
                "얼굴rows": (face if (ok and face and detail.get("얼굴가능")) else None),
                "스튜디오rows": (studio if (ok and studio and detail.get("화면가능")) else None),
                "커버리지": round(self.pos, 2), "영상": round(total, 2),
                "화면ok": bool(detail.get("화면가능")),
                "얼굴ok": bool(detail.get("얼굴가능")),
                "화면상태": ("정상" if detail.get("화면가능") else
                           ("오류" if self._studio_error else ("꺼짐" if not self.want_studio else "결과없음"))),
                "얼굴상태": self.face_status,
                "화면오류": self._studio_error,
                "화면실패프레임": self.studio_fail,
                "화면실패구간": list(self.studio_fail_spans),
                "얼굴활성": bool(self.face_active), "얼굴오류": self._face_error,
                "시간누락": list(self.gaps), "중복건너뜀": self.overlaps,
                "시각불일치": self.pts_mismatch, "vfr": bool(self._probe_vfr()),
                "hw폴백": bool(self.hw_fallback),
                "마지막오류": self._last_error, "마지막ffmpeg": dict(self._last_ffmpeg),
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
            self.studio_status = "정상" if self.studio_ok else "꺼짐"
        except Exception as e:
            self.studio_ok = False
            self.studio_status = "모듈오류"
            self._studio_error = f"화면 분석 모듈을 불러오지 못했습니다 ({e})"
            self.note = self._studio_error
        self.face_status = FACE_OFF if not self.want_face else FACE_NOT_READY
        if not self.want_face:
            return
        try:
            import face_anchor as fa
            self._fa = fa
        except Exception as e:
            self._face_error = str(e)
            self.face_status = FACE_IMPORT_FAIL
            self.note = (self.note + " · " if self.note else "") + f"얼굴 모듈 오류 ({e}) — 화면만 분석"
            self.log(f"  · 얼굴 모듈을 불러오지 못했습니다: {e} — 화면만 분석합니다")
            return
        try:
            refs = self.refs if self.refs is not None else fa.reference_embeddings(
                self.base, self.face_engine)
            if not refs:
                self.face_status = FACE_NO_REFS
                self.note = (self.note + " · " if self.note else "") + "등록한 얼굴이 없어 화면만 분석"
                self.log("  · 아나운서 얼굴이 등록되지 않아 실시간 화면(스튜디오·단신) 분석만 합니다")
                return
            try:
                st = fa.engine_state(self.base)
            except Exception:
                st = {"준비": True}
            if isinstance(st, dict) and st.get("준비") is False:
                # 원인을 구분 — 미설치 / 모델 없음 / 그 밖
                if st.get("cv2_ok") is False or st.get("cv2") is False:
                    self.face_status = FACE_NO_CV2
                    why = "OpenCV 미설치"
                elif not st.get("모델", True) and not st.get("정밀준비"):
                    self.face_status = FACE_NO_MODEL
                    why = "얼굴 모델 미설치"
                elif str(st.get("안내") or "").find("모델") >= 0:
                    self.face_status = FACE_NO_MODEL
                    why = "얼굴 모델 미설치"
                else:
                    self.face_status = FACE_NOT_READY
                    why = str(st.get("안내") or "얼굴 엔진 미준비")[:120]
                self._face_error = why
                self.note = (self.note + " · " if self.note else "") + f"얼굴 엔진 미준비({self.face_status}) — 화면만 분석"
                self.log(f"  · 얼굴 인식 엔진이 준비되지 않아 실시간 화면 분석만 합니다 — {why}")
                return
            self.refs = list(refs)
        except Exception as e:
            self._face_error = str(e)
            self.face_status = FACE_INIT_FAIL
            self.note = (self.note + " · " if self.note else "") + f"얼굴 준비 실패 ({e}) — 화면만 분석"
            self.log(f"  · 실시간 얼굴 분석을 준비하지 못했습니다: {e} — 화면 분석만 합니다")
            return
        try:
            if self.detector is None:
                self.detector = fa.make_detector(self.base, engine=self.face_engine)
            if self.embedder is None:
                self.embedder = fa.make_embedder(self.base, engine=self.face_engine)
            if self.detector is None or self.embedder is None:
                raise RuntimeError("얼굴 검출기·특징기를 만들지 못했습니다")
        except Exception as e:
            self._face_error = str(e)
            self.face_status = FACE_INIT_FAIL
            self.face_active = False
            self.face_ok = False
            self.note = (self.note + " · " if self.note else "") + f"얼굴 초기화 실패 ({e}) — 화면만 분석"
            self.log(f"  · 실시간 얼굴 분석 초기화에 실패했습니다: {e} — 화면 분석만 합니다")
            return
        self.face_active = True
        self.face_ok = True
        self.face_status = FACE_OK

    # ---------------------------------------------------------- 프레임 뽑기 (녹화 중 파일도 부분 읽기 허용)
    def _kill_proc(self):
        p = getattr(self, "_proc", None)
        if p is None:
            return
        try:
            if p.poll() is None:
                p.kill()
        except Exception:
            pass

    def _run_ffmpeg(self, cmd, timeout):
        """낮은 우선순위로 ffmpeg 실행 — 0.2초마다 취소를 보며, 취소면 바로 끊습니다"""
        sd = self._sd
        try:
            p = sm.tracked_popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 **sd.child_kwargs())
        except Exception as e:
            self._last_error = f"ffmpeg 실행 실패: {e}"
            return None
        self._proc = p
        t0 = time.time()
        out, err = b"", b""
        timed_out = False
        try:
            while True:
                if self._stop_now():
                    self._kill_proc()
                    self._last_error = "취소로 ffmpeg 를 멈췄습니다"
                    try:
                        p.communicate(timeout=1.0)
                    except Exception:
                        pass
                    self._cancelled = True
                    return None
                try:
                    out, err = p.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    if timeout and (time.time() - t0) > float(timeout):
                        timed_out = True
                        self._kill_proc()
                        try:
                            out, err = p.communicate(timeout=1.0)
                        except Exception:
                            out, err = b"", b""
                        break
                    continue
        finally:
            self._proc = None
            try:
                with sm._ACTIVE_LOCK:
                    sm._ACTIVE_PROCS.discard(p)
            except Exception:
                pass
        rc = p.returncode if p.returncode is not None else -1
        if self._stop_now():
            # cancel() 이 프로세스를 끊어 communicate 가 그냥 돌아온 경우도 취소로 셉니다
            self._cancelled = True
            self._last_error = "취소로 ffmpeg 를 멈췄습니다"
            return None
        if timed_out:
            self._last_error = f"ffmpeg 시간 초과 ({timeout:.0f}초)"
        return {"rc": rc, "out": out or b"", "err": err or b""}

    def _grab(self, a, dur, timeout=None):
        """[a, a+dur] 을 초당 scan_fps 장으로 → [(시각, rgb)] — 잘린 끝부분은 버리고 완성된 프레임만

        v2.3.1 — Popen 으로 띄워 취소에 0.2초 안에 반응하고, showinfo 로 실제 프레임 타임스탬프를
                 확인합니다. HW 디코딩이 실패하면 SW 로 다시 읽고 결과에 남깁니다.
        """
        sd = self._sd
        if sd is None or not self.ffmpeg:
            return []
        w, h = int(sd.W), int(sd.H)
        frame_size = w * h * 3
        hw = sd.hwaccel_args(self.ffmpeg, self.path, a, size=(w, h))

        def _cmd(hw_args):
            return [str(self.ffmpeg), "-hide_banner", "-loglevel", "info", "-nostdin",
                    *hw_args, "-ss", f"{float(a):.3f}", "-t", f"{float(dur):.3f}",
                    "-i", str(self.path), "-an",
                    "-vf", f"fps={self.scan_fps:g},showinfo,scale={w}:{h}",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

        to = float(timeout) if timeout else max(60.0, float(dur) * 3.0 + 30.0)
        r = self._run_ffmpeg(_cmd(hw), to)
        used_hw = bool(hw)
        if (r is None or r.get("rc") != 0 or not r.get("out")) and hw and not self._stop_now():
            # 가속이 안 되면 그 영상은 소프트웨어로 기억하고 바로 다시 (studio_detect 와 같은 규칙)
            try:
                sd._hw_failed(self.path, (w, h))
            except Exception:
                pass
            self.hw_fallback = True
            self.log("  · 하드웨어 디코딩이 실패해 소프트웨어 디코딩으로 다시 읽습니다")
            r = self._run_ffmpeg(_cmd([]), to)
            used_hw = False
        if r is None:
            self._last_ffmpeg = {"시작": round(float(a), 2), "요청": round(float(dur), 2),
                                 "프레임": 0, "hw": used_hw, "취소": bool(self._cancelled)}
            return []
        buf = r.get("out") or b""
        err = r.get("err") or b""
        n = len(buf) // frame_size
        pts = _parse_pts(err)
        rc = int(r.get("rc") or 0)
        info = {"시작": round(float(a), 2), "요청": round(float(dur), 2),
                "rc": rc, "프레임": int(n), "hw": used_hw, "pts": len(pts)}
        if n > 0:
            info["첫시각"] = round(float(a) + float(pts[0]), 3) if pts else round(float(a), 3)
            info["끝시각"] = (round(float(a) + float(pts[n - 1]), 3) if len(pts) >= n
                             else round(float(a) + (n - 1) / float(self.scan_fps), 3))
        self._last_ffmpeg = info
        if rc != 0:
            tail = ""
            try:
                tail = " ".join(err.decode("utf-8", "replace").splitlines()[-3:])[-200:]
            except Exception:
                tail = ""
            self._last_error = f"ffmpeg 실패 (rc={rc}) — {tail}"
            return []
        if not buf or n <= 0:
            return []
        np = sd._np()
        out = []
        for i in range(n):
            raw = buf[i * frame_size:(i + 1) * frame_size]
            img = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3).copy()
            nominal = float(a) + i / float(self.scan_fps)
            if i < len(pts):
                t = float(a) + float(pts[i])
                if abs(t - nominal) > (0.75 / float(self.scan_fps) + 0.02):
                    self.pts_mismatch += 1
            else:
                t = nominal
            out.append((round(max(0.0, t), 3), img))
        return out

    # ---------------------------------------------------------- 한 토막
    @staticmethod
    def _merge_spans(times, near=1.0):
        """실패 시각 목록 → [(시작, 끝)] 구간으로 (가까운 것끼리 묶음)"""
        ts = sorted(float(x) for x in times or [])
        out = []
        for t in ts:
            if out and t - out[-1][1] <= near:
                out[-1][1] = t
            else:
                out.append([t, t])
        return [(round(a, 2), round(b, 2)) for a, b in out]

    def _append(self, frames, advance=None):
        """프레임 목록 → 화면 rows · 얼굴 rows 누적 (같은 시각은 한 번만)

        v2.3.0 — rows·frames·pos·chunks 를 한 잠금 안에서 한꺼번에 반영합니다.
                 (state() 가 rows 는 보이는데 pos 는 아직 0 인 중간 상태를 읽지 않게)
        v2.3.1 — 시간 누락·중복을 세고, 화면 분류 예외는 실패 프레임으로 따로 기록합니다.
                 분류가 계속 실패하면 화면 분석을 오류로 표시해 녹화 뒤 다시 훑게 합니다.
        """
        sd, fa = self._sd, self._fa
        if not frames:
            return
        with self._lock:
            last_t = float(self.studio_rows[-1][0]) if self.studio_rows else -1.0
            last_f = float(self.face_rows[-1][0]) if self.face_rows else -1.0
        first_t = float(frames[0][0])
        gap = 1.0 / float(self.scan_fps)
        if self._last_frame_t is not None:
            diff = first_t - float(self._last_frame_t)
            if diff < -1e-6:
                self.overlaps += 1
            elif diff > gap * 1.5 + 0.05:
                self.gaps.append((round(float(self._last_frame_t), 3), round(first_t, 3)))
                self.log(f"  ※ 프레임 시간 누락: {sm.fmt_time(self._last_frame_t)} ~ "
                         f"{sm.fmt_time(first_t)} — 이 구간은 정상 완료로 보지 않습니다")
            elif diff < gap * 0.5 - 1e-6:
                self.overlaps += 1
        new_studio, new_face, skipped = [], [], 0
        if self.studio_ok and sd is not None:
            for t, rgb in frames:
                if float(t) <= last_t + 1e-6:
                    skipped += 1
                    continue
                try:
                    r = sd.classify_frame(rgb, self._prev_rgb, min_share=self.min_share)
                except Exception as e:
                    # 정상 비스튜디오 화면(studio=False)과 구분합니다
                    err = f"{type(e).__name__}: {e}"
                    self.studio_fail += 1
                    self._last_studio_error = err
                    self._fail_times.append(float(t))
                    if not self._studio_fail_logged:
                        self._studio_fail_logged = True
                        self.log(f"  ※ 화면 분류 오류: {err} — 이 프레임은 경계 판단에 쓰지 않습니다")
                    r = {"studio": False, "score": 0.0, "단신": False, "비율": 0.0,
                         "리포트앵커": False, "분석실패": True, "분석오류": err[:80]}
                    self._prev_rgb = rgb
                    new_studio.append((float(t), r))
                    last_t = float(t)
                    continue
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
                self.face_status = FACE_INFER_FAIL
                self._face_error = str(e)
                self.log(f"  ※ 실시간 얼굴 분석을 멈춥니다: {e} — 화면 결과는 그대로 두고, "
                         "얼굴은 녹화가 끝나면 다시 훑습니다")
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
            self.overlaps += skipped
            self._last_frame_t = float(frames[-1][0])
            if advance is not None:
                self.pos = round(max(float(advance), float(self.pos)), 3)
                self.chunks += 1
        # 화면 분류가 계속 실패하면 이번 실시간 분석은 접고 녹화 뒤 다시 훑게 합니다 (실패 구간은 늘 기록)
        if self.studio_ok and self.studio_fail:
            self.studio_fail_spans = self._merge_spans(self._fail_times, near=1.5 / self.scan_fps)
            if (self.studio_fail >= CLASSIFY_FAIL_MIN
                    and self.studio_fail / max(1, self.frames) >= CLASSIFY_FAIL_RATE):
                self._studio_error = (f"화면 분류 실패 {self.studio_fail}/{self.frames}프레임 "
                                      f"({self._last_studio_error})")
                self.studio_ok = False
                self.studio_status = "오류"
                msg = (f"  ※ {self._studio_error} — 화면 분석을 중단하고 녹화가 끝나면 다시 훑습니다")
                self.note = self._studio_error + " — 녹화 뒤 다시 훑습니다"
                self.log(msg)

    def _advance_for(self, commit):
        """마지막 프레임 시각 다음 칸까지 → 다음 청크 시작 위치 (실제 타임스탬프 기준)"""
        try:
            last_t = float(commit[-1][0])
            adv = last_t + 1.0 / float(self.scan_fps)
        except Exception:
            adv = float(self.pos) + len(commit) / float(self.scan_fps)
        return max(round(adv, 3), round(float(self.pos) + 1e-3, 3))

    def _consume(self, final=False):
        """지금 파일에서 훑을 수 있는 만큼 훑어 쌓음 → 더 훑을 것이 있었는지

        v2.3.1 — 최종 분석도 30초 청크로 나눠 읽고, 청크를 넘길 때마다 프레임을 놓아줍니다.
                 빈손으로 돌아오면 같은 자리에서 몇 번 다시 시도하고, 끝까지 읽지 못했으면
                 eof 를 세우지 않아 result() 가 정상 완료로 보지 않습니다.
        """
        progressed = False
        empty_try = 0
        while not self._stop_now() and not self.error:
            if self._studio_error:
                break
            want = float(self.final_chunk if final else self.chunk)
            timeout = max(60.0, want * 3.0 + 30.0)
            frames = self._grab(self.pos, want, timeout=timeout)
            if not frames:
                if self._stop_now() or self._cancelled:
                    break
                if final:
                    total = self._probe_seconds()
                    if total > 0 and self.pos < total - COVER_TOL:
                        empty_try += 1
                        if empty_try <= GRAB_RETRIES:
                            self.note = "남은 부분을 다시 읽는 중…"
                            self._sleep(min(0.5, max(0.05, self.poll / 2.0)))
                            continue
                        # 끝까지 못 읽음 — eof 를 세우지 않고 실패 기록
                        self._last_error = self._last_error or "남은 부분을 읽지 못했습니다"
                        self.log(f"  ※ 최종 분석에서 남은 부분을 읽지 못했습니다 "
                                 f"({sm.fmt_time(self.pos)} / {sm.fmt_time(total)}) — 다시 훑게 합니다")
                    else:
                        self._eof = True
                    break
                self._fail += 1
                if self._fail == MAX_FAILS:
                    self.note = "녹화 중인 파일을 잠깐 읽지 못해 다시 시도합니다"
                break
            empty_try = 0
            self._fail = 0
            got = len(frames) / float(self.scan_fps)
            if final:
                commit = frames
                more = got >= want - 0.05           # 청크를 꽉 채웠으면 더 남았을 수 있음
            elif got >= self.chunk - 0.05:
                n = int(round(self.chunk * self.scan_fps))
                commit = frames[:n]
                more = True
            else:
                usable = got - self.lag
                if usable < max(MIN_USABLE, self.chunk * 0.4):
                    break
                n = int(usable * self.scan_fps)
                commit = frames[:n]
                more = False
            if not commit:
                break
            self._append(commit, advance=self._advance_for(commit))
            progressed = True
            self._report()
            del frames
            if final:
                if not more:
                    self._eof = True
                    break
                continue
            if not more:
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
            if self._stop_now() and not self.error:
                self._cancelled = True
            self._prev_rgb = None
            self._report(force=True)
            self._done.set()

    def _record_until_end(self):
        """파일이 자라는 동안 훑기 — 크기가 멈추면 안전 대기 뒤에 반환"""
        idle = 0
        seen_growth = False
        grace = time.time() + max(self.growth.settle * 1.5, self.poll * 3)
        while not self._stop_now() and not self.error and not self._studio_error:
            info = self.growth.sample()
            if info["grew"]:
                seen_growth = True
            if info["size"] > 0:
                self._consume()
            self._report()
            if self.error or self._studio_error:
                break
            if self._explicit_ended():
                return
            if not info["growing"] and time.time() >= grace \
                    and (seen_growth or info["elapsed"] > self.elapsed_grace):
                # 크기가 settle 동안 그대로 → 안전 대기(end_confirm)까지 더 지켜보고 마칩니다
                need = float(self.growth.settle) + float(self.end_confirm)
                if float(info.get("stable_for") or 0.0) >= need:
                    return
                if "녹화 종료 확인" not in self.note:
                    self.note = "녹화 종료 확인 중…"
                    self.log("  · 파일 크기가 멈췄습니다 — 잠시 더 지켜본 뒤 마무리합니다 "
                             "(녹화가 다시 이어지면 계속 훑습니다)")
            if self._fail >= 3 and info["size"] == 0:
                return
            if info["grew"]:
                idle = 0
                if "녹화 종료 확인" in self.note:
                    self.log("  · 파일이 다시 커졌습니다 — 녹화가 이어진 것으로 보고 계속 훑습니다")
                    self.note = ""
            else:
                idle += 1
                if idle > int(600 / max(1.0, self.poll)):
                    self.note = "파일이 더 커지지 않아 마칩니다"
                    return
            self._sleep(self.poll)

    def _wait_regrow(self, sec):
        """마친 뒤에도 잠깐 지켜봄 — 파일이 다시 커지면 True (이어서 훑기)"""
        total = max(0.5, float(sec))
        t_end = time.time() + total
        last = live_stt.file_size(self.path)
        while time.time() < t_end and not self._stop_now():
            self._sleep(min(0.2, max(0.01, t_end - time.time())))
            cur = live_stt.file_size(self.path)
            if cur > last:
                self._eof = False
                self.note = "녹화가 다시 이어졌습니다 — 남은 부분을 더 훑습니다"
                self.log(f"  · 녹화 파일이 다시 커졌습니다 ({sm.fmt_time(self.pos)} 뒤 이어 읽기)")
                return True
        return False

    def _run(self):
        self.growth.sample()
        if self.growth.size < MIN_BYTES:
            for _ in range(int(30 / max(0.5, self.poll))):     # 파일이 생길 때까지 조금 기다림
                if self._stop_now():
                    self._cancelled = True
                    return
                self._sleep(self.poll)
                if self.growth.sample()["size"] >= MIN_BYTES:
                    break
        self._setup()
        if self._stop_now():
            self._cancelled = True
            return
        self.log(f"  ▶ 실시간 화면 분석 시작: {self.path.name} — 녹화 중 미리 화면·얼굴을 "
                 f"훑습니다 ({self.chunk:g}초씩 · 끝 {self.lag:g}초는 남겨 둠)")
        while not self._stop_now() and not self.error and not self._studio_error:
            self._record_until_end()
            if self._stop_now():
                self._cancelled = True
                break
            if self.error or self._studio_error:
                break
            # 남은 끝부분 — 최종 분석도 30초 청크로 나눠 훑습니다
            self._consume(final=True)
            self._final_size = live_stt.file_size(self.path)
            if self._stop_now():
                self._cancelled = True
                break
            if self._explicit_ended():
                break
            if self._wait_regrow(self.end_confirm):
                continue
            break
        if self._stop_now() and not self.error:
            self._cancelled = True
        self._report(force=True)
        if self._cancelled:
            self.log(f"  ■ 실시간 화면 분석 취소: {self.path.name} — {sm.fmt_time(self.pos)}까지 "
                     f"· 결과는 쓰지 않습니다")
            return
        total = self._probe_seconds()
        tail = f" · 영상 {sm.fmt_time(total)}" if total else ""
        extra = ""
        if self._studio_error:
            extra += f" · 화면 오류: {self._studio_error}"
        if self.gaps:
            extra += f" · 시간 누락 {len(self.gaps)}곳"
        self.log(f"  ✓ 실시간 화면 분석 끝: {self.path.name} — {sm.fmt_time(self.pos)}까지 · "
                 f"화면 {len(self.studio_rows)}줄 · 얼굴 {len(self.face_rows)}줄{tail}{extra}")


def live_video_session(path, ffmpeg, S, on_progress=None, log=None, stop=None,
                       ffprobe=None, **kw):
    """LiveVideoAnalyzer 를 만들어 바로 시작 — (스레드)"""
    lv = LiveVideoAnalyzer(path, ffmpeg, S, on_progress=on_progress, log=log,
                           stop=stop, ffprobe=ffprobe, **kw)
    lv.start()
    return lv
