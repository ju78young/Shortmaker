# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.7 검사 — 속도 최적화 4가지(GPU 실행기 · 경계 한 번 훑기 · 하드웨어 디코딩 · 동시 인코딩)

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v217.py      (화면 검사는 Xvfb 필요)

  확인하는 것
    1) 버전 v2.1.7 · 릴리즈 노트 · 버전 이력 · README · 사용법
    2) 얼굴 인식 실행기 — GPU/NPU(CUDA · DirectML · CoreML · QNN) 우선, 열리지 않으면 CPU
       · 환경 변수로 끄기 · 추론 중 실패하면 그 모델만 CPU 로 다시
    3) TransNetV2 도 같은 실행기 규칙 · 추론 실패 시 CPU 폴백
    4) 구간 경계 — 가까운 구간은 한 창으로 묶어 한 번만 훑기(구간 4개 → 화면 전환 4회 → 3회)
       · 스냅 결과는 예전(구간마다)과 똑같음
    5) 프레임 추출 — -hwaccel 프로빙 · 실패하면 즉시 소프트웨어 디코딩 · 영상별로 기억
    6) 16:9 다중 구간 — 2~3개씩 동시 인코딩 · 중지 · 실패한 구간은 차례로 다시 · 진행률 잠금
"""
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v216 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm           # noqa: E402
import face_insight as fi           # noqa: E402
import landscape_maker as lm        # noqa: E402
import studio_detect as sd          # noqa: E402
import transnet as tn               # noqa: E402
import article_match as am          # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm217_{name}_"))


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.1.7 · 릴리즈 노트 · 버전 이력 · README · 사용법")
    import build_installer as bi
    check("APP_VERSION = 2.1.7 이상", sm.APP_VERSION in ("2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    check("설치형 VERSION = 2.1.7 이상", bi.VERSION in ("2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    notes = HERE / "docs/release-notes-v2.1.7.md"
    check("릴리즈 노트 있음", notes.is_file(), str(notes))
    body = notes.read_text(encoding="utf-8") if notes.is_file() else ""
    for word, why in (("v2.1.7", "버전"), ("실행기", "GPU 실행기"), ("경계", "경계 한 번 훑기"),
                      ("hwaccel", "하드웨어 디코딩"), ("동시", "동시 인코딩")):
        check(f"릴리즈 노트에 {why}", word in body, body[:80])
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.1.7", "| v2.1.7 |" in vh, "")
    check("README 제목 v2.1.7", text_of("README.md").splitlines()[0].rstrip().endswith(("v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          text_of("README.md").splitlines()[0])
    check("README 에 v2.1.7 절", "## v2.1.7" in text_of("README.md"), "")
    check("README 에 v2.1.8 절", "## v2.1.8" in text_of("README.md"), "")
    check("사용법 제목 v2.1.7", text_of("사용법.txt").splitlines()[0].strip() in ("쇼츠 메이커 v2.1.7 사용법",
                                                            "쇼츠 메이커 v2.1.8 사용법", "쇼츠 메이커 v2.1.9 사용법", "쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법"),
          text_of("사용법.txt").splitlines()[0])
    check("맥 사용법 제목 v2.1.7",
          text_of("맥_사용법.txt").splitlines()[0].strip().startswith(("쇼츠 메이커 v2.1.7",
                                                                         "쇼츠 메이커 v2.1.8", "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")),
          text_of("맥_사용법.txt").splitlines()[0])


# ================================================================ 2) 얼굴 실행기
def _fake_ort(available, fail_providers=()):
    """onnxruntime 흉내 — 지정한 실행기로 열면 실패하게 (GPU 없는 PC 와 같은 상황)"""
    mod = types.ModuleType("onnxruntime")
    mod.get_available_providers = lambda: list(available)
    made = []

    class SessionOptions:
        log_severity_level = 0
        intra_op_num_threads = 1
        inter_op_num_threads = 1

    class Sess:
        def __init__(self, path, providers):
            self.path = path
            self.providers = list(providers)

        def get_providers(self):
            return list(self.providers)

        def get_inputs(self):
            return [types.SimpleNamespace(name="input")]

        def run(self, names, feed):
            return [feed]

    def InferenceSession(path, sess_options=None, providers=None):
        provs = list(providers or ["CPUExecutionProvider"])
        if any(p in fail_providers for p in provs):
            raise RuntimeError("Specified provider is not in available provider names")
        made.append(provs)
        return Sess(path, provs)

    mod.SessionOptions = SessionOptions
    mod.InferenceSession = InferenceSession
    return mod, made


class _Sess:
    """추론만 하는 가짜 세션 — fail=True 면 실행 중 죽습니다"""

    def __init__(self, outs=None, fail=False, name="input"):
        self.outs = outs
        self.fail = fail
        self.name = name

    def get_inputs(self):
        return [types.SimpleNamespace(name=self.name)]

    def run(self, names, feed):
        if self.fail:
            raise RuntimeError("CUDA failure: device lost")
        return self.outs


def test_face_providers():
    section("2) 얼굴 (SCRFD+ArcFace) — GPU/NPU 실행기 우선 · CPU 폴백 · 추론 실패 재시도")
    check("가속 후보 순서 함수", callable(fi.accel_order), fi.accel_order)
    check("실행기 이름표에 CUDA·DirectML·CoreML",
          all(k in fi.PROVIDER_LABEL for k in ("CUDAExecutionProvider", "DmlExecutionProvider",
                                              "CoreMLExecutionProvider")), list(fi.PROVIDER_LABEL))
    # CPU 만 있는 환경 (이 검사 환경과 같음) — 가속을 시도하지 않고 CPU 하나로
    plan = fi.provider_plan(available=["CPUExecutionProvider"])
    check("CPU 만 있으면 CPU 하나", plan and plan[0] == ["CPUExecutionProvider"], plan)
    check("마지막은 onnxruntime 기본값", plan[-1] is None, plan)
    # GPU 가 있는 환경 — 가속을 먼저 넣고 CPU 를 뒤에
    plan2 = fi.provider_plan(available=["DmlExecutionProvider", "CPUExecutionProvider"])
    check("DirectML 먼저", plan2[0] == ["DmlExecutionProvider", "CPUExecutionProvider"], plan2)
    check("하나씩도 시도", ["DmlExecutionProvider", "CPUExecutionProvider"] in plan2
          and ["CPUExecutionProvider"] in plan2, plan2)
    plan3 = fi.provider_plan(prefer="CUDAExecutionProvider",
                             available=["CUDAExecutionProvider", "CPUExecutionProvider"])
    check("지정 실행기 먼저", plan3[0][0] == "CUDAExecutionProvider", plan3)
    # 환경 변수로 끄기
    old = os.environ.get(fi.PROVIDER_ENV)
    os.environ[fi.PROVIDER_ENV] = "cpu"
    try:
        plan4 = fi.provider_plan(available=["CUDAExecutionProvider", "CPUExecutionProvider"])
        check("SHORTS_ORT_PROVIDER=cpu → CPU 만", plan4 == [["CPUExecutionProvider"]], plan4)
    finally:
        if old is None:
            os.environ.pop(fi.PROVIDER_ENV, None)
        else:
            os.environ[fi.PROVIDER_ENV] = old
    check("이름표 CUDA", "CUDA" in fi.provider_label(["CUDAExecutionProvider", "CPUExecutionProvider"]),
          fi.provider_label(["CUDAExecutionProvider", "CPUExecutionProvider"]))
    check("이름표 CPU", fi.provider_label(["CPUExecutionProvider"]) == "CPU",
          fi.provider_label(["CPUExecutionProvider"]))

    # 세션 열기 — 가속으로 안 열리면 CPU 로 내려감
    tmp = _tmp("prov")
    model = tmp / "m.onnx"
    model.write_bytes(b"x" * 2048)
    saved = sys.modules.get("onnxruntime")
    try:
        mod, made = _fake_ort(["DmlExecutionProvider", "CPUExecutionProvider"],
                              fail_providers=("DmlExecutionProvider",))
        sys.modules["onnxruntime"] = mod
        sess, used = fi._open_session(model)
        check("가속 실패 → CPU 로 열림", used == ["CPUExecutionProvider"], used)
        check("CPU 로 실제 열림", made and made[-1] == ["CPUExecutionProvider"], made)
        mod2, made2 = _fake_ort(["DmlExecutionProvider", "CPUExecutionProvider"])
        sys.modules["onnxruntime"] = mod2
        sess2, used2 = fi._open_session(model)
        check("가속 성공 — DirectML 사용", "DmlExecutionProvider" in used2, used2)
        check("첫 시도가 가속+CPU", made2 and made2[0][0] == "DmlExecutionProvider", made2)
    finally:
        if saved is not None:
            sys.modules["onnxruntime"] = saved
        else:
            sys.modules.pop("onnxruntime", None)

    # 추론이 중간에 죽으면 CPU 로 다시
    eng = fi.Engine()
    eng._sess_det = _Sess(fail=True)
    eng._det_name = "input"
    eng._det_path = model
    eng.providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    good = _Sess(outs=["det-결과"])
    real_open = fi._open_session
    fi._open_session = lambda path, prefer=None: (good, ["CPUExecutionProvider"])
    try:
        got = eng._run("det", [1, 2, 3])
        check("추론 실패 → CPU 재시도 성공", got == ["det-결과"], got)
        check("CPU 폴백 표시", eng.cpu_fallback is True, eng.cpu_fallback)
        check("폴백 안내 글", "CPU" in eng.provider_text(), eng.provider_text())
        got2 = eng._run("det", [4])
        check("다음 추론도 CPU 세션으로", got2 == ["det-결과"], got2)
    finally:
        fi._open_session = real_open
    # 끝내 실패하면 예전처럼 '얼굴 없음'
    eng2 = fi.Engine()
    eng2._sess_det = _Sess(fail=True)
    eng2._det_name = "input"
    eng2._det_path = model
    fi._open_session = lambda path, prefer=None: (None, None)
    try:
        check("CPU 도 실패하면 None", eng2._run("det", [1]) is None, "")
    finally:
        fi._open_session = real_open

    st = fi.engine_state()
    for key in ("실행기", "가속", "실행기후보", "가능실행기"):
        check(f"engine_state — {key}", key in st, list(st))
    check("engine_state 줄에 실행기", (st["실행기"] or "") in st["줄"], st["줄"])


# ================================================================ 3) TransNetV2 실행기
def test_transnet_providers():
    section("3) TransNetV2 — 같은 실행기 규칙 · 추론 실패 시 CPU 폴백")
    plan = tn._provider_plan()
    check("실행기 목록", isinstance(plan, list) and plan, plan)
    check("CPU 가 들어 있음", any(p and "CPUExecutionProvider" in p for p in plan), plan)
    check("마지막은 기본값", plan[-1] is None, plan)
    tmp = _tmp("tn")
    model = tmp / "transnetv2.onnx"
    model.write_bytes(b"x" * 2048)
    saved = sys.modules.get("onnxruntime")
    try:
        mod, made = _fake_ort(["DmlExecutionProvider", "CPUExecutionProvider"])
        sys.modules["onnxruntime"] = mod
        tn._SESSIONS.clear()
        sess = tn._session(path=model)
        check("가속 먼저 열기", made and made[0][0] == "DmlExecutionProvider", made)
        check("세션 열림", sess is not None, sess)
    finally:
        tn._SESSIONS.clear()
        if saved is not None:
            sys.modules["onnxruntime"] = saved
        else:
            sys.modules.pop("onnxruntime", None)

    bad = _Sess(fail=True)
    good = _Sess(outs=["probs"])
    real_cpu = tn._cpu_session
    tn._cpu_session = lambda base=None: good
    try:
        got = tn._run(bad, [0.0, 1.0])
        check("추론 실패 → CPU 세션으로 다시", got == ["probs"], got)
    finally:
        tn._cpu_session = real_cpu


# ================================================================ 4) 경계 한 번 훑기
def test_boundary_scan():
    section("4) 구간 경계 — 가까운 구간은 한 창으로 묶어 한 번만 훑기")
    rows = [(100.0, 130.0), (128.0, 150.0), (400.0, 430.0), (1200.0, 1230.0)]
    wins = lm.boundary_windows(rows, total=3600.0)
    check("가까운 구간은 하나로", len(wins) == 3, wins)
    for s, e in rows:
        check(f"구간 {s:.0f} 가 창 하나에 들어감",
              any(a <= max(0.0, s - 8.0) + 0.01 and b >= e + 8.0 - 0.01 for a, b in wins), wins)
    far = lm.boundary_windows([(10.0, 20.0), (300.0, 310.0)], total=600.0)
    check("멀면 따로", len(far) == 2, far)
    long_span = lm.boundary_windows([(0.0, 200.0), (190.0, 400.0)], total=1000.0)
    check("긴 묶음은 290초씩 나눔", all(b - a <= lm.BOUND_SCAN_MAX + 0.01 for a, b in long_span),
          long_span)
    # v2.2.0 — 구간 전체가 아니라 시작·끝 경계 띠(±4초 스냅 범위)만 훑습니다
    check("경계 띠만 — [0,4] · [178,212] · [396,412]",
          long_span == [(0.0, 4.0), (178.0, 212.0), (396.0, 412.0)], long_span)
    for s, e in [(0.0, 200.0), (190.0, 400.0)]:
        for p in (s, e):
            check(f"{p:.0f}초 ±4초 스냅 창이 한 창에 덮임",
                  any(a <= max(0.0, p - 4.0) + 0.01 and b >= p + 4.0 - 0.01 for a, b in long_span),
                  long_span)

    calls = {"scene": 0, "sil": 0}
    real_scene, real_sil = lm.detect_scene_cuts, lm.detect_silences

    edge = sorted(round(p + d, 2) for r in rows for p in r for d in (-0.6, -0.3))

    def fake_scene(ff, vid, t0=0.0, dur=None, **k):
        calls["scene"] += 1
        a, b = float(t0), float(t0) + float(dur or 0)
        return [p for p in edge if a - 0.01 <= p <= b + 0.01]

    def fake_sil(ff, vid, t0=0.0, dur=None, **k):
        calls["sil"] += 1
        a, b = float(t0), float(t0) + float(dur or 0)
        return [p for p in edge if a - 0.01 <= p <= b + 0.01]

    lm.detect_scene_cuts, lm.detect_silences = fake_scene, fake_sil
    try:
        lm._bound_cache.clear()
        lm._bound_spans.clear()
        found = [{"no": i + 1, "찾음": True, "start": s, "end": e}
                 for i, (s, e) in enumerate(rows)]
        out = lm._snap_found_rows("ffmpeg", "/video/a.mp4", [dict(r) for r in found], total=3600.0)
        used = dict(calls)
        check("화면 전환 3회만 (예전 4회)", used["scene"] == 3, used)
        check("무음 3회만 (예전 4회)", used["sil"] == 3, used)
        check("구간 4개 그대로", len(out) == 4, out)

        # 예전 방식(구간마다 따로 훑기)과 결과가 같은지 — prepare 를 끄면 v2.1.6 그대로
        calls["scene"] = calls["sil"] = 0
        lm._bound_spans.clear()
        lm._bound_cache.clear()
        real_prep = lm.prepare_boundaries
        lm.prepare_boundaries = lambda *a, **k: []
        try:
            base_out = lm._snap_found_rows("ffmpeg", "/video/a.mp4",
                                           [dict(r) for r in found], total=3600.0)
        finally:
            lm.prepare_boundaries = real_prep
        base = [(round(float(f["start"]), 2), round(float(f["end"]), 2)) for f in base_out]
        got = [(round(float(f["start"]), 2), round(float(f["end"]), 2)) for f in out]
        check("결과가 예전과 같음", got == base, f"{got} vs {base}")
        check("예전 방식은 4회+4회", calls["scene"] == 4 and calls["sil"] == 4, calls)
        # 두 번째 호출은 기억해 둔 것을 그대로 씀 (전체를 다시 훑지 않음)
        lm._bound_spans.clear()
        lm._bound_cache.clear()
        calls["scene"] = calls["sil"] = 0
        lm._snap_found_rows("ffmpeg", "/video/a.mp4", [dict(r) for r in found], total=3600.0)
        first = dict(calls)
        check("처음에는 3회", first == {"scene": 3, "sil": 3}, first)
        calls["scene"] = calls["sil"] = 0
        lm._snap_found_rows("ffmpeg", "/video/a.mp4", [dict(r) for r in found], total=3600.0)
        check("다시 부르면 훑지 않음", calls["scene"] == 0 and calls["sil"] == 0, calls)
    finally:
        lm.detect_scene_cuts, lm.detect_silences = real_scene, real_sil
        lm._bound_cache.clear()
        lm._bound_spans.clear()


# ================================================================ 5) 하드웨어 디코딩
def test_hwaccel():
    section("5) 프레임 추출 — 하드웨어 디코딩 · 실패하면 바로 소프트웨어")
    check("디코더 후보", len(sd.hwaccel_candidates()) >= 1, sd.hwaccel_candidates())
    sd.hwaccel_clear()
    check("영상이 없으면 가속 안 씀", sd.hwaccel_args("ffmpeg", "/no/such/video.mp4") == [], "")

    tmp = _tmp("hw")
    video = tmp / "v.mp4"
    video.write_bytes(b"0" * 4096)
    real_run = sd.subprocess.run
    calls = []
    try:
        class _R:
            def __init__(self, rc, out=b""):
                self.returncode = rc
                self.stdout = out
                self.stderr = b""

        def ok_probe(cmd, **kw):
            calls.append(list(cmd))
            return _R(0, b"\0" * (sd.W * sd.H * 3))

        sd.subprocess.run = ok_probe
        sd.hwaccel_clear()
        got = sd.hwaccel_args("ffmpeg", video)
        check("가속 인자", got[:1] == ["-hwaccel"] and got[1] == sd.hwaccel_candidates()[0], got)
        check("프로브 명령에 -hwaccel", any("-hwaccel" in c for c in calls), calls[:1])
        check("이름", sd.hwaccel_used("ffmpeg", video) == sd.hwaccel_candidates()[0],
              sd.hwaccel_used("ffmpeg", video))
        calls.clear()
        sd.hwaccel_args("ffmpeg", video)
        check("한 번 해 보면 기억", not calls, calls)

        # 가속으로 받다가 실패 → 즉시 소프트웨어로 다시 (프레임은 정상)
        frames_w = sd.W * sd.H * 3
        seen = []

        def fail_hw(cmd, **kw):
            seen.append(list(cmd))
            if "-hwaccel" in cmd and "0.4" in cmd:      # 프로브는 성공
                return _R(0, b"\0" * frames_w)
            if "-hwaccel" in cmd:                        # 실제 추출은 실패
                return _R(1, b"")
            return _R(0, b"\0" * frames_w * 2)

        sd.subprocess.run = fail_hw
        sd.hwaccel_clear()
        frames = sd.grab_frames("ffmpeg", video, 0.0, 1.0, fps=2.0)
        check("실패해도 프레임은 받음", len(frames) == 2, len(frames))
        check("가속 시도 뒤 소프트웨어", any("-hwaccel" in c for c in seen)
              and any("-hwaccel" not in c for c in seen), len(seen))
        check("그 영상은 다시 시도 안 함", sd._HW_CACHE and
              list(sd._HW_CACHE.values())[-1] == [], sd._HW_CACHE)

        # 프로브가 실패하면 아예 가속을 쓰지 않음
        def no_hw(cmd, **kw):
            seen.append(list(cmd))
            return _R(1, b"")

        sd.subprocess.run = no_hw
        sd.hwaccel_clear()
        sd.hwaccel_args("ffmpeg", video)
        check("가속 없음으로 기억", list(sd._HW_CACHE.values())[-1] == [], sd._HW_CACHE)

        # 환경 변수로 끄기 — 프로브조차 하지 않음
        os.environ[sd.HWACCEL_ENV] = "0"
        sd.hwaccel_clear()
        seen.clear()
        check("SHORTS_HWACCEL=0", sd.hwaccel_args("ffmpeg", video) == [] and not seen, seen)
        os.environ.pop(sd.HWACCEL_ENV, None)
    finally:
        sd.subprocess.run = real_run
        sd.hwaccel_clear()


# ================================================================ 6) 동시 인코딩
def test_parallel_segments():
    section("6) 16:9 다중 구간 — 2~3개씩 동시 인코딩 · 중지 · 실패하면 차례로 다시")
    check("기본 워커 2~3", 2 <= lm.LAND_WORKERS <= 3, lm.LAND_WORKERS)
    check("구간 수만큼만", lm.land_workers(2) == 2, lm.land_workers(2))
    check("구간 1개면 1", lm.land_workers(1) == 1, lm.land_workers(1))
    old = os.environ.get(lm.LAND_WORKERS_ENV)
    os.environ[lm.LAND_WORKERS_ENV] = "1"
    try:
        check("환경 변수로 1", lm.land_workers(5) == 1, lm.land_workers(5))
    finally:
        if old is None:
            os.environ.pop(lm.LAND_WORKERS_ENV, None)
        else:
            os.environ[lm.LAND_WORKERS_ENV] = old
    check("설정 동시제작", lm.land_workers(5, {"동시제작": "2"}) == 2,
          lm.land_workers(5, {"동시제작": "2"}))
    check("진행률 잠금", callable(lm.progress_guard(None)), lm.progress_guard)
    check("음성 인식은 한 번에 하나", "with _TRANSCRIBE_LOCK:" in text_of("landscape_maker.py"), "")

    real_make, real_dur = lm.make_landscape, lm.duration_of
    tmp = _tmp("par")
    video = tmp / "src.mp4"
    video.write_bytes(b"0" * 1024)
    out_dir = tmp / "out"
    made_names = []
    stamp = []
    fail_once = {"start": 20.0}

    def fake_make(ff, ffp, vid, out, S, logos, start=0.0, end=0.0, progress=None,
                  should_stop=None):
        stamp.append((round(float(start), 1), time.time()))
        if progress:
            progress(f"만드는 중 {start:g}")
        if should_stop and should_stop():
            return None
        time.sleep(0.18)
        if abs(float(start) - fail_once["start"]) < 0.01:
            fail_once["start"] = -1.0
            raise RuntimeError("OpenEncodeSessionEx failed: session limit")
        Path(out).write_bytes(b"mp4")
        made_names.append((round(float(start), 1), Path(out).name))
        return Path(out)

    lm.make_landscape, lm.duration_of = fake_make, (lambda ffp, v: 100.0)
    logs = []
    try:
        segs = [(1, 0, 10), (2, 20, 30), (3, 40, 50), (4, 60, 70)]
        t0 = time.time()
        made = lm.make_landscape_segments("ff", "ffp", video, out_dir, {"자막사용": False},
                                          (None, None), segments=segs,
                                          progress=logs.append)
        elapsed = time.time() - t0
        check("4개 다 만듦(실패 1개는 다시)", [m["no"] for m in made] == [1, 2, 3, 4], made)
        check("번호 차례대로", [round(m["start"], 1) for m in made] == [0.0, 20.0, 40.0, 60.0],
              [m["start"] for m in made])
        check("동시에 만든다(순차 0.72초보다 빠름)", elapsed < 0.72, round(elapsed, 2))
        check("동시에 시작한 구간이 있다", len({round(t, 2) for _s, t in stamp}) < len(stamp), stamp)
        check("실패하면 차례로 다시", any("다시" in m for m in logs), logs[-3:])
        check("파일 생김", all(Path(m["path"]).is_file() for m in made), [str(m["path"]) for m in made])
        check("진행률 줄", any("구간" in m for m in logs), logs[:2])
        check("동시 안내", any("동시에" in m for m in logs), logs[:1])

        # 중지 — 시작 전에 멈추면 아무것도 만들지 않음
        logs.clear()
        stop = threading.Event()
        stop.set()
        made2 = lm.make_landscape_segments("ff", "ffp", video, out_dir, {"자막사용": False},
                                           (None, None), segments=segs,
                                           progress=logs.append, should_stop=stop.is_set)
        check("중지하면 안 만듦", made2 == [], made2)
    finally:
        lm.make_landscape, lm.duration_of = real_make, real_dur

    # 구간이 하나면 예전처럼 차례로
    made3 = None
    lm.make_landscape, lm.duration_of = fake_make, (lambda ffp, v: 100.0)
    try:
        made3 = lm.make_landscape_segments("ff", "ffp", video, out_dir, {"자막사용": False},
                                          (None, None), segments=[(1, 0, 5)],
                                          progress=lambda m: None)
        check("한 구간도 만든다", len(made3) == 1 and Path(made3[0]["path"]).is_file(), made3)
    finally:
        lm.make_landscape, lm.duration_of = real_make, real_dur

    # 어떤 구간이든 끝내 실패하면 예전처럼 오류로 알림
    def always_fail(*a, **k):
        raise RuntimeError("ffmpeg 오류: no space left")

    lm.make_landscape, lm.duration_of = always_fail, (lambda ffp, v: 100.0)
    try:
        raised = None
        try:
            lm.make_landscape_segments("ff", "ffp", video, out_dir, {"자막사용": False},
                                       (None, None), segments=segs[:2], progress=lambda m: None)
        except Exception as e:
            raised = e
        check("실패는 그대로 알림", raised is not None and "no space" in str(raised), raised)
    finally:
        lm.make_landscape, lm.duration_of = real_make, real_dur


def main():
    print("쇼츠 메이커 v2.1.7 검사")
    prev.main()
    print()
    test_version_docs()
    test_face_providers()
    test_transnet_providers()
    test_boundary_scan()
    test_hwaccel()
    test_parallel_segments()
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
