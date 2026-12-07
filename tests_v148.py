# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.8 검사 — 탭 전환 속도 개선(계측·안전한 개선·탭 화면 캐시)

  쓰는 법:  python3 tests_v148.py          (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.4.8 · 문서 · 설치 목록
    2) 단계별 계측 — SHORTMAKER_PROFILE=1 일 때만 [PROFILE] 을 찍는다
    3) 탭 화면 캐시 — 한 번 만든 탭은 다시 만들어지지 않고, 글자·접힘 상태가 남는다
    4) 레이아웃(2단/3단)이 바뀌면 캐시를 버리고 다시 만든다
    5) 진행 기록 — 탭마다 따로 찍지 않고 하나의 버퍼를 함께 본다
    6) 창설정 저장·완성 목록 갱신·경계선 맞추기를 미루고 몰아서 한다
    7) 미리보기 — 설정 지문이 같으면 그렸던 그림을 다시 쓴다
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v147 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.4.8 · 문서 · 설치 목록")
    check("APP_VERSION = 1.4.8 이상", tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 8), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.4.8 이상", tuple(int(x) for x in bi.VERSION.split(".")) >= (1, 4, 8), bi.VERSION)
    check("README 에 v1.4.8", "v1.4.8" in text_of("README.md"))
    check("사용법에 v1.4.8", "v1.4.8" in text_of("사용법.txt"))
    check("맥_사용법에 v1.4.8", "v1.4.8" in text_of("맥_사용법.txt"))
    check("버전 이력에 v1.4.8", "v1.4.8" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.4.8.md").is_file())


# ================================================================ 2) 계측
def test_profile():
    section("2) 단계별 계측 — SHORTMAKER_PROFILE=1 일 때만")
    import subprocess
    run = subprocess.run(
        [sys.executable, "-c",
         "import os,sys;sys.path.insert(0,%r);"
         "os.environ['SHORTMAKER_PROFILE']='1';"
         "import importlib.machinery as m,importlib.util as u;"
         "l=m.SourceFileLoader('app',%r);s=u.spec_from_loader('app',l);"
         "mod=u.module_from_spec(s);l.exec_module(mod);"
         "p=mod.prof('시험');p.mark('첫단계');p.mark('둘째단계');p.done();"
         "print('ON',mod.PROFILE_ON)" % (str(HERE), str(HERE / "ShortsMaker.pyw"))],
        capture_output=True, text=True, timeout=300,
        env={**os.environ, "SHORTMAKER_NO_AUTOMODEL": "1"})
    out = run.stdout + run.stderr
    check("PROFILE_ON 이 켜짐", "ON True" in out, out[-300:])
    check("[PROFILE] 한 줄로 찍힘", "[PROFILE] 시험: 합계" in out, out[-300:])
    check("단계 이름이 함께 찍힘", "첫단계" in out and "둘째단계" in out, out[-300:])
    src = text_of("ShortsMaker.pyw")
    check("계측은 환경변수를 봅니다", 'os.environ.get("SHORTMAKER_PROFILE"' in src)
    check("set_mode 에 단계 표시", 'p.mark("stash")' in src and 'p.mark("show_view")' in src)
    check("_rebuild_mode_ui 에 단계 표시", 'p.mark("build_body")' in src)


# ================================================================ 3) 소스 표시
def test_source_markers():
    section("3) 소스 — 탭 화면 캐시 구조")
    src = text_of("ShortsMaker.pyw")
    for need, why in (("VIEW_ATTRS", "탭별 참조 목록"),
                      ("self._tab_views", "탭별 화면 dict"),
                      ("self._tab_hosts", "탭별 담는 틀"),
                      ("def _build_view", "탭 화면 한 번만 만들기"),
                      ("def _show_view", "탭 화면 붙였다 떼기"),
                      ("def _drop_view", "캐시 버리기"),
                      ("def _sync_log_to_view", "진행 기록 공유 버퍼"),
                      ("def _schedule_save_state", "창설정 저장 미루기"),
                      ("def _queue_refresh_finished", "완성 목록 갱신 미루기"),
                      ("def _queue_layout_preview", "<Configure> 몰아서"),
                      ("def _pv_settings_sig", "미리보기 설정 지문"),
                      ("def _pv_show_cached", "그렸던 그림 다시 쓰기")):
        check(f"{why} ({need})", need in src)
    check("탭마다 logbox 를 새로 만들지 않고 버퍼를 씀", "self._log_lines" in src)
    check("창을 닫을 때 미룬 저장을 먼저 씀", "_save_job" in src and "on_close" in src)


# ================================================================ 4) 실제 창
def _make_app(tab="shorts", layout="2"):
    """검사용 앱 — 묻는 창은 '아니오', 창설정은 임시 폴더"""
    import tkinter as tk
    import tests_v122 as base122
    mod = base122.mode_ui_shorts
    state = Path(tempfile.mkdtemp(prefix="sm148_state_")) / "창설정.json"
    old = mod.STATE_FILE
    mod.STATE_FILE = state
    state.write_text(json.dumps({"tab": tab, "layout": layout}), encoding="utf-8")
    for n in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, n, lambda *a, **k: False)
    try:
        old_root = tk._default_root
        if old_root is not None:
            old_root.destroy()
    except Exception:
        pass
    try:
        tk._default_root = None
    except Exception:
        pass
    root = tk.Tk()
    app = mod.App(root)
    return mod, root, app, old, state


