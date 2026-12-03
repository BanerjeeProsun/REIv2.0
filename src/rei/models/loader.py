import hashlib
import json
from pathlib import Path

BANNED_EXTENSIONS: tuple[str, ...] = (".pkl", ".pt", ".pth", ".pickle")
_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB chunks for fast verification of large safetensors


class ModelVerificationError(Exception):
    pass


def compute_sha256(file_path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK_SIZE), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class ModelLoader:
    def __init__(self, lockfile_path: str | Path = "models.lock") -> None:
        self.lockfile_path = Path(lockfile_path)
        self.manifest = self._load_manifest()

    def _load_manifest(self) -> dict[str, str]:
        if not self.lockfile_path.exists():
            return {}
        with open(self.lockfile_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {str(item["name"]).replace("\\", "/"): str(item["sha256"]) for item in data}

    def verify_and_get_path(self, model_dir: Path, model_name: str) -> Path:
        norm_name = model_name.replace("\\", "/").lstrip("/")
        base_dir = model_dir.resolve()
        model_path = (base_dir / norm_name).resolve()
        if not model_path.is_relative_to(base_dir):
            raise ModelVerificationError(f"Model path escapes model_dir: {model_name}")
        if not model_path.exists():
            raise FileNotFoundError(f"Model {model_name} not found")

        # Ban pickle formats explicitly by extension (SUP-01)
        if norm_name.lower().endswith(BANNED_EXTENSIONS):
            raise ModelVerificationError(f"Model {model_name} uses a banned pickle format")

        expected_hash = self.manifest.get(norm_name)
        if not expected_hash:
            raise ModelVerificationError(f"Model {model_name} is not in models.lock")

        actual_hash = compute_sha256(model_path)
        if actual_hash != expected_hash:
            raise ModelVerificationError(f"Hash mismatch for {model_name}")

        return model_path

    def verify_directory(self, model_dir: Path, subdir: str) -> Path:
        """Verify all locked files in a model subdirectory (safetensors + configs) before load."""
        norm_subdir = subdir.replace("\\", "/").strip("/")
        if not norm_subdir:
            raise ModelVerificationError("Model subdirectory must not be empty")

        base_dir = model_dir.resolve()
        target_dir = (base_dir / norm_subdir).resolve()
        if not target_dir.is_relative_to(base_dir):
            raise ModelVerificationError(f"Model directory escapes model_dir: {subdir}")
        if not target_dir.is_dir():
            raise FileNotFoundError(f"Model directory {subdir} not found")

        prefix = f"{norm_subdir}/"
        expected_entries = sorted(name for name in self.manifest if name.startswith(prefix))
        if not expected_entries:
            raise ModelVerificationError(f"Directory {subdir} has no entries in models.lock")

        for file_path in target_dir.rglob("*"):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(base_dir).as_posix()
            # Ignore huggingface local download metadata cache if present
            if "/.cache/" in f"/{rel}":
                continue
            if rel.lower().endswith(BANNED_EXTENSIONS):
                raise ModelVerificationError(f"Model {rel} uses a banned pickle format")
            if rel not in self.manifest and file_path.suffix.lower() in {
                ".safetensors",
                ".onnx",
                ".gguf",
                ".bin",
                ".json",
            }:
                raise ModelVerificationError(f"Unverified file {rel} is not in models.lock")

        for entry_name in expected_entries:
            self.verify_and_get_path(base_dir, entry_name)

        return target_dir
