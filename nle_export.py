# -*- coding: utf-8 -*-
"""다빈치 리졸브 · 프리미어 · 파이널컷용 프로젝트 내보내기 (v1.4.0)

쇼츠 메이커가 만든 구간(컷)과 말자막을 편집 프로그램에서 바로 열 수 있게
  · FCP7 XML(.xml)  — 다빈치 리졸브 [파일 > 가져오기 > 타임라인], 프리미어 [파일 > 가져오기]
  · SRT(.srt)       — 자막 트랙 (리졸브는 자막을 따로 불러옵니다)
로 저장합니다. 원본 영상은 자르기만 하고 다시 만들지 않습니다(원본 화질 유지).

표준 라이브러리만 씁니다.
"""
from __future__ import annotations

import math
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom


def _frames(sec, fps):
    return max(0, int(round(float(sec) * float(fps or 30))))


def _rate(fps):
    fps = float(fps or 30)
    if abs(fps - round(fps)) < 0.01:
        return int(round(fps)), "FALSE"
    # 29.97 같은 경우 → 30000/1001
    if abs(fps - 29.97) < 0.02:
        return 30, "TRUE"
    if abs(fps - 23.976) < 0.02:
        return 24, "TRUE"
    if abs(fps - 59.94) < 0.02:
        return 60, "TRUE"
    return int(round(fps)) or 30, "FALSE"


