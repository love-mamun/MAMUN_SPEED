import re
import uuid
import time
import json
import random
from datetime import datetime, timezone
from collections import OrderedDict
from urllib.parse import urlparse

from flask import Flask, request, jsonify, Response, render_template_string
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import requests
import urllib3
from google.protobuf.internal.decoder import _DecodeVarint, _DecodeVarint32

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    import jwt as pyjwt
    HAS_JWT = True
except ImportError:
    HAS_JWT = False

app = Flask(__name__)

OB = "OB56"
CLIENT_VERSION = "1.135.4"
CLIENT_VERSION_CODE = "2019121489"
UNITY_VERSION = "2018.4.12f1"


VALID_SIGNATURE_MD5 = "7428b253defc164018c604a1ebbfebdf"
VALID_SIGNATURE_MD5S = {
    "7428b253defc164018c604a1ebbfebdf",
    "dd9d4c174e0472d34b7fd34bd5924bc9",
}

API_INFO = {
    "developer": "JXE ",
    "telegram": "@Itz_Jahid_X",
    "api_name": "FF GUILD JOIN/LEAVE API",
    "version": OB,
}

# ============================================================
#  AES keys & OB56 security blobs
# ============================================================
KEY = b"4>!?DMF*4U+:T$.4"
IV = b"tru1*eN!tIC.b}j~"

URL_TOKEN_GRANT = "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant"
URL_TOKEN_GRANT_LEGACY = "https://100067.connect.garena.com/oauth/guest/token/grant"
URL_VERCFG = "https://version.common.redflamenco.com/live/ver.php"
URL_VERCFG_FALLBACK = "https://version.ggwhitehawk.com/live/ver.php"

REGION_LANG = {
    "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
    "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
    "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en",
    "RU": "ru",
}

REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.205.180.12"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
    "BR": ["177.67.80.10", "189.40.64.22"],
}

_VERCFG_SIGNS = {
    "IND": "1.763c4ba554933976",
    "BD": "1.ca0297f5195a4bdf",
    "SG": "1.f03abb0051baf3c6",
}
_VERCFG_CACHE = {}

REAL_OB56_102 = bytes.fromhex("4a521717585a5f0848530e170e58110d173a5d0508545c730914076a1507525b436b5a0162")
REAL_OB56_108 = bytes.fromhex(
    "474752450101010074020000a1c032da9739fca9d42675b36ae2d8bb1eb62363db9e9aacf5e31b69bba429f196af2a8d"
    "07fc613241718f7b614109fa3ad737f74ed07d8102719606abe4a08b9535b4edebc820f32a71b5ec6c13691b95ff26dc"
    "3fc04c7b56961743ba398580cc82fe653005f417a05814f4d9a724a4b0c88954c141c765de7ee4833cf72db56cb65b04"
    "1440fbc85cb901eb6a8c391989645e18233d40eb488411d71cda9af027b9746d05a8d4eafa737db9dd4a876eee8ccb5a"
    "7d76ae9ac3c786a2e601bc0ebd50696a34b3b0e0e6ba74b4608cd73b3a513acda9eddc05d23dad74b4840d99e1c7abb7"
    "d880c1519806124ba63aeda42a5658e45b7311d5a7d0e1d1e17c95bb83c9f23c6d5ffa32ef2aa1314084727fff95704f"
    "5194e2f79cd02c5dd5407a31fade65f53246d7f1f2672ebad8ecbd5cef2f55358f20307b80642f2b694bb34bb51a3eeb"
    "f615f9e0dc8157f15adea4fb1187daeaf11141c5f4299bdfebf5da802ffcaa2d2c1dcda0ecba2af2fb95a03a93a60189"
    "508f1d55a3e8759fc12f1589a40be776f941250127a3a4c50cfb3c5272201181c615a479ff73b269f4d0ad427ec9579fe"
    "c714ce46821db1285f3aa6c4ac08c18d209dd1db665c497f24926fb63ffc299236bc12b8b0a8eec7b02fa1bd2a0d163b"
    "52520706a96aeda5b715144ad6f43760ac1b8e64d5513c4eb0a7beb8f1fc45acc92a8f7cee77fee3e3411a94fb81921a"
    "b347a61284d2031899677a0efe11a4fa40a46e53ff3d9e1e333de215eeaab16d8f16885c45f1a11cf28d4fe3d08f58d3"
    "4a0a326bb9bc4374fc5ebf3f8df781630b04d106791397c26a37f891aeb1722b72c3c21789f0753d63d508b2705d62a4b"
    "5671aefae8e902c041dea04bdbf71523a85bbbb3798e162133017d4751665cd1f6f3959dd5d48d7873541b8c0ade5731"
    "e94b8177f6b089"
)

def _decode_protobuf(data):
    pos, length, fields = 0, len(data), {}
    while pos < length:
        key, pos = _DecodeVarint(data, pos)
        field_number = key >> 3
        wire_type = key & 7
        if wire_type == 0:
            value, pos = _DecodeVarint(data, pos)
        elif wire_type == 2:
            size, pos = _DecodeVarint32(data, pos)
            raw = data[pos:pos + size]
            pos += size
            try:
                value = _decode_protobuf(raw)
            except Exception:
                value = raw
        elif wire_type == 5:
            value = int.from_bytes(data[pos:pos + 4], "little"); pos += 4
        elif wire_type == 1:
            value = int.from_bytes(data[pos:pos + 8], "little"); pos += 8
        else:
            raise ValueError(f"Unsupported wire type {wire_type}")
        if field_number in fields:
            if not isinstance(fields[field_number], list):
                fields[field_number] = [fields[field_number]]
            fields[field_number].append(value)
        else:
            fields[field_number] = value
    return fields

# ---------- HTTP session ----------
session = requests.Session()
_adapter = requests.adapters.HTTPAdapter(
    pool_connections=100, pool_maxsize=100, max_retries=0, pool_block=False
)
session.mount("https://", _adapter)
session.mount("http://", _adapter)

