"""Kalıcı kişisel hafıza MCP aracı (~/.config/xiaozhi-cardputer/memory.json)."""

import json
import time
from pathlib import Path

from mcp.registry import McpRegistry

MEMORY_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "memory.json"


def _load_memory() -> dict[str, dict]:
    if not MEMORY_PATH.exists():
        return {}
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_memory(mem: dict[str, dict]) -> None:
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    MEMORY_PATH.write_text(
        json.dumps(mem, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def register_memory_tools(registry: McpRegistry) -> None:
    def memory_ops(action: str, key: str = "", value: str = "", query: str = "") -> str:
        mem = _load_memory()
        if action == "remember":
            k = key.strip()
            if not k or not value.strip():
                return "Hata: 'key' ve 'value' alanları boş olamaz."
            mem[k] = {"value": value.strip(), "updated_at": time.strftime("%Y-%m-%d %H:%M")}
            _save_memory(mem)
            return f"Hafızaya kaydedildi: {k} = {value.strip()}"

        if action == "recall":
            if not mem:
                return "Hafızada henüz kayıtlı bilgi yok."
            q = (query or key).strip().lower()
            if not q:
                return json.dumps(mem, ensure_ascii=False)
            filtered = {
                k: v for k, v in mem.items()
                if q in k.lower() or q in str(v.get("value", "")).lower()
            }
            return json.dumps(filtered, ensure_ascii=False) if filtered else f"'{q}' ile ilgili kayıt bulunamadı."

        if action == "forget":
            k = key.strip()
            if k not in mem:
                return f"Hafızada '{k}' anahtarı bulunamadı."
            del mem[k]
            _save_memory(mem)
            return f"Hafızadan silindi: {k}"

        return f"Desteklenmeyen memory_ops eylemi: {action}"

    registry.register(
        "memory_ops",
        "Kullanıcıyla ilgili tercihleri, alışkanlıkları, sık kullanılan klasörleri ve önemli bilgileri kalıcı olarak kaydeder (remember), hatırlar (recall) veya siler (forget).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["remember", "recall", "forget"]},
                "key": {"type": "string"},
                "value": {"type": "string"},
                "query": {"type": "string"},
            },
            "required": ["action"],
        },
        memory_ops,
    )
