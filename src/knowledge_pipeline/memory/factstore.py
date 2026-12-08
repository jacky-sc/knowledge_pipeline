import sqlite3
from datetime import datetime, timezone
from typing import Iterable, Optional

from .models import Fact, VerifiedFact


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


class FactStore:
    """SQLite-backed store for temporally-aware facts.

    JSONL EventStore remains useful as an audit/export format; this is the
    queryable state for the Second Brain.
    """

    def __init__(self, db_path: str = "brain_facts.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS facts (
                fact_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                source_message_id TEXT,
                text TEXT NOT NULL,
                kind TEXT NOT NULL,
                confidence REAL NOT NULL,
                model TEXT NOT NULL,
                prompt_hash TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                valid_from TEXT NOT NULL,
                valid_until TEXT,
                superseded_by TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                verdict TEXT,
                verification_method TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_facts_conversation ON facts(conversation_id)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_facts_status_valid ON facts(status, valid_from, valid_until)"
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def upsert_fact(self, fact: VerifiedFact, conversation_id: str) -> None:
        now = _iso(datetime.now(timezone.utc))
        observed = _iso(fact.observed_at)
        valid_from = _iso(fact.valid_from)
        valid_until = _iso(fact.valid_until) if fact.valid_until else None
        self.conn.execute(
            """
            INSERT INTO facts(
                fact_id, conversation_id, source_message_id, text, kind, confidence,
                model, prompt_hash, observed_at, valid_from, valid_until,
                superseded_by, status, verdict, verification_method, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(fact_id) DO UPDATE SET
                confidence = excluded.confidence,
                valid_until = excluded.valid_until,
                superseded_by = excluded.superseded_by,
                status = excluded.status,
                verdict = excluded.verdict,
                verification_method = excluded.verification_method,
                updated_at = excluded.updated_at
            """,
            (
                fact.id,
                conversation_id,
                fact.quote.message_id,
                fact.text,
                fact.kind,
                fact.confidence,
                fact.model,
                fact.prompt_hash,
                observed,
                valid_from,
                valid_until,
                fact.superseded_by,
                fact.status,
                fact.verdict,
                fact.verification_method,
                now,
                now,
            ),
        )
        self.conn.commit()

    def upsert_run(self, run_facts: Iterable[VerifiedFact], conversation_id: str) -> None:
        for fact in run_facts:
            self.upsert_fact(fact, conversation_id)

    def list_facts(self, current_only: bool = False):
        query = "SELECT * FROM facts"
        params = ()
        if current_only:
            query += " WHERE status = 'active' AND (valid_until IS NULL OR valid_until > ?)"
            params = (_iso(datetime.now(timezone.utc)),)
        query += " ORDER BY observed_at"
        return list(self.conn.execute(query, params))
