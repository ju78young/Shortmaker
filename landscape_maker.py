# -*- coding: utf-8 -*-
"""가로 영상 편집 (16:9) — 쇼츠 메이커 v1.3.0

9:16 쇼츠 모드는 그대로 두고, 이 파일은 16:9 가로 영상만 맡습니다.
  · 원본의 16:9 비율·해상도를 지킨 채 구간만 잘라 냅니다 (ffmpeg)
  · 로고 2개 — 파일·켜기/끄기·크기(10~300%)·위치(6가지) + 가로/세로 미세 이동(px)
  · 말자막 — 쇼츠와 같은 음성 인식·스타일·글꼴, 16:9 화면에 맞게 크기를 키움
  · 미리보기와 실제 영상이 픽셀까지 같도록 'logo_box' 한 함수가 자리를 정합니다

설정은 설정.ini [가로영상] 절에 저장합니다 (v1.0.4 설정.ini 와 그대로 호환 —
없는 항목은 기본값을 씁니다).
"""
import math
import re
import subprocess
import tempfile
import time
from pathlib import Path

import shorts_maker as sm

# 출력 기본 크기 (16:9). '원본' 을 고르면 원본 해상도를 그대로 씁니다.
LAND_W, LAND_H = 1920, 1080
SIZES = {"1920x1080": (1920, 1080), "1280x720": (1280, 720), "원본": None}

# 그림 배경 자동 찾기 기본값 (v1.2.3)
#   대부분의 리포트는 1분 이상입니다 — 10~20초짜리 단편이 리포트로 잡히지 않게 1분을 기본으로 둡니다.
MIN_SEGMENT_DEFAULT = 60.0    # 자동감지최소 기본값(초)
REPORT_MIN = 60.0             # "기자입니다" 로 나눈 뒤에도 이보다 짧으면 버림
REPORT_MAX = 210.0            # 이보다 길면 나누지 못한 것으로 보고 그대로 둡니다(3분 30초)
REPORTER_PAD = 1.2            # "기자입니다" 가 끝난 뒤 남기는 여유(초)
REPORTER_MARKS = ("기자입니다", "기자였습니다", "기잡니다")
SPEECH_MAX_SECONDS = 1500.0   # 멘트 확인에 쓰는 음성 인식 총 길이 상한(초) — 30분을 넘으면 그림 판정만

# v1.3.0 — 자동 찾기 첫 화면은 '그림(화면) 인식'만. 음성("기자입니다") 보정은 필요할 때만 켭니다.
MENT_DEFAULT = False
MENT_SETTING_MARK = "v1.3.0"   # 설정.ini 의 자동감지멘트기본 — 한 번만 새 기본값으로 옮깁니다

# v1.3.0 — 2단계 고속 탐색
COARSE_FPS = 0.25             # 1단계(성긴 탐색) — 4초에 1장
FINE_FPS = 1.0                # 2단계(경계 정밀화) — 1초에 1장
SHORT_SCAN_SECONDS = 120.0    # 이보다 짧은 영상은 예전처럼 한 번에 1초 단위로
REFINE_WINDOW = 5.0           # 전환점 ±5초만 다시 봅니다
TAIL_SPAN = 30.0              # 마지막 몇 초(키프레임 건너뛰기로 놓칠 수 있는 곳)를 다시 보는 길이

# v1.3.0 — 음성("기자입니다") 보정은 구간 끝 20초만
SPEECH_TAIL = 20.0            # 후보 구간 끝 20초만 잘라 확인
SPEECH_LONG = 180.0           # 3분 이상 긴 구간(리포트 2개 이상이 붙은 경우)만
SPEECH_MID_SKIP = 80.0        # 앞 80초(앵커·인트로)는 건너뛰고 그 뒤를 확인

# v1.3.2 — 기준 스튜디오 화면 등록(최대 4장)
STUDIO_SLOTS = 4
STUDIO_MAE = 20.0             # 기준 화면과의 차이(MAE) 임계 — 실측: 스튜디오끼리 2~12, 남의 화면 45~99
STUDIO_CELL = 16              # 좌·우 위 모서리를 16×16 으로 줄여 색 배치를 비교

# 로고 위치 — 여섯 자리 + 가로/세로 미세 이동(px)
POSITIONS = ("좌상단", "우상단", "좌하단", "우하단", "중앙 상단", "중앙 하단")
POSITION_ALIASES = {
    "왼쪽 위": "좌상단", "오른쪽 위": "우상단", "왼쪽 아래": "좌하단", "오른쪽 아래": "우하단",
    "상단 가운데": "중앙 상단", "하단 가운데": "중앙 하단", "가운데 위": "중앙 상단",
    "가운데 아래": "중앙 하단", "top-left": "좌상단", "top-right": "우상단",
    "bottom-left": "좌하단", "bottom-right": "우하단", "top-center": "중앙 상단",
    "bottom-center": "중앙 하단",
}

DEFAULT = {
    "출력크기": "1920x1080",
    "구간시작": 0.0,          # (예전 설정.ini 호환 — 구간1 과 같은 값)
    "구간끝": 0.0,            # 0 = 영상 끝까지
    "구간1사용": True, "구간1시작": "", "구간1끝": "",
    "구간2사용": False, "구간2시작": "", "구간2끝": "",
    "구간3사용": False, "구간3시작": "", "구간3끝": "",
    "구간4사용": False, "구간4시작": "", "구간4끝": "",
    "자동감지최소": 60.0,      # 자동 찾기: 이보다 짧은 구간은 버림(초) — 리포트는 보통 1분 이상
    "자동감지파랑": 0.35,      # 자동 찾기: 파란 배경으로 볼 비율(0~1)
    "자동감지멘트": False,     # v1.3.0 — 음성("기자입니다") 보정은 기본 꺼짐(필요할 때만)
    "자동감지멘트기본": "",     # v1.3.0 — 새 기본값으로 한 번 옮겼는지 표시
    # v1.3.2 — 기준 스튜디오 화면(들). 등록해 두면 '파란색인가' 대신 '이 화면과 같은가'로 판단합니다.
    "스튜디오기준1": "", "스튜디오기준2": "", "스튜디오기준3": "", "스튜디오기준4": "",
    "로고1사용": False, "로고1파일": "", "로고1크기": 100.0, "로고1위치": "우상단",
    "로고1가로": 0.0, "로고1세로": 0.0,
    "로고2사용": False, "로고2파일": "", "로고2크기": 100.0, "로고2위치": "좌상단",
    "로고2가로": 0.0, "로고2세로": 0.0,
    "자막사용": True, "자막스타일": "박스", "글자크기": 96, "글자색": "000000",
    "박스색": "FFFFFF", "테두리두께": 14, "강조색": "FFE400", "반응형": True,
    "자막여백": 56, "자막Y": "", "모델": "", "언어": "",
    "부호제거": True, "최대글자": 24, "srt저장": False,
    "가속": "", "영상인코더": "",
    "유튜브공개": "private", "유튜브설명": "", "유튜브태그": "", "유튜브카테고리": "22",
    "썸네일": "",
}

SECTION = "가로영상"
# 같은 설정.ini 를 여러 번 읽지 않게 — (경로, 크기, 수정시각)이 그대로면 지난 결과를 씁니다
_LAND_CACHE = {}
_MIGRATED = {}


def _f(v, default=0.0):
    try:
        return float(str(v).strip().replace(",", ""))
    except (TypeError, ValueError):
        return default


def _b(v, default=False):
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y", "on", "예", "네", "켜기", "사용"):
        return True
    if s in ("false", "0", "no", "n", "off", "아니오", "끄기", "사용안함", ""):
        return False if s else default
    return default


def _pos(v):
    s = str(v or "").strip()
    s = POSITION_ALIASES.get(s, s)
    return s if s in POSITIONS else POSITIONS[0]


def output_size(S):
    """(가로, 세로) — 출력크기 값과 원본 크기"""
    key = str(S.get("출력크기") or "1920x1080").strip()
    if key in SIZES and SIZES[key]:
        return SIZES[key]
    m = re.fullmatch(r"\s*(\d{2,5})\s*[xX×*]\s*(\d{2,5})\s*", key)
    if m:
        return (sm._even(int(m.group(1))), sm._even(int(m.group(2))))
    return LAND_W, LAND_H


