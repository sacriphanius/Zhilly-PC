import asyncio
import json
import logging
import os
import shutil
import signal
import sys
import time
from typing import Any

import websockets

from audio.opus_codec import OpusCodec
from audio.pipewire_io import PipeWireAudio
from audio.wake_word import WakeWordDetector, compute_rms
from identity import DeviceIdentity
from mcp.desktop_tools import register_desktop_tools
from mcp.game_tools import register_game_tools
from mcp.job_manager import JobManager
from mcp.krita_tools import register_krita_tools
from mcp.memory_tools import register_memory_tools
from mcp.notes_tools import register_notes_tools
from mcp.registry import McpRegistry
from mcp.security_tools import register_security_tools
from mcp.system_tools import register_system_tools
from mcp.video_tools import register_video_tools
from mcp.vision_tools import register_vision_tools
from mcp.web_tools import register_web_tools
from security.guard import SecurityGuard
from security.usb_guard import watch_usb_devices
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


async def run_voice_session(
    identity: DeviceIdentity,
    show_eyes: bool = True,
    wake_word: bool = False,
    eye_theme: str = "cyber",
    idle_sound: bool = True,
) -> None:
    if not identity.websocket_url:
        raise ValueError("websocket_url boş; önce OTA adımını tamamlayın.")

    headers = _build_ws_headers(identity)
    sm = StateMachine()
    guard = SecurityGuard()
    audio = PipeWireAudio(capture_rate=16000, playback_rate=24000, frame_duration_ms=60)
    codec = OpusCodec(encode_rate=16000, decode_rate=24000, channels=1, frame_duration_ms=60)

    async def _on_job_complete(info: Any) -> None:
        ok = info.status == "done"
        title = "Zhilly: İş Tamamlandı" if ok else "Zhilly: İş Başarısız"
        summary = f"[{info.job_id}] {info.command[:60]}"
        print(f"\n[{title}] {summary}\n", flush=True)
        await audio.play_wake_chime()
        proc = await asyncio.create_subprocess_exec(
            "notify-send",
            "-u",
            "normal" if ok else "critical",
            title,
            summary,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

    jobs = JobManager(on_complete=_on_job_complete)
    mcp_registry = McpRegistry()
    register_system_tools(mcp_registry, guard, jobs, sm)
    register_video_tools(mcp_registry, guard, jobs)
    register_desktop_tools(mcp_registry, jobs)
    register_game_tools(mcp_registry)
    register_krita_tools(mcp_registry, guard)
    register_memory_tools(mcp_registry)
    register_notes_tools(mcp_registry)
    register_security_tools(mcp_registry, guard)
    cleanup_recording = register_vision_tools(mcp_registry, guard)
    register_web_tools(mcp_registry)

    wake_detector = WakeWordDetector(sample_rate=16000) if wake_word else None
    was_standby = {"v": True}
    enter_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(signal.SIGUSR1, lambda: enter_queue.put_nowait(1))
    except NotImplementedError:
        pass

    async def _stdin_reader() -> None:
        while True:
            await loop.run_in_executor(None, sys.stdin.readline)
            await enter_queue.put(1)

    idle_sound_state = {"enabled": idle_sound}

    async def _wait_for_wake() -> None:
        sm.enter_standby("uyku (bağlantısız)")
        if wake_detector is not None:
            wake_detector.reset()
        q_task = asyncio.create_task(enter_queue.get())
        read_task = None
        last_idle_chirp = time.monotonic()
        try:
            while True:
                if read_task is None:
                    read_task = asyncio.create_task(audio.read_capture_frame())
                done, _ = await asyncio.wait(
                    {q_task, read_task},
                    timeout=1.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if q_task in done:
                    return
                if read_task in done:
                    pcm = read_task.result()
                    read_task = None
                    if pcm is None:
                        await asyncio.sleep(0.1)
                        continue
                    if wake_detector is not None and wake_detector.enabled:
                        if wake_detector.process_frame(pcm):
                            return
                if idle_sound_state["enabled"] and (time.monotonic() - last_idle_chirp) >= 600.0:
                    last_idle_chirp = time.monotonic()
                    eyes.trigger_idle_peek()
                    await audio.play_idle_sound()
        finally:
            q_task.cancel()
            if read_task is not None:
                read_task.cancel()

    async def _session() -> None:
        async with websockets.connect(
            identity.websocket_url,
            extra_headers=headers,
            ping_interval=20,
            ping_timeout=60,
        ) as ws:
            await _send_json(ws, build_hello_message())
            raw = await ws.recv()
            if isinstance(raw, bytes):
                raise RuntimeError("Sunucudan JSON hello yerine binary veri geldi.")

            hello_resp = json.loads(raw)
            if hello_resp.get("type") != "hello":
                raise RuntimeError(f"Beklenmeyen ilk yanıt: {hello_resp}")

            session_id = hello_resp.get("session_id", "")
            logger.info("Sunucu hello doğrulandı (session_id=%s)", session_id)

            async def _toggle_wake() -> None:
                if sm.state == BridgeState.STANDBY:
                    sm.wake_up()
                    await audio.play_wake_chime()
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
                    if wake_detector is not None and wake_detector.enabled:
                        if sm.state == BridgeState.STANDBY:
                            if not was_standby["v"]:
                                wake_detector.reset()
                                was_standby["v"] = True
                            if wake_detector.process_frame(pcm):
                                await _toggle_wake()
                        else:
                            was_standby["v"] = False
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
                            eyes.clear_emotion()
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
                            elif new_state == BridgeState.STANDBY:
                                try:
                                    await asyncio.wait_for(ws.close(), timeout=1.0)
                                except Exception:
                                    pass
                                return
                        elif state == "sentence_start":
                            if data.get("emotion"):
                                eyes.set_emotion(data["emotion"])
                            text = data.get("text", "")
                            if text:
                                print(f"XiaoZhi: {text}", flush=True)
                                if "enter_sleep" in text.lower():
                                    sm.request_sleep_after_tts()
                    elif msg_type == "llm":
                        if data.get("emotion"):
                            eyes.set_emotion(data["emotion"])
                    elif msg_type == "stt":
                        text = data.get("text", "")
                        if text:
                            print(f"Siz: {text}", flush=True)
                            lowered = text.lower()
                            if any(k in lowered for k in ("görüşürüz", "uykuya geç", "hoşça kal")):
                                sm.request_sleep_after_tts()

                                async def _sleep_fallback() -> None:
                                    await asyncio.sleep(5.0)
                                    if sm.sleep_after_tts and sm.state != BridgeState.ACTIVE_SPEAKING:
                                        sm.enter_standby("veda sonrası zaman aşımı")
                                        try:
                                            await asyncio.wait_for(ws.close(), timeout=1.0)
                                        except Exception:
                                            pass

                                asyncio.create_task(_sleep_fallback())
                    elif msg_type == "mcp":
                        prev_state = sm.state
                        sm.on_user_speech_end()
                        payload = data.get("payload") or {}
                        resp_payload = await mcp_registry.handle_message(payload)
                        sm.touch()
                        if sm.state == BridgeState.ACTIVE_THINKING and prev_state == BridgeState.ACTIVE_LISTEN:
                            sm.state = BridgeState.ACTIVE_LISTEN
                        if resp_payload is not None:
                            await _send_json(
                                ws,
                                {
                                    "session_id": session_id,
                                    "type": "mcp",
                                    "payload": resp_payload,
                                },
                            )

            while not enter_queue.empty():
                enter_queue.get_nowait()
            if sm.state == BridgeState.STANDBY:
                await _toggle_wake()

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

    quit_event = asyncio.Event()

    async def _on_eyes_click() -> None:
        await enter_queue.put(1)

    async def _on_eyes_quit() -> None:
        quit_event.set()
        await enter_queue.put(1)

    async def _on_toggle_idle_sound() -> None:
        idle_sound_state["enabled"] = not idle_sound_state["enabled"]
        eyes.set_idle_sound(idle_sound_state["enabled"])
        logger.info("Boşta robot sesleri: %s", "Açık" if idle_sound_state["enabled"] else "Kapalı")

    term_hidden = {"v": False}

    async def _on_toggle_terminal() -> None:
        wid = os.environ.get("WINDOWID", "").strip()
        if not wid or not shutil.which("xdotool"):
            return
        action_cmd = "windowmap" if term_hidden["v"] else "windowunmap"
        proc = await asyncio.create_subprocess_exec(
            "xdotool", action_cmd, wid,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        term_hidden["v"] = not term_hidden["v"]

    eyes = EyesProcess(
        _on_eyes_click,
        _on_eyes_quit,
        on_toggle_idle_sound=_on_toggle_idle_sound,
        on_toggle_terminal=_on_toggle_terminal,
        theme=eye_theme,
    )

    def _mcp_set_emotion(emotion: str) -> str:
        eyes.set_emotion(emotion)
        return f"Göz ifadesi ayarlandı: {emotion}"

    mcp_registry.register(
        "set_emotion",
        "Zhilly'nin göz ifadesini duyguya göre değiştirir (happy, sad, angry, confused, cry, shocked, winking, neutral, sleepy).",
        {
            "type": "object",
            "properties": {
                "emotion": {
                    "type": "string",
                    "enum": ["happy", "sad", "angry", "confused", "cry", "shocked", "winking", "neutral", "sleepy"],
                },
            },
            "required": ["emotion"],
        },
        _mcp_set_emotion,
    )

    async def _eyes_state_sync() -> None:
        while True:
            eyes.set_state(sm.state)
            if sm.state == BridgeState.ACTIVE_SPEAKING:
                eyes.set_level(audio.playback_level)
            await asyncio.sleep(0.05)

    async def _on_new_usb(dev_line: str) -> None:
        print(f"\n[USB UYARISI] Yeni aygıt takıldı: {dev_line}\n", flush=True)
        await audio.play_wake_chime()
        proc = await asyncio.create_subprocess_exec(
            "notify-send",
            "-u",
            "critical",
            "Zhilly USB Uyarısı",
            f"Yeni USB aygıtı takıldı:\n{dev_line}",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

    reader_task = asyncio.create_task(_stdin_reader())
    usb_task = asyncio.create_task(watch_usb_devices(_on_new_usb))
    sync_task = None
    try:
        if show_eyes:
            await eyes.start()
            eyes.set_idle_sound(idle_sound_state["enabled"])
            sync_task = asyncio.create_task(_eyes_state_sync())
        await audio.start_capture()
        print("\n" + "-" * 52)
        print("  XiaoZhi Sesli Köprü Hazır! (uyku modu: sunucuya bağlı değil)")
        wake_hint = ["[Enter]"]
        if show_eyes:
            wake_hint.append("göz kutusuna tıklama")
        if wake_detector is not None and wake_detector.enabled:
            wake_hint.append("'zilli' deme")
        print("  Uyandırmak için: " + " / ".join(wake_hint))
        print("  Çıkmak için Ctrl+C.")
        print("-" * 52 + "\n", flush=True)
        while not quit_event.is_set():
            await _wait_for_wake()
            if quit_event.is_set():
                break
            try:
                await _session()
            except websockets.exceptions.ConnectionClosed as exc:
                logger.info("Sunucu oturumu kapattı (%s); uyandırma bekleniyor.", exc)
            except Exception as exc:
                logger.warning("Bağlantı hatası (%s); uyandırma bekleniyor.", exc)
                await asyncio.sleep(2.0)
            sm.enter_standby("oturum bitti")
            await audio.flush_playback()
            while not enter_queue.empty():
                enter_queue.get_nowait()
    finally:
        reader_task.cancel()
        usb_task.cancel()
        if sync_task:
            sync_task.cancel()
        if cleanup_recording is not None:
            try:
                await cleanup_recording()
            except Exception:
                pass
        await eyes.stop()
        await audio.close()
        codec.close()
