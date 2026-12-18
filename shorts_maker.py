# -*- coding: utf-8 -*-
"""
쇼츠 자동 제작기 (v2)
- '입력' 폴더에 동영상과 같은 이름의 .txt(시간 지정)를 넣으면
  지정한 구간을 9:16 세로 쇼츠(1080x1920)로 만들어 '완성' 폴더에 저장합니다.
- 잘라낸 구간의 음성을 인식해 말자막을 화면에 입힙니다.
- 모든 설정은 '설정.ini'에서 바꿉니다. (처음 실행 때 자동 생성, 저장하면 다음 영상부터 바로 적용)

v2에서 더해진 것
- GPU 가속: 음성 인식은 CUDA(가능하면 float16), 영상 인코딩은 h264_nvenc 를 쓰고,
  쓸 수 없으면 조용히 CPU(libx264)로 넘어갑니다.  [설정.ini] [성능]
- 프리셋: '프리셋' 폴더의 .json 을 저장·불러오기·삭제.  기본 3종 포함
- 미리보기: 영상이 없어도 샘플 화면 위에 제목·자막·배경 배치를 그려 줍니다.
- 유튜브 자동 업로드: 만든 쇼츠를 그대로 유튜브에 올립니다(youtube_uploader.py).
  제목은 '제작 목록'의 제목(없으면 파일 이름), 설명·태그·공개 설정은 [유튜브] 절과 창의 칸으로.
  설정.ini [유튜브] 자동업로드 = True 면 '입력' 폴더 감시 모드에서도 올립니다.

시간 파일 예시 (영상.mp4 옆에 영상.txt):
    30:20-30:50 소치동 개올림픽   -> 30분 20초 ~ 30분 50초, 제목
    3분10초~3분40초 반도체        -> 한글 표기도 가능
    1:05:00-1:06:00             -> 시:분:초
    12:00                       -> 12분부터 기본 길이(60초)
    # 으로 시작하는 줄은 무시
  한 줄 = 쇼츠 1개.
"""

import configparser
import importlib
import json
import math
import re
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# ---------------------------------------------------------------- 폴더
# .exe/.app(PyInstaller)로 묶었을 때는 __file__ 이 임시 폴더를 가리키므로 따로 계산합니다.
#   RES  = 꾸러미 안 — 글꼴·배경·안내문처럼 '읽기만 하는' 것 (고칠 수 없음)
#   BASE = 프로그램이 '쓰는' 폴더 — 설정.ini · 프리셋 · 완성 영상
#          · 윈도우 exe : exe 옆 폴더 (지금까지와 같음)
#          · 맥 .app    : ~/Documents/Shortmaker  ← /Applications 안의 .app 은
#            읽기 전용(코드 서명 대상)이라 그 안에 쓰면 다음 실행 때 사라지거나 서명이 깨집니다.
FROZEN = bool(getattr(sys, "frozen", False))
SOURCE_DIR = Path(__file__).resolve().parent
APP_VERSION = "2.3.0"           # 창 제목·업데이트 확인이 함께 쓰는 버전

# v1.4.0 — 영상 손질 도구(무음 컷·음량 정규화·출력 검증)와
#          편집 프로그램용 XML 내보내기를 한 파일씩 따로 두고 여기서 불러 씁니다.
import edit_tools as et         # noqa: E402
import nle_export as nle        # noqa: E402

# v1.5.1 — 맥에서 https 인증서 오류(CERTIFICATE_VERIFY_FAILED)가 나지 않게
#   certifi 의 CA 를 찾아 SSL_CERT_FILE·REQUESTS_CA_BUNDLE 로도 알려 줍니다
#   (업데이트 확인·모델 내려받기(huggingface_hub)·유튜브 받기가 같은 인증서를 씁니다)
try:
    import net_ssl as _net_ssl
    _net_ssl.install_env()
except Exception:
    pass

# v1.5.5 — 선택형 음성 엔진: Whisper(기본) + Cohere Transcribe 2.0 / 2.0 Nano
#   Cohere 는 torch·transformers(main) 를 쓰므로 프로그램 안에 묶지 않고, 필요할 때
#   사용자가 따로 설치한 Python(워커)으로 돌립니다 → cohere_stt.py 참고
import cohere_stt as stt       # noqa: E402


def _bundle_dir():
    """묶인 앱 안의 읽기 전용 자원 폴더 (PyInstaller: Contents/Frameworks)"""
    meipass = getattr(sys, "_MEIPASS", "")
    return Path(meipass) if meipass else SOURCE_DIR


def _data_dir():
    """프로그램이 쓰는 파일을 둘 폴더 (쓸 수 있는지 확인하고 고름)"""
    if not FROZEN:
        return SOURCE_DIR
    if sys.platform == "darwin":
        home = Path.home()
        for cand in (home / "Documents" / "Shortmaker",
                     home / "Library" / "Application Support" / "Shortmaker"):
            try:
                cand.mkdir(parents=True, exist_ok=True)
                probe = cand / ".쓰기확인"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink()
                return cand
            except Exception:
                continue
        return home / "Documents" / "Shortmaker"
    return Path(sys.executable).resolve().parent


BASE = _data_dir()      # 쓰는 폴더 (설정·프리셋·완성)
RES = _bundle_dir()     # 꾸러미 안 (읽기 전용 자원)
입력 = BASE / "입력"
완성 = BASE / "완성"
처리완료 = BASE / "처리완료"
배경폴더 = BASE / "배경"
글꼴폴더 = BASE / "글꼴"
프리셋폴더 = BASE / "프리셋"
설정파일 = BASE / "설정.ini"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wmv", ".flv", ".ts"}
가로, 세로 = 1080, 1920
DUMMY_SIZE = (1920, 1080)          # 영상을 고르지 않았을 때 미리보기에 쓰는 샘플 화면 크기

DEFAULT_INI = r"""; 쇼츠 자동 제작기 설정 (v2)
; 저장하면 다음 영상부터 바로 적용됩니다. (프로그램 재시작 필요 없음)

[기본]
; 시간 파일에 시작 시간만 적었을 때의 길이(초)
기본길이_초 = 60
; 화질: 낮을수록 고화질·큰 용량 (18~23 권장)
화질_CRF = 20

[성능]
; 가속: 자동 = NVIDIA GPU(CUDA)가 있으면 GPU, 없으면 CPU / gpu = GPU 먼저 / cpu = 항상 CPU
가속 = 자동
; 영상 인코딩: 자동 = h264_nvenc(GPU)가 되면 사용, 안 되면 libx264 / cpu = 항상 libx264
영상인코더 = 자동
; GPU 음성 인식 정밀도: float16(기본, 빠름) / int8_float16(메모리 절약)
GPU정밀도 = float16

[배경]
; 상단 이미지: 화면 맨 위 빈 자리에 들어갑니다. 예) 로고
; 하단 이미지: 화면 맨 아래 빈 자리에 들어갑니다. 예) 방송 시간, 프로그램 이미지
;   하단 로고는 두 개까지 넣을 수 있습니다 (하단이미지 · 하단이미지2).
;   둘 다 넣으면 빈 자리를 좌우로 나눠 나란히 놓고, 크기·위치로 원하는 곳에 옮길 수 있습니다.
; 이미지 크기·비율은 상관없습니다 — 영상 위·아래 빈 자리(보통 각 1080x656)에
; 비율을 지켜 가운데로 자동으로 맞춰 넣고, 영상을 가리지 않습니다.
; 비워 두면 '배경' 폴더의 상단.png / 하단.png / 하단2.png 를 찾아 씁니다. (없으면 안 넣음)
; 투명 PNG 를 쓰면 투명한 부분에 배경색이 보입니다.
상단이미지 =
하단이미지 =
하단이미지2 =
; 크기(%): 자동으로 맞춘 크기를 기준으로 100 = 그대로 / 150 = 1.5배 / 50 = 절반 (10~300)
; 가로·세로 이동(px): 자동 자리에서 옮길 거리 (- = 왼쪽·위, + = 오른쪽·아래)
상단이미지_크기_퍼센트 = 100
상단이미지_가로_px = 0
상단이미지_세로_px = 0
하단이미지_크기_퍼센트 = 100
하단이미지_가로_px = 0
하단이미지_세로_px = 0
하단이미지2_크기_퍼센트 = 100
하단이미지2_가로_px = 0
하단이미지2_세로_px = 0
; 이미지맞춤: 자동 = 빈 자리에 맞춰 알맞게 키우거나 줄임 (권장)
;             원래크기 = 키우지 않고 원본 크기대로 (빈 자리보다 클 때만 줄임)
이미지맞춤 = 자동
; 이미지 둘레 여백 (빈 자리 높이 기준 %)
이미지여백_퍼센트 = 3
배경색 = 000000
; black = 배경색으로 채우기 / blur = 영상을 흐리게 깔기 / crop = 가운데만 잘라 꽉 채우기(이미지 안 씀)
; image = 배경 사진을 1080x1920 에 비율 그대로 꽉 채워(cover) 깔고 그 위에 영상·로고·제목·자막을 올림
화면모드 = black
; 배경 사진 (화면모드 = image 일 때 깔립니다) — PNG/JPG/JPEG/WEBP/BMP
;   화면 비율과 사진 비율이 달라도 늘어나지 않습니다 — 꽉 차게 키운 뒤 넘치는 부분을 가운데 기준으로 잘라 냅니다.
;   비워 두면 '배경' 폴더의 배경.png / 배경.jpg / 배경.jpeg / 배경.webp / 배경.bmp 를 찾아 씁니다.
배경이미지 =
; 영상 위치: 0 = 정가운데, 음수 = 위로, 양수 = 아래로 (픽셀)
영상_세로이동 = 0
; 원본 영상의 위/아래를 잘라냄(%) — 원본에 박힌 뉴스 자막 띠 등을 없앨 때
위자르기_퍼센트 = 0
아래자르기_퍼센트 = 0
; 원본 확대(줌): 100 = 원본 그대로 / 150 = 1.5배 확대 / 200 = 2배 / 300 = 3배 (최대 300)
;   확대해도 상·하단 이미지(로고) 자리는 그대로 두고 영상 안쪽만 당겨 보여 줍니다.
원본확대_퍼센트 = 100
; 확대했을 때 어느 부분을 보여 줄지: -100 = 왼쪽 끝 / 0 = 가운데 / +100 = 오른쪽 끝
가로이동_퍼센트 = 0
; 세로도 같은 방식: -100 = 위쪽 끝 / 0 = 가운데 / +100 = 아래쪽 끝 (가로와 함께 쓰면 원하는 곳을 정확히 줌인)
원본_세로이동_퍼센트 = 0

[제목]
; 시간 파일에서 시간 뒤에 적은 글을 화면 위쪽에 큰 제목으로 넣습니다.
;   예) 30:20-30:50 소치동 개올림픽
;   두 줄로 쓰려면 | 로 나눔:  30:20-30:50 소치동|개올림픽
사용 = 예
; 글꼴 파일 (프로그램 폴더 기준 경로도 됨). 글꼴이름을 비우면 파일에서 자동으로 읽음
글꼴파일 = 글꼴\BMJUA_ttf.ttf
글꼴이름 =
; 글자크기: 자동 = 제목 길이에 맞춰 화면 가로의 '가로비율'% 를 차지 / 숫자 = 고정 크기
글자크기 = 자동
가로비율 = 75
최대크기 = 170
글자색 = 2BFF2B
테두리색 = 000000
테두리두께 = 0
; 제목 세로 위치: 자동 = 상단 이미지와 영상 사이 가운데 / 숫자 = 화면 위에서부터 픽셀
위치_Y = 자동

[자막]
; 말자막 넣기: 예 / 아니오
사용 = 예
; ── v1.5.5 음성 엔진 — whisper(기본) / cohere / cohere-nano
;   whisper = 지금까지의 faster-whisper(윈도우·리눅스) · MLX(애플 실리콘 맥). 기본값.
;   cohere  = Cohere Transcribe 2.0 (2B · 고정밀 · GPU VRAM 약 4~5GB 권장)
;   cohere-nano = Cohere Transcribe 2.0 Nano (450M · 경량 · 저사양 GPU/CPU)
;   Cohere 는 torch 가 필요해 프로그램에 묶지 않았습니다. 화면의 [환경 설치] 또는
;   `python bootstrap.py --cohere-env` 로 ~/.shortmaker_cohere_venv 에 한 번 설치합니다.
;   Cohere 는 기사 힌트 프롬프트(initial_prompt)와 beam 조절을 지원하지 않습니다.
음성엔진 = whisper
; Cohere 가 실패했을 때 Whisper 로 이어서 인식: 예 / 아니오 (아니오 = 자막 없이 계속)
음성엔진폴백 = 예
; Cohere 에 한 번에 넣는 소리 길이(초, 30~600) — 긴 영상에서 메모리를 아낍니다
Cohere창초 = 120
; 음성 인식 모델: 자동(권장 — 이 PC 에 맞춰 고름) / small / medium / large-v3-turbo / large-v3
;   자동 = NVIDIA GPU · Apple Silicon 맥이면 large-v3-turbo, GPU 가 없는 PC 면 small(빠름)
;   직접 적으면 그대로 씁니다 — CPU 뿐인 PC 에서 large-v3-turbo 는 매우 느립니다.
; 처음 쓸 때 모델을 내려받습니다(수백 MB~1.5GB).
모델 = 자동
; 언어: ko = 한국어, en = 영어, 비우면 자동 감지
언어 = ko
; 글꼴: 글꼴 파일 경로와 글꼴 이름을 함께 적어 주세요.
글꼴파일 = C:\Windows\Fonts\malgunbd.ttf
글꼴이름 = Malgun Gothic
글자크기 = 56
; 한 번에 보여줄 최대 글자 수 (넘으면 다음 자막으로 넘어감)
최대글자 = 18
; 자막 세로 위치: 자동 = 영상 바로 아래 / 숫자 = 화면 위에서부터 픽셀(글자 가운데)
위치_Y = 자동
; 스타일: 박스 = 글자 길이에 맞춘 흰 박스 안에 검은 글씨 (기본)
;         바 = 화면 폭 전체 흰 바 / 테두리 = 박스 없이 글자에 테두리
스타일 = 박스
; 바 높이 (픽셀)
바높이 = 110
; 영상과 자막 바 사이 간격 (픽셀, 위치_Y 가 자동일 때)
영상과_간격 = 30
; 반응형 자막: 지금 말하는 단어를 강조색으로 + 새 줄이 '톡' 나타나는 효과 (예 / 아니오)
반응형 = 예
; 강조색 (비우면 자동: 바·박스 = 빨강 E8251F, 테두리 = 노랑 FFE400)
강조색 =
; 색상 (RGB 16진수)
;   바·박스: 글자색 = 글씨, 박스색 = 바/박스 바탕
;   테두리: 글자색 = 글씨, 테두리색 = 글자 테두리
글자색 = 000000
박스색 = FFFFFF
테두리색 = 000000
; 박스 스타일: 글자와 박스 테두리 사이 여백(픽셀) / 테두리 스타일: 글자 테두리 두께
테두리두께 = 12
; 문장 끝 마침표·쉼표 지우기: 예 / 아니오
문장부호_제거 = 예
; 인식된 자막을 .srt 파일로도 저장: 예 / 아니오  ('완성\자막파일' 폴더에 저장 — 재생기가 자동으로 겹쳐 띄우지 않도록)
자막파일_저장 = 예

[가로영상]
; ── 가로 영상 편집(16:9) 탭에서 쓰는 값입니다. 쇼츠(9:16) 설정과 따로 기억됩니다.
; 출력 크기: 1920x1080 / 1280x720 / 원본 (원본 비율·해상도를 그대로)
출력크기 = 1920x1080
; 구간 자르기 — 구간 1~4. 시간은 20:10(분:초)·1:05:10(시:분:초)·1200(초) 모두 됩니다.
구간1사용 = True
구간1시작 =
구간1끝 =
구간2사용 = False
구간2시작 =
구간2끝 =
구간3사용 = False
구간3시작 =
구간3끝 =
구간4사용 = False
구간4시작 =
구간4끝 =
자동감지최소 = 60
자동감지파랑 = 0.35
; 자동 찾기 결과를 "기자입니다" 멘트로 다시 다듬기: 예 / 아니오 (예 = 음성 인식 모델 필요)
;   리포트가 끝나는 "○○○ 기자입니다" 시점에 구간 끝을 맞추고, 4분처럼 붙은 구간을 나눕니다.
자동감지멘트 = 예
; ── v1.5.0 음성 인식 2단계(CPU PC 속도) · 자동 업로드 신뢰도
; 2단계인식: 자동 = CPU PC 에서만 2단계 (빠른 모델로 한 번 훑고 앵커 후보 주변만 다시 인식)
;             켜기 = 언제나 2단계 / 끄기 = 예전처럼 한 번에
;   GPU(CUDA·Apple GPU)로 도는 PC 는 나누면 오히려 느려서 늘 한 번에 받아씁니다.
2단계인식 = 자동
; 1단계에 쓸 빠른 모델: tiny / base / small  (처음 한 번만 내려받습니다 · 약 75~480MB)
2단계빠른모델 = base
; 2단계에서 다시 받아쓸 때 앵커(첫 멘트·끝 멘트) 시각 앞뒤 여유(초, 5~300)
2단계여유초 = 45
; 자동 업로드 신뢰도 — 시작·끝 앵커 일치율이 이 값(%)보다 낮으면 자르기만 하고 '검토 필요'로 미룹니다
검토일치하한 = 60
; 정상 구간 길이 범위(초) — 이 밖이면 검토 필요
검토최소길이 = 5
검토최대길이 = 600
; 신뢰도가 낮아도 그냥 올리기: 예 / 아니오(기본 — 검토 필요 목록에 남깁니다)
검토낮아도올리기 = 아니오
; 구간을 못 찾았을 때 '후보'로 인정할 최소 일치율(%) — 화면의 [일치율 하한] 기본값 (15~85)
후보일치하한 = 34
; ── v1.5.1 첫 구간 오프닝 규칙 (조건 세 가지 — 켜 둔 조건을 모두 지켜 첫 구간을 자릅니다)
; 첫 구간이 인사말 중간이나 5초쯤 늦게 시작할 때 켭니다.
첫구간규칙 = 예
; ① 최소 시작 시각 이후부터 찾기 (앞의 광고·예고 오인 방지) — 예 / 아니오
첫구간최소사용 = 예
;    예) 1:05 = 65초 이후. 0:50 처럼 적거나 65(초)로 적어도 됩니다.
첫구간최소시각 = 1:05
; ② 선행 문구(시보) 직후부터 — 예 / 아니오
첫구간시보사용 = 예
;    '현재시간을 알려드립니다'처럼 조금 다르게 읽어도 같은 문구로 봅니다.
첫구간시보 = 현재시각을 알려드립니다
; ③ 시작 인사 지점부터 — 예 / 아니오
첫구간멘트사용 = 예
;    인사를 못 알아들으면 선행 문구가 끝난 직후 첫 발화부터 자릅니다.
첫구간멘트 = 여러분 안녕하십니까
; ── v1.5.4 2차 검증 — 1차 구간 찾기 뒤에 시작점·끝지점을 리포트 길이 기준으로 다시 따집니다
; 2차 검증 켜기/끄기 — 예 / 아니오 (화면의 [2차 검증])
리포트검증사용 = 예
; 리포트 최소 길이(초) — 이보다 짧으면 끝 문장을 뒤에서 다시 찾습니다. 단신 등은 30으로 낮추세요.
리포트최소길이 = 80
; 리포트 최대 길이(초) — 이보다 길면 두 기사가 붙은 것으로 보고 끝을 다시 찾습니다.
리포트최대길이 = 300
; 2차 검증 뒤에도 부족하면 그 구간 주변만 정밀 모델로 다시 받아쓰기 — 예 / 아니오
리포트정밀재인식 = 예
; ── v1.5.6 스튜디오(앵커) 화면 경계 보정 ── 기사 끝은 스튜디오로 바뀌는 순간 직전,
;    다음 기사 시작은 앵커가 소개하는 스튜디오 화면부터 자릅니다.  예 / 아니오
스튜디오보정 = 예
; 사람이 화면 높이의 몇 % 이상을 차지해야 스튜디오(앵커) 화면으로 볼지 (30~90, 기본 50)
스튜디오비중 = 50
; 기사 시작을 '스튜디오 화면이 시작되는 순간'부터 (아니오 = 스튜디오가 끝나고 리포트가 시작되는 순간부터)
스튜디오시작포함 = 예
; ── v1.5.6 AUTO(폴더 감시) — OBS 가 녹화하는 동안 미리 받아씁니다 (녹화 끝나면 바로 분석·자르기)
;   mkv·ts·분할mp4 는 녹화 중에도 읽힙니다. 보통 mp4 는 녹화가 끝난 뒤에만 읽힙니다.
실시간받아쓰기 = 예
; ── v1.5.7 아나운서 얼굴 인식 ── 등록한 아나운서 얼굴이 나오면 시작, 다시 나오면 끝 바로 직전
;   사진은 프로그램 폴더의 '아나운서_얼굴/' 에만 두고 배포 파일에는 넣지 않습니다.
;   OpenCV·모델이 없거나 등록한 얼굴이 없으면 스튜디오 화면 보정 결과를 그대로 씁니다.  예 / 아니오
얼굴인식 = 예
; ── v2.1.0 얼굴 엔진 — 정밀(InsightFace SCRFD+ArcFace) / 가벼움(YuNet+SFace) / 비우면 자동
;   정밀 엔진은 측면·작은 얼굴을 잘 잡습니다(onnxruntime 필요, 모델 약 182MB).
;   정밀 엔진을 못 쓰면 자동으로 가벼운 쪽으로 넘어갑니다.
얼굴엔진 = 정밀
; 정밀(ArcFace)에서 같은 사람으로 볼 코사인 유사도(%) — 낮우면 남의 얼굴도 앵커로 봅니다 (20~90, 기본 42)
얼굴유사도정밀 = 42
; 복합 판단에서 다른 신호와 함께 볼 때의 정밀 보조 기준(%) (15~90, 기본 35)
복합보조유사도정밀 = 35
; 같은 사람으로 볼 코사인 유사도(%) — 가벼운 엔진(SFace) 기준 (20~90, 기본 36.3)
얼굴유사도 = 36.3
; 영상을 초당 몇 장으로 볼지 (1~5, 기본 2 = 0.5초 간격)
얼굴스캔간격 = 2
; 끝 뒤로 '다시 나오는 얼굴'을 찾아볼 최대 거리(초, 5~60, 기본 25)
얼굴뒤여유 = 25
; ── v2.1.2 끝 화면 등록 ── 리포트가 끝나고 스튜디오가 아닌 로고·단신 화면이 나올 때 그 직전을 끝으로 자릅니다
;   화면은 프로그램 폴더의 '끝화면/' 에만 두고 배포 파일에는 넣지 않습니다.
;   등록한 화면이 없으면 아무것도 하지 않고 기존 동작 그대로입니다.
;   v2.1.8 — 기본값은 '아니오'(끄기). 등록한 화면이 있을 때 화면의 [✓] 로 켜세요.
끝화면 = 아니오
; 등록한 끝 화면으로 볼 유사도(%) — 낮추면 다른 화면도 끝 화면으로 봅니다 (50~99, 기본 80)
끝화면유사도 = 80
; 끝 화면이 처음 나오는 프레임에서 이만큼 앞을 구간 끝으로 자릅니다(초, 0.0~3.0, 기본 0.0)
;   0.0 이면 그 프레임에서 바로 자릅니다. 화면 전환·감지 간격 탓에 끝 화면 첫 장면이
;   구간 끝에 딸려 들어오면 0.3~1.0 으로 올려 보세요.
끝화면여유 = 0.0
; ── v2.1.0 뉴스데스크(Auto-News) 큐시트 불러오기
;   쇼츠메이커의 [📰 뉴스데스크 불러오기]가 붙는 곳입니다. 뉴스데스크 프로그램을 켜 둔 PC 주소.
뉴스데스크주소 = http://127.0.0.1:8765
; 뉴스데스크 자료 폴더(cuesheets·articles) — 로그인 없이 파일로 불러올 때 (비우면 서버 주소만 사용)
뉴스데스크자료폴더 =
; ── v2.0.0 기사 없이 얼굴만으로 리포트 찾기 ── 기사 원고가 없어도 됩니다.
;   얼굴이 나오는 순간이 시작, 다음 얼굴이 나오는 0.06초 전이 끝입니다.  예 / 아니오
얼굴단독 = 아니오
; 리포트로 볼 최소 길이(초, 5~600, 기본 60) — 단신 뉴스를 잡으려면 15·20으로 낮추세요
얼굴최소길이 = 60
; 이보다 길면 자릅니다(초, 30~1800, 기본 300)
얼굴최대길이 = 300
; 찾은 리포트가 체크한 구간보다 많으면 구간 칸을 늘려 전부 넣기: 예 / 아니오 (최대 20개)
얼굴단독늘리기 = 예
; ── v2.0.0 제작이 끝나면 구글 드라이브로 자동 복사 ── (유튜브와 같은 인증키, 로그인은 따로)
;   구글 드라이브 연결은 16:9 탭 [출력] 카드의 [구글 드라이브 연결]로 한 번만.
드라이브자동복사 = 아니오
; 폴더 이름(없으면 만들어 줌) 또는 드라이브 폴더 주소/ID
드라이브폴더 = Shortmaker 완성
; ── v2.0.3 복합 판단(중복 체크) ── 켜 둔 신호를 함께 따져 구간을 확정합니다
;   한 가지 신호가 약해도(옆모습·원거리로 얼굴 유사도가 낮아도) 둘 이상이 맞으면 채택합니다.
;   v2.0.4 — '찾기 방식' 기본값이 복합 판단이라 새로 깔면 예 로 시작합니다.
복합판단 = 예
; 신호 네 개 ─ 기사 원고 매칭 / 아나운서 얼굴 인식 / 스튜디오(앵커) 감지 / 끝 멘트·무음 경계  예 / 아니오
복합기사 = 예
복합얼굴 = 예
복합스튜디오 = 예
복합끝멘트 = 예
; 몇 개 신호가 맞으면 채택할지 (1~4, 기본 2)
복합채택신호 = 2
; 복합 판단에서 허용하는 얼굴 유사도 보조 기준(%) — 실방송 원거리·조명 차이 대비 (15~90, 기본 28)
복합보조유사도 = 28
; 끝 멘트 문구(쉼표·공백으로 여러 개). 비우면 일반 뉴스 문구를 씁니다.
복합끝멘트문구 =
; ── v2.0.3 파란 배경 단신 ── 아나운서 + 선명한 파란 세계지도 화면은 단신으로 보고
;   자르지 않으며, 그 화면이 시작되는 직전에서 앞 리포트를 끊습니다.  예 / 아니오
파랑단신 = 예
; 파란 배경으로 볼 비율(%, 30~95, 기본 55) — 배경 띠에서 파란 픽셀이 이만큼이면 단신
파랑기준 = 55
; ── v2.1.2 단신 화면 따로 자르기 ── 기본은 꺼짐: 단신은 자르지 않고 직전 리포트 끝 경계로만 씁니다
;   켜면 이어진 단신 화면들을 하나의 단신 블록으로 묶어 단신 구간으로 따로 자릅니다
;   (헤드라인이 바뀌어도 같은 블록). 단신 최소 길이는 따로 둡니다 (기본 30초).
단신따로자르기 = 아니오
; 단신 구간으로 자를 최소 길이(초, 5~600, 기본 30) — 60초로 두면 짧은 단신 블록이 통째로 빠집니다
단신최소길이 = 30
; 예전 판과 호환 — 구간1 과 같은 뜻
구간시작 = 0
구간끝 = 0
; 로고 2개 — 사용/파일/크기(10~300%)/위치(좌상단·우상단·좌하단·우하단·중앙 상단·중앙 하단)/미세 이동(px)
로고1사용 = False
로고1파일 =
로고1크기 = 100
로고1위치 = 우상단
로고1가로 = 0
로고1세로 = 0
로고2사용 = False
로고2파일 =
로고2크기 = 100
로고2위치 = 좌상단
로고2가로 = 0
로고2세로 = 0
; 말자막 — 쇼츠와 같은 음성 인식·스타일. 글자크기는 1920x1080 기준(px)
자막사용 = True
자막스타일 = 박스
글자크기 = 96
글자색 = 000000
박스색 = FFFFFF
테두리두께 = 14
강조색 = FFE400
반응형 = True
자막여백 = 56
자막Y =
모델 =
언어 =
부호제거 = True
최대글자 = 24
자막파일_저장 = False
; 자막 패턴으로 구간 찾기 (v1.4.5) — 기사 원고 없이 시작·끝 문구로 IN/OUT 을 채웁니다.
;   쉼표(,)로 여러 개 · ○ · * 는 아무 글자(이름·지명) 1~10자
;   비워 두면 일반 뉴스 문구를 씁니다: 시작 "여러분 안녕하십니까, 시청자 여러분, 안녕하십니까"
;                                    끝  "뉴스 ○○○입니다, 리포트 ○○○입니다, 기자입니다, 지금까지"
시작키워드 =
끝키워드 =
; 유튜브 — 16:9 에서는 #Shorts 태그를 붙이지 않습니다
유튜브공개 = private
유튜브설명 =
유튜브태그 =
유튜브카테고리 = 22

[썸네일]
; ── 썸네일 제작 탭 — 로컬 모델(설치형)과 기본 템플릿
; 모델: rembg(누끼) / sdxl(로컬 생성 AI) / none(프레임 추출만)
모델 = rembg
템플릿 = news_breaking
글꼴 =
강조색 = FF2B2B
출력형식 = PNG

[편집]
; ── v1.4.0 — 영상 손질 · 편집 프로그램 연동 (쇼츠·16:9 공통)
; 무음·공백 자동 컷: 예 / 아니오  (라디오·토크 쇼츠에서 긴 정적을 잘라 냅니다)
;   말소리 사이가 아래 기준보다 조용하고 '최소 길이'보다 길면 그 부분을 잘라 이어 붙입니다.
무음컷 = 아니오
; 무음으로 볼 기준 (dB) — -35 = 조용한 방송실, -30 = 소음이 조금 있는 곳
무음컷_임계_dB = -35
; 이보다 짧은 틈은 그냥 둡니다 (초)
무음컷_최소길이_초 = 0.8
; 잘라 낼 때 말이 잘리지 않도록 앞뒤로 남기는 여백 (초)
무음컷_여백_초 = 0.15
; 유튜브 표준 음량 맞추기 (-14 LUFS · 최대 -1 dBTP): 예 / 아니오
;   영상마다 소리 크기가 달라지는 것을 막고, 큰 소리가 찢어지지 않게 합니다.
음량정규화 = 예
음량정규화_LUFS = -14
음량정규화_TP = -1.0
; 쇼츠 안전영역: 예 / 아니오  (유튜브 쇼츠·릴스·틱톡의 오른쪽 버튼·아래 설명 자리를 피함)
;   예 = 미리보기에 안전영역 점선이 보이고, 말자막이 아래 UI 자리 위로 올라갑니다.
안전영역 = 아니오
; 자막 효과: 없음 / 팝 / 카라오케
;   팝 = 새 줄이 '톡' 하고 커지며 나타남 / 카라오케 = 말하는 단어까지 색이 차례로 칠해짐
자막효과 = 팝
; 다빈치 리졸브·프리미어용 프로젝트(XML)와 자막(SRT)도 함께 저장: 예 / 아니오
;   만든 영상 옆 'NLE' 폴더에 같은 이름으로 저장됩니다.
NLE내보내기 = 아니오
; 만든 MP4 를 자동으로 확인(길이·해상도·소리·용량): 예 / 아니오
출력검증 = 예

[유튜브]
; 제작이 끝나면 유튜브 쇼츠로 바로 올리기 (창의 '자동 업로드' 체크박스가 이 값을 기억합니다)
자동업로드 = False
; 공개 설정: private(비공개) / unlisted(일부공개) / public(공개)
;   ※ 구글 앱이 미검수 상태면 '비공개(private)'로만 올라갑니다.
공개설정 = private
; 제목 뒤에 #Shorts 붙이기 (유튜브 제목 100자 안에서 안전하게 처리)
쇼츠태그 = True
; 유튜브 설명 — 창의 '유튜브 설명' 칸에 적은 값이 저장됩니다 (여러 줄 가능)
기본설명 =
; 태그 — 쉼표로 구분 (예: 쇼츠,부산,라디오)
기본태그 = 쇼츠,Shorts
; 카테고리 번호 (22 = People & Blogs · 24 = Entertainment · 25 = News & Politics · 27 = Education)
카테고리 = 22
; 수익 창출 — 유튜브 API로는 올릴 때 켤 수 없어서(읽기 전용), 체크만 기본 켜두고
;   올린 뒤 스튜디오에서 켜도록 안내합니다.
수익창출 = True
; 유튜브 받기 폴더 — 비우면 기본(입력/유튜브), 지정하면 그 폴더에 받습니다.
다운로드폴더 =
"""

