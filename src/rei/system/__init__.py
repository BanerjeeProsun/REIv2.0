"""Windows system integration services (auth, Start Menu index, OS utilities)."""

from rei.system.app_index import AppEntry, StartMenuIndex
from rei.system.auth import (
    DEFAULT_DISPLAY_NAME,
    AuthResult,
    AuthStatus,
    WindowsHelloAuth,
    get_display_name,
)

__all__ = [
    "AppEntry",
    "AuthResult",
    "AuthStatus",
    "DEFAULT_DISPLAY_NAME",
    "StartMenuIndex",
    "WindowsHelloAuth",
    "get_display_name",
]
