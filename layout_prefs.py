# -*- coding: utf-8 -*-
"""쇼츠 메이커 v1.4.9 — 카드 배치(layout.json) 저장·불러오기

사용자가 [⚙ 배치 편집] 창에서 고른 카드별 설정을 프로그램 데이터 폴더
(`sm.BASE / "layout.json"`)에 남깁니다.

  · 어느 단(1·2·3단 / 2단 보기는 왼쪽·오른쪽)에 둘지
  · 같은 단 안에서의 순서
  · 기본 접힘 여부
  · 화면에서 숨김 여부

비율(단 폭·상하 높이·미리보기 크기)은 창설정.json 에 이미 저장되는 값을
그대로 쓰고, 편집 창이 그 값을 읽어 보여 주고 바꿔 저장합니다.
"""
import json
from pathlib import Path

COLS3 = ("1", "2", "3")
COLS2 = ("L", "R")
COL_LABELS3 = {"1": "1단", "2": "2단", "3": "3단"}
COL_LABELS2 = {"L": "왼쪽", "R": "오른쪽"}
LAYOUTS = ("2", "3")

# (키, 화면에 보일 이름, 3단 기본 단, 2단 기본 단)
CARDS = {
    "shorts": [
        ("files", "파일", "1", "L"),
        ("edit", "영상 손질 · 가이드", "1", "L"),
        ("logo", "로고", "1", "L"),
        ("title", "제목 모양", "1", "L"),
        ("subtitle", "말자막 모양", "1", "L"),
        ("background", "배경", "1", "L"),
        ("options", "옵션 · 성능", "1", "L"),
        ("jobs", "구간", "2", "L"),
        ("jobs_list", "제작 목록", "2", "L"),
        ("preview", "미리보기", "3", "R"),
        ("log", "진행 기록", "2", "R"),
    ],
    "land": [
        ("auto", "AUTO 모드", "1", "L"),
        ("video", "원본 영상", "1", "L"),
        ("tools", "영상 손질 · 가이드", "1", "L"),
        ("logo", "로고", "1", "L"),
        ("subtitle", "말자막", "1", "L"),
        ("segment", "구간 자르기", "2", "L"),
        ("segup", "구간별 제목 · 썸네일", "2", "L"),
        ("output", "출력", "2", "L"),
        ("preview", "미리보기", "3", "R"),
        ("log", "진행 기록", "2", "R"),
    ],
}
TAB_LABELS = {"shorts": "쇼츠 제작 (9:16)", "land": "가로 영상 편집 (16:9)"}
PREVIEW_SCALE_MIN, PREVIEW_SCALE_MAX = 0.5, 1.6
PREVIEW_SCALE_DEFAULT = 1.0

LIVE = ("preview",)        # 화면에서 숨길 수 없는 카드 (미리보기가 없으면 앱이 쓸모없음)


def card_label(tab, key):
    for k, label, _c3, _c2 in CARDS.get(tab, []):
        if k == key:
            return label
    return key


def defaults(tab, layout):
    """기본 배치 — v1.4.5 화면 그대로"""
    layout = "3" if str(layout) == "3" else "2"
    order, cards = [], {}
    for key, _label, c3, c2 in CARDS.get(tab, []):
        order.append(key)
        cards[key] = {"col": (c3 if layout == "3" else c2), "hidden": False, "collapsed": False}
    return {"order": order, "cards": cards}


def default_all():
    out = {"version": 1, "tabs": {}, "preview_scale": {}}
    for tab in CARDS:
        out["tabs"][tab] = {lay: defaults(tab, lay) for lay in LAYOUTS}
        out["preview_scale"][tab] = PREVIEW_SCALE_DEFAULT
    return out


def _clean(tab, layout, raw, base=None):
    """저장된 값에서 이 탭·배치에 쓸 수 있는 것만 골라 기본값 위에 덮습니다."""
    good = defaults(tab, layout)
    if base:
        good = json.loads(json.dumps(base))
    cols = COLS3 if str(layout) == "3" else COLS2
    if not isinstance(raw, dict):
        return good
    order = [k for k in (raw.get("order") or []) if k in good["cards"]]
    for key in good["order"]:            # 빠진 카드는 뒤에 붙임
        if key not in order:
            order.append(key)
    cards = raw.get("cards") if isinstance(raw.get("cards"), dict) else {}
    for key, props in good["cards"].items():
        got = cards.get(key) if isinstance(cards.get(key), dict) else {}
        col = str(got.get("col", props["col"]))
        props["col"] = col if col in cols else props["col"]
        props["hidden"] = bool(got.get("hidden", props["hidden"])) and key not in LIVE
        props["collapsed"] = bool(got.get("collapsed", props["collapsed"]))
    good["order"] = order
    return good


def load(path=None):
    path = Path(path) if path is not None else None
    data = {}
    if path is not None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    out = default_all()
    if not isinstance(data, dict):
        return out
    tabs = data.get("tabs") if isinstance(data.get("tabs"), dict) else {}
    for tab in CARDS:
        got = tabs.get(tab) if isinstance(tabs.get(tab), dict) else {}
        for lay in LAYOUTS:
            if lay in got:
                out["tabs"][tab][lay] = _clean(tab, lay, got.get(lay), out["tabs"][tab][lay])
        scales = data.get("preview_scale") if isinstance(data.get("preview_scale"), dict) else {}
        try:
            s = float(scales.get(tab, PREVIEW_SCALE_DEFAULT))
        except (TypeError, ValueError):
            s = PREVIEW_SCALE_DEFAULT
        out["preview_scale"][tab] = min(PREVIEW_SCALE_MAX, max(PREVIEW_SCALE_MIN, s))
    return out


def save(data, path):
    try:
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def get(data, tab, layout):
    """지금 탭·배치의 {order, cards} (없으면 기본값)"""
    try:
        return data["tabs"][tab]["3" if str(layout) == "3" else "2"]
    except Exception:
        return defaults(tab, layout)


def set_card(data, tab, layout, key, **props):
    conf = get(data, tab, layout)
    card = conf["cards"].setdefault(key, {"col": "1", "hidden": False, "collapsed": False})
    for k, v in props.items():
        if k in ("col", "hidden", "collapsed"):
            card[k] = v
    return conf


def move(conf, key, delta):
    """같은 단 안에서 위/아래로 — 순서 목록 안에서 가장 가까운 같은 단 카드와 자리 바꿈"""
    order = conf["order"]
    if key not in order:
        return False
    col = conf["cards"][key]["col"]
    idx = order.index(key)
    step = -1 if delta < 0 else 1
    j = idx + step
    while 0 <= j < len(order):
        other = order[j]
        if conf["cards"][other]["col"] == col:
            order[idx], order[j] = order[j], order[idx]
            return True
        j += step
    return False


def column_cards(conf, col):
    """그 단에 보이는 카드들을 순서대로"""
    return [k for k in conf["order"]
            if conf["cards"].get(k, {}).get("col") == col
            and not conf["cards"].get(k, {}).get("hidden")]


def reset_tab(data, tab):
    for lay in LAYOUTS:
        data["tabs"][tab][lay] = defaults(tab, lay)
    data["preview_scale"][tab] = PREVIEW_SCALE_DEFAULT
    return data
