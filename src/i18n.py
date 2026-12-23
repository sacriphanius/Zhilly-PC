import json
import os
from pathlib import Path

LANG_FILE = Path.home() / ".config" / "zhilly-pc" / "lang.json"


def get_lang() -> str:
    env_lang = os.environ.get("ZHILLY_LANG", "").strip().lower()
    if env_lang in ("tr", "en"):
        return env_lang
    try:
        data = json.loads(LANG_FILE.read_text(encoding="utf-8"))
        val = str(data.get("lang") or "tr").strip().lower()
        if val in ("tr", "en"):
            return val
    except Exception:
        pass
    return "tr"


def set_lang(lang: str) -> None:
    val = "en" if str(lang).strip().lower() == "en" else "tr"
    try:
        LANG_FILE.parent.mkdir(parents=True, exist_ok=True)
        LANG_FILE.write_text(json.dumps({"lang": val}), encoding="utf-8")
    except Exception:
        pass


def tr(tr_text: str, en_text: str) -> str:
    return en_text if get_lang() == "en" else tr_text
