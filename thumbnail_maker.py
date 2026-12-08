# -*- coding: utf-8 -*-
"""로컬 자동 썸네일 만들기 — 쇼츠 메이커 v1.2.2

외부 AI API 없이, 이 PC 안에서만 썸네일을 만듭니다.
  · 영상에서 흐릿하지 않은 장면(프레임)을 골라 뽑기 (ffmpeg + Pillow 선명도 점수)
  · 템플릿 17종 (뉴스 속보형 · 좌우 분할형 · 다크 그라데이션 …)
  · 제목·부제·배지 글자, 강조색, 글꼴을 바꿔 1280x720 PNG/JPG 로 저장
  · 모델 3가지 (기본 = 누끼 rembg · 선택 = 로컬 생성 AI SDXL-Turbo · 프레임만)
    — 모델은 [모델 설치] 로 이 PC 에 받습니다. 설치 전에도 프레임 추출·템플릿은 바로 됩니다.
"""
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import shorts_maker as sm

# 누끼(rembg) — 모델 세션 한 번만, 같은 사진은 지난 결과를 그대로 (v1.2.2)
_rembg_session_obj = None
_cut_cache = {}
_cut_lock = threading.Lock()

SIZE = (1280, 720)          # 유튜브 썸네일 권장 16:9

# ---------------------------------------------------------------- 템플릿
# accent — 템플릿을 처음 고를 때 같이 맞춰지는 '그 템플릿의 기본 강조색'
TEMPLATES = [
    {"id": "news_breaking", "name": "뉴스 속보형", "desc": "빨간 속보 띠 + 아래 검은 띠에 흰 제목",
     "accent": "FF2B2B"},
    {"id": "split_diag", "name": "분할화면 (대각선)", "desc": "대각선으로 사진과 색면을 나눔 — 왼쪽 제목",
     "accent": "FF2B2B"},
    {"id": "dark_gradient", "name": "다크 그라데이션", "desc": "아래로 어두워지며 노란 제목",
     "accent": "FFD400"},
    {"id": "neon_yellow", "name": "형광 노랑 강조", "desc": "검정 바탕 + 큰 노란 글씨",
     "accent": "FFD400"},
    {"id": "clean_white", "name": "화이트 클린", "desc": "흰 바탕 + 사진 액자 + 검정 글씨",
     "accent": "FF2B2B"},
    {"id": "neon_glow", "name": "네온 글로우", "desc": "남색 바탕 + 빛 번지는 제목",
     "accent": "00D1FF"},
    {"id": "cutout_pop", "name": "인물 누끼 팝업", "desc": "배경을 지운 인물을 흰 테두리로",
     "accent": "FFD400"},
    {"id": "two_split", "name": "분할화면 (2분할 VS)", "desc": "왼쪽 제목 · 오른쪽 부제 + 가운데 VS",
     "accent": "FF2B2B"},
    {"id": "timestamp", "name": "방송 타임스탬프", "desc": "아래 흰 자막 띠 + LIVE 시각",
     "accent": "FF2B2B"},
    {"id": "vlog_soft", "name": "감성 브이로그", "desc": "크림색 카드 + 부드러운 글씨",
     "accent": "FF9660"},
    {"id": "warning_stripes", "name": "경고 스트라이프", "desc": "노랑·검정 위험 줄무늬",
     "accent": "FFCD00"},
    {"id": "badge_question", "name": "배지 + 질문형", "desc": "큰 물음표 배지 + 질문 제목",
     "accent": "7C4DFF"},
    {"id": "big_number", "name": "큰 숫자형", "desc": "숫자를 크게 — 순위·개수 강조",
     "accent": "FF2B2B"},
    {"id": "minimal_center", "name": "미니멀 가운데", "desc": "사진 위 가운데 제목 + 얇은 테두리",
     "accent": "FFFFFF"},
    {"id": "news_mint_2line", "name": "뉴스 2줄 민트형",
     "desc": "왼쪽 위 남색 배지 + 아래 큰 제목 (1줄 흰색 · 2줄 민트)",
     "accent": "00F0FF"},
    {"id": "hot_issue_pip", "name": "핫이슈 PIP형",
     "desc": "노란 핫이슈 배지 + 오른쪽 위 화면 상자 + 아래 2줄 제목(2줄 노랑)",
     "accent": "FFE400"},
    {"id": "radio_bubble", "name": "라디오 말풍선형",
     "desc": "떠 있는 말풍선 태그 + 살짝 기운 큰 제목",
     "accent": "7C4DFF"},
]
# 템플릿마다 '어느 칸에 무엇을 적어야 하는지' — 화면에 그대로 보여 줍니다
#  (분할 템플릿에서 제목만 적었는데 같은 글이 두 번 나오던 문제를 없앤 뒤의 안내)
TEMPLATE_HINTS = {
    "news_breaking": "배지 = 왼쪽 위 띠 · 제목 = 아래 큰 글씨 · 부제 = 맨 아래 한 줄",
    "split_diag": "제목 = 왼쪽 색면 · 부제 = 아래쪽 작은 글씨 · 배지 = 왼쪽 위",
    "two_split": "제목 = 왼쪽 · 부제 = 오른쪽. 부제를 비우면 오른쪽은 사진만 보입니다(같은 글 두 번 없음)",
    "dark_gradient": "제목 = 아래 노란 큰 글씨 · 부제 = 그 아래 작은 글씨",
    "neon_yellow": "제목 = 왼쪽 큰 노란 글씨 · 부제 = 아래쪽",
    "clean_white": "제목 = 왼쪽 검정 글씨 · 부제 = 아래 · 사진은 오른쪽",
    "neon_glow": "제목 = 가운데 · 부제 = 맨 아래 한 줄(강조색)",
    "cutout_pop": "제목 = 왼쪽 · 부제 = 아래. [누끼 따기]를 켜면 인물이 오른쪽에 붙습니다",
    "timestamp": "제목 = 아래 흰 띠 안 · 배지 = 왼쪽 작은 글씨",
    "vlog_soft": "제목 = 아래 카드 안(1줄) · 부제 = 카드 맨 아래",
    "warning_stripes": "제목 = 가운데 큰 글씨 · 배지 = 노란 상자",
    "badge_question": "제목 = 오른쪽 큰 글씨 · 부제 = 아래 한 줄",
    "big_number": "배지에 1~999 숫자를 넣으면 크게 그려집니다 · 제목 = 왼쪽",
    "minimal_center": "제목 = 사진 가운데 · 부제 = 그 아래",
    "news_mint_2line": "배지 = 왼쪽 위 남색 상자 · 제목 2줄(2줄은 민트색) · 부제 = 배지 아래",
    "hot_issue_pip": "배지 = 노란 띠 · 제목 2줄(2줄은 노랑) · 부제 = 왼쪽 위 작게",
    "radio_bubble": "배지·부제를 쉼표로 나누면 말풍선 태그가 됩니다(최대 3개) · 제목 = 아래",
}

TEMPLATE_IDS = [t["id"] for t in TEMPLATES]
DEFAULT_TEMPLATE = TEMPLATE_IDS[0]
ACCENTS = ["FF2B2B", "FFD400", "00D1FF", "7C4DFF", "19C37D", "FF6B00", "FFFFFF"]


def template_by_id(tid):
    return next((t for t in TEMPLATES if t["id"] == tid), TEMPLATES[0])


def template_accent(tid):
    """그 템플릿의 기본 강조색 — 템플릿을 고를 때 이 색이 함께 잡힙니다"""
    return str(template_by_id(tid).get("accent") or "FF2B2B").lstrip("#").upper()


def template_hint(tid):
    return TEMPLATE_HINTS.get(str(tid), "")


def split_screen_texts(title="", subtitle="", badge=""):
    """분할 템플릿의 왼쪽·오른쪽 글 — 적은 칸만 씁니다.

    예전에는 부제가 비어 있으면 오른쪽에 제목을 또 그려, 글자를 하나만 적어도
    두 개가 나왔습니다. 이제는 비어 있으면 그쪽에 글을 그리지 않습니다.
    """
    left = str(title or "").strip()
    right = str(subtitle or "").strip()
    return left, right

# ---------------------------------------------------------------- 내 썸네일 템플릿 (v1.2.1)
# 지금 화면의 템플릿·글꼴·크기·색·배지·누끼 같은 '모양 설정'을 이름 붙여 저장해 두고,
# 다음에 템플릿 칸에서 ⭐ 이름을 누르면 그대로 다시 적용합니다.
# 윈도우 exe 폴더와 맥 ~/Documents/Shortmaker 둘 다 같은 BASE 아래에 쌓입니다.
CUSTOM_FILE = "내_썸네일_템플릿.json"
CUSTOM_STYLE_KEYS = ("template", "fontkey", "tsize", "tcol1", "tcol2", "ocol", "owidth",
                     "pip", "cutout", "format", "accent", "badge",
                     "l1_on", "l1_path", "l1_scale", "l1_pos", "l1_x", "l1_y",
                     "l2_on", "l2_path", "l2_scale", "l2_pos", "l2_x", "l2_y")
CUSTOM_MAX = 60            # 너무 많이 쌓이지 않게
CUSTOM_NAME_MAX = 40


def custom_path(base=None):
    return Path(base or sm.BASE) / CUSTOM_FILE


def clean_custom_name(name):
    """이름 다듬기 — 줄바꿈·탭 없애고 앞뒤 공백을 지우고 40자로 자름"""
    s = str(name or "").replace("\r", " ").replace("\n", " ").replace("\t", " ").strip()
    s = re.sub(r"\s+", " ", s)
    return s[:CUSTOM_NAME_MAX]


