"""Kalıcı notlar ve zamanlı hatırlatıcı MCP araçları."""

import asyncio
import json
import time
from pathlib import Path

from mcp.registry import McpRegistry

NOTES_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "notes.json"


def _load_notes() -> list[dict]:
    if not NOTES_PATH.exists():
        return []
    try:
        return json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_notes(notes: list[dict]) -> None:
    NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    NOTES_PATH.write_text(
        json.dumps(notes, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def register_notes_tools(registry: McpRegistry) -> None:
    def notes_ops(action: str, text: str = "", index: int = 0) -> str:
        notes = _load_notes()
        if action == "add":
            if not text.strip():
                return "Hata: Eklenecek not metni boş."
            notes.append({"text": text.strip(), "created_at": time.strftime("%Y-%m-%d %H:%M")})
            _save_notes(notes)
            return f"Not kaydedildi (toplam {len(notes)} not)."
        if action == "list":
            if not notes:
                return "Henüz kayıtlı not yok."
            return json.dumps(
                [{"index": i + 1, **n} for i, n in enumerate(notes)],
                ensure_ascii=False,
            )
        if action == "delete":
            if index < 1 or index > len(notes):
                return f"Geçersiz not numarası: {index}"
            removed = notes.pop(index - 1)
            _save_notes(notes)
            return f"Not silindi: {removed['text']}"
        return f"Desteklenmeyen notes_ops eylemi: {action}"

    async def set_reminder(minutes: float, message: str) -> str:
        if minutes <= 0:
            return "Hata: Süre 0'dan büyük olmalıdır."

        async def _remind() -> None:
            await asyncio.sleep(minutes * 60.0)
            print(f"\n[HATIRLATICI] {message}\n", flush=True)
            proc = await asyncio.create_subprocess_exec(
                "notify-send",
                "-u",
                "critical",
                "Zhilly Hatırlatıcı",
                message,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()

        asyncio.create_task(_remind())
        return f"Hatırlatıcı kuruldu: {minutes} dakika sonra '{message}'."

    registry.register(
        "notes_ops",
        "Kalıcı notlar ekler, listeler veya numarasıyla siler.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "list", "delete"]},
                "text": {"type": "string"},
                "index": {"type": "integer"},
            },
            "required": ["action"],
        },
        notes_ops,
    )
    registry.register(
        "set_reminder",
        "Belirtilen dakika sonra masaüstü bildirimi ve terminal uyarısıyla hatırlatma yapar.",
        {
            "type": "object",
            "properties": {
                "minutes": {"type": "number"},
                "message": {"type": "string"},
            },
            "required": ["minutes", "message"],
        },
        set_reminder,
    )
