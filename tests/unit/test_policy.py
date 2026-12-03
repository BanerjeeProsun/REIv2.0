import pytest
from pydantic import ValidationError
from rei.capabilities.builtin import register_builtin
from rei.capabilities.builtin.web import OpenUrlArgs
from rei.capabilities.registry import CapabilityRegistry
from rei.intents.schemas import IntentProposal
from rei.policy.config import load_policy_config
from rei.policy.context import PolicyContext
from rei.policy.engine import PolicyEngine
from rei.policy.schemas import ConfirmLevel, Origin, PrivacyMode, Verdict

@pytest.fixture
def registry() -> CapabilityRegistry:
    reg = CapabilityRegistry()
    register_builtin(reg)
    return reg

@pytest.fixture
def engine(registry: CapabilityRegistry) -> PolicyEngine:
    config = {
        "version": "2026.09.1",
        "disabled": {"capabilities": ["apps.close"]},
        "preauthorise": {"allowed": ["web.open_url"]}
    }
    return PolicyEngine(registry, config, b"secret_grant_key")

def test_policy_integrity(engine: PolicyEngine) -> None:
    ctx = PolicyContext(
        session_id="s1", turn_id="t1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(),
        settings={}, recent=None
    )
    
    # Valid R1 intent (should ALLOW)
    intent = IntentProposal(
        type="intent", capability="media.set_volume", capability_version=1,
        args={"level": 50}, rationale=""
    )
    decision = engine.decide(intent, ctx)
    assert decision.verdict == Verdict.ALLOW
    
    # Invalid args (should DENY schemas_invalid)
    intent_bad = IntentProposal(
        type="intent", capability="media.set_volume", capability_version=1,
        args={"level": 150}, rationale=""
    )
    decision_bad = engine.decide(intent_bad, ctx)
    assert decision_bad.verdict == Verdict.DENY
    assert "SCHEMA_INVALID" in decision_bad.reasons

def test_policy_kill_switches(engine: PolicyEngine) -> None:
    ctx = PolicyContext(
        session_id="s1", turn_id="t1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(),
        settings={}, recent=None
    )
    
    # disabled capability
    intent = IntentProposal(
        type="intent", capability="apps.close", capability_version=1,
        args={"app": "notepad"}, rationale=""
    )
    decision = engine.decide(intent, ctx)
    assert decision.verdict == Verdict.DENY
    assert "CAPABILITY_DISABLED" in decision.reasons

def test_policy_taint_escalation(engine: PolicyEngine) -> None:
    ctx = PolicyContext(
        session_id="s1", turn_id="t1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(["EMAIL"]),
        settings={}, recent=None
    )
    
    # R1 tainted escalates to VOICE_OR_CLICK
    intent = IntentProposal(
        type="intent", capability="media.set_volume", capability_version=1,
        args={"level": 50}, rationale=""
    )
    decision = engine.decide(intent, ctx)
    assert decision.verdict == Verdict.CONFIRM
    assert decision.confirm_level == ConfirmLevel.VOICE_OR_CLICK
    assert "TAINT_ESCALATION" in decision.reasons


def test_open_url_args_https_only() -> None:
    ok = OpenUrlArgs.model_validate({"url": "https://example.com/path"})
    assert ok.url.scheme == "https"
    with pytest.raises(ValidationError):
        OpenUrlArgs.model_validate({"url": "http://example.com/path"})


def test_policy_url_policy_enforcement(registry: CapabilityRegistry) -> None:
    config = load_policy_config("src/rei/policy/policy.toml").model_dump()
    config["url_policy"]["blocked_hosts"] = ["evil.example.com"]
    config["url_policy"]["max_length"] = 80
    url_engine = PolicyEngine(registry, config, b"k" * 32)
    ctx = PolicyContext(
        session_id="s1", turn_id="t1", origin=Origin.USER_TYPED,
        privacy_mode=PrivacyMode.LOCAL_PLUS_WEB, taint=frozenset(),
        settings={}, recent=None,
    )

    # 1. HTTP scheme blocked on files.download (and schema-rejected on web.open_url)
    d_http_dl = url_engine.decide(
        IntentProposal(
            type="intent", capability="files.download", capability_version=1,
            args={"url": "http://example.com/a.txt", "name": "a.txt"}, rationale="",
        ),
        ctx,
    )
    assert d_http_dl.verdict == Verdict.DENY
    assert "URL_SCHEME_BLOCKED" in d_http_dl.reasons

    d_http_open = url_engine.decide(
        IntentProposal(
            type="intent", capability="web.open_url", capability_version=1,
            args={"url": "http://example.com"}, rationale="",
        ),
        ctx,
    )
    assert d_http_open.verdict == Verdict.DENY
    assert "SCHEMA_INVALID" in d_http_open.reasons

    # 2. Blocked TLDs (.zip / .mov)
    for cap, args in [
        ("web.open_url", {"url": "https://archive.zip/file"}),
        ("files.download", {"url": "https://video.mov/clip.mp4", "name": "clip.mp4"}),
    ]:
        d_tld = url_engine.decide(
            IntentProposal(type="intent", capability=cap, capability_version=1, args=args, rationale=""),
            ctx,
        )
        assert d_tld.verdict == Verdict.DENY
        assert "URL_TLD_BLOCKED" in d_tld.reasons

    # 3. Blocked host and subdomain from blocklist
    for host in ("evil.example.com", "sub.evil.example.com"):
        d_host = url_engine.decide(
            IntentProposal(
                type="intent", capability="web.open_url", capability_version=1,
                args={"url": f"https://{host}/"}, rationale="",
            ),
            ctx,
        )
        assert d_host.verdict == Verdict.DENY
        assert "URL_HOST_BLOCKED" in d_host.reasons

    # 4. Max length
    d_long = url_engine.decide(
        IntentProposal(
            type="intent", capability="files.download", capability_version=1,
            args={"url": "https://example.com/" + ("a" * 100), "name": "a.txt"}, rationale="",
        ),
        ctx,
    )
    assert d_long.verdict == Verdict.DENY
    assert "URL_TOO_LONG" in d_long.reasons

    # 5. Clean HTTPS URL allowed to confirm
    d_ok_open = url_engine.decide(
        IntentProposal(
            type="intent", capability="web.open_url", capability_version=1,
            args={"url": "https://example.com/docs"}, rationale="",
        ),
        ctx,
    )
    assert d_ok_open.verdict == Verdict.CONFIRM
    assert d_ok_open.confirm_level == ConfirmLevel.VOICE_OR_CLICK

    d_ok_dl = url_engine.decide(
        IntentProposal(
            type="intent", capability="files.download", capability_version=1,
            args={"url": "https://example.com/file.txt", "name": "file.txt"}, rationale="",
        ),
        ctx,
    )
    assert d_ok_dl.verdict == Verdict.CONFIRM
    assert d_ok_dl.confirm_level == ConfirmLevel.CLICK
