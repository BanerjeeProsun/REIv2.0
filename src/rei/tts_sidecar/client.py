"""Supervisor-managed loopback client for the isolated Qwen3-TTS sidecar."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import os
import secrets
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, AsyncIterator

import numpy as np

from rei.app.supervisor import Supervisor
from rei.core.cancellation import CancelToken
from rei.tts_sidecar.protocol import (
    DEFAULT_LANGUAGE,
    DEFAULT_SAMPLE_RATE,
    FRAME_JSON,
    FRAME_PCM,
    RECOMMENDED_SPEAKER,
    decode_json_frame,
    decode_pcm_frame,
    read_frame,
    write_json,
)


class TtsSidecarError(Exception):
    pass


def resolve_sidecar_python(base_dir: Path | None = None) -> Path:
    """Locate the Python interpreter for the isolated TTS sidecar process."""
    override = os.getenv("REI_TTS_SIDECAR_PYTHON")
    if override:
        p = Path(override)
        if p.is_file():
            return p

    root = base_dir if base_dir is not None else Path.cwd()
    candidates = [
        root / ".venv" / "tts" / "Scripts" / "python.exe",
        root / ".venv" / "tts" / "bin" / "python",
        Path(sys.executable).resolve().parent.parent / "tts" / "Scripts" / "python.exe",
        Path(sys.executable).resolve().parent.parent / "tts" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return Path(sys.executable)


class TtsSidecarClient:
    """Starts the Qwen3-TTS sidecar via Supervisor and streams PCM chunks over 127.0.0.1."""

    def __init__(
        self,
        *,
        models_dir: Path = Path("models"),
        lockfile_path: Path = Path("models.lock"),
        speaker: str = RECOMMENDED_SPEAKER,
        language: str = DEFAULT_LANGUAGE,
        startup_timeout_s: float = 90.0,
        mock: bool = False,
        python_executable: Path | None = None,
        supervisor: Supervisor | None = None,
    ) -> None:
        self.models_dir = models_dir
        self.lockfile_path = lockfile_path
        self.speaker = speaker
        self.language = language
        self.startup_timeout_s = startup_timeout_s
        self.mock = mock
        self.python_executable = python_executable
        self._supervisor = supervisor or Supervisor()

        self._token = secrets.token_hex(32)
        self._token_file: Path | None = None
        self._server: asyncio.AbstractServer | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._ready_event = asyncio.Event()
        self._ready_info: dict[str, Any] = {}
        self._auth_ok = False
        self._pending: dict[str, asyncio.Queue[tuple[np.ndarray, int] | Exception | None]] = {}
        self._control_waiters: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._write_lock = asyncio.Lock()
        self._start_lock = asyncio.Lock()
        self._started = False

    @property
    def is_ready(self) -> bool:
        return self._started and self._auth_ok and self._writer is not None and not self._writer.is_closing()

    @property
    def ready_info(self) -> dict[str, Any]:
        return dict(self._ready_info)

    async def start(self) -> dict[str, Any]:
        if self.is_ready:
            return self.ready_info
        async with self._start_lock:
            if self.is_ready:
                return self.ready_info
            if self._server is not None:
                await self.shutdown()
            return await self._start_locked()

    async def _start_locked(self) -> dict[str, Any]:

        # The worker verifies both signed-off model directories immediately before loading.
        self._ready_event.clear()
        self._auth_ok = False
        self._ready_info = {}

        fd, raw_path = tempfile.mkstemp(prefix="rei_tts_", suffix=".tok")
        os.close(fd)
        self._token_file = Path(raw_path)
        self._token_file.write_text(self._token, encoding="utf-8")

        self._server = await asyncio.start_server(self._on_connection, host="127.0.0.1", port=0)
        sock = self._server.sockets[0]
        port = int(sock.getsockname()[1])

        py = self.python_executable or resolve_sidecar_python()
        cmd = [
            str(py),
            "-m",
            "rei.tts_sidecar",
            "--connect-host",
            "127.0.0.1",
            "--connect-port",
            str(port),
            "--token-file",
            str(self._token_file),
            "--models-dir",
            str(self.models_dir),
            "--lockfile",
            str(self.lockfile_path),
            "--speaker",
            self.speaker,
            "--language",
            self.language,
        ]
        if self.mock:
            cmd.append("--mock")

        self._supervisor.add_child("tts-sidecar", cmd)
        self._supervisor.children["tts-sidecar"].start()

        try:
            async with asyncio.timeout(self.startup_timeout_s):
                child = self._supervisor.children["tts-sidecar"].process
                while not self._ready_event.is_set():
                    if child is None or child.poll() is not None:
                        code = child.returncode if child else None
                        raise TtsSidecarError(f"Qwen worker exited before it was ready ({code})")
                    try:
                        await asyncio.wait_for(self._ready_event.wait(), .25)
                    except TimeoutError:
                        continue
        except Exception as exc:
            await self.shutdown()
            raise TtsSidecarError(f"Qwen3-TTS sidecar failed to start: {exc}") from exc

        if not self._auth_ok or not self._ready_info:
            await self.shutdown()
            raise TtsSidecarError("Qwen3-TTS sidecar failed authentication")

        self._started = True
        return self.ready_info

    async def _on_connection(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._writer is not None:
            writer.close()
            return
        self._reader = reader
        self._writer = writer
        self._read_task = asyncio.create_task(self._read_loop(reader))

    async def _read_loop(self, reader: asyncio.StreamReader) -> None:
        try:
            while True:
                kind, payload = await read_frame(reader)
                if kind == FRAME_JSON:
                    msg = decode_json_frame(payload)
                    msg_type = msg.get("type")
                    if msg_type == "auth":
                        token = str(msg.get("token", ""))
                        self._auth_ok = hmac.compare_digest(token, self._token)
                        if not self._auth_ok:
                            self._ready_event.set()
                            break
                    elif msg_type == "ready":
                        self._ready_info = dict(msg)
                        self._ready_event.set()
                    elif msg_type == "chunk_done":
                        req_id = str(msg.get("req_id", ""))
                        q = self._pending.get(req_id)
                        if q is not None:
                            q.put_nowait(None)
                    elif msg_type == "error":
                        req_id = str(msg.get("req_id", ""))
                        q = self._pending.get(req_id)
                        if q is not None:
                            q.put_nowait(TtsSidecarError(str(msg.get("message", "sidecar error"))))
                    elif msg_type in ("pong", "warmed"):
                        fut = self._control_waiters.pop(str(msg_type), None)
                        if fut is not None and not fut.done():
                            fut.set_result(msg)
                elif kind == FRAME_PCM:
                    if not self._auth_ok:
                        continue
                    pcm = decode_pcm_frame(payload)
                    q = self._pending.get(pcm.req_id)
                    if q is not None:
                        q.put_nowait((pcm.samples, pcm.sample_rate))
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError):
            pass
        except Exception as exc:
            for q in list(self._pending.values()):
                q.put_nowait(TtsSidecarError(f"Sidecar stream error: {exc}"))
        finally:
            self._started = False
            self._ready_event.set()
            for q in list(self._pending.values()):
                q.put_nowait(TtsSidecarError("Qwen voice worker disconnected"))

    async def _send(self, message: dict[str, Any]) -> None:
        if self._writer is None or self._writer.is_closing():
            raise TtsSidecarError("Sidecar is not connected")
        async with self._write_lock:
            await write_json(self._writer, message)

    async def ping(self, timeout_s: float = 5.0) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._control_waiters["pong"] = fut
        await self._send({"type": "ping"})
        return await asyncio.wait_for(fut, timeout=timeout_s)

    async def stream_synthesize(
        self,
        text: str,
        cancel_token: CancelToken,
        *,
        speaker: str | None = None,
        language: str | None = None,
        chunk_size: int = 8,
    ) -> AsyncIterator[tuple[np.ndarray, int]]:
        cancel_token.raise_if_cancelled()
        if not self.is_ready:
            await self.start()
        cancel_token.raise_if_cancelled()

        req_id = uuid.uuid4().hex
        queue: asyncio.Queue[tuple[np.ndarray, int] | Exception | None] = asyncio.Queue()
        self._pending[req_id] = queue

        try:
            await self._send(
                {
                    "type": "synthesize",
                    "req_id": req_id,
                    "text": text,
                    "speaker": speaker or self.speaker,
                    "language": language or self.language,
                    "chunk_size": chunk_size,
                    "streaming": True,
                }
            )
            while True:
                cancel_token.raise_if_cancelled()
                get_task = asyncio.create_task(queue.get())
                cancel_task = asyncio.create_task(cancel_token.wait())
                try:
                    await asyncio.wait({get_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in (get_task, cancel_task):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(get_task, cancel_task, return_exceptions=True)

                cancel_token.raise_if_cancelled()

                item = get_task.result()
                if item is None:
                    self._pending.pop(req_id, None)
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            if self._pending.pop(req_id, None) is not None:
                await self._cancel_req(req_id)

    async def _cancel_req(self, req_id: str) -> None:
        with contextlib.suppress(Exception):
            if self._writer is not None and not self._writer.is_closing():
                await self._send({"type": "cancel", "req_id": req_id})

    async def synthesize(
        self,
        text: str,
        cancel_token: CancelToken | None = None,
        *,
        speaker: str | None = None,
    ) -> tuple[np.ndarray, int]:
        token = cancel_token or CancelToken()
        chunks: list[np.ndarray] = []
        sr = DEFAULT_SAMPLE_RATE
        async for chunk, chunk_sr in self.stream_synthesize(text, token, speaker=speaker):
            chunks.append(chunk)
            sr = chunk_sr
        if not chunks:
            return np.zeros(0, dtype=np.float32), sr
        return np.concatenate(chunks), sr

    async def shutdown(self) -> None:
        self._started = False
        with contextlib.suppress(Exception):
            if self._writer is not None and not self._writer.is_closing():
                await self._send({"type": "shutdown"})

        child = self._supervisor.children.get("tts-sidecar")
        if child is not None:
            with contextlib.suppress(Exception):
                await child.stop()

        if self._read_task is not None and not self._read_task.done():
            self._read_task.cancel()
            await asyncio.gather(self._read_task, return_exceptions=True)
        self._read_task = None

        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await self._writer.wait_closed()
            self._writer = None
        self._reader = None

        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
            self._server = None

        if self._token_file is not None:
            with contextlib.suppress(Exception):
                self._token_file.unlink(missing_ok=True)
            self._token_file = None
