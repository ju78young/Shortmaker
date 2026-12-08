# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.9 검사 — 인증키 찾기 · 시작·끝 ▶ · 기사창 · 패턴 삭제 · 썸네일 맞춤

  쓰는 법:  sh /workspace/.aptwork/xrun.sh python tests_v149.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.4.9 · 문서 · 릴리즈 노트
    2) 유튜브 인증키 — 고른 JSON 을 프로그램 폴더의 '유튜브_인증키.json' 으로
    3) 시작·끝 [▶] 바로가기 — 2단·3단 모두, 잘리지 않고
    4) '패턴으로 찾기' 화면 삭제 — 칸·단추·함수 없음 (엔진은 옛 검사용으로 남김)
    5) 기사 입력창 — 열자마자 [저장]·[취소] 까지 다 보임 (작은 화면에서도)
    6) 구간별 썸네일 — 16:9·9:16 어느 쪽이든 잘리거나 찌그러지지 않게
    7) 기사 첫 멘트 + 끝 멘트 2줄만으로 2분 구간 잡기 · 15프레임 여유 · 받아쓰기 보정
    8) 진행 기록 — 단계별 소요 · 실제 장치/모델 · 후보 3개(시각·점수·인식된 말)
    9) initial_prompt 150자 · 1번 실패가 2번을 막지 않음(연쇄 실패 방지)
   10) build_check.py — 배포 폴더에 인증키·토큰 파일이 있으면 실패로 막음
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v148 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_match as am         # noqa: E402
import article_segments as art     # noqa: E402
import youtube_uploader as yu      # noqa: E402
import thumbnail_maker as tm       # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.4.9 · 문서 · 릴리즈 노트")
    check("APP_VERSION = 1.4.9 이상",
          tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 9), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.4.9 이상",
          tuple(int(x) for x in bi.VERSION.split(".")) >= (1, 4, 9), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.4.9", "v1.4.9" in text_of("README.md"))
    check("사용법에 v1.4.9", "v1.4.9" in text_of("사용법.txt"))
    check("맥_사용법에 v1.4.9", "v1.4.9" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.4.9", "| v1.4.9 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.4.9.md").is_file())
    check("설치 목록에 article_segments.py", "article_segments.py" in bi.APP_FILES)
    check("설치 목록에 pattern_segments.py(호환)", "pattern_segments.py" in bi.APP_FILES)


# ================================================================ 2) 인증키 찾기
def _client_json(ok=True):
    if not ok:
        return {"nothing": 1}
    return {"installed": {"client_id": "abc.apps.googleusercontent.com",
                          "client_secret": "SECRET", "redirect_uris": ["http://localhost"]}}


def test_youtube_key():
    section("2) 유튜브 인증키 — 고른 파일을 프로그램 폴더로")
    with tempfile.TemporaryDirectory(prefix="yu149_") as td:
        base = Path(td) / "app"
        base.mkdir()
        good = Path(td) / "client_secrets.json"
        good.write_text(json.dumps(_client_json()), encoding="utf-8")
        ok, msg, dest = yu.install_client(good, base)
        check("인증키 넣기 성공", ok, msg)
        check("'유튜브_인증키.json' 으로 저장", dest == base / "유튜브_인증키.json", str(dest))
        check("파일이 실제로 있음", dest is not None and dest.is_file())
        check("찾기 함수가 새 인증키를 봄", yu.find_client(base) == dest, str(yu.find_client(base)))
        check("안내문에 저장 위치", dest is not None and str(dest) in msg, msg)
        # 잘못된 파일들
        bad = Path(td) / "bad.json"
        bad.write_text("{ not json", encoding="utf-8")
        ok2, msg2, _ = yu.install_client(bad, base)
        check("JSON 이 아니면 거절", not ok2 and "JSON" in msg2, msg2)
        wrong = Path(td) / "wrong.json"
        wrong.write_text(json.dumps(_client_json(False)), encoding="utf-8")
        ok3, msg3, _ = yu.install_client(wrong, base)
        check("인증키 모양이 아니면 거절", not ok3 and "인증키" in msg3, msg3)
        ok4, msg4, _ = yu.install_client(Path(td) / "없는파일.json", base)
        check("없는 파일은 안내", not ok4 and "찾지 못했" in msg4, msg4)
    ui = text_of("youtube_panel.py")
    app = text_of("ShortsMaker.pyw")
    check("유튜브 탭에 [📁 인증키 찾기]", "📁 인증키 찾기" in ui)
    check("앱에 pick_youtube_key", "def pick_youtube_key" in app)
    check("앱에 install_youtube_key", "def install_youtube_key" in app)
    check("인증키 위치를 화면에 보여 줌", "인증키: " in ui and "_key_line" in ui)


# ================================================================ 3) 기사 매칭 (2줄)
def _spans(text, start, cps=5.0, gap=0.05):
    words, t = [], float(start)
    for tok in str(text).split():
        dur = max(0.18, len(tok) / cps)
        words.append((round(t, 2), round(t + dur, 2), " " + tok))
        t += dur + gap
    return words, t


def build_report():
    """2분짜리 리포트 — '여러분 안녕하십니까' 로 시작해 'ubc뉴스 홍길동입니다' 로 끝남"""
    words, total = [], 0.0

    def add(text, at=None):
        nonlocal total
        start = total + 0.4 if at is None else float(at)
        w, end = _spans(text, start)
        words.extend(w)
        total = max(total, end)
        return start, end

    add("오늘의 주요 뉴스입니다", 0.0)
    head = add("여러분 안녕하십니까 기장군 해안도로 야간 통제 소식부터 전해드립니다", 10.0)
    body = add("기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다 "
               "최근 야간 교통사고가 잇따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다 "
               "통제 구간은 대변항에서 월내까지 사 점 이 킬로미터 구간으로 늘어납니다 "
               "예산은 백이십억 원이 투입됩니다 "
               "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다", head[1] + 1.0)
    tail = add("지금까지 ubc 뉴스 홍길동이었습니다", body[1] + 1.5)
    add("다음 소식입니다", tail[1] + 1.0)
    return words, total, head, body, tail


def test_two_line_match():
    section("3) 첫 멘트 + 끝 멘트 2줄만으로 2분 구간")
    words, total, head, body, tail = build_report()
    two = "여러분 안녕하십니까\nubc뉴스 홍길동입니다"
    cands = art.anchor_candidates(two)
    check("2줄 → 첫 줄·끝 줄 앵커", cands and cands[0]["head"] == "여러분 안녕하십니까"
          and cands[0]["tail"] == "ubc뉴스 홍길동입니다", cands[:1])
    found = art.match_articles([(1, two)], words, total=total)
    f = found[0]
    check("2줄만으로 찾음", f.get("찾음") is True, f)
    check("시작 = 첫 멘트 자리", f.get("start") is not None and abs(f["start"] - head[0]) <= 1.2,
          f"{f.get('start')} vs {head[0]}")
    check("끝 = 끝 멘트 끝", f.get("end") is not None and abs(f["end"] - tail[1]) <= 1.6,
          f"{f.get('end')} vs {tail[1]}")
    check("구간 길이가 2분 안팎", f.get("start") is not None
          and 30.0 <= float(f["end"]) - float(f["start"]) <= 140.0,
          f"{f.get('start')} ~ {f.get('end')}")
    check("끝 앵커를 끝점으로 씀", bool(f.get("끝문장찾음")), f.get("끝문장찾음"))

    # 3문장 이상(기사 한 덩어리)에서도 첫 문장·마지막 문장
    art_text = ("기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다. "
                "최근 야간 교통사고가 잇따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다. "
                "통제 구간은 대변항에서 월내까지 4.2킬로미터 구간으로 늘어납니다. "
                "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다.")
    g = art.match_articles([(2, art_text)], words, total=total)[0]
    check("긴 기사도 찾음", g.get("찾음") is True, g)
    check("긴 기사 시작이 본문开头", g.get("start") is not None and abs(g["start"] - head[1]) <= 3.0,
          f"{g.get('start')} vs {head[1]}")
    check("긴 기사 끝이 본문 끝", g.get("end") is not None and abs(g["end"] - body[1]) <= 3.0,
          f"{g.get('end')} vs {body[1]}")


def test_frame_pad():
    # v1.5.1 — 앞뒤 15프레임 여유를 없앴습니다(뒤 화면이 비치던 문제). 이 검사도 새 기준으로.
    section("4) 앞뒤 여유 없음(v1.5.1) — 경계에 정확히 자름")
    check("기본 여유 0프레임", art.FRAME_PAD == 0, art.FRAME_PAD)
    check("기본이면 30fps 여유 0초", abs(art.frame_pad_seconds(30) - 0.0) < 1e-9)
    check("15프레임을 주면 30fps 0.5초", abs(art.frame_pad_seconds(30, 15) - 0.5) < 1e-9)
    check("15프레임을 주면 60fps 0.25초", abs(art.frame_pad_seconds(60, 15) - 0.25) < 1e-9)
    check("fps 모르면 30fps 로(15프레임=0.5초)", abs(art.frame_pad_seconds(None, 15) - 0.5) < 1e-9)
    words, total, head, body, tail = build_report()
    two = "여러분 안녕하십니까\nubc뉴스 홍길동입니다"
    a = art.match_articles([(1, two)], words, total=total, fps=30)[0]
    b = art.match_articles([(1, two)], words, total=total, fps=30, pad_frames=15)[0]
    check("여유를 주면 그만큼 시작이 앞당겨짐", float(b["start"]) <= float(a["start"]) + 1e-6,
          f"{a['start']} / {b['start']}")
    check("여유를 주면 끝도 늘어남", float(b["end"]) >= float(a["end"]) - 1e-6,
          f"{a['end']} / {b['end']}")
    check("기본 시작 = 15프레임 앞당긴 시작 + 0.5초",
          abs((float(a["start"]) - float(b["start"])) - 0.5) <= 0.35 or float(a["start"]) == 0.0,
          f"{a['start']} vs {b['start']}")
    src = text_of("landscape_maker.py")
    check("landscape 가 실제 fps 를 넘김", "_video_fps(ffmpeg, video)" in src
          and "fps=fps" in src)


def test_whisper_fix():
    section("5) 받아쓰기 보정 — 방송사 이름·한글 숫자")
    check("유비씨 → ubc", am.normalize_text("유비씨 뉴스") == "ubc 뉴스",
          am.normalize_text("유비씨 뉴스"))
    check("유비시 → ubc", am.normalize_text("유비시 뉴스") == "ubc 뉴스")
    check("케이비에스 → kbs", am.normalize_text("케이비에스") == "kbs")
    check("엠비씨 → mbc", am.normalize_text("엠비씨") == "mbc")
    check("에스비에스 → sbs", am.normalize_text("에스비에스") == "sbs")
    check("백이십억 → 120억", am.normalize_text("백이십억 원") == "120억 원",
          am.normalize_text("백이십억 원"))
    check("이천이십육 → 2026", am.normalize_text("이천이십육 년") == "2026 년")
    check("삼십 명 → 30 명", am.normalize_text("삼십 명") == "30 명")
    check("'천천히'는 건드리지 않음", am.normalize_text("천천히 걷다") == "천천히 걷다")
    check("'이만큼'도 그대로", am.normalize_text("이만큼 컸다") == "이만큼 컸다")
    check("기사·음성 같은 표기로 비교", art.normalize("백이십억 원") == art.normalize("120억 원"),
          f"{art.normalize('백이십억 원')} / {art.normalize('120억 원')}")
    check("기사 '120억' 낱말이 음성 '백이십억'과 만남",
          "120억" in am.bag_of("예산 120억 원") and "120억" in am.bag_of("예산 백이십억 원"),
          f"{am.bag_of('예산 120억 원')} / {am.bag_of('예산 백이십억 원')}")
    check("ubc 낱말이 유비씨 음성과 만남",
          "ubc" in am.bag_of("ubc 뉴스") and "ubc" in am.bag_of("유비씨 뉴스"))


def build_three():
    """영상 세 토막 — 1번(10~48초) · (없는 기사) · 3번(100~130초)"""
    words, total = [], 0.0

    def add(text, at=None):
        nonlocal total
        start = total + 0.4 if at is None else float(at)
        w, end = _spans(text, start)
        words.extend(w)
        total = max(total, end)
        return start, end

    add("오늘의 주요 뉴스입니다", 0.0)
    a1 = add("여러분 안녕하십니까 기장군 해안도로 야간 통제 소식부터 전해드립니다", 10.0)
    a2 = add("기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다 "
             "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다", a1[1] + 1.0)
    a3 = add("지금까지 ubc 뉴스 홍길동이었습니다", a2[1] + 1.0)
    b1 = add("다음은 부산 소식입니다 시청자 여러분 안녕하십니까", 100.0)
    b2 = add("부산시가 공공 전기차 충전 요금을 다음 달부터 이십 퍼센트 내립니다 "
             "부산시는 충전 대기 시간도 줄이기 위해 기기를 늘릴 방침입니다", b1[1] + 1.0)
    b3 = add("지금까지 ubc 뉴스 김민수였습니다", b2[1] + 1.0)
    return words, total, a1, a2, a3, b1, b2, b3


def test_no_cascade():
    section("6) 1번이 실패해도 2·3번이 줄줄이 실패하지 않음")
    words, total, a1, a2, a3, b1, b2, b3 = build_three()
    arts = [(1, "여러분 안녕하십니까\nubc뉴스 홍길동입니다"),
            (2, "경남도가 농촌 버스 노선을 확대합니다. 올해 안에 노선 네 개를 새로 만듭니다."),
            (3, "시청자 여러분 안녕하십니까\nubc뉴스 김민수였습니다")]
    found = art.match_articles(arts, words, total=total)
    by = {int(f["no"]): f for f in found}
    check("1번 찾음", by[1].get("찾음") is True, by[1].get("이유"))
    check("2번은 없어서 못 찾음", by[2].get("찾음") is False)
    check("3번은 그래도 찾음", by[3].get("찾음") is True, by[3].get("이유"))
    # v1.5.1 — 앞뒤 여유가 없어져 시작이 인사말 첫 낱말 쪽으로 0.5초 늦게 잡힙니다
    check("3번이 1번 뒤(두 번째 토막)", by[3].get("start") is not None
          and abs(float(by[3]["start"]) - b1[0]) <= 3.0,
          f"{by[3].get('start')} vs {b1[0]}")
    check("3번 끝이 두 번째 끝 멘트", by[3].get("end") is not None
          and abs(float(by[3]["end"]) - b3[1]) <= 2.0, f"{by[3].get('end')} vs {b3[1]}")
    src = text_of("article_segments.py")
    check("찾은 곳에서만 이어 감", "search_from" in src and "못 찾아도" in src)


# ================================================================ 7) 진행 기록
def test_report_lines():
    section("7) 진행 기록 — 단계별 소요 · 장치/모델 · 후보 3개(인식된 말)")
    d = lm.engine_detail({"label": "GPU (CUDA)", "model": "large-v3-turbo",
                          "gpu": "NVIDIA RTX 3060"})
    check("장치 이름이 들어감", "CUDA" in d and "3060" in d, d)
    check("모델 이름이 들어감", "large-v3-turbo" in d, d)
    d2 = lm.engine_detail({"label": "CPU", "model": "small"})
    check("CPU 도 그대로", d2.startswith("CPU") and "small" in d2, d2)
    src = text_of("landscape_maker.py")
    for need, why in (("[1. 음성추출", "1단계 표시"), ("[2. 음성인식(", "2단계 표시"),
                      ("[3. 기사매칭", "3단계 표시"), ("engine_detail(engine)", "장치·모델")):
        check(f"진행 기록: {why}", need in src)
    miss = [{"no": 4, "찾음": False, "이유": "일치율이 낮습니다",
             "후보": [{"start": 72.0, "end": 90.0, "score": 0.41, "text": "기장군이 해안도로"},
                      {"start": 204.0, "end": 220.0, "score": 0.33, "text": "울산시가 수소버스"},
                      {"start": 316.0, "end": 330.0, "score": 0.21, "text": "부산시가 공공"}]}]
    lines = lm.found_report_lines(miss, source="기사")
    joined = " | ".join(lines)
    check("못 찾음 줄", "못 찾음" in lines[0] and "가장 비슷한 곳" in lines[0], lines)
    check("후보 1·2·3 줄", all(f"후보 {k})" in joined for k in (1, 2, 3)), lines)
    check("후보에 시각·점수", "1:12" in joined and "41%" in joined, joined)
    check("후보에 인식된 말", "기장군이 해안도로" in joined and "울산시가 수소버스" in joined, joined)
    check("실제로 붙는지 — 코드", "snippet_at" in text_of("landscape_maker.py")
          and "def snippet_at" in text_of("article_segments.py"))


def test_prompt_limit():
    section("8) initial_prompt 150자 이내")
    check("MAX_PROMPT_CHARS = 150", art.MAX_PROMPT_CHARS == 150, art.MAX_PROMPT_CHARS)
    many = [(i, f"제{i}번 기사입니다. 기장군 해안도로 야간 통제 구간을 두 배로 늘립니다. "
                f"울산시 수소버스 도입 소식도 전해드립니다.") for i in range(1, 5)]
    prompt = art.prompt_for(many)
    check("프롬프트가 150자 이내", len(prompt) <= 150, len(prompt))
    check("프롬프트가 비어 있지 않음", bool(prompt.strip()))
    check("Whisper 에 넘길 때 쓰는 값", "초기프롬프트" in text_of("landscape_maker.py"))


# ================================================================ 9) 화면 (Tk)
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm149_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm149_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def _pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        time.sleep(pause)


def test_screen():
    section("9) 실제 화면 — 시작·끝 ▶ · 기사창 다 보임 · 패턴 없음")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — xrun.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    try:
        mod = _load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm149_state_"))
        state = tmp / "창설정.json"
        mod.STATE_FILE = state
        state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        _pump(root, 40)

        def seg_buttons(p, i=1):
            out = {}
            for which in ("시작", "끝"):
                grp = p.seg_entries[(i, which)].master
                out[which] = [ch for ch in grp.winfo_children()
                              if str(ch.cget("text") if hasattr(ch, "cget") else "") == "▶"]
            return out

        for layout in ("2", "3"):
            app.layout = layout
            try:
                app.v_layout.set(layout)
            except Exception:
                pass
            app.set_mode("land")
            app._rebuild_mode_ui()
            _pump(root, 50)
            p = app.land_panel
            check(f"{layout}단 — 가로 패널이 있음", p is not None)
            if p is None:
                continue
            got = seg_buttons(p)
            check(f"{layout}단 시작 옆 [▶]", len(got["시작"]) == 1, got["시작"])
            check(f"{layout}단 끝 옆 [▶]", len(got["끝"]) == 1, got["끝"])
            for which in ("시작", "끝"):
                btn = got[which][0] if got[which] else None
                if btn is None:
                    continue
                inside = (btn.winfo_rootx() + btn.winfo_width()
                          <= btn.master.winfo_rootx() + btn.master.winfo_width() + 1)
                check(f"{layout}단 {which} [▶] 가 칸 안에 있음", inside,
                      f"{btn.winfo_rootx() + btn.winfo_width()} / "
                      f"{btn.master.winfo_rootx() + btn.master.winfo_width()}")
                check(f"{layout}단 {which} [▶] 가 화면에 보임", btn.winfo_ismapped() == 1)
            check(f"{layout}단 패턴 칸 없음", not hasattr(p, "e_pat_start")
                  and not hasattr(p, "b_find_pattern")
                  and not hasattr(p, "find_by_patterns"))

            # 기사 입력창 — 열자마자 [저장]·[취소] 까지 다 보이는지
            dlg = mod.mode_ui.ArticleDialog(p, 1)
            _pump(root, 30)
            sh = root.winfo_screenheight()
            geo = dlg.win.winfo_geometry()
            y = int(str(geo).split("+")[2]) if "+" in str(geo) else 0
            h = int(str(geo).split("x")[1].split("+")[0]) if "x" in str(geo) else 0
            check(f"{layout}단 기사창 아래가 화면 안", y + h <= sh + 2, f"{y}+{h} / {sh}")
            check(f"{layout}단 기사창 [저장][취소] 보임", dlg.footer_visible() is True,
                  f"{dlg.win.winfo_height()} / foot {dlg.foot.winfo_y()}+{dlg.foot.winfo_height()}")
            text = " ".join(str(ch.cget("text")) for ch in dlg.win.winfo_children()[0].winfo_children()
                            if ch.winfo_class() == "Label")
            check(f"{layout}단 기사창에 '2줄만 넣어도' 안내", "2줄만 넣어도" in text, text[:120])
            dlg.win.destroy()
            _pump(root, 10)

        # 유튜브 탭 — 인증키 찾기 단추가 카드 안에
        app.set_mode("yt")
        _pump(root, 50)
        found = []

        def walk(w):
            for ch in w.winfo_children():
                try:
                    if "인증키 찾기" in str(ch.cget("text")):
                        found.append(ch)
                except Exception:
                    pass
                walk(ch)
        walk(app.body if hasattr(app, "body") else root)
        check("유튜브 탭에 [📁 인증키 찾기] 단추", bool(found), len(found))
        if found:
            b = found[0]
            check("인증키 찾기 단추가 칸 안에", b.winfo_ismapped() == 1
                  and b.winfo_rootx() + b.winfo_width()
                  <= b.winfo_toplevel().winfo_rootx() + b.winfo_toplevel().winfo_width() + 1,
                  f"{b.winfo_rootx()}+{b.winfo_width()}")
    except Exception as e:
        import traceback
        check("화면 검사", False, repr(e) + " :: " + traceback.format_exc()[-500:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 10) 썸네일
def test_thumb_fit():
    section("10) 구간별 썸네일 — 비율에 맞게 (잘림·찌그러짐 없이)")
    from PIL import Image
    check("fit_size 9:16 → 47x84", tm.fit_size(1080, 1920, 150, 84) == (47, 84),
          tm.fit_size(1080, 1920, 150, 84))
    check("fit_size 16:9 → 150x84 (반올림 1px 허용)",
          tm.fit_size(1280, 720, 150, 84) in ((150, 84), (149, 84)),
          tm.fit_size(1280, 720, 150, 84))
    check("fit_size 정사각형", tm.fit_size(1000, 1000, 150, 84) == (84, 84),
          tm.fit_size(1000, 1000, 150, 84))
    with tempfile.TemporaryDirectory(prefix="thumb149_") as td:
        td = Path(td)
        # 세로(9:16) 원본 — 위·아래가 잘리면 안 됨
        tall = Image.new("RGB", (1080, 1920), (220, 30, 30))
        tall.paste(Image.new("RGB", (1080, 200), (30, 220, 30)), (0, 0))     # 맨 위 초록 띠
        tall.paste(Image.new("RGB", (1080, 200), (30, 30, 220)), (0, 1720))  # 맨 아래 파란 띠
        src = td / "tall.png"
        tall.save(src)
        out = td / "thumb.jpg"
        tm.news_thumb_from_frame(src, "기장군 해안도로 통제", out, size=(1280, 720))
        im = Image.open(out).convert("RGB")
        check("썸네일 크기 1280x720", im.size == (1280, 720), im.size)
        side = im.getpixel((40, 8))
        top_band = im.getpixel((640, 40))
        check("가운데 위쪽 초록 띠가 살아 있음", top_band[1] > 120 and top_band[0] < 140, top_band)
        check("옆은 흐린 배경(붉은 기운)으로 채움", side[0] > 60 and side[0] > side[2], side)
        # 잘라 내지 않았는지: 원본 위(초록)·아래(파랑) 띠가 둘 다 남아 있어야 함
        #   (아래는 제목 그라데이션·글자 때문에 어두워지므로 '가장 파란 점'으로 본다)
        col = [im.getpixel((640, y)) for y in range(0, 720, 4)]
        check("위 띠(초록)가 남음", any(p[1] > 120 and p[0] < 140 for p in col), col[:3])
        bluish = [im.getpixel((x, y)) for y in range(560, 716, 4)
                  for x in range(470, 820, 6)]
        blues = [p for p in bluish if p[2] > p[0] + 15 and p[2] > 25]
        check("아래 띠(파랑)가 남아 있음", len(blues) > 50, f"{len(blues)}개 {blues[:3]}")
        # 16:9 원본 — 꽉 채움
        wide = Image.new("RGB", (1280, 720), (200, 40, 40))
        wsrc = td / "wide.png"
        wide.save(wsrc)
        wout = td / "wide.jpg"
        tm.news_thumb_from_frame(wsrc, "제목", wout, size=(1280, 720))
        wim = Image.open(wout).convert("RGB")
        px = wim.getpixel((8, 8))
        check("16:9 원본은 가장자리까지 찬다", px[0] > 120 and px[1] < 120, px)
        # 옛 방식(cover)도 그대로
        cout = td / "cover.jpg"
        tm.news_thumb_from_frame(src, "제목", cout, size=(1280, 720), fit="cover")
        check("fit=cover 도 동작", Image.open(cout).size == (1280, 720))
    src_ui = text_of("mode_ui.py")
    check("미리보기 칸도 비율에 맞춤", "_thumb_box_size" in src_ui and "fit_size" in src_ui)
    check("자동 썸네일은 원본 비율로 프레임 추출", "probe_size" in src_ui
          and 'fit="contain"' in src_ui)


# ================================================================ 10) 배포 점검
def test_build_check():
    """build_check.py — 배포 폴더에 인증키·토큰이 섞이면 막는지"""
    import tests_build_check as tbc
    tbc.run(check, section)


def main():
    print("쇼츠 메이커 v1.4.9 검사")
    prev.main()
    print()
    test_version_docs()
    test_youtube_key()
    test_two_line_match()
    test_frame_pad()
    test_whisper_fix()
    test_no_cascade()
    test_report_lines()
    test_prompt_limit()
    test_thumb_fit()
    test_build_check()
    test_screen()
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
