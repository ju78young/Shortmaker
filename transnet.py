# -*- coding: utf-8 -*-
"""TransNetV2 ONNX — 장면 전환(샷 경계) 찾기 · 쇼츠 메이커 v2.1.5

무엇을 하나
  영상의 화면이 바뀌는 지점(하드 컷 · 디졸브 · 페이드)을 딥러닝 모델로 찾습니다.
  지금까지 쓰던 OpenCV 히스토그램 방식(`studio_detect.scene_cuts`)은 디졸브·
  페이드처럼 서서히 바뀌는 경계를 놓치기 쉽습니다. TransNetV2 는 100장(4초)을
  한 묶음으로 보고 경계를 잡으므로 그런 경계도 잡아냅니다.

어떻게
  · 모델: 48×27 RGB 100장 → 프레임별 '전환일 확률' (이미 sigmoid 적용, 0~1)
      입력   `input`  float32 [1, 100, 27, 48, 3] · 값 0~255 (모델이 /255 를 함)
      출력   두 개 [1, 100, 1] — 단일 프레임(하드 컷) 확률, many-hot(전환 구간) 확률
      (출력 이름이 `534`·`535` 처럼 숫자인 판이 있어 이름 대신 모양으로 고릅니다)
  · onnxruntime 만 씁니다. cv2·numpy 는 프레임을 다루는 데만 씁니다.
  · 모델이 없거나 onnxruntime 이 없으면 **아무 일도 하지 않고** 빈 목록을 돌려줍니다.
    부르는 쪽은 언제나 예전 OpenCV 방식으로 안전하게 되돌아갈 수 있습니다.

모델 내려받기
  https://huggingface.co/elya5/transnetv2/resolve/main/transnetv2.onnx (약 31MB, MIT)
  프로그램 폴더의 `transnet_models/` 에 둡니다 — 얼굴 모델(`face_models/`)과 같은 방식.
"""
from __future__ import annotations

import os
import subprocess
import urllib.request
from pathlib import Path

MODEL_DIR_NAME = "transnet_models"
MODEL_NAME = "transnetv2.onnx"
MODEL_URL = "https://huggingface.co/elya5/transnetv2/resolve/main/transnetv2.onnx"
MODEL_MIN_BYTES = 5 * 1024 * 1024     # 이보다 작으면 받다 만 파일(LFS 포인터 등)로 봅니다
W, H = 48, 27                         # 모델 입력 한 장 크기 (가로 48 · 세로 27)
WINDOW = 100                          # 한 번에 보는 장수 (4초 @ 25fps)
STRIDE = 50                           # 창을 옮기는 간격 — 가운데 50장만 씁니다
FPS = 25.0                            # 모델이 배운 프레임레이트
THRESHOLD = 0.5                       # 이 확률을 넘으면 경계
NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


# ---------------------------------------------------------------- 폴더·상태
def _base(base=None):
    if base is not None:
        return Path(base)
    try:
        import shorts_maker as sm
        return Path(sm.BASE)
    except Exception:
        return Path(__file__).resolve().parent


def model_dir(base=None):
    d = _base(base) / MODEL_DIR_NAME
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


def model_path(base=None):
    return model_dir(base) / MODEL_NAME


def _size_text(n):
    try:
        n = int(n)
    except Exception:
        return "없음"
    if n >= 1048576:
        return f"{n / 1048576:.1f}MB"
    if n >= 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n}B"


def has_ort():
    """onnxruntime 을 지금 쓸 수 있는가 (묶인 앱에서도 확인)"""
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def model_state(base=None):
    """모델 파일 상태 → {'있음','크기','크기글자','경로','주소','onnxruntime','사용가능'}"""
    p = model_path(base)
    try:
        size = int(p.stat().st_size)
    except OSError:
        size = 0
    ok = size >= MODEL_MIN_BYTES
    ort = has_ort()
    return {"있음": ok, "크기": size, "크기글자": _size_text(size) if ok else "없음",
            "파일": MODEL_NAME, "경로": str(p), "주소": MODEL_URL,
            "onnxruntime": ort, "사용가능": bool(ok and ort),
            "안내": ("TransNetV2 준비됨 (" + _size_text(size) + ")" if ok and ort else
                     ("모델 없음 — 받으면 디졸브·페이드 경계까지 잡습니다" if not ok else
                      "onnxruntime 이 없습니다 — OpenCV 방식으로 찾습니다"))}