def srt_time(t):
    ms = int(round(max(0.0, float(t)) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def chunks_to_srt(chunks):
    """자막 조각 [(시작, 끝, 글자, …), …] → SRT 글 (구간 시작 = 0초)"""
    out, n = [], 0
    for c in chunks or []:
        try:
            a, b, text = float(c[0]), float(c[1]), str(c[2])
        except (TypeError, ValueError, IndexError):
            continue
        text = text.strip()
        if not text or b <= a:
            continue
        n += 1
        out += [str(n), f"{srt_time(a)} --> {srt_time(b)}", text, ""]
    return "\n".join(out)


def normalize_segments(segments, total=None):
    """(시작, 끝) 목록을 겹치지 않게 정리 — 잘못된 구간은 버림"""
    out = []
    for seg in segments or []:
        try:
            a, b = float(seg[0]), float(seg[1])
        except (TypeError, ValueError, IndexError):
            continue
        if total:
            a, b = max(0.0, min(float(total), a)), max(0.0, min(float(total), b))
        if b - a < 0.05:
            continue
        if out and a < out[-1][1]:
            a = out[-1][1]
        if b - a >= 0.05:
            out.append((a, b))
    return out


def path_to_url(path):
    """로컬 경로 → file:// URL (윈도우 C:\\… 도 됨)"""
    txt = str(path)
    if re.match(r"^[A-Za-z]:[\\/]", txt):       # 윈도우 경로 — 이 컴퓨터에 그 드라이브가 없어도
        txt = txt.replace("\\", "/")
        return urllib.parse.quote("file:///" + txt, safe="/:")
    p = Path(txt).resolve()
    posix = p.as_posix()
    if posix.startswith("/"):
        url = "file://" + posix
    else:
        url = "file:///" + posix
    return urllib.parse.quote(url, safe="/:")


def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = str(text)
    return el


def build_fcp7_xml(source, segments, fps=30, width=1080, height=1920, title="",
                   has_audio=True, source_duration=None, source_name=None):
    """FCP7 XML(xmeml) 글.

    segments : [(시작, 끝), …] 원본 시각(초) — 이어 붙인 순서 그대로 타임라인에 놓임
    """
    segs = normalize_segments(segments, source_duration)
    if not segs:
        raise ValueError("내보낼 구간이 없습니다.")
    tb, ntsc = _rate(fps)
    src = Path(source)
    name = source_name or src.name
    dur_total = sum(b - a for a, b in segs)
    total_frames = _frames(dur_total, tb)
    src_dur_frames = _frames(source_duration or segs[-1][1], tb)

    root = ET.Element("xmeml", version="5")
    seq = _sub(root, "sequence", id="sequence-1")
    _sub(seq, "name", title or f"{src.stem}_프로젝트")
    _sub(seq, "duration", total_frames)
    rate = _sub(seq, "rate")
    _sub(rate, "timebase", tb)
    _sub(rate, "ntsc", ntsc)
    _sub(seq, "in", 0)
    _sub(seq, "out", total_frames)
    tc = _sub(seq, "timecode")
    tcrate = _sub(tc, "rate")
    _sub(tcrate, "timebase", tb)
    _sub(tcrate, "ntsc", ntsc)
    _sub(tc, "string", "00:00:00:00")
    _sub(tc, "frame", 0)
    _sub(tc, "displayformat", "NDF")

    # 타임라인 표시용 — 9:16 이면 세로, 16:9 면 가로
    media = _sub(seq, "media")
    video = _sub(media, "video")
    vfmt = _sub(video, "format")
    sc = _sub(vfmt, "samplecharacteristics")
    _sub(sc, "width", int(width or 1080))
    _sub(sc, "height", int(height or 1920))
    _sub(sc, "anamorphic", "FALSE")
    _sub(sc, "pixelaspectratio", "square")
    _sub(sc, "fielddominance", "none")
    vrate = _sub(sc, "rate")
    _sub(vrate, "timebase", tb)
    _sub(vrate, "ntsc", ntsc)

    def file_node(parent):
        f = _sub(parent, "file", id="file-1")
        _sub(f, "name", name)
        _sub(f, "pathurl", path_to_url(src))
        fr = _sub(f, "rate")
        _sub(fr, "timebase", tb)
        _sub(fr, "ntsc", ntsc)
        _sub(f, "duration", src_dur_frames)
        fm = _sub(f, "media")
        fv = _sub(fm, "video")
        fsc = _sub(fv, "samplecharacteristics")
        _sub(fsc, "width", int(width or 1080))
        _sub(fsc, "height", int(height or 1920))
        _sub(fsc, "anamorphic", "FALSE")
        _sub(fsc, "pixelaspectratio", "square")
        _sub(fsc, "fielddominance", "none")
        if has_audio:
            fa = _sub(fm, "audio")
            _sub(fa, "channelcount", 2)
        return f

    vtrack = _sub(video, "track")
    _sub(vtrack, "enabled", "TRUE")
    _sub(vtrack, "locked", "FALSE")

    atrack = None
    if has_audio:
        audio = _sub(media, "audio")
        _sub(audio, "numOutputChannels", 2)
        atrack = _sub(audio, "track")
        _sub(atrack, "enabled", "TRUE")
        _sub(atrack, "locked", "FALSE")

    tl = 0
    for i, (a, b) in enumerate(segs, 1):
        ain, aout = _frames(a, tb), _frames(b, tb)
        length = max(1, aout - ain)
        for parent, kind in ((vtrack, "video"), (atrack, "audio")):
            if parent is None:
                continue
            item = _sub(parent, "clipitem", id=f"{kind}-clipitem-{i}")
            _sub(item, "name", re.sub(r"\s+", " ", src.stem)[:60])
            _sub(item, "duration", length)
            irate = _sub(item, "rate")
            _sub(irate, "timebase", tb)
            _sub(irate, "ntsc", ntsc)
            _sub(item, "start", tl)
            _sub(item, "end", tl + length)
            _sub(item, "in", ain)
            _sub(item, "out", aout)
            file_node(item)
            if kind == "audio":
                st = _sub(item, "sourcetrack")
                _sub(st, "mediatype", "audio")
                _sub(st, "trackindex", 1)
            _sub(item, "enabled", "TRUE")
        tl += length

    # 구간 표시(마커) — 리졸브 타임라인에서 한눈에 보이게
    tl = 0
    for i, (a, b) in enumerate(segs, 1):
        length = max(1, _frames(b, tb) - _frames(a, tb))
        mk = _sub(seq, "marker")
        _sub(mk, "name", f"구간 {i}")
        _sub(mk, "in", tl)
        _sub(mk, "out", tl + length)
        tl += length

    xml = ET.tostring(root, encoding="utf-8")
    try:
        pretty = minidom.parseString(xml).toprettyxml(indent="  ", encoding="UTF-8")
        body = pretty.decode("utf-8")
        body = re.sub(r"^<\?xml[^>]*\?>\s*", "", body)
    except Exception:
        body = xml.decode("utf-8")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + body


def safe_stem(text, fallback="프로젝트"):
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", str(text or "")).strip("_")
    return s[:60] or fallback


def export_nle(out_dir, stem, source, segments, chunks=None, fps=30, width=1080,
               height=1920, title="", has_audio=True, source_duration=None):
    """XML·SRT 를 out_dir 에 저장하고 만든 경로를 돌려줍니다.

    반환: {"xml": Path, "srt": Path 또는 None, "segments": n, "duration": 초}
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = safe_stem(stem)
    segs = normalize_segments(segments, source_duration)
    xml_path = out_dir / f"{base}.xml"
    xml_path.write_text(build_fcp7_xml(source, segs, fps=fps, width=width, height=height,
                                       title=title, has_audio=has_audio,
                                       source_duration=source_duration),
                        encoding="utf-8")
    srt_path = None
    srt = chunks_to_srt(chunks)
    if srt.strip():
        srt_path = out_dir / f"{base}.srt"
        srt_path.write_text(srt, encoding="utf-8-sig")
    return {"xml": xml_path, "srt": srt_path, "segments": len(segs),
            "duration": round(sum(b - a for a, b in segs), 3)}
