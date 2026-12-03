"""Length-prefixed loopback protocol between Rei core and the Qwen3-TTS sidecar."""

from __future__ import annotations

import asyncio
import json
import struct
from dataclasses import dataclass
from typing import Any

import numpy as np

FRAME_JSON = 1
FRAME_PCM = 2
MAX_FRAME_BYTES = 16 * 1024 * 1024

DEFAULT_SAMPLE_RATE = 24000
DEFAULT_LANGUAGE = "English"
RECOMMENDED_SPEAKER = "Serena"

# Preset speakers supported by Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice.
CUSTOM_VOICE_SPEAKERS: dict[str, str] = {
    "Serena": "Warm, gentle young female voice (recommended default for assistant replies).",
    "Vivian": "Bright, crisp young female voice.",
    "Aiden": "Sunny American male voice.",
    "Ryan": "Dynamic male voice with steady cadence.",
    "Uncle_Fu": "Seasoned male voice with mellow timbre.",
    "Dylan": "Youthful Beijing male voice.",
    "Eric": "Lively Chengdu male voice.",
    "Ono_Anna": "Playful Japanese female voice.",
    "Sohee": "Warm Korean female voice.",
}

_HEADER_STRUCT = struct.Struct(">IB")
_PCM_META_STRUCT = struct.Struct(">II")


@dataclass(frozen=True)
class PcmChunk:
    req_id: str
    sample_rate: int
    samples: np.ndarray


async def write_frame(writer: asyncio.StreamWriter, kind: int, payload: bytes) -> None:
    if len(payload) > MAX_FRAME_BYTES:
        raise ValueError(f"Frame exceeds MAX_FRAME_BYTES ({len(payload)} > {MAX_FRAME_BYTES})")
    writer.write(_HEADER_STRUCT.pack(len(payload), kind) + payload)
    await writer.drain()


async def write_json(writer: asyncio.StreamWriter, message: dict[str, Any]) -> None:
    await write_frame(writer, FRAME_JSON, json.dumps(message, separators=(",", ":")).encode("utf-8"))


async def write_pcm(writer: asyncio.StreamWriter, req_id: str, sample_rate: int, samples: np.ndarray) -> None:
    req_bytes = req_id.encode("utf-8")
    arr = np.asarray(samples, dtype="<f4").reshape(-1)
    payload = _PCM_META_STRUCT.pack(len(req_bytes), int(sample_rate)) + req_bytes + arr.tobytes()
    await write_frame(writer, FRAME_PCM, payload)


async def read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    header = await reader.readexactly(_HEADER_STRUCT.size)
    length, kind = _HEADER_STRUCT.unpack(header)
    if length > MAX_FRAME_BYTES:
        raise ValueError(f"Incoming frame exceeds MAX_FRAME_BYTES ({length})")
    payload = await reader.readexactly(length)
    return kind, payload


def decode_json_frame(payload: bytes) -> dict[str, Any]:
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON frame must decode to an object")
    return data


def decode_pcm_frame(payload: bytes) -> PcmChunk:
    if len(payload) < _PCM_META_STRUCT.size:
        raise ValueError("Truncated PCM frame header")
    req_len, sample_rate = _PCM_META_STRUCT.unpack_from(payload, 0)
    offset = _PCM_META_STRUCT.size
    if len(payload) < offset + req_len:
        raise ValueError("Truncated PCM frame req_id")
    req_id = payload[offset : offset + req_len].decode("utf-8")
    pcm_bytes = payload[offset + req_len :]
    samples = np.frombuffer(pcm_bytes, dtype="<f4").copy()
    return PcmChunk(req_id=req_id, sample_rate=int(sample_rate), samples=samples)
