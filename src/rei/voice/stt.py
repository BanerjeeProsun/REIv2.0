import asyncio
import os
import re
import site
import time
from pathlib import Path
from typing import Any

import numpy as np

# Add pip-installed NVIDIA DLLs to PATH for CTranslate2 GPU support
try:
    for sp in site.getsitepackages():
        nvidia_base = Path(sp) / "nvidia"
        cublas_path = nvidia_base / "cublas" / "bin"
        cudnn_path = nvidia_base / "cudnn" / "bin"
        if cublas_path.exists() and cudnn_path.exists():
            os.environ["PATH"] = f"{cublas_path};{cudnn_path};{os.environ.get('PATH', '')}"
            break
except (AttributeError, OSError):
    pass

from faster_whisper import WhisperModel  # type: ignore

from rei.core.cancellation import CancelToken


class STTError(Exception):
    pass


# Whisper "hears" these in silence, fans and keyboard noise
_HALLUCINATIONS = {
    "thank you", "thanks", "thank you very much", "thanks for watching",
    "thank you for watching", "please subscribe", "bye", "bye bye", "you",
    "i didn't quite catch that", "amara org", "subtitles by the amara org community",
    "oh", "hmm", "uh", "um",
}
# Segment confidence limits: likely silence, or a guess
NO_SPEECH_MAX = 0.6
AVG_LOGPROB_MIN = -1.0


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split())


def is_hallucination(text: str) -> bool:
    """True for empty/punctuation-only text and Whisper's stock phantom phrases."""
    norm = _normalise(text)
    return not norm or norm in _HALLUCINATIONS or norm.startswith("subtitles by")


def keep_segment(segment: Any) -> bool:
    """Drop segments Whisper itself thinks are silence or a low-confidence guess."""
    no_speech = float(getattr(segment, "no_speech_prob", 0.0) or 0.0)
    logprob = float(getattr(segment, "avg_logprob", 0.0) or 0.0)
    return no_speech <= NO_SPEECH_MAX and logprob >= AVG_LOGPROB_MIN


class SpeechToText:
    """Local Speech-to-Text using faster-whisper (VOI-01)."""

    def __init__(self, model_size: str = "base", language: str | None = "en") -> None:
        # Rei's TTS and planner are English-only. Auto-detection often mistakes
        # accented English for another language and returns non-Latin script.
        self.language = language
        self.device = "cpu"
        self._warmed = False
        # local_files_only: load from the Hugging Face cache without contacting
        # the hub. Rei's socket guard blocks that egress, which made both the
        # GPU and CPU loads fail at startup.
        try:
            print("Loading Whisper on GPU (CUDA)...")
            self.model = WhisperModel(model_size, device="cuda", compute_type="float16", local_files_only=True)
            self.device = "cuda"
            self.warmup()
            print("Whisper GPU Active.")
        except Exception as e:
            print(f"GPU fallback triggered: {e}. Falling back to CPU...")
            try:
                self.model = WhisperModel(model_size, device="cpu", compute_type="int8", local_files_only=True)
                self.device = "cpu"
                self.warmup()
                print("Whisper CPU Active.")
            except Exception as e2:
                raise STTError(f"Failed to load Whisper model: {e2}")

    def warmup(self) -> float:
        """Run a short dummy transcription so CUDA kernels and VAD filters are warm."""
        t0 = time.perf_counter()
        dummy_audio = np.zeros(16000, dtype=np.float32)
        segments, _ = self.model.transcribe(dummy_audio, beam_size=1, language=self.language)
        for _ in segments:
            pass
        self._warmed = True
        return (time.perf_counter() - t0) * 1000.0

    async def transcribe(self, audio: np.ndarray, cancel_token: CancelToken, *, beam_size: int = 5) -> str:
        """Transcribe an audio chunk. Audio must be 16kHz float32."""
        cancel_token.raise_if_cancelled()

        # Run transcription in a thread pool to avoid blocking the event loop
        loop = asyncio.get_running_loop()

        def _transcribe_sync() -> str:
            segments, _ = self.model.transcribe(
                audio,
                beam_size=beam_size,
                language=self.language,
                # Whisper's own VAD trims non-speech, and not conditioning on
                # previous text stops one phantom phrase from seeding the next
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 350, "speech_pad_ms": 200},
                condition_on_previous_text=False,
            )
            text = "".join(segment.text for segment in segments if keep_segment(segment))
            return text.strip()

        try:
            text = await loop.run_in_executor(None, _transcribe_sync)
            cancel_token.raise_if_cancelled()

            clean_text = text.strip()
            if is_hallucination(clean_text):
                return ""

            return clean_text
        except asyncio.CancelledError:
            raise
        except Exception as e:
            raise STTError(f"Transcription failed: {e}")
