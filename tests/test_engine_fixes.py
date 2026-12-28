import asyncio
import os
import struct
import sys
import types
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def _install_optional_stubs():
    """Stub optional third-party packages absent in lightweight container python."""
    if "httpx" not in sys.modules:
        httpx_mod = types.ModuleType("httpx")

        class _DummyAsyncClient:
            def __init__(self, *a, **kw):
                pass

            async def post(self, *a, **kw):
                raise RuntimeError("stubbed")

            async def get(self, *a, **kw):
                raise RuntimeError("stubbed")

        httpx_mod.AsyncClient = _DummyAsyncClient
        httpx_mod.Timeout = lambda *a, **kw: None
        httpx_mod.Limits = lambda *a, **kw: None
        sys.modules["httpx"] = httpx_mod

    if "requests" not in sys.modules:
        req_mod = types.ModuleType("requests")
        req_mod.Session = lambda *a, **kw: None
        sys.modules["requests"] = req_mod

    if "google_play_scraper" not in sys.modules:
        gps_mod = types.ModuleType("google_play_scraper")
        gps_mod.app = lambda *a, **kw: {"version": "1.135.3"}
        sys.modules["google_play_scraper"] = gps_mod

    if "Crypto" not in sys.modules:
        crypto_mod = types.ModuleType("Crypto")
        cipher_mod = types.ModuleType("Crypto.Cipher")
        aes_mod = types.ModuleType("Crypto.Cipher.AES")

        class _DummyAES:
            MODE_CBC = 2
            block_size = 16

            @staticmethod
            def new(key, mode, iv=None):
                class _C:
                    def encrypt(self, b):
                        return b

                    def decrypt(self, b):
                        return b

                return _C()

        aes_mod.MODE_CBC = 2
        aes_mod.block_size = 16
        aes_mod.new = _DummyAES.new
        cipher_mod.AES = _DummyAES
        pad_mod = types.ModuleType("Crypto.Util.Padding")
        pad_mod.pad = lambda b, bs: b + b"\x00" * ((bs - (len(b) % bs)) % bs)
        pad_mod.unpad = lambda b, bs: b
        util_mod = types.ModuleType("Crypto.Util")
        util_mod.Padding = pad_mod
        crypto_mod.Cipher = cipher_mod
        crypto_mod.Util = util_mod
        sys.modules["Crypto"] = crypto_mod
        sys.modules["Crypto.Cipher"] = cipher_mod
        sys.modules["Crypto.Cipher.AES"] = aes_mod
        sys.modules["Crypto.Util"] = util_mod
        sys.modules["Crypto.Util.Padding"] = pad_mod

    if "protobuf_decoder" not in sys.modules:
        pd_pkg = types.ModuleType("protobuf_decoder")
        pd_mod = types.ModuleType("protobuf_decoder.protobuf_decoder")

        class _DummyParser:
            def parse(self, *a, **kw):
                return types.SimpleNamespace(results=[])

        pd_mod.Parser = _DummyParser
        pd_pkg.protobuf_decoder = pd_mod
        sys.modules["protobuf_decoder"] = pd_pkg
        sys.modules["protobuf_decoder.protobuf_decoder"] = pd_mod

    if "google" not in sys.modules:
        g_mod = types.ModuleType("google")
        gp_mod = types.ModuleType("google.protobuf")
        for sub in (
            "descriptor",
            "descriptor_pool",
            "runtime_version",
            "symbol_database",
            "internal",
            "internal.builder",
            "message",
            "reflection",
        ):
            m = types.ModuleType(f"google.protobuf.{sub}")
            if sub == "runtime_version":
                m.ValidateProtobufRuntimeVersion = lambda *a, **kw: None
                m.Domain = types.SimpleNamespace(PUBLIC=0)
            elif sub == "descriptor_pool":
                m.Default = lambda: types.SimpleNamespace(AddSerializedFile=lambda *a, **kw: None)
            elif sub == "symbol_database":
                m.Default = lambda: types.SimpleNamespace(RegisterMessage=lambda *a, **kw: None)
            elif sub == "internal.builder":
                m.BuildMessageAndEnumDescriptors = lambda *a, **kw: None
                m.BuildTopDescriptorsAndMessages = lambda *a, **kw: None
            sys.modules[f"google.protobuf.{sub}"] = m
        g_mod.protobuf = gp_mod
        sys.modules["google"] = g_mod
        sys.modules["google.protobuf"] = gp_mod

    for pb_name in ("JXETeam_pb2", "JXEFF_pb2", "thunderFF_pb2", "reqClan_pb2", "StartMatch_pb2"):
        if pb_name not in sys.modules:
            sys.modules[pb_name] = types.ModuleType(pb_name)

    if "aiohttp" not in sys.modules:
        ah_mod = types.ModuleType("aiohttp")
        ah_web = types.ModuleType("aiohttp.web")

        class _DummyApp:
            def __init__(self):
                self.on_startup = []
                self.on_cleanup = []
                self.router = types.SimpleNamespace(add_route=lambda *a, **kw: None)

        ah_web.Application = _DummyApp
        ah_web.Request = object
        ah_web.json_response = lambda data, status=200: {"status": status, "data": data}
        ah_web.Response = lambda **kw: kw
        ah_mod.web = ah_web
        sys.modules["aiohttp"] = ah_mod
        sys.modules["aiohttp.web"] = ah_web


