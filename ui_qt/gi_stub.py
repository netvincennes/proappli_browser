"""Remplace « gi » (GTK) par des objets vides pour réutiliser ui_linux.app sans GTK.

La version Qt n'utilise de ui_linux.app que les parties sans interface : rendu HTML des pages
pb://, réglages, listes de blocage, identités. Les appels GTK restants deviennent des objets
neutres qui ne font rien (aucune fenêtre GTK n'est jamais créée).
"""
from __future__ import annotations

import sys
import types


class _Meta(type):
    def __getattr__(cls, name):
        if name.startswith('__') and name.endswith('__'):
            raise AttributeError(name)
        return _Stub

    def __or__(cls, other):
        return cls

    __ror__ = __or__


class _Stub(metaclass=_Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        # Une classe réelle qui hérite d'un objet GTK factice (ex. la fenêtre principale) doit
        # garder le comportement normal : attribut absent = AttributeError (getattr(x, a, défaut)).
        if (name.startswith('__') and name.endswith('__')) or type(self) is not _Stub:
            raise AttributeError(name)
        return _Stub()

    def __call__(self, *a, **k):
        return _Stub()

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __or__(self, other):
        return self

    __ror__ = __or__


class _Module(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__') and name.endswith('__'):
            raise AttributeError(name)
        return _Stub


def install() -> None:
    """À appeler avant d'importer ui_linux.app. Ne fait rien si gi est déjà remplacé."""
    if getattr(sys.modules.get('gi'), '_pb_stub', False):
        return
    gi = _Module('gi')
    gi._pb_stub = True
    gi.require_version = lambda *a, **k: None
    repo = _Module('gi.repository')
    gi.repository = repo
    sys.modules['gi'] = gi
    sys.modules['gi.repository'] = repo
    from ui_qt import glib_qt
    for name in ('Gtk', 'Gdk', 'GdkPixbuf', 'Gio', 'GLib', 'WebKit2', 'Rsvg', 'Gst', 'GObject', 'Pango'):
        # GLib : vraie planification (idle_add, minuteurs) sur la boucle Qt.
        m = glib_qt.make_module(_Module) if name == 'GLib' else _Module('gi.repository.' + name)
        if name == 'GdkPixbuf':
            from ui_qt import gtk_qt
            gtk_qt.make_gdkpixbuf(m)
        if name == 'Gtk':
            # Dialogues GTK recréés avec Qt (ui_qt/gtk_qt.py) ; Gtk.Window reste factice.
            from ui_qt import gtk_qt
            gtk_qt.install_into(m)
        setattr(repo, name, m)
        sys.modules['gi.repository.' + name] = m
    sys.modules.setdefault('cairo', _Module('cairo'))
