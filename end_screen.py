# -*- coding: utf-8 -*-
"""끝 화면 등록·감지 — 리포트가 끝나고 스튜디오가 아닌 로고·그래픽 화면이 나올 때
구간 끝으로 자릅니다 (v2.1.2)

사용자 보고
    "자동자르기에서 얼굴인식은 잘 되는데, 리포트가 끝나고 스튜디오가 아닌
     로고나 다른 화면이 나올 때가 있다. 그 첫 화면을 등록해 놓고, 그 화면이
     나오면 구간을 나눌 수 있나. 끝지점으로"

왜 필요한가
  지금까지 구간 끝은 두 가지로만 잡았습니다.
      · 아나운서 얼굴이 다시 나오는 순간 바로 직전 (face_anchor)
      · 스튜디오(앵커) 화면이 시작되는 순간 직전 (studio_detect)
  그런데 리포트가 끝나고 스튜디오로 돌아오지 않고 방송사 로고·다음 예고
  그래픽 같은 **사람이 없는 화면**이 먼저 나오면, 두 신호가 둘 다 없어
  구간 끝에 로고 화면이 딸려 들어갑니다.

그래서 **끝 화면을 사진으로 등록**해 둡니다.
  · 등록: 사용자가 캡처한 끝 화면(로고 등) 사진을 프로그램 폴더 `끝화면/` 에
    복사하고, 320x180으로 줄인 색상 히스토그램·평균색·32x18 축소본을
    `끝화면목록.json` 에 저장합니다. 아나운서 얼굴 등록(아나운서_얼굴/·
    얼굴목록.json)과 같은 방식입니다.
  · 감지: 영상 프레임을 같은 크기로 줄여 등록한 화면들과 비교합니다.
    히스토그램 상관 + 축소본 픽셀 차이로 유사도를 재고, 기준값(기본 80%,
    설정.ini `끝화면유사도`로 변경) 이상이면 '끝 화면 나옴'으로 봅니다.
  · 자르기: 끝 화면이 처음 나오는 프레임의 **여유(기본 0.0초 · v2.1.8) 앞**을 구간 끝으로
    합니다 (v2.1.3 — 0.1초 앞만 자르면 화면 전환·감지(0.5초 간격 훑기) 탓에
    끝 화면 첫 장면이 구간 끝에 딸려 들어갔습니다. 사용자가 끝을 1초 앞으로
    당기면 나아졌다고 해서 기본 여유를 1.0초로 늘렸습니다. 설정.ini
    `끝화면여유`·화면에서 0.0~3.0초로 바꿀 수 있고, 앞 끝과 뒤 시작 최소
    간격 0.1초 규칙(v2.1.1)은 그대로 유지합니다).

무엇으로 알아보나 (외부 모델 없이 — numpy·Pillow 만)
  · 색상 히스토그램(채널별 16칸) 상관 — 로고처럼 색이 고정된 화면은
    다시 나와도 히스토그램이 거의 같습니다.
  · 32x18 축소본 픽셀 차이 — 색만 비슷하고 그림이 다른 현장 화면을
    걸러냅니다 (파란 하늘 현장 화면이 파란 로고로 오인되지 않게).

안전장치
  · 등록한 끝 화면이 없으면 아무것도 하지 않고 기존 동작 그대로입니다.
  · 얼굴·스튜디오 보정으로 이미 끝을 옮긴 구간은 손대지 않습니다.
  · 앞 구간 끝·뒤 구간 시작을 절대 침범하지 않고, 최소 길이보다 짧아지면
    그 보정은 버립니다.
  · 끝 화면은 2장 연속(2fps 훑기에서 1초)으로 잡혀야 인정합니다 — 한 장
    스치는 화면에 구간이 잘리지 않게 합니다.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

END_DIR_NAME = "끝화면"
REGISTRY_NAME = "끝화면목록.json"

W, H = 320, 180                 # 분석용 크기 (studio_detect 와 같음)
SMALL_W, SMALL_H = 32, 18       # 픽셀 비교용 축소본 크기
HIST_BINS = 16                  # 채널별 히스토그램 칸 수
SIM_MIN = 0.80                  # 끝 화면으로 볼 유사도 하한 (0~1 · 기본 80%)
SCAN_FPS = 2.0                  # 초당 몇 장을 볼지 (2 = 0.5초 간격)
MIN_RUN = 2                     # 이만큼 연속으로 잡혀야 '끝 화면이 나온 것'으로 봄
EPS = 0.1                       # 끝 화면 여유의 하한 (v2.1.1 규칙 — 이보다 작게는 못 자름)
END_MARGIN = 0.0                # 끝 — 끝 화면 첫 프레임에서 이만큼 앞 (v2.1.8 기본 0.0초)
END_MARGIN_MIN = 0.0            # 설정 범위 (초 · 0.0 = 그 프레임에서 바로 자름)
END_MARGIN_MAX = 3.0
MIN_GAP = 0.1                   # 앞 구간 끝과 뒤 구간 시작의 최소 간격(초)
END_KEEP = 10                   # 등록할 수 있는 끝 화면 최대 장수
END_RECOMMEND = (1, 3)          # 화면 안내 — 로고 캡처 1~3장이면 충분


def clamp_end_margin(value):
    """끝 화면 여유(초)를 0.0~3.0 범위로 — 숫자가 아니면 기본 0.0초 (v2.1.8)"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return END_MARGIN
    if v != v:                            # NaN
        return END_MARGIN
    return max(END_MARGIN_MIN, min(END_MARGIN_MAX, v))


