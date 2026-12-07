# -*- coding: utf-8 -*-
"""build_check.py 검사 — 배포 폴더 인증키·토큰 차단

  쓰는 법:  python3 tests_build_check.py
           (화면(Tkinter)이 필요 없는 검사라 Xvfb 없이 그대로 돕니다)

  확인하는 것
    1) 정상 배포 폴더 — 통과(ok=True), forbidden 비어 있음
    2) 유튜브_인증키.json · 유튜브_토큰.json 이 루트에 있으면 실패
    3) client_secret_*.json · youtube_token*.json · credentials*.json 이 있으면 실패
    4) 하위 폴더(프리셋·배경)에 숨어 있어도 실패
    5) _internal\\ · python\\Lib\\site-packages\\ 같은 라이브러리 안은 오탐하지 않음
    6) license_config.json · 프리셋 json 같은 정상 파일은 오탐하지 않음
    7) 이름을 바꾼 인증키라도 내용에 client_secret·refresh_token 이 있으면 실패
    8) 판매자_전용 폴더가 있으면 실패(경고가 아니라 실패)
    9) main() 종료 코드 — 정상 0 / 파일 빠짐 1 / 인증키 들어 있으면 2(배포 금지)
   10) 실제 설치형 payload(build/installer/payload)가 있으면 인증 정보가 없는지
"""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_check as bc          # noqa: E402

OK, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        OK.append(name)
        print("  OK  " + name)
    else:
        FAIL.append((name, detail))
        print("  NG  " + name + (f"   [{detail}]" if detail else ""))


def section(title):
    print()
    print("■ " + title)


def make_dist(root: Path) -> Path:
    """정상 배포 폴더 한 벌 — exe 옆에 있어야 하는 파일·폴더·글꼴·QR"""
    root.mkdir(parents=True, exist_ok=True)
    for name in bc.REQUIRED_FILES:
        (root / name).write_text("", encoding="utf-8")
    for name in bc.REQUIRED_DIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "글꼴" / "무료글꼴.ttf").write_bytes(b"\x00")
    (root / "후원_QR.png").write_bytes(b"\x89PNG\r\n")
    (root / "license_config.json").write_text(json.dumps({
        "app": "shorts-maker", "mode": "free_sponsor", "offline_secret": "",
        "sponsor": {"enabled": True, "qr_image": "후원_QR.png"},
    }, ensure_ascii=False), encoding="utf-8")
    (root / "프리셋" / "기본_블랙박스.json").write_text(json.dumps({
        "이름": "기본_블랙박스", "설정": {"제목": True, "자막": True},
    }, ensure_ascii=False), encoding="utf-8")
    return root