def _flag(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on", "y")


def _text(value, limit=120):
    return str(value if value is not None else "").strip()[:limit]


def normalize_custom_settings(settings):
    """저장된 설정을 지금 판에 맞게 다듬기 (없는 템플릿·깨진 값은 기본값으로)"""
    s = settings if isinstance(settings, dict) else {}
    tpl = str(s.get("template") or DEFAULT_TEMPLATE)
    out = {
        "template": tpl if tpl in TEMPLATE_IDS else DEFAULT_TEMPLATE,
        "fontkey": _text(s.get("fontkey"), 80),
        "tsize": _text(s.get("tsize"), 12),
        "tcol1": _text(s.get("tcol1"), 12).lstrip("#"),
        "tcol2": _text(s.get("tcol2"), 12).lstrip("#"),
        "ocol": _text(s.get("ocol"), 12).lstrip("#"),
        "owidth": _text(s.get("owidth"), 6),
        "pip": _flag(s.get("pip", True)),
        "cutout": _flag(s.get("cutout", False)),
        "format": ("JPG" if _text(s.get("format"), 6).upper() == "JPG" else "PNG"),
        "accent": (_text(s.get("accent"), 12).lstrip("#") or "FF2B2B"),
        "badge": _text(s.get("badge"), 40),
    }
    for i in (1, 2):
        lg = logo_settings(i, s.get(f"l{i}_on"), s.get(f"l{i}_path"), s.get(f"l{i}_scale"),
                           s.get(f"l{i}_pos"), s.get(f"l{i}_x"), s.get(f"l{i}_y"))
        out.update({f"l{i}_on": lg["on"], f"l{i}_path": lg["path"],
                    f"l{i}_scale": ("%g" % lg["scale"]), f"l{i}_pos": lg["pos"],
                    f"l{i}_x": ("%g" % lg["dx"]), f"l{i}_y": ("%g" % lg["dy"])})
    return out


def load_custom_templates(base=None):
    """저장해 둔 내 템플릿 목록 — [{'name','saved','settings'}] (깨진 파일이면 빈 목록)"""
    p = custom_path(base)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out, seen = [], set()
    for e in items:
        if not isinstance(e, dict):
            continue
        name = clean_custom_name(e.get("name"))
        if not name or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "saved": _text(e.get("saved"), 20),
                    "settings": normalize_custom_settings(e.get("settings"))})
        if len(out) >= CUSTOM_MAX:
            break
    return out


def _write_custom(items, base=None):
    p = custom_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "items": items}
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def custom_by_name(name, base=None):
    want = clean_custom_name(name)
    return next((e for e in load_custom_templates(base) if e["name"] == want), None)


def save_custom_template(name, settings, base=None):
    """이름 붙여 저장 — 같은 이름이면 덮어씁니다. 저장한 항목을 돌려줍니다."""
    name = clean_custom_name(name)
    if not name:
        raise ValueError("템플릿 이름을 적어 주세요.")
    items = load_custom_templates(base)
    entry = {"name": name, "saved": time.strftime("%Y-%m-%d %H:%M"),
             "settings": normalize_custom_settings(settings)}
    items = [e for e in items if e["name"] != name]
    items.insert(0, entry)
    _write_custom(items[:CUSTOM_MAX], base)
    return entry


def delete_custom_template(name, base=None):
    """저장한 내 템플릿 지우기 — 지웠으면 True"""
    want = clean_custom_name(name)
    items = load_custom_templates(base)
    left = [e for e in items if e["name"] != want]
    if len(left) == len(items):
        return False
    _write_custom(left, base)
    return True

# ---------------------------------------------------------------- 모델
MODELS = [
    {"key": "rembg", "order": 1, "name": "누끼 모델 (rembg · ONNX u2net/isnet)",
     "size": "약 170MB", "default": True,
     "desc": "사람·사물의 배경을 지워 썸네일에 붙입니다. 설치 전에도 프레임 추출과 템플릿 17종은 바로 됩니다.",
     "packages": ["rembg[cli]", "onnxruntime"]},
    {"key": "sdxl", "order": 2, "name": "로컬 이미지 생성 AI (SDXL-Turbo)",
     "size": "약 7GB (모델 포함)", "default": False,
     "desc": "글(prompt)로 배경 그림을 이 PC 안에서 만듭니다. NVIDIA GPU 또는 맥 Apple Silicon(Apple GPU·MPS)에서 빠르고, 그것도 없으면 아주 느립니다.",
     "packages": ["diffusers", "transformers", "accelerate", "safetensors", "torch"]},
    {"key": "none", "order": 3, "name": "기본 프레임 추출만 (추가 모델 없음)",
     "size": "0MB", "default": False,
     "desc": "영상에서 장면만 골라 씁니다. 설치할 것이 없습니다.",
     "packages": []},
]
MODEL_KEYS = [m["key"] for m in MODELS]


def model_by_key(key):
    return next((m for m in MODELS if m["key"] == key), MODELS[0])


def model_dir(base=None):
    return Path(base or sm.BASE) / "모델"


def model_config_path(base=None):
    return model_dir(base) / "설정.json"


def read_model_config(base=None):
    p = model_config_path(base)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        key = str(data.get("모델") or "rembg")
    except Exception:
        key = str(sm.load_settings().get("썸네일모델") or "rembg")
    return key if key in MODEL_KEYS else "rembg"


def save_model_choice(key, base=None):
    key = key if key in MODEL_KEYS else "rembg"
    d = model_dir(base)
    d.mkdir(parents=True, exist_ok=True)
    p = model_config_path(base)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        data = {}
    data.update({"모델": key, "고른때": time.strftime("%Y-%m-%d %H:%M")})
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return key


def _importable(mod):
    import importlib.util
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


def model_status():
    """{'rembg': bool, 'sdxl': bool, 'none': True, 'selected': key}"""
    return {"rembg": _importable("rembg"), "sdxl": _importable("diffusers") and _importable("torch"),
            "none": True, "selected": read_model_config()}


def install_command(key):
    """[모델 설치] 가 실행할 명령 (pip install …) — 테스트·안내에 같이 씁니다"""
    m = model_by_key(key)
    if not m["packages"]:
        return []
    return [sys.executable or "python", "-m", "pip", "install", *m["packages"]]


def install_model(key, runner=None, progress=None, base=None):
    """이 PC 에 모델을 받습니다. runner(명령, ...) 로 실제 실행을 바꿔 끼울 수 있습니다.
    돌려주는 값 {'ok', 'key', 'code', 'output', 'error'}"""
    cmd = install_command(key)
    if not cmd:
        return {"ok": True, "key": key, "code": 0, "output": "설치할 것이 없습니다.", "error": ""}
    if progress:
        progress(f"설치 명령: {' '.join(cmd)}")
    runner = runner or subprocess.run
    try:
        r = runner(cmd, capture_output=True, text=True, timeout=60 * 60)
        out = ((r.stdout or "") + (r.stderr or ""))[-4000:]
        ok = getattr(r, "returncode", 1) == 0
        if progress:
            progress("설치 완료" if ok else f"설치 실패 (종료 코드 {getattr(r, 'returncode', '?')})")
        if ok:
            save_model_choice(key, base)
        return {"ok": ok, "key": key, "code": getattr(r, "returncode", 1), "output": out,
                "error": "" if ok else out[-800:]}
    except Exception as e:
        return {"ok": False, "key": key, "code": -1, "output": "", "error": str(e)}


# ---------------------------------------------------------------- 프레임 추출
def _score(im):
    """선명도(윤곽 변화) + 밝기 적정도 — 흐린 장면·새까만 장면을 걸러 냄"""
    from PIL import Image, ImageFilter, ImageStat
    g = im.convert("L").resize((480, max(1, int(480 * im.height / max(1, im.width)))), Image.BILINEAR)
    edges = g.filter(ImageFilter.FIND_EDGES)
    sharp = ImageStat.Stat(edges).var[0]
    mean = ImageStat.Stat(g).mean[0]
    exposure = 1.0 - min(1.0, abs(mean - 128) / 128.0)
    return sharp * (0.35 + 0.65 * exposure), sharp, mean


def frame_score(path):
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        score, sharp, mean = _score(im)
    return {"score": round(score, 2), "sharpness": round(sharp, 2), "brightness": round(mean, 1)}


def extract_candidates(ffmpeg, ffprobe, video, count=9, out_dir=None, duration=None, progress=None):
    """영상에서 후보 장면을 count 개 뽑아 선명한 순서로 돌려줍니다.
    [{'path','time','score','sharpness','brightness'}, …]"""
    video = Path(video)
    out_dir = Path(out_dir or (sm.BASE / "썸네일_후보"))
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = duration or sm.video_duration(ffprobe, video) or 0
    if not dur:
        raise ValueError("영상 길이를 알 수 없습니다.")
    n = max(4, min(24, int(count) * 2))
    lo, hi = dur * 0.04, max(dur * 0.05, dur * 0.96)
    times = [lo + (hi - lo) * i / max(1, n - 1) for i in range(n)]
    made = []
    for i, t in enumerate(times):
        p = out_dir / f"frame_{i:02d}.png"
        r = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
                            "-i", str(video), "-frames:v", "1", str(p)],
                           capture_output=True, creationflags=sm.NOWIN)
        if r.returncode == 0 and p.exists():
            info = frame_score(p)
            info.update(path=str(p), time=round(t, 2))
            made.append(info)
        if progress:
            progress(f"장면 {i + 1}/{len(times)}")
    made.sort(key=lambda d: d["score"], reverse=True)
    return made[:max(1, int(count))]


