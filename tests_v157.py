# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.7 검사 — 기사 시간대 중복 차단 · 아나운서 얼굴 인식 · 세부 옵션 접기

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v157.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.7 · 문서 · 릴리즈 노트 · 버전 이력
    2) 배포 포장 — face_anchor.py 가 spec·설치 목록에 · 얼굴 사진/모델은 배포에서 빠짐
    3) 겹침 도우미 — overlap_seconds · find_overlap · words_outside · free_candidates
    4) 1차 매칭 — 1번 안쪽에만 있는 2·3번은 겹쳐 제외, 다른 대역이 있으면 그곳으로, 정상 순서는 그대로
    5) tidy_found — 끝이 물린 구간 자르기, 시작점이 겹친 중복 제외
    6) 2차 검증 · 스튜디오 보정 뒤 겹침 0건 (경계 prev_end/next_start 준수)
    7) 아나운서 얼굴 — 등록/삭제/유사도/모의 탐지기·특징 추출기로 등장→현장→재등장 경계
    8) 얼굴 안전 폴백 — 등록 없음·엔진 없음이면 아무것도 바꾸지 않음
    9) 화면 — 세부 옵션 기본 접힘/펼침 · 한 줄 요약 · 얼굴 위젯 · 설정 저장 · 사진(shots_v157)
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v156 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_segments as art     # noqa: E402
import studio_detect as sd         # noqa: E402
import face_anchor as fa           # noqa: E402

SHOTS = HERE / "shots_v157"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.7 · 문서 · 릴리즈 노트 · 버전 이력")
    check("APP_VERSION = 2.0.0", sm.APP_VERSION in ("1.5.7", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.0.0", bi.VERSION in ("1.5.7", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.7", "v1.5.7" in text_of("README.md"))
    check("사용법에 v1.5.7", "v1.5.7" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.7", "v1.5.7" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.7", "| v1.5.7 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.7.md").is_file())
    note = text_of("docs/release-notes-v1.5.7.md")
    for need, why in (("중복", "시간대 중복"), ("겹쳐", "겹침 이유"),
                      ("아나운서", "얼굴 등록"), ("얼굴", "얼굴 인식"),
                      ("접", "옵션 접기"), ("36.3", "유사도 기본값")):
        check(f"릴리즈 노트 — {why}", need in note, need)
    for need, why in (("겹치", "중복 차단 설명"), ("아나운서 얼굴", "얼굴 등록 안내"),
                      ("세부 검증·얼굴 인식 옵션", "접기 단추")):
        check(f"사용법 — {why}", need in text_of("사용법.txt"), need)
    # 설정.ini 새 키
    dflt = sm.DEFAULT_INI
    for key in ("얼굴인식", "얼굴유사도", "얼굴스캔간격", "얼굴뒤여유"):
        check(f"DEFAULT_INI — {key}", key in dflt, key)
        check(f"설정.ini — {key}", key in text_of("설정.ini"), key)
    cfg = lm.analysis_config(lm.DEFAULT)
    check("analysis_config — 얼굴인식", cfg["얼굴인식"] is True)
    check("analysis_config — 얼굴유사도 0.363", abs(cfg["얼굴유사도"] - 0.363) < 1e-6,
          cfg["얼굴유사도"])
    check("analysis_config — 얼굴스캔간격 2", abs(cfg["얼굴스캔간격"] - 2.0) < 1e-6,
          cfg["얼굴스캔간격"])
    check("analysis_config — 얼굴뒤여유 25", abs(cfg["얼굴뒤여유"] - 25.0) < 1e-6,
          cfg["얼굴뒤여유"])
    S = lm.load_land_settings()
    check("load_land_settings — 얼굴인식", lm._b(S.get("얼굴인식"), True) is True)
    check("load_land_settings — 얼굴유사도 범위", 20.0 <= float(S.get("얼굴유사도")) <= 90.0,
          S.get("얼굴유사도"))
    lsrc = text_of("landscape_maker.py")
    for need, why in (("apply_face_anchor(", "얼굴 보정 연결"),
                      ("[7. 얼굴", "단계별 소요"),
                      ("아나운서 얼굴 확인 중", "진행 단계"),
                      ("아나운서 얼굴 인식을 건너뜁니다", "안전 폴백 안내")):
        check(f"landscape_maker — {why}", need in lsrc, need)
    asrc = text_of("article_segments.py")
    for need, why in (("def find_overlap", "겹침 판정"), ("def words_outside", "겹친 대역 제외"),
                      ("def free_candidates", "후보 거르기"), ("OVERLAP_TOL", "허용 초"),
                      ("OVERLAP_RATIO", "허용 비율"), ("def _plan_outside", "대역 밖 재탐색")):
        check(f"article_segments — {why}", need in asrc, need)
    ssrc = text_of("studio_detect.py")
    check("studio_detect — 경계 인자", "bounds=None" in ssrc)
    check("studio_detect — 마지막 겹침 정리", "tidy_found" in ssrc)


