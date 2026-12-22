# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.3 검사 — 기사 칸 나누기 · 시작/끝 따로 찾기 · 2번 이후 구간 누락 수정

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v153.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.3 · 문서 · 릴리즈 노트
    2) 소스 표시 — 칸 나누기 · 앵커 따로 찾기 · 15초 여유 · 2단계 남은 대역
    3) 기사 칸 — 표 저장/읽기 · 예전 글 호환 · 제목·본문만 대조 · prompt 에서 표 제거
    4) [시작 문장]+[끝 문장] 2~3개가 제목으로 날아가지 않고 정확히 시작~끝으로 잡힘
    5) 1번 끝이 3초 늦게 잡혀도 2번이 15초 여유로 잡힘 · 전체 재탐색(floor=0) 경로
    6) 끝 문장만 있을 때 3초짜리 구간을 확정하지 않음(후보·안내)
    7) 2단계 인식 — 1단계가 놓친 기사의 남은 대역(빈 대역)을 정밀 인식 대상에 넣음
    8) 실제 화면 — 기사창 네 칸·[저장] 보임·저장 글에 표·유튜브 제목 자동 · 화면 사진
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v152 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import mode_ui                     # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def words(*rows):
    """[(시작, 끝, 글)] — 받아쓴 낱말"""
    return [(float(a), float(b), str(t)) for a, b, t in rows]


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.3 · 문서 · 릴리즈 노트")
    check("APP_VERSION = 1.5.3 이상", sm.APP_VERSION in ("1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.3 이상", bi.VERSION in ("1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.3", "v1.5.3" in text_of("README.md"))
    check("사용법에 v1.5.3", "v1.5.3" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.3", "v1.5.3" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.3", "| v1.5.3 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.3.md").is_file())
    notes = text_of("docs/release-notes-v1.5.3.md")
    for need in ("유튜브 제목", "시작 문장", "끝 문장", "기사 본문", "15초", "남은 대역"):
        check(f"릴리즈 노트에 '{need}'", need in notes)
    check("설치 목록에 article_segments.py", "article_segments.py" in bi.APP_FILES)


# ================================================================ 2) 소스 표시
def test_source_markers():
    section("2) 소스 — v1.5.3 표시(칸 나누기 · 앵커 · 15초 · 남은 대역)")
    seg = text_of("article_segments.py")
    for need, why in (("def article_fields", "칸 나누기 읽기"),
                      ("def format_article_text", "칸 나누기 저장"),
                      ("def _plan_structured", "시작·끝 따로 찾기"),
                      ("def _end_only_candidates", "끝 문장만 있을 때 후보"),
                      ("def _short_guard", "짧은 구간 안전장치"),
                      ("FLOOR_BACKUP = 15.0", "순차 검색 15초 여유"),
                      ("floor=0.0, min_len=min_len", "전체 재탐색"),
                      ("\"재탐색\": bool(retried)", "재탐색 표시")):
        check(f"article_segments: {why}", need in seg)
    land = text_of("landscape_maker.py")
    for need, why in (("def missing_bands", "빈 대역 계산"),
                      ("missed_out", "못 찾은 기사 전달"),
                      ("남은 대역도 함께 정밀 인식", "진행 기록 안내")):
        check(f"landscape_maker: {why}", need in land)
    mui = text_of("mode_ui.py")
    for need, why in (("art.format_article_text(", "저장 글에 표"),
                      ("유튜브 제목", "제목 칸"), ("시작 문장", "시작 칸"),
                      ("끝 문장", "끝 칸"), ("기사 본문 전문", "본문 칸")):
        check(f"mode_ui: {why}", need in mui)


# ================================================================ 3) 기사 칸
def test_fields():
    section("3) 기사 칸 — 표 저장·읽기 · 예전 글 호환 · 제목/본문만 대조")
    text = art.format_article_text("어선 침몰", "여러분 안녕하십니까",
                                   "ubc뉴스 홍길동입니다", "")
    check("네 칸 표로 저장", all(t in text for t in ("[유튜브 제목]", "[시작 문장]",
                                                    "[끝 문장]")), text)
    f = art.article_fields(text)
    check("제목 읽기", f["제목"] == "어선 침몰", f)
    check("시작 읽기", f["시작"] == "여러분 안녕하십니까", f)
    check("끝 읽기", f["끝"] == "ubc뉴스 홍길동입니다", f)
    check("구조 표시", f["구조"] is True, f)
    body = "부산 앞바다에서 어선이 침몰했습니다.\n해경이 구조에 나섰습니다."
    t2 = art.format_article_text("", "", "", body)
    f2 = art.article_fields(t2)
    check("본문은 줄을 그대로", f2["본문"] == body, f2["본문"])
    check("제목 칸이 비면 본문 첫 문장으로", art.article_title(t2).startswith("부산 앞바다"), art.article_title(t2))
    t3 = art.format_article_text("", "여러분 안녕하십니까", "", "")
    check("제목·본문이 없으면 시작 문장이 제목", art.article_title(t3) == "여러분 안녕하십니까",
          art.article_title(t3))
    check("본문 대조에서 표가 빠짐", "[유튜브 제목]" not in art._body(t2) and "부산" in art._body(t2),
          art._body(t2)[:40])

    # 예전 글 — 첫 줄=제목, 나머지=본문 (그대로)
    legacy = "[단독] 부산 앞바다 어선 침몰\n부산 앞바다에서 어선이 침몰했습니다."
    lf = art.article_fields(legacy)
    check("예전 글 — 제목 = 첫 줄", lf["제목"].startswith("[단독]"), lf)
    check("예전 글 — 본문 = 나머지", lf["본문"].startswith("부산 앞바다에서"), lf)
    check("예전 글 — 구조 아님", lf["구조"] is False, lf)
    check("예전 글 — 제목 그대로", art.article_title(legacy).startswith("[단독]"))
    check("한 줄 예전 글은 본문", art.article_fields("한 줄만")["본문"] == "한 줄만")

    # 초기 프롬프트 — 표를 빼고 실제 글만
    prompt = art.prompt_for([(1, t2)])
    check("prompt 에 표가 없음", "[기사 본문]" not in prompt and "부산" in prompt, prompt)
    check("prompt 150자 이내", len(prompt) <= art.MAX_PROMPT_CHARS, len(prompt))

    # 화면이 쓰는 이름
    check("split_fields = (제목, 시작, 끝, 본문)", art.split_fields(text)[0] == "어선 침몰",
          art.split_fields(text))


# ================================================================ 4) 2줄만 넣어도 시작~끝
def test_two_line_match():
    section("4) [시작 문장]+[끝 문장]만 넣어도 제목으로 안 날아가고 시작~끝으로 잡힘")
    w = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
              (120.0, 121.0, "부산"), (121.0, 122.0, "앞바다에서"),
              (150.0, 151.0, "어선이"), (151.0, 152.0, "침몰했습니다"),
              (222.0, 223.0, "유비씨"), (223.0, 224.0, "뉴스"), (224.0, 225.0, "홍길동입니다"),
              (300.0, 301.0, "다음"), (301.0, 302.0, "소식입니다"),
              (340.0, 341.0, "부산시가"), (341.0, 342.0, "발표했습니다"),
              (420.0, 421.0, "유비씨"), (421.0, 422.0, "뉴스"), (422.0, 423.0, "김철수입니다"))
    a1 = art.format_article_text("", "여러분 안녕하십니까", "UBC 뉴스 홍길동입니다")
    a2 = art.format_article_text("", "다음 소식입니다", "UBC 뉴스 김철수입니다")
    found = art.match_articles([(1, a1), (2, a2)], w, total=600.0)
    by = {f["no"]: f for f in found}
    check("1번 찾음", by[1].get("찾음") is True, by[1].get("이유"))
    check("2번 찾음(예전엔 2번부터 놓침)", by[2].get("찾음") is True, by[2].get("이유"))
    check("1번 시작 = 첫 멘트", abs(float(by[1]["start"]) - 100.0) <= 1.2, by[1]["start"])
    check("1번 끝 = 끝 멘트 끝", abs(float(by[1]["end"]) - 225.0) <= 1.2, by[1]["end"])
    check("2번 시작 = 둘째 시작 멘트", abs(float(by[2]["start"]) - 300.0) <= 1.2, by[2]["start"])
    check("2번 끝 = 둘째 끝 멘트", abs(float(by[2]["end"]) - 423.0) <= 1.2, by[2]["end"])
    check("1번이 2번보다 앞", by[1]["end"] <= by[2]["start"], f"{by[1]['end']} / {by[2]['start']}")
    check("제목은 시작 문장으로", by[1]["제목"] == "여러분 안녕하십니까", by[1]["제목"])

    # 세 구간
    a3 = art.format_article_text("", "부산시가 발표했습니다", "UBC 뉴스 김철수입니다")
    a2b = art.format_article_text("", "다음 소식입니다", "부산시가 발표했습니다")
    three = art.match_articles([(1, a1), (2, a2b), (3, a3)], w, total=600.0)
    b3 = {f["no"]: f for f in three}
    check("세 구간 모두 찾음", all(b3[i].get("찾음") for i in (1, 2, 3)),
          [b3[i].get("이유") for i in (1, 2, 3)])
    check("세 구간이 차례대로", b3[1]["end"] <= b3[2]["start"] and b3[2]["end"] <= b3[3]["start"],
          [(b3[i].get("start"), b3[i].get("end")) for i in (1, 2, 3)])

    # 예전 2줄 글도 첫 줄이 제목으로 빠지지 않음(앵커 후보)
    legacy = "여러분 안녕하십니까\nUBC 뉴스 홍길동입니다"
    lf = art.match_articles([(1, legacy)], w, total=600.0)[0]
    check("예전 2줄 글도 1번 찾음", lf.get("찾음") is True, lf.get("이유"))
    check("예전 2줄 글 — 3초가 아니라 100~225", lf.get("start") is not None
          and lf["end"] - lf["start"] > 60.0, f"{lf.get('start')}~{lf.get('end')}")


