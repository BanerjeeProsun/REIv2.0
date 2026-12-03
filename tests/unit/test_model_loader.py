import json
from pathlib import Path

import pytest

from rei.models.loader import ModelLoader, ModelVerificationError, compute_sha256


def _write_lock(lockfile: Path, entries: dict[str, str]) -> None:
    data = [{"name": k, "sha256": v} for k, v in sorted(entries.items())]
    lockfile.write_text(json.dumps(data), encoding="utf-8")


def test_verify_and_get_path_valid(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    weights = models_dir / "demo.safetensors"
    weights.write_bytes(b"safetensors-payload")
    lockfile = tmp_path / "models.lock"
    _write_lock(lockfile, {"demo.safetensors": compute_sha256(weights)})

    loader = ModelLoader(lockfile)
    assert loader.verify_and_get_path(models_dir, "demo.safetensors") == weights.resolve()


@pytest.mark.parametrize("filename", ["bad.pt", "bad.pkl", "bad.pickle", "bad.pth"])
def test_banned_pickle_extensions_rejected_even_if_locked(tmp_path: Path, filename: str) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    bad = models_dir / filename
    bad.write_bytes(b"pickle-bytes")
    lockfile = tmp_path / "models.lock"
    _write_lock(lockfile, {filename: compute_sha256(bad)})

    loader = ModelLoader(lockfile)
    with pytest.raises(ModelVerificationError, match="banned pickle"):
        loader.verify_and_get_path(models_dir, filename)


def test_tampered_file_hash_mismatch(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    weights = models_dir / "qwen.safetensors"
    weights.write_bytes(b"original")
    lockfile = tmp_path / "models.lock"
    _write_lock(lockfile, {"qwen.safetensors": compute_sha256(weights)})

    weights.write_bytes(b"tampered")
    loader = ModelLoader(lockfile)
    with pytest.raises(ModelVerificationError, match="Hash mismatch"):
        loader.verify_and_get_path(models_dir, "qwen.safetensors")


def test_verify_directory_checks_all_safetensors_and_configs(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    qwen_dir = models_dir / "Qwen3-TTS-12Hz-0.6B-CustomVoice"
    tok_dir = qwen_dir / "speech_tokenizer"
    tok_dir.mkdir(parents=True)

    f1 = qwen_dir / "model.safetensors"
    f2 = qwen_dir / "config.json"
    f3 = tok_dir / "model.safetensors"
    f1.write_bytes(b"weights-main")
    f2.write_text('{"model_type": "qwen3_tts"}', encoding="utf-8")
    f3.write_bytes(b"weights-tok")

    lockfile = tmp_path / "models.lock"
    _write_lock(
        lockfile,
        {
            "Qwen3-TTS-12Hz-0.6B-CustomVoice/model.safetensors": compute_sha256(f1),
            "Qwen3-TTS-12Hz-0.6B-CustomVoice/config.json": compute_sha256(f2),
            "Qwen3-TTS-12Hz-0.6B-CustomVoice/speech_tokenizer/model.safetensors": compute_sha256(f3),
        },
    )

    loader = ModelLoader(lockfile)
    verified = loader.verify_directory(models_dir, "Qwen3-TTS-12Hz-0.6B-CustomVoice")
    assert verified == qwen_dir.resolve()

    # Adding an unverified weight or config fails closed
    extra = qwen_dir / "extra.safetensors"
    extra.write_bytes(b"untrusted")
    with pytest.raises(ModelVerificationError, match="not in models.lock"):
        loader.verify_directory(models_dir, "Qwen3-TTS-12Hz-0.6B-CustomVoice")
    extra.unlink()

    # Path traversal is blocked
    with pytest.raises(ModelVerificationError, match="escapes"):
        loader.verify_and_get_path(models_dir, "../models.lock")
