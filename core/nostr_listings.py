"""Petites annonces Nostr — NIP-99 (classified listings).

- Publication : kind 30402 (annonce) et 30403 (brouillon, non utilisé pour l'instant).
- Suppression : kind 5 avec tags `e` (id) et `a` (adresse 30402:pubkey:d).
- Cache local : table `_nostr_listings` dans profiles/default/nostr.db (même base que DM/forums).
- Réseau uniquement via core.nostr_client (query_events / publish_event).

Aucun compte, aucune télémétrie : tout reste local sauf la publication explicite
de l'utilisateur sur ses relais Nostr.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from core import nostr_client as nc
from core import geohash as gh_mod
from core.nostr_nip import sign_event

KIND_LISTING = 30402
KIND_DRAFT = 30403
KIND_DELETE = 5

_SCHEMA = """
CREATE TABLE IF NOT EXISTS _nostr_listings (
  id TEXT PRIMARY KEY,
  pubkey TEXT,
  d TEXT,
  title TEXT,
  summary TEXT,
  content TEXT,
  price TEXT,
  currency TEXT,
  frequency TEXT,
  location TEXT,
  status TEXT,
  geohash TEXT,
  lat REAL,
  lon REAL,
  categories TEXT,
  images TEXT,
  published_at INTEGER,
  created_at INTEGER,
  deleted INTEGER DEFAULT 0,
  raw TEXT
);
CREATE INDEX IF NOT EXISTS idx_listings_created ON _nostr_listings(created_at);
CREATE INDEX IF NOT EXISTS idx_listings_author ON _nostr_listings(pubkey, d);
CREATE TABLE IF NOT EXISTS _nostr_listing_deletions (
  address TEXT PRIMARY KEY,
  deleted_at INTEGER
);
"""

# Devises proposées dans l'interface (code, libellé court).
CURRENCIES = ["EUR", "USD", "GBP", "CHF", "CAD", "BTC", "SAT"]
FREQUENCIES = ["", "hour", "day", "week", "month", "year"]


def _connect(base_dir: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(nc.db_path(base_dir)))
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    # migration douce des bases existantes
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(_nostr_listings)").fetchall()}
        for col, typ in (("geohash", "TEXT"), ("lat", "REAL"), ("lon", "REAL")):
            if col not in cols:
                conn.execute(f"ALTER TABLE _nostr_listings ADD COLUMN {col} {typ}")
    except Exception:
        pass
    conn.commit()
    return conn


def ads_prefs_path(base_dir: Path) -> Path:
    return Path(base_dir) / "profiles" / "default" / "ads.json"


def load_ads_prefs(base_dir: Path) -> Dict[str, Any]:
    try:
        with open(ads_prefs_path(base_dir), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_ads_prefs(base_dir: Path, prefs: Dict[str, Any]) -> None:
    p = ads_prefs_path(base_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(prefs or {}, f, ensure_ascii=False, indent=2)
        tmp.replace(p)
        try:
            p.chmod(0o600)
        except Exception:
            pass
    except Exception:
        pass


# --- Lecture d'événement -----------------------------------------------------

def _tag(ev: Dict[str, Any], name: str) -> Optional[List[str]]:
    for t in ev.get("tags") or []:
        if isinstance(t, list) and len(t) >= 2 and t[0] == name:
            return t
    return None


def _tag_value(ev: Dict[str, Any], name: str, default: str = "") -> str:
    t = _tag(ev, name)
    return str(t[1]) if t else default


def _int_or(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_numeric(value: Any) -> str:
    """'12,50 €' -> '12.50' ; renvoie '' si non numérique."""
    s = str(value or "").strip().replace(" ", "").replace("\u00a0", "")
    for junk in ("€", "$", "£", "₿"):
        s = s.replace(junk, "")
    s = s.replace(",", ".")
    if not s:
        return ""
    try:
        num = float(s)
    except ValueError:
        return ""
    if num < 0:
        return ""
    if num == int(num):
        return str(int(num))
    return ("%.8f" % num).rstrip("0").rstrip(".")


def normalize_currency(value: Any) -> str:
    c = str(value or "").strip()
    if not c:
        return ""
    if len(c) <= 3 and c.isalpha():
        return c.upper() if c.islower() and c.upper() in ("EUR", "USD", "GBP", "CHF", "CAD") else c.upper()
    return c[:8]


def parse_listing(ev: Dict[str, Any]) -> Dict[str, Any]:
    """Transforme un événement kind 30402 en dictionnaire prêt pour le cache/l'UI."""
    price_tag = _tag(ev, "price") or []
    images = []
    categories = []
    for t in ev.get("tags") or []:
        if not isinstance(t, list) or len(t) < 2:
            continue
        if t[0] == "image":
            images.append({
                "url": str(t[1]),
                "dims": str(t[2]) if len(t) > 2 else "",
                "alt": str(t[3]) if len(t) > 3 else "",
            })
        elif t[0] == "t" and str(t[1]).strip():
            cat = str(t[1]).strip().lstrip("#").lower()
            if cat not in categories:
                categories.append(cat)
    geoh = (_tag_value(ev, "g") or "").strip().lower()
    # si plusieurs tags g (précisions multiples), on garde le plus précis
    for t in ev.get("tags") or []:
        if isinstance(t, list) and len(t) >= 2 and t[0] == "g":
            cand = str(t[1]).strip().lower()
            if gh_mod.is_geohash(cand) and len(cand) > len(geoh):
                geoh = cand
    if not gh_mod.is_geohash(geoh):
        geoh = ""
    lat = lon = None
    if geoh:
        try:
            lat, lon, _le, _ln = gh_mod.decode(geoh)
        except Exception:
            lat = lon = None
    return {
        "id": str(ev.get("id") or ""),
        "pubkey": str(ev.get("pubkey") or "").strip().lower(),
        "d": _tag_value(ev, "d") or str(ev.get("id") or ""),
        "title": _tag_value(ev, "title"),
        "summary": _tag_value(ev, "summary"),
        "content": str(ev.get("content") or ""),
        "price": str(price_tag[1]) if len(price_tag) > 1 else "",
        "currency": str(price_tag[2]) if len(price_tag) > 2 else "",
        "frequency": str(price_tag[3]).lower() if len(price_tag) > 3 else "",
        "location": _tag_value(ev, "location"),
        "status": (_tag_value(ev, "status", "active") or "active").lower(),
        "geohash": geoh,
        "lat": lat,
        "lon": lon,
        "categories": categories,
        "images": images,
        "published_at": _int_or(_tag_value(ev, "published_at", "0")),
        "created_at": _int_or(ev.get("created_at")),
        "deleted": 0,
        "raw": json.dumps(ev, ensure_ascii=False),
    }


