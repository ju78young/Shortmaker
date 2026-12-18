# -*- coding: utf-8 -*-
"""InsightFace(SCRFD + ArcFace) 얼굴 엔진 — 쇼츠 메이커 v2.1.0

왜 넣었나
  기존 `YuNet + SFace`(OpenCV)는 정면·큰 얼굴은 잘 잡지만, 방송 화면처럼
  **측면·작은 얼굴·조명이 다른 앵커**는 인식률이 낮았습니다. 사용자 요청으로
  InsightFace 의 **SCRFD(얼굴 탐지) + ArcFace w600k_r50(얼굴 인식)** 을 1순위 엔진으로 넣고,
  YuNet + SFace 는 설치가 안 되거나 가벼운 쪽을 고를 때 쓰는 폴백으로 남깁니다.

어떻게 도나 (dlib 불필요 · onnxruntime 만)
  · 모델 두 개를 `face_models/` 에 한 번만 내려받습니다.
      - det_10g.onnx   (SCRFD, 16.2MB)  — 얼굴 상자 + 눈·코·입 5점
      - w600k_r50.onnx (ArcFace, 166MB) — 512차원 얼굴 특징
  · 내려받은 파일은 `face_anchor.model_dirs()` 가 보는 폴더면 어디든 됩니다
    (프로그램 폴더 → 쓰기 가능한 대체 폴더 순서). 사내망이면 직접 넣어도 됩니다.
  · onnxruntime 이 없으면 `engine_state()['준비']` 가 False 가 되고,
    쇼츠메이커는 자동으로 YuNet + SFace 로 넘어갑니다(얼굴 인식 자체를 끄지 않음).

모델 주소
  · https://huggingface.co/public-data/insightface/resolve/main/models/buffalo_l/det_10g.onnx
  · https://huggingface.co/public-data/insightface/resolve/main/models/buffalo_l/w600k_r50.onnx
  · 통째로: https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip
            (zip 안의 det_10g.onnx · w600k_r50.onnx 두 파일만 쓰면 됩니다)

검사(tests_v210.py)는 onnxruntime·모델이 없어도 돌도록, 만들기 함수를 인자로 바꿔 끼울 수 있게
했습니다(`Engine(detector=..., embedder=...)`).
"""
from __future__ import annotations

import math
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- 모델
MODEL_FILES = {
    "scrfd": ("det_10g.onnx",
              "https://huggingface.co/public-data/insightface/resolve/main/models/"
              "buffalo_l/det_10g.onnx"),
    "arcface": ("w600k_r50.onnx",
                "https://huggingface.co/public-data/insightface/resolve/main/models/"
                "buffalo_l/w600k_r50.onnx"),
}
# 가벼운 대안( buffalo_s ) — 166MB 를 받기 어려운 곳에서 고를 수 있게 주소만 남겨 둡니다
LIGHT_FILES = {
    "scrfd": ("det_500m.onnx",
              "https://huggingface.co/public-data/insightface/resolve/main/models/"
              "buffalo_s/det_500m.onnx"),
    "arcface": ("w600k_mbf.onnx",
                "https://huggingface.co/public-data/insightface/resolve/main/models/"
                "buffalo_s/w600k_mbf.onnx"),
}
ZIP_URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
DET_SIZE = 640                 # SCRFD 입력 크기 (정사각 레터박스)
DET_SCORE = 0.6                # 얼굴 검출 신뢰도 하한
NMS_THRESHOLD = 0.4
# ArcFace 정렬 기준점 (insightface arcface_dst — 112×112)
ARCFACE_DST = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                        [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float32)
SIM_MIN = 0.42                 # 같은 사람으로 볼 코사인 유사도 (ArcFace 1:1 검증 기준)
SIM_MIN_COMPANION = 0.35       # 복합 판단에서 다른 신호와 함께 볼 때의 보조 기준

_ENGINE_CACHE = {}