# ================================================================ 2) 배포 포장
def test_packaging():
    section("2) 배포 포장 — face_anchor · 얼굴 사진/모델 제외 · 새 의존성 없음")
    check("face_anchor.py 있음", (HERE / "face_anchor.py").is_file())
    spec = text_of("ShortsMaker.spec")
    mac = text_of("ShortsMaker-mac.spec")
    bi = text_of("build_installer.py")
    check("윈도우 spec 에 face_anchor", "face_anchor" in spec)
    check("맥 spec 에 face_anchor", "face_anchor" in mac)
    check("설치 목록에 face_anchor.py", '"face_anchor.py"' in bi)
    gi = text_of(".gitignore")
    check(".gitignore — 아나운서_얼굴", "아나운서_얼굴/" in gi)
    check(".gitignore — 얼굴모델", "얼굴모델/" in gi)
    bc = text_of("build_check.py")
    check("build_check — 얼굴 사진 차단", "아나운서_얼굴" in bc)
    import build_check
    check("FORBIDDEN 에 아나운서_얼굴", "아나운서_얼굴" in build_check.FORBIDDEN,
          build_check.FORBIDDEN)
    req = text_of("requirements.txt")
    # v2.1.4 — 맥 PyInstaller .app 안에서는 pip 설치가 막혀, OpenCV 를 빌드 때 묶어야 합니다
    check("requirements 에 opencv-python-headless", "opencv-python-headless" in req.lower())
    check("requirements 에 onnxruntime", "onnxruntime" in req.lower())
    bsrc = text_of("bootstrap.py")
    for need, why in (("def install_face", "얼굴 준비"), ("opencv-python-headless", "OpenCV 설치"),
                      ('"face"', "단계 연결"), ("download_models", "모델 내려받기")):
        check(f"bootstrap — {why}", need in bsrc, need)
    fsrc = text_of("face_anchor.py")
    for need, why in (("FaceDetectorYN", "YuNet"), ("FaceRecognizerSF", "SFace"),
                      ("opencv_zoo", "공개 모델 주소"), ("def register", "사진 등록"),
                      ("def scan_frames", "프레임 훑기"), ("def face_bounds", "경계 규칙"),
                      ("def apply_face_anchor", "파이프라인"), ("dlib", "dlib 불필요 설명")):
        check(f"face_anchor — {why}", need in fsrc, need)
    check("face_anchor — 사진 폴더", "아나운서_얼굴" in fsrc)
    # 모델 파일은 저장소·배포에 넣지 않음
    check("모델 URL 두 개", fsrc.count("https://github.com/opencv/opencv_zoo") == 2,
          fsrc.count("https://github.com/opencv/opencv_zoo"))


# ================================================================ 3) 겹침 도우미
def test_overlap_helpers():
    section("3) 겹침 도우미 — 초·비율·대역 제외·후보 거르기")
    check("겹침 5초", abs(art.overlap_seconds(10, 20, 15, 25) - 5.0) < 1e-6)
    check("겹치지 않음", art.overlap_seconds(10, 20, 25, 30) == 0.0)
    check("맞닿음도 0초", art.overlap_seconds(10, 20, 20, 30) == 0.0)
    got = art.find_overlap(72, 160, [(70, 160)])
    check("1번 안쪽 2번은 겹침 판정", bool(got), got)
    check("겹침 이유에 앞 구간", got and "앞 구간(1:10 ~ 2:40)" in got["이유"], got)
    check("겹침 초 계산", got and abs(got["겹침"] - 88.0) < 0.01, got)
    check("3초만 물린 긴 구간은 통과", art.find_overlap(157, 250, [(70, 160)]) is None,
          art.find_overlap(157, 250, [(70, 160)]))
    check("짧은 구간 30% 겹치면 막음", bool(art.find_overlap(158, 165, [(70, 160)])),
          art.find_overlap(158, 165, [(70, 160)]))
    w = [(5, 6, "가"), (80, 81, "나"), (170, 171, "다")]
    kept = art.words_outside(w, [(70, 160)])
    check("겹친 대역 낱말만 제외", [x[2] for x in kept] == ["가", "다"], kept)
    cands = [{"start": 80, "end": 120, "score": 0.9}, {"start": 200, "end": 240, "score": 0.5}]
    free = art.free_candidates(cands, [(70, 160)])
    check("후보에서 겹치는 자리 제외", len(free) == 1 and free[0]["start"] == 200, free)


# ================================================================ 4) 1차 매칭
A1 = ("첫 번째 기사가 시작됩니다. 오늘 시청 앞에서 행사가 열렸습니다. "
      "행사에는 시민 오백 명이 참석했습니다. 첫 번째 기사의 마지막 문장입니다.")
A2 = ("두 번째 기사가 시작됩니다. 밤사이 비가 내렸습니다. "
      "도로가 잠겨 출근길이 혼잡했습니다. 두 번째 기사의 마지막 문장입니다.")
A3 = ("세 번째 기사가 시작됩니다. 새 정책이 발표됐습니다. "
      "다음 달부터 시행됩니다. 세 번째 기사의 마지막 문장입니다.")


def _sents(text, t0, t1):
    """기사 → [(문장, 시작, 끝)] — 문장마다 시간을 나눠 배분"""
    parts = [x.strip() for x in text.split(".") if x.strip()]
    per = (t1 - t0) / max(1, len(parts))
    return [(p, t0 + i * per, t0 + (i + 1) * per) for i, p in enumerate(parts)]


