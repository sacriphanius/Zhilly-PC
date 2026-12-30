import json
import re
import time
from pathlib import Path

from mcp.registry import McpRegistry

MEMORY_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "memory.json"

_BASE_DESC = (
    "Kullanıcıyla ilgili tercihleri, alışkanlıkları, sık kullanılan klasörleri ve önemli bilgileri kalıcı olarak "
    "kaydeder (remember), hatırlar (recall) veya siler (forget). Konu geçtiğinde ilgili kayıt varsa 'recall' ile kontrol et."
)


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


def _memory_description() -> str:
    mem = _load_memory()
    if not mem:
        return _BASE_DESC
    items = sorted(
        mem.items(),
        key=lambda kv: str((kv[1] or {}).get("updated_at", "")),
        reverse=True,
    )
    keys = [k for k, _ in items[:15]]
    hint = ", ".join(keys)
    if len(hint) > 260:
        hint = hint[:257] + "..."
    return f"{_BASE_DESC} Kayıtlı hafıza anahtarları ({len(mem)}): {hint}"


def _tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[\s_\-,.;:!?/]+", text.lower()) if len(t) >= 2]


def _match_score(query: str, key: str, value: str) -> int:
    q = query.strip().lower()
    if not q:
        return 1
    hay = f"{key} {value}".lower()
    if q in hay:
        return 100
    hay_tokens = _tokenize(hay)
    score = 0
    for qt in _tokenize(q):
        if qt in hay:
            score += 10
        elif len(qt) >= 4:
            prefix = qt[:4]
            if any(ht.startswith(prefix) for ht in hay_tokens):
                score += 5
    return score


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
            q = (query or key).strip()
            if not q:
                return json.dumps(mem, ensure_ascii=False)
            scored: list[tuple[int, str, dict]] = []
            for k, v in mem.items():
                val_str = str((v or {}).get("value", ""))
                sc = _match_score(q, k, val_str)
                if sc > 0:
                    scored.append((sc, k, v))
            if not scored:
                return f"'{q}' ile ilgili kayıt bulunamadı."
            scored.sort(key=lambda item: item[0], reverse=True)
            filtered = {k: v for _, k, v in scored}
            return json.dumps(filtered, ensure_ascii=False)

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
        _memory_description,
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
