# Rei

An experimental, local-first AI layer for Windows 11.

**Current release [v3.0.0](https://github.com/BanerjeeProsun/REIv2.0/releases/tag/v3.0.0)** · **Next direction [Rei 4](docs/rei-4.md)** · **[Read the Architecture Bible, Edition 4.0](docs/Rei_Architecture_Bible_v4_0.pdf)**

## Where Rei is going

Imagine reading a report and saying “move this window left.” Rei should identify the window you meant, show a small preview when needed, verify the move and give the desktop back to you. You should be able to do the same thing from the keyboard without navigating a chat history.

Rei 4 is the proposed next major version. The [roadmap](docs/rei-4.md) describes an incremental migration of the existing Python core, Flutter shell and Windows integrations. The first milestone is a verified, read-only battery check from a temporary surface. Voice, context and more complex workflows follow their own test gates.

> **Development status**
> Edition 4.0 is a design document. The application version remains 3.0.0. There is no Rei 4 build or release date. Use a disposable development environment and synthetic inputs for evaluation. The current software can interact with real applications and data.

## What is in the v3 codebase

- **Desktop** - A Flutter Windows client with a tray icon, hotkey support, an animated orb, a command palette and a multi-page interface. See the [Windows integration notes](docs/windows-integration.md).
- **Core** - A Python process launched through `rei-core` with a local [WebSocket bridge](docs/bridge.md). A connected bridge and a ready speech engine are separate states.
- **Speech and reasoning** - Local voice activity detection and Whisper transcription, deterministic command matching, model adapters and optional speech synthesis. The Qwen speech worker has separate dependencies.
- **Actions** - Typed capability specifications, policy checks, confirmations and grant verification. A valid proposal can still describe the wrong task. Review the target and avoid sensitive operations.
- **Data** - Local SQLite stores and an activity journal. Some fields use Windows data protection. Treat local logs and stored data as sensitive. Cloud and connector integrations have separate data flows.

The [previous architecture document](docs/Rei_Architecture_Bible_v3_1.pdf) remains available for historical context. The [changelog](CHANGELOG.md) records release history.

## Running v3 from source

These instructions cover a developer checkout. The base dependency sync alone does not provide a full voice setup. Model assets, a populated local Whisper cache and separate speech-worker dependencies may be required. See [models.lock](models.lock) for the tracked asset manifest.

### Prerequisites
- **OS:** Windows 11
- **Python:** `>=3.11` with [`uv`](https://docs.astral.sh/uv/)
- **Flutter:** Flutter SDK (`>=3.x`) + Visual Studio C++ desktop workload (`flutter doctor`)
- **Hardware** - NVIDIA GPU with CUDA for accelerated STT and Qwen3-TTS. Test each fallback on your machine before relying on it.

### 1. One-Time Setup
```powershell
# Clone the repository and enter the repo root
git clone https://github.com/BanerjeeProsun/REIv2.0.git
cd REIv2.0

# From an x64 Visual Studio developer shell, sync the locked environment
uv sync --locked --all-extras

# Download and SHA-256 lock Qwen3-TTS models into `models/` (if not already present)
uv run --no-sync python scripts/download_qwen_tts.py
```

Leave provider keys unset for local evaluation. Review the active provider adapter and its terms before enabling any cloud integration.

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
2. After unlock, check the readiness indicators for typing, microphone and speech. Complete onboarding if prompted.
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
