# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.2 검사 — 끝 화면 등록 · 로고 화면 나오면 구간 끝으로 자르기

  쓰는 법:  xvfb-run -a python tests_v212.py

  확인하는 것
    1) 버전 v2.1.2는 tests_v210의 test_version_docs가 봅니다 (버전이 올라가면
       그 검사의 기대값도 함께 올리는 것이 이 저장소의 관례입니다).
    2) 끝 화면 등록·감지 — 합성 '주요 단신' 화면(파란 배경 + 흰 헤드라인 바 +
       우측 아나운서 자리)으로 등록·유사도·삭제 확인. 실측 기준은 사용자가
       보내온 UBC 주요 단신 캡처로 재 본 값입니다:
       같은 화면 재인코딩 0.9996 · 헤드라인이 바뀐 다른 날 0.88 ·
       잡음 현장 화면 0.55 · 단색 파랑 0.46 → 기본 기준 0.80.
    3) 끝 화면으로 구간 끝 자르기 — 합성 영상(현장 10초 + 파란 화면 5초)에서
       기사 경로·얼굴 단독 경로 둘 다 끝 화면 직전(여유 앞)으로 자르는지,
       끝 화면이 없으면 그대로 두는지.
    4) 화면·설정 — mode_ui에 끝 화면 등록 버튼·목록·삭제가 있고,
       설정.ini·설치 파일 목록에 끝 화면이 들어가는지.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v211 as prev          # noqa: E402
import tests_v201 as t201          # noqa: E402  (load_app·pump가 여기 있음)

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import end_screen as es            # noqa: E402
import landscape_maker as lm       # noqa: E402

FFMPEG = "ffmpeg"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _danshin_image(path, other_day=False):
    """합성 '주요 단신' 화면 — 파란 배경 + 흰 헤드라인 바 4개 + 우측 아나운서 자리.

    other_day=True 면 헤드라인 글자 자리를 다르게 그리고 밝기를 살짝 바꿉니다
    (다른 날 방송 시뮬레이션 — 템플릿은 같고 헤드라인만 바뀐 경우).
    """
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = 320, 180
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):                      # 파란 그라데이션 배경
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)],
               fill=(int(16 + 30 * t), int(32 + 50 * t), int(96 + 70 * t)))
    for i in range(4):                      # 흰 헤드라인 바
        y0 = 48 + i * 30
        d.rectangle([34, y0, 218, y0 + 20], fill=(245, 245, 245))
        marks = [(48, 96, 150), (44, 120, 130), (52, 88, 170), (46, 140, 110)] \
            if other_day else [(48, 90, 160), (44, 110, 140), (50, 100, 150), (46, 130, 120)]
        x0, mw, mh = marks[i]
        for j in range(3):                  # 헤드라인 글자처럼 보이는 막대
            d.rectangle([x0 + j * 52, y0 + 5, x0 + j * 52 + mw // 4, y0 + 15],
                        fill=(28, 38, 68))
    d.rectangle([238, 30, 292, 168], fill=(238, 232, 222))   # 우측 아나운서 자리(밝은 옷)
    d.ellipse([248, 34, 282, 68], fill=(222, 178, 150))      # 얼굴 자리
    d.rectangle([286, 8, 314, 22], fill=(255, 255, 255))     # 우상단 로고 자리
    if other_day:
        arr = np.asarray(img).astype(float) * 0.95 + 6.0
        img = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    img.save(path)
    return path


def _field_frame(seed=0):
    """현장 화면처럼 보이는 잡음 프레임 (끝 화면이 아님)"""
    import numpy as np
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (180, 320, 3), dtype=np.uint8)
    green = np.zeros((180, 320, 3), dtype=np.uint8)
    green[:, :, 1] = 120
    return ((base.astype(float) * 0.4 + green.astype(float) * 0.6)
            .astype("uint8"))


