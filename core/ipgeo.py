"""Localisation approximative par adresse IP (pays / région).

Repli quand GeoClue2 n'a aucun fournisseur de position. L'appel est **explicite**
(bouton « Pays via IP ») : l'adresse IP est envoyée au service tiers choisi
(ipwho.is, puis ipinfo.io). Aucune position précise n'est demandée ni stockée
en dehors du fichier local des préférences annonces.

Ce module ne fait aucun appel réseau tant que `locate_by_ip()` n'est pas appelé.
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any, Dict, List

USER_AGENT = "PrivateBrowser/0.1 (local; geolocation listings)"

# Précision typique d'une géolocalisation IP (en mètres). Volontairement large.
IP_ACCURACY_M = 50000


def _fetch_json(url: str, timeout: float) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(131072)
    data = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise RuntimeError("réponse inattendue")
    return data


def _from_ipwho(d: Dict[str, Any]) -> Dict[str, Any]:
    if d.get("success") is False:
        raise RuntimeError(str(d.get("message") or "service indisponible"))
    lat = float(d.get("latitude"))
    lon = float(d.get("longitude"))
    return {
        "lat": lat,
        "lon": lon,
        "country": str(d.get("country") or ""),
        "country_code": str(d.get("country_code") or "").upper(),
        "region": str(d.get("region") or ""),
        "city": str(d.get("city") or ""),
        "accuracy": IP_ACCURACY_M,
        "source": "ip:ipwho.is",
    }


def _from_ipinfo(d: Dict[str, Any]) -> Dict[str, Any]:
    loc = str(d.get("loc") or "")
    parts = loc.split(",")
    if len(parts) < 2:
        raise RuntimeError("coordonnées absentes")
    lat = float(parts[0])
    lon = float(parts[1])
    cc = str(d.get("country") or "").upper()
    return {
        "lat": lat,
        "lon": lon,
        "country": cc,
        "country_code": cc,
        "region": str(d.get("region") or ""),
        "city": str(d.get("city") or ""),
        "accuracy": IP_ACCURACY_M,
        "source": "ip:ipinfo.io",
    }


_PROVIDERS = [
    ("https://ipwho.is/", _from_ipwho),
    ("https://ipinfo.io/json", _from_ipinfo),
]


def locate_by_ip(timeout: float = 8.0) -> Dict[str, Any]:
    """Renvoie une position approximative (pays/région) d'après l'adresse IP."""
    errors: List[str] = []
    for url, parser in _PROVIDERS:
        try:
            data = _fetch_json(url, timeout)
            pos = parser(data)
            pos["at"] = int(time.time())
            pos["mode"] = "ip"
            return pos
        except Exception as e:
            host = url.split("/")[2]
            errors.append(f"{host}: {e}")
    raise RuntimeError(
        "Géolocalisation par IP indisponible. " + " ; ".join(errors[:2])
    )
