import asyncio
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

import aiohttp

REPO_DIR = Path(__file__).resolve().parents[1]
LATEST_RELEASE_API = "https://api.github.com/repos/sacriphanius/Zhilly-PC/releases/latest"


async def _run_git(*args: str, timeout: float = 15.0) -> tuple[int, str]:
    if not shutil.which("git") or not (REPO_DIR / ".git").exists():
        return 1, "Git deposu bulunamadı."
    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(REPO_DIR),
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace").strip()


async def check_for_updates() -> Dict[str, Any]:
    rc_fetch, fetch_out = await _run_git("fetch", "origin", "main", "--quiet", timeout=15.0)
    behind = 0
    if rc_fetch == 0:
        rc_cnt, cnt_out = await _run_git("rev-list", "--count", "HEAD..origin/main")
        if rc_cnt == 0 and cnt_out.isdigit():
            behind = int(cnt_out)

    latest_tag = ""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(LATEST_RELEASE_API, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    latest_tag = str(data.get("tag_name") or "")
    except Exception:
        pass

    if rc_fetch != 0 and not latest_tag:
        return {
            "ok": False,
            "behind": 0,
            "latest_tag": "",
            "error": fetch_out or "GitHub bağlantısı kurulamadı.",
        }

    return {
        "ok": True,
        "behind": behind,
        "latest_tag": latest_tag,
        "has_update": behind > 0,
    }


async def apply_update() -> Dict[str, Any]:
    rc_pull, pull_out = await _run_git("pull", "--ff-only", "origin", "main", timeout=30.0)
    if rc_pull != 0:
        return {"ok": False, "output": pull_out}

    req_file = REPO_DIR / "requirements.txt"
    if req_file.exists():
        cmd = [sys.executable, "-m", "pip", "install", "--user", "--break-system-packages", "-r", str(req_file)]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=60.0)
        if proc.returncode != 0:
            cmd2 = [sys.executable, "-m", "pip", "install", "--user", "-r", str(req_file)]
            proc2 = await asyncio.create_subprocess_exec(
                *cmd2,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            await asyncio.wait_for(proc2.communicate(), timeout=60.0)

    return {"ok": True, "output": pull_out or "Güncellendi."}
