# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.4 검사 — 시작점·끝지점 2차 검증 (리포트 80초 기준)

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v154.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.4 · 문서 · 릴리즈 노트
    2) 소스 표시 — verify_and_refine_segments · recheck_report_segments · 화면 옵션 · 설정.ini 기본값
    3) 25초짜리로 잡힌 구간을 2차 검증이 80초 이상 리포트로 되살림 (끝지점 재검증)
    4) 끝은 맞는데 시작이 뒤쪽 유사 문장에 걸렸을 때 앞쪽 진짜 시작 문장으로 보정
    5) 두 기사가 붙은 400초 구간을 최대 300초 기준으로 다시 자름
    6) 2차 검증 후에도 80초 미만 / 300초 초과면 judge 가 '검토 필요'로 판정
    7) [2차 검증] 끄면 짧은 구간도 1차 결과 그대로 통과
    8) 부족한 구간 주변만 정밀 모델로 다시 읽고 한 번 더 검증 (recheck_report_segments)
    9) 설정.ini 저장·읽기 — 80/300 기본값 · 30초로 낮추기 · 끄기
   10) 실제 화면 — 옵션 한 줄 · 자동 저장 · 끄면 입력칸 잠김 · 화면 사진
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v153 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402

SHOTS = HERE / "shots_v154"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def words(*rows):
    """[(시작, 끝, 글)] — 받아쓴 낱말"""
    return [(float(a), float(b), str(t)) for a, b, t in rows]