def suggest_text(chunks, fallback=""):
    """음성 인식 자막에서 제목·부제 후보를 고름 (가장 긴 줄 → 제목)"""
    texts = [str(c[2]).strip() for c in (chunks or []) if len(c) > 2 and str(c[2]).strip()]
    texts = [re.sub(r"\s+", " ", t) for t in texts]
    if not texts:
        return (fallback or "제목을 적어 주세요")[:40], ""
    texts.sort(key=len, reverse=True)
    title = texts[0][:40]
    sub = texts[1][:40] if len(texts) > 1 else ""
    return title, sub


# ---------------------------------------------------------------- 그리기 도구
def _font(path=None, size=80):
    return sm._pil_font(path, size, korean=True)


def _hex(c, fallback=(0, 0, 0)):
    return sm._rgb(c, fallback)


def _wrap(draw, text, font, max_w):
    """띄어쓰기 기준 줄바꿈 (한글은 글자 단위로도)"""
    text = str(text or "").strip()
    if not text:
        return []
    lines, cur = [], ""
    for word in re.split(r"(\s+)", text):
        if not word:
            continue
        trial = cur + word
        if draw.textlength(trial, font=font) <= max_w or not cur.strip():
            cur = trial
            continue
        lines.append(cur.strip())
        cur = word.lstrip()
    if cur.strip():
        lines.append(cur.strip())
    return lines


def _too_wide(draw, lines, font, max_w):
    return any(draw.textlength(line, font=font) > max_w * 1.02 for line in lines)


def _ellipsize(draw, text, font, max_w):
    """폭을 넘으면 끝을 … 로 줄임 (글자가 화면 밖으로 잘려 나가는 일 없이)"""
    text = str(text or "")
    if draw.textlength(text, font=font) <= max_w:
        return text
    t = text
    while t and draw.textlength(t + "…", font=font) > max_w:
        t = t[:-1]
    return (t.rstrip() + "…") if t.strip() else "…"


def _fit(draw, text, path, max_w, size, max_lines=2, min_size=22):
    """(font, lines, size) — 폭·줄 수에 맞게 글자 크기를 줄여 가며

    v1.2.2 — 글자가 너무 길면 줄 수·폭을 넘기 전에 … 로 줄입니다(조용히 잘려 나가지 않게).
    """
    size = max(int(min_size), int(size))
    while size > min_size:
        f = _font(path, size)
        lines = _wrap(draw, text, f, max_w)
        if len(lines) <= max_lines and not _too_wide(draw, lines, f, max_w):
            return f, lines, size
        size = int(size * 0.9)
    f = _font(path, min_size)
    lines = _wrap(draw, text, f, max_w)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(draw, lines[-1] + " …", f, max_w)
    lines = [_ellipsize(draw, line, f, max_w) for line in lines]
    return f, lines, min_size


def _num(v, default=0.0):
    try:
        return float(str(v).strip().replace("%", ""))
    except (TypeError, ValueError):
        return float(default)


def _as_rgb(c, fallback=(255, 255, 255)):
    """'#00F0FF' · '00F0FF' · (0,240,255) → (r,g,b)"""
    if isinstance(c, (tuple, list)) and len(c) >= 3:
        return tuple(int(max(0, min(255, v))) for v in c[:3])
    if not str(c or "").strip():
        return fallback
    return sm._rgb(str(c).strip().lstrip("#"), fallback)


def split_title_lines(text, max_lines=2):
    """긴 제목 → 사람이 읽기 좋은 두 줄 (v1.5.1)

    화면에서 1줄·2줄을 직접 적는 것이 가장 좋지만, 자동 썸네일(구간 제목)처럼
    한 줄로 들어오는 제목은 **가운데에 가까운 띄어쓰기**에서 나눠 두 줄로 만듭니다.
    낱말 하나가 너무 길면 글자 중간에서 나눕니다.
    """
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return []
    if "\n" in str(text or ""):
        rows = [r.strip() for r in str(text).splitlines() if r.strip()]
        return rows[:max_lines]
    if max_lines <= 1:
        return [t]
    half = len(t) / 2.0
    best = None
    for m in re.finditer(r"\s+", t):
        d = abs(m.start() - half)
        if best is None or d < best[0]:
            best = (d, m.start())
    if best is None:
        if len(t) <= 12:                   # 띄어쓰기가 없어도 짧으면 한 줄 그대로
            return [t]
        cut = int(round(half))
        return [t[:cut], t[cut:]][:max_lines]
    cut = best[1]
    return [t[:cut].strip(), t[cut:].strip()][:max_lines]


def _fit_lines(draw, lines, path, max_w, size, min_size=22):
    """정해진 줄들 → (font, lines, size) — 두 줄이 **모두** 폭 안에 들어오게 크기를 줄입니다

    한 줄만 길어서 넘치는 일이 없게, 두 줄 중 가장 긴 줄을 기준으로 맞춥니다.
    (v1.5.1 — 제목 1줄·2줄을 따로 적었을 때 그대로 두 줄로 그립니다)
    """
    rows = [str(x or "").strip() for x in lines or [] if str(x or "").strip()]
    size = max(int(min_size), int(size))
    while size > min_size:
        f = _font(path, size)
        if all(draw.textlength(ln, font=f) <= max_w for ln in rows):
            return f, rows, size
        size = int(size * 0.92)
    f = _font(path, min_size)
    rows = [_ellipsize(draw, ln, f, max_w) for ln in rows]
    return f, rows, min_size


def _title(draw, ctx, xy, max_w, size, color, anchor_left=True, max_lines=2,
           stroke=0, stroke_fill=(0, 0, 0), line_gap=1.12, color2=None):
    """제목 그리기 — 화면에서 고른 글자 색(1줄/2줄)·외곽선·크기가 그대로 반영됩니다.
    ctx 에 c1 / c2 / stroke / stroke_fill / tscale 이 있으면 그 값이 우선입니다.

    v1.5.1 — ctx['title_lines'] 가 있으면(화면에서 1줄·2줄을 따로 적은 경우) **그 줄 그대로**
    그립니다. 글자가 넘치면 두 줄이 함께 작아지고, 그래도 넘치면 … 로 줄입니다.
    """
    text = str(ctx.get("title") or "")
    lines_in = [str(x).strip() for x in (ctx.get("title_lines") or []) if str(x or "").strip()]
    if not text.strip() and not lines_in:
        return int(xy[1])
    scale = float(ctx.get("tscale") or 1.0)
    size = max(12, int(round(int(size) * scale)))
    if lines_in:
        font, lines, size = _fit_lines(draw, lines_in[:max_lines], ctx.get("font"), max_w, size)
    else:
        font, lines, size = _fit(draw, text, ctx.get("font"), max_w, size, max_lines)
    c1 = ctx.get("c1") or _as_rgb(color)
    c2 = ctx.get("c2") or (_as_rgb(color2) if color2 else c1)
    sw = ctx.get("stroke")
    sw = int(stroke if sw is None else sw)
    sf = ctx.get("stroke_fill") or stroke_fill
    y = int(xy[1])
    for i, line in enumerate(lines):
        draw.text((xy[0], y), line, font=font, fill=(c1 if i == 0 else c2),
                  anchor=("la" if anchor_left else "ma"), stroke_width=sw, stroke_fill=sf)
        y += int(size * line_gap)
    return y


def _text_block(draw, text, path, xy, max_w, size, color, anchor_left=True, max_lines=2,
                stroke=0, stroke_fill=(0, 0, 0), line_gap=1.12):
    """왼쪽(또는 가운데) 기준으로 여러 줄 글자. 마지막 줄 아래 y 를 돌려줌"""
    if not str(text or "").strip():
        return xy[1]
    font, lines, size = _fit(draw, text, path, max_w, size, max_lines)
    lh = int(size * line_gap)
    y = int(xy[1])
    for line in lines:
        if anchor_left:
            draw.text((xy[0], y), line, font=font, fill=color, anchor="la",
                      stroke_width=stroke, stroke_fill=stroke_fill)
        else:
            draw.text((xy[0], y), line, font=font, fill=color, anchor="ma",
                      stroke_width=stroke, stroke_fill=stroke_fill)
        y += lh
    return y


def _measure(draw, text, path, max_w, size, max_lines=2):
    font, lines, size = _fit(draw, text, path, max_w, size, max_lines)
    return font, lines, size, int(size * 1.12) * len(lines)


def fit_size(w, h, max_w, max_h):
    """그림 크기 (w,h) → (max_w,max_h) 안에 비율 그대로 들어가는 크기 (v1.4.9)

    미리보기 칸에 썸네일을 넣을 때, 세로 그림을 가로 칸에 밀어 넣어 찌그러뜨리지
    않도록 크기를 계산합니다. 아주 작은 값도 1px 아래로 내려가지 않습니다.
    """
    try:
        w, h = float(w), float(h)
        max_w, max_h = float(max_w), float(max_h)
    except (TypeError, ValueError):
        return (max(1, int(max_w)), max(1, int(max_h)))
    if w <= 0 or h <= 0 or max_w <= 0 or max_h <= 0:
        return (max(1, int(max_w)), max(1, int(max_h)))
    k = min(max_w / w, max_h / h)
    return (max(1, int(round(w * k))), max(1, int(round(h * k))))


