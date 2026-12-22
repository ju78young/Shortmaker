# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.3.1 검사 — 실시간 분석 안정성 회귀 검사 13종

  1) 30분·1시간·2시간 녹화 모의 분석 — 30초 청크 · 메모리 상한
  2) 최종 분석에 남은 영상이 30초 이상인 경우 — 청크로 나눠 끝까지
  3) 분석 대기 시간 초과 — 완료로 보지 않음
  4) 화면 분류(classify_frame) 예외 — 실패 프레임·구간 기록 · 기준 이상이면 오류
  5) 얼굴 분석만 실패 — 화면 결과는 재사용 · 원인 구분(모델/초기화/추론)
  6) 녹화 크기가 잠깐 멈췄다 다시 증가 — 종료 확인 · 이어서 훑기
  7) FFmpeg 부분 출력 · 비정상 종료 · HW→SW 폴백
  8) 분석 도중 사용자 취소 — 빠른 종료 · 결과 안 씀
  9) 분석 도중 프로그램 종료 — 돌고 있는 ffmpeg 정리
 10) Auto 모드 변경 · 구간만 찾기 · 설정 스냅숏
 11) 사용자 수정 기사·제목·설명 보존 · 자동 생성분만 정리
 12) 분석 결과의 시간 누락 · 중복
 13) Windows·macOS 배포판(spec/build/workflow)에 신규 모듈 포함
 + 자동 구간 검증(auto_validate) — 얼굴만으로 경계 확정 금지·종류 구분·검토 대상
