# -*- coding: utf-8 -*-
"""큐시트 사진 읽기 (OCR) — 종이 큐시트를 찍은 사진에서 NO·소요·누적·제목을 뽑습니다 · 쇼츠 메이커 v2.1.6

무엇을 하나
  방송국 큐시트는 `NO | 소요 | 누적 | 제목 | VIDEO | AUDIO | 기자 | 비고 | P | S` 칸이
  인쇄된 표입니다. 사진(JPG·PNG …)을 넣으면 그 표를 읽어, 뉴스데스크 서버에서 불러온
  것과 **같은 모양**의 구간 목록을 만듭니다. 그래서 그 뒤로는 늘 쓰던
  `[✓ 번호만 고르기]`(예: 3, 5, 6, 7)와 큐시트 예상 시간대 탐색(`reports_from_windows`)이
  그대로 이어집니다.

어떻게 읽나 (두 길)
  1) **표 줄(격자)을 먼저 찾는 길** — 사진에서 세로줄·가로줄을 찾아 칸을 만들고,
     칸 하나하나를 잘라 확대해 읽습니다. 인쇄된 큐시트는 줄이 반듯해서 이 길이 훨씬 정확합니다.
  2) **줄을 못 찾으면** — 사진 전체를 한 번에 읽어(글자 상자) y 로 줄을 묶고,
     머리글(NO·소요·누적·제목)의 x 위치로 칸을 나눕니다. 기울거나 잘린 사진용 안전망입니다.

글자는 무엇으로 읽나
  `rapidocr_onnxruntime`(onnxruntime) + **한국어 인식 모델**(PP-OCRv4 korean).
  한국어 모델은 프로그램 폴더의 `ocr_models/` 로 한 번만 받습니다(약 23MB).
  숫자는 물론 한글 제목까지 읽습니다 — 모델이 없으면 [📷 사진 선택]이 안내하고 받아 줍니다.

읽은 값은 사람이 확인합니다
  사진은 흐리거나 기울 수 있어 100%는 없습니다. 그래서 화면에서 `NO · 소요 · 누적 · 제목`을
  표로 보여 주고, 틀린 칸은 그 자리에서 고칠 수 있게 했습니다.

표준은 이 모듈 안에서만 씁니다 — 부르는 쪽(mode_ui)은 `cue_items_from_image()` 만 알면 됩니다.
"""
from __future__ import annotations

import hashlib
import os
import re
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------- 모델 (한국어 인식)
MODEL_DIR_NAME = "ocr_models"
REC_NAME = "korean_PP-OCRv4_rec.onnx"
DICT_NAME = "korean_dict.txt"
REC_URL = ("https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/"
           "onnx/PP-OCRv4/rec/korean_PP-OCRv4_rec_mobile.onnx")
REC_SHA256 = "ab151ba9065eccd98f884cf4d927db091be86137276392072edd4f9d43ad7426"
REC_MIN_BYTES = 8 * 1024 * 1024          # 이보다 작으면 받다 만 파일
DICT_URL = ("https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/"
            "paddle/PP-OCRv4/rec/korean_PP-OCRv4_rec_mobile/korean_dict.txt")
DICT_SHA256 = "aa1fdc8ae8f7cd40a0ec4edb472eb0421e11427e6ccfee9915440742c18b0a20"
DICT_MIN_BYTES = 4096

# 알아보는 칸 이름 (머리글). 사진이라 '목'이 빠지거나 'AUDI0' 처럼 읽히는 것을 함께 받습니다.
HEAD_NAMES = {
    "NO": ("NO", "N0", "N○", "번호"),
    "소요": ("소요", "소오", "소용", "소요시간"),
    "누적": ("누적", "누정", "누직"),
    "제목": ("제목", "제", "목", "타이틀"),
    "VIDEO": ("VIDEO", "VIDE0", "VIDF0", "VEDIO"),
    "AUDIO": ("AUDIO", "AUDI0", "AUDO", "AUDIQ", "AUD1O"),
    "기자": ("기자", "기자명", "리포터"),
    "비고": ("비고",),
}
# 리포트 행으로 보는 표시 (VIDEO 칸의 VCR · AUDIO 칸의 R)
REPORT_MARKS = ("VCR", "UCR", "VCR", "CR", "VR")
SKIP_TITLES = ("시작타이틀", "시작 타이틀", "끝타이틀", "끝 타이틀", "타이틀")

# OCR 이 자주 헷갈리는 글자 → 숫자
_DIGIT_FIX = {"O": "0", "o": "0", "○": "0", "○": "0", "D": "0", "이": "0", "영": "0",
              "l": "1", "I": "1", "|": "1", "!": "1", "i": "1", "일": "1", "ㅣ": "1",
              "Z": "2", "z": "2", "이": "0", "삼": "3", "A": "4", "S": "5", "s": "5",
              "B": "8", "b": "6", "G": "6", "g": "9", "q": "9", "Q": "0", "T": "7"}
_TIME_SEP = ":", "：", ";", ".", ",", "·"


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


def rec_path(base=None):
    return model_dir(base) / REC_NAME


