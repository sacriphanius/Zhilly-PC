import asyncio
import json
import shutil
from pathlib import Path

from mcp.registry import McpRegistry
from mcp.vision_tools import _extract_edge_strokes
from security.guard import SecurityGuard


def _extract_palette_hex(img_path: Path, count: int = 6) -> list[str]:
    from PIL import Image

    n = max(2, min(12, int(count)))
    img = Image.open(img_path).convert("RGB")
    img.thumbnail((160, 160))
    q = img.quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)
    hexes: list[str] = []
    for _, idx in counts[:n]:
        base = idx * 3
        if base + 2 < len(pal):
            r, g, b = pal[base], pal[base + 1], pal[base + 2]
            hx = f"#{r:02x}{g:02x}{b:02x}"
            if hx not in hexes:
                hexes.append(hx)
    return hexes


def _build_posterize_svg(img_path: Path, colors: int = 6, max_dim: int = 80) -> tuple[str, int, int]:
    from PIL import Image

    n = max(2, min(10, int(colors)))
    dim = max(24, min(120, int(max_dim)))
    img = Image.open(img_path).convert("RGB")
    img.thumbnail((dim, dim))
    w, h = img.size
    q = img.quantize(colors=n, method=Image.Quantize.MEDIANCUT).convert("RGB")
    pix = q.load()
    scale = max(4, min(16, 800 // max(1, max(w, h))))
    rects: list[str] = []
    for y in range(h):
        x = 0
        while x < w:
            rgb = pix[x, y]
            run = 1
            while x + run < w and pix[x + run, y] == rgb:
                run += 1
            hx = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
            rects.append(f'<rect x="{x * scale}" y="{y * scale}" width="{run * scale}" height="{scale}" fill="{hx}"/>')
            x += run
    svg_doc = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * scale}" height="{h * scale}">' + "".join(rects) + "</svg>"
    return svg_doc, w * scale, h * scale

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

KRITA_ACTION_MAP = {
    "brush": "KritaShape/KisToolBrush",
    "eraser": "erase_action",
    "undo": "edit_undo",
    "redo": "edit_redo",
    "brush_bigger": "increase_brush_size",
    "brush_smaller": "decrease_brush_size",
    "mirror": "mirror_canvas",
    "zoom_in": "view_zoom_in",
    "zoom_out": "view_zoom_out",
    "save": "file_save",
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
        raw = await asyncio.wait_for(reader.readline(), timeout=8.0)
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
        blend_mode: str = "",
        visible: bool = True,
        path: str = "",
        svg: str = "",
        color: str = "",
        size: float | None = None,
        preset: str = "",
        stroke_color: str = "#111111",
        stroke_width: float = 2.0,
        detail: int = 220,
        filter_name: str = "",
        scale: bool = False,
        command: str = "",
        frame: int = 0,
        x: int = 20,
        y: int = 20,
        max_width: int = 420,
        count: int = 6,
    ) -> str:
        if action == "add_svg_from_image":
            if not path:
                return "Hata: 'path' boş."
            target = guard.check_path(path)
            if not target.is_file():
                return f"Görsel bulunamadı: {target}"
            max_dim = max(80, min(400, int(detail)))
            strokes, iw, ih = _extract_edge_strokes(target, max_dim=max_dim)
            if not strokes:
                return "Görselde vektöre çevrilecek çizgi bulunamadı."
            scale = min(1200.0 / max(1, iw), 800.0 / max(1, ih))
            scol = stroke_color.strip() or "#111111"
            sw = max(0.5, min(20.0, float(stroke_width)))
            paths_svg = []
            for st in strokes:
                pts = " L ".join(f"{int(x * scale)},{int(y * scale)}" for x, y in st)
                paths_svg.append(
                    f'<path d="M {pts}" fill="none" stroke="{scol}" stroke-width="{sw}" '
                    'stroke-linecap="round" stroke-linejoin="round"/>'
                )
            svg_doc = (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(iw * scale)}" height="{int(ih * scale)}">'
                + "".join(paths_svg)
                + "</svg>"
            )
            res = await _send_krita_bridge({"action": "add_svg", "name": name, "svg": svg_doc})
            return json.dumps(res, ensure_ascii=False)

        if action == "add_reference":
            if not path:
                return "Hata: 'path' boş."
            target = guard.check_path(path)
            if not target.is_file():
                return f"Görsel bulunamadı: {target}"
            res = await _send_krita_bridge({
                "action": "add_reference_image",
                "path": str(target),
                "name": name or "Referans",
                "x": x,
                "y": y,
                "max_width": max_width,
                "opacity": opacity if opacity != 255 else 220,
            })
            return json.dumps(res, ensure_ascii=False)

        if action == "extract_palette":
            if not path:
                return "Hata: 'path' boş."
            target = guard.check_path(path)
            if not target.is_file():
                return f"Görsel bulunamadı: {target}"
            hexes = _extract_palette_hex(target, count=count)
            shapes = [
                {"type": "rect", "x": 20 + i * 56, "y": 20, "w": 48, "h": 48, "fill": hx, "stroke": "#222222", "width": 2}
                for i, hx in enumerate(hexes)
            ]
            res = await _send_krita_bridge({"action": "paint_strokes", "layer_name": "Renk Paleti", "shapes": shapes, "clear": True})
            return json.dumps({"ok": res.get("ok", False), "palette": hexes, "bridge": res}, ensure_ascii=False)

        if action == "posterize_svg":
            if not path:
                return "Hata: 'path' boş."
            target = guard.check_path(path)
            if not target.is_file():
                return f"Görsel bulunamadı: {target}"
            svg_doc, _, _ = _build_posterize_svg(target, colors=count, max_dim=detail if detail != 220 else 72)
            res = await _send_krita_bridge({"action": "add_svg", "name": name or "Renkli Vektör", "svg": svg_doc})
            return json.dumps(res, ensure_ascii=False)

        payload: dict = {"action": action, "name": name}
        if action == "new_document":
            payload.update(width=width, height=height)
        elif action == "add_layer":
            payload.update(opacity=opacity, blend_mode=blend_mode)
        elif action == "set_layer_visibility":
            payload.update(visible=visible, opacity=opacity if opacity != 255 else None)
        elif action == "set_brush":
            if color:
                payload["color"] = color
            if size is not None:
                payload["size"] = size
            if opacity != 255:
                payload["opacity"] = opacity
            if preset:
                payload["preset"] = preset
        elif action == "add_svg":
            payload.update(svg=svg)
        elif action == "export_image":
            if not path:
                return "Hata: 'path' boş."
            payload.update(path=str(guard.check_path(path)))
        elif action == "apply_filter":
            payload.update(filter_name=filter_name)
        elif action == "resize_canvas":
            payload.update(width=width, height=height, scale=scale)
        elif action == "animation":
            payload.update(command=command, frame=frame)

        res = await _send_krita_bridge(payload)
        return json.dumps(res, ensure_ascii=False)

    async def krita_workflow(preset: str = "sketch", width: int = 1920, height: int = 1080) -> str:
        p = preset.strip().lower()
        presets = {
            "sketch": {
                "w": width, "h": height, "bg": "#f8f6f0",
                "layers": [("Eskiz", 110, "multiply"), ("Mürekkep", 255, "normal")],
                "select": "Eskiz", "brush": {"color": "#2563eb", "size": 4, "opacity": 85},
            },
            "ink": {
                "w": width, "h": height, "bg": "#ffffff",
                "layers": [("Mürekkep", 255, "normal")],
                "select": "Mürekkep", "brush": {"color": "#111111", "size": 6, "opacity": 100},
            },
            "pixel_art": {
                "w": 64 if width == 1920 else width, "h": 64 if height == 1080 else height, "bg": "#1e1e2e",
                "layers": [("Piksel", 255, "normal")],
                "select": "Piksel", "brush": {"color": "#ffffff", "size": 1, "opacity": 100},
            },
            "comic": {
                "w": 1920 if width == 1920 else width, "h": 2715 if height == 1080 else height, "bg": "#ffffff",
                "layers": [("Eskiz", 100, "multiply"), ("Mürekkep", 255, "normal"), ("Renk", 255, "multiply")],
                "select": "Eskiz", "brush": {"color": "#2563eb", "size": 5, "opacity": 90},
            },
            "watercolor": {
                "w": width, "h": height, "bg": "#faf5e8",
                "layers": [("Suluboya", 200, "multiply"), ("Detay", 255, "normal")],
                "select": "Suluboya", "brush": {"color": "#0284c7", "size": 24, "opacity": 55},
            },
        }
        cfg = presets.get(p)
        if not cfg:
            return f"Bilinmeyen iş akışı: {preset}. Seçenekler: {', '.join(presets.keys())}"

        ping = await _send_krita_bridge({"action": "ping"})
        if not ping.get("ok"):
            return json.dumps(ping, ensure_ascii=False)
        if not ping.get("has_document") or p == "pixel_art":
            await _send_krita_bridge({"action": "new_document", "width": cfg["w"], "height": cfg["h"], "name": f"Zhilly_{p}"})

        await _send_krita_bridge({"action": "paint_strokes", "layer_name": "Arka Plan", "background_color": cfg["bg"], "clear": True})
        for lname, lop, lblend in cfg["layers"]:
            await _send_krita_bridge({"action": "add_layer", "name": lname, "opacity": lop, "blend_mode": lblend})
        await _send_krita_bridge({"action": "select_layer", "name": cfg["select"]})
        await _send_krita_bridge({"action": "set_brush", **cfg["brush"]})
        return json.dumps({"ok": True, "workflow": p, "active_layer": cfg["select"], "brush": cfg["brush"]}, ensure_ascii=False)

    async def krita_draw(
        layer_name: str = "",
        strokes: list[dict] | None = None,
        shapes: list[dict] | None = None,
        background_color: str = "",
        clear: bool = False,
        svg: str = "",
    ) -> str:
        if svg.strip():
            res = await _send_krita_bridge(
                {"action": "add_svg", "name": layer_name or "Zhilly Vektör", "svg": svg}
            )
            return json.dumps(res, ensure_ascii=False)
        payload = {
            "action": "paint_strokes",
            "layer_name": layer_name,
            "strokes": strokes or [],
            "shapes": shapes or [],
            "background_color": background_color,
            "clear": clear,
        }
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
        act_name = KRITA_ACTION_MAP.get(shortcut)
        if act_name:
            res = await _send_krita_bridge({"action": "trigger", "name": act_name})
            if res.get("ok"):
                return f"Krita eylemi çalıştırıldı: {shortcut} ({act_name})"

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
        "Krita Zhilly Bridge üzerinden tuval açar, durum/katman listeler, katman seçer/gizler/siler, fırça rengi/boyutu/opaklığı/preset'i ayarlar, görselden SVG vektör üretir veya dışa aktarır.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "ping",
                        "get_status",
                        "new_document",
                        "list_layers",
                        "add_layer",
                        "select_layer",
                        "set_layer_visibility",
                        "delete_layer",
                        "set_brush",
                        "add_svg",
                        "add_svg_from_image",
                        "posterize_svg",
                        "add_reference",
                        "extract_palette",
                        "apply_filter",
                        "resize_canvas",
                        "animation",
                        "export_image",
                        "trigger",
                    ],
                },
                "width": {"type": "integer"},
                "height": {"type": "integer"},
                "name": {"type": "string"},
                "opacity": {"type": "integer"},
                "blend_mode": {"type": "string"},
                "visible": {"type": "boolean"},
                "path": {"type": "string"},
                "svg": {"type": "string"},
                "color": {"type": "string"},
                "size": {"type": "number"},
                "preset": {"type": "string"},
                "stroke_color": {"type": "string"},
                "stroke_width": {"type": "number"},
                "detail": {"type": "integer"},
                "filter_name": {"type": "string"},
                "scale": {"type": "boolean"},
                "command": {"type": "string", "enum": ["next_frame", "prev_frame", "goto_frame", "toggle_onion_skin", "enable_layer_animation", "play_pause"]},
                "frame": {"type": "integer"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "max_width": {"type": "integer"},
                "count": {"type": "integer"},
            },
            "required": ["action"],
        },
        krita_studio,
    )
    registry.register(
        "krita_workflow",
        "Tek komutla Krita'da katmanlı çizim çalışma ortamı kurar: sketch (eskiz+mürekkep), ink, pixel_art, comic, watercolor.",
        {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": ["sketch", "ink", "pixel_art", "comic", "watercolor"]},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
        },
        krita_workflow,
    )
    registry.register(
        "krita_draw",
        "Fareyi ele geçirmeden doğrudan Krita katmanına renkli çizgiler (strokes), şekiller (circle, ellipse, rect, line, polygon, text) veya SVG sahne çizer.",
        {
            "type": "object",
            "properties": {
                "layer_name": {"type": "string"},
                "strokes": {"type": "array", "items": {"type": "object"}},
                "shapes": {"type": "array", "items": {"type": "object"}},
                "background_color": {"type": "string"},
                "clear": {"type": "boolean"},
                "svg": {"type": "string"},
            },
        },
        krita_draw,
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
        "Krita çizim kısayollarını (öncelikle Bridge API ile odaksız, yoksa xdotool ile) gönderir.",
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
