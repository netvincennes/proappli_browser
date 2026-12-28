"""Diagnostic : la frappe n'arrive dans aucun champ sous macOS 12 (le collage, lui, marche).

    python packaging/macos/diagnostic_clavier.py [journal.txt]

Ouvre des fenêtres de plus en plus proches de Private Browser. Dans chacune : cliquer dans le champ, taper abc,
puis « Suivant ». La première qui échoue désigne le coupable. Ne taper aucun mot de passe : le journal note les touches.
"""
import os
import platform
import sys
from pathlib import Path

os.environ.setdefault('QT_LOGGING_RULES', 'qt.qpa.input*=true;qt.qpa.keys*=true')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PySide6 import __version__ as pyside  # noqa: E402
from PySide6.QtCore import QEvent, QObject, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QMainWindow, QPushButton, QToolBar, QVBoxLayout, QWidget  # noqa: E402

LOG = open(sys.argv[1] if len(sys.argv) > 1 else 'clavier.txt', 'w', encoding='utf-8')
STEPS = ('1 champ Qt seul', '2 + page web', '3 + filtre de touches sur la fenêtre', '4 + barre de menus et raccourcis')
PAGE = "<title>vide</title><input autofocus style='font-size:28px;width:90%' oninput='document.title=this.value' placeholder='champ de la page : tapez abc'>"


def note(*a):
    print(*a, file=LOG, flush=True)
    print(*a, flush=True)


class Keys(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride, QEvent.Type.InputMethod):
            text = ev.commitString() if ev.type() == QEvent.Type.InputMethod else ev.text()
            note('   ', type(obj).__name__, ev.type().name, repr(text))
        return False


class Step(QMainWindow):
    def __init__(self, n, done):
        super().__init__()
        self.n, self.done, self.keys, self.web = n, done, Keys(self), None
        self.setWindowTitle(STEPS[n])
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.addWidget(QLabel(f'<b>{STEPS[n]}</b><br>Cliquez dans chaque champ, tapez abc, puis « Suivant ».'))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText('champ de la fenêtre : tapez abc')
        self.edit.installEventFilter(self.keys)
        if n >= 3:
            bar = QToolBar()
            self.addToolBar(bar)
            bar.addWidget(self.edit)
            menu = self.menuBar().addMenu('Fichier')
            for name, key in (('Nouvel onglet', 'Ctrl+T'), ('Imprimer', 'Ctrl+P'), ('Plein écran', 'Ctrl+Meta+F')):
                menu.addAction(name).setShortcut(key)
        else:
            lay.addWidget(self.edit)
        if n >= 1:
            self.web = QWebEngineView()
            self.web.setHtml(PAGE, QUrl('https://exemple.invalid/'))
            lay.addWidget(self.web, 1)
        go = QPushButton('Suivant')
        go.clicked.connect(self.finish)
        lay.addWidget(go)
        self.setCentralWidget(box)
        self.resize(720, 420)
        self.show()
        if n >= 2:
            self.windowHandle().installEventFilter(self.keys)
        self.edit.setFocus()

    def finish(self):
        page = '' if self.web is None else ' | champ de la page : ' + repr(self.web.title())
        note(f'RESULTAT {STEPS[self.n]} | champ de la fenêtre : {self.edit.text()!r}{page}')
        self.close()
        self.done(self.n + 1)


def main():
    qInstallMessageHandler(lambda kind, ctx, msg: note('    Qt', ctx.category, msg) if kind == QtMsgType.QtDebugMsg else note('   ', msg))
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    note('macOS', platform.mac_ver()[0], platform.machine(), '| Python', platform.python_version(), '| PySide6', pyside, '| affichage', app.platformName())
    kept = []

    def step(n):
        if n == len(STEPS):
            note('FIN : journal dans', os.path.abspath(LOG.name))
            app.quit()
            return
        note('ETAPE', STEPS[n])
        kept.append(Step(n, step))
    step(0)
    return kept if '--test' in sys.argv else app.exec()


if __name__ == '__main__':
    sys.exit(main())