def dict_path(base=None):
    return model_dir(base) / DICT_NAME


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


def has_ocr():
    """rapidocr + onnxruntime 을 지금 쓸 수 있는가 (묶인 앱에서도 확인)"""
    try:
        import rapidocr_onnxruntime  # noqa: F401
        import onnxruntime           # noqa: F401
        return True
    except Exception:
        return False


def model_state(base=None):
    """한국어 모델 파일 상태 → {'있음','크기글자','경로','안내','사용가능'}"""
    p, d = rec_path(base), dict_path(base)
    try:
        size = int(p.stat().st_size)
    except OSError:
        size = 0
    try:
        dsize = int(d.stat().st_size)
    except OSError:
        dsize = 0
    ok = size >= REC_MIN_BYTES and dsize >= DICT_MIN_BYTES
    ocr = has_ocr()
    return {"있음": ok, "크기": size, "크기글자": _size_text(size) if ok else "없음",
            "파일": REC_NAME, "경로": str(p), "주소": REC_URL,
            "ocr": ocr, "사용가능": bool(ok and ocr),
            "안내": ("큐시트 사진 읽기 준비됨 (한국어 모델 " + _size_text(size) + ")" if ok and ocr
                     else ("한국어 모델이 없습니다 — [📷 사진 선택] 때 한 번만 받습니다(약 23MB)"
                           if not ok else
                           "OCR 라이브러리(rapidocr)가 없습니다 — 프로그램을 다시 설치해 주세요"))}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url, dest, min_bytes, sha=None, progress=None, should_stop=None,
              label="한국어 모델", timeout=120):
    dest = Path(dest)
    if dest.is_file() and dest.stat().st_size >= min_bytes:
        if not sha or _sha256(dest) == sha:
            return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".받는중")
    if progress:
        progress(f"{label} 내려받는 중… ({url})")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Shortmaker/2.1.6"})
        with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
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
                    progress(f"{label} {int(done * 100 / total)}% "
                             f"({done / 1048576:.1f}/{total / 1048576:.1f}MB)")
        if tmp.stat().st_size < min_bytes:
            raise RuntimeError("내려받은 파일이 너무 작습니다 (받다 만 파일일 수 있음)")
        if sha and _sha256(tmp) != sha:
            raise RuntimeError("내려받은 파일이 처음 것과 다릅니다 (검사값 불일치)")
        tmp.replace(dest)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    if progress:
        progress(f"{label} 받음 ({_size_text(dest.stat().st_size)})")
    return dest


def download_models(progress=None, should_stop=None, base=None):
    """한국어 인식 모델 + 글자 목록을 `ocr_models/` 에 받습니다 → (rec, dict)"""
    if not has_ocr():
        raise RuntimeError("OCR 라이브러리(rapidocr)가 없습니다 — 프로그램을 다시 설치해 주세요")
    st = model_state(base)
    if st["있음"]:
        if progress:
            progress(f"한국어 모델 이미 있음 ({st['크기글자']})")
        return rec_path(base), dict_path(base)
    rec = _download(REC_URL, rec_path(base), REC_MIN_BYTES, REC_SHA256, progress,
                    should_stop, "한국어 인식 모델(약 23MB)")
    dic = _download(DICT_URL, dict_path(base), DICT_MIN_BYTES, DICT_SHA256, progress,
                    should_stop, "한국어 글자 목록")
    return rec, dic


# ---------------------------------------------------------------- OCR 엔진
_ENGINES = {}


def engine(base=None, progress=None):
    """한국어 모델을 붙인 OCR 엔진 (한 번 만들면 다시 씀) — 모델이 없으면 None"""
    rec, dic = rec_path(base), dict_path(base)
    if not (rec.is_file() and dic.is_file()):
        return None
    key = str(rec)
    if key in _ENGINES:
        return _ENGINES[key]
    from rapidocr_onnxruntime import RapidOCR
    eng = RapidOCR(rec_model_path=str(rec), rec_keys_path=str(dic),
                   intra_op_num_threads=max(1, min(4, os.cpu_count() or 2)))
    _ENGINES[key] = eng
    return eng


def _reset_engine():
    """모델을 새로 받았거나 엔진이 이상할 때 (검사용)"""
    _ENGINES.clear()


# ---------------------------------------------------------------- 사진 다루기
def load_image(path, target_w=1500, max_side=2400):
    """사진 → BGR 배열 (EXIF 회전 보정 · 너무 작으면 키우고 너무 크면 줄임)"""
    import numpy as np
    from PIL import Image, ImageOps
    im = Image.open(str(path))
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    if im.width < target_w:
        k = target_w / float(im.width)
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    if max(im.size) > max_side:
        k = max_side / float(max(im.size))
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    arr = np.array(im.convert("RGB"))
    return arr[:, :, ::-1].copy()


