"""Windows window management helpers (minimize, maximize, restore, snap)."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, Literal

WindowAction = Literal[
    "minimize",
    "maximize",
    "restore",
    "snap_left",
    "snap_right",
    "snap_top",
    "snap_bottom",
]

_SW_MAXIMIZE = 3
_SW_MINIMIZE = 6
_SW_RESTORE = 9
_GW_HWNDNEXT = 2
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_DWMWA_CLOAKED = 14
_MONITOR_DEFAULTTONEAREST = 2
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    pid: int


def compute_snap_rect(
    work_left: int,
    work_top: int,
    work_right: int,
    work_bottom: int,
    action: str,
) -> tuple[int, int, int, int]:
    """Compute (x, y, width, height) within monitor work area for snap actions."""
    w = max(1, work_right - work_left)
    h = max(1, work_bottom - work_top)
    half_w = w // 2
    half_h = h // 2
    if action == "snap_left":
        return work_left, work_top, half_w, h
    if action == "snap_right":
        return work_left + half_w, work_top, w - half_w, h
    if action == "snap_top":
        return work_left, work_top, w, half_h
    if action == "snap_bottom":
        return work_left, work_top + half_h, w, h - half_h
    raise ValueError(f"Unsupported snap action: {action}")


def _user32() -> Any:
    if os.name != "nt":
        raise OSError("Window management is only supported on Windows.")
    u32: Any = ctypes.WinDLL("user32", use_last_error=True)
    u32.GetTopWindow.argtypes = [wintypes.HWND]
    u32.GetTopWindow.restype = wintypes.HWND
    u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u32.GetWindow.restype = wintypes.HWND
    u32.GetForegroundWindow.argtypes = []
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.IsWindowVisible.restype = wintypes.BOOL
    u32.IsIconic.argtypes = [wintypes.HWND]
    u32.IsIconic.restype = wintypes.BOOL
    u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.GetWindowLongW.restype = ctypes.c_long
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowTextW.restype = ctypes.c_int
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.ShowWindow.restype = wintypes.BOOL
    u32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    u32.SetWindowPos.restype = wintypes.BOOL
    u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u32.MonitorFromWindow.restype = wintypes.HMONITOR
    u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    u32.GetMonitorInfoW.restype = wintypes.BOOL
    return u32


def list_manageable_windows() -> list[WindowInfo]:
    """Enumerate visible top-level application windows (excluding Rei's own process)."""
    u32 = _user32()
    dwm: Any = ctypes.WinDLL("dwmapi")
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwm.DwmGetWindowAttribute.restype = ctypes.c_long

    own_pid = os.getpid()
    results: list[WindowInfo] = []
    hwnd = u32.GetTopWindow(None)
    while hwnd:
        if u32.IsWindowVisible(hwnd) and not (u32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW):
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if int(pid.value) != own_pid:
                buf = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(hwnd, buf, 256)
                title = buf.value.strip()
                if title:
                    cloaked = wintypes.DWORD()
                    st = dwm.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                    if not (st == 0 and cloaked.value):
                        results.append(WindowInfo(hwnd=int(hwnd), title=title, pid=int(pid.value)))
        hwnd = u32.GetWindow(hwnd, _GW_HWNDNEXT)
    return results


def resolve_target_window(target: str | None) -> WindowInfo:
    """Resolve the window matching `target` title substring or top active non-Rei window."""
    windows = list_manageable_windows()
    if target:
        q = target.strip().lower()
        for win in windows:
            if win.title.lower() == q:
                return win
        for win in windows:
            if q in win.title.lower():
                return win
        raise ValueError(f"No visible window matching '{target}' was found.")

    u32 = _user32()
    fg = u32.GetForegroundWindow()
    if fg:
        for win in windows:
            if win.hwnd == int(fg):
                return win
    if not windows:
        raise ValueError("No manageable application window is currently open.")
    return windows[0]


def manage_window(action: WindowAction, target: str | None = None) -> dict[str, Any]:
    """Perform minimize, maximize, restore, or snap on the resolved window."""
    u32 = _user32()
    win = resolve_target_window(target)
    hwnd = win.hwnd

    if action == "minimize":
        u32.ShowWindow(hwnd, _SW_MINIMIZE)
    elif action == "maximize":
        u32.ShowWindow(hwnd, _SW_MAXIMIZE)
    elif action == "restore":
        u32.ShowWindow(hwnd, _SW_RESTORE)
    else:
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, _SW_RESTORE)
        else:
            u32.ShowWindow(hwnd, _SW_RESTORE)
        mon = u32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            raise OSError("Failed to query monitor work area for window snap.")
        x, y, w, h = compute_snap_rect(
            mi.rcWork.left,
            mi.rcWork.top,
            mi.rcWork.right,
            mi.rcWork.bottom,
            action,
        )
        ok = u32.SetWindowPos(hwnd, None, x, y, w, h, _SWP_NOZORDER | _SWP_NOACTIVATE)
        if not ok:
            raise OSError(f"SetWindowPos failed for '{win.title}'.")

    return {
        "status": "success",
        "action": action,
        "title": win.title,
        "hwnd": win.hwnd,
    }