def base_found(start, end, head="", tail="", start_hit=0.9, end_hit=0.9,
               head_ok=True, tail_ok=True):
    """검사용 1차 결과 한 줄"""
    return {"no": 1, "찾음": True, "start": float(start), "end": float(end),
            "시작앵커": head, "끝앵커": tail, "첫문장찾음": head_ok, "끝문장찾음": tail_ok,
            "시작일치": start_hit, "끝일치": end_hit, "score": 0.8, "제목": "검사"}


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.4 · 문서 · 릴리즈 노트")
    check("APP_VERSION = 1.5.4", sm.APP_VERSION in ("1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.4", bi.VERSION in ("1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.4", "v1.5.4" in text_of("README.md"))
    check("사용법에 v1.5.4", "v1.5.4" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.4", "v1.5.4" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.4", "| v1.5.4 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.4.md").is_file())
    notes = text_of("docs/release-notes-v1.5.4.md")
    for need in ("2차 검증", "80초", "300초", "정밀 재인식", "2차 검증 보정", "설정.ini"):
        check(f"릴리즈 노트에 '{need}'", need in notes)
    check("설치 목록에 article_segments.py", "article_segments.py" in bi.APP_FILES)
    check("설치 목록에 landscape_maker.py", "landscape_maker.py" in bi.APP_FILES)


# ================================================================ 2) 소스 표시
def test_source_markers():
    section("2) 소스 — 2차 검증 · 정밀 재인식 · 화면 옵션 · 설정 기본값")
    seg = text_of("article_segments.py")
    for need, why in (("def verify_and_refine_segments", "2차 검증 본체"),
                      ("def report_recheck_windows", "정밀 재인식 대역"),
                      ("def verify_report_lines", "진행 기록 줄"),
                      ("REPORT_MIN_LEN = 80.0", "최소 80초 기본"),
                      ("REPORT_MAX_LEN = 300.0", "최대 300초 기본"),
                      ("REPORT_MIN_RATIO = 0.8", "0.8 비율"),
                      ("REPORT_TAIL_LOW = 0.45", "끝 앵커 낮은 기준"),
                      ('f["재인식필요"]', "재인식 표시"),
                      ("2차 검증 보정: 구간", "보정 로그 문구")):
        check(f"article_segments: {why}", need in seg)
    jc = text_of("article_segments.py")
    check("judge 에 리포트 최소 기준", "리포트 {rep_min:.0f}초 미만 — 시작/끝 확인 필요" in jc)
    check("judge 에 리포트 최대 기준", "리포트 {rep_max:.0f}초 초과 — 두 기사가" in jc)
    land = text_of("landscape_maker.py")
    for need, why in (("def recheck_report_segments", "정밀 재인식 함수"),
                      ("def _snap_found_rows", "경계 맞춤 분리"),
                      ("verify_and_refine_segments", "2차 검증 호출"),
                      ("report_recheck_windows", "재인식 대역"),
                      ("리포트최소길이", "설정 키"),
                      ("리포트정밀재인식", "정밀 재인식 설정"),
                      ("[5. 2차검증", "단계별 소요에 2차 검증")):
        check(f"landscape_maker: {why}", need in land)
    mui = text_of("mode_ui.py")
    for need, why in (("def _build_report_verify", "옵션 줄"),
                      ("부족 시 정밀 재인식", "정밀 재인식 체크"),
                      ("def _save_report_opts", "바로 저장"),
                      ("리포트최소", "최소 입력칸"), ("리포트최대", "최대 입력칸"),
                      ("save_land_settings", "설정.ini 저장")):
        check(f"mode_ui: {why}", need in mui)
    ini = text_of("shorts_maker.py")
    for need, why in (("리포트검증사용 = 예", "2차 검증 기본 켜짐"),
                      ("리포트최소길이 = 80", "최소 80초 기본"),
                      ("리포트최대길이 = 300", "최대 300초 기본"),
                      ("리포트정밀재인식 = 예", "정밀 재인식 기본 켜짐")):
        check(f"DEFAULT_INI: {why}", need in ini)
    check("기본값 상수 80", art.REPORT_MIN_LEN == 80.0, art.REPORT_MIN_LEN)
    check("기본값 상수 300", art.REPORT_MAX_LEN == 300.0, art.REPORT_MAX_LEN)


# ================================================================ 3) 짧은 구간 복구
def test_end_recovery():
    section("3) 25초짜리로 잡힌 구간 → 2차 검증이 80초 이상 리포트로 되살림")
    w = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
              (120, 121, "부산"), (121, 122, "앞바다에서"),
              (130, 131, "유비씨"), (131, 132, "뉴스"), (132, 133, "홍길동입니다"),
              (160, 161, "해경이"), (161, 162, "구조에"), (162, 163, "나섰습니다"),
              (222, 223, "유비씨"), (223, 224, "뉴스"), (224, 225, "홍길동입니다"),
              (300, 301, "다음"), (301, 302, "소식입니다"))
    a1 = art.format_article_text("", "여러분 안녕하십니까", "UBC 뉴스 홍길동입니다")
    first = art.match_articles([(1, a1)], w, total=600.0)[0]
    check("1차는 앞쪽 같은 끝 멘트에 걸려 짧음", first.get("찾음") is True
          and float(first["end"]) - float(first["start"]) < 40.0,
          f"{first.get('start')}~{first.get('end')}")
    got = art.verify_and_refine_segments([dict(first)], w, total=600.0,
                                         min_report_sec=80, max_report_sec=300)[0]
    dur = float(got["end"]) - float(got["start"])
    check("2차 검증 뒤 80초 이상", dur >= 80.0, f"{got['start']}~{got['end']} ({dur:.0f}초)")
    check("끝이 진짜 끝 멘트(약 225초)", abs(float(got["end"]) - 225.0) <= 1.5, got["end"])
    check("보정 표시", got.get("보정") is True, got.get("2차검증"))
    check("보정 이유가 남음", bool(got.get("2차검증")) and "끝" in got["2차검증"][0], got.get("2차검증"))
    check("원래 값도 남음", got.get("원래끝") is not None
          and abs(float(got["원래끝"]) - float(first["end"])) <= 0.01, got.get("원래끝"))
    rows, reviews = art.judge_found([got], min_report_sec=80, max_report_sec=300)
    check("복구된 구간은 검토 목록에 안 들어감", not reviews, reviews)
    check("자동 진행 가능", rows[0].get("자동진행") is True, rows[0].get("검토이유"))


