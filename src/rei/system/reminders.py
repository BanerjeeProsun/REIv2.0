"""SQLite-backed reminders and timers service with optional firing scheduler."""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReminderItem:
    id: str
    kind: str  # "timer" | "reminder"
    message: str
    due_at: float
    created_at: float
    status: str  # "pending" | "triggered" | "canceled"


def default_reminders_db_path() -> Path:
    app_data = Path(os.getenv("APPDATA", ".")) / "Rei"
    app_data.mkdir(parents=True, exist_ok=True)
    return app_data / "reminders.db"


class ReminderStore:
    """Thread-safe SQLite store and lightweight poller for reminders and timers."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        on_trigger: Callable[[ReminderItem], None] | None = None,
    ) -> None:
        resolved = str(db_path) if db_path is not None else str(default_reminders_db_path())
        if resolved != ":memory:":
            Path(resolved).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(resolved, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._on_trigger = on_trigger
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self.conn:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    message TEXT NOT NULL,
                    due_at REAL NOT NULL,
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL
                )
                """
            )

    def create(
        self,
        *,
        message: str,
        delay_seconds: int | None = None,
        due_at: str | float | None = None,
        now: float | None = None,
    ) -> ReminderItem:
        ts_now = time.time() if now is None else float(now)
        if delay_seconds is not None:
            kind = "timer"
            target_ts = ts_now + float(delay_seconds)
        elif due_at is not None:
            kind = "reminder"
            if isinstance(due_at, (int, float)):
                target_ts = float(due_at)
            else:
                dt = datetime.fromisoformat(due_at.strip().replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo or timezone.utc)
                target_ts = dt.timestamp()
        else:
            raise ValueError("Provide either delay_seconds or due_at.")

        if target_ts <= ts_now:
            raise ValueError("Reminder or timer due time must be in the future.")

        item = ReminderItem(
            id=uuid.uuid4().hex[:12],
            kind=kind,
            message=message.strip(),
            due_at=target_ts,
            created_at=ts_now,
            status="pending",
        )
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO reminders (id, kind, message, due_at, created_at, status) VALUES (?, ?, ?, ?, ?, ?)",
                (item.id, item.kind, item.message, item.due_at, item.created_at, item.status),
            )
        return item

    def list_items(self, *, include_completed: bool = False) -> list[ReminderItem]:
        with self._lock:
            if include_completed:
                rows = self.conn.execute(
                    "SELECT id, kind, message, due_at, created_at, status FROM reminders ORDER BY due_at ASC"
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT id, kind, message, due_at, created_at, status "
                    "FROM reminders WHERE status = 'pending' ORDER BY due_at ASC"
                ).fetchall()
        return [
            ReminderItem(
                id=str(r["id"]),
                kind=str(r["kind"]),
                message=str(r["message"]),
                due_at=float(r["due_at"]),
                created_at=float(r["created_at"]),
                status=str(r["status"]),
            )
            for r in rows
        ]

    def cancel(self, *, reminder_id: str | None = None, query: str | None = None) -> ReminderItem:
        with self._lock:
            target: sqlite3.Row | None = None
            if reminder_id:
                target = self.conn.execute(
                    "SELECT id, kind, message, due_at, created_at, status "
                    "FROM reminders WHERE id = ? AND status = 'pending'",
                    (reminder_id.strip(),),
                ).fetchone()
            elif query:
                q = f"%{query.strip().lower()}%"
                target = self.conn.execute(
                    "SELECT id, kind, message, due_at, created_at, status "
                    "FROM reminders WHERE status = 'pending' AND lower(message) LIKE ? "
                    "ORDER BY due_at ASC LIMIT 1",
                    (q,),
                ).fetchone()
            else:
                raise ValueError("Provide reminder_id or query to cancel.")

            if target is None:
                raise ValueError("No matching pending reminder or timer found.")

            with self.conn:
                self.conn.execute(
                    "UPDATE reminders SET status = 'canceled' WHERE id = ?",
                    (target["id"],),
                )
            return ReminderItem(
                id=str(target["id"]),
                kind=str(target["kind"]),
                message=str(target["message"]),
                due_at=float(target["due_at"]),
                created_at=float(target["created_at"]),
                status="canceled",
            )

    def poll_due(self, *, now: float | None = None) -> list[ReminderItem]:
        ts_now = time.time() if now is None else float(now)
        triggered: list[ReminderItem] = []
        with self._lock:
            rows = self.conn.execute(
                "SELECT id, kind, message, due_at, created_at, status "
                "FROM reminders WHERE status = 'pending' AND due_at <= ? ORDER BY due_at ASC",
                (ts_now,),
            ).fetchall()
            if rows:
                with self.conn:
                    for r in rows:
                        self.conn.execute(
                            "UPDATE reminders SET status = 'triggered' WHERE id = ?",
                            (r["id"],),
                        )
                        triggered.append(
                            ReminderItem(
                                id=str(r["id"]),
                                kind=str(r["kind"]),
                                message=str(r["message"]),
                                due_at=float(r["due_at"]),
                                created_at=float(r["created_at"]),
                                status="triggered",
                            )
                        )
        if self._on_trigger is not None:
            for item in triggered:
                try:
                    self._on_trigger(item)
                except Exception:
                    logger.debug("Reminder trigger callback failed for %s", item.id, exc_info=True)
        return triggered

    def start_polling(self, interval_s: float = 1.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.wait(interval_s):
                self.poll_due()

        self._thread = threading.Thread(target=_loop, name="rei-reminders", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            self.conn.close()
