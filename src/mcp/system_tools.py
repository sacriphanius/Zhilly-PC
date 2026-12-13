"""Sistem bilgisi, dosya işlemleri, shell ve uyku MCP araçları."""

import asyncio
import json
import os
import shutil
from pathlib import Path

from mcp.job_manager import JobManager
from mcp.registry import McpRegistry
from security.guard import SecurityGuard
from state_machine import StateMachine


async def _run_cmd(cmd: str) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace").strip()


def register_system_tools(
    registry: McpRegistry,
    guard: SecurityGuard,
    jobs: JobManager,
    sm: StateMachine,
) -> None:
    async def system_info() -> str:
        load1, load5, load15 = os.getloadavg()
        disk = shutil.disk_usage("/")
        _, mem_out = await _run_cmd("free -m | awk 'NR==2{print $3\"/\"$2\" MB\"}'")
        return json.dumps(
            {
                "load_avg": [round(load1, 2), round(load5, 2), round(load15, 2)],
                "ram_used_total": mem_out,
                "disk_free_gb": round(disk.free / (1024**3), 1),
            },
            ensure_ascii=False,
        )

    def file_ops(action: str, path: str) -> str:
        target = guard.check_path(path)
        if action == "list":
            if not target.is_dir():
                return f"Dizin değil: {target}"
            items = sorted(p.name for p in target.iterdir())[:50]
            return json.dumps(items, ensure_ascii=False)
        if action == "read":
            if not target.is_file():
                return f"Dosya değil: {target}"
            return target.read_text(encoding="utf-8", errors="replace")[:4000]
        return f"Desteklenmeyen action: {action}"

    async def run_shell(command: str, background: bool = False, confirmed: bool = False) -> str:
        guard.check_shell_command(command, confirmed=confirmed)
        if background:
            info = await jobs.start_job(command)
            return json.dumps({"job_id": info.job_id, "status": info.status})
        rc, out = await _run_cmd(command)
        return f"[rc={rc}]\n{out[:3000]}"

    def job_status(job_id: str = "") -> str:
        if not job_id:
            return json.dumps(jobs.list_jobs(), ensure_ascii=False)
        info = jobs.get_status(job_id)
        if not info:
            return f"İş bulunamadı: {job_id}"
        return json.dumps(
            {
                "job_id": info.job_id,
                "status": info.status,
                "returncode": info.returncode,
                "output": info.output[-1000:],
            },
            ensure_ascii=False,
        )

    def enter_sleep() -> str:
        sm.request_sleep_after_tts()
        return "TTS tamamlanınca STANDBY durumuna geçilecek."

    registry.register(
        "system_info",
        "Bilgisayarın CPU yükü, RAM ve disk durumunu döndürür.",
        {"type": "object", "properties": {}},
        system_info,
    )
    registry.register(
        "file_ops",
        "İzinli dizinlerde dosya/dizin listeler veya okur.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "read"]},
                "path": {"type": "string"},
            },
            "required": ["action", "path"],
        },
        file_ops,
    )
    registry.register(
        "run_shell",
        "Linux kabuk komutu çalıştırır (uzun işler için background=true).",
        {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "background": {"type": "boolean"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["command"],
        },
        run_shell,
    )
    registry.register(
        "job_status",
        "Arka planda çalışan işlerin durumunu sorgular.",
        {
            "type": "object",
            "properties": {"job_id": {"type": "string"}},
        },
        job_status,
    )
    registry.register(
        "enter_sleep",
        "Veda sonrası TTS bitince cihazı uyku (STANDBY) moduna alır.",
        {"type": "object", "properties": {}},
        enter_sleep,
    )