def _deskew(img):
    """가로줄 기울기를 보고 사진을 반듯하게 (기울어 찍은 사진) → (이미지, 각도)

    인쇄된 표의 긴 가로줄 하나를 골라 각도를 재고, 0.3도 넘게 기울었으면 돌립니다.
    """
    import cv2
    import numpy as np
    try:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                   cv2.THRESH_BINARY_INV, 25, 15)
        h, w = g.shape
        ker = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, w // 40), 1))
        lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, ker, iterations=1)
        cnts, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        angs = []
        for c in cnts:
            x, y, cw, ch = cv2.boundingRect(c)
            if cw < w * 0.4:
                continue
            vx, vy, _x0, _y0 = cv2.fitLine(c, cv2.DIST_L2, 0, 0.01, 0.01).reshape(-1)
            angs.append(float(np.degrees(np.arctan2(float(vy), float(vx)))))
        if not angs:
            return img, 0.0
        ang = float(np.median(angs))
        if abs(ang) < 0.3 or abs(ang) > 12.0:
            return img, 0.0
        hh, ww = img.shape[:2]
        m = cv2.getRotationMatrix2D((ww / 2.0, hh / 2.0), ang, 1.0)
        out = cv2.warpAffine(img, m, (ww, hh), flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_REPLICATE)
        return out, ang
    except Exception:
        return img, 0.0


def detect_grid(img):
    """표의 세로줄·가로줄 위치 → ([x…], [y…]) — 못 찾으면 ([], [])"""
    import cv2
    import numpy as np
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape[:2]
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                               cv2.THRESH_BINARY_INV, 25, 15)
    vker = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, h // 60)))
    hker = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, w // 40), 1))
    vm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, vker, iterations=1)
    hm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, hker, iterations=1)

    def _lines(mask, axis, span):
        got = (mask.sum(axis=axis) / 255.0)
        idx = [i for i, v in enumerate(got) if v > span * 0.25]
        out = []
        for x in idx:
            if out and x - out[-1][-1] <= max(4, int(span * 0.012)):
                out[-1].append(x)
            else:
                out.append([x])
        return [int(np.mean(o)) for o in out]

    xs = _lines(vm, 0, h)        # 세로줄 → x 위치
    ys = _lines(hm, 1, w)        # 가로줄 → y 위치
    if len(xs) < 4 or len(ys) < 4:
        return [], []
    # 표의 폭·높이를 채우는 줄만 (찌꺼기 선 제거)
    xs = [x for x in xs if 0 <= x <= w]
    ys = [y for y in ys if 0 <= y <= h]
    if (xs[-1] - xs[0]) < w * 0.5 or (ys[-1] - ys[0]) < h * 0.2:
        return [], []
    # 맨 왼쪽 NO 칸은 사진 가장자리에서 시작합니다 — 종이 끝을 칸 경계로 넣어 줌
    #   (사진을 자르면 표의 첫 세로줄이 x=0 쪽에 붙어 'NO' 칸이 사라지곤 합니다)
    if xs[0] > max(6, int(w * 0.012)):
        xs = [0] + xs
    if xs[-1] < w - max(6, int(w * 0.012)):
        xs = xs + [w]
    if ys[-1] < h - max(6, int(h * 0.012)):
        ys = ys + [h]
    return xs, ys


def grid_mask(img):
    """표 줄(가로·세로 검은 선)만 표시한 배열 — 칸을 읽을 때 선을 지우는 데 씁니다"""
    import cv2
    import numpy as np
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape[:2]
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                               cv2.THRESH_BINARY_INV, 25, 15)
    vker = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, h // 60)))
    hker = cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, w // 40), 1))
    vm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, vker, iterations=1)
    hm = cv2.morphologyEx(bw, cv2.MORPH_OPEN, hker, iterations=1)
    m = cv2.bitwise_or(vm, hm)
    m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=1)
    return m > 0


def _cell_box(xs, ys, r, c, pad=0):
    x0, x1 = xs[c], xs[c + 1]
    y0, y1 = ys[r], ys[r + 1]
    return (max(0, x0 + pad), max(0, y0 + pad), max(0, x1 - pad), max(0, y1 - pad))


def _prep_cell(img, box, scale=None, line_mask=None):
    """칸 하나를 잘라 **글자에 딱 붙게** 다듬고 키웁니다 (인식 정확도)

    칸 상자 그대로 넣으면 흰 여백까지 한 줄로 보고 글자가 작아집니다(숫자가 틀리기 쉬움).
    그래서 ① 칸 경계의 표 줄을 지우고(line_mask) ② 글자가 있는 부분만 잘라 내고
    ③ 글자 높이가 46px 쯤 되게 키웁니다 — 이렇게 하면 00:10 같은 숫자를 거의 그대로 읽습니다.
    """
    import cv2
    import numpy as np
    x0, y0, x1, y1 = [int(v) for v in box]
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None
    crop = img[y0:y1, x0:x1]
    if crop.size < 9:
        return None
    crop = crop.copy()
    if line_mask is not None:
        try:
            part = line_mask[y0:y1, x0:x1]
            crop[part] = (255, 255, 255)
        except Exception:
            pass
    # 글자가 있는 부분만 (남은 점·잡음도 잘라 냄)
    try:
        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        mask = (g < 150)
        hh, ww = mask.shape[:2]
        rr = mask.sum(axis=1)
        cc = mask.sum(axis=0)
        rk = np.where(rr >= max(2, int(ww * 0.06)))[0]
        ck = np.where(cc >= max(1, int(hh * 0.05)))[0]
        if len(rk) and len(ck):
            crop = crop[max(0, rk[0] - 1):rk[-1] + 2, max(0, ck[0] - 1):ck[-1] + 2]
    except Exception:
        pass
    if crop.size == 0:
        return None
    h, w = crop.shape[:2]
    if scale is None:
        scale = max(1.5, min(6.0, 46.0 / max(6.0, float(h))))
    if abs(scale - 1.0) > 0.05:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    h, w = crop.shape[:2]
    pad = max(8, int(min(h * 0.3, 18)))
    return cv2.copyMakeBorder(crop, pad, pad, pad, pad,
                              cv2.BORDER_CONSTANT, value=(255, 255, 255))


