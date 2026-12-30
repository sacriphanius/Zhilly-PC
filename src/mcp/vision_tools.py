import asyncio
import base64
import csv
import io
import json
import math
import os
import random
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


def _otsu_threshold(gray_img) -> int:
    hist = gray_img.histogram()
    total = sum(hist)
    if total <= 0:
        return 128
    sum_total = sum(i * hist[i] for i in range(256))
    sum_bg = 0.0
    weight_bg = 0
    best_var = -1.0
    best_thresh = 128
    for t in range(256):
        weight_bg += hist[t]
        if weight_bg == 0:
            continue
        weight_fg = total - weight_bg
        if weight_fg == 0:
            break
        sum_bg += t * hist[t]
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_total - sum_bg) / weight_fg
        between_var = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
        if between_var > best_var:
            best_var = between_var
            best_thresh = t
    return best_thresh


def _score_ocr_text(txt: str) -> tuple[int, int]:
    words = [w for w in txt.split() if sum(1 for c in w if c.isalnum()) >= 2]
    alnum = sum(1 for c in txt if c.isalnum())
    return (len(words), alnum)


async def _ocr_photo_text(img_path: Path) -> str:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    if not shutil.which("tesseract"):
        return ""

    with tempfile.TemporaryDirectory() as tmp_dir:
        tp = Path(tmp_dir)
        img = Image.open(img_path)
        img = ImageOps.exif_transpose(img).convert("L")
        if img.width < 1800:
            scale = min(2.5, 1800.0 / max(1, img.width))
            img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)

        gray_p = tp / "gray.png"
        ImageOps.autocontrast(img, cutoff=0.5).save(gray_p)

        sharp = ImageOps.autocontrast(img, cutoff=1)
        sharp = ImageEnhance.Contrast(sharp).enhance(1.6)
        sharp = sharp.filter(ImageFilter.UnsharpMask(radius=1.5, percent=150, threshold=3))
        sharp_p = tp / "sharp.png"
        sharp.save(sharp_p)

        thresh = _otsu_threshold(img)
        bin_img = img.point(lambda p, t=thresh: 255 if p > t else 0)
        bin_p = tp / "bin.png"
        bin_img.save(bin_p)

        inv_p = tp / "inv.png"
        ImageOps.invert(sharp).save(inv_p)

        best = ""
        best_score = (0, 0)
        for cand_p, psms in (
            (gray_p, ("3", "11")),
            (sharp_p, ("6", "11")),
            (bin_p, ("6", "11")),
            (inv_p, ("6", "11")),
        ):
            for psm in psms:
                rc, out = await _run_exec(
                    "tesseract", str(cand_p), "stdout", "-l", "tur+eng", "--psm", psm,
                )
                if rc != 0 or not out:
                    rc, out = await _run_exec(
                        "tesseract", str(cand_p), "stdout", "--psm", psm,
                    )
                if rc == 0 and out:
                    txt = out.decode("utf-8", errors="replace").strip()
                    sc = _score_ocr_text(txt)
                    if sc > best_score:
                        best_score = sc
                        best = txt
            if best_score[0] >= 6 and best_score[1] >= 40:
                break
        return best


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

    async def list_cameras() -> str:
        import glob

        devs = sorted(glob.glob("/dev/video*"))
        if shutil.which("v4l2-ctl"):
            rc, out = await _run_exec("v4l2-ctl", "--list-devices")
            if rc == 0 and out.strip():
                return out.decode("utf-8", errors="replace").strip()
        if not devs:
            return "Bağlı USB kamera (/dev/video*) bulunamadı."
        return "Bulunan kamera aygıtları:\n" + "\n".join(f"- {d}" for d in devs)

    async def capture_camera(
        source: str = "/dev/video0",
        device: str = "",
        save_to_desktop: bool = True,
        ocr: bool = False,
        filename: str = "",
        delay_seconds: float = 2.0,
    ) -> str:
        if not shutil.which("ffmpeg"):
            return "Hata: Kamera yakalama için 'ffmpeg' bulunamadı."
        src = (device or source or "/dev/video0").strip()
        is_stream = src.startswith(("rtsp://", "http://", "https://"))
        if not is_stream:
            if not src.startswith("/dev/video") or not Path(src).exists():
                return f"Hata: Kamera aygıtı bulunamadı: {src}"

        delay = max(0.0, min(15.0, float(delay_seconds)))
        if delay > 0:
            await asyncio.sleep(delay)

        desk = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
        if save_to_desktop:
            desk.mkdir(parents=True, exist_ok=True)
            clean_name = "".join(c for c in filename.strip() if c.isalnum() or c in ("-", "_"))
            fname = f"{clean_name or ('zhilly_cam_' + time.strftime('%Y%m%d_%H%M%S'))}.jpg"
            out_path = desk / fname
            cleanup = False
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
            tmp.close()
            out_path = Path(tmp.name)
            cleanup = True

        try:
            cmd = ["ffmpeg", "-y"]
            if is_stream:
                if src.startswith("rtsp://"):
                    cmd += ["-rtsp_transport", "tcp"]
                cmd += ["-i", src, "-vf", "scale='min(1920,iw)':-1"]
            else:
                cmd += ["-f", "v4l2", "-i", src, "-vf", "select=gte(n\\,8),scale='min(1920,iw)':-1"]
            cmd += ["-frames:v", "1", "-q:v", "2", str(out_path)]
            rc, err = await _run_exec(*cmd)
            if rc != 0 or not out_path.exists():
                return f"Hata: Kameradan kare alınamadı ({err.decode('utf-8', errors='replace')[:200]})."

            parts = [f"Kamera karesi yakalandı ({src}): {out_path}"]
            if ocr:
                if not shutil.which("tesseract"):
                    parts.append("OCR için 'tesseract' kurulu değil.")
                else:
                    txt = await _ocr_photo_text(out_path)
                    parts.append(f"Kameradaki yazı (OCR): {txt or '(yazı algılanamadı)'}")
            return "\n".join(parts)
        finally:
            if cleanup:
                out_path.unlink(missing_ok=True)

    async def read_image_ocr(path: str) -> str:
        if not shutil.which("tesseract"):
            return "Hata: 'tesseract' kurulu değil (sudo apt install tesseract-ocr tesseract-ocr-tur)."
        target = guard.check_path(path) if guard else Path(path).expanduser().resolve()
        if not target.is_file():
            return f"Görsel dosyası bulunamadı: {target}"
        txt = await _ocr_photo_text(target)
        return f"Fotoğraftaki yazı ({target.name}):\n{txt}" if txt else f"'{target.name}' üzerinde okunabilir yazı algılanamadı."

    def _find_adb() -> str:
        adb_bin = shutil.which("adb")
        if adb_bin:
            return adb_bin
        local_adb = Path.home() / ".local" / "bin" / "adb"
        return str(local_adb) if local_adb.is_file() else ""

    async def read_phone_screen(device: str = "", save_to_desktop: bool = False) -> str:
        adb_bin = _find_adb()
        if not adb_bin:
            return "Hata: 'adb' kurulu değil (Android Platform Tools / android-tools-adb gerekli)."
        if not shutil.which("tesseract"):
            return "Hata: Telefon ekranını okumak için 'tesseract' kurulu değil."

        cmd = [adb_bin]
        if device.strip():
            cmd += ["-s", device.strip()]
        cmd += ["exec-out", "screencap", "-p"]
        rc, png_bytes = await _run_exec(*cmd)
        if rc != 0 or not png_bytes.startswith(b"\x89PNG"):
            return (
                "Hata: Android telefon ekranı alınamadı. "
                "Telefonun USB/Kablosuz ADB ile bağlı ve 'USB Hata Ayıklama' izninin onaylı olduğundan emin olun."
            )

        desk = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
        if save_to_desktop:
            desk.mkdir(parents=True, exist_ok=True)
            out_path = desk / time.strftime("telefon_ekrani_%Y%m%d_%H%M%S.png")
            cleanup = False
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            tmp.close()
            out_path = Path(tmp.name)
            cleanup = True
        try:
            out_path.write_bytes(png_bytes)
            txt = await _ocr_photo_text(out_path)
            prefix = f"Telefon ekranı kaydedildi: {out_path}\n\n" if save_to_desktop else ""
            if not txt:
                return f"{prefix}Telefon ekranında okunabilir yazı algılanamadı."
            return f"{prefix}Telefon ekranındaki yazı:\n{txt}"
        finally:
            if cleanup:
                out_path.unlink(missing_ok=True)

    async def phone_control(
        action: str,
        device: str = "",
        x: int = 0,
        y: int = 0,
        x2: int = 0,
        y2: int = 0,
        duration_ms: int = 250,
        key: str = "",
        text: str = "",
        app_or_url: str = "",
    ) -> str:
        adb_bin = _find_adb()
        if not adb_bin:
            return "Hata: 'adb' kurulu değil."

        base = [adb_bin]
        if device.strip():
            base += ["-s", device.strip()]

        if action == "devices":
            rc, out = await _run_exec(adb_bin, "devices", "-l")
            txt = out.decode("utf-8", errors="replace").strip()
            return txt or "Bağlı ADB cihazı bulunamadı."

        if action == "tap":
            rc, out = await _run_exec(*base, "shell", "input", "tap", str(int(x)), str(int(y)))
            return f"Telefona dokunuldu: ({x}, {y})" if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "swipe":
            dur = max(50, min(3000, int(duration_ms)))
            rc, out = await _run_exec(*base, "shell", "input", "swipe", str(int(x)), str(int(y)), str(int(x2)), str(int(y2)), str(dur))
            return f"Kaydırma yapıldı: ({x},{y}) -> ({x2},{y2})" if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "key":
            keymap = {
                "home": "KEYCODE_HOME",
                "back": "KEYCODE_BACK",
                "recent": "KEYCODE_APP_SWITCH",
                "recents": "KEYCODE_APP_SWITCH",
                "power": "KEYCODE_POWER",
                "vol_up": "KEYCODE_VOLUME_UP",
                "vol_down": "KEYCODE_VOLUME_DOWN",
                "enter": "KEYCODE_ENTER",
                "media_play_pause": "KEYCODE_MEDIA_PLAY_PAUSE",
            }
            kcode = keymap.get(key.strip().lower(), key.strip())
            if not kcode:
                return f"Hata: 'key' boş. Seçenekler: {', '.join(keymap.keys())}"
            rc, out = await _run_exec(*base, "shell", "input", "keyevent", kcode)
            return f"Telefon tuşu gönderildi: {kcode}" if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "type":
            if not text:
                return "Hata: 'text' boş."
            escaped = text.replace("\\", "\\\\").replace(" ", "%s").replace('"', '\\"').replace("'", "\\'")
            rc, out = await _run_exec(*base, "shell", "input", "text", escaped)
            return "Telefona metin yazıldı." if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "open_app":
            target = app_or_url.strip()
            if not target:
                return "Hata: 'app_or_url' boş."
            pkgs = {
                "whatsapp": "com.whatsapp",
                "youtube": "com.google.android.youtube",
                "chrome": "com.android.chrome",
                "instagram": "com.instagram.android",
                "spotify": "com.spotify.music",
                "telegram": "org.telegram.messenger",
                "settings": "com.android.settings",
                "ayarlar": "com.android.settings",
            }
            pkg = pkgs.get(target.lower(), target)
            rc, out = await _run_exec(*base, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
            return f"Uygulama açıldı: {pkg}" if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "open_url":
            url = app_or_url.strip()
            if not url:
                return "Hata: 'app_or_url' boş."
            rc, out = await _run_exec(*base, "shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url)
            return f"URL telefonda açıldı: {url}" if rc == 0 else f"Hata: {out.decode('utf-8', errors='replace')}"

        if action == "notifications":
            rc, out = await _run_exec(*base, "shell", "dumpsys", "notification", "--noredact")
            if rc != 0:
                return "Hata: Telefon bildirimleri alınamadı (ADB bağlantısını kontrol edin)."
            raw = out.decode("utf-8", errors="replace")
            entries: list[str] = []
            cur_pkg = ""
            cur_title = ""
            for line in raw.splitlines():
                s = line.strip()
                if "pkg=" in s and "NotificationRecord" in s:
                    for part in s.split():
                        if part.startswith("pkg="):
                            cur_pkg = part.split("=", 1)[1].rstrip(")")
                            break
                    cur_title = ""
                elif s.startswith("android.title="):
                    cur_title = s.split("=", 1)[1].strip()
                elif s.startswith("android.text="):
                    body = s.split("=", 1)[1].strip()
                    if cur_title or body:
                        entries.append(f"- [{cur_pkg or 'app'}] {cur_title}: {body}")
                        cur_title = ""
                    if len(entries) >= 15:
                        break
            return "\n".join(entries) if entries else "Telefonda okunabilir aktif bildirim bulunamadı."

        return f"Desteklenmeyen phone_control eylemi: {action}"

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

    async def _get_canvas_box(scale: float = 0.5) -> tuple[int, int, int, int]:
        _, geo = await _run_exec("xdotool", "getdisplaygeometry")
        parts = geo.decode("utf-8", errors="replace").split()
        sw, sh = (int(parts[0]), int(parts[1])) if len(parts) == 2 else (1920, 1080)
        cw = max(120, int(sw * scale))
        ch = max(120, int(sh * scale))
        return (sw - cw) // 2, (sh - ch) // 2, cw, ch

    def _smooth_stroke(pts: list[tuple[int, int]], samples_per_seg: int = 4) -> list[tuple[int, int]]:
        if len(pts) < 3:
            return pts
        ext = [pts[0]] + pts + [pts[-1]]
        out: list[tuple[int, int]] = []
        for i in range(1, len(ext) - 2):
            p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
            for s in range(samples_per_seg):
                t = s / float(samples_per_seg)
                t2 = t * t
                t3 = t2 * t
                x = 0.5 * (
                    (2 * p1[0])
                    + (-p0[0] + p2[0]) * t
                    + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                    + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
                )
                y = 0.5 * (
                    (2 * p1[1])
                    + (-p0[1] + p2[1]) * t
                    + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                    + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
                )
                out.append((int(round(x)), int(round(y))))
        out.append(pts[-1])
        return out

    async def _sketch_image_file(target: Path, scale: float = 0.45) -> str:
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

    async def draw_sketch(image_path: str, scale: float = 0.45) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        target = guard.check_path(image_path) if guard else Path(image_path).expanduser().resolve()
        if not target.is_file():
            return f"Görsel dosyası bulunamadı: {target}"
        return await _sketch_image_file(target, scale=scale)

    async def draw_path(paths: list[list[list[int]]], smooth: bool = True) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        screen_strokes = [
            [(int(pt[0]), int(pt[1])) for pt in path if len(pt) >= 2]
            for path in paths
        ]
        screen_strokes = [s for s in screen_strokes if len(s) >= 2]
        if not screen_strokes:
            return "Çizilecek geçerli koordinat yolu bulunamadı."
        if smooth:
            screen_strokes = [_smooth_stroke(s) for s in screen_strokes]
        await _replay_strokes(screen_strokes, step_delay=0.007)
        return f"Şekil tuvalde çizildi ({len(screen_strokes)} yol)."

    async def draw_scene(
        elements: list[str],
        scale: float = 0.55,
        seed: int = 0,
        brush_variation: bool = True,
    ) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        rng = random.Random(seed or int(time.time()))
        ox, oy, cw, ch = await _get_canvas_box(scale=scale)

        def pt(nx: float, ny: float) -> tuple[int, int]:
            return (ox + int(nx * cw), oy + int(ny * ch))

        alias = {
            "dağ": "mountains", "dağlar": "mountains", "mountain": "mountains",
            "ağaç": "trees", "ağaçlar": "trees", "tree": "trees", "orman": "trees",
            "kuş": "birds", "kuşlar": "birds", "bird": "birds",
            "güneş": "sun", "ay": "moon", "bulut": "clouds", "bulutlar": "clouds",
            "cloud": "clouds", "göl": "lake", "deniz": "lake", "water": "lake",
            "ev": "house", "kulübe": "house", "cabin": "house",
            "yıldız": "stars", "yıldızlar": "stars", "star": "stars",
            "yol": "path", "patika": "path",
        }
        want = {alias.get(e.strip().lower(), e.strip().lower()) for e in elements if e.strip()}
        if not want:
            want = {"mountains", "trees", "birds", "sun"}

        bg_strokes: list[list[tuple[int, int]]] = []
        fg_strokes: list[list[tuple[int, int]]] = []

        if "sun" in want or "moon" in want:
            cx, cy, r = 0.78, 0.20, 0.055
            circle = [
                pt(cx + r * math.cos(a), cy + r * (cw / max(1, ch)) * math.sin(a))
                for a in [i * (2 * math.pi / 18) for i in range(19)]
            ]
            bg_strokes.append(circle)
            if "sun" in want:
                for i in range(8):
                    a = i * (math.pi / 4)
                    bg_strokes.append([
                        pt(cx + (r * 1.35) * math.cos(a), cy + (r * 1.35) * (cw / max(1, ch)) * math.sin(a)),
                        pt(cx + (r * 1.85) * math.cos(a), cy + (r * 1.85) * (cw / max(1, ch)) * math.sin(a)),
                    ])

        if "stars" in want:
            for _ in range(7):
                sx = rng.uniform(0.08, 0.92)
                sy = rng.uniform(0.06, 0.28)
                bg_strokes.append([pt(sx - 0.012, sy), pt(sx + 0.012, sy)])
                bg_strokes.append([pt(sx, sy - 0.018), pt(sx, sy + 0.018)])

        if "clouds" in want:
            for cx, cy, w in ((0.24, 0.18, 0.14), (0.54, 0.13, 0.16)):
                arc = [
                    pt(cx - w * 0.5, cy),
                    pt(cx - w * 0.35, cy - 0.045),
                    pt(cx - w * 0.1, cy - 0.03),
                    pt(cx + w * 0.08, cy - 0.06),
                    pt(cx + w * 0.3, cy - 0.035),
                    pt(cx + w * 0.5, cy),
                    pt(cx - w * 0.5, cy),
                ]
                bg_strokes.append(_smooth_stroke(arc, 3))

        if "mountains" in want:
            for layer, base_y, amp in ((0, 0.56, 0.24), (1, 0.62, 0.18)):
                pts_m = []
                steps = 10
                for i in range(steps + 1):
                    nx = i / steps
                    peak = math.sin(nx * math.pi * (2.2 + layer * 0.7) + rng.uniform(-0.3, 0.3))
                    ny = base_y - max(0.02, abs(peak) * amp) + rng.uniform(-0.02, 0.02)
                    pts_m.append(pt(nx, ny))
                bg_strokes.append(pts_m)
            bg_strokes.append([pt(0.02, 0.64), pt(0.98, 0.64)])

        if "lake" in want:
            for i in range(6):
                ry = 0.68 + i * 0.04
                rx = rng.uniform(0.18, 0.55)
                rw = rng.uniform(0.12, 0.28)
                bg_strokes.append([pt(rx, ry), pt(rx + rw, ry)])

        if "path" in want:
            p_left = _smooth_stroke([pt(0.45, 0.64), pt(0.40, 0.76), pt(0.32, 0.96)], 4)
            p_right = _smooth_stroke([pt(0.51, 0.64), pt(0.56, 0.76), pt(0.68, 0.96)], 4)
            fg_strokes.extend([p_left, p_right])

        if "house" in want:
            hx, hy, hw, hh = 0.64, 0.66, 0.13, 0.12
            fg_strokes.append([pt(hx, hy), pt(hx, hy + hh), pt(hx + hw, hy + hh), pt(hx + hw, hy)])
            fg_strokes.append([pt(hx - 0.02, hy), pt(hx + hw * 0.5, hy - 0.09), pt(hx + hw + 0.02, hy), pt(hx - 0.02, hy)])
            fg_strokes.append([pt(hx + hw * 0.35, hy + hh), pt(hx + hw * 0.35, hy + hh * 0.45), pt(hx + hw * 0.6, hy + hh * 0.45), pt(hx + hw * 0.6, hy + hh)])

        if "trees" in want:
            tree_spots = [(0.14, 0.86, 0.19), (0.24, 0.80, 0.15), (0.35, 0.88, 0.17), (0.84, 0.85, 0.20)]
            for tx, ty, th in tree_spots:
                fg_strokes.append([pt(tx, ty), pt(tx, ty - th * 0.55)])
                for tier in range(3):
                    y_top = ty - th * (0.45 + tier * 0.22)
                    y_bot = y_top + th * 0.28
                    half_w = th * (0.28 - tier * 0.06)
                    fg_strokes.append([pt(tx - half_w, y_bot), pt(tx, y_top), pt(tx + half_w, y_bot)])
                fg_strokes.append([pt(tx, ty - th * 0.35), pt(tx - th * 0.12, ty - th * 0.52)])
                fg_strokes.append([pt(tx, ty - th * 0.42), pt(tx + th * 0.11, ty - th * 0.58)])

        if "birds" in want:
            for bx, by, bw in ((0.32, 0.22, 0.032), (0.39, 0.18, 0.025), (0.46, 0.25, 0.028), (0.58, 0.20, 0.022), (0.64, 0.27, 0.020)):
                bird = _smooth_stroke([
                    pt(bx - bw, by + bw * 0.25),
                    pt(bx - bw * 0.45, by - bw * 0.35),
                    pt(bx, by + bw * 0.15),
                    pt(bx + bw * 0.45, by - bw * 0.35),
                    pt(bx + bw, by + bw * 0.25),
                ], 3)
                fg_strokes.append(bird)

        if bg_strokes:
            await _replay_strokes(bg_strokes, step_delay=0.007)
        if fg_strokes:
            if brush_variation:
                await _run_exec("xdotool", "key", "--clearmodifiers", "bracketleft")
                await asyncio.sleep(0.05)
            await _replay_strokes(fg_strokes, step_delay=0.007)
            if brush_variation:
                await _run_exec("xdotool", "key", "--clearmodifiers", "bracketright")

        total = len(bg_strokes) + len(fg_strokes)
        return f"Kompozisyon eskizi tuvalde çizildi ({', '.join(sorted(want))}, {total} darbe)."

    async def draw_from_prompt(query: str, scale: float = 0.45) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        q = query.strip()
        if not q:
            return "Hata: 'query' boş."

        import aiohttp
        import urllib.parse

        img_url = ""
        headers = {"User-Agent": "ZhillyPC/2.0 (https://github.com/sacriphanius/Zhilly-PC)"}
        async with aiohttp.ClientSession(headers=headers) as session:
            for suffix in (" silhouette", " sketch", ""):
                search_q = urllib.parse.quote_plus(f"{q}{suffix}")
                api_url = (
                    "https://commons.wikimedia.org/w/api.php?"
                    f"action=query&generator=search&gsrnamespace=6&gsrsearch={search_q}"
                    "&gsrlimit=6&prop=imageinfo&iiprop=url|mime&iiurlwidth=640&format=json"
                )
                try:
                    async with session.get(api_url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                        if resp.status != 200:
                            continue
                        data = await resp.json()
                    pages = (data.get("query") or {}).get("pages") or {}
                    for page in pages.values():
                        infos = page.get("imageinfo") or []
                        if not infos:
                            continue
                        info = infos[0]
                        mime = str(info.get("mime") or "")
                        cand = str(info.get("thumburl") or info.get("url") or "")
                        if cand and mime in ("image/png", "image/jpeg", "image/webp", "image/svg+xml"):
                            if cand.endswith(".svg") and info.get("thumburl"):
                                cand = str(info["thumburl"])
                            img_url = cand
                            break
                    if img_url:
                        break
                except Exception:
                    continue

            if not img_url:
                return f"'{q}' için uygun bir referans çizim bulunamadı."

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                async with session.get(img_url, timeout=aiohttp.ClientTimeout(total=15)) as img_resp:
                    if img_resp.status != 200:
                        return f"Referans görsel indirilemedi (HTTP {img_resp.status})."
                    tmp_path.write_bytes(await img_resp.read())
                res = await _sketch_image_file(tmp_path, scale=scale)
                return f"Referans bulundu ve çizildi ({q}): {res}"
            finally:
                tmp_path.unlink(missing_ok=True)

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
        "list_cameras",
        "Bilgisayara bağlı harici/dahili USB kamera aygıtlarını (/dev/video*) listeler.",
        {"type": "object", "properties": {}},
        list_cameras,
    )
    registry.register(
        "capture_camera",
        "USB harici kameradan (/dev/video*) veya IP/RTSP kameradan (rtsp:// / http://) kare yakalar (varsayılan 2 saniye bekleyip odak/pozlama oturunca çeker), Masaüstüne JPEG olarak kaydeder ve isteğe bağlı OCR ile üzerindeki yazıyı okur.",
        {
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "device": {"type": "string"},
                "save_to_desktop": {"type": "boolean"},
                "ocr": {"type": "boolean"},
                "filename": {"type": "string"},
                "delay_seconds": {"type": "number", "description": "Fotoğrafı çekmeden önce beklenecek süre (saniye, varsayılan 2.0)."},
            },
        },
        capture_camera,
    )
    registry.register(
        "read_image_ocr",
        "Verilen bir fotoğraf/görsel dosyasını kontrast, keskinleştirme ve ters çevirme ön-işlemesinden geçirip üzerindeki yazıları OCR ile okur.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        read_image_ocr,
    )
    registry.register(
        "read_phone_screen",
        "USB veya kablosuz ADB ile bağlı Android telefonun o anki ekran görüntüsünü çekip üzerindeki yazıları OCR ile okur.",
        {
            "type": "object",
            "properties": {
                "device": {"type": "string", "description": "İsteğe bağlı ADB cihaz seri numarası."},
                "save_to_desktop": {"type": "boolean"},
            },
        },
        read_phone_screen,
    )
    registry.register(
        "phone_control",
        "USB veya kablosuz ADB ile bağlı Android telefonu kontrol eder: cihaz listele (devices), dokun (tap), kaydır (swipe), tuş (key), yaz (type), uygulama/URL aç (open_app, open_url), bildirimleri oku (notifications).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["devices", "tap", "swipe", "key", "type", "open_app", "open_url", "notifications"]},
                "device": {"type": "string"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
                "duration_ms": {"type": "integer"},
                "key": {"type": "string"},
                "text": {"type": "string"},
                "app_or_url": {"type": "string"},
            },
            "required": ["action"],
        },
        phone_control,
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
        "Verilen koordinat yollarını ([[[x1,y1],[x2,y2],...]]) yumuşak eğrilerle aktif çizim tuvalinde fareyle çizer (daire, üçgen, yıldız, serbest şekiller için).",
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
                "smooth": {"type": "boolean"},
            },
            "required": ["paths"],
        },
        draw_path,
    )
    registry.register(
        "draw_scene",
        "Ağaçlar, dağlar, kuşlar, güneş, ay, bulut, göl, ev, yıldız gibi öğelerden oluşan katmanlı manzara/kompozisyon eskizini aktif çizim tuvalinde çizer.",
        {
            "type": "object",
            "properties": {
                "elements": {"type": "array", "items": {"type": "string"}},
                "scale": {"type": "number"},
                "seed": {"type": "integer"},
                "brush_variation": {"type": "boolean"},
            },
            "required": ["elements"],
        },
        draw_scene,
    )
    registry.register(
        "draw_from_prompt",
        "İstenen konu için (ör. 'koşan köpekler', 'running dog', 'dragon') internetten referans çizim/silüet bulup aktif çizim tuvalinde eskiz olarak çizer.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "scale": {"type": "number"},
            },
            "required": ["query"],
        },
        draw_from_prompt,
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
