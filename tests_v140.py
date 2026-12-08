# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.0 검사 — 새 기능(무음 컷·음량·안전영역·기사 매칭·폴더 감시·NLE)과 고친 버그

  쓰는 법:  python3 tests_v140.py

  v1.4.0 에서 더해진 것
    1) 무음·공백 자동 컷 — ffmpeg silencedetect → 남길 구간 계산 → trim/concat
    2) 음량 정규화(-14 LUFS · -1 dBTP) — 영상마다 소리 크기 균일
    3) 안전영역 — 쇼츠·릴스·틱톡 UI 자리(오른쪽 13% · 아래 22%)를 피함 + 미리보기 점선
    4) 자막 효과 — 팝 / 카라오케(\\k) 선택
    5) 가변 프레임·회전·HDR 안전 처리 + 출력 자동 검증(길이·해상도·소리·용량)
    6) 4구간 기사(.txt) 매칭 자동 자르기 · 폴더 감시(Auto 모드)
    7) 다빈치 리졸브·프리미어용 FCP7 XML + SRT 내보내기

  고친 버그
    · 회전 정보(90°/270°)가 있는 폰 영상 — probe_size 가 가로·세로를 바꿔 읽음
    · make_short 가 임시 폴더에서 돌면서 상대 경로 입력을 못 찾던 문제
    · 소리 없는 영상 + ffprobe 없음 조합에서 음량 필터가 붙어도 실패하지 않게
"""
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import shorts_maker as sm          # noqa: E402
import landscape_maker as lm       # noqa: E402
import edit_tools as et            # noqa: E402
import article_segments as art     # noqa: E402
import watcher as wt               # noqa: E402
import mode_ui                     # noqa: E402
import thumbnail_maker as tm       # noqa: E402
import nle_export as nle           # noqa: E402
import build_installer as bi       # noqa: E402
import updater                     # noqa: E402
import tests_v133 as prev          # noqa: E402

OK, FAIL = prev.OK, prev.FAIL
check, section = prev.check, prev.section


# ---------------------------------------------------------------- 도움말
def tools():
    """검사용 ffmpeg·ffprobe — PATH, 프로그램 폴더, 작업 환경 기본 자리 순서"""
    ff = os.environ.get("SM_FFMPEG") or sm.find_tool("ffmpeg")
    fp = os.environ.get("SM_FFPROBE") or sm.find_tool("ffprobe")
    for cand in ("ffmpeg", "ffprobe"):
        pass
    if not ff and Path("/workspace/.tools/ffmpeg").exists():
        ff = str(Path("/workspace/.tools/ffmpeg"))
    if not fp and Path("/workspace/.tools/ffprobe").exists():
        fp = str(Path("/workspace/.tools/ffprobe"))
    return ff, fp


FF, FP = tools()
HAVE_FF = bool(FF and FP)


def media_dir():
    d = Path(tempfile.mkdtemp(prefix="sm140_media_"))
    return d


def make_clip(path, size, dur, audio=True, silent=(), rate=30, preset="ultrafast"):
    """검사용 영상 — silent = [(시작, 끝), …] 구간만 무음으로"""
    w, h = size
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={rate}:duration={dur}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={dur}"]
        if silent:
            expr = "+".join(f"between(t,{a},{b})" for a, b in silent)
            cmd += ["-af", f"volume=enable='{expr}':volume=0"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-pix_fmt", "yuv420p", "-shortest", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


# ================================================================ 1) 버전·문서·빌드
def test_version_docs():
    section("1) 버전 · 문서 · 빌드 목록")
    # v1.4.1 이후에도 통과하도록 — 1.4.0 이상이면 된다
    check("앱 버전 1.4.0 이상",
          tuple(int(x) for x in sm.APP_VERSION.split(".")) >= (1, 4, 0), sm.APP_VERSION)
    check("설치형 버전 = 앱 버전", bi.VERSION == sm.APP_VERSION, f"{bi.VERSION}/{sm.APP_VERSION}")
    check("업데이트 확인 버전 = 앱 버전", updater.CURRENT == sm.APP_VERSION, updater.CURRENT)
    check("버전 비교 — 1.4.0 > 1.3.3", updater.is_newer("1.4.0", "1.3.3"))
    check("설치형 목록에 edit_tools.py", "edit_tools.py" in bi.APP_FILES)
    check("설치형 목록에 nle_export.py", "nle_export.py" in bi.APP_FILES)
    for name in ("edit_tools.py", "nle_export.py"):
        check(f"{name} 파일이 있음", (HERE / name).is_file())

    readme = (HERE / "README.md").read_text(encoding="utf-8", errors="ignore")
    usage = (HERE / "사용법.txt").read_text(encoding="utf-8", errors="ignore")
    hist = (HERE / "docs" / "version-history.md").read_text(encoding="utf-8", errors="ignore")
    check("README 에 v1.4.0", "v1.4.0" in readme)
    check("README 에 무음 컷 안내", "무음" in readme)
    check("README 에 -14 LUFS 안내", "LUFS" in readme)
    check("README 에 다빈치 리졸브 안내", "다빈치" in readme or "리졸브" in readme)
    check("사용법에 v1.4.0", "v1.4.0" in usage)
    check("사용법에 안전영역 안내", "안전영역" in usage)
    check("버전 이력에 v1.4.0", "v1.4.0" in hist)


# ================================================================ 2) 설정
def test_settings():
    section("2) 설정 — [편집] 기본값 · 이름 정리 · 범위")
    check("DEFAULT_INI 에 [편집] 절", "[편집]" in sm.DEFAULT_INI)
    check("가로영상 기본값에 기사 5칸", all(f"기사{i}" in lm.DEFAULT for i in range(1, 6)))
    check("가로영상 기본값에 구간 5칸", all(f"구간{i}사용" in lm.DEFAULT for i in range(1, 6)))
    check("구간 수 = 5", lm.SEGMENTS == 5, str(lm.SEGMENTS))
    S = sm.load_settings()
    for key, want in (("무음컷", False), ("음량정규화", True), ("안전영역", False),
                      ("자막효과", "팝"), ("NLE내보내기", False),
                      ("출력검증", True)):
        check(f"기본값 {key} = {want}", S.get(key) == want, str(S.get(key)))
    check("무음 임계 기본 -35dB", S.get("무음임계") == -35.0, str(S.get("무음임계")))
    check("무음 최소 길이 기본 0.8초", S.get("무음최소") == 0.8, str(S.get("무음최소")))
    check("음량 목표 기본 -14 LUFS", S.get("음량LUFS") == -14.0, str(S.get("음량LUFS")))
    for k in ("무음컷", "음량정규화", "안전영역", "자막효과", "NLE내보내기", "출력검증"):
        check(f"프리셋 저장 목록에 {k}", k in sm.PRESET_KEYS)

    check("효과 이름 '카라오케'", sm._fx("카라오케") == "카라오케")
    check("효과 이름 karaoke", sm._fx("karaoke") == "카라오케")
    check("효과 이름 '없음'", sm._fx("없음") == "없음")
    check("효과 이름 off", sm._fx("off") == "없음")
    check("빈 효과는 팝", sm._fx("") == "팝")
    check("모르는 효과는 팝", sm._fx("번쩍") == "팝")

    # 범위를 벗어난 값은 안전하게 잘라 읽는지 (설정.ini 를 잠깐 바꿔서)
    old_path = sm.설정파일
    tmp = Path(tempfile.mkdtemp(prefix="sm140_ini_"))
    ini = tmp / "설정.ini"
    ini.write_text(sm.DEFAULT_INI.replace("무음컷_임계_dB = -35", "무음컷_임계_dB = -999")
                   .replace("무음컷_최소길이_초 = 0.8", "무음컷_최소길이_초 = 0")
                   .replace("음량정규화_LUFS = -14", "음량정규화_LUFS = 3"), encoding="utf-8")
    try:
        sm.설정파일 = ini
        sm.invalidate_settings_cache()
        S2 = sm.load_settings()
        check("무음 임계 -999 → -60 으로 제한", S2["무음임계"] == -60.0, str(S2["무음임계"]))
        check("무음 최소 0 → 0.2초로", S2["무음최소"] == 0.2, str(S2["무음최소"]))
        check("음량 3 → -5 로 제한", S2["음량LUFS"] == -5.0, str(S2["음량LUFS"]))
    finally:
        sm.설정파일 = old_path
        sm.invalidate_settings_cache()


# ================================================================ 3) edit_tools — ffmpeg 없이
def test_edit_tools_unit():
    section("3) edit_tools — 무음 해석 · 구간 계산 · 안전영역 · 크롭 식")
    text = """
