# -*- coding: utf-8 -*-
# ==============================================================================
#  AURA FFX — Master Web System & Core Automation
#  Brand: AURA FFX | Mode: Battle Royale (BR Rank Glory) | Architecture: AIOHTTP Web
# ==============================================================================

import asyncio
import base64
import gzip
import hashlib
import hmac
import io
import itertools
import json
import os
import random
import re
import secrets
import signal
import socket
import ssl
import string
import struct
import sys
import time
import traceback
import uuid
import warnings
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

_IS_TERMUX = ("com.termux" in os.environ.get("PREFIX", "")) or os.path.exists("/data/data/com.termux") or hasattr(sys, "getandroidapilevel")

if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
else:
    try:
        import resource
        _soft_fd, _hard_fd = resource.getrlimit(resource.RLIMIT_NOFILE)
        _target_fd = min(65535, _hard_fd) if _hard_fd and _hard_fd > 0 else 65535
        if _soft_fd < _target_fd:
            resource.setrlimit(resource.RLIMIT_NOFILE, (_target_fd, _hard_fd))
    except Exception:
        pass
    if not _IS_TERMUX:
        try:
            import uvloop
            if "uvloop" not in type(asyncio.get_event_loop_policy()).__module__:
                uvloop.install()
        except Exception:
            pass

warnings.filterwarnings("ignore")
try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

import aiohttp
import aiohttp.web
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import httpx
from protobuf_decoder.protobuf_decoder import Parser

import JXEFF_pb2
import JXETeam_pb2
import thunderFF_pb2
import StartMatch_pb2
import reqClan_pb2
import infoClan_pb2
from message_ids import MESSAGE_ID_TO_NAME
from guest_generator import AccountGenerator, build_login_and_data_payloads, REGIONAL_IPS, canonical_region, registration_lang

# ==================== CONFIGURATION ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_HOST = "0.0.0.0"
WEB_PORT = int(os.environ.get("PORT", 20000))

ACCOUNTS_FILE = os.path.join(CURRENT_DIR, "accounts.json")
TOKEN_CACHE_FILE = os.path.join(CURRENT_DIR, "token_cache.json")
DEVICES_FILE = os.path.join(CURRENT_DIR, "devices.json")
GLORY_FILE = os.path.join(CURRENT_DIR, "glory.json")
CLAN_HISTORY_FILE = os.path.join(CURRENT_DIR, "clan_history.json")
USERS_FILE = os.path.join(CURRENT_DIR, "users.json")
COUPONS_FILE = os.path.join(CURRENT_DIR, "coupons.json")
NOTICES_FILE = os.path.join(CURRENT_DIR, "notices.json")
TEAMS_DIR = os.path.join(CURRENT_DIR, "teams")
TEMPLATES_DIR = os.path.join(CURRENT_DIR, "templates")
ASSETS_DIR = os.path.join(CURRENT_DIR, "assets")

os.makedirs(TEAMS_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(ASSETS_DIR, exist_ok=True)

TOKEN_CACHE_TTL = 21600
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
_ADMIN_PASSWORD_HASH = ""
RUNTIME_CONFIG_FILE = os.path.join(CURRENT_DIR, "runtime_config.json")
DEFAULT_BRAND = "AURA FFX"
DEFAULT_MAX_BOTS = 8
DEFAULT_PING_MIN = 10
import html as _html_mod
import ipaddress as _ipaddr
from urllib.parse import urlparse as _urlparse_mod


def _sanitize_brand(raw: str) -> str:
    return re.sub(r"[\r\n\t<>\"'`\\]+", " ", str(raw or DEFAULT_BRAND)).strip()[:36] or DEFAULT_BRAND


def _make_brand_slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(name or DEFAULT_BRAND)).strip("-") or "AURA-FFX"


def _is_blocked_host(hostname: str) -> bool:
    h = str(hostname or "").strip().lower().strip("[]")
    if not h or h in ("localhost", "0.0.0.0", "::1") or h.endswith((".local", ".internal")):
        return True
    try:
        ip = _ipaddr.ip_address(h)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return True
    except ValueError:
        pass
    return False


def _validate_public_http_url(raw: str) -> Optional[str]:
    s = str(raw or "").strip().rstrip("/")
    if not s:
        return ""
    try:
        p = _urlparse_mod(s)
        if p.scheme not in ("http", "https") or not p.hostname:
            return None
        if _is_blocked_host(p.hostname):
            return None
        port_part = f":{p.port}" if p.port else ""
        return f"{p.scheme}://{p.hostname}{port_part}"
    except Exception:
        return None


BRAND_NAME = _sanitize_brand(os.environ.get("BRAND_NAME", DEFAULT_BRAND))
_BRAND_SLUG = _make_brand_slug(BRAND_NAME)


def _apply_brand(content: str) -> str:
    safe_brand = _html_mod.escape(BRAND_NAME, quote=True)
    parts = BRAND_NAME.split(" ", 1)
    if len(parts) == 2:
        split_html = f"{_html_mod.escape(parts[0], quote=True)}<span> {_html_mod.escape(parts[1], quote=True)}</span>"
    else:
        split_html = safe_brand
    return (
        content
        .replace("AURA<span> FFX</span>", split_html)
        .replace("AURA FFX", safe_brand)
        .replace("AURA-FFX", _BRAND_SLUG)
    )


try:
    MAX_BOTS_PER_INSTANCE = max(1, min(32, int(os.environ.get("MAX_BOTS", str(DEFAULT_MAX_BOTS)))))
except Exception:
    MAX_BOTS_PER_INSTANCE = DEFAULT_MAX_BOTS
BOTS_PER_SQUAD = 4
MAX_LOGS = 200
MAX_HISTORY_POINTS = 40
UNLIMITED_CREDITS = MAX_BOTS_PER_INSTANCE
SESSION_TTL_SECONDS = 86400

_env_ka = _validate_public_http_url(os.environ.get("KEEP_ALIVE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "")
KEEP_ALIVE_URL = _env_ka if _env_ka else ""
try:
    KEEP_ALIVE_INTERVAL_MIN = max(1, min(60, int(os.environ.get("KEEP_ALIVE_INTERVAL_MIN", str(DEFAULT_PING_MIN)))))
except Exception:
    KEEP_ALIVE_INTERVAL_MIN = DEFAULT_PING_MIN
_env_clan = str(os.environ.get("AUTO_JOIN_CLAN_ID", "")).strip()
AUTO_JOIN_CLAN_ID = _env_clan if (_env_clan.isdigit() and 4 <= len(_env_clan) <= 20) else ""
_RUNTIME_CONFIG_LOADED_AT = 0
_RUNTIME_CONFIG_SOURCE = ""
_SELF_PING_TASK: Optional[asyncio.Task] = None
_LAST_PING_AT = 0
_LAST_PING_OK: Optional[bool] = None
_LAST_PING_STATUS = 0
_DELETED_SNAPSHOTS: Dict[str, dict] = {}

_LOGIN_FAILURES: Dict[str, List[float]] = {}
_LOGIN_LOCKOUTS: Dict[str, float] = {}
_LOGIN_GLOBAL_FAILURES: List[float] = []
_LOGIN_LOCK_ESCALATION: Dict[str, int] = {}
_VALID_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SENSITIVE_FIELDS = frozenset({
    "password", "auth_password", "token", "jwt_token",
    "access_token", "aes_ak", "iv_i",
})

# Battle Royale Configuration (Strictly BR Mode)
BR_MODE_ID = 1
BR_MAP_ID = 1

TEAM_MODE = True
TEAM_SIZE = 4
TEAM_BOTS = 4
START_MATCH_INTERVAL = 0.15
NEW_MATCH_DELAY = 6.0
MAX_MATCH_DURATION = 1500
MATCH_IDLE_TIMEOUT = 30.0

TEAM_PEER_WAIT_TIMEOUT = 10.0
TEAM_CREATE_WAIT = 0.2
TEAM_INVITE_CYCLE_WAIT = 0.2
TEAM_INVITE_MAX_TIME = 30.0
TEAM_HEARTBEAT_INTERVAL = 0.8
TEAM_IDLE_ITERS_TEAM = 120
TEAM_MEMBER_START_DELAY = 0.15
TEAM_FINAL_WAIT = 0.1
TEAM_READY_DELAY = 0.1

# AES & Keystreams
AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"
KEYSTREAM = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
])

HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
API_KEY = HEX_KEY.encode()

REGION_LANG = {
    "ME": "ar", "IND": "hi", "ID": "id", "VN": "vi", "TH": "th", "BD": "bn",
    "PK": "ur", "TW": "zh", "RU": "ru", "CIS": "ru", "SAC": "es", "BR": "pt",
    "NA": "es", "SG": "en", "US": "es", "EU": "de", "EUROPE": "de", "LK": "en"
}

REGION_CLIENT_URLS = {
    "IND": "https://clientbp.freefireind.in",
    "BR": "https://client.us.freefiremobile.com",
    "US": "https://client.us.freefiremobile.com",
    "NA": "https://client.us.freefiremobile.com",
    "SAC": "https://client.us.freefiremobile.com",
}


def _default_client_url(region: str = "BD") -> str:
    return REGION_CLIENT_URLS.get(canonical_region(region), "https://clientbp.ppmainecoonghj.com")


def _normalize_server_url(url: Optional[str], region: str = "BD") -> str:
    reg = canonical_region(region)
    u = str(url or "").strip().rstrip("/")
    if reg == "IND":
        if not u or "client.ind.freefiremobile.com" in u or "ppmainecoonghj.com" in u:
            return "https://clientbp.freefireind.in"
    elif reg in ("BR", "US", "NA", "SAC"):
        if not u or "ppmainecoonghj.com" in u:
            return "https://client.us.freefiremobile.com"
    return u or _default_client_url(reg)


_sessions: Dict[str, dict] = {}
_team_states: Dict[str, dict] = {}
_global_match_counter: Dict[str, int] = {}
_global_match_lock = asyncio.Lock()


# ==================== TERMINAL OUTPUT & LOGGING ====================
class Colors:
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    WHITE = "\033[97m"
    RESET = "\033[0m"


def print_colored(text: str, color: str = Colors.WHITE):
    print(f"{color}{text}{Colors.RESET}", flush=True)


def print_success(text: str):
    print_colored(f"[JXE OK] {text}", Colors.GREEN)


def print_error(text: str):
    print_colored(f"[JXE ERR] {text}", Colors.RED)


def print_warning(text: str):
    print_colored(f"[JXE WARN] {text}", Colors.YELLOW)


def print_info(text: str):
    print_colored(f"[JXE INFO] {text}", Colors.CYAN)


# ==================== BOT STATE ====================
class BotState:
    def __init__(self):
        self.accounts: Dict[str, dict] = {}
        self.account_credentials: Dict[str, dict] = {}
        self.account_workers: Dict[str, asyncio.Task] = {}
        self.auth_to_game_id: Dict[str, str] = {}
        self.game_to_auth_id: Dict[str, str] = {}
        self.writers: Dict[str, list] = {}
        self.logs: List[dict] = []
        self.total_matches = 0
        self.matches_started = 0
        self.total_exp_gained = 0
        self.create_progress: List[str] = []
        self.creating = False
        self.create_meta: Dict[str, Any] = {
            "active": False,
            "step": 0,
            "done": 0,
            "total": 4,
            "region": "BD",
            "clan_id": "",
            "started_at": 0.0,
            "stage_text": "Idle",
        }
        self.start_time = time.time()
        self.paused: set = set()
        self.on_match_complete_cb = None

    def log(self, msg: str, level: str = "info"):
        try:
            t = datetime.now().strftime("%H:%M:%S")
            self.logs.append({"t": time.time(), "time": t, "message": str(msg), "level": level})
            if len(self.logs) > MAX_LOGS:
                self.logs = self.logs[-MAX_LOGS:]
            lvl = (level or "info").lower()
            color = Colors.CYAN if lvl == "info" else (Colors.GREEN if lvl in ("success", "ok") else (Colors.RED if lvl == "error" else Colors.YELLOW))
            print_colored(f"[{t}] [JXE-{lvl.upper()}] {msg}", color)
        except Exception:
            pass

    def _resolve_uid(self, uid: Any) -> str:
        s = str(uid)
        if s in self.accounts:
            return s
        mapped = self.auth_to_game_id.get(s)
        if mapped and mapped in self.accounts:
            return mapped
        mapped2 = self.game_to_auth_id.get(s)
        if mapped2 and mapped2 in self.accounts:
            return mapped2
        return mapped or s

    def get_account(self, uid: Any) -> dict:
        if not uid:
            return {}
        return self.accounts.get(self._resolve_uid(uid), {})

    def register_account(self, uid, nickname, region="BD", level=1, exp=0,
                         likes=0, token=None, auth_uid=None, group_id=None, clan_id=None):
        uid = str(uid)
        auth_s = str(auth_uid) if auth_uid else None
        existing = dict(self.accounts.get(uid, {}))
        if auth_s and auth_s != uid and auth_s in self.accounts:
            old_rec = self.accounts.pop(auth_s)
            for k, v in old_rec.items():
                existing.setdefault(k, v)
        if auth_s:
            self.auth_to_game_id[auth_s] = uid
            self.game_to_auth_id[uid] = auth_s
            if auth_s in self.paused:
                self.paused.add(uid)
        prev_status = existing.get("status")
        cur_status = prev_status if prev_status in ("PAUSED", "IN_MATCH", "SEARCHING", "IN_TEAM") else "ONLINE"
        self.accounts[uid] = {
            "uid": uid,
            "account_id": uid,
            "nickname": nickname,
            "region": region,
            "level": level,
            "exp": exp,
            "likes": likes,
            "token": token or existing.get("token"),
            "auth_uid": auth_s or existing.get("auth_uid"),
            "group_id": group_id or existing.get("group_id"),
            "clan_id": clan_id or existing.get("clan_id"),
            "status": cur_status,
            "current_exp": exp,
            "initial_exp": existing.get("initial_exp", exp),
            "gained_exp": existing.get("gained_exp", 0),
            "matches": existing.get("matches", 0),
            "matches_played": existing.get("matches", 0),
            "active_matches": existing.get("active_matches", 0),
            "last_match_time": existing.get("last_match_time", "Ready"),
            "is_paused": (cur_status == "PAUSED"),
            "updated_at": time.time(),
        }

    def update_status(self, uid, status, matches=None):
        key = self._resolve_uid(uid)
        if key in self.accounts:
            self.accounts[key]["status"] = status
            if matches is not None:
                self.accounts[key]["active_matches"] = int(matches)
            self.accounts[key]["is_paused"] = (status == "PAUSED")
            self.accounts[key]["updated_at"] = time.time()

    def update_exp(self, uid, exp, level=None):
        key = self._resolve_uid(uid)
        if key in self.accounts:
            a = self.accounts[key]
            old = a.get("current_exp", 0)
            if exp > old:
                diff = exp - old
                a["gained_exp"] = a.get("gained_exp", 0) + diff
                self.total_exp_gained += diff
            a["current_exp"] = exp
            a["exp"] = exp
            if level:
                a["level"] = level
            a["updated_at"] = time.time()

    def increment_match(self, uid):
        self.total_matches += 1
        key = self._resolve_uid(uid)
        if key in self.accounts:
            m = self.accounts[key].get("matches", 0) + 1
            self.accounts[key]["matches"] = m
            self.accounts[key]["matches_played"] = m
            self.accounts[key]["last_match_time"] = datetime.now().strftime("%H:%M:%S")
            self.accounts[key]["updated_at"] = time.time()

    def increment_match_started(self):
        self.matches_started += 1

    def is_paused(self, uid: str) -> bool:
        s = str(uid)
        key = self._resolve_uid(s)
        alt = self.game_to_auth_id.get(key)
        return (s in self.paused) or (key in self.paused) or (bool(alt) and alt in self.paused)

    def toggle_pause(self, uid: str, state: Optional[bool] = None) -> bool:
        s = str(uid)
        key = self._resolve_uid(s)
        alt = self.game_to_auth_id.get(key)
        if state is None:
            state = not self.is_paused(s)
        targets = {x for x in (s, key, alt) if x}
        if state:
            self.paused.update(targets)
            self.update_status(key, "PAUSED")
        else:
            self.paused.difference_update(targets)
            self.update_status(key, "ONLINE")
        try:
            br_engine.sync_uid_pause(targets, state)
        except Exception:
            pass
        return state

    def register_writer(self, uid, w):
        self.writers.setdefault(str(uid), []).append(w)

    def unregister_writer(self, uid, w):
        try:
            self.writers.get(str(uid), []).remove(w)
        except Exception:
            pass

    def close_writers_for_account(self, uid):
        for w in list(self.writers.get(str(uid), [])):
            try:
                w.close()
            except Exception:
                pass
        self.writers[str(uid)] = []


bot_state = BotState()

import br_engine
br_engine.set_bot_state(bot_state)


# ==================== GLORY PERSISTENCE ====================
_glory_memo: Optional[int] = None