# ---------------------------------------------------------------- 폴더
def base_dir(base=None):
    """프로그램이 쓰는 폴더 (shorts_maker.BASE) — 끝 화면을 여기에 둡니다"""
    if base is not None:
        return Path(base)
    try:
        import shorts_maker as sm
        return Path(sm.BASE)
    except Exception:
        return Path(__file__).resolve().parent


def end_dir(base=None):
    return base_dir(base) / END_DIR_NAME


def registry_path(base=None):
    return end_dir(base) / REGISTRY_NAME


# ---------------------------------------------------------------- 특징
def _np():
    import numpy as np
    return np


def _as_rgb_array(rgb):
    """프레임·사진 → (H, W, 3) uint8 numpy (분석용 크기로 줄여서)"""
    np = _np()
    from PIL import Image
    arr = np.asarray(rgb)
    if arr.ndim == 2:                       # 흑백이면 RGB 로
        arr = np.stack([arr] * 3, axis=2)
    if arr.shape[2] > 3:
        arr = arr[:, :, :3]
    im = Image.fromarray(arr.astype("uint8"), "RGB").resize((W, H))
    return np.asarray(im, dtype=np.uint8)


def features_of(rgb):
    """한 장면 → {'히스토그램': [48개 실수], '평균색': [r, g, b], '축소본': [1728개 정수]}

    · 히스토그램 — 채널별 16칸, 전체 픽셀 수로 나눈 비율 (합 3.0)
    · 축소본 — 32x18으로 줄인 RGB 를 펼친 것 (픽셀 차이 비교용)
    """
    np = _np()
    from PIL import Image
    img = _as_rgb_array(rgb)
    hist = []
    for ch in range(3):
        h, _ = np.histogram(img[:, :, ch], bins=HIST_BINS, range=(0, 256))
        hist.extend((h / max(1, img.shape[0] * img.shape[1])).tolist())
    mean = [round(float(v), 2) for v in img.reshape(-1, 3).mean(axis=0)]
    small = np.asarray(Image.fromarray(img, "RGB").resize((SMALL_W, SMALL_H)),
                       dtype=np.uint8).reshape(-1).tolist()
    return {"히스토그램": [round(float(v), 6) for v in hist],
            "평균색": mean, "축소본": [int(v) for v in small]}