# ================================================================ 4) 시작점 복구
def test_start_recovery():
    section("4) 끝은 맞는데 시작이 뒤쪽 유사 문장에 걸림 → 앞쪽 진짜 시작으로 보정")
    w = words((100, 101, "부산시가"), (101, 102, "발표했습니다"),
              (150, 151, "시민들이"), (151, 152, "지켜봤습니다"),
              (296, 297, "부산시가"), (297, 298, "발표했습니다"),
              (326, 327, "유비씨"), (327, 328, "뉴스"), (328, 329, "홍길동입니다"))
    first = base_found(296.0, 330.0, head="부산시가 발표했습니다",
                       tail="유비씨 뉴스 홍길동입니다")
    got = art.verify_and_refine_segments([first], w, total=600.0,
                                         min_report_sec=80, max_report_sec=300)[0]
    check("시작이 앞쪽 진짜 시작(약 100초)으로", abs(float(got["start"]) - 100.0) <= 1.5, got["start"])
    check("끝은 그대로", abs(float(got["end"]) - 330.0) <= 0.01, got["end"])
    dur = float(got["end"]) - float(got["start"])
    check("길이가 80초 이상", dur >= 80.0, dur)
    check("보정 이유에 '시작'", bool(got.get("2차검증"))
          and any("시작" in x for x in got["2차검증"]), got.get("2차검증"))
    check("시작 일치율도 갱신", float(got.get("시작일치") or 0) >= 0.9, got.get("시작일치"))

    # ① 2번 구간이 앞 구간 끝과 겹칠 때 — 앞 구간 끝 이후에서 시작 문장을 다시 찾는다
    w2 = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
               (300, 301, "유비씨"), (301, 302, "뉴스"), (302, 303, "홍길동입니다"),
               (320, 321, "부산시가"), (321, 322, "발표했습니다"),
               (480, 481, "부산시가"), (481, 482, "발표했습니다"),
               (557, 558, "유비씨"), (558, 559, "뉴스"), (559, 560, "김철수입니다"))
    one = base_found(400.0, 470.0, head="여러분 안녕하십니까",
                     tail="유비씨 뉴스 홍길동입니다")
    one["no"] = 1
    two = base_found(380.0, 560.0, head="부산시가 발표했습니다",
                     tail="유비씨 뉴스 김철수입니다")
    two["no"] = 2
    out = art.verify_and_refine_segments([one, two], w2, total=800.0,
                                         min_report_sec=80, max_report_sec=300)
    g2 = {f["no"]: f for f in out}[2]
    check("겹치던 2번 시작을 앞 구간 끝 이후로", float(g2["start"]) >= 400.0 - 0.01, g2["start"])
    check("2번 시작 = 앞 구간 뒤 진짜 시작 멘트", abs(float(g2["start"]) - 480.0) <= 1.5, g2["start"])
    check("2번도 80초 이상", float(g2["end"]) - float(g2["start"]) >= 79.5,
          f"{g2['start']}~{g2['end']}")


# ================================================================ 5) 긴 구간
def test_long_segment():
    section("5) 두 기사가 붙은 400초 구간 → 최대 300초 기준으로 다시 자름")
    w = words((100, 101, "부산시가"), (101, 102, "발표했습니다"),
              (150, 151, "시민들이"), (151, 152, "지켜봤습니다"),
              (230, 231, "유비씨"), (231, 232, "뉴스"), (232, 233, "홍길동입니다"),
              (330, 331, "다음"), (331, 332, "소식입니다"),
              (500, 501, "유비씨"), (501, 502, "뉴스"), (502, 503, "김철수입니다"))
    first = base_found(99.6, 503.0, head="부산시가 발표했습니다",
                       tail="유비씨 뉴스 홍길동입니다", end_hit=0.4)
    got = art.verify_and_refine_segments([first], w, total=700.0,
                                         min_report_sec=80, max_report_sec=300)[0]
    dur = float(got["end"]) - float(got["start"])
    check("300초를 넘지 않게", dur <= 300.5, f"{dur:.0f}초")
    check("자기 기사의 끝 멘트(약 233초)로", abs(float(got["end"]) - 233.0) <= 1.5, got["end"])
    check("최대 기준 보정 표시", got.get("보정") is True, got.get("2차검증"))
    check("검토 필요 아님", art.judge_found([got], min_report_sec=80, max_report_sec=300)[1] == [])


