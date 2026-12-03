# Codebase Cleanup Report (`lane/cleanup`)

**Base Commit:** `073c472` (`master`, after Phase 0 and Lanes A–D)  
**Scope:** Identify and remove confirmed dead files, retired PySide6/QML frontend code, unused dependencies, and unused lockfile entries while preserving `rei-core`, all active or tested scaffolds, `CODEBASE_AUDIT.md`, and `models/` weights.

---

## 1. Discovery Methodology & Evidence Sources

All candidates were verified before any deletion using four independent checks across `src/`, `tests/`, `scripts/`, `.github/`, `docs/`, `design/`, `flutter_ui/`, `pyproject.toml`, `models.lock`, `README.md`, and `launch_rei.vbs`:

1. **Repository Grep (`git grep`)**: Exact and regex searches for module names, dependency import names, file paths, and model filenames.
2. **Python AST & Import-Graph Scan**: Parsed all `.py` files under `src/`, `tests/`, and `scripts/` via Python `ast` to compute inbound module imports, imported top-level packages, and external AST `Name`/`Attribute` references for every symbol.
3. **Package Reverse-Dependency Inspection (`importlib.metadata`)**: Checked every dependency in `pyproject.toml` against `.venv` distribution metadata to separate direct `rei` dependencies from transitive runtime requirements (such as `onnxruntime` and `python-dotenv`).
4. **Flutter Asset & Source Scan**: Verified every file under `flutter_ui/assets/` and `flutter_ui/lib/` is referenced in `flutter_ui/lib/`, `flutter_ui/test/`, or `flutter_ui/pubspec.yaml`.

Note: `vulture` is not installed in `.venv`, so the custom Python AST + import-graph scanner was used in its place.

---

## 2. Deleted Items (Zero Remaining References / Retired QML Stack)

| Category | Target | Concrete Evidence | Action Taken |
|---|---|---|---|
| **QML / PySide6 UI Package** | `src/rei/ui/` (`app.py`, `models.py`, `qml/**` — 52 files) | Superseded by `flutter_ui/` (verified in Lane B & integrated `master` `073c472`). `git grep` + AST import scan found inbound imports **only** in `src/rei/main.py` and `tests/unit/test_qml_load.py`. | **Deleted** (`git rm -r src/rei/ui`) |
| **QML GUI Entrypoint** | `src/rei/main.py` | Top-level imports `PySide6.QtWidgets.QApplication`, `qasync.QEventLoop`, and `rei.ui.app.ReiUI`. Zero inbound imports anywhere in `src/`, `tests/`, or `scripts/`; referenced only by `launch_rei.vbs` and `README.md`. Headless core entrypoint `rei-core = "rei.bridge.main:main"` is preserved. | **Deleted** (`git rm src/rei/main.py`) |
| **QML-Only Test** | `tests/unit/test_qml_load.py` | Guarded by `pytest.importorskip("PySide6")` and imports `rei.ui.app.ReiUI` to load `Main.qml` offscreen. Superseded by `flutter_ui/test/` (`bridge_protocol_test.dart`, `rei_app_widget_test.dart`, `theme_and_store_test.dart`). | **Deleted** (`git rm tests/unit/test_qml_load.py`) |
| **Stale QML Launcher** | `launch_rei.vbs` | Hardcoded personal path (`C:\Users\Prosun\Desktop\Work\REIv2.0`) running `uv run python src\rei\main.py`. Zero references in `src/`, `tests/`, `scripts/`, `.github/`, or `docs/`. | **Deleted** (`git rm launch_rei.vbs`) |
| **Retired UI Dependencies** | `pyside6>=6.11.2`, `qasync>=0.28.0` in `pyproject.toml` (+ `uv.lock`) | Only imported in `src/rei/ui/`, `src/rei/main.py`, and `tests/unit/test_qml_load.py`. (`tests/unit/test_bridge.py` retains its negative `sys.modules` assertion ensuring `PySide6` and `qasync` are never imported by `rei-core`.) | **Removed** from `pyproject.toml` and synced `uv.lock` |
| **Unused Dependencies** | `aiosqlite>=0.22.1`, `pyautogui>=0.9.54` in `pyproject.toml` (+ `uv.lock`) | AST scan + `git grep` across `src/`, `tests/`, `scripts/`, `.github/`, and `docs/` found **0 imports** and **0 text hits**. `importlib.metadata` confirmed only `rei` required them. Persistence uses stdlib `sqlite3` (`src/rei/memory/store.py`, `src/rei/system/reminders.py`) and OS input uses Win32 `ctypes` `SendInput` (`src/rei/capabilities/builtin/_win_input.py`). Updating `uv.lock` also pruned their unused transitive tree (17 packages total, including `pillow` which has 0 `PIL` imports). | **Removed** from `pyproject.toml` and synced `uv.lock` |
| **Unused Lockfile Entry** | `silero_vad.onnx` in `models.lock` | `git grep` across `src/`, `tests/`, `scripts/`, `.github/`, `docs/`, and `flutter_ui/` found **0 references** outside `models.lock` (`CODEBASE_AUDIT.md §4.3` also noted it is unused). `src/rei/voice/vad.py` uses `webrtcvad`, and `src/rei/voice/stt.py` uses `faster-whisper`'s `vad_filter=True`. Note: `/models/` is gitignored and `models/silero_vad.onnx` was left untouched on disk. | **Removed** entry from `models.lock` |

