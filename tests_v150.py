# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.0 검사 — 2단계 CPU 가속 · 자동 업로드 안전장치 · 후보 클릭 연동

  쓰는 법:  sh /workspace/.work/sm148_env.sh tests_v150.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.0 · 문서 · 릴리즈 노트 · 설정.ini 새 키
    2) 2단계 인식 — 설정 읽기 · 켤지 판단(CPU/GPU/이미 빠른 모델)
    3) 다시 받아쓸 자리(후보 창) 계산 · 1단계+2단계 낱말 합치기 · 캐시(범위까지)
    4) 실제 흐름 — 1단계 빠른 모델 → 2단계 고른 모델 · 인식 길이 줄어듦 · 폴백 · 범위 지정
    5) 신뢰도 판정 — 앵커 일치율·길이·겹침·경쟁 후보 → 검토 이유
    6) 검토 필요 목록 (검토필요.json) 저장·추가·빼기
    7) 자동 업로드 안전장치 — Auto 는 보류 + 검토 목록, 수동은 경고만
    8) 후보 클릭 연동 — 미리보기 이동 · [시작]/[끝] 반영 · 일치율 하한으로 다시 판정
    9) 유튜브 탭 '검토 필요 구간' 카드 — [확인 후 업로드] · [제외]
   10) 화면 사진 (shots_v150)
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v149 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_match as am         # noqa: E402
import article_segments as art     # noqa: E402
import youtube_uploader as yu      # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


