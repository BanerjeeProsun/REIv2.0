"""Open remote streams (audio playback & file downloads) through EgressGate.

PyAV/ffmpeg opens its own network connections (outside Python's socket module,
so the socket guard can't see them), and file downloads need EgressGate
enforcement without letting capabilities import httpx directly.
"""
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from rei.egress.gate import EgressGate
from rei.egress.socket_guard import EgressBlockedError


def open_audio(gate: EgressGate, url: str, headers: dict[str, str] | None = None) -> Any:
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise EgressBlockedError(f"Refusing to stream from {url[:60]}")
    gate.check_host(parsed.hostname, "music")
    import av  # PyAV (bundled ffmpeg)

    options = {
        "reconnect": "1",
        "reconnect_streamed": "1",
        "reconnect_delay_max": "5",
        "rw_timeout": "15000000",  # microseconds
    }
    if headers:
        options["headers"] = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    return av.open(url, options=options, timeout=15)


def download_file(
    gate: EgressGate,
    url: str,
    target_path: Path,
    *,
    purpose: str = "file_download",
    chunk_size: int = 8192,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Stream-download a remote HTTPS file through EgressGate into target_path."""
    return gate.stream_download(
        url,
        target_path,
        purpose=purpose,
        chunk_size=chunk_size,
        timeout=timeout,
    )