# ================================================================ 2) 끝 화면 등록·감지
def test_end_screen_match():
    section("2) 끝 화면 등록·감지 — 합성 단신 화면 · 다른 날 헤드라인 · 현장 화면 오인 방지")
    import numpy as np
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        base = tmp / "prog"
        base.mkdir()
        src = _danshin_image(tmp / "danshin.jpg")
        added, failed = es.register([src], base=base)
        check("단신 화면 등록됨", len(added) == 1 and not failed, (added, failed))
        check("등록 수 1장", es.count(base) == 1, es.count(base))
        check("등록 목록에 파일 있음", len(es.registered_images(base)) == 1)
        refs = es.reference_screens(base)
        check("비교 기준 1장", len(refs) == 1)

        same = np.asarray(Image.open(src).convert("RGB"))
        check("같은 화면 — 유사도 0.95 이상", es.similarity(same, refs[0]) >= 0.95,
              es.similarity(same, refs[0]))
        # JPEG로 다시 저장한 같은 화면 (재인코딩)
        reenc = tmp / "danshin_re.jpg"
        Image.open(src).convert("RGB").save(reenc, quality=85)
        check("재인코딩 화면 — 유사도 0.95 이상",
              es.similarity(np.asarray(Image.open(reenc).convert("RGB")), refs[0]) >= 0.95,
              es.similarity(np.asarray(Image.open(reenc).convert("RGB")), refs[0]))
        # 다른 날: 헤드라인만 바뀐 같은 템플릿
        other = _danshin_image(tmp / "danshin_other.jpg", other_day=True)
        sim_other = es.similarity(np.asarray(Image.open(other).convert("RGB")), refs[0])
        check("다른 날 헤드라인 — 유사도 0.80 이상(기본 기준)", sim_other >= 0.80, sim_other)
        # 현장 화면·단색은 끝 화면이 아님
        sim_field = es.similarity(_field_frame(seed=1), refs[0])
        check("현장 화면 — 유사도 0.80 미만", sim_field < 0.80, sim_field)
        blue = np.zeros((180, 320, 3), dtype=np.uint8)
        blue[:, :, 2] = 200
        sim_blue = es.similarity(blue, refs[0])
        check("단색 파랑 — 유사도 0.80 미만", sim_blue < 0.80, sim_blue)
        # 삭제·모두 지우기
        check("한 장 지우기", es.remove(added[0]["이름"], base=base) is True)
        check("지운 뒤 0장", es.count(base) == 0)
        es.register([src], base=base)
        check("모두 지우기", es.clear(base=base) == 1 and es.count(base) == 0)


