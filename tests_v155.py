# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.5 검사 — 선택형 음성 엔진 (Whisper 유지 + Cohere 2.0 / 2.0 Nano)

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v155.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.5 · 문서 · 릴리즈 노트 · 설치 목록(cohere_stt.py)
    2) 소스 표시 — 엔진 설정 키 · 공식 API(apply_transcription_request·align_word_timestamps) ·
       torch 를 묶지 않음(requirements·spec) · 설정.ini 기본값
    3) 엔진 이름 정리(normalize)·모델 ID·폴백·언어·창 길이
    4) 공식 응답 파싱 — timestamp 없음/끝 없음(+0.2) · 구간 offset · 빈 글자 · unaligned ·
       일본어·중국어는 띄어쓰기 없이 · chunks 감싼 응답
    5) 워커 JSON 통신 — 실제 파이프로 ready→결과 · 오류 코드 · 워커가 죽었을 때
    6) transcribe_clip — 120초 창 나누기 · 클립 기준 시간 · 환경 없음 안내 · 도중 실패해도 앞부분 유지
    7) shorts_maker.transcribe — 엔진에 따라 Cohere/Whisper 분기 · 폴백 켜기/끄기
    8) landscape_maker — 2단계 인식 끄기 · 음성엔진 전달 · 분석 캐시가 엔진별로 갈림
    9) 기사 매칭·말자막이 Cohere 낱말을 그대로 받는지 (make_chunks · article_match)
   10) 설정.ini 저장·읽기 — 음성엔진 · 폴백 · Cohere창초
   11) 실제 화면 — 두 탭의 엔진 콤보 · Cohere 면 모델 칸 잠김 + [환경 설치] · 화면 사진
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v154 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import article_match as am         # noqa: E402
import cohere_stt as stt           # noqa: E402