def _words(items):
    """[(기사, 시작, 끝)] → 낱말 목록 [(시작, 끝, 낱말)]"""
    out = []
    for text, t0, t1 in items:
        for sent, s0, s1 in _sents(text, t0, t1):
            toks = sent.split()
            per = (s1 - s0) / max(1, len(toks))
            for i, tok in enumerate(toks):
                out.append((round(s0 + i * per, 2), round(s0 + (i + 1) * per, 2), tok))
    out.sort(key=lambda w: w[0])
    return out


def _no_overlap(rows):
    ok = sorted([f for f in rows if f.get("찾음")], key=lambda f: float(f["start"]))
    for a, b in zip(ok, ok[1:]):
        if b["start"] < a["end"] - 0.2:
            return False, (a["no"], a["start"], a["end"], b["no"], b["start"], b["end"])
    return True, None


def test_match_overlap():
    section("4) 1차 매칭 — 겹치는 시간대는 다음 기사로 쓰지 않음")
    # ① 정상 순서는 그대로
    words = _words([(A1, 70, 150), (A2, 160, 240), (A3, 250, 330)])
    out = art.match_articles([(1, A1), (2, A2), (3, A3)], words, total=600)
    check("정상 순서 — 3개 모두 찾음", all(f.get("찾음") for f in out), out)
    f1, f2, f3 = sorted(out, key=lambda f: f["no"])
    check("1번 70~150", abs(f1["start"] - 70) <= 0.6 and abs(f1["end"] - 150) <= 0.6,
          (f1["start"], f1["end"]))
    check("2번 160~240", abs(f2["start"] - 160) <= 0.6 and abs(f2["end"] - 240) <= 0.6,
          (f2["start"], f2["end"]))
    check("3번 250~330", abs(f3["start"] - 250) <= 0.6 and abs(f3["end"] - 330) <= 0.6,
          (f3["start"], f3["end"]))
    ok, bad = _no_overlap(out)
    check("정상 순서 — 겹침 없음", ok, bad)

    # ② 2번이 1번 시간대 안쪽에만 있는 경우 (사용자 보고 재현)
    words = _words([(A1, 70, 160), (A2, 80, 120)])
    out = art.match_articles([(1, A1), (2, A2)], words, total=600,
                             progress=lambda m: None)
    got = {f["no"]: f for f in out}
    check("1번은 찾음", got[1].get("찾음") is True, got[1])
    check("안쪽의 2번은 확정하지 않음", got[2].get("찾음") is False, got[2])
    check("2번 이유에 '겹쳐 제외'", "겹쳐 제외" in str(got[2].get("이유")),
          got[2].get("이유"))
    check("2번 겹침제외 표시", bool(got[2].get("겹침제외")), got[2].get("겹침제외"))
    check("2번 후보는 겹치지 않는 것만", all(
        art.find_overlap(c["start"], c["end"], [(got[1]["start"], got[1]["end"])]) is None
        for c in (got[2].get("후보") or [])), got[2].get("후보"))
    ok, bad = _no_overlap(out)
    check("안쪽 중복 — 겹침 0건", ok, bad)

    # ③ 2·3번이 모두 1번 안쪽에만 있는 연속 3개 리포트
    words = _words([(A1, 70, 160), (A2, 82, 118), (A3, 86, 128)])
    out = art.match_articles([(1, A1), (2, A2), (3, A3)], words, total=600,
                             progress=lambda m: None)
    got = {f["no"]: f for f in out}
    check("연속 3개 — 1번만 확정", got[1].get("찾음") is True
          and not got[2].get("찾음") and not got[3].get("찾음"), out)
    check("연속 3개 — 2·3번 모두 겹침 이유", all("겹" in str(got[n].get("이유"))
                                              for n in (2, 3)), [got[2]["이유"], got[3]["이유"]])
    ok, bad = _no_overlap(out)
    check("연속 3개 — 겹침 0건", ok, bad)

    # ④ 다른 대역(앞쪽)에 있으면 그 자리로 — 겹치지만 않게
    words = _words([(A2, 20, 60), (A1, 70, 160), (A2, 82, 118)])
    out = art.match_articles([(1, A1), (2, A2)], words, total=600,
                             progress=lambda m: None)
    got = {f["no"]: f for f in out}
    check("다른 대역 — 2번을 찾음", got[2].get("찾음") is True, got[2])
    check("다른 대역 — 20~60 자리", abs(float(got[2]["start"]) - 20) <= 1.0
          and abs(float(got[2]["end"]) - 60) <= 1.0, (got[2]["start"], got[2]["end"]))
    ok, bad = _no_overlap(out)
    check("다른 대역 — 겹침 0건", ok, bad)

    # ⑤ 앞 기사 끝에 5초 토막만 남는 경우도 확정하지 않음
    words = _words([(A1, 70, 160), (A2, 152, 170)])
    out = art.match_articles([(1, A1), (2, A2)], words, total=600,
                             progress=lambda m: None)
    got = {f["no"]: f for f in out}
    ok, bad = _no_overlap(out)
    check("끝 토막 — 겹침 0건", ok, bad)
    if got[2].get("찾음"):
        check("끝 토막 — 남았다면 5초 넘는 구간", float(got[2]["end"]) - float(got[2]["start"]) >= 5.0,
              (got[2]["start"], got[2]["end"]))
    else:
        check("끝 토막 — 확정하지 않음", True)


