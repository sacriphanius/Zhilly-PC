import asyncio
import json
import time
from pathlib import Path

from mcp.registry import McpRegistry

NOTES_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "notes.json"
ROUTINES_FILE = Path.home() / ".config" / "zhilly-pc" / "routines.json"


def _load_routines() -> dict[str, str]:
    try:
        data = json.loads(ROUTINES_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _save_routines(routines: dict[str, str]) -> None:
    ROUTINES_FILE.parent.mkdir(parents=True, exist_ok=True)
    ROUTINES_FILE.write_text(json.dumps(routines, ensure_ascii=False, indent=2), encoding="utf-8")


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
    async def routine_ops(action: str, name: str = "", steps: str = "") -> str:
        act = action.strip().lower()
        routines = _load_routines()
        key = name.strip().lower()
        if act == "save":
            if not key or not steps.strip():
                return "Rutin adı ve adımları (steps) belirtilmelidir."
            routines[key] = steps.strip()
            _save_routines(routines)
            return f"Rutin kaydedildi: '{key}' -> {steps.strip()}"
        if act == "list":
            if not routines:
                return "Kayıtlı rutin yok."
            return "Kayıtlı rutinler:\n" + "\n".join(f"- {k}: {v}" for k, v in sorted(routines.items()))
        if act == "delete":
            if key not in routines:
                return f"'{key}' adında rutin bulunamadı."
            del routines[key]
            _save_routines(routines)
            return f"Rutin silindi: '{key}'"
        if act == "run":
            if key not in routines:
                for rk, rv in routines.items():
                    if key and key in rk:
                        key, steps = rk, rv
                        break
                else:
                    return f"'{name}' adında rutin bulunamadı."
            else:
                steps = routines[key]
            return f"Rutin '{key}' adımları (bunları sırayla MCP araçlarınla uygula):\n{steps}"
        return "Geçersiz işlem: save, run, list veya delete kullanın."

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
    registry.register(
        "routine_ops",
        "Kullanıcının çok adımlı kişisel rutinlerini/makrolarını kaydeder, listeler, siler veya çalıştırır (ör. 'sabah rutini').",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["save", "run", "list", "delete"]},
                "name": {"type": "string", "description": "Rutin adı (ör. sabah, oyun, calisma)"},
                "steps": {"type": "string", "description": "action='save' için rutin adımları"},
            },
            "required": ["action"],
        },
        routine_ops,
    )
