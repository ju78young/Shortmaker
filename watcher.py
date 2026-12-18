# -*- coding: utf-8 -*-
"""폴더 감시 — 새 녹화 파일이 다 쓰인 뒤 자동으로 시작합니다 (v1.4.0)

  · 폴더에 새 영상(.mp4·.mkv·.mov·.ts·.avi …)이 생기면,
  · 녹화 중일 수 있으므로 **파일 크기가 wait 초 동안 그대로**이고 파일을 열 수 있게
    (읽기 잠금이 풀리게) 될 때까지 기다린 뒤,
  · 아직 처리하지 않은 파일이면 callback(path) 을 부릅니다.
  · 처리한 파일은 (경로·크기·수정시각)으로 기록해 두어 다시 실행되지 않습니다.

표준 라이브러리만 씁니다.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".ts", ".avi", ".m4v", ".webm", ".mts", ".mpg", ".mpeg"}

DEFAULT_WAIT = 3.0          # 크기가 이 시간(초) 동안 그대로여야 '다 쓰인 것'으로 봄
DEFAULT_POLL = 2.0          # 폴더를 다시 보는 간격(초)
MAX_SEEN = 500              # 기억해 둘 파일 수


def file_signature(path):
    """(크기, 수정시각ns) — 읽을 수 없으면 None"""
    try:
        st = Path(path).stat()
        return (int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        return None


def can_open(path):
    """읽기 잠금이 풀렸는지 — 1바이트라도 열어 읽을 수 있으면 True"""
    try:
        with open(path, "rb") as f:
            f.read(1)
        return True
    except OSError:
        return False


def is_stable(path, wait=DEFAULT_WAIT, interval=0.25, stop=None, tries=20):
    """파일이 다 쓰였는지 — 크기·수정시각이 wait 초 동안 그대로 + 열 수 있음.

    녹화 중이면 크기가 계속 커지므로 False. stop() 이 True 가 되면 바로 False.
    """
    path = Path(path)
    sig = file_signature(path)
    if sig is None or sig[0] <= 0:
        return False
    deadline = time.time() + max(0.1, float(wait))
    while time.time() < deadline:
        if stop and stop():
            return False
        time.sleep(min(interval, max(0.02, deadline - time.time())))
        now = file_signature(path)
        if now is None or now != sig:
            return False
    if stop and stop():
        return False
    for _ in range(max(1, int(tries))):
        if can_open(path):
            return True
        if stop and stop():
            return False
        time.sleep(0.25)
    return False


def seen_key(path):
    sig = file_signature(path)
    if sig is None:
        return None
    try:
        p = Path(path).resolve()
    except OSError:
        p = Path(path)
    return f"{p}|{sig[0]}|{sig[1]}"


def load_seen(folder=None):
    """처리한 파일 기록 — {열쇠: 처리시각} (없거나 깨졌으면 빈 dict)"""
    p = _seen_path(folder)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): float(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def save_seen(seen, folder=None):
    """기록을 남기기 — 오래된 것부터 MAX_SEEN 개만"""
    p = _seen_path(folder)
    try:
        items = sorted((seen or {}).items(), key=lambda kv: kv[1], reverse=True)[:MAX_SEEN]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict(items), ensure_ascii=False, indent=0), encoding="utf-8")
        return True
    except Exception:
        return False


def _seen_path(folder=None):
    base = Path(folder) if folder else Path(__file__).resolve().parent
    if base.suffix:                      # 파일 경로가 들어오면 그 옆에
        base = base.parent
    return base / "감시기록.json"


def mark_seen(seen, path, when=None):
    key = seen_key(path)
    if key:
        seen[key] = float(when if when is not None else time.time())
    return key


def is_seen(seen, path):
    key = seen_key(path)
    return bool(key and key in (seen or {}))


def scan(folder, seen=None, exts=None, min_bytes=1, on_error=None):
    """폴더의 새 영상 목록 — 처리한 것·임시 파일·너무 작은 파일은 뺍니다 (이름 순)

    v1.5.1 — 폴더를 읽지 못했을 때(맥에서 문서 폴더 접근이 막힌 경우 등) 조용히 빈 목록만
    돌려주던 것을 on_error(예외) 로 알립니다 — '감감무소식'의 원인이었습니다.
    """
    folder = Path(folder)
    exts = exts or VIDEO_EXT
    out = []
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError as e:
        if on_error:
            on_error(e)
        return out
    for p in entries:
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        if p.name.startswith(".") or p.name.startswith("~"):
            continue
        sig = file_signature(p)
        if sig is None or sig[0] < min_bytes:
            continue
        if seen and is_seen(seen, p):
            continue
        out.append(p)
    return out


def plan_action(mode, has_articles=False, has_jobs=False, face_only=False, combo=False):
    """새 파일이 왔을 때 무엇을 할지 — 'land_articles' / 'land_face' / 'land_default' / 'shorts'

    · 16:9 탭 + 기사 있음            → 기사로 구간 찾기 → 제작 (land_articles)
    · 16:9 탭 + 기사 없음 + 얼굴·화면만 → 얼굴·화면으로 구간 찾기 → 제작 (land_face, v2.0.0)
    · 16:9 탭 + 기사 없음 + 복합 판단   → 얼굴·화면으로 구간 찾기 → 제작 (land_face, v2.0.4)
    · 16:9 탭 + 기사 없음            → 지금 구간 그대로 제작 (land_default)
    · 그 밖(쇼츠·썸네일)            → 쇼츠 제작 (shorts)
    """
    if mode == "land":
        if has_articles:
            return "land_articles"
        return "land_face" if (face_only or combo) else "land_default"
    return "shorts"


class FolderWatcher(threading.Thread):
    """폴더를 지켜보다 새 영상이 '다 쓰이면' on_file(path) 을 부르는 스레드

    v1.5.6 — OBS 가 **녹화 중**인 파일(크기가 커지는 중)을 알아보고 on_growing(path) 을
             한 번 부릅니다. 앱은 그 신호로 실시간 받아쓰기를 시작해, 녹화가 끝나는
             순간 바로 기사 분석 → 구간 자르기로 넘어갑니다.
    """

    def __init__(self, folder, on_file, log=None, stop=None, wait=DEFAULT_WAIT,
                 poll=DEFAULT_POLL, seen=None, tick=None, on_state=None,
                 on_growing=None, defer_seen=False):
        super().__init__(daemon=True)
        self.folder = Path(folder)
        self.on_file = on_file
        self.log = log or (lambda _m: None)
        self.stop = stop or (lambda: False)
        self.wait = float(wait)
        self.poll = float(poll)
        self.seen = seen if seen is not None else load_seen(self.folder)
        self.tick = tick                    # 새 파일을 살펴본 뒤 (몇 개, 시각) — 화면 갱신용
        self.on_state = on_state            # {'stage','file','detail'} — 화면 상태 표시용
        self.on_growing = on_growing        # 크기가 커지는 파일(녹화 중) — 한 번만 부름
        # v2.1.9 — defer_seen=True: 감시기는 처리 표시를 남기지 않고, 작업이 실제로
        #   시작된 뒤 화면 쪽이 mark_handled(path) 로 남깁니다(건너뜀·실패 시 다시 잡게).
        self.defer_seen = bool(defer_seen)
        self._seen_lock = threading.RLock()
        self._warned = set()
        self._growing = set()               # 이미 알린 '녹화 중' 파일
        self._error_at = 0.0

    def mark_handled(self, path, save=True):
        """처리 표시를 남깁니다 — 작업이 실제로 시작된 뒤에만 부릅니다 (v2.1.9)"""
        with self._seen_lock:
            mark_seen(self.seen, path)
            if save:
                save_seen(self.seen, self.folder)
        return True

    def _state(self, stage, file="", detail=""):
        if self.on_state:
            try:
                self.on_state({"stage": stage, "file": file, "detail": detail})
            except Exception:
                pass

    def _folder_error(self, e):
        """폴더를 못 읽음 — 30초에 한 번만 알립니다 (맥 권한·경로 문제)"""
        now = time.time()
        if now - self._error_at < 30:
            return
        self._error_at = now
        self.log(f"  ※ 감시 폴더를 읽지 못했습니다: {self.folder} ({e}) — "
                 "폴더가 있는지·접근 권한이 있는지 확인해 주세요")
        self._state("오류", "", f"폴더를 읽지 못함 ({e})")

    def run(self):
        self.log(f"폴더 감시 시작: {self.folder} (새 영상이 다 쓰이면 자동으로 시작합니다)")
        if not self.folder.is_dir():
            self.log(f"  ※ 감시 폴더가 아직 없습니다: {self.folder} — 폴더가 생기면 이어서 봅니다")
        while not self.stop():
            with self._seen_lock:
                found = scan(self.folder, self.seen, on_error=self._folder_error)
            for path in found:
                if self.stop():
                    break
                self._state("감지", path.name, "복사가 끝났는지 확인 중")
                if not is_stable(path, wait=self.wait, stop=self.stop):
                    if self.stop():              # v2.1.9 — 멈춤 신호로 끝난 것이면 더 알리지 않고 나감
                        break
                    sig = file_signature(path) or (0, 0)
                    if self.on_growing and path not in self._growing and sig[0] > 0:
                        self._growing.add(path)
                        self.log(f"  ● {path.name} — 녹화 중입니다 (파일이 커지는 중) "
                                 "· 실시간 받아쓰기를 시작합니다")
                        self._state("녹화 중", path.name, "녹화 중 — 실시간 받아쓰기")
                        try:
                            self.on_growing(path)
                        except Exception as e:
                            self.log(f"  ※ 실시간 받아쓰기를 시작하지 못했습니다: {e}")
                        continue
                    if path not in self._warned:
                        self._warned.add(path)
                        self.log(f"  … {path.name} 은 아직 쓰는 중입니다 — 끝나면 다시 봅니다")
                    continue
                self._growing.discard(path)
                self._warned.discard(path)
                self.log(f"  ▶ 새 영상: {path.name} — 작업을 시작합니다")
                self._state("처리 중", path.name, "작업을 시작합니다")
                try:
                    accepted = self.on_file(path)
                except Exception as e:
                    self.log(f"  ※ 자동 시작 실패: {e} — 다음 차례에 다시 해 봅니다")
                    self._state("오류", path.name, f"자동 시작 실패 ({e})")
                    continue                    # 처리 표시를 남기지 않고 다시 시도
                if accepted is False:
                    self.log(f"  … {path.name} — 아직 시작하지 못해 처리 표시를 남기지 않습니다")
                    continue
                if not self.defer_seen:
                    with self._seen_lock:
                        mark_seen(self.seen, path)
                        save_seen(self.seen, self.folder)
            if self.tick:
                try:
                    self.tick(len(found), time.strftime("%H:%M:%S"))
                except Exception:
                    pass
            # v2.1.9 — 멈춤 신호에 빨리 반응하도록 조금씩(최대 0.25초) 나눠 잡니다
            step = min(0.25, max(0.05, self.poll / 4.0))
            for _ in range(max(1, int(round(self.poll / step)))):
                if self.stop():
                    return
                time.sleep(step)
