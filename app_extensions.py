"""
app_extensions.py — AURA FFX / MR. OPPY OB56 V4 Extended Endpoints for app.py
Registers:
  - Gameplay settings (/api/gameplay/settings)
  - Match control (/api/match/control)
  - Guest generator batch (/api/guest/generate)
  - Squad account import, honor refresh, ban check, delete low-honor/all (/api/accounts/*, /api/cache/clear)
  - Unified tools (/api/tools/token, bancheck, clan_action, equip_skills, equip_emotes)
  - Custom bundle squad import & undo delete (/api/user/start_guild_custom, /api/team/undo_delete)
  - Level-Up & mode switcher (/api/levelup/state, /api/levelup/mode)
  - Runtime settings (file.mamun) & JSON backup (/api/settings/*, /api/backup/*)
"""

import asyncio
import base64
import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List

import aiohttp.web
import br_engine
import jxe_tools

GAMEPLAY_DEFAULTS = {
    "mode": "br_ranked",
    "target_matches": 0,
    "parallel_matches": 1,
    "matches_running": True,
    "requeue_delay": 3.0,
    "match_timeout": 1380,
    "auto_accept_friend": True,
    "early_requeue_on_death": True,
    "cs_zone_follow": True,
    "cs_homer_skill": True,
    "cs_obstacle_passthrough": True,
    "cs_enemy_orbit": False,
    "cs_periodic_jump": False,
    "br_plane_unfollow": True,
    "br_obstacle_passthrough": True,
    "br_zone_follow": True,
    "br_homer_skill": True,
    "br_enemy_orbit": True,
    "br_periodic_jump": False,
}

