"""User-folder file search and open capabilities (files.search sets TaintType.DOCUMENT)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.content.envelope import TaintType
from rei.content.sanitiser import ContentSanitiser
from rei.policy.schemas import PrivacyMode
from rei.system.files_search import open_user_file, search_user_files

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

UserFolderScope = Literal["all", "desktop", "documents", "downloads", "pictures", "music", "videos"]

_search_roots: dict[str, Path] | None = None
_file_opener: Callable[[str], None] | None = None


def set_user_files_backends(
    *,
    roots: dict[str, Path] | None = None,
    opener: Callable[[str], None] | None = None,
) -> None:
    """Override allowed user folders and opener callback (for testing)."""
    global _search_roots, _file_opener
    _search_roots = roots
    _file_opener = opener


class SearchUserFilesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(..., min_length=1, max_length=120)
    folder: UserFolderScope = "all"
    limit: int = Field(default=10, ge=1, le=25)


files_search_spec = CapabilitySpec(
    id="files.search",
    version=1,
    summary=(
        "Search for files by name within your user folders "
        "(Desktop, Documents, Downloads, Pictures, Music, Videos)"
    ),
    tier=RiskTier.R1,
    args_model=SearchUserFilesArgs,
    reads=frozenset([DataClass.C2]),
    returns=DataClass.C2,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Search files for {query}",
    timeout_s=10.0,
    rate_limit=RateLimit(limit=30, period_s=60),
    modes=_ALL_MODES,
)


def files_search_handler(args: SearchUserFilesArgs) -> dict[str, Any]:
    matches = search_user_files(
        args.query,
        folder=args.folder,
        limit=args.limit,
        roots=_search_roots,
    )
    sanitiser = ContentSanitiser()
    clean_paths = [sanitiser.sanitize(str(p)) for p in matches]
    content = "\n".join(clean_paths) if clean_paths else "No matching files found."
    if not clean_paths:
        spoken = f"I couldn't find any files matching {args.query}."
    elif len(clean_paths) == 1:
        spoken = f"Found 1 file: {matches[0].name}."
    else:
        names = ", ".join(m.name for m in matches[:4])
        spoken = f"Found {len(matches)} files: {names}."
    return {
        "status": "success",
        "taint": TaintType.DOCUMENT.value,
        "content": content,
        "matches": clean_paths,
        "count": len(clean_paths),
        "spoken": spoken,
    }


class OpenUserFileArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(..., min_length=1, max_length=512)


files_open_spec = CapabilitySpec(
    id="files.open",
    version=1,
    summary="Open a file located inside your user folders",
    tier=RiskTier.R2,
    args_model=OpenUserFileArgs,
    reads=frozenset([DataClass.C2]),
    returns=DataClass.C0,
    network=False,
    reversible=True,
    allow_when_tainted=False,
    confirm_template="Open file: {path}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def files_open_handler(args: OpenUserFileArgs) -> dict[str, Any]:
    resolved = open_user_file(args.path, roots=_search_roots, opener=_file_opener)
    return {
        "status": "success",
        "path": str(resolved),
        "spoken": f"Opened {resolved.name}.",
    }
