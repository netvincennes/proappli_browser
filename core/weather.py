"""Météo locale via Open-Meteo (sans clé, sans compte).

Trois appels publics, tous gratuits et sans inscription :
- geocoding-api.open-meteo.com : nom de ville -> latitude/longitude
- api.open-meteo.com           : prévisions (actuel + horaire + 3 jours)
- air-quality-api.open-meteo.com : qualité de l'air (facultatif)

La préférence (ville + coordonnées résolues) est stockée en local dans
profiles/default/weather.json. Aucune donnée n'est envoyée ailleurs que vers
Open-Meteo, qui voit l'IP de l'utilisateur (pas de clé, donc pas de profil).
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
USER_AGENT = "PrivateBrowser/0.1 (local; contact: none)"

CACHE_TTL = 15 * 60  # secondes
DEFAULT_PREFS: Dict[str, object] = {
    "query": "",
    "label": "",
    "latitude": None,
    "longitude": None,
    "resolved_query": "",
    "saved": [],   # villes enregistrées : [{"name", "latitude", "longitude"}]
}
MAX_SAVED = 30

# Quelques villes prêtes à cliquer (aucune géolocalisation IP, aucun GPS).
PRESET_CITIES: List[Dict[str, object]] = [
    {"name": "Paris", "latitude": 48.8534, "longitude": 2.3488},
    {"name": "Lyon", "latitude": 45.7640, "longitude": 4.8357},
    {"name": "Marseille", "latitude": 43.2965, "longitude": 5.3698},
    {"name": "Bordeaux", "latitude": 44.8378, "longitude": -0.5792},
    {"name": "Lille", "latitude": 50.6292, "longitude": 3.0573},
    {"name": "Bruxelles", "latitude": 50.8503, "longitude": 4.3517},
    {"name": "Genève", "latitude": 46.2044, "longitude": 6.1432},
    {"name": "Montréal", "latitude": 45.5019, "longitude": -73.5674},
    {"name": "Casablanca", "latitude": 33.5731, "longitude": -7.5898},
    {"name": "Tunis", "latitude": 36.8065, "longitude": 10.1815},
]

# Codes WMO (weather_code) -> (libellé FR, pictogramme)
WMO_CODES: Dict[int, Tuple[str, str]] = {
    0: ("Dégagé", "☀️"),
    1: ("Principalement dégagé", "🌤️"),
    2: ("Partiellement nuageux", "⛅"),
    3: ("Couvert", "☁️"),
    45: ("Brouillard", "🌫️"),
    48: ("Brouillard givrant", "🌫️"),
    51: ("Bruine légère", "🌦️"),
    53: ("Bruine", "🌦️"),
    55: ("Bruine forte", "🌦️"),
    56: ("Bruine verglaçante", "🌧️"),
    57: ("Bruine verglaçante forte", "🌧️"),
    61: ("Pluie légère", "🌧️"),
    63: ("Pluie", "🌧️"),
    65: ("Pluie forte", "🌧️"),
    66: ("Pluie verglaçante", "🌧️"),
    67: ("Pluie verglaçante forte", "🌧️"),
    71: ("Neige légère", "🌨️"),
    73: ("Neige", "🌨️"),
    75: ("Neige forte", "🌨️"),
    77: ("Grains de neige", "🌨️"),
    80: ("Averses légères", "🌦️"),
    81: ("Averses", "🌦️"),
    82: ("Averses fortes", "⛈️"),
    85: ("Averses de neige", "🌨️"),
    86: ("Averses de neige fortes", "🌨️"),
    95: ("Orage", "⛈️"),
    96: ("Orage avec grêle", "⛈️"),
    99: ("Orage avec grêle forte", "⛈️"),
}


def prefs_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "weather.json"


def load_prefs(base_dir: Path) -> Dict[str, object]:
    path = prefs_path(base_dir)
    data: Dict[str, object] = dict(DEFAULT_PREFS)
    if not path.exists():
        return data
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return data
    if isinstance(raw, dict):
        for key in DEFAULT_PREFS:
            if key in raw:
                data[key] = raw[key]
    for key in ("latitude", "longitude"):
        try:
            if data.get(key) is not None:
                data[key] = float(data[key])  # type: ignore[arg-type]
        except (TypeError, ValueError):
            data[key] = None
    data["query"] = str(data.get("query") or "").strip()
    data["label"] = str(data.get("label") or "").strip()
    data["resolved_query"] = str(data.get("resolved_query") or "").strip()
    data["saved"] = clean_saved(data.get("saved"))
    return data


def clean_saved(raw: object) -> List[Dict[str, object]]:
    """Liste de villes enregistrées, nettoyée (types, doublons, taille)."""
    out: List[Dict[str, object]] = []
    if not isinstance(raw, list):
        return out
    for it in raw:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        try:
            lat, lon = float(it.get("latitude")), float(it.get("longitude"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if not name or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        if any(same_place(o, lat, lon) for o in out):
            continue
        out.append({"name": name[:120], "latitude": lat, "longitude": lon})
        if len(out) >= MAX_SAVED:
            break
    return out


def same_place(item: Dict[str, object], lat: object, lon: object) -> bool:
    try:
        return (abs(float(item["latitude"]) - float(lat)) < 0.01  # type: ignore[arg-type]
                and abs(float(item["longitude"]) - float(lon)) < 0.01)  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        return False


def save_current_place(prefs: Dict[str, object]) -> bool:
    """Ajoute la ville affichée à la liste. False si inconnue (pas encore résolue) ou déjà présente."""
    lat, lon = prefs.get("latitude"), prefs.get("longitude")
    name = str(prefs.get("label") or prefs.get("query") or "").strip()
    saved = clean_saved(prefs.get("saved"))
    if lat is None or lon is None or not name or any(same_place(o, lat, lon) for o in saved) or len(saved) >= MAX_SAVED:
        return False
    saved.append({"name": name, "latitude": float(lat), "longitude": float(lon)})  # type: ignore[arg-type]
    prefs["saved"] = saved
    return True


def remove_saved_place(prefs: Dict[str, object], index: int) -> bool:
    saved = clean_saved(prefs.get("saved"))
    if not 0 <= index < len(saved):
        return False
    del saved[index]
    prefs["saved"] = saved
    return True


def save_prefs(base_dir: Path, prefs: Dict[str, object]) -> None:
    path = prefs_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = dict(DEFAULT_PREFS)
    clean.update({k: prefs.get(k, v) for k, v in DEFAULT_PREFS.items()})
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _get_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(1024 * 512)
    data = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise ValueError("Réponse inattendue (JSON non-objet)")
    if data.get("error"):
        raise ValueError(str(data.get("reason") or data.get("error")))
    return data


def geocode(query: str, count: int = 5) -> Optional[Dict[str, object]]:
    """Résout un nom de ville. Retourne le meilleur résultat ou None."""
    q = (query or "").strip()
    if not q:
        return None
    url = GEOCODE_URL + "?" + urllib.parse.urlencode({
        "name": q,
        "count": max(1, min(int(count), 10)),
        "language": "fr",
        "format": "json",
    })
    data = _get_json(url, timeout=8.0)
    results = data.get("results") or []
    if not isinstance(results, list) or not results:
        return None
    best = results[0]
    if not isinstance(best, dict) or best.get("latitude") is None or best.get("longitude") is None:
        return None
    return best


def pretty_place(result: Dict[str, object]) -> str:
    name = str(result.get("name") or "").strip()
    admin = str(result.get("admin1") or "").strip()
    country = str(result.get("country") or "").strip()
    parts = [name]
    if admin and admin != name:
        parts.append(admin)
    if country:
        parts.append(country)
    return ", ".join(p for p in parts if p)


def fetch_forecast(lat: float, lon: float, days: int = 3) -> dict:
    url = FORECAST_URL + "?" + urllib.parse.urlencode({
        "latitude": f"{float(lat):.4f}",
        "longitude": f"{float(lon):.4f}",
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,precipitation_probability",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": max(1, min(int(days), 16)),
    })
    return _get_json(url, timeout=8.0)


def fetch_air(lat: float, lon: float) -> dict:
    url = AIR_URL + "?" + urllib.parse.urlencode({
        "latitude": f"{float(lat):.4f}",
        "longitude": f"{float(lon):.4f}",
        "current": "pm2_5,european_aqi",
        "timezone": "auto",
    })
    return _get_json(url, timeout=8.0)


def build_snapshot(lat: float, lon: float, label: str = "") -> Dict[str, object]:
    """Récupère prévisions + air. L'air est facultatif (échec toléré)."""
    forecast = fetch_forecast(lat, lon)
    air: Dict[str, object] = {}
    try:
        air = fetch_air(lat, lon)
    except Exception:
        air = {}
    return {
        "latitude": float(lat),
        "longitude": float(lon),
        "label": label,
        "forecast": forecast,
        "air": air,
        "ts": time.time(),
    }


