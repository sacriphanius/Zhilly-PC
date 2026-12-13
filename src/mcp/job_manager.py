"""Arka plan görev yöneticisi (uzun süren işlemler için)."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Dict, Optional


@dataclass
class JobInfo:
    job_id: str
    command: str
    status: str = "running"
    returncode: Optional[int] = None
    output: str = ""
    started_at: float = field(default_factory=time.time)


class JobManager:
    """Sohbeti bloklamadan arka plan komutları çalıştırır."""

    def __init__(
        self,
        on_complete: Optional[Callable[[JobInfo], Coroutine[Any, Any, None]]] = None,
    ) -> None:
        self.jobs: Dict[str, JobInfo] = {}
        self._on_complete = on_complete

    async def start_job(self, command: str) -> JobInfo:
        job_id = uuid.uuid4().hex[:8]
        info = JobInfo(job_id=job_id, command=command)
        self.jobs[job_id] = info

        async def _runner() -> None:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout, _ = await proc.communicate()
            info.returncode = proc.returncode
            info.output = (stdout or b"").decode("utf-8", errors="replace")[-2000:]
            info.status = "done" if proc.returncode == 0 else "failed"
            if self._on_complete is not None:
                try:
                    await self._on_complete(info)
                except Exception:
                    pass

        asyncio.create_task(_runner())
        return info

    def get_status(self, job_id: str) -> Optional[JobInfo]:
        return self.jobs.get(job_id)

    def list_jobs(self) -> list[dict]:
        return [
            {
                "job_id": j.job_id,
                "command": j.command,
                "status": j.status,
                "returncode": j.returncode,
            }
            for j in self.jobs.values()
        ]