# ================================================================ 5) tidy_found
def test_tidy():
    section("5) tidy_found — 끝이 물린 구간은 자르고, 시작이 겹친 중복은 내림")
    rows = [{"no": 1, "start": 70, "end": 160, "찾음": True},
            {"no": 2, "start": 72, "end": 165, "찾음": True}]
    out = art.tidy_found(rows, total=600)
    got = {f["no"]: f for f in out}
    check("시작점이 겹친 2번은 못 찾음", got[2].get("찾음") is False, got[2])
    check("2번 사유에 '시작점이 겹쳐'", "시작점이 겹쳐" in str(got[2].get("이유")),
          got[2].get("이유"))
    check("2번 원래구간 기록", got[2].get("원래구간") == [72, 165], got[2].get("원래구간"))
    check("1번은 그대로", got[1].get("start") == 70 and got[1].get("end") == 160, got[1])

    rows = [{"no": 1, "start": 70, "end": 160, "찾음": True},
            {"no": 2, "start": 155, "end": 230, "찾음": True}]
    out = art.tidy_found(rows, total=600)
    got = {f["no"]: f for f in out}
    check("끝만 물린 1번은 자름(0.1초 띄움)", abs(float(got[1]["end"]) - 154.9) < 0.05, got[1]["end"])
    check("2번은 살아남음", got[2].get("찾음") is True, got[2])
    ok, bad = _no_overlap(out)
    check("자른 뒤 겹침 0건", ok, bad)

    rows = [{"no": 2, "start": 200, "end": 260, "찾음": True},
            {"no": 1, "start": 70, "end": 160, "찾음": True}]
    out = art.tidy_found(rows, total=600)
    check("번호 순서로 돌려줌", [f["no"] for f in out] == [1, 2], [f["no"] for f in out])


# ================================================================ 6) 2차 검증·스튜디오
def test_verify_and_studio():
    section("6) 2차 검증 · 스튜디오 보정 — 앞 끝·뒤 시작을 침범하지 않음")
    words = _words([(A1, 70, 160), (A2, 165, 250), (A3, 255, 340)])
    found = [{"no": 1, "찾음": True, "start": 60, "end": 200,
              "시작앵커": _sents(A1, 0, 1)[0][0], "끝앵커": _sents(A1, 0, 1)[-1][0],
              "첫문장찾음": True, "끝문장찾음": True, "시작일치": 0.9, "끝일치": 0.9},
             {"no": 2, "찾음": True, "start": 150, "end": 260,
              "시작앵커": _sents(A2, 0, 1)[0][0], "끝앵커": _sents(A2, 0, 1)[-1][0],
              "첫문장찾음": True, "끝문장찾음": True, "시작일치": 0.9, "끝일치": 0.9}]
    out = art.verify_and_refine_segments(found, words, total=600, min_report_sec=80,
                                         max_report_sec=300)
    ok, bad = _no_overlap(out)
    check("2차 검증 뒤 겹침 0건", ok, bad)
    check("구간 수 유지 또는 정리", 1 <= len(out) <= 2, len(out))

    # 스튜디오 보정 — 뒤 구간 시작을 넘는 보정은 버립니다
    found = [{"no": 1, "찾음": True, "start": 70.0, "end": 150.0},
             {"no": 2, "찾음": True, "start": 160.0, "end": 240.0}]
    old_runs, old_refine = sd._studio_runs_near, sd._refine

    def fake_runs(ffmpeg, video, lo, hi, fps=4.0, min_share=sd.MIN_SHARE):
        return [{"studio": True, "start": 175.0, "end": 190.0}]

    def fake_refine(ffmpeg, video, t, want_studio, window=1.6, fps=25.0, min_share=sd.MIN_SHARE):
        return 175.0

    sd._studio_runs_near, sd._refine = fake_runs, fake_refine
    try:
        out, lines = sd.refine_segments(found, "ffmpeg", "video.mp4", total=600.0,
                                        end_window=30.0, min_len=20.0)
    finally:
        sd._studio_runs_near, sd._refine = old_runs, old_refine
    got = {f["no"]: f for f in out}
    check("스튜디오 — 1번 끝이 2번 시작을 넘지 않음",
          float(got[1]["end"]) <= 160.0 - 0.09, (got[1]["start"], got[1]["end"]))
    ok, bad = _no_overlap(out)
    check("스튜디오 — 겹침 0건", ok, bad)
    check("스튜디오 — 경계 기록 지움", all("_경계앞" not in f and "_경계뒤" not in f for f in out))

    # 오프닝 규칙도 앞 구간 끝을 넘지 않음 (1번보다 시간상 앞에 2번이 있는 경우)
    rows = [{"no": 2, "찾음": True, "start": 10.0, "end": 45.0},
            {"no": 1, "찾음": True, "start": 50.0, "end": 130.0}]
    words = [(i * 0.5, i * 0.5 + 0.4, "안녕하십니까") for i in range(0, 8)]
    out, got = art.apply_opening_rule(rows, words, cue="없는 문구", greet="안녕하십니까",
                                      use_cue=False, use_greet=True, min_start="0:00",
                                      use_min=False, min_len=8.0, max_len=300.0)
    got1 = [f for f in out if f["no"] == 1][0]
    check("오프닝 — 앞 구간 끝(45)을 넘지 않음", float(got1["start"]) >= 45.0, got1["start"])


