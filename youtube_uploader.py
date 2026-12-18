# -*- coding: utf-8 -*-
"""유튜브 쇼츠 자동 업로드 (쇼츠 메이커 v2 · youtube_uploader.py)

만든 쇼츠(.mp4)를 유튜브에 올리는 부분만 모아 둔 파일입니다.

  · 구글 라이브러리(google-api-python-client, google-auth-oauthlib,
    google-auth-httplib2)는 이 기능을 쓸 때만 불러옵니다.
    → 설치가 안 되어 있어도 쇼츠 제작은 그대로 됩니다. (업로드만 '라이브러리 없음')
  · 인증키 파일: 프로그램 폴더의 '유튜브_인증키.json'  (또는 client_secrets.json)
  · 로그인 기록  : 프로그램 폴더의 '유튜브_토큰.json'   (또는 youtube_token.json)
    처음 한 번만 브라우저에서 로그인하면, 그 뒤로는 알아서 갱신합니다.

업로드 방식
  · videos().insert + 리서머블(resumable) 청크 업로드 (기본 4MB씩)
  · 진행률을 콜백으로 알려 줌 → 창의 진행 기록에 '유튜브 업로드 40%' 처럼 표시
  · 제목: 화면에 입력한 제목(없으면 파일 이름) + '#Shorts' (옵션)
  · 공개 상태: private(비공개) / unlisted(일부공개) / public(공개)
  · 끝나면 영상 ID 와 https://youtube.com/shorts/{video_id} 주소를 돌려줌
"""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

# ---------------------------------------------------------------- 기본값
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CHUNK = 4 * 1024 * 1024          # 한 번에 올리는 크기 (4MB)
TITLE_LIMIT = 100                # 유튜브 제목 100자 제한
DESC_LIMIT = 5000                # 설명 5000자 제한
TAG_TOTAL_LIMIT = 480            # 태그 합계 (유튜브는 500자)
TAG_LIMIT = 60                   # 태그 하나의 길이
SHORTS_TAG = "Shorts"

# .exe 로 묶었을 때는 실행 파일이 있는 폴더를 프로그램 폴더로 씁니다.
BASE = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent)
CLIENT_NAMES = ("유튜브_인증키.json", "client_secrets.json")
TOKEN_NAMES = ("유튜브_토큰.json", "youtube_token.json")

# 공개 상태 — 창의 콤보박스에 그대로 쓰는 이름
PRIVACY = {
    "private": "비공개 (private)",
    "unlisted": "일부공개 (unlisted)",
    "public": "공개 (public)",
}


class YouTubeError(Exception):
    """사람에게 그대로 보여 줄 수 있는 안내 문구를 담은 오류"""


def _base(base=None):
    return Path(base) if base else BASE


# ---------------------------------------------------------------- 파일 위치
def find_client(base=None):
    """인증키 파일 (유튜브_인증키.json / client_secrets.json)"""
    b = _base(base)
    for name in CLIENT_NAMES:
        p = b / name
        if p.is_file():
            return p
    for p in sorted(b.glob("*.json")):
        low = p.name.lower()
        if "토큰" in p.name or "token" in low:
            continue
        if "인증" in p.name or "client_secret" in low:
            return p
    return None


