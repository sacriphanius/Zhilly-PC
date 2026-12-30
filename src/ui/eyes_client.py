import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

from state_machine import BridgeState

logger = logging.getLogger(__name__)

CLASSIC_SCRIPT = Path(__file__).resolve().with_name("eyes_window.py")
CYBER_SCRIPT = Path(__file__).resolve().with_name("cyber_visor.py")
QUIET_HUD_SCRIPT = Path(__file__).resolve().with_name("quiet_hud.py")
THEME_FILE = Path.home() / ".config" / "zhilly-pc" / "visor_theme.json"
VALID_THEMES = {"cyber", "jarvis", "kitt", "matrix", "anime", "netrunner", "hal", "pipboy", "stealth", "classic"}


class EyesProcess:
    def __init__(
        self,
        on_click: Callable[[], Coroutine[Any, Any, None]],
        on_quit: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_toggle_idle_sound: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_toggle_terminal: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_mesh_action: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
        on_quiet_action: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
        on_open_settings: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_net_mode_toggle: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_update_app: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        on_theme_changed: Optional[Callable[[str], None]] = None,
        theme: str = "cyber",
    ) -> None:
        self._on_click = on_click
        self._on_quit = on_quit
        self._on_toggle_idle_sound = on_toggle_idle_sound
        self._on_toggle_terminal = on_toggle_terminal
        self._on_mesh_action = on_mesh_action
        self._on_quiet_action = on_quiet_action
        self._on_open_settings = on_open_settings
        self._on_net_mode_toggle = on_net_mode_toggle
        self._on_update_app = on_update_app
        self._on_theme_changed = on_theme_changed
        self._theme = self._resolve_initial_theme(theme)
        self._idle_sound_enabled = True
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader: Optional[asyncio.Task] = None
        self._last_state: Optional[str] = None

    @staticmethod
    def _resolve_initial_theme(cli_theme: str) -> str:
        if cli_theme == "classic":
            return "classic"
        try:
            data = json.loads(THEME_FILE.read_text(encoding="utf-8"))
            saved = str(data.get("theme") or "cyber").lower()
            if saved in VALID_THEMES:
                return saved
        except Exception:
            pass
        return cli_theme if cli_theme in VALID_THEMES else "cyber"

    @staticmethod
    def _save_theme(theme: str) -> None:
        try:
            THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
            THEME_FILE.write_text(json.dumps({"theme": theme}), encoding="utf-8")
        except Exception:
            pass

    async def start(self) -> None:
        script = CLASSIC_SCRIPT if self._theme == "classic" or not CYBER_SCRIPT.exists() else CYBER_SCRIPT
        if script == CYBER_SCRIPT:
            try:
                import PyQt5.QtWidgets
            except ImportError:
                script = CLASSIC_SCRIPT
        args = [sys.executable, str(script)]
        if script == CYBER_SCRIPT:
            args.append(self._theme)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *args,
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
            elif line.strip().startswith(b"QUIET_"):
                if self._on_quiet_action:
                    await self._on_quiet_action(line.decode("utf-8", errors="replace").strip())
            elif line.strip() == b"OPEN_SETTINGS":
                if self._on_open_settings:
                    asyncio.create_task(self._on_open_settings())
            elif line.strip() == b"NET_MODE_TOGGLE":
                if self._on_net_mode_toggle:
                    asyncio.create_task(self._on_net_mode_toggle())
            elif line.strip() == b"UPDATE_APP":
                if self._on_update_app:
                    asyncio.create_task(self._on_update_app())
            elif line.strip().startswith(b"THEME_SET:"):
                t_key = line.decode("utf-8", errors="replace").strip().split(":", 1)[1].strip().lower()
                if t_key in VALID_THEMES:
                    asyncio.create_task(self.set_theme(t_key, from_ui=True))
                    if (self._theme == "classic") != (t_key == "classic"):
                        return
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
        self._idle_sound_enabled = enabled
        self._send_cmd("idle_sound:on" if enabled else "idle_sound:off")

    def send_quiet_status(self, text: str) -> None:
        self._send_cmd(f"quiet_status:{json.dumps(text, ensure_ascii=False)}")

    def send_quiet_reply(self, text: str) -> None:
        self._send_cmd(f"quiet_reply:{json.dumps(text, ensure_ascii=False)}")

    def show_toast(self, title: str, body: str, duration: float = 4.5, qr_data: str = "") -> None:
        self._send_cmd(
            f"toast:{json.dumps({'title': title, 'body': body, 'duration': duration, 'qr_data': qr_data}, ensure_ascii=False)}"
        )

    def set_focus_progress(self, remaining_sec: int, total_sec: int) -> None:
        if total_sec <= 0 or remaining_sec <= 0:
            self._send_cmd("focus_clear")
        else:
            self._send_cmd(f"focus:{int(remaining_sec)}:{int(total_sec)}")

    def set_net_mode(self, enabled: bool) -> None:
        self._send_cmd("net_mode:on" if enabled else "net_mode:off")

    def set_breathing(self, phase: str, progress: float = 0.0) -> None:
        if not phase or phase == "clear":
            self._send_cmd("breath_clear")
        else:
            self._send_cmd(f"breath:{phase}:{progress:.2f}")

    async def set_theme(self, theme: str, from_ui: bool = False) -> bool:
        t_key = theme.strip().lower()
        if t_key not in VALID_THEMES:
            return False
        prev = self._theme
        self._theme = t_key
        self._save_theme(t_key)
        if self._on_theme_changed:
            self._on_theme_changed(t_key)
        if self._proc is None or self._proc.returncode is not None:
            return True
        if prev != "classic" and t_key != "classic":
            if not from_ui:
                self._send_cmd(f"theme:{t_key}")
            return True
        if prev == t_key:
            return True
        saved_state = self._last_state
        await self.stop()
        self._last_state = None
        await self.start()
        self.set_idle_sound(self._idle_sound_enabled)
        if saved_state:
            self._send_cmd(saved_state)
            self._last_state = saved_state
        return True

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


