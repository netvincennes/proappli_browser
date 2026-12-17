"""Private Browser — interface Qt WebEngine (Windows, macOS, Linux).

Lancement : python -m ui_qt   (nécessite PySide6 : pip install PySide6)

Cette interface réutilise le code de la version GTK pour tout ce qui n'est pas de l'interface :
pages internes pb://, réglages, identités, listes de blocage. Elle remplace WebKitGTK par
Qt WebEngine (Chromium), disponible sous Windows.

État : maquette. Fonctionne : onglets, barre d'adresse, recherche, pages pb:// (accueil, jeux,
soutien, à propos, actualités, météo…), blocage des domaines de la liste noire, données dans
le dossier de l'utilisateur. Pas encore : mail, messages privés Nostr, signature NIP-07,
téléchargements, réglages graphiques, envoi vers un écran.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlsplit

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from ui_qt import gi_stub  # noqa: E402

gi_stub.install()

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QAction, QIcon, QKeySequence  # noqa: E402
from PySide6.QtWebEngineCore import (  # noqa: E402
    QWebEnginePage,
    QWebEngineScript,
    QWebEngineProfile,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QFileDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QToolBar,
)

import ui_linux.app as gtkapp  # noqa: E402  (sans GTK grâce à gi_stub)
from ui_linux.passwords_ui import PASSWORDS_JS  # noqa: E402
from core import __version__  # noqa: E402

PB_ACTION_PREFIX = gtkapp.PB_ACTION_PREFIX
PB_SIGNED_PREFIX = gtkapp.PB_SIGNED_PREFIX
ICON = APP_DIR / 'ui_linux' / 'icons' / 'private-browser-512.png'

# Actions internes qui ne passent par aucune fenêtre GTK : utilisables dans la version Qt.
QT_SAFE_ACTIONS = {
    'open', 'search', 'set-lang', 'welcome-done', 'news-search', 'weather-set-city',
    'play-hide', 'play-reset', 'play-add', 'play-remove-custom',
    'add-bookmark', 'remove-bookmark', 'backup-mark-done',
    'pw-import', 'pw-export', 'pw-copy', 'pw-delete', 'pw-delete-all', 'pw-never-remove', 'pw-toggle',
}


class Host(gtkapp.PrivateBrowser):
    """Données et rendu des pages de la version GTK, sans aucune fenêtre GTK."""

    def __init__(self, window: 'MainWindow'):  # pas de super().__init__ : aucune fenêtre GTK
        self._qt_window = window
        self.base_dir = gtkapp.BASE_DIR
        self.config_path = gtkapp.default_config_path(self.base_dir)
        self.data_dir = gtkapp.default_data_dir(self.base_dir)
        self.settings = gtkapp.Settings.load(self.config_path)
        if not self.settings.home_url or 'duckduckgo.com' in self.settings.home_url:
            self.settings.home_url = 'pb://home'
        if not (getattr(self.settings, 'donation_npub', '') or '').strip():
            self.settings.donation_npub = 'npub1jj9cn042kzz3gczm4k6j9awzl448xzprj6jnmyq9wawxzuyqz5rsh4rp34'
        self._apply_protection_level_to_flags()
        self._ensure_default_lists()
        self.identity_store = gtkapp.load_identity_store(self.base_dir)
        self._ensure_default_identities()
        self.identity = gtkapp.get_active_identity(self.identity_store)
        self.blocker = self._build_blocker()
        gtkapp.init_db(self.base_dir)
        self.filter_store = None
        self.filter_store_enabled = False
        self.content_filter = None
        self._tabs = []
        self.news_cache = {}
        self.weather_cache = {}
        self.mail_status = {}
        self.mail_full = {}
        self._fs_mode = False

    # --- remplacements des méthodes liées à la fenêtre GTK ---
    def current_tab(self):
        return None

    def open_url(self, url, *a, **k):
        self._qt_window.load_in_current(str(url))

    def open_url_in_new_tab(self, url, *a, **k):
        self._qt_window.new_tab(str(url))

    def _ui_pick_file(self, save: bool, title: str, default_name: str = ''):
        start = str(Path.home() / default_name) if default_name else str(Path.home())
        if save:
            path, _ = QFileDialog.getSaveFileName(self._qt_window, title, start, 'CSV (*.csv)')
        else:
            path, _ = QFileDialog.getOpenFileName(self._qt_window, title, start, 'CSV (*.csv *.CSV)')
        return path or None

    def _ui_confirm(self, title: str, text: str) -> bool:
        r = QMessageBox.warning(self._qt_window, title, text,
                                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel)
        return r == QMessageBox.StandardButton.Ok

    def _ui_clipboard(self, text: str) -> None:
        cb = QApplication.clipboard()
        cb.setText(text)
        # Effacé après 30 s s'il contient encore la valeur copiée.
        QTimer.singleShot(30000, lambda: cb.text() == text and cb.clear())

    def _save_settings_quiet(self):
        try:
            self.settings.save(self.config_path)
        except Exception:
            pass

    def _refresh_bookmarks_sidebar(self, *a, **k):
        return None

    def _message(self, title, text, *a, **k):
        QMessageBox.information(self._qt_window, str(title), str(text))

    # --- rendu ---
    def render_internal(self, url: str) -> str:
        parts = urlsplit(url)
        path = ((parts.netloc or '') + (parts.path or '')).strip('/')
        query = parse_qs(parts.query or '')
        lang = self._effective_lang()
        head, _, rest = path.partition('/')
        if head in ('', 'home'):
            html = self.render_home_page()
        elif head == 'play':
            html = self.render_local_game_page(rest) if rest else self.render_play_page()
            if html is None:
                html = self.render_play_page()
        elif head == 'about':
            html = self.render_about_page(lang='en' if query.get('lang', [''])[0] == 'en' else 'fr')
        elif head == 'news':
            html = self.render_news_page()
        elif head == 'weather':
            html = self.render_weather_page()
        elif head == 'music':
            html = self.render_music_page()
        else:
            table = {
                'passwords': self.render_passwords_page,
                'donate': self.render_donate_page,
                'zaps': self.render_zaps_page,
                'welcome': self.render_welcome_page,
                'videos': self.render_videos_page,
                'forums': self.render_forums_page,
                'feed': self.render_feed_unified,
                'ads': self.render_ads_page,
                'contacts': self.render_contacts_page,
                'backup': self.render_backup_page,
            }
            fn = table.get(head)
            if fn is None:
                return self._simple_page('Private Browser', 'Page interne inconnue : ' + head)
            html = fn(lang=lang, query=query)
        return gtkapp.pb_sign_internal_html(html)

    def handle_action(self, url: str) -> None:
        url = gtkapp.pb_strip_action_token(url)
        action = (urlsplit(url).path or '').lstrip('/')
        if action.split('/')[0] not in QT_SAFE_ACTIONS:
            self._message('Private Browser',
                          'Cette fonction n’est pas encore disponible dans la version Windows/Qt.\n\n'
                          '(action : ' + action[:60] + ')')
            return
        try:
            self.handle_home_action(url)
        except Exception as exc:  # pragma: no cover
            self._message('Private Browser', str(exc))

    @staticmethod
    def _simple_page(title: str, text: str) -> str:
        from html import escape
        return ("<!doctype html><meta charset='utf-8'><title>" + escape(title) + "</title>"
                "<body style='font-family:sans-serif;padding:2em'><h2>" + escape(title) + "</h2><p>"
                + escape(text) + "</p><p><a href='pb://home'>Accueil</a></p></body>")


class PbSchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, host: Host, parent=None):
        super().__init__(parent)
        self.host = host

    def requestStarted(self, job: QWebEngineUrlRequestJob):
        url = job.requestUrl().toString()
        initiator = job.initiator().scheme() if job.initiator().isValid() else ''
        if url.startswith(PB_ACTION_PREFIX):
            # Action : seulement avec le jeton secret et depuis une page interne.
            if url.startswith(PB_SIGNED_PREFIX) and initiator in ('pb', ''):
                QTimer.singleShot(0, lambda u=url: self.host.handle_action(u))
            else:
                print('[sécurité] action pb:// refusée :', url[:120], file=sys.stderr)
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        try:
            html = self.host.render_internal(url)
        except Exception as exc:
            html = self.host._simple_page('Erreur', f'{type(exc).__name__}: {exc}')
        buf = QBuffer(parent=job)
        buf.setData(QByteArray(html.encode('utf-8')))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(QByteArray(b'text/html'), buf)


class BlockInterceptor(QWebEngineUrlRequestInterceptor):
    """Bloque les requêtes vers les domaines de la liste noire (pubs, pisteurs)."""

    def __init__(self, host: Host, parent=None):
        super().__init__(parent)
        self.host = host
        self.blocked = 0

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() not in ('http', 'https', 'ws', 'wss'):
            return
        if not getattr(self.host.settings, 'adblock_enabled', True):
            return
        if self.host.blocker.check_host(url.host()).blocked:
            info.block(True)
            self.blocked += 1


class Page(QWebEnginePage):
    def __init__(self, profile, window: 'MainWindow', parent=None):
        super().__init__(profile, parent)
        self.window = window

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if url.scheme() != 'pb':
            return True
        current = self.url().scheme()
        u = url.toString()
        if u.startswith(PB_ACTION_PREFIX):
            if u.startswith(PB_SIGNED_PREFIX) and current == 'pb':
                QTimer.singleShot(0, lambda: self.window.host.handle_action(u))
            return False
        if current in ('pb', '', 'about') or nav_type == QWebEnginePage.NavigationType.NavigationTypeTyped:
            return True
        # Depuis un site web : seulement sur clic, sans paramètres (ex. lien vers pb://welcome).
        return (nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and '?' not in u and '#' not in u)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if not message.startswith('__pbPw:'):
            return
        page = self.url().toString()
        if self.url().scheme() not in ('http', 'https'):
            return
        try:
            data = json.loads(message[len('__pbPw:'):])
        except ValueError:
            return
        host = self.window.host
        kind = str(data.get('t') or '')
        if kind == 'query':
            js = host.passwords_fill_js(page)
            if js:
                self.runJavaScript(js)
        elif kind == 'save':
            user = str(data.get('u') or '')[:300]
            pw = str(data.get('p') or '')[:1000]
            action = str(data.get('a') or '')[:500]
            mode = host.passwords_on_submit(page, user, pw, action)
            if mode and not getattr(self, '_pw_prompting', False):
                self._pw_prompting = True
                QTimer.singleShot(0, lambda: self._pw_prompt(page, user, pw, action, mode))

    def _pw_prompt(self, page, user, pw, action, mode):
        try:
            box = QMessageBox(self.window)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle('Mots de passe')
            box.setText(('Mettre à jour le mot de passe pour ' if mode == 'update'
                         else 'Enregistrer le mot de passe pour ') + (QUrl(page).host() or page) + ' ?')
            box.setInformativeText(('Identifiant : ' + user if user else 'Sans identifiant')
                                   + '\n\nIl sera chiffré sur cet ordinateur (pb://passwords).')
            ok = box.addButton('Mettre à jour' if mode == 'update' else 'Enregistrer', QMessageBox.ButtonRole.AcceptRole)
            never = box.addButton('Jamais pour ce site', QMessageBox.ButtonRole.DestructiveRole)
            box.addButton('Pas maintenant', QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(ok)
            box.exec()
            if box.clickedButton() is ok:
                self.window.host.passwords_save(page, user, pw, action)
            elif box.clickedButton() is never:
                self.window.host.passwords_never(page)
        finally:
            self._pw_prompting = False

    def createWindow(self, _type):
        view = self.window.new_tab(None)
        return view.page()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Private Browser')
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))
        self.resize(1200, 800)
        self.host = Host(self)

        store = Path(self.host.base_dir) / 'profiles' / 'qtwebengine'
        store.mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile('private-browser', self)
        self.profile.setPersistentStoragePath(str(store / 'storage'))
        self.profile.setCachePath(str(store / 'cache'))
        self.profile.setHttpAcceptLanguage('fr-FR,fr,en' if self.host._effective_lang() == 'fr' else 'en,fr')
        self.scheme_handler = PbSchemeHandler(self.host, self)
        self.profile.installUrlSchemeHandler(QByteArray(b'pb'), self.scheme_handler)
        self.interceptor = BlockInterceptor(self.host, self)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        script = QWebEngineScript()
        script.setName('pb-passwords')
        script.setSourceCode(PASSWORDS_JS)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        self.profile.scripts().insert(script)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._sync_address())
        self.setCentralWidget(self.tabs)

        bar = QToolBar('Navigation')
        bar.setMovable(False)
        self.addToolBar(bar)
        self.address = QLineEdit()
        self.address.setPlaceholderText('Rechercher ou saisir une adresse')
        self.address.returnPressed.connect(self._go)

        def act(text, tip, fn, keys=None):
            a = QAction(text, self)
            a.setToolTip(tip)
            a.triggered.connect(fn)
            if keys:
                a.setShortcuts([QKeySequence(k) for k in keys])
            bar.addAction(a)
            return a

        act('◀', 'Précédent', lambda: self.view() and self.view().back(), ['Alt+Left'])
        act('▶', 'Suivant', lambda: self.view() and self.view().forward(), ['Alt+Right'])
        act('⟳', 'Recharger', lambda: self.view() and self.view().reload(), ['F5', 'Ctrl+R'])
        act('⌂', 'Accueil', lambda: self.load_in_current('pb://home'), ['Alt+Home'])
        bar.addWidget(self.address)
        act('＋', 'Nouvel onglet', lambda: self.new_tab('pb://home'), ['Ctrl+T'])
        act('🎮', 'Jeux', lambda: self.new_tab('pb://play'))
        act('🔑', 'Mots de passe', lambda: self.new_tab('pb://passwords'))
        act('♥', 'Soutenir le projet', lambda: self.new_tab('pb://donate'))

        for keys, fn in ((['Ctrl+W'], lambda: self.close_tab(self.tabs.currentIndex())),
                         (['Ctrl+L', 'F6'], lambda: (self.address.setFocus(), self.address.selectAll()))):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.triggered.connect(fn)
            self.addAction(a)

        self.new_tab(self.host.settings.home_url or 'pb://home')

    def dispose(self) -> None:
        """Supprime les pages avant le profil (sinon Qt WebEngine avertit à la fermeture)."""
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            page = w.page()
            w.setParent(None)
            del w
            if page is not None:
                page.setParent(None)
                del page
        import gc
        gc.collect()

    def closeEvent(self, event):
        self.dispose()
        super().closeEvent(event)

    # --- onglets ---
    def view(self) -> QWebEngineView | None:
        return self.tabs.currentWidget()

    def new_tab(self, url: str | None) -> QWebEngineView:
        view = QWebEngineView()
        view.setPage(Page(self.profile, self, view))
        view.titleChanged.connect(lambda t, v=view: self._set_title(v, t))
        view.iconChanged.connect(lambda ic, v=view: self.tabs.setTabIcon(self.tabs.indexOf(v), ic))
        view.urlChanged.connect(lambda _u, v=view: v is self.view() and self._sync_address())
        idx = self.tabs.addTab(view, 'Nouvel onglet')
        self.tabs.setCurrentIndex(idx)
        if url:
            view.setUrl(QUrl(self.to_url(url)))
        return view

    def close_tab(self, index: int) -> None:
        if self.tabs.count() <= 1:
            self.close()
            return
        w = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if w is not None:
            w.deleteLater()

    def load_in_current(self, url: str) -> None:
        v = self.view()
        if v is None:
            self.new_tab(url)
        else:
            v.setUrl(QUrl(self.to_url(url)))

    def _set_title(self, view, title: str) -> None:
        i = self.tabs.indexOf(view)
        if i >= 0:
            short = (title or 'Sans titre')
            self.tabs.setTabText(i, short[:28] + ('…' if len(short) > 28 else ''))
            self.tabs.setTabToolTip(i, title)
        if view is self.view():
            self.setWindowTitle((title + ' — ' if title else '') + 'Private Browser')

    def _sync_address(self) -> None:
        v = self.view()
        if v is not None:
            self.address.setText(v.url().toString())
            self._set_title(v, v.title())

    def _go(self) -> None:
        self.load_in_current(self.address.text())
        if self.view():
            self.view().setFocus()

    def to_url(self, text: str) -> str:
        t = (text or '').strip()
        if not t:
            return 'pb://home'
        if t.startswith(('pb://', 'http://', 'https://', 'file://', 'about:')):
            return t
        if ' ' not in t and ('.' in t or t.startswith('localhost')) and not t.endswith('.'):
            return 'https://' + t
        tpl = getattr(self.host.settings, 'search_url', '') or 'https://proappli.com/websearch.php?q={query}'
        return tpl.replace('{query}', quote_plus(t)) if '{query}' in tpl else tpl + quote_plus(t)


def register_scheme() -> None:
    scheme = QWebEngineUrlScheme(QByteArray(b'pb'))
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme
                    | QWebEngineUrlScheme.Flag.LocalAccessAllowed
                    | QWebEngineUrlScheme.Flag.ContentSecurityPolicyIgnored)
    QWebEngineUrlScheme.registerScheme(scheme)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    register_scheme()
    app = QApplication(argv)
    app.setApplicationName('Private Browser')
    app.setApplicationVersion(__version__)
    app.setDesktopFileName('private-browser')
    win = MainWindow()
    win.show()
    for extra in argv[1:]:
        if not extra.startswith('-'):
            win.new_tab(extra)
    rc = selftest(app, win) if os.environ.get('PB_QT_SELFTEST') else app.exec()
    win.dispose()
    del win
    return rc


def selftest(app: QApplication, win: MainWindow) -> int:
    """Ouvre quelques pages internes et vérifie qu'elles s'affichent (utilisé par la CI Windows)."""
    pages = ['pb://home', 'pb://play', 'pb://donate', 'pb://about', 'pb://play/flappy']
    pages += [p for p in os.environ.get('PB_QT_SELFTEST_EXTRA', '').split(',') if p]
    shots = os.environ.get('PB_QT_SHOTS', '')
    results: dict[str, str] = {}

    def next_page():
        if not pages:
            ok = all(r == 'ok' for r in results.values())
            for k, v in results.items():
                print(f'{v:5} {k}')
            print('requêtes bloquées :', win.interceptor.blocked)
            print('SELFTEST', 'OK' if ok else 'ECHEC')
            app.exit(0 if ok else 1)
            return
        url = pages.pop(0)
        view = win.view()

        def done(success, u=url, v=view):
            v.loadFinished.disconnect(done)

            def check(title):
                results[u] = 'ok' if success and title and 'Erreur' not in title else f'ECHEC({title!r})'
                if shots:
                    QTimer.singleShot(1500, lambda: (win.grab().save(str(Path(shots) / (
                        ''.join(c if c.isalnum() else '_' for c in u)[:60] + '.png'))), next_page()))
                else:
                    QTimer.singleShot(50, next_page)
            v.page().runJavaScript('document.title', 0, check)
        view.loadFinished.connect(done)
        view.setUrl(QUrl(url))

    QTimer.singleShot(1500, next_page)
    QTimer.singleShot(60000, lambda: (print('SELFTEST délai dépassé'), app.exit(2)))
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