def similarity(rgb, ref):
    """프레임(rgb)과 등록된 끝 화면(ref)의 유사도 (0~1) — 1에 가까울수록 같은 화면

    · 히스토그램 상관 50% + 축소본 픽셀 유사도 50%.
      실측(tests_v212.py · UBC 주요 단신 화면): 같은 화면 재인코딩 0.9996 ·
      헤드라인이 바뀐 다른 날 0.88 · 잡음 현장 화면 0.55 · 단색 파랑 0.46.
      기본값 0.80은 두 집단 사이에 여유를 두고 잡은 값입니다.
    """
    np = _np()
    try:
        feat = features_of(rgb)
    except Exception:
        return 0.0
    try:
        h1 = np.asarray(feat["히스토그램"], dtype=float)
        h2 = np.asarray((ref or {}).get("히스토그램") or [], dtype=float)
        if h1.size != h2.size or h1.size == 0:
            return 0.0
        s1, s2 = float(h1.std()), float(h2.std())
        if s1 < 1e-9 or s2 < 1e-9:
            corr = 1.0 if float(np.abs(h1 - h2).max()) < 1e-9 else 0.0
        else:
            corr = float(np.corrcoef(h1, h2)[0, 1])
        corr01 = max(0.0, min(1.0, (corr + 1.0) / 2.0))
        a = np.asarray(feat["축소본"], dtype=float)
        b = np.asarray((ref or {}).get("축소본") or [], dtype=float)
        if a.size != b.size or a.size == 0:
            return 0.0
        mae = float(np.abs(a - b).mean())
        pixel_sim = 1.0 - min(1.0, mae / 128.0)
        return round(max(0.0, min(1.0, 0.5 * corr01 + 0.5 * pixel_sim)), 4)
    except Exception:
        return 0.0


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
        if not (it.get("히스토그램") and it.get("축소본")):
            continue
        out.append({"이름": str(it.get("이름") or ""), "파일": str(it.get("파일") or ""),
                    "추가": str(it.get("추가") or ""),
                    "히스토그램": [float(v) for v in it["히스토그램"]],
                    "평균색": [float(v) for v in (it.get("평균색") or [])],
                    "축소본": [int(v) for v in it["축소본"]]})
    return out


def save_registry(items, base=None):
    end_dir(base).mkdir(parents=True, exist_ok=True)
    data = {"version": "2.1.2", "items": list(items or [])}
    registry_path(base).write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    return data


def count(base=None):
    return len(load_registry(base))


def registered_images(base=None):
    """등록된 끝 화면 사진 경로 목록 — 파일이 실제로 있는 것만"""
    out = []
    for it in load_registry(base):
        p = end_dir(base) / it["파일"] if it.get("파일") else None
        if p is not None and p.is_file():
            out.append(p)
    return out


def _photo_rgb(path, max_side=720):
    """사진 파일 → 분석용 RGB 배열 (긴 쪽 max_side 로 축소 · EXIF 회전 보정)"""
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


def register(paths, base=None, log=None):
    """끝 화면 사진 등록 — 사진을 앱 폴더로 복사하고 특징을 뽑아 둡니다

    얼굴 등록과 달리 얼굴이 없어도 됩니다 — 로고·그래픽 화면 그대로 씁니다.
    돌려주는 값: (추가된 목록, 실패 목록) — 실패 목록은 [(경로, 이유)]
    """
    items = load_registry(base)
    ed = end_dir(base)
    ed.mkdir(parents=True, exist_ok=True)
    added, failed = [], []
    used = {Path(it["파일"]).name for it in items if it.get("파일")}
    for src in paths or []:
        p = Path(src)
        if not p.is_file():
            failed.append((str(src), "파일을 찾지 못했습니다"))
            continue
        if len(items) >= END_KEEP:
            failed.append((str(src), f"등록은 {END_KEEP}장까지입니다"))
            continue
        name = p.name
        stem, suf = p.stem, p.suffix or ".jpg"
        n = 1
        while name in used:
            n += 1
            name = f"{stem}_{n}{suf}"
        try:
            feat = features_of(_photo_rgb(p))
        except Exception as e:
            failed.append((str(src), f"사진을 읽지 못했습니다: {e}"))
            continue
        dest = ed / name
        try:
            shutil.copy2(p, dest)
        except Exception as e:
            failed.append((str(src), f"사진을 복사하지 못했습니다: {e}"))
            continue
        item = {"이름": name, "파일": name, "추가": time.strftime("%Y-%m-%d %H:%M"),
                "히스토그램": feat["히스토그램"], "평균색": feat["평균색"],
                "축소본": feat["축소본"]}
        items.append(item)
        used.add(name)
        added.append(item)
        if log:
            log(f"  · 끝 화면 등록: {name}")
    if added:
        save_registry(items, base)
    return added, failed


