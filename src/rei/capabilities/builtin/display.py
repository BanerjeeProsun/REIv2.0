"""Best-effort display brightness and Windows dark-mode toggle capabilities."""

from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode
from rei.system.display import ThemeTarget, set_display_brightness, set_windows_dark_mode

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_brightness_fn: Callable[[int], dict[str, Any]] = set_display_brightness
_dark_mode_fn: Callable[[ThemeTarget], dict[str, Any]] = set_windows_dark_mode


def set_display_backends(
    *,
    brightness_fn: Callable[[int], dict[str, Any]] | None = None,
    dark_mode_fn: Callable[[ThemeTarget], dict[str, Any]] | None = None,
) -> None:
    """Override brightness and dark-mode handlers (for testing)."""
    global _brightness_fn, _dark_mode_fn
    _brightness_fn = brightness_fn or set_display_brightness
    _dark_mode_fn = dark_mode_fn or set_windows_dark_mode


class BrightnessArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    level: int = Field(..., ge=0, le=100)


system_brightness_spec = CapabilitySpec(
    id="system.brightness",
    version=1,
    summary="Adjust display brightness (0 to 100, best effort)",
    tier=RiskTier.R1,
    args_model=BrightnessArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Set brightness to {level}%",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def system_brightness_handler(args: BrightnessArgs) -> dict[str, Any]:
    return _brightness_fn(args.level)


class DarkModeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: ThemeTarget = "toggle"


system_dark_mode_spec = CapabilitySpec(
    id="system.dark_mode",
    version=1,
    summary="Toggle or set Windows dark/light theme mode (best effort)",
    tier=RiskTier.R1,
    args_model=DarkModeArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Set Windows theme mode: {mode}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def system_dark_mode_handler(args: DarkModeArgs) -> dict[str, Any]:
    return _dark_mode_fn(args.mode)