def load_land_settings(path=None, base=None):
    """설정.ini [가로영상] → dict. 없는 항목은 기본값(예전 설정.ini 그대로 써도 됨)

    v1.2.2 — 기본 설정(sm.DEFAULT_INI) 파서를 한 번만 읽고, 설정.ini 도 (크기·수정시각)이
    그대로면 다시 읽지 않습니다. 칸을 바꿀 때마다 이 함수가 불려도 부담이 없습니다.
    """
    import configparser
    p = Path(path or sm.설정파일)
    same_file = p == Path(sm.설정파일)
    key = None
    fresh = True
    try:
        st = p.stat()
        key = (str(p), int(st.st_size), int(st.st_mtime_ns))
        fresh = (time.time() - st.st_mtime) < 2.0     # 방금 쓴 파일은 다시 읽음
    except OSError:
        key = None
    cache = _LAND_CACHE if same_file else None
    if cache is not None and (not fresh) and key is not None and cache.get("key") == key and cache.get("S"):
        return dict(cache["S"])
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_string(sm.DEFAULT_INI)
    try:
        if p.exists():
            cp.read(p, encoding="utf-8-sig")
    except Exception as e:
        sm.log(f"설정.ini [가로영상] 읽기 오류 — 기본값을 씁니다: {e}")
    has = cp.has_section(SECTION)
    S = dict(DEFAULT)
    if has:
        for k in DEFAULT:
            if cp.has_option(SECTION, k):
                S[k] = cp.get(SECTION, k).strip().strip('"')
    S["출력크기"] = str(S.get("출력크기") or "1920x1080")
    for k in ("구간시작", "구간끝", "로고1크기", "로고1가로", "로고1세로",
              "로고2크기", "로고2가로", "로고2세로", "자막여백",
              "자동감지최소", "자동감지파랑"):
        S[k] = _f(S.get(k), DEFAULT[k])
    # 4개 구간 — 예전 설정.ini(구간사작/구간끝 만 있음)도 그대로 읽힙니다
    for i in range(1, 5):
        S[f"구간{i}사용"] = _b(S.get(f"구간{i}사용"), DEFAULT[f"구간{i}사용"])
        for w in ("시작", "끝"):
            v = str(S.get(f"구간{i}{w}") or "").strip()
            S[f"구간{i}{w}"] = v
    if not any(str(S.get(f"구간{i}{w}") or "").strip()
               for i in range(1, 5) for w in ("시작", "끝")):
        # 예전 설정 — 구간사작/구간끝(초) 을 그대로 구간1 로
        if _f(S.get("구간시작"), 0) > 0 or _f(S.get("구간끝"), 0) > 0:
            S["구간1시작"] = fmt_clock(_f(S.get("구간시작"), 0))
            S["구간1끝"] = (fmt_clock(_f(S.get("구간끝"), 0))
                           if _f(S.get("구간끝"), 0) > 0 else "")
            S["구간1사용"] = True
    # v1.2.3 — 예전 기본값(4초)이 설정.ini 에 남아 있으면 1분(60초)으로 올립니다.
    #   짧은 단편(10~20초)이 리포트로 잡혀 엉뚱하게 잘리던 원인이라, 4·그보다 짧은 값은 옛 기본값으로 봅니다.
    if S["자동감지최소"] <= 4.0 + 1e-6:
        S["자동감지최소"] = MIN_SEGMENT_DEFAULT
        if not _MIGRATED.get("min"):
            _MIGRATED["min"] = True
            sm.log(f"  · 설정.ini 자동감지최소 가 옛 기본값(4초)이라 {MIN_SEGMENT_DEFAULT:g}초로 바꿔 씁니다 "
                   "(1분보다 짧은 단편은 리포트로 보지 않습니다)")
    S["자동감지최소"] = max(10.0, min(600.0, S["자동감지최소"]))
    S["자동감지파랑"] = max(0.05, min(0.95, S["자동감지파랑"]))
    S["자동감지멘트"] = _b(S.get("자동감지멘트"), MENT_DEFAULT)
    # v1.3.2 — 기준 스튜디오 화면 경로(최대 4장). 없는 파일은 쓰지 않습니다.
    for _n in range(1, STUDIO_SLOTS + 1):
        S[f"스튜디오기준{_n}"] = str(S.get(f"스튜디오기준{_n}") or "").strip().strip('"')
    # v1.3.0 — 처음 화면은 '그림(화면) 인식'만 빠르게. 예전 기본값(켜짐)이 남아 있으면
    #   한 번만 꺼 두고, 쓰는 분이 구간 카드에서 직접 켜면 그때부터 그대로 씁니다.
    if str(S.get("자동감지멘트기본") or "").strip() != MENT_SETTING_MARK:
        if S["자동감지멘트"]:
            S["자동감지멘트"] = False
            if not _MIGRATED.get("ment"):
                _MIGRATED["ment"] = True
                sm.log("  · 그림 배경 자동 찾기는 이제 화면(그림) 인식만으로 빠르게 돕니다 — "
                       "음성(\"기자입니다\") 보정이 필요할 때만 구간 카드에서 켜세요")
        S["자동감지멘트기본"] = MENT_SETTING_MARK
    S["로고1크기"] = max(10.0, min(300.0, S["로고1크기"]))
    S["로고2크기"] = max(10.0, min(300.0, S["로고2크기"]))
    S["자막여백"] = max(0.0, min(300.0, S["자막여백"]))
    S["글자크기"] = max(24, min(300, int(_f(S.get("글자크기"), DEFAULT["글자크기"]))))
    S["테두리두께"] = max(0, min(80, int(_f(S.get("테두리두께"), DEFAULT["테두리두께"]))))
    S["최대글자"] = max(6, min(60, int(_f(S.get("최대글자"), DEFAULT["최대글자"]))))
    S["로고1위치"] = _pos(S.get("로고1위치"))
    S["로고2위치"] = _pos(S.get("로고2위치"))
    for k in ("로고1사용", "로고2사용", "자막사용", "반응형", "부호제거", "srt저장",
              "자동감지멘트"):
        S[k] = _b(S.get(k), DEFAULT[k])
    if str(S.get("자막스타일")) not in ("박스", "바", "테두리"):
        S["자막스타일"] = "박스"
    if cache is not None and key is not None:
        cache.clear()
        cache.update({"key": key, "S": dict(S)})
    return S


def save_land_settings(values, path=None):
    """[가로영상] 절만 바꿔 씁니다 (다른 절·주석 그대로)"""
    p = Path(path or sm.설정파일)
    text = p.read_text(encoding="utf-8-sig") if p.exists() else sm.DEFAULT_INI
    vals = {}
    for k, v in values.items():
        if k in DEFAULT:
            if isinstance(v, bool):
                v = "True" if v else "False"
            vals[k] = str(v)
    text = sm._ini_set_section(text, SECTION, vals)
    p.write_text(text, encoding="utf-8")
    _LAND_CACHE.clear()
    sm.invalidate_settings_cache()
    return p


def logo_size(ffprobe, path):
    if not path:
        return None
    return sm.image_size(ffprobe, path)


def logo_box(size, scale=100.0, pos="우상단", dx=0.0, dy=0.0, canvas=(LAND_W, LAND_H)):
    """로고가 놓일 (x, y, w, h).
    · 어떤 비율의 그림이든 비율을 지켜(contain) '가로 30% · 세로 22%' 안에 맞춘 뒤
      크기(%)만큼 곱합니다.
    · 여섯 자리(좌상단 … 중앙 하단)에 화면 여백(세로의 4.5%) 만큼 띄워 붙이고,
      가로·세로 이동(px)만큼 더 옮깁니다 (+ = 오른쪽·아래).
    미리보기(Pillow)와 ffmpeg 합성이 모두 이 함수를 쓰므로 픽셀까지 같습니다.
    """
    if not size:
        return None
    try:
        iw, ih = int(size[0]), int(size[1])
    except Exception:
        return None
    if iw <= 0 or ih <= 0:
        return None
    W, H = int(canvas[0]), int(canvas[1])
    scale = max(10.0, min(300.0, _f(scale, 100.0)))
    pos = _pos(pos)
    box_w, box_h = W * 0.30, H * 0.22
    k = min(box_w / iw, box_h / ih)
    w = max(2, int(round(iw * k * scale / 100.0)))
    h = max(2, int(round(ih * k * scale / 100.0)))
    m = max(8, int(round(H * 0.045)))
    if pos in ("좌상단", "좌하단"):
        x = m
    elif pos in ("우상단", "우하단"):
        x = W - m - w
    else:                                    # 중앙 상단 · 중앙 하단
        x = (W - w) // 2
    y = m if pos in ("좌상단", "우상단", "중앙 상단") else H - m - h
    x += int(round(_f(dx, 0.0)))
    y += int(round(_f(dy, 0.0)))
    return (int(x), int(y), int(w), int(h))


def logo_boxes(S, logos, ffprobe=None, canvas=None):
    """로고 2개의 (x, y, w, h) — 없거나 꺼져 있으면 None"""
    W, H = canvas or output_size(S)
    out = []
    sizes = [logo_size(ffprobe, p) for p in (logos or ())]
    while len(sizes) < 2:
        sizes.append(None)
    for i in range(2):
        on = bool(S.get(f"로고{i + 1}사용")) and bool(logos and i < len(logos) and logos[i])
        out.append(logo_box(sizes[i], S.get(f"로고{i + 1}크기", 100),
                            S.get(f"로고{i + 1}위치", POSITIONS[i]),
                            S.get(f"로고{i + 1}가로", 0), S.get(f"로고{i + 1}세로", 0),
                            (W, H)) if on else None)
    return tuple(out)


def compute_layout(S, vsize=None, logos=(None, None), canvas=None):
    """영상·로고·자막 자리 (16:9 화면 기준)"""
    if canvas:
        W, H = int(canvas[0]), int(canvas[1])
    elif str(S.get("출력크기")) == "원본" and vsize:
        W, H = sm._even(vsize[0]), sm._even(vsize[1])
    else:
        W, H = output_size(S)
    vw, vh = (vsize or (LAND_W, LAND_H))
    vw, vh = max(1, int(vw)), max(1, int(vh))
    k = min(W / vw, H / vh)                     # 비율 그대로 화면 안에 (contain)
    dw, dh = max(2, sm._even(vw * k)), max(2, sm._even(vh * k))
    dw, dh = min(dw, W), min(dh, H)
    vx, vy = (W - dw) // 2, (H - dh) // 2
    font = int(S.get("글자크기") or 96)
    style = S.get("자막스타일") or "박스"
    pad = int(S.get("테두리두께") or 0)
    margin = int(round(_f(S.get("자막여백"), 56))) if style != "바" else int(round(_f(S.get("자막여백"), 56) * 0.5))
    bar_h = int(round(font * 1.75)) if style == "바" else 0
    if str(S.get("자막Y") or "").strip():
        sub_y = int(_f(S.get("자막Y"), H - margin))
    elif style == "바":
        sub_y = H - margin - bar_h // 2
    elif style == "박스":
        sub_y = H - margin - int(font * 0.72) - pad
    else:
        sub_y = H - margin - int(font * 0.62)
    boxes = list(logo_boxes(S, logos, None, (W, H)))
    return {"W": W, "H": H, "video": (dw, dh, vx, vy), "logo1": boxes[0], "logo2": boxes[1],
            "font": font, "bar_h": bar_h, "sub_y": sub_y, "style": style, "pad": pad,
            "margin": margin, "logo_boxes": boxes}


