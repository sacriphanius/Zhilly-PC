"""Ekran görüntüsü, webcam yakalama, OCR okuma ve metne tıklama MCP araçları."""

import asyncio
import base64
import csv
import io
import json
import shutil
import tempfile
from pathlib import Path

from mcp.registry import McpRegistry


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
        # Türkçe dil paketi yoksa yalnızca eng ile dene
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


def register_vision_tools(registry: McpRegistry) -> None:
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
                # Satır bazında eşleştirme dene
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
