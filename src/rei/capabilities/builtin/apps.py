import ctypes
import os
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode

# Built-in fallback allowlist; additional apps can be resolved via set_app_resolver
APP_PATHS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "browser": "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
}

_APP_NAME_PATTERN = r"^[\w\-. +&()]+$"

_app_resolver: Callable[[str], str | None] | None = None
_pid_lock = threading.RLock()
_launched_pids: dict[str, list[int]] = {}

WM_CLOSE = 0x0010
SYNCHRONIZE = 0x00100000
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
STILL_ACTIVE = 259


def set_app_resolver(resolver: Callable[[str], str | None] | None) -> None:
    """Register a Start Menu / external app resolver for apps.open."""
    global _app_resolver
    _app_resolver = resolver


def track_launched_pid(app_name: str, pid: int) -> None:
    key = app_name.strip().lower()
    with _pid_lock:
        pids = _launched_pids.setdefault(key, [])
        if pid not in pids:
            pids.append(pid)


def get_tracked_pids(app_name: str) -> list[int]:
    key = app_name.strip().lower()
    with _pid_lock:
        return list(_launched_pids.get(key, []))


def clear_tracked_pids() -> None:
    with _pid_lock:
        _launched_pids.clear()


class OpenAppArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    app: str = Field(..., min_length=1, max_length=120, pattern=_APP_NAME_PATTERN)


apps_open_spec = CapabilitySpec(
    id="apps.open",
    version=1,
    summary="Open an application",
    tier=RiskTier.R1,
    args_model=OpenAppArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=False,
    allow_when_tainted=True,
    confirm_template="Open app: {app}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=10, period_s=60),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)


def _resolve_app_path(app_name: str) -> str | None:
    key = app_name.strip().lower()
    if key in APP_PATHS:
        return APP_PATHS[key]
    if _app_resolver is not None:
        return _app_resolver(app_name)
    return None


def apps_open_handler(args: OpenAppArgs) -> dict[str, Any]:
    import subprocess

    path = _resolve_app_path(args.app)
    if not path:
        raise ValueError(f"App {args.app} not found in allowlist")

    try:
        proc = subprocess.Popen([path])  # noqa: S603
        track_launched_pid(args.app, proc.pid)
        # Let a following "type ..." in the same request target this app
        from rei.capabilities.builtin import _win_input
        _win_input.note_launch(proc.pid)
        return {"status": "success", "app": args.app, "pid": proc.pid}
    except Exception as e:
        raise ValueError(f"Failed to launch {args.app}: {e}") from e


class CloseAppArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    app: str = Field(..., min_length=1, max_length=120, pattern=_APP_NAME_PATTERN)


apps_close_spec = CapabilitySpec(
    id="apps.close",
    version=1,
    summary="Close an application",
    tier=RiskTier.R2,
    args_model=CloseAppArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=False,
    allow_when_tainted=True,
    confirm_template="Close app: {app}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=10, period_s=60),
    modes=frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED]),
)


def _win32_handles() -> tuple[Any, Any]:
    if os.name != "nt":
        raise RuntimeError("apps.close requires Windows")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return user32, kernel32


def _find_windows_for_pids(target_pids: set[int]) -> list[int]:
    if not target_pids:
        return []
    user32, _ = _win32_handles()
    hwnds: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) in target_pids:
            hwnds.append(int(hwnd))
        return True

    user32.EnumWindows(enum_proc(_callback), 0)
    return hwnds


def _post_wm_close(hwnd: int) -> bool:
    user32, _ = _win32_handles()
    return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


def _is_pid_alive(pid: int) -> bool:
    _, kernel32 = _win32_handles()
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return bool(int(code.value) == STILL_ACTIVE)
        return bool(int(kernel32.WaitForSingleObject(handle, 0)) == WAIT_TIMEOUT)
    finally:
        kernel32.CloseHandle(handle)


def _wait_pid_exit(pid: int, timeout_ms: int) -> bool:
    _, kernel32 = _win32_handles()
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True
    try:
        return int(kernel32.WaitForSingleObject(handle, max(0, timeout_ms))) == WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def _terminate_pid(pid: int) -> bool:
    _, kernel32 = _win32_handles()
    handle = kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        if not kernel32.TerminateProcess(handle, 1):
            return False
        kernel32.WaitForSingleObject(handle, 1000)
        return True
    finally:
        kernel32.CloseHandle(handle)


def apps_close_handler(args: CloseAppArgs, *, polite_timeout_s: float = 2.0) -> dict[str, Any]:
    app_key = args.app.strip().lower()
    with _pid_lock:
        tracked = list(_launched_pids.get(app_key, []))

    if not tracked:
        raise ValueError(f"No tracked running instance of {args.app} to close")

    alive_pids = [pid for pid in tracked if _is_pid_alive(pid)]
    if not alive_pids:
        with _pid_lock:
            remaining = [p for p in _launched_pids.get(app_key, []) if p not in tracked]
            if remaining:
                _launched_pids[app_key] = remaining
            else:
                _launched_pids.pop(app_key, None)
        return {
            "status": "success",
            "app": args.app,
            "action": "already_exited",
            "closed_pids": [],
            "wm_close_windows": 0,
        }

    # 1. Polite WM_CLOSE first across all windows belonging to tracked PIDs
    windows = _find_windows_for_pids(set(alive_pids))
    wm_close_sent = 0
    for hwnd in windows:
        if _post_wm_close(hwnd):
            wm_close_sent += 1

    # 2. Wait for polite exit if WM_CLOSE was delivered
    still_alive: list[int] = []
    if wm_close_sent > 0:
        deadline = time.monotonic() + polite_timeout_s
        for pid in alive_pids:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if not _wait_pid_exit(pid, remaining_ms) and _is_pid_alive(pid):
                still_alive.append(pid)
    else:
        still_alive = list(alive_pids)

    # 3. Fallback termination via Win32 TerminateProcess (no external CLI)
    terminated_pids: list[int] = []
    for pid in still_alive:
        if _terminate_pid(pid):
            terminated_pids.append(pid)

    with _pid_lock:
        handled = set(tracked)
        remaining = [p for p in _launched_pids.get(app_key, []) if p not in handled]
        if remaining:
            _launched_pids[app_key] = remaining
        else:
            _launched_pids.pop(app_key, None)

    action = "terminated_after_wm_close" if terminated_pids else "wm_close"
    return {
        "status": "success",
        "app": args.app,
        "action": action,
        "closed_pids": alive_pids,
        "terminated_pids": terminated_pids,
        "wm_close_windows": wm_close_sent,
    }
