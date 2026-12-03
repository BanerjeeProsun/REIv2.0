# Rei v2.0

Rei v2.0 is a local-first, privacy-obsessed AI operating layer for Windows. It acts as a hyper-fast intelligent bridge between your voice and your operating system. Built completely from scratch with a strict security architecture, Rei guarantees that model output is an intent, never an execution. 

Rei processes audio natively, thinks using a quantized local model, and executes typed capabilities securely, all without requiring an active internet connection or relying on a fragile cloud infrastructure.

## Deep Architectural Overview

The architecture of Rei v2.0 is designed around strict trust boundaries and explicit control flow. It ensures that arbitrary AI hallucinations cannot compromise the operating system.

### 1. The 8-Stage Execution Pipeline
Every user request or worker trigger goes through a deterministic, side-effect-free pipeline.
* Capture: Voice input is transcribed via local STT to a UserUtterance.
* Propose: The LLM processes the prompt and outputs a JSON intent proposal.
* Parse: The raw JSON is validated against strict Pydantic schemas. Invalid output halts the process.
* Decide: The Policy Engine evaluates the intent against security rules and issues a PolicyDecision (ALLOW, CONFIRM, DENY).
* Confirm: If required by policy, a UI dialog halts execution until the user manually approves the action.
* Grant: The Policy Engine mints a cryptographically bound, single-use GrantToken.
* Execute: The Capability Host validates the GrantToken and executes the typed python function.
* Report: The result is audited and spoken back to the user via TTS.

### 2. Hybrid Intelligence Routing
Rei utilizes a ModelRouter to ensure maximum resilience and speed.
* Cloud-Assisted Mode: Rei first attempts to route complex queries to a cloud NIM model (e.g., Llama 3.2 11B). A strict 5-second deadline is enforced.
* Seamless Local Fallback: If the cloud API fails, times out, or loses network connection, the ModelRouter instantly intercepts the error and routes the prompt to a local Llama 3.2 1B Instruct GGUF model. This guarantees that Rei never goes completely offline.

### 3. Hardware-Accelerated Voice Engine
The voice pipeline is fully local and runs concurrently to maintain low latency.
* Speech-to-Text: Powered by faster-whisper on the GPU. The engine uses a dynamic CUDA injector that automatically discovers NVIDIA cuBLAS libraries in the Python environment, preventing system PATH pollution. Strict hallucination filtering removes ghost transcriptions caused by static.
* Voice Activity Detection: WebRTC VAD is deployed with maximum aggressiveness (level 3) to prevent background noise from triggering continuous transcription loops.
* Text-to-Speech: Uses Qwen3-TTS (isolated CUDA sidecar) with Kokoro ONNX (`kokoro-onnx`) and Windows SAPI5 (`pyttsx3`) fallbacks for low-latency speech synthesis.

### 4. Zero-Password Secure Memory
Rei possesses long-term memory via a persistent SQLite database. To ensure total privacy, the database is encrypted at rest using the Windows Data Protection API (DPAPI).
* The encryption key is cryptographically bound to the user's active Windows logon session.
* External processes or unauthorized users cannot decrypt the memory store, even if they steal the physical database file.
* This allows Rei to safely store sensitive OAuth tokens and personal preferences without requiring a master password.

### 5. Decoupled Flutter Frontend & Headless Core (`rei-core`)
The desktop UI is built with Flutter (`flutter_ui/`) and communicates with the headless Python core (`rei-core`, entrypoint `rei.bridge.main:main`) over an authenticated loopback WebSocket (`127.0.0.1`, documented in `docs/bridge.md`).
* Dual-Theme Design System: Supports dark (*Midnight Hardware Gallery*) and light (*Paper / Ash*) themes defined in `design/tokens.json` with a custom GLSL shader Voice Orb (`flutter_ui/shaders/rei_orb.frag`).
* Windows Shell Integration: System tray, global hotkey (`Alt+Space` / `Ctrl+Shift+R`), toast notifications, single-instance guard, and Windows Hello session lock.

## Getting Started

Note: Development requires Windows 11, the `uv` package manager, Flutter (`>=3.x`), and an NVIDIA GPU (CPU fallback supported).

```bash
# Clone the repository
git clone https://github.com/BanerjeeProsun/REIv2.0.git

# Run the headless core (requires REI_BRIDGE_TOKEN)
uv run rei-core

# Or build and run the Flutter desktop UI (spawns rei-core automatically)
cd flutter_ui
flutter run -d windows
```