# 프리셋(.json)에 담는 설정 — 이 키들만 저장·적용합니다
PRESET_KEYS = (
    "화면모드", "배경색", "배경이미지", "세로이동", "위자르기", "아래자르기",
    "원본확대", "가로이동", "원본세로이동",
    "상단크기", "상단가로", "상단세로",
    "하단크기", "하단가로", "하단세로",
    "하단2크기", "하단2가로", "하단2세로",
    "제목", "제목크기", "제목가로비율", "제목최대크기",
    "제목색", "제목테두리색", "제목테두리두께", "제목Y",
    "자막", "자막스타일", "글자크기", "글자색", "박스색", "테두리색", "테두리두께",
    "바높이", "간격", "반응형", "강조색", "최대글자", "자막Y", "자막효과",
    "모델", "가속", "영상인코더", "GPU정밀도",
    "무음컷", "무음임계", "무음최소", "무음여백", "음량정규화", "음량LUFS", "음량TP",
    "안전영역", "NLE내보내기", "출력검증",
)

# 기본 프리셋 3종 (프리셋 폴더에 없으면 처음 한 번 만들어 둡니다)
DEFAULT_PRESETS = {
    "기본_블랙박스": {
        "설명": "검정 배경 · 글자 길이에 맞춘 박스 자막 · 상하 여백 기본",
        "설정": {
            "화면모드": "black", "배경색": "000000", "세로이동": 0,
            "위자르기": 0, "아래자르기": 0,
            "제목": True, "제목크기": None, "제목가로비율": 75, "제목최대크기": 170,
            "제목색": "2BFF2B", "제목테두리색": "000000", "제목테두리두께": 0,
            "자막": True, "자막스타일": "박스", "글자크기": 56,
            "글자색": "000000", "박스색": "FFFFFF", "테두리두께": 12,
            "바높이": 110, "간격": 30, "반응형": True, "강조색": "E8251F", "최대글자": 18,
            "모델": "large-v3-turbo", "가속": "자동", "영상인코더": "자동",
        },
    },
    "뉴스클립_상하자르기": {
        "설명": "위 10% · 아래 12%를 잘라 뉴스 자막 띠를 없앰 · 화면 폭 전체 바 자막",
        "설정": {
            "화면모드": "black", "배경색": "000000", "세로이동": 0,
            "위자르기": 10, "아래자르기": 12,
            "제목": True, "제목크기": None, "제목가로비율": 80, "제목최대크기": 150,
            "제목색": "FFFFFF", "제목테두리색": "000000", "제목테두리두께": 8,
            "자막": True, "자막스타일": "바", "글자크기": 52,
            "글자색": "000000", "박스색": "FFFFFF", "테두리두께": 10,
            "바높이": 100, "간격": 24, "반응형": True, "강조색": "E8251F", "최대글자": 20,
            "모델": "large-v3-turbo", "가속": "자동", "영상인코더": "자동",
        },
    },
    "라디오_블러배경": {
        "설명": "영상을 흐리게 깐 배경 · 테두리만 있는 자막 · 여백 넉넉하게",
        "설정": {
            "화면모드": "blur", "배경색": "101010", "세로이동": 0,
            "위자르기": 0, "아래자르기": 0,
            "제목": True, "제목크기": None, "제목가로비율": 78, "제목최대크기": 160,
            "제목색": "FFE94A", "제목테두리색": "000000", "제목테두리두께": 8,
            "자막": True, "자막스타일": "테두리", "글자크기": 58,
            "글자색": "FFFFFF", "테두리색": "000000", "테두리두께": 6,
            "박스색": "FFFFFF", "바높이": 110, "간격": 40,
            "반응형": True, "강조색": "FFE400", "최대글자": 16,
            "모델": "large-v3-turbo", "가속": "자동", "영상인코더": "자동",
        },
    },
}

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
LOG_HOOK = None  # 창 프로그램이 기록을 받아 가기 위한 연결 고리
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # ffmpeg 실행 시 검은 창 숨김
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000   # v2.2.0 — 분석·인코딩 ffmpeg 는 화면보다 낮은 우선순위


def _child_nice():
    """맥·리눅스 자식 ffmpeg — nice 5 (화면 Tk 스레드가 코어를 먼저 쓰게, v2.2.0)"""
    try:
        os.nice(5)
    except Exception:
        pass

# ---------------------------------------------------------------- 안전한 파일 쓰기·자식 프로세스 추적 (v2.1.9)
_SETTINGS_LOCK = threading.RLock()     # 설정.ini·창설정 저장을 한 번에 하나씩
_ACTIVE_PROCS = set()                  # 돌고 있는 긴 작업 자식 프로세스 (ffmpeg 등)
_TEMP_DIRS = set()                     # 돌고 있는 작업의 임시폴더
_ACTIVE_LOCK = threading.Lock()


def atomic_write_text(path, text, encoding="utf-8", mode=None):
    """파일을 통째로 안전하게 바꿔 씁니다 — 임시 파일에 다 쓴 뒤 os.replace (v2.1.9)

    쓰다가 프로그램이 꺼지거나 다른 스레드가 읽는 순간에도 반쯤 쓰인 파일이 보이지 않습니다.
    """
    p = Path(path)
    with _SETTINGS_LOCK:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            with open(tmp, "w", encoding=encoding) as f:
                f.write(text)
                try:
                    f.flush()
                    os.fsync(f.fileno())
                except Exception:
                    pass
            if mode is not None:
                try:
                    os.chmod(tmp, mode)
                except Exception:
                    pass
            os.replace(tmp, p)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
    return p


def tracked_popen(cmd, **kw):
    """Popen 을 기억해 두어 창을 닫을 때 끊을 수 있게 (v2.1.9)

    v2.2.0 — 오래 걸리는 작업(분석·인코딩·오디오 뽑기·미리보기)은 낮은 우선순위로
    띄웁니다: 윈도우 BELOW_NORMAL_PRIORITY_CLASS, 맥·리눅스 nice(5).
    """
    kw = dict(kw)
    if os.name == "nt":
        kw["creationflags"] = int(kw.get("creationflags") or 0) | int(BELOW_NORMAL_PRIORITY_CLASS)
    elif hasattr(os, "nice") and "preexec_fn" not in kw:
        kw["preexec_fn"] = _child_nice
    p = subprocess.Popen(cmd, **kw)
    with _ACTIVE_LOCK:
        _ACTIVE_PROCS.add(p)
    return p


def run_tracked(cmd, timeout=None, **kw):
    """subprocess.run 과 같은 결과를 주면서 돌고 있는 프로세스를 기억합니다 (v2.1.9)

    text=True 는 지원하지 않습니다(긴 인코딩·미리보기용 바이트 출력만).
    """
    p = tracked_popen(cmd, **kw)
    try:
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                p.kill()
            except Exception:
                pass
            try:
                out, err = p.communicate()
            except Exception:
                out, err = None, None
            raise
        return subprocess.CompletedProcess(cmd, p.returncode, out, err)
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE_PROCS.discard(p)


def register_tempdir(path):
    """닫을 때 지울 수 있게 작업 임시폴더를 기억해 둡니다"""
    try:
        with _ACTIVE_LOCK:
            _TEMP_DIRS.add(str(path))
    except Exception:
        pass


def unregister_tempdir(path):
    try:
        with _ACTIVE_LOCK:
            _TEMP_DIRS.discard(str(path))
    except Exception:
        pass


@contextmanager
def tracked_tempdir(prefix="shorts_"):
    """TemporaryDirectory 와 같지만 닫을 때도 지울 수 있게 기억해 둡니다 (v2.1.9)"""
    d = tempfile.mkdtemp(prefix=prefix)
    register_tempdir(d)
    try:
        yield d
    finally:
        unregister_tempdir(d)
        shutil.rmtree(d, ignore_errors=True)


def cleanup_active_work():
    """창을 닫을 때 — 돌고 있는 ffmpeg 등 자식 프로세스 종료 + 작업 임시폴더 삭제 (v2.1.9)"""
    with _ACTIVE_LOCK:
        procs = list(_ACTIVE_PROCS)
        _ACTIVE_PROCS.clear()
    n = 0
    for p in procs:
        try:
            if p.poll() is None:
                p.terminate()
                n += 1
        except Exception:
            pass
    deadline = time.time() + 1.5
    for p in procs:
        try:
            left = max(0.05, deadline - time.time())
            if p.poll() is None:
                p.wait(timeout=min(0.8, left))
        except Exception:
            pass
        try:
            if p.poll() is None:
                p.kill()
        except Exception:
            pass
    with _ACTIVE_LOCK:
        dirs = list(_TEMP_DIRS)
        _TEMP_DIRS.clear()
    for d in dirs:
        try:
            shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
    return n, len(dirs)
# ---------------------------------------------------------------- 운영체제
# 윈도우 · 맥(macOS) · 리눅스 어디서든 같은 화면이 뜨도록, 운영체제마다 다른 부분만
# 이 아래 세 함수(open_target · platform_font_files · video_encoder)에 모아 둡니다.
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"


def open_target(path):
    """폴더·파일을 운영체제 기본 프로그램으로 엽니다.
    윈도우 = 탐색기(os.startfile) · 맥 = Finder(open) · 리눅스 = xdg-open
    돌려주는 값: 실제로 쓴 명령(맥·리눅스) 또는 ['startfile', 경로]"""
    p = str(path)
    plat = sys.platform
    if plat.startswith("win"):
        os.startfile(p)  # type: ignore[attr-defined]  # 윈도우에만 있습니다
        return ["startfile", p]
    cmd = ["open", p] if plat == "darwin" else ["xdg-open", p]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return cmd