def address_for(listing: Dict[str, Any]) -> str:
    return "30402:%s:%s" % (str(listing.get("pubkey") or "").lower(), str(listing.get("d") or ""))


# --- Cache local -------------------------------------------------------------

def cache_listing(base_dir: Path, ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    kind = _int_or(ev.get("kind"))
    if kind not in (KIND_LISTING, KIND_DRAFT):
        return None
    item = parse_listing(ev)
    if not item.get("id") or not item.get("pubkey"):
        return None
    conn = _connect(base_dir)
    try:
        addr = address_for(item).lower()
        tomb = conn.execute(
            "SELECT deleted_at FROM _nostr_listing_deletions WHERE address=?",
            (addr,),
        ).fetchone()
        if tomb and _int_or(item.get("created_at")) <= _int_or(tomb["deleted_at"]):
            return None
        conn.execute(
            "INSERT OR REPLACE INTO _nostr_listings"
            "(id,pubkey,d,title,summary,content,price,currency,frequency,location,status,"
            "geohash,lat,lon,categories,images,published_at,created_at,deleted,raw) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                item["id"], item["pubkey"], item["d"], item["title"], item["summary"],
                item["content"], item["price"], item["currency"], item["frequency"],
                item["location"], item["status"], item.get("geohash") or "",
                item.get("lat"), item.get("lon"), json.dumps(item["categories"]),
                json.dumps(item["images"]), item["published_at"], item["created_at"],
                0, item["raw"],
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return item


def mark_deleted(base_dir: Path, event_id: str = "", address: str = "") -> int:
    """Marque comme supprimée(s) les annonces visées par un kind 5 local/relais."""
    conn = _connect(base_dir)
    n = 0
    try:
        if event_id:
            cur = conn.execute("UPDATE _nostr_listings SET deleted=1 WHERE id=?", (event_id,))
            n += cur.rowcount or 0
        addr = str(address or "").strip()
        if addr.startswith("30402:"):
            parts = addr.split(":", 2)
            if len(parts) == 3:
                cur = conn.execute(
                    "UPDATE _nostr_listings SET deleted=1 WHERE lower(pubkey)=lower(?) AND d=?",
                    (parts[1], parts[2]),
                )
                n += cur.rowcount or 0
                conn.execute(
                    "INSERT OR REPLACE INTO _nostr_listing_deletions(address, deleted_at) VALUES(?,?)",
                    (addr.lower(), int(time.time())),
                )
        conn.commit()
    finally:
        conn.close()
    return n


def _decode_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    for key, default in (("categories", []), ("images", [])):
        try:
            item[key] = json.loads(item.get(key) or "[]")
        except Exception:
            item[key] = default
    item["deleted"] = int(item.get("deleted") or 0)
    return item


def list_listings(
    base_dir: Path,
    search: str = "",
    category: str = "",
    author: str = "",
    sort: str = "recent",
    limit: int = 300,
    near: Optional[tuple] = None,
    radius_km: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Annonces du cache local, dédoublonnées par (pubkey, d) en gardant la plus récente."""
    conn = _connect(base_dir)
    try:
        rows = conn.execute(
            "SELECT * FROM _nostr_listings WHERE deleted=0 AND status IS NOT NULL"
        ).fetchall()
    finally:
        conn.close()

    best: Dict[tuple, Dict[str, Any]] = {}
    for row in rows:
        item = _decode_row(row)
        key = (str(item.get("pubkey") or "").lower(), str(item.get("d") or ""))
        cur = best.get(key)
        if cur is None or _int_or(item.get("created_at")) >= _int_or(cur.get("created_at")):
            best[key] = item

    items = list(best.values())
    author = str(author or "").strip().lower()
    if author:
        items = [x for x in items if str(x.get("pubkey") or "").lower() == author]
    cat = str(category or "").strip().lstrip("#").lower()
    if cat:
        items = [x for x in items if cat in [str(c).lower() for c in (x.get("categories") or [])]]
    needle = str(search or "").strip().lower()
    if needle:
        def hit(x):
            blob = " ".join(str(x.get(k) or "") for k in ("title", "summary", "content", "location"))
            blob += " " + " ".join(str(c) for c in (x.get("categories") or []))
            return needle in blob.lower()
        items = [x for x in items if hit(x)]

    def when(x):
        return _int_or(x.get("published_at")) or _int_or(x.get("created_at"))

    def price_key(x):
        try:
            return float(str(x.get("price") or "").replace(",", "."))
        except ValueError:
            return float("inf")

    near_lat = near_lon = None
    if near:
        try:
            near_lat, near_lon = float(near[0]), float(near[1])
        except (TypeError, ValueError):
            near_lat = near_lon = None
    if near_lat is not None:
        for x in items:
            ilat, ilon = x.get("lat"), x.get("lon")
            gh = str(x.get("geohash") or "")
            x["_dist_approx"] = bool(gh) and len(gh) <= 3
            try:
                if gh:
                    plat, plon = gh_mod.nearest_point_in_cell(gh, near_lat, near_lon)
                else:
                    plat, plon = float(ilat), float(ilon)
                x["_dist_km"] = gh_mod.haversine_km(near_lat, near_lon, plat, plon)
            except (TypeError, ValueError):
                x["_dist_km"] = None
        if radius_km:
            try:
                rmax = float(radius_km)
            except (TypeError, ValueError):
                rmax = 0
            if rmax > 0:
                items = [x for x in items if x.get("_dist_km") is not None and x["_dist_km"] <= rmax]

    def dist_key(x):
        d = x.get("_dist_km")
        return (d is None, d if d is not None else 0.0)

    if sort == "distance":
        items.sort(key=lambda x: (dist_key(x), -when(x)))
    elif sort == "price":
        items.sort(key=lambda x: (price_key(x), -when(x)))
    elif sort == "price-desc":
        items.sort(key=lambda x: (-price_key(x) if price_key(x) != float("inf") else float("inf"), -when(x)))
    elif sort == "title":
        items.sort(key=lambda x: str(x.get("title") or "").lower())
    else:
        items.sort(key=lambda x: (-when(x), str(x.get("title") or "").lower()))

    return items[: max(1, int(limit or 300))]


def get_listing(base_dir: Path, pubkey: str, d: str) -> Optional[Dict[str, Any]]:
    """Annonce la plus récente pour (pubkey, d), même si marquée supprimée."""
    pk = str(pubkey or "").strip().lower()
    dd = str(d or "").strip()
    if not pk or not dd:
        return None
    conn = _connect(base_dir)
    try:
        row = conn.execute(
            "SELECT * FROM _nostr_listings WHERE lower(pubkey)=lower(?) AND d=? ORDER BY created_at DESC LIMIT 1",
            (pk, dd),
        ).fetchone()
    finally:
        conn.close()
    return _decode_row(row) if row else None


def count_listings(base_dir: Path) -> int:
    try:
        conn = _connect(base_dir)
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM _nostr_listings WHERE deleted=0").fetchone()
            return int(row["n"] if row else 0)
        finally:
            conn.close()
    except Exception:
        return 0


def categories(base_dir: Path) -> List[tuple]:
    """[(tag, nombre)] trié par nombre décroissant, pour le filtre de la page."""
    counts: Dict[str, int] = {}
    for item in list_listings(base_dir, limit=2000):
        for c in item.get("categories") or []:
            c = str(c).strip().lower()
            if c:
                counts[c] = counts.get(c, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


# --- Réseau ------------------------------------------------------------------

def sync_listings(base_dir: Path, limit: int = 150, timeout: float = 10.0) -> Dict[str, Any]:
    filters = [{"kinds": [KIND_LISTING], "limit": int(limit or 150)}]
    return _sync_with_filters(base_dir, filters, timeout=timeout)


def sync_near(
    base_dir: Path,
    lat: float,
    lon: float,
    radius_km: float = 10.0,
    limit: int = 200,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """Interroge les relais sur les cellules geohash autour d'une position.

    Les filtres `#g` de Nostr sont des correspondances exactes : on énumère
    les cellules aux précisions 4 (~40 km) et 5 (~5 km). Les annonces publiées
    avec une précision plus fine ajoutent aussi les `g` plus grossiers.
    """
    r = float(radius_km or 10)
    filters = []
    if r <= 20:
        cells4 = gh_mod.cells_for_radius(lat, lon, r, precisions=(4,), max_cells=120)
        cells5 = gh_mod.cells_for_radius(lat, lon, r, precisions=(5,), max_cells=200)
        cells6 = gh_mod.cells_for_radius(lat, lon, r, precisions=(6,), max_cells=200) if r <= 3 else []
        if cells4:
            filters.append({"kinds": [KIND_LISTING], "#g": cells4, "limit": int(limit or 200)})
        if cells5:
            filters.append({"kinds": [KIND_LISTING], "#g": cells5, "limit": int(limit or 200)})
        if cells6:
            filters.append({"kinds": [KIND_LISTING], "#g": cells6, "limit": int(limit or 200)})
        n_cells = len(cells4) + len(cells5) + len(cells6)
    elif r <= 100:
        cells3 = gh_mod.cells_for_radius(lat, lon, r, precisions=(3,), max_cells=80)
        cells4 = gh_mod.cells_for_radius(lat, lon, r, precisions=(4,), max_cells=200)
        if cells4:
            filters.append({"kinds": [KIND_LISTING], "#g": cells4, "limit": int(limit or 200)})
        if cells3:
            filters.append({"kinds": [KIND_LISTING], "#g": cells3, "limit": int(limit or 200)})
        n_cells = len(cells3) + len(cells4)
    else:
        cells2 = gh_mod.cells_for_radius(lat, lon, r, precisions=(2,), max_cells=60)
        cells3 = gh_mod.cells_for_radius(lat, lon, r, precisions=(3,), max_cells=200)
        if cells3:
            filters.append({"kinds": [KIND_LISTING], "#g": cells3, "limit": int(limit or 200)})
        if cells2:
            filters.append({"kinds": [KIND_LISTING], "#g": cells2, "limit": int(limit or 200)})
        n_cells = len(cells2) + len(cells3)
    # Les autres clients publient souvent un geohash très précis (7+ caractères) :
    # les filtres `#g` exacts ne peuvent pas les cibler. On complète donc avec un
    # flux récent global, filtré par distance en local.
    filters.append({"kinds": [KIND_LISTING], "limit": max(300, int(limit or 200))})
    if not filters:
        return {"count": 0, "stored": 0, "profiles": 0, "cells": 0}
    res = _sync_with_filters(base_dir, filters, timeout=timeout)
    res["cells"] = n_cells
    return res


def _sync_with_filters(base_dir: Path, filters: List[Dict[str, Any]], timeout: float = 10.0) -> Dict[str, Any]:
    events = nc.query_events(base_dir, filters, timeout=timeout)
    stored = 0
    pubkeys: List[str] = []
    for ev in events:
        if _int_or(ev.get("kind")) != KIND_LISTING:
            continue
        if cache_listing(base_dir, ev):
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


def build_listing_event(
    privhex: str,
    pubhex: str,
    fields: Dict[str, Any],
    d: str = "",
    created_at: Optional[int] = None,
) -> Dict[str, Any]:
    now = int(time.time())
    d = str(d or "").strip() or ("%d-%s" % (now, secrets.token_hex(4)))
    title = str(fields.get("title") or "").strip()
    summary = str(fields.get("summary") or "").strip()
    content = str(fields.get("content") or "").strip()
    location = str(fields.get("location") or "").strip()
    price = normalize_numeric(fields.get("price"))
    currency = normalize_currency(fields.get("currency"))
    frequency = str(fields.get("frequency") or "").strip().lower()
    if frequency not in ("hour", "day", "week", "month", "year"):
        frequency = ""
    status = str(fields.get("status") or "active").strip().lower()
    if status not in ("active", "sold"):
        status = "active"
    published_at = _int_or(fields.get("published_at"), now) or now

    tags: List[List[str]] = [["d", d]]
    if title:
        tags.append(["title", title])
    if summary:
        tags.append(["summary", summary])
    tags.append(["published_at", str(published_at)])
    if location:
        tags.append(["location", location])
    geo = str(fields.get("geohash") or "").strip().lower()
    if not gh_mod.is_geohash(geo):
        flat = flon = None
        try:
            flat = float(fields.get("lat"))
            flon = float(fields.get("lon"))
        except (TypeError, ValueError):
            flat = flon = None
        if flat is not None and flon is not None and -90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0:
            prec = max(2, min(7, _int_or(fields.get("geo_precision"), 5)))
            geo = gh_mod.encode(flat, flon, prec)
        else:
            geo = ""
    if geo:
        # Précision choisie + préfixes plus grossiers : les recherches `#g`
        # (correspondance exacte) trouvent l'annonce à plusieurs rayons.
        top = max(2, min(7, len(geo)))
        for p in range(min(4, top), top + 1):
            tags.append(["g", geo[:p]])
    if price:
        pt = ["price", price]
        if currency:
            pt.append(currency)
            if frequency:
                pt.append(frequency)
        tags.append(pt)
    tags.append(["status", status])
    for cat in _clean_categories(fields.get("categories")):
        tags.append(["t", cat])
    for img in _clean_images(fields.get("images")):
        tags.append(img)

    ev = {
        "pubkey": pubhex,
        "created_at": int(created_at or now),
        "kind": KIND_LISTING,
        "tags": tags,
        "content": content,
    }
    return sign_event(ev, privhex, pubhex)


def _clean_categories(value: Any) -> List[str]:
    if isinstance(value, str):
        parts = value.replace("#", " ").replace(",", " ").split()
    else:
        parts = [str(v) for v in (value or [])]
    out: List[str] = []
    for p in parts:
        c = str(p).strip().lower()
        if not c:
            continue
        if not c.replace("-", "").replace("_", "").isalnum():
            continue
        if c not in out:
            out.append(c[:40])
    return out[:10]


def _clean_images(value: Any) -> List[List[str]]:
    out: List[List[str]] = []
    if isinstance(value, str):
        value = [value]
    for raw in (value or [])[:6]:
        url = str(raw or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        out.append(["image", url])
    return out


def publish_listing(
    base_dir: Path,
    privhex: str,
    pubhex: str,
    fields: Dict[str, Any],
    d: str = "",
) -> Dict[str, Any]:
    ev = build_listing_event(privhex, pubhex, fields, d=d)
    results = nc.publish_event(base_dir, ev)
    cache_listing(base_dir, ev)
    return {"event": ev, "results": results}


def set_listing_status(
    base_dir: Path,
    privhex: str,
    pubhex: str,
    listing: Dict[str, Any],
    status: str,
) -> Dict[str, Any]:
    fields = {
        "title": listing.get("title"),
        "summary": listing.get("summary"),
        "content": listing.get("content"),
        "location": listing.get("location"),
        "price": listing.get("price"),
        "currency": listing.get("currency"),
        "frequency": listing.get("frequency"),
        "categories": listing.get("categories"),
        "images": [img.get("url") for img in (listing.get("images") or []) if isinstance(img, dict)],
        "published_at": listing.get("published_at"),
        "status": status,
    }
    return publish_listing(base_dir, privhex, pubhex, fields, d=str(listing.get("d") or ""))


def delete_listing(
    base_dir: Path,
    privhex: str,
    pubhex: str,
    listing: Dict[str, Any],
) -> Dict[str, Any]:
    eid = str(listing.get("id") or "")
    addr = address_for(listing)
    tags: List[List[str]] = []
    if eid:
        tags.append(["e", eid])
    tags.append(["a", addr])
    tags.append(["k", str(KIND_LISTING)])
    ev = sign_event({
        "pubkey": pubhex,
        "created_at": int(time.time()),
        "kind": KIND_DELETE,
        "tags": tags,
        "content": "",
    }, privhex, pubhex)
    results = nc.publish_event(base_dir, ev)
    mark_deleted(base_dir, event_id=eid, address=addr)
    return {"event": ev, "results": results}


# --- Affichage ---------------------------------------------------------------

_CURRENCY_SYMBOL = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF", "CAD": "$ CA", "BTC": "₿", "SAT": "sats"}

_FREQ_LABEL = {
    "fr": {"hour": "heure", "day": "jour", "week": "semaine", "month": "mois", "year": "an"},
    "en": {"hour": "hour", "day": "day", "week": "week", "month": "month", "year": "year"},
}


def format_distance(km: Optional[float], lang: str = "fr") -> str:
    if km is None:
        return ""
    try:
        d = float(km)
    except (TypeError, ValueError):
        return ""
    if d < 1.0:
        return "%d m" % int(round(d * 1000))
    if d < 10.0:
        txt = "%.1f km" % d
        return txt.replace(".", ",") if lang != "en" else txt
    return "%d km" % int(round(d))


def format_price(listing: Dict[str, Any], lang: str = "fr") -> str:
    """'50 €', '15 € / mois', 'Gratuit'. Chaîne vide si aucun prix."""
    amount = normalize_numeric(listing.get("price"))
    if not amount:
        return ""
    try:
        num = float(amount)
    except ValueError:
        return ""
    if num == 0:
        return "Gratuit" if lang != "en" else "Free"
    currency = normalize_currency(listing.get("currency"))
    if currency in ("BTC", "SAT"):
        shown = ("%g" % num)
    else:
        shown = ("%.2f" % num).rstrip("0").rstrip(".")
    symbol = _CURRENCY_SYMBOL.get(currency, currency)
    if currency == 'SAT':
        txt = shown + ' sats'
    elif currency == 'BTC':
        txt = '₿ ' + shown
    elif currency in ('USD', 'GBP'):
        txt = symbol + shown
    elif currency:
        txt = shown + ' ' + symbol
    else:
        txt = shown
    freq = str(listing.get("frequency") or "").lower()
    if freq in _FREQ_LABEL.get(lang, {}):
        txt += " / " + _FREQ_LABEL[lang][freq]
    return txt
