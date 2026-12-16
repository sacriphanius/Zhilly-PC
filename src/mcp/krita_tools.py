import asyncio
import json
import shutil
from pathlib import Path

from mcp.registry import McpRegistry
from mcp.vision_tools import _extract_edge_strokes
from security.guard import SecurityGuard

KRITA_SHORTCUTS = {
    "brush": "b",
    "eraser": "e",
    "undo": "ctrl+z",
    "redo": "ctrl+shift+z",
    "brush_bigger": "bracketright",
    "brush_smaller": "bracketleft",
    "mirror": "m",
    "zoom_in": "ctrl+plus",
    "zoom_out": "ctrl+minus",
    "save": "ctrl+s",
}


async def _send_krita_bridge(payload: dict) -> dict:
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", 47892),
            timeout=2.0,
        )
    except Exception:
        return {
            "ok": False,
            "error": (
                "Krita Zhilly Bridge (port 47892) yanıt vermedi. "
                "Krita'yı açıp Ayarlar -> Krita'yı Yapılandır -> Python Eklenti Yöneticisi'nden "
                "'Zhilly Bridge' eklentisini aktif edin."
            ),
        }
    try:
        writer.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        await writer.drain()
        raw = await asyncio.wait_for(reader.readline(), timeout=5.0)
        return json.loads(raw.decode("utf-8", errors="replace"))
    finally:
        writer.close()


def register_krita_tools(registry: McpRegistry, guard: SecurityGuard) -> None:
    async def krita_studio(
        action: str,
        width: int = 1920,
        height: int = 1080,
        name: str = "Zhilly",
        opacity: int = 255,
        path: str = "",
        svg: str = "",
    ) -> str:
        if action == "add_svg_from_image":
            if not path:
                return "Hata: 'path' boş."
            target = guard.check_path(path)
            if not target.is_file():
                return f"Görsel bulunamadı: {target}"
            strokes, iw, ih = _extract_edge_strokes(target, max_dim=220)
            if not strokes:
                return "Görselde vektöre çevrilecek çizgi bulunamadı."
            scale = min(1200.0 / max(1, iw), 800.0 / max(1, ih))
            paths_svg = []
            for st in strokes:
                pts = " L ".join(f"{int(x * scale)},{int(y * scale)}" for x, y in st)
                paths_svg.append(f'<path d="M {pts}" fill="none" stroke="#111111" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
            svg_doc = (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(iw * scale)}" height="{int(ih * scale)}">'
                + "".join(paths_svg)
                + "</svg>"
            )
            res = await _send_krita_bridge({"action": "add_svg", "name": name, "svg": svg_doc})
            return json.dumps(res, ensure_ascii=False)

        payload: dict = {"action": action, "name": name}
        if action == "new_document":
            payload.update(width=width, height=height)
        elif action == "add_layer":
            payload.update(opacity=opacity)
        elif action == "add_svg":
            payload.update(svg=svg)
        elif action == "export_image":
            if not path:
                return "Hata: 'path' boş."
            payload.update(path=str(guard.check_path(path)))

        res = await _send_krita_bridge(payload)
        return json.dumps(res, ensure_ascii=False)

    async def krita_convert(input_path: str, output_path: str) -> str:
        if not shutil.which("krita"):
            return "Hata: 'krita' kurulu değil."
        src = guard.check_path(input_path)
        dst = guard.check_path(output_path)
        if not src.is_file():
            return f"Kaynak dosya bulunamadı: {src}"
        proc = await asyncio.create_subprocess_exec(
            "krita", str(src), "--export", "--export-filename", str(dst),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        if proc.returncode == 0 and dst.exists():
            return f"Dönüştürüldü: {dst}"
        return f"Krita dönüştürme hatası: {(out or b'').decode('utf-8', errors='replace').strip()}"

    async def krita_shortcut(shortcut: str) -> str:
        key = KRITA_SHORTCUTS.get(shortcut)
        if not key:
            return f"Bilinmeyen kısayol: {shortcut}"
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        proc = await asyncio.create_subprocess_exec(
            "xdotool", "key", "--clearmodifiers", key,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        return f"Krita kısayolu gönderildi: {shortcut} ({key})"

    registry.register(
        "krita_studio",
        "Krita Zhilly Bridge eklentisi üzerinden yeni tuval açar, katman ekler, görselden SVG vektör katmanı oluşturur veya dışa aktarır.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["ping", "new_document", "add_layer", "add_svg", "add_svg_from_image", "export_image", "trigger"],
                },
                "width": {"type": "integer"},
                "height": {"type": "integer"},
                "name": {"type": "string"},
                "opacity": {"type": "integer"},
                "path": {"type": "string"},
                "svg": {"type": "string"},
            },
            "required": ["action"],
        },
        krita_studio,
    )
    registry.register(
        "krita_convert",
        "Krita penceresini açmadan .kra/.png/.jpg dosyalarını CLI üzerinden dönüştürür.",
        {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
            },
            "required": ["input_path", "output_path"],
        },
        krita_convert,
    )
    registry.register(
        "krita_shortcut",
        "Krita çizim kısayollarını gönderir: brush, eraser, undo, redo, brush_bigger, brush_smaller, mirror, zoom_in, zoom_out, save.",
        {
            "type": "object",
            "properties": {
                "shortcut": {
                    "type": "string",
                    "enum": list(KRITA_SHORTCUTS.keys()),
                },
            },
            "required": ["shortcut"],
        },
        krita_shortcut,
    )
