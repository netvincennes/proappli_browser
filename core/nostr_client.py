from __future__ import annotations

"""Minimal Nostr relay client for Private Browser (MVP).

- Uses websocket-client style? not installed. websockets 10.4 async is available.
- We provide simple sync wrappers using asyncio.run for short-lived relay calls.
- Stores local DM/forum cache in SQLite.
"""

import asyncio
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import websockets

from core.nostr_nip import (
    event_id_hex, sign_event, ensure_nostr_keys, normalize_pubkey_hex, pubhex_from_npub, privhex_from_nsec,
)
from core.nostr_nip04 import encrypt as nip04_encrypt, decrypt as nip04_decrypt
from core.nostr_nip44 import encrypt as nip44_encrypt, decrypt as nip44_decrypt
from core.nostr_nip17 import build_nip17_dm, build_nip17_dm_for_sender_copy, unwrap_nip17

DEFAULT_RELAYS = [
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.nostr.band",
]


def db_path(base_dir: Path) -> Path:
    p = base_dir / "profiles" / "default"
    p.mkdir(parents=True, exist_ok=True)
    return p / "nostr.db"


PROFILE_RELAYS = [
    "wss://purplepag.es",
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.nostr.band",
]


def _connect(base_dir: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path(base_dir)))
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS _nostr_relays (url TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, last_ok_at TEXT DEFAULT '')")
    conn.execute("CREATE TABLE IF NOT EXISTS _nostr_dms (id TEXT PRIMARY KEY, pubkey TEXT, peer TEXT, direction TEXT, created_at INTEGER, content TEXT, kind INTEGER, ok INTEGER DEFAULT 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS _nostr_forum_posts (id TEXT PRIMARY KEY, channel TEXT, pubkey TEXT, created_at INTEGER, content TEXT, kind INTEGER, reply_to TEXT DEFAULT '', root_id TEXT DEFAULT '', repost_of TEXT DEFAULT '')")
    conn.execute("CREATE TABLE IF NOT EXISTS _nostr_profiles (pubkey TEXT PRIMARY KEY, name TEXT, display_name TEXT, picture TEXT, nip05 TEXT, about TEXT, created_at INTEGER, raw TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS _nostr_reactions (id TEXT PRIMARY KEY, target_event_id TEXT, pubkey TEXT, content TEXT, created_at INTEGER)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_dm_peer_time ON _nostr_dms(peer, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_forum_chan_time ON _nostr_forum_posts(channel, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_react_target ON _nostr_reactions(target_event_id, created_at)")
    # lightweight migrations
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(_nostr_forum_posts)").fetchall()}
        for col in ('reply_to', 'root_id', 'repost_of'):
            if col not in cols:
                conn.execute(f"ALTER TABLE _nostr_forum_posts ADD COLUMN {col} TEXT DEFAULT ''")
    except Exception:
        pass
    conn.commit()
    # seed relays
    cur = conn.execute("SELECT COUNT(*) AS n FROM _nostr_relays")
    if int(cur.fetchone()["n"]) == 0:
        for u in DEFAULT_RELAYS:
            conn.execute("INSERT OR IGNORE INTO _nostr_relays(url,enabled,last_ok_at) VALUES(?,1,'')", (u,))
        conn.commit()
    return conn


def list_relays(base_dir: Path) -> List[Dict[str, Any]]:
    with _connect(base_dir) as conn:
        rows = conn.execute("SELECT url,enabled,last_ok_at FROM _nostr_relays ORDER BY url").fetchall()
    return [{"url": r["url"], "enabled": bool(r["enabled"]), "last_ok_at": r["last_ok_at"] or ""} for r in rows]


def set_relays(base_dir: Path, urls: List[str]) -> None:
    clean = []
    for u in urls:
        u = (u or "").strip()
        if not u:
            continue
        if not (u.startswith("wss://") or u.startswith("ws://")):
            continue
        clean.append(u)
    if not clean:
        clean = list(DEFAULT_RELAYS)
    with _connect(base_dir) as conn:
        conn.execute("DELETE FROM _nostr_relays")
        for u in clean:
            conn.execute("INSERT OR IGNORE INTO _nostr_relays(url,enabled,last_ok_at) VALUES(?,1,'')", (u,))
        conn.commit()


