# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.1.5 검사 — 체크 찾기 · TransNetV2 · 큐시트 번호 · 앱 안 재생 · 얼굴/끝 화면 뽑기

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v215.py    (화면 검사는 Xvfb 필요)

  확인하는 것
    1) 버전 v2.1.5 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini
    2) 얼굴 시작 0.8초 앞당김 — 장면 전환으로 잡은 시작은 그대로, 앞 끝+0.1초 한계, 0=끔
    3) 상단 찾기 체크박스 2개 — 둘 다=복합 판단, 하나=그 방식, 둘 다 끄면 마지막 하나 유지
    4) [⚙ 모델 · 세부 설정] 창 — 모델 상태·받기 단추·세부 값 저장
    5) TransNetV2 — 출력 두 개 구분 · 창 나누기 · 임계값 넘는 프레임(+1) · 모델 없으면 폴백
    6) 큐시트 — 번호 해석(3,5,6,7 · 3-5) · 누적/소요 → 예상 시간대 · XML 두 모양 ·
       예상 시간대만 훑는 reports_from_windows(범위·제목·겹침 없음·시작 앞당김)
    7) 앱 안 미리보기 — 720p 크기 계산 · 명령 · 프레임 받기 · 정지·자원 해제
    8) 영상에서 얼굴·끝 화면 뽑기 — 수어 자리 가림 · 작은 얼굴 제외 · 인물 묶기 · 저장 · 등록
    9) 버튼 잘림(반응형)과 3단 경계선 여백(SASH_GAP)
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v214 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm           # noqa: E402
import face_anchor as fa            # noqa: E402
import landscape_maker as lm        # noqa: E402
import newsdesk_sync as nd          # noqa: E402
import transnet as tn               # noqa: E402
import preview_player as pp         # noqa: E402
import face_extract as fx           # noqa: E402

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
HAVE_FF = bool(subprocess.run(["sh", "-c", "command -v ffmpeg"],
                              capture_output=True).stdout)


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    d = Path(tempfile.mkdtemp(prefix=f"sm215_{name}_"))
    return d


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.1.5 기록 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 설정.ini")
    import build_installer as bi
    ver = sm.APP_VERSION
    check("APP_VERSION = 빌드 버전", ver == bi.VERSION, (ver, bi.VERSION))
    check("APP_VERSION 2.1.5 이상", tuple(int(x) for x in ver.split(".")) >= (2, 1, 5), ver)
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
    check("버전 이력 — TransNetV2", "TransNetV2" in vh)
    readme = text_of("README.md")
    check("README 제목 = 현재 버전", readme.splitlines()[0].rstrip().endswith(f"v{ver}"),
          readme.splitlines()[0])
    check("README v2.1.5 절 그대로", "## v2.1.5" in readme)
    usage = text_of("사용법.txt")
    check("사용법 제목 = 현재 버전", usage.splitlines()[0].strip() == f"쇼츠 메이커 v{ver} 사용법",
          usage.splitlines()[0])
    check("맥_사용법 제목 = 현재 버전",
          text_of("맥_사용법.txt").splitlines()[0].strip().startswith(f"쇼츠 메이커 v{ver}"))
    ini = text_of("설정.ini")
    for key, why in (("장면전환모델 = TransNetV2", "장면 전환 모델"),
                     ("미리보기최대높이 = 480", "미리보기 높이"),   # v2.1.8 기본 480p
                     ("미리보기초당 = 20", "미리보기 초당")):      # v2.1.8 기본 20장
        check(f"설정.ini — {why}", key in ini, key)
    check("설정.ini — 시작·끝 보정(v2.1.8 기본 0.2/0.0)",
          ("시작보정 = 0.2" in ini) and ("끝보정 = 0.0" in ini), ini[:0])