# ---------- Game headers (OB56) ----------
GAME_HEADERS = {
    "Accept": "*/*",
    "Accept-Encoding": "deflate, gzip",
    "Connection": "Keep-Alive",
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": f"UnityPlayer/{UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    "X-GA": "v1 1",
    "ReleaseVersion": OB,
    "X-Unity-Version": UNITY_VERSION,
}

# ---------- Region map ----------
REGION_SERVER_MAP = {
    "IND": "https://clientbp.freefireind.in",
    "ME":  "https://clientbp.ppmainecoonghj.com",
    "VN":  "https://clientbp.ppmainecoonghj.com",
    "BD":  "https://clientbp.ppmainecoonghj.com",
    "PK":  "https://clientbp.ppmainecoonghj.com",
    "SG":  "https://clientbp.ppmainecoonghj.com",
    "BR":  "https://client.us.freefiremobile.com",
    "NA":  "https://client.us.freefiremobile.com",
    "ID":  "https://clientbp.ppmainecoonghj.com",
    "RU":  "https://clientbp.ppmainecoonghj.com",
    "TH":  "https://clientbp.ppmainecoonghj.com",
}
DEFAULT_SERVER_URL = "https://clientbp.ppmainecoonghj.com"
LOGIN_URL = "https://loginbp.ppmainecoonghj.com"

def normalize_region_url(url, region="BD"):
    r = str(region or "BD").upper()
    u = str(url or "").strip().rstrip("/")
    if r == "IND":
        if not u or "client.ind.freefiremobile.com" in u or "ppmainecoonghj.com" in u:
            return "https://clientbp.freefireind.in"
    if r in ("BR", "US", "NA") and not u:
        return "https://client.us.freefiremobile.com"
    return u or REGION_SERVER_MAP.get(r, DEFAULT_SERVER_URL)

def login_host_for_region(region="BD"):
    r = str(region or "BD").upper()
    if r == "IND":
        return "https://loginbp.freefireind.in/"
    return "https://loginbp.ppmainecoonghj.com/"

# ============================================================
#  Protobuf builders
# ============================================================
def _encode_varint(value):
    out = []
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)

def _build_payload(fields_dict):
    payload = b""
    for key, value in sorted(fields_dict.items()):
        field_num = int(key)
        if isinstance(value, bool):
            payload += _encode_varint((field_num << 3) | 0) + _encode_varint(1 if value else 0)
        elif isinstance(value, int):
            payload += _encode_varint((field_num << 3) | 0) + _encode_varint(value)
        elif isinstance(value, str):
            data = value.encode("utf-8")
            payload += _encode_varint((field_num << 3) | 2) + _encode_varint(len(data)) + data
        elif isinstance(value, bytes):
            payload += _encode_varint((field_num << 3) | 2) + _encode_varint(len(value)) + value
        elif isinstance(value, dict):
            sub = _build_payload(value)
            payload += _encode_varint((field_num << 3) | 2) + _encode_varint(len(sub)) + sub
        else:
            raise TypeError(f"Unsupported type for field {field_num}")
    return payload

def _aes_encrypt(plaintext: bytes) -> bytes:
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(plaintext, AES.block_size))

def _strip_major_login_prefix(body: bytes) -> bytes:
    if len(body) <= 64:
        return body
    try:
        if 8 in _decode_protobuf(body):
            return body
    except Exception:
        pass
    try:
        if 8 in _decode_protobuf(body[64:]):
            return body[64:]
    except Exception:
        pass
    return body[64:]

# ============================================================
#  JWT analysis
# ============================================================
def _decode_jwt_payload(token: str) -> dict:
    if not token:
        return {}
    if HAS_JWT:
        try:
            return pyjwt.decode(token, options={"verify_signature": False})
        except Exception:
            pass
    try:
        import base64
        parts = token.split(".")
        if len(parts) >= 2:
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            return json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except Exception:
        pass
    return {}

def _analyze_jwt(token: str, verify_sig_md5: bool = True):
    """
    Returns (uid, name, region, error_or_None).
    Rejects: expired, wrong release_version, and (for pasted tokens) wrong signature_md5.
    """
    if not token:
        return None, None, None, "Empty JWT"
    decoded = _decode_jwt_payload(token)
    if not decoded:
        return None, None, None, "JWT decode failed"

    exp = decoded.get("exp")
    if exp is not None and time.time() > exp:
        return None, None, None, f"JWT expired at {exp} (now {int(time.time())})"

    if verify_sig_md5:
        sig = decoded.get("signature_md5")
        if sig is not None and sig not in VALID_SIGNATURE_MD5S:
            return None, None, None, (
                f"JWT signature_md5 mismatch — token was NOT minted by OB56 MajorLogin "
                f"(got {sig}, expected {VALID_SIGNATURE_MD5}). "
                "Use UID+password or Access-token+open_id so this server generates the token."
            )

    rel = decoded.get("release_version")
    if rel is not None and rel != OB:
        return None, None, None, f"JWT release_version mismatch (got {rel}, expected {OB})"

    uid = decoded.get("account_id")
    if uid is None:
        return None, None, None, "JWT missing account_id"

    return str(uid), decoded.get("nickname"), decoded.get("lock_region"), None

# ============================================================
#  MajorLogin payload & ver.php config (OB56 1.135.4)
# ============================================================
def _fetch_vercfg(region: str = "BD") -> str:
    global CLIENT_VERSION
    reg = str(region or "BD").upper()
    now = time.time()
    cached = _VERCFG_CACHE.get(reg)
    if cached and (now - cached[0]) < 300:
        return cached[1]

    lang = REGION_LANG.get(reg, "en")
    for vurl in (URL_VERCFG, URL_VERCFG_FALLBACK):
        try:
            r = session.get(
                vurl,
                params={
                    "version": "1.135.1",
                    "lang": lang,
                    "device": "android",
                    "channel": "android",
                    "appstore": "googleplay",
                    "region": reg,
                    "whitelist_version": "1.3.0",
                    "whitelist_sp_version": "1.0.0",
                },
                verify=False,
                timeout=6,
            )
            if r.status_code == 200:
                j = r.json()
                rv = str(j.get("remote_version") or "").strip()
                if rv:
                    CLIENT_VERSION = rv
                vs = str(j.get("vercfg_sign") or "").strip()
                if vs:
                    _VERCFG_SIGNS[reg] = vs
                u = str(j.get("server_url") or "").strip()
                if u:
                    u = u if u.endswith("/") else u + "/"
                    _VERCFG_CACHE[reg] = (now, u)
                    return u
        except Exception:
            continue
    fallback = login_host_for_region(reg)
    _VERCFG_CACHE[reg] = (now, fallback)
    return fallback