def _enabled_relays(base_dir: Path) -> List[str]:
    relays = [r["url"] for r in list_relays(base_dir) if r.get("enabled")]
    return relays or list(DEFAULT_RELAYS)


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def normalize_pubkey(value: str) -> str:
    v = (value or "").strip()
    if not v:
        raise ValueError("pubkey vide")
    # accept nostr: URIs, nprofile, npub, hex
    from core.nostr_nip import pubhex_from_any
    try:
        return pubhex_from_any(v)
    except Exception:
        from core.nostr_nip import find_address
        found = find_address(v)         # message entier collé : l'adresse est dedans
        if found:
            return pubhex_from_any(found)
        # backward-compatible fallback
        if v.lower().startswith("npub1"):
            return pubhex_from_npub(v)
        return normalize_pubkey_hex(v)


def _event_from_row(row: sqlite3.Row) -> Dict[str, Any]:
    return dict(row)


def cache_dm(base_dir: Path, ev: Dict[str, Any], my_pubhex: str, peer: str, direction: str, plaintext: str, ok: bool = True) -> None:
    with _connect(base_dir) as conn:
        eid = str(ev.get("id") or "")
        created_at = int(ev.get("created_at") or 0)
        # avoid duplicates (e.g. NIP-17 sender copy + local outgoing cache)
        if eid:
            row = conn.execute("SELECT 1 FROM _nostr_dms WHERE id=? LIMIT 1", (eid,)).fetchone()
            if row:
                return
        row = conn.execute(
            """SELECT id FROM _nostr_dms
               WHERE peer=? AND direction=? AND content=? AND ABS(created_at-?) <= 120
               LIMIT 1""",
            (peer, direction, plaintext, created_at),
        ).fetchone()
        if row:
            return
        if not eid:
            eid = f"local-{hash((peer,direction,created_at,plaintext)) & 0xffffffffffffffff:x}"
        conn.execute(
            "INSERT OR REPLACE INTO _nostr_dms(id,pubkey,peer,direction,created_at,content,kind,ok) VALUES(?,?,?,?,?,?,?,?)",
            (eid, str(ev.get("pubkey") or ""), peer, direction, created_at, plaintext, int(ev.get("kind") or 0), 1 if ok else 0),
        )
        conn.commit()
    # Link peer to unified contacts table.
    try:
        from core.storage import upsert_contact_nostr
        from core.nostr_nip import nip19_encode
        npub = ''
        try:
            npub = nip19_encode('npub', bytes.fromhex(peer))
        except Exception:
            npub = ''
        upsert_contact_nostr(base_dir, peer, npub=npub, source='dm')
    except Exception:
        pass


def list_dm_peers(base_dir: Path) -> List[Dict[str, Any]]:
    with _connect(base_dir) as conn:
        rows = conn.execute(
            """
            SELECT peer, MAX(created_at) AS last_at,
                   (SELECT content FROM _nostr_dms d2 WHERE d2.peer=d.peer ORDER BY created_at DESC LIMIT 1) AS last_content
            FROM _nostr_dms d
            GROUP BY peer ORDER BY last_at DESC LIMIT 100
            """
        ).fetchall()
    return [{"peer": r["peer"], "last_at": int(r["last_at"] or 0), "last_content": r["last_content"] or ""} for r in rows]


def list_dms(base_dir: Path, peer: str, limit: int = 200) -> List[Dict[str, Any]]:
    with _connect(base_dir) as conn:
        rows = conn.execute(
            "SELECT id,pubkey,peer,direction,created_at,content,kind,ok FROM _nostr_dms WHERE peer=? ORDER BY created_at ASC LIMIT ?",
            (peer, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def _event_tag_value(ev: Dict[str, Any], name: str) -> str:
    for t in (ev.get('tags') or []):
        if isinstance(t, list) and len(t) >= 2 and str(t[0]) == name:
            return str(t[1] or '')
    return ''


def _forum_reply_meta(ev: Dict[str, Any]) -> tuple[str, str]:
    # NIP-10 simplified: prefer marked tags, else positional e tags.
    root = ''
    reply = ''
    e_tags = [t for t in (ev.get('tags') or []) if isinstance(t, list) and len(t) >= 2 and t[0] == 'e']
    for t in e_tags:
        marker = str(t[3]) if len(t) >= 4 else ''
        val = str(t[1] or '')
        if marker == 'root' and not root:
            root = val
        elif marker == 'reply':
            reply = val
    if not reply and e_tags:
        # positional: last is reply, first is root
        reply = str(e_tags[-1][1] or '')
        root = str(e_tags[0][1] or reply)
    if not root:
        root = reply
    return reply, root


def cache_forum_post(base_dir: Path, ev: Dict[str, Any], channel: str) -> None:
    reply_to, root_id = _forum_reply_meta(ev)
    repost_of = ''
    if int(ev.get('kind') or 0) == 6:
        repost_of = _event_tag_value(ev, 'e')
    with _connect(base_dir) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO _nostr_forum_posts(id,channel,pubkey,created_at,content,kind,reply_to,root_id,repost_of) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                str(ev.get("id") or ""), channel, str(ev.get("pubkey") or ""), int(ev.get("created_at") or 0),
                str(ev.get("content") or ""), int(ev.get("kind") or 1), reply_to, root_id, repost_of,
            ),
        )
        conn.commit()


