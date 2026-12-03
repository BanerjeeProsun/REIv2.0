import asyncio
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import rei.voice.tts as tts_module
from rei.core.cancellation import CancelToken
from rei.tts_sidecar.client import TtsSidecarClient, TtsSidecarError
from rei.tts_sidecar.protocol import PcmChunk, decode_pcm_frame, write_pcm
from rei.voice.ack_cache import AckCache
from rei.voice.tts import TextToSpeech, split_sentences


class _FakeSD:
    def __init__(self) -> None:
        self.played: list[np.ndarray] = []
        self.stops = 0

    def play(self, audio: Any, sample_rate: int) -> None:
        _ = sample_rate
        self.played.append(np.asarray(audio, dtype=np.float32))

    def stop(self) -> None:
        self.stops += 1


def test_split_sentences() -> None:
    assert split_sentences("Hello world. How are you? Great!") == [
        "Hello world.",
        "How are you?",
        "Great!",
    ]
    assert split_sentences("   ") == []


@pytest.mark.asyncio
async def test_pcm_frame_roundtrip() -> None:
    sample = np.array([0.0, 0.25, -0.5, 0.75], dtype=np.float32)

    class _BufWriter:
        def __init__(self) -> None:
            self.data = bytearray()

        def write(self, b: bytes) -> None:
            self.data.extend(b)

        async def drain(self) -> None:
            return None

    w = _BufWriter()
    await write_pcm(w, "req-1", 24000, sample)  # type: ignore[arg-type]
    # Strip 5-byte frame header (>IB) to test payload decoder
    chunk: PcmChunk = decode_pcm_frame(bytes(w.data[5:]))
    assert chunk.req_id == "req-1"
    assert chunk.sample_rate == 24000
    assert np.allclose(chunk.samples, sample)


@pytest.mark.asyncio
async def test_supervisor_mock_sidecar_streams_and_cancels() -> None:
    client = TtsSidecarClient(
        mock=True,
        python_executable=Path(sys.executable),
        startup_timeout_s=15.0,
    )
    try:
        info = await client.start()
        assert client.is_ready
        assert info["speaker"] == "Serena"
        assert info["sample_rate"] == 24000

        chunks: list[np.ndarray] = []
        async for chunk, sr in client.stream_synthesize(
            "Hello from the isolated sidecar.", CancelToken()
        ):
            assert sr == 24000
            chunks.append(chunk)
        assert len(chunks) >= 2
        assert sum(c.size for c in chunks) > 0

        pong = await client.ping()
        assert "vram_mb" in pong

        # Cancellation via CancelToken aborts synthesis cleanly
        tok = CancelToken()
        tok.cancel()
        with pytest.raises(asyncio.CancelledError):
            async for _ in client.stream_synthesize("Should not run", tok):
                pass
    finally:
        await client.shutdown()


@pytest.mark.asyncio
async def test_tts_falls_back_to_kokoro_when_sidecar_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_sd = _FakeSD()
    monkeypatch.setattr(tts_module, "sd", fake_sd)

    class _BrokenSidecar:
        is_ready = False

        async def start(self) -> dict[str, Any]:
            raise TtsSidecarError("GPU unavailable")

        async def stream_synthesize(self, *a: Any, **k: Any) -> Any:
            raise TtsSidecarError("sidecar crashed")
            yield  # pragma: no cover

        async def synthesize(self, *a: Any, **k: Any) -> tuple[np.ndarray, int]:
            raise TtsSidecarError("sidecar crashed")

        async def shutdown(self) -> None:
            return None

    class _FakeKokoro:
        def create(self, text: str, voice: str, speed: float, lang: str) -> tuple[np.ndarray, int]:
            _ = (text, voice, speed, lang)
            return np.ones(2400, dtype=np.float32) * 0.3, 24000

    tts = TextToSpeech(None, sidecar=_BrokenSidecar())  # type: ignore[arg-type]
    tts.kokoro = _FakeKokoro()
    info = await tts.warmup(warm_ack_cache=False)
    assert info["backend"] == "kokoro-onnx"
    assert tts.active_backend == "kokoro-onnx"

    levels: list[float] = []
    await tts.speak("Hello fallback.", CancelToken(), on_level=levels.append)
    assert len(fake_sd.played) == 1
    assert max(levels) > 0.5 and levels[-1] == 0.0


@pytest.mark.asyncio
async def test_tts_ack_cache_plays_without_calling_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sd = _FakeSD()
    monkeypatch.setattr(tts_module, "sd", fake_sd)

    cache = AckCache(cache_dir=tmp_path)
    cache.put("Done.", np.ones(2400, dtype=np.float32) * 0.25, 24000)

    class _NoCallSidecar:
        is_ready = True

        async def stream_synthesize(self, *a: Any, **k: Any) -> Any:
            raise AssertionError("AckCache hit must bypass sidecar synthesis")
            yield  # pragma: no cover

    tts = TextToSpeech(None, sidecar=_NoCallSidecar(), ack_cache=cache)  # type: ignore[arg-type]
    levels: list[float] = []
    await tts.speak("Done.", CancelToken(), on_level=levels.append)
    assert len(fake_sd.played) == 1
    assert levels[-1] == 0.0


@pytest.mark.asyncio
async def test_tts_sidecar_concurrent_start_is_serialized(tmp_path: Path) -> None:
    client = TtsSidecarClient(
        models_dir=tmp_path,
        lockfile_path=tmp_path / "models.lock",
        mock=True,
        startup_timeout_s=15.0,
    )
    start_calls = 0

    async def _fake_start_locked() -> dict[str, Any]:
        nonlocal start_calls
        start_calls += 1
        await asyncio.sleep(0.05)
        client._started = True
        client._auth_ok = True

        class _DummyWriter:
            def is_closing(self) -> bool:
                return False

        client._writer = _DummyWriter()  # type: ignore[assignment]
        client._ready_info = {"speaker": "Serena"}
        return client._ready_info

    client._start_locked = _fake_start_locked  # type: ignore[method-assign]
    r1, r2 = await asyncio.gather(client.start(), client.start())
    assert start_calls == 1
    assert r1 == {"speaker": "Serena"}
    assert r2 == {"speaker": "Serena"}
