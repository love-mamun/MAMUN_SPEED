from concurrent.futures import ThreadPoolExecutor
import datetime
import json
import os
import threading
import time
import uuid
import requests
import urllib3
from flask import Flask, request, jsonify, Response, render_template_string
from rich.console import Console

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

app = Flask(__name__)
# Ensure Unicode characters in JSON responses are preserved and key order stays clean
app.config['JSON_AS_ASCII'] = False
app.config['JSON_SORT_KEYS'] = False
if hasattr(app, 'json'):
    app.json.ensure_ascii = False
    app.json.sort_keys = False

console = Console()

# Developer & Owner Information
DEVELOPER_NAME = "@Jahid_x_Empire [JXE]"

GARENA_ANTIHACK_URL = "https://ff.garena.com/api/antihack/check_banned"
BAN_CHECK_API_URL = os.getenv("BAN_CHECK_API_URL", "").strip()
INFO_URL = os.getenv("INFO_URL", "").strip()
INFO_TIMEOUT = float(os.getenv("INFO_TIMEOUT", "3.5"))
ANTIHACK_TIMEOUT = float(os.getenv("ANTIHACK_TIMEOUT", "10.0"))


BAN_PERIOD_MAP = {
    1: "Permanent (Banned in this week)",
    2: "Permanent (Banned in this month)",
    3: "Permanent (Banned in recent 3 months)",
    4: "Permanent (Banned in recent 6 months)",
    5: "Permanent (Banned in recent year)",
    6: "Permanent",
    0: "Permanent",
}

OB_VERSION = "OB56"
CLIENT_VERSION = "1.135.4"
CLIENT_VERSION_CODE = "2019121489"
UNITY_VERSION = "2018.4.12f1"
UNITY_UA = f"UnityPlayer/{UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
OB56_KEY = b"4>!?DMF*4U+:T$.4"
OB56_IV = b"tru1*eN!tIC.b}j~"
LOGIN_URL = "https://loginbp.ppmainecoonghj.com"

_OB56_102 = bytes.fromhex("4a521717585a5f0848530e170e58110d173a5d0508545c730914076a1507525b436b5a0162")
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

def _load_guest_accounts():
    env_uid = os.getenv("FF_GUEST_UID", "").strip()
    env_pwd = os.getenv("FF_GUEST_PASS", "").strip()
    creds = {}
    if env_uid and env_pwd:
        creds["BD"] = {"uid": env_uid, "password": env_pwd}
    else:
        creds = {
            "BD": {
                "uid": "8411735050",
                "password": "EAF3BB1FD245ABF98499ECA0C2017C59721EAE62E7F378017617D37F6BE9B151",
            },
            "IND": {
                "uid": "8588074244",
                "password": "4B84EF8CE84EEF72D19E3D5F6F792EDD0EA6E53BF255FA80916EF5D06FAEA899",
            },
            "BR": {
                "uid": "7810756496",
                "password": "507D3250C779A4E73A74B66998E99DD4ED95A6133A07151FC0411A225C405ADD",
            },
        }
    return creds

_GUEST_ACCOUNTS = _load_guest_accounts()
_REGION_SERVERS = {
    "BD": "https://clientbp.ppmainecoonghj.com",
    "IND": "https://clientbp.freefireind.in",
    "BR": "https://client.us.freefiremobile.com",
}
_TOKEN_CACHE = {}
_TOKEN_CACHE_LOCK = threading.Lock()
_TOKEN_CACHE_TTL = 7200.0

_http = requests.Session()
_adapter = requests.adapters.HTTPAdapter(pool_connections=32, pool_maxsize=32, max_retries=1)
_http.mount("https://", _adapter)
_http.mount("http://", _adapter)

_INFO_CACHE = {}
_INFO_CACHE_LOCK = threading.Lock()
_INFO_CACHE_TTL = 60.0

GARENA_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    'Accept': 'application/json, text/plain, */*',
    'authority': 'ff.garena.com',
    'accept-language': 'en-GB,en-US;q=0.9,en;q=0.8',
    'referer': 'https://ff.garena.com/en/support/',
    'sec-ch-ua': '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-origin',
    'x-requested-with': 'B6FksShzIgjfrYImLpTsadjS86sddhFH',
}