def platform_font_files():
    """이 운영체제에 이미 있는 한글 글꼴 파일 — [(이름, 경로)] (없는 파일은 뺍니다).
    맥은 /System/Library/Fonts 와 /Library/Fonts 도 함께 봅니다(AppleSDGothicNeo.ttc 등)."""
    plat = sys.platform
    if plat == "darwin":
        pairs = [("Apple SD 고딕 Neo", "/System/Library/Fonts/AppleSDGothicNeo.ttc"),
                 ("Apple SD 고딕 Neo (굵게)",
                  "/System/Library/Fonts/Supplemental/AppleSDGothicNeo-Bold.ttc"),
                 ("AppleGothic", "/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
                 ("AppleMyungjo", "/System/Library/Fonts/Supplemental/AppleMyungjo.ttf"),
                 ("Helvetica Neue", "/System/Library/Fonts/HelveticaNeue.ttc")]
        for folder in ("/Library/Fonts", "/System/Library/Fonts/Supplemental"):
            d = Path(folder)
            try:
                found = sorted(p for p in d.glob("*") if p.suffix.lower() in (".ttf", ".otf", ".ttc"))
            except OSError:
                found = []
            for p in found[:40]:
                pairs.append((p.stem, str(p)))
    elif plat.startswith("win"):
        pairs = [("맑은 고딕 (굵게)", r"C:\Windows\Fonts\malgunbd.ttf"),
                 ("맑은 고딕", r"C:\Windows\Fonts\malgun.ttf"),
                 ("굴림", r"C:\Windows\Fonts\gulim.ttc")]
    else:
        pairs = [("나눔고딕", "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
                 ("Noto Sans CJK KR", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
                 ("Noto Sans CJK KR (Bold)",
                  "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")]
    out, seen = [], set()
    for name, p in pairs:
        if p in seen or not Path(p).exists():
            continue
        seen.add(p)
        out.append((name, str(p)))
    return out


def log(msg):
    line = time.strftime("[%H:%M:%S] ") + msg
    if LOG_HOOK:
        LOG_HOOK(line)
    else:
        print(line, flush=True)


# v1.5.5 — Cohere 워커가 남기는 안내도 같은 진행 기록으로
stt.set_log(log)


# ---------------------------------------------------------------- 설정
def _mode(value, default="자동"):
    """'자동' / 'gpu' / 'cpu' 로 정리"""
    v = (value or "").strip().lower()
    if v in ("cpu", "off", "사용안함", "사용 안 함", "없음"):
        return "cpu"
    if v in ("gpu", "cuda", "nvidia", "가속"):
        return "gpu"
    return default


def _pct(v):
    """로고 크기(%): 10~300 사이로 — 잘못된 값이면 100"""
    try:
        return max(10.0, min(300.0, float(v)))
    except (TypeError, ValueError):
        return 100.0


def _fx(value):
    """자막 효과 이름 정리 — 없음 / 팝 / 카라오케"""
    v = (value or "").strip().lower()
    if v in ("없음", "none", "off", "사용안함", "사용 안 함", "기본"):
        return "없음"
    if v in ("카라오케", "karaoke", "k", "노래방"):
        return "카라오케"
    return "팝"


def _px(v):
    """로고 가로·세로 이동(px): 화면을 벗어나도 되는 자유 이동"""
    try:
        return max(-1080.0, min(1080.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- 설정 읽기 (v1.2.2)
# 화면에서 글자를 한 자 칠 때마다 load_settings() 가 불렸습니다. 그런데 그 안에서 숫자 칸
# 26개마다 기본 설정(DEFAULT_INI)을 새로 파싱해 호출 시간의 90% 이상을 낭비했습니다.
# 기본 설정 파서는 한 번만 만들고, 설정.ini 도 (크기·수정시각)이 그대로면 다시 읽지 않습니다.
_DEFAULT_CP = None
_SETTINGS_CACHE = {"key": None, "cp": None}


def default_cp():
    """기본 설정(DEFAULT_INI) 파서 — 한 번만 만들어 함께 씁니다"""
    global _DEFAULT_CP
    if _DEFAULT_CP is None:
        cp = configparser.ConfigParser(interpolation=None)
        cp.read_string(DEFAULT_INI)
        _DEFAULT_CP = cp
    return _DEFAULT_CP


def invalidate_settings_cache():
    """설정.ini 를 새로 썼을 때 — 다음 load_settings() 가 파일을 다시 읽게 합니다"""
    _SETTINGS_CACHE["key"] = None
    _SETTINGS_CACHE["cp"] = None


def _settings_cp():
    """설정.ini 파서 — 파일이 그대로면 지난번 것을 그대로 돌려줍니다"""
    if not 설정파일.exists():
        try:
            설정파일.write_text(DEFAULT_INI, encoding="utf-8")
        except Exception as e:
            log(f"설정.ini 를 만들지 못했습니다 — 기본값을 씁니다: {e}")
        invalidate_settings_cache()
    key = None
    fresh = True
    try:
        st = 설정파일.stat()
        key = (str(설정파일), int(st.st_size), int(st.st_mtime_ns))
        # 방금(2초 안에) 바뀐 파일은 다시 읽습니다 — 파일 시각의 단위가 거칠어
        # 같은 크기로 다시 쓴 경우 바뀐 것을 놓칠 수 있기 때문입니다.
        fresh = (time.time() - st.st_mtime) < 2.0
    except OSError as e:
        log(f"설정.ini 정보를 읽지 못했습니다 — 기본값을 씁니다: {e}")
    cache = _SETTINGS_CACHE
    if (not fresh) and key is not None and cache["key"] == key and cache["cp"] is not None:
        return cache["cp"]
    cp = configparser.ConfigParser(interpolation=None)
    cp.read_string(DEFAULT_INI)
    try:
        cp.read(설정파일, encoding="utf-8-sig")
    except Exception as e:
        log(f"설정.ini 읽기 오류 — 기본값을 사용합니다: {e}")
    cache["key"], cache["cp"] = key, cp
    return cp


def load_settings():
    cp = _settings_cp()

    def s(sec, key):
        return cp.get(sec, key, fallback="").strip().strip('"')

    def n(sec, key, typ=int):
        try:
            return typ(s(sec, key))
        except ValueError:
            log(f"설정.ini [{sec}] {key} 값이 숫자가 아닙니다 — 기본값 사용")
            return typ(default_cp().get(sec, key))

    def yes(sec, key):
        return s(sec, key).lower() in ("예", "네", "yes", "y", "true", "1", "on", "켜기")

    def auto(sec, key):
        """'자동'이면 None, 아니면 숫자"""
        v = s(sec, key)
        if v in ("", "자동", "auto"):
            return None
        try:
            return float(v)
        except ValueError:
            log(f"설정.ini [{sec}] {key} 값을 알 수 없어 '자동'으로 합니다: {v}")
            return None

    style = s("자막", "스타일")
    if style not in ("바", "박스", "테두리"):
        style = "박스"

    mode = s("배경", "화면모드").lower()
    if mode not in ("black", "blur", "crop", "image"):
        mode = "black"

    # 이미지 맞춤: '자동'(빈 자리에 맞춰 키우거나 줄임) / '원래크기'(키우지 않음)
    fit = s("배경", "이미지맞춤").lower()
    fit = "원래크기" if fit in ("원래크기", "원본크기", "원본", "축소만", "actual", "none", "no") else "자동"

    out = {
        "기본길이": n("기본", "기본길이_초", float),
        "crf": n("기본", "화질_CRF"),
        "가속": _mode(s("성능", "가속")),
        "영상인코더": _mode(s("성능", "영상인코더")),
        "GPU정밀도": s("성능", "GPU정밀도") or "float16",
        "상단이미지": s("배경", "상단이미지"),
        "하단이미지": s("배경", "하단이미지"),
        "하단이미지2": s("배경", "하단이미지2"),
        "상단크기": _pct(n("배경", "상단이미지_크기_퍼센트", float)),
        "상단가로": _px(n("배경", "상단이미지_가로_px", float)),
        "상단세로": _px(n("배경", "상단이미지_세로_px", float)),
        "하단크기": _pct(n("배경", "하단이미지_크기_퍼센트", float)),
        "하단가로": _px(n("배경", "하단이미지_가로_px", float)),
        "하단세로": _px(n("배경", "하단이미지_세로_px", float)),
        "하단2크기": _pct(n("배경", "하단이미지2_크기_퍼센트", float)),
        "하단2가로": _px(n("배경", "하단이미지2_가로_px", float)),
        "하단2세로": _px(n("배경", "하단이미지2_세로_px", float)),
        "이미지맞춤": fit,
        "이미지여백": max(0.0, min(20.0, n("배경", "이미지여백_퍼센트", float))),
        "배경색": s("배경", "배경색"),
        "배경이미지": s("배경", "배경이미지"),
        "화면모드": mode,
        "세로이동": n("배경", "영상_세로이동"),
        "위자르기": max(0.0, min(45.0, n("배경", "위자르기_퍼센트", float))),
        "아래자르기": max(0.0, min(45.0, n("배경", "아래자르기_퍼센트", float))),
        "원본확대": max(100.0, min(300.0, n("배경", "원본확대_퍼센트", float))),
        "가로이동": max(-100.0, min(100.0, n("배경", "가로이동_퍼센트", float))),
        "원본세로이동": max(-100.0, min(100.0, n("배경", "원본_세로이동_퍼센트", float))),
        "제목": yes("제목", "사용"),
        "제목글꼴파일": s("제목", "글꼴파일"),
        "제목글꼴이름": s("제목", "글꼴이름"),
        "제목크기": auto("제목", "글자크기"),
        "제목가로비율": n("제목", "가로비율", float),
        "제목최대크기": n("제목", "최대크기", float),
        "제목색": s("제목", "글자색"),
        "제목테두리색": s("제목", "테두리색"),
        "제목테두리두께": n("제목", "테두리두께", float),
        "제목Y": auto("제목", "위치_Y"),
        "자막스타일": style,
        "바높이": n("자막", "바높이"),
        "간격": n("자막", "영상과_간격"),
        "반응형": yes("자막", "반응형"),
        "강조색": s("자막", "강조색"),
        "박스색": s("자막", "박스색"),
        "테두리색": s("자막", "테두리색"),
        "자막": yes("자막", "사용"),
        # v1.5.5 — 음성 엔진 (whisper / cohere / cohere-nano)
        "음성엔진": stt.normalize(s("자막", "음성엔진")),
        "음성엔진폴백": yes("자막", "음성엔진폴백") if s("자막", "음성엔진폴백") else True,
        "Cohere창초": max(30.0, min(600.0, n("자막", "Cohere창초", float))),
        "모델": s("자막", "모델") or "large-v3-turbo",
        "언어": s("자막", "언어"),
        "글꼴파일": s("자막", "글꼴파일"),
        "글꼴이름": s("자막", "글꼴이름") or "Malgun Gothic",
        "글자크기": n("자막", "글자크기"),
        "최대글자": n("자막", "최대글자"),
        "자막Y": auto("자막", "위치_Y"),
        "글자색": s("자막", "글자색"),
        "테두리두께": n("자막", "테두리두께", float),
        "부호제거": yes("자막", "문장부호_제거"),
        "srt저장": yes("자막", "자막파일_저장"),
        "유튜브자동": yes("유튜브", "자동업로드"),
        "유튜브공개": (s("유튜브", "공개설정") or "private").lower(),
        "유튜브쇼츠태그": yes("유튜브", "쇼츠태그"),
        "유튜브설명": s("유튜브", "기본설명"),
        "유튜브태그": s("유튜브", "기본태그"),
        "유튜브카테고리": s("유튜브", "카테고리") or "22",
        # v2.1.1 — 수익 창출 기본 켜짐(키가 없으면 True) · 받기 폴더(비우면 기본)
        "유튜브수익창출": (True if s("유튜브", "수익창출") == ""
                        else yes("유튜브", "수익창출")),
        "유튜브다운로드폴더": s("유튜브", "다운로드폴더"),
        # ── v1.4.0 영상 손질
        "무음컷": yes("편집", "무음컷"),
        "무음임계": max(-60.0, min(-10.0, n("편집", "무음컷_임계_dB", float))),
        "무음최소": max(0.2, min(10.0, n("편집", "무음컷_최소길이_초", float))),
        "무음여백": max(0.0, min(1.5, n("편집", "무음컷_여백_초", float))),
        "음량정규화": yes("편집", "음량정규화"),
        "음량LUFS": max(-30.0, min(-5.0, n("편집", "음량정규화_LUFS", float))),
        "음량TP": max(-9.0, min(0.0, n("편집", "음량정규화_TP", float))),
        "안전영역": yes("편집", "안전영역"),
        "자막효과": _fx(s("편집", "자막효과")),
        "NLE내보내기": yes("편집", "NLE내보내기"),
        "출력검증": yes("편집", "출력검증"),
    }
    # v1.2.3 — 모델 칸이 비었거나 '자동'이면 이 PC 에 맞는 값을 고릅니다.
    #   GPU PC = large-v3-turbo · beam 5 / GPU 가 없는 PC = small · beam 2
    out["모델"], out["beam"] = whisper_settings(out)
    return out


# ---------------------------------------------------------------- 유튜브 업로드 설정
# 창(GUI)의 유튜브 칸 이름 → 설정.ini [유튜브] 키
YT_INI_KEYS = (("자동", "자동업로드"), ("공개", "공개설정"), ("쇼츠태그", "쇼츠태그"),
               ("설명", "기본설명"), ("태그", "기본태그"), ("카테고리", "카테고리"),
               ("수익창출", "수익창출"), ("다운로드폴더", "다운로드폴더"))


def youtube_options(S):
    """설정 묶음(S)에서 유튜브 업로드에 쓰는 값만 뽑기 — 창·폴더감시·설정저장이 같이 씀"""
    return {
        "자동": bool(S.get("유튜브자동")),
        "공개": str(S.get("유튜브공개") or "private"),
        "쇼츠태그": bool(S.get("유튜브쇼츠태그")),
        "설명": str(S.get("유튜브설명") or ""),
        "태그": str(S.get("유튜브태그") or ""),
        "카테고리": str(S.get("유튜브카테고리") or "22"),
        "수익창출": bool(S.get("유튜브수익창출", True)),
        "다운로드폴더": str(S.get("유튜브다운로드폴더") or ""),
    }


def _ini_block(key, value):
    """설정.ini 한 줄(들) — 여러 줄 값은 다음 줄부터 들여쓰기로 이어 쓴다(configparser 규칙)"""
    body = str(value if value is not None else "").replace("\r\n", "\n").split("\n")
    out = [f"{key} = {body[0]}".rstrip()]
    out += [f"    {extra}".rstrip() for extra in body[1:]]
    return out


def _ini_set_section(text, section, values):
    """text 안의 [section] 블록에서 values 의 키만 바꿈 (주석·다른 절은 그대로)"""
    lines = text.splitlines()
    head = f"[{section}]".lower()
    start = next((i for i, line in enumerate(lines) if line.strip().lower() == head), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"[{section}]")
        for k, v in values.items():
            lines += _ini_block(k, v)
        return "\n".join(lines) + "\n"
    end = len(lines)
    for j in range(start + 1, len(lines)):
        st = lines[j].strip()
        if st.startswith("[") and st.endswith("]"):
            end = j
            break
    out, seen, skip_cont = [], set(), False
    for line in lines[start + 1:end]:
        if skip_cont and line[:1] in (" ", "\t") and line.strip():
            continue                          # 앞 키에 딸린 이어지는 줄 — 새 값으로 바뀌었으니 버림
        skip_cont = False
        st = line.strip()
        key = None
        if st and not st.startswith(";") and not st.startswith("#"):
            m = re.match(r"^([^=:#]+?)\s*[=:]\s*(.*)$", st)
            if m:
                key = m.group(1).strip()
        if key in values:
            out += _ini_block(key, values[key])
            seen.add(key)
            skip_cont = True
        else:
            out.append(line)
    for k, v in values.items():
        if k not in seen:
            out += _ini_block(k, v)
    return "\n".join(lines[:start + 1] + out + lines[end:]) + "\n"


def save_youtube_settings(opts, path=None):
    """창에서 적은 유튜브 값(설명·태그·공개·자동·#Shorts·카테고리)을 설정.ini [유튜브]에 저장.

    v2.1.9 — 임시 파일+os.replace 로 안전하게 저장하고, 바꾼 값을 바로 다시 읽게 합니다.
    다른 절과 주석은 건드리지 않습니다."""
    with _SETTINGS_LOCK:
        p = Path(path or 설정파일)
        text = p.read_text(encoding="utf-8-sig") if p.exists() else DEFAULT_INI
        values = {ini: opts[key] for key, ini in YT_INI_KEYS if key in opts}
        text = _ini_set_section(text, "유튜브", values)
        atomic_write_text(p, text, encoding="utf-8")
    invalidate_settings_cache()
    return p


def save_model_setting(name, path=None):
    """[자막] 모델 = name 으로 설정.ini 를 고칩니다 (다른 줄·주석은 그대로). (v1.4.2)"""
    with _SETTINGS_LOCK:
        p = Path(path or 설정파일)
        text = p.read_text(encoding="utf-8-sig") if p.exists() else DEFAULT_INI
        text = _ini_set_section(text, "자막", {"모델": str(name or "자동")})
        atomic_write_text(p, text, encoding="utf-8")
    invalidate_settings_cache()
    return p


def save_speech_engine(value, path=None):
    """[자막] 음성엔진 = whisper / cohere / cohere-nano (v1.5.5)

    화면에서 엔진을 고르면 바로 저장해 다음 실행에도 그 엔진을 씁니다.
    """
    with _SETTINGS_LOCK:
        p = Path(path or 설정파일)
        text = p.read_text(encoding="utf-8-sig") if p.exists() else DEFAULT_INI
        text = _ini_set_section(text, "자막", {"음성엔진": stt.normalize(value)})
        atomic_write_text(p, text, encoding="utf-8")
    invalidate_settings_cache()
    return p


def upload_callback(S, base=None):
    """설정.ini 값으로 만든 업로드 콜백 (창 없이 도는 폴더감시에서 사용).
    [유튜브] 자동업로드가 꺼져 있으면 None."""
    opts = youtube_options(S)
    if not opts["자동"]:
        return None

    def cb(path, title):
        import youtube_uploader as yu
        return yu.upload_video(path, title, description=opts["설명"], tags=opts["태그"],
                               privacy=opts["공개"], category=opts["카테고리"],
                               add_shorts=opts["쇼츠태그"], base=base or BASE)
    return cb


# ---------------------------------------------------------------- 프리셋
def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', "_", (name or "").strip())[:60] or "프리셋"


def preset_path(name):
    return 프리셋폴더 / f"{safe_name(name)}.json"


def list_presets():
    """{표시 이름: 파일 경로} — 파일 이름 순서"""
    out = {}
    if not 프리셋폴더.is_dir():
        return out
    for p in sorted(프리셋폴더.glob("*.json")):
        name = p.stem
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            name = str(data.get("이름") or name)
        except Exception:
            pass
        out[name] = p
    return out


def load_preset(name):
    """프리셋 이름 -> {설정키: 값}  (없으면 FileNotFoundError)"""
    p = list_presets().get(name) or preset_path(name)
    if not Path(p).exists():
        raise FileNotFoundError(f"프리셋을 찾을 수 없습니다: {name}")
    data = json.loads(Path(p).read_text(encoding="utf-8-sig"))
    vals = data.get("설정", data) if isinstance(data, dict) else {}
    return {k: v for k, v in vals.items() if not str(k).startswith("_") and k != "설명"}


def preset_info(name):
    p = list_presets().get(name) or preset_path(name)
    try:
        data = json.loads(Path(p).read_text(encoding="utf-8-sig"))
        return str(data.get("설명", "")), str(data.get("저장일", ""))
    except Exception:
        return "", ""


def save_preset(name, values, 설명="", overwrite=True):
    프리셋폴더.mkdir(parents=True, exist_ok=True)
    p = preset_path(name)
    if p.exists() and not overwrite:
        raise FileExistsError(f"같은 이름의 프리셋이 있습니다: {name}")
    data = {"이름": safe_name(name), "설명": 설명,
            "저장일": time.strftime("%Y-%m-%d %H:%M"),
            "설정": {k: v for k, v in values.items() if k in PRESET_KEYS}}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def delete_preset(name):
    p = list_presets().get(name)
    if p is None:
        p = preset_path(name)
    if Path(p).exists():
        Path(p).unlink()
        return True
    return False


def settings_to_preset(S):
    """지금 설정에서 프리셋에 담을 값만 뽑기 (경로는 담지 않음)"""
    out = {}
    for k in PRESET_KEYS:
        if k in S and S[k] is not None:
            v = S[k]
            out[k] = v if isinstance(v, (str, int, float, bool)) else str(v)
        elif k in S:
            out[k] = None
    return out


def ensure_default_presets():
    """기본 프리셋 3종을 처음 한 번 만들어 둡니다 (지운 것은 다시 만들지 않음)"""
    프리셋폴더.mkdir(parents=True, exist_ok=True)
    mark = 프리셋폴더 / ".기본프리셋만듦"
    if mark.exists():
        return []
    made = []
    for name, data in DEFAULT_PRESETS.items():
        p = preset_path(name)
        if p.exists():
            continue
        try:
            save_preset(name, data["설정"], data["설명"])
            made.append(name)
        except Exception as e:
            log(f"  ※ 기본 프리셋 '{name}' 을 만들지 못했습니다: {e}")
    try:
        mark.write_text(time.strftime("%Y-%m-%d %H:%M\n"), encoding="utf-8")
    except Exception:
        pass
    return made


# ---------------------------------------------------------------- GPU
_cuda_state = {}
_gpu_names_cache = {}
_encoders_cache = {}
_enc_test_cache = {}
_nvenc_broken = False
_GPU_BROKEN = set()            # v2.2.0 — 인코딩하다 실패한 GPU 인코더(그 판에서는 다시 안 씀)
_model_used = ("cpu", "int8")


def prepare_cuda_path():
    """pip 로 받은 NVIDIA 라이브러리(nvidia-cublas / nvidia-cudnn) 폴더를 PATH 에 추가.
    ctranslate2 가 GPU 로 돌 때 cublas64_12.dll, cudnn64_9.dll 을 찾도록 도와줍니다."""
    if os.name != "nt":
        return []
    import site
    roots = []
    try:
        roots += site.getsitepackages()
    except Exception:
        pass
    try:
        roots.append(site.getusersitepackages())
    except Exception:
        pass
    roots.append(str(Path(sys.prefix) / "Lib" / "site-packages"))
    dirs = []
    for root in roots:
        nv = Path(root) / "nvidia"
        if not nv.is_dir():
            continue
        for sub in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime", "cuda_runtime_12"):
            for d in (nv / sub / "bin", nv / sub / "lib"):
                if d.is_dir() and str(d) not in dirs:
                    dirs.append(str(d))
    if dirs:
        os.environ["PATH"] = os.pathsep.join(dirs + [os.environ.get("PATH", "")])
        if hasattr(os, "add_dll_directory"):
            for d in dirs:
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
    return dirs


def reset_gpu_cache():
    """GPU 라이브러리를 새로 설치한 뒤 다시 확인하게 함"""
    _cuda_state.clear()
    _gpu_names_cache.clear()
    _encoders_cache.clear()
    _enc_test_cache.clear()
    _GPU_BROKEN.clear()


def cuda_libs_missing():
    """CUDA 가 보이는데도 필요한 DLL(cuBLAS·cuDNN)을 찾지 못했을 때 그 이름들 (v1.4.9)

    윈도우에서 CUDA 장치는 잡히는데 cuBLAS/cuDNN 이 빠져 있으면 음성 인식이
    CPU 로 떨어지면서 이유 없이 느려집니다. 그 이유를 화면에 적어 주려고 확인합니다.
    """
    if os.name != "nt":
        return []
    import glob
    import site
    dirs = []
    try:
        dirs += prepare_cuda_path() or []
    except Exception:
        pass
    for root in (site.getsitepackages() if hasattr(site, "getsitepackages") else []):
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "nvidia/cuda_runtime/bin",
                    "nvidia/cuda_nvrtc/bin"):
            d = os.path.join(root, *sub.split("/"))
            if os.path.isdir(d) and d not in dirs:
                dirs.append(d)
    for d in (os.environ.get("PATH") or "").split(os.pathsep):
        if d and d not in dirs:
            dirs.append(d)
    missing = []
    for name, pats in (("cuBLAS", ("cublas64_*.dll", "cublasLt64_*.dll")),
                       ("cuDNN", ("cudnn_ops*.dll", "cudnn64_*.dll", "cudnn_*.dll"))):
        found = False
        for d in dirs:
            for pat in pats:
                if glob.glob(os.path.join(d, pat)):
                    found = True
                    break
            if found:
                break
        if not found:
            missing.append(name)
    return missing


def cuda_available():
    """CUDA(NVIDIA)로 음성 인식을 돌릴 수 있는지 — 맥은 항상 CPU"""
    if sys.platform == "darwin":
        _cuda_state["cuda"] = False
        return False
    return _cuda_available_impl()


def _cuda_available_impl():
    """ctranslate2 가 CUDA 장치를 볼 수 있는지 (한 번만 확인)"""
    if "cuda" not in _cuda_state:
        ok = False
        try:
            import ctranslate2
            ok = int(ctranslate2.get_cuda_device_count()) > 0
        except Exception:
            ok = False
        if ok:
            prepare_cuda_path()
        _cuda_state["cuda"] = ok
    return _cuda_state["cuda"]


# ---------------------------------------------------------------- PC 성능 자동 판별 (v1.2.3)
# NVIDIA GPU(CUDA)나 Apple Silicon(M4·arm64)이 없는 PC 에서는 무거운 기본값 대신
# 가벼운 값(small · beam 2 · libx264 veryfast)을 자동으로 씁니다.
# 기능을 없애지 않고 '느린 PC 에서도 쓸 만한 속도'만 맞춥니다.
WHISPER_GPU_MODEL = "large-v3-turbo"     # GPU PC 기본값 (정확)
# v1.4.2 — 기본 모델은 GPU 가 없어도 large-v3-turbo (사용자 요청: "기본모델은 터보로")
#   느린 PC 는 beam 만 줄여(2) 속도를 맞춥니다. 작은 모델은 화면에서 직접 고를 수 있습니다.
WHISPER_CPU_MODEL = "large-v3-turbo"
WHISPER_CPU_BEAM_LOW = 2
WHISPER_GPU_BEAM = 5                     # GPU PC 기본값
WHISPER_CPU_BEAM = 2                     # GPU 가 없는 PC — 탐색 폭을 줄여 2~3배 빠르게
CPU_X264_PRESET = "veryfast"             # CPU(libx264) 로 인코딩할 때만 쓰는 preset
AUTO_WORDS = ("", "자동", "auto", "자동(권장)", "자동선택")
_mps_state = {}
_whisper_note = {"done": False}


def mps_available():
    """Apple GPU(Metal)를 쓸 수 있는지 — Apple Silicon(arm64) 맥이면 참.
    인텔 맥이면 torch 의 MPS 가 있으면 참(한 번만 확인)."""
    if not IS_MAC:
        return False
    if "ok" not in _mps_state:
        ok = platform_machine() in ("arm64", "aarch64")
        if not ok:
            try:
                import torch
                ok = bool(torch.backends.mps.is_available())
            except Exception:
                ok = False
        _mps_state["ok"] = ok
    return _mps_state["ok"]


def has_fast_gpu():
    """이 PC 가 GPU 가속(NVIDIA CUDA 또는 Apple Silicon)을 쓸 수 있는지.
    · 윈도우·리눅스 = ctranslate2 가 보는 CUDA 장치
    · 맥 = Apple Silicon(arm64) 또는 Metal(MPS)"""
    if IS_MAC:
        return mps_available()
    return cuda_available()


def whisper_settings(S=None):
    """이 PC 에 맞춘 음성 인식 값 → (모델, beam_size)

    · 설정.ini [자막] 모델 이 비었거나 '자동'이면 → GPU PC = large-v3-turbo · beam 5,
      GPU 가 없는 PC = large-v3-turbo · beam 2
    · 사용자가 화면에서 직접 고른 모델은 **그대로** 씁니다 (v1.4.2)
    · 맥은 "GPU"=Apple Silicon 이라도 faster-whisper 는 CPU 로 돕니다. MLX 가 없으면
      beam 5 로 CPU 를 돌려 크게 느려지므로 CPU 값(beam 2)을 씁니다 (v1.4.4).
    """
    S = S or {}
    gpu = has_fast_gpu()
    if IS_MAC:                      # 맥에서 실제로 GPU 를 쓰는 길은 MLX 뿐
        gpu = mlx_available() and _mode(S.get("가속")) != "cpu"
    raw = str(S.get("모델") or "").strip()
    auto = raw.lower() in AUTO_WORDS
    if auto:
        if gpu:
            return WHISPER_GPU_MODEL, WHISPER_GPU_BEAM
        return WHISPER_CPU_MODEL, WHISPER_CPU_BEAM_LOW
    if IS_MAC and not gpu:
        return raw, WHISPER_CPU_BEAM_LOW
    return raw, WHISPER_GPU_BEAM


def whisper_engine(S=None):
    """지금 실제로 도는 음성 인식 엔진 — 화면 '지금:' 줄과 기록이 같이 씁니다 (v1.4.4)

    예전에는 has_fast_gpu()(맥=Apple Silicon 이면 참)만 보고 'GPU'라고 적어,
    실제로는 CPU(faster-whisper)로 도는 맥에서도 GPU 라고 보여 주었습니다.
    """
    S = S or {}
    model, beam = whisper_settings(S)
    accel = _mode(S.get("가속"))
    if accel == "cpu":
        return {"engine": "cpu", "label": "CPU", "model": model, "beam": beam,
                "beam_text": f"beam {beam}", "reason": "가속을 CPU 로 직접 골랐습니다"}
    if IS_MAC:
        if mlx_available():
            return {"engine": "mlx", "label": "Apple GPU (MLX)", "model": model, "beam": 0,
                    "beam_text": "beam 기본(탐욕)", "reason": ""}
        why = mlx_import_hint()
        return {"engine": "cpu", "label": "CPU", "model": model, "beam": beam,
                "beam_text": f"beam {beam}", "reason": why,
                "hint": "맥용 최신 설치 파일에는 mlx-whisper 가 함께 들어 있습니다"}
    if cuda_available():
        miss = cuda_libs_missing()
        if miss:
            return {"engine": "cpu", "label": "CPU", "model": model, "beam": beam,
                    "beam_text": f"beam {beam}",
                    "reason": (f"CUDA 그래픽카드는 보이지만 {', '.join(miss)} 파일을 찾지 못해 "
                               f"CPU 로 돕니다 — [구성요소 설치]로 GPU 라이브러리를 받으세요"),
                    "gpu": (gpu_names() or [""])[0]}
        return {"engine": "gpu", "label": "GPU (CUDA)", "model": model, "beam": beam,
                "beam_text": f"beam {beam}", "reason": "",
                "gpu": (gpu_names() or [""])[0]}
    has_gpu = bool(gpu_names())
    return {"engine": "cpu", "label": "CPU", "model": model, "beam": beam,
            "beam_text": f"beam {beam}",
            "reason": ("NVIDIA 그래픽카드는 있지만 CUDA 로 쓸 수 없습니다" if has_gpu
                       else "CUDA GPU 가 없습니다"),
            "gpu": (gpu_names() or [""])[0]}


def whisper_note(S=None):
    """음성 인식 값이 '자동'으로 정해졌을 때 한 번만 남기는 안내 줄"""
    eng = whisper_engine(S)
    return (f"음성 인식: {eng['model']} · {eng['beam_text']} ({eng['label']})"
            + (f" — {eng['reason']}" if eng.get("reason") else ""))


def whisper_available():
    """음성 인식을 실제로 돌릴 수 있는지 — faster-whisper 또는 맥 MLX"""
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        pass
    return IS_MAC and mlx_available()


def speech_engine(S=None):
    """지금 고른 음성 엔진의 상태 — Whisper 면 whisper_engine(), Cohere 면 cohere_stt (v1.5.5)"""
    S = S or {}
    if stt.is_cohere(S):
        return stt.engine_note(S)
    return whisper_engine(S)


def speech_available(S=None):
    """지금 고른 엔진으로 실제 인식이 되는지 — Whisper 라이브러리 또는 Cohere 환경"""
    S = S or {}
    if stt.is_cohere(S):
        return stt.check_env()["ok"]
    return whisper_available()


def speech_note(S=None):
    """진행 기록에 한 줄 — '음성 인식: 모델 · beam (GPU)' / '음성 인식: Cohere 2.0 Nano (CPU)'"""
    S = S or {}
    if stt.is_cohere(S):
        eng = stt.engine_note(S)
        return (f"음성 인식: {eng['label']} · {eng['model']} · {eng['beam_text']}"
                + (f" — {eng['reason']}" if eng.get("reason") else ""))
    return whisper_note(S)


def gpu_names():
    """nvidia-smi 로 GPU 이름 목록 (없으면 [])"""
    if "names" not in _gpu_names_cache:
        names = []
        try:
            r = subprocess.run(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True, text=True, creationflags=NOWIN, timeout=8,
            )
            if r.returncode == 0:
                names = [l.strip() for l in r.stdout.splitlines() if l.strip()]
        except Exception:
            names = []
        _gpu_names_cache["names"] = names
    return _gpu_names_cache["names"]


def ffmpeg_has_encoder(ffmpeg, name="h264_nvenc"):
    """ffmpeg -encoders 목록에 해당 인코더가 있는지"""
    if not ffmpeg:
        return False
    key = (str(ffmpeg), name)
    if key not in _encoders_cache:
        ok = False
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-encoders"],
                               capture_output=True, text=True,
                               creationflags=NOWIN, timeout=20)
            text = (r.stdout or "") + (r.stderr or "")
            ok = r.returncode == 0 and name in text
        except Exception:
            ok = False
        _encoders_cache[key] = ok
    return _encoders_cache[key]


def nvenc_works(ffmpeg):
    """목록에만 있고 실제로는 안 되는 경우가 많아, 아주 짧게 한 번 진짜로 인코딩해 봅니다"""
    if not ffmpeg:
        return False
    key = (str(ffmpeg), "h264_nvenc")
    if key not in _enc_test_cache:
        ok = False
        if ffmpeg_has_encoder(ffmpeg, "h264_nvenc"):
            try:
                r = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                     "-i", "color=c=black:s=256x256:d=0.2", "-frames:v", "1",
                     "-c:v", "h264_nvenc", "-f", "null", "-"],
                    capture_output=True, creationflags=NOWIN, timeout=40,
                )
                ok = r.returncode == 0
                if not ok:
                    log("  ※ h264_nvenc 목록은 있지만 실제 인코딩이 안 됩니다 — libx264 를 씁니다.")
            except Exception as e:
                ok = False
                log(f"  ※ h264_nvenc 확인 실패 — libx264 를 씁니다: {e}")
        _enc_test_cache[key] = ok
    return _enc_test_cache[key]


def whisper_attempts(S=None):
    """(장치, 정밀도) 시도 순서 — 앞에서부터 시도하고 실패하면 다음으로"""
    S = S or {}
    prec = (S.get("GPU정밀도") or "float16").strip() or "float16"
    mode = _mode(S.get("가속"))
    cpu = [("cpu", "int8")]
    if mode == "cpu" or not cuda_available():
        return cpu
    out = [("cuda", prec)]
    if prec != "int8_float16":
        out.append(("cuda", "int8_float16"))
    return out + cpu


# ---------------------------------------------------------------- 맥 MLX 음성 인식
# 맥(Apple Silicon)은 ctranslate2 가 Metal 을 쓰지 못해 faster-whisper 는 CPU(int8)로 돕니다.
# mlx-whisper 가 깔려 있으면 Apple GPU(MLX)로 훨씬 빠르게 돌릴 수 있어 먼저 시도합니다.
# (없거나 실패하면 지금처럼 faster-whisper CPU int8 로 그대로 돌아갑니다)
MLX_MODELS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
}
_mlx_state = {}

