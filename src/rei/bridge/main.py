"""Headless `rei-core` CLI entrypoint (no Qt, no qasync)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
from typing import Sequence

from rei.bridge.lifecycle import CoreLifecycle, ParentWatchdog
from rei.bridge.runtime import BridgeCoreRuntime, build_headless_runtime
from rei.bridge.websocket import BridgeServer


_PORT_STDOUT = sys.stdout


def _configure_stderr_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
        force=True,
    )


def advertise_port(port: int) -> None:
    """Write the single readiness JSON line `{"port": N}` to stdout and flush."""
    out = _PORT_STDOUT or sys.stdout
    out.write(json.dumps({"port": port}) + "\n")
    out.flush()


async def run_core(
    *,
    token: str,
    parent_pid: int | None = None,
    session_id: str = "core",
    enforce_mutex: bool = True,
    create_job_object: bool = True,
    minimal: bool = False,
    ready_timeout_s: float | None = None,
) -> int:
    """Start headless lifecycle, WebSocket bridge, and parent watchdog until shutdown."""
    lifecycle = CoreLifecycle(
        session_id=session_id,
        enforce_mutex=enforce_mutex,
        create_job_object=create_job_object,
    )
    server = BridgeServer(token=token, host="127.0.0.1", port=0)
    runtime: BridgeCoreRuntime | None = None
    shutdown_event = asyncio.Event()

    def trigger_shutdown() -> None:
        shutdown_event.set()

    watchdog = ParentWatchdog(parent_pid=parent_pid, on_parent_exit=trigger_shutdown)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, trigger_shutdown)
        except NotImplementedError:
            # Windows ProactorEventLoop does not implement add_signal_handler
            signal.signal(sig, lambda *_args: loop.call_soon_threadsafe(trigger_shutdown))

    try:
        # Advertise the listening socket before synchronous model construction.
        # The event loop dispatches the first handshake after runtime hooks are installed.
        port = await server.start()
        watchdog.start()
        advertise_port(port)
        if minimal:
            runtime = BridgeCoreRuntime(server)
        else:
            runtime = build_headless_runtime(server)

        if not minimal:
            runtime.start_warmup()

        if ready_timeout_s is not None:
            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=ready_timeout_s)
            except asyncio.TimeoutError:
                pass
        else:
            await shutdown_event.wait()
        return 0
    finally:
        await watchdog.stop()
        if runtime is not None:
            await runtime.shutdown()
        await server.stop()
        lifecycle.close()


def main(argv: Sequence[str] | None = None) -> int:
    global _PORT_STDOUT
    _PORT_STDOUT = sys.stdout
    sys.stdout = sys.stderr
    _configure_stderr_logging()
    for stream in (_PORT_STDOUT, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="rei-core", description="Headless Rei core bridge daemon")
    parser.add_argument("--parent-pid", type=int, default=None, help="Override parent PID to watch")
    parser.add_argument("--session-id", default=os.getenv("REI_SESSION_ID", "core"), help="Single-instance mutex id")
    parser.add_argument("--no-mutex", action="store_true", help="Disable single-instance mutex (testing only)")
    parser.add_argument("--minimal", action="store_true", help="Start bridge without loading heavy ML models")
    parser.add_argument("--exit-after", type=float, default=None, help="Exit cleanly after N seconds (testing only)")
    args = parser.parse_args(list(argv) if argv is not None else None)

    token = os.getenv("REI_BRIDGE_TOKEN", "")
    if not token:
        sys.stderr.write("REI_BRIDGE_TOKEN environment variable is required.\n")
        sys.stderr.flush()
        return 2

    parent_pid = args.parent_pid
    if parent_pid is None and os.getenv("REI_PARENT_PID"):
        try:
            parent_pid = int(os.environ["REI_PARENT_PID"])
        except ValueError:
            sys.stderr.write("Invalid REI_PARENT_PID value.\n")
            return 2

    try:
        return asyncio.run(
            run_core(
                token=token,
                parent_pid=parent_pid,
                session_id=args.session_id,
                enforce_mutex=not args.no_mutex,
                create_job_object=sys.platform == "win32",
                minimal=args.minimal,
                ready_timeout_s=args.exit_after,
            )
        )
    finally:
        sys.stdout = _PORT_STDOUT


if __name__ == "__main__":
    raise SystemExit(main())