# ================================================================ 5) 2번 이후 누락
def test_second_article():
    section("5) 1번 끝이 3초 늦어도 2번을 찾음 — 15초 여유 · 전체 재탐색")
    check("여유값 15초", art.FLOOR_BACKUP == 15.0, art.FLOOR_BACKUP)
    # 1번 끝 멘트가 224.5 까지, 2번 시작 멘트가 222 에 시작(앵커가 3초 넘김)
    w = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
              (150.0, 151.0, "어선이"), (151.0, 152.0, "침몰했습니다"),
              (222.0, 223.0, "다음"), (223.0, 224.0, "소식입니다"),
              (224.0, 225.0, "유비씨"), (225.0, 226.0, "뉴스"), (226.0, 227.0, "홍길동입니다"),
              (300.0, 301.0, "부산시가"), (301.0, 302.0, "발표했습니다"),
              (380.0, 381.0, "유비씨"), (381.0, 382.0, "뉴스"), (382.0, 383.0, "김철수입니다"))
    a1 = art.format_article_text("", "여러분 안녕하십니까", "UBC 뉴스 홍길동입니다")
    a2 = art.format_article_text("", "다음 소식입니다", "UBC 뉴스 김철수입니다")
    found = art.match_articles([(1, a1), (2, a2)], w, total=600.0)
    by = {f["no"]: f for f in found}
    check("1번 찾음", by[1].get("찾음") is True, by[1].get("이유"))
    check("2번도 찾음(3초 겹침 허용)", by[2].get("찾음") is True, by[2].get("이유"))
    check("2번 시작이 1번 끝보다 15초 안쪽", by[2].get("start") is not None
          and float(by[2]["start"]) - float(by[1]["end"]) <= 15.0,
          f"{by[1].get('end')} / {by[2].get('start')}")
    check("2번이 통째로 빠지지 않음", by[2].get("end", 0) - by[2].get("start", 0) > 100.0,
          f"{by[2].get('start')}~{by[2].get('end')}")

    # 전체 재탐색 — 1번 끝이 아주 늦게(반복된 끝 멘트) 잡혀 2번이 15초 밖에 있는 경우
    w2 = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
               (200.0, 201.0, "다음"), (201.0, 202.0, "소식입니다"),
               (203.0, 204.0, "부산시가"), (204.0, 205.0, "발표했습니다"),
               (700.0, 701.0, "유비씨"), (701.0, 702.0, "뉴스"), (702.0, 703.0, "홍길동입니다"))
    a1b = art.format_article_text("", "여러분 안녕하십니까", "UBC 뉴스 홍길동입니다")
    a2b = art.format_article_text("", "다음 소식입니다", "부산시가 발표했습니다")
    got = art.match_articles([(1, a1b), (2, a2b)], w2, total=800.0)
    gb = {f["no"]: f for f in got}
    check("재탐색으로 2번을 찾음", gb[2].get("찾음") is True, gb[2].get("이유"))
    check("재탐색 표시가 남음", gb[2].get("재탐색") is True, gb[2].get("재탐색"))
    check("찾은 구간은 다시 앞 구간과 겹치지 않음",
          gb[1].get("end") is not None and gb[2].get("start") is not None
          and gb[1]["end"] <= gb[2]["start"] + 0.01,
          f"{gb[1].get('end')} / {gb[2].get('start')}")

    src = text_of("article_segments.py")
    check("15초 여유 주석", "직전 끝에서 **15초 앞까지만**" in src)
    check("전체 재탐색 주석", "0.0(전체 영상)에서 한 번 더" in src)