# 맥 Apple GPU(MLX) 모델은 faster-whisper 모델과 다른 저장소를 씁니다 (v1.4.4)
MLX_MB = {"tiny": 75, "base": 145, "small": 480, "medium": 1500,
          "large-v3-turbo": 1600, "large-v3": 3000}
MLX_IMPORT_ERROR = [""]          # mlx-whisper 를 못 불러온 이유 (진행 기록·화면에 보임)


def mlx_repo(name):
    """모델 이름 → MLX Hugging Face 저장소"""
    n = str(name or "").strip()
    if "/" in n:
        return n
    return MLX_MODELS.get(n, MLX_MODELS["large-v3-turbo"])


def _hf_repo_dir(repo):
    """Hugging Face 캐시 안의 models--저장소 폴더"""
    try:
        from huggingface_hub import constants
        cache = Path(constants.HF_HUB_CACHE)
    except Exception:
        cache = hf_cache_dir()
    return Path(cache) / ("models--" + str(repo).replace("/", "--"))


def mlx_model_cached(name):
    """Apple GPU(MLX) 모델을 지금 바로 쓸 수 있는지"""
    if sys.platform != "darwin":
        return False
    repo = mlx_repo(name)
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=repo, local_files_only=True)
        return True
    except Exception:
        pass
    folder = _hf_repo_dir(repo)
    snaps = folder / "snapshots"
    if not snaps.is_dir():
        return False
    for d in snaps.iterdir():
        if not d.is_dir() or not (d / "config.json").is_file():
            continue
        for p in d.rglob("*"):
            try:
                if p.is_file() and p.suffix in (".safetensors", ".npz", ".bin") \
                        and p.stat().st_size > 100000:
                    return True
            except OSError:
                continue
    return False


def mlx_model_downloaded_mb(name):
    """Apple GPU 모델로 지금까지 받은 양(MB)"""
    folder = _hf_repo_dir(mlx_repo(name))
    if not folder.is_dir():
        return 0
    total = 0
    for p in folder.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return int(total / 1048576)


def download_mlx_model(name, on_progress=None, should_stop=None):
    """Apple GPU(MLX) 모델 내려받기 — 진행 상황을 on_progress(mb) 로 알립니다."""
    repo = mlx_repo(name)
    if mlx_model_cached(name):
        return repo
    import threading
    stop = threading.Event()

    def watch():
        last = -1
        while not stop.is_set():
            mb = mlx_model_downloaded_mb(name)
            if mb != last:
                last = mb
                if on_progress:
                    try:
                        on_progress(mb)
                    except Exception:
                        pass
            stop.wait(0.7)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=repo)
    finally:
        stop.set()
        if on_progress:
            try:
                on_progress(mlx_model_downloaded_mb(name))
            except Exception:
                pass
    if should_stop and should_stop():
        raise RuntimeError("사용자가 취소했습니다")
    if not mlx_model_cached(name):
        raise RuntimeError("모델을 받았지만 폴더에서 찾지 못했습니다 — 인터넷 연결을 확인해 주세요.")
    return repo


def mlx_available():
    """맥(Apple Silicon)에서 MLX 음성 인식을 쓸 수 있는지 (없으면 CPU)

    v1.4.4 — 왜 못 쓰는지(설치 안 됨·라이브러리 오류)를 MLX_IMPORT_ERROR 에 남겨
             화면·진행 기록에 솔직히 보여 줍니다.
    """
    if sys.platform != "darwin":
        return False
    if "ok" not in _mlx_state:
        try:
            import mlx_whisper  # noqa: F401
            _mlx_state["ok"] = True
            MLX_IMPORT_ERROR[0] = ""
        except Exception as e:
            _mlx_state["ok"] = False
            MLX_IMPORT_ERROR[0] = f"{type(e).__name__}: {e}"
    return _mlx_state["ok"]


def mlx_import_hint():
    """MLX 를 못 쓰는 이유를 사람이 읽는 한 줄로 (씀 수 있으면 빈 글자)"""
    if mlx_available():
        return ""
    err = MLX_IMPORT_ERROR[0]
    if not err:
        return "mlx-whisper 가 설치되어 있지 않습니다"
    return f"mlx-whisper 를 불러오지 못했습니다 ({err})"


def mlx_model_name(name):
    """faster-whisper 모델 이름(small·large-v3-turbo…) → MLX 모델 이름
    (모르는 이름이면 경로를 그대로 믿고 넘김)"""
    n = str(name or "").strip()
    if n in MLX_MODELS:
        return MLX_MODELS[n]
    if "/" in n:                      # Hugging Face 저장소 이름을 직접 적은 때
        return n
    return MLX_MODELS["large-v3-turbo"]


def transcribe_mlx(audio, S, name=None, start=0.0, dur=None, beam=None):
    """Apple GPU(MLX) 음성 인식 — 성공하면 단어 목록, 실패하면 None(→ faster-whisper 로 넘어감)

    audio : WAV 경로 또는 이미 읽은 numpy 배열. start·dur 를 주면 그 구간만 씁니다.
    v1.4.4 — 미리 뽑아 둔 whole.wav 가 있어도 MLX 로 돌도록 고침(예전에는 그 경우
             늘 faster-whisper CPU 로 빠져 M4 에서 13분 영상이 5분씩 걸렸습니다).
    """
    try:
        import mlx_whisper
    except Exception as e:
        MLX_IMPORT_ERROR[0] = f"{type(e).__name__}: {e}"
        return None
    name = mlx_model_name(name or S.get("모델") or whisper_settings(S)[0])
    source = audio
    if isinstance(audio, (str, Path)):
        if start or dur:
            source = read_wav_audio(audio, start, dur)
            if source is None or getattr(source, "size", 0) == 0:
                return None
        else:
            source = str(audio)
    try:
        log(f"  음성 인식 중... (Apple GPU MLX · {name.rsplit('/', 1)[-1]}"
            + (f" · beam {beam}" if beam else "") + ")")
        t0 = time.time()
        _prompt = str(S.get("초기프롬프트") or "").strip()[:800]
        opts = {"path_or_hf_repo": name, "language": (S.get("언어") or None),
                "word_timestamps": True}
        if _prompt:
            opts["initial_prompt"] = _prompt
        if beam:
            opts["beam_size"] = int(beam)
        try:
            res = mlx_whisper.transcribe(source, **opts)
        except TypeError:                 # 이 판의 mlx-whisper 가 beam_size 를 안 받으면 빼고
            opts.pop("beam_size", None)
            res = mlx_whisper.transcribe(source, **opts)
        words = []
        for seg in (res.get("segments") or []):
            ws = seg.get("words") or []
            if ws:
                for w in ws:
                    words.append((float(w.get("start", seg.get("start", 0.0))),
                                  float(w.get("end", seg.get("end", 0.0))),
                                  str(w.get("word", ""))))
            elif str(seg.get("text", "")).strip():
                words.append((float(seg.get("start", 0.0)), float(seg.get("end", 0.0)),
                              str(seg["text"])))
        log(f"  음성 인식 완료 ({time.time() - t0:.0f}초, Apple GPU MLX)")
        return words
    except Exception as e:
        log(f"  ※ MLX 음성 인식 실패 — CPU 로 이어서 합니다: {e}")
        return None


def videotoolbox_works(ffmpeg):
    """맥(macOS)의 h264_videotoolbox 로 실제 인코딩이 되는지 아주 짧게 확인"""
    if not ffmpeg:
        return False
    key = (str(ffmpeg), "h264_videotoolbox")
    if key not in _enc_test_cache:
        ok = False
        if ffmpeg_has_encoder(ffmpeg, "h264_videotoolbox"):
            try:
                r = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                     "-i", "color=c=black:s=256x256:d=0.2", "-frames:v", "1",
                     "-c:v", "h264_videotoolbox", "-f", "null", "-"],
                    capture_output=True, creationflags=NOWIN, timeout=40)
                ok = r.returncode == 0
                if not ok:
                    log("  ※ h264_videotoolbox 목록은 있지만 실제 인코딩이 안 됩니다 — libx264 를 씁니다.")
            except Exception as e:
                ok = False
                log(f"  ※ h264_videotoolbox 확인 실패 — libx264 를 씁니다: {e}")
        _enc_test_cache[key] = ok
    return _enc_test_cache[key]


def _hw_encoder_works(ffmpeg, name):
    """GPU 인코더 하나를 아주 짧게 실제로 인코딩해 봅니다 (v2.2.0 — qsv·amf 공용)"""
    if not ffmpeg:
        return False
    key = (str(ffmpeg), name)
    if key not in _enc_test_cache:
        ok = False
        if ffmpeg_has_encoder(ffmpeg, name):
            try:
                r = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                     "-i", "color=c=black:s=256x256:d=0.2", "-frames:v", "1",
                     "-c:v", name, "-f", "null", "-"],
                    capture_output=True, creationflags=NOWIN, timeout=40,
                )
                ok = r.returncode == 0
                if not ok:
                    log(f"  ※ {name} 목록은 있지만 실제 인코딩이 안 됩니다 — 다음 인코더를 봅니다.")
            except Exception as e:
                ok = False
                log(f"  ※ {name} 확인 실패 — 다음 인코더를 봅니다: {e}")
        _enc_test_cache[key] = ok
    return _enc_test_cache[key]


def qsv_works(ffmpeg):
    """인텔 내장 GPU의 h264_qsv 로 실제 인코딩이 되는지 (v2.2.0)"""
    return _hw_encoder_works(ffmpeg, "h264_qsv")


def amf_works(ffmpeg):
    """AMD GPU의 h264_amf 로 실제 인코딩이 되는지 (v2.2.0)"""
    return _hw_encoder_works(ffmpeg, "h264_amf")


def video_encoder(ffmpeg, S=None):
    """이번 작업에 쓸 영상 인코더
    윈도우 = h264_nvenc(NVIDIA) → h264_qsv(인텔 내장) → h264_amf(AMD) / 맥 = h264_videotoolbox / 안 되면 libx264"""
    global _nvenc_broken
    S = S or {}
    if _mode(S.get("영상인코더")) == "cpu":
        return "libx264"
    if sys.platform == "darwin":
        return "h264_videotoolbox" if videotoolbox_works(ffmpeg) else "libx264"
    if not _nvenc_broken and "h264_nvenc" not in _GPU_BROKEN and nvenc_works(ffmpeg):
        return "h264_nvenc"
    if "h264_qsv" not in _GPU_BROKEN and qsv_works(ffmpeg):
        return "h264_qsv"
    if "h264_amf" not in _GPU_BROKEN and amf_works(ffmpeg):
        return "h264_amf"
    return "libx264"


def encoder_label(name):
    """기록에 쓰는 인코더 이름"""
    return {"h264_nvenc": "GPU h264_nvenc (NVIDIA)",
            "h264_videotoolbox": "GPU h264_videotoolbox (Mac)",
            "h264_qsv": "GPU h264_qsv (인텔 내장)",
            "h264_amf": "GPU h264_amf (AMD)",
            "libx264": "CPU libx264"}.get(str(name), str(name))


def gpu_status(ffmpeg=None, S=None):
    """지금 이 PC가 GPU로 도는지 CPU로 도는지 한눈에 보여 줄 정보"""
    S = S or load_settings()
    if sys.platform == "darwin":
        return _mac_status(ffmpeg, S)
    cuda = cuda_available()
    names = gpu_names()
    whisper = "cuda" if (cuda and _mode(S.get("가속")) != "cpu") else "cpu"
    encoder = video_encoder(ffmpeg, S) if ffmpeg else "libx264"
    prec = (S.get("GPU정밀도") or "float16").strip() or "float16"
    dev = names[0] if names else ("CUDA 장치" if cuda else "NVIDIA GPU 없음")
    enc_short = {"h264_nvenc": "nvenc", "h264_qsv": "qsv(인텔)",
                 "h264_amf": "amf(AMD)"}.get(encoder, "libx264")
    parts = [(dev if names or cuda else "NVIDIA GPU 없음"),
             (f"음성 {whisper}" + (f"({prec})" if whisper == "cuda" else "(int8)")),
             ("인코딩 " + enc_short)]
    accelerated = whisper == "cuda" or encoder != "libx264"
    head = "GPU 가속" if accelerated else "CPU 모드"
    if not accelerated and names:
        note = "NVIDIA GPU는 있지만 CUDA 라이브러리가 없어 CPU로 돕니다 — [구성요소 설치]에서 GPU 라이브러리를 받을 수 있어요."
    elif not accelerated:
        note = "GPU 인코더(NVIDIA nvenc·인텔 qsv·AMD amf)를 찾지 못해 CPU로 돕니다."
    elif whisper != "cuda":
        note = "영상 인코딩만 GPU를 씁니다. 음성 인식은 설정의 '가속'을 GPU로 바꾸면 빨라집니다."
    else:
        note = "음성 인식과 영상 인코딩을 모두 GPU로 처리합니다."
    return {"cuda": cuda, "names": names, "whisper": whisper, "encoder": encoder,
            "compute": prec if whisper == "cuda" else "int8",
            "accelerated": accelerated, "head": head, "note": note,
            "summary": f"{head} · " + " · ".join(parts)}


def _mac_status(ffmpeg=None, S=None):
    """맥 — 음성 인식은 Apple GPU(MLX, 있으면) 아니면 CPU(int8),
    영상 인코딩은 Apple GPU(VideoToolbox)가 되면 그것을 씁니다."""
    encoder = video_encoder(ffmpeg, S) if ffmpeg else "libx264"
    machine = platform_machine()
    chip = "Apple Silicon (arm64)" if machine in ("arm64", "aarch64") else f"Mac ({machine or 'Intel'})"
    use_gpu = _mode(S.get("가속")) != "cpu"
    mlx = use_gpu and mlx_available()
    whisper = "mlx" if mlx else "cpu"
    accelerated = encoder == "h264_videotoolbox" or mlx
    head = "GPU 가속" if accelerated else "CPU 모드"
    if mlx:
        note = ("음성 인식은 Apple GPU(MLX)로, 영상 인코딩은 "
                + ("Apple GPU(VideoToolbox)로 합니다." if encoder == "h264_videotoolbox"
                   else "CPU(libx264)로 합니다 — ffmpeg 에 h264_videotoolbox 가 없습니다."))
    elif encoder == "h264_videotoolbox":
        note = ("영상 인코딩은 Apple GPU(VideoToolbox)로 합니다. 음성 인식은 CPU(int8)입니다."
                " (터미널에서 pip install mlx-whisper 하면 Apple GPU(MLX)로 더 빨라집니다)")
    else:
        note = ("영상 인코딩도 CPU(libx264)로 합니다 — ffmpeg 에 h264_videotoolbox 가 없거나 막혀 있습니다."
                " (ffmpeg 는 프로그램에 들어 있거나 Homebrew 것으로 씁니다)")
    return {"cuda": False, "names": [chip], "whisper": whisper, "encoder": encoder,
            "compute": "mlx" if mlx else "int8",
            "accelerated": accelerated, "head": head, "note": note,
            "summary": f"{head} · {chip} · 음성 {whisper}"
                       f"({('mlx' if mlx else 'int8')}) · 인코딩 {encoder_label(encoder)}"}


def platform_machine():
    try:
        import platform as _p
        return _p.machine()
    except Exception:
        return ""


# ---------------------------------------------------------------- 도구
def fallback_dirs():
    """설치 폴더에 쓸 수 없을 때 쓰는 대체 폴더 (v2.0.3)

    `C:\\Program Files\\...` 처럼 쓰기 권한이 없는 곳에 설치된 경우가 있어,
    ffmpeg·얼굴 모델은 아래 폴더에도 놓을 수 있게 합니다.
      · %LOCALAPPDATA%\\Shortmaker  · %TEMP%\\Shortmaker  · ~/.shortmaker
    """
    out = []
    try:
        local = os.environ.get("LOCALAPPDATA")
        if local:
            out.append(Path(local) / "Shortmaker")
    except Exception:
        pass
    try:
        out.append(Path(tempfile.gettempdir()) / "Shortmaker")
    except Exception:
        pass
    try:
        out.append(Path.home() / ".shortmaker")
    except Exception:
        pass
    keep = []
    for p in out:
        try:
            if p != BASE and p not in keep:
                keep.append(p)
        except Exception:
            continue
    return keep


def writable_dir(path):
    """그 폴더에 실제로 쓸 수 있는지 (없으면 만들어 보고) — v2.0.3"""
    try:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".쓰기확인"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


def find_tool(name):
    """ffmpeg·ffprobe 를 찾습니다.
    맥 .app 은 Finder 로 열면 터미널의 PATH 를 물려받지 못해 Homebrew ffmpeg
    (/opt/homebrew/bin)를 못 찾는 일이 흔합니다. 그래서
      1) 꾸러미에 함께 넣은 것(bin/) → 2) PATH → 3) ffmpeg 폴더 → 4) Homebrew·MacPorts
    순서로 찾습니다. 꾸러미 안에 넣어 두면 맥에서는 따로 설치할 것이 없습니다."""
    bundled = [RES / "bin" / name, RES / "bin" / f"{name}.exe",
               RES / "ffmpeg" / name, RES / "ffmpeg" / f"{name}.exe"]
    for c in bundled:
        if c.exists():
            return str(c)
    p = shutil.which(name)
    if p:
        return p
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [
        BASE / "ffmpeg" / f"{name}.exe",      # 처음 실행 때 자동으로 받은 것
        BASE / "ffmpeg" / name,               # 맥·리눅스에서 처음 실행 때 받은 것
        local / "Microsoft" / "WinGet" / "Links" / f"{name}.exe",
        BASE / f"{name}.exe",
        # v2.0.3 — 쓰기 권한이 없는 설치 폴더 대신 쓰는 대체 폴더
        *[d / "ffmpeg" / f"{name}.exe" for d in fallback_dirs()],
        *[d / "ffmpeg" / name for d in fallback_dirs()],
        Path(r"C:\ffmpeg\bin") / f"{name}.exe",
        # 맥 — Homebrew(애플 실리콘 / 인텔), MacPorts
        Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name,
        Path("/opt/local/bin") / name,
    ]
    pkgs = local / "Microsoft" / "WinGet" / "Packages"
    if pkgs.exists():
        candidates += list(pkgs.glob(f"Gyan.FFmpeg*/**/bin/{name}.exe"))
    for c in candidates:
        if c.exists():
            return str(c)
    return None


# ---------------------------------------------------------------- 유튜브 링크 → 파일
YOUTUBE_DIRNAME = "유튜브"          # '입력/유튜브' 폴더에 받습니다
YOUTUBE_MAX_HEIGHT = 1080         # 쇼츠로 쓰기 좋은 1080p 이하
YOUTUBE_MAX_NAME = 70             # 파일 이름 뼈대 길이
# 유튜브가 '로봇이 아님을 확인'하라고 할 때 — 브라우저 로그인 정보로 다시 시도한다
BOT_CHECK_HINTS = ("sign in to confirm", "not a bot", "confirm you’re not a bot",
                   "confirm you're not a bot", "cookies for the authentication")
YT_HOSTS = ("youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
            "youtube-nocookie.com", "www.youtube-nocookie.com")
_BAD_FILE_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_WIN_RESERVED = ({"con", "prn", "aux", "nul"}
                 | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)})


def ytdlp_available():
    """유튜브 다운로드 도구(yt-dlp 파이썬 패키지)가 깔려 있는지"""
    importlib.invalidate_caches()
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        return False


def ytdlp_version():
    try:
        import yt_dlp
        return str(getattr(getattr(yt_dlp, "version", None), "__version__", "") or "")
    except Exception:
        return ""


def normalize_youtube_url(url):
    """'youtu.be/xxx' 처럼 http 를 빼고 붙여넣어도 받아들이게"""
    u = str(url or "").strip()
    if u and not re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
        u = "https://" + u
    return u


def youtube_url_ok(url):
    """유튜브 주소인지 (일반 영상·쇼츠·live·youtu.be 모두)"""
    u = normalize_youtube_url(url)
    if not u or any(c.isspace() for c in u):
        return False
    try:
        host = urlparse(u).netloc.lower().split(":")[0]
    except Exception:
        return False
    if host.startswith("www.") and host not in YT_HOSTS:
        host = host[4:]
    return host in YT_HOSTS


def youtube_video_id(url):
    """주소에서 영상 id 만 (watch?v=ID · youtu.be/ID · /shorts/ID · /live/ID · /embed/ID)"""
    u = normalize_youtube_url(url)
    try:
        parts = urlparse(u)
    except Exception:
        return ""
    host = parts.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if host == "youtu.be":
        return parts.path.strip("/").split("/")[0]
    q = parse_qs(parts.query)
    if q.get("v"):
        return str(q["v"][0])
    bits = [b for b in parts.path.split("/") if b]
    if len(bits) >= 2 and bits[0] in ("shorts", "live", "embed", "v"):
        return bits[1]
    return ""


