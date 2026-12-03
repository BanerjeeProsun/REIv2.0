"""Windows Start Menu & App Paths discovery index for `apps.open`."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

_SKIP_NAME_TOKENS = ("uninstall", "uninst", "readme", "help", "manual", "license", "release notes")
_SAFE_TARGET_EXTS = frozenset({".exe", ".lnk", ".appref-ms"})


@dataclass(frozen=True)
class AppEntry:
    """Discovered application entry safe for launching via `apps.open`."""

    name: str
    normalized_name: str
    target_path: str
    arguments: str = ""
    working_dir: str = ""
    lnk_path: str = ""
    source: str = "start_menu"


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def default_start_menu_dirs() -> list[Path]:
    dirs: list[Path] = []
    program_data = os.getenv("PROGRAMDATA")
    if program_data:
        p = Path(program_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if p.is_dir():
            dirs.append(p)
    app_data = os.getenv("APPDATA")
    if app_data:
        p = Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if p.is_dir():
            dirs.append(p)
    return dirs


def _resolve_lnk_pywin32(lnk_path: Path) -> tuple[str, str, str] | None:
    """Resolve a .lnk shortcut's (target_path, arguments, working_dir) via COM IShellLink."""
    try:
        import pythoncom  # type: ignore[import-untyped]
        from win32com.shell import shell  # type: ignore[import-untyped]
    except Exception:
        return None

    co_inited = False
    try:
        pythoncom.CoInitialize()
        co_inited = True
    except Exception:
        co_inited = False

    try:
        link = pythoncom.CoCreateInstance(
            shell.CLSID_ShellLink,
            None,
            pythoncom.CLSCTX_INPROC_SERVER,
            shell.IID_IShellLink,
        )
        persist = link.QueryInterface(pythoncom.IID_IPersistFile)
        persist.Load(str(lnk_path))
        target, _ = link.GetPath(shell.SLGP_RAWPATH)
        args = link.GetArguments() or ""
        workdir = link.GetWorkingDirectory() or ""
        expanded = os.path.expandvars(str(target or "").strip())
        if not expanded:
            return None
        return expanded, str(args).strip(), os.path.expandvars(str(workdir).strip())
    except Exception:
        logger.debug("Failed to parse shortcut %s", lnk_path, exc_info=True)
        return None
    finally:
        if co_inited:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                logger.debug("CoUninitialize failed", exc_info=True)


def _scan_app_paths_registry() -> list[AppEntry]:
    """Read registered GUI executables from Windows App Paths registry keys."""
    if os.name != "nt":
        return []
    import winreg

    entries: list[AppEntry] = []
    subkey_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey_path) as root:
                count = winreg.QueryInfoKey(root)[0]
                for i in range(count):
                    sub_name = winreg.EnumKey(root, i)
                    try:
                        with winreg.OpenKey(root, sub_name) as app_key:
                            raw_val, _ = winreg.QueryValueEx(app_key, "")
                    except OSError:
                        continue
                    target = os.path.expandvars(str(raw_val).strip().strip('"'))
                    if not target or not Path(target).exists():
                        continue
                    stem = Path(sub_name).stem
                    norm = _normalize(stem)
                    if not norm:
                        continue
                    entries.append(
                        AppEntry(
                            name=stem,
                            normalized_name=norm,
                            target_path=target,
                            source="registry_app_paths",
                        )
                    )
        except OSError:
            continue
    return entries


class StartMenuIndex:
    """Thread-safe cache of discovered Windows Start Menu and App Paths applications."""

    def __init__(
        self,
        search_dirs: list[Path] | None = None,
        *,
        lnk_resolver: Callable[[Path], tuple[str, str, str] | None] | None = None,
        include_registry: bool = True,
    ) -> None:
        self._search_dirs = search_dirs
        self._lnk_resolver = lnk_resolver or _resolve_lnk_pywin32
        self._include_registry = include_registry
        self._entries: list[AppEntry] = []
        self._loaded = False

    def refresh(self) -> list[AppEntry]:
        dirs = self._search_dirs if self._search_dirs is not None else default_start_menu_dirs()
        seen: dict[str, AppEntry] = {}

        for base in dirs:
            if not base.is_dir():
                continue
            for lnk in base.rglob("*.lnk"):
                name = lnk.stem.strip()
                norm = _normalize(name)
                if not norm:
                    continue
                if any(tok in norm for tok in _SKIP_NAME_TOKENS):
                    continue
                resolved = self._lnk_resolver(lnk)
                if resolved is not None:
                    target, args, workdir = resolved
                    target_path = Path(target)
                    if target_path.suffix.lower() not in _SAFE_TARGET_EXTS:
                        continue
                    if not target_path.exists():
                        continue
                else:
                    # Safe fallback: launch via the .lnk file itself
                    target, args, workdir = str(lnk), "", ""

                key = norm
                if key not in seen:
                    seen[key] = AppEntry(
                        name=name,
                        normalized_name=norm,
                        target_path=target,
                        arguments=args,
                        working_dir=workdir,
                        lnk_path=str(lnk),
                        source="start_menu",
                    )

        if self._include_registry:
            for entry in _scan_app_paths_registry():
                seen.setdefault(entry.normalized_name, entry)

        self._entries = sorted(seen.values(), key=lambda e: (e.normalized_name, e.name.lower()))
        self._loaded = True
        return list(self._entries)

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.refresh()

    def list_apps(self) -> list[AppEntry]:
        self._ensure_loaded()
        return list(self._entries)

    def search(self, query: str, limit: int = 10) -> list[AppEntry]:
        self._ensure_loaded()
        q = _normalize(query)
        if not q:
            return []

        scored: list[tuple[int, int, AppEntry]] = []
        q_tokens = set(q.split())
        for entry in self._entries:
            n = entry.normalized_name
            if n == q:
                rank = 0
            elif n.startswith(q):
                rank = 1
            elif q_tokens.issubset(set(n.split())):
                rank = 2
            elif q in n:
                rank = 3
            else:
                continue
            scored.append((rank, len(n), entry))

        scored.sort(key=lambda item: (item[0], item[1], item[2].name.lower()))
        return [entry for _, _, entry in scored[:limit]]

    def resolve(self, query: str) -> AppEntry | None:
        matches = self.search(query, limit=1)
        return matches[0] if matches else None

    def resolve_target(self, query: str) -> str | None:
        """Resolve an app query to a launchable executable path (compatible with `set_app_resolver`)."""
        entry = self.resolve(query)
        if entry is None:
            return None
        if entry.arguments and entry.lnk_path:
            return entry.lnk_path
        return entry.target_path
