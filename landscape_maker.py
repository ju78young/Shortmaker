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
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shorts_maker as sm

# 출력 기본 크기 (16:9). '원본' 을 고르면 원본 해상도를 그대로 씁니다.
LAND_W, LAND_H = 1920, 1080
SIZES = {"1920x1080": (1920, 1080), "1280x720": (1280, 720), "원본": None}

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
    "구간5사용": False, "구간5시작": "", "구간5끝": "",
    # v1.4.1 — 기본은 4개만 보여 주고 [+ 구간 추가] 로 8개까지 늘립니다 (설정 자리는 미리 마련)
    "구간6사용": False, "구간6시작": "", "구간6끝": "",
    "구간7사용": False, "구간7시작": "", "구간7끝": "",
    "구간8사용": False, "구간8시작": "", "구간8끝": "",
    # v1.4.0 — 구간 1~4 기사 원고 (첫 줄 = 제목, 나머지 = 본문)
    "기사1": "", "기사2": "", "기사3": "", "기사4": "", "기사5": "",
    "기사6": "", "기사7": "", "기사8": "",
    "로고1사용": False, "로고1파일": "", "로고1크기": 100.0, "로고1위치": "우상단",
    "로고1가로": 0.0, "로고1세로": 0.0,
    "로고2사용": False, "로고2파일": "", "로고2크기": 100.0, "로고2위치": "좌상단",
    "로고2가로": 0.0, "로고2세로": 0.0,
    # v1.4.5 — 기사 없이 자막 패턴으로 구간 찾기 (쉼표로 여러 개 · ○·* 는 아무 글자)
    #   비워 두면 일반 뉴스 문구를 기본값으로 씁니다 (회사명 없음)
    "시작키워드": "", "끝키워드": "",
    "자막사용": True, "자막스타일": "박스", "글자크기": 96, "글자색": "000000",
    "박스색": "FFFFFF", "테두리두께": 14, "강조색": "FFE400", "반응형": True,
    "자막여백": 56, "자막Y": "", "모델": "", "언어": "",
    "부호제거": True, "최대글자": 24, "srt저장": False,
    "가속": "", "영상인코더": "",
    "유튜브공개": "private", "유튜브설명": "", "유튜브태그": "", "유튜브카테고리": "22",
    "썸네일": "",
    # v1.5.0 — 2단계 인식(CPU PC 속도) · 자동 업로드 신뢰도 판정 · 후보 일치율 하한
    "2단계인식": "자동", "2단계빠른모델": "base", "2단계여유초": 45.0,
    "검토일치하한": 60.0, "검토최소길이": 5.0, "검토최대길이": 600.0,
    "검토낮아도올리기": False, "후보일치하한": 34.0,
    # v1.5.1 — 첫 구간 오프닝 규칙 (조건 세 가지를 각각 켜고 끔)
    "첫구간규칙": True,
    "첫구간최소사용": True, "첫구간최소시각": "1:05",
    "첫구간시보사용": True, "첫구간시보": "",
    "첫구간멘트사용": True, "첫구간멘트": "",
    # v1.5.4 — 1차 매칭 뒤 시작·끝 2차 검증 (리포트 길이 기준)
    "리포트검증사용": True,
    "리포트최소길이": 80.0, "리포트최대길이": 300.0,
    "리포트정밀재인식": True,
    # v1.5.6 — 스튜디오(앵커) 화면 경계 보정 — 기사 끝은 스튜디오 전환 직전, 시작은 스튜디오부터
    "스튜디오보정": True, "스튜디오비중": 50.0, "스튜디오시작포함": True,
    # v1.5.7 — 아나운서 얼굴 등록·인식 (얼굴 나오면 시작 · 다시 나오면 끝 직전)
    "얼굴인식": True, "얼굴유사도": 36.3, "얼굴스캔간격": 2.0, "얼굴뒤여유": 25.0,
    # v2.1.5 — (예전) 얼굴 인식이 늦게 잡는 시작점을 앞당기는 거리 — v2.1.6 부터는
    #   아래 시작보정으로 바꿔 읽습니다(양수 앞당김 → 음수 시작보정). 설정.ini 호환용으로 남김
    "얼굴시작앞당김": 0.8,
    # v2.1.6 — 시작 보정 · 끝 보정(초, -5.0~+5.0)
    #   음수 = 더 이른 쪽(구간이 줄어듦) · 양수 = 더 늦은 쪽(구간이 늘어남) — 미리보기 ◀/▶ 와 같은 방향
    #   모든 찾기 방식(얼굴/화면·기사/음성·복합 판단·큐시트)에서 찾은 구간 전체에 한 번 반영됩니다.
    #   v2.1.8 — 기본값: 시작 +0.2초(앵커 직전을 조금 더 담기) · 끝 0.0초(보정 없음)
    "시작보정": 0.2, "끝보정": 0.0,
    # v2.1.0 — 얼굴 엔진 (정밀 InsightFace / 가벼움 YuNet+SFace · 빈 값이면 자동)과 정밀 기준
    "얼굴엔진": "정밀", "얼굴유사도정밀": 42.0, "복합보조유사도정밀": 35.0,
    # v2.1.2 — 끝 화면 등록 (로고 등): 리포트가 끝나고 그 화면이 나오면 그 직전을 끝으로
    # v2.1.3 — 그 직전 여유 (0.0~3.0초, 설정.ini '끝화면여유')
    # v2.1.8 — 기본값: 끄기(False) · 여유 0.0초 — 등록한 화면이 있을 때만 [✓] 로 켜서 씁니다
    "끝화면": False, "끝화면유사도": 80.0, "끝화면여유": 0.0,
    # v2.0.0 — 기사 없이 얼굴만으로 리포트 찾기 (최소 길이 60초 · 찾은 만큼 구간 늘리기)
    "얼굴단독": False, "얼굴최소길이": 60.0, "얼굴최대길이": 300.0, "얼굴단독늘리기": True,
    # v2.0.0 — 제작이 끝나면 구글 드라이브로 자동 복사 (폴더 ID·URL·이름)
    "드라이브자동복사": False, "드라이브폴더": "Shortmaker 완성",
    # v2.1.0 — 뉴스데스크(Auto-News) 큐시트 불러오기 (서버 주소·자료 폴더·프로그램)
    "뉴스데스크주소": "http://127.0.0.1:8765", "뉴스데스크자료폴더": "",
    "뉴스데스크프로그램": "", "뉴스데스크리포트만": True,
    # v2.1.5 — '프로그램 시작 = 영상 몇 초' 보정 (녹화가 조금 앞/뒤에서 시작할 때)
    "뉴스데스크시작보정": 0.0,
    # v2.0.3 — 복합 판단(중복 체크) — 켜 둔 신호를 함께 따져 구간을 확정합니다
    #   v2.0.4 — '찾기 방식' 기본값(① 복합 판단)에 맞춰 기본을 켬으로 바꿈
    "복합판단": True,
    "복합기사": True, "복합얼굴": True, "복합스튜디오": True, "복합끝멘트": True,
    "복합채택신호": 2, "복합보조유사도": 28.0, "복합끝멘트문구": "",
    # v2.0.3 — 파란 배경 단신 화면: 자르지 않고 직전 리포트 끝 경계로 씁니다 (기본 켬)
    "파랑단신": True, "파랑기준": 55.0,
    # v2.1.2 — 단신 따로 자르기 (기본 꺼짐): 켜면 이어진 단신 화면들을 하나의 단신
    #   블록으로 묶어 단신 구간으로 따로 자릅니다. 단신 최소 길이는 따로 둡니다 (기본 30초)
    "단신따로자르기": False, "단신최소길이": 30.0,
    # v1.5.6 — AUTO(폴더 감시)에서 녹화 중 실시간 받아쓰기
    "실시간받아쓰기": True,
    # v2.3.0 — 녹화 중 실시간 화면·얼굴 분석 · Auto 동작('full' 끝까지 자동 / 'segments' 구간만 찾기)
    "실시간화면분석": True, "Auto동작": "full",
    # v2.1.5 — 장면 전환 모델(TransNetV2) 기준 · 미리보기 재생 설정
    # v2.1.8 — 장면 전환 기준 기본 0.2(더 예민하게 잡기) · 칸 안 재생 480p·20장이 기본
    #   미리보기재생방식: '칸안'(기본) = 미리보기 칸 안 재생 / '별도창' = ffplay 한 창(원본 화질·정확한 소리)
    "장면전환모델": "TransNetV2", "장면전환기준": 0.2,
    "미리보기최대높이": 480, "미리보기초당": 20.0, "미리보기재생방식": "칸안",
}

SECTION = "가로영상"
# v1.4.0 — 설정.ini [편집] 의 영상 손질 옵션을 16:9 에서도 그대로 씁니다
EDIT_KEYS = ("무음컷", "무음임계", "무음최소", "무음여백", "음량정규화", "음량LUFS",
             "음량TP", "출력검증", "NLE내보내기")
# 같은 설정.ini 를 여러 번 읽지 않게 — (경로, 크기, 수정시각)이 그대로면 지난 결과를 씁니다
_LAND_CACHE = {}
_MIGRATED = {}


def _f(v, default=0.0):
    try:
        return float(str(v).strip().replace(",", ""))
    except (TypeError, ValueError):
        return default


PREVIEW_MODES = ("칸안", "별도창")


def preview_mode(value) -> str:
    """미리보기 재생 방식 글자 → '칸안'(기본) / '별도창' (v2.1.8)

    · 칸안 = 프로그램 안 미리보기 칸에 프레임을 그립니다 (480p·20장 · 가벼움)
    · 별도창 = ffplay 한 프로세스가 영상+소리를 한 창에 띄웁니다 (원본 화질·정확한 소리)
    모르는 값·빈 값은 기본인 '칸안' 으로 봅니다.
    """
    raw = str(value or "").strip()
    return "별도창" if raw in ("별도창", "별도", "창", "window") else "칸안"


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
              "2단계여유초", "검토일치하한", "검토최소길이", "검토최대길이", "후보일치하한",
              "얼굴유사도", "얼굴스캔간격", "얼굴뒤여유", "얼굴시작앞당김", "시작보정", "끝보정",
              "얼굴유사도정밀", "복합보조유사도정밀", "끝화면유사도", "끝화면여유",
              "장면전환기준", "미리보기최대높이", "미리보기초당", "뉴스데스크시작보정"):
        S[k] = _f(S.get(k), DEFAULT[k])
    # v1.5.0 — 2단계 인식·검토 판정 값은 범위를 넘지 않게
    S["2단계인식"] = str(S.get("2단계인식") or "자동").strip()
    S["2단계빠른모델"] = str(S.get("2단계빠른모델") or "base").strip()
    S["2단계여유초"] = max(5.0, min(300.0, S["2단계여유초"] or 45.0))
    S["검토일치하한"] = max(0.0, min(100.0, S["검토일치하한"]))
    S["검토최소길이"] = max(1.0, min(120.0, S["검토최소길이"] or 5.0))
    S["검토최대길이"] = max(30.0, min(3600.0, S["검토최대길이"] or 600.0))
    S["후보일치하한"] = max(15.0, min(85.0, S["후보일치하한"] or 34.0))
    S["검토낮아도올리기"] = _b(S.get("검토낮아도올리기"), DEFAULT["검토낮아도올리기"])
    # v1.5.1 — 첫 구간 오프닝 규칙 (값이 없으면 켜짐 · 문구는 기본값)
    S["첫구간규칙"] = _b(S.get("첫구간규칙"), DEFAULT["첫구간규칙"])
    S["첫구간최소사용"] = _b(S.get("첫구간최소사용"), DEFAULT["첫구간최소사용"])
    S["첫구간시보사용"] = _b(S.get("첫구간시보사용"), DEFAULT["첫구간시보사용"])
    S["첫구간멘트사용"] = _b(S.get("첫구간멘트사용"), DEFAULT["첫구간멘트사용"])
    S["첫구간최소시각"] = str(S.get("첫구간최소시각") or "").strip() or DEFAULT["첫구간최소시각"]
    S["첫구간시보"] = str(S.get("첫구간시보") or "").strip()
    S["첫구간멘트"] = str(S.get("첫구간멘트") or "").strip()
    # v1.5.4 — 2차 검증 (리포트 최소·최대 길이, 부족하면 정밀 재인식)
    for k in ("리포트최소길이", "리포트최대길이"):
        S[k] = _f(S.get(k), DEFAULT[k])
    S["리포트검증사용"] = _b(S.get("리포트검증사용"), DEFAULT["리포트검증사용"])
    S["리포트정밀재인식"] = _b(S.get("리포트정밀재인식"), DEFAULT["리포트정밀재인식"])
    S["리포트최소길이"] = max(5.0, min(600.0, S["리포트최소길이"] or DEFAULT["리포트최소길이"]))
    S["리포트최대길이"] = max(30.0, min(1800.0, S["리포트최대길이"] or DEFAULT["리포트최대길이"]))
    if S["리포트최대길이"] < S["리포트최소길이"]:
        S["리포트최대길이"] = S["리포트최소길이"]
    # v1.5.6 — 스튜디오(앵커) 화면 경계 보정
    S["스튜디오보정"] = _b(S.get("스튜디오보정"), DEFAULT["스튜디오보정"])
    S["스튜디오비중"] = max(30.0, min(90.0, _f(S.get("스튜디오비중"), DEFAULT["스튜디오비중"])))
    S["스튜디오시작포함"] = _b(S.get("스튜디오시작포함"), DEFAULT["스튜디오시작포함"])
    # v1.5.7 — 아나운서 얼굴 인식
    S["얼굴인식"] = _b(S.get("얼굴인식"), DEFAULT["얼굴인식"])
    S["얼굴유사도"] = max(20.0, min(90.0, _f(S.get("얼굴유사도"), DEFAULT["얼굴유사도"])))
    # v2.1.0 — 얼굴 엔진·정밀 기준
    S["얼굴엔진"] = str(S.get("얼굴엔진") or DEFAULT["얼굴엔진"]).strip()
    S["얼굴유사도정밀"] = max(20.0, min(90.0, _f(S.get("얼굴유사도정밀"),
                                               DEFAULT["얼굴유사도정밀"])))
    S["복합보조유사도정밀"] = max(15.0, min(90.0, _f(S.get("복합보조유사도정밀"),
                                                    DEFAULT["복합보조유사도정밀"])))
    S["얼굴스캔간격"] = max(1.0, min(5.0, _f(S.get("얼굴스캔간격"), DEFAULT["얼굴스캔간격"])))
    S["얼굴뒤여유"] = max(5.0, min(60.0, _f(S.get("얼굴뒤여유"), DEFAULT["얼굴뒤여유"])))
    # v2.1.5 — 얼굴 인식이 늦게 잡는 시작점을 이만큼(초) 앞당김 (0 = 끔 · v2.1.6 부터는 시작보정)
    S["얼굴시작앞당김"] = max(0.0, min(3.0, _f(S.get("얼굴시작앞당김"), DEFAULT["얼굴시작앞당김"])))
    # v2.1.6 — 시작·끝 보정 (-5.0 ~ +5.0초)
    #   예전 설정.ini(시작보정 없음)에 얼굴시작앞당김이 양수로 있으면 -값으로 바꿔 읽습니다.
    #   (예전 '+' = 앞당김 → 새 '-' = 더 이른 쪽)
    has_start_off = bool(has and cp.has_option(SECTION, "시작보정"))
    has_old_lead = bool(has and cp.has_option(SECTION, "얼굴시작앞당김"))
    if has_start_off:
        S["시작보정"] = _f(S.get("시작보정"), DEFAULT["시작보정"])
    elif has_old_lead:
        # v2.1.8 — 예전 키가 **설정.ini 에 실제로 있을 때만** 옛 값으로 바꿉니다.
        #   기본값(DEFAULT)까지 끌어오면 시작보정 키가 없는 새 설정이 -0.8 이 되었습니다.
        old_lead = _f(cp.get(SECTION, "얼굴시작앞당김"), 0.0)
        S["시작보정"] = (-float(old_lead)) if old_lead > 0 else DEFAULT["시작보정"]
    else:
        S["시작보정"] = DEFAULT["시작보정"]
    S["시작보정"] = max(-5.0, min(5.0, S["시작보정"]))
    S["끝보정"] = max(-5.0, min(5.0, _f(S.get("끝보정"), DEFAULT["끝보정"])))
    S["장면전환기준"] = max(0.2, min(0.9, _f(S.get("장면전환기준"), DEFAULT["장면전환기준"])))
    S["미리보기최대높이"] = int(max(360, min(1080, _f(S.get("미리보기최대높이"),
                                                       DEFAULT["미리보기최대높이"]))))
    S["미리보기초당"] = max(15.0, min(30.0, _f(S.get("미리보기초당"), DEFAULT["미리보기초당"])))
    # v2.1.8 — 미리보기 재생 방식 ('칸안' 기본 / '별도창')
    S["미리보기재생방식"] = preview_mode(S.get("미리보기재생방식"))
    # v2.1.2 — 끝 화면 등록 (로고 등)
    S["끝화면"] = _b(S.get("끝화면"), DEFAULT["끝화면"])
    S["끝화면유사도"] = max(50.0, min(99.0, _f(S.get("끝화면유사도"), DEFAULT["끝화면유사도"])))
    # v2.1.3 — 끝 화면 여유 (v2.1.8: 0.0~3.0초 · 기본 0.0초 = 여유 없이 그 프레임에서 자름)
    S["끝화면여유"] = max(0.0, min(3.0, _f(S.get("끝화면여유"), DEFAULT["끝화면여유"])))
    # v2.0.0 — 기사 없이 얼굴만으로 리포트 찾기 · 구글 드라이브 자동 복사
    S["얼굴단독"] = _b(S.get("얼굴단독"), DEFAULT["얼굴단독"])
    S["얼굴최소길이"] = max(5.0, min(600.0, _f(S.get("얼굴최소길이"), DEFAULT["얼굴최소길이"])))
    S["얼굴최대길이"] = max(30.0, min(1800.0, _f(S.get("얼굴최대길이"), DEFAULT["얼굴최대길이"])))
    if S["얼굴최대길이"] < S["얼굴최소길이"]:
        S["얼굴최대길이"] = S["얼굴최소길이"]
    S["얼굴단독늘리기"] = _b(S.get("얼굴단독늘리기"), DEFAULT["얼굴단독늘리기"])
    S["드라이브자동복사"] = _b(S.get("드라이브자동복사"), DEFAULT["드라이브자동복사"])
    S["드라이브폴더"] = str(S.get("드라이브폴더") or "").strip() or DEFAULT["드라이브폴더"]
    # v1.5.6 — 녹화 중 실시간 받아쓰기 (AUTO)
    S["실시간받아쓰기"] = _b(S.get("실시간받아쓰기"), DEFAULT["실시간받아쓰기"])
    # v2.3.0 — 녹화 중 실시간 화면·얼굴 분석 · Auto 동작
    S["실시간화면분석"] = _b(S.get("실시간화면분석"), DEFAULT["실시간화면분석"])
    S["Auto동작"] = str(S.get("Auto동작") or "").strip()
    if S["Auto동작"] not in ("full", "segments"):
        S["Auto동작"] = "full"
    # 구간 1~8 — 예전 설정.ini(구간사작/구간끝 만 있음)도 그대로 읽힙니다
    for i in range(1, MAX_SEGMENTS + 1):
        S[f"구간{i}사용"] = _b(S.get(f"구간{i}사용"), DEFAULT[f"구간{i}사용"])
        for w in ("시작", "끝"):
            v = str(S.get(f"구간{i}{w}") or "").strip()
            S[f"구간{i}{w}"] = v
    # v2.0.0 — 9~20번 구간은 **설정.ini 에 있을 때만** 읽습니다 (얼굴 단독 찾기로 늘어난 자리)
    if has:
        for i in range(MAX_SEGMENTS + 1, MAX_SEGMENTS_FACE + 1):
            if not (cp.has_option(SECTION, f"구간{i}사용") or cp.has_option(SECTION, f"구간{i}시작")
                    or cp.has_option(SECTION, f"구간{i}끝")):
                continue
            S[f"구간{i}사용"] = _b(S.get(f"구간{i}사용"), False)
            for w in ("시작", "끝"):
                S[f"구간{i}{w}"] = str(S.get(f"구간{i}{w}") or "").strip()
    # v2.0.4 — 9~20번 키는 **항상** 있습니다 (KeyError: '구간9사용')
    #   설정.ini 에 없어도 False/빈 값으로 채워 두어, 구간을 20개까지 늘렸을 때
    #   Auto 모드·찾기·저장 어느 곳에서도 S["구간9사용"] 같은 직접 읽기가 안전합니다.
    for _i in range(1, MAX_SEGMENTS_FACE + 1):
        S.setdefault(f"구간{_i}사용", _b(DEFAULT.get(f"구간{_i}사용"), False))
        for _w in ("시작", "끝"):
            S.setdefault(f"구간{_i}{_w}", "")
    if not any(str(S.get(f"구간{i}{w}") or "").strip()
               for i in range(1, MAX_SEGMENTS + 1) for w in ("시작", "끝")):
        # 예전 설정 — 구간사작/구간끝(초) 을 그대로 구간1 로
        if _f(S.get("구간시작"), 0) > 0 or _f(S.get("구간끝"), 0) > 0:
            S["구간1시작"] = fmt_clock(_f(S.get("구간시작"), 0))
            S["구간1끝"] = (fmt_clock(_f(S.get("구간끝"), 0))
                           if _f(S.get("구간끝"), 0) > 0 else "")
            S["구간1사용"] = True
    # v1.4.0 — 구간 1~8 기사 원고 (없으면 빈 값)
    for _i in range(1, MAX_SEGMENTS_FACE + 1):
        S[f"기사{_i}"] = str(S.get(f"기사{_i}") or "")
    S["로고1크기"] = max(10.0, min(300.0, S["로고1크기"]))
    S["로고2크기"] = max(10.0, min(300.0, S["로고2크기"]))
    S["자막여백"] = max(0.0, min(300.0, S["자막여백"]))
    S["글자크기"] = max(24, min(300, int(_f(S.get("글자크기"), DEFAULT["글자크기"]))))
    S["테두리두께"] = max(0, min(80, int(_f(S.get("테두리두께"), DEFAULT["테두리두께"]))))
    S["최대글자"] = max(6, min(60, int(_f(S.get("최대글자"), DEFAULT["최대글자"]))))
    S["로고1위치"] = _pos(S.get("로고1위치"))
    S["로고2위치"] = _pos(S.get("로고2위치"))
    for k in ("로고1사용", "로고2사용", "자막사용", "반응형", "부호제거", "srt저장"):
        S[k] = _b(S.get(k), DEFAULT[k])
    if str(S.get("자막스타일")) not in ("박스", "바", "테두리"):
        S["자막스타일"] = "박스"
    # v1.4.0 — [편집] 옵션(무음 컷·음량·출력 검증)은 쇼츠와 같은 값을 씁니다
    try:
        main = sm.load_settings()
        for _k in EDIT_KEYS:
            S[_k] = main.get(_k, S.get(_k))
        # v1.5.5 — 음성 엔진은 [자막] 한 곳에서 정합니다 (쇼츠·16:9 가 같은 엔진)
        S["음성엔진"] = main.get("음성엔진") or "whisper"
        S["음성엔진폴백"] = main.get("음성엔진폴백", True)
        S["Cohere창초"] = main.get("Cohere창초") or 120.0
    except Exception:
        S.setdefault("음성엔진", "whisper")
    if cache is not None and key is not None:
        cache.clear()
        cache.update({"key": key, "S": dict(S)})
    return S