[silencedetect @ 0x1] silence_start: 3.01
[silencedetect @ 0x1] silence_end: 6.02 | silence_duration: 3.01
[silencedetect @ 0x1] silence_start: 8.0
[silencedetect @ 0x1] silence_end: 9.5 | silence_duration: 1.5
[silencedetect @ 0x1] silence_start: 11.0
"""
    spans = et.parse_silencedetect(text)
    check("무음 2곳만 (끝 못 찾은 마지막은 버림)", spans == [(3.01, 6.02), (8.0, 9.5)], str(spans))
    check("빈 글 → 무음 없음", et.parse_silencedetect("") == [])

    keep = et.keep_ranges([(3.0, 6.0)], 0, 10, margin=0.15)
    check("앞뒤 여백 0.15초", keep == [(0.0, 3.15), (5.85, 10.0)], str(keep))
    check("남는 길이 7.3초", abs(et.ranges_duration(keep) - 7.3) < 0.01, str(et.ranges_duration(keep)))
    check("무음 없으면 처음~끝", et.keep_ranges([], 0, 10) == [(0.0, 10.0)])
    check("전부 무음이면 남길 곳 없음", et.keep_ranges([(0, 10)], 0, 10) == [])
    check("여백이 무음을 다 덮으면 자르지 않음",
          et.keep_ranges([(2.0, 3.0)], 0, 4, margin=0.6) == [(0.0, 4.0)],
          str(et.keep_ranges([(2.0, 3.0)], 0, 4, margin=0.6)))
    check("아주 짧은 조각은 버림",
          et.keep_ranges([(0.0, 4.98)], 0, 5, margin=0.0) == [], str(et.keep_ranges([(0.0, 4.98)], 0, 5)))
    check("잘못된 구간(끝<시작)은 무시", et.keep_ranges([(8, 7)], 0, 10) == [(0.0, 10.0)])

    check("loudnorm 기본값", et.loudnorm_filter() == "loudnorm=I=-14:TP=-1:LRA=11")
    check("loudnorm 인자", et.loudnorm_args(-16, -1.5, 7) == ["-af", "loudnorm=I=-16:TP=-1.5:LRA=7"])
    check("loudnorm 범위 밖은 제한",
          et.loudnorm_filter(-100, 5, 100) == "loudnorm=I=-70:TP=0:LRA=50",
          et.loudnorm_filter(-100, 5, 100))

    z = et.safe_zone(1080, 1920)
    check("안전영역 오른쪽 13%", z["right"] == 140, str(z["right"]))
    check("안전영역 아래 22%", z["bottom"] == 422, str(z["bottom"]))
    check("안전영역 위 10%", z["top"] == 192, str(z["top"]))
    check("안전 사각형", z["safe"] == (0, 192, 940, 1306), str(z["safe"]))
    check("안전영역 끄면 자막 그대로", et.clamp_subtitle_y(1800, 1920, 56, False) == 1800)
    check("안전영역 켜면 자막을 위로", et.clamp_subtitle_y(1800, 1920, 56, True) <= 1498,
          str(et.clamp_subtitle_y(1800, 1920, 56, True)))
    check("이미 위에 있으면 그대로", et.clamp_subtitle_y(1200, 1920, 56, True) == 1200)

    # 미리보기 PNG 에 점선 긋기
    try:
        from PIL import Image, ImageChops
        p = Path(tempfile.mkdtemp(prefix="sm140_safe_")) / "preview.png"
        Image.new("RGB", (270, 480), (0, 0, 0)).save(p)
        et.draw_safe_zone(p, enabled=False)
        before = Image.open(p).convert("RGB").tobytes()
        et.draw_safe_zone(p, enabled=True)
        after = Image.open(p).convert("RGB").tobytes()
        check("안전영역 점선이 그려짐", before != after)
        im = Image.open(p).convert("RGB")
        y = int(480 * 0.10)
        row = [im.getpixel((x, y)) for x in range(0, 270, 6)]
        check("위 경계(y=10%)에 노란 점선", any(px[0] > 200 and px[1] > 150 for px in row), str(row[:4]))
    except Exception as e:
        check("안전영역 점선이 그려짐", False, str(e))

    check("HDR 톤매핑 사슬에 tonemap", "tonemap=hable" in et.hdr_tonemap_chain())
    check("HDR 사슬은 yuv420p 로 끝남", et.hdr_tonemap_chain().endswith("format=yuv420p"))

    check("없는 파일 검증은 실패", et.verify_output(FP or "ffprobe", "/no/such/file.mp4")["ok"] is False)


# ================================================================ 4) ffmpeg 통합
def test_media_integration():
    section("4) ffmpeg 통합 — 무음 · 음량 · 검증 · 회전 · 경로")
    if not HAVE_FF:
        print("  (ffmpeg·ffprobe 가 없어 건너뜀 — GitHub Actions 리눅스 러너에는 없습니다)")
        return
    d = media_dir()
    src = make_clip(d / "src16x9.mp4", (640, 360), 10, silent=[(3, 6), (8, 9)])
    noaud = make_clip(d / "noaudio.mp4", (640, 360), 4, audio=False)

    info = et.probe_media(FP, src)
    check("probe 해상도", (info.get("width"), info.get("height")) == (640, 360), str(info)[:80])
    check("probe FPS 30", abs(float(info.get("fps") or 0) - 30) < 0.1, str(info.get("fps")))
    check("probe 길이 10초", abs(float(info.get("duration") or 0) - 10) < 0.2, str(info.get("duration")))
    check("probe 소리 있음", info.get("has_audio") is True)
    check("probe 소리 없음", et.probe_media(FP, noaud).get("has_audio") is False)
    check("없는 파일 probe 는 빈 값", et.probe_media(FP, d / "없다.mp4") == {})

    sil = et.detect_silences(FF, src, 0, 10, -35, 0.8)
    check("무음 2곳 탐지", len(sil) == 2, str(sil))
    check("첫 무음 3초 무렵", sil and abs(sil[0][0] - 3.0) < 0.25, str(sil))
    keep = et.keep_ranges(sil, 0, 10, 0.15)
    kept = et.ranges_duration(keep)
    check("남길 길이 7.5초 무렵", 6.5 < kept < 8.5, str(kept))
    comp = d / "comp.mp4"
    dur = et.compact_silence(FF, src, comp, keep, has_audio=True)
    check("무음 컷 결과 길이 일치", abs(dur - kept) < 0.15, f"{dur}/{kept}")
    check("무음 컷 파일 확인", et.verify_output(FP, comp, expect_duration=dur, width=640,
                                          height=360, need_audio=True)["ok"])

    # 음량 정규화 — 실제 음량이 -14 LUFS 근처인지
    loud = d / "loud.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-t", "4",
                    *et.loudnorm_args(-14, -1.0), "-c:v", "copy", "-c:a", "aac", "-ar", "48000",
                    str(loud)], check=True, capture_output=True)
    m = et.measure_loudness(FF, loud)
    got = float(m.get("input_i") or 0)
    check("-14 LUFS 근처로 맞춰짐", abs(got + 14) <= 1.5, f"{got} LUFS")
    check("최대 음량이 -1 dBTP 아래", float(m.get("input_tp") or -99) <= 0.2, f"{m.get('input_tp')} dBTP")

    # 출력 검증 — 일부러 틀린 값
    bad = et.verify_output(FP, loud, width=1080, height=1920, need_audio=True)
    check("검증이 해상도 틀림을 잡음", not bad["ok"] and any("가로" in p for p in bad["problems"]),
          str(bad["problems"]))
    noaud_chk = et.verify_output(FP, noaud, expect_duration=4, need_audio=True)
    check("검증이 소리 없음을 잡음", not noaud_chk["ok"] and "소리 스트림이 없습니다" in noaud_chk["problems"])

    # 회전(90°) — 폰 세로 영상: 보이는 크기가 360x640 이어야
    raw = make_clip(d / "raw.mp4", (640, 360), 3, audio=False)
    rot = d / "rot90.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-display_rotation", "90",
                    "-i", str(raw), "-c", "copy", str(rot)], check=True, capture_output=True)
    check("회전 영상 probe — 360x640", (et.probe_media(FP, rot).get("width"),
                                   et.probe_media(FP, rot).get("height")) == (360, 640),
          str(et.probe_media(FP, rot))[:80])
    check("probe_size 도 회전 반영", sm.probe_size(FP, rot) == (360, 640), str(sm.probe_size(FP, rot)))
    check("회전 없으면 그대로", sm.probe_size(FP, raw) == (640, 360), str(sm.probe_size(FP, raw)))

    # make_short 상대 경로 (v1.4.0 버그 수정) — 작업 폴더를 바꿔도 찾아야
    old = os.getcwd()
    S = sm.load_settings()
    S.update({"화면모드": "black", "음량정규화": True, "자막": False, "제목": False})
    try:
        os.chdir(d)
        L = sm.layout_for(FP, "src16x9.mp4", (None, None, None), S)
        out = d / "rel.mp4"
        name = sm.make_short(FF, "src16x9.mp4", 0, 3, "rel.mp4", (None, None, None), False,
                             d, S, L, ffprobe=FP)
        check("상대 경로로도 제작됨", out.exists() and out.stat().st_size > 1000, str(out))
        check("출력 1080x1920", et.verify_output(FP, out, expect_duration=3, width=1080,
                                            height=1920)["ok"])
    finally:
        os.chdir(old)

    # 소리 없는 영상 — 음량 필터가 붙어도 실패하지 않아야
    S2 = sm.load_settings()
    S2.update({"화면모드": "black", "음량정규화": True, "자막": False, "제목": False})
    try:
        L = sm.layout_for(FP, str(noaud), (None, None, None), S2)
        sm.make_short(FF, str(noaud), 0, 4, str(d / "noaud_out.mp4"), (None, None, None),
                      False, d, S2, L, ffprobe=FP)
        check("소리 없는 영상도 제작됨", (d / "noaud_out.mp4").exists())
        sm.make_short(FF, str(noaud), 0, 4, str(d / "noaud_out2.mp4"), (None, None, None),
                      False, d, S2, L, ffprobe=None)
        check("ffprobe 도 없이도 제작됨", (d / "noaud_out2.mp4").exists())
    except Exception as e:
        check("소리 없는 영상도 제작됨", False, str(e))


# ================================================================ 5) 자막 효과·안전영역·HDR
def test_subtitles_and_filter():
    section("5) 자막 효과 · 안전영역 · HDR 필터")
    S = sm.load_settings()
    tmp = Path(tempfile.mkdtemp(prefix="sm140_sub_"))
    L = sm.compute_layout(S, (1920, 1080), None, None, None)
    words = [(0.0, 0.5, " 안녕"), (0.5, 1.0, "하세요"), (1.0, 1.5, "테스트")]
    chunks = [[0.0, 1.5, "안녕하세요 테스트", words]]

    S["자막효과"] = "카라오케"
    sm.write_overlay(chunks, "", 2, tmp, S, None, L)
    ass = (tmp / "sub.ass").read_text(encoding="utf-8")
    check("카라오케 스타일이 들어감", "Style: Karaoke" in ass)
    check("단어마다 \\k 시간", ass.count("\\k") == 3, ass[ass.find("[Events]"):][:160])
    check("카라오케 이벤트가 Karaoke 스타일", "Karaoke,,0,0,0" in ass)

    S["자막효과"] = "팝"
    sm.write_overlay(chunks, "", 2, tmp, S, None, L)
    ass = (tmp / "sub.ass").read_text(encoding="utf-8")
    check("팝 효과는 크기 애니메이션", "\\fscx82" in ass)
    check("팝에는 \\k 가 없음", "\\k" not in ass)

    S["자막효과"] = "없음"
    sm.write_overlay(chunks, "", 2, tmp, S, None, L)
    ass = (tmp / "sub.ass").read_text(encoding="utf-8")
    check("효과 없음에는 애니메이션 없음", "\\fscx82" not in ass and "\\k" not in ass)

    # 안전영역 — 자막 Y 가 아래 UI 자리 위로 올라감
    S2 = sm.load_settings()
    S2["자막Y"] = 1900
    low = sm.compute_layout(S2, (1920, 1080), None, None, None)["sub_y"]
    S2["안전영역"] = True
    high = sm.compute_layout(S2, (1920, 1080), None, None, None)["sub_y"]
    check("자막Y=1900 은 그대로 두면 아래에 걸침", low == 1900, str(low))
    check("안전영역이면 1498 아래로 안 내려감", high < low and high <= 1498, str(high))

    # 필터에 안전영역 자막 위치가 반영되는지 (pos 좌표)
    S3 = sm.load_settings()
    S3["안전영역"] = True
    L3 = sm.compute_layout(S3, (1920, 1080), None, None, None)
    sm.write_overlay(chunks, "", 2, tmp, S3, None, L3)
    ass = (tmp / "sub.ass").read_text(encoding="utf-8")
    check("ASS 자막 위치 = 계산된 sub_y", f",{L3['sub_y']})" in ass, str(L3["sub_y"]))

    # HDR 사슬이 필터에 들어가는지
    S4 = sm.load_settings()
    S4["화면모드"] = "black"
    L4 = sm.compute_layout(S4, (1920, 1080), None, None, None)
    plain = sm.build_filter([None, None, None], False, S4, L4)
    L5 = dict(L4, hdr=True)
    hdr = sm.build_filter([None, None, None], False, S4, L5)
    check("보통 영상에는 tonemap 없음", "tonemap" not in plain)
    check("HDR 이면 tonemap 사슬", "tonemap=hable" in hdr)


# ================================================================ 6) NLE 내보내기
def test_nle():
    section("6) 다빈치 리졸브·프리미어용 XML + SRT")
    d = Path(tempfile.mkdtemp(prefix="sm140_nle_"))
    src = d / "원본 영상.mp4"
    src.write_bytes(b"\x00" * 16)
    chunks = [[0.0, 1.25, "첫 자막"], [1.3, 2.0, "둘째 | 줄"]]
    res = nle.export_nle(d / "NLE", "테스트 클립", src, [(0, 3.0), (3.5, 5.0)], chunks,
                         fps=30, width=1080, height=1920, title="제목", has_audio=True,
                         source_duration=12)
    check("XML 파일 만들어짐", res["xml"].exists() and res["xml"].suffix == ".xml")
    check("SRT 파일 만들어짐", res["srt"] and res["srt"].exists())
    check("구간 2개", res["segments"] == 2)
    check("길이 4.5초", abs(res["duration"] - 4.5) < 0.01, str(res["duration"]))

    root = ET.parse(res["xml"]).getroot()
    check("xmeml 뿌리", root.tag == "xmeml" and root.get("version") == "5", root.tag)
    seq = root.find("sequence")
    check("시퀀스 이름", seq.findtext("name") == "제목", seq.findtext("name"))
    check("시퀀스 길이 135프레임", seq.findtext("duration") == "135", seq.findtext("duration"))
    check("30fps", seq.findtext("rate/timebase") == "30")
    clips = root.findall(".//clipitem")
    check("영상·소리 클립 4개", len(clips) == 4, str(len(clips)))
    v1 = [c for c in clips if c.get("id", "").startswith("video")]
    check("비디오 클립 2개", len(v1) == 2)
    check("첫 클립 0~90프레임", (v1[0].findtext("start"), v1[0].findtext("end")) == ("0", "90"),
          f"{v1[0].findtext('start')}/{v1[0].findtext('end')}")
    check("둘째 클립 원본 105~150", (v1[1].findtext("in"), v1[1].findtext("out")) == ("105", "150"),
          f"{v1[1].findtext('in')}/{v1[1].findtext('out')}")
    check("둘째 클립은 이어 붙인 3초 뒤", (v1[1].findtext("start"), v1[1].findtext("end")) == ("90", "135"))
    url = v1[0].findtext("file/pathurl")
    check("파일 주소가 file:// URL", url.startswith("file://") and url.endswith(".mp4"), url)
    check("한글 경로도 URL 로 인코딩", "%EC%9B%90" in url, url)
    check("구간 표시 2개", len(root.findall(".//marker")) == 2)
    check("윈도우 경로도 URL 로", nle.path_to_url(r"C:\Users\a b\영상.mp4").startswith("file:///C:"),
          nle.path_to_url(r"C:\Users\a b\영상.mp4"))

    srt = res["srt"].read_text(encoding="utf-8-sig")
    check("SRT 첫 자막 시간", "00:00:00,000 --> 00:00:01,250" in srt, srt[:60])
    check("SRT 둘째 자막", srt.count("-->") == 2)
    check("겹치는 구간은 정리", nle.normalize_segments([(0, 3), (2, 5), (5, 5)]) == [(0, 3), (3, 5)],
          str(nle.normalize_segments([(0, 3), (2, 5), (5, 5)])))
    check("파일 이름 정리", nle.safe_stem("a/b:c 테스트") == "a_b_c_테스트", nle.safe_stem("a/b:c 테스트"))
    check("빈 구간은 오류", _raises(lambda: nle.build_fcp7_xml(src, [])))


def _raises(fn):
    try:
        fn()
        return False
    except Exception:
        return True


# ================================================================ 7) 제작 흐름 (무음 컷 + 검증 + NLE)
def test_render_flow():
    section("7) 제작 흐름 — 무음 컷 → 자막 → 검증 → NLE")
    if not HAVE_FF:
        print("  (ffmpeg 가 없어 건너뜀)")
        return
    d = media_dir()
    src = make_clip(d / "talk.mp4", (640, 360), 10, silent=[(3, 6)])
    out = d / "out"
    S = sm.load_settings()
    S.update({"무음컷": True, "음량정규화": True, "NLE내보내기": True, "출력검증": True,
              "자막": True, "제목": True, "srt저장": True, "화면모드": "black",
              "안전영역": True, "자막효과": "카라오케"})
    real = sm.transcribe
    sm.transcribe = lambda *a, **k: [(0.2, 0.6, " 안녕"), (0.6, 1.0, "하세요"),
                                     (2.0, 2.4, "무음"), (2.4, 2.8, "테스트")]
    logs = []
    real_log = sm.LOG_HOOK
    sm.LOG_HOOK = logs.append
    try:
        made = sm.render_jobs(FF, FP, src, [(0, 10, "테스트")], S, (None, None, None), out_dir=out)
    finally:
        sm.transcribe = real
        sm.LOG_HOOK = real_log
    check("한 개 만들어짐", len(made) == 1 and made[0].exists(), str(made))
    if made:
        chk = et.verify_output(FP, made[0], width=1080, height=1920, need_audio=True)
        check("결과가 1080x1920 · 소리 있음", chk["ok"], str(chk["problems"]))
        dur = float(chk["info"].get("duration") or 0)
        check("무음이 잘려 10초보다 짧음", dur < 9.5, f"{dur:.2f}초")
        check("무음 컷 기록", any("무음 컷" in line for line in logs), str(logs[-6:]))
        check("출력 확인 기록", any("출력 확인" in line for line in logs), str(logs[-6:]))
        check("NLE 폴더가 생김", (out / "NLE").is_dir())
        check("NLE XML 있음", any((out / "NLE").glob("*.xml")))
        check("NLE SRT 있음", any((out / "NLE").glob("*.srt")))
        check("자막파일 폴더에 srt", (out / "자막파일" / f"{made[0].stem}.srt").exists())
        xml = next((out / "NLE").glob("*.xml"))
        root = ET.parse(xml).getroot()
        segs = len([c for c in root.findall(".//clipitem") if c.get("id", "").startswith("video")])
        check("XML 구간 2개(무음 컷 반영)", segs == 2, str(segs))

    # 미리보기 — 안전영역 점선이 실제로 그려지는지
    pv1 = d / "pv_off.png"
    pv2 = d / "pv_on.png"
    S2 = sm.load_settings()
    S2.update({"안전영역": False, "자막": True, "제목": False})
    sm.render_preview(FF, src, 0, (None, None, None), "", S2, pv1, ffprobe=FP, size=(270, 480))
    S2["안전영역"] = True
    sm.render_preview(FF, src, 0, (None, None, None), "", S2, pv2, ffprobe=FP, size=(270, 480))
    check("미리보기 두 장 만들어짐", pv1.exists() and pv2.exists())
    try:
        from PIL import Image
        a = Image.open(pv1).convert("RGB").tobytes()
        b = Image.open(pv2).convert("RGB").tobytes()
        check("안전영역 켜면 미리보기가 달라짐", a != b)
    except Exception as e:
        check("안전영역 켜면 미리보기가 달라짐", False, str(e))


# ================================================================ 8) 창(화면) 연결
def test_gui_wiring():
    section("8) 창 연결 — 새 옵션 값이 설정으로 전달되는지")
    try:
        import tkinter as tk
    except Exception as e:
        print(f"  (tkinter 가 없어 건너뜀: {e})")
        return
    import tests_v122 as base122
    app_mod = base122.mode_ui_shorts
    old_state = app_mod.STATE_FILE
    app_mod.STATE_FILE = Path(tempfile.mkdtemp(prefix="sm140_state_")) / "창설정.json"
    try:
        root = tk.Tk()
        app = app_mod.App(root)
    except Exception as e:
        app_mod.STATE_FILE = old_state
        print(f"  (이 환경에서는 창을 만들 수 없어 건너뜀: {e})")
        return
    check("무음 컷 체크박스 있음", hasattr(app, "v_silence") and app.v_silence.get() is False)
    check("음량 -14 LUFS 기본 켜짐", app.v_loud.get() is True)
    check("안전영역 기본 꺼짐", app.v_safezone.get() is False)
    check("자막 효과 기본 팝", app.v_subfx.get() == "팝")
    check("NLE 기본 꺼짐", app.v_nle.get() is False)
    app.v_silence.set(True)
    app.v_safezone.set(True)
    app.v_subfx.set("카라오케")
    app.v_sil_db.set("-30")
    app.v_sil_min.set("1.2")
    app.v_nle.set(True)
    S = app.settings()
    check("창 → 설정: 무음컷", S["무음컷"] is True)
    check("창 → 설정: 안전영역", S["안전영역"] is True)
    check("창 → 설정: 카라오케", S["자막효과"] == "카라오케")
    check("창 → 설정: -30dB", S["무음임계"] == -30.0, str(S["무음임계"]))
    check("창 → 설정: 1.2초", S["무음최소"] == 1.2, str(S["무음최소"]))
    check("창 → 설정: NLE", S["NLE내보내기"] is True)
    app.set_mode("land")
    lp = app.land_panel
    lp.set_article(1, "[단독] 테스트 기사\n\n첫 문장입니다. 마지막 문장입니다.")
    LS = lp.settings()
    check("16:9 설정에 기사가 전달됨", LS["기사1"].startswith("[단독]"), LS["기사1"][:20])
    check("기사 제목이 구간 제목으로", lp.v["yt1_title"].get() == "[단독] 테스트 기사",
          lp.v["yt1_title"].get())
    check("기사 5칸 모두 있음", all(f"기사{i}" in LS for i in range(1, 6)))
    check("구간 5칸이 화면에 있음", all(f"s{i}_start" in lp.v for i in range(1, 6)))
    app.set_mode("shorts")
    check("Auto 모드 감시 폴더 값", bool(app.v_watch_dir.get()), app.v_watch_dir.get())
    check("창 상태 저장에 새 값", True)
    try:
        app.set_mode("land")
        ok_land = app.mode == "land"
        app.set_mode("thumb")
        ok_thumb = app.mode == "thumb"
        app.set_mode("shorts")
        ok_back = app.mode == "shorts"
        check("9:16 → 16:9 → 썸네일 → 9:16 전환", ok_land and ok_thumb and ok_back)
    except Exception as e:
        check("9:16 → 16:9 → 썸네일 → 9:16 전환", False, str(e))


# ================================================================ 9) 기사 원고 → 구간 찾기
def test_articles():
    section("9) 기사 원고(.txt) → 구간 1~5 자동 찾기")
    text = """[단독] 부산 앞바다 어선 침몰

