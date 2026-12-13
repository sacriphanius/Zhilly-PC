"""PipeWire (pw-cat) üzerinden mikrofon yakalama ve TTS oynatma."""

import asyncio
import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


class PipeWireAudio:
    """16 kHz mono mikrofon yakalama ve 24 kHz mono TTS oynatma."""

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

    async def write_playback(self, pcm_bytes: bytes) -> None:
        await self._ensure_playback()
        if self._play_proc and self._play_proc.stdin:
            self._play_proc.stdin.write(pcm_bytes)
            await self._play_proc.stdin.drain()

    async def play_wake_chime(self) -> None:
        """Uyandırma anında kısa, yumuşak bir iki notalı sesli geri bildirim çalar."""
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
        """Barge-in durumunda aktif oynatma kuyruğunu anında temizler."""
        if self._play_proc is not None and self._play_proc.returncode is None:
            self._play_proc.terminate()
            try:
                await asyncio.wait_for(self._play_proc.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                self._play_proc.kill()
            self._play_proc = None

    async def close(self) -> None:
        await self.flush_playback()
        if self._rec_proc is not None and self._rec_proc.returncode is None:
            self._rec_proc.terminate()
            try:
                await asyncio.wait_for(self._rec_proc.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                self._rec_proc.kill()
            self._rec_proc = None
