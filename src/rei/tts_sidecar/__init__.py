"""Qwen3-TTS isolated sidecar process package.

Runs faster-qwen3-tts (PyTorch + CUDA graphs) in a separate child process
managed by rei.app.supervisor.Supervisor so its CUDA/cuBLAS/cuDNN DLLs never
collide with faster-whisper's CTranslate2 wheels in the main process.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from rei.tts_sidecar.protocol import (
    CUSTOM_VOICE_SPEAKERS,
    DEFAULT_LANGUAGE,
    DEFAULT_SAMPLE_RATE,
    RECOMMENDED_SPEAKER,
)

if TYPE_CHECKING:
    from rei.tts_sidecar.client import TtsSidecarClient, TtsSidecarError

__all__ = [
    "CUSTOM_VOICE_SPEAKERS",
    "DEFAULT_LANGUAGE",
    "DEFAULT_SAMPLE_RATE",
    "RECOMMENDED_SPEAKER",
    "TtsSidecarClient",
    "TtsSidecarError",
]


def __getattr__(name: str) -> Any:
    # Lazy-load client so the sidecar worker venv does not require pywin32 at import time.
    if name in ("TtsSidecarClient", "TtsSidecarError"):
        from rei.tts_sidecar.client import TtsSidecarClient, TtsSidecarError

        return TtsSidecarClient if name == "TtsSidecarClient" else TtsSidecarError
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
