"""Hash-tagged disk + memory cache for instant acknowledgement phrase playback."""

from __future__ import annotations

import hashlib
import os
import re
import wave
from pathlib import Path
from typing import Awaitable, Callable, Sequence

import numpy as np

DEFAULT_ACK_PHRASES: tuple[str, ...] = (
    "Done.",
    "Okay.",
    "Got it.",
    "Paused.",
    "Resuming.",
    "Stopped.",
    "Skipping ahead.",
    "Going back.",
    "Done: Open app: notepad.",
    "Done: Open app: calculator.",
    "Done: Open app: browser.",
    "Done: Lock system.",
)


def default_ack_cache_dir() -> Path:
    base = Path(os.getenv("APPDATA", ".")) / "Rei" / "ack_cache"
    return base


def _phrase_tag(text: str, *, model_id: str, speaker: str, language: str) -> str:
    norm = " ".join(text.strip().split())
    payload = f"{model_id}|{speaker}|{language}|{norm}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return cleaned[:24] or "ack"


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    samples = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm16 = (samples * 32767.0).astype("<i2")
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    tmp.replace(path)


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32767.0
    return audio, int(sr)


class AckCache:
    """Pre-synthesised, hash-tagged acknowledgement audio cache.

    Files are named `<slug>_<sha256[:16]>.wav` under `cache_dir` so changing
    the TTS model, speaker, or language automatically invalidates old clips.
    """

    def __init__(
        self,
        cache_dir: Path | None = None,
        *,
        model_id: str = "qwen3-tts-0.6b",
        speaker: str = "Serena",
        language: str = "English",
    ) -> None:
        self.cache_dir = cache_dir if cache_dir is not None else default_ack_cache_dir()
        self.model_id = model_id
        self.speaker = speaker
        self.language = language
        self._memory: dict[str, tuple[np.ndarray, int]] = {}

    def _path_for(self, text: str) -> tuple[str, Path]:
        tag = _phrase_tag(text, model_id=self.model_id, speaker=self.speaker, language=self.language)
        return tag, self.cache_dir / f"{_slug(text)}_{tag}.wav"

    def lookup(self, text: str) -> tuple[np.ndarray, int] | None:
        norm = " ".join(text.strip().split())
        if not norm:
            return None
        tag, path = self._path_for(norm)
        if tag in self._memory:
            return self._memory[tag]
        if path.is_file():
            try:
                clip = _read_wav(path)
                self._memory[tag] = clip
                return clip
            except Exception:
                return None
        return None

    def put(self, text: str, audio: np.ndarray, sample_rate: int) -> Path:
        norm = " ".join(text.strip().split())
        tag, path = self._path_for(norm)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        _write_wav(path, audio, sample_rate)
        self._memory[tag] = (np.asarray(audio, dtype=np.float32).reshape(-1), int(sample_rate))
        return path

    async def warm(
        self,
        synthesize_fn: Callable[[str], Awaitable[tuple[np.ndarray, int]]],
        phrases: Sequence[str] = DEFAULT_ACK_PHRASES,
    ) -> int:
        """Pre-synthesise any missing phrases into cache_dir; returns number newly generated."""
        generated = 0
        for phrase in phrases:
            if self.lookup(phrase) is not None:
                continue
            audio, sr = await synthesize_fn(phrase)
            if len(audio) > 0:
                self.put(phrase, audio, sr)
                generated += 1
        return generated