def remove(name, base=None):
    """등록한 끝 화면 한 장 지우기 — 사진 파일과 목록에서 함께"""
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
            p = end_dir(base) / it["파일"]
            if p.is_file():
                p.unlink()
        except OSError:
            pass
    save_registry(keep, base)
    return True


def clear(base=None):
    """등록한 끝 화면 모두 지우기"""
    n = 0
    for it in load_registry(base):
        try:
            p = end_dir(base) / it["파일"]
            if p.is_file():
                p.unlink()
                n += 1
        except OSError:
            pass
    save_registry([], base)
    return n


def reference_screens(base=None):
    """등록된 끝 화면들의 특징 목록 (비교 기준)"""
    return load_registry(base)


# ---------------------------------------------------------------- 프레임 훑기
def scan_frames(frames, refs=None, threshold=SIM_MIN, base=None,
                progress=None, should_stop=None):
    """[(시각, rgb)] → [(시각, 끝 화면인가, 가장 높은 유사도)]

    · refs 를 직접 주면 등록 없이도 돌 수 있습니다(검사용).
    · threshold 를 넘은 프레임만 True 입니다.
    """
    refs = list(refs if refs is not None else reference_screens(base))
    if not refs:
        return []
    out = []
    for t, rgb in frames:
        if should_stop and should_stop():
            break
        best = 0.0
        for ref in refs:
            s = similarity(rgb, ref)
            if s > best:
                best = s
        out.append((round(float(t), 3), bool(best >= float(threshold)),
                    round(best, 3)))
        if progress and len(out) % 20 == 0:
            progress(f"끝 화면 확인 중… {len(out)}장")
    return out


def scan(ffmpeg, video, t0, t1, fps=SCAN_FPS, base=None, refs=None,
         threshold=SIM_MIN, progress=None, should_stop=None):
    """영상의 [t0, t1] 을 훑어 등록한 끝 화면이 나오는지 → scan_frames 결과"""
    import studio_detect as sd
    frames = sd.grab_frames(ffmpeg, video, max(0.0, float(t0)), float(t1), fps=fps)
    return scan_frames(frames, refs=refs, threshold=threshold, base=base,
                       progress=progress, should_stop=should_stop)


def _end_runs(rows, min_run=MIN_RUN):
    """[(시각, 있음, 유사도)] → 끝 화면이 이어지는 구간 목록"""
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


def first_end_time(ffmpeg, video, t0, t1, base=None, refs=None,
                   threshold=SIM_MIN, fps=SCAN_FPS, min_run=MIN_RUN,
                   progress=None, should_stop=None):
    """[t0, t1] 안에서 끝 화면이 처음 나오는 시각 → (시각, 유사도) (없으면 (None, 최고))

    · 2fps 로 훑어 MIN_RUN 장 연속으로 잡힌 첫 구간을 찾습니다.
    · 그 부근의 장면 전환 프레임이 있으면 그 시각으로 다듬습니다
      (훑는 간격 0.5초보다 정확한 경계를 위해).
    """
    refs = list(refs if refs is not None else reference_screens(base))
    if not refs or not ffmpeg:
        return None, 0.0
    rows = scan(ffmpeg, video, t0, t1, fps=fps, base=base, refs=refs,
                threshold=threshold, progress=progress, should_stop=should_stop)
    if not rows:
        return None, 0.0
    best = max(float(s or 0.0) for _t, _p, s in rows)
    runs = [r for r in _end_runs(rows, min_run=min_run) if r["있음"]]
    if not runs:
        return None, round(best, 3)
    hit = float(runs[0]["시작"])
    score = float(runs[0]["최고"])
    try:
        import studio_detect as sd
        cuts = sd.scene_cuts(ffmpeg, video, max(0.0, hit - 0.6), hit + 0.05)
        before = [c for c in cuts if c <= hit + 1e-6]
        if before:
            return round(float(before[-1]), 3), score
    except Exception:
        pass
    return round(hit, 3), score