_DELETED_TEAM_STACK: List[Dict[str, Any]] = []
_ENV_KEEP_ALIVE = (
    os.environ.get("KEEP_ALIVE_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or os.environ.get("APP_URL")
    or ""
).strip().rstrip("/")
try:
    _ENV_PING_MIN = max(1, min(60, int(os.environ.get("KEEP_ALIVE_INTERVAL_MIN") or 5)))
except Exception:
    _ENV_PING_MIN = 5

_MAMUN_SETTINGS: Dict[str, Any] = {
    "brand_name": "JXE GLORY",
    "max_bots": 32,
    "keep_alive_url": _ENV_KEEP_ALIVE,
    "keep_alive_interval_min": _ENV_PING_MIN,
    "auto_join_clan_id": "",
}

_SELF_PING_STATE: Dict[str, Any] = {
    "enabled": True,
    "ping_count": 0,
    "fail_count": 0,
    "last_ping_at": 0,
    "last_ping_ok": None,
    "last_status": 0,
    "last_latency_ms": 0,
    "last_error": "",
}


def _normalize_ping_url(raw_url: str) -> str:
    txt = str(raw_url or "").strip().rstrip("/")
    if not txt:
        return ""
    parsed = urllib.parse.urlparse(txt)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Keep-alive URL must start with http:// or https://")
    origin = f"{parsed.scheme.lower()}://{parsed.netloc}"
    path = parsed.path.rstrip("/")
    if path.endswith("/api/ping"):
        path = path[: -len("/api/ping")]
    return f"{origin}{path}".rstrip("/")


def _resolve_ping_target(configured_url: str, local_port: int = 3000) -> str:
    clean = str(configured_url or "").strip().rstrip("/")
    if clean:
        try:
            base = _normalize_ping_url(clean)
            return f"{base}/api/ping"
        except Exception:
            pass
    port = max(1, min(65535, int(local_port or 3000)))
    return f"http://127.0.0.1:{port}/api/ping"


def _execute_self_ping_sync(target_url: str, timeout: float = 10.0) -> Dict[str, Any]:
    t0 = time.monotonic()
    req = urllib.request.Request(
        target_url,
        headers={"User-Agent": "JXE-SelfPing/1.0", "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            resp.read(256)
        latency_ms = max(1, int((time.monotonic() - t0) * 1000))
        return {"ok": 200 <= status < 400, "status": status, "latency_ms": latency_ms, "error": ""}
    except urllib.error.HTTPError as e:
        latency_ms = max(1, int((time.monotonic() - t0) * 1000))
        return {"ok": False, "status": int(e.code or 0), "latency_ms": latency_ms, "error": str(e)}
    except Exception as e:
        latency_ms = max(1, int((time.monotonic() - t0) * 1000))
        return {"ok": False, "status": 0, "latency_ms": latency_ms, "error": str(e)[:180]}


def get_self_ping_snapshot(local_port: int = 3000) -> Dict[str, Any]:
    cfg_url = str(_MAMUN_SETTINGS.get("keep_alive_url") or "")
    interval = max(1, min(60, int(_MAMUN_SETTINGS.get("keep_alive_interval_min") or 5)))
    return {
        "enabled": bool(_SELF_PING_STATE.get("enabled", True)),
        "keep_alive_url": cfg_url,
        "effective_url": _resolve_ping_target(cfg_url, local_port),
        "interval_min": interval,
        "ping_count": int(_SELF_PING_STATE.get("ping_count", 0) or 0),
        "fail_count": int(_SELF_PING_STATE.get("fail_count", 0) or 0),
        "last_ping_at": int(_SELF_PING_STATE.get("last_ping_at", 0) or 0),
        "last_ping_ok": _SELF_PING_STATE.get("last_ping_ok"),
        "last_status": int(_SELF_PING_STATE.get("last_status", 0) or 0),
        "last_latency_ms": int(_SELF_PING_STATE.get("last_latency_ms", 0) or 0),
        "last_error": str(_SELF_PING_STATE.get("last_error") or ""),
    }


def _decode_bundle_payload(raw_text: str, fallback_region: str = "BD") -> List[Dict[str, Any]]:
    txt = str(raw_text or "").strip()
    if not txt:
        raise ValueError("Empty bundle input")

    if txt.startswith("[") or txt.startswith("{"):
        obj = json.loads(txt)
        items = obj if isinstance(obj, list) else (obj.get("accounts") or [])
        out = []
        for a in items:
            if not isinstance(a, dict):
                continue
            uid = str(a.get("uid") or a.get("account_id") or "").strip()
            pwd = str(a.get("password") or "").strip()
            if uid.isdigit() and pwd:
                out.append({
                    "uid": uid,
                    "password": pwd,
                    "account_id": str(a.get("account_id") or uid),
                    "name": str(a.get("name") or a.get("nickname") or f"AURA_{uid[-4:]}"),
                    "region": str(a.get("region") or fallback_region).upper(),
                    "jwt_token": str(a.get("jwt_token") or a.get("token") or ""),
                    "level": int(a.get("level") or 2),
                    "exp": int(a.get("exp") or 48),
                })
        return out

    # Check AURA4: base64/gzip bundle
    if re.match(r"^AURA[A-Za-z0-9]*:", txt, flags=re.IGNORECASE):
        results: List[Dict[str, Any]] = []
        chunks = [c.strip() for c in re.split(r"(?=(?:^|[\s,;])AURA[A-Za-z0-9]*:)", txt, flags=re.IGNORECASE) if c.strip()]
        for ch in chunks:
            payload = ch.split(":", 1)[1].strip()
            payload = re.sub(r"\s+", "", payload).replace("-", "+").replace("_", "/")
            payload += "=" * ((4 - len(payload) % 4) % 4)
            raw_bytes = base64.b64decode(payload)
            if raw_bytes[:2] == b"\x1f\x8b":
                raw_bytes = gzip.decompress(raw_bytes)
            obj = json.loads(raw_bytes.decode("utf-8"))
            ch_reg = str((obj.get("region") if isinstance(obj, dict) else None) or fallback_region).upper()
            accs = obj if isinstance(obj, list) else (obj.get("accounts") or [])
            for a in accs:
                if not isinstance(a, dict):
                    continue
                uid = str(a.get("uid") or a.get("account_id") or "").strip()
                pwd = str(a.get("password") or "").strip()
                if uid.isdigit() and pwd:
                    results.append({
                        "uid": uid,
                        "password": pwd,
                        "account_id": str(a.get("account_id") or uid),
                        "name": str(a.get("name") or a.get("nickname") or f"AURA_{uid[-4:]}"),
                        "region": str(a.get("region") or ch_reg).upper(),
                        "jwt_token": str(a.get("jwt_token") or a.get("token") or ""),
                        "level": int(a.get("level") or 2),
                        "exp": int(a.get("exp") or 48),
                    })
        return results

    # Plain uid:password lines
    out = []
    seen = set()
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^(\d{5,20})\s*[:|,;\t ]\s*([^:|,;\t\s]+)(?:\s*[:|,;\t ]\s*([^:|,;\t\s]+))?", line)
        if not m:
            continue
        uid, pwd = m.group(1), m.group(2)
        reg = (m.group(3) or fallback_region or "BD").upper()
        if uid in seen:
            continue
        seen.add(uid)
        out.append({
            "uid": uid,
            "password": pwd,
            "account_id": uid,
            "name": f"AURA_{uid[-4:]}",
            "region": reg,
            "jwt_token": "",
            "level": 2,
            "exp": 48,
        })
    return out


def register_aura_routes(app: aiohttp.web.Application, ctx: Dict[str, Any]) -> None:
    bot_state = ctx["bot_state"]
    load_all_team_files = ctx["load_all_team_files"]
    teams_dir = ctx["TEAMS_DIR"]
    local_port = int(ctx.get("WEB_PORT") or os.environ.get("PORT") or 3000)
    invalidate_teams_memo = ctx.get("_invalidate_teams_memo", lambda: None)
    ping_wake_event = asyncio.Event()

    async def _perform_self_ping_once() -> Dict[str, Any]:
        target = _resolve_ping_target(str(_MAMUN_SETTINGS.get("keep_alive_url") or ""), local_port)
        res = await asyncio.to_thread(_execute_self_ping_sync, target, 10.0)
        _SELF_PING_STATE["last_ping_at"] = int(time.time())
        _SELF_PING_STATE["last_ping_ok"] = bool(res.get("ok"))
        _SELF_PING_STATE["last_status"] = int(res.get("status") or 0)
        _SELF_PING_STATE["last_latency_ms"] = int(res.get("latency_ms") or 0)
        _SELF_PING_STATE["last_error"] = str(res.get("error") or "")
        _SELF_PING_STATE["ping_count"] = int(_SELF_PING_STATE.get("ping_count", 0) or 0) + 1
        if not res.get("ok"):
            _SELF_PING_STATE["fail_count"] = int(_SELF_PING_STATE.get("fail_count", 0) or 0) + 1
        return res

    async def _self_ping_worker() -> None:
        await asyncio.sleep(2.0)
        while True:
            try:
                if _SELF_PING_STATE.get("enabled", True):
                    await _perform_self_ping_once()
                interval_sec = max(60, min(3600, int(_MAMUN_SETTINGS.get("keep_alive_interval_min") or 5) * 60))
                ping_wake_event.clear()
                try:
                    await asyncio.wait_for(ping_wake_event.wait(), timeout=interval_sec)
                except asyncio.TimeoutError:
                    pass
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(15.0)

    async def _on_startup_self_ping(_app: aiohttp.web.Application) -> None:
        task = getattr(_app, "_jxe_self_ping_task", None)
        if task is None or task.done():
            _app._jxe_self_ping_task = asyncio.create_task(_self_ping_worker())  # type: ignore[attr-defined]

    async def _on_cleanup_self_ping(_app: aiohttp.web.Application) -> None:
        task = getattr(_app, "_jxe_self_ping_task", None)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app.on_startup.append(_on_startup_self_ping)
    app.on_cleanup.append(_on_cleanup_self_ping)

    def _spawn_team_accounts(accounts_list: List[Dict[str, Any]], region: str, clan_id: str, group_id: str, mode: str) -> None:
        os.makedirs(teams_dir, exist_ok=True)
        team_file = os.path.join(teams_dir, f"group_{group_id}.json")
        team_doc = {
            "group_id": group_id,
            "clan_id": clan_id,
            "region": region,
            "game_mode": mode,
            "created_at": time.time(),
            "accounts": accounts_list,
        }
        with open(team_file, "w", encoding="utf-8") as f:
            json.dump(team_doc, f, indent=2)
        invalidate_teams_memo()
        try:
            br_engine.set_group_expected_bots(group_id, len(accounts_list))
            br_engine.set_group_game_mode(group_id, mode)
        except Exception:
            pass
        for a in accounts_list:
            uid = str(a.get("uid") or "")
            pwd = str(a.get("password") or "")
            bot_state.register_account(
                uid=str(a.get("account_id") or uid),
                nickname=str(a.get("name") or f"AURA_{uid[-4:]}"),
                region=region,
                level=int(a.get("level") or 2),
                exp=int(a.get("exp") or 48),
                likes=0,
                token=str(a.get("jwt_token") or ""),
                auth_uid=uid,
                group_id=group_id,
                clan_id=clan_id,
            )
            if uid and pwd and uid not in bot_state.account_workers:
                bot_state.account_workers[uid] = asyncio.create_task(
                    br_engine.account_loop_guest(uid, pwd, region_override=region, clan_override=clan_id, group_id=group_id)
                )

    def _persist_team_mode(mode_key: str) -> int:
        mk = str(mode_key or "br_ranked").strip().lower()
        updated_cnt = 0
        seen_gids = set()
        for t in load_all_team_files():
            gid = str(t.get("group_id") or t.get("clan_id") or "default")
            seen_gids.add(gid)
            tfile = os.path.join(teams_dir, f"group_{gid}.json")
            if os.path.exists(tfile):
                try:
                    with open(tfile, "r", encoding="utf-8") as f:
                        tdoc = json.load(f)
                    if isinstance(tdoc, dict) and tdoc.get("game_mode") != mk:
                        tdoc["game_mode"] = mk
                        with open(tfile, "w", encoding="utf-8") as f:
                            json.dump(tdoc, f, indent=2)
                except Exception:
                    pass
            try:
                br_engine.set_group_game_mode(gid, mk)
                br_engine.reset_team_search_state(gid)
            except Exception:
                pass
            updated_cnt += 1
        invalidate_teams_memo()
        return updated_cnt

    async def api_gameplay_settings(request: aiohttp.web.Request):
        if request.method == "GET":
            return aiohttp.web.json_response({"ok": True, "settings": dict(br_engine.GAMEPLAY_SETTINGS)})
        try:
            body = await request.json()
        except Exception:
            body = {}
        if body.get("reset"):
            updated = br_engine.update_gameplay_settings(dict(GAMEPLAY_DEFAULTS))
        elif body.get("preset") == "cs_100":
            updated = br_engine.update_gameplay_settings({
                "mode": "cs_rank",
                "requeue_delay": 1.5,
                "auto_accept_friend": True,
                "early_requeue_on_death": True,
                "cs_zone_follow": True,
                "cs_homer_skill": True,
                "cs_obstacle_passthrough": True,
                "cs_enemy_orbit": False,
                "cs_periodic_jump": False,
            })
        else:
            updated = br_engine.update_gameplay_settings(body)
        if "mode" in body or body.get("preset") == "cs_100" or body.get("reset"):
            _persist_team_mode(updated.get("mode", "br_ranked"))
        bot_state.log(f"[SETTINGS] Gameplay updated (mode={updated.get('mode')})", "info")
        return aiohttp.web.json_response({"ok": True, "settings": updated})

    async def api_match_control(request: aiohttp.web.Request):
        if request.method == "GET":
            return aiohttp.web.json_response({
                "ok": True,
                "running": bool(br_engine.GAMEPLAY_SETTINGS.get("matches_running", True)),
                "mode": br_engine.GAMEPLAY_SETTINGS.get("mode", "br_ranked"),
                "target_matches": int(br_engine.GAMEPLAY_SETTINGS.get("target_matches", 0) or 0),
                "completed_matches": int(getattr(bot_state, "total_matches", 0) or 0),
                "active_matches": sum(int(a.get("active_matches", 0) or 0) for a in bot_state.accounts.values()),
            })
        try:
            body = await request.json()
        except Exception:
            body = {}
        action = str(body.get("action") or "").strip().lower()
        if "mode" in body and body["mode"]:
            mk = str(body["mode"]).strip().lower()
            br_engine.update_gameplay_settings({"mode": mk})
            _persist_team_mode(mk)
        if "target_matches" in body:
            br_engine.update_gameplay_settings({"target_matches": int(body["target_matches"] or 0)})
        if action == "start":
            br_engine.update_gameplay_settings({"matches_running": True})
            for u in list(bot_state.accounts.keys()):
                bot_state.toggle_pause(u, False)
            bot_state.log("[MATCH] Match automation STARTED", "info")
        elif action == "stop":
            br_engine.update_gameplay_settings({"matches_running": False})
            bot_state.log("[MATCH] Match automation STOPPED", "info")
        return aiohttp.web.json_response({
            "ok": True,
            "running": bool(br_engine.GAMEPLAY_SETTINGS.get("matches_running", True)),
            "mode": br_engine.GAMEPLAY_SETTINGS.get("mode", "br_ranked"),
            "target_matches": int(br_engine.GAMEPLAY_SETTINGS.get("target_matches", 0) or 0),
            "completed_matches": int(getattr(bot_state, "total_matches", 0) or 0),
        })

    async def api_guest_generate(request: aiohttp.web.Request):
        body = await request.json()
        region = str(body.get("region") or "BD").upper()
        quantity = max(1, min(100, int(body.get("quantity") or 4)))
        prefix = str(body.get("name_prefix") or "AURA").strip() or "AURA"
        workers = max(1, min(10, int(body.get("workers") or 4)))
        res = await asyncio.to_thread(
            jxe_tools.generate_guests_batch_sync,
            region=region,
            quantity=quantity,
            name_prefix=prefix,
            workers=workers,
            active_mode=True,
            auto_join_guild=bool(body.get("auto_join_guild")),
            guild_id=str(body.get("guild_id") or "").strip(),
            claim_homer=bool(body.get("claim_homer")),
            equip_emote=bool(body.get("equip_emote")),
            friend_uid=str(body.get("friend_uid") or "").strip(),
        )
        if res.get("accounts"):
            raw_json = json.dumps({"region": region, "accounts": res["accounts"]}, separators=(",", ":")).encode("utf-8")
            b64 = base64.b64encode(gzip.compress(raw_json)).decode("ascii")
            res["bundle"] = f"AURA4:{b64}"
            bot_state.log(f"[GUEST GEN] Generated {len(res['accounts'])}/{quantity} {region} accounts", "info")
        return aiohttp.web.json_response(res)

    async def api_accounts_import(request: aiohttp.web.Request):
        body = await request.json()
        raw_text = str(body.get("raw") or body.get("bundle") or "")
        region = str(body.get("region") or "BD").upper()
        clan_id = str(body.get("clan_id") or body.get("guild_id") or "0000000000").strip()
        mode = str(body.get("mode") or br_engine.GAMEPLAY_SETTINGS.get("mode") or "br_ranked")
        try:
            accs = _decode_bundle_payload(raw_text, region)
        except Exception as e:
            return aiohttp.web.json_response({"ok": False, "error": str(e)}, status=400)
        if not accs:
            return aiohttp.web.json_response({"ok": False, "error": "No valid UID:PASSWORD accounts found"}, status=400)

        created_groups = []
        for idx in range(0, len(accs), 4):
            chunk = accs[idx:idx + 4]
            gid = f"{clan_id}_{int(time.time() * 100) % 100000}_{idx // 4 + 1}"
            reg_c = chunk[0].get("region") or region
            _spawn_team_accounts(chunk, reg_c, clan_id, gid, mode)
            created_groups.append(gid)
        bot_state.log(f"[IMPORT] Loaded {len(accs)} account(s) into {len(created_groups)} squad(s)", "info")
        return aiohttp.web.json_response({"ok": True, "imported": len(accs), "squads": created_groups})

    async def api_accounts_refresh_honor(request: aiohttp.web.Request):
        items = list(bot_state.accounts.items())
        sem = asyncio.Semaphore(4)
        scores: Dict[str, Any] = {}
        fetched = 0
        unavailable = 0

        async def _refresh_one(uid: str, acc: Dict[str, Any]):
            nonlocal fetched, unavailable
            async with sem:
                try:
                    await br_engine.refresh_account_profile(str(uid), force_honor=True)
                except Exception:
                    pass
            val = acc.get("honor_score")
            if isinstance(val, (int, float)) and 0 <= val <= 100:
                scores[str(uid)] = int(val)
                fetched += 1
            else:
                scores[str(uid)] = None
                unavailable += 1

        if items:
            await asyncio.gather(*(_refresh_one(str(uid), acc) for uid, acc in items))
        bot_state.log(
            f"[HONOR] Checked {len(items)} account(s) (fetched={fetched}, unavailable={unavailable})",
            "info",
        )
        return aiohttp.web.json_response({
            "ok": True,
            "refreshed": len(items),
            "fetched": fetched,
            "unavailable": unavailable,
            "scores": scores,
        })

    async def api_accounts_check_status(request: aiohttp.web.Request):
        uids = [str(a.get("uid") or k) for k, a in bot_state.accounts.items()][:24]
        results = []
        for u in uids:
            r = await asyncio.to_thread(jxe_tools.check_ban_status_sync, u)
            acc = bot_state.accounts.get(u)
            if acc and r.get("ok"):
                acc["ban_status"] = r.get("ban_status", "Not Banned")
                acc["is_banned"] = bool(r.get("is_banned", False))
            results.append(r)
        return aiohttp.web.json_response({"ok": True, "checked": len(results), "results": results})

    async def api_accounts_delete_low_honor(request: aiohttp.web.Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        threshold = int(body.get("min_honor") or 90)
        removed = []
        for uid in list(bot_state.accounts.keys()):
            acc = bot_state.accounts.get(uid) or {}
            sc = acc.get("honor_score")
            if isinstance(sc, (int, float)) and sc < threshold:
                removed.append(uid)
                if uid in bot_state.account_workers:
                    bot_state.account_workers[uid].cancel()
                    bot_state.account_workers.pop(uid, None)
                bot_state.accounts.pop(uid, None)
        return aiohttp.web.json_response({"ok": True, "removed": len(removed), "uids": removed})

    async def api_accounts_delete_all(request: aiohttp.web.Request):
        count = len(bot_state.accounts)
        for uid, task in list(bot_state.account_workers.items()):
            try:
                task.cancel()
            except Exception:
                pass
        bot_state.account_workers.clear()
        bot_state.accounts.clear()
        if os.path.exists(teams_dir):
            for fn in os.listdir(teams_dir):
                if fn.startswith("group_") and fn.endswith(".json"):
                    try:
                        os.remove(os.path.join(teams_dir, fn))
                    except Exception:
                        pass
        invalidate_teams_memo()
        return aiohttp.web.json_response({"ok": True, "removed": count})

    async def api_cache_clear(request: aiohttp.web.Request):
        try:
            br_engine.cache_invalidate_all() if hasattr(br_engine, "cache_invalidate_all") else None
        except Exception:
            pass
        return aiohttp.web.json_response({"ok": True, "message": "Token cache cleared"})

    async def api_tools_token(request: aiohttp.web.Request):
        body = await request.json()
        res = await asyncio.to_thread(
            jxe_tools.convert_token_or_jwt_sync,
            str(body.get("mode") or "guest_token"),
            uid=body.get("uid", ""),
            password=body.get("password", ""),
            access_token=body.get("access_token", ""),
            token=body.get("token", ""),
        )
        return aiohttp.web.json_response(res)

    async def api_tools_bancheck(request: aiohttp.web.Request):
        body = await request.json()
        res = await asyncio.to_thread(
            jxe_tools.check_ban_status_sync,
            str(body.get("uid") or "").strip(),
            region=str(body.get("region") or "BD").upper(),
        )
        return aiohttp.web.json_response(res)

    async def api_tools_clan_action(request: aiohttp.web.Request):
        body = await request.json()
        res = await asyncio.to_thread(
            jxe_tools.clan_action_sync,
            str(body.get("action") or "join"),
            str(body.get("clan_id") or "").strip(),
            uid=str(body.get("uid") or ""),
            password=str(body.get("password") or ""),
            access_token=str(body.get("access_token") or ""),
        )
        return aiohttp.web.json_response(res)

    async def api_tools_equip_skills(request: aiohttp.web.Request):
        body = await request.json()
        passives = body.get("passive_skills") or [706, 4806, 4106]
        res = await asyncio.to_thread(
            jxe_tools.equip_homer_sync,
            uid=str(body.get("uid") or ""),
            password=str(body.get("password") or ""),
            access_token=str(body.get("access_token") or ""),
            region=str(body.get("region") or ""),
            unlock_chars=bool(body.get("unlock_chars", True)),
            hero_id=int(body.get("hero_id") or 102000037),
            active_skill_id=int(body.get("active_skill_id") or 5506),
            passive_skills=[int(x) for x in passives],
        )
        return aiohttp.web.json_response(res)

    async def api_tools_equip_emotes(request: aiohttp.web.Request):
        body = await request.json()
        res = await asyncio.to_thread(
            jxe_tools.equip_emote_sync,
            uid=str(body.get("uid") or ""),
            password=str(body.get("password") or ""),
            access_token=str(body.get("access_token") or ""),
            region=str(body.get("region") or ""),
        )
        return aiohttp.web.json_response(res)

    async def api_settings_get(request: aiohttp.web.Request):
        return aiohttp.web.json_response({
            "ok": True,
            "settings": {**dict(_MAMUN_SETTINGS), "self_ping_enabled": bool(_SELF_PING_STATE.get("enabled", True))},
            "self_ping": get_self_ping_snapshot(local_port),
        })

    async def api_settings_upload(request: aiohttp.web.Request):
        body = await request.json()
        raw = str(body.get("content") or "")
        applied = []
        ping_changed = False
        for line in raw.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            kl = k.strip().lower()
            v = v.strip()
            if kl in _MAMUN_SETTINGS:
                if kl == "max_bots":
                    _MAMUN_SETTINGS[kl] = max(1, min(32, int(v)))
                elif kl == "keep_alive_interval_min":
                    _MAMUN_SETTINGS[kl] = max(1, min(60, int(v)))
                    ping_changed = True
                elif kl == "keep_alive_url":
                    _MAMUN_SETTINGS[kl] = _normalize_ping_url(v) if v else ""
                    ping_changed = True
                else:
                    _MAMUN_SETTINGS[kl] = v
                applied.append(k.strip())
            elif kl == "self_ping_enabled":
                _SELF_PING_STATE["enabled"] = v.lower() in ("1", "true", "yes", "on")
                ping_changed = True
                applied.append(k.strip())
        if ping_changed:
            ping_wake_event.set()
        return aiohttp.web.json_response({
            "ok": True,
            "applied": applied,
            "settings": dict(_MAMUN_SETTINGS),
            "self_ping": get_self_ping_snapshot(local_port),
        })

    async def api_settings_template(request: aiohttp.web.Request):
        lines = [
            "# JXE GLORY Runtime Configuration (file.mamun)",
            f"BRAND_NAME={_MAMUN_SETTINGS['brand_name']}",
            f"MAX_BOTS={_MAMUN_SETTINGS['max_bots']}",
            f"KEEP_ALIVE_URL={_MAMUN_SETTINGS['keep_alive_url']}",
            f"KEEP_ALIVE_INTERVAL_MIN={_MAMUN_SETTINGS['keep_alive_interval_min']}",
            f"SELF_PING_ENABLED={'true' if _SELF_PING_STATE.get('enabled', True) else 'false'}",
            f"AUTO_JOIN_CLAN_ID={_MAMUN_SETTINGS['auto_join_clan_id']}",
        ]
        return aiohttp.web.Response(
            text="\n".join(lines),
            headers={"Content-Disposition": 'attachment; filename="file.mamun"'},
            content_type="text/plain",
        )

    async def api_settings_reset(request: aiohttp.web.Request):
        _MAMUN_SETTINGS.update({
            "brand_name": "JXE GLORY",
            "max_bots": 32,
            "keep_alive_url": _ENV_KEEP_ALIVE,
            "keep_alive_interval_min": _ENV_PING_MIN,
            "auto_join_clan_id": "",
        })
        _SELF_PING_STATE["enabled"] = True
        ping_wake_event.set()
        return aiohttp.web.json_response({
            "ok": True,
            "settings": dict(_MAMUN_SETTINGS),
            "self_ping": get_self_ping_snapshot(local_port),
        })

    async def api_self_ping(request: aiohttp.web.Request):
        if request.method == "GET":
            return aiohttp.web.json_response({"ok": True, "self_ping": get_self_ping_snapshot(local_port)})
        try:
            body = await request.json()
        except Exception:
            body = {}
        action = str(body.get("action") or "").strip().lower()
        changed = False
        if "enabled" in body:
            _SELF_PING_STATE["enabled"] = bool(body["enabled"])
            changed = True
        if "keep_alive_url" in body or "url" in body:
            raw_u = str(body.get("keep_alive_url") if "keep_alive_url" in body else body.get("url") or "").strip()
            try:
                _MAMUN_SETTINGS["keep_alive_url"] = _normalize_ping_url(raw_u) if raw_u else ""
                changed = True
            except ValueError as e:
                return aiohttp.web.json_response({"ok": False, "error": str(e)}, status=400)
        if "interval_min" in body or "keep_alive_interval_min" in body:
            raw_m = body.get("interval_min") if "interval_min" in body else body.get("keep_alive_interval_min")
            try:
                _MAMUN_SETTINGS["keep_alive_interval_min"] = max(1, min(60, int(raw_m or 5)))
                changed = True
            except Exception:
                return aiohttp.web.json_response({"ok": False, "error": "Interval must be 1-60 minutes"}, status=400)
        if changed:
            ping_wake_event.set()
        ping_result = None
        if action == "ping_now":
            ping_result = await _perform_self_ping_once()
        if changed:
            bot_state.log(
                f"[SELF-PING] {'Enabled' if _SELF_PING_STATE['enabled'] else 'Disabled'} "
                f"({_resolve_ping_target(str(_MAMUN_SETTINGS.get('keep_alive_url') or ''), local_port)} every "
                f"{_MAMUN_SETTINGS['keep_alive_interval_min']}m)",
                "info",
            )
        return aiohttp.web.json_response({
            "ok": True,
            "ping_result": ping_result,
            "self_ping": get_self_ping_snapshot(local_port),
        })

    async def api_backup_export(request: aiohttp.web.Request):
        return aiohttp.web.json_response({
            "format": "aura_ffx_backup_v1",
            "exported_at": int(time.time()),
            "gameplay": dict(br_engine.GAMEPLAY_SETTINGS),
            "settings": dict(_MAMUN_SETTINGS),
            "teams": load_all_team_files(),
        })

    async def api_backup_import(request: aiohttp.web.Request):
        body = await request.json()
        gp = body.get("gameplay")
        if isinstance(gp, dict):
            br_engine.update_gameplay_settings(gp)
        teams = body.get("teams") or []
        restored = 0
        for t in teams:
            if not isinstance(t, dict) or not t.get("accounts"):
                continue
            gid = str(t.get("group_id") or f"restored_{restored+1}")
            _spawn_team_accounts(
                t["accounts"],
                str(t.get("region") or "BD").upper(),
                str(t.get("clan_id") or "0"),
                gid,
                str(t.get("game_mode") or br_engine.GAMEPLAY_SETTINGS.get("mode") or "br_ranked"),
            )
            restored += 1
        return aiohttp.web.json_response({"ok": True, "restored": restored})

    async def api_levelup_state(request: aiohttp.web.Request):
        teams = load_all_team_files()
        return aiohttp.web.json_response({
            "ok": True,
            "modes": [
                {"key": "br_ranked", "label": "BR Rank", "short": "BR Rank", "desc": "4-bot Battle Royale Ranked (mode=1, match_mode=1)"},
                {"key": "cs_rank", "label": "CS Rank", "short": "CS Rank", "desc": "4-bot Clash Squad Ranked (mode=6, match_mode=15, Lv.8+)"},
                {"key": "br_classic_squad", "label": "BR Classic", "short": "BR Classic", "desc": "4-bot Battle Royale Classic (mode=1, match_mode=0)"},
                {"key": "lone_wolf", "label": "Lone Wolf", "short": "Lone Wolf", "desc": "2-bot Lone Wolf Duo (mode=11, match_mode=43)"},
            ],
            "squads": teams,
        })

    async def api_levelup_mode(request: aiohttp.web.Request):
        body = await request.json()
        mode = str(body.get("mode") or "br_ranked").strip().lower()
        br_engine.update_gameplay_settings({"mode": mode})
        updated = _persist_team_mode(mode)
        return aiohttp.web.json_response({"ok": True, "mode": mode, "updated_squads": updated})

    async def api_start_guild_custom(request: aiohttp.web.Request):
        body = await request.json()
        raw_text = str(body.get("bundle") or body.get("accounts_code") or body.get("raw") or "").strip()
        region = str(body.get("region") or "BD").upper()
        clan_id = str(body.get("clan_id") or body.get("guild_id") or "0000000000").strip()
        mode = str(body.get("mode") or br_engine.GAMEPLAY_SETTINGS.get("mode") or "br_ranked")
        try:
            accs = _decode_bundle_payload(raw_text, region)
        except Exception as e:
            return aiohttp.web.json_response({"ok": False, "error": str(e)}, status=400)
        if not accs:
            return aiohttp.web.json_response({"ok": False, "error": "No valid accounts found"}, status=400)
        cnt_lim = max(1, min(len(accs), int(body.get("count") or len(accs))))
        selected = accs[:cnt_lim]
        created_groups = []
        for idx in range(0, len(selected), 4):
            chunk = selected[idx:idx + 4]
            gid = f"{clan_id}_{int(time.time() * 100) % 100000}_{idx // 4 + 1}"
            _spawn_team_accounts(chunk, chunk[0].get("region") or region, clan_id, gid, mode)
            created_groups.append(gid)
        return aiohttp.web.json_response({
            "ok": True,
            "count": len(selected),
            "region": region,
            "squads": created_groups,
        })

    routes = [
        ("GET", "/api/gameplay/settings", api_gameplay_settings),
        ("POST", "/api/gameplay/settings", api_gameplay_settings),
        ("GET", "/api/match/control", api_match_control),
        ("POST", "/api/match/control", api_match_control),
        ("POST", "/api/guest/generate", api_guest_generate),
        ("POST", "/api/accounts/import", api_accounts_import),
        ("POST", "/api/user/start_guild_custom", api_start_guild_custom),
        ("POST", "/api/accounts/refresh_honor", api_accounts_refresh_honor),
        ("POST", "/api/accounts/check_status", api_accounts_check_status),
        ("POST", "/api/accounts/delete_low_honor", api_accounts_delete_low_honor),
        ("POST", "/api/accounts/delete_all", api_accounts_delete_all),
        ("POST", "/api/cache/clear", api_cache_clear),
        ("POST", "/api/tools/token", api_tools_token),
        ("POST", "/api/tools/bancheck", api_tools_bancheck),
        ("POST", "/api/tools/clan_action", api_tools_clan_action),
        ("POST", "/api/tools/equip_skills", api_tools_equip_skills),
        ("POST", "/api/tools/equip_emotes", api_tools_equip_emotes),
        ("GET", "/api/settings", api_settings_get),
        ("POST", "/api/settings/upload", api_settings_upload),
        ("GET", "/api/settings/template", api_settings_template),
        ("POST", "/api/settings/reset", api_settings_reset),
        ("GET", "/api/self_ping", api_self_ping),
        ("POST", "/api/self_ping", api_self_ping),
        ("GET", "/api/backup/export", api_backup_export),
        ("POST", "/api/backup/import", api_backup_import),
        ("GET", "/api/levelup/state", api_levelup_state),
        ("POST", "/api/levelup/mode", api_levelup_mode),
    ]
    for method, path, handler in routes:
        app.router.add_route(method, path, handler)
