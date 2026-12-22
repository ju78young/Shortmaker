# -*- mode: python ; coding: utf-8 -*-
"""쇼츠 메이커 — 맥(macOS) .app 빌드 설정 (Apple Silicon arm64)

  .github/workflows/build-mac-dmg.yml 이 이 파일로 빌드합니다.
    python -m PyInstaller --noconfirm --clean ShortsMaker-mac.spec

  윈도우용 ShortsMaker.spec 과 다른 점
    · 읽기 전용 자원(글꼴·배경·안내문)을 .app 꾸러미 안에 넣습니다.
      (/Applications 안의 .app 은 읽기 전용이라 프로그램이 처음 켜질 때
       ~/Documents/Shortmaker 로 복사해 그곳에 설정·프리셋·완성 영상을 씁니다)
    · ffmpeg·ffprobe(arm64 정적 실행파일)를 bin/ 에 넣습니다.
      → 맥에서 Homebrew 를 따로 깔지 않아도 영상 제작이 바로 됩니다.
      (tools/ffmpeg/ 에 미리 받아 둔 파일을 씁니다. 없으면 넣지 않고
       /opt/homebrew/bin 의 Homebrew ffmpeg 를 쓰게 됩니다)
    · 아이콘은 .icns, 꾸러미 이름은 Shortmaker.app
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

APP_NAME = "Shortmaker"
# 워크플로가 넘겨 주는 버전 (v1.2.1 → 1.2.1). 없으면 1.2.1
APP_VERSION = (os.environ.get("SHORTSMAKER_VERSION") or "").strip().lstrip("v") or "1.2.1"
BUNDLE_ID = "com.ju78young.shortmaker"
PROJECT = Path(SPECPATH).resolve()

# ---------------------------------------------------------------- 묶을 라이브러리
binaries, datas, hiddenimports = [], [], []

# 프로그램 안에서 늦게(필요할 때) 불러오는 라이브러리들 — 정적 분석이 놓칠 수 있어 직접 모읍니다
# v1.4.4 — mlx_whisper · mlx 를 반드시 넣습니다. 빠지면 맥에서 `import mlx_whisper` 가 실패해
#   M4 에서도 CPU(faster-whisper)로 돌아 13분 영상 분석이 몇 분씩 걸렸습니다.
#   mlx_whisper 는 timing(scipy·numba)·tokenizer(tiktoken)를 import 하므로 함께 넣습니다.
#   (mlx 는 Metal 커널(.metallib)·dylib 까지 collect_all 이 함께 넣습니다)
# v2.1.4 — OpenCV(cv2)는 아래에서 확장(.so)만 따로 넣습니다(패키지는 넣지 않음).
#   requirements.txt 에는 v2.1.0 부터 onnxruntime 만 있었고 cv2 가 없어, 묶인 .app
#   안에서 bootstrap.install_face() 가 pip 로 opencv-python-headless 를 받으려다
#   실패했습니다(묶인 앱은 pip 실행 불가).
for pkg in ("mlx_whisper", "mlx", "faster_whisper", "ctranslate2", "av", "tokenizers",
            "huggingface_hub", "onnxruntime", "numpy", "yt_dlp", "googleapiclient",
            "google_auth_oauthlib", "google_auth_httplib2", "httplib2",
            "certifi", "requests",
            # v2.1.6 — 큐시트 사진 읽기(OCR) 라이브러리와 기본 모델
            "rapidocr_onnxruntime", "pyclipper", "shapely", "yaml"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:                      # 설치가 안 된 패키지는 건너뜀
        print(f"[spec] {pkg}: 묶지 못했습니다 ({e})")

# v2.1.4 — cv2 가 빠지면 맥 .app 에서 [얼굴 인식 준비] 가 다시 실패합니다.
try:
    import cv2
    print(f"[spec] cv2: {cv2.__version__} ({Path(cv2.__file__).parent})")
    # v2.1.4 — 확장(cv2.abi3.so)을 꾸러미 안 별도 폴더(cv2_ext)에 한 번 더 넣습니다.
    #   PyInstaller 는 cv2 의 .py 를 Contents/Resources/cv2 로 옮기고 확장은
    #   Contents/Frameworks/cv2 에 두어, cv2 로더(__init__.py)가 같은 폴더에서 확장을
    #   찾지 못하고 'recursion is detected ...' 로 죽습니다.
    #   그래서 cv2 패키지는 excludes 로 빼고(아래 Analysis), 확장만 cv2_ext 에 넣습니다.
    #   runtime_cv2.py 가 이 폴더를 sys.path 맨 앞에 넣으면 `import cv2` 가 로더 없이
    #   확장을 바로 불러옵니다. (cv2 폴더를 넣으면 cv2/typing 이 표준 typing 을 가려
    #   버리므로, 확장만 들어 있는 별도 폴더를 씁니다)
    _ext = next(iter(sorted(Path(cv2.__file__).parent.glob("cv2*.so"))), None)
    if _ext:
        binaries.append((str(_ext), "cv2_ext"))
        print(f"[spec] cv2 extension: {_ext.name} → cv2_ext/")
    else:
        print("[spec] cv2 확장(.so)을 찾지 못했습니다 — 얼굴 인식이 준비되지 않습니다!")
except Exception as e:
    print(f"[spec] cv2: 없습니다 ({e}) — 맥 .app 에서 얼굴 인식이 준비되지 않습니다!")
    print("[spec]   requirements.txt 의 opencv-python-headless 를 먼저 설치해 주십시오")

# v1.5.1 — 맥 .app 에서 https 를 쓰려면 CA 인증서묶음(cacert.pem)이 반드시 함께 들어가야 합니다.
#   이것이 빠지면 [업데이트 확인]·모델 받기가 `certificate verify failed` 로 실패했습니다.
#   collect_all(certifi) 가 놓쳐도 아래에서 한 번 더 직접 넣습니다.
try:
    import certifi
    _ca = Path(certifi.where())
    if _ca.is_file():
        datas.append((str(_ca), "certifi"))
        print(f"[spec] certifi: {_ca} ({_ca.stat().st_size} bytes)")
    else:
        print(f"[spec] certifi: cacert.pem 이 없습니다 ({_ca})")
except Exception as e:
    print(f"[spec] certifi: 찾지 못했습니다 ({e})")

hiddenimports += [
    # v2.1.5 — 장면 전환(TransNetV2) · 앱 안 미리보기 · 얼굴/끝 화면 뽑기 (늦게 import)
    "transnet", "preview_player", "face_extract",
    "cue_ocr",
    "cohere_stt",
    "license_manager", "license_ui", "bootstrap", "youtube_uploader",
    "mode_ui", "landscape_maker", "thumbnail_maker", "ui_widgets", "updater",
    "layout_prefs", "layout_editor", "pattern_segments", "article_match",
    "net_ssl", "scroll_util", "live_stt", "live_video", "studio_detect", "face_anchor",
    "auto_validate",
    "face_insight", "newsdesk_sync", "preview_play", "gdrive_copy", "help_ui",
    "certifi",
    "mlx_whisper", "mlx.core", "scipy", "scipy.signal", "numba", "llvmlite",
    "tiktoken",
    "tkinter", "tkinter.ttk", "tkinter.scrolledtext", "tkinter.filedialog",
    "tkinter.messagebox", "tkinter.colorchooser", "tkinter.simpledialog",
]
# mlx_whisper.torch_whisper 는 쓰지 않는 모듈(torch 를 끌어들임) — 묶지 않습니다
hiddenimports = [h for h in hiddenimports if "torch_whisper" not in h]

# ---------------------------------------------------------------- 읽기 전용 자원
# 꾸러미 안에 그대로 들어가고, 첫 실행 때 sm.seed_data_dir() 이 BASE 로 복사합니다.
for name in ("글꼴", "배경", "오픈소스_라이선스"):
    p = PROJECT / name
    if p.is_dir():
        datas.append((str(p), name))

for name in ("사용법.txt", "맥_사용법.txt", "THIRD_PARTY_LICENSES.txt", "이용권_계약서.txt",
             "license_config.json", "후원_QR.png", "아이콘.png", "설정.ini"):
    p = PROJECT / name
    if p.is_file():
        datas.append((str(p), "."))

# ---------------------------------------------------------------- ffmpeg (arm64)
# v2.1.9 — ffplay 가 있으면 미리보기 소리·별도 창 재생에 함께 넣습니다 (없으면 넣지 않음)
for tool in ("ffmpeg", "ffprobe", "ffplay"):
    p = PROJECT / "tools" / "ffmpeg" / tool
    if p.is_file():
        binaries.append((str(p), "bin"))
        print(f"[spec] {tool}: 꾸러미에 넣습니다 ({p.stat().st_size / 1048576:.0f}MB)")
    else:
        print(f"[spec] {tool}: 없음 — 넣지 않습니다 (Homebrew /opt/homebrew/bin 것을 찾습니다)")

# ---------------------------------------------------------------- 빌드
a = Analysis(
    [str(PROJECT / "ShortsMaker.pyw")],
    pathex=[str(PROJECT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    # v2.1.4 — .app 에서 cv2 로더가 확장을 못 찾아 'recursion' 으로 죽는 것을 막습니다.
    #   runtime_cv2.py 가 Contents/Frameworks/cv2_ext 를 sys.path 맨 앞에 넣어
    #   `import cv2` 가 cv2.abi3.so 확장을 바로 불러오게 합니다.
    runtime_hooks=[str(PROJECT / "runtime_cv2.py")],
    # v2.1.4 — cv2 는 패키지로 넣지 않습니다(확장만 cv2_ext 로). 패키지째 넣으면
    #   macOS .app 에서 cv2 로더가 확장을 찾지 못해 'recursion' 으로 죽습니다.
    excludes=["pytest", "IPython", "matplotlib", "pandas", "torch", "diffusers", "cv2"],
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = PROJECT / "아이콘.icns"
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
    console=False,                 # 창 프로그램 (터미널 창 없이 실행)
    disable_windowed_traceback=False,
    argv_emulation=False,          # 파일을 끌어다 놓는 기능은 쓰지 않음
    target_arch="arm64",           # 맥미니 M4 등 Apple Silicon 네이티브
    codesign_identity=None,        # 서명 없음(무료 배포) — 워크플로에서 임시 서명(ad-hoc)을 합니다
    entitlements_file=None,
    icon=str(icon) if icon.exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)

app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=str(icon) if icon.exists() else None,
    bundle_identifier=BUNDLE_ID,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": "쇼츠 메이커",
        "CFBundleShortVersionString": APP_VERSION,
        "CFBundleVersion": APP_VERSION,
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
        "LSApplicationCategoryType": "public.app-category.video",
        "NSHumanReadableCopyright": "무료 배포 · 후원으로 만드는 프로그램",
    },
)
