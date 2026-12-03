from pathlib import Path

import numpy as np
import pytest

from rei.voice.ack_cache import AckCache


@pytest.mark.asyncio
async def test_ack_cache_roundtrip_and_hash_invalidation(tmp_path: Path) -> None:
    cache = AckCache(cache_dir=tmp_path, model_id="qwen3-tts-0.6b", speaker="Serena", language="English")
    assert cache.lookup("Done.") is None

    calls: list[str] = []

    async def fake_synth(text: str) -> tuple[np.ndarray, int]:
        calls.append(text)
        t = np.linspace(0, 0.1, 2400, dtype=np.float32)
        return np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32) * 0.4, 24000

    newly_cached = await cache.warm(fake_synth, ["Done.", "Paused."])
    assert newly_cached == 2
    assert calls == ["Done.", "Paused."]

    # Second warm is a cache hit (0 synthesis calls)
    assert await cache.warm(fake_synth, ["Done.", "Paused."]) == 0
    assert len(calls) == 2

    # Fresh AckCache reads hash-tagged WAV from disk
    disk_cache = AckCache(cache_dir=tmp_path, model_id="qwen3-tts-0.6b", speaker="Serena", language="English")
    hit = disk_cache.lookup("Done.")
    assert hit is not None
    audio, sr = hit
    assert sr == 24000
    assert len(audio) == 2400
    assert float(np.max(np.abs(audio))) == pytest.approx(0.4, abs=1e-3)

    # Changing speaker changes hash tag -> cache miss (prevents stale voice playback)
    other_speaker = AckCache(cache_dir=tmp_path, model_id="qwen3-tts-0.6b", speaker="Aiden", language="English")
    assert other_speaker.lookup("Done.") is None
