"""JXE Emote Equip API (OB56)."""
import base64
import json
import os
import random
import struct
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from flask import Flask, Response, render_template_string, request

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
if hasattr(app, "json"):
    app.json.sort_keys = False

BRAND_NAME = "JXE (@Jahid_x_Empire)"
OWNER_HANDLE = "@Itz_Jahid_X"
OB_VERSION = "OB56"
CLIENT_VERSION = "1.135.3"
CLIENT_VERSION_CODE = "2019121489"
UNITY_VERSION = "2018.4.12f1"
UNITY_USER_AGENT = f"UnityPlayer/{UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"

CLIENT_ID = "100067"
CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
OAUTH_GRANT_URLS = (
    "https://100067.connect.garena.com/oauth/guest/token/grant",
    "https://auth.garena.com/oauth/guest/token/grant",
)
OAUTH_INSPECT_URLS = (
    "https://100067.connect.garena.com/oauth/token/inspect",
    "https://auth.garena.com/oauth/token/inspect",
)
VER_CONFIG_URL = (
    "https://version.ggwhitehawk.com/live/ver.php"
    "?version=1.135.1&lang=en&device=android&channel=android"
    "&appstore=googleplay&region=BD&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
)
DEFAULT_LOGIN_URL = "https://loginbp.ppmainecoonghj.com/"
DEFAULT_CDN_URL = "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/"
DEFAULT_AB_CDN_URL = "https://core-bs.ggpolarbear.com/live/ABHotUpdates/"
DEFAULT_VERCFG_SIGN = "1.d730388340c30660"

AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"

_OB53_KEY = b"Yg&tc%DEuh6%Zc^8"
_OB53_IV = b"6oyZDr22E3ychjM%"
_OB53_EMOTE_CT = bytes.fromhex("CAF683222A25C7BEFEB51F59544DB313")

_OB56_102 = bytes.fromhex(
    "4a521717585a5f0848530e170e58110d173a5d0508545c730914076a1507525b436b5a0162"
)
_OB56_108 = bytes.fromhex(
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

REGION_SERVER_MAP = {
    "BD": "https://clientbp.ppmainecoonghj.com",
    "IND": "https://clientbp.freefireind.in",
    "PK": "https://clientbp.ppmainecoonghj.com",
    "ME": "https://clientbp.ppmainecoonghj.com",
    "VN": "https://clientbp.ppmainecoonghj.com",
    "SG": "https://clientbp.ppmainecoonghj.com",
    "ID": "https://clientbp.ppmainecoonghj.com",
    "TH": "https://clientbp.ppmainecoonghj.com",
    "TW": "https://clientbp.ppmainecoonghj.com",
    "LK": "https://clientbp.ppmainecoonghj.com",
    "RU": "https://clientbp.ppmainecoonghj.com",
    "CIS": "https://clientbp.ppmainecoonghj.com",
    "EU": "https://clientbp.ppmainecoonghj.com",
    "EUROPE": "https://clientbp.ppmainecoonghj.com",
    "BR": "https://client.us.freefiremobile.com",
    "NA": "https://client.us.freefiremobile.com",
    "US": "https://client.us.freefiremobile.com",
    "SAC": "https://client.us.freefiremobile.com",
}

_REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18"],
    "SG": ["103.252.112.5", "118.189.15.22"],
    "ID": ["103.10.66.12", "180.252.88.19"],
    "ME": ["178.130.120.15", "82.167.12.33"],
    "BR": ["177.67.80.12", "187.115.44.90"],
    "US": ["172.56.21.44", "104.192.80.15"],
}
_BD_AREAS = [("Dhaka", "A"), ("Chittagong", "B"), ("Rajshahi", "C"), ("Sylhet", "E"), ("Khulna", "D")]
_VER_CACHE: Dict[str, Any] = {"ts": 0.0, "login_url": DEFAULT_LOGIN_URL, "rel": OB_VERSION}
_EMOTE_DATA_CACHE: Optional[bytes] = None


def _build_ob56_emote_payload() -> bytes:
    """Decrypt legacy OB53 ChooseEmote protobuf and re-encrypt under OB56 AES."""
    global _EMOTE_DATA_CACHE
    if _EMOTE_DATA_CACHE is not None:
        return _EMOTE_DATA_CACHE
    pt = unpad(AES.new(_OB53_KEY, AES.MODE_CBC, _OB53_IV).decrypt(_OB53_EMOTE_CT), AES.block_size)
    _EMOTE_DATA_CACHE = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(pt, AES.block_size))
    return _EMOTE_DATA_CACHE


