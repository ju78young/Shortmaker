# -*- coding: utf-8 -*-
"""쇼츠 메이커 v2 — 정품 인증(라이선스) 관리 모듈

이 파일 하나로 네 가지 인증 방식을 지원합니다. (license_config.json 의 provider)

  1) "gumroad"        구매한 Gumroad 라이선스 키를 Gumroad 서버에 물어 확인
                      POST https://api.gumroad.com/v2/licenses/verify
  2) "lemon_squeezy"  Lemon Squeezy 라이선스 키를 서버에 물어 확인
                      POST https://api.lemonsqueezy.com/v1/licenses/validate
                      (lemon_squeezy_activate = true 이면 /activate 로 PC 대수까지 제한)
  3) "offline"        서버 없이 HMAC-SHA256 서명 키를 이 PC에서 직접 검증
                      판매자가 '키_발급기.py' 로 만든 JM-XXXX-XXXX-XXXX-XXXX 형식 키
  4) "test"           판매 전 화면 확인용 — license_config.json 의 test_keys 만 통과

인증에 성공하면 %APPDATA%\\ShortsMaker\\license.json 에 암호화(이 PC 전용) 토큰을
저장해 매번 키를 넣지 않아도 됩니다. 토큰을 다른 PC로 복사해도 열리지 않습니다.

※ offline(HMAC) 방식의 한계 — 검증에 쓰는 비밀값이 프로그램 안에 들어가므로
   마음먹고 뜯어보는 사람은 키를 위조할 수 있습니다. 소규모·오프라인 판매용이고,
   본격적으로 팔 때는 gumroad / lemon_squeezy(서버 확인) 방식을 권장합니다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import socket
import sys
import time
import uuid
from pathlib import Path
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

try:                        # v1.5.1 — 맥 https 인증서(certifi)
    import net_ssl
except Exception:           # 단독 실행 검사에서는 없을 수 있음
    net_ssl = None

APP_ID = "shorts-maker"
APP_NAME = "쇼츠 메이커 v2"
KEY_PREFIX = "JM"
# 헷갈리는 글자(I·L·O·U)를 뺀 32글자 — 키를 전화·문자로 불러 줘도 틀리지 않게
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
NORMAL_CHARS = 16      # 일반 키:  데이터 8 + 서명 8
BOUND_CHARS = 24       # PC 지정 키: 데이터 8 + 서명 8 + PC 표식 8
TOKEN_NAME = "license.json"
TOKEN_VERSION = 1

PROVIDERS = ("offline", "test", "gumroad", "lemon_squeezy")

GUMROAD_VERIFY_URL = "https://api.gumroad.com/v2/licenses/verify"
LEMON_VALIDATE_URL = "https://api.lemonsqueezy.com/v1/licenses/validate"
LEMON_ACTIVATE_URL = "https://api.lemonsqueezy.com/v1/licenses/activate"
LEMON_DEACTIVATE_URL = "https://api.lemonsqueezy.com/v1/licenses/deactivate"

DEFAULT_CONFIG = {
    "app": APP_ID,
    "mode": "licensed",          # licensed = 정품 인증 모드 / free_sponsor = 무료 배포(후원) 모드
    "provider": "offline",
    "product_id": "",
    "purchase_url": "",
    "support_email": "",
    "offline_secret": "",
    "allow_machine_binding": True,
    "revalidate_days": 7,
    "grace_days": 14,
    "http_timeout": 8,
    "lemon_squeezy_activate": False,
    "test_keys": [],
    "sponsor": {
        "enabled": True,
        "title": "제작자 후원하기",
        "text": "이 프로그램이 도움이 되셨다면 커피 한 잔으로 응원해 주세요.",
        "kakao_pay_url": "",      # 카카오페이 송금 링크(또는 토스 링크)
        "qr_image": "후원_QR.png",  # 프로그램 폴더에 둔 카카오페이 QR 그림
        "buymeacoffee_url": "",   # https://buymeacoffee.com/아이디
    },
}


# ------------------------------------------------------------------ 경로
def base_dir() -> Path:
    """프로그램 폴더 — .exe 로 묶었으면 exe 가 있는 폴더"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _bundle_dir() -> Path:
    """PyInstaller 로 묶였을 때 내부 데이터(_internal) 폴더"""
    meipass = getattr(sys, "_MEIPASS", "")
    return Path(meipass) if meipass else base_dir()