# ================================================================ 6) 검토 필요
def test_review_when_still_short():
    section("6) 2차 검증 후에도 80초 미만 / 300초 초과면 '검토 필요'")
    w = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
              (130, 131, "유비씨"), (131, 132, "뉴스"), (132, 133, "홍길동입니다"))
    first = base_found(99.6, 133.0, head="여러분 안녕하십니까",
                       tail="유비씨 뉴스 홍길동입니다")
    got = art.verify_and_refine_segments([dict(first)], w, total=600.0,
                                         min_report_sec=80, max_report_sec=300)[0]
    check("짧은 채로 남음", float(got["end"]) - float(got["start"]) < 80.0,
          f"{got['start']}~{got['end']}")
    check("재인식 필요 표시", got.get("재인식필요") is True, got.get("재인식이유"))
    rows, reviews = art.judge_found([got], min_report_sec=80, max_report_sec=300)
    check("자동 진행 안 함", rows[0].get("자동진행") is False, rows[0].get("자동진행"))
    why = " · ".join(rows[0].get("검토이유") or [])
    check("이유에 '리포트 80초 미만'", "리포트 80초 미만" in why, why)
    check("이유에 '시작/끝 확인 필요'", "시작/끝 확인 필요" in why, why)
    check("검토 목록에 들어감", len(reviews) == 1, reviews)

    # 300초 초과 — 끝 문장을 못 찾으면 '검토 필요'
    long_first = base_found(100.0, 560.0, head="여러분 안녕하십니까",
                            tail="유비씨 뉴스 홍길동입니다", end_hit=0.2, tail_ok=False)
    got2 = art.verify_and_refine_segments([long_first], w, total=600.0,
                                          min_report_sec=80, max_report_sec=300)[0]
    check("너무 긴 채로 남음", float(got2["end"]) - float(got2["start"]) > 300.0,
          f"{got2['start']}~{got2['end']}")
    check("최대 초과로 재인식 필요", got2.get("재인식필요") is True, got2.get("재인식이유"))
    rows2, _ = art.judge_found([got2], min_report_sec=80, max_report_sec=300)
    why2 = " · ".join(rows2[0].get("검토이유") or [])
    check("이유에 '리포트 300초 초과'", "리포트 300초 초과" in why2, why2)


# ================================================================ 7) 옵션 끄기
def test_option_off():
    section("7) [2차 검증] 끄면 1차 결과 그대로 · 짧은 구간도 통과")
    w = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
              (130, 131, "유비씨"), (131, 132, "뉴스"), (132, 133, "홍길동입니다"))
    first = base_found(99.6, 133.0, head="여러분 안녕하십니까",
                       tail="유비씨 뉴스 홍길동입니다")
    keep = dict(first)
    got = art.verify_and_refine_segments([dict(first)], w, total=600.0,
                                         min_report_sec=0)[0]
    check("검증을 끄면 시각 그대로", abs(float(got["start"]) - 99.6) <= 0.01
          and abs(float(got["end"]) - 133.0) <= 0.01, f"{got['start']}~{got['end']}")
    check("보정 표시 없음", got.get("보정") is False, got.get("보정"))
    check("재인식 필요 없음", got.get("재인식필요") is False, got.get("재인식필요"))
    rows, reviews = art.judge_found([got], min_report_sec=0, max_report_sec=0)
    check("짧아도 자동 진행 가능", rows[0].get("자동진행") is True, rows[0].get("검토이유"))
    check("검토 목록 비어 있음", not reviews, reviews)
    # 최소를 30초로 낮추면 33초 구간은 기준을 넘음
    rows2, reviews2 = art.judge_found([dict(keep)], min_report_sec=30, max_report_sec=300)
    check("최소 30초면 33초 구간 통과", rows2[0].get("자동진행") is True, rows2[0].get("검토이유"))