---

## 3. Updated Files

| File | Update Summary |
|---|---|
| `README.md` | Replaced outdated PySide6/QML UI section, `uv run python -m rei.main` command, and outdated roadmap bullets with the implemented Flutter desktop UI (`flutter_ui/`), `rei-core` (`rei.bridge.main:main`) WebSocket bridge, and Qwen3-TTS sidecar + Kokoro/pyttsx3 fallback. |
| `.github/workflows/ci.yml` | Extended `ruff check` and `mypy` steps to cover `src tests scripts` (matching project gates without weakening any Python check) and added a `flutter` Windows CI job (`flutter pub get`, `flutter analyze`, `flutter test`, `flutter build windows`). |

---

## 4. Kept Scaffolds & Preserved Assets (Explicitly Retained)

Per project rules, all used or tested scaffolds and architectural documents were **kept**:

| Item | Status / Evidence |
|---|---|
| `src/rei/bridge/` (`main.py`, `runtime.py`, `websocket.py`, `protocol.py`, `lifecycle.py`) | Active headless core runtime (`rei-core`) and WebSocket bridge to Flutter UI; extensively tested in `tests/unit/test_bridge.py`. |
| `src/rei/tts_sidecar/` (`__main__.py`, `client.py`, `protocol.py`, `server.py`) | Active Qwen3-TTS CUDA sidecar wired into `TextToSpeech` and `build_headless_runtime`; tested in `tests/unit/test_tts_sidecar.py`. |
| `src/rei/system/` (`app_index.py`, `auth.py`, `clipboard.py`, `display.py`, `files_search.py`, `reminders.py`, `screenshot.py`, `sysinfo.py`, `windows.py`) | Active Windows integration services wired into `capabilities/builtin` and `bridge/runtime.py`; tested in `tests/unit/test_windows_capabilities.py`, `test_app_index.py`, `test_system_auth.py`. |
| `src/rei/app/` (`job_object.py`, `single_instance.py`, `supervisor.py`) | `ProcessJobObject` and `enforce_single_instance` are wired into `rei.bridge.lifecycle.CoreLifecycle` and tested in `tests/unit/test_bridge.py`; `Supervisor` is retained as a process-supervision scaffold. |
| `src/rei/host/api.py` | Tested directly by `tests/unit/test_api.py` (`test_api_hardening`). |
| `src/rei/ipc/` (`__init__.py`, `client.py`, `messages.py`, `server.py`) | Retained named-pipe IPC scaffold (contains `PipeServer`/`PipeClient`/`IPCMessage` Pydantic models). |
| `src/rei/workers/__init__.py` | Retained worker package scaffold (`Origin.WORKER` policy paths remain active and tested). |
| `src/rei/models/manager.py` | `ModelManager` GPU VRAM budget scaffold; tested in `tests/unit/test_model_adapter.py`. |
| `src/rei/confirm/broker.py` (`UIClientWired`) | Retained and tested in `tests/unit/test_confirm_voice.py` (uses duck-typed backend callbacks, zero Qt imports). |
| `scripts/` (`bench_latency.py`, `download_qwen_tts.py`, `hash_models.py`) | `bench_latency.py` is tested in `tests/unit/test_bench_latency.py` and cited in `docs/latency.md`; `download_qwen_tts.py` and `hash_models.py` maintain `models.lock`. |
| `docs/` & `design/` | Kept `docs/Rei_Architecture_Bible_v3_1.pdf`, `docs/bridge.md`, `docs/design-dark.md`, `docs/latency.md`, `docs/windows-integration.md`, `design/DESIGN.md`, `design/tokens.json`. |
| `CODEBASE_AUDIT.md` & `models/` | `CODEBASE_AUDIT.md` (untracked reference) and gitignored `models/` weights (including `models/silero_vad.onnx` on disk) left untouched. |