def save_land_settings(values, path=None):
    """[가로영상] 절만 바꿔 씁니다 (다른 절·주석 그대로)

    v2.1.9 — 임시 파일+os.replace 로 안전하게 저장합니다(저장 중 읽기·강제 종료에도 안 깨짐).
    """
    with sm._SETTINGS_LOCK:
        p = Path(path or sm.설정파일)
        text = p.read_text(encoding="utf-8-sig") if p.exists() else sm.DEFAULT_INI
        vals = {}
        for k, v in values.items():
            if str(k).startswith("기사"):
                continue      # 여러 줄 기사 원고는 창설정.json 에만 둡니다 (설정.ini 형식 보호)
            if k in DEFAULT or slot_key_ok(k):
                if isinstance(v, bool):
                    v = "True" if v else "False"
                vals[k] = str(v)
        text = sm._ini_set_section(text, SECTION, vals)
        sm.atomic_write_text(p, text, encoding="utf-8")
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


# ---------------------------------------------------------------- 시간 · 구간 5개
SEGMENTS = 5        # 예전 판의 기본 구간 수 (v1.4.0: 4 → 5)
MAX_SEGMENTS = 8    # v1.4.1 — 화면에는 기본 4개만, [+ 구간 추가] 로 8개까지
MAX_SEGMENTS_FACE = 20   # v2.0.0 — 기사 없이 얼굴로 찾으면 찾은 리포트만큼 최대 20개까지 늘립니다
SLOT_KEY = re.compile(r"^구간(\d+)(사용|시작|끝)$")

# v2.0.0 — 9~20번 구간 자리 (얼굴 단독 찾기용) · 기본값은 비어 있음
for _i in range(MAX_SEGMENTS + 1, MAX_SEGMENTS_FACE + 1):
    DEFAULT.setdefault(f"구간{_i}사용", False)
    DEFAULT.setdefault(f"구간{_i}시작", "")
    DEFAULT.setdefault(f"구간{_i}끝", "")
    DEFAULT.setdefault(f"기사{_i}", "")


def slot_key_ok(key):
    """'구간9사용'처럼 늘어난 구간 자리인가 (1~MAX_SEGMENTS_FACE)"""
    m = SLOT_KEY.match(str(key))
    return bool(m) and 1 <= int(m.group(1)) <= MAX_SEGMENTS_FACE


def segment_count(S=None):
    """구간 칸 수 — 값이 들어 있는 구간 번호 중 가장 큰 값(최소 8 · 최대 20)

    v2.0.0 — 9~20번은 **켜져 있거나 시각이 적혀 있을 때만** 화면에 나옵니다.
    """
    best = MAX_SEGMENTS
    S = S or {}
    for i in range(MAX_SEGMENTS + 1, MAX_SEGMENTS_FACE + 1):
        if (bool(S.get(f"구간{i}사용")) or str(S.get(f"구간{i}시작") or "").strip()
                or str(S.get(f"구간{i}끝") or "").strip()):
            best = max(best, i)
    return max(MAX_SEGMENTS, min(MAX_SEGMENTS_FACE, best))


def clean_time_text(text):
    """시간 칸에 잘못 섞여 들어간 글자 정리 — 쉼표·마침표·공백

    '1020.' · '1,020' · ' 10:20 ' · '１０２０' 처럼 사람이 실수로 찍은 글자를
    '1020' · '1020' · '10:20' · '1020' 으로 만들어 파서에 넘깁니다.
    """
    s = str(text if text is not None else "").strip()
    s = s.replace(",", "").replace("，", "")
    s = s.replace("．", ".").replace("。", ".")
    s = re.sub(r"\s+", " ", s)
    s = s.rstrip(" .;,")                 # 끝에 남은 마침표·공백
    s = s.strip()
    # 전각 숫자 → 보통 숫자
    s = "".join(chr(ord(ch) - 0xFEE0) if "０" <= ch <= "９" else ch for ch in s)
    return s


def parse_timecode(text):
    """'20:10'(분:초) · '1:05:10'(시:분:초) · '1210'(초) · '3분10초' → 초
    빈 값은 0(끝이면 '영상 끝까지')로 봅니다.
    v1.4.0 — '1020.'·'1,020' 처럼 실수로 찍힌 마침표·쉼표도 받아 줍니다."""
    s = clean_time_text(text)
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


def fmt_clock_fine(sec):
    """초 → '20:10' / '20:09.9' — 0.1초 단위 (v2.1.1)

    구간 칸에 자동으로 넣는 시각용입니다. 정확히 초 단위면 예전처럼 '20:10' 이고,
    프레임 단위로 잡힌 경계는 '20:09.9' 처럼 0.1초까지 보여 줍니다.
    (v2.1.0 은 초 단위로 반올림해서 넣어, 프레임으로 정밀하게 잡은 끝이 최대 0.5초 어긋났고
     앞 구간 끝과 뒤 구간 시작이 같은 '3:20' 으로 보였습니다.)
    parse_timecode 가 '20:09.9' 도 그대로 읽습니다.
    """
    tenths = int(round(max(0.0, _f(sec, 0.0)) * 10))
    whole, frac = divmod(tenths, 10)
    base = fmt_clock(whole)
    return base if frac == 0 else f"{base}.{frac}"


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
        r = sm.run_tracked(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           creationflags=sm.NOWIN)
        if r.returncode == 0 and out_png.exists() and out_png.stat().st_size > 0:
            return out_png
        last = (r.stderr or b"").decode("utf-8", "replace")[-200:]
    raise RuntimeError("프레임을 읽지 못했습니다: " + last)


def segment_rows(S):
    """설정 → 구간 칸 [{'no','on','start','end'}] (글자는 사용자가 적은 그대로)

    v2.0.0 — 얼굴 단독 찾기로 9~20번 자리가 생겼으면 그만큼 돌려줍니다.
    """
    rows = []
    for i in range(1, segment_count(S) + 1):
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
    """구간 1~20 을 각각 다른 MP4 로 저장합니다.

    v2.1.7 — 구간을 2~3개씩 **동시에** 만들어 여러 구간을 만들 때 걸리는 시간을 줄입니다.
      · 진행률 콜백은 한 줄씩 차례로 나가게 잠금
      · 중지(should_stop)를 만나면 아직 시작 안 한 구간은 만들지 않음
      · 가속 인코더의 동시 세션 제한처럼 환경 문제로 실패한 구간은 **한 번 더 차례로** 만듭니다
    돌려주는 값: [{'no','path','start','end','duration'}, …]"""
    video = Path(video).resolve()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = duration_of(ffprobe, video)
    segs = list(segments) if segments is not None else enabled_segments(S, total)
    if not segs:
        raise ValueError("자를 구간이 없습니다 — 구간을 하나 이상 켜고 시작·끝을 적어 주세요.")
    targets = segment_outputs(video, out_dir, segs)
    jobs = []
    for i, ((no, start, end), target) in enumerate(zip(segs, targets), 1):
        s, dur = clamp_range(start, end, total)
        jobs.append({"i": i, "no": no, "start": s, "dur": dur, "target": target})
    stop = should_stop or (lambda: False)
    say = progress_guard(progress)
    workers = land_workers(len(jobs), S)

    def one(job):
        if stop():
            return None
        out = unique_path(job["target"])
        head = f"[{job['i']}/{len(jobs)}] 구간 {job['no']}"
        say(f"{head}: {fmt_clock(job['start'])} ~ "
            f"{fmt_clock(job['start'] + job['dur'])} ({job['dur']:.1f}초) → {out.name}")
        res = make_landscape(ffmpeg, ffprobe, video, out, S, logos, job["start"],
                             job["start"] + job["dur"], progress=say,
                             should_stop=should_stop)
        if res is None:
            return None
        return {"no": job["no"], "path": Path(res), "start": job["start"],
                "end": job["start"] + job["dur"], "duration": job["dur"]}

    done, failed = {}, {}

    def run_one(job, why=""):
        try:
            got = one(job)
        except Exception as e:
            failed[job["i"]] = e
            say(f"✖ 구간 {job['no']} 실패{why}: {e}")
            return
        if got is not None:
            done[job["i"]] = got

    if workers > 1 and len(jobs) > 1:
        say(f"구간 {len(jobs)}개를 {workers}개씩 동시에 만듭니다.")
        with ThreadPoolExecutor(max_workers=workers,
                                thread_name_prefix="land") as ex:
            list(ex.map(run_one, jobs))
    else:
        for job in jobs:
            run_one(job)
            if stop():
                break

    # 가속 인코더 동시 세션·메모리 같은 환경 문제로 실패한 구간은 한 번 더 차례로 (v2.1.7)
    if failed and workers > 1:
        retry = [j for j in jobs if j["i"] in failed]
        failed.clear()
        say(f"※ {len(retry)}개 구간을 하나씩 다시 만듭니다 (인코더 동시 사용 제한일 수 있습니다).")
        for job in retry:
            if stop():
                break
            run_one(job, " (다시)")
    if failed:
        first = min(failed)
        raise failed[first]
    return [done[k] for k in sorted(done)]


# ---------------------------------------------------------------- 여러 구간 동시 제작 (v2.1.7)
LAND_WORKERS = 3               # 한 번에 만드는 구간 수 (기본 2~3 · 구간이 적으면 그만큼만)
LAND_WORKERS_ENV = "SHORTS_LAND_WORKERS"
_TRANSCRIBE_LOCK = threading.Lock()     # 음성 인식 모델은 한 번에 하나만 (메모리·모델 공유)


def land_workers(n_segs, S=None):
    """동시에 만들 구간 수 — 환경 변수·설정·구간 수를 보고 정합니다 (v2.1.7)"""
    want = 0
    env = str(os.environ.get(LAND_WORKERS_ENV, "")).strip()
    if env.isdigit():
        want = int(env)
    if not want and S:
        try:
            want = int(str(S.get("동시제작") or 0) or 0)
        except (TypeError, ValueError):
            want = 0
    if want <= 0:
        want = LAND_WORKERS
    try:
        return max(1, min(int(want), int(n_segs)))
    except (TypeError, ValueError):
        return 1


def progress_guard(progress):
    """여러 구간을 동시에 만들 때 진행률이 한 줄씩 차례로 나가게 하는 잠금 (v2.1.7)"""
    if not progress:
        return lambda _m: None
    lock = threading.Lock()

    def say(msg):
        with lock:
            try:
                progress(msg)
            except Exception:
                pass
    return say


# ---------------------------------------------------------------- 파란 배경 자동 찾기
# ---------------------------------------------------------------- 기사로 구간 찾기 (v1.4.0)
# ---------------------------------------------------------------- 화면 전환 · 무음 경계 (v1.4.2)
_bound_cache = {}
# v2.1.7 — 구간 여러 개를 맞출 때 넓게 한 번 훑어 둔 결과 (구간이 그 안에 들어오면 다시 안 봄)
_bound_spans = {}            # str(video) → [(a, b, cuts, sils), …]
BOUND_MERGE_GAP = 45.0       # 구간 사이 빈틈이 이보다 짧으면 한 번에 훑습니다
BOUND_SCAN_MAX = 290.0       # 한 번에 훑는 최대 길이 (TransNetV2 는 300초까지만 씀)
BOUND_SNAP_BEFORE = 12.0     # v2.2.0 — 시작·끝 스냅은 ±4초만 보므로 그 앞만 조금 더 본다
BOUND_SNAP_AFTER = 4.0


def detect_scene_cuts(ffmpeg, video, t0=0.0, dur=None, threshold=0.30, fps=4, width=320):
    """그 구간에서 화면이 바뀌는 시각 목록(영상 전체 기준 초)

    방송 리포트는 앵커 화면 → 자료 화면 → 현장 화면처럼 화면이 바뀌며 꼭지가 시작됩니다.
    작은 크기로 줄여 초당 4장만 보므로 긴 영상도 빠릅니다.
    v2.2.0 — 하드웨어 디코딩을 먼저 시도하고, 안 되면 바로 소프트웨어로.
    """
    if not ffmpeg or not video:
        return []
    hw = []
    try:
        import studio_detect as _sd
        hw = _sd.hwaccel_args(ffmpeg, video, float(t0 or 0.0), size=(_sd.W, _sd.H))
    except Exception:
        hw = []

    def _cmd(hw_args):
        c = [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats", *hw_args]
        if t0:
            c += ["-ss", f"{max(0.0, float(t0)):.3f}"]
        if dur:
            c += ["-t", f"{float(dur):.3f}"]
        c += ["-i", str(video), "-an", "-sn",
              "-vf", f"fps={fps},scale={width}:-2,select='gt(scene,{threshold})',showinfo",
              "-f", "null", "-"]
        return c

    def _run(hw_args):
        kw = {}
        try:
            import studio_detect as _sd
            kw = _sd.child_kwargs()
        except Exception:
            kw = {"creationflags": sm.NOWIN}
        try:
            return subprocess.run(_cmd(hw_args), capture_output=True, text=True,
                                  timeout=600, **kw)
        except Exception:
            return None

    r = _run(hw)
    if (r is None or r.returncode != 0) and hw:
        try:
            import studio_detect as _sd
            _sd._hw_failed(video, (_sd.W, _sd.H))
        except Exception:
            pass
        r = _run([])
    if r is None:
        return []
    text = (r.stderr or "") + (r.stdout or "")
    out = []
    for m in re.finditer(r"pts_time:\s*([0-9]+(?:\.[0-9]+)?)", text):
        out.append(round(float(t0) + float(m.group(1)), 2))
    # v2.1.5 — TransNetV2 가 준비돼 있으면 디졸브·페이드 경계를 더합니다
    #   (모델이 없거나 짧은 구간이 아니면 그냥 OpenCV 결과만 — 안전 폴백)
    try:
        import transnet as tn
        span = float(dur) if dur else 0.0
        if 0.0 < span <= 300.0 and tn.available():
            out += [round(float(c), 2) for c in tn.cuts(ffmpeg, video, t0, float(t0) + span)]
    except Exception:
        pass
    return sorted(set(out))


def detect_silences(ffmpeg, video, t0=0.0, dur=None, noise_db=-32.0, min_d=0.35):
    """그 구간의 무음 경계 시각(영상 전체 기준) — 짧은 숨 고르기 지점"""
    if not ffmpeg or not video:
        return []
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats"]
    if t0:
        cmd += ["-ss", f"{max(0.0, float(t0)):.3f}"]
    if dur:
        cmd += ["-t", f"{float(dur):.3f}"]
    cmd += ["-i", str(video), "-vn",
            "-af", f"silencedetect=noise={noise_db}dB:d={min_d}", "-f", "null", "-"]
    try:
        kw = {}
        try:
            import studio_detect as _sd
            kw = _sd.child_kwargs()
        except Exception:
            kw = {"creationflags": sm.NOWIN}
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=600, **kw)
        text = (r.stderr or "") + (r.stdout or "")
    except Exception:
        return []
    out = []
    for m in re.finditer(r"silence_(?:start|end):\s*([0-9]+(?:\.[0-9]+)?)", text):
        out.append(round(float(t0) + float(m.group(1)), 2))
    return sorted(set(out))


def detect_boundaries(ffmpeg, video, start, end, pad=8.0, total=None):
    """찾은 구간 둘레(pad 초)의 화면 전환·무음 경계 → (cuts, silences)

    영상 전체를 훑지 않고 그 구간만 봅니다. v2.1.7 — 구간을 여러 개 맞릴 때는
    `prepare_boundaries` 가 필요한 대역을 한 번에 훑어 두고, 여기서는 그 결과를 꺼내 씁니다
    (같은 대역을 구간마다 두 번씩 ffmpeg 로 보던 것을 없앴습니다).
    """
    if total is None:
        total = _video_seconds(ffmpeg, video)
    a = max(0.0, float(start) - pad)
    b = float(end) + pad
    if total:
        b = min(float(total), b)
    if b <= a:
        return [], []
    got = _covered_span(video, a, b)
    if got is not None:
        cuts, sils = got
        return _within(cuts, a, b), _within(sils, a, b)
    return _scan_span(ffmpeg, video, a, b)


def _within(items, a, b):
    """경계 목록에서 [a, b] 안의 것만 (스냅은 시작·끝 ±4초만 보므로 결과가 같습니다)"""
    return [float(x) for x in (items or []) if float(a) - 0.5 <= float(x) <= float(b) + 0.5]


def _scan_span(ffmpeg, video, a, b):
    """한 대역을 화면 전환 1회 + 무음 1회로 훑습니다 → (cuts, silences) · 기억해 둡니다"""
    a, b = float(a), float(b)
    key = (str(video), round(a, 1), round(b, 1))
    hit = _bound_cache.get(key)
    if hit is not None:
        return hit
    cuts = detect_scene_cuts(ffmpeg, video, a, b - a)
    sils = detect_silences(ffmpeg, video, a, b - a)
    val = (cuts, sils)
    _bound_cache[key] = val
    if len(_bound_cache) > 60:
        _bound_cache.clear()
        _bound_cache[key] = val
    return val


def _covered_span(video, a, b):
    """저장된 창들의 합집합이 [a, b] 전체를 덮으면 그 안의 (cuts, sils) (v2.1.7 · v2.2.0 합집합)"""
    spans = sorted(
        [(sa, sb, cuts, sils) for sa, sb, cuts, sils in (_bound_spans.get(str(video)) or [])
         if float(sb) >= float(a) - 0.05 and float(sa) <= float(b) + 0.05],
        key=lambda x: float(x[0]))
    if not spans:
        return None
    cur = float(a)
    cuts, sils = [], []
    for sa, sb, c, s in spans:
        if float(sa) > cur + 0.06:
            break                               # 빈틈
        if float(sb) >= cur - 0.05:
            cuts += _within(c, max(float(a), float(sa)), min(float(b), float(sb)))
            sils += _within(s, max(float(a), float(sa)), min(float(b), float(sb)))
            cur = max(cur, float(sb))
    if cur < float(b) - 0.05:
        return None
    return sorted(set(cuts)), sorted(set(sils))


def _covered_items(video, probes):
    """probes = [(a, b), …] 각각을 저장된 창 하나가 덮으면 그 안의 경계를 합쳐 돌려줌 (v2.2.0)"""
    spans = _bound_spans.get(str(video)) or []
    if not spans:
        return None
    cuts, sils = [], []
    for a, b in probes:
        if float(b) <= float(a):
            continue
        hit = None
        for sa, sb, c, s in spans:
            if float(sa) <= float(a) + 0.05 and float(sb) >= float(b) - 0.05:
                if hit is None or (float(sb) - float(sa)) < (float(hit[1]) - float(hit[0])):
                    hit = (sa, sb, c, s)
        if hit is None:
            return None
        cuts += _within(hit[2], a, b)
        sils += _within(hit[3], a, b)
    return sorted(set(cuts)), sorted(set(sils))


