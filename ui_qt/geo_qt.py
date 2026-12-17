"""Position via le service de localisation du système (Windows, macOS) avec Qt Positioning.

Remplace core.geolocation.locate (GeoClue, Linux) dans la version Qt. Même contrat :
renvoie {"lat", "lon", "accuracy", "at", "source"} ou lève RuntimeError avec un message lisible.
"""
from __future__ import annotations

import time


def locate(timeout_sec: float = 15.0, desktop_id: str = 'private-browser'):
    try:
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtPositioning import QGeoPositionInfoSource
    except ImportError as exc:
        raise RuntimeError('Géolocalisation indisponible (Qt Positioning manquant).') from exc
    src = QGeoPositionInfoSource.createDefaultSource(None)
    if src is None:
        raise RuntimeError('Aucun service de localisation sur cet ordinateur. Vous pouvez choisir '
                           'la position par adresse IP ou saisir une ville.')
    result: dict = {}
    loop = QEventLoop()

    def ok(info):
        c = info.coordinate()
        acc = info.attribute(info.Attribute.HorizontalAccuracy)
        result.update(lat=c.latitude(), lon=c.longitude(), accuracy=None if acc != acc else acc,
                      at=time.time(), source='system')
        loop.quit()

    def err(e):
        result['error'] = str(e)
        loop.quit()
    src.positionUpdated.connect(ok)
    src.errorOccurred.connect(err)
    QTimer.singleShot(int(timeout_sec * 1000) + 500, loop.quit)
    src.requestUpdate(int(timeout_sec * 1000))
    loop.exec()
    src.deleteLater()
    if 'lat' not in result:
        if 'AccessError' in result.get('error', ''):
            raise RuntimeError('Accès à la position refusé : autorisez Private Browser dans '
                               'Paramètres Windows → Confidentialité → Localisation.')
        raise RuntimeError('Position non obtenue (' + (result.get('error') or 'délai dépassé') + ').')
    return result


def install() -> None:
    import core.geolocation as g
    g.locate = locate
    g._GI_OK = True
