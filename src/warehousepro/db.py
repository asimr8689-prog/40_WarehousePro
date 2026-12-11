"""Database connection and schema-creation helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from warehousepro import config


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enforced."""
    db_path = db_path or config.DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection, schema_path: Path | None = None) -> None:
    """Create the star schema (idempotent: safe to call on an existing DB)."""
    schema_path = schema_path or config.SCHEMA_SQL_PATH
    sql_script = schema_path.read_text(encoding="utf-8")
    conn.executescript(sql_script)
    conn.commit()


def reset_database(db_path: Path | None = None, schema_path: Path | None = None) -> sqlite3.Connection:
    """Delete any existing DB file and build a fresh one from the schema.

    Used by tests and by the pipeline's --reset flag; normal pipeline runs
    should use get_connection() + create_schema() instead, since the whole
    point of the warehouse is that it loads incrementally without resetting.
    """
    db_path = db_path or config.DB_PATH
    if db_path.exists():
        db_path.unlink()
    conn = get_connection(db_path)
    create_schema(conn, schema_path)
    return conn
