"""SQLite System Database — Lumina AI Business Analyst.

Provides lightweight persistence for:
- Users (username, password_hash)
- Sessions (session_id, question, state_json)
- Documents (doc_id, filename, chunk_count, etc.)
- Reports (report_id, title, paths_json, etc.)

Ensures app state survives backend server restarts.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
STORAGE_DIR = Path(os.environ.get("LUMINA_STORAGE_DIR") or ROOT / "storage").resolve()
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = STORAGE_DIR / "lumina_system.db"


@contextmanager
def _get_connection(*, read_only: bool = False) -> Iterator[sqlite3.Connection]:
    """Commit or roll back before releasing the file handle on every exit."""
    target = DB_PATH.resolve().as_uri() + "?mode=ro" if read_only else DB_PATH
    conn = sqlite3.connect(target, uri=read_only, check_same_thread=False)
    try:
        conn.row_factory = sqlite3.Row
        with conn:
            yield conn
    finally:
        conn.close()


def init_system_db() -> None:
    """Initialize system DB schema if tables do not exist."""
    with _get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""CREATE TABLE IF NOT EXISTS account_roles (
            username TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('member','analyst','admin')))""")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                question TEXT NOT NULL,
                state_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                source_type TEXT NOT NULL,
                chunk_count INTEGER NOT NULL,
                indexed INTEGER NOT NULL,
                index_error TEXT,
                size_bytes INTEGER NOT NULL,
                username TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                session_id TEXT NOT NULL,
                formats_json TEXT NOT NULL,
                paths_json TEXT NOT NULL,
                username TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks
                          USING fts5(doc_id UNINDEXED, owner UNINDEXED, page UNINDEXED, body)""")
        cursor.execute("""CREATE TABLE IF NOT EXISTS passage_meta (
            chunk_id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL, owner TEXT NOT NULL,
            model TEXT, vector BLOB, ocr INTEGER NOT NULL DEFAULT 0)""")
        cursor.execute("CREATE INDEX IF NOT EXISTS passage_owner ON passage_meta(owner, doc_id)")
        conn.commit()


# ── USERS ─────────────────────────────────────────────────────────────────────

def db_register_user(username: str, password_hash: str) -> bool:
    init_system_db()
    with _get_connection() as conn:
        try:
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, password_hash, datetime.utcnow().isoformat())
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False


def db_get_user_hash(username: str) -> Optional[str]:
    init_system_db()
    with _get_connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE username = ?", (username,)).fetchone()
        return row["password_hash"] if row else None


# ── SESSIONS ──────────────────────────────────────────────────────────────────

def db_save_session(session_id: str, username: str, question: str, state: Dict[str, Any]) -> None:
    init_system_db()
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sessions (session_id, username, question, state_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, username, question, json.dumps(state), datetime.utcnow().isoformat())
        )
        conn.commit()


def db_get_session(session_id: str) -> Optional[Dict[str, Any]]:
    init_system_db()
    with _get_connection() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            return None
        return {
            "session_id": row["session_id"],
            "user": row["username"],
            "question": row["question"],
            "state": json.loads(row["state_json"]),
            "created_at": row["created_at"]
        }


def db_list_sessions(username: Optional[str] = None) -> List[Dict[str, Any]]:
    init_system_db()
    with _get_connection() as conn:
        if username:
            rows = conn.execute("SELECT * FROM sessions WHERE username = ? ORDER BY created_at DESC", (username,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM sessions ORDER BY created_at DESC").fetchall()
        return [
            {
                "session_id": r["session_id"],
                "user": r["username"],
                "question": r["question"],
                "state": json.loads(r["state_json"]),
                "created_at": r["created_at"]
            }
            for r in rows
        ]


# ── DOCUMENTS ─────────────────────────────────────────────────────────────────

def db_save_document(doc: Dict[str, Any], chunks=None, *, vectors=(), model=None, scanned=()) -> None:
    init_system_db()
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO documents (id, filename, source_type, chunk_count, indexed, index_error, size_bytes, username, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc["id"],
                doc["filename"],
                doc.get("source_type", "text"),
                doc.get("chunk_count", 0),
                1 if doc.get("indexed") else 0,
                doc.get("index_error"),
                doc.get("size_bytes", 0),
                doc.get("user", "admin"),
                doc.get("created_at", datetime.utcnow().isoformat())
            )
        )
        if chunks is not None:
            if vectors and len(vectors) != len(chunks):
                raise ValueError("Embedding count does not match passage count")
            conn.execute("DELETE FROM passage_meta WHERE doc_id=?", (doc["id"],))
            conn.execute("DELETE FROM document_chunks WHERE doc_id=?", (doc["id"],))
            for i, (page, text) in enumerate(chunks):
                row = conn.execute("INSERT INTO document_chunks VALUES (?,?,?,?)",
                                   (doc["id"], doc["user"], page, text))
                conn.execute("INSERT INTO passage_meta VALUES (?,?,?,?,?,?)",
                             (row.lastrowid, doc["id"], doc["user"], model if vectors else None,
                              vectors[i] if vectors else None, int(page in scanned)))
        conn.commit()


def db_list_documents(username: Optional[str] = None) -> List[Dict[str, Any]]:
    init_system_db()
    with _get_connection() as conn:
        rows = conn.execute("""
            WITH counts AS (
                SELECT owner, doc_id, COUNT(*) AS n FROM document_chunks
                WHERE (? IS NULL OR owner = ?) GROUP BY owner, doc_id
            )
            SELECT d.*, COALESCE(c.n, 0) AS searchable FROM documents d
            LEFT JOIN counts c ON c.doc_id = d.id AND c.owner = d.username
            WHERE (? IS NULL OR d.username = ?) ORDER BY d.created_at DESC
        """, (username,) * 4).fetchall()
        return [
            {
                "id": r["id"],
                "filename": r["filename"],
                "source_type": r["source_type"],
                "chunk_count": r["searchable"],
                "indexed": bool(r["searchable"]),
                "index_error": None if r["searchable"] else "Reindex this document for scoped search",
                "size_bytes": r["size_bytes"],
                "user": r["username"],
                "created_at": r["created_at"]
            }
            for r in rows
        ]


def db_delete_document(doc_id: str) -> bool:
    init_system_db()
    with _get_connection() as conn:
        conn.execute("DELETE FROM passage_meta WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM document_chunks WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()
        return True


# ── REPORTS ───────────────────────────────────────────────────────────────────

def db_save_report(record: Dict[str, Any]) -> None:
    init_system_db()
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO reports (id, title, session_id, formats_json, paths_json, username, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["title"],
                record["session_id"],
                json.dumps(record.get("formats", [])),
                json.dumps(record.get("paths", {})),
                record.get("user", "admin"),
                record.get("created_at", datetime.utcnow().isoformat())
            )
        )
        conn.commit()


def db_list_reports(username: Optional[str] = None) -> List[Dict[str, Any]]:
    init_system_db()
    with _get_connection() as conn:
        rows = conn.execute("SELECT * FROM reports WHERE (? IS NULL OR username=?) ORDER BY created_at DESC",
                            (username, username)).fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "session_id": r["session_id"],
                "formats": json.loads(r["formats_json"]),
                "paths": json.loads(r["paths_json"]),
                "user": r["username"],
                "created_at": r["created_at"]
            }
            for r in rows
        ]


# Initialize schema on module import
init_system_db()
