# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.3 검사 — 맥 자동 업데이트

  쓰는 법:  python3 tests_v143.py

  확인하는 것
    1) 버전 v1.4.3 · 문서 (사용법 · 맥_사용법 · README · 버전 이력)
    2) 맥 릴리즈 자산 고르기 — .dmg 를 고르고 .dmg.sha256 은 고르지 않음
    3) .dmg.sha256 지문 확인 — 맞음·다름·기록 없음·읽기 실패
    4) .app 꾸러미 경로 · 넣을 자리 고르기(응용 프로그램 / .dmg 안 / AppTranslocation)
    5) 업데이트 스크립트 글자 — attach·ditto·xattr·codesign·detach·open, bash 문법
    6) 스크립트 실제 동작(가짜 도구로 흉내) — 교체 성공 · 복사 실패 시 되돌림 · 앱 없음
    7) start_mac_update — 스크립트를 쓰고 /bin/bash 로 띄움
    8) run_installer — 맥 묶은 앱은 mac_update, 소스 실행은 dmg · 화면 안내
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v142 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import updater                    # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ================================================================ 1) 버전·문서
def test_version():
    section("1) 버전 v1.4.3 · 문서")
    check("APP_VERSION = 1.4.3 이상",
          tuple(int(x) for x in updater.sm.APP_VERSION.split(".")) >= (1, 4, 3),
          updater.sm.APP_VERSION)
    check("updater.CURRENT 와 같음", updater.CURRENT == updater.sm.APP_VERSION,
          f"{updater.CURRENT}/{updater.sm.APP_VERSION}")
    import build_installer as bi
    check("빌드 버전 1.4.3 이상", tuple(int(x) for x in bi.VERSION.split(".")) >= (1, 4, 3),
          bi.VERSION)
    check("README 에 v1.4.3", "v1.4.3" in text_of("README.md"))
    check("사용법에 v1.4.3", "v1.4.3" in text_of("사용법.txt"))
    check("맥_사용법에 v1.4.3", "v1.4.3" in text_of("맥_사용법.txt"))
    check("버전 이력에 v1.4.3", "v1.4.3" in text_of("docs/version-history.md"))
    check("맥_사용법에 xattr -cr 안내", "xattr -cr /Applications/Shortmaker.app" in text_of("맥_사용법.txt"))
    check("맥_사용법에 codesign 안내", "codesign --force --deep --sign -" in text_of("맥_사용법.txt"))
    check("사용법에 자동 업데이트 안내", "맥 자동 업데이트" in text_of("사용법.txt"))
    check("MAC_FIX_COMMAND 가 안내와 같은 글자",
          updater.MAC_FIX_COMMAND.startswith("xattr -cr /Applications/Shortmaker.app")
          and "codesign --force --deep --sign -" in updater.MAC_FIX_COMMAND)
    check("설치 목록에 updater.py", "updater.py" in bi.APP_FILES)
    check("설치 목록에 맥_사용법.txt", "맥_사용법.txt" in bi.APP_FILES)


# ================================================================ 2) 자산 고르기
def _assets():
    return [
        {"name": "Shortmaker-Setup-v1.4.3.exe", "url": "setup", "size": 26000000},
        {"name": "Shortmaker-Setup-v1.4.3.manifest.json", "url": "mani", "size": 160000},
        {"name": "Shortmaker-1.4.3-macOS-arm64.dmg", "url": "dmg", "size": 218000000},
        {"name": "Shortmaker-1.4.3-macOS-arm64.dmg.sha256", "url": "sum", "size": 99},
        {"name": "shorts-maker-v2.zip", "url": "zip", "size": 35000000},
    ]