def _unity_headers(host_hdr: str, jwt_token: str = "", release_version: str = OB_VERSION) -> Dict[str, str]:
    hdrs = {
        "Host": host_hdr,
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release_version or OB_VERSION,
        "User-Agent": UNITY_USER_AGENT,
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": UNITY_VERSION,
    }
    if jwt_token:
        hdrs["Authorization"] = f"Bearer {jwt_token}"
    return hdrs


def _pb_varint(n: int) -> bytes:
    n = int(n)
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _pb_encode(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        val = fields[fn] if fn in fields else fields.get(str(fn))
        if val is None:
            continue
        if isinstance(val, bool):
            val = int(val)
        if isinstance(val, int):
            buf.extend(_pb_varint((fn << 3) | 0))
            buf.extend(_pb_varint(val))
        elif isinstance(val, (bytes, bytearray)):
            raw = bytes(val)
            buf.extend(_pb_varint((fn << 3) | 2))
            buf.extend(_pb_varint(len(raw)))
            buf.extend(raw)
        elif isinstance(val, dict):
            sub = _pb_encode(val)
            buf.extend(_pb_varint((fn << 3) | 2))
            buf.extend(_pb_varint(len(sub)))
            buf.extend(sub)
        else:
            enc = str(val).encode("utf-8")
            buf.extend(_pb_varint((fn << 3) | 2))
            buf.extend(_pb_varint(len(enc)))
            buf.extend(enc)
    return bytes(buf)


def _decode_raw_fields(buf: bytes) -> Dict[int, Any]:
    """Decode top-level protobuf fields cleanly without corrupting binary/UTF-8 values."""
    out: Dict[int, Any] = {}
    pos, total = 0, len(buf)
    while pos < total:
        tag, shift = 0, 0
        while pos < total:
            b = buf[pos]
            pos += 1
            tag |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
            if shift > 64:
                return {}
        fn, wt = tag >> 3, tag & 7
        if fn <= 0:
            return {}
        if wt == 0:
            val, shift = 0, 0
            while pos < total:
                b = buf[pos]
                pos += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
                if shift > 64:
                    return {}
        elif wt == 2:
            ln, shift = 0, 0
            while pos < total:
                b = buf[pos]
                pos += 1
                ln |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
                if shift > 64:
                    return {}
            if pos + ln > total:
                return {}
            val = buf[pos : pos + ln]
            pos += ln
        elif wt == 1:
            if pos + 8 > total:
                return {}
            val = struct.unpack("<Q", buf[pos : pos + 8])[0]
            pos += 8
        elif wt == 5:
            if pos + 4 > total:
                return {}
            val = struct.unpack("<I", buf[pos : pos + 4])[0]
            pos += 4
        else:
            return {}
        out[fn] = val
    return out


def parse_protobuf_to_dict(data: bytes) -> Dict[str, Any]:
    raw = _decode_raw_fields(data)
    out: Dict[str, Any] = {}
    for k, v in raw.items():
        if isinstance(v, (bytes, bytearray)):
            b = bytes(v)
            try:
                txt = b.decode("utf-8")
                if all(32 <= ord(ch) < 127 or ch in "\t\n\r" for ch in txt):
                    out[str(k)] = txt
                    continue
            except Exception:
                pass
            nested = _decode_raw_fields(b)
            out[str(k)] = parse_protobuf_to_dict(b) if nested else b.hex()
        else:
            out[str(k)] = v
    return out


def encrypt_aes(data: bytes) -> bytes:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return cipher.encrypt(pad(data, AES.block_size))


def decrypt_aes(data: bytes) -> bytes:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return unpad(cipher.decrypt(data), AES.block_size)


def try_decrypt_body(body: bytes) -> bytes:
    if body and len(body) % 16 == 0:
        try:
            return decrypt_aes(body)
        except Exception:
            pass
    return body


def format_body_preview(body: bytes) -> str:
    if not body:
        return ""
    decrypted = try_decrypt_body(body)
    for candidate in ([decrypted, body] if decrypted != body else [body]):
        parsed = parse_protobuf_to_dict(candidate)
        if parsed:
            return json.dumps(parsed, indent=2, ensure_ascii=False)
        try:
            text = candidate.decode("utf-8")
            if all(32 <= ord(c) < 127 or c in "\t\n\r" for c in text):
                return text
        except Exception:
            pass
    return body.hex()


def _get_login_config() -> Tuple[str, str]:
    now = time.time()
    if (now - _VER_CACHE["ts"]) < 3600.0:
        return _VER_CACHE["login_url"], _VER_CACHE["rel"]
    try:
        r = requests.get(VER_CONFIG_URL, timeout=6, verify=False)
        if r.status_code == 200:
            j = r.json()
            _VER_CACHE["login_url"] = (j.get("server_url") or DEFAULT_LOGIN_URL).rstrip("/")
            _VER_CACHE["rel"] = j.get("latest_release_version") or OB_VERSION
            _VER_CACHE["ts"] = now
    except Exception:
        pass
    return _VER_CACHE["login_url"].rstrip("/"), _VER_CACHE["rel"]


def _normalize_server_url(url: Optional[str], region: str) -> str:
    reg = str(region or "BD").strip().upper()
    if reg == "EU":
        reg = "EUROPE"
    u = str(url or "").strip().rstrip("/")
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    if reg == "IND" and (not u or "client.ind.freefiremobile.com" in u or "ppmainecoonghj.com" in u):
        return REGION_SERVER_MAP["IND"]
    if reg in ("BR", "US", "NA", "SAC") and (not u or "ppmainecoonghj.com" in u):
        return REGION_SERVER_MAP[reg]
    return u or REGION_SERVER_MAP.get(reg, "https://clientbp.ppmainecoonghj.com")


def build_major_login_payload(open_id: str, access_token: str, platform_type: Any = 4, region: str = "BD") -> bytes:
    """Build OB56 MajorLogin protobuf payload matching verified SM-E135F mobile profile."""
    reg = str(region or "BD").upper()
    if reg == "EU":
        reg = "EUROPE"
    plat_str = str(platform_type or "4")
    plat_int = int(plat_str) if plat_str.isdigit() else 4
    dev_id = f"Google|{uuid.uuid5(uuid.NAMESPACE_DNS, f'jxe_emote_{open_id}')}"
    city_name, state_code = _BD_AREAS[abs(hash(dev_id)) % len(_BD_AREAS)]
    client_ip = random.choice(_REGIONAL_IPS.get(reg, _REGIONAL_IPS["BD"]))
    field_106 = f"{DEFAULT_CDN_URL}|{DEFAULT_AB_CDN_URL}|6a424c8e961f5b2ca2bb70259b5a2685"
    if reg == "IND":
        field_106 = "https://dl-tata.freefireind.in/live/ABHotUpdates/|https://core-tata.freefireind.in/live/ABHotUpdates/|dff941d41e6e3a9e76f05ed71fdc8d87"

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
        19: dev_id,
        20: client_ip,
        21: "en",
        22: str(open_id),
        23: plat_str,
        24: "Handheld",
        25: "samsung SM-E135F",
        26: reg,
        29: str(access_token),
        30: 1,
        41: "airtel",
        42: "Cellular",
        57: "dd9d4c174e0472d34b7fd34bd5924bc9" if reg == "IND" else "7428b253defc164018c604a1ebbfebdf",
        60: 52037,
        61: 5355,
        62: 3723,
        63: 3,
        64: 5483,
        65: 52037,
        66: 5483,
        67: 52037,
        73: 3 if reg == "IND" else 1,
        74: (
            "/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/lib/arm64"
            if reg == "IND"
            else "/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/lib/arm64"
        ),
        76: 3 if reg == "IND" else 1,
        77: (
            "dd9d4c174e0472d34b7fd34bd5924bc9|/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/base.apk"
            if reg == "IND"
            else "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/base.apk"
        ),
        78: 3,
        79: 2,
        81: "64",
        83: CLIENT_VERSION_CODE,
        85: 3,
        86: "OpenGLES2",
        87: 8191,
        88: plat_int,
        90: city_name,
        91: state_code,
        92: random.randint(8000, 18000),
        93: "android",
        94: "KqsHT3Yeqo3RLRl8efNiL3aL/1SHwlSrtK0DwNAqdkNBQz70TeVy+icaIwuR3UK4b65Uf3IG5xBFEv0uu+jQZI+rOYCmNCsXjJT4QcZaYgoaaUGG",
        95: 111107,
        96: '{"cur_rate":null,"support_etc2":false}',
        97: 1,
        98: 1,
        99: plat_str,
        100: plat_str,
        102: _OB56_102,
        104: 53792,
        105: 1,
        106: field_106,
        107: DEFAULT_VERCFG_SIGN,
        108: _OB56_108,
    }
    return _pb_encode(fields)


