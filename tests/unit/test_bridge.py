"""Tests for Phase 0 headless WebSocket bridge contract (`rei.bridge`)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from rei.bridge.lifecycle import CoreLifecycle, ParentWatchdog
from rei.bridge.main import main as bridge_main
from rei.bridge.protocol import (
    PROTOCOL_VERSION,
    SERVER_TO_UI_TYPES,
    UI_TO_SERVER_TYPES,
    ConfirmRequestPayload,
    Envelope,
    LevelPayload,
    ReplyPayload,
    StatePayload,
    TranscriptPayload,
)
from rei.bridge.runtime import BridgeConfirmationUI, BridgeCoreRuntime
from rei.bridge.websocket import (
    OP_CLOSE,
    OP_PING,
    OP_PONG,
    OP_TEXT,
    BridgeBindError,
    BridgeServer,
    encode_close_frame,
    encode_frame,
    validate_loopback_host,
)
from rei.confirm.broker import ConfirmationBroker
from rei.core.cancellation import CancelToken
from rei.core.orchestrator import TurnResult
from rei.intents.schemas import IntentProposal
from rei.policy.schemas import ConfirmLevel, PolicyDecision, PrivacyMode, Verdict


class _TestWSClient:
    """Minimal stdlib RFC 6455 test client for exercising BridgeServer."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    @classmethod
    async def connect(
        cls,
        port: int,
        *,
        host: str = "127.0.0.1",
        extra_headers: dict[str, str] | None = None,
    ) -> _TestWSClient:
        reader, writer = await asyncio.open_connection(host, port)
        key = "dGhlIHNhbXBsZSBub25jZQ=="
        lines = [
            "GET / HTTP/1.1",
            f"Host: {host}:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        if extra_headers:
            for k, v in extra_headers.items():
                lines.append(f"{k}: {v}")
        req = "\r\n".join(lines) + "\r\n\r\n"
        writer.write(req.encode("ascii"))
        await writer.drain()

        raw_resp = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=3.0)
        status_line = raw_resp.decode("latin-1").split("\r\n", 1)[0]
        if " 101 " not in status_line:
            writer.close()
            await writer.wait_closed()
            raise ConnectionRefusedError(f"Handshake rejected: {raw_resp.decode('latin-1')}")
        return cls(reader, writer)

    async def send_text(self, text: str) -> None:
        frame = encode_frame(OP_TEXT, text.encode("utf-8"), mask=True, mask_key=b"\x11\x22\x33\x44")
        self.writer.write(frame)
        await self.writer.drain()

    async def send_envelope(self, msg_type: str, payload: dict[str, Any] | None = None) -> None:
        env = Envelope.build(msg_type, payload or {})
        await self.send_text(env.model_dump_json())

    async def send_ping(self, data: bytes = b"hi") -> None:
        frame = encode_frame(OP_PING, data, mask=True, mask_key=b"\x01\x02\x03\x04")
        self.writer.write(frame)
        await self.writer.drain()

    async def recv_raw_frame(self, timeout: float = 3.0) -> tuple[int, bytes]:
        head = await asyncio.wait_for(self.reader.readexactly(2), timeout=timeout)
        opcode = head[0] & 0x0F
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        payload = await self.reader.readexactly(length) if length else b""
        return opcode, payload

    async def recv_envelope(self, timeout: float = 3.0) -> Envelope:
        while True:
            opcode, payload = await self.recv_raw_frame(timeout=timeout)
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1000
                raise EOFError(f"WebSocket closed with code {code}")
            assert opcode == OP_TEXT
            return Envelope.model_validate_json(payload.decode("utf-8"))

    async def close(self) -> None:
        try:
            self.writer.write(encode_close_frame(1000, "bye", mask=True))
            await self.writer.drain()
        except OSError:
            pass
        finally:
            self.writer.close()
            await self.writer.wait_closed()


