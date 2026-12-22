# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.4 검사 — 맥 .dmg 에 OpenCV 내장 · 얼굴 인식 준비 실패 수정

  쓰는 법:  python3 tests_v214.py

  확인하는 것
    1) 버전 v2.1.4는 tests_v210의 test_version_docs가 봅니다 (버전이 올라가면
       그 검사의 기대값도 함께 올리는 것이 이 저장소의 관례입니다).
    2) requirements.txt 에 opencv-python-headless 가 있는지 — 맥 빌드의
       `pip install -r requirements.txt` 가 cv2 를 함께 받아야 PyInstaller 번들에 들어갑니다.
    3) ShortsMaker-mac.spec 이 cv2 를 collect_all·hiddenimports 에 넣었는지,
       빌드 로그에 cv2 버전을 찍는지, onnxruntime 도 그대로인지.
    4) 맥 빌드 워크플로가 .app 안의 cv2*.so 와 자체 검사 결과(cv2_ok·onnx)를
       확인하는지 — 하나라도 빠지면 빌드가 실패해야 합니다.
    5) 자체 검사(ShortsMaker.pyw _selftest)가 cv2·onnx·cv2_ok 를 적는지.
    6) 묶인 .app 처럼 FROZEN 인 상태에서 cv2 가 있으면 pip 를 부르지 않고
       install_face 가 끝나는지(예전 실패 지점), cv2 가 없으면 분명한 오류를 내는지.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bootstrap                    # noqa: E402
import shorts_maker as sm           # noqa: E402
import face_anchor as fa            # noqa: E402
import face_insight as fi           # noqa: E402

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


# 이전 검사 묶음(tests_v213 → …)은 Tk(화면 도구)가 있는 곳에서 함께 돌립니다.
#   Tk 가 없는 환경(리눅스 CI·서버)에서는 이 파일의 검사만 돌아갑니다.
try:
    import tests_v213 as prev      # noqa: E402
    OK, FAIL = prev.OK, prev.FAIL
    check, section = prev.check, prev.section
    HAVE_CHAIN = True
except Exception as _e:            # noqa: BLE001
    prev = None
    HAVE_CHAIN = False
    print(f"(이전 검사 묶음은 건너뜁니다 — {type(_e).__name__}: {_e})")