def _safe_profile_json(content: str) -> Dict[str, Any]:
    try:
        obj = json.loads(content or "{}")
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def upsert_profile(base_dir: Path, ev: Dict[str, Any]) -> None:
    pubkey = str(ev.get("pubkey") or "").strip().lower()
    if not pubkey:
        return
    created_at = int(ev.get("created_at") or 0)
    meta = _safe_profile_json(str(ev.get("content") or ""))
    name = str(meta.get("name") or "").strip()
    display_name = str(meta.get("display_name") or meta.get("displayName") or "").strip()
    picture = str(meta.get("picture") or "").strip()
    nip05 = str(meta.get("nip05") or "").strip()
    about = str(meta.get("about") or "").strip()
    raw = str(ev.get("content") or "")
    with _connect(base_dir) as conn:
        row = conn.execute("SELECT created_at FROM _nostr_profiles WHERE pubkey=?", (pubkey,)).fetchone()
        if row and int(row["created_at"] or 0) > created_at:
            return
        conn.execute(
            """INSERT OR REPLACE INTO _nostr_profiles(pubkey,name,display_name,picture,nip05,about,created_at,raw)
                 VALUES(?,?,?,?,?,?,?,?)""",
            (pubkey, name, display_name, picture, nip05, about, created_at, raw),
        )
        conn.commit()
    # Link to unified contacts table (browser.db) for DM/forums/mail/agenda.
    try:
        from core.storage import upsert_contact_nostr
        from core.nostr_nip import nip19_encode
        npub = ''
        try:
            npub = nip19_encode('npub', bytes.fromhex(pubkey))
        except Exception:
            npub = ''
        upsert_contact_nostr(
            base_dir, pubkey, npub=npub, display_name=display_name, name=name,
            picture_url=picture, nip05=nip05, about=about, source='nostr',
        )
    except Exception:
        pass


def get_profiles(base_dir: Path, pubkeys: List[str]) -> Dict[str, Dict[str, Any]]:
    keys = [str(p or "").strip().lower() for p in pubkeys if str(p or "").strip()]
    if not keys:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    with _connect(base_dir) as conn:
        # chunk to avoid too many SQL vars
        for i in range(0, len(keys), 200):
            chunk = keys[i:i+200]
            q = "SELECT pubkey,name,display_name,picture,nip05,about,created_at FROM _nostr_profiles WHERE pubkey IN (%s)" % (",".join(["?"] * len(chunk)))
            rows = conn.execute(q, chunk).fetchall()
            for r in rows:
                out[str(r["pubkey"])] = dict(r)
    return out


def get_profile_lud16(base_dir: Path, pubkey: str) -> str:
    """Return the lud16 Lightning address stored in a cached kind 0 profile."""
    pk = str(pubkey or "").strip().lower()
    if len(pk) != 64:
        return ""
    try:
        with _connect(base_dir) as conn:
            row = conn.execute("SELECT raw FROM _nostr_profiles WHERE pubkey=?", (pk,)).fetchone()
        if not row:
            return ""
        meta = _safe_profile_json(str(row["raw"] or ""))
        return str(meta.get("lud16") or "").strip()
    except Exception:
        return ""