def image_inputs(logos):
    args, idx, n = [], [], 1
    for p in (logos or ()):
        if p:
            args += ["-loop", "1", "-framerate", "30", "-i", str(p)]
            idx.append(n)
            n += 1
        else:
            idx.append(None)
    return args, idx


def build_filter(idx, has_sub, S, L):
    """영상 → (비율 유지·검은 여백) → 로고 1·2 → 말자막"""
    W, H = L["W"], L["H"]
    dw, dh, vx, vy = L["video"]
    g = (f"[0:v]setpts=PTS-STARTPTS,scale={dw}:{dh}:flags=lanczos,"
         f"pad={W}:{H}:{(W - dw) // 2}:{(H - dh) // 2}:color=0x000000,setsar=1[base];")
    cur = "base"
    for i, (name, key) in enumerate((("l1", "logo1"), ("l2", "logo2"))):
        stream = idx[i] if i < len(idx) else None
        box = L.get(key)
        if stream is None or not box:
            continue
        x, y, w, h = box
        out = f"o{i + 1}"
        g += (f"[{stream}:v]scale={w}:{h}:flags=lanczos,setsar=1,format=rgba[{name}];"
              f"[{cur}][{name}]overlay={x}:{y}[{out}];")
        cur = out
    g += f"[{cur}]ass=sub.ass:fontsdir=fonts[v]" if has_sub else f"[{cur}]null[v]"
    return g


def style_sheet(S, L):
    """16:9 용 ASS 스타일 — 글꼴·색·스타일은 쇼츠와 같고 크기만 화면에 맞춤"""
    font = sm.font_name_for("글꼴파일", "글꼴이름", S)
    size = L["font"]
    style = S.get("자막스타일") or "박스"
    if style == "바":
        sub = (f"Style: Default,{font},{size},"
               f"{sm.ass_color(S.get('글자색'), '000000')},&H000000FF,&H00000000,&H00000000,"
               f"-1,0,0,0,100,100,0,0,1,0,0,5,30,30,0,1")
    elif style == "박스":
        sub = (f"Style: Default,{font},{size},"
               f"{sm.ass_color(S.get('글자색'), '000000')},&H000000FF,"
               f"{sm.ass_color(S.get('박스색'), 'FFFFFF')},&H00000000,"
               f"-1,0,0,0,100,100,0,0,3,{max(4, L['pad'])},0,5,60,60,0,1")
    else:
        sub = (f"Style: Default,{font},{size},"
               f"{sm.ass_color(S.get('글자색'), 'FFFFFF')},&H000000FF,"
               f"{sm.ass_color(S.get('테두리색') or '000000', '000000')},&H80000000,"
               f"-1,0,0,0,100,100,0,0,1,{max(2, round(size * 0.06))},2,5,60,60,0,1")
    return sub


def write_ass(chunks, dur, tmp, S, L, srt_out=None, animate=True):
    W, H = L["W"], L["H"]
    sub_style = style_sheet(S, L)
    lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        sub_style, "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    style = S.get("자막스타일") or "박스"
    if chunks and style == "바":
        h = L["bar_h"]
        y0 = int(round(L["sub_y"] - h / 2))
        lines.append(
            f"Dialogue: 0,{sm.ass_time(0)},{sm.ass_time(dur + 1)},Default,,0,0,0,,"
            f"{{\\an7\\pos(0,{y0})\\p1\\bord0\\shad0\\1c{sm.ass_color(S.get('박스색'), 'FFFFFF')}&}}"
            f"m 0 0 l {W} 0 l {W} {h} l 0 {h}{{\\p0}}")
    pos = f"\\an5\\pos({W // 2},{L['sub_y']})"
    srt = []
    for i, c in enumerate(chunks, 1):
        a, b, t = c[0], c[1], c[2]
        words = c[3] if len(c) > 3 else None
        if S.get("반응형") and words:
            lines += sm.reactive_events(a, b, words, pos, S, animate)
        else:
            pop = sm.POP_IN if (S.get("반응형") and animate) else ""
            lines.append(f"Dialogue: 1,{sm.ass_time(a)},{sm.ass_time(b)},Default,,0,0,0,,"
                         f"{{{pos}{pop}}}{sm.ass_escape(t)}")
        srt += [str(i), f"{sm.srt_time(a)} --> {sm.srt_time(b)}", t, ""]
    (Path(tmp) / "sub.ass").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if srt and srt_out:
        Path(srt_out).parent.mkdir(parents=True, exist_ok=True)
        Path(srt_out).write_text("\n".join(srt), encoding="utf-8-sig")
    fonts = Path(tmp) / "fonts"
    fonts.mkdir(exist_ok=True)
    for i, key in enumerate(("글꼴파일", "제목글꼴파일")):
        f = sm.resolve(S.get(key))
        if f and Path(f).exists():
            import shutil
            shutil.copy(f, fonts / f"font{i}{Path(f).suffix.lower()}")


def duration_of(ffprobe, video):
    return sm.video_duration(ffprobe, video)


def clamp_range(start, end, total=None):
    """(시작, 길이) — 끝이 0/비었으면 영상 끝까지, 영상 길이를 넘지 않게"""
    start = max(0.0, _f(start, 0.0))
    end = _f(end, 0.0)
    if total:
        start = min(start, max(0.0, total - 0.2))
        end = min(end, total) if end > 0 else total
    dur = (end - start) if end > 0 else 0.0
    if total and dur > 0:
        dur = min(dur, max(0.2, total - start))
    return start, max(0.2, dur)


# ---------------------------------------------------------------- 시간 · 구간 4개
SEGMENTS = 4        # 한 번에 자를 수 있는 구간 수


def parse_timecode(text):
    """'20:10'(분:초) · '1:05:10'(시:분:초) · '1210'(초) · '3분10초' → 초
    빈 값은 0(끝이면 '영상 끝까지')로 봅니다."""
    s = str(text if text is not None else "").strip()
    if not s:
        return 0.0
    try:
        return max(0.0, float(sm.parse_time(s)))
    except Exception as e:
        raise ValueError(f"시간을 읽지 못했습니다: '{s}'\n"
                         "20:10 (분:초) · 1:05:10 (시:분:초) · 1210 (초) 처럼 적어 주세요.") from e