# ================================================================ 3) 끝 화면으로 구간 끝 자르기
def _make_end_video(tmp):
    """현장(테스트 패턴) 10초 + 파란 화면 5초 영상"""
    video = tmp / "end_src.mp4"
    cmd = [FFMPEG, "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "testsrc=duration=10:size=320x180:rate=25",
           "-f", "lavfi", "-i", "color=c=0x1a3a8c:duration=5:size=320x180:rate=25",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return video, r.returncode


def _make_plain_video(tmp):
    """파란 화면 없는 현장 15초 영상"""
    video = tmp / "plain_src.mp4"
    cmd = [FFMPEG, "-y", "-loglevel", "error",
           "-f", "lavfi", "-i", "testsrc=duration=15:size=320x180:rate=25",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return video, r.returncode


def _register_blue_frame(tmp, base):
    """영상 12초 지점(파란 화면)에서 한 장을 뽑아 끝 화면으로 등록"""
    frame = tmp / "blue_frame.jpg"
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-ss", "12",
           "-i", str(tmp / "end_src.mp4"), "-frames:v", "1", str(frame)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not frame.is_file():
        return [], [("프레임 추출 실패", str(r.stderr)[:200])]
    return es.register([frame], base=base)


def test_end_screen_cut():
    section("3) 끝 화면으로 구간 끝 자르기 — 기사 경로 · 얼굴 단독 경로 · 없으면 그대로")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        base = tmp / "prog"
        base.mkdir()
        video, rc = _make_end_video(tmp)
        check("합성 영상 만듦", rc == 0 and video.is_file(), rc)
        added, failed = _register_blue_frame(tmp, base)
        check("파란 화면 등록됨", len(added) == 1 and not failed, (added, failed))

        # 기사 경로 — 끝 10.0초 뒤에 파란 화면이 오면 여유(1.0초) 앞인 9.0초로 자름
        #   v2.1.8 부터 기본 여유는 0.0초 — 여기서는 1.0초를 줍니다
        found = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out, lines = es.apply_end_screen(found, FFMPEG, video, total=15.0,
                                         base=base, end_window=25.0,
                                         threshold=None, min_len=5.0, end_margin=1.0)
        check("기사 경로 — 끝이 9.0초로 잘림", abs(float(out[0]["end"]) - 9.0) < 0.15,
              out[0]["end"])
        check("기사 경로 — 끝화면보정 기록됨", bool(out[0].get("끝화면보정")),
              out[0].get("끝화면보정"))
        # 얼굴·스튜디오로 이미 끝을 옮긴 구간은 건드리지 않음
        found2 = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True,
                   "스튜디오보정": ["끝 10.00초(스튜디오 시작) 직전"]}]
        out2, _lines2 = es.apply_end_screen(found2, FFMPEG, video, total=15.0,
                                            base=base, end_window=25.0,
                                            threshold=None, min_len=5.0)
        check("이미 옮긴 끝은 그대로", abs(float(out2[0]["end"]) - 10.0) < 1e-6,
              out2[0]["end"])
        # 얼굴 단독 경로 — 리포트 안에 파란 화면이 있으면 그 직전을 끝으로
        reports = [{"no": 1, "start": 0.0, "end": 12.0, "길이": 12.0}]
        out3, _lines3 = es.apply_end_screen_face_only(
            reports, FFMPEG, video, total=15.0, base=base,
            threshold=None, min_len=5.0, end_margin=1.0)
        check("얼굴 단독 — 끝이 9.0초로 잘림", abs(float(out3[0]["end"]) - 9.0) < 0.15,
              out3[0]["end"])
        # 끝 화면이 없는 영상에서는 그대로
        plain, rc2 = _make_plain_video(tmp)
        check("파란 화면 없는 영상 만듦", rc2 == 0 and plain.is_file(), rc2)
        found4 = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out4, _lines4 = es.apply_end_screen(found4, FFMPEG, plain, total=15.0,
                                            base=base, end_window=25.0,
                                            threshold=None, min_len=5.0)
        check("끝 화면 없으면 그대로", abs(float(out4[0]["end"]) - 10.0) < 1e-6,
              out4[0]["end"])
        # 등록이 없으면 아무것도 안 함 (빈 폴더 기준)
        empty_base = tmp / "empty"
        empty_base.mkdir()
        found5 = [{"no": 1, "start": 0.0, "end": 10.0, "찾음": True}]
        out5, lines5 = es.apply_end_screen(found5, FFMPEG, video, total=15.0,
                                           base=empty_base, end_window=25.0,
                                           threshold=None, min_len=5.0)
        check("등록 없으면 그대로·줄 없음",
              abs(float(out5[0]["end"]) - 10.0) < 1e-6 and not lines5,
              (out5[0]["end"], lines5))


# ================================================================ 4) 화면·설정
def test_end_screen_config_ui():
    section("4) 화면·설정 — 끝 화면 등록 UI · 설정.ini · 설치 파일 목록")
    cfg = lm.analysis_config({})
    check("cfg 끝화면 기본 꺼짐(v2.1.8)", cfg["끝화면"] is False, cfg["끝화면"])
    check("cfg 끝화면 기준 80%", abs(cfg["끝화면유사도"] - 0.80) < 1e-6,
          cfg["끝화면유사도"])
    check("DEFAULT 끝화면", lm.DEFAULT.get("끝화면") is False
          and abs(float(lm.DEFAULT.get("끝화면유사도") or 0) - 80.0) < 1e-6,
          (lm.DEFAULT.get("끝화면"), lm.DEFAULT.get("끝화면유사도")))
    ui = text_of("mode_ui.py")
    for need, why in (("끝 화면 등록", "등록 단추"), ("끝 화면으로 끝 자르기", "체크"),
                      ("_build_end_screen", "끝 화면 박스"),
                      ("open_end_register", "등록 열기"),
                      ("remove_end_photo", "한 장 지우기"),
                      ("clear_end_photos", "모두 지우기"),
                      ("end_options", "옵션 읽기")):
        check(f"mode_ui — {why}", need in ui, need)
    check("mode_ui 한 줄 요약에 끝화면", "끝화면 {n_end}장" in ui)
    ini = text_of("shorts_maker.py")
    check("설정.ini 기본값 — 끝화면", "끝화면 = 아니오" in ini)
    check("설정.ini 기본값 — 끝화면유사도", "끝화면유사도 = 80" in ini)
    bc = text_of("build_check.py")
    check("build_check 금지 목록에 끝화면", '"끝화면"' in bc)
    gi = text_of(".gitignore")
    check("gitignore에 끝화면/", "끝화면/" in gi)
    import build_installer as bi
    check("설치 파일 목록 — end_screen.py", "end_screen.py" in bi.APP_FILES)
    spec = text_of("ShortsMaker.spec")
    check("spec hiddenimports — end_screen", '"end_screen"' in spec)
    fa_src = text_of("face_anchor.py")
    check("face_only_find에 끝 화면 체크", "apply_end_screen_face_only" in fa_src)
    lm_src = text_of("landscape_maker.py")
    check("기사 경로에 끝 화면 단계", "apply_end_screen(" in lm_src)


