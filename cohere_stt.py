# -*- coding: utf-8 -*-
"""Cohere Transcribe 2.0 / 2.0 Nano — 선택형 로컬 음성 인식 (v1.5.5)

왜 이 파일이 따로 있나
    · Whisper(faster-whisper)는 .exe/.app 안에 함께 묶여 있습니다(약 300MB).
      Cohere 는 torch(2~3GB) + transformers(main) 를 쓰므로 **프로그램 안에 묶으면**
      설치 파일이 몇 GB 가 됩니다. 그래서 묶지 않고, 사용자가 원할 때
      `~/.shortmaker_cohere_venv` 에 따로 설치해 그 Python 으로 **워커**를 띄웁니다.
    · v2.0.4 — 윈도우 설치형의 내장 파이썬(%LOCALAPPDATA%\\Shortmaker\\python)에는
      venv 런처(venvlauncher.exe·venvwlauncher.exe)가 빠져 있어 `python -m venv` 가
      "Unable to copy '…\\venvwlauncher.exe'" 로 100% 실패했습니다. 이제는
      venv 를 못 만들면 `~/.shortmaker_cohere_site` 에 `pip install --target` 으로 받고,
      워커를 `-c "sys.path.insert(0, 폴더); runpy…"` 로 띄워 내장 python.exe 로 그대로 돌립니다.
      (embeddable 파이썬은 PYTHONPATH 마저 무시하므로 환경 변수만 믿지 않습니다)
    · 워커는 한 번 띄워 두고 계속 씁니다 — 인식할 때마다 2B 모델을 다시 읽으면
      매번 수십 초~수 분이 걸리기 때문입니다. (JSON 한 줄씩 주고받는 단순한 약속)

공식 API (Hugging Face CohereLabs/cohere-transcribe-2.0 모델 카드)
    processor = AutoProcessor.from_pretrained(model_id)
    model     = AutoModelForSpeechSeq2Seq.from_pretrained(model_id)
    inputs    = processor.apply_transcription_request(audio, language="ko")
    outputs   = model.generate(**inputs, return_alignment_logits=True)
    texts     = processor.decode(outputs.sequences, skip_special_tokens=True)
    stamps    = processor.align_word_timestamps(
                    texts, outputs.alignment_logits, inputs["attention_mask"],
                    language="ko", audio_chunk_index=inputs["audio_chunk_index"])
    stamps[0]["chunks"] -> [{"text": "안녕하십니까", "timestamp": (1.2, 1.8)}, ...]

이 파일이 하는 일
    · 엔진 이름 정리(normalize) — 설정.ini [자막] 음성엔진 = whisper / cohere / cohere-nano
    · 환경 확인(check_env) · 설치(install_env) — torch · torchaudio · accelerate ·
      soundfile · librosa · transformers(main, 단어 타임스탬프 지원)
      (venv 를 만들 수 있으면 venv, 아니면 `~/.shortmaker_cohere_site` 폴더에 --target)
    · 클립 하나 받아쓰기(transcribe_clip) — 120초 창으로 나눠 워커에 보내고
      [(시작, 끝, 글자), ...] 로 돌려줍니다 (shorts_maker.transcribe 와 같은 형식)

주의
    · Cohere 2.0 은 Whisper 의 initial_prompt(키워드 힌트)를 지원하지 않습니다.
    · 35초가 넘는 소리는 프로세서가 무음 지점에서 자동으로 나눠 이어 붙입니다.
    · Cohere 는 기사 힌트·beam 조절이 없어 '2단계 인식'은 쓰지 않습니다.
"""

from __future__ import annotations

import atexit
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
NOWIN = 0x08000000 if os.name == "nt" else 0      # 윈도우에서 검은 콘솔 창이 뜨지 않게
IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"

# ---------------------------------------------------------------- 엔진 이름
SETTING = "음성엔진"           # 설정.ini [자막] 음성엔진
FALLBACK = "음성엔진폴백"       # 실패했을 때 Whisper 로 이어서 인식 (예/아니오)

ENGINES = (("whisper", "Whisper (기본 — faster-whisper / mlx)"),
           ("cohere", "Cohere Transcribe 2.0 (2B · 고정밀)"),
           ("cohere-nano", "Cohere Transcribe 2.0 Nano (450M · 경량)"))
LABEL = {k: v for k, v in ENGINES}
LABELS = tuple(v for _k, v in ENGINES)          # 화면 콤보박스에 그대로 넣는 목록
# 3단(좁은 칸)에서는 카드 폭에 맞춘 짧은 이름 — 같은 순서(Whisper · 2.0 · Nano)
SHORT_LABELS = ("Whisper (기본)", "Cohere 2.0 (2B)", "Cohere 2.0 Nano (450M)")
SHORT = {"whisper": "Whisper", "cohere": "Cohere 2.0", "cohere-nano": "Cohere 2.0 Nano"}
MODEL_ID = {"cohere": "CohereLabs/cohere-transcribe-2.0",
            "cohere-nano": "CohereLabs/cohere-transcribe-2.0-nano"}
MODEL_SIZE_GB = {"cohere": "약 4.3GB", "cohere-nano": "약 1.0GB"}
# 모델이 알아듣는 14개 언어 (그 밖의 코드는 자동 감지로 넘깁니다)
LANGS = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
NO_SPACE_LANGS = ("ja", "zh")     # 낱말 사이에 띄어쓰기를 넣지 않는 언어
DEFAULT_WINDOW = 120.0            # 한 번에 워커에 보내는 소리 길이(초) — 긴 영상 OOM 방지
WORKER_NAME = "shortmaker_cohere_worker.py"


def normalize(value):
    """'cohere-nano' / 'Cohere 2.0 Nano' / '나노' … → whisper · cohere · cohere-nano"""
    v = str(value or "").strip().lower().replace("_", "-").replace(" ", "")
    if v in ("", "whisper", "faster-whisper", "fasterwhisper", "mlx", "mlx-whisper",
             "기본", "기본값", "auto", "자동", "예"):
        return "whisper"
    if "nano" in v or "나노" in v or v in ("450m", "cohere2-nano", "cohere-2.0-nano"):
        return "cohere-nano"
    if "cohere" in v or "코히어" in v or v in ("2.0", "2b", "cohere2"):
        return "cohere"
    return "whisper"


def engine_key(S=None):
    """설정 묶음(S)에서 지금 고른 음성 엔진 — whisper / cohere / cohere-nano"""
    S = S or {}
    for key in (SETTING, "음성엔진", "speech_engine", "stt_engine"):
        if key in S and str(S.get(key) or "").strip():
            return normalize(S.get(key))
    return "whisper"


def cb_labels(narrow=False):
    """화면 콤보 목록 — 좁은 칸(narrow)이면 짧은 이름"""
    return list(SHORT_LABELS if narrow else LABELS)


def cb_label(key, narrow=False):
    """엔진 키 → 화면 콤보에 보일 이름"""
    key = normalize(key)
    labels = cb_labels(narrow)
    order = [k for k, _v in ENGINES]
    return labels[order.index(key)] if key in order else labels[0]