# ---------------------------------------------------------------- 실행기 (GPU·NPU 우선, v2.1.7)
# v2.1.6 까지는 `CPUExecutionProvider` 하나로 고정해, GPU 가 있는 PC 에서도 얼굴 인식이
# CPU 로만 돌았습니다. 지금은 onnxruntime 이 알려 주는 가속 실행기(CUDA · DirectML · CoreML ·
# QNN…)를 먼저 쓰고, 그것이 열리지 않거나 추론 도중 실패하면 CPU 로 되돌아갑니다.
#   · SHORTS_ORT_PROVIDER=cpu   → 가속을 끄고 CPU 로만 (문제 확인용)
#   · SHORTS_ORT_PROVIDER=CUDAExecutionProvider,DmlExecutionProvider → 쓸 실행기를 직접 지정
PROVIDER_ENV = "SHORTS_ORT_PROVIDER"

PROVIDER_LABEL = {
    "CoreMLExecutionProvider": "Apple GPU(CoreML)",
    "CUDAExecutionProvider": "NVIDIA GPU(CUDA)",
    "TensorrtExecutionProvider": "NVIDIA GPU(TensorRT)",
    "DmlExecutionProvider": "GPU·NPU(DirectML)",
    "QNNExecutionProvider": "NPU(QNN)",
    "ROCMExecutionProvider": "AMD GPU(ROCm)",
    "OpenVINOExecutionProvider": "OpenVINO",
    "CPUExecutionProvider": "CPU",
}


def available_providers():
    """이 onnxruntime 이 실제로 제공하는 실행기 목록 (없으면 빈 목록)"""
    try:
        import onnxruntime as ort
        return [str(p) for p in (ort.get_available_providers() or [])]
    except Exception:
        return []


def accel_order():
    """가속 실행기 우선순위 — 지금 운영체제에서 쓸 만한 것부터 (v2.1.7)

    macOS 는 CoreML(Apple GPU·Neural Engine), Windows 는 DirectML(GPU·NPU)·CUDA·QNN,
    그 밖에는 CUDA·ROCm·OpenVINO 순서로 봅니다.
    """
    if sys.platform == "darwin":
        order = ["CoreMLExecutionProvider"]
    elif os.name == "nt":
        order = ["DmlExecutionProvider", "CUDAExecutionProvider",
                 "QNNExecutionProvider", "TensorrtExecutionProvider"]
    else:
        order = ["CUDAExecutionProvider", "ROCMExecutionProvider", "OpenVINOExecutionProvider"]
    order += ["CUDAExecutionProvider", "DmlExecutionProvider", "ROCMExecutionProvider",
              "OpenVINOExecutionProvider"]      # 위 목록에 없던 것도 있으면 뒤에서
    return order


def provider_plan(prefer=None, available=None):
    """시도할 실행기 묶음 목록 (앞이 우선 · 마지막은 늘 CPU) — 검사에서 바꿔 끼울 수 있음

    onnxruntime 은 여러 실행기를 함께 넘기면 앞의 것이 없을 때 뒤로 넘어가지만,
    판에 따라 그 자리에서 실패하는 경우가 있어 **함께 넘긴 것 → 하나씩 → CPU** 순서로
    모두 시도합니다. 마지막 None 은 onnxruntime 기본값(설치된 그대로)입니다.
    """
    av = list(available if available is not None else available_providers())
    cpu = ["CPUExecutionProvider"] if "CPUExecutionProvider" in av else []
    if not av:
        return [None]
    env = (os.environ.get(PROVIDER_ENV) or "").strip()
    off = env.lower() in ("cpu", "off", "none") or str(prefer or "").lower() in ("cpu", "off")
    if off:
        return [cpu] if cpu else [None]
    accel = []
    if env:
        want = [p.strip() for p in env.split(",") if p.strip()]
        accel = [p for p in want if p in av and p != "CPUExecutionProvider"]
    if not accel:
        accel = [p for p in accel_order() if p in av and p != "CPUExecutionProvider"]
        if str(prefer or "") not in ("", "auto") and str(prefer) in av \
                and str(prefer) != "CPUExecutionProvider":
            accel = [str(prefer)] + [p for p in accel if p != str(prefer)]
    plan = []
    if accel:
        plan.append(accel + cpu)                 # 여러 개를 함께 (보통 가장 빠름)
        plan += [[a] + cpu for a in accel]       # 하나씩도 (함께 넘기면 실패하는 판 대비)
    if cpu:
        plan.append(cpu)
    plan.append(None)                            # onnxruntime 기본값
    out, seen = [], set()
    for p in plan:
        key = tuple(p or ())
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def provider_label(used=None):
    """실제로 열린 실행기 목록 → 화면용 짧은 이름 ('NVIDIA GPU(CUDA)' · 'CPU' …)"""
    used = [str(p) for p in (used or [])]
    for p in used:
        if p != "CPUExecutionProvider" and p in PROVIDER_LABEL:
            return PROVIDER_LABEL[p]
    if used:
        return "CPU"
    return ""