def _load_glory() -> int:
    global _glory_memo
    if _glory_memo is not None:
        return _glory_memo
    if os.path.exists(GLORY_FILE):
        try:
            with open(GLORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                _glory_memo = int(data.get("glory", 0))
                return _glory_memo
        except Exception:
            pass
    return 0


def _save_glory(n: int) -> None:
    global _glory_memo
    _glory_memo = int(n)
    _atomic_write_json(GLORY_FILE, {"glory": n, "updated_at": datetime.now().isoformat()}, separators=(",", ":"))


async def add_glory(n: int = 1) -> int:
    cur = _load_glory()
    new_val = cur + n
    _save_glory(new_val)
    bot_state.log(f"[GLORY] Updated: {cur} -> {new_val} (+{n})", "success")
    return new_val


# ==================== MATCH COUNTERS ====================
async def _inc_match(uid: str) -> int:
    async with _global_match_lock:
        val = _global_match_counter.get(str(uid), 0) + 1
        _global_match_counter[str(uid)] = val
        return val


async def _dec_match(uid: str) -> int:
    async with _global_match_lock:
        val = max(0, _global_match_counter.get(str(uid), 0) - 1)
        _global_match_counter[str(uid)] = val
        return val


async def _get_match_count(uid: str) -> int:
    async with _global_match_lock:
        return _global_match_counter.get(str(uid), 0)


async def _get_total_match_count() -> int:
    async with _global_match_lock:
        return sum(_global_match_counter.values())


# ==================== USERS, COUPONS & SECURITY HELPERS ====================
def _atomic_write_json(path: str, data: Any, indent: Optional[int] = None, separators: Optional[Tuple[str, str]] = None) -> None:
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            if separators is not None:
                json.dump(data, f, separators=separators)
            else:
                json.dump(data, f, indent=indent)
        os.replace(tmp, path)
    except Exception:
        pass


def _is_https(request) -> bool:
    proto = str(request.headers.get("X-Forwarded-Proto", "")).split(",")[0].strip().lower()
    return request.scheme == "https" or proto == "https"


_TRUST_CLOUDFLARE = os.environ.get("TRUST_CLOUDFLARE", "").strip().lower() in ("1", "true", "yes")
_BG_TASKS: set = set()


def _spawn_bg_task(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return task


def _json_etag_response(request, data: dict) -> aiohttp.web.Response:
    raw = json.dumps(data, separators=(",", ":"), default=str).encode("utf-8")
    etag = f'"{hashlib.blake2b(raw, digest_size=8).hexdigest()}"'
    if request.headers.get("If-None-Match") == etag:
        return aiohttp.web.Response(status=304, headers={"ETag": etag})
    return aiohttp.web.Response(body=raw, content_type="application/json", headers={"ETag": etag})


def _prune_ephemeral_caches() -> None:
    now = time.time()
    # Login rate-limit tables (prevent unbounded IP growth under scanners)
    window_start = now - 120.0
    for ip in list(_LOGIN_FAILURES.keys()):
        recent = [t for t in _LOGIN_FAILURES.get(ip, []) if t > window_start]
        if recent:
            _LOGIN_FAILURES[ip] = recent
        else:
            _LOGIN_FAILURES.pop(ip, None)
    for ip in [k for k, v in _LOGIN_LOCKOUTS.items() if v <= now]:
        _LOGIN_LOCKOUTS.pop(ip, None)
        _LOGIN_LOCK_ESCALATION.pop(ip, None)
    if len(_LOGIN_FAILURES) > 2048:
        for ip in list(_LOGIN_FAILURES.keys())[:len(_LOGIN_FAILURES) - 1024]:
            _LOGIN_FAILURES.pop(ip, None)
    # Deleted-squad undo snapshots
    for tk in [k for k, v in _DELETED_SNAPSHOTS.items() if float(v.get("expires_at", 0)) <= now]:
        _DELETED_SNAPSHOTS.pop(tk, None)
    # Expired sessions
    for sk in [k for k, v in _sessions.items() if float(v.get("expires", 0)) <= now]:
        _sessions.pop(sk, None)
    # Bounded DNS / version / clan caches
    for cache_d, max_sz in ((_APP_DNS_CACHE, 256), (_VER_CACHE, 64), (_clan_info_cache, 128), (_clan_match_refresh_ts, 256)):
        if len(cache_d) > max_sz:
            for ck in list(cache_d.keys())[:len(cache_d) - max_sz]:
                cache_d.pop(ck, None)


def _client_ip(request) -> str:
    if _TRUST_CLOUDFLARE:
        cf = request.headers.get("CF-Connecting-IP", "").strip()
        if cf:
            return cf
    xff_raw = request.headers.get("X-Forwarded-For", "").strip()
    if xff_raw:
        # Use rightmost proxy-appended IP to prevent spoofing via leftmost client header
        parts = [p.strip() for p in xff_raw.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return str(request.remote or "unknown")


def _check_login_rate_limit(ip: str) -> Tuple[bool, int]:
    now = time.time()
    lock_until = _LOGIN_LOCKOUTS.get(ip, 0.0)
    if lock_until > now:
        return False, max(1, int(lock_until - now))
    window_start = now - 60.0
    _LOGIN_GLOBAL_FAILURES[:] = [t for t in _LOGIN_GLOBAL_FAILURES if t > window_start]
    if len(_LOGIN_GLOBAL_FAILURES) >= 30:
        return False, 60
    fails = [t for t in _LOGIN_FAILURES.get(ip, []) if t > window_start]
    _LOGIN_FAILURES[ip] = fails
    if len(fails) >= 5:
        esc = _LOGIN_LOCK_ESCALATION.get(ip, 0) + 1
        _LOGIN_LOCK_ESCALATION[ip] = esc
        dur = 60 if esc == 1 else (300 if esc == 2 else 900)
        _LOGIN_LOCKOUTS[ip] = now + dur
        return False, dur
    return True, 0


def _record_login_failure(ip: str) -> None:
    now = time.time()
    _LOGIN_FAILURES.setdefault(ip, []).append(now)
    _LOGIN_GLOBAL_FAILURES.append(now)


def _reset_login_failures(ip: str) -> None:
    _LOGIN_FAILURES.pop(ip, None)
    _LOGIN_LOCKOUTS.pop(ip, None)
    _LOGIN_LOCK_ESCALATION.pop(ip, None)


def _hash_admin_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(str(pw).encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=64)
    return f"{salt}:{dk.hex()}"


def _verify_password_hash(provided: str, stored: str) -> bool:
    if not stored or ":" not in stored or not isinstance(provided, str):
        return False
    try:
        salt_s, hex_h = stored.split(":", 1)
        dk = hashlib.scrypt(provided.encode("utf-8"), salt=salt_s.encode("utf-8"), n=16384, r=8, p=1, dklen=64)
        return hmac.compare_digest(dk.hex(), hex_h)
    except Exception:
        return False


def _is_admin_configured() -> bool:
    return bool(ADMIN_PASSWORD or _ADMIN_PASSWORD_HASH)


def _admin_password_source() -> str:
    if ADMIN_PASSWORD:
        return "env"
    if _ADMIN_PASSWORD_HASH:
        return "file_or_setup"
    return "unset"


def _verify_admin_password(provided: str) -> bool:
    if not isinstance(provided, str) or not provided:
        return False
    if ADMIN_PASSWORD:
        return hmac.compare_digest(provided.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
    return _verify_password_hash(provided, _ADMIN_PASSWORD_HASH)


def _parse_mamun_config(raw_text: str) -> dict:
    text = str(raw_text or "").lstrip("\ufeff").strip()
    if not text:
        return {}
    if text.startswith("{"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Invalid JSON config object")
        return parsed
    out: Dict[str, str] = {}
    for line in text.splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        k, v = trimmed.split("=", 1)
        key = k.strip().upper()
        val = v.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        if key:
            out[key] = val
    return out


def _get_public_settings() -> dict:
    return {
        "brand_name": BRAND_NAME,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "keep_alive_url": KEEP_ALIVE_URL,
        "keep_alive_interval_min": KEEP_ALIVE_INTERVAL_MIN,
        "auto_join_clan_id": AUTO_JOIN_CLAN_ID,
        "self_ping_enabled": bool(KEEP_ALIVE_URL),
        "admin_password_source": _admin_password_source(),
        "last_upload_at": _RUNTIME_CONFIG_LOADED_AT,
        "last_upload_file": _RUNTIME_CONFIG_SOURCE,
    }


def _save_runtime_config() -> None:
    payload = {
        "brand_name": BRAND_NAME,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "keep_alive_url": KEEP_ALIVE_URL,
        "keep_alive_interval_min": KEEP_ALIVE_INTERVAL_MIN,
        "auto_join_clan_id": AUTO_JOIN_CLAN_ID,
        "admin_password_hash": _ADMIN_PASSWORD_HASH,
        "last_upload_at": _RUNTIME_CONFIG_LOADED_AT,
        "last_upload_file": _RUNTIME_CONFIG_SOURCE,
    }
    try:
        _atomic_write_json(RUNTIME_CONFIG_FILE, payload, indent=2)
    except Exception:
        pass


def _load_runtime_config() -> None:
    global BRAND_NAME, _BRAND_SLUG, MAX_BOTS_PER_INSTANCE, UNLIMITED_CREDITS
    global KEEP_ALIVE_URL, KEEP_ALIVE_INTERVAL_MIN, AUTO_JOIN_CLAN_ID
    global _ADMIN_PASSWORD_HASH, _RUNTIME_CONFIG_LOADED_AT, _RUNTIME_CONFIG_SOURCE
    if not os.path.exists(RUNTIME_CONFIG_FILE):
        return
    try:
        with open(RUNTIME_CONFIG_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return
        if d.get("brand_name"):
            BRAND_NAME = _sanitize_brand(d["brand_name"])
            _BRAND_SLUG = _make_brand_slug(BRAND_NAME)
        if d.get("max_bots"):
            try:
                MAX_BOTS_PER_INSTANCE = max(1, min(32, int(d["max_bots"])))
                UNLIMITED_CREDITS = MAX_BOTS_PER_INSTANCE
            except Exception:
                pass
        if "keep_alive_url" in d:
            v = _validate_public_http_url(str(d.get("keep_alive_url") or ""))
            if v is not None:
                KEEP_ALIVE_URL = v
        if d.get("keep_alive_interval_min"):
            try:
                KEEP_ALIVE_INTERVAL_MIN = max(1, min(60, int(d["keep_alive_interval_min"])))
            except Exception:
                pass
        cid = str(d.get("auto_join_clan_id") or "").strip()
        if not cid or (cid.isdigit() and 4 <= len(cid) <= 20):
            AUTO_JOIN_CLAN_ID = cid
        if isinstance(d.get("admin_password_hash"), str) and ":" in d["admin_password_hash"]:
            _ADMIN_PASSWORD_HASH = d["admin_password_hash"]
        _RUNTIME_CONFIG_LOADED_AT = int(d.get("last_upload_at") or 0)
        _RUNTIME_CONFIG_SOURCE = str(d.get("last_upload_file") or "")[:64]
    except Exception:
        pass


def _apply_settings_map(raw_map: dict, source_label: str) -> Tuple[List[str], List[str], bool]:
    global BRAND_NAME, _BRAND_SLUG, MAX_BOTS_PER_INSTANCE, UNLIMITED_CREDITS
    global KEEP_ALIVE_URL, KEEP_ALIVE_INTERVAL_MIN, AUTO_JOIN_CLAN_ID
    global _ADMIN_PASSWORD_HASH, _RUNTIME_CONFIG_LOADED_AT, _RUNTIME_CONFIG_SOURCE
    applied: List[str] = []
    skipped: List[str] = []
    ping_changed = False
    for k, raw_v in (raw_map or {}).items():
        key = str(k or "").strip().upper()
        val = str("" if raw_v is None else raw_v).strip()
        if not key:
            continue
        if key in ("KEEP_ALIVE_URL", "RENDER_EXTERNAL_URL"):
            if not val:
                KEEP_ALIVE_URL = ""
                ping_changed = True
                applied.append("KEEP_ALIVE_URL")
            else:
                clean = _validate_public_http_url(val)
                if clean is None:
                    skipped.append(f"{key} (invalid or private URL)")
                else:
                    KEEP_ALIVE_URL = clean
                    ping_changed = True
                    applied.append("KEEP_ALIVE_URL")
        elif key == "KEEP_ALIVE_INTERVAL_MIN":
            try:
                KEEP_ALIVE_INTERVAL_MIN = max(1, min(60, int(val)))
                ping_changed = True
                applied.append("KEEP_ALIVE_INTERVAL_MIN")
            except Exception:
                skipped.append(f"{key} (must be 1-60)")
        elif key == "MAX_BOTS":
            try:
                MAX_BOTS_PER_INSTANCE = max(1, min(32, int(val)))
                UNLIMITED_CREDITS = MAX_BOTS_PER_INSTANCE
                applied.append("MAX_BOTS")
            except Exception:
                skipped.append(f"{key} (must be 1-32)")
        elif key == "BRAND_NAME":
            if val:
                BRAND_NAME = _sanitize_brand(val)
                _BRAND_SLUG = _make_brand_slug(BRAND_NAME)
                applied.append("BRAND_NAME")
            else:
                skipped.append(f"{key} (empty)")
        elif key == "AUTO_JOIN_CLAN_ID":
            if not val or (val.isdigit() and 4 <= len(val) <= 20):
                AUTO_JOIN_CLAN_ID = val
                applied.append("AUTO_JOIN_CLAN_ID")
            else:
                skipped.append(f"{key} (digits 4-20)")
        elif key == "ADMIN_PASSWORD":
            if not val:
                continue
            if ADMIN_PASSWORD:
                skipped.append("ADMIN_PASSWORD (locked by server env)")
            elif len(val) < 6:
                skipped.append("ADMIN_PASSWORD (min 6 chars)")
            else:
                _ADMIN_PASSWORD_HASH = _hash_admin_password(val)
                applied.append("ADMIN_PASSWORD")
        else:
            skipped.append(f"{key} (unsupported)")
    if applied and source_label:
        _RUNTIME_CONFIG_LOADED_AT = int(time.time())
        _RUNTIME_CONFIG_SOURCE = re.sub(r"[^A-Za-z0-9._-]", "", str(source_label))[:64] or "file.mamun"
        _save_runtime_config()
    return applied, skipped, ping_changed


_load_runtime_config()


def _sanitize_account(acc: dict) -> dict:
    return {k: v for k, v in acc.items() if k not in _SENSITIVE_FIELDS}


def _sanitize_team_accounts(accounts: list) -> list:
    out = []
    for a in accounts:
        if isinstance(a, dict):
            out.append({
                "uid": str(a.get("uid") or ""),
                "account_id": str(a.get("account_id") or ""),
                "nickname": str(a.get("nickname") or ""),
                "level": int(a.get("level") or 2),
                "exp": int(a.get("exp") or 48),
                "region": str(a.get("region") or ""),
            })
    return out


async def _read_json(request) -> Tuple[Optional[dict], Optional[aiohttp.web.Response]]:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            return None, aiohttp.web.json_response({"ok": False, "error": "Invalid JSON object"}, status=400)
        return body, None
    except Exception:
        return None, aiohttp.web.json_response({"ok": False, "error": "Invalid JSON body"}, status=400)


def _default_admin_record() -> dict:
    return {
        "is_admin": True,
        "credits": MAX_BOTS_PER_INSTANCE,
        "unlimited": False,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "guilds": [],
        "created": time.time(),
    }


def load_users() -> dict:
    if not os.path.exists(USERS_FILE):
        default_users = {"admin": _default_admin_record()}
        save_users(default_users)
        return default_users
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
        # Keep admin record without storing plaintext/hashed ADMIN_PASSWORD on disk
        adm = data.get("admin") if isinstance(data.get("admin"), dict) else {}
        data["admin"] = {
            "is_admin": True,
            "credits": MAX_BOTS_PER_INSTANCE,
            "unlimited": False,
            "max_bots": MAX_BOTS_PER_INSTANCE,
            "guilds": adm.get("guilds", []) if isinstance(adm.get("guilds"), list) else [],
            "created": adm.get("created", time.time()),
        }
        return data
    except Exception:
        return {"admin": _default_admin_record()}


def save_users(users: dict):
    _atomic_write_json(USERS_FILE, users, indent=2)


def load_coupons() -> dict:
    if not os.path.exists(COUPONS_FILE):
        return {}
    try:
        with open(COUPONS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_coupons(coupons: dict):
    _atomic_write_json(COUPONS_FILE, coupons, indent=2)


def load_notices() -> list:
    if not os.path.exists(NOTICES_FILE):
        return []
    try:
        with open(NOTICES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_notices(notices: list):
    _atomic_write_json(NOTICES_FILE, notices, indent=2)


def _hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return f"pbkdf2${salt}${dk}"


def _make_session_token() -> str:
    return secrets.token_urlsafe(32)


def _create_admin_session() -> str:
    now = time.time()
    # Prune expired sessions
    expired = [k for k, v in _sessions.items() if float(v.get("expires", 0)) <= now]
    for k in expired:
        _sessions.pop(k, None)
    tok = _make_session_token()
    _sessions[tok] = {
        "username": "admin",
        "is_admin": True,
        "created": now,
        "expires": now + SESSION_TTL_SECONDS,
    }
    return tok


def _set_session_cookie(resp: aiohttp.web.Response, request, token: str) -> None:
    resp.set_cookie(
        "session",
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="Lax",
        secure=_is_https(request),
        path="/",
    )


def _current_user(request):
    token = request.cookies.get("session")
    if not token:
        return None
    sess = _sessions.get(token)
    if not sess:
        return None
    if float(sess.get("expires", 0)) <= time.time():
        _sessions.pop(token, None)
        return None
    if not sess.get("is_admin"):
        return None
    return sess


def _require_admin(request) -> Tuple[Optional[dict], Optional[aiohttp.web.Response]]:
    s = _current_user(request)
    if not s or not s.get("is_admin"):
        return None, aiohttp.web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    return s, None


# ==================== TEAMS STORAGE ====================
def _next_unique_group_id(clan_id: str) -> str:
    base = str(clan_id).strip()
    if not os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}.json")) and not any(
        f.startswith(f"group_{base}_") and f.endswith(".json") for f in os.listdir(TEAMS_DIR)
    ):
        return base
    idx = 2 if os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}.json")) else 1
    while os.path.exists(os.path.join(TEAMS_DIR, f"group_{base}_{idx}.json")):
        idx += 1
    return f"{base}_{idx}"


_teams_memo: Optional[list] = None
_teams_memo_time: float = 0.0
_TEAMS_MEMO_TTL = 2.5


def _invalidate_teams_memo():
    global _teams_memo, _teams_memo_time
    _teams_memo = None
    _teams_memo_time = 0.0


def save_team_file(clan_id: str, region: str, accounts: list, group_id: Optional[str] = None, owner_username: Optional[str] = None) -> str:
    safe_clan = re.sub(r"[^0-9]", "", str(clan_id or "")) or "0"
    raw_gid = str(group_id).strip() if group_id else _next_unique_group_id(safe_clan)
    gid = re.sub(r"[^A-Za-z0-9_-]", "", raw_gid)[:64] or _next_unique_group_id(safe_clan)
    base_dir = os.path.realpath(TEAMS_DIR)
    path = os.path.realpath(os.path.join(TEAMS_DIR, f"group_{gid}.json"))
    if not path.startswith(base_dir + os.sep):
        raise ValueError("Invalid group_id")
    data = {
        "clan_id": safe_clan,
        "region": str(region).upper(),
        "group_id": gid,
        "owner_username": str(owner_username or "admin"),
        "created_at": time.time(),
        "accounts": accounts,
    }
    _atomic_write_json(path, data, indent=2)
    _invalidate_teams_memo()
    return gid


def load_all_team_files() -> list:
    global _teams_memo, _teams_memo_time
    now = time.time()
    if _teams_memo is not None and (now - _teams_memo_time) < _TEAMS_MEMO_TTL:
        return [dict(t) for t in _teams_memo]
    teams = []
    if not os.path.exists(TEAMS_DIR):
        return teams
    for f in os.listdir(TEAMS_DIR):
        if f.startswith("group_") and f.endswith(".json"):
            try:
                with open(os.path.join(TEAMS_DIR, f), "r", encoding="utf-8") as fp:
                    d = json.load(fp)
                    accs = d.get("accounts", [])
                    if accs:
                        d["uids"] = [str(a.get("uid")) for a in accs if a.get("uid")]
                        d["account_ids"] = [str(a.get("account_id")) for a in accs if a.get("account_id")]
                        d["count"] = len(accs)
                        teams.append(d)
            except Exception:
                pass
    _teams_memo = teams
    _teams_memo_time = now
    return [dict(t) for t in teams]


# ==================== TOKEN CACHE & DEVICES (LEVEL-UP-OUT) ====================
_token_cache_memo: Dict[str, Any] = {}
_token_cache_memo_time: float = 0.0
_TOKEN_CACHE_MEMO_TTL = 60.0

def _json_serializer(obj):
    if isinstance(obj, (bytes, bytearray)):
        return {"__bytes_hex__": bytes(obj).hex()}
    raise TypeError(f"Type {type(obj)} not serializable")

def _json_deserializer(obj):
    if isinstance(obj, dict):
        if "__bytes_hex__" in obj and len(obj) == 1:
            try:
                return bytes.fromhex(obj["__bytes_hex__"])
            except Exception:
                return b""
        return {k: _json_deserializer(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_deserializer(x) for x in obj]
    return obj

def _load_token_cache() -> dict:
    global _token_cache_memo, _token_cache_memo_time
    now = time.time()
    if _token_cache_memo and (now - _token_cache_memo_time) < _TOKEN_CACHE_MEMO_TTL:
        return _token_cache_memo
    if os.path.exists(TOKEN_CACHE_FILE):
        try:
            with open(TOKEN_CACHE_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
            if content:
                parsed = _json_deserializer(json.loads(content))
                if isinstance(parsed, dict):
                    _token_cache_memo = parsed
                    _token_cache_memo_time = now
                    return parsed
        except Exception:
            pass
    return {}


def _save_token_cache(cache: dict) -> None:
    global _token_cache_memo, _token_cache_memo_time
    try:
        tmp = TOKEN_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, separators=(",", ":"), default=_json_serializer)
        os.replace(tmp, TOKEN_CACHE_FILE)
        _token_cache_memo = cache
        _token_cache_memo_time = time.time()
    except Exception:
        pass


def cache_get(uid: str) -> Optional[dict]:
    cache = _load_token_cache()
    entry = cache.get(str(uid))
    if not entry:
        return None
    ts = entry.get("cached_at") or entry.get("timestamp") or 0
    if time.time() - ts > TOKEN_CACHE_TTL:
        del cache[str(uid)]
        _save_token_cache(cache)
        return None
    if isinstance(entry.get("aes_ak"), str) and entry["aes_ak"]:
        try: entry["aes_ak"] = bytes.fromhex(entry["aes_ak"])
        except Exception: entry["aes_ak"] = AES_KEY
    if isinstance(entry.get("iv_i"), str) and entry["iv_i"]:
        try: entry["iv_i"] = bytes.fromhex(entry["iv_i"])
        except Exception: entry["iv_i"] = AES_IV
    return entry


def cache_set(uid: str, data: dict) -> None:
    cache = _load_token_cache()
    entry = dict(data)
    jitter = random.uniform(-TOKEN_CACHE_TTL * 0.20, TOKEN_CACHE_TTL * 0.20)
    now_t = time.time() + jitter
    entry["timestamp"] = now_t
    entry["cached_at"] = now_t
    cache[str(uid)] = entry
    _save_token_cache(cache)


def cache_invalidate(uid: str) -> None:
    cache = _load_token_cache()
    if str(uid) in cache:
        del cache[str(uid)]
        _save_token_cache(cache)


def _get_device_for_uid(uid: str, region: str = "BD") -> dict:
    devs = {}
    if os.path.exists(DEVICES_FILE):
        try:
            with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    devs = d
        except Exception:
            devs = {}
    k = str(uid)
    reg = canonical_region(region)
    reg_ips = REGIONAL_IPS.get(reg, REGIONAL_IPS["BD"])
    if k in devs and isinstance(devs[k], dict) and devs[k].get("unique_device_id"):
        cip = str(devs[k].get("client_ip") or "")
        is_bd_or_asian_ip = cip.startswith(("103.", "27.", "202.", "110."))
        if (not cip) or (reg in ("ME", "BR", "NA", "US", "SAC", "EUROPE", "CIS", "RU") and is_bd_or_asian_ip):
            devs[k]["client_ip"] = random.choice(reg_ips)
            try:
                tmp = DEVICES_FILE + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(devs, f, indent=2)
                os.replace(tmp, DEVICES_FILE)
            except Exception:
                pass
        return devs[k]
    nd = {
        "unique_device_id": f"Google|{uuid.uuid4()}",
        "client_ip": random.choice(reg_ips),
        "brand": "samsung",
        "model": "samsung SM-E135F",
        "gpu_renderer": "Mali-G52",
        "system_software": "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
    }
    devs[k] = nd
    try:
        tmp = DEVICES_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(devs, f, indent=2)
        os.replace(tmp, DEVICES_FILE)
    except Exception:
        pass
    return nd


# ==================== NETWORK & DNS HELPERS ====================
_APP_DNS_CACHE: Dict[str, Tuple[str, float]] = {}
_APP_DNS_CACHE_TTL = 300.0
_APP_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_app_http_client() -> httpx.AsyncClient:
    global _APP_HTTP_CLIENT
    if _APP_HTTP_CLIENT is None:
        lim = httpx.Limits(max_connections=60, max_keepalive_connections=20)
        try:
            if _IS_TERMUX:
                tr = httpx.AsyncHTTPTransport(verify=False, retries=1)
            else:
                tr = httpx.AsyncHTTPTransport(verify=False, local_address="0.0.0.0", retries=1)
            _APP_HTTP_CLIENT = httpx.AsyncClient(timeout=8.0, verify=False, limits=lim, transport=tr)
        except Exception:
            _APP_HTTP_CLIENT = httpx.AsyncClient(timeout=8.0, verify=False, limits=lim)
    return _APP_HTTP_CLIENT


async def resolve_host_cloudflare(hostname: str) -> str:
    try:
        socket.inet_aton(hostname)
        return hostname
    except Exception:
        pass
    now = time.time()
    cached = _APP_DNS_CACHE.get(hostname)
    if cached and now < cached[1]:
        return cached[0]
    try:
        loop = asyncio.get_running_loop()
        info = await asyncio.wait_for(loop.getaddrinfo(hostname, None, family=socket.AF_INET), timeout=2.0)
        if info:
            ip = info[0][4][0]
            _APP_DNS_CACHE[hostname] = (ip, now + _APP_DNS_CACHE_TTL)
            return ip
    except Exception:
        pass
    for url, hdrs in (
        (f"https://1.1.1.1/dns-query?name={hostname}&type=A", {"accept": "application/dns-json", "Host": "cloudflare-dns.com"}),
        (f"https://8.8.8.8/resolve?name={hostname}&type=A", {"accept": "application/json"}),
    ):
        try:
            cli = _get_app_http_client()
            resp = await cli.get(url, headers=hdrs, timeout=2.5)
            if resp.status_code == 200:
                answers = resp.json().get("Answer", [])
                ips = [a["data"] for a in answers if a.get("type") == 1]
                if ips:
                    ip = ips[0]
                    _APP_DNS_CACHE[hostname] = (ip, now + _APP_DNS_CACHE_TTL)
                    return ip
        except Exception:
            pass
    return hostname


def optimize_tcp_socket(sock: socket.socket):
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except Exception:
        pass


def optimize_udp_socket(sock: socket.socket):
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 262144)
    except Exception:
        pass


# ==================== PROTOBUF & CRYPTO PRIMITIVES ====================
def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    res = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


def decode_varint(data: bytes, offset: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
        if shift > 64:
            return None, offset
    return None, offset


def decode_protobuf_dict(data: bytes) -> dict:
    result: Dict[str, Any] = {}
    offset = 0
    while offset < len(data):
        tag, offset = decode_varint(data, offset)
        if tag is None:
            break
        wire_type = tag & 0x07
        field_num = str(tag >> 3)
        if wire_type == 0:
            val, offset = decode_varint(data, offset)
            result[field_num] = {"type": "int", "data": val}
        elif wire_type == 2:
            length, offset = decode_varint(data, offset)
            if length is None or offset + length > len(data):
                break
            val_bytes = data[offset:offset + length]
            offset += length
            try:
                result[field_num] = {"type": "str", "data": val_bytes.decode("utf-8")}
            except Exception:
                result[field_num] = {"type": "bytes", "data": val_bytes}
        else:
            break
    return result


def decode_protobuf_2(data: bytes) -> dict:
    try:
        from protobuf_decoder.protobuf_decoder import Parser
        parsed = Parser().parse(data)
        out = {}
        for f in parsed:
            val = getattr(f, "data", None) or getattr(f, "value", None)
            out[f.id] = {"data": val}
        return out
    except Exception:
        return {}


def _raw_fields_multi(buf: bytes) -> dict:
    out: Dict[int, list] = {}
    pos = 0
    n = len(buf)
    while pos < n:
        tag = 0
        shift = 0
        while pos < n:
            b = buf[pos]
            pos += 1
            tag |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
            if shift > 63:
                return out
        fn = tag >> 3
        wt = tag & 7
        if fn <= 0:
            return out
        if wt == 0:
            val = 0
            shift = 0
            while pos < n:
                b = buf[pos]
                pos += 1
                val |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            out.setdefault(fn, []).append(("varint", val))
        elif wt == 1:
            if pos + 8 > n:
                return out
            pos += 8
        elif wt == 2:
            ln = 0
            shift = 0
            while pos < n:
                b = buf[pos]
                pos += 1
                ln |= (b & 0x7F) << shift
                if not (b & 0x80):
                    break
                shift += 7
            if ln < 0 or pos + ln > n:
                return out
            out.setdefault(fn, []).append(("bytes", buf[pos:pos + ln]))
            pos += ln
        elif wt == 5:
            if pos + 4 > n:
                return out
            pos += 4
        else:
            return out
    return out


def _extract_member_glory(raw_bytes: bytes) -> Dict[str, int]:
    res: Dict[str, int] = {}
    if not raw_bytes or len(raw_bytes) < 6:
        return res
    for off in (0, 64, 48, 32, 16):
        if len(raw_bytes) <= off + 4:
            continue
        chunk = raw_bytes[off:]
        try:
            pb = infoClan_pb2.GuildInfoResponse()
            pb.ParseFromString(chunk)
            if pb.members:
                for m in pb.members:
                    muid = str(getattr(m.basicInfo, "uid", 0) or 0)
                    if muid and muid != "0":
                        res[muid] = int(getattr(m, "weeklyActivity", 0) or getattr(m, "contribution", 0) or getattr(m, "totalActivity", 0) or 0)
                if res:
                    return res
        except Exception:
            pass
        try:
            top = _raw_fields_multi(chunk)
            for fn in (1, 2):
                for wt, val in top.get(fn, []):
                    if wt != "bytes":
                        continue
                    mf = _raw_fields_multi(val)
                    bi_list = [v for t, v in mf.get(1, []) if t == "bytes"]
                    if not bi_list:
                        continue
                    bi = _raw_fields_multi(bi_list[0])
                    uid_vals = [v for t, v in bi.get(1, []) if t == "varint"]
                    if not uid_vals:
                        continue
                    muid = str(uid_vals[0])
                    if not muid or muid == "0":
                        continue
                    wk = 0
                    for gfn in (10, 13, 11):
                        gvals = [v for t, v in mf.get(gfn, []) if t == "varint"]
                        if gvals and int(gvals[0]) > 0:
                            wk = int(gvals[0])
                            break
                    res[muid] = wk
            if res:
                return res
        except Exception:
            pass
    return res


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for field_num, value in fields.items():
        fn = int(field_num)
        if isinstance(value, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(value))
        elif isinstance(value, str):
            enc = value.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(value, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(value)))
            buf.extend(value)
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(sub)))
            buf.extend(sub)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    sub = create_proto(item)
                    buf.extend(encode_varint((fn << 3) | 2))
                    buf.extend(encode_varint(len(sub)))
                    buf.extend(sub)
    return bytes(buf)


async def aes_encrypt(payload: bytes, key: Any, iv: Any) -> bytes:
    if isinstance(key, str):
        try: key = bytes.fromhex(key)
        except Exception: key = AES_KEY
    elif isinstance(key, dict) and "__bytes_hex__" in key:
        try: key = bytes.fromhex(key["__bytes_hex__"])
        except Exception: key = AES_KEY
    elif not isinstance(key, (bytes, bytearray)) or len(key) != 16:
        key = AES_KEY
    if isinstance(iv, str):
        try: iv = bytes.fromhex(iv)
        except Exception: iv = AES_IV
    elif isinstance(iv, dict) and "__bytes_hex__" in iv:
        try: iv = bytes.fromhex(iv["__bytes_hex__"])
        except Exception: iv = AES_IV
    elif not isinstance(iv, (bytes, bytearray)) or len(iv) != 16:
        iv = AES_IV
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(payload, AES.block_size))


def encrypt_aes(hex_data: str) -> str:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return cipher.encrypt(pad(bytes.fromhex(hex_data), AES.block_size)).hex()


def create_packet(Pk: str, N: str, K: bytes, V: bytes) -> bytes:
    A = encrypt_aes(Pk)
    O = len(A) // 2
    H = hex(O)[2:]
    H = H if len(H) > 1 else "0" + H
    data = N + "0" * (8 - len(H)) + H + A
    return bytes.fromhex(data)


async def build_tcp_startup_packet(account_id, token, server_time, key, iv, region="BD", typ="OnLine") -> str:
    uid_hex = f"{int(account_id):016x}"
    ts_hex = f"{int(server_time):08x}"
    enc = (await aes_encrypt(token.encode(), key, iv)).hex()
    enc_len = f"{len(enc)//2:08x}"
    reg = str(region).upper() if region else "BD"
    if typ == "OnLine":
        pfx = "7319" if reg in ("BD", "ID") else ("7314" if reg == "IND" else "7315")
        return f"{pfx}{uid_hex}{ts_hex}00000000{ts_hex}{enc_len}{enc}"
    pfx = "9219" if reg in ("BD", "ID") else ("9214" if reg == "IND" else "9215")
    return f"{pfx}{uid_hex}{ts_hex}{enc_len}{enc}"


async def send_keep_alive(region="BD") -> bytes:
    try:
        reg = str(region).upper() if region else "BD"
        return bytes.fromhex("0219" if reg in ("BD", "ID") else ("0214" if reg == "IND" else "0215"))
    except Exception:
        return bytes.fromhex("0219")


# ==================== JXE BR RANK SQUAD PACKETS ====================
_BRR_14_1 = "08FBA33B0522052002041B0222220007000C00010004000547E265AE1080779546762514110104076fa2e8770e748c3f6a68ed75000000ff08080500cacfa16d"
_BRR_14_3 = "0107090a0b120f19202729"
_BRR_14_7 = "1002"
_BRR_14_11 = "0362625351"


def _JXE_br_prefix(region="BD") -> str:
    reg = str(region or "BD").upper()
    if reg == "IND":
        return "0514"
    if reg == "BD":
        return "0519"
    return "0515"


def JXE_create_team(key: bytes, iv: bytes, game_version="1.135.3", region="BD") -> bytes:
    """Create a BR Ranked squad room."""
    reg = str(region or "BD").upper()
    fields = {
        1: 1,
        2: {
            2: bytes.fromhex("01"), 3: 1, 4: 3, 5: "en",
            8: [{1: "IDC2", 3: reg}, {1: "IDC3", 3: reg}, {1: "IDC1", 3: reg}],
            9: 2,
            10: bytes.fromhex("01090a0b1219202729"),
            11: 1, 13: 1,
            14: {
                1: _BRR_14_1,
                2: 181,
                3: bytes.fromhex(_BRR_14_3),
                4: "vYY]", 6: 12,
                7: bytes.fromhex(_BRR_14_7),
                8: str(game_version or "1.135.3"), 9: 6, 10: 1,
                11: b"\x03" + _BRR_14_11.encode(),
            },
            19: 329, 21: bytes.fromhex("374f521955"),
            24: [{1: 3, 2: 395}, {1: 4, 2: 392}, {1: 5, 2: 192},
                 {1: 29, 2: 204}, {1: 22, 2: 120}, {1: 14, 2: 175}, {1: 21}],
        }
    }
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def JXE_join_match(account_id: int, group_id: str, key: bytes, iv: bytes, region="BD", game_version="1.135.3") -> bytes:
    """BR Ranked - join match room packet."""
    reg = str(region or "BD").upper()
    fields = {
        1: 4,
        2: {
            1: int(account_id), 3: int(account_id),
            4: bytes.fromhex("0107090a0b120f19202729"), 8: 1,
            9: {
                1: _BRR_14_1,
                2: 235, 3: {14: 80, 11: 86}, 4: "{Y\\R", 6: 13, 7: {2: 4},
                8: str(game_version or "1.135.3"), 9: 2, 10: 1, 11: "0362625351"
            },
            10: str(group_id), 11: {1: "IDC1", 2: 107, 3: reg},
            13: "en", 16: "374f5219", 20: {1: 21}, 23: "a_6534489873065906362",
            24: "https://dl-sg-production.freefiremobile.com/", 27: {1: 2, 2: 4}
        }
    }
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def JXE_start_match(account_id: int, key: bytes, iv: bytes, region="BD") -> bytes:
    """BR Ranked - leader starts matchmaking."""
    reg = str(region or "BD").upper()
    fields = {1: 9, 2: {1: int(account_id), 7: {1: "IDC1", 2: 410, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def JXE_get_team(account_id: int, key: bytes, iv: bytes) -> bytes:
    """BR Ranked - refresh squad state."""
    return create_packet(create_proto({1: 72, 2: {1: int(account_id)}}).hex(), "0515", key, iv)


def invite_player_in_team(target_uid: int, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 2, 2: {1: int(target_uid), 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def accept_team_invite(target_uid: int, group_id: str, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 3, 2: {1: int(target_uid), 2: str(group_id), 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def ready_for_game(uid: int, key: bytes, iv: bytes, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 5, 2: {1: int(uid), 2: 1, 3: {1: "IDC1", 2: 500, 3: reg}}}
    return create_packet(create_proto(fields).hex(), _JXE_br_prefix(reg), key, iv)


def team_fresh(account_id: int, key: bytes, iv: bytes) -> bytes:
    fields = {1: 17, 2: {1: int(account_id)}}
    return create_packet(create_proto(fields).hex(), "0515", key, iv)


def start_match_team(account_id: int, key: bytes, iv: bytes, region="BD") -> bytes:
    return JXE_start_match(account_id, key, iv, region)


# ==================== BATTLE ROYALE START PACKET ====================
BR_HEX = (
    "12ff093a111a064555524f50450a044944433110aa013a101a064555524f50450a044944433210316290094207312e3133352e32"
    "0a80013038384638324246303241393637363730323031303130303030303030303030303030313630303031303031353030303232"
    "3246393745454530463030303030303436373632353134303030303030303030303030303030303030303030303030303030303030"
    "3030303030303066663030303030303030636163666131366410241afb02735d5e571400024a775d45414d1a041b1c001f110104"
    "49715f4243481a001e1d071c1703004b1a4066785c524570735c51486775421b5c5a4c07504042685a63610816054e19025e7519"
    "6001477c015165406370195f5547404e4550640103020f1304064863754268676c755f65576e40467e5f0a417a4701026d675d6e"
    "73670b1108495a4c6a0b78470b740065645e525a057258425f584a447d4e6759440c11044e7c596d7f4b625f7d04055a47505c4e"
    "1d6b5b4107447d7201057d7f0f14084e430457674f7e517d72015172415d027473577c4d615f79535256780911030f4d5e027a79"
    "7f614165067806505d53777750475e75064257076500460817014e741e7e5078487e7a7c465e7669767153497064605a737667"
    "7773550d160148037e18675966787f4c42607a645f577e7b441b460776026b18685d0b110205490060020f7067617565467470"
    "6671797f41067346677c4e06585e780f15074c57047b40517075415f6364027259674b5b0166407f7340600407770a22047a5d"
    "5c52300b3a0a16730506716272751613480350015ae90403626253513635686e556f4e36416456324b796f566c636f47777648"
    "4f624e56526c4d727073504b4f43654177616848494176795556497273743752737149734a7a786b3247525268377a2f637664"
    "626d504f6a73552f79626d38547a4c69586d2f474351696d494b53486833447955726f39515152756c34545350626d6d624b79"
    "49565937545671577059455372323646572f59624578507338514f706d317372785455736c30796a434144444d4f34616a654b"
    "615753366361496c554b4963797a494e396d52516f715277687939797257476d337a644345337a6a61436f492f5a585233656f"
    "65365a42647a64677654636b6b665733356e4d4c6a6a565072564b6433523172756174394e50514150724a5546627859696c4c"
    "5a3859707336654d5447666b6649793574666a526c314d4648706b51774c6373374439656378566c41636f374e664f6d2b3065"
    "4756466c4434744478706771385533595973587645384842502f70666c767a737138316a32524f4d7857437556445442492f68"
    "4735625462773166456e4249725162762b636144775147696f74554e316d4c4b77734379456f4766706746614251457645672b"
    "736a764c4c78704743334c304a5344532f74526169504354553344374e6249306547516651622f5a466f4c36455630775a324d"
    "6f583932414c572f5049752f56634663584e70596b356f7966326151416a536971486a2f363276354843644f52555130357875"
    "4e6171795251625653704654303137655237675255636b4966366c6f447476342b514e4a4670766d74757077707774396a5a59"
    "74437a4b56743657726d6e36785837706658456251555434684f37580a0101100140014a0801090a0b121920275801"
    "a201050803108b03a201050804108803a20105080510c001a20105081d10cc01a2010408161078a20105080e10af01a2010208150801"
)


async def start_game_battle_royale(region: str, client_version: str, writer: asyncio.StreamWriter, key: bytes, iv: bytes):
    packet = bytes.fromhex(BR_HEX)
    try:
        proto = JXEFF_pb2.StartMatch()
        proto.ParseFromString(packet)
        if hasattr(proto, "main") and hasattr(proto.main, "region_list") and len(proto.main.region_list) > 0:
            proto.main.region_list[0].region = region
            if len(proto.main.region_list) > 1:
                proto.main.region_list[1].region = region
        if hasattr(proto, "main") and hasattr(proto.main, "client_version"):
            proto.main.client_version.remote_version = client_version
        packet = proto.SerializeToString()
    except Exception:
        pass

    enc = (await aes_encrypt(packet, key, iv)).hex()
    plen = len(enc) // 2
    hl = hex(plen)[2:]
    hl = hl if len(hl) > 1 else "0" + hl
    reg = str(region or "BD").upper()
    pfx = "0319" if reg in ("BD", "ID") else ("0314" if reg == "IND" else "0315")
    final = bytes.fromhex(pfx + "0" * (8 - len(hl)) + hl + enc)
    writer.write(final)
    await writer.drain()
    bot_state.log(f"[SEARCH] BR Search Sent ({plen}B | Region: {reg})", "info")


# ==================== CLAN / GUILD JOIN ====================
def _create_clan_payload(clan_id: str) -> Optional[bytes]:
    try:
        raw = encode_varint(0x08) + encode_varint(int(clan_id)) + encode_varint(0x10) + encode_varint(1)
        return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(raw, AES.block_size))
    except Exception:
        return None


async def join_clan(jwt_token: str, clan_id: str, region: str = "BD", server_url: Optional[str] = None, release_version: Optional[str] = None) -> Tuple[bool, str]:
    try:
        payload = _create_clan_payload(clan_id)
        if not payload:
            return False, "Payload construction failed"
        base_url = _normalize_server_url(server_url, region)
        url = f"{base_url}/RequestJoinClan"
        _host = base_url.replace("https://", "").replace("http://", "").split("/")[0]
        _pref_rel = "OB56"
        conn = aiohttp.TCPConnector(family=socket.AF_INET)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=12)) as session:
            last_text = ""
            for rver in br_engine._http_rel_candidates(_pref_rel, _host):
                hdrs = {
                    "Authorization": f"Bearer {jwt_token}",
                    "X-Unity-Version": "2018.4.12f1",
                    "X-GA": "v1 1",
                    "X-GA-SV": str(int(time.time())),
                    "ReleaseVersion": rver,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                    "Host": _host,
                    "Accept": "*/*",
                    "Accept-Encoding": "deflate, gzip",
                }
                async with session.post(url, headers=hdrs, data=payload) as resp:
                    if resp.status == 200:
                        br_engine._HTTP_REL_OVERRIDE[_host] = rver
                        bot_state.log(f"[CLAN] Join Request Sent for Guild {clan_id} ({region})", "success")
                        return True, ""
                    last_text = (await resp.text())[:100]
                    if resp.status not in (401, 500) and "PROTOCOL_NOT_AVAILABLE" not in last_text:
                        return False, last_text
            return False, last_text
    except Exception as e:
        return False, str(e)


# ==================== UDP MATCH RUNNER (BATTLE ROYALE) ====================
async def uleb_encode(n: int) -> bytes:
    res = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            res.append(b | 0x80)
        else:
            res.append(b)
            break
    return bytes(res)


async def zigzag_encode_signed(n: int) -> bytes:
    val = (n << 1) ^ (n >> 31)
    return await uleb_encode(val & 0xFFFFFFFF)


async def has_ssan_zig(n: int) -> bytes:
    return await uleb_encode(n)


async def tea_enc(v0: int, v1: int, k0: int, k1: int, k2: int, k3: int) -> Tuple[int, int]:
    delta = 0x9E3779B9
    s = 0
    MASK = 0xFFFFFFFF
    for _ in range(32):
        s = (s + delta) & MASK
        v0 = (v0 + ((((v1 << 4) & MASK) + k0) ^ ((v1 + s) & MASK) ^ (((v1 >> 5) & MASK) + k1))) & MASK
        v1 = (v1 + ((((v0 << 4) & MASK) + k2) ^ ((v0 + s) & MASK) ^ (((v0 >> 5) & MASK) + k3))) & MASK
    return v0, v1


async def tea_cbc_encrypt(padded: bytes, key_bytes: bytes) -> bytes:
    k = struct.unpack(">4I", key_bytes[:16])
    blocks = [padded[i:i + 8] for i in range(0, len(padded), 8)]
    out = bytearray()
    iv0 = iv1 = 0
    for blk in blocks:
        v0, v1 = struct.unpack(">2I", blk)
        v0 ^= iv0
        v1 ^= iv1
        ev0, ev1 = await tea_enc(v0, v1, *k)
        out += struct.pack(">2I", ev0, ev1)
        iv0, iv1 = ev0, ev1
    return bytes(out)


async def crc7_buff(crc: int, buf: bytes) -> int:
    for b in buf:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0x8C
            else:
                crc >>= 1
    return crc & 0x7F


async def sv_frame(msg_key: int, layout: list, so: int, cmd: int, oid: Optional[int], flags: int,
                   content: bytes, key: bytes, encrypted: bool = True) -> bytes:
    hdr = bytearray([msg_key, 0, cmd & 0xFF, (cmd >> 8) & 0xFF])
    if oid is not None:
        hdr.append(oid & 0xFF)
    hdr.append(flags & 0xFF)
    tot = len(content)
    hdr.extend([tot & 0xFF, (tot >> 8) & 0xFF])
    raw = bytes(hdr) + content
    pad_len = (8 - (len(raw) % 8)) % 8
    padded = raw + bytes([pad_len] * pad_len) if pad_len else raw
    body = await tea_cbc_encrypt(padded, key) if encrypted else padded
    pkt = bytearray([0x5A, 0, len(body) & 0xFF, (len(body) >> 8) & 0xFF]) + body
    pkt[1] = await crc7_buff(0, pkt[2:])
    return bytes(pkt)


async def build_hello_packet(text: str, key: bytes, match_code: Any) -> str:
    content = text.encode("utf-8")
    pkt = await sv_frame(0x5B, [1, 2], 0, 1, 0, 0, content, key, encrypted=True)
    return pkt.hex()


async def build_match_startup_packets(token: str, udp_key: str, match_code: Any, account_id: Any,
                                      block_val: Any, server_ip="", region="BD",
                                      client_version="1.135.2", access_token="",
                                      client_version_code="2019121489") -> Tuple[str, str]:
    return await br_engine.build_match_startup_packets(
        token=token,
        udp_key=udp_key,
        match_code=match_code,
        account_id=account_id,
        block_val=block_val,
        server_ip=server_ip,
        region=region,
        client_version=client_version,
        client_version_code=client_version_code,
        access_token=access_token,
    )


async def play_game(server_ip_port: str, thunder: str, sharma: str, udp_key: str, match_code: Any,
                    account_id: Any, player_region: str, client_version: str,
                    key: bytes, iv: bytes, match_index: int, on_match_complete=None):
    """
    Asynchronous UDP match session for Free Fire Battle Royale.
    Delivers handshake, anti-AFK fire, ping, detects match finish, and increments glory.
    """
    t0 = time.time()
    sock = None
    uid_str = str(account_id)
    completed = False
    stop_event = asyncio.Event()

    try:
        if ":" not in server_ip_port:
            bot_state.log(f"[MATCH #{match_index}] Invalid server: {server_ip_port}", "error")
            return
        ip, port_s = server_ip_port.split(":", 1)
        port = int(port_s)
        rip = await resolve_host_cloudflare(ip)
        loop = asyncio.get_event_loop()

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", 0))
        except Exception:
            pass
        optimize_udp_socket(sock)
        sock.setblocking(False)

        udp_key_bytes = bytes.fromhex(udp_key)
        hello_hex = await build_hello_packet(f"{account_id}_2585", udp_key_bytes, match_code)
        await loop.sock_sendto(sock, bytes.fromhex(hello_hex), (rip, port))

        bot_state.log(f"[MATCH #{match_index}] UDP Handshake -> {server_ip_port} (DNS: {rip})", "info")

        # Deliver thunder (CMD 447) and sharma (CMD 448)
        await asyncio.sleep(0.3)
        await loop.sock_sendto(sock, bytes.fromhex(thunder), (rip, port))
        await asyncio.sleep(0.2)
        await loop.sock_sendto(sock, bytes.fromhex(sharma), (rip, port))
        bot_state.log(f"[MATCH #{match_index}] Startup Packets Delivered", "success")

        # UDP KeepAlive Ping loop
        async def keepalive_loop():
            while not stop_event.is_set():
                try:
                    ping_pkt = await sv_frame(0x6D, [1, 2], 0, 1, 0, 0, b"\x01", udp_key_bytes)
                    await loop.sock_sendto(sock, ping_pkt, (rip, port))
                except Exception:
                    pass
                await asyncio.sleep(3.0)

        # Anti-AFK Fire action loop
        async def anti_afk_loop():
            while not stop_event.is_set():
                try:
                    await asyncio.sleep(random.uniform(2.0, 4.0))
                    fire_pkt = await sv_frame(0x68, [1, 2], 0, 104, 0, 0, b"\x01\x00", udp_key_bytes)
                    await loop.sock_sendto(sock, fire_pkt, (rip, port))
                except Exception:
                    pass

        ping_task = asyncio.create_task(keepalive_loop())
        afk_task = asyncio.create_task(anti_afk_loop())

        last_activity = time.time()
        while time.time() - t0 < MAX_MATCH_DURATION:
            if bot_state.is_paused(uid_str):
                break
            try:
                resp, _ = await asyncio.wait_for(loop.sock_recvfrom(sock, 65535), timeout=2.0)
                if resp:
                    last_activity = time.time()
                    if len(resp) > 8:
                        # Inspect frame CMD
                        cmd = resp[2] | (resp[3] << 8) if len(resp) >= 4 else 0
                        if cmd in [103, 107]:
                            bot_state.log(f"[MATCH #{match_index}] Server Match Finished! (CMD: {cmd})", "success")
                            completed = True
                            await add_glory(1)
                            break
            except asyncio.TimeoutError:
                if time.time() - last_activity > MATCH_IDLE_TIMEOUT:
                    bot_state.log(f"[MATCH #{match_index}] Natural Match Complete (Idle Timeout)", "success")
                    completed = True
                    await add_glory(1)
                    break
            except Exception:
                await asyncio.sleep(0.5)

        stop_event.set()
        ping_task.cancel()
        afk_task.cancel()

    except Exception as e:
        bot_state.log(f"[MATCH #{match_index}] Match error: {e}", "error")
    finally:
        stop_event.set()
        if sock:
            try:
                sock.close()
            except Exception:
                pass
        await _dec_match(uid_str)
        if completed:
            bot_state.increment_match(uid_str)
            if on_match_complete:
                try:
                    asyncio.create_task(on_match_complete())
                except Exception:
                    pass
        rem = await _get_match_count(uid_str)
        bot_state.update_status(uid_str, "IN_MATCH" if rem > 0 else "ONLINE", rem)


# ==================== AUTHENTICATION & LOGIN WORKFLOW (LEVEL-UP-OUT) ====================
_VER_CACHE: Dict[str, Tuple[Tuple[str, str, str], float]] = {}

async def _get_version_config_cached(region: str = "BD") -> Tuple[str, str, str]:
    reg = canonical_region(region)
    cached = _VER_CACHE.get(reg)
    if cached and (time.time() - cached[1]) < 7200.0:
        return cached[0]
    try:
        lang = REGION_LANG.get(reg, "en")
        cli = _get_app_http_client()
        r = await cli.get(
            "https://version.ggwhitehawk.com/live/ver.php"
            f"?version=1.135.1&lang={lang}&device=android&channel=android"
            f"&appstore=googleplay&region={reg}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
        )
        if r.status_code == 200:
                d = r.json()
                rel = d.get("latest_release_version") or "OB56"
                cv = d.get("remote_version") or "1.135.3"
                su = d.get("server_url") or "https://loginbp.ppmainecoonghj.com/"
                res = (rel, cv, su)
                _VER_CACHE[reg] = (res, time.time())
                return res
    except Exception:
        pass
    return ("OB56", "1.135.3", "https://loginbp.ppmainecoonghj.com/")


def _extract_raw_key_iv(resp_bytes: bytes, offset: int = 0) -> Tuple[bytes, bytes]:
    try:
        buf = resp_bytes[offset:]
        pos = 0
        raw_fields = {}
        while pos < len(buf):
            tag, pos = decode_varint(buf, pos)
            if tag is None:
                break
            fn, wt = tag >> 3, tag & 7
            if wt == 0:
                _, pos = decode_varint(buf, pos)
            elif wt == 2:
                ln, pos = decode_varint(buf, pos)
                if ln is None or pos + ln > len(buf):
                    break
                raw_fields[fn] = buf[pos:pos + ln]
                pos += ln
            elif wt == 1:
                pos += 8
            elif wt == 5:
                pos += 4
            else:
                break
        for kf, vf in ((22, 23), (24, 25), (6, 7)):
            k = raw_fields.get(kf)
            v = raw_fields.get(vf)
            if isinstance(k, (bytes, bytearray)) and len(k) == 16 and isinstance(v, (bytes, bytearray)) and len(v) == 16:
                return bytes(k), bytes(v)
    except Exception:
        pass
    return AES_KEY, AES_IV


async def get_payload(access_token: str, open_id: str, platform: Any, version: str,
                      lang_code="en", region="BD", uid_hint: Optional[str] = None) -> Tuple[bytes, bytes]:
    dev = _get_device_for_uid(str(uid_hint or open_id), region=region)
    return build_login_and_data_payloads(
        access_token, open_id, platform, version, lang_code=lang_code, region=region,
        client_ip=dev.get("client_ip"), device_id=dev.get("unique_device_id")
    )


async def gl_major_login(payload: bytes, login_url: str, release_version: str) -> Optional[Any]:
    url = f"{login_url.rstrip('/')}/MajorLogin"
    hdrs = {
        "Host": "loginbp.ppmainecoonghj.com",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": "Bearer ",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release_version,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
    }
    _BAN_STATUS = {2, 3, 8, 9, 10, 14, 15}
    _BAN_WORDS = ("protection bypass", "ban", "suspend", "frozen", "freeze", "terminated", "block", "disabled", "restricted", "modifier")
    try:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        conn = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=12)) as s:
            async with s.post(url, headers=hdrs, data=payload) as r:
                if r.status != 200:
                    return None
                resp_bytes = await r.read()
                low_raw = resp_bytes.decode("latin1", errors="ignore").lower()
                if any(w in low_raw for w in ("protection bypass", "suspended", "account banned", "modifiers")):
                    return "BANNED"
                best = None
                best_score = -1
                best_off = 0
                for off in [0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20]:
                    if off >= len(resp_bytes):
                        continue
                    cb = resp_bytes[off:]
                    cand = decode_protobuf_dict(cb)
                    if not cand:
                        continue
                    keys = set(cand.keys())
                    has_jwt = ("8" in keys) or (8 in keys)
                    has_url = ("10" in keys) or (10 in keys)
                    if not has_jwt:
                        st = cand.get("2", {}).get("data") if isinstance(cand.get("2"), dict) else cand.get("2")
                        msg = cand.get("5", {}).get("data") if isinstance(cand.get("5"), dict) else cand.get("5")
                        if st in _BAN_STATUS or (msg and any(w in str(msg).lower() for w in _BAN_WORDS)):
                            return "BANNED"
                    score = len(cand) + (100 if has_jwt else 0) + (50 if has_url else 0)
                    if score > best_score:
                        best = cand
                        best_score = score
                        best_off = off
                    if has_jwt and has_url:
                        break
                if best:
                    ak, iv = _extract_raw_key_iv(resp_bytes, best_off)
                    best["__AES_AK__"] = ak
                    best["__IV_I__"] = iv
                return best
    except Exception:
        return None


async def gl_get_login_data(payload: bytes, jwt_token: str, server_url: str, release_version: str) -> Optional[dict]:
    _base = (server_url or "https://clientbp.ppmainecoonghj.com").rstrip("/")
    url = f"{_base}/GetLoginData"
    _host = _base.replace("https://", "").replace("http://", "").split("/")[0] or "clientbp.ppmainecoonghj.com"
    hdrs = {
        "Host": _host,
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt_token}",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release_version,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
    }
    try:
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        conn = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
        async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.post(url, headers=hdrs, data=payload) as r:
                if r.status != 200:
                    return None
                content = await r.read()
                for off in [0, 64, 48, 32, 80, 16, 128, 8]:
                    if off >= len(content):
                        continue
                    cand = decode_protobuf_dict(content[off:])
                    if cand and len(cand) >= 3:
                        return cand
        return None
    except Exception:
        return None


async def process_account_uid_pass(uid: str, password: str, region_override: Optional[str] = None) -> Optional[Any]:
    cached = cache_get(str(uid))
    if cached:
        return cached

    region = canonical_region(region_override or "BD")

    # Fast-path: Check accounts.json for freshly generated account token
    if os.path.exists(ACCOUNTS_FILE):
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                acc_list = json.load(f)
                if isinstance(acc_list, list):
                    for acc in acc_list:
                        if str(acc.get("uid")) == str(uid) and acc.get("jwt_token"):
                            ak = acc.get("aes_ak")
                            if isinstance(ak, str) and ak:
                                try: ak = bytes.fromhex(ak)
                                except Exception: ak = AES_KEY
                            elif not isinstance(ak, (bytes, bytearray)):
                                ak = AES_KEY
                            iv = acc.get("iv_i")
                            if isinstance(iv, str) and iv:
                                try: iv = bytes.fromhex(iv)
                                except Exception: iv = AES_IV
                            elif not isinstance(iv, (bytes, bytearray)):
                                iv = AES_IV
                            account_data = {
                                "uid": str(uid),
                                "password": password or str(acc.get("password")),
                                "account_id": str(acc.get("account_id") or uid),
                                "nickname": acc.get("name") or f"JXE_{str(uid)[-4:]}",
                                "region": (region_override or acc.get("region") or region).upper(),
                                "level": int(acc.get("level", 2) or 2),
                                "exp": int(acc.get("exp", 48) or 48),
                                "likes": int(acc.get("likes", 0) or 0),
                                "token": acc["jwt_token"],
                                "server_url": acc.get("server_url") or "https://clientbp.ppmainecoonghj.com",
                                "functional_addrs": acc.get("functional_addrs") or "148.222.66.154:39698",
                                "informational_addrs": acc.get("informational_addrs") or "202.81.106.44:39800",
                                "access_token": acc.get("access_token", ""),
                                "aes_ak": ak,
                                "iv_i": iv,
                                "server_time": int(acc.get("server_time") or time.time()),
                            }
                            cache_set(str(uid), account_data)
                            return account_data
        except Exception:
            pass

    release_v, app_version, login_url = await _get_version_config_cached(region)
    _BAN_CODES = {1013, 1014, 1015, 10013, 10014, 10015, 4026531857}
    _BAN_WORDS = ("ban", "suspend", "frozen", "freeze", "terminated", "blocked", "disabled", "restricted")

    try:
        # 1. Grant Token (LEVEL-UP-OUT path with ban check)
        access_token = open_id = None
        platform = 4
        cli = _get_app_http_client()
        if True:
            hdrs_grant = {
                "Host": "100067.connect.garena.com",
                "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; SM-G998B Build/SP1A.210812.016)",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "close",
            }
            grant_data = {
                "uid": str(uid),
                "password": password,
                "response_type": "token",
                "client_type": "2",
                "client_secret": HEX_KEY,
                "client_id": "100067",
            }
            for attempt in range(4):
                resp = await cli.post("https://100067.connect.garena.com/oauth/guest/token/grant", headers=hdrs_grant, data=grant_data)
                if resp.status_code == 403:
                    return "BANNED"
                if resp.status_code == 200:
                    rj = resp.json()
                    open_id = rj.get("open_id")
                    access_token = rj.get("access_token")
                    platform = rj.get("platform", 4)
                    if open_id and access_token:
                        break
                    ec = rj.get("error_code") or rj.get("code") or rj.get("errno")
                    em = str(rj.get("error_message") or rj.get("msg") or "").lower()
                    if (ec in _BAN_CODES) or any(w in em for w in _BAN_WORDS):
                        return "BANNED"
                if resp.status_code == 429:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                await asyncio.sleep(0.4)

            if not (open_id and access_token):
                return None

            # 2. Persistent Device + MajorLogin & GetLoginData Payloads
            dev = _get_device_for_uid(str(uid), region=region)
            major_payload, login_payload = build_login_and_data_payloads(
                access_token, open_id, platform, app_version, lang_code=registration_lang(region), region=region,
                client_ip=dev.get("client_ip"), device_id=dev.get("unique_device_id")
            )
            res_json = await gl_major_login(major_payload, login_url, release_v)
            if res_json == "BANNED":
                return "BANNED"
            if not res_json:
                return None

            def _gd(rj, k):
                v = rj.get(str(k))
                if isinstance(v, dict) and "data" in v:
                    return v["data"]
                if k in rj and not isinstance(rj[k], dict):
                    return rj[k]
                return None

            jwt_token = _gd(res_json, 8)
            region_res = _gd(res_json, 2) or region
            server_url_raw = _normalize_server_url(_gd(res_json, 10), region_res)
            account_id = _gd(res_json, 1)
            server_time = _gd(res_json, 21)
            aes_ak = res_json.get("__AES_AK__") or AES_KEY
            iv_i = res_json.get("__IV_I__") or AES_IV

            if not jwt_token:
                return None

            # 3. GetLoginData (real functional_addrs, informational_addrs, level, exp, nickname)
            ld_res = await gl_get_login_data(login_payload, jwt_token, server_url_raw, release_v)
            def _gf(k, d=None):
                if not ld_res:
                    return d
                v = ld_res.get(str(k))
                if isinstance(v, dict) and "data" in v:
                    return v["data"]
                return v if v is not None else d

            nickname = _gf(4) or f"JXE_{str(uid)[-4:]}"
            level = int(_gf(6, 1) or 1)
            exp = int(_gf(7, 0) or 0)
            likes = int(_gf(8, 0) or 0)
            func_addrs = _gf(14) or "148.222.66.154:39698"
            info_addrs = _gf(32) or "202.81.106.44:39800"

            account_data = {
                "uid": str(uid),
                "password": password,
                "account_id": str(account_id or uid),
                "nickname": nickname,
                "region": str(region_res or region).upper(),
                "level": level,
                "exp": exp,
                "likes": likes,
                "token": jwt_token,
                "server_url": server_url_raw,
                "functional_addrs": func_addrs,
                "informational_addrs": info_addrs,
                "access_token": access_token,
                "aes_ak": aes_ak,
                "iv_i": iv_i,
                "server_time": int(server_time) if (server_time and str(server_time).isdigit()) else int(time.time()),
            }

            cache_set(str(uid), account_data)
            return account_data

    except Exception as e:
        bot_state.log(f"Login error for {uid}: {e}", "error")
        return None


async def refresh_account_profile(account_data_or_uid: Any):
    try:
        uid = account_data_or_uid.get("uid") if isinstance(account_data_or_uid, dict) else str(account_data_or_uid)
        bot_state.log(f"Refreshing account profile: {uid}", "info")
    except Exception:
        pass


# ==================== ACCOUNT WORKER & SQUAD COORDINATION ====================
async def run_account_worker(account_data: dict, auth_uid: str, region_override: Optional[str] = None,
                             clan_override: Optional[str] = None, group_id: str = "default"):
    uid_str = str(account_data["uid"])
    account_id = str(account_data.get("account_id") or uid_str)
    region = (region_override or account_data.get("region") or "BD").upper()

    bot_state.register_account(
        uid=uid_str,
        nickname=account_data.get("nickname", f"JXE_{uid_str[-4:]}"),
        region=region,
        level=account_data.get("level", 1),
        exp=account_data.get("exp", 0),
        likes=account_data.get("likes", 0),
        token=account_data.get("token"),
        auth_uid=auth_uid,
    )

    # Auto Join Clan / Guild if specified
    clan_id = clan_override or AUTO_JOIN_CLAN_ID or os.environ.get("AUTO_JOIN_CLAN_ID", "")
    if clan_id and account_data.get("token"):
        asyncio.create_task(join_clan(account_data["token"], clan_id, region=region, server_url=account_data.get("server_url"), release_version=account_data.get("release_version")))

    # Initialize Team Group State
    if group_id not in _team_states:
        _team_states[group_id] = {
            "lock": asyncio.Lock(),
            "members_lock": asyncio.Lock(),
            "peers": {},
            "members": set(),
            "leader_uid": None,
            "group_id": group_id,
            "team_code": None,
            "status": "LOBBY",
        }

    team_state = _team_states[group_id]
    key = account_data.get("aes_ak", AES_KEY)
    iv = account_data.get("iv_i", AES_IV)

    play_matches = []

    # Team coordinator for Squad Leader
    async def _team_coordinator(writer: asyncio.StreamWriter):
        try:
            deadline = time.time() + TEAM_PEER_WAIT_TIMEOUT
            while time.time() < deadline:
                async with team_state["lock"]:
                    n = len(team_state["peers"])
                if n >= TEAM_BOTS or bot_state.is_paused(uid_str):
                    break
                await asyncio.sleep(0.05)

            async with team_state["lock"]:
                is_leader = (team_state["leader_uid"] == uid_str)
                peers_copy = dict(team_state["peers"])

            if not is_leader:
                return

            bot_state.log(f"[TEAM {group_id}] {uid_str} is Squad Leader! Creating BR squad...", "success")
            await asyncio.sleep(TEAM_READY_DELAY)

            # Send JXE BR Ranked Create Team Packet
            pkt = JXE_create_team(key, iv, region=region)
            if not writer.is_closing():
                writer.write(pkt)
                await writer.drain()

            await asyncio.sleep(TEAM_CREATE_WAIT)

            # Invite other 3 bots in group
            invite_targets = [int(p["account_id"]) for u, p in peers_copy.items() if u != uid_str and str(p.get("account_id")).isdigit()]
            for tuid in invite_targets:
                try:
                    inv = invite_player_in_team(tuid, key, iv, region=region)
                    if not writer.is_closing():
                        writer.write(inv)
                        await writer.drain()
                    bot_state.log(f"[TEAM {group_id}] Invited bot UID {tuid}", "info")
                except Exception:
                    pass
                await asyncio.sleep(0.02)

            # Loop sending ready and match start without spamming active search
            last_start_at = 0.0
            while not bot_state.is_paused(uid_str):
                if (time.time() - last_start_at) >= 12.0:
                    try:
                        rdy = ready_for_game(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(rdy)
                            await writer.drain()
                        await asyncio.sleep(0.15)
                        # Start BR Match
                        sm = JXE_start_match(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(sm)
                            await writer.drain()
                            last_start_at = time.time()
                            bot_state.log(f"[TEAM {group_id}] BR Match Search Started by Leader {uid_str}", "info")
                    except Exception:
                        pass
                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            bot_state.log(f"Coordinator error: {e}", "error")

    # Gateway TCP Loop & Match Listener
    ka_task = None
    coord_task = None
    writer = None
    try:
        addrs = str(account_data.get("functional_addrs") or "148.222.66.154:39698").strip()
        if ":" in addrs:
            server_host, sport_s = addrs.split(":", 1)
            server_port = int(sport_s)
        else:
            server_host = addrs
            server_port = 39698

        rip = await resolve_host_cloudflare(server_host)
        reader, writer = await asyncio.wait_for(asyncio.open_connection(rip, server_port, family=socket.AF_INET), timeout=8.0)
        bot_state.register_writer(uid_str, writer)
        optimize_tcp_socket(writer.get_extra_info("socket"))

        # Send TCP Online startup token packet (identical to JXEFASTGG reference logic)
        tcp_online = await build_tcp_startup_packet(
            account_id=account_id,
            token=account_data.get("token") or "",
            server_time=account_data.get("server_time") or int(time.time()),
            key=key,
            iv=iv,
            region=region,
            typ="OnLine"
        )
        writer.write(bytes.fromhex(tcp_online))
        await writer.drain()

        # Send initial keepalive
        ka = await send_keep_alive(region)
        if ka:
            writer.write(ka)
            await writer.drain()

        bot_state.log(f"[GATEWAY] Connected: {uid_str} (IP: {rip}:{server_port})", "success")
        bot_state.update_status(uid_str, "ONLINE")

        async def _keepalive_loop():
            while not bot_state.is_paused(uid_str):
                await asyncio.sleep(3.0)
                try:
                    if writer and not writer.is_closing():
                        ka_pkt = await send_keep_alive(region)
                        if ka_pkt:
                            writer.write(ka_pkt)
                            await writer.drain()
                except Exception:
                    break

        ka_task = asyncio.create_task(_keepalive_loop())

        async with team_state["lock"]:
            team_state["peers"][uid_str] = {"writer": writer, "account_id": account_id}
            if team_state["leader_uid"] is None or uid_str < str(team_state["leader_uid"]):
                team_state["leader_uid"] = uid_str

        # Launch Squad Coordinator if leader
        coord_task = asyncio.create_task(_team_coordinator(writer))

        # Main read loop (with Free Fire TCP frame reassembly)
        recv_buf = bytearray()
        async def _read_next_frame():
            while True:
                if len(recv_buf) >= 5:
                    if recv_buf[1] == 0:
                        flen = int.from_bytes(recv_buf[2:5], "big")
                        total_len = 5 + flen
                        if 0 < flen <= 65536:
                            while len(recv_buf) < total_len:
                                more = await asyncio.wait_for(reader.read(8192), timeout=2.0)
                                if not more:
                                    return b""
                                recv_buf.extend(more)
                            frame = bytes(recv_buf[:total_len])
                            del recv_buf[:total_len]
                            return frame
                    frame = bytes(recv_buf)
                    recv_buf.clear()
                    return frame
                if recv_buf:
                    try:
                        more = await asyncio.wait_for(reader.read(8192), timeout=0.15)
                        if not more:
                            return b""
                        recv_buf.extend(more)
                        continue
                    except asyncio.TimeoutError:
                        frame = bytes(recv_buf)
                        recv_buf.clear()
                        return frame
                chunk = await asyncio.wait_for(reader.read(8192), timeout=1.0)
                if not chunk:
                    return b""
                recv_buf.extend(chunk)

        while not bot_state.is_paused(uid_str):
            try:
                data = await _read_next_frame()
            except asyncio.TimeoutError:
                continue
            if not data:
                break

            hex_data = data.hex()

            # Handle Team Invite (CMD 0500)
            if hex_data.startswith("05") and len(data) > 10:
                try:
                    # Accept invite if received from leader
                    if team_state["leader_uid"] != uid_str:
                        acc = accept_team_invite(int(team_state["leader_uid"] or 0), group_id, key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(acc)
                            await writer.drain()
                        rdy = ready_for_game(int(account_id), key, iv, region=region)
                        if not writer.is_closing():
                            writer.write(rdy)
                            await writer.drain()
                        bot_state.log(f"[TEAM {group_id}] {uid_str} Accepted Squad Invite", "success")
                except Exception:
                    pass
                continue

            # Handle Match Found (CMD 0300)
            if hex_data.startswith("0300") and len(data) >= 150:
                bot_state.log(f"[MATCH FOUND] Gateway dispatched match to {uid_str}!", "success")
                try:
                    body = data[5:]
                    dec = decode_protobuf_dict(body)
                    r5 = dec.get("5", {}).get("data", {}) if isinstance(dec.get("5"), dict) else {}
                    server_ip_port = r5.get("2", {}).get("data")
                    udp_key = r5.get("3", {}).get("data")
                    token = r5.get("4", {}).get("data")
                    match_code = dec.get("42", {}).get("data") or r5.get("42", {}).get("data") or "30142"
                    block_val = r5.get("1", {}).get("data") or 0

                    if server_ip_port and udp_key and token:
                        thunder, sharma = await build_match_startup_packets(
                            token=token,
                            udp_key=udp_key,
                            match_code=match_code,
                            account_id=account_id,
                            block_val=block_val,
                            server_ip=server_ip_port,
                            region=region,
                            client_version="1.135.3",
                        )

                        match_index = await _inc_match(uid_str)
                        bot_state.increment_match_started()
                        bot_state.update_status(uid_str, "IN_MATCH", await _get_match_count(uid_str))

                        new_match = asyncio.create_task(play_game(
                            server_ip_port=server_ip_port,
                            thunder=thunder,
                            sharma=sharma,
                            udp_key=udp_key,
                            match_code=match_code,
                            account_id=account_id,
                            player_region=region,
                            client_version="1.135.3",
                            key=key,
                            iv=iv,
                            match_index=match_index,
                            on_match_complete=lambda: refresh_account_profile(account_data),
                        ))
                        play_matches.append(new_match)
                except Exception as me:
                    bot_state.log(f"Match parsing error: {me}", "error")

        if coord_task and not coord_task.done():
            coord_task.cancel()
        if ka_task and not ka_task.done():
            ka_task.cancel()
        if writer and not writer.is_closing():
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    except Exception as e:
        bot_state.log(f"Worker session error for {uid_str}: {e}", "error")
    finally:
        bot_state.update_status(uid_str, "OFFLINE")
        async with team_state["lock"]:
            team_state["peers"].pop(uid_str, None)


async def account_loop_guest(uid: str, password: str, region_override: Optional[str] = None,
                             clan_override: Optional[str] = None, group_id: str = "default"):
    uid_str = str(uid)
    bot_state.account_workers[uid_str] = asyncio.current_task()
    while True:
        try:
            bot_state.update_status(uid_str, "CONNECTING")
            ad = await process_account_uid_pass(uid_str, password, region_override)
            if ad == "BANNED":
                bot_state.update_status(uid_str, "ERROR")
                bot_state.log(f"[BANNED] Account {uid_str} banned — stopping worker", "error")
                break
            if not ad:
                bot_state.log(f"Login failed for {uid_str}. Retrying in 2s...", "warning")
                await asyncio.sleep(2)
                continue

            bot_state.log(f"[AUTHENTICATED] {uid_str} ({ad.get('nickname')}) | Group: {group_id}", "success")
            await run_account_worker(ad, uid_str, region_override, clan_override, group_id=group_id)
            await asyncio.sleep(0.15)

        except asyncio.CancelledError:
            bot_state.update_status(uid_str, "OFFLINE")
            break
        except Exception as e:
            bot_state.log(f"Loop error for {uid_str}: {e}", "error")
            await asyncio.sleep(1.5)


# ==================== FOUR-ACCOUNT SQUAD CREATION ====================
async def create_four_accounts(region: str, clan_id: str, count: int = 4, password_prefix: str = "AURA", owner_username: Optional[str] = None):
    bot_state.creating = True
    bot_state.create_progress = []
    bot_state.create_meta = {
        "active": True,
        "step": 1,
        "done": 0,
        "total": count,
        "region": region,
        "clan_id": str(clan_id),
        "started_at": time.time(),
        "stage_text": f"Connecting to {region} guest service...",
    }

    def _prog(s: str):
        bot_state.create_progress.append(s)
        bot_state.create_meta["stage_text"] = str(s)
        low = str(s).lower()
        if any(k in low for k in ("generated", "active guest", "account ", "saving", "token")):
            bot_state.create_meta["step"] = max(2, bot_state.create_meta.get("step", 2))
        import re as _re
        m = _re.search(r"(\d+)\s*/\s*(\d+)", str(s))
        if m:
            try:
                bot_state.create_meta["done"] = min(count, int(m.group(1)))
                bot_state.create_meta["step"] = 2
            except Exception:
                pass
        bot_state.log(s, "info")

    try:
        _prog(f"[AURA FFX] Initializing Active Guest Generation ({count} bots, Region: {region})...")
        bot_state.create_meta["step"] = 2
        bot_state.create_meta["stage_text"] = f"Generating accounts · 0 of {count}"
        loop = asyncio.get_running_loop()

        accounts = await loop.run_in_executor(
            None,
            lambda: AccountGenerator.generate_batch(
                count=count,
                region=region,
                prefix=password_prefix,
                active_mode=True,
                callback=_prog
            )
        )

        if not accounts:
            _prog("[ERR] Account generation failed. Please try again.")
            bot_state.create_meta["active"] = False
            return []

        bot_state.create_meta["done"] = len(accounts)
        bot_state.create_meta["step"] = 3
        bot_state.create_meta["stage_text"] = f"Preparing group for clan {clan_id}..."

        team_accounts = [
            {
                "uid": str(a["uid"]),
                "password": str(a["password"]),
                "account_id": str(a.get("account_id", "")),
                "nickname": str(a.get("name", "")),
                "jwt_token": str(a.get("jwt_token") or a.get("token") or ""),
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": str(a.get("functional_addrs") or ""),
                "informational_addrs": str(a.get("informational_addrs") or ""),
                "open_id": str(a.get("open_id") or ""),
                "platform": str(a.get("platform") or "4"),
                "access_token": str(a.get("access_token") or ""),
                "server_time": int(a.get("server_time") or time.time()),
                "aes_ak": a.get("aes_ak", ""),
                "iv_i": a.get("iv_i", ""),
                "release_version": str(a.get("release_version") or "OB56"),
                "client_version": str(a.get("client_version") or "1.135.3"),
                "client_version_code": str(a.get("client_version_code") or "2019121489"),
            }
            for a in accounts
        ]
        gid = save_team_file(clan_id, region, team_accounts, owner_username=owner_username or "admin")
        br_engine.set_group_expected_bots(gid, len(accounts))
        _prog(f"[TEAM SAVED] Created Group {gid} ({len(accounts)} bots)")

        for a in accounts:
            uid_s = str(a["uid"])
            tok_val = a.get("jwt_token") or a.get("token")
            if not tok_val:
                continue
            ak_val = a.get("aes_ak")
            if isinstance(ak_val, str) and ak_val:
                try: ak_val = bytes.fromhex(ak_val)
                except Exception: ak_val = AES_KEY
            elif not isinstance(ak_val, (bytes, bytearray)):
                ak_val = AES_KEY

            iv_val = a.get("iv_i")
            if isinstance(iv_val, str) and iv_val:
                try: iv_val = bytes.fromhex(iv_val)
                except Exception: iv_val = AES_IV
            elif not isinstance(iv_val, (bytes, bytearray)):
                iv_val = AES_IV

            st_val = int(a.get("server_time") or time.time())

            entry = {
                "uid": uid_s,
                "password": str(a["password"]),
                "account_id": str(a.get("account_id") or uid_s),
                "nickname": str(a.get("name") or a.get("nickname") or f"JXE_{uid_s[-4:]}"),
                "region": region,
                "level": int(a.get("level", 2) or 2),
                "exp": int(a.get("exp", 48) or 48),
                "likes": 0,
                "token": tok_val,
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": a.get("functional_addrs") or ("" if str(region).upper() == "IND" else "148.222.66.154:39698"),
                "informational_addrs": a.get("informational_addrs") or ("" if str(region).upper() == "IND" else "202.81.106.44:39800"),
                "open_id": str(a.get("open_id") or ""),
                "platform": str(a.get("platform") or "4"),
                "access_token": a.get("access_token") or "",
                "auth_type": "guest",
                "auth_uid": uid_s,
                "auth_password": str(a["password"]),
                "release_version": str(a.get("release_version") or "OB56"),
                "client_version": str(a.get("client_version") or "1.135.3"),
                "client_version_code": str(a.get("client_version_code") or "2019121489"),
                "aes_ak": ak_val,
                "iv_i": iv_val,
                "server_time": st_val,
            }
            _existing_c = br_engine.cache_get(uid_s) or cache_get(uid_s)
            if not entry.get("access_token") and isinstance(_existing_c, dict) and _existing_c.get("access_token"):
                entry["access_token"] = _existing_c["access_token"]
            if entry.get("access_token") or entry.get("token"):
                cache_set(uid_s, entry)
                br_engine.cache_set(uid_s, entry)

        _prog(f"[LAUNCH] Launching {len(accounts)} BR Glory bot workers into lobby...")
        for i, a in enumerate(accounts):
            uid_s = str(a["uid"])
            acc_id_s = str(a.get("account_id") or uid_s)
            bot_state.register_account(
                uid=acc_id_s,
                nickname=str(a.get("name") or a.get("nickname") or f"JXE_{uid_s[-4:]}"),
                region=region,
                level=int(a.get("level", 2) or 2),
                exp=int(a.get("exp", 48) or 48),
                likes=0,
                token=a.get("jwt_token") or a.get("token"),
                auth_uid=uid_s,
                group_id=gid,
                clan_id=str(clan_id),
            )
            bot_state.update_status(acc_id_s, "CONNECTING", 0)
            task = asyncio.create_task(br_engine.account_loop_guest(
                uid_s, a["password"],
                region_override=region, clan_override=clan_id,
                group_id=gid
            ))
            bot_state.account_workers[uid_s] = task
            _prog(f"   [OK] Bot worker {i+1}/{len(accounts)} active (UID: {a['uid']})")

        bot_state.create_meta["stage_text"] = f"Group ready · {len(accounts)}/{count} bots live!"
        _prog(f"[READY] All {len(accounts)} AURA FFX bots active & matchmaking!")
        return accounts

    except Exception as e:
        _prog(f"[ERR] Error during squad creation: {e}")
        return []
    finally:
        bot_state.creating = False
        bot_state.create_meta["active"] = False


# ==================== WEB HANDLERS & ROUTING ====================
async def serve_index(request):
    if not _current_user(request):
        raise aiohttp.web.HTTPFound("/")
    path = os.path.join(TEMPLATES_DIR, "index.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>AURA FFX</h1><p>index.html not found</p>", content_type="text/html")


async def serve_dashboard(request):
    if not _current_user(request):
        raise aiohttp.web.HTTPFound("/")
    path = os.path.join(TEMPLATES_DIR, "dashboard.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=_apply_brand(f.read()), content_type="text/html")
    return aiohttp.web.Response(text=_apply_brand("<h1>AURA FFX</h1><p>dashboard.html not found</p>"), content_type="text/html")


async def serve_login(request):
    if _current_user(request):
        raise aiohttp.web.HTTPFound("/dashboard")
    path = os.path.join(TEMPLATES_DIR, "login.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=_apply_brand(f.read()), content_type="text/html")
    return aiohttp.web.Response(text=_apply_brand("<h1>AURA FFX</h1><p>login.html not found</p>"), content_type="text/html")


async def serve_admin(request):
    path = os.path.join(TEMPLATES_DIR, "admin.html")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return aiohttp.web.Response(text="<h1>AURA FFX</h1><p>admin.html not found</p>", content_type="text/html")


def _read_memory_mb() -> Tuple[float, float]:
    try:
        import resource as _res
        rss_kb = float(_res.getrusage(_res.RUSAGE_SELF).ru_maxrss or 0)
        if sys.platform == "darwin":
            rss_mb = rss_kb / (1024.0 * 1024.0)
        else:
            rss_mb = rss_kb / 1024.0
        return round(rss_mb, 1), round(rss_mb, 1)
    except Exception:
        return 0.0, 0.0


async def api_ping(request):
    mem_mb, rss_mb = _read_memory_mb()
    return aiohttp.web.json_response({
        "pong": True,
        "app": BRAND_NAME,
        "version": "OB56",
        "uptime_seconds": max(1, int(time.time() - bot_state.start_time)),
        "used_bots": _count_active_instance_bots(),
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "bots_per_squad": BOTS_PER_SQUAD,
        "squads": len(load_all_team_files()),
        "memory_mb": mem_mb,
        "rss_mb": rss_mb,
        "self_ping_enabled": bool(KEEP_ALIVE_URL),
        "keep_alive_interval_min": KEEP_ALIVE_INTERVAL_MIN,
        "last_ping_at": _LAST_PING_AT,
        "last_ping_ok": _LAST_PING_OK,
        "last_ping_status": _LAST_PING_STATUS,
    })


def _resolve_weekly_baseline(ch: dict, cur_t: int, cur_w: int) -> int:
    """Resolve the initial weekly glory baseline for Started Glory / Was display."""
    if ch.get("weekly_baseline_locked"):
        init_w = int(ch.get("initial_weekly_glory") or 0)
        if init_w > 0:
            return init_w

    init_w = ch.get("initial_weekly_glory")
    if init_w is not None and int(init_w or 0) > 0:
        return int(init_w)

    init_t = int(ch.get("initial_total_glory") or 0)
    if cur_w <= 0:
        return 0

    if cur_t > 0 and cur_t == cur_w and 0 < init_t <= cur_w:
        return init_t

    if init_t > 0 and cur_t >= init_t:
        derived = cur_w - (cur_t - init_t)
        if derived > 0:
            return derived

    nz = [int(p.get("weekly_glory") or 0) for p in (ch.get("history") or []) if int(p.get("weekly_glory") or 0) > 0]
    if nz and nz[0] < cur_w:
        return nz[0]

    return 0


async def api_stats(request):
    _, err = _require_admin(request)
    if err:
        return err
    accs = list(bot_state.accounts.values())
    online = sum(
        1 for a in accs
        if not a.get("is_paused")
        and any(k in str(a.get("status", "")).upper() for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING"))
    )
    active_matches = sum(int(a.get("active_matches", 0) or 0) for a in accs)
    uptime = max(1, int(time.time() - bot_state.start_time))
    uptime_h = max(0.016, uptime / 3600.0)
    clan_hist = _load_clan_history()
    teams_raw = load_all_team_files()
    clan_summaries = {}
    for cid in {str(t.get("clan_id") or "") for t in teams_raw if t.get("clan_id")}:
        ch = clan_hist.get(cid, {})
        latest = dict(_clan_info_cache.get(cid, {}).get("data") or ch.get("last_info") or {})
        if not latest:
            latest = {
                "clan_id": cid,
                "clan_name": f"Guild {cid}",
                "level": 1,
                "member_count": 0,
                "capacity": 55,
                "captain_uid": 0,
                "slogan": "",
                "total_glory": 0,
                "weekly_glory": 0,
                "initial_total_glory": 0,
                "initial_weekly_glory": 0,
                "weekly_baseline_locked": False,
                "total_gained": 0,
                "weekly_gained": 0,
                "history": [],
                "sync_ok": False,
                "updated_at": 0,
            }
        else:
            cur_t = int(latest.get("total_glory", 0) or 0)
            cur_w = int(latest.get("weekly_glory", 0) or 0)
            init_t = int(ch.get("initial_total_glory") or cur_t or 0)
            init_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
            locked_w = bool(ch.get("weekly_baseline_locked"))
            latest["initial_total_glory"] = init_t
            latest["initial_weekly_glory"] = init_w
            latest["weekly_baseline_locked"] = locked_w
            latest["total_gained"] = max(0, cur_t - init_t) if init_t > 0 else 0
            latest["weekly_gained"] = max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0
            latest["history"] = ch.get("history", [])[-40:]
            latest["sync_ok"] = bool(latest.get("sync_ok", ch.get("last_sync_ok", False)))
            latest["updated_at"] = int(latest.get("updated_at") or ch.get("last_sync_at") or 0)
        clan_summaries[cid] = latest

    real_weekly_glory = sum(int(c.get("weekly_glory", 0) or 0) for c in clan_summaries.values())
    real_weekly_gained = sum(int(c.get("weekly_gained", 0) or 0) for c in clan_summaries.values())
    real_bots_glory = 0
    enriched_accs = []
    for a in accs:
        ac = _sanitize_account(a)
        cid_a = str(ac.get("clan_id") or "")
        uid_a = str(ac.get("uid") or "")
        auid_a = str(ac.get("auth_uid") or "")
        mg_map = (clan_hist.get(cid_a, {}) or {}).get("member_glory", {})
        if not mg_map and cid_a in clan_summaries:
            mg_map = clan_summaries[cid_a].get("member_glory", {}) or {}
        if mg_map:
            b_glory = int(mg_map.get(uid_a) or mg_map.get(auid_a) or 0)
        else:
            b_glory = int(ac.get("clan_glory") or 0)
        ac["clan_glory"] = b_glory
        real_bots_glory += b_glory
        enriched_accs.append(ac)

    data = {
        "accounts": enriched_accs,
        "logs": [],
        "total_accounts": len(enriched_accs),
        "total_online": online,
        "total_matches": bot_state.total_matches,
        "total_matches_started": bot_state.matches_started,
        "total_active_matches": active_matches,
        "total_gained_exp": bot_state.total_exp_gained,
        "total_glory": real_weekly_glory if real_weekly_glory > 0 else real_bots_glory,
        "real_weekly_glory": real_weekly_glory,
        "real_weekly_gained": real_weekly_gained,
        "real_bots_glory": real_bots_glory,
        "uptime": uptime,
        "exp_per_hour": int(bot_state.total_exp_gained / uptime_h),
        "matches_per_hour": int(bot_state.matches_started / uptime_h),
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-30:],
        "team_size": sum(len(ts["peers"]) for ts in _team_states.values()),
        "max_concurrent_matches": br_engine.MAX_CONCURRENT_MATCHES,
        "clans": clan_summaries,
    }
    return aiohttp.web.Response(
        text=json.dumps(data, default=str, ensure_ascii=False),
        content_type="application/json",
        charset="utf-8"
    )


async def api_state(request):
    _, err = _require_admin(request)
    if err:
        return err
    data = {
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-40:],
        "accounts": [_sanitize_account(a) for a in bot_state.accounts.values()],
        "team_groups": list(_team_states.keys()),
    }
    return _json_etag_response(request, data)


async def api_progress(request):
    _, err = _require_admin(request)
    if err:
        return err
    return aiohttp.web.json_response({
        "creating": bot_state.creating,
        "create_meta": bot_state.create_meta,
        "create_progress": bot_state.create_progress[-50:],
    })


async def api_logs_clear(request):
    _, err = _require_admin(request)
    if err:
        return err
    bot_state.logs = []
    return aiohttp.web.json_response({"ok": True})


def _clean_name_prefix(raw: Any, default: str = "AURA") -> str:
    s = "".join(ch for ch in str(raw or "").strip() if ch.isprintable() and ch not in "\r\n\t")
    s = s.strip().rstrip("_")
    return s[:7] if s else default


def _count_active_instance_bots() -> int:
    """Count unique bots currently stored on this Render instance (hard cap: MAX_BOTS_PER_INSTANCE)."""
    _invalidate_teams_memo()
    keys = set()
    for t in load_all_team_files():
        accs = t.get("accounts") or []
        if accs:
            for a in accs:
                k = str(a.get("uid") or a.get("account_id") or "").strip()
                if k:
                    keys.add(k)
        else:
            for u in (t.get("uids") or t.get("account_ids") or []):
                u = str(u or "").strip()
                if u:
                    keys.add(u)
    return len(keys)


def _bot_limit_error(requested: int, used: int):
    rem = max(0, MAX_BOTS_PER_INSTANCE - used)
    return aiohttp.web.json_response({
        "ok": False,
        "error": f"Server limit locked at {MAX_BOTS_PER_INSTANCE} bots ({used}/{MAX_BOTS_PER_INSTANCE} active, {rem} left). Delete a squad first.",
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used,
        "remaining_bots": rem,
    }, status=409)


async def api_create_team(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        region = str(body.get("region", "BD")).upper()
        if region not in REGION_LANG:
            region = "BD"
        clan_id = str(body.get("clan_id", "")).strip()
        if not clan_id or not clan_id.isdigit() or not (4 <= len(clan_id) <= 20):
            return aiohttp.web.json_response({"ok": False, "error": "Valid numeric clan_id required"}, status=400)
        count = max(1, min(MAX_BOTS_PER_INSTANCE, int(body.get("count", MAX_BOTS_PER_INSTANCE))))
        name_prefix = _clean_name_prefix(body.get("name_prefix"), "AURA")
        if bot_state.creating:
            return aiohttp.web.json_response({"ok": False, "error": "Creation already in progress"})
        used_bots = _count_active_instance_bots()
        if used_bots + count > MAX_BOTS_PER_INSTANCE:
            return _bot_limit_error(count, used_bots)
        asyncio.create_task(create_four_accounts(region, clan_id, count, name_prefix, owner_username="admin"))
        return aiohttp.web.json_response({
            "ok": True,
            "msg": f"Creating {count} {name_prefix}々XXXX bots for {region}...",
            "max_bots": MAX_BOTS_PER_INSTANCE,
            "used_bots": used_bots + count,
            "remaining_bots": max(0, MAX_BOTS_PER_INSTANCE - (used_bots + count)),
        })
    except Exception:
        return aiohttp.web.json_response({"ok": False, "error": "Failed to start squad creation"}, status=400)


async def api_account_add(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        uid = str(body.get("uid", "")).strip()
        pwd = str(body.get("password", "")).strip()
        if not uid or not pwd or not _VALID_ID_RE.match(uid):
            return aiohttp.web.json_response({"status": "error", "error": "Valid UID and password required"}, status=400)
        used_bots = _count_active_instance_bots()
        if used_bots >= MAX_BOTS_PER_INSTANCE:
            return _bot_limit_error(1, used_bots)
        task = asyncio.create_task(br_engine.account_loop_guest(uid, pwd))
        bot_state.account_workers[uid] = task
        return aiohttp.web.json_response({"status": "ok"})
    except Exception:
        return aiohttp.web.json_response({"status": "error", "error": "Failed to add account"}, status=400)


async def api_account_delete(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        uid = str(body.get("uid", "")).strip()
        auth_uid = str(body.get("auth_uid", "")).strip()
        for k in (uid, auth_uid, bot_state.game_to_auth_id.get(uid), bot_state.auth_to_game_id.get(uid)):
            if not k:
                continue
            if k in bot_state.account_workers:
                bot_state.account_workers[k].cancel()
                bot_state.account_workers.pop(k, None)
            bot_state.accounts.pop(k, None)
            cache_invalidate(k)
            try:
                br_engine.cache_invalidate(k)
            except Exception:
                pass
        return aiohttp.web.json_response({"status": "ok"})
    except Exception:
        return aiohttp.web.json_response({"status": "error", "error": "Failed to delete account"}, status=400)


async def api_account_refresh(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        uid = str(body.get("uid", "")).strip()
        asyncio.create_task(br_engine.refresh_account_profile(bot_state._resolve_uid(uid)))
        return aiohttp.web.json_response({"status": "ok"})
    except Exception:
        return aiohttp.web.json_response({"status": "error", "error": "Failed to refresh account"}, status=400)


async def api_account_pause(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        uid = str(body.get("uid", "")).strip()
        new_state = bot_state.toggle_pause(uid)
        return aiohttp.web.json_response({"status": "ok", "is_paused": new_state})
    except Exception:
        return aiohttp.web.json_response({"status": "error", "error": "Failed to toggle pause"}, status=400)


async def api_account_pause_all(request):
    _, err = _require_admin(request)
    if err:
        return err
    try:
        accs = list(bot_state.accounts.keys())
        all_paused = all(bot_state.is_paused(u) for u in accs) if accs else False
        new_state = not all_paused
        for u in accs:
            bot_state.toggle_pause(u, new_state)
        return aiohttp.web.json_response({"status": "ok", "all_paused": new_state})
    except Exception:
        return aiohttp.web.json_response({"status": "error", "error": "Failed to update bots"}, status=400)


async def api_account_restart(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        uid = str(body.get("uid", "")).strip()
        if not uid:
            return aiohttp.web.json_response({"ok": False, "error": "UID required"})
        resolved_key = bot_state._resolve_uid(uid)
        alt_auth = bot_state.game_to_auth_id.get(resolved_key) or uid
        for k in {uid, resolved_key, alt_auth}:
            if k in bot_state.account_workers:
                try:
                    bot_state.account_workers[k].cancel()
                except Exception:
                    pass
                bot_state.account_workers.pop(k, None)

        pwd = ""
        reg = None
        clan = None
        gid = "default"
        launch_uid = alt_auth
        for a in load_accounts():
            if str(a.get("uid")) in (uid, alt_auth) or str(a.get("account_id")) in (uid, resolved_key):
                pwd = a.get("password", "")
                launch_uid = str(a.get("uid") or launch_uid)
                break
        if not pwd:
            for t in load_all_team_files():
                for a in t.get("accounts", []):
                    if str(a.get("uid")) in (uid, alt_auth) or str(a.get("account_id")) in (uid, resolved_key):
                        pwd = str(a.get("password", ""))
                        reg = t.get("region")
                        clan = t.get("clan_id")
                        gid = str(t.get("group_id") or t.get("clan_id") or "default")
                        launch_uid = str(a.get("uid") or launch_uid)
                        break
                if pwd:
                    break
        if not pwd:
            cred = bot_state.account_credentials.get(uid) or bot_state.account_credentials.get(resolved_key) or {}
            pwd = str(cred.get("auth_password") or cred.get("password") or "")
            launch_uid = str(cred.get("auth_uid") or cred.get("uid") or launch_uid)
            reg = reg or cred.get("region")
        if pwd:
            task = asyncio.create_task(br_engine.account_loop_guest(
                launch_uid, pwd, region_override=reg, clan_override=clan, group_id=gid
            ))
            bot_state.account_workers[launch_uid] = task
            bot_state.update_status(resolved_key, "CONNECTING", 0)
            bot_state.log(f"[RESTART] Restarted bot worker for UID {launch_uid}", "info")
            return aiohttp.web.json_response({"ok": True, "message": f"Worker restarted for {launch_uid}"})
        return aiohttp.web.json_response({"ok": False, "error": "Account not found"})
    except Exception:
        return aiohttp.web.json_response({"ok": False, "error": "Failed to restart worker"}, status=400)


# Single Admin Password Auth APIs
async def api_register(request):
    return aiohttp.web.json_response({"ok": False, "error": "Public registration is disabled"}, status=403)


async def api_setup_status(request):
    return aiohttp.web.json_response({
        "ok": True,
        "needs_setup": not _is_admin_configured(),
        "brand_name": BRAND_NAME,
        "max_bots": MAX_BOTS_PER_INSTANCE,
    })


async def api_setup(request):
    global _ADMIN_PASSWORD_HASH
    if _is_admin_configured():
        return aiohttp.web.json_response({"ok": False, "error": "Admin password is already configured."}, status=403)
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    pw = str(body.get("password", ""))
    confirm = str(body.get("confirm", pw))
    if len(pw) < 6:
        return aiohttp.web.json_response({"ok": False, "error": "Password must be at least 6 characters."}, status=400)
    if pw != confirm:
        return aiohttp.web.json_response({"ok": False, "error": "Passwords do not match."}, status=400)
    _ADMIN_PASSWORD_HASH = _hash_admin_password(pw)
    _save_runtime_config()
    tok = _create_admin_session()
    resp = aiohttp.web.json_response({"ok": True, "is_admin": True, "max_bots": MAX_BOTS_PER_INSTANCE})
    _set_session_cookie(resp, request, tok)
    bot_state.log("[AUTH] First-run admin password configured.", "info")
    return resp


async def _handle_password_login(request):
    if not _is_admin_configured():
        return aiohttp.web.json_response({"ok": False, "needs_setup": True, "error": "Set your admin password first."}, status=503)
    ip = _client_ip(request)
    allowed, retry_after = _check_login_rate_limit(ip)
    if not allowed:
        return aiohttp.web.json_response(
            {"ok": False, "error": f"Too many attempts. Try again in {retry_after}s."},
            status=429,
            headers={"Retry-After": str(retry_after)},
        )
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    pw = str(body.get("password", ""))
    if not _verify_admin_password(pw):
        _record_login_failure(ip)
        return aiohttp.web.json_response({"ok": False, "error": "Invalid password"}, status=401)
    _reset_login_failures(ip)
    tok = _create_admin_session()
    resp = aiohttp.web.json_response({"ok": True, "is_admin": True, "unlimited": False, "max_bots": MAX_BOTS_PER_INSTANCE})
    _set_session_cookie(resp, request, tok)
    return resp


async def api_login(request):
    return await _handle_password_login(request)


async def api_settings_get(request):
    _, err = _require_admin(request)
    if err:
        return err
    return aiohttp.web.json_response({"ok": True, "settings": _get_public_settings()})


async def api_settings_upload(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        source_label = "file.mamun"
        if isinstance(body.get("content"), str):
            raw_content = body["content"]
            if len(raw_content) > 32768:
                return aiohttp.web.json_response({"ok": False, "error": "Config file too large (max 32 KB)."}, status=400)
            cfg_map = _parse_mamun_config(raw_content)
            source_label = str(body.get("filename") or "file.mamun")
        elif isinstance(body.get("settings"), dict):
            cfg_map = body["settings"]
            source_label = "settings_form"
        else:
            return aiohttp.web.json_response({"ok": False, "error": "Provide file.mamun content or settings object."}, status=400)
        applied, skipped, ping_changed = _apply_settings_map(cfg_map, source_label)
        if not applied and not skipped:
            return aiohttp.web.json_response({"ok": False, "error": "No valid keys found in file.mamun."}, status=400)
        if ping_changed:
            _restart_self_ping_task()
        bot_state.log(f"[SETTINGS] Loaded {len(applied)} setting(s) from {_RUNTIME_CONFIG_SOURCE or source_label}.", "info")
        return aiohttp.web.json_response({"ok": True, "applied": applied, "skipped": skipped, "settings": _get_public_settings()})
    except Exception as ex:
        return aiohttp.web.json_response({"ok": False, "error": str(ex) or "Invalid file.mamun format."}, status=400)


async def api_settings_template(request):
    _, err = _require_admin(request)
    if err:
        return err
    lines = [
        "# AURA FFX Runtime Configuration (file.mamun)",
        "# Upload this file in Dashboard -> Settings",
        f"BRAND_NAME={BRAND_NAME}",
        f"MAX_BOTS={MAX_BOTS_PER_INSTANCE}",
        f"KEEP_ALIVE_URL={KEEP_ALIVE_URL}",
        f"KEEP_ALIVE_INTERVAL_MIN={KEEP_ALIVE_INTERVAL_MIN}",
        f"AUTO_JOIN_CLAN_ID={AUTO_JOIN_CLAN_ID}",
        "# Optional: uncomment to update admin password (stored as scrypt hash only)",
        "# ADMIN_PASSWORD=",
        "",
    ]
    return aiohttp.web.Response(
        text="\n".join(lines),
        content_type="text/plain",
        headers={"Content-Disposition": 'attachment; filename="file.mamun"'},
    )


async def api_settings_reset(request):
    global BRAND_NAME, _BRAND_SLUG, MAX_BOTS_PER_INSTANCE, UNLIMITED_CREDITS
    global KEEP_ALIVE_URL, KEEP_ALIVE_INTERVAL_MIN, AUTO_JOIN_CLAN_ID
    global _RUNTIME_CONFIG_LOADED_AT, _RUNTIME_CONFIG_SOURCE
    _, err = _require_admin(request)
    if err:
        return err
    BRAND_NAME = _sanitize_brand(os.environ.get("BRAND_NAME", DEFAULT_BRAND))
    _BRAND_SLUG = _make_brand_slug(BRAND_NAME)
    try:
        MAX_BOTS_PER_INSTANCE = max(1, min(32, int(os.environ.get("MAX_BOTS", str(DEFAULT_MAX_BOTS)))))
    except Exception:
        MAX_BOTS_PER_INSTANCE = DEFAULT_MAX_BOTS
    UNLIMITED_CREDITS = MAX_BOTS_PER_INSTANCE
    env_ka = _validate_public_http_url(os.environ.get("KEEP_ALIVE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "")
    KEEP_ALIVE_URL = env_ka if env_ka else ""
    try:
        KEEP_ALIVE_INTERVAL_MIN = max(1, min(60, int(os.environ.get("KEEP_ALIVE_INTERVAL_MIN", str(DEFAULT_PING_MIN)))))
    except Exception:
        KEEP_ALIVE_INTERVAL_MIN = DEFAULT_PING_MIN
    env_clan = str(os.environ.get("AUTO_JOIN_CLAN_ID", "")).strip()
    AUTO_JOIN_CLAN_ID = env_clan if (env_clan.isdigit() and 4 <= len(env_clan) <= 20) else ""
    _RUNTIME_CONFIG_LOADED_AT = 0
    _RUNTIME_CONFIG_SOURCE = ""
    _save_runtime_config()
    _restart_self_ping_task()
    bot_state.log("[SETTINGS] Reset runtime overrides to fixed defaults.", "info")
    return aiohttp.web.json_response({"ok": True, "settings": _get_public_settings()})


async def api_logout(request):
    tok = request.cookies.get("session")
    if tok and tok in _sessions:
        del _sessions[tok]
    resp = aiohttp.web.json_response({"ok": True})
    resp.del_cookie("session", path="/")
    return resp


async def api_me(request):
    s, err = _require_admin(request)
    if err:
        return err
    users = load_users()
    adm = users.get("admin", {})
    used_bots = _count_active_instance_bots()
    rem_bots = max(0, MAX_BOTS_PER_INSTANCE - used_bots)
    return aiohttp.web.json_response({
        "ok": True,
        "username": "admin",
        "is_admin": True,
        "credits": rem_bots,
        "unlimited": False,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used_bots,
        "remaining_bots": rem_bots,
        "guilds": adm.get("guilds", []),
    })


async def api_redeem(request):
    s, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    code = str(body.get("code", "")).strip().upper()
    coupons = load_coupons()
    if code not in coupons or coupons[code].get("used_by"):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid or expired coupon"}, status=400)
    credits = coupons[code].get("credits", 0)
    coupons[code]["used_by"] = s["username"]
    coupons[code]["used_at"] = time.time()
    save_coupons(coupons)
    return aiohttp.web.json_response({
        "ok": True,
        "credits_added": credits,
        "new_balance": UNLIMITED_CREDITS,
        "unlimited": True,
    })


def _decode_single_bundle_obj(chunk: str) -> Tuple[Optional[Any], Optional[str]]:
    txt = str(chunk or "").strip()
    if not txt:
        return None, "Empty bundle chunk"
    if txt.startswith("{") or txt.startswith("["):
        try:
            return json.loads(txt), None
        except Exception:
            return None, "Invalid JSON account bundle"
    payload = txt
    if ":" in txt:
        pfx, rest = txt.split(":", 1)
        if pfx.upper().startswith("AURA"):
            payload = rest.strip()
    payload = re.sub(r"\s+", "", payload)
    pad_len = (4 - len(payload) % 4) % 4
    try:
        raw_bytes = base64.urlsafe_b64decode(payload + ("=" * pad_len))
    except Exception:
        return None, "Invalid base64 encoding in bundle"
    if raw_bytes[:2] == b"\x1f\x8b":
        try:
            max_out = 262144
            with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as gz:
                dec = gz.read(max_out + 1)
            if len(dec) > max_out:
                return None, "Decompressed bundle exceeds 256 KB limit"
            return json.loads(dec.decode("utf-8")), None
        except Exception:
            return None, "Could not decompress AURA4 bundle"
    try:
        return json.loads(raw_bytes.decode("utf-8")), None
    except Exception:
        return None, "Unrecognized bundle format"


def _split_custom_bundle_chunks(txt: str) -> List[str]:
    """Split one or more AURA4:... (or whitespace-separated) bundles safely."""
    if txt.startswith("{") or txt.startswith("["):
        return [txt]
    # Split before each AURA<ver>: prefix (handles space, newline, comma, semicolon separators AND wrapped lines)
    aura_parts = [p.strip(" \t\r\n,;") for p in re.split(r"(?=(?:^|[\s,;])AURA[A-Za-z0-9]*:)", txt, flags=re.I)]
    aura_parts = [p for p in aura_parts if p and re.match(r"^AURA[A-Za-z0-9]*:", p, flags=re.I)]
    if len(aura_parts) >= 2:
        return aura_parts
    # Fallback: if multiple raw base64url tokens are separated by whitespace/comma/semicolon
    ws_parts = [p.strip() for p in re.split(r"[\s,;]+", txt) if p.strip()]
    if len(ws_parts) >= 2 and all(len(p) >= 20 for p in ws_parts) and not re.match(r"^AURA[A-Za-z0-9]*:", ws_parts[0], flags=re.I):
        return ws_parts
    return [txt]


def _parse_custom_bundle(raw_text: str, fallback_region: str = "BD") -> Tuple[Optional[dict], Optional[str]]:
    """Safely parse one or more AURA4:<b64url-gzip-json> bundles (space/newline separated) and merge unique accounts."""
    txt = str(raw_text or "").strip()
    if not txt:
        return None, "Account bundle code is required"
    if len(txt) > 196608:
        return None, "Bundle is too large (max 192 KB)"

    chunks = _split_custom_bundle_chunks(txt)
    if len(chunks) > 16:
        return None, "Too many bundles pasted at once (max 16)"

    bundle_reg = ""
    cleaned = []
    seen_uids = set()
    for idx, ch in enumerate(chunks, 1):
        obj, derr = _decode_single_bundle_obj(ch)
        if derr:
            return None, (f"Bundle #{idx}: {derr}" if len(chunks) > 1 else derr)
        if isinstance(obj, list):
            ch_reg = fallback_region
            raw_accs = obj
        elif isinstance(obj, dict):
            ch_reg = str(obj.get("region") or fallback_region or "BD").upper()
            raw_accs = obj.get("accounts")
        else:
            return None, (f"Bundle #{idx}: must contain an accounts list" if len(chunks) > 1 else "Bundle must contain an accounts list")

        if not isinstance(raw_accs, list) or not raw_accs:
            return None, (f"Bundle #{idx}: no accounts found" if len(chunks) > 1 else "No accounts found in bundle")

        if not bundle_reg and ch_reg in REGION_LANG:
            bundle_reg = ch_reg

        for a in raw_accs:
            if not isinstance(a, dict):
                continue
            uid_s = str(a.get("uid") or "").strip()
            pwd_s = str(a.get("password") or "").strip()
            if not uid_s or not pwd_s or not uid_s.isdigit():
                continue
            if uid_s in seen_uids:
                continue
            seen_uids.add(uid_s)
            reg_a = str(a.get("region") or ch_reg or fallback_region or "BD").upper()
            if reg_a not in REGION_LANG:
                reg_a = fallback_region if fallback_region in REGION_LANG else "BD"
            cleaned.append({
                "uid": uid_s,
                "password": pwd_s,
                "account_id": str(a.get("account_id") or uid_s).strip(),
                "name": str(a.get("name") or a.get("nickname") or f"AURA_{uid_s[-4:]}").strip(),
                "region": reg_a,
                "jwt_token": str(a.get("jwt_token") or a.get("token") or "").strip(),
                "server_url": _normalize_server_url(a.get("server_url"), reg_a),
                "functional_addrs": str(a.get("functional_addrs") or "").strip(),
                "informational_addrs": str(a.get("informational_addrs") or "").strip(),
                "open_id": str(a.get("open_id") or "").strip(),
                "platform": str(a.get("platform") or "4").strip(),
                "access_token": str(a.get("access_token") or "").strip(),
                "server_time": int(a.get("server_time") or time.time()),
                "aes_ak": str(a.get("aes_ak") or "").strip(),
                "iv_i": str(a.get("iv_i") or "").strip(),
                "release_version": str(a.get("release_version") or "OB56").strip(),
                "client_version": str(a.get("client_version") or "1.135.3").strip(),
                "client_version_code": str(a.get("client_version_code") or "2019121489").strip(),
                "level": int(a.get("level") or 2),
                "exp": int(a.get("exp") or 48),
                "device_id": str(a.get("device_id") or "").strip(),
                "client_ip": str(a.get("client_ip") or "").strip(),
                "device_model": str(a.get("device_model") or "").strip(),
                "system_software": str(a.get("system_software") or "").strip(),
                "gpu_renderer": str(a.get("gpu_renderer") or "").strip(),
                "gpu_version": str(a.get("gpu_version") or "").strip(),
            })

    if not cleaned:
        return None, "No valid numeric UID + password accounts found in bundle"
    eff_reg = bundle_reg if bundle_reg in REGION_LANG else cleaned[0]["region"]
    return {"region": eff_reg, "accounts": cleaned, "bundle_count": len(chunks)}, None


def _persist_custom_devices(accounts: list) -> None:
    devs = {}
    if os.path.exists(DEVICES_FILE):
        try:
            with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    devs = d
        except Exception:
            devs = {}
    changed = False
    for a in accounts:
        uid_s = str(a.get("uid") or "")
        did = str(a.get("device_id") or "")
        if not uid_s or not did:
            continue
        devs[uid_s] = {
            "unique_device_id": did,
            "client_ip": a.get("client_ip") or random.choice(REGIONAL_IPS.get(canonical_region(a.get("region", "BD")), REGIONAL_IPS["BD"])),
            "brand": "samsung",
            "model": a.get("device_model") or "samsung SM-E135F",
            "gpu_renderer": a.get("gpu_renderer") or "Mali-G52",
            "system_software": a.get("system_software") or "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
        }
        changed = True
    if changed:
        _atomic_write_json(DEVICES_FILE, devs, indent=2)


async def launch_custom_accounts(region: str, clan_id: str, accounts: list, owner_username: Optional[str] = "admin"):
    count = len(accounts)
    bot_state.creating = True
    bot_state.create_progress = []
    bot_state.create_meta = {
        "active": True,
        "step": 2,
        "done": 0,
        "total": count,
        "region": region,
        "clan_id": str(clan_id),
        "started_at": time.time(),
        "stage_text": f"Importing {count} custom account(s)...",
    }

    def _prog(s: str):
        bot_state.create_progress.append(s)
        bot_state.create_meta["stage_text"] = str(s)
        bot_state.log(s, "info")

    try:
        _prog(f"[AURA FFX CUSTOM] Importing {count} custom account(s) for Guild {clan_id} ({region})...")
        _persist_custom_devices(accounts)
        team_accounts = [
            {
                "uid": str(a["uid"]),
                "password": str(a["password"]),
                "account_id": str(a.get("account_id") or a["uid"]),
                "nickname": str(a.get("name") or f"AURA_{str(a['uid'])[-4:]}"),
                "jwt_token": str(a.get("jwt_token") or ""),
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": str(a.get("functional_addrs") or ""),
                "informational_addrs": str(a.get("informational_addrs") or ""),
                "server_time": int(a.get("server_time") or time.time()),
                "aes_ak": str(a.get("aes_ak") or ""),
                "iv_i": str(a.get("iv_i") or ""),
                "release_version": str(a.get("release_version") or "OB56"),
                "client_version": str(a.get("client_version") or "1.135.3"),
                "client_version_code": str(a.get("client_version_code") or "2019121489"),
            }
            for a in accounts
        ]
        gid = save_team_file(clan_id, region, team_accounts, owner_username=owner_username or "admin")
        br_engine.set_group_expected_bots(gid, count)
        bot_state.create_meta["step"] = 3
        bot_state.create_meta["done"] = count
        _prog(f"[TEAM SAVED] Created Custom Group {gid} ({count} bots)")

        for a in accounts:
            uid_s = str(a["uid"])
            tok_val = a.get("jwt_token") or ""
            if not tok_val:
                continue
            ak_val = a.get("aes_ak")
            if isinstance(ak_val, str) and ak_val:
                try: ak_val = bytes.fromhex(ak_val)
                except Exception: ak_val = AES_KEY
            else:
                ak_val = AES_KEY
            iv_val = a.get("iv_i")
            if isinstance(iv_val, str) and iv_val:
                try: iv_val = bytes.fromhex(iv_val)
                except Exception: iv_val = AES_IV
            else:
                iv_val = AES_IV
            entry = {
                "uid": uid_s,
                "password": str(a["password"]),
                "account_id": str(a.get("account_id") or uid_s),
                "nickname": str(a.get("name") or f"AURA_{uid_s[-4:]}"),
                "region": region,
                "level": int(a.get("level", 2) or 2),
                "exp": int(a.get("exp", 48) or 48),
                "likes": 0,
                "token": tok_val,
                "server_url": _normalize_server_url(a.get("server_url"), region),
                "functional_addrs": a.get("functional_addrs") or ("" if str(region).upper() == "IND" else "148.222.66.154:39698"),
                "informational_addrs": a.get("informational_addrs") or ("" if str(region).upper() == "IND" else "202.81.106.44:39800"),
                "open_id": a.get("open_id") or "",
                "platform": a.get("platform") or "4",
                "access_token": a.get("access_token") or "",
                "auth_type": "guest",
                "auth_uid": uid_s,
                "auth_password": str(a["password"]),
                "release_version": str(a.get("release_version") or "OB56"),
                "client_version": str(a.get("client_version") or "1.135.3"),
                "client_version_code": str(a.get("client_version_code") or "2019121489"),
                "aes_ak": ak_val,
                "iv_i": iv_val,
                "server_time": int(a.get("server_time") or time.time()),
            }
            if entry.get("access_token") or entry.get("token"):
                cache_set(uid_s, entry)
                br_engine.cache_set(uid_s, entry)

        _prog(f"[LAUNCH] Launching {count} custom bot worker(s) into lobby...")
        for i, a in enumerate(accounts):
            uid_s = str(a["uid"])
            acc_id_s = str(a.get("account_id") or uid_s)
            if uid_s in bot_state.account_workers:
                try: bot_state.account_workers[uid_s].cancel()
                except Exception: pass
            bot_state.register_account(
                uid=acc_id_s,
                nickname=str(a.get("name") or f"AURA_{uid_s[-4:]}"),
                region=region,
                level=int(a.get("level", 2) or 2),
                exp=int(a.get("exp", 48) or 48),
                likes=0,
                token=a.get("jwt_token") or "",
                auth_uid=uid_s,
                group_id=gid,
                clan_id=str(clan_id),
            )
            bot_state.update_status(acc_id_s, "CONNECTING", 0)
            task = asyncio.create_task(br_engine.account_loop_guest(
                uid_s, a["password"],
                region_override=region, clan_override=clan_id,
                group_id=gid,
            ))
            bot_state.account_workers[uid_s] = task
            _prog(f"   [OK] Custom worker {i+1}/{count} active (UID: {uid_s})")

        bot_state.create_meta["stage_text"] = f"Custom squad ready · {count}/{count} bots live!"
        _prog(f"[READY] All {count} custom AURA FFX bots active & matchmaking!")
        return accounts
    except Exception:
        _prog("[ERR] Error launching custom squad.")
        return []
    finally:
        bot_state.creating = False
        bot_state.create_meta["active"] = False


async def api_start_guild_custom(request):
    s, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    guild_id = str(body.get("clan_id") or body.get("guild_id", "")).strip()
    if not guild_id or not guild_id.isdigit() or not (4 <= len(guild_id) <= 20):
        return aiohttp.web.json_response({"ok": False, "error": "Valid numeric Guild ID is required"}, status=400)
    raw_bundle = str(body.get("bundle") or body.get("accounts_code") or "").strip()
    req_region = str(body.get("region") or "BD").upper()
    if req_region not in REGION_LANG:
        req_region = "BD"
    parsed, perr = _parse_custom_bundle(raw_bundle, fallback_region=req_region)
    if perr:
        return aiohttp.web.json_response({"ok": False, "error": perr}, status=400)
    if bot_state.creating:
        return aiohttp.web.json_response({"ok": False, "error": "Another squad launch is already in progress. Wait a moment and retry."})
    try:
        req_count = max(1, min(MAX_BOTS_PER_INSTANCE, int(body.get("count", len(parsed["accounts"])))))
    except Exception:
        req_count = min(MAX_BOTS_PER_INSTANCE, len(parsed["accounts"]))
    selected_accs = parsed["accounts"][:req_count]
    used_bots = _count_active_instance_bots()
    if used_bots + len(selected_accs) > MAX_BOTS_PER_INSTANCE:
        return _bot_limit_error(len(selected_accs), used_bots)
    eff_region = str(body.get("region") or parsed["region"] or "BD").upper()
    if eff_region not in REGION_LANG:
        eff_region = parsed["region"] if parsed["region"] in REGION_LANG else "BD"

    users = load_users()
    u = users.setdefault("admin", _default_admin_record())
    u.setdefault("guilds", []).append({
        "guild_id": guild_id,
        "clan_id": guild_id,
        "count": len(selected_accs),
        "region": eff_region,
        "mode": "custom",
        "at": time.time(),
    })
    rem_after = max(0, MAX_BOTS_PER_INSTANCE - (used_bots + len(selected_accs)))
    u["credits"] = rem_after
    u["unlimited"] = False
    u["max_bots"] = MAX_BOTS_PER_INSTANCE
    save_users(users)
    asyncio.create_task(launch_custom_accounts(eff_region, guild_id, selected_accs, owner_username=s["username"]))
    return aiohttp.web.json_response({
        "ok": True,
        "count": len(selected_accs),
        "region": eff_region,
        "credits_left": rem_after,
        "unlimited": False,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used_bots + len(selected_accs),
        "remaining_bots": rem_after,
    })


async def api_start_guild(request):
    s, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    guild_id = str(body.get("clan_id") or body.get("guild_id", "")).strip()
    if not guild_id or not guild_id.isdigit() or not (4 <= len(guild_id) <= 20):
        return aiohttp.web.json_response({"ok": False, "error": "Valid numeric Guild / Clan ID is required"}, status=400)
    try:
        count = max(1, min(MAX_BOTS_PER_INSTANCE, int(body.get("count", MAX_BOTS_PER_INSTANCE))))
    except Exception:
        count = MAX_BOTS_PER_INSTANCE
    region = str(body.get("region", "BD")).upper()
    if region not in REGION_LANG:
        region = "BD"
    if bot_state.creating:
        return aiohttp.web.json_response({"ok": False, "error": "Another squad launch is already in progress. Wait a moment and retry."})
    used_bots = _count_active_instance_bots()
    if used_bots + count > MAX_BOTS_PER_INSTANCE:
        return _bot_limit_error(count, used_bots)
    users = load_users()
    u = users.setdefault("admin", _default_admin_record())
    u.setdefault("guilds", []).append({
        "guild_id": guild_id,
        "clan_id": guild_id,
        "count": count,
        "region": region,
        "at": time.time(),
    })
    rem_after = max(0, MAX_BOTS_PER_INSTANCE - (used_bots + count))
    u["credits"] = rem_after
    u["unlimited"] = False
    u["max_bots"] = MAX_BOTS_PER_INSTANCE
    save_users(users)
    name_prefix = _clean_name_prefix(body.get("name_prefix"), "AURA")
    asyncio.create_task(create_four_accounts(region, guild_id, count, name_prefix, owner_username="admin"))
    return aiohttp.web.json_response({
        "ok": True,
        "credits_left": rem_after,
        "unlimited": False,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used_bots + count,
        "remaining_bots": rem_after,
        "name_prefix": name_prefix,
    })


async def api_teams(request):
    _, err = _require_admin(request)
    if err:
        return err
    teams = load_all_team_files()
    hist = _load_clan_history()
    now = time.time()
    first_sync_clans = set()
    stale_clans = set()
    for t in teams:
        cid = str(t.get("clan_id") or "")
        reg = str(t.get("region") or "BD").upper()
        if not cid:
            continue
        cached_c = _clan_info_cache.get(cid)
        ch_rec_pre = hist.get(cid, {})
        if not cached_c or not ch_rec_pre.get("last_sync_ok"):
            first_sync_clans.add((cid, reg))
        elif (now - cached_c.get("ts", 0)) >= _CLAN_CACHE_TTL:
            stale_clans.add((cid, reg))

    if first_sync_clans:
        try:
            await asyncio.wait_for(
                asyncio.gather(*(fetch_clan_info_live(c, region=r) for c, r in first_sync_clans), return_exceptions=True),
                timeout=5.0,
            )
            hist = _load_clan_history()
            now = time.time()
        except Exception:
            pass

    enriched = []
    for t in teams:
        t_copy = dict(t)
        cid = str(t.get("clan_id") or "")
        reg = str(t.get("region") or "BD").upper()
        cached_c = _clan_info_cache.get(cid)
        c_data = dict((cached_c or {}).get("data") or hist.get(cid, {}).get("last_info") or {})
        ch_rec = hist.get(cid, {})
        member_glory_map = ch_rec.get("member_glory", {})
        init_member_glory_map = ch_rec.get("initial_member_glory", {})

        bots_live = []
        active_list = []
        played_list = []
        total_exp_gained = 0
        group_member_glory = 0
        group_member_gained = 0
        alive = 0
        for a in t.get("accounts", []):
            auid = str(a.get("uid", ""))
            gid = str(a.get("account_id", "") or auid)
            live = bot_state.get_account(auid) or bot_state.get_account(gid)
            st = str(live.get("status") or "CONNECTING").upper()
            paused = bool(live.get("is_paused") or st == "PAUSED")
            am = int(live.get("active_matches", 0) or 0)
            mp = int(live.get("matches_played", live.get("matches", 0)) or 0)
            gx = int(live.get("gained_exp", 0) or 0)
            in_guild = (gid in member_glory_map) or (auid in member_glory_map)
            mg = int(member_glory_map.get(gid) or member_glory_map.get(auid) or 0)
            img = int(init_member_glory_map.get(gid) or init_member_glory_map.get(auid) or 0)
            mg_gain = max(0, mg - img) if img > 0 else mg
            group_member_glory += mg
            group_member_gained += mg_gain
            if not paused and any(k in st for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING")):
                alive += 1
            active_list.append(am)
            played_list.append(mp)
            total_exp_gained += gx
            bots_live.append({
                "uid": str(live.get("uid") or gid),
                "auth_uid": auid,
                "nickname": live.get("nickname") or a.get("nickname") or f"AURA_{auid[-4:]}",
                "region": str(live.get("region") or t.get("region") or "BD"),
                "status": st,
                "is_paused": paused,
                "active_matches": am,
                "matches_played": mp,
                "level": int(live.get("level") or a.get("level") or 2),
                "exp": int(live.get("exp") or a.get("exp") or 48),
                "initial_exp": int(live.get("initial_exp") or live.get("exp") or a.get("exp") or 48),
                "gained_exp": gx,
                "likes": int(live.get("likes") or 0),
                "clan_glory": mg,
                "gained_glory": mg_gain,
                "honor_score": live.get("honor_score"),
                "in_guild": in_guild,
                "last_match_time": live.get("last_match_time") or "Ready",
                "updated_at": int(live.get("updated_at") or 0),
            })

        # 4 bots share 1 squad match -> deduplicate squad active/done counts using max across squad bots
        active_matches = max(active_list) if active_list else 0
        matches_played = max(played_list) if played_list else 0

        cur_t = int(c_data.get("total_glory", 0) or 0)
        cur_w = int(c_data.get("weekly_glory", 0) or 0)
        init_t = int(ch_rec.get("initial_total_glory") or cur_t or 0)
        init_w = _resolve_weekly_baseline(ch_rec, cur_t, cur_w)
        locked_w = bool(ch_rec.get("weekly_baseline_locked"))
        c_summary = {
            "clan_id": cid,
            "clan_name": c_data.get("clan_name") or f"Guild {cid}",
            "level": int(c_data.get("level", 1) or 1),
            "slogan": str(c_data.get("slogan") or ""),
            "captain_uid": int(c_data.get("captain_uid", 0) or 0),
            "member_count": int(c_data.get("member_count", 0) or 0),
            "capacity": int(c_data.get("capacity", 55) or 55),
            "region": str(c_data.get("region") or reg),
            "honor_points": int(c_data.get("honor_points", 0) or 0),
            "total_glory": cur_t,
            "weekly_glory": cur_w,
            "initial_total_glory": init_t,
            "initial_weekly_glory": init_w,
            "weekly_baseline_locked": locked_w,
            "total_gained": max(0, cur_t - init_t) if init_t > 0 else 0,
            "weekly_gained": max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0,
            "history": ch_rec.get("history", [])[-40:],
            "sync_ok": bool(c_data.get("sync_ok", ch_rec.get("last_sync_ok", False))),
            "updated_at": int(c_data.get("updated_at") or ch_rec.get("last_sync_at") or 0),
        }

        squad_gid = str(t.get("group_id") or cid or "default")
        squad_mode = str(t.get("game_mode") or br_engine.get_group_mode(squad_gid) or "br_ranked")
        if squad_mode == "br_solo":
            squad_mode = "br_classic_squad"
        if squad_mode not in ("br_ranked", "br_classic_squad", "lone_wolf"):
            squad_mode = "br_ranked"
        try:
            squad_target_lv = max(2, min(100, int(t.get("target_level") or 8)))
        except Exception:
            squad_target_lv = 8
        matched_cnt = sum(1 for b in bots_live if b.get("in_guild"))
        t_copy["accounts"] = _sanitize_team_accounts(t.get("accounts", []))
        t_copy["group_id"] = squad_gid
        t_copy["game_mode"] = squad_mode
        t_copy["target_level"] = squad_target_lv
        t_copy["clan_name"] = c_summary["clan_name"]
        t_copy["clan_info"] = c_summary
        t_copy["group_glory"] = group_member_glory
        t_copy["group_glory_gained"] = group_member_gained
        t_copy["guild_members_matched"] = matched_cnt
        t_copy["bots_live"] = bots_live
        t_copy["alive_bots"] = alive
        t_copy["active_matches"] = active_matches
        t_copy["matches_played"] = matches_played
        t_copy["total_gained_exp"] = total_exp_gained
        t_copy["uptime_seconds"] = max(1, int(now - max(float(t.get("created_at") or bot_state.start_time), bot_state.start_time)))
        enriched.append(t_copy)

    for cid, reg in stale_clans:
        try:
            _spawn_bg_task(fetch_clan_info_live(cid, region=reg))
        except Exception:
            pass
    return _json_etag_response(request, {"ok": True, "teams": enriched, "max_concurrent_matches": br_engine.MAX_CONCURRENT_MATCHES})


async def api_team_delete(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    group_id = str(body.get("group_id") or "").strip()
    clan_id = str(body.get("clan_id") or "").strip()
    if group_id and not _VALID_ID_RE.match(group_id):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid group_id"}, status=400)
    if clan_id and not clan_id.isdigit():
        return aiohttp.web.json_response({"ok": False, "error": "Invalid clan_id"}, status=400)
    if not group_id and not clan_id:
        return aiohttp.web.json_response({"ok": False, "error": "group_id or clan_id required"}, status=400)
    paths = []
    if os.path.exists(TEAMS_DIR):
        for fname in os.listdir(TEAMS_DIR):
            if fname.startswith("group_") and fname.endswith(".json"):
                fp = os.path.join(TEAMS_DIR, fname)
                try:
                    with open(fp, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    tgid = str(d.get("group_id") or d.get("clan_id") or "")
                    tcid = str(d.get("clan_id") or "")
                    if group_id:
                        if tgid == group_id or fname == f"group_{group_id}.json":
                            paths.append(fp)
                    elif clan_id and tcid == clan_id:
                        paths.append(fp)
                except Exception:
                    pass
    now_t = time.time()
    for tk in [k for k, v in _DELETED_SNAPSHOTS.items() if float(v.get("expires_at", 0)) <= now_t]:
        _DELETED_SNAPSHOTS.pop(tk, None)
    snap_teams = []
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    d = json.load(f)
                snap_teams.append(d)
                del_gid = str(d.get("group_id") or "")
                if del_gid:
                    _team_states.pop(del_gid, None)
                    try:
                        br_engine._team_states.pop(del_gid, None)
                    except Exception:
                        pass
                for a in d.get("accounts", []):
                    u = str(a.get("uid", ""))
                    aid = str(a.get("account_id", ""))
                    for k in {u, aid, bot_state.auth_to_game_id.get(u), bot_state.game_to_auth_id.get(aid)}:
                        if not k:
                            continue
                        try:
                            br_engine.cancel_matches_for_uid(k)
                        except Exception:
                            pass
                        if k in bot_state.account_workers:
                            try:
                                bot_state.account_workers[k].cancel()
                            except Exception:
                                pass
                            bot_state.account_workers.pop(k, None)
                        bot_state.accounts.pop(k, None)
                os.remove(path)
                _invalidate_teams_memo()
            except Exception:
                pass
    undo_token = ""
    if snap_teams:
        undo_token = secrets.token_urlsafe(12)
        _DELETED_SNAPSHOTS[undo_token] = {"teams": snap_teams, "expires_at": now_t + 20.0}
        while len(_DELETED_SNAPSHOTS) > 5:
            _DELETED_SNAPSHOTS.pop(next(iter(_DELETED_SNAPSHOTS)), None)
    used_after = _count_active_instance_bots()
    rem_after = max(0, MAX_BOTS_PER_INSTANCE - used_after)
    return aiohttp.web.json_response({
        "ok": True,
        "deleted": len(paths),
        "undo_token": undo_token,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used_after,
        "remaining_bots": rem_after,
    })


async def api_team_undo_delete(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    token = str(body.get("undo_token") or "").strip()
    snap = _DELETED_SNAPSHOTS.get(token)
    if not snap or float(snap.get("expires_at", 0)) <= time.time():
        _DELETED_SNAPSHOTS.pop(token, None)
        return aiohttp.web.json_response({"ok": False, "error": "Undo window expired"}, status=404)
    snap_teams = snap.get("teams") or []
    needed = sum(len(t.get("accounts") or []) for t in snap_teams)
    used_now = _count_active_instance_bots()
    if used_now + needed > MAX_BOTS_PER_INSTANCE:
        return _bot_limit_error(needed, used_now)
    for t in snap_teams:
        cid = str(t.get("clan_id") or "0")
        reg = str(t.get("region") or "BD").upper()
        gid = save_team_file(cid, reg, t.get("accounts") or [], group_id=t.get("group_id"), owner_username=t.get("owner_username") or "admin")
        _restart_team_accounts({**t, "group_id": gid})
    _DELETED_SNAPSHOTS.pop(token, None)
    used_after = _count_active_instance_bots()
    return aiohttp.web.json_response({
        "ok": True,
        "restored": len(snap_teams),
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "used_bots": used_after,
        "remaining_bots": max(0, MAX_BOTS_PER_INSTANCE - used_after),
    })


async def api_backup_export(request):
    _, err = _require_admin(request)
    if err:
        return err
    users = load_users()
    adm = users.get("admin", {}) if isinstance(users, dict) else {}
    payload = {
        "app": BRAND_NAME,
        "version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "teams": load_all_team_files(),
        "clan_history": _load_clan_history(),
        "guilds_history": list(adm.get("guilds") or []),
    }
    return aiohttp.web.Response(
        text=json.dumps(payload, indent=2, default=str),
        content_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="aura-ffx-backup.json"'},
    )


async def api_backup_import(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    raw_teams = body.get("teams")
    if not isinstance(raw_teams, list):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid backup JSON format (teams array required)"}, status=400)
    seen_uids = set()
    to_restore = []
    for t in raw_teams[:16]:
        if not isinstance(t, dict):
            continue
        cid = str(t.get("clan_id") or "").strip()
        if not cid.isdigit() or not (4 <= len(cid) <= 20):
            continue
        reg = str(t.get("region") or "BD").upper()
        if reg not in REGION_LANG:
            reg = "BD"
        accs = []
        for a in (t.get("accounts") or []):
            if not isinstance(a, dict):
                continue
            uid_s = str(a.get("uid") or a.get("account_id") or "").strip()
            if not uid_s or not _VALID_ID_RE.match(uid_s) or uid_s in seen_uids:
                continue
            if len(seen_uids) >= MAX_BOTS_PER_INSTANCE:
                break
            seen_uids.add(uid_s)
            accs.append(a)
        if accs:
            to_restore.append({"clan_id": cid, "region": reg, "group_id": t.get("group_id"), "accounts": accs})

    # Cancel existing squad workers/state and clear old squad files safely
    if os.path.exists(TEAMS_DIR):
        for fname in os.listdir(TEAMS_DIR):
            if fname.startswith("group_") and fname.endswith(".json"):
                fpath = os.path.join(TEAMS_DIR, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        old_team = json.load(f)
                    old_gid = str(old_team.get("group_id") or "")
                    if old_gid:
                        _team_states.pop(old_gid, None)
                        try:
                            br_engine._team_states.pop(old_gid, None)
                        except Exception:
                            pass
                    for a in old_team.get("accounts", []):
                        u = str(a.get("uid", ""))
                        aid = str(a.get("account_id", ""))
                        for k in {u, aid, bot_state.auth_to_game_id.get(u), bot_state.game_to_auth_id.get(aid)}:
                            if not k:
                                continue
                            try:
                                br_engine.cancel_matches_for_uid(k)
                            except Exception:
                                pass
                            if k in bot_state.account_workers:
                                try:
                                    bot_state.account_workers[k].cancel()
                                except Exception:
                                    pass
                                bot_state.account_workers.pop(k, None)
                            bot_state.accounts.pop(k, None)
                except Exception:
                    pass
                try:
                    os.remove(fpath)
                except Exception:
                    pass
    _invalidate_teams_memo()

    if isinstance(body.get("clan_history"), dict):
        _save_clan_history(body["clan_history"])
    if isinstance(body.get("guilds_history"), list):
        users = load_users()
        users.setdefault("admin", _default_admin_record())["guilds"] = body["guilds_history"][-100:]
        save_users(users)

    restored_bots = 0
    for t in to_restore:
        gid = save_team_file(t["clan_id"], t["region"], t["accounts"], group_id=t.get("group_id"), owner_username="admin")
        restored_bots += len(t["accounts"])
        _restart_team_accounts({**t, "group_id": gid})
    bot_state.log(f"[BACKUP] Restored {len(to_restore)} squad(s) ({restored_bots} bots).", "info")
    return aiohttp.web.json_response({
        "ok": True,
        "restored_squads": len(to_restore),
        "restored_bots": restored_bots,
        "used_bots": restored_bots,
        "max_bots": MAX_BOTS_PER_INSTANCE,
        "remaining_bots": max(0, MAX_BOTS_PER_INSTANCE - restored_bots),
    })


def _effective_launch_group_id(base_gid: str, mode_key: str, idx: int, total_bots: int):
    if mode_key == "lone_wolf" and total_bots >= 2:
        pair_no = (idx // 2) + 1
        sub_sz = min(2, max(1, total_bots - (pair_no - 1) * 2))
        return f"{base_gid}__lw{pair_no}", sub_sz
    return base_gid, max(1, total_bots)


def _restart_team_accounts(t: dict) -> int:
    """Cancel existing workers/matches for a team dict and respawn fresh loops."""
    reg = str(t.get("region") or "BD").upper()
    clan = str(t.get("clan_id") or "")
    gid = str(t.get("group_id") or clan or "default")
    gm = str(t.get("game_mode") or br_engine.get_group_mode(gid) or "br_ranked")
    if gm == "br_solo":
        gm = "br_classic_squad"
    if gm not in _ALLOWED_GAME_MODES:
        gm = "br_ranked"
    accs = list(t.get("accounts", []) or [])
    try:
        br_engine.clear_group_states_for_base(gid)
        br_engine.set_group_mode(gid, gm)
        br_engine.set_group_expected_bots(gid, len(accs))
    except Exception:
        pass
    affected = 0
    configured_sub = set()
    for idx, a in enumerate(accs):
        u = str(a.get("uid") or "")
        aid = str(a.get("account_id") or "")
        pwd = str(a.get("password") or "")
        launch_gid, sub_sz = _effective_launch_group_id(gid, gm, idx, len(accs))
        if launch_gid not in configured_sub:
            configured_sub.add(launch_gid)
            try:
                br_engine.reset_team_search_state(launch_gid)
                br_engine.set_group_mode(launch_gid, gm)
                br_engine.set_group_expected_bots(launch_gid, sub_sz)
            except Exception:
                pass
        resolved = bot_state._resolve_uid(u or aid)
        for k in {u, aid, resolved, bot_state.game_to_auth_id.get(resolved)}:
            if not k:
                continue
            try:
                br_engine.cancel_matches_for_uid(k)
            except Exception:
                pass
            if k in bot_state.account_workers:
                try:
                    bot_state.account_workers[k].cancel()
                except Exception:
                    pass
                bot_state.account_workers.pop(k, None)
        if u and pwd:
            task = asyncio.create_task(br_engine.account_loop_guest(
                u, pwd, region_override=reg, clan_override=clan, group_id=launch_gid
            ))
            bot_state.account_workers[u] = task
            bot_state.update_status(resolved, "CONNECTING", 0)
            affected += 1
    if gm == "lone_wolf" and len(accs) >= 2:
        bot_state.log(f"[SQUAD] Restarted #{gid} as Lone Wolf Duo ({len(configured_sub)} pair(s), {affected} bots)", "info")
    else:
        bot_state.log(f"[SQUAD] Restarted squad #{gid} ({affected} bots)", "info")
    return affected


async def api_team_action(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    try:
        group_id = str(body.get("group_id") or "").strip()
        clan_id = str(body.get("clan_id") or "").strip()
        action = str(body.get("action") or "").strip().lower()
        if action not in ("pause", "resume", "toggle_pause", "restart"):
            return aiohttp.web.json_response({"ok": False, "error": "Invalid action"})
        target_teams = []
        for t in load_all_team_files():
            tgid = str(t.get("group_id") or t.get("clan_id") or "")
            tcid = str(t.get("clan_id") or "")
            if group_id and tgid == group_id:
                target_teams.append(t)
            elif not group_id and clan_id and tcid == clan_id:
                target_teams.append(t)
        if not target_teams:
            return aiohttp.web.json_response({"ok": False, "error": "Squad not found"})

        affected = 0
        for t in target_teams:
            accs = t.get("accounts", [])
            if action in ("pause", "resume", "toggle_pause"):
                if action == "toggle_pause":
                    all_paused = all(
                        bot_state.is_paused(str(a.get("uid") or a.get("account_id") or ""))
                        for a in accs
                    ) if accs else False
                    new_state = not all_paused
                else:
                    new_state = (action == "pause")
                for a in accs:
                    u = str(a.get("uid") or a.get("account_id") or "")
                    if u:
                        bot_state.toggle_pause(u, new_state)
                        affected += 1
                if not new_state:
                    try:
                        tgid = str(t.get("group_id") or t.get("clan_id") or "default")
                        br_engine.reset_team_search_state(tgid)
                    except Exception:
                        pass
            elif action == "restart":
                affected += _restart_team_accounts(t)
        return aiohttp.web.json_response({"ok": True, "affected": affected})
    except Exception:
        return aiohttp.web.json_response({"ok": False, "error": "Team action failed"}, status=400)


# ==================== ADDITIONAL USER & ADMIN APIS ====================
async def api_change_password(request):
    _, err = _require_admin(request)
    if err:
        return err
    return aiohttp.web.json_response(
        {"ok": False, "error": "Password is managed via ADMIN_PASSWORD environment variable in Render."},
        status=403,
    )


async def api_squad_info(request):
    _, err = _require_admin(request)
    if err:
        return err
    clan_id = str(request.rel_url.query.get("clan_id", "")).strip()
    group_id = str(request.rel_url.query.get("group_id", "")).strip()
    if not clan_id and not group_id:
        return aiohttp.web.json_response({"ok": False, "error": "clan_id or group_id is required"})
    bots = []
    token_cache = _load_token_cache()
    for t in load_all_team_files():
        tgid = str(t.get("group_id") or t.get("clan_id") or "")
        tcid = str(t.get("clan_id") or "")
        if group_id:
            if tgid != group_id:
                continue
        elif clan_id and tcid != clan_id:
            continue
        for a in t.get("accounts", []):
            auth_uid = str(a.get("uid", "")).strip()
            account_id = str(a.get("account_id", "")).strip()
            acc_info = bot_state.get_account(auth_uid) or bot_state.get_account(account_id)
            token = acc_info.get("token") or (token_cache.get(auth_uid) or {}).get("token") or a.get("jwt_token") or a.get("token") or ""
            nickname = acc_info.get("nickname") or a.get("nickname") or f"JXE_{auth_uid[-4:]}"
            bots.append({
                "nickname": nickname,
                "account_id": account_id or auth_uid,
                "auth_uid": auth_uid,
                "password": str(a.get("password", "")),
                "token": token,
                "level": int(acc_info.get("level") or a.get("level") or 2),
                "region": str(acc_info.get("region") or t.get("region") or "BD"),
            })
    return aiohttp.web.json_response({"ok": True, "clan_id": clan_id, "group_id": group_id, "bots": bots})


async def api_history(request):
    s, err = _require_admin(request)
    if err:
        return err
    users = load_users()
    u = users.get(s["username"], {})
    guilds = list(u.get("guilds", []))
    guilds.sort(key=lambda g: g.get("at", 0), reverse=True)
    all_teams = load_all_team_files()
    for g in guilds:
        gid = str(g.get("clan_id") or g.get("guild_id", ""))
        g["current_bots"] = sum(len(t["accounts"]) for t in all_teams if str(t["clan_id"]) == gid)
    return aiohttp.web.json_response({"ok": True, "history": guilds})


async def api_notices(request):
    _, err = _require_admin(request)
    if err:
        return err
    return aiohttp.web.json_response({
        "ok": True,
        "notices": [n for n in load_notices() if n.get("active", True)],
    })


_clan_info_cache: Dict[str, dict] = {}
_CLAN_CACHE_TTL = 8.0
_clan_match_refresh_ts: Dict[str, float] = {}
_CLAN_MATCH_REFRESH_COOLDOWN = 12.0
_clan_history_memo: Optional[dict] = None
_clan_history_memo_time: float = 0.0
_CLAN_HISTORY_MEMO_TTL = 5.0


async def _fast_refresh_clan_for_uid(uid: str):
    try:
        acc = bot_state.get_account(uid)
        cid = str(acc.get("clan_id") or "")
        reg = str(acc.get("region") or "BD").upper()
        if cid and cid.isdigit():
            now = time.time()
            if now - _clan_match_refresh_ts.get(cid, 0.0) < _CLAN_MATCH_REFRESH_COOLDOWN:
                return
            _clan_match_refresh_ts[cid] = now
            await fetch_clan_info_live(cid, region=reg, force=True)
    except Exception:
        pass


bot_state.on_match_complete_cb = _fast_refresh_clan_for_uid


def _load_clan_history() -> dict:
    global _clan_history_memo, _clan_history_memo_time
    now = time.time()
    if _clan_history_memo is not None and (now - _clan_history_memo_time) < _CLAN_HISTORY_MEMO_TTL:
        return _clan_history_memo
    if os.path.exists(CLAN_HISTORY_FILE):
        try:
            with open(CLAN_HISTORY_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    _clan_history_memo = d
                    _clan_history_memo_time = now
                    return d
        except Exception:
            pass
    return {}


def _save_clan_history(data: dict) -> None:
    global _clan_history_memo, _clan_history_memo_time
    _clan_history_memo = data
    _clan_history_memo_time = time.time()
    try:
        tmp = CLAN_HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, CLAN_HISTORY_FILE)
    except Exception:
        pass


def _jwt_is_fresh(tok: str, server_time: Any = None, cached_at: Any = None) -> Tuple[bool, str]:
    try:
        parts = str(tok).split(".")
        if len(parts) < 2:
            return False, ""
        p = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
        claims = json.loads(base64.urlsafe_b64decode(p))
        exp = float(claims.get("exp") or 0)
        jreg = str(claims.get("lock_region") or claims.get("noti_region") or "").upper()
        # Note: Windows host clock may differ from Garena server clock by days/weeks.
        # Compute elapsed time relative to server_time/cached_at when available rather than comparing raw exp against local time.time().
        try:
            st = float(server_time or 0)
            ca = float(cached_at or 0)
            if exp and st > 0 and ca > 0:
                est_server_now = st + max(0.0, time.time() - ca)
                if exp < est_server_now + 15:
                    return False, jreg
        except Exception:
            pass
        return True, jreg
    except Exception:
        return True, ""


def _pick_clan_auth_candidates(region: str = "BD") -> List[Tuple[str, str, int]]:
    reg = str(region or "BD").upper()
    default_url = _default_client_url(reg)
    raw_items = []
    for prio, src in enumerate((
        list(bot_state.account_credentials.values()),
        list(bot_state.accounts.values()),
        list(_load_token_cache().values()),
    )):
        for item in src:
            if isinstance(item, dict):
                tok = item.get("token") or item.get("jwt_token")
                if tok:
                    raw_items.append((
                        prio,
                        str(tok),
                        str(item.get("region") or "").upper(),
                        str(item.get("server_url") or ""),
                        item.get("server_time"),
                        item.get("cached_at") or item.get("updated_at"),
                    ))
    for t in load_all_team_files():
        treg = str(t.get("region") or "").upper()
        tcat = t.get("created_at")
        for a in t.get("accounts", []):
            tok = a.get("jwt_token") or a.get("token")
            if tok:
                raw_items.append((
                    3,
                    str(tok),
                    treg,
                    str(a.get("server_url") or ""),
                    a.get("server_time"),
                    tcat,
                ))

    same_region = []
    fallback = []
    seen = set()
    for prio, tok, ireg, isrv, st, ca in raw_items:
        ok, jreg = _jwt_is_fresh(tok, server_time=st, cached_at=ca)
        eff_reg = jreg or ireg or reg
        eff_url = _normalize_server_url(isrv or _default_client_url(eff_reg), eff_reg)
        key = (tok, eff_url)
        if key in seen:
            continue
        seen.add(key)
        entry = (tok, _normalize_server_url(isrv or default_url, reg) if eff_reg == reg else eff_url, int(st) if st and str(st).isdigit() else 0)
        if ok and eff_reg == reg:
            same_region.append(entry)
        elif eff_reg == reg:
            fallback.append(entry)
        elif ok:
            fallback.append(entry)
        else:
            fallback.append(entry)
    return same_region + fallback


def _pick_clan_auth(region: str = "BD") -> Tuple[str, str]:
    cands = _pick_clan_auth_candidates(region)
    if cands:
        return cands[0][0], cands[0][1]
    return "", _default_client_url(region)


def _extract_guild_main_info(raw_bytes: bytes, cid: str, default_region: str) -> Optional[Tuple[Dict[str, Any], Dict[str, int]]]:
    if not raw_bytes or len(raw_bytes) < 10:
        return None
    for off in (0, 64, 48, 32, 16):
        if len(raw_bytes) <= off + 6:
            continue
        chunk = raw_bytes[off:]
        try:
            resp_pb = infoClan_pb2.GuildInfoResponse()
            resp_pb.ParseFromString(chunk)
            gi = resp_pb.guildInfo
            if gi and (gi.clanName or gi.clanId):
                info = {
                    "clan_id": str(gi.clanId or cid),
                    "clan_name": str(gi.clanName or f"Guild {cid}"),
                    "captain_uid": int(gi.captainUid or 0),
                    "level": int(gi.clanLevel or 1),
                    "capacity": int(gi.capacity or 55),
                    "member_count": int(gi.memberNum or 0),
                    "slogan": str(gi.slogan or gi.description or ""),
                    "region": str(gi.region or default_region or "BD"),
                    "honor_points": int(gi.honorPoints or 0),
                    "total_glory": int(gi.totalActivity or 0),
                    "weekly_glory": int(gi.weeklyActivity or 0),
                    "next_reward_at": int(resp_pb.nextRewardAt or 0),
                }
                m_map: Dict[str, int] = {}
                for m in getattr(resp_pb, "members", []) or []:
                    muid = str(getattr(m.basicInfo, "uid", 0) or 0)
                    if muid and muid != "0":
                        m_map[muid] = int(getattr(m, "weeklyActivity", 0) or getattr(m, "contribution", 0) or getattr(m, "totalActivity", 0) or 0)
                return info, m_map
        except Exception:
            pass
    return None


async def fetch_clan_info_live(clan_id: str, region: str = "BD", force: bool = False) -> dict:
    cid = str(clan_id or "").strip()
    if not cid or not cid.isdigit():
        return {"ok": False, "clan_id": cid, "clan_name": f"Guild {cid}"}

    now = time.time()
    cached = _clan_info_cache.get(cid)
    if not force and cached and (now - cached.get("ts", 0)) < _CLAN_CACHE_TTL:
        return cached["data"]

    hist = _load_clan_history()
    ch = hist.setdefault(cid, {
        "initial_total_glory": None,
        "initial_weekly_glory": None,
        "started_at": now,
        "history": [],
        "last_info": {},
    })

    info_res: Dict[str, Any] = {}
    member_glory_map: Dict[str, int] = {}
    sync_ok = False
    cands = _pick_clan_auth_candidates(region)
    if cands:
        try:
            req_msg = infoClan_pb2.GuildReq()
            req_msg.guildId = int(cid)
            req_msg.garena = 1
            payload = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(req_msg.SerializeToString(), AES.block_size))
            hc = _get_app_http_client()
            if True:
                for tok, base_url, srv_t in cands[:4]:
                    _cl_host = base_url.replace("https://", "").replace("http://", "").split("/")[0]
                    hdrs = None
                    r = None
                    for rver in ("OB56",):
                        hdrs = {
                            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                            "Accept": "*/*",
                            "Accept-Encoding": "deflate, gzip",
                            "Authorization": f"Bearer {tok}",
                            "Content-Type": "application/x-www-form-urlencoded",
                            "X-GA": "v1 1",
                            "X-GA-SV": str(srv_t if srv_t > 0 else int(now)),
                            "ReleaseVersion": rver,
                            "X-Unity-Version": "2018.4.12f1",
                            "Host": _cl_host,
                        }
                        try:
                            r = await hc.post(f"{base_url}/GetClanMainPageInfo", headers=hdrs, content=payload)
                            if r.status_code not in (401, 500):
                                break
                        except Exception:
                            r = None
                            break
                    try:
                        if r is not None and r.status_code == 200 and r.content and len(r.content) >= 10:
                            parsed = _extract_guild_main_info(r.content, cid, region)
                            if parsed:
                                info_res, m_map = parsed
                                member_glory_map.update(m_map)
                                sync_ok = True
                        try:
                            rm = await hc.post(f"{base_url}/GetClanMembers", headers=hdrs, content=payload)
                            if rm.status_code == 200 and rm.content and len(rm.content) >= 6:
                                extracted = _extract_member_glory(rm.content)
                                if extracted:
                                    member_glory_map.update(extracted)
                                    sync_ok = True
                        except Exception:
                            pass
                        if sync_ok:
                            break
                    except Exception:
                        continue
        except Exception:
            pass

    if sync_ok:
        ch["last_sync_ok"] = True
        ch["last_sync_at"] = int(now)

    if not info_res:
        info_res = dict(ch.get("last_info") or {})
        info_res.setdefault("clan_id", cid)
        info_res.setdefault("clan_name", f"Guild {cid}")
        info_res.setdefault("captain_uid", 0)
        info_res.setdefault("level", 1)
        info_res.setdefault("capacity", 55)
        info_res.setdefault("member_count", 0)
        info_res.setdefault("slogan", "")
        info_res.setdefault("region", str(region or "BD").upper())
        info_res.setdefault("honor_points", 0)
        info_res.setdefault("total_glory", 0)
        info_res.setdefault("weekly_glory", 0)
        info_res.setdefault("next_reward_at", 0)

    cur_t = int(info_res.get("total_glory", 0) or 0)
    cur_w = int(info_res.get("weekly_glory", 0) or 0)

    if sync_ok and (cur_t > 0 or cur_w > 0):
        if (not ch.get("initial_total_glory")) and cur_t > 0:
            ch["initial_total_glory"] = cur_t
        prev_init_w = int(ch.get("initial_weekly_glory") or 0)
        if not ch.get("weekly_baseline_locked"):
            resolved_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
            ch["initial_weekly_glory"] = resolved_w
            ch["weekly_baseline_locked"] = True
        elif cur_w > 0 and prev_init_w > 0 and cur_w < prev_init_w:
            # Weekly glory rolled over (new week reset)
            ch["initial_weekly_glory"] = cur_w

    init_t = int(ch.get("initial_total_glory") or 0)
    init_w = _resolve_weekly_baseline(ch, cur_t, cur_w)
    locked_w = bool(ch.get("weekly_baseline_locked"))
    total_gained = max(0, cur_t - init_t) if init_t > 0 else 0
    weekly_gained = max(0, cur_w - init_w) if (locked_w or init_w > 0 or (init_t > 0 and cur_t >= init_t)) else 0

    pts = list(ch.get("history") or [])
    last_pt = pts[-1] if pts else None
    should_append = (sync_ok or cur_t > 0 or cur_w > 0) and (
        last_pt is None
        or (now - float(last_pt.get("t", 0))) >= 45
        or last_pt.get("weekly_glory") != cur_w
        or last_pt.get("total_glory") != cur_t
    )
    if should_append:
        pts.append({
            "t": int(now),
            "time": datetime.now().strftime("%H:%M"),
            "total_glory": cur_t,
            "weekly_glory": cur_w,
            "weekly_gained": weekly_gained,
            "total_gained": total_gained,
        })
        if len(pts) > 40:
            pts = pts[-40:]
    ch["history"] = pts
    prev_li = ch.get("last_info") or {}
    if sync_ok or not prev_li or (cur_t > 0 or cur_w > 0):
        ch["last_info"] = info_res
    if member_glory_map:
        ch["member_glory"] = member_glory_map
        init_mg = ch.setdefault("initial_member_glory", {})
        for muid, mval in member_glory_map.items():
            if muid not in init_mg or (mval > 0 and init_mg.get(muid, 0) == 0):
                init_mg[muid] = int(mval)
    hist[cid] = ch
    _save_clan_history(hist)

    out = {
        "ok": True,
        **info_res,
        "initial_total_glory": init_t,
        "initial_weekly_glory": init_w,
        "weekly_baseline_locked": locked_w,
        "total_gained": total_gained,
        "weekly_gained": weekly_gained,
        "history": pts,
        "member_glory": ch.get("member_glory", {}),
        "sync_ok": bool(sync_ok or ch.get("last_sync_ok", False)),
        "updated_at": int(ch.get("last_sync_at") or 0),
    }
    _clan_info_cache[cid] = {
        "ts": now if sync_ok else (now - _CLAN_CACHE_TTL + 2.0),
        "data": out,
    }
    return out


async def api_clan_info(request):
    _, err = _require_admin(request)
    if err:
        return err
    clan_id = str(request.rel_url.query.get("clan_id", "")).strip()
    if not clan_id or not clan_id.isdigit() or not (4 <= len(clan_id) <= 20):
        return aiohttp.web.json_response({"ok": False, "error": "Valid numeric clan_id required"}, status=400)
    region = str(request.rel_url.query.get("region", "BD")).strip().upper() or "BD"
    if region not in REGION_LANG:
        region = "BD"
    force = request.rel_url.query.get("refresh") in ("1", "true", "yes")
    data = await fetch_clan_info_live(clan_id, region=region, force=force)
    return aiohttp.web.json_response(data)


async def api_clan_reset_baseline(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    cid = str(body.get("clan_id") or "").strip()
    region = str(body.get("region") or "BD").strip().upper() or "BD"
    if region not in REGION_LANG:
        region = "BD"
    if not cid or not cid.isdigit() or not (4 <= len(cid) <= 20):
        return aiohttp.web.json_response({"ok": False, "error": "Invalid clan_id"}, status=400)
    live = await fetch_clan_info_live(cid, region=region, force=True)
    hist = _load_clan_history()
    ch = hist.get(cid, {})
    cur_t = int(live.get("total_glory") or (ch.get("last_info") or {}).get("total_glory") or 0)
    cur_w = int(live.get("weekly_glory") or (ch.get("last_info") or {}).get("weekly_glory") or 0)
    ch["initial_total_glory"] = cur_t
    ch["initial_weekly_glory"] = cur_w
    ch["weekly_baseline_locked"] = True
    ch["started_at"] = time.time()
    ch["initial_member_glory"] = {k: int(v) for k, v in (ch.get("member_glory") or {}).items()}
    hist[cid] = ch
    _save_clan_history(hist)
    _clan_info_cache.pop(cid, None)
    data = await fetch_clan_info_live(cid, region=region, force=False)
    return aiohttp.web.json_response(data)


# ==================== SECURITY MIDDLEWARE ====================
@aiohttp.web.middleware
async def security_middleware(request, handler):
    # CSRF same-origin enforcement on state-changing requests
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("Origin", "").strip()
        if origin:
            from urllib.parse import urlparse as _urlp
            orig_host = (_urlp(origin).netloc or "").lower()
            req_host = (request.headers.get("X-Forwarded-Host") or request.host or "").split(",")[0].strip().lower()
            if orig_host and req_host and orig_host != req_host:
                return aiohttp.web.json_response({"ok": False, "error": "Cross-origin request blocked"}, status=403)

    try:
        resp = await handler(request)
    except aiohttp.web.HTTPException as ex:
        resp = ex
    except Exception:
        print_error(f"Unhandled error on {request.method} {request.path}")
        resp = aiohttp.web.json_response({"ok": False, "error": "Internal server error"}, status=500)

    # Strict security headers (blocks framing, MIME sniffing, referrer leaks, third-party exfil)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), interest-cohort=()"
    resp.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "font-src 'self' https://cdnjs.cloudflare.com data:; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    if _is_https(request):
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.path.startswith("/api/") or resp.content_type == "text/html":
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp.headers["Pragma"] = "no-cache"
    return resp


# ==================== WEB APPLICATION INITIALIZATION ====================
def create_web_app() -> aiohttp.web.Application:
    app = aiohttp.web.Application(
        middlewares=[security_middleware],
        client_max_size=524288,
    )

    # Route mappings (Login + Dashboard only; Live Indexer & Admin Panel removed)
    app.router.add_get("/", serve_login)
    app.router.add_get("/login", serve_login)
    app.router.add_get("/dashboard", serve_dashboard)

    # Static assets
    if os.path.exists(ASSETS_DIR):
        app.router.add_static("/assets/", ASSETS_DIR, name="assets", show_index=False, follow_symlinks=False)

    # REST APIs
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/stats", api_stats)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/progress", api_progress)
    app.router.add_post("/api/logs/clear", api_logs_clear)

    # Account and Squad APIs
    app.router.add_post("/api/create_team", api_create_team)
    app.router.add_post("/api/account/add", api_account_add)
    app.router.add_post("/api/account/delete", api_account_delete)
    app.router.add_post("/api/account/refresh", api_account_refresh)
    app.router.add_post("/api/account/pause", api_account_pause)
    app.router.add_post("/api/account/pause_all", api_account_pause_all)
    app.router.add_post("/api/account/restart", api_account_restart)
    app.router.add_get("/api/teams", api_teams)
    app.router.add_post("/api/team/action", api_team_action)
    app.router.add_post("/api/team/delete", api_team_delete)
    app.router.add_post("/api/team/undo_delete", api_team_undo_delete)
    app.router.add_get("/api/clan/info", api_clan_info)
    app.router.add_post("/api/clan/reset_baseline", api_clan_reset_baseline)
    app.router.add_get("/api/backup/export", api_backup_export)
    app.router.add_post("/api/backup/import", api_backup_import)

    # Auth & Dashboard APIs
    app.router.add_get("/api/auth/setup_status", api_setup_status)
    app.router.add_post("/api/auth/setup", api_setup)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_post("/api/auth/logout", api_logout)
    app.router.add_get("/api/auth/me", api_me)
    app.router.add_get("/api/settings", api_settings_get)
    app.router.add_post("/api/settings/upload", api_settings_upload)
    app.router.add_get("/api/settings/template", api_settings_template)
    app.router.add_post("/api/settings/reset", api_settings_reset)
    app.router.add_get("/api/levelup/state", api_levelup_state)
    app.router.add_post("/api/levelup/mode", api_levelup_mode)
    app.router.add_post("/api/user/start_guild", api_start_guild)
    app.router.add_post("/api/user/start_guild_custom", api_start_guild_custom)
    app.router.add_get("/api/user/squad_info", api_squad_info)
    app.router.add_get("/api/notices", api_notices)
    app.router.add_get("/api/user/history", api_history)
    app.router.add_post("/api/user/redeem", api_redeem)
    app.router.add_post("/api/user/change_password", api_change_password)

    return app


_ALLOWED_GAME_MODES = ("br_classic_squad", "br_ranked", "lone_wolf")
_LEVELUP_MODE_META = [
    {"key": "br_classic_squad", "label": "BR Classic Squad", "short": "Classic Squad", "desc": "4-bot unranked Battle Royale squad mode (match_mode=0)"},
    {"key": "br_ranked", "label": "BR Ranked Squad", "short": "BR Ranked", "desc": "4-bot ranked Battle Royale squad mode for guild glory"},
    {"key": "lone_wolf", "label": "Lone Wolf Duo", "short": "Lone Wolf Duo", "desc": "2-bot paired Lone Wolf duo mode (mode=11, match_mode=43)"},
]


def _persist_team_levelup_meta(group_id: str, game_mode: Optional[str] = None, target_level: Optional[int] = None) -> Optional[dict]:
    if not os.path.exists(TEAMS_DIR):
        return None
    for fname in os.listdir(TEAMS_DIR):
        if not (fname.startswith("group_") and fname.endswith(".json")):
            continue
        fpath = os.path.join(TEAMS_DIR, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
            gid = str(data.get("group_id") or data.get("clan_id") or "")
            if gid != str(group_id):
                continue
            if game_mode is not None and game_mode in _ALLOWED_GAME_MODES:
                data["game_mode"] = game_mode
            if target_level is not None:
                data["target_level"] = max(2, min(100, int(target_level)))
            tmp = fpath + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, fpath)
            _invalidate_teams_memo()
            return data
        except Exception:
            continue
    return None


async def api_levelup_state(request):
    _, err = _require_admin(request)
    if err:
        return err
    teams = load_all_team_files()
    hist = _load_clan_history()
    squads = []
    total_bots = 0
    online_bots = 0
    leveling_bots = 0
    solo_bots = 0
    lw_bots = 0
    classic_bots = 0
    ranked_bots = 0
    ready_count = 0
    total_gained_exp = 0
    level_sum = 0
    for t in teams:
        gid = str(t.get("group_id") or t.get("clan_id") or "default")
        cid = str(t.get("clan_id") or "")
        reg = str(t.get("region") or "BD").upper()
        gm = str(t.get("game_mode") or br_engine.get_group_mode(gid) or "br_ranked")
        if gm == "br_solo":
            gm = "br_classic_squad"
        if gm not in _ALLOWED_GAME_MODES:
            gm = "br_ranked"
        try:
            target_lv = max(2, min(100, int(t.get("target_level") or 8)))
        except Exception:
            target_lv = 8
        c_name = (
            ((_clan_info_cache.get(cid) or {}).get("data") or {}).get("clan_name")
            or ((hist.get(cid, {}) or {}).get("last_info") or {}).get("clan_name")
            or f"Guild {cid}"
        )
        bots = []
        for a in t.get("accounts", []):
            auid = str(a.get("uid") or "")
            aid = str(a.get("account_id") or auid)
            live = bot_state.get_account(auid) or bot_state.get_account(aid)
            st = str(live.get("status") or "CONNECTING").upper()
            paused = bool(live.get("is_paused") or st == "PAUSED")
            lv = int(live.get("level") or a.get("level") or 2)
            exp = int(live.get("exp") or a.get("exp") or 0)
            init_exp = int(live.get("initial_exp") or exp)
            gx = int(live.get("gained_exp") or max(0, exp - init_exp))
            mp = int(live.get("matches_played", live.get("matches", 0)) or 0)
            am = int(live.get("active_matches", 0) or 0)
            is_online = (not paused) and any(k in st for k in ("ONLINE", "IN_MATCH", "SEARCHING", "IN_TEAM", "JOINING", "CONNECTING"))
            is_ready = lv >= target_lv
            total_bots += 1
            level_sum += lv
            total_gained_exp += gx
            if is_online:
                online_bots += 1
            if is_ready:
                ready_count += 1
            if gm == "br_solo":
                solo_bots += 1
                leveling_bots += 1
            elif gm == "lone_wolf":
                lw_bots += 1
                leveling_bots += 1
            elif gm == "br_classic_squad":
                classic_bots += 1
                leveling_bots += 1
            else:
                ranked_bots += 1
            bots.append({
                "uid": str(live.get("uid") or aid),
                "auth_uid": auid,
                "nickname": str(live.get("nickname") or a.get("nickname") or f"AURA_{auid[-4:]}"),
                "region": str(live.get("region") or reg),
                "status": st,
                "is_paused": paused,
                "level": lv,
                "exp": exp,
                "initial_exp": init_exp,
                "gained_exp": gx,
                "matches_played": mp,
                "active_matches": am,
                "target_level": target_lv,
                "ready": is_ready,
            })
        squads.append({
            "group_id": gid,
            "clan_id": cid,
            "clan_name": c_name,
            "region": reg,
            "game_mode": gm,
            "target_level": target_lv,
            "bots": bots,
            "ready_count": sum(1 for b in bots if b["ready"]),
            "total_gained_exp": sum(b["gained_exp"] for b in bots),
        })
    return aiohttp.web.json_response({
        "ok": True,
        "modes": _LEVELUP_MODE_META,
        "squads": squads,
        "summary": {
            "total_bots": total_bots,
            "online_bots": online_bots,
            "leveling_bots": leveling_bots,
            "solo_bots": solo_bots,
            "lw_bots": lw_bots,
            "classic_bots": classic_bots,
            "ranked_bots": ranked_bots,
            "ready_count": ready_count,
            "total_gained_exp": total_gained_exp,
            "avg_level": round(level_sum / total_bots, 1) if total_bots > 0 else 0,
        },
    })


async def api_levelup_mode(request):
    _, err = _require_admin(request)
    if err:
        return err
    body, jerr = await _read_json(request)
    if jerr:
        return jerr
    scope = str(body.get("scope") or "group").strip().lower()
    mode = str(body.get("mode") or "").strip().lower()
    group_id = str(body.get("group_id") or "").strip()
    raw_target = body.get("target_level")
    target_level = None
    if raw_target is not None and str(raw_target).strip() != "":
        try:
            target_level = max(2, min(100, int(raw_target)))
        except Exception:
            return aiohttp.web.json_response({"ok": False, "error": "Target level must be between 2 and 100"}, status=400)
    if mode not in _ALLOWED_GAME_MODES:
        if target_level is None:
            return aiohttp.web.json_response({"ok": False, "error": "Invalid game mode"}, status=400)
        mode = ""
    teams = load_all_team_files()
    updated = 0
    restarted = 0
    for t in teams:
        gid = str(t.get("group_id") or t.get("clan_id") or "default")
        if scope != "all" and gid != group_id:
            continue
        prev_mode = str(t.get("game_mode") or br_engine.get_group_mode(gid) or "br_ranked")
        if prev_mode == "br_solo":
            prev_mode = "br_classic_squad"
        saved = _persist_team_levelup_meta(gid, game_mode=(mode or None), target_level=target_level)
        team_obj = saved or t
        if mode and (prev_mode != mode or scope != "all"):
            team_obj = dict(team_obj)
            team_obj["game_mode"] = mode
            restarted += _restart_team_accounts(team_obj)
        updated += 1
    if updated == 0:
        return aiohttp.web.json_response({"ok": False, "error": "Squad not found"}, status=404)
    if mode and restarted > 0:
        lbl = next((m["label"] for m in _LEVELUP_MODE_META if m["key"] == mode), mode)
        bot_state.log(f"[LEVEL-UP] Switched {updated} squad(s) ({restarted} bot(s)) -> {lbl}", "info")
    return aiohttp.web.json_response({
        "ok": True,
        "scope": scope,
        "mode": mode or None,
        "target_level": target_level,
        "updated_squads": updated,
        "restarted_bots": restarted,
    })


def _restart_self_ping_task():
    global _SELF_PING_TASK
    if _SELF_PING_TASK and not _SELF_PING_TASK.done():
        try:
            _SELF_PING_TASK.cancel()
        except Exception:
            pass
    _SELF_PING_TASK = None
    if KEEP_ALIVE_URL:
        try:
            loop = asyncio.get_running_loop()
            _SELF_PING_TASK = loop.create_task(_self_ping_loop())
        except RuntimeError:
            pass


async def _self_ping_loop():
    global _LAST_PING_AT, _LAST_PING_OK, _LAST_PING_STATUS
    if not KEEP_ALIVE_URL:
        return
    target = f"{KEEP_ALIVE_URL}/api/ping"
    interval_sec = KEEP_ALIVE_INTERVAL_MIN * 60
    print_info(f"Self-ping enabled -> {target} every {KEEP_ALIVE_INTERVAL_MIN}m")
    while True:
        await asyncio.sleep(interval_sec)
        try:
            cli = _get_app_http_client()
            resp = await cli.get(target, timeout=10.0)
            _LAST_PING_AT = int(time.time())
            _LAST_PING_OK = (200 <= resp.status_code < 400)
            _LAST_PING_STATUS = int(resp.status_code)
        except Exception:
            _LAST_PING_AT = int(time.time())
            _LAST_PING_OK = False
            _LAST_PING_STATUS = 0


_AUTO_RESTART_INTERVAL_SEC = 100 * 60  # 1 hour 40 minutes (server-side only)


async def _auto_restart_all_bots_loop():
    while True:
        await asyncio.sleep(_AUTO_RESTART_INTERVAL_SEC)
        try:
            teams_list = load_all_team_files()
            total_restarted = 0
            for t in teams_list:
                try:
                    reg = str(t.get("region") or "BD").upper()
                    clan = str(t.get("clan_id") or "")
                    gid = str(t.get("group_id") or clan or "default")
                    accs = t.get("accounts") or []
                    if not accs:
                        continue
                    active_accs = [
                        a for a in accs
                        if not bot_state.is_paused(str(a.get("uid") or a.get("account_id") or ""))
                    ]
                    if not active_accs:
                        continue
                    gm = str(t.get("game_mode") or br_engine.get_group_mode(gid) or "br_ranked")
                    if gm == "br_solo":
                        gm = "br_classic_squad"
                    if gm not in _ALLOWED_GAME_MODES:
                        gm = "br_ranked"
                    try:
                        br_engine.clear_group_states_for_base(gid)
                        br_engine.set_group_mode(gid, gm)
                        br_engine.set_group_expected_bots(gid, len(active_accs))
                    except Exception:
                        pass
                    configured_sub = set()
                    for idx, a in enumerate(active_accs):
                        u = str(a.get("uid") or "")
                        aid = str(a.get("account_id") or "")
                        pwd = str(a.get("password") or "")
                        launch_gid, sub_sz = _effective_launch_group_id(gid, gm, idx, len(active_accs))
                        if launch_gid not in configured_sub:
                            configured_sub.add(launch_gid)
                            try:
                                br_engine.reset_team_search_state(launch_gid)
                                br_engine.set_group_mode(launch_gid, gm)
                                br_engine.set_group_expected_bots(launch_gid, sub_sz)
                            except Exception:
                                pass
                        resolved = bot_state._resolve_uid(u or aid)
                        for k in {u, aid, resolved, bot_state.game_to_auth_id.get(resolved)}:
                            if not k:
                                continue
                            try:
                                br_engine.cancel_matches_for_uid(k)
                            except Exception:
                                pass
                            if k in bot_state.account_workers:
                                try:
                                    bot_state.account_workers[k].cancel()
                                except Exception:
                                    pass
                                bot_state.account_workers.pop(k, None)
                        if u and pwd:
                            task = asyncio.create_task(br_engine.account_loop_guest(
                                u, pwd, region_override=reg, clan_override=clan, group_id=launch_gid
                            ))
                            bot_state.account_workers[u] = task
                            bot_state.update_status(resolved, "CONNECTING", 0)
                            total_restarted += 1
                    await asyncio.sleep(0.5)
                except Exception:
                    continue
            if total_restarted > 0:
                print_info(f"[AUTO-RESTART] Silently restarted {total_restarted} bot(s).")
        except asyncio.CancelledError:
            break
        except Exception:
            continue


async def main():
    print_colored("========================================================", Colors.MAGENTA)
    print_colored("                  A U R A   F F X                       ", Colors.MAGENTA)
    print_colored("        Modern Web System - Free Fire Automation        ", Colors.CYAN)
    print_colored("========================================================", Colors.MAGENTA)
    if not _is_admin_configured():
        print_warning("ADMIN_PASSWORD is not set — open the web console to complete first-run setup.")

    app = create_web_app()
    runner = aiohttp.web.AppRunner(app)
    await runner.setup()
    site = aiohttp.web.TCPSite(runner, WEB_HOST, WEB_PORT)
    await site.start()

    print_success(f"AURA FFX Web Server Online -> http://localhost:{WEB_PORT}")
    print_info(f"User Portal      : http://localhost:{WEB_PORT}/")
    print_info(f"Guild Dashboard  : http://localhost:{WEB_PORT}/dashboard")

    # Autoload active squad files
    existing_teams = load_all_team_files()
    if existing_teams:
        print_info(f"Auto-loading {len(existing_teams)} active squad teams from {TEAMS_DIR}...")
        for team in existing_teams:
            gid = team.get("group_id", "default")
            reg = team.get("region", "BD")
            clan = team.get("clan_id", "")
            saved_gm = str(team.get("game_mode") or "br_ranked")
            if saved_gm == "br_solo":
                saved_gm = "br_classic_squad"
            if saved_gm not in _ALLOWED_GAME_MODES:
                saved_gm = "br_ranked"
            team_accs = list(team.get("accounts", []) or [])
            br_engine.set_group_mode(gid, saved_gm)
            br_engine.set_group_expected_bots(gid, len(team_accs))
            configured_sub = set()
            for idx, a in enumerate(team_accs):
                launch_gid, sub_sz = _effective_launch_group_id(gid, saved_gm, idx, len(team_accs))
                if launch_gid not in configured_sub:
                    configured_sub.add(launch_gid)
                    br_engine.set_group_mode(launch_gid, saved_gm)
                    br_engine.set_group_expected_bots(launch_gid, sub_sz)
                uid = str(a.get("uid"))
                pwd = str(a.get("password"))
                if uid and pwd and uid not in bot_state.account_workers:
                    ak_val = a.get("aes_ak")
                    if isinstance(ak_val, str) and ak_val:
                        try: ak_val = bytes.fromhex(ak_val)
                        except Exception: ak_val = AES_KEY
                    elif not isinstance(ak_val, (bytes, bytearray)):
                        ak_val = AES_KEY

                    iv_val = a.get("iv_i")
                    if isinstance(iv_val, str) and iv_val:
                        try: iv_val = bytes.fromhex(iv_val)
                        except Exception: iv_val = AES_IV
                    elif not isinstance(iv_val, (bytes, bytearray)):
                        iv_val = AES_IV

                    st_val = int(a.get("server_time") or time.time())
                    tok_val = a.get("jwt_token") or a.get("token")

                    cached_entry = {
                        "uid": uid,
                        "password": pwd,
                        "account_id": str(a.get("account_id") or uid),
                        "nickname": str(a.get("nickname") or f"JXE_{uid[-4:]}"),
                        "region": reg,
                        "level": int(a.get("level", 2) or 2),
                        "exp": int(a.get("exp", 48) or 48),
                        "likes": 0,
                        "token": tok_val,
                        "server_url": _normalize_server_url(a.get("server_url"), reg),
                        "functional_addrs": a.get("functional_addrs") or ("" if str(reg).upper() == "IND" else "148.222.66.154:39698"),
                        "informational_addrs": a.get("informational_addrs") or ("" if str(reg).upper() == "IND" else "202.81.106.44:39800"),
                        "access_token": a.get("access_token"),
                        "auth_type": "guest",
                        "auth_uid": uid,
                        "auth_password": pwd,
                        "release_version": "OB56",
                        "client_version": str(a.get("client_version") or "1.135.3"),
                        "client_version_code": str(a.get("client_version_code") or "2019121489"),
                        "aes_ak": ak_val,
                        "iv_i": iv_val,
                        "server_time": st_val,
                    }
                    _is_team_tok_fresh = (time.time() - float(team.get("created_at") or 0)) < br_engine.TOKEN_CACHE_TTL
                    _existing_c = br_engine.cache_get(uid) or cache_get(uid)
                    if not cached_entry.get("access_token") and isinstance(_existing_c, dict) and _existing_c.get("access_token"):
                        cached_entry["access_token"] = _existing_c["access_token"]
                    if tok_val and cached_entry.get("access_token") and _is_team_tok_fresh:
                        cache_set(uid, cached_entry)
                        br_engine.cache_set(uid, cached_entry)
                    bot_state.register_account(
                        uid=str(cached_entry["account_id"]),
                        nickname=cached_entry["nickname"],
                        region=reg,
                        level=cached_entry["level"],
                        exp=cached_entry["exp"],
                        likes=0,
                        token=tok_val,
                        auth_uid=uid,
                        group_id=gid,
                        clan_id=str(clan),
                    )
                    bot_state.update_status(str(cached_entry["account_id"]), "CONNECTING", 0)

                    task = asyncio.create_task(br_engine.account_loop_guest(uid, pwd, region_override=reg, clan_override=clan, group_id=launch_gid))
                    bot_state.account_workers[uid] = task
                    print_success(f"Autoloaded squad bot UID: {uid} | Clan: {clan} | Group: {launch_gid}")

    async def _maintenance_loop():
        while True:
            await asyncio.sleep(900)
            try:
                _prune_ephemeral_caches()
            except Exception:
                pass

    stop_event = asyncio.Event()
    try:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop_event.set)
    except (NotImplementedError, RuntimeError):
        pass

    _restart_self_ping_task()
    _spawn_bg_task(_auto_restart_all_bots_loop())
    _spawn_bg_task(_maintenance_loop())

    try:
        await stop_event.wait()
    finally:
        print_info("Gracefully shutting down server and active workers...")
        for t_obj in list(bot_state.account_workers.values()):
            if t_obj and not t_obj.done():
                t_obj.cancel()
        if _SELF_PING_TASK and not _SELF_PING_TASK.done():
            _SELF_PING_TASK.cancel()
        for bt in list(_BG_TASKS):
            if bt and not bt.done():
                bt.cancel()
        if _BG_TASKS:
            await asyncio.gather(*list(_BG_TASKS), return_exceptions=True)
        if _APP_HTTP_CLIENT is not None:
            try:
                await _APP_HTTP_CLIENT.aclose()
            except Exception:
                pass
        try:
            await runner.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print_warning("JXE Web System stopped.")
    finally:
        try:
            br_engine.shutdown_udp_shards()
        except Exception:
            pass
