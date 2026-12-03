# Rei Bridge Protocol v1 (`docs/bridge.md`)

**Status:** Frozen v1 Contract (`v = 1`)  
**Transport:** Localhost WebSocket (RFC 6455) over `127.0.0.1`  
**Owner:** Phase 0 (`lane/contract`)

This document defines the versioned IPC contract between the **Flutter desktop UI** (parent process) and the **headless Python `rei-core` runtime** (child process).

---

## 1. Process Lifecycle & Discovery

1. **Token Generation (UI):** Before spawning `rei-core`, the Flutter host generates a cryptographically random 32-byte token (e.g., 64-char hex or 43-char base64url) and passes it to the child via the environment variable `REI_BRIDGE_TOKEN`.
2. **Headless Core Startup (`rei-core`):**
   - Defined as console script entrypoint `rei-core = "rei.bridge.main:main"` in `pyproject.toml`.
   - Must **not** import `PySide6` or `qasync`.
   - Wires `rei.app.single_instance.enforce_single_instance` (Windows named mutex) and `rei.app.job_object.ProcessJobObject` (kill-on-close job object for any core-owned child processes).
   - Fails closed (non-zero exit) if `REI_BRIDGE_TOKEN` is unset or empty.
   - Binds its WebSocket server exclusively to `127.0.0.1` on an OS-assigned ephemeral free port (`port = 0`).
   - Directs all diagnostic logging to `stderr`.
3. **Port Advertisement (`stdout`):**
   - Immediately after the socket is listening, `rei-core` writes **exactly one JSON line** to `stdout` and flushes:
     ```json
     {"port": 54321}
     ```
   - `stdout` is reserved exclusively for this readiness line so the Flutter parent can parse `port` deterministically from the first line.
4. **Parent-Death Watchdog:**
   - `rei-core` monitors its parent PID (`os.getppid()`, or `REI_PARENT_PID` if overridden).
   - On Windows, the watchdog opens a handle with `SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION` and polls `WaitForSingleObject` / exit status.
   - If the parent process terminates or disappears, `rei-core` initiates clean shutdown and exits automatically so orphaned Python runtimes never linger.

---

## 2. Transport Security & Connection Rules

- **Loopback-Only Bind:** The server **must** bind strictly to `127.0.0.1`. Any attempt to bind a non-loopback address (`0.0.0.0`, `::`, LAN IP, hostname) raises a configuration error before opening a socket.
- **No Browser Origin / CORS:**
  - Any HTTP Upgrade request containing an `Origin` header is rejected immediately with `HTTP 403 Forbidden` (defends against Cross-Site WebSocket Hijacking).
  - The server never emits `Access-Control-Allow-*` CORS headers.
- **Single Client:** At most **one** active WebSocket client connection is permitted at a time. A second concurrent connection attempt is rejected (`HTTP 409 Conflict` or WebSocket close `4009`).
- **Authentication Handshake (`hello`):**
  - The client **must** send a `hello` envelope as its very first WebSocket text frame within the auth timeout (default `5.0s`).
  - The server compares `payload.token` against `REI_BRIDGE_TOKEN` using constant-time comparison (`hmac.compare_digest`).
  - On missing/non-`hello` first frame, timeout, or token mismatch, the server immediately closes the WebSocket (close code `4001`, `"Authentication failed"`).
  - On success, the server emits `auth.state` (`{"authenticated": true}`) followed by initial snapshots (`settings.snapshot`, `capabilities.list`, `connectors.list`, `memory.list`, `state`).

---

## 3. Message Envelope (`v = 1`)

Every WebSocket text frame in both directions is a JSON object matching:

