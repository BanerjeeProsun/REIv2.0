"""Reminders and timers capabilities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rei.capabilities.spec import CapabilitySpec, DataClass, RateLimit, RiskTier
from rei.policy.schemas import PrivacyMode
from rei.system.reminders import ReminderStore

_ALL_MODES = frozenset([PrivacyMode.LOCAL_ONLY, PrivacyMode.LOCAL_PLUS_WEB, PrivacyMode.CLOUD_ASSISTED])

_reminder_store: ReminderStore | None = None


def set_reminder_store(store: ReminderStore | None) -> None:
    global _reminder_store
    _reminder_store = store


def get_reminder_store() -> ReminderStore:
    global _reminder_store
    if _reminder_store is None:
        _reminder_store = ReminderStore()
    return _reminder_store


class CreateReminderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    message: str = Field(..., min_length=1, max_length=300)
    delay_seconds: int | None = Field(default=None, ge=1, le=2592000)
    due_at: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def _validate_timing(self) -> CreateReminderArgs:
        if (self.delay_seconds is None) == (self.due_at is None):
            raise ValueError("Provide exactly one of delay_seconds or due_at.")
        return self


reminders_create_spec = CapabilitySpec(
    id="reminders.create",
    version=1,
    summary="Create a timer (in seconds) or scheduled reminder (at ISO datetime)",
    tier=RiskTier.R1,
    args_model=CreateReminderArgs,
    reads=frozenset(),
    returns=DataClass.C1,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="Set reminder: {message}",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=30, period_s=60),
    modes=_ALL_MODES,
)


def reminders_create_handler(args: CreateReminderArgs) -> dict[str, Any]:
    store = get_reminder_store()
    item = store.create(message=args.message, delay_seconds=args.delay_seconds, due_at=args.due_at)
    due_str = datetime.fromtimestamp(item.due_at).astimezone().strftime("%I:%M %p").lstrip("0")
    spoken = (
        f"Timer set for {args.delay_seconds} seconds: {item.message}."
        if item.kind == "timer"
        else f"Reminder set for {due_str}: {item.message}."
    )
    return {
        "status": "success",
        "id": item.id,
        "kind": item.kind,
        "message": item.message,
        "due_at": item.due_at,
        "spoken": spoken,
    }


class ListRemindersArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    include_completed: bool = False


reminders_list_spec = CapabilitySpec(
    id="reminders.list",
    version=1,
    summary="List active reminders and timers",
    tier=RiskTier.R0,
    args_model=ListRemindersArgs,
    reads=frozenset([DataClass.C1]),
    returns=DataClass.C1,
    network=False,
    reversible=True,
    allow_when_tainted=True,
    confirm_template="List reminders",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=30, period_s=60),
    modes=_ALL_MODES,
)


def reminders_list_handler(args: ListRemindersArgs) -> dict[str, Any]:
    store = get_reminder_store()
    items = store.list_items(include_completed=args.include_completed)
    payload = [
        {
            "id": it.id,
            "kind": it.kind,
            "message": it.message,
            "due_at": it.due_at,
            "status": it.status,
        }
        for it in items
    ]
    if not items:
        spoken = "You have no active reminders or timers."
    else:
        summary = ", ".join(it.message for it in items[:5])
        spoken = f"You have {len(items)} reminder{'s' if len(items) != 1 else ''}: {summary}."
    return {"status": "success", "items": payload, "count": len(items), "spoken": spoken}


class CancelReminderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reminder_id: str | None = Field(default=None, min_length=1, max_length=64)
    query: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def _validate_selector(self) -> CancelReminderArgs:
        if not self.reminder_id and not self.query:
            raise ValueError("Provide reminder_id or query to cancel.")
        return self


reminders_cancel_spec = CapabilitySpec(
    id="reminders.cancel",
    version=1,
    summary="Cancel and delete an active reminder or timer",
    tier=RiskTier.R3,
    args_model=CancelReminderArgs,
    reads=frozenset(),
    returns=DataClass.C0,
    network=False,
    reversible=False,
    allow_when_tainted=False,
    confirm_template="Cancel reminder",
    timeout_s=5.0,
    rate_limit=RateLimit(limit=20, period_s=60),
    modes=_ALL_MODES,
)


def reminders_cancel_handler(args: CancelReminderArgs) -> dict[str, Any]:
    store = get_reminder_store()
    canceled = store.cancel(reminder_id=args.reminder_id, query=args.query)
    return {
        "status": "success",
        "id": canceled.id,
        "message": canceled.message,
        "spoken": f"Canceled {canceled.kind}: {canceled.message}.",
    }