# ================================================================ 6) 3초짜리 구간 금지
def test_no_short_segment():
    section("6) 끝 문장만 있을 때 3초짜리 구간을 확정하지 않음")
    w = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
              (222.0, 223.0, "유비씨"), (223.0, 224.0, "뉴스"), (224.0, 225.0, "홍길동입니다"))
    only_end = art.format_article_text("", "", "UBC 뉴스 홍길동입니다", "")
    f = art.match_articles([(1, only_end)], w, total=600.0)[0]
    check("구간으로 확정하지 않음", f.get("찾음") is False, f.get("start") and f.get("end"))
    check("이유에 [시작 문장] 안내", "시작 문장" in (f.get("이유") or ""), f.get("이유"))
    check("후보는 남김(끝 문장 자리)", bool(f.get("후보")), f.get("후보"))
    if f.get("후보"):
        c = f["후보"][0]
        check("후보가 3초짜리가 아님", float(c["end"]) - float(c["start"]) >= 15.0,
              f"{c['start']}~{c['end']}")

    plan = art.plan_article(only_end, w)
    check("plan 단계에서도 못 찾음", plan.get("찾음") is False, plan.get("찾음"))

    # 기사가 한 문장뿐인 예전 글 — 끝 몇 초만 확정하지 않음
    one = art.match_articles([(1, "UBC 뉴스 홍길동입니다")], w, total=600.0)[0]
    check("한 문장 기사도 확정 안 함", one.get("찾음") is False, one.get("start"))
    check("이유가 '한 문장뿐'", "한 문장" in (one.get("이유") or ""), one.get("이유"))

    # 짧아도 시작·끝 두 앵커를 모두 찾으면 진짜 구간 — 살려야 함
    close = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
                  (104.0, 105.0, "유비씨"), (105.0, 106.0, "뉴스"), (106.0, 107.0, "홍길동입니다"))
    ff = art.plan_article(art.format_article_text("", "여러분 안녕하십니까",
                                                  "UBC 뉴스 홍길동입니다"), close)
    check("두 앵커를 찾은 짧은 구간은 살림", ff.get("찾음") is True, ff.get("이유"))

    # 본문이 있고 시작을 못 찾으면 본문 문장 차례로만 (2문장 이상)
    body = ("부산 앞바다에서 어선이 침몰했습니다. 해경이 구조에 나섰습니다. "
            "인명 피해는 아직 확인되지 않았습니다.")
    with_body = art.format_article_text("", "오늘의 첫 소식입니다", "UBC 뉴스 홍길동입니다", body)
    w3 = words((222.0, 223.0, "부산"), (223.0, 224.0, "앞바다에서"), (224.0, 225.0, "어선이"),
               (225.0, 226.0, "침몰했습니다"), (230.0, 231.0, "해경이"), (231.0, 232.0, "나섰습니다"),
               (260.0, 261.0, "유비씨"), (261.0, 262.0, "뉴스"), (262.0, 263.0, "홍길동입니다"))
    p3 = art.plan_article(with_body, w3)
    check("본문이 있으면 본문 문장으로 대신 찾음", p3.get("찾음") is True, p3.get("이유"))
    check("그때도 시작을 지어내지 않음(구간 길이 정상)", p3.get("end", 0) - p3.get("start", 1) > 10.0,
          f"{p3.get('start')}~{p3.get('end')}")


