import asyncio
import os
import shlex
import shutil

from pathlib import Path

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

    async def clipboard_ops(action: str, text: str = "") -> str:
        if action == "get":
            out = await _run("qdbus org.kde.klipper /klipper getClipboardContents")
            return out[:3000] if out else "(Pano boş)"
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
            return "Metin panoya kopyalandı."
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
        "KDE Klipper panosundan metin okur veya panoya metin kopyalar.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set"]},
                "text": {"type": "string"},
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
