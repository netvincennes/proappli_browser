"""GLib.idle_add / timeout_add réalisés avec Qt, pour faire tourner le code partagé de ui_linux.

Le code de la version GTK lance des tâches réseau dans des fils (threads) puis revient sur le fil
principal avec GLib.idle_add(fonction, arguments). Ici, ces appels passent par un signal Qt
(sûr depuis n'importe quel fil) et s'exécutent dans la boucle Qt. Comme GLib, une fonction qui
renvoie True est rappelée (au prochain passage, ou à la période suivante pour un minuteur).
"""
from __future__ import annotations

import itertools
import os
import time
import types

from PySide6.QtCore import QObject, QTimer, Signal


class _Dispatcher(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run)
        self.timers: dict[int, QTimer] = {}
        self.ids = itertools.count(1)

    def _run(self, job):
        job()


_disp: _Dispatcher | None = None


def _d() -> _Dispatcher:
    global _disp
    if _disp is None:
        _disp = _Dispatcher()
    return _disp


def _schedule(interval_ms: int, fn, args) -> int:
    d = _d()
    sid = next(d.ids)

    def start():
        timer = QTimer()
        timer.setInterval(max(0, int(interval_ms)))

        def tick():
            try:
                again = fn(*args)
            except Exception as exc:  # comme GLib : l'erreur est signalée, la boucle continue
                import traceback
                traceback.print_exception(exc)
                again = False
            if not again:
                timer.stop()
                d.timers.pop(sid, None)
                timer.deleteLater()
        timer.timeout.connect(tick)
        d.timers[sid] = timer
        timer.start()
    d.call.emit(start)  # le minuteur est créé sur le fil principal
    return sid


def idle_add(fn, *args, **_kw):
    return _schedule(0, fn, args)


def timeout_add(ms, fn, *args, **_kw):
    return _schedule(ms, fn, args)


def timeout_add_seconds(s, fn, *args, **_kw):
    return _schedule(int(s) * 1000, fn, args)


def source_remove(sid) -> bool:
    d = _d()

    def stop():
        t = d.timers.pop(sid, None)
        if t is not None:
            t.stop()
            t.deleteLater()
    d.call.emit(stop)
    return True


def get_current_time() -> float:
    return time.time()


def get_user_config_dir() -> str:
    return os.environ.get('APPDATA') or os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')


def make_module(stub_module_cls) -> types.ModuleType:
    _d()  # créé ici, sur le fil principal : les appels venus d'autres fils y sont redirigés
    m = stub_module_cls('gi.repository.GLib')
    for name, fn in (('idle_add', idle_add), ('timeout_add', timeout_add),
                     ('timeout_add_seconds', timeout_add_seconds), ('source_remove', source_remove),
                     ('get_current_time', get_current_time), ('get_user_config_dir', get_user_config_dir)):
        setattr(m, name, fn)
    m.set_prgname = lambda *a: None
    m.set_application_name = lambda *a: None
    m.PRIORITY_DEFAULT = 0
    m.PRIORITY_LOW = 300
    return m
