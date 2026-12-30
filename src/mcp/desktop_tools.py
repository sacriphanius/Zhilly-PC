import asyncio
import json
import os
import shlex
import shutil
import tempfile
import wave
from pathlib import Path
from urllib.parse import quote_plus

from audio.pipewire_io import _pw_cat_supports_raw
from mcp.job_manager import JobManager
from mcp.registry import McpRegistry

APP_ALIASES = {
    "terminal": ["konsole", "x-terminal-emulator", "xfce4-terminal", "gnome-terminal", "xterm"],
    "tarayıcı": ["firefox", "chromium", "google-chrome"],
    "browser": ["firefox", "chromium", "google-chrome"],
    "dosya yöneticisi": ["dolphin", "thunar", "nautilus"],
}


def _resolve_app(target: str) -> str | None:
    key = target.strip().lower()
    candidates = APP_ALIASES.get(key, [target.strip()])
    for cand in candidates:
        if shutil.which(cand):
            return cand
    return None


async def _run(cmd: str) -> str:
    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return (out or b"").decode("utf-8", errors="replace").strip()


async def _record_pcm_chunk(seconds: int, source: str = "system") -> bytes:
    if source == "system" and shutil.which("parec"):
        cmd = [
            "parec",
            "-d",
            "@DEFAULT_MONITOR@",
            "--rate=16000",
            "--channels=1",
            "--format=s16le",
            "--raw",
        ]
    else:
        cmd = ["pw-cat", "--record"]
        if source == "system":
            cmd.extend(["-P", "stream.capture.sink=true"])
        if _pw_cat_supports_raw():
            cmd.append("--raw")
        cmd.extend(["--rate", "16000", "--channels", "1", "--format", "s16", "-"])

    need_bytes = 16000 * 2 * seconds
    pcm_buf = bytearray()
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        assert proc.stdout is not None
        while len(pcm_buf) < need_bytes:
            chunk = await asyncio.wait_for(
                proc.stdout.read(min(8192, need_bytes - len(pcm_buf))),
                timeout=seconds + 4.0,
            )
            if not chunk:
                break
            pcm_buf.extend(chunk)
    finally:
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                proc.kill()
    return bytes(pcm_buf)


def _pcm_rms(pcm_bytes: bytes) -> float:
    if not pcm_bytes:
        return 0.0
    import numpy as np

    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0


async def _find_target_window_id(target: str) -> str | None:
    own_wid = os.environ.get("WINDOWID", "").strip()
    own_hex = hex(int(own_wid)) if own_wid.isdigit() else ""
    win_list = await _run("wmctrl -l")
    q_low = target.strip().lower()
    candidates = []
    for line in win_list.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        wid, _, _, title = parts
        if own_hex and int(wid, 16) == int(own_hex, 16):
            continue
        if q_low in title.lower():
            candidates.append(wid)
    return candidates[-1] if candidates else None