def _open_session(path, prefer=None):
    """모델 파일 하나를 엽니다 → (세션, 실제로 열린 실행기 목록)

    가속 실행기로 열리지 않으면 다음 후보, 마지막에는 CPU 로 내려갑니다 (v2.1.7).
    """
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    # v2.2.0 — SCRFD·ArcFace 세션을 번갈아 부를 때 스핀 대기로 서로 코어를 뺏지 않게
    #   (실측 224.6 → 141.4 ms/장) · 화면용으로 코어 하나를 남깁니다
    try:
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    except Exception:
        pass
    try:
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) - 1)
        opts.inter_op_num_threads = 1
    except Exception:
        pass
    errs = []
    for provs in provider_plan(prefer):
        try:
            if provs is None:
                sess = ort.InferenceSession(str(path), sess_options=opts)
            else:
                sess = ort.InferenceSession(str(path), sess_options=opts, providers=list(provs))
        except Exception as e:
            errs.append(f"{'+'.join(provs) if provs else '기본'}: {e}")
            continue
        try:
            used = [str(p) for p in (sess.get_providers() or [])]
        except Exception:
            used = list(provs or [])
        return sess, used
    raise RuntimeError("onnxruntime 모델을 열지 못했습니다 — " + " / ".join(errs[-2:]))


# ---------------------------------------------------------------- 상태
def has_ort():
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _anchor():
    """모델 폴더·경로 규칙은 face_anchor 한 곳만 씁니다 (순환 불러오기 방지 — 부를 때만)"""
    import face_anchor as fa
    return fa


def model_dirs(base=None):
    try:
        return _anchor().model_dirs(base)
    except Exception:
        return [Path(base or Path(__file__).resolve().parent) / "face_models"]


def model_path(kind, base=None, light=False):
    name = (LIGHT_FILES if light else MODEL_FILES)[kind][0]
    for d in model_dirs(base):
        p = Path(d) / name
        try:
            if p.is_file() and p.stat().st_size > 1000:
                return p
        except OSError:
            continue
    return Path(model_dirs(base)[0]) / name


def _ok(path):
    try:
        return Path(path).is_file() and Path(path).stat().st_size > 1000
    except OSError:
        return False


def models_ready(base=None, light=False):
    return all(_ok(model_path(k, base, light)) for k in MODEL_FILES)