def test_pick_asset():
    section("2) 릴리즈 자산 고르기 — 맥은 .dmg, 지문 파일은 제외")
    a = updater.pick_asset(_assets(), "darwin")
    check("맥 → .dmg", a and a["name"] == "Shortmaker-1.4.3-macOS-arm64.dmg", a and a["name"])
    check("맥 → .dmg.sha256 은 고르지 않음", a and not a["name"].endswith(".sha256"))
    w = updater.pick_asset(_assets(), "win32")
    check("윈도우 → Setup exe", w and w["name"] == "Shortmaker-Setup-v1.4.3.exe", w and w["name"])
    z = updater.pick_asset(_assets(), "linux")
    check("리눅스 → zip", z and z["name"] == "shorts-maker-v2.zip", z and z["name"])
    check("맥에 .dmg 가 없으면 None", updater.pick_asset(
        [{"name": "Shortmaker-Setup-v1.4.3.exe", "url": "u"}], "darwin") is None)
    two = [{"name": "Shortmaker-1.4.3-macOS-x64.dmg", "url": "x"},
           {"name": "Shortmaker-1.4.3-macOS-arm64.dmg", "url": "a"}]
    got = updater.pick_asset(two, "darwin")
    check("여러 .dmg 면 macOS 판을 고름", got and "macos" in got["name"].lower(), got and got["name"])


# ================================================================ 3) 지문 확인
class _Resp:
    def __init__(self, data=b""):
        self.data = data

    def read(self, n=-1):
        return self.data if n < 0 else self.data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _with_urlopen(fn, data=None, error=None):
    """updater 가 urllib 로 받는 부분만 바꿔 끼우고 되돌립니다"""
    def fake(*a, **k):
        if error:
            raise error
        return _Resp(data if isinstance(data, bytes) else str(data).encode("utf-8"))
    with unittest.mock.patch.object(updater.urllib.request, "urlopen", fake):
        return fn()