---

## 5. Uncertain Items (Kept, Not Deleted)

The following items had zero direct inbound Python imports or zero external symbol references in static scans, or exist as transitive/runtime dependencies, and were **retained** for safety:

1. **`src/rei/demo.py`**: Standalone terminal demo (`python -m rei.demo`). Has 0 inbound imports in `src/`, `tests/`, and `scripts/`, but provides a useful CLI harness against `LocalPlanner`/`FakeModel` and passes `ruff` + `mypy`.
2. **`models.lock` entry `voices.json`**: Has 0 direct string references in `src/`, `tests/`, or `scripts/` (code passes `voices.bin` to `kokoro_onnx.Kokoro`). Kept in `models.lock` in case `kokoro-onnx` or tooling expects it alongside `voices.bin`.
3. **Transitive / Environment Dependencies in `pyproject.toml`**:
   - `onnxruntime>=1.30.0`: 0 direct `import onnxruntime` in `src/`, but directly required at runtime by `faster-whisper` and `kokoro-onnx`; keeping the explicit minimum version avoids breaking ONNX inference.
   - `setuptools<70`: 0 direct `import` in `src/`, but **required at runtime** because `webrtcvad` executes `import pkg_resources` at module import time.
   - `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`: 0 Python imports, but required at runtime by `src/rei/voice/stt.py` (which injects `nvidia/cublas/bin` and `nvidia/cudnn/bin` into `PATH` for CTranslate2 CUDA).
   - `pydantic-settings>=2.0.0`: 0 direct `import` in `src/`, required transitively by `llama-cpp-python`.
   - `python-dotenv>=1.2.3`: After removing `src/rei/main.py`, 0 `dotenv` imports remain in `src/`, though `pydantic-settings` depends on it and `.env` loading may be desired for `NIM_API_KEY` or bridge configuration.
4. **Retained Low/Zero-External-Ref Symbols & Scaffolds**:
   - `src/rei/app/supervisor.py`: `Supervisor`, `ChildProcess` (0 external refs).
   - `src/rei/ipc/*`: `PipeServer`, `PipeClient`, `IPCAuthError`, `IPCMessage`, `SubmitTurnRequest`, `ConfirmRequest`, `ConfirmResponse`, `CancelRequest` (0 external refs).
   - `src/rei/confirm/broker.py`: `ConfirmationTimeoutError`, `ConfirmationRejectedError`, `UIClientWired.prompt_click_with_review`, `UIClientMock.prompt_click_with_review` (protocol/interface completeness).
   - `src/rei/connectors/base.py:ConnectorState`, `src/rei/connectors/music.py:MusicProvider`, `src/rei/connectors/spotify.py:wait_for_code`, `src/rei/core/orchestrator.py:PipelineError`, `src/rei/models/local_planner.py:LocalPlannerError`, `src/rei/models/nim_planner.py:NIMPlannerError`, `src/rei/capabilities/registry.py:InvalidCapabilitySpecError`, `src/rei/voice/capture.py:AudioCaptureError`, `src/rei/voice/stt.py:STTError`, `src/rei/voice/tts.py:TTSError`, `src/rei/voice/vad.py:VADError`.
   - `src/rei/egress/anonymizer.py`: `Vault.placeholder_for`, `ScrubStats`; `src/rei/egress/redactor.py:Redactor.redact_string`; `src/rei/egress/socket_guard.py:GuardedSocket.connect_ex`.
   - `src/rei/voice/player.py`: `MusicPlayer.toggle`, `MusicPlayer.set_volume`; `src/rei/voice/speaker.py`: `Speaker.set_barge_in_enabled`; `src/rei/voice/tts.py`: `TextToSpeech.play_stream`; `src/rei/system/reminders.py`: `ReminderStore.start_polling`; `src/rei/capabilities/builtin/_win_input.py`: `is_candidate`, `KEYBDINPUT`, `paste_text`.
   - `flutter_ui/` assets & Dart files: Scan of `flutter_ui/assets/` and `flutter_ui/lib/` found **0 unused assets** and **0 unused Dart files**.
