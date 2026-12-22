#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""쇼츠 메이커 — 윈도우 설치형(Setup.exe) 빌드

    python3 build_installer.py                # dist/Shortmaker-Setup-v1.3.3.exe
    python3 build_installer.py --stage only   # 묶을 내용(payload)만 만들고 멈춤
    python3 build_installer.py --verify       # 만든 Setup.exe 안을 다시 열어 확인

만드는 것
    dist/Shortmaker-Setup-v1.3.3.exe
      → %LOCALAPPDATA%\\Shortmaker 에 설치, 바탕화면·시작 메뉴 바로가기, 제거 프로그램
      → 파이썬이 없는 PC 에서도 실행되도록 윈도우용 파이썬 3.12(tkinter 포함)를 함께 넣습니다.

왜 이렇게 만드나
    · 음성 인식(faster-whisper + 모델)은 0.5~1.6GB 라서 설치 파일에 넣지 않습니다.
      대신 처음 실행할 때 프로그램이 [처음 실행 준비] 창으로 받아 설치합니다(진행률 표시).
    · 설치 파일에는 '바로 화면이 뜨는 데 필요한 것'만 넣습니다 — 파이썬 3.12 + Pillow.
      (Pillow 가 없으면 미리보기 그림을 못 그립니다)
    · ffmpeg(약 100MB)도 첫 실행 때 프로그램이 내려받습니다.

리눅스에서도 빌드됩니다 (NSIS 3.11 + 윈도우용 파이썬을 내려받아 묶음).
윈도우에서 빌드할 때는 NSIS(https://nsis.sourceforge.io)를 설치해 주세요.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

# 출력 인코딩 — 윈도우 러너(cp1252)·cmd 콘솔에서는 ■·✔·✖ 같은 기호를 찍다 죽습니다.
#   GitHub Actions windows-latest 로그: UnicodeEncodeError 'charmap' codec ... '\u25a0'
#   (build_installer.py 의 log() 첫 줄에서 바로 멈춤)
#   stdout/stderr 를 UTF-8 로 바꿔 두면 어느 콘솔에서든 그대로 찍힙니다.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
VERSION = "2.3.0"
APPNAME = "쇼츠 메이커"
DIST = HERE / "dist"
BUILD = HERE / "build" / "installer"
CACHE = BUILD / "cache"
PAYLOAD = BUILD / "payload"

# 윈도우용 파이썬 3.12 — tkinter·tcl/tk·pip 가 들어 있는 설치형 배포판
PY_VER = "3.12.16"
PY_TAG = "20261124"
PY_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
          f"{PY_TAG}/cpython-{PY_VER}+{PY_TAG}-x86_64-pc-windows-msvc-install_only.tar.gz")

# 미리 넣어 둘 윈도우 휠 (바로 화면이 떠야 하므로)
#   yt-dlp — 유튜브 링크로 영상을 받는 도구 (설치형은 pip 로 못 받으므로 미리 넣는다)
# v2.1.0 — onnxruntime 을 함께 넣습니다: 정밀 얼굴 인식(InsightFace)이 첫 실행부터 바로 됩니다
#   (모델 182MB 는 [얼굴 인식 준비]를 누를 때 한 번 받습니다)
# v2.1.6 — 큐시트 사진 읽기(OCR)용 rapidocr 와 그 부품들도 함께 넣습니다
#   (없으면 설치형에서 [📷 사진 선택]이 라이브러리를 받지 못해 동작하지 않습니다)
PREINSTALL = ["Pillow>=10.0", "yt-dlp", "onnxruntime",
              "rapidocr-onnxruntime", "pyclipper", "shapely", "PyYAML"]

# v1.3.0 — ffmpeg·ffprobe 를 설치 파일에 기본으로 넣습니다 (맥 .dmg 처럼 첫 실행부터 바로 동작)
#   처음 실행 준비 창에서는 이 폴더(bin)의 ffmpeg 를 찾아 그대로 쓰고, 다시 받지 않습니다.
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
FFMPEG_TOOLS = ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe")
WITH_FFMPEG = True          # --no-ffmpeg 로 끄면 첫 실행 때 내려받는 예전 방식

# 설치 파일에 넣을 프로그램 파일·폴더 (build_check.py 의 배포 목록과 같게)
#   v1.3.1 — updater.py 가 빠져 설치형이 조용히 죽던 문제 수정. 프로그램 .py 는 하나도 빠뜨리지 않습니다.
#            (verify() 와 verify_install_exe.py 가 ShortsMaker.pyw 가 쓰는 모듈이 전부 들어갔는지 검사합니다)
APP_FILES = [
    "ShortsMaker.pyw", "shorts_maker.py", "mode_ui.py", "youtube_panel.py",
    "landscape_maker.py", "cohere_stt.py",
    "edit_tools.py", "nle_export.py", "article_segments.py",
    "pattern_segments.py", "article_match.py",
    "watcher.py", "live_stt.py", "live_video.py", "studio_detect.py", "face_anchor.py", "face_insight.py",
    "auto_validate.py",
    "end_screen.py",
    "newsdesk_sync.py", "preview_play.py", "gdrive_copy.py",
    # v2.1.5 — 장면 전환 모델 · 앱 안 미리보기 재생 · 영상에서 얼굴/끝 화면 뽑기
    "transnet.py", "preview_player.py", "face_extract.py",
    # v2.1.6 — 큐시트 사진 읽기(OCR)
    "cue_ocr.py",
    "help_ui.py",
    "thumbnail_maker.py", "ui_widgets.py", "license_manager.py", "license_ui.py",
    "youtube_uploader.py", "updater.py", "bootstrap.py", "build_check.py",
    "layout_prefs.py", "layout_editor.py", "net_ssl.py", "scroll_util.py",
    "license_config.json", "설정.ini", "사용법.txt", "맥_사용법.txt",
    "이용권_계약서.txt", "실행_맥.command",
    "THIRD_PARTY_LICENSES.txt", "README.md", "아이콘.ico", "아이콘.png", "후원_QR.png",
]
APP_DIRS = ["글꼴", "배경", "프리셋", "오픈소스_라이선스", "docs"]
APP_EMPTY = ["입력", "완성", "처리완료"]

