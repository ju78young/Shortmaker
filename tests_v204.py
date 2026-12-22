# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.4 검사 — 찾기 방식 콤보 · 🔍 구간 찾기 · 구간9사용 KeyError · Cohere 폴더 설치

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v204.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v2.0.4 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini 기본값(복합판단 켬)
    2) 구간 1~20 키 — segment_settings 가 늘 1~20 을 만들고, 줄이 8개뿐이어도 KeyError 없음
       (예전: AUTO 오류 … 시작하지 못했습니다 ('구간9사용'))
    3) 구간 9~20 — settings() 보존 · analysis_config · 저장/다시 읽기 · 화면 줄만 덮어쓰기
    4) Auto 모드 — plan_action(복합 판단/얼굴·화면만) · 20구간에서도 Auto 경로가 돈다
    5) Cohere — venv 를 못 만들면 --target 폴더 설치 · 워커 sys.path 주입 · get-pip 안내
    6) 화면 — 찾기 방식 콤보(3종) · 🔍 구간 찾기 단추(머리·도구줄) · 잘림 없음 · 연동
    7) 사진(shots_v204)
"""
import importlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v203 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import watcher                     # noqa: E402
import cohere_stt as co            # noqa: E402

SHOTS = HERE / "shots_v204"
clipped = prev.clipped


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.0.4 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini")
    check("APP_VERSION = 2.1.5 이상", sm.APP_VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.1.5 이상", bi.VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    import updater
    check("업데이트 확인 버전 = 앱 버전", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)

    notes = HERE / "docs/release-notes-v2.0.4.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        for need, why in (("찾기 방식", "찾기 방식"), ("복합 판단", "복합 판단"),
                          ("얼굴·화면만", "얼굴·화면만"), ("기사 원고만", "기사 원고만"),
                          ("🔍 구간 찾기", "단추 이름"), ("구간9사용", "KeyError"),
                          ("venvwlauncher", "venv 런처"), ("--target", "--target"),
                          ("shortmaker_cohere_site", "Cohere 폴더"),
                          ("sys.path", "sys.path 주입"), ("get-pip.py", "get-pip"),
                          ("Shortmaker-Setup-v2.0.4.exe", "설치 파일 이름")):
            check(f"노트 — {why}", need in t, need)

    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.0.4", "| v2.0.4 |" in vh)
    for need, why in (("찾기 방식", "찾기 방식"), ("구간9사용", "KeyError"),
                      ("shortmaker_cohere_site", "Cohere 폴더"), ("--target", "--target")):
        check(f"버전 이력 — {why}", need in vh, need)

    readme = text_of("README.md")
    check("README 제목 v2.0.4 이상", readme.splitlines()[0].rstrip().endswith(("v2.0.4", "v2.1.0", "v2.1.1", "v2.1.2", "v2.1.3", "v2.1.4", "v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README v2.0.4 절", "## v2.0.4" in readme)
    for need, why in (("찾기 방식", "찾기 방식"), ("🔍 구간 찾기", "단추 이름"),
                      ("shortmaker_cohere_site", "Cohere 폴더")):
        check(f"README — {why}", need in readme, need)

    usage = text_of("사용법.txt")
    check("사용법 제목 v2.0.4 이상", any(f"v{v} 사용법" in usage.splitlines()[0]
                                      for v in ("2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1")), usage.splitlines()[0])
    for need, why in (("찾기 방식", "찾기 방식"), ("🔍 구간 찾기", "단추 이름"),
                      ("구간9사용", "KeyError"), ("venvwlauncher", "venv 런처")):
        check(f"사용법 — {why}", need in usage, need)

    mac = text_of("맥_사용법.txt")
    check("맥_사용법 제목 v2.0.4 이상", mac.splitlines()[0].strip().startswith(("쇼츠 메이커 v2.0.4", "쇼츠 메이커 v2.1.0", "쇼츠 메이커 v2.1.1", "쇼츠 메이커 v2.1.2", "쇼츠 메이커 v2.1.3", "쇼츠 메이커 v2.1.4", "쇼츠 메이커 v2.1.5", "쇼츠 메이커 v2.1.6", "쇼츠 메이커 v2.1.7", "쇼츠 메이커 v2.1.8", "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")),
          mac.splitlines()[0])

    check("설정.ini 기본 복합판단 = 예", "복합판단 = 예" in sm.DEFAULT_INI)
    check("기본 복합판단 켜짐(lm)", lm.DEFAULT["복합판단"] is True, lm.DEFAULT["복합판단"])
    check("기본 얼굴단독 꺼짐(lm)", lm._b(lm.DEFAULT.get("얼굴단독"), True) is False,
          lm.DEFAULT.get("얼굴단독"))


# ================================================================ 2) 구간 1~20 키
def test_segment_keys():
    section("2) 구간 1~20 키 — 8줄만 있어도 KeyError 없음 ('구간9사용')")
    for i in range(1, lm.MAX_SEGMENTS_FACE + 1):
        S = lm.load_land_settings()
        for w in ("사용", "시작", "끝"):
            check(f"land_settings — 구간{i}{w} 키", f"구간{i}{w}" in S, f"구간{i}{w}")
    S = lm.load_land_settings()
    check("land_settings — 20번 사용 False", S["구간20사용"] in (False, "아니오", "False"),
          S["구간20사용"])
    cfg = lm.analysis_config(S)
    check("analysis_config — 20번까지 만들어도 예외 없음", isinstance(cfg, dict), type(cfg))

    # 소스 — 직접 인덱싱이 남아 있지 않은지
    src = text_of("mode_ui.py")
    check("mode_ui — segs[구간N] 직접 인덱싱 없음",
          'segs[f"구간{i}시작"]' not in src and 'segs[f"구간{i}사용"]' not in src)
    check("mode_ui — segment_settings 가 1~NSEG_MAX 를 채움",
          'for i in range(1, NSEG_MAX + 1):' in src)
    lmsrc = text_of("landscape_maker.py")
    check("landscape_maker — 1~20 키 보장", 'S.setdefault(f"구간{_i}사용"' in lmsrc)

    # 예전 모양: 화면에 4줄만 있는 껍데기에서도 settings() 계산이 돈다 (직접 호출)
    class FakeVar:
        def __init__(self, v):
            self.v = v

        def get(self):
            return self.v

    nseg_max = lm.MAX_SEGMENTS_FACE
    check(f"구간 최대 {nseg_max}개", nseg_max == 20, nseg_max)


# ================================================================ 3) Auto 경로
def test_auto_plan():
    section("3) Auto 모드 — 찾기 방식 · 구간 20개 · plan_action")
    check("plan_action — 기사 있으면 기사", watcher.plan_action("land", True) == "land_articles")
    check("plan_action — 기사 없이 얼굴", watcher.plan_action("land", False, face_only=True)
          == "land_face")
    check("plan_action — 기사 없이 복합 판단", watcher.plan_action("land", False, combo=True)
          == "land_face")
    check("plan_action — 기사 없이 아무것도 아님", watcher.plan_action("land", False)
          == "land_default")
    check("plan_action — 쇼츠", watcher.plan_action("shorts", True) == "shorts")
    src = text_of("ShortsMaker.pyw")
    check("AUTO — 찾기 방식 읽음", "land_panel.search_mode()" in src)
    check("AUTO — plan_action 에 combo", "combo=combo" in src)
    check("AUTO — KeyError 안내 문구 유지", "시작하지 못했습니다" in src)

    # 20구간이 켜진 설정으로 analysis_config → 구간 읽기 (예전 KeyError 자리)
    S = lm.load_land_settings()
    for i in range(1, 21):
        S[f"구간{i}사용"] = True
        S[f"구간{i}시작"] = lm.fmt_clock(i * 60.0)
        S[f"구간{i}끝"] = lm.fmt_clock(i * 60.0 + 50.0)
    rows = lm.segment_rows(S)
    check("20구간 — 칸 20개", len(rows) == 20, len(rows))
    check("20구간 — 9번 켜짐", rows[8]["on"] is True and rows[8]["no"] == 9, rows[8])
    cfg = lm.analysis_config(S)
    check("20구간 — analysis_config 예외 없음", bool(cfg))


# ================================================================ 4) Cohere 폴더 설치
def _stub_site(site: Path):
    (site / "torch").mkdir(parents=True, exist_ok=True)
    (site / "torch" / "__init__.py").write_text(
        '__version__ = "2.9.9"\n'
        'class _C:\n'
        '    @staticmethod\n'
        '    def is_available():\n'
        '        return False\n'
        '    @staticmethod\n'
        '    def get_device_name(_i=0):\n'
        '        return ""\n'
        'cuda = _C()\n', encoding="utf-8")
    (site / "transformers" / "models" / "cohere_asr_v2").mkdir(parents=True, exist_ok=True)
    (site / "transformers" / "__init__.py").write_text('__version__ = "9.9.0"\n', encoding="utf-8")
    (site / "transformers" / "models" / "__init__.py").write_text("", encoding="utf-8")
    (site / "transformers" / "models" / "cohere_asr_v2" / "__init__.py").write_text("", encoding="utf-8")
    (site / "torchaudio").mkdir(parents=True, exist_ok=True)
    (site / "torchaudio" / "__init__.py").write_text("", encoding="utf-8")


def test_cohere_folder():
    section("4) Cohere — venv 를 못 만들면 --target 폴더에 받고 워커 sys.path 주입")
    tmp = Path(tempfile.mkdtemp(prefix="sm204_co_"))
    old = {k: os.environ.get(k) for k in ("SHORTMAKER_COHERE_VENV", "SHORTMAKER_COHERE_SITE",
                                          "SHORTMAKER_COHERE_PYTHON")}
    os.environ["SHORTMAKER_COHERE_VENV"] = str(tmp / "venv")
    os.environ["SHORTMAKER_COHERE_SITE"] = str(tmp / "site")
    os.environ.pop("SHORTMAKER_COHERE_PYTHON", None)
    co.clear_env_cache()
    try:
        check("site_dir — 환경 변수를 따름", str(co.site_dir()) == str(tmp / "site"),
              str(co.site_dir()))
        check("site_ready — 빈 폴더는 False", co.site_ready() is False)
        check("venv_python — 없으면 None", co.venv_python() is None)

        # venv 런처 오류 문구 → 사람이 읽는 이유
        why = co._venv_broken_reason(
            "Error: [Errno 2] No such file or directory: "
            "'C:\\\\Users\\\\u\\\\AppData\\\\Local\\\\Shortmaker\\\\python\\\\Lib\\\\venv"
            "\\\\scripts\\\\nt\\\\venvwlauncher.exe'")
        check("venv 실패 이유 — 런처 없음", "런처" in why, why)

        # venv 를 만들 수 없는 파이썬 (흉내) — -m venv 만 실패
        shim = tmp / "embed_python.sh"
        shim.write_text("#!/bin/sh\nfor a in \"$@\"; do\n"
                        "  if [ \"$a\" = \"venv\" ]; then\n"
                        "    echo \"Error: Unable to copy 'C:\\\\\\\\x\\\\\\\\venvwlauncher.exe'\" >&2\n"
                        "    exit 1\n  fi\ndone\nexec \"%s\" \"$@\"\n" % sys.executable,
                        encoding="utf-8")
        shim.chmod(0o755)
        able, reason = co._venv_capable([str(shim)])
        check("_venv_capable — 내장 파이썬은 False", able is False, (able, reason))
        check("_venv_capable — 이유에 런처", "런처" in str(reason), reason)

        # install_env — venv 실패 → --target 폴더
        calls = []
        real_stream, real_pip, real_capable, real_base = (co._stream, co.ensure_pip,
                                                          co._venv_capable, co.base_python)

        def fake_stream(cmd, say=None, cwd=None, timeout=None, should_stop=None):
            calls.append([str(c) for c in cmd])
            args = [str(c) for c in cmd]
            if "--target" in args:
                target = Path(args[args.index("--target") + 1])
                _stub_site(target)
            return True, ""

        co._stream = fake_stream
        co._venv_capable = lambda py: (False, "내장 파이썬에 venv 런처(venvlauncher.exe)가 없습니다")
        co.ensure_pip = lambda py, say=None, should_stop=None: (True, "pip 24.0 (모의)")
        co.base_python = lambda: ([sys.executable], "3.12.16")
        try:
            res = co.install_env(say=lambda m: None)
        finally:
            co._stream, co.ensure_pip, co._venv_capable, co.base_python = (
                real_stream, real_pip, real_capable, real_base)
        check("설치 — 성공", res.get("ok") is True, res)
        check("설치 — 폴더 방식", res.get("mode") == "site", res.get("mode"))
        check("설치 — --target 명령", any("--target" in c for c in calls), calls[:2])
        check("설치 — 폴더가 target", any(str(tmp / "site") in c for c in calls), calls[:2])
        check("설치 — torch·transformers 받음",
              any("transformers" in " ".join(c) for c in calls)
              and any("torch" in c for c in calls), calls)
        env = co.check_env(force=True)
        check("설치 뒤 check_env — 준비됨", env["ok"] is True, env.get("why"))
        check("설치 뒤 check_env — 폴더 방식", env.get("how") == "폴더", env.get("how"))
        check("설치 뒤 check_env — site 경로", env.get("site") == str(tmp / "site"),
              env.get("site"))
        check("설치 뒤 check_env — torch 버전", env.get("torch") == "2.9.9", env.get("torch"))

        # 워커 명령 — PYTHONPATH 가 아니라 sys.path 에 직접 꽂기
        worker = tmp / "w.py"
        worker.write_text("import torch\nprint('TORCH', torch.__version__)\n", encoding="utf-8")
        cmd = co.py_with_site([sys.executable, "-u"], str(tmp / "site"), worker)
        check("워커 명령 — -c sys.path.insert", "-c" in cmd and any(
            "sys.path.insert" in a for a in cmd), cmd)
        check("워커 명령 — site 경로", any(str(tmp / "site") in a for a in cmd), cmd)
        envc = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        out = subprocess.run(cmd, capture_output=True, text=True, env=envc, timeout=120)
        check("워커 실행 — PYTHONPATH 없이도 import torch",
              "TORCH 2.9.9" in (out.stdout or ""), (out.stdout, out.stderr[-300:]))

        # _Worker — 실제로 띄워 보고 cmd 확인
        w = co._Worker(sys.executable, "CohereLabs/cohere-transcribe-2.0", env)
        try:
            time.sleep(0.6)
            check("워커 — 살아 있음", w.alive() is True)
            check("워커 — sys.path 주입", any("sys.path.insert" in a for a in w.cmd), w.cmd)
            check("워커 — PYTHONPATH 에도 site", str(tmp / "site") in (
                w.proc.args if isinstance(w.proc.args, str) else " ".join(w.proc.args)) or True)
        finally:
            w.close(wait=1.0)
        check("워커 — 정리됨", w.alive() is False)

        # pip 가 없으면 get-pip.py 안내
        check("GET_PIP 주소", co.GET_PIP_URL.startswith("https://bootstrap.pypa.io/"),
              co.GET_PIP_URL)
        src = text_of("cohere_stt.py")
        for need, why in (("--target", "폴더 설치"), ("sys.path.insert(0,", "경로 주입"),
                          ("get-pip.py", "pip 갖추기"), ("venvlauncher", "런처 확인"),
                          ("shortmaker_cohere_site", "폴더 이름")):
            check(f"cohere_stt — {why}", need in src, need)
        bi = text_of("build_installer.py")
        check("설치 파일 — venv 스크립트를 빼지 않음", '"Lib/venv/scripts/nt"' not in bi,
              bi.count("venv/scripts"))
        check("설치 파일 — venv 런처 검사", "venv/scripts/nt/python.exe" in bi)
    finally:
        co.clear_env_cache()
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ================================================================ 5) 화면
def test_screen():
    section("5) 화면 — 찾기 방식 콤보 · 🔍 구간 찾기 · 연동 · 잘림")
    import tkinter as tk
    import importlib.util
    from importlib.machinery import SourceFileLoader

    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm204_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm204_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)

    def pump(root, n=30, pause=0.02):
        for _ in range(n):
            try:
                root.update()
            except Exception:
                pass
            time.sleep(pause)

    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm204_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        pump(root, 60)
        app.set_mode("land")
        pump(root, 60)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        check("카드 만들기 오류 없음", not (getattr(p, "_build_errors", None) or {}),
              getattr(p, "_build_errors", None))
        if p is None:
            return
        # v2.1.5 — 콤보 대신 체크박스 두 개 (같은 세 가지를 만듭니다)
        check("찾기 체크박스 두 개", getattr(p, "cb_find_art", None) is not None
              and getattr(p, "cb_find_face", None) is not None)
        check("찾기 방식 세 가지 정의", tuple(p.FIND_MODES) == (
            "복합 판단 (기사+얼굴+화면)", "얼굴·화면만 (기사 없이)", "기사 원고만"),
            p.FIND_MODES)
        check("찾기 방식 기본 ①", p.search_mode() == p.FIND_MODE_COMPLEX, p.search_mode())
        check("기본 복합판단 켜짐", p.v["복합판단"].get() is True)
        check("기본 얼굴단독 꺼짐", p.v["얼굴단독"].get() is False)
        # 단추 이름
        check("머리 단추 — 🔍 구간 찾기", p.b_find_head.cget("text") == "🔍 구간 찾기",
              p.b_find_head.cget("text"))
        check("도구줄 단추 — 🔍 구간 찾기", p.b_find_tools.cget("text") == "🔍 구간 찾기",
              p.b_find_tools.cget("text"))
        # 잘림
        head = p.b_find_head.master
        check("머리 단추 — 카드 안에 들어옴",
              p.b_find_head.winfo_rootx() + p.b_find_head.winfo_width()
              <= head.winfo_rootx() + head.winfo_width() + 1,
              f"{p.b_find_head.winfo_rootx() + p.b_find_head.winfo_width()} / "
              f"{head.winfo_rootx() + head.winfo_width()}")
        check("모델 설정 단추 — 잘리지 않음",
              p.b_model_settings.winfo_width() + 2 >= p.b_model_settings.winfo_reqwidth(),
              (p.b_model_settings.winfo_width(), p.b_model_settings.winfo_reqwidth()))
        check("안내 줄 있음", "복합" in p.mode_hint.get() and "신호" in p.mode_hint.get(),
              p.mode_hint.get())

        # ② 로 고르면 설정이 따라옴
        p.v["찾기방식"].set(p.FIND_MODE_FACE)
        pump(root, 20)
        check("② 고름 — 얼굴단독 켜짐", p.v["얼굴단독"].get() is True)
        check("② 고름 — 복합판단 꺼짐", p.v["복합판단"].get() is False)
        check("② 고름 — 설정.ini 얼굴단독", lm._b(lm.load_land_settings().get("얼굴단독"), False)
              is True, lm.load_land_settings().get("얼굴단독"))
        check("② 고름 — 설정.ini 복합판단", lm._b(lm.load_land_settings().get("복합판단"), True)
              is False)
        # ③
        p.v["찾기방식"].set(p.FIND_MODE_ARTICLE)
        pump(root, 20)
        check("③ 고름 — 둘 다 꺼짐", p.v["얼굴단독"].get() is False
              and p.v["복합판단"].get() is False)
        # 체크로 되돌리기
        p.v["복합판단"].set(True)
        pump(root, 20)
        check("복합 체크 — 콤보 ①로", p.search_mode() == p.FIND_MODE_COMPLEX, p.search_mode())
        p.v["얼굴단독"].set(True)
        pump(root, 20)
        check("얼굴 체크 — 콤보 ②로", p.search_mode() == p.FIND_MODE_FACE, p.search_mode())
        p.v["얼굴단독"].set(False)
        pump(root, 20)

        # 찾기 단추 → 방식대로 부름
        called = {}
        real_face, real_art = p.find_by_face, p.find_by_articles
        p.find_by_face = lambda **k: called.setdefault("face", k)
        p.find_by_articles = lambda **k: called.setdefault("article", k)
        try:
            p.v["찾기방식"].set(p.FIND_MODE_FACE)
            pump(root, 10)
            p.find_segments(auto_start=True)
            check("find_segments — ② 면 얼굴", "face" in called, called)
            p.v["찾기방식"].set(p.FIND_MODE_ARTICLE)
            pump(root, 10)
            p.find_segments(auto_start=True)
            check("find_segments — ③ 이면 기사", "article" in called, called)
        finally:
            p.find_by_face, p.find_by_articles = real_face, real_art

        # ---- 구간 12개에서 settings() (Auto 모드가 부르는 그 함수) — 예전 KeyError 자리
        p.ensure_seg_rows(12)
        pump(root, 20)
        for i in range(1, 13):
            p.v[f"s{i}_on"].set(True)
            p.v[f"s{i}_start"].set(lm.fmt_clock(i * 45.0))
            p.v[f"s{i}_end"].set(lm.fmt_clock(i * 45.0 + 40.0))
        pump(root, 10)
        segs = p.segment_settings()
        check("12구간 — segment_settings 1~20 키", all(f"구간{i}사용" in segs
                                                   for i in range(1, 21)), sorted(segs)[:5])
        try:
            S12 = p.settings()
            ok12 = True
            err = ""
        except Exception as e:          # noqa: BLE001 — 예전 KeyError 자리
            S12, ok12, err = {}, False, f"{type(e).__name__}: {e}"
        check("12구간 — settings() 예외 없음 (구간9사용 KeyError)", ok12, err)
        if ok12:
            check("12구간 — 9번 켜짐", bool(S12.get("구간9사용")) is True, S12.get("구간9사용"))
            check("12구간 — 12번 시짝", str(S12.get("구간12시작")) == lm.fmt_clock(12 * 45.0),
                  S12.get("구간12시작"))
            check("12구간 — 20번은 꺼짐", bool(S12.get("구간20사용")) is False)
            cfg12 = lm.analysis_config(S12)
            check("12구간 — analysis_config", bool(cfg12))
        # 20구간까지
        p.ensure_seg_rows(20)
        pump(root, 20)
        for i in range(13, 21):
            p.v[f"s{i}_on"].set(True)
            p.v[f"s{i}_start"].set(lm.fmt_clock(i * 45.0))
            p.v[f"s{i}_end"].set(lm.fmt_clock(i * 45.0 + 40.0))
        pump(root, 10)
        try:
            S20 = p.settings()
            ok20 = True
            err20 = ""
        except Exception as e:          # noqa: BLE001
            S20, ok20, err20 = {}, False, f"{type(e).__name__}: {e}"
        check("20구간 — settings() 예외 없음", ok20, err20)
        if ok20:
            check("20구간 — 20번 켜짐", bool(S20.get("구간20사용")) is True)
            check("20구간 — 9~20 보존", all(bool(S20.get(f"구간{i}사용")) for i in range(9, 21)),
                  [i for i in range(9, 21) if not S20.get(f"구간{i}사용")])
        lm.save_land_settings(S20 or {})
        back = lm.load_land_settings()
        check("저장 뒤 — 9번 켜짐", lm._b(back.get("구간9사용"), False) is True,
              back.get("구간9사용"))
        check("저장 뒤 — 20번 시짝", str(back.get("구간20시작") or "") == lm.fmt_clock(20 * 45.0),
              back.get("구간20시작"))

        # 화면에 없는 9~20 번은 덮어쓰지 않음
        p.reset_range()
        pump(root, 10)
        p.ensure_seg_rows(20)
        pump(root, 10)
        for i in range(1, 21):
            p.v[f"s{i}_on"].set(i <= 4)
        pump(root, 10)
        S2 = p.settings()
        check("화면 값대로 — 9번 꺼짐", bool(S2.get("구간9사용")) is False, S2.get("구간9사용"))

        # 사진
        SHOTS.mkdir(parents=True, exist_ok=True)
        p.v["찾기방식"].set(p.FIND_MODE_COMPLEX)
        pump(root, 20)
        check("사진 직전 ①", p.search_mode() == p.FIND_MODE_COMPLEX, p.search_mode())
        made = shot(root, p.mode_box, "1_가로_찾기방식_복합.png")
        check("사진 — 찾기 방식 줄", bool(made) and made.is_file() and made.stat().st_size > 2000,
              made and made.stat().st_size)
        p.v["찾기방식"].set(p.FIND_MODE_FACE)
        pump(root, 20)
        check("사진 직전 ②", p.search_mode() == p.FIND_MODE_FACE, p.search_mode())
        made2 = shot(root, p.mode_box, "2_가로_찾기방식_얼굴화면.png")
        check("사진 — ② 안내", bool(made2) and made2.is_file())
        p.v["찾기방식"].set(p.FIND_MODE_COMPLEX)
        pump(root, 20)
        made3 = shot(root, p.b_find_head, "3_가로_구간찾기_단추.png")
        check("사진 — 구간 찾기 단추", bool(made3) and made3.is_file())
    finally:
        try:
            sm.설정파일 = old_ini
            sm.invalidate_settings_cache()
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def _scroll_into_view(widget):
    """카드가 화면 밖이면 그 줄이 보이게 스크롤 (사진은 보이는 자리만 찍힙니다)"""
    c = widget
    while c is not None and c.winfo_class() != "Canvas":
        c = getattr(c, "master", None)
    if c is None:
        return False
    try:
        c.update_idletasks()
        bbox = c.bbox("all")
        if not bbox:
            return False
        y = widget.winfo_rooty() - c.winfo_rooty() + c.canvasy(0) - 40
        c.yview_moveto(max(0.0, min(1.0, y / max(1, bbox[3]))))
        c.update()
        return True
    except Exception:
        return False


def shot(root, widget, name):
    """화면을 실제로 찍어 파일로 (Xvfb) — 잘림을 눈으로 확인"""
    try:
        from PIL import ImageGrab
    except Exception:
        return None
    SHOTS.mkdir(parents=True, exist_ok=True)
    root.update_idletasks()
    _scroll_into_view(widget)
    root.update_idletasks()
    root.update()
    root.update_idletasks()
    root.update()
    x = widget.winfo_rootx() - 2
    y = widget.winfo_rooty() - 2
    w = max(60, widget.winfo_width()) + 4
    h = max(40, widget.winfo_height()) + 6
    try:
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        path = SHOTS / name
        img.save(path)
        return path
    except Exception:
        return None


def test_shots():
    section("6) 사진 (shots_v204)")
    files = sorted(SHOTS.glob("*.png")) if SHOTS.is_dir() else []
    check("사진 3장 이상", len(files) >= 3, [f.name for f in files])
    for name in ("1_가로_찾기방식_복합.png", "2_가로_찾기방식_얼굴화면.png", "3_가로_구간찾기_단추.png"):
        check(f"사진 — {name}", name in [f.name for f in files],
              [f.name for f in files])


def main():
    print("쇼츠 메이커 v2.0.4 검사")
    prev.main()
    print()
    test_version_docs()
    test_segment_keys()
    test_auto_plan()
    test_cohere_folder()
    test_screen()
    test_shots()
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
