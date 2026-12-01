#!/bin/bash
# 쇼츠 메이커 v1.2.0 — 맥(macOS) 실행 파일
#
#   처음 한 번: Finder 에서 이 파일을 두 번 누르면 터미널이 열리고
#   필요한 것(파이썬 가상환경 · 라이브러리 · ffmpeg)을 확인해 준비한 뒤 프로그램을 켭니다.
#   두 번째부터는 준비를 건너뛰고 바로 켜집니다.
#
#   준비하는 것
#     · python3 (없으면 Xcode 명령줄 도구 설치를 안내)
#     · .venv 가상환경 + requirements.txt
#     · ffmpeg (Homebrew 가 있으면 brew install ffmpeg, 없으면 안내)
#
#   ffmpeg 없이도 썸네일·설정 화면은 열립니다. 영상 제작에만 ffmpeg 가 필요합니다.
set -u
cd "$(dirname "$0")" || exit 1

echo "================================================"
echo " 쇼츠 메이커 v1.2.0 — 맥(macOS) 준비"
echo "================================================"

# ---------------------------------------------------------------- 1) 파이썬
PY=""
for c in python3 python3.13 python3.12 python3.11; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "✖ python3 를 찾지 못했습니다."
  echo "  [설치] 를 누르거나 터미널에서  xcode-select --install  을 실행해 주세요."
  read -r -p "지금 설치 안내를 열까요? (y/N) " ans
  if [ "${ans:-N}" = "y" ] || [ "${ans:-N}" = "Y" ]; then
    xcode-select --install 2>/dev/null || open "https://www.python.org/downloads/macos/"
  fi
  read -r -p "준비가 끝났으면 Enter 를 누르세요… " _
  for c in python3 python3.13 python3.12 python3.11; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
  if [ -z "$PY" ]; then echo "✖ python3 가 없어 멈춥니다."; exit 1; fi
fi
echo "✔ 파이썬: $($PY --version 2>&1)"

# Tk(화면) 가 들어 있는지 — 없으면 안내만 하고 계속해 봅니다
if ! "$PY" -c "import tkinter" >/dev/null 2>&1; then
  echo "⚠ 이 파이썬에는 화면 도구(tkinter)가 없습니다."
  echo "  python.org 에서 받은 파이썬을 쓰거나  brew install python-tk  를 실행해 주세요."
fi

# ---------------------------------------------------------------- 2) ffmpeg
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "… ffmpeg 가 없습니다. (영상 자르기·합성에 필요)"
  if command -v brew >/dev/null 2>&1; then
    read -r -p "  Homebrew 로 지금 설치할까요? (y/N) " ans
    if [ "${ans:-N}" = "y" ] || [ "${ans:-N}" = "Y" ]; then
      brew install ffmpeg || echo "⚠ ffmpeg 설치에 실패했습니다 — 나중에 다시 실행해 주세요."
    fi
  else
    echo "  Homebrew 가 없습니다.  https://brew.sh  에서 설치한 뒤"
    echo "  터미널에서  brew install ffmpeg  를 실행해 주세요."
  fi
fi
command -v ffmpeg >/dev/null 2>&1 && echo "✔ ffmpeg: $(ffmpeg -version 2>/dev/null | head -1)"

# ---------------------------------------------------------------- 3) 가상환경 · 라이브러리
if [ ! -d ".venv" ]; then
  echo "… 처음 실행이라 가상환경(.venv)을 만듭니다 (1~2분)"
  "$PY" -m venv .venv || { echo "✖ 가상환경을 만들지 못했습니다."; exit 1; }
fi
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --upgrade pip --quiet

STAMP=".venv/.requirements.installed"
if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  echo "… 라이브러리를 받습니다 (처음 한 번, 몇 분 걸립니다)"
  if python -m pip install -r requirements.txt; then
    touch "$STAMP"
  else
    echo "⚠ 일부 라이브러리를 받지 못했습니다 — 프로그램은 켜지고, 필요한 것은 앱 안에서 다시 안내합니다."
  fi
fi

# ---------------------------------------------------------------- 4) 실행
echo "▶ 쇼츠 메이커를 켭니다…"
exec python ShortsMaker.pyw "$@"
