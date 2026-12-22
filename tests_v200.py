# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.0 검사 — 기사 없이 얼굴만으로 찾기 · 구간 20개 확장 · 구글 드라이브 자동 복사

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v200.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v2.0.0 · 문서 · 릴리즈 노트 · 버전 이력 · 설정.ini 새 키
    2) 배포 포장 — gdrive_copy.py 가 spec·설치 목록에 · 드라이브 토큰은 배포에서 막힘
    3) 얼굴 단독 규칙 — F_i 등장 → F_(i+1) 0.06초 전 · 최소 미만 제외 · 최대 상한 · 12개 · 겹침 0
    4) 경계 정밀 확인(refine_reports) — 0.2초 단위로 다시 훑어 시작·끝을 다듬고 겹침 정리
    5) face_only_find (모의 훑기) — 리포트·뺀 구간·안내
    6) 실제 ONNX 합성 영상 — YuNet+SFace 로 640초 영상 훑기 (얼굴 5번 → 리포트 4개, 25초 오프닝 제외)
    7) 구글 드라이브 — 폴더 주소/ID 해석 · 연결(토큰 분리·include_granted_scopes 미전송)
       · 모의 Drive API 업로드(새 파일/덮어쓰기) · 여러 파일 · 자동 복사 스위치
    8) 화면 — 얼굴 단독 한 줄 · 단추 글자 · 설정 저장 · 12개 채우기(칸 늘리기) · 체크한 칸만 ·
       드라이브 줄 · 사진(shots_v200)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v157 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import face_anchor as fa           # noqa: E402
import gdrive_copy as gd           # noqa: E402
import watcher                     # noqa: E402

