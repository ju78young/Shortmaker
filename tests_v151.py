# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.1 검사 — 맥 SSL·휠 스크롤 · 여유 프레임 없앰 · 첫 구간 오프닝 규칙 ·
썸네일 2줄/글꼴 · 원본 영상 파일 이름

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v151.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.1 · 문서 · 설정.ini 새 키 · 설치 목록(net_ssl·scroll_util) · 맥 spec certifi
    2) 맥 https 인증서 — certifi → 시스템 CA 차례 · context 한 번만 · urlopen 에 context
    3) 휠/트랙패드 — 맥 ±1 · 윈도우 ±120 · 리눅스 Button-4/5 · 마우스 아래 칸 찾기
    4) 여유 15프레임 삭제 — 매칭 경계에 정확히 자름
    5) 첫 구간 오프닝 규칙 — 조건 3개(최소 시각·선행 문구·시작 인사) 조합
    6) 규칙 화면(체크박스 3개·칸) · 설정 저장/읽기
    7) 썸네일 — 제목 1줄·2줄 따로 · 두 줄 함께 크기 맞춤 · 기본 글꼴 주아체
    8) 원본 영상 — 고른 파일 이름이 크게(경로만 보이던 문제)
    9) 화면 사진 (shots_v151)
"""
import os
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v150 as prev          # noqa: E402
import tests_v149 as t149          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import thumbnail_maker as tm       # noqa: E402
import net_ssl                     # noqa: E402
import scroll_util                 # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


NEW_KEYS = ("첫구간규칙", "첫구간최소사용", "첫구간최소시각",
            "첫구간시보사용", "첫구간시보", "첫구간멘트사용", "첫구간멘트")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.1 · 문서 · 설정.ini 새 키 · 설치 목록")
    check("APP_VERSION = 1.5.1 이상",
          sm.APP_VERSION in ("1.5.1", "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.1 이상",
          bi.VERSION in ("1.5.1", "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.1", "v1.5.1" in text_of("README.md"))
    check("사용법에 v1.5.1", "v1.5.1" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.1", "v1.5.1" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.1", "| v1.5.1 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.1.md").is_file())
    check("릴리즈 노트에 xattr·codesign 안내",
          "xattr -cr" in text_of("docs/release-notes-v1.5.1.md"))
    ini = text_of("설정.ini")
    miss = [k for k in NEW_KEYS if f"{k} =" not in ini]
    check("설정.ini 에 오프닝 규칙 키 7개", not miss, miss)
    miss = [k for k in NEW_KEYS if f"{k} =" not in sm.DEFAULT_INI]
    check("기본 설정(DEFAULT_INI)에 같은 키 7개", not miss, miss)
    check("설정.ini 기본 최소 시각 1:05", "첫구간최소시각 = 1:05" in ini)
    check("설치 목록에 net_ssl.py", "net_ssl.py" in bi.APP_FILES)
    check("설치 목록에 scroll_util.py", "scroll_util.py" in bi.APP_FILES)
    spec = text_of("ShortsMaker-mac.spec")
    check("맥 spec — certifi 를 묶음", '"certifi"' in spec)
    check("맥 spec — cacert.pem data 추가", "cacert.pem" in spec or "certifi.where()" in spec)
    check("맥 spec — requests 묶음", '"requests"' in spec)
    check("맥 spec — net_ssl·scroll_util hiddenimports",
          '"net_ssl", "scroll_util"' in spec, spec.count("net_ssl"))


# ================================================================ 2) 맥 https 인증서
def test_ssl_cert():
    section("2) 맥 https 인증서 — certifi → 시스템 CA · context 한 번 · urlopen")
    net_ssl.reset()
    ca = net_ssl.certifi_ca()
    check("certifi 의 cacert.pem 을 찾음", bool(ca) and Path(ca).is_file(), ca)
    net_ssl.reset()
    ctx = net_ssl.ssl_context()
    check("SSLContext 를 만듦", ctx is not None, net_ssl.context_info())
    check("context 는 한 번만 만듦", net_ssl.context_info()["made"] == 1,
          net_ssl.context_info())
    check("같은 context 를 다시 씀", net_ssl.ssl_context() is ctx)
    check("CA 출처를 남김", bool(net_ssl.context_info()["source"]),
          net_ssl.context_info())

    # certifi 가 없을 때 → 시스템 CA 파일로
    real_certifi, real_files = net_ssl.certifi_ca, net_ssl.SYSTEM_CA_FILES
    tmp = Path(tempfile.mkdtemp(prefix="sm151_ca_"))
    fake = tmp / "cert.pem"
    fake.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
                    encoding="utf-8")
    try:
        net_ssl.certifi_ca = lambda: ""
        net_ssl.SYSTEM_CA_FILES = (str(tmp / "없는파일.pem"), str(fake))
        check("certifi 가 없으면 시스템 CA 차례", net_ssl.ca_file() == str(fake), net_ssl.ca_file())
        net_ssl.SYSTEM_CA_FILES = (str(tmp / "없는파일.pem"),)
        check("아무것도 없으면 빈 값", net_ssl.ca_file() == "", net_ssl.ca_file())
    finally:
        net_ssl.certifi_ca, net_ssl.SYSTEM_CA_FILES = real_certifi, real_files

    # urlopen 에 context 를 붙이는지
    seen = {}

    def fake_urlopen(url, data=None, timeout=None, **kw):
        seen.update({"url": url, "timeout": timeout, "kw": kw})
        return "res"

    real_open = net_ssl.urllib.request.urlopen
    net_ssl.urllib.request.urlopen = fake_urlopen
    try:
        net_ssl.reset()
        got = net_ssl.urlopen("https://api.github.com/x", timeout=7.0)
        check("urlopen 이 결과를 돌려줌", got == "res")
        check("urlopen 에 context 를 넘김", isinstance(seen["kw"].get("context"), object)
              and seen["kw"].get("context") is not None, list(seen["kw"]))
        check("timeout 을 그대로 넘김", seen["timeout"] == 7.0, seen["timeout"])
    finally:
        net_ssl.urllib.request.urlopen = real_open
        net_ssl.reset()

    # 환경변수 (huggingface_hub·requests 도 같은 CA)
    old = {k: os.environ.pop(k, None) for k in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
                                                "CURL_CA_BUNDLE")}
    try:
        got = net_ssl.install_env()
        check("install_env 가 CA 경로를 정함", bool(got), got)
        check("SSL_CERT_FILE 을 채움", os.environ.get("SSL_CERT_FILE") == got)
        check("REQUESTS_CA_BUNDLE 도 채움", os.environ.get("REQUESTS_CA_BUNDLE") == got)
        os.environ["SSL_CERT_FILE"] = "/이미/정한/값"
        net_ssl.install_env()
        check("이미 정한 환경변수는 건드리지 않음",
              os.environ.get("SSL_CERT_FILE") == "/이미/정한/값", os.environ.get("SSL_CERT_FILE"))
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # 사용자가 본 실제 오류 문구
    err = OSError("<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
                  "unable to get local issuer certificate (_ssl.c:1006)>")
    msg = net_ssl.describe_error(err)
    check("인증서 오류를 쉬운 말로", "인증서" in msg and "releases/latest" in msg, msg[:120])
    check("다른 오류는 건드리지 않음", net_ssl.describe_error(OSError("timeout")) == "")
    check("맥 안내(certifi 설치)", "certifi" in net_ssl.mac_hint() or
          not sys.platform.startswith("darwin"), net_ssl.mac_hint())

    upd = text_of("updater.py")
    check("updater 가 net_ssl 을 씀", "import net_ssl" in upd and "net_ssl.urlopen" in upd)
    check("updater 에 맨 urlopen 이 남지 않음",
          "urllib.request.urlopen(" not in upd.replace("urllib.request.urlopen =", ""),
          upd.count("urllib.request.urlopen"))
    check("updater.error_text 가 인증서 안내", "인증서" in __import__("updater").error_text(err))
    lic = text_of("license_manager.py")
    check("license_manager 도 net_ssl 을 씀", "net_ssl" in lic and "opener(req" in lic)
    bs = text_of("bootstrap.py")
    check("bootstrap(ffmpeg 받기)도 net_ssl", "net_ssl.urlretrieve" in bs)
    shm = text_of("shorts_maker.py")
    check("프로그램이 시작할 때 CA 환경변수 설정", "install_env()" in shm)


# ================================================================ 3) 휠 스크롤
def _wheel(delta=0, num=None):
    return types.SimpleNamespace(delta=delta, num=num)


def test_wheel():
    section("3) 휠/트랙패드 스크롤 — 맥·윈도우·리눅스")
    check("맥 delta +1 → 위로 1칸", scroll_util.wheel_units(_wheel(1), "darwin") == -1,
          scroll_util.wheel_units(_wheel(1), "darwin"))
    check("맥 delta -1 → 아래로 1칸", scroll_util.wheel_units(_wheel(-1), "darwin") == 1)
    check("맥 delta -3 → 아래로 1칸", scroll_util.wheel_units(_wheel(-3), "darwin") == 1)
    check("맥 큰 delta(-12) → 여러 칸", scroll_util.wheel_units(_wheel(-12), "darwin") >= 2,
          scroll_util.wheel_units(_wheel(-12), "darwin"))
    check("맥 delta 0 → 그대로", scroll_util.wheel_units(_wheel(0), "darwin") == 0)
    check("윈도우 +120 → 위로 1칸", scroll_util.wheel_units(_wheel(120), "win32") == -1)
    check("윈도우 -120 → 아래로 1칸", scroll_util.wheel_units(_wheel(-120), "win32") == 1)
    check("윈도우 -240 → 아래로 2칸", scroll_util.wheel_units(_wheel(-240), "win32") == 2)
    check("윈도우 delta 0 → 그대로", scroll_util.wheel_units(_wheel(0), "win32") == 0)
    check("리눅스 Button-4 → 위로", scroll_util.wheel_units(_wheel(0, 4)) == -1)
    check("리눅스 Button-5 → 아래로", scroll_util.wheel_units(_wheel(0, 5)) == 1)

    # 예전 코드의 버그 재현: 맥에서 int(-delta/120) 는 0
    check("맥 ±1 은 예전 계산이면 0 (고친 이유)", int(-1 / 120) == 0)

    class FakeCanvas:
        def __init__(self, first=0.1, last=0.5):
            self.first, self.last, self.calls = first, last, []

        def yview(self):
            return (self.first, self.last)

        def yview_scroll(self, step, unit):
            self.calls.append((step, unit))

    c = FakeCanvas()
    check("칸을 내림", scroll_util.scroll_canvas(c, 1) is True and c.calls == [(1, "units")], c.calls)
    check("스크롤할 것이 없으면 안 움직임",
          scroll_util.scroll_canvas(FakeCanvas(0.0, 1.0), 1) is False)
    check("0칸이면 안 움직임", scroll_util.scroll_canvas(c, 0) is False)

    # 마우스 아래 위젯 → 위로 올라가 스크롤 칸 찾기
    class FakeWidget:
        def __init__(self, cls="Frame", master=None):
            self.cls, self.master = cls, master

        def winfo_class(self):
            return self.cls

    cv = FakeCanvas()
    inner = FakeWidget("Frame")
    scroll_util.mark(cv, cv)
    scroll_util.mark(inner, cv)
    label = FakeWidget("Label", inner)
    check("안쪽 위젯 → 칸을 찾음", scroll_util.scroll_target_of(label) is cv)

    class FakeEvent:
        def __init__(self, w, delta=-1, num=None):
            self.widget, self.x_root, self.y_root = w, 10, 10
            self.delta, self.num = delta, num

    class FakeRoot:
        def __init__(self, under):
            self.under, self.bound = under, []

        def winfo_containing(self, x, y):
            return self.under

        def bind_all(self, seq, fn, add=None):
            self.bound.append(seq)

    root = FakeRoot(label)
    router = scroll_util.WheelRouter(root, platform="darwin").install()
    check("창 하나에 휠을 검", set(router.SEQUENCES) <= set(root.bound), root.bound)
    check("마우스 아래 칸을 내림", router.on_wheel(FakeEvent(label, -1)) == "break", cv.calls)
    check("한 칸 내려감", cv.calls[-1] == (1, "units"), cv.calls)
    txt = FakeWidget("Text", inner)
    root2 = FakeRoot(txt)
    router2 = scroll_util.WheelRouter(root2, platform="darwin").install()
    check("글상자 위에서는 가로채지 않음", router2.on_wheel(FakeEvent(txt, -1)) is None)
    outside = FakeWidget("Frame")
    root3 = FakeRoot(outside)
    check("스크롤 칸 밖에서는 아무것도 안 함",
          scroll_util.WheelRouter(root3).on_wheel(FakeEvent(outside, -1)) is None)

    # 실제 화면 코드
    app_src = text_of("ShortsMaker.pyw")
    check("예전 맥 버그 계산이 사라짐", "int(-e.delta / 120)" not in app_src)
    check("_scroll_canvas 가 wheel_units 를 씀", "scroll_util.wheel_units(event)" in app_src)
    check("앱이 WheelRouter 를 검", "WheelRouter(root).install()" in app_src)
    check("스크롤 칸에 표시를 남김", "scroll_util.mark(canvas, canvas)" in app_src)
    check("자막 편집 창도 맥 휠 대응",
          "scroll_util.mark(self.canvas, self.canvas)" in app_src)
    lay = text_of("layout_editor.py")
    check("배치 편집 창도 맥 휠 대응", "scroll_util" in lay and "wheel" not in lay.split(
        "scroll_util")[0][-40:])
    # 실제 화면 — 휠을 돌리면 칸이 내려가는지 (Xvfb)
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 휠 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_wh_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1180x700+0+0")
        t149._pump(root, 60)
        check("앱이 휠 라우터를 검", getattr(app, "_wheel", None) is not None
              and app._wheel.installed is True)
        c = getattr(app, "lcanvas", None)
        check("왼쪽 칸 캔버스가 있음", c is not None)
        if c is not None:
            c.update_idletasks()
            first0 = c.yview()[0]
            target = None
            for w in app.left.winfo_children():
                for ch in w.winfo_children():
                    if ch.winfo_class() in ("Label", "Frame"):
                        target = ch
                        break
                if target is not None:
                    break
            target = target or app.left
            target.event_generate("<MouseWheel>", delta=-120, x=5, y=5)
            t149._pump(root, 15)
            moved = c.yview()[0] > first0 + 1e-6
            if not moved:
                # 3단에서도 스크롤할 것이 없으면(내용이 짧음) 위 이벤트를 칸에 직접
                c.event_generate("<MouseWheel>", delta=-120, x=5, y=5)
                t149._pump(root, 15)
                moved = c.yview()[0] > first0 + 1e-6
            check("휠을 돌리면 칸이 내려감", moved, (first0, c.yview()))
            first1 = c.yview()[0]
            target.event_generate("<MouseWheel>", delta=120, x=5, y=5)
            t149._pump(root, 15)
            check("위로 돌리면 올라감", c.yview()[0] < first1 + 1e-6, (first1, c.yview()))
    except Exception as e:
        import traceback
        check("휠 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 4) 여유 프레임 삭제
def test_no_frame_pad():
    section("4) ±15프레임 여유 삭제 — 매칭 경계에 정확히")
    check("FRAME_PAD = 0", art.FRAME_PAD == 0, art.FRAME_PAD)
    check("frame_pad_seconds 기본 0", abs(art.frame_pad_seconds(30) - 0.0) < 1e-9)
    check("프레임을 주면 계산은 그대로", abs(art.frame_pad_seconds(30, 15) - 0.5) < 1e-9)
    words = [(10.0, 10.4, "여러분"), (10.4, 10.8, "안녕하십니까"),
             (11.0, 11.4, "기장군이"), (11.4, 11.8, "해안도로"),
             (12.0, 12.4, "야간"), (12.4, 12.8, "통제"),
             (40.0, 40.4, "지금까지"), (40.4, 40.9, "홍길동이었습니다")]
    found = art.match_articles([(1, "여러분 안녕하십니까\n지금까지 홍길동이었습니다")], words,
                               total=60.0)
    f = found[0]
    check("찾음", f.get("찾음") is True, f.get("이유"))
    check("시작이 첫 낱말 자리(앞으로 안 당김)", abs(float(f["start"]) - 10.0) <= 0.05,
          f["start"])
    check("끝이 마지막 낱말 자리(뒤로 안 늘림)", abs(float(f["end"]) - 40.9) <= 0.6, f["end"])
    src = text_of("article_segments.py")
    check("코드에 'pad_frames 가 있을 때만' 여유", "if pad_frames else 0.0" in src, src.count("pad"))


# ================================================================ 5) 오프닝 규칙 엔진
def opening_words():
    """광고 → 시보('현재시간을 알려드립니다') → 인사 → 기사 순서의 가짜 받아쓰기"""
    rows = [(5.0, 5.5, "광고입니다"), (5.5, 6.0, "잠시"), (6.0, 6.5, "후"),
            (66.0, 66.6, "현재시간을"), (66.6, 67.2, "알려드립니다"),
            (69.0, 69.5, "여러분"), (69.5, 70.3, "안녕하십니까"),
            (72.0, 72.4, "기장군이"), (72.4, 72.8, "해안도로"),
            (73.0, 73.4, "야간"), (73.4, 73.8, "통제를"),
            (74.0, 74.4, "늘립니다"), (74.4, 75.0, "다음달부터"),
            (100.0, 104.0, "지금까지"), (104.0, 105.0, "홍길동이었습니다")]
    return [(float(a), float(b), t) for a, b, t in rows]


def test_opening_engine():
    section("5) 첫 구간 오프닝 규칙 — 조건 3개 조합")
    check("기본 최소 시각 1:05 = 65초", abs(art.OPENING_MIN - 65.0) < 1e-9)
    check("parse 1:05 → 65초", abs(art.parse_clock("1:05") - 65.0) < 1e-9, art.parse_clock("1:05"))
    check("parse 0:50 → 50초", abs(art.parse_clock("0:50") - 50.0) < 1e-9)
    check("parse 1:02:03 → 3723초", abs(art.parse_clock("1:02:03") - 3723.0) < 1e-9,
          art.parse_clock("1:02:03"))
    check("parse 65 → 65초", abs(art.parse_clock("65") - 65.0) < 1e-9)
    check("parse 빈 값 → 기본", abs(art.parse_clock("", 65) - 65.0) < 1e-9)
    check("parse 이상한 값 → 기본", abs(art.parse_clock("abc", 65) - 65.0) < 1e-9)
    check("clock 65 → 1:05", art.clock(65) == "1:05", art.clock(65))
    check("clock 5 → 0:05", art.clock(5) == "0:05", art.clock(5))

    v = art.phrase_variants("현재시각을 알려드립니다")
    check("시각 ↔ 시간 변형을 만듦",
          any("현재시간" in x for x in v) and any("현재시각" in x for x in v), v)
    check("변형 목록은 중복 없음", len(v) == len(set(v)), v)

    words = opening_words()
    got = art.find_opening(words)          # 기본: 세 조건 모두 켜짐
    check("기본 조건으로 찾음", got.get("찾음") is True, got)
    check("시작 인사 자리에서 시작", abs(float(got["start"]) - (69.0 - art.OPENING_LEAD)) < 0.05,
          got["start"])
    check("시보를 '현재시간…'으로도 알아봄", got.get("시보일치", 0) > 0.3, got.get("시보일치"))
    check("어디 = 선행 문구 다음 시작 인사", "시작 인사" in (got.get("어디") or ""), got.get("어디"))
    check("규칙 3개를 남김", len(got.get("규칙") or []) == 3, got.get("규칙"))

    # ①만 켬 → 최소 시각
    got = art.find_opening(words, use_cue=False, use_greet=False, use_min=True, min_start="1:05")
    check("최소 시각만 켜면 65초", got.get("찾음") is True and abs(float(got["start"]) - 64.75) < 0.05,
          got)
    check("어디 = 최소 시작 시각", got.get("어디") == "최소 시작 시각", got.get("어디"))

    # ②+③ (최소 끔)
    got = art.find_opening(words, use_min=False)
    check("최소를 꺼도 시보·인사로 찾음", got.get("찾음") is True
          and abs(float(got["start"]) - 68.75) < 0.05, got.get("start"))

    # ②만 (③ 끔) → 시보 직후 첫 발화
    got = art.find_opening(words, use_greet=False)
    check("인사를 꺼도 시보 직후에서 시작", got.get("찾음") is True
          and abs(float(got["start"]) - 68.75) < 0.05, got.get("start"))

    # ③만 (② 끔) → 인사 지점 (65초 이후)
    got = art.find_opening(words, use_cue=False)
    check("선행 문구를 꺼도 인사 지점", got.get("찾음") is True
          and abs(float(got["start"]) - 68.75) < 0.05, got.get("start"))

    # 시보가 65초보다 앞 → ①이 걸러 냄
    early = [(10.0, 10.5, "현재시각을"), (10.5, 11.0, "알려드립니다"),
             (12.0, 12.5, "여러분"), (12.5, 13.0, "안녕하십니까")]
    got = art.find_opening([(float(a), float(b), t) for a, b, t in early])
    check("최소 시각 앞의 시보는 건너뜀", got.get("찾음") is False, got)
    got = art.find_opening([(float(a), float(b), t) for a, b, t in early],
                           use_min=False, start_hint=0.0)
    check("최소를 끄면 그 시보를 씀", got.get("찾음") is True
          and abs(float(got["start"]) - (12.0 - art.OPENING_LEAD)) < 0.06, got.get("start"))

    # 아무 조건도 안 켬
    got = art.find_opening(words, use_cue=False, use_greet=False, use_min=False)
    check("조건이 없으면 바꾸지 않음", got.get("찾음") is False
          and "조건" in (got.get("이유") or ""), got)

    # 문구가 영상에 없음
    none = [(1.0, 1.5, "다른말입니다"), (2.0, 2.5, "또다른말")]
    got = art.find_opening([(float(a), float(b), t) for a, b, t in none])
    check("문구를 못 찾으면 이유를 남김", got.get("찾음") is False
          and "찾지 못했습니다" in (got.get("이유") or ""), got.get("이유"))

    # 영상에 음성이 없음
    check("음성이 없으면 이유", art.find_opening([]).get("찾음") is False)

    # 찾은 구간에 적용 — 1번만 바뀌고 2번은 그대로
    found = [{"no": 1, "찾음": True, "start": 74.0, "end": 100.0, "제목": "가"},
             {"no": 2, "찾음": True, "start": 110.0, "end": 140.0, "제목": "나"}]
    rows, op = art.apply_opening_rule(found, words)
    check("적용됨", op.get("적용") is True, op)
    check("1번 시작이 인사 자리로", abs(float(rows[0]["start"]) - 68.75) < 0.05, rows[0]["start"])
    check("2번은 그대로", abs(float(rows[1]["start"]) - 110.0) < 1e-6)
    check("규칙전시작을 남김", abs(float(rows[0].get("규칙전시작")) - 74.0) < 1e-6,
          rows[0].get("규칙전시작"))
    check("첫구간규칙 설명", "시작 인사" in str(rows[0].get("첫구간규칙")),
          rows[0].get("첫구간규칙"))

    # 최소 시각만 — 이미 뒤에 있으면 그대로
    rows2, op2 = art.apply_opening_rule(
        [{"no": 1, "찾음": True, "start": 90.0, "end": 130.0}], words,
        use_cue=False, use_greet=False, use_min=True, min_start="1:05")
    check("이미 뒤면 그대로 둠", op2.get("적용") is False
          and abs(float(rows2[0]["start"]) - 90.0) < 1e-6, op2)

    # 1번이 없으면 2번을 당기지 않음
    rows4, op4 = art.apply_opening_rule(
        [{"no": 2, "찾음": True, "start": 80.0, "end": 110.0}], words)
    check("1번이 없으면 적용 안 함", op4.get("적용") is False
          and abs(float(rows4[0]["start"]) - 80.0) < 1e-6, op4)

    # 규칙 자리가 구간 끝보다 뒤면 적용 안 함
    rows3, op3 = art.apply_opening_rule(
        [{"no": 1, "찾음": True, "start": 60.0, "end": 69.0}], words)
    check("끝보다 뒤면 적용 안 함", op3.get("적용") is False, op3)

    # 진행 기록 한 줄 — 패치로 구간 시각이 0.1초 단위(fmt_clock_fine)로 바뀌었습니다.
    line = lm.opening_report_line(op)
    check("진행 기록에 규칙·자리", "오프닝 규칙" in line
          and lm.fmt_clock_fine(op.get("start")) in line, line)
    check("건너뜀도 한 줄", "건너뜀" in lm.opening_report_line({"찾음": False, "이유": "없음"}))

    # 설정 읽기 (기본값·끄기)
    cfg = lm.analysis_config({})
    check("기본 규칙 켜짐", cfg["첫구간규칙"] is True)
    check("기본 최소 시각 65초", abs(cfg["첫구간최소시각"] - 65.0) < 1e-6, cfg["첫구간최소시각"])
    check("기본 선행 문구", cfg["첫구간시보"] == art.OPENING_CUE, cfg["첫구간시보"])
    check("기본 시작 인사", cfg["첫구간멘트"] == art.OPENING_GREET, cfg["첫구간멘트"])
    check("세 조건 기본 켜짐", (cfg["첫구간최소사용"], cfg["첫구간시보사용"],
                              cfg["첫구간멘트사용"]) == (True, True, True))
    off = lm.analysis_config({"첫구간규칙": "아니오", "첫구간최소사용": "아니오",
                              "첫구간시보사용": "아니오", "첫구간멘트사용": "아니오",
                              "첫구간최소시각": "0:45", "첫구간시보": "지금 시각입니다",
                              "첫구간멘트": "안녕하십니까"})
    check("'아니오' 면 꺼짐", off["첫구간규칙"] is False and off["첫구간최소사용"] is False,
          off)
    check("바꾼 시각 45초", abs(off["첫구간최소시각"] - 45.0) < 1e-6, off["첫구간최소시각"])
    check("바꾼 문구를 그대로", off["첫구간시보"] == "지금 시각입니다")

    # 실제 find_articles 흐름에서도 적용되는지 (가짜 받아쓰기)
    art_src = text_of("landscape_maker.py")
    check("find_articles 가 규칙을 부름", "apply_opening_rule(" in art_src)
    check("rematch 도 규칙을 부름", art_src.count("apply_opening_rule(") >= 2)
    check("진행 기록에 규칙 줄", "opening_report_line(op)" in art_src)


# ================================================================ 5b) 실제 흐름
def test_opening_flow():
    section("5b) 실제 find_articles 흐름 — 첫 구간만 규칙 적용")
    words = opening_words()
    S = lm.load_land_settings()
    # v2.1.6 — 이 검사는 '오프닝 규칙'만 봅니다. 시작·끝 보정은 0으로 두어 섞이지 않게 함
    S = dict(S, 시작보정=0.0, 끝보정=0.0)
    saved = {k: getattr(lm, k) for k in ("_transcribe_for_analysis", "_video_fps",
                                         "detect_boundaries")}
    avail = sm.whisper_available
    try:
        lm._transcribe_for_analysis = lambda *a, **k: (
            words, {"engine": "cpu", "label": "CPU", "model": "base"},
            {"받아쓰기": 1.0}, 120.0, False)
        lm._video_fps = lambda *a, **k: 30.0
        lm.detect_boundaries = lambda *a, **k: ([], [])
        sm.whisper_available = lambda: True
        logs = []
        arts = [(1, "여러분 안녕하십니까\n지금까지 홍길동이었습니다"),
                (2, "기장군이 해안도로 야간 통제를 늘립니다")]
        found = lm.find_articles(None, "가짜.mp4", S, arts, progress=logs.append)
        f1 = next(f for f in found if int(f["no"]) == 1)
        check("1번이 인사 자리에서 시작", abs(float(f1["start"]) - 68.75) < 0.15, f1["start"])
        check("1번에 규칙 표시", "첫구간규칙" in f1, list(f1)[:6])
        check("진행 기록에 오프닝 규칙 줄",
              any("오프닝 규칙" in str(x) for x in logs), logs[-4:])
        # 규칙을 끄면 예전처럼 기사가 맞은 자리에서 시작
        off = lm.load_land_settings()
        off = dict(off, 시작보정=0.0, 끝보정=0.0)
        off["첫구간규칙"] = False
        found2 = lm.find_articles(None, "가짜.mp4", off, arts, progress=logs.append)
        f2 = next(f for f in found2 if int(f["no"]) == 1)
        check("규칙을 끄면 기사 자리에서 시작", "첫구간규칙" not in f2, f2.get("start"))
        check("끈 경우 시작이 더 뒤", float(f2["start"]) > float(f1["start"]), (f2["start"], f1["start"]))
    except Exception as e:
        import traceback
        check("find_articles 흐름", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        for k, v in saved.items():
            setattr(lm, k, v)
        sm.whisper_available = avail


# ================================================================ 6) 화면·설정 저장
def test_opening_ui():
    section("6) 규칙 화면(체크박스 3개·칸) · 설정 저장")
    mui = text_of("mode_ui.py")
    for need, why in (("첫 구간 오프닝 규칙", "규칙 체크박스"),
                      ("첫규칙최소사용", "최소 시각 체크"),
                      ("첫규칙시보사용", "선행 문구 체크"),
                      ("첫규칙멘트사용", "시작 인사 체크"),
                      ("e_open_min", "최소 시각 칸"),
                      ("e_open_cue", "선행 문구 칸"),
                      ("e_open_greet", "시작 인사 칸"),
                      ("def _sync_opening_rule", "켜고 끈 상태 반영")):
        check(f"mode_ui — {why}", need in mui, need)
    check("설정 저장에 7개 키", all(f'S["{k}"] =' in mui for k in NEW_KEYS),
          [k for k in NEW_KEYS if f'S["{k}"] =' not in mui])

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 화면 위젯 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_ui_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        t149._pump(root, 40)
        app.set_mode("land")
        t149._pump(root, 40)
        p = app.land_panel
        # v1.5.7 — 세부 옵션은 기본으로 접혀 있습니다. 이 검사는 펼친 상태를 봅니다.
        p.toggle_adv(True)
        t149._pump(root, 20)
        check("가로 패널 — 규칙 변수 7개", all(k in p.v for k in
                                            ("첫규칙", "첫규칙최소사용", "첫규칙최소시각",
                                             "첫규칙시보사용", "첫규칙시보",
                                             "첫규칙멘트사용", "첫규칙멘트")), list(p.v)[:8])
        check("기본값 1:05", str(p.v["첫규칙최소시각"].get()) == "1:05", p.v["첫규칙최소시각"].get())
        check("최소 시각 칸이 보임", int(p.e_open_min.winfo_width()) > 10, p.e_open_min.winfo_width())
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                try:
                    texts.append(str(ch.cget("text")))
                except Exception:
                    pass
                walk(ch)
        walk(p.e_open_min.master.master)
        check("'이후부터 찾기' 안내", any("이후부터" in t for t in texts), texts[-8:])
        check("'직후부터' 안내", any("직후부터" in t for t in texts), texts[-8:])
        check("'지점' 안내", any(t == "지점" for t in texts), texts[-8:])

        p.v["첫규칙시보사용"].set(False)
        t149._pump(root, 10)
        try:
            state_off = str(p.e_open_cue.cget("state"))
        except Exception:
            state_off = "?"
        check("조건을 끄면 칸이 잠김", state_off == "disabled", state_off)
        p.v["첫규칙시보사용"].set(True)
        t149._pump(root, 10)
        check("다시 켜면 고칠 수 있음", str(p.e_open_cue.cget("state")) == "normal")
        p.v["첫규칙"].set(False)
        t149._pump(root, 10)
        check("규칙을 끄면 칸도 잠김", str(p.e_open_min.cget("state")) == "disabled")
        p.v["첫규칙"].set(True)
        t149._pump(root, 10)

        S = p.settings()
        check("설정에 규칙 켜짐", S.get("첫구간규칙") is True, S.get("첫구간규칙"))
        check("설정에 최소 시각", str(S.get("첫구간최소시각")) == "1:05", S.get("첫구간최소시각"))
        check("설정에 문구", S.get("첫구간시보") == art.OPENING_CUE and
              S.get("첫구간멘트") == art.OPENING_GREET, (S.get("첫구간시보"), S.get("첫구간멘트")))

        # 실제 설정.ini 쓰고 다시 읽기
        ini = tmp / "설정.ini"
        ini.write_text(sm.DEFAULT_INI, encoding="utf-8")
        lm.save_land_settings(S, path=ini)
        back = lm.load_land_settings(path=ini)
        check("설정.ini 에 저장·복원", back.get("첫구간규칙") is True
              and abs(lm.analysis_config(back)["첫구간최소시각"] - 65.0) < 1e-6,
              (back.get("첫구간규칙"), back.get("첫구간최소시각")))
        txt = ini.read_text(encoding="utf-8")
        check("설정.ini 에 세 조건 키", all(k in txt for k in NEW_KEYS), txt[:0])
    except Exception as e:
        import traceback
        check("규칙 화면", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 7) 썸네일
def test_thumbnail():
    section("7) 썸네일 — 제목 1줄·2줄 · 두 줄 크기 맞춤 · 기본 글꼴 주아체")
    parts = tm.split_title_lines("부산 앞바다 어선 침몰 해경 구조 현장")
    check("긴 제목을 두 줄로", len(parts) == 2, parts)
    check("나눠도 글자는 그대로", "".join(parts).replace(" ", "") ==
          "부산앞바다어선침몰해경구조현장", parts)
    check("짧은 제목은 한 줄", len(tm.split_title_lines("속보")) == 1,
          tm.split_title_lines("속보"))
    check("줄바꿈이 있으면 그대로", tm.split_title_lines("첫 줄\n둘째 줄") == ["첫 줄", "둘째 줄"],
          tm.split_title_lines("첫 줄\n둘째 줄"))
    check("세 줄은 두 줄까지만", len(tm.split_title_lines("가\n나\n다")) == 2)

    from PIL import Image, ImageDraw
    img = Image.new("RGB", (1280, 720), (20, 20, 20))
    d = ImageDraw.Draw(img)
    f1, l1, s1 = tm._fit_lines(d, ["짧은 줄"], None, 1000, 100)
    f2, l2, s2 = tm._fit_lines(d, ["아주아주아주아주아주아주긴첫째줄입니다정말로",
                                   "두번째줄도아주아주아주아주아주아주깁니다정말로"], None, 600, 100)
    check("두 줄이 함께 작아짐", s2 < s1, f"{s1} → {s2}")
    check("줄은 두 개 그대로", len(l2) == 2, l2)

    made = 0
    for tpl in tm.TEMPLATES:
        try:
            im = tm.render(tpl["id"], None, title="부산 앞바다 어선 침몰 해경 구조 현장",
                           title_lines=["부산 앞바다 어선 침몰", "해경 구조 현장"],
                           size=(320, 180), font_path=None)
            if im is not None and im.size == (320, 180):
                made += 1
        except Exception as e:
            print("   render fail", tpl.get("id"), e)
    check("모든 템플릿이 2줄 제목으로 그려짐", made == len(tm.TEMPLATES),
          f"{made}/{len(tm.TEMPLATES)}")

    fonts = {"배달의민족 주아": str(HERE / "글꼴/BMJUA_ttf.ttf"),
             "나눔고딕": str(HERE / "글꼴/나눔고딕_엑스트라볼드.ttf")}
    import mode_ui
    check("기본 글꼴 = 주아체", mode_ui.default_thumb_font(fonts) == "배달의민족 주아",
          mode_ui.default_thumb_font(fonts))
    check("없으면 첫 글꼴", mode_ui.default_thumb_font({"가": "a"}) == "가")
    check("빈 목록은 빈 값", mode_ui.default_thumb_font({}) == "")

    mui = text_of("mode_ui.py")
    check("제목 1줄·2줄 칸", 'v["title1"]' in mui and 'v["title2"]' in mui)
    check("두 줄을 렌더에 넘김", "title_lines=self.title_lines()" in mui)
    check("미리보기 스냅숏에도 두 줄", '"title_lines": self.title_lines()' in mui)
    check("예전 한 줄 제목은 두 줄로 나눠 채움", "tm.split_title_lines(_old_title, 2)" in mui)

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 썸네일 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_th_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "thumb", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        t149._pump(root, 60)
        app.set_mode("thumb")
        t149._pump(root, 80)
        tp = app.thumb_panel
        check("썸네일 패널 — 제목 1줄 칸", "title1" in tp.v and hasattr(tp, "e_title1"))
        check("썸네일 패널 — 제목 2줄 칸", "title2" in tp.v and hasattr(tp, "e_title2"))
        tp.v["title1"].set("부산 앞바다 어선 침몰")
        tp.v["title2"].set("해경 구조 현장")
        t149._pump(root, 20)
        check("두 줄을 읽음", tp.title_lines() == ["부산 앞바다 어선 침몰", "해경 구조 현장"],
              tp.title_lines())
        check("한 글자 제목", tp.title_text() == "부산 앞바다 어선 침몰 해경 구조 현장",
              tp.title_text())
        check("안내 줄에 글자 수", "12자" in str(tp.l_title_fit.cget("text")),
              tp.l_title_fit.cget("text"))
        tp.v["title2"].set("")
        t149._pump(root, 10)
        check("2줄을 비우면 한 줄", tp.title_lines() == ["부산 앞바다 어선 침몰"], tp.title_lines())
        keys = list(getattr(app, "fonts", {}) or {})
        check("글꼴 목록에 주아체",
              any("주아" in k or "JUA" in k.upper() for k in keys), keys[:5])
        check("기본 글꼴이 주아체", tp.font_path() and "BMJUA" in str(tp.font_path()).upper(),
              tp.font_path())
        check("글꼴 드롭다운이 있음", hasattr(tp, "cb_font"))
    except Exception as e:
        import traceback
        check("썸네일 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 8) 원본 영상 파일 이름
def test_video_name():
    section("8) 원본 영상 — 고른 파일 이름이 크게 (경로만 보이던 문제)")
    mui = text_of("mode_ui.py")
    check("파일 이름 라벨", "self.b_name" in mui and "🎬 {name}" in mui)
    check("이름은 basename", "Path(p).name" in mui)
    check("길이·해상도 줄을 따로", "self.l_dur.grid(row=2" in mui)
    check("경로 칸은 아래 줄", "self.e_video.grid(row=3" in mui)
    check("좁은 칸에서도 같은 배치", "if self._compact" in mui)

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 파일 이름 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_vd_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        t149._pump(root, 40)
        app.set_mode("land")
        t149._pump(root, 40)
        p = app.land_panel
        long_path = "/Users/a2/Documents/Shortmaker/입력/20261208_울산방송_저녁뉴스_본방송_녹화본_최종.mp4"
        p.v["video"].set(long_path)
        t149._pump(root, 20)
        name = str(p.b_name.cget("text"))
        check("파일 이름이 크게 보임", "20261208_울산방송_저녁뉴스_본방송_녹화본_최종.mp4" in name, name)
        check("경로가 아니라 이름", "/Users" not in name, name)
        check("이름 라벨이 굵은 글꼴", "bold" in str(p.b_name.cget("font")), p.b_name.cget("font"))
        check("길이 줄과 따로 있음", int(p.l_dur.grid_info().get("row", -1)) != int(
            p.b_name.grid_info().get("row", -2)), (p.b_name.grid_info(), p.l_dur.grid_info()))
        p.l_dur.configure(text="길이 16:28 · 1920x1080")
        t149._pump(root, 10)
        check("해상도 끝까지 보임(잘리지 않음)", "1920x1080" in str(p.l_dur.cget("text")),
              p.l_dur.cget("text"))
        p.v["video"].set("")
        t149._pump(root, 10)
        check("파일이 없으면 안내", "파일 선택" in str(p.b_name.cget("text")),
              p.b_name.cget("text"))
        # 쇼츠 탭(9:16) 파일 카드도 같은 방식
        app.set_mode("shorts")
        t149._pump(root, 60)
        app.v_video.set(long_path)
        t149._pump(root, 20)
        name2 = str(getattr(app, "l_video_name", None).cget("text")
                    if getattr(app, "l_video_name", None) is not None else "")
        check("쇼츠 탭도 파일 이름이 크게", "최종.mp4" in name2 and "/Users" not in name2, name2)
        check("쇼츠 탭 이름도 굵게", "bold" in str(app.l_video_name.cget("font")),
              app.l_video_name.cget("font"))
        app.set_mode("land")
        t149._pump(root, 40)
        # 3단에서도 이름이 잘리지 않는지 (줄바꿈 폭이 카드 폭을 넘지 않음)
        app.layout = "3"
        try:
            app.v_layout.set("3")
        except Exception:
            pass
        app._rebuild_mode_ui()
        t149._pump(root, 60)
        p3 = app.land_panel
        p3.v["video"].set(long_path)
        t149._pump(root, 30)
        w = p3.b_name.winfo_width()
        wrap = int(float(p3.b_name.cget("wraplength") or 0))
        check("3단 이름 줄바꿈 폭이 카드 폭 이하", 0 < wrap <= max(60, w), (wrap, w))
        check("3단에서도 이름이 보임", "최종.mp4" in str(p3.b_name.cget("text")),
              p3.b_name.cget("text"))
    except Exception as e:
        import traceback
        check("파일 이름 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 8b) 유튜브 자동발행 단추
def test_auto_publish_toggle():
    section("8b) [유튜브 자동발행 ON/OFF] 단추 — 제작 시작 옆 · 한 값으로 동기화")
    src = text_of("ShortsMaker.pyw")
    for need, why in (("b_autopub", "단추"), ("def toggle_auto_publish", "켜고 끄기"),
                      ("def _paint_autopub", "ON/OFF 색·글자"),
                      ("유튜브 자동발행: ON", "ON 글자"), ("유튜브 자동발행: OFF", "OFF 글자")):
        check(f"ShortsMaker — {why}", need in src, need)
    mui = text_of("mode_ui.py")
    check("16:9 탭이 앱의 자동발행 값을 함께 씀", 'self._app_var("v_yt"' in mui)
    check("16:9 시작이 올릴 수 있는지 먼저 확인", "ensure_youtube_ready" in mui)
    check("수동 제작도 낮은 신뢰도는 보류", "수동 제작이어도" in mui)

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 자동발행 단추 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    root = None
    try:
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_ap_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "shorts", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        t149._pump(root, 60)
        check("쇼츠 탭 — 시작 옆 자동발행 단추", getattr(app, "b_autopub", None) is not None)
        b = app.b_autopub
        check("단추가 시작 단추 바로 옆(오른쪽)", b.winfo_x() > app.b_go.winfo_x(),
              (app.b_go.winfo_x(), b.winfo_x()))
        check("단추가 눈에 띄는 크기", b.winfo_width() >= 150 and b.winfo_height() >= 26,
              (b.winfo_width(), b.winfo_height()))
        app.v_yt.set(False)
        t149._pump(root, 10)
        off_text, off_bg = str(b.cget("text")), str(b.cget("bg"))
        check("OFF 글자", "OFF" in off_text, off_text)
        app.v_yt.set(True)
        t149._pump(root, 10)
        on_text, on_bg = str(b.cget("text")), str(b.cget("bg"))
        check("ON 글자", "ON" in on_text, on_text)
        check("ON 은 다른 색(진한 초록)", on_bg.lower() != off_bg.lower(), (off_bg, on_bg))
        check("글씨는 흰색", str(b.cget("fg")).lower() in ("#ffffff", "white"), b.cget("fg"))

        # 단추를 누르면 값이 뒤집히고 유튜브 탭 체크도 함께 바뀜
        before = bool(app.v_yt.get())
        app.toggle_auto_publish()
        t149._pump(root, 10)
        check("누르면 켜짐/꺼짐이 뒤집힘", bool(app.v_yt.get()) != before, app.v_yt.get())
        app.toggle_auto_publish()
        t149._pump(root, 10)
        check("두 번 누르면 제자리", bool(app.v_yt.get()) == before)

        # 16:9 탭 — 같은 값
        app.set_mode("land")
        t149._pump(root, 60)
        lp = app.land_panel
        check("16:9 탭도 자동발행 단추", getattr(app, "b_autopub", None) is not None)
        check("16:9 탭의 체크와 같은 값", lp.v["yt"] is app.v_yt, (id(lp.v["yt"]), id(app.v_yt)))
        app.v_yt.set(True)
        t149._pump(root, 10)
        check("유튜브 탭에서 켜면 16:9 도 ON", bool(lp.v["yt"].get()) is True)
        lp.v["yt"].set(False)
        t149._pump(root, 10)
        check("16:9 에서 끄면 앱 값도 OFF", bool(app.v_yt.get()) is False)

        # 유튜브 연결 탭의 체크박스가 같은 변수를 쓰는지
        app.set_mode("yt")
        t149._pump(root, 60)
        chk = getattr(app, "chk_upload", None)
        same = bool(chk is not None and getattr(chk, "_var", None) is app.v_yt)
        check("유튜브 탭 체크박스가 같은 값", same,
              (chk, getattr(chk, "_var", None), app.v_yt))
    except Exception as e:
        import traceback
        check("자동발행 단추 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 8c) 폴더 감시(Auto)
def test_watcher():
    section("8c) 폴더 감시 — 대소문자·새 파일 구분·복사 완료 대기·폴더 오류")
    import shutil
    import threading
    import watcher

    tmp = Path(tempfile.mkdtemp(prefix="sm151_w_"))
    check("영상 확장자 목록에 .mp4", ".mp4" in watcher.VIDEO_EXT)
    (tmp / "a.MP4").write_bytes(b"x" * 2048)
    (tmp / "b.MOV").write_bytes(b"x" * 2048)
    (tmp / "c.txt").write_text("no", encoding="utf-8")
    (tmp / ".hidden.mp4").write_bytes(b"x" * 2048)
    (tmp / "~temp.mp4").write_bytes(b"x" * 2048)
    got = {p.name for p in watcher.scan(tmp)}
    check("대문자 .MP4 도 찾음", "a.MP4" in got, got)
    check("대문자 .MOV 도 찾음", "b.MOV" in got, got)
    check("영상이 아닌 파일은 뺌", "c.txt" not in got, got)
    check("숨김·임시 파일은 뺌", ".hidden.mp4" not in got and "~temp.mp4" not in got, got)

    seen = {}
    watcher.mark_seen(seen, tmp / "a.MP4")
    check("처리한 파일은 기억", watcher.is_seen(seen, tmp / "a.MP4"))
    check("처리한 파일은 다시 안 잡음", "a.MP4" not in {p.name for p in watcher.scan(tmp, seen)})
    watcher.save_seen(seen, tmp)
    check("감시기록.json 으로 남김", (tmp / "감시기록.json").is_file())
    check("다시 읽으면 같은 기록", bool(watcher.load_seen(tmp)))

    # 복사가 끝난 파일만 (크기가 변하는 동안은 False)
    big = tmp / "grow.mp4"
    big.write_bytes(b"x" * 100)
    stop_ev = threading.Event()

    def grow():
        for _ in range(6):
            if stop_ev.is_set():
                return
            with open(big, "ab") as f:
                f.write(b"y" * 800)
            time.sleep(0.2)
    th = threading.Thread(target=grow, daemon=True)
    th.start()
    stable_while_writing = watcher.is_stable(big, wait=0.6)
    stop_ev.set()
    th.join(timeout=2)
    check("쓰는 중인 파일은 아직 아님", stable_while_writing is False)
    check("다 쓰인 파일은 통과", watcher.is_stable(big, wait=0.4) is True)

    # 폴더가 없으면 조용히 넘어가지 않고 알림
    errs = []
    watcher.scan(tmp / "없는폴더", on_error=errs.append)
    check("없는 폴더는 오류로 알림", bool(errs), errs)

    # 실제 감시 스레드 — 새 파일 하나에만 반응하고 다시 잡지 않음
    folder = tmp / "watch"
    folder.mkdir()
    calls, states, logs = [], [], []
    fw = watcher.FolderWatcher(folder, on_file=lambda p: calls.append(p.name),
                               log=logs.append, wait=0.3, poll=0.2, seen={},
                               on_state=states.append,
                               tick=lambda n, at: states.append({"stage": "대기", "at": at}))
    th2 = threading.Thread(target=fw.run, daemon=True)
    th2.start()
    time.sleep(0.4)
    shutil.copy2(tmp / "a.MP4", folder / "새영상.mp4")
    deadline = time.time() + 6
    while time.time() < deadline and not calls:
        time.sleep(0.1)
    time.sleep(1.2)
    check("새 파일을 잡음", calls == ["새영상.mp4"], calls)
    check("한 번만 잡음(다시 안 잡음)", len(calls) == 1, calls)
    check("'새 파일 감지' 상태를 알림", any(d.get("stage") == "감지" for d in states),
          states[:4])
    check("'처리 중' 상태를 알림", any(d.get("stage") == "처리 중" for d in states), states[:6])
    check("마지막 확인 시각을 알림", any(d.get("at") for d in states), states[-3:])
    check("진행 기록에 시작을 남김", any("새 영상" in str(m) for m in logs), logs[-3:])


def test_auto_mode_ui():
    section("8d) AUTO 모드 상태 표시 — 대기·감지·처리 중 · 원본 영상 자동 선택")
    src = text_of("ShortsMaker.pyw")
    for need, why in (("def set_auto_status", "상태 바꾸기"),
                      ("def auto_status_text", "상태 문구"),
                      ("AUTO 감시 중", "대기 문구"), ("새 파일 감지", "감지 문구"),
                      ("AUTO 처리 중", "처리 문구"), ("마지막 확인", "마지막 확인 시각"),
                      ("def apply_auto_state", "감시 스레드 상태 반영"),
                      ("def restart_watch", "폴더를 바꾸면 다시 감시")):
        check(f"ShortsMaker — {why}", need in src, need)
    wsrc = text_of("watcher.py")
    check("감시 — 상태 알림(on_state)", "on_state" in wsrc)
    check("감시 — 살펴본 시각 알림(tick)", "tick" in wsrc)
    check("감시 — 폴더 오류를 알림", "감시 폴더를 읽지 못했습니다" in wsrc)
    check("감시 — 실패하면 처리 표시를 남기지 않음", "다음 차례에 다시 해 봅니다" in wsrc)
    mui = text_of("mode_ui.py")
    check("AUTO 바가 앱 상태를 그대로 씀", "self.app.auto_status_text()" in mui)
    check("폴더를 바꾸면 감시 재시작", "restart_watch" in mui)

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 AUTO 화면 검사는 건너뜀)")
        return
    import shutil
    import tkinter as tk
    import watcher
    root = None
    real_wait, real_poll = watcher.DEFAULT_WAIT, watcher.DEFAULT_POLL
    try:
        watcher.DEFAULT_WAIT, watcher.DEFAULT_POLL = 0.3, 0.3     # 검사는 빠르게
        mod = t149._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm151_auto_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        t149._pump(root, 50)
        app.set_mode("land")
        t149._pump(root, 50)
        folder = tmp / "감시"
        folder.mkdir()
        app.v_watch_dir.set(str(folder))
        app.v_watch.set(True)
        app.toggle_watch()
        t149._pump(root, 20)
        check("AUTO 켜면 '감시 중' 문구", "AUTO 감시 중" in app.v_watch_state.get(),
              app.v_watch_state.get())
        check("폴더 이름이 보임", "감시" in app.v_watch_state.get(), app.v_watch_state.get())
        check("하단 상태 줄에도 AUTO 문구", "AUTO 감시 중" in app.v_status.get(),
              (app.v_status.get(), app.v_watch_state.get()))
        bar = getattr(app.land_panel, "l_auto_state", None)
        check("AUTO 바에도 같은 문구", bar is not None
              and "AUTO 감시 중" in str(bar.cget("text")), bar and bar.cget("text"))

        # 마지막 확인 시각이 갱신되는지 (감시 스레드가 도는 동안)
        t0 = time.time()
        while time.time() - t0 < 5 and "마지막 확인" not in app.v_watch_state.get():
            t149._pump(root, 5)
        check("'마지막 확인 HH:MM:SS'가 보임", "마지막 확인" in app.v_watch_state.get(),
              app.v_watch_state.get())

        # 새 파일 → 자동 선택 + 처리 상태 (제작은 하지 않게 시작만 가로챔)
        started = []
        app._launch = lambda *a, **k: started.append("launch")
        try:
            app.land_panel.start = lambda *a, **k: started.append("land_start")
            # v2.0.4 — 찾기 방식 기본값이 ① 복합 판단이라, 기사가 없으면 얼굴·화면으로 찾습니다
            app.land_panel.find_by_face = lambda *a, **k: started.append("land_face")
        except Exception:
            pass
        src = folder / "20261208_저녁뉴스.mp4"
        shutil.copy2(HERE / "아이콘.png", src)
        t0 = time.time()
        while time.time() - t0 < 12 and "처리 중" not in app.v_watch_state.get():
            t149._pump(root, 5)
        check("새 파일을 AUTO 상태에 표시", app.v_auto_file.get() == src.name,
              app.v_auto_file.get())
        check("상태가 '처리 중'", "처리 중" in app.v_watch_state.get(), app.v_watch_state.get())
        check("원본 영상 칸에 자동 선택", app.v_video.get() == str(src), app.v_video.get())
        check("16:9 탭 원본 영상 칸에도 선택",
              app.land_panel.v["video"].get() == str(src), app.land_panel.v["video"].get())
        check("파일 이름이 카드에 보임", src.name in str(app.land_panel.b_name.cget("text")),
              app.land_panel.b_name.cget("text"))
        check("제작이 이어짐", bool(started), started)
        logs = app.logbox.get("1.0", "end")
        check("진행 기록에 감지", "새 파일 감지" in logs or "새 영상" in logs, logs[-200:])

        app.v_watch.set(False)      # toggle_watch 는 값에 따라 켜고/끄기만 합니다
        app.toggle_watch()
        t149._pump(root, 20)
        check("끄면 상태 문구가 사라짐", app.v_watch_state.get() == "", app.v_watch_state.get())
    except Exception as e:
        import traceback
        check("AUTO 화면", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        watcher.DEFAULT_WAIT, watcher.DEFAULT_POLL = real_wait, real_poll
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 9) 화면 사진
def test_shots():
    section("9) 화면 사진 (Xvfb)")
    d = HERE / "shots_v151"
    shots = list(d.rglob("*.png")) if d.is_dir() else []
    check("화면 사진이 있음", bool(shots), len(shots))
    names = " ".join(p.name for p in shots)
    check("규칙 사진", "규칙" in names, names[:200])
    check("썸네일 2줄·글꼴 사진", "썸네일" in names, names[:200])
    check("원본 영상 파일명 사진", "파일명" in names, names[:200])
    check("쇼츠 탭 파일명 사진", "쇼츠_파일명" in names, names[:200])
    sizes = {p.parent.name for p in shots}
    check("두 화면 크기에서 찍음", {"1440", "1920"} <= sizes, sizes)


def main():
    print("쇼츠 메이커 v1.5.1 검사")
    prev.main()
    print()
    test_version_docs()
    test_ssl_cert()
    test_wheel()
    test_no_frame_pad()
    test_opening_engine()
    test_opening_flow()
    test_opening_ui()
    test_thumbnail()
    test_video_name()
    test_auto_publish_toggle()
    test_watcher()
    test_auto_mode_ui()
    test_shots()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    if FAIL:
        print("\n실패 항목:")
        for name in FAIL:
            print("  ✖", name)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