def available(base=None):
    """지금 TransNetV2 로 경계를 찾을 수 있는가 — 없으면 예전 방식으로 되돌아감"""
    st = model_state(base)
    return bool(st["사용가능"])


def download(progress=None, should_stop=None, base=None, timeout=120):
    """모델을 받아 `transnet_models/transnetv2.onnx` 에 둡니다 → Path (이미 있으면 건너뜀)"""
    st = model_state(base)
    dest = Path(st["경로"])
    if st["있음"]:
        if progress:
            progress(f"TransNetV2 모델 이미 있음 ({st['크기글자']})")
        return dest
    if not has_ort():
        raise RuntimeError("onnxruntime 이 없어 TransNetV2 를 쓸 수 없습니다 — "
                           "프로그램을 다시 설치하거나 [py] 로 onnxruntime 을 설치해 주세요")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".받는중")
    if progress:
        progress(f"TransNetV2 모델 내려받는 중... ({MODEL_URL})")
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=timeout) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("content-length") or 0)
            done = 0
            while True:
                if should_stop and should_stop():
                    raise RuntimeError("사용자가 취소했습니다")
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(f"TransNetV2 모델 {int(done * 100 / total)}% "
                             f"({done / 1048576:.1f}/{total / 1048576:.1f}MB)")
        if tmp.stat().st_size < MODEL_MIN_BYTES:
            raise RuntimeError("내려받은 파일이 너무 작습니다 (받다 만 파일일 수 있음)")
        tmp.replace(dest)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    if progress:
        progress(f"TransNetV2 모델 받음 ({_size_text(dest.stat().st_size)})")
    return dest


# ---------------------------------------------------------------- 추론
_SESSIONS = {}
_CPU_SESSIONS = {}


def _provider_plan():
    """가속 실행기 우선 목록 — face_insight 와 같은 규칙(v2.1.7), 없으면 CPU 만"""
    try:
        import face_insight as fi
        return fi.provider_plan("auto")
    except Exception:
        return [["CPUExecutionProvider"]]


def _session(path=None, base=None):
    """onnxruntime 세션 하나를 만들어 둡니다 (같은 파일은 다시 열지 않음)

    v2.1.7 — CPU 고정 대신 GPU·NPU 실행기를 먼저 시도하고, 안 되면 CPU 로 내려갑니다.
    """
    p = Path(path) if path else model_path(base)
    key = str(p)
    if key in _SESSIONS:
        return _SESSIONS[key]
    import onnxruntime as ort
    opts = ort.SessionOptions()
    try:
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) - 1)
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        # v2.2.0 — 얼굴 세션과 번갈아 돌 때 스핀 대기로 코어를 뺏지 않게
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    except Exception:
        pass
    sess = None
    for provs in _provider_plan():
        try:
            if provs is None:
                sess = ort.InferenceSession(str(p), sess_options=opts)
            else:
                sess = ort.InferenceSession(str(p), sess_options=opts, providers=list(provs))
            break
        except Exception:
            sess = None
    if sess is None:
        sess = ort.InferenceSession(str(p), sess_options=opts,
                                    providers=["CPUExecutionProvider"])
    _SESSIONS[key] = sess
    return sess


def _cpu_session(base=None):
    """CPU 로만 여는 세션 — 가속 실행기가 추론 중 죽었을 때 씁니다 (v2.1.7)"""
    p = model_path(base)
    key = str(p)
    if key in _CPU_SESSIONS:
        return _CPU_SESSIONS[key]
    import onnxruntime as ort
    opts = ort.SessionOptions()
    try:
        opts.log_severity_level = 3
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) - 1)
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    except Exception:
        pass
    sess = ort.InferenceSession(str(p), sess_options=opts,
                                providers=["CPUExecutionProvider"])
    _CPU_SESSIONS[key] = sess
    return sess