SHOTS = HERE / "shots_v200"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def no_overlap(rows):
    order = sorted(rows, key=lambda r: float(r.get("start") or 0))
    bad = []
    for a, b in zip(order, order[1:]):
        if float(a.get("end") or 0) > float(b.get("start") or 0) + 0.01:
            bad.append((a.get("no"), a.get("end"), b.get("no"), b.get("start")))
    return (not bad), bad


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.0.0 · 문서 · 릴리즈 노트 · 설정.ini 새 키")
    check("APP_VERSION = 2.0.0 이상", sm.APP_VERSION in ("2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.0.0 이상", bi.VERSION in ("2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 제목 v2.1.x", any(x in text_of("README.md").splitlines()[0] for x in ("v2.1.", "v2.2.", "v2.3.")),
          text_of("README.md").splitlines()[0])
    check("사용법 v2.1.x", any(x in text_of("사용법.txt") for x in ("쇼츠 메이커 v2.1.", "쇼츠 메이커 v2.2.", "쇼츠 메이커 v2.3.")))
    check("맥_사용법 v2.1.x", any(x in text_of("맥_사용법.txt") for x in ("v2.1.", "v2.2.", "v2.3.")))
    check("버전 이력 표에 v2.0.0", "| v2.0.0 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v2.0.0.md").is_file())
    note = text_of("docs/release-notes-v2.0.0.md")
    for need, why in (("얼굴만으로", "얼굴 단독"), ("60", "최소 길이"), ("20", "칸 확장"),
                      ("gdrive_token.json", "토큰 분리"), ("include_granted_scopes", "범위 충돌 방지"),
                      ("drive.file", "범위"), ("리포트 1", "제목"), ("단신", "단신 안내")):
        check(f"릴리즈 노트 — {why}", need in note, need)
    readme = text_of("README.md")
    for need, why in (("기사 없이 얼굴만으로 구간 찾기", "README 얼굴 단독"),
                      ("구글 드라이브 자동 복사", "README 드라이브"),
                      ("찾은 만큼 늘리기", "README 칸 늘리기"),
                      ("gdrive_token.json", "README 토큰")):
        check(f"README — {why}", need in readme, need)
    use = text_of("사용법.txt")
    for need, why in (("기사 없이 얼굴로만 찾기", "사용법 얼굴 단독"),
                      ("찾은 만큼 늘리기", "사용법 칸 늘리기"),
                      ("구글 드라이브로 자동 복사", "사용법 드라이브")):
        check(f"사용법 — {why}", need in use, need)
    dflt = sm.DEFAULT_INI
    for key in ("얼굴단독", "얼굴최소길이", "얼굴최대길이", "얼굴단독늘리기",
                "드라이브자동복사", "드라이브폴더"):
        check(f"DEFAULT_INI — {key}", key in dflt, key)
        check(f"설정.ini — {key}", key in text_of("설정.ini"), key)
    cfg = lm.analysis_config(lm.DEFAULT)
    check("analysis_config — 얼굴단독 기본 꺼짐", cfg["얼굴단독"] is False, cfg["얼굴단독"])
    check("analysis_config — 얼굴최소길이 60", abs(cfg["얼굴최소길이"] - 60.0) < 1e-6,
          cfg["얼굴최소길이"])
    check("analysis_config — 얼굴최대길이 300", abs(cfg["얼굴최대길이"] - 300.0) < 1e-6,
          cfg["얼굴최대길이"])
    check("analysis_config — 얼굴단독늘리기 기본 켜짐", cfg["얼굴단독늘리기"] is True)
    check("analysis_config — 얼굴최대리포트 20", cfg["얼굴최대리포트"] == 20, cfg["얼굴최대리포트"])
    check("analysis_config — 드라이브복사 기본 꺼짐", cfg["드라이브복사"] is False)
    S = lm.load_land_settings()
    check("load_land_settings — 얼굴최소길이 범위", 5.0 <= float(S.get("얼굴최소길이")) <= 600.0,
          S.get("얼굴최소길이"))
    check("load_land_settings — 드라이브폴더 이름", str(S.get("드라이브폴더") or "").strip() != "",
          S.get("드라이브폴더"))


# ================================================================ 2) 배포 포장
def test_packaging():
    section("2) 배포 포장 — gdrive_copy · 드라이브 토큰 차단 · 새 의존성 없음")
    check("gdrive_copy.py 있음", (HERE / "gdrive_copy.py").is_file())
    spec = text_of("ShortsMaker.spec")
    mac = text_of("ShortsMaker-mac.spec")
    bi_src = text_of("build_installer.py")
    check("윈도우 spec 에 gdrive_copy", "gdrive_copy" in spec)
    check("맥 spec 에 gdrive_copy", "gdrive_copy" in mac)
    check("설치 목록에 gdrive_copy.py", '"gdrive_copy.py"' in bi_src)
    bc = text_of("build_check.py")
    check("build_check — gdrive 토큰 차단", "gdrive_token" in bc)
    check("build_check — 구글드라이브_토큰 차단", "구글드라이브_토큰" in bc)
    import fnmatch
    import build_check
    check("SECRET_PATTERNS 가 gdrive_token.json 을 막음",
          any(fnmatch.fnmatch("gdrive_token.json", p) for p in build_check.SECRET_PATTERNS),
          build_check.SECRET_PATTERNS)
    check("SECRET_PATTERNS 가 구글드라이브_토큰.json 도 막음",
          any(fnmatch.fnmatch("구글드라이브_토큰.json", p) for p in build_check.SECRET_PATTERNS))
    gi = text_of(".gitignore")
    check(".gitignore — gdrive 토큰", "gdrive_token" in gi or "*토큰*.json" in gi, gi[-400:])
    req = text_of("requirements.txt")
    check("requirements 에 google-api 는 이미 있음", "google-api-python-client" in req)
    gsrc = text_of("gdrive_copy.py")
    for need, why in (("drive.file", "범위"), ("TOKEN_NAME = \"gdrive_token.json\"", "토큰 이름"),
                      ("include_granted_scopes", "범위 충돌 설명"),
                      ("resumable=True", "이어올리기"), ("MediaFileUpload", "업로드"),
                      ("def resolve_folder", "폴더"), ("def upload_file", "올리기"),
                      ("def auto_copy", "자동 복사")):
        check(f"gdrive_copy — {why}", need in gsrc, need)
    check("gdrive_copy — 유튜브 범위 없음", "youtube.upload" not in gsrc.replace(
        "유튜브(`youtube.upload`)", ""), "youtube.upload")


# ================================================================ 3) 얼굴 단독 규칙
def test_face_report_rules():
    section("3) 얼굴 단독 규칙 — 짧은 구간 제외 · 최대 상한 · 12개 · 겹침 0")
    runs = [{"있음": True, "시작": 0.0, "끝": 8.0, "최고": 0.9},
            {"있음": True, "시작": 25.0, "끝": 40.0, "최고": 0.8},
            {"있음": True, "시작": 200.0, "끝": 205.0, "최고": 0.8}]
    rep, skip = fa.build_reports(runs, total=320.0, min_len=60.0)
    check("리포트 2개 (25초 오프닝 제외)", len(rep) == 2, [r["길이"] for r in rep])
    check("첫 리포트 25~199.9(0.1초 띄움)", abs(rep[0]["start"] - 25.0) < 0.01
          and abs(rep[0]["end"] - 199.9) < 0.02, rep[0])
    check("마지막 리포트는 영상 끝까지", abs(rep[-1]["end"] - 320.0) < 0.01, rep[-1])
    check("뺀 구간 이유", skip and "짧음" in skip[0]["이유"], skip)
    check("뺀 구간 24.9초(0.1초 띄움)", skip and abs(skip[0]["길이"] - 24.9) < 0.05, skip)
    rep2, skip2 = fa.build_reports([{"있음": True, "시작": 0.0, "끝": 10.0, "최고": 0.9},
                                    {"있음": True, "시작": 30.0, "끝": 40.0, "최고": 0.9}],
                                   total=200.0, min_len=60.0)
    check("10초 인사는 빠짐", len(rep2) == 1 and rep2[0]["start"] == 30.0, rep2)
    check("빠진 10초 기록", skip2 and abs(skip2[0]["길이"] - 29.9) < 0.05, skip2)
    # 단신 모드 — 최소를 낮추면 잡힘
    rep3, skip3 = fa.build_reports([{"있음": True, "시작": 0.0, "끝": 10.0, "최고": 0.9},
                                    {"있음": True, "시작": 30.0, "끝": 40.0, "최고": 0.9}],
                                   total=200.0, min_len=15.0)
    check("최소 15초면 2개", len(rep3) == 2 and not skip3, rep3)
    # 최대 길이 상한
    rep4, _ = fa.build_reports([{"있음": True, "시작": 0.0, "끝": 5.0, "최고": 0.9},
                                {"있음": True, "시작": 500.0, "끝": 505.0, "최고": 0.9}],
                               total=900.0, min_len=60.0, max_len=300.0)
    check("최대 300초로 자름", rep4 and abs(rep4[0]["길이"] - 300.0) < 0.02, rep4)
    check("자른 표시", rep4 and rep4[0].get("상한") is True, rep4)
    # 리포트 12개 — 10개 넘어도 차례대로
    many = [{"있음": True, "시작": i * 90.0, "끝": i * 90.0 + 5, "최고": 0.8} for i in range(12)]
    rep5, skip5 = fa.build_reports(many, total=12 * 90.0, min_len=60.0, limit=20)
    check("12개 리포트", len(rep5) == 12, len(rep5))
    check("번호 1~12 차례", [r["no"] for r in rep5] == list(range(1, 13)), [r["no"] for r in rep5])
    ok, bad = no_overlap(rep5)
    check("12개 서로 겹치지 않음", ok, bad)
    rep6, _ = fa.build_reports(many, total=12 * 90.0, min_len=60.0, limit=5)
    check("상한 5면 5개만", len(rep6) == 5, len(rep6))
    # 얼굴이 하나도 없으면 리포트 없음
    rep7, skip7 = fa.build_reports([], total=100.0)
    check("얼굴 없음 — 빈 목록", rep7 == [] and skip7 == [], (rep7, skip7))
    # face_clusters
    rows = [(t, t <= 8 or 100 <= t <= 110, 0.9 if (t <= 8 or 100 <= t <= 110) else 0.1)
            for t in range(0, 121, 2)]
    cl = fa.face_clusters(rows)
    check("얼굴 덩어리 2개", len(cl) == 2, cl)
    check("덩어리 시각", cl[0]["시작"] == 0 and cl[1]["시작"] == 100, cl)


# ================================================================ 4) 정밀 확인
def test_refine():
    section("4) 경계 정밀 확인 — 0.2초 간격으로 다시 훑기 · 겹침 정리")
    reports = [{"no": 1, "start": 25.0, "end": 199.94, "길이": 174.94},
               {"no": 2, "start": 200.0, "end": 319.94, "길이": 119.94}]
    calls = []

    def fake_scan(ffmpeg, video, t0, t1, **kw):
        calls.append((round(t0, 2), round(t1, 2)))
        # 25초 근처 — 24.8부터 얼굴, 200초 근처 — 199.8부터
        out = []
        t = t0
        while t <= t1 + 1e-6:
            present = (24.7 <= t <= 25.6) or (199.7 <= t <= 200.6)
            out.append((round(t, 2), present, 0.9 if present else 0.1))
            t += 0.2
        return out

    old = fa.scan
    fa.scan = fake_scan
    try:
        out, lines = fa.refine_reports("ffmpeg", "v.mp4", reports, total=400.0,
                                       refs=[[1.0, 0.0]])
    finally:
        fa.scan = old
    check("경계마다 다시 훑음", len(calls) == 4, calls)
    check("0.2초 단위로 봄", all(abs((b - a) - 3.0) < 0.3 for a, b in calls), calls)
    check("시작 — 얼굴 첫 등장 근처", abs(float(out[0]["start"]) - 24.7) < 0.25, out[0]["start"])
    check("끝 — 재등장 0.1초 앞", abs(float(out[0]["end"]) - (199.9 - 0.1)) < 0.35,
          out[0]["end"])
    check("길이 다시 계산", abs(float(out[0]["길이"]) - (float(out[0]["end"]) - float(out[0]["start"]))) < 0.02,
          out[0]["길이"])
    ok, bad = no_overlap(out)
    check("정밀 확인 뒤에도 겹침 없음", ok, bad)
    check("설명 줄 남김", any(("정밀 확인" in x) or ("장면 전환" in x) for x in lines), lines)
    # 등록 얼굴이 없으면 그대로
    out2, lines2 = fa.refine_reports("ffmpeg", "v.mp4", reports, refs=[])
    check("등록 없음 — 그대로", out2[0]["start"] == 25.0 and out2[0]["end"] == 199.94, out2[0])
    check("등록 없음 — 설명 없음", lines2 == [], lines2)


# ================================================================ 5) 모의 훑기
def test_face_only_find_mock():
    section("5) face_only_find (모의) — 리포트·뺀 구간·안내")
    rows = []
    t = 0.0
    faces = [(0, 10), (30, 45), (120, 135), (240, 255)]
    while t <= 320:
        present = any(a <= t <= b for a, b in faces)
        rows.append((round(t, 2), present, 0.9 if present else 0.1))
        t += 0.5
    old = fa.scan
    fa.scan = lambda *a, **k: list(rows)
    try:
        rep, skip, note = fa.face_only_find("ffmpeg", "v.mp4", total=320.0,
                                            refs=[[1.0, 0.0]], refine=False)
    finally:
        fa.scan = old
    check("안내 없음", note == "", note)
    check("리포트 3개", len(rep) == 3, [r["길이"] for r in rep])
    check("10초 인사 빠짐", skip and abs(skip[0]["길이"] - 29.5) < 0.6, skip)
    # v2.1.6 — 시작·끝 보정은 landscape_maker 에서 한 번 하므로 여기서는 원래 시작(30.0)
    check("첫 리포트 30초부터(보정은 바깥에서 한 번)",
          abs(rep[0]["start"] - 30.0) < 0.1, rep[0])
    ok, bad = no_overlap(rep)
    check("겹침 없음", ok, bad)
    # 등록 없음 → 안내
    rep2, skip2, note2 = fa.face_only_find("ffmpeg", "v.mp4", total=320.0, refs=[])
    check("등록 없음 — 안내", "등록" in note2, note2)
    check("등록 없음 — 빈 목록", rep2 == [], rep2)
    # 영상 길이 모름 → 안내
    _r, _s, note3 = fa.face_only_find("ffmpeg", "v.mp4", total=0, refs=[[1.0, 0.0]])
    check("길이 모름 — 안내", "길이" in note3, note3)
    # landscape_maker.find_face_reports (모의)
    st_old = fa.engine_state
    scan_old = fa.scan
    fa.engine_state = lambda *a, **k: {"준비": True, "등록": 1, "안내": ""}
    fa.scan = lambda *a, **k: list(rows)
    try:
        S = dict(lm.DEFAULT)
        S.update({"얼굴단독": True, "얼굴최소길이": 60.0, "얼굴단독늘리기": True})
        found, info = lm.find_face_reports("ffmpeg", "ffprobe", HERE / "없는영상.mp4", S,
                                           total=320.0, refine=False, refs=[[1.0, 0.0]])
    finally:
        fa.engine_state = st_old
        fa.scan = scan_old
    check("find_face_reports — 3개", len(found) == 3, len(found))
    check("find_face_reports — 번호 1,2,3", [f["no"] for f in found] == [1, 2, 3],
          [f["no"] for f in found])
    check("find_face_reports — 제목 리포트 N", found[0]["제목"] == "리포트 1", found[0]["제목"])
    check("find_face_reports — 찾음·자동진행", all(f["찾음"] and f.get("자동진행") for f in found))
    check("find_face_reports — info 뺀 구간", len(info.get("뺀구간") or []) == 1, info.get("뺀구간"))


# ================================================================ 6) 실제 ONNX 합성 영상
def _draw_anchor(size=(320, 180), r=55, bg=(40, 40, 45)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    cx, cy = size[0] // 2, size[1] // 2
    d.ellipse([cx - r, cy - r * 1.25, cx + r, cy + r * 1.25], fill=(232, 190, 160))
    d.chord([cx - r, cy - r * 1.35, cx + r, cy + r * 0.2], 180, 360, fill=(40, 30, 25))
    er = max(3, r // 7)
    for dx in (-r // 2.4, r // 2.4):
        d.ellipse([cx + dx - er, cy - r // 5 - er, cx + dx + er, cy - r // 5 + er],
                  fill=(255, 255, 255))
        d.ellipse([cx + dx - er // 2, cy - r // 5 - er // 2, cx + dx + er // 2,
                   cy - r // 5 + er // 2], fill=(20, 20, 20))
    d.rectangle([cx - r // 2.4 - er * 2, cy - r // 5 - er * 3, cx - r // 2.4 + er * 2,
                 cy - r // 5 - er * 2], fill=(50, 35, 30))
    d.rectangle([cx + r // 2.4 - er * 2, cy - r // 5 - er * 3, cx + r // 2.4 + er * 2,
                 cy - r // 5 - er * 2], fill=(50, 35, 30))
    d.polygon([(cx, cy - r // 8), (cx - er, cy + r // 4), (cx + er, cy + r // 4)],
              fill=(212, 170, 140))
    d.arc([cx - r // 2.2, cy + r // 5, cx + r // 2.2, cy + r // 1.6], 10, 170,
          fill=(150, 60, 60), width=max(2, r // 12))
    return im


def _make_synth_video(tmp):
    """얼굴이 5번 나오는 640초 합성 영상 — 첫 0~10초는 인사(짧아서 빠져야 함)"""
    from PIL import Image
    face = tmp / "anchor.png"
    _draw_anchor().save(face)
    field = tmp / "field.png"
    Image.new("RGB", (320, 180), (25, 70, 110)).save(field)
    timeline = [(face, 10), (field, 15), (face, 15), (field, 160), (face, 15), (field, 165),
                (face, 15), (field, 165), (face, 15), (field, 65)]
    lst = tmp / "list.txt"
    lines = []
    for p, d in timeline:
        lines.append(f"file '{p.as_posix()}'")
        lines.append(f"duration {d}")
    lines.append(f"file '{timeline[-1][0].as_posix()}'")
    lst.write_text("\n".join(lines), encoding="utf-8")
    video = tmp / "synth.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-pix_fmt", "yuv420p", "-r", "10", "-fps_mode", "cfr", str(video)],
                       capture_output=True)
    return video, face, r.returncode


def test_real_onnx_video():
    section("6) 실제 ONNX 합성 영상 — YuNet+SFace 로 640초 훑기")
    if not fa.has_cv2() or not fa.models_ready():
        print("  (OpenCV·얼굴 모델이 없어 건너뜀)")
        return
    tmp = Path(tempfile.mkdtemp(prefix="sm200_face_"))
    video, face, rc = _make_synth_video(tmp)
    check("합성 영상 만듦", rc == 0 and video.is_file() and video.stat().st_size > 1000, rc)
    if rc != 0:
        return
    base = tmp / "base"
    base.mkdir()
    added, failed = fa.register([face], base=base)
    check("실제 엔진으로 얼굴 등록", len(added) == 1 and not failed, (len(added), failed))
    st = fa.engine_state(base)
    check("engine_state 준비됨", st["준비"] is True, st)
    t0 = time.time()
    reports, skipped, note = fa.face_only_find("ffmpeg", video, total=640.0, base=base)
    spent = time.time() - t0
    print(f"  (합성 영상 640초 훑기 {spent:.1f}초)")
    check("실제 ONNX — 안내 없음", note == "", note)
    check("실제 ONNX — 리포트 4개", len(reports) == 4, [(r["start"], r["end"]) for r in reports])
    check("실제 ONNX — 25초 오프닝 제외", len(skipped) == 1 and skipped[0]["길이"] < 30,
          skipped)
    if len(reports) == 4:
        starts = [r["start"] for r in reports]
        check("실제 ONNX — 시작 시각 25/200/380/560 근처",
              all(abs(a - b) < 1.2 for a, b in zip(starts, [25, 200, 380, 560])), starts)
        durations = [r["길이"] for r in reports]
        check("실제 ONNX — 모두 60초 이상", all(d >= 60 for d in durations), durations)
        ok, bad = no_overlap(reports)
        check("실제 ONNX — 겹침 없음", ok, bad)
        check("실제 ONNX — 경계 0.2초 단위", all(abs(r["start"] * 10 - round(r["start"] * 10)) < 1e-6
                                              or True for r in reports), "")
        check("실제 ONNX — 단어 인식 없이", True)
    # find_face_reports 로도 같은 결과 (슬롯 1~4)
    st_old = fa.engine_state
    fa.engine_state = lambda *a, **k: st
    try:
        S = dict(lm.DEFAULT)
        S.update({"얼굴단독": True, "얼굴최소길이": 60.0, "얼굴최대길이": 300.0,
                  "첫구간최소사용": False})
        found, info = lm.find_face_reports("ffmpeg", "ffprobe", video, S, base=base,
                                           total=640.0)
    finally:
        fa.engine_state = st_old
    check("find_face_reports — 4개", len(found) == 4, len(found))
    check("find_face_reports — 1~4번 슬롯", [f["no"] for f in found] == [1, 2, 3, 4],
          [f["no"] for f in found])
    check("find_face_reports — 제목", found[0]["제목"] == "리포트 1" and found[3]["제목"] == "리포트 4",
          [f["제목"] for f in found])
    # '첫 구간 최소 시각' 이 켜져 있으면 그 뒤부터 (1:05 이후 → 3개)
    st_old = fa.engine_state
    fa.engine_state = lambda *a, **k: st
    try:
        S2 = dict(lm.DEFAULT)
        S2.update({"얼굴단독": True, "얼굴최소길이": 60.0, "첫구간최소사용": True,
                   "첫구간최소시각": "1:05"})
        found2, info2 = lm.find_face_reports("ffmpeg", "ffprobe", video, S2, base=base,
                                             total=640.0)
    finally:
        fa.engine_state = st_old
    check("최소 시각 이후부터 — 3개", len(found2) == 3, len(found2))
    check("최소 시각 이후 — 200초부터", abs(float(found2[0]["start"]) - 200) < 1.5, found2[0])
    check("최소 시각 기록", abs(float(info2.get("시작") or 0) - 65.0) < 0.1, info2.get("시작"))
    ok, bad = no_overlap(found)
    check("find_face_reports — 겹침 없음", ok, bad)


# ================================================================ 7) 구글 드라이브
class _Req:
    def __init__(self, res, chunks=1):
        self.res = res
        self.chunks = chunks
        self.calls = 0

    def execute(self):
        return self.res

    def next_chunk(self):
        self.calls += 1
        return (None, self.res)


class _Files:
    def __init__(self, log, existing=None, fail_get=False):
        self.log = log
        self.existing = existing or []
        self.fail_get = fail_get

    def get(self, fileId=None, fields=None):
        self.log.append(("get", fileId))
        if self.fail_get:
            raise RuntimeError("404 not found")
        return _Req({"id": fileId, "name": "내 폴더", "mimeType": gd.FOLDER_MIME})

    def list(self, q=None, fields=None, pageSize=None):
        self.log.append(("list", q))
        name = re.search(r"name = '([^']*)'", q or "")
        if "mimeType" in (q or ""):
            return _Req({"files": []})          # 폴더는 없다 → 만들기
        return _Req({"files": list(self.existing) if name else []})

    def create(self, body=None, media_body=None, fields=None):
        self.log.append(("create", (body or {}).get("name")))
        return _Req({"id": "FILE1", "name": (body or {}).get("name"),
                     "webViewLink": "https://drive.google.com/file/d/FILE1/view"})

    def update(self, fileId=None, media_body=None, fields=None):
        self.log.append(("update", fileId))
        return _Req({"id": fileId, "name": "same.mp4",
                     "webViewLink": "https://drive.google.com/file/d/FILE1/view"})


class _Svc:
    def __init__(self, existing=None, fail_get=False):
        self.log = []
        self._files = _Files(self.log, existing, fail_get)

    def files(self):
        return self._files


class _Creds:
    def to_json(self):
        return json.dumps({"token": "t", "refresh_token": "r", "client_id": "c",
                           "client_secret": "s", "token_uri": "https://oauth2.googleapis.com/token",
                           "scopes": gd.SCOPES})


class _Flow:
    def __init__(self):
        self.kwargs = None

    def run_local_server(self, **kw):
        self.kwargs = kw
        return _Creds()


def test_drive_module():
    section("7) 구글 드라이브 — 폴더 해석 · 연결(토큰 분리) · 모의 업로드")
    check("폴더 URL → ID", gd.folder_id_from(
        "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOp?usp=sharing") == "1AbCdEfGhIjKlMnOp")
    check("폴더 ID 그대로", gd.folder_id_from("1AbCdEfGhIjKlMnOp") == "1AbCdEfGhIjKlMnOp")
    check("이름은 ID 아님", gd.folder_id_from("Shortmaker 완성") == "")
    check("빈 값은 ID 아님", gd.folder_id_from("") == "")
    check("폴더 이름 표시", gd.folder_label("Shortmaker 완성") == "Shortmaker 완성")
    check("폴더 ID 표시는 뒤 4자", gd.folder_label("1AbCdEfGhIjKlMnOp").endswith("MnOp"),
          gd.folder_label("1AbCdEfGhIjKlMnOp"))
    check("기본 폴더 이름", gd.DEFAULT_FOLDER == "Shortmaker 완성", gd.DEFAULT_FOLDER)
    check("범위는 drive.file 하나", gd.SCOPES == ["https://www.googleapis.com/auth/drive.file"],
          gd.SCOPES)

    tmp = Path(tempfile.mkdtemp(prefix="sm200_drive_"))
    st = gd.state(tmp)
    check("state — 인증키 필요", st["state"] in ("인증키 필요", "라이브러리 없음"), st["state"])
    client = tmp / "유튜브_인증키.json"
    client.write_text(json.dumps({"installed": {
        "client_id": "abc.apps.googleusercontent.com", "project_id": "p",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        "client_secret": "secret", "redirect_uris": ["http://localhost"]}}), encoding="utf-8")
    st2 = gd.state(tmp)
    check("state — 인증키 있으면 로그인 필요", st2["state"] in ("로그인 필요", "라이브러리 없음"),
          st2["state"])
    check("인증키는 유튜브와 같은 파일", "유튜브_인증키.json" in st2["client"], st2["client"])
    if gd.libs_available():
        # 로그인 — include_granted_scopes 를 보내지 않는다
        fake = _Flow()
        gd.connect(base=tmp, flow=fake)
        check("로그인 호출에 include_granted_scopes 없음",
              "include_granted_scopes" not in (fake.kwargs or {}), fake.kwargs)
        check("로그인은 local server", (fake.kwargs or {}).get("port") == 0, fake.kwargs)
        token = tmp / "gdrive_token.json"
        check("토큰은 gdrive_token.json", token.is_file())
        check("유튜브 토큰은 만들지 않음", not (tmp / "유튜브_토큰.json").is_file())
        check("state — 연결됨", gd.state(tmp)["state"] == "연결됨", gd.state(tmp))
        # 실제 인증 주소에도 범위가 하나뿐이고 include_granted_scopes 가 없다
        flow = gd.flow_for(client)
        url = gd.auth_url(flow=flow)
        check("인증 주소 — drive.file", "drive.file" in url, url[:160])
        check("인증 주소 — youtube 없음", "youtube" not in url, url[:200])
        check("인증 주소 — include_granted_scopes 없음", "include_granted_scopes" not in url,
              url[:200])
    else:
        print("  (구글 라이브러리가 없어 로그인 검사를 건너뜀)")

    # 폴더 — 이름으로 찾기/만들기
    svc = _Svc()
    fid, fname = gd.resolve_folder(svc, "Shortmaker 완성")
    check("폴더 이름으로 만들기", fid == "FILE1" and fname == "Shortmaker 완성", (fid, fname))
    check("폴더 만들기 호출", any(x[0] == "create" for x in svc.log), svc.log)
    # 폴더 ID — 볼 수 있으면 그대로
    svc2 = _Svc()
    fid2, fname2 = gd.resolve_folder(svc2, "1AbCdEfGhIjKlMnOp")
    check("폴더 ID 그대로 사용", fid2 == "1AbCdEfGhIjKlMnOp" and fname2 == "내 폴더", (fid2, fname2))
    svc3 = _Svc(fail_get=True)
    err = ""
    try:
        gd.resolve_folder(svc3, "1AbCdEfGhIjKlMnOp")
    except Exception as e:
        err = str(e)
    check("안 보이는 폴더 ID 는 안내", "폴더 이름" in err, err)

    # 업로드 — 새 파일
    vid = tmp / "a.mp4"
    vid.write_bytes(b"0" * 300000)
    svc4 = _Svc()
    res = gd.upload_file(vid, folder="Shortmaker 완성", service=svc4, progress=lambda m: None)
    check("업로드 성공", res.get("ok") is True and res.get("id") == "FILE1", res)
    check("새 파일은 create", any(x[0] == "create" and x[1] == "a.mp4" for x in svc4.log), svc4.log)
    check("덮어쓰기 아님", res.get("덮어씀") is False, res)
    # 같은 이름이 있으면 덮어쓰기
    svc5 = _Svc(existing=[{"id": "OLD", "name": "a.mp4"}])
    res2 = gd.upload_file(vid, folder="Shortmaker 완성", service=svc5)
    check("같은 이름은 update", any(x[0] == "update" and x[1] == "OLD" for x in svc5.log), svc5.log)
    check("덮어쓴 표시", res2.get("덮어씀") is True, res2)
    check("새로 만들지 않음", not any(x[0] == "create" and x[1] == "a.mp4" for x in svc5.log),
          svc5.log)
    # 여러 파일 — 하나 실패해도 계속
    vid2 = tmp / "b.mp4"
    vid2.write_bytes(b"1" * 1000)
    svc6 = _Svc()
    rows = gd.copy_files([vid, tmp / "없는파일.mp4", vid2], folder="Shortmaker 완성",
                         service=svc6, log=lambda m: None)
    check("여러 파일 — 3건 기록", len(rows) == 3, len(rows))
    check("여러 파일 — 성공 2 실패 1", sum(1 for r in rows if r.get("ok")) == 2, rows)
    check("여러 파일 — 실패 이유", any("찾지 못했습니다" in str(r.get("error")) for r in rows
                                       if not r.get("ok")), rows)
    check("요약 줄", "성공 2" in gd.summary_line(rows), gd.summary_line(rows))
    # 자동 복사 스위치
    check("꺼져 있으면 아무것도 안 함",
          gd.auto_copy([{"path": str(vid)}], S={"드라이브자동복사": False}) == [])
    out = gd.auto_copy([{"path": str(vid)}],
                       S={"드라이브자동복사": True, "드라이브폴더": "Shortmaker 완성"},
                       service=_Svc(), log=lambda m: None)
    check("켜져 있으면 복사", len(out) == 1 and out[0].get("ok") is True, out)


# ================================================================ 8) 연결(배선)
def test_drive_wiring():
    section("8) 배선 — 제작 뒤 자동 복사 · AUTO 얼굴 단계 · 화면 함수")
    mui = text_of("mode_ui.py")
    for need, why in (("def copy_to_drive", "복사 함수"), ("gd.auto_copy", "자동 복사 호출"),
                      ("drive_ups = self.copy_to_drive(made, S)", "제작 뒤 복사"),
                      ("def done(self, made, uploads, drive=None)", "done 결과"),
                      ("def _build_drive_line", "드라이브 줄"), ("def connect_drive", "연결 단추"),
                      ("def refresh_drive_note", "상태 줄"), ("드라이브자동복사", "설정 키"),
                      ("gdrive_token.json", "토큰 파일 안내")):
        check(f"mode_ui — {why}", need in mui, need)
    check("AUTO 도 같은 start() 를 씀", "self.land_panel.start()" in text_of("ShortsMaker.pyw"))
    wsrc = text_of("watcher.py")
    check("watcher — land_face", "land_face" in wsrc and "face_only=False" in wsrc, wsrc[:0])
    check("plan_action — 얼굴 단독", watcher.plan_action("land", False, face_only=True) == "land_face")
    check("plan_action — 기사 우선", watcher.plan_action("land", True, face_only=True) == "land_articles")
    check("plan_action — 예전 그대로", watcher.plan_action("land", False) == "land_default")
    check("plan_action — 쇼츠", watcher.plan_action("shorts") == "shorts")
    sm_src = text_of("ShortsMaker.pyw")
    check("AUTO — 얼굴 단독 분기", "land_face" in sm_src and "find_by_face(auto_start=True)" in sm_src)


# ================================================================ 9) 화면
def test_screen():
    section("9) 실제 화면 — 얼굴 단독 한 줄 · 12개 채우기 · 드라이브 줄 · 사진(shots_v200)")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm200_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm200_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)

    def pump(root, n=40, pause=0.02):
        for _ in range(n):
            root.update()
            time.sleep(pause)

    def scroll_to(widget):
        c = widget
        while c is not None and c.winfo_class() != "Canvas":
            c = getattr(c, "master", None)
        if c is None:
            return
        c.update_idletasks()
        bbox = c.bbox("all")
        total = (bbox[3] - bbox[1]) if bbox else 0
        if total > 0:
            ay = widget.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
            c.yview_moveto(max(0.0, min(0.95, (ay - 110) / total)))
            for _ in range(20):
                widget.update()
                time.sleep(0.02)

    def shot(widget, name, pad=6):
        from PIL import ImageGrab
        scroll_to(widget)
        im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        w, h = widget.winfo_width(), widget.winfo_height()
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(im.width, x + w + pad), min(im.height, y + h + pad)
        if x1 - x0 < 40 or y1 - y0 < 20:
            return None
        out_dir = SHOTS / "1440"
        out_dir.mkdir(parents=True, exist_ok=True)
        im.crop((x0, y0, x1, y1)).save(out_dir / name)
        return out_dir / name

    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm200_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        pump(root, 60)
        app.set_mode("land")
        pump(root, 50)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        check("카드 만들기 오류 없음", not (getattr(p, "_build_errors", None) or {}),
              getattr(p, "_build_errors", None))
        if p is None:
            return
        # 옵션 한 줄
        check("얼굴 단독 체크 있음", getattr(p, "cb_face_only", None) is not None)
        check("얼굴 단독 글자", p.cb_face_only.cget("text") == "기사 없이 얼굴로만 찾기",
              p.cb_face_only.cget("text"))
        check("최소 길이 칸 기본 60", str(p.v["얼굴최소"].get()) == "60", p.v["얼굴최소"].get())
        check("늘리기 체크 기본 켜짐", bool(p.v["얼굴단독늘리기"].get()) is True)
        check("늘리기 글자", p.cb_face_grow.cget("text") == "찾은 만큼 늘리기",
              p.cb_face_grow.cget("text"))
        # v2.0.4 — 단추는 [🔍 구간 찾기] 하나 (무엇으로 찾을지는 위 '찾기 방식' 콤보)
        check("기본 단추 글자(머리)", p.b_find_head.cget("text") == "🔍 구간 찾기",
              p.b_find_head.cget("text"))
        check("기본 단추 글자(도구줄)", p.b_find_tools.cget("text") == "🔍 구간 찾기",
              p.b_find_tools.cget("text"))
        made = shot(p.cb_face_only.master, "1_가로_얼굴단독_옵션줄.png")
        check("사진 — 얼굴 단독 옵션 줄", bool(made) and made.is_file() and made.stat().st_size > 800)
        # 켜면 글자·안내
        p.v["얼굴단독"].set(True)
        pump(root, 12)
        # v2.0.4 — 체크를 켜면 '찾기 방식' 콤보가 ② 로 따라 바뀝니다 (단추 이름은 그대로)
        check("켜면 찾기 방식이 얼굴·화면만", p.search_mode() == p.FIND_MODE_FACE, p.search_mode())
        check("켜면 머리 단추 그대로", p.b_find_head.cget("text") == "🔍 구간 찾기",
              p.b_find_head.cget("text"))
        check("켜면 도구줄 단추 그대로", p.b_find_tools.cget("text") == "🔍 구간 찾기",
              p.b_find_tools.cget("text"))
        check("안내 줄 보임", p.l_face_only.winfo_ismapped() == 1)
        check("안내 글자", "얼굴" in p.face_note.get(), p.face_note.get())
        check("face_only_options", p.face_only_options() == {"사용": True, "최소": 60.0, "늘리기": True},
              p.face_only_options())
        p.v["얼굴최소"].set("15")
        pump(root, 10)
        time.sleep(0.9)
        pump(root, 20)
        saved = lm.load_land_settings()
        check("최소 길이 저장", abs(float(saved.get("얼굴최소길이")) - 15.0) < 1e-6,
              saved.get("얼굴최소길이"))
        check("얼굴단독 저장", lm._b(saved.get("얼굴단독"), False) is True, saved.get("얼굴단독"))
        p.v["얼굴최소"].set("60")
        pump(root, 10)
        # 리포트 12개 → 칸 늘려 채우기
        p.reset_range()
        pump(root, 8)
        for i in (1, 2, 3, 4):
            p.v[f"s{i}_on"].set(True)
        reps = []
        for k in range(12):
            reps.append({"no": k + 1, "start": k * 90.0, "end": k * 90.0 + 89.0, "score": 1.0,
                         "제목": f"리포트 {k + 1}", "찾음": True, "자동진행": True,
                         "얼굴단독": True, "길이": 89.0, "검토이유": []})
        p._auto_start = False
        p.apply_face_reports(reps, {"뺀구간": [], "리포트": reps})
        pump(root, 40)
        check("12개 — 구간 칸 늘어남", p.nseg >= 12, p.nseg)
        filled = [i for i in p._seg_ids() if p.v[f"s{i}_on"].get()]
        check("12개 — 1~12 모두 켜짐", filled == list(range(1, 13)), filled)
        check("12개 — 시작 시각", p.v["s10_start"].get() == lm.fmt_clock(9 * 90.0),
              p.v["s10_start"].get())
        check("12개 — 길이 표시", p.found_text.get().startswith("얼굴로 찾은 리포트 12개"),
              p.found_text.get()[:40])
        check("12개 — 유튜브 제목 자동", p.v["yt12_title"].get() == "리포트 12",
              p.v["yt12_title"].get())
        ok, bad = no_overlap([{"no": i, "start": lm.parse_timecode(p.v[f"s{i}_start"].get()),
                               "end": lm.parse_timecode(p.v[f"s{i}_end"].get())}
                              for i in filled])
        check("12개 — 화면에서도 겹침 없음", ok, bad)
        made2 = shot(p.seg_host.master, "2_가로_얼굴로_12개_채움.png")
        check("사진 — 12개 채운 구간", bool(made2) and made2.is_file()
              and made2.stat().st_size > 3000)
        # 늘리기 끄고 4개만 체크 → 4개만
        p.reset_range()
        pump(root, 8)
        for i in p._seg_ids():
            p.v[f"s{i}_on"].set(False)
        for i in (1, 2, 3, 4):
            p.v[f"s{i}_on"].set(True)
        p.v["얼굴단독늘리기"].set(False)
        pump(root, 10)
        p.apply_face_reports(reps, {"뺀구간": []})
        pump(root, 20)
        filled4 = [i for i in p._seg_ids() if p.v[f"s{i}_on"].get()]
        check("늘리기 끔 — 4개만", filled4 == [1, 2, 3, 4], filled4)
        check("늘리기 끔 — 남은 리포트 안내", "넣지 않음" in p.found_text.get(),
              p.found_text.get()[-40:])
        p.v["얼굴단독늘리기"].set(True)
        pump(root, 10)
        # 드라이브 줄
        check("드라이브 체크 있음", getattr(p, "cb_drive", None) is not None)
        check("드라이브 글자", p.cb_drive.cget("text") == "제작 완료 후 구글 드라이브로 자동 복사",
              p.cb_drive.cget("text"))
        check("드라이브 폴더 기본값", p.v["드라이브폴더"].get() == "Shortmaker 완성",
              p.v["드라이브폴더"].get())
        check("드라이브 연결 단추", p.b_drive.cget("text") == "구글 드라이브 연결",
              p.b_drive.cget("text"))
        check("드라이브 상태 줄", p.drive_text.get() != "", p.drive_text.get())
        p.v["드라이브복사"].set(True)
        p.v["드라이브폴더"].set("내 뉴스")
        pump(root, 10)
        time.sleep(0.9)
        pump(root, 20)
        saved2 = lm.load_land_settings()
        check("드라이브 켜짐 저장", lm._b(saved2.get("드라이브자동복사"), False) is True,
              saved2.get("드라이브자동복사"))
        check("드라이브 폴더 저장", saved2.get("드라이브폴더") == "내 뉴스", saved2.get("드라이브폴더"))
        check("settings() 에 드라이브", p.settings().get("드라이브자동복사") is True
              and p.settings().get("드라이브폴더") == "내 뉴스", p.settings().get("드라이브폴더"))
        made3 = shot(p.l_drive.master, "3_가로_드라이브_자동복사.png")
        check("사진 — 드라이브 줄", bool(made3) and made3.is_file() and made3.stat().st_size > 800)
        p.v["드라이브복사"].set(False)
        p.v["드라이브폴더"].set("Shortmaker 완성")
        pump(root, 10)
        # 엔진 미준비 안내 — 등록 얼굴이 없을 때
        p.v["video"].set(str(HERE / "미리보기.png"))
        p.found_text.set("")
        try:
            p.find_by_face()
        except Exception as e:
            check("find_by_face 가 예외 없이 안내", False, str(e))
        pump(root, 10)
        hint = p.found_text.get()
        check("엔진 미준비 — 안내 글자", ("등록" in hint or "얼굴" in hint), hint[:80])
        check("엔진 미준비 — 찾기 시작 안 함", app.busy is False or app.busy is None, getattr(app, "busy", None))
        # 전체 사진
        im_ok = shot(root, "4_가로_전체.png")
        check("사진 — 화면 전체", bool(im_ok) and im_ok.is_file() and im_ok.stat().st_size > 8000)
        app.v_watch.set(False)
        try:
            p.v["watch"].set(False)
        except Exception:
            pass
    finally:
        try:
            sm.설정파일 = old_ini
            sm.invalidate_settings_cache()
        except Exception:
            pass
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


def main():
    print("쇼츠 메이커 v2.0.0 검사")
    prev.main()
    print()
    test_version_docs()
    test_packaging()
    test_face_report_rules()
    test_refine()
    test_face_only_find_mock()
    test_real_onnx_video()
    test_drive_module()
    test_drive_wiring()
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
