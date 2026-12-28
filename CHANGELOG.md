# Changelog

## Unreleased | Rei 4 planning

- Published the [Architecture Bible, Edition 4.0](docs/Rei_Architecture_Bible_v4_0.pdf) and [migration roadmap](docs/rei-4.md) for an in-place Windows experience with voice and keyboard control.
- Documented the proposed milestones, automated test specifications, manual checks and release criteria. Implementation and sign-off remain pending.
- This documentation update leaves the application at v3.0.0 and preserves the previous architecture document.

## v3.0.0 — Rei v3.0 (2026-12-04)

Major release migrating Rei's desktop frontend from PySide6/QML to Flutter, introducing an isolated Qwen3-TTS CUDA sidecar, tightening security/egress boundaries, adding native Windows 11 authentication and capabilities, and reducing end-to-end voice latency.

### New Features

- **Decoupled Flutter Desktop UI & Headless `rei-core` Bridge**
  - Replaced PySide6/QML with a native Windows Flutter desktop client (`flutter_ui/`, `rei_ui.exe`, min window `880x600`) communicating exclusively over a `127.0.0.1`-only authenticated WebSocket bridge (`rei-core` / `rei.bridge.main:main`, `REI_BRIDGE_TOKEN`, `{v:1, type, id, ts, payload}` envelope, parent-PID watchdog, `ProcessJobObject`, single-instance lock).
  - Full parity across all 6 pages (**Chat**, **Activity**, **Capabilities**, **Connectors**, **Memory**, **Settings**), **Privacy Mode** dialog, **R2/R3 Confirmation** dialogs, **First-Run Onboarding**, **`Ctrl+K` Command Palette**, **`Ctrl+1..6` / `Esc`** shortcuts, and plain-language `error.user_message` surfacing.
  - **Dual-Theme Design System (`design/tokens.json`)**: Flat, hairline-bordered editorial UI with **Dark** (default), **Light**, and **Follow System** `ThemeMode` persistence (`Segoe UI Variable Display/Text` with bundled `Inter` fallback).
  - **Custom GLSL Aurora Orb (`shaders/rei_orb.frag`)**: Monochrome fluid orb with faint accent-blue edge, 60fps interpolated `mic_rms`/`tts_rms` reactivity across `idle`/`listening`/`thinking`/`speaking`/`locked` states, `CustomPainter` fallback, and `reduceMotion` toggle.
  - **1-Click Launch**: Automatic repo-root and `.venv\Scripts\rei-core.exe` discovery from `rei_ui.exe` plus `Rei.cmd`.

- **Qwen3-TTS CUDA Sidecar & Low-Latency Voice Pipeline (`docs/latency.md`)**
  - Integrated `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice` (`Serena` default speaker) and `Qwen/Qwen3-TTS-Tokenizer-12Hz` via `faster-qwen3-tts` in an isolated `Supervisor`-managed child process (`src/rei/tts_sidecar/`), avoiding CUDA DLL conflicts with `faster-whisper` and automatically falling back to `kokoro-onnx` / `pyttsx3` on failure.
  - Added `scripts/download_qwen_tts.py` and SHA-256 verification for all safetensors/config files in `models.lock` (`ModelLoader.verify_directory()`), keeping `.pt`/`.pkl` banned.
  - Expanded deterministic fast-path planning (`src/rei/models/fast_path.py`) to 30+ commands emitting `IntentProposal`s only into `Parse -> Decide -> Confirm -> Grant -> Execute`.
  - Added hash-tagged `AckCache` instant acknowledgements, `END_SILENCE_S = 0.36` VAD tuning, sentence-level streaming TTS, `LlamaRAMCache` + `n_gpu_layers=-1` + launch `warmup()`, and opt-in `barge_in_enabled` (default `False`).
  - Measured on RTX 4060 (8 GiB VRAM): `538.89–562.43 ms` Qwen3-TTS streaming TTFA, `101.63–140.26 ms` fast-path + `AckCache` e2e, and `4,473 / 8,188 MiB` peak GPU VRAM.

- **Windows 11 Integration & New Capabilities (`docs/windows-integration.md`)**
  - **Fail-Closed Windows Hello Session Lock**: Python-side WinRT `UserConsentVerifier` (`src/rei/system/auth.py`). `rei-core` starts in `locked`, rejects non-auth requests until verification passes, and speaks only the user's `display_name` (default `"Prosun"`) on unlock.
  - **Desktop Shell (`flutter_ui/lib/platform/`)**: System tray (Show/Hide/Quit), configurable global push-to-talk hotkey, opt-in HKCU Run start-at-logon, Windows toast notifications, and single-instance window focusing.
  - **12 New Registered Capabilities (`R0`–`R3`)**: Start Menu app discovery (`StartMenuIndex` for `apps.open`), `clipboard.read` (`TaintType.CLIPBOARD`) / `clipboard.write`, `system.screenshot`, `window.manage` (minimize/maximize/restore/snap), `reminders.create` / `reminders.list` / `reminders.cancel` (`R3`), `system.info`, `system.brightness` / `system.dark_mode`, and bounded user-folder `files.search` (`TaintType.DOCUMENT`) / `files.open`.

### Fixes & Hardening

- **Memory (`memory.remember` / `memory.delete`)**: Fixed `AttributeError` crash in `memory.remember` by routing through `MemoryStore.write` with `PolicyContext`, enforcing `MEM-01` (`allow_when_tainted=False`), and adding thread-safe `MemoryStore.delete()` + `memory.delete`.
- **Egress (`files.download` / `EgressGate`)**: Routed `files.download` through `EgressGate.stream_download` (hop-by-hop redirect validation, allowlist, SHA-256, audit), removed the `.importlinter` exception for `rei.capabilities.builtin.files`, and replaced the `EgressGate.send` mock with real `httpx.AsyncClient` egress.
- **URL Policy (`[url_policy]`)**: Loaded `blocklist.txt` in `load_policy_config()` and enforced `https`-only schemes, blocked TLDs, blocked hosts, and `max_length` purely inside `PolicyEngine.decide()` for `web.open_url` and `files.download`.
- **Audit & Activity Feed**: Wired `AuditLogWriter` into `Orchestrator`, `EgressGate` (replacing `print("Ledger record...")` calls), and the live bridge `activity` feed.
- **Process Management & Policy Config**: Implemented real Win32 `apps.close` (`WM_CLOSE` first with `TerminateProcess` fallback, PID tracking from `apps.open`, zero `subprocess`/`taskkill`) and updated `[preauthorise]` in `src/rei/policy/policy.toml` to valid capability IDs.
- **Cleanup (`docs/cleanup-report.md`)**: Removed retired `src/rei/ui/`, `src/rei/main.py`, `launch_rei.vbs`, `tests/unit/test_qml_load.py`, `pyside6`, `qasync`, `aiosqlite`, `pyautogui`, and the unused `silero_vad.onnx` entry from `models.lock`; updated `README.md` and `.github/workflows/ci.yml`.