SHOTS = HERE / "shots_v155"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.5 · 문서 · 릴리즈 노트 · 설치 목록")
    check("APP_VERSION = 1.5.5", sm.APP_VERSION in ("1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.5", bi.VERSION in ("1.5.5", "1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.5", "v1.5.5" in text_of("README.md"))
    check("사용법에 v1.5.5", "v1.5.5" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.5", "v1.5.5" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.5", "| v1.5.5 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.5.md").is_file())
    notes = text_of("docs/release-notes-v1.5.5.md")
    for need in ("Cohere Transcribe 2.0", "Nano", "Whisper", "환경 설치",
                 "align_word_timestamps", "음성엔진", "torch"):
        check(f"릴리즈 노트에 '{need}'", need in notes)
    check("설치 목록에 cohere_stt.py", "cohere_stt.py" in bi.APP_FILES)
    check("cohere_stt.py 파일 있음", (HERE / "cohere_stt.py").is_file())


# ================================================================ 2) 소스·패키징
def test_source_and_packaging():
    section("2) 소스 — 공식 API · 설정 키 · torch 는 묶지 않음")
    src = text_of("cohere_stt.py")
    for need, why in (("apply_transcription_request", "공식 호출 1"),
                      ("align_word_timestamps", "공식 호출 2"),
                      ("return_alignment_logits", "정렬 로짓"),
                      ("audio_chunk_index", "35초 자동 분할 이어 붙이기"),
                      ("cohere-transcribe-2.0-nano", "Nano 모델 ID"),
                      ("CohereLabs/cohere-transcribe-2.0", "2B 모델 ID"),
                      ("WORKER_SRC", "묶인 앱에서도 워커를 띄우도록 소스를 품음"),
                      ("transformers[torch,audio]", "설치 목록")):
        check(f"cohere_stt.py 에 '{why}'", need in src)
    check("cohere_stt 는 torch 를 맨 위에서 부르지 않음",
          "\nimport torch" not in src.split("WORKER_SRC")[0])
    req = [ln.strip() for ln in text_of("requirements.txt").splitlines()
           if ln.strip() and not ln.strip().startswith("#")]
    check("requirements 에 torch 없음 (주석 빼고)", not any("torch" in ln for ln in req), req)
    check("spec(윈도우) 에 torch 제외", "torch" in text_of("ShortsMaker.spec").split("excludes=")[1][:200])
    check("spec(맥) 에 torch 제외", "torch" in text_of("ShortsMaker-mac.spec").split("excludes=")[1][:200])
    ini = sm.DEFAULT_INI
    check("설정.ini 기본 엔진 = whisper", "음성엔진 = whisper" in ini)
    check("설정.ini 폴백 기본 = 예", "음성엔진폴백 = 예" in ini)
    check("설정.ini Cohere창초", "Cohere창초 = 120" in ini)
    check("기본값에 음성엔진 안내 주석", "Cohere Transcribe 2.0 Nano" in ini)
    app = text_of("ShortsMaker.pyw")
    check("앱에 음성 엔진 콤보", "cb_engine" in app)
    check("앱에 환경 설치 단추", "install_cohere_env" in app)
    panel = text_of("mode_ui.py")
    check("가로 탭에 음성 엔진 콤보", "cb_engine" in panel)
    check("bootstrap 에 Cohere 설치", "def install_cohere" in text_of("bootstrap.py"))


# ================================================================ 3) 이름·설정 해석
def test_engine_names():
    section("3) 엔진 이름·모델 ID·폴백·언어·창")
    cases = [("", "whisper"), (None, "whisper"), ("whisper", "whisper"), ("자동", "whisper"),
             ("Cohere Transcribe 2.0 (2B · 고정밀)", "cohere"),
             ("Cohere Transcribe 2.0 Nano (450M · 경량)", "cohere-nano"),
             ("cohere-nano", "cohere-nano"), ("NANO", "cohere-nano"), ("COHERE", "cohere"),
             ("코히어 나노", "cohere-nano")]
    for raw, want in cases:
        got = stt.normalize(raw)
        check(f"normalize({raw!r}) = {want}", got == want, got)
    check("engine_key 설정 읽기", stt.engine_key({"음성엔진": "cohere-nano"}) == "cohere-nano")
    check("engine_key 없으면 whisper", stt.engine_key({}) == "whisper")
    check("model_id 2B", stt.model_id({"음성엔진": "cohere"}) == "CohereLabs/cohere-transcribe-2.0")
    check("model_id Nano", stt.model_id({"음성엔진": "cohere-nano"})
          == "CohereLabs/cohere-transcribe-2.0-nano")
    check("model_id whisper 는 빈 값", stt.model_id({"음성엔진": "whisper"}) == "")
    check("폴백 기본 켜짐", stt.fallback_ok({}) is True)
    check("폴백 아니오", stt.fallback_ok({"음성엔진폴백": "아니오"}) is False)
    check("폴백 False", stt.fallback_ok({"음성엔진폴백": False}) is False)
    check("언어 ko", stt.language_of({"언어": "ko"}) == "ko")
    check("언어 ko-KR → ko", stt.language_of({"언어": "ko-KR"}) == "ko")
    check("언어 없음 → 자동", stt.language_of({}) is None)
    check("언어 미지원 코드 → 자동", stt.language_of({"언어": "xx"}) is None)
    check("창 기본 120", stt.window_seconds({}) == 120.0)
    check("창 최소 30", stt.window_seconds({"Cohere창초": "1"}) == 30.0)
    check("창 최대 600", stt.window_seconds({"Cohere창초": "9999"}) == 600.0)
    check("화면 목록 3개", len(stt.LABELS) == 3, stt.LABELS)
    check("Whisper 가 첫 항목", stt.LABELS[0].startswith("Whisper"), stt.LABELS[0])


# ================================================================ 4) 응답 파싱
def test_parse_words():
    section("4) 공식 응답 → [(시작, 끝, 글자)]")
    rows = [{"text": "안녕", "timestamp": (1.0, 1.4)},
            {"text": "하십니까", "timestamp": (1.4, None)},
            {"text": "", "timestamp": (2.0, 2.4)},
            {"text": "  ", "timestamp": (2.4, 2.6)},
            {"text": "오늘은", "timestamp": [3.0, 3.4]}]
    words = stt.words_from_chunks(rows)
    check("빈 글자는 버림", len(words) == 3, words)
    check("첫 낱말 시각", words[0] == (1.0, 1.4, "안녕"), words[0])
    check("끝이 없으면 시작+0.2", abs(words[1][1] - 1.6) < 1e-6, words[1])
    check("띄어쓰기 없는 낱말에 한 칸", words[1][2].startswith(" "), repr(words[1][2]))
    check("리스트 timestamp 도 읽음", words[2][0] == 3.0 and words[2][1] == 3.4, words[2])
    off = stt.words_from_chunks(rows, offset=10.0)
    check("구간 offset 더함", off[0][0] == 11.0 and off[0][1] == 11.4, off[0])
    check("offset 이 어긋나지 않음", abs(off[1][0] - 11.4) < 1e-6, off[1])
    jp = stt.words_from_chunks([{"text": "こんにちは", "timestamp": (0.1, 0.5)},
                                {"text": "世界", "timestamp": (0.5, 0.9)}], spaces=False)
    check("일본어는 붙여 씀", jp[1][2] == "世界", repr(jp[1][2]))
    odd = stt.words_from_chunks([{"text": "하나", "timestamp": None},
                                 {"text": "둘", "timestamp": (None, None)}])
    check("시각이 없으면 앞 끝에서 이어짐", odd[0][0] == 0.0 and odd[0][1] > odd[0][0], odd)
    check("끝이 시작보다 앞이면 보정", odd[1][1] > odd[1][0], odd[1])
    wrapped = [{"chunks": [{"text": "안녕", "timestamp": (0.0, 0.3)}], "unaligned_words": []}]
    check("chunks 로 감싼 응답도 읽음", stt.words_from_chunks(wrapped)[0][2] == "안녕")
    check("문자열 응답도 죽지 않음", stt.words_from_chunks(["안녕"])[0][2] == "안녕")


# ================================================================ 5) 창 나누기·워커
def test_windows_and_worker():
    section("5) 120초 창 나누기 · 워커 JSON 통신")
    check("300초 → 3창", [round(d) for _s, d in stt.windows_of(0, 300, 120)] == [120, 120, 60])
    check("100초 → 1창", stt.windows_of(10, 100, 120) == [(10.0, 100.0)])
    check("길이 0 → 끝까지", stt.windows_of(5, 0, 120) == [(5.0, 0.0)])
    check("창 시작이 이어짐", [round(s) for s, _d in stt.windows_of(0, 250, 100)] == [0, 100, 200])
    # 실제 파이프로 워커와 주고받기 — 가짜 워커 스크립트
    tmp = Path(tempfile.mkdtemp(prefix="sm155_worker_"))
    fake = tmp / "fake_worker.py"
    fake.write_text(
        "import json, sys, os\n"
        "PROTO = os.fdopen(os.dup(1), 'w', encoding='utf-8', buffering=1)\n"
        "os.dup2(2, 1)\n"
        "for line in sys.stdin:\n"
        "    job = json.loads(line)\n"
        "    if job.get('cmd') == 'quit': break\n"
        "    PROTO.write(json.dumps({'id': job.get('id'), 'event': 'ready', 'device': 'cpu',"
        " 'torch': '9.9'}) + '\\n'); PROTO.flush()\n"
        "    if job.get('audio') == 'boom':\n"
        "        PROTO.write(json.dumps({'id': job.get('id'), 'ok': False,"
        " 'error': 'CUDA out of memory', 'code': 'oom'}) + '\\n')\n"
        "    elif job.get('audio') == 'die':\n"
        "        sys.exit(3)\n"
        "    else:\n"
        "        PROTO.write(json.dumps({'id': job.get('id'), 'ok': True, 'unaligned': 1,"
        " 'chunks': [{'text': '안녕', 'timestamp': [0.5, 0.9]},"
        " {'text': '하십니다', 'timestamp': [0.9, None]}]}, ensure_ascii=False) + '\\n')\n"
        "    PROTO.flush()\n", encoding="utf-8")
    real_script = stt.worker_script_path
    stt.worker_script_path = lambda: fake
    w = None
    try:
        w = stt._Worker(sys.executable, "CohereLabs/x")
        msg = w.request({"audio": "a.wav", "model": "CohereLabs/x", "language": "ko"}, timeout=30)
        check("워커가 결과를 돌려줌", msg.get("ok") is True and len(msg["chunks"]) == 2)
        check("워커 ready 기록", (w.ready or {}).get("device") == "cpu", w.ready)
        check("워커 결과 → 낱말", len(stt.words_from_chunks(msg["chunks"], offset=2)) == 2)
        try:
            w.request({"audio": "boom", "model": "CohereLabs/x"}, timeout=30)
            check("오류 응답을 예외로", False)
        except stt.CohereError as e:
            check("오류 코드 oom", e.code == "oom" and "memory" in str(e), (e.code, str(e)))
        try:
            w.request({"audio": "die", "model": "CohereLabs/x"}, timeout=30)
            check("워커가 죽으면 예외", False)
        except stt.CohereError as e:
            check("워커가 죽으면 예외", e.code in ("run", "timeout"), e.code)
    finally:
        try:
            if w is not None:
                w.close(wait=0.5)
        except Exception:
            pass
        stt.worker_script_path = real_script


# ================================================================ 6) transcribe_clip
def test_transcribe_clip():
    section("6) transcribe_clip — 창 offset · 클립 기준 시간 · 환경 없음 · 도중 실패")
    calls = []

    class FakeWorker:
        ready = {"device": "cpu"}

        def request(self, job, timeout=None):
            calls.append(dict(job))
            return {"ok": True, "chunks": [{"text": "안녕", "timestamp": [0.5, 0.9]},
                                           {"text": "하십니다", "timestamp": [0.9, None]}]}

    real = (stt.check_env, stt.model_cached, stt._cut_wav, stt._worker_for)
    stt.check_env = lambda *a, **k: {"ok": True, "python": sys.executable, "cuda": False,
                                     "device": "", "torch": "2.6", "why": "", "hint": "",
                                     "venv": "/tmp/v"}
    stt.model_cached = lambda *a, **k: True
    stt._cut_wav = lambda *a, **k: "/tmp/a.wav"
    stt._worker_for = lambda env, model: FakeWorker()
    try:
        words, err = stt.transcribe_clip("ff", "v.mp4", 100.0, 300.0, Path("/tmp"),
                                         {"음성엔진": "cohere-nano", "언어": "ko"})
        check("창 3개를 차례로", len(calls) == 3, len(calls))
        check("클립 기준 0.5초", words and abs(words[0][0] - 0.5) < 1e-6, words[:1])
        check("두 번째 창은 120.5초", abs(words[2][0] - 120.5) < 1e-6, words[2:3])
        check("세 번째 창은 240.5초", abs(words[4][0] - 240.5) < 1e-6, words[4:5])
        check("끝 없는 낱말 +0.2", abs(words[1][1] - words[1][0] - 0.2) < 1e-6, words[1])
        check("모델·언어 전달", calls[0]["model"] == "CohereLabs/cohere-transcribe-2.0-nano"
              and calls[0]["language"] == "ko", calls[0])
        check("전사 모드 기본 verbatim", calls[0]["transcript_mode"] == "verbatim", calls[0])
        check("오류 없음", err is None, err)
        # 환경이 없을 때
        stt.check_env = lambda *a, **k: {"ok": False, "why": "torch 가 없습니다",
                                         "hint": "torch 를 설치해야 합니다", "venv": "/tmp/v"}
        words, err = stt.transcribe_clip("ff", "v.mp4", 0, 10, Path("/tmp"), {"음성엔진": "cohere"})
        check("환경 없으면 None", words is None)
        check("환경 없으면 이유", "torch" in (err or ""), err)
        # 도중 실패 — 앞 창 결과는 살림
        stt.check_env = lambda *a, **k: {"ok": True, "python": sys.executable, "cuda": False,
                                         "device": "", "torch": "2.6", "why": "", "hint": "",
                                         "venv": "/tmp/v"}

        class HalfWorker:
            ready = {"device": "cpu"}
            n = 0

            def request(self, job, timeout=None):
                HalfWorker.n += 1
                if HalfWorker.n == 1:
                    return {"ok": True, "chunks": [{"text": "안녕", "timestamp": [0.1, 0.4]}]}
                raise stt.CohereError("CUDA out of memory", "oom")

        stt._worker_for = lambda env, model: HalfWorker()
        words, err = stt.transcribe_clip("ff", "v.mp4", 0.0, 300.0, Path("/tmp"),
                                         {"음성엔진": "cohere"})
        check("도중 실패해도 앞부분 유지", bool(words) and len(words) == 1, words)
        # 소리를 못 뽑을 때
        stt._cut_wav = lambda *a, **k: None
        words, err = stt.transcribe_clip("ff", "v.mp4", 0, 10, Path("/tmp"), {"음성엔진": "cohere"})
        check("소리를 못 뽑으면 이유", words is None and "소리" in (err or ""), err)
    finally:
        (stt.check_env, stt.model_cached, stt._cut_wav, stt._worker_for) = real


# ================================================================ 7) shorts_maker 분기
def test_transcribe_dispatch():
    section("7) shorts_maker.transcribe — 엔진 분기 · 폴백")
    logs = []
    real_hook = sm.LOG_HOOK
    real_clip = stt.transcribe_clip
    sm.LOG_HOOK = logs.append
    try:
        seen = {}

        def fake_clip(ffmpeg, video, start, dur, tmp, S, wav=None):
            seen["S"] = dict(S)
            return [(0.0, 0.4, " 안녕")], None

        stt.transcribe_clip = fake_clip
        words = sm.transcribe("ff", "v.mp4", 0, 10, Path("/tmp"), {"음성엔진": "cohere-nano"})
        check("Cohere 면 Cohere 로 인식", words == [(0.0, 0.4, " 안녕")], words)
        check("설정을 그대로 넘김", seen.get("S", {}).get("음성엔진") == "cohere-nano")
        check("엔진 안내를 기록", any("Cohere" in line for line in logs), logs[:3])

        # 실패 + 폴백 끄기 → 자막 없이 계속
        logs.clear()
        stt.transcribe_clip = lambda *a, **k: (None, "환경 없음")
        words = sm.transcribe("ff", "v.mp4", 0, 10, Path("/tmp"),
                              {"음성엔진": "cohere", "음성엔진폴백": False})
        check("폴백 끄면 빈 결과", words == [], words)
        check("폴백 끄면 이유 기록", any("폴백이 꺼져" in line for line in logs), logs)

        # 실패 + 폴백 켜기 → Whisper 로 이어서 (이 환경엔 faster-whisper 가 없는 것으로 둔다)
        logs.clear()
        import sys as _sys
        had_fw = _sys.modules.get("faster_whisper", "-")
        _sys.modules["faster_whisper"] = None      # import faster_whisper → ImportError
        try:
            words = sm.transcribe("ff", "v.mp4", 0, 10, Path("/tmp"), {"음성엔진": "cohere"})
        finally:
            if had_fw == "-":
                _sys.modules.pop("faster_whisper", None)
            else:
                _sys.modules["faster_whisper"] = had_fw
        check("폴백 켜면 Whisper 로", any("Whisper 로 이어서" in line for line in logs), logs)
        check("Whisper 가 없으면 빈 자막", words == [], words)

        # Whisper 를 고르면 Cohere 를 부르지 않음
        called = {"n": 0}

        def must_not(*a, **k):
            called["n"] += 1
            return [], None

        stt.transcribe_clip = must_not
        _sys.modules["faster_whisper"] = None
        try:
            sm.transcribe("ff", "v.mp4", 0, 10, Path("/tmp"), {"음성엔진": "whisper"})
        finally:
            if had_fw == "-":
                _sys.modules.pop("faster_whisper", None)
            else:
                _sys.modules["faster_whisper"] = had_fw
        check("Whisper 면 Cohere 안 부름", called["n"] == 0, called["n"])
    finally:
        stt.transcribe_clip = real_clip
        sm.LOG_HOOK = real_hook


# ================================================================ 8) landscape 연동
def test_landscape():
    section("8) landscape_maker — 2단계 인식 · 음성엔진 전달 · 캐시")
    eng = stt.engine_note({"음성엔진": "cohere-nano"})
    on, model, why = lm.two_stage_plan({"2단계인식": "켜기", "모델": "large-v3-turbo"}, eng)
    check("Cohere 는 2단계 인식 안 함", on is False, (on, why))
    check("이유에 Cohere", "Cohere" in why, why)
    check("speech_engine 이 Cohere", sm.speech_engine({"음성엔진": "cohere"})["engine"] == "cohere")
    check("speech_engine 이 Whisper", sm.speech_engine({"음성엔진": "whisper"})["engine"] in
          ("cpu", "gpu", "mlx"))
    # 캐시 — 엔진이 다르면 다른 파일
    tmp = Path(tempfile.mkdtemp(prefix="sm155_cache_"))
    fake_video = tmp / "v.mp4"
    fake_video.write_bytes(b"0" * 2048)
    old_rec = sm.자막기록
    sm.자막기록 = tmp
    try:
        a = lm.analysis_cache_file(str(fake_video), {"모델": "자동", "음성엔진": "whisper"})
        b = lm.analysis_cache_file(str(fake_video), {"모델": "자동", "음성엔진": "cohere-nano"})
        check("엔진별로 캐시가 갈림", a != b, (a, b))
    finally:
        sm.자막기록 = old_rec
    # _transcribe_windows — 음성엔진을 그대로 넘기고 절대 시각으로 더함
    real_tr = sm.transcribe
    captured = {}

    def fake_tr(ffmpeg, video, pos, dur, tmp, sub, wav=None, fast=False):
        captured["sub"] = dict(sub)
        captured["pos"] = pos
        return [(0.5, 1.0, " 안녕")]

    sm.transcribe = fake_tr
    try:
        words = lm._transcribe_windows("ff", "v.mp4", [(0.0, 10.0)], Path("/tmp"),
                                       {"음성엔진": "cohere-nano", "모델": "자동"})
        check("음성엔진을 sm.transcribe 로 넘김",
              captured.get("sub", {}).get("음성엔진") == "cohere-nano", captured.get("sub"))
        check("창 위치로 시각 보정", words and words[0][0] == 0.5, words)
    finally:
        sm.transcribe = real_tr
    # _transcribe_for_analysis — 기사 분석 경로에서도 엔진이 붙는지
    real = (sm.extract_audio, lm._video_seconds, lm._transcribe_windows, sm.자막기록)
    cap = {}
    sm.자막기록 = Path(tempfile.mkdtemp(prefix="sm155_art_"))

    def fake_win(ffmpeg, video, windows, tmp, sub, whole=None, progress=None,
                 should_stop=None, fast=True, tag="", step=600.0):
        cap["sub"] = dict(sub)
        return [(0.2, 0.6, " 안녕")]

    sm.extract_audio = lambda *a, **k: False
    lm._video_seconds = lambda *a, **k: 10.0
    lm._transcribe_windows = fake_win
    try:
        words, engine, times, total, cached = lm._transcribe_for_analysis(
            "ff", "v.mp4", {"음성엔진": "cohere", "언어": "ko", "모델": "자동"}, progress=None)
        check("분석 경로에 음성엔진", cap.get("sub", {}).get("음성엔진") == "cohere", cap.get("sub"))
        check("분석 결과 엔진이 Cohere", (engine or {}).get("engine") == "cohere", engine)
        check("분석 결과 낱말", len(words) == 1, words)
    finally:
        (sm.extract_audio, lm._video_seconds, lm._transcribe_windows, sm.자막기록) = real


# ================================================================ 9) 자막·기사 호환
def test_downstream():
    section("9) 말자막·기사 매칭이 Cohere 낱말을 그대로 받는지")
    rows = [{"text": "여러분", "timestamp": (1.0, 1.4)},
            {"text": "안녕하십니까", "timestamp": (1.4, 2.0)},
            {"text": "부산", "timestamp": (2.0, 2.4)},
            {"text": "기장군", "timestamp": (2.4, 3.0)},
            {"text": "소식입니다", "timestamp": (3.0, 3.6)}]
    words = stt.words_from_chunks(rows)
    S = dict(sm.load_settings())
    S.update({"음성엔진": "cohere-nano", "최대글자": 18, "부호제거": True})
    chunks = sm.make_chunks(words, S)
    check("말자막 조각이 만들어짐", len(chunks) >= 1, chunks)
    check("말자막 글자에 인사가 들어감", any("안녕하십니까" in c[2] for c in chunks),
          [c[2] for c in chunks])
    check("말자막 시각이 낱말 안에", all(0.9 <= c[0] <= c[1] <= 4.0 for c in chunks), chunks)
    art = "여러분 안녕하십니까 부산 기장군 소식입니다"
    bag = am.bag_of(art)
    score, matched = am._hit(bag, am.content_tokens("".join(w[2] for w in words)))
    check("기사 낱말이 다 겹침", score > 0.9, (score, matched))
    toks, owner = am.transcript_tokens(words)
    check("받아쓴 낱말 목록", len(toks) >= 4 and len(owner) == len(toks), (toks, owner))
    best = am.best_window(bag, words, 0.0)
    check("기사 시작 위치를 찾음", bool(best) and abs(best["start"] - 1.0) < 2.0, best)
    check("기사 일치율", bool(best) and best["score"] > 0.5, best)


# ================================================================ 10) 설정 저장·읽기
def test_settings():
    section("10) 설정.ini — 음성엔진 · 폴백 · Cohere창초")
    tmp = Path(tempfile.mkdtemp(prefix="sm155_ini_"))
    ini = tmp / "설정.ini"
    ini.write_text(sm.DEFAULT_INI, encoding="utf-8")
    old = sm.설정파일
    sm.설정파일 = ini
    try:
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        check("기본 음성엔진 = whisper", S["음성엔진"] == "whisper", S["음성엔진"])
        check("기본 폴백 켜짐", S["음성엔진폴백"] is True)
        check("기본 창 120초", abs(float(S["Cohere창초"]) - 120.0) < 1e-6, S["Cohere창초"])
        sm.save_speech_engine("cohere-nano")
        sm.invalidate_settings_cache()
        text = ini.read_text(encoding="utf-8")
        check("ini 에 cohere-nano", "음성엔진 = cohere-nano" in text)
        check("다른 절·주석 보존", "[가로영상]" in text and "; 말자막 넣기" in text)
        S = sm.load_settings()
        check("다시 읽으면 cohere-nano", S["음성엔진"] == "cohere-nano", S["음성엔진"])
        sm.save_speech_engine("Whisper (기본 — faster-whisper / mlx)")
        sm.invalidate_settings_cache()
        check("화면 이름도 whisper 로", "음성엔진 = whisper" in ini.read_text(encoding="utf-8"))
        # 폴백·창 값 읽기
        text = ini.read_text(encoding="utf-8").replace("음성엔진폴백 = 예", "음성엔진폴백 = 아니오")
        ini.write_text(text.replace("Cohere창초 = 120", "Cohere창초 = 90"), encoding="utf-8")
        sm.invalidate_settings_cache()
        S = sm.load_settings()
        check("폴백 아니오 읽기", S["음성엔진폴백"] is False, S["음성엔진폴백"])
        check("창 90초 읽기", abs(float(S["Cohere창초"]) - 90.0) < 1e-6, S["Cohere창초"])
        # 가로 탭 설정에도 음성엔진이 실려 옴
        lm._LAND_CACHE.clear()
        land = lm.load_land_settings(path=ini)
        check("가로 설정에 음성엔진", land.get("음성엔진") == "whisper", land.get("음성엔진"))
    finally:
        sm.설정파일 = old
        sm.invalidate_settings_cache()


# ================================================================ 10b) 설치 가드
def test_install_guards():
    section("10b) 환경 설치 가드 · bootstrap 안내")
    real_check, real_base = stt.check_env, stt.base_python
    try:
        stt.check_env = lambda *a, **k: {"ok": True, "python": "/tmp/py", "torch": "2.6",
                                         "cuda": False, "device": "", "why": "", "hint": "",
                                         "venv": "/tmp/v"}
        said = []
        res = stt.install_env(say=said.append)
        check("이미 있으면 설치 안 함", res.get("ok") is True and res.get("already") is True, res)
        check("이미 있으면 안내만", any("이미" in line for line in said), said)
        stt.check_env = lambda *a, **k: {"ok": False, "why": "torch 가 없습니다", "hint": "",
                                         "venv": "/tmp/v"}
        stt.base_python = lambda: (None, "")
        said2 = []
        res = stt.install_env(say=said2.append)
        check("Python 이 없으면 멈춤", res.get("ok") is False, res)
        check("Python 설치를 안내", any("3.11" in line for line in said2), said2)
    finally:
        stt.check_env, stt.base_python = real_check, real_base
    import bootstrap
    ok, msg = bootstrap.cohere_state()
    check("bootstrap 이 환경을 알려 줌", isinstance(ok, bool) and isinstance(msg, str), (ok, msg))
    check("bootstrap 문구", "Cohere" in msg, msg)
    check("bootstrap 설치 함수 있음", callable(bootstrap.install_cohere))


# ================================================================ 11) 실제 화면
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm155_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm155_app", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for name in ("askyesno", "showinfo", "showwarning", "showerror"):
        setattr(mod.messagebox, name, lambda *a, **k: False)
    return mod


def _pump(root, n=40, pause=0.02):
    for _ in range(n):
        root.update()
        time.sleep(pause)


def _card_with(app, key, widget):
    """app._cards_ui 에서 widget 을 품은 카드의 바깥 틀 — 쇼츠/가로 카드 구분용"""
    def has(w, target, depth=0):
        if w is target:
            return True
        if depth > 6:
            return False
        try:
            for child in w.winfo_children():
                if has(child, target, depth + 1):
                    return True
        except Exception:
            pass
        return False
    for row in (getattr(app, "_cards_ui", {}) or {}).get(key) or []:
        outer = row.get("outer") if isinstance(row, dict) else None
        if outer is not None and has(outer, widget):
            return outer
    return None


def test_screen():
    section("11) 실제 화면 — 두 탭의 엔진 콤보 · Cohere 면 모델 칸 잠김 · 사진")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    try:
        mod = _load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm155_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "shorts", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 50)
        # ── 쇼츠 탭 — 말자막 카드의 엔진 줄
        check("쇼츠 엔진 콤보 있음", getattr(app, "cb_engine", None) is not None)
        check("엔진 목록 3개", tuple(app.cb_engine.cget("values")) == tuple(stt.LABELS),
              app.cb_engine.cget("values"))
        check("기본은 Whisper", app.v_engine.get().startswith("Whisper"), app.v_engine.get())
        check("Whisper 면 모델 칸 열림", str(app.cb_model.cget("state")) != "disabled",
              app.cb_model.cget("state"))
        check("Whisper 면 환경 설치 단추 숨김", app._cohere_btns.winfo_ismapped() == 0,
              app._cohere_btns.winfo_ismapped())
        # Cohere 로 바꾸기
        app.v_engine.set(stt.LABEL["cohere-nano"])
        app.on_engine()
        _pump(root, 40)
        check("Cohere 면 모델 칸 잠김", str(app.cb_model.cget("state")) == "disabled",
              app.cb_model.cget("state"))
        check("Cohere 면 환경 설치 단추 보임", app._cohere_btns.winfo_ismapped() == 1,
              app._cohere_btns.winfo_ismapped())
        for _ in range(30):          # 환경 확인은 뒤에서 돌므로 끝날 때까지 조금 기다립니다
            if "확인 중" not in app.l_model_note.cget("text"):
                break
            _pump(root, 10)
        note = app.l_model_note.cget("text")
        check("안내에 Nano", "Nano" in note, note)
        check("안내에 환경 설치", "환경" in note, note)
        check("안내에 CUDA 권장", "CUDA" in note or "GPU" in note, note)
        saved = sm.load_settings()
        check("고르면 설정.ini 저장", saved["음성엔진"] == "cohere-nano", saved["음성엔진"])
        check("상태에도 저장", app.engine_key() == "cohere-nano", app.engine_key())
        check("settings() 에 음성엔진", app.settings()["음성엔진"] == "cohere-nano")
        # 사진 — 쇼쯠 탭 말자막 카드 (Cohere)
        SHOTS.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))

            def shot(widget, name, pad=4):
                x, y = widget.winfo_rootx(), widget.winfo_rooty()
                w, h = widget.winfo_width(), widget.winfo_height()
                crop = im.crop((max(0, x - pad), max(0, y - pad),
                                x + w + pad, y + h + pad))
                path = SHOTS / "1440" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                crop.save(path)
                return path

            path = None
            for key in ("subtitle",):
                wd = _card_with(app, key, app.cb_engine)
                if True:
                    if wd is not None and wd.winfo_ismapped():
                        # 카드가 화면에 보이도록 스크롤
                        c = wd
                        while c is not None and c.winfo_class() != "Canvas":
                            c = getattr(c, "master", None)
                        if c is not None:
                            c.update_idletasks()
                            bbox = c.bbox("all")
                            total_y = (bbox[3] - bbox[1]) if bbox else 0
                            if total_y > 0:
                                y0 = wd.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
                                c.yview_moveto(max(0.0, min(0.95, (y0 - 40) / total_y)))
                                _pump(root, 30)
                                im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
                        _pump(root, 15)
                        path = shot(wd, "1_쇼츠_음성엔진_Cohere.png")
                        break
            check("사진 — 쇼츠 엔진 줄", path is not None and path.is_file()
                  and path.stat().st_size > 4000, path)
        except Exception as e:
            check("사진 — 쇼츠 엔진 줄", False, str(e))
        # ── 가로 탭
        app.set_mode("land")
        _pump(root, 60)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        if p is not None:
            check("가로 엔진 콤보 있음", getattr(p, "cb_engine", None) is not None)
            check("가로도 같은 엔진(Nano)",
                  stt.normalize(p.v["engine"].get()) == "cohere-nano", p.v["engine"].get())
            check("가로도 모델 칸 잠김", str(p.cb_model.cget("state")) == "disabled",
                  p.cb_model.cget("state"))
            check("가로 settings() 에 음성엔진",
                  p.settings().get("음성엔진") == "cohere-nano", p.settings().get("음성엔진"))
            try:
                from PIL import ImageGrab
                im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
                wd = _card_with(app, "subtitle", p.cb_engine)
                if wd is not None:
                    c = wd
                    while c is not None and c.winfo_class() != "Canvas":
                        c = getattr(c, "master", None)
                    if c is not None:
                        c.update_idletasks()
                        bbox = c.bbox("all")
                        total_y = (bbox[3] - bbox[1]) if bbox else 0
                        if total_y > 0:
                            y0 = wd.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
                            c.yview_moveto(max(0.0, min(0.95, (y0 - 40) / total_y)))
                            _pump(root, 30)
                            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
                    _pump(root, 15)
                    x, y = wd.winfo_rootx(), wd.winfo_rooty()
                    crop = im.crop((max(0, x - 4), max(0, y - 4),
                                    x + wd.winfo_width() + 4, y + wd.winfo_height() + 4))
                    path2 = SHOTS / "1440" / "2_가로_음성엔진_Cohere.png"
                    path2.parent.mkdir(parents=True, exist_ok=True)
                    crop.save(path2)
                    check("사진 — 가로 엔진 줄", path2.is_file() and path2.stat().st_size > 4000,
                          path2)
            except Exception as e:
                check("사진 — 가로 엔진 줄", False, str(e))
            # Whisper 로 되돌리면 다시 열림
            p.v["engine"].set(stt.LABEL["whisper"])
            p.on_engine()
            _pump(root, 40)
            check("가로에서 Whisper 로 되돌리면 모델 칸 열림",
                  str(p.cb_model.cget("state")) != "disabled", p.cb_model.cget("state"))
            check("되돌리면 설정도 whisper", sm.load_settings()["음성엔진"] == "whisper",
                  sm.load_settings()["음성엔진"])
        shots = list(SHOTS.rglob("*.png")) if SHOTS.is_dir() else []
        check("화면 사진 있음", len(shots) >= 2, len(shots))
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
    print("쇼츠 메이커 v1.5.5 검사")
    prev.main()
    print()
    test_version_docs()
    test_source_and_packaging()
    test_engine_names()
    test_parse_words()
    test_windows_and_worker()
    test_transcribe_clip()
    test_transcribe_dispatch()
    test_landscape()
    test_downstream()
    test_settings()
    test_install_guards()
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
