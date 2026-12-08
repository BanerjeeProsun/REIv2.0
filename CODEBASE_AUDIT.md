# Rei v2.0 (Package `rei` v3.0.0) — Full Codebase, Full-Stack & Design Language Audit

**Audit Date:** 2026-12-03  
**Repository Root:** `c:\Users\Prosun\Desktop\Work\REIv2.0`  
**Target Platform:** Windows 11 (Python `>=3.11`, NVIDIA CUDA + CPU fallback)  
**UI Reality Check:** The current frontend is implemented in **PySide6 + Qt Quick (QML)**, **not Flutter** (there is no Dart/Flutter code anywhere in the repository). Section 7 provides a complete **Flutter Design System Specification** translating Rei's audited design tokens, typography, motion, and components into idiomatic Flutter (`ThemeData`, `ThemeExtension`, and widget specs).

---

## 1. Executive Summary & Verification Snapshot

Rei v2.0 is a local-first, privacy-focused desktop voice and text AI assistant for Windows built around a deterministic **8-stage execution pipeline** (`Capture -> Propose -> Parse -> Decide -> Confirm -> Grant -> Execute -> Report`) with strict separation between model intent proposals and OS capability execution.

### CI & Static Analysis Verification (Observed Run)

All four CI checks defined in `.github/workflows/ci.yml` were executed against the repository during this audit and passed:

| Check | Command | Result | Scope |
|---|---|---|---|
| Linter & Security (Bandit subset `S`) | `uv run ruff check src tests` | **Passed** (`exit 0`) | `src`, `tests` |
| Static Type Checking (`strict = true`) | `uv run mypy src tests` | **Passed** (`exit 0`) | 116 source files |
| Architectural Boundary Contracts | `uv run lint-imports` | **Passed** (`exit 0`, 5 kept, 0 broken) | 149 files, 437 dependencies |
| Test Suite | `uv run pytest tests -q` | **Passed** (`exit 0`, 172 passed, 1 warning) | Unit + Egress tests (`webrtcvad` `pkg_resources` deprecation warning) |

---

## 2. Full-Stack Technology Matrix

| Layer | Technology / Library | Purpose & Implementation Details | Source Files |
|---|---|---|---|
| **Language & Packaging** | Python `>=3.11`, `uv`, `hatchling` | Managed via `pyproject.toml` and `uv.lock`; project version `3.0.0` | `pyproject.toml` |
| **Desktop UI Runtime** | `pyside6>=6.11.2`, Qt Quick (QML), `Basic` QQuickStyle | Hardware-accelerated QML UI (`ApplicationWindow`), 6 pages + modal dialogs + `QAbstractListModel` bridges | `src/rei/ui/app.py`, `src/rei/ui/models.py`, `src/rei/ui/qml/` |
| **Event Loop Bridge** | `qasync>=0.28.0` + `asyncio` | Unifies Qt GUI event loop with Python `asyncio` coroutines (`QEventLoop(app)`) | `src/rei/main.py` |
| **Local LLM Planner & Formatter** | `llama-cpp-python>=0.3.35` (`Llama-3.2-1B-Instruct-Q4_K_M.gguf`) | Grammar-constrained (`GBNF` via JSON Schema) local intent planner (`n_ctx=4096`) and PII span detector (`LocalFormatter`) | `src/rei/models/local_planner.py`, `src/rei/models/formatter.py` |
| **Cloud LLM Planner** | NVIDIA NIM (`meta/llama-3.2-11b-vision-instruct`) via `httpx` | OpenAI-compatible chat completions endpoint (`integrate.api.nvidia.com`) gated by `EgressGate` and anonymized via `Vault`; requires `NIM_API_KEY` | `src/rei/models/nim_planner.py`, `src/rei/models/router.py` |
| **Speech-to-Text (STT)** | `faster-whisper>=1.2.1`, `nvidia-cublas-cu12`, `nvidia-cudnn-cu12` | Whisper `base` English-only (`device="cuda"`, `compute_type="float16"` with CPU `int8` fallback), `local_files_only=True`, hallucination & confidence filtering | `src/rei/voice/stt.py` |
| **Voice Activity Detection (VAD)** | `webrtcvad>=2.0.10` + adaptive RMS energy gate | Level-3 aggressiveness + adaptive room noise floor (`NOISE_FLOOR_INIT=0.005`, `SPEECH_FLOOR_RATIO=3.0`, `PLAYBACK_FLOOR_RATIO=6.0`) | `src/rei/voice/vad.py`, `src/rei/voice/loop.py` |
| **Text-to-Speech (TTS)** | `kokoro-onnx>=0.6.1` (`kokoro-v0_19.onnx` + `voices.bin`), `pyttsx3>=2.99` fallback | 24 kHz neural TTS (`af_maple`) with per-frame RMS amplitude envelope (`FRAME_S=0.05`) driving the UI orb; falls back to Windows SAPI5 | `src/rei/voice/tts.py`, `src/rei/voice/speaker.py` |
| **Audio I/O & Music Playback** | `sounddevice>=0.5.6`, `numpy>=2.4.6`, `yt-dlp>=2026.8.19` | Mic capture, TTS output, in-app YouTube audio stream player (`MusicPlayer`), volume ducking during turns | `src/rei/voice/capture.py`, `src/rei/voice/player.py`, `src/rei/egress/yt.py`, `src/rei/egress/stream.py` |
| **Windows OS Automation** | `pywin32>=312`, `pycaw>=20260927`, `pyautogui>=0.9.54`, `ctypes` (`user32`, `kernel32`) | Volume control (`pycaw`), media keys, window focus/text injection (`_win_input.py`), workstation lock, shutdown/restart | `src/rei/capabilities/builtin/*.py` |
| **Encrypted Memory & Secrets** | `sqlite3` + Windows DPAPI (`win32crypt`), `keyring>=25.7.0` | DPAPI-encrypted SQLite (`%APPDATA%\Rei\rei.db`), Windows Credential Manager (`service="ReiAssistant"`) for email/Spotify tokens | `src/rei/memory/store.py`, `src/rei/config/secrets.py` |
| **Validation & Security** | `pydantic>=2.0.0`, `hmac` + `sha256` grants, `socket.socket` monkey-patch | Strict Pydantic schemas (`extra="forbid"`, `strict=True`), single-use HMAC-SHA256 `GrantToken`s, `GuardedSocket` egress firewall | `src/rei/policy/`, `src/rei/host/verify.py`, `src/rei/egress/` |
| **Model Integrity** | SHA-256 lockfile (`models.lock`) | Verifies GGUF & ONNX hashes before load and bans `.pkl`/`.pt`/`.pickle` | `src/rei/models/loader.py`, `scripts/hash_models.py` |
| **Quality & Architecture Tooling** | `ruff`, `mypy`, `import-linter`, `pytest`, `pytest-asyncio` | GitHub Actions CI on `windows-latest` (`Python 3.11`) | `.github/workflows/ci.yml`, `.importlinter` |

