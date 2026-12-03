"""Window management capability (minimize, maximize, restore, snap)."""

from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode
from rei.system.windows import WindowAction, manage_window

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_manager: Callable[[WindowAction, str | None], dict[str, Any]] = manage_window


def set_window_manager(manager: Callable[[WindowAction, str | None], dict[str, Any]] | None) -> None:
    """Override window management backend (for testing)."""
    global _manager
    _manager = manager or manage_window


class WindowManageArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: WindowAction
    target: str | None = Field(default=None, min_length=1, max_length=120)


window_manage_spec = CapabilitySpec(
    id="window.manage",
    version=1,
    summary="Minimize, maximize, restore, or snap an application window",
    tier=RiskTier.R1,
    args_model=WindowManageArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Window {action}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=30, period_s=60),
    modes=_ALL_MODES,
)


def window_manage_handler(args: WindowManageArgs) -> dict[str, Any]:
    res = _manager(args.action, args.target)
    title = str(res.get("title", args.target or "window"))
    verb = args.action.replace("_", " ")
    return {**res, "spoken": f"Applied {verb} to {title}."}
