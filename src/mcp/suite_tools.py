import asyncio
import json
import shutil
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

from mcp.registry import McpRegistry
from security.guard import SecurityGuard

SCENES_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "scenes.json"
MEETINGS_DIR = Path.home() / ".config" / "xiaozhi-cardputer" / "meetings"
QR_PROFILES_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "qr_profiles.json"
BRIEFING_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "briefing.json"

_DEFAULT_FEEDS = {
    "teknoloji": "https://hnrss.org/frontpage",
    "güvenlik": "https://www.bleepingcomputer.com/feed/",
    "haber": "https://feeds.bbci.co.uk/turkce/rss.xml",
}

_SOCIAL_URLS = {
    "instagram": "https://instagram.com/{}",
    "linkedin": "https://linkedin.com/in/{}",
    "github": "https://github.com/{}",
    "x": "https://x.com/{}",
    "twitter": "https://x.com/{}",
    "telegram": "https://t.me/{}",
    "youtube": "https://youtube.com/@{}",
    "tiktok": "https://tiktok.com/@{}",
}


def _desktop_dir() -> Path:
    d = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
    d.mkdir(parents=True, exist_ok=True)
    return d


async def _run_proc(*args: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace").strip()


def _load_scenes() -> dict[str, list[dict]]:
    if not SCENES_PATH.is_file():
        return {}
    try:
        data = json.loads(SCENES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_scenes(scenes: dict[str, list[dict]]) -> None:
    SCENES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCENES_PATH.write_text(json.dumps(scenes, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_qr_profiles() -> dict[str, Any]:
    if not QR_PROFILES_PATH.is_file():
        return {}
    try:
        data = json.loads(QR_PROFILES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_qr_profiles(data: dict[str, Any]) -> None:
    QR_PROFILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    QR_PROFILES_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_briefing_cfg() -> dict[str, Any]:
    default = {"city": "Istanbul", "feeds": dict(_DEFAULT_FEEDS)}
    if not BRIEFING_PATH.is_file():
        return default
    try:
        data = json.loads(BRIEFING_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return default
        return {
            "city": str(data.get("city") or "Istanbul"),
            "feeds": data.get("feeds") if isinstance(data.get("feeds"), dict) else dict(_DEFAULT_FEEDS),
        }
    except Exception:
        return default


def _save_briefing_cfg(cfg: dict[str, Any]) -> None:
    BRIEFING_PATH.parent.mkdir(parents=True, exist_ok=True)
    BRIEFING_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


async def _fetch_text_url(url: str, timeout: float = 6.0) -> str:
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
        async with session.get(url, headers={"User-Agent": "ZhillyPC/1.0"}) as resp:
            if resp.status >= 400:
                return ""
            return await resp.text(errors="replace")


def _parse_rss_titles(xml_text: str, limit: int = 4) -> list[str]:
    if not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    titles: list[str] = []
    for item in root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry"):
        t_el = item.find("title")
        if t_el is None:
            t_el = item.find("{http://www.w3.org/2005/Atom}title")
        if t_el is not None and (t_el.text or "").strip():
            titles.append(t_el.text.strip())
        if len(titles) >= limit:
            break
    return titles


def _find_vosk_model_dir() -> Path | None:
    vosk_root = Path.home() / ".cache" / "vosk"
    if not vosk_root.is_dir():
        return None
    for cand in sorted(vosk_root.iterdir()):
        if cand.is_dir() and (cand / "conf").is_dir():
            return cand
    return None


def register_suite_tools(
    registry: McpRegistry,
    guard: SecurityGuard,
    on_toast: Callable[[str, str, float, str], None] | None = None,
) -> None:
    meeting_state: dict[str, Any] = {
        "running": False,
        "proc": None,
        "task": None,
        "title": "Toplantı Notu",
        "started_at": 0.0,
        "lines": [],
    }

    async def qr_ops(
        action: str,
        path: str = "",
        text: str = "",
        from_screen: bool = False,
        filename: str = "",
        show_on_screen: bool = True,
        duration: float = 15.0,
    ) -> str:
        if action in ("create", "show"):
            if not text.strip():
                return "Hata: 'text' boş olamaz."
            payload_txt = text.strip()
            saved_msg = ""
            if action == "create":
                try:
                    import qrcode
                except ImportError:
                    return "Hata: 'qrcode' kütüphanesi kurulu değil (pip install qrcode)."
                fname = Path(filename.strip()).name if filename.strip() else time.strftime("zhilly_qr_%Y%m%d_%H%M%S.png")
                if not fname.lower().endswith(".png"):
                    fname += ".png"
                out_path = _desktop_dir() / fname
                img = qrcode.make(payload_txt)
                img.save(out_path)
                saved_msg = f"QR kod Masaüstüne kaydedildi: {out_path}"
            if show_on_screen and on_toast:
                dur = max(3.0, min(30.0, float(duration)))
                preview = payload_txt[:70] + ("..." if len(payload_txt) > 70 else "")
                on_toast("Zhilly QR Kod", preview, dur, payload_txt)
                if saved_msg:
                    return f"{saved_msg}\nEkranda anlık QR kod gösterildi ({dur:.0f}s)."
                return f"Ekranda anlık QR kod gösterildi ({dur:.0f}s): {preview}"
            return saved_msg or "QR kod hazır."

        if action == "read":
            target: Path | None = None
            cleanup = False
            if from_screen:
                from mcp.vision_tools import _take_screenshot

                tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
                tmp.close()
                target = Path(tmp.name)
                cleanup = True
                err = await _take_screenshot(target, "fullscreen")
                if err:
                    target.unlink(missing_ok=True)
                    return err
            else:
                if not path.strip():
                    return "Hata: 'path' veya 'from_screen=true' belirtin."
                target = guard.check_path(path)
                if not target.is_file():
                    return f"Görsel bulunamadı: {target}"

            try:
                if shutil.which("zbarimg"):
                    rc, zout = await _run_proc("zbarimg", "--raw", "-q", str(target))
                    if rc == 0 and zout.strip():
                        return f"QR Kod İçeriği: {zout.strip()}"

                import cv2

                img = cv2.imread(str(target))
                if img is None:
                    return f"Görsel okunamadı: {target}"
                det = cv2.QRCodeDetector()
                val, _, _ = det.detectAndDecode(img)
                if val:
                    return f"QR Kod İçeriği: {val}"
                ok, decoded, _, _ = det.detectAndDecodeMulti(img)
                if ok and decoded:
                    vals = [d for d in decoded if d]
                    if vals:
                        return "QR Kod İçerikleri:\n" + "\n".join(f"- {v}" for v in vals)
                return (
                    "Görselde okunabilir QR kod bulunamadı "
                    "(OpenCV QUIRC eksikse 'sudo apt install zbar-tools' kurabilirsiniz)."
                )
            finally:
                if cleanup and target is not None:
                    target.unlink(missing_ok=True)

        return f"Desteklenmeyen qr_ops eylemi: {action}"

    async def convert_ops(
        action: str,
        input_path: str = "",
        output_path: str = "",
        paths: list[str] | None = None,
        target_format: str = "webp",
        quality: int = 85,
    ) -> str:
        if action == "image_convert":
            if not input_path.strip():
                return "Hata: 'input_path' boş."
            src = guard.check_path(input_path)
            fmt = target_format.strip().lower().lstrip(".")
            if fmt not in ("webp", "png", "jpg", "jpeg"):
                return f"Desteklenmeyen görsel formatı: {fmt}"
            from PIL import Image

            q = max(20, min(100, int(quality)))
            if src.is_dir():
                out_dir = guard.check_path(output_path) if output_path.strip() else src / f"converted_{fmt}"
                out_dir.mkdir(parents=True, exist_ok=True)
                cnt = 0
                for p in sorted(src.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                        im = Image.open(p)
                        if fmt in ("jpg", "jpeg"):
                            im = im.convert("RGB")
                        im.save(out_dir / f"{p.stem}.{fmt}", quality=q)
                        cnt += 1
                return f"{cnt} görsel {fmt.upper()} formatına dönüştürüldü: {out_dir}"
            if not src.is_file():
                return f"Dosya bulunamadı: {src}"
            dst = guard.check_path(output_path) if output_path.strip() else src.with_suffix(f".{fmt}")
            im = Image.open(src)
            if fmt in ("jpg", "jpeg"):
                im = im.convert("RGB")
            im.save(dst, quality=q)
            return f"Dönüştürüldü: {dst}"

        if action == "extract_audio":
            if not shutil.which("ffmpeg"):
                return "Hata: 'ffmpeg' kurulu değil."
            src = guard.check_path(input_path)
            if not src.is_file():
                return f"Video dosyası bulunamadı: {src}"
            dst = guard.check_path(output_path) if output_path.strip() else src.with_suffix(".mp3")
            rc, out = await _run_proc("ffmpeg", "-y", "-i", str(src), "-vn", "-q:a", "2", str(dst))
            return f"Ses ayrıştırıldı: {dst}" if rc == 0 and dst.exists() else f"Hata: {out[:200]}"

        if action == "merge_pdf":
            if not shutil.which("pdfunite"):
                return "Hata: 'pdfunite' kurulu değil (poppler-utils gerekli)."
            if not paths or len(paths) < 2:
                return "Hata: Birleştirmek için en az 2 PDF yolu ('paths') verin."
            checked = [str(guard.check_path(p)) for p in paths]
            dst = guard.check_path(output_path) if output_path.strip() else _desktop_dir() / time.strftime("birlesik_%Y%m%d_%H%M%S.pdf")
            rc, out = await _run_proc("pdfunite", *checked, str(dst))
            return f"{len(checked)} PDF birleştirildi: {dst}" if rc == 0 and dst.exists() else f"Hata: {out[:200]}"

        if action == "compress_pdf":
            if not shutil.which("gs"):
                return "Hata: 'gs' (Ghostscript) kurulu değil."
            src = guard.check_path(input_path)
            if not src.is_file():
                return f"PDF bulunamadı: {src}"
            dst = guard.check_path(output_path) if output_path.strip() else src.with_name(f"{src.stem}_compressed.pdf")
            rc, out = await _run_proc(
                "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
                "-dPDFSETTINGS=/ebook", "-dNOPAUSE", "-dQUIET", "-dBATCH",
                f"-sOutputFile={dst}", str(src),
            )
            if rc == 0 and dst.exists():
                before_kb = src.stat().st_size / 1024
                after_kb = dst.stat().st_size / 1024
                return f"PDF sıkıştırıldı: {dst} ({before_kb:.0f} KB -> {after_kb:.0f} KB)"
            return f"Hata: {out[:200]}"

        return f"Desteklenmeyen convert_ops eylemi: {action}"

    async def meeting_notes(action: str, title: str = "Toplantı Notu") -> str:
        if action == "status":
            if not meeting_state["running"]:
                return "Aktif toplantı/ders dinleme oturumu yok."
            elapsed = int(time.monotonic() - meeting_state["started_at"])
            return f"Dinleniyor: '{meeting_state['title']}' | Süre: {elapsed}s | Satır: {len(meeting_state['lines'])}"

        if action == "start":
            if meeting_state["running"]:
                return f"Zaten aktif bir oturum var: '{meeting_state['title']}'."
            model_dir = _find_vosk_model_dir()
            if not model_dir:
                return "Hata: ~/.cache/vosk altında Vosk modeli bulunamadı."
            if not shutil.which("parec"):
                return "Hata: Sistem sesi dinlemek için 'parec' kurulu değil."

            from vosk import KaldiRecognizer, Model

            model = Model(str(model_dir))
            rec = KaldiRecognizer(model, 16000)

            cmd = ["parec", "--format=s16le", "--rate=16000", "--channels=1"]
            if shutil.which("pactl"):
                rc, def_sink = await _run_proc("pactl", "get-default-sink")
                if rc == 0 and def_sink:
                    cmd += ["--device", f"{def_sink.strip()}.monitor"]

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            meeting_state["running"] = True
            meeting_state["proc"] = proc
            meeting_state["title"] = title.strip() or "Toplantı Notu"
            meeting_state["started_at"] = time.monotonic()
            meeting_state["lines"] = []

            async def _reader() -> None:
                try:
                    while meeting_state["running"] and proc.stdout is not None:
                        chunk = await proc.stdout.read(3200)
                        if not chunk:
                            break
                        if rec.AcceptWaveform(chunk):
                            res = json.loads(rec.Result())
                            txt = (res.get("text") or "").strip()
                            if txt:
                                ts = time.strftime("%H:%M:%S")
                                meeting_state["lines"].append(f"- [{ts}] {txt}")
                except asyncio.CancelledError:
                    pass
                finally:
                    fin = json.loads(rec.FinalResult())
                    ftxt = (fin.get("text") or "").strip()
                    if ftxt:
                        ts = time.strftime("%H:%M:%S")
                        meeting_state["lines"].append(f"- [{ts}] {ftxt}")

            meeting_state["task"] = asyncio.create_task(_reader())
            return f"Toplantı/ders dinleme başlatıldı: '{meeting_state['title']}'. Bitirmek için stop deyin."

        if action == "stop":
            if not meeting_state["running"]:
                return "Aktif toplantı/ders dinleme oturumu yok."
            meeting_state["running"] = False
            proc = meeting_state.get("proc")
            if proc is not None and proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    proc.kill()
            task = meeting_state.get("task")
            if task is not None:
                try:
                    await asyncio.wait_for(task, timeout=2.0)
                except Exception:
                    task.cancel()

            lines = list(meeting_state["lines"])
            MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
            out_md = MEETINGS_DIR / time.strftime("meeting_%Y%m%d_%H%M%S.md")
            content = f"# {meeting_state['title']}\n\n" + ("\n".join(lines) if lines else "_(Konuşma algılanamadı)_") + "\n"
            out_md.write_text(content, encoding="utf-8")
            preview = "\n".join(lines[-25:]) if lines else "(Konuşma algılanamadı)"
            return f"Toplantı kaydı kaydedildi: {out_md}\n\nTranskript:\n{preview}"

        return f"Desteklenmeyen meeting_notes eylemi: {action}"

    async def custom_scene(action: str, name: str = "", steps: list[dict] | None = None) -> str:
        scenes = _load_scenes()
        key = name.strip().lower()

        if action == "list":
            if not scenes:
                return "Kayıtlı özel sahne yok."
            return "Kayıtlı özel sahneler:\n" + "\n".join(f"- {k} ({len(v)} adım)" for k, v in scenes.items())

        if action == "save":
            if not key or not steps:
                return "Hata: 'name' ve 'steps' ([{\"tool\": ..., \"args\": {...}}]) gerekli."
            scenes[key] = steps
            _save_scenes(scenes)
            return f"Özel sahne kaydedildi: '{key}' ({len(steps)} adım)."

        if action == "delete":
            if key not in scenes:
                return f"Sahne bulunamadı: '{key}'"
            del scenes[key]
            _save_scenes(scenes)
            return f"Özel sahne silindi: '{key}'"

        if action == "run":
            if key not in scenes:
                return f"Sahne bulunamadı: '{key}'"
            results: list[str] = []
            for idx, st in enumerate(scenes[key], start=1):
                tname = str(st.get("tool") or "").strip()
                targs = st.get("args") or {}
                resp = await registry.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": f"scene_{idx}",
                        "method": "tools/call",
                        "params": {"name": tname, "arguments": targs},
                    }
                )
                txt = "\n".join(
                    str(c.get("text", ""))
                    for c in ((resp or {}).get("result") or {}).get("content") or []
                )
                results.append(f"{idx}. {tname}: {txt[:180]}")
            return f"Sahne çalıştırıldı ('{key}'):\n" + "\n".join(results)

        return f"Desteklenmeyen custom_scene eylemi: {action}"

    async def hud_overlay(text: str, title: str = "Zhilly HUD", duration: float = 6.0) -> str:
        msg = text.strip()
        if not msg:
            return "Hata: 'text' boş."
        dur = max(1.5, min(20.0, float(duration)))
        if on_toast:
            on_toast(title.strip() or "Zhilly HUD", msg, dur, "")
            return f"HUD katmanında gösterildi ({dur:.0f}s): {msg[:120]}"
        if shutil.which("notify-send"):
            await _run_proc("notify-send", "-t", str(int(dur * 1000)), title, msg)
            return f"Bildirim olarak gösterildi: {msg[:120]}"
        return msg

    async def qr_share(
        kind: str,
        name: str = "",
        phone: str = "",
        email: str = "",
        company: str = "",
        title: str = "",
        url: str = "",
        ssid: str = "",
        password: str = "",
        security: str = "WPA",
        platform: str = "",
        handle: str = "",
        save: bool = False,
        duration: float = 20.0,
    ) -> str:
        profiles = _load_qr_profiles()
        k = kind.strip().lower()
        dur = max(5.0, min(45.0, float(duration)))

        if k == "list":
            if not profiles:
                return "Kayıtlı kartvizit/Wi-Fi/sosyal profil yok."
            return "Kayıtlı QR profilleri:\n" + json.dumps(profiles, indent=2, ensure_ascii=False)

        if k == "wifi":
            saved_wifi = profiles.get("wifi") or {}
            w_ssid = ssid.strip() or str(saved_wifi.get("ssid", ""))
            w_pass = password if password != "" else str(saved_wifi.get("password", ""))
            w_sec = (security or saved_wifi.get("security") or "WPA").strip().upper()
            if not w_ssid and shutil.which("nmcli"):
                rc, out = await _run_proc("nmcli", "-t", "-f", "active,ssid", "dev", "wifi")
                if rc == 0:
                    for line in out.splitlines():
                        if line.startswith("yes:") or line.startswith("evet:"):
                            w_ssid = line.split(":", 1)[1].strip()
                            break
            if w_ssid and not w_pass and shutil.which("nmcli"):
                rc, psk = await _run_proc("nmcli", "-s", "-g", "802-11-wireless-security.psk", "connection", "show", w_ssid)
                if rc == 0 and psk.strip():
                    w_pass = psk.strip()
            if not w_ssid:
                return "Hata: Wi-Fi ağı (SSID) bulunamadı; 'ssid' ve 'password' verin."
            if save or (ssid.strip() and password):
                profiles["wifi"] = {"ssid": w_ssid, "password": w_pass, "security": w_sec}
                _save_qr_profiles(profiles)
            sec_tag = "nopass" if not w_pass else w_sec
            qr_payload = f"WIFI:T:{sec_tag};S:{w_ssid};P:{w_pass};;"
            if on_toast:
                on_toast("Zhilly Wi-Fi QR", f"Ağ: {w_ssid}", dur, qr_payload)
                return f"Wi-Fi QR kodu ekranda gösterildi ({dur:.0f}s): {w_ssid}"
            return f"Wi-Fi QR hazır: {qr_payload}"

        if k == "vcard":
            vc = dict(profiles.get("vcard") or {})
            for fld, val in (("name", name), ("phone", phone), ("email", email), ("company", company), ("title", title), ("url", url)):
                if val.strip():
                    vc[fld] = val.strip()
            if not vc.get("name"):
                return "Hata: Kartvizit için en azından 'name' (ad soyad) gerekli."
            if save or any(v.strip() for v in (name, phone, email, company, title, url)):
                profiles["vcard"] = vc
                _save_qr_profiles(profiles)
            lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{vc['name']}"]
            if vc.get("company"):
                lines.append(f"ORG:{vc['company']}")
            if vc.get("title"):
                lines.append(f"TITLE:{vc['title']}")
            if vc.get("phone"):
                lines.append(f"TEL:{vc['phone']}")
            if vc.get("email"):
                lines.append(f"EMAIL:{vc['email']}")
            if vc.get("url"):
                lines.append(f"URL:{vc['url']}")
            lines.append("END:VCARD")
            qr_payload = "\n".join(lines)
            if on_toast:
                on_toast("Zhilly Kartvizit", f"{vc['name']}\n{vc.get('phone', vc.get('email', ''))}", dur, qr_payload)
                return f"Kartvizit QR kodu ekranda gösterildi ({dur:.0f}s): {vc['name']}"
            return f"Kartvizit QR hazır:\n{qr_payload}"

        if k in ("social", *_SOCIAL_URLS.keys()):
            plat = (platform.strip().lower() if k == "social" else k)
            socials = dict(profiles.get("social") or {})
            raw_h = (handle or url).strip() or str(socials.get(plat, ""))
            if not raw_h:
                return f"Hata: '{plat}' için kullanıcı adı ('handle') veya URL kayıtlı değil."
            if raw_h.startswith(("http://", "https://")):
                final_url = raw_h
            elif plat in _SOCIAL_URLS:
                final_url = _SOCIAL_URLS[plat].format(raw_h.lstrip("@"))
            else:
                final_url = f"https://{raw_h}"
            if save or (handle or url).strip():
                socials[plat] = final_url
                profiles["social"] = socials
                _save_qr_profiles(profiles)
            if on_toast:
                on_toast(f"Zhilly // {plat.title()}", final_url, dur, final_url)
                return f"{plat.title()} QR kodu ekranda gösterildi ({dur:.0f}s): {final_url}"
            return f"{plat.title()} QR hazır: {final_url}"

        return f"Desteklenmeyen qr_share türü: {kind}"

    async def briefing_ops(
        action: str = "briefing",
        city: str = "",
        feed_name: str = "",
        feed_url: str = "",
        limit: int = 4,
    ) -> str:
        cfg = _load_briefing_cfg()
        if action == "set_city":
            if not city.strip():
                return "Hata: 'city' boş olamaz."
            cfg["city"] = city.strip()
            _save_briefing_cfg(cfg)
            return f"Brifing şehri güncellendi: {cfg['city']}"

        if action == "add_feed":
            if not feed_name.strip() or not feed_url.strip():
                return "Hata: 'feed_name' ve 'feed_url' gerekli."
            cfg["feeds"][feed_name.strip().lower()] = feed_url.strip()
            _save_briefing_cfg(cfg)
            return f"RSS kaynağı eklendi: {feed_name.strip().lower()} -> {feed_url.strip()}"

        if action == "remove_feed":
            k = feed_name.strip().lower()
            if k not in cfg["feeds"]:
                return f"Kaynak bulunamadı: {k}"
            del cfg["feeds"][k]
            _save_briefing_cfg(cfg)
            return f"RSS kaynağı silindi: {k}"

        if action == "config":
            return json.dumps(cfg, indent=2, ensure_ascii=False)

        target_city = city.strip() or cfg["city"]
        lim = max(1, min(10, int(limit)))

        async def _get_weather() -> str:
            q_city = urllib.parse.quote(target_city)
            raw = await _fetch_text_url(f"https://wttr.in/{q_city}?format=%C+%t+%w&lang=tr", timeout=5.0)
            if not raw:
                return f"{target_city}: Hava durumu alınamadı."
            return f"{target_city}: {raw.strip()}"

        async def _get_feeds() -> list[str]:
            feeds = {feed_name.strip().lower(): feed_url.strip()} if feed_url.strip() else cfg["feeds"]
            if not feeds:
                return []
            names = list(feeds.keys())
            xmls = await asyncio.gather(*(_fetch_text_url(feeds[n], timeout=6.0) for n in names), return_exceptions=True)
            out_lines: list[str] = []
            for n, x in zip(names, xmls):
                if isinstance(x, Exception) or not isinstance(x, str):
                    continue
                titles = _parse_rss_titles(x, limit=lim)
                if titles:
                    out_lines.append(f"[{n.upper()}]")
                    out_lines.extend(f"  • {t}" for t in titles)
            return out_lines

        if action == "weather":
            return await _get_weather()

        if action == "news":
            lines = await _get_feeds()
            return "\n".join(lines) if lines else "RSS kaynaklarından haber alınamadı."

        if action == "briefing":
            weather_res, feed_lines = await asyncio.gather(_get_weather(), _get_feeds())
            parts = [
                f"=== Sabah Brifingi ({time.strftime('%d.%m.%Y %H:%M')}) ===",
                f"Hava Durumu -> {weather_res}",
            ]
            if feed_lines:
                parts.append("\nGüncel Başlıklar:")
                parts.extend(feed_lines)
            from mcp.notes_tools import NOTES_PATH

            if NOTES_PATH.is_file():
                try:
                    notes = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
                    if isinstance(notes, list) and notes:
                        parts.append(f"\nNotlar: {len(notes)} kayıtlı notun var.")
                except Exception:
                    pass
            return "\n".join(parts)

        return f"Desteklenmeyen briefing_ops eylemi: {action}"

    registry.register(
        "qr_ops",
        "Anlık olarak ekranda QR kod gösterir (show), Masaüstüne QR kod PNG oluşturur (create) veya görselden/ekrandan QR kod okur (read).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["show", "create", "read"]},
                "path": {"type": "string"},
                "text": {"type": "string"},
                "from_screen": {"type": "boolean"},
                "filename": {"type": "string"},
                "show_on_screen": {"type": "boolean"},
                "duration": {"type": "number"},
            },
            "required": ["action"],
        },
        qr_ops,
    )
    registry.register(
        "convert_ops",
        "Görsel formatı dönüştürür/sıkıştırır (image_convert), videodan MP3 çıkarır (extract_audio), PDF birleştirir (merge_pdf) veya sıkıştırır (compress_pdf).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["image_convert", "extract_audio", "merge_pdf", "compress_pdf"]},
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "paths": {"type": "array", "items": {"type": "string"}},
                "target_format": {"type": "string"},
                "quality": {"type": "integer"},
            },
            "required": ["action"],
        },
        convert_ops,
    )
    registry.register(
        "meeting_notes",
        "Sistem sesini canlı dinleyip Vosk ile zaman damgalı toplantı/ders notu çıkarır (start, stop, status).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "stop", "status"]},
                "title": {"type": "string"},
            },
            "required": ["action"],
        },
        meeting_notes,
    )
    registry.register(
        "custom_scene",
        "Birden fazla MCP aracını tek isim altında kaydedip (save) tek komutla çalıştıran (run, list, delete) özel sesli makro/sahne sistemi.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["save", "run", "list", "delete"]},
                "name": {"type": "string"},
                "steps": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["action"],
        },
        custom_scene,
    )
    registry.register(
        "hud_overlay",
        "Oyun veya tam ekran uygulamalarda Alt+Tab yapmadan Cyber-Visor üzerinde anlık çeviri/ipucu katmanı gösterir.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "title": {"type": "string"},
                "duration": {"type": "number"},
            },
            "required": ["text"],
        },
        hud_overlay,
    )
    registry.register(
        "qr_share",
        "Kartvizit (vcard), Wi-Fi şifresi (wifi) veya Instagram/LinkedIn/GitHub/X/Telegram/YouTube profili için kalıcı profil kaydeder ve ekranda anlık QR kod gösterir.",
        {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["vcard", "wifi", "social", "instagram", "linkedin", "github", "x", "telegram", "youtube", "list"]},
                "name": {"type": "string"},
                "phone": {"type": "string"},
                "email": {"type": "string"},
                "company": {"type": "string"},
                "title": {"type": "string"},
                "url": {"type": "string"},
                "ssid": {"type": "string"},
                "password": {"type": "string"},
                "security": {"type": "string"},
                "platform": {"type": "string"},
                "handle": {"type": "string"},
                "save": {"type": "boolean"},
                "duration": {"type": "number"},
            },
            "required": ["kind"],
        },
        qr_share,
    )
    registry.register(
        "briefing_ops",
        "Şehir hava durumu, RSS haber/teknoloji/güvenlik başlıkları ve notlardan oluşan günlük brifing verir; şehir ve RSS kaynaklarını yönetir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["briefing", "weather", "news", "set_city", "add_feed", "remove_feed", "config"]},
                "city": {"type": "string"},
                "feed_name": {"type": "string"},
                "feed_url": {"type": "string"},
                "limit": {"type": "integer"},
            },
        },
        briefing_ops,
    )