# ================================================================ 2) 시작 앞당김
def test_start_lead():
    section("2) 얼굴 시작 0.8초 앞당김 — v2.1.6 부터 모든 구간에 한 번(시작정밀 무관)")
    check("START_LEAD 0.8", abs(fa.START_LEAD - 0.8) < 1e-9, fa.START_LEAD)
    cfg = lm.analysis_config(lm.DEFAULT)
    check("기본 앞당김 0.8초", abs(cfg["얼굴시작앞당김"] - 0.8) < 1e-6, cfg.get("얼굴시작앞당김"))
    reps = [{"no": 1, "start": 25.0, "end": 100.0, "길이": 75.0},
            {"no": 2, "start": 120.0, "end": 200.0, "길이": 80.0, "시작정밀": True},
            {"no": 3, "start": 200.5, "end": 260.0, "길이": 59.5}]
    lines = fa.apply_start_lead(reps, 0.8)
    check("1번 시작 24.2", abs(reps[0]["start"] - 24.2) < 1e-6, reps[0])
    check("1번 길이 다시 계산", abs(reps[0]["길이"] - 75.8) < 1e-6, reps[0])
    # v2.1.6 — 사용자가 정한 보정은 '시작정밀'과 무관하게 모든 구간에 똑같이 적용됩니다
    check("장면 전환으로 잡은 2번도 함께", abs(reps[1]["start"] - 119.2) < 1e-6, reps[1])
    check("앞 끝(200.0)+0.1초보다 앞으로 안 감",
          reps[2]["start"] >= 200.0 + fa.MIN_GAP - 1e-6, reps[2])
    check("보정 기록", abs(float(reps[0].get("시작보정") or 0) + 0.8) < 1e-6,
          reps[0].get("시작보정"))
    check("설명 줄 남김", any("시작 보정" in x for x in lines), lines)
    reps = [{"no": 1, "start": 10.0, "end": 100.0}, {"no": 2, "start": 100.5, "end": 160.0}]
    fa.apply_start_lead(reps, 0.8)
    check("겹침 0 — 앞 끝+0.1초까지만", abs(reps[1]["start"] - 100.1) < 1e-6, reps[1])
    reps = [{"no": 1, "start": 25.0, "end": 100.0}]
    fa.apply_start_lead(reps, 0.0)
    check("0초면 끔", reps[0]["start"] == 25.0, reps[0])
    found = [{"no": 1, "찾음": True, "start": 30.0, "end": 90.0,
              "얼굴보정": ["시작 28.00 → 30.00초(얼굴이 나오는 순간)"]},
             {"no": 2, "찾음": True, "start": 100.0, "end": 150.0}]
    fa.apply_start_lead(found, 0.8,
                        only=lambda f: any("시작" in m for m in (f.get("얼굴보정") or [])))
    check("얼굴로 옮긴 시작만 앞당김",
          abs(found[0]["start"] - 29.2) < 1e-6 and found[1]["start"] == 100.0, found)
    srcf = text_of("face_anchor.py")
    check("기사 모드에 lead 연결", "engine=None, lead=None" in srcf)
    check("얼굴 단독에 시작정밀", "시작정밀" in srcf and "r[\"시작정밀\"] = True" in srcf)
    src = text_of("landscape_maker.py")
    check("find_articles 가 lead 를 넘김", "engine=face_engine, lead=cfg[\"얼굴시작앞당김\"]" in src)
    check("analysis_config 에 얼굴시작앞당김", "\"얼굴시작앞당김\": num(" in src)


# ================================================================ 3) TransNetV2
class _FakeInput:
    name = "input"


class _FakeSession:
    """onnxruntime 세션 흉내 — 정해진 확률 두 줄을 돌려줍니다"""

    def __init__(self, single, many):
        import numpy as np
        self.single = np.asarray(single, dtype="float32").reshape(1, -1, 1)
        self.many = np.asarray(many, dtype="float32").reshape(1, -1, 1)
        self.calls = 0

    def get_inputs(self):
        return [_FakeInput()]

    def run(self, _out, feed):
        self.calls += 1
        n = int(feed["input"].shape[1])
        return [self.single[:, :n, :], self.many[:, :n, :]]


