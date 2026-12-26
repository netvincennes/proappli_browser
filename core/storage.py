from __future__ import annotations

import json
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
    conn.row_factory = sqlite3.Row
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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS _contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL DEFAULT '',
                nickname TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                emails_json TEXT NOT NULL DEFAULT '[]',
                nostr_pubkey TEXT NOT NULL DEFAULT '',
                nostr_npub TEXT NOT NULL DEFAULT '',
                nip05 TEXT NOT NULL DEFAULT '',
                picture_url TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                last_seen_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_visited_at ON _history(visited_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_blocked_host ON _blocked_events(host)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_contacts_email ON _contacts(email)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_contacts_pubkey ON _contacts(nostr_pubkey)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_pubkey_u ON _contacts(nostr_pubkey) WHERE nostr_pubkey <> ''")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_email_u ON _contacts(email) WHERE email <> ''")
        # Distinguish real contacts from profiles merely seen on Nostr.
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(_contacts)")}
        if "is_contact" not in cols:
            conn.execute("ALTER TABLE _contacts ADD COLUMN is_contact INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE _contacts SET is_contact=1 WHERE TRIM(nickname) <> '' OR TRIM(email) <> ''")
        _seed_author_contact(conn)


# Fiche de contact fournie avec le navigateur (coordonnées publiques, voulues par leur auteur).
AUTHOR_CONTACT = {
    "name": "David CHEMLA (Espace Informatique de Vincennes)",
    "email": "info@netvincennes.fr",
    "npub": "npub1jj9cn042kzz3gczm4k6j9awzl448xzprj6jnmyq9wawxzuyqz5rsh4rp34",
    "pubkey": "948b89beaab08514605badb522f5c2fd6a73082396a53d9005775c6170801507",
    "notes": (
        "ProAppli / Private Browser\n"
        "Espace Informatique de Vincennes\n"
        "26 rue de l'Église, 94300 Vincennes\n"
        "Tél. : 01 43 28 67 78\n"
        "E-mail : info@netvincennes.fr"
    ),
}


def _seed_author_contact(conn) -> None:
    """Ajoute la fiche une seule fois par profil : supprimée par l'utilisateur, elle ne revient pas.

    Un surnom ou une note déjà écrits par l'utilisateur ne sont jamais remplacés.
    """
    conn.execute("CREATE TABLE IF NOT EXISTS _seeds (name TEXT PRIMARY KEY, done_at TEXT NOT NULL DEFAULT '')")
    if conn.execute("SELECT 1 FROM _seeds WHERE name='author_contact'").fetchone():
        return
    c, now = AUTHOR_CONTACT, _now()
    by_key = conn.execute("SELECT id FROM _contacts WHERE nostr_pubkey=?", (c["pubkey"],)).fetchone()
    by_mail = conn.execute("SELECT id, nostr_pubkey FROM _contacts WHERE email=?", (c["email"],)).fetchone()
    # L'e-mail est unique dans la table : on complète la ligne existante au lieu d'en créer une autre.
    row_id = by_key[0] if by_key else (by_mail[0] if by_mail and not by_mail[1] else None)
    email = "" if by_mail and by_mail[0] != row_id else c["email"]
    if row_id is None:
        conn.execute(
            """INSERT INTO _contacts(display_name,nickname,email,emails_json,nostr_pubkey,nostr_npub,notes,source,is_contact,created_at,updated_at,last_seen_at)
               VALUES(?,?,?,?,?,?,?,?,1,?,?,?)""",
            (c["name"], c["name"], email, json.dumps([c["email"]]), c["pubkey"], c["npub"], c["notes"], "proappli", now, now, now),
        )
    else:
        # Les notes d'un profil seulement aperçu sur Nostr (is_contact=0) ne viennent pas de l'utilisateur.
        conn.execute(
            """UPDATE _contacts SET
                 nickname=CASE WHEN TRIM(nickname)='' THEN ? ELSE nickname END,
                 notes=CASE WHEN TRIM(notes)='' OR is_contact=0 THEN ? ELSE notes END,
                 email=CASE WHEN TRIM(email)='' THEN ? ELSE email END,
                 nostr_pubkey=?, nostr_npub=?, is_contact=1, updated_at=?
               WHERE id=?""",
            (c["name"], c["notes"], email, c["pubkey"], c["npub"], now, row_id),
        )
    conn.execute("INSERT INTO _seeds(name, done_at) VALUES('author_contact', ?)", (now,))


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


