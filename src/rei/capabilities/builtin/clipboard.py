"""Clipboard read/write capabilities (clipboard.read sets TaintType.CLIPBOARD)."""

from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.content.envelope import TaintType
from rei.content.sanitiser import ContentSanitiser
from rei.policy.schemas import PrivacyMode
from rei.system.clipboard import read_clipboard_text, write_clipboard_text

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_reader: Callable[[int], str] = read_clipboard_text
_writer: Callable[[str], None] = write_clipboard_text


def set_clipboard_backends(
    *,
    reader: Callable[[int], str] | None = None,
    writer: Callable[[str], None] | None = None,
) -> None:
    """Override clipboard read/write functions (for testing)."""
    global _reader, _writer
    _reader = reader or read_clipboard_text
    _writer = writer or write_clipboard_text


class ReadClipboardArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    max_chars: int = Field(default=4000, ge=1, le=16000)


clipboard_read_spec = CapabilitySpec(
    id="clipboard.read",
    version=1,
    summary="Read text currently on the Windows clipboard",
    tier=RiskTier.R1,
    args_model=ReadClipboardArgs,
    reads=frozenset([DataClass.C2]),
    returns=DataClass.C2,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Read clipboard contents",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def clipboard_read_handler(args: ReadClipboardArgs) -> dict[str, Any]:
    raw = _reader(args.max_chars)
    sanitized = ContentSanitiser().sanitize(raw)
    if not sanitized.strip():
        return {
            "status": "success",
            "taint": TaintType.CLIPBOARD.value,
            "content": "",
            "spoken": "Your clipboard is empty.",
        }
    return {
        "status": "success",
        "taint": TaintType.CLIPBOARD.value,
        "content": sanitized,
    }


class WriteClipboardArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(..., min_length=1, max_length=16000)


clipboard_write_spec = CapabilitySpec(
    id="clipboard.write",
    version=1,
    summary="Copy text to the Windows clipboard",
    tier=RiskTier.R2,
    args_model=WriteClipboardArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=False,
    allow_when_tainted=False,
    confirm_template="Copy text to clipboard",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def clipboard_write_handler(args: WriteClipboardArgs) -> dict[str, Any]:
    _writer(args.text)
    return {
        "status": "success",
        "length": len(args.text),
        "spoken": "Copied that to your clipboard.",
    }
