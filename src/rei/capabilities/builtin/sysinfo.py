"""System info capability (battery and local time)."""

from __future__ import annotations

from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode
from rei.system.sysinfo import get_system_info

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_info_provider: Callable[[str], dict[str, Any]] = get_system_info


def set_sysinfo_provider(provider: Callable[[str], dict[str, Any]] | None) -> None:
    """Override system info provider (for testing)."""
    global _info_provider
    _info_provider = provider or get_system_info


class SystemInfoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["all", "battery", "time"] = "all"


system_info_spec = CapabilitySpec(
    id="system.info",
    version=1,
    summary="Check current battery level, charging state, and local date/time",
    tier=RiskTier.R0,
    args_model=SystemInfoArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Check system info ({kind})",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=30, period_s=60),
    modes=_ALL_MODES,
)


def system_info_handler(args: SystemInfoArgs) -> dict[str, Any]:
    return _info_provider(args.kind)