def _contain_with_blur(im, W, H, blur=28):
    """그림 전체를 비율 그대로 W×H 안에 넣고, 남는 자리는 **같은 그림을 흐리게** 채움 (v1.4.9)

    세로 영상(9:16)을 16:9 썸네일로 만들 때 예전에는 가운데만 잘라 내(cover)
    화면이 잘렸습니다. 이제는 잘라 내지 않고, 남는 자리를 흐린 배경으로 채웁니다.
    """
    from PIL import Image, ImageFilter
    W, H = max(1, int(W)), max(1, int(H))
    src = im.convert("RGB")
    base = cover_resize_safe(src, W, H)
    try:
        base = base.filter(ImageFilter.GaussianBlur(max(2, int(blur))))
        base = Image.eval(base, lambda v: int(v * 0.82))
    except Exception:
        pass
    k = min(W / max(1, src.width), H / max(1, src.height))
    tw, th = max(1, int(round(src.width * k))), max(1, int(round(src.height * k)))
    fg = src.resize((tw, th), Image.LANCZOS)
    base.paste(fg, ((W - tw) // 2, (H - th) // 2))
    return base


def cover_resize_safe(im, W, H):
    try:
        return sm.cover_resize(im, W, H)
    except Exception:
        from PIL import Image
        try:
            return im.convert("RGB").resize((max(1, W), max(1, H)), Image.LANCZOS)
        except Exception:
            return Image.new("RGB", (max(1, W), max(1, H)), (22, 26, 34))


def _cover(im, W, H):
    """비율을 지키며 WxH 를 꽉 채워 자름 (깨진 그림·너무 작은 그림도 안전하게)"""
    from PIL import Image
    W, H = max(1, int(W)), max(1, int(H))
    try:
        return sm.cover_resize(im.convert("RGB"), W, H)
    except Exception as e:
        sm.log(f"  ※ 그림을 {W}x{H} 로 맞추지 못했습니다 — 단순 축소로 대신합니다: {e}")
        try:
            return im.convert("RGB").resize((W, H), Image.LANCZOS)
        except Exception:
            return Image.new("RGB", (W, H), (28, 30, 38))


def _gradient(size, top, bottom):
    from PIL import Image
    w, h = size
    g = Image.new("RGB", (1, h))
    for y in range(h):
        k = y / max(1, h - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
    return g.resize((w, h), Image.BILINEAR)


def _overlay_gradient(canvas, top_alpha, bottom_alpha, color=(0, 0, 0)):
    from PIL import Image
    w, h = canvas.size
    mask = Image.new("L", (1, h))
    for y in range(h):
        k = y / max(1, h - 1)
        mask.putpixel((0, y), max(0, min(255, int(top_alpha + (bottom_alpha - top_alpha) * k))))
    mask = mask.resize((w, h))
    layer = Image.new("RGB", (w, h), color)
    canvas.paste(layer, (0, 0), mask)


def _rounded(canvas, box, radius, fill, outline=None, width=1):
    from PIL import ImageDraw
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _diag_stripes(canvas, height, color_a, color_b, step=48):
    from PIL import ImageDraw
    w = canvas.width
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, w, height], fill=color_a)
    for x in range(-height, w + height, step * 2):
        d.polygon([(x, height), (x + step, height), (x + step + height, 0), (x + height, 0)], fill=color_b)


def _photo(image, cutout=None, tie="right"):
    """사진(또는 누끼) — 없거나 열 수 없으면 None(템플릿이 색 바탕으로 대신 그림)"""
    from PIL import Image
    if cutout is not None:
        return cutout.convert("RGBA")
    if image is None:
        return None
    if isinstance(image, Image.Image):
        return image.convert("RGB")
    p = Path(str(image))
    if not p.is_file():
        return None
    try:
        with Image.open(p) as im:
            return im.convert("RGB")
    except Exception as e:
        sm.log(f"  ※ 사진을 열지 못했습니다({p.name}): {e}")
        return None


def cutout_subject(image, base=None):
    """rembg 로 인물·사물 배경 지우기. 모델이 없으면 None

    v1.2.2 — 모델(세션)을 한 번만 만들어 계속 쓰고, 같은 사진은 지난 결과를 그대로 씁니다.
    (예전에는 부를 때마다 모델을 새로 불러와 수 초씩 걸렸습니다)
    """
    if not _importable("rembg"):
        return None
    from PIL import Image
    key = None
    if not isinstance(image, Image.Image):
        try:
            st = os.stat(str(image))
            key = (str(image), int(st.st_size), int(st.st_mtime_ns))
        except OSError:
            key = None
        if key is not None:
            with _cut_lock:
                hit = _cut_cache.get(key)
            if hit is not None:
                return hit
    try:
        from rembg import remove
        im = image if isinstance(image, Image.Image) else Image.open(image)
        out = remove(im.convert("RGBA"), session=_rembg_session())
        out = out if isinstance(out, Image.Image) else None
    except Exception as e:
        sm.log(f"  누끼를 따지 못했습니다: {e}")
        return None
    if key is not None and out is not None:
        with _cut_lock:
            if len(_cut_cache) > 8:
                _cut_cache.clear()
            _cut_cache[key] = out
    return out


def _rembg_session():
    """rembg 모델 세션 — 처음 한 번만 만듭니다 (재사용하면 호출마다 모델을 다시 안 읽음)"""
    global _rembg_session_obj
    with _cut_lock:
        if _rembg_session_obj is None:
            from rembg import new_session
            _rembg_session_obj = new_session()
        return _rembg_session_obj


def _cutout_white_edge(cut, width=8):
    """누끼 인물 둘레에 흰 테두리 (테두리 안쪽만 남겨 사진과 자연스럽게)"""
    from PIL import Image, ImageFilter
    a = cut.split()[-1]
    grown = a.filter(ImageFilter.MaxFilter(width * 2 + 1))
    edge = Image.new("RGBA", cut.size, (255, 255, 255, 255))
    edge.putalpha(grown)
    out = Image.new("RGBA", cut.size, (0, 0, 0, 0))
    out.alpha_composite(edge)
    out.alpha_composite(cut)
    return out


# ---------------------------------------------------------------- 템플릿 17종
def _t_news(canvas, ctx):
    from PIL import ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (30, 40, 70), (10, 12, 20)), (0, 0))
    _overlay_gradient(canvas, 0, 235)
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 43, 43))
    d.polygon([(0, 0), (470, 0), (400, 110), (0, 110)], fill=acc)
    bf = _font(ctx["font"], 54)
    d.text((40, 26), ctx["badge"] or "속보", font=bf, fill=(255, 255, 255), anchor="la")
    d.rectangle([72, h - 268, 84, h - 58], fill=acc)
    _title(d, ctx, (116, h - 292), w - 200, 104, (255, 255, 255),
                stroke=6, max_lines=2)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (116, h - 74), w - 220, 40, (225, 230, 240),
                    max_lines=1)


def _t_split(canvas, ctx):
    """분할화면 (대각선) — 오른쪽 사진 · 왼쪽 색면에 제목. 적은 칸에만 글을 그림"""
    from PIL import Image, ImageDraw
    w, h = canvas.size
    acc = _hex(ctx["accent"], (255, 43, 43))
    canvas.paste(Image.new("RGB", (w, h), tuple(max(0, c // 3) for c in acc)), (0, 0))
    if ctx["photo"]:
        photo = _cover(ctx["photo"], w, h)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).polygon([(int(w * 0.34), 0), (w, 0), (w, h), (int(w * 0.20), h)], fill=255)
        canvas.paste(photo, (0, 0), mask)
    d = ImageDraw.Draw(canvas)
    d.polygon([(int(w * 0.34), 0), (int(w * 0.36), 0), (int(w * 0.22), h), (int(w * 0.20), h)], fill=acc)
    if str(ctx["badge"] or "").strip():
        d.text((64, 50), ctx["badge"].strip(), font=_font(ctx["font"], 42), fill=(255, 255, 255))
    _title(d, ctx, (64, 190), int(w * 0.30), 96, (255, 255, 255),
                stroke=5, max_lines=3)
    if ctx["subtitle"]:
        # 부제는 대각선 아래쪽 빈 자리에만 — 제목과 같은 글을 다시 그리지 않는다
        _text_block(d, ctx["subtitle"], ctx["font"], (64, h - 120), int(w * 0.5), 38,
                    (255, 255, 255), max_lines=2, stroke=4)


def _t_dark(canvas, ctx):
    from PIL import ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (60, 30, 80), (8, 8, 12)), (0, 0))
    _overlay_gradient(canvas, 20, 248)
    d = ImageDraw.Draw(canvas)
    d.rectangle([68, h - 300, 78, h - 60], fill=_hex(ctx["accent"], (255, 212, 0)))
    _title(d, ctx, (104, h - 320), w - 190, 110,
           _hex(ctx["accent"], (255, 212, 0)) if ctx["accent_yellow"] else (255, 255, 255),
           stroke=6, max_lines=2)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (104, h - 92), w - 220, 40, (215, 220, 230), max_lines=1)


def _t_neon_yellow(canvas, ctx):
    from PIL import Image, ImageDraw
    w, h = canvas.size
    canvas.paste(Image.new("RGB", (w, h), (10, 10, 12)), (0, 0))
    if ctx["photo"]:
        pw = int(w * 0.52)
        ph = int(h * 0.92)
        canvas.paste(_cover(ctx["photo"], pw, ph), (w - pw, h - ph))
        _overlay_gradient(canvas, 0, 0)
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 212, 0))
    d.rectangle([0, 0, 18, h], fill=acc)
    d.text((70, 54), ctx["badge"] or "BEST", font=_font(ctx["font"], 44), fill=acc)
    _title(d, ctx, (66, 160), int(w * 0.46), 138, acc,
                stroke=9, stroke_fill=(0, 0, 0), max_lines=3)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (70, h - 116), int(w * 0.55), 40,
                    (235, 235, 235), max_lines=2)