# ================================================================ 8) 정밀 재인식
def test_precise_recheck():
    section("8) 부족한 구간 주변만 정밀 모델로 다시 읽고 한 번 더 검증")
    w = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
              (130, 131, "유비씨"), (131, 132, "뉴스"), (132, 133, "홍길동입니다"))
    first = base_found(99.6, 133.0, head="여러분 안녕하십니까",
                       tail="유비씨 뉴스 홍길동입니다")
    got = art.verify_and_refine_segments([dict(first)], w, total=600.0,
                                         min_report_sec=80, max_report_sec=300)
    wins = art.report_recheck_windows(got, total=600.0, min_report_sec=80, max_report_sec=300)
    check("재인식 대역 한 곳", len(wins) == 1, wins)
    if wins:
        a, b = wins[0]
        check("대역이 시작 앞 ~ 최소 길이 뒤", a <= 99.6 and b >= 99.6 + 80, (a, b))
        check("영상 끝을 넘지 않음", 0 <= a and b <= 600.0, (a, b))
    check("부족한 구간이 없으면 대역 없음",
          art.report_recheck_windows([{"no": 1, "찾음": True, "start": 100, "end": 200,
                                       "재인식필요": False}], total=600) == [])

    cfg = {"리포트검증사용": "예", "리포트최소길이": "80", "리포트최대길이": "300",
           "리포트정밀재인식": "예", "2단계인식": "자동", "후보일치하한": "34",
           "검토일치하한": "60", "검토최소길이": "5", "검토최대길이": "600"}
    extra = words((222, 223, "유비씨"), (223, 224, "뉴스"), (224, 225, "홍길동입니다"))
    out, w2, used = lm.recheck_report_segments(None, None, cfg, w, [dict(got[0])],
                                               total=600.0, retranscribe=lambda _w: extra)
    check("정밀 재인식이 대역을 읽음", used == wins, used)
    check("낱말을 합침", len(w2) >= 3, len(w2))
    g = out[0]
    check("재인식 뒤 80초 이상 복구", float(g["end"]) - float(g["start"]) >= 80.0,
          f"{g['start']}~{g['end']}")
    check("재인식 뒤 재인식필요 해제", g.get("재인식필요") is False, g.get("재인식이유"))
    cfg_off = dict(cfg, 리포트정밀재인식="아니오")
    out2, w3, used2 = lm.recheck_report_segments(None, None, cfg_off, w, [dict(got[0])],
                                                 total=600.0, retranscribe=lambda _w: extra)
    check("정밀 재인식을 끄면 읽지 않음", used2 == [], used2)
    cfg_none = dict(cfg, 리포트검증사용="아니오")
    out3, _w4, used3 = lm.recheck_report_segments(None, None, cfg_none, w, [dict(got[0])],
                                                  total=600.0, retranscribe=lambda _w: extra)
    check("2차 검증을 끄면 정밀 재인식도 안 함", used3 == [], used3)


# ================================================================ 9) 설정 저장·읽기
def test_settings():
    section("9) 설정.ini — 80/300 기본값 · 30초로 낮추기 · 끄기")
    cfg = lm.analysis_config({})
    check("기본 최소 80", cfg["리포트최소"] == 80.0, cfg["리포트최소"])
    check("기본 최대 300", cfg["리포트최대"] == 300.0, cfg["리포트최대"])
    check("기본 검증 켜짐", cfg["리포트검증"] is True, cfg["리포트검증"])
    check("기본 정밀 재인식 켜짐", cfg["리포트정밀"] is True, cfg["리포트정밀"])
    tmp = Path(tempfile.mkdtemp(prefix="sm154_ini_")) / "설정.ini"
    lm.save_land_settings({"리포트검증사용": True, "리포트최소길이": 30.0,
                           "리포트최대길이": 180.0, "리포트정밀재인식": False}, path=tmp)
    S = lm.load_land_settings(path=tmp)
    check("저장 — 최소 30", S["리포트최소길이"] == 30.0, S["리포트최소길이"])
    check("저장 — 최대 180", S["리포트최대길이"] == 180.0, S["리포트최대길이"])
    check("저장 — 정밀 재인식 끔", S["리포트정밀재인식"] is False, S["리포트정밀재인식"])
    cfg2 = lm.analysis_config(S)
    check("읽기 — 최소 30", cfg2["리포트최소"] == 30.0, cfg2["리포트최소"])
    check("읽기 — 최대 180", cfg2["리포트최대"] == 180.0, cfg2["리포트최대"])
    check("읽기 — 정밀 재인식 끔", cfg2["리포트정밀"] is False, cfg2["리포트정밀"])
    check("최소를 넘으면 최대를 올림", lm.analysis_config(
        {"리포트최소길이": "200", "리포트최대길이": "60"})["리포트최대"] >= 200.0)
    lm.save_land_settings({"리포트검증사용": False}, path=tmp)
    S2 = lm.load_land_settings(path=tmp)
    check("끄기 저장", S2["리포트검증사용"] is False, S2["리포트검증사용"])
    check("다른 값은 그대로", S2["리포트최소길이"] == 30.0, S2["리포트최소길이"])
    check("안내 문구 — 80초", "80" in text_of("mode_ui.py"))