def fmt_clock(sec):
    """초 → '20:10' (한 시간이 넘으면 '1:05:10')"""
    sec = int(round(max(0.0, _f(sec, 0.0))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------- 미리보기 시점 탐색 (v1.3.0)
NUDGE_SMALL = 1.0
NUDGE_BIG = 10.0
FRAME_TAIL = 0.05      # 영상 길이 정확히 끝에서는 프레임이 없으니 살짝 앞
# v1.3.2 — ▶ 1초 넘김(느린 재생)
PLAY_LABEL_OFF = "▶ 1초 넘김"
PLAY_LABEL_ON = "⏸ 정지"
PLAY_INTERVAL_MS = 1000       # 1초에 한 칸씩


def clamp_clock(t, total=None):
    """미리보기 시각 — 0 ~ 영상 길이 안으로"""
    t = max(0.0, _f(t, 0.0))
    if total and float(total) > 0:
        t = min(t, float(total))
    return round(t, 3)


def shift_clock(t, delta, total=None):
    """현재 시각 ±delta — 영상 밖으로 나가지 않게"""
    return clamp_clock(clamp_clock(t, total) + _f(delta, 0.0), total)


def fmt_preview_clock(sec):
    """'03:12' — 미리보기 시각 표시용(분 두 자리, 한 시간 넘으면 '1:03:12')"""
    sec = int(round(max(0.0, _f(sec, 0.0))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def basis_label(seg_no, which, sec):
    """화면에 보여 줄 '지금 미리보기가 어느 칸을 보고 있는지' 한 줄"""
    which = "끝" if str(which).strip() == "끝" else "시작"
    try:
        no = int(seg_no)
    except (TypeError, ValueError):
        no = 1
    return f"미리보기 기준: 구간 {no} {which} ({fmt_preview_clock(sec)})"


# ---------------------------------------------------------------- 길이 칸 (v1.3.2)
def parse_length(text):
    """길이 칸 글자 → 초. 시작·끝과 같은 규칙입니다.

    '02:00' · '2분' · '120초' · '200'(=2분) · '90'(=90초) · '130'(=1분30초)
    """
    return parse_timecode(text)


def fmt_length(sec):
    """초 → '02:00' (길이 칸 표시 — 항상 분:초 두 자리)"""
    return fmt_preview_clock(sec)


def length_between(start, end, total=None):
    """시작·끝 → 길이(초). 끝이 비었으면 영상 끝까지"""
    a = clamp_clock(start, total)
    b = clamp_clock(end, total) if end else clamp_clock(total or 0.0, total)
    return max(0.0, round(float(b) - float(a), 3))


def end_from_length(start, length, total=None):
    """시작 + 길이 → 끝(초). 영상 길이를 넘으면 영상 끝에서 멈춥니다"""
    a = clamp_clock(start, total)
    end = a + max(0.0, _f(length, 0.0))
    return clamp_clock(end, total)


def next_play_clock(t, total=None, step=NUDGE_SMALL):
    """▶ 1초 넘김 — 다음에 보여 줄 시점. 영상 끝에 닿았으면 None(자동 정지)"""
    total = float(total or 0.0)
    cur = clamp_clock(t, total or None)
    if total > 0 and cur >= total - 1e-6:
        return None
    nxt = clamp_clock(cur + float(step), total or None)
    if total > 0 and nxt <= cur + 1e-6:
        return None
    return nxt


def extract_frame(ffmpeg, video, t, out_png, size=None, total=None):
    """그 시각의 실제 영상 프레임 한 장 — -ss 를 입력 앞에 두어 빠르게(수십 ms)."""
    video = Path(video)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    t = clamp_clock(t, total)
    tries = [t]
    if total and float(total) > 0:
        # 영상 끝 정각에는 다음 프레임이 없어 한 장이 안 나올 수 있습니다 — 조금씩 앞당겨 재시도
        tries = [min(t, max(0.0, float(total) - FRAME_TAIL)),
                 min(t, max(0.0, float(total) - 0.5)),
                 min(t, max(0.0, float(total) - 2.0))]
    last = ""
    for at in dict.fromkeys(round(float(x), 3) for x in tries):
        cmd = [ffmpeg or "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
               "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-an", "-sn",
               "-threads", "0"]
        if size:
            cmd += ["-vf", f"scale={max(2, int(size[0]))}:{max(2, int(size[1]))}:flags=lanczos"]
        cmd += [str(out_png)]
        r = subprocess.run(cmd, capture_output=True, creationflags=sm.NOWIN)
        if r.returncode == 0 and out_png.exists() and out_png.stat().st_size > 0:
            return out_png
        last = (r.stderr or b"").decode("utf-8", "replace")[-200:]
    raise RuntimeError("프레임을 읽지 못했습니다: " + last)


def segment_rows(S):
    """설정 → 구간 4칸 [{'no','on','start','end'}] (글자는 사용자가 적은 그대로)"""
    rows = []
    for i in range(1, SEGMENTS + 1):
        rows.append({"no": i, "on": bool(S.get(f"구간{i}사용")),
                     "start": str(S.get(f"구간{i}시작") or "").strip(),
                     "end": str(S.get(f"구간{i}끝") or "").strip()})
    return rows


def enabled_segments(S, total=None):
    """켜 둔 구간 [(번호, 시작초, 끝초)] — 끝이 비었거나 0 이면 영상 끝까지(0)
    켰는데 시작·끝을 모두 비웠으면 '영상 전체'로 봅니다(v1.1.0 과 같은 기본값)."""
    segs = []
    empty_on = False
    for row in segment_rows(S):
        if not row["on"]:
            continue
        if not row["start"].strip() and not row["end"].strip():
            empty_on = True               # 빈 칸 — 다른 칸에 값이 있으면 건너뜀
            continue
        start = parse_timecode(row["start"])
        end = parse_timecode(row["end"]) if row["end"].strip() else 0.0
        if end and end <= start:
            raise ValueError(f"구간 {row['no']}: 끝({row['end']})이 시작({row['start']})보다 앞섭니다.")
        if total and start >= total:
            raise ValueError(f"구간 {row['no']}: 시작({row['start']})이 영상 길이({fmt_clock(total)})보다 깁니다.")
        segs.append((row["no"], start, end))
    if not segs and empty_on:
        return [(1, 0.0, 0.0)]            # 전체 영상
    return segs


def unique_path(path):
    """같은 이름이 있으면 _2, _3 … 을 붙입니다 (기존 파일을 지우지 않음)"""
    path = Path(path)
    if not path.exists():
        return path
    i = 2
    while True:
        p = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not p.exists():
            return p
        i += 1


def segment_outputs(video, out_dir, segs):
    """구간별 저장 파일 경로 — 한 개면 예전 이름(_가로.mp4), 여러 개면 _구간1.mp4 …"""
    video = Path(video)
    out_dir = Path(out_dir)
    if len(segs) == 1:
        no, start, end = segs[0]
        tag = "가로" if not start else f"가로_{int(start)}s"
        return [out_dir / f"{video.stem}_{tag}.mp4"]
    return [out_dir / f"{video.stem}_구간{no}.mp4" for no, _s, _e in segs]


def make_landscape_segments(ffmpeg, ffprobe, video, out_dir, S, logos, segments=None,
                            progress=None, should_stop=None):
    """구간 1~4 를 차례대로 잘라 각각 다른 MP4 로 저장합니다.
    돌려주는 값: [{'no','path','start','end','duration'}, …]"""
    video = Path(video).resolve()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = duration_of(ffprobe, video)
    segs = list(segments) if segments is not None else enabled_segments(S, total)
    if not segs:
        raise ValueError("자를 구간이 없습니다 — 구간을 하나 이상 켜고 시작·끝을 적어 주세요.")
    targets = segment_outputs(video, out_dir, segs)
    made = []
    for i, ((no, start, end), target) in enumerate(zip(segs, targets), 1):
        if should_stop and should_stop():
            break
        out = unique_path(target)
        s, dur = clamp_range(start, end, total)
        head = f"[{i}/{len(segs)}] 구간 {no}"
        if progress:
            progress(f"{head}: {fmt_clock(s)} ~ {fmt_clock(s + dur)} ({dur:.1f}초) → {out.name}")
        res = make_landscape(ffmpeg, ffprobe, video, out, S, logos, start, end,
                             progress=progress, should_stop=should_stop)
        if res is None:
            break
        made.append({"no": no, "path": Path(res), "start": s, "end": s + dur, "duration": dur})
    return made


# ---------------------------------------------------------------- 파란 배경 자동 찾기
# (뉴스 스튜디오의 파란 배경 대신 그림·영상이 나오는 구간을 찾습니다)
BLUE_ROI_LEFT = (0.05, 0.20, 0.10, 0.55)     # 왼쪽 위 — 앵커 뒤 배경
BLUE_ROI_RIGHT = (0.55, 0.90, 0.10, 0.55)    # 오른쪽 위 — 앵커 뒤 배경
BLUE_ROIS = (BLUE_ROI_RIGHT, BLUE_ROI_LEFT)  # (예전 순서 — 오른쪽, 왼쪽)


def _region_blue_ratio(a):
    """영역(높이×너비×3) 안에서 '진한 파랑' 픽셀 비율 (0~1)"""
    import numpy as np
    if a.size == 0:
        return 0.0
    a = a.astype(np.float32) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(-1)
    mn = a.min(-1)
    d = mx - mn
    sat = np.where(mx > 0, d / np.maximum(mx, 1e-6), 0.0)
    den = np.where(d > 0, d, 1.0)
    hue = np.where(mx == r, 60.0 * (((g - b) / den) % 6.0),
                   np.where(mx == g, 60.0 * (((b - r) / den) + 2.0),
                            60.0 * (((r - g) / den) + 4.0)))
    mask = (hue >= 195) & (hue <= 255) & (sat >= 0.40) & (mx >= 0.12)
    return float(mask.sum()) / float(mask.size)


def _roi_ratio(rgb, roi):
    """프레임의 한 ROI(비율 좌표 x1,x2,y1,y2) 만 따로 계산한 파랑 비율"""
    h, w = rgb.shape[:2]
    x1, x2, y1, y2 = roi
    return _region_blue_ratio(rgb[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)])


def _blue_ratios(rgb):
    """좌측 상단·우측 상단을 각각 따로 계산 → (왼쪽, 오른쪽)

    v1.2.3 — 예전에는 두 ROI 를 합쳐 평균을 냈기 때문에, 리포트 중 한쪽에만
    파란 하늘·바다·CG 가 나와도 0.35 를 넘어 리포트 중간을 잘라 버렸습니다.
    이제 양쪽이 '동시에' 스튜디오 파랑일 때만 파란 화면으로 봅니다.
    """
    return _roi_ratio(rgb, BLUE_ROI_LEFT), _roi_ratio(rgb, BLUE_ROI_RIGHT)


def _blue_ratio(rgb, rois=BLUE_ROIS):
    """(참고용) 두 ROI 를 합친 평균 — v1.2.2 까지 자동 찾기가 쓰던 값

    자동 찾기는 v1.2.3 부터 _blue_ratios() 의 min() 을 씁니다.
    """
    vals = [_roi_ratio(rgb, roi) for roi in rois]
    return sum(vals) / len(vals) if vals else 0.0


def studio_blue(rgb, thr=0.35):
    """이 화면이 '파란 스튜디오' 인지 — 좌·우 상단이 모두 파랑일 때만 참"""
    left, right = _blue_ratios(rgb)
    return min(left, right) >= float(thr)


# ---------------------------------------------------------------- 기준 스튜디오 화면 비교 (v1.3.2)
#   "파란색인가" 대신 "미리 등록한 스튜디오 화면과 같은가"로 판단합니다.
#   파란 하늘·바다·CG·주요단신 그래픽은 파란 비율이 높아도 기준 화면과 색 배치가 달라 걸러집니다.
STUDIO_ROIS = (BLUE_ROI_LEFT, BLUE_ROI_RIGHT)      # (왼쪽 위, 오른쪽 위) — 앵커 뒤 배경
_STUDIO_CACHE = {}                                 # (경로, 크기, 수정시각) → 서명


def _small_cells(rgb, roi, cell=STUDIO_CELL):
    """ROI 한 곳을 cell×cell 로 줄인 RGB 배열(0~255) — 색 배치를 몇십 개 숫자로 줄입니다"""
    import numpy as np
    from PIL import Image
    a = np.asarray(rgb)
    h, w = a.shape[:2]
    x1, x2, y1, y2 = roi
    crop = a[max(0, int(y1 * h)):max(1, int(y2 * h)),
             max(0, int(x1 * w)):max(1, int(x2 * w))]
    if crop.size == 0:
        return np.zeros((cell, cell, 3), dtype=np.float32)
    im = Image.fromarray(np.ascontiguousarray(crop[:, :, :3].astype(np.uint8)), "RGB")
    return np.asarray(im.resize((cell, cell), Image.BILINEAR), dtype=np.float32)


def studio_signature(rgb, cell=STUDIO_CELL):
    """프레임 → 좌·우 위 모서리 색 배치 서명 (배열 2개)"""
    return tuple(_small_cells(rgb, roi, cell) for roi in STUDIO_ROIS)


def signature_distance(sig, ref):
    """두 서명의 평균 차이(MAE, 0~255) — 0 에 가까울수록 같은 화면"""
    import numpy as np
    vals = [float(np.abs(a - b).mean()) for a, b in zip(sig, ref) if a is not None and b is not None]
    return sum(vals) / len(vals) if vals else 999.0


def load_studio_refs(paths, cell=STUDIO_CELL):
    """등록한 기준 화면 파일들 → 서명 목록 (없거나 깨진 파일은 건너뜁니다)

    같은 파일을 매번 다시 읽지 않도록 (경로·크기·수정시각) 으로 기억해 둡니다."""
    import numpy as np
    from PIL import Image
    refs = []
    for p in paths or []:
        p = Path(str(p or "").strip())
        if not p.is_file():
            continue
        try:
            st = p.stat()
            key = (str(p.resolve()), int(st.st_size), int(st.st_mtime_ns), int(cell))
        except OSError:
            continue
        sig = _STUDIO_CACHE.get(key)
        if sig is None:
            try:
                with Image.open(p) as im:
                    sig = studio_signature(np.asarray(im.convert("RGB")), cell)
            except Exception as e:
                sm.log(f"  · 기준 화면을 읽지 못했습니다: {p.name} ({e})")
                continue
            _STUDIO_CACHE[key] = sig
        refs.append(sig)
    return refs


def studio_distance(rgb, refs, cell=STUDIO_CELL):
    """가장 비슷한 기준 화면과의 차이(MAE). 기준이 없으면 None"""
    if not refs:
        return None
    sig = studio_signature(rgb, cell)
    return min(signature_distance(sig, ref) for ref in refs)


def is_studio_screen(rgb, refs=None, mae_thr=STUDIO_MAE, blue_thr=0.35, bright_min=0.05):
    """이 화면이 '스튜디오' 인가 — (스튜디오인가, 잰 값, 무엇으로 봤는지)

    · 기준 화면이 등록돼 있으면: 좌·우 위 모서리 색 배치가 기준과 충분히 비슷할 때만 스튜디오
    · 등록이 없으면: 예전처럼 좌·우가 모두 진한 파랑일 때 스튜디오(폴백)
    돌려주는 값: (bool, 차이 또는 파랑비율, '기준화면'/'파랑'/'어두움')
    """
    import numpy as np
    a = np.asarray(rgb)
    bright = float(a.mean()) / 255.0 if a.size else 0.0
    if refs:
        dist = studio_distance(a, refs)
        return bool(bright >= bright_min and dist is not None and dist <= float(mae_thr)), \
            (999.0 if dist is None else float(dist)), "기준화면"
    left, right = _blue_ratios(a)
    ratio = min(left, right)
    return bool(ratio >= float(blue_thr) and bright >= bright_min), float(ratio), "파랑"


def _non_blue_runs(flags, step, min_duration, hold, merge_gap):
    """초당 판정(True=그림 배경) → [(시작, 끝)] — 잠깐 번쩍임은 무시, 짧은 구간은 버림"""
    n = len(flags)
    runs = []
    i = 0
    while i < n:
        if not flags[i]:
            i += 1
            continue
        s = i
        last_true = i
        blue_from = None
        j = i
        while j < n:
            if flags[j]:
                last_true = j
                blue_from = None
            else:
                if blue_from is None:
                    blue_from = j
                if (j - blue_from + 1) * step >= hold:
                    break
            j += 1
        dur = (last_true - s + 1) * step
        if dur >= min_duration:
            runs.append((s * step, (last_true + 1) * step))
        i = max(j, i + 1)
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] <= merge_gap:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


# ---------------------------------------------------------------- "기자입니다" 멘트 확인
def _norm_text(text):
    """비교용 — 띄어쓰기·문장부호를 지웁니다 ('기자 입니다.' → '기자입니다')"""
    return re.sub(r"[\s.,!?·…\"'“”‘’()\[\]{}<>~\-—_/]", "", str(text or ""))


def find_reporter_endings(words, marks=REPORTER_MARKS, loose=True,
                          loose_skip=("단신입니다", "날씨입니다", "광고입니다", "소식입니다")):
    """단어 목록 [(시작, 끝, 글자), …] → '기자입니다' 로 끝난 발화의 끝 시각 목록

    음성 인식이 '기자' / '입니다' 로 쪼개 놓아도 세 조각까지 합쳐 보고 찾습니다.
    v1.3.2 — 회사명을 박지 않고도 '뉴스 … 입니다' · '…입니다' 로 끝나는 짧은 마무리도 봅니다
      (예: 'UBC뉴스 전영주입니다'). 단신·날씨·광고 안내처럼 리포트 끝이 아닌 마무리는 뺍니다.
    """
    out = []
    buf = []
    for _t0, t1, text in (words or []):
        piece = _norm_text(text)
        if not piece:
            continue
        buf.append(piece)
        joined = "".join(buf[-3:])
        if any(joined.endswith(m) for m in marks):
            out.append(float(t1))
            buf.clear()
            continue
        if loose and joined.endswith("입니다"):
            tail = "".join(buf[-2:])[-16:]
            if not any(tail.endswith(skip) for skip in loose_skip):
                out.append(float(t1))
                buf.clear()
    return sorted(out)


def snap_and_split(start, end, endings, min_len=REPORT_MIN, max_len=REPORT_MAX, pad=REPORTER_PAD):
    """'기자입니다' 가 끝난 지점들로 구간을 나누고 끝을 맞춥니다.

    · 각 멘트 끝 + 여유(pad)를 자를 지점으로 보고, 그 지점이 들어오면 그 앞을 한 리포트로 봅니다.
    · min_len(기본 60초) 보다 짧아지는 지점은 자르지 않고 지나갑니다.
      (한 리포트가 짧게 잘려 사라지는 것보다, 남겨 두는 편이 낫습니다)
    · 결과는 [(시작, 끝)] — min_len 보다 짧은 조각은 뻐립니다.
    """
    start = float(start)
    end = float(end)
    if end <= start:
        return []
    cuts = []
    for e in sorted(float(x) for x in (endings or ())):
        cut = min(end, e + float(pad))
        if cut <= start or cut >= end:
            continue
        if cut - start < min_len:
            continue                                   # 첫 조각이 1분보다 짧음 — 자르지 않음
        if cuts and cut - cuts[-1] < min_len:
            continue                                   # 앞에서 자른 뒤 1분이 안 됨
        cuts.append(cut)
    bounds = [start] + cuts + [end]
    out = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a >= min_len:
            out.append((a, b))
    if not out:
        out.append((start, end))                      # 나눌 수 없었음 — 시각 판정 그대로
    return out


def refine_with_reporter_marks(segments, transcribe, min_len=REPORT_MIN, max_len=REPORT_MAX,
                               pad=REPORTER_PAD, progress=None, should_stop=None,
                               max_seconds=SPEECH_MAX_SECONDS):
    """시각으로 찾은 구간을 '기자입니다' 멘트 기준으로 다듬습니다.

    transcribe(시작, 길이) → [(시작, 끝, 글자), …] (구간 기준 시간) 또는 []
    · 끝이 멘트에 맞춰지거나 붙은 구간이 나뉘면 '보정': '멘트' 로 표시합니다.
    · 음성 인식을 쓸 수 없으면(미설치·실패) 원래 구간을 그대로 돌려줍니다(폴백).
    """
    out = []
    used = 0.0
    skipped = 0
    for seg in segments or []:
        if should_stop and should_stop():
            break
        s, e = float(seg["start"]), float(seg["end"])
        dur = e - s
        marks = []
        if transcribe and used + dur <= float(max_seconds):
            used += dur
            if progress:
                progress(f"「기자입니다」 멘트 확인 중… {fmt_clock(s)} ~ {fmt_clock(e)}")
            try:
                words = transcribe(s, dur) or []
            except Exception as exc:
                sm.log(f"  ※ 그 구간의 멘트 확인을 건너뜁니다: {exc}")
                words = []
            marks = [s + t for t in find_reporter_endings(words)]
        elif transcribe:
            skipped += 1
        parts = [(s, e)]
        if marks:
            parts = snap_and_split(s, e, marks, min_len, max_len, pad)
        for a, b in parts:
            item = dict(seg)
            item["start"] = round(a, 1)
            item["end"] = round(b, 1)
            item["duration"] = round(b - a, 1)
            item["멘트"] = len(marks)
            item["보정"] = "멘트" if marks else ""
            out.append(item)
        if marks and len(parts) > 1:
            sm.log(f"  · 「기자입니다」 멘트 {len(marks)}곳 기준으로 {fmt_clock(s)}~{fmt_clock(e)} "
                   f"구간을 {len(parts)}개로 나눴습니다")
    if skipped and progress:
        progress(f"  ※ 영상이 길어 뒤쪽 {skipped}개 구간은 그림 판정만으로 정리했습니다")
    return out


def _sample_flags(ffmpeg, video, start, dur, sample_fps=FINE_FPS, width=160, height=90,
                  blue_thr=0.35, progress=None, should_stop=None,
                  label="그림 배경 찾는 중…", skip_nokey=False,
                  studio_refs=None, mae_thr=STUDIO_MAE):
    """영상 일부를 작은 그림으로 받아 [샘플별 '그림 배경' 판정]을 만듭니다.

    · 기준 스튜디오 화면(studio_refs)을 하나라도 등록했으면, 좌·우 위 모서리 색 배치가
      기준 화면과 임계(mae_thr) 이내로 비슷할 때만 '스튜디오' 로 봅니다 (v1.3.2 기본).
      파란 하늘·바다·CG·주요단신 그래픽은 파란 비율이 높아도 기준과 달라 걸러집니다.
    · 등록한 기준 화면이 없을 때는 예전처럼 양쪽 위가 모두 진한 파랑이면 '스튜디오'
      (한쪽만 파란 리포트는 끊기지 않습니다).
    · skip_nokey=True 이면 키프레임만 받아 훨씬 빠릅니다(성긴 1단계 전용).
    돌려주는 값: (times, flags, ratios, maes, err)
      times[i] 는 영상 기준 시각(초), ratios[i] 는 파랑 비율, maes[i] 는 기준과의 차이
    """
    import numpy as np
    w, h = max(8, int(width)), max(8, int(height))
    step = 1.0 / max(0.05, float(sample_fps))
    start = max(0.0, _f(start, 0.0))
    dur = max(0.05, _f(dur, 0.0))
    frame_bytes = w * h * 3
    cmd = [ffmpeg or "ffmpeg", "-hide_banner", "-loglevel", "error"]
    if skip_nokey:
        cmd += ["-skip_frame", "nokey"]
    cmd += ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-threads", "0",
            "-i", str(video), "-an", "-sn",
            "-vf", f"fps={float(sample_fps):g},scale={w}:{h}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=sm.NOWIN)
    flags, ratios, times, maes = [], [], [], []
    refs = list(studio_refs or [])
    n = 0
    try:
        while True:
            if should_stop and should_stop():
                break
            buf = proc.stdout.read(frame_bytes)
            if not buf or len(buf) < frame_bytes:
                break
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 3))
            bright = float(arr.mean()) / 255.0
            left, right = _blue_ratios(arr)
            ratio = min(left, right)      # 양쪽이 모두 파랑일 때만 '파란 스튜디오'
            if refs:
                # 기준 스튜디오 화면과의 차이 — 가까우면 스튜디오, 아니면 그림 배경
                mae = studio_distance(arr, refs)
                studio = (mae is not None) and (mae <= float(mae_thr))
            else:
                mae = None
                studio = ratio >= float(blue_thr)
            # 아주 어두운 화면(검은 자막·페이드)은 파랑으로 봐서 잘못 자르지 않게 합니다
            flags.append(bool((not studio) and bright >= 0.05))
            ratios.append(ratio)
            maes.append(mae)
            times.append(start + n * step)
            n += 1
            if progress and n % 40 == 0:
                progress(f"{label} {n * step:.0f}초 / {dur:.0f}초")
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        if proc.poll() is None:
            proc.kill()
        err = (proc.stderr.read() or b"").decode("utf-8", "replace")[-300:] if proc.stderr else ""
        proc.wait()
    return times, flags, ratios, maes, err