def boundary_windows(ranges, total=None, pad=8.0, merge_gap=BOUND_MERGE_GAP,
                     max_span=BOUND_SCAN_MAX):
    """구간 목록 [(시작, 끝), …] → 한 번만 훑을 창 [(a, b), …] (v2.1.7 · v2.2.0 경계 띠)

    v2.2.0 — 구간 전체를 훑지 않고, ±4초 스냅에 필요한 경계 띠만 만듭니다.
      시작 [start-12, start+4] · 끝 [end-4, end+12] (가까우면 한 창으로 묶음).
      스냅(`article_match.snap_range`)은 시작·끝에서 ±4초 안의 경계만 보므로 결과가 같습니다.
    · 한 창이 max_span(기본 290초)을 넘지 않게 — TransNetV2 는 300초까지만 쓰므로.
    """
    spans = []
    for start, end in (ranges or []):
        try:
            s, e = float(start), float(end)
        except (TypeError, ValueError):
            continue
        if total:
            s = min(s, float(total))
            e = min(e, float(total))
        for a, b in ((s - BOUND_SNAP_BEFORE, s + BOUND_SNAP_AFTER),
                     (e - BOUND_SNAP_AFTER, e + BOUND_SNAP_BEFORE)):
            a = max(0.0, a)
            if total:
                b = min(float(total), b)
            if b > a:
                spans.append((a, b))
    spans.sort()
    out, cur = [], None
    for a, b in spans:
        if cur is None:
            cur = [a, b]
            continue
        gap = a - cur[1]
        if gap <= float(merge_gap) and (max(a, b) - cur[0]) <= float(max_span):
            cur[1] = max(cur[1], b)
        else:
            out.append((round(cur[0], 3), round(cur[1], 3)))
            cur = [a, b]
    if cur is not None:
        out.append((round(cur[0], 3), round(cur[1], 3)))
    return out


def prepare_boundaries(ffmpeg, video, ranges, total=None, pad=8.0, progress=None,
                       should_stop=None):
    """구간 여러 개의 경계를 **한 번에** 훑어 둡니다 (v2.1.7)

    구간 10개를 맞출 때 예전에는 화면 전환·무음을 20번(구간마다 2번) 불렀습니다.
    지금은 가까운 구간을 한 창으로 묶어 보통 2~4번으로 끝내고, 그 결과를 `_bound_spans`
    에 넣어 `detect_boundaries` 가 구간마다 꺼내 씁니다.
    돌려주는 값: 실제로 훑은 창 목록 [(a, b), …]
    """
    wins = boundary_windows(ranges, total=total, pad=pad)
    done = []
    for a, b in wins:
        if should_stop and should_stop():
            break
        cuts, sils = _scan_span(ffmpeg, video, a, b)
        spans = _bound_spans.setdefault(str(video), [])
        spans.append((a, b, cuts, sils))
        if len(spans) > 40:
            del spans[:-40]
        done.append((a, b))
    return done


def _snap_boundaries(ffmpeg, video, start, end, total=None):
    """스냅(±4초)에 필요한 시작·끝 경계만 꺼냄 — 저장된 경계 띠 창에서, 없으면 그 부근만 스캔 (v2.2.0)"""
    tol = float(BOUND_SNAP_AFTER)               # ±4초 스냅 창과 같은 폭
    a0 = max(0.0, float(start) - tol)
    b0 = float(start) + tol
    a1 = max(0.0, float(end) - tol)
    b1 = float(end) + tol
    if total:
        b0 = min(float(total), b0)
        b1 = min(float(total), b1)
    probes = []
    if b0 > a0:
        probes.append((a0, b0))
    if b1 > a1:
        probes.append((a1, b1))
    got = _covered_items(video, probes)
    if got is not None:
        return got
    return _scan_span(ffmpeg, video, a0, max(b0, b1))


def _snap_found_rows(ffmpeg, video, found, total=None, progress=None, only=None):
    """찾은 구간의 시작·끝을 화면 전환·무음 경계에 맞춥니다 (v1.4.4, v1.5.4에서 분리)

    · only 를 주면 그 행들만 다시 맞춥니다(2차 검증으로 옮겨진 구간만).
    · 끝으로 tidy_found 로 겹침·영상 밖·너무 긴 구간을 정리한 목록을 돌려줍니다.
    """
    import article_match as am
    from article_segments import tidy_found

    rows = list(found or [])
    seen = {id(f) for f in (only or [])}
    want = [f for f in rows if f.get("찾음") and (only is None or id(f) in seen)]
    if want:
        # v2.1.7 — 구간마다 ffmpeg 를 두 번씩(화면 전환·무음) 부르던 것을,
        #   필요한 대역을 한 번에 훑어 두고 꺼내 쓰기로 바꿈 (같은 대역 중복 제거)
        try:
            wins = prepare_boundaries(ffmpeg, video,
                                      [(f["start"], f["end"]) for f in want],
                                      total=total, progress=progress)
            if progress and wins and len(wins) < len(want):
                progress(f"경계 훑기: 구간 {len(want)}개 → {len(wins)}번만 "
                         f"(가까운 구간은 함께 봄)")
        except Exception as e:
            if progress:
                progress(f"※ 경계를 한 번에 훑지 못해 구간별로 봅니다: {e}")
    for f in want:
        cuts, sils = _snap_boundaries(ffmpeg, video, f["start"], f["end"], total=total)
        if not cuts and not sils:
            continue
        ns, ne, moved = am.snap_range(f["start"], f["end"], cuts, sils,
                                      tol=am.SNAP_TOL, min_gap=8.0)
        if moved:
            if progress:
                progress(f"구간 {f['no']}: 화면 전환에 맞춰 "
                         f"{fmt_clock_fine(ns)} ~ {fmt_clock_fine(ne)}")
            f["start"], f["end"] = ns, ne
            f["스냅"] = int(f.get("스냅", 0)) + moved
    return tidy_found(rows, total=total)


def recheck_report_segments(ffmpeg, video, S, words, found, total=None, progress=None,
                            should_stop=None, articles=None, prompt="", retranscribe=None,
                            hit_ratio=None):
    """2차 검증 뒤에도 기준에 못 미치는 구간 주변만 정밀 모델로 다시 읽고 한 번 더 검증 (v1.5.4)

    · 대상: f['재인식필요'] — 아직 최소 길이 미만·최대 초과이거나 한쪽 앵커를 못 찾은 구간
    · 대역: 구간 시작 앞 ~ (구간 끝, 또는 시작+최소 길이) 뒤 (빈 대역만 · 영상 밖 제외)
    · retranscribe(windows) 를 주면 그 함수로, 없으면 정밀 모델로 그 대역만 받아씁니다.
    돌려주는 값: (found, words, 다시 읽은 창 목록) — 읽지 않았으면 창 목록이 비어 있습니다.
    """
    import article_segments as art

    cfg = analysis_config(S)
    if not cfg["리포트검증"] or not cfg["리포트정밀"]:
        return found, words, []
    min_rep, max_rep = cfg["리포트최소"], cfg["리포트최대"]
    need = [f for f in found or [] if f.get("찾음") and f.get("재인식필요")]
    if not need:
        return found, words, []
    wins = art.report_recheck_windows(found, total=total, min_report_sec=min_rep,
                                      max_report_sec=max_rep)
    if not wins:
        return found, words, []
    where = ", ".join(str(int(f.get("no") or 0)) for f in need)
    span = sum(b - a for a, b in wins)
    if progress:
        progress(f"2차 검증: 구간 {where} 가 기준에 못 미쳐 주변 {fmt_clock(span)} 대역을 "
                 f"정밀 모델로 다시 확인합니다")
    t0 = time.time()
    if retranscribe is not None:
        extra = retranscribe(wins)
    else:
        extra, _engine, _times, _tot, _cached = _transcribe_for_analysis(
            ffmpeg, video, S, prompt=prompt, progress=progress, should_stop=should_stop,
            articles=articles, ranges=wins)
    if not extra:
        if progress:
            progress("2차 검증: 다시 읽은 내용이 없어 보정을 건너뜁니다")
        return found, words, wins
    words = merge_words(words, extra, wins)
    rating = cfg["판정하한"] if hit_ratio is None else float(hit_ratio)
    found = art.verify_and_refine_segments(found, words, total=total, min_report_sec=min_rep,
                                           max_report_sec=max_rep, hit_ratio=rating)
    if progress:
        progress(f"2차 검증: 정밀 재인식 {fmt_clock(span)} · {time.time() - t0:.1f}초")
    return found, words, wins


def _preword_settings(S, prompt=""):
    """_transcribe_for_analysis 와 같은 음성 설정 묶음 (v1.5.6 — 미리 받아쓴 낱말을 쓸 때)"""
    S = S or {}
    return {"모델": S.get("모델") or "", "언어": S.get("언어") or "ko",
            "부호제거": True, "최대글자": 24, "가속": S.get("가속") or "자동",
            "초기프롬프트": prompt or "",
            "음성엔진": S.get("음성엔진") or "whisper",
            "음성엔진폴백": S.get("음성엔진폴백", True),
            "Cohere창초": S.get("Cohere창초") or ""}


def _transcribe_with_prewords(ffmpeg, video, S, prewords, prompt="", progress=None,
                              should_stop=None):
    """녹화 중 미리 받아쓴 낱말 + 비어 있는 끝부분만 마저 받아쓰기 (v1.5.6)

    돌려주는 값 : (words, engine, times, total, False) — _transcribe_for_analysis 와 같은 모양
    녹화가 끝나는 순간 이미 대부분 받아져 있으므로 **음성 인식 대기 시간이 거의 0** 입니다.
    """
    times = {"소리 추출": 0.0, "받아쓰기": 0.0, "1단계": 0.0, "2단계": 0.0, "미리받아쓰기": 0.0}
    total = _video_seconds(ffmpeg, video) or None
    sub = _preword_settings(S, prompt)
    engine = sm.speech_engine(dict(sub))
    words = []
    for w in prewords or []:
        try:
            words.append((float(w[0]), float(w[1]), str(w[2])))
        except (TypeError, ValueError, IndexError):
            continue
    words.sort(key=lambda w: w[0])
    if progress:
        progress(f"미리 받아쓴 내용을 씁니다 — 낱말 {len(words)}개 "
                 f"({engine['label']} · {engine['model']})")
    t0 = time.time()
    tail_end = max((w[1] for w in words), default=0.0)
    if total and tail_end < float(total) - 3.0 and not (should_stop and should_stop()):
        pad = 2.0
        start = max(0.0, tail_end - pad)
        if progress:
            progress(f"마지막 남은 {fmt_clock(max(0.0, float(total) - start))}만 마저 받아씁니다 "
                     f"(이미 {fmt_clock(tail_end)}까지 받아 둠)")
        with sm.tracked_tempdir("pre_") as td:
            tmp = Path(td)
            extra = _transcribe_windows(ffmpeg, video, [(start, float(total))], tmp, sub,
                                        None, progress, should_stop, fast=True, tag="마무리 ")
        if extra:
            words = merge_words(words, extra, [(start, float(total))])
        times["받아쓰기"] = time.time() - t0
    else:
        times["미리받아쓰기"] = 0.0
    return words, engine, times, total, False


def apply_boundary_offsets(found, cfg=None, total=None, progress=None):
    """v2.1.6 — 시작·끝 보정을 **찾은 구간 전체에 한 번** 반영합니다

    설정 창(⚙ 모델 · 세부 설정)의 `시작 보정(초)`·`끝 보정(초)` 을 모든 찾기 방식
    (얼굴/화면 · 기사/음성 · 복합 판단 · 큐시트 예상 시간대 · 자막 패턴)에서 똑같이 적용합니다.
    `-` 는 더 이른 쪽, `+` 는 더 늦은 쪽 — 미리보기 창의 `◀ -1초` / `+1초 ▶` 와 같은 방향입니다.
    """
    if not found:
        return found
    cfg = cfg or {}
    try:
        start_off = float(cfg.get("시작보정", 0.2) if cfg.get("시작보정") not in (None, "")
                          else 0.2)
    except (TypeError, ValueError):
        start_off = 0.2
    try:
        end_off = float(cfg.get("끝보정", 0.0) if cfg.get("끝보정") not in (None, "")
                        else 0.0)
    except (TypeError, ValueError):
        end_off = 0.0
    try:
        import face_anchor as _fa
        lines = _fa.apply_boundary_offsets(found, start_offset=start_off,
                                          end_offset=end_off, total=total)
    except Exception as e:
        if progress:
            progress(f"시작·끝 보정을 건너뜁니다: {e}")
        return found
    if progress:
        progress(f"시작 보정 {start_off:+g}초 · 끝 보정 {end_off:+g}초를 찾은 구간 "
                 f"{len([f for f in found if f.get('찾음')])}개에 반영했습니다")
        for line in lines:
            progress(line)
    return found


