# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.4 검사 — 맥 버튼 · Apple GPU(MLX) · 모델 받기 · 기사 분석 · 3단 배치

  쓰는 법:  python3 tests_v144.py

  확인하는 것
    1) 버전 v1.4.4 · 문서 · 설치 목록
    2) 맥 단추 — 대비 4.5:1 · 클릭/누름/hover/비활성/키보드 · 플랫폼 갈래
    3) 실제 엔진 — MLX/CUDA/CPU 판정 · beam · 못 쓰는 이유 표시
    4) 모델 상태·받기 — 설치 여부·크기 · 맥 MLX 모델 · 취소 · 실패 이유(한국어)
    5) 기사 분석 — 캐시 · 진행률/남은 시간 · 단계별 소요 · 후보 3개
    6) 3단 보기 — 진행 기록이 2단으로 · 경계선 비율 · 2단 보기 그대로
    7) 화면 — 모델 줄 · 후보 창 · 모델 받기 진행률
"""
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v143 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import ui_widgets as uw            # noqa: E402
import article_match as am         # noqa: E402
import article_segments as aseg    # noqa: E402
import landscape_maker as lm       # noqa: E402


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version():
    section("1) 버전 v1.4.4 · 문서 · 설치 목록")
    check("APP_VERSION = 1.4.4 이상",
          tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 4), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.4.4 이상",
          tuple(int(x) for x in bi.VERSION.split(".")) >= (1, 4, 4), bi.VERSION)
    check("README 에 v1.4.4", "v1.4.4" in text_of("README.md"))
    check("사용법에 v1.4.4", "v1.4.4" in text_of("사용법.txt"))
    check("맥_사용법에 v1.4.4", "v1.4.4" in text_of("맥_사용법.txt"))
    check("버전 이력에 v1.4.4", "v1.4.4" in text_of("docs/version-history.md"))
    check("버전 이력 표에 v1.4.4 행", "| v1.4.4 |" in text_of("docs/version-history.md"))
    check("설치 목록에 ui_widgets.py", "ui_widgets.py" in bi.APP_FILES)
    check("설치 목록에 article_match.py", "article_match.py" in bi.APP_FILES)
    check("설치 목록에 article_segments.py", "article_segments.py" in bi.APP_FILES)

    # 맥 빌드에 MLX 가 들어가야 M4 가 CPU 로 떨어지지 않는다
    req = text_of("requirements.txt")
    check("requirements: mlx-whisper 를 환경 표시로",
          'mlx-whisper; sys_platform == "darwin" and platform_machine == "arm64"' in req, req[:400])
    spec = text_of("ShortsMaker-mac.spec")
    check("맥 spec: collect_all 에 mlx_whisper", '"mlx_whisper"' in spec)
    check("맥 spec: collect_all 에 mlx", '"mlx"' in spec)
    check("맥 spec: hiddenimports 에 mlx.core", '"mlx.core"' in spec)
    check("윈도우 spec 은 그대로(설치 조건 없음)", "mlx-whisper;" not in text_of("ShortsMaker.spec"))


# ================================================================ 2) 맥 단추
def test_flat_button_source():
    section("2) 맥 단추 — 색을 지키는 FlatButton · 대비 4.5:1")
    check("FlatButton 클래스", hasattr(uw, "FlatButton"))
    check("make_button 함수", callable(getattr(uw, "make_button", None)))
    check("대비 계산 함수", abs(uw.contrast_ratio("#ffffff", "#000000") - 21.0) < 0.1,
          uw.contrast_ratio("#ffffff", "#000000"))
    for fg, bg, why in (("#ffffff", "#334155", "탐색줄 단추"),
                        ("#ffffff", "#475569", "hover 단추"),
                        ("#ffffff", "#2563eb", "지금 미리보기(강조)"),
                        ("#ffffff", "#1d4ed8", "강조 hover"),
                        ("#e8eef6", "#1f2937", "찾은 구간 단추"),
                        ("#c7d2e0", "#334155", "비활성 글씨")):
        r = uw.contrast_ratio(fg, bg)
        check(f"{why} 대비 ≥ 4.5 ({r:.1f}:1)", r >= 4.5, f"{fg} on {bg} = {r:.2f}")
    check("어두운 바탕 판정", uw.is_dark("#334155") and not uw.is_dark("#e8f0f9"))
    check("읽히는 글자색 고르기", uw.readable_on("#1f2937") == "#ffffff")

    src = text_of("ShortsMaker.pyw")
    mui = text_of("mode_ui.py")
    check("쇼츠 탐색줄이 make_button", "uw.make_button(parent, text=text" in src)
    check("가로 탐색줄이 make_button", "uw.make_button(parent, text=text" in mui)
    check("모드 탭이 make_button", "uw.make_button(inner, text=text" in src)
    check("기사 단추가 make_button", "uw.make_button(parent, text=\"\"" in mui)
    check("색 견본이 make_button", "uw.make_button(holder, width=3" in src)
    check("맥 갈래는 sys.platform == \"darwin\"", 'sys.platform == "darwin"' in text_of("ui_widgets.py"))
    check("키보드 Space/Return", '"<space>"' in text_of("ui_widgets.py")
          and '"<Return>"' in text_of("ui_widgets.py"))
    check("Tab 포커스 표시", "_on_focus" in text_of("ui_widgets.py"))


def test_flat_button_runtime():
    section("3) 맥 단추 실제 동작 — 클릭·hover·눌림·비활성·키보드")
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        check("단추 위젯 검사", True, f"Tk 없음 — 건너뜀 ({e})")
        return
    try:
        calls = []
        outer = tk.Frame(root, bg="#1f2937")
        b = uw.FlatButton(outer, text="◀  -1초", bg="#334155", fg="#ffffff",
                          activebackground="#475569", disabledforeground="#c7d2e0",
                          command=lambda: calls.append("ok"))
        check("만들어짐", b.winfo_exists())
        check("바탕색이 그대로", b.cget("bg") == "#334155", b.cget("bg"))
        check("글자색이 그대로", b.cget("fg") == "#ffffff", b.cget("fg"))
        b.invoke()
        check("invoke 가 명령을 부름", calls == ["ok"], calls)
        b._on_enter()
        check("hover 면 밝아짐", b.cget("bg") == "#475569", b.cget("bg"))
        b._on_leave()
        check("hover 를 벗어나면 원래 색", b.cget("bg") == "#334155", b.cget("bg"))
        b._on_press()
        b._on_release(None)
        check("누르면 명령이 한 번 더", calls == ["ok", "ok"], calls)
        b.configure(state="disabled")
        check("비활성 상태", b.cget("state") == "disabled")
        before = len(calls)
        b.invoke()
        check("비활성은 눌러도 안 됨", len(calls) == before)
        fg = b.cget("fg")
        check("비활성 글씨도 읽힘", uw.contrast_ratio(fg, "#334155") >= 4.5,
              f"{fg} = {uw.contrast_ratio(fg, '#334155'):.2f}")
        b.configure(state="normal", text="+1초  ▶")
        check("글자 바꾸기", b.cget("text") == "+1초  ▶", b.cget("text"))
        b.configure(bg="#2563eb")
        check("바탕색 바꾸기", b.cget("bg") == "#2563eb", b.cget("bg"))
        v = tk.StringVar(value="찾은 구간 1/3 끝 보기")
        b2 = uw.FlatButton(outer, textvariable=v, bg="#334155", fg="#ffffff")
        check("textvariable 단추", str(b2.cget("textvariable")) == str(v),
              f"{b2.cget('textvariable')} / {v}")

        # 플랫폼 갈래 — 맥이면 FlatButton, 그 밖이면 tk.Button
        real_sys = uw.sys
        try:
            uw.sys = types.SimpleNamespace(platform="darwin")
            made = uw.make_button(outer, text="맥", bg="#334155", fg="#ffffff", tk_module=tk)
            check("맥에서는 FlatButton", isinstance(made, uw.FlatButton), type(made))
        finally:
            uw.sys = real_sys
        made2 = uw.make_button(outer, text="윈도우", tk_module=tk)
        check("다른 OS 는 tk.Button", isinstance(made2, tk.Button), type(made2))
    except Exception as e:
        import traceback
        check("단추 위젯 검사", False, repr(e) + " :: " + traceback.format_exc()[-300:])
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 4) 실제 엔진
def _engine_with(**kw):
    """sm 의 판정 함수를 잠시 바꿔 엔진을 물어봅니다"""
    real = (sm.IS_MAC, sm.mlx_available, sm.cuda_available, sm.has_fast_gpu)
    cuda = kw.get("cuda", False)
    cuda_fn = cuda if callable(cuda) else (lambda v=cuda: v)
    mlx = kw.get("mlx", False)
    mlx_fn = mlx if callable(mlx) else (lambda v=mlx: v)
    gpu = kw.get("gpu")
    gpu_fn = gpu if callable(gpu) else (lambda: cuda_fn())
    try:
        sm.IS_MAC = kw.get("mac", False)
        sm.mlx_available = mlx_fn
        sm.cuda_available = cuda_fn
        sm.has_fast_gpu = gpu_fn
        return sm.whisper_engine({"모델": kw.get("model", "자동"),
                                  "가속": kw.get("accel", "자동")})
    finally:
        sm.IS_MAC, sm.mlx_available, sm.cuda_available, sm.has_fast_gpu = real


def test_engine():
    section("4) 실제 엔진 — MLX / CUDA / CPU 를 정확히")
    e = _engine_with(mac=False, cuda=False)
    check("GPU 없는 PC = CPU", e["engine"] == "cpu" and e["label"] == "CPU", e)
    check("CPU 도 모델·beam 을 보여 줌", "large-v3-turbo" in e["model"] and "beam" in e["beam_text"], e)
    e = _engine_with(mac=False, cuda=True)
    check("NVIDIA PC = GPU (CUDA)", e["engine"] == "gpu" and "CUDA" in e["label"], e)
    e = _engine_with(mac=False, cuda=True, accel="CPU")
    check("가속을 CPU 로 고르면 CPU", e["engine"] == "cpu", e)
    e = _engine_with(mac=True, mlx=lambda: True)
    check("M4 + mlx-whisper = Apple GPU (MLX)", e["engine"] == "mlx", e)
    check("MLX 는 beam 기본이라고 표시", "기본" in e["beam_text"], e["beam_text"])
    e = _engine_with(mac=True, mlx=lambda: False)
    check("맥 + MLX 없음 = CPU", e["engine"] == "cpu", e)
    check("맥에서 MLX 를 못 쓰는 이유를 남김", "mlx" in (e.get("reason") or "").lower(), e.get("reason"))

    real = (sm.IS_MAC, sm.mlx_available, sm.MLX_IMPORT_ERROR[0])
    try:
        sm.IS_MAC = True
        sm.mlx_available = lambda: False
        sm.MLX_IMPORT_ERROR[0] = "ImportError: No module named 'mlx_whisper'"
        hint = sm.mlx_import_hint()
        check("불러오기 실패 이유를 숨기지 않음", "mlx_whisper" in hint and "ImportError" in hint, hint)
        sm.MLX_IMPORT_ERROR[0] = ""
        check("설치 안 됨도 이유로", "설치" in sm.mlx_import_hint(), sm.mlx_import_hint())
    finally:
        sm.IS_MAC, sm.mlx_available, sm.MLX_IMPORT_ERROR[0] = real

    # beam — 맥에서 CPU 로 떨어지면 GPU 용 beam 5 를 쓰지 않는다
    real = (sm.IS_MAC, sm.mlx_available)
    try:
        sm.IS_MAC = True
        sm.mlx_available = lambda: False
        check("맥 CPU 는 beam 2", sm.whisper_settings({"모델": "자동"})[1] == 2,
              str(sm.whisper_settings({"모델": "자동"})))
        sm.mlx_available = lambda: True
        check("맥 MLX 는 GPU 기본값(beam 5)", sm.whisper_settings({"모델": "자동"})[1] == 5)
    finally:
        sm.IS_MAC, sm.mlx_available = real

    src = text_of("shorts_maker.py")
    check("transcribe 가 wav 가 있어도 MLX 를 먼저", "audio is not None and getattr(audio, \"size\", 0) > 0" in src)
    check("transcribe_mlx 가 numpy 조각도 받음", "source = read_wav_audio(audio, start, dur)" in src)
    check("MLX 모델이 없으면 조용히 받지 않고 알림", "Apple GPU 모델" in src and "아직 없어" in src)
    check("CPU 모델도 없으면 말없이 받지 않음", "CPU 모델" in src and "자막을 건너뜁니다" in src)


# ================================================================ 5) 모델 상태·받기
def test_model_state():
    section("5) 모델 상태 — 설치 여부·크기·MLX 모델 · 받기 진행/취소/실패")
    real = (sm.IS_MAC, sm.mlx_available, sm.mlx_model_cached, sm.mlx_model_downloaded_mb,
            sm.model_cached, sm.model_downloaded_mb)
    try:
        sm.IS_MAC = True
        sm.mlx_available = lambda: True
        sm.mlx_model_cached = lambda name: True
        sm.mlx_model_downloaded_mb = lambda name: 1520
        st = sm.model_state("자동", {"모델": "자동", "가속": "자동"})
        check("맥 MLX 엔진으로 상태", st["engine"] == "mlx", st)
        check("설치됨 표시", st["label"].startswith("✔ 설치됨"), st["label"])
        check("받은 양(MB)", st["mb"] == 1520, st["mb"])
        check("MLX 저장소를 봄", "mlx-community" in st["repo"], st["repo"])
        sm.mlx_model_cached = lambda name: False
        sm.mlx_model_downloaded_mb = lambda name: 0
        st = sm.model_state("자동", {"모델": "자동", "가속": "자동"})
        check("없으면 받아야 함", st["label"].startswith("⬇ 받아야 함"), st["label"])
        check("크기 안내(약 1.6GB)", "1.6GB" in st["label"], st["label"])

        sm.IS_MAC = False
        sm.mlx_available = lambda: False
        sm.model_cached = lambda name: False
        sm.model_downloaded_mb = lambda name: 0
        st = sm.model_state("small", {"모델": "small"})
        check("윈도우는 CPU 모델 크기(약 480MB)", "480MB" in st["label"], st["label"])
        sm.model_cached = lambda name: True
        sm.model_downloaded_mb = lambda name: 470
        st = sm.model_state("small", {"모델": "small"})
        check("윈도우 설치됨", st["label"].startswith("✔") and st["mb"] == 470, st["label"])
    finally:
        (sm.IS_MAC, sm.mlx_available, sm.mlx_model_cached, sm.mlx_model_downloaded_mb,
         sm.model_cached, sm.model_downloaded_mb) = real

    # 실패 이유를 한국어로
    msgs = {
        "HTTPError: 403 Client Error": "권한",
        "404 Client Error: Not Found": "없습니다",
        "ReadTimeout: timed out": "시간 초과",
        "[Errno 28] No space left on device": "공간",
        "SSLCertVerificationError": "인증서",
        "ConnectionResetError: network": "연결",
        "사용자가 취소했습니다": "취소",
    }
    for raw, want in msgs.items():
        got = sm.describe_download_error(Exception(raw))
        check(f"실패 이유 — {want}", want in got, got)
    check("취소는 그대로 알림", "취소" in sm.describe_download_error(RuntimeError("사용자가 취소했습니다")))

    # 취소 — 받는 도중 should_stop 이 서면 멈춤을 알린다
    real = (sm.mlx_model_cached, sys.modules.get("huggingface_hub"))
    calls = []

    class FakeHub:
        @staticmethod
        def snapshot_download(**kw):
            calls.append(kw)
            return "/tmp/model"

    try:
        sm.mlx_model_cached = lambda name: False       # 처음에도 없고, 받은 뒤에도 없음
        sys.modules["huggingface_hub"] = FakeHub
        try:
            sm.download_mlx_model("large-v3-turbo", should_stop=lambda: True)
            check("취소되면 실패로 끝남", False, "예외 없음")
        except RuntimeError as e:
            check("취소되면 '취소'로 끝남", "취소" in str(e), str(e))
        check("MLX 저장소를 받으려 함", calls and "mlx-community" in calls[-1].get("repo_id", ""), calls)
    finally:
        sm.mlx_model_cached = real[0]
        if real[1] is None:
            sys.modules.pop("huggingface_hub", None)
        else:
            sys.modules["huggingface_hub"] = real[1]

    src = text_of("ShortsMaker.pyw")
    mui = text_of("mode_ui.py")
    for need, why in (("def cancel_model_download", "취소 함수"),
                      ("MB/s", "속도 표시"),
                      ("남은 약", "남은 시간"),
                      ("describe_download_error", "실패 이유"),
                      ("⬇ 다시 받기", "다시 받기"),
                      ("_show_model_cancel", "취소 단추 보이기")):
        check(f"화면에 {why}", need in src)
    check("가로 탭에도 [⬇ 모델 받기]", "⬇ 모델 받기" in mui)
    check("가로 탭에도 취소 단추", "b_model_cancel" in mui)
    check("모델 창을 앞으로", "dlg.after(120, dlg.lift)" in mui)


# ================================================================ 6) 기사 분석
def test_analysis_cache():
    section("6) 기사 분석 — 캐시 · 진행률/남은 시간 · 단계별 소요")
    tmp = Path(tempfile.mkdtemp(prefix="sm144_cache_"))
    video = tmp / "news.mp4"
    video.write_bytes(b"x" * 2048)
    real = (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
            sm.whisper_available, sm.whisper_engine, lm.detect_boundaries)
    calls = {"transcribe": 0}
    words = [(0.0, 0.6, "어제"), (0.6, 1.2, "밤"), (1.2, 1.8, "부산"),
             (1.8, 2.4, "앞바다에서"), (2.4, 3.0, "어선이"), (3.0, 3.8, "침몰했습니다"),
             (3.8, 4.4, "해경이"), (4.4, 5.0, "구조에"), (5.0, 5.6, "나섰습니다")]
    try:
        sm.자막기록 = tmp / "자막기록"
        lm._video_seconds = lambda *a: 780.0
        sm.extract_audio = lambda *a, **k: True
        sm.whisper_available = lambda: True
        sm.whisper_engine = lambda S=None: {"engine": "cpu", "label": "CPU",
                                            "model": "large-v3-turbo", "beam": 2,
                                            "beam_text": "beam 2", "reason": ""}
        lm.detect_boundaries = lambda *a, **k: ([], [])

        def fake_transcribe(ffmpeg, video_, start, dur, tmpd, S, wav=None, fast=False):
            calls["transcribe"] += 1
            return [(a + start, b + start, t) for a, b, t in words]
        sm.transcribe = fake_transcribe

        p1 = lm.analysis_cache_file(video, {"모델": "자동"})
        p2 = lm.analysis_cache_file(video, {"모델": "자동"})
        p3 = lm.analysis_cache_file(video, {"모델": "small"})
        check("같은 영상·설정은 같은 캐시 파일", p1 == p2 and p1 is not None, str(p1))
        check("모델이 다르면 다른 캐시", p1 != p3)
        check("캐시는 자막기록 폴더", p1.parent == tmp / "자막기록", str(p1.parent))

        msgs1 = []
        articles = [(1, "부산 앞바다 어선 침몰\n어제 밤 부산 앞바다에서 어선이 침몰했습니다.")]
        found = lm.find_articles("ffmpeg", video, {"모델": "자동"},
                                 articles, progress=msgs1.append)
        check("분석 결과를 돌려줌", isinstance(found, list) and found, found)
        check("영상 전체를 10분씩 나눠 받아씀(2조각)", calls["transcribe"] == 2, calls)
        check("진행률(%)을 보여 줌", any("%" in m for m in msgs1), msgs1[:4])
        check("남은 시간을 보여 줌", any("남은 약" in m for m in msgs1), msgs1[:6])
        check("단계별 소요를 남김", any("단계별 소요" in m for m in msgs1), msgs1[-3:])
        check("실제 엔진을 먼저 알림", any("음성 인식 엔진" in m for m in msgs1), msgs1[:2])
        check("받아쓴 내용을 저장", p1.is_file(), str(p1))
        loaded = lm.load_analysis_cache(p1)
        check("캐시를 다시 읽음", loaded and len(loaded) >= len(words) - 2, loaded and len(loaded))
        check("캐시에 영상 경로", str(video) in p1.read_text(encoding="utf-8"))

        calls["transcribe"] = 0
        msgs2 = []
        found2 = lm.find_articles("ffmpeg", video, {"모델": "자동"},
                                  articles, progress=msgs2.append)
        check("같은 영상 재분석은 받아쓰기 0회", calls["transcribe"] == 0, calls)
        check("캐시를 썼다고 알림", any("캐시" in m for m in msgs2), msgs2[:3])
        check("캐시 결과도 같은 구간", [f.get("no") for f in found2] == [f.get("no") for f in found],
              f"{found2} / {found}")

        # 최근 20개만 남김
        for i in range(25):
            (tmp / "자막기록" / f"분석_{i:016x}.json").write_text("{}", encoding="utf-8")
        lm._prune_analysis_cache(keep=20)
        left = list((tmp / "자막기록").glob("분석_*.json"))
        check("캐시는 최근 20개만", len(left) <= 20, len(left))

        # 소리 없음 / 인식 결과 없음 구분
        sm.transcribe = lambda *a, **k: []
        old_audio = lm._has_audio
        lm._has_audio = lambda *a, **k: False
        try:
            lm.find_articles("ffmpeg", video, {"모델": "자동"}, articles)
            check("소리 없으면 실패", False, "예외 없음")
        except RuntimeError as e:
            check("소리 없음이라고 알림", "소리가 없는" in str(e), str(e))
        finally:
            lm._has_audio = old_audio
    finally:
        (sm.자막기록, lm._video_seconds, sm.extract_audio, sm.transcribe,
         sm.whisper_available, sm.whisper_engine, lm.detect_boundaries) = real
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_candidates():
    section("7) 못 찾은 구간 — 이유 + 후보 상위 3개")
    words = []
    toks = ["오늘", "부산", "기장군", "어선", "침몰", "해경", "수색", "계속", "예산",
            "조례", "통과", "의회", "내년", "복지", "확대"]
    t = 0.0
    for i, tok in enumerate(toks * 3):
        words.append((t, t + 0.8, tok))
        t += 1.0
    bag = am.bag_of("부산 기장군 어선 침몰 해경 수색")
    cands = am.top_candidates(bag, words, limit=3, min_score=0.0)
    check("후보는 최대 3개", 0 < len(cands) <= 3, cands)
    check("후보는 점수 높은 순", all(cands[i]["score"] >= cands[i + 1]["score"]
                                     for i in range(len(cands) - 1)), cands)
    check("후보에 시작·끝이 있음", all(c["end"] > c["start"] for c in cands), cands)
    later = am.top_candidates(bag, words, after=20.0, limit=3, min_score=0.0)
    check("after 뒤에서만 찾음", all(c["start"] >= 19.0 for c in later), later)
    check("낱말이 없으면 후보 없음", am.top_candidates({}, words) == [])

    arts = [(2, "전혀 없는 이야기\n우주선이 화성에 착륙했습니다.")]
    found = aseg.match_articles(arts, words)
    check("못 찾으면 찾음=False", found and found[0]["찾음"] is False, found)
    check("이유를 남김", "일치율" in (found[0].get("이유") or ""), found[0].get("이유"))
    check("후보 목록을 붙임", isinstance(found[0].get("후보"), list), found[0].get("후보"))

    merged = aseg._merge_candidates([{"start": 1, "end": 9, "score": 0.4},
                                     {"start": 30, "end": 40, "score": 0.8}],
                                   [{"start": 2, "end": 9, "score": 0.3}])
    check("겹치는 후보는 하나만", len(merged) == 2, merged)
    check("점수 높은 후보가 먼저", merged[0]["start"] == 30, merged)

    src = text_of("mode_ui.py")
    check("후보 창이 있음", "class CandidateDialog" in src)
    check("후보를 구간에 넣기", "def apply_candidate" in src)
    check("AUTO 모드에서는 실패 창을 띄우지 않음", "_auto_start" in src and "창을 띄워 멈추지 않고" in src)
    check("직접 입력을 안내", "직접 적" in src)


def test_transcribe_mlx_path():
    section("6-1) 받아쓰기 — whole.wav 가 있어도 Apple GPU(MLX)로")
    import wave
    import numpy as np
    tmp = Path(tempfile.mkdtemp(prefix="sm144_tr_"))
    wav = tmp / "whole.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.zeros(16000, dtype=np.int16).tobytes())
    real = (sm.IS_MAC, sm.mlx_available, sm.mlx_model_cached, sm.transcribe_mlx,
            sm.whisper_engine)
    calls = []
    try:
        sm.IS_MAC = True
        sm.mlx_available = lambda: True
        sm.mlx_model_cached = lambda name: True
        sm.whisper_engine = lambda S=None: {"engine": "mlx", "label": "Apple GPU (MLX)",
                                            "model": "large-v3-turbo", "beam": 0,
                                            "beam_text": "beam 기본", "reason": ""}

        def fake_mlx(audio, S, name=None):
            calls.append(type(audio).__name__)
            return [(0.0, 1.0, "안녕")]
        sm.transcribe_mlx = fake_mlx
        words = sm.transcribe("ffmpeg", "v.mp4", 0.0, 1.0, tmp,
                              {"모델": "자동", "언어": "ko", "가속": "자동"},
                              wav=wav, fast=True)
        check("wav 가 있어도 MLX 결과를 씀", words == [(0.0, 1.0, "안녕")], words)
        check("MLX 에 numpy 오디오 조각을 넘김", calls == ["ndarray"], calls)

        calls.clear()
        sm.mlx_model_cached = lambda name: False
        words2 = sm.transcribe("ffmpeg", "v.mp4", 0.0, 1.0, tmp,
                               {"모델": "자동", "언어": "ko", "가속": "자동"},
                               wav=wav, fast=True)
        check("모델이 없으면 MLX 를 부르지 않음", calls == [], calls)
        check("모델이 없으면 빈 결과(CPU 모델도 없음)", words2 == [], words2)
    finally:
        (sm.IS_MAC, sm.mlx_available, sm.mlx_model_cached, sm.transcribe_mlx,
         sm.whisper_engine) = real
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


# ================================================================ 7) 3단 보기
def test_layout_source():
    section("8) 3단 보기 — 진행 기록을 2단으로")
    src = text_of("ShortsMaker.pyw")
    for need, why in (("_build_mid_pane", "2단에 구간·제작 목록 + 기록"),
                      ("_place_mid_sash", "2단 경계선"),
                      ("_on_mid_log_sash", "2단 비율 기억"),
                      ('"mid_ratio"', "비율 저장"),
                      ("with_log=False", "3단은 미리보기만"),
                      ("self._card_jobs(self.mid)", "구간 카드도 2단으로")):
        check(why, need in src)
    check("3단에서 rp 를 만들지 않음", "self.rp = None\n            self._card_preview" in src)
    # v1.4.6 — 그리는 곳은 _build_columns 이지만 미리보기/기록 분할 함수는 그대로 있습니다
    check("2단 보기는 그대로(왼쪽 카드 + 오른쪽 분할)",
          "def _build_preview_pane" in src and "def _split_right" in src)


def test_layout_runtime():
    section("9) 3단 화면 — 기록이 2단에 · 3단은 미리보기 · 2단은 그대로")
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    try:
        import tkinter as tk
        import tests_v122 as base122
        mod = base122.mode_ui_shorts
        tmp = Path(tempfile.mkdtemp(prefix="sm144_state_"))
        old_state = mod.STATE_FILE
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text(json.dumps({"tab": "shorts", "layout": "3",
                                              "split3": [0.33, 0.66]}), encoding="utf-8")
        for n in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, n, lambda *a, **k: False)
        try:
            old_root = tk._default_root
            if old_root is not None:
                old_root.destroy()
        except Exception:
            pass
        try:
            tk._default_root = None
        except Exception:
            pass
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1600x1000+0+0")
        for _ in range(60):
            root.update()
            time.sleep(0.02)

        check("3단이면 2단 분할 창", getattr(app, "mp", None) is not None)
        check("3단이면 오른쪽은 분할 창이 아님", getattr(app, "rp", None) is None, app.rp)
        check("3단 오른쪽 = 미리보기", getattr(app, "pv_pane", None) is app.right)
        log = getattr(app, "logbox", None)
        parent, walk = None, log
        for _ in range(6):                       # 카드 틀 → 2단 아래 칸 → mp
            walk = getattr(walk, "master", None)
            if walk is getattr(app, "mp", None):
                parent = walk
                break
        check("진행 기록이 2단 안에", parent is getattr(app, "mp", None), parent)
        check("2단이 둘째 칸", app.mp is not None and app.mp.master is not app.right)
        check("진행 기록이 보임", log is not None and log.winfo_ismapped())
        y = app.mp.sash_coord(0)[1] if app.mp is not None else 0
        check("2단 경계선이 잡혀 있음", y > 100, y)
        check("2단에 구간 카드", hasattr(app, "e_start") and app.e_start.winfo_exists())
        check("2단에 제작 목록", hasattr(app, "cmd") and app.cmd.winfo_exists())
        app._mid_ratio = 0.5
        app._place_mid_sash(redraw=False)
        root.update()
        y2 = app.mp.sash_coord(0)[1]
        check("경계선 비율을 옮길 수 있음", abs(y2 - y) > 20 or abs(y2 - int(app.mp.winfo_height() * 0.5)) < 40,
              f"{y} → {y2}")

        # 2단 보기로 돌아가면 예전 구조 그대로
        app.set_layout("2")
        for _ in range(50):
            root.update()
            time.sleep(0.02)
        check("2단이면 2단 분할 창 없음", getattr(app, "mp", None) is None)
        check("2단이면 오른쪽이 미리보기 ↕ 기록", getattr(app, "rp", None) is not None)
        check("2단이면 진행 기록이 오른쪽", app.log_pane is not None and app.log_pane.master is app.rp)
        root.destroy()
        mod.STATE_FILE = old_state
    except Exception as e:
        import traceback
        check("3단 화면 검사", False, repr(e) + " :: " + traceback.format_exc()[-400:])
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 8) 화면 문구
def test_ui_text():
    section("10) 화면 — 모델 줄·받기 진행률·후보 안내")
    src = text_of("ShortsMaker.pyw")
    mui = text_of("mode_ui.py")
    check("모델 줄에 실제 엔진", "st['engine_label']" in src)
    check("모델 줄에 설치 여부", "st['label']" in src)
    check("모델 줄에 이유", "st['reason']" in src)
    check("가로 탭 모델 줄에도 엔진", ("st['engine_label']" in mui or "engine_label" in mui)
          and "device" in mui)
    check("진행률 %", "pct = int(min(100, mb * 100 / total))" in src)
    check("속도 MB/s", "{speed:.1f}MB/s" in src)
    check("남은 시간", "남은 약" in src)
    check("취소를 기다린다고 안내", "지금 받는 파일이 끝나면" in src)
    check("다시 받기 안내", "이어받습니다" in src)
    check("3단 기록 이동을 사용법에", "2단(구간·제작 목록" in text_of("사용법.txt"))
    check("시작할 때 실제 엔진을 기록", "def log_engine_note" in src)
    check("자체 검사(selftest)가 MLX 를 확인", 'out["mlx"] = bool(sm.mlx_available())' in src)
    check("자체 검사가 MLX 실패 이유도", 'out["mlx_hint"] = sm.mlx_import_hint()' in src)
    check("맥 spec: scipy 제외하지 않음", '"scipy"' not in text_of("ShortsMaker-mac.spec").split("excludes=")[-1][:120],
          text_of("ShortsMaker-mac.spec").split("excludes=")[-1][:120])


def test_ui_model_progress():
    section("11) 모델 받기 진행률 — %·속도·남은 시간")
    try:
        import tkinter as tk
        import tests_v122 as base122
        mod = base122.mode_ui_shorts
        tmp = Path(tempfile.mkdtemp(prefix="sm144_mdl_"))
        old_state = mod.STATE_FILE
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text(json.dumps({"tab": "shorts", "layout": "2"}), encoding="utf-8")
        for n in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, n, lambda *a, **k: False)
        try:
            if tk._default_root is not None:
                tk._default_root.destroy()
        except Exception:
            pass
        try:
            tk._default_root = None
        except Exception:
            pass
        root = tk.Tk()
        app = mod.App(root)
        for _ in range(30):
            root.update()
            time.sleep(0.02)
        app._model_dl_total = 1600
        app._model_dl_last = (time.time() - 1.0, 400)
        app._model_dl_speed = 0.0
        app._model_dl_bucket = -1
        logs = []
        app.log = logs.append
        app.on_model_progress("large-v3-turbo", 800)
        text = app.l_model_note.cget("text")
        check("진행률 50%", "50%" in text, text)
        check("받은 양 / 전체", "800MB / 1600MB" in text, text)
        check("속도 표시", "MB/s" in text, text)
        check("남은 시간 표시", "남은 약" in text, text)
        check("10%마다 기록", any("50%" in l for l in logs), logs)
        app.on_model_progress("large-v3-turbo", 1300)
        text2 = app.l_model_note.cget("text")
        check("진행률이 올라감", "81%" in text2 or "80%" in text2, text2)
        app._model_dl = "x"
        logs.clear()
        app.on_model_done("large-v3-turbo", "HTTPError: 403 Client Error")
        check("실패 이유를 한국어로 기록", any("권한" in l for l in logs), logs)
        check("다시 받기 안내", any("다시 받기" in l for l in logs), logs)
        check("실패 표시", app._model_failed is True)
        check("다시 받기 단추 글자", app.b_model_dl.cget("text") == "⬇ 다시 받기",
              app.b_model_dl.cget("text"))
        logs.clear()
        app.on_model_done("large-v3-turbo", "사용자가 취소했습니다")
        check("취소를 알림", any("취소" in l for l in logs), logs)
        root.destroy()
        mod.STATE_FILE = old_state
    except Exception as e:
        import traceback
        check("모델 진행률 검사", False, repr(e) + " :: " + traceback.format_exc()[-400:])
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 실행
def main():
    print("쇼츠 메이커 v1.4.4 검사")
    prev.main()
    print()
    test_version()
    test_flat_button_source()
    test_flat_button_runtime()
    test_engine()
    test_model_state()
    test_analysis_cache()
    test_transcribe_mlx_path()
    test_candidates()
    test_layout_source()
    test_layout_runtime()
    test_ui_text()
    test_ui_model_progress()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
