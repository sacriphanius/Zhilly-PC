"""Sistem bilgisi, dosya işlemleri, shell ve uyku MCP araçları."""

import asyncio
import json
import os
import shlex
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

    async def read_document(path: str, page_start: int = 1, page_end: int = 5, offset: int = 0) -> str:
        target = guard.check_path(path)
        if not target.is_file():
            return f"Dosya bulunamadı: {target}"
        if target.suffix.lower() == ".pdf":
            if not shutil.which("pdftotext"):
                return "Hata: 'pdftotext' bulunamadı."
            proc = await asyncio.create_subprocess_exec(
                "pdftotext",
                "-f",
                str(max(1, page_start)),
                "-l",
                str(max(page_start, page_end)),
                "-layout",
                str(target),
                "-",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await proc.communicate()
            if proc.returncode != 0:
                return f"PDF okunamadı: {err.decode('utf-8', errors='replace').strip()}"
            text = out.decode("utf-8", errors="replace").strip()
            return text[offset : offset + 4000] if text else "(PDF sayfasında metin bulunamadı)"

        text = target.read_text(encoding="utf-8", errors="replace")
        return text[offset : offset + 4000]

    def find_docs(directory: str = "~", query: str = "", ext: str = "") -> str:
        base = guard.check_path(directory)
        if not base.is_dir():
            return f"Dizin değil: {base}"
        q_low = query.strip().lower()
        ext_low = ext.strip().lower()
        if ext_low and not ext_low.startswith("."):
            ext_low = "." + ext_low

        matches = []
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__", "build")]
            for fname in files:
                if fname.startswith("."):
                    continue
                if ext_low and not fname.lower().endswith(ext_low):
                    continue
                if q_low and q_low not in fname.lower():
                    continue
                matches.append(str(Path(root) / fname))
                if len(matches) >= 30:
                    return json.dumps(matches, ensure_ascii=False)
        return json.dumps(matches, ensure_ascii=False) if matches else "Eşleşen doküman bulunamadı."

    async def process_tools(action: str, target: str = "") -> str:
        if action == "top":
            _, out = await _run_cmd("ps -eo pid,comm,%cpu,%mem --sort=-%mem | head -n 8")
            return out
        if action == "temps":
            if not shutil.which("sensors"):
                return "Hata: 'sensors' (lm-sensors) kurulu değil."
            _, out = await _run_cmd("sensors | head -n 30")
            return out
        if action == "kill" and target:
            rc, out = await _run_cmd(f"pkill -f {shlex.quote(target)}")
            return f"Kapatma sinyali gönderildi: {target}" if rc == 0 else f"Eşleşen süreç bulunamadı: {target}"
        return "Geçersiz process_tools parametresi."

    async def bluetooth_ops(action: str, device_mac: str = "") -> str:
        if not shutil.which("bluetoothctl"):
            return "Hata: 'bluetoothctl' kurulu değil."
        if action == "list":
            _, out = await _run_cmd("bluetoothctl devices")
            return out or "Eşleşmiş Bluetooth aygıtı yok."
        if action == "connect" and device_mac:
            _, out = await _run_cmd(f"bluetoothctl connect {shlex.quote(device_mac)}")
            return out
        if action == "disconnect" and device_mac:
            _, out = await _run_cmd(f"bluetoothctl disconnect {shlex.quote(device_mac)}")
            return out
        return "Geçersiz bluetooth_ops parametresi."

    async def git_ops(action: str, directory: str = ".", limit: int = 5) -> str:
        base = guard.check_path(directory)
        if not (base / ".git").exists():
            return f"Git deposu bulunamadı: {base}"
        if action == "status":
            _, out = await _run_cmd(f"git -C {shlex.quote(str(base))} status --short")
            return out or "Çalışma dizini temiz."
        if action == "log":
            _, out = await _run_cmd(f"git -C {shlex.quote(str(base))} log --oneline -n {max(1, min(limit, 15))}")
            return out or "Commit bulunamadı."
        if action == "diff":
            _, out = await _run_cmd(f"git -C {shlex.quote(str(base))} diff --stat")
            return out or "Değişiklik yok."
        return "Geçersiz git_ops eylemi."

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
    registry.register(
        "read_document",
        "PDF (sayfa aralığıyla) veya metin/Markdown/kod dosyasını (offset ile) okuyup özetlenmek üzere döndürür.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "page_start": {"type": "integer"},
                "page_end": {"type": "integer"},
                "offset": {"type": "integer"},
            },
            "required": ["path"],
        },
        read_document,
    )
    registry.register(
        "find_docs",
        "Belirtilen dizinde PDF, Markdown veya isimle eşleşen dokümanları arar.",
        {
            "type": "object",
            "properties": {
                "directory": {"type": "string"},
                "query": {"type": "string"},
                "ext": {"type": "string"},
            },
        },
        find_docs,
    )
    registry.register(
        "process_tools",
        "En çok kaynak tüketen süreçleri listeler, donanım sıcaklıklarını okur veya donan uygulamayı kapatır.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["top", "temps", "kill"]},
                "target": {"type": "string"},
            },
            "required": ["action"],
        },
        process_tools,
    )
    registry.register(
        "bluetooth_ops",
        "Bluetooth cihazlarını listeler, bağlar veya bağlantısını keser.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "connect", "disconnect"]},
                "device_mac": {"type": "string"},
            },
            "required": ["action"],
        },
        bluetooth_ops,
    )
    registry.register(
        "git_ops",
        "Proje klasöründe git durumunu, son commit'leri veya değişiklik özetini gösterir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "log", "diff"]},
                "directory": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["action"],
        },
        git_ops,
    )