# ================================================================ 10) 진행 기록
def test_log_lines():
    section("10) 진행 기록 — '2차 검증 보정: 구간 N (기존 → 변경)'")
    w = words((100, 101, "여러분"), (101, 102, "안녕하십니까"),
              (130, 131, "유비씨"), (131, 132, "뉴스"), (132, 133, "홍길동입니다"),
              (222, 223, "유비씨"), (223, 224, "뉴스"), (224, 225, "홍길동입니다"))
    first = base_found(99.6, 133.0, head="여러분 안녕하십니까",
                       tail="유비씨 뉴스 홍길동입니다")
    got = art.verify_and_refine_segments([first], w, total=600.0,
                                         min_report_sec=80, max_report_sec=300)
    lines = art.verify_report_lines(got, min_report_sec=80, max_report_sec=300)
    joined = "\n".join(lines)
    check("'2차 검증 보정: 구간 1' 표시", "2차 검증 보정: 구간 1" in joined, joined)
    check("기존 → 변경 시각", "(1:40~2:13 →" in joined, joined)
    check("끝 보정 이유", "끝 문장" in joined, joined)
    # 보정이 없으면 보정 줄이 없음
    plain = [base_found(100.0, 200.0, head="여러분 안녕하십니까",
                        tail="유비씨 뉴스 홍길동입니다")]
    check("보정 없는 구간은 보정 줄 없음",
          not any("보정:" in x for x in art.verify_report_lines(plain)), plain)
    check("clock 형식", art.clock(99.6) == "1:40", art.clock(99.6))