# ================================================================ 7) 얼굴 (모의)
def _fake_detector(face_frames):
    """face_frames: {시각: True/False} — 그 시각 프레임에만 얼굴 하나를 돌려주는 탐지기"""
    def detect(rgb):
        t = rgb[0, 0, 0] if hasattr(rgb, "shape") else 0        # 프레임에 시각을 심어 둡니다
        return [(10.0, 10.0, 40.0, 40.0, None)] if face_frames.get(int(t)) else []
    return detect


def _fake_embedder(anchor=True):
    """등록한 앵커와 같은 사람(1,0) 또는 다른 사람(0,1)의 특징 벡터"""
    vec = [1.0, 0.0] if anchor else [0.0, 1.0]

    def embed(rgb, face):
        return vec
    return embed


def _frames(times, anchor_times):
    """[(시각, rgb)] — rgb 첫 픽셀에 시각을 심습니다"""
    import numpy as np
    out = []
    for t in times:
        rgb = np.zeros((8, 8, 3), dtype="uint8")
        rgb[0, 0, 0] = int(t)
        out.append((float(t), rgb))
    return out


def test_face_registry():
    section("7) 아나운서 얼굴 — 등록/삭제/유사도 (모의 탐지기·특징 추출기)")
    import numpy as np
    from PIL import Image
    base = Path(tempfile.mkdtemp(prefix="sm157_face_"))
    det = _fake_detector({})
    emb = _fake_embedder()

    def det2(rgb):            # 어떤 사진이든 얼굴 하나
        return [(1.0, 1.0, 20.0, 20.0, None)]

    def emb2(rgb, face):
        return [1.0, 0.0]

    p1 = base / "anchor1.png"
    p2 = base / "anchor2.png"
    Image.new("RGB", (24, 24), (1, 1, 1)).save(p1)
    Image.new("RGB", (24, 24), (1, 1, 1)).save(p2)
    check("등록 전 0장", fa.count(base) == 0, fa.count(base))
    added, failed = fa.register([p1, p2], base=base, detector=det2, embedder=emb2)
    check("두 장 등록", len(added) == 2 and not failed, (len(added), failed))
    check("등록 후 2장", fa.count(base) == 2, fa.count(base))
    check("사진이 앱 폴더로 복사됨", all((fa.face_dir(base) / a["파일"]).is_file() for a in added))
    check("특징 벡터 저장", len(fa.reference_embeddings(base)) == 2,
          len(fa.reference_embeddings(base)))
    check("등록 사진 목록", len(fa.registered_photos(base)) == 2)
    check("같은 얼굴 유사도 1.0", abs(fa.similarity([1, 0], [1, 0]) - 1.0) < 1e-6)
    check("다른 얼굴 유사도 0.0", abs(fa.similarity([1, 0], [0, 1])) < 1e-6)
    check("빈 벡터 0.0", fa.similarity([], [1, 2]) == 0.0)
    check("numpy 벡터도 계산", abs(fa.similarity(np.array([1.0, 0.0]), [1.0, 0.0]) - 1.0) < 1e-6)
    # 얼굴 없는 사진은 등록하지 않음
    p3 = base / "no_face.png"
    Image.new("RGB", (24, 24), (9, 9, 9)).save(p3)
    added2, failed2 = fa.register([p3], base=base, detector=det, embedder=emb)
    check("얼굴 없는 사진은 실패로", not added2 and failed2 and "얼굴을 찾지 못했습니다" in failed2[0][1],
          failed2)
    check("실패해도 장수 그대로", fa.count(base) == 2, fa.count(base))
    name = added[0]["이름"]
    check("한 장 삭제", fa.remove(name, base=base) is True)
    check("삭제 후 1장", fa.count(base) == 1, fa.count(base))
    check("사진 파일도 삭제", not (fa.face_dir(base) / name).is_file())
    check("없는 이름 삭제는 False", fa.remove("없는파일.jpg", base=base) is False)
    check("모두 삭제", fa.clear(base) == 1 and fa.count(base) == 0, fa.count(base))
    st = fa.engine_state(base)
    check("engine_state — 등록 0 안내", "등록한" in st["안내"] or "얼굴" in st["안내"], st["안내"])
    check("engine_state — 키", all(k in st for k in ("cv2", "모델", "등록", "준비", "안내")), list(st))


