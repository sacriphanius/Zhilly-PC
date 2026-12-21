import asyncio
import base64
import csv
import io
import json
import os
import shutil
import signal
import tempfile
import time
from pathlib import Path

from mcp.registry import McpRegistry
from security.guard import SecurityGuard


async def _run_exec(*args: str) -> tuple[int, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out or b""


async def _take_screenshot(out_path: Path, mode: str = "fullscreen") -> str | None:
    if shutil.which("scrot"):
        args = ["scrot", "-u", "-o", str(out_path)] if mode == "active" else ["scrot", "-o", str(out_path)]
        rc, _ = await _run_exec(*args)
        if rc == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return None
    if shutil.which("spectacle"):
        flag = "-a" if mode == "active" else "-f"
        rc, _ = await _run_exec("spectacle", "-b", "-n", flag, "-o", str(out_path))
        if rc == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return None
    return "Hata: Ekran görüntüsü alınamadı ('scrot' veya 'spectacle' başarısız)."


async def _ocr_words(img_path: Path) -> list[dict]:
    rc, out = await _run_exec(
        "tesseract",
        str(img_path),
        "stdout",
        "-l",
        "tur+eng",
        "--psm",
        "11",
        "tsv",
    )
    if rc != 0 or not out:

        rc, out = await _run_exec("tesseract", str(img_path), "stdout", "--psm", "11", "tsv")
        if rc != 0 or not out:
            return []

    words = []
    reader = csv.DictReader(io.StringIO(out.decode("utf-8", errors="replace")), delimiter="\t")
    for row in reader:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            conf = float(row.get("conf", -1))
            if conf < 30:
                continue
            x = int(row["left"]) + int(row["width"]) // 2
            y = int(row["top"]) + int(row["height"]) // 2
            words.append({"text": text, "x": x, "y": y, "line": (row.get("block_num"), row.get("par_num"), row.get("line_num"))})
        except (ValueError, KeyError):
            continue
    return words


def _extract_edge_strokes(img_path: Path, max_dim: int = 160) -> tuple[list[list[tuple[int, int]]], int, int]:
    from PIL import Image, ImageFilter

    img = Image.open(img_path).convert("L")
    img.thumbnail((max_dim, max_dim))
    w, h = img.size
    raw_pix = img.load()
    dark_pts = {(x, y) for y in range(1, h - 1) for x in range(1, w - 1) if raw_pix[x, y] < 160}
    ratio = len(dark_pts) / max(1, w * h)

    if 0.005 <= ratio <= 0.40:
        pts = dark_pts
    else:
        edges = img.filter(ImageFilter.FIND_EDGES)
        pix = edges.load()
        pts = {(x, y) for y in range(1, h - 1) for x in range(1, w - 1) if pix[x, y] > 50}

    strokes: list[list[tuple[int, int]]] = []
    neighbors = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))
    while pts and len(strokes) < 280:
        cur = pts.pop()
        stroke = [cur]
        while True:
            nxt = None
            for dx, dy in neighbors:
                cand = (cur[0] + dx, cur[1] + dy)
                if cand in pts:
                    nxt = cand
                    break
            if nxt is None:
                break
            pts.remove(nxt)
            stroke.append(nxt)
            cur = nxt
        if len(stroke) >= 4:
            sampled = stroke[::3]
            if sampled[-1] != stroke[-1]:
                sampled.append(stroke[-1])
            strokes.append(sampled)
    return strokes, w, h


