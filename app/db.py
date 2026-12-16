"""Tiny database layer: Postgres when DATABASE_URL is set (Railway), SQLite otherwise."""
import os
import sqlite3
from contextlib import contextmanager

DATABASE_URL = os.environ.get("DATABASE_URL", "")
IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS participants (
        id {serial},
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        phone TEXT, college TEXT, reg_no TEXT, year TEXT, department TEXT,
        txn_id TEXT,
        details TEXT NOT NULL,
        payment_listed INTEGER,
        flags TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS passes (
        id {serial},
        participant_id INTEGER NOT NULL REFERENCES participants(id),
        day INTEGER NOT NULL,
        token TEXT NOT NULL UNIQUE,
        checked_in_at TEXT,
        checked_in_by TEXT,
        emailed_at TEXT,
        UNIQUE (participant_id, day)
    )""",
    """CREATE TABLE IF NOT EXISTS checkin_log (
        id {serial},
        pass_id INTEGER NOT NULL,
        action TEXT NOT NULL,
        by_whom TEXT,
        at TEXT NOT NULL
    )""",
]


class Conn:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        if IS_PG:
            sql = sql.replace("?", "%s")
        return self.raw.execute(sql, params)

    def all(self, sql, params=()):
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        rows = self.all(sql, params)
        return rows[0] if rows else None


@contextmanager
def connect():
    """One transaction: commits on success, rolls back on error."""
    if IS_PG:
        import psycopg
        from psycopg.rows import dict_row

        raw = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    else:
        raw = sqlite3.connect(os.environ.get("SQLITE_PATH", "monolith.db"), timeout=15)
        raw.row_factory = sqlite3.Row
    try:
        yield Conn(raw)
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def init():
    serial = "SERIAL PRIMARY KEY" if IS_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with connect() as c:
        for statement in SCHEMA:
            c.execute(statement.format(serial=serial))