def find_file(name: str) -> Path | None:
    """프로그램 폴더 → 묶음 내부 순서로 파일을 찾음"""
    for d in (base_dir(), _bundle_dir()):
        p = d / name
        if p.exists():
            return p
    return None


def config_path() -> Path:
    return find_file("license_config.json") or (base_dir() / "license_config.json")


def token_path() -> Path:
    """인증 토큰 저장 위치 (사용자별 폴더 — 프로그램 폴더가 읽기 전용이어도 됨)"""
    root = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
    if root:
        d = Path(root) / "ShortsMaker"
    else:
        d = Path.home() / ".shorts_maker"
    return d / TOKEN_NAME


# ------------------------------------------------------------------ 설정
def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    p = find_file("license_config.json")
    if p:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
        except Exception:
            pass
    if cfg.get("provider") not in PROVIDERS:
        cfg["provider"] = "offline"
    try:
        cfg["http_timeout"] = max(3, int(cfg.get("http_timeout") or 8))
        cfg["revalidate_days"] = max(1, int(cfg.get("revalidate_days") or 7))
        cfg["grace_days"] = max(0, int(cfg.get("grace_days") or 14))
    except Exception:
        cfg["http_timeout"], cfg["revalidate_days"], cfg["grace_days"] = 8, 7, 14
    if not isinstance(cfg.get("test_keys"), list):
        cfg["test_keys"] = []
    return cfg


