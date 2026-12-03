"""Windows system info (battery status and local time/date)."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from typing import Callable


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class BatteryInfo:
    has_battery: bool
    percent: int | None
    plugged_in: bool | None
    battery_saver: bool


def read_battery_status() -> BatteryInfo:
    """Query Windows GetSystemPowerStatus for battery charge and AC status."""
    if os.name != "nt":
        return BatteryInfo(has_battery=False, percent=None, plugged_in=None, battery_saver=False)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]
    kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

    status = _SYSTEM_POWER_STATUS()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        raise OSError("GetSystemPowerStatus failed.")

    no_battery = bool(status.BatteryFlag & 128) or status.BatteryLifePercent == 255
    percent: int | None = None if no_battery else int(status.BatteryLifePercent)
    plugged: bool | None = None if status.ACLineStatus == 255 else (status.ACLineStatus == 1)
    return BatteryInfo(
        has_battery=not no_battery,
        percent=percent,
        plugged_in=plugged,
        battery_saver=bool(status.SystemStatusFlag),
    )


def get_system_info(
    kind: str = "all",
    *,
    now_fn: Callable[[], datetime] | None = None,
    battery_fn: Callable[[], BatteryInfo] = read_battery_status,
) -> dict[str, object]:
    """Return structured battery and/or local time details with a spoken summary."""
    now = (now_fn or (lambda: datetime.now().astimezone()))()
    time_str = now.strftime("%I:%M %p").lstrip("0")
    date_str = now.strftime("%A, %B %d, %Y").replace(" 0", " ")
    tz_name = now.tzname() or "local time"

    parts: list[str] = []
    data: dict[str, object] = {"status": "success"}

    if kind in ("all", "time"):
        data["time"] = time_str
        data["date"] = date_str
        data["timezone"] = tz_name
        data["iso"] = now.isoformat()
        parts.append(f"It's {time_str} on {date_str}.")

    if kind in ("all", "battery"):
        bat = battery_fn()
        data["battery"] = {
            "has_battery": bat.has_battery,
            "percent": bat.percent,
            "plugged_in": bat.plugged_in,
            "battery_saver": bat.battery_saver,
        }
        if not bat.has_battery or bat.percent is None:
            parts.append("This PC is running on AC power with no battery detected.")
        else:
            plug_text = "plugged in" if bat.plugged_in else "on battery"
            saver_text = ", battery saver on" if bat.battery_saver else ""
            parts.append(f"Battery is at {bat.percent}%, {plug_text}{saver_text}.")

    data["spoken"] = " ".join(parts)
    return data
