import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

from state_machine import BridgeState

logger = logging.getLogger(__name__)

CLASSIC_SCRIPT = Path(__file__).resolve().with_name("eyes_window.py")
CYBER_SCRIPT = Path(__file__).resolve().with_name("cyber_visor.py")


class EyesProcess:
    def __init__(
        self,
        on_click: Callable[[], Coroutine[Any, Any, None]],
        on_quit: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_toggle_idle_sound: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_toggle_terminal: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_mesh_action: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
        theme: str = "cyber",
    ) -> None:
        self._on_click = on_click
        self._on_quit = on_quit
        self._on_toggle_idle_sound = on_toggle_idle_sound
        self._on_toggle_terminal = on_toggle_terminal
        self._on_mesh_action = on_mesh_action
        self._theme = theme
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader: Optional[asyncio.Task] = None
        self._last_state: Optional[str] = None

    async def start(self) -> None:
        script = CYBER_SCRIPT if self._theme == "cyber" and CYBER_SCRIPT.exists() else CLASSIC_SCRIPT
        if script == CYBER_SCRIPT:
            try:
                import PyQt5.QtWidgets
            except ImportError:
                script = CLASSIC_SCRIPT
        try:
            self._proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(script),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except Exception as exc:
            logger.warning("Göz penceresi başlatılamadı: %s", exc)
            self._proc = None
            return
        self._reader = asyncio.create_task(self._read_clicks())

    async def _read_clicks(self) -> None:
        assert self._proc and self._proc.stdout
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                logger.info("Göz penceresi kapandı.")
                return
            if line.strip() == b"CLICK":
                try:
                    await self._on_click()
                except Exception:
                    logger.exception("Göz penceresi tıklama işlemi başarısız")
            elif line.strip() == b"TOGGLE_IDLE_SOUND":
                if self._on_toggle_idle_sound:
                    await self._on_toggle_idle_sound()
            elif line.strip() == b"TOGGLE_TERMINAL":
                if self._on_toggle_terminal:
                    await self._on_toggle_terminal()
            elif line.strip().startswith(b"MESH_"):
                if self._on_mesh_action:
                    await self._on_mesh_action(line.decode("utf-8", errors="replace").strip())
            elif line.strip() == b"QUIT":
                if self._on_quit:
                    await self._on_quit()
                return

    def set_state(self, state: BridgeState) -> None:
        name = state.value
        if name == self._last_state:
            return
        self._last_state = name
        self._send_cmd(name)

    def set_emotion(self, emotion: str) -> None:
        if emotion:
            self._send_cmd(f"emotion:{emotion}")

    def clear_emotion(self) -> None:
        self._send_cmd("clear_emotion")

    def set_level(self, level: float) -> None:
        self._send_cmd(f"level:{level:.2f}")

    def trigger_idle_peek(self) -> None:
        self._send_cmd("idle_peek")

    def set_idle_sound(self, enabled: bool) -> None:
        self._send_cmd("idle_sound:on" if enabled else "idle_sound:off")

    def set_transfer_progress(self, percent: int, label: str = "") -> None:
        pct = max(0, min(100, int(percent)))
        clean_lbl = label.replace("\n", " ").replace(":", " ").strip()
        self._send_cmd(f"transfer:{pct}:{clean_lbl}")

    def clear_transfer_progress(self) -> None:
        self._send_cmd("transfer_clear")

    def set_activity(self, label: str) -> None:
        clean_lbl = label.replace("\n", " ").replace(":", " ").strip()
        self._send_cmd(f"activity:{clean_lbl}")

    def clear_activity(self) -> None:
        self._send_cmd("activity_clear")

    def _send_cmd(self, cmd: str) -> None:
        if self._proc and self._proc.stdin and self._proc.returncode is None:
            try:
                self._proc.stdin.write((cmd + "\n").encode())
            except Exception:
                pass

    async def stop(self) -> None:
        if self._reader:
            self._reader.cancel()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=1.0)
            except Exception:
                pass