"""
import inspect
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np                 # noqa: E402

import tests_v230 as p230          # noqa: E402
import tests_v220 as p220          # noqa: E402

prev = p230
OK, FAIL = p230.OK, p230.FAIL
check, section = p230.check, p230.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import studio_detect as sd         # noqa: E402
import face_anchor as fa           # noqa: E402
import live_video                  # noqa: E402
import auto_validate as av         # noqa: E402
import build_installer as bi       # noqa: E402
import verify_install_exe as vie   # noqa: E402

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm231_{name}_"))


def _write_script(path, body):
    path.write_text(body, encoding="utf-8")
    try:
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except Exception:
        pass
    return path


def _make_color_video(path, sec=75.0, size="160x90", rate=5):
    """검사용 작은 합성 영상 — 균일한 색·mpeg4 라 인코더 부담이 거의 없습니다"""
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
           f"color=c=0x2244aa:size={size}:rate={rate}:duration={sec:g}",
           "-c:v", "mpeg4", "-q:v", "3", "-threads", "1", "-pix_fmt", "yuv420p", str(path)]
    last = ""
    for _try in range(3):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and path.is_file() and path.stat().st_size > 0:
            return path
        last = r.stderr[-300:]
        time.sleep(0.4)
    raise RuntimeError(f"검사 영상 생성 실패: {last}")


class _FakeSD:
    """live_video._append 가 쓰는 studio_detect 대역 — 아주 작은 프레임"""

    W, H = 4, 2

    def __init__(self, fail_times=None, studio=True):
        self.fail_times = [float(x) for x in (fail_times or [])]
        self.studio = bool(studio)
        self.pending = []
        self.calls = 0
        self.failed_returns = 0

    def classify_frame(self, rgb, prev=None, min_share=0.5):
        self.calls += 1
        t = self.pending.pop(0) if self.pending else None
        if t is not None and any(abs(t - x) < 1e-6 for x in self.fail_times):
            self.failed_returns += 1
            raise RuntimeError("분류 실패 (검사)")
        return {"studio": self.studio, "score": 0.9, "단신": False, "비율": 0.1}


def _mock_lv(name, total, chunk=30.0, final_chunk=30.0, poll=0.05, settle=0.15,
             end_confirm=0.15, elapsed_grace=0.05, classify_fails=None, studio=True,
             face_active=False, fa_raise=False, extra_bytes=200 * 1024):
    """파일 성장·ffmpeg 없이 live_video 의 제어 흐름을 그대로 돌리는 검사용 대역"""
    d = _tmp(name)
    path = d / "rec.mkv"
    path.write_bytes(b"\0" * int(extra_bytes))
    state = {"avail": float(total), "total": float(total), "requests": [], "max_dur": 0.0,
             "max_frames": 0, "grab_calls": 0, "grab_delay": 0.0, "logs": [], "path": path}
    kw = {}
    if face_active:
        kw["refs"] = [1.0]
    lv = live_video.LiveVideoAnalyzer(
        path, "ffmpeg", {}, ffprobe=None, chunk=chunk, lag=2.5, poll=poll, settle=settle,
        final_chunk=final_chunk, end_confirm=end_confirm, elapsed_grace=elapsed_grace,
        face=bool(face_active), studio=bool(studio), log=state["logs"].append, **kw)
    fakesd = _FakeSD(fail_times=classify_fails, studio=studio)

    def _setup():
        lv._sd = fakesd
        lv.studio_ok = bool(studio)
        lv.studio_status = "정상" if studio else "꺼짐"
        if face_active:
            lv.face_active = True
            lv.face_ok = True
            lv.face_status = live_video.FACE_OK
            lv.refs = [1.0]
            lv._fa = fa
            lv.detector = object()
            lv.embedder = object()

    def _grab(a, dur, timeout=None):
        state["requests"].append(round(float(dur), 2))
        state["max_dur"] = max(state["max_dur"], float(dur))
        state["grab_calls"] += 1
        if state.get("grab_delay"):
            time.sleep(state["grab_delay"])
        avail = float(state["avail"])
        if float(a) >= avail - 1e-6:
            return []
        got = min(float(dur), avail - float(a))
        n = int(round(got * 2.0))
        frames = [(round(float(a) + i / 2.0, 3), np.zeros((2, 4, 3), dtype=np.uint8))
                  for i in range(n)]
        fakesd.pending.extend(t for t, _ in frames)
        state["max_frames"] = max(state["max_frames"], len(frames))
        return frames

    lv._setup = _setup
    lv._grab = _grab
    lv._probe_seconds = lambda: float(state["total"])
    state["lv"] = lv
    state["sd"] = fakesd
    return lv, state


# ================================================================ 1) 30분·1시간·2시간 모의
def test_chunk_memory():
    section("1) 30분·1시간·2시간 녹화 모의 분석 — 30초 청크 · 메모리 상한")
    check("기본 최종 청크 ≤ 60초", 0 < live_video.FINAL_CHUNK <= 60.0, live_video.FINAL_CHUNK)
    fbytes = 320 * 180 * 3
    for label, sec in (("30분", 1800.0), ("1시간", 3600.0), ("2시간", 7200.0)):
        lv, st = _mock_lv(f"mem_{int(sec)}", sec, settle=0.1, end_confirm=0.1)
        t0 = time.time()
        lv.start()
        res = lv.wait_result(60)
        dt = time.time() - t0
        check(f"{label} — 끝냄", lv.done() is True)
        check(f"{label} — 결과 ok", res.get("ok") is True, res.get("이유"))
        check(f"{label} — 커버리지 끝까지", abs(res.get("커버리지", 0) - sec) <= 1.0,
              res.get("커버리지"))
        check(f"{label} — 청크 {int(sec // 30)}개 안팎", int(sec // 30) - 1 <= res.get("chunks", 0)
              <= int(sec // 30) + 2, res.get("chunks"))
        check(f"{label} — 한 번에 요청한 길이 ≤ 30초 (최종 포함)", st["max_dur"] <= 30.0 + 1e-6,
              st["max_dur"])
        check(f"{label} — 한 청크 프레임 수 ≤ 60장", st["max_frames"] <= 60, st["max_frames"])
        peak_mb = st["max_frames"] * fbytes / (1024 * 1024)
        check(f"{label} — 피크 메모리 상한(이론) < 20MB", peak_mb < 20.0, round(peak_mb, 1))
        check(f"{label} — 시간 누락 없음", not res.get("시간누락"), res.get("시간누락"))
        check(f"{label} — 시각 순서 유지", all(
            lv.studio_rows[i][0] < lv.studio_rows[i + 1][0]
            for i in range(len(lv.studio_rows) - 1)))
        print(f"     ({label}: {dt:.2f}s · chunks {res.get('chunks')} · 최대 {st['max_dur']}초/" 
              f"{st['max_frames']}장)")


# ================================================================ 2) 최종 분석에 30초 이상 남은 경우
def test_final_remainder():
    section("2) 최종 분석에 남은 영상이 30초 이상 — 30초 청크로 나눠 끝까지")
    d = _tmp("final")
    video = _make_color_video(d / "long.mp4", sec=75.0)
    logs, requested = [], []
    lv = live_video.LiveVideoAnalyzer(video, FFMPEG, {}, ffprobe=FFPROBE, face=False,
                                      studio=True, chunk=30.0, final_chunk=30.0,
                                      log=logs.append)
    lv._setup()
    orig = lv._grab

    def spy(a, dur, timeout=None):
        requested.append(round(float(dur), 2))
        return orig(a, dur, timeout=timeout)

    lv._grab = spy
    lv.pos = 10.0
    lv._consume(final=True)
    total = float(live_video.live_stt.media_seconds(FFPROBE, video) or 0.0)
    check("남은 65초를 최종 분석", 70.0 <= lv.pos <= 75.5, lv.pos)
    check("최종 분석 요청이 모두 ≤ 30초", requested and max(requested) <= 30.0 + 1e-6, requested)
    check("30초 청크 3번 안팎", len(requested) >= 3, requested)
    check("끝까지 읽음(eof)", lv._eof is True)
    check("rows 시각 순서·중복 없음", all(
        lv.studio_rows[i][0] < lv.studio_rows[i + 1][0]
        for i in range(len(lv.studio_rows) - 1)) and lv.studio_rows[0][0] >= 10.0 - 1e-6)
    check("실제 영상 타임스탬프와 어긋남 없음", lv.pts_mismatch == 0, lv.pts_mismatch)
    # 같은 파일을 실제 스레드로 — 정적 파일도 정상 완료로 끝나는지
    lv2 = live_video.LiveVideoAnalyzer(video, FFMPEG, {}, ffprobe=FFPROBE, face=False,
                                       studio=True, chunk=30.0, final_chunk=30.0,
                                       poll=0.1, settle=0.4, end_confirm=0.2,
                                       elapsed_grace=0.1, log=lambda m: None)
    lv2.start()
    res = lv2.wait_result(90)
    check("정적 75초 — ok", res.get("ok") is True, res.get("이유"))
    check("정적 75초 — 커버리지 ≈ 영상 길이", abs(res.get("커버리지", 0) - total) <= 1.2,
          (res.get("커버리지"), total))
    check("정적 75초 — 화면 rows ≈ 2fps",
          abs(len(res.get("스튜디오rows") or []) - round(total * 2)) <= 3,
          (len(res.get("스튜디오rows") or []), round(total * 2)))
    check("정적 75초 — 시간 누락 없음", not res.get("시간누락"), res.get("시간누락"))


# ================================================================ 3) 대기 초과
def test_timeout():
    section("3) 분석 대기 시간 초과 — 완료로 보지 않음 · 취소와 구분")
    lv, st = _mock_lv("timeout", 600.0, settle=0.1, end_confirm=0.1)
    st["grab_delay"] = 0.35
    lv.start()
    res = lv.wait_result(0.35)
    check("대기 초과 — timeout=True", res.get("timeout") is True, res.get("timeout"))
    check("대기 초과 — ok=False", res.get("ok") is False, res.get("ok"))
    check("대기 초과 — 상태 '대기초과'", res.get("상태") == "대기초과", res.get("상태"))
    check("대기 초과 — 완료 아님", res.get("완료") is False)
    check("대기 초과 — rows 를 최종 결과로 주지 않음",
          res.get("스튜디오rows") is None and res.get("얼굴rows") is None)
    check("대기 초과 — 이유에 대기 초과", any("대기 시간 초과" in x for x in res.get("이유") or []),
          res.get("이유"))
    lv.cancel()
    res2 = lv.wait_result(10)
    check("취소 후 끝냄", lv.done() is True)
    check("취소 — 상태 cancelled · 취소=True", res2.get("상태") == "cancelled"
          and res2.get("취소") is True and res2.get("ok") is False, res2.get("상태"))
    check("취소 — 이유에 취소됨", any("취소" in str(x) for x in res2.get("이유") or []),
          res2.get("이유"))
    # 정상 완료와 구분되는 상태값
    lv3, _ = _mock_lv("timeout_ok", 30.0, settle=0.05, end_confirm=0.05)
    lv3.start()
    r3 = lv3.wait_result(30)
    check("정상 완료 — 상태 completed · 완료=True",
          r3.get("상태") == "completed" and r3.get("완료") is True, r3.get("상태"))


# ================================================================ 4) 화면 분류 예외
def test_classify_failure():
    section("4) 화면 분류(classify_frame) 예외 — 실패 프레임·구간 · 기준 이상이면 오류")
    # 적은 실패(2프레임/400) — 표시만 하고 계속, 실패 프레임은 경계 판단에서 제외
    lv, st = _mock_lv("clfail_light", 200.0, classify_fails=[0.0, 0.5], settle=0.1,
                      end_confirm=0.1)
    lv.start()
    res = lv.wait_result(60)
    check("적은 실패 — 완료 ok", res.get("ok") is True, res.get("이유"))
    check("적은 실패 — 실패 프레임 수 기록", res.get("화면실패프레임") == 2,
          res.get("화면실패프레임"))
    check("적은 실패 — 실패 구간 기록", res.get("화면실패구간") == [(0.0, 0.5)],
          res.get("화면실패구간"))
    rows = res.get("스튜디오rows") or []
    failed_rows = [(round(t, 2), r) for t, r in rows if (r or {}).get("분석실패")]
    check("실패 프레임은 분석실패 로 표시", len(failed_rows) == 2, len(failed_rows))
    check("실패 프레임은 리포트앵커 아님",
          all(not (r or {}).get("리포트앵커") for _t, r in failed_rows))
    check("진행 기록에 원인", any("화면 분류 오류" in m for m in st["logs"]), st["logs"][:4])

    # 기준 이상 실패(40프레임 중 5) — 화면 분석 오류 → 완료로 보지 않고 다시 훑게
    fails = [i * 0.5 for i in range(5)]
    lv2, st2 = _mock_lv("clfail_heavy", 20.0, classify_fails=fails, settle=0.1,
                        end_confirm=0.1)
    lv2.start()
    res2 = lv2.wait_result(30)
    check("많은 실패 — ok=False (재분석 대상)", res2.get("ok") is False, res2.get("이유"))
    check("많은 실패 — 상태 incomplete/오류", res2.get("상태") == "incomplete",
          res2.get("상태"))
    check("많은 실패 — 화면오류 기록", "화면 분류 실패" in str(res2.get("화면오류")),
          res2.get("화면오류"))
    check("많은 실패 — 실패 구간 기록", len(res2.get("화면실패구간") or []) >= 1,
          res2.get("화면실패구간"))
    check("많은 실패 — 진행 기록에 폴백 안내",
          any("화면 분류 오류" in m for m in st2["logs"])
          and any("다시 훑습니다" in m for m in st2["logs"]), st2["logs"][:4])

    # anchor_runs 는 분석실패 프레임을 '비스튜디오'로 보지 않고 건너뜀
    rows = [(0.0, {"리포트앵커": True, "studio": True, "단신": False}),
            (0.5, {"분석실패": True, "리포트앵커": False, "studio": False, "단신": False}),
            (1.0, {"리포트앵커": True, "studio": True, "단신": False})]
    runs = sd.anchor_runs(rows)
    check("실패 프레임 건너뛰고 한 구간으로", len(runs) == 1 and runs[0]["시작"] == 0.0
          and runs[0]["끝"] == 1.0, runs)
    check("studio_diag 에 분류 실패 수", "분류 실패 1프레임" in sd.studio_diag(rows),
          sd.studio_diag(rows))

    # scan_video 도 같은 규칙 — 판정 실패가 많으면 RuntimeError, 적으면 분석실패 행
    old_gf, old_cf = sd.grab_frames, sd.classify_frame
    try:
        def fake_gf(ff, vid, t0, t1, fps=2.0, size=(sd.W, sd.H), timeout=None):
            out = []
            t = float(t0)
            while t < float(t1) - 1e-6:
                out.append((t, np.zeros((4, 4, 3), dtype=np.uint8)))
                t += 1.0 / float(fps)
            return out
        sd.grab_frames = fake_gf
        calls = {"n": 0}

        def fail_first_two(rgb, prev=None, min_share=0.5):
            calls["n"] += 1
            if calls["n"] <= 4:        # 한 프레임당 두 번 시도(prev, None) → 2프레임 실패
                raise RuntimeError("분류 실패")
            return {"studio": False, "score": 0.0, "단신": False, "비율": 0.0}
        sd.classify_frame = fail_first_two
        got = sd.scan_video(FFMPEG, "x.mp4", 50.0, fps=2.0, chunk=1000.0, progress=lambda m: None)
        check("scan_video 적은 실패 — 분석실패 행 2개",
              sum(1 for _t, r in got if r.get("분석실패")) == 2,
              sum(1 for _t, r in got if r.get("분석실패")))

        def always_fail(rgb, prev=None, min_share=0.5):
            raise RuntimeError("분류 실패 상시")
        sd.classify_frame = always_fail
        raised = ""
        try:
            sd.scan_video(FFMPEG, "x.mp4", 10.0, fps=2.0, chunk=1000.0, progress=lambda m: None)
        except RuntimeError as e:
            raised = str(e)
        check("scan_video 많은 실패 — RuntimeError", "화면 분류 오류" in raised, raised)
    finally:
        sd.grab_frames, sd.classify_frame = old_gf, old_cf


# ================================================================ 5) 얼굴 분석만 실패
def test_face_only_failure():
    section("5) 얼굴 분석만 실패 — 화면 결과 재사용 · 실패 원인 구분")
    old_scan = fa.scan_frames
    try:
        def boom(*a, **k):
            raise RuntimeError("얼굴 추론 실패(검사)")
        fa.scan_frames = boom
        lv, st = _mock_lv("facefail", 20.0, face_active=True, settle=0.1, end_confirm=0.1)
        lv.start()
        res = lv.wait_result(30)
    finally:
        fa.scan_frames = old_scan
    check("얼굴만 실패 — 전체 결과는 ok", res.get("ok") is True, res.get("이유"))
    check("얼굴만 실패 — 화면 rows 그대로 반환", bool(res.get("스튜디오rows"))
          and len(res.get("스튜디오rows") or []) >= 30, len(res.get("스튜디오rows") or []))
    check("얼굴만 실패 — 얼굴rows 없음", res.get("얼굴rows") is None)
    check("얼굴만 실패 — 얼굴ok=False · 상태 '추론실패'",
          res.get("얼굴ok") is False and res.get("얼굴상태") == live_video.FACE_INFER_FAIL,
          (res.get("얼굴ok"), res.get("얼굴상태")))
    check("얼굴만 실패 — 화면ok=True", res.get("화면ok") is True)
    check("진행 기록에 얼굴 중단 안내", any("얼굴" in m and "멈춥니다" in m for m in st["logs"]),
          st["logs"][:5])

    # 원인 구분 — 모델 미설치 / 초기화 실패 / 등록 얼굴 없음 / 정상
    d = _tmp("face_status")
    p = d / "a.mkv"
    p.write_bytes(b"\0" * 2048)
    old_es, old_re, old_md, old_me = (fa.engine_state, fa.reference_embeddings,
                                       fa.make_detector, fa.make_embedder)
    try:
        def mk():
            lv = live_video.LiveVideoAnalyzer(p, "ffmpeg", {}, ffprobe=None, face=True,
                                              studio=True, log=lambda m: None)
            return lv
        fa.reference_embeddings = lambda *a, **k: []
        lv = mk()
        lv._setup()
        check("등록 얼굴 없음 → 등록얼굴없음", lv.face_status == live_video.FACE_NO_REFS
              and lv.face_active is False, lv.face_status)

        fa.reference_embeddings = lambda *a, **k: [1.0]
        fa.engine_state = lambda *a, **k: {"준비": False, "cv2_ok": True, "cv2": True,
                                            "모델": False, "정밀준비": False,
                                            "안내": "얼굴 모델을 아직 받지 않았습니다"}
        lv = mk()
        lv._setup()
        check("모델 미설치 → 모델미설치", lv.face_status == live_video.FACE_NO_MODEL
              and lv.face_active is False, lv.face_status)

        fa.engine_state = lambda *a, **k: {"준비": False, "cv2_ok": False, "cv2": False,
                                            "모델": False, "정밀준비": False, "안내": "OpenCV"}
        lv = mk()
        lv._setup()
        check("OpenCV 없음 → opencv미설치", lv.face_status == live_video.FACE_NO_CV2,
              lv.face_status)

        fa.engine_state = lambda *a, **k: {"준비": True, "cv2_ok": True, "모델": True}
        fa.make_detector = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("det boy"))
        lv = mk()
        lv._setup()
        check("초기화 실패 → 초기화실패", lv.face_status == live_video.FACE_INIT_FAIL
              and lv.face_active is False, lv.face_status)

        fa.make_detector = lambda *a, **k: (lambda rgb: [])
        fa.make_embedder = lambda *a, **k: (lambda rgb, f: [0.0])
        lv = mk()
        lv._setup()
        check("정상 → 정상·활성", lv.face_status == live_video.FACE_OK
              and lv.face_active is True and lv.face_ok is True, lv.face_status)
    finally:
        (fa.engine_state, fa.reference_embeddings,
         fa.make_detector, fa.make_embedder) = old_es, old_re, old_md, old_me


# ================================================================ 6) 크기 정체 → 다시 증가
def test_stall_regrow():
    section("6) 녹화 크기가 잠깐 멈췄다 다시 증가 — 종료 확인 · 이어서 훅기")
    # settle 0.25 + end_confirm 0.5 = 0.75초는 멈춰 있어야 종료.
    # 0.35초·0.95초에 다시 커지므로 종료하면 안 되고 끝까지 훑어야 합니다.
    lv, st = _mock_lv("stall", 60.0, settle=0.25, end_confirm=0.5, poll=0.05,
                      elapsed_grace=0.05)
    st["avail"] = 20.0
    path = st["path"]

    def writer():
        time.sleep(0.35)
        with open(path, "ab") as f:
            f.write(b"\1" * (50 * 1024))
        st["avail"] = 35.0
        time.sleep(0.6)
        with open(path, "ab") as f:
            f.write(b"\2" * (50 * 1024))
        st["avail"] = 50.0
        time.sleep(0.55)
        with open(path, "ab") as f:
            f.write(b"\3" * (50 * 1024))
        st["avail"] = 60.0

    th = threading.Thread(target=writer, daemon=True)
    lv.start()
    th.start()
    res = lv.wait_result(30)
    check("일시 정체 뒤 다시 증가 — 끝냄", lv.done() is True)
    check("일시 정체를 종료로 오인하지 않음", res.get("ok") is True
          and abs(res.get("커버리지", 0) - 60.0) <= 1.0, (res.get("커버리지"), res.get("이유")))
    check("종료 확인 중 안내·이어짐 기록",
          any(("녹화 종료 확인" in m or "잠시 더 지켜본" in m or "멈췄습니다" in m)
              for m in st["logs"])
          and any("다시 커졌습니다" in m for m in st["logs"]),
          st["logs"][:10])
    check("정체 중 부분 결과로 끝나지 않음", res.get("커버리지", 0) >= 58.0,
          res.get("커버리지"))

    # 명시적 녹화 종료(mark_ended)는 안전 대기보다 먼저 우선
    lv2, st2 = _mock_lv("explicit_end", 60.0, settle=10.0, end_confirm=10.0, poll=0.05,
                        elapsed_grace=0.05)
    lv2.start()
    time.sleep(0.3)
    t0 = time.time()
    lv2.mark_ended()
    res2 = lv2.wait_result(10)
    check("명시적 종료 — 안전 대기 없이 마침", time.time() - t0 < 3.0, time.time() - t0)
    check("명시적 종료 — ok · 끝까지", res2.get("ok") is True
          and abs(res2.get("커버리지", 0) - 60.0) <= 1.0, (res2.get("커버리지"), res2.get("이유")))

    # 종료 뒤 파일이 다시 커지는 경우 — _wait_regrow 가 이어서 읽기, 결과도 완료 아님
    d = _tmp("regrow")
    lp = d / "a.mkv"
    lp.write_bytes(b"\0" * 2048)
    logs3 = []
    lv3 = live_video.LiveVideoAnalyzer(lp, "ffmpeg", {}, ffprobe=None, face=False,
                                       studio=False, log=logs3.append)
    lv3.studio_ok = False

    def appender():
        time.sleep(0.25)
        with open(lp, "ab") as f:
            f.write(b"\3" * 4096)

    threading.Thread(target=appender, daemon=True).start()
    grew = lv3._wait_regrow(1.5)
    check("_wait_regrow — 다시 커지면 True", grew is True)
    check("_wait_regrow — 안내 기록", any("다시 커졌" in m for m in logs3), logs3)

    lv4 = live_video.LiveVideoAnalyzer(lp, "ffmpeg", {}, ffprobe=None, face=False,
                                       studio=True, log=lambda m: None)
    lv4.frames = 10
    lv4.pos = 5.0
    lv4._eof = True
    lv4.studio_ok = True
    lv4.studio_rows = [(0.0, {"studio": True, "단신": False, "리포트앵커": True})]
    lv4._final_size = 10
    lv4._done.set()
    ok4, why4, _d4 = lv4._evaluate(total=5.0, done=True)
    check("마친 뒤 파일이 커지면 완료 아님", ok4 is False
          and any("다시 커졌습니다" in x for x in why4), why4)


# ================================================================ 7) FFmpeg 부분 출력 · 비정상 종료 · HW→SW
def test_ffmpeg_partial_and_fallback():
    section("7) FFmpeg 부분 출력 · 비정상 종료 · HW→SW 폴백")
    d = _tmp("ff")
    script = _write_script(d / "fake_ffmpeg.py", """#!/usr/bin/env python3