---

## 3. Architecture & Trust Boundaries

### 3.1 Enforced Architectural Contracts (`.importlinter`)

1. **`network-only-in-egress`**: Forbids `httpx`, `requests`, `urllib3`, `aiohttp` anywhere in `rei` except:
   - `rei.models.nim_planner -> httpx`
   - `rei.egress.gate -> httpx`
   - `rei.egress.spotify_http -> httpx`
   - `rei.capabilities.builtin.files -> httpx` *(audit finding: bypasses `EgressGate`)*
2. **`no-subprocess`**: Forbids `subprocess` everywhere in `rei` except `rei.app.job_object`, `rei.app.supervisor`, and `rei.capabilities.builtin.apps`.
3. **`policy-is-pure`**: `rei.policy` cannot import `rei.models`, `rei.egress`, `rei.host`, `subprocess`, or `socket`.
4. **`capabilities-no-models`**: `rei.capabilities` cannot import `rei.models`.
5. **`core-no-side-effects`**: `rei.core` cannot import `rei.capabilities.builtin`.

### 3.2 The 8-Stage Execution Pipeline (`src/rei/core/orchestrator.py`)

Every voice or typed request enters `main.py:route_input()` -> `run_turn()` -> `Orchestrator.process_turn()`:

1. **Capture**: Trims utterance (`_capture`), or handles voice confirmation / wake-word / interrupt gating (`rei.voice.wake.gate_voice`, `strip_wake_word`) before starting a turn.
2. **Propose**:
   - Fast-path regex media shortcut (`_MEDIA_SHORTCUT` -> `media.control`) skips the LLM for unambiguous commands (`pause`, `stop`, `resume`, `next`, `skip`, `previous`).
   - Otherwise `ModelRouter` selects:
     - `LOCAL_ONLY` / `LOCAL_PLUS_WEB` -> `LocalPlanner` (`Llama-3.2-1B-Instruct-Q4_K_M.gguf`) with registry-derived JSON schema grammar (`PromptBuilder.planner_schema`).
     - `CLOUD_ASSISTED` -> `Anonymizer.scrub()` + `LocalFormatter.detect_spans()` -> `Anonymizer.apply_spans()` -> `CloudAssistedPlanner` (NVIDIA NIM). On any `FormatterError`, fails closed to `LocalPlanner`; on cloud error, falls back to `LocalPlanner`.
3. **Parse & Ground**: `IntentParser.parse()` validates up to 3 `IntentProposal` objects (`max_intents_per_turn = 3`), deduplicates them, runs `_ground_intents()` on small-model output to drop hallucinated actions lacking utterance keyword/enum support, and rehydrates `Vault` placeholders locally.
4. **Decide (`PolicyEngine.decide`)**: Pure evaluation returning `ALLOW`, `CONFIRM`, or `DENY` based on capability registration/version/args schema, `safe_mode`, disabled list, `PrivacyMode`, `Origin` (`WORKER` denied unless `worker_allowed`), taint status, network in `LOCAL_ONLY`, sliding-window rate limits, risk tier (`R0`–`R4`), and `preauthorise` allowlist (`web.lookup`, `email.list_subjects`).
5. **Confirm (`ConfirmationBroker` + `UIClientWired`)**:
   - `R2` (`VOICE_OR_CLICK`): modal dialog + optional TTS read-back + voice `"yes"`/`"no"` (`10s` voice window / `30s` click window).
   - `R3` / tainted (`CLICK` / `CLICK_WITH_REVIEW`): strict mode requiring spoken `"confirm"` or button click.
6. **Grant (`PolicyEngine.issue_grant`)**: Mints a frozen `GrantToken` (30s TTL, UUID nonce, SHA-256 of canonical JSON args, capability/version/tier) signed with an ephemeral per-launch 32-byte `grant_key` via HMAC-SHA256.
7. **Execute (`Executor.execute` -> `GrantVerifier.verify`)**: Verifies MAC, expiration, single-use nonce replay set, args SHA-256, capability version, and risk tier before invoking the registered capability handler inside `asyncio.to_thread`. Propagates `TaintType` back into `PolicyContext` for remaining intents in the turn.
8. **Report**: Uses deterministic `spoken` output if provided, summarizes untrusted `content` via a **tool-free local model pass** wrapped in `<UNTRUSTED_CONTENT>` envelopes (`ContentGuard`), or formats `_report()`, then rehydrates `Vault` placeholders and speaks the reply via `Speaker` -> `TextToSpeech`.