def weather_label(code) -> Tuple[str, str]:
    try:
        return WMO_CODES.get(int(code), ("Conditions inconnues", "🌡️"))
    except (TypeError, ValueError):
        return ("Conditions inconnues", "🌡️")


def aqi_label(aqi) -> Tuple[str, str]:
    """Échelle européenne (EAQI) -> (libellé, couleur CSS)."""
    try:
        v = float(aqi)
    except (TypeError, ValueError):
        return ("", "var(--muted)")
    if v <= 20:
        return ("Bon", "#2e9e5b")
    if v <= 40:
        return ("Correct", "#8bbf3f")
    if v <= 60:
        return ("Moyen", "#e0a800")
    if v <= 80:
        return ("Médiocre", "#e07b00")
    if v <= 100:
        return ("Mauvais", "#d9534f")
    return ("Très mauvais", "#8e2f8e")


def hourly_window(forecast: dict, hours: int = 12) -> List[Dict[str, object]]:
    """Renvoie les <hours> prochaines heures à partir de l'heure courante."""
    hourly = forecast.get("hourly") or {}
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or []
    precs = hourly.get("precipitation_probability") or []
    current = (forecast.get("current") or {}).get("time") or ""
    if not isinstance(times, list) or not times:
        return []
    start = 0
    if current:
        try:
            start = times.index(current[:13] + ":00")
        except ValueError:
            start = 0
    out: List[Dict[str, object]] = []
    for i in range(start, min(start + int(hours), len(times))):
        out.append({
            "time": times[i],
            "temp": temps[i] if i < len(temps) else None,
            "precip": precs[i] if i < len(precs) else None,
        })
    return out


