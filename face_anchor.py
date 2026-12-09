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
  · 두 모델은 처음 쓸 때 한 번만 내려받아 `얼굴모델/` 에 둡니다(프로그램 폴더 · 배포 파일에는 없음).
  · cv2 가 없거나 등록한 얼굴이 없으면 **아무것도 하지 않고** v1.5.6 스튜디오 감지 결과를
    그대로 씁니다(안전한 폴백).

개인 정보
  · 등록한 사진은 프로그램 폴더의 `아나운서_얼굴/` 에만 복사해 두고, GitHub·설치 파일·zip
    에는 절대 넣지 않습니다(.gitignore · build_check.py 가 막습니다).

검사(tests_v157.py)는 cv2 없이도 돌도록 탐지기·특징 추출기를 **인자로 바꿔 끼울 수 있게**
만들었습니다(scan_frames(detector=..., embedder=..., refs=...)).
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

FACE_DIR_NAME = "아나운서_얼굴"
MODEL_DIR_NAME = "얼굴모델"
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
DETECT_SCORE = 0.6               # 얼굴 검출 신뢰도 하한
SCAN_FPS = 2.0                   # 초당 몇 장을 볼지 (2 = 0.5초 간격)
START_WINDOW = 12.0             # 시작을 되짚어 볼 최대 거리(초)
END_WINDOW = 25.0               # 끝 뒤로 다시 나오는 얼굴을 볼 최대 거리(초)
EPS = 0.06                      # '바로 직전' — 얼굴이 나오는 순간에서 이만큼 앞
MIN_RUN = 1                     # 이만큼 연속으로 잡혀야 '얼굴이 나온 것'으로 봄
PHOTO_MAX = 720                 # 등록 사진을 이 크기로 줄여서 분석(빠르게)
FACE_KEEP = 40                  # 등록 사진 최대 장수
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


def model_dir(base=None):
    return base_dir(base) / MODEL_DIR_NAME


def model_path(kind, base=None):
    """모델 파일 경로 — 준 폴더 → 프로그램 폴더 → 소스 폴더 순서로 있는 것을 씁니다"""
    name = MODEL_FILES[kind][0]
    cands = [model_dir(base) / name, model_dir() / name,
             Path(__file__).resolve().parent / MODEL_DIR_NAME / name]
    for c in cands:
        try:
            if c.is_file() and c.stat().st_size > 1000:
                return c
        except OSError:
            continue
    return cands[0]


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
    return all(model_path(k, base).is_file() for k in MODEL_FILES)


def engine_state(base=None):
    """얼굴 인식을 지금 쓸 수 있는지 → dict (화면 안내용)

    돌려주는 값: {'cv2':bool,'모델':bool,'등록':int,'준비':bool,'안내':str}
    """
    cv = has_cv2()
    md = models_ready(base)
    n = count(base)
    if not cv:
        note = ("얼굴 인식을 쓰려면 OpenCV 가 필요합니다 — [얼굴 인식 준비]를 누르면 "
                "자동으로 설치합니다 (약 60MB, 한 번만).")
    elif not md:
        note = ("얼굴 모델(약 38MB)을 아직 받지 않았습니다 — [얼굴 인식 준비]를 누르면 "
                "한 번만 내려받습니다.")
    elif n <= 0:
        note = "등록한 아나운서 얼굴이 없습니다 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요."
    else:
        note = (f"등록한 얼굴 {n}장으로 '얼굴이 나오면 시작 · 다시 나오면 끝 직전'을 "
                "맞춥니다.")
    return {"cv2": cv, "모델": md, "등록": n, "준비": bool(cv and md and n > 0), "안내": note}


