"""Geohash minimal (encodage/décodage) pour les annonces NIP-99.

Le tag Nostr `g` (NIP-99) contient un geohash : une position arrondie, publiable
sans exposer des coordonnées exactes. Ce module ne fait aucun appel réseau.
"""

from __future__ import annotations

import math
from typing import Iterable, List, Tuple

_BASE32 = "0123456789bcdefghjkmnpqrstuvwxyz"
_DECODE_MAP = {c: i for i, c in enumerate(_BASE32)}

# Tailles approximatives de cellule par précision (documentation / UI).
PRECISION_HINTS = {
    2: "~1 000 km (pays)",
    3: "~150 km (région)",
    4: "~40 km",
    5: "~5 km",
    6: "~1,2 km",
    7: "~150 m",
}


def is_geohash(value: str) -> bool:
    v = str(value or "").strip().lower()
    return bool(v) and 1 <= len(v) <= 12 and all(c in _DECODE_MAP for c in v)


def encode(lat: float, lon: float, precision: int = 5) -> str:
    lat = max(-90.0, min(90.0, float(lat)))
    lon = max(-180.0, min(180.0, float(lon)))
    precision = max(1, min(12, int(precision or 5)))
    lat_lo, lat_hi = -90.0, 90.0
    lon_lo, lon_hi = -180.0, 180.0
    bits = (16, 8, 4, 2, 1)
    even = True
    bit = 0
    ch = 0
    out: List[str] = []
    while len(out) < precision:
        if even:
            mid = (lon_lo + lon_hi) / 2
            if lon >= mid:
                ch |= bits[bit]
                lon_lo = mid
            else:
                lon_hi = mid
        else:
            mid = (lat_lo + lat_hi) / 2
            if lat >= mid:
                ch |= bits[bit]
                lat_lo = mid
            else:
                lat_hi = mid
        even = not even
        if bit < 4:
            bit += 1
        else:
            out.append(_BASE32[ch])
            bit = 0
            ch = 0
    return "".join(out)


def decode(gh: str) -> Tuple[float, float, float, float]:
    """Renvoie (lat, lon, lat_err, lon_err) du centre de la cellule."""
    v = str(gh or "").strip().lower()
    if not is_geohash(v):
        raise ValueError("geohash invalide")
    lat_lo, lat_hi = -90.0, 90.0
    lon_lo, lon_hi = -180.0, 180.0
    even = True
    for c in v:
        cd = _DECODE_MAP[c]
        for mask in (16, 8, 4, 2, 1):
            if even:
                mid = (lon_lo + lon_hi) / 2
                if cd & mask:
                    lon_lo = mid
                else:
                    lon_hi = mid
            else:
                mid = (lat_lo + lat_hi) / 2
                if cd & mask:
                    lat_lo = mid
                else:
                    lat_hi = mid
            even = not even
    lat = (lat_lo + lat_hi) / 2
    lon = (lon_lo + lon_hi) / 2
    return lat, lon, (lat_hi - lat_lo) / 2, (lon_hi - lon_lo) / 2


def cell_size_km(gh: str) -> Tuple[float, float]:
    lat, lon, lat_err, lon_err = decode(gh)
    height = 2 * lat_err * 111.32
    width = 2 * lon_err * 111.32 * max(0.01, math.cos(math.radians(lat)))
    return width, height


def cell_bounds(gh: str) -> Tuple[float, float, float, float]:
    """(lat_min, lat_max, lon_min, lon_max) de la cellule geohash."""
    lat, lon, lat_err, lon_err = decode(gh)
    return lat - lat_err, lat + lat_err, lon - lon_err, lon + lon_err


def nearest_point_in_cell(gh: str, lat: float, lon: float) -> Tuple[float, float]:
    """Point de la cellule le plus proche de (lat, lon) ; le point lui-même s'il est dedans."""
    la1, la2, lo1, lo2 = cell_bounds(gh)
    return min(max(float(lat), la1), la2), min(max(float(lon), lo1), lo2)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1 = math.radians(float(lat1))
    p2 = math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lon2) - float(lon1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def cells_for_radius(
    lat: float,
    lon: float,
    radius_km: float,
    precisions: Iterable[int] = (4, 5),
    max_cells: int = 300,
) -> List[str]:
    """Geohashes exacts (précisions demandées) couvrant le disque demandé.

    Utile pour interroger des relais Nostr : les filtres `#g` sont des
    correspondances exactes, donc on énumère les cellules de la zone.
    """
    lat = float(lat)
    lon = float(lon)
    radius_km = max(0.5, min(200.0, float(radius_km or 10)))
    cells: List[str] = []
    seen = set()
    for prec in sorted({int(p) for p in precisions if 1 <= int(p) <= 8}):
        # taille de cellule (degrés) pour cette précision
        sample = encode(lat, lon, prec)
        _, _, lat_err, lon_err = decode(sample)
        step_lat = 2 * lat_err
        step_lon = 2 * lon_err
        if step_lat <= 0 or step_lon <= 0:
            continue
        dlat = radius_km / 111.32
        dlon = radius_km / (111.32 * max(0.02, math.cos(math.radians(lat))))
        n_lat = int(math.ceil(dlat / step_lat))
        n_lon = int(math.ceil(dlon / step_lon))
        if (2 * n_lat + 1) * (2 * n_lon + 1) > max_cells:
            # trop de cellules à cette précision : on se rabat sur la suivante
            continue
        for i in range(-n_lat, n_lat + 1):
            for j in range(-n_lon, n_lon + 1):
                clat = lat + i * step_lat
                clon = lon + j * step_lon
                if not (-90.0 <= clat <= 90.0):
                    continue
                if clon > 180.0:
                    clon -= 360.0
                elif clon < -180.0:
                    clon += 360.0
                gh = encode(clat, clon, prec)
                if gh not in seen:
                    seen.add(gh)
                    cells.append(gh)
                if len(cells) >= max_cells:
                    return cells
    return cells
