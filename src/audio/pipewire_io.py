import asyncio
import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


class PipeWireAudio:

    def __init__(
        self,
        capture_rate: int = 16000,
        playback_rate: int = 24000,
        frame_duration_ms: int = 60,
    ) -> None:
        self.capture_rate = capture_rate
        self.playback_rate = playback_rate
        self.capture_chunk_bytes = int(capture_rate * frame_duration_ms / 1000) * 2
        self._rec_proc: Optional[asyncio.subprocess.Process] = None
        self._play_proc: Optional[asyncio.subprocess.Process] = None
        self._play_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._play_task: Optional[asyncio.Task] = None
        self.playback_level: float = 0.0

    async def start_capture(self) -> None:
        if self._rec_proc is not None:
            return
        self._rec_proc = await asyncio.create_subprocess_exec(
            "pw-cat",
            "--record",
            "--rate",
            str(self.capture_rate),
            "--channels",
            "1",
            "--format",
            "s16",
            "-",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        logger.info("PipeWire mikrofon yakalama başlatıldı (%d Hz).", self.capture_rate)

    async def read_capture_frame(self) -> Optional[bytes]:
        if not self._rec_proc or not self._rec_proc.stdout:
            return None
        try:
            return await self._rec_proc.stdout.readexactly(self.capture_chunk_bytes)
        except asyncio.IncompleteReadError:
            return None

    async def _ensure_playback(self) -> None:
        if self._play_proc is not None and self._play_proc.returncode is None:
            return
        self._play_proc = await asyncio.create_subprocess_exec(
            "pw-cat",
            "--playback",
            "--rate",
            str(self.playback_rate),
            "--channels",
            "1",
            "--format",
            "s16",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )

    def _ensure_worker(self) -> None:
        if self._play_task is None or self._play_task.done():
            self._play_task = asyncio.create_task(self._playback_worker())

    async def _playback_worker(self) -> None:
        while True:
            pcm_bytes = await self._play_queue.get()
            if pcm_bytes:
                samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
                self.playback_level = min(1.0, rms / 7500.0)
            for _ in range(2):
                await self._ensure_playback()
                if self._play_proc and self._play_proc.stdin:
                    try:
                        self._play_proc.stdin.write(pcm_bytes)
                        await self._play_proc.stdin.drain()
                        break
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        self._play_proc = None

    async def write_playback(self, pcm_bytes: bytes) -> None:
        self._ensure_worker()
        self._play_queue.put_nowait(pcm_bytes)

    async def play_wake_chime(self) -> None:
        sr = self.playback_rate
        t1 = np.linspace(0, 0.08, int(sr * 0.08), endpoint=False)
        t2 = np.linspace(0, 0.10, int(sr * 0.10), endpoint=False)
        env1 = np.sin(np.pi * t1 / 0.08)
        env2 = np.sin(np.pi * t2 / 0.10)
        tone1 = 0.25 * env1 * np.sin(2 * np.pi * 587.33 * t1)
        tone2 = 0.25 * env2 * np.sin(2 * np.pi * 880.00 * t2)
        wave = np.concatenate([tone1, tone2])
        pcm = (wave * 32767.0).astype(np.int16).tobytes()
        await self.write_playback(pcm)

    async def flush_playback(self) -> None:
        self.playback_level = 0.0
        while not self._play_queue.empty():
            try:
                self._play_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        if self._play_proc is not None and self._play_proc.returncode is None:
            self._play_proc.terminate()
            try:
                await asyncio.wait_for(self._play_proc.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                self._play_proc.kill()
            self._play_proc = None

    async def close(self) -> None:
        if self._play_task is not None:
            self._play_task.cancel()
            self._play_task = None
        await self.flush_playback()
        if self._rec_proc is not None and self._rec_proc.returncode is None:
            self._rec_proc.terminate()
            try:
                await asyncio.wait_for(self._rec_proc.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                self._rec_proc.kill()
            self._rec_proc = None
