"""Déclenche chaque commande du menu dans la version Qt ; les fenêtres sont refermées sans rien valider.

PRIVATE_BROWSER_HOME=/dossier/jetable python packaging/macos/test_menus.py
"""
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
assert os.environ.get('PRIVATE_BROWSER_HOME'), 'dossier jetable obligatoire'
from core import i18n  # noqa: E402
i18n.detect_lang = lambda: 'fr'       # les commandes à sauter sont écrites en français
from ui_qt import app as qt, gtk_qt  # noqa: E402
from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtPrintSupport import QPrintDialog  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMenuBar, QMessageBox  # noqa: E402

shown, errors = [], []


def on_error(t, v, b):
    errors.append(''.join(traceback.format_exception(t, v, b)[-3:]))
    if t is AssertionError:
        print(errors[-1], flush=True)


sys.excepthook = on_error
for n in ('information', 'warning', 'critical'):
    setattr(QMessageBox, n, staticmethod(lambda parent, title, text, *a: shown.append(f'{title} : {text[:60]!r}')))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.No)
QMessageBox.exec = lambda self: 0
for n in ('getSaveFileName', 'getOpenFileName'):
    setattr(QFileDialog, n, staticmethod(lambda *a, **k: ('', '')))
QPrintDialog.exec = lambda self: 0
QDesktopServices.openUrl = staticmethod(lambda u: shown.append('ouvre ' + u.fileName()) or True)


def run(self):
    self.show_all()
    QApplication.processEvents()
    shown.append(type(self).__name__)
    return gtk_qt.ResponseType.CANCEL


for c in (gtk_qt.Dialog, gtk_qt.MessageDialog, gtk_qt.FileChooserDialog):
    c.run = run

qt.register_scheme()
app = QApplication(sys.argv)
win = qt.MainWindow()
win.host._quit = lambda *a: None
# Réseau, réglages du système, ou onglet nécessaire à la suite
SKIP = ('Quitter', "Fermer l'onglet", 'en ligne', 'phishing', 'DNS (site', 'par défaut (liens', 'Lire les PDF', 'Lire les livres EPUB')


def walk(menu, path=''):
    for it in menu.items:
        if getattr(it, 'submenu', None) is not None:
            yield from walk(it.submenu, path + it.text + ' > ')
        elif getattr(it, 'text', ''):
            yield path + it.text, it


def sizes(menu, path='menu'):
    # Pas de longue liste ni de doublon : au-delà de 12 commandes, regrouper dans un sous-menu.
    assert len(menu.items) <= 12, (path, len(menu.items))
    for it in menu.items:
        if getattr(it, 'submenu', None) is not None:
            sizes(it.submenu, path + ' > ' + it.text)


sizes(win.host._main_menu())
labels = [n.rsplit(' > ', 1)[-1] for n, _ in walk(win.host._main_menu())]
assert len(labels) == len(set(labels)), 'commande en double'
bar = QMenuBar()
for top in win.host._main_menu().items:
    sub = top.submenu._build(bar)
    win._mac_labels(sub)
    bar.addMenu(sub)
assert not any('Ctrl+' in a.text().replace('Ctrl+Cmd+F', '') for m in bar.findChildren(QMenu) for a in m.actions())
items = [x for x in walk(win.host._main_menu()) if not any(s in x[0] for s in SKIP)]
names = ' | '.join(n for n, _ in items)
assert len(items) > 70, len(items)
if sys.platform == 'darwin':
    assert not any(s in names for s in ('I2P (local', 'filtres WebKit', 'Piper', 'VigiRing')), names
bad = 0
for name, it in items:
    shown.clear()
    try:
        it._emit('activate')
        end = time.time() + 0.08
        while time.time() < end:
            app.processEvents()
            time.sleep(0.005)
    except Exception:
        errors.append(traceback.format_exc())
    if errors:
        bad += 1
        print('ECHEC', name, '\n', errors[0])
        errors.clear()
h = win.host
before = h.settings.adblock_enabled
h._toggle_adblock()
assert h.settings.adblock_enabled is not before and 'Blocage' in shown[-1] or 'blocking' in shown[-1], shown
h._toggle_adblock()
print('MENUS', 'OK' if not bad else 'ECHEC', f'({len(items)} commandes)', flush=True)
os._exit(1 if bad else 0)
