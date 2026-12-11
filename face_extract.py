# -*- coding: utf-8 -*-
"""영상에서 얼굴·끝 화면 뽑기 — 쇼츠 메이커 v2.1.5

무엇을 하나
  · **[🎞 영상에서 얼굴 뽑기]** — 지금 연 영상(또는 고른 영상)을 빠르게 훑어,
    스튜디오에서 자주 나오는 **큰 얼굴**을 최대 8장의 대표 사진으로 뽑아 보여 줍니다.
    우측 하단 수어 통역사 자리는 가려서(검게) 아나운서 얼굴만 남깁니다.
  · **[🎞 영상에서 끝 화면 뽑기]** — 영상 후반부(마지막 2분)와 장면 전환 직후에서
    로고·엔딩 화면 후보를 6~8장 뽑아 보여 줍니다.
  고른 사진은 기존 저장소에 그대로 등록됩니다 — 얼굴은 `아나운서_얼굴/`(face_anchor),
  끝 화면은 `끝화면/`(end_screen)이라 다음 실행에도 계속 씁니다.

어떻게
  · 훑기는 ffmpeg 한 번 — 원하는 구간을 초당 몇 장으로 줄여(가로 640) RGB 로 받습니다.
  · 얼굴은 `face_anchor.make_detector`/`make_embedder`(YuNet+SFace 또는 InsightFace)로
    찾고, 같은 사람끼리 묶어(코사인 유사도) 인물별 대표 컷만 남깁니다.
  · 수어 통역사 자리(우측 하단)에 걸친 얼굴은 뺍니다 — 아나운서가 아니라 통역사입니다.

검사는 탐지기·특징기·프레임 공급을 갈아 끼워 화면·모델 없이 돌립니다.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

NOWIN = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

# 수어 통역사 자리 — 화면 오른쪽 아래 (왼쪽·위·오른쪽·아래 비율)
MASK_BOX = (0.62, 0.30, 1.0, 1.0)
MASK_SHARE = 0.25          # 얼굴 상자가 이 비율 넘게 가려진 자리에 있으면 뺌
MIN_FACE_SHARE = 0.012     # 화면에서 이 비율보다 작은 얼굴은 뺌 (작은 얼굴=통역사·배경)
MAX_FACES = 240            # 한 번에 볼 얼굴 수 상한
SAME_PERSON = 0.45         # 같은 사람으로 묶는 코사인 유사도
SAMPLE_WIDTH = 640         # 훑을 때 프레임 가로 크기
END_TAIL = 120.0           # 끝 화면 후보 — 영상 마지막 2분
END_AFTER_CUT = 0.6        # 장면 전환 뒤 이만큼 지난 프레임


# ---------------------------------------------------------------- 수어 자리 가리기
def mask_rect(size, box=MASK_BOX):
    """화면 크기 (w, h) · 비율 상자 → 픽셀 (x0, y0, x1, y1)"""
    try:
        w, h = int(size[0]), int(size[1])
    except (TypeError, ValueError):
        w, h = 0, 0
    if w <= 0 or h <= 0:
        return 0, 0, 0, 0
    l, t, r, b = [float(v) for v in (box or MASK_BOX)]
    x0 = max(0, min(w, int(round(w * l))))
    y0 = max(0, min(h, int(round(h * t))))
    x1 = max(x0, min(w, int(round(w * r))))
    y1 = max(y0, min(h, int(round(h * b))))
    return x0, y0, x1, y1


def mask_frame(rgb, box=MASK_BOX):
    """프레임에서 수어 자리를 검게 가린 **새 배열** (원본은 그대로)"""
    import numpy as np
    arr = np.array(rgb, copy=True)
    if arr.ndim != 3:
        return arr
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = mask_rect((w, h), box)
    if x1 > x0 and y1 > y0:
        arr[y0:y1, x0:x1] = 0
    return arr


def in_mask(x, y, w, h, size, box=MASK_BOX, share=MASK_SHARE):
    """얼굴 상자가 수어 자리와 이만큼(share) 겹치면 True → 아나운서가 아님"""
    W, H = int(size[0]), int(size[1])
    if w <= 0 or h <= 0 or W <= 0 or H <= 0:
        return False
    mx0, my0, mx1, my1 = mask_rect((W, H), box)
    ix0, iy0 = max(x, mx0), max(y, my0)
    ix1, iy1 = min(x + w, mx1), min(y + h, my1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    return ((ix1 - ix0) * (iy1 - iy0)) / float(w * h) >= float(share)


# ---------------------------------------------------------------- 훑기
def even_times(total, count, lo=0.0, hi=None):
    """[lo, hi] 안에서 같은 간격의 시각 count 개 (가운데 정렬 아님 · 앞에서부터)"""
    total = float(total or 0.0)
    hi = total if hi is None else min(float(hi), total)
    lo = max(0.0, float(lo))
    span = max(0.0, hi - lo)
    n = max(1, int(count or 1))
    if span <= 0:
        return [round(lo, 2)]
    step = span / float(n + 1)
    return [round(lo + step * (i + 1), 2) for i in range(n)]


def grab_samples(ffmpeg, video, t0, t1, count, width=SAMPLE_WIDTH, timeout=240):
    """[t0, t1] 을 count 장으로 줄여 [(시각, (h,w,3) uint8)] (한 번의 ffmpeg)"""
    import numpy as np
    t0 = max(0.0, float(t0))
    span = max(0.04, float(t1) - t0)
    n = max(1, int(count or 1))
    fps = max(0.02, n / span)
    vw, vh = _probe_size(ffmpeg, video)
    w = int(width)
    if vw > 0 and vh > 0:
        h = max(2, int(round(w * vh / float(vw) / 2.0)) * 2)
        scale = f"{w}:{h}"
    else:
        h = 0
        scale = f"{w}:-2"
    cmd = [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
           "-ss", f"{t0:.3f}", "-t", f"{span:.3f}", "-i", str(video),
           "-an", "-sn", "-vf", f"fps={fps:.6f},scale={scale}",
           "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, creationflags=NOWIN, timeout=timeout)
    except Exception:
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    raw = np.frombuffer(r.stdout, dtype=np.uint8)
    if raw.size == 0:
        return []
    if h <= 0:                    # 크기를 모를 때 — 전체 바이트를 장수로 나눠 추정
        per = raw.size // n
        px = per // 3
        h = max(2, int(px // w) // 2 * 2)
    per = int(w) * int(h) * 3
    out = []
    for i in range(min(n, raw.size // per)):
        img = raw[i * per:(i + 1) * per].reshape(int(h), int(w), 3)
        out.append((round(t0 + (i + 0.5) * span / n, 2), img))
    return out


def _probe_size(ffmpeg, video):
    """ffmpeg 옆의 ffprobe(또는 PATH) 로 원본 크기 — 모르면 (0, 0)"""
    try:
        import preview_player as pp
    except Exception:
        return 0, 0
    cands = []
    if ffmpeg:
        p = Path(str(ffmpeg))
        cands += [p.parent / ("ffprobe.exe" if p.suffix.lower() == ".exe" else "ffprobe")]
    import shutil
    got = shutil.which("ffprobe")
    if got:
        cands.append(Path(got))
    for c in cands:
        try:
            if Path(c).is_file():
                return pp.probe_size(str(c), video)
        except Exception:
            continue
    return 0, 0


# ---------------------------------------------------------------- 사진 저장
def _crop(img, box, margin=0.25):
    import numpy as np
    h, w = img.shape[:2]
    x, y, bw, bh = [float(v) for v in box]
    mx, my = bw * margin, bh * margin
    x0 = max(0, int(x - mx)); y0 = max(0, int(y - my))
    x1 = min(w, int(x + bw + mx)); y1 = min(h, int(y + bh + my))
    if x1 <= x0 or y1 <= y0:
        return None
    return np.ascontiguousarray(img[y0:y1, x0:x1])


def save_image(img, path):
    """numpy RGB → JPEG 파일 (cv2 → PIL 순서로 시도) → Path (실패하면 None)"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import cv2
        import numpy as np
        ok = cv2.imwrite(str(path), cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR),
                         [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        if ok:
            return path
    except Exception:
        pass
    try:
        from PIL import Image
        Image.fromarray(img).save(path, quality=92)
        return path
    except Exception:
        return None


def _cos(a, b):
    import numpy as np
    a = np.asarray(a, dtype="float32").ravel()
    b = np.asarray(b, dtype="float32").ravel()
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na <= 1e-6 or nb <= 1e-6:
        return 0.0
    return float(a.dot(b) / (na * nb))


def _similar(a, b, threshold=SAME_PERSON):
    """특징 벡터 → 같은 사람인가 (코사인 · 길이가 다르면 비교 불가 → False)"""
    import numpy as np
    a = np.asarray(a, dtype="float32").ravel()
    b = np.asarray(b, dtype="float32").ravel()
    if a.size != b.size or a.size == 0:
        return False
    return _cos(a, b) >= float(threshold)


def group_faces(items, threshold=SAME_PERSON):
    """[{특징, ...}] → [{인물, 항목들, 수, 점수}] — 같은 사람끼리 묶고 큰 얼굴 순서로

    점수 = 나온 횟수 × (얼굴 크기 평균 비율) — 자주·크게 나온 사람이 앞으로.
    """
    groups = []
    for it in items or []:
        vec = it.get("특징")
        placed = None
        for g in groups:
            if vec is not None and _similar(vec, g["기준"], threshold):
                placed = g
                break
        if placed is None:
            groups.append({"인물": len(groups) + 1, "기준": vec, "항목들": [it]})
            placed = groups[-1]
        else:
            placed["항목들"].append(it)
            if vec is not None and placed.get("기준") is None:
                placed["기준"] = vec
    for g in groups:
        areas = [float(i.get("면적비") or 0.0) for i in g["항목들"]]
        g["수"] = len(g["항목들"])
        g["면적"] = sum(areas) / max(1, len(areas))
        g["점수"] = round(g["수"] * g["면적"], 4)
        g["대표"] = max(g["항목들"], key=lambda i: float(i.get("면적비") or 0.0))
    groups.sort(key=lambda g: (-g["점수"], g["인물"]))
    return groups


# ---------------------------------------------------------------- 얼굴 뽑기
def face_candidates(ffmpeg, video, total=None, count=8, samples=90, base=None,
                    detector=None, embedder=None, grab=None, out_dir=None,
                    progress=None, should_stop=None, box=None,
                    min_share=MIN_FACE_SHARE, same_person=SAME_PERSON,
                    per_person=2, width=SAMPLE_WIDTH):
    """영상 → 아나운서 후보 얼굴 [{인물, 시간, 사진, 점수, 수, 박스, 면적비}]

    · 앞부분부터 고르게 `samples` 장을 봅니다(기본 90장).
    · 수어 자리(우측 하단)에 걸친 얼굴·작은 얼굴은 뺍니다.
    · 같은 사람끼리 묶어 인물별로 큰 컷부터 `per_person` 장씩 (전체 `count` 장까지).
    """
    import face_anchor as fa
    grab = grab or (lambda v, t0, t1, n: grab_samples(ffmpeg, v, t0, t1, n, width=width))
    total = float(total or 0.0)
    if total <= 0:
        raise RuntimeError("영상 길이를 확인하지 못했습니다 — 영상 파일을 다시 골라 주세요")
    if detector is None:
        detector = fa.make_detector(base)
    if embedder is None:
        try:
            embedder = fa.make_embedder(base)
        except Exception:
            embedder = None
    n = max(6, min(240, int(samples or 90)))
    if progress:
        progress(f"영상에서 얼굴을 찾는 중… ({n}장을 고르게 봅니다 · 수어 자리는 가림)")
    frames = grab(video, 0.0, total, n)
    if not frames:
        raise RuntimeError("영상을 읽지 못했습니다 — 다른 파일로 해보거나 ffmpeg 를 확인해 주세요")
    found = []
    for t, img in frames:
        if should_stop and should_stop():
            break
        h, w = img.shape[:2]
        try:
            faces = detector(img) or []
        except Exception:
            faces = []
        for face in faces[:MAX_FACES]:
            x, y, fw, fh = [float(v) for v in face[:4]]
            area_share = (fw * fh) / float(max(1, w * h))
            if area_share < float(min_share):
                continue
            if in_mask(x, y, fw, fh, (w, h), box or MASK_BOX):
                continue                       # 수어 통역사 자리
            vec = None
            if embedder is not None:
                try:
                    vec = embedder(img, face)
                except Exception:
                    vec = None
            found.append({"시간": float(t), "박스": [round(v, 1) for v in (x, y, fw, fh)],
                          "면적비": round(area_share, 5), "특징": vec, "그림": img})
    if not found:
        return []
    groups = group_faces(found, threshold=same_person)
    out_dir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="얼굴뽑기_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    picked = []
    for g in groups:
        items = sorted(g["항목들"], key=lambda i: -float(i.get("면적비") or 0.0))
        taken = []
        for it in items:
            if any(abs(float(it["시간"]) - t) < 2.0 for t in taken):
                continue
            taken.append(float(it["시간"]))
            if len(taken) >= max(1, int(per_person)):
                break
        for it in [i for i in items if float(i["시간"]) in taken]:
            if len(picked) >= int(count):
                break
            crop = _crop(it["그림"], it["박스"])
            path = None
            if crop is not None:
                path = save_image(crop, out_dir / f"얼굴_{g['인물']}_{int(round(it['시간']))}s.jpg")
            if not path:
                continue
            picked.append({"인물": g["인물"], "시간": round(float(it["시간"]), 2),
                           "사진": str(path), "점수": g["점수"], "수": g["수"],
                           "박스": it["박스"], "면적비": it["면적비"]})
        if len(picked) >= int(count):
            break
    picked.sort(key=lambda r: (r["인물"], -float(r["면적비"] or 0.0)))
    for i, r in enumerate(picked, 1):
        r["순번"] = i
    if progress:
        people = len({r["인물"] for r in picked})
        progress(f"얼굴 후보 {len(picked)}장 (인물 {people}명) — 아나운서 얼굴만 골라 등록하세요")
    return picked


# ---------------------------------------------------------------- 끝 화면 뽑기
def end_candidates(ffmpeg, video, total=None, count=8, tail=END_TAIL, base=None,
                   grab=None, cuts_fn=None, out_dir=None, progress=None,
                   width=SAMPLE_WIDTH):
    """영상 후반부 → 끝 화면(로고·엔딩) 후보 [{시간, 사진, 왜}]

    · 마지막 `tail`(기본 120초) 안에서 고르게 절반, 장면 전환 직후에서 절반을 봅니다.
    · 장면 전환은 TransNetV2(있으면) → OpenCV 순서로 찾습니다.
    """
    total = float(total or 0.0)
    if total <= 0:
        raise RuntimeError("영상 길이를 확인하지 못했습니다 — 영상 파일을 다시 골라 주세요")
    lo = max(0.0, total - max(10.0, float(tail)))
    if grab is None:
        def grab(v, t0, t1, n):
            return grab_samples(ffmpeg, v, t0, t1, n, width=width)
    n_even = max(2, int(count) // 2)
    times = [(t, "후반부 화면") for t in even_times(total, n_even, lo=lo, hi=total)]
    cut_times = []
    try:
        if cuts_fn is not None:
            cut_times = list(cuts_fn(lo, total) or [])
        else:
            import transnet as tn
            cut_times = tn.scene_cuts(
                ffmpeg, video, lo, total,
                fallback=lambda a, b: _opencv_cuts(ffmpeg, video, a, b))
    except Exception:
        cut_times = []
    for c in cut_times:
        t = min(total - 0.1, max(lo, float(c) + END_AFTER_CUT))
        if all(abs(t - x) >= 2.0 for x, _why in times):
            times.append((round(t, 2), "장면 전환 직후"))
    times.sort(key=lambda x: x[0])
    times = times[:max(1, int(count))]
    if not times:
        return []
    if progress:
        progress(f"끝 화면 후보를 뽑는 중… (마지막 {int(total - lo)}초)")
    out_dir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="끝화면뽑기_"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (t, why) in enumerate(times, 1):
        frames = grab(video, max(0.0, t - 0.15), min(total, t + 0.15), 1)
        if not frames:
            continue
        img = frames[0][1]
        path = save_image(img, out_dir / f"끝화면_{i}_{int(round(t))}s.jpg")
        if not path:
            continue
        out.append({"순번": len(out) + 1, "시간": round(float(t), 2), "사진": str(path),
                    "왜": why})
    return out


def _opencv_cuts(ffmpeg, video, t0, t1):
    """예전 방식(히스토그램) — TransNetV2 가 없을 때만 (end_screen·detect 공용)"""
    try:
        import studio_detect as sd
        return sd.scene_cuts(ffmpeg, video, t0, t1)
    except Exception:
        return []


# ---------------------------------------------------------------- 등록 (기존 저장소)
def register_faces(paths, base=None, log=None):
    """고른 사진 → 아나운서 얼굴 저장소(`아나운서_얼굴/`) → 등록 결과 dict"""
    import face_anchor as fa
    return fa.register(list(paths), base=base, log=log)


def register_end(paths, base=None, log=None):
    """고른 사진 → 끝 화면 저장소(`끝화면/`) → 등록 결과 dict"""
    import end_screen as es
    return es.register(list(paths), base=base, log=log)