def find_articles(ffmpeg, video, S, articles, progress=None, should_stop=None,
                  ranges=None, hit_ratio=None, on_words=None, prewords=None,
                  on_stage=None, precomputed_rows=None):
    """기사 원고로 구간을 찾습니다 (v1.4.4 — 실제 엔진 표시 · 캐시 · 진행률/남은 시간 · 단계별 소요)

    articles : [(번호, 글)] — 번호는 구간 번호
    돌려주는 값: [{'no','start','end','score','제목','찾음','첫문장찾음','끝문장찾음','스냅','후보'}]

    1) 영상 소리를 16kHz 모노 WAV 로 **한 번만** 뽑아 10분씩 나눠 받아씁니다.
    2) 기사는 구간 번호 순서대로만 찾습니다 — 앞 구간이 끝난 뒤에서 다음 구간을 찾습니다.
    3) 찾은 시작·끝 둘레의 **화면 전환·무음 경계**로 시각을 맞춥니다(±4초).
    4) 같은 영상·같은 설정이면 지난 받아쓰기(`자막기록/분석_*.json`)를 그대로 써서 즉시 끝냅니다.

    v1.5.0 — CPU PC 는 2단계로 받아씁니다(빠른 모델로 훑고 앵커 후보 주변만 다시).
             `ranges` 를 주면 그 시각 주변만 인식하는 '범위 지정 인식'.
             찾은 구간마다 신뢰도를 판정해 `자동진행`/`검토이유` 를 붙입니다.
    v1.5.4 — 1차 매칭·경계 맞춤 뒤 **2차 검증**으로 모든 구간의 시작·끝을 리포트 길이 기준
             (기본 80~300초)으로 다시 따지고, 그래도 부족하면 그 대역만 정밀 모델로
             다시 읽어(`recheck_report_segments`) 한 번 더 보정합니다.
    v1.5.6 — `prewords` 를 주면 녹화 중 미리 받아쓴 낱말을 그대로 써서 음성 인식 대기 없이
             바로 기사 대조로 넘어갑니다. 마지막에 **스튜디오(앵커) 화면 경계 보정**을 더합니다.
    """
    from article_segments import match_articles, prompt_for, tidy_found
    import article_segments as art
    import article_match as am

    articles = [(int(no), str(text or "").strip()) for no, text in articles or []
                if str(text or "").strip()]
    if not articles:
        raise ValueError("기사가 없습니다 — 먼저 기사 원고를 넣어 주세요.")
    if not sm.speech_available(S):
        raise RuntimeError(_no_engine_message(S, "기사 구간을 찾을 수 없습니다"))
    t_all = time.time()
    if on_stage:
        try:
            on_stage("📄 기사 분석 중", f"{Path(video).name} · 기사 {len(articles)}개")
        except Exception:
            pass
    if prewords:
        # v1.5.6 — 녹화 중 실시간으로 받아 둔 낱말 (음성 인식 대기 거의 0)
        words, engine, times, total, _cached = _transcribe_with_prewords(
            ffmpeg, video, S, prewords, prompt=prompt_for(articles), progress=progress,
            should_stop=should_stop)
    else:
        words, engine, times, total, _cached = _transcribe_for_analysis(
            ffmpeg, video, S, prompt=prompt_for(articles), progress=progress,
            should_stop=should_stop, articles=articles, ranges=ranges, on_words=on_words)
    # 캐시로 끝난 분석이면 정밀 재인식은 건너뜁니다 — 같은 낱말로 또 읽어 봐야 결과가 같고,
    #   '같은 영상은 즉시' 라는 캐시 약속만 깨집니다 (v1.5.4).
    _was_cached = bool(_cached)
    times["기사 대조"] = 0.0
    times["경계 맞춤"] = 0.0
    if should_stop and should_stop():
        return []
    if not words:
        why = ("소리가 없는 영상입니다" if not _has_audio(ffmpeg, video)
               else "음성 인식 결과가 비어 있습니다 — 말소리가 작거나 잡음이 많을 수 있습니다")
        raise RuntimeError(f"{why} ({engine['label']} · {engine['model']}). "
                           "말소리가 있는 영상인지 확인하고, [⬇ 모델 받기]로 모델이 받아져 있는지 보세요.")
    if progress:
        progress(f"기사 {len(articles)}개와 음성을 대조하는 중… (낱말 {len(words)}개)")
    t0 = time.time()
    fps = _video_fps(ffmpeg, video)          # v1.4.9 — 앞뒤 15프레임 여유
    rating = analysis_config(S)['판정하한'] if hit_ratio is None else float(hit_ratio)
    found = match_articles(articles, words, total=total, fps=fps, hit_ratio=rating,
                           progress=progress)
    times["기사 대조"] = time.time() - t0
    # v1.4.9 — 못 찾은 구간은 후보 자리에서 실제로 인식된 말을 함께 보여 줍니다
    from article_segments import snippet_at
    for f in found:
        if f.get("찾음"):
            continue
        for c in (f.get("후보") or [])[:3]:
            if not c.get("text"):
                c["text"] = snippet_at(words, c.get("start"), span=5.0)
    ok = [f for f in found if f.get("찾음")]
    # 3) 화면 전환·무음 경계에 시작·끝 맞추기
    t0 = time.time()
    if ok and not (should_stop and should_stop()):
        found = _snap_found_rows(ffmpeg, video, found, total=total, progress=progress)
    times["경계 맞춤"] = time.time() - t0
    # 3b) 첫 구간 오프닝 규칙 (v1.5.1) — '현재시간을 알려드립니다' 다음 '여러분 안녕하십니까'
    cfg = analysis_config(S)
    op = {}
    if cfg["첫구간규칙"]:
        found, op = art.apply_opening_rule(
            found, words, cue=cfg["첫구간시보"], greet=cfg["첫구간멘트"],
            use_cue=cfg["첫구간시보사용"], use_greet=cfg["첫구간멘트사용"],
            min_start=cfg["첫구간최소시각"], use_min=cfg["첫구간최소사용"],
            hit_ratio=cfg["판정하한"], min_len=cfg["최소길이"], max_len=cfg["최대길이"])
        if progress:
            progress(opening_report_line(op))
        # 3b-2) v2.1.0 — 선행 문구 직후을 **프레임(장면 전환)** 으로 확정
        #   음성 타임스탬프는 0.5~1.5초 늦게 찍혀, 선행 문구 뒤 시작이 늘 1초쯤 밀렸습니다.
        #   선행 문구가 끝난 0~8초 안에서 오프닝·시보 그래픽 → 앵커 스튜디오로 바뀌는
        #   **첫 프레임**을 찾아 시작으로 씁니다. 못 찾으면 기존 값에서 0.5초 안전 오프셋.
        found = refine_opening_start(found, ffmpeg, video, op, cfg, total=total,
                                     progress=progress)
    # 3c) 2차 검증 (v1.5.4) — 리포트 길이 기준으로 모든 구간의 시작·끝을 다시 따집니다.
    #    짧으면(최소 미만) 끝 문장을 뒤에서, 겹치거나 짧으면 시작 문장을 앞에서 다시 찾고,
    #    그래도 부족하면(옵션) 그 대역만 정밀 모델로 다시 읽어 한 번 더 보정합니다.
    min_rep = cfg["리포트최소"] if cfg["리포트검증"] else 0.0
    max_rep = cfg["리포트최대"] if cfg["리포트검증"] else 0.0
    if min_rep > 0 and not (should_stop and should_stop()):
        if on_stage:
            try:
                on_stage("🔍 2차 검증 중",
                         f"리포트 {min_rep:.0f}~{max_rep:.0f}초 기준으로 시작·끝 다시 확인")
            except Exception:
                pass
        t0 = time.time()
        found = art.verify_and_refine_segments(
            found, words, total=total, min_report_sec=min_rep, max_report_sec=max_rep,
            hit_ratio=cfg["판정하한"], min_len=cfg["최소길이"])
        moved = [f for f in found if f.get("보정")]
        if moved:
            found = _snap_found_rows(ffmpeg, video, found, total=total, progress=progress,
                                     only=moved)
        need = [f for f in found if f.get("찾음") and f.get("재인식필요")]
        precise_ran = False
        if cfg["리포트정밀"] and cfg["켜기"] != "끄기" and need and not _was_cached:
            found, words, wins = recheck_report_segments(
                ffmpeg, video, S, words, found, total=total, progress=progress,
                should_stop=should_stop, articles=articles, prompt=prompt_for(articles))
            precise_ran = bool(wins)
            if wins:
                moved = [f for f in found if f.get("보정")]
                if moved:
                    found = _snap_found_rows(ffmpeg, video, found, total=total,
                                             progress=progress, only=moved)
        times["2차 검증"] = time.time() - t0
        if progress:
            note = " · 정밀 재인식" if precise_ran else (
                " · 정밀 재인식은 캐시라 건너뜀" if (need and _was_cached) else "")
            progress(f"2차 검증: 리포트 {min_rep:.0f}~{max_rep:.0f}초 기준으로 구간 {len(ok)}개 "
                     f"다시 확인 — 보정 {len([f for f in found if f.get('보정')])}개" + note)
            for line in art.verify_report_lines(found, min_report_sec=min_rep,
                                                max_report_sec=max_rep):
                progress(line)
    # 3d) 스튜디오(앵커) 화면 경계 보정 (v1.5.6)
    #   리포트가 끝나면 늘 스튜디오 화면으로 돌아옵니다. 기사 끝은 **스튜디오로 바뀍는 순간 직전**,
    #   다음 기사 시작은 **앵커가 소개하는 스튜디오 화면부터** 맞춥니다.
    #   v2.0.3 — 복합 판단에서 '스튜디오(앵커) 감지'를 켜 두면 단독 옵션이 꺼져 있어도 함께 씁니다.
    # v2.2.0 — 복합 판단을 켜면 영상 전체 2fps 얼굴·화면 rows 를 **여기서 한 번만** 만들어
    #   스튜디오 보정(3d) · 얼굴 보정(3e) · 복합 판단(3f)이 함께 씁니다 (두 번 훑던 것을 없앰)
    combo_ctx = None
    # v2.3.0 — 녹화 중 미리 훑어 둔 rows (live_video.LiveVideoAnalyzer 결과)
    _pre = dict(precomputed_rows or {})
    pre_face = _pre.get("얼굴rows", _pre.get("face_rows"))
    pre_studio = _pre.get("스튜디오rows", _pre.get("studio_rows"))
    if (cfg["복합판단"] or pre_face is not None or pre_studio is not None) \
            and not (should_stop and should_stop()):
        try:
            import face_anchor as _fa0
            _fa0.ensure_embeddings(None, (cfg.get("얼굴엔진") or None), log=progress)
        except Exception:
            pass
        try:
            if cfg["복합판단"]:
                combo_ctx = combo_context(ffmpeg, video, S, total=total, progress=progress,
                                          should_stop=should_stop,
                                          face_rows=pre_face, studio_rows=pre_studio)
            else:
                combo_ctx = {"얼굴rows": pre_face, "스튜디오rows": pre_studio}
        except Exception as e:
            combo_ctx = None
            if progress:
                progress(f"  · 복합 판단 준비를 건너뜁니다: {e}")
    use_studio = bool(cfg["스튜디오보정"] or (cfg["복합판단"] and cfg["복합스튜디오"]))
    if use_studio and any(f.get("찾음") for f in found) \
            and not (should_stop and should_stop()):
        if on_stage:
            try:
                on_stage("🎬 스튜디오 경계 보정 중", "화면 전환에 시작·끝을 맞추는 중")
            except Exception:
                pass
        t0 = time.time()
        try:
            import studio_detect as sd
            found, studio_lines = sd.refine_segments(
                found, ffmpeg, video, total=total, min_share=cfg["스튜디오비중"],
                include_start=cfg["스튜디오시작포함"], min_len=cfg["최소길이"],
                progress=progress, should_stop=should_stop,
                studio_rows=((combo_ctx or {}).get("스튜디오rows")))
            times["스튜디오"] = time.time() - t0
            if progress:
                progress(sd.summary_line(found))
        except Exception as e:
            times["스튜디오"] = time.time() - t0
            if progress:
                progress(f"스튜디오 화면 경계 보정을 건너뜁니다: {e}")
        ok = [f for f in found if f.get("찾음")]
    # 3e) 아나운서 얼굴 앵커 (v1.5.7) — 등록한 얼굴이 나오면 시작, 다시 나오면 끝 버로 직전
    #   cv2·모델·등록 사진이 없으면 아무것도 하지 않고 위 스튜디오 보정 결과를 그대로 씁니다.
    #   v2.0.3 — 복합 판단에서 '얼굴 인식'을 켜 두면 단독 옵션이 꺼져 있어도 함께 씁니다.
    use_face = bool(cfg["얼굴인식"] or (cfg["복합판단"] and cfg["복합얼굴"]))
    if use_face and any(f.get("찾음") for f in found) \
            and not (should_stop and should_stop()):
        try:
            import face_anchor as fa
            st = fa.engine_state()
            if st["준비"]:
                if on_stage:
                    try:
                        on_stage("🙂 아나운서 얼굴 확인 중",
                                 f"등록한 얼굴 {st['등록']}장으로 시작·끝을 맞추는 중")
                    except Exception:
                        pass
                t0 = time.time()
                face_engine, face_thr, _face_comp = face_setup(cfg, None)
                found, face_lines = fa.apply_face_anchor(
                    found, ffmpeg, video, total=total, min_len=cfg["리포트최소"],
                    end_window=cfg["얼굴뒤여유"], threshold=face_thr,
                    fps=cfg["얼굴스캔간격"], progress=progress, should_stop=should_stop,
                    engine=face_engine, lead=cfg["얼굴시작앞당김"],
                    rows=((combo_ctx or {}).get("얼굴rows")))
                times["얼굴"] = time.time() - t0
                if progress:
                    for line in face_lines:
                        progress(line)
                    progress(fa.summary_line(found))
                found = art.tidy_found(found, total=total)   # 겹침 0 보장
                ok = [f for f in found if f.get("찾음")]
            elif progress:
                progress("아나운서 얼굴 인식을 건너뜁니다 — " + (st.get("안내") or ""))
        except Exception as e:
            if progress:
                progress(f"아나운서 얼굴 인식을 건너뜁니다: {e}")
    # 3e2) 끝 화면 (v2.1.2) — 리포트가 끝나고 스튜디오가 아닌 로고 화면이 나오면 그 직전을 끝으로
    #   얼굴·스튜디오로 끝을 이미 옮긴 구간은 건드리지 않고, 등록한 끝 화면이 없으면
    #   아무것도 하지 않습니다.
    if cfg["끝화면"] and any(f.get("찾음") for f in found) \
            and not (should_stop and should_stop()):
        try:
            import end_screen as es
            if es.count() > 0:
                if on_stage:
                    try:
                        on_stage("🏁 끝 화면 확인 중",
                                 "로고 화면이 나오면 그 직전을 구간 끝으로 맞춥니다")
                    except Exception:
                        pass
                t0 = time.time()
                found, es_lines = es.apply_end_screen(
                    found, ffmpeg, video, total=total,
                    end_window=cfg["얼굴뒤여유"],
                    threshold=float(cfg["끝화면유사도"]),
                    min_len=cfg["최소길이"],
                    progress=progress, should_stop=should_stop,
                    end_margin=float(cfg.get("끝화면여유") or 0.0))
                times["끝화면"] = time.time() - t0
                if progress:
                    for line in es_lines:
                        progress(line)
                    progress(es.summary_line(found))
                found = art.tidy_found(found, total=total)   # 겹침 0 보장
                ok = [f for f in found if f.get("찾음")]
        except Exception as e:
            if progress:
                progress(f"끝 화면 경계를 건너뜁니다: {e}")
    # 3f) 복합 판단(중복 체크) — 켜 둔 신호를 함께 따져 채택·보충 (v2.0.3)
    combo_lines = []
    if cfg["복합판단"] and not (should_stop and should_stop()):
        if on_stage:
            try:
                on_stage("🧩 복합 판단 중", "기사·얼굴·스튜디오·끝 멘트를 함께 확인")
            except Exception:
                pass
        t0 = time.time()
        try:
            if combo_ctx is None:
                combo_ctx = combo_context(ffmpeg, video, S, total=total, progress=progress,
                                          should_stop=should_stop,
                                          face_rows=pre_face, studio_rows=pre_studio)
            ctx = combo_ctx
            found, combo_lines = combo_apply(found, ctx, ffmpeg=ffmpeg, video=video,
                                             words=words, total=total, progress=progress,
                                             should_stop=should_stop)
            times["복합 판단"] = time.time() - t0
        except Exception as e:
            times["복합 판단"] = time.time() - t0
            combo_lines = [f"  · 복합 판단을 건너뜁니다: {e}"]
            if progress:
                progress(combo_lines[0])
    # 4) 신뢰도 판정 — 자동 업로드를 해도 되는 구간인지 (v1.5.0)
    found, reviews = art.judge_found(found, lower=cfg["일치하한"], min_len=cfg["최소길이"],
                                     max_len=cfg["최대길이"], video=video,
                                     min_report_sec=min_rep, max_report_sec=max_rep)
    if cfg["복합판단"]:
        # v2.0.3 — 신호 두 개 이상이 맞은 구간은 '검토 필요'에서 빼고 자동 진행으로 되돌립니다
        before = len(reviews)
        reviews = combo_override_reviews(found, reviews)
        if progress and len(reviews) != before:
            progress(f"복합 판단: 신호가 맞은 구간 {before - len(reviews)}개를 자동 진행으로 "
                     "되돌렸습니다")
    if progress:
        ok = [f for f in found if f.get("찾음")]
        for line in found_report_lines(found, source="기사"):
            progress(line)            # v1.4.7 — 어느 자리에서 찾았고 왜 못 찾았는지
        progress(f"기사 {len(articles)}개 중 {len(ok)}개 구간을 찾았습니다"
                 + (f" — {engine['label']}" if engine["engine"] != "cpu" else ""))
        if reviews:
            progress(f"검토 필요 {len(reviews)}개 — 자동 업로드에서 빼고 "
                     f"[확인 후 업로드]로 넘깁니다")
            for r in reviews:
                progress(f"  · 구간 {r.get('no')}: " + " · ".join(r.get("이유") or []))
        two_step = ""
        if times.get("1단계") or times.get("2단계"):
            progress("2단계 인식: [1단계(빠른 모델) {a:.1f}초] [2단계(고른 모델) {b:.1f}초]".format(
                a=float(times.get("1단계") or 0.0), b=float(times.get("2단계") or 0.0)))
            two_step = " · 2단계 [1단계 {a:.1f}초 · 2단계 {b:.1f}초]{cut}".format(
                a=float(times.get("1단계") or 0.0), b=float(times.get("2단계") or 0.0),
                cut=(f" (전체 {fmt_clock(total)} 중 {fmt_clock(times['_재인식길이'])} 재인식)"
                     if times.get("_재인식길이") else ""))
        progress("단계별 소요: [1. 음성추출 {a:.1f}초] [2. 음성인식({who}) {b:.1f}초] "
                 "[3. 기사매칭 {c:.1f}초] [4. 경계맞춤 {d:.1f}초] [5. 2차검증 {e:.1f}초]{st}{fa} · "
                 "합계 {tot:.1f}초{two}".format(
                     a=float(times.get("소리 추출") or 0.0),
                     who=engine_detail(engine),
                     b=float(times.get("받아쓰기") or 0.0),
                     c=float(times.get("기사 대조") or 0.0),
                     d=float(times.get("경계 맞춤") or 0.0),
                     e=float(times.get("2차 검증") or 0.0),
                     st=(f" [6. 스튜디오 {float(times['스튜디오']):.1f}초]"
                         if times.get("스튜디오") else ""),
                     fa=(f" [7. 얼굴 {float(times['얼굴']):.1f}초]"
                         if times.get("얼굴") else ""),
                     tot=time.time() - t_all, two=two_step))
        if times.get("복합 판단"):
            progress(f"복합 판단(중복 체크)에 {float(times['복합 판단']):.1f}초 걸렸습니다 "
                     f"— 켠 신호: {', '.join(art.combo_signals(cfg))}")
    # v2.1.6 — 기사/음성·복합 판단으로 찾은 구간에도 시작·끝 보정을 한 번 (모든 방식 공통)
    found = apply_boundary_offsets(found, cfg, total=total, progress=progress)
    return found


def face_setup(cfg, base=None):
    """설정값 → (엔진, 같은 사람 기준, 복합 보조 기준) — 엔진별 기본값을 알아서 골라 줍니다 (v2.1.0)

    InsightFace(ArcFace)는 42%, YuNet+SFace 는 36.3% 가 기본입니다. 설정.ini 에 예전
    기본값(36.3)이 남아 있어도, 정밀 엔진을 쓰면 정밀 기준을 씁니다(사용자가 자신의
    값을 넣었으면 `얼굴유사도정밀` 이 그 값을 갖습니다).
    """
    import face_anchor as fa
    eng = fa.effective_engine((cfg or {}).get("얼굴엔진") or None, base)
    if eng == "insightface":
        thr = float((cfg or {}).get("얼굴유사도정밀") or fa.SIM_MIN_INSIGHT)
        comp = float((cfg or {}).get("복합보조유사도정밀") or fa.SIM_MIN_INSIGHT_COMPANION)
    else:
        thr = float((cfg or {}).get("얼굴유사도") or fa.SIM_MIN)
        comp = float((cfg or {}).get("복합보조유사도") or fa.SIM_MIN_COMPANION)
    return eng, thr, comp


def find_face_reports(ffmpeg, ffprobe, video, S, slots=None, limit=None, progress=None,
                      should_stop=None, base=None, total=None, detector=None,
                      embedder=None, refs=None, refine=True, windows=None, precomputed_rows=None):
    """기사 없이 **아나운서 얼굴만으로** 리포트 구간을 찾습니다 (v2.0.0)

    · 영상을 처음부터(또는 '첫 구간 최소 시각' 옵션이 켜져 있으면 그 뒤부터) 훑어
      등록한 얼굴이 나오는 자리(F_0 · F_1 …)를 찾습니다.
    · F_i 가 나오는 순간이 시작, F_(i+1) 이 다시 나오는 0.06초 전이 끝입니다.
    · 최소 길이(기본 60초)보다 짧은 인사·단신은 빼고, 최대 길이(기본 300초)는 상한으로 자릅니다.
    · `slots` 를 주면 그 번호 순서대로 채웁니다(없으면 1번부터).

    돌려주는 값: (found, info)
        found : find_articles 와 같은 모양 — 'no','start','end','score','제목','찾음'
        info  : {'리포트': [...], '뺀구간': [...], '전체': 초, '시작': 초}
    """
    import face_anchor as fa

    _pre = dict(precomputed_rows or {})
    pre_face = _pre.get("얼굴rows", _pre.get("face_rows"))
    pre_studio = _pre.get("스튜디오rows", _pre.get("studio_rows"))
    cfg = analysis_config(S)
    limit = int(limit or cfg["얼굴최대리포트"] or fa.FACE_MAX_REPORTS)
    limit = max(1, min(int(fa.FACE_MAX_REPORTS), limit))
    st = fa.engine_state(base)
    combo = bool(cfg["복합판단"] and cfg["복합스튜디오"])
    face_engine, face_thr, face_comp = face_setup(cfg, base)
    if not st.get("준비") and not combo:
        raise RuntimeError(st.get("안내") or "아나운서 얼굴 인식을 쓸 수 없습니다.")
    if not st.get("준비") and progress:
        progress("아나운서 얼굴을 쓸 수 없습니다 — 복합 판단의 화면(스튜디오·파란 단신) "
                 "신호로 리포트를 찾아봅니다")
    if not ffmpeg:
        raise RuntimeError("ffmpeg 가 없어 영상을 훑을 수 없습니다.")
    if not total:
        try:
            total = duration_of(ffprobe, video) if ffprobe else 0.0
        except Exception:
            total = 0.0
    if not total:
        total = 0.0
    t0 = cfg["첫구간최소시각"] if cfg["첫구간최소사용"] else 0.0
    if windows:
        # v2.1.5 — 큐시트 예상 시간대만 보므로 '첫 구간 최소 시각' 같은 전체 규칙은 켜지 않음
        if progress:
            progress(f"큐시트 예상 시간대 {len(windows)}곳만 봅니다 — 영상 전체를 훑지 않습니다")
        t0 = 0.0
    if progress:
        progress(f"아나운서 얼굴만으로 리포트 찾기 — 기사 없이 영상만 봅니다"
                 f" ({'최소 ' + fmt_clock(t0) + '부터' if t0 else '처음부터'} · "
                 f"최소 {cfg['얼굴최소길이']:.0f}초)")
    reports, skipped, note = fa.face_only_find(
        ffmpeg, video, total=total, t0=t0, min_len=cfg["얼굴최소길이"],
        max_len=cfg["얼굴최대길이"], fps=cfg["얼굴스캔간격"], base=base,
        detector=detector, embedder=embedder, refs=refs, threshold=face_thr,
        limit=limit, refine=refine, progress=progress, should_stop=should_stop,
        companion=(face_comp if cfg["복합판단"] else None),
        classify=cfg["파랑단신"], blue_min=cfg["파랑기준"], min_share=cfg["스튜디오비중"],
        engine=face_engine,
        end_check=bool(cfg.get("끝화면", True)),
        end_threshold=float(cfg.get("끝화면유사도") or 0.80),
        end_margin=float(cfg.get("끝화면여유") or 0.0),
        dan_separate=bool(cfg.get("단신따로자르기", False)),
        dan_min_len=float(cfg.get("단신최소길이") or 30.0),
        lead=cfg.get("얼굴시작앞당김"),
        windows=windows, rows=pre_face, studio_rows=pre_studio)
    if not reports and combo and not (should_stop and should_stop()):
        # v2.0.3 — 얼굴로 못 찾았으면 화면(파란 단신 앞 리포트)만으로 다시 찾습니다
        if progress and note:
            progress(f"  · {note}")
            progress("화면 신호만으로 리포트를 다시 찾아봅니다")
        reports, initro = find_studio_reports(
            ffmpeg, video, S, total=total, slots=slots, limit=limit,
            progress=progress, should_stop=should_stop, rows=pre_studio)
        if reports:
            for k, r in enumerate(reports):
                r["화면단독"] = True
            reports = apply_boundary_offsets(reports, cfg, total=total, progress=progress)
            return reports, dict(initro, 뺀구간=skipped, 얼굴없음=True)
    if not reports:
        raise RuntimeError(note or "얼굴이 나오는 구간을 찾지 못했습니다.")
    nums = list(slots) if slots else []
    found = []
    for k, rep in enumerate(reports):
        no = int(nums[k]) if k < len(nums) else (k + 1)
        title = str(rep.get("제목") or "").strip()      # v2.1.5 — 큐시트 제목이 있으면 그대로
        found.append({"no": no, "start": round(float(rep["start"]), 2),
                      "end": round(float(rep["end"]), 2), "score": 1.0,
                      "제목": title or f"리포트 {k + 1}", "찾음": True, "자동진행": True,
                      "얼굴단독": True, "길이": round(float(rep.get("길이") or 0.0), 2),
                      "얼굴유사도": rep.get("얼굴유사도"),
                      "큐시트": bool(rep.get("큐시트")), "근거": rep.get("근거"),
                      "검토이유": []})
    info = {"리포트": reports, "뺀구간": skipped, "전체": float(total), "시작": float(t0 or 0.0),
            "슬롯": nums, "찾은수": len(found), "최대": limit}
    if progress:
        progress(f"얼굴로 찾은 리포트 {len(found)}개 — "
                 + " · ".join(f"{f['no']}: {fmt_clock_fine(f['start'])}~{fmt_clock_fine(f['end'])}"
                              for f in found[:6])
                 + (" …" if len(found) > 6 else ""))
        if skipped:
            progress(f"짧아서 뺀 구간 {len(skipped)}개 — 최소 길이를 낮추면 함께 잡힙니다")
    # v2.1.6 — 얼굴/화면·큐시트로 찾은 구간에도 시작·끝 보정을 한 번 (모든 방식 공통)
    found = apply_boundary_offsets(found, cfg, total=total, progress=progress)
    return found, info


def rematch(articles, words, S, hit_ratio=None, total=None, fps=30.0):
    """이미 받아쓴 결과로 기사 구간을 **다시** 찾기 — 음성 인식 없음 (v1.5.0)

    화면의 '일치율 하한'을 바꾸면 이 함수로 즉시 다시 판정합니다(캐시된 낱말 사용).
    돌려주는 값은 find_articles 와 같습니다 — 각 구간에 자동진행/검토이유 가 붙습니다.
    """
    from article_segments import match_articles
    import article_segments as art

    rows = [(int(no), str(t or "").strip()) for no, t in articles or []
            if str(t or "").strip()]
    if not rows or not words:
        return []
    cfg = analysis_config(S)
    rating = cfg["판정하한"] if hit_ratio is None else float(hit_ratio)
    found = match_articles(rows, words, total=total, fps=fps, hit_ratio=rating)
    if cfg["첫구간규칙"]:                     # v1.5.1 — 다시 판정해도 첫 구간 규칙은 그대로
        found, _op = art.apply_opening_rule(
            found, words, cue=cfg["첫구간시보"], greet=cfg["첫구간멘트"],
            use_cue=cfg["첫구간시보사용"], use_greet=cfg["첫구간멘트사용"],
            min_start=cfg["첫구간최소시각"], use_min=cfg["첫구간최소사용"],
            hit_ratio=cfg["판정하한"], min_len=cfg["최소길이"], max_len=cfg["최대길이"])
    # v1.5.4 — 다시 판정해도 2차 검증은 그대로 (저장된 낱말만 쓰므로 빠릅니다)
    min_rep = cfg["리포트최소"] if cfg["리포트검증"] else 0.0
    max_rep = cfg["리포트최대"] if cfg["리포트검증"] else 0.0
    if min_rep > 0:
        found = art.verify_and_refine_segments(
            found, words, total=total, min_report_sec=min_rep, max_report_sec=max_rep,
            hit_ratio=cfg["판정하한"], min_len=cfg["최소길이"])
    found, _reviews = art.judge_found(found, lower=cfg["일치하한"], min_len=cfg["최소길이"],
                                      max_len=cfg["최대길이"],
                                      min_report_sec=min_rep, max_report_sec=max_rep)
    return found