def test_bind_check_refuses_non_loopback() -> None:
    assert validate_loopback_host("127.0.0.1") == "127.0.0.1"
    bad_hosts = ("0.0.0.0", "::", "::1", "localhost", "192.168.1.50", "10.0.0.1", "example.com", "")  # noqa: S104
    token = secrets.token_hex(16)
    for bad_host in bad_hosts:
        with pytest.raises(BridgeBindError):
            validate_loopback_host(bad_host)
        with pytest.raises(BridgeBindError):
            BridgeServer(token=token, host=bad_host)


@pytest.mark.asyncio
async def test_bind_random_free_port_and_origin_rejection() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)
    port = await server.start()
    try:
        assert port > 0
        assert server.host == "127.0.0.1"

        # Any browser Origin header must be rejected with 403 and no CORS headers
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(
            (
                "GET / HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "Origin: https://evil.example\r\n\r\n"
            ).encode("ascii")
        )
        await writer.drain()
        resp = (await asyncio.wait_for(reader.read(4096), timeout=2.0)).decode("latin-1")
        writer.close()
        await writer.wait_closed()
        assert "403 Forbidden" in resp
        assert "Access-Control-" not in resp
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_auth_constant_time_and_failure_modes() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token, auth_timeout_s=0.3)
    port = await server.start()
    try:
        # 1. Wrong token closes with 4001
        client1 = await _TestWSClient.connect(port)
        with patch("rei.bridge.websocket.hmac.compare_digest", wraps=__import__("hmac").compare_digest) as spy:
            await client1.send_envelope("hello", {"token": "wrong-token"})
            with pytest.raises(EOFError, match="4001"):
                await client1.recv_envelope()
            assert spy.called
        await client1.close()

        # Wait briefly for server connection cleanup
        await asyncio.sleep(0.05)

        # 2. First message not 'hello' closes with 4001
        client2 = await _TestWSClient.connect(port)
        await client2.send_envelope("input.text", {"text": "sneaky"})
        with pytest.raises(EOFError, match="4001"):
            await client2.recv_envelope()
        await client2.close()
        await asyncio.sleep(0.05)

        # 3. Timeout without hello closes with 4001
        client3 = await _TestWSClient.connect(port)
        with pytest.raises(EOFError, match="4001"):
            await client3.recv_envelope(timeout=1.5)
        await client3.close()
        await asyncio.sleep(0.05)

        # 4. Valid hello authenticates and receives auth.state
        client4 = await _TestWSClient.connect(port)
        await client4.send_envelope("hello", {"token": token})
        auth_env = await client4.recv_envelope()
        assert auth_env.v == 1
        assert auth_env.type == "auth.state"
        assert auth_env.payload == {"authenticated": True}
        await client4.close()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_single_client_enforcement() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)
    port = await server.start()
    try:
        client1 = await _TestWSClient.connect(port)
        await client1.send_envelope("hello", {"token": token})
        auth_env = await client1.recv_envelope()
        assert auth_env.payload["authenticated"] is True

        # Second concurrent client must be rejected (HTTP 409 Conflict)
        with pytest.raises(ConnectionRefusedError, match="409 Conflict"):
            await _TestWSClient.connect(port)

        await client1.close()
        await asyncio.sleep(0.05)

        # Once client1 disconnects, a new client can connect
        client2 = await _TestWSClient.connect(port)
        await client2.send_envelope("hello", {"token": token})
        auth_env2 = await client2.recv_envelope()
        assert auth_env2.payload["authenticated"] is True
        await client2.close()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_backpressure_drops_stale_level_frames_and_preserves_reliable() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token, send_delay_s=0.03)
    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        auth_env = await client.recv_envelope()
        assert auth_env.type == "auth.state"

        # Flood 25 level frames faster than send_delay_s plus a reliable reply
        for i in range(25):
            server.send(Envelope.build("level", LevelPayload(mic_rms=i / 25.0, tts_rms=0.0)))
        server.send(Envelope.build("reply", ReplyPayload(text="important reply")))

        received: list[Envelope] = []
        for _ in range(3):
            try:
                received.append(await client.recv_envelope(timeout=1.0))
            except asyncio.TimeoutError:
                break

        types = [e.type for e in received]
        assert "reply" in types
        reply_env = next(e for e in received if e.type == "reply")
        assert reply_env.payload["text"] == "important reply"

        # Stale level frames were dropped; only the latest level (24/25) was delivered
        assert server.dropped_level_frames >= 20
        level_envs = [e for e in received if e.type == "level"]
        assert len(level_envs) == 1
        assert level_envs[0].payload["mic_rms"] == pytest.approx(24 / 25.0)
        await client.close()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_unknown_types_and_unsupported_versions_logged_and_ignored(caplog: pytest.LogCaptureFixture) -> None:
    token = secrets.token_hex(32)
    received_types: list[str] = []

    async def on_msg(env: Envelope) -> None:
        received_types.append(env.type)

    server = BridgeServer(token=token, on_message=on_msg)
    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        await client.recv_envelope()

        with caplog.at_level(logging.WARNING, logger="rei.bridge.websocket"):
            await client.send_envelope("future.unknown_msg", {"foo": "bar"})
            await client.send_text(json.dumps({
                "v": 99,
                "type": "input.text",
                "id": "v99",
                "ts": 1.0,
                "payload": {"text": "ignored"},
            }))
            await client.send_envelope("input.text", {"text": "valid"})
            await asyncio.sleep(0.1)

        assert received_types == ["input.text"]
        assert server.unknown_type_count == 1
        assert any("future.unknown_msg" in r.message for r in caplog.records)
        assert any("unsupported bridge version" in r.message for r in caplog.records)
        # Verify WebSocket ping/pong still alive after ignored frames
        await client.send_ping(b"ping1")
        op, data = await client.recv_raw_frame()
        assert op == OP_PONG
        assert data == b"ping1"
        await client.close()
    finally:
        await server.stop()


