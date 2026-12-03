"""Update models.lock with SHA-256 digests of all verified model files in models/."""

from __future__ import annotations

import json
from pathlib import Path

from rei.models.loader import BANNED_EXTENSIONS, compute_sha256

_IGNORED_NAMES = {".gitkeep", "README.md", ".gitattributes"}


def hash_models(models_dir: str = "models", lockfile: str = "models.lock") -> None:
    models_path = Path(models_dir)
    if not models_path.exists():
        print(f"Error: Directory '{models_dir}' does not exist.")
        return

    print(f"Scanning '{models_dir}' for models...")
    manifest: list[dict[str, str]] = []

    files = sorted(
        (
            p
            for p in models_path.rglob("*")
            if p.is_file()
            and p.name not in _IGNORED_NAMES
            and ".cache" not in p.relative_to(models_path).parts
        ),
        key=lambda p: p.relative_to(models_path).as_posix(),
    )

    for file_path in files:
        rel_name = file_path.relative_to(models_path).as_posix()
        if rel_name.lower().endswith(BANNED_EXTENSIONS):
            raise ValueError(f"Refusing to lock banned pickle format: {rel_name}")
        print(f"Hashing {rel_name}... ", end="", flush=True)
        sha256 = compute_sha256(file_path)
        print("Done!")
        manifest.append({"name": rel_name, "sha256": sha256})

    with open(lockfile, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4)
        f.write("\n")

    print(f"\nSuccessfully updated {lockfile} with {len(manifest)} entries.")


if __name__ == "__main__":
    hash_models()