def key_of(text):
    """콤보에 보이는 이름 → 엔진 키 (짧은 이름 포함)"""
    t = str(text or "").strip()
    if t in LABELS:
        return normalize(t)
    if t in SHORT_LABELS:
        return [k for k, _v in ENGINES][SHORT_LABELS.index(t)]
    return normalize(t)


def is_cohere(S=None):
    return engine_key(S) != "whisper"


def model_id(S=None):
    """설정 → Hugging Face 모델 ID (whisper 면 '')"""
    return MODEL_ID.get(engine_key(S), "")


def label_of(S=None):
    return LABEL.get(engine_key(S), LABEL["whisper"])


def fallback_ok(S=None):
    """Cohere 가 실패했을 때 Whisper 로 이어서 인식할지 (기본 켜짐)"""
    S = S or {}
    v = S.get(FALLBACK)
    if v is None:
        return True
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() not in ("아니오", "아니요", "no", "false", "0", "off", "끄기")


def language_of(S=None):
    """설정의 언어(ko/en/…) → Cohere 언어 코드 또는 None(자동 감지)"""
    S = S or {}
    v = str(S.get("언어") or "").strip().lower()
    if not v or v in ("auto", "자동", "none", "-"):
        return None
    v = v.split("-")[0].split("_")[0]
    return v if v in LANGS else None


def transcript_mode_of(S=None):
    S = S or {}
    v = str(S.get("전사모드") or S.get("Cohere전사모드") or "").strip().lower()
    return v if v in ("verbatim", "clean") else "verbatim"


def window_seconds(S=None):
    """한 번에 넣는 소리 길이(초) — 설정 [자막] Cohere창초 (30~600)"""
    S = S or {}
    try:
        v = float(str(S.get("Cohere창초") or "").strip())
    except (TypeError, ValueError):
        return DEFAULT_WINDOW
    return max(30.0, min(600.0, v))


_LOG_HOOK = {}


def log(msg):
    """진행 기록 — shorts_maker.log 가 있으면 그쪽으로 (없으면 조용히)"""
    hook = _LOG_HOOK.get("fn")
    if hook:
        try:
            hook(msg)
            return
        except Exception:
            pass


def set_log(fn):
    """shorts_maker 가 자기 log() 를 넘겨 줍니다 (화면 진행 기록에 그대로 보이게)"""
    _LOG_HOOK["fn"] = fn


# ---------------------------------------------------------------- 설치 위치
def venv_dir():
    env = os.environ.get("SHORTMAKER_COHERE_VENV")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".shortmaker_cohere_venv"


def site_dir():
    """venv 를 만들 수 없을 때 쓰는 **독립 패키지 폴더** (v2.0.4)

    윈도우 설치형의 내장 파이썬(%LOCALAPPDATA%\\Shortmaker\\python)에는
    venv 런처(venvlauncher.exe·venvwlauncher.exe)가 빠져 있어 `python -m venv` 가
    100% 실패합니다 — "Unable to copy '…\\venvwlauncher.exe'".
    그때는 이 폴더에 `pip install --target` 으로 받고, Cohere 워커를 띄울 때
    sys.path(PYTHONPATH) 맨 앞에 넣어 내장 python.exe 로 그대로 돌립니다.
    """
    env = os.environ.get("SHORTMAKER_COHERE_SITE")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".shortmaker_cohere_site"


def site_ready(path=None):
    """--target 폴더에 무엇이든 받아져 있는가 (없으면 확인할 필요도 없음)"""
    d = Path(path) if path else site_dir()
    try:
        for name in ("torch", "transformers", "torchaudio"):
            if (d / name).exists():
                return True
        return any(d.iterdir())
    except Exception:
        return False


def venv_python(path=None):
    """venv 안의 Python 실행 파일 (없으면 None)"""
    d = Path(path) if path else venv_dir()
    for p in (d / "Scripts" / "python.exe", d / "Scripts" / "pythonw.exe",
              d / "bin" / "python3", d / "bin" / "python"):
        if p.is_file():
            return p
    return None


def _app_python():
    """지금 프로그램을 돌리는 Python (윈도우 설치형은 pythonw.exe → python.exe)"""
    exe = Path(sys.executable)
    if IS_WIN:
        for name in ("python.exe", "pythonw.exe"):
            cand = exe.with_name(name)
            if cand.is_file():
                return cand
    return exe


def _py_ok(cmd):
    """이 Python 이 3.11 이상인가 — (됨?, 버전 문자열)"""
    try:
        r = subprocess.run(list(cmd) + ["-c", "import sys;print('%d.%d' % sys.version_info[:2])"],
                           capture_output=True, text=True, timeout=40,
                           creationflags=NOWIN)
    except Exception:
        return False, ""
    if r.returncode != 0:
        return False, ""
    ver = (r.stdout or "").strip().splitlines()[-1:] or [""]
    ver = ver[0].strip()
    try:
        major, minor = (int(x) for x in ver.split(".")[:2])
    except Exception:
        return False, ver
    return (major, minor) >= (3, 11), ver


def base_python_candidates():
    """venv 를 만들 때 쓸 Python 후보 — 설치형이면 프로그램에 들어 있는 Python 먼저"""
    out = []
    env = os.environ.get("SHORTMAKER_COHERE_PYTHON")
    if env:
        out.append([env])
    if not FROZEN:
        out.append([str(_app_python())])
    names = []
    if IS_WIN:
        names += ["python.exe", "python3.exe"]
    else:
        names += ["python3.13", "python3.12", "python3.11", "python3", "python"]
    for name in names:
        p = shutil.which(name)
        if p and [p] not in out:
            out.append([p])
    if IS_WIN:
        launcher = shutil.which("py")
        if launcher:
            for ver in ("-3.12", "-3.11"):
                out.append([launcher, ver])
    else:
        for p in ("/opt/homebrew/bin/python3.13", "/opt/homebrew/bin/python3.12",
                  "/opt/homebrew/bin/python3.11", "/opt/homebrew/bin/python3",
                  "/usr/local/bin/python3.12", "/usr/local/bin/python3.11",
                  "/usr/local/bin/python3", "/usr/bin/python3"):
            if Path(p).is_file():
                out.append([p])
    return out


def base_python():
    """venv 를 만들 Python 3.11+ 한 개 — (명령 목록, 버전) / 없으면 (None, '')"""
    for cmd in base_python_candidates():
        ok, ver = _py_ok(cmd)
        if ok:
            return cmd, ver
    return None, ""


# ---------------------------------------------------------------- 환경 확인
PROBE_SCRIPT = r"""
import json, sys
out = {"python": sys.version.split()[0], "exe": sys.executable}
try:
    import torch
    out["torch"] = torch.__version__
    try:
        out["cuda"] = bool(torch.cuda.is_available())
        out["device"] = torch.cuda.get_device_name(0) if out["cuda"] else ""
    except Exception:
        out["cuda"], out["device"] = False, ""
except Exception as e:
    out["torch_error"] = "%s: %s" % (type(e).__name__, e)
try:
    import transformers
    out["transformers"] = transformers.__version__
    try:
        import importlib.util as iu
        out["cohere"] = bool(iu.find_spec("transformers.models.cohere_asr_v2"))
    except Exception:
        out["cohere"] = False
except Exception as e:
    out["transformers_error"] = "%s: %s" % (type(e).__name__, e)
try:
    import torchaudio  # noqa: F401
    out["torchaudio"] = True
except Exception as e:
    out["torchaudio"] = False
    out["torchaudio_error"] = str(e)
print("SHORTMAKER_PROBE " + json.dumps(out))
"""