def _refine_edge(ffmpeg, video, t, s0, dur, kind, blue_thr, width, height,
                 should_stop=None, window=REFINE_WINDOW, studio_refs=None, mae_thr=STUDIO_MAE):
    """성긴 탐색이 찾은 전환점(t)을 ±window 초만 1초 단위로 다시 봐 정확히 맞춥니다.

    kind='start' → 파랑→그림으로 바뀌는 순간, kind='end' → 그림→파랑으로 바뀌는 순간.
    확실한 전환을 못 찾으면 성긴 값(t)을 그대로 돌려줍니다."""
    rel = max(0.0, min(float(dur), _f(t, 0.0) - s0))
    a = max(0.0, rel - float(window))
    b = min(float(dur), rel + float(window))
    if b - a < 1.0:
        return t
    times, flags, _ratios, _maes, _err = _sample_flags(
        ffmpeg, video, s0 + a, b - a, sample_fps=FINE_FPS, width=width, height=height,
        blue_thr=blue_thr, should_stop=should_stop, label="경계 확인(2/2)…",
        studio_refs=studio_refs, mae_thr=mae_thr)
    n = len(flags)
    if n == 0:
        return t
    step = FINE_FPS and (1.0 / FINE_FPS)
    cands = []
    if kind == "start":
        for i in range(1, n):                 # 파랑 → 그림 (창 첫 샘플은 판단하지 않음)
            if flags[i] and not flags[i - 1]:
                cands.append(s0 + a + i * step)
    else:
        for i in range(0, n - 1):             # 그림 → 파랑
            if flags[i] and not flags[i + 1]:
                cands.append(s0 + a + (i + 1) * step)
    if not cands:
        return t
    return min(cands, key=lambda x: abs(x - float(t)))