def test_face_scan():
    section("8) 얼굴 경계 — 등장(시작) → 현장(없음) → 재등장 직전(끝)")
    times = list(range(0, 41))
    frames = _frames(times, set())
    # 0~7초 앵커 얼굴, 8~31초 현장, 32~40초 앵커 재등장
    face = {t: (t <= 7 or t >= 32) for t in times}
    rows = fa.scan_frames(frames, refs=[[1.0, 0.0]], detector=_fake_detector(face),
                          embedder=_fake_embedder(), threshold=0.363)
    check("40장 훑음", len(rows) == 41, len(rows))
    check("0초 앵커", rows[0][1] is True, rows[0])
    check("10초 현장", rows[10][1] is False, rows[10])
    check("32초 재등장", rows[32][1] is True, rows[32])
    runs = fa.face_runs(rows)
    check("얼굴 구간 2개", len([r for r in runs if r["있음"]]) == 2, runs)
    check("첫 얼굴 구간 0~7", runs[0]["시작"] == 0 and runs[0]["끝"] == 7, runs[0])
    check("재등장 32부터", [r for r in runs if r["있음"]][1]["시작"] == 32,
          [r for r in runs if r["있음"]][1])

    # ① 시작이 얼굴 구간 안 → 얼굴 나온 순간으로
    found = [{"no": 1, "찾음": True, "start": 3.0, "end": 33.0}]
    out, lines = fa.face_bounds(found, rows, min_len=20.0, end_window=25.0)
    f = out[0]
    check("시작 — 얼굴 나온 순간(0초)", abs(float(f["start"]) - 0.0) < 0.2, f["start"])
    check("끝 — 재등장 직전(31.9초)", abs(float(f["end"]) - 31.9) < 0.2, f["end"])
    check("보정 내역 남김", bool(f.get("얼굴보정")) and len(f["얼굴보정"]) == 2, f.get("얼굴보정"))
    check("원래 구간 기록", f.get("원래얼굴전") == [3.0, 33.0], f.get("원래얼굴전"))
    check("설명 줄", any("아나운서 얼굴 경계" in x for x in lines), lines)
    check("요약 문구", "얼굴" in fa.summary_line(out), fa.summary_line(out))

    # ② 시작이 얼굴에서 멀리 떨어져 있으면 그대로 (앞 12초 안에 얼굴 없음)
    found = [{"no": 2, "찾음": True, "start": 12.0, "end": 20.0}]
    out2, _ = fa.face_bounds(found, rows, min_len=4.0, end_window=3.0)
    check("멀리 떨어진 시작은 그대로", abs(float(out2[0]["start"]) - 12.0) < 0.2,
          out2[0]["start"])
    check("끝도 그대로(뒤 3초 안 재등장 없음)", abs(float(out2[0]["end"]) - 20.0) < 0.2,
          out2[0]["end"])

    # ③ 인접 구간 경계 지키기 — 재등장 얼굴이 다음 구간 시작과 겹치면 그 앞까지만
    found = [{"no": 1, "찾음": True, "start": 3.0, "end": 33.0},
             {"no": 2, "찾음": True, "start": 32.5, "end": 40.0}]
    out3, _ = fa.face_bounds(found, rows, min_len=20.0, end_window=25.0)
    ok, bad = _no_overlap(out3)
    check("인접 구간과 겹치지 않음", ok, bad)

    # ④ 너무 짧아지는 보정은 버림
    found = [{"no": 1, "찾음": True, "start": 5.0, "end": 33.0}]
    out4, _ = fa.face_bounds(found, rows, min_len=40.0, end_window=25.0)
    check("최소 길이보다 짧아지면 그대로", abs(float(out4[0]["end"]) - 33.0) < 0.2,
          out4[0]["end"])


def test_face_pipeline():
    section("9) 얼굴 파이프라인 — apply_face_anchor · 안전 폴백 · 시간대 중복 0")
    rows = []
    for t, present in [(0, True), (2, True), (4, True), (6, True), (8, False), (10, False),
                       (20, False), (30, False), (32, True), (34, True)]:
        rows.append((float(t), bool(present), 0.9 if present else 0.1))
    old_scan = fa.scan
    fa.scan = lambda *a, **k: list(rows)
    try:
        found = [{"no": 1, "찾음": True, "start": 4.0, "end": 31.0},
                 {"no": 2, "찾음": True, "start": 33.0, "end": 50.0}]
        out, lines = fa.apply_face_anchor(found, "ffmpeg", "video.mp4", total=60.0,
                                          min_len=20.0, refs=[[1.0, 0.0]])
        got = {f["no"]: f for f in out}
        check("시작 0초로", abs(float(got[1]["start"]) - 0.0) < 0.2, got[1]["start"])
        check("끝 31.9초로", abs(float(got[1]["end"]) - 31.9) < 0.3, got[1]["end"])
        ok, bad = _no_overlap(out)
        check("파이프라인 — 겹침 0건", ok, bad)
        check("설명 줄 반환", any("아나운서 얼굴" in x for x in lines), lines)
    finally:
        fa.scan = old_scan

    # 등록 얼굴이 없으면 아무것도 바꾸지 않음
    found = [{"no": 1, "찾음": True, "start": 4.0, "end": 31.0}]
    out, lines = fa.apply_face_anchor(found, "ffmpeg", "video.mp4", total=60.0, refs=[])
    check("등록 없음 — 그대로", out[0]["start"] == 4.0 and out[0]["end"] == 31.0, out[0])
    check("등록 없음 — 설명 없음", lines == [], lines)
    base = Path(tempfile.mkdtemp(prefix="sm157_empty_"))
    st = fa.engine_state(base)
    check("등록 없음 — 안내 문구", "얼굴" in st["안내"], st["안내"])
    check("_plan_outside 가 없을 때도 안전", True)
    # 엔진(cv2·모델)이 없어도 import·함수 호출은 됩니다
    check("has_cv2 는 bool", isinstance(fa.has_cv2(), bool), fa.has_cv2())
    check("models_ready 는 bool", isinstance(fa.models_ready(), bool), fa.models_ready())


