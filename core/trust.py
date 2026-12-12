"""Score de confiance local pour les comptes Nostr (heuristique transparente).

Ce score n'est pas une réputation globale : il est calculé à partir de données
publiques (profil kind 0, notes, réactions, annonces NIP-99, listes de suivi)
et reste stocké en local. Aucun service tiers n'est interrogé.

Deux modes :
- `compute_local` : uniquement le cache local (instantané, hors ligne) ;
- `refresh` : interroge les relais actifs, met à jour le cache puis le score.

Barème (0-100), détaillé pour rester vérifiable :
- profil complet : 0-20
- ancienneté du compte : 0-15
- activité publiée (notes, réactions, annonces) : 0-25
- engagement reçu (réactions sur ses publications) : 0-25
- réseau (comptes suivis) : 0-15
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import nostr_client as nc

_SCHEMA = """
CREATE TABLE IF NOT EXISTS _nostr_trust (
  pubkey TEXT PRIMARY KEY,
  score INTEGER DEFAULT 0,
  components TEXT DEFAULT '{}',
  stats TEXT DEFAULT '{}',
  computed_at INTEGER DEFAULT 0,
  source TEXT DEFAULT 'local'
);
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


def _w(points: float, maximum: float) -> int:
    return max(0, min(int(maximum), int(round(points))))


def _score_from(profile: Dict[str, Any], stats: Dict[str, Any]) -> Dict[str, Any]:
    prof = 0
    if str(profile.get("name") or profile.get("display_name") or "").strip():
        prof += 4
    if str(profile.get("about") or "").strip():
        prof += 6
    if str(profile.get("picture") or "").strip():
        prof += 4
    if str(profile.get("nip05") or "").strip():
        prof += 4
    if str(profile.get("lud16") or profile.get("lud06") or "").strip():
        prof += 2

    age_days = _int(stats.get("age_days"))
    anciennete = _w(min(15, age_days / 30.0), 15)

    acts = _int(stats.get("notes")) + _int(stats.get("reactions_sent")) + _int(stats.get("listings")) + _int(stats.get("reposts"))
    activite = _w(8 * math.log10(1 + acts), 25)

    engagement = _w(8 * math.log10(1 + _int(stats.get("reactions_received")) + 2 * _int(stats.get("zaps"))), 25)

    reseau = _w(_int(stats.get("follows")) / 10.0, 15)

    components = {
        "profil": int(prof),
        "anciennete": anciennete,
        "activite": activite,
        "engagement": engagement,
        "reseau": reseau,
    }
    total = sum(components.values())
    return {
        "score": max(0, min(100, int(total))),
        "components": components,
        "stats": stats,
        "source": "local",
        "computed_at": int(time.time()),
    }


def _local_stats(base_dir: Path, pk: str) -> Dict[str, Any]:
    stats = {
        "notes": 0, "reactions_sent": 0, "reactions_received": 0,
        "listings": 0, "listings_sold": 0, "reposts": 0, "follows": 0,
        "zaps": 0, "first_at": 0, "age_days": 0,
    }
    conn = None
    try:
        conn = sqlite3.connect(str(nc.db_path(base_dir)))
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n, MIN(created_at) AS first FROM _nostr_forum_posts WHERE lower(pubkey)=?",
                (pk,),
            ).fetchone()
            stats["notes"] = _int(row["n"])
            stats["first_at"] = _int(row["first"])
        except Exception:
            pass
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM _nostr_reactions WHERE lower(pubkey)=?", (pk,)).fetchone()
            stats["reactions_sent"] = _int(row["n"])
        except Exception:
            pass
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM _nostr_reactions r "
                "JOIN _nostr_forum_posts p ON r.target_event_id = p.id "
                "WHERE lower(p.pubkey)=?",
                (pk,),
            ).fetchone()
            stats["reactions_received"] = _int(row["n"])
        except Exception:
            pass
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM _nostr_listings WHERE lower(pubkey)=? AND deleted=0",
                (pk,),
            ).fetchone()
            stats["listings"] = _int(row["n"])
            row2 = conn.execute(
                "SELECT COUNT(*) AS n FROM _nostr_listings WHERE lower(pubkey)=? AND deleted=0 AND status='sold'",
                (pk,),
            ).fetchone()
            stats["listings_sold"] = _int(row2["n"])
        except Exception:
            pass
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM _nostr_forum_posts WHERE lower(pubkey)=? AND kind=6",
                (pk,),
            ).fetchone()
            stats["reposts"] = _int(row["n"])
            first_row = conn.execute(
                "SELECT MIN(created_at) AS first FROM _nostr_forum_posts WHERE lower(pubkey)=?",
                (pk,),
            ).fetchone()
            first = _int(first_row["first"] if first_row else 0)
            if first and (not stats["first_at"] or first < stats["first_at"]):
                stats["first_at"] = first
        except Exception:
            pass
    except Exception:
        pass
    finally:
        try:
            if conn:
                conn.close()
        except Exception:
            pass
    if stats["first_at"]:
        stats["age_days"] = max(0, int((time.time() - stats["first_at"]) / 86400))
    return stats