def size_text(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0MB"
    if n >= 1048576:
        return f"{n / 1048576:.1f}MB"
    return f"{max(1, n // 1024)}KB"


def engine_state(base=None):
    """InsightFace 엔진 상태 → dict (화면·도움말 안내용)

    {'ort': bool, '모델': bool, '준비': bool, '줄': str, '안내': str,
     'scrfd': {...}, 'arcface': {...}, '모델폴더': str, '수동': [(이름, 주소)]}
    """
    ort = has_ort()
    rows = {}
    for kind in MODEL_FILES:
        p = model_path(kind, base)
        ok = _ok(p)
        size = 0
        try:
            size = int(p.stat().st_size)
        except OSError:
            size = 0
        rows[kind] = {"있음": ok, "크기": size, "크기글자": size_text(size) if ok else "없음",
                      "파일": MODEL_FILES[kind][0], "경로": str(p),
                      "주소": MODEL_FILES[kind][1]}
    md = all(v["있음"] for v in rows.values())
    try:
        where = str(model_dirs(base)[0])
    except Exception:
        where = "face_models"
    # v2.1.7 — 어느 실행기(GPU·NPU·CPU)로 돌지
    plan = provider_plan()
    first = plan[0] if plan else None
    run_label = provider_label(first) or ("CPU" if ort else "")
    accel = [p for p in (first or []) if p != "CPUExecutionProvider"]
    line = ("InsightFace: onnxruntime " + ("✓" if ort else "✗") +
            ((" · " + run_label) if run_label else "") +
            " · 탐지(SCRFD) " + (("✓ " + rows["scrfd"]["크기글자"])
                                 if rows["scrfd"]["있음"] else "✗") +
            " · 인식(ArcFace) " + (("✓ " + rows["arcface"]["크기글자"])
                                   if rows["arcface"]["있음"] else "✗"))
    if not ort:
        note = ("정밀 얼굴 인식(InsightFace)을 쓰려면 onnxruntime 이 필요합니다 — "
                "[얼굴 인식 준비]를 누르면 자동으로 설치합니다(약 20MB).")
    elif not md:
        lack = " · ".join(k for k, v in rows.items() if not v["있음"])
        note = (f"정밀 얼굴 모델({lack}, SCRFD 16MB + ArcFace 166MB)을 아직 받지 않았습니다 — "
                f"[얼굴 인식 준비]를 누르면 한 번만 내려받습니다. 사내망이면 아래 폴더에 직접 "
                f"넣어도 됩니다: {where}")
    else:
        note = "정밀 얼굴 인식(SCRFD + ArcFace) 준비 완료"
    return {"ort": ort, "모델": md, "준비": bool(ort and md),
            "줄": line, "안내": note, "scrfd": rows["scrfd"], "arcface": rows["arcface"],
            "모델폴더": where, "수동": [(rows[k]["파일"], rows[k]["주소"]) for k in rows],
            "실행기": run_label or "CPU", "가속": bool(accel),
            "실행기후보": [str(p) for p in (first or [])],
            "가능실행기": available_providers()}


def model_dir_once(base=None):
    """모델을 넣을 폴더 한 곳 (안내·진행 기록용)"""
    try:
        return str(model_dirs(base)[0])
    except Exception:
        return "face_models"


def download_models(progress=None, should_stop=None, base=None, timeout=120, light=False):
    """SCRFD·ArcFace 모델을 받아 둡니다 → 받은 경로 목록 (이미 있으면 건너뜀)"""
    if not has_ort():
        raise RuntimeError("onnxruntime 이 없습니다 — 먼저 pip install onnxruntime 이 필요합니다.")
    try:
        Path(model_dirs(base)[0]).mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    got, errs = [], []
    for kind in MODEL_FILES:
        name, url = (LIGHT_FILES if light else MODEL_FILES)[kind]
        dest = None
        for d in model_dirs(base):
            try:
                Path(d).mkdir(parents=True, exist_ok=True)
                probe = Path(d) / ".쓰기확인"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
                dest = Path(d) / name
                break
            except Exception:
                continue
        if dest is None:
            dest = Path(model_dirs(base)[0]) / name
        if _ok(dest):
            if progress:
                progress(f"  정밀 얼굴 모델 이미 있음: {name}")
            got.append(dest)
            continue
        if should_stop and should_stop():
            raise RuntimeError("사용자가 취소했습니다")
        if progress:
            progress(f"  정밀 얼굴 모델 내려받는 중: {name} ({url})")
        tmp = dest.with_suffix(dest.suffix + ".받는중")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("content-length") or 0)
                done = 0
                step = max(1, total // 10) if total else 0
                mark = step
                while True:
                    if should_stop and should_stop():
                        raise RuntimeError("사용자가 취소했습니다")
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress and total and done >= mark:
                        progress(f"  {name} {min(100, int(done * 100 / total))}% "
                                 f"({done / 1048576:.1f}/{total / 1048576:.1f}MB)")
                        mark += step
            if not _ok(tmp):
                raise RuntimeError("내려받은 파일이 비어 있습니다")
            tmp.replace(dest)
            got.append(dest)
            if progress:
                progress(f"  정밀 얼굴 모델 받음: {name} ({size_text(dest.stat().st_size)})")
        except Exception as e:
            errs.append(f"{name}: {e}")
            if progress:
                progress(f"  ✖ {name} 내려받기 실패 — {e}")
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
    if errs:
        urls = "\n".join(f"  · {n}: {u}" for n, u in
                         ((MODEL_FILES[k][0], MODEL_FILES[k][1]) for k in MODEL_FILES))
        raise RuntimeError("정밀 얼굴 모델을 받지 못했습니다.\n  · " + "\n  · ".join(errs)
                           + f"\n  · 직접 받는 주소:\n{urls}\n  · 통째로: {ZIP_URL}\n"
                           f"  · 직접 받은 파일을 이 폴더에 넣어도 됩니다: {model_dirs(base)[0]}")
    return got


# ---------------------------------------------------------------- 전처리·후처리
def _distance2bbox(points, distance):
    x1 = points[:, 0] - distance[:, 0]
    y1 = points[:, 1] - distance[:, 1]
    x2 = points[:, 0] + distance[:, 2]
    y2 = points[:, 1] + distance[:, 3]
    return np.stack([x1, y1, x2, y2], axis=-1)


def _distance2kps(points, distance):
    out = []
    for i in range(0, distance.shape[1], 2):
        out.append(points[:, 0] + distance[:, i])
        out.append(points[:, 1] + distance[:, i + 1])
    return np.stack(out, axis=-1)


def _nms(boxes, scores, thresh):
    """상자(x1,y1,x2,y2) NMS → 남길 번호 목록 (점수 높은 순)"""
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1 + 1) * np.maximum(0.0, y2 - y1 + 1)
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        inter = w * h
        iou = inter / np.maximum(1e-9, areas[i] + areas[order[1:]] - inter)
        order = order[np.where(iou <= thresh)[0] + 1]
    return keep


