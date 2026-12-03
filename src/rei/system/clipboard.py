"""Windows clipboard read/write helpers."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from typing import Any

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002


def _win32_read_clipboard() -> str:
    if os.name != "nt":
        raise OSError("Clipboard access is only supported on Windows.")

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    kernel32: Any = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        raise OSError("Clipboard is busy and could not be opened.")

    try:
        if not user32.IsClipboardFormatAvailable(_CF_UNICODETEXT):
            return ""
        handle = user32.GetClipboardData(_CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _win32_write_clipboard(text: str) -> None:
    if os.name != "nt":
        raise OSError("Clipboard access is only supported on Windows.")

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    kernel32: Any = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    opened = False
    for _ in range(10):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.03)
    if not opened:
        raise OSError("Clipboard is busy and could not be opened.")

    try:
        normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
        buf = ctypes.create_unicode_buffer(normalized)
        size = ctypes.sizeof(buf)
        handle = kernel32.GlobalAlloc(_GMEM_MOVEABLE, size)
        if not handle:
            raise OSError("GlobalAlloc failed while writing clipboard.")
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            kernel32.GlobalFree(handle)
            raise OSError("GlobalLock failed while writing clipboard.")
        ctypes.memmove(ptr, buf, size)
        kernel32.GlobalUnlock(handle)
        user32.EmptyClipboard()
        if not user32.SetClipboardData(_CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise OSError("SetClipboardData failed.")
    finally:
        user32.CloseClipboard()


def read_clipboard_text(max_chars: int = 16000) -> str:
    """Read Unicode text from the Windows clipboard, bounded to `max_chars`."""
    text = _win32_read_clipboard()
    if len(text) > max_chars:
        return text[:max_chars]
    return text


def write_clipboard_text(text: str) -> None:
    """Write Unicode text to the Windows clipboard."""
    _win32_write_clipboard(text)
