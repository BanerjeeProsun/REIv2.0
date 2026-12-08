"""Deterministic fast-path command matcher emitting IntentProposals only.

Matches unambiguous single-intent user utterances (~30 common commands) into
planner-compatible JSON containing IntentProposal dicts. Fast path NEVER
executes capabilities directly: proposals always flow through Orchestrator's
Parse -> Decide -> Confirm -> Grant -> Execute pipeline.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from rei.capabilities.registry import CapabilityRegistry
from rei.capabilities.spec import CapabilitySpec


@dataclass(frozen=True)
class FastPathMatch:
    capability: str
    args: dict[str, Any]
    rationale: str


# Polite wrappers stripped only for command forms where phrasing outside the
# payload is boilerplate. Dictation / memory rules handle their own prefixes.
_PREFIX_STRIP = re.compile(
    r"^(?:(?:hey|hi)\s+(?:rei|ray|rey|re)\s*[,:]?\s*)?"
    r"(?:(?:okay|ok)\s*[,:]?\s*)?"
    r"(?:(?:please|can you|could you|would you|will you)\s+)?",
    re.IGNORECASE,
)
_SUFFIX_STRIP = re.compile(r"(?:\s+please)?[\s.!?]*$", re.IGNORECASE)

# Guard against multi-step utterances ("open notepad and type hello", etc.)
_MULTI_STEP_RE = re.compile(r"\b(?:and|then|also|after that)\b|[,;]", re.IGNORECASE)

# 1. Media playback controls (media.control)
_MEDIA_RE = re.compile(
    r"^(pause|stop|resume|continue|unpause|play|next|skip|previous|prev|go back)"
    r"(?:\s+(?:the|this|that|my))?(?:\s+(?:music|song|track|playback|it|audio))?$",
    re.IGNORECASE,
)
_MEDIA_ACTIONS: dict[str, str] = {
    "pause": "pause",
    "stop": "stop",
    "resume": "play",
    "continue": "play",
    "unpause": "play",
    "play": "play",
    "next": "next",
    "skip": "next",
    "previous": "prev",
    "prev": "prev",
    "go back": "prev",
}

# 2. Volume controls (media.set_volume)
_VOL_EXPLICIT_RE = re.compile(
    r"^(?:(?:set|turn|change|adjust)\s+(?:the\s+)?)?(?:system\s+)?volume"
    r"(?:\s+(?:level|down|up))?\s*(?:to|at)?\s*(\d{1,3})\s*(?:%|percent)?$",
    re.IGNORECASE,
)
_VOL_PRESET_RE = re.compile(
    r"^(?:(mute)(?:\s+(?:the\s+)?(?:volume|audio|sound|mic|system))?|"
    r"(?:silence)(?:\s+(?:the\s+)?(?:volume|audio|sound))?|"
    r"(?:(?:set|turn)\s+(?:the\s+)?)?(?:volume\s+(?:to\s+)?)?(max|maximum|full|half|low|medium|high)(?:\s+volume)?)$",
    re.IGNORECASE,
)
_VOL_PRESETS: dict[str, int] = {
    "mute": 0,
    "silence": 0,
    "low": 20,
    "half": 50,
    "medium": 50,
    "high": 80,
    "max": 100,
    "maximum": 100,
    "full": 100,
}

# 3. Application launch / close (apps.open / apps.close)
_APP_ALIASES: dict[str, str] = {
    "notepad": "notepad",
    "the notepad": "notepad",
    "calculator": "calculator",
    "the calculator": "calculator",
    "calc": "calculator",
    "browser": "browser",
    "the browser": "browser",
    "web browser": "browser",
    "chrome": "browser",
    "google chrome": "browser",
}
_KNOWN_EXTRA_APPS = frozenset({
    "spotify",
    "terminal",
    "powershell",
    "cmd",
    "explorer",
    "file explorer",
    "settings",
    "edge",
    "vscode",
    "vs code",
    "code",
    "word",
    "excel",
    "paint",
    "task manager",
    "discord",
    "slack",
})
_APP_OPEN_RE = re.compile(r"^(?:open|launch|start)\s+(.+?)$", re.IGNORECASE)
_APP_CLOSE_RE = re.compile(r"^(?:close|quit|exit)\s+(.+?)$", re.IGNORECASE)

# 4. System lock / power (system.lock / system.power)
_LOCK_RE = re.compile(
    r"^lock(?:\s+(?:the|my))?(?:\s+(?:screen|computer|pc|laptop|workstation|system))?$",
    re.IGNORECASE,
)
_SHUTDOWN_RE = re.compile(
    r"^(?:shut\s*down|shutdown|power\s+off|turn\s+off)"
    r"(?:\s+(?:the|my))?(?:\s+(?:computer|pc|laptop|system))?$",
    re.IGNORECASE,
)
_RESTART_RE = re.compile(
    r"^(?:restart|reboot)"
    r"(?:\s+(?:the|my))?(?:\s+(?:computer|pc|laptop|system))?$",
    re.IGNORECASE,
)

# 5. Direct dictation (system.type_text) — preserves case & punctuation inside text
_TYPE_RE = re.compile(
    r"^(?:(?:hey|hi)\s+(?:rei|ray|rey|re)\s*[,:]?\s*)?"
    r"(?:(?:please|can you|could you)\s+)?"
    r"(?:type(?:\s+out)?|dictate)\s+(.+)$",
    re.IGNORECASE,
)

# 6. Open URL (web.open_url)
_URL_CMD_RE = re.compile(
    r"^(?:open(?:\s+(?:the\s+)?url)?|go\s+to|browse|visit)\s+(https?://\S+|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/\S*)?)"
    r"(?:\s+in\s+(?:the\s+)?browser)?$",
    re.IGNORECASE,
)

# 7. Remember fact (memory.remember)
_REMEMBER_RE = re.compile(
    r"^(?:(?:hey|hi)\s+(?:rei|ray|rey|re)\s*[,:]?\s*)?"
    r"(?:please\s+)?remember\s+(?:that\s+)?(?:my\s+)?([a-zA-Z0-9_ \-]{1,60}?)\s+(?:is|are)\s+(.+)$",
    re.IGNORECASE,
)

# 8. Optional Windows-integration fast paths (emitted only when registered)
_SCREENSHOT_RE = re.compile(r"^(?:take\s+(?:a\s+)?)?screenshot|capture\s+(?:the\s+)?screen$", re.IGNORECASE)
_BATTERY_RE = re.compile(
    r"^(?:check(?: (?:my|the))?|what(?:['’]s| is) (?:my|the)) battery(?: (?:level|status))?$", re.IGNORECASE)
_TIME_RE = re.compile(r"^what\s+time\s+is\s+it|tell\s+me\s+the\s+time$", re.IGNORECASE)
_DARK_MODE_RE = re.compile(
    r"^(?:(turn\s+on|enable|switch\s+to)\s+dark\s+mode|(turn\s+off|disable)\s+dark\s+mode|(turn\s+on|enable|switch\s+to)\s+light\s+mode)$",
    re.IGNORECASE,
)


def _strip_boilerplate(utterance: str) -> str:
    text = utterance.strip()
    text = _PREFIX_STRIP.sub("", text, count=1)
    text = _SUFFIX_STRIP.sub("", text)
    return " ".join(text.split())


def _get_spec(registry: CapabilityRegistry, capability_id: str) -> CapabilitySpec | None:
    try:
        return registry.get_spec(capability_id)
    except Exception:
        return None


def _validated_proposal(
    registry: CapabilityRegistry,
    capability_id: str,
    args: dict[str, Any],
    rationale: str,
) -> dict[str, Any] | None:
    spec = _get_spec(registry, capability_id)
    if spec is None:
        return None
    try:
        validated = spec.args_model.model_validate(args).model_dump(mode="json")
    except Exception:
        return None
    return {
        "type": "intent",
        "capability": spec.id,
        "capability_version": spec.version,
        "args": validated,
        "rationale": rationale,
    }


def _match_open_url(cleaned: str) -> FastPathMatch | None:
    m = _URL_CMD_RE.match(cleaned)
    if not m:
        return None
    raw_url = m.group(1).rstrip(".,!?")
    if raw_url.lower().startswith("http://"):
        raw_url = "https://" + raw_url[7:]
    elif not raw_url.lower().startswith("https://"):
        raw_url = "https://" + raw_url
    return FastPathMatch("web.open_url", {"url": raw_url}, "url shortcut")


def _match_app(cleaned: str) -> FastPathMatch | None:
    for pattern, cap, rationale in (
        (_APP_OPEN_RE, "apps.open", "app open shortcut"),
        (_APP_CLOSE_RE, "apps.close", "app close shortcut"),
    ):
        m = pattern.match(cleaned)
        if not m:
            continue
        raw_target = m.group(1).strip().lower()
        if raw_target in _APP_ALIASES:
            return FastPathMatch(cap, {"app": _APP_ALIASES[raw_target]}, rationale)
        target = raw_target.removeprefix("the ").strip()
        if target in _KNOWN_EXTRA_APPS:
            return FastPathMatch(cap, {"app": target}, rationale)
    return None


def match_fast_path(utterance: str, registry: CapabilityRegistry) -> FastPathMatch | None:
    """Return a validated FastPathMatch for unambiguous single-intent commands, or None."""
    raw = utterance.strip()
    if not raw:
        return None

    # The results drawer quotes the exact path, including spaces and conjunctions.
    open_file = re.fullmatch(r'open file "([^"\r\n]+)"', raw, re.I)
    if open_file and _get_spec(registry, "files.open"):
        return FastPathMatch("files.open", {"path": open_file[1]}, "selected file")

    # Dictation ("type <text>") and memory ("remember <k> is <v>") allow internal punctuation/conjunctions
    m_type = _TYPE_RE.match(raw)
    if m_type:
        text = m_type.group(1).strip()
        if text and not re.match(r"^(?:and|then)\b", text, re.IGNORECASE):
            return FastPathMatch("system.type_text", {"text": text}, "type shortcut")

    m_rem = _REMEMBER_RE.match(raw)
    if m_rem:
        key = m_rem.group(1).strip().lower().replace(" ", "_")
        value = m_rem.group(2).strip().rstrip(".")
        if key and value:
            return FastPathMatch("memory.remember", {"key": key, "value": value}, "memory shortcut")

    cleaned = _strip_boilerplate(raw)
    if not cleaned:
        return None

    # Never shortcut multi-step commands ("open notepad and set volume to 30")
    if _MULTI_STEP_RE.search(cleaned):
        return None

    # Media control
    m_media = _MEDIA_RE.match(cleaned)
    if m_media:
        action = _MEDIA_ACTIONS[m_media.group(1).lower()]
        return FastPathMatch("media.control", {"action": action}, "media shortcut")

    # Volume explicit
    m_vol = _VOL_EXPLICIT_RE.match(cleaned)
    if m_vol:
        level = int(m_vol.group(1))
        if 0 <= level <= 100:
            return FastPathMatch("media.set_volume", {"level": level}, "volume shortcut")

    # Volume presets (mute, max, half, low, medium, high)
    m_preset = _VOL_PRESET_RE.match(cleaned)
    if m_preset:
        token = next((g.lower() for g in m_preset.groups() if g), "")
        if token in _VOL_PRESETS:
            return FastPathMatch("media.set_volume", {"level": _VOL_PRESETS[token]}, "volume preset shortcut")

    # URL open (check before app open so "open https://..." goes to web.open_url)
    url_match = _match_open_url(cleaned)
    if url_match is not None:
        return url_match

    # App open/close
    app_match = _match_app(cleaned)
    if app_match is not None:
        return app_match

    # System lock / power
    if _LOCK_RE.match(cleaned):
        return FastPathMatch("system.lock", {}, "lock shortcut")
    if _SHUTDOWN_RE.match(cleaned):
        return FastPathMatch("system.power", {"action": "shutdown"}, "power shortcut")
    if _RESTART_RE.match(cleaned):
        return FastPathMatch("system.power", {"action": "restart"}, "power shortcut")

    # Optional Windows-integration capabilities (only emitted if registered)
    if _SCREENSHOT_RE.match(cleaned) and _get_spec(registry, "system.screenshot"):
        return FastPathMatch("system.screenshot", {}, "screenshot shortcut")
    if _BATTERY_RE.match(cleaned) and _get_spec(registry, "system.info"):
        return FastPathMatch("system.info", {"kind": "battery"}, "system info shortcut")
    if _TIME_RE.match(cleaned) and _get_spec(registry, "system.info"):
        return FastPathMatch("system.info", {"kind": "time"}, "system info shortcut")
    if _DARK_MODE_RE.match(cleaned) and _get_spec(registry, "system.dark_mode"):
        dark = "light" not in cleaned.lower() and "off" not in cleaned.lower() and "disable" not in cleaned.lower()
        return FastPathMatch("system.dark_mode", {"enabled": dark}, "dark mode shortcut")

    return None


def propose_fast_path_json(utterance: str, registry: CapabilityRegistry) -> str | None:
    """Return planner-style JSON for an IntentProposal if matched and schema-valid, else None."""
    match = match_fast_path(utterance, registry)
    if match is None:
        return None
    intent_dict = _validated_proposal(registry, match.capability, match.args, match.rationale)
    if intent_dict is None:
        return None
    return json.dumps({"reply": "", "intents": [intent_dict]})
