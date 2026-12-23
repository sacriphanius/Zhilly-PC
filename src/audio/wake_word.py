import json
import logging
import re
from pathlib import Path

import numpy as np

from i18n import get_lang

logger = logging.getLogger(__name__)

DEFAULT_VOSK_MODEL = Path.home() / ".cache" / "vosk" / "vosk-model-small-tr-0.3"
EN_VOSK_MODEL = Path.home() / ".cache" / "vosk" / "vosk-model-small-en-us-0.15"


def _resolve_vosk_model(model_path: Path) -> Path:
    if get_lang() == "en" and EN_VOSK_MODEL.exists():
        return EN_VOSK_MODEL
    if model_path.exists():
        return model_path
    if EN_VOSK_MODEL.exists():
        return EN_VOSK_MODEL
    return model_path


DEFAULT_WAKE_TOKENS = {
    "zilli", "zili", "zil", "zilin", "zeli", "zelli", "şili", "şilli",
    "sili", "silli", "cili", "jili", "cilli", "zilla", "zile",
    "zhilly", "zilly", "chili", "silly",
}


def compute_rms(pcm_bytes: bytes) -> float:
    if not pcm_bytes:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples)))


class WakeWordDetector:

    def __init__(
        self,
        sample_rate: int = 16000,
        model_path: Path = DEFAULT_VOSK_MODEL,
        wake_words: list[str] | None = None,
    ) -> None:
        self.enabled = False
        self._rec = None
        self._last_partial = ""
        self._tokens: set[str] = set(DEFAULT_WAKE_TOKENS)
        self.set_wake_words(wake_words)
        resolved_model = _resolve_vosk_model(model_path)
        if not resolved_model.exists():
            logger.warning("Vosk modeli bulunamadı: %s", resolved_model)
            return
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError:
            logger.warning("'vosk' kurulu değil (python3 -m pip install --user vosk); sesle uyandırma kapalı.")
            return
        try:
            SetLogLevel(-1)
            self._rec = KaldiRecognizer(Model(str(resolved_model)), sample_rate)
            self.enabled = True
            logger.info("Sesle uyandırma aktif: %s (Vosk).", ", ".join(sorted(self._tokens)[:3]))
        except Exception as exc:
            logger.warning("Vosk başlatılamadı: %s", exc)

    def set_wake_words(self, words: list[str] | None) -> None:
        cleaned = {w.strip().lower() for w in (words or []) if w and w.strip()}
        if not cleaned or cleaned == {"zilli"}:
            self._tokens = set(DEFAULT_WAKE_TOKENS)
        else:
            self._tokens = cleaned

    def reset(self) -> None:
        if self._rec is not None:
            self._rec.Reset()
            self._last_partial = ""

    def _matches(self, text: str) -> bool:
        return any(tok in self._tokens for tok in re.findall(r"\w+", text.lower()))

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