# ================================================================ 7) 2단계 남은 대역
def test_two_stage_missing():
    section("7) 2단계 인식 — 1단계가 놓친 기사의 남은 대역을 정밀 인식")
    check("빈 대역 — 찾은 뒤쪽이 남음", lm.missing_bands([(100.0, 150.0)], 600.0) == [(150.0, 600.0)],
          lm.missing_bands([(100.0, 150.0)], 600.0))
    check("빈 대역 — 앞도 남음", lm.missing_bands([(100.0, 150.0), (300.0, 400.0)], 600.0)
          == [(0.0, 100.0), (150.0, 300.0), (400.0, 600.0)],
          lm.missing_bands([(100.0, 150.0), (300.0, 400.0)], 600.0))
    check("다 덮었으면 빈 대역 없음", lm.missing_bands([(0.0, 600.0)], 600.0) == [])
    check("길이 모르면 빈 대역 없음", lm.missing_bands([(0.0, 10.0)], None) == [])

    w = words((100.0, 101.0, "여러분"), (101.0, 102.0, "안녕하십니까"),
              (150.0, 151.0, "어선이"), (151.0, 152.0, "침몰했습니다"),
              (222.0, 223.0, "유비씨"), (223.0, 224.0, "뉴스"), (224.0, 225.0, "홍길동입니다"))
    a1 = art.format_article_text("", "여러분 안녕하십니까", "UBC 뉴스 홍길동입니다")
    a2 = art.format_article_text("", "다음 소식입니다", "UBC 뉴스 김철수입니다")
    misses = []
    wins = lm.plan_windows([(1, a1), (2, a2)], w, pad=45.0, total=780.0, missed_out=misses)
    check("2번이 1단계에서 못 찾힘", 2 in misses, misses)
    check("1번 후보 창은 그대로", any(a <= 100.0 <= b for a, b in wins), wins)
    check("남은 대역(1번 뒤)도 넣음", any(a <= 700.0 <= b for a, b in wins), wins)
    check("영상 끝을 넘지 않음", all(0 <= a and b <= 780.0 for a, b in wins), wins)
    total_len = sum(b - a for a, b in wins)
    check("전체를 다 읽지는 않음", total_len < 780.0, total_len)

    wins2 = lm.plan_windows([(1, a1)], w, pad=45.0, total=780.0)
    check("다 찾으면 남은 대역을 안 넣음", all(not (a <= 700.0 <= b) for a, b in wins2), wins2)
    check("아무 후보도 없으면 빈 목록(전체 재인식)", lm.plan_windows(
        [(2, "영상에 없는 말입니다. 전혀 다른 기사입니다.")], [], total=780.0) == [])

    src = text_of("landscape_maker.py")
    check("2단계에서 missed_out 을 넘김", "missed_out=misses" in src)
    check("안내 문구", "찾지 못해 남은 대역도 함께 정밀 인식합니다" in src)