CLIENT_SECRET = {
    "installed": {
        "client_id": "1234567890-abc.apps.googleusercontent.com",
        "client_secret": "GOCSPX-테스트비밀값",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
}
TOKEN = {"token": "ya29.테스트", "refresh_token": "1//0g테스트리프레시",
         "client_id": "x", "client_secret": "y", "scopes": ["https://www.googleapis.com/auth/youtube.upload"]}


def run(check=check, section=section) -> int:
    # ------------------------------------------------------------ 1) 정상
    section("1) 정상 배포 폴더 — 통과")
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        r = bc.check(dist)
        check("정상 폴더 ok=True", r["ok"] is True, r)
        check("빠진 것 없음", r["missing"] == [], r["missing"])
        check("forbidden 비어 있음", r["forbidden"] == [], r["forbidden"])
        check("forbidden_found=False", r["forbidden_found"] is False)
        check("글꼴 1종으로 셈", r["font_count"] == 1, r.get("font_count"))
        check("license_config.json 을 인증키로 오해하지 않음",
              not any("license_config" in x for x in r["forbidden"]), r["forbidden"])
        check("프리셋 json 을 인증키로 오해하지 않음",
              not any("프리셋" in x for x in r["forbidden"]), r["forbidden"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = bc.main(["build_check.py", str(dist)])
        check("main() 정상 폴더 종료 코드 0", rc == 0, rc)
        check("정상 안내 문구", "필요한 파일이 모두 있고" in out.getvalue(), out.getvalue()[-200:])

    # ------------------------------------------------------------ 2) 이름으로 차단
    section("2) 인증키·토큰 파일 이름이면 차단")
    cases = [
        ("유튜브_인증키.json", "루트", "유튜브_인증키.json"),
        ("유튜브_토큰.json", "루트", "유튜브_토큰.json"),
        ("client_secret_1234-abcd.apps.googleusercontent.com.json", "루트", "client_secret"),
        ("client_secrets.json", "루트", "client_secrets.json"),
        ("youtube_token.json", "루트", "youtube_token"),
        ("token_2026.json", "루트", "token_2026"),
        ("credentials.json", "루트", "credentials.json"),
        ("유튜브_인증키 (1).json", "루트", "사본 이름"),
    ]
    for name, where, label in cases:
        with tempfile.TemporaryDirectory() as td:
            dist = make_dist(Path(td) / "ShortsMaker")
            (dist / name).write_text(json.dumps(CLIENT_SECRET, ensure_ascii=False), encoding="utf-8")
            r = bc.check(dist)
            check(f"{label} 있으면 실패", r["ok"] is False and r["forbidden_found"] is True,
                  (r["ok"], r["forbidden"]))
            check(f"{label} 경로를 알려 줌", any(name in x for x in r["forbidden"]), r["forbidden"])

    # ------------------------------------------------------------ 3) 하위 폴더
    section("3) 하위 폴더에 숨어 있어도 실패")
    for sub in ("프리셋", "배경", "글꼴"):
        with tempfile.TemporaryDirectory() as td:
            dist = make_dist(Path(td) / "ShortsMaker")
            (dist / sub / "유튜브_인증키.json").write_text("{}", encoding="utf-8")
            r = bc.check(dist)
            check(f"{sub}/ 안에 인증키 → 실패", r["ok"] is False, (r["ok"], r["forbidden"]))
            check(f"{sub}/ 경로 표시", any(sub in x for x in r["forbidden"]), r["forbidden"])

    # ------------------------------------------------------------ 4) 라이브러리 오탐
    section("4) 라이브러리 안은 오탐하지 않음")
    lib_cases = [
        ("_internal", "token_cache.json"),
        ("_internal/site-packages/google_auth", "credentials.json"),
        ("python/Lib/site-packages/yt_dlp", "youtube_token_example.json"),
        ("python/Lib/json", "client_secret_samples.json"),
    ]
    for sub, name in lib_cases:
        with tempfile.TemporaryDirectory() as td:
            dist = make_dist(Path(td) / "ShortsMaker")
            p = dist / sub
            p.mkdir(parents=True, exist_ok=True)
            (p / name).write_text(json.dumps(CLIENT_SECRET), encoding="utf-8")
            r = bc.check(dist)
            check(f"{sub}/{name} 는 통과", r["ok"] is True and r["forbidden"] == [], r["forbidden"])

    # ------------------------------------------------------------ 5) 내용으로 차단
    section("5) 이름을 바꿔도 내용에 인증 정보가 있으면 실패")
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "내_유튜브.json").write_text(json.dumps(CLIENT_SECRET, ensure_ascii=False),
                                             encoding="utf-8")
        r = bc.check(dist)
        check("이름을 바꾼 인증키(client_secret) → 실패", r["ok"] is False, r["forbidden"])
        check("어느 파일인지 알려 줌", any("내_유튜브.json" in x for x in r["forbidden"]), r["forbidden"])
        check("이유(client_secret)를 알려 줌",
              any("client_secret" in x for x in r["forbidden"]), r["forbidden"])
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "프리셋" / "백업.json").write_text(json.dumps(TOKEN, ensure_ascii=False),
                                                  encoding="utf-8")
        r = bc.check(dist)
        check("하위 폴더의 refresh_token json → 실패", r["ok"] is False, r["forbidden"])
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "설정_백업.json").write_text(json.dumps({
            "refresh_token": "", "client_secret": "   ", "access_token": None,
        }), encoding="utf-8")
        r = bc.check(dist)
        check("빈 값만 있으면 통과", r["ok"] is True, r["forbidden"])

    # ------------------------------------------------------------ 6) 판매자_전용
    section("6) 판매자_전용 폴더는 실패")
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "판매자_전용").mkdir()
        (dist / "판매자_전용" / "메모.txt").write_text("x", encoding="utf-8")
        r = bc.check(dist)
        check("판매자_전용 있으면 ok=False", r["ok"] is False, (r["ok"], r["forbidden"]))
        check("forbidden_found=True", r["forbidden_found"] is True)
        check("이유 표시", any("판매자_전용" in x for x in r["forbidden"]), r["forbidden"])

    # ------------------------------------------------------------ 7) 종료 코드
    section("7) main() 종료 코드 — 배포 금지 2 / 파일 빠짐 1")
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "유튜브_인증키.json").write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = bc.main(["build_check.py", str(dist)])
        text = out.getvalue()
        check("인증키 있으면 종료 코드 2", rc == 2, rc)
        check("'올리면 안 됩니다' 안내", "올리면 안 됩니다" in text, text[-300:])
        check("인증키 이름 표시", "유튜브_인증키.json" in text, text[-300:])
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "판매자_전용").mkdir()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = bc.main(["build_check.py", str(dist)])
        check("판매자_전용 있으면 종료 코드 2", rc == 2, rc)
    with tempfile.TemporaryDirectory() as td:
        dist = make_dist(Path(td) / "ShortsMaker")
        (dist / "사용법.txt").unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = bc.main(["build_check.py", str(dist)])
        check("파일만 빠지면 종료 코드 1", rc == 1, rc)
    with tempfile.TemporaryDirectory() as td:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = bc.main(["build_check.py", str(Path(td) / "없는폴더")])
        check("폴더가 없으면 종료 코드 1", rc == 1, rc)

    # ------------------------------------------------------------ 8) 빌드 스크립트
    section("8) 빌드 스크립트가 이 검사를 실제로 막는지")
    src_bat = (HERE / "build_exe.bat").read_text(encoding="utf-8", errors="replace")
    check("build_exe.bat — errorlevel 2 이면 멈춤", "if errorlevel 2" in src_bat
          and "exit /b 2" in src_bat, "")
    check("build_exe.bat — 멈출 때 zip 을 만들지 않음",
          src_bat.index("if errorlevel 2") < src_bat.index("tar -a -c"), "")
    src_bi = (HERE / "build_installer.py").read_text(encoding="utf-8")
    check("build_installer — 묶음 폴더도 find_secrets 로 검사", "find_secrets(PAYLOAD)" in src_bi, "")

    # ------------------------------------------------------------ 9) 실제 payload
    section("9) 실제 설치형 payload 점검(있으면)")
    payload = HERE / "build" / "installer" / "payload"
    if payload.is_dir():
        hits = bc.find_secrets(payload)
        check("payload 에 인증키·토큰 없음", hits == [], hits[:5])
        check("payload 의 python/Lib 를 오탐하지 않음",
              not any(x.startswith("python/") for x in hits), hits[:5])
    else:
        print("  --  build/installer/payload 가 없어 건너뜀")

    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


def main() -> int:
    print("build_check.py 검사 — 배포 폴더 인증키·토큰 차단")
    return run()


if __name__ == "__main__":
    sys.exit(main())
