"""Kalıcı cihaz kimliği yönetimi (~/.config/xiaozhi-cardputer/identity.json)."""

import json
import random
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "xiaozhi-cardputer"
DEFAULT_IDENTITY_PATH = DEFAULT_CONFIG_DIR / "identity.json"
DEFAULT_OTA_URL = "https://api.tenclass.net/xiaozhi/ota/"


def _generate_mac() -> str:
    """Yerel yönetimli (locally administered) rastgele MAC adresi üretir."""
    first_byte = (random.randint(0x00, 0xFF) & 0xFE) | 0x02
    rest = [random.randint(0x00, 0xFF) for _ in range(5)]
    return ":".join(f"{b:02x}" for b in [first_byte, *rest])


@dataclass
class DeviceIdentity:
    device_id: str
    client_id: str
    serial_number: str
    ota_url: str = DEFAULT_OTA_URL
    websocket_url: str = ""
    token: str = ""
    language: str = "tr-TR"
    user_agent: str = "m5stack-cardputer/1.0.0"

    @classmethod
    def load_or_create(cls, path: Path = DEFAULT_IDENTITY_PATH) -> "DeviceIdentity":
        """Kimlik dosyasını yükler; yoksa yeni Cardputer kimliği üretip kaydeder."""
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(**data)

        client_uuid = str(uuid.uuid4())
        identity = cls(
            device_id=_generate_mac(),
            client_id=client_uuid,
            serial_number=f"CARDPUTER-{client_uuid[:8].upper()}",
        )
        identity.save(path)
        return identity

    def save(self, path: Path = DEFAULT_IDENTITY_PATH) -> None:
        """Kimliği diske yazar."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
