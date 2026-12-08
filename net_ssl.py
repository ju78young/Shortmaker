# -*- coding: utf-8 -*-
"""보안 인증서(CA) 연결 — 쇼츠 메이커 v1.5.1

왜 필요한가
    맥에서 [🔄 업데이트 확인] 을 누르면 이렇게 실패했습니다.
        <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed:
         unable to get local issuer certificate (_ssl.c:1006)>
    맥용 파이썬(python.org 설치본·PyInstaller 로 묶은 .app)은 시스템 인증서 저장소를
    자동으로 쓰지 않습니다. `certifi` 의 cacert.pem 을 알려 줘야 https 가 됩니다.
    PyInstaller 로 묶으면 `certifi` 패키지가 빠지면서(`certifi.where()` 가 없는 파일을
    가리키면서) 똑같이 실패하기도 합니다.

하는 일
    1) 쓸 수 있는 CA 파일을 찾습니다 — certifi → /etc/ssl/cert.pem →
       /System/Library/OpenSSL/cert.pem → 윈도우 시스템 저장소(없으면 None)
    2) 그 파일로 `ssl.create_default_context()` 를 만들어 돌려줍니다 (한 번만 만듭니다).
    3) `urlopen` — 표준 `urllib.request.urlopen` 에 그 context 를 붙여 부릅니다.
       부르는 쪽은 `urllib.request.urlopen(...)` 대신 `net_ssl.urlopen(...)` 만 쓰면 됩니다.

검사에서 확인하는 것 (tests_v151)
    · certifi 가 있으면 그 cacert.pem 을 쓴다
    · certifi 가 없으면 /etc/ssl/cert.pem · /System/Library/OpenSSL/cert.pem 차례
    · context 는 한 번만 만들고 다시 쓰며, 실패해도 예외를 밖으로 던지지 않는다
    · urlopen 은 context 를 붙여 부르고, context 를 못 만들면 예전처럼 부른다
"""
from __future__ import annotations

import os
import ssl
import sys
import urllib.request
from pathlib import Path

# CA 파일 후보 — 앞에 있는 것을 먼저 씁니다
SYSTEM_CA_FILES = (
    "/etc/ssl/cert.pem",                     # 맥(Homebrew·LibreSSL)·리눅스 공통
    "/etc/ssl/certs/ca-certificates.crt",    # 데비안·우분투
    "/etc/pki/tls/certs/ca-bundle.crt",      # 레드햇 계열
    "/System/Library/OpenSSL/cert.pem",      # 맥 시스템
    "/usr/local/etc/openssl/cert.pem",       # 맥 Homebrew openssl
)

_CTX = {"ctx": None, "made": 0, "source": "", "why": ""}


def _bundled_ca():
    """묶은 앱(.app·.exe) 안에 딸려 온 cacert.pem — certifi 위치가 어긋났을 때"""
    base = getattr(sys, "_MEIPASS", "") or ""
    if not base:
        return ""
    try:
        for p in Path(base).rglob("cacert.pem"):
            if p.is_file() and p.stat().st_size > 0:
                return str(p)
    except OSError:
        pass
    return ""


def certifi_ca():
    """certifi 의 cacert.pem 경로 (없거나 파일이 없으면 '')"""
    try:
        import certifi
        p = certifi.where()
    except Exception as e:
        _CTX["why"] = f"certifi 없음 ({type(e).__name__})"
        return _bundled_ca()
    try:
        if p and Path(p).is_file() and Path(p).stat().st_size > 0:
            return str(p)
    except OSError:
        pass
    got = _bundled_ca()
    if got:
        return got
    _CTX["why"] = "certifi.where() 가 가리키는 파일이 없음"
    return ""



def ca_file():
    """쓸 CA 파일 경로 — certifi → 시스템 파일 차례, 없으면 '' (윈도우는 시스템 저장소)"""
    p = certifi_ca()
    if p:
        return p
    for cand in SYSTEM_CA_FILES:
        try:
            if Path(cand).is_file() and Path(cand).stat().st_size > 0:
                return cand
        except OSError:
            continue
    return ""


def ssl_context(force=False):
    """https 요청에 붙일 SSLContext — 못 만들면 None (그때는 표준 동작)"""
    if not force and _CTX["ctx"] is not None:
        return _CTX["ctx"]
    _CTX["made"] += 1
    try:
        ctx = ssl.create_default_context()
    except Exception as e:
        _CTX["why"] = f"create_default_context 실패 ({type(e).__name__}: {e})"
        return None
    path = ca_file()
    if path:
        try:
            ctx.load_verify_locations(cafile=path)
            _CTX["ctx"], _CTX["source"] = ctx, path
            return ctx
        except Exception as e:
            _CTX["why"] = f"CA 파일을 읽지 못함 ({path}: {type(e).__name__})"
    # 윈도우는 시스템 저장소를 그대로 쓰므로 context 만 돌려줍니다
    _CTX["ctx"], _CTX["source"] = ctx, ("windows-system" if sys.platform.startswith("win") else "")
    return ctx


def context_info():
    """검사·진행 기록용 — {'source': '' , 'why': '', 'made': n}"""
    return {"source": _CTX["source"], "why": _CTX["why"], "made": _CTX["made"]}


def reset():
    """만들어 둔 context 를 버립니다 (검사용)"""
    _CTX.update({"ctx": None, "made": 0, "source": "", "why": ""})


def urlopen(url, data=None, timeout=10.0, context=None, **kw):
    """urllib.request.urlopen + 우리 CA context

    부르는 법은 표준과 같습니다 — url 은 문자열이나 Request, data·timeout 은 그대로.
    context 를 직접 주면 그것을 씁니다(검사용).
    """
    if context is None:
        context = ssl_context()
    if context is not None:
        kw.setdefault("context", context)
    return urllib.request.urlopen(url, data=data, timeout=timeout, **kw)


def urlretrieve(url, filename=None, reporthook=None, data=None):
    """urllib.request.urlretrieve + 우리 CA context (bootstrap 의 ffmpeg 받기)"""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_context()))
    return opener.retrieve(url, filename, reporthook, data)


def install_env():
    """다른 라이브러리(requests → huggingface_hub 모델 내려받기)도 같은 CA 를 쓰게 (v1.5.1)

    환경변수는 이미 값이 있으면 건드리지 않습니다. 돌려주는 값은 실제로 정한 경로('' 가능).
    """
    path = ca_file()
    if not path:
        return ""
    for key in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        if not os.environ.get(key):
            os.environ[key] = path
    return path


def describe_error(e):
    """SSL 인증서 오류를 사람이 읽는 한 줄 — 화면·진행 기록용 (맞는 오류가 아니면 '')"""
    text = str(e or "")
    low = text.lower()
    if "certificate" in low or "ssl" in low or "cert verify" in low:
        src = _CTX["source"] or "시스템"
        return ("https 보안 인증서를 확인하지 못했습니다 — 인터넷·방화벽·PC 날짜를 확인해 주세요 "
                f"(인증서: {src}). 아래 주소에서 직접 받을 수도 있습니다: "
                "https://github.com/ju78young/Shortmaker/releases/latest")
    return ""


def mac_hint():
    """맥에서 인증서 오류가 났을 때 보여 줄 안내 (certifi 설치)"""
    if not sys.platform.startswith("darwin"):
        return ""
    return ("맥은 파이썬에 인증서 묶음(certifi)이 있어야 https 가 됩니다. "
            "터미널에서 `python3 -m pip install --upgrade certifi` 를 한 번 실행해 주세요.")