def sync_profiles(base_dir: Path, pubkeys: List[str], timeout: float = 8.0) -> Dict[str, Any]:
    # only hex pubkeys
    clean = []
    seen = set()
    for p in pubkeys:
        p = str(p or "").strip().lower()
        if len(p) == 64 and all(c in "0123456789abcdef" for c in p) and p not in seen:
            seen.add(p)
            clean.append(p)
    if not clean:
        return {"count": 0, "stored": 0}
    # skip ones we already have? fetch anyway to refresh lightly? keep simple: fetch missing/old
    existing = get_profiles(base_dir, clean)
    missing = [p for p in clean if p not in existing]
    to_fetch = missing or clean[:50]
    if not to_fetch:
        return {"count": 0, "stored": 0}
    filters = [{"kinds": [0], "authors": to_fetch, "limit": len(to_fetch)}]
    events = query_events(base_dir, filters, relays=PROFILE_RELAYS, timeout=timeout)
    stored = 0
    for ev in events:
        try:
            if int(ev.get("kind") or 0) != 0:
                continue
            upsert_profile(base_dir, ev)
            stored += 1
        except Exception:
            continue
    return {"count": len(events), "stored": stored, "requested": len(to_fetch)}


def list_forum_posts(base_dir: Path, channel: str = "public", limit: int = 200) -> List[Dict[str, Any]]:
    with _connect(base_dir) as conn:
        rows = conn.execute(
            """SELECT id,channel,pubkey,created_at,content,kind,reply_to,root_id,repost_of
                 FROM _nostr_forum_posts WHERE channel=? ORDER BY created_at DESC LIMIT ?""",
            (channel, int(limit)),
        ).fetchall()
    items = [dict(r) for r in rows]
    items.reverse()
    return items


def cache_reaction(base_dir: Path, ev: Dict[str, Any]) -> None:
    target = _event_tag_value(ev, 'e')
    if not target:
        return
    with _connect(base_dir) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO _nostr_reactions(id,target_event_id,pubkey,content,created_at) VALUES(?,?,?,?,?)",
            (str(ev.get('id') or ''), target, str(ev.get('pubkey') or ''), str(ev.get('content') or '+'), int(ev.get('created_at') or 0)),
        )
        conn.commit()


def list_reactions_for_posts(base_dir: Path, event_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    ids = [str(x or '').strip() for x in event_ids if str(x or '').strip()]
    if not ids:
        return {}
    out: Dict[str, Dict[str, Any]] = {i: {'counts': {}, 'mine': [], 'total': 0} for i in ids}
    with _connect(base_dir) as conn:
        for i in range(0, len(ids), 200):
            chunk = ids[i:i+200]
            q = "SELECT target_event_id,pubkey,content,created_at FROM _nostr_reactions WHERE target_event_id IN (%s) ORDER BY created_at ASC" % (','.join(['?'] * len(chunk)))
            rows = conn.execute(q, chunk).fetchall()
            for r in rows:
                tid = str(r['target_event_id'] or '')
                item = out.setdefault(tid, {'counts': {}, 'mine': [], 'total': 0})
                content = str(r['content'] or '+').strip() or '+'
                if content == '+':
                    content = '❤️'
                item['counts'][content] = int(item['counts'].get(content, 0)) + 1
                item['total'] = int(item.get('total', 0)) + 1
                item.setdefault('pubkeys', set()).add(str(r['pubkey'] or '').lower())
    # make JSON-safe
    for v in out.values():
        pks = v.pop('pubkeys', set())
        v['pubkeys'] = list(pks)
    return out


async def _publish_one(url: str, event: Dict[str, Any], timeout: float = 8.0) -> Dict[str, Any]:
    try:
        async with websockets.connect(url, open_timeout=timeout, close_timeout=2, max_size=2**20) as ws:
            await ws.send(_json_dumps(["EVENT", event]))
            # wait for OK
            end = time.time() + timeout
            while time.time() < end:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=max(0.2, end - time.time()))
                except asyncio.TimeoutError:
                    break
                try:
                    data = json.loads(msg)
                except Exception:
                    continue
                if isinstance(data, list) and data and data[0] == "OK":
                    ok = bool(data[2]) if len(data) > 2 else False
                    reason = str(data[3]) if len(data) > 3 else ""
                    return {"url": url, "ok": ok, "reason": reason}
            return {"url": url, "ok": False, "reason": "no OK response"}
    except Exception as e:
        return {"url": url, "ok": False, "reason": str(e)}


