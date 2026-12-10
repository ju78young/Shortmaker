# -*- coding: utf-8 -*-
"""배포 폴더 점검 — build_exe.bat 이 빌드 끝에 부릅니다.

  사용:  python build_check.py [폴더]
         (기본: dist\\ShortsMaker)

  확인하는 것
    · ShortsMaker.exe 가 있는지
    · 프로그램이 읽는 설정·안내·라이선스 고지 파일이 exe 옆에 있는지
    · 글꼴·프리셋·배경·작업 폴더가 있는지
    · 후원 QR 그림(후원_QR.png)이 있는지  ← 무료 배포 모드에서 후원 창에 필요
    · 판매자_전용 폴더가 잘못 들어가지 않았는지
    · 아나운서 얼굴 사진(아나운서_얼굴/ — 개인 정보)이 들어갔는지 (v1.5.7)
    · 구글 드라이브 로그인 기록(gdrive_token.json)이 섞였는지 (v2.0.0)
    · 인증키·토큰 파일(유튜브_인증키.json · 유튜브_토큰.json · client_secret*.json 등)이
      섞여 들어가지 않았는지        ← 있으면 '실패'로 보고 빌드를 멈춥니다

  판매자_전용 폴더·얼굴 사진·인증키 파일이 하나라도 있으면 ok=False 이고,
  main() 은 종료 코드 2 를 돌려줍니다(그 zip 을 올리면 안 됩니다).
  파일이 빠진 것만 있으면 종료 코드 1 입니다. build_exe.bat 은 2 일 때 zip 을 만들지 않습니다.
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys
from pathlib import Path

REQUIRED_FILES = [
    "ShortsMaker.exe",
    "license_config.json",
    "THIRD_PARTY_LICENSES.txt",
    "사용법.txt",
    "이용권_계약서.txt",
    "설정.ini",
]
REQUIRED_DIRS = ["글꼴", "프리셋", "배경", "입력", "완성", "처리완료"]
OPTIONAL_FILES = ["후원_QR.png", "아이콘.ico", "아이콘.png", "오픈소스_라이선스"]
FORBIDDEN = ["판매자_전용", "아나운서_얼굴", "끝화면"]

# ---------------------------------------------------------------- 인증 정보
# 구매자에게 나가면 안 되는 파일 이름 (저장소 .gitignore 와 같은 목록).
#   유튜브 업로드를 쓰면 프로그램 폴더에 인증키('유튜브_인증키.json')와
#   로그인 기록('유튜브_토큰.json')이 생깁니다. 그 폴더를 그대로 zip 으로 묶으면
#   남의 구글 계정 인증키가 함께 나가므로, 빌드 끝에 여기서 막습니다.
SECRET_PATTERNS = (
    "유튜브_인증키.json",
    "유튜브_토큰.json",
    "*인증키*.json",          # '유튜브_인증키 (1).json' 처럼 이름이 붙은 사본
    "*토큰*.json",
    "client_secret*.json",    # 구글 클라우드에서 받은 OAuth 인증키 원래 이름
    "client_secrets*.json",
    "youtube_token*.json",
    "gdrive_token*.json",       # v2.0.0 — 구글 드라이브 로그인 기록
    "구글드라이브_토큰*.json",
    "token*.json",
    "credentials*.json",
)

# 파일 이름이 달라도 내용에 이런 열쇠가 값과 함께 들어 있으면 인증 정보로 봅니다.
#   (예: '내_유튜브.json' 처럼 이름을 바꿔 둔 인증키 사본)
SECRET_KEYS = ("refresh_token", "access_token", "client_secret", "private_key", "id_token")
SECRET_SCAN_MAX_BYTES = 1024 * 1024      # 1MB 넘는 json 은 열어 보지 않음
SECRET_SCAN_DEPTH = 5

# 라이브러리·실행 환경 폴더 — 안쪽 파일 이름까지 보면 오탐이 납니다.
#   exe 로 묶으면 _internal\, 설치형(파이썬 내장)은 python\Lib\site-packages\ 안에
#   남의 라이브러리 파일이 잔뜩 들어 있습니다. 그런 곳은 검사에서 빼고,
#   배포 폴더의 루트와 앱이 쓰는 폴더(글꼴·프리셋·배경·작업 폴더 등)만 봅니다.
SKIP_DIRS = {
    "python", "lib", "libs", "dlls", "include", "scripts", "tcl",
    "site-packages", "dist-packages", "_internal", "node_modules",
    ".git", "__pycache__", ".venv", "venv", "env",
}


def _is_secret_name(name: str) -> bool:
    low = name.lower()
    return any(fnmatch.fnmatchcase(low, pat.lower()) for pat in SECRET_PATTERNS)


def _secret_keys_in(path: Path) -> list[str]:
    """json 파일 안에 값이 채워진 인증 열쇠가 있으면 그 이름들을 돌려줍니다."""
    try:
        if path.stat().st_size > SECRET_SCAN_MAX_BYTES:
            return []
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception:
        return []
    hits: list[str] = []

    def walk(node, depth: int):
        if depth > SECRET_SCAN_DEPTH:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(key, str) and key.lower() in SECRET_KEYS \
                        and isinstance(value, str) and value.strip():
                    hits.append(key)
                else:
                    walk(value, depth + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, depth + 1)

    walk(data, 0)
    return sorted(set(hits))


def find_secrets(folder: Path) -> list[str]:
    """배포 폴더(하위 포함)에서 인증키·토큰 파일을 찾습니다.

    돌려주는 값: ['프리셋/../유튜브_인증키.json  — 인증키 이름', ...] 처럼
    배포 폴더 기준 상대 경로와 찾은 이유를 담은 목록.
    """
    found: list[str] = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(root) / name
            try:
                rel = path.relative_to(folder).as_posix()
            except ValueError:                      # 심볼릭 링크 등
                rel = str(path)
            if _is_secret_name(name):
                found.append(f"{rel}  — 인증키·토큰 파일 이름")
                continue
            if name.lower().endswith(".json"):
                keys = _secret_keys_in(path)
                if keys:
                    found.append(f"{rel}  — 내용에 {', '.join(keys)}")
    return found


def check(folder: Path) -> dict:
    out = {"folder": str(folder), "missing": [], "warnings": [], "forbidden": [],
           "forbidden_found": False, "ok": True}
    if not folder.is_dir():
        out["missing"].append(str(folder))
        out["ok"] = False
        return out

    for name in REQUIRED_FILES:
        if not (folder / name).exists():
            out["missing"].append(name)
    for name in REQUIRED_DIRS:
        if not (folder / name).is_dir():
            out["missing"].append(name + "/")
    for name in FORBIDDEN:
        if (folder / name).exists():
            out["forbidden"].append(f"{name}/  — 판매자 전용 폴더")

    # 인증키·토큰 파일 — 하나라도 있으면 배포하면 안 되므로 '실패'로 막습니다.
    for hit in find_secrets(folder):
        out["forbidden"].append(hit)

    # 후원 QR — 무료 배포(후원) 모드인데 그림이 없으면 알려 줌
    try:
        cfg = json.loads((folder / "license_config.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    mode = str(cfg.get("mode") or "").strip().lower()
    sponsor_on = bool((cfg.get("sponsor") or {}).get("enabled", True))
    qr_name = str((cfg.get("sponsor") or {}).get("qr_image") or "후원_QR.png")
    if mode in ("free_sponsor", "free", "sponsor") and sponsor_on and not (folder / qr_name).exists():
        out["warnings"].append(f"후원 QR 그림이 없습니다: {qr_name} "
                               "(후원 창에 QR 대신 안내 문구가 나옵니다)")
    fonts = list((folder / "글꼴").glob("*.ttf")) + list((folder / "글꼴").glob("*.otf")) \
        if (folder / "글꼴").is_dir() else []
    if not fonts:
        out["warnings"].append("글꼴 폴더에 글꼴 파일이 없습니다.")

    out["forbidden_found"] = bool(out["forbidden"])
    out["ok"] = not out["missing"] and not out["forbidden_found"]
    out["font_count"] = len(fonts)
    out["mode"] = mode or "(없음)"
    out["qr"] = (folder / qr_name).exists()
    return out


def main(argv: list[str]) -> int:
    folder = Path(argv[1]) if len(argv) > 1 else Path("dist") / "ShortsMaker"
    r = check(folder)
    print("=" * 62)
    print(f"배포 폴더 점검: {r['folder']}")
    print(f"  배포 모드: {r.get('mode')} · 글꼴 {r.get('font_count')}종 · 후원 QR "
          f"{'있음' if r.get('qr') else '없음'}")
    if r["missing"]:
        print("  ✘ 빠진 것:")
        for name in r["missing"]:
            print(f"     - {name}")
    if r["forbidden"]:
        print("  ✘ 배포하면 안 되는 것이 들어 있습니다 (이 zip 을 올리면 안 됩니다):")
        for what in r["forbidden"]:
            print(f"     - {what}")
        print("     → 인증키·토큰 파일은 프로그램에서 [유튜브 연결]을 쓰면서 생긴 것입니다.")
        print("       빼고 다시 묶어 주세요. (판매자_전용 폴더는 다른 곳으로 옮겨 주세요)")
    if r["warnings"]:
        print("  ! 확인할 것:")
        for w in r["warnings"]:
            print(f"     - {w}")
    if r["ok"]:
        print("  ✔ 필요한 파일이 모두 있고 인증키·토큰 파일도 없습니다. (이 zip 을 그대로 올리면 됩니다)")
    print("=" * 62)
    if r["forbidden_found"]:
        return 2                 # 배포 금지 — build_exe.bat 이 zip 을 만들지 않음
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
