"""Yeni USB aygıtı takıldığında proaktif uyarı veren gözlemci."""

import asyncio
import logging
import shutil
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)


async def _list_usb() -> set[str]:
    proc = await asyncio.create_subprocess_exec(
        "lsusb",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate()
    return {line.strip() for line in (out or b"").decode("utf-8", errors="replace").splitlines() if line.strip()}


async def watch_usb_devices(
    on_new_device: Callable[[str], Coroutine[Any, Any, None]],
    interval: float = 3.0,
) -> None:
    """lsusb listesini izler; yeni USB cihazı takılınca on_new_device çağırır."""
    if not shutil.which("lsusb"):
        logger.warning("'lsusb' bulunamadı; USB gözlemcisi devre dışı.")
        return

    known = await _list_usb()
    while True:
        await asyncio.sleep(interval)
        current = await _list_usb()
        added = current - known
        for dev in sorted(added):
            try:
                await on_new_device(dev)
            except Exception:
                logger.exception("USB uyarı işleyicisi hatası")
        known = current