def _build_ob56_login_fields(open_id: str, access_token: str, platform=4, region: str = "BD") -> dict:
    reg = str(region or "BD").upper()
    lang = REGION_LANG.get(reg, "en")
    plat_str = str(platform or "4")
    plat_int = int(plat_str) if plat_str.isdigit() else 4
    ip_pool = REGIONAL_IPS.get(reg, REGIONAL_IPS["BD"])
    oid_seed = sum(ord(c) for c in str(open_id or "0"))
    client_ip = ip_pool[oid_seed % len(ip_pool)]
    dev_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"jxe_{open_id}"))

    fields = {
        3: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        4: "free fire",
        5: 1 if plat_str in ("1", "4") else plat_int,
        7: CLIENT_VERSION,
        8: "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
        9: "Handheld",
        10: "airtel",
        11: "CarrierDataNetwork",
        12: 1672,
        13: 750,
        14: "338",
        15: "ARMv7 VFPv3 NEON | 2002 | 8",
        16: 3702,
        17: "Mali-G52",
        18: "OpenGL ES 3.2 v1.r38p1-01bet0-mbs2v41_0.6d20ec041e51b2f2d25dfc265586ebe8",
        19: f"Google|{dev_uuid}",
        20: client_ip,
        21: lang,
        22: str(open_id),
        23: plat_str,
        24: "Handheld",
        25: "samsung SM-E135F",
        26: reg,
        29: str(access_token),
        30: 1,
        41: "airtel",
        42: "Cellular",
        57: "7428b253defc164018c604a1ebbfebdf",
        60: 52037,
        61: 5355,
        62: 3723,
        63: 3,
        64: 5483,
        65: 52037,
        66: 5483,
        67: 52037,
        73: 1,
        74: "/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/lib/arm64",
        76: 1,
        77: "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/base.apk",
        78: 3,
        79: 2,
        81: "64",
        83: CLIENT_VERSION_CODE,
        86: "OpenGLES2",
        87: 8191,
        88: plat_int,
        90: "Khulna",
        91: "D",
        92: 9000 + (oid_seed % 9000),
        93: "android",
        94: "KqsHT3Yeqo3RLRl8efNiL3aL/1SHwlSrtK0DwNAqdkNBQz70TeVy+icaIwuR3UK4b65Uf3IG5xBFEv0uu+jQZI+rOYCmNCsXjJT4QcZaYgoaaUGG",
        95: 111107,
        96: '{"cur_rate":null,"support_etc2":false}',
        97: 1,
        98: 1,
        99: plat_str,
        100: plat_str,
        102: REAL_OB56_102,
        103: 1,
        104: 53792,
        105: 1,
        106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",
        107: _VERCFG_SIGNS.get(reg, "1.ca0297f5195a4bdf"),
        108: REAL_OB56_108,
    }
    if reg == "IND":
        fields.update({
            57: "dd9d4c174e0472d34b7fd34bd5924bc9",
            73: 3,
            74: "/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/lib/arm64",
            76: 3,
            77: "dd9d4c174e0472d34b7fd34bd5924bc9|/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/base.apk",
            90: "Mumbai",
            91: "A",
            106: "https://dl-tata.freefireind.in/live/ABHotUpdates/|https://core-tata.freefireind.in/live/ABHotUpdates/|dff941d41e6e3a9e76f05ed71fdc8d87",
        })
    return fields

def _build_major_login_payload(open_id: str, access_token: str, platform=4, region: str = "BD") -> bytes:
    return _build_payload(_build_ob56_login_fields(open_id, access_token, platform=platform, region=region))

# ============================================================
#  Guest OAuth
# ============================================================
OAUTH_HEADERS = {
    "Host": "100067.connect.garena.com",
    "Accept": "application/json",
    "Accept-Encoding": "gzip",
    "Connection": "Keep-Alive",
    "Content-Type": "application/json; charset=utf-8",
    "User-Agent": f"GarenaMSDK/4.0.44(samsung SM-E135F;Android 14;bn;BD;app {CLIENT_VERSION} {CLIENT_VERSION_CODE};)",
}
OAUTH_LEGACY_HEADERS = {
    "User-Agent": "GarenaMSDK/5.5.0P1(SM-G998B;Android 13;en-US;USA;)",
    "Content-Type": "application/x-www-form-urlencoded",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "close",
}
OAUTH_PAYLOAD = {
    "response_type": "token",
    "client_type": "2",
    "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
    "client_id": "100067",
}

def guest_login(uid, password):
    uid_clean = str(uid or "").strip()
    pass_clean = str(password or "").strip()
    body = {
        "uid": int(uid_clean) if uid_clean.isdigit() else uid_clean,
        "password": pass_clean,
        "client_id": 100067,
        "client_secret": OAUTH_PAYLOAD["client_secret"],
        "client_type": 2,
        "response_type": "token",
    }
    v2_err = None
    try:
        r = session.post(
            URL_TOKEN_GRANT,
            json=body, headers=OAUTH_HEADERS, verify=False, timeout=12,
        )
        if r.status_code == 200:
            j = r.json() or {}
            data = j.get("data") if isinstance(j.get("data"), dict) else j
            open_id = str(data.get("open_id") or "").strip()
            access_token = str(data.get("access_token") or "").strip()
            platform = int(data.get("platform") or 4)
            if open_id and access_token:
                return open_id, access_token, platform, None
            v2_err = f"OAuth error: {j.get('error') or j.get('msg') or list(j.keys())}"
        else:
            v2_err = f"OAuth HTTP {r.status_code}: {r.text[:200]}"
    except Exception as e:
        v2_err = f"OAuth request error: {e}"

    # Legacy OAuth fallback
    payload = OAUTH_PAYLOAD.copy()
    payload["uid"] = uid_clean
    payload["password"] = pass_clean
    try:
        r = session.post(
            URL_TOKEN_GRANT_LEGACY,
            data=payload, headers=OAUTH_LEGACY_HEADERS, verify=False, timeout=10,
        )
        if r.status_code == 200:
            j = r.json() or {}
            open_id = str(j.get("open_id") or "").strip()
            access_token = str(j.get("access_token") or "").strip()
            platform = int(j.get("platform") or 4)
            if open_id and access_token:
                return open_id, access_token, platform, None
    except Exception:
        pass
    return None, None, 4, (v2_err or "OAuth failed")