# ================================================================ 5) 단신 따로 자르기
def test_dan_separate():
    section("5) 단신 따로 자르기 — 기본 꺼짐 · 이어진 단신 하나로 묶기 · 단신 최소 30초")
    import studio_detect as sd
    import face_anchor as fa

    # 화면 경로 rows: 리포 / 단신 / (헤드라인 교체 깜빡임 2프레임) / 단신 / 리포 / 단신 / 리포
    rows = ([(float(t), {"리포트앵커": True, "단신": False, "비율": 0.04, "score": 0.8})
             for t in range(100, 180)]
            + [(float(t), {"리포트앵커": False, "단신": True, "비율": 0.93, "score": 0.9})
               for t in range(180, 200)]
            + [(float(t), {"리포트앵커": False, "단신": False, "비율": 0.20, "score": 0.2})
               for t in range(200, 202)]
            + [(float(t), {"리포트앵커": False, "단신": True, "비율": 0.93, "score": 0.9})
               for t in range(202, 230)]
            + [(float(t), {"리포트앵커": True, "단신": False, "비율": 0.05, "score": 0.8})
               for t in range(240, 310)]
            + [(float(t), {"리포트앵커": False, "단신": True, "비율": 0.93, "score": 0.9})
               for t in range(320, 360)]
            + [(float(t), {"리포트앵커": True, "단신": False, "비율": 0.05, "score": 0.8})
               for t in range(370, 450)])
    # 기본(꺼짐) — 단신은 자르지 않고 직전 리포트 끝 경계로만
    reps, skipped = sd.anchor_reports(rows, total=500, min_len=60.0, max_len=300.0)
    check("기본 — 리포트 3개만", len(reps) == 3, [r["start"] for r in reps])
    check("기본 — 단신은 자르지 않음", all(r.get("화면") == "리포트" for r in reps), reps)
    check("기본 — 단신 안내 남김", sum(1 for s in skipped if s.get("단신")) == 3, skipped)
    # 켜면 — 이어진 단신 2개가 하나의 단신 구간으로 묶임
    reps2, _s2 = sd.anchor_reports(rows, total=500, min_len=60.0, max_len=300.0,
                                   dan_separate=True, dan_min_len=30.0)
    dan2 = [r for r in reps2 if r.get("단신")]
    check("켜면 — 구간 5개(리포 3 + 단신 2)", len(reps2) == 5, len(reps2))
    check("켜면 — 단신 구간 2개", len(dan2) == 2, dan2)
    if dan2:
        check("첫 단신 블록 시작 180초", abs(dan2[0]["start"] - 180.0) < 0.01, dan2[0]["start"])
        check("첫 단신 블록 끝 239.9초", abs(dan2[0]["end"] - 239.9) < 0.15, dan2[0]["end"])
        check("첫 단신 블록 묶음 2개", dan2[0].get("묶음") == 2, dan2[0].get("묶음"))
        check("둘째 단신 블록 320~369.9초",
              abs(dan2[1]["start"] - 320.0) < 0.01 and abs(dan2[1]["end"] - 369.9) < 0.15,
              (dan2[1]["start"], dan2[1]["end"]))
    # 단신 최소 60초면 59.9초·49.9초 블록이 통째로 빠짐 (기본 30초면 잡힘)
    reps3, skip3 = sd.anchor_reports(rows, total=500, min_len=60.0, max_len=300.0,
                                     dan_separate=True, dan_min_len=60.0)
    check("단신 최소 60초면 단신 0개", len([r for r in reps3 if r.get("단신")]) == 0, reps3)
    check("단신 최소 60초면 빠진 기록 남김",
          any(s.get("단신") for s in skip3), skip3)

    # 얼굴 경로 — 같은 규칙
    faces = [{"시작": 100.0, "끝": 180.0},
             {"시작": 180.0, "끝": 200.0, "단신": True},
             {"시작": 202.0, "끝": 230.0, "단신": True},
             {"시작": 240.0, "끝": 310.0},
             {"시작": 320.0, "끝": 360.0, "단신": True},
             {"시작": 370.0, "끝": 450.0}]
    freps, _fs = fa.build_reports(faces, total=500, min_len=60.0, max_len=300.0)
    check("얼굴 기본 — 리포트 3개", len(freps) == 3, len(freps))
    freps2, _fs2 = fa.build_reports(faces, total=500, min_len=60.0, max_len=300.0,
                                    dan_separate=True, dan_min_len=30.0)
    fdan = [r for r in freps2 if r.get("단신")]
    check("얼굴 켜면 — 구간 5개", len(freps2) == 5, len(freps2))
    check("얼굴 켜면 — 단신 2개·첫 블록 묶음 2개",
          len(fdan) == 2 and fdan[0].get("묶음") == 2, fdan)
    if fdan:
        check("얼굴 첫 단신 180~239.9초",
              abs(fdan[0]["start"] - 180.0) < 0.01 and abs(fdan[0]["end"] - 239.9) < 0.15,
              (fdan[0]["start"], fdan[0]["end"]))
    # 묶기는 단신 화면에서만 — 리포트는 2초 틈에도 따로 둠
    two_rep = [{"시작": 100.0, "끝": 180.0}, {"시작": 182.0, "끝": 260.0}]
    rrep, _rs = fa.build_reports(two_rep, total=500, min_len=60.0, max_len=300.0,
                                 dan_separate=True, dan_min_len=30.0)
    check("리포트는 묶지 않음(2개 그대로)", len(rrep) == 2, len(rrep))
    # 병합 헬퍼 직접 확인
    merged = sd.merge_dan_blocks([{"시작": 10.0, "끝": 20.0, "단신": True},
                                  {"시작": 22.0, "끝": 30.0, "단신": True},
                                  {"시작": 100.0, "끝": 110.0},
                                  {"시작": 200.0, "끝": 210.0, "단신": True}])
    check("병합 — 2초 틈 단신 2개가 1블록", len(merged) == 3, merged)
    check("병합 — 블록 끝은 뒤 단신 끝", merged[0]["끝"] == 30.0, merged[0])
    check("병합 — 리포트 사이는 그대로", merged[1]["시작"] == 100.0, merged[1])

    # 설정·화면
    cfg = lm.analysis_config({})
    check("cfg 단신 따로 자르기 꺼짐", cfg["단신따로자르기"] is False, cfg["단신따로자르기"])
    check("cfg 단신 최소 30초", abs(cfg["단신최소길이"] - 30.0) < 1e-6, cfg["단신최소길이"])
    ini = text_of("shorts_maker.py")
    check("설정.ini — 단신따로자르기", "단신따로자르기 = 아니오" in ini)
    check("설정.ini — 단신최소길이", "단신최소길이 = 30" in ini)
    ui = text_of("mode_ui.py")
    for need, why in (("단신 화면도 따로 자르기", "따로 자르기 체크"),
                      ("단신 최소", "단신 최소 칸"),
                      ("단신따로자르기", "설정 키")):
        check(f"mode_ui — {why}", need in ui, need)


def main():
    print("쇼츠 메이커 v2.1.2 검사")
    prev.main()
    print()
    test_end_screen_match()
    test_end_screen_cut()
    test_end_screen_config_ui()
    test_dan_separate()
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
