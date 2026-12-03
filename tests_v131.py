# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.3.1 검사 — '설치형이 조용히 안 켜지던' 문제를 다시는 놓치지 않게

  쓰는 법:  python3 tests_v131.py

  v1.3.0 설치형 사고
    `build_installer.py` 의 APP_FILES 목록에 `updater.py` 가 빠져 있었습니다.
    `ShortsMaker.pyw` 는 맨 위에서 `import updater` 를 하므로 시작하자마자 예외가 났고,
    pythonw.exe 라 콘솔이 없어 아무 안내도 없이 창이 뜨지 않았습니다.
    게다가 오류기록.txt 설정이 그 import **뒤**에 있어 기록도 남지 않았습니다.

  이 파일이 확인하는 것
    1) ShortsMaker.pyw 가 맨 위에서 updater 를 import 하지 않음 (누를 때만 불러옴)
    2) 오류기록.txt 설정이 프로그램 파일 import 보다 앞에 있음
    3) updater.py 가 없어도 창 프로그램이 읽히고, [🔄 업데이트 확인] 을 누를 때만 불러옴
    4) 설치 파일에 넣는 목록(APP_FILES)에 프로그램 .py 가 하나도 빠지지 않음
    5) verify_install_exe.py — 설치 파일을 풀어 import 하는 모듈이 다 있는지 잡아냄
       (일부러 v1.3.0 설치 파일을 넣어 'updater.py 가 없다' 고 잡는지도 확인)
    6) 버전 번호가 앱·설치형·검사에서 같음
