import asyncio
from typing import Any, Callable, Coroutine

from state_machine import BridgeState


class LiveTranslateController:
    def __init__(
        self,
        sm: Any,
        codec: Any,
        active_conn: dict[str, Any],
        enter_queue: asyncio.Queue,
        tts_done_event: asyncio.Event,
        send_json: Callable[[Any, dict[str, Any]], Coroutine[Any, Any, None]],
        show_hud: Callable[[str], Coroutine[Any, Any, None]],
    ) -> None:
        self._sm = sm
        self._codec = codec
        self._active_conn = active_conn
        self._enter_queue = enter_queue
        self._tts_done_event = tts_done_event
        self._send_json = send_json
        self._show_hud = show_hud
        self.task: asyncio.Task | None = None
        self.lang = "tr"

    @property
    def active(self) -> bool:
        return self.task is not None and not self.task.done()

    async def _loop(self, target_lang: str = "tr") -> None:
        from mcp.desktop_tools import _pcm_rms, _record_pcm_chunk

        frame_bytes = 16000 * 2 * 60 // 1000
        first_pass = True
        while True:
            try:
                if self._active_conn["ws"] is None:
                    if self._sm.state == BridgeState.STANDBY:
                        await self._enter_queue.put(1)
                    await asyncio.sleep(0.3)
                    continue

                ws_live = self._active_conn["ws"]
                sid_live = self._active_conn["session_id"]
                if ws_live is None or not sid_live:
                    await asyncio.sleep(0.3)
                    continue

                if first_pass:
                    first_pass = False
                    await asyncio.sleep(3.0)
                    continue

                pcm_bytes = await _record_pcm_chunk(4, source="system")
                if len(pcm_bytes) < frame_bytes * 10 or _pcm_rms(pcm_bytes) < 120.0:
                    await asyncio.sleep(0.2)
                    continue

                ws_live = self._active_conn["ws"]
                sid_live = self._active_conn["session_id"]
                if ws_live is None or not sid_live:
                    continue

                self._tts_done_event.clear()
                self._sm.touch()
                self._sm.state = BridgeState.ACTIVE_LISTEN
                await self._send_json(
                    ws_live,
                    {"session_id": sid_live, "type": "listen", "state": "start", "mode": "manual"},
                )
                for off in range(0, len(pcm_bytes) - frame_bytes + 1, frame_bytes):
                    self._sm.touch()
                    await ws_live.send(self._codec.encode(pcm_bytes[off : off + frame_bytes]))
                    await asyncio.sleep(0.015)
                self._sm.on_user_speech_end()
                await self._send_json(
                    ws_live,
                    {"session_id": sid_live, "type": "listen", "state": "stop"},
                )
                try:
                    await asyncio.wait_for(self._tts_done_event.wait(), timeout=8.0)
                except asyncio.TimeoutError:
                    pass
                self._sm.state = BridgeState.ACTIVE_LISTEN
            except asyncio.CancelledError:
                return
            except Exception:
                await asyncio.sleep(0.5)

    async def start(self, target_lang: str = "tr") -> None:
        await self.stop()
        self.lang = "en" if target_lang == "en" else "tr"
        lbl = "İngilizce" if self.lang == "en" else "Türkçe"
        await self._show_hud(f"Canlı Çeviri HUD ({lbl}) aktif — sistem sesi dinleniyor...")
        self.task = asyncio.create_task(self._loop(self.lang))

    async def stop(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        self.task = None