def test_transnet():
    section("3) TransNetV2 — 48×27 · 창 나누기 · 경계(+1 프레임) · 안전 폴백")
    import numpy as np
    st = tn.model_state(_tmp("tn_none"))
    check("모델 없음 표시", st["있음"] is False and st["사용가능"] is False, st)
    check("받을 주소", st["주소"].startswith("https://huggingface.co/"), st["주소"])
    check("모델 폴더 이름", tn.MODEL_DIR_NAME == "transnet_models", tn.MODEL_DIR_NAME)
    check("입력 크기 48×27", (tn.W, tn.H) == (48, 27), (tn.W, tn.H))
    empty = _tmp("tn_cuts")
    check("모델 없으면 cuts 빈 목록", tn.cuts(FFMPEG, "/no/such.mp4", 0, 2, base=empty) == [])
    called = {"n": 0}

    def fb(a, b):
        called["n"] += 1
        return [3.0]
    check("scene_cuts 폴백", tn.scene_cuts(FFMPEG, "/no/such.mp4", 0, 2, base=empty,
                                           fallback=fb) == [3.0] and called["n"] == 1)

    # 100장 창 — 값은 0~255 그대로(모델이 /255)
    frames = np.zeros((100, tn.H, tn.W, 3), dtype="uint8")
    frames[49] = 200
    single = np.zeros(100, dtype="float32")
    many = np.zeros(100, dtype="float32")
    single[49] = 0.99
    many[48:51] = 0.9
    sess = _FakeSession(single, many)
    probs = tn.probs_from_frames(frames, session=sess)
    check("창 100장 · 한 번 추론", len(probs) == 100 and sess.calls == 1, (len(probs), sess.calls))
    check("many-hot 도 반영", float(probs.max()) >= 0.99, float(probs.max()))
    times = tn.boundary_times(probs, fps=25.0, t0=10.0, threshold=0.5)
    check("경계 = 바뀐 장면 첫 프레임(49+1)", times == [12.0], times)
    # 확률이 1~10장에 퍼진 디졸브 — 한 번만 셉니다
    many2 = np.zeros(100, dtype="float32")
    many2[1:12] = 0.8
    times = tn.boundary_times(many2, fps=25.0, t0=0.0)
    check("이어진 전환은 한 번만", len(times) == 1, times)
    # 250장 — 50장씩 옮기며 창 세 번
    long_frames = np.zeros((250, tn.H, tn.W, 3), dtype="uint8")
    sess2 = _FakeSession(np.zeros(250), np.zeros(250))
    probs = tn.probs_from_frames(long_frames, session=sess2)
    check("250장 — 창 여러 번", sess2.calls >= 3 and len(probs) == 250,
          (sess2.calls, len(probs)))
    check("모든 프레임 확률 채움", bool((probs >= 0).all()) and float(probs.max()) == 0.0)
    # 출력 이름이 숫자(534·535)여도 모양·퍼짐으로 단일/전환을 구분
    a = np.zeros(100, dtype="float32")
    a[30] = 1.0
    b = np.zeros(100, dtype="float32")
    b[28:33] = 0.9
    s1, m1 = tn._pick_outputs([a.reshape(1, -1, 1), b.reshape(1, -1, 1)])
    import numpy as _np
    check("단일/전환 출력 구분", abs(float(_np.max(s1)) - 1.0) < 1e-6 and abs(float(_np.max(m1)) - 0.9) < 1e-6,
          (float(_np.max(s1)), float(_np.max(m1))))
    # 실제 ffmpeg 로 프레임 읽기(있을 때만)
    if HAVE_FF:
        d = _tmp("tn_video")
        vid = d / "cut.mp4"
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=red:s=160x90:r=25:d=2",
                        "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=25:d=2",
                        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0",
                        "-pix_fmt", "yuv420p", str(vid)], check=False)
        fr = tn.read_frames(FFMPEG, vid, 0.0, 4.0)
        check("48×27 로 읽기", tuple(fr.shape[1:]) == (tn.H, tn.W, 3) and len(fr) >= 90,
              fr.shape)
        sess3 = _FakeSession(np.zeros(100), np.zeros(100))
        got = np.zeros(100, dtype="float32")
        got[40] = 0.9
        sess3 = _FakeSession(got, got)
        times = tn.cuts(FFMPEG, vid, 0.0, 4.0, session=sess3)
        check("세션을 주면 모델 없이도 추론", times == [round(41 / 25.0, 3)], times)
    # 앵커 경계에서 TransNetV2 를 먼저 쓰는지
    src = text_of("face_anchor.py")
    check("얼굴 경계 — transnet 먼저", "import transnet as tn" in src and "tn.scene_cuts(" in src)
    lsrc = text_of("landscape_maker.py")
    check("기사 경계 — transnet 보강", "import transnet as tn" in lsrc and "tn.available()" in lsrc)


# ================================================================ 4) 미리보기 재생
class _FakeProc:
    def __init__(self, frames, size, delay=0.0):
        import io
        data = b"".join(frames)
        self.stdout = io.BytesIO(data)
        self._polled = None
        self.terminated = False
        self.killed = False
        self.delay = delay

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


