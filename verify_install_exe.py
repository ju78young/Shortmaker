# -*- coding: utf-8 -*-
"""설치 파일(Setup.exe)을 실제로 풀어서 '실행에 필요한 파일이 다 들어갔는지' 검사합니다 — v1.3.1

  쓰는 법
    python3 verify_install_exe.py                      # dist/ 의 가장 새 Setup.exe
    python3 verify_install_exe.py dist/Shortmaker-Setup-v1.3.1.exe
    python3 verify_install_exe.py --keep               # 푼 폴더를 지우지 않고 경로를 보여 줌
    python3 verify_install_exe.py --dir <푼 폴더>     # 이미 푼 폴더만 검사

  왜 만들었나 (v1.3.0 사고)
    v1.3.0 설치형에는 `updater.py` 가 빠져 있었다. `ShortsMaker.pyw` 가 시작하자마자
    `import updater` 를 하는데 파일이 없어 예외가 났고, pythonw.exe 라 콘솔도 없어
    아무 안내 없이 창이 뜨지 않았다. '목록에 적힌 파일이 들어갔나' 만 세는 검사로는
    잡히지 않았다(목록 자체에서 빠졌으니까). 그래서 이 검사는 **설치 파일을 7z 로
    실제로 풀어 놓고**, 프로그램이 `import` 하는 지역 모듈(.py)이 그 폴더 안에
    파일로 있는지 하나씩 확인합니다.

  검사하는 것
    1) 설치 파일을 7z 로 풀기
    2) 프로그램이 import 하는 지역 모듈(.py)이 전부 있는지 — 그 모듈이 또 import 하는 것까지 따라감
    3) 시작할 때(파일 맨 위에서) import 하는 모듈이 설치 폴더 안에서 찾아지는지
       (내장 파이썬 표준 라이브러리 · site-packages · 프로그램 .py)
    4) 푼 프로그램 .py 파일이 전부 문법 오류 없이 읽히는지 (py_compile)
    5) 창이 뜨는 데 필요한 것(내장 파이썬·tkinter·Pillow)이 있는지
"""
from __future__ import annotations

import argparse
import ast
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# 출력 인코딩 — 윈도우 러너(cp1252)에서는 한글·기호를 찍다 죽습니다.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
ENTRY = "ShortsMaker.pyw"
STDLIB = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else set()

# 창이 뜨는 데 반드시 있어야 하는 것 (없으면 조용히 죽거나 화면이 안 그려짐)
REQUIRED = [
    "ShortsMaker.pyw",
    "python/pythonw.exe", "python/python.exe", "python/python312.dll",
    "python/DLLs/_tkinter.pyd", "python/DLLs/tcl86t.dll", "python/DLLs/tk86t.dll",
    "python/tcl/tcl8.6/init.tcl", "python/tcl/tk8.6/tk.tcl",
    "python/Lib/tkinter/__init__.py",
    "python/Lib/site-packages/PIL/__init__.py",
    "설정.ini", "아이콘.ico",
]

# 첫 실행 준비 창에서 내려받는 것들 — 파일 맨 위에서 import 하면 안 되지만, 참고로 적어 둡니다
FIRST_RUN_MODULES = {"faster_whisper", "ctranslate2", "numpy", "torch", "rembg", "diffusers",
                     "mlx_whisper", "yt_dlp", "google", "googleapiclient", "google_auth_oauthlib"}


def find_7z() -> str | None:
    root = Path("/workspace/.nsis/root/usr/lib/7zip")
    for p in (root / "7z", root / "7za", root / "7zr"):
        if p.exists():
            return str(p)
    return shutil.which("7z") or shutil.which("7za")


def extract(exe: Path, out: Path) -> None:
    sz = find_7z()
    if not sz:
        raise SystemExit("7z 를 찾지 못했습니다 — 설치 파일을 풀어 검사할 수 없습니다")
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    lib = Path("/workspace/.nsis/root/usr/lib/7zip")
    if lib.is_dir():
        env["LD_LIBRARY_PATH"] = str(lib)
    r = subprocess.run([sz, "x", "-y", f"-o{out}", str(exe)], env=env,
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"설치 파일을 풀지 못했습니다 (7z {r.returncode}): {r.stderr[-500:]}")