def _local_profile(base_dir: Path, pk: str) -> Dict[str, Any]:
    try:
        return nc.get_profiles(base_dir, [pk]).get(pk, {}) or {}
    except Exception:
        return {}


def compute_local(base_dir: Path, pubkey: str, store: bool = True) -> Dict[str, Any]:
    pk = str(pubkey or "").strip().lower()
    if not pk:
        return {"score": 0, "components": {}, "stats": {}, "source": "local", "computed_at": int(time.time())}
    data = _score_from(_local_profile(base_dir, pk), _local_stats(base_dir, pk))
    if store:
        put_cached(base_dir, pk, data)
    return data


def refresh(base_dir: Path, pubkey: str, timeout: float = 10.0) -> Dict[str, Any]:
    """Requête relais (profil, notes, réactions, annonces, follows) puis score."""
    pk = str(pubkey or "").strip().lower()
    if not pk:
        return compute_local(base_dir, pubkey)
    filters = [
        {"authors": [pk], "kinds": [0], "limit": 1},
        {"authors": [pk], "kinds": [1], "limit": 200},
        {"authors": [pk], "kinds": [6], "limit": 50},
        {"authors": [pk], "kinds": [7], "limit": 200},
        {"authors": [pk], "kinds": [30402], "limit": 100},
        {"authors": [pk], "kinds": [3], "limit": 1},
        {"kinds": [7], "#p": [pk], "limit": 200},
    ]
    events = nc.query_events(base_dir, filters, timeout=timeout)
    stats = {
        "notes": 0, "reactions_sent": 0, "reactions_received": 0,
        "listings": 0, "listings_sold": 0, "reposts": 0, "follows": 0,
        "zaps": 0, "first_at": 0, "age_days": 0,
    }
    profile: Dict[str, Any] = {}
    profile_created = 0
    listing_ds = set()
    follows = set()
    for ev in events:
        kind = _int(ev.get("kind"))
        created = _int(ev.get("created_at"))
        if created and (not stats["first_at"] or created < stats["first_at"]):
            stats["first_at"] = created
        if kind == 0:
            if created >= profile_created:
                profile_created = created
                try:
                    profile = json.loads(ev.get("content") or "{}")
                except Exception:
                    profile = {}
            try:
                nc.upsert_profile(base_dir, ev)
            except Exception:
                pass
        elif kind == 1:
            stats["notes"] += 1
        elif kind == 6:
            stats["reposts"] += 1
        elif kind == 7:
            # soit une réaction envoyée par ce compte, soit reçue (filtre #p)
            if str(ev.get("pubkey") or "").lower() == pk:
                stats["reactions_sent"] += 1
            else:
                stats["reactions_received"] += 1
        elif kind == 30402:
            d = ""
            for t in ev.get("tags") or []:
                if isinstance(t, list) and len(t) >= 2 and t[0] == "d":
                    d = str(t[1])
                    break
            key = d or str(ev.get("id") or "")
            if key not in listing_ds:
                listing_ds.add(key)
                stats["listings"] += 1
            try:
                from core import nostr_listings as nl
                nl.cache_listing(base_dir, ev)
            except Exception:
                pass
        elif kind == 3:
            for t in ev.get("tags") or []:
                if isinstance(t, list) and len(t) >= 2 and t[0] == "p":
                    follows.add(str(t[1]).lower())
    stats["follows"] = len(follows)
    if not profile:
        profile = _local_profile(base_dir, pk)
    local = _local_stats(base_dir, pk)
    # on garde le meilleur des deux pour l'ancienneté (cache vs relais)
    if not stats["first_at"] or (local.get("first_at") and local["first_at"] < stats["first_at"]):
        stats["first_at"] = local.get("first_at") or stats["first_at"]
    if stats["first_at"]:
        stats["age_days"] = max(0, int((time.time() - stats["first_at"]) / 86400))
    # les annonces marquées "sold" dans le cache local enrichissent le détail
    try:
        conn = sqlite3.connect(str(nc.db_path(base_dir)))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM _nostr_listings WHERE lower(pubkey)=? AND deleted=0 AND status='sold'",
            (pk,),
        ).fetchone()
        stats["listings_sold"] = _int(row["n"] if row else 0)
        conn.close()
    except Exception:
        pass
    data = _score_from(profile, stats)
    data["source"] = "relay"
    put_cached(base_dir, pk, data)
    return data