import os, sys, time
mode = os.environ.get("FAKE_MODE", "partial_ok")
args = sys.argv[1:]
w, h = 4, 2
fs = w * h * 3
if mode == "sleep":
    time.sleep(30)
    sys.exit(0)
if mode == "partial_ok":
    sys.stdout.buffer.write(b"\\x11" * (fs * 2 + fs // 2))
    sys.stderr.buffer.write(b"[Parsed_showinfo_1 @ 0] n: 0 pts_time:0.0\\n"
                            b"[Parsed_showinfo_1 @ 0] n: 1 pts_time:0.5\\n")
    sys.exit(0)
if mode == "partial_bad":
    sys.stdout.buffer.write(b"\\x22" * (fs * 2 + fs // 2))
    sys.stderr.buffer.write(b"corrupt stream\\n")
    sys.exit(2)
if mode == "hwfail":
    if "-hwaccel" in args:
        sys.exit(1)
    sys.stdout.buffer.write(b"\\x33" * (fs * 2))
    sys.stderr.buffer.write(b"[Parsed_showinfo_1 @ 0] n: 0 pts_time:0.0\\n"
                            b"[Parsed_showinfo_1 @ 0] n: 1 pts_time:0.5\\n")
    sys.exit(0)
if mode == "skew":
    sys.stdout.buffer.write(b"\\x44" * (fs * 2))
    sys.stderr.buffer.write(b"[Parsed_showinfo_1 @ 0] n: 0 pts_time:0.0\\n"
                            b"[Parsed_showinfo_1 @ 0] n: 1 pts_time:0.9\\n")
    sys.exit(0)
sys.exit(0)
""")
    vid = d / "v.mp4"
    vid.write_bytes(b"\0" * 2048)

    def mk():
        lv = live_video.LiveVideoAnalyzer(vid, str(script), {}, ffprobe=None, face=False,
                                          studio=False, log=lambda m: None, chunk=2.0)
        lv._setup()
        fake = types.SimpleNamespace(W=4, H=2, child_kwargs=lambda: {},
                                     _np=lambda: np, hwaccel_args=lambda *a, **k: [],
                                     _hw_failed=lambda *a, **k: None)
        lv._sd = fake
        return lv, fake

    oldenv = os.environ.get("FAKE_MODE")
    try:
        os.environ["FAKE_MODE"] = "partial_ok"
        lv, fake = mk()
        frames = lv._grab(0.0, 2.0)
        check("부분 출력(rc=0) — 온전한 프레임만", len(frames) == 2, len(frames))
        check("부분 출력 — 실제 시각 반영", frames[0][0] == 0.0 and frames[1][0] == 0.5,
              [f[0] for f in frames])
        check("부분 출력 — 마지막 ffmpeg 정보에 프레임 수",
              lv._last_ffmpeg.get("프레임") == 2 and lv._last_ffmpeg.get("rc") == 0,
              lv._last_ffmpeg)
        check("부분 출력 — 실제 읽은 시각 범위 기록",
              lv._last_ffmpeg.get("첫시각") == 0.0 and lv._last_ffmpeg.get("끝시각") == 0.5,
              lv._last_ffmpeg)

        os.environ["FAKE_MODE"] = "partial_bad"
        lv, fake = mk()
        frames = lv._grab(0.0, 2.0)
        check("비정상 종료 — 프레임 버림", frames == [], frames)
        check("비정상 종료 — 오류 코드 기록", lv._last_ffmpeg.get("rc") == 2
              and "rc=2" in lv._last_error, (lv._last_ffmpeg.get("rc"), lv._last_error))

        os.environ["FAKE_MODE"] = "hwfail"
        lv, fake = mk()
        fake.hwaccel_args = lambda *a, **k: ["-hwaccel", "cuda"]
        hw_failed = []
        fake._hw_failed = lambda video, size=(4, 2): hw_failed.append((video, size))
        frames = lv._grab(0.0, 2.0)
        check("HW 디코딩 실패 → SW 로 다시 읽음", len(frames) == 2, len(frames))
        check("hw폴백=True · 기록", lv.hw_fallback is True and bool(hw_failed), lv.hw_fallback)
        check("마지막 ffmpeg 은 SW", lv._last_ffmpeg.get("hw") is False,
              lv._last_ffmpeg)

        # 실제 타임스탬프와 계산 시각이 어긋나면 세고, 실제 시각을 씀
        os.environ["FAKE_MODE"] = "skew"
        lv, fake = mk()
        frames = lv._grab(0.0, 2.0)
        check("타임스탬프 어긋남 카운트", lv.pts_mismatch >= 1, lv.pts_mismatch)
        check("프레임 시각은 실제 타임스탬프", len(frames) == 2 and frames[1][0] == 0.9,
              [f[0] for f in frames])

        # 취소에 0.2초 안에 반응 — 30초 자는 ffmpeg 를 끊음
        os.environ["FAKE_MODE"] = "sleep"
        lv, fake = mk()
        out = {}
        th = threading.Thread(target=lambda: out.setdefault("r", lv._run_ffmpeg([str(script)], 30)))
        th.start()
        time.sleep(0.35)
        t0 = time.time()
        lv.cancel()
        th.join(3.0)
        check("취소 — ffmpeg 즉시 종료", (not th.is_alive()) and time.time() - t0 < 2.5,
              round(time.time() - t0, 2))
        check("취소 — 반환 None · 취소 표시", out.get("r", "x") is None and lv._cancelled is True,
              (out.get("r", "x"), lv._cancelled))
    finally:
        if oldenv is None:
            os.environ.pop("FAKE_MODE", None)
        else:
            os.environ["FAKE_MODE"] = oldenv


# ================================================================ 8) 취소 · 9) 프로그램 종료
def test_cancel_and_exit_cleanup():
    section("8) 분석 도중 사용자 취소 — 빠르게 끝 · 결과 안 씀 / 9) 프로그램 종료 — ffmpeg 정리")
    # 긴 최종 분석 중 취소 — 취소된 결과는 ok=False · 상태 cancelled
    lv, st = _mock_lv("cancel", 600.0, settle=0.1, end_confirm=0.1)
    st["grab_delay"] = 0.2
    lv.start()
    time.sleep(0.3)
    t0 = time.time()
    lv.cancel()
    lv.wait_result(10)
    check("취소 — 빨리 끝남", lv.done() is True and time.time() - t0 < 3.0,
          round(time.time() - t0, 2))
    check("취소 — 최종 결과 쓰지 않음", lv.result().get("ok") is False
          and lv.result().get("스튜디오rows") is None, lv.result().get("상태"))
    check("취소 — 기록", any("취소" in m for m in st["logs"]), st["logs"][-3:])

    # 실제 ffmpeg(대역 스크립트)가 돌고 있을 때 프로그램 종료 정리(cleanup_active_work)
    d = _tmp("exit")
    script = _write_script(d / "sleepy.py", """#!/usr/bin/env python3
import time, sys
time.sleep(30)
""")
    vid = d / "v.mp4"
    vid.write_bytes(b"\0" * 2048)
    lv2 = live_video.LiveVideoAnalyzer(vid, str(script), {}, ffprobe=None, face=False,
                                       studio=False, log=lambda m: None)
    lv2._setup()
    fake = types.SimpleNamespace(W=4, H=2, child_kwargs=lambda: {}, _np=lambda: np,
                                 hwaccel_args=lambda *a, **k: [],
                                 _hw_failed=lambda *a, **k: None)
    lv2._sd = fake
    holder = {}
    th = threading.Thread(target=lambda: holder.setdefault(
        "r", lv2._run_ffmpeg([str(script)], 30)))
    th.start()
    time.sleep(0.4)
    alive_before = sum(1 for p in list(sm._ACTIVE_PROCS) if p.poll() is None)
    n_proc, _n_dir = sm.cleanup_active_work()
    t0 = time.time()
    th.join(3.0)
    check("프로그램 종료 정리 — 돌던 ffmpeg 등록돼 있음", alive_before >= 1, alive_before)
    check("프로그램 종료 정리 — cleanup 이 자식을 끊음", n_proc >= 1, n_proc)
    check("프로그램 종료 정리 — 분석 스레드도 곧 끝남",
          (not th.is_alive()) and time.time() - t0 < 3.0, round(time.time() - t0, 2))

    # 앱 _stop_watchers 가 실시간 화면 분석의 cancel() 을 부르는지 (원문 확인)
    src = (HERE / "ShortsMaker.pyw").read_text(encoding="utf-8")
    sw = src.split("def _stop_watchers", 1)[1].split("def _mark_watch_seen", 1)[0]
    check("_stop_watchers — live_video.cancel() 호출", 'hasattr(_lv, "cancel")' in sw
          and "_lv.cancel()" in sw, sw[-300:])
    wb = src.split("def _watch_begin", 1)[1].split("def show_duration", 1)[0]
    check("_watch_begin — 취소·미완료 결과 거름", 'res.get("취소")' in wb
          and 'res.get("ok")' in wb and "lv.cancel()" in wb, wb[:400])
    # 취소된 작업은 업로드로 이어지지 않음
    mui = (HERE / "mode_ui.py").read_text(encoding="utf-8")
    check("제작 스레드 — 취소하면 썸네일·업로드 전에 멈춤",
          mui.count("self.app.stop_flag.is_set()") >= 3, mui.count("self.app.stop_flag.is_set()"))
    done_src = mui.split("def done(self, made, uploads, drive=None):", 1)[1].split(
        "FONT_PREFER", 1)[0]
    check("done — 취소는 '완료'로 표시하지 않음",
          'set_auto_status("취소"' in done_src and "완료로 표시하지 않습니다" in done_src, "")


# ================================================================ 10) Auto 모드 · 스냅숏
def _load_app():
    return p230._load_app()


def _pump(root, n=20, pause=0.01):
    p230._pump(root, n=n, pause=pause)


def test_auto_mode_and_snapshot():
    section("10) Auto 모드 변경 · 구간만 찾기 · 설정 스냅숏")
    P = p230.mode_ui.LandscapePanel
    ev = threading.Event()
    base_app = types.SimpleNamespace(stop_flag=ev, v_auto_mode=types.SimpleNamespace(get=lambda: "full"),
                                     log=lambda *a, **k: None,
                                     set_auto_status=lambda *a, **k: None)
    p = object.__new__(P)
    p.app = base_app
    p.v = {}
    p._job = {"auto_mode": "segments", "auto_start": True, "confirm_only": False}
    p._auto_start = True
    p._confirm_only = False
    check("구간만 찾기 — 자동 시작 금지", p._job_auto_allowed() is False)
    p._job = {"auto_mode": "full"}
    check("full — 자동 시작 허용", p._job_auto_allowed() is True)
    p._confirm_only = True
    check("확인 후 제작(confirm_only) — 자동 시작 금지", p._job_auto_allowed() is False)
    p._confirm_only = False
    ev.set()
    check("취소(stop_flag) — 자동 시작 금지", p._job_auto_allowed() is False)
    ev.clear()
    p._auto_start = False
    check("auto_start 꺼짐 — 자동 시작 금지", p._job_auto_allowed() is False)

    # 실제 App 으로 — 스냅숏이 중간 변경을 견디는지
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    tmp = _tmp("auto_job")
    try:
        mod = _load_app()
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 50)
        app.set_mode("land")
        _pump(root, 30)
        pl = app.land_panel
        video = _make_color_video(tmp / "v.mp4", sec=4.0)

        started, statuses = [], []
        real_start, real_status = pl.start, app.set_auto_status
        pl.start = lambda *a, **k: started.append(k)
        app.set_auto_status = lambda stage, detail="", file="": statuses.append((stage, detail, file))
        try:
            reps = [{"no": 1, "start": 0.5, "end": 3.0, "score": 1.0, "찾음": True,
                     "자동진행": True, "자동구간": True, "방식": "화면", "길이": 2.5,
                     "제목": "자동 제목", "설명": "자동 설명",
                     "기사": "자동 제목\n자동 설명", "검토이유": [], "종류": "리포트",
                     "시작신뢰도": 0.9, "끝신뢰도": 0.85,
                     "판단근거": ["시작 [0.90] 앵커 화면 ✓", "끝 [0.85] 앵커 복귀 ✓"]}]
            # (a) 작업 시작 스냅숏은 full — 분석 중 segments 로 바꿔도 이번 작업은 이어서 제작
            pl.v["video"].set(str(video))
            app.busy = False
            app.v_auto_mode.set("full")
            job = pl._begin_job(video, {"마커": 1}, auto_start=True, confirm_only=False,
                                face_opt={"늘리기": True})
            app.v_auto_mode.set("segments")          # 중간에 바뀜
            pl._auto_start = True
            pl._confirm_only = False
            pl._found_source = "자동"
            pl.apply_face_reports(reps, {"뺀구간": [], "방식": "화면"})
            _pump(root, 15)
            check("스냅숏(full) — 중간에 segments 로 바꿔도 이번 작업은 자동 시작",
                  len(started) == 1 and started[0].get("job", {}).get("auto_mode") == "full",
                  started)
            check("스냅숏 — 시작 설정 그대로 넘김",
                  started and started[0].get("job", {}).get("S", {}).get("마커") == 1
                  and started[0].get("job", {}).get("S", {}).get("구간1사용") is True
                  and str(started[0].get("job", {}).get("S", {}).get("구간1시작")) ==
                  lm.fmt_clock_fine(0.5),
                  started[0].get("job", {}).get("S") if started else None)
            check("스냅숏 — 분석이 찾은 구간 시간이 S 에 반영",
                  started and started[0].get("job", {}).get("S", {}).get("구간1끝") ==
                  lm.fmt_clock_fine(3.0), started[0].get("job", {}).get("S") if started else None)

            # (b) 작업 시작 스냅숏은 segments — 분석 중 full 로 바꿔도 자르기·업로드 금지
            started.clear(); statuses.clear()
            app.v_auto_mode.set("segments")
            pl.video_path()  # (메서드)
            pl._begin_job(video, {"마커": 2}, auto_start=True, confirm_only=False,
                          face_opt={"늘리기": True})
            app.v_auto_mode.set("full")             # 작업 중에 사용자가 바꿈
            pl._auto_start = True
            pl._confirm_only = False
            pl._found_source = "자동"
            app.busy = False
            pl.apply_face_reports(reps, {"뺀구간": [], "방식": "화면"})
            _pump(root, 15)
            check("구간만 찾기 스냅숏 — 중간에 full 로 바꿔도 자르기/업로드 안 함",
                  started == [], started)
            check("구간만 찾기 스냅숏 — '구간 찾기 완료' 안내",
                  any(s[0] == "구간 찾기 완료" for s in statuses), statuses)

            # (c) _confirm_only=True 면 auto_start 여도 시작하지 않음
            started.clear(); statuses.clear()
            pl._job = {"auto_mode": "full", "auto_start": True}
            pl._auto_start = True
            pl._confirm_only = True
            pl._found_source = "자동"
            app.busy = False
            pl.apply_face_reports(reps, {"뺀구간": [], "방식": "화면"})
            _pump(root, 15)
            check("confirm_only — 자동 제작 안 함", started == [], started)
            check("confirm_only — _confirm_only 해제", pl._confirm_only is False)

            # (d) start(job=) 는 지금 화면 설정(self.settings)을 다시 읽지 않음
            S_snap = pl.settings()
            S_snap["_스냅숏표시"] = 777
            S_snap["구간1사용"] = True
            S_snap["구간1시작"] = "00:00.0"
            S_snap["구간1끝"] = "00:02.0"
            seen = {}
            old_es = lm.enabled_segments
            real_settings = pl.settings

            def bomb_settings():
                raise AssertionError("스냅숏을 줬는데 지금 설정을 다시 읽었습니다")

            def fake_es(S, total=None, *a, **k):
                seen["S"] = dict(S)
                return []

            pl.settings = bomb_settings
            lm.enabled_segments = fake_es
            try:
                real_start(job={"video": str(video), "S": S_snap, "yt": False,
                                 "out": str(tmp), "auto_mode": "full"})
            except AssertionError as e:
                seen["err"] = str(e)
            finally:
                pl.settings = real_settings
                lm.enabled_segments = old_es
            check("start(job) — 화면 설정 다시 안 읽음", "err" not in seen, seen.get("err"))
            check("start(job) — 스냅숏 설정으로 구간 계산",
                  seen.get("S", {}).get("_스냅숏표시") == 777, seen.get("S", {}).get("_스냅숏표시"))
        finally:
            pl.start, app.set_auto_status = real_start, real_status
            app.v_watch.set(False)
            try:
                pl.v["watch"].set(False)
            except Exception:
                pass
    finally:
        try:
            sm.설정파일 = old_ini
            sm.invalidate_settings_cache()
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 11) 사용자 수정 보존
def test_user_edits_preserved():
    section("11) 사용자 수정 기사·제목·설명 보존 · 자동 생성분만 정리")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    tmp = _tmp("user_edit")
    try:
        mod = _load_app()
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 50)
        app.set_mode("land")
        _pump(root, 30)
        pl = app.land_panel
        video = _make_color_video(tmp / "v.mp4", sec=4.0)
        pl.v["video"].set(str(video))
        app.set_auto_status = lambda *a, **k: None
        app.busy = False

        def rep(no, title, desc):
            return {"no": no, "start": 0.5 * no, "end": 0.5 * no + 2.0, "score": 1.0,
                    "찾음": True, "자동진행": True, "자동구간": True, "방식": "화면",
                    "길이": 2.0, "제목": title, "설명": desc,
                    "기사": title + "\n" + desc, "검토이유": [],
                    "종류": "리포트", "시작신뢰도": 0.9, "끝신뢰도": 0.9,
                    "판단근거": ["근거"]}

        # 1번은 사용자가 고치고, 2번은 자동으로 둠
        pl._auto_start = False
        pl._confirm_only = False
        pl._job = None
        pl._found_source = "자동"
        pl.apply_face_reports([rep(1, "자동 제목1", "자동 설명1"),
                               rep(2, "자동 제목2", "자동 설명2")],
                              {"뺀구간": [], "방식": "화면"})
        _pump(root, 15)
        check("자동 기사·제목·설명 채워짐",
              "자동 제목1" in (pl._articles.get(1) or "")
              and pl.v["yt1_title"].get() == "자동 제목1"
              and (pl._seg_desc or {}).get(1) == "자동 설명1",
              (pl._articles.get(1), pl.v["yt1_title"].get(), pl._seg_desc))
        # 사용자가 1번 기사·제목·설명을 고침
        pl.set_article(1, "사용자 기사 제목\n사용자 본문")
        pl.v["yt1_title"].set("사용자 제목")
        pl._seg_desc[1] = "사용자 설명"
        pl.clear_auto_articles()
        _pump(root, 10)
        check("사용자 기사 보존", "사용자 본문" in (pl._articles.get(1) or ""), pl._articles.get(1))
        check("사용자 제목 보존", pl.v["yt1_title"].get() == "사용자 제목", pl.v["yt1_title"].get())
        check("사용자 설명 보존", (pl._seg_desc or {}).get(1) == "사용자 설명", pl._seg_desc)
        check("자동 기사(2번) 정리", (pl._articles.get(2) or "") == "", pl._articles.get(2))
        check("자동 제목(2번) 정리", pl.v["yt2_title"].get() == "", pl.v["yt2_title"].get())
        check("자동 설명(2번) 정리", 2 not in (pl._seg_desc or {}), pl._seg_desc)

        # 다음 녹화의 자동 결과가 와도 사용자가 고친 값은 덮지 않음
        pl._found_source = "자동"
        pl.apply_face_reports([rep(1, "새 자동 제목1", "새 자동 설명1")],
                              {"뺀구간": [], "방식": "화면"})
        _pump(root, 15)
        check("새 자동 결과 — 사용자 기사 유지", "사용자 본문" in (pl._articles.get(1) or ""),
              pl._articles.get(1))
        check("새 자동 결과 — 사용자 제목 유지", pl.v["yt1_title"].get() == "사용자 제목",
              pl.v["yt1_title"].get())
        check("새 자동 결과 — 사용자 설명 유지", (pl._seg_desc or {}).get(1) == "사용자 설명",
              pl._seg_desc)
    finally:
        try:
            sm.설정파일 = old_ini
            sm.invalidate_settings_cache()
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 12) 시간 누락 · 중복
def test_time_gap_duplicate():
    section("12) 분석 결과의 시간 누락 · 중복 — 검증")
    lv, st = _mock_lv("gap", 5.0, settle=0.1, end_confirm=0.1)
    lv._setup()
    fakesd = lv._sd

    def frame(t):
        return (round(float(t), 3), np.zeros((2, 4, 3), dtype=np.uint8))

    first = [frame(0.0), frame(0.5), frame(1.0)]
    fakesd.pending.extend(t for t, _ in first)
    lv._append(first, advance=1.5)
    # 1.5초 한 칸이 비고 2.0초부터 이어짐 → 누락
    second = [frame(2.0), frame(2.5)]
    fakesd.pending.extend(t for t, _ in second)
    lv._append(second, advance=3.0)
    check("시간 누락 감지", lv.gaps == [(1.0, 2.0)], lv.gaps)
    # 겹치는 프레임 2.5 다시 → 중복으로 세고 rows 는 하나만
    third = [frame(2.5), frame(3.0)]
    fakesd.pending.extend(t for t, _ in third)
    lv._append(third, advance=3.5)
    check("중복 프레임 건너뜀", lv.overlaps >= 1, lv.overlaps)
    ts = [t for t, _ in lv.studio_rows]
    check("rows 시간 순서 유지·중복 없음", ts == sorted(ts) and len(ts) == len(set(ts))
          and ts == [0.0, 0.5, 1.0, 2.0, 2.5, 3.0], ts)
    lv._eof = True
    lv.pos = 3.0
    lv._probe_seconds = lambda: 3.0
    ok, why, _d = lv._evaluate(total=3.0, done=True)
    check("누락이 있으면 정상 완료 아님", ok is False
          and any("시간 누락" in x for x in why), why)

    # 청크 경계 — 누락·중복 없는 정상 분석(모의)
    lv2, st2 = _mock_lv("chunk_ok", 120.0, settle=0.05, end_confirm=0.05)
    lv2.start()
    res2 = lv2.wait_result(30)
    rows = lv2.studio_rows
    diffs = [round(rows[i + 1][0] - rows[i][0], 3) for i in range(len(rows) - 1)]
    check("청크 경계 누락 없음", not res2.get("시간누락") and res2.get("ok") is True,
          res2.get("시간누락"))
    check("청크 경계 중복 없음", res2.get("중복건너뜀") == 0, res2.get("중복건너뜀"))
    check("프레임 간격 일정(0.5초)", all(abs(d - 0.5) < 1e-6 for d in diffs),
          sorted(set(diffs))[:5])

    # VFR 영상 판별 — ffprobe 대역
    d = _tmp("vfr")
    vid = d / "v.mp4"
    vid.write_bytes(b"\0" * 2048)
    vfr_probe = _write_script(d / "vfr_probe.sh", """#!/bin/sh
case "$*" in
  *r_frame_rate*) printf '30/1\\n25/1\\n' ;;
  *) echo 10.0 ;;
esac
""")
    cfr_probe = _write_script(d / "cfr_probe.sh", """#!/bin/sh
case "$*" in
  *r_frame_rate*) printf '30/1\\n30/1\\n' ;;
  *) echo 10.0 ;;
