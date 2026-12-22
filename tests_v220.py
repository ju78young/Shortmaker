# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.2.0 검사 — 속도·인식 엔진 개선 · 새 아이콘

  쓰는 법:  Xvfb(1440×900) 에서  python3 tests_v220.py

  확인하는 것
    1) 버전 v2.2.0 · 릴리즈 노트 · 버전 이력 · README · 사용법 · 맥 사용법 · 새 아이콘
    2) 얼굴 인식 엔진 — 세션 allow_spinning=0 · 스레드 cpu-1 · 비정사각 캔버스 640×384
    3) 얼굴·화면 rows 한 번만 스캔해 공유 (apply_face_anchor(rows=) · combo_context · refine_segments)
    4) 경계 띠만 훑기 — boundary_windows · _snap_boundaries · transnet/landscape hwaccel
    5) 스튜디오 보정 경계 띠만 ([a-13,a+2]·[b-3,b+11]) · studio_rows 재사용
    6) blur 배경 저해상도화(270×480 boxblur 6:2 → 확대) · 미리보기 동일
    7) 노트북 내장 GPU 인코더 — h264_qsv(인텔)·h264_amf(AMD) 프로브·인자·폴백
    8) UI 반응속도 — 미리보기 stop 대기 축소 · 길이 읽기 비동기 · 낮은 우선순위 ffmpeg ·
       FlowRow 40ms 디바운스 · log() 중복 append 제거
    9) fa.scan 240초 청크 (RAM 스파이크 완화)