def _t_clean_white(canvas, ctx):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    canvas.paste(Image.new("RGB", (w, h), (250, 250, 248)), (0, 0))
    if ctx["photo"]:
        pw, ph = int(w * 0.50), int(h * 0.70)
        photo = _cover(ctx["photo"], pw, ph)
        shadow = Image.new("RGBA", (pw + 40, ph + 40), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([0, 0, pw + 20, ph + 20], radius=26, fill=(0, 0, 0, 70))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        canvas.paste(shadow, (w - pw - 34, 84), shadow)
        canvas.paste(photo, (w - pw - 54, 64))
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 43, 43))
    d.rectangle([70, 150, 250, 164], fill=acc)
    d.text((70, 190), ctx["badge"] or "NEW", font=_font(ctx["font"], 40), fill=acc)
    _title(d, ctx, (68, 250), int(w * 0.44), 100, (25, 28, 33),
                stroke=0, max_lines=3)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (70, h - 120), int(w * 0.42), 36, (95, 102, 112),
                    max_lines=2)


def _t_neon_glow(canvas, ctx):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    acc = _hex(ctx["accent"], (0, 209, 255))
    canvas.paste(_gradient((w, h), (6, 12, 34), (2, 4, 12)), (0, 0))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([int(w * 0.12), int(h * 0.30), int(w * 0.88), int(h * 0.86)], fill=acc + (110,))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    canvas.paste(glow, (0, 0), glow)
    d = ImageDraw.Draw(canvas)
    d.text((w // 2, 74), ctx["badge"] or "HOT", font=_font(ctx["font"], 42), fill=(255, 255, 255), anchor="ma")
    _title(d, ctx, (w // 2, 210), int(w * 0.86), 116, (255, 255, 255),
                anchor_left=False, stroke=0, max_lines=3)
    if ctx["subtitle"]:
        d.text((w // 2, h - 96), ctx["subtitle"], font=_font(ctx["font"], 38), fill=acc, anchor="ma")


def _t_cutout(canvas, ctx):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    acc = _hex(ctx["accent"], (255, 212, 0))
    canvas.paste(_gradient((w, h), tuple(min(255, c + 40) for c in acc), tuple(max(0, c - 80) for c in acc)), (0, 0))
    burst = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(burst)
    cx, cy = int(w * 0.70), int(h * 0.55)
    for i in range(18):
        import math as _m
        a1 = i * (2 * _m.pi / 18)
        a2 = a1 + 0.09
        r = max(w, h)
        bd.polygon([(cx, cy), (cx + r * _m.cos(a1), cy + r * _m.sin(a1)),
                    (cx + r * _m.cos(a2), cy + r * _m.sin(a2))], fill=(255, 255, 255, 38))
    canvas.paste(burst, (0, 0), burst)
    if ctx["cutout"] is not None:
        cut = ctx["cutout"].convert("RGBA")
        scale = min((h * 0.94) / cut.height, (w * 0.56) / cut.width)
        cut = cut.resize((max(2, int(cut.width * scale)), max(2, int(cut.height * scale))), Image.LANCZOS)
        cut = _cutout_white_edge(cut, max(4, int(8 * scale)))
        canvas.paste(cut, (int(w * 0.98) - cut.width, h - cut.height), cut)
    elif ctx["photo"]:
        pw = int(w * 0.46)
        canvas.paste(_cover(ctx["photo"], pw, pw), (w - pw - 70, (h - pw) // 2))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([60, 56, 60 + 210, 56 + 72], radius=16, fill=(0, 0, 0))
    d.text((72, 66), ctx["badge"] or "인물", font=_font(ctx["font"], 44), fill=(255, 255, 255))
    _title(d, ctx, (58, 190), int(w * 0.46), 104, (255, 255, 255),
                stroke=8, max_lines=3)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (62, h - 118), int(w * 0.48), 38, (20, 20, 20),
                    max_lines=2)


def _t_two_split(canvas, ctx):
    """분할화면 (2분할 VS) — 왼쪽 제목 · 오른쪽 부제

    예전에는 부제가 비어 있으면 오른쪽에 제목을 또 그려서, 글자를 하나만 적어도
    두 개처럼 보였습니다. 이제는 적은 칸에만 글을 그리고, 비어 있으면 사진만 보입니다.
    """
    from PIL import Image, ImageDraw
    w, h = canvas.size
    half = w // 2
    acc = _hex(ctx["accent"], (255, 43, 43))
    if ctx["photo"]:
        photo = _cover(ctx["photo"], w, h)
        left = photo.crop((0, 0, half, h)).convert("L").convert("RGB")
        tint = Image.new("RGB", (half, h), acc)
        left = Image.blend(left, tint, 0.45)
        canvas.paste(left, (0, 0))
        canvas.paste(photo.crop((half, 0, w, h)), (half, 0))
    else:
        canvas.paste(_gradient((half, h), (120, 20, 30), (40, 20, 30)), (0, 0))
        canvas.paste(_gradient((w - half, h), (70, 76, 92), (20, 24, 40)), (half, 0))
    d = ImageDraw.Draw(canvas)
    left_text, right_text = split_screen_texts(ctx["title"], ctx["subtitle"], ctx["badge"])
    # 아래쪽 띠 — 글자가 사진에 묻히지 않게. 글을 적은 쪽에만 깔아
    # 오른쪽에 적은 글이 없을 때 오른쪽 그림이 달라지지 않게 한다.
    bar_h = int(h * 0.30)
    if left_text or right_text:
        band = Image.new("RGB", (w, bar_h), (0, 0, 0))
        mask = Image.new("L", (1, bar_h))
        for y in range(bar_h):
            mask.putpixel((0, y), int(200 * (y / max(1, bar_h - 1))))
        mask = mask.resize((w, bar_h))
        if left_text:
            canvas.paste(band.crop((0, 0, half, bar_h)), (0, h - bar_h), mask.crop((0, 0, half, bar_h)))
        if right_text:
            canvas.paste(band.crop((half, 0, w, bar_h)), (half, h - bar_h),
                         mask.crop((half, 0, w, bar_h)))
    d = ImageDraw.Draw(canvas)
    if left_text:
        d.rectangle([40, h - bar_h + 16, 50, h - 30], fill=acc)
        _title(d, ctx, (66, h - bar_h + 6), half - 106, 84, (255, 255, 255),
               stroke=6, max_lines=2)
    if right_text:
        _text_block(d, right_text, ctx["font"], (half + 40, h - bar_h + 10), half - 80, 70,
                    (255, 255, 255), max_lines=2, stroke=6)
    elif str(ctx["badge"] or "").strip():
        # 오른쪽에 적은 글이 없으면 배지만 살짝 (제목을 베껴 그리지 않는다)
        bf = _font(ctx["font"], 34)
        bw = d.textlength(ctx["badge"].strip(), font=bf)
        d.rectangle([half + 40, 40, half + 40 + bw + 36, 40 + 58], fill=acc)
        d.text((half + 58, 69), ctx["badge"].strip(), font=bf, fill=(20, 20, 24), anchor="lm")
    # 가운데 흰 줄 + VS 배지
    d.rectangle([half - 3, 0, half + 3, h], fill=(255, 255, 255))
    r = 76
    d.ellipse([half - r, h // 2 - r, half + r, h // 2 + r], fill=(255, 255, 255), outline=(0, 0, 0), width=4)
    d.text((half, h // 2 - 6), "VS", font=_font(ctx["font"], 62), fill=acc, anchor="mm")


def _t_timestamp(canvas, ctx):
    from PIL import ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (40, 50, 70), (12, 16, 24)), (0, 0))
    _overlay_gradient(canvas, 0, 90)
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 43, 43))
    bar_h = 168
    d.rectangle([0, h - bar_h, w, h], fill=(248, 249, 251))
    d.rectangle([0, h - bar_h, 18, h], fill=acc)
    d.rectangle([w - 300, h - bar_h - 74, w - 40, h - bar_h - 18], fill=(15, 15, 18))
    d.text((w - 60, h - bar_h - 46), "LIVE 00:00", font=_font(ctx["font"], 34), fill=(255, 255, 255), anchor="ra")
    d.text((48, h - bar_h + 26), ctx["badge"] or "방송", font=_font(ctx["font"], 36), fill=acc)
    _title(d, ctx, (48, h - bar_h + 74), w - 110, 84, (25, 28, 33),
                stroke=0, max_lines=1)


def _t_vlog(canvas, ctx):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
        warm = Image.new("RGB", (w, h), (255, 236, 214))
        canvas.paste(Image.blend(canvas.copy(), warm, 0.22), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (255, 228, 200), (180, 200, 220)), (0, 0))
    d = ImageDraw.Draw(canvas)
    card = [46, h - 250, w - 46, h - 46]
    d.rounded_rectangle(card, radius=28, fill=(255, 251, 244), outline=(235, 225, 210), width=3)
    d.ellipse([card[0] + 34, card[1] + 34, card[0] + 58, card[1] + 58], fill=_hex(ctx["accent"], (255, 150, 90)))
    d.text((card[0] + 74, card[1] + 24), ctx["badge"] or "VLOG", font=_font(ctx["font"], 34),
           fill=(120, 105, 92))
    _title(d, ctx, (card[0] + 36, card[1] + 76), card[2] - card[0] - 80, 74,
                (60, 50, 44), stroke=0, max_lines=1)
    if ctx["subtitle"]:
        d.text((card[0] + 38, card[3] - 52), ctx["subtitle"], font=_font(ctx["font"], 32),
               fill=(130, 118, 106))


def _t_warning(canvas, ctx):
    from PIL import ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
        _overlay_gradient(canvas, 120, 210)
    else:
        canvas.paste(_gradient((w, h), (60, 40, 10), (20, 18, 14)), (0, 0))
    _diag_stripes(canvas, 40, (255, 205, 0), (20, 20, 20))
    _diag_stripes(canvas, 0, (255, 205, 0), (20, 20, 20))
    from PIL import Image
    bottom = Image.new("RGB", (w, 46), (20, 20, 20))
    d0 = ImageDraw.Draw(bottom)
    d0.rectangle([0, 0, w, 46], fill=(20, 20, 20))
    for x in range(-46, w + 46, 96):
        d0.polygon([(x, 46), (x + 46, 46), (x + 92, 0), (x + 46, 0)], fill=(255, 205, 0))
    canvas.paste(bottom, (0, h - 46))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle([70, 120, 70 + 360, 120 + 100], radius=14, fill=(255, 205, 0))
    d.text((88, 138), ctx["badge"] or "주의", font=_font(ctx["font"], 56), fill=(20, 20, 20))
    _title(d, ctx, (70, 250), w - 260, 104, (255, 255, 255),
                stroke=8, max_lines=2)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (72, h - 160), w - 300, 40, (255, 235, 140), max_lines=1)


def _t_question(canvas, ctx):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    acc = _hex(ctx["accent"], (124, 77, 255))
    canvas.paste(_gradient((w, h), tuple(min(255, c + 50) for c in acc), tuple(max(0, c - 70) for c in acc)), (0, 0))
    if ctx["photo"]:
        photo = _cover(ctx["photo"], w, h)
        canvas.paste(Image.blend(canvas.copy(), photo, 0.35), (0, 0))
    d = ImageDraw.Draw(canvas)
    d.ellipse([56, h // 2 - 180, 56 + 360, h // 2 + 180], fill=(255, 255, 255))
    d.text((236, h // 2 - 30), "?", font=_font(ctx["font"], 300), fill=acc, anchor="mm")
    d.text((450, 80), ctx["badge"] or "Q&A", font=_font(ctx["font"], 40), fill=(255, 255, 255))
    _title(d, ctx, (450, 160), w - 520, 96, (255, 255, 255),
                stroke=6, max_lines=3)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (452, h - 118), w - 540, 38, (245, 240, 255), max_lines=1)


def _t_number(canvas, ctx):
    from PIL import ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
        _overlay_gradient(canvas, 40, 220, color=(0, 0, 0))
    else:
        canvas.paste(_gradient((w, h), (10, 20, 50), (2, 4, 10)), (0, 0))
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 43, 43))
    num = (ctx["badge"] or "").strip()
    num = num if (num.isdigit() and len(num) <= 3) else "1"
    d.text((w - 70, h // 2 + 6), num, font=_font(ctx["font"], 430), fill=acc, anchor="rm",
           stroke_width=12, stroke_fill=(0, 0, 0))
    _title(d, ctx, (70, h // 2 - 150), int(w * 0.50), 116, (255, 255, 255),
                stroke=8, max_lines=2)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (72, h - 110), int(w * 0.5), 40, (225, 230, 240), max_lines=1)


def _t_minimal(canvas, ctx):
    from PIL import Image, ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (80, 90, 120), (18, 20, 30)), (0, 0))
    _overlay_gradient(canvas, 40, 120)
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (255, 255, 255))
    d.rectangle([34, 34, w - 34, h - 34], outline=(255, 255, 255), width=4)
    scale = float(ctx.get("tscale") or 1.0)
    font, lines, size, th = _measure(d, ctx["title"], ctx["font"], w - 220, int(92 * scale), 2)
    y = (h - th) // 2 - 20
    c1 = ctx.get("c1") or (255, 255, 255)
    c2 = ctx.get("c2") or c1
    sw = ctx.get("stroke")
    sw = 5 if sw is None else int(sw)
    sf = ctx.get("stroke_fill") or (0, 0, 0)
    for i, line in enumerate(lines):
        d.text((w // 2, y), line, font=font, fill=(c1 if i == 0 else c2), anchor="ma",
               stroke_width=sw, stroke_fill=sf)
        y += int(size * 1.12)
    d.rectangle([w // 2 - 70, y + 8, w // 2 + 70, y + 14], fill=acc)
    if ctx["subtitle"]:
        d.text((w // 2, y + 40), ctx["subtitle"], font=_font(ctx["font"], 34), fill=(235, 238, 242), anchor="ma")


# ---------------------------------------------------------------- 새 템플릿 3종 (v1.2.0)
def _t_news_mint(canvas, ctx):
    """뉴스 2줄 민트형 — 왼쪽 위 남색 배지 상자 + 아래 큰 제목(1줄 흰색 · 2줄 민트)"""
    from PIL import Image, ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
    else:
        canvas.paste(_gradient((w, h), (22, 44, 120), (6, 10, 30)), (0, 0))
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (0, 240, 255))
    mint = acc if acc != (255, 43, 43) else (0, 240, 255)   # 기본 강조색(빨강)이면 민트 그대로
    # 왼쪽 위 남색 배지 상자 — 방송사 로고 자리
    bx, by, bw2, bh2 = 40, 34, 230, 148
    d.rectangle([bx, by, bx + bw2, by + bh2], fill=(10, 32, 92))
    d.rectangle([bx, by, bx + bw2, by + 6], fill=(255, 255, 255))
    badge = (ctx["badge"] or "뉴스").strip().replace("\n", " ")
    head = badge[:4]
    d.text((bx + bw2 // 2, by + 50), head, font=_font(ctx["font"], 44), fill=(255, 255, 255), anchor="mm")
    d.text((bx + bw2 // 2, by + 104), "NEWS", font=_font(ctx["font"], 30), fill=(235, 240, 255), anchor="mm")
    # 아래 큰 2줄 제목 — 1줄 흰색, 2줄 민트, 두꺼운 검은 외곽선
    tsize = int(126 * float(ctx.get("tscale") or 1.0))
    _f2, _l2, _s2 = _fit(d, ctx["title"], ctx["font"], w - 104, tsize, 2)
    ty = h - 42 - int(_s2 * 1.06) * max(1, len(_l2))
    _title(d, ctx, (52, ty), w - 104, 126, (255, 255, 255), max_lines=2,
           stroke=11, stroke_fill=(0, 0, 0), line_gap=1.06, color2=mint)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (44, by + bh2 + 18), w - 300, 36,
                    (255, 255, 255), max_lines=1, stroke=4)


def _t_hot_pip(canvas, ctx):
    """핫이슈 PIP형 — 노란 배지 + 오른쪽 위 화면 상자 + 아래 2줄 제목(2줄 노랑)"""
    from PIL import Image, ImageDraw, ImageFilter
    w, h = canvas.size
    photo = _cover(ctx["photo"], w, h) if ctx["photo"] else None
    if photo:
        canvas.paste(photo, (0, 0))
        _overlay_gradient(canvas, 0, 190)
    else:
        canvas.paste(_gradient((w, h), (70, 40, 12), (8, 10, 16)), (0, 0))
    d = ImageDraw.Draw(canvas)
    yellow = _hex(ctx["accent"], (255, 230, 0))
    # 오른쪽 위 화면 상자(PIP) — 같은 장면을 한 번 더 크게 넣어 '화면 속 화면' 모양으로
    if ctx.get("pip", True):
        pw, ph = int(w * 0.26), int(h * 0.38)
        px, py = w - pw - 42, 34
        shadow = Image.new("RGBA", (pw + 40, ph + 40), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rectangle([0, 0, pw + 24, ph + 24], fill=(0, 0, 0, 120))
        shadow = shadow.filter(ImageFilter.GaussianBlur(10))
        canvas.paste(shadow, (px - 8, py - 4), shadow)
        inner = _cover(photo, pw, ph) if photo is not None else _gradient((pw, ph), (90, 60, 30), (20, 20, 24))
        canvas.paste(inner, (px, py))
        d.rectangle([px - 7, py - 7, px + pw + 7, py + ph + 7], outline=(255, 255, 255), width=5)
        d.rectangle([px - 7, py - 7, px + pw + 7, py + 7], fill=(255, 255, 255))
    badge = (ctx["badge"] or "라이브 핫이슈").strip()
    bf = _font(ctx["font"], 42)
    tw = d.textlength(badge, font=bf)
    bx, by = 40, int(h * 0.50)
    d.rectangle([bx, by, bx + tw + 44, by + 62], fill=yellow)
    d.text((bx + 22, by + 31), badge, font=bf, fill=(18, 18, 18), anchor="lm")
    _title(d, ctx, (48, h - 300), w - 96, 118, (255, 255, 255), max_lines=2,
           stroke=11, stroke_fill=(0, 0, 0), line_gap=1.06, color2=yellow)
    if ctx["subtitle"]:
        _text_block(d, ctx["subtitle"], ctx["font"], (44, 40), w - (int(w * 0.26) + 130), 38,
                    (255, 255, 255), max_lines=2, stroke=4)


def _t_radio(canvas, ctx):
    """라디오 말풍선형 — 떠 있는 말풍선 태그 2~3개 + 살짝 기운 큰 제목"""
    from PIL import Image, ImageDraw
    w, h = canvas.size
    if ctx["photo"]:
        canvas.paste(_cover(ctx["photo"], w, h), (0, 0))
        _overlay_gradient(canvas, 40, 225)
    else:
        canvas.paste(_gradient((w, h), (70, 40, 120), (12, 10, 22)), (0, 0))
    photo = None
    d = ImageDraw.Draw(canvas)
    acc = _hex(ctx["accent"], (120, 80, 255))
    tags = []
    if (ctx["badge"] or "").strip():
        tags.append(ctx["badge"].strip())
    for part in re.split(r"[,·/|]", ctx["subtitle"] or ""):
        part = part.strip()
        if part and part not in tags:
            tags.append(part)
    tags = tags[:3]
    x, y = 52, int(h * 0.27)
    for i, t in enumerate(tags):
        f = _font(ctx["font"], 34)
        tw = d.textlength(t, font=f)
        fill = (255, 255, 255) if i % 2 == 0 else acc
        fg = (24, 24, 30) if i % 2 == 0 else (255, 255, 255)
        box = [x, y, x + tw + 44, y + 54]
        d.rounded_rectangle(box, radius=27, fill=fill, outline=(0, 0, 0), width=2)
        d.polygon([(x + 26, y + 52), (x + 52, y + 52), (x + 30, y + 74)], fill=fill)
        d.text((x + 22, y + 27), t, font=f, fill=fg, anchor="lm")
        x += int(tw) + 44 + 20
        y += 10
        if x > w - 260:
            x, y = 82, y + 66
    # 제목 — 살짝(-3도) 기울여 방송 자막 느낌
    layer = Image.new("RGBA", (w, 400), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    _title(ld, ctx, (46, 24), w - 100, 118, (255, 255, 255), max_lines=2,
           stroke=9, stroke_fill=(0, 0, 0), line_gap=1.06, color2=acc)
    layer = layer.rotate(-3, resample=Image.BICUBIC)
    canvas.paste(layer, (0, h - 396), layer)


BUILDERS = {
    "news_breaking": _t_news, "split_diag": _t_split, "dark_gradient": _t_dark,
    "neon_yellow": _t_neon_yellow, "clean_white": _t_clean_white, "neon_glow": _t_neon_glow,
    "cutout_pop": _t_cutout, "two_split": _t_two_split, "timestamp": _t_timestamp,
    "vlog_soft": _t_vlog, "warning_stripes": _t_warning, "badge_question": _t_question,
    "big_number": _t_number, "minimal_center": _t_minimal,
    "news_mint_2line": _t_news_mint, "hot_issue_pip": _t_hot_pip, "radio_bubble": _t_radio,
}


# ---------------------------------------------------------------- 썸네일 로고 2개 (v1.2.1)
LOGO_POSITIONS = ("좌상단", "우상단", "좌하단", "우하단", "중앙 상단", "중앙 하단")
LOGO_DEFAULT_POS = ("우상단", "좌상단")
LOGO_DEFAULT_SCALE = (120.0, 100.0)


def _clamp_num(v, lo, hi, default=0.0):
    try:
        n = _num(v, default)
    except Exception:
        n = float(default)
    return max(lo, min(hi, n))


def logo_settings(i, on=False, path="", scale=None, pos=None, dx=0.0, dy=0.0):
    """로고 한 개의 설정 — 가로 영상(16:9) 탭과 같은 항목·같은 기본값"""
    i = 1 if int(i) <= 1 else 2
    return {"on": bool(on), "path": str(path or ""),
            "scale": float(_clamp_num(scale, 10, 300, LOGO_DEFAULT_SCALE[i - 1])),
            "pos": (pos if pos in LOGO_POSITIONS else LOGO_DEFAULT_POS[i - 1]),
            "dx": float(_clamp_num(dx, -2000, 2000, 0.0)),
            "dy": float(_clamp_num(dy, -2000, 2000, 0.0))}


def normalize_logos(logos):
    """[{'on','path','scale','pos','dx','dy'}] → 항상 2개짜리로 다듬기"""
    items = list(logos or [])
    out = []
    for i in (1, 2):
        src = items[i - 1] if len(items) >= i and isinstance(items[i - 1], dict) else {}
        out.append(logo_settings(i, src.get("on"), src.get("path"), src.get("scale"),
                                 src.get("pos"), src.get("dx"), src.get("dy")))
    return out


def logos_from_ui(values):
    """화면 값(l1_on·l1_path …) → render 에 넘길 로고 목록"""
    v = values or {}
    out = []
    for i in (1, 2):
        out.append(logo_settings(i, v.get(f"l{i}_on"), v.get(f"l{i}_path"), v.get(f"l{i}_scale"),
                                 v.get(f"l{i}_pos"), v.get(f"l{i}_x"), v.get(f"l{i}_y")))
    return out


def paste_logos(canvas, logos, canvas_size=None):
    """템플릿 위에 로고를 얹는다 — 자리·크기 규칙은 landscape_maker.logo_box 와 같다.

    (가로 30% · 세로 22% 안에 비율을 지켜 맞춘 뒤 크기%, 여섯 자리 + px 미세 이동)
    """
    from PIL import Image
    items = list(logos or [])[:2]
    if not items:
        return canvas
    try:
        import landscape_maker as lm
    except Exception:                     # 아주 드문 경우 — 자리 계산을 직접 한다
        lm = None
    base = canvas.convert("RGBA")
    W, H = canvas_size or base.size
    W, H = int(W), int(H)
    for i, lg in enumerate(items):
        if not isinstance(lg, dict) or not lg.get("on"):
            continue
        p = Path(str(lg.get("path") or ""))
        if not p.is_file():
            continue
        try:
            with Image.open(p) as im:
                im = im.convert("RGBA")
                iw, ih = im.size
                if lm is not None:
                    box = lm.logo_box((iw, ih), lg.get("scale", 100), lg.get("pos"),
                                      lg.get("dx", 0), lg.get("dy", 0), (W, H))
                else:
                    box = _logo_box_fallback((iw, ih), lg, (W, H))
                if not box:
                    continue
                x, y, w, h = box
                small = im.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)
                left, top = max(0, x), max(0, y)
                right, bottom = min(W, x + small.width), min(H, y + small.height)
                if right <= left or bottom <= top:
                    continue
                if (left, top, right, bottom) != (x, y, x + small.width, y + small.height):
                    small = small.crop((left - x, top - y, right - x, bottom - y))
                base.alpha_composite(small, (left, top))
        except Exception as e:
            sm.log(f"  ※ 로고 {i + 1} 을(를) 얹지 못했습니다({Path(str(lg.get('path') or '')).name}): {e}")
            continue
    return base.convert("RGB")


def _logo_box_fallback(size, lg, canvas):
    """landscape_maker 를 못 불러올 때의 같은 계산 (가로 30% · 세로 22% 틀)"""
    iw, ih = int(size[0]), int(size[1])
    W, H = int(canvas[0]), int(canvas[1])
    if iw <= 0 or ih <= 0:
        return None
    scale = _clamp_num(lg.get("scale"), 10, 300, 100)
    k = min(W * 0.30 / iw, H * 0.22 / ih)
    w = max(2, int(round(iw * k * scale / 100.0)))
    h = max(2, int(round(ih * k * scale / 100.0)))
    m = max(8, int(round(H * 0.045)))
    pos = lg.get("pos") if lg.get("pos") in LOGO_POSITIONS else LOGO_POSITIONS[0]
    x = m if pos in ("좌상단", "좌하단") else (W - m - w if pos in ("우상단", "우하단") else (W - w) // 2)
    y = m if pos in ("좌상단", "우상단", "중앙 상단") else H - m - h
    x += int(round(_clamp_num(lg.get("dx"), -2000, 2000, 0)))
    y += int(round(_clamp_num(lg.get("dy"), -2000, 2000, 0)))
    return (int(x), int(y), int(w), int(h))


NEWS_MINT = (56, 242, 255)          # #38F2FF — 2줄째 민트/시안
NEWS_MAX_BYTES = 2 * 1024 * 1024     # 유튜브 썸네일 제한 (2MB)


def news_thumb_from_frame(frame, title, out=None, size=SIZE, logo=None, font_path=None,
                          line1=(255, 255, 255), line2=NEWS_MINT, max_bytes=NEWS_MAX_BYTES,
                          fit="contain"):
    """구간 첫 화면 → '뉴스 2줄 민트형' 썸네일 (v1.4.0)

    · 사진(프레임)을 1280x720 에 꽉 채우고, 아래쪽에 어두운 그라데이션
    · 그 위에 두꺼운 검정 외곽선 제목 — 1줄째 흰색, 2줄째 민트(#38F2FF)
    · 제목이 길면 폭에 맞춰 2줄로 균형 있게 나눔 (한 줄에 들어가면 한 줄)
    · logo 를 주면 왼쪽 위에만 얹음 (설정한 경우에만 — 방송사 이름은 넣지 않음)
    · JPEG 로 저장하고 2MB 를 넘으면 화질을 낮춰 다시 저장

    돌려주는 값: 저장한 경로 (out 이 None 이면 저장하지 않고 None)
    """
    from PIL import Image, ImageDraw
    if isinstance(frame, (str, Path)):
        from PIL import Image as _I
        with _I.open(frame) as im:
            photo = im.convert("RGB")
    elif isinstance(frame, Image.Image):
        photo = frame.convert("RGB")
    else:
        photo = None
    W, H = max(16, int(size[0])), max(16, int(size[1]))
    if photo is None:
        canvas = _gradient((W, H), (18, 32, 60), (4, 6, 14))
    elif str(fit).lower() == "cover":
        canvas = _cover(photo, W, H)
    else:
        # v1.4.9 — 비율이 다르면 잘라 내지 않고 흐린 배경 위에 전체를 넣습니다
        canvas = _contain_with_blur(photo, W, H)

    # 아래쪽만 어두워지는 그라데이션 (위는 그대로)
    mask = Image.new("L", (1, H))
    for y in range(H):
        k = y / max(1, H - 1)
        a = 0 if k < 0.42 else int(212 * ((k - 0.42) / 0.58) ** 1.25)
        mask.putpixel((0, y), max(0, min(255, a)))
    mask = mask.resize((W, H))
    canvas.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), mask)

    d = ImageDraw.Draw(canvas)
    ctx = {"title": str(title or "").strip(), "font": font_path, "tscale": 1.0,
           "c1": None, "c2": None, "stroke": None, "stroke_fill": None}
    text = ctx["title"] or "제목"
    ctx["title"] = text
    # v1.5.1 — 제목을 두 줄로 **균형 있게** 나눠 그립니다(짧은 제목은 한 줄).
    #   예전에는 폭에 맞춰 잘리는 자리에서 줄이 바뀌어 둘째 줄이 어색하게 짧았습니다.
    lines_want = split_title_lines(text, 2) if len(text) > 12 else [text]
    ctx["title_lines"] = lines_want
    base = 118 if W >= 1000 else max(40, int(118 * W / 1280))
    font, lines, used = _fit_lines(d, lines_want, font_path, W - 104, base)
    lh = int(used * 1.06)
    y = H - 44 - lh * max(1, len(lines))
    _title(d, ctx, (52, y), W - 104, base, line1, max_lines=2, stroke=12,
           stroke_fill=(0, 0, 0), line_gap=1.06, color2=line2)
    if logo:
        try:
            canvas = paste_logos(canvas, [logo])
        except Exception as e:
            sm.log(f"  ※ 썸네일 로고를 얹지 못했습니다(그림은 저장됩니다): {e}")
    if not out:
        return None
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        out = out.with_suffix(".jpg")
    q = 92
    while True:
        if out.suffix.lower() == ".png":
            canvas.save(out, format="PNG", optimize=True)
        else:
            canvas.save(out, format="JPEG", quality=q, optimize=True, progressive=True)
        if out.stat().st_size <= max_bytes or q <= 55:
            break
        q -= 8
    return out


def render(template=DEFAULT_TEMPLATE, image=None, title="", subtitle="", badge="",
           accent="FF2B2B", font_path=None, cutout=None, out=None, size=SIZE,
           title_color="", title_color2="", stroke_color="", stroke_width=None,
           title_scale=100, pip=True, logos=None, title_lines=None):
    """썸네일 한 장 그리기 (PNG/JPG). out 을 주면 파일로 저장하고 경로를 돌려줍니다.
    템플릿은 1280x720 기준으로 그린 뒤, 다른 크기를 원하면 비율 그대로 줄입니다
    (작은 미리보기에서도 글자·여백 비율이 같게).

    title_color / title_color2 — 1줄·2줄 글자 색('00F0FF' 또는 '#00F0FF', 빈 값 = 템플릿 기본)
    stroke_color — 제목 외곽선 색, stroke_width — 외곽선 두께(0 = 없음, None = 템플릿 기본)
    title_scale — 제목 크기 %(100 = 템플릿 기본), pip — 핫이슈 PIP형의 화면 상자 표시
    logos — 로고 최대 2개 [{'on','path','scale','pos','dx','dy'}] (v1.2.1, 16:9와 같은 자리 규칙)
    title_lines — 제목을 1줄·2줄로 **직접 나눈 목록** (v1.5.1). 주면 title 보다 이 줄들을 씁니다."""
    from PIL import Image
    W, H = max(16, int(size[0])), max(16, int(size[1]))
    full_w, full_h = SIZE
    scale_down = (W, H) != (full_w, full_h)
    draw_w, draw_h = (full_w, full_h) if scale_down else (W, H)
    canvas = Image.new("RGB", (draw_w, draw_h), (18, 20, 26))
    photo = _photo(image)
    cut = cutout if cutout is not None else None
    if isinstance(cut, (str, Path)):
        try:
            with Image.open(cut) as im:
                cut = im.convert("RGBA")
        except Exception as e:
            sm.log(f"  ※ 누끼 그림을 열지 못해 사진을 그대로 씁니다: {e}")
            cut = None
    tl = [str(x).strip() for x in (title_lines or []) if str(x or "").strip()]
    base_title = " ".join(tl) if tl else str(title or "")
    ctx = {"photo": photo, "cutout": cut, "title": base_title,
           "title_lines": tl[:2], "subtitle": str(subtitle or ""),
           "badge": str(badge or ""), "accent": str(accent or "FF2B2B").lstrip("#"),
           "font": font_path, "accent_yellow": True, "pip": bool(pip),
           "tscale": max(0.4, min(2.5, float(_num(title_scale, 100)) / 100.0)),
           "c1": _as_rgb(title_color, None) if str(title_color or "").strip() else None,
           "c2": _as_rgb(title_color2, None) if str(title_color2 or "").strip() else None,
           "stroke": (None if stroke_width is None else max(0, min(40, int(_num(stroke_width, 0))))),
           "stroke_fill": (_as_rgb(stroke_color, (0, 0, 0))
                           if str(stroke_color or "").strip() else None)}
    builder = BUILDERS.get(str(template), _t_news)
    try:
        builder(canvas, ctx)
    except Exception as e:
        # 템플릿 하나가 실패해도 썸네일이 사라지지 않게 — 기본 모양으로 그리고 기록에 남김
        sm.log(f"  ※ '{template}' 템플릿을 그리다 문제가 생겨 기본 모양으로 대신합니다: {e}")
        canvas = Image.new("RGB", (draw_w, draw_h), (18, 20, 26))
        try:
            _t_news(canvas, ctx)
        except Exception as e2:
            sm.log(f"  ※ 기본 모양도 그리지 못했습니다: {e2}")
            canvas = Image.new("RGB", (draw_w, draw_h), (32, 36, 46))
    if logos:
        try:
            canvas = paste_logos(canvas, logos)
        except Exception as e:
            sm.log(f"  ※ 로고를 얹지 못했습니다(썸네일은 저장됩니다): {e}")
    if scale_down:
        canvas = canvas.resize((W, H), Image.LANCZOS)
    if out:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.suffix.lower() in (".jpg", ".jpeg"):
            canvas.save(out, quality=92, subsampling=0)
        else:
            canvas.save(out)
        return out
    return canvas


def compose_cutout(image):
    """미리보기·템플릿에 쓸 누끼 이미지 (모델이 있을 때만)"""
    return cutout_subject(image)


def torch_device(torch=None):
    """SDXL-Turbo 를 돌릴 장치와 정밀도 — NVIDIA CUDA → Apple GPU(MPS) → CPU

    맥(맥미니 M4 같은 Apple Silicon)에는 CUDA 가 없지만 Metal(MPS)이 있어
    torch.backends.mps.is_available() 가 True 입니다. 그때는 mps + fp16 으로 돌려
    CPU 대비 몇 배 빠릅니다. (torch 를 아직 안 깔았으면 CPU 로 답합니다)"""
    if torch is None:
        try:
            import torch  # noqa: F401
        except Exception:
            return "cpu", None
    try:
        if torch.cuda.is_available():
            return "cuda", torch.float16
    except Exception:
        pass
    try:
        mps = getattr(getattr(torch, "backends", None), "mps", None)
        if mps is not None and mps.is_available():
            return "mps", torch.float16
    except Exception:
        pass
    return "cpu", torch.float32


def generate_background(prompt, out, steps=2, seed=0, size=(1024, 576)):
    """SDXL-Turbo 로 배경 그림 만들기 (로컬). 모델이 없으면 안내 오류.
    장치는 NVIDIA GPU(CUDA) → Apple GPU(MPS) → CPU 순서로 고르고,
    MPS 에서 실패하면 CPU(float32)로 한 번 더 시도합니다."""
    if not (_importable("diffusers") and _importable("torch")):
        raise RuntimeError("로컬 이미지 생성 AI(SDXL-Turbo)가 설치되어 있지 않습니다. "
                           "[모델 선택·설치]에서 2번을 골라 설치해 주세요.")
    import torch
    device, dtype = torch_device(torch)
    errors = []
    for dev, dt in ([(device, dtype)] if device == "cpu"
                    else [(device, dtype), ("cpu", torch.float32)]):
        try:
            return _generate_background_once(prompt, out, steps, seed, size, torch, dev, dt)
        except Exception as e:                    # MPS/GPU 메모리·연산 미지원 등
            errors.append(f"{dev}: {e}")
            if dev != "cpu":
                sm.log(f"  ※ SDXL-Turbo {dev} 실패 — CPU 로 다시 시도합니다: {e}")
    raise RuntimeError("배경 그림을 만들지 못했습니다: " + " / ".join(errors))


def _generate_background_once(prompt, out, steps, seed, size, torch, device, dtype):
    from diffusers import AutoPipelineForText2Image
    kwargs = {"torch_dtype": dtype}
    if dtype == torch.float16:
        kwargs["variant"] = "fp16"
    pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sdxl-turbo", **kwargs)
    try:
        if device == "mps":
            pipe.enable_attention_slicing()       # 맥 통합 메모리에서 한 번에 쓰는 양을 줄임
    except Exception:
        pass
    pipe = pipe.to(device)
    # MPS 에서 torch.Generator(device="mps") 는 버전에 따라 실패하므로 CPU 생성기를 씀
    gen = torch.Generator(device=("cpu" if device == "mps" else device)).manual_seed(int(seed))
    image = pipe(prompt=str(prompt), num_inference_steps=max(1, int(steps)), guidance_scale=0.0,
                 width=size[0], height=size[1], generator=gen).images[0]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out)
    return out
