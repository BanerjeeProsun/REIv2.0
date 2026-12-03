"""Qwen3-TTS sidecar server running inside an isolated process."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Iterator, Protocol, Sequence

import numpy as np

from rei.egress.socket_guard import install_socket_guard
from rei.models.loader import ModelLoader
from rei.tts_sidecar.protocol import (
    DEFAULT_LANGUAGE,
    DEFAULT_SAMPLE_RATE,
    FRAME_JSON,
    RECOMMENDED_SPEAKER,
    decode_json_frame,
    read_frame,
    write_json,
    write_pcm,
)


class TtsBackend(Protocol):
    """Minimal synchronous synthesis interface implemented by Qwen and test backends."""

    def warmup(self) -> None: ...

    def vram_used_mb(self) -> float: ...

    def stream(
        self,
        text: str,
        *,
        speaker: str,
        language: str,
        chunk_size: int,
    ) -> Iterator[tuple[np.ndarray, int]]: ...


class FasterQwen3Backend:
    """Native Windows CUDA-graph Qwen3-TTS backend via faster-qwen3-tts."""

    def __init__(
        self,
        model_dir: Path,
        tokenizer_dir: Path | None = None,
        *,
        speaker: str = RECOMMENDED_SPEAKER,
        language: str = DEFAULT_LANGUAGE,
    ) -> None:
        # Enforce offline local loading before importing transformers/hf_hub
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        from faster_qwen3_tts import FasterQwen3TTS  # type: ignore[import-not-found]

        self.speaker = speaker
        self.language = language
        self._tokenizer_dir = tokenizer_dir
        self._model = FasterQwen3TTS.from_pretrained(str(model_dir), local_files_only=True)
        self._warmed = False

    def warmup(self) -> None:
        if self._warmed:
            return
        if hasattr(self._model, "warmup"):
            self._model.warmup(prefill_len=64)
        # Run one short dummy synthesis so CUDA graphs and allocator pools settle
        for _ in self.stream("Ready.", speaker=self.speaker, language=self.language, chunk_size=8):
            pass
        self._warmed = True

    def vram_used_mb(self) -> float:
        with contextlib.suppress(Exception):
            import torch  # type: ignore[import-not-found]

            if torch.cuda.is_available():
                return round(float(torch.cuda.max_memory_allocated()) / (1024 * 1024), 2)
        return 0.0

    def stream(
        self,
        text: str,
        *,
        speaker: str,
        language: str,
        chunk_size: int,
    ) -> Iterator[tuple[np.ndarray, int]]:
        stream_fn = getattr(self._model, "generate_custom_voice_streaming", None)
        if callable(stream_fn):
            for chunk, sr, _timing in stream_fn(
                text=text,
                language=language,
                speaker=speaker,
                chunk_size=chunk_size,
            ):
                arr = np.asarray(chunk, dtype=np.float32).reshape(-1)
                if arr.size:
                    yield arr, int(sr)
            return

        wavs, sr = self._model.generate_custom_voice(
            text=text,
            language=language,
            speaker=speaker,
            non_streaming_mode=True,
        )
        arr = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
        if arr.size:
            yield arr, int(sr)


class MockSidecarBackend:
    """Deterministic sine-wave backend for protocol/supervision tests without GPU weights."""

    def __init__(self, sample_rate: int = DEFAULT_SAMPLE_RATE, chunk_samples: int = 1200) -> None:
        self.sample_rate = sample_rate
        self.chunk_samples = chunk_samples

    def warmup(self) -> None:
        return None

    def vram_used_mb(self) -> float:
        return 0.0

    def stream(
        self,
        text: str,
        *,
        speaker: str,
        language: str,
        chunk_size: int,
    ) -> Iterator[tuple[np.ndarray, int]]:
        _ = (speaker, language, chunk_size)
        total = max(self.chunk_samples, min(self.sample_rate * 2, len(text) * 600))
        t = np.arange(total, dtype=np.float32) / float(self.sample_rate)
        wave = (0.25 * np.sin(2.0 * math.pi * 440.0 * t)).astype(np.float32)
        for start in range(0, total, self.chunk_samples):
            yield wave[start : start + self.chunk_samples], self.sample_rate


def verify_qwen_weights(models_dir: Path, lockfile_path: Path) -> tuple[Path, Path]:
    """Verify Qwen3-TTS model and tokenizer directories via models.lock before load."""
    loader = ModelLoader(lockfile_path)
    model_dir = loader.verify_directory(models_dir, "Qwen3-TTS-12Hz-0.6B-CustomVoice")
    tokenizer_dir = loader.verify_directory(models_dir, "Qwen3-TTS-Tokenizer-12Hz")
    return model_dir, tokenizer_dir


class SidecarServer:
    """Connects back to parent loopback socket, authenticates, and streams TTS PCM chunks."""

    def __init__(
        self,
        *,
        connect_host: str,
        connect_port: int,
        auth_token: str,
        backend: TtsBackend,
        speaker: str = RECOMMENDED_SPEAKER,
        load_ms: float = 0.0,
    ) -> None:
        self.connect_host = connect_host
        self.connect_port = connect_port
        self.auth_token = auth_token
        self.backend = backend
        self.speaker = speaker
        self.load_ms = load_ms
        self._cancelled: set[str] = set()
        self._cancel_lock = threading.Lock()
        self._synth_lock = asyncio.Lock()

    def _is_cancelled(self, req_id: str) -> bool:
        with self._cancel_lock:
            return req_id in self._cancelled

    def _mark_cancelled(self, req_id: str) -> None:
        with self._cancel_lock:
            self._cancelled.add(req_id)

    def _clear_cancelled(self, req_id: str) -> None:
        with self._cancel_lock:
            self._cancelled.discard(req_id)

    async def run(self) -> int:
        reader, writer = await asyncio.open_connection(self.connect_host, self.connect_port)
        try:
            await write_json(writer, {"type": "auth", "token": self.auth_token})
            await write_json(
                writer,
                {
                    "type": "ready",
                    "speaker": self.speaker,
                    "sample_rate": DEFAULT_SAMPLE_RATE,
                    "vram_mb": self.backend.vram_used_mb(),
                    "load_ms": round(self.load_ms, 2),
                },
            )

            synth_task: asyncio.Task[None] | None = None
            while True:
                try:
                    kind, payload = await read_frame(reader)
                except asyncio.IncompleteReadError:
                    break
                if kind != FRAME_JSON:
                    continue
                msg = decode_json_frame(payload)
                msg_type = msg.get("type")

                if msg_type == "shutdown":
                    break
                elif msg_type == "ping":
                    await write_json(writer, {"type": "pong", "vram_mb": self.backend.vram_used_mb()})
                elif msg_type == "warmup":
                    await asyncio.to_thread(self.backend.warmup)
                    await write_json(writer, {"type": "warmed", "vram_mb": self.backend.vram_used_mb()})
                elif msg_type == "cancel":
                    req_id = str(msg.get("req_id", ""))
                    if req_id:
                        self._mark_cancelled(req_id)
                elif msg_type == "synthesize":
                    req_id = str(msg.get("req_id", ""))
                    if synth_task is not None and not synth_task.done():
                        # Preempt active synthesis on new request
                        prev_id = getattr(synth_task, "_rei_req_id", "")
                        if prev_id:
                            self._mark_cancelled(prev_id)
                    synth_task = asyncio.create_task(self._handle_synthesize(writer, msg))
                    setattr(synth_task, "_rei_req_id", req_id)
            if synth_task is not None and not synth_task.done():
                synth_task.cancel()
                await asyncio.gather(synth_task, return_exceptions=True)
            return 0
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _handle_synthesize(self, writer: asyncio.StreamWriter, msg: dict[str, Any]) -> None:
        req_id = str(msg.get("req_id", ""))
        text = str(msg.get("text", "")).strip()
        speaker = str(msg.get("speaker") or self.speaker)
        language = str(msg.get("language") or DEFAULT_LANGUAGE)
        chunk_size = max(1, int(msg.get("chunk_size", 8)))

        async with self._synth_lock:
            if not text or self._is_cancelled(req_id):
                self._clear_cancelled(req_id)
                await write_json(writer, {"type": "chunk_done", "req_id": req_id, "chunks": 0, "total_samples": 0})
                return

            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[tuple[np.ndarray, int] | Exception | None] = asyncio.Queue()
            start_ns = time.perf_counter_ns()

            def _produce() -> None:
                try:
                    for chunk, sr in self.backend.stream(
                        text, speaker=speaker, language=language, chunk_size=chunk_size
                    ):
                        if self._is_cancelled(req_id):
                            break
                        loop.call_soon_threadsafe(queue.put_nowait, (chunk, sr))
                except Exception as exc:
                    loop.call_soon_threadsafe(queue.put_nowait, exc)
                finally:
                    loop.call_soon_threadsafe(queue.put_nowait, None)

            worker = asyncio.create_task(asyncio.to_thread(_produce))
            chunks = 0
            total_samples = 0
            ttfa_ms: float | None = None
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    if isinstance(item, Exception):
                        await write_json(writer, {"type": "error", "req_id": req_id, "message": str(item)})
                        return
                    chunk, sr = item
                    if self._is_cancelled(req_id):
                        continue
                    if ttfa_ms is None:
                        ttfa_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                    chunks += 1
                    total_samples += int(chunk.size)
                    await write_pcm(writer, req_id, sr, chunk)
            finally:
                await worker
                self._clear_cancelled(req_id)

            total_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
            await write_json(
                writer,
                {
                    "type": "chunk_done",
                    "req_id": req_id,
                    "chunks": chunks,
                    "total_samples": total_samples,
                    "ttfa_ms": round(ttfa_ms or 0.0, 2),
                    "total_ms": round(total_ms, 2),
                },
            )


def _read_token_file(token_file: Path) -> str:
    return token_file.read_text(encoding="utf-8").strip()


def main(argv: Sequence[str] | None = None) -> int:
    install_socket_guard()

    parser = argparse.ArgumentParser(description="Rei isolated Qwen3-TTS sidecar server")
    parser.add_argument("--connect-host", default="127.0.0.1", help="Loopback host to connect to")
    parser.add_argument("--connect-port", type=int, required=True, help="Loopback port of Rei core")
    parser.add_argument("--token-file", type=Path, required=True, help="Path containing per-launch auth token")
    parser.add_argument("--models-dir", type=Path, default=Path("models"), help="Models root directory")
    parser.add_argument("--lockfile", type=Path, default=Path("models.lock"), help="Path to models.lock")
    parser.add_argument("--speaker", default=RECOMMENDED_SPEAKER, help="CustomVoice speaker name")
    parser.add_argument("--language", default=DEFAULT_LANGUAGE, help="Synthesis language")
    parser.add_argument("--no-warmup", action="store_true", help="Skip initial CUDA graph warmup")
    parser.add_argument("--mock", action="store_true", help="Run deterministic mock backend (tests only)")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.connect_host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Sidecar only permits loopback connections")

    token = _read_token_file(args.token_file)
    t0 = time.perf_counter()
    if args.mock:
        backend: TtsBackend = MockSidecarBackend()
    else:
        model_dir, tokenizer_dir = verify_qwen_weights(args.models_dir, args.lockfile)
        backend = FasterQwen3Backend(
            model_dir,
            tokenizer_dir,
            speaker=args.speaker,
            language=args.language,
        )
        if not args.no_warmup:
            backend.warmup()
    load_ms = (time.perf_counter() - t0) * 1000.0

    server = SidecarServer(
        connect_host=args.connect_host,
        connect_port=args.connect_port,
        auth_token=token,
        backend=backend,
        speaker=args.speaker,
        load_ms=load_ms,
    )
    return asyncio.run(server.run())
