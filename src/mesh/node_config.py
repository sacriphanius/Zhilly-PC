import json
import socket
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

NODE_CONFIG_PATH = Path.home() / ".config" / "zhilly-pc" / "mesh_node.json"


@dataclass
class NodeConfig:
    node_id: str = ""
    name: str = ""
    wake_words: List[str] = field(default_factory=lambda: ["zilli"])
    mesh_key: str = "zhilly-mesh"
    visible: bool = True
    udp_port: int = 47777
    tcp_port: int = 47778

    @classmethod
    def load_or_create(cls, path: Path = NODE_CONFIG_PATH) -> "NodeConfig":
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                cfg = cls(
                    node_id=str(data.get("node_id") or uuid.uuid4().hex[:8]),
                    name=str(data.get("name") or socket.gethostname()),
                    wake_words=list(data.get("wake_words") or ["zilli"]),
                    mesh_key=str(data.get("mesh_key") or "zhilly-mesh"),
                    visible=bool(data.get("visible", True)),
                    udp_port=int(data.get("udp_port", 47777)),
                    tcp_port=int(data.get("tcp_port", 47778)),
                )
                return cfg
            except Exception:
                pass
        cfg = cls(
            node_id=uuid.uuid4().hex[:8],
            name=socket.gethostname(),
            wake_words=["zilli"],
            mesh_key="zhilly-mesh",
            visible=True,
        )
        cfg.save(path)
        return cfg

    def save(self, path: Path = NODE_CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
