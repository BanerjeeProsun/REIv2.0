# Rei v3.0

Rei v3.0 is a local-first, privacy-obsessed AI operating layer for Windows 11. It acts as a fast, capability-gated bridge between your voice and your operating system. Built with strict trust boundaries, Rei guarantees that model output is an intent proposal, never a direct execution.

Rei processes audio locally (`faster-whisper` + `Qwen3-TTS` / `kokoro-onnx`), plans using a local quantized model (`Llama-3.2-1B-Instruct`) or anonymized cloud routing, and executes typed capabilities securely behind HMAC-signed single-use `GrantToken`s and `GuardedSocket` egress control.

## Deep Architectural Overview

The architecture of Rei v3.0 is designed around strict trust boundaries and explicit control flow. It ensures that arbitrary AI hallucinations cannot compromise the operating system.

### 1. The 8-Stage Execution Pipeline
Every user request or worker trigger goes through a deterministic, side-effect-free pipeline.
* Capture: Voice input is transcribed via local STT to a UserUtterance.
* Propose: Deterministic fast-path rules or the LLM output a JSON intent proposal.
* Parse: The raw JSON is validated against strict Pydantic schemas. Invalid output halts the process.
* Decide: The Policy Engine evaluates the intent against security rules and issues a PolicyDecision (ALLOW, CONFIRM, DENY).
* Confirm: If required by policy, a UI dialog halts execution until the user approves (R2 voice/click, R3 strict click).
* Grant: The Policy Engine mints a cryptographically bound, single-use GrantToken.
* Execute: The Capability Host validates the GrantToken and executes the typed Python function.
* Report: The result is audited (`audit.jsonl`) and spoken back to the user via TTS.

### 2. Hybrid Intelligence Routing
Rei utilizes a ModelRouter to ensure maximum resilience and speed.
* Cloud-Assisted Mode: Rei scrubs PII/secrets locally and routes complex queries to a cloud NIM model (e.g., Llama 3.2 11B) with a strict deadline.
* Seamless Local Fallback: If the cloud API fails, times out, or loses network connection, the ModelRouter falls back to the local Llama 3.2 1B Instruct GGUF model (`n_gpu_layers=-1` + KV prefix cache).

### 3. Hardware-Accelerated Voice Engine
The voice pipeline is fully local and runs concurrently to maintain low latency.
* Speech-to-Text: Powered by `faster-whisper` on GPU (CUDA `float16`, CPU `int8` fallback) with automatic cuBLAS/cuDNN discovery and hallucination filtering.
* Voice Activity Detection: WebRTC VAD (aggressiveness level 3) + adaptive RMS floor (`END_SILENCE_S = 0.36`).
* Text-to-Speech: Uses `Qwen3-TTS` (`faster-qwen3-tts` inside an isolated `Supervisor`-managed CUDA sidecar process) with `AckCache` instant acknowledgements and automatic `kokoro-onnx` / Windows SAPI5 (`pyttsx3`) fallbacks.

### 4. Zero-Password Secure Memory
Rei possesses long-term memory via a persistent SQLite database encrypted at rest using the Windows Data Protection API (DPAPI).
* The encryption key is cryptographically bound to the user's active Windows logon session.
* External processes or unauthorized users cannot decrypt the memory store, even if they steal the physical database file.
* Tainted reads (e.g. clipboard, documents) are blocked from writing to persistent memory (`MEM-01`).

### 5. Decoupled Flutter Frontend & Headless Core (`rei-core`)
The desktop UI is built with Flutter (`flutter_ui/`) and communicates with the headless Python core (`rei-core`, entrypoint `rei.bridge.main:main`) over an authenticated loopback WebSocket (`127.0.0.1`, documented in `docs/bridge.md`).
* Dual-Theme Design System: Dark (default), Light, and Follow-System modes defined in `design/tokens.json` with a custom GLSL shader Voice Orb (`flutter_ui/shaders/rei_orb.frag`).
* Windows Shell Integration: System tray (Show/Hide/Quit), configurable global push-to-talk hotkey, opt-in start-at-logon, toast notifications, single-instance focus, and fail-closed Windows Hello session lock.

## How to Run Rei

### Prerequisites
- **OS:** Windows 11
- **Python:** `>=3.11` with [`uv`](https://docs.astral.sh/uv/)
- **Flutter:** Flutter SDK (`>=3.x`) + Visual Studio C++ desktop workload (`flutter doctor`)
- **Hardware (recommended):** NVIDIA GPU with CUDA for accelerated STT & Qwen3-TTS (CPU/Kokoro/SAPI5 fallbacks are automatic)

### 1. One-Time Setup
```powershell
# Clone the repository and enter the repo root
git clone https://github.com/BanerjeeProsun/REIv2.0.git
cd REIv2.0

# Install the local `rei` package (`rei-core` entrypoint) into `.venv`
uv pip install --no-deps -e .

# Download and SHA-256 lock Qwen3-TTS models into `models/` (if not already present)
uv run --no-sync python scripts/download_qwen_tts.py
```

*(Optional)* Add `NIM_API_KEY=...` to `.env` if you plan to use Cloud-Assisted mode.

### 2. Build and Launch the Assistant (1-Click)
Build the Flutter Windows desktop client once:

```powershell
cd flutter_ui
flutter build windows
cd ..
```

Then launch Rei using any of these methods (no terminal or manual `PATH` needed — `rei_ui.exe` automatically locates `.venv\Scripts\rei-core.exe` and `models/`):
- **Repo launcher:** Double-click `Rei.cmd` (or run `.\Rei.cmd`)
- **Direct binary:** Double-click `flutter_ui\build\windows\x64\runner\Release\rei_ui.exe`
- **Start Menu / Autostart:** Launch **Rei** from the Windows Start Menu, or toggle **Start at Logon** in Settings

On launch:
1. Rei starts in the **Locked** state and triggers **Windows Hello / PIN** verification.
2. Once unlocked, Rei speaks your display name (default `Prosun`) and opens the UI (or onboarding on first run).
3. Use `Ctrl+1..6` to switch pages, `Ctrl+K` for the capability command palette, and `Esc` to interrupt speech/actions.

### 3. Development Launch & Headless Core
- **Dev UI run:** Ensure `models/` and `models.lock` are accessible or pass working directory as repo root; or run `flutter run -d windows` from `flutter_ui/` (note: for full model loading when running directly from `flutter_ui/`, keep `rei-core` in `.venv\Scripts` on `PATH` and run from repo root).
- **Standalone headless core (`rei-core`):**
  ```powershell
  $env:REI_BRIDGE_TOKEN = "your-32-byte-hex-token"
  uv run --no-sync rei-core
  ```
  Prints `{"port": N}` on stdout once the loopback WebSocket server is ready.

### 4. Verification Gates
```powershell
uv run --no-sync ruff check src tests scripts
uv run --no-sync mypy src tests scripts
uv run --no-sync lint-imports
uv run --no-sync pytest tests -q

cd flutter_ui
flutter analyze
flutter test
flutter build windows
```
