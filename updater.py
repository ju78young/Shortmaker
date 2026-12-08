# -*- coding: utf-8 -*-
"""업데이트 확인·내려받기 — 쇼츠 메이커 v1.4.3

창 위쪽 [🔄 업데이트 확인] 이 이 파일을 씁니다.
  · GitHub `ju78young/Shortmaker` 의 최신 릴리즈(releases/latest)를 봅니다.
  · 지금 버전보다 새 버전이면 설치 파일을 내려받아 실행합니다.
      윈도우 → Shortmaker-Setup-vX.Y.Z.exe (설치 창이 열리고, 새 버전이 덮어씁니다)
      맥     → Shortmaker-X.Y.Z-macOS-arm64.dmg
               (v1.4.3 — .dmg 를 열어 주기만 하지 않고 앱을 새 판으로 **바꿔 넣고 다시 켭니다**.
                그래서 업데이트마다 손으로 `xattr -cr` · `codesign` 을 하지 않아도 됩니다.
                하는 일: 앱 종료 기다림 → hdiutil attach -nobrowse -readonly → ditto 복사
                → xattr -cr → codesign --force --deep --sign - → hdiutil detach → open)
      맥 .dmg 는 릴리즈의 `….dmg.sha256` 과 지문을 맞춰 봅니다 (v1.4.3).
      윈도우 .exe 는 릴리즈의 `….manifest.json` 과 크기·지문을 맞춰 봅니다 (v1.4.1).

내려받는 곳 (v1.3.3)
  설치 폴더가 아니라 윈도우 임시 폴더(%TEMP%\\Shortmaker-update)에 받습니다.
  v1.3.2 까지는 설치 폴더 안(업데이트\\)에 받았는데, 설치형은 그 폴더가 곧 설치 폴더라
  설치 프로그램이 '설치 폴더에서 도는 프로세스'를 닫을 때 자기 자신(Setup.exe)까지
  끝나 버려 설치가 조용히 사라졌습니다.

네트워크·깃허브가 막혀 있으면 조용히 실패하고 창에서 안내만 합니다.
"""
import hashlib
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

import net_ssl
import shorts_maker as sm

REPO = "ju78young/Shortmaker"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE_LATEST = f"https://github.com/{REPO}/releases/latest"
CURRENT = sm.APP_VERSION
USER_AGENT = f"Shortmaker/{CURRENT} (+{PAGE_LATEST})"


def parse_version(text):
    """'v1.2.10' · '1.2' → (1, 2, 10) · (1, 2)

    숫자가 아닌 글자(맥·베타 등)는 무시합니다. 읽을 수 없으면 빈 튜플.
    """
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:4])


def is_newer(latest, current=CURRENT):
    """latest 가 current 보다 새 버전인가 — (1,2,10) > (1,2,9), 잘린 자리는 0"""
    a, b = parse_version(latest), parse_version(current)
    if not a or not b:
        return False
    n = max(len(a), len(b))
    a += (0,) * (n - len(a))
    b += (0,) * (n - len(b))
    return a > b


def pick_asset(assets, system=None):
    """내려받을 파일 고르기 — 윈도우는 Setup exe, 맥은 dmg (없으면 None)"""
    system = (system or sys.platform).lower()
    items = [a for a in (assets or []) if isinstance(a, dict) and a.get("name") and a.get("url")]
    if system.startswith("darwin") or system == "mac":
        # Shortmaker-1.4.3-macOS-arm64.dmg — 지문 파일(.dmg.sha256)은 .dmg 로 끝나지 않아 걸러집니다
        dmgs = [a for a in items if a["name"].lower().endswith(".dmg")]
        want = [a for a in dmgs if "macos" in a["name"].lower()] or dmgs
    elif system.startswith("win"):
        want = [a for a in items if a["name"].lower().endswith(".exe")
                and "setup" in a["name"].lower()]
        if not want:
            want = [a for a in items if a["name"].lower().endswith(".exe")]
    else:
        want = [a for a in items if a["name"].lower().endswith((".zip", ".tar.gz"))]
    return want[0] if want else None


def normalize(payload):
    """GitHub 응답 → 화면에서 쓰기 좋은 모양"""
    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    version = ".".join(str(x) for x in parse_version(tag)) or tag.lstrip("v")
    assets = []
    for a in payload.get("assets") or []:
        if not isinstance(a, dict):
            continue
        assets.append({"name": a.get("name") or "", "url": a.get("browser_download_url") or "",
                       "size": int(a.get("size") or 0)})
    return {"tag": tag, "version": version, "name": payload.get("name") or tag,
            "notes": payload.get("body") or "", "page": payload.get("html_url") or PAGE_LATEST,
            "assets": assets, "published": payload.get("published_at") or ""}