def _run(session, feed, base=None):
    """추론 한 번 — 가속 실행기가 실패하면 CPU 세션으로 한 번더 (v2.1.7)"""
    name = session.get_inputs()[0].name
    try:
        return session.run(None, {name: feed})
    except Exception:
        pass
    sess = _cpu_session(base)
    return sess.run(None, {sess.get_inputs()[0].name: feed})


def _pick_outputs(outs):
    """두 출력(단일 프레임 · many-hot)을 구분 — 이름이 숫자인 판이 있어 값으로 판단

    단일 프레임 확률은 경계 한 장에서만 크고, many-hot 은 그 주변까지 퍼집니다.
    """
    if not outs:
        return None, None
    if len(outs) == 1:
        return outs[0], outs[0]
    a, b = outs[0], outs[1]
    # 퍼진 정도(0.3 넘는 장 수)가 적은 쪽을 단일 프레임으로
    spread_a = int((a >= 0.3).sum())
    spread_b = int((b >= 0.3).sum())
    return (a, b) if spread_a <= spread_b else (b, a)


def probs_from_frames(frames, session=None, base=None):
    """프레임 배열 (N, 27, 48, 3) uint8/float → 프레임별 전환 확률 (N,) float

    창(100장)을 50장씩 옮기며 가운데 50장의 예측만 이어 붙입니다 (TransNetV2 방식).
    """
    import numpy as np
    if session is None:
        session = _session(base=base)
    arr = np.asarray(frames, dtype="float32")
    if arr.ndim == 3:
        arr = arr[None, ...]
    n = int(arr.shape[0])
    if n <= 0:
        return np.zeros((0,), dtype="float32")
    # 값은 0~255 그대로 (모델이 /255 를 합니다)
    if float(arr.max(initial=0.0)) <= 1.5:
        arr = arr * 255.0
    probs = np.full((n,), -1.0, dtype="float32")
    if n < WINDOW:                        # 짧은 구간 — 뒤를 0 으로 채워 한 번에
        pad = np.zeros((WINDOW - n, H, W, 3), dtype="float32")
        feed = np.concatenate([arr, pad], axis=0)[None, ...]
        outs = _run(session, feed, base=base)
        single, many = _pick_outputs(outs)
        if single is not None:
            probs[:] = np.asarray(single, dtype="float32").reshape(-1)[:n]
        return np.clip(probs, 0.0, 1.0)
    starts = list(range(0, max(1, n - WINDOW + 1), STRIDE))
    if starts[-1] + WINDOW < n:
        starts.append(n - WINDOW)
    for k, s in enumerate(starts):
        chunk = arr[s:s + WINDOW][None, ...]
        outs = _run(session, chunk, base=base)
        single, many = _pick_outputs(outs)
        if single is None:
            continue
        single = np.asarray(single, dtype="float32").reshape(-1)
        many = np.asarray(many, dtype="float32").reshape(-1)
        if k == 0:
            lo, hi = 0, min(WINDOW, n)          # 첫 창은 앞쪽을 다 씀
        elif s + WINDOW >= n:
            lo, hi = WINDOW // 2, WINDOW        # 마지막 창은 뒤쪽을 다 씀
        else:
            lo, hi = WINDOW // 4, WINDOW * 3 // 4
        for i in range(lo, hi):
            idx = s + i
            if idx >= n:
                break
            probs[idx] = max(float(single[i]), float(many[i]))
    # 창이 닿지 않은 자리(아주 드묾)는 0
    probs[probs < 0] = 0.0
    return np.clip(probs, 0.0, 1.0)


def boundary_times(probs, fps=FPS, t0=0.0, threshold=THRESHOLD, min_gap=0.30):
    """프레임별 확률 → 경계 시각 목록 (올라서는 첫 프레임 = 바뀐 장면의 첫 프레임)

    임계값을 넘는 장이 이어지면(디졸브·페이드) **한 번만** 셉니다.
    """
    import numpy as np
    p = np.asarray(probs, dtype="float32").reshape(-1)
    if p.size == 0:
        return []
    thr = float(threshold)
    out = []
    armed = True
    last = None
    for i in range(p.size):
        v = float(p[i])
        if armed and v >= thr:
            # 확률이 이어지는 경우(디졸브·페이드)에도 경계 하나만 —
            #   가까운 5장 안에서 **가장 센 장**을 경계로 보되, 그 장이 나가는 장면의
            #   마지막 프레임이므로 +1 장(= 바뀐 장면의 첫 프레임)으로 옮깁니다.
            j = i
            for k in range(i, min(i + 5, p.size)):
                if float(p[k]) > float(p[j]):
                    j = k
            idx = min(j + 1, p.size - 1)
            t = round(float(t0) + idx / float(fps or FPS), 3)
            if last is None or abs(t - last) >= float(min_gap):
                out.append(t)
                last = t
            armed = False
        elif v < thr * 0.6:               # 확률이 충분히 내려가야 다음 경계를 셉니다
            armed = True
    return out


