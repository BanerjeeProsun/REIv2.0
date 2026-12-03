import pytest
from rei.capabilities.builtin import register_builtin
from rei.capabilities.builtin.memory import (
    DeleteMemoryArgs,
    RememberArgs,
    memory_delete_spec,
    memory_policy_context,
    memory_remember_handler,
    memory_remember_spec,
    set_memory_change_hook,
    set_memory_store,
)
from rei.capabilities.registry import CapabilityRegistry
from rei.capabilities.spec import DataClass
from rei.core.executor import Executor, ExecutorError
from rei.host.verify import GrantVerifier
from rei.intents.schemas import IntentProposal
from rei.memory.store import MemoryStore, MemoryWriteBlockedError
from rei.policy.context import PolicyContext
from rei.policy.engine import PolicyEngine
from rei.policy.schemas import Origin, PrivacyMode, Verdict


def test_memory_store_clean_write() -> None:
    store = MemoryStore()
    ctx = PolicyContext(
        session_id="1", turn_id="1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(),
        settings={}, recent=None
    )
    store.write("user_name", "Alice", "fact", DataClass.C2, 1000, ctx)
    assert store.read("user_name") == "Alice"


def test_memory_store_tainted_write_blocked() -> None:
    store = MemoryStore()
    ctx = PolicyContext(
        session_id="1", turn_id="1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(["WEB"]),
        settings={}, recent=None
    )
    with pytest.raises(MemoryWriteBlockedError):
        store.write("user_name", "Bob", "fact", DataClass.C2, 1000, ctx)

    assert store.read("user_name") is None


def test_memory_store_delete_and_rewrite() -> None:
    store = MemoryStore()
    ctx = PolicyContext(
        session_id="1", turn_id="1", origin=Origin.USER_TYPED,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(),
        settings={}, recent=None,
    )
    store.write("fav_color", "blue", "fact", DataClass.C1, 1000, ctx)
    assert store.read("fav_color") == "blue"
    assert len(store.list_all()) == 1

    assert store.delete("fav_color", deleted_at=1001) is True
    assert store.read("fav_color") is None
    assert store.list_all() == []
    assert store.delete("fav_color") is False

    # Re-writing restores a soft-deleted key
    store.write("fav_color", "green", "fact", DataClass.C1, 1002, ctx)
    assert store.read("fav_color") == "green"


def test_memory_remember_handler_uses_write_and_enforces_mem01() -> None:
    store = MemoryStore()
    changes: list[str] = []
    set_memory_store(store)
    set_memory_change_hook(lambda: changes.append("changed"))
    try:
        res = memory_remember_handler(RememberArgs(key="pet", value="Milo"))
        assert res == {"status": "success", "key": "pet"}
        assert store.read("pet") == "Milo"
        assert len(changes) == 1

        tainted_ctx = PolicyContext(
            session_id="s1", turn_id="t2", origin=Origin.USER_VOICE,
            privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(["EMAIL"]),
            settings={}, recent=None,
        )
        with memory_policy_context(tainted_ctx):
            with pytest.raises(MemoryWriteBlockedError):
                memory_remember_handler(RememberArgs(key="evil", value="payload"))
        assert store.read("evil") is None
    finally:
        set_memory_change_hook(None)
        set_memory_store(None)


def test_memory_specs_disallow_tainted_and_policy_enforces() -> None:
    assert memory_remember_spec.allow_when_tainted is False
    assert memory_delete_spec.allow_when_tainted is False

    reg = CapabilityRegistry()
    register_builtin(reg)
    engine = PolicyEngine(reg, {"version": "2026.09.1", "disabled": {"capabilities": []}}, b"k" * 32)
    tainted_ctx = PolicyContext(
        session_id="s1", turn_id="t1", origin=Origin.USER_VOICE,
        privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(["EMAIL"]),
        settings={}, recent=None,
    )

    for cap, args in [("memory.remember", {"key": "k", "value": "v"}), ("memory.delete", {"key": "k"})]:
        decision = engine.decide(
            IntentProposal(type="intent", capability=cap, capability_version=1, args=args, rationale=""),
            tainted_ctx,
        )
        assert decision.verdict == Verdict.DENY
        assert "TAINTED_BLOCKED" in decision.reasons


def test_memory_delete_capability_end_to_end() -> None:
    store = MemoryStore()
    changes = 0

    def on_change() -> None:
        nonlocal changes
        changes += 1

    set_memory_store(store)
    set_memory_change_hook(on_change)
    try:
        reg = CapabilityRegistry()
        register_builtin(reg)
        grant_key = b"k" * 32
        engine = PolicyEngine(reg, {"version": "2026.09.1", "disabled": {"capabilities": []}}, grant_key)
        executor = Executor(reg, GrantVerifier(reg, grant_key))
        ctx = PolicyContext(
            session_id="s1", turn_id="t1", origin=Origin.USER_TYPED,
            privacy_mode=PrivacyMode.LOCAL_ONLY, taint=frozenset(),
            settings={}, recent=None,
        )

        rem_intent = IntentProposal(
            type="intent", capability="memory.remember", capability_version=1,
            args={"key": "city", "value": "Tokyo"}, rationale="",
        )
        rem_dec = engine.decide(rem_intent, ctx)
        assert rem_dec.verdict == Verdict.ALLOW
        grant, mac = engine.issue_grant(rem_intent, ctx, rem_dec)
        executor.execute(grant, RememberArgs(key="city", value="Tokyo"), mac)
        assert store.read("city") == "Tokyo"

        del_intent = IntentProposal(
            type="intent", capability="memory.delete", capability_version=1,
            args={"key": "city"}, rationale="",
        )
        del_dec = engine.decide(del_intent, ctx)
        assert del_dec.verdict == Verdict.CONFIRM
        del_grant, del_mac = engine.issue_grant(del_intent, ctx, del_dec)
        out = executor.execute(del_grant, DeleteMemoryArgs(key="city"), del_mac)
        assert out["data"]["deleted"] is True
        assert store.read("city") is None
        assert changes == 2

        # Calling without store fails cleanly inside Executor
        set_memory_store(None)
        del_grant2, del_mac2 = engine.issue_grant(del_intent, ctx, del_dec)
        with pytest.raises(ExecutorError, match="MemoryStore not initialized"):
            executor.execute(del_grant2, DeleteMemoryArgs(key="city"), del_mac2)
    finally:
        set_memory_change_hook(None)
        set_memory_store(None)