def keyframe_interval(ffprobe, video, max_packets=600):
    """키프레임 간격(초)을 앞부분 패킷만 읽어 빠르게 어림합니다 (v1.3.0).

    1단계는 키프레임만 받아 빠르게 훑기 때문에, 키프레임 간격이 길면 경계가 그만큼
    어긋날 수 있습니다. 그 폭을 알기 위해 전환점 주변을 다시 볼 범위를 넓히는 데 씁니다."""
    if not ffprobe:
        return 0.0
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0",
                            "-read_intervals", f"%+#{int(max_packets)}", str(video)],
                           capture_output=True, text=True, creationflags=sm.NOWIN, timeout=30)
        times = []
        for line in (r.stdout or "").splitlines():
            parts = line.strip().split(",")
            if len(parts) >= 2 and "K" in parts[1]:
                try:
                    times.append(float(parts[0]))
                except ValueError:
                    pass
        gaps = [b - a for a, b in zip(times, times[1:]) if b - a > 0.05]
        if gaps:
            gaps.sort()
            return float(gaps[len(gaps) // 2])
    except Exception:
        pass
    return 0.0


def _merge_runs(runs, gap=1.0):
    """가까운 구간을 하나로 — [(시작, 끝)]"""
    out = []
    for a, b in sorted(runs):
        if b <= a:
            continue
        if out and a - out[-1][1] <= float(gap):
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _extend_tail(ffmpeg, video, run, s0, dur, blue_thr, width, height,
                 should_stop=None, span=TAIL_SPAN, studio_refs=None, mae_thr=STUDIO_MAE):
    """영상 마지막 부분을 1초 단위로 다시 봐 끝을 맞춥니다.

    1단계는 키프레임만 받아 마지막 몇 초(키프레임 간격)를 놓칠 수 있어,
    마지막 구간이 영상 끝 근처까지 이어지면 실제 마지막 그림 시점까지 늘려 줍니다.
    v1.3.2 — 성긴 탐색이 끝을 조금 앞에서 끊었을 때도(키프레임 간격만큼) 놓치지 않게
    '영상 끝 - (마지막 확인 길이)' 안에서 시작하는 구간은 다시 봅니다."""
    a, b = run
    tail = min(float(span), float(dur))
    coarse_step = 1.0 / max(0.05, COARSE_FPS)
    if tail <= 0 or b < s0 + dur - max(float(span), 3 * coarse_step) - 1.0:
        return run
    times, flags, _ratios, _maes, _err = _sample_flags(
        ffmpeg, video, s0 + dur - tail, tail, sample_fps=FINE_FPS, width=width, height=height,
        blue_thr=blue_thr, should_stop=should_stop, label="마지막 부분 확인…",
        studio_refs=studio_refs, mae_thr=mae_thr)
    if not flags:
        return run
    last = max((i for i, f in enumerate(flags) if f), default=None)
    if last is None:
        return run
    end = min(s0 + dur, s0 + dur - tail + (last + 1) * (1.0 / FINE_FPS))
    return (a, max(b, end)) if end > b else run


def detect_non_blue_segments(ffmpeg, video, start=0.0, end=0.0, sample_fps=FINE_FPS,
                             width=160, height=90, blue_thr=0.35,
                             min_duration=MIN_SEGMENT_DEFAULT,
                             hold=2.5, merge_gap=1.0, progress=None, should_stop=None,
                             ffprobe=None, S=None, speech=False, two_stage=True,
                             studio_refs=None, mae_thr=STUDIO_MAE):
    """파란 스튜디오 배경이 아닌(그림·영상 배경) 구간을 찾습니다.

    v1.3.2 — 기준 스튜디오 화면(studio_refs)을 등록해 두면 '파란색인가' 대신
      '이 화면과 같은가'로 판단합니다(파란 하늘·바다·CG·주요단신 오인 방지).
      등록이 없으면 예전처럼 좌·우 파랑 비율로 판단합니다.
    v1.3.0 — 두 단계로 빠르게 찾습니다(화면 인식만, 기본).
      1단계: 4초에 1장(0.25fps) · 키프레임만 받아 전체를 빠르게 훑어 대략의 구간을 잡습니다.
      2단계: 파랑↔그림이 바뀐 지점 ±5초만 1초 단위로 다시 봐 시작·끝을 정확히 맞춥니다.
      120초보다 짧은 영상은 예전처럼 한 번에 1초 단위로 봅니다.
    · speech=True 로 직접 부를 때만 "○○○ 기자입니다" 멘트 보정을 합니다(프로그램 기본값은 꺼짐).
    돌려주는 값: [{'start','end','duration','blue_ratio','mae','멘트','보정'}, …]"""
    video = Path(video).resolve()
    total = (sm.video_duration(ffprobe, video) if ffprobe else 0.0) or _video_seconds(ffmpeg, video)
    s0, dur = clamp_range(start, end, total)
    if not dur or not total:
        raise RuntimeError("영상 길이를 알 수 없어 구간을 찾지 못했습니다.")
    min_dur = float(min_duration)
    refs = list(studio_refs or [])
    fast = bool(two_stage) and dur >= SHORT_SCAN_SECONDS
    if fast:
        cw, ch = max(48, int(width) // 2), max(27, int(height) // 2)
        if progress:
            progress(f"빠른 탐색(1/2)… {fmt_clock(s0)} ~ {fmt_clock(s0 + dur)} "
                     f"(4초에 1장씩 훑습니다)")
        _times, flags, ratios, maes, err = _sample_flags(
            ffmpeg, video, s0, dur, sample_fps=COARSE_FPS, width=cw, height=ch,
            blue_thr=blue_thr, progress=progress, should_stop=should_stop,
            label="빠른 탐색(1/2)…", skip_nokey=True, studio_refs=refs, mae_thr=mae_thr)
        if not flags:                      # 키프레임 건너뛰기가 안 되는 형식 — 보통 방식으로
            _times, flags, ratios, maes, err = _sample_flags(
                ffmpeg, video, s0, dur, sample_fps=COARSE_FPS, width=cw, height=ch,
                blue_thr=blue_thr, progress=progress, should_stop=should_stop,
                label="빠른 탐색(1/2)…", studio_refs=refs, mae_thr=mae_thr)
        if not flags:
            raise RuntimeError("영상에서 장면을 읽지 못했습니다" + (f": {err}" if err else ""))
        step = 1.0 / COARSE_FPS
        # 키프레임 간격이 길면 1단계 경계가 그만큼 어긋날 수 있어, 다시 볼 범위를 넓힙니다.
        gop = keyframe_interval(ffprobe, video)
        window = max(REFINE_WINDOW, (gop + 1.0) if gop else 0.0)
        coarse = _non_blue_runs(flags, step, max(1.0, min_dur - max(step * 1.5, gop)),
                                max(float(hold), step), max(float(merge_gap), step * 1.5))
        coarse = [(s0 + a, min(s0 + dur, s0 + b)) for a, b in coarse]
        if coarse and progress:
            progress(f"대략 {len(coarse)}개 구간을 찾았습니다 — 경계를 1초 단위로 맞추는 중…")
        runs = []
        for k, (a, b) in enumerate(coarse, 1):
            if should_stop and should_stop():
                break
            if progress:
                progress(f"경계 확인(2/2)… {k}/{len(coarse)} ({fmt_clock(a)} 부근)")
            na = _refine_edge(ffmpeg, video, a, s0, dur, "start", blue_thr, width, height,
                              should_stop=should_stop, window=window,
                              studio_refs=refs, mae_thr=mae_thr)
            nb = _refine_edge(ffmpeg, video, b, s0, dur, "end", blue_thr, width, height,
                              should_stop=should_stop, window=window,
                              studio_refs=refs, mae_thr=mae_thr)
            if nb - na >= 1.0:
                runs.append((na, nb))
        if runs:
            runs[-1] = _extend_tail(ffmpeg, video, runs[-1], s0, dur, blue_thr, width, height,
                                    should_stop=should_stop,
                                    studio_refs=refs, mae_thr=mae_thr)
        runs = _merge_runs(runs, float(merge_gap))
        sample_times = [s0 + i * step for i in range(len(flags))]
    else:
        if progress:
            progress(f"그림 배경 찾는 중… {fmt_clock(s0)} ~ {fmt_clock(s0 + dur)} (1초에 1장)")
        _times, flags, ratios, maes, err = _sample_flags(
            ffmpeg, video, s0, dur, sample_fps=sample_fps, width=width, height=height,
            blue_thr=blue_thr, progress=progress, should_stop=should_stop,
            studio_refs=refs, mae_thr=mae_thr)
        if not flags:
            raise RuntimeError("영상에서 장면을 읽지 못했습니다" + (f": {err}" if err else ""))
        step = 1.0 / max(0.1, float(sample_fps))
        runs = [(s0 + a, s0 + b) for a, b in
                _non_blue_runs(flags, step, min_dur, float(hold), float(merge_gap))]
        sample_times = [s0 + i * step for i in range(len(flags))]
    out = []
    for a, b in runs:
        a = min(s0 + dur, max(s0, a))
        b = min(s0 + dur, max(s0, b))
        if b - a < 1.0 or b - a < min_dur - 1e-6:
            continue
        idx = [i for i, t in enumerate(sample_times) if a - 0.01 <= t <= b]
        mean_ratio = (sum(ratios[i] for i in idx) / len(idx)) if idx else 0.0
        got = [maes[i] for i in idx if i < len(maes) and maes[i] is not None]
        mean_mae = (sum(got) / len(got)) if got else None
        item = {"start": round(a, 1), "end": round(b, 1),
                "duration": round(b - a, 1), "blue_ratio": round(mean_ratio, 3),
                "멘트": 0, "보정": ""}
        if mean_mae is not None:
            item["mae"] = round(mean_mae, 1)
        out.append(item)
    if progress:
        progress(f"그림 배경 구간 {len(out)}개를 찾았습니다")
    if out and speech:
        out = _refine_speech(ffmpeg, video, out, S, progress, should_stop)
    return out


def speech_windows(start, end, tail=SPEECH_TAIL, long=SPEECH_LONG, skip=SPEECH_MID_SKIP):
    """음성 확인에 쓸 [구간] 목록 [(창 시작, 길이)] — 전체를 다 듣지 않습니다.

    · 보통은 구간 끝 tail(20초)만 — "기자입니다" 는 리포트가 끝나는 곳에 있습니다.
    · 3분(long) 이상 긴 구간만 앞 skip(80초) 뒤부터 끝 전 tail 까지를 더 확인해
      붙어 있는 리포트 2개를 나눌 수 있게 합니다.
    v1.3.0 — CPU 에서도 몇 분이 아니라 몇 초 안에 끝나게 하는 핵심입니다."""
    s, e = float(start), float(end)
    dur = e - s
    if dur <= 0:
        return []
    if dur <= tail + 1.0:
        return [(s, dur)]
    out = [(e - tail, tail)]
    if dur >= float(long):
        a = s + float(skip)
        b = e - tail
        if b - a >= 20.0:
            out.insert(0, (a, b - a))
    return out


def refine_with_speech_windows(segments, transcribe, min_len=REPORT_MIN, max_len=REPORT_MAX,
                               pad=REPORTER_PAD, progress=None, should_stop=None,
                               max_seconds=SPEECH_MAX_SECONDS):
    """구간 끝만 골라 듣고 "기자입니다" 로 끝점을 맞춥니다 (v1.3.0).

    transcribe(창 시작, 길이) → [(창 기준 시작, 끝, 글자), …]
    · 창을 나눠 듣기 때문에 음성 인식 시간이 구간 길이와 상관없이 짧습니다.
    · 긴 구간은 가운데도 들어 붙어 있는 리포트를 나눕니다.
    """
    out = []
    used = 0.0
    skipped = 0
    for seg in segments or []:
        if should_stop and should_stop():
            break
        s, e = float(seg["start"]), float(seg["end"])
        marks = []
        windows = speech_windows(s, e)
        for (wa, wd) in windows:
            if should_stop and should_stop():
                break
            if transcribe and used + wd <= float(max_seconds):
                used += wd
                if progress:
                    progress(f"「기자입니다」 멘트 확인 중… {fmt_clock(wa)} ~ {fmt_clock(wa + wd)} "
                             f"({wd:.0f}초)")
                try:
                    words = transcribe(wa, wd) or []
                except Exception as exc:
                    sm.log(f"  ※ 그 구간의 멘트 확인을 건너뜁니다: {exc}")
                    words = []
                marks += [wa + t for t in find_reporter_endings(words)]
            elif transcribe:
                skipped += 1
        marks = sorted(set(round(m, 3) for m in marks))
        parts = [(s, e)]
        if marks:
            parts = snap_and_split(s, e, marks, min_len, max_len, pad)
        for a, b in parts:
            item = dict(seg)
            item["start"] = round(a, 1)
            item["end"] = round(b, 1)
            item["duration"] = round(b - a, 1)
            item["멘트"] = len(marks)
            item["보정"] = "멘트" if marks else ""
            out.append(item)
        if marks and len(parts) > 1:
            sm.log(f"  · 「기자입니다」 멘트 {len(marks)}곳 기준으로 {fmt_clock(s)}~{fmt_clock(e)} "
                   f"구간을 {len(parts)}개로 나눴습니다")
    if skipped and progress:
        progress(f"  ※ 음성 인식 길이 상한을 넘어 {skipped}개는 그림 판정만으로 정리했습니다")
    return out


def _refine_speech(ffmpeg, video, segs, S, progress=None, should_stop=None):
    """음성 인식으로 "기자입니다" 멘트를 찾아 구간을 다듬습니다 (없으면 그대로).

    v1.3.0 — 구간 전체가 아니라 끝 20초(긴 구간은 가운데도)만 듣습니다."""
    S = dict(S or {})
    if not sm.whisper_available():
        if progress:
            progress("  ※ 음성 인식(faster-whisper)이 없어 그림 판정만으로 찾았습니다 — "
                     "'실행.bat' 또는 [구성요소 설치]로 받으면 멘트 기준으로 더 정확해집니다")
        return segs
    sub = {"모델": S.get("모델") or "", "언어": S.get("언어") or "ko",
           "부호제거": True, "최대글자": 24, "가속": S.get("가속") or "자동"}
    with tempfile.TemporaryDirectory(prefix="ment_") as td:
        tmp = Path(td)

        def run(s, d):
            return sm.transcribe(ffmpeg, video, s, d, tmp, sub)

        refined = refine_with_speech_windows(segs, run, progress=progress,
                                            should_stop=should_stop)
    changed = sum(1 for s in refined if s.get("보정"))
    if progress:
        progress(f"「기자입니다」 멘트 기준 보정 — {changed}개 구간" if changed
                 else "「기자입니다」 멘트를 찾지 못해 그림 판정 그대로 두었습니다")
    return refined


def _video_seconds(ffmpeg, video):
    """ffprobe 가 없어도 되는 영상 길이 — ffmpeg -i 로 읽습니다"""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)],
                           capture_output=True, text=True, creationflags=sm.NOWIN, timeout=60)
        text = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)", text)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def detection_slots(segments, limit=SEGMENTS):
    """찾은 구간 → 구간 1~4 에 넣을 값 [{'on','start','end'}] (MM:SS 글자)"""
    slots = []
    for i in range(limit):
        if i < len(segments):
            seg = segments[i]
            slots.append({"on": True, "start": fmt_clock(seg["start"]), "end": fmt_clock(seg["end"])})
        else:
            slots.append({"on": False, "start": "", "end": ""})
    return slots