_ENV_CACHE = {}
_ENV_LOCK = threading.Lock()


def _probe_script_path():
    """확인 코드를 임시 파일로 (--target 폴더를 sys.path 에 넣고 runpy 로 돌리기 위해)"""
    path = Path(tempfile.gettempdir()) / "shortmaker_cohere_probe.py"
    try:
        if not path.is_file() or path.read_text(encoding="utf-8") != PROBE_SCRIPT:
            path.write_text(PROBE_SCRIPT, encoding="utf-8")
    except Exception:
        path = Path(tempfile.mkdtemp(prefix="sm_cohere_probe_")) / "probe.py"
        path.write_text(PROBE_SCRIPT, encoding="utf-8")
    return path


def py_with_site(cmd, site, script):
    """(v2.0.4) 이 Python 으로 script 를 돌리되 site 폴더를 sys.path 맨 앞에

    내장(embeddable) 파이썬은 `python312._pth` 가 있으면 PYTHONPATH 마저 무시합니다.
    그래서 환경 변수만 믿지 않고 **-c 로 sys.path 에 직접 꽂은 뒤** runpy 로 돌립니다.
    """
    cmd = [str(c) for c in cmd]
    if not site:
        return cmd + [str(script)]
    code = ("import sys;sys.path.insert(0, %r);"
            "import runpy;runpy.run_path(%r, run_name='__main__')" % (str(site), str(script)))
    return cmd + ["-c", code]


def _run_probe(cmd, timeout=240, site=None):
    """이 Python 에 torch·transformers 가 있는지 확인 → dict / 실패면 None"""
    if site:
        run = py_with_site(cmd, site, _probe_script_path())
        env = dict(os.environ)
        env["PYTHONPATH"] = str(site) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        opts = {"env": env}
    else:
        run = list(cmd) + ["-c", PROBE_SCRIPT]
        opts = {}
    try:
        r = subprocess.run(run, capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NOWIN, **opts)
    except Exception:
        return None
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    row = None
    for line in text.splitlines():
        if line.startswith("SHORTMAKER_PROBE "):
            try:
                row = json.loads(line[len("SHORTMAKER_PROBE "):])
            except Exception:
                row = None
    if not isinstance(row, dict):
        return None
    ok = bool(row.get("torch") and row.get("transformers") and row.get("cohere"))
    if ok and not row.get("torchaudio"):
        # 단어 타임스탬프(10ms)는 torchaudio 가 필요합니다
        ok = False
        row["why"] = "torchaudio 가 없습니다"
    row["ok"] = ok
    return row


def check_env(model=None, force=False):
    """Cohere 를 돌릴 수 있는지 — {"ok", "python", "why", "hint", "torch", "site", …}

    · 프로그램과 같은 Python 에 이미 설치돼 있으면 그것을,
    · 아니면 `~/.shortmaker_cohere_venv` 의 Python 을,
    · venv 를 만들 수 없는 내장 파이썬이면 `~/.shortmaker_cohere_site`(--target) 를 씁니다.
    """
    key = str(venv_dir())
    with _ENV_LOCK:
        if not force and key in _ENV_CACHE:
            return dict(_ENV_CACHE[key])
    tries = []
    env_py = os.environ.get("SHORTMAKER_COHERE_PYTHON")
    if env_py:
        tries.append(("지정", [env_py], None))
    vp = venv_python()
    if vp:
        tries.append(("venv", [str(vp)], None))
    sd = site_dir()
    if site_ready(sd):
        # v2.0.4 — --target 폴더: 내장 파이썬 + sys.path 주입
        if not FROZEN:
            tries.append(("폴더", [str(_app_python())], str(sd)))
        for cmd in base_python_candidates():
            if [str(c) for c in cmd] not in ([str(c) for c in t[1]] for t in tries):
                tries.append(("폴더", cmd, str(sd)))
    if not FROZEN:
        tries.append(("앱", [str(_app_python())], None))
    last = None
    for how, cmd, site in tries:
        row = _run_probe(cmd, site=site)
        if row is None:
            continue
        last = row
        if row.get("ok"):
            out = {"ok": True, "how": how, "python": row.get("exe") or cmd[0],
                   "version": row.get("python") or "", "torch": row.get("torch") or "",
                   "transformers": row.get("transformers") or "",
                   "cuda": bool(row.get("cuda")),
                   "device": row.get("device") or "",
                   "why": "", "hint": "", "venv": str(venv_dir()),
                   "site": site or "",
                   "path": ([str(site) + os.pathsep + str(row.get("exe") or "")]
                            if site else [])}
            with _ENV_LOCK:
                _ENV_CACHE[key] = dict(out)
            return out
    why, hint = _why_text(last)
    out = {"ok": False, "how": "없음", "python": "", "version": "", "torch": (last or {}).get("torch") or "",
           "transformers": (last or {}).get("transformers") or "",
           "cuda": bool((last or {}).get("cuda")), "device": (last or {}).get("device") or "",
           "why": why, "hint": hint, "venv": str(venv_dir()), "site": str(sd) if site_ready(sd) else "",
           "missing": _missing(last)}
    with _ENV_LOCK:
        _ENV_CACHE[key] = dict(out)
    return out


def _missing(row):
    row = row or {}
    out = []
    if not row.get("torch"):
        out.append("torch")
    if not row.get("transformers"):
        out.append("transformers(main)")
    elif not row.get("cohere"):
        out.append("transformers 최신판(단어 타임스탬프)")
    if not row.get("torchaudio"):
        out.append("torchaudio")
    return out


def _why_text(row):
    """사람이 읽는 이유·다음 할 일 — 오류 원문(ModuleNotFoundError)은 화면에 내보내지 않습니다"""
    row = row or {}
    if not row:
        cmd, ver = base_python()
        if cmd:
            return ("Cohere 환경이 아직 만들어지지 않았습니다",
                    f"Python {ver} 로 설치할 수 있습니다")
        return ("Python 3.11 이상을 찾지 못했습니다",
                "python.org 또는 Homebrew 로 Python 3.11+ 를 설치한 뒤 다시 확인해 주세요")
    if not row.get("torch"):
        return ("Cohere 를 돌릴 torch 가 없습니다", "")
    if not row.get("transformers"):
        return ("transformers 가 없습니다", "")
    if not row.get("cohere"):
        return ("transformers 가 Cohere 2.0 을 아직 모릅니다 (정식 배포 전 기능)",
                "[환경 설치]로 transformers 최신판(GitHub main)을 다시 받아 주세요")
    if not row.get("torchaudio"):
        return ("torchaudio 가 없습니다 (단어 타임스탬프에 필요)", "")
    return "Cohere 환경을 확인하지 못했습니다", ""