def perform_major_login(
    open_id: str, access_token: str, platform_type: Any = 4, region: str = "BD"
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    login_base, rel = _get_login_config()
    login_url = f"{login_base}/MajorLogin"
    host_hdr = urlparse(login_url).netloc or "loginbp.ppmainecoonghj.com"
    payload = encrypt_aes(build_major_login_payload(open_id, access_token, platform_type, region))
    hdrs = _unity_headers(host_hdr, release_version=rel)
    try:
        resp = requests.post(login_url, data=payload, headers=hdrs, timeout=15, verify=False)
        if resp.status_code != 200:
            return None, f"MajorLogin HTTP {resp.status_code}"
        raw = resp.content
        low = raw.decode("latin1", errors="ignore").lower()
        for bw in ("protection bypass", "account banned", "suspended", "frozen", "modifiers", "abnormal data"):
            if bw in low:
                return None, f"Account flagged/banned ({bw})"

        best_fields: Optional[Dict[int, Any]] = None
        best_score = -1
        for off in (0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20, 12, 4):
            if off >= len(raw):
                continue
            cand = _decode_raw_fields(raw[off:])
            if not cand:
                continue
            tok_raw = cand.get(8)
            tok = tok_raw.decode("utf-8", errors="ignore") if isinstance(tok_raw, (bytes, bytearray)) else ""
            has_jwt = bool(cand.get(1) and "." in tok)
            has_url = bool(cand.get(10))
            score = len(cand) + (100 if has_jwt else 0) + (50 if has_url else 0)
            if score > best_score:
                best_score = score
                best_fields = cand
            if has_jwt and has_url:
                break

        if not best_fields or 8 not in best_fields:
            return None, "MajorLogin response did not contain JWT token"

        def _str(fn: int) -> str:
            v = best_fields.get(fn)
            if isinstance(v, (bytes, bytearray)):
                return v.decode("utf-8", errors="ignore")
            return str(v or "")

        tok_str = _str(8)
        if "." not in tok_str:
            return None, "Invalid JWT returned by MajorLogin"

        reg_res = _str(2) or _str(3) or region
        key_bytes = best_fields.get(22)
        iv_bytes = best_fields.get(23)
        return {
            "account_uid": str(best_fields.get(1, "")),
            "region": reg_res,
            "token": tok_str,
            "url": _normalize_server_url(_str(10), reg_res),
            "timestamp": best_fields.get(21),
            "key": bytes(key_bytes).hex() if isinstance(key_bytes, (bytes, bytearray)) else None,
            "iv": bytes(iv_bytes).hex() if isinstance(iv_bytes, (bytes, bytearray)) else None,
            "platform_type_used": platform_type,
        }, None
    except Exception as e:
        return None, str(e)


def generate_access_token(uid: str, password: str) -> Tuple[Optional[str], Optional[str], Any, Optional[str]]:
    payload = {
        "uid": str(uid),
        "password": str(password),
        "response_type": "token",
        "client_type": "2",
        "client_secret": CLIENT_SECRET,
        "client_id": CLIENT_ID,
    }
    ban_codes = {1013, 1014, 1015, 10013, 10014, 10015, 4026531857}
    ban_words = ("ban", "suspend", "frozen", "freeze", "terminated", "blocked", "disabled", "restricted")
    last_err = "Unknown OAuth error"
    for grant_url in OAUTH_GRANT_URLS:
        hdrs = {
            "Host": urlparse(grant_url).netloc,
            "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; SM-G998B Build/SP1A.210812.016)",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "close",
        }
        try:
            resp = requests.post(grant_url, headers=hdrs, data=payload, timeout=15, verify=False)
            if resp.status_code == 403:
                return None, None, 4, "HTTP 403: Account banned/restricted"
            if resp.status_code == 200:
                rj = resp.json()
                if rj.get("open_id") and rj.get("access_token"):
                    return rj["open_id"], rj["access_token"], rj.get("platform", 4), None
                ec = rj.get("error_code") or rj.get("code") or rj.get("errno")
                em = str(rj.get("error_message") or rj.get("msg") or rj.get("error") or "")
                if (ec in ban_codes) or any(w in em.lower() for w in ban_words):
                    return None, None, 4, f"Banned/suspended (code={ec}): {em}"
                last_err = f"OAuth error: {rj}"
            else:
                last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as e:
            last_err = str(e)
    return None, None, 4, last_err


def inspect_token(access_token: str) -> Tuple[Optional[str], Any, Optional[str]]:
    last_err = "Token inspect failed"
    for inspect_url in OAUTH_INSPECT_URLS:
        try:
            resp = requests.get(inspect_url, params={"token": access_token}, timeout=10, verify=False)
            if resp.status_code == 200:
                rj = resp.json()
                if rj.get("open_id"):
                    return rj["open_id"], rj.get("platform", 4), None
                last_err = f"Invalid token: {rj}"
            else:
                last_err = f"Inspect failed HTTP {resp.status_code}"
        except Exception as e:
            last_err = str(e)
    return None, 4, last_err


def decode_jwt_payload(token: str) -> Optional[Dict[str, Any]]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        payload_b64 = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
        return json.loads(base64.urlsafe_b64decode(payload_b64))
    except Exception:
        return None


def get_region_from_payload(payload: Dict[str, Any]) -> Optional[str]:
    return payload.get("noti_region") or payload.get("lock_region")


def select_server_url(region: str) -> Optional[str]:
    reg = str(region or "").upper()
    if reg == "EU":
        reg = "EUROPE"
    return REGION_SERVER_MAP.get(reg)


def send_emote_request(jwt: str, base_url: str, release_version: str = OB_VERSION) -> requests.Response:
    url = f"{base_url.rstrip('/')}/ChooseEmote"
    host_hdr = urlparse(url).netloc or "clientbp.ppmainecoonghj.com"
    headers = _unity_headers(host_hdr, jwt_token=jwt, release_version=release_version)
    return requests.post(url, headers=headers, data=_build_ob56_emote_payload(), timeout=15, verify=False)


_INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ brand }} · Emote Equip API</title>
  <style>
    :root {
      --bg: #090c12;
      --surface: #111622;
      --surface-2: #171e2e;
      --border: #252f45;
      --text: #eef2ff;
      --muted: #8b98b8;
      --accent: #3b82f6;
      --accent-hover: #2563eb;
      --ok: #10b981;
      --err: #ef4444;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      background: radial-gradient(circle at top right, #131c33 0%, var(--bg) 52%);
      color: var(--text);
      font-family: var(--sans);
      line-height: 1.5;
      padding: 32px 16px 48px;
    }
    .wrap { max-width: 920px; margin: 0 auto; }
    .header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 16px; padding-bottom: 20px; border-bottom: 1px solid var(--border); margin-bottom: 24px;
    }
    .title { font-size: 1.45rem; font-weight: 700; letter-spacing: -0.02em; margin: 0; }
    .sub { color: var(--muted); font-size: 0.9rem; margin: 4px 0 0; }
    .badges { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .badge {
      display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px;
      border-radius: 999px; font-size: 0.78rem; font-weight: 600;
      background: var(--surface-2); border: 1px solid var(--border); color: var(--text);
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ok); box-shadow: 0 0 8px var(--ok); }
    .grid { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 20px; }
    @media (max-width: 820px) { .grid { grid-template-columns: 1fr; } }
    .card {
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 14px; padding: 20px; box-shadow: 0 12px 32px rgba(0,0,0,0.28);
    }
    .card h2 { font-size: 1rem; font-weight: 600; margin: 0 0 14px; color: var(--text); }
    .tabs { display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap; }
    .tab {
      background: var(--surface-2); color: var(--muted); border: 1px solid var(--border);
      padding: 7px 13px; border-radius: 8px; font-size: 0.84rem; font-weight: 600; cursor: pointer;
    }
    .tab.active { background: rgba(59,130,246,0.16); color: #93c5fd; border-color: var(--accent); }
    label { display: block; font-size: 0.8rem; color: var(--muted); margin: 0 0 6px; font-weight: 500; }
    input, select, textarea {
      width: 100%; background: var(--bg); color: var(--text); border: 1px solid var(--border);
      border-radius: 9px; padding: 10px 12px; font-size: 0.9rem; font-family: var(--sans);
      margin-bottom: 12px; outline: none;
    }
    textarea { font-family: var(--mono); font-size: 0.82rem; min-height: 82px; resize: vertical; }
    input:focus, select:focus, textarea:focus { border-color: var(--accent); }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    @media (max-width: 520px) { .row { grid-template-columns: 1fr; } }
    .actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 4px; }
    .btn {
      background: var(--accent); color: #fff; border: none; border-radius: 9px;
      padding: 10px 18px; font-size: 0.88rem; font-weight: 600; cursor: pointer;
    }
    .btn:hover { background: var(--accent-hover); }
    .btn:disabled { opacity: 0.6; cursor: wait; }
    .btn-ghost {
      background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
    }
    .btn-ghost:hover { border-color: #3d4d70; background: #1d2538; }
    .res-head {
      display: flex; justify-content: space-between; align-items: center; margin: 16px 0 8px;
      font-size: 0.82rem; color: var(--muted);
    }
    pre {
      margin: 0; background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
      padding: 14px; font-family: var(--mono); font-size: 0.8rem; color: #cbd5e1;
      overflow-x: auto; max-height: 310px; white-space: pre-wrap; word-break: break-word;
    }
    .ep {
      padding: 12px; border: 1px solid var(--border); border-radius: 10px;
      background: var(--bg); margin-bottom: 10px;
    }
    .ep:last-child { margin-bottom: 0; }
    .ep-top { display: flex; align-items: center; gap: 8px; margin-bottom: 5px; flex-wrap: wrap; }
    .method {
      font-family: var(--mono); font-size: 0.72rem; font-weight: 700; padding: 2px 7px;
      border-radius: 6px; background: rgba(59,130,246,0.16); color: #93c5fd;
    }
    .path { font-family: var(--mono); font-size: 0.8rem; color: var(--text); word-break: break-all; }
    .desc { font-size: 0.82rem; color: var(--muted); margin: 0; }
    .footer {
      margin-top: 22px; text-align: center; color: var(--muted); font-size: 0.8rem;
    }
    .hidden { display: none; }
    .status-ok { color: var(--ok); font-weight: 600; }
    .status-err { color: var(--err); font-weight: 600; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1 class="title">JXE Emote Equip API</h1>
        <p class="sub">{{ brand }} &middot; Developer {{ developer }}</p>
      </div>
      <div class="badges">
        <span class="badge"><span class="dot"></span> Online</span>
        <span class="badge">{{ ob_version }} &middot; {{ client_version }}</span>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h2>Equip Emote</h2>
        <div class="tabs">
          <button class="tab active" type="button" data-mode="uid">UID + Password</button>
          <button class="tab" type="button" data-mode="jwt">JWT Token</button>
          <button class="tab" type="button" data-mode="access">Access Token</button>
        </div>

        <form id="equipForm">
          <div id="pane-uid" class="row">
            <div>
              <label for="uid">Guest UID</label>
              <input id="uid" name="uid" placeholder="Enter account UID" autocomplete="off">
            </div>
            <div>
              <label for="password">Password</label>
              <input id="password" name="password" type="password" placeholder="Enter password" autocomplete="off">
            </div>
          </div>

          <div id="pane-jwt" class="hidden">
            <label for="jwt_token">JWT Token</label>
            <textarea id="jwt_token" name="jwt_token" placeholder="Paste MajorLogin JWT token"></textarea>
          </div>

          <div id="pane-access" class="hidden">
            <label for="access_token">Garena Access Token</label>
            <textarea id="access_token" name="access_token" placeholder="Paste Garena OAuth access_token"></textarea>
          </div>

          <label for="region">Region (Optional)</label>
          <select id="region" name="region">
            <option value="">Auto-detect (Token / BD)</option>
            <option value="BD">BD (Bangladesh)</option>
            <option value="IND">IND (India)</option>
            <option value="SG">SG (Singapore)</option>
            <option value="ID">ID (Indonesia)</option>
            <option value="TH">TH (Thailand)</option>
            <option value="VN">VN (Vietnam)</option>
            <option value="PK">PK (Pakistan)</option>
            <option value="ME">ME (Middle East)</option>
            <option value="TW">TW (Taiwan)</option>
            <option value="EUROPE">EUROPE</option>
            <option value="BR">BR (Brazil)</option>
            <option value="US">US / NA / SAC</option>
          </select>

          <div class="actions">
            <button id="submitBtn" class="btn" type="submit">Send Request</button>
            <button id="copyUrlBtn" class="btn btn-ghost" type="button">Copy GET URL</button>
          </div>
        </form>

        <div class="res-head">
          <span>Response <span id="resStatus"></span></span>
          <button id="copyResBtn" class="btn btn-ghost" type="button" style="padding:4px 10px;font-size:0.76rem;">Copy JSON</button>
        </div>
        <pre id="resultBox">{ "ready": true, "version": "{{ ob_version }}" }</pre>
      </div>

      <div class="card">
        <h2>API Reference</h2>
        <div class="ep">
          <div class="ep-top"><span class="method">GET | POST</span><span class="path">/equip?uid={uid}&amp;password={password}</span></div>
          <p class="desc">Guest login via MajorLogin and equip emote.</p>
        </div>
        <div class="ep">
          <div class="ep-top"><span class="method">GET | POST</span><span class="path">/equip?jwt_token={jwt}</span></div>
          <p class="desc">Direct equip using an existing JWT token.</p>
        </div>
        <div class="ep">
          <div class="ep-top"><span class="method">GET | POST</span><span class="path">/equip?access_token={token}</span></div>
          <p class="desc">Inspect OAuth access token, login, and equip emote.</p>
        </div>
        <div class="ep">
          <div class="ep-top"><span class="method">GET</span><span class="path">/health</span></div>
          <p class="desc">Service status and build version check.</p>
        </div>
        <div class="ep">
          <div class="ep-top"><span class="method">GET</span><span class="path">/?format=json</span></div>
          <p class="desc">Machine-readable JSON service metadata.</p>
        </div>
      </div>
    </div>

    <div class="footer">{{ brand }} &middot; {{ ob_version }} ({{ client_version }}) &middot; {{ developer }}</div>
  </div>

  <script>
    let mode = "uid";
    const tabs = document.querySelectorAll(".tab");
    const panes = {
      uid: document.getElementById("pane-uid"),
      jwt: document.getElementById("pane-jwt"),
      access: document.getElementById("pane-access")
    };
    const resultBox = document.getElementById("resultBox");
    const resStatus = document.getElementById("resStatus");
    const submitBtn = document.getElementById("submitBtn");

    tabs.forEach(t => t.addEventListener("click", () => {
      mode = t.dataset.mode;
      tabs.forEach(x => x.classList.toggle("active", x === t));
      Object.keys(panes).forEach(k => panes[k].classList.toggle("hidden", k !== mode));
    }));

    function buildPayload() {
      const reg = document.getElementById("region").value.trim();
      const data = {};
      if (mode === "uid") {
        const uid = document.getElementById("uid").value.trim();
        const password = document.getElementById("password").value.trim();
        if (uid) data.uid = uid;
        if (password) data.password = password;
      } else if (mode === "jwt") {
        const jwt = document.getElementById("jwt_token").value.trim();
        if (jwt) data.jwt_token = jwt;
      } else {
        const tok = document.getElementById("access_token").value.trim();
        if (tok) data.access_token = tok;
      }
      if (reg) data.region = reg;
      return data;
    }

    document.getElementById("equipForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = buildPayload();
      submitBtn.disabled = true;
      submitBtn.textContent = "Sending...";
      resStatus.textContent = "";
      try {
        const resp = await fetch("/equip", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        const json = await resp.json();
        resultBox.textContent = JSON.stringify(json, null, 2);
        resStatus.innerHTML = json.success
          ? '<span class="status-ok">&middot; HTTP ' + resp.status + ' OK</span>'
          : '<span class="status-err">&middot; HTTP ' + resp.status + '</span>';
      } catch (err) {
        resultBox.textContent = JSON.stringify({ success: false, error: String(err) }, null, 2);
        resStatus.innerHTML = '<span class="status-err">&middot; Request Error</span>';
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Send Request";
      }
    });

    document.getElementById("copyUrlBtn").addEventListener("click", async () => {
      const qs = new URLSearchParams(buildPayload()).toString();
      const url = location.origin + "/equip" + (qs ? "?" + qs : "");
      await navigator.clipboard.writeText(url);
      const btn = document.getElementById("copyUrlBtn");
      btn.textContent = "Copied!";
      setTimeout(() => btn.textContent = "Copy GET URL", 1400);
    });

    document.getElementById("copyResBtn").addEventListener("click", async () => {
      await navigator.clipboard.writeText(resultBox.textContent);
      const btn = document.getElementById("copyResBtn");
      btn.textContent = "Copied";
      setTimeout(() => btn.textContent = "Copy JSON", 1400);
    });
  </script>
</body>
</html>"""


def _json_response(payload: Dict[str, Any], status_code: int = 200) -> Response:
    return Response(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        status=status_code,
        mimetype="application/json",
    )


def _build_result_payload(
    success: bool,
    region: str,
    status_code: int,
    body: bytes,
    error_msg: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    body_preview = format_body_preview(body)
    response_data: Dict[str, Any] = {
        "success": success,
        "version": OB_VERSION,
        "client_version": CLIENT_VERSION,
        "region": region,
        "status_code": status_code,
        "body_preview": body_preview,
        "brand": BRAND_NAME,
        "developer": OWNER_HANDLE,
    }
    if error_msg:
        response_data["error"] = error_msg
    if "BR_INVENTORY_NOT_ENOUGH_ITEMS" in body_preview:
        response_data["hint"] = "Emote is not unlocked in this account inventory."
    if extra:
        response_data.update(extra)
    return response_data


def build_response(
    success: bool,
    region: str,
    status_code: int,
    body: bytes,
    error_msg: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Response:
    return _json_response(_build_result_payload(success, region, status_code, body, error_msg, extra))


def _run_emote_flow(
    jwt_token: str, base_url_override: Optional[str] = None, region_override: Optional[str] = None
) -> Dict[str, Any]:
    payload = decode_jwt_payload(jwt_token)
    if not payload:
        return _build_result_payload(False, "unknown", 400, b"", "Invalid JWT token")
    region = str(region_override or get_region_from_payload(payload) or "").upper()
    if not region:
        return _build_result_payload(False, "unknown", 400, b"", "Region not found in JWT")
    server_url = base_url_override or select_server_url(region)
    if not server_url:
        return _build_result_payload(False, region, 400, b"", f"No server configured for region {region}")
    try:
        _, rel = _get_login_config()
        resp = send_emote_request(jwt_token, server_url, release_version=rel)
    except requests.exceptions.RequestException as e:
        return _build_result_payload(False, region, 500, b"", f"Request failed: {str(e)}")
    return _build_result_payload(resp.status_code == 200, region, resp.status_code, resp.content)


def perform_emote_flow(jwt_token: str, base_url_override: Optional[str] = None, region_override: Optional[str] = None):
    return _json_response(_run_emote_flow(jwt_token, base_url_override, region_override))


def _error_response(message: str, status_code: int = 400) -> Response:
    return _json_response(
        {
            "success": False,
            "version": OB_VERSION,
            "client_version": CLIENT_VERSION,
            "error": message,
            "brand": BRAND_NAME,
            "developer": OWNER_HANDLE,
        },
        status_code=status_code,
    )


def _get_param(name: str) -> Optional[str]:
    val = request.args.get(name)
    if val:
        return val.strip()
    if request.is_json:
        body = request.get_json(silent=True) or {}
        if isinstance(body, dict) and body.get(name) is not None:
            return str(body.get(name)).strip()
    form_val = request.form.get(name)
    return form_val.strip() if form_val else None


def _handle_equip_request():
    jwt_token = _get_param("jwt_token")
    region_override = _get_param("region")
    if jwt_token:
        return _json_response(_run_emote_flow(jwt_token, region_override=region_override))

    uid = _get_param("uid")
    password = _get_param("password")
    access_token = _get_param("access_token")

    if uid and password:
        open_id, access_token, platform_type, auth_err = generate_access_token(uid, password)
        if auth_err or not (open_id and access_token):
            return _error_response(f"Authentication failed: {auth_err}", 401)
    elif access_token:
        open_id, platform_type, inspect_err = inspect_token(access_token)
        if inspect_err or not open_id:
            return _error_response(f"Token inspect failed: {inspect_err}", 400)
    else:
        return _error_response(
            "Missing parameters. Provide jwt_token, uid + password, or access_token.",
            400,
        )

    reg_hint = str(region_override or "BD").upper()
    login_result, login_err = perform_major_login(open_id, access_token, platform_type, region=reg_hint)
    if not login_result:
        return _error_response(f"MajorLogin failed: {login_err}", 500)

    jwt = login_result["token"]
    data = _run_emote_flow(
        jwt,
        base_url_override=login_result.get("url"),
        region_override=region_override or login_result.get("region"),
    )
    data["jwt_token"] = jwt
    data["account_uid"] = login_result["account_uid"]
    data["login_region"] = login_result["region"]
    data["platform_type_used"] = login_result.get("platform_type_used")
    return _json_response(data)


@app.route("/equip", methods=["GET", "POST"])
def equip_endpoint():
    return _handle_equip_request()


@app.route("/health", methods=["GET"])
def health():
    return _json_response({
        "status": "ok",
        "service": "JXE Emote Equip API",
        "version": OB_VERSION,
        "client_version": CLIENT_VERSION,
        "brand": BRAND_NAME,
        "developer": OWNER_HANDLE,
    })


@app.route("/", methods=["GET"])
def index():
    wants_json = request.args.get("format") == "json" or (
        "text/html" not in (request.headers.get("Accept") or "")
    )
    if wants_json:
        return _json_response({
            "service": "JXE Emote Equip API",
            "status": "online",
            "version": OB_VERSION,
            "client_version": CLIENT_VERSION,
            "brand": BRAND_NAME,
            "developer": OWNER_HANDLE,
            "endpoints": {
                "GET|POST /equip?uid={uid}&password={password}": "Guest login and equip emote",
                "GET|POST /equip?jwt_token={jwt}": "Equip emote using an existing JWT token",
                "GET|POST /equip?access_token={token}": "Access token login and equip emote",
                "GET /health": "Service health check",
            },
        })
    return render_template_string(
        _INDEX_HTML,
        brand=BRAND_NAME,
        developer=OWNER_HANDLE,
        ob_version=OB_VERSION,
        client_version=CLIENT_VERSION,
    )


@app.errorhandler(404)
def not_found(_err):
    return _error_response("Endpoint not found. Use /equip or /.", 404)


@app.errorhandler(405)
def method_not_allowed(_err):
    return _error_response("Method not allowed.", 405)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5050)), debug=False)