def read_cells(eng, img, boxes, line_mask=None):
    """칸 상자들 → 글자 목록 [(text, score)] (한 번에 묶어서 — 빠름)"""
    imgs, keep = [], []
    for k, box in enumerate(boxes):
        prep = _prep_cell(img, box, line_mask=line_mask) if box else None
        if prep is None:
            continue
        imgs.append(prep)
        keep.append(k)
    out = [("", 0.0)] * len(boxes)
    if not imgs:
        return out
    try:
        res, _elapse = eng.text_rec(imgs, False)
    except Exception:
        res = []
        for one in imgs:
            try:
                got, _e = eng.text_rec([one], False)
                res.extend(got or [])
            except Exception:
                res.append(("", 0.0))
    for k, (text, score) in zip(keep, res or []):
        out[k] = (str(text or "").strip(), float(score or 0.0))
    return out


def _page_lines(eng, img, progress=None):
    """사진 전체를 한 번에 읽어 글자 상자 목록 → [(text, x0,y0,x1,y1, score)]"""
    res, _el = eng(img)
    lines = []
    for box, text, score in res or []:
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except Exception:
            continue
        lines.append((str(text or "").strip(), int(min(xs)), int(min(ys)),
                      int(max(xs)), int(max(ys)), float(score or 0.0)))
    return [ln for ln in lines if ln[0]]


# ---------------------------------------------------------------- 값 다듬기 · 표 만들기
def fix_digits(text):
    """OCR 이 헷갈린 글자를 숫자로 (00:1이 → 00:10)"""
    out = []
    for ch in str(text or ""):
        if ch.isdigit():
            out.append(ch)
        elif ch in _DIGIT_FIX:
            out.append(_DIGIT_FIX[ch])
        elif ch in _TIME_SEP:
            out.append(":")
    return "".join(out)


def parse_mmss(text, default=None):
    """'00:15' · '0:15' · '00:1이' · '0015' · '1분15초' → 초 (못 읽으면 default)"""
    raw = str(text or "")
    raw = raw.replace("분", ":").replace("초", "")
    got = fix_digits(raw)
    if not got:
        return default
    m = re.search(r"(\d{1,3}):(\d{1,2})", got)
    if m:
        mm, ss = int(m.group(1)), int(m.group(2))
        return mm * 60 + ss
    digits = re.sub(r"\D", "", got)
    if not digits:
        return default
    if len(digits) <= 2:
        return int(digits)
    if len(digits) == 3:                       # 1:15 를 '115' 로 읽은 것
        return int(digits[0]) * 60 + int(digits[1:])
    if len(digits) == 4:                       # 00:15 → '0015'
        return int(digits[:2]) * 60 + int(digits[2:])
    return int(digits[:2]) * 60 + int(digits[2:4])


