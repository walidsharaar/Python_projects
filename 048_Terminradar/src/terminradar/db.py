"""Thin SQL Server access layer (pyodbc). All business logic lives in T-SQL."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import pyodbc

from .archiver import SourceFile
from .config import Settings
from .sqlscript import deployment_scripts, split_batches

log = logging.getLogger(__name__)


@contextmanager
def connect(settings: Settings, database: str | None = None, autocommit: bool = False) -> Iterator[pyodbc.Connection]:
    conn = pyodbc.connect(settings.odbc_string(database), autocommit=autocommit, timeout=15)
    try:
        yield conn
    finally:
        conn.close()


def deploy(settings: Settings) -> None:
    """Create the database (if needed) and (re)apply all idempotent scripts in order."""
    with connect(settings, database="master", autocommit=True) as conn:
        conn.execute(
            f"IF DB_ID(N'{settings.sql_database}') IS NULL CREATE DATABASE [{settings.sql_database}];"
        )
    with connect(settings, autocommit=True) as conn:
        for script in deployment_scripts():
            log.info("deploy %s", script.name)
            for batch in split_batches(script.read_text(encoding="utf-8")):
                conn.execute(batch)


def is_known(conn: pyodbc.Connection, file_hash: str) -> bool:
    row = conn.execute("SELECT 1 FROM landing.source_file WHERE file_hash = ?", file_hash).fetchone()
    return row is not None


def start_run(conn: pyodbc.Connection) -> int:
    run_id = conn.execute(
        "INSERT INTO ops.import_run (status) OUTPUT inserted.run_id VALUES ('RUNNING');"
    ).fetchval()
    conn.commit()
    return int(run_id)


def finish_run(conn: pyodbc.Connection, run_id: int, status: str, files_new: int,
               files_skipped: int, message: str | None = None) -> None:
    conn.execute(
        """UPDATE ops.import_run
              SET status = ?, files_new = ?, files_skipped = ?, message = ?, finished_at = SYSUTCDATETIME()
            WHERE run_id = ?""",
        status, files_new, files_skipped, (message or "")[:4000] or None, run_id,
    )
    conn.commit()


def land_file(conn: pyodbc.Connection, run_id: int, source: SourceFile) -> int:
    """Insert file metadata + all raw rows in ONE transaction (all or nothing)."""
    try:
        file_id = conn.execute(
            """INSERT INTO landing.source_file (run_id, file_name, file_hash, size_bytes, file_modified_at)
               OUTPUT inserted.file_id VALUES (?, ?, ?, ?, ?);""",
            run_id, source.path.name, source.file_hash, source.size_bytes, source.modified_at,
        ).fetchval()
        cursor = conn.cursor()
        cursor.fast_executemany = True
        cursor.executemany(
            "INSERT INTO landing.sheet_row (file_id, sheet_name, row_no, cells) VALUES (?, ?, ?, ?);",
            [(file_id, r.sheet_name, r.row_no, r.cells) for r in source.rows],
        )
        conn.commit()
        return int(file_id)
    except Exception:
        conn.rollback()
        raise


def process_pending(conn: pyodbc.Connection, run_id: int) -> None:
    """Run the T-SQL processing in autocommit mode.

    Every file is processed in its own transaction inside the procedures. Without
    autocommit, pyodbc would wrap the whole run in ONE outer transaction, and a
    ROLLBACK for one broken file would also undo all files processed before it.
    """
    conn.commit()
    conn.autocommit = True
    try:
        conn.execute("EXEC ops.usp_process_pending @run_id = ?;", run_id)
    finally:
        conn.autocommit = False


def reprocess(conn: pyodbc.Connection, file_id: int | None) -> None:
    conn.commit()
    conn.autocommit = True
    try:
        conn.execute("EXEC ops.usp_reprocess @file_id = ?;", file_id)
    finally:
        conn.autocommit = False


def fetch_status(conn: pyodbc.Connection, limit: int = 20) -> list[pyodbc.Row]:
    return conn.execute(
        """SELECT TOP (?) file_id, file_name, process_status, rows_accepted, rows_rejected,
                  findings_reject, findings_warn, message
             FROM report.import_log ORDER BY file_id DESC;""",
        limit,
    ).fetchall()
