import asyncio
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator, cast

from rei.core.cancellation import CancelToken
from rei.models.adapter import ModelAdapter


class LocalPlannerError(Exception):
    pass


# Grammar-constrained output shape for the planner. llama.cpp compiles this
# into a GBNF grammar, so the small model can only emit valid JSON of this form
# (conversational replies go in "reply" instead of breaking the parser).
PLANNER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "intents": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["intent"]},
                    "capability": {"type": "string"},
                    "capability_version": {"type": "integer"},
                    "args": {"type": "object"},
                    "rationale": {"type": "string"},
                },
                "required": ["type", "capability", "capability_version", "args", "rationale"],
            },
        },
    },
    "required": ["reply", "intents"],
}


class LocalPlanner(ModelAdapter):
    """Wraps llama-cpp-python for local GGUF inference with KV prefix caching."""

    def __init__(
        self,
        model_path: Path,
        n_ctx: int = 4096,
        n_threads: int | None = None,
        n_gpu_layers: int = -1,
        cache_capacity_bytes: int = 256 * 1024 * 1024,
    ) -> None:
        try:
            from llama_cpp import Llama
            llama_ram_cache = getattr(__import__("llama_cpp"), "LlamaRAMCache", None)
        except ImportError:
            raise LocalPlannerError(
                "llama-cpp-python is not installed. Please install it to use LocalPlanner."
            )

        if not model_path.exists():
            raise LocalPlannerError(f"Model file not found: {model_path}")

        if n_threads is None:
            # Physical-core friendly default reduces CPU thread contention when GPU offload is unavailable
            n_threads = max(2, min(8, (os.cpu_count() or 4) // 2))

        try:
            self.model = Llama(
                model_path=str(model_path),
                n_ctx=n_ctx,
                n_threads=n_threads,
                n_threads_batch=n_threads,
                n_gpu_layers=n_gpu_layers,
                verbose=False,
            )
            if cache_capacity_bytes > 0 and llama_ram_cache is not None:
                self._cache: Any = llama_ram_cache(capacity_bytes=cache_capacity_bytes)
                self.model.set_cache(self._cache)
            else:
                self._cache = None
        except Exception as e:
            raise LocalPlannerError(f"Failed to load GGUF model: {e}")

        # llama.cpp contexts are not thread-safe; a timed-out call may still be
        # running in its worker thread when the next one starts.
        self._lock = threading.Lock()
        self._warmed = False

    def warmup(self, system: str | None = None, schema: dict[str, Any] | None = None) -> float:
        """Pre-warm model, GBNF grammar, and KV prefix cache at launch. Returns elapsed ms."""
        t0 = time.perf_counter()
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": "User said: hi\n\nRespond with JSON:"})
        active_schema = schema or PLANNER_SCHEMA
        with self._lock:
            self.model.create_chat_completion(
                messages=messages,  # type: ignore[arg-type]
                response_format={"type": "json_object", "schema": active_schema},
                max_tokens=16,
                temperature=0.0,
            )
        self._warmed = True
        return (time.perf_counter() - t0) * 1000.0

    async def converse(
        self, text: str, history: list[dict[str, str]], token: CancelToken,
        on_text: Callable[[str], None],
    ) -> str:
        """Stream a tool-free answer using the same serialized inference context."""
        loop = asyncio.get_running_loop()
        messages = [
            {"role": "system", "content": (
                "You are Rei, a local voice assistant. Answer directly in one or two natural sentences. "
                "You have no tools in this conversation."
            )},
            *history,
            {"role": "user", "content": text},
        ]
        stopped = threading.Event()

        def decode() -> str:
            answer = ""
            last_emit = 0.0
            with self._lock:
                if stopped.is_set() or token.is_cancelled:
                    return ""
                stream = self.model.create_chat_completion(
                    messages=messages, stream=True, max_tokens=128, temperature=0.35,  # type: ignore[arg-type]
                )
                try:
                    for part in cast(Iterator[dict[str, Any]], stream):
                        if stopped.is_set() or token.is_cancelled:
                            break
                        piece = part["choices"][0]["delta"].get("content", "")  # type: ignore[index]
                        if not isinstance(piece, str) or not piece:
                            continue
                        answer += piece
                        now = time.monotonic()
                        if now - last_emit > .045 or piece.rstrip().endswith((".", "!", "?")):
                            loop.call_soon_threadsafe(on_text, answer.lstrip())
                            last_emit = now
                finally:
                    stream.close()  # type: ignore[union-attr]
            return answer.strip()

        try:
            return await asyncio.wait_for(asyncio.to_thread(decode), timeout=60)
        finally:
            stopped.set()

    async def generate(self, prompt: str, cancel_token: CancelToken, deadline_ms: int = 60000) -> str:
        return await self.generate_json(
            system=None,
            user=prompt,
            schema=PLANNER_SCHEMA,
            cancel_token=cancel_token,
            deadline_ms=deadline_ms,
            max_tokens=512,
        )

    async def generate_json(
        self,
        system: str | None,
        user: str,
        schema: dict[str, Any],
        cancel_token: CancelToken,
        deadline_ms: int = 60000,
        max_tokens: int = 512,
    ) -> str:
        """Chat completion constrained to `schema`. Returns a JSON string."""
        cancel_token.raise_if_cancelled()

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})

        def _generate_sync() -> str:
            with self._lock:
                output = self.model.create_chat_completion(
                    messages=messages,  # type: ignore[arg-type]
                    response_format={"type": "json_object", "schema": schema},
                    max_tokens=max_tokens,
                    temperature=0.0,
                )
            return str(output["choices"][0]["message"]["content"] or "").strip()  # type: ignore[index]

        loop = asyncio.get_running_loop()
        try:
            text = await asyncio.wait_for(
                loop.run_in_executor(None, _generate_sync), timeout=deadline_ms / 1000.0
            )
        except asyncio.TimeoutError:
            raise LocalPlannerError(f"Local inference exceeded {deadline_ms} ms")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            raise LocalPlannerError(f"Local inference failed: {e}")

        cancel_token.raise_if_cancelled()
        # Grammar guarantees JSON, but max_tokens can truncate it
        try:
            json.loads(text)
        except json.JSONDecodeError:
            print("[LocalPlanner] Output truncated or malformed; returning raw text.")
        return text