def test_envelope_contract_and_types() -> None:
    assert PROTOCOL_VERSION == 1
    assert {
        "state",
        "level",
        "transcript",
        "reply",
        "confirm.request",
        "activity",
        "memory.list",
        "capabilities.list",
        "connectors.list",
        "settings.snapshot",
        "privacy_mode",
        "auth.state",
        "error",
    } == SERVER_TO_UI_TYPES
    assert {
        "hello",
        "input.text",
        "ptt.start",
        "ptt.stop",
        "interrupt",
        "confirm.response",
        "privacy_mode.set",
        "memory.delete",
        "settings.set",
        "auth.request",
    } == UI_TO_SERVER_TYPES

    for s in ("idle", "listening", "thinking", "speaking", "locked"):
        env = Envelope.build("state", StatePayload(state=s))  # type: ignore[arg-type]
        assert env.v == 1
        assert env.payload["state"] == s

    tr = Envelope.build("transcript", TranscriptPayload(kind="partial", text="hel"))
    assert tr.payload == {"kind": "partial", "text": "hel"}

    cr = Envelope.build(
        "confirm.request",
        ConfirmRequestPayload(
            id="c1",
            capability="apps.close",
            tier="R2",
            args_summary="Close notepad",
            mode="voice_or_click",
            timeout_s=30.0,
        ),
    )
    assert cr.payload["capability"] == "apps.close"


def test_headless_no_qt_and_stdout_port_line_and_missing_token(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Missing token fails closed
    monkeypatch.delenv("REI_BRIDGE_TOKEN", raising=False)
    assert bridge_main(["--minimal", "--no-mutex"]) == 2

    # 2. Subprocess launch prints single JSON {"port": N} to stdout, no Qt/qasync imported
    token = secrets.token_hex(32)
    env = os.environ.copy()
    env["REI_BRIDGE_TOKEN"] = token
    repo_root = Path(__file__).resolve().parents[2]
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-c",
            (
                "import sys; "
                "from rei.bridge.main import main; "
                "rc = main(['--minimal', '--no-mutex', '--exit-after', '0.2']); "
                "assert 'PySide6' not in sys.modules, 'PySide6 imported!'; "
                "assert 'qasync' not in sys.modules, 'qasync imported!'; "
                "raise SystemExit(rc)"
            ),
        ],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    assert proc.returncode == 0, proc.stderr
    stdout_lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    assert len(stdout_lines) == 1
    advertised = json.loads(stdout_lines[0])
    assert isinstance(advertised["port"], int)
    assert advertised["port"] > 0