class QuietHudProcess:
    def __init__(
        self,
        theme: str = "cyber",
        on_closed: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
    ) -> None:
        self._theme = theme
        self._on_closed = on_closed
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._proc and self._proc.returncode is None:
            return
        if not QUIET_HUD_SCRIPT.exists():
            return
        try:
            import PyQt5.QtWidgets
        except ImportError:
            logger.warning("PyQt5 bulunamadı; Sakin Mod HUD penceresi açılamadı.")
            return
        try:
            self._proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(QUIET_HUD_SCRIPT),
                self._theme,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            self._reader = asyncio.create_task(self._read_events())
        except Exception as exc:
            logger.warning("Sakin Mod HUD başlatılamadı: %s", exc)
            self._proc = None

    async def _read_events(self) -> None:
        if not self._proc or not self._proc.stdout:
            return
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                return
            if line.strip() == b"HUD_CLOSED" and self._on_closed:
                await self._on_closed()

    async def show_text(self, text: str) -> None:
        await self.start()
        self._send_cmd(f"show:{json.dumps(text, ensure_ascii=False)}")

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._send_cmd(f"theme:{theme}")

    def hide(self) -> None:
        self._send_cmd("hide")

    def _send_cmd(self, cmd: str) -> None:
        if self._proc and self._proc.stdin and self._proc.returncode is None:
            try:
                self._proc.stdin.write((cmd + "\n").encode("utf-8"))
            except Exception:
                pass

    async def stop(self) -> None:
        cur = asyncio.current_task()
        if self._reader and self._reader is not cur:
            self._reader.cancel()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=1.0)
            except Exception:
                pass

    async def stop(self) -> None:
        cur = asyncio.current_task()
        if self._reader and self._reader is not cur:
            self._reader.cancel()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=1.0)
            except Exception:
                pass


class QuietHudProcess:
    def __init__(
        self,
        theme: str = "cyber",
        on_closed: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
    ) -> None:
        self._theme = theme
        self._on_closed = on_closed
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._reader: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._proc and self._proc.returncode is None:
            return
        if not QUIET_HUD_SCRIPT.exists():
            return
        try:
            import PyQt5.QtWidgets
        except ImportError:
            logger.warning("PyQt5 bulunamadı; Sakin Mod HUD penceresi açılamadı.")
            return
        try:
            self._proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(QUIET_HUD_SCRIPT),
                self._theme,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            self._reader = asyncio.create_task(self._read_events())
        except Exception as exc:
            logger.warning("Sakin Mod HUD başlatılamadı: %s", exc)
            self._proc = None

    async def _read_events(self) -> None:
        if not self._proc or not self._proc.stdout:
            return
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                return
            if line.strip() == b"HUD_CLOSED" and self._on_closed:
                await self._on_closed()

    async def show_text(self, text: str) -> None:
        await self.start()
        self._send_cmd(f"show:{json.dumps(text, ensure_ascii=False)}")

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self._send_cmd(f"theme:{theme}")

    def hide(self) -> None:
        self._send_cmd("hide")

    def _send_cmd(self, cmd: str) -> None:
        if self._proc and self._proc.stdin and self._proc.returncode is None:
            try:
                self._proc.stdin.write((cmd + "\n").encode("utf-8"))
            except Exception:
                pass

    async def stop(self) -> None:
        cur = asyncio.current_task()
        if self._reader and self._reader is not cur:
            self._reader.cancel()
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=1.0)
            except Exception:
                pass
