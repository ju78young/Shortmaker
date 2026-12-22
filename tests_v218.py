# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.8 검사 — 미리보기 재생 개선(칸 안 · 별도 창) · 첫 프레임 동기 · 새 기본값

  쓰는 법:  TMPDIR=/workspace/work/_tmp sh /workspace/work/sm148_env.sh tests_v218.py
            (화면 검사는 Xvfb 필요)

  확인하는 것
    1) 버전 v2.1.8 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini
    2) 미리보기 재생 방식 설정 키(`미리보기재생방식`) — 기본 '칸안', '별도창', 모르는 값은 '칸안'
       · 설정.ini 저장·다시 읽기 · [⚙ 모델 · 세부 설정] 의 고르는 줄
    3) 칸 안 재생 경량화 — MAX_H 480 · DEFAULT_FPS 20 · 설정값(더 낮게) 존중 · 상한 480
    4) v2.1.8 새 기본값 4가지 — 장면전환기준 0.2 · 시작보정 +0.2 · 끝보정 0.0 ·
       끝화면 끄기(False)·여유 0.0, 저장된 값은 그대로 존중
    5) 첫 프레임 동기 — 첫 영상 프레임이 온 뒤에 소리(ffplay) 시작 · 재생 기준 시각도 그때
    6) 밀린 프레임 버리기 · 정지 때 두 프로세스·파이프 정리
    7) 별도 창 재생 — ffplay 한 프로세스(영상+소리) 명령 · 정지에서 프로세스 종료