def test_sha256_sidecar():
    section("3) .dmg.sha256 지문 확인")
    h = sha("hello")
    check("지문 글자 읽기(shasum 꼴)", updater.parse_sha256_text(f"{h}  Shortmaker-1.4.3.dmg") == h)
    check("지문만 있어도 읽음", updater.parse_sha256_text(h) == h)
    check("지문이 없으면 빈 글자", updater.parse_sha256_text("아무 말") == "")
    check("지문 파일 이름", updater.sidecar_name_for("a.dmg") == "a.dmg.sha256")

    tmp = Path(tempfile.mkdtemp())
    try:
        f = tmp / "Shortmaker-1.4.3-macOS-arm64.dmg"
        f.write_bytes(b"hello")
        assets = [{"name": f.name + ".sha256", "url": "https://example.com/x.sha256"}]
        ok, why = _with_urlopen(lambda: updater.verify_sidecar(f, assets, f.name), data=f"{h}  {f.name}\n")
        check("맞는 지문 → 통과", ok and why == "sha256 확인", f"{ok}/{why}")
        ok, why = _with_urlopen(lambda: updater.verify_sidecar(f, assets, f.name),
                                data=f"{sha('other')}  {f.name}\n")
        check("다른 지문 → 실패", (not ok) and "sha256 다름" in why, f"{ok}/{why}")
        ok, why = _with_urlopen(lambda: updater.verify_sidecar(f, [], f.name), data="")
        check("지문 파일이 없으면 통과(예전 릴리즈)", ok and "없음" in why, f"{ok}/{why}")
        ok, why = _with_urlopen(lambda: updater.verify_sidecar(f, assets, f.name), error=OSError("no"))
        check("지문을 못 읽으면 통과(설치는 계속)", ok and "읽지 못함" in why, f"{ok}/{why}")
        ok, why = updater.verify_download(f, assets, f.name)
        check("verify_download 가 .dmg 를 지문 쪽으로 보냄", ok and "기록" in why, f"{ok}/{why}")
        exe = tmp / "Shortmaker-Setup-v1.4.3.exe"
        exe.write_bytes(b"hello")
        ok, why = updater.verify_download(exe, [], exe.name)
        check("윈도우는 지금처럼 manifest 를 봄", ok and why == "확인 기록 없음", f"{ok}/{why}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================ 4) 앱 경로
def test_app_paths():
    section("4) .app 경로 · 넣을 자리")
    b = updater.app_bundle_path("/Applications/Shortmaker.app/Contents/MacOS/Shortmaker")
    check("Contents/MacOS 에서 .app 을 찾음", b and str(b) == "/Applications/Shortmaker.app", b)
    check("꾸러미가 아니면 None", updater.app_bundle_path("/usr/local/bin/python3") is None)
    check("AppTranslocation 알아보기", updater.is_translocated(
        "/private/var/folders/x/AppTranslocation/ABC-1/d/Shortmaker.app"))
    check("보통 경로는 translocation 아님", not updater.is_translocated("/Applications/Shortmaker.app"))
    check("꾸러미가 없으면 /Applications",
          updater.mac_target_app(None) == Path("/Applications/Shortmaker.app"),
          updater.mac_target_app(None))
    check("응용 프로그램에서 돌면 그 자리",
          updater.mac_target_app("/Applications/Shortmaker.app") == Path("/Applications/Shortmaker.app"))
    check(".dmg 안에서 열었으면 /Applications",
          updater.mac_target_app("/Volumes/Shortmaker/Shortmaker.app") == Path("/Applications/Shortmaker.app"))
    check("임시로 풀린 자리면 /Applications",
          updater.mac_target_app(
              "/private/var/folders/ab/T/AppTranslocation/9F3/d/Shortmaker.app")
          == Path("/Applications/Shortmaker.app"))
    check("~ 응용 프로그램에서 돌면 그 자리",
          updater.mac_target_app(str(Path.home() / "Applications" / "Shortmaker.app"))
          == Path.home() / "Applications" / "Shortmaker.app")
    check("업데이트 기록 파일", str(updater.mac_update_log_path("/tmp/베이스")).endswith("업데이트기록.txt"),
          updater.mac_update_log_path("/tmp/베이스"))


# ================================================================ 5) 스크립트 글자
def test_script_text():
    section("5) 맥 업데이트 스크립트 — 하는 일과 문법")
    t = updater.mac_install_script("/tmp/Shortmaker-1.4.3-macOS-arm64.dmg",
                                   "/Applications/Shortmaker.app", pid=4321,
                                   log="/tmp/업데이트기록.txt")
    for need, why in [
        ("attach -nobrowse -readonly", "창 없이 읽기 전용으로 붙임"),
        ("ditto", "앱 꾸러미 복사"),
        ("-cr", "격리 표시 지우기"),
        ("--force --deep --sign -", "임시 서명 다시 하기"),
        ("detach", "디스크 이미지 떼기"),
        ("\"$OPEN\" \"$TARGET\"", "새 앱 열기"),
        ("kill -0", "앱이 끝나기를 기다림"),
        (".old", "예전 앱을 잠시 치워 둠"),
        ("PID=4321", "지금 앱의 PID"),
    ]:
        check(f"스크립트에 {why}", need in t)
    spaced = updater.mac_install_script("/tmp/a b/x.dmg", "/Volumes/내 앱/Shortmaker.app", pid=1, log="/tmp/l")
    check("공백이 있는 경로는 따옴표로 감쌈", "'/Volumes/내 앱/Shortmaker.app'" in spaced, spaced[:400])
    check("앱이 안 끝나면 종료 요청", "종료를 요청합니다" in t)
    check("복사 실패하면 예전 앱 되돌림", "예전 앱을 그대로 두었습니다" in t)
    check("/Applications 에 못 쓰면 ~/Applications 로", "$HOME/Applications/Shortmaker.app" in t)
    check("실패를 알림 창으로", "display alert" in t)
    bash = shutil.which("bash")
    if bash:
        tmp = Path(tempfile.mkdtemp())
        try:
            p = tmp / "s.sh"
            p.write_text(t, encoding="utf-8")
            r = subprocess.run([bash, "-n", str(p)], capture_output=True, text=True)
            check("bash -n 문법 통과", r.returncode == 0, (r.stderr or "").strip()[:120])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        check("bash -n 문법 통과", True, "bash 없음 — 건너뜀")


# ================================================================ 6) 스크립트 동작
def _fake_tools(tmp, mount, calls, ditto_ok=True, with_app=True):
    """맥 도구들을 흉내 내는 가짜 실행 파일들을 만듭니다 (SHORTSMAKER_* 로 끼움)"""
    bin_dir = tmp / "tools"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (tmp / "mount").mkdir(parents=True, exist_ok=True)
    if with_app:
        mount_path = tmp / "mount" / "Shortmaker.app" / "Contents"
        mount_path.mkdir(parents=True, exist_ok=True)
        (mount_path / "Info.plist").write_text("NEW", encoding="utf-8")

    def mk(name, body):
        p = bin_dir / name
        p.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
        p.chmod(0o755)
        return p

    hdiutil = mk("hdiutil", f'''
echo "hdiutil $*" >> "{calls}"
if [ "$1" = "attach" ]; then printf '/dev/disk9s1\\tApple_HFS\\t%s\\n' "{tmp / 'mount'}"; fi
exit 0
''')
    ditto = mk("ditto", f'''
echo "ditto $*" >> "{calls}"
if [ "{'1' if ditto_ok else '0'}" = "0" ]; then exit 1; fi
cp -R "$1" "$2"
''')
    xattr = mk("xattr", f'echo "xattr $*" >> "{calls}"\nexit 0\n')
    codesign = mk("codesign", f'echo "codesign $*" >> "{calls}"\nexit 0\n')
    opn = mk("open", f'echo "open $*" >> "{calls}"\nexit 0\n')
    osa = mk("osascript", f'echo "osascript $*" >> "{calls}"\nexit 0\n')
    env = dict(os.environ)
    env.update({"SHORTSMAKER_HDIUTIL": str(hdiutil), "SHORTSMAKER_DITTO": str(ditto),
                "SHORTSMAKER_XATTR": str(xattr), "SHORTSMAKER_CODESIGN": str(codesign),
                "SHORTSMAKER_OPEN": str(opn), "SHORTSMAKER_OSASCRIPT": str(osa)})
    return env


def _run_script(tmp, env, mount=True, ditto_ok=True, with_app=True):
    calls = tmp / "calls.txt"
    calls.write_text("", encoding="utf-8")
    env = _fake_tools(tmp, tmp / "mount", calls, ditto_ok=ditto_ok, with_app=with_app)
    target = tmp / "Applications" / "Shortmaker.app"
    target.parent.mkdir(parents=True, exist_ok=True)
    (target / "Contents").mkdir(parents=True, exist_ok=True)
    (target / "Contents" / "Info.plist").write_text("OLD", encoding="utf-8")
    dmg = tmp / "Shortmaker-1.4.3-macOS-arm64.dmg"
    dmg.write_bytes(b"dmg")
    log = tmp / "업데이트기록.txt"
    script = tmp / "mac-update.sh"
    script.write_text(updater.mac_install_script(dmg, target, pid=0, log=log, wait_seconds=5),
                      encoding="utf-8")
    r = subprocess.run([shutil.which("bash") or "/bin/bash", str(script)],
                       env=env, capture_output=True, text=True, timeout=120)
    return r, target, log, calls


def test_script_runs():
    section("6) 스크립트 실제 동작 — 가짜 도구로 끝까지")
    if not shutil.which("bash"):
        check("가짜 도구 실행", True, "bash 없음 — 건너뜀")
        return
    tmp = Path(tempfile.mkdtemp())
    try:
        r, target, log, calls = _run_script(tmp, None)
        said = log.read_text(encoding="utf-8") if log.exists() else ""
        done = calls.read_text(encoding="utf-8") if calls.exists() else ""
        check("스크립트가 성공으로 끝남", r.returncode == 0, (r.stderr or "").strip()[:150])
        check("새 앱이 자리에 들어감",
              (target / "Contents" / "Info.plist").read_text(encoding="utf-8") == "NEW")
        check("예전 앱 복사본(.old)은 지움", not Path(str(target) + ".old").exists())
        check("기록에 완료", "✔ 완료" in said, said[-200:])
        order = ["hdiutil attach", "ditto", "xattr", "codesign", "hdiutil detach", "open"]
        pos = [done.find(x) for x in order]
        check("붙임 → 복사 → xattr → 서명 → 떼기 → 열기 순서", all(p >= 0 for p in pos) and pos == sorted(pos),
              f"{order} / {done[:300]}")
        check("codesign 은 --force --deep --sign -", "codesign --force --deep --sign -" in done, done[:300])
        check("xattr -cr 을 새 앱에", "xattr -cr " in done, done[:300])
        check("detach 로 디스크 이미지를 뗌", "hdiutil detach " in done, done[:300])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 복사가 실패하면 예전 앱을 되돌리고 멈춥니다
    tmp = Path(tempfile.mkdtemp())
    try:
        r, target, log, calls = _run_script(tmp, None, ditto_ok=False)
        said = log.read_text(encoding="utf-8") if log.exists() else ""
        check("복사 실패는 실패로 끝남", r.returncode != 0, r.returncode)
        check("복사 실패 — 예전 앱 그대로",
              (target / "Contents" / "Info.plist").read_text(encoding="utf-8") == "OLD")
        check("복사 실패 — 이유를 기록", "예전 앱을 그대로 두었습니다" in said, said[-200:])
        check("복사 실패 — .old 가 남지 않음(되돌림)", not Path(str(target) + ".old").exists())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 디스크 이미지 안에 앱이 없으면 멈춥니다
    tmp = Path(tempfile.mkdtemp())
    try:
        r, target, log, calls = _run_script(tmp, None, with_app=False)
        said = log.read_text(encoding="utf-8") if log.exists() else ""
        check("앱이 없으면 실패", r.returncode != 0, r.returncode)
        check("앱이 없으면 이유를 기록", "찾지 못했습니다" in said, said[-200:])
        check("앱이 없으면 예전 앱 그대로",
              (target / "Contents" / "Info.plist").read_text(encoding="utf-8") == "OLD")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================ 7) 시작 함수
