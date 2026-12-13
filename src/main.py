"""XiaoZhi Linux Cardputer Köprüsü — Giriş Noktası."""

import argparse
import asyncio
import logging

from identity import DeviceIdentity
from ota_auth import check_ota_and_activate
from ws_client import run_voice_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


async def run(show_eyes: bool = True, wake_word: bool = False) -> None:
    identity = DeviceIdentity.load_or_create()
    logging.info(
        "Kimlik yüklendi (device_id=%s, serial=%s)",
        identity.device_id,
        identity.serial_number,
    )
    identity = await check_ota_and_activate(identity)
    await run_voice_session(identity, show_eyes=show_eyes, wake_word=wake_word)


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description="XiaoZhi Linux Cardputer Köprüsü")
        parser.add_argument(
            "-x", "--no-eyes", action="store_true", help="Göz penceresi olmadan çalıştır"
        )
        parser.add_argument(
            "-w", "--wake", action="store_true", help="STANDBY'da 'zilli' diyerek sesle uyandır"
        )
        args = parser.parse_args()
        asyncio.run(run(show_eyes=not args.no_eyes, wake_word=args.wake))
    except KeyboardInterrupt:
        print("\nÇıkış yapıldı.")
