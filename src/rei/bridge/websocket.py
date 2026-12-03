"""Pure stdlib asyncio RFC 6455 WebSocket server for the Rei bridge."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import struct
from collections import deque
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import ValidationError

from rei.bridge.protocol import (
    PROTOCOL_VERSION,
    UI_TO_SERVER_TYPES,
    AuthStatePayload,
    Envelope,
    ErrorPayload,
    HelloPayload,
)

logger = logging.getLogger(__name__)

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_HEADER_BYTES = 16 * 1024
_MAX_PAYLOAD_BYTES = 1024 * 1024  # 1 MiB

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


class BridgeBindError(ValueError):
    """Raised when attempting to bind the bridge to a non-loopback address."""


class WebSocketProtocolError(Exception):
    """Raised on malformed RFC 6455 framing."""

    def __init__(self, message: str, code: int = 1002) -> None:
        super().__init__(message)
        self.code = code


def validate_loopback_host(host: str) -> str:
    """Enforce strictly 127.0.0.1 loopback binding."""
    if host != "127.0.0.1":
        raise BridgeBindError(f"Bridge must bind to 127.0.0.1 only, got {host!r}")
    return host


def _unmask(data: bytes, mask_key: bytes) -> bytes:
    if not data:
        return b""
    out = bytearray(data)
    m0, m1, m2, m3 = mask_key[0], mask_key[1], mask_key[2], mask_key[3]
    masks = (m0, m1, m2, m3)
    for i in range(len(out)):
        out[i] ^= masks[i & 3]
    return bytes(out)


def encode_frame(opcode: int, payload: bytes = b"", *, mask: bool = False, mask_key: bytes | None = None) -> bytes:
    """Encode an RFC 6455 WebSocket frame."""
    header = bytearray()
    header.append(0x80 | (opcode & 0x0F))
    length = len(payload)
    mask_bit = 0x80 if mask else 0x00
    if length <= 125:
        header.append(mask_bit | length)
    elif length <= 65535:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))

    if mask:
        key = mask_key if mask_key is not None else b"\x12\x34\x56\x78"
        header.extend(key)
        return bytes(header) + _unmask(payload, key)
    return bytes(header) + payload


def encode_close_frame(code: int, reason: str = "", *, mask: bool = False) -> bytes:
    reason_bytes = reason.encode("utf-8")[:123]
    payload = struct.pack("!H", code) + reason_bytes
    return encode_frame(OP_CLOSE, payload, mask=mask)


@dataclass
class _WSConnection:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    write_lock: asyncio.Lock

    async def send_frame(self, opcode: int, payload: bytes = b"") -> None:
        frame = encode_frame(opcode, payload, mask=False)
        async with self.write_lock:
            self.writer.write(frame)
            await self.writer.drain()

    async def send_text(self, text: str) -> None:
        await self.send_frame(OP_TEXT, text.encode("utf-8"))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        try:
            frame = encode_close_frame(code, reason, mask=False)
            async with self.write_lock:
                self.writer.write(frame)
                await self.writer.drain()
        except Exception:
            logger.debug("Ignored error sending WebSocket close frame", exc_info=True)
        finally:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                logger.debug("Ignored error closing WebSocket writer", exc_info=True)


async def _read_raw_frame(
    reader: asyncio.StreamReader,
    *,
    require_masked: bool = True,
    max_payload: int = _MAX_PAYLOAD_BYTES,
) -> tuple[bool, int, bytes]:
    head = await reader.readexactly(2)
    b0, b1 = head[0], head[1]
    fin = bool(b0 & 0x80)
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F

    if require_masked and not masked:
        raise WebSocketProtocolError("Client WebSocket frames must be masked", code=1002)

    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]

    if length > max_payload:
        raise WebSocketProtocolError("Payload too large", code=1009)

    mask_key = await reader.readexactly(4) if masked else b""
    payload = await reader.readexactly(length) if length > 0 else b""
    if masked:
        payload = _unmask(payload, mask_key)
    return fin, opcode, payload


async def _read_message(conn: _WSConnection, max_payload: int = _MAX_PAYLOAD_BYTES) -> str | None:
    """Read one complete UTF-8 text message, handling ping/pong/close and fragments."""
    fragments: list[bytes] = []
    total_len = 0
    in_fragment = False

    while True:
        fin, opcode, payload = await _read_raw_frame(conn.reader, require_masked=True, max_payload=max_payload)

        if opcode == OP_CLOSE:
            return None
        if opcode == OP_PING:
            await conn.send_frame(OP_PONG, payload[:125])
            continue
        if opcode == OP_PONG:
            continue

        if opcode == OP_BINARY:
            raise WebSocketProtocolError("Binary frames are not supported", code=1003)

        if opcode == OP_TEXT:
            if in_fragment:
                raise WebSocketProtocolError("Unexpected new text frame during continuation", code=1002)
            if fin:
                return payload.decode("utf-8")
            fragments.append(payload)
            total_len += len(payload)
            in_fragment = True
            continue

        if opcode == OP_CONT:
            if not in_fragment:
                raise WebSocketProtocolError("Unexpected continuation frame", code=1002)
            total_len += len(payload)
            if total_len > max_payload:
                raise WebSocketProtocolError("Fragmented message too large", code=1009)
            fragments.append(payload)
            if fin:
                return b"".join(fragments).decode("utf-8")
            continue

        raise WebSocketProtocolError(f"Unsupported opcode {opcode}", code=1002)


MessageHandler = Callable[[Envelope], Awaitable[None]]
ConnectHandler = Callable[[], Awaitable[None]]
DisconnectHandler = Callable[[], Awaitable[None]]


class BridgeServer:
    """Single-client localhost WebSocket bridge server with token auth and level coalescing."""

    def __init__(
        self,
        token: str,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        auth_timeout_s: float = 5.0,
        max_reliable_queue: int = 512,
        on_message: MessageHandler | None = None,
        on_connect: ConnectHandler | None = None,
        on_disconnect: DisconnectHandler | None = None,
        send_delay_s: float = 0.0,
    ) -> None:
        if not token:
            raise ValueError("Bridge token must be non-empty")
        self.host = validate_loopback_host(host)
        self.requested_port = port
        self._token = token
        self.auth_timeout_s = auth_timeout_s
        self.on_message = on_message
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self._send_delay_s = send_delay_s  # test hook for simulating slow drain

        self._server: asyncio.AbstractServer | None = None
        self._port: int | None = None
        self._active_conn: _WSConnection | None = None
        self._authenticated: bool = False

        self._reliable_queue: deque[Envelope] = deque(maxlen=max_reliable_queue)
        self._pending_level: Envelope | None = None
        self._outbound_ready = asyncio.Event()
        self._sender_task: asyncio.Task[None] | None = None
        self._client_tasks: set[asyncio.Task[None]] = set()

        # Observability counters (useful for tests & diagnostics)
        self.dropped_level_frames = 0
        self.unknown_type_count = 0

    @property
    def port(self) -> int:
        if self._port is None:
            raise RuntimeError("BridgeServer is not started")
        return self._port

    @property
    def has_client(self) -> bool:
        return self._active_conn is not None

    @property
    def is_authenticated(self) -> bool:
        return self._authenticated

    async def start(self) -> int:
        # Re-validate at bind time so attribute mutation cannot bypass the invariant.
        validate_loopback_host(self.host)
        self._server = await asyncio.start_server(
            self._handle_tcp_client,
            host=self.host,
            port=self.requested_port,
        )
        sockets = self._server.sockets
        if not sockets:
            raise RuntimeError("Failed to bind WebSocket server socket")
        sockname = sockets[0].getsockname()
        self._port = int(sockname[1])
        logger.info("Bridge WebSocket server listening on %s:%d", self.host, self._port)
        return self._port

    async def stop(self) -> None:
        if self._sender_task is not None and not self._sender_task.done():
            self._sender_task.cancel()
            try:
                await self._sender_task
            except asyncio.CancelledError:
                pass
        if self._active_conn is not None:
            await self._active_conn.close(1001, "Server shutting down")
            self._active_conn = None
        self._authenticated = False
        for task in list(self._client_tasks):
            if not task.done():
                task.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def send(self, envelope: Envelope) -> bool:
        """Queue an envelope for the connected client. Drops stale `level` frames."""
        if self._active_conn is None or not self._authenticated:
            return False
        if envelope.type == "level":
            if self._pending_level is not None:
                self.dropped_level_frames += 1
            self._pending_level = envelope
        else:
            self._reliable_queue.append(envelope)
        self._outbound_ready.set()
        return True

    def send_event(self, msg_type: str, payload: dict[str, Any] | None = None) -> bool:
        return self.send(Envelope.build(msg_type, payload or {}))

    async def _reject_http(self, writer: asyncio.StreamWriter, status: str) -> None:
        try:
            writer.write(
                f"HTTP/1.1 {status}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode("ascii")
            )
            await writer.drain()
        except Exception:
            logger.debug("Ignored error sending HTTP rejection %s", status, exc_info=True)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                logger.debug("Ignored error closing rejected HTTP writer", exc_info=True)

    async def _handle_tcp_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._client_tasks.add(task)
        try:
            await self._serve_client(reader, writer)
        finally:
            if task is not None:
                self._client_tasks.discard(task)

    async def _serve_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # 1. Read HTTP Upgrade request
        try:
            raw_headers = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        except Exception:
            await self._reject_http(writer, "400 Bad Request")
            return

        if len(raw_headers) > _MAX_HEADER_BYTES:
            await self._reject_http(writer, "431 Request Header Fields Too Large")
            return

        lines = raw_headers.decode("latin-1").split("\r\n")
        if not lines or not lines[0].startswith("GET "):
            await self._reject_http(writer, "400 Bad Request")
            return

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if not line:
                continue
            if ":" not in line:
                await self._reject_http(writer, "400 Bad Request")
                return
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()

        # 2. Reject any browser Origin header (no CORS/Origin from browsers)
        if "origin" in headers:
            logger.warning("Rejected WebSocket upgrade with Origin header: %s", headers["origin"])
            await self._reject_http(writer, "403 Forbidden")
            return

        # 3. Validate WebSocket upgrade headers
        if (
            headers.get("upgrade", "").lower() != "websocket"
            or "upgrade" not in headers.get("connection", "").lower()
            or headers.get("sec-websocket-version") != "13"
            or not headers.get("sec-websocket-key")
        ):
            await self._reject_http(writer, "400 Bad Request")
            return

        # 4. Enforce single active client
        if self._active_conn is not None:
            logger.warning("Rejected second concurrent bridge client")
            await self._reject_http(writer, "409 Conflict")
            return

        ws_key = headers["sec-websocket-key"]
        accept_digest = hashlib.sha1(
            (ws_key + _WS_GUID).encode("ascii"),
            usedforsecurity=False,
        ).digest()
        accept = base64.b64encode(accept_digest).decode("ascii")

        conn = _WSConnection(reader=reader, writer=writer, write_lock=asyncio.Lock())
        self._active_conn = conn
        self._authenticated = False
        self._reliable_queue.clear()
        self._pending_level = None
        self._outbound_ready.clear()

        try:
            writer.write(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )
            await writer.drain()

            # 5. Require first message to be hello{token} with constant-time compare
            if not await self._authenticate(conn):
                await conn.close(4001, "Authentication failed")
                return

            self._authenticated = True
            self._sender_task = asyncio.create_task(self._sender_loop(conn))

            self.send(Envelope.build("auth.state", AuthStatePayload(authenticated=True)))
            if self.on_connect is not None:
                await self.on_connect()

            # 6. Message loop
            while True:
                raw_text = await _read_message(conn)
                if raw_text is None:
                    break
                await self._dispatch_incoming(conn, raw_text)
        except WebSocketProtocolError as e:
            logger.warning("WebSocket protocol error: %s", e)
            await conn.close(e.code, str(e))
        except (asyncio.IncompleteReadError, ConnectionResetError, BrokenPipeError):
            logger.info("Bridge client disconnected")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception("Unexpected error in bridge client loop: %s", e)
            await conn.close(1011, "Internal server error")
        finally:
            if self._sender_task is not None and not self._sender_task.done():
                self._sender_task.cancel()
                try:
                    await self._sender_task
                except asyncio.CancelledError:
                    pass
                self._sender_task = None
            was_auth = self._authenticated
            self._authenticated = False
            self._reliable_queue.clear()
            self._pending_level = None
            if self._active_conn is conn:
                self._active_conn = None
            await conn.close(1000, "Session ended")
            if was_auth and self.on_disconnect is not None:
                try:
                    await self.on_disconnect()
                except Exception:
                    logger.exception("Error in on_disconnect callback")

    async def _authenticate(self, conn: _WSConnection) -> bool:
        try:
            raw_text = await asyncio.wait_for(_read_message(conn), timeout=self.auth_timeout_s)
        except (asyncio.TimeoutError, WebSocketProtocolError, asyncio.IncompleteReadError, OSError):
            logger.warning("Bridge client failed to send hello within timeout")
            return False

        if raw_text is None:
            return False

        try:
            data = json.loads(raw_text)
            env = Envelope.model_validate(data)
            if env.type != "hello":
                logger.warning("Bridge client first message was %r, expected 'hello'", env.type)
                return False
            hello = HelloPayload.model_validate(env.payload)
        except (json.JSONDecodeError, ValidationError) as e:
            logger.warning("Malformed hello message: %s", e)
            return False

        if not hmac.compare_digest(hello.token.encode("utf-8"), self._token.encode("utf-8")):
            logger.warning("Bridge client authentication failed: invalid token")
            return False

        return True

    async def _dispatch_incoming(self, conn: _WSConnection, raw_text: str) -> None:
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            logger.warning("Ignoring malformed JSON message from bridge client")
            self.send(
                Envelope.build(
                    "error",
                    ErrorPayload(code="INVALID_JSON", user_message="Malformed bridge message."),
                )
            )
            return

        if not isinstance(data, dict):
            logger.warning("Ignoring non-object JSON message from bridge client")
            return

        version = data.get("v")
        if version != PROTOCOL_VERSION:
            logger.warning("Ignoring message with unsupported bridge version v=%r", version)
            return

        try:
            env = Envelope.model_validate(data)
        except ValidationError as e:
            logger.warning("Ignoring invalid bridge envelope: %s", e)
            return

        if env.type not in UI_TO_SERVER_TYPES or env.type == "hello":
            self.unknown_type_count += 1
            logger.warning("Ignoring unknown bridge message type: %s", env.type)
            return

        if self.on_message is not None:
            try:
                await self.on_message(env)
            except Exception as e:
                logger.exception("Error handling bridge message %s: %s", env.type, e)
                self.send(
                    Envelope.build(
                        "error",
                        ErrorPayload(code="HANDLER_ERROR", user_message="Failed to process request."),
                    )
                )

    async def _sender_loop(self, conn: _WSConnection) -> None:
        while True:
            await self._outbound_ready.wait()
            while self._reliable_queue or self._pending_level is not None:
                if self._reliable_queue:
                    env = self._reliable_queue.popleft()
                else:
                    env = self._pending_level  # type: ignore[assignment]
                    self._pending_level = None
                if not self._reliable_queue and self._pending_level is None:
                    self._outbound_ready.clear()
                if self._send_delay_s > 0:
                    await asyncio.sleep(self._send_delay_s)
                await conn.send_text(env.model_dump_json())
            self._outbound_ready.clear()