def test_start_mac_update():
    section("7) start_mac_update — 스크립트를 쓰고 /bin/bash 로 띄움")
    tmp = Path(tempfile.mkdtemp())
    try:
        dmg = tmp / "Shortmaker-1.4.3-macOS-arm64.dmg"
        dmg.write_bytes(b"dmg")
        seen = {}

        def fake_popen(args, **kw):
            seen["args"] = args
            seen["kw"] = kw
            return None

        info = updater.start_mac_update(dmg, target_app=tmp / "Applications" / "Shortmaker.app",
                                        pid=99, log=tmp / "업데이트기록.txt", folder=tmp / "받음",
                                        popen=fake_popen)
        check("스크립트 파일을 만듦", Path(info["script"]).is_file())
        check("스크립트 이름 mac-update.sh", Path(info["script"]).name == "mac-update.sh")
        check("PID 를 넘겨 받음", "PID=99" in Path(info["script"]).read_text(encoding="utf-8"))
        check("/bin/bash 로 띄움", seen.get("args") == ["/bin/bash", str(info["script"])], seen.get("args"))
        check("앱이 끝나도 살아 있게 새 세션", seen.get("kw", {}).get("start_new_session") is True)
        check("없는 파일이면 멈춤", _raises(lambda: updater.start_mac_update(tmp / "없음.dmg",
                                                                         folder=tmp, popen=fake_popen)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _raises(fn):
    try:
        fn()
    except Exception:
        return True
    return False


# ================================================================ 8) 실행 갈래
def test_run_installer_kind():
    section("8) run_installer — 맥은 앱 교체, 윈도우는 설치 창")
    check("맥 묶은 앱 → mac_update", updater.update_kind("darwin", True) == "mac_update")
    check("맥 소스 실행 → dmg", updater.update_kind("darwin", False) == "dmg")
    check("윈도우 → installer", updater.update_kind("win32", True) == "installer")
    check("그 밖 → 빈 글자", updater.update_kind("linux", True) == "")
    check("is_frozen 은 sys.frozen", updater.is_frozen() in (True, False))

    tmp = Path(tempfile.mkdtemp())
    called = []
    orig_start = updater.start_mac_update
    orig_platform = sys.platform
    had_frozen = hasattr(sys, "frozen")
    orig_frozen = getattr(sys, "frozen", None)
    orig_popen = subprocess.Popen
    try:
        dmg = tmp / "Shortmaker-1.4.3-macOS-arm64.dmg"
        dmg.write_bytes(b"dmg")
        updater.start_mac_update = lambda p, **k: called.append(str(p)) or {}
        sys.platform = "darwin"
        sys.frozen = True
        kind = updater.run_installer(dmg)
        check("맥 묶은 앱이면 mac_update 를 돌려줌", kind == "mac_update", kind)
        check("start_mac_update 를 부름", called and called[0].endswith(".dmg"), called)
        sys.frozen = False
        subprocess.Popen = lambda *a, **k: None
        check("소스 실행이면 dmg 를 열어 줌", updater.run_installer(dmg) == "dmg")
    except Exception as e:
        check("run_installer 갈래", False, repr(e))
    finally:
        updater.start_mac_update = orig_start
        sys.platform = orig_platform
        if had_frozen:
            sys.frozen = orig_frozen
        else:
            try:
                del sys.frozen
            except AttributeError:
                pass
        subprocess.Popen = orig_popen
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================ 9) 화면
def test_ui():
    section("9) 화면 — 안내 · 도움말 · 창 닫기")
    src = text_of("ShortsMaker.pyw")
    check("mac_update 갈래", 'elif kind == "mac_update":' in src)
    check("안내에 기록 위치", "updater.mac_update_log_path()" in src)
    check("설치 뒤 창을 닫음(앱이 끝나야 교체)", "self.root.after(800, self.root.destroy)" in src)
    check("맥이면 안내 문구가 다름", "내려받으면 이 앱을 새 판으로 바꿔 넣고" in src)
    check("맥 도움말은 맥_사용법.txt", 'sys.platform == "darwin" and sm.res_path("맥_사용법.txt")' in src)
    check("윈도우 도움말은 사용법.txt 그대로", 'self.open_path(sm.res_path("사용법.txt"))' in src)


# ================================================================ 10) 화면 동작
def test_ui_update_done():
    section("10) on_update_done — 맥이면 창을 닫고 교체를 맡김")
    try:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("_sm_app", str(HERE / "ShortsMaker.pyw"))
        spec = importlib.util.spec_from_loader("_sm_app", loader)
        app = importlib.util.module_from_spec(spec)
        loader.exec_module(app)            # 창을 띄우지 않고 클래스만 불러옵니다
    except Exception as e:                 # Tk 가 없는 환경
        check("화면 코드 불러오기", False, repr(e))
        return

    class W:                               # 단추·글자 위젯 흉내
        def __init__(self):
            self.kw = {}

        def configure(self, **k):
            self.kw.update(k)

        def set(self, *_a, **_k):
            return None

    class Root:
        def __init__(self):
            self.afters = []

        def after(self, ms, fn):
            self.afters.append((ms, fn))

        def destroy(self):
            self.destroyed = True

        def tk(self, *_a, **_k):
            return None

    shown = []

    class MB:                              # 확인 창 흉내 (진짜 창이 뜨지 않게)
        def showinfo(self, *a, **k):
            shown.append(a)

        def showwarning(self, *a, **k):
            shown.append(a)

    import importlib
    api = importlib.import_module("updater")      # 화면이 실제로 불러 쓰는 그 모듈
    orig_mb = app.messagebox
    orig_installer = api.run_installer
    try:
        app.messagebox = MB()
        api.run_installer = lambda path: "mac_update"
        obj = app.App.__new__(app.App)
        obj.root = Root()
        obj.b_update = W()
        obj.v_status = W()
        obj._upd_busy = True
        lines = []
        obj.log = lines.append
        obj.on_update_done("/tmp/Shortmaker-1.4.3-macOS-arm64.dmg", "1.4.3")
        check("맥이면 안내 창을 띄움", shown and "새 버전을 설치합니다" in str(shown[-1]), shown)
        check("앱이 끝나도록 창을 닫음", obj.root.afters and obj.root.afters[-1][0] == 800,
              obj.root.afters)
        check("진행 기록에 넣을 자리·기록 파일", any("넣고" in x for x in lines)
              and any("업데이트기록" in x for x in lines), lines)
        check("단추를 되돌림", obj.b_update.kw.get("text") == "🔄 업데이트 확인", obj.b_update.kw)
    except Exception as e:
        import traceback
        check("on_update_done 맥 갈래", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        app.messagebox = orig_mb
        api.run_installer = orig_installer


# ================================================================ 실행
def main():
    print("쇼츠 메이커 v1.4.3 검사")
    prev.main()
    print()
    test_version()
    test_pick_asset()
    test_sha256_sidecar()
    test_app_paths()
    test_script_text()
    test_script_runs()
    test_start_mac_update()
    test_run_installer_kind()
    test_ui()
    test_ui_update_done()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
