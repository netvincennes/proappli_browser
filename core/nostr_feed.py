"""Fil public Nostr : notes (kind 1), republications (kind 6) et articles (NIP-23, kind 30023).

Cache local unifié `_nostr_events` (profiles/default/nostr.db), à côté des
caches forums/annonces. Aucun appel réseau hors synchronisation explicite.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from core import nostr_client as nc

FEED_KINDS = (1, 6, 30023)
KIND_NOTE = 1
KIND_REPOST = 6
KIND_ARTICLE = 30023

_SCHEMA = """
CREATE TABLE IF NOT EXISTS _nostr_events (
  id TEXT PRIMARY KEY,
  pubkey TEXT,
  kind INTEGER,
  created_at INTEGER,
  content TEXT,
  tags TEXT,
  raw TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_time ON _nostr_events(created_at);
CREATE INDEX IF NOT EXISTS idx_events_pub_time ON _nostr_events(pubkey, created_at);
"""


def _connect(base_dir: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(nc.db_path(base_dir)))
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def _int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def event_tags(ev: Dict[str, Any]) -> List[List[str]]:
    tags = ev.get("tags")
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except Exception:
            tags = []
    if not isinstance(tags, list):
        return []
    out = []
    for t in tags:
        if isinstance(t, list) and t:
            out.append([str(x) for x in t])
    return out


def tag_value(ev: Dict[str, Any], name: str, default: str = "") -> str:
    for t in event_tags(ev):
        if t and t[0] == name and len(t) >= 2:
            return t[1]
    return default


def cache_event(base_dir: Path, ev: Dict[str, Any]) -> bool:
    kind = _int(ev.get("kind"))
    eid = str(ev.get("id") or "")
    pk = str(ev.get("pubkey") or "").strip().lower()
    if kind not in FEED_KINDS or not eid or not pk:
        return False
    conn = _connect(base_dir)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO _nostr_events(id,pubkey,kind,created_at,content,tags,raw) VALUES(?,?,?,?,?,?,?)",
            (
                eid, pk, kind, _int(ev.get("created_at")),
                str(ev.get("content") or ""),
                json.dumps(event_tags(ev), ensure_ascii=False),
                json.dumps(ev, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return True


def _row_to_event(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    try:
        item["tags"] = json.loads(item.get("tags") or "[]")
    except Exception:
        item["tags"] = []
    return item


def list_events(
    base_dir: Path,
    authors: Optional[Iterable[str]] = None,
    kinds: Optional[Iterable[int]] = None,
    tag: str = "",
    search: str = "",
    limit: int = 200,
) -> List[Dict[str, Any]]:
    """Événements du cache, plus récents d'abord, dédoublonnés (articles par d)."""
    ks = [int(k) for k in (kinds or FEED_KINDS)]
    if not ks:
        return []
    conn = _connect(base_dir)
    try:
        q = "SELECT * FROM _nostr_events WHERE kind IN (%s)" % (",".join(["?"] * len(ks)))
        params: List[Any] = list(ks)
        authors = [str(a or "").strip().lower() for a in (authors or []) if str(a or "").strip()]
        if authors:
            q += " AND lower(pubkey) IN (%s)" % (",".join(["?"] * len(authors)))
            params.extend(authors[:500])
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, int(limit or 200)) * 3)
        rows = conn.execute(q, params).fetchall()
    finally:
        conn.close()

    items = [_row_to_event(r) for r in rows]
    # dédoublonnage : articles par (pubkey, d), le reste par id
    best: Dict[Any, Dict[str, Any]] = {}
    for it in items:
        if _int(it.get("kind")) == KIND_ARTICLE:
            d = tag_value(it, "d") or str(it.get("id") or "")
            key = ("a", str(it.get("pubkey") or ""), d)
        else:
            key = ("e", str(it.get("id") or ""))
        cur = best.get(key)
        if cur is None or _int(it.get("created_at")) >= _int(cur.get("created_at")):
            best[key] = it
    events = list(best.values())

    tag = str(tag or "").strip().lstrip("#").lower()
    if tag:
        events = [e for e in events if any(t and t[0] == "t" and str(t[1]).lower() == tag for t in event_tags(e))]
    needle = str(search or "").strip().lower()
    if needle:
        events = [
            e for e in events
            if needle in str(e.get("content") or "").lower()
            or needle in article_meta(e).get("title", "").lower()
        ]
    events.sort(key=lambda e: -_int(e.get("created_at")))
    return events[: max(1, int(limit or 200))]


def count_events(base_dir: Path, kinds: Optional[Iterable[int]] = None) -> int:
    ks = [int(k) for k in (kinds or FEED_KINDS)]
    try:
        conn = _connect(base_dir)
        try:
            q = "SELECT COUNT(*) FROM _nostr_events WHERE kind IN (%s)" % (",".join(["?"] * len(ks)))
            return int(conn.execute(q, ks).fetchone()[0])
        finally:
            conn.close()
    except Exception:
        return 0


def article_meta(ev: Dict[str, Any]) -> Dict[str, str]:
    return {
        "title": tag_value(ev, "title"),
        "summary": tag_value(ev, "summary"),
        "image": tag_value(ev, "image"),
        "d": tag_value(ev, "d"),
        "published_at": tag_value(ev, "published_at"),
    }


def _sync_with_filters(base_dir: Path, filters: List[Dict[str, Any]], timeout: float = 10.0) -> Dict[str, Any]:
    events = nc.query_events(base_dir, filters, timeout=timeout)
    stored = 0
    pubkeys: List[str] = []
    for ev in events:
        if cache_event(base_dir, ev):
            stored += 1
        pk = str(ev.get("pubkey") or "").strip().lower()
        if pk:
            pubkeys.append(pk)
    profiles = 0
    try:
        profiles = int((nc.sync_profiles(base_dir, pubkeys, timeout=8.0) or {}).get("stored") or 0)
    except Exception:
        profiles = 0
    return {"count": len(events), "stored": stored, "profiles": profiles}


def sync_discover(base_dir: Path, limit: int = 150, tag: str = "", timeout: float = 10.0) -> Dict[str, Any]:
    tag = str(tag or "").strip().lstrip("#").lower()
    filters: List[Dict[str, Any]] = []
    if tag:
        filters.append({"kinds": list(FEED_KINDS), "#t": [tag], "limit": int(limit or 150)})
    filters.append({"kinds": list(FEED_KINDS), "limit": int(limit or 150)})
    return _sync_with_filters(base_dir, filters, timeout=timeout)


def sync_following(base_dir: Path, authors: List[str], limit: int = 200, timeout: float = 10.0) -> Dict[str, Any]:
    authors = [str(a or "").strip().lower() for a in (authors or []) if str(a or "").strip()]
    if not authors:
        return {"count": 0, "stored": 0, "profiles": 0}
    filters = [{"authors": authors[:400], "kinds": list(FEED_KINDS), "limit": int(limit or 200)}]
    return _sync_with_filters(base_dir, filters, timeout=timeout)


def sync_articles(base_dir: Path, limit: int = 60, timeout: float = 10.0) -> Dict[str, Any]:
    filters = [{"kinds": [KIND_ARTICLE], "limit": int(limit or 60)}]
    return _sync_with_filters(base_dir, filters, timeout=timeout)


def get_event(base_dir: Path, event_id: str) -> Optional[Dict[str, Any]]:
    eid = str(event_id or "").strip()
    if not eid:
        return None
    try:
        conn = _connect(base_dir)
        try:
            row = conn.execute("SELECT * FROM _nostr_events WHERE id=?", (eid,)).fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    return _row_to_event(row) if row else None