def clear_env_cache():
    with _ENV_LOCK:
        _ENV_CACHE.clear()


def cached_env():
    """이미 확인해 둔 환경 결과 (없으면 None) — 화면이 멈추지 않게 먼저 이것만 봅니다"""
    with _ENV_LOCK:
        row = _ENV_CACHE.get(str(venv_dir()))
    return dict(row) if row else None


_PROBING = {"on": False}


def probe_async(done=None):
    """환경 확인을 뒤에서 (torch import 는 몇 초 걸립니다) — 끝나면 done() 호출"""
    with _ENV_LOCK:
        if _PROBING["on"]:
            return False
        _PROBING["on"] = True

    def work():
        try:
            check_env(force=True)
        except Exception:
            pass
        finally:
            _PROBING["on"] = False
            if done:
                try:
                    done()
                except Exception:
                    pass

    threading.Thread(target=work, daemon=True).start()
    return True


def status_lines(S=None, allow_probe=True):
    """화면 '지금:' 줄에 쓸 (설명, 준비됨?, 이유) — 엔진 콤보 아래 안내

    allow_probe=False 면 이미 확인해 둔 결과만 씁니다 (화면이 멈추지 않게).
    """
    key = engine_key(S)
    if key == "whisper":
        return None
    env = check_env() if allow_probe else cached_env()
    if env is None:
        name = SHORT[key]
        return (f"{name} · 환경 확인 중…", False, "Cohere 를 돌릴 수 있는지 확인하는 중입니다…")
    name = SHORT[key]
    size = MODEL_SIZE_GB.get(key, "")
    if env["ok"]:
        where = f"GPU · {env['device']}" if env.get("cuda") else "CPU"
        head = f"{name} · 준비됨 ({where})"
        tail = (f"단어 타임스탬프 · 모델 {size} · 기사 힌트 프롬프트는 지원하지 않습니다"
                + (" · CUDA GPU 권장" if not env.get("cuda") else ""))
        return head, True, tail
    head = f"{name} · 환경 설치 필요"
    tail = str(env["why"])
    tail += f" — {env['hint']}" if env.get("hint") else \
        f" — [환경 설치]를 누르면 {env.get('site') or env['venv']} 에 한 번에 받습니다"
    tail += f"\n{size} 모델은 첫 인식 때 · 기사 힌트 프롬프트 미지원 · CUDA GPU 권장"
    return head, False, tail


# ---------------------------------------------------------------- 워커 (별도 Python)
WORKER_SRC = r'''# -*- coding: utf-8 -*-
"""Cohere Transcribe 2.0 워커 — cohere_stt.py 가 만들어 실행합니다.

stdin 으로 JSON 한 줄(job)을 받고, stdout 으로 JSON 한 줄(결과)을 돌려줍니다.
  job : {"id":1,"audio":"/tmp/a.wav","model":"CohereLabs/...","language":"ko",
         "transcript_mode":"verbatim"}
  out : {"id":1,"event":"ready","device":"cuda","torch":"2.6"}  (모델을 읽은 뒤 한 번)
        {"id":1,"ok":true,"chunks":[{"text":"…","timestamp":[0.1,0.4]}, …],"unaligned":0}
        {"id":1,"ok":false,"error":"…","code":"oom"}
라이브러리가 stdout 에 찍는 글자는 모두 stderr 로 돌려보내 프로토콜을 지킵니다.
"""
import json
import os
import sys

PROTO = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
os.dup2(2, 1)          # 이후 print 는 모두 stderr 로


def send(obj):
    PROTO.write(json.dumps(obj, ensure_ascii=False) + "\n")
    PROTO.flush()


def chunks_of(stamps):
    """align_word_timestamps 결과 → (chunks, 정렬 못 한 낱말 수)"""
    if isinstance(stamps, dict):
        stamps = [stamps]
    if not isinstance(stamps, (list, tuple)) or not stamps:
        return [], 0
    first = stamps[0]
    if not isinstance(first, dict):
        return [], 0
    rows = first.get("chunks") or []
    unaligned = first.get("unaligned_words") or []
    return list(rows), (len(unaligned) if isinstance(unaligned, list) else 0)


class Engine:
    def __init__(self, model_id, device=None):
        import torch
        self.torch = torch
        self.model_id = model_id
        dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.device = dev
        self.dtype = torch.float16 if dev.startswith("cuda") else torch.float32
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
        self.processor = AutoProcessor.from_pretrained(model_id)
        try:
            model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, dtype=self.dtype)
        except TypeError:
            model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, torch_dtype=self.dtype)
        self.model = model.to(dev).eval()
        self.torch_version = torch.__version__
        self.device_name = ""
        if dev.startswith("cuda"):
            try:
                self.device_name = torch.cuda.get_device_name(0)
            except Exception:
                self.device_name = ""

    def transcribe(self, audio, language=None, transcript_mode=None):
        torch = self.torch
        kw = {}
        if language:
            kw["language"] = language
        if transcript_mode:
            kw["transcript_mode"] = transcript_mode
        inputs = self.processor.apply_transcription_request(audio, **kw)
        inputs = inputs.to(self.device, dtype=self.dtype)
        with torch.inference_mode():
            outputs = self.model.generate(**inputs, return_alignment_logits=True)
        texts = self.processor.decode(outputs.sequences, skip_special_tokens=True)
        kw2 = {}
        if language:
            kw2["language"] = language
        stamps = self.processor.align_word_timestamps(
            texts,
            outputs.alignment_logits,
            inputs["attention_mask"],
            audio_chunk_index=inputs["audio_chunk_index"],
            **kw2,
        )
        return chunks_of(stamps)


def main():
    engine = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            job = json.loads(line)
        except Exception as e:
            send({"ok": False, "error": "잘못된 요청: %s" % e})
            continue
        jid = job.get("id")
        cmd = str(job.get("cmd") or "transcribe")
        if cmd == "quit":
            break
        if cmd == "info":
            send({"id": jid, "ok": True, "model": job.get("model") or "",
                  "device": getattr(engine, "device", ""),
                  "torch": getattr(engine, "torch_version", "")})
            continue
        model_id = job.get("model") or ""
        try:
            if engine is None or engine.model_id != model_id:
                engine = None          # 이전 모델을 먼저 놓아 줍니다 (메모리)
                send({"id": jid, "event": "loading", "model": model_id})
                engine = Engine(model_id, job.get("device") or None)
                send({"id": jid, "event": "ready", "device": engine.device,
                      "device_name": engine.device_name, "torch": engine.torch_version})
        except Exception as e:
            code = "load"
            msg = "%s: %s" % (type(e).__name__, e)
            if "cohere" in msg.lower() and "import" in msg.lower():
                code = "no_support"
            send({"id": jid, "ok": False, "code": code, "error": msg})
            continue
        try:
            chunks = engine.transcribe(job.get("audio") or "",
                                       job.get("language") or None,
                                       job.get("transcript_mode") or None)
            send({"id": jid, "ok": True, "chunks": chunks[0], "unaligned": chunks[1]})
        except Exception as e:
            msg = "%s: %s" % (type(e).__name__, e)
            code = "oom" if "out of memory" in msg.lower() else "run"
            send({"id": jid, "ok": False, "code": code, "error": msg})


if __name__ == "__main__":
    main()
'''


