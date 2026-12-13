"""XiaoZhi OTA ve terminal PIN aktivasyon istemcisi."""

import asyncio
import logging
from pathlib import Path
from typing import Any

import aiohttp

from identity import DEFAULT_IDENTITY_PATH, DeviceIdentity

logger = logging.getLogger(__name__)


def _build_headers(identity: DeviceIdentity) -> dict[str, str]:
    return {
        "Activation-Version": "1",
        "Device-Id": identity.device_id,
        "Client-Id": identity.client_id,
        "User-Agent": identity.user_agent,
        "Accept-Language": identity.language,
        "Content-Type": "application/json",
    }


def _build_system_info(identity: DeviceIdentity) -> dict[str, Any]:
    return {
        "version": 2,
        "language": identity.language,
        "flash_size": 8388608,
        "minimum_free_heap_size": 4194304,
        "mac_address": identity.device_id,
        "uuid": identity.client_id,
        "chip_model_name": "esp32s3",
        "application": {
            "name": "xiaozhi",
            "version": "1.0.0",
        },
        "board": {
            "type": "m5stack-cardputer",
            "name": "m5stack-cardputer",
        },
    }


async def check_ota_and_activate(
    identity: DeviceIdentity,
    identity_path: Path = DEFAULT_IDENTITY_PATH,
    poll_interval: float = 5.0,
) -> DeviceIdentity:
    """OTA sunucusuna bağlanır; aktivasyon gerekiyorsa PIN basıp onay bekler."""
    headers = _build_headers(identity)
    payload = _build_system_info(identity)

    async with aiohttp.ClientSession(headers=headers) as session:
        while True:
            async with session.post(identity.ota_url, json=payload) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise RuntimeError(f"OTA isteği başarısız ({resp.status}): {text}")
                data = await resp.json()

            ws_info = data.get("websocket") or {}
            if ws_info.get("url"):
                identity.websocket_url = ws_info["url"]
            if ws_info.get("token"):
                identity.token = ws_info["token"]
            identity.save(identity_path)

            activation = data.get("activation")
            if not activation or not activation.get("code"):
                logger.info("Cihaz aktif. WebSocket URL: %s", identity.websocket_url)
                return identity

            code = activation["code"]
            message = activation.get("message", "")
            print("\n" + "=" * 52)
            print(f"  XIAOZHI AKTİVASYON PIN KODU: {code}")
            if message:
                print(f"  Bilgi: {message}")
            print("  XiaoZhi konsolundan bu PIN ile cihazı ekleyin...")
            print("=" * 52 + "\n", flush=True)

            await asyncio.sleep(poll_interval)