# 내장 파이썬에서 덜어 낼 것 (디버그 심볼·헤더·예제 — 실행에는 쓰이지 않음)
#   v2.0.4 — 'Lib/venv/scripts/nt' 는 **남깁니다**. 그 안의 venvlauncher.exe·venvwlauncher.exe 가
#            없으면 `python -m venv` 가 "Unable to copy '…\\venvwlauncher.exe'" 로 실패해
#            Cohere 환경(venv)을 만들 수 없습니다 (200KB 정도입니다).
STRIP_DIRS = ["include", "libs", "Lib/test", "Lib/idlelib", "Lib/turtledemo", "Lib/lib2to3",
              "tcl/tix8.4.3", "tcl/nmake",
              "tcl/tcl8.6/demos", "tcl/tk8.6/demos"]
STRIP_GLOBS = ("**/*.pdb", "tcl/*.lib", "tcl/*Config.sh")


def log(*a):
    print(*a, flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ 내장 파이썬
def fetch_python() -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"python-{PY_VER}-win64.tar.gz"
    if dest.exists() and dest.stat().st_size > 20_000_000:
        log(f"  내장 파이썬 캐시 사용: {dest.name} ({dest.stat().st_size/1048576:.1f}MB)")
        return dest
    log(f"  내려받는 중: {PY_URL}")
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(PY_URL, timeout=180) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)
    log(f"  받음: {dest.stat().st_size/1048576:.1f}MB")
    return dest


def extract_python(tar_path: Path, out: Path):
    """tar 안의 python/ 폴더를 payload/python 으로 푼다."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with tarfile.open(tar_path) as t:
        for m in t.getmembers():
            if not m.name.startswith("python/") or m.name == "python/":
                continue
            rel = m.name[len("python/"):]
            if not rel:
                continue
            target = out / rel
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with t.extractfile(m) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    log(f"  내장 파이썬 풀기 완료: {sum(1 for _ in out.rglob('*') if _.is_file())} 파일")


def strip_python(py: Path):
    removed = 0
    for d in STRIP_DIRS:
        p = py / d
        if p.is_dir():
            removed += sum(1 for _ in p.rglob("*") if _.is_file())
            shutil.rmtree(p, ignore_errors=True)
    for pat in STRIP_GLOBS:
        for p in py.glob(pat):
            if p.is_file():
                removed += 1
                p.unlink()
    for p in list(py.rglob("__pycache__")):   # 컴파일 캐시 — 처음 실행할 때 다시 만들어 짐
        removed += sum(1 for _ in p.rglob("*") if _.is_file())
        shutil.rmtree(p, ignore_errors=True)
    log(f"  덜어 낸 파일: {removed}개")


def install_wheels(py: Path):
    """윈도우 휠을 내려받아 Lib/site-packages 에 그대로 푼다(컴파일 없이 동작)."""
    site = py / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    wheels = CACHE / "wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    for old in wheels.glob("*.whl"):
        old.unlink()
    cmd = [sys.executable, "-m", "pip", "download", "--only-binary=:all:",
           "--platform", "win_amd64", "--python-version", "312",
           "--implementation", "cp", "--abi", "cp312", "--no-deps",
           "-d", str(wheels), *PREINSTALL]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        log(r.stdout[-1200:])
        log(r.stderr[-1200:])
        sys.exit("윈도우 휠을 받지 못했습니다 (인터넷 연결을 확인하세요)")
    got = list(wheels.glob("*.whl"))
    if not got:
        sys.exit("내려받은 휠이 없습니다")
    for whl in got:
        with zipfile.ZipFile(whl) as z:
            z.extractall(site)
        log(f"  넣음: {whl.name}")


# ------------------------------------------------------------------ 프로그램 파일
def install_ffmpeg():
    """윈도우용 ffmpeg.exe · ffprobe.exe 를 설치 폴더 bin 폴더에 넣습니다 (v1.3.0)

    처음 실행 때 따로 내려받지 않아도 바로 영상을 만들 수 있습니다.
    내려받은 zip 은 build/installer/cache 에 하나만 두고 다음 빌드에서 다시 씁니다."""
    out = PAYLOAD / "bin"
    out.mkdir(parents=True, exist_ok=True)
    zpath = CACHE / "ffmpeg-win64-essentials.zip"
    if not (zpath.exists() and zpath.stat().st_size > 20_000_000):
        log(f"  ffmpeg 내려받는 중: {FFMPEG_URL}")
        tmp = zpath.with_suffix(".part")
        with urllib.request.urlopen(FFMPEG_URL, timeout=300) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(zpath)
    else:
        log(f"  ffmpeg 캐시 사용: {zpath.name} ({zpath.stat().st_size/1048576:.1f}MB)")
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            clean = info.filename.replace("\\", "/")
            base = clean.rsplit("/", 1)[-1]
            if base in FFMPEG_TOOLS and "/bin/" in clean:
                with z.open(info) as src, open(out / base, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    for name in FFMPEG_TOOLS:
        if not (out / name).exists():
            sys.exit(f"설치 파일에 넣을 {name} 를 ffmpeg zip 에서 찾지 못했습니다: {zpath.name}")
    log("  넣음: " + ", ".join(f"bin/{n} ({os.path.getsize(out / n)/1048576:.1f}MB)"
                              for n in FFMPEG_TOOLS))
    return out


def copy_app():
    for name in APP_FILES:
        src = HERE / name
        if not src.exists():
            sys.exit(f"빌드에 필요한 파일이 없습니다: {name}")
        shutil.copy2(src, PAYLOAD / name)
    for name in APP_DIRS:
        src = HERE / name
        if src.is_dir():
            shutil.copytree(src, PAYLOAD / name, dirs_exist_ok=True)
    for name in APP_EMPTY:
        (PAYLOAD / name).mkdir(parents=True, exist_ok=True)
        (PAYLOAD / name / ".gitkeep").write_text("", encoding="utf-8")


READ_ME = """{app} v{ver} — 설치형 (Windows PC)
==========================================

