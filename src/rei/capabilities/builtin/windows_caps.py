"""Registration bundle for Windows integration capabilities."""

from __future__ import annotations

from rei.capabilities.builtin.clipboard import (
    clipboard_read_handler,
    clipboard_read_spec,
    clipboard_write_handler,
    clipboard_write_spec,
)
from rei.capabilities.builtin.display import (
    system_brightness_handler,
    system_brightness_spec,
    system_dark_mode_handler,
    system_dark_mode_spec,
)
from rei.capabilities.builtin.reminders import (
    reminders_cancel_handler,
    reminders_cancel_spec,
    reminders_create_handler,
    reminders_create_spec,
    reminders_list_handler,
    reminders_list_spec,
)
from rei.capabilities.builtin.screenshot import (
    system_screenshot_handler,
    system_screenshot_spec,
)
from rei.capabilities.builtin.sysinfo import (
    system_info_handler,
    system_info_spec,
)
from rei.capabilities.builtin.user_files import (
    files_open_handler,
    files_open_spec,
    files_search_handler,
    files_search_spec,
)
from rei.capabilities.builtin.windows_mgmt import (
    window_manage_handler,
    window_manage_spec,
)
from rei.capabilities.registry import CapabilityRegistry


def register_windows_capabilities(registry: CapabilityRegistry) -> None:
    """Register all Windows integration capabilities into `registry`."""
    registry.register(clipboard_read_spec, clipboard_read_handler)
    registry.register(clipboard_write_spec, clipboard_write_handler)
    registry.register(system_screenshot_spec, system_screenshot_handler)
    registry.register(window_manage_spec, window_manage_handler)
    registry.register(reminders_create_spec, reminders_create_handler)
    registry.register(reminders_list_spec, reminders_list_handler)
    registry.register(reminders_cancel_spec, reminders_cancel_handler)
    registry.register(system_info_spec, system_info_handler)
    registry.register(system_brightness_spec, system_brightness_handler)
    registry.register(system_dark_mode_spec, system_dark_mode_handler)
    registry.register(files_search_spec, files_search_handler)
    registry.register(files_open_spec, files_open_handler)


__all__ = ["register_windows_capabilities"]
