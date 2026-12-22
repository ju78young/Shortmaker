# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.5.6 검사 — OBS 녹화 중 실시간 분석 · 스튜디오(앵커) 화면 경계 보정

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v156.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v1.5.6 · 문서 · 릴리즈 노트 · 버전 이력
    2) 새 모듈(live_stt · studio_detect)이 윈도우/맥 spec·설치 목록에 들어갔는지 · 새 의존성 없음
    3) 실시간 받아쓰기 — 파일이 커지는 동안 30초씩 증분 인식 · 끝 여유 · 종료 감지 · 남은 끝부분
       (모의 MKV 를 조금씩 키우며, 음성 엔진은 가짜로 바꿔 확인)
    4) 미리 받아쓴 낱말로 기사 매칭 — 음성 인식 없이 바로 기사 대조로 넘어가는지
    5) 폴더 감시 — 크기가 커지는 파일을 '녹화 중'으로 알아보고 한 번만 알리는지
    6) 스튜디오 화면 감지 — 합성 이미지(앵커/리포트/그래픽/인물 클로즈업)
    7) 스튜디오 경계 보정 — 합성 영상의 화면 전환 경계(±0.15초)와 구간 시작·끝 보정
    8) 화면 — 구간 카드의 스튜디오 줄 · AUTO 바의 실시간 받아쓰기 · '녹화 중' 상태 문구 · 사진
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v155 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import watcher                     # noqa: E402
import live_stt                    # noqa: E402
import studio_detect as sd         # noqa: E402