esac
""")
    lv3 = live_video.LiveVideoAnalyzer(vid, "ffmpeg", {}, ffprobe=str(vfr_probe), face=False,
                                       studio=True, log=lambda m: None)
    lv4 = live_video.LiveVideoAnalyzer(vid, "ffmpeg", {}, ffprobe=str(cfr_probe), face=False,
                                       studio=True, log=lambda m: None)
    check("VFR 영상 판별", lv3._probe_vfr() is True, lv3._vfr)
    check("CFR 영상은 VFR 아님", lv4._probe_vfr() is False, lv4._vfr)
    check("result 에 vfr 표시", "vfr" in lv3.result(), list(lv3.result().keys())[:5])


# ================================================================ 자동 구간 검증
def test_auto_validate():
    section("자동 구간 검증 — 얼굴만으로 경계 확정 금지 · 종류 구분 · 검토 대상")
    # 신호 만들기: 0~7 / 7~14 / 14~20 리포트, 7·14에 앵커 화면
    srows = []
    for i in range(0, 41):
        t = i * 0.5
        anchor = (0 <= t < 1.5) or (7.0 <= t < 8.5) or (14.0 <= t < 15.5)
        srows.append((t, {"studio": anchor, "단신": False, "비율": 0.08,
                          "score": 0.7 if anchor else 0.2, "리포트앵커": anchor}))
    frows = [(i * 0.5, (0 <= i * 0.5 < 1.5) or (7.0 <= i * 0.5 < 8.5) or (14.0 <= i * 0.5 < 15.5),
              0.7 if ((0 <= i * 0.5 < 1.5) or (7.0 <= i * 0.5 < 8.5) or (14.0 <= i * 0.5 < 15.5))
              else 0.1) for i in range(0, 41)]
    words = []
    for a, b in ((1.5, 7.0), (8.5, 14.0), (15.5, 20.0)):
        for j in range(10):
            ws = a + j * 0.5
            words.append((ws, min(b, ws + 0.4), "소식입니다"))
    words.append((19.0, 19.5, "기자입니다"))

    base = [{"no": 1, "start": 0.0, "end": 7.0, "찾음": True, "제목": "기사1"},
            {"no": 2, "start": 7.0, "end": 14.0, "찾음": True, "제목": "기사2"}]
    found, info = av.validate_auto_segments(
        base, {}, words=words, face_rows=frows, studio_rows=srows, total=20.0,
        face_thr=0.42, face_comp=0.35)
    check("정상 리포트 — 자동 진행", all(f["자동진행"] for f in found),
          [(f["no"], f["검토이유"]) for f in found])
    check("정상 리포트 — 신뢰도·근거 붙음",
          all(0 <= f["시작신뢰도"] <= 1 and 0 <= f["끝신뢰도"] <= 1
              and len(f["판단근거"]) >= 2 for f in found),
          found[0].get("판단근거"))
    check("정상 — 종류 리포트", all(f["종류"] == "리포트" for f in found),
          [f["종류"] for f in found])
    check("info 검토수 0", info.get("검토수") == 0 and info.get("검증") is True, info.get("검토수"))

    # 얼굴만 있는 데이터 — 얼굴 검출만으로 경계 확정 금지
    found2, info2 = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 7.0, "찾음": True, "제목": "기사1"}], {},
        words=[], face_rows=frows, studio_rows=[], total=20.0, face_thr=0.42, face_comp=0.35)
    f2 = found2[0]
    check("얼굴만 — 자동 진행 금지", f2["자동진행"] is False, f2["검토이유"])
    check("얼굴만 — 이유에 '얼굴 검출만으로'",
          any("얼굴 검출만으로" in x for x in f2["검토이유"]), f2["검토이유"])
    check("info 검토수 1", info2.get("검토수") == 1, info2.get("검토수"))

    # 단신(파란 배경)
    dan_rows = [(i * 0.5, {"studio": i * 0.5 < 3.0, "단신": i * 0.5 < 3.0, "비율": 0.7,
                           "score": 0.8, "리포트앵커": False}) for i in range(0, 20)]
    f3, _ = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 5.0, "찾음": True, "제목": "단신"}], {},
        words=[], face_rows=None, studio_rows=dan_rows, total=10.0)
    check("단신 구분 · 검토 대상", f3[0]["종류"] == "단신" and f3[0]["자동진행"] is False,
          (f3[0]["종류"], f3[0]["검토이유"]))

    # 예고·광고
    prev_words = [(0.5, 1.5, "잠시 후 예고입니다"), (1.6, 3.0, "다음 소식 알려드립니다")]
    f4, _ = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 5.0, "찾음": True, "제목": "예고"}], {},
        words=prev_words, face_rows=None, studio_rows=[], total=10.0)
    check("예고·광고 구분 · 검토 대상", f4[0]["종류"] == "예고·광고"
          and f4[0]["자동진행"] is False, (f4[0]["종류"], f4[0]["검토이유"]))

    # 인터뷰·현장 — 화면·얼굴은 있으나 앵커가 아님
    iv_srows = [(i * 0.5, {"studio": False, "단신": False, "비율": 0.05, "score": 0.2,
                           "리포트앵커": False}) for i in range(0, 20)]
    f5, _ = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 8.0, "찾음": True, "제목": "인터뷰"}], {},
        words=[(1.0, 1.5, "현장에 나가 있습니다")], face_rows=None, studio_rows=iv_srows,
        total=10.0)
    check("인터뷰·현장 구분 · 검토 대상", f5[0]["종류"] == "인터뷰·현장"
          and f5[0]["자동진행"] is False, (f5[0]["종류"], f5[0]["검토이유"]))

    # 앵커 재등장 — 구간 안쪽에 앵커가 다시 이어짐
    re_srows = []
    for i in range(0, 30):
        t = i * 0.5
        anchor = (0 <= t < 1.5) or (10.0 <= t < 12.5)
        re_srows.append((t, {"studio": anchor, "단신": False, "비율": 0.05,
                             "score": 0.8 if anchor else 0.2, "리포트앵커": anchor}))
    f6, _ = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 14.0, "찾음": True, "제목": "재등장"}], {},
        words=[], face_rows=None, studio_rows=re_srows, total=15.0)
    check("앵커 재등장 구분 · 검토 대상", f6[0]["종류"] == "앵커 재등장"
          and f6[0]["자동진행"] is False, (f6[0]["종류"], f6[0]["검토이유"]))

    # 분석 실패(화면·얼굴 없이 발화만) → 검토 대상
    f7, _ = av.validate_auto_segments(
        [{"no": 1, "start": 0.0, "end": 8.0, "찾음": True, "제목": "음성만"}], {},
        words=[(1.0, 2.0, "소식입니다"), (7.0, 7.5, "기자입니다")], face_rows=None,
        studio_rows=None, total=10.0)
    check("음성만 — 검토 대상", f7[0]["종류"] == "음성만" and f7[0]["자동진행"] is False,
          (f7[0]["종류"], f7[0]["검토이유"]))
    check("검증 — 판단근거에 시작·끝 모두", len(f7[0]["판단근거"]) >= 2
          and any("시작" in x for x in f7[0]["판단근거"])
          and any("끝" in x for x in f7[0]["판단근거"]), f7[0]["판단근거"])
    # find_auto_segments 가 새 필드를 돌려주는지 (시그니처 확인)
    check("find_auto_segments — 검증 연동", "auto_validate" in
          (HERE / "landscape_maker.py").read_text(encoding="utf-8"))


# ================================================================ 13) 배포판 포함
def test_packaging_includes_new_module():
    section("13) Windows·macOS 배포판(spec/build/workflow)에 신규 모듈 포함")
    win_spec = (HERE / "ShortsMaker.spec").read_text(encoding="utf-8")
    mac_spec = (HERE / "ShortsMaker-mac.spec").read_text(encoding="utf-8")
    bi_src = (HERE / "build_installer.py").read_text(encoding="utf-8")
    check("윈도우 spec hiddenimports 에 auto_validate", '"auto_validate"' in win_spec)
    check("맥 spec hiddenimports 에 auto_validate", '"auto_validate"' in mac_spec)
    check("build_installer APP_FILES 에 auto_validate.py", "auto_validate.py" in bi.APP_FILES)
    check("build_installer 설치 후 대조 목록에도 auto_validate.py", bi_src.count("auto_validate.py") >= 2,
          bi_src.count("auto_validate.py"))
    check("앱 소스가 auto_validate 를 실제로 import", "import auto_validate" in
          (HERE / "landscape_maker.py").read_text(encoding="utf-8"))
    names = vie.local_module_names()
    used, missing, _startup = vie.module_closure(HERE, "ShortsMaker.pyw", names)
    check("import 추적에 auto_validate 포함", "auto_validate" in used
          and not missing, (used if "auto_validate" not in used else missing))
    wf_win = (HERE / ".github" / "workflows" / "build-windows-installer.yml").read_text(encoding="utf-8")
    wf_mac = (HERE / ".github" / "workflows" / "build-mac-dmg.yml").read_text(encoding="utf-8")
    check("Windows 워크플로 — build_installer.py 빌드 · --verify",
          "python build_installer.py" in wf_win and "--verify" in wf_win)
    check("macOS 워크플로 — ShortsMaker-mac.spec 사용", "ShortsMaker-mac.spec" in wf_mac)
    check("신규 모듈 파일 존재·문법", (HERE / "auto_validate.py").is_file()
          and bool(av.validate_auto_segments))


def main():
    print("쇼츠 메이커 v2.3.1 검사 — 실시간 분석 안정성")
    prev.main()
    print()
    test_chunk_memory()
    test_final_remainder()
    test_timeout()
    test_classify_failure()
    test_face_only_failure()
    test_stall_regrow()
    test_ffmpeg_partial_and_fallback()
    test_cancel_and_exit_cleanup()
    test_auto_mode_and_snapshot()
    test_user_edits_preserved()
    test_time_gap_duplicate()
    test_auto_validate()
    test_packaging_includes_new_module()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for item in FAIL:
            print("  ✖", item[0] if isinstance(item, tuple) else item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