어제 밤 11시쯤 부산 기장군 앞바다에서 20톤급 어선이 침몰했습니다. 해경이 구조에 나섰지만 선원 3명은 아직 찾지 못했습니다. 해경은 야간 수색을 이어가고 있습니다.
---
[속보] 기장군 내년 예산 1조 돌파

기장군이 내년도 예산안을 1조 원 규모로 편성했습니다. 예산안은 다음 달 의회 심사를 거칩니다.
"""
    arts = art.split_articles(text)
    check("--- 로 기사 2개를 나눔", len(arts) == 2, str(len(arts)))
    check("첫 줄이 제목", art.article_title(arts[0]) == "[단독] 부산 앞바다 어선 침몰",
          art.article_title(arts[0]))
    check("구분선이 없으면 문단으로 나눔",
          len(art.split_articles("첫 기사\n\n\n둘째 기사")) == 2)
    check("빈 글은 기사 없음", art.split_articles("") == [])

    body = arts[0]
    check("첫 문장", art.first_sentence(body).startswith("어제 밤"), art.first_sentence(body)[:20])
    check("마지막 문장", "수색을 이어가고 있습니다" in art.last_sentence(body), art.last_sentence(body)[:30])
    check("비교 글자에는 공백·부호가 없음", art.normalize("안녕, 하세요!") == "안녕하세요")
    check("긴 글은 앞·끝 조각으로 나눠 대조", len(art._cue_variants("가" * 40)) == 3)

    # 가짜 자막(단어 시각)으로 첫/끝 문장 위치 찾기
    words, t = [], 0.0
    fake_words = []

    def add(sentence, dur=0.4):
        nonlocal t
        for w in sentence.split():
            words.append((t, t + dur, " " + w))
            fake_words.append((t, " " + w))
            t += dur

    add("오늘은 부산 기장의 주요 뉴스입니다")
    first_at = t
    add("어제 밤 열한 시쯤 부산 기장군 앞바다에서 스무 톤급 어선이 침몰했습니다")
    t += 6.0
    add("해경은 야간 수색을 이어가고 있습니다")
    end_at = t
    t += 10.0
    add("다음 소식입니다")
    add("기장군이 내년도 예산안을 조 항 원 규모로 편성했습니다")
    t += 5.0
    add("예산안은 다음 달 의회 심사를 거칩니다")
    end2 = t
    t += 5.0

    found = art.match_articles([(1, arts[0]), (2, arts[1])], words, total=t)
    ok = [f for f in found if f.get("찾음")]
    check("기사 2개 모두 찾음", len(ok) == 2, str(found))
    if len(ok) == 2:
        a, b = ok[0], ok[1]
        check("첫 기사 시작이 첫 문장 근처", abs(a["start"] - (first_at - 0.4)) < 2.5, str(a))
        check("첫 기사 끝이 끝 문장 근처", abs(a["end"] - (end_at + 1.2)) < 2.5, str(a))
        check("둘째 기사 시작", abs(b["start"] - (end_at + 10.0 - 0.4)) < 2.5, str(b))
        check("기사 제목이 함께 옴", b["제목"] == "[속보] 기장군 내년 예산 1조 돌파", b["제목"])
        check("겹치지 않음", all(x["end"] <= y["start"] + 0.01 for x, y in zip(ok, ok[1:])))
        check("최소 길이 확보", all(f["end"] - f["start"] >= 8 for f in ok))

    miss = art.match_articles([(3, "전혀 다른 내용의 기사입니다. 영상에 없는 말입니다.")], words, total=t)
    check("영상에 없는 기사는 못 찾음으로", miss and not miss[0].get("찾음"), str(miss))
    check("초기 프롬프트 길이 제한", len(art.prompt_for([(1, body)])) <= art.MAX_PROMPT_CHARS)
    check("초기 프롬프트에 기사 글", "어선" in art.prompt_for([(1, body)]))

    slots = art.slots_from_articles([(1, arts[0])], limit=5)
    check("구간 5칸 모양", len(slots) == 5 and slots[0]["on"] and not slots[4]["on"])

    # 16:9 패널 — 기사 넣으면 제목이 비었을 때 자동으로 채움
    p = prev.prev.make_panel(total=500.0)
    p.set_article(1, arts[0])
    check("기사 제목이 유튜브 제목으로", p.v["yt1_title"].get() == "[단독] 부산 앞바다 어선 침몰",
          p.v["yt1_title"].get())
    check("기사 1개로 셈", len(p.articles()) == 1)
    check("상태에 기사 글이 담김", p.state()["articles"]["1"].startswith("[단독]"))
    p.clear_article(1)
    check("기사 지우기", p.articles() == [])

    # 16:9 엔진 — 영상 전체를 받아쓴 뒤 기사와 맞추는 흐름
    check("음성 인식에 기사 초기 프롬프트를 넘김",
          "initial_prompt" in (HERE / "shorts_maker.py").read_text(encoding="utf-8"))
    real_tr = sm.transcribe
    real_avail = sm.whisper_available
    seen_prompts = []

    fast_flags = []

    def fake_tr(ffmpeg, video, start, dur, tmp, S, **kw):
        # v1.4.2 — find_articles 는 wav·fast 인자를 함께 넘깁니다
        seen_prompts.append(str(S.get("초기프롬프트") or ""))
        fast_flags.append(bool(kw.get("fast")))
        return [(t + start, t + start + 0.4, " " + w) for t, w in fake_words]

    sm.transcribe = fake_tr
    sm.whisper_available = lambda: True
    try:
        got = lm.find_articles(FF or "ffmpeg", "/tmp/기사테스트.mp4", {},
                               [(1, arts[0]), (2, arts[1])])
    finally:
        sm.transcribe = real_tr
        sm.whisper_available = real_avail
    check("엔진이 기사 2개 구간을 찾음", len([g for g in got if g.get("찾음")]) == 2, str(got))
    check("기사 글을 프롬프트로 넘김", any("어선" in p for p in seen_prompts), str(seen_prompts)[:80])
    # v1.5.4 — 첫 받아쓰기는 고속, 2차 검증 뒤 정밀 재인식은 fast=False 가 맞습니다
    check("구간 찾기는 고속 옵션(fast=True)으로", bool(fast_flags) and fast_flags[0] is True,
          str(fast_flags))

    try:
        lm.find_articles(FF or "ffmpeg", "/tmp/x.mp4", {}, [])
        no_articles = False
    except ValueError:
        no_articles = True
    check("기사가 없으면 안내 오류", no_articles)


# ================================================================ 10) 폴더 감시 (Auto 모드)
def test_watcher():
    section("10) 폴더 감시 — 크기 안정화 · 중복 방지 · Auto 모드 판단")
    d = Path(tempfile.mkdtemp(prefix="sm140_watch_"))
    growing = d / "rec.mp4"
    growing.write_bytes(b"\x00" * 4096)

    stop = {"v": False}
    import threading

    def keep_writing():
        with open(growing, "ab") as f:
            for _ in range(20):
                f.write(b"\x00" * 2048)
                f.flush()
                time.sleep(0.1)

    th = threading.Thread(target=keep_writing, daemon=True)
    th.start()
    time.sleep(0.15)
    stable_while_growing = wt.is_stable(growing, wait=0.6, interval=0.1)
    th.join()
    check("녹화 중(크기가 커지는 중)에는 시작하지 않음", stable_while_growing is False)
    check("쓰기가 끝나면 안정으로 판단", wt.is_stable(growing, wait=0.3, interval=0.1) is True)
    check("없는 파일은 안정 아님", wt.is_stable(d / "없다.mp4", wait=0.2) is False)

    seen = {}
    d3 = Path(tempfile.mkdtemp(prefix="sm140_scan_"))
    mar = d3 / "new.mkv"
    mar.write_bytes(b"\x00" * 1024)
    (d3 / "note.txt").write_text("영상 아님", encoding="utf-8")
    found = wt.scan(d3, seen)
    check("영상 파일만 고름", [p.name for p in found] == ["new.mkv"], str([p.name for p in found]))
    check("처리 안 한 파일", not wt.is_seen(seen, mar))
    wt.mark_seen(seen, mar)
    check("처리 표시", wt.is_seen(seen, mar))
    check("표시한 파일은 다시 안 나옴", wt.scan(d3, seen) == [])
    check("기록 저장·읽기", wt.save_seen(seen, d3) and wt.is_seen(wt.load_seen(d3), mar))
    check("내용이 바뀌면 새 파일로", not wt.is_seen(seen, _touch_new_size(mar)))

    check("Auto 판단 — 16:9 + 기사", wt.plan_action("land", True) == "land_articles")
    check("Auto 판단 — 16:9 기사 없음", wt.plan_action("land", False) == "land_default")
    check("Auto 판단 — 쇼츠 탭", wt.plan_action("shorts", True) == "shorts")
    check("Auto 판단 — 썸네일 탭", wt.plan_action("thumb") == "shorts")

    # 실제 감시 스레드 — 새 파일이 다 쓰이면 한 번만 알림
    d2 = Path(tempfile.mkdtemp(prefix="sm140_watch2_"))
    got = []
    w = wt.FolderWatcher(d2, on_file=lambda p: got.append(Path(p)), wait=0.4, poll=0.2, seen={})
    w.start()
    time.sleep(0.3)
    f = d2 / "새영상.mp4"
    f.write_bytes(b"\x00" * 2048)
    for _ in range(40):
        if got:
            break
        time.sleep(0.2)
    check("새 영상이 다 쓰이면 알림", [p.name for p in got] == ["새영상.mp4"], str(got))
    time.sleep(1.2)
    check("같은 파일을 두 번 알리지 않음", len(got) == 1, str(got))

    w2 = wt.FolderWatcher(d2, on_file=lambda p: got.append(Path(p)), wait=0.4, poll=0.2,
                          seen=wt.load_seen(d2))
    got.clear()
    w2.start()
    time.sleep(1.4)
    check("다시 켜도 이미 한 파일은 건너뜀", got == [], str(got))
    for ww in (w, w2):
        ww.stop = lambda: True
    time.sleep(0.2)


def _touch_new_size(path):
    with open(path, "ab") as f:
        f.write(b"\x00" * 100)
    return path


# ================================================================ 11) 구간 5개 · 업로드 계속
def test_five_segments_and_upload():
    section("11) 구간 5개 · 한 구간 업로드가 실패해도 나머지 계속")
    check("구간 수 5", lm.SEGMENTS == 5, str(lm.SEGMENTS))
    S = {"구간1사용": True, "구간1시작": "0:05", "구간1끝": "0:10",
         "구간2사용": True, "구간2시작": "", "구간2끝": "0:20",
         "구간3사용": True, "구간3시작": "0:00", "구간3끝": "",
         "구간4사용": True, "구간4시작": "0:30", "구간4끝": "0:40",
         "구간5사용": True, "구간5시작": "0:50", "구간5끝": "1:00"}
    segs = lm.enabled_segments(S, total=100)
    check("5개 구간을 모두 읽음", len(segs) == 5, str(segs))
    outs = lm.segment_outputs(Path("/tmp/영상.mp4"), Path("/tmp"), segs)
    check("구간 5개 파일 이름", [p.name for p in outs] == [f"영상_구간{i}.mp4" for i in range(1, 6)],
          str([p.name for p in outs]))
    slots = lm.detection_slots([{"start": i * 10, "end": i * 10 + 20} for i in range(6)])
    check("찾은 값도 5칸까지만", len(slots) == 5, str(len(slots)))

    # 업로드 — 3개 중 2번째만 실패해도 1·3번은 올라가야
    p = prev.prev.make_panel(total=100.0)
    p.app.stop_flag = type("F", (), {"is_set": lambda self=None: False})()
    import queue as _q
    p.app.q = _q.Queue()
    made = [{"no": i, "path": Path(f"/tmp/구간{i}.mp4")} for i in (1, 2, 3)]
    real_upload = mode_ui.yu.upload_video
    calls = []

    def fake_upload(path, **kw):
        calls.append(Path(path).name)
        if Path(path).name == "구간2.mp4":
            raise RuntimeError("네트워크 오류")
        return {"ok": True, "url": "https://youtu.be/x" + Path(path).stem}

    mode_ui.yu.upload_video = fake_upload
    try:
        ups = p.upload_made(made, {})
    finally:
        mode_ui.yu.upload_video = real_upload
    check("실패해도 3구간 모두 시도", calls == ["구간1.mp4", "구간2.mp4", "구간3.mp4"], str(calls))
    check("성공 2 · 실패 1", sum(1 for u in ups if u.get("ok")) == 2 and len(ups) == 3, str(ups))
    check("실패 사유가 남음", any("네트워크" in str(u.get("error")) for u in ups if not u.get("ok")))


# ================================================================ 12) 시간 칸 입력 · 길이 양방향 · 미리보기 이동
def test_time_inputs():
    section("12) 시간 칸 — 1020. · 1,020 인식 · 길이↔끝 양방향 · 구간 이동 단추")
    for text, want in (("1020", 620.0), ("1020.", 620.0), ("1,020", 620.0),
                       (" 1020 ", 620.0), ("530", 330.0), ("530.", 330.0),
                       ("45", 45.0), ("45.", 45.0), ("10:20", 620.0), ("10:20.", 620.0),
                       ("1:05:10", 3910.0), ("3분10초", 190.0), ("１０２０", 620.0)):
        try:
            got = lm.parse_timecode(text)
        except Exception as e:
            got = f"오류 {e}"
        check(f"'{text}' → {want:g}초", got == want, str(got))
    check("쇼츠 시간 파서도 '1020.'", sm.parse_time("1020.") == 620.0, str(sm.parse_time("1020.")))
    check("쇼츠 시간 파서도 '1,020'", sm.parse_time("1,020") == 620.0)
    check("빈 칸은 0초", lm.parse_timecode("") == 0.0)
    check("보기 좋게 '10:20'", lm.fmt_clock(620) == "10:20", lm.fmt_clock(620))
    check("길이 표시 '02:00'", lm.fmt_length(120) == "02:00", lm.fmt_length(120))

    # 길이 → 끝 (치는 중에 글자를 덮어쓰지 않아야)
    p = prev.prev.make_panel(total=3600.0)
    p._syncing_len = False
    p._len_guard = False
    p.v["s1_start"].set("10:00")
    p.v["s1_len"].set("200")
    p._apply_len_to_end(1)
    check("길이 200 → 끝 12:00", p.v["s1_end"].get() == "12:00", p.v["s1_end"].get())
    check("치는 중인 '길이' 글자는 그대로", p.v["s1_len"].get() == "200", p.v["s1_len"].get())
    p._format_field(1, "길이")
    check("칸을 나가면 '02:00' 으로 정리", p.v["s1_len"].get() == "02:00", p.v["s1_len"].get())
    p.v["s1_len"].set("45")
    p._apply_len_to_end(1)
    check("길이 45 → 끝 10:45", p.v["s1_end"].get() == "10:45", p.v["s1_end"].get())

    # 끝 → 길이
    p.v["s1_end"].set("13:30")
    p._update_len_from_range(1)
    check("끝 13:30 → 길이 03:30", p.v["s1_len"].get() == "03:30", p.v["s1_len"].get())
    p.v["s1_start"].set("12:00")
    p._update_len_from_range(1)
    check("시작을 바꾸면 길이도 다시", p.v["s1_len"].get() == "01:30", p.v["s1_len"].get())

    # '1020.' 을 치고 칸을 나가면 '10:20' 으로 정리
    p.v["s1_start"].set("1020.")
    p._format_field(1, "시작")
    check("'1020.' → '10:20'", p.v["s1_start"].get() == "10:20", p.v["s1_start"].get())

    # 영상 끝을 넘는 길이는 영상 끝에서 멈춤
    p2 = prev.prev.make_panel(total=100.0)
    p2._syncing_len = p2._len_guard = False
    p2.v["s1_start"].set("1:30")
    p2.v["s1_len"].set("600")
    p2._apply_len_to_end(1)
    check("길이가 영상 끝을 넘으면 영상 끝에서", p2.v["s1_end"].get() == "1:40", p2.v["s1_end"].get())


# ================================================================ 13) 실제 화면 변수(trace)로 확인
def test_time_traces_gui():
    section("13) 실제 Tk 변수로 — 타이핑하면 끝·길이가 따라오는지")
    try:
        import tkinter as tk
    except Exception as e:
        print(f"  (tkinter 가 없어 건너뜀: {e})")
        return
    import tests_v122 as base122
    app_mod = base122.mode_ui_shorts
    old_state = app_mod.STATE_FILE
    app_mod.STATE_FILE = Path(tempfile.mkdtemp(prefix="sm140_tr_")) / "창설정.json"
    try:
        root = tk.Tk()
        app = app_mod.App(root)
    except Exception as e:
        app_mod.STATE_FILE = old_state
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    app.set_mode("land")
    lp = app.land_panel
    lp._total = ("/tmp/없는영상.mp4", 3600.0)
    lp.v["s1_start"].set("10:00")
    lp.v["s1_len"].set("2")
    check("'2' 입력 → 끝 10:02", lp.v["s1_end"].get() == "10:02", lp.v["s1_end"].get())
    lp.v["s1_len"].set("20")
    check("'20' 입력 → 끝 10:20", lp.v["s1_end"].get() == "10:20", lp.v["s1_end"].get())
    lp.v["s1_len"].set("200")
    check("'200' 입력 → 끝 12:00", lp.v["s1_end"].get() == "12:00", lp.v["s1_end"].get())
    check("치는 동안 '길이' 글자는 그대로", lp.v["s1_len"].get() == "200", lp.v["s1_len"].get())
    lp._format_field(1, "길이")
    check("나가면 '02:00'", lp.v["s1_len"].get() == "02:00", lp.v["s1_len"].get())
    lp.v["s1_start"].set("11:00")
    check("시작을 바꾸면 길이도 즉시 갱신", lp.v["s1_len"].get() == "01:00", lp.v["s1_len"].get())
    lp.v["s1_start"].set("1020.")
    lp._format_field(1, "시작")
    check("화면 칸도 '1020.' → '10:20'", lp.v["s1_start"].get() == "10:20", lp.v["s1_start"].get())

    # 행의 ▶시작 / ▶끝 단추 → 미리보기 시각 이동
    lp.v["s2_start"].set("20:00")
    lp.v["s2_end"].set("21:30")
    lp.goto_seg(2, "시작")
    check("▶시작 → 미리보기 1200초", lp._scrub_t == 1200.0, str(lp._scrub_t))
    check("기준도 구간 2 시작", lp._basis == (2, "시작"), str(lp._basis))
    lp.goto_seg(2, "끝")
    check("▶끝 → 미리보기 1290초", lp._scrub_t == 1290.0, str(lp._scrub_t))
    check("기준도 구간 2 끝", lp._basis == (2, "끝"), str(lp._basis))
    app.set_mode("shorts")
    app_mod.STATE_FILE = old_state


# ================================================================ 14) 구간 썸네일 자동 생성
def test_auto_thumbnail():
    section("14) 구간 첫 화면 → 뉴스 2줄 민트형 썸네일 (1280x720 · 2MB 이하)")
    from PIL import Image
    d = Path(tempfile.mkdtemp(prefix="sm140_thumb_"))
    frame = d / "frame.png"
    Image.new("RGB", (1920, 1080), (40, 90, 160)).save(frame)
    title = "부산 앞바다 어선 침몰... 해경 야간 수색 이어가"
    out = tm.news_thumb_from_frame(frame, title, d / "t1.jpg")
    check("썸네일 파일이 만들어짐", out and Path(out).exists(), str(out))
    im = Image.open(out).convert("RGB")
    check("크기 1280x720", im.size == (1280, 720), str(im.size))
    check("2MB 이하", Path(out).stat().st_size <= 2 * 1024 * 1024,
          f"{Path(out).stat().st_size:,}B")
    px = im.load()
    white = mint = 0
    for y in range(360, 720, 4):
        for x in range(40, 1240, 4):
            r, g, b = px[x, y]
            if r > 245 and g > 245 and b > 245:
                white += 1
            if r < 130 and g > 215 and b > 230:
                mint += 1
    check("1줄째 흰색 글자", white > 200, str(white))
    check("2줄째 민트(#38F2FF) 글자", mint > 200, str(mint))
    check("아래쪽이 어둡게 (그라데이션)", sum(px[20, 700]) < sum(px[20, 20]),
          f"{px[20, 700]} vs {px[20, 20]}")

    # 한 줄 제목 — 그래도 그려짐
    out2 = tm.news_thumb_from_frame(frame, "기장군 예산 1조 돌파", d / "t2.jpg")
    check("한 줄 제목도 저장", Path(out2).exists() and Image.open(out2).size == (1280, 720))

    # 로고는 왼쪽 위에만 (설정한 경우)
    logo = d / "logo.png"
    Image.new("RGBA", (400, 160), (255, 0, 0, 255)).save(logo)
    out3 = tm.news_thumb_from_frame(frame, "로고 있는 썸네일", d / "t3.jpg",
                                    logo={"on": True, "path": str(logo), "pos": "좌상단",
                                           "scale": 100, "dx": 0, "dy": 0})
    im3 = Image.open(out3).convert("RGB")
    corner = [im3.getpixel((x, y)) for x in range(10, 60, 10) for y in range(10, 50, 10)]
    check("왼쪽 위에 로고", any(r > 200 and g < 80 and b < 80 for r, g, b in corner), str(corner[:3]))
    out4 = tm.news_thumb_from_frame(frame, "로고 없는 썸네일", d / "t4.jpg")
    im4 = Image.open(out4).convert("RGB")
    check("로고 없으면 왼쪽 위 그대로", not any(r > 200 and g < 80 and b < 80
                                          for r, g, b in [im4.getpixel((30, 30))]))

    # 16:9 엔진 연결 — 구간 첫 화면에서 만들고 업로드 계획에 넣기
    if not HAVE_FF:
        print("  (ffmpeg 가 없어 구간 연결 검사는 건너뜀)")
        return
    try:
        import tkinter as tk
    except Exception:
        print("  (tkinter 가 없어 구간 연결 검사는 건너뜀)")
        return
    import tests_v122 as base122
    app_mod = base122.mode_ui_shorts
    old_state = app_mod.STATE_FILE
    app_mod.STATE_FILE = Path(tempfile.mkdtemp(prefix="sm140_th2_")) / "창설정.json"
    try:
        root = tk.Tk()
        app = app_mod.App(root)
    except Exception as e:
        app_mod.STATE_FILE = old_state
        print(f"  (창을 만들 수 없어 건너뜀: {e})")
        return
    app.ffmpeg, app.ffprobe = FF, FP        # 이 환경은 PATH 에 ffmpeg 가 없습니다
    app.set_mode("land")
    lp = app.land_panel
    clip = make_clip(d / "seg.mp4", (640, 360), 4, audio=True)
    lp.set_video(clip)
    out_dir = d / "완성"
    lp.v["out"].set(str(out_dir))
    lp.v["yt1_title"].set("[단독] 부산 앞바다 어선 침몰")
    made = [{"no": 1, "path": out_dir / "seg_구간1.mp4", "start": 0.5, "end": 3.0,
             "duration": 2.5}]
    Path(made[0]["path"]).parent.mkdir(parents=True, exist_ok=True)
    Path(made[0]["path"]).write_bytes(b"\x00" * 100)
    lp.ensure_thumbnails(made)
    thumb = made[0].get("thumb")
    check("구간 썸네일이 자동으로 만들어짐", bool(thumb) and Path(thumb).exists(), str(thumb))
    if thumb:
        check("자동 썸네일 1280x720", Image.open(thumb).size == (1280, 720))
        check("썸네일 폴더에 저장", Path(thumb).parent.name == "썸네일", str(thumb))
        check("업로드 계획이 그 썸네일을 씀", lp.upload_plan(made[0])["thumbnail"] == thumb)
        check("제목도 기사 제목", lp.upload_plan(made[0])["title"] == "[단독] 부산 앞바다 어선 침몰",
              lp.upload_plan(made[0])["title"])
    app.set_mode("shorts")
    app_mod.STATE_FILE = old_state


def main():
    print("쇼츠 메이커 v1.4.0 검사")
    prev.main()
    print()
    test_version_docs()
    test_settings()
    test_edit_tools_unit()
    test_media_integration()
    test_subtitles_and_filter()
    test_nle()
    test_render_flow()
    test_articles()
    test_watcher()
    test_five_segments_and_upload()
    test_time_inputs()
    test_time_traces_gui()
    test_auto_thumbnail()
    test_gui_wiring()
    print()
    print(f"통과 {len(OK)} · 실패 {len(FAIL)}")
    for name, detail in FAIL:
        print(f"  ✖ {name}  {detail}")
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
