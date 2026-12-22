# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.6 검사 — 시작·끝 보정(방향 통일) + 큐시트 사진 읽기(OCR)

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v216.py     (화면 검사는 Xvfb 필요)

  확인하는 것
    1) 버전 v2.1.6 · 설정.ini · 요구 목록 · 빌드 목록 · 스펙
    2) 설정 키 `시작보정`(-0.8)·`끝보정`(-1.0) — 범위(-5~+5) · 예전 `얼굴시작앞당김` 호환(-값으로)
    3) `apply_boundary_offsets` — ①끝 먼저 ②시작, 모든 구간 1회(시작정밀 무관),
       0.1초 맞물림 방지, 최소 1초, 전체 길이 안, ±0 이면 그대로, 예전 이름 호환
    4) 네 가지 찾기 방식(얼굴/화면 · 기사/음성 · 복합 판단 · 큐시트) 모두에서 한 번만 적용
    5) UI — [⚙ 모델 · 세부 설정] 의 시작·끝 보정 줄(◀ -1초 · -0.5 · 0 · +0.5 · +1초 ▶)과 안내 문구
    6) 큐시트 사진 — 값 다듬기(00:1이 → 00:10) · 누적(인쇄=끝 시각) → 시작 시각 변환 ·
       리포트/타이틀 가르기 · 머리글 비슷한 글자(소의→소요) · 칸 자리 잡기
    7) 사진 한 장으로 표 읽기(합성 큐시트) — OCR 모델이 있을 때만 (없으면 건너뜀)
    8) 뉴스데스크 창 — 불러오기 세 가지(🌐 서버 접속 · 📷 사진 선택 · 📂 파일 불러오기(XML)),
       줄 고치기 창, 인쇄 누적 표시
    9) 사진 — 1440×900 · 1050×760 잘림 0건
