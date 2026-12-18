# -*- coding: utf-8 -*-
r"""
처음 실행할 때 필요한 구성요소를 점검하고 자동으로 받아 설치합니다.
  - ffmpeg / ffprobe   : 프로그램 폴더의 ffmpeg\ 에 내려받음 (약 100MB)
  - yt-dlp             : 유튜브 주소로 영상을 받는 도구를 pip 로 설치 (약 15MB)
  - 음성 인식 라이브러리 : pip 로 faster-whisper 설치 (약 300MB)
  - 음성 인식 모델      : 고른 모델을 미리 내려받음 (small 약 0.5GB, large-v3-turbo 약 1.6GB)

v2 — GPU 가속
  - NVIDIA GPU 가 있는데 CUDA 라이브러리(cuBLAS·cuDNN)가 없으면 CPU 로 돌아갑니다.
    그때는 nvidia-cublas-cu12 / nvidia-cudnn-cu12 를 pip 로 받아 GPU 음성 인식을 켤 수 있습니다.
    (선택 사항이라 저절로 묻지 않고, 창의 [GPU 라이브러리] 버튼으로 직접 받습니다)

유튜브 자동 업로드
  - google-api-python-client · google-auth-oauthlib · google-auth-httplib2 를 함께 설치합니다(약 30MB).
    이미 있는 PC 에서는 다시 받지 않습니다(실행.bat/창을 열면 빠진 것만 확인·설치).
"""

import importlib
import os
import shutil
import site
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

# v2.1.9 — _fetch() 가 SSL 인증서 문제가 있는 PC 에서 쓰려던 모듈.
#   import 가 빠져 있어 ffmpeg 내려받기가 매번 NameError 로 실패했습니다.
try:
    import net_ssl
except Exception:  # pragma: no cover - net_ssl 이 없는 환경
    net_ssl = None

import shorts_maker as sm

FROZEN = bool(getattr(sys, "frozen", False))   # .exe(실행파일) 판인지
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
# v2.0.1 — 사내망처럼 gyan.dev 가 막힌 곳에서도 [업데이트 확인]만으로 받도록,
#   같은 릴리즈에 올려 둔 ffmpeg·ffprobe 압축 파일을 두 번째 길로 씁니다.
#   (한 파일로 묶으면 77MB 라 GitHub 릴리즈 업로드가 413 으로 거절당해 둘로 나눴습니다)
FFMPEG_ASSET_URL = "https://github.com/ju78young/Shortmaker/releases/latest/download/"
FFMPEG_ASSETS = (("ffmpeg-only.zip", "ffmpeg.exe"), ("ffprobe-only.zip", "ffprobe.exe"))
FFMPEG_DIR = sm.BASE / "ffmpeg"
NAMES = {"ffmpeg": "ffmpeg (영상 처리, 약 100MB)",
         "ytdlp": "유튜브 다운로드 도구 yt-dlp (약 15MB)",
         "whisper": "음성 인식 라이브러리 (약 300MB)",
         "model": "음성 인식 모델",
         "youtube": "유튜브 업로드 라이브러리 (약 30MB)",
         "gpu": "GPU 음성 인식 라이브러리 (cuBLAS·cuDNN, 약 800MB)",
         "face": "아나운서 얼굴 인식 (OpenCV + 모델, 약 60MB)"}
MODEL_SIZE = {"small": "약 0.5GB", "medium": "약 1.5GB", "large-v3-turbo": "약 1.6GB", "large-v3": "약 3GB"}
GPU_PKGS = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12"]
# 유튜브 주소로 영상을 받는 도구 (yt-dlp — 쇼츠메이커가 직접 부른다)
YTDLP_PKGS = ["yt-dlp"]
# 유튜브 자동 업로드에 쓰는 구글 라이브러리 (이미 있으면 다시 받지 않음)
YOUTUBE_PKGS = ["google-api-python-client", "google-auth-oauthlib", "google-auth-httplib2"]


def has_whisper():
    importlib.invalidate_caches()
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def model_cached(name):
    if not has_whisper():
        return False
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True
    except Exception:
        return False


def missing(model):
    """반드시 있어야 하는 것"""
    items = []
    if not (sm.find_tool("ffmpeg") and sm.find_tool("ffprobe")):
        items.append("ffmpeg")
    if not has_whisper():
        items.append("whisper")
    if not model_cached(model):
        items.append("model")
    if not sm.ytdlp_available():
        items.append("ytdlp")
    if not has_youtube():
        items.append("youtube")
    return items


