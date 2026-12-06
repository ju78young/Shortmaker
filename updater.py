# -*- coding: utf-8 -*-
"""업데이트 확인·내려받기 — 쇼츠 메이커 v1.3.3

창 위쪽 [🔄 업데이트 확인] 이 이 파일을 씁니다.
  · GitHub `ju78young/Shortmaker` 의 최신 릴리즈(releases/latest)를 봅니다.
  · 지금 버전보다 새 버전이면 설치 파일을 내려받아 실행합니다.
      윈도우 → Shortmaker-Setup-vX.Y.Z.exe (설치 창이 열리고, 새 버전이 덮어씁니다)
      맥     → Shortmaker-X.Y.Z-macOS-arm64.dmg (디스크 이미지가 열립니다)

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
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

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
        want = [a for a in items if a["name"].lower().endswith(".dmg")]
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
    with urllib.request.urlopen(req, timeout=timeout) as r:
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
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def verify_download(path, assets=None, installer_name=None, timeout=10.0):
    """받은 설치 파일이 릴리즈의 확인 기록(manifest)과 같은지 → (맞음, 사유)

    · 기록이 없으면 (True, '확인 기록 없음') — 예전 릴리즈도 그대로 설치할 수 있게
    · 크기·sha256 이 다르면 (False, 사유) — 받은 파일을 지우고 다시 받게 합니다
    """
    path = Path(path)
    name = installer_name or path.name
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
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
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
    """내려받은 설치 파일 열기 — 윈도우는 설치 창, 맥은 디스크 이미지"""
    path = Path(path)
    if not path.exists():
        raise RuntimeError("내려받은 파일이 없습니다.")
    if sys.platform.startswith("win"):
        os.startfile(str(path))          # noqa: SIM115 — 설치 창이 열립니다
        return "installer"
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
        return "dmg"
    raise RuntimeError("이 운영체제에서는 설치 파일을 자동으로 열지 않습니다.")


def system_label(system=None):
    system = (system or sys.platform).lower()
    if system.startswith("win"):
        return "윈도우"
    if system.startswith("darwin") or system == "mac":
        return "맥"
    return platform.system() or "PC"
