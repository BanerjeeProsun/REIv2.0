import json
import sqlite3
import threading
import time
from typing import Any, Optional
import win32crypt  # type: ignore
from rei.capabilities.spec import DataClass
from rei.policy.context import PolicyContext


class MemoryWriteBlockedError(Exception):
    pass


class MemoryStore:
    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._init_db()

    def _init_db(self) -> None:
        with self._lock, self.conn:
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS memory (
                    id TEXT PRIMARY KEY,
                    content BLOB NOT NULL,
                    kind TEXT NOT NULL,
                    data_class TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    source_turn TEXT NOT NULL,
                    tainted INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER,
                    deleted_at INTEGER
                )
            ''')

    def _encrypt(self, plaintext: str) -> bytes:
        # DPAPI encryption scoped to current user
        return win32crypt.CryptProtectData(plaintext.encode("utf-8"), "ReiMemory", None, None, None, 0) # type: ignore

    def _decrypt(self, ciphertext: bytes) -> str:
        # DPAPI decryption
        desc, data = win32crypt.CryptUnprotectData(ciphertext, None, None, None, 0)
        return str(data.decode("utf-8"))

    def write(self, memory_id: str, content: Any, kind: str, data_class: DataClass,
              created_at: int, ctx: PolicyContext, expires_at: Optional[int] = None) -> None:
        # MEM-01: No memory writes from tainted contexts
        if ctx.taint:
            raise MemoryWriteBlockedError("Cannot write to memory during a tainted turn")

        encrypted_content = self._encrypt(json.dumps(content))

        with self._lock, self.conn:
            self.conn.execute('''
                INSERT OR REPLACE INTO memory
                (id, content, kind, data_class, origin, source_turn, tainted, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                memory_id,
                encrypted_content,
                kind,
                data_class.value,
                ctx.origin.value,
                ctx.turn_id,
                1 if ctx.taint else 0,
                created_at,
                expires_at
            ))

    def read(self, memory_id: str) -> Optional[Any]:
        with self._lock:
            cursor = self.conn.execute('SELECT content FROM memory WHERE id = ? AND deleted_at IS NULL', (memory_id,))
            row = cursor.fetchone()
        if row:
            decrypted = self._decrypt(row[0])
            return json.loads(decrypted)
        return None

    def delete(self, memory_id: str, deleted_at: Optional[int] = None) -> bool:
        """Soft-delete a memory entry by id. Returns True if an active row was deleted."""
        ts = deleted_at if deleted_at is not None else int(time.time())
        with self._lock, self.conn:
            cursor = self.conn.execute(
                'UPDATE memory SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL',
                (ts, memory_id),
            )
            return cursor.rowcount > 0

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self.conn.execute('''
                SELECT id, content, kind, data_class, origin, source_turn, tainted, created_at, expires_at
                FROM memory WHERE deleted_at IS NULL ORDER BY created_at DESC
            ''')
            rows = cursor.fetchall()
        results = []
        for row in rows:
            try:
                decrypted = self._decrypt(row[1])
                content = json.loads(decrypted)
            except Exception:
                content = "<Encrypted/Corrupt>"
            results.append({
                "id": row[0],
                "content": content,
                "kind": row[2],
                "data_class": row[3],
                "origin": row[4],
                "source_turn": row[5],
                "tainted": bool(row[6]),
                "created_at": row[7],
                "expires_at": row[8],
            })
        return results