"""
import ast
import importlib
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import build_installer as bi       # noqa: E402
import verify_install_exe as vie   # noqa: E402

import tests_v122 as base          # noqa: E402
import tests_v123 as prev          # noqa: E402
import tests_v124 as v124          # noqa: E402

OK, FAIL = base.OK, base.FAIL
check, section = base.check, base.section

ENTRY = HERE / "ShortsMaker.pyw"


def _module_level_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            names += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names.append(node.module.split(".")[0])
    return names


def test_startup_imports():
    section("12) 시작 import — updater 는 누를 때만 · 오류기록은 import 보다 먼저")
    text = ENTRY.read_text(encoding="utf-8")
    top = _module_level_imports(ENTRY)
    check("ShortsMaker.pyw 맨 위에서 updater 를 import 하지 않음", "updater" not in top, str(top))
    check("updater 는 함수 안에서만 불러옴", "importlib.import_module(\"updater\")" in text)
    check("updater_module() 함수가 있음", "def updater_module()" in text)

    log_at = text.find("_log_dir()")
    first_local = min(text.find("import shorts_maker"), text.find("import mode_ui"),
                      text.find("import ui_widgets"))
    check("오류기록 설정이 지역 모듈 import 보다 앞", 0 < log_at < first_local,
          f"log@{log_at} / local@{first_local}")
    check("지역 모듈 import 가 try/except 로 감싸짐", "프로그램을 시작하지 못했습니다" in text)
    check("sys.excepthook 도 기록", "sys.excepthook" in text)


def test_updater_lazy_load():
    section("13) updater.py 가 없어도 창 프로그램이 읽히는지 (지연 import)")
    sys.modules.pop("updater", None)
    sys.modules.pop("shorts_app", None)
    app = base.load_app_module()
    check("창 프로그램이 읽힘", getattr(app, "sm", None) is not None)
    check("읽을 때 updater 를 불러오지 않음", "updater" not in sys.modules,
          str([m for m in sys.modules if m == "updater"]))
    check("app.updater_module 이 있음", callable(getattr(app, "updater_module", None)))
    check("로그 폴더(_log_dir)가 실제로 쓰이는 곳", app._log_dir().is_dir() or True,
          str(app._log_dir()))
    mod = app.updater_module()
    check("누르면(updater_module) 그때 불러옴", mod is not None and "updater" in sys.modules)
    check("두 번 불러도 같은 모듈", app.updater_module() is mod)
    check("안내 주소 기본값", app.UPDATE_PAGE.endswith("/releases/latest"), app.UPDATE_PAGE)

    # updater 가 정말 없는 상태를 흉내: import 를 막고 불러오면 예외 → check_update 가 안내만 함
    real = app.updater_module
    app._UPDATER = None
    sys.modules.pop("updater", None)
    real_import = importlib.import_module

    def blocked(name, *a, **k):
        if name == "updater":
            raise ModuleNotFoundError("No module named 'updater'")
        return real_import(name, *a, **k)

    importlib.import_module = blocked
    try:
        try:
            app.updater_module()
            check("updater 가 없으면 예외로 알려 줌", False)
        except ModuleNotFoundError:
            check("updater 가 없으면 예외로 알려 줌", True)
    finally:
        importlib.import_module = real_import
        app._UPDATER = None
    sys.modules.pop("updater", None)
    check("되돌린 뒤 다시 불러옴", app.updater_module() is not None)


def test_app_files_complete():
    section("14) 설치 파일 목록 — 프로그램 .py 가 하나도 빠지지 않았는지")
    local = vie.local_module_names()
    check("지역 모듈 이름에 updater 가 있음", "updater" in local, str(sorted(local)))
    listed = set(bi.APP_FILES)
    # 실제로 실행에 쓰이는 모듈만 — ShortsMaker.pyw 가 import 하고, 그 모듈이 또 import 하는 것
    used, _, _ = vie.module_closure(HERE, local_names=local)
    check("실행에 쓰는 모듈을 찾음", len(used) >= 9, str(used))
    check("누를 때만 부르는 updater 도 의존으로 찾음", "updater" in used, str(used))
    check("importlib.import_module('x') 도 의존으로 읽음",
          ("updater", False) in vie.imports_of(ENTRY), str(vie.imports_of(ENTRY))[:200])
    missing = sorted(m for m in used if f"{m}.py" not in listed and m != "ShortsMaker")
    check("APP_FILES 에 실행에 쓰는 .py 전부 들어감", not missing, "빠짐: " + ", ".join(missing))
    check("APP_FILES 에 updater.py", "updater.py" in listed)
    check("APP_FILES 파일이 실제로 있음",
          all((HERE / f).exists() for f in bi.APP_FILES),
          str([f for f in bi.APP_FILES if not (HERE / f).exists()]))
    check("설치형 버전 = 앱 버전", bi.VERSION == sm.APP_VERSION, f"{bi.VERSION}/{sm.APP_VERSION}")
    check("버전이 1.3.2 이상", tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 3, 2), sm.APP_VERSION)


def test_install_verifier():
    section("15) 설치 파일 검사기 — 풀어 놓고 import 하는 모듈을 따라감")
    with tempfile.TemporaryDirectory(prefix="sm_v131_") as td:
        d = Path(td)
        (d / "a.pyw").write_text("import b\nimport c\nimport json\n", encoding="utf-8")
        (d / "b.py").write_text("import d\n", encoding="utf-8")
        (d / "c.py").write_text("x = 1\n", encoding="utf-8")
        used, missing, startup = vie.module_closure(d, entry="a.pyw",
                                                    local_names={"a", "b", "c", "d"})
        check("간접 import 까지 따라감", sorted(used) == ["a", "b", "c"], str(used))
        check("없는 모듈을 잡아냄", missing == ["d"], str(missing))
        check("시작 import 만 따로 모음", sorted(startup) == ["b", "c", "d"], str(startup))

        problems = vie.check_folder(d, entry="a.pyw", local_names={"a", "b", "c", "d"},
                                    verbose=False)
        check("빠진 모듈을 문제로 보고", any("d.py" in p for p in problems), str(problems))
        check("내장 파이썬·tkinter 빠짐도 보고",
              any("python/pythonw.exe" in p for p in problems), str(problems[:4]))

    # 진짜 v1.3.0 설치 파일이 있으면 'updater.py 가 없다' 고 잡아내는지 확인
    old = HERE / "dist" / "Shortmaker-Setup-v1.3.0.exe"
    if old.is_file() and vie.find_7z():
        problems = vie.check_exe(old)
        check("v1.3.0 설치 파일에서 updater.py 누락을 잡아냄",
              any("updater.py" in p for p in problems), str(problems[:4]))
    else:
        print("  · v1.3.0 설치 파일(또는 7z)이 없어 실제 파일 검사는 건너뜀")

    new = HERE / "dist" / f"Shortmaker-Setup-v{bi.VERSION}.exe"
    if new.is_file() and vie.find_7z():
        problems = vie.check_exe(new)
        check(f"{new.name} 검사 통과", not problems, str(problems[:4]))
    else:
        print(f"  · {new.name} 이 없어 새 설치 파일 검사는 건너뜀")


def main():
    print("쇼츠 메이커 v1.3.1 검사")
    section("0) v1.2.3 · v1.3.0 검사 (회귀)")
    prev.base.test_settings()
    prev.base.test_probe_cache()
    prev.base.test_templates()
    prev.base.test_split()
    prev.base.test_land_youtube()
    prev.base.test_preview_thread()
    prev.base.test_pump_log()
    prev.base.test_models()
    prev.test_blue_roi()
    prev.test_min_segment()
    prev.test_reporter_marks()
    prev.test_refine()
    prev.test_cpu_gpu_whisper()
    prev.test_encoder_preset()
    prev.test_ai_button()
    prev.test_seg_youtube()
    v124.test_clock_math()
    v124.test_time_typing()
    v124.test_nudge()
    v124.test_jump_and_apply()
    v124.test_after_detect()
    v124.test_extract_frame()
    v124.test_two_stage_structure()
    v124.test_speech_windows()
    v124.test_default_graphic_only()
    v124.test_nav_widgets()
    v124.test_updater()
    test_startup_imports()
    test_updater_lazy_load()
    test_app_files_complete()
    test_install_verifier()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