def make_landscape(ffmpeg, ffprobe, video, out, S, logos, start=0.0, end=0.0,
                   progress=None, should_stop=None):
    """16:9 영상 한 개 만들기 — 만든 파일 경로를 돌려줍니다."""
    video = Path(video).resolve()
    out = Path(out).resolve()
    total = duration_of(ffprobe, video)
    start, dur = clamp_range(start, end, total)
    S = dict(S)
    if not dur:
        raise ValueError("끝 시간이 시작 시간보다 앞설 수 없습니다.")
    L = compute_layout(S, sm.probe_size(ffprobe, video) if ffprobe else None,
                       tuple(logos or ()) + (None,) * (2 - len(logos or ())))
    if progress:
        progress(f"구간 {fmt_clock(start)} ~ {fmt_clock(start + dur)} ({dur:.1f}초)")
    with tempfile.TemporaryDirectory(prefix="land_") as t:
        tmp = Path(t)
        chunks = []
        if S.get("자막사용"):
            sub_S = {"모델": S.get("모델") or "", "언어": S.get("언어") or "",
                     "부호제거": S.get("부호제거", True), "최대글자": S.get("최대글자", 24),
                     "가속": S.get("가속") or "자동", "가속도": ""}
            if should_stop and should_stop():
                return None
            chunks = sm.make_chunks(sm.transcribe(ffmpeg, video, start, dur, tmp, sub_S), sub_S)
        srt_out = (Path(out).parent / "자막파일" / f"{Path(out).stem}.srt") if S.get("srt저장") else None
        has_sub = bool(chunks)
        if has_sub:
            write_ass(chunks, dur, tmp, S, L, srt_out)
        img_args, idx = image_inputs(logos)
        enc = sm.video_encoder(ffmpeg, {"영상인코더": S.get("영상인코더") or "자동"})
        tries = [enc] if enc == "libx264" else [enc, "libx264"]
        base = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
                *img_args, "-filter_complex", build_filter(idx, has_sub, S, L),
                "-map", "[v]", "-map", "0:a:0?", "-t", f"{dur:.3f}"]
        tail = ["-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k",
                "-ar", "48000", "-movflags", "+faststart", str(out)]
        detail = ""
        for i, name in enumerate(tries):
            if progress:
                progress(f"영상 만드는 중 ({sm.encoder_label(name)})")
            r = subprocess.run(base + sm.encoder_args(name, {"crf": 20}) + tail,
                               cwd=str(tmp), creationflags=sm.NOWIN, stderr=subprocess.PIPE)
            if r.returncode == 0:
                return Path(out)
            detail = (r.stderr or b"").decode("utf-8", "replace").strip()[-400:]
            if i + 1 < len(tries):
                sm.log("  ※ GPU 인코딩에 실패해 CPU(libx264)로 다시 만듭니다.")
        raise RuntimeError("ffmpeg 오류: " + detail)