async def _query_one(url: str, filters: List[Dict[str, Any]], timeout: float = 8.0) -> Dict[str, Any]:
    events: List[Dict[str, Any]] = []
    try:
        async with websockets.connect(url, open_timeout=timeout, close_timeout=2, max_size=2**20) as ws:
            sub = "pb" + str(int(time.time() * 1000))[-8:]
            await ws.send(_json_dumps(["REQ", sub, *filters]))
            end = time.time() + timeout
            while time.time() < end:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=max(0.2, end - time.time()))
                except asyncio.TimeoutError:
                    break
                try:
                    data = json.loads(msg)
                except Exception:
                    continue
                if not isinstance(data, list) or not data:
                    continue
                if data[0] == "EVENT" and len(data) >= 3 and isinstance(data[2], dict):
                    events.append(data[2])
                elif data[0] == "EOSE":
                    break
                elif data[0] == "NOTICE":
                    pass
            try:
                await ws.send(_json_dumps(["CLOSE", sub]))
            except Exception:
                pass
            return {"url": url, "ok": True, "events": events}
    except Exception as e:
        return {"url": url, "ok": False, "reason": str(e), "events": []}


def publish_event(base_dir: Path, event: Dict[str, Any], relays: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    relays = relays or _enabled_relays(base_dir)
    async def run():
        return await asyncio.gather(*[_publish_one(u, event) for u in relays])
    try:
        return list(asyncio.run(run()))
    except RuntimeError:
        # fallback: new loop
        loop = asyncio.new_event_loop()
        try:
            return list(loop.run_until_complete(run()))
        finally:
            loop.close()


def query_events(base_dir: Path, filters: List[Dict[str, Any]], relays: Optional[List[str]] = None, timeout: float = 8.0) -> List[Dict[str, Any]]:
    relays = relays or _enabled_relays(base_dir)
    async def run():
        return await asyncio.gather(*[_query_one(u, filters, timeout=timeout) for u in relays])
    try:
        results = list(asyncio.run(run()))
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            results = list(loop.run_until_complete(run()))
        finally:
            loop.close()
    # merge unique by id
    seen = set()
    out = []
    for r in results:
        for ev in r.get("events", []) or []:
            eid = str(ev.get("id") or "")
            if not eid or eid in seen:
                continue
            seen.add(eid)
            out.append(ev)
    out.sort(key=lambda e: int(e.get("created_at") or 0))
    return out


def build_dm_event(sender_privhex: str, sender_pubhex: str, recipient_pubhex: str, plaintext: str) -> Dict[str, Any]:
    content = nip04_encrypt(sender_privhex, recipient_pubhex, plaintext)
    ev = {
        "pubkey": sender_pubhex,
        "created_at": int(time.time()),
        "kind": 4,
        "tags": [["p", recipient_pubhex]],
        "content": content,
    }
    return sign_event(ev, sender_privhex, sender_pubhex)


def decrypt_dm_event(ev: Dict[str, Any], my_privhex: str, my_pubhex: str) -> str:
    sender = str(ev.get("pubkey") or "")
    tags = ev.get("tags") or []
    peers = [t[1] for t in tags if isinstance(t, list) and len(t) >= 2 and t[0] == "p"]
    if sender == my_pubhex:
        # outgoing; peer is first p tag
        peer = peers[0] if peers else ""
        if not peer:
            return ""
        return nip04_decrypt(my_privhex, peer, str(ev.get("content") or ""))
    else:
        # incoming from sender
        return nip04_decrypt(my_privhex, sender, str(ev.get("content") or ""))


def dm_peer_for_event(ev: Dict[str, Any], my_pubhex: str) -> str:
    sender = str(ev.get("pubkey") or "")
    tags = ev.get("tags") or []
    peers = [t[1] for t in tags if isinstance(t, list) and len(t) >= 2 and t[0] == "p"]
    if sender == my_pubhex:
        return peers[0] if peers else ""
    return sender


def send_dm(base_dir: Path, sender_privhex: str, sender_pubhex: str, recipient: str, plaintext: str, prefer_nip17: bool = True) -> Dict[str, Any]:
    """Send a DM.
    Default: NIP-17 (kind 1059 gift wrap, NIP-44 encrypted). Fallback: NIP-04.
    Also stores a local outgoing copy so the conversation shows the sent message.
    """
    recipient_pubhex = normalize_pubkey(recipient)
    results = []
    ev = None
    mode = "nip17"
    if prefer_nip17:
        try:
            ev = build_nip17_dm(sender_privhex, sender_pubhex, recipient_pubhex, plaintext)
            results = publish_event(base_dir, ev)
            # also publish sender copy (so sender can sync from relays on other device)
            try:
                copy_ev = build_nip17_dm_for_sender_copy(sender_privhex, sender_pubhex, recipient_pubhex, plaintext)
                publish_event(base_dir, copy_ev)
            except Exception:
                pass
        except Exception:
            ev = None
            results = []
            mode = "nip04"
    if ev is None:
        mode = "nip04"
        ev = build_dm_event(sender_privhex, sender_pubhex, recipient_pubhex, plaintext)
        results = publish_event(base_dir, ev)

    ok = any(r.get("ok") for r in results)
    # cache outgoing locally (plaintext) for UI
    cache_ev = dict(ev)
    cache_ev["pubkey"] = sender_pubhex
    cache_ev["created_at"] = int(cache_ev.get("created_at") or time.time())
    cache_dm(base_dir, cache_ev, sender_pubhex, recipient_pubhex, "out", plaintext, ok=ok)
    return {"event": ev, "results": results, "peer": recipient_pubhex, "ok": ok, "mode": mode}


def sync_dms(base_dir: Path, my_privhex: str, my_pubhex: str, limit: int = 100) -> Dict[str, Any]:
    """Fetch DMs from relays.
    - NIP-04 (kind 4): legacy DMs (read/write support).
    - NIP-17 (kind 1059 gift wraps): modern private DMs (read support; send also supported).
    """
    filters = [
        # NIP-04
        {"kinds": [4], "#p": [my_pubhex], "limit": limit},
        {"kinds": [4], "authors": [my_pubhex], "limit": limit},
        # NIP-17 gift wraps addressed to me
        {"kinds": [1059], "#p": [my_pubhex], "limit": limit},
    ]
    events = query_events(base_dir, filters)
    new_count = 0
    for ev in events:
        try:
            kind = int(ev.get("kind") or 0)
            if kind == 4:
                peer = dm_peer_for_event(ev, my_pubhex)
                if not peer:
                    continue
                direction = "out" if str(ev.get("pubkey") or "") == my_pubhex else "in"
                plain = decrypt_dm_event(ev, my_privhex, my_pubhex)
                cache_dm(base_dir, ev, my_pubhex, peer, direction, plain, ok=True)
                new_count += 1
            elif kind == 1059:
                try:
                    un = unwrap_nip17(ev, my_privhex, my_pubhex)
                except Exception:
                    continue
                peer = str(un.get("peer") or "")
                if not peer:
                    continue
                direction = "out" if str(un.get("sender") or "") == my_pubhex else "in"
                # use rumor created_at if present
                ev2 = dict(ev)
                if un.get("created_at"):
                    ev2["created_at"] = int(un.get("created_at") or ev.get("created_at") or 0)
                # store sender as real sender (not wrapper pubkey)
                ev2["pubkey"] = str(un.get("sender") or ev.get("pubkey") or "")
                cache_dm(base_dir, ev2, my_pubhex, peer, direction, str(un.get("content") or ""), ok=True)
                new_count += 1
        except Exception:
            continue
    return {"count": len(events), "stored": new_count}


def build_forum_event(privhex: str, pubhex: str, content: str, channel: str = "public", reply_to: str = "", root_id: str = "", reply_pubkey: str = "") -> Dict[str, Any]:
    # MVP public post: kind 1 note with a simple channel tag.
    tags = []
    ch = (channel or 'public').strip().lstrip('#').lower() or 'public'
    if ch and ch != "public":
        tags.append(["t", ch])
    # NIP-10 basic markers for replies
    if reply_to:
        root = root_id or reply_to
        if root:
            tags.append(["e", root, "", "root"])
        if reply_to and reply_to != root:
            tags.append(["e", reply_to, "", "reply"])
        elif reply_to and not root_id:
            # single reply
            tags[-1][3] = "reply"
        if reply_pubkey:
            tags.append(["p", reply_pubkey])
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 1,
        "tags": tags,
        "content": content,
    }
    return sign_event(ev, privhex, pubhex)