def test_preview_player():
    section("4) 앱 안 미리보기 — 크기 · 프레임 · 정지·자원 해제")
    # v2.1.8 — 기본 상한은 480p, 720p 는 설정으로 고를 때
    check("1920×1080 → 854×480 (기본)", pp.target_size(1920, 1080) == (854, 480),
          pp.target_size(1920, 1080))
    check("1920×1080 → 1280×720 (max_h=720)",
          pp.target_size(1920, 1080, max_h=720) == (1280, 720),
          pp.target_size(1920, 1080, max_h=720))
    check("세로 영상은 높이 720 (max_h=720)",
          pp.target_size(1080, 1920, max_h=720) == (404, 720),
          pp.target_size(1080, 1920, max_h=720))
    check("작은 영상은 그대로", pp.target_size(640, 360) == (640, 360), pp.target_size(640, 360))
    check("표시 칸보다 크지 않게", pp.target_size(1920, 1080, max_h=720, max_w=900)
          == (900, 506), pp.target_size(1920, 1080, max_h=720, max_w=900))
    cmd = pp.video_cmd(FFMPEG, "/v.mp4", 12.5, 5.0, (1280, 720), fps=25)
    joined = " ".join(cmd)
    check("실시간(-re)·축소·fps", "-re" in cmd and "scale=1280:720" in joined
          and "fps=25" in joined, joined)
    check("시작·길이", "12.500" in joined and "5.000" in joined, joined)
    check("소리 명령 — 창 없이", pp.audio_cmd("ffplay", "/v.mp4", 12.5, 5.0)[:5]
          == ["ffplay", "-hide_banner", "-loglevel", "error", "-nodisp"])
    check("끝나면 스스로 종료", "-autoexit" in pp.audio_cmd("ffplay", "/v.mp4", 0, 1))
    check("경과 → 프레임", pp.frame_index(1.0, 25) == 25, pp.frame_index(1.0, 25))
    check("너무 앞선 프레임은 기다림", pp.should_show(50, 0.2, 25) is False)
    check("지난 프레임은 바로 그림", pp.should_show(5, 1.0, 25) is True)

    size = (8, 4)
    frame = bytes([10, 20, 30] * (8 * 4))
    procs = []

    def spawn(cmd, **kw):
        p = _FakeProc([frame, frame, frame], size)
        procs.append(p)
        return p

    clock = {"t": 100.0}
    player = pp.PreviewPlayer(spawn=spawn, clock=lambda: clock["t"])
    info = player.start(FFMPEG, str(HERE / "README.md"), 0.0, 1.0, size, fps=25,
                        ffplay=None, audio=False)
    check("재생 시작 — 앱 안", info["방법"] == "앱 안 재생", info)
    time.sleep(0.2)
    got = player.poll()
    check("프레임 받기", got is not None and len(got[1]) == 8 * 4 * 3, got and len(got[1]))
    img = pp.frame_image(got[1], size) if got else None
    check("PIL 그림 만들기", img is not None and img.size == size, img and img.size)
    clock["t"] += 0.5
    n2 = player.poll()
    check("다음 프레임", n2 is not None and n2[0] > (got[0] if got else -1), n2)
    check("정지 → 프로세스 종료", player.stop() is True and procs[0].terminated, procs[0].terminated)
    check("정지 뒤 재생 아님", player.is_running() is False)
    check("다시 정지해도 안전", player.stop() is False)
    # ffplay 가 있으면 소리도 함께 — 명령만 확인(실제 소리는 환경에 따라)
    player2 = pp.PreviewPlayer(spawn=spawn, clock=lambda: clock["t"])
    info2 = player2.start(FFMPEG, str(HERE / "README.md"), 0.0, 1.0, size, fps=25,
                          ffplay="ffplay", audio=True)
    # v2.1.8 — 소리는 첫 영상 프레임이 온 뒤에 뜹니다(첫 프레임 동기) — 잠깐 기다려 봅니다
    for _ in range(100):
        if player2.audio_started:
            break
        time.sleep(0.01)
    check("소리 함께", info2["소리"] is True and len(procs) >= 3, (info2, len(procs)))
    player2.stop()
    # 실제 ffmpeg 로 프레임이 흐르는지 (환경에 ffmpeg 가 있을 때만)
    if HAVE_FF:
        d = _tmp("pv")
        vid = d / "v.mp4"
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=25:d=2",
                        "-pix_fmt", "yuv420p", str(vid)], check=False)
        size2 = pp.target_size(*pp.probe_size(FFPROBE, vid), max_h=480)
        player3 = pp.PreviewPlayer()
        player3.start(FFMPEG, vid, 0.0, 1.0, size2, fps=25, audio=False)
        seen = 0
        t0 = time.time()
        while time.time() - t0 < 3 and seen < 3:
            if player3.poll():
                seen += 1
            time.sleep(0.02)
        check("실제 ffmpeg 프레임", seen >= 3, seen)
        check("실제 정지", player3.stop() is True)
    src = text_of("mode_ui.py")
    check("play_clip 이 앱 안 재생으로", "def play_inline(" in src and "PreviewPlayer(" in src)
    check("정지에서 자원 해제", "player.stop()" in src)
    check("탭·창 닫기에서도 정리", "_stop_inline_all" in src and "stop_clip(quiet=True)" in src)