def has_youtube():
    """유튜브 업로드에 쓰는 구글 라이브러리가 있는지 (없어도 쇼츠 제작은 됩니다)"""
    try:
        import youtube_uploader as yu
        return yu.is_installed()
    except Exception:
        return False


def cuda_libs_ok():
    """pip 로 받은 NVIDIA CUDA 라이브러리(cuBLAS·cuDNN)가 있는지"""
    if os.name != "nt":
        return True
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
    for root in roots:
        nv = Path(root) / "nvidia"
        if (nv / "cublas" / "bin").is_dir() and (nv / "cudnn" / "bin").is_dir():
            return True
    return False


def optional_items():
    """있으면 더 좋은 것 — NVIDIA GPU 는 있는데 CUDA 라이브러리가 없을 때만"""
    items = []
    if os.name == "nt" and not cuda_libs_ok():
        try:
            if sm.gpu_names():
                items.append("gpu")
        except Exception:
            pass
    return items


def describe(items, model):
    out = []
    for i in items:
        s = NAMES[i]
        if i == "model":
            s += f" — {model} ({MODEL_SIZE.get(model, '')})"
        out.append("  • " + s)
    return "\n".join(out)


def gpu_note():
    """GPU 상태를 사람이 읽는 한 줄로"""
    try:
        st = sm.gpu_status(sm.find_tool("ffmpeg"), sm.load_settings())
    except Exception as e:
        return f"GPU 상태를 확인하지 못했습니다: {e}"
    return st["summary"] + "\n" + st["note"]


