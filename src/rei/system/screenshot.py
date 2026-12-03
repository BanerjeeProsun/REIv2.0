"""Windows GDI screenshot capture and pure-Python PNG encoder."""

from __future__ import annotations

import ctypes
import os
import struct
import zlib
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79
_SRCCOPY = 0x00CC0020
_CAPTUREBLT = 0x40000000
_DIB_RGB_COLORS = 0
_BI_RGB = 0


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


def encode_rgb_png(width: int, height: int, rgb_bytes: bytes) -> bytes:
    """Encode raw top-down 24-bit RGB bytes into a valid PNG image."""
    if width <= 0 or height <= 0:
        raise ValueError("Screenshot dimensions must be positive")
    expected = width * height * 3
    if len(rgb_bytes) != expected:
        raise ValueError(f"Expected {expected} RGB bytes, got {len(rgb_bytes)}")

    stride = width * 3
    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        start = y * stride
        raw_rows.extend(rgb_bytes[start : start + stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def default_screenshots_dir() -> Path:
    base = Path(os.environ.get("USERPROFILE", str(Path.home())))
    return base / "Pictures" / "Rei Screenshots"


def capture_screen_rgb(region: str = "primary") -> tuple[int, int, bytes]:
    """Capture primary or virtual screen as (width, height, top-down RGB bytes)."""
    if os.name != "nt":
        raise OSError("Screenshot capture is only supported on Windows.")

    user32: Any = ctypes.WinDLL("user32", use_last_error=True)
    gdi32: Any = ctypes.WinDLL("gdi32", use_last_error=True)

    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(_BITMAPINFO),
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int

    if region == "virtual":
        left = int(user32.GetSystemMetrics(_SM_XVIRTUALSCREEN))
        top = int(user32.GetSystemMetrics(_SM_YVIRTUALSCREEN))
        width = int(user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
        height = int(user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
    else:
        left = 0
        top = 0
        width = int(user32.GetSystemMetrics(_SM_CXSCREEN))
        height = int(user32.GetSystemMetrics(_SM_CYSCREEN))

    if width <= 0 or height <= 0:
        raise OSError("No active display surface found for screenshot.")

    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise OSError("GetDC(NULL) failed.")
    mem_dc = None
    bitmap = None
    old_obj = None

    try:
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        if not mem_dc:
            raise OSError("CreateCompatibleDC failed.")
        bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        if not bitmap:
            raise OSError("CreateCompatibleBitmap failed.")
        old_obj = gdi32.SelectObject(mem_dc, bitmap)
        if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, _SRCCOPY | _CAPTUREBLT):
            raise OSError("BitBlt failed.")

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 24
        bmi.bmiHeader.biCompression = _BI_RGB

        row_padded = ((width * 3 + 3) // 4) * 4
        buf = (ctypes.c_ubyte * (row_padded * height))()
        lines = gdi32.GetDIBits(mem_dc, bitmap, 0, height, ctypes.byref(buf), ctypes.byref(bmi), _DIB_RGB_COLORS)
        if lines != height:
            raise OSError("GetDIBits failed.")

        raw = bytes(buf)
        try:
            import numpy as np

            arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, row_padded))
            rgb_bytes = arr[:, : width * 3].reshape((height, width, 3))[:, :, ::-1].tobytes()
            return width, height, rgb_bytes
        except Exception:
            rgb = bytearray(width * height * 3)
            for y in range(height):
                src_row = y * row_padded
                dst_row = y * width * 3
                for x in range(width):
                    s = src_row + x * 3
                    d = dst_row + x * 3
                    # BGR -> RGB
                    rgb[d] = raw[s + 2]
                    rgb[d + 1] = raw[s + 1]
                    rgb[d + 2] = raw[s]
            return width, height, bytes(rgb)
    finally:
        if old_obj and mem_dc:
            gdi32.SelectObject(mem_dc, old_obj)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)


def save_screenshot(
    *,
    filename: str | None = None,
    region: str = "primary",
    output_dir: Path | None = None,
    capturer: Callable[[str], tuple[int, int, bytes]] = capture_screen_rgb,
) -> tuple[Path, int, int]:
    """Capture screenshot and write PNG into `output_dir` (default Pictures/Rei Screenshots)."""
    target_dir = (output_dir or default_screenshots_dir()).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    if filename:
        safe_name = Path(filename).name
        if not safe_name.lower().endswith(".png"):
            safe_name = f"{safe_name}.png"
    else:
        safe_name = f"screenshot-{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"

    out_path = (target_dir / safe_name).resolve()
    if not out_path.is_relative_to(target_dir):
        raise ValueError("Invalid screenshot filename.")

    width, height, rgb = capturer(region)
    png_data = encode_rgb_png(width, height, rgb)
    out_path.write_bytes(png_data)
    return out_path, width, height
