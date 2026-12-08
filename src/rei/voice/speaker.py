import asyncio
import logging
from typing import Callable

from rei.core.cancellation import CancelToken
from rei.voice.aec import EchoCanceller
from rei.voice.tts import TextToSpeech

logger = logging.getLogger(__name__)


class Speaker:
    """Single owner of speech output for every path (voice, typed, greeting).

    - Serialises playback so two replies never fight over the audio device.
    - Marks the shared EchoCanceller active so the mic ignores Rei's own voice,
      whichever path triggered the speech.
    - A new say() interrupts the current one (barge-in).
    - Optional voice-onset barge-in (`barge_in_enabled`, default False) cancels
      the active CancelToken and stops TTS playback immediately.
    - Never raises TTS errors to the caller: a failed utterance is logged and
      the turn still completes, so the UI can always leave "Speaking...".
    """

    def __init__(
        self,
        tts: TextToSpeech,
        aec: EchoCanceller,
        on_level: Callable[[float], None] = lambda level: None,
        echo_tail_s: float = 0.4,
        barge_in_enabled: bool = False,
    ) -> None:
        self.on_error: Callable[[str], None] = lambda message: None
        self.tts = tts
        self.aec = aec
        self.on_level = on_level
        self.echo_tail_s = echo_tail_s
        self.barge_in_enabled = barge_in_enabled
        self._lock = asyncio.Lock()
        self._current: CancelToken | None = None
        # What Rei is saying right now (and said last), so the mic can tell
        # its own echo apart from the user
        self.current_text = ""
        self.last_text = ""

    @property
    def is_speaking(self) -> bool:
        return self._current is not None

    def set_barge_in_enabled(self, enabled: bool) -> None:
        self.barge_in_enabled = bool(enabled)

    def barge_in(self) -> bool:
        """Interrupt active speech when barge-in setting is enabled."""
        if not self.barge_in_enabled or not self.is_speaking:
            return False
        self.stop()
        return True

    def stop(self) -> None:
        if self._current is not None:
            self._current.cancel()
            self.tts.stop_immediately()

    async def say(
        self,
        text: str,
        cancel_token: CancelToken | None = None,
        on_start: Callable[[], None] | None = None,
    ) -> None:
        if not text.strip():
            return
        self.stop()
        token = cancel_token or CancelToken()
        async with self._lock:
            if token.is_cancelled:
                return
            self._current = token
            self.current_text = text
            self.aec.mark_playback_active(True)
            try:
                started = False

                def level(value: float) -> None:
                    nonlocal started
                    if value > 0 and not started:
                        started = True
                        if on_start:
                            on_start()
                    self.on_level(value)

                await self.tts.speak(text, token, level)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception("TTS output failed: %s", e)
                self.on_error(str(e))
            finally:
                self._current = None
                self.on_level(0.0)
                try:
                    # Give physical speakers time to stop echoing into the mic
                    await asyncio.sleep(self.echo_tail_s)
                finally:
                    self.aec.mark_playback_active(False)
                    self.last_text, self.current_text = text, ""
