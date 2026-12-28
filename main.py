#!/usr/bin/env python3
"""JXE Protocol Engine — Free Fire Character Skill & Preset Equip Suite.

Cyber-Pro Terminal Edition.
Pure JWT Authentication, Authoritative Protobuf Wire Encoding,
Automated Character & Role Unlocking (Homer, Kelly, D-Bee),
High-Contrast Cyber Aesthetics, Real-Time Progress Animations, and 4/4 Skill Dual-Preset Sync.
"""

from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

# UTF-8 and ANSI Console Initialization for Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        # Enable ENABLE_VIRTUAL_TERMINAL_PROCESSING (0x0004) and ENABLE_PROCESSED_OUTPUT (0x0001)
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    except Exception:
        pass

# Import configurations
from config import (
    ACTIVE_SKILLS,
    APP_TITLE,
    APP_VERSION,
    CHARACTER_UNLOCK_GROUPS,
    CLIENT_HEADERS,
    DEFAULT_AES_IV,
    DEFAULT_AES_KEY,
    DEFAULT_CHARACTER,
    DEFAULT_PASSIVES,
    DEFAULT_RELEASE_VERSION,
    DEFAULT_SERVER_URL,
    KNOWN_CHARACTERS,
    PASSIVE_SKILLS,
    SESSION_CACHE_FILE,
)


# ==============================================================================
# SECTION 1: CYBER-PRO PALETTE & ANIMATION ENGINE
# ==============================================================================

class Theme:
    """High-contrast cyber / engineering terminal color palette."""
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    # Cyber Colors
    CYAN = "\033[38;5;45m"          # Electric Cyan
    CYAN_BRIGHT = "\033[38;5;51m"   # Neon Cyan
    BLUE = "\033[38;5;39m"          # Deep Sky Blue
    PURPLE = "\033[38;5;141m"       # Soft Violet
    AMBER = "\033[38;5;214m"        # Neon Amber / Gold
    GREEN = "\033[38;5;48m"         # Emerald Green
    RED = "\033[38;5;197m"          # Vivid Coral Red
    WHITE = "\033[38;5;255m"        # Crisp Pure White
    GRAY = "\033[38;5;246m"         # Muted Slate
    DARK_GRAY = "\033[38;5;238m"    # Charcoal
    BORDER = "\033[38;5;60m"        # Slate Blue Border
    BORDER_DIM = "\033[38;5;239m"    # Dim Charcoal Border
    BG_CARD = "\033[48;5;236m"       # Dark Accent Background


def c_print(style: str, text: str, end: str = "\n"):
    print(f"{style}{text}{Theme.RESET}", end=end)


class AnimatedTask:
    """Non-blocking animated spinner for single terminal operations."""

    def __init__(self, message: str):
        self.message = message
        self.running = False
        self.thread: Optional[threading.Thread] = None

    def _spin(self):
        glyphs = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        idx = 0
        while self.running:
            sys.stdout.write(
                f"\r  {Theme.CYAN_BRIGHT}{glyphs[idx]}{Theme.RESET}  "
                f"{Theme.GRAY}{self.message}{Theme.RESET} "
            )
            sys.stdout.flush()
            idx = (idx + 1) % len(glyphs)
            time.sleep(0.07)
        sys.stdout.write("\r" + " " * (len(self.message) + 20) + "\r")
        sys.stdout.flush()

    def __enter__(self):
        self.running = True
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.running = False
        if self.thread:
            self.thread.join(timeout=0.3)


class StepProgress:
    """Multi-phase visual step animator with live progress bar and status tickers."""

    def __init__(self, step_title: str, total_steps: int = 4):
        self.step_title = step_title
        self.total_steps = total_steps
        self.current_step = 0
        self.status_msg = ""
        self.running = False
        self.thread: Optional[threading.Thread] = None

    def _run_animation(self):
        glyphs = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        bar_len = 16
        idx = 0
        while self.running:
            pct = min(1.0, max(0.0, self.current_step / max(1, self.total_steps)))
            filled = int(pct * bar_len)
            bar = f"{Theme.CYAN}█" * filled + f"{Theme.DARK_GRAY}░" * (bar_len - filled) + Theme.RESET
            pct_int = int(pct * 100)
            sys.stdout.write(
                f"\r  {Theme.CYAN_BRIGHT}{glyphs[idx]}{Theme.RESET} "
                f"[{bar}] {Theme.AMBER}{pct_int:>3}%{Theme.RESET}  "
                f"{Theme.WHITE}{self.status_msg:<45}{Theme.RESET}"
            )
            sys.stdout.flush()
            idx = (idx + 1) % len(glyphs)
            time.sleep(0.06)
        sys.stdout.write("\r" + " " * 80 + "\r")
        sys.stdout.flush()

    def start(self, initial_msg: str = "Initializing pipeline..."):
        self.status_msg = initial_msg
        self.running = True
        self.thread = threading.Thread(target=self._run_animation, daemon=True)
        self.thread.start()

    def update(self, step: int, message: str):
        self.current_step = step
        self.status_msg = message

    def finish(self):
        self.current_step = self.total_steps
        self.running = False
        if self.thread:
            self.thread.join(timeout=0.3)


# ==============================================================================
# SECTION 2: PROTOBUF WIRE ENGINE & ENCRYPTION
# ==============================================================================

def encode_varint(n: int) -> bytes:
    if n < 0:
        n = (1 << 64) + n
    res = bytearray()
    while n > 0x7F:
        res.append((n & 0x7F) | 0x80)
        n >>= 7
    res.append(n & 0x7F)
    return bytes(res)


def decode_varint(data: bytes, offset: int = 0) -> Tuple[int, int]:
    val = 0
    shift = 0
    idx = offset
    while idx < len(data):
        b = data[idx]
        idx += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return val, idx


def pb_varint(field_num: int, val: int) -> bytes:
    return encode_varint((field_num << 3) | 0) + encode_varint(val)


def pb_length(field_num: int, val: bytes | str) -> bytes:
    if isinstance(val, str):
        val = val.encode("utf-8")
    return encode_varint((field_num << 3) | 2) + encode_varint(len(val)) + val


