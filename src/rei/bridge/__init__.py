"""Headless WebSocket bridge package for Rei v2.0."""

from rei.bridge.lifecycle import CoreLifecycle, ParentWatchdog, is_process_alive
from rei.bridge.protocol import (
    PROTOCOL_VERSION,
    SERVER_TO_UI_TYPES,
    UI_TO_SERVER_TYPES,
    Envelope,
)
from rei.bridge.runtime import BridgeConfirmationUI, BridgeCoreRuntime, build_headless_runtime
from rei.bridge.websocket import BridgeBindError, BridgeServer, validate_loopback_host

__all__ = [
    "BridgeBindError",
    "BridgeConfirmationUI",
    "BridgeCoreRuntime",
    "BridgeServer",
    "CoreLifecycle",
    "Envelope",
    "PROTOCOL_VERSION",
    "ParentWatchdog",
    "SERVER_TO_UI_TYPES",
    "UI_TO_SERVER_TYPES",
    "build_headless_runtime",
    "is_process_alive",
    "validate_loopback_host",
]
