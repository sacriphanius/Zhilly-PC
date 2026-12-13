"""Vosk tabanlı çevrimdışı uyandırma kelimesi ("zilli") ve RMS VAD."""

import json
import logging
import re
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_VOSK_MODEL = Path.home() / ".cache" / "vosk" / "vosk-model-small-tr-0.3"

# Küçük Türkçe modelde "zilli" kelimesi sözlükte yok; en yakın çıktıları tetikleyici sayıyoruz.
WAKE_TOKENS = {
    "zilli", "zili", "zil", "zilin", "zeli", "zelli", "şili", "şilli",
    "sili", "silli", "cili", "jili", "cilli", "zilla", "zile",
}


def compute_rms(pcm_bytes: bytes) -> float:
    """16-bit PCM çerçevesinin RMS enerjisini döndürür."""
    if not pcm_bytes:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples)))


class WakeWordDetector:
    """STANDBY modunda mikrofonu dinleyip 'zilli' benzeri kelimeleri algılar."""

    def __init__(self, sample_rate: int = 16000, model_path: Path = DEFAULT_VOSK_MODEL) -> None:
        self.enabled = False
        self._rec = None
        self._last_partial = ""
        if not model_path.exists():
            logger.warning("Vosk modeli bulunamadı: %s", model_path)
            return
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError:
            logger.warning("'vosk' kurulu değil (python3 -m pip install --user vosk); sesle uyandırma kapalı.")
            return
        try:
            SetLogLevel(-1)
            self._rec = KaldiRecognizer(Model(str(model_path)), sample_rate)
            self.enabled = True
            logger.info("Sesle uyandırma aktif: 'zilli' (Vosk).")
        except Exception as exc:
            logger.warning("Vosk başlatılamadı: %s", exc)

    def reset(self) -> None:
        if self._rec is not None:
            self._rec.Reset()
            self._last_partial = ""

    @staticmethod
    def _matches(text: str) -> bool:
        return any(tok in WAKE_TOKENS for tok in re.findall(r"\w+", text.lower()))

    def process_frame(self, pcm_bytes: bytes) -> bool:
        if not self.enabled or self._rec is None:
            return False
        if self._rec.AcceptWaveform(pcm_bytes):
            text = json.loads(self._rec.Result()).get("text", "")
            if text:
                logger.info("Duyulan: '%s'", text)
        else:
            text = json.loads(self._rec.PartialResult()).get("partial", "")
            if text and text != self._last_partial:
                self._last_partial = text
                logger.debug("Kısmi: '%s'", text)

        if text and self._matches(text):
            logger.info("Uyandırma kelimesi algılandı: '%s'", text)
            self._rec.Reset()
            self._last_partial = ""
            return True
        return False