# ================================================================ 8) 실제 화면
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm153_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm153_app", loader)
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
    section("8) 실제 화면 — 기사창 네 칸 · 저장 글 · 유튜브 제목 · 화면 사진")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    try:
        mod = _load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm153_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 50)
        app.set_mode("land")
        _pump(root, 60)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        if p is None:
            return

        # 예전 글 하나 넣어 두고 창을 연다 — 첫 줄=제목 규칙으로 나뉘는지
        p.set_article(1, "[단독] 어선 침몰\n부산 앞바다에서 어선이 침몰했습니다.")
        dlg = mod.mode_ui.ArticleDialog(p, 2)
        _pump(root, 40)
        for w in dlg.win.winfo_children():
            w.update_idletasks()

        def labels(widget, out):
            for ch in widget.winfo_children():
                try:
                    if ch.winfo_class() in ("Label", "TLabel"):
                        out.append(str(ch.cget("text")))
                except Exception:
                    pass
                labels(ch, out)
            return out

        texts = " | ".join(labels(dlg.win, []))
        for need in ("유튜브 제목", "시작 문장", "끝 문장", "기사 본문 전문"):
            check(f"기사창에 [{need}] 칸", need in texts, texts[:160])
        check("기사창에 '2줄만 넣어도' 안내", "2줄만 넣어도" in texts)
        check("[저장]·[취소] 가 창 안에 보임", dlg.footer_visible() is True,
              f"{dlg.win.winfo_height()} / foot {dlg.foot.winfo_y()}+{dlg.foot.winfo_height()}")
        check("시작·끝 칸이 따로 있음", dlg.start_box is not dlg.end_box
              and dlg.start_box.winfo_ismapped() == 1 and dlg.end_box.winfo_ismapped() == 1)

        # 칸을 채우고 저장 → 표 붙은 글이 저장되고, 유튜브 제목이 비어 있으면 자동으로 채워짐
        dlg.title_var.set("")
        dlg._set_box(dlg.start_box, "여러분 안녕하십니까")
        dlg._set_box(dlg.end_box, "UBC 뉴스 홍길동입니다")
        dlg._set_box(dlg.body_box, "")
        dlg._on_change()
        dlg.save()
        _pump(root, 20)
        saved = p._articles.get(2) or ""
        check("저장 글에 [시작 문장] 표", "[시작 문장] 여러분 안녕하십니까" in saved, saved)
        check("저장 글에 [끝 문장] 표", "[끝 문장] UBC 뉴스 홍길동입니다" in saved, saved)
        check("제목 칸이 비면 제목 표를 안 만듦", "[유튜브 제목]" not in saved, saved)
        check("구간 카드의 유튜브 제목이 자동으로", p.v["yt2_title"].get() == "여러분 안녕하십니까",
              p.v["yt2_title"].get())
        check("기사 단추 표시가 바뀜", "여러분" in str(p.art_buttons[2].cget("text")),
              p.art_buttons[2].cget("text"))

        # 다시 열면 칸이 그대로 복원
        dlg2 = mod.mode_ui.ArticleDialog(p, 2)
        _pump(root, 30)
        check("다시 열어도 시작 칸 그대로", "여러분 안녕하십니까" in dlg2._box_text(dlg2.start_box),
              dlg2._box_text(dlg2.start_box))
        check("다시 열어도 끝 칸 그대로", "홍길동입니다" in dlg2._box_text(dlg2.end_box),
              dlg2._box_text(dlg2.end_box))
        check("다시 열어도 본문 칸 비어 있음", dlg2._box_text(dlg2.body_box) == "",
              dlg2._box_text(dlg2.body_box))

        # 화면 사진 — 기사창 네 칸
        out = HERE / "shots_v153" / "1440"
        out.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab
            dlg2._set_box(dlg2.start_box, "여러분 안녕하십니까. 오늘의 주요 뉴스입니다.")
            dlg2._set_box(dlg2.end_box, "○○○ 뉴스 홍길동입니다.")
            dlg2._set_box(dlg2.body_box, "부산 앞바다에서 어선이 침몰했습니다.\n"
                                         "해경이 구조에 나섰고, 인명 피해는 아직 확인되지 않았습니다.")
            dlg2.title_var.set("부산 앞바다 어선 침몰")
            dlg2._on_change()
            _pump(root, 30)
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            x, y = dlg2.win.winfo_rootx(), dlg2.win.winfo_rooty()
            w, h = dlg2.win.winfo_width(), dlg2.win.winfo_height()
            path = out / "1_기사창_네칸.png"
            im.crop((max(0, x - 4), max(0, y - 4), x + w + 4, y + h + 4)).save(path)
            check("사진 — 기사창 네 칸", path.is_file() and path.stat().st_size > 5000,
                  path)
        except Exception as e:
            check("화면 사진 저장", False, str(e))
        dlg2.win.destroy()
        _pump(root, 30)
        # 카드 사진은 창을 닫은 뒤에 (창이 떠 있으면 가려집니다)
        try:
            from PIL import ImageGrab
            info = (getattr(app, "_cards_ui", {}) or {}).get("segment") or []
            if isinstance(info, dict):
                info = [info]
            wd = info[0].get("outer") if info else None
            if wd is not None:
                # 카드가 보이도록 스크롤 (좌측 단은 Canvas 안에 있습니다)
                c = wd
                while c is not None and c.winfo_class() != "Canvas":
                    c = getattr(c, "master", None)
                if c is not None:
                    c.update_idletasks()
                    bbox = c.bbox("all")
                    total_y = (bbox[3] - bbox[1]) if bbox else 0
                    if total_y > 0:
                        y = wd.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
                        c.yview_moveto(max(0.0, min(0.95, (y - 40) / total_y)))
                        _pump(root, 30)
            _pump(root, 20)
            im2 = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            p2 = out / "2_구간카드_기사표시.png"
            if wd is not None and wd.winfo_width() > 50:
                a2, b2 = wd.winfo_rootx(), wd.winfo_rooty()
                w3, h3 = wd.winfo_width(), wd.winfo_height()
                crop = im2.crop((max(0, a2), max(0, b2), a2 + w3, b2 + h3)).convert("L")
            else:
                x, y = root.winfo_rootx(), root.winfo_rooty()
                w, h = root.winfo_width(), root.winfo_height()
                crop = im2.crop((max(0, x), max(0, y), x + w, y + h)).convert("L")
            crop.save(p2)
            lo, hi = crop.getextrema()
            check("사진 — 구간 카드 기사 표시", p2.is_file() and hi > 60,
                  f"{p2.name} {lo}~{hi}")
        except Exception as e:
            check("화면 사진 저장", False, str(e))

        shots = list((HERE / "shots_v153").rglob("*.png")) if (HERE / "shots_v153").is_dir() else []
        check("화면 사진 있음", bool(shots), len(shots))
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def main():
    print("쇼츠 메이커 v1.5.3 검사")
    prev.main()
    print()
    test_version_docs()
    test_source_markers()
    test_fields()
    test_two_line_match()
    test_second_article()
    test_no_short_segment()
    test_two_stage_missing()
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