# ---------------------------------------------------------------- 경계 자르기
def _end_already_moved(f):
    """얼굴·스튜디오 보정으로 이미 끝을 옮긴 구간인가 — 그러면 끝 화면은 보지 않음"""
    for key in ("스튜디오보정", "얼굴보정"):
        for m in (f.get(key) or []):
            if "끝" in str(m):
                return True
    return False


def apply_end_screen(found, ffmpeg, video, total=None, base=None,
                     end_window=25.0, threshold=None, min_len=5.0,
                     progress=None, should_stop=None, end_margin=None):
    """기사로 찾은 구간들 → 끝 화면이 나오면 그 직전을 구간 끝으로 (v2.1.2 · v2.1.3)

    · 구간 끝 뒤 end_window 안에서 끝 화면이 처음 나오는 프레임의 여유
      (`end_margin`, 기본 0.0초 · 0.0~3.0초) 앞을 끝으로 자릅니다.
      얼굴·스튜디오로 끝을 이미 옮긴 구간은 건드리지 않고, 등록한 끝 화면이
      없으면 그대로 돌려줍니다. 단신 묶기·얼굴·스튜디오 끝 판정은 건드리지
      않습니다 — 이 여유는 끝 화면으로 자를 때만 씁니다.
    돌려주는 값: (found, [설명 줄])
    """
    lines = []
    if threshold is None:
        threshold = SIM_MIN
    margin = clamp_end_margin(END_MARGIN if end_margin is None else end_margin)
    refs = reference_screens(base)
    if not refs or not found or not ffmpeg:
        return found, lines
    order = sorted([f for f in found if f.get("찾음")],
                   key=lambda x: float(x.get("start") or 0.0))
    for i, f in enumerate(order):
        if should_stop and should_stop():
            break
        a, b = float(f.get("start") or 0.0), float(f.get("end") or 0.0)
        nxt = float(order[i + 1].get("start") or 0.0) if i + 1 < len(order) else None
        if _end_already_moved(f):
            lines.append(f"  · 구간 {f.get('no')}: 끝 화면 그대로"
                         " (얼굴·스튜디오로 이미 끝을 맞춤)")
            continue
        hi = b + float(end_window)
        if total:
            hi = min(float(total), hi)
        if hi <= b:
            lines.append(f"  · 구간 {f.get('no')}: 끝 화면 그대로 (뒤 여유 없음)")
            continue
        s, score = first_end_time(ffmpeg, video, b, hi, base=base, refs=refs,
                                  threshold=threshold, progress=None,
                                  should_stop=should_stop)
        if s is None:
            lines.append(f"  · 구간 {f.get('no')}: 끝 화면 그대로"
                         f" (끝 뒤 {float(end_window):g}초 안에 끝 화면 없음)")
            continue
        new_b = round(float(s) - margin, 3)
        if nxt is not None:
            new_b = min(new_b, round(nxt - MIN_GAP, 3))
        if new_b - a < max(5.0, float(min_len)) or new_b <= a:
            lines.append(f"  · 구간 {f.get('no')}: 끝 화면 그대로"
                         " (자르면 구간이 너무 짧아짐)")
            continue
        if abs(new_b - b) < 0.03:
            lines.append(f"  · 구간 {f.get('no')}: 끝 화면 그대로 (끝이 이미 그 자리)")
            continue
        f["원래끝화면전"] = [round(a, 2), round(b, 2)]
        f["end"] = new_b
        f["끝화면보정"] = [f"끝 {b:.2f} → {new_b:.2f}초(끝 화면 {s:.2f}초 {margin:g}초 앞)"]
        f["끝화면유사도"] = round(float(score), 3)
        lines.append(f"  · 구간 {f.get('no')}: 끝 화면 경계 — "
                     f"끝 {b:.2f} → {new_b:.2f}초(끝 화면 {s:.2f}초 {margin:g}초 앞)")
    return found, lines


