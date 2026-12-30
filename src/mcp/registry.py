import asyncio
import inspect
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterator

logger = logging.getLogger(__name__)

TOOL_PROFILES: dict[str, set[str] | None] = {
    "all": None,
    "daily": {"core", "system", "desktop", "vision", "web", "notes", "memory", "wellbeing", "ops"},
    "security": {"core", "system", "security", "lan_security", "hackrf", "web", "ops", "notes", "memory"},
    "media": {"core", "desktop", "vision", "video", "krita", "web", "notes", "ops"},
    "game": {"core", "game", "desktop", "web", "ops"},
    "minimal": {"core", "system", "web", "notes", "memory"},
}


@dataclass
class McpTool:
    name: str
    description: str | Callable[[], str]
    input_schema: Dict[str, Any]
    handler: Callable[..., Any]
    category: str = "core"
    timeout_seconds: float | None = None


def _filter_handler_args(handler: Callable[..., Any], args: Dict[str, Any], tool_name: str) -> Dict[str, Any]:
    try:
        sig = inspect.signature(handler)
    except (ValueError, TypeError):
        return args
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return args
    allowed = set(params.keys())
    extra = [k for k in args if k not in allowed]
    if extra:
        logger.warning("MCP araç '%s' için bilinmeyen argümanlar yok sayıldı: %s", tool_name, extra)
        return {k: v for k, v in args.items() if k in allowed}
    return args


class McpRegistry:

    def __init__(self, default_timeout: float = 45.0, profile: str = "all") -> None:
        self._tools: Dict[str, McpTool] = {}
        self._default_timeout = default_timeout
        self._current_category = "core"
        self._profile = profile if profile in TOOL_PROFILES else "all"

    @property
    def profile(self) -> str:
        return self._profile

    def set_profile(self, profile: str) -> str:
        key = (profile or "all").strip().lower()
        if key not in TOOL_PROFILES:
            valid = ", ".join(TOOL_PROFILES.keys())
            raise ValueError(f"Geçersiz profil '{profile}'. Geçerli profiller: {valid}")
        self._profile = key
        return self._profile

    @contextmanager
    def category(self, name: str) -> Iterator[None]:
        prev = self._current_category
        self._current_category = name
        try:
            yield
        finally:
            self._current_category = prev

    def register(
        self,
        name: str,
        description: str | Callable[[], str],
        input_schema: Dict[str, Any],
        handler: Callable[..., Any],
        category: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._tools[name] = McpTool(
            name=name,
            description=description,
            input_schema=input_schema,
            handler=handler,
            category=category or self._current_category,
            timeout_seconds=timeout_seconds,
        )

    def list_tools_for_profile(self, profile: str | None = None) -> list[McpTool]:
        prof = profile or self._profile
        allowed = TOOL_PROFILES.get(prof)
        if allowed is None:
            return list(self._tools.values())
        return [t for t in self._tools.values() if t.category in allowed or t.category == "core"]

    async def handle_message(self, payload: Dict[str, Any]) -> Dict[str, Any] | None:
        msg_id = payload.get("id")
        method = payload.get("method", "")
        params = payload.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "xiaozhi-linux-cardputer", "version": "1.0.0"},
                },
            }

        if method == "notifications/initialized":
            return None

        if method == "tools/list":
            tools = [
                {
                    "name": t.name,
                    "description": t.description() if callable(t.description) else t.description,
                    "inputSchema": t.input_schema,
                }
                for t in self.list_tools_for_profile()
            ]
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": tools},
            }

        if method == "tools/call":
            name = params.get("name", "")
            raw_args = params.get("arguments") or {}
            if not isinstance(raw_args, dict):
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": "Hata: 'arguments' bir nesne (dict) olmalıdır."}],
                        "isError": True,
                    },
                }
            tool = self._tools.get(name)
            if not tool:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Bilinmeyen araç: {name}"},
                }
            args = _filter_handler_args(tool.handler, raw_args, name)
            timeout = tool.timeout_seconds if tool.timeout_seconds is not None else self._default_timeout
            try:
                res = tool.handler(**args)
                if inspect.isawaitable(res):
                    if timeout and timeout > 0:
                        res = await asyncio.wait_for(res, timeout=timeout)
                    else:
                        res = await res
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": str(res)}],
                        "isError": False,
                    },
                }
            except asyncio.TimeoutError:
                logger.warning("MCP araç zaman aşımı (%s, %.1fs)", name, timeout or 0)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [
                            {
                                "type": "text",
                                "text": f"Hata: '{name}' aracı {timeout:.0f} saniye içinde yanıt vermedi (zaman aşımı).",
                            }
                        ],
                        "isError": True,
                    },
                }
            except Exception as exc:
                logger.exception("MCP araç hatası (%s)", name)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Hata: {exc}"}],
                        "isError": True,
                    },
                }

        if msg_id is not None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Desteklenmeyen metot: {method}"},
            }
        return None
