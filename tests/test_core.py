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


if __name__ == "__main__":
    unittest.main()
