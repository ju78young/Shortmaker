# -*- coding: utf-8 -*-
"""뉴스데스크(Auto-News) 큐시트 불러오기 — 쇼츠 메이커 v2.1.0

무엇을 하나
  같은 PC(또는 사내망)에서 도는 **뉴스데스크**(`ju78young/Auto-News`)의 오늘 큐시트를 읽어,
  쇼츠메이커의 구간 칸을 한 번에 채웁니다.
      · 구간 수     : 큐시트의 리포트 항목 수(최대 20)
      · 기사 본문   : 그 기사의 본문(음성 대조용) · 첫 문장 · 끝 문장
      · 유튜브 제목 : 기사 제목 그대로

세 가지 길 (어느 것이든 되면 됩니다)
  1) **서버(HTTP)** — 뉴스데스크를 켜 둔 PC 주소(기본 http://127.0.0.1:8765).
       로그인: 데스크 비밀번호 또는 이름+PIN → 토큰을 받아
       `GET /api/programs` · `/api/cuesheets?date=` · `/api/cuesheets/{날짜}/{뉴스}/script`
  2) **자료 폴더** — 뉴스데스크의 data 폴더(`cuesheets/cue_*.json`, `articles/art_*.json`).
       로그인 없이 파일만 읽습니다. (뉴스데스크를 켜지 않아도 됨)
  3) **내보낸 파일** — [송출 리스트 내보내기]로 받은 `cuesheet_*.json`, 또는
       소니/맥스나인 송출 XML(v2.1.5 — `<cuesheet>`·`<news>` 두 모양 모두 읽음).
       JSON 내보내기 파일에는 제목·길이만 있고 **본문이 없습니다**(서버·폴더로 불러오면 본문까지).

항목 번호로 고르기 (v2.1.5)
  큐시트에는 NO·소요(예상 길이)·누적(예상 시작 시각)이 있습니다. 사용자가 `3, 5, 6, 7`
  처럼 **자를 번호**만 적으면 그 항목만 골라, 분석기에는 그 항목의 예상 시간대를 넘깁니다
  (`windows_from_items`) — 영상 전체를 훑지 않아 훨씬 빠르고 정확합니다.

표준 라이브러리만 씁니다(urllib·json).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_ITEMS = 20                 # 쇼츠메이커 구간 최대(20)
DEFAULT_URL = "http://127.0.0.1:8765"
# 큐시트 항목 구분 — Auto-News 의 ARTICLE_TYPES 와 같은 이름
ALL_TYPES = ("리포트", "단신", "대담", "스팟", "인터뷰", "영상", "기타")
REPORT_TYPES = ("리포트",)


class NewsDeskError(Exception):
    """불러오기 실패 — 화면에 그대로 보여 줄 한국어 이유"""


# ---------------------------------------------------------------- HTTP
def normalize_base(url):
    raw = str(url or "").strip()
    if not raw:
        raw = DEFAULT_URL
    if not re.match(r"^https?://", raw, re.I):
        raw = "http://" + raw
    return raw.rstrip("/")


def _request(url, token=None, data=None, timeout=12):
    body = None
    headers = {"Accept": "application/json"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            payload = json.loads(e.read().decode("utf-8", "replace"))
            detail = str(payload.get("message") or payload.get("error") or "")
        except Exception:
            detail = ""
        if e.code == 401:
            raise NewsDeskError("뉴스데스크 로그인이 필요합니다 — 이름+PIN 또는 데스크 비밀번호를 "
                                "확인해 주세요" + (f" ({detail})" if detail else ""))
        if e.code == 403:
            raise NewsDeskError("뉴스데스크 권한이 없습니다 — 데스크(관리자) 계정으로 로그인해 주세요")
        if e.code == 404:
            raise NewsDeskError("뉴스데스크에서 그 자료를 찾지 못했습니다 — 날짜·프로그램을 확인해 주세요")
        raise NewsDeskError(f"뉴스데스크 응답 오류 {e.code}" + (f" — {detail}" if detail else ""))
    except urllib.error.URLError as e:
        raise NewsDeskError(
            f"뉴스데스크 서버에 연결하지 못했습니다 ({url}) — "
            "① 뉴스데스크 프로그램이 켜져 있는지 ② 주소(예: http://127.0.0.1:8765)가 맞는지 "
            f"확인해 주세요. ({e.reason})")
    except Exception as e:
        raise NewsDeskError(f"뉴스데스크 응답을 읽지 못했습니다: {e}")
    try:
        return json.loads(raw) if raw.strip() else {}
    except Exception:
        raise NewsDeskError("뉴스데스크 응답이 JSON 이 아닙니다 — 주소가 뉴스데스크인지 확인해 주세요")


def login(url, password=None, name=None, pin=None, timeout=12):
    """뉴스데스크 로그인 → 토큰. 데스크 비밀번호가 있으면 관리자로, 없으면 이름+PIN"""
    base = normalize_base(url)
    if str(password or "").strip():
        data = {"mode": "admin", "password": str(password).strip()}
    elif str(name or "").strip() and str(pin or "").strip():
        data = {"name": str(name).strip(), "pin": str(pin).strip()}
    else:
        raise NewsDeskError("뉴스데스크 로그인 정보가 필요합니다 — 데스크 비밀번호 또는 이름+PIN")
    res = _request(f"{base}/api/auth/login", data=data, timeout=timeout)
    token = str(res.get("token") or "")
    if not token:
        raise NewsDeskError("뉴스데스크 로그인에 실패했습니다 — 비밀번호·PIN 을 확인해 주세요")
    return token, res.get("user") or {}


def list_programs(url, token=None, timeout=10):
    res = _request(f"{normalize_base(url)}/api/programs", token=token, timeout=timeout)
    rows = res.get("programs") or res.get("items") or []
    return [{"id": str(p.get("id") or p.get("news_id") or ""),
             "name": str(p.get("name") or p.get("title") or p.get("id") or "")}
            for p in rows if isinstance(p, dict)]


def list_cuesheets(url, token=None, date=None, timeout=10):
    base = normalize_base(url)
    q = f"?date={urllib.parse.quote(str(date))}" if date else ""
    res = _request(f"{base}/api/cuesheets{q}", token=token, timeout=timeout)
    rows = res.get("cuesheets") or []
    return [c for c in rows if isinstance(c, dict)]


def fetch_script(url, token, date, news_id, timeout=20):
    """큐시트 하나의 스크립트 — 제목·구분·본문·길이가 한 번에 오는 엔드포인트"""
    base = normalize_base(url)
    path = (f"{base}/api/cuesheets/{urllib.parse.quote(str(date))}/"
            f"{urllib.parse.quote(str(news_id))}/script")
    res = _request(path, token=token, timeout=timeout)
    script = res.get("script") or {}
    if not isinstance(script, dict):
        raise NewsDeskError("뉴스데스크 큐시트 형식을 읽지 못했습니다")
    return script


def fetch_cuesheet(url, token, date, news_id, timeout=20):
    base = normalize_base(url)
    path = (f"{base}/api/cuesheets/{urllib.parse.quote(str(date))}/"
            f"{urllib.parse.quote(str(news_id))}")
    res = _request(path, token=token, timeout=timeout)
    return res.get("cuesheet") or {}


def fetch_article(url, token, article_id, timeout=12):
    base = normalize_base(url)
    res = _request(f"{base}/api/articles/{urllib.parse.quote(str(article_id))}",
                   token=token, timeout=timeout)
    return res.get("article") or res


def server_items(url, token, date, news_id, types=REPORT_TYPES, skip_skip=True,
                 timeout=20):
    """서버에서 큐시트 하나를 받아 구간 목록으로 → (items, info)"""
    script = fetch_script(url, token, date, news_id, timeout=timeout)
    items = script.get("items") or []
    if items:
        rows = [{"순번": it.get("order"), "제목": it.get("title") or "",
                 "구분": it.get("type") or "", "배지": it.get("badge") or "",
                 "길이": it.get("duration_sec") or 0, "상태": it.get("status") or "",
                 "본문": it.get("body") or "", "앵커": it.get("anchor") or "",
                 "누적": it.get("start_offset"),
                 "클립": it.get("clip_id") or ""} for it in items if isinstance(it, dict)]
    else:
        cue = fetch_cuesheet(url, token, date, news_id, timeout=timeout)
        rows = []
        for it in cue.get("items") or []:
            art = {}
            if it.get("article_id"):
                try:
                    art = fetch_article(url, token, it["article_id"], timeout=timeout)
                except Exception:
                    art = {}
            rows.append({"순번": it.get("order"), "제목": art.get("title") or it.get("title") or "",
                         "구분": art.get("type") or it.get("type") or "",
                         "배지": art.get("badge") or it.get("badge") or "",
                         "길이": it.get("duration_sec") or 0,
                         "상태": it.get("status") or "",
                         "본문": art.get("body") or it.get("body") or "",
                         "앵커": art.get("anchor") or it.get("anchor") or "",
                         "누적": it.get("start_offset"),
                         "클립": art.get("clip_id") or it.get("clip_id") or ""})
    info = {"뉴스": script.get("news_name") or news_id, "날짜": script.get("date") or date,
            "제목": script.get("title") or "", "상태": script.get("status") or ""}
    return build_items(rows, types=types, skip_skip=skip_skip), info


# ---------------------------------------------------------------- 파일
def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def find_cuesheet_files(data_dir, date=None):
    """자료 폴더에서 큐시트 파일 목록 (최신 날짜 먼저)"""
    root = Path(str(data_dir or "")).expanduser()
    if not root.is_dir():
        raise NewsDeskError(f"뉴스데스크 자료 폴더를 찾지 못했습니다: {root}")
    cue_dir = root / "cuesheets" if (root / "cuesheets").is_dir() else root
    files = sorted(cue_dir.glob("cue_*.json"), reverse=True)
    if date:
        want = str(date)
        files = [p for p in files if want in p.name] + [p for p in files if want not in p.name]
    if not files:
        raise NewsDeskError(f"큐시트 파일(cue_*.json)이 없습니다: {cue_dir}")
    return files


def folder_items(data_dir, date=None, news=None, path=None, types=REPORT_TYPES,
                 skip_skip=True):
    """자료 폴더(또는 큐시트 파일 하나)에서 구간 목록을 만듭니다 → (items, info)"""
    root = Path(str(data_dir or "")).expanduser()
    if path:
        if str(path).lower().endswith(".xml"):
            # v2.1.5 — 소니/맥스나인 송출 XML
            return xml_items(path, types=types, skip_skip=skip_skip)
        cue = _read_json(path)
    else:
        files = find_cuesheet_files(root, date)
        if news:
            want = str(news).strip().lower()
            picked = [p for p in files if want in p.name.lower()]
            files = picked or files
        cue = _read_json(files[0])
    if not isinstance(cue, dict):
        raise NewsDeskError("큐시트 파일 형식을 읽지 못했습니다")
    items = cue.get("items") or []
    rows = []
    art_dir = root / "articles"
    for it in items:
        if not isinstance(it, dict):
            continue
        art = {}
        aid = str(it.get("article_id") or "")
        if aid:
            p = art_dir / f"art_{aid}.json"
            if not p.is_file():
                p = art_dir / f"{aid}.json"
            if p.is_file():
                try:
                    art = _read_json(p)
                except Exception:
                    art = {}
        rows.append({"순번": it.get("order"), "제목": art.get("title") or it.get("title") or "",
                     "구분": art.get("type") or it.get("type") or "",
                     "배지": art.get("badge") or it.get("badge") or "",
                     "길이": it.get("duration_sec") or 0,
                     "상태": it.get("status") or "",
                     "본문": art.get("body") or it.get("body") or "",
                     "앵커": art.get("anchor") or it.get("anchor") or "",
                     "누적": it.get("start_offset"),
                     "클립": art.get("clip_id") or it.get("clip_id") or ""})
    info = {"뉴스": cue.get("news_name") or cue.get("news_id") or "",
            "날짜": cue.get("date") or "", "제목": cue.get("title") or "",
            "상태": cue.get("status") or ""}
    return build_items(rows, types=types, skip_skip=skip_skip), info


# ---------------------------------------------------------------- 번호 고르기 (v2.1.5)
def _int_or_none(v):
    if v in (None, "", "-"):
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def parse_numbers(text, allowed=None):
    """'3, 5, 6, 7' · '3-5' · '3 5 6' → [3, 5, 6, 7] (중복·범위 정리, allowed 밖은 뺌)

    큐시트의 **자를 번호**를 사람이 짧게 적을 때 쓰는 표기를 그대로 받습니다.
    """
    raw = str(text or "")
    got = set()
    for part in re.split(r"[,;\s/]+|、", raw):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d{1,3})\s*[-~∼]\s*(\d{1,3})$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            lo, hi = min(a, b), max(a, b)
            got.update(range(lo, hi + 1))
            continue
        if re.match(r"^\d{1,3}$", part):
            got.add(int(part))
    if allowed is not None:
        keep = {int(v) for v in allowed}
        got = {n for n in got if n in keep}
    return sorted(got)


def filter_items(items, numbers=None, types=None, report_only=False):
    """항목 목록 → 고른 번호만 (번호가 비었으면 전부) · 원래 번호는 '큐시트번호' 로 보존"""
    rows = list(items or [])
    nums = list(numbers or [])
    out = []
    for it in rows:
        no = _int_or_none(it.get("순번")) or 0
        if nums and no not in nums:
            continue
        if report_only and str(it.get("구분") or "") != "리포트":
            continue
        row = dict(it)
        row["큐시트번호"] = no
        out.append(row)
    for k, row in enumerate(out, 1):
        row["no"] = k
    return out


def windows_from_items(items, offset=0.0, margin=None):
    """항목 목록 → 분석기에 넘길 예상 시간대

    [{'no','순번','제목','예상시작','예상끝','길이','소요'}]
    · 누적(예상 시작)이 없으면 앞 항목들의 소요를 더해 만듭니다.
    · `offset` 은 '프로그램 시작 = 영상 몇 초' 보정입니다 (녹화가 조금 앞/뒤에서 시작).
    """
    out = []
    running = 0
    try:
        base = float(offset or 0.0)
    except (TypeError, ValueError):
        base = 0.0
    for it in items or []:
        dur = _int_or_none(it.get("길이")) or 0
        cum = _int_or_none(it.get("누적"))
        start = (cum if cum is not None else running)
        end = start + max(0, dur)
        running = end
        s = max(0.0, base + float(start))
        e = max(s, base + float(end))
        out.append({"no": it.get("no") or it.get("순번"),
                    "순번": it.get("큐시트번호") or it.get("순번"),
                    "제목": str(it.get("제목") or ""),
                    "예상시작": round(s, 2), "예상끝": round(e, 2),
                    "길이": round(e - s, 2), "소요": dur,
                    "누적": start})
    return out


def cumulative_text(sec):
    """초 → '12:34' (큐시트 누적 칸 표시용)"""
    try:
        sec = max(0, int(round(float(sec or 0))))
    except (TypeError, ValueError):
        sec = 0
    return f"{sec // 60}:{sec % 60:02d}"


# ---------------------------------------------------------------- 송출 XML (v2.1.5)
def _mmss_to_sec(text):
    """'01:58' · '01:02:03' · '118' → 초"""
    raw = str(text or "").strip()
    if not raw:
        return None
    parts = raw.split(":")
    try:
        vals = [float(p) for p in parts]
    except ValueError:
        return None
    sec = 0.0
    for v in vals:
        sec = sec * 60 + v
    return int(round(sec))


def xml_items(path, types=REPORT_TYPES, skip_skip=True):
    """송출 큐시트 XML → (items, info) — 뉴스데스크/소니 두 모양 모두

    · 뉴스데스크: `<cuesheet><item order type duration startOffset status><title>…`
    · 소니:       `<news><item><row><title><news_id><reporter><start_time>(소요)
                  `<end_time>(누적)…`
    """
    import xml.etree.ElementTree as ET
    p = Path(str(path))
    if not p.is_file():
        raise NewsDeskError(f"큐시트 XML 파일을 찾지 못했습니다: {p}")
    try:
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        root = ET.fromstring(raw.encode("utf-8"))
    except Exception as e:
        raise NewsDeskError(f"큐시트 XML 을 읽지 못했습니다 ({p.name}): {e}")

    def _text(node, *names):
        for name in names:
            got = node.find(name)
            if got is not None and (got.text or "").strip():
                return (got.text or "").strip()
        return ""

    rows = []
    news_name = root.get("news") or root.get("newsId") or ""
    date = root.get("date") or ""
    for k, node in enumerate(root.iter("item"), 1):
        order = node.get("order") or _text(node, "row") or k
        title = _text(node, "title")
        author = node.get("author") or _text(node, "reporter", "author") or ""
        body = _text(node, "body")
        anchor = _text(node, "anchor")
        kind = node.get("type") or _text(node, "news_gubun") or "리포트"
        if kind in ("0", "1", "2", "3"):      # 소니 구분 코드: 1=리포트
            kind = "리포트" if kind == "1" else ("스팟" if kind == "2" else "기타")
        dur = node.get("duration") or _text(node, "start_time")
        dur_sec = _int_or_none(dur)
        if dur_sec is None:
            dur_sec = _mmss_to_sec(dur)
        cum = node.get("startOffset")
        cum_sec = _int_or_none(cum)
        if cum_sec is None:
            end_sec = _mmss_to_sec(_text(node, "end_time"))
            cum_sec = None if end_sec is None else max(0, end_sec - int(dur_sec or 0))
        rows.append({"순번": _int_or_none(order) or k, "제목": title, "구분": kind,
                     "배지": node.get("badge") or "", "길이": dur_sec or 0,
                     "상태": node.get("status") or "", "본문": body, "앵커": anchor,
                     "누적": cum_sec, "작성자": author,
                     "클립": _text(node, "video1") or node.get("articleId") or ""})
    info = {"뉴스": news_name, "날짜": date, "제목": _text(root, "title"),
            "상태": root.get("status") or "", "형식": "XML"}
    if not rows:
        raise NewsDeskError("큐시트 XML 안에 항목(item)이 없습니다 — 다른 파일인지 확인해 주세요")
    return build_items(rows, types=types, skip_skip=skip_skip), info


# ---------------------------------------------------------------- 공통 변환
def _clean_type(value):
    raw = str(value or "").strip()
    if raw in ALL_TYPES:
        return raw
    for t in ALL_TYPES:
        if t in raw:
            return t
    return raw or "기타"


def build_items(rows, types=REPORT_TYPES, skip_skip=True):
    """큐시트 행 → 구간 목록 (순서대로 · 구분 필터 · SKIP 제외 · 최대 20)

    돌려주는 값: [{'순번','제목','구분','배지','길이','본문','첫문장','끝문장','클립','상태'}]
    """
    import article_segments as art          # 문장 나누기 규칙을 한 곳에서 쓰기 (부를 때만)
    keep = [str(t).strip() for t in (types or ()) if str(t).strip()]
    out = []
    for row in rows or []:
        kind = _clean_type(row.get("구분"))
        if keep and kind not in keep:
            continue
        status = str(row.get("상태") or "").strip()
        if skip_skip and status.upper() == "SKIP":
            continue
        title = str(row.get("제목") or "").strip()
        body = str(row.get("본문") or "").strip()
        anchor = str(row.get("앵커") or "").strip()
        if not title and not body and not anchor:
            continue
        text = body or anchor
        try:
            sents = art.sentences(text) if text else []
        except Exception:
            sents = []
        out.append({"순번": int(row.get("순번") or (len(out) + 1)),
                    "제목": title or (sents[0][:80] if sents else ""),
                    "구분": kind, "배지": row.get("배지") or "",
                    "길이": int(row.get("길이") or 0),
                    "누적": _int_or_none(row.get("누적")),      # v2.1.5 — 예상 시작(초)
                    "본문": text, "앵커": anchor,
                    "첫문장": (sents[0] if sents else ""),
                    "끝문장": (sents[-1] if sents else ""),
                    "클립": row.get("클립") or "", "상태": status,
                    # v2.1.6 — 사진에서 읽은 줄: 인쇄된 누적(그 줄이 끝나는 시각)·사진 표시를 지님
                    **({"인쇄누적": _int_or_none(row.get("인쇄누적")),
                        "사진": True} if row.get("사진") else {})})
        if len(out) >= MAX_ITEMS:
            break
    return out


def item_article_text(item):
    """구간 하나 → 쇼츠메이커 기사 글(4칸 표) — 유튜브 제목·첫 문장·끝 문장·본문"""
    import article_segments as art
    title = str(item.get("제목") or "").strip()
    body = str(item.get("본문") or item.get("앵커") or "").strip()
    head = str(item.get("첫문장") or "").strip()
    tail = str(item.get("끝문장") or "").strip()
    if not head and body:
        try:
            sents = art.sentences(body)
            head = sents[0] if sents else ""
        except Exception:
            head = ""
    if not tail and body:
        try:
            sents = art.sentences(body)
            tail = sents[-1] if sents else ""
        except Exception:
            tail = ""
    return art.format_article_text(title=title, start=head, end=tail, body=body)


def summary_line(items, info=None):
    """한 줄 요약 — 화면·진행 기록용"""
    info = info or {}
    head = " · ".join(x for x in (str(info.get("날짜") or ""), str(info.get("뉴스") or "")) if x)
    n_body = len([i for i in items if str(i.get("본문") or "").strip()])
    return (f"뉴스데스크{(' ' + head) if head else ''} — 항목 {len(items)}개"
            + (f" (본문 {n_body}개)" if items else "")
            + ("" if n_body == len(items) else
               " · 본문이 없는 항목은 제목만 채워집니다(서버·자료 폴더로 불러오면 본문까지)"))