def purchase_url(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    return str(cfg.get("purchase_url") or "").strip()


# ------------------------------------------------------------------ 배포 모드
MODES = ("licensed", "free_sponsor")
_MODE_ALIASES = {
    "licensed": "licensed", "license": "licensed", "paid": "licensed", "유료": "licensed",
    "free_sponsor": "free_sponsor", "free": "free_sponsor", "sponsor": "free_sponsor",
    "donation": "free_sponsor", "무료": "free_sponsor", "후원": "free_sponsor",
}


def app_mode(cfg: dict | None = None) -> str:
    """licensed = 정품 인증 모드 / free_sponsor = 무료 배포(후원) 모드"""
    cfg = cfg or load_config()
    raw = str(cfg.get("mode") or "licensed").strip().lower().replace("-", "_").replace(" ", "_")
    return _MODE_ALIASES.get(raw, "licensed")


def requires_activation(cfg: dict | None = None) -> bool:
    """이 모드에서 정품 인증 창이 필요한가"""
    return app_mode(cfg) == "licensed"


def is_free_mode(cfg: dict | None = None) -> bool:
    return app_mode(cfg) == "free_sponsor"


def sponsor_info(cfg: dict | None = None) -> dict:
    """후원 안내 창에 쓸 값 — QR 그림 경로는 실제 파일이 있을 때만 채워 줌"""
    cfg = cfg or load_config()
    sp = dict(DEFAULT_CONFIG["sponsor"])
    raw = cfg.get("sponsor")
    if isinstance(raw, dict):
        sp.update({k: v for k, v in raw.items() if k in sp})
    # 편하게 최상위 키로도 넣을 수 있게 (kakao_pay_url, buymeacoffee_url, sponsor_qr)
    for src, dst in (("kakao_pay_url", "kakao_pay_url"), ("buymeacoffee_url", "buymeacoffee_url"),
                     ("sponsor_qr", "qr_image"), ("sponsor_text", "text")):
        if not sp.get(dst) and cfg.get(src):
            sp[dst] = cfg.get(src)
    qr = str(sp.get("qr_image") or "").strip()
    sp["qr_image"] = qr
    sp["qr_path"] = str(find_file(qr)) if qr and find_file(qr) else ""
    sp["enabled"] = bool(sp.get("enabled", True))
    sp["has_pay_link"] = bool(str(sp.get("kakao_pay_url") or "").strip())
    sp["has_bmc"] = bool(str(sp.get("buymeacoffee_url") or "").strip())
    return sp


def support_email(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    return str(cfg.get("support_email") or "").strip()


# ------------------------------------------------------------------ 이 PC 지문
_machine_cache: dict[str, str] = {}


def machine_id() -> str:
    """이 PC 를 알아보는 값(바뀌지 않음). PC 지정 키·토큰 암호화에 씀"""
    if "id" in _machine_cache:
        return _machine_cache["id"]
    parts = []
    if os.name == "nt":
        parts.append(_windows_machine_guid())
    parts.append(str(uuid.getnode()))
    parts.append(socket.gethostname())
    parts.append(platform.machine())
    raw = "|".join(p for p in parts if p)
    mid = hashlib.sha256((APP_ID + "|machine|" + raw).encode("utf-8")).hexdigest()[:40]
    _machine_cache["id"] = mid
    return mid


def _windows_machine_guid() -> str:
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as k:
            val, _ = winreg.QueryValueEx(k, "MachineGuid")
            return str(val)
    except Exception:
        return ""


def machine_tag(mid: str | None = None) -> str:
    """PC 지문 8글자 — PC 지정 키에 붙는 표식"""
    mid = mid or machine_id()
    return encode(hmac.new(mid.encode("utf-8"), b"shorts-maker-machine", hashlib.sha256).digest(), 8)


def machine_code(mid: str | None = None) -> str:
    """구매자에게 불러 주기 좋은 PC 코드 (ABCD-EFGH)"""
    t = machine_tag(mid)
    return f"{t[:4]}-{t[4:]}"


# ------------------------------------------------------------------ 키 형식
def encode(data: bytes, n_chars: int) -> str:
    """바이트 → n_chars 길이의 32진 글자 (앞에서부터 5비트씩)"""
    bits = "".join(f"{b:08b}" for b in data)
    bits = bits[:5 * n_chars].ljust(5 * n_chars, "0")
    return "".join(ALPHABET[int(bits[i:i + 5], 2)] for i in range(0, 5 * n_chars, 5))


def key_chars(text: str) -> str:
    """입력에서 키 글자만 뽑아 대문자로 (공백·하이픈 무시, O→0, I·L→1)"""
    out = []
    for ch in str(text or "").upper():
        if ch in "IL":
            ch = "1"
        elif ch == "O":
            ch = "0"
        if ch in ALPHABET:
            out.append(ch)
    return "".join(out)


def key_body(text: str) -> str:
    """앞의 JM 표식을 떼어 낸 키 본문 (16글자 = 일반, 24글자 = PC 지정)"""
    chars = key_chars(text)
    if len(chars) in (NORMAL_CHARS + 2, BOUND_CHARS + 2) and chars.startswith(KEY_PREFIX):
        return chars[2:]
    return chars


def format_key(body: str) -> str:
    """키 본문 → JM-XXXX-XXXX-XXXX-XXXX 모양"""
    chars = key_chars(body)
    if len(chars) in (NORMAL_CHARS + 2, BOUND_CHARS + 2) and chars.startswith(KEY_PREFIX):
        chars = chars[2:]
    return KEY_PREFIX + "-" + "-".join(chars[i:i + 4] for i in range(0, len(chars), 4))


def _payload_mac(chars: str):
    """16글자 → (데이터 8, 서명 8, PC표식 없음) / 24글자 → (데이터, 서명, PC표식)"""
    if len(chars) == NORMAL_CHARS:
        return chars[:8], chars[8:16], None
    if len(chars) == BOUND_CHARS:
        return chars[:8], chars[8:16], chars[16:24]
    return None


def _sign_offline(secret: str, payload: str, mtag: str) -> str:
    msg = f"{APP_ID}|offline|{payload}|{mtag}".encode("utf-8")
    return encode(hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest(), 8)


def verify_offline_key(key: str, secret: str, mid: str | None = None) -> tuple[bool, str]:
    """offline(HMAC) 키 검증 → (통과, 사유)"""
    chars = key_body(key)
    if not secret:
        return False, "판매 설정(license_config.json)에 offline_secret 이 없습니다. 판매자에게 문의하세요."
    parsed = _payload_mac(chars)
    if not parsed:
        return False, "키 길이가 맞지 않습니다. JM-XXXX-XXXX-XXXX-XXXX 형식으로 입력했는지 확인하세요."
    payload, mac, mtag = parsed
    expect = _sign_offline(secret, payload, mtag or "")
    if not hmac.compare_digest(mac, expect):
        return False, "키가 올바르지 않습니다. (오타 또는 위조된 키)"
    if mtag:
        if not hmac.compare_digest(mtag, machine_tag(mid)):
            return False, ("이 키는 다른 PC 용입니다. 이 PC 코드(" + machine_code(mid)
                           + ")를 판매자에게 알려 주시면 이 PC 용 키를 다시 받을 수 있습니다.")
    return True, "정품 인증되었습니다."


def make_offline_key(secret: str, serial: str = "", mtag: str | None = None) -> str:
    """판매자용 — HMAC 서명 키 생성. mtag 를 주면 PC 지정 키(24글자)"""
    if not secret:
        raise ValueError("secret 이 비어 있습니다.")
    payload = encode((serial or uuid.uuid4().hex).encode("utf-8"), 8)
    mtag = (mtag or "")[:8]
    mac = _sign_offline(secret, payload, mtag)
    return format_key(payload + mac + mtag)


# ------------------------------------------------------------------ 서버 확인
def _http_post(url: str, data: dict, headers: dict | None = None, timeout: int = 8) -> tuple[int, str]:
    """폼 데이터 POST → (상태코드, 본문). 4xx 도 예외 없이 돌려줌"""
    body = urlparse.urlencode(data).encode("utf-8")
    req = urlrequest.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("User-Agent", f"{APP_ID}/license-check")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        opener = (net_ssl.urlopen if net_ssl else urlrequest.urlopen)
        with opener(req, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200)), resp.read().decode("utf-8", "replace")
    except urlerror.HTTPError as e:
        try:
            return int(e.code), e.read().decode("utf-8", "replace")
        except Exception:
            return int(e.code), ""
    except Exception as e:  # 연결 실패 · 시간 초과
        raise ConnectionError(str(e)) from e


def _json(text: str) -> dict:
    try:
        data = json.loads(text or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def verify_gumroad(key: str, cfg: dict) -> tuple[bool, str]:
    product_id = str(cfg.get("product_id") or "").strip()
    if not product_id:
        return False, "판매 설정(product_id)이 비어 있습니다. 판매자에게 문의하세요."
    status, text = _http_post(GUMROAD_VERIFY_URL,
                              {"product_id": product_id,
                               "license_key": key_body(key),
                               "increment_uses_count": "false"},
                              timeout=cfg["http_timeout"])
    data = _json(text)
    if status != 200 or not data.get("success"):
        msg = str(data.get("message") or "").strip()
        return False, msg or "라이선스 키를 확인하지 못했습니다. (Gumroad 응답 오류)"
    purchase = data.get("purchase") or {}
    if purchase.get("refunded"):
        return False, "환불된 라이선스입니다."
    if purchase.get("chargebacked"):
        return False, "지불이 취소된 라이선스입니다."
    if purchase.get("subscription_ended_at") or purchase.get("subscription_cancelled_at"):
        return False, "구독이 종료된 라이선스입니다."
    return True, "정품 인증되었습니다."


def verify_lemon_squeezy(key: str, cfg: dict, instance_name: str | None = None) -> tuple[bool, str, str]:
    """→ (통과, 사유, 인스턴스ID). lemon_squeezy_activate 가 켜져 있으면 먼저 활성화"""
    instance_id = ""
    if cfg.get("lemon_squeezy_activate"):
        status, text = _http_post(LEMON_ACTIVATE_URL,
                                  {"license_key": key_body(key),
                                   "instance_name": instance_name or socket.gethostname()},
                                  {"Accept": "application/json"},
                                  timeout=cfg["http_timeout"])
        data = _json(text)
        inst = data.get("instance") or {}
        if status == 200 and data.get("activated") and inst.get("id"):
            instance_id = str(inst.get("id"))
        else:
            err = str(data.get("error") or "").strip()
            low = err.lower()
            if "already" in low or "activation limit" in low or "already been activated" in low:
                # 이미 이 PC(또는 다른 PC)에서 활성화됨 → validate 로 상태 확인
                pass
            elif status == 404:
                return False, "라이선스 키를 찾을 수 없습니다.", ""
            else:
                return False, err or "라이선스를 활성화하지 못했습니다.", ""
    status, text = _http_post(LEMON_VALIDATE_URL,
                              {"license_key": key_body(key)},
                              {"Accept": "application/json"},
                              timeout=cfg["http_timeout"])
    data = _json(text)
    if status != 200 or not data.get("valid"):
        err = str(data.get("error") or "").strip()
        return False, err or "라이선스 키를 확인하지 못했습니다. (Lemon Squeezy 응답 오류)", ""
    lic = data.get("license_key") or {}
    st = str(lic.get("status") or "").lower()
    if st and st != "active":
        return False, f"이 라이선스는 현재 사용할 수 없는 상태입니다. ({st})", ""
    want = str(cfg.get("product_id") or "").strip()
    meta = data.get("meta") or {}
    got = str(meta.get("product_id") or "").strip()
    if want and got and want != got:
        return False, "다른 상품의 라이선스 키입니다.", ""
    if not instance_id:
        instance = data.get("instance") or {}
        instance_id = str(instance.get("id") or "")
    return True, "정품 인증되었습니다.", instance_id


def verify_test_key(key: str, cfg: dict) -> tuple[bool, str]:
    allowed = {key_body(k) for k in cfg.get("test_keys") or []}
    if key_body(key) in allowed and key_body(key):
        return True, "정품 인증되었습니다. (테스트 모드)"
    return False, "테스트 키가 아닙니다. 판매자에게 정품 키를 요청하세요."


# ------------------------------------------------------------------ 토큰(저장)
def _keystream(n: int, mid: str) -> bytes:
    out = b""
    i = 0
    while len(out) < n:
        out += hashlib.sha256(f"{APP_ID}|token|{mid}|{i}".encode("utf-8")).digest()
        i += 1
    return out[:n]


def _seal(obj: dict, mid: str) -> dict:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ks = _keystream(len(raw), mid)
    enc = bytes(a ^ b for a, b in zip(raw, ks))
    tag = hmac.new(hashlib.sha256(f"{APP_ID}|seal|{mid}".encode("utf-8")).digest(),
                   enc, hashlib.sha256).hexdigest()
    return {"v": TOKEN_VERSION,
            "d": base64.b64encode(enc).decode("ascii"),
            "t": tag}


def _unseal(blob: dict, mid: str) -> dict | None:
    try:
        if int(blob.get("v", 0)) != TOKEN_VERSION:
            return None
        enc = base64.b64decode(str(blob.get("d") or ""))
        tag = hmac.new(hashlib.sha256(f"{APP_ID}|seal|{mid}".encode("utf-8")).digest(),
                       enc, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(tag, str(blob.get("t") or "")):
            return None
        raw = bytes(a ^ b for a, b in zip(enc, _keystream(len(enc), mid)))
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_token(record: dict, mid: str | None = None) -> bool:
    mid = mid or machine_id()
    p = token_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(_seal(record, mid), ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except Exception:
        return False


def load_token(mid: str | None = None) -> dict | None:
    mid = mid or machine_id()
    p = token_path()
    try:
        if not p.exists():
            return None
        return _unseal(json.loads(p.read_text(encoding="utf-8")), mid)
    except Exception:
        return None


def clear_token() -> None:
    try:
        token_path().unlink()
    except FileNotFoundError:
        pass
    except Exception:
        pass


# ------------------------------------------------------------------ 공개 API
def masked_key(key: str) -> str:
    chars = key_body(key) or key_chars(key)
    if len(chars) <= 8:
        return format_key(chars)
    return KEY_PREFIX + "-" + chars[:4] + "-••••-" + chars[-4:]


def _state_record(record: dict, note: str = "") -> dict:
    return {"ok": True,
            "reason": "ok",
            "message": record.get("message") or "정품 인증되었습니다.",
            "note": note,
            "key": record.get("key", ""),
            "key_masked": masked_key(record.get("key", "")),
            "provider": record.get("provider", ""),
            "method": record.get("method", ""),
            "activated_at": record.get("activated_at", 0),
            "last_ok": record.get("last_ok", 0),
            "instance_id": record.get("instance_id", ""),
            "machine_code": machine_code()}


def activate(key: str, cfg: dict | None = None, mid: str | None = None) -> dict:
    """키를 확인하고 통과하면 토큰 저장. 실패해도 예외를 던지지 않음"""
    cfg = cfg or load_config()
    mid = mid or machine_id()
    raw = str(key or "").strip()
    chars = key_body(raw)
    if not chars:
        return {"ok": False, "reason": "empty", "message": "라이선스 키를 입력하세요.",
                "state": None, "machine_code": machine_code(mid)}

    provider = cfg.get("provider") or "offline"
    instance_id = ""
    try:
        if provider == "offline":
            ok, msg = verify_offline_key(chars, str(cfg.get("offline_secret") or ""), mid)
        elif provider == "test":
            ok, msg = verify_test_key(chars, cfg)
        elif provider == "gumroad":
            ok, msg = verify_gumroad(chars, cfg)
        elif provider == "lemon_squeezy":
            ok, msg, instance_id = verify_lemon_squeezy(
                chars, cfg, instance_name=f"{socket.gethostname()}-{machine_tag(mid)[:4]}")
        else:
            ok, msg = False, "판매 설정(provider)이 올바르지 않습니다. 판매자에게 문의하세요."
    except ConnectionError:
        return {"ok": False, "reason": "network",
                "message": "인터넷에 연결하지 못해 인증 서버에 물어보지 못했습니다.\n"
                           "연결을 확인한 뒤 다시 [인증하기]를 눌러 주세요.",
                "state": None, "machine_code": machine_code(mid)}
    except Exception as e:  # 예상치 못한 오류도 창이 닫히지 않게
        return {"ok": False, "reason": "error",
                "message": f"인증 중 문제가 생겼습니다: {e}",
                "state": None, "machine_code": machine_code(mid)}

    if not ok:
        return {"ok": False, "reason": "invalid", "message": msg,
                "state": None, "machine_code": machine_code(mid)}

    now = int(time.time())
    record = {"key": format_key(chars), "provider": provider,
              "method": "online" if provider in ("gumroad", "lemon_squeezy") else "local",
              "activated_at": now, "last_ok": now, "message": msg,
              "instance_id": instance_id, "machine": mid[:12]}
    saved = save_token(record, mid)
    state = _state_record(record, "" if saved else "인증은 되었지만 설정을 저장하지 못했습니다.")
    state["saved"] = saved
    return {"ok": True, "reason": "ok", "message": msg, "state": state,
            "machine_code": machine_code(mid)}


def check(cfg: dict | None = None, mid: str | None = None, force_online: bool = False) -> dict:
    """프로그램 시작 때 부르는 확인. 네트워크가 없어도 저장된 인증으로 열어 줌"""
    cfg = cfg or load_config()
    mid = mid or machine_id()
    provider = cfg.get("provider") or "offline"
    rec = load_token(mid)
    if not rec or not rec.get("key"):
        return {"ok": False, "reason": "none",
                "message": "이 프로그램은 정품 인증이 필요합니다.",
                "state": None, "machine_code": machine_code(mid)}
    if rec.get("provider") != provider:
        return {"ok": False, "reason": "provider_changed",
                "message": "판매 방식이 바뀌어 다시 인증이 필요합니다.",
                "state": None, "machine_code": machine_code(mid)}

    now = int(time.time())
    last_ok = int(rec.get("last_ok") or rec.get("activated_at") or 0)

    if provider in ("offline", "test"):
        ok, msg = (verify_offline_key(rec["key"], str(cfg.get("offline_secret") or ""), mid)
                   if provider == "offline" else verify_test_key(rec["key"], cfg))
        if not ok:
            return {"ok": False, "reason": "invalid", "message": msg,
                    "state": None, "machine_code": machine_code(mid)}
        return _state_record(rec, "")

    # 온라인 확인 방식 — 마지막 확인 뒤 revalidate_days 가 지났으면 서버에 다시 물음
    due = force_online or now - last_ok > cfg["revalidate_days"] * 86400
    if due:
        try:
            if provider == "gumroad":
                ok, msg = verify_gumroad(rec["key"], cfg)
                instance_id = rec.get("instance_id", "")
            else:
                ok, msg, instance_id = verify_lemon_squeezy(
                    rec["key"], cfg, instance_name=f"{socket.gethostname()}-{machine_tag(mid)[:4]}")
            if ok:
                rec["last_ok"] = now
                rec["message"] = msg
                if instance_id:
                    rec["instance_id"] = instance_id
                save_token(rec, mid)
                return _state_record(rec, "")
            if msg and any(w in msg for w in ("찾을 수 없", "환불", "취소", "종료", "상태", "다른 상품",
                                               "does not exist", "not found", "invalid", "refund",
                                               "chargeback", "disabled", "expired", "no such")):
                clear_token()
                return {"ok": False, "reason": "revoked", "message": msg,
                        "state": None, "machine_code": machine_code(mid)}
            # 일시적 오류로 보이면 아래 유예 기간 판단으로 넘어감
            notice = msg
        except ConnectionError:
            notice = "인터넷에 연결하지 못했습니다."
    else:
        notice = ""

    grace = cfg["grace_days"] * 86400
    if grace and now - last_ok <= grace:
        rec["message"] = "정품 인증되었습니다."
        return _state_record(rec, (notice + " (최근 확인: "
                                   + time.strftime("%Y-%m-%d", time.localtime(last_ok)) + ")").strip())
    return {"ok": False, "reason": "expired",
            "message": "정품 인증을 다시 확인해야 합니다. 인터넷에 연결한 뒤 키를 다시 입력해 주세요.\n"
                       + (notice or ""),
            "state": None, "machine_code": machine_code(mid)}


def deactivate(cfg: dict | None = None, mid: str | None = None) -> dict:
    """이 PC 에서 인증 해제 (Lemon Squeezy 로 활성화한 경우 서버에도 알림)"""
    cfg = cfg or load_config()
    mid = mid or machine_id()
    rec = load_token(mid) or {}
    note = "이 PC 에서 인증을 해제했습니다."
    try:
        if (rec.get("provider") == "lemon_squeezy" and rec.get("instance_id")
                and cfg.get("lemon_squeezy_activate")):
            _http_post(LEMON_DEACTIVATE_URL,
                       {"license_key": key_body(rec.get("key", "")),
                        "instance_id": rec.get("instance_id")},
                       {"Accept": "application/json"}, timeout=cfg["http_timeout"])
    except Exception:
        note = "이 PC 에서 인증을 해제했습니다. (서버에는 알리지 못했습니다)"
    clear_token()
    return {"ok": True, "message": note}


def license_state() -> dict:
    """창의 배지·정보 창에서 쓰는 현재 상태"""
    return check()


if __name__ == "__main__":  # 간단한 상태 확인용
    st = check(force_online=True)
    print(("인증됨" if st["ok"] else "미인증"), "-", st.get("message"))
    print("provider:", load_config().get("provider"), "| PC 코드:", st.get("machine_code"))
