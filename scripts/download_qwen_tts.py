"""Download Qwen3-TTS weights and tokenizer into models/ and lock SHA-256s in models.lock.

Downloads happen ONLY in this build-time script via huggingface_hub; runtime
network egress remains gated by EgressGate.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path
from typing import Sequence

# Disable hf-xet so Windows downloads stream reliably over standard HTTPS chunks
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import snapshot_download  # type: ignore[import-untyped]  # noqa: E402

from rei.models.loader import BANNED_EXTENSIONS, ModelLoader, compute_sha256

QWEN_MODELS: tuple[tuple[str, str], ...] = (
    ("Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice", "Qwen3-TTS-12Hz-0.6B-CustomVoice"),
    ("Qwen/Qwen3-TTS-Tokenizer-12Hz", "Qwen3-TTS-Tokenizer-12Hz"),
)

_IGNORE_PATTERNS = ["*.pt", "*.pth", "*.pkl", "*.pickle", "*.bin", ".gitattributes", "README.md"]


def _clean_hf_cache(target_dir: Path) -> None:
    cache_dir = target_dir / ".cache"
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)


def _collect_dir_hashes(models_dir: Path, subdir: str) -> dict[str, str]:
    target_dir = models_dir / subdir
    entries: dict[str, str] = {}
    for file_path in sorted(target_dir.rglob("*"), key=lambda p: p.as_posix()):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(models_dir).as_posix()
        if "/.cache/" in f"/{rel}":
            continue
        if rel.lower().endswith(BANNED_EXTENSIONS):
            raise RuntimeError(f"Downloaded banned pickle artifact: {rel}")
        entries[rel] = compute_sha256(file_path)
    return entries


def update_lockfile(lockfile_path: Path, updates: dict[str, str]) -> list[dict[str, str]]:
    existing: dict[str, str] = {}
    if lockfile_path.exists():
        with open(lockfile_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            existing = {str(item["name"]).replace("\\", "/"): str(item["sha256"]) for item in data}

    existing.update(updates)
    manifest = [{"name": name, "sha256": existing[name]} for name in sorted(existing)]
    with open(lockfile_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4)
        f.write("\n")
    return manifest


def download_qwen_tts(models_dir: Path, lockfile_path: Path) -> dict[str, str]:
    models_dir.mkdir(parents=True, exist_ok=True)
    all_hashes: dict[str, str] = {}

    for repo_id, local_subdir in QWEN_MODELS:
        target_dir = models_dir / local_subdir
        print(f"Downloading {repo_id} -> {target_dir} ...")
        snapshot_download(
            repo_id=repo_id,
            local_dir=str(target_dir),
            ignore_patterns=_IGNORE_PATTERNS,
        )
        _clean_hf_cache(target_dir)
        all_hashes.update(_collect_dir_hashes(models_dir, local_subdir))

    update_lockfile(lockfile_path, all_hashes)

    loader = ModelLoader(lockfile_path)
    for _, local_subdir in QWEN_MODELS:
        verified_dir = loader.verify_directory(models_dir, local_subdir)
        print(f"Verified SHA-256 manifest for {verified_dir}")

    return all_hashes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and lock Qwen3-TTS weights into models/")
    parser.add_argument("--models-dir", type=Path, default=Path("models"), help="Target models directory")
    parser.add_argument("--lockfile", type=Path, default=Path("models.lock"), help="Path to models.lock")
    args = parser.parse_args(list(argv) if argv is not None else None)

    hashes = download_qwen_tts(args.models_dir, args.lockfile)
    print(f"Locked {len(hashes)} Qwen3-TTS files in {args.lockfile}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
