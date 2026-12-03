"""Screenshot-to-file capability."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode
from rei.system.screenshot import save_screenshot

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_saver: Callable[[str | None, str], tuple[Path, int, int]] | None = None


def set_screenshot_saver(saver: Callable[[str | None, str], tuple[Path, int, int]] | None) -> None:
    """Override screenshot saver (for testing)."""
    global _saver
    _saver = saver


class ScreenshotArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    filename: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[\w\-. ]+$")
    region: Literal["primary", "virtual"] = "primary"


system_screenshot_spec = CapabilitySpec(
    id="system.screenshot",
    version=1,
    summary="Capture a screenshot and save it to a PNG file",
    tier=RiskTier.R2,
    args_model=ScreenshotArgs,
    reads=frozenset([DataClass.C2]),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=False,
    confirm_template="Take a screenshot ({region})",
    timeout_s=10.0,
    rate_limit=RateLimit(limit=10, period_s=60),
    modes=_ALL_MODES,
)


def system_screenshot_handler(args: ScreenshotArgs) -> dict[str, Any]:
    if _saver is not None:
        out_path, width, height = _saver(args.filename, args.region)
    else:
        out_path, width, height = save_screenshot(filename=args.filename, region=args.region)
    return {
        "status": "success",
        "path": str(out_path),
        "width": width,
        "height": height,
        "spoken": f"Saved screenshot to {out_path.name}.",
    }