def download_models(progress=None, should_stop=None, base=None, timeout=60):
    """YuNet·SFace 모델을 한 번 받아 둡니다 → 받은 파일 목록 (이미 있으면 건너뜀)"""
    import urllib.request
    model_dir(base).mkdir(parents=True, exist_ok=True)
    got = []
    for kind, (name, url) in MODEL_FILES.items():
        dest = model_dir(base) / name
        if dest.is_file() and dest.stat().st_size > 1000:
            got.append(dest)
            continue
        if progress:
            progress(f"얼굴 모델 내려받는 중: {name}")
        tmp = dest.with_suffix(dest.suffix + ".받는중")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:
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
                        progress(f"얼굴 모델 {int(done * 100 / total)}% "
                                 f"({done / 1048576:.1f}/{total / 1048576:.1f}MB)")
            tmp.replace(dest)
            got.append(dest)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
    if not models_ready(base):
        raise RuntimeError("얼굴 모델을 받지 못했습니다 — 인터넷 연결을 확인해 주세요.")
    return got


# ---------------------------------------------------------------- 탐지·특징 (cv2)
def make_detector(base=None, size=None, score=DETECT_SCORE):
    """프레임(rgb) → [(x, y, w, h, cv2얼굴행|None)] 를 돌려주는 함수"""
    import cv2
    import numpy as np

    det = cv2.FaceDetectorYN.create(str(model_path("yunet", base)), "", (320, 180),
                                    float(score), 0.3, 5000)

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

    rec = cv2.FaceRecognizerSF.create(str(model_path("sface", base)), "")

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


def _photo_rgb(path, max_side=PHOTO_MAX):
    """사진 파일 → 분석용 RGB 배열 (긴 쪽 max_side 로 축소)"""
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGB")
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
    detector = detector or make_detector(base)
    embedder = embedder or make_embedder(base)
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
            failed.append((str(src), "사진에서 얼굴을 찾지 못했습니다"))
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
                base=None, progress=None, should_stop=None):
    """[(시각, rgb)] → [(시각, 아나운서인가, 가장 높은 유사도)]

    · frames 는 studio_detect.grab_frames 가 돌려주는 모양과 같습니다.
    · detector/embedder/refs 를 직접 주면 cv2·등록 없이도 돌 수 있습니다(검사용).
    """
    refs = list(refs if refs is not None else reference_embeddings(base))
    if not refs:
        return []
    det = detector or make_detector(base)
    emb = embedder or make_embedder(base)
    out = []
    for t, rgb in frames:
        if should_stop and should_stop():
            break
        best = 0.0
        try:
            faces = det(rgb) or []
        except Exception:
            faces = []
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
        out.append((round(float(t), 3), bool(best >= float(threshold)), round(best, 3)))
        if progress and len(out) % 20 == 0:
            progress(f"아나운서 얼굴 확인 중… {len(out)}장")
    return out


def scan(ffmpeg, video, t0, t1, fps=SCAN_FPS, base=None, detector=None, embedder=None,
         refs=None, threshold=SIM_MIN, progress=None, should_stop=None):
    """영상의 [t0, t1] 을 훑어 등록한 얼굴이 나오는지 → scan_frames 결과"""
    import studio_detect as sd
    frames = sd.grab_frames(ffmpeg, video, max(0.0, float(t0)), float(t1), fps=fps)
    return scan_frames(frames, refs=refs, detector=detector, embedder=embedder,
                       threshold=threshold, base=base, progress=progress,
                       should_stop=should_stop)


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
                   refine=True, progress=None, should_stop=None):
    """기사 없이 **얼굴만으로** 리포트 구간을 찾습니다 (v2.0.0)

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
    if progress:
        progress(f"아나운서 얼굴만으로 리포트를 찾습니다 — {fmt(start_at)}부터 "
                 f"{fmt(total)}까지 (초당 {float(fps):g}장)")
    rows = scan(ffmpeg, video, start_at, float(total), fps=fps, base=base,
                detector=detector, embedder=embedder, refs=refs, threshold=threshold,
                progress=progress, should_stop=should_stop)
    if not rows:
        return [], [], "영상을 훑지 못했습니다 — 영상 파일과 ffmpeg 를 확인해 주세요."
    runs = face_clusters(rows)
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