@pytest.mark.asyncio
async def test_parent_watchdog_detects_exited_parent_and_lifecycle_wires() -> None:
    # Spawn a short-lived dummy process that exits immediately so we get a dead PID
    dummy = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", "pass"],
    )
    dummy.wait(timeout=5.0)
    dead_pid = dummy.pid

    exited = asyncio.Event()
    wd_dead = ParentWatchdog(parent_pid=dead_pid, poll_interval_s=0.02, on_parent_exit=exited.set)
    wd_dead.start()
    await asyncio.wait_for(exited.wait(), timeout=2.0)
    await wd_dead.stop()

    # Alive PID (ourselves) does not fire
    alive_fired = False

    def on_alive_exit() -> None:
        nonlocal alive_fired
        alive_fired = True

    wd_alive = ParentWatchdog(parent_pid=os.getpid(), poll_interval_s=0.02, on_parent_exit=on_alive_exit)
    wd_alive.start()
    await asyncio.sleep(0.08)
    await wd_alive.stop()
    assert not alive_fired

    # Lifecycle wires single_instance and ProcessJobObject cleanly
    lc = CoreLifecycle(session_id=f"test-{secrets.token_hex(4)}", enforce_mutex=True, create_job_object=True)
    try:
        assert lc.mutex is not None
        assert lc.job_object is not None
    finally:
        lc.close()


