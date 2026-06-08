from __future__ import annotations

import os
import sqlite3
from datetime import UTC, datetime

DB_PADRAO = "notaflow.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id              TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE NOT NULL,
    source          TEXT NOT NULL,
    file_path       TEXT NOT NULL,
    state           TEXT NOT NULL DEFAULT 'RECEBIDO',
    attempts        INTEGER NOT NULL DEFAULT 0,
    max_attempts    INTEGER NOT NULL DEFAULT 3,
    payload_json    TEXT,
    target          TEXT NOT NULL DEFAULT 'excel',
    error           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id     TEXT NOT NULL REFERENCES jobs(id),
    from_state TEXT,
    to_state   TEXT NOT NULL,
    message    TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_jobs_state ON jobs(state, created_at);
CREATE INDEX IF NOT EXISTS ix_events_job ON job_events(job_id, id);
"""


def caminho_db(db_path: str | os.PathLike | None = None) -> str:
    if db_path is not None:
        return str(db_path)
    return os.environ.get("NOTAFLOW_DB", DB_PADRAO)


def conectar(db_path: str | os.PathLike | None = None, check_same_thread: bool = True) -> sqlite3.Connection:
    """row_factory=Row, FKs ligadas e WAL. check_same_thread=False so na API:
    a dependency e o handler do FastAPI podem cair em threads diferentes do pool."""
    alvo = caminho_db(db_path)
    # isolation_level default -> BEGIN implicito antes de DML; precisa disso pro UPDATE+INSERT da transicao ser atomico.
    conn = sqlite3.connect(alvo, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if alvo != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def agora() -> datetime:
    return datetime.now(UTC)


def agora_iso() -> str:
    return agora().isoformat()


def parse_iso(valor: str) -> datetime:
    return datetime.fromisoformat(valor)