# ============================================================
#  MajorLogin
# ============================================================
MAJORLOGIN_HEADERS = {
    "User-Agent": f"UnityPlayer/{UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    "Accept": "*/*",
    "Accept-Encoding": "deflate, gzip",
    "X-GA": "v1 1",
    "ReleaseVersion": OB,
    "Content-Type": "application/x-www-form-urlencoded",
    "X-Unity-Version": UNITY_VERSION,
}

def _extract_majorlogin_ban(content: bytes):
    for off in (0, 64):
        if off >= len(content):
            continue
        try:
            d = _decode_protobuf(content[off:])
            f13 = d.get(13)
            if isinstance(f13, dict):
                reason = f13.get(4)
                if isinstance(reason, bytes):
                    reason = reason.decode("utf-8", errors="replace").strip()
                return str(reason or "Account suspended/restricted")
        except Exception:
            continue
    return None

def _parse_major_login_response(content: bytes):
    for off in [0, 64] + list(range(min(128, len(content)))):
        try:
            d = _decode_protobuf(content[off:])
            tok = d.get(8)
            if isinstance(tok, bytes):
                tok = tok.decode("utf-8", errors="replace")
            if isinstance(tok, str) and "." in tok:
                return d, tok
        except Exception:
            continue
    return None, None

def major_login(open_id, access_token, platform=4, region="BD"):
    if not access_token or not access_token.strip():
        return None, "Missing access_token for MajorLogin"

    reg = str(region or "BD").upper()
    login_base = _fetch_vercfg(reg).rstrip("/")
    host = urlparse(login_base).hostname or "loginbp.ppmainecoonghj.com"

    fields = _build_ob56_login_fields(open_id, access_token.strip(), platform=platform, region=reg)
    encrypted = _aes_encrypt(_build_payload(fields))

    gl_fields = dict(fields)
    gl_fields[99] = "0"
    gl_fields[103] = 1
    gl_encrypted = _aes_encrypt(_build_payload(gl_fields))

    headers = MAJORLOGIN_HEADERS.copy()
    headers["Host"] = host
    headers["X-GA-SV"] = str(int(time.time()))
    url = f"{login_base}/MajorLogin"

    last_err = ""
    for attempt in range(3):
        try:
            r = session.post(url, data=encrypted, headers=headers, verify=False, timeout=15)
            if r.status_code == 200:
                decoded, token = _parse_major_login_response(r.content)
                if decoded and token:
                    client_url = decoded.get(10)
                    if isinstance(client_url, bytes):
                        client_url = client_url.decode("utf-8", errors="replace")
                    if not client_url:
                        try:
                            cr_headers = headers.copy()
                            cr_headers["Authorization"] = f"Bearer {token}"
                            cr_headers["X-GA-SV"] = str(int(time.time()))
                            session.post(
                                f"{login_base}/ChooseRegion",
                                data=_aes_encrypt(_build_payload({1: reg})),
                                headers=cr_headers, verify=False, timeout=10,
                            )
                            r2 = session.post(url, data=encrypted, headers=headers, verify=False, timeout=15)
                            if r2.status_code == 200:
                                decoded2, token2 = _parse_major_login_response(r2.content)
                                if decoded2 and token2:
                                    decoded, token = decoded2, token2
                                    client_url = decoded.get(10)
                                    if isinstance(client_url, bytes):
                                        client_url = client_url.decode("utf-8", errors="replace")
                        except Exception:
                            pass

                    eff_reg = decoded.get(2) or decoded.get(7) or ""
                    if isinstance(eff_reg, bytes):
                        eff_reg = eff_reg.decode("utf-8", errors="replace")
                    eff_reg = str(eff_reg).upper()
                    if len(eff_reg) not in (2, 3):
                        eff_reg = reg
                    eff_srv = normalize_region_url(client_url, eff_reg)

                    # Initialize full session via GetLoginData
                    try:
                        g_host = urlparse(eff_srv).hostname or "clientbp.ppmainecoonghj.com"
                        gl_headers = _game_headers(token, g_host)
                        session.post(
                            f"{eff_srv}/GetLoginData",
                            data=gl_encrypted, headers=gl_headers, verify=False, timeout=10,
                        )
                    except Exception:
                        pass

                    return {"jwt": token, "client_url": eff_srv, "region": eff_reg}, None
                ban_msg = _extract_majorlogin_ban(r.content)
                if ban_msg:
                    return None, f"Account banned/restricted: {ban_msg}"
                last_err = "Field 8 (JWT) missing in response"
            else:
                last_err = f"HTTP {r.status_code}: {r.content[:150]!r}"
        except requests.RequestException as e:
            last_err = f"Request error: {e}"
        print(f"[!] MajorLogin attempt {attempt + 1} failed: {last_err}")
        time.sleep(1)

    return None, f"MajorLogin failed after 3 attempts: {last_err}"

# ============================================================
#  Legacy decode_jwt (kept for compatibility)
# ============================================================
def decode_jwt(token):
    decoded = _decode_jwt_payload(token)
    if not decoded:
        return None, None, None
    return (
        str(decoded.get("account_id")) if decoded.get("account_id") is not None else None,
        decoded.get("nickname"),
        decoded.get("lock_region"),
    )

# ============================================================
#  Full UID/pass login chain
# ============================================================
def full_login(uid, password, region="BD"):
    open_id, access_token, platform, err = guest_login(uid, password)
    if err:
        return None, None, f"Guest login failed: {err}"
    ml, err = major_login(open_id, access_token, platform=platform, region=region)
    if err:
        return None, None, f"MajorLogin failed: {err}"
    return ml["jwt"], ml.get("client_url"), None

def get_jwt_from_access_token(access_token, open_id=None, region="BD"):
    if open_id:
        ml, err = major_login(open_id, access_token, region=region)
        if err:
            return None, None, None, None, None, err
        uid, name, jwt_reg, err2 = _analyze_jwt(ml["jwt"], verify_sig_md5=False)
        if err2:
            return None, None, None, None, None, f"MajorLogin returned unusable JWT: {err2}"
        return ml["jwt"], uid, name, jwt_reg or ml.get("region"), ml.get("client_url"), None

    url = f"https://rizerxaccessjwt.vercel.app/rizer?access_token={access_token}"
    try:
        r = session.get(url, timeout=15)
        data = r.json()
        if data.get("success") and "jwt" in data:
            jwt_token = data["jwt"]
            uid, name, jwt_reg, err = _analyze_jwt(jwt_token, verify_sig_md5=True)
            if err:
                return None, None, None, None, None, f"External JWT rejected: {err}"
            return jwt_token, uid, name, jwt_reg, None, None
        return None, None, None, None, None, f"External API: {data}"
    except Exception as e:
        return None, None, None, None, None, f"External API error: {e}"

# ============================================================
#  Login resolver — prefers fresh JWT sources
# ============================================================
def resolve_login(jwt_token=None, uid=None, password=None, access_token=None, open_id=None, region="BD"):
    if uid and password:
        jwt_token, client_url, err = full_login(uid, password, region=region)
        if not jwt_token:
            return None, None, None, None, None, err
        u, n, r, err2 = _analyze_jwt(jwt_token, verify_sig_md5=False)
        if err2:
            return None, None, None, None, None, f"Fresh JWT invalid: {err2}"
        return jwt_token, u, n, r or region, client_url, "UID_PASS"

    if access_token:
        tok, u, n, r, client_url, err = get_jwt_from_access_token(access_token, open_id, region=region)
        if tok:
            return tok, u, n, r or region, client_url, "ACCESS_TOKEN"
        return None, None, None, None, None, err or "Access token conversion failed"

    if jwt_token:
        u, n, r, err = _analyze_jwt(jwt_token, verify_sig_md5=True)
        if err:
            return None, None, None, None, None, err
        return jwt_token, u, n, r or region, None, "JWT"

    return None, None, None, None, None, "No login credentials provided"

# ============================================================
#  Clan actions (OB56)
# ============================================================
def _server(region, server_url=None):
    return normalize_region_url(server_url, region)

def _game_headers(jwt_token, host=None):
    h = GAME_HEADERS.copy()
    if host:
        h["Host"] = host
    h["Authorization"] = f"Bearer {jwt_token}"
    h["X-GA-SV"] = str(int(time.time()))
    return h

def request_clan(jwt_token, clan_id, region, server_url=None):
    base_url = _server(region, server_url)
    host = urlparse(base_url).hostname or "clientbp.ppmainecoonghj.com"
    payload = _aes_encrypt(_build_payload({1: int(clan_id), 2: 1}))
    r = session.post(
        f"{base_url}/RequestJoinClan",
        headers=_game_headers(jwt_token, host), data=payload,
        verify=False, timeout=15,
    )
    return r.status_code, r.text

def quit_clan(jwt_token, clan_id, region, server_url=None):
    base_url = _server(region, server_url)
    host = urlparse(base_url).hostname or "clientbp.ppmainecoonghj.com"
    payload = _aes_encrypt(_build_payload({1: int(clan_id)}))
    r = session.post(
        f"{base_url}/QuitClan",
        headers=_game_headers(jwt_token, host), data=payload,
        verify=False, timeout=15,
    )
    return r.status_code, r.text

# ============================================================
#  Dashboard HTML — default mode now "uidpass"
# ============================================================
DASHBOARD_HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#09090b">
<title>JXE Guild Control</title>
<style>
:root{
  --bg:#09090b;
  --surface:#111114;
  --surface-2:#18181c;
  --surface-3:#202026;
  --border:#27272a;
  --border-strong:#3f3f46;
  --text:#fafafa;
  --text-2:#a1a1aa;
  --text-3:#71717a;
  --accent:#2563eb;
  --accent-hover:#3b82f6;
  --accent-soft:rgba(37,99,235,.14);
  --success:#10b981;
  --success-soft:rgba(16,185,129,.12);
  --danger:#ef4444;
  --danger-soft:rgba(239,68,68,.12);
  --warn:#f59e0b;
  --warn-soft:rgba(245,158,11,.10);
  --radius:12px;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth;-webkit-font-smoothing:antialiased}
body{
  margin:0;
  background:var(--bg);
  color:var(--text);
  font:14px/1.55 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  min-height:100vh;
}
button,input,select{font:inherit;color:inherit}
button{cursor:pointer}
.topbar{
  position:sticky;top:0;z-index:20;
  background:rgba(9,9,11,.85);
  backdrop-filter:blur(12px);
  border-bottom:1px solid var(--border);
}
.topbar-inner{
  max-width:1180px;margin:0 auto;padding:14px 24px;
  display:flex;align-items:center;justify-content:space-between;gap:16px;
}
.brand{display:flex;align-items:center;gap:12px}
.brand-mark{
  width:34px;height:34px;border-radius:9px;
  background:var(--accent);color:#fff;
  display:grid;place-items:center;font-weight:700;font-size:13px;letter-spacing:.04em;
}
.brand-title{font-size:15px;font-weight:600;letter-spacing:-.01em}
.brand-sub{font-size:12px;color:var(--text-3)}
.top-meta{display:flex;align-items:center;gap:10px}
.badge{
  display:inline-flex;align-items:center;gap:7px;
  padding:5px 10px;border-radius:999px;font-size:12px;font-weight:500;
  background:var(--surface-2);border:1px solid var(--border);color:var(--text-2);
}
.badge-online{background:var(--success-soft);border-color:rgba(16,185,129,.28);color:#6ee7b7}
.dot{width:7px;height:7px;border-radius:50%;background:var(--success)}
.container{max-width:1180px;margin:0 auto;padding:28px 24px 48px}
.page-head{
  display:flex;align-items:flex-end;justify-content:space-between;gap:16px;
  margin-bottom:24px;padding-bottom:20px;border-bottom:1px solid var(--border);
}
.page-head h1{margin:0;font-size:22px;font-weight:600;letter-spacing:-.02em}
.page-head p{margin:4px 0 0;color:var(--text-2);font-size:13px}
.workspace{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:20px;align-items:start}
.panel{
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:var(--radius);
  padding:22px;
}
.panel + .panel{margin-top:20px}
.panel-head{
  display:flex;align-items:flex-start;justify-content:space-between;gap:12px;
  margin-bottom:18px;
}
.panel-title{margin:0;font-size:15px;font-weight:600;letter-spacing:-.01em}
.panel-desc{margin:3px 0 0;font-size:12px;color:var(--text-3)}
.tabs{
  display:grid;grid-template-columns:repeat(3,1fr);gap:4px;
  background:var(--bg);border:1px solid var(--border);
  padding:4px;border-radius:10px;margin-bottom:18px;
}
.tabs button{
  border:0;background:transparent;color:var(--text-2);
  padding:8px 10px;border-radius:7px;font-size:12.5px;font-weight:500;
  transition:background .15s,color .15s;
}
.tabs button:hover{color:var(--text)}
.tabs button.active{background:var(--surface-3);color:var(--text);box-shadow:inset 0 0 0 1px var(--border-strong)}
.field-row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.field{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}
.field label{font-size:12px;font-weight:500;color:var(--text-2)}
.input-wrap{position:relative;display:flex;align-items:center}
.field input,.field select{
  width:100%;height:40px;padding:0 12px;
  background:var(--bg);border:1px solid var(--border);border-radius:8px;
  color:var(--text);font-size:13.5px;outline:none;transition:border-color .15s,box-shadow .15s;
}
.input-wrap input{padding-right:58px}
.field input:focus,.field select:focus{
  border-color:var(--accent-hover);box-shadow:0 0 0 3px var(--accent-soft);
}
.field input::placeholder{color:var(--text-3)}
.toggle-vis{
  position:absolute;right:6px;border:0;background:transparent;color:var(--text-3);
  padding:4px 8px;border-radius:6px;font-size:11.5px;font-weight:500;
}
.toggle-vis:hover{color:var(--text);background:var(--surface-2)}
.hint{font-size:12px;color:var(--text-3);margin:2px 0 16px;line-height:1.45}
.actions{display:grid;grid-template-columns:1fr 1fr auto;gap:10px;margin-top:6px}
.btn{
  height:40px;padding:0 16px;border-radius:8px;border:1px solid transparent;
  font-size:13px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;
  transition:background .15s,border-color .15s,opacity .15s;
}
.btn:disabled{opacity:.55;cursor:not-allowed}
.btn-primary{background:var(--accent);color:#fff}
.btn-primary:hover:not(:disabled){background:var(--accent-hover)}
.btn-danger{background:var(--danger-soft);border-color:rgba(239,68,68,.32);color:#fca5a5}
.btn-danger:hover:not(:disabled){background:rgba(239,68,68,.20);border-color:rgba(239,68,68,.5)}
.btn-ghost{background:var(--surface-2);border-color:var(--border);color:var(--text-2);padding:0 12px;font-weight:500}
.btn-ghost:hover:not(:disabled){color:var(--text);border-color:var(--border-strong)}
.btn-sm{height:30px;padding:0 10px;font-size:12px;border-radius:7px}
.notice{
  margin-top:16px;padding:11px 13px;border-radius:8px;font-size:12px;line-height:1.45;
  background:var(--surface-2);border:1px solid var(--border);color:var(--text-2);
}
.notice b{color:var(--text);font-weight:600}
.notice-warn{background:var(--warn-soft);border-color:rgba(245,158,11,.28);color:#fcd34d}
.notice-warn b{color:#fde68a}
.result-bar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px}
.status-chip{
  display:inline-flex;align-items:center;gap:7px;font-size:12px;font-weight:600;
  padding:4px 10px;border-radius:999px;background:var(--surface-2);border:1px solid var(--border);color:var(--text-2);
}
.status-chip.ok{background:var(--success-soft);border-color:rgba(16,185,129,.3);color:#6ee7b7}
.status-chip.err{background:var(--danger-soft);border-color:rgba(239,68,68,.3);color:#fca5a5}
.result-box{
  min-height:190px;max-height:380px;overflow:auto;
  background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:14px;
}
.empty-state{
  min-height:156px;display:grid;place-items:center;text-align:center;
  color:var(--text-3);font-size:12.5px;
}
.spinner{
  width:20px;height:20px;margin:0 auto 10px;border-radius:50%;
  border:2px solid var(--border);border-top-color:var(--accent-hover);
  animation:spin .75s linear infinite;
}
@keyframes spin{to{transform:rotate(360deg)}}
pre{
  margin:0;white-space:pre-wrap;overflow-wrap:anywhere;
  font:12px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;color:#d4d4d8;
}
.endpoint-list{display:grid;gap:10px}
.ep-item{
  padding:11px 12px;background:var(--bg);border:1px solid var(--border);border-radius:8px;
}
.ep-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:5px}
.ep-name{font-size:12.5px;font-weight:600;color:var(--text)}
.ep-method{
  font:600 10.5px ui-monospace,monospace;padding:2px 6px;border-radius:5px;
  background:var(--accent-soft);color:#93c5fd;
}
.ep-code{
  font:11.5px/1.45 ui-monospace,SFMono-Regular,Consolas,monospace;
  color:var(--text-2);overflow-wrap:anywhere;
}
.footer{
  margin-top:28px;padding-top:16px;border-top:1px solid var(--border);
  display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;
  color:var(--text-3);font-size:12px;
}
.hidden{display:none!important}
.toast{
  position:fixed;right:20px;bottom:20px;z-index:50;
  padding:10px 14px;border-radius:8px;font-size:12.5px;font-weight:500;
  background:var(--surface-2);border:1px solid var(--border-strong);color:var(--text);
  box-shadow:0 12px 32px rgba(0,0,0,.45);
}
@media(max-width:900px){.workspace{grid-template-columns:1fr}}
@media(max-width:560px){
  .topbar-inner,.container{padding-left:16px;padding-right:16px}
  .field-row{grid-template-columns:1fr}
  .actions{grid-template-columns:1fr}
  .page-head{flex-direction:column;align-items:flex-start}
}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <div class="brand-mark">JX</div>
      <div>
        <div class="brand-title">JXE Guild Control</div>
        <div class="brand-sub">Free Fire Clan Management</div>
      </div>
    </div>
    <div class="top-meta">
      <span class="badge">{{ version }}</span>
      <span class="badge badge-online"><span class="dot"></span>Operational</span>
    </div>
  </div>
</header>

<main class="container">
  <div class="page-head">
    <div>
      <h1>Guild Operations</h1>
      <p>Authenticate with UID and password, access token, or a freshly signed JWT to send or leave a guild request.</p>
    </div>
  </div>

  <section class="workspace">
    <div class="panel">
      <div class="panel-head">
        <div>
          <h2 class="panel-title">Dispatch Action</h2>
          <p class="panel-desc">Select an authentication method and target guild ID.</p>
        </div>
      </div>

      <div class="tabs" role="tablist" aria-label="Authentication method">
        <button class="active" type="button" data-mode="uidpass">UID &amp; Password</button>
        <button type="button" data-mode="access">Access Token</button>
        <button type="button" data-mode="jwt">JWT Token</button>
      </div>

      <form id="actionForm">
        <div class="field-row">
          <div class="field">
            <label for="clan_id">Guild / Clan ID</label>
            <input id="clan_id" name="clan_id" inputmode="numeric" placeholder="e.g. 3106287371" required>
          </div>
          <div class="field">
            <label for="region">Region</label>
            <select id="region" name="region">
              <option value="BD">Bangladesh (BD)</option>
              <option value="IND">India (IND)</option>
              <option value="ME">Middle East (ME)</option>
              <option value="PK">Pakistan (PK)</option>
              <option value="SG">Singapore (SG)</option>
              <option value="ID">Indonesia (ID)</option>
              <option value="TH">Thailand (TH)</option>
              <option value="VN">Vietnam (VN)</option>
              <option value="BR">Brazil (BR)</option>
              <option value="NA">North America (NA)</option>
              <option value="RU">Russia (RU)</option>
            </select>
          </div>
        </div>

        <div id="uidpassFields">
          <div class="field">
            <label for="uid">Account UID</label>
            <input id="uid" name="uid" inputmode="numeric" autocomplete="off" placeholder="Enter guest account UID">
          </div>
          <div class="field">
            <label for="password">Password</label>
            <div class="input-wrap">
              <input id="password" name="password" type="password" autocomplete="off" placeholder="Enter account password">
              <button class="toggle-vis" type="button" data-toggle="password">Show</button>
            </div>
          </div>
        </div>

        <div id="accessFields" class="hidden">
          <div class="field">
            <label for="access_token">Access Token</label>
            <div class="input-wrap">
              <input id="access_token" name="access_token" type="password" autocomplete="off" placeholder="Paste OAuth access token">
              <button class="toggle-vis" type="button" data-toggle="access_token">Show</button>
            </div>
          </div>
          <div class="field">
            <label for="open_id">Open ID</label>
            <input id="open_id" name="open_id" autocomplete="off" placeholder="Recommended for direct MajorLogin">
          </div>
        </div>

        <div id="jwtFields" class="hidden">
          <div class="field">
            <label for="jwt">JWT Token</label>
            <div class="input-wrap">
              <input id="jwt" name="jwt" type="password" autocomplete="off" placeholder="Paste signed OB56 JWT">
              <button class="toggle-vis" type="button" data-toggle="jwt">Show</button>
            </div>
          </div>
        </div>

        <div id="modeHint" class="hint">Authenticates via Guest OAuth and MajorLogin to mint a fresh signed JWT before sending the clan request.</div>

        <div class="actions">
          <button class="btn btn-primary" type="submit" data-action="join">Join Guild</button>
          <button class="btn btn-danger" type="submit" data-action="quit">Leave Guild</button>
          <button class="btn btn-ghost" type="button" id="resetForm" title="Clear credentials">Reset</button>
        </div>

        <div id="jwtWarn" class="notice notice-warn hidden">
          <b>JWT validation notice:</b> Pasted tokens must be freshly minted via OB56 MajorLogin. Stale or third-party tokens may return <code>401 signature is invalid</code>.
        </div>

        <div class="notice">
          <b>Session policy:</b> Credentials are forwarded only on submission and are not persisted by this interface.
        </div>
      </form>
    </div>

    <div>
      <div class="panel">
        <div class="panel-head">
          <div>
            <h2 class="panel-title">Execution Result</h2>
            <p class="panel-desc">Live response payload from the backend.</p>
          </div>
          <div style="display:flex;gap:6px">
            <button class="btn btn-ghost btn-sm" type="button" id="copyResult">Copy</button>
            <button class="btn btn-ghost btn-sm" type="button" id="clearResult">Clear</button>
          </div>
        </div>
        <div id="resultStatus" class="result-bar hidden">
          <span id="statusChip" class="status-chip"></span>
          <span id="statusHttp" style="font-size:12px;color:var(--text-3)"></span>
        </div>
        <div id="result" class="result-box">
          <div class="empty-state">Submit an action to inspect the response JSON.</div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div>
            <h2 class="panel-title">API Endpoints</h2>
            <p class="panel-desc">Direct HTTP routes for automation.</p>
          </div>
        </div>
        <div class="endpoint-list">
          <div class="ep-item">
            <div class="ep-top"><span class="ep-name">Join Guild (UID + Password / JWT)</span><span class="ep-method">GET / POST</span></div>
            <div class="ep-code">/request_clan?clan_id=ID&amp;uid=UID&amp;pass=PASS&amp;region=BD</div>
          </div>
          <div class="ep-item">
            <div class="ep-top"><span class="ep-name">Leave Guild (UID + Password / JWT)</span><span class="ep-method">GET / POST</span></div>
            <div class="ep-code">/quit_clan?clan_id=ID&amp;uid=UID&amp;pass=PASS&amp;region=BD</div>
          </div>
          <div class="ep-item">
            <div class="ep-top"><span class="ep-name">Join / Leave via Access Token</span><span class="ep-method">GET / POST</span></div>
            <div class="ep-code">/request_clan_access?clan_id=ID&amp;access_token=TOK&amp;open_id=OID</div>
          </div>
          <div class="ep-item">
            <div class="ep-top"><span class="ep-name">Inspect JWT &amp; API Info</span><span class="ep-method">GET</span></div>
            <div class="ep-code">/test_jwt?jwt=JWT &nbsp;|&nbsp; /api-info</div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <footer class="footer">
    <span>JXE Guild Control · {{ version }}</span>
    <span>OB56 Protocol Interface</span>
  </footer>
</main>

<div id="toast" class="toast hidden" role="status"></div>
<script>
let mode='uidpass', action='join', lastRawJson='';
const $=id=>document.getElementById(id);
const HINTS={
  uidpass:'Authenticates via Guest OAuth and MajorLogin to mint a fresh signed JWT before sending the clan request.',
  access:'Exchanges access_token + open_id directly with MajorLogin. Supplying open_id is strongly recommended.',
  jwt:'Uses an existing OB56 JWT directly without performing a new login handshake.'
};

document.querySelectorAll('[data-mode]').forEach(btn=>btn.addEventListener('click',()=>{
  mode=btn.dataset.mode;
  document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b===btn));
  $('jwtFields').classList.toggle('hidden',mode!=='jwt');
  $('accessFields').classList.toggle('hidden',mode!=='access');
  $('uidpassFields').classList.toggle('hidden',mode!=='uidpass');
  $('modeHint').textContent=HINTS[mode]||'';
  $('jwtWarn').classList.toggle('hidden',mode!=='jwt');
}));

document.querySelectorAll('[data-toggle]').forEach(btn=>btn.addEventListener('click',()=>{
  const inp=$(btn.dataset.toggle);
  if(!inp) return;
  const show=inp.type==='password';
  inp.type=show?'text':'password';
  btn.textContent=show?'Hide':'Show';
}));

document.querySelectorAll('[data-action]').forEach(btn=>btn.addEventListener('click',()=>action=btn.dataset.action));

function toast(msg){
  const t=$('toast');
  t.textContent=msg;t.classList.remove('hidden');
  clearTimeout(window.__toastTimer);
  window.__toastTimer=setTimeout(()=>t.classList.add('hidden'),2800);
}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

$('clearResult').addEventListener('click',()=>{
  lastRawJson='';
  $('resultStatus').classList.add('hidden');
  $('result').innerHTML='<div class="empty-state">Result cleared.</div>';
});

$('copyResult').addEventListener('click',async()=>{
  if(!lastRawJson){toast('Nothing to copy yet.');return;}
  try{await navigator.clipboard.writeText(lastRawJson);toast('Response copied to clipboard.');}
  catch{toast('Copy failed.');}
});

$('resetForm').addEventListener('click',()=>{
  ['uid','password','access_token','open_id','jwt'].forEach(id=>$(id).value='');
  toast('Credential fields cleared.');
});

$('actionForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const btns=[...document.querySelectorAll('[data-action]')];
  if(e.submitter && e.submitter.dataset && e.submitter.dataset.action){
    action=e.submitter.dataset.action;
  }
  const payload={action,mode,clan_id:$('clan_id').value.trim(),region:$('region').value};
  if(mode==='jwt') payload.jwt=$('jwt').value.trim();
  if(mode==='access'){
    payload.access_token=$('access_token').value.trim();
    const oi=$('open_id').value.trim();
    if(oi) payload.open_id=oi;
  }
  if(mode==='uidpass'){
    payload.uid=$('uid').value.trim();
    payload.password=$('password').value.trim();
  }
  const credential=mode==='jwt'?payload.jwt:mode==='access'?payload.access_token:(payload.uid&&payload.password);
  if(!payload.clan_id||!credential){toast('Please fill in all required fields.');return;}

  btns.forEach(b=>b.disabled=true);
  $('resultStatus').classList.add('hidden');
  $('result').innerHTML='<div class="empty-state"><div><div class="spinner"></div>Executing request...</div></div>';
  try{
    const r=await fetch('/dashboard/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data=await r.json();
    const ok=Boolean(data.success);
    lastRawJson=JSON.stringify(data,null,2);
    $('resultStatus').classList.remove('hidden');
    $('statusChip').className='status-chip '+(ok?'ok':'err');
    $('statusChip').textContent=ok?'Success':'Failed';
    $('statusHttp').textContent=data.http_status?('HTTP '+data.http_status):'';
    $('result').innerHTML='<pre>'+esc(lastRawJson)+'</pre>';
    toast(ok?'Action completed successfully.':'Request returned an error.');
  }catch(err){
    lastRawJson='';
    $('resultStatus').classList.remove('hidden');
    $('statusChip').className='status-chip err';
    $('statusChip').textContent='Network Error';
    $('statusHttp').textContent='';
    $('result').innerHTML='<pre>'+esc(err.message||'Unable to reach server')+'</pre>';
    toast('Request failed.');
  }finally{
    btns.forEach(b=>b.disabled=false);
  }
});
</script>
</body>
</html>
"""

# ============================================================
#  Routes
# ============================================================
@app.route("/")
def home():
    return render_template_string(DASHBOARD_HTML, version=API_INFO["version"])

@app.route("/api-info")
def api_info():
    data = OrderedDict()
    data["success"] = True
    data["message"] = "Free Fire Clan API"
    data["developer"] = API_INFO["developer"]
    data["telegram"] = API_INFO["telegram"]
    data["version"] = API_INFO["version"]
    data["examples"] = {
        "request_clan_uidpass": "/request_clan?clan_id=123&uid=123&pass=PASS",
        "request_clan_jwt": "/request_clan?clan_id=123&jwt=JWT",
        "request_clan_accesstoken_openid": "/request_clan_access?clan_id=123&access_token=TOKEN&open_id=OPENID",
        "quit_clan_uidpass": "/quit_clan?clan_id=123&uid=123&pass=PASS",
        "quit_clan_jwt": "/quit_clan?clan_id=123&jwt=JWT",
        "quit_clan_accesstoken_openid": "/quit_clan_access?clan_id=123&access_token=TOKEN&open_id=OPENID",
        "test_jwt": "/test_jwt?jwt=JWT",
    }
    return Response(json.dumps(data, indent=2), mimetype="application/json")

@app.route("/test_jwt")
def test_jwt():
    token = request.args.get("jwt", "").strip()
    if not token:
        return jsonify({"success": False, "error": "jwt required"})
    u, n, r, err = _analyze_jwt(token)
    if err:
        return jsonify({"success": False, "error": err})
    return jsonify({
        "success": True, "uid": u, "name": n, "region": r,
        "expected_signature_md5": VALID_SIGNATURE_MD5,
        "expected_release_version": OB,
    })

@app.route("/dashboard/action", methods=["POST"])
def dashboard_action():
    data = request.get_json(silent=True) or {}
    action = str(data.get("action", "")).lower()
    mode = str(data.get("mode", "")).lower()
    clan_id = str(data.get("clan_id", "")).strip()
    region = str(data.get("region", "BD")).upper().strip()

    if action not in ("join", "quit"):
        return jsonify({"success": False, "error": "Invalid action"}), 400
    if not clan_id or not clan_id.isdigit():
        return jsonify({"success": False, "error": "A numeric clan_id is required"}), 400
    if region not in REGION_SERVER_MAP:
        return jsonify({"success": False, "error": "Unsupported region"}), 400

    if mode == "jwt":
        jwt_token = str(data.get("jwt", "")).strip()
        final_jwt, uid, name, token_region, client_url, method = resolve_login(
            jwt_token=jwt_token, region=region
        )
    elif mode == "access":
        access_token = str(data.get("access_token", "")).strip()
        open_id = str(data.get("open_id", "")).strip() or None
        final_jwt, uid, name, token_region, client_url, method = resolve_login(
            access_token=access_token, open_id=open_id, region=region
        )
    elif mode == "uidpass":
        uid_input = str(data.get("uid", "")).strip()
        password = str(data.get("password", ""))
        final_jwt, uid, name, token_region, client_url, method = resolve_login(
            uid=uid_input, password=password, region=region
        )
    else:
        return jsonify({"success": False, "error": "Choose a supported login method"}), 400

    if not final_jwt:
        return jsonify({"success": False, "action": action, "error": method}), 400

    eff_region = token_region or region
    try:
        if action == "join":
            code, server_response = request_clan(final_jwt, clan_id, eff_region, server_url=client_url)
            action_label = "Join Clan"
        else:
            code, server_response = quit_clan(final_jwt, clan_id, eff_region, server_url=client_url)
            action_label = "Quit Clan"

        success = code == 200
        resp = {
            "success": success,
            "action": action_label,
            "clan_id": clan_id,
            "uid": uid,
            "name": name,
            "region": region,
            "login_method": mode.upper(),
            "developer": API_INFO["developer"],
            "telegram": API_INFO["telegram"],
            "api_version": API_INFO["version"],
            "http_status": code,
            "server_response": server_response,
        }
        if not success and code == 401 and "signature" in (server_response or "").lower():
            resp["diagnosis"] = (
                "The game server rejected the JWT's signature. This usually means "
                "the token was not minted by the current OB56 MajorLogin endpoint "
                "(e.g. it came from an external service, an older session, or a "
                "different client). Use UID+password or Access-token+open_id so "
                "this server generates a fresh signed JWT via MajorLogin."
            )
        return jsonify(resp)
    except requests.RequestException as exc:
        return jsonify({
            "success": False, "action": action,
            "error": "Game server request failed", "details": str(exc),
        }), 502
    except Exception:
        app.logger.exception("Dashboard action failed")
        return jsonify({
            "success": False, "action": action,
            "error": "Unexpected server error",
        }), 500

# --- Shared helper & API endpoints ---
def _req_params():
    j = request.get_json(silent=True)
    if isinstance(j, dict):
        return j
    return request.values

def _run_clan_endpoint(action_fn, action_label, use_access_only=False):
    p = _req_params()
    clan_id = str(p.get("clan_id") or "").strip()
    req_region = str(p.get("region") or "BD").upper().strip() or "BD"
    if not clan_id or not clan_id.isdigit():
        return jsonify({"success": False, "error": "Numeric clan_id required"}), 400

    if use_access_only:
        access_token = str(p.get("access_token") or "").strip()
        open_id = str(p.get("open_id") or "").strip() or None
        if not access_token:
            return jsonify({"success": False, "error": "access_token required"}), 400
        final_jwt, uid, name, region, client_url, method = resolve_login(
            access_token=access_token, open_id=open_id, region=req_region
        )
    else:
        jwt_token = str(p.get("jwt") or "").strip() or None
        uid_in = str(p.get("uid") or "").strip() or None
        pass_in = str(p.get("pass") or p.get("password") or "").strip() or None
        final_jwt, uid, name, region, client_url, method = resolve_login(
            jwt_token=jwt_token, uid=uid_in, password=pass_in, region=req_region
        )

    if not final_jwt:
        return jsonify({"success": False, "action": action_label, "error": method}), 400

    try:
        code, text = action_fn(final_jwt, clan_id, region, server_url=client_url)
    except requests.RequestException as exc:
        return jsonify({
            "success": False, "action": action_label,
            "error": "Game server request failed", "details": str(exc),
        }), 502

    return jsonify({
        "success": code == 200,
        "action": action_label,
        "clan_id": clan_id,
        "uid": uid, "name": name, "region": region,
        "login_method": method,
        "developer": API_INFO["developer"],
        "telegram": API_INFO["telegram"],
        "api_version": API_INFO["version"],
        "http_status": code,
        "server_response": text,
    })

@app.route("/request_clan", methods=["GET", "POST"])
def api_request():
    return _run_clan_endpoint(request_clan, "Join Clan", use_access_only=False)

@app.route("/quit_clan", methods=["GET", "POST"])
def api_quit():
    return _run_clan_endpoint(quit_clan, "Quit Clan", use_access_only=False)

@app.route("/request_clan_access", methods=["GET", "POST"])
def api_request_access():
    return _run_clan_endpoint(request_clan, "Join Clan", use_access_only=True)

@app.route("/quit_clan_access", methods=["GET", "POST"])
def api_quit_access():
    return _run_clan_endpoint(quit_clan, "Quit Clan", use_access_only=True)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)