### 3.3 Privacy Modes & Network Defense-in-Depth

- **Socket Guard (`src/rei/egress/socket_guard.py`)**: Installed at startup (`install_socket_guard()`), monkey-patches `socket.socket` with `GuardedSocket`. Any non-loopback `connect()`/`connect_ex()` call whose Python call stack does not pass through a `rei.egress.*` module raises `EgressBlockedError`.
- **Egress Gate (`src/rei/egress/gate.py`)**: Enforces `PrivacyMode`:
  - `LOCAL_ONLY`: All network egress blocked.
  - `LOCAL_PLUS_WEB`: Only allowlisted hosts in `policy.toml` (`api.open-meteo.com`) or currently connected connector hosts (`EmailConnector`, `YouTubeConnector`, `SpotifyConnector`) allowed.
  - `CLOUD_ASSISTED`: Also permits `integrate.api.nvidia.com` for anonymized planning.
- **Data Classification (`DataClass`)**: `C0` (public), `C1` (internal), `C2` (personal/requires consent), `C3` (secrets — strictly blocked from leaving the device via `Redactor` + `Anonymizer`).

---

## 4. Complete Module & Capability Inventory

### 4.1 Package Map (`src/rei/`)

| Package / Module | Role | Key Symbols |
|---|---|---|
| `rei.main` | GUI entrypoint, `qasync` loop, wiring of UI, voice, connectors, orchestrator | `main`, `create_orchestrator`, `start_voice_loop` |
| `rei.demo` | CLI terminal demo harness (`LocalPlanner` or `FakeModel` + `UIClientMock`) | `create_orchestrator`, `run_demo` |
| `rei.core` | Execution pipeline, cancellation, prompt construction, executor | `Orchestrator`, `Executor`, `PromptBuilder`, `CancelToken` |
| `rei.intents` | Strict intent schemas & JSON extraction/capping | `IntentProposal`, `IntentParser` |
| `rei.policy` | Pure policy decision engine, TOML config loader, grant tokens | `PolicyEngine`, `PolicyConfig`, `PolicyContext`, `GrantToken`, `Verdict` |
| `rei.confirm` | Interactive click + voice confirmation state machine | `ConfirmationBroker`, `UIClientWired`, `VoiceConfirmer`, `parse_answer` |
| `rei.host` | Grant verification & HTTP request hardening middleware | `GrantVerifier`, `APIHardeningMiddleware` |
| `rei.capabilities` | Capability registry, spec model, and 10 built-in capabilities | `CapabilityRegistry`, `CapabilitySpec`, `register_builtin` |
| `rei.connectors` | External service lifecycle (`Email`, `YouTube Music`, `Spotify`) & `MusicHub` | `ConnectorManager`, `EmailConnector`, `YouTubeConnector`, `SpotifyConnector`, `MusicHub` |
| `rei.egress` | Socket firewall, egress gate, PII/secret redactor & vault, IMAP/SMTP, Spotify/YT HTTP | `EgressGate`, `GuardedSocket`, `Anonymizer`, `Vault`, `Redactor` |
| `rei.content` | Prompt-injection defense for external data | `ContentGuard`, `ContentEnvelope`, `ContentSanitiser`, `TaintType` |
| `rei.memory` | DPAPI-encrypted SQLite persistence | `MemoryStore`, `MemoryWriteBlockedError` |
| `rei.models` | Model abstraction, cloud/local routing, lockfile SHA-256 verification | `ModelRouter`, `LocalPlanner`, `CloudAssistedPlanner`, `LocalFormatter`, `ModelLoader` |
| `rei.voice` | Mic capture, WebRTC VAD, faster-whisper STT, Kokoro/SAPI5 TTS, echo suppression, wake word | `VoiceLoop`, `AudioCapture`, `VoiceActivityDetector`, `SpeechToText`, `TextToSpeech`, `Speaker`, `EchoCanceller`, `MusicPlayer` |
| `rei.ui` | PySide6 backend QObject, list models, QML views & components | `ReiUI`, `ReiBackend`, `MemoryModel`, `CapabilityModel`, `ConnectorModel` |
| `rei.audit` | Hash-chained JSONL audit log writer with secret redaction | `AuditLogWriter` |
| `rei.app` | Windows single-instance mutex, Job Object, child process supervisor | `enforce_single_instance`, `ProcessJobObject`, `Supervisor` |
| `rei.ipc` | Windows Named Pipe server/client with user-only DACL & launch token auth | `PipeServer`, `PipeClient` |
| `rei.config` | Windows Credential Manager wrapper | `SecretManager` |

### 4.2 Registered Capabilities (Built-in + Connectors)

| Capability ID | Source | Tier | Network | Tainted OK | Modes |
|---|---|---|---|---|---|
| `apps.open` | `builtin/apps.py` | `R1` | No | Yes | All 3 modes |
| `apps.close` | `builtin/apps.py` | `R2` | No | Yes | All 3 modes |
| `web.open_url` | `builtin/web.py` | `R2` | Yes | Yes | All 3 modes *(gated by PolicyEngine in `LOCAL_ONLY`)* |
| `media.set_volume` | `builtin/media.py` | `R1` | No | Yes | All 3 modes |
| `media.control` | `builtin/media.py` | `R1` | No | Yes | All 3 modes |
| `system.lock` | `builtin/system.py` | `R1` | No | Yes | All 3 modes |
| `system.power` | `builtin/system.py` | `R3` | No | Yes | All 3 modes |
| `system.type_text` | `builtin/system.py` | `R2` | No | Yes | All 3 modes |
| `files.download` | `builtin/files.py` | `R3` | Yes | Yes | All 3 modes *(gated by PolicyEngine in `LOCAL_ONLY`)* |
| `memory.remember` | `builtin/memory.py` | `R1` | No | Yes | All 3 modes |
| `email.list_recent` | `connectors/email.py` | `R1` | Yes | Yes | `LOCAL_PLUS_WEB`, `CLOUD_ASSISTED` |
| `email.read` | `connectors/email.py` | `R1` | Yes | Yes | `LOCAL_PLUS_WEB`, `CLOUD_ASSISTED` |
| `email.send` | `connectors/email.py` | `R3` | Yes | Yes | `LOCAL_PLUS_WEB`, `CLOUD_ASSISTED` |
| `music.play` | `connectors/music.py` | `R1` | Yes | **No** | `LOCAL_PLUS_WEB`, `CLOUD_ASSISTED` |

