import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from rei.audit.writer import AuditLogWriter
from rei.capabilities.spec import DataClass
from rei.egress.gate import EgressBlockedError, EgressGate, EgressPayloadPart, EgressRequest
from rei.policy.config import (
    DefaultsConfig,
    DisabledConfig,
    EgressHostConfig,
    PolicyConfig,
    PreauthoriseConfig,
    UrlPolicyConfig,
)
from rei.policy.schemas import PrivacyMode


@pytest.fixture
def policy_config() -> PolicyConfig:
    return PolicyConfig(
        version="1",
        defaults=DefaultsConfig(confirm_timeout_s=30, voice_confirm_window_s=10, max_intents_per_turn=3),
        rate_limits={},
        preauthorise=PreauthoriseConfig(allowed=[]),
        disabled=DisabledConfig(capabilities=[]),
        url_policy=UrlPolicyConfig(schemes=[], blocked_tlds=[], blocked_hosts_file="", max_length=2000),
        egress={
            "hosts": {
                "api.test.com": EgressHostConfig(modes=["CLOUD_ASSISTED"], purpose="test"),
                "c0.test.com": EgressHostConfig(modes=["CLOUD_ASSISTED"], purpose="weather", max_class="C0"),
            }
        }
    )


@pytest.mark.asyncio
async def test_egress_gate_local_only(policy_config: PolicyConfig) -> None:
    gate = EgressGate(policy_config, PrivacyMode.LOCAL_ONLY)
    req = EgressRequest("api.test.com", "test", [], "t1")

    with pytest.raises(EgressBlockedError, match="LOCAL_ONLY"):
        await gate.send(req)


@pytest.mark.asyncio
async def test_egress_gate_c3_blocked(policy_config: PolicyConfig) -> None:
    gate = EgressGate(policy_config, PrivacyMode.CLOUD_ASSISTED)
    req = EgressRequest(
        destination="api.test.com", purpose="test",
        payload=[EgressPayloadPart(DataClass.C3, "my secret password")],
        turn_id="t1"
    )

    with pytest.raises(EgressBlockedError, match="SECRET data"):
        await gate.send(req)


@pytest.mark.asyncio
async def test_egress_gate_max_class_enforced(policy_config: PolicyConfig) -> None:
    gate = EgressGate(policy_config, PrivacyMode.CLOUD_ASSISTED)
    req = EgressRequest(
        destination="c0.test.com",
        purpose="weather",
        payload=[EgressPayloadPart(DataClass.C1, "internal note")],
        turn_id="t1",
    )
    with pytest.raises(EgressBlockedError, match="max_class"):
        await gate.send(req)


@pytest.mark.asyncio
async def test_egress_gate_send_performs_real_http_and_audits(
    policy_config: PolicyConfig,
    tmp_path: Path,
) -> None:
    audit = AuditLogWriter(tmp_path / "audit.jsonl")
    gate = EgressGate(policy_config, PrivacyMode.CLOUD_ASSISTED, audit=audit)

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def mock_client_factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    req = EgressRequest(
        destination="api.test.com",
        purpose="test",
        url="https://api.test.com/v1/query",
        payload=[EgressPayloadPart(DataClass.C0, "email bob@example.com about weather")],
        turn_id="t1",
    )

    with patch("httpx.AsyncClient", side_effect=mock_client_factory):
        res = await gate.send(req)

    assert res["status"] == "sent"
    assert res["status_code"] == 200
    assert len(captured) == 1
    assert str(captured[0].url) == "https://api.test.com/v1/query"
    sent_body = json.loads(captured[0].content.decode("utf-8"))
    assert sent_body == "email <REDACTED_EMAIL> about weather"

    records = audit.read_recent(10)
    assert len(records) == 1
    assert records[0]["event"] == "egress_send"
    assert records[0]["destination"] == "api.test.com"
    assert records[0]["status"] == "sent"


def test_egress_gate_check_host_writes_audit_without_printing(
    policy_config: PolicyConfig,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    audit = AuditLogWriter(tmp_path / "audit.jsonl")
    gate = EgressGate(policy_config, PrivacyMode.CLOUD_ASSISTED, audit=audit)
    gate.check_host("api.test.com", "planner")

    captured = capsys.readouterr()
    assert "Ledger record" not in captured.out
    records = audit.read_recent(10)
    assert len(records) == 1
    assert records[0]["event"] == "egress_connect"
    assert records[0]["destination"] == "api.test.com"
    assert records[0]["status"] == "allowed"
