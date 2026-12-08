"""Frozen v1 bridge envelope and payload schemas (Python <-> Flutter UI)."""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PROTOCOL_VERSION = 1

BridgeStateValue = Literal["idle", "listening", "thinking", "speaking", "locked"]
TranscriptKind = Literal["partial", "final"]
ConfirmMode = Literal["voice_or_click", "click", "click_with_review"]
PrivacyModeValue = Literal["local_only", "local_plus_web", "cloud_assisted"]
ThemeModeValue = Literal["dark", "light", "system"]
AuthActionValue = Literal["connect", "disconnect", "refresh", "unlock"]

SERVER_TO_UI_TYPES: frozenset[str] = frozenset({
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
})

UI_TO_SERVER_TYPES: frozenset[str] = frozenset({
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
})


class Envelope(BaseModel):
    """Canonical versioned WebSocket message envelope `{v: 1, type, id, ts, payload}`."""

    model_config = ConfigDict(extra="forbid")

    v: Literal[1] = 1
    type: str = Field(min_length=1)
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    ts: float = Field(default_factory=time.time)
    payload: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def build(
        cls,
        msg_type: str,
        payload: dict[str, Any] | BaseModel | None = None,
        msg_id: str | None = None,
    ) -> Envelope:
        if payload is None:
            data: dict[str, Any] = {}
        elif isinstance(payload, BaseModel):
            data = payload.model_dump(exclude_none=True)
        else:
            data = dict(payload)
        return cls(
            v=1,
            type=msg_type,
            id=msg_id or str(uuid.uuid4()),
            ts=time.time(),
            payload=data,
        )


# --- Python -> UI Payloads ---


class StatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: BridgeStateValue
    status: str | None = None


class LevelPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mic_rms: float = Field(ge=0.0, le=1.0)
    tts_rms: float = Field(ge=0.0, le=1.0)


class TranscriptPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: TranscriptKind
    text: str
    utterance_id: str | None = None


class ReplyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    turn_id: str | None = None
    presentation: dict[str, Any] | None = None


class ConfirmRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    capability: str
    tier: str
    args_summary: str
    mode: ConfirmMode
    timeout_s: float
    strict: bool = False
    hint: str | None = None


class ActivityPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    ts: float
    stage: str
    capability: str | None = None
    status: str | None = None
    summary: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class MemoryItemPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    content: Any
    display: str
    kind: str
    data_class: str
    created_at: int
    tainted: bool = False


class MemoryListPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[MemoryItemPayload]


class CapabilityItemPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: int
    summary: str
    tier: str
    network: bool
    reversible: bool
    modes: list[str]


class CapabilitiesListPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CapabilityItemPayload]


class ConnectorItemPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    description: str
    connected: bool
    detail: str
    error: str
    fields: list[dict[str, Any]]
    note: str


class ConnectorsListPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ConnectorItemPayload]


class SettingsSnapshotPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    privacy_mode: PrivacyModeValue
    user_name: str
    display_name: str = "Prosun"
    needs_setup: bool
    startup_status: str = "Warming up systems…"
    voice_options: list[str] = Field(default_factory=list)
    voice_ready: bool = False
    voice_choice: str = ""
    voice_error: str = ""
    startup_ready: bool = False
    typing_ready: bool = False
    mic_muted: bool = False
    mic_failed: bool = False
    mic_active: bool
    stt_backend: str
    tts_backend: str
    llm_backend: str
    theme_mode: ThemeModeValue = "dark"
    barge_in_enabled: bool = False
    now_playing: dict[str, Any] | None = None


class PrivacyModePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: PrivacyModeValue
    label: str


class AuthStatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authenticated: bool
    reason: str | None = None


class ErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    user_message: str


# --- UI -> Python Payloads ---


class HelloPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1)
    client_version: str | None = None


class InputTextPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class EmptyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfirmResponsePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    approved: bool


class PrivacyModeSetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: PrivacyModeValue


class MemoryDeletePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str


class SettingsSetPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: dict[str, Any]


class AuthRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: AuthActionValue
    connector_id: str | None = None
    params: dict[str, str] = Field(default_factory=dict)