_install_optional_stubs()

import br_engine  # noqa: E402
import jxe_tools  # noqa: E402
import app_extensions  # noqa: E402


def _capture_create_proto(monkey_out):
    def _wrap(fields):
        monkey_out.append(fields)
        return b"\x08\x01"

    return _wrap


class EngineFixesTests(unittest.TestCase):
    def test_br_zone_follow_enabled_by_default(self):
        self.assertTrue(br_engine.GAMEPLAY_SETTINGS["br_zone_follow"])
        self.assertTrue(br_engine.GAMEPLAY_SETTINGS["cs_zone_follow"])

    def test_mode_params_and_group_switch_resets_flags(self):
        self.assertEqual(br_engine.get_mode_params("cs_rank")["mode"], 6)
        self.assertEqual(br_engine.get_mode_params("cs_rank")["match_mode"], 15)
        self.assertEqual(br_engine.get_mode_params("br_classic_squad")["mode"], 1)
        self.assertEqual(br_engine.get_mode_params("br_classic_squad")["match_mode"], 0)
        self.assertEqual(br_engine.get_mode_params("br_solo")["match_mode"], 0)
        self.assertEqual(br_engine.get_mode_params("lone_wolf")["mode"], 11)

        ts = br_engine._get_team_state("test_mode_grp")
        ts["classic_solo_fallback"] = True
        ts["queue_err_code"] = 57
        ts["queue_err_retries"] = 2
        br_engine.set_group_game_mode("test_mode_grp", "cs_rank")
        self.assertEqual(ts["game_mode"], "cs_rank")
        self.assertFalse(ts["classic_solo_fallback"])
        self.assertIsNone(ts["queue_err_code"])
        self.assertEqual(ts["queue_err_retries"], 0)

    def test_start_match_team_omits_zero_match_mode_fields_for_classic(self):
        orig_cp = br_engine.create_proto
        orig_pkt = br_engine.create_packet
        captured = []
        try:
            br_engine.create_proto = _capture_create_proto(captured)
            br_engine.create_packet = lambda hx, cmd, k, iv: hx
            br_engine.start_match_team(123456, b"0" * 16, b"0" * 16, region="BD", mode=1, match_mode=0)
            br_engine.start_match_team(123456, b"0" * 16, b"0" * 16, region="BD", mode=6, match_mode=15)
        finally:
            br_engine.create_proto = orig_cp
            br_engine.create_packet = orig_pkt

        classic_inner = captured[0][2]
        self.assertEqual(classic_inner[3], 1)
        self.assertEqual(classic_inner[8], 0)
        self.assertEqual(classic_inner[13], 0)
        self.assertEqual(classic_inner[14], 0)

        cs_inner = captured[1][2]
        self.assertEqual(cs_inner[3], 6)
        self.assertEqual(cs_inner[8], 15)
        self.assertEqual(cs_inner[13], 15)
        self.assertEqual(cs_inner[14], 15)

    def test_patch_start_match_bytes_patches_mode_match_mode_and_map(self):
        raw = bytes.fromhex(br_engine.BR_HEX)
        for mkey, cfg in br_engine.GAME_MODE_CONFIG.items():
            patched = br_engine._patch_start_match_bytes(
                raw, mode=cfg["mode"], match_mode=cfg["match_mode"], map_id=cfg["map_id"]
            )
            top = dict((fn, (wt, val)) for fn, wt, val in br_engine._pb_split_tlv(patched))
            self.assertIn(2, top)
            sub = dict((fn, (wt, val)) for fn, wt, val in br_engine._pb_split_tlv(top[2][1]))
            self.assertEqual(sub[1][1], bytes([cfg["mode"]]), mkey)
            self.assertEqual(sub[2][1], cfg["match_mode"], mkey)
            self.assertEqual(sub[8][1], cfg["map_id"], mkey)

    def test_handle_team_invite_captures_err_57_and_24(self):
        async def _run():
            for code in (57, 24):
                ts = br_engine._new_team_state()
                ts["leader_uid"] = "111"
                ts["queue_err_event"] = asyncio.Event()
                body = br_engine._pb_join_tlv([(1, 0, 9), (3, 0, code)])
                hex_pkt = "0518" + f"{code:02x}" + "0000" + body.hex()
                await br_engine._handle_team_invite(
                    hex_pkt,
                    len(bytes.fromhex(hex_pkt)),
                    "111",
                    {"account_id": 111, "region": "BD"},
                    b"0" * 16,
                    b"0" * 16,
                    None,
                    ts=ts,
                )
                self.assertEqual(ts["queue_err_code"], code)
                self.assertTrue(ts["queue_err_event"].is_set())

        asyncio.run(_run())

    def test_udp_decode_and_movestate_accept_flags16_and_prefixed_ob56_frames(self):
        key = b"\x2a" * 16
        mask = "01234"
        ru, nr = br_engine._sync_layouts_from_mask(mask)
        k = key[0]
        v80 = (k << 8 | k) & 65535

        # Build OB56-style cmd=20038 with flags=16 and 4-byte prefix + compact (5<<24)|slot payload
        compact = (
            br_engine._sync_uleb_encode((5 << 24) | 3)
            + br_engine._sync_zigzag_encode(1250)
            + br_engine._sync_zigzag_encode(420)
            + br_engine._sync_zigzag_encode(-840)
            + br_engine._sync_zigzag_encode(0) * 8
            + br_engine._sync_uleb_encode(0)
            + br_engine._sync_uleb_encode(0)
        )
        prefixed_payload = b"\x11\xc1\x9f\xf7" + compact
        hdr = br_engine._sync_encode_header(nr, 0, 20038, None, 16, len(prefixed_payload), k, v80)
        pkt = bytearray([104, 0]) + hdr + prefixed_payload
        pkt[1] = br_engine._sync_crc7_buff(0, memoryview(pkt)[2:]) & 127

        frame = br_engine._sync_decode_packet(bytes(pkt), key, mask, needed_cmds=br_engine._UDP_NEEDED_CMDS)
        self.assertIsNotNone(frame)
        self.assertEqual(frame["cmd"], 20038)
        self.assertEqual(frame["flags"], 16)
        self.assertEqual(frame["content"], prefixed_payload)

        ms = br_engine.MoveState()
        ms.on_server_frame(frame)
        self.assertEqual(ms.slot, 3)
        self.assertEqual(ms.server_pos, (1250.0, 420.0, -840.0))
        self.assertEqual(ms.server_update_seq, 1)

        # Also test cmd=20001 with 4-byte prefix + classic 0x00 0x02 payload (not dropped)
        classic_varints = (
            bytes([0, 2, 3])
            + br_engine._sync_zigzag_encode(2000)
            + br_engine._sync_zigzag_encode(100)
            + br_engine._sync_zigzag_encode(3000)
            + b"\x00" * 10
        )
        pkt2_body = b"\xaa\xbb\xcc\xdd" + classic_varints
        hdr2 = br_engine._sync_encode_header(nr, 0, 20001, None, 0, len(pkt2_body), k, v80)
        pkt2 = bytearray([104, 0]) + hdr2 + pkt2_body
        pkt2[1] = br_engine._sync_crc7_buff(0, memoryview(pkt2)[2:]) & 127
        frame2 = br_engine._sync_decode_packet(bytes(pkt2), key, mask, needed_cmds=br_engine._UDP_NEEDED_CMDS)
        self.assertGreater(len(frame2["content"]), 16)
        ms.on_server_frame(frame2)
        self.assertEqual(ms.server_pos, (2000.0, 100.0, 3000.0))
        self.assertEqual(ms.server_update_seq, 2)

    def test_zone_frame_multi_format_and_cmd_1267(self):
        self.assertIn(1267, br_engine._UDP_NEEDED_CMDS)
        ms = br_engine.MoveState()

        # Protobuf fixed32 floats for x, z, radius inside submessage
        sub_pb = (
            br_engine._pb_join_tlv([
                (1, 5, struct.pack("<f", 1450.5)),
                (2, 5, struct.pack("<f", -920.25)),
                (3, 5, struct.pack("<f", 650.0)),
            ])
        )
        outer_pb = br_engine._pb_join_tlv([(1, 2, sub_pb)])
        ms.on_server_frame({"cmd": 1267, "kind": "RUDP", "orderId": 7, "flags": 0, "content": outer_pb})
        self.assertIsNotNone(ms.safe_zone)
        self.assertAlmostEqual(ms.safe_zone[0], 1450.5, places=2)
        self.assertAlmostEqual(ms.safe_zone[1], -920.25, places=2)
        self.assertAlmostEqual(ms.safe_zone[2], 650.0, places=2)

        # Packed <ffff float tuple with 4-byte prefix
        ms2 = br_engine.MoveState()
        packed = b"\x01\x00\x00\x00" + struct.pack("<ffff", -300.0, 50.0, 800.0, 410.0)
        ms2._on_zone_frame(packed, cmd=411)
        self.assertIsNotNone(ms2.safe_zone)
        self.assertAlmostEqual(ms2.safe_zone[0], -300.0, places=2)
        self.assertAlmostEqual(ms2.safe_zone[1], 800.0, places=2)
        self.assertAlmostEqual(ms2.safe_zone[2], 410.0, places=2)

    def test_reliable_rudp_command_encoding_and_obstacle_detour(self):
        key = b"\x33" * 16
        mask = "01234"
        ms = br_engine.MoveState()
        oid = ms.next_rudp_order()
        body = br_engine._sync_uleb_encode(5506) + br_engine._sync_uleb_encode(2)
        pkt = br_engine._sync_build_rudp_cmd(key, mask, 248, body, order_id=oid, reliable=True)
        decoded = br_engine._sync_decode_packet(pkt, key, mask)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded["kind"], "RUDP")
        self.assertEqual(decoded["cmd"], 248)
        self.assertEqual(decoded["orderId"], oid)
        self.assertEqual(decoded["content"], body)

        # Simulate bot dead-reckoning past a wall while server_pos remains stuck
        pos = [500.0, 0.0, 500.0]
        prev_srv = (100.0, 100.0)
        res = br_engine.compute_obstacle_detour(
            pos, (102.0, 0.0, 103.0), prev_srv, heading=0.5, stall_ticks=2, detour_until=0.0, now=10.0, moving=True
        )
        # Snap back to true server pos when drift > 120, trigger detour on 3rd stalled server tick
        self.assertEqual(res["pos"], [102.0, 0.0, 103.0])
        self.assertTrue(res["triggered"])
        self.assertTrue(res["jump"])
        self.assertAlmostEqual(abs(res["heading"] - 0.5), 1.35, places=4)
        self.assertGreater(res["detour_until"], 11.0)

    def test_jxe_tools_loads_successfully(self):
        self.assertTrue(callable(jxe_tools.equip_homer_sync))
        self.assertTrue(callable(jxe_tools.equip_emote_sync))

    def test_app_extensions_self_ping_url_resolution_and_routes(self):
        self.assertEqual(app_extensions._normalize_ping_url("https://my-app.onrender.com/api/ping/"), "https://my-app.onrender.com")
        self.assertEqual(app_extensions._normalize_ping_url(""), "")
        with self.assertRaises(ValueError):
            app_extensions._normalize_ping_url("ftp://invalid.host")

        self.assertEqual(app_extensions._resolve_ping_target("", local_port=8080), "http://127.0.0.1:8080/api/ping")
        self.assertEqual(
            app_extensions._resolve_ping_target("https://demo.onrender.com/"),
            "https://demo.onrender.com/api/ping",
        )

        added_routes = []
        dummy_app = types.SimpleNamespace(
            on_startup=[],
            on_cleanup=[],
            router=types.SimpleNamespace(add_route=lambda m, p, h: added_routes.append((m, p))),
        )
        dummy_bot_state = types.SimpleNamespace(log=lambda *a, **kw: None, accounts={}, account_workers={})
        app_extensions.register_aura_routes(
            dummy_app,
            {"bot_state": dummy_bot_state, "load_all_team_files": lambda: [], "TEAMS_DIR": "/tmp", "WEB_PORT": 3000},
        )
        self.assertIn(("GET", "/api/self_ping"), added_routes)
        self.assertIn(("POST", "/api/self_ping"), added_routes)
        self.assertEqual(len(dummy_app.on_startup), 1)
        self.assertEqual(len(dummy_app.on_cleanup), 1)

        snap = app_extensions.get_self_ping_snapshot(3000)
        self.assertTrue(snap["enabled"])
        self.assertTrue(snap["effective_url"].endswith("/api/ping"))

    def test_jxe_br_start_match_preserves_mode_and_match_mode(self):
        orig_cp = br_engine.create_proto
        orig_pkt = br_engine.create_packet
        captured = []
        try:
            br_engine.create_proto = _capture_create_proto(captured)
            br_engine.create_packet = lambda hx, cmd, k, iv: hx
            br_engine.jxe_br_start_match(123456, b"0" * 16, b"0" * 16, region="BD", mode=1, match_mode=0)
            br_engine.jxe_br_start_match(123456, b"0" * 16, b"0" * 16, region="BD", mode=6, match_mode=15)
        finally:
            br_engine.create_proto = orig_cp
            br_engine.create_packet = orig_pkt

        classic_inner = captured[0][2]
        self.assertEqual(classic_inner[3], 1)
        self.assertEqual(classic_inner[8], 0)
        self.assertEqual(classic_inner[13], 0)
        self.assertEqual(classic_inner[14], 0)

        cs_inner = captured[1][2]
        self.assertEqual(cs_inner[3], 6)
        self.assertEqual(cs_inner[8], 15)
        self.assertEqual(cs_inner[13], 15)
        self.assertEqual(cs_inner[14], 15)

    def test_set_group_game_mode_marks_mode_dirty(self):
        gid = "test_dirty_switch_grp"
        ts = br_engine._get_team_state(gid)
        ts["game_mode"] = "br_ranked"
        ts["mode_dirty"] = False
        br_engine.set_group_game_mode(gid, "br_classic_squad")
        self.assertEqual(ts["game_mode"], "br_classic_squad")
        self.assertTrue(ts["mode_dirty"])

    def test_extract_friend_request_uids(self):
        nested = br_engine._pb_join_tlv([(1, 0, 9988776655)])
        body = br_engine._pb_join_tlv([(5, 0, 1234567890), (2, 2, nested), (5, 0, 5555555555)])
        framed = bytes([0x06, 0x00, 0x00, 0x00, len(body)]) + body
        uids = br_engine._extract_friend_request_uids(framed, own_id="5555555555")
        self.assertIn("1234567890", uids)
        self.assertIn("9988776655", uids)
        self.assertNotIn("5555555555", uids)

    def test_extract_credit_score_from_pb(self):
        f11 = br_engine._pb_join_tlv([(1, 0, 94), (4, 0, 1730000000)])
        pb1 = br_engine._pb_join_tlv([(11, 2, f11)])
        self.assertEqual(br_engine._extract_credit_score_from_pb(pb1), 94)

        f12 = br_engine._pb_join_tlv([(1, 0, 82), (4, 0, 1730000000), (5, 0, 1730600000)])
        pb2 = br_engine._pb_join_tlv([(12, 2, f12)])
        self.assertEqual(br_engine._extract_credit_score_from_pb(pb2), 82)

        empty_pb = br_engine._pb_join_tlv([(1, 0, 12345)])
        self.assertIsNone(br_engine._extract_credit_score_from_pb(empty_pb))

        res = jxe_tools.check_honor_score_sync("123", "abc", "BD")
        self.assertFalse(res["ok"])
        self.assertIsNone(res["honor_score"])

        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad
        enc_f11 = br_engine._pb_join_tlv([(1, 0, 88), (4, 0, 1730000000)])
        enc_pb = br_engine._pb_join_tlv([(11, 2, enc_f11)])
        ciphertext = AES.new(br_engine.AES_KEY, AES.MODE_CBC, br_engine.AES_IV).encrypt(pad(enc_pb, AES.block_size))
        self.assertEqual(br_engine._extract_credit_score_from_pb(ciphertext), 88)

    def test_queue_retry_backoff_and_reset(self):
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 1, base=3.0, max_delay=30.0), 3.0)
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 2, base=3.0, max_delay=30.0), 6.0)
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 3, base=3.0, max_delay=30.0), 12.0)
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 4, base=3.0, max_delay=30.0), 24.0)
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 5, base=3.0, max_delay=30.0), 30.0)
        self.assertEqual(br_engine.compute_queue_retry_delay(24, 20, base=3.0, max_delay=30.0), 30.0)

        gid = "test_backoff_reset_grp"
        ts = br_engine._get_team_state(gid)
        ts["game_mode"] = "lone_wolf"
        ts["queue_err_backoff_count"] = 7
        br_engine.set_group_game_mode(gid, "br_classic_squad")
        self.assertEqual(ts["queue_err_backoff_count"], 0)
        ts["queue_err_backoff_count"] = 5
        ts["classic_solo_fallback"] = True
        ts["last_rx_err"] = "03:10"
        br_engine.reset_team_search_state(gid)
        self.assertEqual(ts["queue_err_backoff_count"], 0)
        self.assertFalse(ts["classic_solo_fallback"])
        self.assertEqual(ts["last_rx_err"], "")

    def test_leader_rotation_prefers_healthy_account(self):
        async def _run():
            ts = br_engine._new_team_state()
            ts["known_uids"] = {"19552140463", "19552151072"}
            ts["fixed_leader"] = "19552140463"
            ts["leader_uid"] = "19552140463"
            ts["create_fail_counts"] = {"19552140463": 0, "19552151072": 2}
            await br_engine._trigger_squad_restart(ts, "timeout", rotate_leader=True)
            self.assertEqual(ts["fixed_leader"], "19552140463")

            ts["create_fail_counts"] = {"19552140463": 0, "19552151072": 0}
            await br_engine._trigger_squad_restart(ts, "timeout", rotate_leader=True)
            self.assertEqual(ts["fixed_leader"], "19552151072")

        asyncio.run(_run())

    def test_create_team_classic_sets_f11_zero(self):
        orig_cp = br_engine.create_proto
        orig_pkt = br_engine.create_packet
        captured = []
        try:
            br_engine.create_proto = _capture_create_proto(captured)
            br_engine.create_packet = lambda hx, cmd, k, iv: hx
            br_engine.create_team(b"0" * 16, b"0" * 16, region="BD", mode=1, match_mode=0)
            br_engine.create_team(b"0" * 16, b"0" * 16, region="BD", mode=1, match_mode=1)
            br_engine.create_team(b"0" * 16, b"0" * 16, region="BD", mode=6, match_mode=15)
        finally:
            br_engine.create_proto = orig_cp
            br_engine.create_packet = orig_pkt

        self.assertEqual(captured[0][2][11], 0)
        self.assertEqual(captured[0][2][13], 0)
        self.assertEqual(captured[1][2][11], 1)
        self.assertEqual(captured[1][2][13], 1)
        self.assertEqual(captured[2][2][11], 1)
        self.assertEqual(captured[2][2][13], 15)

        # Ensure create_proto really encodes zero varint fields on wire
        wire = br_engine.create_proto({1: 1, 2: {3: 1, 11: 0, 13: 0}})
        top = dict((fn, val) for fn, _, val in br_engine._pb_split_tlv(wire))
        inner = dict((fn, val) for fn, _, val in br_engine._pb_split_tlv(top[2]))
        self.assertEqual(inner[11], 0)
        self.assertEqual(inner[13], 0)

    def test_movestate_slot_confirmation_and_rudp_144_250_582_823(self):
        for cid in (144, 250, 582, 823):
            self.assertIn(cid, br_engine._UDP_NEEDED_CMDS)
        ms = br_engine.MoveState()
        self.assertFalse(ms.slot_confirmed)
        self.assertFalse(ms.server_pos_confirmed)

        # Before confirmation, even non-zero slot (e.g. 27) is accepted as own state
        force_body = (
            br_engine._sync_uleb_encode((5 << 24) | 27)
            + br_engine._sync_zigzag_encode(800)
            + br_engine._sync_zigzag_encode(120)
            + br_engine._sync_zigzag_encode(-600)
            + br_engine._sync_zigzag_encode(0) * 8
            + br_engine._sync_uleb_encode(0)
            + br_engine._sync_uleb_encode(0)
        )
        ms.on_server_frame({"cmd": 144, "kind": "RUDP", "orderId": 1, "flags": 0, "content": force_body})
        self.assertTrue(ms.slot_confirmed)
        self.assertTrue(ms.server_pos_confirmed)
        self.assertEqual(ms.slot, 27)
        self.assertEqual(ms.server_pos, (800.0, 120.0, -600.0))

        # Once confirmed, another slot (0) goes into enemies, never overwrites own pos
        other_body = (
            br_engine._sync_uleb_encode((5 << 24) | 0)
            + br_engine._sync_zigzag_encode(10)
            + br_engine._sync_zigzag_encode(20)
            + br_engine._sync_zigzag_encode(30)
            + br_engine._sync_zigzag_encode(0) * 8
        )
        ms.on_server_frame({"cmd": 20001, "kind": "nonRUDP", "orderId": None, "flags": 0, "content": other_body})
        self.assertEqual(ms.slot, 27)
        self.assertIn(0, ms.enemies)

        # Skyfall #582 updates physx_state, #250 updates skill sync, #823 records failure
        ms.on_server_frame({"cmd": 582, "kind": "RUDP", "orderId": 2, "flags": 0, "content": b""})
        self.assertEqual(ms.server_physx_state, 2)
        ms.on_server_frame({"cmd": 250, "kind": "RUDP", "orderId": 3, "flags": 0, "content": b""})
        self.assertGreater(ms.last_skill_sync_at, 0.0)
        ms.on_server_frame({"cmd": 823, "kind": "RUDP", "orderId": 4, "flags": 0, "content": b"\x08\x02"})
        self.assertEqual(ms.last_skill_fail, "0802")
        diag = ms.diagnostics()
        self.assertIn("ok=True", diag)
        self.assertIn("skillFail=0802", diag)

    def test_equip_homer_sync_does_not_fabricate_success(self):
        res = jxe_tools.equip_homer_sync(uid="123456", password="secret", region="BD")
        self.assertFalse(res["ok"])
        self.assertFalse(res["equip"]["verified"])


if __name__ == "__main__":
    unittest.main()
