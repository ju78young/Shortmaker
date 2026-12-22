# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2.0.2 검사 — 얼굴 등록(한글 경로) · 모델 준비 상태 · 등록 장수·실패 이유

  쓰는 법:  sh /workspace/work/sm148_env.sh tests_v202.py   (화면 검사는 Xvfb/DISPLAY 필요)

  확인하는 것
    1) 버전 v2.0.2 · 릴리즈 노트 · 버전 이력 · README · 사용법 · .gitignore
    2) 모델 폴더 — 기본 `face_models/` · 예전 `얼굴모델/` 자동 이동 · 새 폴더 우선
    3) 비-ASCII(한글) 경로 — 8.3 짧은 경로 우선 · 임시 ASCII 복사본 · 로더 실패 안내
    4) EXIF 회전 사진 — 바로 세워 검출(눕힌 채면 0개) · 실제 ONNX 등록
    5) 엔진 상태 — cv2_ok·yunet_ok·sface_ok·크기·줄·문제·수동 배치 경로
    6) 내려받기 실패 — 파일별 이유와 직접 넣을 폴더 안내
    7) 등록 한도 40장 · 실패 이유 문구 · 엔진 오류 시 실패 목록
    8) 화면 — 등록 장수/엔진 줄/결과 줄 · [🧹 모두 지우기] · 잘림 없음 · 사진(shots_v202)