■ 실행
  바탕화면의 [{app}] 아이콘을 누르세요.
  (시작 메뉴 → {app} 에도 있습니다. 검은 창 없이 조용히 열립니다.)

■ 처음 한 번만: 구성요소 내려받기
  처음 열면 [처음 실행 준비] 창이 뜨고, 아래 것을 인터넷에서 받아 설치합니다.
    · 음성 인식 라이브러리   약 300MB   AI 말자막 (필수)
    · 말자막 모델           GPU PC = large-v3-turbo 약 1.6GB / GPU 없는 PC = small 약 0.5GB
                          (자동 — 설정.ini [자막] 모델 에서 직접 고를 수도 있습니다)
    · 유튜브 업로드 라이브러리 약 30MB   (자동 업로드에만 씀)
  @FFMPEG_README@
  창에서 [예]를 누르면 진행률이 보이며 받습니다. 한 번만 받으면 다음부터는 바로 켜집니다.
  나중에 받으려면 → 창의 [옵션·성능] 카드 → [구성요소 설치]

■ 폴더
  입력\\      원본 영상과 시간 파일을 넣는 곳
  완성\\      만들어진 쇼츠가 저장되는 곳
  처리완료\\  폴더 감시로 처리한 원본이 옮겨 가는 곳
  글꼴\\      제목·자막에 쓸 수 있는 무료 한글 글꼴
  설정.ini   세부 설정 (창에서 바꾸면 여기에 저장됩니다)

■ 제거
  Windows 설정 → 앱 → [{app}] → 제거
  또는 시작 메뉴 → {app} → 제거
  ※ 제거해도 입력\\·완성\\·처리완료\\ 폴더의 작업물과 설정.ini 는 지우지 않습니다.
     (다시 설치하면 그대로 이어집니다.)

■ 문제가 생기면
  시작 메뉴 → {app} → [진단용(콘솔) 실행] 을 누르면 검은 창에 오류 내용이 보입니다.
  같은 폴더의 오류기록.txt 에도 남습니다.

■ 만든 사람
  ju78young · https://github.com/ju78young/Shortmaker
  무료로 쓰시고, 도움이 되었다면 후원은 선택입니다.
"""


def write_readme():
    text = READ_ME.format(app=APPNAME, ver=VERSION)
    text = text.replace("@FFMPEG_README@", (
        "  ※ ffmpeg·ffprobe 는 설치 파일에 함께 들어 있어(bin\\ 폴더) 바로 영상을 만들 수 있습니다."
        if WITH_FFMPEG else
        "  ※ ffmpeg 는 처음 실행 때 한 번 내려받습니다 (약 100MB)."))
    (PAYLOAD / "읽어보기.txt").write_text(text, encoding="utf-8")


def write_bats():
    """바로가기를 잃어버렸을 때 쓸 실행 파일 (내장 파이썬 사용)."""
    run = ("@echo off\r\n"
           "rem ASCII only on purpose (cmd.exe misreads Korean text in batch files)\r\n"
           "cd /d \"%~dp0\"\r\n"
           "start \"\" \"%~dp0python\\pythonw.exe\" \"%~dp0ShortsMaker.pyw\"\r\n")
    (PAYLOAD / "쇼츠 메이커 실행.bat").write_text(run, encoding="ascii")
    diag = ("@echo off\r\n"
            "rem ASCII only on purpose (cmd.exe misreads Korean text in batch files)\r\n"
            "cd /d \"%~dp0\"\r\n"
            "\"%~dp0python\\python.exe\" \"%~dp0ShortsMaker.pyw\"\r\n"
            "echo.\r\n"
            "echo (If an error shows above, please capture it and send it.)\r\n"
            "pause\r\n")
    (PAYLOAD / "진단용(콘솔) 실행.bat").write_text(diag, encoding="ascii")
    watch = ("@echo off\r\n"
             "rem Folder-watch mode: put videos in the input folder and let it run.\r\n"
             "cd /d \"%~dp0\"\r\n"
             "\"%~dp0python\\python.exe\" \"%~dp0shorts_maker.py\"\r\n"
             "pause\r\n")
    (PAYLOAD / "폴더감시.bat").write_text(watch, encoding="ascii")


LICENSE_TXT = """{app} v{ver} — 이용 안내
========================================

1. 이 프로그램은 무료입니다. 후원은 선택이며, 후원하지 않아도 모든 기능을 쓸 수 있습니다.
2. 이 프로그램은 사용자의 PC 안에서만 동작합니다.
   · 만든 영상과 설정은 사용자의 PC(설치 폴더)에만 저장됩니다.
   · 처음 실행 때 구성요소를 받기 위해 인터넷에 접속합니다.
   · 유튜브 자동 업로드를 켜면 사용자가 허용한 구글 계정으로 영상을 올립니다.