def latest(timeout=8.0):
    """GitHub 최신 릴리즈 — 실패하면 예외(창에서 안내)"""
    req = urllib.request.Request(API_LATEST, headers={
        "User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with net_ssl.urlopen(req, timeout=timeout) as r:
        payload = json.loads(r.read().decode("utf-8", "replace"))
    info = normalize(payload)
    if not info["version"]:
        raise RuntimeError("최신 릴리즈에서 버전을 읽지 못했습니다.")
    return info


def manifest_name_for(installer_name):
    """설치 파일 이름 → 옆에 붙는 확인 기록 이름

    Shortmaker-Setup-v1.4.1.exe → Shortmaker-Setup-v1.4.1.manifest.json
    (빌드할 때 build_installer.py 가 같은 이름으로 만듭니다)
    """
    name = str(installer_name or "").strip()
    base = name[:-4] if name.lower().endswith(".exe") else name
    return base + ".manifest.json"


def sha256_file(path, chunk=1048576):
    """파일의 sha256 (16진 문자열)"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def fetch_json(url, timeout=10.0):
    """작은 JSON 하나 받기 (확인 기록용)"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with net_ssl.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def sidecar_name_for(asset_name):
    """설치 파일 이름 → 옆에 붙는 지문 파일 이름 (v1.4.3, 맥 .dmg)

    Shortmaker-1.4.3-macOS-arm64.dmg → Shortmaker-1.4.3-macOS-arm64.dmg.sha256
    (빌드할 때 `shasum -a 256` 이 같은 이름으로 만듭니다)
    """
    return str(asset_name or "").strip() + ".sha256"


def parse_sha256_text(text):
    """`.sha256` 파일 내용 → 64자리 지문 (없으면 '')

    `shasum -a 256` 은 '<지문>  <파일이름>' 꼴로 씁니다. 지문만 있는 파일도 받습니다.
    """
    m = re.search(r"\b([0-9a-fA-F]{64})\b", str(text or ""))
    return m.group(1).lower() if m else ""


def verify_sidecar(path, assets=None, name=None, timeout=10.0):
    """받은 .dmg 가 릴리즈의 `.dmg.sha256` 과 같은지 → (맞음, 사유)  (v1.4.3)

    · 지문 파일이 없으면 (True, 'sha256 기록 없음') — 예전 릴리즈도 그대로 설치할 수 있게
    · 다르면 (False, 사유) — 받은 파일을 지우고 다시 받게 합니다
    """
    path = Path(path)
    name = name or path.name
    want_name = sidecar_name_for(name)
    url = ""
    for a in assets or []:
        if isinstance(a, dict) and a.get("name") == want_name and a.get("url"):
            url = a["url"]
            break
    if not url:
        return True, "sha256 기록 없음"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with net_ssl.urlopen(req, timeout=timeout) as r:
            text = r.read(4096).decode("utf-8", "replace")
    except Exception as e:
        return True, f"sha256 기록을 읽지 못함 ({e})"
    want = parse_sha256_text(text)
    if not want:
        return True, "sha256 기록에 해시 없음"
    try:
        got = sha256_file(path)
    except Exception as e:
        return False, f"받은 파일을 확인하지 못함 ({e})"
    if got != want:
        return False, f"sha256 다름 (기록 {want[:12]}… / 받은 {got[:12]}…)"
    return True, "sha256 확인"


def verify_download(path, assets=None, installer_name=None, timeout=10.0):
    """받은 설치 파일이 릴리즈의 확인 기록과 같은지 → (맞음, 사유)

    · 맥 .dmg 는 옆의 `.dmg.sha256` 과 지문을 맞춰 봅니다 (v1.4.3)
    · 윈도우 .exe 는 `.manifest.json` 의 크기·sha256 과 맞춰 봅니다 (v1.4.1)
    · 기록이 없으면 (True, '확인 기록 없음') — 예전 릴리즈도 그대로 설치할 수 있게
    · 크기·sha256 이 다르면 (False, 사유) — 받은 파일을 지우고 다시 받게 합니다
    """
    path = Path(path)
    name = installer_name or path.name
    if str(name).lower().endswith(".dmg"):
        return verify_sidecar(path, assets, name, timeout=timeout)
    mname = manifest_name_for(name)
    url = ""
    for a in assets or []:
        if isinstance(a, dict) and a.get("name") == mname and a.get("url"):
            url = a["url"]
            break
    if not url:
        return True, "확인 기록 없음"
    try:
        data = fetch_json(url, timeout=timeout)
    except Exception as e:
        return True, f"확인 기록을 읽지 못함 ({e})"
    want = str(data.get("sha256") or "").strip().lower()
    size = int(data.get("size") or 0)
    if not want and not size:
        return True, "확인 기록에 해시 없음"
    try:
        got_size = path.stat().st_size
        got = sha256_file(path)
    except Exception as e:
        return False, f"받은 파일을 확인하지 못함 ({e})"
    if size and got_size != size:
        return False, f"크기 다름 (기록 {size} / 받은 {got_size})"
    if want and got != want:
        return False, f"sha256 다름 (기록 {want[:12]}… / 받은 {got[:12]}…)"
    return True, "sha256 확인"


def error_text(e):
    """업데이트 실패 이유를 사람이 읽는 글로 — 인증서(SSL) 오류는 따로 안내 (v1.5.1)

    맥에서 나던 `CERTIFICATE_VERIFY_FAILED ... unable to get local issuer certificate` 는
    certifi CA 를 붙여 고쳤지만(net_ssl), 그래도 나는 경우를 위해 무슨 일인지 쉽게 적습니다.
    """
    msg = str(e or "")
    hint = net_ssl.describe_error(e)
    if hint:
        tail = net_ssl.mac_hint()
        return "\n".join(x for x in (hint, tail, f"(원래 오류: {msg})") if x)
    return msg


def human_size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit in ("B", "KB") else f"{n:.1f}{unit}"
        n /= 1024.0
    return f"{n:.1f}GB"


def download(url, dest, progress=None, should_stop=None, timeout=30.0):
    """설치 파일 받기 — .part 로 받고 끝나면 이름을 바꿉니다(중간에 끊겨도 안전)"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    got = 0
    total = 0
    try:
        with net_ssl.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                if should_stop and should_stop():
                    raise RuntimeError("내려받기를 멈췄습니다.")
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    if total and got != total:
        try:
            part.unlink()
        except OSError:
            pass
        raise RuntimeError(f"내려받은 크기가 맞지 않습니다 ({got}/{total}바이트)")
    os.replace(part, dest)
    return dest


def download_dir():
    """내려받은 설치 파일을 둘 폴더 — 설치 폴더 '밖' 이어야 합니다 (v1.3.3)

    설치형에서 sm.BASE 는 곧 설치 폴더입니다. 그 안에 Setup.exe 를 받아 두면
    설치 프로그램이 설치 폴더의 프로세스를 정리할 때 자기 자신까지 닫혀 설치가 되지 않습니다.
    윈도우 임시 폴더를 먼저 쓰고, 쓸 수 없을 때만 다른 곳으로 물러납니다.
    """
    cands = [Path(tempfile.gettempdir()) / "Shortmaker-update",
             Path.home() / "Shortmaker-update"]
    for cand in cands:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".쓰기확인"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return cand
        except Exception:
            continue
    return cands[0]


def download_dir_is_outside_install(download=None, base=None):
    """내려받는 폴더가 설치 폴더(쓰는 폴더) 밖인가 — 검사·설명용 (v1.3.3)"""
    try:
        d = Path(download or download_dir()).resolve()
        b = Path(base or sm.BASE).resolve()
    except Exception:
        return False
    return b != d and b not in d.parents


def run_installer(path):
    """내려받은 설치 파일 열기 — 윈도우는 설치 창, 맥은 새 앱으로 바꿔 넣고 다시 켬"""
    path = Path(path)
    if not path.exists():
        raise RuntimeError("내려받은 파일이 없습니다.")
    kind = update_kind()
    if kind == "installer":
        os.startfile(str(path))          # noqa: SIM115 — 설치 창이 열립니다
        return "installer"
    if kind == "mac_update":
        # v1.4.3 — .dmg 를 열어 주기만 하지 않고, 앱이 끝나면 새 앱으로 바꿔 넣고 다시 켭니다
        start_mac_update(path)
        return "mac_update"
    if kind == "dmg":
        subprocess.Popen(["open", str(path)])
        return "dmg"
    raise RuntimeError("이 운영체제에서는 설치 파일을 자동으로 열지 않습니다.")


# ---------------------------------------------------------------- 맥 자동 업데이트 (v1.4.3)
#
# 왜 필요한가
#   맥에서 .dmg 를 새로 받아 응용 프로그램 폴더에 끌어다 놓으면, 받은 표시(격리) 때문에
#   "손상되었기 때문에 열 수 없습니다" 가 뜨고, 매번 터미널에서
#       xattr -cr /Applications/Shortmaker.app && codesign --force --deep --sign - /Applications/Shortmaker.app
#   을 처야 했습니다. 이제 업데이트는 앱이 스스로 그 일을 합니다.

def is_frozen():
    """묶은 앱(.app·.exe)으로 도는가 — 아니면 소스 실행(개발용)"""
    return bool(getattr(sys, "frozen", False))


def update_kind(system=None, frozen=None):
    """업데이트를 어떻게 마칠지 — 'installer'(윈도우) · 'mac_update'(맥 묶은 앱) · 'dmg'(맥 소스 실행) · ''"""
    system = (system or sys.platform).lower()
    frozen = is_frozen() if frozen is None else bool(frozen)
    if system.startswith("win"):
        return "installer"
    if system.startswith("darwin") or system == "mac":
        return "mac_update" if frozen else "dmg"
    return ""


# 첫 설치·손으로 풀 때 쓰는 명령 — 맥_사용법.txt · README 의 안내와 같은 글자
MAC_FIX_COMMAND = ("xattr -cr /Applications/Shortmaker.app && "
                   "codesign --force --deep --sign - /Applications/Shortmaker.app")
MAC_APP_NAME = "Shortmaker.app"


def app_bundle_path(exe=None):
    """지금 도는 .app 꾸러미 경로 — '…/Shortmaker.app/Contents/MacOS/Shortmaker' 에서 거슬러 올라감

    소스로 돌고 있거나 맥이 아니면 None.
    """
    try:
        p = Path(exe or sys.executable).resolve()
    except Exception:
        return None
    for cand in (p, *p.parents):
        if cand.name.lower().endswith(".app"):
            return cand
    return None


def is_translocated(path):
    """맥이 무작위 경로에 임시로 풀어 둔 앱인가 (~/…/AppTranslocation/…) — 그 자리에는 쓰면 안 됩니다"""
    return "/apptranslocation/" in str(path or "").lower()


def mac_app_dirs(applications=None):
    """앱을 둘 만한 곳 — /Applications 먼저, 쓸 수 없을 때 ~/Applications"""
    first = Path(applications or "/Applications")
    return [first, Path.home() / "Applications"]


def mac_target_app(bundle=None, applications=None):
    """업데이트로 바꿔 넣을 .app 경로

    · 응용 프로그램 폴더에서 도는 앱이면 그 자리에서 바꿉니다(보통 /Applications/Shortmaker.app).
    · .dmg 안(/Volumes/…)에서 바로 열었거나, 맥이 임시로 푼 자리(AppTranslocation)면
      /Applications/Shortmaker.app 에 넣습니다.
    """
    dirs = mac_app_dirs(applications)
    default = dirs[0] / MAC_APP_NAME
    if not bundle:
        return default
    b = Path(bundle)
    if b.suffix.lower() != ".app" or is_translocated(b) or str(b).startswith("/Volumes/"):
        return default
    return b


def mac_update_log_path(base=None):
    """업데이트가 어떻게 됐는지 적는 파일 — 앱을 다시 켜도 남습니다(안 되면 보내 주세요)"""
    try:
        folder = Path(base or sm.BASE)
    except Exception:
        folder = Path.home() / "Documents" / "Shortmaker"
    return folder / "업데이트기록.txt"


def mac_install_script(dmg, target_app=None, pid=None, log=None, wait_seconds=90):
    """맥 자동 업데이트 bash 스크립트 글자 (v1.4.3)

    앱이 이 글자를 파일로 써 두고 /bin/bash 로 띄운 뒤 스스로 끝납니다.
    스크립트는 앱이 끝나기를 기다렸다가 .dmg 를 붙이고(ditto) 새 앱을 넣고 서명을 고친 뒤 다시 켭니다.
    """
    q = shlex.quote
    dmg = str(dmg or "")
    target = str(target_app or mac_target_app())
    log = str(log or mac_update_log_path())
    pid = int(pid or 0)
    return f'''#!/bin/bash
# 쇼츠 메이커 맥 자동 업데이트 (v1.4.3) — 앱이 만든 스크립트입니다.
#   1) 앱이 끝나기를 기다림   2) .dmg 붙임(hdiutil attach -nobrowse -readonly)
#   3) 새 .app 을 ditto 로 바꿔 넣음   4) xattr -cr · codesign --force --deep --sign -
#   5) .dmg 를 떼고(hdiutil detach) 새 앱을 열음(open)
set -u

DMG={q(dmg)}
TARGET={q(target)}
PID={pid}
LOG={q(log)}
WAIT_SECONDS={int(wait_seconds)}

# 도구 경로 (검사할 때는 SHORTSMAKER_* 환경변수로 바꿔 끼울 수 있습니다)
HDIUTIL="${{SHORTSMAKER_HDIUTIL:-/usr/bin/hdiutil}}"
DITTO="${{SHORTSMAKER_DITTO:-/usr/bin/ditto}}"
XATTR="${{SHORTSMAKER_XATTR:-/usr/bin/xattr}}"
CODESIGN="${{SHORTSMAKER_CODESIGN:-/usr/bin/codesign}}"
OPEN="${{SHORTSMAKER_OPEN:-/usr/bin/open}}"
FIND="${{SHORTSMAKER_FIND:-/usr/bin/find}}"
OSASCRIPT="${{SHORTSMAKER_OSASCRIPT:-/usr/bin/osascript}}"

mkdir -p "$(dirname "$LOG")" 2>/dev/null || true
say() {{ printf '%s %s\\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$LOG" 2>/dev/null || true; }}
alert() {{ "$OSASCRIPT" -e "display alert \\"쇼츠 메이커 업데이트\\" message \\"$1\\" as warning" >/dev/null 2>&1 || true; }}
fail() {{ say "✖ $*"; alert "$*"; exit 1; }}

say "업데이트 시작 — $(basename "$DMG") → $TARGET"

# 1) 앱이 끝나기를 기다립니다 (앱은 이 스크립트를 띄우고 스스로 닫힙니다)
if [ "$PID" != "0" ] && [ "$PID" -gt 0 ] 2>/dev/null; then
  i=0
  while kill -0 "$PID" 2>/dev/null; do
    i=$((i+1))
    if [ "$i" -ge "$WAIT_SECONDS" ]; then
      say "앱이 아직 떠 있습니다 — 종료를 요청합니다"
      kill "$PID" 2>/dev/null || true
      sleep 3
      if kill -0 "$PID" 2>/dev/null; then kill -9 "$PID" 2>/dev/null || true; fi
      sleep 1
      break
    fi
    sleep 1
  done
  say "앱이 끝났습니다 ($i초 기다림)"
fi

# 2) 디스크 이미지 붙이기 (창 없이, 읽기 전용)
ATTACH_OUT="$("$HDIUTIL" attach -nobrowse -readonly -noverify "$DMG" 2>>"$LOG")"
MOUNT="$(printf '%s' "$ATTACH_OUT" | grep -o '/Volumes/.*' | head -1)"
if [ -z "$MOUNT" ]; then
  # 마지막 줄은 '장치 · 형식 · 붙인 곳' 세 칸(탭) — 경로에 공백이 있어도 그대로 잡습니다
  MOUNT="$(printf '%s' "$ATTACH_OUT" | tail -1 | cut -f3)"
fi
[ -n "$MOUNT" ] || fail "디스크 이미지를 열지 못했습니다. 받은 파일을 다시 받아 보세요."
say "디스크 이미지: $MOUNT"

SRC="$("$FIND" "$MOUNT" -maxdepth 1 -name '*.app' -print -quit 2>>"$LOG")"
if [ -z "$SRC" ]; then
  "$HDIUTIL" detach "$MOUNT" -force -quiet 2>/dev/null || true
  fail "디스크 이미지 안에서 {MAC_APP_NAME} 을 찾지 못했습니다."
fi
say "새 앱: $SRC"

# 3) 넣을 자리에 쓸 수 있는지 (안 되면 ~/Applications 로)
DIR="$(dirname "$TARGET")"
mkdir -p "$DIR" 2>/dev/null || true
if [ ! -w "$DIR" ]; then
  FALLBACK="$HOME/Applications/{MAC_APP_NAME}"
  mkdir -p "$HOME/Applications" 2>/dev/null || true
  if [ -w "$HOME/Applications" ]; then
    say "'$DIR' 에 쓸 수 없어 '$FALLBACK' 에 넣습니다"
    TARGET="$FALLBACK"
  else
    "$HDIUTIL" detach "$MOUNT" -force -quiet 2>/dev/null || true
    fail "응용 프로그램 폴더에 쓸 권한이 없습니다. 받은 .dmg 를 열어 앱을 직접 끌어다 놓아 주세요."
  fi
fi

# 4) 지금 앱을 잠시 옆으로 치우고 새 앱을 넣습니다 (실패하면 예전 앱을 되돌립니다)
BACKUP="$TARGET.old"
rm -rf "$BACKUP" 2>/dev/null || true
if [ -e "$TARGET" ]; then
  if ! mv "$TARGET" "$BACKUP" 2>>"$LOG"; then
    "$HDIUTIL" detach "$MOUNT" -force -quiet 2>/dev/null || true
    fail "지금 앱을 옮기지 못했습니다 — 응용 프로그램 폴더 권한을 확인해 주세요."
  fi
fi
if ! "$DITTO" "$SRC" "$TARGET" 2>>"$LOG"; then
  rm -rf "$TARGET" 2>/dev/null || true
  if [ -e "$BACKUP" ]; then mv "$BACKUP" "$TARGET" 2>/dev/null || true; fi
  "$HDIUTIL" detach "$MOUNT" -force -quiet 2>/dev/null || true
  fail "새 앱을 복사하지 못했습니다. 예전 앱을 그대로 두었습니다."
fi
say "새 앱 복사 완료 — $TARGET"

# 5) '손상되었기 때문에 열 수 없습니다' — 격리 표시를 지우고 임시 서명을 다시 합니다
"$XATTR" -cr "$TARGET" 2>>"$LOG" || say "xattr -cr 경고"
if "$CODESIGN" --force --deep --sign - "$TARGET" >>"$LOG" 2>&1; then
  say "임시 서명 완료 (codesign --force --deep --sign -)"
else
  say "codesign 경고 — 앱은 열어 봅니다"
fi
if "$CODESIGN" --verify --deep --strict "$TARGET" >>"$LOG" 2>&1; then
  say "서명 확인 통과"
else
  say "서명 확인 경고"
fi

rm -rf "$BACKUP" 2>/dev/null || true
"$HDIUTIL" detach "$MOUNT" -quiet 2>>"$LOG" || "$HDIUTIL" detach "$MOUNT" -force -quiet 2>/dev/null || true
say "디스크 이미지 닫음"

# 6) 새 앱을 켭니다
if [ -d "$TARGET" ]; then
  if "$OPEN" "$TARGET" >>"$LOG" 2>&1; then
    say "✔ 완료 — 새 버전을 열었습니다"
  else
    fail "새 앱을 열지 못했습니다. 응용 프로그램에서 직접 열어 주세요."
  fi
else
  fail "새 앱 폴더가 없습니다 — 업데이트를 마치지 못했습니다."
fi
'''


def start_mac_update(dmg, target_app=None, pid=None, log=None, wait_seconds=90,
                     folder=None, popen=None):
    """맥 자동 업데이트 시작 — 스크립트를 쓰고 백그라운드로 띄웁니다 (앱은 곧 끝남)

    돌려주는 것: {'script', 'target', 'log', 'pid'} — 화면 안내와 검사에 씁니다.
    """
    dmg = Path(dmg)
    if not dmg.is_file():
        raise RuntimeError("내려받은 파일이 없습니다.")
    bundle = app_bundle_path()
    target = Path(target_app or mac_target_app(bundle))
    log = Path(log or mac_update_log_path())
    pid = int(pid if pid is not None else os.getpid())
    script_text = mac_install_script(dmg, target, pid=pid, log=log, wait_seconds=wait_seconds)
    folder = Path(folder or download_dir())
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "mac-update.sh"
    script.write_text(script_text, encoding="utf-8")
    try:
        script.chmod(0o755)
    except OSError:
        pass
    runner = popen or subprocess.Popen
    runner(["/bin/bash", str(script)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
           start_new_session=True, close_fds=True)
    return {"script": script, "target": target, "log": log, "pid": pid}



def system_label(system=None):
    system = (system or sys.platform).lower()
    if system.startswith("win"):
        return "윈도우"
    if system.startswith("darwin") or system == "mac":
        return "맥"
    return platform.system() or "PC"