class Engine:
    """SCRFD + ArcFace 실행기 — 한 번 만들어 두고 계속 씁니다(모델 166MB 재사용)

    detector/embedder 를 주면 모델 없이도 돌 수 있습니다(검사용):
      detector(rgb) -> [(x, y, w, h, kps(5,2) or None)]
      embedder(rgb, face) -> 512차원 벡터(코사인 정규화)
    """

    def __init__(self, base=None, light=False, detector=None, embedder=None,
                 det_size=DET_SIZE, score=DET_SCORE, prefer=None):
        self.base = base
        self.light = bool(light)
        self.det_size = int(det_size)
        self.score = float(score)
        self._det = detector
        self._emb = embedder
        self._sess_det = None
        self._sess_emb = None
        self._det_name = None
        self._emb_name = None
        self._det_path = None
        self._emb_path = None
        # v2.1.7 — 실행기(GPU/NPU/CPU) 상태
        self.prefer = prefer
        self.providers = []                  # 지금 열려 있는 실행기 (['CUDAExecutionProvider', …])
        self.cpu_fallback = False            # 가속 실행기에서 CPU 로 내려왔는가
        self.last_error = ""
        self._cpu_retried = {"det": False, "emb": False}

    # ---- 모델 열기
    def _ort_session(self, path):
        """가속 실행기 우선으로 엽니다 — 안 되면 CPU 로 (v2.1.7)"""
        sess, used = _open_session(path, prefer=self.prefer)
        self.providers = list(used or [])
        if used and "CPUExecutionProvider" not in used:
            self.cpu_fallback = False
        return sess

    def _load(self):
        if self._sess_det is None:
            p = model_path("scrfd", self.base, self.light)
            if not _ok(p):
                raise RuntimeError(f"SCRFD 모델이 없습니다: {p}")
            self._det_path = p
            self._sess_det = self._ort_session(p)
            self._det_name = self._sess_det.get_inputs()[0].name
        if self._sess_emb is None:
            p = model_path("arcface", self.base, self.light)
            if not _ok(p):
                raise RuntimeError(f"ArcFace 모델이 없습니다: {p}")
            self._emb_path = p
            self._sess_emb = self._ort_session(p)
            self._emb_name = self._sess_emb.get_inputs()[0].name

    # ---- 추론 (가속 실패 → CPU 재시도, v2.1.7)
    def _session_of(self, kind):
        if kind == "det":
            return self._sess_det, self._det_name
        return self._sess_emb, self._emb_name

    def _reopen_cpu(self, kind):
        """그 모델만 CPU 로 다시 엽니다 → (세션, 입력 이름) · 못 열면 (None, None)"""
        path = self._det_path if kind == "det" else self._emb_path
        if not path:
            return None, None
        try:
            sess, used = _open_session(path, prefer="cpu")
        except Exception as e:
            self.last_error = f"CPU 재시도 실패: {e}"
            return None, None
        if sess is None:
            return None, None
        self.cpu_fallback = True
        self.providers = list(used or ["CPUExecutionProvider"])
        name = sess.get_inputs()[0].name
        if kind == "det":
            self._sess_det, self._det_name = sess, name
        else:
            self._sess_emb, self._emb_name = sess, name
        return sess, name

    def _run(self, kind, feed):
        """추론 한 번 — 실행기가 죽으면 CPU 로 한 번 더 해 봅니다 (v2.1.7)

        끝내 실패하면 None (부르는 쪽은 예전처럼 '얼굴 없음'으로 넘어갑니다).
        """
        sess, name = self._session_of(kind)
        if sess is None:
            self._load()
            sess, name = self._session_of(kind)
        if sess is None:
            return None
        try:
            return sess.run(None, {name: feed})
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
        if self._cpu_retried.get(kind):
            return None
        self._cpu_retried[kind] = True
        sess, name = self._reopen_cpu(kind)
        if sess is None:
            return None
        try:
            return sess.run(None, {name: feed})
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            return None

    def provider_text(self):
        """화면·진행 기록용 한 마디 — 지금 어느 실행기로 돌는지 (v2.1.7)"""
        label = provider_label(self.providers)
        if not label:
            return ""
        return label + (" (가속이 안 돼 CPU 로 돌아감)" if self.cpu_fallback else "")

    # ---- 탐지
    def detect(self, rgb):
        if self._det is not None:
            return list(self._det(rgb) or [])
        self._load()
        img = np.asarray(rgb)
        if img.ndim != 3 or img.shape[2] < 3:
            return []
        h, w = img.shape[:2]
        size = self.det_size
        ratio = float(w) / max(1.0, float(h))
        if ratio >= 1.0:
            new_w, new_h = size, max(8, int(round(size / ratio)))
        else:
            new_w, new_h = max(8, int(round(size * ratio))), size
        # v2.2.0 — 정사각 size×size 패딩 대신 입력 비율에 맞춘 캔버스(16:9 → 640×384, 연산 40% 절약)
        #   스트라이드 격자는 캔버스 크기로, 좌표 역산은 리사이즈된 실제 영상 높이(new_h)로!
        canvas_w = ((int(new_w) + 31) // 32) * 32
        canvas_h = ((int(new_h) + 31) // 32) * 32
        try:
            import cv2
            resized = cv2.resize(img, (new_w, new_h))
        except Exception:
            return []
        canvas = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
        canvas[:new_h, :new_w, :] = resized[:, :, ::-1]      # RGB → BGR (학습과 같은 순서)
        blob = ((canvas.astype(np.float32) - 127.5) / 128.0)
        blob = blob.transpose(2, 0, 1)[None, :, :, :]        # BGR 그대로 (학습과 같은 순서)
        outs = self._run("det", blob)
        if not outs:
            return []
        # det_10g: 9개 출력 (score/bbox/kps × stride 8·16·32)
        fmc = len(outs) // 3 if len(outs) % 3 == 0 else 3
        strides = [8, 16, 32][:fmc]
        scores_list, boxes_list, kps_list = [], [], []
        for idx, stride in enumerate(strides):
            scores = np.asarray(outs[idx]).reshape(-1)
            bbox_preds = np.asarray(outs[idx + fmc]).reshape(-1, 4) * stride
            kps_preds = np.asarray(outs[idx + fmc * 2]).reshape(-1, 10) * stride
            fh, fw = canvas_h // stride, canvas_w // stride
            centers = np.stack(np.mgrid[:fh, :fw][::-1], axis=-1).astype(np.float32)
            centers = (centers * stride).reshape((-1, 2))
            centers = np.repeat(centers, 2, axis=0)          # num_anchors = 2
            pos = np.where(scores >= self.score)[0]
            if pos.size == 0:
                continue
            scores_list.append(scores[pos])
            boxes_list.append(_distance2bbox(centers[pos], bbox_preds[pos]))
            kps_list.append(_distance2kps(centers[pos], kps_preds[pos]).reshape(-1, 5, 2))
        if not scores_list:
            return []
        scores = np.concatenate(scores_list)
        boxes = np.concatenate(boxes_list) / (float(new_h) / max(1.0, float(h)))
        kpss = np.concatenate(kps_list) / (float(new_h) / max(1.0, float(h)))
        keep = _nms(boxes, scores, NMS_THRESHOLD)
        out = []
        for i in keep:
            x1, y1, x2, y2 = [float(v) for v in boxes[i][:4]]
            bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
            x1 = max(0.0, min(x1, w - 2.0))
            y1 = max(0.0, min(y1, h - 2.0))
            bw = min(bw, w - x1)
            bh = min(bh, h - y1)
            if bw < 4 or bh < 4:
                continue
            out.append((x1, y1, bw, bh, kpss[i]))
        return out

    # ---- 얼굴 정렬·특징
    def align(self, rgb, face):
        """5점(눈·코·입)으로 112×112 정렬 — 없으면 상자를 늘려 잘라 씀"""
        import cv2
        img = np.asarray(rgb)
        kps = face[4] if len(face) > 4 else None
        if kps is not None:
            try:
                kps = np.asarray(kps, dtype=np.float32).reshape(5, 2)
                m, _inl = cv2.estimateAffinePartial2D(kps, ARCFACE_DST, method=cv2.LMEDS)
                if m is not None:
                    return cv2.warpAffine(img, m, (112, 112), borderValue=0.0)
            except Exception:
                pass
        x, y, w, h = [float(v) for v in face[:4]]
        cx, cy = x + w / 2.0, y + h / 2.0
        side = max(w, h) * 1.35
        x1 = int(max(0, cx - side / 2.0))
        y1 = int(max(0, cy - side / 2.0))
        x2 = int(min(img.shape[1], cx + side / 2.0))
        y2 = int(min(img.shape[0], cy + side / 2.0))
        crop = img[y1:max(y1 + 2, y2), x1:max(x1 + 2, x2)]
        return cv2.resize(crop, (112, 112))

    def embed(self, rgb, face):
        if self._emb is not None:
            return self._emb(rgb, face)
        self._load()
        aligned = self.align(rgb, face)
        rgb_aligned = aligned[:, :, ::-1] if aligned.ndim == 3 else aligned
        blob = (rgb_aligned.astype(np.float32) - 127.5) / 127.5
        blob = blob.transpose(2, 0, 1)[None, :, :, :]
        outs = self._run("emb", blob)
        if not outs:
            return None
        out = outs[0]
        v = np.asarray(out, dtype=np.float32).ravel()
        n = float(np.linalg.norm(v))
        if n <= 1e-9:
            return None
        return v / n


def get_engine(base=None, light=False):
    """같은 모델 폴더는 한 번만 엽니다 (166MB 모델 재로딩 방지)"""
    key = (str(model_dirs(base)[0]), bool(light))
    hit = _ENGINE_CACHE.get(key)
    if isinstance(hit, Engine):
        return hit
    eng = Engine(base=base, light=light)
    _ENGINE_CACHE[key] = eng
    return eng


def clear_cache():
    _ENGINE_CACHE.clear()


def cosine(a, b):
    """코사인 유사도 — 0~1 (numpy 없이도)"""
    try:
        a = np.asarray(a, dtype=np.float32).ravel()
        b = np.asarray(b, dtype=np.float32).ravel()
    except Exception:
        return 0.0
    if a.size == 0 or a.size != b.size:
        return 0.0
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return float(max(0.0, min(1.0, float(np.dot(a, b)) / (na * nb))))


def model_summary(base=None):
    st = engine_state(base)
    return st.get("줄") or ""


def manual_lines():
    """도움말 창에 넣을 안내 줄 — 파일 이름과 주소"""
    out = []
    for kind in MODEL_FILES:
        name, url = MODEL_FILES[kind]
        out.append((f"InsightFace {kind.upper()} ({name})", url))
    out.append(("InsightFace 통째로 (buffalo_l.zip)", ZIP_URL))
    return out


def is_finite(v):
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def debug_env():
    """설치 상태 한 줄 — 사용자 문의 때 (환경 변수 이름은 숨김)"""
    st = engine_state()
    return (f"onnxruntime={has_ort()} models={st['모델']} "
            f"dir={st['모델폴더']} os={os.name}")
