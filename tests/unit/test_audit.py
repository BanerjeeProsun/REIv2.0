import json
from pathlib import Path
from typing import Any

import pytest
from rei.audit.writer import AuditLogWriter
from rei.capabilities.builtin import register_builtin
from rei.capabilities.registry import CapabilityRegistry
from rei.confirm.broker import ConfirmationBroker, UIClientMock
from rei.core.cancellation import CancelToken
from rei.core.executor import Executor
from rei.core.orchestrator import Orchestrator
from rei.core.prompt_builder import PromptBuilder
from rei.host.verify import GrantVerifier
from rei.intents.parser import IntentParser
from rei.models.adapter import ModelAdapter
from rei.policy.context import PolicyContext
from rei.policy.engine import PolicyEngine
from rei.policy.schemas import Origin, PrivacyMode


class _ChatModel(ModelAdapter):
    async def generate(self, prompt: str, cancel_token: CancelToken, deadline_ms: int = 5000) -> str:
        return json.dumps({"reply": "Hello!", "intents": []})


def test_audit_log_writer_redacts_hashes_and_feeds_activity(tmp_path: Path) -> None:
    log_path = tmp_path / "nested" / "audit.jsonl"
    writer = AuditLogWriter(log_path)

    seen: list[dict[str, Any]] = []
    unsub = writer.subscribe(seen.append)
    writer.subscribe(lambda _rec: (_ for _ in ()).throw(RuntimeError("boom")))  # must not break writes

    writer.write_event(
        "egress_send",
        {
            "stage": "egress",
            "destination": "api.test.com",
            "purpose": "test",
            "token": "super-secret",
            "nested": ["ghp_123456"],
            "status": "sent",
        },
    )
    unsub()
    writer.write_event("decide", {"stage": "decide", "capability": "apps.open", "verdict": "ALLOW"})

    assert len(seen) == 1
    assert seen[0]["token"] == "<REDACTED>"  # noqa: S105
    assert seen[0]["nested"] == ["<REDACTED_GH_TOKEN>"]

    # Hash chain continuity across reload
    writer2 = AuditLogWriter(log_path)
    assert writer2.prev_hash == writer.prev_hash

    recent = writer2.read_recent(10)
    assert len(recent) == 2
    assert recent[0]["token"] == "<REDACTED>"  # noqa: S105

    feed = writer2.activity_feed(10)
    assert len(feed) == 2
    assert feed[0]["stage"] == "egress"
    assert feed[0]["status"] == "sent"
    assert feed[0]["summary"] == "egress: api.test.com (test)"
    assert feed[1]["capability"] == "apps.open"
    assert feed[1]["status"] == "ALLOW"


@pytest.mark.asyncio
async def test_orchestrator_writes_events_to_audit_log_writer(tmp_path: Path) -> None:
    log_path = tmp_path / "audit.jsonl"
    writer = AuditLogWriter(log_path)

    reg = CapabilityRegistry()
    register_builtin(reg)
    grant_key = b"k" * 32
    orch = Orchestrator(
        model=_ChatModel(),
        registry=reg,
        policy_engine=PolicyEngine(reg, {"version": "2026.09.1", "disabled": {"capabilities": []}}, grant_key),
        parser=IntentParser(),
        prompt_builder=PromptBuilder(),
        confirmation_broker=ConfirmationBroker(UIClientMock()),
        executor=Executor(reg, GrantVerifier(reg, grant_key)),
        audit=writer,
    )
    ctx = PolicyContext(
        session_id="s1",
        turn_id="t1",
        origin=Origin.USER_TYPED,
        privacy_mode=PrivacyMode.LOCAL_ONLY,
        taint=frozenset(),
        settings={},
        recent=None,
    )

    result = await orch.process_turn("hello", ctx, CancelToken())
    assert result.success is True
    records = writer.read_recent(10)
    stages = [r["event"] for r in records]
    assert "capture" in stages
    assert "parse" in stages