def install_client(src, base=None):
    """고른 인증키 JSON → 프로그램 폴더의 '유튜브_인증키.json' (v1.4.9)

    사용자가 '어느 폴더에 넣으라는데 못 찾겠다'고 해서, 파일만 고르면 되게 했습니다.
    돌려주는 값: (성공, 사람에게 보여 줄 안내, 저장한 경로 또는 None)
    """
    import shutil
    b = _base(base)
    src = Path(str(src or "")).expanduser()
    if not src.is_file():
        return False, f"파일을 찾지 못했습니다:\n{src}", None
    try:
        data = json.loads(src.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception as e:
        return False, ("JSON 파일이 아닙니다 — 구글 클라우드에서 받은 OAuth 인증키(JSON)를 "
                       f"골라 주세요.\n({e})"), None
    block = data.get("installed") or data.get("web") or data
    if not isinstance(block, dict) or not (block.get("client_id")
                                          and block.get("client_secret")):
        return False, ("인증키 내용이 아닙니다 — [사용자 인증 정보]에서 만든 'OAuth 클라이언트 ID"
                       " (데스크톱 앱)' 의 JSON 파일을 골라 주세요."), None
    dest = b / CLIENT_NAMES[0]
    try:
        b.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copyfile(str(src), str(dest))
    except Exception as e:
        return False, f"프로그램 폴더에 복사하지 못했습니다:\n{e}\n\n{dest}", None
    return True, (f"인증키를 넣었습니다.\n\n{dest}\n\n"
                  "이제 [유튜브 연결]을 눌러 한 번만 로그인하세요."), dest


def find_token(base=None):
    """로그인 기록 파일 (유튜브_토큰.json / youtube_token.json)"""
    b = _base(base)
    for name in TOKEN_NAMES:
        p = b / name
        if p.is_file():
            return p
    for p in sorted(b.glob("*.json")):
        low = p.name.lower()
        if "토큰" in p.name or "token" in low:
            return p
    return None


def token_path(base=None):
    """새 로그인 기록을 저장할 이름"""
    b = _base(base)
    old = find_token(b)
    return old if old else b / TOKEN_NAMES[0]


def save_token(creds, path):
    """로그인 기록 저장 — 임시 파일에 다 쓴 뒤 os.replace 로 바꿉니다 (v2.1.9)"""
    p = Path(path)
    text = creds.to_json() if hasattr(creds, "to_json") else json.dumps({})
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            try:
                f.flush()
                os.fsync(f.fileno())
            except Exception:
                pass
        if os.name != "nt":
            try:
                os.chmod(tmp, 0o600)
            except Exception:
                pass
        os.replace(tmp, p)
        if os.name != "nt":
            try:
                os.chmod(p, 0o600)
            except Exception:
                pass
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
    return p


def _timeout_request(timeout=20):
    """토큰 갱신 Request — 응답 없는 연결에서 무한정 기다리지 않게 timeout 을 겁니다 (v2.1.9)"""
    from google.auth.transport.requests import Request
    try:
        import requests
        sess = requests.Session()
        orig = sess.request

        def _request(method, url, **kw):
            if kw.get("timeout") is None:
                kw["timeout"] = timeout
            return orig(method, url, **kw)

        sess.request = _request
        return Request(session=sess)
    except Exception:
        return Request()


def _run_local_server(flow, should_stop=None, timeout_seconds=180, **kw):
    """flow.run_local_server 에 시간제한(기본 3분)과 취소를 붙입니다 (v2.1.9)

    · 브라우저 로그인을 끝내지 않으면 timeout_seconds 뒤 스스로 빠져나옵니다.
    · should_stop 이 True 가 되면(앱 닫기·중단) 기다리지 않고 바로 YouTubeError 로 멈춥니다.
      백그라운드 흐름 스레드는 자기 timeout 뒤 로컬 서버를 닫습니다.
    """
    if should_stop is not None:
        try:
            if should_stop():
                raise YouTubeError("유튜브 연결을 취소했습니다.")
        except YouTubeError:
            raise
        except Exception:
            pass
    box = {}

    def work():
        try:
            try:
                box["creds"] = flow.run_local_server(timeout_seconds=timeout_seconds, **kw)
            except TypeError:
                # 아주 예전 google-auth-oauthlib — timeout_seconds 인자를 모르면 빼고 부릅니다
                box["creds"] = flow.run_local_server(**kw)
        except Exception as e:
            box["err"] = e

    th = threading.Thread(target=work, daemon=True)
    th.start()
    limit = time.time() + float(timeout_seconds) + 5.0
    while th.is_alive():
        if should_stop is not None:
            try:
                if should_stop():
                    raise YouTubeError("유튜브 연결을 취소했습니다.")
            except YouTubeError:
                raise
            except Exception:
                pass
        if time.time() > limit:
            raise YouTubeError("브라우저 로그인을 기다리다 시간이 초과되었습니다 (3분). "
                               "다시 [유튜브 연결/확인]을 눌러 주세요.")
        th.join(0.2)
    if "err" in box:
        raise box["err"]
    return box.get("creds")


# ---------------------------------------------------------------- 라이브러리
def missing_libs():
    """설치가 안 된 구글 라이브러리 이름 목록"""
    import importlib.util
    need = (("googleapiclient.discovery", "google-api-python-client"),
            ("google_auth_oauthlib.flow", "google-auth-oauthlib"),
            ("google.auth.transport.requests", "google-auth"))
    out = []
    for mod, name in need:
        try:
            found = importlib.util.find_spec(mod) is not None
        except Exception:
            found = False
        if not found and name not in out:
            out.append(name)
    return out


def libs_available():
    return not missing_libs()


def is_installed():
    """유튜브 업로드에 쓰는 구글 라이브러리가 다 있는지 (bootstrap 이 확인)"""
    return not missing_libs()


# ---------------------------------------------------------------- 상태
def token_info(path):
    """토큰 파일을 실제로 열지 않고(빠르게) 쓸 수 있는지 살펴봄"""
    out = {"usable": False, "expiry": "", "has_refresh": False}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return out
    out["has_refresh"] = bool(data.get("refresh_token"))
    exp = str(data.get("expiry") or "")
    if exp:
        out["expiry"] = exp.replace("T", " ")[:16]
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
            out["usable"] = out["has_refresh"] or dt.timestamp() > time.time() + 60
            return out
        except Exception:
            pass
    out["usable"] = out["has_refresh"]
    return out


def state(base=None):
    """지금 유튜브 업로드가 가능한 상태인지 — 창의 배지에 그대로 쓰는 값

    state : 연결됨 / 로그인 필요 / 인증키 필요 / 라이브러리 없음
    label : 배지에 보여 줄 짧은 글 (예: ● 연결됨)
    detail: 사람이 읽는 설명 한두 줄
    """
    b = _base(base)
    client, token = find_client(b), find_token(b)
    st = {"ok": False, "state": "", "label": "", "detail": "",
          "client": str(client or ""), "token": str(token or ""), "missing": missing_libs()}
    if st["missing"]:
        st.update(state="라이브러리 없음", label="○ 라이브러리 없음",
                  detail="유튜브 라이브러리가 아직 없습니다. 창의 [구성요소 설치]나 실행.bat 으로 받을 수 있습니다.")
        return st
    if token:
        info = token_info(token)
        if info["usable"]:
            st.update(ok=True, state="연결됨", label="● 연결됨",
                      detail="로그인 기록 " + token.name
                             + (f" (만료 {info['expiry']}, 자동 갱신)" if info["expiry"] else " (자동 갱신)"))
            return st
        st.update(state="로그인 필요", label="○ 로그인 필요",
                  detail="로그인 기록이 만료되었습니다. [유튜브 연결/확인]을 눌러 다시 연결해 주세요.")
        return st
    if client:
        st.update(state="로그인 필요", label="○ 로그인 필요",
                  detail=f"인증키({client.name})는 있습니다. [유튜브 연결/확인]을 누르고 "
                         "브라우저에서 한 번만 로그인하면 됩니다.")
        return st
    st.update(state="인증키 필요", label="○ 인증키 필요",
              detail="구글 클라우드에서 OAuth '데스크톱 앱' 인증키를 받아 "
                     "'유튜브_인증키.json' 이름으로 프로그램 폴더에 넣어 주세요. "
                     "[인증키 발급 방법]을 누르면 순서가 나옵니다.")
    return st


def login_hint(base=None):
    """업로드 직전에 로그인이 안 되어 있을 때 보여 줄 안내"""
    st = state(base)
    if st["state"] == "라이브러리 없음":
        return ("유튜브 라이브러리가 없습니다.\n창의 [구성요소 설치] 또는 실행.bat 으로 설치한 뒤 다시 시도해 주세요.")
    if st["state"] == "인증키 필요":
        return ("유튜브 인증키가 없습니다.\n[인증키 발급 방법] 순서대로 구글 클라우드에서 "
                "'데스크톱 앱' 인증키를 받아 '유튜브_인증키.json' 이름으로 프로그램 폴더에 넣어 주세요.")
    return ("유튜브 로그인이 되어 있지 않습니다.\n창의 [유튜브 연결/확인]을 누르고 "
            "브라우저에서 구글 계정으로 로그인해 주세요.")


def connect(base=None, log=None, should_stop=None):
    """브라우저 로그인 1회 → 로그인 기록 저장. 끝나면 state() 를 돌려줌

    v2.1.9 — 브라우저 로그인 대기에 3분 제한(timeout_seconds)과 취소(should_stop)를 붙였습니다.
    """
    log = log or (lambda m: None)
    b = _base(base)
    if missing_libs():
        raise YouTubeError("유튜브 라이브러리가 없습니다. 먼저 [구성요소 설치]로 설치해 주세요.")
    client = find_client(b)
    if not client:
        raise YouTubeError("인증키 파일이 없습니다.\n'유튜브_인증키.json' 을 프로그램 폴더에 넣어 주세요.\n"
                           "[인증키 발급 방법] 버튼으로 받는 순서를 볼 수 있습니다.")
    log(f"유튜브 인증키: {client.name}")
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)
    log("브라우저가 열리면 구글 계정으로 로그인하고 [허용]을 눌러 주세요...")
    try:
        creds = _run_local_server(flow, should_stop=should_stop, timeout_seconds=180,
                                  port=0, open_browser=True,
                                  authorization_prompt_message="",
                                  success_message="연결이 끝났습니다. 이 창을 닫아도 됩니다.")
    except YouTubeError:
        raise
    except Exception as e:
        raise YouTubeError(f"브라우저 로그인을 마치지 못했습니다: {e}\n다시 [유튜브 연결/확인]을 눌러 주세요.")
    p = save_token(creds, token_path(b))
    log(f"유튜브 연결 완료 — 로그인 기록: {p.name}")
    return state(b)


