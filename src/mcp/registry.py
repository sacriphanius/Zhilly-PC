"""XiaoZhi MCP JSON-RPC 2.0 kayıt ve yönlendirme katmanı."""

import inspect
import logging
from dataclasses import dataclass
from typing import Any, Callable, Dict

logger = logging.getLogger(__name__)


@dataclass
class McpTool:
    name: str
    description: str
    input_schema: Dict[str, Any]
    handler: Callable[..., Any]


class McpRegistry:
    """MCP araçlarını kaydeder ve sunucudan gelen JSON-RPC çağrılarını yürütür."""

    def __init__(self) -> None:
        self._tools: Dict[str, McpTool] = {}

    def register(
        self,
        name: str,
        description: str,
        input_schema: Dict[str, Any],
        handler: Callable[..., Any],
    ) -> None:
        self._tools[name] = McpTool(
            name=name,
            description=description,
            input_schema=input_schema,
            handler=handler,
        )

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
                    "description": t.description,
                    "inputSchema": t.input_schema,
                }
                for t in self._tools.values()
            ]
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": tools},
            }

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            tool = self._tools.get(name)
            if not tool:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Bilinmeyen araç: {name}"},
                }
            try:
                res = tool.handler(**args)
                if inspect.isawaitable(res):
                    res = await res
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": str(res)}],
                        "isError": False,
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