def put_cached(base_dir: Path, pubkey: str, data: Dict[str, Any]) -> None:
    pk = str(pubkey or "").strip().lower()
    if not pk:
        return
    try:
        conn = _connect(base_dir)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO _nostr_trust(pubkey,score,components,stats,computed_at,source) VALUES(?,?,?,?,?,?)",
                (
                    pk,
                    _int(data.get("score")),
                    json.dumps(data.get("components") or {}, ensure_ascii=False),
                    json.dumps(data.get("stats") or {}, ensure_ascii=False),
                    _int(data.get("computed_at"), int(time.time())),
                    str(data.get("source") or "local"),
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def get_cached(base_dir: Path, pubkey: str) -> Optional[Dict[str, Any]]:
    pk = str(pubkey or "").strip().lower()
    if not pk:
        return None
    try:
        conn = _connect(base_dir)
        try:
            row = conn.execute("SELECT * FROM _nostr_trust WHERE pubkey=?", (pk,)).fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    return _decode(row) if row else None


def get_cached_many(base_dir: Path, pubkeys: List[str]) -> Dict[str, Dict[str, Any]]:
    keys = sorted({str(p or "").strip().lower() for p in (pubkeys or []) if str(p or "").strip()})
    if not keys:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        conn = _connect(base_dir)
        try:
            for i in range(0, len(keys), 200):
                chunk = keys[i:i + 200]
                q = "SELECT * FROM _nostr_trust WHERE pubkey IN (%s)" % (",".join(["?"] * len(chunk)))
                for row in conn.execute(q, chunk).fetchall():
                    out[str(row["pubkey"])] = _decode(row)
        finally:
            conn.close()
    except Exception:
        return {}
    return out


def _decode(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    for key in ("components", "stats"):
        try:
            data[key] = json.loads(data.get(key) or "{}")
        except Exception:
            data[key] = {}
    data["score"] = _int(data.get("score"))
    data["computed_at"] = _int(data.get("computed_at"))
    return data


def label_for(score: int, lang: str = "fr") -> str:
    s = _int(score)
    if lang == "en":
        if s >= 70:
            return "High"
        if s >= 40:
            return "Medium"
        return "Low"
    if s >= 70:
        return "élevée"
    if s >= 40:
        return "moyenne"
    return "faible"
