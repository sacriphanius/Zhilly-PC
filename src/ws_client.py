"""XiaoZhi WebSocket istemcisi: hello el sıkışması ve çift yönlü Opus ses oturumu."""

import asyncio
import json
import logging
import sys
from typing import Any

import websockets

from audio.opus_codec import OpusCodec
from audio.pipewire_io import PipeWireAudio
from audio.wake_word import compute_rms
from identity import DeviceIdentity
from mcp.desktop_tools import register_desktop_tools
from mcp.job_manager import JobManager
from mcp.registry import McpRegistry
from mcp.system_tools import register_system_tools
from mcp.vision_tools import register_vision_tools
from security.guard import SecurityGuard
from state_machine import BridgeState, StateMachine
from ui.eyes_client import EyesProcess

logger = logging.getLogger(__name__)


def build_hello_message(version: int = 1) -> dict[str, Any]:
    return {
        "type": "hello",
        "version": version,
        "features": {
        "mcp": True,
        },
        "transport": "websocket",
        "audio_params": {
        "format": "opus",
        "sample_rate": 16000,
        "channels": 1,
        "frame_duration": 60,
        },
    }


def _build_ws_headers(identity: DeviceIdentity) -> dict[str, str]:
    headers = {
        "Protocol-Version": "1",
        "Device-Id": identity.device_id,
        "Client-Id": identity.client_id,
    }
    if identity.token:
        token = identity.token if " " in identity.token else f"Bearer {identity.token}"
        headers["Authorization"] = token
    return headers


async def _send_json(ws: Any, payload: dict[str, Any]) -> None:
    await ws.send(json.dumps(payload))


