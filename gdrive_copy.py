# -*- coding: utf-8 -*-
"""구글 드라이브 자동 복사 — 제작이 끝난 MP4 를 내 드라이브 폴더로 (v2.0.0)

사용자 요청
    "제작 완료 후 구글 드라이브로 자동 복사도 넣어 줘"

무엇을 하나
  · 16:9 제작([제작 시작])과 AUTO(폴더 감시) 모두, MP4 가 만들어지면
    지정한 구글 드라이브 폴더로 **그대로 복사(업로드)** 합니다.
  · 폴더는 **이름**(없으면 만들어 줌) 또는 **폴더 ID/URL**(드라이브에서 복사한 주소)로 정합니다.
  · 같은 이름의 파일이 이미 있으면 새로 쌓지 않고 **덮어씁니다**(용량·중복 방지).

인증 — 유튜브와 같은 OAuth 클라이언트를 쓰되 토큰은 따로
  · 인증키 : 유튜브와 같은 `유튜브_인증키.json` (구글 클라우드 '데스크톱 앱' OAuth 클라이언트)
  · 로그인 기록: **`gdrive_token.json`** — 유튜브 토큰(`유튜브_토큰.json`)과 절대 섞이지 않습니다.
  · 범위(scope)는 `drive.file` **하나만** 요청합니다.
    유튜브(`youtube.upload`)와 드라이브(`drive.file`)를 한 화면에서 같이 요청하면
    구글 쪽에서 400(invalid_scope)로 거절합니다. 그래서
      - 처음부터 `drive.file` 만 요청하고,
      - `include_granted_scopes` 는 **보내지 않습니다**(이전에 허용한 범위를 함께 요청하는 값).
        하나라도 보내면 유튜브 범위가 딸려 들어가 위 오류가 납니다.
  · `drive.file` 은 이 앱이 만들었거나 열어 준 파일만 보이는 좁은 범위입니다.
    그래서 폴더는 **이름으로 만들어 쓰는 쪽**이 확실하고, 남이 만든 폴더 ID 를 넣으면
    그 폴더가 앱에 공유돼 있지 않을 때 안내와 함께 멈춥니다.

개인 정보
  · 인증키·토큰은 프로그램 폴더에만 두고 GitHub·설치 파일·zip 에는 넣지 않습니다
    (`build_check.py` 가 막습니다).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

# 드라이브 파일 만들기·보기만 (유튜브 범위와 섞지 않습니다)
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
TOKEN_NAME = "gdrive_token.json"
TOKEN_NAMES = ("gdrive_token.json", "구글드라이브_토큰.json")
FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_FOLDER = "Shortmaker 완성"
CHUNK = 8 * 1024 * 1024            # 8MB 씩 끊어 올림(Resumable Upload)
FOLDER_URL = re.compile(r"(?:folders/|id=)([A-Za-z0-9_-]{10,})")
RAW_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".m4v", ".webm")


class DriveError(RuntimeError):
    """드라이브 복사가 안 됐을 때 — 화면에 그대로 보여 줄 한국어 안내"""


def _base(base=None):
    if base is not None:
        return Path(base)
    try:
        import shorts_maker as sm
        return Path(sm.BASE)
    except Exception:
        return Path(__file__).resolve().parent


def token_path(base=None):
    """로그인 기록 자리 — 유튜브 토큰과 따로 둡니다"""
    b = _base(base)
    for name in TOKEN_NAMES:
        p = b / name
        if p.is_file():
            return p
    return b / TOKEN_NAME


def find_client(base=None):
    """OAuth 인증키 — 유튜브와 같은 파일을 씁니다 (없으면 None)"""
    try:
        import youtube_uploader as yu
        return yu.find_client(_base(base))
    except Exception:
        pass
    b = _base(base)
    for name in ("유튜브_인증키.json", "client_secrets.json"):
        p = b / name
        if p.is_file():
            return p
    return None


def save_token(creds, path):
    """로그인 기록 저장 — 임시 파일에 다 쓴 뒤 os.replace 로 바꿉니다 (v2.1.9)"""
    text = creds.to_json() if hasattr(creds, "to_json") else json.dumps({})
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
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
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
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
    """flow.run_local_server 에 시간제한(3분)과 취소를 붙입니다 (v2.1.9)"""
    if should_stop is not None:
        try:
            if should_stop():
                raise DriveError("드라이브 연결을 취소했습니다.")
        except DriveError:
            raise
        except Exception:
            pass
    box = {}

    def work():
        try:
            try:
                box["creds"] = flow.run_local_server(timeout_seconds=timeout_seconds, **kw)
            except TypeError:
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
                    raise DriveError("드라이브 연결을 취소했습니다.")
            except DriveError:
                raise
            except Exception:
                pass
        if time.time() > limit:
            raise DriveError("브라우저 로그인을 기다리다 시간이 초과되었습니다 (3분). "
                             "다시 [구글 드라이브 연결]을 눌러 주세요.")
        th.join(0.2)
    if "err" in box:
        raise box["err"]
    return box.get("creds")


def missing_libs():
    """없는 라이브러리 목록 — 비어 있으면 준비된 것"""
    out = []
    for mod, label in (("googleapiclient", "google-api-python-client"),
                       ("google_auth_oauthlib", "google-auth-oauthlib"),
                       ("google.oauth2.credentials", "google-auth")):
        try:
            __import__(mod)
        except Exception:
            out.append(label)
    return out


def libs_available():
    return not missing_libs()


def token_info(path):
    """로그인 기록 파일 요약 — {'exists','has_refresh','scope'}"""
    out = {"exists": False, "has_refresh": False, "scope": ""}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return out
    out["exists"] = True
    out["has_refresh"] = bool(data.get("refresh_token"))
    out["scope"] = str(data.get("scopes") or data.get("scope") or "")
    return out


def state(base=None):
    """지금 드라이브를 쓸 수 있는지 → dict (화면 안내용)

    state : 연결됨 / 로그인 필요 / 인증키 필요 / 라이브러리 없음
    """
    b = _base(base)
    client, token = find_client(b), token_path(b)
    out = {"state": "", "label": "", "detail": "", "client": str(client or ""),
           "token": str(token or ""), "missing": missing_libs()}
    if out["missing"]:
        out.update(state="라이브러리 없음", label="○ 라이브러리 없음",
                   detail="구글 라이브러리가 없습니다 — [구성요소 설치]로 설치해 주세요.")
        return out
    if token.is_file():
        info = token_info(token)
        out.update(state="연결됨", label="● 드라이브 연결됨",
                   detail="로그인 기록 " + token.name
                          + (" · 자동 갱신 가능" if info["has_refresh"] else " · 다시 연결 권장"))
        return out
    if client:
        out.update(state="로그인 필요", label="○ 드라이브 로그인 필요",
                   detail=f"인증키({client.name})는 있습니다 — [구글 드라이브 연결]을 눌러 한 번만 로그인하세요.")
        return out
    out.update(state="인증키 필요", label="○ 인증키 필요",
               detail="유튜브와 같은 OAuth 인증키('유튜브_인증키.json')가 필요합니다 — "
                      "유튜브 연결 탭의 [📁 인증키 찾기]로 넣어 주세요.")
    return out


def flow_for(client):
    """인증키 → 브라우저 로그인 흐름 (drive.file 한 가지 범위만)"""
    from google_auth_oauthlib.flow import InstalledAppFlow
    return InstalledAppFlow.from_client_secrets_file(str(client), SCOPES)


def auth_url(flow=None, client=None, **kwargs):
    """로그인 주소 만들기 — include_granted_scopes 를 **넣지 않습니다** (검사·안내용)

    google_auth_oauthlib 는 이 값을 주지 않으면 요청에 넣지 않습니다.
    (요청에 들어가면 유튜브 범위까지 함께 요청돼 400 invalid_scope 가 납니다)
    """
    f = flow or flow_for(client)
    kwargs.pop("include_granted_scopes", None)
    url, _state = f.authorization_url(**kwargs)
    return url


def connect(base=None, log=None, flow=None, should_stop=None):
    """브라우저 로그인 1회 → `gdrive_token.json` 저장 (유튜브 토큰은 건드리지 않음)

    v2.1.9 — 브라우저 로그인 대기에 3분 제한(timeout_seconds)과 취소(should_stop)를 붙였습니다.
    """
    log = log or (lambda m: None)
    b = _base(base)
    if missing_libs():
        raise DriveError("구글 라이브러리가 없습니다 — [구성요소 설치]로 설치해 주세요.")
    client = find_client(b)
    if not client:
        raise DriveError("OAuth 인증키가 없습니다.\n유튜브 연결 탭의 [📁 인증키 찾기]로 "
                         "'유튜브_인증키.json' 을 넣어 주세요.")
    log(f"드라이브 인증키: {client.name} (범위: drive.file)")
    f = flow or flow_for(client)
    log("브라우저가 열리면 구글 계정으로 로그인하고 [허용]을 눌러 주세요...")
    try:
        # include_granted_scopes 는 넘기지 않습니다 (유튜브 범위와 섞이면 400)
        creds = _run_local_server(f, should_stop=should_stop, timeout_seconds=180,
                                  port=0, open_browser=True,
                                  authorization_prompt_message="",
                                  success_message="드라이브 연결이 끝났습니다. 이 창을 닫아도 됩니다.")
    except DriveError:
        raise
    except Exception as e:
        raise DriveError(f"브라우저 로그인을 마치지 못했습니다: {e}\n다시 [구글 드라이브 연결]을 눌러 주세요.")
    p = save_token(creds, token_path(b))
    log(f"드라이브 연결 완료 — 로그인 기록: {p.name} (유튜브 토큰과 따로 저장)")
    return state(b)


def credentials(base=None, login=False, log=None):
    """저장된 로그인 기록으로 인증 객체 (없거나 만료면 안내/재로그인)"""
    log = log or (lambda m: None)
    b = _base(base)
    if missing_libs():
        raise DriveError("구글 라이브러리가 없습니다 — [구성요소 설치]로 설치해 주세요.")
    from google.oauth2.credentials import Credentials
    token = token_path(b)
    creds = None
    if token.is_file():
        try:
            creds = Credentials.from_authorized_user_file(str(token), SCOPES)
        except Exception as e:
            log(f"  드라이브 로그인 기록을 읽지 못했습니다 — 다시 연결이 필요합니다: {e}")
            creds = None
    if creds is not None and getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
        try:
            # v2.1.9 — 응답 없는 연결에서 무한 대기하지 않게 20초 timeout
            creds.refresh(_timeout_request(20))
            log("  드라이브 로그인을 자동으로 갱신했습니다")
        except Exception as e:
            log(f"  드라이브 로그인 갱신 실패 — 다시 연결해 주세요: {e}")
            creds = None
    if creds is None or not (getattr(creds, "valid", False) or getattr(creds, "refresh_token", None)):
        if not login:
            raise DriveError("드라이브 로그인이 되어 있지 않습니다.\n[구글 드라이브 연결]을 눌러 "
                             "브라우저에서 한 번만 로그인해 주세요.")
        connect(b, log=log)
        return credentials(b, login=False, log=log)
    if getattr(creds, "valid", False):
        try:
            save_token(creds, token)
        except Exception:
            pass
    return creds


def build_service(creds, log=None):
    from googleapiclient.discovery import build
    try:
        return build("drive", "v3", credentials=creds, cache_discovery=False)
    except TypeError:
        return build("drive", "v3", credentials=creds)


# ---------------------------------------------------------------- 폴더
def folder_id_from(text):
    """'https://drive.google.com/drive/folders/ABC123…' · 'ABC123…' → 폴더 ID (아니면 '')"""
    s = str(text or "").strip()
    if not s:
        return ""
    m = FOLDER_URL.search(s)
    if m:
        return m.group(1)
    if RAW_ID.match(s):
        return s
    return ""


def folder_label(folder=None):
    """화면에 보여 줄 폴더 이름 — ID 면 '폴더 ID …끝4자'"""
    s = str(folder or "").strip() or DEFAULT_FOLDER
    fid = folder_id_from(s)
    if fid:
        return f"폴더 ID …{fid[-4:]}"
    return s


def _http_status(exc):
    try:
        return int(getattr(exc, "resp", None).status)
    except Exception:
        return 0


def resolve_folder(service, folder=None, create=True, log=None):
    """폴더 ID/URL 또는 이름 → (폴더 ID, 폴더 이름)

    · 이름이면 내 드라이브에서 그 이름 폴더를 찾고, 없으면 만듭니다.
    · 폴더 ID/URL 이면 그대로 쓰되, 앱에 공유되지 않아 볼 수 없으면 안내합니다.
    """
    log = log or (lambda m: None)
    text = str(folder or "").strip() or DEFAULT_FOLDER
    fid = folder_id_from(text)
    if fid:
        try:
            got = service.files().get(fileId=fid, fields="id,name,mimeType").execute()
            return (got.get("id") or fid), (got.get("name") or text)
        except Exception as e:
            status = _http_status(e)
            hint = ("폴더 ID 로는 이 폴더를 볼 수 없습니다 — drive.file 범위는 이 앱이 만들었거나 "
                    "공유받은 폴더만 보입니다.\n폴더를 이 앱에 공유하거나, 폴더 이름"
                    "(예: Shortmaker 완성)을 적어 주세요 — 그 이름으로 만들어 복사합니다.")
            if status in (404, 403, 0):
                raise DriveError(hint)
            raise DriveError(f"드라이브 폴더를 확인하지 못했습니다: {e}")
    q = (f"name = '{text}' and mimeType = '{FOLDER_MIME}' and trashed = false "
         "and 'root' in parents")
    try:
        res = service.files().list(q=q, fields="files(id,name)", pageSize=1).execute() or {}
        rows = res.get("files") or []
    except Exception:
        rows = []
    if rows:
        return rows[0]["id"], rows[0].get("name") or text
    if not create:
        raise DriveError(f"드라이브에 '{text}' 폴더가 없습니다.")
    log(f"  드라이브에 '{text}' 폴더를 만듭니다")
    try:
        made = service.files().create(body={"name": text, "mimeType": FOLDER_MIME},
                                      fields="id,name").execute()
    except Exception as e:
        raise DriveError(f"드라이브 폴더를 만들지 못했습니다: {e}")
    return made.get("id"), made.get("name") or text


def find_file(service, folder_id, name):
    """같은 이름 파일이 이미 있으면 {'id','name'} — 없으면 None (덮어쓰기용)"""
    q = f"name = '{str(name).replace(chr(39), '')}' and '{folder_id}' in parents and trashed = false"
    try:
        res = service.files().list(q=q, fields="files(id,name)", pageSize=1).execute() or {}
    except Exception:
        return None
    rows = res.get("files") or []
    return rows[0] if rows else None


# ---------------------------------------------------------------- 올리기
def upload_file(path, folder=None, service=None, base=None, log=None, progress=None,
                chunk=CHUNK, mimetype="video/mp4"):
    """MP4 하나 → 드라이브 폴더 (Resumable Upload · 같은 이름이면 덮어쓰기)

    돌려주는 값: {'ok':True,'id','name','link','folder','덮어씀'}
    """
    log = log or (lambda m: None)
    p = Path(path)
    if not p.is_file():
        raise DriveError(f"파일을 찾지 못했습니다: {p}")
    if service is None:
        service = build_service(credentials(base=base, log=log), log=log)
    fid, fname = resolve_folder(service, folder, log=log)
    name = p.name
    old = find_file(service, fid, name)
    body = {"name": name}
    if not old:
        body["parents"] = [fid]
    media = None
    try:
        from googleapiclient.http import MediaFileUpload
        media = MediaFileUpload(str(p), mimetype=mimetype, resumable=True,
                                chunksize=max(256 * 1024, int(chunk)))
    except Exception as e:
        raise DriveError(f"구글 업로드 도구를 준비하지 못했습니다: {e}")
    try:
        if old:
            req = service.files().update(fileId=old["id"], media_body=media,
                                         fields="id,name,webViewLink,size")
        else:
            req = service.files().create(body=body, media_body=media,
                                         fields="id,name,webViewLink,size")
    except Exception as e:
        raise DriveError(f"업로드를 시작하지 못했습니다: {e}")
    total = max(1, p.stat().st_size)
    res = None
    tries = 0
    while res is None:
        tries += 1
        try:
            status, res = req.next_chunk()
        except Exception as e:
            if tries >= 3:
                raise DriveError(f"드라이브 업로드가 중간에 끊겼습니다: {e}")
            time.sleep(min(3.0, 0.5 * tries))
            continue
        if status and progress:
            try:
                progress(f"드라이브로 복사 중… {p.name} {int(status.progress() * 100)}% "
                         f"({total / 1048576:.1f}MB)")
            except Exception:
                pass
    res = res or {}
    return {"ok": True, "id": res.get("id", ""), "name": res.get("name") or name,
            "link": res.get("webViewLink", ""), "folder": fname,
            "덮어씀": bool(old)}


def copy_files(paths, folder=None, base=None, log=None, progress=None, should_stop=None,
               service=None):
    """여러 파일을 차례로 복사 — 한 파일이 실패해도 나머지는 계속

    돌려주는 값: [{'ok','path','name','link','folder','error'}]
    """
    log = log or (lambda m: None)
    out = []
    svc = service
    for path in paths or []:
        if should_stop and should_stop():
            break
        p = Path(path) if not isinstance(path, Path) else path
        if p.suffix.lower() not in VIDEO_EXT and not p.is_file():
            continue
        try:
            if svc is None:
                svc = build_service(credentials(base=base, log=log), log=log)
            res = upload_file(p, folder=folder, service=svc, base=base, log=log,
                              progress=progress)
            res["path"] = str(p)
            out.append(res)
            log(f"  ✔ 드라이브 복사: {p.name} → {res.get('folder') or folder or DEFAULT_FOLDER}")
        except Exception as e:
            out.append({"ok": False, "path": str(p), "error": str(e)})
            log(f"  ✖ 드라이브 복사 실패({p.name}): {e}")
    return out


def auto_copy(made, S=None, base=None, log=None, progress=None, should_stop=None,
              service=None):
    """제작 결과(made) → 켜져 있을 때만 드라이브로 복사 (v2.0.0)

    `S` 는 화면의 설정 dict — `드라이브자동복사` 가 참일 때만 움직입니다.
    돌려주는 값: [{'ok',...}] (꺼져 있으면 빈 목록)
    """
    S = S or {}
    if not S.get("드라이브자동복사"):
        return []
    paths = []
    for item in made or []:
        p = item.get("path") if isinstance(item, dict) else item
        if p:
            paths.append(p)
    if not paths:
        return []
    return copy_files(paths, folder=S.get("드라이브폴더") or DEFAULT_FOLDER, base=base,
                      log=log, progress=progress, should_stop=should_stop, service=service)


def summary_line(results):
    """결과 한 줄 — 진행 기록·상태 줄용"""
    rows = list(results or [])
    if not rows:
        return ""
    ok = sum(1 for r in rows if r.get("ok"))
    bad = len(rows) - ok
    where = next((r.get("folder") for r in rows if r.get("ok")), "") or DEFAULT_FOLDER
    return (f"구글 드라이브 복사: 성공 {ok} · 실패 {bad} → {where}" if bad
            else f"구글 드라이브 복사: {ok}개 파일 → {where}")


def report_lines():
    """화면 안내용 한 줄 (연결 상태)"""
    return state().get("detail") or ""
