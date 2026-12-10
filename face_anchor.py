# -*- coding: utf-8 -*-
"""아나운서(앵커) 얼굴 앵커 — 등록한 얼굴로 기사 구간의 시작·끝을 화면에 맞춥니다 (v1.5.7)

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
  · 얼굴 찾기   : OpenCV `cv2.FaceDetectorYN` (YuNet, ONNX 약 0.2MB)
  · 얼굴 특징   : OpenCV `cv2.FaceRecognizerSF` (SFace, ONNX 약 37MB)
  · 두 모델은 처음 쓸 때 한 번만 내려받아 `face_models/` 에 둡니다(프로그램 폴더 · 배포 파일에는 없음).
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
# v2.0.3 — 복합 판단(중복 체크)의 보조 기준. 실방송 원거리·조명 차이에서는 같은 사람도
#   0.28~0.33 이 나오는 일이 많아, 36.3% 하나만 보면 '0건' 이 됩니다. 복합 판단을 켜면
#   다른 신호(기사·스튜디오·끝 멘트)와 함께 볼 때만 이 값까지 받아 줍니다.
SIM_MIN_COMPANION = 0.28
SIM_SUGGEST = 30.0              # 새 설정의 권장 기본값 (예전 저장값 36.3 은 그대로 존중)
DETECT_SCORE = 0.6               # 얼굴 검출 신뢰도 하한
SCAN_FPS = 2.0                   # 초당 몇 장을 볼지 (2 = 0.5초 간격)
START_WINDOW = 12.0             # 시작을 되짚어 볼 최대 거리(초)
END_WINDOW = 25.0               # 끝 뒤로 다시 나오는 얼굴을 볼 최대 거리(초)
EPS = 0.06                      # '바로 직전' — 얼굴이 나오는 순간에서 이만큼 앞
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


def engine_state(base=None):
    """얼굴 인식을 지금 쓸 수 있는지 → dict (화면 안내용, v2.0.2 세부 상태 포함)

    돌려주는 값
      {'cv2','모델','등록','준비','안내'}                  — 예전 그대로(호환)
      {'cv2_ok','yunet_ok','sface_ok','yunet_size','sface_size',
       '줄','항목','문제','모델폴더','수동'}               — v2.0.2 화면 표시용
    """
    try:
        migrate_legacy_models(base)
    except Exception:
        pass
    cv = has_cv2()
    ys = model_state("yunet", base)
    ss = model_state("sface", base)
    md = bool(ys["있음"] and ss["있음"])
    n = count(base)
    items = [{"이름": "OpenCV", "있음": cv,
              "글자": ("✓" if cv else "✗ 미설치"),
              "설명": "" if cv else "[얼굴 인식 준비]로 자동 설치"},
             {"이름": "YuNet", "있음": bool(ys["있음"]),
              "글자": ("✓ " + ys["크기글자"]) if ys["있음"] else "✗ 없음",
              "설명": "얼굴 탐지"},
             {"이름": "SFace", "있음": bool(ss["있음"]),
              "글자": ("✓ " + ss["크기글자"]) if ss["있음"] else "✗ 없음",
              "설명": "얼굴 인식"}]
    줄 = ("엔진 상태: OpenCV " + ("✓" if cv else "✗") +
          " · 얼굴탐지(YuNet) " + (("✓ " + ys["크기글자"]) if ys["있음"] else "✗") +
          " · 얼굴인식(SFace) " + (("✓ " + ss["크기글자"]) if ss["있음"] else "✗"))
    missing = [i["이름"] for i in items if not i["있음"]]
    manual = str(model_dir(base))
    if not cv:
        note = ("얼굴 인식을 쓰려면 OpenCV 가 필요합니다 — [얼굴 인식 준비]를 누르면 "
                "자동으로 설치합니다 (약 60MB, 한 번만).")
    elif not md:
        lack = " · ".join(k for k, ok in (("얼굴탐지(YuNet)", ys["있음"]),
                                          ("얼굴인식(SFace)", ss["있음"])) if not ok)
        note = (f"얼굴 모델({lack}, 약 38MB)을 아직 받지 않았습니다 — [얼굴 인식 준비]를 "
                f"누르면 한 번만 내려받습니다. 사내망에서 github.com/opencv/opencv_zoo 가 "
                f"막히면 아래 폴더에 직접 넣어도 됩니다: {manual}")
    elif n <= 0:
        note = "등록한 아나운서 얼굴이 없습니다 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요."
    else:
        note = (f"등록한 얼굴 {n}장으로 '얼굴이 나오면 시작 · 다시 나오면 끝 직전'을 "
                "맞춥니다.")
    return {"cv2": cv, "모델": md, "등록": n, "준비": bool(cv and md and n > 0),
            "안내": note,
            "cv2_ok": cv, "yunet_ok": bool(ys["있음"]), "sface_ok": bool(ss["있음"]),
            "yunet_size": ys["크기"], "sface_size": ss["크기"],
            "yunet_path": ys["경로"], "sface_path": ss["경로"],
            "줄": 줄, "항목": items, "문제": missing,
            "모델폴더": manual, "수동": manual}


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
def make_detector(base=None, size=None, score=DETECT_SCORE):
    """프레임(rgb) → [(x, y, w, h, cv2얼굴행|None)] 를 돌려주는 함수"""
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


def make_embedder(base=None):
    """(프레임(rgb), 얼굴) → 512차원 특징 벡터 (SFace)"""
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


def photo_embedding(path, detector=None, embedder=None, base=None):
    """사진 한 장 → (가장 큰 얼굴의 특징 벡터, 얼굴 수) — 얼굴이 없으면 (None, 0)"""
    det = detector or make_detector(base)
    emb = embedder or make_embedder(base)
    img = _photo_rgb(path)
    faces = det(img) or []
    faces = _usable_faces(faces, img.shape)          # 수어 통역사 얼굴 제외 (v2.0.3)
    if not faces:
        return None, 0
    faces = sorted(faces, key=lambda f: float(f[2]) * float(f[3]), reverse=True)
    return emb(img, faces[0]), len(faces)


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
        emb = it.get("특징") or []
        if not emb:
            continue
        out.append({"이름": str(it.get("이름") or ""), "파일": str(it.get("파일") or ""),
                    "추가": str(it.get("추가") or ""), "특징": [float(v) for v in emb]})
    return out


def save_registry(items, base=None):
    face_dir(base).mkdir(parents=True, exist_ok=True)
    data = {"version": "2.0.0", "items": list(items or [])}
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


def register(paths, base=None, detector=None, embedder=None, log=None):
    """아나운서 얼굴 사진 등록 — 사진을 앱 폴더로 복사하고 특징을 뽑아 둡니다

    돌려주는 값: (추가된 목록, 실패 목록) — 실패 목록은 [(경로, 이유)]
    """
    items = load_registry(base)
    fdir = face_dir(base)
    fdir.mkdir(parents=True, exist_ok=True)
    added, failed = [], []
    used = {Path(it["파일"]).name for it in items if it.get("파일")}
    try:
        detector = detector or make_detector(base)
        embedder = embedder or make_embedder(base)
    except Exception as e:
        why = f"얼굴 인식 엔진을 준비하지 못했습니다 — {e}"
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
        try:
            emb, nf = photo_embedding(p, detector=detector, embedder=embedder, base=base)
        except Exception as e:
            failed.append((str(src), f"사진을 읽지 못했습니다: {e}"))
            continue
        if emb is None:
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
                "특징": [round(float(v), 6) for v in emb]}
        items.append(item)
        used.add(name)
        added.append(item)
        if log:
            log(f"  · 아나운서 얼굴 등록: {name} (얼굴 {nf}개 중 가장 큰 얼굴)")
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


def reference_embeddings(base=None):
    """등록된 얼굴들의 특징 벡터 목록 (비교 기준)"""
    return [it["특징"] for it in load_registry(base) if it.get("특징")]


# ---------------------------------------------------------------- 프레임 훑기
def scan_frames(frames, refs=None, detector=None, embedder=None, threshold=SIM_MIN,
                base=None, progress=None, should_stop=None, companion=None):
    """[(시각, rgb)] → [(시각, 아나운서인가, 가장 높은 유사도)]

    · frames 는 studio_detect.grab_frames 가 돌려주는 모양과 같습니다.
    · detector/embedder/refs 를 직접 주면 cv2·등록 없이도 돌 수 있습니다(검사용).
    · v2.0.3 — `companion`(보조 기준)을 주면 그 값 이상도 '있음'으로 표시해,
      복합 판단이 다른 신호와 함께 볼 수 있게 합니다(진행 기록에는 최고 유사도를 남김).
    """
    refs = list(refs if refs is not None else reference_embeddings(base))
    if not refs:
        return []
    det = detector or make_detector(base)
    emb = embedder or make_embedder(base)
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


def scan(ffmpeg, video, t0, t1, fps=SCAN_FPS, base=None, detector=None, embedder=None,
         refs=None, threshold=SIM_MIN, progress=None, should_stop=None, companion=None):
    """영상의 [t0, t1] 을 훑어 등록한 얼굴이 나오는지 → scan_frames 결과"""
    import studio_detect as sd
    frames = sd.grab_frames(ffmpeg, video, max(0.0, float(t0)), float(t1), fps=fps)
    return scan_frames(frames, refs=refs, detector=detector, embedder=embedder,
                       threshold=threshold, base=base, progress=progress,
                       should_stop=should_stop, companion=companion)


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
        new_a = max(0.0, new_a, prev_end)
        # ── 끝: 다시 나오는 얼굴 '바로 직전'
        r = _pick_reappear(runs_list, new_a, b, min_len, end_window)
        if r is not None:
            new_b = float(r["시작"]) - float(eps)
        if nxt is not None:
            new_b = min(new_b, nxt - 0.2)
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


def apply_face_anchor(found, ffmpeg, video, total=None, min_len=80.0,
                      start_window=START_WINDOW, end_window=END_WINDOW,
                      threshold=SIM_MIN, fps=SCAN_FPS, base=None, detector=None,
                      embedder=None, refs=None, progress=None, should_stop=None):
    """영상을 훑어 등록한 아나운서 얼굴로 모든 구간의 시작·끝을 맞춥니다 (v1.5.7)

    돌려주는 값: (found, [설명 줄]) — 등록 얼굴·엔진이 없으면 그대로 돌려줍니다.
    """
    lines = []
    refs = list(refs if refs is not None else reference_embeddings(base))
    if not refs or not found or not ffmpeg:
        return found, lines
    rows = []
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
        if progress:
            progress(f"구간 {f.get('no')}: 아나운서 얼굴을 확인합니다 "
                     f"({fmt(t_span(hi - lo))} 대역)")
        try:
            rows += scan(ffmpeg, video, lo, hi, fps=fps, base=base, detector=detector,
                         embedder=embedder, refs=refs, threshold=threshold,
                         progress=progress, should_stop=should_stop)
        except Exception as e:
            lines.append(f"  · 구간 {f.get('no')}: 얼굴 확인을 건너뜁니다 ({e})")
    if not rows:
        return found, lines
    rows.sort(key=lambda r: r[0])
    found, more = face_bounds(found, rows, min_len=min_len, start_window=start_window,
                              end_window=end_window, base=base)
    return found, lines + more


# ---------------------------------------------------- v2.0.0 얼굴만으로 리포트 찾기
def face_clusters(rows, min_run=MIN_RUN):
    """[(시각, 있음, 유사도)] → 등록한 얼굴이 나온 구간만 [{시작, 끝, 최고}]"""
    return [r for r in face_runs(rows, min_run=min_run) if r.get("있음")]


def build_reports(runs, total=None, min_len=FACE_MIN_LEN, max_len=FACE_MAX_LEN,
                  eps=EPS, limit=FACE_MAX_REPORTS):
    """얼굴 구간 → 리포트 구간 (기사 없이 얼굴만으로)

    F_i 시작 → (현장 화면) → F_(i+1) 시작 0.06초 전  =  리포트 하나.
    돌려주는 값: (리포트 목록, 뺀 구간 목록)
        리포트 : {'no','start','end','길이','얼굴시작','다음얼굴','상한'}
        뺀 구간: {'start','end','길이','이유'} — 최소 길이에 못 미친 인사·단신

    v2.0.3 — `단신`으로 표시된 구간(파란 배경 단신 화면)은 **자르지 않고**,
    바로 앞 리포트의 끝으로 삼습니다(직전 리포트 끝 = 단신 시작 직전).
    """
    faces = list(runs or [])
    if total:
        end_all = float(total)
    else:
        end_all = max([float(r.get("끝") or 0.0) for r in faces] or [0.0])
    out, skipped = [], []
    for i, r in enumerate(faces):
        a = float(r.get("시작") or 0.0)
        if i + 1 < len(faces):
            b = float(faces[i + 1].get("시작") or 0.0) - float(eps)
        else:
            b = end_all
        if b <= a:
            continue
        length = b - a
        if r.get("단신"):
            skipped.append({"start": round(a, 2), "end": round(b, 2),
                            "길이": round(length, 2),
                            "이유": "파란 배경 단신 화면 — 자르지 않음(직전 리포트 끝 경계)",
                            "단신": True})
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


def _first_face_time(rows):
    """훑은 결과에서 얼굴이 처음 잡힌 시각 (없으면 None)"""
    for t, present, _s in rows or []:
        if present:
            return float(t)
    return None


def refine_reports(ffmpeg, video, reports, total=None, fps=REFINE_FPS, span=REFINE_SPAN,
                   base=None, detector=None, embedder=None, refs=None, threshold=SIM_MIN,
                   eps=EPS, progress=None, should_stop=None):
    """경계를 0.2초 간격으로 다시 훑어 다듬습니다 → (reports, [설명 줄])

    · 시작: 앞뒤 1.5초를 0.2초 간격으로 보고 **얼굴이 처음 잡히는 순간**
    · 끝  : 다시 나오는 얼굴이 처음 잡히는 순간에서 0.06초 앞
    cv2·등록 얼굴이 없으면 손대지 않고 그대로 돌려줍니다(안전).
    """
    lines = []
    refs = list(refs if refs is not None else reference_embeddings(base))
    if not refs or not ffmpeg or not reports:
        return reports, lines
    out = [dict(r) for r in reports]
    for r in out:
        if should_stop and should_stop():
            break
        for key in ("start", "end"):
            t = float(r.get(key) or 0.0)
            lo = max(0.0, t - float(span))
            hi = t + float(span)
            if total:
                hi = min(float(total), hi)
            if hi <= lo:
                continue
            try:
                rows = scan(ffmpeg, video, lo, hi, fps=fps, base=base, detector=detector,
                            embedder=embedder, refs=refs, threshold=threshold,
                            progress=None, should_stop=should_stop)
            except Exception:
                continue
            hit = _first_face_time(rows)
            if hit is None:
                continue
            new = hit if key == "start" else hit - float(eps)
            new = max(0.0, round(new, 2))
            if total:
                new = min(float(total), new)
            if abs(new - t) >= 0.05:
                lines.append(f"  · 리포트 {r.get('no')}: {('시작' if key == 'start' else '끝')} "
                             f"{t:.2f} → {new:.2f}초(0.2초 정밀 확인)")
                r[key] = new
        r["길이"] = round(float(r["end"]) - float(r["start"]), 2)
    # 겹치지 않게 — 앞 리포트 끝은 다음 리포트 시작보다 앞서야 합니다
    for i, r in enumerate(out[:-1]):
        nxt = float(out[i + 1].get("start") or 0.0)
        if float(r["end"]) > nxt - 0.05:
            r["end"] = round(max(float(r["start"]) + 1.0, nxt - float(eps)), 2)
            r["길이"] = round(float(r["end"]) - float(r["start"]), 2)
            lines.append(f"  · 리포트 {r.get('no')}: 다음 리포트와 겹쳐 끝을 {r['end']:.2f}초로 당김")
    return out, lines


def face_only_find(ffmpeg, video, total=None, t0=0.0, min_len=FACE_MIN_LEN,
                   max_len=FACE_MAX_LEN, fps=SCAN_FPS, base=None, detector=None,
                   embedder=None, refs=None, threshold=SIM_MIN, limit=FACE_MAX_REPORTS,
                   refine=True, progress=None, should_stop=None, companion=None,
                   classify=True, blue_min=None, min_share=None):
    """기사 없이 **얼굴만으로** 리포트 구간을 찾습니다 (v2.0.0)

    v2.0.3 — `classify`(파란 배경 단신 제외/직전 자르기)를 켜면, 얼굴이 나온 구간마다
    파란 배경인지 보고 **단신 화면은 자르지 않고 직전 리포트의 끝**으로 씁니다.

    돌려주는 값: (리포트 목록, 뺀 구간 목록, 안내 문구) — 안내가 있으면 찾지 못한 것입니다.
    """
    refs = list(refs if refs is not None else reference_embeddings(base))
    if not refs:
        return [], [], "등록한 아나운서 얼굴이 없습니다 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요."
    if not ffmpeg:
        return [], [], "ffmpeg 가 없어 영상을 훑을 수 없습니다."
    if not total or float(total) <= 0:
        return [], [], "영상 길이를 확인하지 못했습니다 — 다른 파일로 해보거나 [▶]로 재생해 보세요."
    start_at = max(0.0, float(t0 or 0.0))
    if start_at >= float(total):
        start_at = 0.0
    low = float(threshold)
    comp = float(companion) if companion is not None else low
    if progress:
        progress(f"아나운서 얼굴만으로 리포트를 찾습니다 — {fmt(start_at)}부터 "
                 f"{fmt(total)}까지 (초당 {float(fps):g}장 · 기준 {pct(low)}"
                 + (f" · 보조 {pct(comp)}" if comp < low else "") + ")")
    rows = scan(ffmpeg, video, start_at, float(total), fps=fps, base=base,
                detector=detector, embedder=embedder, refs=refs, threshold=threshold,
                progress=progress, should_stop=should_stop, companion=companion)
    if not rows:
        return [], [], "영상을 훑지 못했습니다 — 영상 파일과 ffmpeg 를 확인해 주세요."
    if progress:
        progress(diag_line(rows, low, companion))     # v2.0.3 — 최고 유사도/기준을 그대로
    runs = face_clusters(rows)
    if classify and runs:
        runs, _lines = classify_runs(ffmpeg, video, runs, blue_min=blue_min,
                                     min_share=min_share, total=total,
                                     progress=progress, should_stop=should_stop)
        if progress:
            progress(blue_diag(runs))
    if progress:
        progress(f"등록한 얼굴이 {len(runs)}번 나왔습니다 — 리포트 구간을 만드는 중")
    reports, skipped = build_reports(runs, total=total, min_len=min_len, max_len=max_len,
                                     limit=limit)
    if refine and reports and not (should_stop and should_stop()):
        reports, lines = refine_reports(ffmpeg, video, reports, total=total, base=base,
                                        detector=detector, embedder=embedder, refs=refs,
                                        threshold=threshold, progress=progress,
                                        should_stop=should_stop)
        if progress:
            for line in lines:
                progress(line)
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
                  samples_sec=6.0, progress=None, should_stop=None):
    """얼굴이 나온 구간마다 **리포트 화면인지 파란 배경 단신인지** 표시 (v2.0.3)

    실제 뉴스 화면에서 확인한 규칙
        · 아나운서 얼굴 + 회색·사진 리포트 그래픽 배경 → **리포트 시작** (자름)
        · 아나운서 얼굴 + 선명한 파란 세계지도 배경     → **단신** (자르지 않고, 직전 리포트의 끝)
    구간마다 앞부분 몇 장을 보고 파란 배경 비율의 평균으로 판단합니다.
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