def _preview_ffmpeg(ffmpeg, video, start, logos, S, out_png, L, tmp, size, is_image=False):
    sample = sm.sample_chunks() if S.get("자막사용") else []
    has_sub = bool(sample)
    if has_sub:
        write_ass(sample, 5, tmp, S, L, None, animate=False)
    img_args, idx = image_inputs(logos)
    g = build_filter(idx, has_sub, S, L)
    g = g[:-3] + f",scale={size[0]}:{size[1]}:flags=lanczos,setsar=1[v]"
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if is_image:
        cmd += ["-i", str(video)]
    else:
        cmd += ["-ss", f"{start:.3f}", "-t", "1", "-i", str(video)]
    cmd += [*img_args, "-filter_complex", g, "-map", "[v]", "-frames:v", "1", str(out_png)]
    r = subprocess.run(cmd, cwd=str(tmp), creationflags=sm.NOWIN, capture_output=True)
    if r.returncode != 0 or not Path(out_png).exists():
        raise RuntimeError("미리보기 실패: " + (r.stderr or b"").decode("utf-8", "replace")[-300:])
    return out_png


def _preview_pillow(ffmpeg, video, start, logos, S, L, out_png, size, tmp):
    """ffmpeg 이 없을 때 — 같은 logo_box 계산으로 그림
    (16:9 는 영상이 화면을 다 채우므로 프레임 위에 로고·자막만 얹음)"""
    from PIL import Image, ImageDraw
    W, H = L["W"], L["H"]
    frame_path = Path(tmp) / "frame.png"
    if video:
        r = subprocess.run([ffmpeg or "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}",
                            "-i", str(video), "-frames:v", "1", str(frame_path)],
                           capture_output=True, creationflags=sm.NOWIN)
        if r.returncode != 0 or not frame_path.exists():
            raise RuntimeError("프레임을 읽지 못했습니다")
        frame = Image.open(frame_path).convert("RGB")
    else:
        frame = Image.new("RGB", (LAND_W, LAND_H), (24, 26, 31))
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    dw, dh, vx, vy = L["video"]
    canvas.paste(frame.resize((dw, dh), Image.LANCZOS), (vx, vy))
    for p, key in zip(logos or (), ("logo1", "logo2")):
        box = L.get(key)
        if not p or not box or not Path(p).exists():
            continue
        im = Image.open(p).convert("RGBA")
        x, y, w, h = box
        canvas.paste(im.resize((w, h), Image.LANCZOS), (x, y), im.resize((w, h), Image.LANCZOS))
    d = ImageDraw.Draw(canvas)
    if S.get("자막사용"):
        sample = sm.sample_chunks()[0][2]
        font = sm._pil_font(S.get("글꼴파일"), L["font"], korean=True)
        tw, th = sm._pil_text_size(d, sample, font)
        y = L["sub_y"]
        if L["style"] == "바":
            d.rectangle([0, y - L["bar_h"] // 2, W, y + L["bar_h"] // 2], fill=sm._rgb(S.get("박스색"), (255, 255, 255)))
        elif L["style"] == "박스":
            pad = L["pad"]
            d.rectangle([(W - tw) / 2 - pad, y - th / 2 - pad, (W + tw) / 2 + pad, y + th / 2 + pad],
                        fill=sm._rgb(S.get("박스색"), (255, 255, 255)))
        d.text((W // 2, y), sample, font=font, fill=sm._rgb(S.get("글자색"), (0, 0, 0)),
               anchor="mm", stroke_width=(L["pad"] if L["style"] == "테두리" else 0),
               stroke_fill=sm._rgb(S.get("테두리색") or "000000", (0, 0, 0)))
    canvas.resize(tuple(size), Image.LANCZOS).save(out_png)
    return out_png


def render_preview(ffmpeg, ffprobe, video, start, logos, S, out_png, size=(960, 540)):
    video = Path(video).resolve() if video else None
    out_png = Path(out_png).resolve()
    logos = tuple(logos or ()) + (None,) * (2 - len(logos or ()))
    vsize = (sm.probe_size(ffprobe, video) if video else None) or (LAND_W, LAND_H)
    L = compute_layout(S, vsize, logos)
    with tempfile.TemporaryDirectory(prefix="land_pv_") as t:
        tmp = Path(t)
        if video and ffmpeg:
            try:
                return _preview_ffmpeg(ffmpeg, video, start, logos, S, out_png, L, tmp, size)
            except Exception as e:
                sm.log(f"  ※ ffmpeg 미리보기가 안 되어 그림으로 대신합니다: {e}")
        return _preview_pillow(ffmpeg, video, start, logos, S, L, out_png, size, tmp)


def summary(S, L=None, logos=(None, None)):
    L = L or compute_layout(S, None, logos)
    style = {"박스": "박스", "바": "바", "테두리": "테두리"}.get(S.get("자막스타일"), S.get("자막스타일"))
    parts = [f"가로 {L['W']}x{L['H']}"]
    try:
        n = len(enabled_segments(S))
    except Exception:
        n = 0
    if n > 1:
        parts.append(f"구간 {n}개")
    on = [f"로고{i + 1} {S.get(f'로고{i + 1}위치')} {S.get(f'로고{i + 1}크기'):g}%"
          for i in range(2) if S.get(f"로고{i + 1}사용") and logos and logos[i]]
    parts.append(" · ".join(on) if on else "로고 없음")
    parts.append(f"자막 {style}({L['font']}px)" if S.get("자막사용") else "자막 끔")
    return " · ".join(parts)
