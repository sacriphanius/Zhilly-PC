import asyncio
import json
import shutil
from pathlib import Path

from mcp.registry import McpRegistry

PROFILES_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "game_profiles.json"

DEFAULT_DUALSHOCK2 = {
    "up": "w",
    "down": "s",
    "left": "a",
    "right": "d",
    "ileri": "w",
    "geri": "s",
    "sol": "a",
    "sag": "d",
    "dpad_up": "Up",
    "dpad_down": "Down",
    "dpad_left": "Left",
    "dpad_right": "Right",
    "cross": "j",
    "onay": "j",
    "zipla": "j",
    "circle": "l",
    "iptal": "l",
    "kacin": "l",
    "square": "u",
    "saldiri": "u",
    "triangle": "i",
    "etkilesim": "i",
    "l1": "q",
    "blok": "q",
    "r1": "e",
    "l2": "1",
    "r2": "3",
    "start": "Return",
    "select": "BackSpace",
}


def _load_profiles() -> dict[str, dict[str, str]]:
    if not PROFILES_PATH.exists():
        return {"default": dict(DEFAULT_DUALSHOCK2)}
    try:
        data = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("default", dict(DEFAULT_DUALSHOCK2))
            return data
    except Exception:
        pass
    return {"default": dict(DEFAULT_DUALSHOCK2)}


def _save_profiles(profiles: dict[str, dict[str, str]]) -> None:
    PROFILES_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROFILES_PATH.write_text(
        json.dumps(profiles, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def register_game_tools(registry: McpRegistry) -> None:
    game_mode_state: dict = {"active": False, "game": "default"}

    async def game_mode(action: str, game_name: str = "default") -> str:
        if action == "status":
            if game_mode_state["active"]:
                return f"Oyun modu aktif (oyun={game_mode_state['game']})."
            return "Oyun modu kapalı (normal mod)."
        if action == "enter":
            gkey = game_name.strip().lower() or "default"
            game_mode_state["active"] = True
            game_mode_state["game"] = gkey
            if shutil.which("notify-send"):
                proc = await asyncio.create_subprocess_exec(
                    "notify-send", "Zhilly Oyun Modu", f"Oyun modu başlatıldı ({gkey})",
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
            return f"Oyun modu başlatıldı ({gkey}). Çıkmak için 'oyun modundan çık' diyebilirsiniz."
        if action == "exit":
            game_mode_state["active"] = False
            game_mode_state["game"] = "default"
            if shutil.which("notify-send"):
                proc = await asyncio.create_subprocess_exec(
                    "notify-send", "Zhilly Oyun Modu", "Oyun modundan çıkıldı (normal mod).",
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
            return "Oyun modundan çıkıldı; normal moda dönüldü."
        return f"Desteklenmeyen game_mode eylemi: {action}"
    def game_profile(
        action: str,
        game_name: str = "default",
        mapping: dict[str, str] | None = None,
    ) -> str:
        profiles = _load_profiles()
        gkey = game_name.strip().lower() or "default"

        if action == "list":
            return json.dumps(list(profiles.keys()), ensure_ascii=False)

        if action == "get":
            merged = dict(profiles.get("default", DEFAULT_DUALSHOCK2))
            if gkey in profiles:
                merged.update(profiles[gkey])
            return json.dumps({"game": gkey, "mapping": merged}, ensure_ascii=False)

        if action == "save":
            if not mapping:
                return "Hata: Kaydedilecek 'mapping' sözlüğü boş."
            base = dict(profiles.get(gkey, {}))
            for k, v in mapping.items():
                base[k.strip().lower()] = str(v).strip()
            profiles[gkey] = base
            _save_profiles(profiles)
            return f"Oyun profili kaydedildi: {gkey} ({len(mapping)} tuş güncellendi)."

        return f"Desteklenmeyen game_profile eylemi: {action}"

    async def game_input(steps: list[dict], game_name: str = "") -> str:
        if not game_mode_state["active"]:
            return "Oyun modu kapalı. Önce 'oyun moduna geç' diyerek game_mode(action='enter') başlatın."
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        if not steps:
            return "Hata: Uygulanacak tuş adımı boş."

        profiles = _load_profiles()
        gkey = (game_name or game_mode_state["game"]).strip().lower() or "default"
        keymap = dict(profiles.get("default", DEFAULT_DUALSHOCK2))
        if gkey in profiles:
            keymap.update(profiles[gkey])

        executed = []
        for step in steps[:25]:
            raw_key = str(step.get("key", "")).strip()
            if not raw_key:
                continue
            resolved = keymap.get(raw_key.lower(), raw_key)
            hold = max(0.05, min(float(step.get("hold", 0.12)), 5.0))
            wait = max(0.0, min(float(step.get("wait", 0.08)), 3.0))

            p_down = await asyncio.create_subprocess_exec(
                "xdotool", "keydown", resolved,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await p_down.wait()
            try:
                await asyncio.sleep(hold)
            finally:
                p_up = await asyncio.create_subprocess_exec(
                    "xdotool", "keyup", resolved,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                await p_up.wait()
            if wait > 0:
                await asyncio.sleep(wait)
            executed.append(f"{resolved}({hold:.2f}s)")

        return f"Oyun komutları uygulandı ({gkey}): " + " -> ".join(executed)

    registry.register(
        "game_mode",
        "Oyun modunu başlatır (enter), kapatıp normale döner (exit) veya durumunu kontrol eder (status). game_input yalnızca oyun modu açıkken çalışır.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["enter", "exit", "status"]},
                "game_name": {"type": "string"},
            },
            "required": ["action"],
        },
        game_mode,
    )
    registry.register(
        "game_profile",
        "Oyunlar (PCSX2/DualShock 2 vb.) için tuş/aksiyon profillerini listeler, okur veya yeni tuş eşlemesi öğretir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "save", "list"]},
                "game_name": {"type": "string"},
                "mapping": {"type": "object"},
            },
            "required": ["action"],
        },
        game_profile,
    )
    registry.register(
        "game_input",
        "Oyunlarda tuşa basılı tutma (hold) ve kombo dizileri (steps=[{key, hold, wait}]) uygular; DualShock 2 adlarını (cross, circle, square, triangle, up, down, left, right, l1, r1, start) veya öğretilen aksiyonları otomatik çözer.",
        {
            "type": "object",
            "properties": {
                "game_name": {"type": "string"},
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "key": {"type": "string"},
                            "hold": {"type": "number"},
                            "wait": {"type": "number"},
                        },
                        "required": ["key"],
                    },
                },
            },
            "required": ["steps"],
        },
        game_input,
    )