### 4.3 Local Model Lockfile (`models.lock`)

Verified via SHA-256 by `ModelLoader`:
- `Llama-3.2-1B-Instruct-Q4_K_M.gguf`
- `kokoro-v0_19.onnx`
- `silero_vad.onnx` *(locked in `models.lock`, though `rei.voice.vad` currently uses `webrtcvad`)*
- `voices.bin`
- `voices.json`

---

## 5. Codebase Audit Findings (Bugs, Stubs & Gaps)

### High Severity

1. **`memory.remember` crashes with `AttributeError` (`src/rei/capabilities/builtin/memory.py:42`)**
   - `memory_remember_handler` calls `_store.set(args.key, args.value)`.
   - `MemoryStore` (`src/rei/memory/store.py`) only defines `write(...)`, `read(...)`, and `list_all()`. It has no `.set()` method.
   - Additionally, `memory_remember_spec.allow_when_tainted=True` skips `PolicyContext` taint enforcement (`MEM-01` is only enforced inside `MemoryStore.write(ctx=...)`), and `memory_remember_handler` lacks `ctx` to pass to `MemoryStore.write`.

2. **`files.download` bypasses `EgressGate` & hits `SocketGuard` (`src/rei/capabilities/builtin/files.py:39`)**
   - `files_download_handler` imports `httpx` directly (explicitly ignored in `.importlinter`) and calls `httpx.stream("GET", ...)`.
   - Because `GuardedSocket` only permits non-loopback connections originating in `rei.egress.*`, `files.download` will fail with `EgressBlockedError` at runtime and bypasses host allowlisting, `DataClass` checks, and `url_policy`.

3. **`url_policy` in `policy.toml` is never enforced (`src/rei/policy/engine.py`, `src/rei/capabilities/builtin/web.py:31`)**
   - `src/rei/policy/policy.toml` defines `[url_policy]` (`schemes = ["https"]`, `blocked_tlds = ["zip", "mov"]`, `blocked_hosts_file = "blocklist.txt"`, `max_length = 2048`), and `PolicyConfig` validates it.
   - However, `PolicyEngine.decide()` never inspects `url_policy`, and `web_open_url_handler` only has `# In a real implementation we would check the blocklist here` before calling `os.startfile(url_str)`. Furthermore, `OpenUrlArgs` uses `HttpUrl`, which allows plain `http://` as well as `https://`.

### Medium Severity

4. **Audit Log is not wired in `main.py` & `ActivityPage.qml` is a placeholder**
   - `Orchestrator.__init__` accepts `audit: AuditLogWriter | None = None`, but `create_orchestrator()` in `src/rei/main.py` omits `audit`. As a result, no JSONL audit log is written during live app runs.
   - `src/rei/ui/qml/pages/ActivityPage.qml` renders an `EmptyState` ("Coming soon").
   - `EgressGate.check_host()` and `send()` only `print("Ledger record: ...")` instead of writing to an audit sink.

5. **Design Documentation Mismatch (`design/DESIGN.md` vs `src/rei/ui/qml/Theme.qml`)**
   - `design/DESIGN.md` contains a **"Neuralink — Style Reference"** (mixed black `#000000` / white `#ffffff` / ash `#f5f5f5`, `UntitledSans` weight 300, Synapse pink-to-violet gradient, `80px` radii, no shadows).
   - `src/rei/ui/qml/Theme.qml` explicitly cites `design/DESIGN.md ("Midnight hardware gallery")` — an **Apple-inspired dark-only gallery system** (`#000000` Obsidian, `#0e0e0e` Graphite, `#1d1d1f` Carbon, `#f5f5f7` Porcelain, `#86868b` Ash, `#0071e3` Apple Blue, `#2997ff` Electric Link, `#b64400` Copper, `Segoe UI Variable`, `28px` card radii). The `design/DESIGN.md` file was overwritten with a different brand reference and no longer matches the implemented QML UI.

6. **Stubbed / Mocked Functionality Across Modules**
   - `src/rei/capabilities/builtin/apps.py:79`: `apps_close_handler` returns `{"status": "success", ..., "action": "mock_close"}` without closing any process.
   - `src/rei/egress/gate.py:106-110`: `EgressGate.send()` returns `{"status": "mock_sent", ...}` instead of performing HTTP egress (`post_http()` is real).
   - `src/rei/ui/models.py:63-66`: `MemoryModel.delete_memory()` is a `pass` no-op, and `MemoryPage.qml` has no delete action.
   - `src/rei/ui/qml/pages/SettingsPage.qml`: The `Models / LLM backend` row is a static `"Coming soon"` marker (`Theme.copperNew`), and the `Voice` rows hardcode descriptions (`"Whisper (base), English..."`, `"Kokoro neural voice..."`) regardless of active fallback (`pyttsx3`) or configured model.

