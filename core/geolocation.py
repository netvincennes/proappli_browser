"""Géolocalisation locale via GeoClue2 (D-Bus système).

Aucun service distant propre à Private Browser : on interroge le service
GeoClue2 du système (celui que GNOME/Phosh utilisent déjà), puis on arrondit
la position en geohash avant publication.

À appeler depuis un thread de travail (appels D-Bus synchrones).
"""

from __future__ import annotations

import time
from typing import Any, Dict

try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    _GI_OK = True
except Exception:  # pragma: no cover - GI absent
    _GI_OK = False

DEST = "org.freedesktop.GeoClue2"
MANAGER_PATH = "/org/freedesktop/GeoClue2/Manager"
MANAGER_IFACE = "org.freedesktop.GeoClue2.Manager"
CLIENT_IFACE = "org.freedesktop.GeoClue2.Client"
LOCATION_IFACE = "org.freedesktop.GeoClue2.Location"

# Niveaux GeoClue2 : 1 pays, 2 ville, 3 quartier, 4 rue, 5 exact.
ACCURACY_LEVEL = 4


def _bus():
    return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)


def _props(bus, path: str, iface: str) -> Dict[str, Any]:
    res = bus.call_sync(
        DEST, path, "org.freedesktop.DBus.Properties", "GetAll",
        GLib.Variant("(s)", (iface,)),
        GLib.VariantType.new("(a{sv})"),
        Gio.DBusCallFlags.NONE, 8000, None,
    )
    return dict(res.unpack()[0])


def _set_prop(bus, path: str, iface: str, name: str, value) -> None:
    bus.call_sync(
        DEST, path, "org.freedesktop.DBus.Properties", "Set",
        GLib.Variant("(ssv)", (iface, name, value)),
        None, Gio.DBusCallFlags.NONE, 8000, None,
    )


def locate(timeout_sec: float = 15.0, desktop_id: str = "private-browser") -> Dict[str, Any]:
    """Demande une position au service GeoClue2 du système.

    Renvoie {"lat", "lon", "accuracy", "at", "source"}.
    Lève RuntimeError avec un message lisible si indisponible.
    """
    if not _GI_OK:
        raise RuntimeError("Géolocalisation indisponible (PyGObject manquant).")
    bus = _bus()
    client = None
    try:
        res = bus.call_sync(
            DEST, MANAGER_PATH, MANAGER_IFACE, "CreateClient",
            None, GLib.VariantType.new("(o)"),
            Gio.DBusCallFlags.NONE, 15000, None,
        )
        client = res.unpack()[0]
    except Exception as e:
        raise RuntimeError(f"Service de géolocalisation absent ({e}).") from e

    try:
        try:
            _set_prop(bus, client, CLIENT_IFACE, "DesktopId", GLib.Variant("s", desktop_id))
        except Exception:
            pass
        try:
            _set_prop(bus, client, CLIENT_IFACE, "RequestedAccuracyLevel", GLib.Variant("u", ACCURACY_LEVEL))
        except Exception:
            pass
        try:
            bus.call_sync(DEST, client, CLIENT_IFACE, "Start", None, None,
                          Gio.DBusCallFlags.NONE, 20000, None)
        except Exception as e:
            raise RuntimeError(
                "Géolocalisation refusée par le système. "
                "Autorisez la localisation pour Private Browser, ou saisissez les coordonnées."
            ) from e

        deadline = time.time() + max(1.0, float(timeout_sec))
        loc_path = ""
        while time.time() < deadline:
            try:
                props = _props(bus, client, CLIENT_IFACE)
            except Exception:
                props = {}
            loc_path = str(props.get("Location") or "/")
            if loc_path and loc_path != "/":
                break
            time.sleep(0.4)
        else:
            loc_path = ""

        if not loc_path or loc_path == "/":
            raise RuntimeError(
                "Position introuvable (Geolocation : aucun fournisseur actif). "
                "Saisissez les coordonnées manuellement."
            )

        lp = _props(bus, loc_path, LOCATION_IFACE)
        try:
            lat = float(lp.get("Latitude"))
            lon = float(lp.get("Longitude"))
        except (TypeError, ValueError) as e:
            raise RuntimeError("Position invalide renvoyée par le système.") from e
        try:
            accuracy = float(lp.get("Accuracy") or 0)
        except (TypeError, ValueError):
            accuracy = 0.0
        return {
            "lat": lat,
            "lon": lon,
            "accuracy": accuracy,
            "at": int(time.time()),
            "source": "geoclue",
        }
    finally:
        try:
            if client:
                bus.call_sync(DEST, client, CLIENT_IFACE, "Stop", None, None,
                              Gio.DBusCallFlags.NONE, 5000, None)
        except Exception:
            pass