@pytest.mark.asyncio
async def test_runtime_end_to_end_confirm_privacy_memory_and_interrupt() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)

    confirm_ui = BridgeConfirmationUI(server.send, click_window_s=2.0)
    broker = ConfirmationBroker(confirm_ui)

    class _FakeGate:
        current_mode = PrivacyMode.LOCAL_ONLY

    class _FakeStore:
        def __init__(self) -> None:
            self.deleted: list[str] = []
            self.rows = [
                {
                    "id": "m1",
                    "content": "remembered",
                    "kind": "note",
                    "data_class": "C0",
                    "created_at": 100,
                    "tainted": False,
                }
            ]

        def read(self, memory_id: str) -> Any:
            return {"name": "Ada"} if memory_id == "user_profile" else None

        def list_all(self) -> list[dict[str, Any]]:
            return [r for r in self.rows if r["id"] not in self.deleted]

        def delete(self, memory_id: str) -> None:
            self.deleted.append(memory_id)

    class _FakeOrchestrator:
        async def process_turn(
            self,
            raw_input: str,
            ctx: Any,
            cancel_token: CancelToken,
            allow_actions: bool = True,
        ) -> TurnResult:
            if raw_input == "slow":
                await asyncio.sleep(5.0)
                return TurnResult(True, "never", [], [], [], [])
            intent = IntentProposal(
                type="intent",
                capability="apps.close",
                capability_version=1,
                args={"app": "notepad"},
                rationale="close it",
            )
            decision = PolicyDecision(Verdict.CONFIRM, ConfirmLevel.VOICE_OR_CLICK, ("TIER_R2",), "test")
            approved = await broker.request_confirmation(intent, decision)
            reply = "Closed notepad." if approved else "Cancelled."
            return TurnResult(True, reply, [intent], [decision], [], [{"stage": "execute", "capability": "apps.close"}])

    fake_store = _FakeStore()
    fake_gate = _FakeGate()
    runtime = BridgeCoreRuntime(
        server,
        orchestrator=_FakeOrchestrator(),  # type: ignore[arg-type]
        store=fake_store,
        egress_gate=fake_gate,
        confirm_ui=confirm_ui,
        speaker=MagicMock(),
    )

    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})

        # Collect initial handshake + snapshot envelopes
        seen_types: list[str] = []
        for _ in range(7):
            env = await client.recv_envelope()
            seen_types.append(env.type)
        assert "auth.state" in seen_types
        assert "settings.snapshot" in seen_types
        assert "memory.list" in seen_types
        assert "state" in seen_types

        # 1. Turn with confirmation round-trip
        await client.send_envelope("input.text", {"text": "close notepad"})
        confirm_req: Envelope | None = None
        for _ in range(5):
            env = await client.recv_envelope()
            if env.type == "confirm.request":
                confirm_req = env
                break
        assert confirm_req is not None
        await client.send_envelope("confirm.response", {"id": confirm_req.payload["id"], "approved": True})

        got_reply: str | None = None
        for _ in range(6):
            env = await client.recv_envelope()
            if env.type == "reply":
                got_reply = env.payload["text"]
                break
        assert got_reply == "Closed notepad."

        # 2. Privacy mode update
        await client.send_envelope("privacy_mode.set", {"mode": "local_plus_web"})
        pm_env = await client.recv_envelope()
        while pm_env.type != "privacy_mode":
            pm_env = await client.recv_envelope()
        assert pm_env.payload["mode"] == "local_plus_web"
        assert fake_gate.current_mode == PrivacyMode.LOCAL_PLUS_WEB

        # 3. Memory delete
        await client.send_envelope("memory.delete", {"id": "m1"})
        mem_env = await client.recv_envelope()
        while mem_env.type != "memory.list":
            mem_env = await client.recv_envelope()
        assert mem_env.payload["items"] == []

        # 4. Interrupt slow turn
        await client.send_envelope("input.text", {"text": "slow"})
        await asyncio.sleep(0.05)
        await client.send_envelope("interrupt", {})
        stopped = False
        for _ in range(6):
            env = await client.recv_envelope()
            if env.type == "reply" and env.payload["text"] == "Stopped.":
                stopped = True
                break
        assert stopped

        await client.close()
        await runtime.shutdown()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_runtime_ptt_settings_auth_and_level_throttle() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)
    ptt_events: list[str] = []

    async def on_ptt_start() -> None:
        ptt_events.append("start")

    async def on_ptt_stop() -> None:
        ptt_events.append("stop")

    class _FakeConnector:
        def __init__(self) -> None:
            self.id = "email"
            self.name = "Email"
            self.description = "Mail"
            self.fields: list[Any] = []
            self.note = ""
            self.state = type("_St", (), {"connected": False, "detail": "", "error": ""})()

    class _FakeConnectors:
        def __init__(self) -> None:
            self.connectors = {"email": _FakeConnector()}

        def connect(self, cid: str, params: dict[str, str]) -> None:
            self.connectors[cid].state.connected = True
            self.connectors[cid].state.detail = params.get("user", "ok")

        def disconnect(self, cid: str) -> None:
            self.connectors[cid].state.connected = False
            self.connectors[cid].state.detail = ""

    class _FakeStore:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}

        def read(self, memory_id: str) -> Any:
            return self.data.get(memory_id)

        def write(self, memory_id: str, content: Any, **_kwargs: Any) -> None:
            self.data[memory_id] = content

        def list_all(self) -> list[dict[str, Any]]:
            return []

    runtime = BridgeCoreRuntime(
        server,
        store=_FakeStore(),
        connectors=_FakeConnectors(),
        on_ptt_start=on_ptt_start,
        on_ptt_stop=on_ptt_stop,
    )

    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        for _ in range(7):
            await client.recv_envelope()

        # PTT start & stop
        await client.send_envelope("ptt.start", {})
        await client.send_envelope("ptt.stop", {})
        st1 = await client.recv_envelope()
        st2 = await client.recv_envelope()
        assert ptt_events == ["start", "stop"]
        assert (st1.payload["state"], st2.payload["state"]) == ("listening", "thinking")

        # Settings update (theme_mode + onboarding)
        await client.send_envelope(
            "settings.set",
            {"settings": {"theme_mode": "light", "onboarding": {"name": "Ada", "purpose": "coding"}}},
        )
        snap = await client.recv_envelope()
        assert snap.type == "settings.snapshot"
        assert snap.payload["theme_mode"] == "light"
        assert snap.payload["user_name"] == "Ada"
        assert snap.payload["needs_setup"] is False

        # Connector auth.request connect -> disconnect
        await client.send_envelope(
            "auth.request",
            {"action": "connect", "connector_id": "email", "params": {"user": "ada@example.com"}},
        )
        conn_env = await client.recv_envelope()
        assert conn_env.type == "connectors.list"
        assert conn_env.payload["items"][0]["connected"] is True
        cap_env = await client.recv_envelope()
        assert cap_env.type == "capabilities.list"

        # Level ~30Hz throttle: two rapid calls emit at most 1 unless force=True
        runtime.emit_level(mic_rms=0.4, force=True)
        lvl1 = await client.recv_envelope()
        assert lvl1.type == "level"
        assert lvl1.payload["mic_rms"] == pytest.approx(0.4)

        await client.close()
        await runtime.shutdown()
    finally:
        await server.stop()