class CohereError(RuntimeError):
    """Cohere 인식 실패 — code: env/load/no_support/oom/run/timeout/audio"""

    def __init__(self, message, code="run"):
        super().__init__(message)
        self.code = code


def worker_script_path():
    """워커 .py 를 임시 폴더에 씁니다 (묶인 앱에서도 돌도록 소스를 안에 품고 있음)"""
    path = Path(tempfile.gettempdir()) / WORKER_NAME
    try:
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
    except Exception:
        old = ""
    if old != WORKER_SRC:
        try:
            path.write_text(WORKER_SRC, encoding="utf-8")
        except Exception:
            path = Path(tempfile.mkdtemp(prefix="sm_cohere_")) / WORKER_NAME
            path.write_text(WORKER_SRC, encoding="utf-8")
    return path


class _Worker:
    """한 번 띄워 두고 계속 쓰는 Cohere 워커 (모델을 다시 읽지 않습니다)"""

    def __init__(self, python, model, env=None):
        self.python = str(python)
        self.model = model
        self.script = worker_script_path()
        self.id = 0
        self._q = queue.Queue()
        self._lock = threading.Lock()
        self.ready = None
        opts = {}
        if IS_WIN:
            opts["creationflags"] = NOWIN
        env2 = dict(os.environ)
        env2["PYTHONIOENCODING"] = "utf-8"
        env2["PYTHONUNBUFFERED"] = "1"
        env2["HF_HUB_DISABLE_TELEMETRY"] = "1"
        env2["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"   # 진행 막대가 통신 줄을 채우지 않게
        # v2.0.4 — --target 폴더(torch·transformers)를 워커가 찾게
        self.site = str((env or {}).get("site") or "")
        if self.site:
            old = env2.get("PYTHONPATH") or ""
            env2["PYTHONPATH"] = self.site + (os.pathsep + old if old else "")
        self.cmd = py_with_site([self.python, "-u"], self.site, self.script)
        self.proc = subprocess.Popen(
            self.cmd,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1, env=env2, **opts)
        self._reader = threading.Thread(target=self._read_stdout, daemon=True)
        self._reader.start()
        self._err = threading.Thread(target=self._read_stderr, daemon=True)
        self._err.start()

    # ---- 읽기
    def _read_stdout(self):
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    self._q.put(json.loads(line))
                except Exception:
                    self._q.put({"event": "text", "text": line})
        except Exception:
            pass
        self._q.put({"event": "eof"})

    def _read_stderr(self):
        try:
            for line in self.proc.stderr:
                line = line.rstrip()
                if not line:
                    continue
                low = line.lower()
                if "%|" in line or "it/s]" in line or "b/s]" in line:   # 진행 막대
                    continue
                if "error" in low or "warning" in low or "download" in low:
                    log("  Cohere: " + (line[-220:] if len(line) > 240 else line))
        except Exception:
            pass

    def alive(self):
        return self.proc.poll() is None

    def close(self, wait=3.0):
        try:
            if self.alive():
                try:
                    self.proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                    self.proc.stdin.flush()
                except Exception:
                    pass
                t0 = time.time()
                while self.alive() and time.time() - t0 < wait:
                    time.sleep(0.05)
        finally:
            if self.alive():
                try:
                    self.proc.terminate()
                except Exception:
                    pass
            try:
                for f in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
                    f and f.close()
            except Exception:
                pass

    # ---- 요청
    def request(self, job, timeout=600.0, on_event=None):
        with self._lock:
            self.id += 1
            jid = self.id
            job = dict(job)
            job["id"] = jid
            if not self.alive():
                raise CohereError("Cohere 워커가 끝났습니다", "run")
            try:
                self.proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            except Exception as e:
                raise CohereError(f"Cohere 워커에 보내지 못했습니다: {e}", "run")
            t0 = time.time()
            while True:
                left = timeout - (time.time() - t0)
                if left <= 0:
                    self.close(wait=0.5)
                    raise CohereError(f"Cohere 인식이 {int(timeout)}초 안에 끝나지 않았습니다", "timeout")
                try:
                    msg = self._q.get(timeout=min(left, 30.0))
                except queue.Empty:
                    if not self.alive():
                        raise CohereError("Cohere 워커가 멈췄습니다 (메모리 부족일 수 있음)", "run")
                    continue
                ev = msg.get("event")
                if ev == "eof":
                    raise CohereError("Cohere 워커가 끝났습니다 (메모리 부족 또는 라이브러리 오류)", "run")
                if ev == "text":
                    continue
                if ev in ("loading", "ready"):
                    if ev == "ready":
                        self.ready = msg
                        where = msg.get("device_name") or msg.get("device") or ""
                        if on_event:
                            on_event(msg)
                        log(f"  Cohere 모델을 읽었습니다 ({where or 'CPU'} · torch {msg.get('torch') or ''})")
                    elif on_event:
                        on_event(msg)
                    continue
                if msg.get("id") not in (None, jid):
                    continue
                if msg.get("ok"):
                    return msg
                raise CohereError(msg.get("error") or "Cohere 인식 오류", msg.get("code") or "run")


_WORKERS = {}
_WORKERS_LOCK = threading.Lock()


def _worker_for(env, model):
    key = (env.get("python"), model)
    with _WORKERS_LOCK:
        w = _WORKERS.get(key)
        if w is not None and w.alive():
            return w
        if w is not None:
            w.close(wait=0.2)
        # 다른 모델의 워커는 닫아 메모리를 비웁니다 (2B + Nano 를 같이 들고 있지 않게)
        for k, other in list(_WORKERS.items()):
            if k[1] != model:
                try:
                    other.close(wait=0.5)
                except Exception:
                    pass
                _WORKERS.pop(k, None)
        w = _Worker(env["python"], model, env)
        _WORKERS[key] = w
        return w


def close_workers():
    """프로그램을 닫을 때 — 워커를 정리합니다 (atexit 에서도 부름)"""
    with _WORKERS_LOCK:
        for w in list(_WORKERS.values()):
            try:
                w.close(wait=0.5)
            except Exception:
                pass
        _WORKERS.clear()


# ---------------------------------------------------------------- 설치
PKGS = ["torch", "torchaudio", "accelerate", "soundfile", "librosa"]


def transformers_requirement():
    """단어 타임스탬프는 아직 정식 배포 전 — GitHub main 판을 받습니다

    git 이 있으면 git+https 로, 없으면(윈도우 기본 설치) main.zip 으로 받습니다.
    """
    if shutil.which("git"):
        return "transformers[torch,audio] @ git+https://github.com/huggingface/transformers"
    return "https://github.com/huggingface/transformers/archive/refs/heads/main.zip"


def _stream(cmd, say, cwd=None, timeout=None, should_stop=None):
    """명령을 돌리며 출력을 한 줄씩 say() 로 — (성공?, 마지막 출력)"""
    say("$ " + " ".join(str(c) for c in cmd))
    opts = {"creationflags": NOWIN} if IS_WIN else {}
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    try:
        p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", bufsize=1, cwd=cwd, env=env, **opts)
    except Exception as e:
        say(f"  실행하지 못했습니다: {e}")
        return False, str(e)
    tail = []
    last = 0.0
    try:
        for line in p.stdout:
            line = line.rstrip()
            if not line:
                continue
            tail.append(line)
            if len(tail) > 40:
                tail.pop(0)
            now = time.time()
            if now - last > 0.4 or "error" in line.lower():     # 진행 막대는 너무 잦아 줄입니다
                say("  " + line[:300])
                last = now
            if should_stop and should_stop():
                try:
                    p.terminate()
                except Exception:
                    pass
                say("  · 사용자가 멈췄습니다")
                return False, "사용자가 멈춤"
    finally:
        try:
            p.wait(timeout=timeout or None)
        except Exception:
            pass
    return (p.returncode == 0), "\n".join(tail[-6:])


GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"


def _pip_ok(cmd):
    """이 Python 에 pip 가 있나 — (됨?, 버전 줄)"""
    try:
        r = subprocess.run([str(c) for c in list(cmd) + ["-m", "pip", "--version"]],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, creationflags=NOWIN)
    except Exception as e:
        return False, str(e)
    text = ((r.stdout or "") + (r.stderr or "")).strip()
    return (r.returncode == 0), text


def _urlopen(url, timeout=90):
    """SSL 인증서를 챙긴 urlopen (맥·사내망 — net_ssl 이 있으면 그것)"""
    try:
        import net_ssl
        return net_ssl.urlopen(url, timeout=timeout)
    except Exception:
        import urllib.request
        return urllib.request.urlopen(url, timeout=timeout)


def ensure_pip(python, say=None, should_stop=None):
    """pip 가 없으면 get-pip.py 로 받아 둡니다 (embeddable 파이썬 대비) — (됨?, 출력)"""
    say = say or (lambda s: None)
    ok, out = _pip_ok([python])
    if ok:
        return True, out
    say("  pip 가 없습니다 — get-pip.py 로 pip 를 먼저 받습니다")
    dest = Path(tempfile.gettempdir()) / "shortmaker_get-pip.py"
    try:
        with _urlopen(GET_PIP_URL) as r:
            data = r.read()
        dest.write_bytes(data)
        say(f"  get-pip.py 를 받았습니다 ({len(data) / 1024:.0f}KB)")
    except Exception as e:
        msg = f"get-pip.py 를 받지 못했습니다 ({type(e).__name__}: {e})"
        say("  " + msg)
        return False, msg
    ok, out = _stream([str(python), str(dest), "--no-warn-script-location",
                       "--disable-pip-version-check"], say, should_stop=should_stop)
    ok2, out2 = _pip_ok([python])
    if not ok2:
        say("  pip 를 갖추지 못했습니다 — " + (out2 or out))
        return False, out2 or out
    return True, out2


def _venv_broken_reason(text):
    """venv 만들기 실패 출력 → 사람이 읽는 한 줄 (내장 파이썬이면 런처 복사 실패)"""
    text = str(text or "").strip()
    low = text.lower()
    if "venvwlauncher" in low or "venvlauncher" in low or "unable to copy" in low:
        return "내장 파이썬에 venv 런처(venvlauncher.exe)가 없습니다"
    if not text:
        return "알 수 없는 이유"
    return text.splitlines()[-1][:200]


def _venv_capable(python):
    """이 Python 으로 `-m venv` 를 만들 수 있나 (내장 파이썬에는 런처가 없다) — (됨?, 이유)

    `python` 은 명령 목록([python3.12]) 이거나 실행 파일 경로 하나 모두 됩니다.
    임시 폴더에 한 번 만들어 보고 지웁니다. 윈도우 설치형의 내장 파이썬은 venv 런처
    (venvlauncher.exe·venvwlauncher.exe)가 빠져 있어 "Unable to copy '…\\venvwlauncher.exe'"
    로 실패합니다 (v2.0.4).
    """
    cmd = [str(c) for c in (python if isinstance(python, (list, tuple)) else [python])]
    tmp = Path(tempfile.mkdtemp(prefix="sm_venvtest_")) / "v"
    try:
        r = subprocess.run(cmd + ["-m", "venv", str(tmp)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=300,
                           creationflags=NOWIN)
        text = ((r.stdout or "") + (r.stderr or "")).strip()
        ok = (r.returncode == 0) and bool(venv_python(tmp))
        return ok, ("" if ok else _venv_broken_reason(text))
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def install_env(say=None, should_stop=None, python=None):
    """Cohere 환경(torch·transformers main·torchaudio …)을 설치

    · 처음 한 번만 하면 됩니다. torch 는 2~3GB, transformers main 은 수십 MB 입니다.
    · 이미 설치돼 있으면 곧바로 {'ok': True, '이미': True} 를 돌려줍니다.
    · **venv 를 만들 수 있는 Python 이면 venv 에**, 윈도우 설치형의 내장 파이썬처럼
      venv 런처가 없으면 `~/.shortmaker_cohere_site` 에 `pip install --target` 으로 받고
      워커를 띄울 때 그 폴더를 sys.path 맨 앞에 넣습니다 (v2.0.4).
    """
    say = say or (lambda s: None)
    env = check_env()
    if env["ok"]:
        say("이미 Cohere 환경이 준비돼 있습니다 — " + env["python"])
        return {"ok": True, "already": True, "env": env}
    base = [python] if python else None
    ver = ""
    if base:
        ok, ver = _py_ok(base)
        if not ok:
            base = None
    if not base:
        cmd, ver = base_python()
        base = cmd
    if not base:
        msg = ("Python 3.11 이상을 찾지 못했습니다 — python.org 에서 3.11+ 를 설치한 뒤 "
               "다시 [환경 설치]를 눌러 주세요")
        say(msg)
        return {"ok": False, "error": msg}
    if should_stop and should_stop():
        return {"ok": False, "error": "사용자가 멈춤"}
    vd = venv_dir()
    py = str(venv_python(vd) or "")
    mode = "venv"
    if not py:
        say(f"Cohere 환경을 만듭니다 — Python {ver} · 폴더 {vd}")
        able, why = _venv_capable(base)
        if able:
            ok, out = _stream(list(base) + ["-m", "venv", str(vd)], say, should_stop=should_stop)
            if not ok or not venv_python(vd):
                able = False
                why = _venv_broken_reason(out)
        if able and venv_python(vd):
            py = str(venv_python(vd))
        else:
            # v2.0.4 — venv 를 만들 수 없는 내장 파이썬: 독립 패키지 폴더에 --target
            mode = "site"
            py = str(base[0])
            sd = site_dir()
            say("  이 Python 으로는 venv 를 만들 수 없습니다" + (f" ({why})" if why else ""))
            say(f"  → 폴더 설치로 바꿉니다 — {py} + {sd} (sys.path 주입)")
            try:
                shutil.rmtree(vd, ignore_errors=True)      # 실패해 남은 반쪽 venv 정리
            except Exception:
                pass
            sd.mkdir(parents=True, exist_ok=True)
    else:
        say(f"이미 만든 venv 를 씁니다 — {py}")
    target = str(site_dir()) if mode == "site" else None
    if mode == "site":
        ok, out = ensure_pip(py, say, should_stop)
        if not ok:
            msg = ("이 내장 파이썬에는 pip 도 없어 Cohere 환경을 받지 못했습니다 — "
                   f"{out}\n  수동 설치: {py} -m pip install --target \"{target}\" "
                   + " ".join(PKGS))
            say(msg)
            return {"ok": False, "error": msg, "mode": mode}
        say("pip 를 최신으로 올립니다")
        _stream([py, "-m", "pip", "install", "--upgrade", "--target", target,
                 "pip", "wheel", "setuptools", "--disable-pip-version-check",
                 "--no-warn-script-location"], say, should_stop=should_stop)
    else:
        say("pip 를 최신으로 올립니다")
        _stream([py, "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools"],
                say, should_stop=should_stop)

    def pip_install(reqs, what):
        cmd = [py, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check",
               "--no-warn-script-location"]
        if target:
            cmd += ["--target", target]
        cmd += list(reqs)
        ok, out = _stream(cmd, say, should_stop=should_stop)
        if not ok:
            msg = f"{what} 설치에 실패했습니다 — {out}"
            say(msg)
            return False, msg
        return True, ""

    say("torch · torchaudio · accelerate · soundfile · librosa 를 받습니다 (약 2~3GB, 오래 걸립니다)")
    ok, msg = pip_install(PKGS, "torch")
    if not ok:
        return {"ok": False, "error": msg, "mode": mode}
    req = transformers_requirement()
    say("transformers 최신판(GitHub main)을 받습니다 — Cohere 2.0 단어 타임스탬프에 필요")
    ok, msg = pip_install([req], "transformers")
    if not ok:
        return {"ok": False, "error": msg, "mode": mode}
    clear_env_cache()
    env = check_env(force=True)
    if env["ok"]:
        where = f"GPU · {env['device']}" if env.get("cuda") else "CPU"
        say(f"✔ Cohere 환경 준비 완료 ({where} · torch {env['torch']})"
            + (f" · 폴더 방식" if env.get("site") else ""))
        return {"ok": True, "env": env, "mode": mode}
    msg = f"설치는 끝났지만 확인에 실패했습니다 — {env['why']}"
    if mode == "site":
        msg += (f"\n  받은 폴더: {target}\n  수동 확인: {py} -c \"import sys;"
                f"sys.path.insert(0, r'{target}');import torch,transformers\"")
    say(msg)
    return {"ok": False, "error": msg, "env": env, "mode": mode}


def install_async(say=None, done=None, should_stop=None):
    """[환경 설치] 단추용 — 뒤에서 설치하고 끝나면 done(결과) 을 부릅니다"""

    def work():
        try:
            res = install_env(say=say, should_stop=should_stop)
        except Exception as e:
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            if say:
                say("  ✖ " + res["error"])
        if done:
            try:
                done(res)
            except Exception:
                pass

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------- 모델 캐시
def hf_cache_roots():
    out = []
    for key in ("HUGGINGFACE_HUB_CACHE", "HF_HUB_CACHE", "HF_HOME", "TRANSFORMERS_CACHE"):
        v = os.environ.get(key)
        if v:
            p = Path(v).expanduser()
            out.append(p / "hub" if key in ("HF_HOME", "TRANSFORMERS_CACHE") else p)
    out.append(Path.home() / ".cache" / "huggingface" / "hub")
    if IS_WIN:
        lad = os.environ.get("LOCALAPPDATA")
        if lad:
            out.append(Path(lad) / "huggingface" / "hub")
    if IS_MAC:
        out.append(Path.home() / "Library" / "Caches" / "huggingface" / "hub")
    seen, uniq = set(), []
    for p in out:
        if str(p) not in seen:
            seen.add(str(p))
            uniq.append(p)
    return uniq


def model_cached(model=None):
    """모델 무게가 이미 받아져 있는지 (처음 받을 때 몇 GB 를 내려받는다고 알려 주려고)"""
    mid = model or MODEL_ID["cohere"]
    folder = "models--" + mid.replace("/", "--")
    for root in hf_cache_roots():
        d = root / folder / "snapshots"
        try:
            for snap in d.iterdir():
                if (snap / "config.json").is_file():
                    return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------- 받아쓰기
def _clock(sec):
    try:
        sec = max(0, int(round(float(sec))))
    except (TypeError, ValueError):
        return "0:00"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return (f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")


def windows_of(start, dur, win=None):
    """(시작, 길이) → [(시작, 길이)] — 긴 클립을 120초씩 나눕니다 (0 = 끝까지)"""
    try:
        start = max(0.0, float(start or 0))
    except (TypeError, ValueError):
        start = 0.0
    try:
        dur = float(dur or 0)
    except (TypeError, ValueError):
        dur = 0.0
    win = float(win or DEFAULT_WINDOW)
    if dur <= 0:
        return [(start, 0.0)]
    out, pos, end = [], start, start + dur
    while pos < end - 0.05:
        d = min(win, end - pos)
        out.append((pos, d))
        pos += d
    return out or [(start, dur)]


def _cut_wav(ffmpeg, video, start, dur, tmp, wav=None):
    """16kHz 모노 WAV 한 토막 — 미리 뽑아 둔 whole.wav 가 있으면 그 안에서 자릅니다"""
    tmp = Path(tmp)
    tag = f"{int(round(start * 1000))}_{int(round(float(dur or 0) * 1000))}"
    out = tmp / f"cohere_{tag}.wav"
    if out.is_file() and out.stat().st_size > 44:
        return out
    base = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, start):.3f}"]
    if dur and float(dur) > 0:
        base += ["-t", f"{float(dur):.3f}"]
    src = wav if (wav and Path(wav).is_file()) else video
    cmd = base + ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", str(out)]
    try:
        r = subprocess.run(cmd, capture_output=True, creationflags=NOWIN, timeout=600)
    except Exception:
        return None
    if r.returncode != 0 or not out.is_file() or out.stat().st_size <= 44:
        return None
    return out


def words_from_chunks(chunks, offset=0.0, spaces=True):
    """공식 align_word_timestamps 결과 → [(시작, 끝, 글자)]

    · timestamp 가 (시작, 끝) 이거나 [시작, 끝] / None 일 수 있습니다.
    · 끝이 None 이면 시작 + 0.2초로 보정합니다 (brief 규칙).
    · 다음 낱말과 붙어 있으면 앞에 한 칸을 넣습니다 — Whisper 의 word 와 같은 모양
      (make_chunks·기사 매칭이 글자를 그대로 이어 붙이기 때문).
    """
    out = []
    prev_text = ""
    # align_word_timestamps 결과를 그대로 넣은 경우(감싼 모양)도 풀어 줍니다
    if isinstance(chunks, dict):
        chunks = chunks.get("chunks") or []
    if (isinstance(chunks, (list, tuple)) and chunks and isinstance(chunks[0], dict)
            and isinstance(chunks[0].get("chunks"), list)):
        chunks = chunks[0].get("chunks") or []
    for row in chunks or []:
        if isinstance(row, str):
            text, stamp = row, None
        elif isinstance(row, dict):
            text = str(row.get("text") or "")
            stamp = row.get("timestamp", row.get("timestamps"))
        else:
            continue
        if not text.strip():
            continue
        s = e = None
        if isinstance(stamp, (list, tuple)):
            if len(stamp) >= 1 and stamp[0] is not None:
                try:
                    s = float(stamp[0])
                except (TypeError, ValueError):
                    s = None
            if len(stamp) >= 2 and stamp[1] is not None:
                try:
                    e = float(stamp[1])
                except (TypeError, ValueError):
                    e = None
        elif isinstance(stamp, (int, float)):
            s = float(stamp)
        if s is None:
            s = out[-1][1] - offset if out else 0.0
        if e is None or e < s:
            e = s + 0.2
        if spaces and prev_text and not prev_text.endswith(" ") and not text.startswith(" "):
            text = " " + text
        out.append((max(0.0, s + offset), max(0.0, e + offset), text))
        prev_text = text
    return out


def _nice_error(err):
    """워커 오류 → 사람이 읽는 한 줄 (원인은 괄호에 그대로)"""
    code = getattr(err, "code", "run")
    text = str(err)
    if code == "oom":
        return ("메모리가 부족해 Cohere 모델을 돌리지 못했습니다 — Nano 모델로 바꾸거나 "
                f"설정.ini [자막] Cohere창초 를 줄여 보세요 ({text})")
    if code == "load":
        return ("Cohere 모델을 읽지 못했습니다 — [환경 설치]로 torch·transformers 를 다시 확인해 주세요 "
                f"({text})")
    if code == "no_support":
        return ("transformers 가 Cohere 2.0 을 아직 모릅니다 — [환경 설치]로 최신판을 다시 받아 주세요 "
                f"({text})")
    if code == "timeout":
        return f"Cohere 인식이 너무 오래 걸려 멈췄습니다 — 짧은 구간으로 나눠 다시 시도해 보세요 ({text})"
    return text


def _chunks_from_msg(msg):
    rows = msg.get("chunks") or []
    if rows and isinstance(rows[0], dict) and "chunks" in rows[0]:
        rows = rows[0].get("chunks") or []
    return rows


def transcribe_clip(ffmpeg, video, start, dur, tmp, S=None, wav=None):
    """클립 하나 받아쓰기 → ([(시작, 끝, 글자)] 또는 None, 오류 설명 또는 None)

    돌려주는 시간은 **클립 기준**(shorts_maker.transcribe 와 같음)입니다.
    모델이 아직 없으면 첫 호출 때 몇 GB 를 내려받습니다.
    """
    S = dict(S or {})
    key = engine_key(S)
    if key == "whisper":
        return None, "Whisper 엔진입니다"
    env = check_env()
    if not env["ok"]:
        return None, (env["why"] + (f" — {env['hint']}" if env.get("hint") else ""))
    model = MODEL_ID[key]
    if not model_cached(model):
        log(f"  ※ Cohere 모델({SHORT[key]}, {MODEL_SIZE_GB.get(key, '')})을 처음 받습니다 "
            "— 이번 한 번만 오래 걸립니다")
    lang = language_of(S)
    mode = transcript_mode_of(S)
    spaces = (lang not in NO_SPACE_LANGS)
    wins = windows_of(start, dur, window_seconds(S))
    base = max(0.0, float(start or 0))
    out = []
    for i, (pos, span) in enumerate(wins):
        audio = _cut_wav(ffmpeg, video, pos, span, tmp, wav)
        if audio is None:
            msg = "소리를 뽑지 못했습니다 (무음이거나 오디오가 없는 영상일 수 있음)"
            if out:
                log("  ※ " + msg + " — 여기까지 알아든 내용으로 계속합니다")
                return out, None
            return None, msg
        where = f"{SHORT[key]} · {_clock(pos)}"
        if span:
            where += f"~{_clock(pos + span)}"
        if len(wins) > 1:
            where += f" ({i + 1}/{len(wins)})"
        log(f"  음성 인식 중... ({where})")
        t0 = time.time()
        try:
            w = _worker_for(env, model)
            timeout = 7200.0 if w.ready is None else max(300.0, 900.0 + float(span or 0) * 6)
            msg = w.request({"audio": str(audio), "model": model,
                             "language": lang, "transcript_mode": mode}, timeout=timeout)
        except CohereError as e:
            if e.code == "no_support":
                clear_env_cache()
            msg = _nice_error(e)
            if out:      # 앞 창에서 알아들은 것이 있으면 그것으로 자막을 만듭니다
                log(f"  ※ Cohere 인식이 도중에 멈췄습니다 — 여기까지 알아들은 내용으로 계속합니다: {msg}")
                return out, None
            return None, msg
        except Exception as e:
            if out:
                log(f"  ※ Cohere 인식 중 오류 — 여기까지 알아들은 내용으로 계속합니다: {e}")
                return out, None
            return None, f"{type(e).__name__}: {e}"
        rows = _chunks_from_msg(msg)
        part = words_from_chunks(rows, offset=pos - base, spaces=spaces)
        if not part:
            log(f"  ※ 이 구간에서 알아들은 말이 없습니다 ({where})")
        out += part
        took = time.time() - t0
        if len(wins) > 1:
            log(f"  음성 인식 {int((i + 1) / len(wins) * 100)}% ({where} · {took:.0f}초)")
    return out, None


def describe(S=None):
    """진행 기록 한 줄용 설명 — 'Cohere 2.0 Nano · CPU · 준비됨'"""
    key = engine_key(S)
    if key == "whisper":
        return "Whisper"
    env = check_env()
    if env["ok"]:
        where = f"GPU · {env['device']}" if env.get("cuda") else "CPU"
        return f"{SHORT[key]} · {where} · torch {env['torch']}"
    return f"{SHORT[key]} · 환경 없음 ({env['why']})"


def engine_note(S=None, allow_probe=True):
    """shorts_maker.whisper_engine 과 같은 모양의 dict — 화면·기록이 함께 씁니다

    allow_probe=False 면 확인해 둔 결과만 씁니다 (시작할 때 화면이 멈추지 않게).
    """
    key = engine_key(S)
    env = check_env() if allow_probe else (cached_env() or {
        "ok": False, "why": "환경을 확인하는 중입니다", "hint": "", "python": "",
        "torch": "", "cuda": False, "device": "", "venv": str(venv_dir())})
    ok = env["ok"]
    where = (f"GPU · {env['device']}" if env.get("cuda") else "CPU") if ok else "환경 없음"
    return {"engine": key, "label": f"{SHORT[key]} ({where})", "model": MODEL_ID.get(key, ""),
            "beam": 0, "beam_text": "단어 타임스탬프",
            "reason": "" if ok else env["why"], "hint": env.get("hint", ""),
            "installed": ok, "gpu": env.get("device", ""), "python": env.get("python", ""),
            "env": env}


atexit.register(close_workers)
