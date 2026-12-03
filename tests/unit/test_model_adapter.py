import asyncio
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from rei.core.cancellation import CancelToken
from rei.models.fake import FakeModel
from rei.models.local_planner import LocalPlanner
from rei.models.manager import ModelManager


@pytest.mark.asyncio
async def test_fake_model_known_command() -> None:
    model = FakeModel()
    token = CancelToken()
    result = await model.generate("open notepad", token)
    assert "apps.open" in result
    assert "notepad" in result


@pytest.mark.asyncio
async def test_fake_model_unknown_command() -> None:
    model = FakeModel()
    token = CancelToken()
    result = await model.generate("fly me to the moon", token)
    assert "intents" in result
    assert '"intents": []' in result


@pytest.mark.asyncio
async def test_fake_model_cancelled() -> None:
    model = FakeModel()
    token = CancelToken()
    token.cancel()
    with pytest.raises(asyncio.CancelledError):
        await model.generate("open notepad", token)


@pytest.mark.asyncio
async def test_model_manager_acquire_release() -> None:
    mgr = ModelManager(vram_budget_mb=1000)
    await mgr.acquire("whisper", 300)
    assert mgr.available_mb == 700
    await mgr.acquire("kokoro", 200)
    assert mgr.available_mb == 500
    mgr.release("whisper")
    assert mgr.available_mb == 800


@pytest.mark.asyncio
async def test_model_manager_over_budget() -> None:
    mgr = ModelManager(vram_budget_mb=500)
    await mgr.acquire("whisper", 300)
    with pytest.raises(MemoryError):
        await mgr.acquire("llm", 400)


def test_local_planner_defaults_gpu_layers_prefix_cache_and_warmup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_file = tmp_path / "model.gguf"
    model_file.write_bytes(b"gguf")

    init_kwargs: dict[str, Any] = {}
    calls: list[dict[str, Any]] = []
    cached: list[Any] = []

    class _FakeCache:
        def __init__(self, capacity_bytes: int) -> None:
            self.capacity_bytes = capacity_bytes

    class _FakeLlama:
        def __init__(self, **kwargs: Any) -> None:
            init_kwargs.update(kwargs)

        def set_cache(self, cache: Any) -> None:
            cached.append(cache)

        def create_chat_completion(self, **kwargs: Any) -> dict[str, Any]:
            calls.append(kwargs)
            return {"choices": [{"message": {"content": '{"reply": "hi", "intents": []}'}}]}

    fake_mod = ModuleType("llama_cpp")
    fake_mod.Llama = _FakeLlama  # type: ignore[attr-defined]
    fake_mod.LlamaRAMCache = _FakeCache  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "llama_cpp", fake_mod)

    planner = LocalPlanner(model_file, n_ctx=4096)
    assert init_kwargs["n_gpu_layers"] == -1
    assert len(cached) == 1 and cached[0].capacity_bytes == 256 * 1024 * 1024

    elapsed = planner.warmup(system="STATIC_SYSTEM_PROMPT")
    assert elapsed >= 0.0
    assert calls[0]["messages"][0] == {"role": "system", "content": "STATIC_SYSTEM_PROMPT"}
    assert calls[0]["max_tokens"] == 16