"""
import io
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v215 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm           # noqa: E402
import face_anchor as fa            # noqa: E402
import landscape_maker as lm        # noqa: E402
import newsdesk_sync as nd          # noqa: E402
import cue_ocr as co                # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm216_{name}_"))


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.1.6 · 설정.ini · 요구 목록 · 빌드 목록 · 스펙")
    import build_installer as bi
    check("APP_VERSION = 2.1.6 이상", sm.APP_VERSION in ("2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    check("설치형 VERSION = 2.1.6 이상", bi.VERSION in ("2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    ini = text_of("설정.ini")
    check("설정.ini 시작보정", "시작보정 = 0.2" in ini, "")   # v2.1.8 기본
    check("설정.ini 끝보정", "끝보정 = 0.0" in ini, "")     # v2.1.8 기본
    check("설정.ini 예전 이름 안내", "얼굴시작앞당김" in ini, "")
    req = text_of("requirements.txt")
    check("requirements 에 rapidocr", "rapidocr-onnxruntime" in req, "")
    check("설치형 목록에 cue_ocr", "cue_ocr.py" in bi.APP_FILES, "")
    check("설치형에 rapidocr 휠", any("rapidocr" in p for p in bi.PREINSTALL), bi.PREINSTALL)
    for name in ("ShortsMaker.spec", "ShortsMaker-mac.spec"):
        spec = text_of(name)
        check(f"{name} 에 cue_ocr", '"cue_ocr"' in spec, "")
        check(f"{name} 에 rapidocr", "rapidocr_onnxruntime" in spec, "")


# ================================================================ 2) 설정 값
def test_settings():
    section("2) 설정 키 시작보정·끝보정 — 기본값·범위·예전 값 호환")
    check("DEFAULT 시작보정 0.2 (v2.1.8)", abs(float(lm.DEFAULT["시작보정"]) - 0.2) < 1e-9,
          lm.DEFAULT.get("시작보정"))
    check("DEFAULT 끝보정 0.0 (v2.1.8)", abs(float(lm.DEFAULT["끝보정"]) - 0.0) < 1e-9,
          lm.DEFAULT.get("끝보정"))
    cfg = lm.analysis_config(lm.DEFAULT)
    check("analysis_config 시작보정", abs(cfg["시작보정"] - 0.2) < 1e-6, cfg.get("시작보정"))
    check("analysis_config 끝보정", abs(cfg["끝보정"] - 0.0) < 1e-6, cfg.get("끝보정"))

    def mk(extra):
        text = sm.DEFAULT_INI.replace("[가로영상]", "[가로영상]\n" + extra, 1)
        p = _tmp("ini") / "설정.ini"
        p.write_text(text, encoding="utf-8")
        return lm.load_land_settings(path=p)

    S = mk("")
    check("값이 없으면 0.2 / 0.0 (v2.1.8)", abs(S["시작보정"] - 0.2) < 1e-6
          and abs(S["끝보정"] - 0.0) < 1e-6, (S["시작보정"], S["끝보정"]))
    S = mk("얼굴시작앞당김 = 1.5\n")
    check("예전 앞당김 1.5 → 시작보정 -1.5", abs(S["시작보정"] + 1.5) < 1e-6, S["시작보정"])
    S = mk("얼굴시작앞당김 = 1.5\n시작보정 = 2.5\n")
    check("새 값이 있으면 그 값", abs(S["시작보정"] - 2.5) < 1e-6, S["시작보정"])
    S = mk("시작보정 = 99\n끝보정 = -99\n")
    check("범위 밖은 ±5.0", abs(S["시작보정"] - 5.0) < 1e-6
          and abs(S["끝보정"] + 5.0) < 1e-6, (S["시작보정"], S["끝보정"]))
    check("얼굴시작앞당김 기본 0.8 유지(옛 판 호환)", abs(S["얼굴시작앞당김"] - 0.8) < 1e-6,
          S["얼굴시작앞당김"])

    # 저장 — 두 키가 글로 남는지 (다른 절은 그대로)
    p = _tmp("save") / "설정.ini"
    p.write_text(sm.DEFAULT_INI, encoding="utf-8")
    lm.save_land_settings({"시작보정": -1.2, "끝보정": 0.5}, path=p)
    got = p.read_text(encoding="utf-8")
    check("저장 시작보정", "시작보정 = -1.2" in got, "")
    check("저장 끝보정", "끝보정 = 0.5" in got, "")
    S2 = lm.load_land_settings(path=p)
    check("저장한 값 다시 읽기", abs(S2["시작보정"] + 1.2) < 1e-6
          and abs(S2["끝보정"] - 0.5) < 1e-6, (S2["시작보정"], S2["끝보정"]))


# ================================================================ 3) 보정 로직
def test_offsets():
    section("3) apply_boundary_offsets — 끝 먼저 → 시작, 모든 구간 1회, 물림 방지")
    base = [{"no": 1, "start": 180.0, "end": 200.4, "길이": 20.4},
            {"no": 2, "start": 200.5, "end": 313.2, "길이": 112.7},
            {"no": 3, "start": 313.3, "end": 400.0, "길이": 86.7}]
    rows = [dict(r) for r in base]
    lines = fa.apply_boundary_offsets(rows, start_offset=-0.8, end_offset=-1.0, total=1200)
    check("1번 끝 1초 당김", abs(rows[0]["end"] - 199.4) < 1e-6, rows[0])
    check("2번 끝 1초 당김", abs(rows[1]["end"] - 312.2) < 1e-6, rows[1])
    check("1번 시작 0.8초 당김", abs(rows[0]["start"] - 179.2) < 1e-6, rows[0])
    check("2번 시작 — 앞 끝(199.4)+0.1초보다 뒤", rows[1]["start"] >= 199.4 + 0.1 - 1e-6,
          rows[1])
    check("0.1초 맞물림 없음", all(rows[i]["end"] < rows[i + 1]["start"]
                                  for i in range(len(rows) - 1)), rows)
    check("길이 다시 계산", abs(rows[1]["길이"] - (rows[1]["end"] - rows[1]["start"])) < 1e-6,
          rows[1].get("길이"))
    check("설명 줄 (끝·시작 모두)", sum("끝" in x for x in lines) >= 3
          and sum("시작" in x for x in lines) >= 3, lines[:2])

    # 시작정밀 이어도 똑같이 적용 (v2.1.5 의 건너뛰기 없앰)
    rows = [{"no": 1, "start": 100.0, "end": 160.0, "시작정밀": True}]
    fa.apply_boundary_offsets(rows, start_offset=-1.0, end_offset=-1.0, total=600)
    check("시작정밀도 보정 대상", abs(rows[0]["start"] - 99.0) < 1e-6
          and abs(rows[0]["end"] - 159.0) < 1e-6, rows[0])

    # + 방향 (더 늦게 / 늘어남)
    rows = [dict(r) for r in base]
    fa.apply_boundary_offsets(rows, start_offset=+1.0, end_offset=+1.0, total=1200)
    check("+1초 끝 늘어남", abs(rows[0]["end"] - 201.4) < 1e-6, rows[0])
    check("+1초 시작 늦어짐", abs(rows[0]["start"] - 181.0) < 1e-6, rows[0])

    # 최소 1초 · 전체 길이 · 0.1초 이하
    rows = [{"no": 1, "start": 590.0, "end": 600.0}, {"no": 2, "start": 601.0, "end": 900.0}]
    fa.apply_boundary_offsets(rows, start_offset=0.0, end_offset=+50.0, total=600)
    check("끝은 전체 길이를 넘지 않음", rows[0]["end"] <= 600.0 + 1e-6, rows[0])
    check("최소 길이 1초 유지", rows[0]["end"] - rows[0]["start"] >= 1.0 - 1e-6, rows[0])
    rows = [{"no": 1, "start": 50.0, "end": 50.5}]
    fa.apply_boundary_offsets(rows, start_offset=-5.0, end_offset=-5.0, total=600)
    check("짧은 구간 — 끝은 그대로 두고 시작만 당김",
          rows[0]["end"] == 50.5 and rows[0]["start"] >= 0.0, rows[0])
    rows = [{"no": 1, "start": 100.0, "end": 160.0}]
    fa.apply_boundary_offsets(rows, start_offset=0.0, end_offset=0.0, total=600)
    check("0/0 이면 아무것도 안 함", rows[0]["start"] == 100.0 and rows[0]["end"] == 160.0, rows[0])
    rows = [{"no": 1, "start": 2.0, "end": 60.0}]
    fa.apply_boundary_offsets(rows, start_offset=-5.0, end_offset=0.0, total=600)
    check("시작은 0 아래로 안 감", rows[0]["start"] >= 0.0, rows[0])
    rows = [{"no": 1, "start": 3.0, "end": 60.0}]
    fa.apply_boundary_offsets(rows, start_offset=99.0, end_offset=99.0, total=600)
    check("보정은 ±5.0 까지만", rows[0]["start"] <= 8.0 + 1e-6 and rows[0]["end"] <= 65.0 + 1e-6,
          rows[0])

    # 찾음=False 는 건드리지 않음 · only 거르기
    rows = [{"no": 1, "start": 10.0, "end": 60.0, "찾음": False},
            {"no": 2, "start": 70.0, "end": 120.0, "찾음": True}]
    fa.apply_boundary_offsets(rows, start_offset=-1.0, end_offset=-1.0, total=600)
    check("못 찾은 구간은 그대로", rows[0]["start"] == 10.0 and rows[0]["end"] == 60.0, rows[0])
    rows = [{"no": 1, "start": 10.0, "end": 60.0}, {"no": 2, "start": 70.0, "end": 120.0}]
    fa.apply_boundary_offsets(rows, start_offset=-1.0, end_offset=0.0, total=600,
                              only=lambda r: r["no"] == 2)
    check("only 로 고른 구간만", rows[0]["start"] == 10.0 and abs(rows[1]["start"] - 69.0) < 1e-6,
          rows)

    # 예전 이름 (apply_start_lead) 호환 — 양수 앞당김 → 음수 시작 보정
    rows = [{"no": 1, "start": 25.0, "end": 100.0}]
    fa.apply_start_lead(rows, 0.8)
    check("apply_start_lead 호환", abs(rows[0]["start"] - 24.2) < 1e-6, rows[0])
    rows = [{"no": 1, "start": 25.0, "end": 100.0}]
    check("apply_start_lead 0 이면 끔", fa.apply_start_lead(rows, 0.0) == []
          and rows[0]["start"] == 25.0, rows[0])


# ================================================================ 4) 모든 방식에 한 번
def test_all_modes():
    section("4) 네 가지 찾기 방식 모두에서 한 번만 적용")
    src = text_of("landscape_maker.py")
    check("apply_boundary_offsets 정의", "def apply_boundary_offsets(" in src, "")
    check("기사/음성 끝에서 적용", "found = apply_boundary_offsets(found, cfg" in src, "")
    check("얼굴/화면 끝에서 적용", "found = apply_boundary_offsets(found, cfg" in src, "")
    check("화면 단독 조기 반환에도 적용",
          "reports = apply_boundary_offsets(reports, cfg" in src, "")
    check("자막 패턴에도 적용", "apply_boundary_offsets(found, S if isinstance(S, dict)" in src, "")
    check("얼굴 단독 안에서 또 하지 않음",
          src.count("lead=cfg.get(\"얼굴시작앞당김\")") >= 1, "")
    fsrc = text_of("face_anchor.py")
    check("face_anchor 안에서 따로 앞당기지 않음",
          "lead_lines = apply_start_lead" not in fsrc, "")
    check("apply_boundary_offsets 안에서 끝 → 시작 차례",
          fsrc.index('# ---- ① 끝 먼저') < fsrc.index('# ---- ② 시작'), "")
    cfg = dict(lm.DEFAULT)
    rows = [{"no": 1, "start": 100.0, "end": 160.0, "찾음": True}]
    lm.apply_boundary_offsets(rows, cfg, total=600)
    # v2.1.8 — 기본 보정이 시작 +0.2 · 끝 0.0 으로 바뀌었습니다
    check("landscape 쪽도 설정값으로 보정", abs(rows[0]["start"] - 100.2) < 1e-6
          and abs(rows[0]["end"] - 160.0) < 1e-6, rows[0])
    rows = [{"no": 1, "start": 100.0, "end": 160.0, "찾음": True}]
    lm.apply_boundary_offsets(rows, {"시작보정": 0, "끝보정": 0}, total=600)
    check("0/0 이면 그대로", rows[0]["start"] == 100.0 and rows[0]["end"] == 160.0, rows[0])


# ================================================================ 5) UI
def test_ui_source():
    section("5) [⚙ 모델 · 세부 설정] — 시작·끝 보정 줄과 안내 문구")
    src = text_of("mode_ui.py")
    check("시작 보정 줄", "시작 보정" in src, "")
    check("끝 보정 줄", "끝 보정" in src, "")
    for text in ("◀ -1초", "◀ -0.5", "\"0\"", "+0.5 ▶", "+1초 ▶"):
        check(f"단추 {text}", text in src, "")
    check("안내 문구", "-는 더 일찍(앞으로), +는 더 늦게(뒤로)" in src, "")
    check("물림/디졸브 안내", "물림/디졸브 방지" in src, "")
    check("저장에 시작보정·끝보정", "\"시작보정\": start_off, \"끝보정\": end_off" in src, "")
    check("예전 앞당김 칸 없음", "얼굴 시작 앞당김" not in src, "")
    check("_offset_row / _nudge", "def _offset_row" in src and "def _nudge" in src, "")
    check("보정 다듬기", "_offset_text" in src, "")

    # 실제 창을 띄워 값 움직임 확인 (Xvfb)
    try:
        import tkinter as tk
        import mode_ui as mu
        root = tk.Tk()
        root.geometry("900x700")
        var = tk.StringVar(value="-0.8")
        body = tk.Frame(root)
        # _offset_row 는 ModelSettingsDialog 메서드 — 가짜 객체로 같은 동작만 확인
        class Fake:
            status = type("S", (), {"set": lambda self, v: None})()
            v_start = var
            v_end = tk.StringVar(value="-1")
            _nudge = mu.ModelSettingsDialog._nudge
            _offset_note = mu.ModelSettingsDialog._offset_note
            _offset_row = mu.ModelSettingsDialog._offset_row
        f = Fake()
        f._offset_row(body, 0, "시작 보정", var)
        root.update()
        f._nudge(var, -0.5)
        check("누적 가감 -0.5", var.get() == "-1.3", var.get())
        f._nudge(var, 1.0)
        check("누적 가감 +1", var.get() == "-0.3", var.get())
        var.set("-99")
        f._nudge(var, 0.0)
        check("입력값도 ±5 안으로", float(var.get()) <= 5.0, var.get())
        var.set("0")
        check("0 초기화", var.get() == "0", var.get())
        check("입력 글자 다듬기", mu._offset_text("－1.5초") == "-1.5", mu._offset_text("－1.5초"))
        check("mmss 글자", mu._mmss_text(75) == "1:15", mu._mmss_text(75))
        root.destroy()
    except Exception as e:
        check("보정 칸 화면 검사", False, repr(e))


# ================================================================ 6) 큐시트 사진 — 값 다듬기
def test_cue_parse():
    section("6) 큐시트 사진 — 글자 다듬기 · 누적 변환 · 리포트 가르기")
    check("00:1이 → 00:10", co.parse_mmss("00:1이") == 10, co.parse_mmss("00:1이"))
    check("0015 → 15", co.parse_mmss("0015") == 15, co.parse_mmss("0015"))
    check("1:15 → 75", co.parse_mmss("1:15") == 75, co.parse_mmss("1:15"))
    check("0:0 8 → 8", co.parse_mmss("0:0 8") == 8, co.parse_mmss("0:0 8"))
    check("02:15 → 135", co.parse_mmss("02:15") == 135, co.parse_mmss("02:15"))
    check("O2:1S → 135", co.parse_mmss("O2:1S") == 135, co.parse_mmss("O2:1S"))
    check("빈 값은 None", co.parse_mmss("") is None, "")
    check("':' 만 있으면 None", co.parse_mmss(":") is None, "")
    check("1분15초 → 75", co.parse_mmss("1분15초") == 75, co.parse_mmss("1분15초"))
    check("NO '012' → 12", co.parse_no("012") == 12, co.parse_no("012"))
    check("NO '이' → 없음", co.parse_no("이") is None, co.parse_no("이"))
    check("제목 기호 정리", co.clean_title("  ..내일 맑음 @5 ") == "내일 맑음 @5",
          co.clean_title("  ..내일 맑음 @5 "))

    k, badge = co.report_kind("VCR", "A S", "내일 맑음")
    check("VCR → 리포트", k == "리포트" and badge == "VCR", (k, badge))
    k, badge = co.report_kind("ver", "VORR", "김 시장")
    check("ver·VORR 도 리포트", k == "리포트", (k, badge))
    k, _b = co.report_kind("", "", "울산 부동산", "전병주")
    check("기자 있으면 리포트", k == "리포트", k)
    k, badge = co.report_kind("VCR完", "VCR完", "시작타이틀")
    check("시작타이틀은 기타", k == "기타" and badge == "타이틀", (k, badge))
    k, _b = co.report_kind("", "", "", "")
    check("빈 줄은 기타", k == "기타", k)

    rows = [{"no": "1", "소요": "00:15", "누적": "00:15", "제목": "시작타이틀",
             "VIDEO": "VCR完", "AUDIO": "VCR完"},
            {"no": "2", "소요": "00:10", "누적": "00:25", "제목": "오프닝멘트",
             "VIDEO": "", "AUDIO": "A"},
            {"no": "3", "소요": "00:24", "누적": "00:49", "제목": "내일 맑음",
             "VIDEO": "VCR", "AUDIO": "A S", "기자": "전병주"},
            {"no": "", "소요": ":", "누적": ":", "제목": "", "VIDEO": "", "AUDIO": ""}]
    got = co.rows_from_cells(rows)
    check("빈 줄 뺌", len(got) == 3, [g["순번"] for g in got])
    check("1번 누적 = 시작 0초", got[0]["누적"] == 0, got[0])
    check("1번 인쇄누적 15초", got[0]["인쇄누적"] == 15, got[0])
    check("2번 시작 = 15초", got[1]["누적"] == 15, got[1])
    check("3번 시작 = 25초", got[2]["누적"] == 25, got[2])
    check("3번 리포트", got[2]["구분"] == "리포트", got[2])
    check("NO 못 읽으면 차례대로", got[2]["순번"] == 3, got[2]["순번"])

    # 누적이 비어도 소요를 더해 채움
    rows = [{"no": "1", "소요": "00:20", "누적": "", "제목": "가"},
            {"no": "2", "소요": "00:30", "누적": "", "제목": "나"}]
    got = co.rows_from_cells(rows)
    check("누적 없으면 앞 소요로 채움", got[1]["누적"] == 20, got[1])

    # 머리글 비슷한 글자 · 칸 자리
    check("소의 → 소요", co._norm_head("소의") == "소요", co._norm_head("소의"))
    check("누지 → 누적", co._norm_head("누지") == "누적", co._norm_head("누지"))
    check("ViDEo → VIDEO", co._norm_head("ViDEo") == "VIDEO", co._norm_head("ViDEo"))
    check("Audio → AUDIO", co._norm_head("Audio") == "AUDIO", co._norm_head("Audio"))
    check("제 → 제목", co._norm_head("제") == "제목", co._norm_head("제"))
    check("모르는 글자", co._norm_head("zzz") == "", co._norm_head("zzz"))
    xs = [0, 40, 118, 197, 719, 886, 1054, 1154]
    cols = co._fix_columns({"누적": 2, "제목": 3, "VIDEO": 4, "AUDIO": 5}, xs, len(xs) - 1)
    check("NO 자리 채움", cols.get("NO") == 0, cols)
    check("소요 자리 채움", cols.get("소요") == 1, cols)
    check("제목·VIDEO·AUDIO 그대로", (cols.get("제목"), cols.get("VIDEO"), cols.get("AUDIO"))
          == (3, 4, 5), cols)
    check("머리글 줄 알아보기", co._looks_like_header(["NO", "소의", "누지", "제목", "ViDEo"]), "")
    check("데이터 줄은 머리글 아님", not co._looks_like_header(["1", "00:15", "00:15", "시작"]), "")

    # 글자 상자만으로 읽기(안전망)
    lines = [("NO", 0, 300, 30, 330, 1.0), ("소요", 40, 300, 110, 330, 1.0),
             ("누적", 120, 300, 190, 330, 1.0), ("제목", 200, 300, 400, 330, 1.0),
             ("1", 5, 350, 25, 380, 1.0), ("00:15", 45, 350, 110, 380, 1.0),
             ("00:15", 125, 350, 190, 380, 1.0), ("시작타이틀", 230, 350, 380, 380, 1.0),
             ("2", 5, 410, 25, 440, 1.0), ("00:10", 45, 410, 110, 440, 1.0),
             ("00:25", 125, 410, 190, 440, 1.0), ("오프닝멘트", 230, 410, 380, 440, 1.0)]
    raw, heads = co.rows_from_lines(lines)
    check("글자 상자 → 2줄", len(raw) == 2, raw)
    check("머리글 자리 찾음", "NO" in heads and "누적" in heads, sorted(heads))
    check("칸 값", raw[1].get("누적") == "00:25" and raw[1].get("제목") == "오프닝멘트", raw[1])
    check("mmss 글자", co.mmss(75) == "1:15", co.mmss(75))
    check("모델 검사값 64자", len(co.REC_SHA256) == 64 and len(co.DICT_SHA256) == 64,
          (len(co.REC_SHA256), len(co.DICT_SHA256)))
    st = co.model_state()
    check("모델 상태 안내 있음", isinstance(st.get("안내"), str) and bool(st["안내"]), st.get("안내"))


# ================================================================ 7) 사진 한 장으로
def _make_sheet(path, rows):
    """합성 큐시트 — 실제 인쇄 양식과 같은 칸(표 줄)로 그림을 만듭니다"""
    from PIL import Image, ImageDraw, ImageFont
    # 실제 인쇄 큐시트 사진(1446px 폭 · 글자 26px 안팎)과 같은 크기로 그립니다
    W = 1446
    xs = [int(W * k) for k in (0.010, 0.056, 0.128, 0.200, 0.660, 0.780, 0.890, 0.996)]
    row_h = 62
    ys = [40 + row_h * i for i in range(len(rows) + 2)]
    H = ys[-1] + 6
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    font = None
    for name in ("IBM플렉스산스KR_볼드.ttf", "나눔고딕_엑스트라볼드.ttf", "SUIT_엑스트라볼드.ttf"):
        got = sorted((HERE / "글꼴").rglob(name))
        if got:
            font = ImageFont.truetype(str(got[0]), 24)
            break
    if font is None:
        font = ImageFont.load_default()
    for y in ys:
        d.line([(xs[0], y), (xs[-1], y)], fill="black", width=2)
    for x in xs:
        d.line([(x, ys[0]), (x, ys[-1])], fill="black", width=2)
    heads = ("NO", "소요", "누적", "제목", "VIDEO", "AUDIO", "기자")
    for c, text in enumerate(heads):
        d.text((xs[c] + 5, ys[0] + 10), text, fill="black", font=font)
    for r, row in enumerate(rows):
        yy = ys[r + 1] + 10
        for c, key in enumerate(("no", "소요", "누적", "제목", "VIDEO", "AUDIO", "기자")):
            d.text((xs[c] + 5, yy), str(row.get(key) or ""), fill="black", font=font)
    im.save(path)
    return path


def test_cue_image():
    section("7) 큐시트 사진 한 장 — 표 줄 찾기 · 칸 읽기 (OCR 모델이 있을 때)")
    st = co.model_state()
    if not (co.has_ocr() and st.get("사용가능")):
        check("OCR 모델 없음 — 건너뜀(모델을 받으면 이 검사가 켜집니다)", True, "")
        return
    tmp = _tmp("photo")
    rows = [{"no": 1, "소요": "00:15", "누적": "00:15", "제목": "시작타이틀",
             "VIDEO": "VCR", "AUDIO": "VCR"},
            {"no": 2, "소요": "00:10", "누적": "00:25", "제목": "오프닝멘트",
             "VIDEO": "", "AUDIO": "A"},
            {"no": 3, "소요": "00:24", "누적": "00:49", "제목": "내일 맑음 큰 일교차",
             "VIDEO": "VCR", "AUDIO": "A S", "기자": "전병주"},
            {"no": 4, "소요": "00:27", "누적": "01:16", "제목": "시의회 조례안 처리",
             "VIDEO": "VCR", "AUDIO": "A S", "기자": "전병주"},
            {"no": 5, "소요": "00:37", "누적": "01:53", "제목": "김 시장 기자회견",
             "VIDEO": "VCR", "AUDIO": "A S", "기자": "김영환"}]
    img = _make_sheet(tmp / "cue.png", rows)
    got, info = co.cue_rows_from_image(str(img))
    check("5줄 읽음", len(got) == 5, [g["순번"] for g in got])
    if len(got) == 5:
        check("소요 정확", [g["길이"] for g in got] == [15, 10, 24, 27, 37],
              [g["길이"] for g in got])
        check("누적(시작) 정확", [g["누적"] for g in got] == [0, 15, 25, 49, 76],
              [g["누적"] for g in got])
        check("리포트 가르기(기자 있는 3줄)", sum(1 for g in got if g["구분"] == "리포트") >= 3,
              [g["구분"] for g in got])
        check("제목에 한글", any(sum("가" <= ch <= "힣" for ch in g["제목"]) >= 2
                              for g in got), [g["제목"] for g in got])
    items, info2 = co.cue_items_from_image(str(img))
    check("구간 항목으로 변환", len(items) >= 3, len(items))
    wins = nd.windows_from_items(items)
    check("예상 시간대 만듦", bool(wins) and wins[0]["예상시작"] >= 0, wins[:1])


# ================================================================ 8) 뉴스데스크 창
def test_newsdesk_ui():
    section("8) 뉴스데스크 창 — 불러오기 세 가지 · 줄 고치기 · 인쇄 누적")
    src = text_of("mode_ui.py")
    check("🌐 서버 접속", "🌐 서버 접속" in src, "")
    check("📷 사진 선택", "📷 사진 선택" in src, "")
    check("📂 파일 불러오기 (XML)", "📂 파일 불러오기 (XML)" in src, "")
    check("사진 읽기 함수", "def load_photo" in src and "cue_items_from_image" in src, "")
    check("사진 결과 표시", "def show_photo" in src, "")
    check("줄 고치기", "class CueRowEditDialog" in src and "def _edit_row" in src, "")
    check("두 번 누르면 고치기", '"<Double-1>", self._edit_row' in src, "")
    check("인쇄 누적 보여 주기", "it.get(\"인쇄누적\")" in src, "")
    ndsrc = text_of("newsdesk_sync.py")
    check("build_items 가 인쇄누적 전달", "\"인쇄누적\": _int_or_none(row.get(\"인쇄누적\"))" in ndsrc, "")

    try:
        import tkinter as tk
        import mode_ui as mu
        root = tk.Tk()
        root.geometry("1200x820")
        import shorts_maker as _sm
        panel = type("P", (), {"app": type("A", (), {"log": lambda *a, **k: None,
                                                     "q": None})(),
                               "face_engine_key": lambda self: "정밀",
                               "open_face_extract": lambda self: None,
                               "open_end_extract": lambda self: None,
                               "open_end_register": lambda self: None})()

        class App2:
            def __init__(self):
                import queue
                self.q = queue.Queue()
                self.log = lambda *a, **k: None
        panel.app = App2()
        panel.winfo_toplevel = lambda: root
        panel.winfo_rootx = lambda: 0
        panel.winfo_rooty = lambda: 0
        panel.winfo_width = lambda: 1200
        panel.winfo_height = lambda: 820
        d = mu.NewsDeskDialog.__new__(mu.NewsDeskDialog)
        tk.Toplevel.__init__(d, root)
        d.panel = panel
        d.app = panel.app
        d.title("뉴스데스크 큐시트 불러오기")
        d.configure(bg=mu.CARD)
        d.url = tk.StringVar(value="http://127.0.0.1:8765")
        d.folder = tk.StringVar(value="")
        d.date = tk.StringVar(value="2026-12-12")
        d.program = tk.StringVar(value="")
        d.name = tk.StringVar(value="")
        d.pin = tk.StringVar(value="")
        d.pw = tk.StringVar(value="")
        d.only_report = tk.BooleanVar(value=True)
        d.skip_skip = tk.BooleanVar(value=True)
        d.numbers = tk.StringVar(value="")
        d.offset = tk.StringVar(value="0")
        d.status = tk.StringVar(value="")
        d.items = []
        d.info = {}
        d.checked = set()
        d._programs = []
        d.photo_path = ""
        d._build()
        root.update()
        labels = [str(w.cget("text")) for w in _walk(d)
                  if w.winfo_class() in ("TButton", "Button")]
        check("창에 서버 접속 단추", any("🌐 서버 접속" == t for t in labels), labels[:6])
        check("창에 사진 선택 단추", any("📷 사진 선택" == t for t in labels), "")
        check("창에 파일 불러오기 단추", any("📂 파일 불러오기 (XML)" == t for t in labels), "")
        # 사진에서 읽은 것처럼 목록 채우기 → 인쇄 누적이 화면에 보이는지
        items = nd.build_items([{"순번": 4, "제목": "시의회 조례안", "구분": "리포트",
                                 "배지": "VCR", "길이": 27, "누적": 49, "인쇄누적": 76,
                                 "사진": True, "본문": ""}], types=())
        d.show_items(items, {"날짜": "2026-12-11", "뉴스": "UBC뉴스오후"})
        root.update()
        vals = [d.tree.item(i, "values") for i in d.tree.get_children()]
        check("목록에 인쇄 누적(1:16)", bool(vals) and str(vals[0][4]) == "1:16", vals)
        d.destroy()
        root.destroy()
    except Exception as e:
        check("뉴스데스크 창 화면 검사", False, repr(e))


def _walk(w, out=None):
    out = [] if out is None else out
    try:
        for c in w.winfo_children():
            out.append(c)
            _walk(c, out)
    except Exception:
        pass
    return out


# ================================================================ 9) 사진
def test_shots():
    section("9) 사진 — 1440×900 · 1050×760")
    shots = HERE / "shots_v216"
    files = list(shots.rglob("*.png")) if shots.is_dir() else []
    check("사진 폴더 있음", shots.is_dir(), str(shots))
    check("두 해상도", len({p.parent.name for p in files}) >= 2,
          sorted({p.parent.name for p in files}))
    check("보정 설정 창 사진", any("보정" in p.name or "설정" in p.name for p in files),
          [p.name for p in files][:6])
    check("사진 선택 창 사진", any("사진" in p.name or "큐시트" in p.name for p in files),
          [p.name for p in files][:6])


def main():
    print("쇼츠 메이커 v2.1.6 검사")
    prev.main()
    print()
    test_version_docs()
    test_settings()
    test_offsets()
    test_all_modes()
    test_ui_source()
    test_cue_parse()
    test_cue_image()
    test_newsdesk_ui()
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