def publish_forum_post(base_dir: Path, privhex: str, pubhex: str, content: str, channel: str = "public", reply_to: str = "", root_id: str = "", reply_pubkey: str = "") -> Dict[str, Any]:
    ev = build_forum_event(privhex, pubhex, content, channel=channel, reply_to=reply_to, root_id=root_id, reply_pubkey=reply_pubkey)
    results = publish_event(base_dir, ev)
    cache_forum_post(base_dir, ev, (channel or "public").strip().lstrip('#').lower() or "public")
    try:
        from core import nostr_feed as _nf
        _nf.cache_event(base_dir, ev)
    except Exception:
        pass
    return {"event": ev, "results": results}


def build_article_event(privhex: str, pubhex: str, title: str, summary: str = "", content: str = "", image: str = "", slug: str = "") -> Dict[str, Any]:
    import re as _re
    title = (title or "").strip()
    summary = (summary or "").strip()
    content = content or ""
    image = (image or "").strip()
    d = (slug or "").strip()
    if not d:
        d = _re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:48] or hashlib.sha256(content.encode('utf-8')).hexdigest()[:12]
    tags = [["d", d], ["title", title]]
    if summary:
        tags.append(["summary", summary])
    if image.startswith(("https://", "http://")):
        tags.append(["image", image])
    tags.append(["published_at", str(int(time.time()))])
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 30023,
        "tags": tags,
        "content": content,
    }
    return sign_event(ev, privhex, pubhex)


