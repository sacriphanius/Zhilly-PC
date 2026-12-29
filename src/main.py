import argparse
import asyncio
import logging

from doctor import run_doctor
from identity import DeviceIdentity
from mcp.registry import TOOL_PROFILES
from ota_auth import check_ota_and_activate
from ws_client import run_voice_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


async def run(
    show_eyes: bool = True,
    wake_word: bool = False,
    eye_theme: str = "cyber",
    idle_sound: bool = True,
    tool_profile: str = "all",
) -> None:
    identity = DeviceIdentity.load_or_create()
    logging.info(
        "Kimlik yüklendi (device_id=%s, serial=%s)",
        identity.device_id,
        identity.serial_number,
    )
    identity = await check_ota_and_activate(identity)
    await run_voice_session(
        identity,
        show_eyes=show_eyes,
        wake_word=wake_word,
        eye_theme=eye_theme,
        idle_sound=idle_sound,
        tool_profile=tool_profile,
    )


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description="XiaoZhi Linux Cardputer Köprüsü")
        parser.add_argument(
            "-x", "--no-eyes", action="store_true", help="Göz penceresi olmadan çalıştır"
        )
        parser.add_argument(
            "-w", "--wake", action="store_true", help="STANDBY'da 'zilli' diyerek sesle uyandır"
        )
        parser.add_argument(
            "-t",
            "--theme",
            choices=["cyber", "classic"],
            default="cyber",
            help="Göz penceresi teması (varsayılan: cyber)",
        )
        parser.add_argument(
            "-q",
            "--quiet-idle",
            action="store_true",
            help="STANDBY'da 10 dakikada bir çıkan boşta robot seslerini kapat",
        )
        parser.add_argument(
            "-p",
            "--profile",
            choices=list(TOOL_PROFILES.keys()),
            default="all",
            help="Yüklenecek MCP araç profili (varsayılan: all)",
        )
        parser.add_argument(
            "--doctor",
            action="store_true",
            help="Sistem, ses, görsel arayüz ve bağımlılık kontrollerini çalıştır",
        )
        args = parser.parse_args()
        if args.doctor:
            raise SystemExit(run_doctor())
        asyncio.run(
            run(
                show_eyes=not args.no_eyes,
                wake_word=args.wake,
                eye_theme=args.theme,
                idle_sound=not args.quiet_idle,
                tool_profile=args.profile,
            )
        )
    except KeyboardInterrupt:
        print("\nÇıkış yapıldı.")
