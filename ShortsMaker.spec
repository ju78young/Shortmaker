# -*- mode: python ; coding: utf-8 -*-
"""쇼츠 메이커 v2 — PyInstaller 빌드 설정 (ShortsMaker.spec)

  build_exe.bat 을 더블클릭하면 이 파일로 dist\\ShortsMaker\\ShortsMaker.exe 를 만듭니다.
  (onedir = 폴더형. 첫 실행 때 ffmpeg·음성 인식 모델만 내려받으므로 빠르게 뜹니다.)

  · 글꼴·프리셋·배경·설정·license_config.json·THIRD_PARTY_LICENSES.txt·후원 QR 그림은
    exe 옆(배포 폴더)에 그대로 복사합니다. (프로그램이 exe 폴더를 기준으로 읽습니다)
  · 음성 인식(faster-whisper)·유튜브 받기(yt-dlp)·유튜브 업로드(python-client) 라이브러리는 exe 안에 함께 묶습니다.
    → 구매자가 파이썬을 설치할 필요가 없습니다.
"""

import os
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

APP_NAME = "ShortsMaker"
PROJECT = Path(SPECPATH).resolve()          # 이 spec 이 있는 폴더 = 프로그램 소스 폴더

# ---------------------------------------------------------------- 묶을 라이브러리
binaries, datas, hiddenimports = [], [], []

# 프로그램 안에서 늦게(필요할 때) 불러오는 라이브러리들 — 정적 분석이 놓칠 수 있어 직접 모읍니다
for pkg in ("faster_whisper", "ctranslate2", "av", "tokenizers", "huggingface_hub",
            "onnxruntime", "numpy", "yt_dlp", "googleapiclient", "google_auth_oauthlib",
            "google_auth_httplib2", "httplib2", "certifi", "requests",
            # v2.1.6 — 큐시트 사진 읽기(OCR): 라이브러리·기본 모델을 함께 묶음
            "rapidocr_onnxruntime", "pyclipper", "shapely", "yaml"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:                      # 설치가 안 된 패키지는 건너뜀
        print(f"[spec] {pkg}: 묶지 못했습니다 ({e})")

hiddenimports += [
    "license_manager", "license_ui", "bootstrap", "youtube_uploader", "cohere_stt",
    "mode_ui", "landscape_maker", "thumbnail_maker", "ui_widgets", "updater",
    "layout_prefs", "layout_editor", "pattern_segments", "article_match",
    "net_ssl", "scroll_util", "certifi", "live_stt", "live_video", "studio_detect", "face_anchor",
    "auto_validate",
    "face_insight", "end_screen", "newsdesk_sync", "preview_play", "gdrive_copy",
    # v2.1.5 — 장면 전환(TransNetV2) · 앱 안 미리보기 · 얼굴/끝 화면 뽑기 (늦게 import)
    "transnet", "preview_player", "face_extract",
    # v2.1.6 — 큐시트 사진 읽기(OCR, 늦게 import)
    "cue_ocr",
    "tkinter", "tkinter.ttk", "tkinter.scrolledtext", "tkinter.filedialog",
    "tkinter.messagebox", "tkinter.colorchooser", "tkinter.simpledialog",
]

# 함께 들어가면 좋은 작은 파일들 (exe 옆에도 따로 복사되지만, 없을 때를 대비한 사본)
for name in ("license_config.json", "THIRD_PARTY_LICENSES.txt", "사용법.txt",
             "이용권_계약서.txt", "아이콘.png", "후원_QR.png"):
    p = PROJECT / name
    if p.exists():
        datas.append((str(p), "."))

# ---------------------------------------------------------------- 빌드
a = Analysis(
    [str(PROJECT / "ShortsMaker.pyw")],
    pathex=[str(PROJECT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # v1.5.5 — Cohere(torch·transformers)는 프로그램에 묶지 않습니다 (cohere_stt 워커가 따로)
    excludes=["pytest", "IPython", "matplotlib", "scipy", "pandas",
              "torch", "torchaudio", "transformers", "accelerate", "soundfile", "librosa"],
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = PROJECT / "아이콘.ico"
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                 # 콘솔 창 없는 GUI 실행파일
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon) if icon.exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

# ---------------------------------------------------------------- 배포 폴더 정리
# exe 옆에 프로그램이 쓰는 폴더·설정·안내문·후원 QR 그림을 그대로 둡니다.
DIST = Path(DISTPATH) / APP_NAME
RUNTIME_DIRS = ["글꼴", "프리셋", "배경"]
RUNTIME_FILES = ["설정.ini", "사용법.txt", "license_config.json",
                 "THIRD_PARTY_LICENSES.txt", "이용권_계약서.txt",
                 "후원_QR.png", "아이콘.png", "아이콘.ico"]
EMPTY_DIRS = ["입력", "완성", "처리완료"]


def _copy_runtime() -> None:
    if not DIST.exists():
        print(f"[spec] 배포 폴더가 없습니다: {DIST}")
        return
    for name in RUNTIME_DIRS:
        src = PROJECT / name
        if src.is_dir():
            shutil.copytree(src, DIST / name, dirs_exist_ok=True)
    for name in RUNTIME_FILES:
        src = PROJECT / name
        if src.is_file():
            shutil.copy2(src, DIST / name)
    for name in EMPTY_DIRS:
        (DIST / name).mkdir(exist_ok=True)
    print(f"[spec] 배포 폴더 준비 완료: {DIST}")


_copy_runtime()