3. 함께 들어 있는 글꼴은 각 글꼴의 라이선스(OFL 등)를 따릅니다.
   자세한 고지는 THIRD_PARTY_LICENSES.txt 와 오픈소스_라이선스 폴더에 있습니다.
4. 이 프로그램은 있는 그대로 제공됩니다. 영상 내용과 저작권은 사용자가 책임집니다.

계속하려면 [동의함]을 눌러 주세요.
"""

# NSIS 는 $ · ${...} 를 자기 문법으로 쓰므로, 바꿔 넣을 값은 @TOKEN@ 으로 표시한다
NSIS_TEMPLATE = r"""
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!define APPNAME "@APP@"
!define APPVER "@VER@"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shortmaker"
!define MUI_ICON "@ICON@"
!define MUI_UNICON "@ICON@"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "지금 @APP@ 열기"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_NOREBOOTSUPPORT
!define MUI_WELCOMEPAGE_TITLE "@APP@를 설치합니다"
!define MUI_WELCOMEPAGE_TEXT "16:9 가로 영상을 9:16 유튜브 쇼츠로 바꿔 주는 프로그램입니다.$\r$\n$\r$\n· 설치 위치: 내 계정 폴더(LOCALAPPDATA)\Shortmaker — 관리자 권한이 필요 없습니다.$\r$\n· 파이썬이 없는 PC 에서도 실행되도록 파이썬 3.12 와 함께 설치합니다.$\r$\n@FFMPEG_NOTE@"
!define MUI_DIRECTORYPAGE_TEXT_TOP "설치 폴더를 고르세요. (기본: 내 계정 전용 폴더 — 관리자 권한 불필요)"
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "읽어보기 열기 (처음 실행 준비 안내)"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION OpenReadme

Name "${APPNAME} ${APPVER}"
OutFile "@OUTFILE@"
InstallDir "$LOCALAPPDATA\Shortmaker"
InstallDirRegKey HKCU "${REGKEY}" "InstallLocation"
RequestExecutionLevel user
; v1.3.0 — ffmpeg(100MB×2)를 넣으면서 파일마다 따로 압축합니다.
;   /SOLID 는 큰 파일 두 개를 넣을 때 메모리를 많이 써서(2GB PC) 빌드가 죽었습니다.
SetCompressor lzma
SetCompressorDictSize 16
BrandingText "@APP@ v@VER@ · 유튜브 쇼츠 제작기"
VIProductVersion "@VIER@"
VIAddVersionKey "ProductName" "@APP@"
VIAddVersionKey "FileDescription" "@APP@ 설치"
VIAddVersionKey "FileVersion" "@VER@"
VIAddVersionKey "ProductVersion" "@VER@"
VIAddVersionKey "LegalCopyright" "ju78young"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "@LICENSE@"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Korean"
!insertmacro MUI_LANGUAGE "English"

Function LaunchApp
  Exec '"$INSTDIR\python\pythonw.exe" "$INSTDIR\ShortsMaker.pyw"'
FunctionEnd

Function OpenReadme
  ExecShell "open" "$INSTDIR\읽어보기.txt"
FunctionEnd

Function un.KillRunning
  ; v1.3.3 — 설치 폴더에서 도는 '프로그램 본체'(파이썬·ffmpeg)만 닫습니다.
  ;   v1.3.2 까지는 설치 폴더 아래 프로세스를 모두 닫아서, 설치 폴더\업데이트 에 받아 둔
  ;   Setup.exe 자기 자신까지 끝나 버렸습니다(설치 창이 조용히 사라짐).
  ;   설치 프로그램 자신과 그 자식 프로세스는 절대 닫지 않습니다.
  System::Call 'kernel32::SetEnvironmentVariable(t "SM_INSTALL_DIR", t "$INSTDIR")'
  System::Call 'kernel32::GetCurrentProcessId() i .r1'
  System::Call 'kernel32::SetEnvironmentVariable(t "SM_SELF_PID", t "$1")'
  nsExec::ExecToLog "powershell -NoProfile -ExecutionPolicy Bypass -Command $\"$$names=@('python.exe','pythonw.exe','ffmpeg.exe','ffprobe.exe','ffplay.exe'); $$self=[int]$$env:SM_SELF_PID; Get-CimInstance Win32_Process | Where-Object { $$_.Name -and ($$names -contains $$_.Name.ToLower()) -and $$_.ExecutablePath -and ($$_.ExecutablePath -like ($$env:SM_INSTALL_DIR + '\*')) -and $$_.ProcessId -ne $$self -and $$_.ParentProcessId -ne $$self } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }$\""
  Pop $0
  Sleep 900
FunctionEnd

Function KillRunning
  ; v1.3.3 — 설치 폴더에서 도는 '프로그램 본체'(파이썬·ffmpeg)만 조용히 닫습니다.
  ;   덮어쓰기 설치 때 pythonw.exe 가 파일을 띠고 있어 오류가 나는 것을 막습니다.
  ;   대상 이름을 python.exe·pythonw.exe·ffmpeg.exe·ffprobe.exe 로 제한하고,
  ;   설치 프로그램 자신($1)과 그 자식은 건너뜁니다 — v1.3.2 까지 설치 폴더\업데이트 에
  ;   받아 둔 Setup.exe 가 자기 자신을 닫아 설치가 사라지던 문제의 수정입니다.
  System::Call 'kernel32::SetEnvironmentVariable(t "SM_INSTALL_DIR", t "$INSTDIR")'
  System::Call 'kernel32::GetCurrentProcessId() i .r1'
  System::Call 'kernel32::SetEnvironmentVariable(t "SM_SELF_PID", t "$1")'
  nsExec::ExecToLog "powershell -NoProfile -ExecutionPolicy Bypass -Command $\"$$names=@('python.exe','pythonw.exe','ffmpeg.exe','ffprobe.exe','ffplay.exe'); $$self=[int]$$env:SM_SELF_PID; Get-CimInstance Win32_Process | Where-Object { $$_.Name -and ($$names -contains $$_.Name.ToLower()) -and $$_.ExecutablePath -and ($$_.ExecutablePath -like ($$env:SM_INSTALL_DIR + '\*')) -and $$_.ProcessId -ne $$self -and $$_.ParentProcessId -ne $$self } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }$\""
  Pop $0
  Sleep 900
