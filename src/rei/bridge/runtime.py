"""Headless core runtime adapter connecting Rei's pipeline to BridgeServer."""

from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import os
import re
import secrets
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from rei.bridge.protocol import (
    ActivityPayload,
    AuthRequestPayload,
    AuthStatePayload,
    BridgeStateValue,
    CapabilitiesListPayload,
    CapabilityItemPayload,
    ConfirmMode,
    ConfirmRequestPayload,
    ConfirmResponsePayload,
    ConnectorItemPayload,
    ConnectorsListPayload,
    Envelope,
    ErrorPayload,
    InputTextPayload,
    LevelPayload,
    MemoryDeletePayload,
    MemoryItemPayload,
    MemoryListPayload,
    PrivacyModePayload,
    PrivacyModeSetPayload,
    PrivacyModeValue,
    ReplyPayload,
    SettingsSetPayload,
    SettingsSnapshotPayload,
    StatePayload,
    ThemeModeValue,
    TranscriptPayload,
)
from rei.bridge.websocket import BridgeServer
from rei.capabilities.registry import CapabilityRegistry
from rei.capabilities.spec import DataClass
from rei.confirm.broker import ConfirmationBroker
from rei.confirm.voice import VoiceConfirmer
from rei.core.cancellation import CancelToken
from rei.core.orchestrator import Orchestrator
from rei.intents.schemas import IntentProposal
from rei.policy.context import PolicyContext
from rei.policy.schemas import Origin, PrivacyMode

logger = logging.getLogger(__name__)

_PRIVACY_LABELS: dict[PrivacyMode, tuple[PrivacyModeValue, str]] = {
    PrivacyMode.LOCAL_ONLY: ("local_only", "Local Only"),
    PrivacyMode.LOCAL_PLUS_WEB: ("local_plus_web", "Local + Connectors"),
    PrivacyMode.CLOUD_ASSISTED: ("cloud_assisted", "Cloud Assisted"),
}
_LABEL_TO_MODE: dict[str, PrivacyMode] = {
    "local_only": PrivacyMode.LOCAL_ONLY,
    "local_plus_web": PrivacyMode.LOCAL_PLUS_WEB,
    "cloud_assisted": PrivacyMode.CLOUD_ASSISTED,
}


class BridgeConfirmationUI:
    """Headless confirmation UI client backed by BridgeServer (`confirm.request` / `confirm.response`)."""

    def __init__(
        self,
        send_fn: Callable[[Envelope], bool],
        *,
        confirmer: VoiceConfirmer | None = None,
        say: Callable[[str], Awaitable[None]] | None = None,
        describe: Callable[[IntentProposal], str] = lambda i: i.capability,
        mic_active: Callable[[], bool] = lambda: False,
        on_listen: Callable[[bool], None] = lambda listening: None,
        registry: CapabilityRegistry | None = None,
        voice_window_s: float = 10.0,
        click_window_s: float = 30.0,
    ) -> None:
        self._send = send_fn
        self.confirmer = confirmer
        self.say = say
        self.describe = describe
        self.mic_active = mic_active
        self.on_listen = on_listen
        self.registry = registry
        self.voice_window_s = voice_window_s
        self.click_window_s = click_window_s
        self.pending_confirmations: dict[str, asyncio.Future[bool]] = {}

    def resolve(self, intent_id: str, approved: bool) -> bool:
        fut = self.pending_confirmations.get(intent_id)
        if fut is not None and not fut.done():
            fut.set_result(approved)
            return True
        return False

    def deny_all(self) -> None:
        for intent_id in list(self.pending_confirmations):
            self.resolve(intent_id, False)

    async def prompt_voice_or_click(self, intent: IntentProposal) -> bool:
        return await self._request(intent, mode="voice_or_click", strict=False, review=False)

    async def prompt_click(self, intent: IntentProposal) -> bool:
        return await self._request(intent, mode="click", strict=True, review=False)

    async def prompt_click_with_review(self, intent: IntentProposal) -> bool:
        return await self._request(intent, mode="click_with_review", strict=True, review=True)

    async def _request(
        self,
        intent: IntentProposal,
        *,
        mode: ConfirmMode,
        strict: bool,
        review: bool,
    ) -> bool:
        intent_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        click_fut: asyncio.Future[bool] = loop.create_future()
        self.pending_confirmations[intent_id] = click_fut

        summary = self.describe(intent)
        if review:
            summary = f"{summary} (External content involved: {intent.args})"

        tier = "R2"
        if self.registry is not None:
            try:
                tier = self.registry.get_spec(intent.capability).tier.value
            except Exception:
                logger.debug("Falling back to default tier for %s", intent.capability, exc_info=True)

        voice = self.confirmer is not None and self.mic_active()
        timeout_s = self.voice_window_s if voice else self.click_window_s
        hint = ('Say "confirm" or "no".' if strict else 'Say "yes" or "no".') if voice else None

        self._send(
            Envelope.build(
                "confirm.request",
                ConfirmRequestPayload(
                    id=intent_id,
                    capability=intent.capability,
                    tier=tier,
                    args_summary=summary,
                    mode=mode,
                    timeout_s=timeout_s,
                    strict=strict,
                    hint=hint,
                ),
            )
        )

        voice_fut: asyncio.Future[bool] | None = None
        try:
            if self.say is not None:
                question = f"{summary}. {'Say confirm to go ahead, or no.' if strict else 'Should I? Say yes or no.'}"
                speak_fut: asyncio.Future[Any] = asyncio.ensure_future(self.say(question))
                await asyncio.wait([speak_fut, click_fut], return_when=asyncio.FIRST_COMPLETED)
                if click_fut.done():
                    speak_fut.cancel()
                    return bool(click_fut.result())

            if voice and self.confirmer is not None:
                voice_fut = self.confirmer.expect(strict)
                self.on_listen(True)

            waiters: list[asyncio.Future[bool]] = [click_fut] + ([voice_fut] if voice_fut else [])
            done, _ = await asyncio.wait(waiters, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED)
            for fut in done:
                if not fut.cancelled():
                    return bool(fut.result())
            return False
        finally:
            if voice_fut is not None and self.confirmer is not None:
                self.confirmer.cancel()
                self.on_listen(False)
            self.pending_confirmations.pop(intent_id, None)