def _pump(root, n=30):
    for _ in range(n):
        root.update()
        time.sleep(0.02)


def test_tab_cache():
    section("4) 실제 창 — 탭 화면은 한 번만 만들고 다시 쓰는가")
    try:
        import tkinter as tk
        tk.Tk  # noqa: B018
    except Exception as e:
        print(f"  (tkinter 가 없어 건너뜀: {e})")
        return
    try:
        mod, root, app, old_state, state = _make_app("shorts", "2")
    except Exception as e:
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    try:
        root.geometry("1440x900+0+0")
        _pump(root, 45)
        cmd0 = app.cmd
        body0 = app.body
        host0 = app._tab_hosts.get("shorts")
        check("쇼츠 탭 담는 틀이 있음", host0 is not None and host0.winfo_exists())
        app.cmd.insert("1.0", "12:00-12:30 시험 제목")
        _pump(root, 6)

        app.set_mode("land")
        _pump(root, 30)
        check("가로 탭도 담는 틀을 씀", app._tab_hosts.get("land") is not None)
        check("가로 탭에서 쇼츠 틀은 숨김", not app._tab_hosts["shorts"].winfo_manager())
        check("가로 탭 본문이 새 화면", app.body is not body0)
        app.set_mode("shorts")
        _pump(root, 30)
        check("쇼츠로 돌아오면 같은 위젯(다시 안 만듦)", app.cmd is cmd0, str(id(app.cmd)))
        check("쇼츠로 돌아오면 같은 본문", app.body is body0)
        check("적어 둔 제작 목록이 그대로", app.cmd.get("1.0", "end-1c").startswith("12:00-12:30"))
        check("쇼츠 틀만 보임", bool(app._tab_hosts["shorts"].winfo_manager())
              and not app._tab_hosts["land"].winfo_manager())

        # --- 두 번째부터는 위젯을 새로 만들지 않는다
        for tab in ("land", "thumb", "yt"):
            app.set_mode(tab)
            _pump(root, 20)          # 네 탭을 한 번씩 다 열어 둠 (첫 방문은 만드는 게 맞음)
        builds = []
        real = mod.App._build_body

        def counting(self, *a, **k):
            builds.append(self.mode)
            return real(self, *a, **k)

        mod.App._build_body = counting
        try:
            for _pass in range(2):
                for tab in ("shorts", "land", "thumb", "yt", "shorts"):
                    app.set_mode(tab)
                    _pump(root, 10)
        finally:
            mod.App._build_body = real
        check("이미 만든 탭으로 돌아갈 때는 본문을 다시 안 만듦", len(builds) == 0, str(builds))

        # --- 카드 접힘 상태가 남는가
        app.set_mode("shorts")
        _pump(root, 25)
        try:
            info = app._cards_ui.get("files", [{}])[0]
            key = "files"
            before = bool(info["body"].winfo_ismapped())
            app._toggle_card(key, 0)
            _pump(root, 8)
            folded = bool(app._cards_ui[key][0]["body"].winfo_ismapped())
            app.set_mode("land")
            _pump(root, 12)
            app.set_mode("shorts")
            _pump(root, 20)
            after = bool(app._cards_ui[key][0]["body"].winfo_ismapped())
            check("카드 접힘 상태가 탭을 오가도 그대로", after == folded,
                  f"{before} -> {folded} -> {after}")
        except Exception as e:
            check("카드 접힘 상태가 탭을 오가도 그대로", False, repr(e))

        # --- 진행 기록은 하나의 버퍼를 함께 본다
        app.log("시험 기록 — 탭을 바꿔도 보여야 합니다")
        _pump(root, 6)
        app.set_mode("land")
        _pump(root, 25)
        try:
            text_land = app.logbox.get("1.0", "end-1c")
        except Exception:
            text_land = ""
        check("다른 탭에서도 같은 진행 기록이 보임", "시험 기록" in text_land, text_land[-80:])
        app.clear_log()
        _pump(root, 6)
        check("기록 지우기도 모든 탭에 반영", "시험 기록" not in app.logbox.get("1.0", "end-1c"))

        # --- 레이아웃이 바뀌면 캐시를 버린다
        app.set_mode("shorts")
        _pump(root, 20)
        old_body = app.body
        app.layout = "3"
        app.v_layout.set("3")
        app._rebuild_ui()
        _pump(root, 35)
        check("레이아웃을 바꾸면 본문을 새로 만듦", app.body is not old_body)
        check("레이아웃을 바꾸면 탭 캐시가 하나만 남음", len(app._tab_views) == 1,
              str(sorted(app._tab_views)))
        check("바꾼 배치(3단)로 만들어짐", app.layout == "3" and app.cols
              and len(app.cols) == 3, str(sorted(app.cols)))

        # --- 창설정 저장은 미뤄 두었다가 닫을 때 반드시 씀
        app.set_mode("thumb")
        _pump(root, 12)
        check("탭을 바꾸면 저장을 예약해 둠", app._save_job is not None)
        try:
            saved_now = json.loads(state.read_text(encoding="utf-8")).get("tab")
        except Exception:
            saved_now = None
        check("바로 쓰지는 않음(미룸)", saved_now != "thumb", str(saved_now))
        app.on_close()
        try:
            saved = json.loads(state.read_text(encoding="utf-8")).get("tab")
        except Exception as e:
            saved = f"읽기 실패 {e}"
        check("창을 닫으면 지금 탭이 저장됨", saved == "thumb", str(saved))
    except Exception as e:
        import traceback
        check("탭 캐시 검사", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        try:
            mod.STATE_FILE = old_state
        except Exception:
            pass


def test_timers():
    section("5) 실제 창 — 저장·목록·경계선·미리보기 미루기")
    try:
        import tkinter as tk
        tk.Tk  # noqa: B018
    except Exception as e:
        print(f"  (tkinter 가 없어 건너뜀: {e})")
        return
    try:
        mod, root, app, old_state, state = _make_app("shorts", "2")
    except Exception as e:
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    try:
        root.geometry("1440x900+0+0")
        _pump(root, 45)

        # --- 완성 목록 갱신은 유튜브 탭에서만 예약
        app.set_mode("shorts")
        _pump(root, 20)
        check("쇼츠 탭에서는 완성 목록 갱신을 예약하지 않음", app._fin_job is None,
              str(app._fin_job))
        app.set_mode("yt")
        _pump(root, 8)
        check("유튜브 탭에서는 완성 목록 갱심을 예약", app._fin_job is not None)
        _pump(root, 40)
        check("예약한 갱신은 한 번 돌고 사라짐", app._fin_job is None)

        # --- <Configure> 몰아서: 다섯 번 불러도 실제로는 한 번만 실행
        calls = []
        real_run = mod.App._run_layout_preview

        def counting_run(self, force=False, redraw=True):
            calls.append(1)
            return real_run(self, force, redraw)

        mod.App._run_layout_preview = counting_run
        try:
            for _ in range(5):
                app._queue_layout_preview()
            _pump(root, 10)
        finally:
            mod.App._run_layout_preview = real_run
        check("연달아 불러도 실제로는 한 번만 실행", len(calls) == 1, str(len(calls)))
        check("몰아 둔 예약은 실행 뒤 사라짐", app._layout_job is None)

        # --- 미리보기 지문 — 설정이 바뀌면 달라진다
        app.set_mode("shorts")
        _pump(root, 25)
        sig1 = app._pv_settings_sig()
        app.v_title.set(not bool(app.v_title.get()))   # 제목 넣기 켜고 끄기
        _pump(root, 6)
        sig2 = app._pv_settings_sig()
        check("설정이 바뀌면 미리보기 지문도 바뀜", sig1 != sig2, f"{sig1} / {sig2}")

        # --- 그렸던 그림이 걸려 있으면 다시 그리지 않는다
        class FakeImg:
            pass
        class FakeLabel:
            image = None
        app._pv_last = {}
        check("그린 그림이 없으면 다시 그린다", app._pv_can_skip((sig2, 100, 100)) is False)
        fake = FakeImg()
        app._pv_last["shorts"] = {"sig": (sig2, 100, 100), "ssig": sig2, "img": fake}
        lab = FakeLabel()
        lab.image = fake
        app.pv_label = lab
        check("같은 지문이면 그렸던 그림을 그대로 씀", app._pv_can_skip((sig2, 100, 100)) is True)
        check("크기가 다르면 다시 그린다", app._pv_can_skip((sig2, 120, 100)) is False)
        check("탭별로 따로 기억함", "shorts" in app._pv_last and "land" not in app._pv_last)
    except Exception as e:
        import traceback
        check("미루기 검사", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        try:
            mod.STATE_FILE = old_state
        except Exception:
            pass


def main():
    prev.main()
    test_version_docs()
    test_profile()
    test_source_markers()
    test_tab_cache()
    test_timers()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL[-10:]:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