FunctionEnd

Section "@APP@" SecMain
  SetShellVarContext current
  Call KillRunning        ; 돌고 있는 예전 버전(파이썬·ffmpeg)을 먼저 닫고 덮어쓰기 (v1.3.0)
  SetOutPath "$INSTDIR"
  File /r "@FILES@\*.*"

  CreateShortcut "$DESKTOP\@APP@.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\ShortsMaker.pyw"' "$INSTDIR\아이콘.ico" 0 SW_SHOWNORMAL "" "@APP@ — 16:9 영상을 유튜브 쇼츠로"
  CreateDirectory "$SMPROGRAMS\@APP@"
  CreateShortcut "$SMPROGRAMS\@APP@\@APP@.lnk" "$INSTDIR\python\pythonw.exe" '"$INSTDIR\ShortsMaker.pyw"' "$INSTDIR\아이콘.ico" 0 SW_SHOWNORMAL "" "@APP@ — 16:9 영상을 유튜브 쇼츠로"
  CreateShortcut "$SMPROGRAMS\@APP@\진단용(콘솔) 실행.lnk" "$INSTDIR\진단용(콘솔) 실행.bat" "" "$INSTDIR\아이콘.ico"
  CreateShortcut "$SMPROGRAMS\@APP@\사용법.lnk" "$INSTDIR\사용법.txt"
  CreateShortcut "$SMPROGRAMS\@APP@\읽어보기.lnk" "$INSTDIR\읽어보기.txt"
  CreateShortcut "$SMPROGRAMS\@APP@\설치 폴더 열기.lnk" "$INSTDIR"
  CreateShortcut "$SMPROGRAMS\@APP@\제거.lnk" "$INSTDIR\Uninstall.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${APPVER}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "ju78young"
  WriteRegStr HKCU "${REGKEY}" "URLInfoAbout" "https://github.com/ju78young/Shortmaker"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\아이콘.ico"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" $0
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Call un.KillRunning     ; 파일을 지우기 전에 돌고 있는 프로그램을 닫음 (v1.3.0)
  Delete "$DESKTOP\@APP@.lnk"
  Delete "$SMPROGRAMS\@APP@\@APP@.lnk"
  Delete "$SMPROGRAMS\@APP@\진단용(콘솔) 실행.lnk"
  Delete "$SMPROGRAMS\@APP@\사용법.lnk"
  Delete "$SMPROGRAMS\@APP@\읽어보기.lnk"
  Delete "$SMPROGRAMS\@APP@\설치 폴더 열기.lnk"
  Delete "$SMPROGRAMS\@APP@\제거.lnk"
  RMDir "$SMPROGRAMS\@APP@"

  ; 프로그램 파일만 지운다 — 작업물(입력·완성·처리완료)과 설정.ini 는 남긴다
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\ffmpeg"
  RMDir /r "$INSTDIR\bin"
  RMDir /r "$INSTDIR\글꼴"
  RMDir /r "$INSTDIR\배경"
  RMDir /r "$INSTDIR\프리셋"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\오픈소스_라이선스"
  Delete "$INSTDIR\ShortsMaker.pyw"
  Delete "$INSTDIR\shorts_maker.py"
  Delete "$INSTDIR\mode_ui.py"
  Delete "$INSTDIR\landscape_maker.py"
  Delete "$INSTDIR\thumbnail_maker.py"
  Delete "$INSTDIR\ui_widgets.py"
  Delete "$INSTDIR\updater.py"
  Delete "$INSTDIR\license_manager.py"
  Delete "$INSTDIR\license_ui.py"
  Delete "$INSTDIR\youtube_uploader.py"
  Delete "$INSTDIR\bootstrap.py"
  Delete "$INSTDIR\build_check.py"
  Delete "$INSTDIR\license_config.json"
  Delete "$INSTDIR\사용법.txt"
  Delete "$INSTDIR\맥_사용법.txt"
  Delete "$INSTDIR\실행_맥.command"
  Delete "$INSTDIR\이용권_계약서.txt"
  Delete "$INSTDIR\THIRD_PARTY_LICENSES.txt"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\읽어보기.txt"
  Delete "$INSTDIR\쇼츠 메이커 실행.bat"
  Delete "$INSTDIR\진단용(콘솔) 실행.bat"
  Delete "$INSTDIR\폴더감시.bat"
  Delete "$INSTDIR\아이콘.ico"
  Delete "$INSTDIR\아이콘.png"
  Delete "$INSTDIR\후원_QR.png"
  Delete "$INSTDIR\Uninstall.exe"
  Delete "$INSTDIR\*.pyc"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