# ================================================================ 검토 필요 목록 (v1.5.0)
# 자동 업로드에서 빠진 구간을 프로그램 폴더의 검토필요.json 에 남깁니다.
# 유튜브 연결 탭에서 [확인 후 업로드] / [제외] 로 하나씩 처리합니다.
REVIEW_FILE = "검토필요.json"
REVIEW_LIMIT = 40


def review_path(path=None):
    return Path(path) if path is not None else (Path(sm.BASE) / REVIEW_FILE)


def review_id(item):
    """검토 항목 하나의 열쇠 — 같은 영상·같은 구간이면 같은 값"""
    import hashlib
    key = "|".join(str(item.get(k) or "") for k in ("영상", "no", "start", "end", "파일"))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def load_review(path=None):
    """검토 필요 목록 → [dict] (없거나 깨졌으면 빈 목록)"""
    import json
    try:
        data = json.loads(Path(review_path(path)).read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = data.get("items") if isinstance(data, dict) else data
    out = []
    for it in rows or []:
        if not isinstance(it, dict):
            continue
        it = dict(it)
        it["id"] = it.get("id") or review_id(it)
        it["이유"] = [str(x) for x in (it.get("이유") or [])]
        out.append(it)
    return out


def save_review(items, path=None):
    """검토 필요 목록 저장 — 최근 REVIEW_LIMIT 개만"""
    import json
    rows = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        it = dict(it)
        it["id"] = it.get("id") or review_id(it)
        rows.append(it)
    rows = rows[-REVIEW_LIMIT:]
    try:
        p = Path(review_path(path))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"items": rows}, ensure_ascii=False, indent=1),
                     encoding="utf-8")
        return True
    except Exception:
        return False


def add_review(items, path=None):
    """검토 목록에 더하기 — 같은 항목(열쇠)은 최신 내용으로 바꿉니다."""
    rows = load_review(path)
    for it in items or []:
        if not isinstance(it, dict):
            continue
        it = dict(it)
        it["id"] = it.get("id") or review_id(it)
        rows = [r for r in rows if r.get("id") != it["id"]]
        rows.append(it)
    save_review(rows, path)
    return rows


def drop_review(ids, path=None):
    """처리한 항목 빼기 ([확인 후 업로드]·[제외])"""
    want = {str(x) for x in ([ids] if isinstance(ids, str) else (ids or []))}
    rows = [r for r in load_review(path) if str(r.get("id")) not in want]
    save_review(rows, path)
    return rows


def engine_detail(engine):
    """음성 인식 엔진을 한눈에 — 'GPU CUDA · large-v3-turbo' 처럼 (v1.4.9)"""
    engine = engine or {}
    label = str(engine.get("label") or "CPU")
    name = str(engine.get("gpu") or "").strip()
    model = str(engine.get("model") or "")
    who = label.replace(" (", " ").replace(")", "")
    if "GPU" in label and name:
        who = f"{who} {name}"
    return f"{who} · {model}" if model else who


OPENING_FRAME_SPAN = 8.0       # 선행 문구 뒤 장면 전환을 찾는 거리(초) — v2.1.0
OPENING_SAFETY = 0.5           # 장면 전환을 못 찾았을 때 앞으로 당기는 안전 오프셋(초)


def refine_opening_start(found, ffmpeg, video, op, cfg=None, total=None, progress=None):
    """첫 구간 시작을 **선행 문구 직후의 장면 전환 프레임**으로 확정합니다 (v2.1.0)

    왜 필요한가
      음성 인식(STT) 타임스탬프는 실제 발성보다 0.5~1.5초 늦게 찍힙니다. 그래서
      `현재시각을 알려드립니다` 다음에 시작을 잡으면 늘 1초쯤 밀렸습니다.
    어떻게
      선행 문구가 끝난 0 ~ +8초에서 **오프닝·시보 그래픽 → 앵커 스튜디오**로 바뀌는
      첫 장면 전환(프레임)을 찾아 그 시각을 시작으로 씁니다.
      전환이 안 잡히면 기존 값에서 0.5초 앞으로 당긴 안전 오프셋을 씁니다(선행 문구 끝보다 앞은 안 감).
    돌려주는 값: found (첫 구간 행을 고쳐서)
    """
    rows = [f for f in (found or []) if f.get("찾음")]
    if not rows or not op or not op.get("찾음"):
        return found or []
    first = None
    for f in rows:
        if int(f.get("no") or 0) == 1:
            first = f
            break
    if first is None:
        first = min(rows, key=lambda f: float(f.get("start") or 0.0))
    try:
        old = float(first.get("start") or 0.0)
        end = float(first.get("end") or 0.0)
    except (TypeError, ValueError):
        return found or []
    cue_end = op.get("시보끝")
    cut = None
    if (cfg is None or cfg.get("첫구간시보사용")) and cue_end is not None \
            and ffmpeg and video:
        try:
            import studio_detect as sd
            cut = sd.opening_start_frame(ffmpeg, video, float(cue_end),
                                         span=OPENING_FRAME_SPAN, total=total)
        except Exception:
            cut = None
    if cut is not None and abs(float(cut) - old) <= 25.0:
        new = max(0.0, round(float(cut), 2))
        how = (f"장면 전환 프레임 {new:.2f}초 "
               f"({'앞당김' if new < old else '늦춤'} {abs(new - old):.1f}초)")
    elif "시작 인사" in str(op.get("어디") or ""):
        # 시작 인사('여러분 안녕하십니까')로 잡힌 자리는 이미 실제 발성 시각입니다 —
        #   장면 전환이 안 잡히면 손대지 않습니다(안전 오프셋으로 0.5초 더 당기면 오히려 짧아짐).
        return found or []
    else:
        floor = (float(cue_end) + 0.15) if cue_end is not None else 0.0
        new = round(max(floor, old - OPENING_SAFETY), 2)
        how = "장면 전환을 못 찾아 안전 오프셋 0.5초"
    if abs(new - old) >= 0.05 and (end - new) >= 5.0:
        first["start"] = new
        first["오프닝프레임"] = how
        op["프레임보정"] = how
        if progress:
            progress(f"  · 첫 구간 시작 {fmt_clock(old)} → {fmt_clock(new)} ({how})")
    return found


def opening_report_line(op):
    """오프닝 규칙 결과 한 줄 — 진행 기록·화면에 그대로 씁니다 (v1.5.1)"""
    op = op or {}
    cond = ", ".join(op.get("규칙") or [])
    if op.get("적용"):
        msg = (f"  · 첫 구간 오프닝 규칙[{cond}] — {op.get('어디') or '시보 다음'} "
               f"{fmt_clock_fine(op.get('start') or 0)} 부터 자릅니다")
        if op.get("이전시작") is not None:
            try:
                diff = float(op["이전시작"]) - float(op.get("start") or 0.0)
            except (TypeError, ValueError):
                diff = 0.0
            if abs(diff) >= 0.3:
                msg += f" (원래 {fmt_clock(op['이전시작'])} → {abs(diff):.1f}초 {'늦게 잡던 것을 앞으로' if diff > 0 else '앞당겨'})"
        return msg
    if op.get("찾음"):
        return f"  · 첫 구간 오프닝 규칙[{cond}] — {op.get('이유') or '그대로 두었습니다'}"
    return (f"  · 첫 구간 오프닝 규칙 건너뜀[{cond}] — "
            f"{op.get('이유') or '조건 문구를 찾지 못했습니다'}")


def found_report_lines(found, source="기사"):
    """구간별 결과를 한 줄씩 — 어디서 찾았고, 못 찾았으면 왜·가장 비슷한 곳 (v1.4.7)"""
    out = []
    for f in found or []:
        no = f.get("no")
        if f.get("찾음"):
            extra = ""
            if f.get("전체문장"):
                extra = f" · 문장 {f.get('문장', 0)}/{f.get('전체문장', 0)}"
            if source == "자막 패턴":
                extra = (f" — 시작 '{f.get('시작문구') or ''}'"
                         f" → 끝 '{f.get('끝문구') or ''}'")
            out.append(f"구간 {no}: {source} {no} → {fmt_clock_fine(f['start'])} ~ {fmt_clock_fine(f['end'])}"
                       f" (일치 {float(f.get('score') or 0):.2f}{extra})")
            if f.get("첫구간규칙"):          # v1.5.1 — 첫 구간을 어디서 잡았는지
                back = f.get("규칙전시작")
                tail = (f" (원래 {fmt_clock_fine(back)})" if back is not None else "")
                out.append(f"    · 오프닝 규칙: {f['첫구간규칙']} → "
                           f"{fmt_clock_fine(f['start'])} 부터{tail}")
            alts = [c for c in (f.get("후보") or [])
                    if abs(float(c.get("start", 0)) - float(f["start"])) > 3.0][:2]
            if alts:
                out.append("    · 다른 후보: " + " · ".join(
                    f"{fmt_clock_fine(c['start'])}({int(round(float(c.get('score') or 0) * 100))}%)"
                    for c in alts) + " — 더 맞는 자리를 골랐습니다")
        else:
            cands = f.get("후보") or []
            tail = ""
            if cands:
                tail = " · 가장 비슷한 곳 " + " · ".join(
                    f"{fmt_clock_fine(c['start'])}({int(round(float(c.get('score') or 0) * 100))}%)"
                    for c in cands[:3])
            out.append(f"구간 {no}: 못 찾음 — {f.get('이유') or '일치율이 낮습니다'}{tail}")
            # v1.4.9 — 후보 상위 3개: 시각 · 점수 · 그 자리에서 인식된 말
            for k, c in enumerate(cands[:3], 1):
                text = (c.get("text") or "").strip()
                out.append(f"    · 후보 {k}) {fmt_clock_fine(c.get('start'))} "
                           f"({int(round(float(c.get('score') or 0) * 100))}%)"
                           + (f" \"{text}\"" if text else ""))
    return out


def find_by_patterns(ffmpeg, video, S, limit=5, progress=None, should_stop=None):
    """(옛 기능) 기사 원고 없이 자막 패턴으로 구간 찾기 — v1.4.5

    v1.4.9 — 화면의 '패턴으로 찾기'(칸·단추·키워드 저장)는 사용자 요청으로 없앴습니다.
    이 함수는 옛 검사(tests_v145)·호환을 위해 남겨 두었고, 앱에서 부르는 곳은 없습니다.
    새 코드는 기사 첫 멘트·끝 멘트(article_segments) 를 쓰세요.

    이미 받아쓴 음성(같은 영상이면 분석 캐시)에서 시작 문구·끝 문구를 찾아
    구간 1~limit 의 시작·끝을 채웁니다. 글자 대조만 하므로 0.1초 안에 끝납니다.

    settings : 시작키워드 · 끝키워드 (쉼표로 여러 개 · ○·* 는 아무 글자)
    돌려주는 값: [{'no','start','end','찾음','제목','점수','시작문구','끝문구','스냅'}]
    """
    import pattern_segments as ps
    import article_match as am

    if not sm.speech_available(S):
        raise RuntimeError(_no_engine_message(S, "구간을 찾을 수 없습니다"))
    t_all = time.time()
    words, engine, times, total, _cached = _transcribe_for_analysis(
        ffmpeg, video, S, progress=progress, should_stop=should_stop)
    times["패턴 대조"] = 0.0
    times["경계 맞춤"] = 0.0
    if should_stop and should_stop():
        return []
    if not words:
        why = ("소리가 없는 영상입니다" if not _has_audio(ffmpeg, video)
               else "음성 인식 결과가 비어 있습니다 — 말소리가 작거나 잡음이 많을 수 있습니다")
        raise RuntimeError(f"{why} ({engine['label']} · {engine['model']}). "
                           "말소리가 있는 영상인지 확인하고, [⬇ 모델 받기]로 모델이 받아져 있는지 보세요.")
    starts, ends = ps.start_keywords(S), ps.end_keywords(S)
    if progress:
        progress(f"자막 패턴으로 구간 찾는 중… 시작 문구 {len(starts)}개 · 끝 문구 {len(ends)}개 "
                 f"(낱말 {len(words)}개)")
    t0 = time.time()
    found = ps.find_segments(words, starts, ends, total=total, limit=limit)
    times["패턴 대조"] = time.time() - t0
    for f in found:
        f.setdefault("제목", "")
        f.setdefault("점수", 1.0)
        f["스냅"] = 0
    # 찾은 시작·끝 둘레의 화면 전환·무음 경계로 시각을 맞춥니다(±4초).
    t0 = time.time()
    if found and not (should_stop and should_stop()):
        for f in found:
            cuts, sils = detect_boundaries(ffmpeg, video, f["start"], f["end"], pad=8.0,
                                           total=total)
            if not cuts and not sils:
                continue
            ns, ne, moved = ps.snap_segment(f["start"], f["end"], cuts, sils,
                                            tol=am.SNAP_TOL, min_gap=8.0)
            if moved:
                if progress:
                    progress(f"구간 {f['no']}: 화면 전환에 맞춰 "
                             f"{fmt_clock_fine(ns)} ~ {fmt_clock_fine(ne)}")
                f["start"], f["end"] = ns, ne
                f["스냅"] = int(moved)
        from article_segments import tidy_found
        found = tidy_found(found, total=total)
    times["경계 맞춤"] = time.time() - t0
    if progress:
        took = " · ".join(f"{k} {v:.0f}초" for k, v in times.items()
                          if not str(k).startswith("_") and v > 0.05)
        # v1.4.7 — 짝을 못 찾은 끝 문구를 알려 줍니다 (첫 구간을 놓친 이유가 보이게)
        try:
            loose = [e for e in ps.find_matches(words, ps.end_keywords(S))
                     if not any(float(f["start"]) - 2.0 <= float(e["t1"]) <= float(f["end"]) + 2.0
                                for f in found)]
            for e in loose[:3]:
                progress(f"끝 문구 '{e['keyword']}'가 {fmt_clock(e['t1'])}에 나왔지만 "
                         f"시작 문구 짝을 못 찾았습니다 — [시작]에 그 꼭지 첫 문구를 넣어 보세요")
        except Exception:
            pass
        # v1.4.7 — 어느 문구로 어디를 잡았는지 구간마다 남깁니다
        by_no = {int(f["no"]): f for f in found}
        for no in range(1, int(limit) + 1):
            f = by_no.get(no)
            if f:
                progress(f"구간 {no}: {fmt_clock_fine(f['start'])} ~ {fmt_clock_fine(f['end'])}"
                         f" — 시작 '{f.get('시작문구') or ''}' → 끝 '{f.get('끝문구') or ''}'")
            else:
                progress(f"구간 {no}: 시작·끝 문구 짝을 못 찾음 — 키워드를 바꿔 보세요")
        if found:
            progress(f"자막 패턴으로 {len(found)}개 구간을 찾았습니다")
        else:
            progress("자막 패턴과 맞는 시작·끝 문구 짝을 찾지 못했습니다 — 키워드를 바꿔 보세요.")
        progress(f"단계별 소요: {took or '—'} · 합계 {time.time() - t_all:.0f}초")
    # v2.1.6 — 자막 패턴으로 찾은 구간에도 시작·끝 보정 (모든 방식 공통)
    found = apply_boundary_offsets(found, S if isinstance(S, dict) else None, total=None,
                                   progress=progress)
    return found


# ================================================================ 2단계 인식 · 범위 지정 (v1.5.0)
# GPU 가 없는 PC 에서 large 모델로 13분짜리 영상을 통째로 받아쓰면 20~40분이 걸립니다.
# 그래서 **빠른 모델로 한 번 훑어 앵커(첫 멘트·끝 멘트) 후보 시각만 찾고**, 그 주변
# ±(설정값, 기본 45초)만 사용자가 고른 모델로 다시 받아씁니다. 인식하는 소리 길이가
# 13분 → 2분 남짓으로 줄어 CPU PC 에서도 몇 배 빨라집니다.
TWO_STAGE_MODELS = ("tiny", "base", "small")


def analysis_config(S=None):
    """설정.ini [가로영상] → 2단계 인식·검토 판정 값 (v1.5.0)

    돌려주는 값: {'켜기': '자동'|'켜기'|'끄기', '빠른모델': 'base', '여유': 45.0,
                '일치하한': 0.60, '최소길이': 5.0, '최대길이': 600.0,
                '낮아도올리기': False, '판정하한': 0.34,
                '리포트검증': True, '리포트최소': 80.0, '리포트최대': 300.0, '리포트정밀': True}
    """
    S = S or {}
    import article_segments as _art        # 부를 때만 (순환 불러오기 방지)

    def num(key, default, lo, hi):
        try:
            v = float(str(S.get(key)).strip().replace("%", ""))
        except (TypeError, ValueError):
            v = float(default)
        return max(float(lo), min(float(hi), v))

    raw = str(S.get("2단계인식") if "2단계인식" in S else "").strip().lower()
    if raw in ("", "없음"):
        mode = "없음"                       # 설정에 값이 없는 예전 설정.ini → 예전 방식 그대로
    elif raw.startswith("자동") or raw == "auto":
        mode = "자동"
    elif raw in ("끄기", "아니오", "아니요", "안함", "사용안함", "false", "off", "no", "0"):
        mode = "끄기"
    else:
        mode = "켜기"
    fast = str(S.get("2단계빠른모델") or "base").strip().lower()
    if fast not in TWO_STAGE_MODELS:
        fast = "base"
    return {"켜기": mode, "빠른모델": fast,
            "여유": num("2단계여유초", 45.0, 5.0, 300.0),
            "일치하한": num("검토일치하한", 60.0, 0.0, 100.0) / 100.0,
            "최소길이": num("검토최소길이", 5.0, 1.0, 120.0),
            "최대길이": num("검토최대길이", 600.0, 30.0, 3600.0),
            "낮아도올리기": bool(S.get("검토낮아도올리기")),
            "판정하한": num("후보일치하한", 34.0, 15.0, 85.0) / 100.0,
            # v1.5.1 — 첫 구간 오프닝 규칙 (조건 세 가지: 최소 시각 · 선행 문구 · 시작 인사)
            "첫구간규칙": _b(S.get("첫구간규칙"), True),
            "첫구간최소사용": _b(S.get("첫구간최소사용"), True),
            "첫구간최소시각": _art.parse_clock(S.get("첫구간최소시각"), _art.OPENING_MIN),
            "첫구간시보사용": _b(S.get("첫구간시보사용"), True),
            "첫구간시보": str(S.get("첫구간시보") or "").strip() or _art.OPENING_CUE,
            "첫구간멘트사용": _b(S.get("첫구간멘트사용"), True),
            "첫구간멘트": str(S.get("첫구간멘트") or "").strip() or _art.OPENING_GREET,
            # v1.5.4 — 2차 검증 (리포트 최소·최대 길이 · 부족 시 정밀 재인식)
            "리포트검증": _b(S.get("리포트검증사용"), True),
            "리포트최소": num("리포트최소길이", _art.REPORT_MIN_LEN, 5.0, 600.0),
            "리포트최대": max(num("리포트최소길이", _art.REPORT_MIN_LEN, 5.0, 600.0),
                             num("리포트최대길이", _art.REPORT_MAX_LEN, 30.0, 1800.0)),
            "리포트정밀": _b(S.get("리포트정밀재인식"), True),
            # v1.5.6 — 스튜디오(앵커) 화면 경계 보정
            "스튜디오보정": _b(S.get("스튜디오보정"), True),
            "스튜디오비중": num("스튜디오비중", 50.0, 30.0, 90.0) / 100.0,
            "스튜디오시작포함": _b(S.get("스튜디오시작포함"), True),
            # v1.5.7 — 아나운서 얼굴 등록·인식
            "얼굴인식": _b(S.get("얼굴인식"), True),
            "얼굴유사도": num("얼굴유사도", 36.3, 20.0, 90.0) / 100.0,
            # v2.1.0 — 얼굴 엔진 (정밀 InsightFace / 가벼움 YuNet+SFace · 빈 값이면 자동)
            "얼굴엔진": str(S.get("얼굴엔진") or DEFAULT.get("얼굴엔진") or "").strip().lower(),
            "얼굴유사도정밀": num("얼굴유사도정밀", 42.0, 20.0, 90.0) / 100.0,
            "복합보조유사도정밀": num("복합보조유사도정밀", 35.0, 15.0, 90.0) / 100.0,
            # v2.1.2 — 끝 화면 등록 (로고 등): 그 화면이 나오면 그 직전을 끝으로
            # v2.1.3 — 여유 (v2.1.8: 0.0~3.0초 · 기본 0.0초)
            "끝화면": _b(S.get("끝화면"), False),
            "끝화면유사도": num("끝화면유사도", 80.0, 50.0, 99.0) / 100.0,
            "끝화면여유": num("끝화면여유", 0.0, 0.0, 3.0),

            # v2.0.3 — 복합 판단(중복 체크)
            "복합판단": _b(S.get("복합판단"), True),
            "복합기사": _b(S.get("복합기사"), True),
            "복합얼굴": _b(S.get("복합얼굴"), True),
            "복합스튜디오": _b(S.get("복합스튜디오"), True),
            "복합끝멘트": _b(S.get("복합끝멘트"), True),
            "복합채택신호": int(num("복합채택신호", 2.0, 1.0, 4.0)),
            "복합보조유사도": num("복합보조유사도", 28.0, 15.0, 90.0) / 100.0,
            "복합끝멘트문구": str(S.get("복합끝멘트문구") or "").strip(),
            # v2.0.3 — 파란 배경 단신 판별 (직전 리포트 끝 경계·단신은 제외)
            "파랑단신": _b(S.get("파랑단신"), True),
            "파랑기준": num("파랑기준", 55.0, 30.0, 95.0) / 100.0,
            # v2.1.2 — 단신 따로 자르기 (기본 꺼짐) · 단신 최소 길이 (기본 30초)
            "단신따로자르기": _b(S.get("단신따로자르기"), False),
            "단신최소길이": num("단신최소길이", 30.0, 5.0, 600.0),
            "얼굴스캔간격": num("얼굴스캔간격", 2.0, 1.0, 5.0),
            "얼굴뒤여유": num("얼굴뒤여유", 25.0, 5.0, 60.0),
            "얼굴시작앞당김": num("얼굴시작앞당김", 0.8, 0.0, 3.0),
            # v2.1.6 — 시작·끝 보정 (음수 = 더 이른 쪽, 양수 = 더 늦은 쪽)
            "시작보정": num("시작보정", 0.2, -5.0, 5.0),
            "끝보정": num("끝보정", 0.0, -5.0, 5.0),
            # v2.0.0 — 기사 없이 얼굴만으로 리포트 찾기
            "얼굴단독": _b(S.get("얼굴단독"), False),
            "얼굴최소길이": num("얼굴최소길이", 60.0, 5.0, 600.0),
            "얼굴최대길이": max(num("얼굴최소길이", 60.0, 5.0, 600.0),
                             num("얼굴최대길이", 300.0, 30.0, 1800.0)),
            "얼굴단독늘리기": _b(S.get("얼굴단독늘리기"), True),
            # v2.0.0 — 제작 뒤 구글 드라이브 자동 복사
            "드라이브복사": _b(S.get("드라이브자동복사"), False),
            "드라이브폴더": str(S.get("드라이브폴더") or "").strip(),
            "얼굴최대리포트": int(num("얼굴최대리포트", 20.0, 1.0, 20.0))}