7. **Process Isolation & IPC Scaffolds Unused in Runtime (`main.py`)**
   - `rei.app.single_instance.enforce_single_instance`, `rei.app.supervisor.Supervisor`, `rei.app.job_object.ProcessJobObject`, `rei.ipc.server.PipeServer` (`start()` contains a `while True: await asyncio.sleep(0.1)` stub), `rei.host.api.APIHardeningMiddleware`, and `rei.workers` are implemented/tested in isolation but not wired into `src/rei/main.py`, where all components currently run in a single process.

### Low Severity

8. **`preauthorise` config divergence**: `src/rei/policy/policy.toml` lists `["web.lookup", "email.list_subjects"]`, neither of which matches registered capability IDs (`email.list_recent` is registered; `web.lookup` does not exist).
9. **Software-only Echo Cancellation (`src/rei/voice/aec.py`)**: `EchoCanceller` uses time-based suppression flags + elevated playback RMS threshold (`PLAYBACK_FLOOR_RATIO = 6.0`) + `wake.py` text-echo substring matching rather than hardware/DSP acoustic echo cancellation.
10. **`CapabilitiesPage.qml` minor typography bypass**: Uses a raw `Text` element for `model.id` (`Theme.fontMono`, `12px`) because `Theme.type` lacks a `"mono"` role in `ReiText.qml`.

---

## 6. Design Language Audit (Implemented PySide6 / QML System)

**Aesthetic Identity:** *"Midnight hardware gallery"* — A pure black (`#000000`) stage hosting elevated dark charcoal (`#1d1d1f`) cards and dialogs, crisp 1px keylines instead of drop shadows, high-contrast Porcelain (`#f5f5f7`) and Ash (`#86868b`) typography, and **Apple Blue (`#0071e3`)** strictly reserved for primary CTAs, active selection outlines, and keyboard focus rings.

### 6.1 Color Tokens (`src/rei/ui/qml/Theme.qml`)

| Token | Hex / RGBA | Role |
|---|---|---|
| `obsidian` | `#000000` | Root window canvas, stage, icon tiles, notice boxes |
| `graphite` | `#0e0e0e` | Chrome, tooltips, segmented control track, hovered option tiles |
| `carbon` | `#1d1d1f` | Surface cards, modal dialogs, user chat bubbles |
| `carbonHover` | `#232326` | Hover state for `hoverable` `SurfaceCard`s |
| `steel` | `#333336` | Hairline borders (`1px`), progress tracks, scrollbar thumb, tag fill (`60%` alpha) |
| `slate` | `#6e6e73` | Input borders, outlined pill button border, unselected radio border |
| `keyline` | `#282828` | `TopBar` bottom 1px divider |
| `keylineStrong` | `#6e6e73` | Strong control outline alias |
| `capsule` | `rgba(66, 66, 69, 0.72)` | Translucent pill surfaces (`StatusCapsule`, `NowPlayingCapsule`, capsule `PillButton`) |
| `capsuleHover` | `rgba(86, 86, 90, 0.80)` | Hover state for translucent capsules |
| `fieldFill` | `rgba(255, 255, 255, 0.04)` | Resting text input background |
| `fieldFillHover` | `rgba(255, 255, 255, 0.07)` | Hovered text input background |
| `hoverFill` | `rgba(255, 255, 255, 0.06)` | Ghost/outline hover wash |
| `scrim` | `rgba(0, 0, 0, 0.72)` | Modal backdrop overlay |
| `porcelain` | `#f5f5f7` | Primary text, active nav links, orb core/rim, active status dots |
| `ash` | `#86868b` | Secondary copy, subtitles, metadata, placeholders, inactive icons |
| `white` | `#ffffff` | Text/icons inside primary `appleBlue` buttons & selected checkmarks |
| `navInk` | `rgba(255, 255, 255, 0.80)` | Inactive `TopBar` nav links & capsule labels |
| `appleBlue` | `#0071e3` | Primary CTA fill, keyboard `FocusRing`, selected `OptionTile` border/check |
| `appleBlueHover` | `#0077ed` | Primary CTA hover |
| `appleBluePressed` | `#006edb` | Primary CTA pressed |
| `electricLink` | `#2997ff` | `ghost` text-only button color |
| `copperNew` | `#b64400` | Text-only release-status marker (`"Coming soon"`) — never a badge |
| `alert` | `#ff453a` | High-risk (`R3`/`R4`) status dots, strict countdown bar, inline form errors |

### 6.2 Typography (`Theme.type` + `ReiText.qml`)

- **Font Families (Windows equivalents for SF Pro / SF Mono):**
  - Display (`display: true`, `>=19px`): `"Segoe UI Variable Display"`
  - Body / UI (`display: false`, `<19px`): `"Segoe UI Variable Text"`
  - Monospace (capability IDs): `"Cascadia Mono"`
- **Type Scale:**

| Role | Size (px) | Weight | Tracking (px) | Line Height | Family |
|---|---|---|---|---|---|
| `utilityNav` | `12` | `400` | `-0.12` | `1.33` | Text |
| `caption` | `12` | `600` | `-0.12` | `1.33` | Text |
| `body` | `14` | `400` | `-0.224` | `1.29` | Text |
| `bodyStrong` | `14` | `600` | `-0.224` | `1.29` | Text |
| `sectionNav` | `17` | `500` | `-0.374` | `1.47` | Text |
| `reading` | `17` | `400` | `-0.374` | `1.47` | Text |
| `productLabel` | `19` | `600` | `+0.228` | `1.21` | Display |
| `featureStat` | `28` | `600` | `+0.196` | `1.00` | Display |
| `heroName` | `32` | `600` | `+0.128` | `1.13` | Display |
| `headline` | `48` | `600` | `-0.24` | `1.08` | Display |
| `display` | `56` | `600` | `-0.84` | `1.07` | Display |
| `displayLg` | `80` | `600` | `-1.20` | `1.05` | Display |