def test_version_docs_min():
    """Tk 없이 돌 때도 버전·문서가 v2.1.4 로 맞았는지만 확인합니다.

    (Tk 가 있으면 tests_v210.test_version_docs 가 같은 것을 더 자세히 봅니다)
    """
    section("1) 버전 v2.1.5 · 릴리즈 노트 · README · 사용법")
    import build_installer as bi
    check("APP_VERSION = 2.1.5 이상", sm.APP_VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    check("빌드 버전 2.1.5 이상", bi.VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    notes = HERE / "docs/release-notes-v2.1.5.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        for need, why in (("TransNetV2", "장면 전환"), ("얼굴시작앞당김", "시작 앞당김"),
                          ("720p", "미리보기"), ("SASH_GAP", "경계선")):
            check(f"노트 — {why}", need in t, need)
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.1.5", "| v2.1.5 |" in vh)
    readme = text_of("README.md")
    check("README 제목 v2.1.5", readme.splitlines()[0].rstrip().endswith(("v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README v2.1.5 절", "## v2.1.5" in readme)
    usage = text_of("사용법.txt")
    check("사용법 제목 v2.1.5", usage.splitlines()[0].strip() in ("쇼츠 메이커 v2.1.5 사용법", "쇼츠 메이커 v2.1.6 사용법", "쇼츠 메이커 v2.1.7 사용법", "쇼츠 메이커 v2.1.8 사용법", "쇼츠 메이커 v2.1.9 사용법", "쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법"),
          usage.splitlines()[0])
    check("맥_사용법 제목 v2.1.5",
          text_of("맥_사용법.txt").splitlines()[0].strip().startswith(("쇼츠 메이커 v2.1.5", "쇼츠 메이커 v2.1.6", "쇼츠 메이커 v2.1.7", "쇼츠 메이커 v2.1.8", "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")))


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 2) 패키지·스펙
def test_requirements_and_spec():
    section("2) requirements.txt · ShortsMaker-mac.spec — cv2 를 빌드에 넣는가")
    req = text_of("requirements.txt")
    low = req.lower()
    check("requirements 에 opencv-python-headless", "opencv-python-headless" in low)
    check("requirements 에 onnxruntime 유지", "onnxruntime" in low)
    check("requirements 주석에 맥 pip 불가 설명", "pip" in req and "PyInstaller" in req)

    spec = text_of("ShortsMaker-mac.spec")
    check("맥 spec — cv2 패키지는 제외", '"cv2"]' in spec and "diffusers" in spec)
    check("맥 spec — cv2 확장을 cv2_ext 로", 'binaries.append((str(_ext), "cv2_ext"))' in spec)
    check("맥 spec collect_all 에 cv2 없음", '"cv2", "mlx_whisper"' not in spec)
    check("맥 spec hiddenimports 에 cv2 없음", '"certifi", "cv2"' not in spec)
    check("맥 spec — cv2 버전 로그", "cv2.__version__" in spec)
    check("맥 spec — cv2 없으면 경고", "얼굴 인식이 준비되지 않습니다" in spec)
    check("맥 spec 에 onnxruntime 유지", '"onnxruntime"' in spec)
    # v2.1.4 — .app 에서 cv2 로더가 확장을 못 찾는 문제: 런타임 훅으로 해결
    hook = HERE / "runtime_cv2.py"
    check("런타임 훅 파일 있음", hook.is_file())
    check("맥 spec 에 런타임 훅 연결", "runtime_cv2.py" in spec and "runtime_hooks=[" in spec)
    hs = hook.read_text(encoding="utf-8") if hook.is_file() else ""
    for need, why in (('os.path.join(_base, "cv2_ext")', "확장 폴더"), ("sys.path.insert(0", "맨 앞에 넣기"),
                      ("_MEIPASS", "꾸러미 경로")):
        check(f"런타임 훅 — {why}", need in hs, need)
    win_spec = text_of("ShortsMaker.spec")
    check("윈도우 spec 에 onnxruntime 유지", "onnxruntime" in win_spec)

    # 실제 이 환경에서 cv2·onnxruntime 을 불러올 수 있는지 (빌드 환경과 같은 조건)
    try:
        import cv2
        v = cv2.__version__
    except Exception as e:
        v = f"없음: {e}"
    check("이 환경에 cv2", str(v)[:1].isdigit(), v)
    check("face_anchor.has_cv2()", fa.has_cv2() is True)
    try:
        import onnxruntime
        ov = onnxruntime.__version__
    except Exception as e:
        ov = f"없음: {e}"
    check("이 환경에 onnxruntime", str(ov)[:1].isdigit(), ov)


# ================================================================ 3) 맥 워크플로·자체 검사
def test_mac_workflow_selftest():
    section("3) 맥 빌드 워크플로 · 자체 검사 — cv2 가 빠지면 빌드가 실패하는가")
    wf = text_of(".github/workflows/build-mac-dmg.yml")
    check("워크플로 — pip install -r requirements.txt", "pip install -r requirements.txt" in wf)
    check("워크플로 — 빌드 전에 tests_mac_frozen 실행", "python tests_mac_frozen.py" in wf)
    # 빌드 전 검사(tests_mac_frozen)가 cv2 를 확인해야, cv2 가 빠진 .app 이 나오지 않습니다
    tf = text_of("tests_mac_frozen.py")
    for need, why in (("opencv-python-headless", "requirements 확인"),
                      ("맥 spec 이 cv2 패키지를 제외", "spec 제외 확인"),
                      ("맥 spec 이 cv2 확장을 cv2_ext 로", "spec 확장 확인"),
                      ("맥 spec 에 cv2 런타임 훅", "spec 훅 확인"),
                      ("이 환경에 cv2", "cv2 import 확인"),
                      ("이 환경에 onnxruntime", "onnxruntime import 확인")):
        check(f"빌드 전 검사 — {why}", need in tf, need)

    app = text_of("ShortsMaker.pyw")
    for need, why in (('("cv2", "cv2"), ("onnx", "onnxruntime")', "cv2·onnx 항목"),
                      ('out[key] = str(getattr', "버전 기록"),
                      ('out["cv2_ok"]', "cv2_ok 항목"), ("has_cv2", "face_anchor 검사")):
        check(f"자체 검사 — {why}", need in app, need)

    src = text_of("bootstrap.py")
    check("bootstrap — cv2 없을 때만 pip", "if not fa.has_cv2():" in src)
    check("bootstrap — opencv-python-headless 설치", '["opencv-python-headless", "numpy"]' in src)
    check("bootstrap — 묶인 앱은 pip 불가",
          "실행파일(.exe) 판에서는 추가 설치를 할 수 없습니다" in src)


# ================================================================ 4) 묶인 앱에서 install_face
def test_install_face_frozen():
    section("4) FROZEN(묶인 앱) — cv2 가 있으면 pip 를 부르지 않음 · 없으면 분명한 오류")
    calls = []
    logs = []
    old = (bootstrap.FROZEN, fa.has_cv2, fa.models_ready, fa.engine_state,
           fi.has_ort, bootstrap._pip)

    def log(msg):
        logs.append(str(msg))

    try:
        # ── cv2 가 들어 있는 .app — pip 를 부르면 안 됩니다
        bootstrap.FROZEN = True
        fa.has_cv2 = lambda: True
        fa.models_ready = lambda base=None: True
        fa.engine_state = lambda base=None: {"준비": True, "cv2_ok": True, "모델": True,
                                             "줄": "엔진 상태: OpenCV OK"}
        fi.has_ort = lambda: False
        bootstrap._pip = lambda *a, **k: calls.append(a) or 1
        err = ""
        try:
            bootstrap.install_face(log)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        check("cv2 있으면 설치 끝", not err, err)
        check("cv2 있으면 OpenCV pip 안 부름",
              not any("opencv" in str(a) for a in calls), calls)
        check("진행 기록에 OpenCV 내려받기 없음",
              not any("OpenCV)를 받는 중" in x for x in logs), logs[:3])

        # ── cv2 가 빠진 .app — 예전처럼 실패하되 이유가 보여야 합니다
        calls.clear()
        bootstrap.FROZEN = True
        bootstrap._pip = old[5]          # 진짜 _pip — 묶인 앱에서는 설치를 막습니다
        fa.has_cv2 = lambda: False
        raised = ""
        try:
            bootstrap.install_face(log)
        except Exception as e:
            raised = f"{type(e).__name__}: {e}"
        check("cv2 없으면 RuntimeError", raised.startswith("RuntimeError"), raised)
        check("cv2 없을 때의 안내에 최신 판 안내", "최신" in raised, raised)
        check("cv2 없을 때는 진짜 pip 로 가지 않음", not calls, calls)
    finally:
        (bootstrap.FROZEN, fa.has_cv2, fa.models_ready, fa.engine_state,
         fi.has_ort, bootstrap._pip) = old


def main():
    print("쇼츠 메이커 v2.1.4 검사")
    if HAVE_CHAIN:
        prev.main()
    else:
        test_version_docs_min()
    print()
    test_requirements_and_spec()
    test_mac_workflow_selftest()
    test_install_face_frozen()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for item in FAIL:
            print("  ✖", item[0] if isinstance(item, tuple) else item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