"""
import importlib
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tests_v201 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section

import shorts_maker as sm          # noqa: E402
import face_anchor as fa           # noqa: E402

SHOTS = HERE / "shots_v202"
clipped = prev.clipped


def text_of(path):
    return (HERE / path).read_text(encoding="utf-8")


def fake_model_dir(base, size=4096):
    """모델 파일 두 개를 든 폴더 (내용은 의미 없음 — 크기만 1000바이트 넘으면 됩니다)"""
    d = Path(base) / fa.MODEL_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    for _kind, (name, _url) in fa.MODEL_FILES.items():
        (d / name).write_bytes(b"\0" * size)
    return d


# ================================================================ 1) 버전·문서
def test_version_docs():
    section("1) 버전 v2.0.2 · 릴리즈 노트 · 버전 이력 · README · 사용법 · .gitignore")
    check("APP_VERSION = 2.0.2 이상", sm.APP_VERSION in ("2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), sm.APP_VERSION)
    import build_installer as bi
    check("빌드 버전 2.0.2 이상", bi.VERSION in ("2.0.2", "2.0.3", "2.0.4", "2.1.0", "2.1.1", "2.1.2", "2.1.3", "2.1.4", "2.1.5", "2.1.6", "2.1.7", "2.1.8", "2.1.9", "2.2.0", "2.3.0", "2.3.1"), bi.VERSION)
    import updater
    check("업데이트 확인 버전 = 앱 버전", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)

    notes = HERE / "docs/release-notes-v2.0.2.md"
    check("릴리즈 노트 있음", notes.is_file())
    if notes.is_file():
        t = notes.read_text(encoding="utf-8")
        for need, why in (("face_models", "영문 폴더"), ("얼굴모델", "예전 폴더"),
                          ("GetShortPathNameW", "8.3 짧은 경로"), ("exif_transpose", "EXIF"),
                          ("40", "등록 한도"), ("권장", "권장 장수"),
                          ("OpenCV", "엔진 상태"), ("YuNet", "YuNet"), ("SFace", "SFace"),
                          ("모두 지우기", "모두 지우기")):
            check(f"노트 — {why}", need in t, need)
    vh = text_of("docs/version-history.md")
    check("버전 이력에 v2.0.2", "| v2.0.2 |" in vh)
    check("버전 이력 — 한글 경로", "한글 경로" in vh or "face_models" in vh)
    check("버전 이력 — EXIF", "EXIF" in vh)
    readme = text_of("README.md")
    check("README 제목 v2.0.2 이상",
          readme.splitlines()[0].rstrip().endswith(("v2.0.2", "v2.0.3", "v2.0.4", "v2.1.0", "v2.1.1", "v2.1.2", "v2.1.3", "v2.1.4", "v2.1.5", "v2.1.6", "v2.1.7", "v2.1.8", "v2.1.9", "v2.2.0", "v2.3.0", "v2.3.1")),
          readme.splitlines()[0])
    for need, why in (("face_models", "README 폴더"), ("GetShortPathNameW", "README 8.3"),
                      ("등록됨", "README 장수"), ("모두 지우기", "README 모두 지우기"),
                      ("exif_transpose", "README EXIF")):
        check(f"README — {why}", need in readme, need)
    use = text_of("사용법.txt")
    check("사용법 제목 v2.0.2 이상",
          use.splitlines()[0].strip() in ("쇼츠 메이커 v2.1.5 사용법", "쇼츠 메이커 v2.1.6 사용법", "쇼츠 메이커 v2.1.7 사용법", "쇼츠 메이커 v2.1.8 사용법", "쇼츠 메이커 v2.1.9 사용법", "쇼츠 메이커 v2.2.0 사용법", "쇼츠 메이커 v2.3.0 사용법", "쇼츠 메이커 v2.3.1 사용법",
                                          "쇼츠 메이커 v2.0.2 사용법",
                                          "쇼츠 메이커 v2.0.3 사용법",
                                          "쇼츠 메이커 v2.0.4 사용법",
                                          "쇼츠 메이커 v2.1.0 사용법",
                                          "쇼츠 메이커 v2.1.1 사용법", "쇼츠 메이커 v2.1.2 사용법", "쇼츠 메이커 v2.1.3 사용법"),
          use.splitlines()[0])
    check("사용법 — 얼굴 등록 설명", "face_models" in use and "40장" in use)
    mac = text_of("맥_사용법.txt")
    check("맥_사용법 v2.0.2 이상",
          mac.splitlines()[0].strip().startswith(("쇼츠 메이커 v2.1.5", "쇼츠 메이커 v2.1.6", "쇼츠 메이커 v2.1.7", "쇼츠 메이커 v2.1.8", "쇼츠 메이커 v2.1.9", "쇼츠 메이커 v2.2.0", "쇼츠 메이커 v2.3.0", "쇼츠 메이커 v2.3.1",
                                                 "쇼츠 메이커 v2.0.2",
                                                 "쇼츠 메이커 v2.0.3",
                                                 "쇼츠 메이커 v2.0.4",
                                                 "쇼츠 메이커 v2.1.0",
                                                 "쇼츠 메이커 v2.1.1", "쇼츠 메이커 v2.1.2", "쇼츠 메이커 v2.1.3", "쇼츠 메이커 v2.1.4")), )
    gi = text_of(".gitignore")
    check(".gitignore — face_models", "face_models/" in gi)
    check(".gitignore — 예전 얼굴모델도 그대로", "얼굴모델/" in gi)

    src = text_of("face_anchor.py")
    check("코드 — MODEL_DIR_NAME 영문", 'MODEL_DIR_NAME = "face_models"' in src)
    check("코드 — 예전 폴더 목록", "LEGACY_MODEL_DIR_NAMES" in src)
    check("코드 — safe_model_path", "def safe_model_path" in src)
    check("코드 — GetShortPathNameW", "GetShortPathNameW" in src)
    check("코드 — exif_transpose", "ImageOps.exif_transpose" in src)
    mui = text_of("mode_ui.py")
    check("mode_ui — 등록 장수", "등록됨:" in mui)
    check("mode_ui — 엔진 상태", "엔진 상태:" in mui or 'st.get("줄")' in mui)
    check("mode_ui — 모두 지우기", "def clear_face_photos" in mui and "모두 지우기" in mui)
    bs = text_of("bootstrap.py")
    check("bootstrap — 얼굴 준비 상태 기록", "fa.download_models(progress=log)" in bs)


# ================================================================ 2) 모델 폴더
def test_model_folder():
    section("2) 모델 폴더 — face_models 기본 · 예전 얼굴모델 자동 이동")
    check("기본 폴더 이름", fa.MODEL_DIR_NAME == "face_models", fa.MODEL_DIR_NAME)
    check("예전 이름 목록", "얼굴모델" in fa.LEGACY_MODEL_DIR_NAMES, fa.LEGACY_MODEL_DIR_NAMES)

    base = Path(tempfile.mkdtemp(prefix="sm202_models_"))
    legacy = base / "얼굴모델"
    legacy.mkdir()
    for _kind, (name, _url) in fa.MODEL_FILES.items():
        (legacy / name).write_bytes(b"\0" * 4096)
    check("예전 폴더만 있어도 준비됨", fa.models_ready(base) is True)
    check("예전 폴더 파일을 찾음", fa.model_path("yunet", base).parent.name == "얼굴모델",
          fa.model_path("yunet", base))
    moved = fa.migrate_legacy_models(base)
    check("옮긴 파일 2개", len(moved) == 2, moved)
    check("새 폴더로 옮겨짐", (base / "face_models" / fa.MODEL_FILES["yunet"][0]).is_file())
    check("예전 폴더 사라짐(빈 폴더)", not legacy.exists())
    check("이미 있으면 다시 안 옮김", fa.migrate_legacy_models(base) == [])
    check("옮긴 뒤에도 준비됨", fa.models_ready(base) is True)

    # 새 폴더에 이미 있으면 예전 폴더 파일을 덮어쓰지 않음
    base2 = Path(tempfile.mkdtemp(prefix="sm202_models2_"))
    new = fake_model_dir(base2, size=5000)
    legacy2 = base2 / "얼굴모델"
    legacy2.mkdir()
    for _kind, (name, _url) in fa.MODEL_FILES.items():
        (legacy2 / name).write_bytes(b"\1" * 4096)
    fa.migrate_legacy_models(base2)
    size_now = (new / fa.MODEL_FILES["yunet"][0]).stat().st_size
    check("새 폴더 파일은 그대로", size_now == 5000, size_now)
    check("새 폴더를 먼저 씀", fa.model_path("yunet", base2).parent == new)

    # 임시 폴더를 보더라도 프로그램 폴더의 모델을 끌어와 옮기지 않음 (v2.0.2 버그 방지)
    real = fa.model_dir()
    before = {p.name: p.stat().st_size for p in real.iterdir() if p.is_file()} if real.is_dir() else {}
    tmp_base = Path(tempfile.mkdtemp(prefix="sm202_steal_"))
    fa.engine_state(tmp_base)
    fa.register([], base=tmp_base)
    after = {p.name: p.stat().st_size for p in real.iterdir() if p.is_file()} if real.is_dir() else {}
    check("임시 폴더 검사 뒤에도 프로그램 모델 그대로", before == after,
          (before, after))


# ================================================================ 3) 비-ASCII 경로
def test_non_ascii_path():
    section("3) 비-ASCII(한글) 경로 — 8.3 짧은 경로 · 임시 ASCII 복사본 · 실패 안내")
    tmp = Path(tempfile.mkdtemp(prefix="sm202_kr_"))
    base = tmp / "홍길동"                       # 계정명이 한글인 PC
    kr = base / "얼굴모델"
    kr.mkdir(parents=True)
    name = fa.MODEL_FILES["yunet"][0]
    (kr / name).write_bytes(b"\0" * 5000)
    p = kr / name

    old_win = fa._is_windows
    old_short = fa._win_short_path
    try:
        fa._SAFE_PATH_CACHE.clear()
        check("맥·리눅스는 그대로", fa.safe_model_path(p) == str(p), fa.safe_model_path(p))

        fa._is_windows = lambda: True
        fa._SAFE_PATH_CACHE.clear()
        fa._win_short_path = lambda _p: None            # 짧은 경로를 못 얻는 PC
        out = fa.safe_model_path(p)
        check("윈도우 한글 경로 → ASCII", out.isascii() and Path(out).is_file(), out)
        check("임시 폴더 복사본", "shortmaker_face_models" in out, out)
        check("내용·크기 그대로", Path(out).stat().st_size == 5000,
              Path(out).stat().st_size)
        mtime = Path(out).stat().st_mtime
        check("다시 부르면 같은 경로", fa.safe_model_path(p) == out)
        check("두 번 복사하지 않음", Path(out).stat().st_mtime == mtime)

        fa._SAFE_PATH_CACHE.clear()
        fa._win_short_path = lambda _p: "C:\\PROGRA~1\\SHORTM~1\\yunet.onnx"
        check("8.3 짧은 경로를 먼저", fa.safe_model_path(p) == "C:\\PROGRA~1\\SHORTM~1\\yunet.onnx",
              fa.safe_model_path(p))

        fa._SAFE_PATH_CACHE.clear()
        fa._win_short_path = old_short
        paths = fa._load_paths("yunet", base)
        check("열어 볼 경로 후보에 원래 경로도", str(p) in paths, paths)
        check("첫 후보는 ASCII", paths[0].isascii(), paths)
    finally:
        fa._is_windows = old_win
        fa._win_short_path = old_short
        fa._SAFE_PATH_CACHE.clear()

    # 모델이 깨져 있으면 어느 파일·폴더인지 알려 줌
    bad = Path(tempfile.mkdtemp(prefix="sm202_badmodel_"))
    fake_model_dir(bad, size=2048)
    err = ""
    try:
        fa.make_detector(bad)
    except Exception as e:
        err = str(e)
    check("깨진 모델 — 오류로 알림", "얼굴 탐지 모델" in err, err[:60])
    check("깨진 모델 — 폴더 안내", "face_models" in err or "다시 받아" in err, err[:200])
    err2 = ""
    try:
        fa.make_embedder(bad)
    except Exception as e:
        err2 = str(e)
    check("깨진 모델(SFace) — 오류로 알림", "얼굴 인식 모델" in err2, err2[:60])


# ================================================================ 4) EXIF 회전
def _draw_face(size=(320, 180), r=55):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (40, 40, 45))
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


def test_exif_photo():
    section("4) EXIF 회전 사진 — 눕혀 저장된 휴대폰 사진도 얼굴을 찾습니다")
    import numpy as np
    from PIL import Image

    tmp = Path(tempfile.mkdtemp(prefix="sm202_exif_"))
    up = _draw_face()
    # orientation 1 (회전 없음)
    plain = tmp / "plain.jpg"
    up.save(plain, quality=95)
    check("회전 없음 — 가로 그대로", fa._photo_rgb(plain).shape == (180, 320, 3),
          fa._photo_rgb(plain).shape)

    # 휴대폰 세로 사진: 픽셀은 90° 돌아가 있고 EXIF 6 이 '돌려서 보라'고 알려 줌
    stored = up.rotate(90, expand=True)
    phone = tmp / "phone.jpg"
    ex = Image.Exif()
    ex[0x0112] = 6
    stored.save(phone, exif=ex, quality=95)
    check("저장된 픽셀은 세로", Image.open(phone).size == (180, 320), Image.open(phone).size)
    check("EXIF 회전을 풀어 바로 세움", fa._photo_rgb(phone).shape == (180, 320, 3),
          fa._photo_rgb(phone).shape)

    if not (fa.has_cv2() and fa.models_ready()):
        print("  (OpenCV·얼굴 모델이 없어 실제 검출은 건너뜀)")
        return
    det = fa.make_detector()
    raw = np.asarray(Image.open(phone).convert("RGB"))
    check("눕힌 채로는 얼굴 0개", len(det(raw)) == 0, len(det(raw)))
    check("바로 세우면 얼굴 1개", len(det(fa._photo_rgb(phone))) >= 1,
          len(det(fa._photo_rgb(phone))))

    base = Path(tempfile.mkdtemp(prefix="sm202_exif_reg_"))
    added, failed = fa.register([phone], base=base)
    check("EXIF 사진도 등록됨", len(added) == 1 and not failed, (len(added), failed))


# ================================================================ 5) 엔진 상태
def test_engine_state():
    section("5) 엔진 상태 — cv2_ok · yunet_ok · sface_ok · 크기 · 줄 · 수동 배치 경로")
    st = fa.engine_state()
    for key in ("cv2", "모델", "등록", "준비", "안내",
                "cv2_ok", "yunet_ok", "sface_ok", "yunet_size", "sface_size",
                "줄", "항목", "문제", "모델폴더", "수동"):
        check(f"engine_state — {key}", key in st, list(st))
    line = st.get("줄") or ""
    for need in ("OpenCV", "YuNet", "SFace", "✓"):
        check(f"상태 줄 — {need}", need in line, line)
    names = [i.get("이름") for i in (st.get("항목") or [])]
    check("항목 네 개(정밀 포함)", len(names) == 4 and "SCRFD+ArcFace" in names, names)
    check("모델 폴더 이름", str(st.get("모델폴더") or "").endswith("face_models"),
          st.get("모델폴더"))
    if st.get("yunet_ok"):
        check("YuNet 크기 표시", "KB" in line or "MB" in line, line)

    # 모델이 하나도 없는 PC — 안내에 받는 곳·직접 넣을 폴더
    old_legacy = fa.legacy_model_dirs
    tmp = Path(tempfile.mkdtemp(prefix="sm202_empty_"))
    fa.legacy_model_dirs = lambda base=None: []
    try:
        st2 = fa.engine_state(tmp)
    finally:
        fa.legacy_model_dirs = old_legacy
    check("빈 PC — 준비 안 됨", st2["준비"] is False)
    check("빈 PC — 문제 목록", "YuNet" in st2["문제"] and "SFace" in st2["문제"], st2["문제"])
    check("빈 PC — 상태 줄 ✗", "✗" in st2["줄"], st2["줄"])
    note = st2.get("안내") or ""
    check("빈 PC — 받는 곳 안내", "opencv_zoo" in note, note)
    check("빈 PC — 직접 넣을 폴더", str(tmp) in note, note[:200])
    check("빈 PC — 준비 단추 안내", "얼굴 인식 준비" in note, note)


# ================================================================ 6) 내려받기 실패
def test_download_failure():
    section("6) 내려받기 실패 — 파일별 이유 + 직접 넣을 폴더")
    import urllib.request
    tmp = Path(tempfile.mkdtemp(prefix="sm202_dl_"))
    old_open = urllib.request.urlopen
    old_legacy = fa.legacy_model_dirs
    fa.legacy_model_dirs = lambda base=None: []
    msgs = []

    class _Resp:
        def __init__(self, data):
            self._data = data
            self.headers = {"content-length": str(len(data))}

        def read(self, n=-1):
            data, self._data = self._data, b""
            return data

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(url, timeout=60):
        if "sface" in url:
            raise OSError("사내망에서 github.com 차단")
        return _Resp(b"\2" * 2048)

    try:
        urllib.request.urlopen = fake_open
        err = ""
        try:
            fa.download_models(progress=msgs.append, base=tmp)
        except Exception as e:
            err = str(e)
        check("실패를 오류로 알림", "받지 못했습니다" in err, err[:80])
        check("실패 이유 담김", "사내망에서 github.com 차단" in err, err[:200])
        check("받는 곳 안내", "opencv_zoo" in err, err[:300])
        check("직접 넣을 폴더", str(fa.model_dir(tmp)) in err, err[-160:])
        check("받은 파일은 남김", (fa.model_dir(tmp) / fa.MODEL_FILES["yunet"][0]).is_file())
        check("진행 기록에 파일 이름", any("sface" in m for m in msgs), msgs[:3])
    finally:
        urllib.request.urlopen = old_open
        fa.legacy_model_dirs = old_legacy


# ================================================================ 7) 등록 한도·실패 이유
def test_register_limits():
    section("7) 등록 한도 40장 · 실패 이유 · 엔진 오류")
    from PIL import Image
    import face_anchor as fa2

    base = Path(tempfile.mkdtemp(prefix="sm202_limit_"))
    src = base / "src"
    src.mkdir()
    photos = []
    for i in range(fa2.FACE_KEEP + 2):
        p = src / f"face_{i:02d}.png"
        Image.new("RGB", (24, 24), (i, i, i)).save(p)
        photos.append(p)

    def det(rgb):
        return [(1.0, 1.0, 20.0, 20.0, None)]

    def emb(rgb, face):
        return [1.0, 0.0]

    added, failed = fa2.register(photos, base=base, detector=det, embedder=emb)
    check("40장까지 등록", len(added) == fa2.FACE_KEEP, len(added))
    check("넘친 장수는 실패로", len(failed) == 2, len(failed))
    check("한도 문구", all("40장" in why for _p, why in failed), failed)
    check("등록 장수 = 40", fa2.count(base) == 40, fa2.count(base))

    # 얼굴 없는 사진 — 이유를 자세히 (빈 등록함에서)
    base_empty = Path(tempfile.mkdtemp(prefix="sm202_noface_"))
    none_det = lambda rgb: []                                   # noqa: E731
    p = src / "no_face.png"
    Image.new("RGB", (24, 24), (0, 0, 0)).save(p)
    added2, failed2 = fa2.register([p], base=base_empty, detector=none_det, embedder=emb)
    check("얼굴 없음 — 실패", not added2 and len(failed2) == 1, failed2)
    why = failed2[0][1] if failed2 else ""
    check("얼굴 없음 — 이유 문구", "얼굴을 찾지 못했습니다" in why, why)
    check("얼굴 없음 — 다른 사진 안내", "다른 사진" in why, why)

    # 엔진을 아예 못 여는 경우 — 파일마다 이유를 돌려줌 (예외로 멈추지 않음)
    bad = Path(tempfile.mkdtemp(prefix="sm202_engine_"))
    fake_model_dir(bad, size=1024)
    added3, failed3 = fa2.register([p], base=bad)
    check("엔진 오류 — 예외 없이 실패 목록", not added3 and len(failed3) == 1, failed3)
    check("엔진 오류 — 이유 문구", "엔진을 준비하지 못했습니다" in (failed3[0][1] if failed3 else ""),
          failed3)


# ================================================================ 8) 화면
def test_screen():
    section("8) 화면 — 등록 장수/엔진 줄/결과 줄 · 모두 지우기 · 잘림 없음")
    import tkinter as tk
    import mode_ui as mu

    mod = prev.load_app()
    root = None
    old_ini = sm.설정파일
    real_register, real_count, real_clear = fa.register, fa.count, fa.clear
    real_state = fa.engine_state
    real_yes = mu.messagebox.askyesno
    real_warn = mu.messagebox.showwarning
    warns = []
    try:
        tmp = Path(tempfile.mkdtemp(prefix="sm202_state_"))
        mod.STATE_FILE = tmp / "창설정.json"
        mod.STATE_FILE.write_text('{"tab": "land", "layout": "2"}', encoding="utf-8")
        sm.설정파일 = tmp / "설정.ini"
        sm.invalidate_settings_cache()
        root = tk.Tk()
        app = mod.App(root)
        root.geometry("1440x900+0+0")
        prev.pump(root, 60)
        app.set_mode("land")
        prev.pump(root, 40)
        lp = app.land_panel
        lp.toggle_adv(True)
        prev.pump(root, 30)

        count_txt = lp.face_count.get()
        check("등록 장수 줄", "40장" in count_txt and "권장" in count_txt, count_txt)
        check("등록 장수 줄 — N / 40 형식", " / 40" in count_txt, count_txt)
        engine_txt = lp.face_engine.get()
        check("엔진 줄 — OpenCV", "OpenCV" in engine_txt, engine_txt)
        check("엔진 줄 — YuNet·SFace", "YuNet" in engine_txt and "SFace" in engine_txt, engine_txt)
        check("모두 지우기 단추", "모두 지우기" in lp.b_face_clear.cget("text"),
              lp.b_face_clear.cget("text"))
        check("결과 줄은 처음엔 숨김", lp.l_face_status.winfo_manager() == "",
              lp.face_status.get())

        # 실패한 등록 — 이유가 상태 줄과 안내 창에
        def fake_register(paths, base=None, detector=None, embedder=None, log=None):
            return [], [(str(paths[0]), "사진에서 얼굴을 찾지 못했습니다 (얼굴이 작거나 흐리면 다른 사진으로)")]

        fa.register = fake_register
        fa.engine_state = lambda *a, **k: dict(real_state(), 등록=0, 준비=True,
                                               cv2=True, 모델=True)
        mu.messagebox.showwarning = lambda *a, **k: warns.append(a)
        photo = tmp / "사진.jpg"
        photo.write_bytes(b"\0")
        lp.register_face_photos([photo])
        for _ in range(60):
            root.update()
            time.sleep(0.03)
        status = lp.face_status.get()
        check("실패 결과 — 상태 줄", "실패" in status, status)
        check("실패 결과 — 파일 이름", "사진.jpg" in status, status)
        check("실패 결과 — 이유", "얼굴을 찾지 못했습니다" in status, status)
        check("실패 결과 — 안내 창", len(warns) == 1, warns)
        check("결과 줄 보임", lp.l_face_status.winfo_manager() != "")

        # 성공한 등록
        fa.engine_state = real_state
        fa.register = lambda paths, base=None, detector=None, embedder=None, log=None: (
            [{"이름": "a.jpg", "파일": "a.jpg", "추가": "", "특징": [1.0]}], [])
        fa.count = lambda base=None: 1
        lp.refresh_face_note()
        prev.pump(root, 20)
        check("등록 장수 갱신", "1 / 40" in lp.face_count.get(), lp.face_count.get())
        lp.register_face_photos([photo])
        for _ in range(60):
            root.update()
            time.sleep(0.03)
        check("성공 결과 줄", "등록" in lp.face_status.get() and "실패" not in lp.face_status.get(),
              lp.face_status.get())

        # 모두 지우기 — 확인 창에서 '예' → 지움
        fa.count = lambda base=None: 3
        erased = []
        fa.clear = lambda base=None: erased.append(1) or 3
        mu.messagebox.askyesno = lambda *a, **k: True
        lp.clear_face_photos()
        prev.pump(root, 20)
        check("모두 지우기 — 지움", bool(erased), erased)
        check("모두 지우기 — 결과 줄", "3장" in lp.face_status.get(), lp.face_status.get())

        # 확인 창에서 '아니오' 면 그대로
        erased.clear()
        mu.messagebox.askyesno = lambda *a, **k: False
        lp.clear_face_photos()
        prev.pump(root, 10)
        check("모두 지우기 — 취소하면 그대로", not erased, erased)

        # 잘림 점검 (쇼츠·가로 탭, 세부 옵션 펼친 상태)
        bad = clipped(root)
        check("가로 탭 — 잘린 글자 없음", not bad, bad[:4])
        app.set_mode("shorts")
        prev.pump(root, 80)
        bad = clipped(root)
        check("쇼츠 탭 — 잘린 글자 없음", not bad, bad[:4])
        root.geometry("1280x800+0+0")
        prev.pump(root, 40)
        bad = clipped(root)
        check("작은창(1280×800) — 잘린 글자 없음", not bad, bad[:4])
    finally:
        fa.register, fa.count, fa.clear = real_register, real_count, real_clear
        fa.engine_state = real_state
        mu.messagebox.askyesno, mu.messagebox.showwarning = real_yes, real_warn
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


# ================================================================ 9) 사진
def test_shots():
    section("9) 사진 (shots_v202)")
    for d in ("1440x900_96dpi", "1280x800_96dpi", "1920x1200_144dpi"):
        folder = SHOTS / d
        files = sorted(folder.glob("*.png")) if folder.is_dir() else []
        big = [f for f in files if f.stat().st_size > 5000]
        check(f"사진 {d} — 3장 이상", len(big) >= 3, [f.name for f in files])


def main():
    print("쇼츠 메이커 v2.0.2 검사")
    prev.main()
    print()
    test_version_docs()
    test_model_folder()
    test_non_ascii_path()
    test_exif_photo()
    test_engine_state()
    test_download_failure()
    test_register_limits()
    test_screen()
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
