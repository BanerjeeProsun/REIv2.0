# Rei Voice & Turn Latency Report

This document records the measured baseline ("Before") and optimized ("After") latency and VRAM budget for Rei's voice-to-voice pipeline on Windows 11 (`NVIDIA GeForce RTX 4060 Laptop GPU`, 8188 MiB VRAM).

## 1. Architecture Summary

- **STT**: `faster-whisper` (`base`, English, `cuda`, `float16`, `local_files_only=True`) with `vad_parameters={"min_silence_duration_ms": 350, "speech_pad_ms": 200}` and launch `warmup()`.
- **VAD**: `webrtcvad` (aggressiveness `3`) + adaptive RMS room noise floor (`NOISE_FLOOR_INIT=0.005`, `SPEECH_FLOOR_RATIO=3.0`, `PLAYBACK_FLOOR_RATIO=6.0`, `PREROLL_CHUNKS=10` / `300 ms`), tuned endpoint silence `END_SILENCE_S = 0.36` (`360 ms`).
- **Fast Path**: `rei.models.fast_path` deterministically maps 30+ unambiguous single-intent commands (media playback, volume levels & presets, app open/close, system lock/power, dictation, URLs, memory facts) to `IntentProposal` JSON only, flowing through the standard `Parse -> Decide -> Confirm -> Grant -> Execute` pipeline.
- **Local Planner**: `LocalPlanner` (`Llama-3.2-1B-Instruct-Q4_K_M.gguf`, `n_ctx=4096`) defaults `n_gpu_layers=-1`, enables `LlamaRAMCache` (256 MiB KV prefix cache) over the split static `system` prompt + capability schema (`PromptBuilder.build_system_prefix`), and warms up at launch. *(Note: the base environment's `llama-cpp-python==0.3.35` wheel was built without CUDA offload (`gpu_offload: False`), so LLM generation in the observed run executed on CPU while `n_gpu_layers=-1` automatically engages GPU offload when a CUDA wheel is installed.)*
- **TTS Sidecar (Qwen3-TTS + Kokoro Fallback)**:
  - `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice` and `Qwen/Qwen3-TTS-Tokenizer-12Hz` run via `faster-qwen3-tts` (PyTorch CUDA graphs, `torch==2.11.0+cu128`) inside an isolated child process (`src/rei/tts_sidecar/`) supervised by `rei.app.supervisor.Supervisor` (`ProcessJobObject`) over `127.0.0.1` loopback binary PCM streaming.
  - Running in a separate process isolates PyTorch's CUDA/cuBLAS/cuDNN DLLs from `faster-whisper`'s CTranslate2 CUDA wheels.
  - All safetensors and config files are SHA-256 verified in `models.lock` via `ModelLoader.verify_directory()` before loading; `.pt`/`.pkl`/`.pickle`/`.pth` formats remain banned.
  - Automatic fallback to `kokoro-onnx` (`kokoro-v0_19.onnx` + `voices.bin`) and Windows SAPI5 (`pyttsx3`) if the sidecar fails to start or errors at runtime.
  - Per-frame RMS envelope (`FRAME_S = 0.05` -> `tts_rms`) is preserved for UI orb animation.
- **Cached Acknowledgements (`AckCache`)**: Pre-synthesised hash-tagged WAV clips in `%APPDATA%\Rei\ack_cache\` (keyed by `sha256(model_id|speaker|language|text)`) play in `< 0.1 ms` synthesis time.
- **Barge-In**: `VoiceLoop(..., barge_in_enabled=False)` and `Speaker(..., barge_in_enabled=False)` cancel active speech via `CancelToken` when enabled; disabled by default (`False`) until paired with software AEC.

### CustomVoice Speaker Options (`Qwen3-TTS-12Hz-0.6B-CustomVoice`)

| Speaker | Profile | Suitability for Rei |
|---|---|---|
| **`Serena`** *(Default)* | Warm, gentle young female voice | Best fit for conversational assistant replies and short confirmations |
| `Vivian` | Bright, crisp young female voice | Higher-energy alternative female assistant voice |
| `Aiden` | Sunny American male voice | Warm male assistant option |
| `Ryan` | Dynamic male voice with steady rhythm | Neutral male alternative |
| `Uncle_Fu` | Seasoned male voice, mellow timbre | Deeper male option |
| `Dylan` / `Eric` | Youthful Beijing / lively Chengdu male voices | Regional male options |
| `Ono_Anna` / `Sohee` | Playful Japanese / warm Korean female voices | Multilingual female options |

---

## 2. Observed Latency: Before vs After

Measured on `NVIDIA GeForce RTX 4060 Laptop GPU` (`scripts/bench_latency.py --real --iterations 3`):

| Stage / Path | Before (Baseline) | After (Optimized) | Speedup / Delta |
|---|---|---|---|
| **VAD Endpoint Silence (`END_SILENCE_S`)** | `600.0 ms` | `360.0 ms` | **-240.0 ms** per voice turn |
| **STT (`faster-whisper` `base`, CUDA `float16`)** | `152.73 ms` (1st) / `101.35–105.64 ms` (warm) | `101.52–138.50 ms` (`mean 110.01 ms`, `p50 104.76 ms`) | Warmed at launch; consistent ~`105 ms` |
| **Command Planning — Fast Path (`open notepad`, `set volume to 50`, `pause`)** | `6,457.53 – 18,089.15 ms` (cold/warm LLM) | **`0.07 – 1.72 ms`** (deterministic `IntentProposal`) | **~3,700x – 10,000x faster** |
| **Command Planning — LLM (`LocalPlanner` cold 1st turn)** | `18,089.15 ms` | Pre-warmed at launch (`5,081.13 ms` launch warmup) | Cold spike removed from 1st user turn |
| **Command Planning — LLM (`LocalPlanner` steady turn, CPU build)** | `6,457.53 – 13,942.46 ms` | `7,847.01 – 9,993.83 ms` (`LlamaRAMCache` + `n_threads`) | Consistent `< 10s` CPU bound (GPU offload ready via `n_gpu_layers=-1`) |
| **TTS — Cached Acknowledgement (`Done.`, `Paused.`)** | `284.81 ms` (Kokoro) | **`0.036 – 0.058 ms`** (`AckCache` hit) | **~4,900x faster** |
| **TTS — Full Sentence TTFA (First Audio Out)** | `2,879.44 ms` (Kokoro non-streaming) | **`538.89 – 562.43 ms`** (Qwen3-TTS CUDA-graph streaming, `chunk_size=8`) | **~5.2x faster TTFA** |
| **E2E Voice Command (Speech End -> First Audio Out, incl. STT + Fast Path + AckCache, excl. 360ms VAD tail)** | `~6,844 – 18,526 ms` | **`101.63 – 140.26 ms`** (`~462 – 500 ms` incl. 360ms VAD tail) | **~50x – 130x faster** |

### Launch Warm-Up Timings (Observed)

- `SpeechToText` (Whisper `base` CUDA load + warmup): `1,977.45 ms`
- `LocalPlanner` (Llama 1B load + KV prefix/grammar warmup): `1,469.34 ms` load + `5,081.13 ms` warmup
- `TtsSidecarClient` (`Qwen3-TTS-12Hz-0.6B-CustomVoice` CUDA graph capture + 12 `AckCache` phrases on first run): `31,925.85 ms` *(subsequent launches skip re-synthesising cached phrases already on disk)*

---

## 3. VRAM Budget (RTX 4060 8 GiB / 8,188 MiB)

Observed via `nvidia-smi` and PyTorch `torch.cuda.max_memory_allocated()` with **Whisper `base` (CUDA `float16`) + `LocalPlanner` + `Qwen3-TTS-12Hz-0.6B-CustomVoice` sidecar (CUDA graphs)** loaded simultaneously:

| Component | Observed GPU VRAM | Notes |
|---|---|---|
| Windows Desktop / Display baseline (`WDDM`) | `~1,009 MiB` | Baseline before Rei launch (`nvidia-smi`) |
| `faster-whisper` (`base`, `float16`, CUDA) | `~1,076 MiB` (incl. cuBLAS/cuDNN context) | Loaded in main `rei-core` process |
| `Qwen3-TTS-12Hz-0.6B-CustomVoice` + `Tokenizer-12Hz` | `2,387.42 MiB` peak tensor/graph alloc | Isolated `tts_sidecar` process (`torch.cuda.max_memory_allocated`) |
| **Total Observed GPU VRAM Used** | **`4,473 MiB / 8,188 MiB` (54.6%)** | Measured live via `nvidia-smi` during `bench_latency.py --real` |
| Remaining VRAM Headroom | **`3,715 MiB` free** | Sufficient headroom even when `llama-cpp-python` CUDA (`~900 MiB` for 1B Q4_K_M) is enabled (`~5,373 MiB / 8,188 MiB` projected total) |
