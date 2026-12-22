# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.7 검사 — 2단/3단 시간칸·패턴 2줄·첫 구간 매칭

  쓰는 법:  python3 tests_v147.py          (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.4.7 · 문서
    2) 시간 칸이 '13:48'·'01:47'·'1:23:45' 에서 잘리지 않음 (글자 폭 vs 칸 폭)
    3) 패턴 시작·끝 입력칸이 두 줄(각 줄 칸 전체 폭) · 단추 줄은 그 아래
    4) [🔍 기사로 찾기] 단추가 카드 안에 들어옴
    5) 문장 나누기 — '4.2킬로미터' 를 두 문장으로 쪼개지 않음
    6) 문장 단위 매칭 — 앵커 예고에 속지 않고 본문을 잡음 · 첫 문장을 놓쳐도 잡음
    7) 순차 제약 — 2번이 1번 앞으로 튀지 않음 · 없는 기사는 못 찾음으로
    8) 진행 기록 — 어디서 찾았고 왜 못 찾았는지 남김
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

import tests_v146 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import article_match as am         # noqa: E402
import pattern_segments as ps      # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.4.7 · 문서")
    check("APP_VERSION = 1.4.7 이상", sm.APP_VERSION in ("1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                             "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.4.7 이상", bi.VERSION in ("1.4.7", "1.4.8", "1.4.9", "1.5.0", "1.5.1",
                                        "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("README 에 v1.4.7", "v1.4.7" in text_of("README.md"))
    check("사용법에 v1.4.7", "v1.4.7" in text_of("사용법.txt"))
    check("버전 이력에 v1.4.7", "v1.4.7" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.4.7.md").is_file())
    check("article_segments 가 설치 목록에", "article_segments.py" in bi.APP_FILES)
    check("pattern_segments 가 설치 목록에", "pattern_segments.py" in bi.APP_FILES)


# ================================================================ 2) 문장 나누기
def test_sentences():
    section("2) 문장 나누기 — 숫자 사이나 앞의 마침표")
    got = art.sentences("통제 구간은 대변항에서 월내까지 4.2킬로미터 구간으로 늘어납니다. "
                        "기장군은 다음 주부터 설명회를 엽니다.")
    check("'4.2' 를 쪼개지 않음", len(got) == 2, got)
    check("첫 문장에 4.2 가 들어 있음", "4.2킬로미터" in got[0], got)
    got2 = art.sentences("예산이 1.5배 늘었습니다. 다음 달 의회 심사를 거칩니다.")
    check("'1.5배' 도 그대로", len(got2) == 2 and "1.5배" in got2[0], got2)
    got3 = art.sentences("첫 문장입니다. 둘째 문장입니다.")
    check("보통 문장은 그대로 나눔", len(got3) == 2, got3)
    check("마지막 문장 고르기", art.last_sentence("제목\n가. 나.\n마지막 문장입니다.")
          == "마지막 문장입니다.", art.last_sentence("제목\n가. 나.\n마지막 문장입니다."))


# ================================================================ 3) 매칭 재현
ART1 = """[단독] 기장군, 해안도로 야간 통제 두 배로
기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다. 최근 야간 교통사고가 잇따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다. 통제 구간은 대변항에서 월내까지 4.2킬로미터 구간으로 늘어납니다. 기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다."""

ART2 = """울산시, 수소버스 20대 추가 도입
울산시가 수소버스 20대를 추가로 도입합니다. 내년 상반기까지 노선 3개를 늘려 운행할 계획입니다. 충전소도 태화강역 인근에 새로 짓습니다. 울산시는 대기질 개선 효과가 클 것으로 기대하고 있습니다."""

ART3 = """부산시, 공공 전기차 충전요금 인하
부산시가 공공 전기차 충전 요금을 다음 달부터 20퍼센트 내립니다. 급속 충전기 1천2백 기를 대상으로 합니다. 부산시는 충전 대기 시간도 줄이기 위해 기기를 늘릴 방침입니다."""


def _spans(text, start, cps=4.6, gap=0.05):
    words, t = [], float(start)
    for tok in str(text).split():
        dur = max(0.18, len(tok) / cps)
        words.append((round(t, 2), round(t + dur, 2), " " + tok))
        t += dur + gap
    return words, t


def build_words(variant="normal"):
    """13:48 뉴스 — 예고(헤드라인) + 리포트 1·2·3 (v1.4.6 실기기 사진과 같은 모양)"""
    words, total = [], 0.0

    def add(text, at=None):
        nonlocal total
        start = total + 0.4 if at is None else float(at)
        w, end = _spans(text, start)
        words.extend(w)
        total = max(total, end)
        return start, end

    add("여러분 안녕하십니까 오늘의 뉴스 시작합니다", 0.0)
    add("기장군 해안도로 야간 통제 소식과 울산시 수소버스 도입 소식 "
        "부산시 전기차 충전요금 인하 소식 전해드립니다", 12.0)
    add("먼저 기장 지역 소식입니다", 72.0)
    if variant == "first_missing":      # 첫 문장을 Whisper 가 통째로 놓친 경우
        r1 = ("최근 야간 교통사고가 잇따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다 "
              "통제 구간은 대변항에서 월내까지 4.2킬로미터 구간으로 늘어납니다 "
              "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다")
    elif variant == "first_typo":       # 첫 문장 고유명사·숫자를 틀리게 받아쓴 경우
        r1 = ("기장군이 해안 도로 야간 통제 구간을 다음 달부터 두 배로 느립니다 "
              "최근 야간 교통사고가 이따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다 "
              "통제 구간은 대변항에서 월래까지 사 점 이 킬로미터 구간으로 늘어납니다 "
              "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다")
    else:
        r1 = ("기장군이 해안도로 야간 통제 구간을 다음 달부터 두 배로 늘립니다 "
              "최근 야간 교통사고가 잇따르면서 주민 안전 대책이 필요하다는 지적이 나왔습니다 "
              "통제 구간은 대변항에서 월내까지 4.2킬로미터 구간으로 늘어납니다 "
              "기장군은 우회 도로 안내 표지판도 함께 정비하기로 했습니다")
    a = add(r1, 76.0)
    add("취재진이 현장을 찾아가 봤습니다 도로변에는 안내판이 세워져 있었습니다", a[1] + 2.0)
    add("다음은 울산 소식입니다", 204.0)
    b = add("울산시가 수소버스 스무 대를 추가로 도입합니다 "
            "내년 상반기까지 노선 세 개를 늘려 운행할 계획입니다 "
            "충전소도 태화강역 인근에 새로 짓습니다 "
            "울산시는 대기질 개선 효과가 클 것으로 기대하고 있습니다", 208.0)
    add("다음은 부산 소식입니다", 316.0)
    c = add("부산시가 공공 전기차 충전 요금을 다음 달부터 이십 퍼센트 내립니다 "
            "급속 충전기 천이백 기를 대상으로 합니다 "
            "부산시는 충전 대기 시간도 줄이기 위해 기기를 늘릴 방침입니다", 320.0)
    add("다음 소식입니다", 444.0)
    add("경남 지역에 첫눈이 내렸습니다 도로 곳곳이 미끄러워 출근길 주의가 필요합니다",
        total + 0.4)
    return words, 828.0, {"1": (72.0, a[1]), "2": (204.0, b[1]), "3": (316.0, c[1])}


def test_match_engine():
    section("3) 첫 구간 매칭 — 예고에 속지 않고 본문을 잡는가")
    arts = [(1, ART1), (2, ART2), (3, ART3)]
    for variant in ("normal", "first_typo", "first_missing"):
        words, total, truth = build_words(variant)
        found = art.match_articles(arts, words, total=total)
        ok = {int(f["no"]): f for f in found if f.get("찾음")}
        check(f"[{variant}] 기사 3개 모두 찾음", len(ok) == 3,
              [(f.get("no"), f.get("찾음"), f.get("이유")) for f in found])
        for no in (1, 2, 3):
            f = ok.get(no)
            t0, t1 = truth[str(no)]
            if f is None:
                continue
            check(f"[{variant}] {no}번 시작이 본문 근처", abs(f["start"] - t0) <= 12.0,
                  f"{f['start']} vs {t0}")
            check(f"[{variant}] {no}번 끝이 본문 근처", abs(f["end"] - t1) <= 14.0,
                  f"{f['end']} vs {t1}")
        # 예고(0:12)를 1번 시작으로 잡지 않았는지
        f1 = ok.get(1)
        check(f"[{variant}] 1번이 1분대(예고 아님)", f1 is not None and f1["start"] > 40.0,
              f1 and f1["start"])

    # 순차 — 2번이 1번보다 앞으로 튀지 않음
    words, total, truth = build_words()
    found = art.match_articles([(2, ART2), (1, ART1)], words, total=total)
    ok = [f for f in found if f.get("찾음")]
    check("번호 순서대로 찾음(입력 순서 무관)", ok and ok[0]["no"] == 1, str(found))
    check("2번이 1번 뒤", len(ok) == 2 and ok[1]["start"] >= ok[0]["end"] - 1.0,
          str([(f["no"], f["start"], f["end"]) for f in ok]))

    # 영상에 없는 기사 — 억지로 잡지 않고 못 찾음 + 가장 비슷한 곳
    absent = ("경남도, 농촌 버스 노선 확대\n"
              "경남도가 농촌 지역 버스 노선을 확대합니다. 올해 안에 노선 네 개를 새로 만듭니다.")
    got = art.match_articles([(4, absent)], words, total=total)
    check("없는 기사는 못 찾음", got and got[0]["찾음"] is False, str(got))
    check("못 찾은 이유에 일치율", "일치율" in (got[0].get("이유") or ""), got[0].get("이유"))


def test_phrase_hits():
    section("4) 문장 자리 찾기 — 여러 곳 · 예고는 낮은 비율")
    words, total, _truth = build_words()
    hits = art.phrase_hits(art.sentences(art._body(ART1))[0], words)
    check("문장 자리를 찾음", len(hits) >= 1, hits)
    best = max(hits, key=lambda h: h[2])
    check("본문 자리가 가장 높은 비율", abs(best[0] - 76.0) < 3.0, best)
    check("예고 자리는 본문보다 낮은 비율(또는 걸러짐)",
          all(h[2] < best[2] for h in hits if h[0] < 40.0), hits)
    small = [(0.0, 0.4, " 다른"), (0.4, 0.8, " 이야기")]
    check("짧은 영상은 결과 없음", art.phrase_hits("아주 긴 문장입니다 그래도 없습니다", small) == [])
    # 같은 문장을 두 번 말한 영상 — 두 자리 모두
    twice = ([(i * 0.5, i * 0.5 + 0.5, " " + w)
              for i, w in enumerate("기장군이 해안도로 야간 통제 구간을 늘립니다".split())]
             + [(30 + i * 0.5, 30 + i * 0.5 + 0.5, " " + w)
                for i, w in enumerate("기장군이 해안도로 야간 통제 구간을 늘립니다".split())])
    two = art.phrase_hits("기장군이 해안도로 야간 통제 구간을 늘립니다", twice)
    check("두 번 말하면 두 자리", len(two) == 2, two)


def test_report_lines():
    section("5) 진행 기록 — 어디서 찾았고 왜 못 찾았는지")
    words, total, _truth = build_words()
    found = art.match_articles([(1, ART1), (3, ART3)], words, total=total)
    lines = lm.found_report_lines(found, source="기사")
    joined = " | ".join(lines)
    check("찾은 구간마다 한 줄", any("구간 1:" in ln for ln in lines), lines)
    check("일치·문장 수를 남김", "일치" in joined and "문장" in joined, joined)
    check("시각을 분:초로", any(":" in ln for ln in lines), lines)
    miss = [{"no": 5, "찾음": False, "이유": "일치율이 낮습니다",
             "후보": [{"start": 204.0, "end": 230.0, "score": 0.41}]}]
    miss_lines = lm.found_report_lines(miss, source="기사")
    check("못 찾음 + 가장 비슷한 곳", "못 찾음" in miss_lines[0]
          and "가장 비슷한 곳" in miss_lines[0], miss_lines)
    check("후보 시각 표시", "3:24" in miss_lines[0], miss_lines)
    src = text_of("mode_ui.py")
    check("화면 로그도 후보를 남김", "다른 후보" in src and "가장 비슷한 곳" in src)
    check("패턴 로그에 문구", "시작 '" in text_of("landscape_maker.py"))


# ================================================================ 6) 화면
def test_screen():
    section("6) 실제 Tk 1440×900 · 1920×1080 — 시간칸·패턴 2줄·기사로 찾기")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — Xvfb 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    tmp = Path(tempfile.mkdtemp(prefix="sm147_state_"))
    state = tmp / "창설정.json"
    root = None
    try:
        loader = SourceFileLoader("sm147_app", str(HERE / "ShortsMaker.pyw"))
        spec = importlib.util.spec_from_loader("sm147_app", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        for n in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, n, lambda *a, **k: False)
        mod.STATE_FILE = state
        state.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        for _ in range(50):
            root.update()
            time.sleep(0.02)

        def row_font(ent):
            try:
                return tk.font.Font(font=ent.cget("font"))
            except Exception:
                import tkinter.font as tkfont
                return tkfont.nametofont("TkDefaultFont")

        def entry_fits(ent, text):
            """칸 폭(px)이 글자 폭 + 여백보다 넓은가"""
            f = row_font(ent)
            need = f.measure(text) + 8
            return ent.winfo_width() >= need, need, ent.winfo_width()

        for layout in ("3", "2"):
            app.layout = layout
            app.v_layout.set(layout)
            app.set_mode("land")
            app._rebuild_mode_ui()
            for _ in range(60):
                root.update()
                time.sleep(0.02)
            p = app.land_panel
            v = p.v
            v["s1_start"].set("13:48")
            v["s1_end"].set("1:23:45")
            v["s2_start"].set("00:12")
            v["s2_end"].set("01:59")          # 길이 01:47 이 저절로 계산됨
            for _ in range(40):
                root.update()
                time.sleep(0.02)
            for (i, name), want in (((1, "시작"), "13:48"), ((1, "끝"), "1:23:45"),
                                    ((2, "길이"), "01:47"), ((2, "시작"), "00:12")):
                ent = p.seg_entries[(i, name)]
                text_now = ent.get()
                ok, need, got = entry_fits(ent, text_now)
                check(f"{layout}단 {i}번 {name} '{text_now}' 안 잘림", ok,
                      f"필요 {need}px / 칸 {got}px")
            check(f"{layout}단 1번 시작 글자가 그대로", p.seg_entries[(1, "시작")].get() == "13:48",
                  p.seg_entries[(1, "시작")].get())
            check(f"{layout}단 1번 끝 글자가 그대로", p.seg_entries[(1, "끝")].get() == "1:23:45",
                  p.seg_entries[(1, "끝")].get())
            check(f"{layout}단 2번 길이 자동 계산", p.seg_entries[(2, "길이")].get() == "01:47",
                  p.seg_entries[(2, "길이")].get())
            # v1.4.9 — 패턴 줄은 없어졌습니다 (화면이 그만큼 짧아짐)
            check(f"{layout}단 패턴 칸 없음", not hasattr(p, "e_pat_start")
                  and not hasattr(p, "b_find_pattern"),
                  str([n for n in ("e_pat_start", "b_find_pattern") if hasattr(p, n)]))
            # v1.4.9 — 시작·끝 옆 [▶] 바로가기 단추가 두 단 모두 있어야 합니다
            for which in ("시작", "끝"):
                grp = p.seg_entries[(1, which)].master
                texts = []
                for ch in grp.winfo_children():
                    try:
                        texts.append(str(ch.cget("text")))
                    except Exception:
                        pass
                check(f"{layout}단 1번 {which} 옆 [▶]", "▶" in texts, texts)
            # [🔍 기사로 찾기] 가 카드 안에
            btn = None
            for info in app._cards_ui.get("segment", []):
                for ch in info["head"].winfo_children():
                    if ch.winfo_class() in ("Button", "TButton", "Label") and \
                            "구간 찾기" in str(ch.cget("text") if hasattr(ch, "cget") else ""):
                        btn = ch
            check(f"{layout}단 [구간 찾기] 단추가 있음", btn is not None)
            if btn is not None:
                check(f"{layout}단 [구간 찾기] 칸 안에 들어옴",
                      btn.winfo_rootx() + btn.winfo_width()
                      <= btn.master.winfo_rootx() + btn.master.winfo_width() + 1,
                      f"{btn.winfo_rootx() + btn.winfo_width()} / "
                      f"{btn.master.winfo_rootx() + btn.master.winfo_width()}")

        # 1920
        root.geometry("1920x1080+0+0")
        for layout in ("3", "2"):
            app.layout = layout
            app.set_mode("land")
            app._rebuild_mode_ui()
            for _ in range(60):
                root.update()
                time.sleep(0.02)
            p = app.land_panel
            bad = prev._widget_problems(app.body)
            check(f"1920 {layout}단 잘림 없음", not bad, str(bad[:3]))
    except Exception as e:
        import traceback
        check("화면 검사", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def test_source_markers():
    section("7) 소스 — v1.4.7 표시")
    ui = text_of("mode_ui.py")
    for need, why in (("_auto_width_entry", "시간 칸 폭 자동"),
                      ("v1.4.7 — 시간 칸이 좁아", "시간 칸 넓힌 기록"),
                      ("v1.4.9", "v1.4.9 표시"), ("_thumb_box_size", "썸네일 칸 비율"),
                      ("v1.5.2 — 3단에서도 **한 줄**", "3단 한 줄 구간"),
                      ("먼저 자리 잡게", "기사로 찾기 단추 자리")):
        check(f"mode_ui: {why}", need in ui)
    seg = text_of("article_segments.py")
    for need, why in (("phrase_hits", "문장 자리 찾기"), ("plan_article", "기사 배치 계획"),
                      ("_next_hit_of", "앞으로 이어지는 문장"), ("_prev_hit_of", "거슬러 올라가는 문장"),
                      ("문장 단위", "문장 단위 맞춤 설명"), ("숫자 사이나", "숫자 마침표 처리")):
        check(f"article_segments: {why}", need in seg)
    check("landscape_maker: 구간별 결과 줄", "def found_report_lines" in text_of("landscape_maker.py"))
    check("landscape_maker: 짝 못 찾은 끝 문구 안내",
          "시작 문구 짝을 못 찾았습니다" in text_of("landscape_maker.py"))


def main():
    prev.main()
    test_version_docs()
    test_sentences()
    test_match_engine()
    test_phrase_hits()
    test_report_lines()
    test_screen()
    test_source_markers()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL[-10:]:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
