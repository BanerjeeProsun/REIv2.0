"""Safe file search and open restricted strictly to standard user folders."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

USER_FOLDER_NAMES = ("desktop", "documents", "downloads", "pictures", "music", "videos")

# Never allow opening executable/script payloads via files.open (use apps.open instead)
BLOCKED_OPEN_EXTENSIONS = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".msi",
        ".msp",
        ".scr",
        ".com",
        ".hta",
        ".reg",
        ".lnk",
    }
)


def default_user_folders(user_profile: Path | None = None) -> dict[str, Path]:
    base = (user_profile or Path(os.environ.get("USERPROFILE", str(Path.home())))).resolve()
    mapping = {
        "desktop": base / "Desktop",
        "documents": base / "Documents",
        "downloads": base / "Downloads",
        "pictures": base / "Pictures",
        "music": base / "Music",
        "videos": base / "Videos",
    }
    return {k: v.resolve() for k, v in mapping.items() if v.is_dir()}


def is_within_roots(path: Path, roots: dict[str, Path]) -> bool:
    resolved = path.resolve()
    return any(resolved.is_relative_to(root.resolve()) for root in roots.values())


def search_user_files(
    query: str,
    *,
    folder: str = "all",
    limit: int = 10,
    roots: dict[str, Path] | None = None,
    max_depth: int = 4,
) -> list[Path]:
    """Search for files matching `query` within allowed user folders only."""
    q = query.strip().lower()
    if not q:
        return []

    allowed = roots if roots is not None else default_user_folders()
    if folder != "all":
        selected = allowed.get(folder)
        scan_roots = [selected] if selected is not None else []
    else:
        scan_roots = list(allowed.values())

    matches: list[Path] = []
    for root in scan_roots:
        root_resolved = root.resolve()
        if not root_resolved.is_dir():
            continue
        root_depth = len(root_resolved.parts)
        for current, dirs, files in os.walk(root_resolved):
            cur_path = Path(current)
            # Prune hidden directories and cap traversal depth
            depth = len(cur_path.parts) - root_depth
            dirs[:] = [d for d in dirs if not d.startswith(".")] if depth < max_depth else []
            for fname in files:
                if fname.startswith("."):
                    continue
                if q in fname.lower():
                    candidate = (cur_path / fname).resolve()
                    if candidate.is_relative_to(root_resolved):
                        matches.append(candidate)
                        if len(matches) >= limit:
                            return matches
    return matches


def open_user_file(
    path: str,
    *,
    roots: dict[str, Path] | None = None,
    opener: Callable[[str], None] | None = None,
) -> Path:
    """Validate `path` lies inside user folders and is non-executable, then open it."""
    allowed = roots if roots is not None else default_user_folders()
    if not allowed:
        raise ValueError("No user folders are available.")

    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        # Resolve relative paths against allowed roots if unambiguous
        found = None
        for root in allowed.values():
            probe = (root / candidate).resolve()
            if probe.is_relative_to(root.resolve()) and probe.is_file():
                found = probe
                break
        if found is None:
            raise ValueError(f"File '{path}' was not found inside user folders.")
        resolved = found
    else:
        resolved = candidate.resolve()

    if not is_within_roots(resolved, allowed):
        raise ValueError("Access denied: path is outside allowed user folders.")
    if not resolved.is_file():
        raise ValueError(f"File does not exist: {resolved}")
    if resolved.suffix.lower() in BLOCKED_OPEN_EXTENSIONS:
        raise ValueError(f"Opening executable or script files ({resolved.suffix}) is not permitted.")

    if opener is not None:
        opener(str(resolved))
    else:
        if os.name != "nt":
            raise OSError("Opening files via shell association is only supported on Windows.")
        os.startfile(str(resolved))  # noqa: S606
    return resolved
