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
from i18n import tr
from identity import DeviceIdentity
from net_mode import NetworkModeServer
from mcp.desktop_tools import register_desktop_tools
from mcp.game_tools import register_game_tools
from mcp.job_manager import JobManager
from mcp.krita_tools import register_krita_tools
from mcp.lan_security_tools import register_lan_security_tools
from mcp.memory_tools import register_memory_tools
from mcp.mesh_tools import register_mesh_tools
from mcp.notes_tools import register_notes_tools
from mcp.ops_tools import register_ops_tools
from mcp.wellbeing_tools import register_wellbeing_tools
from mcp.registry import McpRegistry
from mcp.security_tools import register_security_tools
from mcp.system_tools import register_system_tools
from mcp.video_tools import register_video_tools
from mcp.vision_tools import register_vision_tools
from mcp.web_tools import register_web_tools
from mesh import MeshService, NodeConfig
from security.guard import SecurityGuard
from security.usb_guard import watch_usb_devices
from state_machine import BridgeState, StateMachine
from ui.eyes_client import EyesProcess, QuietHudProcess
from updater import apply_update, check_for_updates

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

    node_config = NodeConfig.load_or_create()
    wake_detector = (
        WakeWordDetector(sample_rate=16000, wake_words=node_config.wake_words)
        if wake_word
        else None
    )

    def _on_wake_words_changed(words: list[str]) -> None:
        if wake_detector is not None:
            wake_detector.set_wake_words(words)

    async def _on_mesh_say(sender: str, text: str) -> None:
        print(f"\n[Mesh Mesajı - {sender}] {text}\n", flush=True)
        await audio.play_wake_chime()

    async def _on_mesh_tool(tool_name: str, arguments: dict[str, Any]) -> str:
        resp = await mcp_registry.handle_message(
            {
                "jsonrpc": "2.0",
                "id": "mesh",
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }
        )
        if not resp:
            return "Boş yanıt"
        if "error" in resp:
            return f"Hata: {resp['error'].get('message', resp['error'])}"
        content = (resp.get("result") or {}).get("content") or []
        return "\n".join(str(c.get("text", "")) for c in content if c.get("text") is not None)

    mesh = MeshService(
        node_config,
        status_fn=lambda: sm.state.value,
        on_say=_on_mesh_say,
        on_tool=_on_mesh_tool,
        resolve_path=guard.check_path,
    )
    register_mesh_tools(mcp_registry, mesh, guard, on_wake_words_changed=_on_wake_words_changed)
    register_lan_security_tools(mcp_registry, mesh=mesh)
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
    quiet_state = {"enabled": False, "text": "", "pending_prompt": "", "pending_text": "", "terminal_open": False}
    default_silence_timeout = sm.silence_timeout_seconds

    def _get_quiet_question_tool() -> str:
        return quiet_state["pending_text"] or tr("Bekleyen soru yok.", "No pending question.")

    mcp_registry.register(
        "get_quiet_question",
        "Kullanıcının Sakin Mod terminaline yazdığı tam soruyu döndürür. Kullanıcı 'sorumu oku' dediğinde hemen bu aracı çağır ve dönen soruyu yanıtla. / Returns the user's full question typed in Quiet Mode terminal.",
        {"type": "object", "properties": {}},
        _get_quiet_question_tool,
    )
    active_conn: dict[str, Any] = {"ws": None, "session_id": ""}
    tts_done_event = asyncio.Event()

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
                    if net_mode.enabled:
                        read_task = asyncio.create_task(net_mode.read_capture_frame())
                    else:
                        read_task = asyncio.create_task(audio.read_capture_frame())
                done, _ = await asyncio.wait(
                    {q_task, read_task},
                    timeout=0.35 if net_mode.enabled else 1.0,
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
                    if not net_mode.enabled and wake_detector is not None and wake_detector.enabled:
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
                    if not quiet_state["enabled"]:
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
                    if net_mode.enabled:
                        try:
                            pcm = await asyncio.wait_for(net_mode.read_capture_frame(), timeout=0.3)
                        except asyncio.TimeoutError:
                            continue
                    else:
                        pcm = await audio.read_capture_frame()
                        if pcm is None:
                            break
                    if not net_mode.enabled and wake_detector is not None and wake_detector.enabled:
                        if sm.state == BridgeState.STANDBY:
                            if not was_standby["v"]:
                                wake_detector.reset()
                                was_standby["v"] = True
                            if wake_detector.process_frame(pcm):
                                await _toggle_wake()
                        else:
                            was_standby["v"] = False
                    live_on = live_translate_task.get("task") is not None and not live_translate_task["task"].done()
                    if sm.state == BridgeState.ACTIVE_LISTEN and not live_on:
                        if quiet_state["terminal_open"]:
                            sm.check_silence_timeout()
                        else:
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
                        if net_mode.enabled:
                            await net_mode.send_audio(pcm_out)
                        elif not quiet_state["enabled"]:
                            await audio.write_playback(pcm_out)
                        continue

                    data = json.loads(msg)
                    msg_type = data.get("type")
                    if live_translate_task.get("task") is not None and not live_translate_task["task"].done():
                        logger.info(
                            "Canlı çeviri — sunucu mesajı: %s",
                            {k: (str(v)[:80] if k != "payload" else "...") for k, v in data.items()},
                        )
                    if msg_type == "tts":
                        state = data.get("state")
                        if state == "start":
                            quiet_state["text"] = ""
                            sm.on_tts_start()
                        elif state == "stop":
                            eyes.clear_emotion()
                            new_state = sm.on_tts_stop()
                            tts_done_event.set()
                            live_on = live_translate_task.get("task") is not None and not live_translate_task["task"].done()
                            if new_state == BridgeState.ACTIVE_LISTEN and not live_on and not quiet_state["terminal_open"]:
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
                                if net_mode.enabled:
                                    await net_mode.send_transcript("Zhilly", text)
                                if quiet_state["enabled"]:
                                    low_t = text.strip().lower().replace(".", "")
                                    is_hallucination = any(
                                        h in low_t for h in ("altyazı mk", "altyazı m k", "subtitles by")
                                    )
                                    if not (is_hallucination and live_translate_task.get("task") is not None and not live_translate_task["task"].done()):
                                        quiet_state["text"] = f"{quiet_state['text']} {text}".strip()
                                        await quiet_hud.show_text(quiet_state["text"])
                                        eyes.send_quiet_reply(quiet_state["text"])
                                if "enter_sleep" in text.lower():
                                    await audio.flush_playback()
                                    sm.enter_standby("enter_sleep")
                                    try:
                                        await asyncio.wait_for(ws.close(), timeout=1.0)
                                    except Exception:
                                        pass
                                    return
                    elif msg_type == "alert":
                        tts_done_event.set()
                        alert_msg = str(data.get("message") or data.get("status") or "Sunucu uyarısı").strip()
                        logger.warning("Sunucu uyarısı: %s", data)
                        if sm.state == BridgeState.ACTIVE_THINKING:
                            sm.state = BridgeState.ACTIVE_LISTEN
                        if quiet_state["enabled"]:
                            await quiet_hud.show_text(alert_msg)
                            eyes.send_quiet_reply(alert_msg)
                    elif msg_type == "llm":
                        if data.get("emotion"):
                            eyes.set_emotion(data["emotion"])
                    elif msg_type == "stt":
                        text = data.get("text", "")
                        if text:
                            print(f"Siz: {text}", flush=True)
                            if net_mode.enabled:
                                await net_mode.send_transcript("Siz", text)
                            lowered = text.lower()
                            if any(
                                k in lowered
                                for k in ("görüşürüz", "uykuya geç", "hoşça kal", "goodbye", "bye bye", "go to sleep")
                            ):
                                await audio.flush_playback()
                                sm.enter_standby("veda")
                                try:
                                    await asyncio.wait_for(ws.close(), timeout=1.0)
                                except Exception:
                                    pass
                                return
                    elif msg_type == "mcp":
                        prev_state = sm.state
                        sm.on_user_speech_end()
                        payload = data.get("payload") or {}
                        tool_name = str((payload.get("params") or {}).get("name") or "") if payload.get("method") == "tools/call" else ""
                        if tool_name:
                            lbl_map = {
                                "video": "VİDEO",
                                "krita": "KRİTA",
                                "draw": "ÇİZİM",
                                "mesh": "AĞ",
                                "file": "DOSYA",
                                "read_document": "BELGE",
                                "find_docs": "BELGE",
                                "screen": "EKRAN",
                                "capture": "EKRAN",
                                "search": "WEB",
                                "fetch": "WEB",
                                "read_current": "WEB",
                                "rate": "DÖVİZ",
                                "game": "OYUN",
                                "identify_song": "ŞARKI",
                                "listen_system_audio": "DİNLİYOR",
                                "security": "GÜVENLİK",
                                "lan_": "AĞ GÜV.",
                                "arp_": "AĞ GÜV.",
                                "dns_": "AĞ GÜV.",
                                "wifi_": "WI-FI",
                                "router_": "ROUTER",
                                "net_health": "AĞ",
                                "net_audit": "GÜVENLİK",
                                "pcap": "GÜVENLİK",
                                "cve": "GÜVENLİK",
                                "run_shell": "KABUK",
                            }
                            act_lbl = "İŞLEM"
                            for prefix, text_lbl in lbl_map.items():
                                if prefix in tool_name:
                                    act_lbl = text_lbl
                                    break
                            eyes.set_activity(act_lbl)

                        async def _long_op_chime() -> None:
                            try:
                                await asyncio.sleep(4.0)
                                await audio.play_thinking_chime()
                            except asyncio.CancelledError:
                                pass

                        chime_task = asyncio.create_task(_long_op_chime()) if tool_name else None
                        try:
                            resp_payload = await mcp_registry.handle_message(payload)
                        finally:
                            if chime_task is not None:
                                chime_task.cancel()
                            if tool_name:
                                eyes.set_activity("DÜŞÜNÜYOR")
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
            active_conn["ws"] = ws
            active_conn["session_id"] = session_id
            if quiet_state["pending_prompt"]:
                pending_q = quiet_state["pending_prompt"]
                quiet_state["pending_prompt"] = ""
                sm.wake_up()
                sm.on_user_speech_end()
                await _send_json(
                    ws,
                    {
                        "session_id": session_id,
                        "type": "listen",
                        "state": "detect",
                        "text": pending_q,
                    },
                )
            elif sm.state == BridgeState.STANDBY:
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
                active_conn["ws"] = None
                active_conn["session_id"] = ""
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

    async def _on_mesh_action(cmd: str) -> None:
        if cmd == "MESH_SCAN":
            peers = await mesh.discover_peers(timeout=1.0)
            if not peers:
                msg = f"Ağda başka Zhilly bulunamadı. (Bu cihaz: {node_config.name})"
            else:
                msg = "\n".join(f"{p.name} ({p.status}) - {p.ip}" for p in peers)
            print(f"\n[Mesh Tarama]\n{msg}\n", flush=True)
            await mesh._notify("Zhilly Mesh Taraması", msg)
        elif cmd.startswith("MESH_SET_NAME:"):
            new_name = cmd.split(":", 1)[1].strip()[:40]
            if new_name:
                node_config.name = new_name
                node_config.save()
                await mesh._notify("Zhilly Mesh", f"Cihaz adı güncellendi: {new_name}")
        elif cmd.startswith("MESH_SET_WAKE:"):
            raw_w = cmd.split(":", 1)[1].strip()
            words = [w.strip().lower() for w in raw_w.split(",") if w.strip()]
            if words:
                node_config.wake_words = words
                node_config.save()
                _on_wake_words_changed(words)
                await mesh._notify("Zhilly Uyandırma", f"Yeni uyandırma kelimesi: {', '.join(words)}")
        elif cmd.startswith("MESH_SET_KEY:"):
            new_key = cmd.split(":", 1)[1].strip()
            if new_key:
                node_config.mesh_key = new_key
                node_config.save()
                await mesh._notify("Zhilly Mesh", "Ağ güvenlik anahtarı güncellendi.")
        elif cmd == "MESH_TOGGLE_VISIBLE":
            node_config.visible = not node_config.visible
            node_config.save()
            durum = "Açık" if node_config.visible else "Kapalı"
            await mesh._notify("Zhilly Mesh", f"Ağda görünürlük: {durum}")

    async def _on_quiet_hud_closed() -> None:
        quiet_state["enabled"] = False
        await _stop_live_translate()

    quiet_hud = QuietHudProcess(theme=eye_theme, on_closed=_on_quiet_hud_closed)
    live_translate_task: dict[str, Any] = {"task": None, "lang": "tr"}

    async def _live_translate_loop(target_lang: str = "tr") -> None:
        from mcp.desktop_tools import _pcm_rms, _record_pcm_chunk

        frame_bytes = 16000 * 2 * 60 // 1000
        first_pass = True
        while True:
            try:
                if active_conn["ws"] is None:
                    if sm.state == BridgeState.STANDBY:
                        await enter_queue.put(1)
                    await asyncio.sleep(0.3)
                    continue

                ws_live = active_conn["ws"]
                sid_live = active_conn["session_id"]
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

                ws_live = active_conn["ws"]
                sid_live = active_conn["session_id"]
                if ws_live is None or not sid_live:
                    continue

                tts_done_event.clear()
                sm.touch()
                sm.state = BridgeState.ACTIVE_LISTEN
                await _send_json(
                    ws_live,
                    {"session_id": sid_live, "type": "listen", "state": "start", "mode": "manual"},
                )
                for off in range(0, len(pcm_bytes) - frame_bytes + 1, frame_bytes):
                    sm.touch()
                    await ws_live.send(codec.encode(pcm_bytes[off : off + frame_bytes]))
                    await asyncio.sleep(0.015)
                sm.on_user_speech_end()
                await _send_json(
                    ws_live,
                    {"session_id": sid_live, "type": "listen", "state": "stop"},
                )
                try:
                    await asyncio.wait_for(tts_done_event.wait(), timeout=8.0)
                except asyncio.TimeoutError:
                    pass
                sm.state = BridgeState.ACTIVE_LISTEN
            except asyncio.CancelledError:
                return
            except Exception:
                await asyncio.sleep(0.5)

    async def _start_live_translate(target_lang: str = "tr") -> None:
        await _stop_live_translate()
        lang = "en" if target_lang == "en" else "tr"
        live_translate_task["lang"] = lang
        quiet_state["enabled"] = True
        await audio.flush_playback()
        lbl = "İngilizceye" if lang == "en" else "Türkçeye"
        await quiet_hud.show_text(f"Canlı Çeviri HUD ({lbl}) aktif — sistem sesi dinleniyor...")
        live_translate_task["task"] = asyncio.create_task(_live_translate_loop(lang))

    async def _stop_live_translate() -> None:
        t = live_translate_task.get("task")
        if t is not None and not t.done():
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass
        live_translate_task["task"] = None

    async def _dispatch_quiet_prompt(prompt: str) -> None:
        quiet_state["enabled"] = True
        quiet_state["text"] = ""
        sm.touch()
        if quiet_state["terminal_open"]:
            sm.silence_timeout_seconds = 180.0
        wire_prompt = prompt
        if len(prompt) > 20:
            quiet_state["pending_text"] = prompt
            wire_prompt = tr("sorumu oku", "read my question")
        else:
            quiet_state["pending_text"] = ""
        await quiet_hud.show_text(tr("Sakin Mod: İşleniyor...", "Quiet Mode: Processing..."))
        eyes.send_quiet_status(tr("İşleniyor...", "Processing..."))
        ws_live = active_conn["ws"]
        sid_live = active_conn["session_id"]
        if ws_live is not None and sid_live:
            if sm.state == BridgeState.ACTIVE_SPEAKING:
                await audio.flush_playback()
                await _send_json(
                    ws_live,
                    {
                        "session_id": sid_live,
                        "type": "abort",
                        "reason": "quiet_ask",
                    },
                )
            elif sm.state == BridgeState.ACTIVE_LISTEN:
                await _send_json(
                    ws_live,
                    {
                        "session_id": sid_live,
                        "type": "listen",
                        "state": "stop",
                    },
                )
                await asyncio.sleep(0.05)
            sm.on_user_speech_end()
            await _send_json(
                ws_live,
                {
                    "session_id": sid_live,
                    "type": "listen",
                    "state": "detect",
                    "text": wire_prompt,
                },
            )
        else:
            quiet_state["pending_prompt"] = wire_prompt
            await enter_queue.put(1)

        async def _quiet_watchdog() -> None:
            await asyncio.sleep(15.0)
            if quiet_state["enabled"] and not quiet_state["text"] and sm.state == BridgeState.ACTIVE_THINKING:
                sm.state = BridgeState.ACTIVE_LISTEN
                timeout_msg = tr(
                    "Sunucudan yanıt alınamadı (zaman aşımı). Daha kısa bir soru deneyin.",
                    "No response from server (timeout). Try a shorter question.",
                )
                await quiet_hud.show_text(timeout_msg)
                eyes.send_quiet_reply(timeout_msg)

        asyncio.create_task(_quiet_watchdog())

    async def _on_quiet_action(cmd: str) -> None:
        if cmd == "QUIET_TERMINAL_OPEN":
            quiet_state["terminal_open"] = True
            sm.silence_timeout_seconds = 180.0
            sm.touch()
        elif cmd == "QUIET_TERMINAL_CLOSE":
            quiet_state["terminal_open"] = False
            sm.silence_timeout_seconds = default_silence_timeout
            sm.touch()
        elif cmd == "QUIET_TOGGLE":
            quiet_state["enabled"] = not quiet_state["enabled"]
            if quiet_state["enabled"]:
                await audio.flush_playback()
                await quiet_hud.show_text(
                    tr(
                        "Sakin Mod aktif — yanıtlar burada sessizce gösterilir.",
                        "Quiet Mode active — replies appear here silently.",
                    )
                )
            else:
                quiet_hud.hide()
        elif cmd == "QUIET_READ_SCREEN":
            await _dispatch_quiet_prompt(tr("ekranı oku", "read screen"))
        elif cmd == "QUIET_LISTEN_AUDIO":
            await _dispatch_quiet_prompt(tr("sesi dinle", "listen audio"))
        elif cmd.startswith("QUIET_ASK:"):
            q = cmd.split(":", 1)[1].strip()
            if q:
                await _dispatch_quiet_prompt(q)

    async def _on_open_settings() -> None:
        from pathlib import Path

        dlg_script = Path(__file__).resolve().parent / "ui" / "settings_dialog.py"
        if not dlg_script.exists():
            return
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(dlg_script),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out_b, _ = await proc.communicate()
        out = (out_b or b"").decode("utf-8", errors="replace").strip()
        if out.startswith("SETTINGS_SAVED:"):
            new_theme = out.split(":", 1)[1].strip()
            reloaded = NodeConfig.load_or_create()
            node_config.name = reloaded.name
            node_config.wake_words = reloaded.wake_words
            node_config.mesh_key = reloaded.mesh_key
            node_config.visible = reloaded.visible
            _on_wake_words_changed(node_config.wake_words)
            if new_theme:
                await eyes.set_theme(new_theme)

    async def _on_update_app() -> None:
        eyes.show_toast("Zhilly Güncelleme", "GitHub kontrol ediliyor...", duration=3.0)
        info = await check_for_updates()
        if not info.get("ok"):
            eyes.show_toast("Zhilly Güncelleme", f"Kontrol başarısız: {info.get('error', '')}", duration=5.0)
            return
        if not info.get("has_update"):
            tag = info.get("latest_tag") or "main"
            eyes.show_toast("Zhilly Güncelleme", f"Zaten en güncel sürümdesiniz ({tag}).", duration=4.0)
            return
        res = await apply_update()
        if res.get("ok"):
            msg = "Güncelleme indirildi! Değişiklikler için Zhilly'yi yeniden başlatın."
            print(f"\n[Zhilly Güncelleme] {msg}\n", flush=True)
            eyes.show_toast("Zhilly Güncelleme", msg, duration=6.0)
        else:
            eyes.show_toast("Zhilly Güncelleme", f"Hata: {res.get('output', '')[:120]}", duration=5.0)

    async def _startup_update_check() -> None:
        try:
            await asyncio.sleep(2.0)
            info = await check_for_updates()
            if info.get("ok") and info.get("has_update"):
                tag = f" ({info['latest_tag']})" if info.get("latest_tag") else ""
                msg = f"Yeni Zhilly PC sürümü mevcut{tag} ({info['behind']} güncelleme). Sağ Tık -> Güncelle."
                print(f"\n[GÜNCELLEME MEVCUT] {msg}\n", flush=True)
                eyes.show_toast("Zhilly Güncelleme Mevcut", msg, duration=6.0)
        except Exception:
            pass

    async def _on_net_wake() -> None:
        ws_live = active_conn["ws"]
        sid_live = active_conn["session_id"]
        if ws_live is None or not sid_live:
            await enter_queue.put(1)
            return
        if sm.state == BridgeState.STANDBY:
            await enter_queue.put(1)
        elif sm.state == BridgeState.ACTIVE_SPEAKING:
            await enter_queue.put(1)
        else:
            sm.touch()
            await _send_json(
                ws_live,
                {"session_id": sid_live, "type": "listen", "state": "start", "mode": "auto"},
            )

    async def _on_net_mic_stop() -> None:
        ws_live = active_conn["ws"]
        sid_live = active_conn["session_id"]
        if ws_live is not None and sid_live and sm.state != BridgeState.STANDBY:
            await _send_json(ws_live, {"session_id": sid_live, "type": "listen", "state": "stop"})
            sm.enter_standby("ağ mikrofonu durduruldu")

    async def _on_net_text(txt: str) -> None:
        await _dispatch_quiet_prompt(txt)

    async def _start_net_mode() -> str:
        lan_url, local_url, pin = await net_mode.start()
        await audio.flush_playback()
        eyes.set_net_mode(True)
        msg = f"Ağ Modu aktif! Adres: {lan_url} (yerel: {local_url}) | 4 haneli PIN: {pin}"
        print(f"\n[AĞ MODU] {msg}\n", flush=True)
        eyes.show_toast("Zhilly Ağ Modu", f"{lan_url}\nPIN: {pin}", duration=10.0)
        return msg

    async def _stop_net_mode() -> str:
        await net_mode.stop()
        eyes.set_net_mode(False)
        msg = "Ağ Modu kapatıldı; ana bilgisayar mikrofon ve hoparlörü tekrar aktif."
        print(f"\n[AĞ MODU] {msg}\n", flush=True)
        eyes.show_toast("Zhilly Ağ Modu", "Kapatıldı — yerel ses aktif.", duration=4.0)
        return msg

    async def _on_net_mode_toggle() -> None:
        if net_mode.enabled:
            await _stop_net_mode()
        else:
            await _start_net_mode()

    net_mode = NetworkModeServer(
        on_wake=_on_net_wake,
        on_text=_on_net_text,
        on_close_requested=_stop_net_mode,
        on_mic_stop=_on_net_mic_stop,
    )

    eyes = EyesProcess(
        _on_eyes_click,
        _on_eyes_quit,
        on_toggle_idle_sound=_on_toggle_idle_sound,
        on_toggle_terminal=_on_toggle_terminal,
        on_mesh_action=_on_mesh_action,
        on_quiet_action=_on_quiet_action,
        on_open_settings=_on_open_settings,
        on_net_mode_toggle=_on_net_mode_toggle,
        on_update_app=_on_update_app,
        on_theme_changed=quiet_hud.set_theme,
        theme=eye_theme,
    )
    quiet_hud.set_theme(eyes._theme)
    mesh._on_transfer_progress = lambda pct, lbl: eyes.set_transfer_progress(pct, lbl)
    register_ops_tools(
        mcp_registry,
        guard,
        on_toast=lambda title, body: eyes.show_toast(title, body),
        on_focus=lambda rem, total: eyes.set_focus_progress(rem, total),
    )
    register_wellbeing_tools(
        mcp_registry,
        on_breath=lambda phase, prog: eyes.set_breathing(phase, prog),
        on_toast=lambda title, body: eyes.show_toast(title, body),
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

    async def _mcp_set_eye_theme(theme: str) -> str:
        ok = await eyes.set_theme(theme)
        if not ok:
            return "Geçersiz tema. Kullanılabilir temalar: cyber, jarvis, kitt, matrix, anime, stealth, classic."
        return f"Göz teması değiştirildi: {theme}"

    mcp_registry.register(
        "set_eye_theme",
        "Zhilly'nin göz/vizör temasını değiştirir (cyber, jarvis, kitt, matrix, anime, stealth, classic).",
        {
            "type": "object",
            "properties": {
                "theme": {
                    "type": "string",
                    "enum": ["cyber", "jarvis", "kitt", "matrix", "anime", "netrunner", "hal", "pipboy", "stealth", "classic"],
                },
            },
            "required": ["theme"],
        },
        _mcp_set_eye_theme,
    )

    async def _mcp_app_update(action: str = "check") -> str:
        act = action.strip().lower()
        if act == "apply":
            res = await apply_update()
            if res.get("ok"):
                return f"Zhilly PC güncellendi ({res.get('output', '')}). Değişikliklerin aktif olması için yeniden başlatabilirsiniz."
            return f"Güncelleme başarısız: {res.get('output', '')}"
        info = await check_for_updates()
        if not info.get("ok"):
            return f"Güncelleme kontrol edilemedi: {info.get('error', '')}"
        if info.get("has_update"):
            tag = f" (Son sürüm: {info['latest_tag']})" if info.get("latest_tag") else ""
            return f"Yeni güncelleme mevcut! GitHub'da {info['behind']} yeni değişiklik var{tag}. İstersen şimdi güncelleyebilirim."
        tag = info.get("latest_tag") or "main"
        return f"Zhilly PC zaten en güncel sürümde ({tag})."

    mcp_registry.register(
        "app_update",
        "GitHub reposundan Zhilly PC için yeni güncelleme olup olmadığını kontrol eder (check) veya son sürüme günceller (apply).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["check", "apply"]},
            },
        },
        _mcp_app_update,
    )

    async def _mcp_quiet_mode(action: str = "status", question: str = "") -> str:
        act = action.strip().lower()
        if act == "on":
            quiet_state["enabled"] = True
            await audio.flush_playback()
            await quiet_hud.show_text("Sakin Mod aktif — yanıtlar burada sessizce gösterilir.")
            return "Sakin mod açıldı; bundan sonraki yanıtlar yalnızca üst HUD bandında gösterilecek."
        if act == "off":
            await _stop_live_translate()
            quiet_state["enabled"] = False
            quiet_hud.hide()
            return "Sakin mod kapatıldı; sesli yanıt tekrar aktif."
        if act in ("live_translate_on", "live_translate_tr"):
            await _start_live_translate("tr")
            return "Canlı Çeviri HUD (Türkçeye) başlatıldı."
        if act == "live_translate_en":
            await _start_live_translate("en")
            return "Canlı Çeviri HUD (İngilizceye) başlatıldı."
        if act == "live_translate_off":
            await _stop_live_translate()
            return "Canlı Çeviri HUD durduruldu."
        if act == "read_screen":
            await _dispatch_quiet_prompt(
                "Sakin moddayız: read_screen veya capture_screen ile ekranı oku ve ekranda ne olduğunu kısaca özetle."
            )
            return "Sakin modda ekran okuma başlatıldı."
        if act == "listen_audio":
            await _dispatch_quiet_prompt(
                "Sakin moddayız: listen_system_audio ile bilgisayar sesini dinle ve konusunu veya şarkıyı kısaca anlat."
            )
            return "Sakin modda bilgisayar sesi dinleme başlatıldı."
        if act == "ask" and question.strip():
            await _dispatch_quiet_prompt(question.strip())
            return "Soru sakin mod HUD bandına gönderildi."
        return f"Sakin mod: {'açık' if quiet_state['enabled'] else 'kapalı'}"

    mcp_registry.register(
        "quiet_mode",
        "Zhilly'yi ses çıkarmadan ekranın en üstündeki 2 satırlık HUD bandından yanıt veren Sakin Moda alır, kapatır veya sakin modda ekranı okutur/dinletir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["on", "off", "read_screen", "listen_audio", "live_translate_tr", "live_translate_en", "live_translate_on", "live_translate_off", "ask", "status"]},
                "question": {"type": "string", "description": "action='ask' ise sorulacak soru"},
            },
            "required": ["action"],
        },
        _mcp_quiet_mode,
    )

    async def _mcp_network_mode(action: str = "status") -> str:
        act = action.strip().lower()
        if act in ("start", "on", "open"):
            return await _start_net_mode()
        if act in ("stop", "off", "close"):
            return await _stop_net_mode()
        if net_mode.enabled:
            return f"Ağ Modu açık: {net_mode.lan_url} | PIN: {net_mode.pin}"
        return "Ağ Modu kapalı."

    mcp_registry.register(
        "network_mode",
        "Ağdaki diğer cihazların tarayıcı üzerinden Zhilly'ye bağlanıp kendi mikrofon/hoparlörüyle ana bilgisayarı yönetebileceği Ağ Modunu açar (start), kapatır (stop) veya durumunu gösterir (status). Açıldığında bağlantı linkini ve 4 haneli PIN'i döndürür.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "stop", "status"]},
            },
            "required": ["action"],
        },
        _mcp_network_mode,
    )

    async def _eyes_state_sync() -> None:
        while True:
            eyes.set_state(sm.state)
            if sm.state == BridgeState.ACTIVE_SPEAKING:
                eyes.set_level(audio.playback_level)
            if net_mode.enabled:
                await net_mode.send_state(sm.state.value, eyes._theme, audio.playback_level)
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
    update_check_task = asyncio.create_task(_startup_update_check())
    sync_task = None
    await mesh.start()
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
        await net_mode.stop()
        await _stop_live_translate()
        await mesh.stop()
        reader_task.cancel()
        usb_task.cancel()
        update_check_task.cancel()
        if sync_task:
            sync_task.cancel()
        if cleanup_recording is not None:
            try:
                await cleanup_recording()
            except Exception:
                pass
        await eyes.stop()
        await quiet_hud.stop()
        await audio.close()
        codec.close()