async def _replay_strokes(strokes: list[list[tuple[int, int]]], step_delay: float = 0.006) -> None:
    cmds: list[str] = []
    for stroke in strokes:
        if len(stroke) < 2:
            continue
        sx, sy = stroke[0]
        cmds.append(f"mousemove {sx} {sy}")
        cmds.append("sleep 0.015")
        cmds.append("mousedown 1")
        cmds.append("sleep 0.015")
        for px, py in stroke[1:]:
            cmds.append(f"mousemove {px} {py}")
            cmds.append(f"sleep {step_delay}")
        cmds.append("mouseup 1")
        cmds.append("sleep 0.015")

    proc = await asyncio.create_subprocess_exec(
        "xdotool", "-",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.communicate(("\n".join(cmds) + "\n").encode("utf-8"))


def register_vision_tools(registry: McpRegistry, guard: SecurityGuard | None = None) -> None:
    async def take_screenshot(mode: str = "fullscreen", filename: str = "") -> str:
        desktop = Path.home() / "Masaüstü"
        if not desktop.exists():
            desktop = Path.home() / "Desktop"
        desktop.mkdir(parents=True, exist_ok=True)
        if filename.strip():
            safe_name = Path(filename.strip()).name
            if not safe_name.lower().endswith(".png"):
                safe_name += ".png"
        else:
            safe_name = time.strftime("ekran_goruntusu_%Y%m%d_%H%M%S.png")
        out_path = desktop / safe_name
        err = await _take_screenshot(out_path, mode)
        if err:
            return err
        return f"Ekran görüntüsü Masaüstüne kaydedildi: {out_path}"

    async def capture_screen(mode: str = "fullscreen") -> str:
        win_title = ""
        if shutil.which("xdotool"):
            _, out = await _run_exec("xdotool", "getactivewindow", "getwindowname")
            win_title = out.decode("utf-8", errors="replace").strip()
        text = await read_screen(mode=mode)
        if win_title:
            return f"Aktif pencere: {win_title}\n\nEkrandaki yazılar:\n{text}"
        return f"Ekrandaki yazılar:\n{text}"

    async def capture_camera(device: str = "/dev/video0") -> str:
        if not Path(device).exists():
            return f"Hata: Kamera aygıtı bulunamadı: {device}"
        if not shutil.which("ffmpeg"):
            return "Hata: Kamera yakalama için 'ffmpeg' bulunamadı."

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            rc, _ = await _run_exec(
                "ffmpeg", "-y", "-f", "v4l2", "-i", device,
                "-frames:v", "1", "-vf", "scale='min(1280,iw)':-1", str(out_path),
            )
            if rc != 0 or not out_path.exists():
                return "Hata: Kameradan kare alınamadı."
            b64 = base64.b64encode(out_path.read_bytes()).decode("ascii")
            return f"data:image/jpeg;base64,{b64[:2000]}... (toplam {len(b64)} karakter)"
        finally:
            out_path.unlink(missing_ok=True)

    async def read_screen(mode: str = "fullscreen", region: str = "full") -> str:
        if not shutil.which("tesseract"):
            return "Hata: Ekran okumak için 'tesseract' kurulu değil (sudo apt install tesseract-ocr tesseract-ocr-tur)."
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            err = await _take_screenshot(out_path, mode)
            if err:
                return err
            words = await _ocr_words(out_path)
            if not words:
                return "Ekranda okunabilir metin bulunamadı."

            if region != "full":
                from PIL import Image
                w_img, h_img = Image.open(out_path).size
                if region == "right":
                    words = [w for w in words if w["x"] >= int(w_img * 0.32)]
                elif region == "left":
                    words = [w for w in words if w["x"] < int(w_img * 0.35)]
                elif region == "bottom":
                    words = [w for w in words if w["y"] >= int(h_img * 0.45)]
                if not words:
                    return f"Seçilen bölgede ({region}) okunabilir metin bulunamadı."

            lines: dict[tuple, list[str]] = {}
            for w in words:
                lines.setdefault(w["line"], []).append(w["text"])
            joined = "\n".join(" ".join(toks) for toks in lines.values())
            if len(joined) > 3500:
                return joined[:1000] + "\n...\n" + joined[-2400:]
            return joined
        finally:
            out_path.unlink(missing_ok=True)

    async def click_text(query: str, index: int = 1, double_click: bool = False) -> str:
        if not shutil.which("tesseract"):
            return "Hata: 'tesseract' kurulu değil (sudo apt install tesseract-ocr tesseract-ocr-tur)."
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            err = await _take_screenshot(out_path, "fullscreen")
            if err:
                return err
            words = await _ocr_words(out_path)
            q_low = query.strip().lower()
            matches = [w for w in words if q_low in w["text"].lower()]
            if not matches:

                lines: dict[tuple, list[dict]] = {}
                for w in words:
                    lines.setdefault(w["line"], []).append(w)
                for toks in lines.values():
                    line_txt = " ".join(t["text"] for t in toks).lower()
                    if q_low in line_txt:
                        mid = toks[len(toks) // 2]
                        matches.append({"text": line_txt, "x": mid["x"], "y": mid["y"]})

            if not matches or index < 1 or index > len(matches):
                return f"Ekranda '{query}' bulunamadı (eşleşme sayısı: {len(matches)})."

            target = matches[index - 1]
            btn_args = ["xdotool", "mousemove", str(target["x"]), str(target["y"]), "click"]
            if double_click:
                btn_args += ["--repeat", "2", "1"]
            else:
                btn_args += ["1"]
            await _run_exec(*btn_args)
            return json.dumps(
                {"clicked": target["text"], "x": target["x"], "y": target["y"]},
                ensure_ascii=False,
            )
        finally:
            out_path.unlink(missing_ok=True)

    async def drag_mouse(x1: int, y1: int, x2: int, y2: int) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        await _run_exec(
            "xdotool", "mousemove", str(x1), str(y1),
            "mousedown", "1", "mousemove", str(x2), str(y2), "mouseup", "1",
        )
        return f"Fare sürüklendi: ({x1},{y1}) -> ({x2},{y2})"

    async def draw_sketch(image_path: str, scale: float = 0.45) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        target = guard.check_path(image_path) if guard else Path(image_path).expanduser().resolve()
        if not target.is_file():
            return f"Görsel dosyası bulunamadı: {target}"
        strokes, iw, ih = _extract_edge_strokes(target)
        if not strokes:
            return "Görselde çizilecek belirgin kenar/kontur bulunamadı."

        _, geo = await _run_exec("xdotool", "getdisplaygeometry")
        parts = geo.decode("utf-8", errors="replace").split()
        sw, sh = (int(parts[0]), int(parts[1])) if len(parts) == 2 else (1920, 1080)
        factor = min((sw * scale) / max(1, iw), (sh * scale) / max(1, ih))
        ox = int((sw - iw * factor) / 2)
        oy = int((sh - ih * factor) / 2)

        screen_strokes = [
            [(ox + int(px * factor), oy + int(py * factor)) for px, py in stroke]
            for stroke in strokes
        ]
        await _replay_strokes(screen_strokes, step_delay=0.006)
        return f"Eskiz tuvalde çizildi ({len(screen_strokes)} fırça darbesi)."

    async def draw_path(paths: list[list[list[int]]]) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        screen_strokes = [
            [(int(pt[0]), int(pt[1])) for pt in path if len(pt) >= 2]
            for path in paths
        ]
        screen_strokes = [s for s in screen_strokes if len(s) >= 2]
        if not screen_strokes:
            return "Çizilecek geçerli koordinat yolu bulunamadı."
        await _replay_strokes(screen_strokes, step_delay=0.008)
        return f"Şekil tuvalde çizildi ({len(screen_strokes)} yol)."

    rec_state: dict = {"proc": None, "path": None, "started_at": 0.0, "kind": ""}

    async def screen_record(action: str, audio_source: str = "system") -> str:
        if not shutil.which("ffmpeg"):
            return "Hata: Kayıt için 'ffmpeg' kurulu değil (sudo apt install ffmpeg)."

        if action == "status":
            proc = rec_state["proc"]
            if proc is not None and proc.returncode is None:
                elapsed = int(time.monotonic() - rec_state["started_at"])
                return f"Kayıt sürüyor ({rec_state['kind']}, {elapsed} sn): {rec_state['path']}"
            return "Şu an aktif bir kayıt yok."

        if action == "stop":
            proc = rec_state["proc"]
            if proc is None or proc.returncode is not None:
                rec_state["proc"] = None
                return "Durdurulacak aktif bir kayıt yok."
            try:
                proc.send_signal(signal.SIGINT)
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception:
                proc.terminate()
                await proc.wait()
            saved = rec_state["path"]
            elapsed = int(time.monotonic() - rec_state["started_at"])
            rec_state["proc"] = None
            return f"Kayıt tamamlandı ({elapsed} sn): {saved}"

        if action in ("start_video", "start_audio"):
            proc = rec_state["proc"]
            if proc is not None and proc.returncode is None:
                return f"Zaten aktif bir kayıt var: {rec_state['path']}"

            out_dir = Path.home() / ("Videolar" if action == "start_video" else "Müzik")
            if not out_dir.exists():
                out_dir = Path.home() / ("Videos" if action == "start_video" else "Music")
            if not out_dir.exists():
                out_dir = Path.home()

            stamp = time.strftime("%Y%m%d_%H%M%S")
            ext = "mp4" if action == "start_video" else "mp3"
            out_file = out_dir / f"zhilly_{stamp}.{ext}"

            audio_in = "default"
            if audio_source == "system" and shutil.which("pactl"):
                _, sink_raw = await _run_exec("pactl", "get-default-sink")
                sink = sink_raw.decode("utf-8", errors="replace").strip()
                if sink:
                    audio_in = f"{sink}.monitor"

            if action == "start_video":
                display = os.environ.get("DISPLAY", ":0.0")
                geo_str = "1920x1080"
                if shutil.which("xdotool"):
                    _, geo = await _run_exec("xdotool", "getdisplaygeometry")
                    parts = geo.decode("utf-8", errors="replace").split()
                    if len(parts) == 2:
                        geo_str = f"{parts[0]}x{parts[1]}"
                cmd = [
                    "ffmpeg", "-y",
                    "-f", "x11grab", "-framerate", "30", "-video_size", geo_str, "-i", display,
                    "-f", "pulse", "-i", audio_in,
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(out_file),
                ]
            else:
                cmd = [
                    "ffmpeg", "-y", "-f", "pulse", "-i", audio_in,
                    "-c:a", "libmp3lame", "-q:a", "4", str(out_file),
                ]

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            rec_state.update(proc=proc, path=str(out_file), started_at=time.monotonic(), kind=action)
            return f"Kayıt başlatıldı ({action}, ses={audio_source}): {out_file}"

        return f"Desteklenmeyen screen_record eylemi: {action}"

    def _dms_to_deg(vals, ref: str) -> float | None:
        try:
            d, m, s = [float(x) for x in vals]
            deg = d + m / 60.0 + s / 3600.0
            return -deg if ref in ("S", "W") else deg
        except Exception:
            return None

    def read_exif(path: str) -> str:
        from PIL import ExifTags, Image

        target = guard.check_path(path) if guard else Path(path).expanduser().resolve()
        if not target.is_file():
            return f"Dosya bulunamadı: {target}"

        img = Image.open(target)
        info_out: dict = {
            "file": str(target),
            "format": img.format,
            "size": f"{img.width}x{img.height}",
            "device": {},
            "datetime": {},
            "camera_settings": {},
            "gps": {},
            "hidden_messages": {},
            "warnings": [],
        }

        msg_tags = {
            "UserComment", "ImageDescription", "Artist", "Copyright",
            "XPComment", "XPTitle", "XPSubject", "XPAuthor",
        }

        for k, v in (img.info or {}).items():
            if k in ("icc_profile", "exif", "photoshop", "xmp"):
                continue
            val = v.decode("utf-8", errors="replace").strip() if isinstance(v, bytes) else str(v).strip()
            if val:
                info_out["hidden_messages"][f"info.{k}"] = val[:1000]

        exif = img.getexif()
        if exif:
            for tag_id, val in exif.items():
                name = ExifTags.TAGS.get(tag_id, str(tag_id))
                if name in ("Make", "Model", "LensModel", "Software"):
                    info_out["device"][name] = str(val).strip()
                elif name in ("DateTimeOriginal", "DateTime", "DateTimeDigitized"):
                    info_out["datetime"][name] = str(val).strip()
                elif name in msg_tags:
                    if isinstance(val, bytes):
                        txt = val.replace(b"\x00", b"").decode("utf-8", errors="replace").strip()
                    else:
                        txt = str(val).strip()
                    if txt and txt.upper() != "ASCII":
                        info_out["hidden_messages"][name] = txt[:1000]

            try:
                exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
                for tag_id, val in exif_ifd.items():
                    name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    if name in ("DateTimeOriginal", "DateTimeDigitized", "OffsetTimeOriginal"):
                        info_out["datetime"][name] = str(val).strip()
                    elif name in ("ISOSpeedRatings", "FNumber", "ExposureTime", "FocalLength", "Flash"):
                        info_out["camera_settings"][name] = str(val)
                    elif name == "LensModel":
                        info_out["device"]["LensModel"] = str(val).strip()
                    elif name == "UserComment":
                        raw = val[8:] if isinstance(val, bytes) and val.startswith((b"ASCII\x00\x00\x00", b"UNICODE\x00")) else val
                        txt = raw.replace(b"\x00", b"").decode("utf-8", errors="replace").strip() if isinstance(raw, bytes) else str(raw).strip()
                        if txt:
                            info_out["hidden_messages"]["UserComment"] = txt[:1000]
            except Exception:
                pass

            try:
                gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
                if gps_ifd:
                    gps_map = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                    lat = _dms_to_deg(gps_map.get("GPSLatitude"), gps_map.get("GPSLatitudeRef", "N"))
                    lon = _dms_to_deg(gps_map.get("GPSLongitude"), gps_map.get("GPSLongitudeRef", "E"))
                    if lat is not None and lon is not None:
                        info_out["gps"] = {
                            "latitude": round(lat, 6),
                            "longitude": round(lon, 6),
                            "maps_url": f"https://maps.google.com/?q={lat:.6f},{lon:.6f}",
                        }
                        info_out["warnings"].append("Fotoğrafta GPS konum bilgisi mevcut!")
            except Exception:
                pass

        if info_out["hidden_messages"]:
            info_out["warnings"].append("Fotoğrafın metadata/EXIF alanlarında eklenmiş metin veya mesaj tespit edildi!")

        return json.dumps(info_out, ensure_ascii=False)

    def strip_exif(path: str, output_path: str = "") -> str:
        from PIL import Image

        src = guard.check_path(path) if guard else Path(path).expanduser().resolve()
        if not src.is_file():
            return f"Dosya bulunamadı: {src}"
        dst = (
            guard.check_path(output_path) if (output_path and guard)
            else Path(output_path).expanduser().resolve() if output_path
            else src.with_name(f"{src.stem}_clean{src.suffix}")
        )
        img = Image.open(src)
        clean = Image.new(img.mode, img.size)
        data_fn = getattr(img, "get_flattened_data", img.getdata)
        clean.putdata(list(data_fn()))
        clean.save(dst)
        return f"EXIF ve gömülü metadata temizlendi: {dst}"

    registry.register(
        "capture_screen",
        "Tam ekran veya aktif pencerenin tek kare görüntüsünü alır.",
        {"type": "object", "properties": {"mode": {"type": "string", "enum": ["fullscreen", "active"]}}},
        capture_screen,
    )
    registry.register(
        "capture_camera",
        "Webcam'den tek kare fotoğraf çeker.",
        {"type": "object", "properties": {"device": {"type": "string"}}},
        capture_camera,
    )
    registry.register(
        "read_screen",
        "Ekrandaki yazıları OCR (tesseract) ile okur. WhatsApp/Discord gibi sohbet uygulamalarında açık sohbet alanı için region='right' veya alt kısım için region='bottom' kullanılabilir.",
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["fullscreen", "active"]},
                "region": {"type": "string", "enum": ["full", "right", "left", "bottom"]},
            },
        },
        read_screen,
    )
    registry.register(
        "click_text",
        "Ekranda belirtilen metni/başlığı OCR ile bulup fareyle tıklar (index ile 1., 2., 3. eşleşme seçilebilir).",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "index": {"type": "integer"},
                "double_click": {"type": "boolean"},
            },
            "required": ["query"],
        },
        click_text,
    )
    registry.register(
        "drag_mouse",
        "Fareyi (x1, y1) noktasından (x2, y2) noktasına basılı tutarak sürükler.",
        {
            "type": "object",
            "properties": {
                "x1": {"type": "integer"},
                "y1": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
            },
            "required": ["x1", "y1", "x2", "y2"],
        },
        drag_mouse,
    )
    registry.register(
        "draw_sketch",
        "Verilen görselin kenarlarını/konturlarını çıkarıp Krita gibi aktif çizim tuvalinde fareyi sürükleyerek eskiz olarak çizer.",
        {
            "type": "object",
            "properties": {
                "image_path": {"type": "string"},
                "scale": {"type": "number"},
            },
            "required": ["image_path"],
        },
        draw_sketch,
    )
    registry.register(
        "draw_path",
        "Verilen koordinat yollarını ([[[x1,y1],[x2,y2],...]]) aktif çizim tuvalinde fareyle çizer (daire, üçgen, yıldız, serbest şekiller için).",
        {
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "integer"}},
                    },
                },
            },
            "required": ["paths"],
        },
        draw_path,
    )
    registry.register(
        "screen_record",
        "Tek komutla ekran+ses (start_video) veya yalnızca ses (start_audio) kaydı başlatır, durdurur (stop) veya durumunu gösterir (status).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start_video", "start_audio", "stop", "status"]},
                "audio_source": {"type": "string", "enum": ["system", "mic"]},
            },
            "required": ["action"],
        },
        screen_record,
    )
    registry.register(
        "read_exif",
        "Fotoğrafın EXIF bilgilerini (GPS konum, tarih/saat, cihaz, çekim ayarları) okur; metadata içinde gizlenmiş/eklenmiş metin veya mesaj varsa uyarır ve okur.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        read_exif,
    )
    registry.register(
        "strip_exif",
        "Fotoğraftaki tüm EXIF, GPS konum ve gömülü metadata mesajlarını temizleyip güvenli kopyasını kaydeder.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "output_path": {"type": "string"},
            },
            "required": ["path"],
        },
        strip_exif,
    )

    async def read_screen_region() -> str:
        selector_script = Path(__file__).resolve().parents[1] / "ui" / "region_selector.py"
        if not selector_script.exists():
            return json.dumps({"ok": False, "error": "Bölge seçici betiği bulunamadı."}, ensure_ascii=False)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            out_path = tf.name
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                str(selector_script),
                out_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=60.0)
            res_line = (out_b or b"").decode("utf-8", errors="replace").strip()
            if not res_line.startswith("OK:"):
                Path(out_path).unlink(missing_ok=True)
                return json.dumps({"ok": False, "error": "Bölge seçimi iptal edildi."}, ensure_ascii=False)

            ocr_text = ""
            if shutil.which("tesseract"):
                t_proc = await asyncio.create_subprocess_exec(
                    "tesseract",
                    out_path,
                    "stdout",
                    "-l",
                    "tur+eng",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                t_out, _ = await t_proc.communicate()
                ocr_text = (t_out or b"").decode("utf-8", errors="replace").strip()
            return json.dumps(
                {
                    "ok": True,
                    "path": out_path,
                    "text": ocr_text,
                    "hint": "Seçilen alandaki metin veya kod/hata çıkarıldı; kullanıcının isteğine göre çevir, açıkla veya özetle.",
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            Path(out_path).unlink(missing_ok=True)
            return json.dumps({"ok": False, "error": f"Bölge okuma hatası: {exc}"}, ensure_ascii=False)

    registry.register(
        "take_screenshot",
        "Ekran görüntüsü (fullscreen veya window) alıp doğrudan Masaüstüne PNG dosyası olarak kaydeder.",
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["fullscreen", "window"]},
                "filename": {"type": "string", "description": "İsteğe bağlı dosya adı"},
            },
        },
        take_screenshot,
    )
    registry.register(
        "read_screen_region",
        "Kullanıcının fareyle ekranda seçeceği dikdörtgen bölgenin görüntüsünü alıp OCR ile metnini okur (çeviri, hata açıklama veya özet için).",
        {"type": "object", "properties": {}},
        read_screen_region,
    )

    async def cleanup_recording() -> None:
        if rec_state["proc"] is not None and rec_state["proc"].returncode is None:
            await screen_record("stop")

    return cleanup_recording