def daily_rows(forecast: dict) -> List[Dict[str, object]]:
    daily = forecast.get("daily") or {}
    out: List[Dict[str, object]] = []
    times = daily.get("time") or []
    codes = daily.get("weather_code") or []
    tmax = daily.get("temperature_2m_max") or []
    tmin = daily.get("temperature_2m_min") or []
    prec = daily.get("precipitation_probability_max") or []
    for i, day in enumerate(times if isinstance(times, list) else []):
        out.append({
            "date": day,
            "code": codes[i] if i < len(codes) else None,
            "tmax": tmax[i] if i < len(tmax) else None,
            "tmin": tmin[i] if i < len(tmin) else None,
            "precip": prec[i] if i < len(prec) else None,
        })
    return out


def snapshot_is_fresh(snapshot: Optional[dict], ttl: int = CACHE_TTL) -> bool:
    if not isinstance(snapshot, dict):
        return False
    try:
        return (time.time() - float(snapshot.get("ts") or 0)) < ttl
    except (TypeError, ValueError):
        return False


def age_minutes(snapshot: Optional[dict]) -> int:
    if not isinstance(snapshot, dict):
        return 0
    try:
        return max(0, int((time.time() - float(snapshot.get("ts") or 0)) / 60))
    except (TypeError, ValueError):
        return 0