# ---------------------------------------------------------------- 설치 단계
def _progress_hook(log, tag="ffmpeg"):
    last = [-1]

    def hook(blocks, bs, total):
        if total > 0:
            pct = min(100, blocks * bs * 100 // total)
            if pct // 10 != last[0]:
                last[0] = pct // 10
                log(f"  {tag} {pct}%  ({blocks * bs // 1048576}MB / {total // 1048576}MB)")
    return hook


def _fetch(url, dest: Path, log, tag="ffmpeg"):
    """내려받기 — SSL 인증서 문제가 있는 PC 는 net_ssl 로 (v1.5.1)"""
    (net_ssl.urlretrieve if net_ssl else urllib.request.urlretrieve)(
        url, dest, _progress_hook(log, tag))


def error_hint(exc):
    """내려받기 실패 → 원인 한 줄 (v2.0.3)

    사내망 SSL·403 차단·쓰기 권한·디스크 부족을 가려 냅니다. 진행 기록과 수동 설치 창에
    **정확한 예외 메시지와 함께** 남겨, 사용자가 무엇을 고쳐야 하는지 바로 알게 합니다.
    """
    text = str(exc or "")
    low = text.lower()
    if "certificate" in low or "ssl" in low:
        return "SSL 인증서를 확인하지 못함(회사망 프록시·백신)"
    if "403" in text or "forbidden" in low:
        return "서버가 403 으로 막음(방화벽·사내망 차단)"
    if "404" in text or "not found" in low:
        return "주소가 바뀌었거나 파일이 없음"
    if "permission" in low or "access is denied" in low or "errno 13" in low:
        return "쓰기 권한 없음"
    if "no space" in low or "errno 28" in low:
        return "디스크 공간 부족"
    if "timed out" in low or "timeout" in low:
        return "내려받다 시간이 끊김"
    if "getaddrinfo" in low or "name or service" in low:
        return "주소를 찾지 못함(인터넷·DNS 차단)"
    return ""


def ffmpeg_dest_dirs():
    r"""ffmpeg.exe 를 놓아 볼 폴더 — 설치 폴더 → %LOCALAPPDATA%\Shortmaker (v2.0.3)

    설치 폴더에 쓸 권한이 없는 경우(예: Program Files)가 있어 대체 폴더까지 차례로 시도합니다.
    """
    out = [FFMPEG_DIR]
    try:
        if FFMPEG_DIR == sm.BASE / "ffmpeg":
            out += [d / "ffmpeg" for d in sm.fallback_dirs()]
    except Exception:
        pass
    keep = []
    for d in out:
        if d not in keep:
            keep.append(d)
    return keep


def _unzip_tools(zpath: Path, dest: Path = None):
    """압축 안의 bin/ffmpeg.exe·ffprobe.exe·ffplay.exe 를 설치 폴더에 푼다

    v2.1.9 — 미리보기 소리·별도 창 재생에 쓰는 ffplay.exe 도 함께 풉니다.
    (릴리즈 자산 ffmpeg-only.zip 에는 ffmpeg 만 들어 있어 ffplay 는 없을 수 있습니다)
    """
    got = []
    dest = Path(dest or FFMPEG_DIR)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            name = Path(info.filename).name.lower()
            path = info.filename.replace("\\", "/")
            if name in ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe") and (
                    "/bin/" in path or path.startswith("bin/")):
                with z.open(info) as src, open(dest / name, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                got.append(name)
    return got


def _install_from_gyan(log, tmp: Path, dest: Path = None):
    log(f"ffmpeg 내려받는 중... ({FFMPEG_URL})")
    zpath = tmp / "ffmpeg.zip"
    _fetch(FFMPEG_URL, zpath, log)
    return _unzip_tools(zpath, dest)


def _install_from_release(log, tmp: Path, dest: Path = None):
    """릴리즈에 함께 올린 ffmpeg-only.zip · ffprobe-only.zip (사내망 대비)"""
    log(f"ffmpeg 내려받는 중... (프로그램 릴리즈 파일 — {FFMPEG_ASSET_URL})")
    got = []
    for asset, tool in FFMPEG_ASSETS:
        zpath = tmp / asset
        _fetch(FFMPEG_ASSET_URL + asset, zpath, log, tag=tool.replace(".exe", ""))
        got += _unzip_tools(zpath, dest)
    return got


def manual_ffmpeg_lines():
    """수동 설치 안내 요약 — 진행 기록·안내 창에 그대로 쓰는 줄 (v2.0.3)"""
    where = FFMPEG_DIR
    try:
        where = ffmpeg_dest_dirs()[0]
    except Exception:
        pass
    ff_url = FFMPEG_ASSET_URL + FFMPEG_ASSETS[0][0]
    fp_url = FFMPEG_ASSET_URL + FFMPEG_ASSETS[1][0]
    return [f"  · ffmpeg 직접 받기 : {ff_url}",
            f"  · ffprobe 직접 받기: {fp_url}",
            "  · 터미널 명령      : winget install Gyan.FFmpeg   (맥: brew install ffmpeg)",
            f"  · 넣을 폴더        : {where}",
            "  · 진행 기록의 예외 메시지(SSL·403·권한·용량)를 보면 원인을 알 수 있습니다."]


def _log_manual_ffmpeg(log):
    log("  · 직접 받아 넣는 방법:")
    for line in manual_ffmpeg_lines():
        log(line.replace("  · ", "      "))


def install_ffmpeg(log):
    """ffmpeg·ffprobe 내려받기 — 두 길(gyan.dev · 릴리즈 파일) × 여러 폴더 (v2.0.3)

    설치 폴더에 쓸 수 없으면(PermissionError) %LOCALAPPDATA%\\Shortmaker\\ffmpeg 등
    쓰기 가능한 폴더에 풀고, sm.find_tool 이 그곳도 찾도록 해 두었습니다.
    """
    if sys.platform == "darwin":
        raise RuntimeError("맥에서는 Homebrew 로 ffmpeg 를 설치해 주세요:  brew install ffmpeg\n"
                           "(실행_맥.command 를 쓰면 처음 실행 때 알아서 확인합니다.)")
    tmp = Path(tempfile.mkdtemp(prefix="ffmpeg_dl_"))
    errs = []
    try:
        for dest in ffmpeg_dest_dirs():
            try:
                dest.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                errs.append(f"{dest}: 폴더를 만들지 못했습니다 — {e} ({error_hint(e)})")
                log(f"  · {dest} 폴더를 만들지 못했습니다 — {e}")
                continue
            if not sm.writable_dir(dest):
                errs.append(f"{dest}: 쓰기 권한 없음 — 다른 폴더로 넘어갑니다")
                log(f"  · {dest} 에 쓸 수 없습니다(권한) — 다른 폴더로 넘어갑니다")
                continue
            log(f"  ffmpeg 설치 폴더: {dest}")
            for where, fn in (("gyan.dev", _install_from_gyan),
                              ("릴리즈 파일", _install_from_release)):
                try:
                    fn(log, tmp, dest)
                    if (Path(dest) / "ffmpeg.exe").exists():
                        log(f"  ffmpeg 설치 완료 ({where}) → {dest}")
                        return
                    errs.append(f"{where}: 받은 파일 안에서 ffmpeg.exe 를 찾지 못했습니다")
                except PermissionError as e:
                    errs.append(f"{where} → {dest}: 쓰기 권한 없음 — {e}")
                    log(f"  ✖ {where}: 쓰기 권한이 없습니다 — {e}")
                    break                      # 이 폴더는 포기하고 다음 폴더로
                except Exception as e:
                    hint = error_hint(e)
                    errs.append(f"{where}: {e}" + (f" [{hint}]" if hint else ""))
                    log(f"  · {where} 에서 받지 못했습니다 — {e}"
                        + (f"  ({hint})" if hint else "") + " — 다른 길로 다시 시도합니다")
        _log_manual_ffmpeg(log)
        raise RuntimeError("ffmpeg 를 받지 못했습니다.\n" + "\n".join(errs)
                           + "\n  · 도움말 [?] → 수동 설치 · 다운로드 주소에서 직접 받아 넣을 수 있습니다.\n"
                           + "  · 직접 받기: " + FFMPEG_ASSET_URL + FFMPEG_ASSETS[0][0])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def python_console_exe():
    """pythonw.exe 로 실행 중이어도 pip 은 python.exe 로 돌림"""
    exe = Path(sys.executable)
    cand = exe.with_name("python.exe")
    return str(cand if cand.exists() else exe)


def _pip(args, log, collect=("Collecting", "Successfully", "ERROR", "Downloading")):
    if FROZEN:
        # 실행파일(.exe) 판에는 파이썬 패키지 설치기를 함께 넣지 않습니다.
        # (설치가 필요한 구성요소는 빌드할 때 미리 넣어 둡니다 — build_exe.bat 참고)
        raise RuntimeError("실행파일(.exe) 판에서는 추가 설치를 할 수 없습니다. "
                           "설치 파일이 빠졌다면 판매자에게 최신 판을 요청하세요.")
    cmd = [python_console_exe(), "-m", "pip", "install", "--disable-pip-version-check", "--upgrade", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         creationflags=sm.NOWIN, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        line = line.strip()
        if line.startswith(collect):
            log("  " + line[:150])
    return p.wait()


def install_whisper(log):
    log("음성 인식 라이브러리 설치 중... (몇 분 걸릴 수 있어요)")
    if _pip(["faster-whisper", "numpy"], log) != 0 or not has_whisper():
        raise RuntimeError("음성 인식 라이브러리 설치에 실패했습니다. 인터넷 연결을 확인하세요.")
    log("  음성 인식 라이브러리 설치 완료")


def install_gpu_libs(log):
    """CUDA 라이브러리(cuBLAS·cuDNN)를 pip 로 받아 GPU 음성 인식을 켬"""
    log("GPU 음성 인식 라이브러리 설치 중... (약 800MB, 몇 분 걸립니다)")
    if _pip(GPU_PKGS, log) != 0:
        raise RuntimeError("GPU 라이브러리 설치에 실패했습니다. NVIDIA 드라이버와 인터넷 연결을 확인하세요.")
    sm.reset_gpu_cache()
    sm.prepare_cuda_path()
    log("  GPU 라이브러리 설치 완료")
    try:
        log("  확인: " + sm.gpu_status(sm.find_tool("ffmpeg"), sm.load_settings())["summary"])
    except Exception:
        pass


def install_youtube(log):
    """유튜브 업로드 라이브러리 설치 (이미 있으면 부르지 않음 — 빠뜨린 패키지만 채움)"""
    log("유튜브 업로드 라이브러리 설치 중... (약 30MB)")
    if _pip(YOUTUBE_PKGS, log) != 0 or not has_youtube():
        raise RuntimeError("유튜브 업로드 라이브러리 설치에 실패했습니다. 인터넷 연결을 확인하세요.")
    log("  유튜브 업로드 라이브러리 설치 완료")


def install_ytdlp(log):
    """유튜브 주소로 영상을 받는 도구(yt-dlp) 설치 (이미 있으면 부르지 않음)"""
    log("유튜브 다운로드 도구 설치 중... (약 15MB)")
    if _pip(YTDLP_PKGS, log) != 0 or not sm.ytdlp_available():
        raise RuntimeError("유튜브 다운로드 도구(yt-dlp) 설치에 실패했습니다. 인터넷 연결을 확인하세요.")
    log(f"  유튜브 다운로드 도구 준비 완료 (yt-dlp {sm.ytdlp_version()})")


def install_model(name, log):
    log(f"음성 인식 모델 '{name}' 내려받는 중... ({MODEL_SIZE.get(name, '')}, 인터넷 속도에 따라 수 분)")
    from faster_whisper.utils import download_model
    path = download_model(name)
    log(f"  모델 준비 완료: {path}")


OCR_PKGS = ("rapidocr-onnxruntime", "pyclipper", "shapely", "PyYAML")


def install_ocr(log):
    """큐시트 사진 읽기(OCR) 라이브러리 설치 — v2.1.6

    설치형·맥 .dmg 는 이 라이브러리가 이미 들어 있어 필요 없습니다.
    예전 판에서 올라왔거나 소스로 직접 실행할 때만 씁니다(약 20MB).
    """
    import cue_ocr as co
    if co.has_ocr():
        return True
    log("큐시트 사진 읽기 라이브러리(rapidocr)를 받는 중... (약 20MB)")
    if _pip(list(OCR_PKGS), log) != 0 or not co.has_ocr():
        raise RuntimeError("rapidocr 를 설치하지 못했습니다 — 인터넷 연결을 확인한 뒤 "
                           "다시 [📷 사진 선택]을 눌러 주세요.")
    log("  큐시트 사진 읽기 라이브러리 설치 완료")
    return True


def install_face(log):
    """아나운서 얼굴 인식 준비 — 정밀(InsightFace) 먼저, 안 되면 OpenCV YuNet+SFace (v2.1.0)

    · cv2 가 없으면 pip 로 opencv-python-headless 를 받습니다(컴파일 불필요, 약 50MB).
    · **1순위** InsightFace: onnxruntime(약 20MB) + SCRFD(16MB) · ArcFace(166MB) 모델을
      `face_models/` 에 한 번만 받습니다. 측면·작은 얼굴 인식률이 좋습니다.
    · onnxruntime·모델을 못 받으면(사내망 등) **자동으로 YuNet+SFace**(약 38MB)로 넘어갑니다.
      얼굴 인식 자체를 끄지 않으므로 쇼츠 제작은 그대로 됩니다.
    """
    import face_anchor as fa

    if not fa.has_cv2():
        log("얼굴 인식 라이브러리(OpenCV)를 받는 중... (약 50MB)")
        if _pip(["opencv-python-headless", "numpy"], log) != 0 or not fa.has_cv2():
            raise RuntimeError("opencv-python-headless 를 설치하지 못했습니다 — "
                               "인터넷 연결을 확인한 뒤 다시 눌러 주세요.")
        log("  OpenCV 설치 완료")

    # ── 1순위: InsightFace (SCRFD + ArcFace)
    precise_ok = False
    try:
        import face_insight as fi
        if not fi.has_ort():
            log("정밀 얼굴 엔진(InsightFace) 라이브러리를 받는 중... (onnxruntime, 약 20MB)")
            _pip(["onnxruntime"], log)
        if fi.has_ort():
            if not fi.models_ready():
                log(f"정밀 얼굴 모델(SCRFD 16MB + ArcFace 166MB)을 내려받습니다 — 폴더: {fi.model_dir_once()}")
                fi.download_models(progress=log)
            st = fi.engine_state()
            precise_ok = bool(st.get("준비"))
            log("  " + (st.get("줄") or ""))
        else:
            log("  ✖ onnxruntime 을 설치하지 못했습니다 — YuNet+SFace 로 계속합니다")
    except Exception as e:
        log(f"  ※ 정밀 얼굴 엔진을 준비하지 못했습니다: {e}")
        log("    사내망이면 모델을 직접 넣어도 됩니다 — [도움말]의 '얼굴 모델' 탭 참고")

    # ── 폴백: YuNet + SFace (정밀 엔진이 준비됐어도 남겨 둡니다 — 가벼운 쪽 선택용)
    try:
        if not fa.models_ready():
            log(f"얼굴 모델(YuNet·SFace, 약 38MB)을 내려받습니다 — 폴더: {fa.model_dir()}")
            fa.download_models(progress=log)
    except Exception as e:
        if not precise_ok:
            raise RuntimeError(f"얼굴 모델을 받지 못했습니다 — {e}")
        log(f"  ※ YuNet+SFace 는 받지 못했습니다(정밀 엔진은 준비됨): {e}")

    st = fa.engine_state()
    log("  " + (st.get("줄") or ""))
    if not st.get("준비") and (not st.get("cv2_ok") or not st.get("모델")):
        raise RuntimeError("얼굴 인식 준비가 끝나지 않았습니다 — "
                           + (st.get("안내") or ""))
    log("  얼굴 인식 준비 완료 — [아나운서 얼굴 등록…]으로 사진을 넣어 주세요.")


def run(items, model, log):
    """items 순서대로 설치. 실패한 항목 이름 목록을 돌려줌"""
    failed = []
    steps = [("ffmpeg", lambda: install_ffmpeg(log)),
             ("ytdlp", lambda: install_ytdlp(log)),
             ("whisper", lambda: install_whisper(log)),
             ("youtube", lambda: install_youtube(log)),
             ("gpu", lambda: install_gpu_libs(log)),
             ("face", lambda: install_face(log)),
             ("model", lambda: install_model(model, log))]
    for key, fn in steps:
        if key not in items:
            continue
        if key == "model" and not has_whisper():
            failed.append(key)
            continue
        try:
            fn()
        except Exception as e:
            log(f"✖ {NAMES[key]} 설치 실패: {e}")
            if key == "ffmpeg":
                # 회사 망·프록시로 내려받기가 막히는 경우가 있습니다.
                # v2.0.3 — 주소·명령어·폴더를 진행 기록에 그대로 남겨 매번 찾지 않게 합니다.
                _log_manual_ffmpeg(log)
            failed.append(key)
    return failed


# ---------------------------------------------------------------- v1.5.5 Cohere (선택)
def has_cohere_env():
    """Cohere Transcribe 2 를 돌릴 환경이 준비됐는지 (없어도 Whisper 로 쇼츠는 만듭니다)"""
    try:
        import cohere_stt
        return bool(cohere_stt.check_env().get("ok"))
    except Exception:
        return False


def cohere_state():
    """Cohere 환경 한 줄 설명 + 준비 여부"""
    try:
        import cohere_stt
        env = cohere_stt.check_env()
    except Exception as e:
        return False, f"cohere_stt 를 불러오지 못했습니다: {e}"
    if env.get("ok"):
        where = f"GPU · {env['device']}" if env.get("cuda") else "CPU"
        return True, f"Cohere 환경 준비됨 — {where} · torch {env['torch']} · {env['python']}"
    msg = f"Cohere 환경 없음 — {env['why']}"
    if env.get("hint"):
        msg += f" ({env['hint']})"
    return False, msg


def install_cohere(log):
    """[Cohere 환경 설치] — torch·torchaudio·transformers(main) 를 venv 에 (약 2~3GB)

    프로그램(.exe/.app) 안에는 묶지 않았으므로, 이 함수나 화면의 단추로 한 번만 설치합니다.
    """
    try:
        import cohere_stt
    except Exception as e:
        log(f"✖ cohere_stt 를 불러오지 못했습니다: {e}")
        return False
    res = cohere_stt.install_env(say=log)
    return bool(res.get("ok"))


if __name__ == "__main__":
    # 화면에서 안 될 때 직접 돌리는 길:
    #   python bootstrap.py --check          (있는 것/없는 것)
    #   python bootstrap.py --cohere-env     (Cohere 환경만 설치)
    import argparse
    import time as _time

    ap = argparse.ArgumentParser(description="쇼츠 메이커 준비 점검")
    ap.add_argument("--check", action="store_true", help="필요한 것·Cohere 환경 확인만")
    ap.add_argument("--cohere-env", action="store_true", help="Cohere 음성 인식 환경 설치")
    ap.add_argument("--model", default="large-v3-turbo", help="Whisper 모델 (기본 large-v3-turbo)")
    args = ap.parse_args()

    def _say(m):
        print(_time.strftime("[%H:%M:%S] ") + str(m), flush=True)

    if args.cohere_env:
        ok = install_cohere(_say)
        _say("✔ 완료" if ok else "✖ 설치하지 못했습니다 — 위 기록을 보세요")
        raise SystemExit(0 if ok else 1)
    lack = missing(args.model)
    _say(f"없는 것: {', '.join(lack) if lack else '없음 (바로 쓸 수 있습니다)'}")
    _say(cohere_state()[1])
    if not lack:
        raise SystemExit(0)
    failed = run(lack, args.model, _say)
    raise SystemExit(0 if not failed else 1)