# ----------------------------- contacts ----------------------------------- #

def _norm_email(email: str) -> str:
    return (email or "").strip().lower()


def _norm_pubkey(pubkey: str) -> str:
    return (pubkey or "").strip().lower()


def upsert_contact_nostr(base_dir: Path, pubkey: str, *, npub: str = "", display_name: str = "",
                         name: str = "", picture_url: str = "", nip05: str = "", about: str = "",
                         source: str = "nostr", seen_at: str = "") -> None:
    """Create/update a contact from Nostr identity/profile data.
    Does not overwrite nickname. Fills missing fields; updates profile fields when provided.
    """
    pk = _norm_pubkey(pubkey)
    if not pk:
        return
    init_db(base_dir)
    seen_at = (seen_at or _now())
    display_name = (display_name or "").strip()
    name = (name or "").strip()
    picture_url = (picture_url or "").strip()
    nip05 = (nip05 or "").strip()
    about = (about or "").strip()
    npub = (npub or "").strip()
    with _connect(base_dir) as conn:
        row = conn.execute(
            "SELECT id, display_name, picture_url, nip05, notes, nostr_npub, nickname, email, emails_json, source, is_contact, created_at, last_seen_at FROM _contacts WHERE nostr_pubkey=?",
            (pk,),
        ).fetchone()
        if row:
            is_real = int(row["is_contact"] or 0) == 1
            # Keep user-edited names/notes for real contacts; only fill empty fields.
            if is_real and str(row["display_name"] or "").strip():
                new_display = str(row["display_name"] or "")
            else:
                new_display = display_name or name or str(row["display_name"] or "")
            new_picture = picture_url or str(row["picture_url"] or "")
            new_nip05 = nip05 or str(row["nip05"] or "")
            if is_real:
                new_notes = str(row["notes"] or "")
            else:
                new_notes = about or str(row["notes"] or "")
            new_npub = npub or str(row["nostr_npub"] or "")
            new_source = str(row["source"] or source or "nostr")
            if source and source not in new_source:
                new_source = (new_source + "," + source) if new_source else source
            conn.execute(
                """UPDATE _contacts
                   SET display_name=?, nostr_npub=?, picture_url=?, nip05=?, notes=?, source=?, updated_at=?, last_seen_at=?
                   WHERE nostr_pubkey=?""",
                (new_display, new_npub, new_picture, new_nip05, new_notes, new_source, _now(), seen_at, pk),
            )
        else:
            conn.execute(
                """INSERT INTO _contacts(display_name,nickname,email,emails_json,nostr_pubkey,nostr_npub,nip05,picture_url,notes,source,is_contact,created_at,updated_at,last_seen_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (display_name or name, "", "", "[]", pk, npub, nip05, picture_url, about, source or "nostr", 0, _now(), _now(), seen_at),
            )


def upsert_contact_email(base_dir: Path, email_addr: str, *, display_name: str = "", source: str = "mail",
                         seen_at: str = "") -> None:
    """Create/update a contact from email usage (mail/agenda). Does not overwrite nickname."""
    em = _norm_email(email_addr)
    if not em or "@" not in em:
        return
    init_db(base_dir)
    seen_at = (seen_at or _now())
    display_name = (display_name or "").strip()
    with _connect(base_dir) as conn:
        row = conn.execute(
            "SELECT id, display_name, source, last_seen_at FROM _contacts WHERE email=?",
            (em,),
        ).fetchone()
        if row:
            new_display = str(row["display_name"] or "") or display_name
            new_source = str(row["source"] or "")
            if source and source not in new_source:
                new_source = (new_source + "," + source) if new_source else source
            conn.execute(
                "UPDATE _contacts SET display_name=?, source=?, updated_at=?, last_seen_at=? WHERE email=?",
                (new_display, new_source, _now(), seen_at, em),
            )
        else:
            conn.execute(
                """INSERT INTO _contacts(display_name,nickname,email,emails_json,nostr_pubkey,nostr_npub,nip05,picture_url,notes,source,is_contact,created_at,updated_at,last_seen_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (display_name, "", em, "[]", "", "", "", "", "", source or "mail", 1, _now(), _now(), seen_at),
            )


def set_contact_details(base_dir: Path, pubkey: str, *, nickname=None, notes=None,
                        display_name=None, npub: str = "") -> dict | None:
    """Met à jour (ou crée) un contact Nostr : surnom, note libre, nom affiché.

    Les champs à None ne sont pas modifiés : on peut donc enregistrer une note
    sans écraser le surnom, et inversement.
    """
    pk = _norm_pubkey(pubkey)
    if not pk:
        return None
    init_db(base_dir)
    with _connect(base_dir) as conn:
        row = conn.execute(
            "SELECT id, nickname, notes, display_name, nostr_npub FROM _contacts WHERE nostr_pubkey=?",
            (pk,),
        ).fetchone()
        if row:
            new_nick = str(row["nickname"] or "") if nickname is None else str(nickname).strip()
            new_notes = str(row["notes"] or "") if notes is None else str(notes).strip()
            new_disp = str(row["display_name"] or "") if display_name is None else str(display_name).strip()
            new_npub = (npub or "").strip() or str(row["nostr_npub"] or "")
            conn.execute(
                """UPDATE _contacts
                   SET nickname=?, notes=?, display_name=?, nostr_npub=?, is_contact=1, updated_at=?, last_seen_at=?
                   WHERE nostr_pubkey=?""",
                (new_nick, new_notes, new_disp, new_npub, _now(), _now(), pk),
            )
        else:
            conn.execute(
                """INSERT INTO _contacts(display_name,nickname,email,emails_json,nostr_pubkey,nostr_npub,nip05,picture_url,notes,source,is_contact,created_at,updated_at,last_seen_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ((display_name or "").strip(), (nickname or "").strip(), "", "[]", pk,
                 (npub or "").strip(), "", "", (notes or "").strip(), "manual", 1, _now(), _now(), _now()),
            )
    return get_contact_by_pubkey(base_dir, pk)


def delete_contact_by_pubkey(base_dir: Path, pubkey: str) -> bool:
    pk = _norm_pubkey(pubkey)
    if not pk:
        return False
    init_db(base_dir)
    with _connect(base_dir) as conn:
        cur = conn.execute("DELETE FROM _contacts WHERE nostr_pubkey=?", (pk,))
    return bool(cur.rowcount)


def get_contact_by_pubkey(base_dir: Path, pubkey: str):
    pk = _norm_pubkey(pubkey)
    if not pk:
        return None
    init_db(base_dir)
    with _connect(base_dir) as conn:
        row = conn.execute("SELECT * FROM _contacts WHERE nostr_pubkey=? LIMIT 1", (pk,)).fetchone()
    return dict(row) if row else None


def get_contacts_by_pubkeys(base_dir: Path, pubkeys: list[str]) -> dict[str, dict]:
    keys = [_norm_pubkey(p) for p in (pubkeys or []) if _norm_pubkey(p)]
    if not keys:
        return {}
    init_db(base_dir)
    out = {}
    with _connect(base_dir) as conn:
        for i in range(0, len(keys), 200):
            chunk = keys[i:i+200]
            q = "SELECT * FROM _contacts WHERE nostr_pubkey IN (%s)" % (",".join(["?"] * len(chunk)))
            for row in conn.execute(q, chunk).fetchall():
                d = dict(row)
                out[str(d.get("nostr_pubkey") or "")] = d
    return out


def list_contacts(base_dir: Path, limit: int = 500, only_contacts: bool = False) -> list[dict]:
    init_db(base_dir)
    where = "WHERE is_contact=1 " if only_contacts else ""
    with _connect(base_dir) as conn:
        rows = conn.execute(
            "SELECT * FROM _contacts " + where +
            "ORDER BY COALESCE(NULLIF(last_seen_at,''), updated_at, created_at) DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    return [dict(r) for r in rows]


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