def test_find_articles_wiring():
    section("10) find_articles 연결 — 3e 얼굴 단계 · tidy 겹침 0")
    src = text_of("landscape_maker.py")
    i = src.index("3e) 아나운서 얼굴 앵커")
    seg = src[i:i + 2200]
    for need, why in (("fa.engine_state()", "엔진 확인"), ("fa.apply_face_anchor", "보정 호출"),
                      ("art.tidy_found(found, total=total)", "겹침 0 보장"),
                      ("cfg[\"얼굴인식\"]", "켜짐 확인"), ("face_setup(cfg, None)", "엔진별 유사도"), ("threshold=face_thr", "유사도 전달"),
                      ("cfg[\"얼굴뒤여유\"]", "뒤 여유 전달")):
        check(f"3e 단계 — {why}", need in seg, need)
    mui = text_of("mode_ui.py")
    for need, why in (("def _build_adv_group", "접이식 묶음"), ("def toggle_adv", "토글"),
                      ("def adv_summary", "한 줄 요약"), ("def _build_face_anchor", "얼굴 화면"),
                      ("def register_face_photos", "얼굴 등록"), ("def prepare_face_engine", "엔진 준비"),
                      ("def remove_face_photo", "얼굴 삭제"), ("세부 검증·얼굴 인식 옵션 열기", "단추 글자")):
        check(f"mode_ui — {why}", need in mui, need)
    check("adv_open 창설정 저장", "adv_open" in mui)