def read_frames(ffmpeg, video, t0, t1, fps=FPS, timeout=180):
    """영상의 [t0, t1] 을 48×27 RGB 로 → (N, 27, 48, 3) uint8 (없으면 빈 배열)

    v2.2.0 — 하드웨어 디코딩(-hwaccel)을 먼저 시도하고, 안 되면 바로 소프트웨어로.
    """
    import numpy as np
    t0 = max(0.0, float(t0))
    dur = max(0.04, float(t1) - t0)
    hw = []
    try:
        import studio_detect as sd
        hw = sd.hwaccel_args(ffmpeg, video, t0, size=(sd.W, sd.H))
    except Exception:
        hw = []

    def _cmd(hw_args):
        return [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
                *hw_args,
                "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
                "-an", "-sn", "-vf", f"fps={float(fps):g},scale={W}:{H}",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

    def _run(cmd):
        try:
            kw = {}
            try:
                import studio_detect as sd
                kw = sd.child_kwargs()
            except Exception:
                kw = {"creationflags": NOWIN} if os.name == "nt" else {}
            return subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)
        except Exception:
            return None

    r = _run(_cmd(hw))
    if (r is None or r.returncode != 0 or not r.stdout) and hw:
        try:
            import studio_detect as sd
            sd._hw_failed(video, (sd.W, sd.H))
        except Exception:
            pass
        r = _run(_cmd([]))
    if r is None or r.returncode != 0 or not r.stdout:
        return np.zeros((0, H, W, 3), dtype="uint8")
    raw = np.frombuffer(r.stdout, dtype=np.uint8)
    n = raw.size // (W * H * 3)
    if n <= 0:
        return np.zeros((0, H, W, 3), dtype=np.uint8)
    return raw[:n * W * H * 3].reshape(n, H, W, 3)


def cuts(ffmpeg, video, t0, t1, base=None, threshold=THRESHOLD, fps=FPS,
         session=None, timeout=180):
    """[t0, t1] 안의 장면 전환 시각 — 모델·onnxruntime 이 없으면 빈 목록(예외 없음)"""
    if not ffmpeg or not video:
        return []
    if not available(base) and session is None:
        return []
    frames = read_frames(ffmpeg, video, t0, t1, fps=fps, timeout=timeout)
    if not len(frames):
        return []
    try:
        probs = probs_from_frames(frames, session=session, base=base)
    except Exception:
        return []
    return boundary_times(probs, fps=fps, t0=t0, threshold=threshold)


def scene_cuts(ffmpeg, video, t0, t1, base=None, threshold=THRESHOLD,
               fallback=None, session=None):
    """TransNetV2 먼저 → 못 찾으면 `fallback(t0, t1)` (예전 OpenCV 방식)

    부르는 쪽은 언제나 이 함수만 부르면 됩니다 — 모델이 없어도 동작이 같습니다.
    """
    got = cuts(ffmpeg, video, t0, t1, base=base, threshold=threshold, session=session)
    if got:
        return got
    if fallback:
        try:
            return list(fallback(t0, t1) or [])
        except Exception:
            return []
    return []


def lines(base=None):
    """화면·진행 기록용 한 줄"""
    st = model_state(base)
    if st["사용가능"]:
        return f"장면 전환 모델: TransNetV2 ONNX ({st['크기글자']}) — 디졸브·페이드 경계까지"
    return "장면 전환 모델: TransNetV2 없음 — OpenCV(히스토그램) 방식으로 찾습니다"
