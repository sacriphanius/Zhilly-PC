"""XiaoZhi sesli oturum durum makinesi (STANDBY / ACTIVE_LISTEN / ACTIVE_SPEAKING)."""

import enum
import logging
import time

logger = logging.getLogger(__name__)


class BridgeState(enum.Enum):
    STANDBY = "standby"
    ACTIVE_LISTEN = "active_listen"
    ACTIVE_THINKING = "active_thinking"
    ACTIVE_SPEAKING = "active_speaking"


class StateMachine:
    """Uyku, dinleme, düşünme ve konuşma geçişlerini yönetir."""

    def __init__(
        self,
        follow_up_seconds: float = 8.0,
        silence_timeout_seconds: float = 18.0,
    ) -> None:
        self.state = BridgeState.STANDBY
        self.sleep_after_tts = False
        self.follow_up_seconds = follow_up_seconds
        self.silence_timeout_seconds = silence_timeout_seconds
        self._last_activity = time.monotonic()

    def touch(self) -> None:
        self._last_activity = time.monotonic()

    def wake_up(self) -> None:
        logger.info("Durum: %s -> ACTIVE_LISTEN (uyandırıldı)", self.state.value)
        self.state = BridgeState.ACTIVE_LISTEN
        self.sleep_after_tts = False
        self.touch()

    def enter_standby(self, reason: str = "") -> None:
        logger.info("Durum: %s -> STANDBY (%s)", self.state.value, reason)
        self.state = BridgeState.STANDBY
        self.sleep_after_tts = False

    def on_user_speech_end(self) -> None:
        if self.state == BridgeState.ACTIVE_LISTEN:
            logger.info("Durum: ACTIVE_LISTEN -> ACTIVE_THINKING")
            self.state = BridgeState.ACTIVE_THINKING
            self.touch()

    def on_tts_start(self) -> None:
        logger.info("Durum: %s -> ACTIVE_SPEAKING", self.state.value)
        self.state = BridgeState.ACTIVE_SPEAKING
        self.touch()

    def on_tts_stop(self) -> BridgeState:
        self.touch()
        if self.sleep_after_tts:
            self.enter_standby("sleep_after_tts")
            return self.state
        logger.info("Durum: ACTIVE_SPEAKING -> ACTIVE_LISTEN (takip penceresi)")
        self.state = BridgeState.ACTIVE_LISTEN
        return self.state

    def request_sleep_after_tts(self) -> None:
        logger.info("Veda algılandı: TTS bitince STANDBY'a geçilecek.")
        self.sleep_after_tts = True

    def check_silence_timeout(self) -> bool:
        if self.state == BridgeState.ACTIVE_LISTEN:
            if (time.monotonic() - self._last_activity) > self.silence_timeout_seconds:
                self.enter_standby("sessizlik zaman aşımı")
                return True
        return False
