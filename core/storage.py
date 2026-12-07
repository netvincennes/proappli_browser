from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple


def db_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "browser.db"


def _connect(base_dir: Path) -> sqlite3.Connection:
    path = db_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _migrate_legacy_tables(conn: sqlite3.Connection) -> None:
    # System tables are prefixed with "_" so future user-created tables can coexist.
    if _table_exists(conn, "history") and not _table_exists(conn, "_history"):
        conn.execute("ALTER TABLE history RENAME TO _history")
    if _table_exists(conn, "blocked_events") and not _table_exists(conn, "_blocked_events"):
        conn.execute("ALTER TABLE blocked_events RENAME TO _blocked_events")


def init_db(base_dir: Path) -> None:
    with _connect(base_dir) as conn:
        _migrate_legacy_tables(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS _history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                visited_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS _blocked_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                host TEXT NOT NULL,
                url TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL DEFAULT '',
                blocked_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_visited_at ON _history(visited_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_blocked_host ON _blocked_events(host)")


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def add_history(base_dir: Path, url: str, title: str = "") -> None:
    url = (url or "").strip()
    if not url or url.startswith("about:") or url.startswith("pb:"):
        return
    init_db(base_dir)
    with _connect(base_dir) as conn:
        conn.execute(
            "INSERT INTO _history(url, title, visited_at) VALUES (?, ?, ?)",
            (url, (title or "").strip()[:300], _now()),
        )


def list_history(base_dir: Path, limit: int = 200) -> List[Tuple[str, str, str]]:
    init_db(base_dir)
    with _connect(base_dir) as conn:
        rows = conn.execute(
            "SELECT visited_at, title, url FROM _history ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    return [(str(a), str(b), str(c)) for a, b, c in rows]


def clear_history(base_dir: Path) -> None:
    init_db(base_dir)
    with _connect(base_dir) as conn:
        conn.execute("DELETE FROM _history")


def add_blocked_event(base_dir: Path, host: str, url: str = "", reason: str = "") -> None:
    host = (host or "").strip().lower()
    if not host:
        return
    init_db(base_dir)
    with _connect(base_dir) as conn:
        conn.execute(
            "INSERT INTO _blocked_events(host, url, reason, blocked_at) VALUES (?, ?, ?, ?)",
            (host, (url or "")[:500], (reason or "")[:100], _now()),
        )


def blocked_stats(base_dir: Path, limit: int = 50) -> List[Tuple[str, int]]:
    init_db(base_dir)
    with _connect(base_dir) as conn:
        rows = conn.execute(
            """
            SELECT host, COUNT(*) as c
            FROM _blocked_events
            GROUP BY host
            ORDER BY c DESC, host ASC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [(str(h), int(c)) for h, c in rows]


def clear_blocked_events(base_dir: Path) -> None:
    init_db(base_dir)
    with _connect(base_dir) as conn:
        conn.execute("DELETE FROM _blocked_events")