async def run_voice_session(identity: DeviceIdentity, show_eyes: bool = True) -> None:
    """WebSocket'e bağlanır, hello doğrulaması yapar ve sesli sohbet döngüsünü çalıştırır."""
    if not identity.websocket_url:
        raise ValueError("websocket_url boş; önce OTA adımını tamamlayın.")

    headers = _build_ws_headers(identity)
    sm = StateMachine()
    guard = SecurityGuard()
    jobs = JobManager()
    mcp_registry = McpRegistry()
    register_system_tools(mcp_registry, guard, jobs, sm)
    register_desktop_tools(mcp_registry)
    register_vision_tools(mcp_registry)
    audio = PipeWireAudio(capture_rate=16000, playback_rate=24000, frame_duration_ms=60)
    codec = OpusCodec(encode_rate=16000, decode_rate=24000, channels=1, frame_duration_ms=60)

    enter_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    async def _stdin_reader() -> None:
        while True:
            await loop.run_in_executor(None, sys.stdin.readline)
            await enter_queue.put(1)

    async def _session() -> None:
        async with websockets.connect(identity.websocket_url, extra_headers=headers) as ws:
            await _send_json(ws, build_hello_message())
            raw = await ws.recv()
            if isinstance(raw, bytes):
                raise RuntimeError("Sunucudan JSON hello yerine binary veri geldi.")

            hello_resp = json.loads(raw)
            if hello_resp.get("type") != "hello":
                raise RuntimeError(f"Beklenmeyen ilk yanıt: {hello_resp}")

            session_id = hello_resp.get("session_id", "")
            logger.info("Sunucu hello doğrulandı (session_id=%s)", session_id)

            print("\n" + "-" * 52)
            print("  XiaoZhi Sesli Köprü Hazır!")
            print("  [Enter]" + (" veya sağ alttaki göz kutusuna tıklayarak" if show_eyes else "") + " konuşun.")
            print("  Çıkmak için Ctrl+C.")
            print("-" * 52 + "\n", flush=True)

            async def _toggle_wake() -> None:
                if sm.state == BridgeState.STANDBY:
                    sm.wake_up()
                    await _send_json(
                        ws,
                        {
                            "session_id": session_id,
                            "type": "listen",
                            "state": "start",
                            "mode": "auto",
                        },
                    )
                elif sm.state == BridgeState.ACTIVE_SPEAKING:
                    await audio.flush_playback()
                    await _send_json(
                        ws,
                        {
                            "session_id": session_id,
                            "type": "abort",
                            "reason": "wake_word_detected",
                        },
                    )
                    sm.wake_up()
                    await _send_json(
                        ws,
                        {
                            "session_id": session_id,
                            "type": "listen",
                            "state": "start",
                            "mode": "auto",
                        },
                    )
                else:
                    await _send_json(
                        ws,
                        {
                            "session_id": session_id,
                            "type": "listen",
                            "state": "stop",
                        },
                    )
                    sm.enter_standby("manuel durdurma")


            async def _stdin_loop() -> None:
                while True:
                    await enter_queue.get()
                    await _toggle_wake()

            async def _mic_loop() -> None:
                while True:
                    pcm = await audio.read_capture_frame()
                    if pcm is None:
                        break
                    if sm.state == BridgeState.ACTIVE_LISTEN:
                        if compute_rms(pcm) > 350.0:
                            sm.touch()
                        opus_pkt = codec.encode(pcm)
                        await ws.send(opus_pkt)
                    if sm.check_silence_timeout():
                        await _send_json(
                            ws,
                            {
                                "session_id": session_id,
                                "type": "listen",
                                "state": "stop",
                            },
                        )

            async def _recv_loop() -> None:
                async for msg in ws:
                    if isinstance(msg, bytes):
                        pcm_out = codec.decode(msg)
                        await audio.write_playback(pcm_out)
                        continue

                    data = json.loads(msg)
                    msg_type = data.get("type")
                    if msg_type == "tts":
                        state = data.get("state")
                        if state == "start":
                            sm.on_tts_start()
                        elif state == "stop":
                            new_state = sm.on_tts_stop()
                            if new_state == BridgeState.ACTIVE_LISTEN:
                                await _send_json(
                                    ws,
                                    {
                                        "session_id": session_id,
                                        "type": "listen",
                                        "state": "start",
                                        "mode": "auto",
                                    },
                                )
                        elif state == "sentence_start":
                            text = data.get("text", "")
                            if text:
                                print(f"XiaoZhi: {text}", flush=True)
                    elif msg_type == "stt":
                        text = data.get("text", "")
                        if text:
                            print(f"Siz: {text}", flush=True)
                            lowered = text.lower()
                            if any(k in lowered for k in ("görüşürüz", "uykuya geç", "hoşça kal")):
                                sm.request_sleep_after_tts()
                    elif msg_type == "mcp":
                        payload = data.get("payload") or {}
                        resp_payload = await mcp_registry.handle_message(payload)
                        if resp_payload is not None:
                            await _send_json(
                                ws,
                                {
                                    "session_id": session_id,
                                    "type": "mcp",
                                    "payload": resp_payload,
                                },
                            )

            tasks = [
                asyncio.create_task(_stdin_loop()),
                asyncio.create_task(_mic_loop()),
                asyncio.create_task(_recv_loop()),
            ]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in tasks:
                    if t.done() and t.exception():
                        raise t.exception()
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    async def _on_eyes_click() -> None:
        await enter_queue.put(1)

    eyes = EyesProcess(_on_eyes_click)

    async def _eyes_state_sync() -> None:
        while True:
            eyes.set_state(sm.state)
            await asyncio.sleep(0.1)

    reader_task = asyncio.create_task(_stdin_reader())
    sync_task = None
    try:
        if show_eyes:
            await eyes.start()
            sync_task = asyncio.create_task(_eyes_state_sync())
        await audio.start_capture()
        while True:
            try:
                await _session()
            except websockets.exceptions.ConnectionClosed as exc:
                logger.info("Sunucu bağlantıyı kapattı (%s); yeniden bağlanılıyor.", exc)
            except OSError as exc:
                logger.warning("Bağlantı hatası (%s); 3 sn sonra tekrar denenecek.", exc)
                await asyncio.sleep(3.0)
            sm.enter_standby("bağlantı yenileniyor")
            await audio.flush_playback()
            await asyncio.sleep(1.0)
    finally:
        reader_task.cancel()
        if sync_task:
            sync_task.cancel()
        await eyes.stop()
        await audio.close()
        codec.close()
