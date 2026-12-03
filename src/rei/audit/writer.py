import hashlib
import json
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AuditLogWriter:
    def __init__(self, log_path: Path) -> None:
        self.log_path = Path(log_path)
        self._lock = threading.RLock()
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self.prev_hash = self._get_last_hash()

    def _get_last_hash(self) -> str:
        if not self.log_path.exists():
            return hashlib.sha256(b"genesis").hexdigest()

        with open(self.log_path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
            if not lines:
                return hashlib.sha256(b"genesis").hexdigest()
            last_record = json.loads(lines[-1])
            return self._hash_record(last_record)

    def _hash_record(self, record: dict[str, Any]) -> str:
        canon = json.dumps(record, sort_keys=True)
        return hashlib.sha256(canon.encode("utf-8")).hexdigest()

    def subscribe(self, listener: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Register a callback invoked synchronously with each redacted record written."""
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def write_event(self, event_type: str, data: dict[str, Any]) -> None:
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "prev_hash": self.prev_hash,
            "event": event_type,
            **data,
        }

        # Redact secrets before writing
        self._redact_in_place(record)

        with self._lock:
            record["prev_hash"] = self.prev_hash
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            self.prev_hash = self._hash_record(record)
            listeners = list(self._listeners)

        for listener in listeners:
            try:
                listener(dict(record))
            except Exception:  # noqa: S110 - audit subscribers must not break writes
                pass

    def read_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return up to the most recent `limit` redacted records from the audit log."""
        if limit <= 0:
            return []
        with self._lock:
            if not self.log_path.exists():
                return []
            with open(self.log_path, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f if line.strip()]
        recent_lines = lines[-limit:]
        records: list[dict[str, Any]] = []
        for line in recent_lines:
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    records.append(parsed)
            except json.JSONDecodeError:
                continue
        return records

    @staticmethod
    def to_activity(record: dict[str, Any]) -> dict[str, Any]:
        """Convert an audit log record into a bridge-compatible activity payload dict."""
        raw_ts = record.get("ts")
        ts_val = time.time()
        if isinstance(raw_ts, (int, float)):
            ts_val = float(raw_ts)
        elif isinstance(raw_ts, str):
            try:
                ts_val = datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass

        stage = str(record.get("stage") or record.get("event") or "unknown")
        capability = record.get("capability")
        status = record.get("status") or record.get("verdict")
        summary = record.get("summary")
        if summary is None and record.get("destination"):
            purpose = record.get("purpose")
            summary = f"{stage}: {record['destination']}" + (f" ({purpose})" if purpose else "")

        rec_id = record.get("id") or record.get("grant_id")
        if not rec_id:
            rec_id = hashlib.sha256(json.dumps(record, sort_keys=True).encode("utf-8")).hexdigest()[:16]

        details = {k: v for k, v in record.items() if k != "prev_hash"}
        return {
            "id": str(rec_id),
            "ts": ts_val,
            "stage": stage,
            "capability": str(capability) if capability is not None else None,
            "status": str(status) if status is not None else None,
            "summary": str(summary) if summary is not None else None,
            "details": details,
        }

    def activity_feed(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent audit records formatted for the bridge activity feed."""
        return [self.to_activity(r) for r in self.read_recent(limit=limit)]

    def _redact_in_place(self, data: Any) -> None:
        if isinstance(data, dict):
            for k, v in data.items():
                if k.lower() in ("token", "key", "password", "authorization", "api_key", "secret"):
                    data[k] = "<REDACTED>"
                elif isinstance(v, str) and "ghp_" in v:
                    data[k] = "<REDACTED_GH_TOKEN>"
                else:
                    self._redact_in_place(v)
        elif isinstance(data, list):
            for i, item in enumerate(data):
                if isinstance(item, str) and "ghp_" in item:
                    data[i] = "<REDACTED_GH_TOKEN>"
                else:
                    self._redact_in_place(item)
