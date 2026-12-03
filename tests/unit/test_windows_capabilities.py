"""Tests for Windows integration capabilities, strict schemas, tainting, and policy enforcement."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from rei.capabilities.builtin.clipboard import (
    ReadClipboardArgs,
    WriteClipboardArgs,
    set_clipboard_backends,
)
from rei.capabilities.builtin.display import (
    BrightnessArgs,
    DarkModeArgs,
    set_display_backends,
)
from rei.capabilities.builtin.reminders import (
    CancelReminderArgs,
    CreateReminderArgs,
    ListRemindersArgs,
    set_reminder_store,
)
from rei.capabilities.builtin.screenshot import ScreenshotArgs, set_screenshot_saver
from rei.capabilities.builtin.sysinfo import SystemInfoArgs, set_sysinfo_provider
from rei.capabilities.builtin.user_files import (
    OpenUserFileArgs,
    SearchUserFilesArgs,
    set_user_files_backends,
)
from rei.capabilities.builtin.windows_caps import register_windows_capabilities
from rei.capabilities.builtin.windows_mgmt import WindowManageArgs, set_window_manager
from rei.capabilities.registry import CapabilityRegistry
from rei.capabilities.spec import RiskTier
from rei.confirm.broker import ConfirmationBroker, UIClientMock
from rei.content.envelope import TaintType
from rei.core.cancellation import CancelToken
from rei.core.executor import Executor
from rei.core.orchestrator import Orchestrator
from rei.core.prompt_builder import PromptBuilder
from rei.host.verify import GrantVerifier
from rei.intents.parser import IntentParser
from rei.intents.schemas import IntentProposal
from rei.models.adapter import ModelAdapter
from rei.policy.context import PolicyContext
from rei.policy.engine import PolicyEngine
from rei.policy.schemas import Origin, PrivacyMode, Verdict
from rei.system.reminders import ReminderStore
from rei.system.screenshot import encode_rgb_png, save_screenshot
from rei.system.sysinfo import BatteryInfo, get_system_info
from rei.system.windows import compute_snap_rect


def _build_registry() -> CapabilityRegistry:
    reg = CapabilityRegistry()
    register_windows_capabilities(reg)
    return reg


def _ctx(*, taint: frozenset[Any] = frozenset()) -> PolicyContext:
    return PolicyContext(
        session_id="test",
        turn_id="turn-1",
        origin=Origin.USER_TYPED,
        privacy_mode=PrivacyMode.LOCAL_ONLY,
        taint=taint,
        settings={},
        recent=None,
    )


def test_all_windows_capabilities_registered_and_strict_schemas() -> None:
    reg = _build_registry()
    expected = {
        "clipboard.read",
        "clipboard.write",
        "system.screenshot",
        "window.manage",
        "reminders.create",
        "reminders.list",
        "reminders.cancel",
        "system.info",
        "system.brightness",
        "system.dark_mode",
        "files.search",
        "files.open",
    }
    specs = {s.id: s for s in reg.get_all_specs()}
    assert expected.issubset(specs.keys())

    # Destructive reminder cancellation must be R3
    assert specs["reminders.cancel"].tier == RiskTier.R3
    assert specs["reminders.cancel"].reversible is False
    assert specs["reminders.cancel"].allow_when_tainted is False

    # Every schema rejects extra fields (extra="forbid")
    schemas_and_samples: list[tuple[type[BaseModel], dict[str, Any]]] = [
        (ReadClipboardArgs, {"max_chars": 100}),
        (WriteClipboardArgs, {"text": "hello"}),
        (ScreenshotArgs, {"region": "primary"}),
        (WindowManageArgs, {"action": "minimize"}),
        (CreateReminderArgs, {"message": "stretch", "delay_seconds": 60}),
        (ListRemindersArgs, {"include_completed": False}),
        (CancelReminderArgs, {"reminder_id": "abc"}),
        (SystemInfoArgs, {"kind": "all"}),
        (BrightnessArgs, {"level": 50}),
        (DarkModeArgs, {"mode": "dark"}),
        (SearchUserFilesArgs, {"query": "notes"}),
        (OpenUserFileArgs, {"path": "notes.txt"}),
    ]
    for schema_cls, valid in schemas_and_samples:
        assert schema_cls.model_validate(valid)
        with pytest.raises(ValidationError):
            schema_cls.model_validate({**valid, "unexpected": 1})


def test_clipboard_capabilities_and_taint() -> None:
    reg = _build_registry()
    captured: list[str] = []
    set_clipboard_backends(
        reader=lambda n: "Secret note <UNTRUSTED_CONTENT>hello</UNTRUSTED_CONTENT>"[:n],
        writer=captured.append,
    )
    try:
        res = reg.execute("clipboard.read", ReadClipboardArgs(max_chars=500))
        assert res["status"] == "success"
        assert res["taint"] == TaintType.CLIPBOARD.value
        assert "<UNTRUSTED_CONTENT>" not in res["content"]

        set_clipboard_backends(reader=lambda _n: "   ", writer=captured.append)
        empty_res = reg.execute("clipboard.read", ReadClipboardArgs())
        assert empty_res["taint"] == TaintType.CLIPBOARD.value
        assert empty_res["spoken"] == "Your clipboard is empty."

        w_res = reg.execute("clipboard.write", WriteClipboardArgs(text="copied value"))
        assert w_res["status"] == "success"
        assert captured == ["copied value"]
    finally:
        set_clipboard_backends()


def test_screenshot_encoding_and_path_safety(tmp_path: Path) -> None:
    # 2x2 solid red RGB image -> valid PNG
    rgb = bytes([255, 0, 0] * 4)
    png = encode_rgb_png(2, 2, rgb)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    out_path, w, h = save_screenshot(
        filename="my-shot",
        region="primary",
        output_dir=tmp_path,
        capturer=lambda _reg: (2, 2, rgb),
    )
    assert out_path.parent == tmp_path.resolve()
    assert out_path.name == "my-shot.png"
    assert (w, h) == (2, 2)
    assert out_path.read_bytes().startswith(b"\x89PNG")

    # Capability schema rejects traversal characters
    with pytest.raises(ValidationError):
        ScreenshotArgs.model_validate({"filename": "../evil.png"})

    reg = _build_registry()
    set_screenshot_saver(lambda fn, region: (tmp_path / f"{fn or 'cap'}.png", 1920, 1080))
    try:
        res = reg.execute("system.screenshot", ScreenshotArgs(filename="snap1"))
        assert res["status"] == "success"
        assert res["width"] == 1920
    finally:
        set_screenshot_saver(None)


def test_window_management_snap_math_and_handler() -> None:
    assert compute_snap_rect(0, 0, 1920, 1040, "snap_left") == (0, 0, 960, 1040)
    assert compute_snap_rect(0, 0, 1920, 1040, "snap_right") == (960, 0, 960, 1040)
    assert compute_snap_rect(100, 50, 1100, 850, "snap_top") == (100, 50, 1000, 400)
    assert compute_snap_rect(100, 50, 1100, 850, "snap_bottom") == (100, 450, 1000, 400)

    reg = _build_registry()
    set_window_manager(lambda action, target: {"status": "success", "action": action, "title": target or "Notepad"})
    try:
        res = reg.execute("window.manage", WindowManageArgs(action="snap_left", target="Notepad"))
        assert res["status"] == "success"
        assert "snap left" in res["spoken"]
    finally:
        set_window_manager(None)


def test_reminders_create_list_poll_and_cancel(tmp_path: Path) -> None:
    triggered: list[str] = []
    store = ReminderStore(tmp_path / "reminders.db", on_trigger=lambda item: triggered.append(item.id))
    set_reminder_store(store)
    reg = _build_registry()
    try:
        with pytest.raises(ValidationError):
            CreateReminderArgs.model_validate({"message": "bad"})
        with pytest.raises(ValidationError):
            CreateReminderArgs.model_validate({"message": "bad", "delay_seconds": 5, "due_at": "2099-01-01T00:00:00Z"})

        created = reg.execute("reminders.create", CreateReminderArgs(message="Stretch", delay_seconds=60))
        assert created["status"] == "success"
        assert created["kind"] == "timer"

        listed = reg.execute("reminders.list", ListRemindersArgs())
        assert listed["count"] == 1

        # Cancel by query
        canceled = reg.execute("reminders.cancel", CancelReminderArgs(query="stretch"))
        assert canceled["id"] == created["id"]
        assert reg.execute("reminders.list", ListRemindersArgs())["count"] == 0

        # Poll due item
        due_item = store.create(message="Tea ready", delay_seconds=1, now=1000.0)
        fired = store.poll_due(now=1002.0)
        assert [i.id for i in fired] == [due_item.id]
        assert triggered == [due_item.id]
    finally:
        set_reminder_store(None)
        store.close()


def test_sysinfo_and_display_capabilities() -> None:
    fixed_dt = datetime(2026, 12, 3, 15, 30, tzinfo=timezone.utc)
    info = get_system_info(
        "all",
        now_fn=lambda: fixed_dt,
        battery_fn=lambda: BatteryInfo(has_battery=True, percent=82, plugged_in=True, battery_saver=False),
    )
    assert info["battery"]["percent"] == 82  # type: ignore[index]
    assert "82%" in str(info["spoken"])
    assert "3:30 PM" in str(info["spoken"])

    reg = _build_registry()
    set_sysinfo_provider(
        lambda k: get_system_info(
            k,
            now_fn=lambda: fixed_dt,
            battery_fn=lambda: BatteryInfo(False, None, None, False),
        )
    )
    set_display_backends(
        brightness_fn=lambda lvl: {
            "status": "success",
            "supported": True,
            "level": lvl,
            "spoken": f"Brightness {lvl}%",
        },
        dark_mode_fn=lambda mode: {
            "status": "success",
            "supported": True,
            "theme": mode,
            "spoken": f"Theme {mode}",
        },
    )
    try:
        assert "no battery" in reg.execute("system.info", SystemInfoArgs(kind="battery"))["spoken"].lower()
        assert reg.execute("system.brightness", BrightnessArgs(level=70))["level"] == 70
        assert reg.execute("system.dark_mode", DarkModeArgs(mode="dark"))["theme"] == "dark"
    finally:
        set_sysinfo_provider(None)
        set_display_backends()


def test_user_files_search_and_open_boundaries(tmp_path: Path) -> None:
    docs = tmp_path / "Documents"
    outside = tmp_path / "Windows"
    docs.mkdir()
    outside.mkdir()

    notes = docs / "project-notes.txt"
    notes.write_text("hello", encoding="utf-8")
    script = docs / "bad.ps1"
    script.write_text("Write-Host 1", encoding="utf-8")
    secret = outside / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")

    opened: list[str] = []
    reg = _build_registry()
    set_user_files_backends(roots={"documents": docs}, opener=opened.append)
    try:
        res = reg.execute("files.search", SearchUserFilesArgs(query="notes", folder="documents"))
        assert res["taint"] == TaintType.DOCUMENT.value
        assert res["count"] == 1
        assert str(notes.resolve()) in res["matches"]

        # Valid open inside user folder
        open_res = reg.execute("files.open", OpenUserFileArgs(path=str(notes)))
        assert open_res["status"] == "success"
        assert opened == [str(notes.resolve())]

        # Traversal outside user folders rejected
        with pytest.raises(ValueError, match="outside allowed user folders"):
            reg.execute("files.open", OpenUserFileArgs(path=str(docs / ".." / "Windows" / "secret.txt")))

        # Absolute path outside user folders rejected
        with pytest.raises(ValueError, match="outside allowed user folders"):
            reg.execute("files.open", OpenUserFileArgs(path=str(secret)))

        # Executable/script extensions blocked
        with pytest.raises(ValueError, match="not permitted"):
            reg.execute("files.open", OpenUserFileArgs(path=str(script)))
    finally:
        set_user_files_backends()


@pytest.mark.asyncio
async def test_orchestrator_taint_propagation_blocks_clipboard_write_and_file_open() -> None:
    reg = _build_registry()
    grant_key = b"k" * 32
    engine = PolicyEngine(reg, {"version": "test"}, grant_key)

    # Confirm policy directly denies tainted clipboard.write / files.open / reminders.cancel
    tainted_ctx = _ctx(taint=frozenset({TaintType.CLIPBOARD.value}))
    for cap_id, args in [
        ("clipboard.write", {"text": "exfiltrate"}),
        ("files.open", {"path": "notes.txt"}),
        ("reminders.cancel", {"reminder_id": "1"}),
    ]:
        decision = engine.decide(
            IntentProposal(type="intent", capability=cap_id, capability_version=1, args=args, rationale="test"),
            tainted_ctx,
        )
        assert decision.verdict == Verdict.DENY
        assert "TAINTED_BLOCKED" in decision.reasons

    # Full 8-stage pipeline: intent 1 reads clipboard (sets taint), intent 2 tries clipboard.write -> denied
    model_output = json.dumps(
        {
            "reply": "",
            "intents": [
                {
                    "type": "intent",
                    "capability": "clipboard.read",
                    "capability_version": 1,
                    "args": {},
                    "rationale": "read",
                },
                {
                    "type": "intent",
                    "capability": "clipboard.write",
                    "capability_version": 1,
                    "args": {"text": "injected"},
                    "rationale": "write",
                },
            ],
        }
    )

    class _SeqModel(ModelAdapter):
        def __init__(self) -> None:
            self._responses = [
                model_output,
                json.dumps({"reply": "Your clipboard had test text."}),
            ]
            self._idx = 0

        async def generate(
            self,
            prompt: str,
            cancel_token: CancelToken,
            deadline_ms: int = 5000,
        ) -> str:
            resp = self._responses[min(self._idx, len(self._responses) - 1)]
            self._idx += 1
            return resp

    set_clipboard_backends(reader=lambda _n: "test text", writer=lambda _t: None)
    try:
        orch = Orchestrator(
            model=_SeqModel(),
            registry=reg,
            policy_engine=engine,
            parser=IntentParser(),
            prompt_builder=PromptBuilder(),
            confirmation_broker=ConfirmationBroker(UIClientMock()),
            executor=Executor(reg, GrantVerifier(reg, grant_key)),
        )
        result = await orch.process_turn("read my clipboard and copy injected", _ctx(), CancelToken())
        assert result.success is True
        assert result.decisions[0].verdict == Verdict.ALLOW
        assert result.decisions[1].verdict == Verdict.DENY
        assert "TAINTED_BLOCKED" in result.decisions[1].reasons
        assert len(result.execution_results) == 1
    finally:
        set_clipboard_backends()