### 6.3 Spacing, Geometry, Radii & Motion

- **Spacing Scale:** `s4: 4`, `s6: 6`, `s7: 7`, `s8: 8`, `s10: 10`, `s12: 12`, `s14: 14`, `s16: 16`, `s20: 20`, `s24: 24`, `s28: 28`, `s32: 32`, `s48: 48` (`sectionGap: 24`, `elementGap: 4`, `cardPadding: 24`).
- **Layout Geometry:**
  - Window default: `1180x780`, min `880x600`.
  - `topBarHeight`: `44px`; `pageMarginX`: `48px`; `pageMarginTop`: `48px`; `pageMaxWidth`: `980px`; `chatMaxWidth`: `760px`.
  - Responsive breakpoints: TopBar collapses centered nav links below `1060px` (`1320px` when `NowPlayingCapsule` is visible) and compacts `PrivacyModeButton` below `960px`; `CapabilitiesPage` switches `GridLayout` between `2` and `1` columns at `width > 900`.
- **Border Radii:**
  - `radiusCard`: `28px` (`SurfaceCard`, `ReiDialog`)
  - `radiusNav`: `20px` (user chat bubble, `OptionTile`)
  - `radiusLink`: `10px` (tooltips, nav focus ring; `radiusLink + 2 = 12px` icon tiles; `radiusLink + 4 = 14px` notice box)
  - `radiusCompact`: `36px`
  - `radiusKey`: `6px` (`Esc` keycap)
  - Pills / Inputs / Buttons / Scrollbars / Segmented Controls: full stadium (`height / 2`)
- **Elevation & Depth:** **Zero drop shadows anywhere.** Depth is communicated strictly via surface contrast (`#000000` -> `#0e0e0e` -> `#1d1d1f` -> `#232326`) and `1px` `steel` (`#333336`) / `slate` (`#6e6e73`) borders.
- **Motion:**
  - `fast: 120ms` (color/border/hover/focus transitions)
  - `page: 150ms` (`OutCubic`, page fade + `12px` upward glide, dialog enter `scale 0.98 -> 1.0`, segmented thumb slide)
  - `exit: 90ms` (`OutCubic`, fade out, button press `scale 0.97` / `0.96`)
  - `VoiceOrb`: GPU-only `scale`/`opacity`/`rotation` animations — `3600ms` idle breath cycle, `1560ms` irregular speaking/processing pulse, `2200ms` staggered listening ripples, `1100ms` Canvas processing arc.

### 6.4 QML Component Library & Iconography

- **Navigation & Shell:** `Main.qml` (6 persistent `Loader` pages with `Ctrl+1..6` shortcuts, `Esc` interrupt, onboarding overlay, confirmation dialog), `TopBar.qml`, `NavLink.qml`, `PageScaffold.qml`, `ThinScrollBar.qml`.
- **Interactive Controls:** `PillButton.qml` (`primary`, `outline`, `capsule`, `ghost`; heights `38px` / `30px` small), `IconButton.qml` (`36px` / `24px`), `InputField.qml` (`48px` pill, `secret` password masking), `SegmentedControl.qml` (`36px` pill track with sliding `steel` thumb), `FocusRing.qml` (`1px` `appleBlue` with `-2px` outer margin), `PrivacyModeButton.qml`, `OptionTile.qml`.
- **Data Display & Feedback:** `SurfaceCard.qml`, `SettingRow.qml`, `Tag.qml` (`24px` pill + optional `6px` dot), `StatusCapsule.qml` (`28px` translucent pill + breathing dot), `NowPlayingCapsule.qml`, `SectionLabel.qml`, `EmptyState.qml`, `ReiDialog.qml`, `PrivacyModeDialog.qml`, `ReiToolTip.qml`, `VoiceOrb.qml`, `Icon.qml`.
- **Vector Icon Assets (`src/rei/ui/qml/icons/` — 17 SVGs):** `activity`, `capabilities`, `chat`, `check`, `cloud`, `connectors`, `local`, `mail`, `memory`, `mic`, `music`, `pause`, `play`, `refresh`, `send`, `settings`, `stop`.

---

## 7. Flutter Design System Specification (Cross-Platform Blueprint)

Because the repository currently has **no Flutter code**, this section provides an exact, copy-paste-ready Flutter Material 3 translation of Rei's audited **"Midnight hardware gallery"** design language so a Flutter client (Desktop/Mobile) preserves 1:1 visual fidelity with the QML implementation.

### 7.1 Typography & Font Mapping

| Platform | Display Font (`>=19px`) | Text Font (`<19px`) | Monospace |
|---|---|---|---|
| **Windows (matches QML)** | `Segoe UI Variable Display` | `Segoe UI Variable Text` | `Cascadia Mono` |
| **macOS / iOS** | `.SF Pro Display` / `SF Pro` | `.SF Pro Text` / `SF Pro` | `SF Mono` |
| **Cross-platform fallback** | `Inter` (bundled asset) | `Inter` (bundled asset) | `JetBrains Mono` / `Cascadia Mono` |

### 7.2 Design Tokens (`lib/theme/rei_tokens.dart`)