def credentials(base=None, login=False, log=None):
    """저장된 로그인 기록으로 인증 객체를 만듭니다 (만료면 자동 갱신)"""
    log = log or (lambda m: None)
    b = _base(base)
    if missing_libs():
        raise YouTubeError("유튜브 라이브러리가 없습니다. [구성요소 설치]로 설치해 주세요.")
    from google.oauth2.credentials import Credentials
    token = find_token(b)
    creds = None
    if token:
        try:
            creds = Credentials.from_authorized_user_file(str(token), SCOPES)
        except Exception as e:
            log(f"  로그인 기록을 읽지 못했습니다 — 다시 연결이 필요합니다: {e}")
            creds = None
    if creds is not None and getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
        try:
            # v2.1.9 — 응답 없는 연결에서 무한 대기하지 않게 20초 timeout
            creds.refresh(_timeout_request(20))
            log("  유튜브 로그인을 자동으로 갱신했습니다")
        except Exception as e:
            log(f"  로그인 갱신에 실패했습니다 — 다시 연결해 주세요: {e}")
            creds = None
    if creds is None or not (getattr(creds, "valid", False) or getattr(creds, "refresh_token", None)):
        if not login:
            raise YouTubeError(login_hint(b))
        connect(b, log=log)
        return credentials(b, login=False, log=log)
    if token and getattr(creds, "valid", False):
        try:
            save_token(creds, token)      # 갱신된 토큰을 다시 저장
        except Exception:
            pass
    return creds


