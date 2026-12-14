"""Résolution de la position « ma position » pour les annonces.

Trois sources, dans l'ordre de préférence de l'utilisateur :
- `weather` : la ville choisie pour la météo (pb://weather), déjà géocodée ;
- `ip` : pays/région approximatif via l'adresse IP (service tiers, consenti) ;
- `geoclue` : position système (GeoClue2).

Aucune de ces fonctions n'est appelée automatiquement : elles répondent à un
clic explicite. Le résultat est stocké uniquement dans ads.json, en local.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict

from core import geolocation, ipgeo, weather

MODES = ("weather", "ip", "geoclue")


def resolve(base_dir: Path, mode: str = "geoclue", timeout: float = 15.0) -> Dict[str, Any]:
    m = str(mode or "geoclue").strip().lower()
    if m not in MODES:
        m = "geoclue"
    if m == "weather":
        prefs = weather.load_prefs(base_dir)
        lat = prefs.get("latitude")
        lon = prefs.get("longitude")
        if lat is None or lon is None:
            raise RuntimeError(
                "Aucune ville météo enregistrée. Choisissez une ville sur pb://weather, "
                "ou utilisez « Pays via IP » / la saisie manuelle."
            )
        label = str(prefs.get("label") or prefs.get("query") or "").strip()
        return {
            "lat": float(lat),
            "lon": float(lon),
            "accuracy": 5000,
            "at": int(time.time()),
            "mode": "weather",
            "place": label,
            "city": "",
            "country": "",
        }
    if m == "ip":
        pos = ipgeo.locate_by_ip(timeout=min(8.0, max(2.0, timeout)))
        pos["mode"] = "ip"
        pos["place"] = ", ".join([x for x in (pos.get("city"), pos.get("country")) if x])
        return pos
    pos = geolocation.locate(timeout_sec=timeout)
    pos["mode"] = "geoclue"
    pos["place"] = ""
    return pos


def apply(base_dir: Path, pos: Dict[str, Any], mode: str = "") -> Dict[str, Any]:
    """Met à jour les préférences annonces (ads.json) et renvoie le dict complet."""
    from core import nostr_listings as nl

    m = str(mode or pos.get("mode") or "geoclue").strip().lower()
    prefs = nl.load_ads_prefs(base_dir)
    prefs.update({
        "my_lat": pos.get("lat"),
        "my_lon": pos.get("lon"),
        "my_accuracy": pos.get("accuracy") or 0,
        "my_at": int(pos.get("at") or time.time()),
        "my_mode": m,
        "my_place": str(pos.get("place") or ""),
        "my_country": str(pos.get("country") or ""),
        "my_country_code": str(pos.get("country_code") or ""),
        "my_region": str(pos.get("region") or ""),
        "my_city": str(pos.get("city") or ""),
    })
    if m == "ip":
        # Une position IP est approximative : ne pas publier plus précis qu'une
        # région par défaut, et élargir la recherche.
        try:
            cur = int(prefs.get("geo_precision") or 3)
        except (TypeError, ValueError):
            cur = 3
        prefs["geo_precision"] = min(cur, 3)
        prefs["radius_km"] = max(float(prefs.get("radius_km") or 0), 100.0)
    elif m == "weather":
        # Ville météo : centre-ville connu, on reste en précision « zone ».
        try:
            cur = int(prefs.get("geo_precision") or 4)
        except (TypeError, ValueError):
            cur = 4
        prefs["geo_precision"] = min(cur, 4)
        prefs["radius_km"] = max(float(prefs.get("radius_km") or 0), 25.0)
    return prefs