# ================================================================ 5) 얼굴·끝 화면 뽑기
def test_extract():
    section("5) 영상에서 얼굴·끝 화면 뽑기 — 수어 가림 · 묶기 · 저장")
    import numpy as np
    W, H = 640, 360
    x0, y0, x1, y1 = fx.mask_rect((W, H))
    check("수어 자리 = 우측 하단", x0 > W * 0.5 and y0 > H * 0.2 and x1 == W and y1 == H,
          (x0, y0, x1, y1))
    img = np.full((H, W, 3), 200, dtype="uint8")
    masked = fx.mask_frame(img)
    check("가린 자리는 검게", int(masked[y1 - 5, x1 - 5].sum()) == 0, int(masked[y1 - 5, x1 - 5].sum()))
    check("원본은 그대로", int(img[y1 - 5, x1 - 5].sum()) > 0)
    check("수어 자리 얼굴 판정", fx.in_mask(int(W * 0.72), int(H * 0.55), 90, 90, (W, H)) is True)
    check("아나운서 자리는 통과", fx.in_mask(120, 80, 90, 90, (W, H)) is False)

    def grab(video, t0, t1, n):
        out = []
        for i in range(n):
            out.append((round(i * 5.0, 2), np.full((H, W, 3), 60 + i, dtype="uint8")))
        return out

    def detector(frame):
        h, w = frame.shape[:2]
        return [(100, 80, 90, 90, None),                 # 아나운서 (큰 얼굴)
                (int(w * 0.70), int(h * 0.55), 110, 110, None),   # 수어 통역사
                (10, 10, 18, 18, None)]                  # 작은 얼굴

    def embedder(frame, face):
        x, y, w, h = face[:4]
        return np.array([1.0, 0.1], dtype="float32") if x < 300 else np.array([0.0, 1.0],
                                                                             dtype="float32")

    out = _tmp("faces")
    picked = fx.face_candidates(None, "x.mp4", total=100, count=6, samples=8,
                                detector=detector, embedder=embedder, grab=grab,
                                out_dir=out)
    check("후보 있음", bool(picked), picked)
    check("수어 통역사는 빠짐", all(p["박스"][0] < W * 0.6 for p in picked),
          [p["박스"] for p in picked])
    check("작은 얼굴은 빠짐", all(p["면적비"] > 0.01 for p in picked),
          [p["면적비"] for p in picked])
    check("한 인물로 묶임", len({p["인물"] for p in picked}) == 1,
          [p["인물"] for p in picked])
    check("최대 장수 지킴", len(picked) <= 6, len(picked))
    check("사진 파일 저장", all(Path(p["사진"]).is_file() for p in picked), picked[0]["사진"])
    check("인물별 2장까지", len(picked) <= 2, len(picked))

    ends = fx.end_candidates(None, "x.mp4", total=300, count=6, grab=grab,
                             cuts_fn=lambda a, b: [200.0, 250.0], out_dir=_tmp("ends"))
    check("끝 화면 후보", 3 <= len(ends) <= 6, len(ends))
    check("장면 전환 직후 포함", any("장면 전환" in (e["왜"] or "") for e in ends),
          [e["왜"] for e in ends])
    check("끝 화면 사진 저장", all(Path(e["사진"]).is_file() for e in ends))
    check("마지막 2분 안", all(e["시간"] >= 180 for e in ends), [e["시간"] for e in ends])
    # 등록 — 기존 저장소(아나운서_얼굴 / 끝화면)로
    base = _tmp("reg")
    added, failed = fx.register_end([str(Path(ends[0]["사진"]))], base=base)
    check("끝 화면 등록", len(added) == 1 and not failed, (len(added), failed))
    edir = base / "끝화면"
    check("끝 화면 폴더에 저장", edir.is_dir() and any(edir.glob("*.jpg")),
          list(edir.glob("*"))[:3])
    src = text_of("face_extract.py")
    check("얼굴 등록은 아나운서 얼굴 저장소", "fa.register" in src)
    check("수어 자리 기본값", "MASK_BOX = (0.62, 0.30, 1.0, 1.0)" in src)
    ui = text_of("mode_ui.py")
    check("영상에서 얼굴 뽑기 단추", "🎞 영상에서 얼굴 뽑기" in ui)
    check("영상에서 끝 화면 뽑기 단추", "🎞 영상에서 끝 화면 뽑기" in ui)


# ================================================================ 6) 큐시트
CUE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<cuesheet format="newsdesk-cuesheet/1.0" date="2026-12-12" newsId="morning" news="모닝와이드" status="confirmed">
  <title>오늘의 뉴스</title>
  <item order="1" type="전타이틀" duration="5" startOffset="0" status="대기"><title>오프닝</title></item>
  <item order="3" type="리포트" duration="75" startOffset="5" status="대기" author="김기자">
    <title>첫 리포트</title><anchor>앵커 멘트</anchor><body>첫 리포트 본문입니다.</body></item>
  <item order="5" type="리포트" duration="60" startOffset="95" status="대기">
    <title>둘째 리포트</title><body>둘째 리포트 본문입니다.</body></item>