```json
{
  "v": 1,
  "type": "state",
  "id": "b6d8f7d6-7e4b-4d44-a5f3-0d4c21a92c11",
  "ts": 1733219454.123,
  "payload": {}
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `v` | `int` (`1`) | Yes | Protocol version. Always `1` for this contract. |
| `type` | `str` | Yes | Discriminator naming the message schema below. |
| `id` | `str` | Yes | Unique message identifier (UUIDv4 string). |
| `ts` | `float` | Yes | Unix epoch timestamp in seconds (`time.time()`). |
| `payload` | `object` | Yes | Type-specific JSON object (defaults to `{}`). |

---

## 4. Python -> UI Messages

| `type` | `payload` Schema | Notes |
|---|---|---|
| `state` | `{"state": "idle" \| "listening" \| "thinking" \| "speaking" \| "locked", "status"?: str}` | Authoritative core state. Maps internal `"processing"` to `"thinking"`. |
| `level` | `{"mic_rms": float, "tts_rms": float}` | Normalized `[0.0, 1.0]` audio RMS levels emitted at ~30 Hz during mic/TTS activity. Subject to stale-frame dropping. |
| `transcript` | `{"kind": "partial" \| "final", "text": str, "utterance_id"?: str}` | Live partial STT hypotheses and finalized user utterance text. |
| `reply` | `{"text": str, "turn_id"?: str}` | Assistant response text for the current turn. |
| `confirm.request` | `{"id": str, "capability": str, "tier": str, "args_summary": str, "mode": "voice_or_click" \| "click" \| "click_with_review", "timeout_s": float, "strict"?: bool, "hint"?: str}` | Policy confirmation prompt. UI answers with `confirm.response` using the same `id`. |
| `activity` | `{"id": str, "ts": float, "stage": str, "capability"?: str, "status"?: str, "summary"?: str, "details"?: object}` | Structured audit/execution timeline entry for Activity view. |
| `memory.list` | `{"items": [{"id": str, "content": any, "display": str, "kind": str, "data_class": str, "created_at": int, "tainted": bool}]}` | Full decrypted snapshot of persisted DPAPI memories. |
| `capabilities.list` | `{"items": [{"id": str, "version": int, "summary": str, "tier": str, "network": bool, "reversible": bool, "modes": list[str]}]}` | Currently registered capability specs (`R0`–`R4`). |
| `connectors.list` | `{"items": [{"id": str, "name": str, "description": str, "connected": bool, "detail": str, "error": str, "fields": list[object], "note": str}]}` | Configured connector states and form field descriptors. |
| `settings.snapshot` | `{"privacy_mode": "local_only" \| "local_plus_web" \| "cloud_assisted", "user_name": str, "display_name": str, "needs_setup": bool, "mic_active": bool, "stt_backend": str, "tts_backend": str, "llm_backend": str, "theme_mode"?: "dark" \| "light" \| "system", "barge_in_enabled"?: bool, "now_playing"?: object}` | Authoritative settings & runtime capabilities snapshot (`display_name` defaults to `"Prosun"`, `barge_in_enabled` defaults to `false`). |
| `privacy_mode` | `{"mode": "local_only" \| "local_plus_web" \| "cloud_assisted", "label": str}` | Broadcast whenever active privacy mode changes. |
| `auth.state` | `{"authenticated": bool, "reason"?: str}` | Bridge session authentication state (`true` after valid `hello`). |
| `error` | `{"code": str, "user_message": str}` | Recoverable user-facing error notification (never leaks raw secrets). |

---

## 5. UI -> Python Messages

| `type` | `payload` Schema | Notes |
|---|---|---|
| `hello` | `{"token": str, "client_version"?: str}` | Mandatory first message. Authenticates the WebSocket session. |
| `input.text` | `{"text": str}` | Typed user prompt (or typed confirmation answer while confirmation is pending). |
| `ptt.start` | `{}` | Push-to-talk pressed: force/activate listening capture. |
| `ptt.stop` | `{}` | Push-to-talk released: end utterance capture and transcribe. |
| `interrupt` | `{}` | Barge-in / stop current turn (`CancelToken.cancel()` + `Speaker.stop()` + deny open confirmations). |
| `confirm.response` | `{"id": str, "approved": bool}` | User decision for a pending `confirm.request`. |
| `privacy_mode.set` | `{"mode": "local_only" \| "local_plus_web" \| "cloud_assisted"}` | Apply a user-confirmed privacy mode change to `EgressGate` and future `PolicyContext`s. |
| `memory.delete` | `{"id": str}` | Soft-delete or remove a memory entry by ID and push updated `memory.list`. |
| `settings.set` | `{"settings": object}` | Update mutable core settings (e.g. `theme_mode`, `display_name`, `barge_in_enabled`, `onboarding`: `{"name": str, "purpose": str}`, `player_command`: `{"command": str}`). |
| `auth.request` | `{"action": "connect" \| "disconnect" \| "refresh" \| "unlock", "connector_id"?: str, "params"?: object}` | Unlock a `locked` session via Windows Hello (`"unlock"`), or connect/disconnect/refresh a connector (`Email`, `YouTube`, `Spotify`). |

### 5.1 Backend-Enforced Session Lock (`locked`)
- When session authentication (`WindowsHelloAuth`) is enabled, `rei-core` starts in `state: "locked"` and emits `auth.state(authenticated: false, reason: "Session locked")` on client connect (withholding data snapshots until unlocked).
- While `locked`, the core rejects all UI->Python messages except `hello` and `auth.request` (`action == "unlock"`) with `error(code: "SESSION_LOCKED", user_message: ...)`.
- On `auth.request(action: "unlock")`, core awaits `session_auth.verify(...)`. If unavailable or denied, core stays `locked` and emits `auth.state(authenticated: false, reason: ...)` + `error` (no silent bypass). On success, core emits `auth.state(authenticated: true)`, initial snapshots + rest state, and speaks **only** `display_name` (default `"Prosun"`).

---

## 6. Versioning & Backpressure Policy

- **Forward Compatibility (Unknown Types):**
  - Any incoming envelope with an unrecognized `type` is **ignored and logged** at `WARNING` level (`unknown bridge message type: <type>`). It must **not** crash the loop or drop the connection.
  - Envelopes with `v != 1` are **ignored and logged** (and after auth may optionally trigger a recoverable `error` frame `UNSUPPORTED_VERSION`).
- **Stale `level` Frame Dropping (Backpressure):**
  - `level` frames are ephemeral 30 Hz UI meter updates (`mic_rms`, `tts_rms`).
  - The outbound bridge sender maintains a single coalescing slot for the latest `level` frame separate from the FIFO queue for reliable control/data frames (`state`, `transcript`, `reply`, `confirm.request`, `activity`, `error`, snapshots).
  - Under slow client consumption or bursty audio callbacks, newer `level` frames overwrite any unsent `level` frame, dropping stale meter readings without delaying or dropping reliable frames.
  - Reliable frames are always flushed ahead of (or interleaved fairly without starvation of) coalesced `level` updates.