def publish_article(base_dir: Path, privhex: str, pubhex: str, title: str, summary: str = "", content: str = "", image: str = "") -> Dict[str, Any]:
    ev = build_article_event(privhex, pubhex, title=title, summary=summary, content=content, image=image)
    results = publish_event(base_dir, ev)
    try:
        from core import nostr_feed as _nf
        _nf.cache_event(base_dir, ev)
    except Exception:
        pass
    return {"event": ev, "results": results}


def build_reaction_event(privhex: str, pubhex: str, target_event_id: str, target_pubkey: str, content: str = "+") -> Dict[str, Any]:
    tags = [["e", target_event_id]]
    if target_pubkey:
        tags.append(["p", target_pubkey])
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 7,
        "tags": tags,
        "content": content or "+",
    }
    return sign_event(ev, privhex, pubhex)


def publish_reaction(base_dir: Path, privhex: str, pubhex: str, target_event_id: str, target_pubkey: str, content: str = "+") -> Dict[str, Any]:
    ev = build_reaction_event(privhex, pubhex, target_event_id, target_pubkey, content=content)
    results = publish_event(base_dir, ev)
    cache_reaction(base_dir, ev)
    return {"event": ev, "results": results}


def build_repost_event(privhex: str, pubhex: str, target_event: Dict[str, Any], channel: str = "public") -> Dict[str, Any]:
    # kind 6 repost (simple). Include e/p tags and JSON of original when available.
    target_id = str(target_event.get('id') or '')
    target_pub = str(target_event.get('pubkey') or '')
    ch = (channel or 'public').strip().lstrip('#').lower() or 'public'
    tags = [["e", target_id], ["p", target_pub]]
    if ch and ch != 'public':
        tags.append(["t", ch])
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 6,
        "tags": tags,
        "content": json.dumps(target_event, ensure_ascii=False, separators=(",", ":")) if target_event else "",
    }
    return sign_event(ev, privhex, pubhex)


def publish_repost(base_dir: Path, privhex: str, pubhex: str, target_event: Dict[str, Any], channel: str = "public") -> Dict[str, Any]:
    ev = build_repost_event(privhex, pubhex, target_event, channel=channel)
    results = publish_event(base_dir, ev)
    cache_forum_post(base_dir, ev, (channel or 'public').strip().lstrip('#').lower() or 'public')
    return {"event": ev, "results": results}


def get_forum_event(base_dir: Path, event_id: str) -> Optional[Dict[str, Any]]:
    with _connect(base_dir) as conn:
        row = conn.execute(
            "SELECT id,channel,pubkey,created_at,content,kind,reply_to,root_id,repost_of FROM _nostr_forum_posts WHERE id=? LIMIT 1",
            (str(event_id or ''),),
        ).fetchone()
    return dict(row) if row else None


