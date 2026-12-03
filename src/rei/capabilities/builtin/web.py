import os

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode


class OpenUrlArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    url: HttpUrl = Field(..., max_length=2048)

    @field_validator("url")
    @classmethod
    def _https_only(cls, v: HttpUrl) -> HttpUrl:
        if v.scheme.lower() != "https":
            raise ValueError("Only https URLs are allowed")
        return v


web_open_url_spec = CapabilitySpec(
    id="web.open_url",
    version=1,
    summary="Open a URL in the browser",
    tier=RiskTier.R2,
    args_model=OpenUrlArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=True,
    reversible=False,
    allow_when_tainted=True,
    confirm_template="Open URL: {url}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=10, period_s=60),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)


def web_open_url_handler(args: OpenUrlArgs) -> dict[str, str]:
    if args.url.scheme.lower() != "https":
        raise ValueError("Only https URLs are allowed")
    url_str = str(args.url)
    os.startfile(url_str)  # noqa: S606
    return {"status": "success", "url": url_str}
