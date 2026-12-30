import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp.registry import McpRegistry
from mcp.security_tools import register_security_tools
from mcp.vision_tools import register_vision_tools
from security.guard import SecurityGuard
from state_machine import BridgeState, StateMachine


class TestCore(unittest.TestCase):
    def test_state_machine_sleep_flow(self) -> None:
        sm = StateMachine(silence_timeout_seconds=10.0)
        self.assertEqual(sm.state, BridgeState.STANDBY)
        sm.wake_up()
        self.assertEqual(sm.state, BridgeState.ACTIVE_LISTEN)
        sm.on_tts_start()
        self.assertEqual(sm.state, BridgeState.ACTIVE_SPEAKING)
        sm.request_sleep_after_tts()
        self.assertEqual(sm.on_tts_stop(), BridgeState.STANDBY)

    def test_security_guard_paths_and_commands(self) -> None:
        guard = SecurityGuard()
        home_sub = guard.check_path("~")
        self.assertEqual(home_sub, Path.home().resolve())
        with self.assertRaises(PermissionError):
            guard.check_path("/etc/passwd")
        with self.assertRaises(PermissionError):
            guard.check_shell_command("rm -rf /tmp/test", confirmed=False)
        guard.check_shell_command("rm -rf /tmp/test", confirmed=True)

    def test_mcp_registry_and_decode_helper(self) -> None:
        reg = McpRegistry()
        guard = SecurityGuard()
        register_security_tools(reg, guard)

        res_init = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        self.assertEqual(res_init["result"]["serverInfo"]["name"], "xiaozhi-linux-cardputer")

        res_dec = asyncio.run(
            reg.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "decode_helper", "arguments": {"data": "emhpbGx5", "mode": "base64"}},
                }
            )
        )
        payload = json.loads(res_dec["result"]["content"][0]["text"])
        self.assertEqual(payload["base64"], "zhilly")

    def test_exif_read_and_strip(self) -> None:
        from PIL import Image, PngImagePlugin

        reg = McpRegistry()
        register_vision_tools(reg, guard=None)

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "test.png"
            clean_path = Path(tmp) / "test_clean.png"
            meta = PngImagePlugin.PngInfo()
            meta.add_text("Comment", "gizli test mesaji")
            Image.new("RGB", (32, 32), (10, 20, 30)).save(img_path, pnginfo=meta)

            res = asyncio.run(
                reg.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "read_exif", "arguments": {"path": str(img_path)}},
                    }
                )
            )
            data = json.loads(res["result"]["content"][0]["text"])
            self.assertEqual(data["hidden_messages"]["info.Comment"], "gizli test mesaji")
            self.assertTrue(any("mesaj" in w for w in data["warnings"]))

            asyncio.run(
                reg.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {"name": "strip_exif", "arguments": {"path": str(img_path), "output_path": str(clean_path)}},
                    }
                )
            )
            res_clean = asyncio.run(
                reg.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "read_exif", "arguments": {"path": str(clean_path)}},
                    }
                )
            )
            data_clean = json.loads(res_clean["result"]["content"][0]["text"])
            self.assertEqual(data_clean["hidden_messages"], {})

    def test_mesh_hmac_and_loopback(self):
        from mesh.node_config import NodeConfig
        from mesh.service import MeshPeer, MeshService, sign_payload, verify_payload

        signed = sign_payload({"type": "DISCOVER", "node_id": "abc"}, "secret123")
        self.assertTrue(verify_payload(signed, "secret123"))
        self.assertFalse(verify_payload(signed, "wrong-key"))

        async def _run():
            received = []

            async def on_say(sender, text):
                received.append((sender, text))

            async def on_tool(tool_name, args):
                return f"ran:{tool_name}:{args.get('action', '')}"

            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                remote_file = tmp_dir / "belge.txt"
                remote_file.write_text("merhaba dunya", encoding="utf-8")
                pull_dir = tmp_dir / "received"

                cfg_a = NodeConfig(node_id="nodea", name="Laptop", mesh_key="k1", udp_port=0, tcp_port=0)
                cfg_b = NodeConfig(node_id="nodeb", name="Desktop", mesh_key="k1", udp_port=0, tcp_port=0)
                progress_events = []
                svc_a = MeshService(cfg_a, on_transfer_progress=lambda pct, lbl: progress_events.append((pct, lbl)))
                svc_b = MeshService(cfg_b, on_say=on_say, on_tool=on_tool)
                await svc_a.start()
                await svc_b.start()
                try:
                    svc_a._peers["nodeb"] = MeshPeer(
                        node_id="nodeb",
                        name="Desktop",
                        ip="127.0.0.1",
                        tcp_port=svc_b._actual_tcp_port,
                        status="standby",
                    )
                    res_say = await svc_a.send_say("Desktop", "merhaba")
                    self.assertTrue(res_say.get("ok"))
                    self.assertEqual(received, [("Laptop", "merhaba")])

                    res_ask = await svc_a.ask_peer("Desktop", "durum")
                    self.assertTrue(res_ask.get("ok"))
                    self.assertIn("Desktop", res_ask.get("answer", ""))

                    res_pull = await svc_a.pull_file("Desktop", str(remote_file), dest_dir=pull_dir)
                    self.assertTrue(res_pull.get("ok"))
                    pulled = Path(res_pull["path"])
                    self.assertEqual(pulled.read_text(encoding="utf-8"), "merhaba dunya")
                    self.assertTrue(any(pct == 100 for pct, _ in progress_events))

                    res_tool = await svc_a.exec_peer_tool("Desktop", "file_ops", {"action": "delete"})
                    self.assertTrue(res_tool.get("ok"))
                    self.assertEqual(res_tool.get("output"), "ran:file_ops:delete")

                    res_loop = await svc_a.exec_peer_tool("Desktop", "mesh_say", {})
                    self.assertFalse(res_loop.get("ok"))
                finally:
                    await svc_a.stop()
                    await svc_b.stop()

        asyncio.run(_run())

    def test_pw_cat_raw_detection(self):
        from unittest.mock import patch
        from audio.pipewire_io import _pw_cat_supports_raw

        class _Res:
            def __init__(self, stdout):
                self.stdout = stdout
                self.stderr = ""

        _pw_cat_supports_raw.cache_clear()
        with patch("audio.pipewire_io.subprocess.run", return_value=_Res("  --raw  Raw PCM\n")):
            self.assertTrue(_pw_cat_supports_raw())

        _pw_cat_supports_raw.cache_clear()
        with patch("audio.pipewire_io.subprocess.run", return_value=_Res("  --rate  --format\n")):
            self.assertFalse(_pw_cat_supports_raw())
        _pw_cat_supports_raw.cache_clear()

    def test_identify_song_playerctl(self):
        from unittest.mock import AsyncMock, patch
        from mcp.desktop_tools import register_desktop_tools
        from mcp.job_manager import JobManager

        reg = McpRegistry()
        register_desktop_tools(reg, JobManager())

        async def fake_run(cmd):
            if "status" in cmd:
                return "Playing"
            return "Daft Punk|||Instant Crush|||Random Access Memories"

        with patch("mcp.desktop_tools.shutil.which", return_value="/usr/bin/playerctl"), patch(
            "mcp.desktop_tools._run", new=AsyncMock(side_effect=fake_run)
        ):
            res = asyncio.run(
                reg.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 9,
                        "method": "tools/call",
                        "params": {"name": "identify_song", "arguments": {}},
                    }
                )
            )
        data = json.loads(res["result"]["content"][0]["text"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["artist"], "Daft Punk")
        self.assertEqual(data["title"], "Instant Crush")
        self.assertIn("youtube.com/results?search_query=", data["youtube_url"])

    def test_listen_system_audio_silence_guard(self):
        from unittest.mock import AsyncMock, patch
        from mcp.desktop_tools import register_desktop_tools
        from mcp.job_manager import JobManager

        reg = McpRegistry()
        register_desktop_tools(reg, JobManager())

        class _FakeStdout:
            def __init__(self):
                self._left = 16000 * 2 * 4

            async def read(self, n):
                if self._left <= 0:
                    return b""
                take = min(n, self._left)
                self._left -= take
                return b"\x00" * take

        class _FakeProc:
            def __init__(self):
                self.stdout = _FakeStdout()
                self.returncode = 0

            def terminate(self):
                pass

            def kill(self):
                pass

            async def wait(self):
                return 0

        captured_cmds = []

        async def fake_exec(*args, **kwargs):
            captured_cmds.append(args)
            return _FakeProc()

        with patch("mcp.desktop_tools.asyncio.create_subprocess_exec", side_effect=fake_exec), patch(
            "mcp.desktop_tools._run", new=AsyncMock(return_value="")
        ):
            res = asyncio.run(
                reg.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 10,
                        "method": "tools/call",
                        "params": {"name": "listen_system_audio", "arguments": {"seconds": 4}},
                    }
                )
            )
        data = json.loads(res["result"]["content"][0]["text"])
        self.assertFalse(data["ok"])
        self.assertIn("sessiz", data["error"].lower())
        self.assertTrue(
            "@DEFAULT_MONITOR@" in captured_cmds[0] or "stream.capture.sink=true" in captured_cmds[0]
        )

    def test_routine_ops_and_doctor(self):
        from unittest.mock import patch
        from mcp.notes_tools import register_notes_tools
        import doctor

        reg = McpRegistry()
        register_notes_tools(reg)
        with tempfile.TemporaryDirectory() as tmp:
            rfile = Path(tmp) / "routines.json"
            with patch("mcp.notes_tools.ROUTINES_FILE", rfile):
                res_save = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 11,
                            "method": "tools/call",
                            "params": {
                                "name": "routine_ops",
                                "arguments": {"action": "save", "name": "sabah", "steps": "notlari oku"},
                            },
                        }
                    )
                )
                self.assertIn("kaydedildi", res_save["result"]["content"][0]["text"])

                res_run = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 12,
                            "method": "tools/call",
                            "params": {"name": "routine_ops", "arguments": {"action": "run", "name": "sabah"}},
                        }
                    )
                )
                self.assertIn("notlari oku", res_run["result"]["content"][0]["text"])

                res_del = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 13,
                            "method": "tools/call",
                            "params": {"name": "routine_ops", "arguments": {"action": "delete", "name": "sabah"}},
                        }
                    )
                )
                self.assertIn("silindi", res_del["result"]["content"][0]["text"])

        self.assertIn(doctor.run_doctor(), (0, 1))

    def test_lan_security_tools(self):
        from unittest.mock import AsyncMock, patch
        from mcp.lan_security_tools import register_lan_security_tools

        reg = McpRegistry()
        register_lan_security_tools(reg)

        res_ext = asyncio.run(
            reg.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 14,
                    "method": "tools/call",
                    "params": {"name": "lan_port_audit", "arguments": {"target": "8.8.8.8"}},
                }
            )
        )
        self.assertIn("Yalnızca yerel/özel IP", res_ext["result"]["content"][0]["text"])

        fake_neigh = "192.168.1.1 dev wlan0 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n192.168.1.50 dev wlan0 lladdr b8:27:eb:11:22:33 STALE"
        with tempfile.TemporaryDirectory() as tmp:
            tfile = Path(tmp) / "trusted.json"
            with patch("mcp.lan_security_tools.TRUSTED_LAN_FILE", tfile), patch(
                "mcp.lan_security_tools._run_cmd", new=AsyncMock(return_value=fake_neigh)
            ):
                res_inv = asyncio.run(
                    reg.handle_message(
                        {"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "lan_inventory", "arguments": {}}}
                    )
                )
                self.assertIn("Raspberry Pi", res_inv["result"]["content"][0]["text"])

                res_save = asyncio.run(
                    reg.handle_message(
                        {"jsonrpc": "2.0", "id": 16, "method": "tools/call", "params": {"name": "lan_baseline", "arguments": {"action": "save"}}}
                    )
                )
                self.assertIn("2 cihaz", res_save["result"]["content"][0]["text"])

    def test_url_safety_phishing_checks(self):
        from mcp.security_tools import register_security_tools
        from security.guard import SecurityGuard

        reg = McpRegistry()
        register_security_tools(reg, SecurityGuard())
        res = asyncio.run(
            reg.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 17,
                    "method": "tools/call",
                    "params": {
                        "name": "url_safety",
                        "arguments": {"url": "https://google.com@edevlet-giris.xyz/login", "no_fetch": True},
                    },
                }
            )
        )
        data = json.loads(res["result"]["content"][0]["text"])
        self.assertEqual(data["risk_level"], "Yüksek")
        self.assertTrue(any("@" in w for w in data["warnings"]))
        self.assertTrue(any("taklidi" in w for w in data["warnings"]))

    def test_take_screenshot_saves_to_desktop(self):
        from unittest.mock import AsyncMock, patch
        from mcp.vision_tools import register_vision_tools

        reg = McpRegistry()
        register_vision_tools(reg)
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            (fake_home / "Desktop").mkdir()

            async def fake_shot(out_path, mode="fullscreen"):
                out_path.write_bytes(b"PNGDATA")
                return None

            with patch("mcp.vision_tools.Path.home", return_value=fake_home), patch(
                "mcp.vision_tools._take_screenshot", new=AsyncMock(side_effect=fake_shot)
            ):
                res = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 18,
                            "method": "tools/call",
                            "params": {"name": "take_screenshot", "arguments": {"filename": "test_ekran"}},
                        }
                    )
                )
            txt = res["result"]["content"][0]["text"]
            self.assertIn("kaydedildi", txt)
            self.assertTrue((fake_home / "Desktop" / "test_ekran.png").is_file())

    def test_updater_check_for_updates(self):
        from unittest.mock import AsyncMock, patch
        import updater

        async def fake_git(*args, **kwargs):
            if args[0] == "fetch":
                return 0, ""
            if args[0] == "rev-list":
                return 0, "3"
            return 0, ""

        with patch("updater._run_git", new=AsyncMock(side_effect=fake_git)):
            info = asyncio.run(updater.check_for_updates())
        self.assertTrue(info["ok"])
        self.assertTrue(info["has_update"])
        self.assertEqual(info["behind"], 3)

    def test_ops_tools_focus_serial_docker_port(self):
        from mcp.ops_tools import register_ops_tools

        reg = McpRegistry()
        guard = SecurityGuard()
        toasts = []
        register_ops_tools(reg, guard, on_toast=lambda t, b: toasts.append((t, b)))

        async def _run():
            r_start = await reg.handle_message(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "focus_timer", "arguments": {"action": "start", "minutes": 10, "dnd": False}}}
            )
            r_stat = await reg.handle_message(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "focus_timer", "arguments": {"action": "status"}}}
            )
            r_stop = await reg.handle_message(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "focus_timer", "arguments": {"action": "stop"}}}
            )
            r_kill_unconfirmed = await reg.handle_message(
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "port_service_ops", "arguments": {"action": "kill_port", "port": 8080, "confirmed": False}}}
            )
            r_bad_serial = await reg.handle_message(
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "serial_bridge", "arguments": {"action": "read", "port": "/etc/passwd"}}}
            )
            return r_start, r_stat, r_stop, r_kill_unconfirmed, r_bad_serial

        r_start, r_stat, r_stop, r_kill, r_serial = asyncio.run(_run())
        self.assertIn("başlatıldı", r_start["result"]["content"][0]["text"])
        self.assertIn("Odak Modu", r_stat["result"]["content"][0]["text"])
        self.assertIn("durduruldu", r_stop["result"]["content"][0]["text"])
        self.assertIn("Onay gerekiyor", r_kill["result"]["content"][0]["text"])
        self.assertIn("Geçersiz", r_serial["result"]["content"][0]["text"])
        self.assertGreaterEqual(len(toasts), 2)

    def test_wellbeing_tools_journal_grounding_and_crisis(self):
        from mcp import wellbeing_tools

        with tempfile.TemporaryDirectory() as tmp:
            fake_journal = Path(tmp) / "journal.jsonl"
            orig_journal = wellbeing_tools.JOURNAL_FILE
            wellbeing_tools.JOURNAL_FILE = fake_journal
            try:
                reg = McpRegistry()
                breaths = []
                wellbeing_tools.register_wellbeing_tools(reg, on_breath=lambda p, pr: breaths.append((p, pr)))

                async def _run():
                    r_log = await reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/call",
                            "params": {
                                "name": "mood_journal",
                                "arguments": {
                                    "action": "log",
                                    "trigger": "Toplantı eleştirisi",
                                    "thought": "Yetersizim",
                                    "emotion": "Kaygı",
                                    "intensity": 70,
                                    "schema_or_mode": "Yetersizlik",
                                },
                            },
                        }
                    )
                    r_sum = await reg.handle_message(
                        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "mood_journal", "arguments": {"action": "summary"}}}
                    )
                    r_g = await reg.handle_message(
                        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "grounding_mode", "arguments": {"action": "grounding_54321"}}}
                    )
                    r_crisis = await reg.handle_message(
                        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "wellbeing_research", "arguments": {"query": "intihar düşüncesi"}}}
                    )
                    return r_log, r_sum, r_g, r_crisis

                r_log, r_sum, r_g, r_crisis = asyncio.run(_run())
                self.assertIn("kaydedildi", r_log["result"]["content"][0]["text"])
                self.assertIn("Yetersizlik", r_sum["result"]["content"][0]["text"])
                self.assertIn("5-4-3-2-1", r_g["result"]["content"][0]["text"])
                self.assertIn("112", r_crisis["result"]["content"][0]["text"])
            finally:
                wellbeing_tools.JOURNAL_FILE = orig_journal

    def test_hackrf_tools_sweep_parse_and_baseline(self):
        from unittest.mock import AsyncMock, patch
        from mcp import hackrf_tools

        sample_csv = (
            "2026-12-28, 23:30:00, 433000000, 434000000, 500000, 20, -65.0, -42.5\n"
            "2026-12-28, 23:30:00, 434000000, 435000000, 500000, 20, -70.0, -68.0\n"
        )
        bins = hackrf_tools._parse_sweep_bins(sample_csv)
        self.assertGreaterEqual(len(bins), 4)
        self.assertIn((433.5, -42.5), bins)

        with tempfile.TemporaryDirectory() as tmp:
            orig_dir = hackrf_tools.RF_BASELINE_DIR
            hackrf_tools.RF_BASELINE_DIR = Path(tmp)
            try:
                reg = McpRegistry()
                guard = SecurityGuard()
                hackrf_tools.register_hackrf_tools(reg, guard)

                async def _run():
                    with patch("shutil.which", return_value="/usr/bin/hackrf_sweep"), patch(
                        "mcp.hackrf_tools._run_exec", new=AsyncMock(return_value=(0, sample_csv))
                    ):
                        r_save = await reg.handle_message(
                            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "sdr_scan", "arguments": {"action": "baseline_save", "band": "ism433"}}}
                        )
                        spike_csv = "2026-12-28, 23:31:00, 433000000, 434000000, 500000, 20, -65.0, -20.0\n"
                        with patch("mcp.hackrf_tools._run_exec", new=AsyncMock(return_value=(0, spike_csv))):
                            r_chk = await reg.handle_message(
                                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "sdr_scan", "arguments": {"action": "baseline_check", "band": "ism433"}}}
                            )
                        return r_save, r_chk

                r_save, r_chk = asyncio.run(_run())
                self.assertIn("kaydedildi", r_save["result"]["content"][0]["text"])
                self.assertIn("RF Anomali", r_chk["result"]["content"][0]["text"])
            finally:
                hackrf_tools.RF_BASELINE_DIR = orig_dir

    def test_capture_camera_rtsp_and_missing_device(self):
        from unittest.mock import AsyncMock, patch
        from mcp.vision_tools import register_vision_tools

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            (fake_home / "Desktop").mkdir()
            reg = McpRegistry()
            guard = SecurityGuard()
            register_vision_tools(reg, guard)

            async def fake_exec(*args, **kwargs):
                out_jpg = Path(args[-1])
                out_jpg.write_bytes(b"\xff\xd8\xff\xe0FAKEJPG")
                return 0, b""

            async def _run():
                r_missing = await reg.handle_message(
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "capture_camera", "arguments": {"source": "/dev/video99"}}}
                )
                with patch("pathlib.Path.home", return_value=fake_home), patch(
                    "shutil.which", return_value="/usr/bin/ffmpeg"
                ), patch("mcp.vision_tools._run_exec", new=AsyncMock(side_effect=fake_exec)):
                    r_rtsp = await reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 2,
                            "method": "tools/call",
                            "params": {"name": "capture_camera", "arguments": {"source": "rtsp://192.168.1.50:554/stream1", "filename": "ipcam_test"}},
                        }
                    )
                return r_missing, r_rtsp

            r_missing, r_rtsp = asyncio.run(_run())
            self.assertIn("bulunamadı", r_missing["result"]["content"][0]["text"])
            self.assertIn("ipcam_test.jpg", r_rtsp["result"]["content"][0]["text"])
            self.assertTrue((fake_home / "Desktop" / "ipcam_test.jpg").is_file())

    def test_read_image_ocr_on_photo(self):
        from unittest.mock import patch
        from PIL import Image, ImageDraw, ImageFont
        from mcp.vision_tools import register_vision_tools

        with tempfile.TemporaryDirectory() as tmp:
            img_p = Path(tmp) / "note.png"
            im = Image.new("RGB", (480, 140), (245, 245, 245))
            d = ImageDraw.Draw(im)
            d.text((30, 50), "ZHILLY TEST 2026", fill=(15, 15, 15), font=ImageFont.load_default())
            im.save(img_p)

            reg = McpRegistry()
            guard = SecurityGuard()
            register_vision_tools(reg, guard)

            with patch.object(guard, "check_path", return_value=img_p):
                res = asyncio.run(
                    reg.handle_message(
                        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "read_image_ocr", "arguments": {"path": str(img_p)}}}
                    )
                )
            txt = res["result"]["content"][0]["text"]
            self.assertIn("2026", txt)

    def test_mcp_timeout_arg_filter_and_profiles(self) -> None:
        reg = McpRegistry(default_timeout=1.0, profile="daily")

        async def slow_tool(msg: str = "ok") -> str:
            await asyncio.sleep(0.5)
            return msg

        def fast_tool(x: int = 1) -> str:
            return f"val={x}"

        reg.register("core_ping", "ping", {"type": "object", "properties": {}}, lambda: "pong", category="core")
        with reg.category("vision"):
            reg.register("slow_ocr", "slow", {"type": "object", "properties": {}}, slow_tool, timeout_seconds=0.05)
        with reg.category("hackrf"):
            reg.register("rf_scan", "rf", {"type": "object", "properties": {}}, fast_tool)

        listed = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertIn("core_ping", names)
        self.assertIn("slow_ocr", names)
        self.assertNotIn("rf_scan", names)

        reg.set_profile("security")
        listed_sec = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
        names_sec = [t["name"] for t in listed_sec["result"]["tools"]]
        self.assertIn("rf_scan", names_sec)

        res_extra = asyncio.run(
            reg.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "rf_scan", "arguments": {"x": 7, "unexpected_param": "ignored"}},
                }
            )
        )
        self.assertFalse(res_extra["result"]["isError"])
        self.assertEqual(res_extra["result"]["content"][0]["text"], "val=7")

        res_timeout = asyncio.run(
            reg.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "slow_ocr", "arguments": {}},
                }
            )
        )
        self.assertTrue(res_timeout["result"]["isError"])
        self.assertIn("zaman aşımı", res_timeout["result"]["content"][0]["text"])

    def test_memory_ops_dynamic_hint_and_fuzzy_recall(self) -> None:
        from unittest.mock import patch
        import mcp.memory_tools as mem_mod

        with tempfile.TemporaryDirectory() as tmp:
            tmp_mem = Path(tmp) / "memory.json"
            with patch.object(mem_mod, "MEMORY_PATH", tmp_mem):
                reg = McpRegistry()
                mem_mod.register_memory_tools(reg)

                res_rem = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "tools/call",
                            "params": {
                                "name": "memory_ops",
                                "arguments": {"action": "remember", "key": "sunucu_ip", "value": "192.168.1.50"},
                            },
                        }
                    )
                )
                self.assertFalse(res_rem["result"]["isError"])

                listed = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
                desc = listed["result"]["tools"][0]["description"]
                self.assertIn("sunucu_ip", desc)

                res_rec = asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 3,
                            "method": "tools/call",
                            "params": {"name": "memory_ops", "arguments": {"action": "recall", "query": "sunucunun adresi"}},
                        }
                    )
                )
                self.assertIn("192.168.1.50", res_rec["result"]["content"][0]["text"])

                asyncio.run(
                    reg.handle_message(
                        {
                            "jsonrpc": "2.0",
                            "id": 4,
                            "method": "tools/call",
                            "params": {"name": "memory_ops", "arguments": {"action": "forget", "key": "sunucu_ip"}},
                        }
                    )
                )
                listed_after = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/list"}))
                self.assertNotIn("sunucu_ip", listed_after["result"]["tools"][0]["description"])

    def test_network_mode_ping_pong_and_keepalive(self) -> None:
        import aiohttp
        from net_mode import NetworkModeServer

        async def _noop(*_args) -> None:
            return None

        async def _run() -> None:
            srv = NetworkModeServer(on_wake=_noop, on_text=_noop, on_close_requested=_noop, port=18765)
            await srv.start()
            try:
                scheme = "wss" if srv.lan_url.startswith("https") else "ws"
                url = f"{scheme}://127.0.0.1:18765/ws?pin={srv.pin}"
                ssl_arg = False if scheme == "wss" else None
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(url, ssl=ssl_arg) as ws:
                        await ws.send_json({"type": "ping"})
                        reply = await ws.receive_json(timeout=2.0)
                        self.assertEqual(reply, {"type": "pong"})
                        await srv.stop()
                        closed_msg = await ws.receive_json(timeout=2.0)
                        self.assertEqual(closed_msg, {"type": "closed"})
                        self.assertFalse(srv.enabled)
            finally:
                await srv.stop()

        asyncio.run(_run())

    def test_krita_studio_draw_and_shortcut(self) -> None:
        from unittest.mock import AsyncMock, patch
        from PIL import Image, ImageDraw
        from mcp.krita_tools import register_krita_tools

        reg = McpRegistry()
        guard = SecurityGuard()
        register_krita_tools(reg, guard)

        sent_payloads = []

        async def fake_bridge(payload: dict) -> dict:
            sent_payloads.append(payload)
            return {"ok": True, "echo": payload.get("action")}

        with tempfile.TemporaryDirectory() as tmp:
            img_p = Path(tmp) / "shape.png"
            im = Image.new("L", (120, 120), 255)
            d = ImageDraw.Draw(im)
            d.rectangle((20, 20, 100, 100), outline=0, width=4)
            im.save(img_p)

            with patch("mcp.krita_tools._send_krita_bridge", new=AsyncMock(side_effect=fake_bridge)):
                with patch.object(guard, "check_path", return_value=img_p):
                    r_brush = asyncio.run(
                        reg.handle_message(
                            {
                                "jsonrpc": "2.0",
                                "id": 1,
                                "method": "tools/call",
                                "params": {
                                    "name": "krita_studio",
                                    "arguments": {"action": "set_brush", "color": "#ff0055", "size": 12, "opacity": 80},
                                },
                            }
                        )
                    )
                    r_draw = asyncio.run(
                        reg.handle_message(
                            {
                                "jsonrpc": "2.0",
                                "id": 2,
                                "method": "tools/call",
                                "params": {
                                    "name": "krita_draw",
                                    "arguments": {
                                        "layer_name": "Eskiz",
                                        "shapes": [{"type": "circle", "cx": 100, "cy": 100, "r": 40, "stroke": "#00ff00"}],
                                    },
                                },
                            }
                        )
                    )
                    r_svg_img = asyncio.run(
                        reg.handle_message(
                            {
                                "jsonrpc": "2.0",
                                "id": 3,
                                "method": "tools/call",
                                "params": {
                                    "name": "krita_studio",
                                    "arguments": {
                                        "action": "add_svg_from_image",
                                        "path": str(img_p),
                                        "stroke_color": "#0055ff",
                                        "stroke_width": 3,
                                    },
                                },
                            }
                        )
                    )
                    r_sc = asyncio.run(
                        reg.handle_message(
                            {
                                "jsonrpc": "2.0",
                                "id": 4,
                                "method": "tools/call",
                                "params": {"name": "krita_shortcut", "arguments": {"shortcut": "undo"}},
                            }
                        )
                    )

        self.assertFalse(r_brush["result"]["isError"])
        self.assertFalse(r_draw["result"]["isError"])
        self.assertFalse(r_svg_img["result"]["isError"])
        self.assertIn("edit_undo", r_sc["result"]["content"][0]["text"])
        self.assertEqual(sent_payloads[0]["action"], "set_brush")
        self.assertEqual(sent_payloads[0]["color"], "#ff0055")
        self.assertEqual(sent_payloads[1]["action"], "paint_strokes")
        self.assertEqual(sent_payloads[2]["action"], "add_svg")
        self.assertIn("#0055ff", sent_payloads[2]["svg"])
        self.assertEqual(sent_payloads[3]["action"], "trigger")

    def test_krita_workflow_palette_posterize_and_animation(self) -> None:
        from unittest.mock import AsyncMock, patch
        from PIL import Image, ImageDraw
        from mcp.krita_tools import register_krita_tools

        reg = McpRegistry()
        guard = SecurityGuard()
        register_krita_tools(reg, guard)

        payloads = []

        async def fake_bridge(payload: dict) -> dict:
            payloads.append(payload)
            return {"ok": True, "has_document": True}

        with tempfile.TemporaryDirectory() as tmp:
            img_p = Path(tmp) / "ref.png"
            im = Image.new("RGB", (60, 60), (220, 40, 40))
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, 30, 60), fill=(40, 120, 220))
            im.save(img_p)

            with patch("mcp.krita_tools._send_krita_bridge", new=AsyncMock(side_effect=fake_bridge)):
                r_wf = asyncio.run(
                    reg.handle_message(
                        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "krita_workflow", "arguments": {"preset": "sketch"}}}
                    )
                )
                with patch.object(guard, "check_path", return_value=img_p):
                    r_pal = asyncio.run(
                        reg.handle_message(
                            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "krita_studio", "arguments": {"action": "extract_palette", "path": str(img_p), "count": 4}}}
                        )
                    )
                    r_post = asyncio.run(
                        reg.handle_message(
                            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "krita_studio", "arguments": {"action": "posterize_svg", "path": str(img_p), "count": 4}}}
                        )
                    )
                r_anim = asyncio.run(
                    reg.handle_message(
                        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "krita_studio", "arguments": {"action": "animation", "command": "next_frame"}}}
                    )
                )

        self.assertFalse(r_wf["result"]["isError"])
        self.assertIn("sketch", r_wf["result"]["content"][0]["text"])
        self.assertIn("palette", r_pal["result"]["content"][0]["text"])
        self.assertFalse(r_post["result"]["isError"])
        self.assertFalse(r_anim["result"]["isError"])
        self.assertTrue(any(p.get("action") == "add_svg" and "<rect" in p.get("svg", "") for p in payloads))
        self.assertTrue(any(p.get("action") == "animation" and p.get("command") == "next_frame" for p in payloads))

    def test_network_upload_clipboard_history_and_knowledge_fts5(self) -> None:
        from unittest.mock import AsyncMock, patch
        import aiohttp
        from net_mode import NetworkModeServer
        from mcp.desktop_tools import register_desktop_tools
        import mcp.knowledge_tools as kn_mod

        uploaded_prompts = []

        async def _noop(*_args) -> None:
            return None

        async def _on_text(txt: str) -> None:
            uploaded_prompts.append(txt)

        async def _run_upload() -> None:
            with tempfile.TemporaryDirectory() as tmp_home:
                fake_home = Path(tmp_home)
                (fake_home / "Desktop").mkdir()
                srv = NetworkModeServer(on_wake=_noop, on_text=_on_text, on_close_requested=_noop, port=18767)
                await srv.start()
                try:
                    scheme = "https" if srv.lan_url.startswith("https") else "http"
                    url = f"{scheme}://127.0.0.1:18767/upload?pin={srv.pin}&mode=ocr&name=not.png"
                    ssl_arg = False if scheme == "wss" or scheme == "https" else None
                    with patch("net_mode.Path.home", return_value=fake_home):
                        async with aiohttp.ClientSession() as session:
                            async with session.post(url, data=b"\x89PNG\r\n\x1a\nFAKE", ssl=ssl_arg) as resp:
                                self.assertEqual(resp.status, 200)
                                body = await resp.json()
                                self.assertTrue(body["ok"])
                                self.assertTrue(Path(body["path"]).is_file())
                    await asyncio.sleep(0.05)
                finally:
                    await srv.stop()

        asyncio.run(_run_upload())
        self.assertTrue(any("read_image_ocr" in p for p in uploaded_prompts))

        reg = McpRegistry()
        guard = SecurityGuard()
        register_desktop_tools(reg)
        with patch("mcp.desktop_tools.shutil.which", return_value=None), patch(
            "mcp.desktop_tools._run", new=AsyncMock(return_value="ilk metin")
        ):
            asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "clipboard_ops", "arguments": {"action": "get"}}}))
        with patch("mcp.desktop_tools.shutil.which", return_value=None), patch(
            "mcp.desktop_tools._run", new=AsyncMock(return_value="ikinci metin")
        ):
            asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "clipboard_ops", "arguments": {"action": "get"}}}))
            r_hist = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "clipboard_ops", "arguments": {"action": "history", "query": "ilk"}}}))
            r_item = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "clipboard_ops", "arguments": {"action": "get_item", "index": 1}}}))
        self.assertIn("ilk metin", r_hist["result"]["content"][0]["text"])
        self.assertEqual(r_item["result"]["content"][0]["text"], "ilk metin")

        with tempfile.TemporaryDirectory() as tmp:
            db_p = Path(tmp) / "knowledge.db"
            docs_dir = Path(tmp) / "docs"
            docs_dir.mkdir()
            (docs_dir / "docker_notu.md").write_text("Docker compose up -d ile servisleri baslat", encoding="utf-8")
            with patch.object(kn_mod, "KNOWLEDGE_DB_PATH", db_p), patch.object(guard, "check_path", return_value=docs_dir):
                kn_mod.register_knowledge_tools(reg, guard)
                r_idx = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "knowledge_ops", "arguments": {"action": "index_folder", "folder": str(docs_dir)}}}))
                r_src = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "knowledge_ops", "arguments": {"action": "search", "query": "docker compose"}}}))
                r_st = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "knowledge_ops", "arguments": {"action": "stats"}}}))
        self.assertIn("1 dosya", r_idx["result"]["content"][0]["text"])
        self.assertIn("docker_notu.md", r_src["result"]["content"][0]["text"])
        self.assertIn("1 kayıt", r_st["result"]["content"][0]["text"])

    def test_read_phone_screen_adb(self) -> None:
        import io
        from unittest.mock import AsyncMock, patch
        from PIL import Image, ImageDraw
        from mcp.vision_tools import register_vision_tools

        im = Image.new("RGB", (480, 160), (245, 245, 245))
        d = ImageDraw.Draw(im)
        d.text((30, 60), "TELEFON EKRAN 2026", fill=(15, 15, 15))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        reg = McpRegistry()
        register_vision_tools(reg, guard=None)

        async def fake_exec(*args: str):
            if "adb" in args[0]:
                return (0, png_bytes)
            return (0, b"TELEFON EKRAN 2026")

        with patch("mcp.vision_tools.shutil.which", side_effect=lambda c: f"/usr/bin/{c}"), patch(
            "mcp.vision_tools._run_exec", new=AsyncMock(side_effect=fake_exec)
        ):
            res = asyncio.run(
                reg.handle_message(
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "read_phone_screen", "arguments": {}}}
                )
            )
        self.assertFalse(res["result"]["isError"])
        self.assertIn("2026", res["result"]["content"][0]["text"])

    def test_phone_control_adb(self) -> None:
        from unittest.mock import AsyncMock, patch
        from mcp.vision_tools import register_vision_tools

        reg = McpRegistry()
        register_vision_tools(reg, guard=None)

        dumpsys_sample = (
            "NotificationRecord(0x1: pkg=com.whatsapp user=UserHandle{0})\n"
            "  android.title=Ahmet\n"
            "  android.text=Selam, müsait misin?\n"
        ).encode("utf-8")

        calls = []

        async def fake_exec(*args: str):
            calls.append(args)
            if "dumpsys" in args:
                return (0, dumpsys_sample)
            return (0, b"")

        with patch("mcp.vision_tools.shutil.which", return_value="/usr/bin/adb"), patch(
            "mcp.vision_tools._run_exec", new=AsyncMock(side_effect=fake_exec)
        ):
            r_tap = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "phone_control", "arguments": {"action": "tap", "x": 300, "y": 500}}}))
            r_app = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "phone_control", "arguments": {"action": "open_app", "app_or_url": "whatsapp"}}}))
            r_not = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "phone_control", "arguments": {"action": "notifications"}}}))

        self.assertIn("(300, 500)", r_tap["result"]["content"][0]["text"])
        self.assertIn("com.whatsapp", r_app["result"]["content"][0]["text"])
        self.assertIn("Ahmet", r_not["result"]["content"][0]["text"])
        self.assertIn("Selam", r_not["result"]["content"][0]["text"])

    def test_suite_qr_convert_scene_hud_and_meeting(self) -> None:
        from unittest.mock import patch
        from PIL import Image
        import mcp.suite_tools as suite_mod

        reg = McpRegistry()
        guard = SecurityGuard()
        toasts = []
        reg.register("echo_tool", "echo", {"type": "object", "properties": {"v": {"type": "string"}}}, lambda v="": f"echo:{v}")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            scenes_p = tmp_dir / "scenes.json"
            src_png = tmp_dir / "test.png"
            Image.new("RGB", (64, 64), (10, 120, 200)).save(src_png)

            with patch.object(suite_mod, "SCENES_PATH", scenes_p), patch.object(
                suite_mod, "_desktop_dir", return_value=tmp_dir
            ), patch.object(guard, "check_path", side_effect=lambda p: Path(p)):
                suite_mod.register_suite_tools(reg, guard, on_toast=lambda t, b, d, qr="": toasts.append((t, b, d, qr)))

                r_qr_s = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "qr_ops", "arguments": {"action": "show", "text": "https://zhilly.local"}}}))
                self.assertIn("Ekranda anlık QR kod", r_qr_s["result"]["content"][0]["text"])
                self.assertEqual(toasts[-1][3], "https://zhilly.local")

                r_qr_c = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "qr_ops", "arguments": {"action": "create", "text": "https://192.168.1.10:8765/?pin=4321", "filename": "net.png"}}}))
                self.assertIn("net.png", r_qr_c["result"]["content"][0]["text"])
                from unittest.mock import AsyncMock
                with patch("mcp.suite_tools.shutil.which", return_value="/usr/bin/zbarimg"), patch(
                    "mcp.suite_tools._run_proc", new=AsyncMock(return_value=(0, "https://192.168.1.10:8765/?pin=4321"))
                ):
                    r_qr_r = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "qr_ops", "arguments": {"action": "read", "path": str(tmp_dir / "net.png")}}}))
                self.assertIn("pin=4321", r_qr_r["result"]["content"][0]["text"])

                r_conv = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "convert_ops", "arguments": {"action": "image_convert", "input_path": str(src_png), "target_format": "webp"}}}))
                self.assertTrue((tmp_dir / "test.webp").is_file())
                self.assertIn("test.webp", r_conv["result"]["content"][0]["text"])

                asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "custom_scene", "arguments": {"action": "save", "name": "yayin", "steps": [{"tool": "echo_tool", "args": {"v": "ok"}}]}}}))
                r_run = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "custom_scene", "arguments": {"action": "run", "name": "yayin"}}}))
                self.assertIn("echo:ok", r_run["result"]["content"][0]["text"])

                r_hud = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "hud_overlay", "arguments": {"text": "Türkçe çeviri testi", "title": "Oyun Çeviri"}}}))
                self.assertIn("HUD", r_hud["result"]["content"][0]["text"])
                self.assertEqual(len(toasts), 3)
                r_meet = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "meeting_notes", "arguments": {"action": "status"}}}))
                self.assertIn("Aktif toplantı", r_meet["result"]["content"][0]["text"])

                qr_prof_p = tmp_dir / "qr_profiles.json"
                with patch.object(suite_mod, "QR_PROFILES_PATH", qr_prof_p):
                    r_vc = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "qr_share", "arguments": {"kind": "vcard", "name": "Ali Yilmaz", "phone": "+905551112233", "save": True}}}))
                    self.assertIn("BEGIN:VCARD", toasts[-1][3])
                    self.assertIn("Ali Yilmaz", r_vc["result"]["content"][0]["text"])

                    r_wf = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "qr_share", "arguments": {"kind": "wifi", "ssid": "EvWiFi", "password": "sifre123", "save": True}}}))
                    self.assertEqual(toasts[-1][3], "WIFI:T:WPA;S:EvWiFi;P:sifre123;;")
                    self.assertIn("EvWiFi", r_wf["result"]["content"][0]["text"])

                    asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "qr_share", "arguments": {"kind": "instagram", "handle": "@zhilly_ai", "save": True}}}))
                    self.assertEqual(toasts[-1][3], "https://instagram.com/zhilly_ai")
                    asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "qr_share", "arguments": {"kind": "instagram"}}}))
                    self.assertEqual(toasts[-1][3], "https://instagram.com/zhilly_ai")

            from mcp.video_tools import _clean_srt_hallucinations

            srt_p = tmp_dir / "sub.srt"
            srt_p.write_text(
                "1\n00:00:00,000 --> 00:00:02,000\nAltyazı M.K.\n\n"
                "2\n00:00:02,000 --> 00:00:05,000\nMerhaba arkadaşlar bugün kod yazıyoruz.\n\n"
                "3\n00:00:05,000 --> 00:00:07,000\nAbone olmayı unutmayın!\n",
                encoding="utf-8",
            )
            removed = _clean_srt_hallucinations(srt_p)
            self.assertEqual(removed, 2)
            cleaned = srt_p.read_text(encoding="utf-8")
            self.assertNotIn("Altyazı M.K.", cleaned)
            self.assertNotIn("Abone", cleaned)
            self.assertIn("1\n00:00:02,000 --> 00:00:05,000\nMerhaba arkadaşlar", cleaned)

            sample_rss = "<rss><channel><item><title>Linux Kernel 7.0 Duyuruldu</title></item></channel></rss>"

            async def fake_fetch(url: str, timeout: float = 6.0) -> str:
                if "wttr.in" in url:
                    return "Açık +18°C 12km/h"
                return sample_rss

            with patch.object(suite_mod, "BRIEFING_PATH", tmp_dir / "briefing.json"), patch.object(
                suite_mod, "_fetch_text_url", side_effect=fake_fetch
            ):
                r_br = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "briefing_ops", "arguments": {"action": "briefing", "city": "Ankara"}}}))
            br_txt = r_br["result"]["content"][0]["text"]
            self.assertIn("Ankara: Açık +18°C", br_txt)
            self.assertIn("Linux Kernel 7.0 Duyuruldu", br_txt)


if __name__ == "__main__":
    unittest.main()