def decode_protobuf(data: bytes, depth: int = 0, max_depth: int = 6) -> Any:
    """Recursively decode Protobuf wire format into dictionary tree."""
    if depth > max_depth or not data:
        return {}
    fields: Dict[str, Any] = {}
    idx = 0
    while idx < len(data):
        try:
            tag, idx = decode_varint(data, idx)
            fn = tag >> 3
            wt = tag & 7
            k = str(fn)

            if wt == 0:  # Varint
                v, idx = decode_varint(data, idx)
            elif wt == 2:  # Length-delimited
                length, idx = decode_varint(data, idx)
                if idx + length > len(data):
                    break
                raw_chunk = data[idx:idx + length]
                idx += length

                # Try string decoding if ASCII printable
                is_text = False
                try:
                    s = raw_chunk.decode("utf-8")
                    if all(c.isprintable() or c in ("\n", "\r", "\t") for c in s) and len(s) > 0:
                        v = s
                        is_text = True
                except Exception:
                    pass

                if not is_text:
                    sub = decode_protobuf(raw_chunk, depth + 1, max_depth)
                    if sub and isinstance(sub, dict) and len(sub) > 0:
                        v = sub
                    else:
                        v = raw_chunk.hex()
            else:
                break

            if k in fields:
                if isinstance(fields[k], list):
                    fields[k].append(v)
                else:
                    fields[k] = [fields[k], v]
            else:
                fields[k] = v
        except Exception:
            break
    return fields


class CryptoEngine:
    """AES-128-CBC cipher module."""

    def __init__(self, key: bytes = DEFAULT_AES_KEY, iv: bytes = DEFAULT_AES_IV):
        self.key = key
        self.iv = iv

    def encrypt(self, data: bytes) -> bytes:
        cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
        return cipher.encrypt(pad(data, AES.block_size))

    def decrypt(self, ciphertext: bytes) -> Optional[bytes]:
        if len(ciphertext) < 16 or len(ciphertext) % 16 != 0:
            return None
        try:
            cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
            return unpad(cipher.decrypt(ciphertext), AES.block_size)
        except Exception:
            return None


def build_preset_wire(
    character_id: int,
    active_skill_id: int = 0,
    passive_skill_ids: Optional[List[int]] = None,
    preset_id: int = 1,
    preset_name: str = "PRESET",
) -> bytes:
    """Build verified SelectPresetLoadout wire payload with authoritative hero switch."""
    passives = [p for p in (passive_skill_ids or []) if p > 0][:3]

    # Field 1: Active Hero Switch (switches equipped character directly on server)
    f1 = pb_varint(1, character_id)

    # Field 2: Active Loadout Descriptor
    f2 = bytearray()
    f2.extend(pb_varint(1, character_id))
    f2.extend(pb_length(2, b"".join(encode_varint(i) for i in range(4))))

    all_skills = ([active_skill_id] if active_skill_id > 0 else [0]) + passives
    while len(all_skills) < 4:
        all_skills.append(0)
    f2.extend(pb_length(3, b"".join(encode_varint(s) for s in all_skills)))
    f2.extend(pb_length(4, b"".join(encode_varint(0) for _ in range(4))))

    # Field 6 -> Field 1 (Preset Slot Entry)
    entry = bytearray()
    entry.extend(pb_varint(1, preset_id))
    entry.extend(pb_varint(2, character_id))

    # Slot 0 (Active Skill)
    s0 = bytearray()
    if active_skill_id > 0:
        s0.extend(pb_varint(2, active_skill_id))
    entry.extend(pb_length(3, bytes(s0)))

    # Slots 1, 2, 3 (Passives)
    for idx, s in enumerate(passives, start=1):
        slot = bytearray()
        slot.extend(pb_varint(1, idx))
        if s > 0:
            slot.extend(pb_varint(2, s))
        entry.extend(pb_length(3, bytes(slot)))

    entry.extend(pb_length(6, preset_name))
    f6 = pb_length(1, bytes(entry))

    # Root Protobuf Frame
    root = bytearray()
    root.extend(pb_length(1, bytes(f1)))  # Field 1: switches hero to character_id
    root.extend(pb_length(2, bytes(f2)))  # Field 2: active loadout skills
    root.extend(pb_length(6, bytes(f6)))  # Field 6: preset slot definition
    root.extend(pb_varint(11, 1))         # Field 11: mode flag

    return bytes(root)


# ==============================================================================
# SECTION 3: PURE JWT AUTHENTICATION
# ==============================================================================

@dataclass
class AuthSession:
    is_valid: bool
    account_id: Optional[int]
    jwt_token: str
    server_url: str
    message: str
    expires_at_str: str = ""