class BridgeCoreRuntime:
    """Headless bridge runtime handling UI->Python messages and streaming Python->UI updates."""

    def __init__(
        self,
        server: BridgeServer,
        *,
        orchestrator: Orchestrator | None = None,
        registry: CapabilityRegistry | None = None,
        store: Any = None,
        connectors: Any = None,
        egress_gate: Any = None,
        speaker: Any = None,
        confirmer: VoiceConfirmer | None = None,
        confirm_ui: BridgeConfirmationUI | None = None,
        policy_config: dict[str, Any] | None = None,
        on_ptt_start: Callable[[], Awaitable[None]] | None = None,
        on_ptt_stop: Callable[[], Awaitable[None]] | None = None,
        stt_backend: str = "faster-whisper (base)",
        tts_backend: str = "kokoro-onnx",
        llm_backend: str = "llama.cpp + NIM",
        session_auth: Any = None,
        start_locked: bool | None = None,
        display_name: str = "Prosun",
        audit: Any = None,
        barge_in_enabled: bool = False,
        tts: Any = None,
        local_model: Any = None,
        prompt_builder: Any = None,
        voice_loop: Any = None,
        voice_starter: Callable[[], Awaitable[None]] | None = None,
        music_player: Any = None,
    ) -> None:
        self.server = server
        self.orchestrator = orchestrator
        self.registry = registry
        self.store = store
        self.connectors = connectors
        self.egress_gate = egress_gate
        self.speaker = speaker
        self.confirmer = confirmer
        self.confirm_ui = confirm_ui
        self.policy_config = policy_config or {}
        self.on_ptt_start = on_ptt_start
        self.on_ptt_stop = on_ptt_stop
        self.stt_backend = stt_backend
        self.tts_backend = tts_backend
        self.llm_backend = llm_backend
        self.session_auth = session_auth
        self.locked = bool(start_locked) if start_locked is not None else (session_auth is not None)
        self.display_name = (display_name or "Prosun").strip() or "Prosun"
        self.audit = audit
        self.barge_in_enabled = bool(barge_in_enabled)
        self._tts = tts if tts is not None else getattr(speaker, "tts", None)
        self._local_model = local_model
        self._prompt_builder = prompt_builder
        self.voice_loop = voice_loop
        self._voice_starter = voice_starter
        self._music_player = music_player
        self._voice_task: asyncio.Task[None] | None = None
        self._audit_subscribed = False
        self._audit_listener: Callable[[dict[str, Any]], None] | None = None

        self._startup = {"planner": "pending", "speaker": "pending", "mic": "pending"}
        self._greeted = False
        self._greeting_task: asyncio.Task[None] | None = None
        self.voice_options: list[str] = []
        self.voice_choice = ""
        self._voice_ready_event = asyncio.Event()
        self._voice_error = ""
        self._voice_factory: Callable[[str], Any] | None = None
        self._voice_file: Path | None = None
        self._sidecar: Any = None
        self._voice_lock = asyncio.Lock()
        self._ui_attached = False
        self._mic_muted = False
        self.mic_active = False
        self.theme_mode: ThemeModeValue = "dark"
        self.state: BridgeStateValue = "locked" if self.locked else "idle"
        self._mic_rms = 0.0
        self._tts_rms = 0.0
        self._last_level_ts = 0.0
        self._turn_lock = asyncio.Lock()
        self._playback: asyncio.Task[None] | None = None
        self._turn_sequence = 0
        self._dialogue_in_progress = False
        self._dialogue_history: list[dict[str, str]] = []
        self._active_turns = 0
        self._current_token: CancelToken | None = None
        self._current_task: asyncio.Task[None] | None = None
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None

        self.server.on_connect = self._on_client_connect
        self.server.on_message = self._on_client_message
        self._subscribe_audit()
        self._sync_barge_in()

    def _sync_barge_in(self) -> None:
        set_barge_in = getattr(self.speaker, "set_barge_in_enabled", None)
        if callable(set_barge_in):
            set_barge_in(self.barge_in_enabled)
        if self.voice_loop is not None and hasattr(self.voice_loop, "barge_in_enabled"):
            self.voice_loop.barge_in_enabled = self.barge_in_enabled

    def _subscribe_audit(self) -> None:
        subscribe = getattr(self.audit, "subscribe", None)
        if not callable(subscribe):
            return

        def _on_record(record: dict[str, Any]) -> None:
            loop = self._loop
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self.emit_activity_record, record)
            else:
                self.emit_activity_record(record)

        self._audit_listener = _on_record
        subscribe(_on_record)
        self._audit_subscribed = True

    def _spawn(self, coro: Awaitable[None]) -> asyncio.Task[None]:
        task = asyncio.ensure_future(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    def _privacy_mode(self) -> PrivacyMode:
        if self.egress_gate is not None:
            mode = getattr(self.egress_gate, "current_mode", None)
            if isinstance(mode, PrivacyMode):
                return mode
        raw = str(self.policy_config.get("defaults", {}).get("privacy_mode", "local_only")).lower()
        return _LABEL_TO_MODE.get(raw, PrivacyMode.LOCAL_ONLY)

    def emit_state(self, state: BridgeStateValue, status: str | None = None) -> None:
        self.state = state
        self.server.send(Envelope.build("state", StatePayload(state=state, status=status)))

    def emit_rest_state(self) -> None:
        if self.locked:
            self.emit_state("locked")
            return
        self.emit_state("listening" if self.mic_active else "idle")

    def emit_level(self, *, mic_rms: float | None = None, tts_rms: float | None = None, force: bool = False) -> None:
        if mic_rms is not None:
            self._mic_rms = max(0.0, min(1.0, float(mic_rms)))
        if tts_rms is not None:
            self._tts_rms = max(0.0, min(1.0, float(tts_rms)))
        now = time.monotonic()
        if not force and (now - self._last_level_ts) < (1.0 / 30.0):
            return
        self._last_level_ts = now
        self.server.send(Envelope.build("level", LevelPayload(mic_rms=self._mic_rms, tts_rms=self._tts_rms)))

    def emit_transcript(self, kind: str, text: str, utterance_id: str | None = None) -> None:
        tk: Any = "final" if kind == "final" else "partial"
        self.server.send(Envelope.build("transcript", TranscriptPayload(kind=tk, text=text, utterance_id=utterance_id)))

    def emit_reply(self, text: str, turn_id: str | None = None, presentation: dict[str, Any] | None = None) -> None:
        self.server.send(Envelope.build("reply", ReplyPayload(text=text, turn_id=turn_id, presentation=presentation)))

    def emit_error(self, code: str, user_message: str) -> None:
        self.server.send(Envelope.build("error", ErrorPayload(code=code, user_message=user_message)))

    def emit_memory_list(self) -> None:
        items: list[MemoryItemPayload] = []
        if self.store is not None:
            for mem in self.store.list_all():
                content = mem.get("content")
                if isinstance(content, dict):
                    display = "  ·  ".join(f"{str(k).replace('_', ' ').capitalize()}: {v}" for k, v in content.items())
                elif isinstance(content, list):
                    display = ", ".join(str(v) for v in content)
                else:
                    display = str(content)
                items.append(
                    MemoryItemPayload(
                        id=str(mem["id"]),
                        content=content,
                        display=display,
                        kind=str(mem.get("kind", "")),
                        data_class=str(mem.get("data_class", "C0")),
                        created_at=int(mem.get("created_at", 0)),
                        tainted=bool(mem.get("tainted", False)),
                    )
                )
        self.server.send(Envelope.build("memory.list", MemoryListPayload(items=items)))

    def emit_capabilities_list(self) -> None:
        items: list[CapabilityItemPayload] = []
        if self.registry is not None:
            for spec in self.registry.get_all_specs():
                items.append(
                    CapabilityItemPayload(
                        id=spec.id,
                        version=spec.version,
                        summary=spec.summary,
                        tier=spec.tier.value,
                        network=spec.network,
                        reversible=spec.reversible,
                        modes=[m.value.lower() for m in spec.modes],
                    )
                )
        self.server.send(Envelope.build("capabilities.list", CapabilitiesListPayload(items=items)))

    def emit_connectors_list(self) -> None:
        items: list[ConnectorItemPayload] = []
        if self.connectors is not None:
            for c in self.connectors.connectors.values():
                items.append(
                    ConnectorItemPayload(
                        id=c.id,
                        name=c.name,
                        description=c.description,
                        connected=bool(c.state.connected),
                        detail=c.state.detail,
                        error=c.state.error,
                        fields=[
                            {
                                "key": f.key,
                                "label": f.label,
                                "placeholder": f.placeholder,
                                "secret": f.secret,
                                "optional": f.optional,
                            }
                            for f in c.fields
                        ],
                        note=c.note,
                    )
                )
        self.server.send(Envelope.build("connectors.list", ConnectorsListPayload(items=items)))

    def _current_tts_backend(self) -> str:
        tts = self._tts if self._tts is not None else getattr(self.speaker, "tts", None)
        active = getattr(tts, "active_backend", None)
        return str(active) if active else self.tts_backend

    def _set_stage(self, stage: str, value: str) -> None:
        if self._startup[stage] == value:
            return
        self._startup[stage] = value
        if self._ui_attached and not self.locked:
            self.emit_settings_snapshot()

    def _startup_status(self) -> str:
        stages = self._startup
        if stages["planner"] == "failed":
            return "Language model unavailable. Local commands still work."
        if stages["planner"] == "pending":
            return "Warming up the language model…"
        if self._mic_muted:
            return "Microphone muted."
        if stages["mic"] == "failed":
            return "Typing ready. Microphone unavailable."
        if stages["speaker"] == "failed":
            return f"{self.voice_choice or 'Voice output'} unavailable. Retry in Voice settings."
        if stages["mic"] == "pending":
            return "Preparing speech recognition…"
        if stages["speaker"] == "pending":
            return f"Listening · Preparing {self.voice_choice or 'voice output'}…"
        return "Systems online. Ready when you are."

    def emit_settings_snapshot(self) -> None:
        mode = self._privacy_mode()
        mode_val, _ = _PRIVACY_LABELS[mode]
        user_name = ""
        needs_setup = False
        if self.store is not None:
            profile = self.store.read("user_profile")
            if not profile:
                needs_setup = True
            elif isinstance(profile, dict):
                user_name = str(profile.get("name", "")).strip().split(" ")[0]
        online = all(value == "ready" for value in self._startup.values()) and not self._mic_muted
        if online and not self.locked and self.server.has_client and not needs_setup and not self._greeted:
            if (self.speaker is not None and not self._active_turns
                    and (self._playback is None or self._playback.done() or self._playback is asyncio.current_task())
                    and (self._greeting_task is None or self._greeting_task.done())):
                self._greeting_task = self._spawn(self._speak_ready_greeting())
        self.server.send(
            Envelope.build(
                "settings.snapshot",
                SettingsSnapshotPayload(
                    privacy_mode=mode_val,
                    user_name=user_name,
                    display_name=self.display_name,
                    needs_setup=needs_setup,
                    startup_status=self._startup_status(),
                    startup_ready=online,
                    typing_ready=self._startup["planner"] != "pending",
                    voice_ready=self._startup["speaker"] == "ready",
                    voice_options=self.voice_options,
                    voice_choice=self.voice_choice,
                    voice_error=self._voice_error,
                    mic_muted=self._mic_muted,
                    mic_failed=self._startup["mic"] == "failed",
                    mic_active=self.mic_active,
                    stt_backend=self.stt_backend,
                    tts_backend=self._current_tts_backend(),
                    llm_backend=self.llm_backend,
                    theme_mode=self.theme_mode,
                    barge_in_enabled=self.barge_in_enabled,
                ),
            )
        )

    def emit_privacy_mode(self) -> None:
        mode_val, label = _PRIVACY_LABELS[self._privacy_mode()]
        self.server.send(Envelope.build("privacy_mode", PrivacyModePayload(mode=mode_val, label=label)))

    def _parse_ts(self, raw_ts: Any) -> float:
        if isinstance(raw_ts, (int, float)):
            return float(raw_ts)
        if isinstance(raw_ts, str):
            try:
                return datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass
        return time.time()

    def emit_activity_record(self, record: dict[str, Any]) -> None:
        to_activity = getattr(self.audit, "to_activity", None)
        data = to_activity(record) if callable(to_activity) else record
        if not isinstance(data, dict):
            return
        raw_details = data.get("details")
        details: dict[str, Any] = dict(raw_details) if isinstance(raw_details, dict) else dict(data)
        payload = ActivityPayload(
            id=str(data.get("id") or uuid.uuid4()),
            ts=self._parse_ts(data.get("ts")),
            stage=str(data.get("stage") or data.get("event") or "unknown"),
            capability=data.get("capability"),
            status=data.get("status") or data.get("verdict"),
            summary=data.get("summary"),
            details=details,
        )
        self.server.send(Envelope.build("activity", payload))

    def _emit_initial_snapshots(self) -> None:
        self.emit_privacy_mode()
        self.emit_settings_snapshot()
        self.emit_capabilities_list()
        self.emit_connectors_list()
        self.emit_memory_list()
        read_recent = getattr(self.audit, "read_recent", None)
        if callable(read_recent):
            try:
                for rec in read_recent(limit=50):
                    if isinstance(rec, dict):
                        self.emit_activity_record(rec)
            except Exception:
                logger.debug("Failed to replay recent audit records", exc_info=True)
        self.emit_rest_state()

    async def _on_client_connect(self) -> None:
        self._ui_attached = True
        if self._loop is None:
            self._loop = asyncio.get_running_loop()
        if self.locked:
            self.emit_state("locked", "Authentication required")
            auth_payload = AuthStatePayload(authenticated=False, reason="Session locked")
            self.server.send(Envelope.build("auth.state", auth_payload))
            return
        self._emit_initial_snapshots()
        self.ensure_voice_started()

    async def _on_client_message(self, env: Envelope) -> None:
        if self.locked:
            if env.type == "auth.request":
                ar = AuthRequestPayload.model_validate(env.payload)
                if ar.action == "unlock":
                    await self._handle_unlock()
                    return
            self.emit_error("SESSION_LOCKED", "Session is locked. Authenticate to continue.")
            return

        if env.type == "input.text":
            msg = InputTextPayload.model_validate(env.payload)
            await self.handle_input_text(msg.text)
        elif env.type == "ptt.start":
            if self.on_ptt_start is not None:
                await self.on_ptt_start()
            if not self._mic_muted:
                self.emit_state("listening")
        elif env.type == "ptt.stop":
            had_voice = self.voice_loop is not None
            if self.on_ptt_stop is not None:
                await self.on_ptt_stop()
            if had_voice:
                if self._active_turns == 0:
                    self.emit_rest_state()
            else:
                self.emit_state("thinking")
        elif env.type == "interrupt":
            self.interrupt()
        elif env.type == "confirm.response":
            resp = ConfirmResponsePayload.model_validate(env.payload)
            if self.confirm_ui is not None:
                self.confirm_ui.resolve(resp.id, resp.approved)
        elif env.type == "privacy_mode.set":
            pm = PrivacyModeSetPayload.model_validate(env.payload)
            new_mode = _LABEL_TO_MODE[pm.mode]
            if self.egress_gate is not None:
                self.egress_gate.current_mode = new_mode
            self.emit_privacy_mode()
            self.emit_settings_snapshot()
        elif env.type == "memory.delete":
            md = MemoryDeletePayload.model_validate(env.payload)
            self._delete_memory(md.id)
            self.emit_memory_list()
        elif env.type == "settings.set":
            ss = SettingsSetPayload.model_validate(env.payload)
            if isinstance(ss.settings.get("mic_muted"), bool):
                await self._set_mic_muted(ss.settings["mic_muted"])
            choice = ss.settings.get("voice_choice")
            if isinstance(choice, str) and choice in self.voice_options:
                self._spawn(self._prepare_voice(choice))
            elif ss.settings.get("voice_preview") is True and self._startup["speaker"] == "ready":
                self._spawn(self._preview_voice())
            self._apply_settings(ss.settings)
            self.emit_settings_snapshot()
        elif env.type == "auth.request":
            ar = AuthRequestPayload.model_validate(env.payload)
            await self._handle_auth_request(ar)

    def _delete_memory(self, memory_id: str) -> None:
        if self.store is None:
            return
        if hasattr(self.store, "delete"):
            self.store.delete(memory_id)
        elif hasattr(self.store, "conn"):
            with self.store.conn:
                self.store.conn.execute(
                    "UPDATE memory SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                    (int(time.time()), memory_id),
                )

    async def _set_mic_muted(self, muted: bool) -> None:
        self._mic_muted = muted
        if muted:
            if self.voice_loop is not None:
                self.voice_loop.stop()
            task = self._voice_task
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            self.voice_loop = None
            self.mic_active = False
            self._set_stage("mic", "pending")
        else:
            self.ensure_voice_started()
        if not self._active_turns:
            self.emit_rest_state()

    def _apply_settings(self, updates: dict[str, Any]) -> None:
        theme = updates.get("theme_mode")
        if theme in ("dark", "light", "system"):
            self.theme_mode = theme
        display_name = updates.get("display_name")
        if isinstance(display_name, str) and display_name.strip():
            self.display_name = display_name.strip()
        barge_in = updates.get("barge_in_enabled")
        if isinstance(barge_in, bool):
            self.barge_in_enabled = barge_in
            self._sync_barge_in()
        onboarding = updates.get("onboarding")
        if isinstance(onboarding, dict) and self.store is not None:
            name = str(onboarding.get("name", "")).strip()
            purpose = str(onboarding.get("purpose", "")).strip()
            if name and purpose:
                ctx = PolicyContext(
                    session_id="setup",
                    turn_id="setup-1",
                    origin=Origin.SYSTEM,
                    privacy_mode=PrivacyMode.LOCAL_ONLY,
                    taint=frozenset(),
                    settings={},
                    recent=None,
                )
                self.store.write(
                    memory_id="user_profile",
                    content={"name": name, "purpose": purpose},
                    kind="UserProfile",
                    data_class=DataClass.C0,
                    created_at=int(time.time()),
                    ctx=ctx,
                )

    async def _speak_ready_greeting(self) -> None:
        if self.speaker is None or self._active_turns:
            return
        try:
            def started() -> None:
                self._greeted = True
                self.emit_state("speaking")
            res = self.speaker.say("Systems online. Ready when you are.", on_start=started)
            if inspect.isawaitable(res):
                await res
        except Exception:
            logger.debug("Unlock greeting speech failed", exc_info=True)
        finally:
            if not self._active_turns:
                self.emit_rest_state()

    async def _handle_unlock(self) -> None:
        if not self.locked:
            self.server.send(Envelope.build("auth.state", AuthStatePayload(authenticated=True)))
            self.emit_rest_state()
            return
        if self.session_auth is None:
            reason = "Windows Hello verifier is unavailable"
            self.server.send(Envelope.build("auth.state", AuthStatePayload(authenticated=False, reason=reason)))
            self.emit_error("AUTH_UNAVAILABLE", "Windows Hello authentication is unavailable.")
            self.emit_state("locked")
            return
        try:
            raw_res = self.session_auth.verify("Unlock Rei")
            res = await raw_res if inspect.isawaitable(raw_res) else raw_res
        except Exception as e:
            reason = str(e) or "Authentication failed"
            self.server.send(Envelope.build("auth.state", AuthStatePayload(authenticated=False, reason=reason)))
            self.emit_error("AUTH_FAILED", reason)
            self.emit_state("locked")
            return

        ok = bool(getattr(res, "authenticated", getattr(res, "ok", getattr(res, "verified", bool(res)))))
        reason = str(getattr(res, "reason", getattr(res, "message", "")) or "")
        if not ok:
            self.server.send(
                Envelope.build(
                    "auth.state",
                    AuthStatePayload(authenticated=False, reason=reason or "Authentication failed"),
                )
            )
            self.emit_error("AUTH_FAILED", reason or "Authentication failed.")
            self.emit_state("locked")
            return

        self.locked = False
        self.server.send(Envelope.build("auth.state", AuthStatePayload(authenticated=True)))
        self._emit_initial_snapshots()
        self.ensure_voice_started()

    async def _handle_auth_request(self, req: AuthRequestPayload) -> None:
        if req.action == "unlock":
            await self._handle_unlock()
            return
        if self.connectors is None or not req.connector_id:
            return
        if req.action == "connect":
            try:
                await asyncio.to_thread(self.connectors.connect, req.connector_id, req.params)
            except Exception as e:
                self.emit_error("CONNECTOR_AUTH_FAILED", str(e))
        elif req.action == "disconnect":
            try:
                await asyncio.to_thread(self.connectors.disconnect, req.connector_id)
            except Exception as e:
                self.emit_error("CONNECTOR_DISCONNECT_FAILED", str(e))
        self.emit_connectors_list()
        self.emit_capabilities_list()

    def ensure_voice_started(self) -> None:
        if self.locked or self._mic_muted or self._voice_starter is None:
            return
        if self._voice_task is not None and not self._voice_task.done():
            return
        self._set_stage("mic", "pending")
        self._voice_task = self._spawn(self._voice_starter())

    def handle_voice_utterance(self, text: str, *, during_playback: bool = False) -> None:
        from rei.voice.wake import gate_voice, strip_wake_word

        cleaned = text.strip()
        if not cleaned or self.locked or self._mic_muted:
            return
        verdict = gate_voice(
            cleaned,
            rei_talking=during_playback or bool(getattr(self.speaker, "is_speaking", False)),
            turn_active=self._active_turns > 0,
            confirm_pending=bool(self.confirmer is not None and self.confirmer.pending),
            spoken=str(getattr(self.speaker, "current_text", "") or getattr(self.speaker, "last_text", "")),
            barge_in_enabled=(
                self.barge_in_enabled or strip_wake_word(cleaned) is not None
                or getattr(self.speaker, "current_text", "") == "Systems online. Ready when you are."
            ),
        )
        if verdict == "interrupt":
            self.interrupt()
            return
        if verdict != "route":
            return
        if (
            self._music_player is not None
            and getattr(self._music_player, "active", False)
            and not getattr(self._music_player, "paused", False)
            and not (self.confirmer is not None and self.confirmer.pending)
        ):
            command = strip_wake_word(cleaned)
            if command is None:
                return
            cleaned = command
        if self.confirmer is not None and self.confirmer.pending:
            if self.confirmer.offer(cleaned):
                self.emit_transcript("final", cleaned)
            return
        self.emit_transcript("final", cleaned)
        self._stop_dialogue()
        self._spawn(self.run_turn(cleaned, Origin.USER_VOICE))

    async def handle_input_text(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        if self.confirmer is not None and self.confirmer.pending:
            if self.confirmer.offer(cleaned):
                self.emit_transcript("final", cleaned)
            return
        self._stop_dialogue()
        self._spawn(self.run_turn(cleaned, Origin.USER_TYPED))

    def _stop_dialogue(self) -> None:
        # Only a tool-free generation can be superseded without changing action ordering.
        if self._dialogue_in_progress and self._current_token and self._current_task:
            self._current_token.cancel()
            self._current_task.cancel()

    def _stop_playback(self) -> None:
        if self.speaker is not None:
            self.speaker.stop()
        if self._playback is not None and not self._playback.done():
            self._playback.cancel()

    def interrupt(self) -> None:
        self._turn_sequence += 1
        self._stop_playback()
        token, task = self._current_token, self._current_task
        if token is not None and not token.is_cancelled:
            token.cancel()
        if self.confirm_ui is not None:
            self.confirm_ui.deny_all()
        if self.confirmer is not None:
            self.confirmer.cancel()
        if task is not None and not task.done():
            task.cancel()
        self.emit_reply("Stopped.")
        self.emit_rest_state()

    async def run_turn(self, text: str, origin: Origin, *, allow_actions: bool = True) -> None:
        if self.orchestrator is None:
            self.emit_error("NO_ORCHESTRATOR", "Core orchestrator is not initialized.")
            return
        self._turn_sequence += 1
        sequence = self._turn_sequence
        self._stop_playback()
        self._active_turns += 1
        token = CancelToken()
        turn_id = f"turn-{secrets.token_hex(4)}"
        try:
            async with self._turn_lock:
                self._current_token = token
                self._current_task = asyncio.current_task()
                self.emit_state("thinking")
                ctx = PolicyContext(
                    session_id="voice-session" if origin == Origin.USER_VOICE else "ui-session",
                    turn_id=turn_id,
                    origin=origin,
                    privacy_mode=self._privacy_mode(),
                    taint=frozenset(),
                    settings={},
                    recent=None,
                )
                first_phrase = ""
                first_audio: asyncio.Task[None] | None = None

                def display_partial(part: str) -> None:
                    nonlocal first_phrase, first_audio
                    if self._current_token is not token or token.is_cancelled or sequence != self._turn_sequence:
                        return
                    if not part.strip():
                        return
                    self.emit_reply(part, turn_id=turn_id)
                    if self.speaker is not None and first_audio is None and self._startup["speaker"] == "ready":
                        sentence = re.match(r"^(.{5,}?[.!?])(?:\s|$)", part, re.S)
                        if sentence:
                            first_phrase = sentence[1]
                            first_audio = self._spawn(self.speaker.say(
                                first_phrase, on_start=lambda: self.emit_state("speaking"),
                            ))
                            self._playback = first_audio

                if isinstance(self.orchestrator, Orchestrator) and self.orchestrator.can_stream_dialogue(text, ctx):
                    self._dialogue_in_progress = True
                    result = await self.orchestrator.process_turn(
                        text, ctx, token, allow_actions=allow_actions, on_dialogue=display_partial,
                        history=self._dialogue_history,
                    )
                    if result.success and not token.is_cancelled:
                        self._dialogue_history = [
                            *self._dialogue_history[-4:],
                            {"role": "user", "content": text[:600]},
                            {"role": "assistant", "content": result.reply[:1000]},
                        ]
                else:
                    result = await self.orchestrator.process_turn(text, ctx, token, allow_actions=allow_actions)
                    self._dialogue_history = []
                if token.is_cancelled:
                    return
                if not self._audit_subscribed:
                    for event in result.audit_events:
                        self.emit_activity_record(event)
                self.emit_reply(result.reply, turn_id=turn_id, presentation=getattr(result, "presentation", None))
                if self.speaker is not None and sequence == self._turn_sequence:
                    async def finish_playback() -> None:
                        try:
                            if self.voice_choice and self._startup["speaker"] == "pending":
                                await self._voice_ready_event.wait()
                            if self.voice_choice and self._startup["speaker"] != "ready":
                                return
                            if first_audio is not None:
                                await first_audio
                            remainder = result.reply.removeprefix(first_phrase).strip()
                            if remainder and sequence == self._turn_sequence:
                                welcome = (
                                    not self._greeted and self.voice_choice
                                    and self._startup_status() == "Systems online. Ready when you are."
                                    and text.strip(" .!?").casefold() in {"hi", "hello", "hello rei", "hey rei"}
                                )
                                if welcome:
                                    remainder = "Systems online. " + remainder
                                def playback_started() -> None:
                                    if welcome:
                                        self._greeted = True
                                    self.emit_state("speaking")
                                speech = self.speaker.say(remainder, on_start=playback_started)
                                if inspect.isawaitable(speech):
                                    await speech
                        finally:
                            if sequence == self._turn_sequence and not self._active_turns:
                                self.emit_rest_state()
                                if not self._greeted:
                                    self.emit_settings_snapshot()
                    self._playback = self._spawn(finish_playback())
        except asyncio.CancelledError:
            if not token.is_cancelled:
                raise
        except Exception as e:
            logger.exception("Turn failed: %s", e)
            self.emit_error("TURN_FAILED", "Sorry, something went wrong while handling that.")
        finally:
            if self._current_token is token:
                self._dialogue_in_progress = False
                self._current_token = None
                self._current_task = None
            self._active_turns -= 1
            if not self._active_turns and (self._playback is None or self._playback.done()):
                self.emit_rest_state()

    def start_warmup(self) -> None:
        self._spawn(self.warmup())

    async def warmup(self) -> None:
        """Warm local planner KV prefix cache and TTS sidecar/ack cache at launch."""
        async def _warm_local() -> None:
            if self._local_model is None or not callable(getattr(self._local_model, "warmup", None)):
                self._set_stage("planner", "failed")
                return
            try:
                specs = self.registry.get_all_specs() if self.registry is not None else []
                pb = self._prompt_builder
                prefix_fn = getattr(pb, "build_system_prefix", None)
                schema_fn = getattr(pb, "planner_schema", None)
                sys_prefix = prefix_fn(specs) if callable(prefix_fn) else ""
                schema = schema_fn(specs) if callable(schema_fn) else None
                warmup_fn = self._local_model.warmup
                if inspect.iscoroutinefunction(warmup_fn):
                    await warmup_fn(system=sys_prefix, schema=schema)
                else:
                    res = await asyncio.to_thread(warmup_fn, system=sys_prefix, schema=schema)
                    if inspect.isawaitable(res):
                        await res
                self._set_stage("planner", "ready")
            except Exception:
                self._set_stage("planner", "failed")
                logger.debug("Local planner warmup skipped/failed", exc_info=True)

        saved_voice = self.voice_choice if self.voice_choice != "Qwen · Serena" else None
        await asyncio.gather(_warm_local(), self._prepare_voice(saved_voice))
        if not self.locked:
            self.ensure_voice_started()

    async def _preview_voice(self) -> None:
        if self.speaker is not None:
            try:
                await self.speaker.say("This is Rei. Ready when you are.", on_start=lambda: self.emit_state("speaking"))
            finally:
                if not self._active_turns:
                    self.emit_rest_state()

    async def _prepare_voice(self, choice: str | None = None) -> None:
        async with self._voice_lock:
            self._voice_ready_event.clear()
            self._set_stage("speaker", "pending")
            self._voice_error = ""
            try:
                if choice and self._voice_factory and self._voice_file:
                    self._stop_playback()
                    new_voice = await asyncio.to_thread(self._voice_factory, choice)
                    self._tts = self.speaker.tts = new_voice
                    self.voice_choice = choice
                    tmp = self._voice_file.with_suffix(".tmp")
                    tmp.write_text(choice, encoding="utf-8")
                    tmp.replace(self._voice_file)
                tts = self._tts
                prepare = getattr(tts, "prepare_output", None) or getattr(tts, "warmup", None)
                if prepare is None:
                    raise RuntimeError("Voice engine unavailable")
                await prepare()
                self._set_stage("speaker", "ready")
            except Exception as exc:
                self._voice_error = str(exc) or type(exc).__name__
                self._set_stage("speaker", "failed")
                logger.warning("Voice preparation failed: %s", self._voice_error)
            finally:
                self._voice_ready_event.set()

    async def shutdown(self) -> None:
        if self.voice_loop is not None and callable(getattr(self.voice_loop, "stop", None)):
            try:
                self.voice_loop.stop()
            except Exception:
                logger.debug("VoiceLoop stop failed during shutdown", exc_info=True)
        unsub = getattr(self.audit, "unsubscribe", None)
        if callable(unsub) and self._audit_listener is not None:
            try:
                unsub(self._audit_listener)
            except Exception:
                logger.debug("Failed to unsubscribe audit listener", exc_info=True)
            self._audit_listener = None
        for task in list(self._background_tasks):
            if not task.done():
                task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)
        tts = self._tts if self._tts is not None else getattr(self.speaker, "tts", None)
        if self._sidecar and getattr(tts, "sidecar", None) is not self._sidecar:
            await self._sidecar.shutdown()
        close_fn = getattr(tts, "close", None)
        if callable(close_fn):
            try:
                res = close_fn()
                if inspect.isawaitable(res):
                    await res
            except Exception:
                logger.debug("TTS close failed during shutdown", exc_info=True)


def build_headless_runtime(server: BridgeServer) -> BridgeCoreRuntime:
    """Assemble full headless Rei core dependencies without PySide6 or qasync."""
    from rei.audit.writer import AuditLogWriter
    from rei.capabilities.builtin import apps as apps_cap
    from rei.capabilities.builtin import files as files_cap
    from rei.capabilities.builtin import memory as memory_cap
    from rei.capabilities.builtin import register_builtin
    from rei.capabilities.builtin.media import set_media_controller
    from rei.capabilities.builtin.memory import set_memory_store
    from rei.config.secrets import SecretManager
    from rei.connectors import ConnectorManager
    from rei.connectors.email import EmailConnector
    from rei.connectors.music import MusicHub
    from rei.connectors.spotify import SpotifyConnector
    from rei.connectors.youtube import YouTubeConnector
    from rei.core.executor import Executor
    from rei.core.prompt_builder import PromptBuilder
    from rei.egress.gate import EgressGate
    from rei.egress.socket_guard import install_socket_guard
    from rei.egress.stream import open_audio
    from rei.host.verify import GrantVerifier
    from rei.intents.parser import IntentParser
    from rei.memory.store import MemoryStore
    from rei.models.loader import ModelLoader
    from rei.models.local_planner import LocalPlanner
    from rei.models.nim_planner import CloudAssistedPlanner
    from rei.models.router import ModelRouter
    from rei.policy.config import load_policy_config
    from rei.policy.engine import PolicyEngine
    from rei.voice.aec import EchoCanceller
    from rei.voice.player import MusicPlayer
    from rei.voice.speaker import Speaker
    from rei.voice.tts import TextToSpeech

    install_socket_guard()
    grant_key = secrets.token_bytes(32)
    registry = CapabilityRegistry()
    register_builtin(registry)

    app_data = Path(os.getenv("APPDATA", ".")) / "Rei"
    app_data.mkdir(parents=True, exist_ok=True)
    store = MemoryStore(str(app_data / "rei.db"))
    set_memory_store(store)

    audit_writer = AuditLogWriter(app_data / "audit.jsonl")

    policy_path = Path("src/rei/policy/policy.toml")
    if not policy_path.exists():
        policy_path = Path(__file__).resolve().parents[1] / "policy" / "policy.toml"
    policy_config_model = load_policy_config(str(policy_path))
    if "audit" in inspect.signature(EgressGate.__init__).parameters:
        egress_gate = EgressGate(policy_config_model, PrivacyMode.LOCAL_ONLY, audit=audit_writer)  # type: ignore[call-arg]
    else:
        egress_gate = EgressGate(policy_config_model, PrivacyMode.LOCAL_ONLY)

    set_files_gate = getattr(files_cap, "set_egress_gate", None)
    if callable(set_files_gate):
        set_files_gate(egress_gate)

    set_app_resolver = getattr(apps_cap, "set_app_resolver", None)
    if callable(set_app_resolver):
        try:
            app_index_mod = importlib.import_module("rei.system.app_index")
            index_cls = getattr(app_index_mod, "StartMenuIndex", None)
            if index_cls is not None:
                set_app_resolver(index_cls().resolve_target)
        except Exception:
            logger.debug("StartMenuIndex resolver skipped", exc_info=True)

    player = MusicPlayer(opener=lambda url, headers: open_audio(egress_gate, url, headers))
    music = MusicHub()
    connectors = ConnectorManager(
        registry,
        app_data / "connectors.json",
        [
            EmailConnector(egress_gate, SecretManager()),
            YouTubeConnector(egress_gate, music, player),
            SpotifyConnector(egress_gate, SecretManager(), music),
        ],
    )
    set_media_controller(music.control)
    egress_gate.connector_hosts = connectors.hosts
    connectors.load()

    repo_root = Path(__file__).resolve().parents[3]
    models_dir = Path("models")
    if not models_dir.exists() and (repo_root / "models").exists():
        models_dir = repo_root / "models"
    lockfile_path = Path("models.lock")
    if not lockfile_path.exists() and (repo_root / "models.lock").exists():
        lockfile_path = repo_root / "models.lock"

    from rei.tts_sidecar import CUSTOM_VOICE_SPEAKERS, TtsSidecarClient
    from rei.voice.ack_cache import AckCache

    model_loader = ModelLoader(str(lockfile_path))
    sidecar = TtsSidecarClient(models_dir=models_dir, lockfile_path=lockfile_path)
    voice_file = app_data / "voice.txt"
    voices = [f"Qwen · {name}" for name in CUSTOM_VOICE_SPEAKERS]
    # Kokoro's installed voice archive is an NPZ; reading its index needs no model load.
    import zipfile
    try:
        with zipfile.ZipFile(models_dir / "voices.bin") as archive:
            voices.extend(f"Kokoro · {Path(name).stem}" for name in archive.namelist() if name.endswith(".npy"))
    except (OSError, zipfile.BadZipFile):
        pass
    voices.append("Windows · Default")

    def make_voice(label: str) -> TextToSpeech:
        engine, name = label.split(" · ", 1)
        cache = AckCache(model_id=f"{engine}-verified-v1", speaker=name)
        if engine == "Qwen":
            return TextToSpeech(None, sidecar=sidecar, qwen_speaker=name, ack_cache=cache, strict_qwen=True)
        if engine == "Windows":
            return TextToSpeech(None)
        path = model_loader.verify_and_get_path(models_dir, "kokoro-v0_19.onnx")
        selected = TextToSpeech(path, voice=name, ack_cache=cache)
        if selected.kokoro is None:
            raise RuntimeError("Kokoro could not load")
        return selected

    try:
        saved = voice_file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        saved = ""
    tts_name = saved if saved in voices else voices[0]
    tts = make_voice(voices[0])

    aec = EchoCanceller()
    confirmer = VoiceConfirmer()

    runtime_holder: dict[str, BridgeCoreRuntime] = {}

    def on_tts_level(level: float) -> None:
        rt = runtime_holder.get("rt")
        if rt is not None:
            rt.emit_level(tts_rms=level)

    speaker = Speaker(tts, aec, on_level=on_tts_level)

    def describe(intent: IntentProposal) -> str:
        try:
            phrase = registry.get_spec(intent.capability).confirm_template.format(**intent.args)
        except Exception:
            phrase = intent.capability
        return phrase if len(phrase) <= 140 else phrase[:137] + "..."

    defaults = policy_config_model.defaults
    confirm_ui = BridgeConfirmationUI(
        server.send,
        confirmer=confirmer,
        say=lambda txt: speaker.say(txt, on_start=lambda: runtime_holder["rt"].emit_state("speaking")),
        describe=describe,
        mic_active=lambda: runtime_holder["rt"].mic_active if "rt" in runtime_holder else False,
        on_listen=lambda listening: (
            runtime_holder["rt"].emit_state("listening" if listening else "thinking")
            if "rt" in runtime_holder
            else None
        ),
        registry=registry,
        voice_window_s=float(defaults.voice_confirm_window_s),
        click_window_s=float(defaults.confirm_timeout_s),
    )

    try:
        cloud_model: Any = CloudAssistedPlanner(egress_gate)
    except Exception:
        cloud_model = None
    try:
        model_path = model_loader.verify_and_get_path(models_dir, "Llama-3.2-1B-Instruct-Q4_K_M.gguf")
        local_model: Any = LocalPlanner(model_path, n_ctx=4096)
    except Exception:
        local_model = None

    active_model = ModelRouter(cloud_model=cloud_model, local_model=local_model)
    policy_config = policy_config_model.model_dump()
    policy_engine = PolicyEngine(registry, policy_config, grant_key)
    prompt_builder = PromptBuilder(store=store)
    orchestrator = Orchestrator(
        model=active_model,
        registry=registry,
        policy_engine=policy_engine,
        parser=IntentParser(),
        prompt_builder=prompt_builder,
        confirmation_broker=ConfirmationBroker(confirm_ui),
        executor=Executor(registry, GrantVerifier(registry, grant_key)),
        audit=audit_writer,
    )

    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None

    set_mem_hook = getattr(memory_cap, "set_memory_change_hook", None)
    if callable(set_mem_hook):
        def _on_mem_change() -> None:
            rt_ref = runtime_holder.get("rt")
            if rt_ref is None:
                return
            if running_loop is not None and not running_loop.is_closed():
                running_loop.call_soon_threadsafe(rt_ref.emit_memory_list)
            else:
                rt_ref.emit_memory_list()

        set_mem_hook(_on_mem_change)

    session_auth: Any = None
    if os.getenv("REI_SKIP_SESSION_LOCK", "").lower() not in ("1", "true"):
        try:
            auth_mod = importlib.import_module("rei.system.auth")
            hello_cls = getattr(auth_mod, "WindowsHelloAuth", None)
            if hello_cls is not None:
                session_auth = hello_cls()
        except ImportError:
            session_auth = None
    start_locked = session_auth is not None or os.getenv("REI_REQUIRE_LOCK", "").lower() in ("1", "true")

    async def _start_voice_loop() -> None:
        rt_ref = runtime_holder.get("rt")
        if rt_ref is None:
            return
        if os.getenv("REI_DISABLE_VOICE", "").lower() in ("1", "true"):
            rt_ref._set_stage("mic", "failed")
            return
        try:
            from rei.voice.capture import AudioCapture
            from rei.voice.loop import VoiceLoop
            from rei.voice.stt import SpeechToText
            from rei.voice.vad import VoiceActivityDetector

            capture = AudioCapture()
            vad = VoiceActivityDetector(threshold=3)
            stt = await asyncio.to_thread(SpeechToText)
        except Exception as exc:
            logger.warning("Voice input unavailable: %s", exc)
            rt_ref.mic_active = False
            rt_ref._set_stage("mic", "failed")
            rt_ref.emit_error("VOICE_UNAVAILABLE", f"Microphone or speech recognition unavailable: {exc}")
            rt_ref.emit_rest_state()
            return

        def _busy() -> bool:
            return (rt_ref._active_turns > 0 or speaker.is_speaking
                    or bool(rt_ref.confirmer is not None and rt_ref.confirmer.pending))

        def _on_barge_in() -> None:
            speaker.barge_in()

        def on_volume(volume: float) -> None:
            if not rt_ref.mic_active:
                rt_ref.mic_active = True
                rt_ref._set_stage("mic", "ready")
                if not _busy():
                    rt_ref.emit_rest_state()
            rt_ref.emit_level(mic_rms=volume)

        voice_loop = VoiceLoop(
            capture,
            vad,
            stt,
            aec,
            on_utterance=lambda txt, during_pb: rt_ref.handle_voice_utterance(txt, during_playback=during_pb),
            on_volume=on_volume,
            on_partial=(lambda text: None if _busy() else rt_ref.emit_transcript("partial", text))
            if stt.device == "cuda" else None,
            on_transcribing=lambda: None if _busy() else rt_ref.emit_state("thinking", "Transcribing…"),
            on_discard=lambda: None if _busy() else rt_ref.emit_rest_state(),
            barge_in_enabled=rt_ref.barge_in_enabled,
            on_barge_in=_on_barge_in,
        )
        rt_ref.voice_loop = voice_loop
        rt_ref.stt_backend = f"faster-whisper ({stt.device})"
        if not rt_ref.locked:
            rt_ref.emit_settings_snapshot()
        if not _busy():
            rt_ref.emit_rest_state()
        try:
            await voice_loop.start()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Voice loop stopped: %s", exc)
            rt_ref.mic_active = False
            rt_ref._set_stage("mic", "failed")
            rt_ref.emit_error("VOICE_STOPPED", f"Voice listening stopped: {exc}")
            rt_ref.emit_rest_state()
        finally:
            await capture.stop()

    async def _on_ptt_start() -> None:
        rt_ref = runtime_holder.get("rt")
        if rt_ref is None:
            return
        rt_ref._stop_dialogue()
        if rt_ref.speaker is not None:
            rt_ref._turn_sequence += 1
            rt_ref._stop_playback()
        rt_ref.ensure_voice_started()

    async def _on_ptt_stop() -> None:
        rt_ref = runtime_holder.get("rt")
        if rt_ref is None or rt_ref.voice_loop is None:
            return
        flush_fn = getattr(rt_ref.voice_loop, "flush_utterance", None)
        if callable(flush_fn):
            res = flush_fn()
            if inspect.isawaitable(res):
                await res

    rt = BridgeCoreRuntime(
        server,
        orchestrator=orchestrator,
        registry=registry,
        store=store,
        connectors=connectors,
        egress_gate=egress_gate,
        speaker=speaker,
        confirmer=confirmer,
        confirm_ui=confirm_ui,
        policy_config=policy_config,
        on_ptt_start=_on_ptt_start,
        on_ptt_stop=_on_ptt_stop,
        tts_backend=tts_name,
        session_auth=session_auth,
        start_locked=start_locked,
        audit=audit_writer,
        barge_in_enabled=False,
        tts=tts,
        local_model=local_model,
        prompt_builder=prompt_builder,
        voice_starter=_start_voice_loop,
        music_player=player,
    )
    def on_voice_error(message: str) -> None:
        rt._voice_error = message
        rt._set_stage("speaker", "failed")
    speaker.on_error = on_voice_error
    rt.voice_options = voices
    rt.voice_choice = tts_name
    rt._voice_factory = make_voice
    rt._voice_file = voice_file
    rt._sidecar = sidecar
    runtime_holder["rt"] = rt
    return rt