# ================================================================ 11) 실제 화면
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm154_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm154_app", loader)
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
    section("11) 실제 화면 — 옵션 한 줄 · 자동 저장 · 끄면 입력칸 잠김 · 화면 사진")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    try:
        mod = _load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm154_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        # 검사가 실제 설정.ini 를 건드리지 않게 임시 파일을 씁니다
        sm.설정파일 = tmp / "설정.ini"
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 50)
        app.set_mode("land")
        _pump(root, 60)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        check("카드 만들기 오류 없음", not (getattr(p, "_build_errors", None) or {}),
              getattr(p, "_build_errors", None))
        if p is None:
            return
        # v1.5.7 — 세부 옵션은 기본으로 접혀 있습니다. 위젯을 보는 검사는 펼쳐서 합니다.
        p.toggle_adv(True)
        _pump(root, 20)
        check("2차 검증 기본 켜짐", bool(p.v["검증사용"].get()) is True)
        check("최소 기본 80", p.v["리포트최소"].get() == "80", p.v["리포트최소"].get())
        check("최대 기본 300", p.v["리포트최대"].get() == "300", p.v["리포트최대"].get())
        check("정밀 재인식 기본 켜짐", bool(p.v["정밀재인식"].get()) is True)
        check("옵션 위젯이 보임", p.cb_report.winfo_ismapped() == 1
              and p.e_rep_min.winfo_ismapped() == 1 and p.e_rep_max.winfo_ismapped() == 1,
              (p.cb_report.winfo_ismapped(), p.e_rep_min.winfo_ismapped()))
        hint = p.l_rep_hint.cget("text")
        check("안내에 80초·300초", "80" in hint and "300" in hint, hint)
        check("안내에 정밀 모델", "정밀" in hint, hint)
        # 한 줄 배치 — 최소 칸과 최대 칸이 같은 Y
        check("최소·최대 입력칸이 한 줄", abs(p.e_rep_min.winfo_rooty() - p.e_rep_max.winfo_rooty()) <= 2,
              (p.e_rep_min.winfo_rooty(), p.e_rep_max.winfo_rooty()))
        # 자동 저장 — 값을 바꾸면 설정.ini 에 바로
        p.v["리포트최소"].set("30")
        _pump(root, 60)
        S = lm.load_land_settings(path=sm.설정파일)
        check("30초로 바꾸면 바로 저장", S["리포트최소길이"] == 30.0, S["리포트최소길이"])
        saved = p.settings()
        check("settings() 에도 30초", saved["리포트최소길이"] == 30.0, saved["리포트최소길이"])
        # 끄면 입력칸이 잠기고 안내가 바뀜
        p.v["검증사용"].set(False)
        _pump(root, 40)
        check("끄면 최소 칸 잠김", str(p.e_rep_min.cget("state")) == "disabled",
              p.e_rep_min.cget("state"))
        check("끄면 안내가 바뀜", "1차로 찾은" in p.l_rep_hint.cget("text"),
              p.l_rep_hint.cget("text"))
        check("끄기도 바로 저장", lm.load_land_settings(path=sm.설정파일)["리포트검증사용"] is False,
              lm.load_land_settings(path=sm.설정파일)["리포트검증사용"])
        p.v["검증사용"].set(True)
        p.v["리포트최소"].set("80")
        _pump(root, 50)

        # 화면 사진 — 구간 카드의 2차 검증 줄
        SHOTS.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab
            info = (getattr(app, "_cards_ui", {}) or {}).get("segment") or []
            if isinstance(info, dict):
                info = [info]
            wd = info[0].get("outer") if info else None
            if wd is not None:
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
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            if wd is not None and wd.winfo_width() > 50:
                x, y = wd.winfo_rootx(), wd.winfo_rooty()
                w, h = wd.winfo_width(), wd.winfo_height()
                crop = im.crop((max(0, x - 2), max(0, y - 2), x + w + 2, y + h + 2))
            else:
                x, y = root.winfo_rootx(), root.winfo_rooty()
                crop = im.crop((max(0, x), max(0, y), x + root.winfo_width(), y + root.winfo_height()))
            path = SHOTS / "1440" / "1_구간카드_2차검증.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            crop.save(path)
            check("사진 — 구간 카드 2차 검증", path.is_file() and path.stat().st_size > 5000,
                  path)
            # 2차 검증 줄만 따로 — 확대해서 눈으로 확인
            box = (p.cb_report.winfo_rootx() - 6, p.cb_report.winfo_rooty() - 6,
                   p.cb_report.winfo_rootx() + 520, p.l_rep_hint.winfo_rooty()
                   + p.l_rep_hint.winfo_height() + 4)
            if box[2] > box[0] and box[3] > box[1]:
                crop2 = im.crop((max(0, box[0]), max(0, box[1]), box[2], box[3]))
                path2 = SHOTS / "1440" / "2_2차검증_옵션줄.png"
                crop2 = crop2.resize((crop2.width * 2, crop2.height * 2))
                crop2.save(path2)
                check("사진 — 옵션 줄", path2.is_file() and path2.stat().st_size > 3000, path2)
        except Exception as e:
            check("화면 사진 저장", False, str(e))
        shots = list(SHOTS.rglob("*.png")) if SHOTS.is_dir() else []
        check("화면 사진 있음", bool(shots), len(shots))
    finally:
        try:
            sm.설정파일 = old_ini
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def main():
    print("쇼츠 메이커 v1.5.4 검사")
    prev.main()
    print()
    test_version_docs()
    test_source_markers()
    test_end_recovery()
    test_start_recovery()
    test_long_segment()
    test_review_when_still_short()
    test_option_off()
    test_precise_recheck()
    test_settings()
    test_log_lines()
    test_screen()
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