```dart
import 'package:flutter/material.dart';

@immutable
class ReiColors extends ThemeExtension<ReiColors> {
  const ReiColors({
    required this.obsidian,
    required this.graphite,
    required this.carbon,
    required this.carbonHover,
    required this.steel,
    required this.slate,
    required this.keyline,
    required this.capsule,
    required this.capsuleHover,
    required this.fieldFill,
    required this.fieldFillHover,
    required this.hoverFill,
    required this.scrim,
    required this.porcelain,
    required this.ash,
    required this.navInk,
    required this.appleBlue,
    required this.appleBlueHover,
    required this.appleBluePressed,
    required this.electricLink,
    required this.copperNew,
    required this.alert,
  });

  final Color obsidian;
  final Color graphite;
  final Color carbon;
  final Color carbonHover;
  final Color steel;
  final Color slate;
  final Color keyline;
  final Color capsule;
  final Color capsuleHover;
  final Color fieldFill;
  final Color fieldFillHover;
  final Color hoverFill;
  final Color scrim;
  final Color porcelain;
  final Color ash;
  final Color navInk;
  final Color appleBlue;
  final Color appleBlueHover;
  final Color appleBluePressed;
  final Color electricLink;
  final Color copperNew;
  final Color alert;

  static const dark = ReiColors(
    obsidian: Color(0xFF000000),
    graphite: Color(0xFF0E0E0E),
    carbon: Color(0xFF1D1D1F),
    carbonHover: Color(0xFF232326),
    steel: Color(0xFF333336),
    slate: Color(0xFF6E6E73),
    keyline: Color(0xFF282828),
    capsule: Color.fromRGBO(66, 66, 69, 0.72),
    capsuleHover: Color.fromRGBO(86, 86, 90, 0.80),
    fieldFill: Color.fromRGBO(255, 255, 255, 0.04),
    fieldFillHover: Color.fromRGBO(255, 255, 255, 0.07),
    hoverFill: Color.fromRGBO(255, 255, 255, 0.06),
    scrim: Color.fromRGBO(0, 0, 0, 0.72),
    porcelain: Color(0xFFF5F5F7),
    ash: Color(0xFF86868B),
    navInk: Color.fromRGBO(255, 255, 255, 0.80),
    appleBlue: Color(0xFF0071E3),
    appleBlueHover: Color(0xFF0077ED),
    appleBluePressed: Color(0xFF006EDB),
    electricLink: Color(0xFF2997FF),
    copperNew: Color(0xFFB64400),
    alert: Color(0xFFFF453A),
  );

  @override
  ReiColors copyWith({Color? obsidian}) => this; // extend as needed

  @override
  ReiColors lerp(ThemeExtension<ReiColors>? other, double t) =>
      other is ReiColors ? (t < 0.5 ? this : other) : this;
}

abstract final class ReiSpacing {
  static const double s4 = 4;
  static const double s6 = 6;
  static const double s7 = 7;
  static const double s8 = 8;
  static const double s10 = 10;
  static const double s12 = 12;
  static const double s14 = 14;
  static const double s16 = 16;
  static const double s20 = 20;
  static const double s24 = 24;
  static const double s28 = 28;
  static const double s32 = 32;
  static const double s48 = 48;

  static const double topBarHeight = 44;
  static const double pageMarginX = 48;
  static const double pageMarginTop = 48;
  static const double pageMaxWidth = 980;
  static const double chatMaxWidth = 760;
}

abstract final class ReiRadii {
  static const double card = 28;
  static const double nav = 20;
  static const double link = 10;
  static const double iconTile = 12;
  static const double notice = 14;
  static const double compact = 36;
  static const double keycap = 6;
  static const double pill = 9999; // StadiumBorder / height / 2
}

abstract final class ReiMotion {
  static const Duration fast = Duration(milliseconds: 120);
  static const Duration page = Duration(milliseconds: 150);
  static const Duration exit = Duration(milliseconds: 90);
  static const Curve curve = Curves.easeOutCubic;
}
```

### 7.3 Flutter `ThemeData` & Type Scale (`lib/theme/rei_theme.dart`)

```dart
abstract final class ReiTypography {
  static const String displayFont = 'Segoe UI Variable Display';
  static const String textFont = 'Segoe UI Variable Text';
  static const String monoFont = 'Cascadia Mono';

  static TextStyle _t(double size, FontWeight w, double tracking, double lh, {bool display = false}) =>
      TextStyle(
        fontFamily: display ? displayFont : textFont,
        fontSize: size,
        fontWeight: w,
        letterSpacing: tracking,
        height: lh,
        color: ReiColors.dark.porcelain,
      );

  static final utilityNav   = _t(12, FontWeight.w400, -0.12, 1.33);
  static final caption      = _t(12, FontWeight.w600, -0.12, 1.33);
  static final body         = _t(14, FontWeight.w400, -0.224, 1.29);
  static final bodyStrong   = _t(14, FontWeight.w600, -0.224, 1.29);
  static final sectionNav   = _t(17, FontWeight.w500, -0.374, 1.47);
  static final reading      = _t(17, FontWeight.w400, -0.374, 1.47);
  static final productLabel = _t(19, FontWeight.w600, 0.228, 1.21, display: true);
  static final featureStat  = _t(28, FontWeight.w600, 0.196, 1.00, display: true);
  static final heroName     = _t(32, FontWeight.w600, 0.128, 1.13, display: true);
  static final headline     = _t(48, FontWeight.w600, -0.24, 1.08, display: true);
  static final display      = _t(56, FontWeight.w600, -0.84, 1.07, display: true);
  static final displayLg    = _t(80, FontWeight.w600, -1.20, 1.05, display: true);
  static final mono         = TextStyle(
    fontFamily: monoFont, fontSize: 12, color: ReiColors.dark.ash,
  );
}

ThemeData buildReiTheme() {
  const c = ReiColors.dark;
  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    scaffoldBackgroundColor: c.obsidian,
    canvasColor: c.obsidian,
    splashFactory: NoSplash.splashFactory, // Gallery discipline: no Material ripple
    highlightColor: Colors.transparent,
    colorScheme: ColorScheme.dark(
      surface: c.carbon,
      primary: c.appleBlue,
      onPrimary: Colors.white,
      secondary: c.electricLink,
      error: c.alert,
      outline: c.steel,
      onSurface: c.porcelain,
      onSurfaceVariant: c.ash,
    ),
    dividerTheme: DividerThemeData(color: c.keyline, thickness: 1, space: 1),
    cardTheme: CardThemeData(
      color: c.carbon,
      elevation: 0, // Strict zero-shadow rule
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(ReiRadii.card)),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: c.carbon,
      elevation: 0,
      barrierColor: c.scrim,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(ReiRadii.card),
        side: BorderSide(color: c.steel, width: 1),
      ),
    ),
    extensions: const [ReiColors.dark],
  );
}
```