</cuesheet>
"""

SONY_XML = """<?xml version="1.0" encoding="utf-8"?>\t<news>\t<updatetime>20261212080000</updatetime>\t<item><row>1</row> <title><![CDATA[소니 첫 리포트]]></title> \t<date>2026-12-12 00:00:00</date>\t<news_id>a1</news_id>\t<reporter>박기자</reporter>\t<start_time>01:15</start_time>\t<end_time>01:15</end_time>\t<news_gubun>1</news_gubun>\t<prompt>1</prompt>\t<sscount>0</sscount>\t<video1></video1>\t<comment></comment><body><![CDATA[본문]]></body></item>\t<item><row>2</row> <title><![CDATA[소니 둘째]]></title> \t<date></date>\t<news_id>cm</news_id>\t<reporter></reporter>\t<start_time>00:30</start_time>\t<end_time>01:45</end_time>\t<news_gubun>0</news_gubun>\t<prompt>0</prompt>\t<sscount>0</sscount>\t<video1></video1>\t<comment></comment><body><![CDATA[]]></body></item>\t</news> """


def test_cue_sheet():
    section("6) 큐시트 — 번호 고르기 · 누적/소요 · XML · 예상 시간대만 탐색")
    check("번호 해석", nd.parse_numbers("3, 5, 6, 7") == [3, 5, 6, 7],
          nd.parse_numbers("3, 5, 6, 7"))
    check("범위 해석", nd.parse_numbers("3-5") == [3, 4, 5], nd.parse_numbers("3-5"))
    check("띄어쓰기·중복", nd.parse_numbers("3 3 5 ,7") == [3, 5, 7])
    check("없는 번호는 뺌", nd.parse_numbers("3, 9", allowed=[3, 5]) == [3])
    items = [{"순번": 3, "제목": "첫", "구분": "리포트", "길이": 75, "누적": 5},
             {"순번": 4, "제목": "단신", "구분": "단신", "길이": 30, "누적": 80},
             {"순번": 5, "제목": "둘째", "구분": "리포트", "길이": 60, "누적": 110}]
    picked = nd.filter_items(items, [3, 5])
    check("번호만 고르기", [i["순번"] for i in picked] == [3, 5], picked)
    check("원래 번호 보존", picked[0]["큐시트번호"] == 3 and picked[0]["no"] == 1, picked[0])
    wins = nd.windows_from_items(picked)
    check("예상 시작 = 누적", wins[0]["예상시작"] == 5.0 and wins[1]["예상시작"] == 110.0, wins)
    check("예상 끝 = 누적+소요", wins[0]["예상끝"] == 80.0 and wins[1]["예상끝"] == 170.0, wins)
    check("제목 함께", wins[0]["제목"] == "첫", wins[0])
    check("누적 문자", nd.cumulative_text(110) == "1:50", nd.cumulative_text(110))
    wins2 = nd.windows_from_items([{"순번": 7, "길이": 40}], offset=12.0)
    check("시작 보정", wins2[0]["예상시작"] == 12.0 and wins2[0]["예상끝"] == 52.0, wins2)

    d = _tmp("cue")
    p1 = d / "cue.xml"
    p1.write_text(CUE_XML, encoding="utf-8")
    got, info = nd.xml_items(p1, types=(), skip_skip=True)
    check("XML — 뉴스데스크 모양", len(got) == 3, [g["제목"] for g in got])
    check("XML — 누적 읽기", got[1]["누적"] == 5 and got[2]["누적"] == 95,
          [g["누적"] for g in got])
    check("XML — 소요 읽기", got[1]["길이"] == 75, got[1]["길이"])
    check("XML — 본문", "본문" in got[1]["본문"], got[1]["본문"])
    only_rep, _ = nd.xml_items(p1, types=nd.REPORT_TYPES, skip_skip=True)
    check("XML — 리포트만", len(only_rep) == 2, len(only_rep))
    p2 = d / "sony.xml"
    p2.write_text(SONY_XML, encoding="utf-8")
    got2, info2 = nd.xml_items(p2, types=(), skip_skip=True)
    check("XML — 소니 모양", len(got2) == 2, [g["제목"] for g in got2])
    check("소니 — 제목·작성자", got2[0]["제목"] == "소니 첫 리포트", got2[0])
    check("소니 — 소요/누적", got2[0]["길이"] == 75 and got2[0]["누적"] == 0,
          (got2[0]["길이"], got2[0]["누적"]))
    check("소니 — 이어진 누적", got2[1]["길이"] == 30 and got2[1]["누적"] == 75,
          (got2[1]["길이"], got2[1]["누적"]))
    items2, info3 = nd.folder_items(d, path=str(p1), types=(), skip_skip=True)
    check("파일 경로로 XML", len(items2) == 3, len(items2))

    # 예상 시간대만 훑기 — scan 이 창 안에서만 불리는지
    import numpy as np
    calls = []

    def fake_scan(ffmpeg, video, start, end, **kw):
        calls.append((round(float(start), 1), round(float(end), 1)))
        return [(float(start) + 1.0, True, 0.9), (float(start) + 3.0, True, 0.9)]
    old_scan = fa.scan
    fa.scan = fake_scan
    try:
        reps, skipped, note = fa.reports_from_windows(None, "x.mp4", wins, total=400,
                                                     refs=[np.ones(4)], refine=False, lead=0.8)
    finally:
        fa.scan = old_scan
    check("창마다 한 번만 훑기", len(calls) == 2, calls)
    check("앞여유 8초", calls[0][0] == max(0.0, 5.0 - fa.CUE_MARGIN_IN), calls)
    check("뒤여유·다음 창 앞에서 자름", calls[0][1] <= 110.0 and calls[1][1] == 170.0 + 12.0,
          calls)
    check("리포트 수 = 창 수", len(reps) == 2, reps)
    check("제목 = 큐시트 제목", [r["제목"] for r in reps] == ["첫", "둘째"], reps)
    check("근거 = 얼굴", all(r["근거"] == "얼굴" for r in reps), [r["근거"] for r in reps])
    # v2.1.6 — 시작·끝 보정은 landscape_maker 가 찾은 뒤 한 번 하므로, 여기(큐시트 창 안)서는
    #   얼굴로 잡은 시작 그대로(1.0)입니다. (보정은 apply_boundary_offsets 담당)
    check("큐시트 창 안에서는 시작을 그대로", abs(reps[0]["start"] - (max(0.0, 5 - 8) + 1.0)) < 0.01,
          reps[0])
    check("겹침 없음", reps[0]["end"] <= reps[1]["start"] - 0.09, reps)
    # 얼굴이 안 나오면 예상 시간을 그대로 두고 근거를 남김
    def none_scan(ffmpeg, video, start, end, **kw):
        return []
    fa.scan = none_scan
    try:
        reps2, _s, _n = fa.reports_from_windows(None, "x.mp4", wins, total=400,
                                               refs=[np.ones(4)], refine=False, lead=0.0)
    finally:
        fa.scan = old_scan
    check("얼굴 없으면 예상 시간 유지", abs(reps2[0]["start"] - 5.0) < 0.01, reps2[0])
    check("근거 표시", reps2[0]["근거"] == "큐시트 예상 시간", reps2[0]["근거"])
    check("face_only_find 에 windows", "windows=None" in text_of("face_anchor.py"))
    check("find_face_reports 에 windows", "windows=windows" in text_of("landscape_maker.py"))
    ui = text_of("mode_ui.py")
    check("번호 입력칸", "자를 번호" in ui and "apply_numbers" in ui)
    check("누적 칸", '"cum"' in ui and "cumulative_text" in ui)
    check("예상 시간대 넘김", "_cue_windows" in ui and "windows=windows or None" in ui)
    check("기사 모드 범위 축소", "scope = cue" in ui)


# ================================================================ 7) 화면(반응형·경계선)
def test_ui_source():
    section("7) 찾기 체크박스 · 반응형 배치 · 3단 경계선 여백")
    ui = text_of("mode_ui.py")
    check("체크박스 두 개", "기사/음성" in ui and "얼굴/화면" in ui)
    check("콤보 제거", "cb_mode = ttk.Combobox" not in ui)
    check("FlowRow 로 만든 찾기 줄", "row = _flow(box, gap=SP_S)" in ui)
    check("모델·세부 설정 단추", "⚙ 모델 · 세부 설정" in ui)
    check("설정 창 클래스", "class ModelSettingsDialog" in ui)
    for need, why in (("⬇ TransNetV2 받기", "TransNetV2 받기"),
                      ("🎞 영상에서 얼굴 뽑기", "얼굴 뽑기"),
                      ("🎞 영상에서 끝 화면 뽑기", "끝 화면 뽑기"),
                      ("시작 보정", "시작 보정"), ("끝 보정", "끝 보정"),
                      ("미리보기 높이", "미리보기 높이")):
        check(f"설정 창 — {why}", need in ui, need)
    check("추출 창 클래스", "class ExtractDialog" in ui)
    check("체크박스 조합 처리", "_on_find_checks_change" in ui)
    check("마지막 하나 유지", "하나는 켜 두어야 합니다" in ui)
    m = text_of("ShortsMaker.pyw")
    check("사시 여백 상수", "SASH_GAP = 9" in m, "SASH_GAP")
    check("칸 내용에 여백", "padx=SASH_GAP" in m)
    check("3단 최소 폭 확대", "LEFT_MIN3, MID_MIN3, RIGHT_MIN3 = 400, 395, 340" in m)
    check("스크롤 칸 여백", "padx=(SASH_GAP, 0)" in m)
    check("단추 손가락 커서", 'cursor="hand2"' in ui)


def test_flow_responsive():
    """FlowRow 가 좁은 폭에서 줄을 나누는지 (검사용 가짜 창으로)"""
    section("8) 반응형 줄바꿈 — 넓으면 1줄, 좁으면 여러 줄")
    import ui_widgets as uw
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        check("Tk 없음 — 화면 검사는 건너뜀", True, str(e))
        return
    try:
        row = uw.FlowRow(root, gap=8)
        row.pack(fill="x")
        for text in ("기사/음성", "얼굴/화면", "⚙ 모델 · 세부 설정"):
            lb = tk.Label(row, text=text, padx=8, pady=3)
            row.add(lb)
        for _ in range(5):
            root.update()
            time.sleep(0.02)
        widths = [int(it.winfo_reqwidth()) for it in row._items]
        check("위젯 폭을 셀 수 있음", all(w > 20 for w in widths), widths)
        wide = row.rows(900)
        narrow = row.rows(sum(widths) // 2)
        check("넓으면 1줄", len(wide) == 1, wide)
        check("좁으면 2줄 이상", len(narrow) >= 2, narrow)
        root.destroy()
    except Exception as e:
        try:
            root.destroy()
        except Exception:
            pass
        check("FlowRow 검사", False, repr(e))


# ================================================================ 9) 화면 검사(Tk)
def test_panel_tk():
    section("9) 화면 — 찾기 체크박스 · 설정 창 · 추출 창")
    try:
        import tkinter as tk
    except Exception as e:
        check("Tk 없음 — 건너뜀", True, str(e))
        return
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        check("화면 없음 — 건너뜀", True, str(e))
        return
    try:
        from importlib.machinery import SourceFileLoader
        os.environ["SHORTMAKER_NO_AUTOMODEL"] = "1"
        loader = SourceFileLoader("sm215_test", str(HERE / "ShortsMaker.pyw"))
        import importlib.util
        spec = importlib.util.spec_from_loader("sm215_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        for name in ("askyesno", "showinfo", "showwarning", "showerror"):
            setattr(mod.messagebox, name, lambda *a, **k: False)
        tmp = _tmp("tk")
        state = tmp / "창설정.json"
        state.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        mod.STATE_FILE = state
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root2 = tk.Tk()
        app = mod.App(root2)
        root2.geometry("1280x820+0+0")

        def pump(n=25):
            for _ in range(n):
                root2.update()
                time.sleep(0.01)
        pump(40)
        app.set_mode("land")
        pump(30)
        lp = app.land_panel
        check("체크박스 두 개 있음", hasattr(lp, "cb_find_art") and hasattr(lp, "cb_find_face"))
        check("처음 = 복합 판단", lp.search_mode() == lp.FIND_MODE_COMPLEX, lp.search_mode())
        lp.v["찾기기사"].set(False)
        pump(6)
        check("얼굴만 → 얼굴·화면만", lp.search_mode() == lp.FIND_MODE_FACE, lp.search_mode())
        check("복합판단·얼굴단독도 함께", not lp.v["복합판단"].get() and lp.v["얼굴단독"].get())
        lp.v["찾기얼굴"].set(False)
        pump(6)
        check("둘 다 끄면 마지막 하나 유지", bool(lp.v["찾기얼굴"].get()), lp.v["찾기얼굴"].get())
        lp.cb_find_art.invoke()
        pump(6)
        check("다시 둘 다 = 복합 판단", lp.search_mode() == lp.FIND_MODE_COMPLEX, lp.search_mode())
        # 설정 창
        win = None
        try:
            win = mod.ModelSettingsDialog(lp) if hasattr(mod, "ModelSettingsDialog") \
                else __import__("mode_ui").ModelSettingsDialog(lp)
        except Exception as e:
            check("설정 창 열기", False, repr(e))
        if win is not None:
            pump(6)
            check("설정 창 제목", "모델" in win.title(), win.title())
            texts = []
            def walk(w):
                for c in w.winfo_children():
                    try:
                        texts.append(str(c.cget("text")))
                    except Exception:
                        pass
                    walk(c)
            walk(win)
            joined = " ".join(texts)
            check("얼굴/장면/음성 절", "얼굴 모델" in joined and "TransNetV2" in joined
                  and "음성 모델" in joined, joined[:120])
            check("받기 단추", "TransNetV2 받기" in joined and "Whisper" in joined)
            # v2.1.6 — '얼굴 시작 앞당김' → 시작 보정·끝 보정 줄로 바뀌었습니다
            check("세부 값", ("시작 보정" in joined and "끝 보정" in joined
                              and "미리보기 높이" in joined), joined[:160])
            win.destroy()
        # 추출 창 — 후보를 그려 보는지
        import mode_ui as mu
        dlg = mu.ExtractDialog(lp, kind="얼굴")
        pump(4)
        try:
            from PIL import Image
            p = tmp / "cand.jpg"
            Image.new("RGB", (80, 60), (200, 120, 80)).save(p)
            dlg.show_items([{"순번": 1, "인물": 1, "시간": 12.0, "사진": str(p),
                             "점수": 1.0, "수": 2, "박스": [1, 2, 3, 4], "면적비": 0.05}])
            pump(4)
            check("후보 그림·체크 그려짐", len(dlg.checks) == 1, dlg.checks)
        except Exception as e:
            check("후보 그리기", False, repr(e))
        dlg.destroy()
        # 자원 정리
        lp.stop_clip(quiet=True)
        root2.destroy()
    except Exception as e:
        check("화면 검사", False, repr(e))
    finally:
        try:
            root.destroy()
        except Exception:
            pass


# ================================================================ 사진
def test_shots():
    section("10) 사진 — 1440×900 · 1050×760")
    shots = HERE / "shots_v215"
    files = list(shots.rglob("*.png")) if shots.is_dir() else []
    check("사진 폴더 있음", shots.is_dir(), str(shots))
    check("사진 4장 이상", len(files) >= 4, [f.name for f in files])


def main():
    print("쇼츠 메이커 v2.1.5 검사")
    prev.main()
    print()
    test_version_docs()
    test_start_lead()
    test_transnet()
    test_preview_player()
    test_extract()
    test_cue_sheet()
    test_ui_source()
    test_flow_responsive()
    test_panel_tk()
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