def app_sources(where: Path) -> list[Path]:
    """프로그램 파일(.py/.pyw)만 — 내장 파이썬(python/)·빌드 폴더는 뺀니다"""
    out = []
    for p in where.glob("*.py*"):
        if p.is_file() and p.suffix.lower() in (".py", ".pyw"):
            out.append(p)
    return sorted(out)


def local_module_names() -> set[str]:
    """지역 모듈 이름 = 이 프로그램(소스 폴더)에 .py 파일로 있는 이름"""
    return {p.stem for p in app_sources(HERE)}


def imports_of(source: Path | str) -> list[tuple[str, bool]]:
    """(모듈 이름, 파일 맨 위에서 import 했나) 목록 — 함수 안 import 까지 모두 봅니다."""
    text = source if isinstance(source, str) else source.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    found: dict[str, bool] = {}

    def add(names, top):
        for n in names:
            if n:
                found[n] = found.get(n, False) or top

    for node in tree.body:                       # 파일 맨 위 (= 시작할 때 실행됨)
        if isinstance(node, ast.Import):
            add([a.name.split(".")[0] for a in node.names], True)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            add([node.module.split(".")[0]], True)
    for node in ast.walk(tree):                  # 함수·클래스 안 (필요할 때만)
        if isinstance(node, ast.Import):
            add([a.name.split(".")[0] for a in node.names], False)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            add([node.module.split(".")[0]], False)
    # importlib.import_module("x") · __import__("x") 처럼 글자로 부르는 것도 의존으로 봅니다
    #   (v1.3.1 — updater 를 누를 때만 부르도록 바꿨으니, 글자로 찾지 못하면 검사에서 빠집니다)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        fn = node.func
        name = getattr(fn, "attr", None) or getattr(fn, "id", None)
        if name not in ("import_module", "__import__"):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value:
            add([arg.value.split(".")[0]], False)
    return sorted(found.items())


def module_closure(folder: Path, entry: str = ENTRY,
                   local_names: set[str] | None = None) -> tuple[list[str], list[str], list[str]]:
    """entry 가 (간접적으로) 쓰는 지역 모듈을 모읍니다.

    돌려주는 것: (쓴 모듈, 설치 폴더에 없는 모듈, 시작할 때 import 하는 지역 모듈)
    지역 모듈 = local_names(프로그램 소스에 .py 로 있는 이름) 에 속한 것.
    """
    if local_names is None:
        local_names = local_module_names()
    used: list[str] = []
    missing: list[str] = []
    startup: list[str] = []
    queue = [entry[:-4] if entry.endswith(".pyw") else entry]
    while queue:
        name = queue.pop(0)
        if name in used:
            continue
        path = folder / f"{name}.pyw"
        if not path.is_file():
            path = folder / f"{name}.py"
        if not path.is_file():
            if name != entry[:-4] and name not in missing:
                missing.append(name)
            continue
        used.append(name)
        for mod, top in imports_of(path):
            if mod not in local_names:
                continue
            if top and mod not in startup:
                startup.append(mod)
            if mod not in used:
                queue.append(mod)
    return used, missing, startup


def resolvable(folder: Path, mod: str) -> bool:
    """설치 폴더 안에서 그 모듈을 찾을 수 있나 (프로그램 .py · 내장 파이썬 표준 라이브러리 · site-packages)"""
    if mod in STDLIB:
        return True
    for base in (folder, folder / "python" / "Lib", folder / "python" / "Lib" / "site-packages",
                 folder / "python" / "DLLs"):
        if (base / f"{mod}.py").is_file() or (base / mod).is_dir():
            return True
    return False