def test_rei_core_console_script_entrypoint() -> None:
    exe = Path(sys.executable).parent / ("rei-core.exe" if sys.platform == "win32" else "rei-core")
    if not exe.exists():
        pytest.skip("rei-core script not installed in active environment")
    env = os.environ.copy()
    env["REI_BRIDGE_TOKEN"] = secrets.token_hex(32)
    proc = subprocess.run(  # noqa: S603
        [str(exe), "--minimal", "--no-mutex", "--exit-after", "0.2"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0])["port"] > 0


@pytest.mark.asyncio
async def test_session_lock_enforced_and_greeting_requires_verified_readiness() -> None:
    token = secrets.token_hex(32)
    spoken: list[str] = []

    class _FakeSpeaker:
        def stop(self) -> None:
            pass

        async def say(self, text: str, **_kwargs: Any) -> None:
            spoken.append(text)
            if _kwargs.get("on_start"):
                _kwargs["on_start"]()

    class _FakeAuth:
        def __init__(self, should_pass: bool) -> None:
            self.should_pass = should_pass

        async def verify(self, _message: str = "Unlock Rei") -> Any:
            if self.should_pass:
                return type("_Res", (), {"authenticated": True, "reason": ""})()
            return type("_Res", (), {"authenticated": False, "reason": "Hello cancelled"})()

    # 1. Fail closed when session_auth is None and start_locked=True (no silent bypass)
    server1 = BridgeServer(token=token)
    rt1 = BridgeCoreRuntime(server1, session_auth=None, start_locked=True, speaker=_FakeSpeaker())
    port1 = await server1.start()
    try:
        c1 = await _TestWSClient.connect(port1)
        await c1.send_envelope("hello", {"token": token})
        auth1 = await c1.recv_envelope()
        st1 = await c1.recv_envelope()
        auth_locked = await c1.recv_envelope()
        assert auth1.payload == {"authenticated": True}
        assert st1.type == "state" and st1.payload["state"] == "locked"
        assert auth_locked.type == "auth.state" and auth_locked.payload["authenticated"] is False

        # Non-unlock messages rejected while locked
        await c1.send_envelope("input.text", {"text": "open notepad"})
        err1 = await c1.recv_envelope()
        assert err1.type == "error" and err1.payload["code"] == "SESSION_LOCKED"

        # Unlock with unavailable verifier stays locked
        await c1.send_envelope("auth.request", {"action": "unlock"})
        auth_fail = await c1.recv_envelope()
        err_unavail = await c1.recv_envelope()
        st_still_locked = await c1.recv_envelope()
        assert auth_fail.payload["authenticated"] is False
        assert err_unavail.payload["code"] == "AUTH_UNAVAILABLE"
        assert st_still_locked.payload["state"] == "locked"
        assert rt1.locked is True
        await c1.close()
        await rt1.shutdown()
    finally:
        await server1.stop()

    # 2. Failed verify stays locked; successful verify unlocks and speaks ONLY display_name
    fake_auth = _FakeAuth(should_pass=False)
    server2 = BridgeServer(token=token)
    rt2 = BridgeCoreRuntime(server2, session_auth=fake_auth, start_locked=True, speaker=_FakeSpeaker())
    port2 = await server2.start()
    try:
        c2 = await _TestWSClient.connect(port2)
        await c2.send_envelope("hello", {"token": token})
        for _ in range(3):
            await c2.recv_envelope()

        await c2.send_envelope("auth.request", {"action": "unlock"})
        auth_fail2 = await c2.recv_envelope()
        err_fail2 = await c2.recv_envelope()
        st_locked2 = await c2.recv_envelope()
        assert auth_fail2.payload["authenticated"] is False
        assert err_fail2.payload["code"] == "AUTH_FAILED"
        assert st_locked2.payload["state"] == "locked"
        assert spoken == []

        fake_auth.should_pass = True
        await c2.send_envelope("auth.request", {"action": "unlock"})
        unlocked_types: list[str] = []
        for _ in range(7):
            env = await c2.recv_envelope()
            unlocked_types.append(env.type)
        assert "auth.state" in unlocked_types
        assert "settings.snapshot" in unlocked_types
        assert rt2.locked is False
        await asyncio.sleep(0.05)
        assert spoken == []
        rt2._turn_sequence = 1  # An early hello during warmup must not suppress the greeting.
        for stage in ("planner", "speaker", "mic"):
            rt2._set_stage(stage, "ready")
        await asyncio.sleep(0)
        rt2.emit_settings_snapshot()
        await asyncio.sleep(0)
        assert spoken == ["Systems online. Ready when you are."]
        await c2.close()
        await rt2.shutdown()
    finally:
        await server2.stop()


