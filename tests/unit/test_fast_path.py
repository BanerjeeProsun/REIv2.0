import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from rei.capabilities.builtin import register_builtin
from rei.capabilities.registry import CapabilityRegistry
from rei.confirm.broker import ConfirmationBroker, UIClientMock
from rei.core.cancellation import CancelToken
from rei.core.executor import Executor
from rei.core.orchestrator import Orchestrator
from rei.core.prompt_builder import PromptBuilder
from rei.host.verify import GrantVerifier
from rei.intents.parser import IntentParser
from rei.models.fast_path import match_fast_path, propose_fast_path_json
from rei.models.fake import FakeModel
from rei.policy.context import PolicyContext
from rei.policy.engine import PolicyEngine
from rei.policy.schemas import Origin, PrivacyMode


def _registry() -> CapabilityRegistry:
    reg = CapabilityRegistry()
    register_builtin(reg)
    return reg


@pytest.mark.parametrize(
    "utterance, expected_cap, expected_args",
    [
        # Media controls (5 actions + phrasing variants)
        ("pause", "media.control", {"action": "pause"}),
        ("pause the music", "media.control", {"action": "pause"}),
        ("stop", "media.control", {"action": "stop"}),
        ("stop the music", "media.control", {"action": "stop"}),
        ("resume", "media.control", {"action": "play"}),
        ("unpause playback", "media.control", {"action": "play"}),
        ("play", "media.control", {"action": "play"}),
        ("next song", "media.control", {"action": "next"}),
        ("skip track", "media.control", {"action": "next"}),
        ("previous song", "media.control", {"action": "prev"}),
        ("go back", "media.control", {"action": "prev"}),
        # Volume controls
        ("set volume to 50", "media.set_volume", {"level": 50}),
        ("set the volume to 80%", "media.set_volume", {"level": 80}),
        ("volume 25 percent", "media.set_volume", {"level": 25}),
        ("mute", "media.set_volume", {"level": 0}),
        ("mute the audio", "media.set_volume", {"level": 0}),
        ("max volume", "media.set_volume", {"level": 100}),
        ("half volume", "media.set_volume", {"level": 50}),
        ("low volume", "media.set_volume", {"level": 20}),
        ("high volume", "media.set_volume", {"level": 80}),
        # Apps open / close
        ("open notepad", "apps.open", {"app": "notepad"}),
        ("launch calculator", "apps.open", {"app": "calculator"}),
        ("open calc", "apps.open", {"app": "calculator"}),
        ("open browser", "apps.open", {"app": "browser"}),
        ("launch chrome", "apps.open", {"app": "browser"}),
        ("close notepad", "apps.close", {"app": "notepad"}),
        ("quit calculator", "apps.close", {"app": "calculator"}),
        ("close browser", "apps.close", {"app": "browser"}),
        # System lock / power
        ("lock", "system.lock", {}),
        ("lock the screen", "system.lock", {}),
        ("lock my computer", "system.lock", {}),
        ("shut down", "system.power", {"action": "shutdown"}),
        ("restart the computer", "system.power", {"action": "restart"}),
        # Dictation / URL / Memory
        ("type Hello, World!", "system.type_text", {"text": "Hello, World!"}),
        ("open https://example.com/docs", "web.open_url", {"url": "https://example.com/docs"}),
        ("go to example.com", "web.open_url", {"url": "https://example.com/"}),
        ("remember my favorite color is blue", "memory.remember", {"key": "favorite_color", "value": "blue"}),
    ],
)
def test_fast_path_matches_30_plus_commands_as_validated_proposals(
    utterance: str, expected_cap: str, expected_args: dict[str, Any]
) -> None:
    reg = _registry()
    raw = propose_fast_path_json(utterance, reg)
    assert raw is not None, f"Expected fast path for: {utterance!r}"
    data = json.loads(raw)
    assert data["reply"] == ""
    assert len(data["intents"]) == 1
    intent = data["intents"][0]
    assert intent["type"] == "intent"
    assert intent["capability"] == expected_cap
    assert intent["args"] == expected_args


@pytest.mark.parametrize(
    "utterance",
    [
        "",
        "hi there",
        "play lofi hip hop",
        "stop wasting my time",
        "open notepad and type hello",
        "set volume to 150",
        "what is the capital of France",
        "tell me a joke",
    ],
)
def test_fast_path_ignores_non_shortcut_and_multistep_inputs(utterance: str) -> None:
    reg = _registry()
    assert propose_fast_path_json(utterance, reg) is None


@pytest.mark.asyncio
async def test_fast_path_never_executes_directly_and_respects_policy_deny() -> None:
    """Fast path only proposes IntentProposals; R3/policy still enforces confirmation/denial."""
    class _NeverModel(FakeModel):
        async def generate(self, prompt: str, cancel_token: CancelToken, deadline_ms: int = 5000) -> str:
            raise AssertionError("LLM must not be called on fast path")

    reg = _registry()
    policy_config = {
        "version": "test",
        "defaults": {"safe_mode": True},  # safe_mode denies risky R3 actions
        "disabled": {"capabilities": []},
        "preauthorise": {"allowed": []},
    }
    import secrets
    key = secrets.token_bytes(32)
    orch = Orchestrator(
        model=_NeverModel(),
        registry=reg,
        policy_engine=PolicyEngine(reg, policy_config, key),
        parser=IntentParser(),
        prompt_builder=PromptBuilder(),
        confirmation_broker=ConfirmationBroker(UIClientMock()),
        executor=Executor(reg, GrantVerifier(reg, key)),
    )
    orch.executor.execute = MagicMock(side_effect=AssertionError("must not execute when denied"))  # type: ignore[method-assign]
    ctx = PolicyContext(
        session_id="s1",
        turn_id="t1",
        origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY,
        taint=frozenset(),
        settings={},
        recent=None,
    )
    res = await orch.process_turn("shut down computer", ctx, CancelToken())
    assert res.success
    assert res.intents[0].capability == "system.power"
    assert res.decisions[0].verdict.name == "DENY"
    orch.executor.execute.assert_not_called()
    assert match_fast_path("lock screen", reg) is not None