def two_stage_plan(S=None, engine=None):
    """2단계로 나눌지 → (켤까, 빠른 모델, 이유)

    · 설정에 값이 없으면(예전 검사·예전 설정.ini) 예전처럼 한 번에 받아씁니다.
    · GPU(CUDA·MLX)로 도는 환경은 한 번에 도는 것이 더 빠르므로 그대로 둡니다.
    · 사용자가 이미 빠른 모델(base 이하)을 골랐으면 나눌 이유가 없습니다.
    """
    cfg = analysis_config(S)
    eng = engine if engine is not None else sm.speech_engine(dict(S or {}))
    fast = cfg["빠른모델"]
    if str(eng.get("engine") or "").startswith("cohere"):
        return False, fast, "Cohere 는 빠른 모델이 없어 한 번에 받아씁니다"   # v1.5.5
    if cfg["켜기"] == "없음":
        return False, fast, "설정.ini 에 2단계인식 값이 없습니다"
    if cfg["켜기"] == "끄기":
        return False, fast, "설정.ini 2단계인식 = 끄기"
    if eng.get("engine") != "cpu":
        return False, fast, f"{eng.get('label') or 'GPU'} 로 돌아 한 번에 받아쓰는 편이 빠릅니다"
    model = str(eng.get("model") or "").strip()
    if model in TWO_STAGE_MODELS and TWO_STAGE_MODELS.index(model) <= TWO_STAGE_MODELS.index(fast):
        return False, fast, f"이미 빠른 모델({model})이라 나눌 이유가 없습니다"
    return True, fast, f"CPU 라 빠른 모델({fast})로 훑은 뒤 후보 자리만 다시 받아씁니다"


def merge_ranges(windows, total=None, gap=0.5):
    """겹치거나 붙은 구간을 하나로 — [(시작, 끝)] (v1.5.0)"""
    rows = []
    for a, b in sorted((float(a), float(b)) for a, b in windows or []):
        if total:
            a = max(0.0, min(float(total), a))
            b = max(0.0, min(float(total), b))
        if b - a < 0.2:
            continue
        if rows and a <= rows[-1][1] + float(gap):
            rows[-1] = (rows[-1][0], max(rows[-1][1], b))
        else:
            rows.append((a, b))
    return rows


def range_windows(ranges, pad=2.0, total=None):
    """사용자가 적어 둔 시작·끝 시각 → 인식할 구간 (앞뒤 pad 초 여유)"""
    out = []
    for item in ranges or []:
        try:
            a, b = float(item[0]), float(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        if b <= a:
            continue
        out.append((max(0.0, a - float(pad)), b + float(pad)))
    return merge_ranges(out, total)


def missing_bands(windows, total=None, min_band=10.0, max_frac=0.9):
    """아직 정밀 인식하지 않은 대역 — 골라 낸 창 사이의 빈 구간 (v1.5.3)

    1단계(빠른 모델)에서 어떤 기사의 후보를 못 찾았을 때, 그 기사가 있을 "남은 영상"을
    2단계 정밀 모델로 더 읽기 위해 씁니다. 영상의 max_frac(기본 90%)까지만 넣습니다.
    """
    try:
        total = float(total or 0.0)
    except (TypeError, ValueError):
        total = 0.0
    if total <= 0.0:
        return []
    rows = merge_ranges(windows or [], total)
    bands, pos = [], 0.0
    for a, b in rows:
        if float(a) - pos >= float(min_band):
            bands.append((round(pos, 2), round(float(a), 2)))
        pos = max(pos, float(b))
    if total - pos >= float(min_band):
        bands.append((round(pos, 2), round(total, 2)))
    bands.sort(key=lambda r: -(r[1] - r[0]))
    out, used = [], 0.0
    for a, b in bands:
        if used + (b - a) > total * float(max_frac):
            continue
        out.append((a, b))
        used += (b - a)
    out.sort()
    return out


def plan_windows(articles, words, pad=45.0, total=None, art_max_len=300.0, hit_ratio=None,
                 missing=True, missed_out=None):
    """1단계(빠른 모델) 결과에서 **다시 받아쓸 자리**만 골라 냅니다 (v1.5.0)

    · 기사마다 앵커(첫 멘트·끝 멘트)가 들린 시각과 후보 시각을 찾고,
    · 그 시각 앞뒤 pad 초만 남깁니다 (구간 전체를 다시 읽지 않습니다).
    · 1단계에서 아무 후보도 못 찾으면 빈 목록 — 부르는 쪽이 전체 인식으로 넘어갑니다.
    v1.5.3 — 일부 기사만 못 찾았으면, 남은 대역(missing_bands)도 함께 넣어
             2번 이후 구간이 통째로 빠지지 않게 합니다.
    """
    from article_segments import plan_article

    covers, missed = [], []
    for _no, text in articles or []:
        try:
            plan = plan_article(str(text or ""), words, max_len=art_max_len, hit_ratio=hit_ratio)
        except Exception:
            if missed_out is not None:
                missed_out.append(_no)
            continue
        points = []
        try:
            if plan.get("start") is not None:
                points.append(float(plan["start"]))
            if plan.get("end"):
                points.append(float(plan["end"]))
        except (TypeError, ValueError):
            pass
        for c in (plan.get("후보") or [])[:2]:
            try:
                points.append(float(c.get("start")))
            except (TypeError, ValueError):
                continue
        if not plan.get("찾음"):
            missed.append(_no)
            if missed_out is not None:
                missed_out.append(_no)
        for t in points:
            covers.append((t - float(pad), t + float(pad)))
    wins = merge_ranges(covers, total)
    if not wins:
        return []
    if missing and missed:
        # 기사는 1→2→3 차례대로 찾으므로, 첫 후보보다 **앞**은 다시 보지 않습니다
        bands = [b for b in missing_bands(wins, total) if float(b[0]) > 0.0]
        if bands:
            wins = merge_ranges(wins + bands, total)
    return wins


def merge_words(base, extra, windows):
    """1단계 낱말 + 2단계에서 다시 받아쓴 구간 → 시간 순 낱말 목록 (v1.5.0)

    windows 안에 있던 1단계 낱말은 (덜 정확하므로) 빼고 2단계 결과로 바꿔 넣습니다.
    """
    rows = []
    for w in base or []:
        try:
            a = float(w[0])
        except (TypeError, ValueError, IndexError):
            continue
        if any(a >= float(s) - 0.05 and a < float(e) for s, e in windows or []):
            continue
        rows.append(tuple(w))
    for w in extra or []:
        rows.append(tuple(w))
    rows.sort(key=lambda w: float(w[0]))
    return rows


def _no_engine_message(S, what):
    """음성 인식을 돌릴 수 없을 때의 안내 — 고른 엔진에 맞는 말로 (v1.5.5)"""
    import cohere_stt as stt
    if stt.is_cohere(S):
        env = stt.check_env()
        return (f"Cohere 음성 인식을 쓸 수 없어 {what}.\n{env['why']}"
                + (f"\n{env['hint']}" if env.get("hint") else "")
                + "\n화면의 [Cohere 환경 설치] 로 한 번만 설치해 주세요.")
    return ("음성 인식 라이브러리가 없어 " + what + ". [구성요소 설치]로 먼저 받아 주세요."
            + (f" (맥: {sm.mlx_import_hint()})" if sm.IS_MAC else ""))


def _transcribe_windows(ffmpeg, video, windows, tmp, sub, whole=None, progress=None,
                        should_stop=None, fast=True, tag="", step=600.0):
    """정해진 구간들만 받아쓰기 → 절대 시각 낱말 목록 (v1.5.0)

    windows : [(시작초, 끝초)] — 긴 구간은 step(600초)씩 나눠 메모리를 아낍니다.
    """
    words = []
    total_span = sum(max(0.0, float(b) - float(a)) for a, b in windows or [])
    done = 0.0
    t0 = time.time()
    for a, b in windows or []:
        pos = float(a)
        while pos < float(b) and not (should_stop and should_stop()):
            dur = min(float(step), float(b) - pos)
            if progress:
                pct = int(done / total_span * 100) if total_span > 0 else 100
                elapsed = time.time() - t0
                eta = (elapsed / done * (total_span - done)) if done > 0 and elapsed > 0 else 0.0
                progress(f"{tag}음성 인식 {pct}% ({fmt_clock(pos)} / {fmt_clock(b)})"
                         + (f" · 남은 약 {fmt_length(min(eta, 36000))}" if eta > 0 else ""))
            part = sm.transcribe(ffmpeg, video, pos, dur, tmp, dict(sub),
                                 wav=whole, fast=bool(fast))
            words += [(x + pos, y + pos, t) for x, y, t in (part or [])]
            pos += dur
            done += dur
            if should_stop and should_stop():
                break
    return words


def _transcribe_for_analysis(ffmpeg, video, S, prompt="", progress=None, should_stop=None,
                             articles=None, ranges=None, on_words=None):
    """영상 받아쓰기 — 캐시 · 2단계(CPU) · 범위 지정 인식 (v1.5.0)

    돌려주는 값: (words, engine, times, total, 캐시를 썼는지)
      · 같은 영상·모델·범위면 지난 결과(자막기록/분석_*.json)를 그대로 씁니다.
      · CPU + 기사가 있으면 2단계: 빠른 모델로 훑고 → 앵커 후보 주변만 다시 받아씀.
      · 사용자가 시각을 적어 두고 '범위 지정 인식'을 켜면 그 주변만 받아씁니다.
    """
    cfg = analysis_config(S)
    times = {"소리 추출": 0.0, "받아쓰기": 0.0, "1단계": 0.0, "2단계": 0.0}
    total = _video_seconds(ffmpeg, video) or None
    sub = {"모델": S.get("모델") or "", "언어": S.get("언어") or "ko",
           "부호제거": True, "최대글자": 24, "가속": S.get("가속") or "자동",
           "초기프롬프트": prompt or "",
           # v1.5.5 — 고른 음성 엔진과 Cohere 설정도 sm.transcribe 까지 그대로 전달
           "음성엔진": S.get("음성엔진") or "whisper",
           "음성엔진폴백": S.get("음성엔진폴백", True),
           "Cohere창초": S.get("Cohere창초") or ""}
    engine = sm.speech_engine(dict(sub))
    if progress:
        progress(f"음성 인식 엔진: {engine['label']} · {engine['model']} · {engine['beam_text']}"
                 + (f" — {engine['reason']}" if engine.get("reason") else ""))

    words = []
    scope = range_windows(ranges, pad=2.0, total=total)
    cache_path = analysis_cache_file(video, dict(sub), ranges=(scope or None))
    cached = load_analysis_cache(cache_path) if cache_path else None
    if cached:
        words = cached
        if progress:
            progress(f"이전 분석 결과를 재사용합니다(캐시) — 받아쓰기를 건너뜁니다 "
                     f"(낱말 {len(words)}개, {fmt_clock(total) if total else '길이 미상'} 영상)")
        if on_words:
            on_words(words)
        return words, engine, times, total, True
    if progress:
        progress("소리 추출 — 영상 전체에서 한 번만 뽑습니다"
                 + (f" ({fmt_clock(total)})" if total else ""))
    t0 = time.time()
    with sm.tracked_tempdir("art_") as td:
        tmp = Path(td)
        whole = tmp / "whole.wav"
        got_wav = sm.extract_audio(ffmpeg, video, whole)
        times["소리 추출"] = time.time() - t0
        if not got_wav and progress:
            progress("소리를 뽑지 못했습니다 — 원본에서 바로 받아씁니다(무음·오디오 없음일 수 있음)")
        wav_arg = whole if got_wav else None
        if scope:
            # ── 범위 지정 인식: 사용자가 적어 둔 시각 주변만
            covered = sum(b - a for a, b in scope)
            if progress:
                progress(f"범위 지정 인식 — 적어 둔 시각 주변 {len(scope)}곳"
                         f"(총 {fmt_clock(covered)})만 받아씁니다"
                         + (f" · 전체 {fmt_clock(total)}" if total else ""))
            t0 = time.time()
            words = _transcribe_windows(ffmpeg, video, scope, tmp, sub, wav_arg, progress,
                                        should_stop, fast=False)
            times["받아쓰기"] = time.time() - t0
        elif total and articles:
            use_two, fast_model, why = two_stage_plan(S, engine)
            if use_two:
                fast_sub = dict(sub)
                fast_sub["모델"] = fast_model
                if progress:
                    progress(f"2단계 인식 — 1단계는 빠른 모델({fast_model})로 전체를 훑어 "
                             f"후보 시각을 찾습니다 ({why})")
                s1_path = analysis_cache_file(video, dict(sub), stage="1", model=fast_model)
                w1 = load_analysis_cache(s1_path) if s1_path else None
                if w1:
                    if progress:
                        progress(f"1단계 결과를 재사용합니다(캐시) — 낱말 {len(w1)}개")
                else:
                    t0 = time.time()
                    w1 = _transcribe_windows(ffmpeg, video, [(0.0, float(total))], tmp, fast_sub,
                                             wav_arg, progress, should_stop, fast=True,
                                             tag="1단계 ")
                    times["1단계"] = time.time() - t0
                    if w1 and s1_path:
                        save_analysis_cache(s1_path, video, fast_sub, w1, engine)
                # v1.5.3 — 1단계가 못 찾은 기사가 있으면 남은 대역도 정밀 모델로 더 읽습니다
                misses = []
                wins = plan_windows(articles, w1 or [], pad=cfg["여유"], total=total,
                                    hit_ratio=cfg["판정하한"], missed_out=misses)
                covered = sum(b - a for a, b in wins)
                if wins and covered < float(total) * 0.9:
                    if progress:
                        progress(f"1단계에서 후보 {len(wins)}곳을 찾았습니다 — 전체 "
                                 f"{fmt_clock(total)} 중 {fmt_clock(covered)}만 다시 받아씁니다")
                        if misses:
                            progress(f"1단계에서 구간 {', '.join(str(m) for m in misses)}를 "
                                     f"찾지 못해 남은 대역도 함께 정밀 인식합니다"
                                     f" (2번 이후 구간 누락 방지)")
                    t0 = time.time()
                    w2 = _transcribe_windows(ffmpeg, video, wins, tmp, sub, wav_arg, progress,
                                             should_stop, fast=False, tag="2단계 ")
                    times["2단계"] = time.time() - t0
                    times["_재인식길이"] = covered
                    words = merge_words(w1 or [], w2, wins)
                    times["받아쓰기"] = times["1단계"] + times["2단계"]
                    if progress:
                        progress(f"2단계 인식 완료 — 전체 {fmt_clock(total)} 중 "
                                 f"{fmt_clock(covered)}만 다시 인식 "
                                 f"(1단계 {times['1단계']:.0f}초 · 2단계 {times['2단계']:.0f}초)")
                else:
                    if progress:
                        progress("2단계: 1단계에서 쓸 만한 후보를 찾지 못해 전체를 다시 "
                                 "인식합니다(기존 방식)")
                    t0 = time.time()
                    words = _transcribe_windows(ffmpeg, video, [(0.0, float(total))], tmp, sub,
                                                wav_arg, progress, should_stop, fast=True)
                    times["2단계"] = time.time() - t0
                    times["받아쓰기"] = times["2단계"]
            else:
                if progress:
                    progress(f"한 번에 받아씁니다 — {why}")
                t0 = time.time()
                words = _transcribe_windows(ffmpeg, video, [(0.0, float(total))], tmp, sub,
                                            wav_arg, progress, should_stop, fast=True)
                times["받아쓰기"] = time.time() - t0
        else:
            # 길이를 모르거나 기사가 없으면 예전처럼 통째로
            t0 = time.time()
            if total:
                words = _transcribe_windows(ffmpeg, video, [(0.0, float(total))], tmp, sub,
                                            wav_arg, progress, should_stop, fast=True)
            else:
                # 길이를 모를 때 — 소리 한 번 뽑아 둔 WAV 를 그대로 넘겨 한 번에 받아씁니다
                words = sm.transcribe(ffmpeg, video, 0, 0, tmp, dict(sub),
                                      wav=whole if got_wav else None, fast=True) or []
            times["받아쓰기"] = time.time() - t0
    if words and cache_path:
        save_analysis_cache(cache_path, video, dict(sub), words, engine)
        if progress:
            progress(f"받아쓴 내용을 저장했습니다 — 같은 영상을 다시 분석하면 바로 끝납니다 "
                     f"({Path(cache_path).name})")
    if on_words:
        on_words(words)
    return words, engine, times, total, False


def range_signature(ranges):
    """인식 범위 → 짧은 글쇠 — 캐시가 범위까지 구분하게 (v1.5.0)"""
    rows = merge_ranges(ranges or [], None, gap=0.0)
    if not rows:
        return ""
    return ";".join(f"{int(round(a))}-{int(round(b))}" for a, b in rows)


def analysis_cache_file(video, S, stage="2", model=None, ranges=None):
    """같은 영상·같은 설정·같은 범위의 받아쓰기 결과 파일 경로 (v1.4.4 → v1.5.0)

    stage="1" 은 2단계 인식의 1단계(빠른 모델로 전체 훑기) 결과 파일입니다.
    """
    try:
        p = Path(video).resolve()
        st = p.stat()
        name = (model if model is not None else (S.get("모델") or ""))
        try:
            import cohere_stt as _stt
            ear = _stt.engine_key(S)
        except Exception:
            ear = "whisper"
        name = f"{ear}:{name}"      # v1.5.5 — 엔진을 바꾸면 캐시도 따로
        key = (f"{p}|{st.st_size}|{int(st.st_mtime)}|{name}|"
               f"{S.get('가속') or '자동'}|{stage}|{range_signature(ranges)}")
    except Exception:
        return None
    import hashlib
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    try:
        sm.자막기록.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None
    prefix = "분석" if str(stage) == "2" else "분석1"
    return sm.자막기록 / f"{prefix}_{digest}.json"


def load_analysis_cache(path):
    """저장해 둔 받아쓰기 → [(시작, 끝, 글자)] (없거나 깨졌으면 None)"""
    if not path:
        return None
    try:
        import json
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = data.get("words") or []
        words = [(float(a), float(b), str(t)) for a, b, t in rows]
        return words or None
    except Exception:
        return None


def save_analysis_cache(path, video, S, words, engine=None):
    """받아쓰기 결과 저장 — 다음번 같은 영상 분석을 즉시 끝내기 위해 (v1.4.4)"""
    if not path or not words:
        return False
    try:
        import json
        engine = engine or {}
        Path(path).write_text(json.dumps(
            {"video": str(video), "model": S.get("모델") or "",
             "engine": engine.get("engine") or "cpu", "engine_label": engine.get("label") or "",
             "saved": time.time(), "words": [[round(float(a), 3), round(float(b), 3), str(t)]
                                              for a, b, t in words]},
            ensure_ascii=False), encoding="utf-8")
        _prune_analysis_cache()
        return True
    except Exception:
        return False


def _prune_analysis_cache(keep=20):
    """분석 캐시는 최근 20개만 남깁니다 (디스크가 계속 늘지 않게)

    v1.5.0 — 2단계 인식의 1단계(빠른 모델) 캐시도 함께 줄입니다(8개).
    """
    for pattern, n in (("분석_*.json", keep), ("분석1_*.json", min(8, int(keep)))):
        try:
            files = sorted(sm.자막기록.glob(pattern), key=lambda p: p.stat().st_mtime,
                           reverse=True)
            for old in files[n:]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except Exception:
            pass


def _has_audio(ffmpeg, video):
    """이 영상에 소리 줄기가 있는지 (ffmpeg -i 안내줄로 확인)"""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)],
                           capture_output=True, text=True, creationflags=sm.NOWIN, timeout=60)
        text = (r.stdout or "") + (r.stderr or "")
        return "Audio:" in text
    except Exception:
        return True                  # 확인하지 못하면 '소리 있음'으로 보고 원인을 좁힌다