# Bangladesh Standard Time (BST) UTC+6 (source timezone of info server)
BST = datetime.timezone(datetime.timedelta(hours=6))
# Indian Standard Time (IST) UTC+5:30 (target display timezone)
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def format_duration(total_seconds):
    """Format total seconds into 'X Days, Y Hours, Z Minutes, W Seconds'."""
    total_seconds = max(0, int(total_seconds))
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    parts = []
    if days > 0:
        parts.append(f"{days} Day{'s' if days != 1 else ''}")
    if hours > 0:
        parts.append(f"{hours} Hour{'s' if hours != 1 else ''}")
    if minutes > 0 or (days == 0 and hours == 0):
        parts.append(f"{minutes} Minute{'s' if minutes != 1 else ''}")
    parts.append(f"{seconds} Second{'s' if seconds != 1 else ''}")

    return ", ".join(parts)


def parse_date_to_ist(date_val):
    """Parse timestamp/date string (UTC+6 or Unix epoch) and convert to IST datetime."""
    if date_val is None or date_val == "":
        return None
    try:
        if isinstance(date_val, (int, float)) or (isinstance(date_val, str) and date_val.strip().isdigit()):
            ts = int(float(str(date_val).strip()))
            if ts > 0:
                return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone(IST)
            return None
        clean = str(date_val).strip()
        dt = None
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%d'):
            try:
                dt = datetime.datetime.strptime(clean, fmt)
                break
            except ValueError:
                continue
        if dt:
            tz_src = datetime.timezone.utc if clean.endswith('Z') else BST
            return dt.replace(tzinfo=tz_src).astimezone(IST)
    except Exception:
        pass
    return None


def format_ist_timestamp(dt_ist):
    """Format datetime to '16 October 2026 at 01:44:02 AM (IST)'."""
    if not dt_ist:
        return None
    return dt_ist.strftime("%d %B %Y at %I:%M:%S %p (IST)")


def _fetch_antihack(uid: str):
    try:
        ban_res = _http.get(
            f"{GARENA_ANTIHACK_URL}?lang=en&uid={uid}",
            headers=GARENA_HEADERS,
            timeout=ANTIHACK_TIMEOUT,
        )
        payload = ban_res.json()
    except requests.exceptions.RequestException as e:
        return None, ("upstream", f"Failed to connect to Garena API: {str(e)}")
    except Exception as e:
        return None, ("upstream", f"Error parsing Garena API response: {str(e)}")

    if BAN_CHECK_API_URL and payload.get("status") == "success":
        if not payload.get("data", {}).get("is_banned"):
            try:
                ext_url = BAN_CHECK_API_URL.replace("{uid}", uid) if "{uid}" in BAN_CHECK_API_URL else f"{BAN_CHECK_API_URL.rstrip('/')}?uid={uid}"
                ext_res = _http.get(ext_url, timeout=ANTIHACK_TIMEOUT)
                if ext_res.status_code == 200:
                    ext_json = ext_res.json()
                    ext_data = ext_json.get("data") if isinstance(ext_json, dict) else None
                    if isinstance(ext_data, dict) and ext_data.get("is_banned"):
                        payload = {"status": "success", "msg": "", "data": ext_data}
            except Exception:
                pass
    return payload, None


def _pb_varint(value):
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _pb_encode(fields):
    out = bytearray()
    for k in sorted(fields.keys()):
        v = fields[k]
        if v is None:
            continue
        if isinstance(v, bool):
            v = int(v)
        if isinstance(v, int):
            out.extend(_pb_varint((k << 3) | 0) + _pb_varint(v))
        elif isinstance(v, bytes):
            out.extend(_pb_varint((k << 3) | 2) + _pb_varint(len(v)) + v)
        else:
            b = str(v).encode("utf-8")
            out.extend(_pb_varint((k << 3) | 2) + _pb_varint(len(b)) + b)
    return bytes(out)


def _pb_read_varint(data, pos):
    res, shift = 0, 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return res, pos


def _pb_decode_flat(data):
    pos, length, fields = 0, len(data), {}
    while pos < length:
        key, pos = _pb_read_varint(data, pos)
        fn, wt = key >> 3, key & 7
        if wt == 0:
            val, pos = _pb_read_varint(data, pos)
        elif wt == 2:
            sz, pos = _pb_read_varint(data, pos)
            val = data[pos:pos + sz]
            pos += sz
        elif wt == 5:
            val = int.from_bytes(data[pos:pos + 4], "little")
            pos += 4
        elif wt == 1:
            val = int.from_bytes(data[pos:pos + 8], "little")
            pos += 8
        else:
            break
        if fn not in fields:
            fields[fn] = val
    return fields