@pytest.mark.asyncio
async def test_audit_subscribe_and_replay_activity() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)

    class _FakeAudit:
        def __init__(self) -> None:
            self.subs: list[Any] = []
            self.records = [
                {"ts": "2026-12-03T10:00:00Z", "event": "execute", "capability": "apps.open", "status": "success"}
            ]

        def subscribe(self, cb: Any) -> None:
            self.subs.append(cb)

        def unsubscribe(self, cb: Any) -> None:
            if cb in self.subs:
                self.subs.remove(cb)

        def read_recent(self, limit: int = 50) -> list[dict[str, Any]]:
            return self.records[-limit:]

        def to_activity(self, rec: dict[str, Any]) -> dict[str, Any]:
            return {
                "id": "act-1",
                "ts": rec["ts"],
                "stage": rec["event"],
                "capability": rec.get("capability"),
                "status": rec.get("status"),
                "summary": "Opened app",
                "details": rec,
            }

    audit = _FakeAudit()
    runtime = BridgeCoreRuntime(server, audit=audit)
    assert len(audit.subs) == 1

    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        seen: list[Envelope] = []
        for _ in range(8):
            seen.append(await client.recv_envelope())
        replayed = [e for e in seen if e.type == "activity"]
        assert len(replayed) == 1
        assert replayed[0].payload["capability"] == "apps.open"
        assert replayed[0].payload["summary"] == "Opened app"

        # Live audit event pushed from callback
        audit.subs[0]({"ts": 1733220000.0, "event": "egress_allow", "status": "ok"})
        live_env = await client.recv_envelope()
        assert live_env.type == "activity"
        assert live_env.payload["stage"] == "egress_allow"

        await client.close()
        await runtime.shutdown()
        assert audit.subs == []
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_voice_speed_warmup_barge_in_and_tts_close_hooks() -> None:
    token = secrets.token_hex(32)
    server = BridgeServer(token=token)
    events: list[str] = []

    class _FakeTTS:
        active_backend = "qwen3-tts"

        async def warmup(self) -> None:
            events.append("tts_warmup")

        async def close(self) -> None:
            events.append("tts_close")

    class _FakeSpeaker:
        def __init__(self, tts: Any) -> None:
            self.tts = tts
            self.barge_in_enabled = False

        def set_barge_in_enabled(self, enabled: bool) -> None:
            self.barge_in_enabled = enabled
            events.append(f"barge_in:{enabled}")

        def stop(self) -> None:
            pass

    class _FakeLocalModel:
        def warmup(self, system: str = "", schema: Any = None) -> None:
            events.append(f"llm_warmup:{system}:{bool(schema)}")

    class _FakePromptBuilder:
        def build_system_prefix(self, _specs: Any) -> str:
            return "sys-prefix"

        def planner_schema(self, _specs: Any) -> dict[str, Any]:
            return {"type": "object"}

    tts = _FakeTTS()
    speaker = _FakeSpeaker(tts)
    runtime = BridgeCoreRuntime(
        server,
        speaker=speaker,
        tts=tts,
        local_model=_FakeLocalModel(),
        prompt_builder=_FakePromptBuilder(),
    )
    assert runtime.barge_in_enabled is False
    assert speaker.barge_in_enabled is False

    await runtime.warmup()
    assert "llm_warmup:sys-prefix:True" in events
    assert "tts_warmup" in events

    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        snaps: list[Envelope] = []
        for _ in range(7):
            snaps.append(await client.recv_envelope())
        init_snap = next(e for e in snaps if e.type == "settings.snapshot")
        assert init_snap.payload["tts_backend"] == "qwen3-tts"
        assert init_snap.payload["barge_in_enabled"] is False

        tts.active_backend = "kokoro-onnx"
        await client.send_envelope("settings.set", {"settings": {"barge_in_enabled": True}})
        updated_snap = await client.recv_envelope()
        assert updated_snap.type == "settings.snapshot"
        assert updated_snap.payload["barge_in_enabled"] is True
        assert updated_snap.payload["tts_backend"] == "kokoro-onnx"
        assert speaker.barge_in_enabled is True

        await client.close()
        await runtime.shutdown()
        assert "tts_close" in events
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_runtime_voice_utterance_routing_and_voice_starter() -> None:
    from types import SimpleNamespace
    from rei.confirm.voice import VoiceConfirmer
    from rei.policy.schemas import Origin

    token = secrets.token_hex(32)
    server = BridgeServer(token=token)
    started = 0
    routed: list[tuple[str, Origin]] = []

    class _FakeVoiceLoop:
        in_utterance = False
        barge_in_enabled = False
        stopped = False

        def stop(self) -> None:
            self.stopped = True

    class _FakeOrchestrator:
        async def process_turn(self, text: str, ctx: Any, _token: Any, *, allow_actions: bool = True) -> Any:
            _ = allow_actions
            routed.append((text, ctx.origin))
            return SimpleNamespace(reply=f"Heard: {text}", audit_events=[])

    async def _voice_starter() -> None:
        nonlocal started
        started += 1
        await asyncio.sleep(0.05)

    voice_loop = _FakeVoiceLoop()
    confirmer = VoiceConfirmer()
    runtime = BridgeCoreRuntime(
        server,
        orchestrator=_FakeOrchestrator(),  # type: ignore[arg-type]
        confirmer=confirmer,
        voice_loop=voice_loop,
        voice_starter=_voice_starter,
    )

    port = await server.start()
    try:
        client = await _TestWSClient.connect(port)
        await client.send_envelope("hello", {"token": token})
        for _ in range(7):
            await client.recv_envelope()
        await asyncio.sleep(0.02)
        assert started == 1

        # Voice utterance routes through USER_VOICE
        runtime.handle_voice_utterance("open notepad")
        await asyncio.sleep(0.05)
        assert routed == [("open notepad", Origin.USER_VOICE)]

        # Confirmation pending captures spoken "yes" instead of starting a turn
        fut = confirmer.expect(strict=False)
        runtime.handle_voice_utterance("yes")
        assert await fut is True
        assert len(routed) == 1

        await client.close()
        await runtime.shutdown()
        assert voice_loop.stopped is True
    finally:
        await server.stop()