def sync_forum_posts(base_dir: Path, channel: str = "public", limit: int = 100) -> Dict[str, Any]:
    ch = (channel or "public").strip().lstrip("#").lower() or "public"
    if ch != "public":
        filters = [
            {"kinds": [1, 6], "#t": [ch], "limit": limit},
        ]
    else:
        filters = [{"kinds": [1, 6], "limit": limit}]
    events = query_events(base_dir, filters)
    pubkeys = []
    note_ids = []
    for ev in events:
        kind = int(ev.get('kind') or 1)
        if kind == 7:
            cache_reaction(base_dir, ev)
            continue
        cache_forum_post(base_dir, ev, ch)
        pk = str(ev.get("pubkey") or "").strip().lower()
        if pk:
            pubkeys.append(pk)
        eid = str(ev.get('id') or '')
        if eid:
            note_ids.append(eid)
    # fetch reactions for known notes in this channel (best effort)
    try:
        existing = list_forum_posts(base_dir, channel=ch, limit=200)
        ids = [str(x.get('id') or '') for x in existing if x.get('id')]
        if ids:
            react_filters = [{"kinds": [7], "#e": ids[:100], "limit": 300}]
            react_events = query_events(base_dir, react_filters)
            for ev in react_events:
                if int(ev.get('kind') or 0) == 7:
                    cache_reaction(base_dir, ev)
                    pk = str(ev.get('pubkey') or '').strip().lower()
                    if pk:
                        pubkeys.append(pk)
    except Exception:
        pass
    prof = {"count": 0, "stored": 0}
    try:
        prof = sync_profiles(base_dir, pubkeys, timeout=8.0)
    except Exception:
        pass
    return {"count": len(events), "profiles": prof.get("stored", 0), "channel": ch}


def ensure_keys_for_identity(npub: str, nsec: str) -> Dict[str, str]:
    npub2, nsec2, sk, pk = ensure_nostr_keys(npub, nsec)
    return {"npub": npub2, "nsec": nsec2, "privhex": sk, "pubhex": pk}


def get_my_profile(base_dir: Path, pubhex: str) -> Dict[str, Any]:
    if not pubhex:
        return {}
    prof = get_profiles(base_dir, [pubhex]).get(pubhex.lower(), {})
    return prof


def check_published(base_dir: Path, pubhex: str, timeout: float = 8.0) -> Dict[str, Any]:
    """Demande aux relais si le profil public (kind 0) d'UN compte y est.

    Un seul compte par appel, exprès : demander plusieurs comptes ensemble apprendrait aux relais
    qu'ils appartiennent à la même personne.
    """
    pk = normalize_pubkey(pubhex)
    filters = [{"kinds": [0], "authors": [pk], "limit": 1}]

    async def run():
        return await asyncio.gather(*[_query_one(u, filters, timeout=timeout) for u in PROFILE_RELAYS])
    results = list(asyncio.run(run()))
    answered = [r for r in results if r.get("ok")]
    best: Dict[str, Any] = {}
    having = 0
    for r in answered:
        evs = [e for e in r.get("events") or [] if e.get("kind") == 0 and str(e.get("pubkey") or "").lower() == pk]
        having += bool(evs)
        for e in evs:
            if int(e.get("created_at") or 0) > int(best.get("created_at") or 0):
                best = e
    meta = _safe_profile_json(str(best.get("content") or "")) if best else {}
    if best:
        upsert_profile(base_dir, best)
    return {
        "found": bool(best), "having": having, "answered": len(answered), "asked": len(results),
        "name": str(meta.get("display_name") or meta.get("name") or "").strip(),
        "lud16": str(meta.get("lud16") or "").strip(), "created_at": int(best.get("created_at") or 0),
    }


def publish_profile_metadata(base_dir: Path, privhex: str, pubhex: str, metadata: Dict[str, Any], relays: Optional[List[str]] = None) -> Dict[str, Any]:
    """Publish Nostr kind 0 profile metadata (NIP-01). metadata is merged into existing profile."""
    existing = get_my_profile(base_dir, pubhex)
    merged: Dict[str, Any] = {}
    # keep common existing fields
    for k in ("name", "display_name", "about", "picture", "nip05", "lud16", "lud06", "website", "banner"):
        v = existing.get(k)
        if v:
            merged[k] = v
    for k, v in (metadata or {}).items():
        if v is None:
            continue
        if isinstance(v, str):
            v = v.strip()
            if v == "":
                merged.pop(k, None)
                continue
        merged[k] = v
    ev = {
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": 0,
        "tags": [],
        "content": json.dumps(merged, ensure_ascii=False, separators=(",", ":")),
    }
    ev = sign_event(ev, privhex, pubhex)
    target_relays = relays or PROFILE_RELAYS
    results = publish_event(base_dir, ev, relays=target_relays)
    upsert_profile(base_dir, ev)
    return {"event": ev, "results": results, "metadata": merged}
