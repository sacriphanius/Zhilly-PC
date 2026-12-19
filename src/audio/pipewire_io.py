import asyncio
import functools
import logging
import random
import subprocess
import time
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


@functools.lru_cache(maxsize=1)
def _pw_cat_supports_raw() -> bool:
    try:
        res = subprocess.run(
            ["pw-cat", "--help"],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        return "--raw" in (res.stdout or "") or "--raw" in (res.stderr or "")
    except Exception:
        return False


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
        self._last_playback_ts: float = 0.0

    async def start_capture(self) -> None:
        if self._rec_proc is not None:
            return
        cmd = ["pw-cat", "--record"]
        if _pw_cat_supports_raw():
            cmd.append("--raw")
        cmd.extend([
            "--rate",
            str(self.capture_rate),
            "--channels",
            "1",
            "--format",
            "s16",
            "-",
        ])
        self._rec_proc = await asyncio.create_subprocess_exec(
            *cmd,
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
        cmd = ["pw-cat", "--playback"]
        if _pw_cat_supports_raw():
            cmd.append("--raw")
        cmd.extend([
            "--rate",
            str(self.playback_rate),
            "--channels",
            "1",
            "--format",
            "s16",
            "-",
        ])
        self._play_proc = await asyncio.create_subprocess_exec(
            *cmd,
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
                self.playback_level = max(self.playback_level * 0.4, min(1.0, rms / 5000.0))
                self._last_playback_ts = time.monotonic()
            for _ in range(2):
                await self._ensure_playback()
                if self._play_proc and self._play_proc.stdin:
                    try:
                        self._play_proc.stdin.write(pcm_bytes)
                        await self._play_proc.stdin.drain()
                        break
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        self._play_proc = None
            if self._play_queue.empty() and (time.monotonic() - self._last_playback_ts) > 0.25:
                self.playback_level = 0.0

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

    async def play_thinking_chime(self) -> None:
        sr = self.playback_rate
        t = np.linspace(0, 0.055, int(sr * 0.055), endpoint=False)
        env = np.sin(np.pi * t / 0.055)
        tone = 0.10 * env * np.sin(2 * np.pi * 740.0 * t)
        gap = np.zeros(int(sr * 0.045), dtype=np.float64)
        tone2 = 0.08 * env * np.sin(2 * np.pi * 987.77 * t)
        wave = np.concatenate([tone, gap, tone2])
        pcm = (wave * 32767.0).astype(np.int16).tobytes()
        await self.write_playback(pcm)

    async def play_idle_sound(self) -> None:
        sr = self.playback_rate
        kind = random.randint(0, 2)
        if kind == 0:
            t = np.linspace(0, 0.36, int(sr * 0.36), endpoint=False)
            freq = np.linspace(600.0, 220.0, len(t))
            phase = 2 * np.pi * np.cumsum(freq) / sr
            env = np.sin(np.pi * t / 0.36)
            wave = 0.12 * env * np.sin(phase)
        elif kind == 1:
            parts = []
            for f, dur in ((520.0, 0.07), (780.0, 0.07), (640.0, 0.09)):
                t = np.linspace(0, dur, int(sr * dur), endpoint=False)
                parts.append(0.12 * np.sin(np.pi * t / dur) * np.sin(2 * np.pi * f * t))
                parts.append(np.zeros(int(sr * 0.025)))
            wave = np.concatenate(parts)
        else:
            parts = []
            for f, dur in ((330.0, 0.14), (260.0, 0.20)):
                t = np.linspace(0, dur, int(sr * dur), endpoint=False)
                parts.append(0.11 * np.sin(np.pi * t / dur) * np.sin(2 * np.pi * f * t))
                parts.append(np.zeros(int(sr * 0.04)))
            wave = np.concatenate(parts)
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