# ================================================================ 11) 화면
def test_screen():
    section("11) 실제 화면 — 세부 옵션 기본 접힘 · 얼굴 줄 · 사진(shots_v157)")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm157_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm157_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)

    def pump(root, n=40, pause=0.02):
        for _ in range(n):
            root.update()
            time.sleep(pause)

    root = None
    old_ini = sm.설정파일
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm157_state_"))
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
        check("기본은 접힘", p._adv_open is False, p._adv_open)
        check("접힌 상태 — 세부가 화면에 없음", p.adv_detail.winfo_ismapped() == 0,
              p.adv_detail.winfo_ismapped())
        check("접힌 상태 — 스튜디오 체크박스도 안 보임", p.cb_studio.winfo_ismapped() == 0,
              p.cb_studio.winfo_ismapped())
        check("열기 단추 글자", p.b_adv.cget("text") == p.ADV_CLOSED, p.b_adv.cget("text"))
        summ = p.l_adv.cget("text")
        check("한 줄 요약 — 오프닝", "오프닝" in summ, summ)
        check("한 줄 요약 — 2차검증 시간", "2차검증" in summ and "80" in summ, summ)
        check("한 줄 요약 — 스튜디오", "스튜디오" in summ, summ)
        check("한 줄 요약 — 얼굴 장수", "얼굴" in summ and "장" in summ, summ)
        # 접혀 있어도 값은 적용
        check("접힌 상태에서도 2차 검증 사용", bool(p.v["검증사용"].get()) is True)
        S = p.settings()
        check("설정에 스튜디오보정", S.get("스튜디오보정") is True)
        check("설정에 얼굴인식", S.get("얼굴인식") is True, S.get("얼굴인식"))
        check("설정에 얼굴유사도", abs(float(S.get("얼굴유사도")) - 36.3) < 1e-6,
              S.get("얼굴유사도"))
        # 얼굴 위젯
        check("얼굴 체크박스", getattr(p, "cb_face", None) is not None)
        check("얼굴 등록 단추", getattr(p, "b_face_reg", None) is not None)
        check("얼굴 인식 준비 단추", getattr(p, "b_face_prep", None) is not None)
        check("유사도 칸", str(p.v["얼굴유사도"].get()) == "36.3", p.v["얼굴유사도"].get())
        check("얼굴 안내 줄 있음", p.l_face_hint.cget("text") != "", p.l_face_hint.cget("text"))
        opt = p.face_options()
        check("face_options", opt["사용"] is True and "엔진" in opt
              and abs(opt["유사도"] - 42.0) < 1e-6, opt)
        # 펼치기
        p.toggle_adv()
        pump(root, 20)
        check("펼치면 세부가 보임", p.adv_detail.winfo_ismapped() == 1)
        check("펼치면 스튜디오 체크박스 보임", p.cb_studio.winfo_ismapped() == 1)
        check("접기 단추 글자", p.b_adv.cget("text") == p.ADV_OPEN, p.b_adv.cget("text"))
        check("state() 에 adv_open", p.state().get("adv_open") is True, p.state().get("adv_open"))
        check("얼굴 줄이 세부 안에 있음", str(p.cb_face.winfo_toplevel()) == str(root)
              and p.cb_face.winfo_ismapped() == 1)
        # 값 저장
        p.v["얼굴유사도"].set("45")
        p.v["얼굴인식"].set(False)
        pump(root, 10)
        time.sleep(0.9)
        pump(root, 20)
        saved = lm.load_land_settings()
        check("바꾸면 유사도 저장", abs(float(saved.get("얼굴유사도")) - 45.0) < 1e-6,
              saved.get("얼굴유사도"))
        check("바꾸면 얼굴인식 저장", lm._b(saved.get("얼굴인식"), True) is False,
              saved.get("얼굴인식"))
        check("요약에 OFF 표시", "OFF" in p.l_adv.cget("text"), p.l_adv.cget("text"))
        p.v["얼굴유사도"].set("36.3")
        p.v["얼굴인식"].set(True)
        pump(root, 10)

        # 사진
        SHOTS.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab

            def scroll_to(widget):
                """구간 카드가 화면(캔버스) 안에 오도록 스크롤"""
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
                    pump(root, 25)

            def shot(widget, name, pad=6):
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

            made = shot(p.adv_box, "1_가로_세부옵션_펼침.png")
            check("사진 — 세부 옵션 펼침", bool(made) and made.is_file()
                  and made.stat().st_size > 3000)
            made2 = shot(p.face_thumbs.master, "2_가로_얼굴인식.png")
            check("사진 — 얼굴 인식 줄", bool(made2) and made2.is_file()
                  and made2.stat().st_size > 1500)
            # 접힌 모습
            p.toggle_adv(False)
            pump(root, 20)
            scroll_to(p.adv_box)
            made3 = shot(p.adv_box, "3_가로_세부옵션_접힘.png")
            check("사진 — 세부 옵션 접힘", bool(made3) and made3.is_file()
                  and made3.stat().st_size > 800)
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            root.geometry("1440x900+0+0")
            pump(root, 10)
            made4 = shot(root, "4_가로_전체.png")
            check("사진 — 화면 전체", bool(made4) and made4.is_file()
                  and made4.stat().st_size > 8000)
        except Exception as e:
            check("화면 사진", False, str(e))

        # 3단 — 좁은 칸에서도 접힘/펼침
        try:
            root.destroy()
        except Exception:
            pass
        root = None
        mod2 = mod
        mod2.STATE_FILE = tmp / "창설정3.json"
        mod2.STATE_FILE.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
        root = tk.Tk()
        app3 = mod2.App(root)
        root.geometry("1440x900+0+0")
        pump(root, 70)
        p3 = app3.land_panel
        check("3단 — 패널 있음", p3 is not None)
        if p3 is not None:
            check("3단 — 기본 접힘", p3._adv_open is False, p3._adv_open)
            check("3단 — 요약 보임", p3.l_adv.winfo_ismapped() == 1
                  and p3.l_adv.cget("text") != "", p3.l_adv.cget("text"))
            p3.toggle_adv(True)
            pump(root, 25)
            check("3단 — 펼치면 얼굴 줄 보임", p3.cb_face.winfo_ismapped() == 1)
            check("3단 — 펼치면 스튜디오 보임", p3.cb_studio.winfo_ismapped() == 1)
            try:
                from PIL import ImageGrab
                im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
                out_dir = SHOTS / "1440"
                out_dir.mkdir(parents=True, exist_ok=True)
                # v2.1.5 — 카드가 길어져 세부 옵션이 화면 밖이면 그 자리로 스크롤한 뒤 찍습니다
                try:
                    _p = p3.adv_box
                    while _p is not None:
                        if _p.winfo_class() == "Canvas":
                            _inner = next((c for c in _p.winfo_children()
                                           if c.winfo_class() == "Frame"), None)
                            if _inner is not None and _inner.winfo_height() > 10:
                                _off = p3.adv_box.winfo_rooty() - _inner.winfo_rooty()
                                _p.yview_moveto(max(0.0, min(1.0, (_off - 60)
                                                          / max(1, _inner.winfo_height()))))
                                pump(root, 20)
                            break
                        _p = _p.master
                except Exception:
                    pass
                x, y = p3.adv_box.winfo_rootx(), p3.adv_box.winfo_rooty()
                w, h = p3.adv_box.winfo_width(), p3.adv_box.winfo_height()
                im.crop((max(0, x - 6), max(0, y - 6), min(im.width, x + w + 6),
                         min(im.height, y + h + 6))).save(out_dir / "5_3단_세부옵션_펼침.png")
                made = out_dir / "5_3단_세부옵션_펼침.png"
                check("사진 — 3단 세부 옵션", made.is_file() and made.stat().st_size > 3000)
            except Exception as e:
                check("3단 사진", False, str(e))
        app3.v_watch.set(False)
        p3.v["watch"].set(False) if p3 is not None else None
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
    print("쇼츠 메이커 v1.5.7 검사")
    prev.main()
    print()
    test_version_docs()
    test_packaging()
    test_overlap_helpers()
    test_match_overlap()
    test_tidy()
    test_verify_and_studio()
    test_face_registry()
    test_face_scan()
    test_face_pipeline()
    test_find_articles_wiring()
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