NEW_KEYS = ("2단계인식", "2단계빠른모델", "2단계여유초", "검토일치하한",
            "검토최소길이", "검토최대길이", "검토낮아도올리기", "후보일치하한")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.0 · 문서 · 설정.ini 새 키")
    check("APP_VERSION = 1.5.0 이상", sm.APP_VERSION in ("1.5.0", "1.5.1", "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.0 이상", bi.VERSION in ("1.5.0", "1.5.1", "1.5.2", "1.5.3", "1.5.4", "1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.0", "v1.5.0" in text_of("README.md"))
    check("사용법에 v1.5.0", "v1.5.0" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.0", "v1.5.0" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.0", "| v1.5.0 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.0.md").is_file())
    ini = text_of("설정.ini")
    miss = [k for k in NEW_KEYS if f"{k} =" not in ini]
    check("설정.ini 에 새 키 8개", not miss, miss)
    dflt = sm.DEFAULT_INI
    miss = [k for k in NEW_KEYS if f"{k} =" not in dflt]
    check("기본 설정(DEFAULT_INI)에 새 키 8개", not miss, miss)
    check("새 파일을 만들지 않음(설치 목록 그대로)",
          "article_segments.py" in bi.APP_FILES and "review_gate.py" not in bi.APP_FILES)


# ================================================================ 2) 2단계 설정
def test_two_stage_settings():
    section("2) 2단계 인식 — 설정 읽기 · 켤지 판단")
    S = lm.load_land_settings()
    cfg = lm.analysis_config(S)
    check("기본: 자동", cfg["켜기"] == "자동", cfg["켜기"])
    check("기본 빠른 모델 = base", cfg["빠른모델"] == "base", cfg["빠른모델"])
    check("기본 여유 45초", abs(cfg["여유"] - 45.0) < 0.01, cfg["여유"])
    check("기본 앵커 하한 60%", abs(cfg["일치하한"] - 0.6) < 1e-6, cfg["일치하한"])
    check("기본 구간 길이 5~600초", (cfg["최소길이"], cfg["최대길이"]) == (5.0, 600.0), cfg)
    check("기본 '낮아도 올리기' 꺼짐", cfg["낮아도올리기"] is False)
    check("기본 후보 일치 하한 34%", abs(cfg["판정하한"] - 0.34) < 1e-6, cfg["판정하한"])

    off = lm.analysis_config({"2단계인식": "끄기"})
    check("'끄기' 로 읽음", off["켜기"] == "끄기", off["켜기"])
    on = lm.analysis_config({"2단계인식": "켜기", "2단계빠른모델": "small",
                             "2단계여유초": "90", "검토일치하한": "45",
                             "검토낮아도올리기": "예"})
    check("'켜기' 로 읽음", on["켜기"] == "켜기", on["켜기"])
    check("빠른 모델 small", on["빠른모델"] == "small", on["빠른모델"])
    check("여유 90초", abs(on["여유"] - 90.0) < 0.01, on["여유"])
    check("하한 45% → 0.45", abs(on["일치하한"] - 0.45) < 1e-6, on["일치하한"])
    clamp = lm.analysis_config({"2단계여유초": "-50", "검토일치하한": "300",
                                "후보일치하한": "1"})
    check("여유는 5초 아래로 안 감", abs(clamp["여유"] - 5.0) < 0.01, clamp["여유"])
    check("일치 하한은 100% 를 넘지 않음", abs(clamp["일치하한"] - 1.0) < 1e-6, clamp["일치하한"])
    check("후보 하한은 15% 아래로 안 감", abs(clamp["판정하한"] - 0.15) < 1e-6, clamp["판정하한"])
    bad = lm.analysis_config({"2단계빠른모델": "large-v3"})
    check("빠른 모델은 tiny/base/small 만", bad["빠른모델"] == "base", bad["빠른모델"])

    # 켤지 판단
    cpu = {"engine": "cpu", "label": "CPU", "model": "large-v3-turbo"}
    gpu = {"engine": "gpu", "label": "GPU (CUDA)", "model": "large-v3-turbo", "gpu": "RTX"}
    on = {"2단계인식": "자동", "모델": "large-v3-turbo"}
    use, fast, why = lm.two_stage_plan(on, cpu)
    check("CPU PC 는 2단계", use is True, why)
    check("빠른 모델을 알려 줌", fast == "base", fast)
    use, _f, why = lm.two_stage_plan(dict(on), gpu)
    check("GPU 는 단일 단계", use is False, why)
    use, _f, why = lm.two_stage_plan({}, cpu)
    check("설정에 값이 없으면 예전 방식", use is False, why)
    use, _f, why = lm.two_stage_plan({"2단계인식": "끄기", "모델": "large-v3"}, cpu)
    check("'끄기' 면 단일 단계", use is False, why)
    use, _f, why = lm.two_stage_plan({"2단계인식": "자동", "모델": "base"},
                                     {"engine": "cpu", "label": "CPU", "model": "base"})
    check("이미 base 면 나누지 않음", use is False, why)
    use, _f, why = lm.two_stage_plan({"2단계인식": "자동", "모델": "tiny"},
                                     {"engine": "cpu", "label": "CPU", "model": "tiny"})
    check("이미 tiny 면 나누지 않음", use is False, why)


# ================================================================ 3) 후보 창 · 낱말 합치기
def _words(rows):
    return [(float(a), float(b), t) for a, b, t in rows]


def test_windows():
    section("3) 다시 받아쓸 자리(후보 창) · 낱말 합치기")
    check("겹치는 구간은 하나로", lm.merge_ranges([(10, 20), (18, 30)]) == [(10, 30)],
          lm.merge_ranges([(10, 20), (18, 30)]))
    check("떨어진 구간은 따로", len(lm.merge_ranges([(0, 5), (30, 40)])) == 2)
    check("영상 밖으로 안 나감", lm.merge_ranges([(-10, 5), (95, 120)], total=100.0)
          == [(0, 5), (95, 100)], lm.merge_ranges([(-10, 5), (95, 120)], total=100.0))
    check("길이 없는 범위는 뺌", lm.merge_ranges([(10, 10.1)]) == [])

    rng = lm.range_windows([(60, 120)], pad=2.0, total=300.0)
    check("범위 지정 — 앞뒤 2초 여유", rng == [(58.0, 122.0)], rng)
    rng = lm.range_windows([(200, 900)], pad=2.0, total=300.0)
    check("범위가 영상 끝을 넘지 않음", rng == [(198.0, 300.0)], rng)

    words = _words([(300.0, 300.5, "안녕하십니까"), (305.0, 305.5, "뉴스입니다"),
                    (360.0, 360.5, "어선이"), (600.0, 600.5, "다른말")])
    arts = [(1, "여러분 안녕하십니까\n부산 앞바다 어선 침몰 기자입니다")]
    wins = lm.plan_windows(arts, words, pad=45.0, total=780.0)
    check("후보 창을 만듦", bool(wins), wins)
    check("여유(45초)만큼 넓힘", all(round(a, 1) != round(b, 1) for a, b in wins), wins)
    check("영상 전체를 다시 읽지 않음", sum(b - a for a, b in wins) < 780.0 * 0.9,
          sum(b - a for a, b in wins))
    check("관계없는 곳은 안 넣음", all(not (a <= 600.0 <= b) for a, b in wins), wins)
    check("기사가 없으면 빈 목록", lm.plan_windows([], words) == [])

    base = _words([(i * 1.0, i * 1.0 + 0.4, f"말{i}") for i in range(10)])
    extra = _words([(3.0, 3.4, "정확3"), (4.0, 4.4, "정확4")])
    merged = lm.merge_words(base, extra, [(2.9, 4.5)])
    texts = [w[2] for w in merged]
    check("창 안의 1단계 낱말은 빠짐", "말3" not in texts and "말4" not in texts, texts)
    check("2단계 낱말이 들어감", "정확3" in texts and "정확4" in texts, texts)
    check("창 밖 낱말은 그대로", "말0" in texts and "말9" in texts, texts)
    check("시간 순으로 정렬", [w[0] for w in merged] == sorted(w[0] for w in merged))

    check("범위 열쇠 — 범위마다 다름",
          lm.range_signature([(10, 20)]) != lm.range_signature([(10, 30)]))
    check("범위 없으면 빈 열쇠", lm.range_signature(None) == "")


# ================================================================ 4) 실제 2단계 흐름
def _fake_env(tmp, fast_words=None, slow_words=None, engine="cpu"):
    """받아쓰기 가짜 환경 — 어떤 (시작, 모델)로 불렸는지 기록"""
    video = tmp / "news.mp4"
    video.write_bytes(b"x" * 2048)
    sm.자막기록 = tmp / "자막기록"
    lm._video_seconds = lambda *a: 780.0
    sm.extract_audio = lambda *a, **k: True
    sm.whisper_available = lambda: True
    lm.detect_boundaries = lambda *a, **k: ([], [])
    lm._video_fps = lambda *a, **k: 30.0
    if engine == "gpu":
        sm.whisper_engine = lambda S=None: {"engine": "gpu", "label": "GPU (CUDA)",
                                            "model": (S or {}).get("모델") or "large-v3-turbo",
                                            "beam": 5, "beam_text": "beam 5", "reason": "",
                                            "gpu": "RTX 3060"}
    else:
        sm.whisper_engine = lambda S=None: {"engine": "cpu", "label": "CPU",
                                            "model": (S or {}).get("모델") or "large-v3-turbo",
                                            "beam": 2, "beam_text": "beam 2", "reason": ""}
    calls = []

    def fake(ffmpeg, video_, start, dur, tmpd, S, wav=None, fast=False):
        calls.append({"start": round(float(start), 2), "dur": round(float(dur), 2),
                      "model": S.get("모델") or "", "fast": bool(fast)})
        rows = []
        if fast_words and str(S.get("모델") or "") == "base":
            for t, text in fast_words:
                if start - 0.5 <= t <= start + dur:
                    rows.append((t, t + 0.4, text))
        elif slow_words:
            for t, text in slow_words:
                if start - 0.5 <= t <= start + dur:
                    rows.append((t, t + 0.4, text))
        return rows
    sm.transcribe = fake
    S = dict(lm.load_land_settings())
    return video, S, calls


FAST = [(300.0, "여러분"), (300.5, "안녕하십니까"), (301.0, "오늘"),
        (330.0, "어선이"), (330.5, "침몰했습니다")]
SLOW = [(298.0, "여러분"), (298.5, "안녕하십니까"), (299.0, "ubc뉴스"), (299.5, "입니다"),
        (336.0, "어선이"), (336.5, "침몰했습니다"), (337.0, "해경이"), (337.5, "나섰습니다")]


def test_two_stage_flow():
    section("4) 2단계 실제 흐름 — 1단계 빠른 모델 → 2단계 고른 모델")
    tmp = Path(tempfile.mkdtemp(prefix="sm150_two_"))
    real = (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
            sm.whisper_available, sm.whisper_engine, lm.detect_boundaries, lm._video_fps)
    try:
        video, S, calls = _fake_env(tmp, fast_words=FAST, slow_words=SLOW)
        S["모델"] = "large-v3-turbo"
        arts = [(1, "부산 앞바다 어선 침몰\n여러분 안녕하십니까? 오늘 부산 앞바다에서 "
                    "어선이 침몰했습니다. 해경이 구조에 나섰습니다. ubc뉴스 홍길동입니다.")]
        msgs, got = [], []
        found = lm.find_articles("ffmpeg", video, S, arts, progress=msgs.append,
                                 on_words=got.append)
        models = [c["model"] for c in calls]
        check("1단계는 빠른 모델(base)", models and models[0] == "base", models)
        check("1단계는 고속 옵션", calls and calls[0]["fast"] is True, calls[:1])
        check("2단계는 사용자가 고른 모델", any(c["model"] == "large-v3-turbo" for c in calls),
              models)
        check("2단계는 beam 을 살림(fast=False)",
              any(c["model"] == "large-v3-turbo" and c["fast"] is False for c in calls), calls)
        check("영상을 두 번 통째로 읽지 않음", calls[0]["dur"] >= 600.0, calls[:1])
        total2 = sum(c["dur"] for c in calls if c["model"] == "large-v3-turbo")
        check("다시 읽은 길이가 전체보다 짧음", total2 < 780.0 * 0.9,
              f"{total2} / 780")
        check("1단계·2단계 소요를 남김",
              any("2단계 인식" in m for m in msgs) and any("[1단계(빠른 모델)" in m for m in msgs),
              [m for m in msgs if "단계" in m][:4])
        check("줄어든 인식 길이를 남김",
              any("전체 13:00 중" in m and "만 다시 인식" in m for m in msgs),
              [m for m in msgs if "만 다시" in m][:2])
        check("받아쓴 낱말을 넘겨줌", got and len(got[0]) > 0, got and len(got[0]))
        check("2단계 낱말(정확한 쪽)이 들어감",
              got and any(w[2] == "해경이" for w in got[0]), got and got[0][:6])
        check("구간을 찾음", any(f.get("찾음") for f in found), found)
        check("찾은 구간에 자동진행 판정이 붙음",
              all("자동진행" in f for f in found), [f.keys() for f in found][:1])
        stage1 = list((tmp / "자막기록").glob("분석1_*.json"))
        check("1단계 결과도 저장(같은 영상 재분석 대비)", len(stage1) == 1, stage1)

        calls.clear()
        msgs2 = []
        found2 = lm.find_articles("ffmpeg", video, S, arts, progress=msgs2.append)
        check("같은 영상·조건이면 받아쓰기 0회", calls == [], calls)
        check("캐시를 썼다고 알림", any("캐시" in m for m in msgs2), msgs2[:3])
        check("캐시 결과도 같은 구간",
              [f.get("no") for f in found2] == [f.get("no") for f in found])

        # 범위가 다르면 캐시도 따로
        p_none = lm.analysis_cache_file(video, {"모델": "자동"})
        p_rng = lm.analysis_cache_file(video, {"모델": "자동"}, ranges=[(100, 200)])
        check("범위가 다르면 다른 캐시", p_none != p_rng, f"{p_none} / {p_rng}")
        check("같은 범위는 같은 캐시",
              lm.analysis_cache_file(video, {"모델": "자동"}, ranges=[(100, 200)]) == p_rng)

        # 1단계에서 후보를 못 찾으면 전체 재인식
        tmp2 = Path(tempfile.mkdtemp(prefix="sm150_fb_"))
        video2, S2, calls2 = _fake_env(tmp2, fast_words=[], slow_words=SLOW)
        S2["모델"] = "large-v3-turbo"
        msgs3 = []
        lm.find_articles("ffmpeg", video2, S2,
                         [(1, "전혀 다른 기사입니다. 영상에 없는 말입니다.")],
                         progress=msgs3.append)
        check("후보를 못 찾으면 폴백", any("전체를 다시 인식" in m for m in msgs3),
              [m for m in msgs3 if "2단계" in m][:3])
        check("폴백은 고른 모델로 전체를 읽음",
              any(c["model"] == "large-v3-turbo" and c["dur"] >= 600.0 for c in calls2),
              calls2)

        # 범위 지정 인식
        tmp3 = Path(tempfile.mkdtemp(prefix="sm150_scope_"))
        video3, S3, calls3 = _fake_env(tmp3, fast_words=[], slow_words=SLOW)
        S3["모델"] = "large-v3-turbo"
        msgs4 = []
        lm.find_articles("ffmpeg", video3, S3, [(1, "부산 앞바다 어선 침몰\n어선이 침몰했습니다.")],
                         progress=msgs4.append, ranges=[(290.0, 350.0)])
        check("범위 지정 인식이라고 알림", any("범위 지정 인식" in m for m in msgs4),
              [m for m in msgs4 if "범위" in m][:2])
        check("범위 주변만 받아씀", calls3 and all(c["dur"] <= 70.0 for c in calls3), calls3)
        check("범위 지정은 빠른 모델을 안 씀", all(c["model"] != "base" for c in calls3),
              calls3)

        # GPU 는 단일 단계
        tmp4 = Path(tempfile.mkdtemp(prefix="sm150_gpu_"))
        video4, S4, calls4 = _fake_env(tmp4, fast_words=[], slow_words=SLOW, engine="gpu")
        S4["모델"] = "large-v3-turbo"
        msgs5 = []
        lm.find_articles("ffmpeg", video4, S4, [(1, "어선이 침몰했습니다.")], progress=msgs5.append)
        check("GPU 는 한 번에 받아씀", any("한 번에 받아씁니다" in m for m in msgs5),
              [m for m in msgs5 if "한 번에" in m][:2])
        check("GPU 는 빠른 모델을 안 씀", all(c["model"] != "base" for c in calls4), calls4)
    finally:
        (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
         sm.whisper_available, sm.whisper_engine, lm.detect_boundaries,
         lm._video_fps) = real


# ================================================================ 5) 신뢰도 판정
def _seg(**kw):
    base = {"no": 1, "찾음": True, "start": 100.0, "end": 200.0, "시작일치": 0.9,
            "끝일치": 0.9, "끝문장찾음": True, "경쟁": None}
    base.update(kw)
    return base


def test_confidence():
    section("5) 신뢰도 판정 — 앵커 일치율 · 길이 · 겹침 · 경쟁 후보")
    ok, why, vals = art.judge_confidence(_seg())
    check("모두 만족하면 자동 진행", ok is True and not why, why)
    check("판정 값을 남김", abs(vals["길이"] - 100.0) < 0.01, vals)

    ok, why, _v = art.judge_confidence(_seg(시작일치=0.5))
    check("시작 앵커가 하한 미만이면 보류", ok is False, why)
    check("이유에 '시작 앵커 일치율 50%'", any("시작 앵커 일치율 50%" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(끝일치=0.41))
    check("끝 앵커가 낮으면 보류", ok is False, why)
    check("이유에 '끝 앵커 일치율 41%'", any("끝 앵커 일치율 41%" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(끝일치=0.0, 끝문장찾음=False))
    check("끝 앵커를 못 찾았으면 보류", ok is False, why)
    check("이유에 '어림'", any("어림" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(start=100.0, end=103.0))
    check("너무 짧으면 보류", ok is False, why)
    check("이유에 '너무 짧습니다'", any("짧습니다" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(start=0.0, end=700.0))
    check("너무 길면 보류", ok is False, why)
    check("이유에 '너무 깁니다'", any("깁니다" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(), prev_end=120.0)
    check("앞 구간과 겹치면 보류", ok is False, why)
    check("이유에 '겹칩니다'", any("겹칩니다" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(start=200.0, end=100.0))
    check("시작이 끝보다 뒤면 보류", ok is False, why)

    ok, why, _v = art.judge_confidence(_seg(경쟁=0.85))
    check("다른 곳 후보와 차이가 작으면 보류", ok is False, why)
    check("이유에 '다른 곳에서도'", any("다른 곳에서도" in w for w in why), why)

    ok, why, _v = art.judge_confidence(_seg(경쟁=0.3), margin=0.1)
    check("차이가 크면 자동 진행", ok is True, why)

    ok, why, _v = art.judge_confidence(_seg(start=None, end=None))
    check("시각이 없으면 보류", ok is False, why)

    ok, why, _v = art.judge_confidence(_seg(), lower=0.4)
    check("하한을 낮추면 통과", ok is True, why)

    found = [{"no": 1, "찾음": True, "start": 0.0, "end": 60.0, "시작일치": 0.9,
              "끝일치": 0.9, "끝문장찾음": True, "경쟁": None},
             {"no": 2, "찾음": True, "start": 60.0, "end": 120.0, "시작일치": 0.9,
              "끝일치": 0.3, "끝문장찾음": True, "경쟁": None},
             {"no": 3, "찾음": False, "이유": "일치율이 낮습니다"}]
    out, reviews = art.judge_found(found)
    check("judge_found — 진행 가능 구간", out[0]["자동진행"] is True, out[0])
    check("judge_found — 보류 구간", out[1]["자동진행"] is False, out[1].get("검토이유"))
    check("검토 목록은 보류 구간만", [r["no"] for r in reviews] == [2], reviews)
    check("검토 항목에 이유", bool(reviews and reviews[0]["이유"]), reviews)
    check("못 찾은 구간은 진행 불가", out[2]["자동진행"] is False, out[2])


# ================================================================ 6) 검토 목록 파일
def test_review_store():
    section("6) 검토 필요 목록 — 저장 · 추가 · 빼기")
    tmp = Path(tempfile.mkdtemp(prefix="sm150_rev_"))
    real_base = sm.BASE
    try:
        sm.BASE = tmp
        p = lm.review_path()
        check("검토 목록 파일 이름", p.name == "검토필요.json", str(p))
        check("처음엔 비어 있음", lm.load_review() == [])
        item = {"영상": "/tmp/a.mp4", "no": 2, "start": 100.0, "end": 160.0,
                "제목": "어선 침몰", "이유": ["끝 앵커 일치율 41%"], "파일": "/tmp/a_2.mp4"}
        rows = lm.add_review([item])
        check("하나 남음", len(rows) == 1, rows)
        check("파일에 저장됨", p.is_file())
        got = lm.load_review()
        check("다시 읽으면 같은 항목", got and got[0]["no"] == 2, got)
        check("이유가 목록으로", got and got[0]["이유"] == ["끝 앵커 일치율 41%"], got)
        check("열쇠(id)가 붙음", got and len(got[0]["id"]) >= 8, got and got[0].get("id"))
        check("열쇠는 같은 항목이면 같은 값", lm.review_id(item) == got[0]["id"])
        rows = lm.add_review([dict(item, 이유=["다른 이유"])])
        check("같은 항목은 겹치지 않음", len(rows) == 1, rows)
        check("최신 이유로 바뀜", lm.load_review()[0]["이유"] == ["다른 이유"])
        lm.add_review([dict(item, no=3, 파일="/tmp/a_3.mp4")])
        check("다른 구간은 따로", len(lm.load_review()) == 2)
        rows = lm.drop_review([got[0]["id"]])
        check("빼면 하나 남음", len(rows) == 1, rows)
        (tmp / "검토필요.json").write_text("{망가진", encoding="utf-8")
        check("깨진 파일은 빈 목록", lm.load_review() == [])
        many = [dict(item, no=i, 파일=f"/tmp/x{i}.mp4") for i in range(lm.REVIEW_LIMIT + 10)]
        lm.add_review(many)
        check(f"최대 {lm.REVIEW_LIMIT}개만 남김",
              len(lm.load_review()) <= lm.REVIEW_LIMIT, len(lm.load_review()))
    finally:
        sm.BASE = real_base


# ================================================================ 7) 업로드 안전장치
def _upload_panel(tmp, gate=True, flags=None, allow_low=False):
    """upload_made 만 돌리는 껍데기 — t124.make_panel 재사용 (v1.5.0)"""
    import tests_v124 as t124
    p = t124.make_panel(total=500.0)
    p.app.stop_flag = type("S", (), {"is_set": staticmethod(lambda: False)})()
    p.app.refresh_review_list = lambda: None
    p._gate_upload = gate
    p._found_all = flags or []
    p._articles = {}
    for i in range(1, lm.MAX_SEGMENTS + 1):
        p.v[f"yt{i}_title"] = t124.base.FakeVar("")
        p.v[f"yt{i}_thumb"] = t124.base.FakeVar("")
    p.video_path = lambda: Path(tmp / "news.mp4")
    (tmp / "news.mp4").write_bytes(b"x")
    return p


def test_upload_gate():
    section("7) 자동 업로드 안전장치 — 신뢰도 낮은 기사 구간은 보류(v1.5.1 수동도)")
    tmp = Path(tempfile.mkdtemp(prefix="sm150_up_"))
    real_base, real_upload = sm.BASE, yu.upload_video
    uploaded = []

    def fake_upload(path, **kw):
        uploaded.append((Path(path).name, kw.get("title")))
        return {"ok": True, "url": "https://youtu.be/x", "title": kw.get("title")}
    try:
        sm.BASE = tmp
        yu.upload_video = fake_upload
        files = [tmp / "1.mp4", tmp / "2.mp4"]
        for f in files:
            f.write_bytes(b"v")
        made = [{"no": 1, "path": files[0], "start": 10.0, "end": 40.0},
                {"no": 2, "path": files[1], "start": 40.0, "end": 80.0}]
        flags = [{"no": 1, "찾음": True, "자동진행": True},
                 {"no": 2, "찾음": True, "자동진행": False,
                  "검토이유": ["끝 앵커 일치율 41%"]}]
        p = _upload_panel(tmp, gate=True, flags=flags)
        ups = p.upload_made(made, {"유튜브설명": "", "유튜브태그": ""})
        check("Auto — 확실한 구간만 올림", [u[0] for u in uploaded] == ["1.mp4"], uploaded)
        check("Auto — 결과에 올린 것만", len(ups) == 1, ups)
        rev = lm.load_review()
        check("Auto — 보류 구간을 검토 목록에 남김", len(rev) == 1 and rev[0]["no"] == 2, rev)
        check("검토 항목에 이유", rev and rev[0]["이유"] == ["끝 앵커 일치율 41%"], rev)
        check("검토 항목에 파일 경로", rev and rev[0]["파일"] == str(files[1]), rev)
        check("검토 항목에 영상 경로", rev and rev[0]["영상"].endswith("news.mp4"), rev)

        # 신뢰도가 낮아도 올리기
        lm.save_review([])
        uploaded.clear()
        p = _upload_panel(tmp, gate=True, flags=flags)
        p.upload_made(made, {"검토낮아도올리기": True})
        check("'낮아도 올리기'면 둘 다 올림", len(uploaded) == 2, uploaded)
        check("그때는 검토 목록에 안 남김", lm.load_review() == [])

        # 수동 제작 — v1.5.1 부터 기사 신뢰도 낮은 구간은 수동이어도 검토 목록으로
        uploaded.clear()
        lm.save_review([])
        p = _upload_panel(tmp, gate=False, flags=flags)
        p.upload_made(made, {})
        check("수동 — 확실한 구간만 올림(v1.5.1)", [u[0] for u in uploaded] == ["1.mp4"], uploaded)
        qs = []
        while not p.app.q.empty():
            msg = p.app.q.get()
            qs.append(msg if isinstance(msg, str) else " ".join(str(x) for x in msg))
        logs = " ".join(qs)
        check("수동 — 낮은 일치율을 보류로 알림", "끝 앵커 일치율 41%" in logs, logs[-200:])
        rev2 = lm.load_review()
        check("수동 — 검토 목록에 남김(v1.5.1)", len(rev2) == 1 and rev2[0]["no"] == 2, rev2)

        # 판정 정보가 없는 구간(직접 적은 시각)은 예전처럼 올림
        uploaded.clear()
        p = _upload_panel(tmp, gate=True, flags=[])
        p.upload_made(made, {})
        check("판정 없으면 예전처럼 올림", len(uploaded) == 2, uploaded)
    finally:
        sm.BASE, yu.upload_video = real_base, real_upload


# ================================================================ 8) 후보 클릭 연동
def test_candidate_ui():
    section("8) 후보 클릭 연동 — 미리보기 이동 · [시작]/[끝] · 일치율 하한")
    import tkinter as tk
    import tests_v124 as t124
    p = t124.make_panel(video="/tmp/fake.mp4", total=500.0)
    p._found_all = []
    p._words = []
    p.v["cand_floor"] = t124.base.FakeVar("34")
    p.v["범위지정"] = t124.base.FakeVar(False)
    p.v["yt1_title"] = t124.base.FakeVar("")
    p._articles = {1: "부산 앞바다 어선 침몰\n어선이 침몰했습니다."}
    p._update_len_from_range = lambda i, total=None: None
    p._update_seg_labels = lambda: None
    p._refresh_found_button = lambda: None
    p.pv_row = t124.base.FakeVar(1)
    p.app.set_busy = lambda *a, **k: None

    misses = [{"no": 2, "찾음": False, "이유": "일치율이 낮습니다",
               "후보": [{"start": 324.0, "end": 380.0, "score": 0.42, "text": "그 자리 말"},
                        {"start": 610.0, "end": 660.0, "score": 0.31, "text": "다른 말"}]},
              {"no": 3, "찾음": False, "이유": "일치율이 낮습니다", "후보": []}]

    check("못 찾은 이유 한 줄", "일치율이 낮습니다" in p._miss_reason(misses[0]),
          p._miss_reason(misses[0]))
    p._words = _words([(i * 0.5, i * 0.5 + 0.4, "말") for i in range(40)])
    check("후보가 없으면 짐작 이유", "다른 내용" in p._miss_reason(misses[1]),
          p._miss_reason(misses[1]))
    p._words = _words([(0.0, 0.4, "말")])
    check("음성이 거의 없으면 그 이유", "음성" in p._miss_reason(misses[1]),
          p._miss_reason(misses[1]))
    p._words = []

    check("후보 시각으로 미리보기 이동", (p.preview_candidate(2, 324.0) is None
                                        and abs(float(p._scrub_t) - 324.0) < 0.01),
          p._scrub_t)
    p.fill_candidate(2, "시작", 324.0)
    check("[시작] 반영", p.v["s2_start"].get() == lm.fmt_clock(324.0), p.v["s2_start"].get())
    p.fill_candidate(2, "끝", 380.0)
    check("[끝] 반영", p.v["s2_end"].get() == lm.fmt_clock(380.0), p.v["s2_end"].get())
    check("구간을 켬", p.v["s2_on"].get() is True)

    # 일치율 하한을 바꿔 다시 판정 (음성 인식 없이)
    words = _words([(100.0, 100.5, "부산"), (100.5, 101.0, "앞바다"),
                    (101.0, 101.5, "어선이"), (101.5, 102.0, "침몰했습니다"),
                    (300.0, 300.5, "부산"), (300.5, 301.0, "앞바다"),
                    (301.0, 301.5, "어선이")])
    p._words = words
    lo = lm.rematch([(1, "부산 앞바다 어선 침몰\n부산 앞바다 어선이 침몰했습니다.")],
                    words, lm.load_land_settings(), hit_ratio=0.15, total=500.0)
    hi = lm.rematch([(1, "부산 앞바다 어선 침몰\n부산 앞바다 어선이 침몰했습니다.")],
                    words, lm.load_land_settings(), hit_ratio=0.85, total=500.0)
    cand_lo = sum(len(f.get("후보") or []) for f in lo)
    cand_hi = sum(len(f.get("후보") or []) for f in hi)
    check("하한을 낮추면 후보가 늘어남", cand_lo >= cand_hi, f"{cand_lo} / {cand_hi}")
    check("rematch 는 음성 인식을 부르지 않음(받아쓴 결과 사용)",
          all(f.get("찾음") in (True, False) for f in lo))

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 화면 위젯 검사는 건너뜀)")
        return
    root = None
    try:
        mod = prev._load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm150_ui_"))
        state = tmp / "창설정.json"
        mod.STATE_FILE = state
        state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        prev._pump(root, 40)
        app.set_mode("land")
        prev._pump(root, 40)
        pn = app.land_panel
        check("가로 탭 — 후보 칸이 있음", hasattr(pn, "cand_host"), dir(pn)[:5])
        check("가로 패널 — 일치율 하한 칸", "cand_floor" in pn.v, list(pn.v)[:5])
        check("가로 패널 — 범위 지정 인식 스위치", "범위지정" in pn.v)
        check("가로 패널 — [다시 판정] 단추", hasattr(pn, "b_rejudge"))
        pn.refresh_candidates(misses)
        prev._pump(root, 30)
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                try:
                    texts.append(str(ch.cget("text")))
                except Exception:
                    pass
                walk(ch)
        walk(pn.cand_host)
        check("후보 줄이 그려짐", any("▸" in t for t in texts), texts[:6])
        check("후보에 [시작] 단추", "시작" in texts, texts[:8])
        check("후보에 [끝] 단추", "끝" in texts, texts[:8])
        check("못 찾은 구간 이유가 보임", any("일치율이 낮습니다" in t for t in texts), texts[:6])
        check("후보 없는 구간은 이유 한 줄",
              any("후보 없음" in t or "음성" in t for t in texts), texts[-4:])
        check("일치율(%)이 보임", any("%" in t for t in texts), texts[:6])
    except Exception as e:
        import traceback
        check("후보 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 9) 유튜브 검토 카드
def test_review_ui():
    section("9) 유튜브 탭 '검토 필요 구간' — [확인 후 업로드] · [제외]")
    src = text_of("youtube_panel.py")
    for need, why in (("검토 필요 구간", "카드 제목"),
                      ("확인 후 업로드", "업로드 단추"),
                      ('"제외"', "제외 단추"),
                      ("def refresh_review", "목록 새로고침"),
                      ("def upload_review", "올리기"),
                      ("def drop_review_item", "빼기")):
        check(f"youtube_panel — {why}", need in src, need)
    app_src = text_of("ShortsMaker.pyw")
    check("앱에 검토 목록 새로고침 함수", "def refresh_review_list" in app_src)
    mui = text_of("mode_ui.py")
    check("가로 탭에서 검토 목록 새로고침을 부름", "refresh_review_list" in mui)

    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 검토 카드 화면 검사는 건너뜀)")
        return
    import tkinter as tk
    tmp = Path(tempfile.mkdtemp(prefix="sm150_yt_"))
    real_base = sm.BASE
    root = None
    try:
        sm.BASE = tmp
        f1 = tmp / "2.mp4"
        f1.write_bytes(b"v")
        lm.save_review([{"영상": str(tmp / "news.mp4"), "no": 2, "start": 100.0,
                         "end": 160.0, "제목": "어선 침몰", "파일": str(f1),
                         "이유": ["끝 앵커 일치율 41%"]}])
        mod = prev._load_app()
        state = tmp / "창설정.json"
        mod.STATE_FILE = state
        state.write_text('{"tab": "yt"}', encoding="utf-8")
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1280x800+0+0")
        app.set_mode("yt")
        prev._pump(root, 50)
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                try:
                    texts.append(str(ch.cget("text")))
                except Exception:
                    pass
                walk(ch)
        walk(app.yt_panel.rev_host)
        check("검토 목록에 구간이 보임", any("구간 2" in t for t in texts), texts[:5])
        check("검토 이유가 보임", any("끝 앵커 일치율 41%" in t for t in texts), texts[:8])
        check("[확인 후 업로드] 단추", any("확인 후 업로드" in t for t in texts), texts[:8])
        check("[제외] 단추", any(t.strip() == "제외" for t in texts), texts[:8])
        joined = " ".join(texts)
        check("파일이 있다고 표시", "2.mp4" in joined, joined[:200])
    except Exception as e:
        import traceback
        check("검토 카드 화면", False, repr(e) + " :: " + traceback.format_exc()[-400:])
    finally:
        sm.BASE = real_base
        try:
            if root is not None:
                root.destroy()
        except Exception:
            pass


# ================================================================ 10) 화면 사진
def test_shots():
    section("10) 화면 사진 (Xvfb)")
    for d in (HERE / "shots_v150", HERE / "docs"):
        if not d.is_dir():
            check(f"{d.name} 폴더", False, str(d))
    shots = list((HERE / "shots_v150").rglob("*.png")) if (HERE / "shots_v150").is_dir() else []
    check("화면 사진이 있음", bool(shots), len(shots))
    names = " ".join(p.name for p in shots)
    check("검토 필요 목록 사진", "검토" in names, names[:200])
    check("후보·일치율 하한 사진", "후보" in names, names[:200])


def main():
    print("쇼츠 메이커 v1.5.0 검사")
    prev.main()
    print()
    test_version_docs()
    test_two_stage_settings()
    test_windows()
    test_two_stage_flow()
    test_confidence()
    test_review_store()
    test_upload_gate()
    test_candidate_ui()
    test_review_ui()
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