def check_folder(folder: Path, *, entry: str = ENTRY,
                 local_names: set[str] | None = None, verbose: bool = True) -> list[str]:
    """푼 설치 폴더를 검사해 문제 목록을 돌려줍니다 (빈 목록 = 통과)"""
    problems: list[str] = []
    say = print if verbose else (lambda *a, **k: None)

    say(f"■ 검사: {folder}")
    for rel in REQUIRED:                        # 1) 반드시 있어야 하는 것
        if not (folder / rel).is_file():
            problems.append(f"빠짐: {rel}")
    if not (folder / entry).is_file():
        return problems

    if local_names is None:
        local_names = local_module_names()
    used, missing, startup = module_closure(folder, entry=entry, local_names=local_names)   # 2)
    say(f"  {ENTRY} 가 쓰는 지역 모듈 {len(used)}개: {', '.join(used)}")
    for m in missing:
        if f"import 하는 모듈 파일이 없음: {m}.py" not in problems:
            problems.append(f"import 하는 모듈 파일이 없음: {m}.py")
    if used and not missing:
        say(f"  ✔ 지역 모듈 {len(used)}개 모두 설치 폴더에 있음")

    for mod in startup:                         # 3) 시작할 때 import 하는 것
        if not resolvable(folder, mod):
            problems.append(f"시작할 때 import 하는 '{mod}' 를 설치 폴더에서 찾지 못함")
    if startup:
        say(f"  ✔ 시작할 때 쓰는 모듈 {len(startup)}개 모두 설치 폴더 안에 있음")

    bad = []                                    # 4) 문법 오류
    for p in app_sources(folder):
        cfile = Path(tempfile.gettempdir()) / (p.stem + "_check.pyc")
        try:
            py_compile.compile(str(p), cfile=str(cfile), doraise=True)
        except Exception as e:
            bad.append(f"{p.relative_to(folder)}: {e}")
        finally:
            cfile.unlink(missing_ok=True)
    for b in bad:
        problems.append(f"문법 오류: {b}")
    if not bad:
        say(f"  ✔ 프로그램 .py {len(app_sources(folder))}개 문법 오류 없음")

    for rel in ("python/pythonw.exe", "python/DLLs/_tkinter.pyd",   # 5) 화면
                "python/tcl/tk8.6/tk.tcl", "python/Lib/site-packages/PIL/__init__.py"):
        if not (folder / rel).is_file():
            problems.append(f"빠짐(화면): {rel}")
    return problems


def check_exe(exe: Path, *, keep: bool = False) -> list[str]:
    """설치 파일을 풀어 검사합니다 (끝나면 푼 폴더를 지웁니다 — keep 이면 남김)"""
    if not exe.is_file():
        return [f"설치 파일이 없습니다: {exe}"]
    if not find_7z():
        return []            # 7z 가 없는 PC(윈도우 러너)에서는 풀어 볼 수 없습니다
    tmp = Path(tempfile.mkdtemp(prefix="sm_verify_"))
    try:
        extract(exe, tmp)
        return check_folder(tmp)
    finally:
        if keep:
            print(f"  (푼 폴더: {tmp})")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="설치 파일을 풀어 실행에 필요한 파일이 다 있는지 검사")
    ap.add_argument("exe", nargs="?", help="검사할 Setup.exe (기본: dist/ 의 가장 새 것)")
    ap.add_argument("--dir", help="이미 풀어 둔 폴더를 검사")
    ap.add_argument("--keep", action="store_true", help="푼 폴더를 지우지 않음")
    a = ap.parse_args(argv)

    if a.dir:
        problems = check_folder(Path(a.dir))
    else:
        exe = Path(a.exe) if a.exe else None
        if exe is None:
            cands = sorted((HERE / "dist").glob("Shortmaker-Setup-v*.exe"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            if not cands:
                print("검사할 설치 파일이 없습니다 (dist/Shortmaker-Setup-v*.exe)")
                return 1
            exe = cands[0]
        problems = check_exe(exe, keep=a.keep)

    if problems:
        print("  ✖ 문제:")
        for p in problems:
            print("    -", p)
        return 1
    print("  ✔ 설치 파일 안에 실행에 필요한 파일이 모두 있음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