def article_segments_titles(articles, limit=3):
    from article_segments import article_title
    out = []
    for _no, text in articles[:limit]:
        t = article_title(text)
        out.append(t[:18] + ("…" if len(t) > 18 else "") if t else "기사")
    return out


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


_fps_cache = {}


def _video_fps(ffmpeg, video, default=30.0):
    """영상의 실제 fps — 기사 구간 앞뒤 15프레임 여유를 초로 바꿀 때 (v1.4.9)

    ffprobe 없이 ffmpeg -i 출력의 '29.97 fps' 를 읽습니다.
    """
    key = str(video)
    if key in _fps_cache:
        return _fps_cache[key]
    fps = 0.0
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)],
                           capture_output=True, text=True, creationflags=sm.NOWIN, timeout=60)
        text = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
        if m:
            fps = float(m.group(1))
        else:
            m = re.search(r"(\d+)/(\d+)\s*(?:fps)?", text)
            if m and float(m.group(2)) > 0:
                fps = float(m.group(1)) / float(m.group(2))
    except Exception:
        fps = 0.0
    if not (1.0 <= float(fps or 0.0) <= 240.0):
        fps = float(default)
    if len(_fps_cache) > 64:
        _fps_cache.clear()
    _fps_cache[key] = fps
    return fps


def detection_slots(segments, limit=SEGMENTS):
    """찾은 구간 → 구간 1~4 에 넣을 값 [{'on','start','end'}] (MM:SS 글자)"""
    slots = []
    for i in range(limit):
        if i < len(segments):
            seg = segments[i]
            slots.append({"on": True, "start": fmt_clock_fine(seg["start"]), "end": fmt_clock_fine(seg["end"])})
        else:
            slots.append({"on": False, "start": "", "end": ""})
    return slots


