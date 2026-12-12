"""SQLite WAL (synchronous=FULL) crash-safe contract audit store."""

from __future__ import annotations

import pathlib
import sqlite3
import threading
from datetime import UTC, datetime

from .models import AuditEvent
from .redactor import SecretRedactor


class WalAuditStore:
    """Thread-safe SQLite WAL audit log enforcing synchronous=FULL durability."""

    def __init__(self, db_path: pathlib.Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._redactor = SecretRedactor()
        self.wal_mode = "unknown"
        self.synchronous = "unknown"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
        try:
            journal = conn.execute("PRAGMA journal_mode=WAL;").fetchone()
            conn.execute("PRAGMA synchronous=FULL;")
            sync = conn.execute("PRAGMA synchronous;").fetchone()
            if journal != ("wal",) or sync != (2,):
                raise RuntimeError("SQLite WAL and FULL synchronization required.")
            return conn
        except Exception:
            conn.close()
            raise

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
                sync_row = conn.execute("PRAGMA synchronous;").fetchone()
                self.wal_mode = str(mode_row[0]).lower() if mode_row else "unknown"
                # SQLite synchronous=FULL is integer 2 (or 3 for EXTRA)
                sync_val = int(sync_row[0]) if sync_row else 0
                self.synchronous = (
                    "FULL" if sync_val == 2 else ("EXTRA" if sync_val == 3 else str(sync_val))
                )
                check_row = conn.execute("PRAGMA quick_check;").fetchone()
                if not check_row or str(check_row[0]).lower() != "ok":
                    raise RuntimeError(f"SQLite quick_check failed: {check_row}")
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS audit_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        request_id TEXT NOT NULL,
                        contract_id TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        status TEXT NOT NULL,
                        error_code TEXT,
                        latency_ms REAL NOT NULL,
                        redactions_count INTEGER NOT NULL,
                        diagnostic_preview TEXT NOT NULL
                    );
                    """
                )
                conn.execute("COMMIT;")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()

    def record_event(
        self,
        *,
        request_id: str,
        contract_id: str,
        mode: str,
        status: str,
        error_code: str | None,
        latency_ms: float,
        redactions_count: int,
        diagnostic_preview: str,
    ) -> int:
        """Persist a redacted validation audit record with FULL synchronous WAL commit."""
        redacted_preview, spans = self._redactor.redact(diagnostic_preview)
        safe_contract, id_spans = self._redactor.redact(contract_id)
        total_redactions = max(redactions_count, len(spans)) + len(id_spans)
        created_at = datetime.now(UTC).isoformat()

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                cur = conn.execute(
                    """
                    INSERT INTO audit_events (
                        created_at, request_id, contract_id, mode, status,
                        error_code, latency_ms, redactions_count, diagnostic_preview
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        created_at,
                        request_id,
                        safe_contract,
                        mode,
                        status,
                        error_code,
                        latency_ms,
                        total_redactions,
                        redacted_preview[:400],
                    ),
                )
                conn.execute("COMMIT;")
                return int(cur.lastrowid or 0)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()

    def list_events(self, *, limit: int = 25) -> tuple[int, list[AuditEvent]]:
        """Return total row count and newest audit events."""
        bounded = max(1, min(limit, 200))
        with self._lock:
            conn = self._connect()
            try:
                count_row = conn.execute("SELECT COUNT(*) FROM audit_events;").fetchone()
                total = int(count_row[0]) if count_row else 0
                rows = conn.execute(
                    """
                    SELECT id, created_at, request_id, contract_id, mode, status,
                           error_code, latency_ms, redactions_count, diagnostic_preview
                    FROM audit_events
                    ORDER BY id DESC
                    LIMIT ?;
                    """,
                    (bounded,),
                ).fetchall()
            finally:
                conn.close()

        events = [
            AuditEvent(
                id=int(r[0]),
                created_at=str(r[1]),
                request_id=str(r[2]),
                contract_id=self._redactor.redact(str(r[3]))[0],
                mode=str(r[4]),
                status=str(r[5]),
                error_code=str(r[6]) if r[6] is not None else None,
                latency_ms=float(r[7]),
                redactions_count=int(r[8]),
                diagnostic_preview=self._redactor.redact(str(r[9]))[0],
            )
            for r in rows
        ]
        return total, events

    def checkpoint_truncate(self) -> None:
        """Force WAL checkpoint truncate (used during crash recovery verification)."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            finally:
                conn.close()