def parse_no(text):
    """NO 칸 → 번호 (숫자 하나) · 못 읽으면 None

    사진에서는 번호 '1' 이 '이'·'그' 로 읽히기도 합니다. 그런 한 글자는 번호로 쓰지 않고
    (차례로 매기는 규칙이 대신 채웁니다) 진짜 숫자가 있을 때만 번호로 봅니다.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    alnum = re.sub(r"[^0-9A-Za-z가-힣]", "", raw)
    if not alnum:
        return None
    if not re.search(r"[0-9]", raw) and len(alnum) <= 1:
        return None
    got = fix_digits(raw)
    digits = re.sub(r"\D", "", got)
    if not digits or len(digits) > 3:
        return None
    return int(digits)


def clean_title(text):
    """제목 칸 다듬기 — 앞뒤 기호·'@' 꼬리 정리 (내용은 건드리지 않음)"""
    raw = str(text or "").strip()
    raw = re.sub(r"[\s]+", " ", raw)
    raw = raw.replace("|", "l") if raw.count("|") == 0 else raw
    raw = raw.strip(" -_·‧….,:;'\"")
    return raw


def report_kind(video, audio, title="", reporter=""):
    """VIDEO·AUDIO·기자 칸 → (구분, 배지) — 리포트 행만 자를 수 있게

    사진에서는 'VCR' 이 'ver'·'오ver' 처럼 읽히기도 합니다. 그래서 세 가지를 함께 봅니다.
      ① 제목이 시작/끝 타이틀·오프닝·클로징 이면 리포트가 아님
      ② **기자 이름이 적혀 있으면 리포트** (가장 믿을 만함 — 표에서 이름은 또박또박 읽힘)
      ③ VIDEO 칸에 V·C·R 이 같이 있거나 AUDIO 칸에 R(디졸브 표시) 이 있으면 리포트
    """
    t = re.sub(r"\s+", "", str(title or ""))
    if any(k in t for k in ("타이틀", "타이를", "오프닝", "클로징", "클로우징")):
        return "기타", "타이틀"
    v = str(video or "").upper().replace(" ", "")
    a = str(audio or "").upper().replace(" ", "")
    rep = re.sub(r"[^가-힣a-zA-Z]", "", str(reporter or ""))
    mark = ""
    if "VCR" in v or "VCR" in a or ("V" in v and "C" in v and "R" in v):
        mark = "VCR"
    elif "R" in a and ("V" in a or "A" in a):
        mark = "A/VCR R"
    if mark or len(rep) >= 2:
        return "리포트", (mark or "VCR")
    return "기타", ("타이틀" if str(title or "").strip() else "")


def rows_from_cells(rows, info=None):
    """칸별로 읽은 값 → 큐시트 행 목록 [{순번,제목,구분,배지,길이,누적}]

    rows: [{'no':글자,'소요':글자,'누적':글자,'제목':글자,'VIDEO':글자,'AUDIO':글자,'기자':글자}]

    **인쇄된 큐시트의 누적 칸은 '그 줄이 끝나는 시각'입니다**(예: 1번 소요 00:15 → 누적 00:15).
    쇼츠메이커는 누적을 '시작 시각'으로 쓰므로, 여기서 `누적 = 인쇄누적 - 소요` 로 바꿔
    담고 인쇄값은 `인쇄누적` 에 같이 남깁니다(화면에서 종이와 비교하기 쉽게).

    · NO 를 못 읽은 줄은 빈 줄로 보고 뺍니다 (NO 가 하나도 안 읽히면 차례대로 매깁니다).
    · 누적·소요 중 하나만 읽혀도 나머지를 앞뒤 줄에서 채웁니다.
    """
    raw = [it for it in (rows or []) if isinstance(it, dict)]
    if not raw:
        return []
    parsed_no = []
    for it in raw:
        no = it.get("no_value")
        if no is None:
            no = parse_no(it.get("no"))
        parsed_no.append(no)
    # NO 를 하나도 못 읽었으면 1부터 차례대로 (빈 줄은 아래에서 걸러집니다)
    first_ok = next((k for k, v in enumerate(parsed_no) if v is not None), None)
    out = []
    run = 0
    for k, it in enumerate(raw):
        no = parsed_no[k]
        if no is None:
            no = None if first_ok is None else None
        dur = parse_mmss(it.get("소요"), default=None)
        end_printed = parse_mmss(it.get("누적"), default=None)
        title = clean_title(it.get("제목"))
        kind, badge = report_kind(it.get("VIDEO"), it.get("AUDIO"), title,
                                  it.get("기자"))
        if dur is None and end_printed is None and not title:
            continue                         # 빈 줄(번호만 있는 줄)
        if len(title) < 2 and not dur and not end_printed:
            continue                         # 점·선 같은 잡음을 글자로 읽은 줄
        if dur is None:
            dur = (end_printed - run) if (end_printed is not None and end_printed > run) else 0
        end = run + int(dur)
        if end_printed is not None and abs(end_printed - end) <= 1:
            end = end_printed                # 읽은 값과 계산이 맞으면 인쇄값 그대로
        out.append({"순번": int(no) if no is not None else 0, "제목": title,
                    "구분": kind, "배지": badge, "길이": int(dur),
                    "누적": int(run), "인쇄누적": int(end), "본문": "", "사진": True})
        run = int(end)
    # 사진 아래쪽 빈 줄(번호만 있고 제목이 없는 줄)은 걷어냅니다
    while out and not str(out[-1].get("제목") or "").strip():
        out.pop()
    # NO 가 비어 있는 줄은 차례대로 채움 (첫 줄을 기준으로 이어서)
    if out:
        base = None
        for r in out:
            if r["순번"]:
                base = r["순번"]
                break
        if base is not None:
            seq = base
            for r in out:
                if not r["순번"]:
                    r["순번"] = seq
                seq = r["순번"] + 1
        else:
            for k, r in enumerate(out, 1):
                r["순번"] = k
    return out


def _norm_head(text):
    """머리글 글자 → 칸 이름 (사진이라 '소의'·'누지'처럼 비슷하게 읽혀도 알아봅니다)"""
    raw = re.sub(r"\s+", "", str(text or "")).upper()
    raw = raw.strip("_-·.。[]()<>")
    if not raw or len(raw) > 8:
        return ""
    for name, aliases in HEAD_NAMES.items():
        for al in aliases:
            if raw == al.upper():
                return name
    for name, aliases in HEAD_NAMES.items():
        for al in aliases:
            al = al.upper()
            if len(al) >= 2 and al in raw:
                return name
    # 비슷한 글자 (소의 → 소요, 누지 → 누적) — 한두 글자짜리 머리글만
    try:
        from difflib import SequenceMatcher
        best, score = "", 0.0
        for name, aliases in HEAD_NAMES.items():
            for al in aliases:
                al = al.upper()
                if len(al) != len(raw):
                    continue                  # 길이가 다르면 딴 칸 이름일 수 있음
                r = SequenceMatcher(None, raw, al).ratio()
                if r > score:
                    best, score = name, r
        if score >= 0.5:
            return best
    except Exception:
        pass
    return ""


def _fix_columns(cols, xs, ncol):
    """머리글을 다 못 읽어도 칸을 정합니다 (인쇄된 큐시트의 차례를 그대로 이용)

    · NO·소요·누적 은 왼쪽부터 첫 세 칸(좁은 칸)입니다.
    · 제목 은 가장 넓은 칸, VIDEO·AUDIO 는 그 바로 오른쪽 두 칸입니다.
    """
    cols = dict(cols or {})
    widths = [xs[c + 1] - xs[c] for c in range(ncol)]
    used = set(cols.values())
    order = ["NO", "소요", "누적"]
    for name in order:
        if name in cols:
            continue
        want = order.index(name)
        cand = [c for c in range(ncol) if c not in used]
        if not cand:
            continue
        pick = None
        for c in cand:
            if abs(c - want) <= 1 and widths[c] <= widths[max(range(ncol),
                                                           key=lambda k: widths[k])] * 0.6:
                pick = c
                break
        if pick is None:
            continue
        cols[name] = pick
        used.add(pick)
    if "제목" not in cols and ncol:
        cand = [c for c in range(ncol) if c not in used]
        if cand:
            widest = max(cand, key=lambda c: widths[c])
            cols["제목"] = widest
            used.add(widest)
    for name in ("VIDEO", "AUDIO"):
        if name in cols or "제목" not in cols:
            continue
        nxt = cols["제목"] + 1 + (1 if name == "AUDIO" else 0)
        if nxt < ncol and nxt not in used:
            cols[name] = nxt
            used.add(nxt)
    return cols


def map_columns(header_texts):
    """머리글 칸 글자들 → {칸이름: 칸번호} ('제'·'목' 이 갈라져 읽혀도 합칩니다)"""
    got = {}
    for j, text in enumerate(header_texts or []):
        name = _norm_head(text)
        if not name:
            continue
        # '제' 와 '목' 이 따로 → 둘 다 '제목' 이지만 이미 있으면 건너뜀
        if name in got:
            continue
        got[name] = j
    return got


def _looks_like_header(texts):
    """이 줄이 머리글 줄인가 (NO·소요·누적·제목 중 둘 이상)"""
    names = {_norm_head(t) for t in texts or [] if str(t or "").strip()}
    return len(names & {"NO", "소요", "누적", "제목"}) >= 2


def _header_columns_by_pos(lines):
    """머리글 글자 상자들 → {칸이름: (중심x, x0, x1)} — 줄을 못 찾았을 때 쓰는 길"""
    got = {}
    for _t, x0, y0, x1, y1, _s in lines:
        name = _norm_head(_t)
        if not name:
            continue
        cx = (x0 + x1) / 2.0
        if name in got:
            gx0, gx1 = got[name][1], got[name][2]
            if min(abs(cx - got[name][0]), 1e9) > 40:      # 다른 칸의 같은 이름?
                continue
            got[name] = ((got[name][0] + cx) / 2.0, min(gx0, x0), max(gx1, x1))
        else:
            got[name] = (cx, x0, x1)
    return got


def rows_from_lines(lines, band_tol=None):
    """글자 상자들 → 큐시트 행 (표 줄을 못 찾았을 때의 안전망)

    y 로 줄을 묶고, 머리글의 x 위치로 칸을 나눕니다. 사진이 조금 기울었거나
    표 일부가 잘려 줄이 안 보여도 이 길로 읽습니다.
    """
    if not lines:
        return [], {}
    heads = _header_columns_by_pos(lines)
    hy = None
    for _t, _x0, y0, _x1, y1, _s in lines:
        pass
    # 머리글 줄 y — NO/소요/누적 이 같은 줄에 있는 y
    cand = [ln for ln in lines if _norm_head(ln[0]) in ("NO", "소요", "누적", "제목")]
    if cand:
        ys = sorted((ln[2] + ln[4]) / 2.0 for ln in cand)
        hy = ys[len(ys) // 2]
    if hy is None or len(heads) < 2:
        return [], {}
    body = [ln for ln in lines if (ln[2] + ln[4]) / 2.0 > hy + 8]
    if not body:
        return [], {}
    hs = [ln[4] - ln[2] for ln in body]
    med_h = sorted(hs)[len(hs) // 2] if hs else 20
    tol = float(band_tol or max(10.0, med_h * 0.55))
    groups = []
    for ln in sorted(body, key=lambda r: (r[2] + r[4]) / 2.0):
        cy = (ln[2] + ln[4]) / 2.0
        if groups and abs(cy - groups[-1]["cy"]) <= tol:
            groups[-1]["items"].append(ln)
            groups[-1]["cy"] = sum((x[2] + x[4]) / 2.0 for x in groups[-1]["items"]) / len(groups[-1]["items"])
        else:
            groups.append({"cy": cy, "items": [ln]})
    # 칸 경계 — 머리글 중심의 가운데, 제목 칸은 옆 칸 끝을 씁니다 (넓어서)
    order = [(n, heads[n][0]) for n in ("NO", "소요", "누적", "제목", "VIDEO", "AUDIO")
             if n in heads]
    order.sort(key=lambda x: x[1])
    col_of = {}
    for k, (name, cx) in enumerate(order):
        left = 0.0 if k == 0 else (order[k - 1][1] + cx) / 2.0
        right = 10 ** 9 if k == len(order) - 1 else (cx + order[k + 1][1]) / 2.0
        col_of[name] = (left, right)
    out = []
    for g in groups:
        row = {}
        for name, (left, right) in col_of.items():
            got = [x for x in g["items"] if left <= (x[1] + x[3]) / 2.0 < right]
            row[name] = " ".join(x[0] for x in got).strip()
        if not str(row.get("NO") or "").strip() and not str(row.get("제목") or "").strip():
            continue
        out.append(row)
    return out, heads


# ---------------------------------------------------------------- 사진 → 구간 목록
def cue_rows_from_image(path, progress=None, base=None, should_stop=None):
    """큐시트 사진 → (행 목록, 안내정보) — OCR 로 표를 읽습니다

    돌려주는 값: ([{순번,제목,구분,배지,길이,누적}], {'뉴스','날짜','프로그램','사진','읽은줄'})
    """
    if not has_ocr():
        # 묶인 앱이면 다시 설치해야 하고, 소스 실행이면 지금 받을 수 있습니다 (v2.1.6)
        try:
            import bootstrap as bi
            bi.install_ocr(progress or (lambda m: None))
        except Exception as e:
            raise RuntimeError("OCR 라이브러리(rapidocr)가 없습니다 — 프로그램을 다시 설치해 "
                               f"주세요 ({e})")
        if not has_ocr():
            raise RuntimeError("OCR 라이브러리(rapidocr)가 없습니다 — 프로그램을 다시 설치해 주세요")
    eng = engine(base)
    if eng is None:
        if progress:
            progress("한국어 인식 모델을 받습니다 (처음 한 번만, 약 23MB)")
        download_models(progress=progress, should_stop=should_stop, base=base)
        _reset_engine()
        eng = engine(base)
    if eng is None:
        raise RuntimeError("한국어 인식 모델을 준비하지 못했습니다 — 인터넷 연결을 확인해 주세요")
    if progress:
        progress("사진을 펴는 중…")
    img = load_image(path)
    img, ang = _deskew(img)
    if progress and ang:
        progress(f"기울기 {ang:+.1f}도 보정")
    xs, ys = detect_grid(img)
    rows, info = [], {}
    if progress:
        progress(f"표 줄 {len(xs)}개·{len(ys)}개를 찾았습니다" if xs else
                 "표 줄을 찾지 못해 글자 위치로 읽습니다")
    if xs and ys:
        rows, info = _read_by_grid(eng, img, xs, ys, progress=progress)
    if not rows:
        if progress:
            progress("글자 상자로 표를 다시 맞춥니다…")
        lines = _page_lines(eng, img, progress=progress)
        raw, heads = rows_from_lines(lines)
        if not raw:
            raise RuntimeError("사진에서 큐시트 표를 찾지 못했습니다 — 표가 크게 나온 사진으로 "
                               "다시 해보거나 [📂 파일 불러오기]로 XML·JSON 을 써 주세요")
        rows = rows_from_cells([_cells_from_raw(r) for r in raw])
        info = {"읽은줄": len(lines), "칸": ",".join(sorted(heads))}
    info.setdefault("사진", str(path))
    info.setdefault("뉴스", Path(str(path)).stem)
    if not rows:
        raise RuntimeError("표는 찾았지만 읽을 줄이 없었습니다 — 사진이 흐리면 밝은 곳에서 "
                           "다시 찍어 주세요")
    if progress:
        for r in rows[:8]:
            progress(f"  · {r['순번']:>2} {mmss(r['누적'])} ({r['길이']}초) {r['제목'][:34]}")
        if len(rows) > 8:
            progress(f"  · … 모두 {len(rows)}줄")
    return rows, info


def _cells_from_raw(row):
    """줄 묶음에서 읽은 글자 → 칸 사전 (rows_from_cells 입력 모양)"""
    return {"no": row.get("NO") or "", "소요": row.get("소요") or "",
            "누적": row.get("누적") or "", "제목": row.get("제목") or "",
            "VIDEO": row.get("VIDEO") or "", "AUDIO": row.get("AUDIO") or ""}


def _read_by_grid(eng, img, xs, ys, progress=None):
    """찾은 표 줄로 칸을 만들어 읽습니다 → (행 목록, 안내정보)"""
    nrow = len(ys) - 1
    ncol = len(xs) - 1
    if nrow < 2 or ncol < 3:
        return [], {}
    lm = grid_mask(img)
    # 머리글 줄 찾기 — 첫 4줄 안에서 NO·소요·누적 이 둘 이상 읽히는 줄
    head_row = None
    head_map = {}
    for r in range(min(4, nrow)):
        boxes = [_cell_box(xs, ys, r, c) for c in range(ncol)]
        texts = [t for t, _s in read_cells(eng, img, boxes, line_mask=lm)]
        if _looks_like_header(texts):
            head_row, head_map = r, map_columns(texts)
            break
    if head_row is None:
        return [], {}
    cols = _fix_columns(head_map, xs, ncol)
    need = [n for n in ("NO", "소요", "누적", "제목") if n in cols]
    if len(need) < 3:
        return [], {}
    # 머리글 위쪽(프로그램·방송일)도 한 번 읽어 안내에 씁니다
    info = {}
    try:
        info.update(_top_info(eng, img, ys[head_row]))
    except Exception:
        pass
    if progress:
        progress(f"표를 찾았습니다 — 머리글 {head_row + 1}번째 줄")
    # ① 빈 줄을 걸러 내기 위해 NO·제목만 먼저 읽습니다 (사진 아래 빈 줄이 많음)
    quick = [n for n in ("NO", "제목") if n in cols]
    boxes, plan = [], []
    for r in range(head_row + 1, nrow):
        for name in quick:
            boxes.append(_cell_box(xs, ys, r, cols[name]))
            plan.append((r, name))
    texts = read_cells(eng, img, boxes, line_mask=lm)
    by_row = {}
    for (r, name), (text, score) in zip(plan, texts):
        row = by_row.setdefault(r, {})
        row["no" if name == "NO" else name] = text
    keep = []
    for r in sorted(by_row):
        row = by_row[r]
        if parse_no(row.get("no")) is not None or str(row.get("제목") or "").strip():
            keep.append(r)
    if not keep:
        return [], info
    if progress:
        progress(f"표에서 {len(keep)}줄을 읽었습니다")
    # ② 남은 칸(소요·누적·VIDEO·AUDIO·기자)을 그 줄들만 읽습니다
    want = [n for n in ("소요", "누적", "VIDEO", "AUDIO", "기자") if n in cols]
    boxes, plan = [], []
    for r in keep:
        for name in want:
            boxes.append(_cell_box(xs, ys, r, cols[name]))
            plan.append((r, name))
    texts = read_cells(eng, img, boxes, line_mask=lm)
    for (r, name), (text, score) in zip(plan, texts):
        by_row.setdefault(r, {})[name] = text
    raw = [by_row[r] for r in keep]
    rows = rows_from_cells(raw)
    if not rows:
        return [], info
    info.update({"읽은줄": len(keep), "칸": ",".join(quick + want)})
    return rows, info


def _top_info(eng, img, y_stop):
    """표 위쪽(프로그램 이름·방송일) 읽기 → {'뉴스','날짜'}"""
    import cv2
    out = {}
    h = img.shape[0]
    y1 = int(max(10, min(h, y_stop)))
    crop = img[0:y1, :]
    if crop.size == 0:
        return out
    try:
        res, _el = eng(crop)
    except Exception:
        return out
    texts = [str(t) for _b, t, _s in (res or [])]
    joined = " ".join(texts)
    m = re.search(r"(20\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", joined)
    if m:
        out["날짜"] = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    prog = ""
    for t in texts:
        if re.search(r"(뉴스|NEWS|뉴스데스크)", t, re.I) and len(t) <= 24:
            prog = prog or t.strip()
    if prog:
        out["뉴스"] = prog
        out["프로그램"] = prog
    return out


def mmss(sec):
    """초 → '12:34'"""
    try:
        sec = max(0, int(round(float(sec or 0))))
    except (TypeError, ValueError):
        sec = 0
    return f"{sec // 60}:{sec % 60:02d}"


def cue_items_from_image(path, types=None, skip_skip=True, progress=None, base=None,
                         should_stop=None):
    """큐시트 사진 → (구간 항목, 안내정보) — 뉴스데스크에서 불러온 것과 같은 모양"""
    rows, info = cue_rows_from_image(path, progress=progress, base=base,
                                    should_stop=should_stop)
    import newsdesk_sync as nd
    items = nd.build_items(rows, types=types, skip_skip=skip_skip)
    info = dict(info or {})
    info.setdefault("형식", "사진")
    if not items:
        raise RuntimeError("사진에서 읽은 줄에는 자를 리포트가 없습니다 — [리포트만]을 끄고 "
                           "다시 보거나 [📂 파일 불러오기]로 XML·JSON 을 써 주세요")
    return items, info


def preview_text(rows, limit=30):
    """읽은 표를 글로 (진행 기록·화면 확인용)"""
    out = [" NO  소요   누적   제목"]
    for r in (rows or [])[:limit]:
        out.append(f"{int(r.get('순번') or 0):3d}  {mmss(r.get('누적')):>6}  "
                   f"{int(r.get('길이') or 0):>4}초  {str(r.get('제목') or '')[:40]}"
                   + ("" if r.get("구분") == "리포트" else "  (" + str(r.get("구분")) + ")"))
    return "\n".join(out)