### 7.4 QML -> Flutter Component Architecture Mapping

| QML Component | Flutter Widget Blueprint | Key Visual & Behavioral Rules |
|---|---|---|
| `TopBar` + `NavLink` | `PreferredSize` (`44px`) + `Row` / `AnimatedContainer` | `#000000` bg + `1px` `#282828` bottom border; active nav link uses `w600` + `1px` expanding center underline (`150ms OutCubic`); collapse centered tabs to left-aligned below `1060px` (`1320px` if NowPlaying visible). |
| `PageScaffold` | `SingleChildScrollView` + `Center` -> `ConstrainedBox(maxWidth: 980)` | `EdgeInsets.symmetric(horizontal: 48)` (adapt to `20–24` on mobile `<600px`), `48px` top margin, `32px` header-to-body gap, `12px` vertical card spacing. |
| `SurfaceCard` | `AnimatedContainer` + `MouseRegion` | `#1D1D1F` fill (`#232326` on hover if `hoverable`), `28px` radius, `0` shadow, `1px` `#333336` border when `outlined` or hovered, `24px` padding (`20px` in `SettingRow`). |
| `PillButton` | Custom `Focus` + `GestureDetector` + `AnimatedScale` | `StadiumBorder()`, heights `38px` (default) / `30px` (`small`), press scale `0.97` (`90ms`), disabled opacity `0.4`. Variants: `primary` (`appleBlue`), `outline` (`1px slate` -> `porcelain` on hover), `capsule` (`rgba(66,66,69,0.72)`), `ghost` (`electricLink` + underline on hover). |
| `FocusRing` | `Focus` + outer `DecoratedBox` (`padding: 2`) | `1px` `#0071E3` border offset `2px` outside parent radius; shown only on keyboard focus (`FocusNode.hasFocus`). |
| `InputField` & Prompt Bar | `TextField` inside `AnimatedContainer` (`height: 48` / `56`) | `StadiumBorder()`, `fieldFill` (`4%` white, `7%` hover), `1px` `slate` -> `ash` border on focus/hover, `24px` horizontal inset, `appleBlue` at `55%` selection color. |
| `VoiceOrb` | `CustomPainter` + `AnimationController` (`RepaintBoundary`) | Fixed `160x160` logical coordinate space scaled to target `size` (`72`, `120`, `150`). Uses `Transform.scale` + `Opacity` only: outer bloom + inner glow + `#000000` core with `2px` `porcelain` rim & top highlight + `2` staggered listening rings + rotating `0.65π` processing arc. |
| `SegmentedControl` | `Stack` (`height: 36`) + `AnimatedPositioned` thumb | `#0E0E0E` track with `1px` `#333336` border, `4px` inset `28px`-tall `#333336` sliding stadium thumb (`150ms OutCubic`). |
| `StatusCapsule` / `Tag` | `Container` (`height: 28` / `24`, `StadiumBorder`) | Optional `6px` status dot (`porcelain` live, `ash` idle, `alert` high-risk) + `utilityNav` (`12px`) text. |
| `ReiDialog` / `PrivacyModeDialog` | `showGeneralDialog` (`FadeTransition` + `ScaleTransition 0.98->1.0`) | `scrim` barrier (`72%` black), `carbon` card (`28px` radius, `1px` `steel` border), `32px` padding, `maxWidth: 480–540`. |
| SVG Icons (`icons/*.svg`) | `flutter_svg` (`SvgPicture.asset` with `ColorFilter.mode(..., BlendMode.srcIn)`) | All 17 SVGs are monochrome stroke icons dynamically tinted to `porcelain`, `ash`, `navInk`, or `white`. |

---

## 8. Recommended Remediation Roadmap

1. **Fix `memory.remember` crash**: Add `MemoryStore.set()` or update `memory_remember_handler` to pass `PolicyContext` into `MemoryStore.write(...)` and enforce `allow_when_tainted=False` for `MEM-01`.
2. **Route `files.download` through `EgressGate` & enforce `url_policy`**: Remove the `.importlinter` exception for `rei.capabilities.builtin.files`, validate URLs against `policy.toml` `[url_policy]` (`https` only, TLD & host blocklist) inside `PolicyEngine.decide()`, and execute downloads via an `EgressGate` streaming helper.
3. **Wire `AuditLogWriter` & implement `ActivityPage`**: Pass `AuditLogWriter(app_data / "audit.jsonl")` into `Orchestrator` in `main.py`, route `EgressGate` ledger events to it, and expose an `ActivityModel` (`QAbstractListModel`) to replace `ActivityPage.qml`'s placeholder.
4. **Reconcile `design/DESIGN.md`**: Replace the Neuralink style reference in `design/DESIGN.md` with the actual *"Midnight hardware gallery"* specification documented in Section 6 (or version it separately if intended for another surface).
5. **Complete or gate stubbed surfaces**: Implement real process closing in `apps.close` (tracking PIDs from `apps.open`), implement `MemoryStore.delete()` + UI delete button, remove `EgressGate.send()` mock in favor of `post_http`/`check_host`, and make `SettingsPage.qml` voice/model rows reflect runtime state.
