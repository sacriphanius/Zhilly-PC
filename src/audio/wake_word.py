"""Basit enerji tabanlı VAD."""

import numpy as np


def compute_rms(pcm_bytes: bytes) -> float:
    """16-bit PCM çerçevesinin RMS enerjisini döndürür."""
    if not pcm_bytes:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples)))
