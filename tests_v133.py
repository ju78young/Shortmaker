# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.3.3 검사 — 업데이트 설치가 사라지던 문제의 재발 방지

  쓰는 법:  python3 tests_v133.py

  v1.3.2 까지 무슨 일이 있었나
    · 앱이 새 설치 파일을 `설치 폴더\\업데이트\\Shortmaker-Setup-vX.Y.Z.exe` 로 받았습니다.
    · 설치 프로그램(NSIS)은 덮어쓰기 전에 '설치 폴더 아래에서 도는 프로세스'를 모두 닫았습니다.
    · 그래서 설치 프로그램 **자기 자신**이 그 폴더에서 돌고 있어 스스로 끝났고,
      설치가 아예 되지 않은 채 창만 사라졌습니다.

  이번에 바뀐 것 (v1.3.3)
    1) updater.download_dir() — 설치 폴더가 아니라 %TEMP%\\Shortmaker-update 로 받습니다.
    2) build_installer 의 KillRunning / un.KillRunning — python.exe·pythonw.exe·ffmpeg.exe·ffprobe.exe
       만 닫고, 설치 프로그램 자신(SM_SELF_PID)과 그 자식은 건너뜁니다.
    3) 위 두 가지를 빌드 검증(verify)과 이 검사에서 함께 확인합니다.
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import updater                     # noqa: E402
import build_installer as bi       # noqa: E402
import tests_v132 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section


# ================================================================ 1) 내려받는 곳
def test_download_dir():
    section("1) 새 설치 파일은 설치 폴더 밖에 받는다")
    d = updater.download_dir()
    tmp = Path(tempfile.gettempdir()).resolve()
    try:
        inside_tmp = tmp == d.resolve() or tmp in d.resolve().parents
    except Exception:
        inside_tmp = False
    check("임시 폴더(%TEMP%) 아래에 받음", inside_tmp, str(d))
    check("이름이 Shortmaker-update", d.name == "Shortmaker-update", d.name)
    check("예전 설치 폴더\\업데이트 를 쓰지 않음", d.resolve() != (sm.BASE / "업데이트").resolve(),
          str(d))
    check("설치 폴더(BASE) 밖임", updater.download_dir_is_outside_install(d, sm.BASE),
          f"{d} / {sm.BASE}")

    # 설치형처럼 BASE 가 설치 폴더여도 밖이어야 합니다
    fake_install = Path(tempfile.mkdtemp(prefix="sm_install_"))
    check("설치 폴더를 설치형 경로로 바꿔도 밖임",
          updater.download_dir_is_outside_install(d, fake_install), f"{d} / {fake_install}")
    check("설치 폴더 안이면 False 로 잡아냄",
          not updater.download_dir_is_outside_install(fake_install / "업데이트", fake_install),
          str(fake_install))

    src = (HERE / "updater.py").read_text(encoding="utf-8", errors="ignore")
    check("updater.py 소스에 BASE / '업데이트' 가 없음",
          'sm.BASE / "업데이트"' not in src)


# ================================================================ 2) 설치 프로그램이 자기 자신을 닫지 않음
def test_kill_running_script():
    section("2) 설치 프로그램은 자기 자신을 닫지 않는다 (KillRunning)")
    tpl = bi.NSIS_TEMPLATE
    check("설치용 KillRunning 하나", tpl.count("Function KillRunning") == 1,
          str(tpl.count("Function KillRunning")))
    check("제거용 un.KillRunning 하나", tpl.count("Function un.KillRunning") == 1,
          str(tpl.count("Function un.KillRunning")))

    # 두 함수 본문만 떼어 냅니다
    def body(start):
        i = tpl.index(start)
        j = tpl.index("FunctionEnd", i)
        return tpl[i:j]

    for label, start in (("설치", "Function KillRunning"), ("제거", "Function un.KillRunning")):
        b = body(start)
        check(f"{label}: 종료 대상이 python.exe", "python.exe" in b)
        check(f"{label}: 종료 대상이 pythonw.exe", "pythonw.exe" in b)
        check(f"{label}: 종료 대상이 ffmpeg.exe", "ffmpeg.exe" in b)
        check(f"{label}: 종료 대상이 ffprobe.exe", "ffprobe.exe" in b)
        check(f"{label}: 이름 목록으로 거름(-contains)", "-contains" in b)
        check(f"{label}: 자기 PID 를 넘겨 받음(SM_SELF_PID)", "SM_SELF_PID" in b)
        check(f"{label}: 자기 자신은 건너뜀(ProcessId -ne)", "ProcessId -ne $$self" in b)
        check(f"{label}: 자기 자식도 건너뜀(ParentProcessId -ne)", "ParentProcessId -ne $$self" in b)
        check(f"{label}: 설치 폴더 아래만 대상", "ExecutablePath -like" in b)
        check(f"{label}: 예전처럼 폴더 전체를 닫지 않음",
              "Win32_Process | Where-Object { $$_.ExecutablePath" not in b)

    # 실제로 만들어진 스크립트도 같은지 (빌드한 적이 있으면)
    nsi = bi.BUILD / "installer.nsi"
    if nsi.is_file():
        text = nsi.read_text(encoding="utf-8-sig", errors="replace")
        check("만들어진 installer.nsi 에도 이름 목록", "pythonw.exe" in text and "ffmpeg.exe" in text)
        check("만들어진 installer.nsi 에도 자기 PID 건너뛰기", "SM_SELF_PID" in text)


# ================================================================ 3) 빌드 검증이 이 문제를 잡는지
def test_verify_guard():
    section("3) 빌드 검증(verify)이 이 문제를 잡는다")
    src = (HERE / "build_installer.py").read_text(encoding="utf-8", errors="ignore")
    check("verify 가 SM_SELF_PID 를 확인", "SM_SELF_PID" in src)
    check("verify 가 종료 대상 이름을 확인", "ffprobe.exe" in src)
    check("verify 가 설치 폴더 조건을 확인", "ExecutablePath -like" in src)


# ================================================================ 4) 버전·문서
def test_version_and_docs():
    section("4) 버전·문서")
    cur = tuple(int(x) for x in sm.APP_VERSION.split("."))
    check("앱 버전이 1.3.3 이상", cur >= (1, 3, 3), sm.APP_VERSION)
    check("설치형 버전 = 앱 버전", bi.VERSION == sm.APP_VERSION, f"{bi.VERSION}/{sm.APP_VERSION}")
    check("업데이트 확인 버전도 같음", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)
    check("업데이트 확인이 1.3.2 보다 새 버전으로 봄", updater.is_newer(sm.APP_VERSION, "1.3.2"))
    check("버전 튜플이 1.3.3 이상", cur >= (1, 3, 3), str(cur))

    usage = (HERE / "사용법.txt").read_text(encoding="utf-8", errors="ignore")
    check("사용법에 버전 안내", f"v{sm.APP_VERSION}" in usage or "v1.3.3" in usage)
    check("사용법에 업데이트 설치 수정 안내", "임시 폴더" in usage or "%TEMP%" in usage)
    readme = (HERE / "README.md").read_text(encoding="utf-8", errors="ignore")
    check("README 에 현재 버전", f"v{sm.APP_VERSION}" in readme or "v1.3.3" in readme)


def main():
    print("쇼츠 메이커 v1.3.3 검사")
    prev.main()
    print()
    test_download_dir()
    test_kill_running_script()
    test_verify_guard()
    test_version_and_docs()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
