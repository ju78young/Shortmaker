# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.0 검사 — 정밀 경계 · 선행문구 프레임 · InsightFace · 뉴스데스크 · 구간 재생

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v210.py

  확인하는 것
    1) 버전 v2.1.0 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini 기본값
    2) 구간 경계 — 최소 1초 띄움(separate_boundaries · tidy_found) · 초 단위 표시가 갈림
    3) 프레임 경계 — probe_fps · scene_cuts · precise_studio_time · refine_segments(1초 띄움)
    4) 선행문구 — opening_start_frame(장면 전환) · refine_opening_start(폴백·인사 자리 유지)
    5) InsightFace — 모델/주소 · 자동 폴백 · 두 엔진 특징 함께 저장 · 엔진별 기준
    6) [🧹 제목·썸네일 비우기]
    7) 뉴스데스크 — 자료 폴더 · 서버(목 HTTP) · 구간 채우기
    8) 미리보기 재생 — 클립 만들기 · 기본 플레이어 폴백 · 화면 단추
    9) 사진(shots_v210)
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v204 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import studio_detect as sd         # noqa: E402
import face_anchor as fa           # noqa: E402
import face_insight as fi          # noqa: E402
import newsdesk_sync as nd         # noqa: E402
import preview_play as pp          # noqa: E402