"""
import inspect
import os
import queue
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v219 as prev          # noqa: E402
import tests_v122 as base122       # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import numpy as np                 # noqa: E402

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import mode_ui                     # noqa: E402
import studio_detect as sd         # noqa: E402
import preview_player as pv        # noqa: E402
import preview_play as pp          # noqa: E402
import transnet as tn              # noqa: E402
import face_insight as fi          # noqa: E402
import face_anchor as fa           # noqa: E402
import ui_widgets as uw            # noqa: E402
import build_installer as bi       # noqa: E402

APP_MOD = base122.mode_ui_shorts


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def _tmp(name):
    return Path(tempfile.mkdtemp(prefix=f"sm220_{name}_"))


# ================================================================ 1) 버전 · 새 아이콘
def test_version_and_icon():
    section("1) 버전 v2.2.0 · 릴리즈 노트 · 아이콘(투명 PNG·다중 ICO)")
    check("APP_VERSION = 2.2.0 이상", sm.APP_VERSION in ("2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    check("build_installer.VERSION = 2.2.0 이상", bi.VERSION in ("2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    check("README 제목 v2.2.0 이상", text_of("README.md").splitlines()[0].rstrip().endswith(("v2.2.0", "v2.3.0", "v2.3.1")),
          text_of("README.md").splitlines()[0])
    check("README 에 v2.2.0 절", "## v2.2.0" in text_of("README.md"), "")
    check("사용법 제목 v2.2.0 이상", text_of("사용법.txt").splitlines()[0].strip() in ("쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법"),
          text_of("사용법.txt").splitlines()[0])
    check("사용법에 ■ v2.2.0 절", "■ v2.2.0" in text_of("사용법.txt"), "")
    check("맥 사용법 제목 v2.2.0 이상", text_of("맥_사용법.txt").splitlines()[0].strip().startswith(("쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1")),
          text_of("맥_사용법.txt").splitlines()[0])
    check("버전 이력에 v2.2.0", "| v2.2.0 |" in text_of("docs/version-history.md"), "")
    notes = HERE / "docs/release-notes-v2.2.0.md"
    check("릴리즈 노트 v2.2.0 있음", notes.is_file())
    nt = notes.read_text(encoding="utf-8") if notes.is_file() else ""
    for word, why in (("v2.2.0", "버전"), ("아이콘", "아이콘"), ("allow_spinning", "스핀 끄기"),
                      ("640×384", "비정사각 캔버스"), ("h264_qsv", "인텔 QSV"), ("h264_amf", "AMD AMF"),
                      ("boundary_windows", "경계 띠"), ("boxblur=6:2", "blur 저해상도")):
        check(f"릴리즈 노트 — {why}", word in nt, word)
    spec = text_of(".github/workflows/build-mac-dmg.yml")
    check("맥 워크플로가 아이콘.png 로 icns 생성 (수정 없음)", "아이콘.png" in spec and "iconutil -c icns" in spec, "")

    from PIL import Image
    png = HERE / "아이콘.png"
    ico = HERE / "아이콘.ico"
    check("아이콘.png 있음", png.is_file())
    im = Image.open(png)
    check("아이콘.png RGBA 1024×1024", im.mode == "RGBA" and im.size in ((512, 512), (1024, 1024)),
          (im.mode, im.size))
    for xy in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1)):
        check(f"모서리 투명 {xy}", im.getpixel(xy)[3] == 0, im.getpixel(xy))
    check("가운데는 불투명", im.getpixel((im.width // 2, im.height // 2))[3] == 255,
          im.getpixel((im.width // 2, im.height // 2)))
    arr = np.asarray(im)
    al = arr[..., 3]
    check("부분 투명(안티앨리어싱) 픽셀 있음", int(((al > 0) & (al < 255)).sum()) > 500,
          int(((al > 0) & (al < 255)).sum()))
    check("투명 픽셀 RGB 는 0", int(arr[al == 0][:, :3].sum()) == 0, int(arr[al == 0][:, :3].sum()))
    ico_im = Image.open(ico)
    sizes = set(ico_im.info.get("sizes") or [])
    want = {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}
    check("아이콘.ico 16~256 7종", want.issubset(sizes), sorted(sizes))


# ================================================================ 2) 얼굴 엔진
def _fake_ort_capture():
    mod = types.ModuleType("onnxruntime")
    mod.get_available_providers = lambda: ["CPUExecutionProvider"]
    seen = []

    class SessionOptions:
        def __init__(self):
            self.log_severity_level = 0
            self.intra_op_num_threads = 0
            self.inter_op_num_threads = 0
            self.config = {}

        def add_session_config_entry(self, k, v):
            self.config[k] = v

    class Sess:
        def __init__(self, path, sess_options=None, providers=None):
            self.opts = sess_options
            self.providers = list(providers or [])
            seen.append(self.opts)

        def get_providers(self):
            return self.providers or ["CPUExecutionProvider"]

        def get_inputs(self):
            return [SimpleNamespace(name="input")]

    mod.SessionOptions = SessionOptions
    mod.InferenceSession = lambda path, sess_options=None, providers=None: Sess(
        path, sess_options, providers)
    return mod, seen


def test_face_session_opts():
    section("2) 얼굴·TransNetV2 세션 — allow_spinning=0 · 스레드 cpu-1")
    saved = sys.modules.get("onnxruntime")
    d = _tmp("opts")
    model = d / "m.onnx"
    model.write_bytes(b"x" * 2048)
    try:
        mod, seen = _fake_ort_capture()
        sys.modules["onnxruntime"] = mod
        fi._open_session(model, prefer="cpu")
        check("face_insight._open_session — allow_spinning=0",
              seen and seen[-1].config.get("session.intra_op.allow_spinning") == "0",
              seen[-1].config if seen else None)
        want_thr = max(1, (os.cpu_count() or 4) - 1)
        check("face_insight._open_session — 스레드 cpu-1", seen and seen[-1].intra_op_num_threads == want_thr,
              seen[-1].intra_op_num_threads if seen else None)

        tn._SESSIONS.clear()
        tn._CPU_SESSIONS.clear()
        tn._session(path=model)
        check("transnet._session — allow_spinning=0",
              seen[-1].config.get("session.intra_op.allow_spinning") == "0", seen[-1].config)
        check("transnet._session — 스레드 cpu-1", seen[-1].intra_op_num_threads == want_thr,
              seen[-1].intra_op_num_threads)
        tn._cpu_session(base=d)
        m2 = d / tn.MODEL_DIR_NAME / tn.MODEL_NAME
        m2.parent.mkdir(parents=True, exist_ok=True)
        # _cpu_session 은 파일 존재를 보지 않고 경로만 만듦
        tn._CPU_SESSIONS.clear()
        tn._cpu_session(base=d)
        check("transnet._cpu_session — allow_spinning=0",
              seen[-1].config.get("session.intra_op.allow_spinning") == "0", seen[-1].config)
        check("transnet._cpu_session — 스레드 cpu-1", seen[-1].intra_op_num_threads == want_thr,
              seen[-1].intra_op_num_threads)
    finally:
        tn._SESSIONS.clear()
        tn._CPU_SESSIONS.clear()
        if saved is not None:
            sys.modules["onnxruntime"] = saved
        else:
            sys.modules.pop("onnxruntime", None)


def test_face_dynamic_canvas():
    section("2-2) SCRFD — 입력 비율에 맞춘 비정사각 캔버스 (16:9 → 640×384)")
    shapes = []

    class Sess:
        def get_inputs(self):
            return [SimpleNamespace(name="input")]

        def run(self, names, feed):
            arr = list(feed.values())[0]
            h = int(arr.shape[2])
            w = int(arr.shape[3])
            shapes.append((h, w))
            outs = []
            for stride in (8, 16, 32):
                n = (h // stride) * (w // stride) * 2
                outs.append(np.zeros((1, n, 1), dtype=np.float32))
            for stride in (8, 16, 32):
                n = (h // stride) * (w // stride) * 2
                outs.append(np.zeros((1, n, 4), dtype=np.float32))
            for stride in (8, 16, 32):
                n = (h // stride) * (w // stride) * 2
                outs.append(np.zeros((1, n, 10), dtype=np.float32))
            return outs

    eng = fi.Engine()
    eng._sess_det = Sess()
    eng._det_name = "input"
    eng._load = lambda: None          # 모델 파일 없이 탐지 경로만 확인
    eng.detect(np.zeros((180, 320, 3), dtype=np.uint8))
    check("16:9 (320×180) → 캔버스 640×384", shapes and shapes[-1] == (384, 640), shapes[-1:])
    eng.detect(np.zeros((320, 180, 3), dtype=np.uint8))
    check("9:16 (180×320) → 캔버스 640×384 (세로가 김)", shapes and shapes[-1] == (640, 384), shapes[-1:])
    eng.detect(np.zeros((320, 320, 3), dtype=np.uint8))
    check("정사각 → 640×640 그대로", shapes and shapes[-1] == (640, 640), shapes[-1:])
    src = inspect.getsource(fi.Engine.detect)
    check("앵커 격자 — 캔버스 크기 기준", "fh, fw = canvas_h // stride, canvas_w // stride" in src, "")
    check("좌표 역산 — 리사이즈 높이 new_h 기준", "/ (float(new_h) / max(1.0, float(h)))" in src, "")
    check("정사각 size×size 패딩 제거", "np.zeros((size, size, 3)" not in src, "")


# ================================================================ 3) rows 공유
def test_rows_sharing():
    section("3) 얼굴·화면 rows 한 번만 스캔해 공유 (2중 스캔 제거)")
    rows = [(0.0, True, 0.9), (0.5, True, 0.9), (1.0, True, 0.9), (1.5, False, 0.1),
            (20.0, False, 0.1), (30.0, True, 0.9), (30.5, True, 0.9)]
    check("rows_in — 구간만 자름", fa.rows_in(rows, 0.0, 2.0) == rows[:4], fa.rows_in(rows, 0, 2))
    old_scan = fa.scan
    called = []
    fa.scan = lambda *a, **k: called.append(1) or []
    try:
        found = [{"no": 1, "찾음": True, "start": 1.0, "end": 25.0}]
        out, lines = fa.apply_face_anchor(found, "ffmpeg", "video.mp4", total=60.0,
                                          min_len=10.0, refs=[[1.0, 0.0]], rows=rows)
        got = out[0]
        check("apply_face_anchor(rows=) — 다시 훑지 않음", called == [], called)
        check("apply_face_anchor(rows=) — 시작 0초", abs(float(got["start"]) - 0.0) < 0.2, got["start"])
        check("apply_face_anchor(rows=) — 끝 다시 나온 얼굴 직전(29.9초)",
              abs(float(got["end"]) - 29.9) < 0.3, got["end"])
        check("apply_face_anchor(rows=) — 설명 줄", any("아나운서 얼굴" in x for x in lines), lines)
    finally:
        fa.scan = old_scan

    # combo_context 에 face_rows 를 주면 fa.scan 을 부르지 않음
    old_scan = fa.scan
    fa.scan = lambda *a, **k: called.append("combo") or []
    try:
        called.clear()
        S = {"복합판단": True, "복합기사": False, "복합얼굴": True,
             "복합스튜디오": False, "복합끝멘트": False}
        ctx = lm.combo_context("ffmpeg", "video.mp4", S=S, total=100.0, face_rows=rows)
        check("combo_context(face_rows=) — fa.scan 호출 0", called == [], called)
        check("combo_context(face_rows=) — 얼굴rows 그대로", ctx["얼굴rows"] is rows, type(ctx.get("얼굴rows")))
        check("combo_context(face_rows=) — 얼굴진단 있음", bool(ctx.get("얼굴진단")), ctx.get("얼굴진단"))
    finally:
        fa.scan = old_scan

    src = text_of("landscape_maker.py")
    check("find_articles — 3d 전에 combo_context 한 번 미리",
          src.index("combo_ctx = combo_context") < src.index("sd.refine_segments("), "")
    check("find_articles — apply_face_anchor(..., rows=)",
          "rows=((combo_ctx or {}).get(\"얼굴rows\"))" in src, "")
    check("find_articles — refine_segments(studio_rows=)",
          "studio_rows=((combo_ctx or {}).get(\"스튜디오rows\"))" in src, "")
    check("find_articles — 3f 는 만든 ctx 재사용", "if combo_ctx is None:" in src, "")


# ================================================================ 4) 경계 띠 · hwaccel
def test_boundary_strips_and_hwaccel():
    section("4) 경계 띠만 훑기 · 스냅 경계 꺼내 쓰기 · hwaccel")
    wins = lm.boundary_windows([(100.0, 200.0)], total=600.0)
    check("100~200초 구간 — 시작·끝 띠 두 창", wins == [(88.0, 104.0), (196.0, 212.0)], wins)
    total_scan = sum(b - a for a, b in wins)
    check("훑는 길이 32초 (예전 116초)", abs(total_scan - 32.0) < 0.01, total_scan)
    merges = lm.boundary_windows([(100.0, 200.0), (201.0, 300.0)], total=600.0)
    check("가까운 경계 띠는 합침 (끝 200 띠 [196,212] + 시작 201 띠 [189,205] → [189,212])",
          (189.0, 212.0) in merges, merges)

    # 저장된 띠가 시작·끝 ±4초를 덮으면 스냅 때 다시 스캔하지 않음
    calls = {"n": 0}
    real_scene, real_sil = lm.detect_scene_cuts, lm.detect_silences

    def fake_scan(ff, vid, t0=0.0, dur=None, **k):
        calls["n"] += 1
        a, b = float(t0), float(t0) + float(dur or 0)
        return [x for x in (100.5, 199.5) if a - 0.01 <= x <= b + 0.01]

    lm.detect_scene_cuts, lm.detect_silences = fake_scan, fake_scan
    try:
        lm._bound_cache.clear()
        lm._bound_spans.clear()
        lm.prepare_boundaries("ffmpeg", "/v.mp4", [(100.0, 200.0)], total=600.0)
        first = calls["n"]
        cuts, sils = lm._snap_boundaries("ffmpeg", "/v.mp4", 100.0, 200.0, total=600.0)
        check("prepare_boundaries 뒤 스냅은 다시 훑지 않음", calls["n"] == first, (first, calls["n"]))
        check("시작 띠 경계를 꺼내 씀 (100.5·199.5)", cuts == [100.5, 199.5], cuts)
    finally:
        lm.detect_scene_cuts, lm.detect_silences = real_scene, real_sil
        lm._bound_cache.clear()
        lm._bound_spans.clear()

    tsrc = text_of("transnet.py")
    check("transnet.read_frames — hwaccel_args", "hwaccel_args(" in tsrc and "def read_frames" in tsrc, "")
    dsc = inspect.getsource(lm.detect_scene_cuts)
    check("landscape_maker.detect_scene_cuts — hwaccel_args", "hwaccel_args(" in dsc, "")
    check("landscape_maker.detect_scene_cuts — 실패하면 소프트웨어 재시도", "_hw_failed(" in dsc, "")
    ssrc = inspect.getsource(sd.scene_cuts)
    check("studio_detect.scene_cuts — hwaccel_args", "hwaccel_args(" in ssrc, "")


# ================================================================ 5) 스튜디오 보정 띠
def test_studio_refine_bands():
    section("5) 스튜디오 보정 — 경계 띠만 4fps · studio_rows 재사용")
    s = inspect.getsource(sd.refine_segments)
    check("refine_segments — 시작 [a-start_window-1, a+2] 띠",
          "a - float(start_window) - 1.0), a + 2.0)" in s, "")
    check("refine_segments — 끝 [b-3, b+end_window+1] 띠",
          "(b - 3.0, ban_hi)" in s and "b + float(end_window) + 1.0" in s, "")
    check("refine_segments — studio_rows 인자", "studio_rows=None" in s, "")
    check("refine_segments — studio_rows 면 _studio_runs_near 대신 rows",
          "_runs_from_rows(studio_rows" in s, "")

    rows = [(t / 2.0, {"studio": (50.0 <= t / 2.0 < 60.0 or t / 2.0 >= 200.0)})
            for t in range(0, 440)]
    old_runs, old_precise, old_fps = sd._studio_runs_near, sd.precise_studio_time, sd.probe_fps
    hit = {"bomb": 0}

    def bomb(*a, **k):
        hit["bomb"] += 1
        return []

    sd._studio_runs_near = bomb
    sd.precise_studio_time = lambda ffmpeg, video, t, want_studio=True, **k: (59.0 if t < 100 else 200.0,
                                                                             "테스트")
    sd.probe_fps = lambda *a, **k: 30.0
    try:
        found = [{"no": 1, "찾음": True, "start": 60.0, "end": 199.0}]
        out, lines = sd.refine_segments(found, "ffmpeg", "video.mp4", total=300.0,
                                        min_len=20.0, studio_rows=rows)
        check("studio_rows 면 _studio_runs_near 호출 0", hit["bomb"] == 0, hit)
        check("끝 — 스튜디오 첫 프레임(200.0) - 0.1 = 199.9",
              abs(float(out[0]["end"]) - 199.9) < 0.05, out[0]["end"])
        check("시작 — 스튜디오 화면부터(59.0)", abs(float(out[0]["start"]) - 59.0) < 0.05, out[0]["start"])
    finally:
        sd._studio_runs_near, sd.precise_studio_time, sd.probe_fps = old_runs, old_precise, old_fps


# ================================================================ 6) blur 저해상도
def test_blur_lowres():
    section("6) 9:16 blur 배경 — 270×480 boxblur=6:2 → 확대 (미리보기 동일)")
    S = sm.load_settings()
    S["화면모드"] = "blur"
    L = sm.compute_layout(S, (1920, 1080), None, None, None)
    g = sm.build_filter([None, None, None], False, S, L)
    check("blur — 270×480 에서 흐림", "scale=270:480:force_original_aspect_ratio=increase" in g
          and "crop=270:480,boxblur=6:2" in g, g[:400])
    check("blur — 확대 scale=1080:1920:flags=bilinear", "scale=1080:1920:flags=bilinear" in g, "")
    check("blur — boxblur=25:5 없음", "boxblur=25:5" not in g, "")
    pv_src = inspect.getsource(sm._preview_ffmpeg)
    check("미리보기(_preview_ffmpeg) 가 같은 build_filter 사용", "build_filter(" in pv_src, "")
    pp_src = inspect.getsource(sm._preview_pillow)
    check("Pillow 미리보기도 1/4 크기에서 흐림", "W // 4" in pp_src and "GaussianBlur(6)" in pp_src, "")


# ================================================================ 7) qsv · amf
def test_qsv_amf():
    section("7) 노트북 내장 GPU — h264_qsv(인텔) · h264_amf(AMD)")

    class R:
        def __init__(self, rc):
            self.returncode = rc
            self.stdout = ""
            self.stderr = ""

    saved = (sm.ffmpeg_has_encoder, sm.subprocess.run, sm._enc_test_cache.copy(),
             set(sm._GPU_BROKEN), sm._nvenc_broken)
    calls = []

    def has_enc(ffmpeg, name="h264_nvenc"):
        return name in ("h264_qsv", "h264_amf")

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        name = [c for c in cmd if c.startswith("h264_")][0]
        return R(0 if name in ("h264_qsv", "h264_amf") else 1)

    try:
        sm.ffmpeg_has_encoder = has_enc
        sm.subprocess.run = fake_run
        sm._enc_test_cache.clear()
        sm._GPU_BROKEN.clear()
        sm._nvenc_broken = False
        check("qsv_works — 실제 인코딩 프로브 성공", sm.qsv_works("ffmpeg") is True, "")
        check("qsv 프로브 명령에 -c:v h264_qsv", any("-c:v" in c and "h264_qsv" in c for c in calls), calls[:2])
        check("amf_works — 실제 인코딩 프로브 성공", sm.amf_works("ffmpeg") is True, "")
        check("amf 프로브 명령에 -c:v h264_amf", any("-c:v" in c and "h264_amf" in c for c in calls), calls[:4])
        sm._enc_test_cache.clear()
        sm._nvenc_broken = False
        enc = sm.video_encoder("ffmpeg", {"영상인코더": "자동"})
        check("video_encoder — nvenc 없으면 인텔 qsv", enc == "h264_qsv", enc)
        sm._GPU_BROKEN.add("h264_qsv")
        enc2 = sm.video_encoder("ffmpeg", {"영상인코더": "자동"})
        check("video_encoder — qsv 실패를 기억하면 AMD amf", enc2 == "h264_amf", enc2)
        sm._GPU_BROKEN.add("h264_amf")
        enc3 = sm.video_encoder("ffmpeg", {"영상인코더": "자동"})
        check("video_encoder — 둘 다 실패면 libx264", enc3 == "libx264", enc3)
        sm._GPU_BROKEN.clear()
        check("CPU 설정이면 libx264", sm.video_encoder("ffmpeg", {"영상인코더": "cpu"}) == "libx264", "")
    finally:
        sm.ffmpeg_has_encoder, sm.subprocess.run = saved[0], saved[1]
        sm._enc_test_cache.clear()
        sm._enc_test_cache.update(saved[2])
        sm._GPU_BROKEN.clear()
        sm._GPU_BROKEN.update(saved[3])
        sm._nvenc_broken = saved[4]

    q = sm.encoder_args("h264_qsv", {"crf": 20})
    check("encoder_args qsv — -global_quality 20", "-c:v" in q and "h264_qsv" in q
          and "-global_quality" in q and "20" in q, q)
    a = sm.encoder_args("h264_amf", {"crf": 20})
    check("encoder_args amf — -quality speed · -qp_i/-qp_p 20", "h264_amf" in a and "speed" in a
          and "-qp_i" in a and "-qp_p" in a and a.count("20") >= 2, a)
    check("encoder_label — qsv·amf", "qsv" in sm.encoder_label("h264_qsv")
          and "amf" in sm.encoder_label("h264_amf"), sm.encoder_label("h264_qsv"))
    check("make_short — 실패한 GPU 인코더를 _GPU_BROKEN 에 기억",
          "_GPU_BROKEN.add(name)" in inspect.getsource(sm.make_short), "")


# ================================================================ 8) UI 반응속도
def test_ui_responsive():
    section("8) UI — stop 대기 축소 · 길이 비동기 · 낮은 우선순위 · 디바운스 · 로그")
    # preview_player.stop — wait 0.2 → kill, join 0.3
    psrc = inspect.getsource(pv.PreviewPlayer.stop)
    check("preview_player.stop — wait(0.2)", "proc.wait(timeout=0.2)" in psrc, "")
    check("preview_player.stop — join(0.3)", "thread.join(timeout=0.3)" in psrc, "")
    check("preview_player.stop — 예전 wait(2)·join(1.5) 없음",
          "timeout=2)" not in psrc and "timeout=1.5" not in psrc, "")

    class Proc:
        def __init__(self):
            self.killed = False
            self.waits = []

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            self.waits.append(timeout)
            raise pv.subprocess.TimeoutExpired("x", timeout or 0)

        def kill(self):
            self.killed = True

        stdout = None

    p = pv.PreviewPlayer()
    proc = Proc()
    p._video = proc
    t0 = time.time()
    ok = p.stop()
    dt = time.time() - t0
    check("PreviewPlayer.stop — 바로 돌아옴(<0.6초) · kill 호출", ok and proc.killed and dt < 0.6,
          (proc.killed, round(dt, 3)))

    # preview_play.stop
    ppsrc = inspect.getsource(pp.stop)
    check("preview_play.stop — wait(0.2) → kill", "proc.wait(timeout=0.2)" in ppsrc
          and "proc.kill()" in ppsrc and "timeout=3" not in ppsrc, "")
    p2 = Proc()
    h = {"프로세스": p2}
    t0 = time.time()
    ok2 = pp.stop(h)
    dt2 = time.time() - t0
    check("preview_play.stop — 바로 돌아옴(<0.4초) · kill 호출", ok2 and p2.killed and dt2 < 0.4,
          (p2.killed, round(dt2, 3)))

    # 길이 읽기 비동기 (mode_ui)
    d = _tmp("dur")
    vid = d / "v.mp4"
    vid.write_bytes(b"x" * 100)
    ev = threading.Event()

    class QApp:
        def __init__(self):
            self.q = queue.Queue()
            self.ffprobe = "ffprobe"

    class Lab:
        def __init__(self):
            self.text = ""
            self.calls = []

        def configure(self, **kw):
            self.calls.append(kw)
            if "text" in kw:
                self.text = kw["text"]

    pan = object.__new__(mode_ui.LandscapePanel)
    pan.v = {"video": base122.FakeVar(str(vid))}
    pan.app = QApp()
    pan.l_dur = Lab()
    old_dur, old_size = sm.video_duration, sm.probe_size
    try:
        sm.video_duration = lambda probe, p: (ev.wait(2.0) and 125.0) or None
        sm.probe_size = lambda probe, p: (1920, 1080)
        t0 = time.time()
        mode_ui.LandscapePanel.show_duration(pan)
        dt = time.time() - t0
        check("mode_ui.show_duration — 화면 스레드가 안 기다림(<0.1초)", dt < 0.1, round(dt, 3))
        ev.set()
        got = None
        for _ in range(100):
            try:
                kind, fn = pan.app.q.get(timeout=0.05)
            except queue.Empty:
                continue
            if kind == "call":
                got = fn
                break
        check("mode_ui.show_duration — 큐로 결과 반영", got is not None, got)
        if got:
            got()
        check("길이·해상도 글자", "2:05" in pan.l_dur.text and "1920x1080" in pan.l_dur.text,
              pan.l_dur.text)
        check("_total 기록", pan._total == (str(vid), 125.0), pan._total)
    finally:
        sm.video_duration, sm.probe_size = old_dur, old_size

    sy = inspect.getsource(APP_MOD.App.show_duration)
    check("ShortsMaker.show_duration — 스레드+큐", "threading.Thread" in sy and "self.q.put" in sy
          and "sm.video_duration(ffprobe, v)" in sy, "")

    # ffmpeg 자식 낮은 우선순위
    ck = sd.child_kwargs()
    check("studio_detect.child_kwargs — POSIX preexec_fn nice", "preexec_fn" in ck
          or os.name == "nt", ck)
    if "preexec_fn" in ck:
        try:
            ck["preexec_fn"]()
            check("nice 자식 함수 실행 OK", True)
        except Exception as e:  # noqa: BLE001
            check("nice 자식 함수 실행 OK", False, str(e))
    check("BELOW_NORMAL_PRIORITY_CLASS 정의", "BELOW_NORMAL_PRIORITY_CLASS = 0x00004000" in text_of("studio_detect.py")
          and "BELOW_NORMAL_PRIORITY_CLASS = 0x00004000" in text_of("shorts_maker.py"), "")
    check("run_tracked — 사진·인코딩 경로 전부 우선순위 적용", "creationflags" in inspect.getsource(sm.tracked_popen)
          and "preexec_fn" in inspect.getsource(sm.tracked_popen), "")
    cap = {}
    real_popen = sm.subprocess.Popen
    try:
        class FakeP:
            def poll(self):
                return 0
        def fake_popen(cmd, **kw):
            cap.update(kw)
            return FakeP()
        sm.subprocess.Popen = fake_popen
        sm._ACTIVE_PROCS.clear()
        pproc = sm.tracked_popen(["echo", "x"], creationflags=sm.NOWIN)
        sm._ACTIVE_PROCS.discard(pproc)
    finally:
        sm.subprocess.Popen = real_popen
    check("tracked_popen — POSIX 는 preexec_fn 을 넘김", ("preexec_fn" in cap) or os.name == "nt", cap)
    check("tracked_popen — 윈도우면 creationflags 에 BELOW_NORMAL 포함",
          ("creationflags" in cap and (int(cap["creationflags"]) & sm.BELOW_NORMAL_PRIORITY_CLASS) != 0)
          or os.name != "nt", cap)

    # FlowRow _on_configure 40ms 디바운스
    srcw = text_of("ui_widgets.py")
    check("FlowRow._on_configure — after(40, _reflow_configured)", "self.after(40, self._reflow_configured)" in srcw, "")
    evs = []

    class FakeFlow:
        _cw = 0
        _cfg_job = None
        def after(self, ms, fn):
            evs.append(("after", ms))
            return "job1"
        def after_cancel(self, job):
            evs.append(("cancel", job))
        def _reflow_configured(self):
            evs.append(("reflow",))
        def reflow(self):
            evs.append(("sync",))
    ff = FakeFlow()
    uw.FlowRow._on_configure(ff, SimpleNamespace(width=400))
    check("첫 Configure — 40ms 예약", evs == [("after", 40)] and ff._cfg_job == "job1", evs)
    uw.FlowRow._on_configure(ff, SimpleNamespace(width=400))
    check("같은 폭이면 다시 안 함", evs == [("after", 40)], evs)
    uw.FlowRow._on_configure(ff, SimpleNamespace(width=520))
    check("폭이 바뀌면 이전 예약 취소 후 다시 40ms",
          ("cancel", "job1") in evs and evs[-1] == ("after", 40), evs)

    # log() 중복 append 제거
    obj = object.__new__(APP_MOD.App)
    obj._log_lines = []
    obj.logbox = None
    obj.mode = "shorts"
    obj._tab_views = {}
    APP_MOD.App.log(obj, "한 줄")
    check("log() — _log_lines 에 한 번만", obj._log_lines == ["한 줄"], obj._log_lines)
    check("log 소스에 _log_lines.append 없음", "_log_lines.append" not in inspect.getsource(APP_MOD.App.log), "")


# ================================================================ 9) fa.scan 240초 청크
def test_scan_chunks():
    section("9) fa.scan — 240초 청크로 나눠 뽑기 (RAM 스파이크 완화)")
    calls = []
    old_grab, old_scan_frames = sd.grab_frames, fa.scan_frames
    try:
        def fake_grab(ffmpeg, video, t0, t1, fps=2.0, size=None, timeout=None):
            calls.append((round(float(t0), 2), round(float(t1), 2)))
            n = max(1, int((float(t1) - float(t0)) * float(fps)))
            return [(float(t0) + i / float(fps), None) for i in range(n)]

        def fake_scan_frames(frames, **kw):
            return [(round(float(t), 3), True, 0.5) for t, _ in frames]

        sd.grab_frames, fa.scan_frames = fake_grab, fake_scan_frames
        rows = fa.scan("ffmpeg", "v.mp4", 0.0, 600.0, fps=2.0)
        check("600초 → 240+240+120 세 번", calls == [(0.0, 240.0), (240.0, 480.0), (480.0, 600.0)], calls)
        check("행 수 1200", len(rows) == 1200, len(rows))
        check("시각 오름차순·중복 없음",
              all(rows[i][0] < rows[i + 1][0] for i in range(len(rows) - 1)), "")
        calls.clear()
        rows2 = fa.scan("ffmpeg", "v.mp4", 0.0, 60.0, fps=2.0)
        check("짧은 구간(60초)은 한 번에", calls == [(0.0, 60.0)] and len(rows2) == 120, (calls, len(rows2)))
    finally:
        sd.grab_frames, fa.scan_frames = old_grab, old_scan_frames


def main():
    print("쇼츠 메이커 v2.2.0 검사")
    prev.main()
    print()
    test_version_and_icon()
    test_face_session_opts()
    test_face_dynamic_canvas()
    test_rows_sharing()
    test_boundary_strips_and_hwaccel()
    test_studio_refine_bands()
    test_blur_lowres()
    test_qsv_amf()
    test_ui_responsive()
    test_scan_chunks()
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
