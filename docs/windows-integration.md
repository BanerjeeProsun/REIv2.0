# Rei Windows Integration (`docs/windows-integration.md`)

**Owner:** Lane D (`lane/windows-integration`)  
**Components:** `src/rei/system/`, `src/rei/capabilities/builtin/`, `flutter_ui/lib/platform/`

---

## 1. Architecture & Security Invariants

1. **Backend-Enforced Session Lock (Python-side Windows Hello):**
   - `rei.system.auth.WindowsHelloAuth` invokes the Windows Runtime (`combase.dll`) `Windows.Security.Credentials.UI.UserConsentVerifier` (`CheckAvailabilityAsync` + `RequestVerificationAsync`) directly in Python.
   - `rei-core` starts in state `"locked"` and rejects all client requests except `hello` and `auth.request` (`action == "unlock"`) until Windows Hello verification succeeds.
   - **Fail-Closed:** If Windows Hello/PIN is unavailable (`DeviceNotPresent`, `NotConfiguredForUser`, `DisabledByPolicy`, `DeviceBusy`), canceled, or exhausted, the core remains `"locked"` and returns a clear user-facing error — there is **no silent bypass**.
   - **Post-Unlock Greeting:** Immediately upon unlock, Rei speaks **only** the user's `display_name` setting (default `"Prosun"`) — nothing else.