def build_service(creds, log=None):
    from googleapiclient.discovery import build
    try:
        return build("youtube", "v3", credentials=creds, cache_discovery=False)
    except TypeError:
        return build("youtube", "v3", credentials=creds)


# ---------------------------------------------------------------- 제목·태그·설명
def _clean_title(text):
    t = " ".join(str(text or "").replace("|", " ").split())
    return t.replace("<", "").replace(">", "")


def format_title(title="", fallback="", add_shorts=True, limit=TITLE_LIMIT):
    """제목 = 입력한 제목(없으면 파일 이름) + ' #Shorts' (옵션, 100자 안전 처리)"""
    t = _clean_title(title) or _clean_title(fallback) or "쇼츠"
    if add_shorts:
        if re.search(r"(?i)#shorts\b", t):
            pass                          # 이미 들어 있으면 그대로
        else:
            room = max(1, limit - len(" #" + SHORTS_TAG))
            t = (t[:room].rstrip() + " #" + SHORTS_TAG) if len(t) > room else t + " #" + SHORTS_TAG
    if len(t) > limit:
        t = t[:limit].rstrip()
    return t


def parse_tags(raw="", add_shorts=False, limit=TAG_TOTAL_LIMIT, tag_limit=TAG_LIMIT):
    """'쇼츠, 부산, 라디오' → ['Shorts', '쇼츠', '부산', '라디오'] (중복·빈 칸·길이 정리)"""
    text = ""
    if isinstance(raw, (list, tuple)):
        text = ",".join(str(x) for x in raw)
    else:
        text = str(raw or "")
    out, used = [], 0
    if add_shorts:
        used = len(SHORTS_TAG) + 1          # 맨 앞에 넣을 #Shorts 자리도 미리 빼 둠
    for piece in re.split(r"[,，、\n]+", text):
        t = " ".join(piece.strip().lstrip("#").split())
        if not t:
            continue
        if len(t) > tag_limit:
            t = t[:tag_limit].rstrip()
        if t.lower() in (x.lower() for x in out):
            continue
        if add_shorts and t.lower() == SHORTS_TAG.lower():
            continue                      # 아래에서 맨 앞에 넣음
        if used + len(t) + 1 > limit:
            continue
        out.append(t)
        used += len(t) + 1
    if add_shorts:
        out.insert(0, SHORTS_TAG)
    return out


