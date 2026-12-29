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

        # Daily profile hides hackrf, keeps core and vision
        listed = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertIn("core_ping", names)
        self.assertIn("slow_ocr", names)
        self.assertNotIn("rf_scan", names)

        # Switching to security reveals hackrf
        reg.set_profile("security")
        listed_sec = asyncio.run(reg.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
        names_sec = [t["name"] for t in listed_sec["result"]["tools"]]
        self.assertIn("rf_scan", names_sec)

        # Unknown kwargs are filtered cleanly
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

        # Slow tool triggers timeout error cleanly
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


if __name__ == "__main__":
    unittest.main()