def subtitle_settings(S=None):
    """16:9 자막 받아쓰기에 넘길 설정 — 음성 엔진(Whisper/Cohere) 설정을 그대로 따릅니다 (v2.1.9)

    예전에는 sub_S 에 음성엔진 키가 빠져 있어 16:9 자막이 항상 Whisper 로 인식했습니다.
    """
    S = S or {}
    return {"모델": S.get("모델") or "", "언어": S.get("언어") or "",
            "부호제거": S.get("부호제거", True), "최대글자": S.get("최대글자", 24),
            "가속": S.get("가속") or "자동", "가속도": "",
            "음성엔진": S.get("음성엔진") or "whisper",
            "음성엔진폴백": S.get("음성엔진폴백", True),
            "Cohere창초": S.get("Cohere창초") or 120.0}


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
    # v1.4.2 — 편집용 XML 은 '원본 영상의 원래 시각'으로 만들어야 다른 편집기에서 맞습니다
    orig_video, orig_start, orig_dur = video, start, dur
    compacted = False
    L = compute_layout(S, sm.probe_size(ffprobe, video) if ffprobe else None,
                       tuple(logos or ()) + (None,) * (2 - len(logos or ())))
    if progress:
        progress(f"구간 {fmt_clock_fine(start)} ~ {fmt_clock_fine(start + dur)} ({dur:.1f}초)")
    with sm.tracked_tempdir("land_") as t:
        tmp = Path(t)
        # v1.4.0 — [편집] 무음 컷을 16:9 에서도 적용 (켜져 있을 때만)
        _m0 = S
        if _m0.get("무음컷"):
            try:
                _pi = sm.et.probe_media(ffprobe, video)
                if _pi.get("has_audio"):
                    _sil = sm.et.detect_silences(ffmpeg, video, start, dur,
                                                 _m0.get("무음임계", -35), _m0.get("무음최소", 0.8))
                    _keep = sm.et.keep_ranges(_sil, 0.0, dur, _m0.get("무음여백", 0.15))
                    _kept = sm.et.ranges_duration(_keep)
                    if _keep and 0.3 < _kept < dur - 0.2 and _kept >= max(1.0, dur * 0.25):
                        if progress:
                            progress(f"무음 컷: {len(_keep)}구간 {_kept:.1f}초로 이어 붙입니다")
                        _compact = tmp / "무음컷.mp4"
                        dur = sm.et.compact_silence(
                            ffmpeg, video, _compact,
                            [(start + a, start + b) for a, b in _keep], has_audio=True)
                        video, start = _compact, 0.0
                        compacted = True
            except Exception as _e:
                sm.log(f"  ※ 무음 컷을 하지 못해 원본 그대로 만듭니다: {_e}")
        chunks = []
        if S.get("자막사용"):
            # v2.1.9 — 음성엔진(Cohere 등) 설정도 그대로 넘겨 16:9 자막이 같은 엔진을 쓰게
            sub_S = subtitle_settings(S)
            if should_stop and should_stop():
                return None
            # v2.1.7 — 여러 구간을 동시에 만들 때 음성 인식 모델은 한 번에 하나만
            with _TRANSCRIBE_LOCK:
                chunks = sm.make_chunks(sm.transcribe(ffmpeg, video, start, dur, tmp, sub_S),
                                        sub_S)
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
        # v1.4.0 — 음량 정규화(-14 LUFS)는 [편집] 설정을 쇼츠와 함께 씁니다
        audio = []
        _has_audio = True
        try:
            _has_audio = sm.et.probe_media(ffprobe, video).get("has_audio", True)
            if S.get("음량정규화") and _has_audio:
                audio = sm.et.loudnorm_args(S.get("음량LUFS", -14), S.get("음량TP", -1.0))
        except Exception:
            audio = []
        detail = ""
        for i, name in enumerate(tries):
            if progress:
                progress(f"영상 만드는 중 ({sm.encoder_label(name)})")
            # v2.1.9 — 인코딩 프로세스를 기억해 두어 창을 닫을 때 끊습니다
            r = sm.run_tracked(base + sm.encoder_args(name, {"crf": 20}) + audio + tail,
                               cwd=str(tmp), creationflags=sm.NOWIN, stderr=subprocess.PIPE)
            if r.returncode == 0:
                try:
                    if S.get("출력검증", True) and ffprobe:
                        W2, H2 = output_size(S)
                        chk = sm.et.verify_output(ffprobe, out, expect_duration=dur,
                                                  width=W2, height=H2,
                                                  need_audio=bool(_has_audio))
                        if chk["ok"]:
                            sm.log(f"  ✔ 출력 확인: {chk['size'] / 1024 / 1024:.1f}MB · "
                                   f"{(chk['info'].get('duration') or 0):.1f}초 · {W2}x{H2}")
                        else:
                            sm.log("  ⚠ 출력 확인에서 문제를 찾았습니다: "
                                   + " / ".join(chk["problems"])[:300])
                except Exception:
                    pass
                if S.get("NLE내보내기"):
                    try:
                        import nle_export as nle
                        fps = 30.0
                        try:
                            info = sm.et.probe_media(ffprobe, orig_video) if ffprobe else {}
                            fps = float(info.get("fps") or 30.0) or 30.0
                        except Exception:
                            fps = 30.0
                        W2, H2 = output_size(S)
                        res = nle.export_nle(
                            Path(out).parent / "NLE", Path(out).stem, orig_video,
                            [(orig_start, orig_start + orig_dur)],
                            None if compacted else chunks, fps=fps,
                            width=W2, height=H2,
                            title=(S.get("제목") and Path(out).stem) or "",
                            has_audio=bool(_has_audio), source_duration=total)
                        sm.log(f"  ✔ 편집용 프로젝트: NLE\\{res['xml'].name}"
                               + (f" + {res['srt'].name}" if res.get("srt") else ""))
                    except Exception as e:
                        sm.log(f"  ※ 편집용 프로젝트를 만들지 못했습니다: {e}")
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
    r = sm.run_tracked(cmd, cwd=str(tmp), creationflags=sm.NOWIN,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
        r = sm.run_tracked([ffmpeg or "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.3f}",
                            "-i", str(video), "-frames:v", "1", str(frame_path)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           creationflags=sm.NOWIN)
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
    with sm.tracked_tempdir("land_pv_") as t:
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


# ================================================================ 복합 판단 (v2.0.3)
# 사용자 요청
#   "얼굴 인식으로도, 기사 인식으로도 구간을 못 찾았다. 중복 체크(복합 판단) 옵션은 안 되나."
# 켜 둔 신호(기사·얼굴·스튜디오·끝멘트)를 **함께** 따져 점수를 합산하고, 두 개 이상이 맞으면
# 구간을 채택합니다. 신호 하나가 약해도 나머지가 받쳐 주므로 실방송에서 훨씬 덜 놓칩니다.
COMBO_SILENCE_TOL = 4.0


def combo_context(ffmpeg, video, S=None, total=None, base=None, detector=None,
                  embedder=None, refs=None, progress=None, should_stop=None,
                  face_rows=None, studio_rows=None):
    """켜 둔 신호를 미리 모읍니다 — 얼굴 한 번, 스튜디오(화면) 한 번 (v2.0.3)

    돌려주는 값: {'켠': [...], 'cfg': {...}, '얼굴rows':…, '스튜디오rows':…, '전체': 초}
    v2.2.0 — face_rows·studio_rows 를 주면 그 rows 를 그대로 씁니다(다시 훑지 않음).
    """
    import article_segments as art
    import face_anchor as fa
    import studio_detect as sd

    cfg = analysis_config(S)
    on = art.combo_signals(cfg)
    face_engine, face_thr, face_comp = face_setup(cfg, base)
    ctx = {"켠": sorted(on), "cfg": cfg, "얼굴rows": None, "스튜디오rows": None,
           "얼굴진단": "", "스튜디오진단": "", "전체": float(total or 0.0),
           "얼굴엔진": face_engine, "얼굴기준": face_thr, "얼굴보조": face_comp}
    if not ffmpeg or not ctx["전체"]:
        ctx["얼굴진단"] = ctx["스튜디오진단"] = "영상 길이를 알 수 없어 화면 신호를 건너뜁니다"
        return ctx
    if "얼굴" in on:
        if face_rows is not None:
            ctx["얼굴rows"] = face_rows
            ctx["얼굴진단"] = fa.diag_line(face_rows, face_thr, face_comp)
        else:
            use = list(refs if refs is not None else fa.reference_embeddings(base, face_engine))
            if use:
                try:
                    rows = fa.scan(ffmpeg, video, 0.0, ctx["전체"], fps=cfg["얼굴스캔간격"],
                                   base=base, detector=detector, embedder=embedder, refs=use,
                                   threshold=face_thr, progress=progress,
                                   should_stop=should_stop,
                                   companion=face_comp, engine=face_engine)
                    ctx["얼굴rows"] = rows
                    ctx["얼굴진단"] = fa.diag_line(rows, face_thr, face_comp)
                except Exception as e:
                    ctx["얼굴진단"] = f"얼굴을 확인하지 못했습니다: {e}"
            else:
                ctx["얼굴진단"] = "등록한 아나운서 얼굴이 없어 얼굴 신호를 건너뜁니다"
    if "스튜디오" in on:
        if studio_rows is not None:
            ctx["스튜디오rows"] = studio_rows
            ctx["스튜디오진단"] = sd.studio_diag(studio_rows)
            if progress and studio_rows:
                dans = sd.dan_starts(studio_rows)
                if dans:
                    progress("파란 배경 단신 화면 " + str(len(dans)) + "곳 — "
                             + " · ".join(fmt_clock(t) for t in dans[:6])
                             + " (직전 리포트를 이 앞에서 자릅니다)")
        else:
            try:
                rows = sd.scan_video(ffmpeg, video, ctx["전체"], fps=2.0,
                                     min_share=cfg["스튜디오비중"], progress=progress,
                                     should_stop=should_stop)
                ctx["스튜디오rows"] = rows
                ctx["스튜디오진단"] = sd.studio_diag(rows)
                if progress and rows:
                    dans = sd.dan_starts(rows)
                    if dans:
                        progress("파란 배경 단신 화면 " + str(len(dans)) + "곳 — "
                                 + " · ".join(fmt_clock(t) for t in dans[:6])
                                 + " (직전 리포트를 이 앞에서 자릅니다)")
            except Exception as e:
                ctx["스튜디오진단"] = f"화면을 확인하지 못했습니다: {e}"
    if progress:
        for line in (ctx["얼굴진단"], ctx["스튜디오진단"]):
            if line:
                progress("  " + line)
    return ctx


def combo_row_signals(f, ctx, ffmpeg=None, video=None, words=None, total=None):
    """구간 하나의 신호들 → {이름: combo_entry} (v2.0.3)"""
    import article_segments as art
    import face_anchor as fa
    import studio_detect as sd

    cfg = ctx.get("cfg") or analysis_config({})
    on = set(ctx.get("켠") or art.combo_signals(cfg))
    try:
        a = float(f.get("start") or 0.0)
        b = float(f.get("end") or 0.0)
    except (TypeError, ValueError):
        return {}
    sig = {}
    # ── 기사 원고 매칭
    if "기사" in on and ("시작일치" in f or "끝일치" in f or f.get("score") is not None):
        s_ratio = float(f.get("시작일치") or 0.0)
        e_ratio = float(f.get("끝일치") or 0.0)
        if not s_ratio and f.get("score") is not None:
            try:
                s_ratio = float(f.get("score") or 0.0)
            except (TypeError, ValueError):
                s_ratio = 0.0
        v = max(s_ratio, e_ratio * 0.85)
        floor = float(cfg.get("판정하한") or 0.34)
        sig["기사"] = art.combo_entry(
            v, f"시작 {s_ratio * 100:.0f}%·끝 {e_ratio * 100:.0f}% (하한 {floor * 100:.0f}%)",
            matched=bool(v >= floor))
    # ── 아나운서 얼굴
    if "얼굴" in on and ctx.get("얼굴rows") is not None:
        thr = ctx.get("얼굴기준") or cfg.get("얼굴유사도") or fa.SIM_MIN
        comp = ctx.get("얼굴보조")
        if comp is None:                        # 검사·옛 호출 — 설정의 보조 기준을 씁니다
            comp = cfg.get("복합보조유사도") or fa.SIM_MIN_COMPANION
        fs = fa.face_signal(ctx["얼굴rows"], a, b, thr, comp)
        sig["얼굴"] = art.combo_entry(fs["값"], fs["글자"], matched=fs["맞음"],
                                      present=fs["있음"])
    # ── 스튜디오(앵커) 화면
    if "스튜디오" in on and ctx.get("스튜디오rows") is not None:
        ss = sd.studio_signal(ctx["스튜디오rows"], a, b)
        text = ss["글자"]
        if sd.is_dan_at(ctx["스튜디오rows"], b, span=6.0):
            text += " · 파란 단신 앞 ✓"
            ss = dict(ss, 값=max(float(ss["값"]), 1.0), 맞음=True)
        sig["스튜디오"] = art.combo_entry(ss["값"], text, matched=ss["맞음"],
                                          present=ss["있음"])
    # ── 끝 멘트 · 무음 경계
    if "끝멘트" in on:
        pats = cfg.get("복합끝멘트문구") or ""
        if isinstance(pats, str):
            pats = [p.strip() for p in pats.replace(",", " ").split() if p.strip()]
        pats = list(pats or art.COMBO_CLOSING)
        val, phrase, when = art.closing_strength(words, b, patterns=pats) if words \
            else (0.0, "", None)
        text = (f"'{phrase}'" + (f" {fmt_clock(when)}" if when is not None else "")) \
            if phrase else "끝 멘트 없음"
        if ffmpeg and video:
            try:
                _cuts, sils = detect_boundaries(ffmpeg, video, max(0.0, b - 2.0), b + 2.0,
                                                pad=6.0, total=total)
            except Exception:
                sils = []
            if any(abs(float(s) - b) <= COMBO_SILENCE_TOL for s in sils or []):
                val = max(float(val), 0.6)
                text += " · 무음 경계 ✓"
        sig["끝멘트"] = art.combo_entry(val, text, matched=bool(val >= 0.5),
                                        present=bool(words))
    return sig


def combo_judge_row(f, ctx, ffmpeg=None, video=None, words=None, total=None):
    """구간 하나 → (신호들, 판정)"""
    import article_segments as art
    signals = combo_row_signals(f, ctx, ffmpeg=ffmpeg, video=video, words=words,
                                total=total)
    return signals, art.combo_evaluate(signals, ctx.get("cfg") or {})


def combo_candidates(ctx, cfg=None, total=None):
    """다른 신호로 만들 수 있는 후보 구간 — 기사 매칭이 놓친 자리를 메웁니다 (v2.0.3)

    · 얼굴: 등록한 얼굴이 나오는 자리 → 다음 얼굴(또는 단신)이 나오기 직전까지
    · 화면: 사람이 있는데 파란 배경이 아닌 화면 → 다음 앵커·단신 직전까지
    """
    import face_anchor as fa
    import studio_detect as sd

    cfg = cfg or analysis_config({})
    min_len = float(cfg["리포트최소"] if cfg["리포트검증"] else cfg["최소길이"])
    max_len = float(cfg["리포트최대"] if cfg["리포트검증"] else cfg["최대길이"])
    out = []
    rows = ctx.get("얼굴rows") or []
    if rows:
        runs = fa.face_clusters(rows)
        for i, r in enumerate(runs):
            a = float(r.get("시작") or 0.0)
            b = (float(runs[i + 1].get("시작") or 0.0) - fa.EPS
                 if i + 1 < len(runs) else float(total or 0.0))
            if b - a < min_len:
                continue
            if sd.is_dan_at(ctx.get("스튜디오rows") or [], a, span=4.0):
                continue                      # 파란 배경 단신은 자르지 않습니다
            out.append({"start": round(a, 2), "end": round(min(b, a + max_len), 2),
                        "from": "얼굴"})
    srows = ctx.get("스튜디오rows") or []
    if srows:
        reps, _skip = sd.anchor_reports(srows, total=total, min_len=min_len,
                                        max_len=max_len)
        for r in reps:
            out.append({"start": float(r["start"]), "end": float(r["end"]), "from": "화면"})
    out.sort(key=lambda c: float(c["start"]))
    return out


def _combo_free(rows, a, b):
    """[a, b] 가 이미 채택된 구간과 겹치지 않는지"""
    for f in rows or []:
        if not f.get("찾음"):
            continue
        try:
            s, e = float(f.get("start") or 0.0), float(f.get("end") or 0.0)
        except (TypeError, ValueError):
            continue
        if a < e - 0.5 and b > s + 0.5:
            return False
    return True


def combo_apply(found, ctx, ffmpeg=None, video=None, words=None, total=None,
                progress=None, should_stop=None, slots=None):
    """복합 판단 — 찾은 구간을 다듬고, 못 찾은 구간을 다른 신호로 채웁니다 (v2.0.3)

    돌려주는 값: (found, [진행 기록 줄])
    """
    import article_segments as art

    cfg = ctx.get("cfg") or analysis_config({})
    if not cfg.get("복합판단"):
        return found, []
    rows = list(found or [])
    if not rows:
        return found, []
    lines = []
    # 1) 찾은 구간 — 신호를 모아 판정(진단 줄을 남깁니다)
    for f in rows:
        if should_stop and should_stop():
            break
        if not f.get("찾음"):
            continue
        signals, dec = combo_judge_row(f, ctx, ffmpeg=ffmpeg, video=video, words=words,
                                       total=total)
        if not signals or not any(v.get("있음", True) for v in signals.values()):
            continue
        f["복합신호"] = {k: v.get("글자") for k, v in signals.items()}
        f["복합판정"] = {"채택": dec["채택"], "점수": dec["점수"], "맞은": dec["맞은"]}
        f["복합근거"] = art.combo_evidence(signals, dec)
        line = art.combo_diag_line(f.get("no"), signals, dec)
        lines.append(line)
        if progress:
            progress(line)
    # 2) 못 찾은 구간 — 다른 신호로 후보를 찾아 채택
    cands = combo_candidates(ctx, cfg, total=total)
    miss = sorted([f for f in rows if not f.get("찾음")],
                  key=lambda x: int(x.get("no") or 0))
    if miss and not cands:
        line = (f"  · 복합 판단: 기사로 못 찾은 구간 {len(miss)}개 — 다른 신호로 만든 후보가 "
                "없어 채우지 못했습니다")
        lines.append(line)
        if progress:
            progress(line)
    if cands and miss:
        if progress:
            progress(f"복합 판단: 기사로 못 찾은 구간 {len(miss)}개를 다른 신호로 찾아봅니다 "
                     f"(후보 {len(cands)}곳)")
        for f in miss:
            if should_stop and should_stop():
                break
            best = None
            prev_end = 0.0
            try:
                no = int(f.get("no") or 0)
                earlier = [x for x in rows if x.get("찾음") and int(x.get("no") or 0) < no]
                later = [x for x in rows if x.get("찾음") and int(x.get("no") or 0) > no]
                if earlier:
                    prev_end = max(float(x.get("end") or 0.0) for x in earlier)
                nxt = min([float(x.get("start") or 0.0) for x in later]) if later else None
            except (TypeError, ValueError):
                nxt = None
            for c in cands:
                a, b = float(c["start"]), float(c["end"])
                if a < prev_end - 0.5:
                    continue
                if nxt is not None and b > nxt + 0.5:
                    continue
                if not _combo_free(rows, a, b):
                    continue
                probe = {"no": f.get("no"), "start": a, "end": b,
                         "찾음": False, "시작일치": f.get("시작일치"),
                         "끝일치": f.get("끝일치")}
                signals, dec = combo_judge_row(probe, ctx, ffmpeg=ffmpeg, video=video,
                                               words=words, total=total)
                if not signals or not any(v.get("있음", True) for v in signals.values()):
                    continue
                if dec["채택"] and (best is None or dec["점수"] > best[0]):
                    best = (dec["점수"], a, b, c, signals, dec)
            if best is None:
                if progress:
                    progress(f"  · 구간 {f.get('no')}: 다른 신호로도 확정하지 못했습니다")
                continue
            score, a, b, c, signals, dec = best
            f["start"], f["end"] = round(a, 2), round(b, 2)
            f["길이"] = round(b - a, 2)
            f["찾음"] = True
            f["복합보충"] = True
            f["score"] = round(float(score), 3)
            f["복합신호"] = {k: v.get("글자") for k, v in signals.items()}
            f["복합판정"] = {"채택": True, "점수": dec["점수"], "맞은": dec["맞은"]}
            f["복합근거"] = art.combo_evidence(signals, dec)
            f.pop("이유", None)
            line = (f"  · 구간 {f.get('no')}: 다른 신호로 채택 — "
                    f"{fmt_clock(a)} ~ {fmt_clock(b)} ({c.get('from')} 후보) · "
                    + art.combo_evidence(signals, dec))
            lines.append(line)
            if progress:
                progress(line)
    return rows, lines


def combo_override_reviews(found, reviews):
    """복합 판단으로 채택된 구간은 자동 진행으로 되돌립니다 (v2.0.3)

    기사 일치율만 낮을 뿐 얼굴·스튜디오·끝 멘트가 서로 맞은 구간은 '검토 필요'에서 뺍니다.
    반대로 복합 판정도 미달이면 그 이유를 검토 목록에 남깁니다.
    """
    out = []
    rows = list(found or [])
    for r in reviews or []:
        no = int(r.get("no") or 0)
        f = next((x for x in rows if int(x.get("no") or 0) == no), None)
        dec = (f or {}).get("복합판정") or {}
        if f is not None and f.get("찾음") and dec.get("채택"):
            f["자동진행"] = True
            f["검토이유"] = []
            f["복합채택"] = True
            continue
        out.append(r)
    for f in rows:
        dec = f.get("복합판정") or {}
        if f.get("찾음") and dec and not dec.get("채택"):
            why = f.get("복합근거") or "복합 판단 신호 부족"
            if why not in (f.get("검토이유") or []):
                f.setdefault("검토이유", [])
                f["검토이유"] = list(f.get("검토이유") or []) + [why]
    return out


def find_studio_reports(ffmpeg, video, S, total=None, slots=None, limit=None,
                        progress=None, should_stop=None, rows=None):
    """화면(스튜디오·파란 단신)만으로 리포트 구간 찾기 — 얼굴·기사가 모두 실패했을 때 (v2.0.3)

    사람이 있는데 **파란 배경이 아닌** 화면이 리포트 시작, 앵커가 다시 나오거나
    파란 단신이 시작되는 순간 직전이 리포트 끝입니다.
    """
    import studio_detect as sd

    cfg = analysis_config(S)
    total = float(total or 0.0)
    if rows is None:
        rows = sd.scan_video(ffmpeg, video, total, fps=2.0,
                             min_share=cfg["스튜디오비중"], progress=progress,
                             should_stop=should_stop)
    if not rows:
        return [], {"이유": "화면을 훑지 못했습니다"}
    min_len = float(cfg["리포트최소"] if cfg["리포트검증"] else cfg["최소길이"])
    max_len = float(cfg["리포트최대"] if cfg["리포트검증"] else max(300.0, min_len))
    reps, skipped = sd.anchor_reports(rows, total=total, min_len=min_len, max_len=max_len,
                                      dan_separate=bool(cfg.get("단신따로자르기", False)),
                                      dan_min_len=float(cfg.get("단신최소길이") or 30.0))
    if limit:
        reps = reps[:int(limit)]
    nums = list(slots) if slots else []
    found = []
    for k, r in enumerate(reps):
        no = int(nums[k]) if k < len(nums) else (k + 1)
        found.append({"no": no, "start": float(r["start"]), "end": float(r["end"]),
                      "score": 0.6, "제목": f"리포트 {k + 1}", "찾음": True,
                      "자동진행": True, "화면단독": True,
                      "길이": float(r.get("길이") or 0.0), "검토이유": []})
    info = {"리포트": reps, "뺀구간": skipped, "전체": total}
    if progress:
        progress(sd.studio_diag(rows))
        for r in reps:
            progress(f"  · 화면으로 찾은 리포트: {fmt_clock_fine(r['start'])} ~ "
                     f"{fmt_clock_fine(r['end'])} ({r['길이']:.0f}초)")
    return found, info


# ================================================================ v2.3.0 기사 없이 자동 구간 나누기
def auto_segment_title(text, max_len=38):
    """구간 받아쓴 내용 → 짧은 제목 (첫 절 · 끝말이 '다/요' 이면 거기서 끊음)"""
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    out = []
    for w in s.split():
        out.append(w)
        joined = " ".join(out)
        if len(joined) >= max_len:
            break
        if len(joined) >= 10 and w.endswith(("다", "요", "까", "죠", ".", "?", "!")):
            break
    t = " ".join(out).strip(" .,·-")
    if len(t) > max_len:
        t = t[:max_len - 1].rstrip() + "…"
    return t


def auto_segment_summary(text, max_len=180):
    """구간 받아쓴 내용 → 한두 줄 설명 (유튜브 설명·기사 칸에 미리 넣을 글)"""
    s = " ".join(str(text or "").split())
    if not s:
        return ""
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(" ,.")
    return cut + "…"


def segment_words_text(words, a, b, margin=0.35):
    """낱말 목록에서 [a, b] 안의 말을 시간 순으로 이어 붙임"""
    out = []
    rows = []
    for w in words or []:
        try:
            rows.append((float(w[0]), float(w[1]), str(w[2]).strip()))
        except (TypeError, ValueError, IndexError):
            continue
    rows.sort(key=lambda x: x[0])
    for ws, we, t in rows:
        if we < float(a) - margin or ws > float(b) + margin:
            continue
        if t:
            out.append(t)
    return " ".join(out)


def speech_segments(words, total, min_len=60.0, max_len=300.0, gap_sec=3.0):
    """발화만으로 구간 나누기 (v2.3.0 기사 없이 자동 구간의 마지막 보루)

    · '…기자입니다' 같은 마무리 말이나 3초 이상의 긴 침묵 뒤를 자르는 자리로 봅니다.
    · min_len 보다 짧으면 합치고, max_len 보다 길면 말이 끊긴 자리에서 나눕니다.
    돌려주는 값: [{'start','end'}] — 없으면 빈 목록
    """
    rows = []
    for w in words or []:
        try:
            ws, we, t = float(w[0]), float(w[1]), str(w[2]).strip()
        except (TypeError, ValueError, IndexError):
            continue
        if t:
            rows.append((ws, we, t))
    rows.sort(key=lambda x: x[0])
    try:
        total = float(total or 0.0)
    except (TypeError, ValueError):
        total = 0.0
    if not rows or total <= 1.0:
        return []
    cuts = []
    for i, (a, b, t) in enumerate(rows):
        nxt = rows[i + 1][0] if i + 1 < len(rows) else total
        gap = nxt - b
        closing = t.endswith(("기자입니다", "기자 입니다", "뉴스", "리포트"))
        if closing or gap >= float(gap_sec):
            c = round((b + min(nxt, total)) / 2.0, 2)
            if 1.0 < c < total - 1.0:
                cuts.append(c)
    segs, start = [], 0.0
    for c in sorted(set(cuts)):
        if c <= start:
            continue
        if c - start >= float(min_len):
            segs.append([start, c])
            start = c
    if total - start >= 1.0:
        if segs and (total - start) < float(min_len):
            segs[-1][1] = total
        elif total - start >= float(min_len):
            segs.append([start, total])
    out = []
    for a, b in segs:
        if max_len and (b - a) > float(max_len):
            cur = a
            while (b - cur) > float(max_len):
                target = cur + float(max_len)
                cand = [w[1] for w in rows
                        if cur + float(min_len) * 0.7 <= w[1] <= target + 5.0]
                cut = max(cand) if cand else target
                if cut <= cur + 1.0:
                    cut = target
                out.append({"start": round(cur, 2), "end": round(min(cut, b), 2)})
                cur = cut
            out.append({"start": round(cur, 2), "end": round(b, 2)})
        else:
            out.append({"start": round(a, 2), "end": round(b, 2)})
    return [r for r in out if r["end"] - r["start"] >= 1.0]


def find_auto_segments(ffmpeg, ffprobe, video, S, prewords=None, precomputed_rows=None,
                       slots=None, limit=None, progress=None, should_stop=None,
                       base=None, total=None, refine=None):
    """기사 없이 — 화면(스튜디오·앵커·파란 단신) + 음성 받아쓰기로 기사별 구간을 나눕니다 (v2.3.0)

    사용자 요청: “기사 넣기가 번거로워 서버 연결도 해야 하고 해서”
      · 기사 원고·뉴스데스크 서버 없이도, 녹화 중 받아쓴 말과 화면 분석만으로
        리포트(기사) 구간을 나누고, 각 구간의 **제목·설명을 받아쓴 내용으로** 채웁니다.
      · `prewords`(녹화 중 받아쓴 낱말) · `precomputed_rows`(녹화 중 미리 훑은
        {'얼굴rows','스튜디오rows'}) 를 주면 음성·화면을 다시 읽지 않아 녹화 종료 직후 바로 끝납니다.
      · 못 준 경우 이 함수가 직접 받아쓰고(fa.scan·sd.scan_video) 구간을 나눕니다.
    돌려주는 값: (found, info) — 모양은 find_face_reports 와 같고 '기사'·'설명'이 더해집니다.
    """
    import studio_detect as sd
    import face_anchor as fa

    cfg = analysis_config(S)
    pre = dict(precomputed_rows or {})
    pre_face = pre.get("얼굴rows", pre.get("face_rows"))
    pre_studio = pre.get("스튜디오rows", pre.get("studio_rows"))
    try:
        total = float(total or 0.0)
    except (TypeError, ValueError):
        total = 0.0
    if total <= 0 and ffprobe:
        try:
            total = float(duration_of(ffprobe, video) or 0.0)
        except Exception:
            total = 0.0
    if total <= 0:
        try:
            total = float(_video_seconds(ffmpeg, video) or 0.0)
        except Exception:
            total = 0.0
    t_all = time.time()
    # 1) 받아쓰기 — 녹화 중 미리 받아쓴 낱말이 있으면 그대로 (남은 끝부분만 마저)
    words, engine, cached = [], None, False
    if prewords:
        try:
            words, engine, _times, total2, cached = _transcribe_with_prewords(
                ffmpeg, video, S, prewords, prompt="", progress=progress,
                should_stop=should_stop)
            total = total or float(total2 or 0.0)
        except Exception as e:
            if progress:
                progress(f"  · 미리 받아쓴 낱말을 그대로 씁니다 (마무리 실패: {e})")
            for w in prewords or []:
                try:
                    words.append((float(w[0]), float(w[1]), str(w[2])))
                except (TypeError, ValueError, IndexError):
                    continue
            words.sort(key=lambda x: x[0])
    elif sm.speech_available(S) and not (should_stop and should_stop()):
        try:
            words, engine, _times, total2, cached = _transcribe_for_analysis(
                ffmpeg, video, S, prompt="", progress=progress,
                should_stop=should_stop)
            total = total or float(total2 or 0.0)
        except Exception as e:
            if progress:
                progress(f"  · 음성 받아쓰기를 건너뜁니다: {e}")
            words = []
    if progress:
        progress(f"기사 없이 자동 구간 나눔 — 받아쓴 낱말 {len(words)}개 · 영상 "
                 f"{fmt_clock(total) if total else '길이 미상'}")
    if should_stop and should_stop():
        return [], {}
    # 2) 화면 rows — 미리 훑어 둔 것이 있으면 다시 훑지 않음
    studio_rows = pre_studio
    if studio_rows is None and total > 0 and not (should_stop and should_stop()):
        try:
            studio_rows = sd.scan_video(ffmpeg, video, total, fps=2.0,
                                        min_share=cfg["스튜디오비중"], progress=progress,
                                        should_stop=should_stop)
        except Exception as e:
            studio_rows = None
            if progress:
                progress(f"  · 화면 분석을 건너뜁니다: {e}")
    # 3) 아나운서 얼굴 rows — 등록 얼굴·엔진이 있을 때만
    face_rows = pre_face
    face_engine, face_thr, face_comp = face_setup(cfg, base)
    reports, skipped, note, how = [], [], "", ""
    try:
        st = fa.engine_state(base)
    except Exception:
        st = {"준비": False}
    refs = fa.reference_embeddings(base, face_engine)
    t0 = cfg["첫구간최소시각"] if cfg["첫구간최소사용"] else 0.0
    if (face_rows is not None or (st.get("준비") and refs)) and total > 0 \
            and not (should_stop and should_stop()):
        if face_rows is None:
            try:
                face_rows = fa.scan(ffmpeg, video, t0, total, fps=cfg["얼굴스캔간격"],
                                    base=base, refs=refs, threshold=face_thr,
                                    companion=(face_comp if cfg["복합판단"] else None),
                                    progress=progress, should_stop=should_stop,
                                    engine=face_engine)
            except Exception as e:
                face_rows = None
                if progress:
                    progress(f"  · 얼굴 분석을 건너뜁니다: {e}")
        if face_rows and refs:
            use_refine = bool(refine) if refine is not None else (pre_face is None)
            try:
                rpts, sk, nt = fa.face_only_find(
                    ffmpeg, video, total=total, t0=t0, min_len=cfg["얼굴최소길이"],
                    max_len=cfg["얼굴최대길이"], fps=cfg["얼굴스캔간격"], base=base,
                    refs=refs, threshold=face_thr,
                    limit=int(limit or cfg["얼굴최대리포트"]), refine=use_refine,
                    progress=progress, should_stop=should_stop,
                    companion=(face_comp if cfg["복합판단"] else None),
                    classify=cfg["파랑단신"], blue_min=cfg["파랑기준"],
                    min_share=cfg["스튜디오비중"], engine=face_engine,
                    end_check=bool(cfg.get("끝화면", True)),
                    end_threshold=float(cfg.get("끝화면유사도") or 0.80),
                    end_margin=float(cfg.get("끝화면여유") or 0.0),
                    dan_separate=bool(cfg.get("단신따로자르기", False)),
                    dan_min_len=float(cfg.get("단신최소길이") or 30.0),
                    lead=cfg.get("얼굴시작앞당김"), windows=None,
                    rows=face_rows, studio_rows=studio_rows)
                if rpts:
                    reports, skipped, how = list(rpts), list(sk or []), "얼굴"
                else:
                    note = nt
            except Exception as e:
                note = str(e)
                if progress:
                    progress(f"  · 얼굴로 구간을 나누지 못했습니다: {e}")
    # 4) 얼굴로 못 찾았으면 화면(스튜디오·파란 단신)만으로
    if not reports and studio_rows and total > 0 and not (should_stop and should_stop()):
        try:
            reps, sk = sd.anchor_reports(
                studio_rows, total=total, min_len=float(cfg["얼굴최소길이"]),
                max_len=float(cfg["얼굴최대길이"]),
                dan_separate=bool(cfg.get("단신따로자르기", False)),
                dan_min_len=float(cfg.get("단신최소길이") or 30.0))
            if limit:
                reps = reps[:int(limit)]
            if reps:
                reports, skipped, how = list(reps), list(sk or []), "화면"
                if progress:
                    progress(sd.studio_diag(studio_rows))
        except Exception as e:
            if progress:
                progress(f"  · 화면으로 구간을 나누지 못했습니다: {e}")
    # 5) 화면도 안 되면 발화만으로
    if not reports and words and total > 0 and not (should_stop and should_stop()):
        reps = speech_segments(words, total, min_len=float(cfg["얼굴최소길이"]),
                               max_len=float(cfg["얼굴최대길이"]))
        if limit:
            reps = reps[:int(limit)]
        if reps:
            reports, how = reps, "음성"
            if progress:
                progress("화면 경계를 찾지 못해 받아쓴 말의 마무리·침묵으로 구간을 나눕니다")
    if not reports:
        raise RuntimeError(note or "화면·음성에서 기사 구간을 찾지 못했습니다 — "
                                   "최소 길이를 낮추거나 얼굴 사진을 등록해 보세요.")
    # 6) 구간마다 받아쓴 내용으로 제목·설명을 채웁니다
    nums = list(slots) if slots else []
    found = []
    for k, r in enumerate(reports):
        no = int(nums[k]) if k < len(nums) else (k + 1)
        a = round(float(r.get("start") or 0.0), 2)
        b = round(float(r.get("end") or 0.0), 2)
        text = segment_words_text(words, a, b)
        title = auto_segment_title(text) or f"리포트 {k + 1}"
        desc = auto_segment_summary(text)
        art_text = (title + "\n" + desc).strip() if desc else title
        found.append({"no": no, "start": a, "end": b, "score": 1.0, "제목": title,
                      "찾음": True, "자동진행": True, "자동구간": True, "방식": how,
                      "얼굴단독": how == "얼굴", "화면단독": how == "화면",
                      "길이": round(max(0.0, b - a), 2), "설명": desc, "기사": art_text,
                      "검토이유": [], "근거": text[:120]})
    found = apply_boundary_offsets(found, cfg, total=total, progress=progress)
    info = {"리포트": reports, "뺀구간": skipped, "전체": float(total), "방식": how,
            "단어수": len(words), "캐시": bool(cached), "찾은수": len(found),
            "시작": float(t0 or 0.0), "걸린시간": round(time.time() - t_all, 2)}
    # v2.3.1 — 화면·얼굴·발화를 함께 따져 경계 신뢰도와 경계 근거를 붙이고,
    #          저신뢰·분석 실패·단신·예고·인터뷰 구간은 자동 진행 대신 검토 대상으로 보냅니다
    try:
        import auto_validate as av
        found, info = av.validate_auto_segments(
            found, info, words=words, face_rows=face_rows, studio_rows=studio_rows,
            total=total, cfg=cfg, face_thr=face_thr, face_comp=face_comp, progress=progress)
    except Exception as e:
        if progress:
            progress(f"  · 자동 구간 검증을 건너뜁니다: {e}")
    if progress:
        progress(f"기사 없이 자동으로 찾은 구간 {len(found)}개 ({how}) — "
                 + " · ".join(f"{f['no']}: {fmt_clock_fine(f['start'])}~{fmt_clock_fine(f['end'])}"
                              f" '{f['제목'][:18]}'" for f in found[:6])
                 + (" …" if len(found) > 6 else ""))
        n_review = int(info.get("검토수") or 0)
        if n_review:
            progress(f"  · 검토 필요 {n_review}개 — 자동 업로드에서 빼고 확인 목록으로 넘깁니다")
    return found, info