def safe_file_stem(name, maxlen=YOUTUBE_MAX_NAME):
    """윈도우에서 못 쓰는 글자를 _ 로 바꾸고 길이를 줄인 파일 이름 뼈대"""
    s = _BAD_FILE_CHARS.sub("_", str(name or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = s[:maxlen].strip(" .")
    if not s:
        s = "youtube"
    if s.lower().split(".")[0] in _WIN_RESERVED:
        s = "_" + s
    return s


def download_dir(base=None, folder=None):
    """유튜브에서 받은 영상을 두는 폴더 (기본 '입력/유튜브' · folder를 주면 그 폴더)"""
    if folder:
        d = Path(folder)
        d.mkdir(parents=True, exist_ok=True)
        return d
    root = Path(base) if base else 입력
    d = root / YOUTUBE_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    return d


class _SilentLogger:
    """yt-dlp 가 콘솔에 쓰지 않게 — 마지막 경고만 남겨 오류 안내에 쓴다"""

    def __init__(self):
        self.last = ""

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        self.last = str(msg)

    def error(self, msg):
        self.last = str(msg)


def human_size(n):
    """바이트 → '12.3MB'"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024.0
    return "?"


def youtube_download_opts(out_dir, ffmpeg=None, max_height=YOUTUBE_MAX_HEIGHT, progress_hook=None,
                          cookies_from=None):
    """yt-dlp 에 넘길 설정 — 테스트에서도 그대로 확인할 수 있게 따로 둔다"""
    out = Path(out_dir)
    opts = {
        # mp4(H.264)+m4a 를 먼저, 없으면 mp4 한 파일, 그다음은 아무 형식
        "format": (f"bv*[ext=mp4][height<={max_height}]+ba[ext=m4a]/"
                   f"b[ext=mp4][height<={max_height}]/"
                   f"bv*[height<={max_height}]+ba/b[height<={max_height}]/"
                   f"bv*+ba/b"),
        "outtmpl": str(out / f"%(title).{YOUTUBE_MAX_NAME}s [%(id)s].%(ext)s"),
        "merge_output_format": "mp4",
        "windowsfilenames": True,          # 윈도우에서 못 쓰는 글자 · 예약 이름을 알아서 피함
        "noplaylist": True,                # 재생목록 주소여도 이 영상 하나만
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "concurrent_fragment_downloads": 4,
        "retries": 3,
        "socket_timeout": 30,
        "progress_hooks": [progress_hook] if progress_hook else [],
    }
    if ffmpeg:
        p = Path(ffmpeg)
        opts["ffmpeg_location"] = str(p.parent if p.is_file() else p)
    if cookies_from:
        opts["cookiesfrombrowser"] = (str(cookies_from),)
    return opts


def _downloaded_path(ydl, info):
    """yt-dlp 가 실제로 만든 파일 경로 (병합이 끝난 mp4)"""
    info = info if isinstance(info, dict) else {}
    cands = []
    for item in info.get("requested_downloads") or []:
        if isinstance(item, dict) and item.get("filepath"):
            cands.append(str(item["filepath"]))
    for key in ("filepath", "_filename"):
        if info.get(key):
            cands.append(str(info[key]))
    if not cands:
        try:
            cands.append(str(ydl.prepare_filename(info)))
        except Exception:
            pass
    found = [Path(c) for c in cands if Path(c).is_file()]
    ordered = []
    for p in found:                        # 병합이 끝난 mp4 를 먼저
        if p.suffix.lower() == ".mp4":
            ordered.insert(0, p)
            continue
        sib = p.with_suffix(".mp4")
        if sib.is_file():
            ordered.insert(0, sib)
        ordered.append(p)
    if ordered:
        return str(ordered[0])
    for c in cands:                        # 병합하며 확장자가 바뀐 경우
        p = Path(c)
        for ext in (".mp4", ".mkv", ".webm"):
            q = p.with_suffix(ext)
            if q.is_file():
                return str(q)
    return ""


def download_youtube(url, out_dir=None, ffmpeg=None, max_height=YOUTUBE_MAX_HEIGHT,
                     progress=None, ydl_factory=None, logger=None):
    """유튜브 주소 → mp4(1080p 이하)로 내려받기.

    돌려주는 값: {'ok': bool, 'path': 실제 파일, 'title': 영상 제목,
                  'id': 영상 id, 'error': 실패 이유}
    progress(dict) 로 진행을 알린다 —
      {'status': 'downloading' | 'processing' | 'done' | 'error',
       'percent': 0~100, 'done': 받은 바이트, 'total': 전체 바이트,
       'speed': 초당 바이트, 'eta': 남은 초, 'msg': 안내, 'title': 제목}
    ydl_factory 는 테스트에서 가짜 다운로더를 넣기 위한 자리(기본 yt_dlp.YoutubeDL).
    """
    def send(**kw):
        if not progress:
            return
        try:
            progress(kw)
        except Exception:
            pass

    raw = str(url or "").strip()
    if not youtube_url_ok(raw):
        res = {"ok": False, "path": "", "title": "", "id": "",
               "error": "유튜브 주소가 아닙니다. (예: https://youtu.be/abcd1234)"}
        send(status="error", msg=res["error"])
        return res
    target = normalize_youtube_url(raw)
    out = Path(out_dir) if out_dir else download_dir()
    try:
        out.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        res = {"ok": False, "path": "", "title": "", "id": "",
               "error": f"저장 폴더를 만들지 못했습니다: {e}"}
        send(status="error", msg=res["error"])
        return res
    slog = logger or _SilentLogger()

    def hook(d):
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = int(done * 100 / total) if total else 0
            send(status="downloading", percent=max(0, min(99, pct)), done=done, total=total,
                 speed=d.get("speed") or 0, eta=d.get("eta"))
        elif st == "finished":
            send(status="processing", percent=100,
                 done=d.get("total_bytes") or 0, total=d.get("total_bytes") or 0,
                 msg="받기 끝 — mp4 로 마무리하는 중")

    if ydl_factory is None:
        if not ytdlp_available():
            res = {"ok": False, "path": "", "title": "", "id": "",
                   "error": "유튜브 다운로드 도구(yt-dlp)가 없습니다. [구성요소 설치]로 먼저 받아 주세요."}
            send(status="error", msg=res["error"])
            return res
        import yt_dlp
        ydl_factory = yt_dlp.YoutubeDL

    def attempt(cookies_from=None, label=""):
        """한 번 받아 보기 — (성공 dict) 또는 (실패 dict)"""
        opts = youtube_download_opts(out, ffmpeg, max_height, hook, cookies_from)
        opts["logger"] = slog
        ydl = None
        try:
            ydl = ydl_factory(opts)
            info = ydl.extract_info(target, download=True) or {}
            if info.get("_type") == "playlist":
                entries = [e for e in (info.get("entries") or []) if e]
                info = entries[0] if entries else {}
            title = str(info.get("title") or "")
            vid = str(info.get("id") or "") or youtube_video_id(target)
            path = _downloaded_path(ydl, info)
            if not path:
                msg = slog.last or "받은 파일을 찾지 못했습니다."
                return {"ok": False, "path": "", "title": title, "id": vid, "error": msg}
            send(status="done", percent=100, msg=path, title=title)
            return {"ok": True, "path": path, "title": title, "id": vid, "error": ""}
        except Exception as e:
            text = str(e).strip()
            msg = text.splitlines()[-1] if text else (slog.last or "알 수 없는 오류")
            msg = re.sub(r"^ERROR:\s*", "", msg).strip() or (slog.last or "알 수 없는 오류")
            return {"ok": False, "path": "", "title": "", "id": youtube_video_id(target),
                    "error": msg[:300], "label": label}
        finally:
            try:
                if ydl is not None:
                    ydl.close()
            except Exception:
                pass

    first = attempt()
    if first.get("ok"):
        return first
    # 유튜브가 '로봇이 아님을 확인'하라고 하면 — 이 PC 브라우저에 로그인된 유튜브 정보로 한 번 더
    if any(h in str(first.get("error", "")).lower() for h in BOT_CHECK_HINTS):
        for browser, name in (("chrome", "크롬"), ("edge", "엣지")):
            send(status="processing", percent=0,
                 msg=f"유튜브가 로봇 확인을 요구합니다 — {name}에 로그인된 유튜브 정보로 다시 시도합니다")
            log(f"유튜브 로봇 확인 → {name} 브라우저 로그인 정보로 다시 시도")
            again = attempt(browser, name)
            if again.get("ok"):
                return again
            first = again
    send(status="error", msg=str(first.get("error") or ""))
    return first


# ---------------------------------------------------------------- 시간 파일
# 시간 표기: 3:10 / 1:05:00 / 190 / 3분10초 / 3분 / 40초 / 1시간5분 / 1시간 5분 10초
#   v1.3.2 — 콜론 없이 숫자만 적어도 분·초로 알아듣습니다.
#     45 → 00:45(초) · 530 → 05:30 · 1020 → 10:20 · 102030 → 10:20:30
_COLON = r"\d+(?::\d{1,2}){1,2}(?:\.\d+)?"
_KOR = r"(?:\d+\s*시간)?\s*(?:\d+\s*분)?\s*(?:\d+(?:\.\d+)?\s*초)?"
_PLAIN = r"\d+(?:\.\d+)?"
TIME_RE = rf"(?:{_COLON}|{_KOR}|{_PLAIN})"
LINE_RE = re.compile(
    rf"^(?P<a>{TIME_RE})\s*(?:[-~〜–—]\s*(?P<b>{TIME_RE}))?(?:\s+(?P<t>.*))?$"
)


def parse_plain_digits(s):
    """콜론 없는 숫자만 → 초 (v1.3.2)

    · 1~2자리  '45' → 45초 · '30' → 30초
    · 3~4자리  '530' → 5분 30초 · '1020' → 10분 20초
    · 5~6자리  '102030' → 10시 20분 30초
    · 그보다 길면 예전처럼 초로 봅니다
    """
    d = re.sub(r"\D", "", str(s or ""))
    n = len(d)
    if not d:
        raise ValueError(f"시간 형식 오류: '{s}'")
    if n <= 2:
        return float(int(d))
    if n <= 4:
        m, sec = int(d[:-2]), int(d[-2:])
        if sec < 60:                        # 5:30 · 10:20 — 뒤 두 자리가 초
            return float(m * 60 + sec)
        return float(d)                     # '190' 처럼 초 자리가 60을 넘으면 그냥 초로
    if n <= 6:
        h, m, sec = int(d[:-4]), int(d[-4:-2]), int(d[-2:])
        if m < 60 and sec < 60:             # 10:20:30
            return float(h * 3600 + m * 60 + sec)
        return float(d)
    return float(d)


def fmt_plain_digits(sec):
    """초 → '10:20' (콜론 없는 숫자 규칙으로 다시 적을 수 있는 모양)"""
    return fmt_time(sec)


def parse_time(s):
    """'190', '3:10', '1:05:00', '3분10초', '1시간 5분' -> 초

    v1.3.2 — 콜론도 단위도 없는 숫자만 있으면 자리수로 분·초를 알아듣습니다
      '45' → 45초 · '530' → 5분 30초 · '1020' → 10분 20초 · '102030' → 10:20:30
    """
    s = s.strip().replace(",", "")
    s = re.sub(r"\s+", " ", s).rstrip(" .;,").strip()   # '1020.'·'1,020' 도 받아 줌
    if re.fullmatch(_COLON, s):
        sec = 0.0
        for part in s.split(":"):
            sec = sec * 60 + float(part)
        return sec
    if re.fullmatch(r"\d+", s):
        return parse_plain_digits(s)
    if re.fullmatch(_PLAIN, s):
        return float(s)
    m = re.fullmatch(r"(?:(\d+)\s*시간)?\s*(?:(\d+)\s*분)?\s*(?:(\d+(?:\.\d+)?)\s*초)?", s)
    if m and any(m.groups()):
        h, mi, se = (float(g) if g else 0.0 for g in m.groups())
        return h * 3600 + mi * 60 + se
    raise ValueError(f"시간 형식 오류: '{s}'")


def fmt_time(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_time_file(path, default_len):
    return parse_commands(path.read_text(encoding="utf-8-sig", errors="ignore"), default_len)


def parse_commands(text, default_len):
    """'30:20-30:50 제목' 형식의 여러 줄 -> [(시작초, 길이초, 제목), ...]"""
    jobs = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = LINE_RE.match(line)
        if not m or not m.group("a").strip():
            raise ValueError(
                f"{n}번째 줄을 이해할 수 없습니다: '{line}'\n\n"
                "이렇게 적어 주세요:\n  3:10-3:40 제목\n  3분10초~3분40초 제목\n"
                "(시간과 제목 사이는 한 칸 띄우기)")
        start = parse_time(m.group("a"))
        if m.group("b"):
            end = parse_time(m.group("b"))
            if end <= start:
                raise ValueError(f"{n}번째 줄: 끝 시간이 시작 시간보다 빠릅니다.")
            dur = end - start
        else:
            dur = default_len
        title = (m.group("t") or "").strip().strip("'\"‘’“”").strip()
        jobs.append((start, dur, title))
    if not jobs:
        raise ValueError("시간 파일에 시간이 적혀 있지 않습니다.")
    return jobs


_dur_cache = {}
_fps_cache = {}


def video_duration(ffprobe, video):
    """영상 길이(초) — 같은 파일이면 ffprobe 를 다시 띄우지 않습니다"""
    if not video:
        return None
    key = _file_key(video)
    if key is not None and key in _dur_cache:
        return _dur_cache[key]
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(video)],
            capture_output=True, text=True, check=True, creationflags=NOWIN,
        ).stdout.strip()
        dur = float(out)
    except Exception as e:
        log(f"  ※ 영상 길이를 읽지 못했습니다 ({Path(str(video)).name}): {e}")
        return None
    if key is not None:
        if len(_dur_cache) > 64:
            _dur_cache.clear()
        _dur_cache[key] = dur
    return dur


def video_fps(ffprobe, video, default=30.0):
    """영상의 실제 프레임 수(fps) — 기사 구간 앞뒤 15프레임 여유를 초로 바꿀 때 씁니다 (v1.4.9)

    '30000/1001' 같은 표기도 숫자로 풀어 줍니다. 읽지 못하면 30fps 로 봅니다.
    """
    if not video:
        return float(default)
    key = _file_key(video)
    if key is not None and key in _fps_cache:
        return _fps_cache[key]
    fps = 0.0
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate,avg_frame_rate",
             "-of", "default=nw=1:nk=1", str(video)],
            capture_output=True, text=True, check=True, creationflags=NOWIN,
        ).stdout.split()
        vals = []
        for raw in out:
            try:
                a, _, b = str(raw).partition("/")
                v = float(a) / float(b) if b else float(a)
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            if 1.0 <= v <= 240.0:
                vals.append(v)
        fps = vals[0] if vals else 0.0
    except Exception:
        fps = 0.0
    if fps <= 0.0:
        fps = float(default)
    if key is not None:
        if len(_fps_cache) > 64:
            _fps_cache.clear()
        _fps_cache[key] = fps
    return fps


# ---------------------------------------------------------------- 배경
def find_background(S, quiet=True):
    """배경 사진 경로 — 설정.ini 배경이미지 > 배경/배경.png·배경.jpg… > 없음
    화면모드가 image 일 때만 화면 바탕으로 깔린다."""
    raw = (S or {}).get("배경이미지")
    if raw:
        p = resolve(raw)
        if p and Path(p).is_file():
            return Path(p)
        if not quiet:
            log(f"  배경 사진을 찾을 수 없습니다: {raw}")
    for e in IMAGE_EXT:
        c = 배경폴더 / f"배경{e}"
        if c.is_file():
            return c
    return None


def find_images(S):
    """(상단, 하단1, 하단2) 이미지 경로. 설정.ini 값 > 배경/상단.png·하단.png·하단2.png > 없음"""
    found = []
    for key, default_name in (("상단이미지", "상단"), ("하단이미지", "하단"),
                              ("하단이미지2", "하단2")):
        p = None
        if S.get(key):
            p = Path(S[key])
            if not p.is_absolute():
                p = BASE / p
            if not p.exists():
                log(f"  설정.ini {key}를 찾을 수 없습니다: {p}")
                p = None
        if p is None:
            p = next((배경폴더 / f"{default_name}{e}" for e in IMAGE_EXT
                      if (배경폴더 / f"{default_name}{e}").exists()), None)
        found.append(p)
    return tuple(found)


def resolve(p):
    """설정에 적힌 경로: 상대 경로면 프로그램 폴더 기준.
    윈도우 형식(C:\\...)과 역슬래시로 적은 상대 경로(글꼴\\a.ttf)도 알아서 찾습니다."""
    if not p:
        return None
    s = str(p).strip().strip('"')
    direct = Path(os.path.expanduser(s))
    if direct.exists():
        return direct
    if re.match(r"^[A-Za-z]:[\\/]", s):        # 윈도우 절대 경로
        return direct
    if not direct.is_absolute():
        cand = BASE / s
        if cand.exists():
            return cand
        alt = BASE / Path(s.replace("\\", os.sep))
        if alt.exists() or os.sep == "\\":
            return alt
        return alt
    return direct


def font_family_name(path):
    """TTF/OTF 파일 안에 적힌 글꼴 이름(family)을 읽음. 못 읽으면 None"""
    import struct
    try:
        data = Path(path).read_bytes()
        off = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0
        num = struct.unpack(">H", data[off + 4:off + 6])[0]
        toff = None
        for i in range(num):
            rec = off + 12 + 16 * i
            if data[rec:rec + 4] == b"name":
                toff = struct.unpack(">I", data[rec + 8:rec + 12])[0]
                break
        if toff is None:
            return None
        _, count, str_off = struct.unpack(">HHH", data[toff:toff + 6])
        best, best_score = None, -1
        for i in range(count):
            p, e, lang, nid, ln, o = struct.unpack(">6H", data[toff + 6 + 12 * i:toff + 18 + 12 * i])
            if nid not in (1, 16):
                continue
            raw = data[toff + str_off + o:toff + str_off + o + ln]
            if p in (0, 3):
                name = raw.decode("utf-16-be", "ignore")
            elif p == 1:
                name = raw.decode("latin-1", "ignore")
            else:
                continue
            score = (10 if nid == 1 else 0) + (5 if p == 3 else 0) + (3 if lang == 0x409 else 0)
            if name.strip() and score > best_score:
                best, best_score = name.strip(), score
        return best
    except Exception:
        return None


def font_name_for(file_key, name_key, S, fallback="Malgun Gothic"):
    if S.get(name_key):
        return S[name_key]
    f = resolve(S.get(file_key))
    return (font_family_name(f) if f and f.exists() else None) or fallback


# 파일 정보(경로·크기·수정시각)가 그대로면 다시 재지 않습니다 — 미리보기 한 장마다
# ffprobe/ffmpeg 를 여러 번 띄우던 것을 줄입니다 (로고 그림은 Pillow 로 바로 읽음).
_probe_cache = {}
_size_cache = {}
IMAGE_SIZE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico"}


def _file_key(path):
    """캐시 열쇠 — (경로, 크기, 수정시각). 읽을 수 없으면 None"""
    try:
        st = os.stat(path)
        return (str(path), int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return None


def probe_size(ffprobe, path):
    """영상/이미지의 (가로, 세로) — 실제로 보이는 방향. 실패하면 None

    같은 파일이면 ffprobe 를 다시 띄우지 않고 지난 값을 씁니다.
    그림 파일은 ffprobe 없이 Pillow 로 바로 읽습니다(훨씬 빠름).
    v1.4.0 — 폰으로 세로로 찍은 영상(회전 정보 90°/270°)은 가로·세로를 바꿔 돌려줍니다.
      ffmpeg 는 필터에 넣기 전에 회전을 이미 반영하므로, 여기서도 같은 방향이어야
      자르기·로고 자리·미리보기가 결과와 맞습니다.
    """
    if not path:
        return None
    if str(path).lower().endswith(tuple(IMAGE_SIZE_EXT)):
        return pil_size(path)
    key = _file_key(path)
    if key is not None and key in _probe_cache:
        return _probe_cache[key]
    raw = ""
    try:
        raw = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:stream_side_data=rotation:stream_tags=rotate",
             "-of", "json", str(path)],
            capture_output=True, text=True, check=True, creationflags=NOWIN,
        ).stdout
    except Exception as e:
        log(f"  ※ ffprobe 로 크기를 읽지 못해 Pillow 로 확인합니다 ({Path(str(path)).name}): {e}")
        return pil_size(path)
    size = None
    try:
        info = (json.loads(raw).get("streams") or [{}])[0]
        w, h = int(info.get("width")), int(info.get("height"))
        rot = 0
        for side in (info.get("side_data_list") or []):
            if "rotation" in side:
                try:
                    rot = int(round(float(side["rotation"])))
                except (TypeError, ValueError):
                    rot = 0
        if not rot:
            try:
                rot = int(float((info.get("tags") or {}).get("rotate", 0)))
            except (TypeError, ValueError):
                rot = 0
        if abs(rot) % 180 == 90:
            w, h = h, w
        size = (w, h)
    except Exception:
        # 예전 방식(글 한 줄 “1920x1080”)으로도 읽어 봅니다 — 오래된 ffprobe·검사 대역용
        try:
            line = raw.strip().splitlines()[0]
            w, h = line.split("x")[:2]
            size = int(w), int(h)
        except Exception as e:
            log(f"  ※ ffprobe 로 크기를 읽지 못해 Pillow 로 확인합니다 ({Path(str(path)).name}): {e}")
            return pil_size(path)
    if key is not None:
        if len(_probe_cache) > 64:
            _probe_cache.clear()
        _probe_cache[key] = size
    return size


def pil_size(path):
    """Pillow 로 이미지 크기 읽기 (ffprobe 없이, 캐시 사용)"""
    if not path:
        return None
    key = _file_key(path)
    if key is not None and key in _size_cache:
        return _size_cache[key]
    try:
        from PIL import Image
        with Image.open(path) as im:
            size = im.size
    except Exception as e:
        log(f"  ※ 그림 크기를 읽지 못했습니다 ({Path(str(path)).name}): {e}")
        return None
    if key is not None:
        if len(_size_cache) > 64:
            _size_cache.clear()
        _size_cache[key] = size
    return size


def _crop_height(vh, S):
    """ffmpeg 의 crop=iw:trunc(ih*keep/2)*2 와 같은 높이(픽셀)"""
    t, b = S["위자르기"] / 100, S["아래자르기"] / 100
    if not (t or b):
        return max(2, int(vh))
    keep = float(f"{1 - t - b:.4f}")          # build_filter 와 같은 자리수
    return max(2, int(math.trunc(vh * keep / 2) * 2))


def _even(v):
    """짝수로 (영상 합성 좌표가 딱 떨어지게)"""
    v = int(round(v))
    return v - v % 2 if v - v % 2 >= 2 else 2


def image_place(size, region, S, where="top", scale=100.0, dx=0.0, dy=0.0):
    """로고가 들어갈 (w, h, x, y).
    region = (자리 x, 자리 y, 자리 폭, 자리 높이) — 영상 위·아래 빈 자리
      · 어떤 크기·비율의 이미지든 비율을 지킨 채(contain) 자리 안에 맞춤 — 잘리지 않음
      · 가로는 자리 가운데, 상단 로고는 위 끝·하단 로고는 아래 끝에 붙임
      · 자리 둘레에 '이미지여백_퍼센트' 만큼 안전 여백
      · '이미지맞춤 = 원래크기' 면 원본보다 크게 키우지 않음
    ★ 자동 맞춤 뒤에 사용자가 정한 크기(%)·가로·세로 이동(px)을 적용:
      크기는 상단은 위 끝, 하단은 아래 끝을 기준으로 키우고 줄이며(화면 안쪽으로 자람),
      이동은 자동 자리에서 옮길 거리(+ = 오른쪽·아래, - = 왼쪽·위).
      미리보기·ffmpeg 이 모두 이 함수 하나만 쓰므로 화면과 결과가 같다.
    자리가 없으면 None."""
    if not size:
        return None
    try:
        iw, ih = int(size[0]), int(size[1])
    except Exception:
        return None
    if iw <= 0 or ih <= 0:
        return None
    try:
        rx, ry, rw, rh = [int(round(float(v))) for v in region]
    except Exception:
        return None
    if rh < 20 or rw < 20:
        return None
    pct = max(0.0, min(40.0, float(S.get("이미지여백", 3) or 0)))
    mx = int(round(rw * pct / 100))
    my = int(round(rh * pct / 100))
    inner_w = max(1, rw - 2 * mx)
    inner_h = max(1, rh - 2 * my)
    if inner_h < 8:
        return None
    k = min(inner_w / iw, inner_h / ih)
    if S.get("이미지맞춤") == "원래크기":
        k = min(k, 1.0)
    base_w = max(1, min(inner_w, int(round(iw * k))))
    base_h = max(1, min(inner_h, int(round(ih * k))))
    z = _pct(scale) / 100.0
    w = max(2, int(round(base_w * z)))
    h = max(2, int(round(base_h * z)))
    x = rx + (rw - w) // 2 + int(round(_px(dx)))
    if where == "top":
        y = ry + my + int(round(_px(dy)))
    else:
        y = ry + rh - my - h + int(round(_px(dy)))
    return (w, h, x, y)


def source_window(S, vw, vh):
    """원본 영상에서 실제로 보여 줄 부분 (자르기 + 확대 + 가로·세로 이동).
    돌려주는 (w, h, x, y) — 원본 좌표. ffmpeg 의 crop=w:h:x:y 와 같은 값.
      · 위/아래 자르기(%): 먼저 위아래 뉴스 띠를 덜어냄
      · 원본확대(%): 100 이면 그대로, 150 이면 가로·세로 2/3 만큼만 골라 1.5배로 확대
      · 가로이동(%): -100 = 왼쪽 끝 · 0 = 가운데 · +100 = 오른쪽 끝
      · 원본세로이동(%): -100 = 위 끝 · 0 = 가운데 · +100 = 아래 끝
    """
    vw, vh = max(1, int(vw)), max(1, int(vh))
    t, b = S["위자르기"] / 100, S["아래자르기"] / 100
    y0 = max(0, int(round(vh * t)))
    ch = _crop_height(vh, S)                       # 위·아래 자르기 뒤 높이 (짝수)
    ch = max(2, min(ch, vh - y0))
    z = max(1.0, float(S.get("원본확대", 100) or 100) / 100.0)
    w = max(2, int(math.trunc(vw / z / 2) * 2))
    h = max(2, int(math.trunc(ch / z / 2) * 2))
    w, h = min(w, vw), min(h, ch)
    px = max(-100.0, min(100.0, float(S.get("가로이동", 0) or 0)))
    py = max(-100.0, min(100.0, float(S.get("원본세로이동", 0) or 0)))
    x = int(round((vw - w) / 2 * (1 + px / 100)))
    y = y0 + int(round((ch - h) / 2 * (1 + py / 100)))
    x = max(0, min(vw - w, x))
    y = max(0, min(vh - h, y))
    return w, h, x, y


def compute_layout(S, vsize, top_size, bot_size=None, bot2_size=None):
    """영상·로고·제목·자막의 실제 위치 계산 (화면 1080x1920 기준)
    로고는 상단 1개 + 하단 2개까지 — 하단에 둘 다 있으면 빈 자리를 좌우로 나눠 나란히 놓는다.
    각 로고의 크기(%)·가로·세로 이동(px)은 image_place 안에서 적용된다."""
    vw, vh = vsize or (1920, 1080)
    vw, vh = max(1, int(vw)), max(1, int(vh))
    sw, sh, sx, sy = source_window(S, vw, vh)      # 확대·이동·자르기를 반영한 원본 창
    if 가로 / sw <= 세로 / sh:                     # 가로가 먼저 차는 경우
        dw, dh = 가로, _even(sh * 가로 / sw)
    else:
        dh, dw = 세로, _even(sw * 세로 / sh)
    dh = min(dh, 세로)
    dw = min(dw, 가로)
    video_y = int(round((세로 - dh) / 2 + S["세로이동"]))
    top_h = max(0, video_y)                        # 영상 위 빈 자리
    bot_h = max(0, 세로 - (video_y + dh))          # 영상 아래 빈 자리
    crop = S["화면모드"] == "crop"                # 꽉 채우기면 이미지는 안 들어감
    top_box = None if crop else image_place(
        top_size, (0, 0, 가로, top_h), S, "top",
        S.get("상단크기", 100), S.get("상단가로", 0), S.get("상단세로", 0))
    bot_box = bot_box2 = None
    if not crop and bot_h > 0:
        bot_y = 세로 - bot_h
        if bot_size and bot2_size:                 # 둘 다 → 왼쪽·오른쪽 절반씩 나란히
            half = 가로 // 2
            bot_box = image_place(bot_size, (0, bot_y, half, bot_h), S, "bottom",
                                  S.get("하단크기", 100), S.get("하단가로", 0), S.get("하단세로", 0))
            bot_box2 = image_place(bot2_size, (half, bot_y, 가로 - half, bot_h), S, "bottom",
                                   S.get("하단2크기", 100), S.get("하단2가로", 0), S.get("하단2세로", 0))
        elif bot_size:
            bot_box = image_place(bot_size, (0, bot_y, 가로, bot_h), S, "bottom",
                                  S.get("하단크기", 100), S.get("하단가로", 0), S.get("하단세로", 0))
        elif bot2_size:
            bot_box2 = image_place(bot2_size, (0, bot_y, 가로, bot_h), S, "bottom",
                                   S.get("하단2크기", 100), S.get("하단2가로", 0), S.get("하단2세로", 0))
    logo_bottom = (top_box[3] + top_box[1]) if top_box else 0
    title_y = S["제목Y"] if S["제목Y"] is not None else (logo_bottom + video_y) / 2
    bar_h = S["바높이"]
    if S["자막Y"] is not None:
        sub_y = S["자막Y"]
    elif S["자막스타일"] == "바":
        sub_y = video_y + dh + S["간격"] + bar_h / 2
    else:
        # 박스: 글자 높이 절반 + 여백 만큼 내려야 박스 윗변이 '간격' 위치에 옴
        pad = S["테두리두께"] if S["자막스타일"] == "박스" else 0
        sub_y = video_y + dh + S["간격"] + S["글자크기"] * 0.65 + pad
    if S.get("안전영역"):
        # v1.4.0 — 쇼츠·릴스·틱톡의 아래 설명·버튼 자리에 글자가 가리지 않게 위로 올림
        sub_y = et.clamp_subtitle_y(sub_y, 세로, S["글자크기"], True)
    return {"video_y": video_y, "video_h": dh, "video_w": dw,
            "title_y": round(title_y), "sub_y": round(sub_y), "bar_h": bar_h,
            "top_h": top_h, "bot_h": bot_h, "top_box": top_box, "bot_box": bot_box,
            "bot_box2": bot_box2,
            "src": (sw, sh, sx, sy), "zoom": float(S.get("원본확대", 100) or 100),
            "pan_x": float(S.get("가로이동", 0) or 0), "pan_y": float(S.get("원본세로이동", 0) or 0)}


def title_place_y(S, L, title):
    """제목이 들어갈 세로 위치(글자 가운데).
    자동이면 '상단 이미지 아래 ~ 영상 위' 가운데 — 그 자리에 제목이 다 들어가지 않으면
    (로고가 자리를 꼭 잡은 경우) 영상 위쪽으로 내려 글자가 경계에 걸치지 않게 합니다."""
    if S["제목Y"] is not None:
        return S["제목Y"]
    y = L["title_y"]
    if not title:
        return y
    fsize = title_font_size(S, title)
    lines = max(1, len(ass_escape(title).split("|")))
    h = fsize * 1.18 * lines
    box = L.get("top_box")
    logo_bottom = (box[3] + box[1]) if box else 0
    if y - h / 2 >= logo_bottom + 2:            # 지금 자리에 그대로 들어감
        return y
    y2 = L["video_y"] + h / 2 + 10               # 영상 위쪽으로 내려 놓음
    y2 = min(y2, L["sub_y"] - h / 2 - 10)        # 말자막 자리와는 겹치지 않게
    return max(min(y2, 세로 - h / 2), h / 2 + 2)


def title_font_size(S, title):
    if S["제목크기"]:
        return int(S["제목크기"])

    def units(line):
        return sum(1.0 if ord(c) >= 0x2E80 else 0.33 if c == " " else 0.6 for c in line) or 1
    longest = max(units(line) for line in (title or "가").split("|"))
    return int(min(S["제목최대크기"], 가로 * S["제목가로비율"] / 100 / longest))


def preview_summary(S, title=""):
    """미리보기 아래에 한 줄로 보여 줄 요약 — 예) 배경: blur · 자막: 바(110px) · 제목: 75%"""
    mode = {"black": "검정 배경", "blur": "blur", "crop": "꽉 채우기",
            "image": "사진"}.get(S["화면모드"], S["화면모드"])
    if S["화면모드"] == "image":
        bg = find_background(S)
        mode += f"({bg.name})" if bg else "(사진 없음)"
    parts = [f"배경: {mode}"]
    zoom = float(S.get("원본확대", 100) or 100)
    px = float(S.get("가로이동", 0) or 0)
    py = float(S.get("원본세로이동", 0) or 0)
    if zoom > 100.5 or abs(px) >= 0.5 or abs(py) >= 0.5:
        z = f"확대 {zoom:g}%" if zoom > 100.5 else "확대 원본"
        if abs(px) >= 0.5:
            z += f" · 좌우 {px:+g}%"
        if abs(py) >= 0.5:
            z += f" · 위아래 {py:+g}%"
        parts.append(z)
    if S["위자르기"] or S["아래자르기"]:
        parts.append(f"자르기 위 {S['위자르기']:g}% · 아래 {S['아래자르기']:g}%")
    logos = []
    for label, keys in (("상단", ("상단크기", "상단가로", "상단세로")),
                        ("하단", ("하단크기", "하단가로", "하단세로")),
                        ("하단2", ("하단2크기", "하단2가로", "하단2세로"))):
        z = float(S.get(keys[0], 100) or 100)
        dx = float(S.get(keys[1], 0) or 0)
        dy = float(S.get(keys[2], 0) or 0)
        if abs(z - 100) < 0.5 and abs(dx) < 0.5 and abs(dy) < 0.5:
            continue
        bit = (f"{z:g}%" if abs(z - 100) >= 0.5 else "") + \
              ((" " if abs(z - 100) >= 0.5 else "") + f"{dx:+g},{dy:+g}px"
               if abs(dx) >= 0.5 or abs(dy) >= 0.5 else "")
        logos.append(f"{label} {bit}".strip())
    if logos:
        parts.append("로고: " + " · ".join(logos))
    if S["자막"]:
        style = {"바": f"바({S['바높이']}px)", "박스": f"박스({S['글자크기']}px)",
                 "테두리": f"테두리({S['글자크기']}px)"}.get(S["자막스타일"], S["자막스타일"])
        parts.append(f"자막: {style}")
    else:
        parts.append("자막: 끔")
    if S["제목"]:
        size = f"{int(S['제목크기'])}px" if S["제목크기"] else f"{S['제목가로비율']:g}%"
        parts.append(f"제목: {size}")
    else:
        parts.append("제목: 끔")
    return " · ".join(parts)


# ---------------------------------------------------------------- 자막
_models = {}


def get_model(name, S=None):
    """(가능하면 GPU, 안 되면 CPU) 모델 준비. 쓴 장치는 _model_used 에 기록"""
    global _model_used
    S = S or {}
    attempts = whisper_attempts(S)
    want = attempts[0]
    key = (name, want)
    if key in _models:
        _model_used = want
        return _models[key]
    from faster_whisper import WhisperModel
    last = None
    for dev, ctype in attempts:
        try:
            log(f"  음성 인식 모델 준비 중: {name} ({dev}/{ctype}) — 처음에는 내려받느라 시간이 걸립니다")
            model = WhisperModel(name, device=dev, compute_type=ctype)
            if (dev, ctype) != want:
                log(f"  ※ {want[0]}/{want[1]} 로 시작하지 못해 {dev}/{ctype} 로 실행합니다.")
            _models.clear()
            _models[key] = model
            _model_used = (dev, ctype)
            return model
        except Exception as e:
            last = e
            msg = str(e).strip().splitlines()[-1][:200] if str(e).strip() else repr(e)
            log(f"  ※ 음성 인식 {dev}/{ctype} 실패: {msg}")
    raise RuntimeError(f"음성 인식 모델을 불러오지 못했습니다: {last}")


# ---------------------------------------------------------------- 음성 인식 모델 (v1.4.2)
# 화면에서 모델을 고르면 '받아져 있는지'를 바로 보여 주고, 없으면 [⬇ 모델 받기] 로
# 진행률을 보며 내려받습니다. 예전에는 [받기]가 조용히 아무 일도 하지 않는 경우가 있었습니다.
MODEL_CHOICES = ("자동", "tiny", "base", "small", "medium", "large-v3-turbo", "large-v3")
MODEL_NAMES = ("tiny", "base", "small", "medium", "large-v3-turbo", "large-v3")
MODEL_MB = {"tiny": 75, "base": 145, "small": 480, "medium": 1500,
            "large-v3-turbo": 1600, "large-v3": 3000}
_MODEL_REPO = {"tiny": "Systran/faster-whisper-tiny",
               "base": "Systran/faster-whisper-base",
               "small": "Systran/faster-whisper-small",
               "medium": "Systran/faster-whisper-medium",
               "large-v3": "Systran/faster-whisper-large-v3",
               "large-v3-turbo": "deepdml/faster-whisper-large-v3-turbo-ct2"}


def model_target(raw):
    """화면에 고른 값('자동' 포함) → 실제 모델 이름"""
    raw = str(raw or "").strip()
    if raw.lower() in AUTO_WORDS:
        return whisper_settings({"모델": raw})[0]
    return raw


def hf_cache_dir():
    """Hugging Face 모델이 쌓이는 폴더"""
    try:
        from huggingface_hub import constants
        return Path(constants.HF_HUB_CACHE)
    except Exception:
        pass
    home = os.environ.get("HF_HOME")
    base = Path(home) if home else Path.home() / ".cache" / "huggingface"
    return base / "hub"


def model_dir(name):
    """받아 둔 모델 폴더 (없으면 None) — faster-whisper 와 같은 곳을 봅니다"""
    repo = _MODEL_REPO.get(name)
    if not repo:
        return None
    cache = hf_cache_dir()
    folder = cache / ("models--" + repo.replace("/", "--"))
    if folder.is_dir():
        snaps = folder / "snapshots"
        if snaps.is_dir():
            for d in sorted(snaps.iterdir(), reverse=True):
                if d.is_dir():
                    return d
        return folder
    return None


def model_cached(name):
    """이 모델을 지금 바로 쓸 수 있는지 (받아져 있는지)"""
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True
    except Exception:
        pass
    d = model_dir(name)
    return bool(d and (d / "model.bin").is_file())


def model_downloaded_mb(name):
    """지금까지 받은 양(MB) — 진행률 표시용"""
    d = model_dir(name)
    if not d:
        return 0
    total = 0
    for p in d.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return int(total / 1048576)


def download_model(name, on_progress=None, should_stop=None):
    """음성 인식 모델 내려받기 — 진행 상황을 on_progress(mb) 로 알립니다.

    돌려주는 값: 받은 모델 폴더(Path). 실패하면 예외.
    """
    name = model_target(name)
    if name not in _MODEL_REPO:
        raise ValueError(f"알 수 없는 모델입니다: {name}")
    if model_cached(name):
        return model_dir(name)
    import threading
    import time as _t
    stop = threading.Event()

    def watch():
        last = -1
        while not stop.is_set() and not (should_stop and should_stop()):
            mb = model_downloaded_mb(name)
            if mb != last:
                last = mb
                if on_progress:
                    try:
                        on_progress(mb)
                    except Exception:
                        pass
            stop.wait(0.7)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        try:
            from faster_whisper.utils import download_model as _dl
            _dl(name)
        except ImportError:
            from huggingface_hub import snapshot_download
            repo = _MODEL_REPO[name]
            snapshot_download(repo, allow_patterns=["config.json", "preprocessor_config.json",
                                                    "model.bin", "tokenizer.json",
                                                    "vocabulary.*"])
    finally:
        stop.set()
        if on_progress:
            try:
                on_progress(model_downloaded_mb(name))
            except Exception:
                pass
    if should_stop and should_stop():
        raise RuntimeError("사용자가 취소했습니다")
    if not model_cached(name):
        raise RuntimeError("모델을 받았지만 폴더에서 찾지 못했습니다 — 인터넷 연결을 확인해 주세요.")
    return model_dir(name)


def describe_download_error(e):
    """내려받기 실패 이유를 한국어 한 줄로 (v1.4.4)"""
    text = str(e).strip() or repr(e)
    low = text.lower()
    if "취소" in text:
        return text
    if "401" in low or "403" in low or "unauthorized" in low or "forbidden" in low:
        return "내려받기 권한이 없습니다(401/403) — 인터넷·방화벽을 확인하고 다시 시도해 주세요."
    if "404" in low or "not found" in low or "repository not found" in low:
        return "서버에 그 모델이 없습니다(404) — 모델 이름을 다시 골라 주세요."
    if "timeout" in low or "timed out" in low:
        return "인터넷이 느리거나 끊겼습니다(시간 초과) — 다시 누르면 받던 데서 이어받습니다."
    if "no space" in low or "enospc" in low or "disk full" in low:
        return "디스크 공간이 모자랍니다 — 공간을 비운 뒤 다시 시도해 주세요."
    if "ssl" in low or "certificate" in low:
        return "보안 인증서 문제로 내려받지 못했습니다 — PC 날짜·시간과 방화벽을 확인해 주세요."
    if "connection" in low or "network" in low or "resolve" in low or "urlopen" in low:
        return "인터넷에 연결하지 못했습니다 — 연결을 확인하고 다시 시도해 주세요."
    return text[:200]


def _model_size_mb(name, engine="cpu"):
    table = MLX_MB if engine == "mlx" else MODEL_MB
    return int(table.get(name) or MODEL_MB.get(name) or 0)


def model_state(raw=None, S=None):
    """지금 모델·엔진의 실제 상태 — 화면 '지금:' 줄·[⬇ 모델 받기]가 함께 씁니다 (v1.4.4)

    engine 이 mlx 면 Apple GPU 모델(mlx-community/…)을, 그 밖이면 faster-whisper 모델을 봅니다.
    """
    S = dict(S or {})
    if raw is not None:
        S["모델"] = raw
    eng = whisper_engine(S)
    name = model_target(S.get("모델") or "")
    if eng["engine"] == "mlx":
        cached = mlx_model_cached(name)
        mb = mlx_model_downloaded_mb(name)
        repo = mlx_repo(name)
    else:
        cached = model_cached(name)
        mb = model_downloaded_mb(name)
        repo = _MODEL_REPO.get(name, "")
    size_mb = _model_size_mb(name, eng["engine"])
    size_text = f"약 {size_mb / 1000:.1f}GB" if size_mb >= 1000 else f"약 {size_mb}MB"
    if cached:
        label = f"✔ 설치됨 · {mb}MB" if mb else "✔ 설치됨"
    else:
        label = f"⬇ 받아야 함 · {size_text}"
    return {"engine": eng["engine"], "engine_label": eng["label"], "model": name,
            "repo": repo, "installed": bool(cached), "mb": int(mb), "size_mb": size_mb,
            "size_text": size_text, "label": label, "beam_text": eng["beam_text"],
            "reason": eng.get("reason", ""), "hint": eng.get("hint", ""),
            "gpu": eng.get("gpu", "")}


def model_status_text(raw):
    """화면에 보여 줄 한 줄 — '받음 · 480MB' / '아직 없음 · 약 0.5GB (⬇ 모델 받기)'"""
    st = model_state(raw)
    if st["installed"]:
        return f"받음 · {st['mb']}MB" if st["mb"] else "받음"
    return f"아직 없음 · {st['size_text']}"


# ---------------------------------------------------------------- 오디오 한 번만 뽑기 (v1.4.2)
def extract_audio(ffmpeg, video, out, start=None, dur=None):
    """영상 → 16kHz 모노 WAV 한 번. (start·dur 를 주면 그 구간만)"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if start:
        cmd += ["-ss", f"{float(start):.3f}"]
    if dur:
        cmd += ["-t", f"{float(dur):.3f}"]
    cmd += ["-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(out)]
    # v2.1.9 — 긴 오디오 뽑기도 추적해 창을 닫을 때 끊습니다
    r = run_tracked(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    creationflags=NOWIN)
    return r.returncode == 0 and out.exists() and out.stat().st_size > 1000


def read_wav_audio(path, start=0.0, dur=None):
    """WAV 에서 (start초부터 dur초)만 numpy float32 로 — 다시 디코딩하지 않습니다"""
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate() or 16000
        n = w.getnframes()
        i0 = max(0, min(n, int(round(float(start or 0.0) * rate))))
        i1 = n if not dur else max(i0, min(n, int(round((float(start or 0.0) + float(dur)) * rate))))
        w.setpos(i0)
        raw = w.readframes(max(0, i1 - i0))
    if not raw:
        return None
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def fast_options(S=None):
    """자동 구간 찾기용 고속 옵션 (v1.4.2)

    구간 찾기에서는 정확한 문장보다 '어디쯤 말했는지'가 중요합니다.
    beam 1 · 앞 문장 문맥 잇기 끔 · 무음(VAD) 건너뛰기로 몇 배 빠르게 돕니다.
    """
    return {"beam_size": 1, "best_of": 1, "condition_on_previous_text": False,
            "vad_filter": True, "word_timestamps": True, "temperature": 0.0}


def transcribe(ffmpeg, video, start, dur, tmp, S, wav=None, fast=False):
    """잘라낸 구간의 음성 -> [(시작, 끝, 글자), ...] (구간 기준 시간)

    wav  : 미리 뽑아 둔 16kHz 모노 WAV. 주면 다시 디코딩하지 않고 그 안에서 잘라 씁니다.
           (긴 영상을 10분씩 나눠 받아쓸 때 같은 오디오를 여러 번 푸는 낭비를 없앱니다)
    fast : 자동 구간 찾기용 고속 옵션(beam 1 · 앞 문맥 잇기 끔 · VAD). (v1.4.2)

    v1.5.5 — 설정.ini [자막] 음성엔진 이 cohere/cohere-nano 면 Cohere 로 먼저 받아씁니다.
      · 환경이 없거나 인식이 실패하면 진행 기록에 이유를 남기고,
        음성엔진폴백=예(기본)면 아래 Whisper 로 이어서 받아씁니다.
    """
    if stt.is_cohere(S):
        if not _whisper_note["done"]:
            _whisper_note["done"] = True
            log("  " + speech_note(S))
        words, err = stt.transcribe_clip(ffmpeg, video, start, dur, tmp, S, wav=wav)
        if words:
            return words
        if words == [] and not err:
            return []                      # 알아들은 말이 없는 구간 (정상)
        if not stt.fallback_ok(S):
            log(f"  ※ 음성 인식(Cohere) 실패 — Whisper 폴백이 꺼져 있어 자막 없이 계속합니다: {err}")
            return []
        log(f"  ※ 음성 인식(Cohere)을 건너뜁니다 — Whisper 로 이어서 인식합니다: {err}")
    try:
        import faster_whisper  # noqa: F401
        have_fw = True
    except ImportError:
        have_fw = False
    use_mlx = (IS_MAC and _mode(S.get("가속")) != "cpu" and mlx_available()
               and whisper_engine(S)["engine"] == "mlx")
    if not have_fw and not use_mlx:
        log("  ※ 음성 인식 라이브러리가 없어 자막 없이 만듭니다. '실행.bat'을 실행하면 자동으로 설치됩니다.")
        return []
    audio = None
    wav_path = Path(wav) if wav else None
    wav_ok = bool(wav_path is not None and wav_path.is_file())
    if wav_ok:
        try:
            audio = read_wav_audio(wav_path, start, dur or None)
        except Exception as e:
            log(f"  ※ 미리 뽑아 둔 오디오를 읽지 못해 다시 뽑습니다: {e}")
            audio = None
    # v1.4.4 — 미리 뽑아 둔 whole.wav 가 있어도 Apple GPU(MLX)로 먼저 돕니다
    if use_mlx:
        if audio is None or getattr(audio, "size", 0) == 0:
            wav_out = tmp / f"audio_mlx_{int(float(start or 0))}_{int(float(dur or 0))}.wav"
            r = run_tracked(
                [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                 "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
                 "-vn", "-ac", "1", "-ar", "16000", str(wav_out)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN,
            )
            if r.returncode == 0 and wav_out.exists():
                audio = read_wav_audio(wav_out, 0.0, None)
        if audio is not None and getattr(audio, "size", 0) > 0:
            # 모델이 없으면 mlx 가 조용히 큰 파일을 받아 버리므로, 받아져 있을 때만 MLX 로
            # (받기는 화면의 [⬇ 모델 받기]가 진행률을 보이며 합니다 — v1.4.4)
            mlx_name = whisper_settings(S)[0]
            if not mlx_model_cached(mlx_name):
                log(f"  ※ Apple GPU 모델({mlx_repo(mlx_name).rsplit('/', 1)[-1]})이 아직 없어 "
                    "CPU 로 인식합니다 — [⬇ 모델 받기]로 받으면 훨씬 빨라집니다.")
            else:
                words = transcribe_mlx(audio, S, mlx_name)
                if words is not None:
                    return words
        if not have_fw:
            return []
    if audio is None:
        wav_out = tmp / f"audio_{int(float(start or 0))}_{int(float(dur or 0))}.wav"
        r = run_tracked(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
             "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
             "-vn", "-ac", "1", "-ar", "16000", str(wav_out)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN,
        )
        if r.returncode != 0 or not wav_out.exists():
            log("  소리가 없는 영상이라 자막을 건너뜁니다.")
            return []
        audio = read_wav_audio(wav_out, 0.0, None)
    if not have_fw:
        return []
    if audio is None or audio.size == 0:
        return []
    model_name, beam = whisper_settings(S)
    if IS_MAC and not model_cached(model_name):
        # 맥에서 MLX 를 못 써 CPU 로 넘어왔는데 CPU 모델도 없으면, 말없이 1.6GB 를 받지 않습니다
        log(f"  ※ CPU 모델({model_name})도 아직 없어 자막을 건너뜁니다 "
            "— [⬇ 모델 받기]로 받아 주세요.")
        return []
    import numpy as np  # noqa: F401
    try:
        if not _whisper_note["done"]:
            _whisper_note["done"] = True
            log("  " + whisper_note(S))
        model = get_model(model_name, S)
        dev, ctype = _model_used
        where = f"GPU {ctype}" if dev == "cuda" else f"CPU {ctype}"
        log(f"  음성 인식 중... ({where} · {model_name} · beam {beam}"
            + (" · 고속" if fast else "") + ")")
        t0 = time.time()
        # v1.4.0 — 기사 원고를 초기 프롬프트로 넘기면 고유명사·인명 오타가 줄어듭니다
        prompt = str(S.get("초기프롬프트") or "").strip()[:800]
        extra = {"initial_prompt": prompt} if prompt else {}
        opts = {"language": S["언어"] or None, "word_timestamps": True,
                "vad_filter": True, "beam_size": beam}
        if fast:
            opts.update(fast_options(S))
        opts.update(extra)
        segments, _ = model.transcribe(audio, **opts)
        words = []
        for seg in segments:
            if seg.words:
                words += [(w.start, w.end, w.word) for w in seg.words]
            elif seg.text.strip():
                words.append((seg.start, seg.end, seg.text))
        log(f"  음성 인식 완료 ({time.time() - t0:.0f}초, {where})")
        return words
    except Exception as e:
        log(f"  ※ 음성 인식 실패 — 자막 없이 만듭니다: {e}")
        return []


def make_chunks(words, S):
    """단어들을 화면에 보여줄 짧은 자막 조각으로 묶기"""
    max_chars = max(4, S["최대글자"])
    chunks, cur = [], []

    def text(ws):
        return "".join(w[2] for w in ws).strip()

    def flush():
        if cur:
            t = text(cur)
            if S["부호제거"]:
                t = t.rstrip(".,。")
            if t:
                chunks.append([cur[0][0], cur[-1][1], t, list(cur)])   # 마지막 = 단어별 시간 (반응형용)
            cur.clear()

    for w in words:
        if cur and (w[0] - cur[-1][1] > 0.6
                    or len(text(cur + [w])) > max_chars
                    or w[1] - cur[0][0] > 3.5):
            flush()
        cur.append(w)
        if w[2].strip()[-1:] in (".", "?", "!", ","):
            flush()
    flush()

    for i, c in enumerate(chunks):
        if i + 1 < len(chunks) and chunks[i + 1][0] - c[1] < 0.4:
            c[1] = chunks[i + 1][0]          # 짧은 틈은 이어서 보여줌
        if c[1] - c[0] < 0.4:
            c[1] = c[0] + 0.4
    return chunks


def ass_time(t):
    cs = int(round(max(t, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def srt_time(t):
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ass_color(hexrgb, fallback):
    h = (hexrgb or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", h):
        h = fallback
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def ass_escape(t):
    return t.replace("\\", "").replace("{", "(").replace("}", ")")


# 새 자막 줄이 살짝 작게 시작해서 0.12초 만에 원래 크기로 커지는 효과
POP_IN = "\\fscx82\\fscy82\\t(0,120,\\fscx100\\fscy100)"


def highlight_color(S):
    c = (S.get("강조색") or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{6}", c):
        return c
    return "FFE400" if S["자막스타일"] == "테두리" else "E8251F"


def karaoke_events(a, b, words, pos, S):
    """카라오케: 말하는 만큼 색이 차례로 칠해지는 ASS 자막 (\\k 태그)

    한 줄을 이벤트 하나로 두고, 단어마다 \\k<centisecond> 로 시간을 나눔니다.
    아직 말하지 않은 글자는 SecondaryColour, 지나간 글자는 PrimaryColour 로 보입니다.
    """
    toks = [w[2] for w in words]
    if S["부호제거"] and toks:
        toks[-1] = toks[-1].rstrip(".,。")
    toks[0] = toks[0].lstrip()
    parts = []
    for k, tok in enumerate(toks):
        s = a if k == 0 else words[k][0]
        e = b if k == len(words) - 1 else words[k + 1][0]
        cs = max(1, int(round(max(0.01, e - s) * 100)))
        lead = tok[:len(tok) - len(tok.lstrip())]
        parts.append(f"{lead}{{\\k{cs}}}{ass_escape(tok.lstrip())}")
    return [f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Karaoke,,0,0,0,,{{{pos}}}{''.join(parts)}"]


def reactive_events(a, b, words, pos, S, animate=True):
    """반응형: 단어마다 이벤트를 만들어 지금 말하는 단어만 강조색으로"""
    base = ass_color(S["글자색"], "000000") + "&"
    hi = ass_color(highlight_color(S), "E8251F") + "&"
    toks = [w[2] for w in words]
    if S["부호제거"] and toks:
        toks[-1] = toks[-1].rstrip(".,。")
    # 앞 공백 정리 (첫 단어 앞 공백 제거)
    toks[0] = toks[0].lstrip()
    out = []
    for k in range(len(words)):
        s = a if k == 0 else words[k][0]
        e = b if k == len(words) - 1 else words[k + 1][0]
        if e - s < 0.01:
            continue
        parts = []
        for j, tok in enumerate(toks):
            lead = tok[:len(tok) - len(tok.lstrip())]
            body = ass_escape(tok.lstrip())
            parts.append(lead + (f"{{\\1c{hi}}}{body}{{\\1c{base}}}" if j == k else body))
        pop = POP_IN if (animate and k == 0) else ""
        out.append(f"Dialogue: 1,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,"
                   f"{{{pos}{pop}}}{''.join(parts)}")
    return out


def write_overlay(chunks, title, dur, tmp, S, srt_out, L, animate=True):
    """제목 + 말자막을 하나의 ASS 파일로 작성. L = compute_layout 결과"""
    sub_font = font_name_for("글꼴파일", "글꼴이름", S)
    title_font = font_name_for("제목글꼴파일", "제목글꼴이름", S)
    if S["자막스타일"] == "바":
        # 바는 따로 그리고 글자는 테두리 없이
        sub_style = (
            f"Style: Default,{sub_font},{S['글자크기']},"
            f"{ass_color(S['글자색'], '000000')},&H000000FF,&H00000000,&H00000000,"
            f"-1,0,0,0,100,100,0,0,1,0,0,5,30,30,0,1"
        )
    elif S["자막스타일"] == "박스":
        # BorderStyle 3 = 글자 뒤에 박스. 박스 색은 OutlineColour, 여백은 Outline 값
        sub_style = (
            f"Style: Default,{sub_font},{S['글자크기']},"
            f"{ass_color(S['글자색'], '000000')},&H000000FF,"
            f"{ass_color(S['박스색'], 'FFFFFF')},&H00000000,"
            f"-1,0,0,0,100,100,0,0,3,{S['테두리두께']},0,5,60,60,0,1"
        )
    else:
        sub_style = (
            f"Style: Default,{sub_font},{S['글자크기']},"
            f"{ass_color(S['글자색'], 'FFFFFF')},&H000000FF,"
            f"{ass_color(S['테두리색'], '000000')},&H80000000,"
            f"-1,0,0,0,100,100,0,0,1,{S['테두리두께']},2,5,60,60,0,1"
        )
    title_style = (
        f"Style: Title,{title_font},{title_font_size(S, title or '가')},"
        f"{ass_color(S['제목색'], '2BFF2B')},&H000000FF,"
        f"{ass_color(S['제목테두리색'], '000000')},&H80000000,"
        f"0,0,0,0,100,100,0,0,1,{S['제목테두리두께']},0,5,20,20,0,1"
    )
    # v1.4.0 — 카라오케 스타일: Primary = 이미 말한 글자(강조색), Secondary = 아직 안 말한 글자
    if S["자막스타일"] == "바":
        _kb, _ko = 1, 0
        _kbox = "&H00000000"
    elif S["자막스타일"] == "박스":
        _kb, _ko = 3, S["테두리두께"]
        _kbox = ass_color(S["박스색"], "FFFFFF")
    else:
        _kb, _ko = 1, S["테두리두께"]
        _kbox = ass_color(S["테두리색"], "000000")
    kara_style = (
        f"Style: Karaoke,{sub_font},{S['글자크기']},"
        f"{ass_color(highlight_color(S), 'E8251F')},"
        f"{ass_color(S['글자색'], '000000')},"
        f"{_kbox},&H80000000,"
        f"-1,0,0,0,100,100,0,0,{_kb},{_ko},0,5,60,60,0,1"
    )
    lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {가로}", f"PlayResY: {세로}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        sub_style, title_style, kara_style, "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if title:
        t = ass_escape(title).replace("|", "\\N")
        lines.append(
            f"Dialogue: 1,{ass_time(0)},{ass_time(dur + 1)},Title,,0,0,0,,"
            f"{{\\an5\\pos({가로 // 2},{round(title_place_y(S, L, title))})}}{t}"
        )
    if chunks and S["자막스타일"] == "바":
        h = L["bar_h"]
        y0 = round(L["sub_y"] - h / 2)
        lines.append(
            f"Dialogue: 0,{ass_time(0)},{ass_time(dur + 1)},Default,,0,0,0,,"
            f"{{\\an7\\pos(0,{y0})\\p1\\bord0\\shad0\\1c{ass_color(S['박스색'], 'FFFFFF')}&}}"
            f"m 0 0 l {가로} 0 l {가로} {h} l 0 {h}{{\\p0}}"
        )
    srt = []
    pos = f"\\an5\\pos({가로 // 2},{L['sub_y']})"
    fx = S.get("자막효과") or ("팝" if S["반응형"] else "없음")
    animate = animate and fx != "없음"          # '효과 없음' = 톡 커지는 움직임도 없음
    for i, c in enumerate(chunks, 1):
        a, b, t = c[0], c[1], c[2]
        words = c[3] if len(c) > 3 else None
        if fx == "카라오케" and words:
            lines += karaoke_events(a, b, words, pos, S)
        elif S["반응형"] and words:
            lines += reactive_events(a, b, words, pos, S, animate)
        else:
            pop = POP_IN if (fx == "팝" and animate) else ""
            lines.append(
                f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,"
                f"{{{pos}{pop}}}{ass_escape(t)}"
            )
        srt += [str(i), f"{srt_time(a)} --> {srt_time(b)}", t, ""]
    (tmp / "sub.ass").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if srt and srt_out:
        srt_out.parent.mkdir(parents=True, exist_ok=True)
        srt_out.write_text("\n".join(srt), encoding="utf-8-sig")

    # 글꼴 파일을 작업 폴더에 복사해 ffmpeg가 확실히 찾도록 함
    fonts = tmp / "fonts"
    fonts.mkdir(exist_ok=True)
    for i, key in enumerate(("글꼴파일", "제목글꼴파일")):
        f = resolve(S[key])
        if f and f.exists():
            shutil.copy(f, fonts / f"font{i}{f.suffix.lower()}")
        elif f:
            log(f"  글꼴 파일을 찾을 수 없어 시스템 글꼴로 대신합니다: {f}")


# ---------------------------------------------------------------- 영상 합성
def image_inputs(images, bg=None):
    """ffmpeg 입력 인자와 이미지 번호 목록. 0번은 원본 영상
    images = (상단, 하단1, 하단2) — 빈 자리는 None
    bg = 배경 사진 — 있으면 로고 뒤 번호로 하나 더 넣고 그 번호를 함께 돌려줌
    돌려주는 값: (입력 인자, 로고 번호 3개, 배경 사진 번호 또는 None)"""
    args, idx, n = [], [], 1
    for p in (images or ()):
        if p:
            args += ["-loop", "1", "-framerate", "30", "-i", str(p)]
            idx.append(n)
            n += 1
        else:
            idx.append(None)
    bg_idx = None
    if bg:
        args += ["-loop", "1", "-framerate", "30", "-i", str(bg)]
        bg_idx = n
    return args, idx, bg_idx


def build_filter(idx, has_sub, S, L=None, bg_idx=None):
    """화면 쌓기: 바탕(배경색/흐림/사진) → 상단 로고 → 하단 로고 1·2 → 영상 → 제목·자막
    L = compute_layout 결과 — 로고는 크기·위치까지 계산된 그 자리 그대로 올림
    확대·이동이 있으면 원본을 먼저 crop=w:h:x:y 로 골라낸 뒤 화면 크기로 키움(crop → scale)
    bg_idx = 배경 사진 입력 번호 — image 모드에서 화면을 꽉 채워(cover) 깔고 그 위에 로고를 올림"""
    mode = S["화면모드"]
    if L is None:
        L = compute_layout(S, (1920, 1080), None, None)
    off = S["세로이동"]
    t, b = S["위자르기"] / 100, S["아래자르기"] / 100
    sw, sh, sx, sy = L.get("src") or (0, 0, 0, 0)
    z = max(1.0, float(L.get("zoom", S.get("원본확대", 100) or 100) or 100) / 100.0)
    px = float(L.get("pan_x", S.get("가로이동", 0) or 0))
    py = float(L.get("pan_y", S.get("원본세로이동", 0) or 0))
    g = "[0:v]setpts=PTS-STARTPTS"
    if L.get("hdr"):
        # HDR(HLG·PQ) 원본 → SDR: 그대로 줄이면 색이 바래거나 하얗게 뜨므로 먼저 톤매핑
        g += "," + et.hdr_tonemap_chain()
    if sw and sh and (t or b or z > 1.005 or abs(px) >= 0.5 or abs(py) >= 0.5):
        # 원본에서 보여 줄 창만큼만 잘라냄 — 위·아래 자르기까지 이 한 번에 반영됨
        # (iw·ih 기준 식이라 실제 원본 크기를 몰라도 그대로 맞음 — source_window 와 같은 값)
        keep = f"{1 - t - b:.4f}"
        zz = f"{z:.4f}"
        fx = f"{(1 + max(-100.0, min(100.0, px)) / 100) / 2:.4f}"
        fy = f"{(1 + max(-100.0, min(100.0, py)) / 100) / 2:.4f}"
        g += (f",crop=trunc(iw/{zz}/2)*2:trunc(ih*{keep}/{zz}/2)*2:"
              f"x=trunc((iw-ow)*{fx}):"
              f"y=trunc(ih*{t:.4f}+(ih*{keep}-oh)*{fy})[v0];")
    else:
        g += "[v0];"
    if mode == "crop":
        g += (f"[v0]scale={가로}:{세로}:force_original_aspect_ratio=increase,"
              f"crop={가로}:{세로},setsar=1[comp]")
    else:
        if mode == "blur":
            # v2.2.0 — 1080×1920 에서 boxblur=25:5 대신 1/4 크기(270×480)에서 boxblur=6:2 뒤 확대
            #   (같은 흐린 배경인데 인코딩 2.17배 빠름: 12.08 → 5.58초/10초 클립)
            lw = max(2, int(가로) // 4)
            lh = max(2, int(세로) // 4)
            lw -= lw % 2
            lh -= lh % 2
            g += (f"[v0]split=2[src][bsrc];"
                  f"[bsrc]scale={lw}:{lh}:force_original_aspect_ratio=increase,"
                  f"crop={lw}:{lh},boxblur=6:2,"
                  f"scale={가로}:{세로}:flags=bilinear,eq=brightness=-0.08,setsar=1[base0];")
        elif mode == "image" and bg_idx is not None:
            # 바탕을 원본 프레임에서 만들어(시간을 영상과 맞춘 뒤) 배경 사진을 꽉 채워 덮음
            # cover = 비율을 지켜 키우고(force_original_aspect_ratio=increase) 넘친 부분을 가운데 기준으로 잘라 냄
            g += (f"[v0]split=2[src][bsrc];"
                  f"[bsrc]scale={가로}:{세로},setsar=1,format=yuv420p[basec];"
                  f"[{bg_idx}:v]scale={가로}:{세로}:force_original_aspect_ratio=increase,"
                  f"crop={가로}:{세로},setsar=1,format=yuv420p[bgimg];"
                  f"[basec][bgimg]overlay=0:0[base0];")
        else:
            color = S["배경색"] if re.fullmatch(r"[0-9A-Fa-f]{6}", S["배경색"] or "") else "000000"
            # 바탕을 원본 프레임에서 만들어(전부 칠함) 영상과 시간이 정확히 맞게 함
            g += (f"[v0]split=2[src][bsrc];"
                  f"[bsrc]scale={가로}:{세로},setsar=1,format=yuv420p,"
                  f"drawbox=x=0:y=0:w=iw:h=ih:color=0x{color}@1:t=fill[base0];")
        cur = "base0"
        # 상·하단 로고 — compute_layout 이 크기·위치까지 정해 둔 값 그대로 올림
        for i, (name, key) in enumerate((("top", "top_box"), ("bot", "bot_box"),
                                         ("bot2", "bot_box2"))):
            stream = idx[i] if i < len(idx) else None
            box = L.get(key)
            if stream is None or not box:
                continue
            w, h, x, y = box
            out = f"base{i + 1}"
            g += (f"[{stream}:v]scale={w}:{h}:flags=lanczos,setsar=1,format=rgba[{name}];"
                  f"[{cur}][{name}]overlay={x}:{y}[{out}];")
            cur = out
        g += (f"[src]scale={L['video_w']}:{L['video_h']},setsar=1[fg];"
              f"[{cur}][fg]overlay=(W-w)/2:(H-h)/2+({off}):shortest=1,format=yuv420p[comp]")
    g += ";[comp]ass=sub.ass:fontsdir=fonts[v]" if has_sub else ";[comp]null[v]"
    return g


def encoder_args(name, S):
    if name == "h264_nvenc":
        # GPU 인코더: libx264 의 CRF 대신 -cq (품질 고정에 가깝게)
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq",
                "-rc", "vbr", "-cq", str(S["crf"]), "-b:v", "0",
                "-spatial_aq", "1", "-temporal_aq", "1"]
    if name == "h264_videotoolbox":
        # 맥(Apple GPU): CRF 가 없어 비트레이트로 품질을 정합니다. -allow_sw = 소프트웨어로도 시도
        return ["-c:v", "h264_videotoolbox", "-b:v", "8M", "-maxrate", "12M",
                "-bufsize", "24M", "-allow_sw", "1", "-prio_speed", "1"]
    if name == "h264_qsv":
        # 인텔 내장 GPU (v2.2.0): CRF 대신 -global_quality (ICQ) · veryfast
        return ["-c:v", "h264_qsv", "-preset", "veryfast",
                "-global_quality", str(S["crf"])]
    if name == "h264_amf":
        # AMD GPU (v2.2.0): -qp_i/-qp_p (고정 양자화) · speed · 실패하면 make_short 가 libx264 로
        return ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp",
                "-qp_i", str(S["crf"]), "-qp_p", str(S["crf"])]
    # CPU(libx264) 로 인코딩할 때 — GPU 인코더가 없는 PC 는 화면이 오래 멈추지 않도록
    # 변환 속도를 우선합니다(medium → veryfast). 화질 차이는 눈에 띄지 않습니다.
    return ["-c:v", "libx264", "-preset", CPU_X264_PRESET, "-crf", str(S["crf"])]


def make_short(ffmpeg, video, start, dur, out, images, has_sub, tmp, S, L=None, bg=None,
               ffprobe=None, probe=None):
    """영상 한 개 만들기 — 실제로 쓴 인코더 이름을 돌려줍니다.
    v1.4.0 — 음량 정규화(-14 LUFS) · 출력 자동 검증을 함께 합니다."""
    global _nvenc_broken
    if probe is None:
        probe = et.probe_media(ffprobe, video) if ffprobe else {}
    # 작업 폴더(cwd)를 바꿔 실행하므로 상대 경로는 미리 절대 경로로 바꿔 둡니다
    video, out = Path(video).resolve(), Path(out).resolve()
    img_args, idx, bg_idx = image_inputs(images, bg)
    head = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        *([] if LOG_HOOK else ["-stats"]),
        "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
        *img_args,
        "-filter_complex", build_filter(idx, has_sub, S, L, bg_idx),
        "-map", "[v]", "-map", "0:a:0?", "-t", f"{dur:.3f}",
    ]
    audio = []
    if S.get("음량정규화") and probe.get("has_audio", True):
        audio = et.loudnorm_args(S.get("음량LUFS", -14), S.get("음량TP", -1.0))
    tail = [*audio, "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(out)]
    enc = video_encoder(ffmpeg, S)
    tries = [enc] if enc == "libx264" else [enc, "libx264"]
    detail = ""
    for i, name in enumerate(tries):
        log(f"  영상 만드는 중... ({encoder_label(name)})")
        # v2.1.9 — 인코딩 프로세스를 기억해 두어 창을 닫을 때 바로 끊습니다
        r = run_tracked(head + encoder_args(name, S) + tail, cwd=str(tmp),
                        creationflags=NOWIN, stderr=subprocess.PIPE)
        if r.returncode == 0:
            if S.get("출력검증") and ffprobe:
                chk = et.verify_output(ffprobe, out, expect_duration=dur,
                                       width=가로, height=세로,
                                       need_audio=bool(probe.get("has_audio")))
                if chk["ok"]:
                    log(f"  ✔ 출력 확인: {chk['size'] / 1024 / 1024:.1f}MB · "
                        f"{(chk['info'].get('duration') or 0):.1f}초 · "
                        f"{chk['info'].get('width')}x{chk['info'].get('height')} · "
                        f"소리 {'있음' if chk['info'].get('has_audio') else '없음'}")
                else:
                    log("  ⚠ 출력 확인에서 문제를 찾았습니다: " + " / ".join(chk["problems"])[:300])
            return name
        detail = (r.stderr or b"").decode("utf-8", "replace").strip()[-500:]
        if i + 1 < len(tries):
            log("  ※ GPU 인코딩에 실패해 CPU(libx264)로 다시 만듭니다.")
            if name != "libx264":
                _GPU_BROKEN.add(name)          # v2.2.0 — 다음 구간부터는 이 인코더를 건너뜀
            if name == "h264_nvenc":
                _nvenc_broken = True
    raise RuntimeError("ffmpeg 오류" + (f": {detail}" if detail else ""))


def layout_for(ffprobe, video, images, S, vsize=None):
    sizes = [image_size(ffprobe, p) for p in (images or ())]
    while len(sizes) < 3:
        sizes.append(None)
    return compute_layout(S, vsize or (probe_size(ffprobe, video) if ffprobe else None),
                          sizes[0], sizes[1], sizes[2])


def image_size(ffprobe, path):
    """이미지 크기 — ffprobe 가 있으면 그것으로, 없으면 Pillow 로"""
    if not path:
        return None
    return (probe_size(ffprobe, path) if ffprobe else pil_size(path)) or pil_size(path)


# ---------------------------------------------------------------- 미리보기
PV_SAMPLE_TEXT = "말자막은 이 자리에 이렇게 나옵니다"


def sample_chunks(text=None):
    """미리보기용 예시 자막 (두 번째 단어가 강조된 순간)"""
    text = text or PV_SAMPLE_TEXT
    ws = [(i * 0.6, (i + 1) * 0.6, (" " if i else "") + w) for i, w in enumerate(text.split())]
    if len(ws) > 1:
        ws[0] = (0.0, 0.0, ws[0][2])
        ws[1] = (0.0, 0.6, ws[1][2])
    return [[0, 5, text, ws]]


def _pil_font(path, size, korean=False):
    """Pillow 글꼴 — 지정 파일 > 프로그램 글꼴 폴더 > 시스템 글꼴"""
    try:
        from PIL import ImageFont
    except Exception:
        return None
    cands = []
    if path:
        cands.append(resolve(path))
    cands += [글꼴폴더 / "BMJUA_ttf.ttf", 글꼴폴더 / "malgun.ttf"]
    if korean:
        cands += [Path(r"C:\Windows\Fonts\malgun.ttf"), Path(r"C:\Windows\Fonts\malgunbd.ttf"),
                  Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
                  Path("/usr/share/fonts/truetype/unfonts-core/UnDotum.ttf")]
    cands += [Path(r"C:\Windows\Fonts\arialbd.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    seen = set()
    for c in cands:
        if not c or str(c) in seen:
            continue
        seen.add(str(c))
        try:
            if Path(c).exists():
                return ImageFont.truetype(str(c), size)
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _rgb(hexrgb, fallback=(0, 0, 0)):
    h = (hexrgb or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", h):
        return fallback
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _pil_text_size(draw, text, font, stroke=0):
    try:
        l, t, r, b = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
        return r - l, b - t
    except Exception:
        try:
            return font.getlength(text), getattr(font, "size", 24)
        except Exception:
            return len(text) * 12, 24


def dummy_frame_png(path, size=DUMMY_SIZE, label="샘플 화면"):
    """원본 영상을 고르지 않아도 배치를 볼 수 있게 만드는 가짜 프레임 (1920x1080)"""
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("RGB", (w, h), (24, 26, 31))
    d = ImageDraw.Draw(im)
    for y in range(h):
        k = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=(int(20 + 26 * k), int(22 + 28 * k), int(27 + 34 * k)))
    step = max(1, w // 16)
    for x in range(0, w + 1, step):
        d.line([(x, 0), (x, h)], fill=(42, 46, 54))
    for y in range(0, h + 1, step):
        d.line([(0, y), (w, y)], fill=(42, 46, 54))
    cx, cy, r = w // 2, h // 2 - int(h * 0.05), int(h * 0.12)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(122, 130, 142), width=max(4, r // 20))
    tx = r * 0.34
    d.polygon([(cx - tx, cy - r * 0.5), (cx - tx, cy + r * 0.5), (cx + r * 0.55, cy)],
              fill=(148, 156, 168))
    font = _pil_font(None, int(h * 0.075), korean=True)
    text = f"{label}  (원본 영상 없음)"
    try:
        tw, th = _pil_text_size(d, text, font)
        d.text((cx - tw / 2, cy + r + int(h * 0.08) - th / 2), text, font=font, fill=(206, 212, 220))
    except Exception:
        pass
    font2 = _pil_font(None, int(h * 0.035), korean=False)
    try:
        tw, th = _pil_text_size(d, f"{w} x {h}", font2)
        d.text((cx - tw / 2, cy - r - int(h * 0.1) - th), f"{w} x {h}", font=font2, fill=(130, 138, 150))
    except Exception:
        pass
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def _preview_ffmpeg(ffmpeg, src, start, images, title, S, out_png, L, tmp, size, is_image=False, bg=None):
    if not ffmpeg:
        raise RuntimeError("ffmpeg 없음")
    sample = sample_chunks() if S["자막"] else []
    has_overlay = bool(sample or title)
    if has_overlay:
        write_overlay(sample, title, 5, tmp, S, None, L, animate=False)
    img_args, idx, bg_idx = image_inputs(images, bg)
    g = build_filter(idx, has_overlay, S, L, bg_idx)
    g = g[:-3] + f",scale={size[0]}:{size[1]}:flags=lanczos,setsar=1[v]"
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if is_image:
        cmd += ["-i", str(src)]
    else:
        cmd += ["-ss", f"{start:.3f}", "-t", "1", "-i", str(src)]
    cmd += [*img_args, "-filter_complex", g, "-map", "[v]", "-frames:v", "1", str(out_png)]
    r = run_tracked(cmd, cwd=str(tmp), creationflags=NOWIN,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0 or not Path(out_png).exists():
        raise RuntimeError("미리보기 실패: " + (r.stderr or b"").decode("utf-8", "replace")[-300:])
    return out_png


def open_photo(path):
    """사진 열기 — 핸드폰 사진의 EXIF 회전 정보를 반영 (ffmpeg 이 자동으로 돌리는 것과 같게)"""
    from PIL import Image, ImageOps
    im = Image.open(path)
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    return im.convert("RGB")


def cover_resize(im, W, H):
    """사진을 비율 그대로 W×H 에 꽉 채우고(cover) 넘치는 부분을 가운데 기준으로 잘라 냄
    — ffmpeg 의 scale=…:force_original_aspect_ratio=increase,crop=… 와 같은 계산"""
    from PIL import Image
    scale = max(W / max(1, im.width), H / max(1, im.height))
    nw, nh = max(W, int(round(im.width * scale))), max(H, int(round(im.height * scale)))
    im = im.resize((nw, nh), Image.LANCZOS)
    x, y = (nw - W) // 2, (nh - H) // 2
    return im.crop((x, y, x + W, y + H))


def _preview_pillow(out_png, frame_path, images, title, S, L, size, sample=None, bg=None):
    """ffmpeg 없이(또는 실패 시) Pillow 로 같은 배치를 그립니다 — 영상이 없을 때 쓰는 길"""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 가로, 세로
    frame = Image.open(frame_path).convert("RGB")
    vw, vh = frame.size
    sw, sh, sx, sy = source_window(S, vw, vh)        # ffmpeg 의 crop=w:h:x:y 와 같은 값
    crop = frame.crop((sx, sy, sx + sw, sy + sh))    # 확대·이동·자르기를 반영한 창

    if S["화면모드"] == "blur":
        scale = max(W / crop.width, H / crop.height)
        base = crop.resize((max(W, int(crop.width * scale)), max(H, int(crop.height * scale))),
                           Image.LANCZOS)
        base = base.crop(((base.width - W) // 2, (base.height - H) // 2,
                          (base.width - W) // 2 + W, (base.height - H) // 2 + H))
        # v2.2.0 — ffmpeg 필터와 같이 1/4 크기에서 흐리게 → 확대 (미리보기도 빨라집니다)
        base = base.resize((max(2, W // 4), max(2, H // 4)), Image.BILINEAR)
        base = base.filter(ImageFilter.GaussianBlur(6))
        base = base.resize((W, H), Image.BILINEAR)
        base = Image.eval(base, lambda v: int(v * 0.9))
    elif S["화면모드"] == "crop":
        scale = max(W / crop.width, H / crop.height)
        base = crop.resize((max(W, int(crop.width * scale)), max(H, int(crop.height * scale))),
                           Image.LANCZOS)
        base = base.crop(((base.width - W) // 2, (base.height - H) // 2,
                          (base.width - W) // 2 + W, (base.height - H) // 2 + H))
    elif S["화면모드"] == "image" and bg and Path(bg).is_file():
        try:
            base = cover_resize(open_photo(bg), W, H)
        except Exception as e:
            log(f"  배경 사진을 읽지 못했습니다 — 배경색으로 대신합니다: {e}")
            base = Image.new("RGB", (W, H), _rgb(S["배경색"], (0, 0, 0)))
    else:
        base = Image.new("RGB", (W, H), _rgb(S["배경색"], (0, 0, 0)))

    canvas = base.copy()
    if S["화면모드"] != "crop":
        # 상·하단 로고(최대 3개) — compute_layout(ffmpeg 과 같은 계산)이 준 자리 그대로
        for path, key in (((images[0] if len(images) > 0 else None), "top_box"),
                          ((images[1] if len(images) > 1 else None), "bot_box"),
                          ((images[2] if len(images) > 2 else None), "bot_box2")):
            box = L.get(key) if isinstance(L, dict) else None
            if not path or not box or not Path(path).exists():
                continue
            try:
                im = Image.open(path).convert("RGBA")
                w, h, x, y = box
                if im.size != (w, h):
                    im = im.resize((w, h), Image.LANCZOS)
                canvas.paste(im, (x, y), im)
            except Exception:
                continue
        # 영상 — compute_layout 이 준 크기·위치 그대로 (ffmpeg overlay 와 똑같이)
        dw, dh = int(L.get("video_w") or 0), int(L.get("video_h") or 0)
        if dw < 2 or dh < 2:
            k = min(W / crop.width, H / crop.height)
            dh, dw = max(1, int(crop.height * k)), max(1, int(crop.width * k))
        fg = crop.resize((dw, dh), Image.LANCZOS)
        vy = int(L.get("video_y", (H - dh) / 2 + S["세로이동"]))
        canvas.paste(fg, ((W - dw) // 2, vy))
    canvas = canvas.convert("RGB")
    d = ImageDraw.Draw(canvas)

    # 제목
    if title:
        fsize = title_font_size(S, title)
        font = _pil_font(S.get("제목글꼴파일"), fsize, korean=True)
        lines = ass_escape(title).split("|")
        stroke = int(round(S["제목테두리두께"]))
        lh = int(fsize * 1.18)
        y0 = title_place_y(S, L, title) - lh * len(lines) / 2 + lh / 2
        for i, line in enumerate(lines):
            try:
                d.text((W // 2, int(y0 + i * lh)), line, font=font,
                       fill=_rgb(S["제목색"], (43, 255, 43)), anchor="mm",
                       stroke_width=stroke, stroke_fill=_rgb(S["제목테두리색"], (0, 0, 0)))
            except Exception:
                pass

    # 말자막 예시
    if S["자막"]:
        sample = sample or sample_chunks()
        text = sample[0][2]
        words = text.split()
        fsize = int(S["글자크기"])
        font = _pil_font(S.get("글꼴파일"), fsize, korean=True)
        hi_word = 1 if (S["반응형"] and len(words) > 1) else -1
        stroke = max(0, int(round(S["테두리두께"]))) if S["자막스타일"] == "테두리" else 0
        widths = [_pil_text_size(d, w, font)[0] for w in words]
        space = _pil_text_size(d, " ", font)[0]
        total = sum(widths) + space * (len(words) - 1)
        tw, th = _pil_text_size(d, text, font)
        y = L["sub_y"]
        if S["자막스타일"] == "바":
            bh = int(S["바높이"])
            d.rectangle([0, int(y - bh / 2), W, int(y + bh / 2)], fill=_rgb(S["박스색"], (255, 255, 255)))
        elif S["자막스타일"] == "박스":
            pad = int(round(S["테두리두께"]))
            d.rectangle([(W - tw) / 2 - pad, y - th / 2 - pad, (W + tw) / 2 + pad, y + th / 2 + pad],
                        fill=_rgb(S["박스색"], (255, 255, 255)))
        x = (W - total) / 2
        for i, w in enumerate(words):
            fill = _rgb(highlight_color(S), (232, 37, 31)) if i == hi_word else _rgb(S["글자색"], (0, 0, 0))
            try:
                d.text((x, y), w, font=font, fill=fill, anchor="lm",
                       stroke_width=stroke, stroke_fill=_rgb(S["테두리색"], (0, 0, 0)))
            except Exception:
                pass
            x += widths[i] + space
    out = canvas.resize(tuple(size), Image.LANCZOS)
    Path(out_png).parent.mkdir(parents=True, exist_ok=True)
    out.save(out_png)
    return out_png


def render_preview(ffmpeg, video, start, images, title, S, out_png, ffprobe=None,
                   size=(540, 960), subtitle_sample=None, bg=None):
    """한 장 미리보기를 PNG 로 저장.
    - 원본 영상이 있으면 그 첫 장면 위에 제목·예시 자막을 입혀서 (ffmpeg)
    - 영상을 고르지 않았으면 샘플 화면을 만들어 같은 방식으로 (ffmpeg, 안 되면 Pillow)
    bg = 배경 사진 (image 모드) — 비우면 설정.ini 배경이미지 > 배경/배경.* 에서 찾음"""
    out_png = Path(out_png)
    video = Path(video) if video else None
    images = tuple(images or ())
    if len(images) < 3:
        images = images + (None,) * (3 - len(images))
    if bg is None and S["화면모드"] == "image":
        bg = find_background(S)
    vsize = None
    if video:
        vsize = probe_size(ffprobe, video) if ffprobe else None
        if not vsize:
            vsize = DUMMY_SIZE
    L = compute_layout(S, vsize or DUMMY_SIZE, image_size(ffprobe, images[0]),
                       image_size(ffprobe, images[1]), image_size(ffprobe, images[2]))
    with tracked_tempdir("shorts_pv_") as t:
        tmp = Path(t)
        if video:
            res = _preview_ffmpeg(ffmpeg, video, start, images, title, S, out_png, L, tmp,
                                  size, is_image=False, bg=bg)
            return et.draw_safe_zone(res, enabled=bool(S.get("안전영역")))
        dummy = tmp / "dummy.png"
        dummy_frame_png(dummy)
        if ffmpeg:
            try:
                res = _preview_ffmpeg(ffmpeg, dummy, 0.0, images, title, S, out_png, L, tmp,
                                      size, is_image=True, bg=bg)
                return et.draw_safe_zone(res, enabled=bool(S.get("안전영역")))
            except Exception as e:
                log(f"  ※ ffmpeg 미리보기가 안 되어 그림으로 대신합니다: {e}")
        res = _preview_pillow(out_png, dummy, images, title, S, L, size, subtitle_sample, bg=bg)
        return et.draw_safe_zone(res, enabled=bool(S.get("안전영역")))


# ---------------------------------------------------------------- 처리 흐름
def is_stable(path, wait=2.0):
    try:
        s1 = path.stat().st_size
        time.sleep(wait)
        s2 = path.stat().st_size
        with open(path, "rb"):
            pass
        return s1 == s2 and s1 > 0
    except OSError:
        return False


def unique_move(src, dst_dir):
    dst = dst_dir / src.name
    i = 1
    while dst.exists():
        dst = dst_dir / f"{src.stem}_{i}{src.suffix}"
        i += 1
    shutil.move(str(src), str(dst))


def process(ffmpeg, ffprobe, video, timefile):
    S = load_settings()
    jobs = parse_time_file(timefile, S["기본길이"])
    render_jobs(ffmpeg, ffprobe, video, jobs, S, find_images(S), upload_cb=upload_callback(S))
    unique_move(video, 처리완료)
    unique_move(timefile, 처리완료)


자막기록 = BASE / "자막기록"


def cache_key(video, start, dur):
    import hashlib
    return hashlib.md5(f"{Path(video).resolve()}|{start:.2f}|{dur:.2f}".encode("utf-8")).hexdigest()


def load_cache(key):
    p = 자막기록 / f"{key}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except Exception:
        return None


def save_cache(key, chunks):
    try:
        자막기록.mkdir(exist_ok=True)
        (자막기록 / f"{key}.json").write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        log(f"  (자막 기록 저장 실패: {e})")


def retime_words(a, b, text):
    """고친 자막 줄: 글자 길이에 비례해 단어 시간을 다시 나눔 (반응형 강조용)"""
    toks = text.split()
    if not toks or b <= a:
        return []
    weights = [len(t) + 1 for t in toks]
    total, acc, out, t0 = sum(weights), 0, [], a
    for i, (tok, w) in enumerate(zip(toks, weights)):
        acc += w
        t1 = a + (b - a) * acc / total
        out.append([t0, t1, (" " if i else "") + tok])
        t0 = t1
    return out


def render_jobs(ffmpeg, ffprobe, video, jobs, S, images, out_dir=None, should_stop=None, edit_cb=None,
                upload_cb=None, bg=None):
    """영상 하나에서 여러 구간을 쇼츠로 제작. images = (상단, 하단). 만든 파일 목록을 돌려줌
    edit_cb(번호, 전체수, 제목, 시작, 길이, 자막목록, 기록에서불러옴) -> 고친 목록 / 'retry' / None(취소)
    upload_cb(파일, 제목) -> {ok, url, error, ...}  (있으면 제작 직후 유튜브에 올림)"""
    out_dir = Path(out_dir) if out_dir else 완성
    out_dir.mkdir(parents=True, exist_ok=True)
    total = video_duration(ffprobe, video)
    made = []
    images = list(images or []) + [None] * (3 - len(images or []))
    top, bot, bot2 = images[0], images[1], images[2]
    if bg is None and S["화면모드"] == "image":        # 배경 사진 — UI 에서 고른 값 > 설정.ini > 배경/배경.*
        bg = find_background(S, quiet=False)
    if bg and S["화면모드"] != "image":
        log("  ※ 배경 사진은 화면모드가 'image'일 때만 깔립니다 — 지금은 쓰지 않습니다.")
    L = layout_for(ffprobe, video, images, S)
    probe = et.probe_media(ffprobe, video) if ffprobe else {}
    if probe.get("hdr"):
        if et.has_filter(ffmpeg, "zscale"):
            L["hdr"] = True
            log("  HDR 영상입니다 — SDR 색으로 맞춰 만듭니다(톤매핑).")
        else:
            log("  ※ HDR 영상이지만 ffmpeg 에 zscale 이 없어 색이 조금 다를 수 있습니다.")
    log(f"  상단: {top.name if top else '없음'} / 하단: {bot.name if bot else '없음'}"
        f" / 하단2: {bot2.name if bot2 else '없음'}"
        f" / 자막: {'켜짐 (' + S['모델'] + ')' if S['자막'] else '꺼짐'}"
        + (f" / 원본 자르기 위 {S['위자르기']:g}% 아래 {S['아래자르기']:g}%"
           if S["위자르기"] or S["아래자르기"] else "")
        + (f" / 확대 {float(S.get('원본확대', 100) or 100):g}%"
           f" (좌우 {float(S.get('가로이동', 0) or 0):+g}% · 위아래 {float(S.get('원본세로이동', 0) or 0):+g}%)"
           if (float(S.get("원본확대", 100) or 100) > 100.5
               or abs(float(S.get("가로이동", 0) or 0)) >= 0.5
               or abs(float(S.get("원본세로이동", 0) or 0)) >= 0.5) else ""))
    logo_rows = (("상단", top, L["top_box"], "상단크기", L["top_h"]),
                 ("하단", bot, L["bot_box"], "하단크기", L["bot_h"]),
                 ("하단2", bot2, L["bot_box2"], "하단2크기", L["bot_h"]))
    for where, p, box, size_key, room in logo_rows:
        if not p:
            continue
        if box:
            w, h, x, y = box
            zoom = float(S.get(size_key, 100) or 100)
            extra = f" · 크기 {zoom:g}%" if abs(zoom - 100) >= 0.5 else ""
            log(f"  {where} 로고: {p.name} → {w}x{h}px, 가로 {x}px·위에서 {y}px"
                f" (빈 자리 1080x{room}px){extra}")
        elif S["화면모드"] in ("crop", "image"):
            log(f"  {where} 로고: {p.name} — '꽉 채우기' 모드에서는 들어가지 않습니다.")
        else:
            log(f"  {where} 로고: {p.name} — 영상이 화면을 다 써서 넣을 자리가 없습니다.")
    log("  가속: " + gpu_status(ffmpeg, S)["summary"])
    if S["화면모드"] == "image":
        log(f"  배경 사진: {bg.name if bg else '없음 — 배경색으로 채웁니다'}")
        if bg:
            log("    1080x1920 에 비율 그대로 꽉 채우고(cover) 넘치는 부분은 가운데 기준으로 자릅니다")

    for idx, (start, dur, label) in enumerate(jobs, 1):
        if should_stop and should_stop():
            log("  중지했습니다.")
            break
        if total is not None:
            if start >= total:
                raise ValueError(f"시작 시간({start:.0f}초)이 영상 길이({total:.0f}초)보다 깁니다.")
            dur = min(dur, total - start)
        safe_label = re.sub(r'[\\/:*?"<>|]', "_", label.replace("|", " "))[:40]
        name = video.stem + (f"_쇼츠{idx}" if len(jobs) > 1 else "") + (f"_{safe_label}" if safe_label else "")
        out = out_dir / f"{name}.mp4"
        title = label if S["제목"] else ""
        log(f"  ▶ {idx}/{len(jobs)}: {fmt_time(start)} ~ {fmt_time(start + dur)} ({dur:.0f}초) → {out.name}"
            + (f"  (제목: {title.replace('|', ' ')})" if title else ""))

        with tracked_tempdir("shorts_") as t:
            tmp = Path(t)
            # v1.4.0 — 무음·공백 자동 컷: 긴 정적을 뺀 임시 영상으로 바꿔서 만듭니다
            src_video, src_start, src_dur = Path(video), float(start), float(dur)
            seg_list = [(float(start), float(start + dur))]
            silence_used = False
            if S.get("무음컷") and probe.get("has_audio"):
                sil = et.detect_silences(ffmpeg, src_video, start, dur,
                                         S.get("무음임계", -35), S.get("무음최소", 0.8))
                keep = et.keep_ranges(sil, 0.0, dur, S.get("무음여백", 0.15))
                kept = et.ranges_duration(keep)
                log(f"  무음 {len(sil)}곳 탐지 — 남길 길이 {kept:.1f}초 / {dur:.1f}초")
                if keep and 0.3 < kept < dur - 0.2:
                    if kept < max(1.0, dur * 0.25):
                        log(f"  ※ 무음이 너무 많아(남는 길이 {kept:.1f}초) 무음 컷을 건너뜁니다.")
                    else:
                        abs_keep = [(start + a, start + b) for a, b in keep]
                        try:
                            new_dur = et.compact_silence(ffmpeg, src_video, tmp / "무음컷.mp4",
                                                         abs_keep, has_audio=True, log=log)
                            src_video, src_start, src_dur = tmp / "무음컷.mp4", 0.0, new_dur
                            seg_list = abs_keep
                            silence_used = True
                        except Exception as e:
                            log(f"  ※ 무음 컷을 하지 못해 원본 그대로 만듭니다: {e}")
            Lj = dict(L)
            chunks = []
            if S["자막"]:
                key = cache_key(video, start, dur) + ("_s" if silence_used else "")
                cached = load_cache(key) if edit_cb else None
                while True:
                    if cached is not None:
                        chunks, from_cache, cached = cached, True, None
                        log(f"  이전에 수정한 자막을 불러왔습니다 ({len(chunks)}줄)")
                    else:
                        chunks, from_cache = make_chunks(
                            transcribe(ffmpeg, src_video, src_start, src_dur, tmp, S), S), False
                        log(f"  자막 {len(chunks)}줄 생성" if chunks else "  인식된 말이 없습니다.")
                    if not edit_cb:
                        break
                    log("  자막 확인·수정 창에서 확인해 주세요...")
                    res = edit_cb(idx, len(jobs), label, start, src_dur, chunks, from_cache)
                    if res == "retry":
                        log("  다시 인식합니다...")
                        continue
                    if res is None:
                        log("  제작을 취소했습니다.")
                        return made
                    chunks = res
                    save_cache(key, chunks)
                    log(f"  자막 확정: {len(chunks)}줄")
                    break
            has_overlay = bool(chunks or title)
            if has_overlay:
                # .srt 를 영상 옆(같은 이름)에 두면 재생기가 자동으로 불러와 자막이 2개로 보이므로 하위 폴더에 저장
                srt_out = (out.parent / "자막파일" / f"{out.stem}.srt") if S["srt저장"] else None
                write_overlay(chunks, title, src_dur, tmp, S, srt_out, Lj)
            make_short(ffmpeg, src_video, src_start, src_dur, out, images, has_overlay, tmp, S, Lj,
                       bg=bg, ffprobe=ffprobe, probe=probe)
            # v1.4.0 — 다빈치 리졸브·프리미어용 프로젝트(XML) + 자막(SRT)
            if S.get("NLE내보내기"):
                try:
                    res = nle.export_nle(out.parent / "NLE", out.stem, Path(video), seg_list,
                                         chunks, fps=float(probe.get("fps") or 30),
                                         width=가로, height=세로, title=title.replace("|", " "),
                                         has_audio=bool(probe.get("has_audio")), source_duration=total)
                    log(f"  ✔ 편집용 프로젝트: NLE\\{res['xml'].name}"
                        + (f" + {res['srt'].name}" if res.get("srt") else ""))
                except Exception as e:
                    log(f"  ※ 편집용 프로젝트를 만들지 못했습니다: {e}")
        made.append(out)
        log(f"  ✔ 저장: {out}")
        if upload_cb:
            log("  ▶ 유튜브 업로드 중...")
            try:
                res = upload_cb(out, title)
            except Exception as e:          # 업로드 실패해도 만든 파일은 그대로 둔다
                res = {"ok": False, "error": str(e), "path": str(out), "url": ""}
            res = res if isinstance(res, dict) else {"ok": bool(res)}
            if res.get("ok"):
                log(f"  ✔ 유튜브 업로드 완료: {res.get('url') or res.get('video_id')}")
            else:
                log(f"  ✖ 유튜브 업로드 실패: {res.get('error') or '알 수 없는 오류'}")
                log("  (만든 쇼츠 파일은 '완성' 폴더에 그대로 있습니다)")
    return made


def ensure_dirs():
    seed_data_dir()
    for d in (입력, 완성, 처리완료, 배경폴더, 프리셋폴더):
        d.mkdir(parents=True, exist_ok=True)


# 꾸러미 안에 들어 있는 안내문·그림 — 첫 실행 때 쓰는 폴더로 복사해 둔다
SEED_FILES = ("사용법.txt", "맥_사용법.txt", "THIRD_PARTY_LICENSES.txt", "이용권_계약서.txt",
              "license_config.json", "후원_QR.png", "아이콘.png")


def seed_data_dir():
    """처음 실행 때 꾸러미 안의 글꼴·배경·안내문을 쓰는 폴더(BASE)로 한 번 복사합니다.
    이미 있는 파일은 건드리지 않습니다(사용자가 넣은 글꼴·안내문을 덮어쓰지 않음).
    맥 .app 처럼 꾸러미가 읽기 전용인 때만 동작합니다."""
    if not FROZEN or RES.resolve() == BASE.resolve():
        return []
    made = []
    try:
        BASE.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        log(f"※ 프로그램 폴더를 만들지 못했습니다({BASE}): {e}")
        return made
    for name in ("글꼴", "배경"):
        src, dst = RES / name, BASE / name
        if not src.is_dir():
            continue
        try:
            dst.mkdir(parents=True, exist_ok=True)
        except Exception:
            continue
        for f in src.iterdir():
            if f.is_file() and not (dst / f.name).exists():
                try:
                    shutil.copy2(f, dst / f.name)
                    made.append(f"{name}/{f.name}")
                except Exception:
                    pass
    for name in SEED_FILES:
        src, dst = RES / name, BASE / name
        if src.is_file() and not dst.exists():
            try:
                shutil.copy2(src, dst)
                made.append(name)
            except Exception:
                pass
    if made:
        log(f"처음 실행 준비: {BASE} 에 글꼴·배경·안내문 {len(made)}개를 복사했습니다.")
    return made


def res_path(name):
    """안내문·그림 같은 읽기 전용 파일 — 쓰는 폴더에 있으면 그것, 없으면 꾸러미 안"""
    p = BASE / name
    if p.exists():
        return p
    q = RES / name
    return q if q.exists() else p


def main():
    ensure_dirs()
    load_settings()  # 설정.ini 가 없으면 만들어 둠
    ensure_default_presets()

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        log("ffmpeg를 찾을 수 없습니다. '실행.bat'을 먼저 실행하세요.")
        input("엔터를 누르면 종료합니다...")
        return

    log(f"쇼츠 자동 제작기 시작 — '{입력}' 폴더를 지켜보는 중 (종료: Ctrl+C)")
    log("가속: " + gpu_status(ffmpeg, load_settings())["summary"])
    watch_loop(ffmpeg, ffprobe)


def watch_loop(ffmpeg, ffprobe, should_stop=lambda: False):
    """'입력' 폴더 감시: 영상 + 같은 이름 .txt 가 생기면 제작"""
    ensure_dirs()
    failed, waiting = {}, set()

    while not should_stop():
        for video in sorted(입력.iterdir()):
            if not video.is_file() or video.suffix.lower() not in VIDEO_EXT:
                continue
            timefile = video.with_suffix(".txt")
            if not timefile.exists():
                if video not in waiting:
                    log(f"'{video.name}' 발견 — '{timefile.name}' 시간 파일을 기다립니다.")
                    waiting.add(video)
                continue
            key = (video.stat().st_mtime, timefile.stat().st_mtime)
            if failed.get(video) == key or not is_stable(video):
                continue
            waiting.discard(video)
            log(f"제작 시작: {video.name}")
            try:
                process(ffmpeg, ffprobe, video, timefile)
                log(f"완료: {video.name}  → '완성' 폴더 확인")
            except Exception as e:
                failed[video] = key
                log(f"실패: {video.name} — {e}")
                log("  시간 파일을 고쳐서 저장하면 다시 시도합니다.")
        for _ in range(10):
            if should_stop():
                return
            time.sleep(0.5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("종료합니다.")