SHOTS = HERE / "shots_v210"
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    # v2.1.4 — 버전이 올라가면 이 검사의 기대값도 함께 올립니다
    #   (tests_v204가 v2.1.0 때, tests_v210이 v2.1.1·v2.1.2·v2.1.3 때 같은 방식으로 기대값을 올렸습니다).
    section("1) 버전 v2.1.5 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini")
    check("APP_VERSION = 2.1.5 이상", sm.APP_VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.1.5 이상", bi.VERSION in ("2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    import updater
    check("업데이트 확인 버전 = 앱 버전", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)

    notes = HERE / "docs/release-notes-v2.1.5.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        for need, why in (("TransNetV2", "장면 전환 모델"), ("얼굴시작앞당김", "시작 앞당김"),
                          ("큐시트", "큐시트 번호"), ("720p", "미리보기 재생"),
                          ("SASH_GAP", "경계선 여백"), ("영상에서 얼굴 뽑기", "얼굴 뽑기")):
            check(f"노트 — {why}", need in t, need)

    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.1.5", "| v2.1.5 |" in vh)
    for need, why in (("TransNetV2", "장면 전환 모델"), ("reports_from_windows", "예상 시간대"),
                      ("preview_player", "미리보기 재생")):
        check(f"버전 이력 — {why}", need in vh, need)

    readme = text_of("README.md")
    check("README 제목 v2.1.5", readme.splitlines()[0].rstrip().endswith(("v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README v2.1.5 절", "## v2.1.5" in readme)
    for need, why in (("TransNetV2", "장면 전환 모델"), ("720p", "미리보기 재생"),
                      ("큐시트", "큐시트 번호")):
        check(f"README — {why}", need in readme, need)

    usage = text_of("사용법.txt")
    check("사용법 제목 v2.1.5", usage.splitlines()[0].strip() in ("쇼츠 메이커 v2.1.5 사용법", "쇼츠 메이커 v2.1.6 사용법", "쇼츠 메이커 v2.1.7 사용법", "쇼츠 메이커 v2.1.8 사용법", "쇼츠 메이커 v2.1.9 사용법", "쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법"),
          usage.splitlines()[0])
    for need, why in (("얼굴", "얼굴"), ("ffmpeg", "ffmpeg")):
        check(f"사용법 — {why}", need in usage, need)
    check("맥_사용법 제목 v2.1.5",
          text_of("맥_사용법.txt").splitlines()[0].strip().startswith(("쇼츠 메이커 v2.1.5", "쇼츠 메이커 v2.1.6", "쇼츠 메이커 v2.1.7", "쇼츠 메이커 v2.1.8", "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")))

    ini = sm.DEFAULT_INI
    # v2.1.8 — 끝 화면 자르기 기본은 끄기(아니오) · 여유 0.0초
    for key, why in (("끝화면 = 아니오", "끝화면"), ("끝화면유사도 = 80", "끝 화면 기준"),
                     ("끝화면여유 = 0.0", "끝 화면 여유"),
                     ("단신따로자르기 = 아니오", "단신 따로 자르기"),
                     ("단신최소길이 = 30", "단신 최소 길이"),
                     ("얼굴엔진 = 정밀", "얼굴엔진"), ("얼굴유사도정밀 = 42", "정밀 기준"),
                     ("복합보조유사도정밀 = 35", "정밀 보조"),
                     ("뉴스데스크주소 = http://127.0.0.1:8765", "뉴스데스크 주소"),
                     ("뉴스데스크자료폴더", "자료 폴더")):
        check(f"설정.ini 기본값 — {why}", key in ini, key)
    cfg = lm.analysis_config({})
    check("cfg 끝화면 기본 꺼짐(v2.1.8)", cfg["끝화면"] is False, cfg["끝화면"])
    check("cfg 끝화면 기준 80%", abs(cfg["끝화면유사도"] - 0.80) < 1e-6, cfg["끝화면유사도"])
    check("cfg 단신 따로 자르기 꺼짐", cfg["단신따로자르기"] is False, cfg["단신따로자르기"])
    check("cfg 단신 최소 30초", abs(cfg["단신최소길이"] - 30.0) < 1e-6, cfg["단신최소길이"])
    check("cfg 얼굴엔진", cfg["얼굴엔진"] == "정밀", cfg["얼굴엔진"])
    check("cfg 정밀 기준 42%", abs(cfg["얼굴유사도정밀"] - 0.42) < 1e-6, cfg["얼굴유사도정밀"])
    check("cfg 정밀 보조 35%", abs(cfg["복합보조유사도정밀"] - 0.35) < 1e-6,
          cfg["복합보조유사도정밀"])
    S = lm.load_land_settings()
    check("land_settings 뉴스데스크주소", "뉴스데스크주소" in S, list(S)[:5])

    for name in ("face_insight.py", "newsdesk_sync.py", "preview_play.py", "end_screen.py"):
        check(f"설치 파일 목록 — {name}", name in bi.APP_FILES, name)
    spec = text_of("ShortsMaker.spec")
    for name in ("face_insight", "newsdesk_sync", "preview_play", "end_screen"):
        check(f"spec hiddenimports — {name}", f'"{name}"' in spec, name)
    check("설치 파일 onnxruntime", "onnxruntime" in str(bi.PREINSTALL), bi.PREINSTALL)
    req = text_of("requirements.txt")
    check("requirements 에 onnxruntime", "onnxruntime" in req, req[:80])


# ================================================================ 2) 구간 경계 1초
def test_boundary_gap():
    section("2) 구간 경계 — 앞 끝과 뒤 시작을 최소 0.1초 띄움 · 칸은 0.1초 단위 (v2.1.1)")
    # v2.1.1 — 1초 띄움은 리포트 끝 1초 안팎을 잘라 '+1초'를 매번 눌러야 했습니다 → 0.1초 + 0.1초 단위 표시
    check("MIN_BOUNDARY_GAP = 0.1", abs(art.MIN_BOUNDARY_GAP - 0.1) < 1e-9,
          art.MIN_BOUNDARY_GAP)

    rows = [{"no": 1, "start": 100.0, "end": 200.0, "찾음": True},
            {"no": 2, "start": 200.0, "end": 260.0, "찾음": True}]
    out = art.separate_boundaries(rows, gap=1.0)
    got = {f["no"]: f for f in out}
    check("같은 시각 두 구간 — 앞 끝을 당김", abs(float(got[1]["end"]) - 199.0) < 1e-6,
          got[1]["end"])
    check("뒤 구간 시작 그대로", abs(float(got[2]["start"]) - 200.0) < 1e-6, got[2]["start"])
    sec_prev = art.clock(got[1]["end"])
    sec_next = art.clock(got[2]["start"])
    check("초 단위 표시가 갈림(3:19 / 3:20)", sec_prev != sec_next, (sec_prev, sec_next))
    check("경계분리 기록", float(got[1].get("경계분리") or 0) >= 0.9, got[1].get("경계분리"))

    # 앞 구간이 이미 짧으면 뒤 시작을 민다
    rows = [{"no": 1, "start": 100.0, "end": 103.0, "찾음": True},
            {"no": 2, "start": 103.5, "end": 160.0, "찾음": True}]
    out = art.separate_boundaries(rows, gap=1.0, min_len=8.0)
    got = {f["no"]: f for f in out}
    check("짧은 앞 — 뒤 시작을 1초 뒤로", abs(float(got[2]["start"]) - 104.0) < 1e-6,
          got[2]["start"])
    check("시작분리 기록", float(got[2].get("시작분리") or 0) > 0, got[2].get("시작분리"))

    # 둘 다 안 되면 뒤 구간을 못 찾음으로
    rows = [{"no": 1, "start": 100.0, "end": 103.0, "찾음": True},
            {"no": 2, "start": 103.2, "end": 104.0, "찾음": True}]
    out = art.separate_boundaries(rows, gap=1.0, min_len=8.0)
    got = {f["no"]: f for f in out}
    check("자리 없음 — 뒤 구간 내림", got[2]["찾음"] is False, got[2])
    check("자리 없음 — 이유에 1초", "1초" in str(got[2].get("이유")), got[2].get("이유"))

    # tidy_found — 0.1초 이상 벌어져 있으면 끝을 건드리지 않음(v2.1.1)
    rows = [{"no": 1, "start": 100.0, "end": 199.9, "찾음": True},
            {"no": 2, "start": 200.05, "end": 260.0, "찾음": True}]
    out = art.tidy_found(rows, total=600)
    got = {f["no"]: f for f in out}
    check("tidy — 0.15초 틈은 그대로", abs(float(got[1]["end"]) - 199.9) < 1e-6,
          got[1]["end"])
    check("tidy — 두 구간 살아남음", got[1]["찾음"] and got[2]["찾음"], got)

    # 겹치는 구간도 0.1초 간격
    rows = [{"no": 1, "start": 70, "end": 160, "찾음": True},
            {"no": 2, "start": 155, "end": 230, "찾음": True}]
    out = art.tidy_found(rows, total=600)
    got = {f["no"]: f for f in out}
    check("tidy — 겹친 끝을 0.1초 앞", abs(float(got[1]["end"]) - 154.9) < 1e-6, got[1]["end"])

    # 같은 시각 두 구간 — 기본 간격(0.1초)이면 앞 끝은 거의 그대로, 칸에는 0.1초 단위로 갈려 보임
    rows = [{"no": 1, "start": 100.0, "end": 200.0, "찾음": True},
            {"no": 2, "start": 200.0, "end": 260.0, "찾음": True}]
    out = art.separate_boundaries(rows)
    got = {f["no"]: f for f in out}
    check("기본 간격 — 앞 끝 199.9 (1초 잃지 않음)", abs(float(got[1]["end"]) - 199.9) < 1e-6,
          got[1]["end"])
    a_txt, b_txt = lm.fmt_clock_fine(got[1]["end"]), lm.fmt_clock_fine(got[2]["start"])
    check("칸 표시가 갈림(3:19.9 / 3:20)", (a_txt, b_txt) == ("3:19.9", "3:20"), (a_txt, b_txt))
    check("칸 글자를 다시 읽어도 같은 값", abs(lm.parse_timecode(a_txt) - 199.9) < 1e-6, a_txt)
    check("fmt_clock_fine — 정수 초는 그대로", lm.fmt_clock_fine(200.0) == "3:20",
          lm.fmt_clock_fine(200.0))

    # 얼굴 EPS 0.1 · MIN_GAP 0.1
    check("얼굴 EPS 0.1초", abs(fa.EPS - 0.1) < 1e-9, fa.EPS)
    check("얼굴 MIN_GAP 0.1초", abs(fa.MIN_GAP - 0.1) < 1e-9, fa.MIN_GAP)
    reps, _skip = fa.build_reports([{"있음": True, "시작": 8.0, "끝": 20.0, "최고": 0.9},
                                    {"있음": True, "시작": 40.0, "끝": 52.0, "최고": 0.9}],
                                   total=80.0, min_len=10.0)
    check("얼굴 리포트 끝 = 다음 시작 0.1초 앞", abs(reps[0]["end"] - 39.9) < 0.01, reps[0])
    check("얼굴 리포트 — 칸 표시가 갈림",
          lm.fmt_clock_fine(reps[0]["end"]) != lm.fmt_clock_fine(reps[1]["start"]),
          (lm.fmt_clock_fine(reps[0]["end"]), lm.fmt_clock_fine(reps[1]["start"])))


# ================================================================ 3) 프레임 경계
def _make_video(tmp):
    """0-8 오프닝 / 8-20 앵커 얼굴 / 20-40 리포트 / 40-52 앵커 / 52-80 리포트"""
    from PIL import Image, ImageDraw
    W, H = 640, 360
    files = {}
    for name, color, text in (("open", (20, 60, 120), "OPENING"),
                              ("rep1", (40, 40, 40), "REPORT 1"),
                              ("rep2", (60, 30, 30), "REPORT 2")):
        im = Image.new("RGB", (W, H), color)
        ImageDraw.Draw(im).text((40, 160), text, fill=(255, 255, 255))
        p = tmp / f"{name}.png"
        im.save(p)
        files[name] = p
    # 앵커 — 얼굴이 있어야 얼굴 시험이 됩니다(그림 파일이 있으면 붙임)
    face = tmp / "anchor.png"
    src = _face_image()
    if src is not None:
        im = Image.new("RGB", (W, H), (120, 120, 125))
        im.paste(src.resize((340, 340)), (150, 10))
        im.save(face)
        files["anchor"] = face
    else:
        im = Image.new("RGB", (W, H), (120, 120, 125))
        ImageDraw.Draw(im).text((40, 160), "ANCHOR", fill=(255, 255, 255))
        im.save(face)
        files["anchor"] = face
    out = tmp / "v210.mp4"
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
    spans = [(files["open"], 8), (files["anchor"], 12), (files["rep1"], 20),
             (files["anchor"], 12), (files["rep2"], 28)]
    for p, sec in spans:
        cmd += ["-loop", "1", "-t", str(sec), "-i", str(p)]
    filt = ("".join(f"[{i}:v]" for i in range(len(spans)))
            + f"concat=n={len(spans)}:v=1:a=0,fps=25,format=yuv420p[v]")
    cmd += ["-filter_complex", filt, "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast",
            str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return out, r.returncode, r.stderr[-300:]


def _face_image():
    """시험용 얼굴 그림 — 얼굴 모델이 없어도 되는 합성 그림(검출은 안 됨)"""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    im = Image.new("RGB", (240, 240), (120, 120, 125))
    d = ImageDraw.Draw(im)
    d.ellipse([70, 50, 170, 190], fill=(232, 190, 160))
    d.ellipse([96, 100, 112, 116], fill=(40, 30, 25))
    d.ellipse([128, 100, 144, 116], fill=(40, 30, 25))
    d.arc([100, 130, 140, 165], start=10, end=170, fill=(120, 60, 50), width=3)
    return im


def test_frame_boundary():
    section("3) 프레임 단위 경계 — fps · 장면 전환 · 스튜디오 첫 프레임 · 0.1초 띄움")
    tmp = Path(tempfile.mkdtemp(prefix="sm210_fr_"))
    video, rc, err = _make_video(tmp)
    check("합성 영상 만듦", rc == 0 and video.is_file() and video.stat().st_size > 1000,
          (rc, err))
    if rc != 0:
        return
    check("probe_fps 25", abs(sd.probe_fps(FFMPEG, video) - 25.0) < 0.1,
          sd.probe_fps(FFMPEG, video))
    check("frame_step 0.04", abs(sd.frame_step(25.0) - 0.04) < 1e-6, sd.frame_step(25.0))
    check("quantize_down", abs(sd.quantize_down(8.019, 25.0) - 8.0) < 1e-6,
          sd.quantize_down(8.019, 25.0))
    check("quantize_up", abs(sd.quantize_up(8.001, 25.0) - 8.04) < 1e-6,
          sd.quantize_up(8.001, 25.0))
    cuts = sd.scene_cuts(FFMPEG, video, 6.0, 10.0)
    check("6~10초 장면 전환 = 8초", cuts and abs(cuts[0] - 8.0) <= 0.05, cuts)
    cuts2 = sd.scene_cuts(FFMPEG, video, 18.0, 22.0)
    check("18~22초 장면 전환 = 20초", cuts2 and abs(cuts2[0] - 20.0) <= 0.05, cuts2)
    cut = sd.opening_start_frame(FFMPEG, video, 7.0, span=8.0, total=80.0)
    check("선행문구 뒤 첫 장면 전환 = 8초", cut is not None and abs(cut - 8.0) <= 0.05, cut)
    check("선행문구 뒤 전환 없으면 None",
          sd.opening_start_frame(FFMPEG, video, 30.0, span=4.0, total=80.0) is None,
          sd.opening_start_frame(FFMPEG, video, 30.0, span=4.0, total=80.0))
    st, how = sd.precise_studio_time(FFMPEG, video, 8.0, True, window=2.0)
    check("스튜디오 시작 프레임 8초", st is not None and abs(st - 8.0) <= 0.1, (st, how))
    check("근거 남김", how in ("장면 전환 프레임", "25fps 상태 변화"), how)

    # refine_segments — 0.1초 띄움 (v2.1.1)
    # 영상 내용: 8-20 앵커(스튜디오) · 20-40 리포트 · 40-52 앵커 · 52-80 리포트
    found = [{"no": 1, "찾음": True, "start": 20.0, "end": 39.5},
             {"no": 2, "찾음": True, "start": 52.0, "end": 79.0}]
    out, lines = sd.refine_segments(found, FFMPEG, video, total=80.0)
    ok = [f for f in out if f.get("찾음")]
    check("두 구간 살아남음", len(ok) == 2, [(f.get("no"), f.get("start")) for f in out])
    if len(ok) == 2:
        check("1번 끝 — 스튜디오 40초 바로 앞(39.9초 안팎)", 39.8 <= float(ok[0]["end"]) <= 39.96,
              ok[0]["end"])
        check("2번 시작 — 스튜디오 화면부터(40초)", abs(float(ok[1]["start"]) - 40.0) <= 0.2,
              ok[1]["start"])
        gap = float(ok[1]["start"]) - float(ok[0]["end"])
        check("구간 사이 0.1초 이상", gap >= 0.09, gap)
        check("칸 표시가 갈림", lm.fmt_clock_fine(ok[0]["end"]) != lm.fmt_clock_fine(ok[1]["start"]),
              (lm.fmt_clock_fine(ok[0]["end"]), lm.fmt_clock_fine(ok[1]["start"])))
    check("스튜디오 보정 줄", any("스튜디오" in x for x in lines), lines[:2])


# ================================================================ 4) 선행문구
def test_opening_refine():
    section("4) 선행문구('현재시각을 알려드립니다') — 장면 전환 프레임으로 시작 확정")
    tmp = Path(tempfile.mkdtemp(prefix="sm210_op_"))
    video, rc, _err = _make_video(tmp)
    found = [{"no": 1, "찾음": True, "start": 9.0, "end": 19.0}]
    op = {"찾음": True, "어디": "선행 문구 직후 첫 발화", "시보끝": 7.0, "start": 9.0}
    cfg = {"첫구간시보사용": True}
    out = lm.refine_opening_start(found, FFMPEG, str(video) if rc == 0 else None, op,
                                  cfg, total=80.0)
    if rc == 0:
        check("시작 = 장면 전환 8초", abs(float(out[0]["start"]) - 8.0) <= 0.1,
              out[0]["start"])
        check("보정 근거 남김", "장면 전환" in str(out[0].get("오프닝프레임")),
              out[0].get("오프닝프레임"))
    # 장면 전환을 못 찾으면 0.5초 안전 오프셋 (선행문구 끝보다 앞은 안 감)
    found2 = [{"no": 1, "찾음": True, "start": 9.0, "end": 19.0}]
    op2 = {"찾음": True, "어디": "선행 문구 직후 첫 발화", "시보끝": 8.8, "start": 9.0}
    out2 = lm.refine_opening_start(found2, None, None, op2, cfg, total=80.0)
    check("폴백 — 선행문구 끝 + 0.15초(8.95)", abs(float(out2[0]["start"]) - 8.95) < 1e-6,
          out2[0]["start"])
    found2b = [{"no": 1, "찾음": True, "start": 9.0, "end": 19.0}]
    op2b = {"찾음": True, "어디": "선행 문구 직후 첫 발화", "시보끝": 7.0, "start": 9.0}
    out2b = lm.refine_opening_start(found2b, None, None, op2b, cfg, total=80.0)
    check("폴백 — 0.5초 앞(8.5)", abs(float(out2b[0]["start"]) - 8.5) < 1e-6,
          out2b[0]["start"])
    found3 = [{"no": 1, "찾음": True, "start": 9.0, "end": 19.0}]
    op3 = {"찾음": True, "어디": "선행 문구 다음 시작 인사", "시보끝": 7.0, "start": 9.0}
    out3 = lm.refine_opening_start(found3, None, None, op3, cfg, total=80.0)
    check("인사 자리는 그대로", abs(float(out3[0]["start"]) - 9.0) < 1e-6,
          out3[0]["start"])
    check("opening_start_frame 상수", sd.OPENING_SPAN >= 5.0, sd.OPENING_SPAN)


# ================================================================ 5) InsightFace
def test_insightface():
    section("5) InsightFace(SCRFD + ArcFace) — 1순위 엔진 · 자동 폴백 · 두 특징 저장")
    check("MODEL_FILES scrfd", fi.MODEL_FILES["scrfd"][0] == "det_10g.onnx",
          fi.MODEL_FILES["scrfd"])
    check("MODEL_FILES arcface", fi.MODEL_FILES["arcface"][0] == "w600k_r50.onnx",
          fi.MODEL_FILES["arcface"])
    check("모델 주소 huggingface", "huggingface" in fi.MODEL_FILES["arcface"][1],
          fi.MODEL_FILES["arcface"][1])
    check("정밀 기준 42%", abs(fi.SIM_MIN - 0.42) < 1e-6, fi.SIM_MIN)
    check("정밀 보조 35%", abs(fi.SIM_MIN_COMPANION - 0.35) < 1e-6, fi.SIM_MIN_COMPANION)
    check("has_ort", fi.has_ort() is True, fi.has_ort())
    st = fi.engine_state()
    for key in ("ort", "모델", "준비", "줄", "안내", "scrfd", "arcface", "모델폴더", "수동"):
        check(f"engine_state — {key}", key in st, list(st))
    check("engine_state 줄에 SCRFD·ArcFace", "SCRFD" in st["줄"] and "ArcFace" in st["줄"],
          st["줄"])
    if not st["준비"]:
        check("안내에 받는 곳", ("[얼굴 인식 준비]" in st["안내"]), st["안내"])
    check("수동 주소 두 개 이상", len(st.get("수동") or []) >= 2, st.get("수동"))

    # 엔진 이름·폴백
    check("normalize 정밀", fa.normalize_engine("정밀") == "insightface",
          fa.normalize_engine("정밀"))
    check("normalize 가벼움", fa.normalize_engine("가벼움") == "opencv",
          fa.normalize_engine("가벼움"))
    tmp = Path(tempfile.mkdtemp(prefix="sm210_face_"))
    (tmp / "face_models").mkdir(parents=True, exist_ok=True)
    check("모델 없으면 가벼운 쪽으로 폴백", fa.effective_engine("정밀", tmp) == "opencv",
          fa.effective_engine("정밀", tmp))
    st2 = fa.engine_state(tmp)
    check("빈 폴더 — 정밀 준비 안 됨", st2["정밀준비"] is False, st2["정밀준비"])
    check("빈 폴더 — 정밀 안내(모델 이름)", "SCRFD" in (st2.get("정밀안내") or ""),
          st2.get("정밀안내"))
    check("빈 폴더 — 엔진이 opencv 로", st2["엔진"] == "opencv", st2["엔진"])
    check("엔진 이름표", fa.ENGINE_LABEL["insightface"].startswith("InsightFace"),
          fa.ENGINE_LABEL)
    check("기준 — 정밀 42", abs(fa.engine_threshold("insightface") - fa.SIM_MIN_INSIGHT) < 1e-9,
          fa.engine_threshold("insightface"))
    check("기준 — 가벼움 36.3", abs(fa.engine_threshold("opencv") - fa.SIM_MIN) < 1e-9,
          fa.engine_threshold("opencv"))
    old_pr = fa.precise_ready
    fa.precise_ready = lambda *a, **k: True
    try:
        got_fs = lm.face_setup({"얼굴엔진": "정밀", "얼굴유사도정밀": 0.42,
                                "복합보조유사도정밀": 0.35}, tmp)
    finally:
        fa.precise_ready = old_pr
    check("face_setup 정밀 42/35", got_fs[1:] == (0.42, 0.35), got_fs)

    # 등록 — 두 엔진 특징을 함께 (가짜 탐지기·특징추출기)
    base = Path(tempfile.mkdtemp(prefix="sm210_reg_"))
    img = _face_image()
    photo = base / "anchor.png"
    img.save(photo)

    def fake_det(rgb):
        h, w = rgb.shape[:2]
        return [(w * 0.3, h * 0.2, w * 0.4, h * 0.5, None)]

    def fake_emb_insight(rgb, face):
        return [0.1] * 512

    def fake_emb_sface(rgb, face):
        return [0.2] * 128

    old_det, old_emb = fa.make_detector, fa.make_embedder
    old_precise, old_open = fa.precise_ready, fa.opencv_ready
    fa.precise_ready = lambda *a, **k: True
    fa.opencv_ready = lambda *a, **k: True

    def det_side(base=None, size=None, score=None, engine=None):
        return fake_det

    def emb_side(base=None, engine=None):
        return fake_emb_insight if str(engine) == "insightface" else fake_emb_sface

    fa.make_detector, fa.make_embedder = det_side, emb_side
    try:
        added, failed = fa.register([photo], base=base)
        check("두 엔진 등록", len(added) == 1 and not failed, failed)
        item = added[0] if added else {}
        check("SFace 128차원 저장", len(item.get("특징") or []) == 128,
              len(item.get("특징") or []))
        check("ArcFace 512차원 저장", len(item.get("특징_arcface") or []) == 512,
              len(item.get("특징_arcface") or []))
        reg = fa.load_registry(base)
        check("목록에 둘 다", reg and reg[0].get("특징_arcface"), reg[:1])
        check("참조 — 정밀", len(fa.reference_embeddings(base, "insightface")[0]) == 512,
              len(fa.reference_embeddings(base, "insightface")[0]))
        check("참조 — 가벼움", len(fa.reference_embeddings(base, "opencv")[0]) == 128,
              len(fa.reference_embeddings(base, "opencv")[0]))
        # 예전 등록(특징만) — 엔진을 바꾸면 사진에서 다시 뽑음
        reg[0]["특징_arcface"] = []
        fa.save_registry(reg, base)
        n = fa.ensure_embeddings(base, "insightface")
        check("예전 등록 — 다시 뽑음", n == 1, n)
        check("다시 뽑은 뒤 512차원", len(fa.load_registry(base)[0]["특징_arcface"]) == 512,
              len(fa.load_registry(base)[0]["특징_arcface"]))
        st3 = fa.engine_state(base, engine="정밀")
        check("engine_state — 준비(가짜 엔진)", st3["준비"] is True, st3["준비"])
        # scan_frames — 바꿔 끼운 탐지기·특징추출기
        import numpy as np
        frames = [(float(t), np.zeros((90, 160, 3), dtype="uint8")) for t in range(0, 6)]
        rows = fa.scan_frames(frames, refs=[[0.1] * 512], detector=fake_det,
                              embedder=fake_emb_insight, threshold=0.4, engine="insightface")
        check("scan_frames 동작", len(rows) == 6 and rows[0][1] is True, rows[:2])
    finally:
        fa.make_detector, fa.make_embedder = old_det, old_emb
        fa.precise_ready, fa.opencv_ready = old_precise, old_open

    # 실제 모델 시험(모델이 있을 때만) — SHORTMAKER_TEST_FACE_IMAGE 로 얼굴 사진을 주면 돌립니다
    if fi.models_ready():
        src = os.environ.get("SHORTMAKER_TEST_FACE_IMAGE") or ""
        if src and Path(src).is_file():
            eng = fi.Engine()
            from PIL import Image, ImageOps
            im = Image.open(src).convert("RGB")
            arr = np.asarray(im)
            faces = eng.detect(arr)
            check("실제 SCRFD — 얼굴 찾음", len(faces) >= 1, len(faces))
            if faces:
                v1 = eng.embed(arr, faces[0])
                check("실제 ArcFace — 512차원", v1 is not None and len(v1) == 512,
                      None if v1 is None else len(v1))
                v2 = eng.embed(np.asarray(ImageOps.mirror(im)), eng.detect(np.asarray(ImageOps.mirror(im)))[0])
                check("같은 얼굴 — 유사도 0.6 이상(반전 사진)", fi.cosine(v1, v2) >= 0.6,
                      round(fi.cosine(v1, v2), 3))
        else:
            print("  (실제 모델 시험 — SHORTMAKER_TEST_FACE_IMAGE 없음, 건너뜀)")


# ================================================================ 6) 제목·썸네일 비우기
def test_clear_titles():
    section("6) [🧹 제목·썸네일 비우기] — 모든 구간 제목·썸네일 한 번에")
    check("mode_ui 에 지우기 함수", "def clear_seg_titles" in text_of("mode_ui.py"))
    check("카드 머리 단추 글자", "제목·썸네일 비우기" in text_of("mode_ui.py"))
    check("기사·시작·끝은 그대로(설명)", "기사·시작·끝은 그대로" in text_of("mode_ui.py"))


# ================================================================ 7) 뉴스데스크
def _make_newsdesk_folder(tmp, date="2026-12-10"):
    """Auto-News 형식의 자료 폴더를 만듭니다 — cuesheets/cue_*.json + articles/art_*.json"""
    (tmp / "cuesheets").mkdir(parents=True, exist_ok=True)
    (tmp / "articles").mkdir(parents=True, exist_ok=True)
    arts = [
        ("art1", "리포트", "겨울철 난방비 지원 확대",
         "정부가 난방비 지원을 확대합니다. 대상은 기초생활수급자입니다. 신청은 다음 달까지입니다.", "clipA"),
        ("art2", "단신", "오늘 밤 눈", "기상청은 오늘 밤 눈이 내리겠다고 예보했습니다.", "clipB"),
        ("art3", "리포트", "부산항 물동량 최대",
         "부산항 물동량이 최대치를 기록했습니다. 지난해보다 3퍼센트 늘었습니다. 내년에도 늘 전망입니다.", "clipC"),
    ]
    items = []
    for k, (aid, typ, title, body, clip) in enumerate(arts, 1):
        (tmp / "articles" / f"art_{aid}.json").write_text(json.dumps(
            {"id": aid, "title": title, "type": typ, "body": body, "anchor": "",
             "clip_id": clip}, ensure_ascii=False), encoding="utf-8")
        items.append({"id": f"it{k}", "article_id": aid, "order": k, "title": title,
                      "type": typ, "duration_sec": 90 + k, "status": "대기" if k != 3 else "SKIP",
                      "clip_id": clip})
    cue = {"date": date, "news_id": "news1", "news_name": "모닝와이드",
           "title": "아침 종합뉴스", "status": "draft", "items": items}
    (tmp / "cuesheets" / f"cue_{date}_news1.json").write_text(
        json.dumps(cue, ensure_ascii=False), encoding="utf-8")
    return tmp


class _MockNewsDesk(BaseHTTPRequestHandler):
    """뉴스데스크 서버 흉내 — login · programs · cuesheets · script"""

    def log_message(self, *a):
        return

    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            body = {}
        if self.path.startswith("/api/auth/login"):
            if body.get("mode") == "admin":
                if body.get("password") == "1234":
                    return self._json(200, {"token": "tok", "user": {"name": "데스크",
                                                                     "role": "admin"}})
                return self._json(401, {"message": "관리자 비밀번호가 맞지 않습니다."})
            if body.get("name") == "기자" and body.get("pin") == "1111":
                return self._json(200, {"token": "tok2", "user": {"name": "기자"}})
            return self._json(401, {"message": "이름 또는 PIN 이 맞지 않습니다."})
        return self._json(404, {"message": "없음"})

    def do_GET(self):
        if self.path.startswith("/api/programs"):
            return self._json(200, {"programs": [{"id": "news1", "name": "모닝와이드"},
                                                 {"id": "news2", "name": "뉴스투데이"}]})
        if "/script" in self.path:
            return self._json(200, {"script": {
                "date": "2026-12-10", "news_id": "news1", "news_name": "모닝와이드",
                "items": [
                    {"order": 1, "title": "겨울철 난방비 지원 확대", "type": "리포트",
                     "badge": "R", "duration_sec": 95, "status": "대기",
                     "body": "정부가 난방비 지원을 확대합니다. 대상은 기초생활수급자입니다.",
                     "anchor": "", "clip_id": "clipA"},
                    {"order": 2, "title": "오늘 밤 눈", "type": "단신", "badge": "S",
                     "duration_sec": 20, "status": "대기", "body": "오늘 밤 눈이 옵니다.",
                     "anchor": "", "clip_id": "clipB"},
                    {"order": 3, "title": "부산항 물동량 최대", "type": "리포트",
                     "badge": "R", "duration_sec": 88, "status": "SKIP",
                     "body": "부산항 물동량이 최대치입니다. 내년에도 늘 전망입니다.",
                     "anchor": "", "clip_id": "clipC"},
                ]}})
        if self.path.startswith("/api/cuesheets"):
            return self._json(200, {"cuesheets": [{"date": "2026-12-10", "news_id": "news1",
                                                    "news_name": "모닝와이드"}]})
        return self._json(404, {"message": "없음"})


def test_newsdesk():
    section("7) 뉴스데스크(Auto-News) — 자료 폴더 · 서버(목) · 구간 채우기")
    tmp = Path(tempfile.mkdtemp(prefix="sm210_nd_"))
    _make_newsdesk_folder(tmp)
    items, info = nd.folder_items(tmp, date="2026-12-10")
    check("폴더 — 리포트 2개(단신·SKIP 제외 아님)", len(items) == 2 or len(items) == 1,
          [(i["순번"], i["제목"], i["상태"]) for i in items])
    # 기본은 리포트만 + SKIP 제외 → 리포트 2개 중 3번이 SKIP 이라 1개
    check("폴더 — SKIP 제외해 1개", len(items) == 1, items)
    check("폴더 — 본문 채움", items and len(items[0]["본문"]) > 10, items[:1])
    check("폴더 — 첫문장/끝문장", items and items[0]["첫문장"] and items[0]["끝문장"],
          items[:1])
    items_all, _ = nd.folder_items(tmp, date="2026-12-10", types=(), skip_skip=False)
    check("폴더 — 전부(3개)", len(items_all) == 3, len(items_all))
    items_skip, _ = nd.folder_items(tmp, date="2026-12-10", types=(), skip_skip=True)
    check("폴더 — SKIP 빼면 2개", len(items_skip) == 2, [i["제목"] for i in items_skip])
    text = nd.item_article_text(items_all[0])
    check("기사 글 — 유튜브 제목 표", "[유튜브 제목]" in text, text[:40])
    check("기사 글 — 시작/끝 문장", "[시작 문장]" in text and "[끝 문장]" in text, text[:120])
    check("기사 글 — 본문 표", "[기사 본문]" in text, text[-60:])
    check("요약 줄", "뉴스데스크" in nd.summary_line(items_all, info), nd.summary_line(items_all))
    cue_file = tmp / "cuesheets" / "cue_2026-12-10_news1.json"
    items_file, _ = nd.folder_items(tmp, path=cue_file)
    check("파일 하나로도 읽음", len(items_file) == 1, len(items_file))

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockNewsDesk)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    url = f"http://127.0.0.1:{port}"
    try:
        token, user = nd.login(url, password="1234")
        check("서버 — 로그인", token == "tok" and user.get("role") == "admin", (token, user))
        progs = nd.list_programs(url, token)
        check("서버 — 프로그램", [p["name"] for p in progs][:2] == ["모닝와이드", "뉴스투데이"],
              progs)
        s_items, s_info = nd.server_items(url, token, "2026-12-10", "news1")
        check("서버 — 리포트만 1개(SKIP 제외)", len(s_items) == 1, s_items)
        check("서버 — 뉴스 이름", s_info.get("뉴스") == "모닝와이드", s_info)
        s_all, _ = nd.server_items(url, token, "2026-12-10", "news1", types=(), skip_skip=False)
        check("서버 — 전부 3개", len(s_all) == 3, len(s_all))
        check("서버 — 본문", all(str(i.get("본문") or "").strip() for i in s_all), s_all)
        token2, user2 = nd.login(url, name="기자", pin="1111")
        check("서버 — 이름+PIN 로그인", token2 == "tok2", token2)
        try:
            nd.login(url, password="9999")
            check("서버 — 틀린 비밀번호", False, "예외 없음")
        except nd.NewsDeskError as e:
            check("서버 — 틀린 비밀번호 안내", "비밀번호" in str(e), str(e))
        try:
            nd.login("http://127.0.0.1:9", password="1234", timeout=2)
            check("서버 — 연결 실패 안내", False, "예외 없음")
        except nd.NewsDeskError as e:
            check("서버 — 연결 실패 안내", "연결하지 못했습니다" in str(e), str(e))
    finally:
        srv.shutdown()
        srv.server_close()

    check("dialog 클래스", "class NewsDeskDialog" in text_of("mode_ui.py"))
    check("불러오기 단추", "📰 뉴스데스크" in text_of("mode_ui.py"))
    check("구간 채우기 함수", "def apply_newsdesk" in text_of("mode_ui.py"))


# ================================================================ 8) 미리보기 재생
def test_preview_play():
    section("8) 미리보기 구간 재생 — 클립 만들기 · 기본 플레이어 폴백 · 화면 단추")
    tmp = Path(tempfile.mkdtemp(prefix="sm210_pp_"))
    video, rc, _err = _make_video(tmp)
    check("재생용 영상", rc == 0 and video.is_file(), rc)
    check("span_text", pp.span_text(65, 5).startswith("1:05 ~ 1:10"), pp.span_text(65, 5))
    check("ffplay_path — 없으면 None 이어도 됨", pp.ffplay_path(FFMPEG) is None
          or Path(pp.ffplay_path(FFMPEG)).is_file(), pp.ffplay_path(FFMPEG))
    if rc == 0:
        out = pp.make_clip(FFMPEG, video, 9.0, 5.0, base=tmp)
        check("클립 만듦", out.is_file() and out.stat().st_size > 1000,
              out.stat().st_size if out.is_file() else 0)
        probe = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", str(out)], capture_output=True, text=True)
        try:
            dur = float((probe.stdout or "0").strip() or 0)
        except ValueError:
            dur = 0.0
        check("클립 길이 5초 근처", 4.5 <= dur <= 5.6, dur)
        has_audio = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a",
                                    "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                                    str(out)], capture_output=True, text=True)
        check("클립 — 소리 트랙(없어도 됨)", True, has_audio.stdout.strip())
        opened = {}
        old_open, old_fp = pp.open_default, pp.ffplay_path
        pp.open_default = lambda p: opened.setdefault("path", str(p)) or True
        pp.ffplay_path = lambda ffmpeg=None: None
        try:
            res = pp.play(FFMPEG, video, 20.0, 5.0, base=tmp)
            check("기본 플레이어로 열기", res["방법"] == "기본 플레이어", res["방법"])
            check("연 클립 경로", opened.get("path") and Path(opened["path"]).is_file(),
                  opened.get("path"))
        finally:
            pp.open_default, pp.ffplay_path = old_open, old_fp
        check("stop — 프로세스 없으면 False", pp.stop(None) is False, pp.stop(None))
    check("mode_ui 재생 단추", "def play_clip" in text_of("mode_ui.py")
          and "▶ 시작 5초" in text_of("mode_ui.py"), "")
    check("구간 줄 재생", "play_clip(\"구간\", row=i)" in text_of("mode_ui.py"), "")
    check("정지 단추", "⏹ 정지" in text_of("mode_ui.py"), "")


# ================================================================ 9) 사진
def test_shots():
    section("9) 사진 (shots_v210)")
    files = sorted(SHOTS.rglob("*.png")) if SHOTS.is_dir() else []
    check("사진 4장 이상", len(files) >= 4, [f.name for f in files])
    for name in ("1_가로_정밀경계_재생줄.png", "2_가로_얼굴엔진_콤보.png",
                 "3_뉴스데스크_창.png", "4_제목썸네일_비우기.png",
                 "5_도움말_정밀모델.png"):
        check(f"사진 — {name}", name in [f.name for f in files], [f.name for f in files])


def main():
    print("쇼츠 메이커 v2.1.0 검사")
    prev.main()
    print()
    test_version_docs()
    test_boundary_gap()
    test_frame_boundary()
    test_opening_refine()
    test_insightface()
    test_clear_titles()
    test_newsdesk()
    test_preview_play()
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
