# -*- coding: utf-8 -*-
"""아나운서(앵커) 얼굴 앵커 — 등록한 얼굴로 기사 구간의 시작·끝을 화면에 맞춥니다 (v1.5.7)

v2.1.0 — **1순위 엔진을 InsightFace(SCRFD + ArcFace w600k_r50)로 바꿨습니다.**
    기존 `YuNet + SFace` 는 측면·작은 얼굴 인식률이 낮다는 사용자 제보가 있었습니다.
      · 정밀(기본)  : InsightFace — onnxruntime 만 있으면 됩니다(dlib 불필요)
      · 가벼움(폴백): OpenCV YuNet + SFace — 설치가 안 되거나 가벼운 쪽을 고를 때
    등록한 사진은 두 엔진의 특징(128차원 SFace · 512차원 ArcFace)을 **함께** 저장해,
    엔진을 바꿔도 사진을 다시 등록할 필요가 없습니다(예전 등록은 사진에서 다시 뽑습니다).
    onnxruntime·모델이 없으면 자동으로 YuNet + SFace 로 넘어갑니다(얼굴 인식을 끄지 않음).

v2.0.0 — **기사 없이 얼굴만으로 리포트 구간 찾기** (find_face_only · face_only_find)
    기사 원고를 한 줄도 넣지 않아도, 등록한 아나운서 얼굴이 나오는 자리만으로
    `F_0 · F_1 · F_2 …` 리포트 구간을 만들어 냅니다.
        · F_i 가 나오는 순간            → 그 리포트의 시작
        · 현장 화면이 이어지다
        · F_(i+1) 이 다시 나오는 0.06초 전 → 그 리포트의 끝
    최소 길이(기본 60초)보다 짧은 인사·단신은 빼고, 최대 길이(기본 300초)를 넘으면 자릅니다.
    경계는 0.2초 간격으로 다시 훑어 다듬습니다(REFINE_FPS · REFINE_SPAN).
    단신이 많아 리포트가 10개 넘게 나와도 FACE_MAX_REPORTS(20)까지 채웁니다.
"

사용자 요청
    "아나운서 얼굴 등록하고 인식하면 젤 좋아. 얼굴 나오면 시작, 또 나오면 끝 바로 직전에"

왜 필요한가
  뉴스는 늘 같은 차례로 흘러갑니다.
      · 앵커 얼굴(스튜디오)  →  기사 소개  →  현장 화면(리포트, 앵커 없음)
      →  마무리 멘트를 하러 앵커 얼굴이 다시 나옴  →  다음 기사
  그래서 **등록한 아나운서의 얼굴이 처음 나오는 순간**이 기사 시작,
  현장 화면이 끝나고 **그 얼굴이 다시 나오는 순간 바로 직전**이 기사 끝입니다.
  v1.5.6 의 '스튜디오 화면' 감지보다 훨씬 정확합니다 — 사람이 아니라 그 아나운서만 봅니다.

무엇으로 알아보나 (dlib 같은 컴파일 라이브러리 없이)
  · 정밀 엔진 : InsightFace SCRFD(얼굴 탐지 16MB) + ArcFace w600k_r50(얼굴 특징 166MB)
  · 폴백 엔진 : OpenCV `cv2.FaceDetectorYN` (YuNet, 약 0.2MB) + `cv2.FaceRecognizerSF` (SFace, 약 37MB)
  · 두 엔진의 모델은 처음 쓸 때 한 번만 내려받아 `face_models/` 에 둡니다(프로그램 폴더 · 배포 파일에는 없음).
    v2.0.2 — 폴더 이름을 영문으로 바꿨습니다. 윈도우 OpenCV 로더가 한글 경로의 ONNX 를
    열지 못해 '얼굴 등록 실패' 가 나던 문제 때문입니다. 예전 `얼굴모델/` 은 그대로 찾아 쓰고
    처음 볼 때 `face_models/` 로 옮깁니다. 그래도 경로에 한글이 남으면(계정명 등) 8.3 짧은
    경로 → 임시 폴더 ASCII 복사본 순서로 열어 봅니다(safe_model_path).
  · cv2 가 없거나 등록한 얼굴이 없으면 **아무것도 하지 않고** v1.5.6 스튜디오 감지 결과를
    그대로 씁니다(안전한 폴백).

개인 정보
  · 등록한 사진은 프로그램 폴더의 `아나운서_얼굴/` 에만 복사해 두고, GitHub·설치 파일·zip
    에는 절대 넣지 않습니다(.gitignore · build_check.py 가 막습니다).

v2.0.2 — 모델 준비 상태를 화면에 보여 주기 위한 engine_state() 세부 키(cv2_ok·yunet_ok·
    sface_ok·크기·모델폴더)와, 스마트폰 사진의 EXIF 회전 보정(_photo_rgb)을 넣었습니다.

검사(tests_v157.py)는 cv2 없이도 돌도록 탐지기·특징 추출기를 **인자로 바꿔 끼울 수 있게**
만들었습니다(scan_frames(detector=..., embedder=..., refs=...)).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

FACE_DIR_NAME = "아나운서_얼굴"
# v2.0.2 — 모델 폴더를 영문으로. 윈도우 OpenCV C++ 로더가 한글 경로의 ONNX 를
#   열지 못해 '얼굴 등록 실패' 가 나던 문제를 없앱니다. 예전 `얼굴모델/` 에 받아 둔
#   파일은 그대로 찾아 쓰고, 처음 볼 때 새 폴더로 옮겨 줍니다(migrate_legacy_models).
MODEL_DIR_NAME = "face_models"
LEGACY_MODEL_DIR_NAMES = ("얼굴모델",)
REGISTRY_NAME = "얼굴목록.json"

# OpenCV Zoo 의 공개 모델 (YuNet 0.2MB + SFace 37MB)
MODEL_FILES = {
    "yunet": ("face_detection_yunet_2023mar.onnx",
              "https://github.com/opencv/opencv_zoo/raw/main/models/"
              "face_detection_yunet/face_detection_yunet_2023mar.onnx"),
    "sface": ("face_recognition_sface_2021dec.onnx",
              "https://github.com/opencv/opencv_zoo/raw/main/models/"
              "face_recognition_sface/face_recognition_sface_2021dec.onnx"),
}
# SFace 논문·OpenCV 예제가 쓰는 같은 사람 판정 임계값 (코사인 유사도)
SIM_MIN = 0.363
# v2.1.0 — InsightFace(ArcFace) 1:1 검증 기준. 같은 사람이 보통 0.55~0.75, 남이 0.1~0.25 로 나옵니다.
SIM_MIN_INSIGHT = 0.42
# v2.0.3 — 복합 판단(중복 체크)의 보조 기준. 실방송 원거리·조명 차이에서는 같은 사람도
#   0.28~0.33 이 나오는 일이 많아, 36.3% 하나만 보면 '0건' 이 됩니다. 복합 판단을 켜면
#   다른 신호(기사·스튜디오·끝 멘트)와 함께 볼 때만 이 값까지 받아 줍니다.
SIM_MIN_COMPANION = 0.28
SIM_MIN_INSIGHT_COMPANION = 0.35
SIM_SUGGEST = 30.0              # 새 설정의 권장 기본값 (예전 저장값 36.3 은 그대로 존중)
DETECT_SCORE = 0.6               # 얼굴 검출 신뢰도 하한
SCAN_FPS = 2.0                   # 초당 몇 장을 볼지 (2 = 0.5초 간격)
START_WINDOW = 12.0             # 시작을 되짚어 볼 최대 거리(초)
END_WINDOW = 25.0               # 끝 뒤로 다시 나오는 얼굴을 볼 최대 거리(초)
# v2.1.1 — '바로 직전'을 0.1초로. v2.1.0 의 0.5초(+ 1초 띄움)는 리포트 끝 1초 안팎을 잘라 냈습니다.
#   초 단위로 같아 보이던 문제는 칸을 0.1초 단위(3:19.9 / 3:20)로 채워 해결합니다.
EPS = 0.1
MIN_RUN = 1                     # 이만큼 연속으로 잡혀야 '얼굴이 나온 것'으로 봄
PHOTO_MAX = 720                 # 등록 사진을 이 크기로 줄여서 분석(빠르게)
FACE_KEEP = 40                  # 등록 사진 최대 장수
FACE_RECOMMEND = (3, 10)        # 화면 안내 — 방송 캡처 3~10장이면 충분
# v2.0.0 — 기사 없이 얼굴만으로 리포트 구간 찾기
FACE_MIN_LEN = 60.0             # 리포트로 볼 최소 길이(초) — 단신은 15·20초로 낮춥니다
FACE_MAX_LEN = 300.0            # 이보다 길면 자릅니다(상한)
FACE_MAX_REPORTS = 20           # 한 영상에서 채울 수 있는 리포트 수 상한
REFINE_FPS = 5.0                # 경계 정밀 확인 — 초당 5장(0.2초 간격)
REFINE_SPAN = 1.5               # 경계 앞뒤로 다시 보는 거리(초)
MIN_GAP = 0.1                   # 앞 구간 끝과 뒤 구간 시작의 최소 간격(초) — v2.1.0 은 1.0, v2.1.1 에서 0.1
# v2.1.5 — 얼굴이 '나온 순간'으로 잡은 시작은 화면이 나온 뒤 얼굴이 또렷해질 때까지
#   기다린 값이라 실제 첫 화면보다 0.8초쯤 늦습니다. 그만큼 자동으로 앞당깁니다.
START_LEAD = 0.8
# v2.1.6 — 시작·끝 보정 (설정.ini `시작보정`·`끝보정`)
#   음수 = 더 이른 쪽(구간이 줄어듦) · 양수 = 더 늦은 쪽(구간이 늘어남) · 미리보기 ◀/▶ 와 같은 방향
MAX_OFFSET = 5.0                # 한 번에 움직일 수 있는 최대 거리(초)
MIN_LEN_OFFSET = 1.0            # 보정 뒤에도 구간은 이만큼은 남깁니다(초)


# ---------------------------------------------------------------- 폴더
def base_dir(base=None):
    """프로그램이 쓰는 폴더 (shorts_maker.BASE) — 얼굴·모델을 여기에 둡니다"""
    if base is not None:
        return Path(base)
    try:
        import shorts_maker as sm
        return Path(sm.BASE)
    except Exception:
        return Path(__file__).resolve().parent


def face_dir(base=None):
    return base_dir(base) / FACE_DIR_NAME


def model_dirs(base=None):
    """모델을 둘 수 있는 폴더들 — 프로그램 폴더 → 쓰기 가능한 대체 폴더 (v2.0.3)

    설치 폴더에 쓸 권한이 없으면(PermissionError) %LOCALAPPDATA%\\Shortmaker 등에
    모델을 두고, model_path 가 그곳도 찾습니다.
    """
    out = [base_dir(base) / MODEL_DIR_NAME]
    if base is None:
        try:
            import shorts_maker as sm
            out += [d / MODEL_DIR_NAME for d in sm.fallback_dirs()]
        except Exception:
            pass
    keep = []
    for d in out:
        if d not in keep:
            keep.append(d)
    return keep


def model_dir(base=None):
    """지금 모델을 넣을 폴더 — 이미 모델이 있는 곳 → 쓸 수 있는 곳 순서 (v2.0.3)"""
    dirs = model_dirs(base)
    for d in dirs:
        for kind in MODEL_FILES:
            if _model_ok(d / MODEL_FILES[kind][0]):
                return d
    for d in dirs:
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".쓰기확인"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return d
        except Exception:
            continue
    return dirs[0]


def legacy_model_dirs(base=None):
    """예전 이름(`얼굴모델/`) 폴더들 — 프로그램 폴더와 소스 폴더 (읽기 전용 대비)"""
    out = [base_dir(base) / n for n in LEGACY_MODEL_DIR_NAMES]
    src = Path(__file__).resolve().parent
    out += [src / n for n in LEGACY_MODEL_DIR_NAMES]
    out.append(src / MODEL_DIR_NAME)
    return out


def migration_dirs(base=None):
    """옮겨올 예전 폴더 — **주어진 폴더 아래만**

    `base` 를 따로 준 검사·임시 폴더에서 프로그램 폴더의 모델을 끌어와 옮겨 가면 안 되므로,
    옮기기(migrate)는 이 목록만 봅니다. 읽기(model_path)는 legacy_model_dirs 를 그대로 봅니다.
    """
    root = base_dir(base)
    return [root / n for n in LEGACY_MODEL_DIR_NAMES]


def _model_ok(path):
    try:
        return Path(path).is_file() and Path(path).stat().st_size > 1000
    except OSError:
        return False


def model_path(kind, base=None):
    """모델 파일 경로 — 새 폴더(face_models) → 대체 폴더 → 예전 폴더(얼굴모델) → 소스 폴더"""
    name = MODEL_FILES[kind][0]
    cands = ([d / name for d in model_dirs(base)]
             + [d / name for d in legacy_model_dirs(base)])
    for c in cands:
        if _model_ok(c):
            return c
    return cands[0]


def migrate_legacy_models(base=None):
    """예전 `얼굴모델/` 에 받아 둔 모델을 새 `face_models/` 로 옮깁니다 (v2.0.2)

    · 이미 새 폴더에 있으면 건드리지 않습니다.
    · 옮기지 못하면(권한·사용 중) 예전 폴더 파일을 그대로 씁니다(지우지 않음).
    돌려주는 값: 옮긴 파일 이름 목록
    """
    dest_dir = model_dir(base)
    moved = []
    for kind in MODEL_FILES:
        name = MODEL_FILES[kind][0]
        dest = dest_dir / name
        if _model_ok(dest):
            continue
        for src_dir in migration_dirs(base):
            src = src_dir / name
            if not _model_ok(src) or src.resolve() == dest.resolve():
                continue
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
                moved.append(name)
            except Exception:
                try:                       # 옮기기 어려우면 복사라도
                    shutil.copy2(src, dest)
                    moved.append(name)
                except Exception:
                    pass
            break
    # 비어 있는 예전 폴더는 지워 헷갈리지 않게 (안에 뭐가 남았으면 그대로 둡니다)
    for legacy in migration_dirs(base):
        try:
            if legacy.is_dir() and not any(legacy.iterdir()):
                legacy.rmdir()
        except Exception:
            pass
    return moved


# ---------------------------------------------------------------- 모델 경로 안전장치
def _ascii_path(path):
    try:
        str(path).encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _is_windows():
    return os.name == "nt"


def _win_short_path(path):
    """윈도우 8.3 짧은 경로(GetShortPathNameW) — ASCII 로만 된 경로면 그대로, 아니면 None"""
    if not _is_windows():
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get = k32.GetShortPathNameW
        get.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        get.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(1024)
        n = int(get(str(path), buf, 1024))
        out = buf.value if 0 < n < 1024 else ""
        if out and _ascii_path(out) and _model_ok(out):
            return out
    except Exception:
        return None
    return None


def _copy_ascii_model(path, dest_dir=None):
    """모델 파일을 ASCII 경로(임시 폴더)로 복사 — 윈도우 한글 계정명 대비"""
    p = Path(path)
    root = Path(dest_dir or (Path(tempfile.gettempdir()) / "shortmaker_face_models"))
    root.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha1(str(p).encode("utf-8")).hexdigest()[:10]
    dest = root / f"{p.stem}_{tag}{p.suffix}"
    try:
        if dest.is_file() and dest.stat().st_size == p.stat().st_size:
            return str(dest)
        shutil.copy2(str(p), str(dest))
        return str(dest)
    except Exception:
        return str(p)


_SAFE_PATH_CACHE = {}


def safe_model_path(path):
    """cv2.FaceDetectorYN·FaceRecognizerSF 에 넘길 경로 (v2.0.2)

    윈도우의 OpenCV C++ 로더는 경로에 한글이 있으면 ONNX 를 열지 못합니다.
    (프로그램 폴더 `얼굴모델/`, 사용자 계정명 `C:\\Users\\홍길동\\…` 모두 해당)
      · 이미 ASCII 경로면 그대로
      · 윈도우에서 한글이 섞였으면 8.3 짧은 경로를 먼저
      · 짧은 경로도 안 되면 임시 폴더(%TEMP%\\shortmaker_face_models)로 복사한 ASCII 경로
    맥·리눅스는 UTF-8 경로를 그대로 씁니다.
    """
    p = Path(path)
    key = (str(p), _safe_key(p), _is_windows())
    hit = _SAFE_PATH_CACHE.get(key)
    if hit and _model_ok(hit):
        return hit
    target = str(p)
    if _is_windows() and not _ascii_path(target):
        target = _win_short_path(p) or _copy_ascii_model(p)
    _SAFE_PATH_CACHE[key] = target
    return target


def _safe_key(path):
    try:
        st = Path(path).stat()
        return (int(st.st_size), int(st.st_mtime))
    except OSError:
        return (0, 0)


def _load_paths(kind, base=None):
    """모델을 열어 볼 경로 후보 — 안전 경로 → 원래 경로 → 임시 복사본"""
    p = model_path(kind, base)
    out = [safe_model_path(p), str(p)]
    if _is_windows() and not _ascii_path(str(p)):
        out.append(_copy_ascii_model(p))
    seen, uniq = set(), []
    for item in out:
        if item not in seen:
            seen.add(item)
            uniq.append(item)
    return uniq


def _size_text(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0MB"
    if n <= 0:
        return "0MB"
    if n >= 1048576:
        return f"{n / 1048576:.1f}MB"
    return f"{max(1, n // 1024)}KB"


def size_text(n):
    """파일 크기를 화면 글자로 (예: 36.9MB) — bootstrap·화면에서 함께 씁니다"""
    return _size_text(n)


def model_state(kind, base=None):
    """모델 하나의 준비 상태 → {'있음','크기','크기글자','파일','경로','주소'}"""
    name, url = MODEL_FILES[kind]
    p = model_path(kind, base)
    size = 0
    try:
        size = int(p.stat().st_size)
    except OSError:
        size = 0
    ok = size > 1000
    return {"있음": ok, "크기": size, "크기글자": _size_text(size) if ok else "없음",
            "파일": name, "경로": str(p), "주소": url}


def registry_path(base=None):
    return face_dir(base) / REGISTRY_NAME


# ---------------------------------------------------------------- 엔진 상태
def has_cv2():
    try:
        import cv2  # noqa: F401
        return True
    except Exception:
        return False


def models_ready(base=None):
    return all(_model_ok(model_path(k, base)) for k in MODEL_FILES)


# ---------------------------------------------------------------- 엔진 선택 (v2.1.0)
FACE_ENGINES = ("insightface", "opencv")
ENGINE_LABEL = {"insightface": "InsightFace (SCRFD+ArcFace)",
                "opencv": "OpenCV (YuNet+SFace)"}
EMB_KEYS = {"opencv": "특징", "insightface": "특징_arcface"}   # 등록 목록의 특징 칸 이름


def precise_state(base=None):
    """InsightFace 엔진 상태 — 없으면 빈 dict (face_insight 를 부를 때만 읽음)"""
    try:
        import face_insight as fi
        return fi.engine_state(base)
    except Exception as e:
        return {"ort": False, "모델": False, "준비": False,
                "줄": f"InsightFace 상태를 읽지 못했습니다: {e}", "안내": str(e),
                "scrfd": {}, "arcface": {}, "모델폴더": "", "수동": []}


def precise_ready(base=None):
    """정밀 엔진(InsightFace)을 지금 쓸 수 있는가 — cv2 + onnxruntime + 모델 두 개"""
    return bool(has_cv2() and precise_state(base).get("준비"))


def opencv_ready(base=None):
    return bool(has_cv2() and models_ready(base))


def normalize_engine(value=None, base=None):
    """설정·화면 값 → 'insightface' / 'opencv' (모르면 쓸 수 있는 엔진)"""
    raw = str(value or "").strip().lower()
    if raw in ("opencv", "sface", "yunet", "light", "가벼움", "가벼운", "기본"):
        return "opencv"
    if raw in ("insightface", "insight", "arcface", "정밀", "precise", "scrfd"):
        return "insightface"
    return default_engine(base)


def default_engine(base=None):
    """지금 바로 쓸 수 있는 1순위 엔진 — InsightFace → YuNet+SFace"""
    if precise_ready(base):
        return "insightface"
    if opencv_ready(base):
        return "opencv"
    return "opencv"


def effective_engine(value=None, base=None):
    """고른 엔진 중 **지금 실제로 돌릴 수 있는 것** (v2.1.0)

    '정밀'을 골랐는데 onnxruntime·모델이 없으면 자동으로 YuNet+SFace 로 내려갑니다.
    (얼굴 인식을 꺼 버리지 않아 사용자가 왜 0건인지 헤매지 않습니다)
    """
    raw = str(value or "").strip().lower()
    eng = normalize_engine(value, base)
    if eng == "insightface" and not precise_ready(base):
        return "opencv"
    if eng == "opencv" and not opencv_ready(base) and precise_ready(base) and not raw:
        return "insightface"
    return eng


def engine_threshold(engine=None, base=None):
    """엔진별 기본 '같은 사람' 기준(0~1)"""
    return SIM_MIN_INSIGHT if normalize_engine(engine, base) == "insightface" else SIM_MIN


def engine_companion(engine=None, base=None):
    """엔진별 보조 기준(0~1) — 복합 판단에서 다른 신호와 함께 볼 때"""
    return (SIM_MIN_INSIGHT_COMPANION if normalize_engine(engine, base) == "insightface"
            else SIM_MIN_COMPANION)


def engine_state(base=None, engine=None):
    """얼굴 인식을 지금 쓸 수 있는지 → dict (화면 안내용, v2.1.0 InsightFace 포함)

    돌려주는 값
      {'cv2','모델','등록','준비','안내'}                  — 예전 그대로(호환)
      {'cv2_ok','yunet_ok','sface_ok','yunet_size','sface_size',
       '줄','항목','문제','모델폴더','수동'}               — v2.0.2 화면 표시용
      {'엔진','엔진이름','정밀준비','정밀줄','정밀안내','기준'} — v2.1.0
    """
    try:
        migrate_legacy_models(base)
    except Exception:
        pass
    cv = has_cv2()
    ys = model_state("yunet", base)
    ss = model_state("sface", base)
    md = bool(ys["있음"] and ss["있음"])
    prec = precise_state(base)
    prec_ok = bool(cv and precise_ready(base))
    n = count(base)
    want = str(engine or "").strip()
    choose = effective_engine(want or None, base)
    items = [{"이름": "OpenCV", "있음": cv,
              "글자": ("✓" if cv else "✗ 미설치"),
              "설명": "" if cv else "[얼굴 인식 준비]로 자동 설치"},
             {"이름": "SCRFD+ArcFace", "있음": prec_ok,
              "글자": ("✓ 정밀 엔진" if prec_ok else "✗ 없음"),
              "설명": "InsightFace · 1순위"},
             {"이름": "YuNet", "있음": bool(ys["있음"]),
              "글자": ("✓ " + ys["크기글자"]) if ys["있음"] else "✗ 없음",
              "설명": "얼굴 탐지(폴백)"},
             {"이름": "SFace", "있음": bool(ss["있음"]),
              "글자": ("✓ " + ss["크기글자"]) if ss["있음"] else "✗ 없음",
              "설명": "얼굴 인식(폴백)"}]
    줄 = ("얼굴 엔진: " + ENGINE_LABEL[choose] +
          (" (정밀 준비 ✓)" if prec_ok else "") +
          " · OpenCV " + ("✓" if cv else "✗") +
          " · YuNet " + (("✓ " + ys["크기글자"]) if ys["있음"] else "✗") +
          " · SFace " + (("✓ " + ss["크기글자"]) if ss["있음"] else "✗"))
    missing = [i["이름"] for i in items if not i["있음"]]
    manual = str(model_dir(base))
    ready = bool(cv and n > 0 and ((choose == "insightface" and prec_ok)
                                   or (choose == "opencv" and md)))
    if not cv:
        note = ("얼굴 인식을 쓰려면 OpenCV 가 필요합니다 — [얼굴 인식 준비]를 누르면 "
                "자동으로 설치합니다 (약 70MB, 한 번만).")
    elif not (prec_ok or md):
        note = ("얼굴 모델을 아직 받지 않았습니다 — [얼굴 인식 준비]를 누르면 정밀 엔진"
                "(SCRFD 16MB + ArcFace 166MB)을 먼저 받고, 안 되면 YuNet+SFace 로 넘어갑니다. "
                "사내망에서 github.com/opencv/opencv_zoo 나 huggingface.co 가 막히면 "
                f"이 폴더에 직접 넣어도 됩니다: {manual}")
    elif choose == "insightface" and not prec_ok:
        note = ("정밀 엔진(InsightFace)이 아직 준비되지 않아 YuNet + SFace 로 동작합니다 — "
                + (prec.get("안내") or "[얼굴 인식 준비]로 모델을 받아 주세요."))
    elif want and normalize_engine(want, base) != choose:
        note = ("정밀 엔진(InsightFace)이 아직 준비되지 않아 YuNet + SFace 로 동작합니다 — "
                + (prec.get("안내") or "[얼굴 인식 준비]를 누르면 자동으로 받습니다."))
    elif n <= 0:
        note = "등록한 아나운서 얼굴이 없습니다 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요."
    else:
        note = (f"등록한 얼굴 {n}장으로 ({ENGINE_LABEL[choose]}) — 얼굴이 나오면 시작 · "
                "다시 나오면 끝 직전을 맞춥니다.")
    return {"cv2": cv, "모델": bool(md or prec_ok), "등록": n, "준비": ready,
            "안내": note,
            "cv2_ok": cv, "yunet_ok": bool(ys["있음"]), "sface_ok": bool(ss["있음"]),
            "yunet_size": ys["크기"], "sface_size": ss["크기"],
            "yunet_path": ys["경로"], "sface_path": ss["경로"],
            "줄": 줄, "항목": items, "문제": missing,
            "모델폴더": manual, "수동": manual,
            "엔진": choose, "엔진이름": ENGINE_LABEL[choose],
            "정밀준비": prec_ok, "정밀줄": prec.get("줄") or "",
            "정밀안내": prec.get("안내") or "",
            "기준": engine_threshold(choose, base)}


class _Cancelled(Exception):
    """사용자가 [취소] — 내려받기 중단"""


def download_models(progress=None, should_stop=None, base=None, timeout=60):
    """YuNet·SFace 모델을 한 번 받아 둡니다 → 받은 파일 목록 (이미 있으면 건너뜀)

    파일마다 실패 이유를 모아, 하나라도 못 받으면 어디서 막혔는지와 **직접 넣을 폴더**를
    함께 알려 줍니다(사내망에서 github.com/opencv/opencv_zoo 가 막히는 경우).
    """
    import urllib.request
    try:
        migrate_legacy_models(base)
    except Exception:
        pass
    model_dir(base).mkdir(parents=True, exist_ok=True)
    got, errs = [], []
    for kind, (name, url) in MODEL_FILES.items():
        dest = model_dir(base) / name
        if _model_ok(dest):
            if progress:
                progress(f"얼굴 모델 이미 있음: {name} ({_size_text(dest.stat().st_size)})")
            got.append(dest)
            continue
        if should_stop and should_stop():
            raise _Cancelled("사용자가 취소했습니다")
        if progress:
            progress(f"얼굴 모델 내려받는 중: {name}")
        tmp = dest.with_suffix(dest.suffix + ".받는중")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("content-length") or 0)
                done = 0
                while True:
                    if should_stop and should_stop():
                        raise _Cancelled("사용자가 취소했습니다")
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(f"얼굴 모델 {name} {int(done * 100 / total)}% "
                                 f"({done / 1048576:.1f}/{total / 1048576:.1f}MB)")
            if not _model_ok(tmp):
                raise RuntimeError("내려받은 파일이 비어 있습니다")
            tmp.replace(dest)
            got.append(dest)
            if progress:
                progress(f"  얼굴 모델 받음: {name} ({_size_text(dest.stat().st_size)})")
        except _Cancelled:
            raise RuntimeError("사용자가 취소했습니다")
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
    if not models_ready(base):
        where = str(model_dir(base))
        urls = "\n".join(f"  · {name}: {url}" for name, url in MODEL_FILES.values())
        raise RuntimeError("얼굴 모델을 받지 못했습니다.\n"
                           + ("  · " + "\n  · ".join(errs) if errs else "  · 받은 파일이 없습니다")
                           + f"\n  · 직접 받는 주소(OpenCV Zoo):\n{urls}\n"
                           f"  · 직접 받은 파일을 이 폴더에 넣어도 됩니다: {where}")
    return got


# ---------------------------------------------------------------- 탐지·특징 (cv2)
def make_detector(base=None, size=None, score=DETECT_SCORE, engine=None):
    """프레임(rgb) → [(x, y, w, h, 얼굴정보)] 를 돌려주는 함수

    v2.1.0 — `engine` 이 insightface(또는 생략 시 정밀 엔진이 준비됨)면 SCRFD,
    아니면 YuNet 을 씁니다. 돌려주는 모양은 같습니다(5번째가 5점 좌표 또는 cv2 행).
    """
    use = effective_engine(engine, base)
    if use == "insightface":
        import face_insight as fi
        return fi.get_engine(base).detect
    import cv2
    import numpy as np

    det, err = None, None
    for path in _load_paths("yunet", base):
        try:
            det = cv2.FaceDetectorYN.create(path, "", (320, 180), float(score), 0.3, 5000)
            break
        except Exception as e:
            err = e
    if det is None:
        raise RuntimeError(
            f"얼굴 탐지 모델(YuNet)을 열지 못했습니다 — {err}\n"
            f"  파일: {model_path('yunet', base)}\n"
            f"  [⚙ 얼굴 인식 준비]로 다시 받아 보시고, 계속 되면 이 폴더의 모델 파일을 "
            f"지우고 다시 받아 주세요: {model_dir(base)}")

    def detect(rgb):
        img = np.asarray(rgb)
        if img.ndim != 3 or img.shape[2] < 3:
            return []
        if size:
            img = cv2.resize(img, (int(size[0]), int(size[1])))
        bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        h, w = bgr.shape[:2]
        det.setInputSize((int(w), int(h)))
        try:
            _rc, faces = det.detect(bgr)
        except Exception:
            return []
        out = []
        for row in (faces if faces is not None else []):
            x, y, ww, hh = [float(v) for v in row[:4]]
            if ww < 4 or hh < 4:
                continue
            out.append((x, y, ww, hh, row))
        return out

    return detect


def make_embedder(base=None, engine=None):
    """(프레임(rgb), 얼굴) → 특징 벡터 — InsightFace(512) 또는 SFace(128)"""
    use = effective_engine(engine, base)
    if use == "insightface":
        import face_insight as fi
        return fi.get_engine(base).embed
    import cv2
    import numpy as np

    rec, err = None, None
    for path in _load_paths("sface", base):
        try:
            rec = cv2.FaceRecognizerSF.create(path, "")
            break
        except Exception as e:
            err = e
    if rec is None:
        raise RuntimeError(
            f"얼굴 인식 모델(SFace)을 열지 못했습니다 — {err}\n"
            f"  파일: {model_path('sface', base)}\n"
            f"  [⚙ 얼굴 인식 준비]로 다시 받아 보시고, 계속 되면 이 폴더의 모델 파일을 "
            f"지우고 다시 받아 주세요: {model_dir(base)}")

    def embed(rgb, face):
        img = np.asarray(rgb)
        bgr = cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if img.ndim == 3 and img.shape[2] >= 3 else img
        row = face[4] if len(face) > 4 else None
        try:
            if row is not None:
                crop = rec.alignCrop(bgr, row)            # 눈·코·입 위치로 반듯하게
            else:
                x, y, w, h = [int(round(float(v))) for v in face[:4]]
                x, y = max(0, x), max(0, y)
                w, h = max(1, w), max(1, h)
                crop = cv2.resize(bgr[y:y + h, x:x + w], (112, 112))
            return np.asarray(rec.feature(crop), dtype="float32").ravel()
        except Exception:
            return None

    return embed


def similarity(v1, v2):
    """두 특징 벡터의 코사인 유사도 (0~1) — OpenCV 없이도 계산"""
    try:
        a = [float(x) for x in v1]
        b = [float(x) for x in v2]
    except (TypeError, ValueError):
        return 0.0
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _usable_faces(faces, rgb_shape):
    """수어 통역사 자리(우측 하단)의 얼굴을 빼고 남긴다 (v2.0.3)

    실제 뉴스 화면에는 우측 하단(x>0.80, y>0.68)에 수어 통역사가 늘 있습니다.
    그 얼굴을 '아나운서'로 잘못 잡으면 리포트 시작·끝이 통째로 어긋납니다.
    """
    try:
        import studio_detect as sd
    except Exception:
        return list(faces or [])
    try:
        h, w = int(rgb_shape[0]), int(rgb_shape[1])
        if w < 160 or h < 90:      # 분석용 크기(320×180)보다 작은 그림은 그대로 (검사용 그림)
            return list(faces or [])
    except Exception:
        return list(faces or [])
    out = []
    for f in faces or []:
        try:
            if sd.in_interpreter(f, rgb_shape):
                continue
        except Exception:
            pass
        out.append(f)
    return out


def _photo_rgb(path, max_side=PHOTO_MAX):
    """사진 파일 → 분석용 RGB 배열 (긴 쪽 max_side 로 축소)

    v2.0.2 — 스마트폰 세로 사진은 EXIF 에 '돌려서 보라'는 표시만 있어, 그대로 열면
    얼굴이 옆으로 누워 검출되지 않습니다. exif_transpose 로 바로 세운 뒤 분석합니다.
    """
    import numpy as np
    from PIL import Image, ImageOps
    im = Image.open(path)
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    im = im.convert("RGB")
    w, h = im.size
    scale = min(1.0, float(max_side) / max(1, max(w, h)))
    if scale < 0.999:
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
    return np.asarray(im, dtype="uint8")


def photo_embedding(path, detector=None, embedder=None, base=None, engine=None):
    """사진 한 장 → (가장 큰 얼굴의 특징 벡터, 얼굴 수) — 얼굴이 없으면 (None, 0)"""
    det = detector or make_detector(base, engine=engine)
    emb = embedder or make_embedder(base, engine=engine)
    img = _photo_rgb(path)
    faces = det(img) or []
    faces = _usable_faces(faces, img.shape)          # 수어 통역사 얼굴 제외 (v2.0.3)
    if not faces:
        return None, 0
    faces = sorted(faces, key=lambda f: float(f[2]) * float(f[3]), reverse=True)
    return emb(img, faces[0]), len(faces)


def _vec_list(vec):
    """특징 벡터(numpy 배열 포함) → JSON 에 넣을 실수 목록 (빈 값은 [])"""
    try:
        if vec is None:
            return []
        return [round(float(v), 6) for v in vec]
    except Exception:
        return []


def photo_vectors(path, base=None, engines=None):
    """사진 한 장 → ({'insightface': 벡터, 'opencv': 벡터}, 얼굴 수) — 두 엔진 특징을 함께 (v2.1.0)"""
    use = list(engines or [e for e in (("insightface",) if precise_ready(base) else ())
                           + (("opencv",) if opencv_ready(base) else ())])
    if not use:
        return {}, 0
    img = _photo_rgb(path)
    out, seen, errs = {}, 0, []
    for eng in use:
        try:
            det = make_detector(base, engine=eng)
            emb = make_embedder(base, engine=eng)
        except Exception as e:
            errs.append(f"{ENGINE_LABEL.get(eng, eng)}: {e}")
            continue
        try:
            faces = _usable_faces(det(img) or [], img.shape)
        except Exception as e:
            errs.append(f"{ENGINE_LABEL.get(eng, eng)}: {e}")
            faces = []
        seen = max(seen, len(faces))
        if not faces:
            continue
        faces = sorted(faces, key=lambda f: float(f[2]) * float(f[3]), reverse=True)
        try:
            v = emb(img, faces[0])
        except Exception as e:
            errs.append(f"{ENGINE_LABEL.get(eng, eng)}: {e}")
            v = None
        if v is not None and len(list(v)) > 0:
            out[eng] = v
    return out, seen, errs


def ensure_embeddings(base=None, engine=None, log=None):
    """등록된 사진에서 그 엔진의 특징이 없는 것만 다시 뽑아 채웁니다 (v2.1.0)

    v1.5.7 에 등록한 사진은 SFace(128차원) 특징만 있습니다. 엔진을 InsightFace 로 바꾸면
    사진에서 ArcFace 특징을 새로 뽑아 목록에 함께 저장합니다(사진은 그대로).
    돌려주는 값: 새로 채운 장수
    """
    eng = normalize_engine(engine, base)
    key = EMB_KEYS.get(eng, "특징")
    items = load_registry(base)
    todo = [it for it in items if not it.get(key) and it.get("파일")]
    if not todo:
        return 0
    fixed = 0
    for it in todo:
        p = face_dir(base) / it["파일"]
        if not p.is_file():
            continue
        try:
            vec, _n = photo_embedding(p, base=base, engine=eng)
        except Exception:
            vec = None
        if vec is None:
            continue
        it[key] = [round(float(v), 6) for v in vec]
        fixed += 1
        if log:
            log(f"  · 등록 사진에서 {ENGINE_LABEL[eng]} 특징을 다시 뽑았습니다: {it.get('이름')}")
    if fixed:
        save_registry(items, base)
    return fixed


# ---------------------------------------------------------------- 등록 목록
def load_registry(base=None):
    try:
        data = json.loads(registry_path(base).read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = data.get("items") if isinstance(data, dict) else data
    out = []
    for it in rows or []:
        if not isinstance(it, dict):
            continue
        emb = [float(v) for v in (it.get("특징") or [])]
        arc = [float(v) for v in (it.get("특징_arcface") or [])]
        if not emb and not arc:
            continue
        out.append({"이름": str(it.get("이름") or ""), "파일": str(it.get("파일") or ""),
                    "추가": str(it.get("추가") or ""), "특징": emb, "특징_arcface": arc})
    return out


def save_registry(items, base=None):
    face_dir(base).mkdir(parents=True, exist_ok=True)
    data = {"version": "2.1.0", "items": list(items or [])}
    registry_path(base).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    return data


def count(base=None):
    return len(load_registry(base))


def registered_photos(base=None):
    """등록된 사진 경로 목록 — 파일이 실제로 있는 것만"""
    out = []
    for it in load_registry(base):
        p = face_dir(base) / it["파일"] if it.get("파일") else None
        if p is not None and p.is_file():
            out.append(p)
    return out


def register(paths, base=None, detector=None, embedder=None, log=None, engine=None):
    """아나운서 얼굴 사진 등록 — 사진을 앱 폴더로 복사하고 특징을 뽑아 둡니다

    v2.1.0 — 정밀(InsightFace)·폴백(YuNet+SFace) 특징을 **함께** 저장합니다.
    나중에 엔진을 바꿔도 사진을 다시 등록할 필요가 없습니다(사진만 있으면 다시 뽑습니다).
    돌려주는 값: (추가된 목록, 실패 목록) — 실패 목록은 [(경로, 이유)]
    """
    items = load_registry(base)
    fdir = face_dir(base)
    fdir.mkdir(parents=True, exist_ok=True)
    added, failed = [], []
    used = {Path(it["파일"]).name for it in items if it.get("파일")}
    manual = bool(detector or embedder)
    engines = ["opencv"] if manual else list(
        (("insightface", "opencv") if precise_ready(base)
         else (("opencv",) if opencv_ready(base) else ())))
    if not manual and not engines:
        why = ("얼굴 인식 엔진을 준비하지 못했습니다 — "
               + (engine_state(base).get("안내") or "[얼굴 인식 준비]를 먼저 눌러 주세요"))
        for src in paths or []:
            failed.append((str(src), why))
        if log:
            log(f"  ✖ {why}")
        return added, failed
    for src in paths or []:
        p = Path(src)
        if not p.is_file():
            failed.append((str(src), "파일을 찾지 못했습니다"))
            continue
        if len(items) >= FACE_KEEP:
            failed.append((str(src), f"등록은 {FACE_KEEP}장까지입니다"))
            continue
        name = p.name
        stem, suf = p.stem, p.suffix or ".jpg"
        n = 1
        while name in used:
            n += 1
            name = f"{stem}_{n}{suf}"
        vecs, nf, errs = {}, 0, []
        try:
            if manual:
                emb_one, nf = photo_embedding(p, detector=detector, embedder=embedder, base=base)
                vecs = {"opencv": emb_one} if emb_one is not None else {}
            else:
                vecs, nf, errs = photo_vectors(p, base=base, engines=engines)
        except Exception as e:
            failed.append((str(src), f"사진을 읽지 못했습니다: {e}"))
            continue
        if not vecs:
            if errs and len(errs) >= len(engines):
                failed.append((str(src), "얼굴 인식 엔진을 준비하지 못했습니다 — "
                                         + " / ".join(errs[:2])))
            else:
                failed.append((str(src), "사진에서 얼굴을 찾지 못했습니다 "
                                         "(얼굴이 작거나 흐리면 다른 사진으로)"))
            continue
        dest = fdir / name
        try:
            shutil.copy2(p, dest)
        except Exception as e:
            failed.append((str(src), f"사진을 복사하지 못했습니다: {e}"))
            continue
        item = {"이름": name, "파일": name, "추가": time.strftime("%Y-%m-%d %H:%M"),
                "특징": _vec_list(vecs.get("opencv")),
                "특징_arcface": _vec_list(vecs.get("insightface"))}
        items.append(item)
        used.add(name)
        added.append(item)
        if log:
            which = " · ".join(ENGINE_LABEL[e] for e in vecs) or "특징 없음"
            log(f"  · 아나운서 얼굴 등록: {name} (얼굴 {nf}개 중 가장 큰 얼굴 · {which})")
    if added:
        save_registry(items, base)
    return added, failed


def remove(name, base=None):
    """등록한 얼굴 한 장 지우기 — 사진 파일과 목록에서 함께"""
    items = load_registry(base)
    keep, gone = [], []
    for it in items:
        if it.get("이름") == name or it.get("파일") == name:
            gone.append(it)
        else:
            keep.append(it)
    if not gone:
        return False
    for it in gone:
        try:
            p = face_dir(base) / it["파일"]
            if p.is_file():
                p.unlink()
        except OSError:
            pass
    save_registry(keep, base)
    return True


def clear(base=None):
    """등록한 얼굴 모두 지우기"""
    n = 0
    for it in load_registry(base):
        try:
            p = face_dir(base) / it["파일"]
            if p.is_file():
                p.unlink()
                n += 1
        except OSError:
            pass
    save_registry([], base)
    return n


def reference_embeddings(base=None, engine=None):
    """등록된 얼굴들의 특징 벡터 목록 (비교 기준) — 고른 엔진의 특징 (v2.1.0)"""
    key = EMB_KEYS.get(normalize_engine(engine, base), "특징")
    return [it[key] for it in load_registry(base) if it.get(key)]


# ---------------------------------------------------------------- 프레임 훑기
def scan_frames(frames, refs=None, detector=None, embedder=None, threshold=SIM_MIN,
                base=None, progress=None, should_stop=None, companion=None, engine=None):
    """[(시각, rgb)] → [(시각, 아나운서인가, 가장 높은 유사도)]

    · frames 는 studio_detect.grab_frames 가 돌려주는 모양과 같습니다.
    · detector/embedder/refs 를 직접 주면 cv2·등록 없이도 돌 수 있습니다(검사용).
    · v2.0.3 — `companion`(보조 기준)을 주면 그 값 이상도 '있음'으로 표시해,
      복합 판단이 다른 신호와 함께 볼 수 있게 합니다(진행 기록에는 최고 유사도를 남김).
    · v2.1.0 — `engine` 으로 InsightFace / OpenCV 를 고를 수 있습니다(생략 시 정밀 엔진).
    """
    use = effective_engine(engine, base)
    refs = list(refs if refs is not None else reference_embeddings(base, use))
    if not refs:
        return []
    det = detector or make_detector(base, engine=use)
    emb = embedder or make_embedder(base, engine=use)
    low = float(threshold)
    if companion is not None:
        low = min(low, float(companion))
    out = []
    for t, rgb in frames:
        if should_stop and should_stop():
            break
        best = 0.0
        try:
            faces = det(rgb) or []
        except Exception:
            faces = []
        faces = _usable_faces(faces, rgb.shape)     # 수어 통역사 얼굴 제외 (v2.0.3)
        for face in faces:
            try:
                v = emb(rgb, face)
            except Exception:
                v = None
            if v is None:
                continue
            for r in refs:
                s = similarity(v, r)
                if s > best:
                    best = s
        out.append((round(float(t), 3), bool(best >= low), round(best, 3)))
        if progress and len(out) % 20 == 0:
            progress(f"아나운서 얼굴 확인 중… {len(out)}장")
    return out


SCAN_CHUNK = 240.0           # v2.2.0 — 대용량 영상도 240초씩 뽑아 RAM 스파이크 없이 (scan_video 와 같은 값)


def rows_in(rows, lo, hi):
    """[(시각, 있음, 유사도)] 에서 [lo, hi] 안의 줄만 (v2.2.0 — 전체 스캔 rows 를 나눠 쓰기)"""
    lo, hi = float(lo), float(hi)
    return [r for r in (rows or []) if lo - 1e-6 <= float(r[0]) <= hi + 1e-6]


def scan(ffmpeg, video, t0, t1, fps=SCAN_FPS, base=None, detector=None, embedder=None,
         refs=None, threshold=SIM_MIN, progress=None, should_stop=None, companion=None,
         engine=None):
    """영상의 [t0, t1] 을 훑어 등록한 얼굴이 나오는지 → scan_frames 결과

    v2.2.0 — 240초가 넘으면 잘라서 뽑습니다(grab_frames 가 한 번에 통째로 받아 RAM 을
    크게 쓰던 것 완화). 결과는 같은 시각 목록입니다.
    """
    import studio_detect as sd
    a, b = max(0.0, float(t0)), float(t1)
    if b - a <= SCAN_CHUNK:
        frames = sd.grab_frames(ffmpeg, video, a, b, fps=fps)
        return scan_frames(frames, refs=refs, detector=detector, embedder=embedder,
                           threshold=threshold, base=base, progress=progress,
                           should_stop=should_stop, companion=companion, engine=engine)
    out = []
    t = a
    while t < b - 0.05:
        if should_stop and should_stop():
            break
        end = min(b, t + SCAN_CHUNK)
        frames = sd.grab_frames(ffmpeg, video, t, end, fps=fps)
        part = scan_frames(frames, refs=refs, detector=detector, embedder=embedder,
                           threshold=threshold, base=base, progress=progress,
                           should_stop=should_stop, companion=companion, engine=engine)
        for r in part:
            if not out or float(r[0]) > float(out[-1][0]) + 1e-6:
                out.append(r)
        t = end
    return out


def face_runs(rows, min_run=MIN_RUN):
    """[(시각, 있음, 유사도)] → [{'있음':bool,'시작':,'끝':,'최고':}] — 같은 값이 이어지는 구간"""
    out = []
    for t, present, score in rows or []:
        if out and out[-1]["있음"] == bool(present):
            out[-1]["끝"] = float(t)
            out[-1]["장수"] += 1
            out[-1]["최고"] = max(out[-1]["최고"], float(score or 0.0))
        else:
            out.append({"있음": bool(present), "시작": float(t), "끝": float(t),
                        "장수": 1, "최고": float(score or 0.0)})
    return [r for r in out if (not r["있음"]) or r["장수"] >= int(min_run)]


def _pick_reappear(runs_list, a, b, min_len, end_window):
    """끝으로 삼을 '다시 나온 얼굴' 구간 — b 에 가장 가까운 것"""
    cands = [r for r in runs_list
             if r["있음"] and r["시작"] > a + max(5.0, float(min_len) * 0.5)
             and r["시작"] <= b + float(end_window)]
    if not cands:
        return None
    return min(cands, key=lambda r: abs(r["시작"] - b))


def face_bounds(found, rows, min_len=80.0, start_window=START_WINDOW,
                end_window=END_WINDOW, eps=EPS, min_run=MIN_RUN, base=None):
    """찾은 구간들 → 아나운서 얼굴 기준으로 시작·끝 보정 (v1.5.7)

    · 시작: 그 구간 앞뒤에서 등록한 얼굴이 **나오기 시작하는 순간**
    · 끝  : 현장 화면 뒤 그 얼굴이 **다시 나오는 순간 바로 직전**
    · 앞 구간 끝·뒤 구간 시작은 절대 침범하지 않습니다(인접 구간과 겹치지 않음).
    돌려주는 값: (found, [설명 줄])
    """
    lines = []
    runs_list = face_runs(rows, min_run=min_run)
    faces = [r for r in runs_list if r["있음"]]
    order = sorted([f for f in found or [] if f.get("찾음")],
                   key=lambda x: float(x.get("start") or 0.0))
    for i, f in enumerate(order):
        a, b = float(f.get("start") or 0.0), float(f.get("end") or 0.0)
        prev_end = float(order[i - 1].get("end") or 0.0) if i else 0.0
        nxt = float(order[i + 1].get("start") or 0.0) if i + 1 < len(order) else None
        new_a, new_b = a, b
        # ── 시작: 이 자리를 품고 있는 얼굴 구간, 없으면 창 안에서 처음 나오는 얼굴
        here = [r for r in faces if r["시작"] - eps <= a <= r["끝"] + eps]
        if here:
            new_a = max(float(here[0]["시작"]), a - float(start_window))
        else:
            after = [r for r in faces if a - 1.0 <= r["시작"] <= a + float(start_window)]
            if after:
                new_a = min(after, key=lambda r: r["시작"])["시작"]
        new_a = max(0.0, new_a, prev_end)             # v2.1.0 — 1초 간격은 tidy 가 앞 끝을 당겨 맞춤
        # ── 끝: 다시 나오는 얼굴 '바로 직전'
        r = _pick_reappear(runs_list, new_a, b, min_len, end_window)
        if r is not None:
            new_b = float(r["시작"]) - float(eps)
        if nxt is not None:
            new_b = min(new_b, nxt - MIN_GAP)          # v2.1.0 — 뒤 시작과 1초 띄움
        if new_b - new_a < max(5.0, float(min_len)):      # 너무 짧아지면 손대지 않음
            new_a, new_b = max(a, prev_end), b
        if new_b <= new_a:
            new_a, new_b = max(a, prev_end), b
        moved = []
        if abs(new_a - a) >= 0.08:
            moved.append(f"시작 {a:.2f} → {new_a:.2f}초(얼굴이 나오는 순간)")
        if abs(new_b - b) >= 0.08:
            moved.append(f"끝 {b:.2f} → {new_b:.2f}초(다시 나오는 얼굴 직전)")
        if moved and new_b - new_a > 1.0:
            f["원래얼굴전"] = [round(a, 2), round(b, 2)]
            f["start"], f["end"] = round(new_a, 2), round(new_b, 2)
            f["얼굴보정"] = moved
            near = [float(x["최고"]) for x in faces
                    if x["끝"] >= new_a - 0.5 and x["시작"] <= new_b + 0.5]
            f["얼굴유사도"] = round(max(near or [0.0]), 3)
            lines.append(f"  · 구간 {f.get('no')}: 아나운서 얼굴 경계 — " + " · ".join(moved))
        else:
            lines.append(f"  · 구간 {f.get('no')}: 아나운서 얼굴 경계 그대로")
    return found, lines


def apply_boundary_offsets(items, start_offset=None, end_offset=None, only=None,
                           total=None, min_len=MIN_LEN_OFFSET):
    """시작·끝 보정을 **모든 찾은 구간에 한 번** 반영합니다 (v2.1.6)

    왜 바꿨나 (v2.1.5 → v2.1.6)
      v2.1.5 의 `apply_start_lead` 는 ①`시작정밀`(장면 전환 프레임으로 잡은 시작)이면
      건너뛰고 ②앞 구간 끝이 `다음 시작 - 0.1초`로 붙어 있으면 그 앞까지 밖에 못 갔습니다.
      그래서 설정 창에서 값을 바꿔도 어떤 구간엔 적용되고 어떤 구간엔 안 되는 일이 생겼습니다.
      이제는 **모든 찾은 구간**에 사용자가 정한 값을 한 번씩 그대로 반영합니다.

    방향은 미리보기 창(`◀ -1초` / `+1초 ▶`)과 같습니다
      `-` = 더 이른 쪽(구간이 줄어듦) · `+` = 더 늦은 쪽(구간이 늘어남)

    순서가 중요합니다 (물림·디졸브 방지)
      ① 각 구간 **끝**에 `end_offset` 을 먼저 (0 < 끝 <= 전체 길이, 최소 `min_len`초 보장)
      ② 그 다음 각 구간 **시작**에 `start_offset` (앞 구간의 새 끝 + MIN_GAP 보다 앞으로는 안 감)
      이렇게 하면 앞 구간 끝이 먼저 1초 당겨진 뒤, 뒷 구간 시작이 그 생긴 여유만큼
      자연스럽게 당겨져서 두 구간이 0.1초로 맞물리지 않습니다.

    돌려주는 값: 설명 줄 목록 (items 는 제자리에서 바뀝니다)
    """
    lines = []
    try:
        start_off = 0.0 if start_offset is None else float(start_offset)
    except (TypeError, ValueError):
        start_off = 0.0
    try:
        end_off = 0.0 if end_offset is None else float(end_offset)
    except (TypeError, ValueError):
        end_off = 0.0
    start_off = max(-MAX_OFFSET, min(MAX_OFFSET, start_off))
    end_off = max(-MAX_OFFSET, min(MAX_OFFSET, end_off))
    rows = [r for r in (items or []) if r.get("찾음", True)
            and (only is None or only(r))]
    if not rows or (abs(start_off) < 0.01 and abs(end_off) < 0.01):
        return lines
    rows.sort(key=lambda r: float(r.get("start") or 0.0))
    hard_end = float(total) if total else None
    # ---- ① 끝 먼저
    if abs(end_off) >= 0.01:
        for r in rows:
            start = float(r.get("start") or 0.0)
            old = float(r.get("end") or 0.0)
            new = round(old + end_off, 2)
            if hard_end is not None:
                new = min(new, round(hard_end, 2))
            if new <= start + 0.05:
                continue                      # 너무 짧아지면 그 구간은 그대로
            new = max(new, round(start + float(min_len), 2))
            if abs(new - old) < 0.01:
                continue
            r["end"] = new
            if "길이" in r:
                r["길이"] = round(new - start, 2)
            r.setdefault("끝보정", round(new - old, 2))
            lines.append(f"  · 구간 {r.get('no')}: 끝 {fmt(old)} → {fmt(new)}"
                         f"({'앞으로' if new < old else '뒤로'} {abs(new - old):.1f}초 · 끝 보정 {end_off:+g}초)")
    # ---- ② 시작 (앞 구간의 **새** 끝 + MIN_GAP 을 지킴)
    if abs(start_off) >= 0.01:
        prev_end = None
        for r in rows:
            old = float(r.get("start") or 0.0)
            new = round(old + start_off, 2)
            new = max(0.0, new)
            if prev_end is not None:
                new = max(new, round(prev_end + MIN_GAP, 2))
            end = float(r.get("end") or 0.0)
            new = min(new, round(end - 0.5, 2))
            if new < 0:
                new = 0.0
            if abs(new - old) < 0.01:
                prev_end = end
                continue
            r["start"] = new
            if "길이" in r:
                r["길이"] = round(end - new, 2)
            r.setdefault("시작보정", round(new - old, 2))
            lines.append(f"  · 구간 {r.get('no')}: 시작 {fmt(old)} → {fmt(new)}"
                         f"({'앞으로' if new < old else '뒤로'} {abs(new - old):.1f}초 · 시작 보정 {start_off:+g}초)"
                         + (" (앞 구간 끝과 붙지 않게 조금 못 감)" if prev_end is not None
                            and abs(new - (prev_end + MIN_GAP)) < 0.011 else ""))
            prev_end = end
    return lines


def apply_start_lead(items, lead=None, only=None):
    """예전 이름 (v2.1.5) — '앞당김'을 시작 보정으로 바꿔 넘깁니다

    `lead` 는 **앞당기는 거리(양수)** 였습니다. 방향이 반대라 v2.1.6 부터는
    `apply_boundary_offsets(items, start_offset=-lead)` 로 이어 줍니다.
    """
    lead = START_LEAD if lead is None else float(lead)
    if lead <= 0:
        return []
    return apply_boundary_offsets(items, start_offset=-lead, end_offset=0.0,
                                  only=only)


def apply_face_anchor(found, ffmpeg, video, total=None, min_len=80.0,
                      start_window=START_WINDOW, end_window=END_WINDOW,
                      threshold=SIM_MIN, fps=SCAN_FPS, base=None, detector=None,
                      embedder=None, refs=None, progress=None, should_stop=None,
                      engine=None, lead=None, rows=None):
    """영상을 훑어 등록한 아나운서 얼굴로 모든 구간의 시작·끝을 맞춥니다 (v1.5.7 · v2.1.0 엔진 선택)

    v2.2.0 — rows 를 주면 구간마다 다시 훑지 않고 그 전체 스캔 결과에서 [lo, hi] 만 꺼내 씁니다.
    돌려주는 값: (found, [설명 줄]) — 등록 얼굴·엔진이 없으면 그대로 돌려줍니다.
    """
    lines = []
    use = effective_engine(engine, base)
    if refs is None:
        try:
            if ensure_embeddings(base, use, log=progress):
                pass
        except Exception:
            pass
    refs = list(refs if refs is not None else reference_embeddings(base, use))
    if not refs or not found or not ffmpeg:
        return found, lines
    got_rows = []
    order = sorted([f for f in found if f.get("찾음")],
                   key=lambda x: float(x.get("start") or 0.0))
    for f in order:
        if should_stop and should_stop():
            break
        a, b = float(f.get("start") or 0.0), float(f.get("end") or 0.0)
        lo = max(0.0, a - float(start_window) - 1.0)
        hi = b + float(end_window)
        if total:
            hi = min(float(total), hi)
        if rows is not None:
            got_rows += rows_in(rows, lo, hi)
            continue
        if progress:
            progress(f"구간 {f.get('no')}: 아나운서 얼굴을 확인합니다 "
                     f"({fmt(t_span(hi - lo))} 대역)")
        try:
            got_rows += scan(ffmpeg, video, lo, hi, fps=fps, base=base, detector=detector,
                             embedder=embedder, refs=refs, threshold=threshold,
                             progress=progress, should_stop=should_stop, engine=use)
        except Exception as e:
            lines.append(f"  · 구간 {f.get('no')}: 얼굴 확인을 건너뜁니다 ({e})")
    rows = got_rows
    if not rows:
        return found, lines
    rows.sort(key=lambda r: r[0])
    found, more = face_bounds(found, rows, min_len=min_len, start_window=start_window,
                              end_window=end_window, base=base)
    # v2.1.6 — 시작·끝 보정은 부르는 쪽(landscape_maker)에서 **모든 구간에 한 번** 합니다.
    #   (여기서 하면 기사·장면으로 잡은 구간과 얼굴로 잡은 구간이 다르게 움직여 혼란스러웠음)
    return found, lines + more


# ---------------------------------------------------- v2.0.0 얼굴만으로 리포트 찾기
def face_clusters(rows, min_run=MIN_RUN):
    """[(시각, 있음, 유사도)] → 등록한 얼굴이 나온 구간만 [{시작, 끝, 최고}]"""
    return [r for r in face_runs(rows, min_run=min_run) if r.get("있음")]


def build_reports(runs, total=None, min_len=FACE_MIN_LEN, max_len=FACE_MAX_LEN,
                  eps=EPS, limit=FACE_MAX_REPORTS, dan_separate=False,
                  dan_min_len=30.0):
    """얼굴 구간 → 리포트 구간 (기사 없이 얼굴만으로)

    F_i 시작 → (현장 화면) → F_(i+1) 시작 0.06초 전  =  리포트 하나.
    돌려주는 값: (리포트 목록, 뺀 구간 목록)
        리포트 : {'no','start','end','길이','얼굴시작','다음얼굴','상한'}
        뺀 구간: {'start','end','길이','이유'} — 최소 길이에 못 미친 인사·단신

    v2.0.3 — `단신`으로 표시된 구간(파란 배경 단신 화면)은 **자르지 않고**,
    바로 앞 리포트의 끝으로 삼습니다(직전 리포트 끝 = 단신 시작 직전).
    v2.1.2 — `dan_separate` 를 켜면 이어진 단신 화면들을 하나의 단신 블록으로
    묶어 단신 구간으로 따로 자릅니다. 단신은 리포트 최소(기본 60초)가 아니라
    단신 최소(`dan_min_len`, 기본 30초)를 씁니다. 묶기는 단신 화면에서만 하고,
    다른 화면(리포트)은 기존 규칙대로 둡니다.
    """
    faces = list(runs or [])
    if dan_separate:
        try:
            import studio_detect as sd
            faces = sd.merge_dan_blocks(faces)
        except Exception:
            pass
    if total:
        end_all = float(total)
    else:
        end_all = max([float(r.get("끝") or 0.0) for r in faces] or [0.0])
    out, skipped = [], []
    for i, r in enumerate(faces):
        a = float(r.get("시작") or 0.0)
        if i + 1 < len(faces):
            b = float(faces[i + 1].get("시작") or 0.0) - float(eps)
            b = min(b, float(faces[i + 1].get("시작") or 0.0) - MIN_GAP)   # v2.1.0
        else:
            b = end_all
        if b <= a:
            continue
        length = b - a
        if r.get("단신"):
            if not dan_separate:
                skipped.append({"start": round(a, 2), "end": round(b, 2),
                                "길이": round(length, 2),
                                "이유": "파란 배경 단신 화면 — 자르지 않음(직전 리포트 끝 경계)",
                                "단신": True})
                continue
            # 단신 블록을 따로 자름 — 단신 최소(기본 30초)
            if length < max(1.0, float(dan_min_len)):
                skipped.append({"start": round(a, 2), "end": round(b, 2),
                                "길이": round(length, 2),
                                "이유": f"단신 최소 {float(dan_min_len):g}초보다 짧음",
                                "단신": True})
                continue
            capped = False
            if max_len and length > float(max_len):
                b = a + float(max_len)
                length = b - a
                capped = True
            out.append({"no": len(out) + 1, "start": round(a, 2), "end": round(b, 2),
                        "길이": round(length, 2), "얼굴시작": True, "상한": capped,
                        "얼굴유사도": round(float(r.get("최고") or 0.0), 3),
                        "단신": True, "화면": "단신",
                        "묶음": int(r.get("묶음") or 1)})
            if limit and len(out) >= int(limit):
                break
            continue
        if length < max(1.0, float(min_len)):
            skipped.append({"start": round(a, 2), "end": round(b, 2),
                            "길이": round(length, 2),
                            "이유": f"{float(min_len):g}초보다 짧음"})
            continue
        capped = False
        if max_len and length > float(max_len):
            b = a + float(max_len)
            length = b - a
            capped = True
        out.append({"no": len(out) + 1, "start": round(a, 2), "end": round(b, 2),
                    "길이": round(length, 2), "얼굴시작": True, "상한": capped,
                    "얼굴유사도": round(float(r.get("최고") or 0.0), 3)})
        if limit and len(out) >= int(limit):
            break
    return out, skipped


def _first_face_time(rows, after=None):
    """훑은 결과에서 얼굴이 처음 잡힌 시각 (없으면 None) — after 를 주면 그 뒤만"""
    for t, present, _s in rows or []:
        if present and (after is None or float(t) >= float(after)):
            return float(t)
    return None


def _face_cut(ffmpeg, video, t, span, base=None, detector=None, embedder=None,
              refs=None, threshold=SIM_MIN, total=None, engine=None):
    """경계 부근의 **장면 전환 프레임** — 그 직후에 얼굴이 잡혀야 인정 (v2.1.0)

    5fps 로 훑으면 8.0초 경계가 8.1초로 잡혀 0.1초씩 늘 밀립니다. 장면 전환은
    프레임 단위로 정확하므로, 전환 직후 2~3장을 보고 얼굴이 있으면 그 전환 시각을 씁니다.
    """
    try:
        import studio_detect as sd
    except Exception:
        return None
    lo = max(0.0, float(t) - float(span))
    hi = float(t) + float(span)
    if total:
        hi = min(float(total), hi)
    if hi <= lo:
        return None
    cuts = []
    try:
        # v2.1.5 — TransNetV2(ONNX) 먼저 → 없으면 OpenCV 히스토그램(scene_cuts)
        import transnet as tn
        cuts = tn.scene_cuts(ffmpeg, video, lo, hi,
                             fallback=lambda a, b: sd.scene_cuts(ffmpeg, video, a, b))
    except Exception:
        try:
            cuts = sd.scene_cuts(ffmpeg, video, lo, hi)
        except Exception:
            return None
    if not cuts:
        return None
    cuts.sort(key=lambda c: abs(float(c) - float(t)))
    for cut in cuts[:3]:
        try:
            rows = scan(ffmpeg, video, cut + 0.02, min(hi, cut + 0.28), fps=8.0, base=base,
                        detector=detector, embedder=embedder, refs=refs,
                        threshold=threshold, progress=None, engine=engine)
        except Exception:
            continue
        hit = _first_face_time(rows)
        if hit is not None:
            return round(float(cut), 3)
    return None


def refine_reports(ffmpeg, video, reports, total=None, fps=REFINE_FPS, span=REFINE_SPAN,
                   base=None, detector=None, embedder=None, refs=None, threshold=SIM_MIN,
                   eps=EPS, progress=None, should_stop=None, engine=None):
    """경계를 장면 전환·0.2초 간격으로 다시 다듬습니다 → (reports, [설명 줄])

    · 시작: 1순위 장면 전환 프레임(그 직후에 얼굴이 잡혀야 함), 없으면 0.2초 간격으로 본
            **얼굴이 처음 잡히는 순간**
    · 끝  : 그 장면 전환에서 MIN_GAP(0.1초) 앞 — 0.1초 단위 표시로도 다음 리포트와 갈리게
    cv2·등록 얼굴이 없으면 손대지 않고 그대로 돌려줍니다(안전).
    """
    lines = []
    use = effective_engine(engine, base)
    refs = list(refs if refs is not None else reference_embeddings(base, use))
    if not refs or not ffmpeg or not reports:
        return reports, lines
    out = [dict(r) for r in reports]
    for r in out:
        if should_stop and should_stop():
            break
        for key in ("start", "end"):
            t = float(r.get(key) or 0.0)
            if key == "end" and total and t >= float(total) - 0.3:
                continue          # 영상 끝까지 이어진 마지막 리포트 — 끝을 당길 이유 없음
            cut = _face_cut(ffmpeg, video, t, float(span), base=base, detector=detector,
                            embedder=embedder, refs=refs, threshold=threshold,
                            total=total, engine=use)
            new = None
            if cut is not None:
                new = cut if key == "start" else cut - max(float(eps), MIN_GAP)
            else:
                lo = max(0.0, t - float(span))
                hi = t + float(span)
                if total:
                    hi = min(float(total), hi)
                if hi <= lo:
                    continue
                try:
                    rows = scan(ffmpeg, video, lo, hi, fps=fps, base=base, detector=detector,
                                embedder=embedder, refs=refs, threshold=threshold,
                                progress=None, should_stop=should_stop, engine=use)
                except Exception:
                    continue
                hit = _first_face_time(rows, after=(t - 0.4) if key == "end" else None)
                if hit is None:
                    continue
                new = hit if key == "start" else hit - float(eps)
            new = max(0.0, round(new, 2))
            if total:
                new = min(float(total), new)
            if abs(new - t) >= 0.05:
                how = "장면 전환 프레임" if cut is not None else f"{float(fps):g}fps 정밀 확인"
                lines.append(f"  · 리포트 {r.get('no')}: {('시작' if key == 'start' else '끝')} "
                             f"{t:.2f} → {new:.2f}초({how})")
                r[key] = new
            if key == "start" and cut is not None:
                r["시작정밀"] = True        # v2.1.5 — 장면 전환으로 잡았으니 앞당기지 않음
        r["길이"] = round(float(r["end"]) - float(r["start"]), 2)
    # 겹치지 않게 — 앞 리포트 끝은 다음 리포트 시작보다 앞서야 합니다
    for i, r in enumerate(out[:-1]):
        nxt = float(out[i + 1].get("start") or 0.0)
        if float(r["end"]) > nxt - MIN_GAP:
            r["end"] = round(max(float(r["start"]) + 1.0, nxt - MIN_GAP), 2)
            r["길이"] = round(float(r["end"]) - float(r["start"]), 2)
            lines.append(f"  · 리포트 {r.get('no')}: 다음 리포트와 겹쳐 끝을 {r['end']:.2f}초로 당김")
    return out, lines


# v2.1.5 — 큐시트(뉴스데스크) 예상 시간대 안에서만 얼굴·화면을 보는 탐색
#   전체 영상을 훑지 않고 해당 항목의 예상 시간(누적~누적+소요) 좌우만 보므로
#   훨씬 빠르고, 엉뚱한 곳의 얼굴을 잡지 않습니다.
CUE_MARGIN_IN = 8.0             # 예상 시작보다 이만큼 앞부터 봄 (앵커가 먼저 나올 수 있음)
CUE_MARGIN_OUT = 12.0           # 예상 끝보다 이만큼 뒤까지 봄


def cue_window_bounds(window, total=None, margin_in=CUE_MARGIN_IN,
                      margin_out=CUE_MARGIN_OUT):
    """큐시트 항목 → (예상시작, 예상끝) — 없거나 뒤집혔으면 None

    '예상시작'/'start' 를 받아들이고 '길이' 가 있으면 그것으로 끝을 만듭니다.
    """
    def _f(*names):
        for name in names:
            v = window.get(name)
            if v not in (None, ""):
                try:
                    return float(v)
                except (TypeError, ValueError):
                    continue
        return None
    s = _f("예상시작", "start", "누적")
    e = _f("예상끝", "end")
    dur = _f("길이", "소요")
    if s is None:
        return None
    s = max(0.0, s)
    if e is None:
        e = s + (dur if dur and dur > 0 else 60.0)
    if e <= s:
        e = s + (dur if dur and dur > 0 else 60.0)
    if total:
        s = min(s, max(0.0, float(total) - 1.0))
        e = min(e, float(total))
    if e <= s:
        return None
    return s, e


def reports_from_windows(ffmpeg, video, windows, total=None, fps=SCAN_FPS, base=None,
                         detector=None, embedder=None, refs=None, threshold=SIM_MIN,
                         companion=None, engine=None, progress=None, should_stop=None,
                         margin_in=CUE_MARGIN_IN, margin_out=CUE_MARGIN_OUT,
                         lead=None, refine=True, end_check=False, end_threshold=None,
                         end_margin=None):
    """큐시트의 예상 시간대마다 그 안에서만 리포트 구간을 만듭니다 (v2.1.5)

    · 항목마다 [예상시작-앞여유, 예상끝+뒤여유] 만 훑어 얼굴이 나오는 순간을 시작으로
      잡고, 그 안에서 얼굴이 다시 나오면 그 직전을 끝으로 합니다(없으면 예상 끝).
    · 얼굴이 하나도 안 나오면 **지운 게 아니라** 예상 시간(누적~누적+소요)을 그대로 넣고
      '큐시트 예상 시간' 이라고 근거를 남깁니다 — 사람이 눈으로 보고 고칠 수 있게.
    · 찾은 뒤에는 장면 전환으로 경계를 다듬고(refine_reports), 얼굴 인식 지연만큼
      시작을 앞당깁니다 — v2.1.6 부터는 이 함수 안에서 하지 않고, 부르는 쪽에서
      `apply_boundary_offsets` 로 **모든 구간에 한 번** 반영합니다(설정 창의 시작·끝 보정).

    돌려주는 값: (리포트 목록, 뺀 구간 목록, 안내 문구)
    """
    wins = []
    for k, w in enumerate(windows or []):
        if not isinstance(w, dict):
            continue
        got = cue_window_bounds(w, total=total, margin_in=margin_in, margin_out=margin_out)
        if not got:
            continue
        wins.append((got[0], got[1], w, k))
    wins.sort(key=lambda x: x[0])
    if not wins:
        return [], [], "큐시트에서 쓸 수 있는 예상 시간이 없습니다 — 번호를 골랐는지 확인해 주세요."
    reports, skipped = [], []
    for i, (s, e, w, _k) in enumerate(wins):
        if should_stop and should_stop():
            break
        nxt = wins[i + 1][0] if i + 1 < len(wins) else None
        lo = max(0.0, s - float(margin_in))
        hi = e + float(margin_out)
        if total:
            hi = min(float(total), hi)
        if nxt is not None:
            hi = min(hi, nxt - float(MIN_GAP))
        if hi <= lo:
            hi = lo + 0.5
        if progress:
            progress(f"구간 {w.get('no') or i + 1}: 예상 {fmt(s)}~{fmt(e)} 안에서 얼굴을 봅니다 "
                     f"({fmt(lo)}~{fmt(hi)})")
        try:
            rows = scan(ffmpeg, video, lo, hi, fps=fps, base=base, detector=detector,
                        embedder=embedder, refs=refs, threshold=threshold,
                        progress=None, should_stop=should_stop, companion=companion,
                        engine=engine)
        except Exception as ex:
            rows = []
            if progress:
                progress(f"  · 구간 {w.get('no') or i + 1}: 얼굴 확인을 건너뜁니다 ({ex})")
        runs = face_clusters(rows) if rows else []
        if runs:
            start = max(lo, float(runs[0].get("시작") or lo))
            later = [r for r in runs[1:] if float(r.get("시작") or 0.0) > start + 1.0]
            end = (float(later[0].get("시작")) - MIN_GAP) if later else e
            how = "얼굴"
        else:
            start, end, how = s, e, "큐시트 예상 시간"
        if total:
            start = min(start, max(0.0, float(total) - 0.5))
            end = min(end, float(total))
        if end <= start:
            end = min(float(total), start + 1.0) if total else start + 1.0
        reports.append({"no": int(w.get("no") or i + 1), "start": round(float(start), 2),
                        "end": round(float(end), 2), "길이": round(float(end) - float(start), 2),
                        "원래번호": w.get("순번") or w.get("no"),
                        "제목": str(w.get("제목") or ""), "찾음": True, "큐시트": True,
                        "근거": how, "소요": w.get("길이") or w.get("소요")})
        if progress:
            progress(f"  · 구간 {reports[-1]['no']}: {fmt(start)} ~ {fmt(end)} "
                     f"({end - start:.0f}초 · {how})")
    if refine and reports and not (should_stop and should_stop()):
        reports, lines = refine_reports(ffmpeg, video, reports, total=total, base=base,
                                        detector=detector, embedder=embedder, refs=refs,
                                        threshold=threshold, progress=progress,
                                        should_stop=should_stop, engine=engine)
        if progress:
            for line in lines:
                progress(line)
    if end_check and reports and not (should_stop and should_stop()):
        try:
            import end_screen as es
            kw = {}
            if end_threshold is not None:
                kw["threshold"] = end_threshold
            if end_margin is not None:
                kw["end_margin"] = end_margin
            reports, es_lines = es.apply_end_screen_face_only(
                reports, ffmpeg, video, total=total, base=base,
                progress=progress, should_stop=should_stop, **kw)
            if progress:
                for line in es_lines:
                    progress(line)
        except Exception as ex:
            if progress:
                progress(f"끝 화면 경계를 건너뜁니다: {ex}")
    # 겹치지 않게 — 앞 리포트 끝은 다음 리포트 시작보다 앞서야 합니다
    reports.sort(key=lambda r: float(r.get("start") or 0.0))
    for i, r in enumerate(reports[:-1]):
        nxt = float(reports[i + 1].get("start") or 0.0)
        if float(r["end"]) > nxt - MIN_GAP:
            r["end"] = round(max(float(r["start"]) + 0.5, nxt - MIN_GAP), 2)
            r["길이"] = round(float(r["end"]) - float(r["start"]), 2)
    reports = [r for r in reports if float(r["end"]) - float(r["start"]) >= 0.5]
    return reports, skipped, ""


def face_only_find(ffmpeg, video, total=None, t0=0.0, min_len=FACE_MIN_LEN,
                   max_len=FACE_MAX_LEN, fps=SCAN_FPS, base=None, detector=None,
                   embedder=None, refs=None, threshold=None, limit=FACE_MAX_REPORTS,
                   refine=True, progress=None, should_stop=None, companion=None,
                   classify=True, blue_min=None, min_share=None, engine=None,
                   end_check=True, end_threshold=None, end_margin=None, lead=None,
                   dan_separate=False, dan_min_len=30.0, windows=None,
                   rows=None, studio_rows=None):
    """기사 없이 **얼굴만으로** 리포트 구간을 찾습니다 (v2.0.0 · v2.1.0 InsightFace)

    v2.0.3 — `classify`(파란 배경 단신 제외/직전 자르기)를 켜면, 얼굴이 나온 구간마다
    파란 배경인지 보고 **단신 화면은 자르지 않고 직전 리포트의 끝**으로 씁니다.
    v2.1.0 — `engine` 으로 InsightFace(기본) / OpenCV 를 고를 수 있고, 기준값을 주지 않으면
    엔진에 맞는 기본값(ArcFace 42% · SFace 36.3%)을 씁니다.
    v2.1.2 — `end_check` 가 켜져 있으면 리포트 안에서 등록한 끝 화면(로고 등)이
    나오는지 보고 그 직전을 끝으로 자릅니다 (등록이 없으면 아무것도 안 함).
    `dan_separate` 를 켜면 이어진 단신 화면들을 하나의 단신 블록으로 묶어
    단신 구간으로 따로 자릅니다 (단신 최소 `dan_min_len`, 기본 30초).

    돌려주는 값: (리포트 목록, 뺀 구간 목록, 안내 문구) — 안내가 있으면 찾지 못한 것입니다.
    """
    use = effective_engine(engine, base)
    if threshold is None:
        threshold = engine_threshold(use, base)
    if companion is None and precise_state(base).get("준비"):
        companion = engine_companion(use, base) if use == "insightface" else None
    if refs is None:
        try:
            ensure_embeddings(base, use, log=progress)
        except Exception:
            pass
    refs = list(refs if refs is not None else reference_embeddings(base, use))
    if not refs:
        return [], [], "등록한 아나운서 얼굴이 없습니다 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요."
    if not ffmpeg:
        return [], [], "ffmpeg 가 없어 영상을 훑을 수 없습니다."
    if not total or float(total) <= 0:
        return [], [], "영상 길이를 확인하지 못했습니다 — 다른 파일로 해보거나 [▶]로 재생해 보세요."
    if windows:
        # v2.1.5 — 큐시트 예상 시간대만 봄 (전체 훑기 대신 · 훨씬 빠름)
        return reports_from_windows(
            ffmpeg, video, windows, total=total, fps=fps, base=base,
            detector=detector, embedder=embedder, refs=refs, threshold=threshold,
            companion=companion, engine=use, progress=progress,
            should_stop=should_stop, lead=lead, refine=refine,
            end_check=end_check, end_threshold=end_threshold, end_margin=end_margin)
    start_at = max(0.0, float(t0 or 0.0))
    if start_at >= float(total):
        start_at = 0.0
    low = float(threshold)
    comp = float(companion) if companion is not None else low
    if progress:
        progress(f"아나운서 얼굴만으로 리포트를 찾습니다 — {fmt(start_at)}부터 "
                 f"{fmt(total)}까지 (초당 {float(fps):g}장 · 기준 {pct(low)}"
                 + (f" · 보조 {pct(comp)}" if comp < low else "") + ")")
    if rows is None:
        rows = scan(ffmpeg, video, start_at, float(total), fps=fps, base=base,
                    detector=detector, embedder=embedder, refs=refs, threshold=threshold,
                    progress=progress, should_stop=should_stop, companion=companion,
                    engine=use)
    else:
        # v2.3.0 — 녹화 중 미리 훑어 둔 얼굴 rows 를 그대로 씁니다 (재스캔 0)
        rows = [r for r in rows if float(r[0]) >= start_at - 1e-6
                and float(r[0]) <= float(total) + 1e-6]
    if not rows:
        return [], [], "영상을 훑지 못했습니다 — 영상 파일과 ffmpeg 를 확인해 주세요."
    if progress:
        progress(diag_line(rows, low, companion))     # v2.0.3 — 최고 유사도/기준을 그대로
    runs = face_clusters(rows)
    if classify and runs:
        runs, _lines = classify_runs(ffmpeg, video, runs, blue_min=blue_min,
                                     min_share=min_share, total=total,
                                     progress=progress, should_stop=should_stop,
                                     studio_rows=studio_rows)
        if progress:
            progress(blue_diag(runs))
    if progress:
        progress(f"등록한 얼굴이 {len(runs)}번 나왔습니다 — 리포트 구간을 만드는 중")
    reports, skipped = build_reports(runs, total=total, min_len=min_len, max_len=max_len,
                                     limit=limit, dan_separate=dan_separate,
                                     dan_min_len=dan_min_len)
    if refine and reports and not (should_stop and should_stop()):
        reports, lines = refine_reports(ffmpeg, video, reports, total=total, base=base,
                                        detector=detector, embedder=embedder, refs=refs,
                                        threshold=threshold, progress=progress,
                                        should_stop=should_stop, engine=use)
        if progress:
            for line in lines:
                progress(line)
    # v2.1.2 — 끝 화면: 리포트 끝과 다음 앵커 사이에 낀 로고 화면이 있으면 그 직전을 끝으로
    #   (등록한 끝 화면이 없으면 아무것도 하지 않음)
    if end_check and reports and not (should_stop and should_stop()):
        try:
            import end_screen as es
            reports, es_lines = es.apply_end_screen_face_only(
                reports, ffmpeg, video, total=total, base=base,
                threshold=end_threshold, min_len=min_len,
                progress=progress, should_stop=should_stop,
                end_margin=end_margin)
            if progress:
                for line in es_lines:
                    progress(line)
        except Exception as e:
            if progress:
                progress(f"끝 화면 경계를 건너뜁니다: {e}")
    if progress:
        for s in skipped:
            progress(f"  · {fmt(s['start'])}~{fmt(s['end'])} ({s['길이']:.0f}초)는 뺐습니다 — {s['이유']}")
        for r in reports:
            progress(f"  · 리포트 {r['no']}: {fmt(r['start'])} ~ {fmt(r['end'])}"
                     f" ({r['길이']:.0f}초)" + (" · 최대 길이로 자름" if r.get("상한") else ""))
    if not reports:
        n_dan = len([r for r in runs if r.get("단신")])
        if n_dan:
            return [], skipped, (f"기준을 넘은 얼굴 화면 {n_dan}곳이 모두 파란 배경 단신이라 "
                                 "잘라 낼 리포트가 없습니다 — [파란 배경 단신 제외]를 끄거나 "
                                 "최소 길이를 낮춰 보세요.")
        return [], skipped, (f"{float(min_len):g}초보다 긴 리포트를 찾지 못했습니다 — "
                                    "최소 길이를 낮추거나 얼굴 사진을 더 넣어 보세요.")
    return reports, skipped, ""


def fmt(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "0:00"
    return f"{int(v // 60)}:{int(v % 60):02d}"


def t_span(v):
    return max(0.0, float(v or 0.0))


def summary_line(found):
    """보정 결과 한 줄 — 화면·기록용"""
    n = len([f for f in found or [] if f.get("얼굴보정")])
    if not n:
        return "아나운서 얼굴 경계: 옮긴 구간 없음"
    return f"아나운서 얼굴 경계: {n}개 구간의 시작·끝을 얼굴 화면에 맞춤"


def report_lines(engine=None):
    """화면 안내용 한 줄 (엔진 상태)"""
    st = engine or engine_state()
    return st.get("안내") or ""


# ------------------------------------------------- v2.0.3 진단·복합 판단용 신호
def best_row(rows, lo=None, hi=None):
    """훑은 결과에서 가장 높은 유사도 → (시각, 유사도) (없으면 (None, 0.0))

    lo·hi 를 주면 그 시각 범위 안만 봅니다(구간 시작·끝 무렵 진단용).
    """
    best = (None, 0.0)
    for t, _present, score in rows or []:
        try:
            t = float(t)
            score = float(score or 0.0)
        except (TypeError, ValueError):
            continue
        if lo is not None and t < float(lo):
            continue
        if hi is not None and t > float(hi):
            continue
        if score > best[1]:
            best = (round(t, 2), round(score, 3))
    return best


def pct(v):
    """0~1 → '29.4%'"""
    try:
        return f"{float(v) * 100:.1f}%"
    except (TypeError, ValueError):
        return "0.0%"


def diag_line(rows, threshold=SIM_MIN, companion=None):
    """진행 기록 한 줄 — "얼굴 최고 유사도 29.4% / 기준 30.0% (보조 28.0% 충족)"

    사용자가 **왜 얼굴이 안 잡혔는지** 바로 알 수 있게, 훑은 전체에서 가장 높았던
    유사도를 기준과 나란히 보여 줍니다.
    """
    t, best = best_row(rows)
    if not rows:
        return "얼굴 진단: 훑은 장면이 없습니다 (ffmpeg·영상 확인)"
    where = f" ({fmt(t)} 부근)" if t is not None else ""
    line = f"얼굴 최고 유사도 {pct(best)} / 기준 {pct(threshold)}"
    if companion is not None and float(companion) < float(threshold):
        if best >= float(companion):
            line += f" — 복합 판단 보조 기준 {pct(companion)} 충족"
        else:
            line += f" — 복합 판단 보조 기준 {pct(companion)}에도 못 미침"
    return line + where


def face_signal(rows, a, b, threshold=SIM_MIN, companion=None, span=25.0):
    """구간 [a, b] → 얼굴 신호 (복합 판단용)

    돌려주는 값: {'값','글자','맞음','있음','최고','최고시각','시작최고','끝최고'}
      · 시작 무렵(앞 span 초)·끝 무렵(뒤 span 초)에 등록한 얼굴이 나오면 그 구간은
        앵커가 소개하고 마무리하는 자리일 가능성이 큽니다.
    """
    low = float(threshold)
    # 보조 기준을 주지 않으면 기준 그대로(단독 사용), 주면 그 값까지 받아 줍니다(복합 판단)
    comp = float(companion) if companion is not None else low
    start_t, start_s = best_row(rows, lo=float(a) - 2.0, hi=float(a) + float(span))
    end_t, end_s = best_row(rows, lo=float(b) - float(span), hi=float(b) + 2.0)
    _t, best = best_row(rows, lo=float(a), hi=float(b))
    value = min(1.0, best / max(1e-6, low))
    ok = best >= comp
    text = f"최고 {pct(best)}/기준 {pct(low)}"
    if comp < low:
        text += f"(보조 {pct(comp)}{'✓' if ok else '✗'})"
    return {"값": round(value, 3), "글자": text, "맞음": bool(ok),
            "있음": bool(rows), "최고": best, "최고시각": _t,
            "시작최고": start_s, "시작시각": start_t,
            "끝최고": end_s, "끝시각": end_t, "기준": low, "보조": comp}


def report_diag(rows, threshold=SIM_MIN, companion=None, min_len=FACE_MIN_LEN):
    """얼굴만으로 찾았을 때의 진단 묶음 — 화면·기록에 그대로 남깁니다 (v2.0.3)"""
    t, best = best_row(rows)
    runs = face_clusters(rows)
    return {"줄": diag_line(rows, threshold, companion), "최고": best, "최고시각": t,
            "나온횟수": len(runs), "기준": float(threshold),
            "보조": float(companion) if companion is not None else None,
            "충족": bool(rows) and best >= float(companion if companion is not None
                                                 else threshold),
            "최소길이": float(min_len)}


# ------------------------------------------- 파란 배경 단신 화면 판별 (v2.0.3)
def classify_runs(ffmpeg, video, runs, blue_min=None, min_share=None, total=None,
                  samples_sec=6.0, progress=None, should_stop=None, studio_rows=None):
    """얼굴이 나온 구간마다 **리포트 화면인지 파란 배경 단신인지** 표시 (v2.0.3)

    실제 뉴스 화면에서 확인한 규칙
        · 아나운서 얼굴 + 회색·사진 리포트 그래픽 배경 → **리포트 시작** (자름)
        · 아나운서 얼굴 + 선명한 파란 세계지도 배경     → **단신** (자르지 않고, 직전 리포트의 끝)
    구간마다 앞부분 몇 장을 보고 파란 배경 비율의 평균으로 판단합니다.
    v2.3.0 — `studio_rows`(2fps 화면 rows)를 주면 프레임을 다시 뽑지 않고 그 안의
             파란 배경 비율·스튜디오 점수를 그대로 씁니다.
    """
    import studio_detect as sd
    blue_min = float(sd.BLUE_BG_MIN if blue_min is None else blue_min)
    share = float(sd.MIN_SHARE if min_share is None else min_share)
    lines = []
    for r in runs or []:
        if should_stop and should_stop():
            break
        try:
            a, b = float(r.get("시작")), float(r.get("끝"))
        except (TypeError, ValueError):
            continue
        lo = a + 0.4
        hi = min(b - 0.1, a + float(samples_sec))
        if total:
            hi = min(float(total), hi)
        ratios, scores = [], []
        if studio_rows is not None:
            for tt, sr in studio_rows or []:
                try:
                    ttv = float(tt)
                except (TypeError, ValueError):
                    continue
                if lo - 1e-6 <= ttv <= hi + 1e-6:
                    try:
                        ratios.append(float((sr or {}).get("비율") or 0.0))
                        scores.append(float((sr or {}).get("score") or 0.0))
                    except (TypeError, ValueError):
                        pass
        if not ratios and studio_rows is None:
            try:
                frames = sd.grab_frames(ffmpeg, video, lo, max(lo + 0.8, hi), fps=0.5)
            except Exception:
                frames = []
            for _t, rgb in frames:
                try:
                    ratios.append(float(sd.blue_anchor_bg_score(rgb)["비율"]))
                    scores.append(float(sd.analyze_frame(rgb, None, min_share=share)["score"]))
                except Exception:
                    continue
        ratio = (sum(ratios) / len(ratios)) if ratios else 0.0
        score = (sum(scores) / len(scores)) if scores else 0.0
        r["파랑"] = round(ratio, 3)
        r["단신"] = bool(ratio >= blue_min)
        r["스튜디오점수"] = round(score, 3)
        r["화면"] = "단신(파란 배경)" if r["단신"] else "리포트(그래픽 배경)"
        line = (f"  · {fmt(a)} 얼굴 화면: 파란 배경 {ratio * 100:.0f}% → {r['화면']}"
                + (" — 자르지 않고 직전 리포트 끝으로 씁니다" if r["단신"] else ""))
        lines.append(line)
        if progress:
            progress(line)
    return runs, lines


def blue_diag(runs):
    """파란 배경 단신 판정 요약 한 줄"""
    rows = list(runs or [])
    n_dan = len([r for r in rows if r.get("단신")])
    n_rep = len(rows) - n_dan
    if not rows:
        return "파란 배경 단신: 확인한 얼굴 화면이 없습니다"
    vals = [float(r.get("파랑") or 0.0) for r in rows]
    return (f"파란 배경 단신: 얼굴 화면 {len(rows)}곳 중 리포트 {n_rep} · 단신 {n_dan} "
            f"(파란 배경 {min(vals) * 100:.0f}~{max(vals) * 100:.0f}%)")