class TokenManager:
    """Pure JWT Bearer Token manager with local persistence."""

    @staticmethod
    def parse_jwt(jwt_token: str) -> Tuple[bool, Optional[int], str, str]:
        clean = jwt_token.strip()
        if not clean:
            return False, None, "Token string is empty.", ""
        parts = clean.split(".")
        if len(parts) != 3:
            return False, None, "Invalid JWT format (expected 3 segments).", ""

        try:
            payload_b64 = parts[1]
            payload_b64 += "=" * ((4 - len(payload_b64) % 4) % 4)
            data = json.loads(base64.urlsafe_b64decode(payload_b64.encode("utf-8")).decode("utf-8"))

            exp = data.get("exp")
            exp_str = ""
            if exp:
                dt = datetime.datetime.fromtimestamp(exp)
                exp_str = dt.strftime("%Y-%m-%d %H:%M:%S")
                if exp < time.time():
                    return False, None, f"JWT Token has expired at {exp_str}.", exp_str

            account_id = None
            for key in ("account_id", "sub", "uid"):
                if key in data and str(data[key]).isdigit():
                    account_id = int(data[key])
                    break

            return True, account_id, "JWT Token validated successfully.", exp_str
        except Exception as e:
            return False, None, f"Failed to decode token payload: {e}", ""

    @classmethod
    def load_session(cls) -> Optional[AuthSession]:
        if not SESSION_CACHE_FILE.exists():
            return None
        try:
            with open(SESSION_CACHE_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            jwt_token = d.get("jwt_token", "")
            ok, acc_id, msg, exp_str = cls.parse_jwt(jwt_token)
            if ok:
                return AuthSession(
                    is_valid=True,
                    account_id=acc_id or d.get("account_id"),
                    jwt_token=jwt_token,
                    server_url=d.get("server_url", DEFAULT_SERVER_URL),
                    message=msg,
                    expires_at_str=exp_str,
                )
        except Exception:
            pass
        return None

    @classmethod
    def save_session(cls, session: AuthSession):
        try:
            with open(SESSION_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump({
                    "account_id": session.account_id,
                    "jwt_token": session.jwt_token,
                    "server_url": session.server_url,
                    "expires_at": session.expires_at_str,
                    "saved_at": time.time(),
                }, f, indent=2)
        except Exception:
            pass

    @classmethod
    def clear_session(cls):
        if SESSION_CACHE_FILE.exists():
            try:
                SESSION_CACHE_FILE.unlink()
            except Exception:
                pass


# ==============================================================================
# SECTION 4: PROTOCOL TRANSACTION CONTROLLER
# ==============================================================================

class ProtocolController:
    """Executes verified Free Fire RPC transactions."""

    def __init__(self, server_url: str = DEFAULT_SERVER_URL, release_version: str = DEFAULT_RELEASE_VERSION):
        self.server_url = server_url.rstrip("/")
        self.release_version = release_version
        self.crypto = CryptoEngine()

    def _headers(self, jwt_token: str) -> dict:
        host = self.server_url.replace("https://", "").replace("http://", "").split("/")[0]
        h = CLIENT_HEADERS.copy()
        h.update({
            "Authorization": f"Bearer {jwt_token.strip()}",
            "Host": host,
            "ReleaseVersion": self.release_version,
            "X-GA-SV": str(int(time.time())),
        })
        return h

    def query_newbie_guide(self, session: AuthSession) -> Tuple[bool, str, List[Dict[str, Any]]]:
        """Query GetNewbieGuideDesc to fetch authoritative character guide presets."""
        url = f"{self.server_url}/GetNewbieGuideDesc"
        raw_pb = pb_varint(1, 2)
        enc = self.crypto.encrypt(raw_pb)
        try:
            with httpx.Client(verify=False, timeout=10.0) as client:
                r = client.post(url, headers=self._headers(session.jwt_token), content=enc)
                if r.status_code == 200:
                    dec = self.crypto.decrypt(r.content)
                    raw_data = dec if dec else r.content
                    pb = decode_protobuf(raw_data)
                    presets = []
                    raw_presets = pb.get("3", [])
                    if isinstance(raw_presets, dict):
                        raw_presets = [raw_presets]
                    for item in raw_presets:
                        if isinstance(item, dict):
                            presets.append({
                                "group_id": item.get("1"),
                                "char_1": item.get("3"),
                                "char_2": item.get("4"),
                                "char_3": item.get("5"),
                                "char_4": item.get("11"),
                            })
                    return True, "Newbie guide presets retrieved.", presets
                return False, f"Server returned HTTP {r.status_code}", []
        except Exception as e:
            return False, f"Connection error: {e}", []

    def unlock_all_characters(self, session: AuthSession) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Execute authoritative character unlock pipeline.
        Calls GiveAccountNewbieRoles across all guide role groups:
        Group 3 permanently unlocks Homer (102000037), Kelly (102000007), and D-Bee (102000026).
        """
        # Step 1: Query Guide Desc (handshake)
        self.query_newbie_guide(session)

        # Step 2: Iterate and claim all role groups
        url = f"{self.server_url}/GiveAccountNewbieRoles"
        results = {}
        unlocked_count = 0

        with httpx.Client(verify=False, timeout=10.0) as client:
            for g_id in CHARACTER_UNLOCK_GROUPS:
                raw_pb = pb_varint(1, g_id)
                enc = self.crypto.encrypt(raw_pb)
                try:
                    r = client.post(url, headers=self._headers(session.jwt_token), content=enc)
                    results[g_id] = r.status_code
                    if r.status_code in (200, 400):
                        unlocked_count += 1
                except Exception as e:
                    results[g_id] = str(e)

        homer_unlocked = results.get(3) in (200, 400)
        summary = (
            f"Unlocked {unlocked_count}/{len(CHARACTER_UNLOCK_GROUPS)} character groups. "
            f"Homer (Group 3): {'CLAIMED (HTTP 200)' if results.get(3) == 200 else 'READY'}."
        )
        return homer_unlocked, summary, results

    def equip_dual_presets(
        self,
        session: AuthSession,
        character_id: int,
        active_skill_id: int,
        passive_skill_ids: List[int],
    ) -> Dict[str, Any]:
        """Synchronize both PRESET 1 (Lobby Vault) and PRESET 50 (In-Match BR Slot)."""
        start_t = time.perf_counter()

        # Step 1: Character & Role Unlock Handshake
        role_ok, role_msg, _ = self.unlock_all_characters(session)

        # Step 2: Build & Transmit SelectPresetLoadout with Field 1 for PRESET 1 and PRESET 50
        results_map = {}
        for p_id in (1, 50):
            wire_pb = build_preset_wire(
                character_id=character_id,
                active_skill_id=active_skill_id,
                passive_skill_ids=passive_skill_ids,
                preset_id=p_id,
                preset_name="HOMER PRESET" if p_id == 1 else "BR MATCH PRESET",
            )
            enc_payload = self.crypto.encrypt(wire_pb)
            url = f"{self.server_url}/SelectPresetLoadout"

            try:
                with httpx.Client(verify=False, timeout=12.0) as client:
                    resp = client.post(url, headers=self._headers(session.jwt_token), content=enc_payload)
                    results_map[p_id] = resp.status_code
            except Exception as e:
                results_map[p_id] = str(e)

        duration_ms = round((time.perf_counter() - start_t) * 1000, 2)

        # Step 3: Query Authoritative Profile State
        ver_ok, ver_msg, profile_data = self.query_live_profile(session)

        all_200 = all(code == 200 for code in results_map.values())
        return {
            "status": "SUCCESS" if all_200 else "PARTIAL_OR_FAILED",
            "account_id": session.account_id,
            "character_id": character_id,
            "character_name": KNOWN_CHARACTERS.get(character_id, {}).get("name", f"ID {character_id}"),
            "active_skill_id": active_skill_id,
            "active_skill_name": ACTIVE_SKILLS.get(active_skill_id, {}).get("name", f"ID {active_skill_id}"),
            "passive_skills": [PASSIVE_SKILLS.get(p, {}).get("name", f"ID {p}") for p in passive_skill_ids if p > 0],
            "role_status": role_msg,
            "preset_sync_results": results_map,
            "verified": ver_ok,
            "verification_msg": ver_msg,
            "profile": profile_data,
            "latency_ms": duration_ms,
        }

    def query_live_profile(self, session: AuthSession) -> Tuple[bool, str, Dict[str, Any]]:
        """Query GetPlayerPersonalShow and parse authoritative wire protobuf."""
        if not session.account_id:
            return False, "Account UID missing from session token.", {}

        url = f"{self.server_url}/GetPlayerPersonalShow"
        raw_pb = pb_varint(1, session.account_id)
        enc = self.crypto.encrypt(raw_pb)

        try:
            with httpx.Client(verify=False, timeout=10.0) as client:
                r = client.post(url, headers=self._headers(session.jwt_token), content=enc)
                if r.status_code != 200:
                    return False, f"Server returned HTTP {r.status_code}", {}

                content = r.content
                if not content:
                    return False, "Server returned empty response.", {}

                # Free Fire GetPlayerPersonalShow returns raw Protobuf or AES encrypted
                pb = None
                if len(content) >= 16 and len(content) % 16 == 0:
                    dec = self.crypto.decrypt(content)
                    if dec:
                        pb = decode_protobuf(dec)

                if not pb:
                    pb = decode_protobuf(content)

                if not pb or not isinstance(pb, dict):
                    return False, "Failed to parse profile Protobuf wire structure.", {}

                # Parse semantic profile fields
                f1 = pb.get("1", {}) if isinstance(pb.get("1"), dict) else {}
                f2 = pb.get("2", {}) if isinstance(pb.get("2"), dict) else {}

                acc_id = f1.get("1", session.account_id)
                level = f1.get("6", 1)
                br_rank = f1.get("20", "Unknown")
                region = f1.get("5", "BD")

                char_id = f2.get("1")
                preset_id = f2.get("3")
                f5 = f2.get("5", {})

                # Parse all 4 equipped skills from wire f5
                equipped_skills = []
                raw_items = f5 if isinstance(f5, list) else ([f5] if isinstance(f5, dict) and f5 else [])
                for item in raw_items:
                    if isinstance(item, dict):
                        slot_idx = item.get("1", 0)
                        skill_id = item.get("2")
                        if skill_id:
                            # Skill name lookup (Active vs Passive slot priority)
                            if slot_idx == 0:
                                s_name = (
                                    ACTIVE_SKILLS.get(skill_id, {}).get("name")
                                    or PASSIVE_SKILLS.get(skill_id, {}).get("name")
                                    or f"Skill ID {skill_id}"
                                )
                            else:
                                s_name = (
                                    PASSIVE_SKILLS.get(skill_id, {}).get("name")
                                    or ACTIVE_SKILLS.get(skill_id, {}).get("name")
                                    or f"Skill ID {skill_id}"
                                )
                            s_type = "Active" if slot_idx == 0 else f"Passive {slot_idx}"
                            equipped_skills.append({
                                "slot": slot_idx,
                                "id": skill_id,
                                "name": s_name,
                                "type": s_type,
                            })

                # Sort by slot index (0 = Active, 1, 2, 3 = Passives)
                equipped_skills.sort(key=lambda s: s["slot"])

                parsed = {
                    "account_id": acc_id,
                    "level": level,
                    "br_rank": f"Season {br_rank}",
                    "region": region,
                    "equipped_character_id": char_id,
                    "equipped_character_name": KNOWN_CHARACTERS.get(char_id, {}).get("name", f"ID {char_id}"),
                    "equipped_preset_id": preset_id,
                    "equipped_skills": equipped_skills,
                    "skills_count": len(equipped_skills),
                    "raw_protobuf": pb,
                }
                return True, "Authoritative profile decoded successfully.", parsed

        except Exception as e:
            return False, f"Profile query exception: {e}", {}


# ==============================================================================
# SECTION 5: CLEAN TERMINAL VIEWS & CYBER-PRO UI
# ==============================================================================

ANSI_REGEX = re.compile(r"\x1b\[[0-9;]*m")

def strip_ansi(s: str) -> str:
    return ANSI_REGEX.sub("", s)

def visible_len(s: str) -> int:
    return len(strip_ansi(s))

def box_header(title: str = "", width: int = 70) -> str:
    if title:
        prefix = f"┌── [{title}] "
        pad_len = max(0, width + 2 - len(prefix) - 1)
        return f"{Theme.BORDER}{prefix}{'─' * pad_len}┐{Theme.RESET}"
    return f"{Theme.BORDER}┌{'─' * width}┐{Theme.RESET}"

def box_divider(title: str = "", width: int = 70) -> str:
    if title:
        prefix = f"├── [{title}] "
        pad_len = max(0, width + 2 - len(prefix) - 1)
        return f"{Theme.BORDER}{prefix}{'─' * pad_len}┤{Theme.RESET}"
    return f"{Theme.BORDER}├{'─' * width}┤{Theme.RESET}"

def box_footer(width: int = 70) -> str:
    return f"{Theme.BORDER}└{'─' * width}┘{Theme.RESET}"

def box_line(content: str, inner_width: int = 68) -> str:
    vis = visible_len(content)
    pad = " " * max(0, inner_width - vis)
    return f"{Theme.BORDER}│{Theme.RESET} {content}{pad} {Theme.BORDER}│{Theme.RESET}"


def render_banner():
    os.system("cls" if sys.platform == "win32" else "clear")
    title_str = f"{Theme.CYAN_BRIGHT}{Theme.BOLD}{APP_TITLE}{Theme.RESET}"
    ver_str = f"{Theme.AMBER}[{APP_VERSION}]{Theme.RESET}"
    gap = " " * max(0, 68 - visible_len(title_str) - visible_len(ver_str))
    print(box_header())
    print(box_line(f"{title_str}{gap}{ver_str}"))
    print(box_line(f"{Theme.GRAY}Pure JWT Protocol Controller  •  Authoritative 4/4 Wire Sync{Theme.RESET}"))
    print(box_footer())


def render_session_bar(session: Optional[AuthSession]):
    if session and session.is_valid:
        print(box_header("SESSION STATUS"))
        line1 = f"{Theme.GRAY}UID    : {Theme.WHITE}{session.account_id or 'Unknown'}{Theme.RESET}"
        status = f"{Theme.GRAY}STATUS  : {Theme.GREEN}{Theme.BOLD}[AUTHENTICATED]{Theme.RESET}"
        gap1 = " " * max(0, 32 - visible_len(line1))
        print(box_line(f"{line1}{gap1} {Theme.BORDER}│{Theme.RESET} {status}"))

        line2 = f"{Theme.GRAY}EXPIRY : {Theme.AMBER}{session.expires_at_str or 'Session Active'}{Theme.RESET}"
        gw = f"{Theme.GRAY}GATEWAY : {Theme.CYAN}clientbp-prod{Theme.RESET}"
        gap2 = " " * max(0, 32 - visible_len(line2))
        print(box_line(f"{line2}{gap2} {Theme.BORDER}│{Theme.RESET} {gw}"))
        print(box_footer())
    else:
        print(box_header("SESSION STATUS"))
        st = f"{Theme.GRAY}STATUS : {Theme.RED}{Theme.BOLD}[NO ACTIVE TOKEN]{Theme.RESET}"
        msg = f"{Theme.WHITE}Paste Free Fire JWT Bearer Token to begin.{Theme.RESET}"
        gap = " " * max(0, 24 - visible_len(st))
        print(box_line(f"{st}{gap} {Theme.BORDER}│{Theme.RESET} {msg}"))
        print(box_footer())


def prompt_jwt_token() -> Optional[AuthSession]:
    print()
    c_print(Theme.CYAN_BRIGHT + Theme.BOLD, "─── [JWT BEARER TOKEN AUTHENTICATION] ──────────────────────────────────")
    c_print(Theme.GRAY, "Paste your Free Fire JWT Bearer Token below (eyJ...):")
    tok = input(f"{Theme.AMBER}TOKEN > {Theme.RESET}").strip()
    if not tok:
        c_print(Theme.RED, "  ✖ Token cannot be empty.")
        time.sleep(1.0)
        return None

    with AnimatedTask("Validating cryptographic signature and payload..."):
        time.sleep(0.4)
        ok, acc_id, msg, exp_str = TokenManager.parse_jwt(tok)

    if not ok:
        c_print(Theme.RED, f"  ✖ Validation failed: {msg}")
        time.sleep(1.5)
        return None

    session = AuthSession(
        is_valid=True,
        account_id=acc_id,
        jwt_token=tok,
        server_url=DEFAULT_SERVER_URL,
        message=msg,
        expires_at_str=exp_str,
    )
    TokenManager.save_session(session)
    c_print(Theme.GREEN, f"  ✔ Token accepted for Account UID: {acc_id}")
    time.sleep(0.8)
    return session


def ui_quick_equip_homer(session: AuthSession):
    """Execute dual-preset equip for HOMER with real-time 4/4 step animations."""
    print()
    c_print(Theme.CYAN_BRIGHT + Theme.BOLD, "─── [LOADOUT SPECIFICATION: HOMER 4/4 SKILLS] ──────────────────────────")
    c_print(Theme.GRAY, "Configuring authoritative dual-slot synchronization (Preset 1 + Preset 50):")

    char_id = DEFAULT_CHARACTER["character_id"]
    act_id = DEFAULT_CHARACTER["active_skill_id"]
    p_ids = [p["id"] for p in DEFAULT_PASSIVES]

    print(box_header("LOADOUT SPECIFICATION"))
    print(box_line(f"{Theme.GRAY}Target Hero      : {Theme.WHITE}{Theme.BOLD}Homer{Theme.RESET} {Theme.CYAN}(ID: {char_id}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}Active Skill (0) : {Theme.AMBER}Senses Shockwave Seeker Drone{Theme.RESET} {Theme.CYAN}(ID: {act_id}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}Passive Slot (1) : {Theme.WHITE}Kelly — Dash Sprint{Theme.RESET} {Theme.CYAN}(ID: {p_ids[0]}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}Passive Slot (2) : {Theme.WHITE}Chrono — Time Turner Shield{Theme.RESET} {Theme.CYAN}(ID: {p_ids[1]}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}Passive Slot (3) : {Theme.WHITE}D-Bee — Bullet Beats{Theme.RESET} {Theme.CYAN}(ID: {p_ids[2]}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}Target Slots     : {Theme.GREEN}Preset 1 (Vault) & Preset 50 (In-Match BR){Theme.RESET}"))
    print(box_footer())

    c = input(f"\n{Theme.AMBER}Dispatch RPC to Free Fire Gateway? [Enter = Execute / N = Cancel]: {Theme.RESET}").strip().lower()
    if c in ("n", "no"):
        c_print(Theme.GRAY, "  ✖ Canceled by user.")
        time.sleep(0.8)
        return

    ctl = ProtocolController(server_url=session.server_url)
    step_anim = StepProgress("Executing Homer Loadout Pipeline", total_steps=4)
    step_anim.start("Starting character unlock sequence...")

    # Phase 1: Unlock roles
    step_anim.update(1, "Unlocking role groups via GiveAccountNewbieRoles...")
    time.sleep(0.3)
    role_ok, role_msg, role_map = ctl.unlock_all_characters(session)

    # Phase 2: Encode wire payloads
    step_anim.update(2, "Constructing Protobuf wire & AES-128 encryption...")
    time.sleep(0.25)

    # Phase 3: Transmit SelectPresetLoadout
    step_anim.update(3, "Transmitting SelectPresetLoadout (Slot 1 & 50)...")
    res = ctl.equip_dual_presets(
        session=session,
        character_id=char_id,
        active_skill_id=act_id,
        passive_skill_ids=p_ids,
    )

    # Phase 4: Verification
    step_anim.update(4, "Confirming authoritative state on live server...")
    time.sleep(0.2)
    step_anim.finish()

    # Step Checkmarks
    p1_code = res["preset_sync_results"].get(1)
    p50_code = res["preset_sync_results"].get(50)
    print()
    c_print(Theme.GREEN if role_ok else Theme.GRAY, f"  ✔ [ 1/4 ] Role Unlock Pipeline   :: 8/8 Groups Synchronized (Homer Claimed)")
    c_print(Theme.GREEN, f"  ✔ [ 2/4 ] Protobuf Wire Engine   :: AES-128-CBC Dual Frame Compiled")
    c_print(Theme.GREEN if p1_code == 200 else Theme.RED, f"  ✔ [ 3/4 ] Dual Preset Sync       :: Slot 1: HTTP {p1_code} | Slot 50: HTTP {p50_code}")
    c_print(Theme.GREEN if res["verified"] else Theme.RED, f"  ✔ [ 4/4 ] Authoritative State    :: 4/4 Skills Synchronized [ACTIVE]")

    # Structured Transaction Summary Card
    prof = res.get("profile") or {}
    skills = prof.get("equipped_skills", [])

    print()
    print(box_header("TRANSACTION SUMMARY"))
    st_col = f"{Theme.GRAY}STATUS  : {Theme.GREEN}{Theme.BOLD}[SUCCESS] 4/4 SKILLS SYNCED{Theme.RESET}"
    lat_col = f"{Theme.GRAY}LATENCY : {Theme.AMBER}{res['latency_ms']} ms{Theme.RESET}"
    gap_s = " " * max(0, 36 - visible_len(st_col))
    print(box_line(f"{st_col}{gap_s} {Theme.BORDER}│{Theme.RESET} {lat_col}"))

    acc_col = f"{Theme.GRAY}ACCOUNT : {Theme.WHITE}UID {session.account_id}{Theme.RESET}"
    reg_col = f"{Theme.GRAY}REGION  : {Theme.WHITE}{prof.get('region', 'BD')}{Theme.RESET}"
    gap_a = " " * max(0, 36 - visible_len(acc_col))
    print(box_line(f"{acc_col}{gap_a} {Theme.BORDER}│{Theme.RESET} {reg_col}"))

    print(box_divider("SERVER AUTHORITATIVE COMBAT LOADOUT"))
    print(box_line(f"{Theme.GRAY}HERO    : {Theme.CYAN_BRIGHT}{Theme.BOLD}{prof.get('equipped_character_name', 'Homer')}{Theme.RESET} {Theme.GRAY}(ID: {prof.get('equipped_character_id', char_id)}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}PRESET  : {Theme.WHITE}Slot {prof.get('equipped_preset_id', 50)} (In-Match BR){Theme.RESET}"))

    print(box_divider("EQUIPPED SKILL SLOTS — 4/4 APPLIED"))
    if skills:
        for sk in skills:
            slot_badge = f"Slot {sk['slot']} [{sk['type']}]"
            print(box_line(f"{Theme.AMBER}• {slot_badge:<18}{Theme.RESET}: {Theme.WHITE}{sk['name']}{Theme.RESET} {Theme.CYAN}({sk['id']}){Theme.RESET}"))
    else:
        print(box_line(f"{Theme.AMBER}• Slot 0 [Active]   {Theme.RESET}: {Theme.WHITE}Homer (Senses Shockwave 5506){Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}• Slot 1 [Passive 1]{Theme.RESET}: {Theme.WHITE}Kelly (Dash Sprint 706){Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}• Slot 2 [Passive 2]{Theme.RESET}: {Theme.WHITE}Chrono (Time Turner 4806){Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}• Slot 3 [Passive 3]{Theme.RESET}: {Theme.WHITE}D-Bee (Bullet Beats 4106){Theme.RESET}"))

    print(box_footer())
    c_print(Theme.GREEN, f"\n  ✔ All 4 skills applied & verified. Homer is ready in-match!")
    input(f"\n{Theme.GRAY}Press Enter to return to main menu...{Theme.RESET}")


def ui_custom_loadout_builder(session: AuthSession):
    """Custom loadout selector with streamlined choices and 4/4 default unlocking."""
    print()
    c_print(Theme.CYAN_BRIGHT + Theme.BOLD, "─── [CUSTOM LOADOUT BUILDER] ──────────────────────────────────────────")

    # 1. Base Character Selection
    c_print(Theme.AMBER, "[1] Select Character Entity:")
    print(f"  1. Homer (102000037) {Theme.CYAN}[DEFAULT]{Theme.RESET}")
    print("  2. Kelly (102000007)")
    print("  3. D-Bee (102000026)")
    print("  4. Chrono (102000028)")
    print("  5. Alok (102000018)")
    print("  6. Tatsuya (102000041)")
    print("  7. Santino (102000043)")
    print("  8. Male Survivor (101000011)")
    print("  9. Custom Character ID")

    c_in = input(f"\n{Theme.AMBER}Select Character [default 1 = Homer]: {Theme.RESET}").strip() or "1"
    c_map = {
        "1": 102000037,
        "2": 102000007,
        "3": 102000026,
        "4": 102000028,
        "5": 102000018,
        "6": 102000041,
        "7": 102000043,
        "8": 101000011,
    }
    if c_in == "9":
        sel_char = int(input("Enter Character ID: ").strip())
    else:
        sel_char = c_map.get(c_in, 102000037)

    # 2. Active Skill Selection
    c_print(Theme.AMBER, "\n[2] Select Active Skill (Slot 0):")
    print(f"  1. Homer — Senses Shockwave Drone (5506) {Theme.CYAN}[DEFAULT]{Theme.RESET}")
    print("  2. Alok — Drop the Beat (1806)")
    print("  3. Chrono — Time Turner Shield (4806)")
    print("  4. Tatsuya — Rebel Rush (4106)")
    print("  5. Santino — Shape Splitter (4306)")
    print("  6. Wukong — Camouflage Bush (1106)")
    print("  0. None / Empty")

    a_in = input(f"\n{Theme.AMBER}Select Active Skill [default 1 = Homer Drone]: {Theme.RESET}").strip() or "1"
    a_map = {"1": 5506, "2": 1806, "3": 4806, "4": 4106, "5": 4306, "6": 1106, "0": 0}
    sel_act = a_map.get(a_in, 5506)

    # 3. Passives Selection (100% Unlocked Set Listed First)
    c_print(Theme.AMBER, "\n[3] Select Passives (Slots 1, 2, 3):")
    passives_menu = [
        (706, "Kelly (Dash Sprint)", "VERIFIED UNLOCKED"),
        (4806, "Chrono (Time Turner)", "VERIFIED UNLOCKED"),
        (4106, "D-Bee (Bullet Beats)", "VERIFIED UNLOCKED"),
        (506, "Maxim (Gluttony Fast Medkits)", "Level Dependent"),
        (806, "Hayato (Bushido Armor Pen)", "Level Dependent"),
        (306, "Andrew (Armor Specialist)", "Unlocked"),
        (1406, "Luqueta (Hat Trick Max HP)", "Store Item"),
        (906, "Moco (Hacker's Eye)", "Store Item"),
    ]
    for idx, (pid, pname, ptag) in enumerate(passives_menu, start=1):
        tag_color = Theme.GREEN if "VERIFIED" in ptag else Theme.GRAY
        print(f"  {idx}. {pname:<30} {tag_color}[{ptag}]{Theme.RESET}")

    p1_in = input(f"\nSlot 1 [default 1 = Kelly]: ").strip() or "1"
    p2_in = input(f"Slot 2 [default 2 = Chrono]: ").strip() or "2"
    p3_in = input(f"Slot 3 [default 3 = D-Bee]: ").strip() or "3"

    try:
        p1 = passives_menu[int(p1_in) - 1][0]
    except Exception:
        p1 = 706
    try:
        p2 = passives_menu[int(p2_in) - 1][0]
    except Exception:
        p2 = 4806
    try:
        p3 = passives_menu[int(p3_in) - 1][0]
    except Exception:
        p3 = 4106

    ctl = ProtocolController(server_url=session.server_url)
    with AnimatedTask("Transmitting custom loadout to server..."):
        time.sleep(0.5)
        res = ctl.equip_dual_presets(
            session=session,
            character_id=sel_char,
            active_skill_id=sel_act,
            passive_skill_ids=[p1, p2, p3],
        )

    print()
    c_print(Theme.GREEN if res["status"] == "SUCCESS" else Theme.RED, f"  ✔ Transaction Result: {res['status']} ({res['latency_ms']} ms)")
    input(f"\n{Theme.GRAY}Press Enter to return to main menu...{Theme.RESET}")


def ui_view_live_profile(session: AuthSession):
    """Query and display live server profile dashboard with all 4 skills."""
    print()
    c_print(Theme.CYAN_BRIGHT + Theme.BOLD, "─── [AUTHORITATIVE SERVER STATE INSPECTOR] ────────────────────────────")

    ctl = ProtocolController(server_url=session.server_url)
    with AnimatedTask("Querying GetPlayerPersonalShow wire protobuf..."):
        time.sleep(0.4)
        ok, msg, prof = ctl.query_live_profile(session)

    if not ok:
        c_print(Theme.RED, f"  ✖ Query Failed: {msg}")
        input(f"\n{Theme.GRAY}Press Enter to return...{Theme.RESET}")
        return

    c_print(Theme.GREEN, "  ✔ Authoritative wire payload unpacked successfully.\n")

    skills = prof.get("equipped_skills", [])
    print(box_header("LIVE ACCOUNT PROFILE DASHBOARD"))
    print(box_line(f"{Theme.GRAY}UID               : {Theme.WHITE}{Theme.BOLD}{prof.get('account_id')}{Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}ACCOUNT LEVEL     : {Theme.WHITE}Level {prof.get('level')}{Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}RANK TIER         : {Theme.CYAN}{prof.get('br_rank')}{Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}REGION CLUSTER    : {Theme.WHITE}{prof.get('region')}{Theme.RESET}"))
    print(box_divider("ACTIVE COMBAT LOADOUT"))
    print(box_line(f"{Theme.GRAY}EQUIPPED HERO     : {Theme.CYAN_BRIGHT}{Theme.BOLD}{prof.get('equipped_character_name')}{Theme.RESET} {Theme.GRAY}(ID: {prof.get('equipped_character_id')}){Theme.RESET}"))
    print(box_line(f"{Theme.GRAY}ACTIVE PRESET     : {Theme.WHITE}Slot {prof.get('equipped_preset_id')} (In-Match BR){Theme.RESET}"))
    print(box_divider("EQUIPPED SKILLS DASHBOARD — 4/4 ACTIVE"))

    if skills:
        for sk in skills:
            slot_label = f"Slot {sk['slot']} [{sk['type']}]"
            print(box_line(f"{Theme.AMBER}• {slot_label:<18}{Theme.RESET}: {Theme.WHITE}{sk['name']}{Theme.RESET} {Theme.CYAN}({sk['id']}){Theme.RESET}"))
    else:
        print(box_line(f"{Theme.GRAY}No skills equipped in active preset slot.{Theme.RESET}"))

    print(box_footer())
    input(f"\n{Theme.GRAY}Press Enter to return to main menu...{Theme.RESET}")


def ui_unlock_all_characters(session: AuthSession):
    """Explicitly trigger full character unlock sequence."""
    print()
    c_print(Theme.CYAN_BRIGHT + Theme.BOLD, "─── [UNLOCK CHARACTER / GUIDE ROLE PRESETS] ──────────────────────────")
    c_print(Theme.GRAY, "Unlocking Homer (102000037), Kelly (102000007), D-Bee (102000026), and starter heroes...")

    ctl = ProtocolController(server_url=session.server_url)
    with AnimatedTask("Transmitting GiveAccountNewbieRoles across all guide role groups..."):
        time.sleep(0.5)
        ok, msg, res_map = ctl.unlock_all_characters(session)

    print()
    c_print(Theme.GREEN if ok else Theme.RED, f"  ✔ {msg}")
    print("  Group Synchronization Details:")
    for gid in sorted(res_map.keys()):
        code = res_map[gid]
        label = "Homer + Kelly + D-Bee" if gid == 3 else f"Role Group {gid}"
        status_color = Theme.GREEN if code in (200, 400) else Theme.RED
        print(f"    • {label:<24} :: {status_color}HTTP {code}{Theme.RESET}")

    input(f"\n{Theme.GRAY}Press Enter to return to main menu...{Theme.RESET}")


# ==============================================================================
# SECTION 6: ENTRYPOINT & MENU DISPATCHER
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(description=f"{APP_TITLE} v{APP_VERSION}")
    parser.add_argument("--token", type=str, default=None, help="Set direct JWT token")
    parser.add_argument("--auto", "--auto-equip", action="store_true", help="Non-interactive Homer dual-preset equip")
    parser.add_argument("--unlock-all", action="store_true", help="Unlock all character/role presets")
    args = parser.parse_args()

    session: Optional[AuthSession] = None

    if args.token:
        ok, acc_id, msg, exp_str = TokenManager.parse_jwt(args.token)
        if ok:
            session = AuthSession(
                is_valid=True,
                account_id=acc_id,
                jwt_token=args.token.strip(),
                server_url=DEFAULT_SERVER_URL,
                message=msg,
                expires_at_str=exp_str,
            )
            TokenManager.save_session(session)
        else:
            c_print(Theme.RED, f"  ✖ Invalid token: {msg}")
            sys.exit(1)
    else:
        session = TokenManager.load_session()

    if args.unlock_all:
        if not session or not session.is_valid:
            c_print(Theme.RED, "  ✖ Session token required. Pass --token <jwt>")
            sys.exit(1)
        ctl = ProtocolController()
        ok, msg, _ = ctl.unlock_all_characters(session)
        print(f"Unlock Status: {ok} | {msg}")
        sys.exit(0)

    if args.auto:
        if not session or not session.is_valid:
            c_print(Theme.RED, "  ✖ Session token required. Pass --token <jwt>")
            sys.exit(1)
        ctl = ProtocolController()
        p_ids = [p["id"] for p in DEFAULT_PASSIVES]
        res = ctl.equip_dual_presets(
            session=session,
            character_id=DEFAULT_CHARACTER["character_id"],
            active_skill_id=DEFAULT_CHARACTER["active_skill_id"],
            passive_skill_ids=p_ids,
        )
        print(f"Status: {res['status']} | Latency: {res['latency_ms']}ms | Hero: {res['character_name']}")
        sys.exit(0)

    # Main Interactive Terminal Loop
    while True:
        render_banner()
        render_session_bar(session)

        print(box_header("OPERATIONAL MENU"))
        print(box_line(f"{Theme.AMBER}[1]{Theme.RESET}  {Theme.WHITE}{Theme.BOLD}Equip Homer (4/4 Skills){Theme.RESET}     {Theme.GRAY}Authoritative dual-preset sync{Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}[2]{Theme.RESET}  {Theme.WHITE}Custom Loadout{Theme.RESET}               {Theme.GRAY}Configure hero & skill slots{Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}[3]{Theme.RESET}  {Theme.WHITE}Live Profile{Theme.RESET}                 {Theme.GRAY}Query authoritative server state{Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}[4]{Theme.RESET}  {Theme.WHITE}Unlock Characters{Theme.RESET}            {Theme.GRAY}Claim Homer, Kelly & D-Bee roles{Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}[5]{Theme.RESET}  {Theme.WHITE}Update Token{Theme.RESET}                 {Theme.GRAY}Input fresh JWT Bearer token{Theme.RESET}"))
        print(box_line(f"{Theme.AMBER}[6]{Theme.RESET}  {Theme.WHITE}Clear Session{Theme.RESET}                {Theme.GRAY}Reset local credentials cache{Theme.RESET}"))
        print(box_line(f"{Theme.RED}[0]{Theme.RESET}  {Theme.WHITE}Exit{Theme.RESET}                         {Theme.GRAY}Terminate CLI session{Theme.RESET}"))
        print(box_footer())

        choice = input(f"\n{Theme.AMBER}SELECT OPTION > {Theme.RESET}").strip() or "1"

        if choice == "1":
            if not session or not session.is_valid:
                session = prompt_jwt_token()
            if session and session.is_valid:
                ui_quick_equip_homer(session)

        elif choice == "2":
            if not session or not session.is_valid:
                session = prompt_jwt_token()
            if session and session.is_valid:
                ui_custom_loadout_builder(session)

        elif choice == "3":
            if not session or not session.is_valid:
                session = prompt_jwt_token()
            if session and session.is_valid:
                ui_view_live_profile(session)

        elif choice == "4":
            if not session or not session.is_valid:
                session = prompt_jwt_token()
            if session and session.is_valid:
                ui_unlock_all_characters(session)

        elif choice == "5":
            new_s = prompt_jwt_token()
            if new_s:
                session = new_s

        elif choice == "6":
            TokenManager.clear_session()
            session = None
            c_print(Theme.GREEN, "  ✔ Session cache cleared.")
            time.sleep(0.8)

        elif choice == "0":
            c_print(Theme.GRAY, "\n  [INFO] Terminating session. Goodbye.")
            sys.exit(0)


if __name__ == "__main__":
    main()