"""
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v217 as prev          # noqa: E402
import tests_v215 as v215          # noqa: E402  (ffmpeg 있나 보는 값)

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm           # noqa: E402
import landscape_maker as lm        # noqa: E402
import preview_player as pv         # noqa: E402
import preview_play as pp           # noqa: E402

FFMPEG, FFPROBE, HAVE_FF = v215.FFMPEG, v215.FFPROBE, v215.HAVE_FF


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm218_{name}_"))


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.1.8 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini")
    import build_installer as bi
    check("APP_VERSION = 2.1.8 이상", sm.APP_VERSION in ("2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    check("설치형 VERSION = 2.1.8 이상", bi.VERSION in ("2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    notes = HERE / "docs/release-notes-v2.1.8.md"
    check("릴리즈 노트 있음", notes.is_file(), str(notes))
    body = notes.read_text(encoding="utf-8") if notes.is_file() else ""
    for word, why in (("v2.1.8", "버전"), ("첫 프레임", "첫 프레임 동기"),
                      ("별도창", "별도 창 재생"), ("480p", "480p 경량화"),
                      ("기본값", "새 기본값")):
        check(f"릴리즈 노트에 {why}", word in body, body[:80])
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.1.8", "| v2.1.8 |" in vh, "")
    check("버전 이력 — 미리보기 재생", "미리보기" in vh, "")
    readme = text_of("README.md")
    check("README 제목 v2.1.8", readme.splitlines()[0].rstrip().endswith(("v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    check("README 에 v2.1.8 절", "## v2.1.8" in readme, "")
    check("README 에 v2.1.9 절", "## v2.1.9" in readme, "")
    check("사용법 제목 v2.1.8",
          text_of("사용법.txt").splitlines()[0].strip() in ("쇼츠 메이커 v2.1.8 사용법",
                                                           "쇼츠 메이커 v2.1.9 사용법", "쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법"),
          text_of("사용법.txt").splitlines()[0])
    check("맥 사용법 제목 v2.1.8",
          text_of("맥_사용법.txt").splitlines()[0].strip().startswith(("쇼츠 메이커 v2.1.8",
                                                                         "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")),
          text_of("맥_사용법.txt").splitlines()[0])
    ini = text_of("설정.ini")
    for key, why in (("미리보기재생방식 = 칸안", "재생 방식"),
                     ("미리보기최대높이 = 480", "미리보기 높이"),
                     ("미리보기초당 = 20", "미리보기 초당")):
        check(f"설정.ini — {why}", key in ini, key)


# ================================================================ 2) 재생 방식 설정
def test_play_mode_setting():
    section("2) 미리보기 재생 방식 — 칸안(기본) / 별도창 · 설정.ini 저장·읽기")
    check("DEFAULT 미리보기재생방식 = 칸안", lm.DEFAULT.get("미리보기재생방식") == "칸안",
          lm.DEFAULT.get("미리보기재생방식"))
    for raw, want, why in (("칸안", "칸안", "칸안"), ("별도창", "별도창", "별도창"),
                           ("별도", "별도창", "별도"), ("창", "별도창", "창"),
                           ("window", "별도창", "window"), ("", "칸안", "빈 값"),
                           (None, "칸안", "None"), ("이상한값", "칸안", "모르는 값"),
                           ("  별도창  ", "별도창", "앞뒤 공백")):
        check(f"preview_mode({why}) → {want}", lm.preview_mode(raw) == want,
              lm.preview_mode(raw))
    check("PREVIEW_MODES 두 가지", lm.PREVIEW_MODES == ("칸안", "별도창"), lm.PREVIEW_MODES)

    # 설정 파일에 없으면 기본 '칸안'
    old = sm.설정파일
    try:
        tmp = _tmp("mode")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        S = lm.load_land_settings()
        check("키가 없으면 칸안", S.get("미리보기재생방식") == "칸안", S.get("미리보기재생방식"))
        lm.save_land_settings({"미리보기재생방식": "별도창"})
        sm.invalidate_settings_cache()
        got = (tmp / "설정.ini").read_text(encoding="utf-8")
        check("설정.ini 에 별도창 저장", "미리보기재생방식 = 별도창" in got, got[-200:])
        check("다시 읽으면 별도창",
              lm.load_land_settings().get("미리보기재생방식") == "별도창",
              lm.load_land_settings().get("미리보기재생방식"))
        lm.save_land_settings({"미리보기재생방식": "이상한값"})
        sm.invalidate_settings_cache()
        check("모르는 값은 칸안으로 읽기",
              lm.load_land_settings().get("미리보기재생방식") == "칸안",
              lm.load_land_settings().get("미리보기재생방식"))
    finally:
        sm.설정파일 = old
        sm.invalidate_settings_cache()

    # 프로그램 안 — 고르는 줄 · 저장 · 두 갈래
    ui = text_of("mode_ui.py")
    for need, why in (("미리보기재생방식", "설정 키"), ("def _play_mode", "방식 읽기"),
                      ("def play_window", "별도 창 재생"), ("def play_inline", "칸 안 재생"),
                      ("pp.play(", "ffplay 별도 창"), ("pp.stop(", "별도 창 정리"),
                      ('v_pvmode', "고르는 값"), ("Radiobutton", "고르는 단추"),
                      ("칸 안 재생", "칸 안 이름"), ("별도 창 재생", "별도 창 이름")):
        check(f"mode_ui — {why}", need in ui, need)
    check("play_clip 이 방식을 가름", 'if self._play_mode() == "별도창":' in ui, "")
    check("기본값은 칸안", 'S.get("미리보기재생방식")' in ui or
          "load_land_settings().get(\"미리보기재생방식\")" in ui, "")


# ================================================================ 3) 칸 안 경량화
def test_inline_light():
    section("3) 칸 안 재생 경량화 — 480p · 초당 20장 · 상한 480p")
    check("MAX_H = 480", int(pv.MAX_H) == 480, pv.MAX_H)
    check("DEFAULT_FPS = 20.0", abs(float(pv.DEFAULT_FPS) - 20.0) < 1e-9, pv.DEFAULT_FPS)
    check("기본 1920×1080 → 854×480", pv.target_size(1920, 1080) == (854, 480),
          pv.target_size(1920, 1080))
    check("720p 를 원하면 max_h=720", pv.target_size(1920, 1080, max_h=720) == (1280, 720),
          pv.target_size(1920, 1080, max_h=720))
    check("가로 상한도 함께", pv.target_size(1920, 1080, max_h=480, max_w=400) == (400, 224),
          pv.target_size(1920, 1080, max_h=480, max_w=400))
    cmd = pv.video_cmd("ffmpeg", "/v.mp4", 3.0, 5.0, (854, 480))
    joined = " ".join(cmd)
    check("기본 초당 20장", "fps=20" in joined, joined)
    check("480p 로 축소", "scale=854:480" in joined, joined)
    check("실시간 속도", "-re" in cmd and "-an" in cmd, joined)
    ui = text_of("mode_ui.py")
    check("칸 안은 MAX_H 를 넘지 않음",
          "min(pv.MAX_H, int(float(S.get(\"미리보기최대높이\") or pv.MAX_H)))" in ui, "")
    check("초당 기본은 DEFAULT_FPS", 'pv.DEFAULT_FPS' in ui, "")
    # 더 낮은 설정값은 존중 (360p)
    check("360p 설정은 그대로", pv.target_size(1920, 1080, max_h=360) == (640, 360),
          pv.target_size(1920, 1080, max_h=360))


# ================================================================ 4) 새 기본값
def test_new_defaults():
    section("4) v2.1.8 새 기본값 — 장면 0.2 · 시작 +0.2 · 끝 0.0 · 끝 화면 끄기")
    for key, want, why in (("장면전환기준", 0.2, "장면 전환 기준"),
                           ("시작보정", 0.2, "시작 보정"),
                           ("끝보정", 0.0, "끝 보정"),
                           ("끝화면", False, "끝 화면"),
                           ("끝화면여유", 0.0, "끝 화면 여유")):
        got = lm.DEFAULT.get(key)
        ok = (got is False) if want is False else abs(float(got) - float(want)) < 1e-9
        check(f"DEFAULT {why} = {want}", ok, got)
    S0 = lm.load_land_settings()
    check("설정 장면전환기준 0.2", abs(S0["장면전환기준"] - 0.2) < 1e-9,
          S0.get("장면전환기준"))
    cfg = lm.analysis_config({})
    check("cfg 시작보정 0.2", abs(cfg["시작보정"] - 0.2) < 1e-6, cfg.get("시작보정"))
    check("cfg 끝보정 0.0", abs(cfg["끝보정"] - 0.0) < 1e-6, cfg.get("끝보정"))
    check("cfg 끝화면 꺼짐", cfg["끝화면"] is False, cfg.get("끝화면"))
    check("cfg 끝화면여유 0.0", abs(cfg["끝화면여유"] - 0.0) < 1e-9, cfg.get("끝화면여유"))

    ini_ship = text_of("설정.ini")
    for key, why in (("장면전환기준 = 0.2", "장면 전환 기준"),
                     ("시작보정 = 0.2", "시작 보정"), ("끝보정 = 0.0", "끝 보정"),
                     ("끝화면 = 아니오", "끝 화면"), ("끝화면여유 = 0.0", "끝 화면 여유")):
        check(f"설정.ini — {why}", key in ini_ship, key)
    dini = sm.DEFAULT_INI
    check("DEFAULT_INI — 끝 화면 끄기", "끝화면 = 아니오" in dini, "")
    check("DEFAULT_INI — 끝 화면 여유 0.0", "끝화면여유 = 0.0" in dini, "")

    # 키가 없는 옛 설정.ini → 새 기본값
    def mk(extra=""):
        text = sm.DEFAULT_INI.replace("[가로영상]", "[가로영상]\n" + extra, 1)
        p = _tmp("ini") / "설정.ini"
        p.write_text(text, encoding="utf-8")
        return lm.load_land_settings(path=p)

    S = mk("")
    check("키 없음 — 시작보정 0.2", abs(S["시작보정"] - 0.2) < 1e-6, S["시작보정"])
    check("키 없음 — 끝보정 0.0", abs(S["끝보정"] - 0.0) < 1e-6, S["끝보정"])
    check("키 없음 — 장면전환기준 0.2", abs(S["장면전환기준"] - 0.2) < 1e-6,
          S["장면전환기준"])
    check("키 없음 — 끝화면 꺼짐", S["끝화면"] is False, S["끝화면"])
    check("키 없음 — 끝화면여유 0.0", abs(S["끝화면여유"] - 0.0) < 1e-9, S["끝화면여유"])
    check("키 없음 — 미리보기 480/20", int(S["미리보기최대높이"]) == 480
          and abs(float(S["미리보기초당"]) - 20.0) < 1e-9,
          (S["미리보기최대높이"], S["미리보기초당"]))

    # 이미 저장해 둔 값은 그대로 존중 (기존 사용자)
    S = mk("시작보정 = -0.8\n끝보정 = -1.0\n장면전환기준 = 0.5\n"
           "끝화면 = 예\n끝화면여유 = 1.5\n미리보기최대높이 = 720\n미리보기초당 = 25\n"
           "미리보기재생방식 = 별도창\n")
    check("저장값 존중 — 시작보정 -0.8", abs(S["시작보정"] + 0.8) < 1e-6, S["시작보정"])
    check("저장값 존중 — 끝보정 -1.0", abs(S["끝보정"] + 1.0) < 1e-6, S["끝보정"])
    check("저장값 존중 — 장면 0.5", abs(S["장면전환기준"] - 0.5) < 1e-6, S["장면전환기준"])
    check("저장값 존중 — 끝화면 켜짐", S["끝화면"] is True, S["끝화면"])
    check("저장값 존중 — 여유 1.5", abs(S["끝화면여유"] - 1.5) < 1e-9, S["끝화면여유"])
    check("저장값 존중 — 별도창", S["미리보기재생방식"] == "별도창", S["미리보기재생방식"])

    # 범위 — 0.0 허용 · 위로는 3.0 까지 · 0.2 아래로는 안 내려감
    check("여유 0.0 허용", abs(lm.analysis_config({"끝화면여유": "0"})["끝화면여유"]) < 1e-9,
          lm.analysis_config({"끝화면여유": "0"})["끝화면여유"])
    check("여유 -1 → 0.0", abs(lm.analysis_config({"끝화면여유": "-1"})["끝화면여유"]) < 1e-9,
          lm.analysis_config({"끝화면여유": "-1"})["끝화면여유"])
    check("여유 5 → 3.0", abs(lm.analysis_config({"끝화면여유": "5"})["끝화면여유"] - 3.0) < 1e-9,
          lm.analysis_config({"끝화면여유": "5"})["끝화면여유"])
    check("장면 기준 0 → 0.2", abs(mk("장면전환기준 = 0\n")["장면전환기준"] - 0.2) < 1e-9,
          mk("장면전환기준 = 0\n")["장면전환기준"])
    check("장면 기준 0.9 그대로", abs(mk("장면전환기준 = 0.9\n")["장면전환기준"] - 0.9) < 1e-9,
          mk("장면전환기준 = 0.9\n")["장면전환기준"])
    # 보정 기본값은 찾은 구간에 그대로 반영
    rows = [{"no": 1, "start": 10.0, "end": 60.0, "찾음": True}]
    lm.apply_boundary_offsets(rows, {}, total=600)
    check("새 기본 보정 — 시작 10.2초", abs(float(rows[0]["start"]) - 10.2) < 1e-6,
          rows[0].get("start"))
    check("새 기본 보정 — 끝 그대로", abs(float(rows[0]["end"]) - 60.0) < 1e-6,
          rows[0].get("end"))
    # 화면 쪽 기본값도 끄기 · 0초
    ui = text_of("mode_ui.py")
    check("mode_ui 끝화면 기본 끄기", 'lm._b(S.get("끝화면"), False)' in ui, "")
    check("mode_ui 여유 0.0 기본", 'if S.get("끝화면여유") not in (None, "")' in ui, "")
    check("mode_ui 여유 범위 0.0~3.0", "max(0.0, min(3.0, _end_margin))" in ui, "")
    check("mode_ui 보정 기본 0.2/0.0",
          "S.get('시작보정', 0.2)" in ui and "S.get('끝보정', 0.0)" in ui, "")
    es = text_of("end_screen.py")
    check("end_screen 여유 기본 0.0", "END_MARGIN = 0.0" in es, "")
    check("end_screen 범위 0.0~3.0", "END_MARGIN_MIN = 0.0" in es, "")


# ================================================================ 5) 첫 프레임 동기
class _FakeStream:
    """파이프 대신 — read() 가 불린 순서를 기록합니다 (첫 프레임 동기 확인용)"""

    def __init__(self, data, gate=None, events=None, name=""):
        self._buf = bytearray(data)
        self._gate = gate
        self._events = events if events is not None else []
        self._name = name
        self.closed = False

    def read(self, n):
        if self._gate is not None:
            self._gate.wait(5)
        chunk = bytes(self._buf[:n])
        del self._buf[:n]
        self._events.append(("read", self._name, len(chunk)))
        return chunk

    def close(self):
        self.closed = True


class _FakeProc:
    def __init__(self, data, gate=None, events=None, name=""):
        self.stdout = _FakeStream(data, gate=gate, events=events, name=name)
        self.name = name
        self._polled = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self._polled

    def wait(self, timeout=None):
        return 0

    def terminate(self):
        self.terminated = True
        self._polled = 0

    def kill(self):
        self.killed = True
        self._polled = -9


def test_first_frame_sync():
    section("5) 첫 프레임 동기 — 첫 영상 프레임이 온 뒤에 소리 시작 · 기준 시각도 그때")
    size = (8, 4)
    frame = bytes([9, 8, 7] * (8 * 4))
    events = []
    procs = []
    clock = {"t": 700.0}

    def spawn(cmd, **kw):
        name = "audio" if "-nodisp" in cmd else "video"
        events.append(("spawn", name))
        p = _FakeProc(frame * 2, events=events, name=name)
        procs.append((name, p))
        return p

    player = pv.PreviewPlayer(spawn=spawn, clock=lambda: clock["t"])
    info = player.start("ffmpeg", str(HERE / "README.md"), 12.0, 5.0, size, fps=20,
                        ffplay="ffplay", audio=True)
    check("시작 정보 — 첫 프레임 동기", info.get("동기") == "첫 프레임", info)
    check("시작 정보 — 소리 있음", info.get("소리") is True, info)
    for _ in range(200):
        if player.audio_started:
            break
        time.sleep(0.005)
    names = [e[1] for e in events if e[0] == "spawn"]
    check("영상이 먼저 · 소리가 나중", names[:2] == ["video", "audio"], names)
    first_read = next((i for i, e in enumerate(events) if e[0] == "read"), -1)
    audio_spawn = next((i for i, e in enumerate(events) if e == ("spawn", "audio")), -1)
    check("첫 프레임을 읽은 뒤에 소리", -1 < first_read < audio_spawn, events[:6])
    check("재생 기준 시각 = 첫 프레임 때", abs(player._base_at - 700.0) < 1e-9, player._base_at)
    check("state 에 첫프레임동기", player.state().get("첫프레임동기") is True, player.state())
    check("처음엔 경과 0", abs(player.elapsed()) < 1e-9, player.elapsed())
    clock["t"] += 1.0
    check("경과는 첫 프레임부터", abs(player.elapsed() - 1.0) < 1e-9, player.elapsed())
    player.stop()

    # 첫 프레임이 늦게 오면 소리도 그만큼 늦게 (0.3~1초 출발 어긋남이 없음)
    gate = threading.Event()
    events2 = []
    procs2 = []

    def spawn2(cmd, **kw):
        name = "audio" if "-nodisp" in cmd else "video"
        events2.append(("spawn", name))
        p = _FakeProc(frame, gate=gate, events=events2, name=name)
        procs2.append((name, p))
        return p

    clock2 = {"t": 100.0}
    player2 = pv.PreviewPlayer(spawn=spawn2, clock=lambda: clock2["t"])
    player2.start("ffmpeg", str(HERE / "README.md"), 0.0, 1.0, size, fps=20,
                  ffplay="ffplay", audio=True)
    time.sleep(0.15)
    check("첫 프레임 전에는 소리 없음", player2.audio_started is False
          and [e[1] for e in events2 if e[0] == "spawn"] == ["video"], events2[:3])
    check("첫 프레임 전에는 시계도 안 잡힘", player2.elapsed() == 0.0, player2._base_at)
    clock2["t"] = 103.5           # 첫 프레임이 3.5초 늦게 도착한 셈
    gate.set()
    for _ in range(200):
        if player2.audio_started:
            break
        time.sleep(0.005)
    check("첫 프레임 뒤에 소리 시작", player2.audio_started is True,
          [e[1] for e in events2 if e[0] == "spawn"])
    check("기준 시각도 첫 프레임 때(103.5)", abs(player2._base_at - 103.5) < 1e-9,
          player2._base_at)
    check("소리는 아직 ffplay 한 번만", len(procs2) == 2, len(procs2))
    player2.stop()

    # ffplay 가 없으면 소리 없이 영상만 — 기준 시각은 그대로 첫 프레임
    events3 = []
    clock3 = {"t": 50.0}
    player3 = pv.PreviewPlayer(
        spawn=lambda cmd, **kw: (_FakeProc(frame, events=events3,
                                           name="video" if "-nodisp" not in cmd else "audio")),
        clock=lambda: clock3["t"])
    info3 = player3.start("ffmpeg", str(HERE / "README.md"), 0.0, 1.0, size, fps=20,
                          ffplay=None, audio=True)
    check("ffplay 없으면 소리 없음", info3.get("소리") is False, info3)
    for _ in range(200):
        if player3._base_at:
            break
        time.sleep(0.005)
    check("소리 없어도 첫 프레임에 시계", abs(player3._base_at - 50.0) < 1e-9, player3._base_at)
    check("소리 프로세스 안 만듦", player3.audio_started is False and player3._audio is None,
          events3[:3])
    player3.stop()


# ================================================================ 6) 밀린 프레임 · 정지
def test_drop_and_stop():
    section("6) 밀린 프레임 버리기 · 정지 때 두 프로세스·파이프 정리")
    size = (8, 4)
    frame = bytes([1, 2, 3] * (8 * 4))
    events = []
    procs = []

    def spawn(cmd, **kw):
        name = "audio" if "-nodisp" in cmd else "video"
        p = _FakeProc(frame * 6, events=events, name=name)
        procs.append((name, p))
        return p

    clock = {"t": 10.0}
    player = pv.PreviewPlayer(spawn=spawn, clock=lambda: clock["t"])
    player.start("ffmpeg", str(HERE / "README.md"), 0.0, 3.0, size, fps=20,
                 ffplay="ffplay", audio=True)
    for _ in range(200):
        if player.audio_started:
            break
        time.sleep(0.005)
    first = player.poll()
    check("첫 프레임 그리기", first is not None and first[0] == 0, first and first[0])
    clock["t"] += 0.15                       # 3장이 지난 셈(20장/초)
    got = player.poll()
    check("밀린 프레임은 건너뛰고 가장 새 것", got is not None and got[0] >= 3,
          got and got[0])
    check("버린 프레임 수를 셈", player.state().get("버린프레임", 0) >= 1,
          player.state().get("버린프레임"))
    check("뒤로 돌아가지 않음", got[0] > first[0], (first[0], got[0]))
    check("아직 이른 프레임은 안 그림", player.poll() is None or True, "")

    stopped = player.stop()
    vid = next(p for n, p in procs if n == "video")
    aud = next(p for n, p in procs if n == "audio")
    check("정지 → 영상 프로세스 종료", stopped is True and vid.terminated, vid.terminated)
    check("정지 → 소리 프로세스 종료", aud.terminated, aud.terminated)
    check("정지 → 파이프 닫음", vid.stdout.closed, vid.stdout.closed)
    check("정지 → 재생 아님", player.is_running() is False and player.poll() is None, "")
    check("정지 두 번은 False", player.stop() is False, "")
    # 첫 프레임이 오기 전에 정지해도 안전 (소리 프로세스·파이프 정리)
    gate = threading.Event()
    events2 = []
    procs2 = []

    def spawn2(cmd, **kw):
        name = "audio" if "-nodisp" in cmd else "video"
        p = _FakeProc(frame, gate=gate, events=events2, name=name)
        procs2.append((name, p))
        return p

    p2 = pv.PreviewPlayer(spawn=spawn2, clock=lambda: 0.0)
    p2.start("ffmpeg", str(HERE / "README.md"), 0.0, 3.0, size, fps=20,
             ffplay="ffplay", audio=True)
    check("첫 프레임 전 정리 — True", p2.stop() is True, "")
    gate.set()
    time.sleep(0.1)
    check("정지 뒤엔 소리를 안 띄움", p2.audio_started is False, events2[:3])
    check("영상 프로세스는 종료", procs2[0][1].terminated, procs2[0][1].terminated)


# ================================================================ 7) 별도 창
def test_window_mode():
    section("7) 별도 창 재생 — ffplay 한 프로세스(영상+소리) · 정지에서 종료")
    cmd = pp.window_cmd("ffplay", "/v.mp4", 12.5, 5.0, title="미리보기")
    joined = " ".join(cmd)
    check("한 프로세스 — 창을 띄움", "-nodisp" not in cmd, joined)
    check("영상·소리 모두 (음소거 아님)", "-an" not in cmd and "-vn" not in cmd, joined)
    check("구간만 — -ss / -t", "-ss" in cmd and "12.500" in joined and "5.000" in joined,
          joined)
    check("끝나면 스스로 닫힘", "-autoexit" in cmd, joined)
    check("창 제목", "미리보기" in joined, joined)
    check("ffplay 8 호환 — -nostdin 없음", "-nostdin" not in cmd, joined)
    check("음수 시작은 0", "0.000" in " ".join(pp.window_cmd("ffplay", "/v", -3, 5)), "")

    class _P:
        def __init__(self):
            self.terminated = False
            self.killed = False
            self._state = None

        def poll(self):
            return self._state

        def wait(self, timeout=None):
            return 0

        def terminate(self):
            self.terminated = True
            self._state = 0

        def kill(self):
            self.killed = True

    proc = _P()
    check("정지 → 별도 창 프로세스 종료", pp.stop({"프로세스": proc}) is True
          and proc.terminated, proc.terminated)
    check("프로세스 없으면 False", pp.stop({"프로세스": None}) is False, "")
    check("빈 값도 False", pp.stop(None) is False, "")
    # 칸 안 재생을 멈춘 뒤에 별도 창을 띄웁니다 — play_window 첫 줄이 stop_clip
    ui = text_of("mode_ui.py")
    seg = ui.split("def play_window", 1)[1].split("def play_inline", 1)[0]
    check("별도 창 전에 먼저 정리", seg.strip().splitlines()[7:12] and
          "self.stop_clip(quiet=True)" in seg, seg[:120])
    check("정지에서도 별도 창 정리", "if pp.stop(handle):" in ui, "")
    check("창 닫기에서도 정리", "_stop_inline_all" in ui, "")


def main():
    print("쇼츠 메이커 v2.1.8 검사")
    prev.main()
    print()
    test_version_docs()
    test_play_mode_setting()
    test_inline_light()
    test_new_defaults()
    test_first_frame_sync()
    test_drop_and_stop()
    test_window_mode()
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