def apply_end_screen_face_only(reports, ffmpeg, video, total=None, base=None,
                               threshold=None, min_len=60.0,
                               progress=None, should_stop=None, end_margin=None):
    """얼굴만으로 찾은 리포트들 → 리포트 안에서 끝 화면이 나오면 그 직전을 끝으로

    얼굴 단독 경로에서는 리포트 끝이 '다음 얼굴 시작 직전'으로 잡혀 있어,
    리포트 끝과 다음 앵커 사이에 낀 로고 화면이 꼬리에 들어갑니다.
    그래서 각 리포트 안 [시작 + 최소 길이, 끝] 을 훑어 끝 화면이 처음 나오는
    프레임의 여유(`end_margin`, 기본 0.0초 · 0.0~3.0초) 앞을 끝으로 자릅니다
    (v2.1.3 — 기사 경로와 같은 여유를 씁니다).
    돌려주는 값: (reports, [설명 줄])
    """
    lines = []
    if threshold is None:
        threshold = SIM_MIN
    margin = clamp_end_margin(END_MARGIN if end_margin is None else end_margin)
    refs = reference_screens(base)
    if not refs or not reports or not ffmpeg:
        return reports, lines
    for r in reports:
        if should_stop and should_stop():
            break
        a, b = float(r.get("start") or 0.0), float(r.get("end") or 0.0)
        lo = a + max(1.0, float(min_len))
        if b - lo < 1.0:
            lines.append(f"  · 리포트 {r.get('no')}: 끝 화면 그대로 (훑을 대역 없음)")
            continue
        s, score = first_end_time(ffmpeg, video, lo, b, base=base, refs=refs,
                                  threshold=threshold, progress=None,
                                  should_stop=should_stop)
        if s is None:
            lines.append(f"  · 리포트 {r.get('no')}: 끝 화면 그대로"
                         " (리포트 안에 끝 화면 없음)")
            continue
        new_b = round(float(s) - margin, 3)
        if new_b - a < max(1.0, float(min_len)) or new_b >= b - 0.05:
            lines.append(f"  · 리포트 {r.get('no')}: 끝 화면 그대로"
                         " (자르면 구간이 너무 짧아짐)")
            continue
        r["end"] = new_b
        r["길이"] = round(new_b - a, 2)
        r["끝화면보정"] = [f"끝 {b:.2f} → {new_b:.2f}초(끝 화면 {s:.2f}초 {margin:g}초 앞)"]
        r["끝화면유사도"] = round(float(score), 3)
        lines.append(f"  · 리포트 {r.get('no')}: 끝 화면 경계 — "
                     f"끝 {b:.2f} → {new_b:.2f}초(끝 화면 {s:.2f}초 {margin:g}초 앞)")
    return reports, lines


def summary_line(found):
    """보정 결과 한 줄 — 화면·기록용"""
    n = len([f for f in found or [] if f.get("끝화면보정")])
    if not n:
        return "끝 화면 경계: 옮긴 구간 없음"
    return f"끝 화면 경계: {n}개 구간의 끝을 끝 화면에 맞춤"


def state_line(base=None):
    """등록 상태 한 줄 — 화면 안내용"""
    n = count(base)
    if n <= 0:
        return "등록한 끝 화면이 없습니다 — [🖼 끝 화면 등록…]으로 로고 화면을 넣어 주세요."
    names = ", ".join(it.get("이름") or "" for it in load_registry(base)[:3])
    more = f" 외 {n - 3}장" if n > 3 else ""
    return (f"끝 화면 {n}장 등록됨 ({names}{more}) — 리포트가 끝나고 그 화면이 "
            "나오면 그 직전을 구간 끝으로 자릅니다.")
