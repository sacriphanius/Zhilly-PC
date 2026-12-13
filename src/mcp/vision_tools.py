"""Ekran görüntüsü ve webcam tek kare yakalama MCP araçları."""

import asyncio
import base64
import shutil
import tempfile
from pathlib import Path

from mcp.registry import McpRegistry


async def _run_exec(*args: str) -> int:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    return await proc.wait()


def register_vision_tools(registry: McpRegistry) -> None:
    async def capture_screen(mode: str = "fullscreen") -> str:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            out_path = Path(tmp.name)

        try:
            if shutil.which("spectacle"):
                flag = "-a" if mode == "active" else "-f"
                rc = await _run_exec("spectacle", "-b", "-n", flag, "-o", str(out_path))
            elif shutil.which("scrot"):
                args = ["scrot", "-u", str(out_path)] if mode == "active" else ["scrot", str(out_path)]
                rc = await _run_exec(*args)
            else:
                return "Hata: Ekran görüntüsü için 'spectacle' veya 'scrot' bulunamadı."

            if rc != 0 or not out_path.exists():
                return "Hata: Ekran görüntüsü alınamadı."

            b64 = base64.b64encode(out_path.read_bytes()).decode("ascii")
            return f"data:image/jpeg;base64,{b64[:2000]}... (toplam {len(b64)} karakter)"
        finally:
            out_path.unlink(missing_ok=True)

    async def capture_camera(device: str = "/dev/video0") -> str:
        if not Path(device).exists():
            return f"Hata: Kamera aygıtı bulunamadı: {device}"
        if not shutil.which("ffmpeg"):
            return "Hata: Kamera yakalama için 'ffmpeg' bulunamadı."

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            out_path = Path(tmp.name)

        try:
            rc = await _run_exec(
                "ffmpeg",
                "-y",
                "-f",
                "v4l2",
                "-i",
                device,
                "-frames:v",
                "1",
                "-vf",
                "scale='min(1280,iw)':-1",
                str(out_path),
            )
            if rc != 0 or not out_path.exists():
                return "Hata: Kameradan kare alınamadı."

            b64 = base64.b64encode(out_path.read_bytes()).decode("ascii")
            return f"data:image/jpeg;base64,{b64[:2000]}... (toplam {len(b64)} karakter)"
        finally:
            out_path.unlink(missing_ok=True)

    registry.register(
        "capture_screen",
        "Tam ekran veya aktif pencerenin tek kare görüntüsünü alır.",
        {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["fullscreen", "active"]},
            },
        },
        capture_screen,
    )
    registry.register(
        "capture_camera",
        "Webcam'den tek kare fotoğraf çeker.",
        {
            "type": "object",
            "properties": {
                "device": {"type": "string"},
            },
        },
        capture_camera,
    )