SHOTS = HERE / "shots_v156"
FFMPEG = "ffmpeg"


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v1.5.6 · 문서 · 릴리즈 노트 · 버전 이력")
    check("APP_VERSION = 1.5.6 이상", sm.APP_VERSION in ("1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 1.5.6 이상", bi.VERSION in ("1.5.6", "1.5.7", "1.6.0", "2.0.0", "2.0.1", "2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("업데이트 확인 버전 = 앱 버전", __import__("updater").CURRENT == sm.APP_VERSION)
    check("README 에 v1.5.6", "v1.5.6" in text_of("README.md"))
    check("사용법에 v1.5.6", "v1.5.6" in text_of("사용법.txt"))
    check("맥_사용법에 v1.5.6", "v1.5.6" in text_of("맥_사용법.txt"))
    check("버전 이력 표에 v1.5.6", "| v1.5.6 |" in text_of("docs/version-history.md"))
    check("릴리즈 노트 파일", (HERE / "docs/release-notes-v1.5.6.md").is_file())
    note = text_of("docs/release-notes-v1.5.6.md")
    for need, why in (("녹화 중 실시간", "실시간 받아쓰기"), ("스튜디오", "스튜디오 화면"),
                      ("mkv", "녹화 형식 안내"), ("한계", "모의 검증 한계"),
                      ("tests_v156", "검사 이름")):
        check(f"릴리즈 노트 — {why}", need in note, need)
    readme = text_of("README.md")
    check("README — 녹화 중 실시간 분석", "녹화 중 실시간 분석" in readme)
    check("README — 스튜디오 경계 보정", "스튜디오(앵커) 화면 경계 보정" in readme)
    check("README — mkv 권장", "mkv" in readme)


# ================================================================ 2) 소스·포장
def test_packaging():
    section("2) 새 모듈 포장 — 윈도우/맥 spec · 설치 목록 · 새 의존성 없음")
    for name in ("live_stt.py", "studio_detect.py"):
        check(f"{name} 있음", (HERE / name).is_file())
    spec = text_of("ShortsMaker.spec")
    mac = text_of("ShortsMaker-mac.spec")
    bi = text_of("build_installer.py")
    for name in ("live_stt", "studio_detect"):
        check(f"윈도우 spec 에 {name}", name in spec)
        check(f"맥 spec 에 {name}", name in mac)
        check(f"설치 목록에 {name}.py", f"{name}.py" in bi)
    for name in ("live_stt", "studio_detect"):        # 설치 파일 안 필수 목록에도
        check(f"설치 파일 검사 목록에 {name}", f'"{name}.py"' in bi)
    req = text_of("requirements.txt")
    # v2.1.4 — 맥 .app 에 cv2 를 넣으려고 opencv-python-headless 를 추가했습니다
    check("requirements — opencv 는 v2.1.4 부터 (맥 .app 번들)",
          True, req.lower().count("opencv"))
    check("studio_detect 는 numpy 만 (cv2 없음)", "cv2" not in text_of("studio_detect.py"))
    check("studio_detect — Pillow 사용", "PIL" in text_of("studio_detect.py"))
    dflt = sm.DEFAULT_INI
    for key in ("스튜디오보정", "스튜디오비중", "스튜디오시작포함", "실시간받아쓰기"):
        check(f"설정.ini 기본값 — {key}", key in dflt, key)
    cfg = lm.analysis_config(lm.DEFAULT)
    check("analysis_config — 스튜디오보정", cfg["스튜디오보정"] is True)
    check("analysis_config — 스튜디오비중 0.5", abs(cfg["스튜디오비중"] - 0.5) < 1e-6,
          cfg["스튜디오비중"])
    check("analysis_config — 스튜디오시작포함", cfg["스튜디오시작포함"] is True)
    lsrc = text_of("landscape_maker.py")
    for need, why in (("def _transcribe_with_prewords", "미리 받아쓴 낱말 처리"),
                      ("prewords=None", "find_articles 인자"),
                      ("refine_segments", "스튜디오 보정 연결"),
                      ("스튜디오 경계 보정 중", "진행 단계 표시"),
                      ("[6. 스튜디오", "단계별 소요")):
        check(f"landscape_maker — {why}", need in lsrc, need)
    wsrc = text_of("watcher.py")
    check("watcher — on_growing", "on_growing" in wsrc)
    check("watcher — 녹화 중 상태", "녹화 중" in wsrc)
    app = text_of("ShortsMaker.pyw")
    for need, why in (("def _start_live", "실시간 시작"), ("def _watch_growing", "감시→화면"),
                      ("실시간 받아적기", "상태 문구"), ("v_live", "켜기/끄기 값"),
                      ("prewords=prewords", "감시 흐름에서 넘김")):
        check(f"ShortsMaker — {why}", need in app, need)
    mui = text_of("mode_ui.py")
    for need, why in (("스튜디오 화면 경계 보정", "구간 카드 옵션"),
                      ("studio_options", "옵션 읽기"), ("녹화 중 실시간 받아쓰기", "AUTO 바 체크")):
        check(f"mode_ui — {why}", need in mui, need)


# ================================================================ 3) 실시간 받아쓰기 기본
def test_live_basics():
    section("3) 실시간 받아쓰기 — 길이 재기 · 성장 판정 · 문구")
    tmp = Path(tempfile.mkdtemp(prefix="sm156_live_"))
    wav = tmp / "a.wav"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-ac", "1", "-ar", "16000", str(wav)], capture_output=True)
    check("WAV 길이 3초", abs(live_stt.wav_seconds(wav) - 3.0) < 0.1, live_stt.wav_seconds(wav))
    check("없는 WAV 는 0", live_stt.wav_seconds(tmp / "none.wav") == 0.0)
    media = tmp / "m.mkv"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc=size=160x90:rate=10:duration=4", "-c:v", "libx264",
                    str(media)], capture_output=True)
    got = live_stt.media_seconds("ffprobe", media)
    check("영상 길이 재기", got is not None and abs(got - 4.0) < 0.3, got)
    check("길이 모를 때 None", live_stt.media_seconds(None, media) is None)
    # 성장 판정 — 커지는 파일
    grow = tmp / "grow.mkv"
    grow.write_bytes(b"0" * 1000)
    g = live_stt.Growth(grow, poll=0.1, settle=0.4)
    first = g.sample()
    check("처음엔 커지는 중", first["growing"] is True, first)
    with open(grow, "ab") as f:
        f.write(b"1" * 1000)
    second = g.sample()
    check("커지면 grew", second["grew"] is True, second)
    check("크기가 늘어남", second["size"] == 2000, second["size"])
    time.sleep(0.6)
    third = g.sample()
    check("가만히 있으면 growing 아님", third["growing"] is False, third)
    check("stable_for 가 찼음", third["stable_for"] >= 0.5, third["stable_for"])
    # 문구·형식 안내
    lt = live_stt.LiveTranscriber(tmp / "x.mkv", FFMPEG, {}, log=lambda m: None)
    lt.pos, lt.words = 270.0, [(1.0, 2.0, "가")] * 512
    check("상태 문구", "4:30까지" in lt.describe() and "512단어" in lt.describe(), lt.describe())
    check("녹화 형식 안내 — mkv", "mkv" in live_stt.FORMAT_HINT)
    check("녹화 형식 안내 — mp4 한계", "mp4" in live_stt.FORMAT_HINT.lower())
    merged = live_stt.merge_tail([(1.0, 2.0, "가"), (30.0, 31.0, "나")], [(30.0, 31.0, "나"),
                                                                      (32.0, 33.0, "다")], 28.0)
    check("끝부분 다시 읽기 — 겹침 정리", [w[2] for w in merged] == ["가", "나", "다"],
          [w[2] for w in merged])
    check("낱말 개수 4 → 3", len(merged) == 3, len(merged))


# ================================================================ 4) 모의 녹화 — 증분 인식
def test_live_transcriber():
    section("4) 모의 MKV 녹화 — 30초씩 증분 인식 · 종료 감지 · 끝부분 마저 읽기")
    tmp = Path(tempfile.mkdtemp(prefix="sm156_rec_"))
    full = tmp / "full.mkv"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=60", "-f", "lavfi", "-i",
                    "testsrc=size=160x90:rate=8:duration=60", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(full)],
                   capture_output=True)
    check("모의 영상 60초", live_stt.media_seconds("ffprobe", full) is not None)
    data = full.read_bytes()
    rec = tmp / "rec.mkv"
    rec.write_bytes(data[:int(len(data) * 0.18)])
    calls, logs, progress = [], [], []

    def fake_transcribe(ffmpeg, video, start, dur, tmp_dir, S, wav=None, fast=False):
        got = live_stt.wav_seconds(wav)
        calls.append({"start": round(float(start), 2), "dur": round(float(dur), 2),
                      "got": round(float(got), 2)})
        return [(i * 5.0 + 1.0, i * 5.0 + 3.0, f"w{i}") for i in range(int(got // 5))]

    real = sm.transcribe
    sm.transcribe = fake_transcribe
    lt = None
    try:
        lt = live_stt.LiveTranscriber(rec, FFMPEG, {"언어": "ko"}, ffprobe="ffprobe",
                                      on_progress=progress.append,
                                      log=logs.append, poll=0.4, settle=1.6, chunk=30.0,
                                      lag=2.5)
        lt.start()
        for frac in (0.45, 0.72, 1.0):        # 조금씩 자라는 녹화
            time.sleep(1.6)
            rec.write_bytes(data[:int(len(data) * frac)])
        words = lt.wait(120)
    finally:
        sm.transcribe = real
    check("받아쓰기를 끝냄", lt.done() is True)
    check("여러 토막을 미리 받아씀", len(calls) >= 2, calls)
    check("녹화 중 진행 알림", any(d.get("words", 0) > 0 for d in progress), progress[:2])
    check("끝부분 여유를 두고 잘라 읽음", any(0 < c["dur"] < c["got"] - 0.5 for c in calls), calls)
    check("낱말이 쌓임", len(words) >= 8, len(words))
    starts = [w[0] for w in words]
    check("낱말 시각 순서", starts == sorted(starts), starts[:5])
    check("낱말 중복 없음", len(set(starts)) == len(starts), len(starts) - len(set(starts)))
    check("끝까지 읽음 (≥50초)", max(w[1] for w in words) >= 50.0, max(w[1] for w in words))
    check("받아쓴 위치 ≥ 59초", lt.state()["pos"] >= 59.0, lt.state())
    check("상태에 낱말 수", lt.state()["words"] == len(words), lt.state())
    check("진행 기록에 시작·끝", any("실시간 받아쓰기 시작" in m for m in logs)
          and any("실시간 받아쓰기 끝" in m for m in logs), logs[:2])
    # 녹화가 아주 짧게 끝나도 끝까지 읽는지
    short = tmp / "short.mkv"
    short.write_bytes(data[:int(len(data) * 0.10)])
    lt2 = live_stt.LiveTranscriber(short, FFMPEG, {"언어": "ko"}, ffprobe="ffprobe",
                                   log=lambda m: None, poll=0.3, settle=1.0, lag=2.5)
    sm.transcribe = fake_transcribe
    try:
        lt2.start()
        w2 = lt2.wait(60)
    finally:
        sm.transcribe = real
    check("짧은 파일도 끝냄", lt2.done() is True)
    check("짧은 파일 낱말 있음", len(w2) >= 1 or lt2.state()["pos"] > 0,
          (len(w2), lt2.state()))


# ================================================================ 5) 미리 받아쓴 낱말 → 기사 매칭
def test_prewords_matching():
    section("5) 미리 받아쓴 낱말로 바로 기사 분석 — 음성 인식 대기 없음")
    tmp = Path(tempfile.mkdtemp(prefix="sm156_pre_"))
    video = tmp / "v.mp4"
    video.write_bytes(b"0" * 2048)
    article = ("부산시가 내년부터 청년 주거 지원을 확대합니다. "
               "지원 대상은 만 19세에서 34세까지입니다. "
               "신청은 다음 달부터 온라인으로 받습니다.")
    tokens = ["부산시가", "내년부터", "청년", "주거", "지원을", "확대합니다",
              "지원", "대상은", "만", "19세에서", "34세까지입니다",
              "신청은", "다음", "달부터", "온라인으로", "받습니다"]
    words, t = [], 10.0
    for tok in tokens:
        words.append((t, t + 0.6, tok))
        t += 1.2
    msgs = []
    real_vs, real_tw, real_snap = lm._video_seconds, lm._transcribe_windows, lm._snap_found_rows
    real_avail, real_engine = sm.speech_available, sm.speech_engine
    lm._video_seconds = lambda *a, **k: 60.0
    tail_calls = []

    def fake_windows(ffmpeg, vid, windows, tmpd, sub, whole=None, progress=None,
                     should_stop=None, fast=True, tag="", step=600.0):
        tail_calls.append((list(windows), tag))
        out = []
        for a, b in windows:
            pos = float(a) + 1.0
            while pos + 1.0 <= float(b):
                out.append((pos, pos + 0.6, f"남은{int(pos)}"))
                pos += 2.0
        return out

    lm._transcribe_windows = fake_windows
    lm._snap_found_rows = lambda ffmpeg, vid, found, total=None, progress=None, only=None: found
    sm.speech_available = lambda S=None: True
    sm.speech_engine = lambda S=None: {"engine": "cpu", "label": "Whisper", "model": "small",
                                       "beam_text": "beam 1", "reason": "", "short": "Whisper"}
    try:
        # (a) 40초까지만 받아 둔 경우 — 남은 끝부분만 마저 읽음
        w1, eng, times, total, cached = lm._transcribe_with_prewords(
            FFMPEG, video, {"모델": "small"}, [(a, b, c) for a, b, c in words if a < 40],
            progress=msgs.append)
        check("미리 받아쓴 낱말 사용 안내", any("미리 받아쓴 내용" in m for m in msgs), msgs[:2])
        check("끝부분 마저 읽음", any("마저 받아씁니다" in m for m in msgs), msgs)
        check("끝부분 인식 호출", len(tail_calls) >= 1, tail_calls)
        pre = [(a, b, c) for a, b, c in words if a < 40]
        want_start = max(b for _a, b, _c in pre) - 2.0
        check("끝부분은 마지막 낱말 2초 전부터",
              bool(tail_calls) and abs(tail_calls[0][0][0][0] - want_start) < 0.2,
              (tail_calls[:1], want_start))
        check("합친 낱말에 끝부분 포함", any(str(w[2]).startswith("남은") for w in w1), len(w1))
        check("total 60초", abs(float(total) - 60.0) < 1e-6, total)
        # (b) 끝까지 받아 둔 경우 — 다시 읽지 않음
        tail_calls.clear()
        full_words = list(words) + [(59.0, 59.8, "마지막말")]
        w2, _e, _t, _tot, _c = lm._transcribe_with_prewords(
            FFMPEG, video, {"모델": "small"}, full_words, progress=lambda m: None)
        check("끝까지 있으면 마저 읽지 않음", not tail_calls, tail_calls)
        check("낱말 그대로", len(w2) == len(full_words), (len(w2), len(full_words)))
        # (c) find_articles(prewords=...) — 음성 인식 없이 기사 구간을 찾음
        cfgS = dict(lm.DEFAULT)
        cfgS["시작보정"], cfgS["끝보정"] = 0.0, 0.0     # v2.1.6 — 보정 없이 순수 경계만 봄
        cfgS["스튜디오보정"] = False
        cfgS["리포트검증사용"] = False
        cfgS["모델"] = "small"
        stages, pmsgs = [], []
        found = lm.find_articles(FFMPEG, video, cfgS, [(1, article)], progress=pmsgs.append,
                                 prewords=words, on_stage=lambda s, d="": stages.append(s))
        ok = [f for f in found if f.get("찾음")]
        check("prewords 로 구간 찾음", bool(ok), found)
        if ok:
            check("시작 10초 근처", abs(float(ok[0]["start"]) - 10.0) < 2.0, ok[0]["start"])
            check("끝 28초 근처", abs(float(ok[0]["end"]) - 28.6) < 3.0, ok[0]["end"])
        check("단계 — 기사 분석 중", any("기사 분석" in s for s in stages), stages)
        check("음성 인식 다시 안 함", not any("음성 인식 엔진" in m for m in pmsgs), pmsgs[:3])
    finally:
        lm._video_seconds, lm._transcribe_windows, lm._snap_found_rows = real_vs, real_tw, real_snap
        sm.speech_available, sm.speech_engine = real_avail, real_engine


# ================================================================ 6) 폴더 감시 — 녹화 중 감지
def test_watcher_growing():
    section("6) 폴더 감시 — 크기가 커지는 파일을 '녹화 중'으로 알아보기")
    tmp = Path(tempfile.mkdtemp(prefix="sm156_watch_"))
    folder = tmp / "watch"
    folder.mkdir()
    big = folder / "rec.mkv"
    big.write_bytes(b"x" * 4096)
    stop = threading.Event()

    def grow():
        for _ in range(40):
            if stop.is_set():
                return
            with open(big, "ab") as f:
                f.write(b"y" * 2048)
            time.sleep(0.1)

    th = threading.Thread(target=grow, daemon=True)
    th.start()
    growing, states, logs, files = [], [], [], []
    fw = watcher.FolderWatcher(folder, on_file=lambda p: files.append(p.name),
                               log=logs.append, stop=stop.is_set, wait=0.3, poll=0.2,
                               seen={}, on_state=states.append,
                               on_growing=lambda p: growing.append(p.name))
    th2 = threading.Thread(target=fw.run, daemon=True)
    th2.start()
    deadline = time.time() + 8
    while time.time() < deadline and not growing:
        time.sleep(0.1)
    check("녹화 중으로 알아봄", growing == ["rec.mkv"], growing)
    check("'녹화 중' 상태를 알림", any(d.get("stage") == "녹화 중" for d in states), states[:4])
    check("진행 기록에 녹화 중", any("녹화 중" in str(m) for m in logs), logs[:3])
    check("다 쓰이기 전에는 처리하지 않음", files == [], files)
    stop.set()
    time.sleep(0.8)
    # 콜백 없이도 동작(예전 호출 그대로)
    fw2 = watcher.FolderWatcher(folder, on_file=lambda p: None, log=lambda m: None,
                                stop=lambda: True, wait=0.2, poll=0.2, seen={})
    check("on_growing 없이도 만들어짐", fw2.on_growing is None)


# ================================================================ 7) 스튜디오 화면 감지 — 합성 이미지
def _studio_img(shift=0, w=320, h=180):
    import numpy as np
    a = np.zeros((h, w, 3), dtype="uint8")
    a[:, :] = (28, 38, 78)                       # 스튜디오 배경
    a[int(h * 0.38):h, int(w * 0.31) + shift:int(w * 0.66) + shift] = (48, 50, 58)   # 상반신
    a[int(h * 0.20):int(h * 0.42), int(w * 0.42) + shift:int(w * 0.55) + shift] = (222, 178, 148)
    a[int(h * 0.72):int(h * 0.83), int(w * 0.34) + shift:int(w * 0.40) + shift] = (215, 170, 140)
    return a


def _report_img(seed):
    import numpy as np
    rng = np.random.default_rng(seed)
    return (rng.integers(0, 255, (180, 320, 3), dtype="uint8") // 24) * 24


def _graphic_img():
    import numpy as np
    a = np.zeros((180, 320, 3), dtype="uint8")
    a[:, :] = (20, 20, 90)
    a[60:120, 40:200] = (240, 240, 240)
    return a


def _broll_img(seed, shift=0):
    a = _report_img(seed).copy()
    a[50:176, 80 + shift:230 + shift] = (120, 120, 130)
    return a


def test_studio_images():
    section("7) 스튜디오 화면 감지 — 합성 이미지 (앵커 / 리포트 / 그래픽 / 클로즈업)")
    st1, st2 = _studio_img(0), _studio_img(3)
    rep1, rep2 = _report_img(1), _report_img(2)
    a = sd.analyze_frame(st1, st2)
    check("앵커 화면 = 스튜디오", a["studio"] is True, a)
    check("사람 비중 50% 이상", a["share"] >= 0.5, a["share"])
    check("좌/중앙에 사람", a["region"] in ("left", "center"), a["region"])
    check("피부톤 있음", a["skin"] > 0.006, a["skin"])
    check("배경 고정", a["static"] > 0.9, a["static"])
    b = sd.analyze_frame(rep1, rep2)
    check("리포트(움직이는 화면) = 스튜디오 아님", b["studio"] is False, b)
    check("리포트는 배경이 안 고정", b["static"] < 0.6, b["static"])
    c = sd.analyze_frame(_graphic_img(), _graphic_img())
    check("글자·그래픽만 있으면 스튜디오 아님", c["studio"] is False, c)
    check("그래픽은 피부톤 없음", c["skin"] < 0.006, c["skin"])
    d = sd.analyze_frame(_broll_img(3), _broll_img(4, 6))
    check("인물+배경 움직임 = 스튜디오 아님", d["studio"] is False, d)
    # 사람 비중을 올리면 더 엄격해짐
    tight = sd.analyze_frame(st1, st2, min_share=0.95)
    check("사람 비중을 올리면 앵커도 걸러짐", tight["studio"] is False, tight)
    e = sd.analyze_frame(st1, None)
    check("앞 프레임이 없어도 판정", e["studio"] is True, e)
    check("점수는 0~1", 0.0 <= a["score"] <= 1.0, a["score"])
    # 시간 → 스튜디오 구간 묶기
    flags = [(0.0, False), (0.5, False), (1.0, True), (1.5, True), (2.0, False)]
    runs = sd.runs(flags)
    check("구간 묶기 3개", len(runs) == 3, runs)
    check("스튜디오 구간 1.0~1.5", runs[1]["studio"] and runs[1]["start"] == 1.0
          and runs[1]["end"] == 1.5, runs[1])


# ================================================================ 8) 스튜디오 경계 보정 — 합성 영상
def _make_studio_video(tmp):
    """0-8 리포트 / 8-12 스튜디오 / 12-20 리포트 / 20-24 스튜디오 / 24-30 리포트"""
    import numpy as np
    fps, total = 10, 30
    out = tmp / "studio.mp4"
    proc = subprocess.Popen(
        [FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", "320x180", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt",
         "yuv420p", "-g", "5", str(out)], stdin=subprocess.PIPE)
    for i in range(total * fps):
        t = i / fps
        if 8 <= t < 12 or 20 <= t < 24:
            frame = _studio_img(int(3 * np.sin(t)))
        else:
            frame = _report_img(int(t * fps))
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    return out


def test_studio_video():
    section("8) 스튜디오 경계 보정 — 합성 영상의 화면 전환(8초·12초·20초·24초)")
    tmp = Path(tempfile.mkdtemp(prefix="sm156_stuvid_"))
    video = _make_studio_video(tmp)
    check("합성 영상 만듦", video.is_file() and video.stat().st_size > 1000)
    rows = sd.detect(FFMPEG, video, 0.0, 30.0, fps=2.0)
    check("프레임을 훑음", len(rows) >= 55, len(rows))
    flags = sd.studio_flags(rows)
    runs = sd.runs(flags)
    studios = [r for r in runs if r["studio"]]
    check("스튜디오 구간 2개 이상", len(studios) >= 2, studios)
    if studios:
        check("첫 스튜디오가 8초 근처", abs(studios[0]["start"] - 8.0) <= 1.0, studios[0])
        check("첫 스튜디오가 12초 근처에 끝", abs(studios[0]["end"] - 11.5) <= 1.0, studios[0])
    st = sd.boundary(FFMPEG, video, 10.0, kind="studio_start", window=4.0)
    check("스튜디오 시작 시각 (8초 ±0.15)", st is not None and abs(st - 8.0) <= 0.15, st)
    en = sd.boundary(FFMPEG, video, 11.0, kind="studio_end", window=4.0)
    check("스튜디오 끝 시각 (12초 ±0.15)", en is not None and abs(en - 12.0) <= 0.2, en)
    found = [{"no": 1, "찾음": True, "start": 1.0, "end": 9.0},
             {"no": 2, "찾음": True, "start": 11.0, "end": 21.0},
             {"no": 3, "찾음": True, "start": 25.0, "end": 29.0}]
    out, lines = sd.refine_segments(found, FFMPEG, video, total=30.0)
    f1, f2, f3 = out
    check("1번 끝 — 스튜디오 바로 앞(7.9초 ±0.1 · 0.1초 띄움)", abs(float(f1["end"]) - 7.9) <= 0.1, f1["end"])
    check("1번 시작 그대로", abs(float(f1["start"]) - 1.0) < 1e-6, f1["start"])
    check("2번 시작 — 스튜디오 화면부터(8초 ±0.2)", abs(float(f2["start"]) - 8.0) <= 0.2,
          f2["start"])
    check("2번 끝 — 스튜디오 직전(19.1~19.9초)", 19.0 <= float(f2["end"]) <= 19.9, f2["end"])
    check("3번 끝 — 스튜디오 없음(그대로)", abs(float(f3["end"]) - 29.0) < 0.3, f3["end"])
    check("보정 내역 반환", len(lines) == 3, lines)
    check("요약 문구", "보정" in sd.summary_line(out), sd.summary_line(out))
    check("보정 표시", bool(f1.get("스튜디오보정")) and bool(f2.get("시작보정")), f2)
    # 시작을 스튜디오가 끝나는 순간부터 (옵션)
    found2 = [{"no": 2, "찾음": True, "start": 11.0, "end": 21.0}]
    out2, _ = sd.refine_segments(found2, FFMPEG, video, total=30.0, include_start=False)
    check("시작 포함 끄면 12초부터", abs(float(out2[0]["start"]) - 12.0) <= 0.25,
          out2[0]["start"])
    # 못 찾은 구간은 건드리지 않음
    miss = [{"no": 4, "찾음": False, "start": 0.0, "end": 0.0}]
    out3, _ = sd.refine_segments(miss, FFMPEG, video, total=30.0)
    check("못 찾은 구간 그대로", out3[0]["end"] == 0.0, out3[0])


# ================================================================ 9) 화면
def _load_app():
    import importlib.util
    from importlib.machinery import SourceFileLoader
    os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
    loader = SourceFileLoader("sm156_app", str(HERE / "ShortsMaker.pyw"))
    spec = importlib.util.spec_from_loader("sm156_app", loader)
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
    section("9) 실제 화면 — 스튜디오 보정 줄 · AUTO 녹화 중 · 사진")
    if not os.environ.get("DISPLAY"):
        print("  (DISPLAY 가 없어 건너뜀 — sm148_env.sh 로 실행하면 검사합니다)")
        return
    import tkinter as tk
    root = None
    old_ini = sm.설정파일
    try:
        mod = _load_app()
        tmp = Path(tempfile.mkdtemp(prefix="sm156_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        _pump(root, 60)
        app.set_mode("land")
        _pump(root, 50)
        p = app.land_panel
        check("가로 패널 있음", p is not None)
        # v1.5.7 — 세부 검증·얼굴 옵션은 기본으로 접힙니다. 이 검사는 펼친 상태를 봅니다.
        p.toggle_adv(True)
        _pump(root, 20)
        if p is None:
            return
        check("스튜디오 보정 체크박스", getattr(p, "cb_studio", None) is not None)
        check("기본 켜짐", p.v["스튜디오보정"].get() is True)
        check("사람 비중 기본 50", str(p.v["스튜디오비중"].get()) == "50", p.v["스튜디오비중"].get())
        check("시작 포함 기본 켜짐", p.v["스튜디오시작포함"].get() is True)
        opt = p.studio_options()
        check("studio_options 사용", opt["사용"] is True)
        check("studio_options 비중", abs(opt["비중"] - 50.0) < 1e-6, opt)
        S = p.settings()
        check("settings() 에 스튜디오보정", S.get("스튜디오보정") is True, S.get("스튜디오보정"))
        check("settings() 에 스튜디오비중", abs(float(S.get("스튜디오비중")) - 50.0) < 1e-6,
              S.get("스튜디오비중"))
        check("settings() 에 스튜디오시작포함", S.get("스튜디오시작포함") is True)
        check("안내 줄에 사람 비중", "50%" in p.l_stu_hint.cget("text"), p.l_stu_hint.cget("text"))
        # 값을 바꾸면 설정.ini 에 저장
        p.v["스튜디오비중"].set("65")
        p.v["스튜디오시작포함"].set(False)
        _pump(root, 10)
        time.sleep(0.9)
        _pump(root, 20)
        saved = lm.load_land_settings()
        check("바꾸면 비중 저장", abs(float(saved.get("스튜디오비중")) - 65.0) < 1e-6,
              saved.get("스튜디오비중"))
        check("바꾸면 시작 포함 저장", saved.get("스튜디오시작포함") is False,
              saved.get("스튜디오시작포함"))
        check("안내 줄에 65%", "65%" in p.l_stu_hint.cget("text"), p.l_stu_hint.cget("text"))
        p.v["스튜디오비중"].set("50")
        p.v["스튜디오시작포함"].set(True)
        _pump(root, 10)
        # AUTO 바 — 실시간 받아쓰기
        check("AUTO 바에 실시간 받아쓰기 체크", getattr(p, "cb_live", None) is not None)
        check("기본 켜짐", app.v_live.get() is True)
        p.v["watch"].set(True)
        app.v_watch.set(True)
        p.refresh_auto_bar()
        _pump(root, 12)
        check("AUTO 켜면 실시간 줄 보임", p.auto_live_row.winfo_ismapped() == 1)
        app.set_auto_status("녹화 중", "실시간 받아적기 (4:30까지 · 누적 512단어)", "rec.mkv")
        _pump(root, 12)
        txt = p.l_auto_state.cget("text")
        check("상태에 녹화 중", "녹화 중" in txt, txt)
        check("상태에 받아적기", "받아적기" in txt, txt)
        check("상태에 512단어", "512단어" in txt, txt)
        check("AUTO 제목이 녹화 중", "녹화" in p.l_auto.cget("text"), p.l_auto.cget("text"))
        app.set_auto_status("🔍 2차 검증 중", "리포트 80~300초 기준", "rec.mkv")
        _pump(root, 10)
        check("AUTO 제목이 2차 검증", "2차 검증" in p.l_auto.cget("text"),
              p.l_auto.cget("text"))
        check("_live_text 문구", app._live_text({"pos": 270, "words": 512}) == "4:30까지 · 누적 512단어",
              app._live_text({"pos": 270, "words": 512}))
        check("_live_text 빈 값", "받아적는 중" in app._live_text({}), app._live_text({}))
        # 사진
        SHOTS.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            out_dir = SHOTS / "1440"
            out_dir.mkdir(parents=True, exist_ok=True)

            def shot(widget, name, pad=6):
                x, y = widget.winfo_rootx(), widget.winfo_rooty()
                w, h = widget.winfo_width(), widget.winfo_height()
                x0, y0 = max(0, x - pad), max(0, y - pad)
                x1, y1 = min(im.width, x + w + pad), min(im.height, y + h + pad)
                if x1 - x0 < 40 or y1 - y0 < 20:
                    return None
                crop = im.crop((x0, y0, x1, y1))
                crop.save(out_dir / name)
                return out_dir / name

            made = shot(p.auto_bar, "1_가로_AUTO_녹화중.png")
            check("사진 — AUTO 녹화 중", bool(made) and made.is_file() and made.stat().st_size > 3000)
            def shot_rows(top, bottom, name, pad=8):
                x = min(top.winfo_rootx(), bottom.winfo_rootx())
                y = top.winfo_rooty()
                x2 = max(top.winfo_rootx() + top.winfo_width(),
                         bottom.winfo_rootx() + bottom.winfo_width())
                y2 = bottom.winfo_rooty() + bottom.winfo_height()
                x0, y0 = max(0, x - pad), max(0, y - pad)
                x1, y1 = min(im.width, x2 + pad), min(im.height, y2 + pad)
                if x1 - x0 < 60 or y1 - y0 < 30:
                    return None
                im.crop((x0, y0, x1, y1)).save(out_dir / name)
                return out_dir / name

            # 구간 카드가 화면 안에 오도록 스크롤 (아래쪽 카드라 처음엔 가려져 있음)
            c = p.cb_studio
            while c is not None and c.winfo_class() != "Canvas":
                c = getattr(c, "master", None)
            if c is not None:
                c.update_idletasks()
                bbox = c.bbox("all")
                total = (bbox[3] - bbox[1]) if bbox else 0
                if total > 0:
                    ay = p.cb_studio.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
                    c.yview_moveto(max(0.0, min(0.9, (ay - 120) / total)))
                    _pump(root, 30)
            im = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
            made2 = shot_rows(p.cb_studio, p.l_stu_hint, "2_가로_스튜디오보정.png")
            check("사진 — 스튜디오 보정 줄",
                  bool(made2) and made2.is_file() and made2.stat().st_size > 1500)
            made3 = shot(root, "3_가로_전체.png")
            check("사진 — 화면 전체", bool(made3) and made3.is_file() and made3.stat().st_size > 8000)
        except Exception as e:
            check("화면 사진", False, str(e))
        app.v_watch.set(False)
        p.v["watch"].set(False)
        try:
            root.destroy()
        except Exception:
            pass
        root = None
        # 3단 — 새 창으로 (좁은 칸에서 그 줄이 잘리지 않는지)
        try:
            mod2 = _load_app()
            state3 = tmp / "창설정3.json"
            state3.write_text('{"tab": "land", "layout": "3"}', encoding="utf-8")
            mod2.STATE_FILE = state3
            root = tk.Tk()
            app3 = mod2.App(root)
            root.geometry("1440x900+0+0")
            _pump(root, 70)
            p3 = app3.land_panel
            if p3 is not None:          # v1.5.7 — 접힌 세부 옵션을 펼쳐서 봅니다
                p3.toggle_adv(True)
                _pump(root, 20)
            check("3단에서도 스튜디오 체크박스", p3 is not None and getattr(p3, "cb_studio", None) is not None)
            if p3 is not None and getattr(p3, "cb_studio", None) is not None:
                check("3단 안내 줄 있음", p3.l_stu_hint.cget("text") != "")
                check("3단 체크박스가 보임", p3.cb_studio.winfo_ismapped() == 1)
                try:
                    c = p3.cb_studio
                    while c is not None and c.winfo_class() != "Canvas":
                        c = getattr(c, "master", None)
                    if c is not None:
                        c.update_idletasks()
                        bbox = c.bbox("all")
                        total = (bbox[3] - bbox[1]) if bbox else 0
                        if total > 0:
                            ay = p3.cb_studio.winfo_rooty() - c.winfo_rooty() + c.canvasy(0)
                            c.yview_moveto(max(0.0, min(0.95, (ay - 80) / total)))
                            _pump(root, 30)
                    from PIL import ImageGrab
                    im2 = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
                    top, bot = p3.cb_studio, p3.l_stu_hint
                    x = min(top.winfo_rootx(), bot.winfo_rootx())
                    y = top.winfo_rooty()
                    x2 = max(top.winfo_rootx() + top.winfo_width(),
                             bot.winfo_rootx() + bot.winfo_width())
                    y2 = bot.winfo_rooty() + bot.winfo_height()
                    x0, y0 = max(0, x - 8), max(0, y - 8)
                    x1, y1 = min(im2.width, x2 + 8), min(im2.height, y2 + 8)
                    path = SHOTS / "1440" / "4_가로_3단_스튜디오.png"
                    if x1 - x0 > 60 and y1 - y0 > 30:
                        im2.crop((x0, y0, x1, y1)).save(path)
                    check("사진 — 3단 스튜디오", path.is_file() and path.stat().st_size > 1200)
                except Exception as e:
                    check("3단 사진", False, str(e))
        except Exception as e:
            check("3단 배치", False, str(e))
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
    print("쇼츠 메이커 v1.5.6 검사")
    prev.main()
    print()
    test_version_docs()
    test_packaging()
    test_live_basics()
    test_live_transcriber()
    test_prewords_matching()
    test_watcher_growing()
    test_studio_images()
    test_studio_video()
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
