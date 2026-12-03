import contextvars
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.context import PolicyContext
from rei.policy.schemas import Origin, PrivacyMode


class RememberArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., max_length=1000)


class DeleteMemoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: str = Field(..., min_length=1, max_length=100)


memory_remember_spec = CapabilitySpec(
    id="memory.remember",
    version=1,
    summary="Save a piece of information to long-term memory",
    tier=RiskTier.R1,
    args_model=RememberArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=False,
    confirm_template="Remember {key}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=50, period_s=60),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)

memory_delete_spec = CapabilitySpec(
    id="memory.delete",
    version=1,
    summary="Delete a saved item from long-term memory",
    tier=RiskTier.R2,
    args_model=DeleteMemoryArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=False,
    allow_when_tainted=False,
    confirm_template="Forget {key}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)

# Global store and change-notification hook injected at startup
_store: Any = None
_on_change: Callable[[], None] | None = None
_memory_ctx_var: contextvars.ContextVar[PolicyContext | None] = contextvars.ContextVar(
    "rei_memory_policy_context",
    default=None,
)


def set_memory_store(store: Any) -> None:
    global _store
    _store = store


def set_memory_change_hook(hook: Callable[[], None] | None) -> None:
    """Register a callback invoked after memory.remember or memory.delete mutates store."""
    global _on_change
    _on_change = hook


@contextmanager
def memory_policy_context(ctx: PolicyContext) -> Iterator[None]:
    """Bind a PolicyContext for memory writes occurring within this context."""
    token = _memory_ctx_var.set(ctx)
    try:
        yield
    finally:
        _memory_ctx_var.reset(token)


def _default_memory_context() -> PolicyContext:
    return PolicyContext(
        session_id="local",
        turn_id=f"mem-{int(time.time())}",
        origin=Origin.USER_TYPED,
        privacy_mode=PrivacyMode.LOCAL_ONLY,
        taint=frozenset(),
        settings={},
        recent=None,
    )


def _notify_change() -> None:
    if _on_change is not None:
        _on_change()


def memory_remember_handler(args: RememberArgs, ctx: PolicyContext | None = None) -> dict[str, str]:
    if _store is None:
        raise ValueError("MemoryStore not initialized")
    effective_ctx = ctx if ctx is not None else (_memory_ctx_var.get() or _default_memory_context())
    _store.write(
        memory_id=args.key,
        content=args.value,
        kind="fact",
        data_class=DataClass.C1,
        created_at=int(time.time()),
        ctx=effective_ctx,
    )
    _notify_change()
    return {"status": "success", "key": args.key}


def memory_delete_handler(args: DeleteMemoryArgs) -> dict[str, Any]:
    if _store is None:
        raise ValueError("MemoryStore not initialized")
    deleted = bool(_store.delete(args.key))
    _notify_change()
    return {"status": "success", "key": args.key, "deleted": deleted}
