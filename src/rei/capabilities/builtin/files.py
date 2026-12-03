import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.egress.gate import EgressGate
from rei.egress.stream import download_file
from rei.policy.schemas import PrivacyMode


class DownloadFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: HttpUrl = Field(..., max_length=2048)
    name: str = Field(..., min_length=1, max_length=255, pattern=r"^[\w\-. ]+$")


files_download_spec = CapabilitySpec(
    id="files.download",
    version=1,
    summary="Download a file",
    tier=RiskTier.R3,
    args_model=DownloadFileArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=True,
    reversible=False,
    allow_when_tainted=True,
    confirm_template="Download {url} as {name}",
    timeout_s=300.0,
    rate_limit=RateLimit(limit=10, period_s=3600),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)

# Global EgressGate reference injected at startup
_egress_gate: EgressGate | None = None


def set_egress_gate(gate: EgressGate | None) -> None:
    """Inject the shared EgressGate used for gated file downloads."""
    global _egress_gate
    _egress_gate = gate


def files_download_handler(args: DownloadFileArgs) -> dict[str, Any]:
    if _egress_gate is None:
        raise ValueError("EgressGate not initialized")
    if args.name in (".", ".."):
        raise ValueError("Invalid file name")

    base_dir = Path(os.environ.get("USERPROFILE") or str(Path.home())) / "Downloads"
    base_dir.mkdir(parents=True, exist_ok=True)
    target_path = (base_dir / args.name).resolve()
    if not target_path.is_relative_to(base_dir.resolve()):
        raise ValueError("Target path escapes Downloads directory")

    return download_file(_egress_gate, str(args.url), target_path)