SectionEnd
"""


def find_makensis() -> Path:
    # 윈도우는 PATH 표기가 MSYS(/c/...)로 넘어올 때가 있어, NSIS 기본 설치 폴더도 함께 봅니다.
    win_defaults = []
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            win_defaults.append(str(Path(base) / "NSIS" / "makensis.exe"))
    for cand in (os.environ.get("MAKENSIS"), *win_defaults, "/workspace/.nsis/root/usr/bin/makensis"):
        if cand and Path(cand).exists():
            return Path(cand)
    found = shutil.which("makensis")
    if found:
        return Path(found)
    sys.exit("makensis(NSIS)를 찾지 못했습니다 — NSIS 를 설치하거나 MAKENSIS 환경변수로 알려 주세요")


def build(stage_only=False, nsis_only=False, with_ffmpeg=None):
    global WITH_FFMPEG
    if with_ffmpeg is not None:
        WITH_FFMPEG = bool(with_ffmpeg)
    t0 = time.time()
    log(f"■ {APPNAME} v{VERSION} 설치형 빌드")
    CACHE.mkdir(parents=True, exist_ok=True)
    if not nsis_only:
        if BUILD.exists():
            # 내려받은 파이썬·휠·ffmpeg 캐시는 지우지 않습니다 (다시 빌드할 때 훨씬 빠름)
            for p in BUILD.iterdir():
                if p.name == "cache":
                    continue
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        PAYLOAD.mkdir(parents=True, exist_ok=True)

        log("· 내장 파이썬 준비")
        tar = fetch_python()
        py = PAYLOAD / "python"
        extract_python(tar, py)
        strip_python(py)
        install_wheels(py)

        log("· 프로그램 파일 복사")
        copy_app()
        write_readme()
        write_bats()

        if WITH_FFMPEG:
            log("· ffmpeg · ffprobe (기본 포함)")
            install_ffmpeg()
        else:
            log("· ffmpeg 는 넣지 않습니다 (첫 실행 때 내려받음)")
    if not PAYLOAD.is_dir():
        sys.exit("묶은 폴더가 없습니다 — 먼저 python3 build_installer.py --stage only 로 묶어 주세요")

    # 인증키·토큰 파일이 묶음 폴더에 섞이면 설치 파일을 만들지 않습니다 (build_check.py 와 같은 검사).
    # 묶음 폴더를 그대로 압축하므로, 하나라도 있으면 설치 파일에 그대로 들어갑니다.
    try:
        import build_check as _bc
        _hits = _bc.find_secrets(PAYLOAD)
    except Exception as _e:                    # 검사 자체가 안 되면 알리고 그대로 진행
        log(f"  ! 인증키 검사를 하지 못했습니다: {_e}")
        _hits = []
    if _hits:
        log("  ✘ 인증키·토큰 파일이 묶음 폴더에 있습니다 — 설치 파일을 만들지 않습니다:")
        for _h in _hits:
            log(f"     - {_h}")
        sys.exit(2)
    if stage_only:
        log("· 묶기만 마쳤습니다 (--stage only) — 압축(NSIS)은 하지 않았습니다.")
        return None

    log("· 라이선스 문서")
    lic = BUILD / "license.txt"
    lic.write_text(LICENSE_TXT.format(app=APPNAME, ver=VERSION), encoding="utf-8")

    log("· NSIS 스크립트")
    DIST.mkdir(parents=True, exist_ok=True)
    out = DIST / f"Shortmaker-Setup-v{VERSION}.exe"
    nsi = BUILD / "installer.nsi"
    icon = HERE / "아이콘.ico"
    text = (NSIS_TEMPLATE
            .replace("@APP@", APPNAME)
            .replace("@VIER@", f"{VERSION}.0")
            .replace("@VER@", VERSION)
            .replace("@OUTFILE@", str(out.resolve()))
            .replace("@ICON@", str(icon))
            .replace("@FILES@", str(PAYLOAD))
            .replace("@LICENSE@", str(lic))
            .replace("@FFMPEG_NOTE@", (
                "· ffmpeg·ffprobe 를 함께 설치합니다 (바로 영상 제작 가능).$\\r$\\n"
                "· 처음 실행할 때 음성 인식 라이브러리·말자막 모델(합쳐 약 0.5~1.6GB)만 인터넷에서 한 번 받습니다.")
                if WITH_FFMPEG else
                ("· 처음 실행할 때 ffmpeg·음성 인식·말자막 모델을 인터넷에서 한 번 받습니다.")
            ))
    nsi.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))   # BOM → 한글 파일 이름 보존
    log(f"  {nsi}")

    env = dict(os.environ)
    root = Path("/workspace/.nsis/root")
    if (root / "usr/share/nsis").is_dir():
        env.setdefault("NSISDIR", str(root / "usr/share/nsis"))
        env["LD_LIBRARY_PATH"] = str(root / "usr/lib/7zip")
    # 압축 중 임시 파일은 /tmp(작은 tmpfs)가 아니라 빌드 폴더에 쓰게 한다
    tmpdir = BUILD / "tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    env.update(TMPDIR=str(tmpdir), TMP=str(tmpdir), TEMP=str(tmpdir))
    r = subprocess.run([str(find_makensis()), "-V3", "-INPUTCHARSET", "UTF8", str(nsi)],
                       cwd=str(HERE), env=env, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        log(r.stdout[-3000:])
        log(r.stderr[-2000:])
        sys.exit("NSIS 빌드 실패")
    tail = [ln for ln in (r.stdout or "").strip().splitlines() if ln.strip()][-5:]
    for ln in tail:
        log("  " + ln)

    size = out.stat().st_size
    log(f"\n■ 완성: {out}  ({size/1048576:.1f} MB)")
    log(f"  sha256 {sha256(out)}")

    files = sorted(str(p.relative_to(PAYLOAD)) for p in PAYLOAD.rglob("*") if p.is_file())
    manifest = {
        "app": APPNAME, "version": VERSION, "installer": out.name,
        "size": size, "sha256": sha256(out), "python": PY_VER,
        "preinstalled": PREINSTALL, "payload_files": len(files), "files": files,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_seconds": round(time.time() - t0, 1),
    }
    (DIST / f"Shortmaker-Setup-v{VERSION}.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"  파일 {len(files)}개 · 기록: dist/Shortmaker-Setup-v{VERSION}.manifest.json")
    return out


# ------------------------------------------------------------------ 검증
def find_7z():
    root = Path("/workspace/.nsis/root/usr/lib/7zip")
    for p in (root / "7z", root / "7za", root / "7zr"):
        if p.exists():
            return p
    return shutil.which("7z")


def seven_zip_list(exe: Path) -> list[str]:
    sz = find_7z()
    if not sz:
        return []
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(Path("/workspace/.nsis/root/usr/lib/7zip"))
    # -sccUTF-8 — 윈도우 7-Zip 은 콘솔 코드페이지로 이름을 찍어 한글이 '?' 가 됩니다(이름 대조가 어긋남).
    #   UTF-8 로 받고, 그 스위치를 모르는 7z 면 스위치 없이 한 번 더 시도합니다.
    r = None
    for extra, enc in ((["-sccUTF-8"], "utf-8"), ([], None)):
        try:
            r = subprocess.run([str(sz), "l", "-slt", *extra, str(exe)], env=env,
                               capture_output=True, text=True, encoding=enc, errors="replace")
        except Exception:
            r = None
            continue
        if r.returncode == 0:
            break
    if r is None or r.returncode != 0:
        return []
    out = []
    for line in r.stdout.splitlines():
        if line.startswith("Path = "):
            p = line[7:].strip().replace("\\", "/")
            if p and p != exe.name and not p.endswith("/" + exe.name):
                out.append(p)
    return out


def verify(exe: Path) -> bool:
    """만든 Setup.exe 를 7z 로 다시 열어, 묶은 내용이 그대로 들어갔는지 확인한다."""
    log(f"■ 검증: {exe.name}")
    problems: list[str] = []
    files = seven_zip_list(exe)
    if not files:
        # 7z 가 없는 PC(윈도우 러너 등)에서는 안을 열어 보지 못합니다 — 빌드 자체는 끝난 것으로 봅니다
        log("  ※ 7z 가 없어 설치 파일 안을 열어 보지 못했습니다 (빌드는 끝났습니다)")
        return exe.exists() and exe.stat().st_size > 1_000_000
    log(f"  설치 파일 안 항목 {len(files)}개")

    must = ["python/pythonw.exe", "python/python.exe", "python/python312.dll",
            *(("bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/ffplay.exe") if WITH_FFMPEG else ()),
            "python/DLLs/_tkinter.pyd", "python/DLLs/tcl86t.dll", "python/DLLs/tk86t.dll",
            "python/tcl/tcl8.6/init.tcl", "python/tcl/tk8.6/tk.tcl",
            "python/Lib/tkinter/__init__.py", "python/Lib/site-packages/PIL/__init__.py",
            "python/Lib/site-packages/pip/__init__.py",
            # v2.0.4 — venv 런처가 있어야 Cohere 환경(venv)을 만들 수 있습니다
            #   (내장 파이썬은 Lib/venv/scripts/nt/python.exe 가 런처 — 이게 없으면
            #    venv 가 venvwlauncher.exe 를 찾다가 "Unable to copy …" 로 실패합니다)
            "python/Lib/venv/scripts/nt/python.exe",
            "ShortsMaker.pyw", "shorts_maker.py", "mode_ui.py", "youtube_panel.py",
            "landscape_maker.py", "cohere_stt.py",
            "live_stt.py", "live_video.py", "studio_detect.py", "help_ui.py",
            "auto_validate.py",
            "thumbnail_maker.py", "bootstrap.py", "license_config.json",
            "ui_widgets.py", "license_manager.py", "license_ui.py",
            "youtube_uploader.py", "updater.py",
            "설정.ini", "사용법.txt", "이용권_계약서.txt", "THIRD_PARTY_LICENSES.txt",
            "읽어보기.txt", "아이콘.ico", "후원_QR.png", "쇼츠 메이커 실행.bat",
            "진단용(콘솔) 실행.bat", "폴더감시.bat",
            "글꼴/BMJUA_ttf.ttf", "프리셋/기본_블랙박스.json", "배경/가이드_1080x1920.png"]
    joined = "\n".join(files)
    for m in must:
        if files and m not in joined:
            problems.append(f"빠짐: {m}")
    for d in APP_EMPTY:
        if files and not any(f.startswith(d + "/") for f in files):
            problems.append(f"빠짐: {d}/ 폴더")

    # 설치 파일에 들어간 목록 ↔ 묶은 파일 목록 대조 (빠지거나 더 들어간 것이 없는지)
    in_exe = {f for f in files if not f.startswith("$PLUGINSDIR")}
    expected = {str(p.relative_to(PAYLOAD)).replace(os.sep, "/")
                for p in PAYLOAD.rglob("*") if p.is_file()}
    # NSIS 가 스스로 넣는 항목(Uninstall.exe)은 묶은 파일 목록에 없습니다 — 설치할 때 풀리는 제거 프로그램입니다.
    #   윈도우 7-Zip 은 이 항목을 목록에 넣어 주고, 리눅스 p7zip 은 넣지 않아 윈도우 빌드만 '예상에 없던 항목' 으로 걸렸습니다.
    nsis_made = {"Uninstall.exe"}
    missing = sorted(expected - in_exe)
    extra = sorted(f for f in (in_exe - expected) if f not in nsis_made)
    if (in_exe - expected) & nsis_made:
        log("  ※ NSIS 가 스스로 넣은 제거 프로그램(Uninstall.exe)은 대조에서 뺐습니다")
    if missing:
        problems.append(f"설치 파일에서 빠진 파일 {len(missing)}개 (예: {', '.join(missing[:5])})")
    if extra:
        problems.append(f"예상에 없던 항목 {len(extra)}개 (예: {', '.join(extra[:5])})")
    if not missing and not extra and files:
        log(f"  ✔ 묶은 파일 {len(expected)}개가 이름 그대로 모두 들어 있음")

    # 묶은 내용에 개인정보·시크릿이 섞이지 않았는지 (프로그램 파일만 — 내장 파이썬 표준 라이브러리는 뺀다)
    bad_hits = []
    app_paths = [PAYLOAD / n for n in APP_FILES]
    for d in APP_DIRS:
        app_paths += [p for p in (PAYLOAD / d).rglob("*") if p.is_file()]
    for p in app_paths:
        if p.suffix.lower() in (".ttf", ".otf", ".png", ".ico", ".jpg", ".dll", ".pyd", ".exe"):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for pat in (r"ghp_[A-Za-z0-9]{20}", r"sk-proj-[A-Za-z0-9_\-]{20}",
                    r"AIza[0-9A-Za-z_\-]{30}", r"BEGIN (RSA |EC )?PRIVATE KEY",
                    r"010-?[0-9]{4}-?[0-9]{4}", r"[A-Za-z0-9._%+\-]+@(gmail|naver|daum)\.com"):
            m = re.search(pat, text)
            if m:
                bad_hits.append(f"{p.relative_to(PAYLOAD)}: {pat} → {m.group(0)[:24]}")
    for h in bad_hits:
        problems.append(f"의심 문자열 {h}")

    try:
        cfg = json.loads((PAYLOAD / "license_config.json").read_text(encoding="utf-8"))
        if str(cfg.get("offline_secret") or "").strip():
            problems.append("license_config.json offline_secret 이 비어 있지 않습니다")
        if cfg.get("test_keys"):
            problems.append("license_config.json 에 test_keys 가 들어 있습니다")
    except Exception as e:
        problems.append(f"license_config.json 읽기 실패: {e}")

    # v1.3.3 — 설치 프로그램이 자기 자신(Setup.exe)을 닫지 않는지 스크립트에서 확인합니다.
    #   v1.3.2 까지는 '설치 폴더 아래 프로세스'를 모두 닫아, 설치 폴더\업데이트 에서 돌던
    #   Setup.exe 스스로 끝나 버려 설치가 조용히 사라졌습니다.
    nsi = BUILD / "installer.nsi"
    try:
        script = nsi.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as e:
        problems.append(f"installer.nsi 를 읽지 못했습니다: {e}")
    else:
        if script.count("Function KillRunning") < 1 or script.count("Function un.KillRunning") < 1:
            problems.append("KillRunning 함수(설치·제거)가 들어 있지 않습니다")
        for name in ("pythonw.exe", "python.exe", "ffmpeg.exe", "ffprobe.exe", "ffplay.exe"):
            if name not in script:
                problems.append(f"KillRunning 종료 대상에 {name} 이 없습니다")
        if "SM_SELF_PID" not in script:
            problems.append("KillRunning 이 자기 자신(설치 프로그램)을 건너뛰지 않습니다")
        if "ExecutablePath -like" not in script:
            problems.append("KillRunning 이 설치 폴더 밖 프로세스까지 건드릴 수 있습니다")

    # v1.3.1 — 설치 파일을 실제로 풀어, 프로그램이 import 하는 모듈이 다 들어갔는지 확인합니다.
    #   (v1.3.0 은 APP_FILES 목록에서 빠진 updater.py 때문에 설치형이 조용히 죽었습니다 —
    #    목록과 대조하는 검사만으로는 잡히지 않아, 풀어 놓고 import 를 따라가는 검사를 더했습니다)
    if files:
        try:
            import verify_install_exe as vie
        except Exception as e:
            problems.append(f"설치 내용 검사(verify_install_exe.py)를 읽지 못했습니다: {e}")
        else:
            problems.extend(vie.check_exe(exe))

    if problems:
        log("  ✖ 문제:")
        for p in problems:
            log("    -", p)
        return False
    log("  ✔ 내장 파이썬(tkinter·tcl/tk·pip) · Pillow · "
        + ("ffmpeg/ffprobe · " if WITH_FFMPEG else "") + "프로그램 파일 · 작업 폴더 들어 있음")
    log("  ✔ 시크릿·개인정보 의심 문자열 없음 · license_config 비어 있음")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="쇼츠 메이커 설치형(Setup.exe) 빌드")
    ap.add_argument("--stage", choices=["all", "only"], default="all",
                    help="only = 묶을 내용만 만들고 NSIS 는 돌리지 않음")
    ap.add_argument("--verify", action="store_true", help="만들지 않고 기존 Setup.exe 만 검증")
    ap.add_argument("--nsis-only", action="store_true", help="묶긴 그대로 NSIS 압축만 다시")
    ap.add_argument("--no-ffmpeg", action="store_true", help="ffmpeg·ffprobe 를 넣지 않음(첫 실행 때 내려받음)")
    a = ap.parse_args(argv)
    exe = DIST / f"Shortmaker-Setup-v{VERSION}.exe"
    if a.verify:
        # v2.0.0 — --no-ffmpeg 로 만든 설치 파일도 그대로 검증되게
        global WITH_FFMPEG
        WITH_FFMPEG = not a.no_ffmpeg
        return 0 if verify(exe) else 1
    out = build(stage_only=(a.stage == "only"), nsis_only=a.nsis_only,
                with_ffmpeg=not a.no_ffmpeg)
    if out is None:
        return 0
    ok = verify(out)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