def format_description(raw="", limit=DESC_LIMIT):
    """유튜브 설명 — 사용자가 적은 그대로 (앞뒤 빈 줄만 정리, 5000자 제한)"""
    d = str(raw or "").replace("\r\n", "\n").strip()
    if len(d) > limit:
        d = d[:limit]
    return d


def privacy_key(value):
    """'일부공개 (unlisted)' / 'unlisted' / '일부공개' → 'unlisted'"""
    v = str(value or "").strip()
    low = v.lower()
    if low in PRIVACY:
        return low
    for key, label in PRIVACY.items():
        if v == label:
            return key
    if "unlist" in low or "일부" in v:
        return "unlisted"
    if "public" in low or v == "공개":
        return "public"
    return "private"


def short_url(video_id):
    return f"https://youtube.com/shorts/{video_id}" if video_id else ""


# ---------------------------------------------------------------- 오류 문구
def _reason_text(exc):
    """구글 오류 응답에서 reason / message 를 꺼냄"""
    reason, message = "", ""
    try:
        content = getattr(exc, "content", b"") or b""
        if isinstance(content, bytes):
            content = content.decode("utf-8", "replace")
        data = json.loads(content) if content.strip().startswith("{") else {}
        err = data.get("error", {}) or {}
        message = str(err.get("message") or "")
        reason = ",".join(str(e.get("reason") or "") for e in (err.get("errors") or []))
    except Exception:
        pass
    return reason, message


def friendly_error(exc):
    """구글 오류를 사람이 읽을 수 있는 안내로 바꿈"""
    status = getattr(getattr(exc, "resp", None), "status", None)
    reason, message = _reason_text(exc)
    low = (reason + " " + message + " " + str(exc)).lower()
    if "quotaexceeded" in low or "dailylimitexceeded" in low:
        return ("오늘 쓸 수 있는 유튜브 업로드 할당량(API 호출 한도)을 모두 썼습니다. "
                "태평양 시간 자정(한국 낮)에 다시 채워지니 그 뒤에 시도해 주세요.")
    if "uploadlimitexceeded" in low:
        return ("이 계정이 오늘 올릴 수 있는 영상 수를 넘었습니다(보통 하루 10~15개). "
                "내일 다시 시도해 주세요.")
    if "youtubesignuprequired" in low:
        return ("이 구글 계정에는 유튜브 채널이 없습니다. youtube.com 에서 채널을 먼저 만든 뒤 "
                "다시 [유튜브 연결/확인]을 눌러 주세요.")
    if status == 401 or "invalid_grant" in low or "unauthorized" in low or "invalid credentials" in low:
        return "유튜브 로그인이 만료되었습니다. [유튜브 연결/확인]을 눌러 다시 연결해 주세요."
    if status == 403:
        return ("유튜브가 이 업로드를 막았습니다: " + (message or reason or str(exc)[:200])
                + "\n(미검수 상태의 앱은 '비공개' 업로드만 될 수 있습니다 — 설정을 비공개로 바꿔 보세요.)")
    if status == 400 and ("title" in low or "description" in low or "tag" in low):
        return "제목·설명·태그 형식이 유튜브 규칙에 맞지 않습니다: " + (message or str(exc)[:200])
    if "unverified" in low or "verification" in low:
        return ("구글 앱이 아직 검수되지 않았습니다. OAuth 동의 화면의 '테스트 사용자'에 본인 계정을 넣었는지 "
                "확인해 주세요. (자세한 내용은 사용법.txt [유튜브 자동 업로드])")
    if status == 404:
        return "유튜브 API 주소를 찾지 못했습니다. 인터넷 연결과 시스템 시간을 확인해 주세요."
    if "timed out" in low or "timeout" in low or "connection" in low or "network" in low:
        return "인터넷 연결이 불안정해 업로드를 마치지 못했습니다. 잠시 뒤 다시 시도해 주세요."
    detail = message
    if not detail:
        text = str(exc).strip()
        detail = text.splitlines()[-1][:250] if text else "알 수 없는 오류"
    return "유튜브 업로드 실패: " + detail


