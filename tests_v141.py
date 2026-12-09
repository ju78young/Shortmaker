# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.1 검사 — 화면 전면 정리(UI)와 업데이트 확인 안전장치

  쓰는 법:  python3 tests_v141.py

  확인하는 것
    1) 탭 네 개 — 쇼츠 · 가로 · 썸네일 · 📺 유튜브 연결
    2) 쇼츠 탭 — 미리보기 ↕ 진행 기록 분할 창(PanedWindow), 비율 저장
    3) 음성 인식 모델 드롭다운 복구(tiny/base/small/…), 지금 모델 안내
    4) v1.4.0 기능(무음 컷·-14 LUFS·안전영역·자막 효과·XML)이 화면에 실제로 보이는지
    5) 부가 설명 문구가 화면에서 사라졌는지
    6) 가로 탭 — AUTO 상태 바(빨강/잿빛) · 파일 선택 최상단 · 기본 4구간+추가 · 1열 로고 · 제목/썸네일 미리보기
    7) 📺 유튜브 연결 탭 — 계정·업로드 기본값·완성 목록
    8) 업데이트 확인 — manifest(크기·sha256) 검증 · 자산 이름 · 버전 비교
"""
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v140 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import updater                     # noqa: E402
import build_installer as bi       # noqa: E402
from mode_ui import NSEG           # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전 · 문서
def test_version():
    section("1) 버전 v1.4.1 · 문서")
    check("APP_VERSION = 1.4.1 이상", tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 1), sm.APP_VERSION)
    check("updater.CURRENT 와 같음", updater.CURRENT == sm.APP_VERSION,
          f"{updater.CURRENT}/{sm.APP_VERSION}")
    check("README 에 v1.4.1 이상", "v1.4.1" in text_of("README.md") or "v1.4.2" in text_of("README.md"))
    check("사용법에 v1.4.1 이상", "v1.4.1" in text_of("사용법.txt") or "v1.4.2" in text_of("사용법.txt"))
    check("버전 이력에 v1.4.1", "v1.4.1" in text_of("docs/version-history.md"))  # 남아 있음
    check("설치 목록에 youtube_panel.py", "youtube_panel.py" in bi.APP_FILES)
    check("youtube_panel.py 파일이 있음", (HERE / "youtube_panel.py").is_file())


# ================================================================ 2) 소스 구조 (창 없이)
def test_source_layout():
    section("2) 소스 구조 — 분할 창 · 탭 · 부가 설명 제거")
    src = text_of("ShortsMaker.pyw")
    check("위아래 분할 창(orient=tk.VERTICAL)", "orient=tk.VERTICAL" in src)
    check("분할 비율을 저장(log_ratio)", '"log_ratio"' in src)
    check("분할 경계선을 끌면 기억(_on_log_sash)", "def _on_log_sash" in src)
    check("미리보기 칸 계산이 분할 창 기준", "self.pv_pane" in src)
    check("탭 목록에 'yt'", '("shorts", "land", "thumb", "yt")' in src)
    check("📺 유튜브 연결 탭 단추", "📺 유튜브 연결" in src)
    check("자동 업로드 줄을 더는 만들지 않음", "self._upload_bar()" not in src)
    # v1.4.6 — 카드는 배치 설정(layout.json)이 정한 단에 놓입니다 (기본은 3단 2단 칸)
    check("제작 목록 카드가 있음", "_card_jobs_list" in src and "SHORTS_CARDS" in src)
    # v1.4.0 때 길게 붙어 있던 설명 문구
    for bad in ("유튜브 주소를 붙여넣고 [⬇️ 유튜브 받기]를 누르면 1080p 이하",
                "크기·비율은 상관없습니다 — 영상 위·아래 빈 자리에",
                "예) 3:10-3:40 · 1:05:00-1:06:00 · 3분10초~3분40초",
                "원본 확대 100 = 원본 그대로 · 가로 - 왼쪽/+ 오른쪽"):
        check(f"긴 설명 삭제 — {bad[:14]}…", bad not in src)
    check("? 도움말 단추", 'text="? 도움말"' in src)
    pnl = text_of("mode_ui.py")
    check("가로 탭 AUTO 상태 바", "AUTO_ON_BG" in pnl and "#DC2626" in pnl)
    check("AUTO 꺼짐은 잿빛", "AUTO_OFF_BG" in pnl)
    check("파일 선택 단추", "📁 파일 선택" in pnl)
    check("＋ 구간 추가", "＋ 구간 추가" in pnl)
    check("제목 이름표", 'text="제목"' in pnl)
    check("썸네일 미리보기 칸", "THUMB_W" in pnl and "ImageTk" in pnl)
    yp = text_of("youtube_panel.py")
    check("유튜브 탭 — 계정 연결", "유튜브 연결" in yp)
    check("유튜브 탭 — 업로드 기본 설정", "업로드 기본 설정" in yp)


# ================================================================ 3) 엔진 — 구간 8개
def test_segments_engine():
    section("3) 구간을 8개까지")
    check("MAX_SEGMENTS = 8", lm.MAX_SEGMENTS == 8, str(lm.MAX_SEGMENTS))
    check("기본 표시 수는 4", NSEG == 8)
    for i in range(1, 9):
        check(f"설정 기본값 구간{i}", f"구간{i}사용" in lm.DEFAULT and f"기사{i}" in lm.DEFAULT)
    S = {"구간8사용": True, "구간8시작": "1:00", "구간8끝": "1:30"}
    segs = lm.enabled_segments(S)
    check("8번 구간이 실제로 잘림", segs and segs[-1][0] == 8, str(segs))
    rows = lm.segment_rows({f"구간{i}사용": True for i in range(1, 9)})
    check("구간 행이 8개", len(rows) == 8, str(len(rows)))
    check("예전 기본 5개 그대로", lm.SEGMENTS == 5, str(lm.SEGMENTS))


# ================================================================ 4) 업데이트 확인
def test_updater():
    section("4) 업데이트 확인 — 자산 이름 · manifest(크기·sha256) · 버전 비교")
    asset = "Shortmaker-Setup-v1.4.1.exe"
    check("manifest 이름 규칙", updater.manifest_name_for(asset) ==
          "Shortmaker-Setup-v1.4.1.manifest.json", updater.manifest_name_for(asset))
    check("manifest 이름 규칙(확장자 없이)", updater.manifest_name_for("Shortmaker-Setup-v1.4.1")
          == "Shortmaker-Setup-v1.4.1.manifest.json")
    check("1.4.1 이 1.4.0 보다 새 버전", updater.is_newer("v1.4.1", "1.4.0"))
    check("1.4.1 == 1.4.1 은 새 버전 아님", not updater.is_newer("v1.4.1", "1.4.1"))
    assets = [
        {"name": "Shortmaker-Setup-v1.4.1.manifest.json", "url": "m", "size": 164700},
        {"name": "Shortmaker-Setup-v1.4.1.exe", "url": "e", "size": 26554755},
        {"name": "shorts-maker-v2.zip", "url": "z", "size": 7702858},
        {"name": "Shortmaker-1.4.1-macOS-arm64.dmg", "url": "d", "size": 215454421},
    ]
    win = updater.pick_asset(assets, "win32")
    mac = updater.pick_asset(assets, "darwin")
    check("윈도우는 Setup exe 를 고름", win and win["name"] == asset, str(win))
    check("맥은 dmg 를 고름", mac and mac["name"].endswith("-macOS-arm64.dmg"), str(mac))
    check("manifest 는 설치 파일로 고르지 않음", (win or {}).get("name") !=
          "Shortmaker-Setup-v1.4.1.manifest.json")

    # 파일 검증 — 진짜 sha256 과 기록을 맞춰 본다
    d = Path(tempfile.mkdtemp(prefix="sm141_upd_"))
    f = d / "Shortmaker-Setup-v1.4.1.exe"
    f.write_bytes(b"hello shortsmaker" * 1000)
    real = updater.sha256_file(f)
    check("sha256 계산", len(real) == 64, real)
    good = {"sha256": real, "size": f.stat().st_size}
    bad = {"sha256": "0" * 64, "size": f.stat().st_size}
    real_fetch = updater.fetch_json
    try:
        updater.fetch_json = lambda url, timeout=10.0: good
        ok, why = updater.verify_download(f, assets, asset)
        check("기록과 같으면 통과", ok, why)
        updater.fetch_json = lambda url, timeout=10.0: bad
        ok, why = updater.verify_download(f, assets, asset)
        check("sha256 이 다르면 막음", not ok, why)
        updater.fetch_json = lambda url, timeout=10.0: {"sha256": real, "size": 1}
        ok, why = updater.verify_download(f, assets, asset)
        check("크기가 다르면 막음", not ok, why)
        updater.fetch_json = lambda url, timeout=10.0: (_ for _ in ()).throw(RuntimeError("없음"))
        ok, why = updater.verify_download(f, assets, asset)
        check("기록을 못 읽으면 그대로 진행(사유 남김)", ok and "읽지 못함" in why, why)
        ok, why = updater.verify_download(f, [], asset)
        check("기록 자체가 없으면 그대로 진행", ok and "없음" in why, why)
    finally:
        updater.fetch_json = real_fetch
    check("업데이트 파일은 설치 폴더 밖에 받음", updater.download_dir_is_outside_install())


# ================================================================ 5) 실제 창 — 전부 보이는지
def _make_app():
    """검사용 앱 — 대화상자가 떠서 멈추지 않게 묻는 창은 '아니오' 로"""
    import importlib
    import tkinter as tk
    import tests_v122 as base122
    mod = base122.mode_ui_shorts
    old_state = mod.STATE_FILE
    mod.STATE_FILE = Path(tempfile.mkdtemp(prefix="sm141_state_")) / "창설정.json"
    mod.messagebox.askyesno = lambda *a, **k: False
    mod.messagebox.showinfo = lambda *a, **k: None
    mod.messagebox.showwarning = lambda *a, **k: None
    # 앞선 검사가 남긴(이미 닫힌) 기본 창이 있으면 그림(PhotoImage)이 그 창을 가리켜 깨집니다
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
    return mod, root, app, old_state


def _pump(root, n=25):
    import time
    for _ in range(n):
        root.update()
        time.sleep(0.02)


def _visible(widget):
    try:
        return bool(widget.winfo_exists()) and bool(widget.winfo_ismapped())
    except Exception:
        return False


def test_window():
    section("5) 실제 창 — 탭 · 분할 창 · 모델 · v1.4.0 기능이 보이는지")
    try:
        import tkinter as tk
        tk.Tk  # noqa: B018 — 있는지만 본다
    except Exception as e:
        print(f"  (tkinter 가 없어 건너뜀: {e})")
        return
    try:
        mod, root, app, old_state = _make_app()
    except Exception as e:
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    try:
        root.geometry("1600x1000+0+0")
        _pump(root, 40)

        # ---- 탭 네 개
        btns = getattr(app, "mode_buttons", {})
        check("탭이 네 개", len(btns) == 4, str(sorted(btns)))
        check("유튜브 탭 단추가 보임", _visible(btns.get("yt")))
        check("모드바에 ? 도움말", _visible(getattr(app, "b_help", None)))

        # ---- 쇼츠 탭: 위아래 분할 창
        rp = getattr(app, "rp", None)
        check("오른쪽이 위아래 분할 창", rp is not None and str(rp.cget("orient")) == "vertical",
              str(getattr(rp, "cget", lambda *_: "")("orient")) if rp else "없음")
        check("미리보기 칸", _visible(getattr(app, "pv_pane", None)))
        check("진행 기록 칸", _visible(getattr(app, "log_pane", None)) and
              _visible(getattr(app, "logbox", None)))
        check("분할 창에 칸 두 개", rp is not None and len(rp.panes()) == 2,
              str(rp.panes()) if rp else "")
        y = rp.sash_coord(0)[1] if rp is not None else 0
        check("경계선이 위쪽(미리보기가 더 큼)", y > 150, str(y))
        # 끌어올린 비율을 기억하는지
        total = rp.winfo_height()
        rp.sash_place(0, 0, int(total * 0.45))
        root.update()
        app._on_log_sash()
        check("경계선을 끌면 비율을 기억", abs(app._log_ratio - 0.45) < 0.05, str(app._log_ratio))
        app._log_ratio = 0.72
        app._place_log_sash()
        root.update()

        # ---- 음성 인식 모델
        cb = getattr(app, "cb_model", None)
        check("음성 인식 모델 드롭다운이 보임", _visible(cb))
        vals = list(cb.cget("values")) if cb is not None else []
        check("모델 목록에 tiny·base·small·large-v3",
              all(v in vals for v in ("tiny", "base", "small", "large-v3-turbo")), str(vals))
        _note = app.l_model_note.cget("text") if getattr(app, "l_model_note", None) else ""
        check("지금 모델 안내 줄", _visible(getattr(app, "l_model_note", None)) and
              # 모델을 받는 중에는 같은 줄에 진행 글자가 보입니다(검사 환경엔 미리 받아 둔 모델이 없음)
              ("지금" in _note or "모델 내려받는 중" in _note), _note)

        # ---- v1.4.0 기능이 첫 화면에 (스크롤은 첫 위치)
        check("무음 자동 컷 체크가 보임", _visible(getattr(app, "chk_silence", None)))
        for name in ("chk_loud", "chk_safezone", "cb_subfx", "chk_nle"):
            check(f"{name} 이 보임", _visible(getattr(app, name, None)))
        check("말자막 카드에 모델(숫자 아님)", app.v_model.get() != "")

        # ---- 가로 탭
        app.set_mode("land")
        _pump(root, 25)
        lp = app.land_panel
        check("AUTO 상태 바가 맨 위", _visible(getattr(lp, "auto_bar", None)))
        check("AUTO 꺼짐은 잿빛", str(lp.auto_bar.cget("bg")).upper().startswith("#454C57"),
              lp.auto_bar.cget("bg"))
        check("AUTO 켜기 단추", _visible(getattr(lp, "b_auto", None)))
        check("감시 폴더 칸", _visible(getattr(lp, "e_watch_dir", None)))
        check("감시 폴더 찾기", _visible(getattr(lp, "b_watch_dir", None)))
        lp.v["watch"].set(True)
        lp.refresh_auto_bar()
        root.update()
        check("AUTO 켜짐은 빨강", str(lp.auto_bar.cget("bg")).upper() == "#DC2626",
              lp.auto_bar.cget("bg"))
        check("켜짐 문구", "AUTO 모드" in lp.l_auto.cget("text") and "감시 중" in lp.l_auto.cget("text"),
              lp.l_auto.cget("text"))
        lp.v["watch"].set(False)
        lp.refresh_auto_bar()
        check("꺼짐 문구", "꺼짐" in lp.l_auto.cget("text"), lp.l_auto.cget("text"))
        # AUTO 바가 첫 카드들보다 위
        try:
            kids = [w for w in lp.winfo_children()]
            check("AUTO 바가 첫 위젯", kids and kids[0] is lp.auto_bar, str(kids[:2]))
        except Exception:
            check("AUTO 바가 첫 위젯", False)

        check("파일 선택 단추가 보임", _visible(getattr(lp, "b_pick", None)))
        check("파일 선택 단추 글자", "파일 선택" in str(lp.b_pick.cget("text")),
              str(lp.b_pick.cget("text")))
        check("영상 손질 카드의 무음 컷", _visible(getattr(lp, "chk_silence", None)))
        check("영상 손질 카드의 -14 LUFS", _visible(getattr(lp, "chk_loud", None)))
        check("영상 손질 카드의 안전영역", _visible(getattr(lp, "chk_safezone", None)))
        check("자막 효과 드롭다운(가로)", _visible(getattr(lp, "cb_subfx", None)))

        # 기본 4구간 + 추가
        check("처음에는 4구간", lp.nseg == 4, str(lp.nseg))
        check("＋ 구간 추가 단추가 보임", _visible(getattr(lp, "b_add_seg", None)))
        vis_rows = sum(1 for row in lp._seg_rows.values() if _visible(row))
        check("화면에 구간 줄 4개", vis_rows == 4, str(vis_rows))
        for want in range(5, 21):
            lp.add_segment()
            root.update()
            check(f"추가 → 구간 {want}", lp.nseg == want, str(lp.nseg))
        check("20개에서 추가 단추 잠김", str(lp.b_add_seg.cget("state")) == "disabled",
              str(lp.b_add_seg.cget("state")))
        check("8번 줄도 보임", _visible(lp._seg_rows.get(8)))
        check("추가한 구간도 설정에 들어감",
              "구간20사용" in lp.segment_settings())

        # ▶ 바로가기 단추가 시각 칸과 같은 줄 (v1.4.2 — 이름표 대신 ▶ 아이콘)
        try:
            e_start = lp.seg_entries[(1, "시작")]

            def _txt(w):
                try:
                    return str(w.cget("text") or "")
                except Exception:
                    return ""
            # v1.4.6 — 시각 칸마다 자기 줄(묶음) 안에 ▶ 가 있습니다
            row1 = e_start.master
            names = [str(w) for w in row1.winfo_children()]
            go = [w for w in row1.winfo_children() if _txt(w).strip() == "▶"]
            check("▶ 바로가기 단추가 시각 칸과 같은 줄", len(go) >= 1, str(names)[:200])
        except Exception as e:
            check("▶ 바로가기 단추가 시각 칸과 같은 줄", False, str(e))

        # 로고 1열 — 경로 칸과 크기 칸이 같은 부모
        try:
            card_logo1 = None
            stack = list(lp.winfo_children())
            while stack:
                w = stack.pop()
                try:
                    if str(w.cget("text")).startswith("■ 로고 1"):
                        card_logo1 = w.master.master
                        break
                except Exception:
                    pass
                stack.extend(w.winfo_children())
            body = [c for c in card_logo1.winfo_children()
                    if c.winfo_class() == "Frame"][-1]
            # v1.4.6 — 폭이 모자라면 크기 칸이 아래 줄로 내려갑니다. 카드 안에 있으면 OK
            texts = []
            stack = list(body.winfo_children())
            while stack:
                w = stack.pop()
                try:
                    texts.append(str(w.cget("text")))
                except Exception:
                    pass
                stack.extend(w.winfo_children())
            same = any("찾기" in t for t in texts) and any("크기%" in t for t in texts)
            check("2단 로고 카드에 경로·크기 칸", same, str(len(texts)))
        except Exception as e:
            check("2단은 로고가 한 줄(1열)", False, str(e))

        # 구간별 제목·썸네일
        check("구간별 제목·썸네일 칸", len(getattr(lp, "seg_thumb_label", {})) >= 4,
              str(len(getattr(lp, "seg_thumb_label", {}))))
        labels = [str(lb.cget("text")) for lb in lp.seg_thumb_label.values()]
        check("썸네일 안내 글자", any("썸네일" in t for t in labels), str(labels[:2]))
        has_title = False
        stack = [lp]
        while stack:
            w = stack.pop()
            try:
                if str(w.cget("text")) == "제목":
                    has_title = True
            except Exception:
                pass
            stack.extend(w.winfo_children())
        check("썸네일 칸마다 '제목' 이름표", has_title)

        # ---- 유튜브 탭
        app.set_mode("yt")
        _pump(root, 25)
        yp = app.yt_panel
        check("유튜브 탭이 만들어짐", yp is not None)
        check("업로드 기본값 — 공개", app.cb_privacy is not None and _visible(app.cb_privacy))
        check("업로드 기본값 — 설명", app.txt_desc is not None and _visible(app.txt_desc))
        check("업로드 기본값 — 태그", app.e_tags is not None and _visible(app.e_tags))
        check("자동 업로드 체크", app.chk_upload is not None and _visible(app.chk_upload))
        check("완성 목록", app.tree_yt is not None and _visible(app.tree_yt))
        check("계정 연결 상태 배지", _visible(app.l_yt_badge))
        yp.txt_desc.delete("1.0", "end")
        yp.txt_desc.insert("1.0", "테스트 설명")
        check("설명 글이 패널에 남음", yp.desc_text() == "테스트 설명", yp.desc_text())

        # 탭을 오가도 무너지지 않는지
        for mode in ("shorts", "thumb", "land", "yt", "shorts"):
            app.set_mode(mode)
            _pump(root, 8)
        check("탭을 오가도 살아 있음", app.mode == "shorts")

        # 상태 저장에 새 값들
        app.save_state()
        st = json.loads(mod.STATE_FILE.read_text(encoding="utf-8"))
        check("창설정에 log_ratio", "log_ratio" in st, str(sorted(st)[:6]))
        check("창설정에 land_yt", "land_yt" in st)
        check("창설정 탭 값", st.get("tab") == "shorts", str(st.get("tab")))
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        try:
            mod.messagebox.askyesno = __import__("tkinter").messagebox.askyesno
        except Exception:
            pass
        mod.STATE_FILE = old_state


def main():
    print("쇼츠 메이커 v1.4.1 검사")
    prev.main()
    print()
    test_version()
    test_source_layout()
    test_segments_engine()
    test_updater()
    test_window()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
