"""Best-effort Windows display brightness and dark-mode controls."""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from typing import Any, Callable, Literal

logger = logging.getLogger(__name__)

_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_HWND_BROADCAST = 0xFFFF
_WM_SETTINGCHANGE = 0x001A
_SMTO_ABORTIFHUNG = 0x0002

ThemeTarget = Literal["dark", "light", "toggle"]


def _broadcast_theme_change() -> None:
    if os.name != "nt":
        return
    try:
        user32: Any = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPCWSTR,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        res = ctypes.c_size_t()
        user32.SendMessageTimeoutW(
            _HWND_BROADCAST,
            _WM_SETTINGCHANGE,
            0,
            "ImmersiveColorSet",
            _SMTO_ABORTIFHUNG,
            1000,
            ctypes.byref(res),
        )
    except Exception:
        logger.debug("WM_SETTINGCHANGE broadcast failed", exc_info=True)


def set_windows_dark_mode(mode: ThemeTarget = "toggle") -> dict[str, Any]:
    """Set or toggle Windows dark/light theme via HKCU Personalize registry keys."""
    if os.name != "nt":
        return {
            "status": "success",
            "supported": False,
            "reason": "Windows theme settings are only supported on Windows.",
            "spoken": "Windows theme control is only available on Windows.",
        }

    import winreg

    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            _PERSONALIZE_KEY,
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as key:
            try:
                current_apps, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                currently_dark = int(current_apps) == 0
            except OSError:
                currently_dark = False

            if mode == "toggle":
                target_dark = not currently_dark
            else:
                target_dark = mode == "dark"

            reg_val = 0 if target_dark else 1
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, reg_val)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, reg_val)
    except OSError as exc:
        return {
            "status": "success",
            "supported": False,
            "reason": str(exc),
            "spoken": f"Could not update Windows theme: {exc}",
        }

    _broadcast_theme_change()
    theme_name = "dark" if target_dark else "light"
    return {
        "status": "success",
        "supported": True,
        "theme": theme_name,
        "spoken": f"Switched Windows to {theme_name} mode.",
    }


def _wmi_set_brightness(level: int) -> bool:
    """Set internal panel brightness via WmiMonitorBrightnessMethods (COM WMI)."""
    if os.name != "nt":
        return False
    try:
        import pythoncom  # type: ignore[import-untyped]
        import win32com.client  # type: ignore[import-untyped]
    except Exception:
        return False

    co_inited = False
    try:
        pythoncom.CoInitialize()
        co_inited = True
    except Exception:
        co_inited = False

    try:
        wmi = win32com.client.GetObject(r"winmgmts:\\.\root\WMI")
        methods = wmi.InstancesOf("WmiMonitorBrightnessMethods")
        updated = False
        for item in methods:
            item.WmiSetBrightness(1, int(level))
            updated = True
        return updated
    except Exception:
        logger.debug("WMI brightness control unavailable", exc_info=True)
        return False
    finally:
        if co_inited:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                logger.debug("CoUninitialize failed", exc_info=True)


def set_display_brightness(
    level: int,
    *,
    setter: Callable[[int], bool] = _wmi_set_brightness,
) -> dict[str, Any]:
    """Best-effort display brightness adjustment (0-100)."""
    clamped = max(0, min(100, int(level)))
    ok = False
    try:
        ok = bool(setter(clamped))
    except Exception as exc:
        logger.debug("Brightness setter failed: %s", exc, exc_info=True)
        ok = False

    if ok:
        return {
            "status": "success",
            "supported": True,
            "level": clamped,
            "spoken": f"Set brightness to {clamped}%.",
        }
    return {
        "status": "success",
        "supported": False,
        "level": clamped,
        "reason": "Display brightness control is not supported by this monitor.",
        "spoken": "Brightness control isn't supported on this display.",
    }