def register_desktop_tools(registry: McpRegistry, jobs: JobManager | None = None) -> None:
    async def audio_media(action: str, value: int = 10) -> str:
        if action == "volume_up":
            return await _run(f"pactl set-sink-volume @DEFAULT_SINK@ +{value}%")
        if action == "volume_down":
            return await _run(f"pactl set-sink-volume @DEFAULT_SINK@ -{value}%")
        if action == "mute":
            return await _run("pactl set-sink-mute @DEFAULT_SINK@ toggle")
        if action in ("play_pause", "next", "previous"):
            sub = "play-pause" if action == "play_pause" else action
            return await _run(f"playerctl {sub}")
        if action == "now_playing":
            out = await _run("playerctl metadata --format '{{artist}} - {{title}}'")
            return out if out else "Şu an çalan medya bilgisi bulunamadı."
        return f"Desteklenmeyen medya eylemi: {action}"

    async def window_app(action: str, target: str = "") -> str:
        if action == "open_app" and target:
            resolved = _resolve_app(target)
            if not resolved:
                return f"Hata: '{target}' uygulaması sistemde bulunamadı."
            await asyncio.create_subprocess_exec(
                resolved,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
            return f"Uygulama başlatıldı: {resolved}"
        if action == "open_url" and target:
            await asyncio.create_subprocess_shell(f"xdg-open {shlex.quote(target)} >/dev/null 2>&1 &")
            return f"URL açıldı: {target}"
        if action == "list_windows":
            return await _run("wmctrl -l")
        if action == "focus_window" and target:
            wid = await _find_target_window_id(target)
            if wid:
                await _run(f"wmctrl -i -a {shlex.quote(wid)}")
                return f"Pencere odaklandı: {target}"
            await _run(f"wmctrl -a {shlex.quote(target)}")
            return f"Pencere odaklandı: {target}"
        if action == "close_window" and target:
            wid = await _find_target_window_id(target)
            if not wid:
                return f"Kapatılacak uygun '{target}' penceresi bulunamadı (kendi penceresi korundu)."
            await _run(f"wmctrl -i -c {shlex.quote(wid)}")
            return f"Pencere kapatıldı: {target}"
        if action == "maximize_window":
            if target:
                await _run(f"wmctrl -r {shlex.quote(target)} -b toggle,maximized_vert,maximized_horz")
            else:
                await _run("wmctrl -r :ACTIVE: -b toggle,maximized_vert,maximized_horz")
            return "Pencere büyütme/küçültme durumu değiştirildi."
        if action == "minimize_window":
            await _run("xdotool getactivewindow windowminimize")
            return "Aktif pencere simge durumuna küçültüldü."
        if action == "move_window" and target:
            if "|" in target:
                win_q, pos = [p.strip() for p in target.split("|", 1)]
            else:
                win_q, pos = "", target.strip()
            wid = await _find_target_window_id(win_q) if win_q else ":ACTIVE:"
            if win_q and not wid:
                return f"Pencere bulunamadı: {win_q}"
            geo = await _run("xdotool getdisplaygeometry")
            parts = geo.split()
            sw, sh = (int(parts[0]), int(parts[1])) if len(parts) == 2 else (1920, 1080)
            pos_low = pos.lower()
            if pos_low == "left":
                geom = f"0,0,0,{sw // 2},{sh - 40}"
            elif pos_low == "right":
                geom = f"0,{sw // 2},0,{sw // 2},{sh - 40}"
            elif pos_low == "center":
                w, h = int(sw * 0.65), int(sh * 0.7)
                geom = f"0,{(sw - w) // 2},{(sh - h) // 2},{w},{h}"
            else:
                geom = f"0,{pos}"
            flag = f"-i -r {shlex.quote(wid)}" if wid != ":ACTIVE:" else "-r :ACTIVE:"
            await _run(f"wmctrl {flag} -b remove,maximized_vert,maximized_horz")
            await _run(f"wmctrl {flag} -e {geom}")
            return f"Pencere konumlandırıldı: {target}"
        if action == "type_text" and target:
            if not shutil.which("xdotool"):
                return "Hata: Genel pencereye yazı yazmak için 'xdotool' kurulu değil (sudo apt install xdotool)."
            if shutil.which("qdbus"):
                proc = await asyncio.create_subprocess_exec(
                    "qdbus",
                    "org.kde.klipper",
                    "/klipper",
                    "setClipboardContents",
                    target,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
                await asyncio.sleep(0.05)
                await _run("xdotool key --clearmodifiers ctrl+v")
                return f"Metin yapıştırıldı: {target}"
            await _run(f"xdotool type --delay 20 {shlex.quote(target)}")
            return f"Metin yazıldı: {target}"
        if action == "press_key" and target:
            if not shutil.which("xdotool"):
                return "Hata: Tuş göndermek için 'xdotool' kurulu değil (sudo apt install xdotool)."
            await _run(f"xdotool key {shlex.quote(target)}")
            return f"Tuş gönderildi: {target}"
        if action in ("scroll_down", "scroll_up"):
            if not shutil.which("xdotool"):
                return "Hata: Kaydırma için 'xdotool' kurulu değil."
            steps = int(target) if target.isdigit() else 5
            btn = "5" if action == "scroll_down" else "4"
            await _run(f"xdotool click --repeat {max(1, min(steps, 30))} {btn}")
            return f"Sayfa {'aşağı' if action == 'scroll_down' else 'yukarı'} kaydırıldı ({steps} adım)."
        if action == "send_to_terminal" and target:
            services = await _run("qdbus | grep org.kde.konsole")
            if not services:
                return "Hata: Açık Konsole penceresi bulunamadı."
            service = services.splitlines()[-1].strip()
            sessions = await _run(f"qdbus {shlex.quote(service)} | grep '^/Sessions/'")
            if not sessions:
                return "Hata: Konsole oturumu bulunamadı."
            session = sessions.splitlines()[-1].strip()
            proc = await asyncio.create_subprocess_exec(
                "qdbus",
                service,
                session,
                "sendText",
                f"{target}\n",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            await proc.communicate()
            return f"Konsole penceresine gönderildi: {target}"
        return "Geçersiz window_app parametresi."

    async def power_session(action: str) -> str:
        if action == "lock":
            return await _run("loginctl lock-session")
        return f"Desteklenmeyen oturum eylemi: {action}"

    clip_history: list[str] = []

    def _record_clip(val: str) -> None:
        v = (val or "").strip()
        if not v:
            return
        if v in clip_history:
            clip_history.remove(v)
        clip_history.insert(0, v)
        del clip_history[20:]

    async def _read_klipper_history(limit: int = 15) -> list[str]:
        items: list[str] = []
        if shutil.which("qdbus"):
            for i in range(limit):
                item = await _run(f"qdbus org.kde.klipper /klipper getClipboardHistoryItem {i}")
                if not item or item.startswith("Hata:") or item.startswith("Error:"):
                    break
                if item not in items:
                    items.append(item)
        for h in clip_history:
            if h not in items:
                items.append(h)
        return items[:20]

    async def clipboard_ops(action: str, text: str = "", index: int = 0, query: str = "") -> str:
        if action == "get":
            out = await _run("qdbus org.kde.klipper /klipper getClipboardContents")
            if (not out or out.startswith("Hata:")) and shutil.which("xclip"):
                out = await _run("xclip -o -selection clipboard")
            if out and not out.startswith("Hata:"):
                _record_clip(out)
                return out[:3000]
            return "(Pano boş)"
        if action == "set":
            proc = await asyncio.create_subprocess_exec(
                "qdbus",
                "org.kde.klipper",
                "/klipper",
                "setClipboardContents",
                text,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            await proc.communicate()
            _record_clip(text)
            return "Metin panoya kopyalandı."
        if action == "history":
            items = await _read_klipper_history()
            q = query.strip().lower()
            if q:
                items = [it for it in items if q in it.lower()]
            if not items:
                return "Pano geçmişi boş." if not q else f"Pano geçmişinde '{query}' bulunamadı."
            lines = [f"[{i}] {it[:120].replace(chr(10), ' ')}" for i, it in enumerate(items)]
            return "\n".join(lines)
        if action == "get_item":
            items = await _read_klipper_history()
            idx = max(0, int(index))
            if idx >= len(items):
                return f"Geçersiz pano indeksi: {idx} (toplam {len(items)} öğe)."
            return items[idx][:3000]
        if action == "clear":
            clip_history.clear()
            return "Yerel pano geçmişi temizlendi."
        return f"Desteklenmeyen clipboard eylemi: {action}"

    async def notify_user(title: str, body: str = "") -> str:
        proc = await asyncio.create_subprocess_exec(
            "notify-send",
            title,
            body,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        return f"Bildirim gönderildi: {title}"

    async def kde_control(action: str, value: int = 50) -> str:
        if action == "set_brightness":
            return await _run(
                f"qdbus org.kde.Solid.PowerManagement /org/kde/Solid/PowerManagement/Actions/BrightnessControl setBrightness {value}"
            )
        if action == "next_desktop":
            return await _run("qdbus org.kde.KWin /KWin nextDesktop")
        if action == "previous_desktop":
            return await _run("qdbus org.kde.KWin /KWin previousDesktop")
        if action == "wifi_status":
            return await _run("nmcli radio wifi")
        return f"Desteklenmeyen kde_control eylemi: {action}"

    async def media_stream(action: str, query_or_url: str = "") -> str:
        if action == "stop":
            await _run("pkill -f 'mpv --no-video'")
            return "Medya akışı durduruldu."
        if action == "play" and query_or_url:
            if not shutil.which("mpv"):
                return "Hata: 'mpv' kurulu değil (sudo apt install mpv)."
            target = query_or_url if query_or_url.startswith("http") else f"ytdl://ytsearch1:{query_or_url}"
            await asyncio.create_subprocess_exec(
                "mpv",
                "--no-video",
                target,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
            return f"Oynatılıyor: {query_or_url}"
        return "Geçersiz media_stream parametresi."

    async def media_download(url: str, format_type: str = "mp3") -> str:
        if not shutil.which("yt-dlp"):
            return "Hata: 'yt-dlp' kurulu değil."
        dl_dir = Path.home() / "İndirilenler"
        if not dl_dir.exists():
            dl_dir = Path.home() / "Downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        out_tpl = str(dl_dir / "%(title)s.%(ext)s")
        if format_type == "mp3":
            cmd = f"yt-dlp -x --audio-format mp3 -o {shlex.quote(out_tpl)} {shlex.quote(url)}"
        else:
            cmd = f"yt-dlp -f 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/mp4' -o {shlex.quote(out_tpl)} {shlex.quote(url)}"
        if jobs is not None:
            info = await jobs.start_job(cmd)
            return f"İndirme arka planda başlatıldı (job_id={info.job_id}, hedef={dl_dir})."
        return await _run(cmd)

    async def run_scene(scene: str) -> str:
        if scene == "work":
            await window_app("open_app", "terminal")
            return "Çalışma modu başlatıldı (Konsole açıldı)."
        if scene == "break":
            await _run("playerctl pause")
            await power_session("lock")
            return "Mola modu: medya durduruldu ve ekran kilitlendi."
        if scene == "game":
            await _run("playerctl pause")
            if shutil.which("pcsx2"):
                await window_app("open_app", "pcsx2")
                return "Oyun modu: medya durduruldu ve PCSX2 başlatıldı."
            return "Oyun modu: medya durduruldu."
        return f"Bilinmeyen mod: {scene}"

    async def ambient_audio(action: str, preset_or_url: str = "rain") -> str:
        if action == "stop":
            await _run("pkill -f 'mpv --no-video --loop-playlist=inf'")
            return "Ortam sesi durduruldu."
        if action == "play":
            if not shutil.which("mpv"):
                return "Hata: 'mpv' kurulu değil (sudo apt install mpv)."
            presets = {
                "rain": "ytdl://ytsearch1:rain ambient sound no talking",
                "fireplace": "ytdl://ytsearch1:fireplace crackling ambient sound",
                "forest": "ytdl://ytsearch1:forest birds nature ambient sound",
                "lofi": "ytdl://ytsearch1:lofi hip hop chill beats",
                "cafe": "ytdl://ytsearch1:coffee shop ambient noise",
            }
            target = (
                preset_or_url
                if preset_or_url.startswith("http")
                else presets.get(preset_or_url.strip().lower(), f"ytdl://ytsearch1:{preset_or_url} ambient")
            )
            await asyncio.create_subprocess_exec(
                "mpv",
                "--no-video",
                "--loop-playlist=inf",
                target,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
            )
            return f"Ortam sesi başlatıldı: {preset_or_url}"
        return f"Desteklenmeyen ambient_audio eylemi: {action}"

    registry.register(
        "audio_media",
        "Sistem sesini ve medya oynatıcıyı (ses aç/kıs, mute, play/pause, next) kontrol eder.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["volume_up", "volume_down", "mute", "play_pause", "next", "previous", "now_playing"],
                },
                "value": {"type": "integer"},
            },
            "required": ["action"],
        },
        audio_media,
    )
    registry.register(
        "window_app",
        "Masaüstünde uygulama/URL açar, pencereleri listeler/odaklar/konumlandırır (move_window için target='pencere|left|right|center' veya 'x,y,w,h') ve açık Konsole terminaline komut yazar.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "open_app",
                        "open_url",
                        "list_windows",
                        "focus_window",
                        "close_window",
                        "maximize_window",
                        "minimize_window",
                        "move_window",
                        "type_text",
                        "press_key",
                        "scroll_down",
                        "scroll_up",
                        "send_to_terminal",
                    ],
                },
                "target": {"type": "string"},
            },
            "required": ["action"],
        },
        window_app,
    )
    registry.register(
        "power_session",
        "Ekran kilitleme gibi oturum işlemlerini yapar.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lock"]},
            },
            "required": ["action"],
        },
        power_session,
    )
    registry.register(
        "clipboard_ops",
        "KDE Klipper / X11 panosundan metin okur, panoya kopyalar, pano geçmişini listeler/arar (history, get_item) veya temizler.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set", "history", "get_item", "clear"]},
                "text": {"type": "string"},
                "index": {"type": "integer"},
                "query": {"type": "string"},
            },
            "required": ["action"],
        },
        clipboard_ops,
    )
    registry.register(
        "notify_user",
        "Masaüstünde bildirim balonu gösterir.",
        {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["title"],
        },
        notify_user,
    )
    registry.register(
        "kde_control",
        "KDE ekran parlaklığı, sanal masaüstü geçişi ve Wi-Fi durumunu kontrol eder.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["set_brightness", "next_desktop", "previous_desktop", "wifi_status"],
                },
                "value": {"type": "integer"},
            },
            "required": ["action"],
        },
        kde_control,
    )
    registry.register(
        "media_stream",
        "mpv/yt-dlp ile arka planda ses/müzik akışı oynatır veya durdurur.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["play", "stop"]},
                "query_or_url": {"type": "string"},
            },
            "required": ["action"],
        },
        media_stream,
    )
    registry.register(
        "media_download",
        "yt-dlp ile videoyu MP3 ses veya MP4 video olarak arka planda İndirilenler klasörüne indirir.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "format_type": {"type": "string", "enum": ["mp3", "mp4"]},
            },
            "required": ["url"],
        },
        media_download,
    )
    registry.register(
        "run_scene",
        "Tek komutla masaüstü modlarını çalıştırır: work (çalışma), break (mola/kilitle), game (oyun).",
        {
            "type": "object",
            "properties": {
                "scene": {"type": "string", "enum": ["work", "break", "game"]},
            },
            "required": ["scene"],
        },
        run_scene,
    )
    async def identify_song(seconds: int = 6, listen_mic: bool = False) -> str:
        if not listen_mic and shutil.which("playerctl"):
            status = (await _run("playerctl status 2>/dev/null")).strip().lower()
            if status == "playing":
                meta = await _run('playerctl metadata --format "{{artist}}|||{{title}}|||{{album}}" 2>/dev/null')
                parts = [p.strip() for p in meta.split("|||")]
                artist = parts[0] if len(parts) > 0 else ""
                title = parts[1] if len(parts) > 1 else ""
                album = parts[2] if len(parts) > 2 else ""
                if title or artist:
                    query = f"{artist} {title}".strip()
                    yt_url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
                    return json.dumps(
                        {
                            "ok": True,
                            "source": "playerctl",
                            "artist": artist,
                            "title": title,
                            "album": album,
                            "youtube_url": yt_url,
                            "hint": "Şarkının kime ait olduğunu söyle ve isterse YouTube'da arayabileceğini belirt; kullanıcı ara derse window_app(action='open_url', target=youtube_url) ile aç.",
                        },
                        ensure_ascii=False,
                    )

        try:
            from shazamio import Shazam
        except ImportError:
            return json.dumps(
                {
                    "ok": False,
                    "error": "'shazamio' kurulu değil. Kurmak için: python3 -m pip install --user shazamio",
                },
                ensure_ascii=False,
            )

        dur = max(4, min(int(seconds), 10))
        if shutil.which("notify-send"):
            await _run('notify-send -u normal "Zhilly" "Şarkı dinleniyor..."')

        try:
            if listen_mic:
                pcm_bytes = await _record_pcm_chunk(dur, source="mic")
            else:
                pcm_bytes = await _record_pcm_chunk(dur, source="system")
                if _pcm_rms(pcm_bytes) < 35.0:
                    pcm_bytes = await _record_pcm_chunk(dur, source="mic")
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"Ses kaydedilemedi: {exc}"}, ensure_ascii=False)

        if len(pcm_bytes) < 16000 * 2 * 2 or _pcm_rms(pcm_bytes) < 35.0:
            return json.dumps({"ok": False, "error": "Yeterli ses verisi alınamadı (sessiz)."}, ensure_ascii=False)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        try:
            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(pcm_bytes)

            shazam = Shazam()
            res = await shazam.recognize(wav_path)
            track = (res or {}).get("track") or {}
            title = str(track.get("title") or "").strip()
            artist = str(track.get("subtitle") or "").strip()
            if not title and not artist:
                return json.dumps(
                    {"ok": False, "error": "Şarkı tanınamadı; sesi biraz daha yaklaştırıp tekrar deneyebilirsin."},
                    ensure_ascii=False,
                )
            query = f"{artist} {title}".strip()
            yt_url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
            return json.dumps(
                {
                    "ok": True,
                    "source": "shazamio",
                    "artist": artist,
                    "title": title,
                    "youtube_url": yt_url,
                    "hint": "Şarkının kime ait olduğunu söyle ve isterse YouTube'da arayabileceğini belirt; kullanıcı ara derse window_app(action='open_url', target=youtube_url) ile aç.",
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"Şarkı tanıma hatası: {exc}"}, ensure_ascii=False)
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except Exception:
                pass

    async def listen_system_audio(seconds: int = 7, source: str = "system") -> str:
        dur = max(4, min(int(seconds), 15))
        if shutil.which("notify-send"):
            await _run(f'notify-send -u normal "Zhilly" "Ses dinleniyor ({dur} sn)..."')

        try:
            pcm_bytes = await _record_pcm_chunk(dur, source=source)
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"Ses yakalanamadı: {exc}"}, ensure_ascii=False)

        if len(pcm_bytes) < 16000 * 2 * 2:
            return json.dumps({"ok": False, "error": "Yeterli ses verisi alınamadı."}, ensure_ascii=False)

        if _pcm_rms(pcm_bytes) < 35.0:
            return json.dumps(
                {
                    "ok": False,
                    "error": "Ses algılanamadı (sessiz). Bilgisayarda sesin çaldığından emin ol veya source='mic' ile mikrofondan dinlet.",
                },
                ensure_ascii=False,
            )

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        try:
            with wave.open(wav_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(pcm_bytes)

            transcript = ""
            stt_engine = ""

            def _transcribe_sync() -> tuple[str, str]:
                try:
                    from faster_whisper import WhisperModel

                    model = WhisperModel("base", device="cpu", compute_type="int8")
                    segs, _ = model.transcribe(wav_path)
                    txt = " ".join(s.text.strip() for s in segs if s.text).strip()
                    if txt:
                        return txt, "faster-whisper"
                except Exception:
                    pass

                try:
                    from vosk import KaldiRecognizer, Model, SetLogLevel

                    model_dir = Path.home() / ".cache" / "vosk" / "vosk-model-small-tr-0.3"
                    if model_dir.exists():
                        SetLogLevel(-1)
                        rec = KaldiRecognizer(Model(str(model_dir)), 16000)
                        raw_bytes = pcm_bytes
                        for off in range(0, len(raw_bytes), 4000):
                            rec.AcceptWaveform(raw_bytes[off : off + 4000])
                        txt = str(json.loads(rec.FinalResult()).get("text") or "").strip()
                        if txt:
                            return txt, "vosk"
                except Exception:
                    pass
                return "", ""

            transcript, stt_engine = await asyncio.to_thread(_transcribe_sync)

            song_info = None
            if len(transcript.split()) < 4:
                try:
                    from shazamio import Shazam

                    res = await Shazam().recognize(wav_path)
                    track = (res or {}).get("track") or {}
                    s_title = str(track.get("title") or "").strip()
                    s_artist = str(track.get("subtitle") or "").strip()
                    if s_title or s_artist:
                        song_info = {"artist": s_artist, "title": s_title}
                except Exception:
                    pass

            if not transcript and not song_info:
                return json.dumps(
                    {"ok": False, "error": "Ses yakalandı ancak konuşma veya şarkı çözümlenemedi."},
                    ensure_ascii=False,
                )

            return json.dumps(
                {
                    "ok": True,
                    "source": source,
                    "stt_engine": stt_engine,
                    "transcript": transcript,
                    "song": song_info,
                    "hint": "Dinlenen içeriğin konusunu, söylenenleri veya şarkıyı kullanıcıya anlaşılır şekilde özetleyip açıkla.",
                },
                ensure_ascii=False,
            )
        finally:
            try:
                Path(wav_path).unlink(missing_ok=True)
            except Exception:
                pass

    registry.register(
        "ambient_audio",
        "Arka planda kesintisiz ortam sesi (rain, fireplace, forest, lofi, cafe) veya canlı radyo URL'si çalar / durdurur.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["play", "stop"]},
                "preset_or_url": {"type": "string"},
            },
            "required": ["action"],
        },
        ambient_audio,
    )
    registry.register(
        "identify_song",
        "Çalan şarkıyı dinler (önce sistem medyası, yoksa mikrofondan 6 saniye dinleyerek ShazamIO ile tanır), kime ait olduğunu ve YouTube arama bağlantısını döndürür.",
        {
            "type": "object",
            "properties": {
                "seconds": {"type": "integer", "description": "Mikrofondan dinleme süresi (4-10 saniye, varsayılan 6)"},
                "listen_mic": {"type": "boolean", "description": "True ise bilgisayardaki oynatıcıyı atlayıp doğrudan mikrofonu dinler"},
            },
        },
        identify_song,
    )
    registry.register(
        "listen_system_audio",
        "Bilgisayarın hoparlör çıkışını (veya source='mic' ile mikrofonu) 4-15 saniye dinler; konuşma/konu varsa metne döker, müzik varsa şarkıyı tanır ve açıklamak üzere döndürür.",
        {
            "type": "object",
            "properties": {
                "seconds": {"type": "integer", "description": "Dinleme süresi (4-15 saniye, varsayılan 7)"},
                "source": {"type": "string", "enum": ["system", "mic"], "description": "system (bilgisayar sesi) veya mic (mikrofon)"},
            },
        },
        listen_system_audio,
    )