# ---------------------------------------------------------------- 업로드
def upload_video(path, title="", description="", tags="", privacy="private", category="22",
                 add_shorts=True, base=None, service=None, progress=None, log=None, thumbnail=None):
    """영상 한 개를 유튜브에 올립니다. 실패해도 예외를 던지지 않고 결과 dict 로 알려 줍니다.

    thumbnail — 있으면 올린 뒤 유튜브 썸네일로 지정합니다 (thumbnails().set).
                가로(16:9) 영상에서 만든 썸네일을 함께 올릴 때 씁니다.

    돌려주는 값
      {"ok": True/False, "video_id": "...", "url": "https://youtube.com/shorts/...",
       "title": "실제로 올라간 제목", "tags": [...], "privacy": "private",
       "thumbnail": True/False, "error": "실패했을 때 사람이 읽을 안내", "path": "올린 파일"}
    """
    log = log or (lambda m: None)
    prog = progress or (lambda pct, note="": None)
    src = Path(path)
    result = {"ok": False, "video_id": "", "url": "", "title": "", "tags": [], "privacy": "",
              "error": "", "path": str(src)}
    if not src.is_file():
        result["error"] = f"올릴 영상 파일이 없습니다: {src}"
        return result
    try:
        if service is None:
            service = build_service(credentials(base, log=log), log=log)
        from googleapiclient.http import MediaFileUpload
    except YouTubeError as e:
        result["error"] = str(e)
        return result
    except Exception as e:                          # 라이브러리 문제 등
        result["error"] = "유튜브 라이브러리를 불러오지 못했습니다: " + str(e)[:200]
        return result

    final_title = format_title(title, src.stem, add_shorts)
    desc = format_description(description)
    tag_list = parse_tags(tags, add_shorts=add_shorts)
    pkey = privacy_key(privacy)
    body = {
        "snippet": {
            "title": final_title,
            "description": desc,
            "tags": tag_list,
            "categoryId": str(category or "22"),
        },
        "status": {"privacyStatus": pkey, "selfDeclaredMadeForKids": False},
    }
    result.update(title=final_title, tags=tag_list, privacy=pkey)
    log(f"  유튜브 업로드 준비: '{final_title}' ({PRIVACY.get(pkey, pkey)})")
    if desc:
        log("  설명: " + desc.replace("\n", " / ")[:80] + ("…" if len(desc) > 80 else ""))
    if tag_list:
        log("  태그: " + ", ".join(tag_list))
    try:
        media = MediaFileUpload(str(src), chunksize=CHUNK, resumable=True, mimetype="video/*")
        request = service.videos().insert(part="snippet,status", body=body, media_body=media)
        response, last = None, -10
        while response is None:
            status, response = request.next_chunk()
            if status is not None:
                pct = int(status.progress() * 100)
                if pct >= last + 5 or pct >= 100:
                    last = pct
                    prog(pct, f"  유튜브 업로드 {pct}%")
    except Exception as e:
        result["error"] = friendly_error(e)
        return result

    vid = ""
    if isinstance(response, dict):
        vid = str(response.get("id") or "")
    result.update(ok=bool(vid), video_id=vid, url=short_url(vid))
    if not vid:
        result["error"] = "유튜브가 영상 ID를 돌려주지 않았습니다. 유튜브 스튜디오에서 확인해 주세요."
    if vid and thumbnail:
        thumb = Path(thumbnail)
        if not thumb.is_file():
            result["thumbnail_error"] = f"썸네일 파일이 없습니다: {thumb}"
            log(f"  ※ 썸네일 파일을 찾지 못했습니다: {thumb}")
        else:
            try:
                import mimetypes
                from googleapiclient.http import MediaFileUpload as _MFU
                mime = mimetypes.guess_type(thumb.name)[0] or "image/png"
                service.thumbnails().set(videoId=vid, media_body=_MFU(str(thumb), mimetype=mime)).execute()
                result["thumbnail"] = True
                log(f"  ✔ 유튜브 썸네일 지정: {thumb.name}")
            except Exception as e:
                result["thumbnail"] = False
                result["thumbnail_error"] = friendly_error(e)
                log(f"  ※ 유튜브 썸네일을 지정하지 못했습니다: {result['thumbnail_error']}")
    return result