2. **Capability-Gated OS Powers (`R0`–`R3`):**
   - Every OS capability is registered as a `CapabilitySpec` with strict Pydantic argument schemas (`ConfigDict(extra="forbid", strict=True)`) and flows through `PolicyEngine.decide -> ConfirmationBroker -> GrantVerifier -> Executor`.
   - Destructive actions (e.g., `reminders.cancel`) require `RiskTier.R3` (strict confirmation).
   - Untrusted reads (`clipboard.read` -> `TaintType.CLIPBOARD`, `files.search` -> `TaintType.DOCUMENT`) propagate taint into `PolicyContext` and sanitize/fence output via `ContentGuard`.
   - No `subprocess` or network library imports are introduced; Start Menu app discovery reads `.lnk` shortcuts via COM `IShellLink` and Windows `App Paths` via `winreg`.
   - `files.search` and `files.open` are strictly confined to resolved user folders (`Desktop`, `Documents`, `Downloads`, `Pictures`, `Music`, `Videos`), blocking path traversal and executable/script extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.msi`, etc.).

3. **Windows Desktop Shell (`flutter_ui/lib/platform/`):**
   - Implements `PlatformShell` (`lib/core/platform_shell.dart`) in `WindowsPlatformShell` (`lib/platform/windows_platform_shell.dart`):
     - **Single Instance:** Named Win32 mutex (`Local\Rei-UI-SingleInstance-Mutex`) + focus event (`Local\Rei-UI-Focus-Event`) + `FindWindow`/`ShowWindow`/`SetForegroundWindow` restores and focuses the existing window when a second instance starts.
     - **System Tray:** `tray_manager` (`TrayIcon`, `Menu`, `MenuItem`) with **Show Rei**, **Hide**, and **Quit** actions plus left-click/double-click restore.
     - **Global Push-to-Talk Hotkey:** Configurable hotkey parsed by `parseHotkeySpec` (`Ctrl+Space`, `Alt+F9`, etc.), registered globally via `hotkey_manager`, with `GetAsyncKeyState` polling for reliable key-release detection on Windows.
     - **Start at Logon:** Opt-in registry toggle (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value `Rei`) via `win32` FFI (`WindowsAutoStartRegistry`).
     - **Windows Toast Notifications:** Native toast notifications via `local_notifier`.

---

## 2. Registered Capabilities Summary

| Capability ID | Module | Tier | Tainted Allowed | Notes |
|---|---|---|---|---|
| `clipboard.read` | `builtin/clipboard.py` | `R1` | Yes | Sets `TaintType.CLIPBOARD`, sanitizes text |
| `clipboard.write` | `builtin/clipboard.py` | `R2` | No | Writes Unicode clipboard text |
| `system.screenshot` | `builtin/screenshot.py` | `R2` | No | Win32 GDI capture -> PNG in `Pictures\Rei Screenshots` |
| `window.manage` | `builtin/windows_mgmt.py` | `R1` | Yes | `minimize`, `maximize`, `restore`, `snap_left/right/top/bottom` |
| `reminders.create` | `builtin/reminders.py` | `R1` | Yes | Timer (`delay_seconds`) or reminder (`due_at`) in SQLite |
| `reminders.list` | `builtin/reminders.py` | `R0` | Yes | Lists pending (or all) reminders/timers |
| `reminders.cancel` | `builtin/reminders.py` | `R3` | No | Destructive cancellation by ID or query |
| `system.info` | `builtin/sysinfo.py` | `R0` | Yes | Battery percentage/AC status and local date/time |
| `system.brightness` | `builtin/display.py` | `R1` | Yes | Best-effort WMI display brightness (0–100) |
| `system.dark_mode` | `builtin/display.py` | `R1` | Yes | Best-effort Windows Personalize dark/light toggle |
| `files.search` | `builtin/user_files.py` | `R1` | Yes | Bounded user-folder search; sets `TaintType.DOCUMENT` |
| `files.open` | `builtin/user_files.py` | `R2` | No | Safe user-folder open; blocks executables/traversal |

Start Menu discovery service `StartMenuIndex` (`src/rei/system/app_index.py`) is exposed via `resolve_target(query)` for `apps.open`.

---

## 3. Manual Verification Checklist (Windows 11)

- [ ] **Windows Hello Session Lock (Normal Flow):**
  1. Launch the Rei Flutter desktop app (`flutter run -d windows` or built executable).
  2. Confirm UI opens in the **Locked** state (`rei-core` emits `state: "locked"`) and rejects typed/voice prompts until unlocked.
  3. Trigger Unlock (`auth.request` `{action: "unlock"}`); verify the Windows Hello / PIN prompt appears natively.
  4. Complete verification; verify state transitions to `idle` and Rei speaks **only** the configured `display_name` (default `"Prosun"`).
- [ ] **Windows Hello Unavailable / Canceled (Fail-Closed):**
  1. Dismiss/cancel the Windows Hello prompt (or test on an account without PIN/Hello configured).
  2. Confirm Rei stays in `locked`, displays a clear error message, and still blocks all non-auth bridge requests.
- [ ] **System Tray & Window Lifecycle:**
  1. Verify the Rei icon appears in the Windows notification area (system tray).
  2. Right-click tray icon -> click **Hide** -> confirm window hides while app remains alive in tray.
  3. Left-click tray icon or right-click -> **Show Rei** -> confirm window restores and focuses.
  4. Right-click -> **Quit** -> confirm both Flutter UI and `rei-core` child process exit cleanly.
- [ ] **Single-Instance Focus:**
  1. While Rei is running (even minimized/hidden to tray), launch a second instance of `rei_ui.exe`.
  2. Confirm the second process exits immediately and the original Rei window restores and comes to the foreground.
- [ ] **Global Push-to-Talk Hotkey:**
  1. Configure a PTT hotkey in Settings (e.g., `Ctrl+Space` or `Alt+F9`).
  2. Focus another app (e.g., Notepad), hold the PTT hotkey, speak a phrase, and release.
  3. Verify listening starts on key-down (`ptt.start`) and ends immediately on key-up (`ptt.stop`).
- [ ] **Start at Logon (Opt-in):**
  1. Toggle **Start at Logon** ON in Settings.
  2. Verify `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` contains `"Rei"` pointing to `rei_ui.exe`.
  3. Toggle **Start at Logon** OFF and verify the registry value is removed.
- [ ] **Toast Notifications:**
  1. Trigger a reminder/timer completion or shell notification and verify a native Windows toast notification appears.
- [ ] **OS Capabilities Spot-Check:**
  1. *"What apps do I have / Open Visual Studio Code"* -> Start Menu index resolves and launches app.
  2. *"What's on my clipboard?"* -> Reads clipboard (`TaintType.CLIPBOARD`) and summarizes safely; *"Copy hello to clipboard"* -> prompts confirmation (`R2`) and writes clipboard.
  3. *"Take a screenshot"* -> Prompts confirmation (`R2`) and writes PNG under `%USERPROFILE%\Pictures\Rei Screenshots`.
  4. *"Snap this window left"* / *"Minimize Notepad"* -> Resizes/minimizes target window within work area.
  5. *"Set a timer for 10 seconds to check tea"* -> Creates timer; *"What are my reminders?"* -> lists it; *"Cancel the tea timer"* -> strict `R3` confirmation.
  6. *"What time is it and what's my battery?"* -> Reports accurate local time and battery % / AC state.
  7. *"Switch Windows to dark mode"* / *"Set brightness to 60%"* -> Toggles Personalize theme / adjusts panel brightness (or reports unsupported gracefully on external monitors).
  8. *"Find project notes in my Documents"* -> Lists matching user files (`TaintType.DOCUMENT`); *"Open ..."* -> opens document (and refuses paths outside user folders or `.exe`/`.ps1` files).
