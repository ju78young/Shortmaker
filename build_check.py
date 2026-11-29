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
"""

from __future__ import annotations

import json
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
FORBIDDEN = ["판매자_전용"]


def check(folder: Path) -> dict:
    out = {"folder": str(folder), "missing": [], "warnings": [], "ok": True}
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
            out["warnings"].append(f"{name} 폴더가 배포 폴더에 들어 있습니다 — 구매자에게 주면 안 됩니다.")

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

    out["ok"] = not out["missing"]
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
    if r["warnings"]:
        print("  ! 확인할 것:")
        for w in r["warnings"]:
            print(f"     - {w}")
    if r["ok"]:
        print("  ✔ 필요한 파일이 모두 있습니다. (이 zip 을 그대로 올리면 됩니다)")
    print("=" * 62)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