def _get_ob56_session(reg_key: str, force_refresh: bool = False):
    if not HAS_CRYPTO or reg_key not in _GUEST_ACCOUNTS:
        return None
    now = time.time()
    with _TOKEN_CACHE_LOCK:
        if not force_refresh:
            cached = _TOKEN_CACHE.get(reg_key)
            if cached and (now - cached["ts"]) < _TOKEN_CACHE_TTL:
                return cached
        cred = _GUEST_ACCOUNTS[reg_key]
        try:
            r_oa = _http.post(
                "https://100067.connect.garena.com/oauth/guest/token/grant",
                data={
                    "uid": cred["uid"],
                    "password": cred["password"],
                    "response_type": "token",
                    "client_type": "2",
                    "client_secret": "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3",
                    "client_id": "100067",
                },
                headers={
                    "User-Agent": "GarenaMSDK/5.5.0P1(SM-G998B;Android 13;en-US;USA;)",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                timeout=8,
            )
            if r_oa.status_code != 200:
                return None
            jo = r_oa.json() or {}
            oid, at = jo.get("open_id"), jo.get("access_token")
            if not oid or not at:
                return None

            dev_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"jxe_{oid}"))
            fields = {
                3: datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                4: "free fire",
                5: 1,
                7: CLIENT_VERSION,
                8: "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
                9: "Handheld",
                10: "airtel",
                11: "CarrierDataNetwork",
                12: 1672, 13: 750, 14: "338",
                15: "ARMv7 VFPv3 NEON | 2002 | 8", 16: 3702, 17: "Mali-G52",
                18: "OpenGL ES 3.2 v1.r38p1-01bet0-mbs2v41_0.6d20ec041e51b2f2d25dfc265586ebe8",
                19: f"Google|{dev_uuid}", 20: "103.145.112.210", 21: "en",
                22: str(oid), 23: "4", 24: "Handheld", 25: "samsung SM-E135F",
                26: reg_key, 29: str(at), 30: 1, 41: "airtel", 42: "Cellular",
                57: "dd9d4c174e0472d34b7fd34bd5924bc9" if reg_key == "IND" else "7428b253defc164018c604a1ebbfebdf",
                60: 52037, 61: 5355, 62: 3723, 63: 3, 64: 5483, 65: 52037, 66: 5483, 67: 52037,
                73: 3 if reg_key == "IND" else 1,
                74: "/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/lib/arm64" if reg_key == "IND" else "/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/lib/arm64",
                76: 3 if reg_key == "IND" else 1,
                77: "dd9d4c174e0472d34b7fd34bd5924bc9|/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/base.apk" if reg_key == "IND" else "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/base.apk",
                78: 3, 79: 2, 81: "64", 83: CLIENT_VERSION_CODE, 86: "OpenGLES2", 87: 8191, 88: 4,
                90: "Mumbai" if reg_key == "IND" else "Khulna",
                91: "A" if reg_key == "IND" else "D",
                92: 9500, 93: "android",
                94: "KqsHT3Yeqo3RLRl8efNiL3aL/1SHwlSrtK0DwNAqdkNBQz70TeVy+icaIwuR3UK4b65Uf3IG5xBFEv0uu+jQZI+rOYCmNCsXjJT4QcZaYgoaaUGG",
                95: 111107, 96: '{"cur_rate":null,"support_etc2":false}',
                97: 1, 98: 1, 99: "4", 100: "4",
                102: _OB56_102, 103: 1, 104: 53792, 105: 1,
                106: "https://dl-tata.freefireind.in/live/ABHotUpdates/|https://core-tata.freefireind.in/live/ABHotUpdates/|dff941d41e6e3a9e76f05ed71fdc8d87" if reg_key == "IND" else "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",
                107: "1.763c4ba554933976" if reg_key == "IND" else "1.ca0297f5195a4bdf",
                108: _OB56_108,
            }
            enc_ml = AES.new(OB56_KEY, AES.MODE_CBC, OB56_IV).encrypt(pad(_pb_encode(fields), 16))
            r_ml = _http.post(
                f"{LOGIN_URL}/MajorLogin",
                data=enc_ml,
                headers={
                    "User-Agent": UNITY_UA,
                    "Accept": "*/*",
                    "Accept-Encoding": "deflate, gzip",
                    "X-GA-SV": str(int(time.time())),
                    "Authorization": "Bearer",
                    "X-GA": "v1 1",
                    "ReleaseVersion": OB_VERSION,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Unity-Version": UNITY_VERSION,
                },
                verify=False,
                timeout=10,
            )
            if r_ml.status_code != 200:
                return None
            body = r_ml.content
            token = None
            srv_url = None
            for off in (0, 64):
                if off >= len(body):
                    continue
                d = _pb_decode_flat(body[off:])
                f8 = d.get(8)
                if isinstance(f8, bytes):
                    cand = f8.decode("utf-8", errors="ignore")
                    if "." in cand:
                        token = cand
                        f10 = d.get(10)
                        if isinstance(f10, bytes):
                            srv_url = f10.decode("utf-8", errors="ignore").strip()
                        break
            if not token:
                return None
            if srv_url and not srv_url.startswith(("http://", "https://")):
                srv_url = "https://" + srv_url
            if reg_key == "IND" and (not srv_url or "ppmainecoonghj.com" in srv_url):
                srv_url = _REGION_SERVERS["IND"]
            srv_url = (srv_url or _REGION_SERVERS.get(reg_key) or _REGION_SERVERS["BD"]).rstrip("/")
            sess = {"token": token, "server_url": srv_url, "ts": now}
            _TOKEN_CACHE[reg_key] = sess
            return sess
        except Exception:
            return None


def _fetch_garena_personal_show(uid: str):
    if not HAS_CRYPTO:
        return None
    pb_req = _pb_encode({1: int(uid), 2: 1})
    edata = AES.new(OB56_KEY, AES.MODE_CBC, OB56_IV).encrypt(pad(pb_req, 16))
    for reg_key in ("BD", "IND", "BR"):
        if reg_key not in _GUEST_ACCOUNTS:
            continue
        for attempt in range(2):
            sess = _get_ob56_session(reg_key, force_refresh=(attempt > 0))
            if not sess:
                break
            try:
                r = _http.post(
                    f"{sess['server_url']}/GetPlayerPersonalShow",
                    data=edata,
                    headers={
                        "User-Agent": UNITY_UA,
                        "Accept": "*/*",
                        "Accept-Encoding": "deflate, gzip",
                        "Authorization": f"Bearer {sess['token']}",
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-Unity-Version": UNITY_VERSION,
                        "X-GA": "v1 1",
                        "X-GA-SV": str(int(time.time())),
                        "ReleaseVersion": OB_VERSION,
                    },
                    verify=False,
                    timeout=8,
                )
                if r.status_code == 401 and attempt == 0:
                    continue
                if r.status_code != 200 or not r.content:
                    break
                top = _pb_decode_flat(r.content)
                basic_raw = top.get(1)
                if not isinstance(basic_raw, bytes):
                    break
                basic = _pb_decode_flat(basic_raw)
                nick_b = basic.get(3)
                reg_b = basic.get(5)
                nickname = nick_b.decode("utf-8", errors="replace") if isinstance(nick_b, bytes) else "N/A"
                region = reg_b.decode("utf-8", errors="replace") if isinstance(reg_b, bytes) else reg_key
                return {
                    "username": nickname or "N/A",
                    "region": region or reg_key,
                    "level": basic.get(6, "N/A"),
                    "likes": basic.get(21, 0) or 0,
                    "last_login": basic.get(24),
                }
            except Exception:
                break
    return None


def _fetch_profile_info(uid: str):
    now = time.time()
    with _INFO_CACHE_LOCK:
        cached = _INFO_CACHE.get(uid)
        if cached and (now - cached[0]) < _INFO_CACHE_TTL:
            return cached[1]

    # Primary: direct OB56 GetPlayerPersonalShow from Garena servers
    parsed = _fetch_garena_personal_show(uid)
    if parsed:
        with _INFO_CACHE_LOCK:
            _INFO_CACHE[uid] = (now, parsed)
        return parsed

    # Optional external fallback URLs (only if configured via env)
    urls = []
    if INFO_URL:
        urls.append(INFO_URL.format(uid=uid) if "{uid}" in INFO_URL else f"{INFO_URL.rstrip('/')}/{uid}")
    extra = os.getenv("INFO_BACKUP_URLS", "").strip()
    if extra:
        for item in extra.split(","):
            u = item.strip()
            if u:
                urls.append(u.format(uid=uid) if "{uid}" in u else f"{u.rstrip('/')}/{uid}")

    for url in urls:
        try:
            info_res = _http.get(
                url,
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'},
                timeout=INFO_TIMEOUT,
            )
            if info_res.status_code == 200:
                info_json = info_res.json() or {}
                acc = info_json.get("AccountInfo") or info_json.get("basicInfo") or info_json
                if isinstance(acc, dict) and (acc.get("AccountName") or acc.get("nickname")):
                    parsed = {
                        "username": acc.get("AccountName") or acc.get("nickname") or "N/A",
                        "region": acc.get("AccountRegion") or acc.get("region") or "N/A",
                        "level": acc.get("AccountLevel") or acc.get("level") or "N/A",
                        "likes": acc.get("AccountLikes") or acc.get("liked") or 0,
                        "last_login": acc.get("AccountLastLogin") or acc.get("last_login_at"),
                    }
                    with _INFO_CACHE_LOCK:
                        _INFO_CACHE[uid] = (now, parsed)
                    return parsed
        except Exception:
            continue
    return None


def check_player_info(target_id):
    uid = str(target_id).strip()
    if not uid.isdigit():
        return {"error": "Invalid UID format. UID must be numeric.", "_http_code": 400}

    # Query Garena Anti-Hack and player info concurrently
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ban = pool.submit(_fetch_antihack, uid)
        f_info = pool.submit(_fetch_profile_info, uid)
        ban_json, ban_err = f_ban.result()
        profile = f_info.result()

    if ban_err:
        err_kind, err_msg = ban_err
        return {"error": err_msg, "_http_code": 502 if err_kind == "upstream" else 500}

    if ban_json.get("status") == "error":
        msg = ban_json.get("msg", "")
        if "WRONG_ACCOUNT" in msg:
            return {"error": "ID NOT FOUND", "_http_code": 404}
        return {"error": f"Garena API error: {msg}", "_http_code": 502}

    ban_data = ban_json.get("data", {})
    is_banned = int(ban_data.get("is_banned", 0) or 0)
    period = int(ban_data.get("period", 0) or 0)

    username = (profile or {}).get("username", "N/A")
    region = (profile or {}).get("region", "N/A")
    level = (profile or {}).get("level", "N/A")
    likes = (profile or {}).get("likes", 0)
    last_login = (profile or {}).get("last_login")

    # Determine Ban Status & Timestamps (Temporary & Permanent)
    now_ist = datetime.datetime.now(IST)
    ban_type = "None"
    ban_period_label = None
    ban_date_str = None
    since_str = None
    unban_time_str = None
    unban_date_str = None

    ban_ts_raw = ban_data.get("ban_date") or ban_data.get("ban_time") or last_login
    login_ist = parse_date_to_ist(ban_ts_raw) if ban_ts_raw else None

    if is_banned:
        # Check if an external temp-ban source explicitly flagged a temporary ban + duration
        ext_status = str(ban_data.get("status") or ban_data.get("ban_type") or "").strip().lower()
        temp_days = ban_data.get("duration_days") or ban_data.get("temp_days") or ban_data.get("ban_days")
        temp_seconds = ban_data.get("duration_seconds")

        if login_ist:
            ban_date_str = format_ist_timestamp(login_ist)
            elapsed_seconds = max(0, int((now_ist - login_ist).total_seconds()))
            since_str = format_duration(elapsed_seconds)
        else:
            elapsed_seconds = 0

        if ext_status in ("temp", "temporary", "temporarily") or temp_days or temp_seconds:
            status = "Temporarily"
            ban_type = "Temporary"
            if temp_seconds:
                duration_seconds = int(temp_seconds)
            elif temp_days:
                duration_seconds = int(float(temp_days) * 86400)
            else:
                duration_seconds = 7 * 86400
            days_lbl = max(1, duration_seconds // 86400)
            ban_period_label = ban_data.get("ban_period") or f"{days_lbl} Day{'s' if days_lbl != 1 else ''}"
            if login_ist:
                unban_dt_ist = login_ist + datetime.timedelta(seconds=duration_seconds)
                unban_date_str = format_ist_timestamp(unban_dt_ist)
                remaining_seconds = int((unban_dt_ist - now_ist).total_seconds())
                if remaining_seconds > 0:
                    unban_time_str = format_duration(remaining_seconds)
                else:
                    unban_time_str = "Expired (Pending Refresh)"
            else:
                unban_time_str = format_duration(duration_seconds)
        else:
            status = "Permanent"
            ban_type = "Permanent"
            ban_period_label = BAN_PERIOD_MAP.get(period, f"Permanent (Code {period})")
    else:
        status = "Not Banned"

    # Construct aligned vertical tree output (returned as a line list in JSON so it renders cleanly)
    formatted_lines = [
        "┌ Bancheck Information",
        f"├─ UID: {uid}",
        f"├─ Username: {username}",
        f"├─ Region: {region}",
        f"├─ Level: {level}",
        f"├─ Likes: {likes}",
    ]

    if status == "Not Banned":
        formatted_lines.append("└─ Status: Not Banned")
    elif status == "Permanent":
        formatted_lines.append("├─ Status: Permanent")
        formatted_lines.append(f"├─ Ban Date: {ban_date_str or 'Unknown'}")
        formatted_lines.append(f"└─ Since: {since_str or 'Unknown'}")
    elif status == "Temporarily":
        formatted_lines.append(f"├─ Status: Temporarily ({ban_period_label})")
        formatted_lines.append(f"├─ Ban Date: {ban_date_str or 'Unknown'}")
        formatted_lines.append(f"├─ Since: {since_str or 'Unknown'}")
        formatted_lines.append(f"├─ Unban Time: {unban_time_str or 'Unknown'}")
        formatted_lines.append(f"└─ Unban Date: {unban_date_str or 'Unknown'}")

    return {
        "status": "success",
        "developer": DEVELOPER_NAME,
        "data": {
            "uid": uid,
            "username": username,
            "region": region,
            "level": level,
            "likes": likes,
            "status": status,
            "ban_type": ban_type,
            "ban_period": ban_period_label,
            "is_banned": bool(is_banned),
            "ban_date": ban_date_str,
            "since": since_str,
            "unban_time": unban_time_str,
            "unban_date": unban_date_str,
        },
        "result": formatted_lines,
    }


DASHBOARD_HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#09090b">
<title>Ban Check • Player Verification</title>
<style>
:root{
  --bg:#09090b;
  --surface:#111114;
  --surface-2:#18181c;
  --border:#27272a;
  --border-strong:#3f3f46;
  --text:#fafafa;
  --text-2:#a1a1aa;
  --text-3:#71717a;
  --accent:#2563eb;
  --accent-hover:#3b82f6;
  --accent-soft:rgba(37,99,235,.14);
  --ok:#10b981;
  --ok-soft:rgba(16,185,129,.12);
  --bad:#ef4444;
  --bad-soft:rgba(239,68,68,.12);
  --warn:#f59e0b;
  --warn-soft:rgba(245,158,11,.12);
}
*{box-sizing:border-box}
html{-webkit-font-smoothing:antialiased}
body{
  margin:0;background:var(--bg);color:var(--text);
  font:14px/1.55 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  min-height:100vh;
}
button,input{font:inherit;color:inherit}
button{cursor:pointer}
.topbar{
  border-bottom:1px solid var(--border);
  background:rgba(9,9,11,.9);backdrop-filter:blur(10px);
}
.topbar-inner{
  max-width:980px;margin:0 auto;padding:14px 20px;
  display:flex;align-items:center;justify-content:space-between;gap:12px;
}
.brand{display:flex;align-items:center;gap:10px}
.mark{
  width:32px;height:32px;border-radius:8px;background:var(--accent);color:#fff;
  display:grid;place-items:center;font-weight:700;font-size:12px;letter-spacing:.04em;
}
.brand-title{font-weight:600;font-size:15px;letter-spacing:-.01em}
.brand-sub{font-size:12px;color:var(--text-3)}
.pill{
  display:inline-flex;align-items:center;gap:7px;padding:5px 10px;border-radius:999px;
  font-size:12px;font-weight:500;background:var(--ok-soft);
  border:1px solid rgba(16,185,129,.28);color:#6ee7b7;
}
.dot{width:7px;height:7px;border-radius:50%;background:var(--ok)}
.container{max-width:980px;margin:0 auto;padding:28px 20px 48px}
.search-card{
  background:var(--surface);border:1px solid var(--border);border-radius:12px;
  padding:20px;margin-bottom:20px;
}
.search-card h1{margin:0 0 4px;font-size:19px;font-weight:600;letter-spacing:-.02em}
.search-card p{margin:0 0 16px;font-size:13px;color:var(--text-2)}
.search-row{display:flex;gap:10px}
.search-row input{
  flex:1;min-width:0;height:42px;padding:0 14px;background:var(--bg);
  border:1px solid var(--border);border-radius:8px;font-size:14px;outline:none;
}
.search-row input:focus{border-color:var(--accent-hover);box-shadow:0 0 0 3px var(--accent-soft)}
.search-row input::placeholder{color:var(--text-3)}
.btn{
  height:42px;padding:0 18px;border-radius:8px;border:1px solid transparent;
  font-size:13px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;
  transition:background .15s,border-color .15s,opacity .15s;
}
.btn-primary{background:var(--accent);color:#fff}
.btn-primary:hover:not(:disabled){background:var(--accent-hover)}
.btn-primary:disabled{opacity:.55;cursor:not-allowed}
.btn-ghost{background:var(--surface-2);border-color:var(--border);color:var(--text-2);height:32px;padding:0 11px;font-size:12px;font-weight:500}
.btn-ghost:hover{color:var(--text);border-color:var(--border-strong)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
.panel{
  background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:20px;
}
.panel-head{
  display:flex;align-items:center;justify-content:space-between;gap:10px;
  margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid var(--border);
}
.panel-title{margin:0;font-size:14px;font-weight:600}
.status-badge{
  display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;
  font-size:12px;font-weight:600;
}
.status-badge.ok{background:var(--ok-soft);border:1px solid rgba(16,185,129,.3);color:#6ee7b7}
.status-badge.bad{background:var(--bad-soft);border:1px solid rgba(239,68,68,.3);color:#fca5a5}
.status-badge.warn{background:var(--warn-soft);border:1px solid rgba(245,158,11,.3);color:#fcd34d}
.kv-list{display:grid;gap:10px}
.kv{
  display:flex;justify-content:space-between;align-items:center;gap:12px;
  padding:8px 0;border-bottom:1px solid var(--border);font-size:13px;
}
.kv:last-child{border-bottom:0;padding-bottom:0}
.kv span:first-child{color:var(--text-3)}
.kv strong{font-weight:600;text-align:right;word-break:break-word}
pre{
  margin:0;padding:14px;background:var(--bg);border:1px solid var(--border);border-radius:8px;
  font:12px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;color:#d4d4d8;
  white-space:pre-wrap;overflow-wrap:anywhere;max-height:320px;overflow:auto;
}
.empty{
  padding:36px 16px;text-align:center;color:var(--text-3);font-size:13px;
  background:var(--surface);border:1px dashed var(--border);border-radius:12px;
}
.ep-row{
  margin-top:20px;padding:14px 16px;background:var(--surface);border:1px solid var(--border);
  border-radius:10px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;
  font-size:12px;color:var(--text-2);
}
.ep-row code{
  font-family:ui-monospace,Consolas,monospace;color:#93c5fd;
  background:var(--bg);padding:4px 8px;border-radius:6px;border:1px solid var(--border);
}
.hidden{display:none!important}
@media(max-width:760px){.grid{grid-template-columns:1fr}.search-row{flex-direction:column}}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <div class="mark">BC</div>
      <div>
        <div class="brand-title">Ban Check API</div>
        <div class="brand-sub">Player Status &amp; Profile Lookup</div>
      </div>
    </div>
    <span class="pill"><span class="dot"></span>Operational</span>
  </div>
</header>

<main class="container">
  <section class="search-card">
    <h1>Verify Account Status</h1>
    <p>Enter a Free Fire player UID to retrieve live profile details and Anti-Hack ban status.</p>
    <form id="checkForm" class="search-row">
      <input id="uidInput" name="uid" inputmode="numeric" placeholder="Enter numeric UID (e.g. 7168597366)" required>
      <button id="submitBtn" class="btn btn-primary" type="submit">Check UID</button>
    </form>
  </section>

  <div id="emptyBox" class="empty">Enter a player UID above to inspect account status and formatted output.</div>

  <section id="resultGrid" class="grid hidden">
    <div class="panel">
      <div class="panel-head">
        <h2 class="panel-title">Account Summary</h2>
        <span id="banBadge" class="status-badge"></span>
      </div>
      <div id="kvList" class="kv-list"></div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <h2 class="panel-title">Formatted Output</h2>
        <div style="display:flex;gap:6px">
          <button id="toggleRaw" class="btn btn-ghost" type="button">View JSON</button>
          <button id="copyOut" class="btn btn-ghost" type="button">Copy</button>
        </div>
      </div>
      <pre id="outputPre"></pre>
    </div>
  </section>

  <div class="ep-row">
    <span>Endpoints: <code>GET /bancheck?uid=UID</code> &nbsp; <code>GET /bancheck?uid=UID&amp;format=text</code></span>
    <span>Maintained by {{ developer }}</span>
  </div>
</main>

<script>
const $=id=>document.getElementById(id);
let showJson=false, lastData=null;

function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

function renderOutput(){
  if(!lastData) return;
  const txt=Array.isArray(lastData.result)?lastData.result.join('\n'):(lastData.result||'');
  $('outputPre').textContent=showJson?JSON.stringify(lastData,null,2):txt;
  $('toggleRaw').textContent=showJson?'View Text':'View JSON';
}

$('toggleRaw').addEventListener('click',()=>{showJson=!showJson;renderOutput();});
$('copyOut').addEventListener('click',async()=>{
  if(!lastData) return;
  try{
    await navigator.clipboard.writeText($('outputPre').textContent);
    $('copyOut').textContent='Copied';
    setTimeout(()=>$('copyOut').textContent='Copy',1500);
  }catch{}
});

async function runCheck(uid){
  const btn=$('submitBtn');
  btn.disabled=true;btn.textContent='Checking...';
  try{
    const r=await fetch('/bancheck?uid='+encodeURIComponent(uid));
    const res=await r.json();
    if(!r.ok||res.error){
      lastData=res;showJson=true;
      $('emptyBox').classList.add('hidden');
      $('resultGrid').classList.remove('hidden');
      $('banBadge').className='status-badge bad';
      $('banBadge').textContent='Error';
      $('kvList').innerHTML='<div class="kv"><span>Message</span><strong>'+esc(res.error||'Request failed')+'</strong></div>';
      renderOutput();
      return;
    }
    lastData=res;
    const d=res.data||{};
    const st=d.status||'Unknown';
    $('emptyBox').classList.add('hidden');
    $('resultGrid').classList.remove('hidden');
    $('banBadge').className='status-badge '+(st==='Not Banned'?'ok':st==='Temporarily'?'warn':'bad');
    $('banBadge').textContent=st;
    const rows=[
      ['UID',d.uid],['Username',d.username],['Region',d.region],
      ['Level',d.level],['Likes',d.likes],['Status',st]
    ];
    if(d.ban_period) rows.push(['Ban Period',d.ban_period]);
    if(d.ban_date) rows.push(['Ban Date',d.ban_date]);
    if(d.since) rows.push(['Since',d.since]);
    if(d.unban_time) rows.push(['Unban Time',d.unban_time]);
    if(d.unban_date) rows.push(['Unban Date',d.unban_date]);
    $('kvList').innerHTML=rows.map(([k,v])=>'<div class="kv"><span>'+esc(k)+'</span><strong>'+esc(v ?? 'N/A')+'</strong></div>').join('');
    renderOutput();
  }catch(e){
    $('emptyBox').classList.remove('hidden');
    $('emptyBox').textContent='Network error while checking UID.';
  }finally{
    btn.disabled=false;btn.textContent='Check UID';
  }
}

$('checkForm').addEventListener('submit',e=>{
  e.preventDefault();
  const uid=$('uidInput').value.trim();
  if(uid) runCheck(uid);
});
</script>
</body>
</html>
"""


def _json_response(payload, status_code=200):
    return Response(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False),
        status=status_code,
        mimetype='application/json; charset=utf-8',
    )


@app.route('/', methods=['GET'])
def home():
    if request.args.get('format', '').lower() == 'json':
        return _json_response({
            "status": "online",
            "service": "Free Fire Ban Check & Info API",
            "developer": DEVELOPER_NAME,
            "usage": {
                "json": "/bancheck?uid=<PLAYER_UID>",
                "text": "/bancheck?uid=<PLAYER_UID>&format=text"
            },
            "endpoints": ["/bancheck", "/api/bancheck", "/check", "/health"]
        })
    return render_template_string(DASHBOARD_HTML, developer=DEVELOPER_NAME)


@app.route('/health', methods=['GET'])
def health():
    return _json_response({"status": "ok", "service": "bancheck", "developer": DEVELOPER_NAME})


@app.route('/bancheck', methods=['GET', 'POST'])
@app.route('/api/bancheck', methods=['GET', 'POST'])
@app.route('/check', methods=['GET', 'POST'])
def check_ban_status():
    body = request.get_json(silent=True) if request.method == 'POST' else None
    if isinstance(body, dict):
        uid = body.get('uid') or request.values.get('uid')
        output_format = str(body.get('format') or request.values.get('format') or 'json').lower()
    else:
        uid = request.values.get('uid')
        output_format = str(request.values.get('format') or 'json').lower()

    if not uid:
        return _json_response({"error": "UID parameter is required"}, 400)

    result = check_player_info(uid)
    if "error" in result:
        code = result.pop("_http_code", 404)
        return _json_response(result, code)

    if output_format in ('text', 'tree', 'raw'):
        res_val = result.get("result", "")
        plain = "\n".join(res_val) if isinstance(res_val, list) else str(res_val)
        return Response(plain, mimetype='text/plain; charset=utf-8')

    return _json_response(result)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    console.print(f"[bold green]Starting Free Fire Ban Check API by {DEVELOPER_NAME} on port {port}...[/bold green]")
    app.run(host='0.0.0.0', port=port, debug=False)
