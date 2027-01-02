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

import html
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

from PySide6.QtCore import QBuffer, QByteArray, QEvent, QFile, QIODevice, QLockFile, QMarginsF, QObject, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QIcon, QKeySequence, QPageLayout, QPageSize, QShortcut  # noqa: E402
from PySide6.QtWebEngineCore import (  # noqa: E402
    QWebEngineDownloadRequest,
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
    QAbstractButton,
    QApplication,
    QCheckBox,
    QDialog,
    QRadioButton,
    QFileDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStatusBar,
    QToolButton,
    QWidget,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QToolBar,
    QDockWidget,
)

import ui_linux.app as gtkapp  # noqa: E402  (sans GTK grâce à gi_stub)
from ui_linux import a11y  # noqa: E402
from ui_qt import gtk_qt  # noqa: E402
from ui_qt import geo_qt  # noqa: E402

geo_qt.install()   # position : service du système (Windows) au lieu de GeoClue (Linux)
from ui_linux.passwords_ui import PASSWORDS_JS  # noqa: E402
from ui_linux.updates_ui import _downloads_dir  # noqa: E402
from core.i18n import L  # noqa: E402
from core import cookies, downloads as dlmod  # noqa: E402
from core.social import MENU_JS  # noqa: E402
from core import __version__, linktext  # noqa: E402
from core import launch, macos, tomd  # noqa: E402

macos.prepare_env()


def _pdf_pages(path) -> list[str]:
    """Texte d'un PDF page par page, avec la bibliothèque PDF de Qt (Windows n'a pas pdftotext)."""
    from PySide6.QtPdf import QPdfDocument
    doc = QPdfDocument()
    if doc.load(str(path)) != QPdfDocument.Error.None_:
        raise tomd.ConvertError('Ce PDF est abîmé ou protégé par un mot de passe.')
    try:
        return [doc.getAllText(i).text() for i in range(min(doc.pageCount(), 3000))]
    finally:
        doc.close()


tomd.pdf_reader = _pdf_pages

PB_ACTION_PREFIX = gtkapp.PB_ACTION_PREFIX
PB_SIGNED_PREFIX = gtkapp.PB_SIGNED_PREFIX
ICON = APP_DIR / 'ui_linux' / 'icons' / 'private-browser-512.png'

# Actions internes qui ouvrent encore une fenêtre GTK (pas encore refaite en Qt).
QT_TODO_ACTIONS: set[str] = set()


class QtWebView:
    """Imite le WebKit2.WebView utilisé par le code partagé (BrowserTab.load, tâches de fond)."""

    def __init__(self, tab: 'QtTab'):
        self.tab = tab

    @property
    def view(self) -> QWebEngineView:
        return self.tab.view

    def load_html(self, content, base_uri=None):
        tab = self.tab
        content = gtkapp.pb_sign_internal_html(content)
        if isinstance(content, str) and ('PBGames' in content or '__pb_profile' in content):
            try:  # jeux locaux : profil Nostr actif mis à disposition de la page interne
                ident_js = tab.app.nip07_script().split('(function', 1)[0].replace('</', '<\\/')
                content = content.replace('<head>', '<head><script>' + ident_js + '</script>', 1)
            except Exception:
                pass
        key = tab._internal_uri or 'pb://home'
        # Même écriture que celle reçue par PbSchemeHandler et view.url() (accents décodés par Qt).
        tab.serving = QUrl(key).toString()
        tab.window.scheme_handler.pending[tab.serving] = content
        self.view.setUrl(QUrl(key))

    def load_uri(self, uri):
        uri = str(uri)
        if uri.startswith('pb:'):
            self.tab.serving = QUrl(uri).toString()
        self.view.setUrl(QUrl(uri))

    def get_uri(self):
        u = self.view.url().toString()
        return '' if u.startswith('pb:') else u

    def get_title(self):
        return self.view.title()

    def reload(self):
        if self.tab._internal_uri:
            self.tab.load(self.tab._internal_uri)
        else:
            self.view.reload()

    def run_javascript(self, js, *a, **k):
        self.view.page().runJavaScript(js)

    def evaluate_javascript(self, js, *a, **k):
        self.view.page().runJavaScript(js)

    def go_back(self):
        self.view.back()

    def go_forward(self):
        self.view.forward()

    def can_go_back(self):
        return self.view.history().canGoBack()

    def can_go_forward(self):
        return self.view.history().canGoForward()

    def stop_loading(self):
        self.view.stop()

    def get_zoom_level(self):
        return self.view.zoomFactor()

    def set_zoom_level(self, z):
        self.view.setZoomFactor(float(z))

    def grab_focus(self):
        self.view.setFocus()


class QtTab:
    """Onglet Qt qui se présente comme un BrowserTab GTK au code partagé."""

    load = gtkapp.BrowserTab.load          # même routage des pages pb:// que sous Linux
    uri = gtkapp.BrowserTab.uri
    title = gtkapp.BrowserTab.title

    def __init__(self, window: 'MainWindow', view: QWebEngineView, private: bool = False):
        self.window = window
        self.app = window.host
        self.view = view
        self.private = private
        self.webview = QtWebView(self)
        self._internal_uri = ''
        self.serving = ''
        self.blocked_requests = 0
        self._last_redirect_target = None

    def _source_is_internal(self) -> bool:
        return self.view.url().scheme() == 'pb'


class _JsResult:
    """Imite le résultat JavaScript de WebKitGTK (get_js_value().to_string())."""

    def __init__(self, text: str):
        self.text = text

    def get_js_value(self):
        return self

    def to_string(self):
        return self.text


def QNetworkCookieCopy(c):
    from PySide6.QtNetwork import QNetworkCookie
    return QNetworkCookie(c)


class Host(gtkapp.PrivateBrowser):
    """Données et rendu des pages de la version GTK, sans aucune fenêtre GTK."""

    # --- profil Nostr (bouton de la barre d'outils Qt) ---
    def _refresh_profile_button(self) -> None:
        btn = getattr(self._qt_window, 'profile_btn', None)
        if btn is None:
            return
        text, name = self._profile_button_state()
        btn.setText(text)
        btn.setToolTip(name + ' — cliquer pour changer')
        btn.setAccessibleName(name)

    def _nostr_profile_changed(self) -> None:
        """window.nostr refait (profils Qt) ; pages internes et jeux ProAppli rechargés."""
        import fnmatch
        w = self._qt_window
        w._refresh_nostr_scripts()
        for tab in list(self._tabs):
            try:
                uri = tab.uri or ''
                if uri.startswith('pb://'):
                    tab.load(uri)
                elif any(fnmatch.fnmatch(uri, p) for p in gtkapp.NIP07_TRUSTED_PATTERNS):
                    tab.view.reload()
            except Exception as e:
                print('nostr refresh failed:', e)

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

    # --- téléchargements (page et historique : ui_linux.downloads_ui) ---
    DL_ASK_DEFAULT = True

    def _show_downloads(self, *_args):
        self._qt_window.show_downloads()

    def _dl_button_update(self, active):
        a = getattr(getattr(self, '_qt_window', None), 'downloads_action', None)
        if a is not None:
            a.setText(self._dl_button_text(active))

    def _dl_animated(self) -> bool:
        return True         # le réglage lu par la version GTK n'existe pas ici

    def _dl_open_path(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _dl_start_url(self, url):
        self._qt_window.download_page().download(QUrl(url))

    # --- remplacements des méthodes liées à la fenêtre GTK ---
    def current_tab(self):
        return self._qt_window.current_qt_tab()

    def current_webview(self):
        tab = self.current_tab()
        return tab.webview if tab else None

    def open_url(self, url, *a, **k):
        self._qt_window.load_in_current(str(url))

    def _ui_show_tab(self, tab) -> bool:
        tabs = self._qt_window.tabs
        i = next((i for i in range(tabs.count()) if getattr(tabs.widget(i), '_pb_tab', None) is tab), -1)
        if i >= 0:
            tabs.setCurrentIndex(i)
        return i >= 0

    def open_url_in_new_tab(self, url, *a, **k):
        tab = self.current_tab()
        self._qt_window.new_tab(str(url), private=bool(tab and tab.private))

    def new_tab(self, url=None, *a, **k):
        self._qt_window.new_tab(str(url) if url else 'pb://home')

    def sync_url_entry(self, tab=None, *a, **k):
        self._qt_window._sync_address()
        return False

    def _refresh_sidebar(self, *a, **k):
        return False

    # --- Carnet IA (ui_linux.ask_ui), dans un volet à gauche ---
    def _ui_ask_panel(self):
        if getattr(self, '_ask_view', None) is None:
            self._ask_view = AskPanel(self._qt_window)
        return self._ask_view

    def _ui_ask_show(self, show: bool) -> None:
        self._ui_ask_panel().dock.setVisible(bool(show))
        if not show:
            self._qt_window.focus_page()

    def _ui_page_js(self, js: str, then) -> None:
        self._qt_window.view().page().runJavaScript(js, lambda r: then(str(r or '')))

    def _ui_site_cookies(self, url: str, then) -> None:
        then([{'name': bytes(c.name()).decode('utf-8', 'replace'), 'value': bytes(c.value()).decode('utf-8', 'replace'), 'domain': c.domain(), 'path': c.path(), 'secure': c.isSecure()}
              for c in self._qt_window.cookies])

    _refresh_tabs_sidebar = _refresh_sidebar

    def set_loading_state(self, *a, **k):
        return None

    def update_status(self, *a, **k):
        self._qt_window.update_status()

    def update_tab_label(self, *a, **k):
        return None

    def new_tab(self, url=None, private=False, *a, **k):
        self._qt_window.new_tab(str(url) if url else (self.settings.home_url or 'pb://home'), private=private)

    def close_tab(self, tab, *a, **k):
        self._qt_window.close_tab(self._qt_window.tabs.indexOf(tab.view))

    def _close_current_tab(self):
        self._qt_window.close_tab(self._qt_window.tabs.currentIndex())

    def _next_tab(self):
        w = self._qt_window.tabs
        if w.count():
            w.setCurrentIndex((w.currentIndex() + 1) % w.count())

    def _prev_tab(self):
        w = self._qt_window.tabs
        if w.count():
            w.setCurrentIndex((w.currentIndex() - 1) % w.count())

    def _quit(self):
        if self.settings.clean_on_exit:
            self._clear_data_silent()
        self._save_settings_quiet()
        self._qt_window.close()

    def set_game_fullscreen(self, on=True, *a, **k):
        self._qt_window.set_fullscreen(bool(on))

    def _build_content_filter(self):
        return None

    def _toggle_adblock(self):
        # Le filtre des requêtes lit ce réglage à chaque requête : rien d'autre à appliquer.
        self.settings.adblock_enabled = not self.settings.adblock_enabled
        self._save_settings_quiet()
        self._message('Private Browser', self._tf('Blocage des publicités et des pisteurs : ', 'Ad and tracker blocking: ')
                      + (self._tf('activé.', 'on.') if self.settings.adblock_enabled else self._tf('désactivé.', 'off.')))

    def _show_about(self):
        import platform

        from PySide6.QtWebEngineCore import qWebEngineChromiumVersion
        system = f'macOS {platform.mac_ver()[0]}' if macos.MAC else f'{platform.system()} {platform.release()}'
        self._message(f'Private Browser {__version__}',
                      f"{system} ({platform.machine()})\n"
                      f"{self._tf('Moteur web', 'Web engine')} : Chromium {qWebEngineChromiumVersion()}\n"
                      f"DNS : {self.settings.doh_endpoint}\n"
                      f"{self._tf('Réglages', 'Settings')} : {self.config_path}")

    def _toggle_content_filter_store(self):
        self._message('Filtres', 'Dans cette version, le blocage des pisteurs est toujours fait par le navigateur '
                                 'lui-même (liste noire) : il n’y a pas de filtres WebKit à activer.')

    def _clear_data_silent(self):
        self.downloads_clear_history()
        prof = self._qt_window.profile
        prof.clearHttpCache()
        prof.cookieStore().deleteAllCookies()
        prof.clearAllVisitedLinks()
        try:
            self._mail().clear_cache(self.base_dir)
        except Exception:
            pass

    def _clear_data(self):
        if self._ui_confirm('Nettoyer les données de navigation ?',
                            'Cookies, cache, liens visités et liste des téléchargements seront effacés (les mots de passe, favoris et '
                            'identités sont conservés).'):
            self._clear_data_silent()
            self._message('Données de navigation', 'Cookies et cache effacés.')

    def _clear_data_for_current_site(self):
        tab = self.current_tab()
        host = QUrl(tab.uri if tab else '').host()
        if not host:
            return
        n = self._qt_window.delete_cookies_for(host)
        self._message('Données du site', f'{n} cookie(s) de {host} supprimé(s).')

    def _print_page(self):
        self._qt_window.print_page()

    def _export_page_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self._qt_window, 'Exporter en PDF', str(Path.home() / 'page.pdf'), 'PDF (*.pdf)')
        if path:
            layout = QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF(10, 10, 10, 10))
            self._qt_window.view().page().printToPdf(path, layout)

    def _save_page_snapshot(self):
        if self.book_locked_refused():
            return
        path, _ = QFileDialog.getSaveFileName(self._qt_window, 'Enregistrer la page', str(Path.home() / 'page.mhtml'), 'MHTML (*.mhtml)')
        if path:
            self._qt_window.view().page().save(path, QWebEngineDownloadRequest.SavePageFormat.MimeHtmlSaveFormat)

    def _update_yt_alt_buttons(self, *a, **k):
        return None

    def _ui_eval(self, tab, js: str, done) -> None:
        tab.view.page().runJavaScript(js, 0, lambda v: done(v if isinstance(v, str) else None))

    def text_check_loaded(self, tab) -> None:
        """Un .txt vient de s'afficher en texte brut : même contenu dans la page Texte (Qt ne donne pas la réponse)."""
        url = tab.view.url().toString()
        if not url.startswith(('http://', 'https://', 'file://')) or not self.text_wants(tab, url):
            return
        if url.startswith('file://'):
            self.text_open_file(tab.view.url().toLocalFile(), tab)
            return

        def got(text):
            if text and tab.view.url().toString() == url:
                self.text_open_bytes(tab, text.encode('utf-8', 'replace'), url)
        self._ui_eval(tab, "document.contentType==='text/plain'?document.body.textContent:null", got)

    def _ui_pick_book(self, save: bool, title: str, default_name: str = ''):
        folder = _downloads_dir()
        if save:
            path, _ = QFileDialog.getSaveFileName(self._qt_window, title, str(Path(folder) / default_name))
        else:
            path, _ = QFileDialog.getOpenFileName(self._qt_window, title, str(folder),
                                                  'EPUB, EPUBX, TXT, HTML (*.epub *.epubx *.txt *.html *.htm *.xhtml)')
        return path or None

    TV_IN_PAGE = False

    def _ui_thumb(self, path: str, px: int) -> bytes:
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QImageReader
        r = QImageReader(path)
        r.setAutoTransform(True)
        size = r.size()
        if size.isValid() and max(size.width(), size.height()) > px:
            r.setScaledSize(size.scaled(QSize(px, px), Qt.AspectRatioMode.KeepAspectRatio))
        im = r.read()
        if im.isNull():
            raise OSError(r.errorString())
        out = QBuffer()
        out.open(QIODevice.OpenModeFlag.WriteOnly)
        im.save(out, *(('PNG',) if im.hasAlphaChannel() else ('JPEG', 84)))
        return bytes(out.data())

    WEBRTC = True

    def _ui_direct(self, url: str) -> None:
        self.new_tab(url)

    def _ui_media_stop(self) -> None:
        self._tv_asked = object()
        if getattr(self, '_tv_window', None) is not None:
            self._tv_window.close()

    def _ui_media_play(self, items, start, video) -> bool:
        """MP3, MP4… : lus par Qt Multimedia, un fichier après l'autre."""
        self._tv_asked = object()
        if getattr(self, '_tv_window', None) is None:
            from ui_qt.tv_window import TvWindow
            self._tv_window = TvWindow(self._tf, self._announce)

        def go(i, bad=0):
            if i < len(items) and bad < 4:
                self._tv_window.play(items[i]['title'], QUrl.fromLocalFile(items[i]['path']).toString(), lambda: go(i + 1, bad + 1), lambda: go(i + 1))
        go(start)
        return True

    def _ui_tv_play(self, name: str, url: str, failed) -> bool:
        """Qt WebEngine n'a pas le H.264 : la télévision est lue par Qt Multimedia, dans sa fenêtre."""
        import threading
        from core.iptv import final_url
        self._tv_asked = asked = object()

        def show(u):
            if self._tv_asked is not asked:
                return False                    # une autre chaîne a été choisie entre-temps
            if getattr(self, '_tv_window', None) is None:
                from ui_qt.tv_window import TvWindow
                self._tv_window = TvWindow(self._tf, self._announce)
            self._tv_window.play(name, u, failed)
            return False
        self._announce(name + self._tf(' : connexion…', ': connecting…'))

        def work():
            u = final_url(url)
            gtkapp.GLib.idle_add(show, u)
        threading.Thread(target=work, daemon=True).start()
        return True

    def _ui_pick_folder(self, title: str):
        return QFileDialog.getExistingDirectory(self._qt_window, title, str(Path.home())) or None

    def _ui_pick_files(self, title: str):
        return QFileDialog.getOpenFileNames(self._qt_window, title, str(_downloads_dir()))[0]

    def _ui_trash(self, path) -> bool:
        ok = QFile.moveToTrash(str(path))
        return bool(ok[0] if isinstance(ok, tuple) else ok)

    def _ui_transcript_state(self, busy: bool) -> None:
        a = self._qt_window.transcript_action
        a.setText('⏳' if busy else '📝')
        a.setEnabled(not busy)

    def _ui_pick_file(self, save: bool, title: str, default_name: str = '', ext: str = 'csv'):
        start = str(Path.home() / default_name) if default_name else str(Path.home())
        if save:
            path, _ = QFileDialog.getSaveFileName(self._qt_window, title, start, 'CSV (*.csv)' if ext == 'csv' else 'Markdown (*.md);;Texte (*.txt)')
        else:
            path, _ = QFileDialog.getOpenFileName(self._qt_window, title, start, 'HTML, JSON (*.html *.htm *.json)' if ext == 'fav' else 'CSV (*.csv *.CSV)')
        return path or None

    def _ui_confirm(self, title: str, text: str) -> bool:
        r = QMessageBox.warning(self._qt_window, title, text,
                                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel)
        return r == QMessageBox.StandardButton.Ok

    def _ui_clipboard(self, text: str, keep: bool = False) -> None:
        cb = QApplication.clipboard()
        cb.setText(text)
        if keep:
            return
        # Effacé après 30 s s'il contient encore la valeur copiée.
        QTimer.singleShot(30000, lambda: cb.text() == text and cb.clear())

    def _save_settings_quiet(self):
        try:
            self.settings.save(self.config_path)
        except Exception:
            pass

    def _refresh_bookmarks_sidebar(self, *a, **k):
        fav = getattr(self, '_fav_view', None)
        if fav is not None and fav.visible():
            fav.refresh()

    # --- lisibilité : zoom et taille minimale (logique commune dans ui_linux.app) ---
    def _announce(self, text: str):
        self._qt_window.status.showMessage(text, 4000)

    def _apply_text_settings(self, *_a):
        pass   # Qt : réglé sur les profils (taille minimale) ; pas de zoom « texte seul » dans Chromium

    def _apply_readability_all(self):
        self._qt_window.apply_readability()

    def _apply_theme(self):
        win = getattr(self, '_qt_window', None)
        if win is not None and hasattr(win, 'toolbar'):
            win.apply_theme()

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
            html = self.render_about_page(lang='en' if query.get('lang', [''])[0] == 'en' else 'fr', credits='credits' in query, company='entreprise' in query)
        elif head == 'news':
            key = query.get('find', [''])[0]
            html = self.render_news_find(lang, key) if key in self._news_finds() else self.render_news_page()
        elif head == 'weather':
            html = self.render_weather_page()
        elif head == 'music':
            html = (self.podcast_query(query) if 'pod' in query or 'podfind' in query else None) or self.render_music_page(query.get('p', [''])[0])
        else:
            table = {
                'passwords': self.render_passwords_page,
                'downloads': self.render_downloads_page,
                'books': self.render_books_page,
                'files': self.render_files_page,
                'images': self.render_images_page,
                'tv': self.render_tv_page,
                'text': self.render_text_page,
                'update': self.render_update_page,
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
        if action.split('/')[0] in QT_TODO_ACTIONS:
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
        self.pending: dict[str, str] = {}   # pages préparées par BrowserTab.load (load_html)
        self.last: dict[str, str] = {}      # dernière version, pour Précédent/Suivant et Recharger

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
            html = self.pending.pop(url, None)
            if html is None and not url.startswith(('pb://news?find=', 'pb://music?pod')):     # celles-ci changent pendant la recherche
                html = self.last.get(url)
            if html is None:
                html = self.host.render_internal(url)
            self.last[url] = html
            if len(self.last) > 40:
                self.last.pop(next(iter(self.last)))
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
        self.per_page: dict[str, int] = {}   # pisteurs bloqués par site visité (page principale)

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() not in ('http', 'https', 'ws', 'wss'):
            return
        if not getattr(self.host.settings, 'adblock_enabled', True):
            return
        if self.host.blocker.check_host(url.host()).blocked:
            info.block(True)
            self.blocked += 1
            fp = info.firstPartyUrl().host()
            self.per_page[fp] = self.per_page.get(fp, 0) + 1
            try:
                self.host.settings.blocked_count += 1
                gtkapp.add_blocked_event(self.host.base_dir, url.host(), url=url.toString()[:300], reason='blacklisted')
            except Exception:
                pass


class Page(QWebEnginePage):
    def __init__(self, profile, window: 'MainWindow', parent=None):
        super().__init__(profile, parent)
        self.window = window
        self.linkHovered.connect(window.show_link)

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        NT = QWebEnginePage.NavigationType
        if is_main_frame and not url.toString().startswith(PB_ACTION_PREFIX):       # lecture automatique : musique et vidéos de l'utilisateur seulement
            from PySide6.QtWebEngineCore import QWebEngineSettings
            self.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,
                                         url.scheme() != 'pb' or url.host() not in ('music', 'videos'))
        if url.scheme() in ('http', 'https') and is_main_frame and not getattr(self, 'popup', False):
            tab = self.window.tab_for_page(self)
            u = url.toString()
            try:
                target = gtkapp.redirect_url(gtkapp.clean_url(u), self.window.host.settings).url
            except Exception:
                target = u
            if (nav_type == NT.NavigationTypeLinkClicked and self.url().scheme() == 'pb'
                    and target.startswith(('http://', 'https://'))):
                QTimer.singleShot(0, lambda: self.window.new_tab(
                    target, private=bool(tab and tab.private)))   # lien d'une page interne : nouvel onglet
                return False
            if target != u and tab is not None and tab._last_redirect_target != target:
                tab._last_redirect_target = target
                QTimer.singleShot(0, lambda: tab.load(target))
                return False
            return True
        if url.scheme() != 'pb':
            return True
        current = self.url().scheme()
        u = url.toString()
        if u.startswith(PB_ACTION_PREFIX):
            if u.startswith(PB_SIGNED_PREFIX) and current == 'pb':
                QTimer.singleShot(0, lambda: self.window.host.handle_action(u))
            return False
        tab = self.window.tab_for_page(self)
        if tab is not None and tab.serving == u:
            tab.serving = ''
            return True          # page préparée par tab.load : servie par PbSchemeHandler
        if nav_type == NT.NavigationTypeBackForward or nav_type == NT.NavigationTypeReload:
            return True          # version déjà rendue (PbSchemeHandler.last)
        allowed = current in ('pb', '', 'about') or nav_type == NT.NavigationTypeTyped or (
            # Depuis un site web : seulement sur clic, sans paramètres (ex. lien vers pb://welcome).
            nav_type == NT.NavigationTypeLinkClicked and '?' not in u and '#' not in u)
        if allowed and tab is not None and is_main_frame:
            QTimer.singleShot(0, lambda: tab.load(u))
        return False

    def javaScriptConsoleMessage(self, level, message, line, source):
        for prefix, handler in (('__pbNostr:', gtkapp.BrowserTab._on_nostr_script_message),
                                ('__pbVideos:', gtkapp.BrowserTab._on_videos_script_message)):
            if message.startswith(prefix):
                tab = self.window.tab_for_page(self)
                if tab is not None:
                    msg = _JsResult(message[len(prefix):])
                    # Différé : la réponse peut ouvrir une fenêtre de confirmation.
                    QTimer.singleShot(0, lambda h=handler, m=msg: h(tab, None, m))
                return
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
            tab = self.window.tab_for_page(self)
            if tab is not None and tab.private:
                return      # onglet privé : aucune trace
            user = str(data.get('u') or '')[:300]
            pw = str(data.get('p') or '')[:1000]
            action = str(data.get('a') or '')[:500]
            user = host.passwords_resolve_user(page, user, pw, str(data.get('o') or '')[:1000])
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

    PERMISSION_LABELS = {
        'Geolocation': 'connaître votre position',
        'MediaAudioCapture': 'utiliser votre micro',
        'MediaVideoCapture': 'utiliser votre caméra',
        'MediaAudioVideoCapture': 'utiliser votre caméra et votre micro',
        'DesktopVideoCapture': 'voir votre écran',
        'DesktopAudioVideoCapture': 'voir votre écran et entendre le son',
        'Notifications': 'vous envoyer des notifications',
        'ClipboardReadWrite': 'lire votre presse-papiers',
        'LocalFontsAccess': 'lister les polices installées',
        'MouseLock': 'capturer la souris',
    }

    def _on_permission(self, permission) -> None:
        """Demande à l'utilisateur ; rien n'est accordé par défaut ni gardé après la fermeture."""
        kind = permission.permissionType().name
        what = self.PERMISSION_LABELS.get(kind)
        site = permission.origin().host() or permission.origin().toString()
        if not what:
            permission.deny()
            return
        r = QMessageBox.question(self.window, 'Autorisation',
                                 f'Le site {site} demande à {what}.\n\nAutoriser pour cette session ?',
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        permission.grant() if r == QMessageBox.StandardButton.Yes else permission.deny()

    def createWindow(self, kind):
        tab = self.window.tab_for_page(self)
        view = self.window.new_tab(None, private=bool(tab and tab.private),
                                   background=kind == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab)
        page = view.page()
        page.popup = kind == QWebEnginePage.WebWindowType.WebDialog         # connexion Google… : adresses laissées telles quelles
        page.windowCloseRequested.connect(lambda: QTimer.singleShot(0, lambda: self.window.close_popup(view, self)))
        return page


class KeyboardHelper(QObject):
    """Touches communes à toute l'application (Windows : NVDA, Narrateur ; Linux : Orca).

    - Alt seul (appuyé puis relâché) ou F10 : menu principal.
    - Entrée active le bouton qui a le focus (Qt ne le fait par défaut qu'avec Espace).
    - Flèches gauche / droite : passer d'un bouton à l'autre dans la barre d'outils.
    - Échap : fermer ce qui est ouvert dans le navigateur, sinon laissé à la page.
    - Suppr sur la barre d'onglets : fermer l'onglet.
    """

    ENTER = (Qt.Key.Key_Return, Qt.Key.Key_Enter)

    def __init__(self, win: 'MainWindow'):
        super().__init__(win)
        self.win = win
        self.alt_alone = False

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.ShortcutOverride:
            # Alt+← etc. : le raccourci est traité avant la touche, qui n'arrive jamais ici.
            if ev.key() != Qt.Key.Key_Alt:
                self.alt_alone = False
            return False
        if t not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.FocusOut,
                     QEvent.Type.MouseButtonPress):
            return False
        if t != QEvent.Type.KeyPress and t != QEvent.Type.KeyRelease:
            self.alt_alone = False
            return False
        fw = QApplication.focusWidget()
        if fw is None or fw.window() is not self.win:
            return False
        key, mods = ev.key(), ev.modifiers()
        if t == QEvent.Type.KeyRelease:
            if key == Qt.Key.Key_Alt and self.alt_alone and not ev.isAutoRepeat():
                self.alt_alone = False
                QTimer.singleShot(0, self.win.show_main_menu)
                return True
            return False
        # KeyPress
        if key == Qt.Key.Key_Alt:
            # Mac : la touche Option sert à taper des caractères, elle n'ouvre pas le menu.
            self.alt_alone = not macos.MAC and not ev.isAutoRepeat() and mods in (Qt.KeyboardModifier.AltModifier,
                                                               Qt.KeyboardModifier.NoModifier)
            return False
        self.alt_alone = False
        plain = not (mods & ~Qt.KeyboardModifier.KeypadModifier)
        if key == Qt.Key.Key_Escape and plain:
            return self.win._escape(fw)
        if key in self.ENTER and plain and isinstance(fw, QAbstractButton) \
                and not isinstance(fw, (QCheckBox, QRadioButton)) \
                and not (isinstance(fw, QPushButton) and isinstance(fw.window(), QDialog)):
            fw.animateClick()
            return True
        bar = self.win.toolbar
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and plain and isinstance(fw, QAbstractButton) \
                and bar.isAncestorOf(fw):
            items = [w for w in bar.findChildren(QWidget)
                     if w.parent() is bar and w.isVisible() and w.focusPolicy() & Qt.FocusPolicy.TabFocus]
            items.sort(key=lambda w: w.x())
            if fw in items:
                i = items.index(fw) + (1 if key == Qt.Key.Key_Right else -1)
                items[i % len(items)].setFocus(Qt.FocusReason.TabFocusReason)
                return True
        if key in (Qt.Key.Key_Delete,) and plain and fw is self.win.tabs.tabBar():
            self.win.close_tab(self.win.tabs.currentIndex())
            return True
        if key in self.ENTER and fw is self.win.find_edit and mods & Qt.KeyboardModifier.ShiftModifier:
            self.win._find(self.win.find_edit.text(), back=True)
            return True
        if key in self.ENTER and plain and fw is self.win.tabs.tabBar():
            self.win.focus_page()
            return True
        return False


class AskPage(QWebEnginePage):
    """Page du carnet : ses actions portent le jeton secret, ses liens s'ouvrent dans un onglet."""

    def __init__(self, window: 'MainWindow', parent=None):
        super().__init__(window.profile, parent)
        self.window = window
        self.linkHovered.connect(window.show_link)

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        u = url.toString()
        if u.startswith(PB_SIGNED_PREFIX):
            QTimer.singleShot(0, lambda: self.window.host.handle_action(u))
            return False
        if nav_type in (QWebEnginePage.NavigationType.NavigationTypeLinkClicked, QWebEnginePage.NavigationType.NavigationTypeFormSubmitted):
            if u.startswith(('http://', 'https://', 'pb://')) and not u.startswith(PB_ACTION_PREFIX):
                QTimer.singleShot(0, lambda: self.window.new_tab(u))
            return False
        return url.scheme() in ('data', 'about', '') or u == 'pb://ask'


class AskPanel:
    """Volet gauche du carnet IA."""

    def __init__(self, window: 'MainWindow'):
        self.dock = QDockWidget('Carnet IA', window)
        self.dock.setObjectName('ask')
        self.dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.view = QWebEngineView(self.dock)
        self.view.setPage(AskPage(window, self.view))
        self.view.setAccessibleName('Carnet IA')
        self.dock.setWidget(self.view)
        window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        window.resizeDocks([self.dock], [380], Qt.Orientation.Horizontal)
        self.dock.hide()

    def visible(self) -> bool:
        return self.dock.isVisible()

    def load_html(self, html: str) -> None:
        self.view.setHtml(gtkapp.pb_sign_internal_html(html), QUrl('pb://ask'))

    def run_javascript(self, js: str) -> None:
        self.view.page().runJavaScript(js)

    def focus(self) -> None:
        self.view.setFocus(Qt.FocusReason.ShortcutFocusReason)


class FavPanel:
    """Volet gauche des favoris : quotidiens, projets (liens et fichiers), autres favoris."""

    def __init__(self, window: 'MainWindow'):
        from PySide6.QtWidgets import QTreeWidget
        self.window, self.host = window, window.host
        tr = self.host._tf
        self.dock = QDockWidget(tr('Favoris', 'Favourites'), window)
        self.dock.setObjectName('favoris')
        self.dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(4, 4, 4, 4)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName(tr('Favoris', 'Favourites'))
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemClicked.connect(lambda it, _c: self._open(it))
        for k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):         # pas itemActivated : selon le système, il double le clic
            QShortcut(QKeySequence(k), self.tree, lambda: self.tree.currentItem() and self._open(self.tree.currentItem()), context=Qt.ShortcutContext.WidgetShortcut)
        col.addWidget(self.tree)
        row = QHBoxLayout()
        for text, name, fn in (('＋', tr('Ajouter la page actuelle (dans le dossier ou le projet choisi)', 'Add current page (to the selected folder or project)'), self._add),
                               ('📁', tr('Classer le favori dans un dossier ou un projet', 'Move the favourite to a folder or project'), self._move),
                               ('🗑', tr('Supprimer le favori', 'Delete the favourite'), self._delete)):
            b = QPushButton(text)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(fn)
            row.addWidget(b)
        col.addLayout(row)
        self.dock.setWidget(box)
        window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.dock)
        window.resizeDocks([self.dock], [280], Qt.Orientation.Horizontal)
        self.dock.hide()

    def visible(self) -> bool:
        return self.dock.isVisible()

    def focus(self) -> None:
        self.tree.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def toggle(self) -> None:
        if self.visible():
            self.dock.hide()
            self.window.focus_page()
            return
        self.refresh()
        self.dock.show()
        if self.tree.currentItem() is None and self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.focus()

    @staticmethod
    def _data(it) -> dict:
        return (it.data(0, Qt.ItemDataRole.UserRole) or {}) if it is not None else {}

    def _all(self):
        from PySide6.QtWidgets import QTreeWidgetItemIterator
        walk = QTreeWidgetItemIterator(self.tree)
        while walk.value():
            yield walk.value()
            walk += 1

    def refresh(self) -> None:
        from PySide6.QtWidgets import QTreeWidgetItem
        from core import favtree
        key = lambda d: (d.get('kind'), d.get('folder'), d.get('url'), d.get('label'))  # noqa: E731
        state = {key(self._data(it)): it.isExpanded() for it in self._all()}
        chosen = key(self._data(self.tree.currentItem()))
        self.tree.clear()

        def add(parent, rows):
            for n in rows:
                it = QTreeWidgetItem(parent, [n['label']])
                d = {k: n[k] for k in ('kind', 'label', 'url', 'folder')}
                it.setData(0, Qt.ItemDataRole.UserRole, d)
                it.setToolTip(0, n['url'] or n['label'])
                add(it, n['children'])
                if n['children']:
                    it.setExpanded(state.get(key(d), n['kind'] != 'project'))
                if key(d) == chosen:
                    self.tree.setCurrentItem(it)
        add(self.tree, favtree.build(self.host.base_dir, self.host._tf))

    def _open(self, it) -> None:
        """Un clic ou Entrée : ouvre la ligne, ou déplie le groupe."""
        d = self._data(it)
        if it.childCount():
            it.setExpanded(not it.isExpanded())
        else:
            self.host.fav_open(d.get('kind', ''), d.get('url', ''))

    def _add(self) -> None:
        tab = self.host.current_tab()
        if not tab or not tab.uri or self.host.private_refused():
            return
        gtkapp.add_bookmark(self.host.base_dir, tab.title, tab.uri, self._data(self.tree.currentItem()).get('folder', ''))
        self.refresh()

    def _move(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        from core import favtree
        tr, d = self.host._tf, self._data(self.tree.currentItem())
        if d.get('kind') != 'bookmark':
            self.host._message(tr('Favoris', 'Favourites'), tr('Choisissez d’abord un favori.', 'Select a favourite first.'))
            return
        names = favtree.folders(self.host.base_dir)
        name, ok = QInputDialog.getItem(self.window, tr('Classer', 'Move'), tr('Dossier ou projet (daily = quotidiens) :', 'Folder or project (daily = every day):'),
                                        names, names.index(d['folder']) if d['folder'] in names else 0, True)
        if ok and name.strip():
            gtkapp.update_bookmark(self.host.base_dir, d['url'], d['label'], d['url'], name.strip())
            self.refresh()

    def _delete(self) -> None:
        tr, d = self.host._tf, self._data(self.tree.currentItem())
        if d.get('kind') != 'bookmark':
            self.host._message(tr('Favoris', 'Favourites'), tr('Les projets et leurs fichiers se suppriment dans « Mes fichiers ».', 'Projects and their files are deleted in “My files”.'))
        elif self.host._ui_confirm(tr('Supprimer ce favori ?', 'Delete this favourite?'), d['label']):
            gtkapp.remove_bookmark(self.host.base_dir, d['url'])
            self.refresh()


class MainWindow(QMainWindow):
    def __init__(self, start_urls: list[str] | None = None):
        super().__init__()
        self.setWindowTitle('Private Browser')
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))
        self.resize(1200, 800)
        self.host = Host(self)

        store = Path(self.host.base_dir) / 'profiles' / 'qtwebengine'
        store.mkdir(parents=True, exist_ok=True)
        self.scheme_handler = PbSchemeHandler(self.host, self)
        self.interceptor = BlockInterceptor(self.host, self)
        self.cookies: list = []
        self.profile = QWebEngineProfile('private-browser', self)
        self.profile.setPersistentStoragePath(str(store / 'storage'))
        self.profile.setCachePath(str(store / 'cache'))
        self._setup_profile(self.profile)
        self.private_profile = None        # créé au premier onglet privé (rien n'est écrit sur le disque)
        store_ck = self.profile.cookieStore()
        # Facebook, Google… ne lisent pas leurs cookies depuis les autres sites (core.cookies).
        store_ck.setCookieFilter(lambda r: cookies.allowed(r.firstPartyUrl.host(), r.origin.host(), r.thirdParty, self.host.settings.protection_level))
        store_ck.cookieAdded.connect(lambda c: self.cookies.append(QNetworkCookieCopy(c)))
        store_ck.cookieRemoved.connect(lambda c: self._forget_cookie(c))
        store_ck.loadAllCookies()

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._sync_address())
        self.setCentralWidget(self.tabs)
        # Adresse du lien survolé, en bas de la page : on voit où il mène avant de cliquer.
        self.link_label = QLabel(self.tabs)
        self.link_label.setTextFormat(Qt.TextFormat.RichText)
        self.link_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.link_label.setStyleSheet('background:#1b2a4a;color:#fff;padding:4px 10px;font-size:13px')
        self.link_label.hide()
        self.tabs.currentChanged.connect(lambda _i: self.show_link(''))

        bar = QToolBar('Navigation')
        bar.setMovable(False)
        self.addToolBar(bar)
        self.toolbar = bar
        self.address = QLineEdit()
        self.address.setPlaceholderText('Rechercher ou saisir une adresse')
        self.address.setAccessibleName("Barre d'adresse")
        self.address.returnPressed.connect(self._go)

        def act(text, name, fn, keys=None):
            """Bouton de barre d'outils : symbole affiché, vrai nom pour NVDA / Orca, atteignable par Tab."""
            a = QAction(text, self)
            if macos.MAC:
                name, keys = macos.label(name), macos.keys(keys or [])
            a.setToolTip(name + (f' ({QKeySequence(keys[0]).toString(QKeySequence.SequenceFormat.NativeText) if macos.MAC else keys[0]})' if keys else ''))
            a.triggered.connect(fn)
            if keys:
                a.setShortcuts([QKeySequence(k) for k in keys])
            bar.addAction(a)
            b = bar.widgetForAction(a)
            if b is not None:
                b.setAccessibleName(name)
                b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            return a

        act('◀', 'Page précédente', lambda: self.view() and self.view().back(), ['Alt+Left'])
        act('▶', 'Page suivante', lambda: self.view() and self.view().forward(), ['Alt+Right'])
        act('⟳', 'Recharger', lambda: self.current_qt_tab() and self.current_qt_tab().webview.reload(), ['F5', 'Ctrl+R'])
        act('⌂', 'Accueil', lambda: self.load_in_current('pb://home'), ['Alt+Home'])
        self.stop_act = act('✕', 'Arrêter le chargement', lambda: self.view() and self.view().stop())
        self.stop_act.setVisible(False)         # visible seulement pendant un chargement
        self._stop_timer = QTimer(self)
        self._stop_timer.setSingleShot(True)
        self._stop_timer.timeout.connect(lambda: self.stop_act.setVisible(bool(self.view() and getattr(self.view(), '_pb_loading', False))))
        bar.addWidget(self.address)
        self.tabs.currentChanged.connect(lambda _i: self._sync_stop())
        act('＋', 'Nouvel onglet', lambda: self.new_tab('pb://home'), ['Ctrl+T'])
        self.shield = QToolButton()
        self.shield.setText('🛡 0')
        self.shield.setToolTip('Pisteurs bloqués sur cette page. Cliquer pour les réglages du site.')
        self.shield.setAccessibleName('Protections de ce site, 0 élément bloqué')
        self.shield.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.shield.clicked.connect(lambda: self.host._show_site_menu(gtk_qt.Widget(self.shield)))
        bar.addWidget(self.shield)
        # Profil Nostr : choisir l'identité utilisée, ou rester anonyme (aucune clé exposée).
        self.profile_btn = QToolButton()
        self.profile_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.profile_btn.clicked.connect(lambda: self.host._show_profile_menu(gtk_qt.Widget(self.profile_btn)))
        bar.addWidget(self.profile_btn)
        self.host._refresh_profile_button()
        act('🎮', 'Jeux', lambda: self.new_tab('pb://play'))
        act('★', 'Favoris et projets (Ctrl+B)', self.toggle_favorites)
        act('📁', 'Mes fichiers', lambda: self.new_tab('pb://files'), ['Ctrl+Shift+E'])
        act('🧠', 'Carnet IA : questions, résumés, quiz', lambda: self.host.toggle_ask(), ['Ctrl+Shift+I'])
        act('📖', 'Livres', lambda: self.new_tab('pb://books'), ['Ctrl+Shift+B'])
        act('🔑', 'Mots de passe', lambda: self.new_tab('pb://passwords'))
        self.transcript_action = act('📝', 'Enregistrer la transcription de la vidéo', lambda: self.host.save_transcript())
        self.transcript_action.setVisible(False)            # visible seulement sur la page d'une vidéo
        self.downloads_action = act('⬇', 'Télécharger, et liste des téléchargements', self.show_download_menu)
        act('♥', 'Soutenir le projet', lambda: self.new_tab('pb://donate'))
        self.menu_action = act('☰', 'Menu principal', self.show_main_menu, ['Alt+M'])
        self.tabs.setAccessibleName('Onglets')

        # Recherche dans la page (Ctrl+F)
        self.findbar = QWidget()
        fl = QHBoxLayout(self.findbar)
        fl.setContentsMargins(6, 2, 6, 2)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText('Rechercher dans la page')
        self.find_edit.setAccessibleName('Rechercher dans la page')
        self.find_edit.textChanged.connect(lambda s: self._find(s))
        self.find_edit.returnPressed.connect(lambda: self._find(self.find_edit.text()))
        prev_b, next_b, close_b = QPushButton('▲'), QPushButton('▼'), QPushButton('✕')
        for b, name in ((prev_b, 'Résultat précédent (Maj+F3)'), (next_b, 'Résultat suivant (F3)'),
                        (close_b, 'Fermer la recherche (Échap)')):
            b.setAccessibleName(name.split(' (')[0])
            b.setToolTip(name)
        prev_b.clicked.connect(lambda: self._find(self.find_edit.text(), back=True))
        next_b.clicked.connect(lambda: self._find(self.find_edit.text()))
        close_b.clicked.connect(self._close_find)
        self.find_info = QLabel('')
        self.find_info.setAccessibleName('Résultats de la recherche')
        for w in (QLabel('🔍'), self.find_edit, prev_b, next_b, self.find_info, close_b):
            fl.addWidget(w)
        fl.addStretch(1)
        self.findbar.hide()
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.addPermanentWidget(self.findbar, 1)

        for keys, fn in ((['Ctrl+W'], lambda: self.close_tab(self.tabs.currentIndex())),
                         (['Ctrl+L'], lambda: (self.address.setFocus(), self.address.selectAll())),
                         (['Alt+D'], lambda: (self.address.setFocus(), self.address.selectAll())),
                         (['Ctrl+F'], self._open_find),
                         (['F3'], lambda: self._find_again(False)),
                         (['Shift+F3'], lambda: self._find_again(True)),
                         (['F6'], lambda: self.cycle_focus(1)),
                         (['Shift+F6'], lambda: self.cycle_focus(-1)),
                         (['F10'], self.show_main_menu),
                         (['F1'], lambda: self.host._show_shortcuts()),
                         (['Ctrl+B'], self.toggle_favorites),
                         (['F11'], lambda: self.set_fullscreen(not self.isFullScreen())),
                         (['Ctrl+Shift+P', 'Ctrl+Shift+N'], lambda: self.new_tab(self.host.settings.home_url or 'pb://home', private=True)),
                         (['Ctrl+Tab'], self.host._next_tab),
                         (['Ctrl+Shift+Tab'], self.host._prev_tab),
                         (['Ctrl++', 'Ctrl+='], lambda: self.host._adjust_zoom(0.1)),
                         (['Ctrl+-'], lambda: self.host._adjust_zoom(-0.1)),
                         (['Ctrl+0'], self.host._reset_zoom),
                         (['Ctrl+P'], self.print_page),
                         (['Ctrl+D'], self.host._add_bookmark_current),
                         (['Ctrl+J'], self.show_downloads),
                         (['Ctrl+H'], self.host._show_history)):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in (macos.keys(keys) if macos.MAC else keys)])
            a.triggered.connect(fn)
            self.addAction(a)
        if macos.MAC:
            self._build_menu_bar()

        # Filtre posé sur la fenêtre native (pas sur toute l'application : Qt WebEngine planterait).
        # Il voit toutes les touches de la fenêtre avant les widgets, page web comprise.
        self.keys = KeyboardHelper(self)
        self._key_window = None
        self.apply_theme()
        self._watch_contrast()
        if start_urls:
            # Lancé avec des liens ou des fichiers (navigateur par défaut, double-clic sur un .html…).
            for u in start_urls:
                self.host.books_open_target(u) or self.new_tab(u)
        else:
            self.new_tab(self.host.settings.home_url or 'pb://home')
            if self.host.files_first_run():
                self.new_tab('pb://files')      # proposé une seule fois

    def open_from_launcher(self, targets: list[str]) -> None:
        """Adresses transmises par une autre copie du programme : nouveaux onglets dans cette fenêtre."""
        for u in (targets or [self.host.settings.home_url or 'pb://home']):
            self.host.books_open_target(u) or self.new_tab(u)
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    # --- thème et contraste élevé ---
    def apply_theme(self) -> None:
        from core.themes import get_theme, qt_stylesheet
        theme = get_theme(Path(self.host.base_dir), getattr(self.host.settings, 'theme_id', 'nordic-frost'))
        QApplication.instance().setStyleSheet(qt_stylesheet(theme))

    def _watch_contrast(self) -> None:
        """Windows › Accessibilité › Contraste élevé (ou le réglage du bureau sous Linux)."""
        try:
            from PySide6.QtGui import QGuiApplication
            acc = QGuiApplication.styleHints().accessibility()
            acc.contrastPreferenceChanged.connect(lambda *_: self._check_contrast())
        except Exception:
            return
        QTimer.singleShot(0, self._check_contrast)

    def _check_contrast(self) -> None:
        from PySide6.QtGui import QGuiApplication
        try:
            hints = QGuiApplication.styleHints()
            on = hints.accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast
            dark = (hints.colorScheme() == Qt.ColorScheme.Dark
                    or QGuiApplication.palette().window().color().lightness() < 128)
        except Exception:
            return
        self.host._sync_high_contrast(on, dark)

    # --- lisibilité ---
    def _apply_min_font(self, prof: QWebEngineProfile) -> None:
        from PySide6.QtWebEngineCore import QWebEngineSettings
        px = int(self.host.settings.min_font_size or 0)
        st = prof.settings()
        st.setFontSize(QWebEngineSettings.FontSize.MinimumFontSize, px)
        st.setFontSize(QWebEngineSettings.FontSize.MinimumLogicalFontSize, max(px, 6))

    def apply_readability(self) -> None:
        for prof in (self.profile, self.private_profile):
            if prof is not None:
                self._apply_min_font(prof)
        for tab in list(self.host._tabs):
            self.host._apply_zoom(tab)

    # --- accessibilité clavier ---
    def _install_key_filter(self) -> None:
        h = self.windowHandle()
        if h is not None and h is not self._key_window:
            h.installEventFilter(self.keys)
            self._key_window = h

    def showEvent(self, ev):
        super().showEvent(ev)
        self._install_key_filter()

    def event(self, ev):
        # La fenêtre native est recréée quand la première page web (Chromium) s'y insère.
        if ev.type() == QEvent.Type.WinIdChange:
            QTimer.singleShot(0, self._install_key_filter)
        return super().event(ev)

    def _build_menu_bar(self) -> None:
        """macOS : le menu principal devient la barre de menus en haut de l'écran."""
        self._mac_menu = self.host._main_menu()        # gardé : les actions en dépendent
        bar = self.menuBar()
        for top in self._mac_menu.items:
            if top.submenu is None:
                continue
            m = top.submenu._build(bar)
            m.setTitle(top.text)
            self._mac_labels(m)
            bar.addMenu(m)

    def _mac_labels(self, menu) -> None:
        """Touches du Mac dans le menu et ses sous-menus."""
        for a in menu.actions():
            # Sans cela, Qt déplace seul certains éléments (« About… ») dans le menu de l'application.
            a.setMenuRole(QAction.MenuRole.QuitRole if a.text() == L('Quitter') else QAction.MenuRole.NoRole)
            a.setText(macos.label(a.text()))
            if a.menu() is not None:
                self._mac_labels(a.menu())

    def show_main_menu(self) -> None:
        if self.isFullScreen():
            self.set_fullscreen(False)
        btn = self.toolbar.widgetForAction(self.menu_action)
        self.host._show_menu(gtk_qt.Widget(btn) if btn is not None else None)

    def toggle_favorites(self) -> None:
        if getattr(self.host, '_fav_view', None) is None:
            self.host._fav_view = FavPanel(self)
        self.host._fav_view.toggle()

    def focus_page(self) -> None:
        if self.view() is not None:
            self.view().setFocus(Qt.FocusReason.OtherFocusReason)

    def cycle_focus(self, direction: int = 1) -> None:
        """F6 / Maj+F6 : barre d'adresse → onglets → page → barre d'adresse."""
        fw = QApplication.focusWidget()
        bar = self.tabs.tabBar()
        if fw is not None and (fw is self.toolbar or self.toolbar.isAncestorOf(fw)):
            zone = 0
        elif fw is bar:
            zone = 1
        else:
            zone = 2
        ask = next((p for p in (getattr(self.host, '_fav_view', None), getattr(self.host, '_ask_view', None)) if p is not None and p.visible()), None)
        if ask is not None:                             # favoris ou carnet IA ouverts : entre les onglets et la page
            here = fw is not None and ask.dock.isAncestorOf(fw)
            if (zone == 1 and direction > 0) or (zone == 2 and direction < 0 and not here):
                ask.focus()
                return
            if here:
                zone = 1 if direction > 0 else 2
        nxt = (zone + direction) % 3
        if nxt == 1 and not bar.isVisible():
            nxt = (nxt + direction) % 3
        if nxt == 0:
            if self.isFullScreen():
                self.set_fullscreen(False)
            self.address.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.address.selectAll()
        elif nxt == 1:
            bar.setFocus(Qt.FocusReason.ShortcutFocusReason)
        else:
            self.focus_page()

    def _find_again(self, back: bool) -> None:
        if not self.findbar.isVisible() or not self.find_edit.text():
            self._open_find()
        else:
            self._find(self.find_edit.text(), back=back)

    # --- profil web ---
    def _setup_profile(self, prof: QWebEngineProfile) -> None:
        try:  # autorisations des sites : demandées à chaque session, jamais écrites sur le disque
            prof.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreInMemory)
        except AttributeError:
            pass
        prof.setHttpAcceptLanguage('fr-FR,fr,en' if self.host._effective_lang() == 'fr' else 'en,fr')
        self._apply_min_font(prof)
        try:    # lecteur PDF intégré de Chromium : les PDF s'affichent dans l'onglet au lieu d'être téléchargés
            from PySide6.QtWebEngineCore import QWebEngineSettings
            prof.settings().setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
            prof.settings().setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)
        except AttributeError:
            pass
        prof.installUrlSchemeHandler(QByteArray(b'pb'), self.scheme_handler)
        prof.setUrlRequestInterceptor(self.interceptor)
        script = QWebEngineScript()
        script.setName('pb-passwords')
        script.setSourceCode(PASSWORDS_JS)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        prof.scripts().insert(script)
        menu = QWebEngineScript()
        menu.setName('pb-social-menu')
        menu.setSourceCode(MENU_JS)
        menu.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        menu.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        menu.setRunsOnSubFrames(False)
        prof.scripts().insert(menu)
        self._refresh_nostr_scripts(prof)
        prof.downloadRequested.connect(lambda dl, p=prof: self._on_download(dl, p is self.private_profile))

    def _refresh_nostr_scripts(self, prof: QWebEngineProfile | None = None) -> None:
        """window.nostr (NIP-07) : identité fournie aux jeux proappli.com, sur demande ailleurs."""
        for p in ([prof] if prof else [self.profile] + ([self.private_profile] if self.private_profile else [])):
            coll = p.scripts()
            for s in coll.find('pb-nostr-trusted') + coll.find('pb-nostr-public'):
                coll.remove(s)
            meta_trusted = ('// ==UserScript==\n' + ''.join(f'// @match {m}\n' for m in gtkapp.NIP07_TRUSTED_PATTERNS)
                            + '// ==/UserScript==\n')
            meta_public = ('// ==UserScript==\n// @match http://*/*\n// @match https://*/*\n'
                           + ''.join(f'// @exclude {m}\n' for m in gtkapp.NIP07_TRUSTED_PATTERNS)
                           + '// ==/UserScript==\n')
            for name, src, sub in (('pb-nostr-trusted', meta_trusted + self.host.nip07_script(), False),
                                   ('pb-nostr-public', meta_public + self.host.nip07_script(expose_identity=False), False)):
                s = QWebEngineScript()
                s.setName(name)
                s.setSourceCode(src)
                s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
                s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
                s.setRunsOnSubFrames(sub)
                coll.insert(s)

    def profile_for(self, private: bool) -> QWebEngineProfile:
        if not private:
            return self.profile
        if self.private_profile is None:
            self.private_profile = QWebEngineProfile(self)      # sans nom : rien sur le disque
            self._setup_profile(self.private_profile)
        return self.private_profile

    def _forget_cookie(self, c) -> None:
        key = (bytes(c.name()), c.domain(), c.path())
        self.cookies = [x for x in self.cookies if (bytes(x.name()), x.domain(), x.path()) != key]

    def delete_cookies_for(self, host: str) -> int:
        host = host.lower().lstrip('.')
        n = 0
        for c in list(self.cookies):
            d = c.domain().lower().lstrip('.')
            if d == host or host.endswith('.' + d) or d.endswith('.' + host):
                self.profile.cookieStore().deleteCookie(c)
                n += 1
        return n

    # --- téléchargements ---
    def show_download_menu(self) -> None:
        self.host._show_download_menu(gtk_qt.Widget(self.toolbar.widgetForAction(self.downloads_action)))

    def show_downloads(self) -> None:
        for i in range(self.tabs.count()):
            tab = getattr(self.tabs.widget(i), '_pb_tab', None)
            if tab is not None and (tab._internal_uri or '') == 'pb://downloads':
                self.tabs.setCurrentIndex(i)
                tab.load('pb://downloads')
                return
        self.new_tab('pb://downloads')

    def download_page(self) -> QWebEnginePage:
        """Page cachée du profil normal, pour relancer un téléchargement."""
        if getattr(self, '_dl_page', None) is None:
            self._dl_page = QWebEnginePage(self.profile)
        return self._dl_page

    def _on_download(self, dl: QWebEngineDownloadRequest, private: bool = False) -> None:
        if dl.isSavePageDownload():
            dl.accept()
            return
        name = dlmod.safe_name(dl.downloadFileName())
        folder = self.host.download_folder(name, private)
        if self.host.downloads_ask():
            path, _ = QFileDialog.getSaveFileName(self, 'Enregistrer le fichier', str(folder / name))
            if not path:
                dl.cancel()
                return
            p = Path(path)
        else:
            p = dlmod.unique_path(folder, name)
        dl.setDownloadDirectory(str(p.parent))
        dl.setDownloadFileName(p.name)
        item = self.host.dl_begin(dl.url().toString(), p, dl.cancel, private=private, total=dl.totalBytes())
        State = QWebEngineDownloadRequest.DownloadState

        def ended(state):
            if state == State.DownloadCompleted:
                self.host.dl_end(item, dlmod.DONE)
            elif state == State.DownloadCancelled:
                self.host.dl_end(item, dlmod.CANCELLED)
            elif state == State.DownloadInterrupted:
                self.host.dl_end(item, dlmod.FAILED, dl.interruptReasonString())
        dl.receivedBytesChanged.connect(lambda: self.host.dl_progress(item, dl.receivedBytes(), dl.totalBytes()))
        dl.stateChanged.connect(ended)
        dl.accept()

    # --- recherche dans la page ---
    def _open_find(self) -> None:
        self.findbar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _close_find(self) -> None:
        self.findbar.hide()
        if self.view():
            self.view().page().findText('')

    def _find(self, text: str, back: bool = False) -> None:
        v = self.view()
        if v is None:
            return
        flags = QWebEnginePage.FindFlag.FindBackward if back else QWebEnginePage.FindFlag(0)

        def res(r):
            n = r.numberOfMatches()
            self.find_info.setText(f'{r.activeMatch()}/{n}' if n else ('aucun résultat' if text else ''))
        v.page().findText(text, flags, res)

    def _escape(self, fw=None) -> bool:
        """Échap pour le navigateur seulement s'il a quelque chose à fermer ; sinon la page le reçoit."""
        if self.isFullScreen():
            self.set_fullscreen(False)
            return True
        if self.findbar.isVisible() and fw is not None and (fw is self.findbar or self.findbar.isAncestorOf(fw)):
            self._close_find()
            self.focus_page()
            return True
        if fw is self.address:
            v = self.view()
            current = ''
            if v is not None:
                tab = getattr(v, '_pb_tab', None)
                current = v.url().toString()
                if current.startswith('pb:') and tab is not None and tab._internal_uri:
                    current = tab._internal_uri
                    if current.startswith('pb://text?'):
                        current = self.host.text_source(current) or current
            if self.address.text() != current:
                self.address.setText(current)     # 1er Échap : annule la saisie
                self.address.selectAll()
            else:
                self.focus_page()                 # 2e Échap : retour à la page
            return True
        return False

    # --- plein écran, impression, état ---
    def show_link(self, url: str) -> None:
        """Montre l'adresse du lien survolé ; '' la cache. La bulle s'écarte si la souris est à sa place."""
        before, site, after = linktext.shown(url, self.host._effective_lang() or 'fr')
        label = self.link_label
        if not before:
            label.hide()
            return
        label.setText(f'{html.escape(before)}<b>{html.escape(site)}</b>{html.escape(after)}')
        label.adjustSize()
        label.resize(min(label.width(), self.tabs.width()), label.height())
        spot, top = self.tabs.mapFromGlobal(QCursor.pos()), self.tabs.height() - label.height()
        near = spot.y() > top - 30 and spot.x() < self.tabs.width() / 2
        label.move(self.tabs.width() - label.width() if near else 0, top)
        label.show()
        label.raise_()

    def set_fullscreen(self, on: bool) -> None:
        self.host._fs_mode = on
        for w in self.findChildren(QToolBar):
            w.setVisible(not on)
        self.status.setVisible(not on)
        self.tabs.tabBar().setVisible(not on)
        self.showFullScreen() if on else self.showNormal()

    def print_page(self) -> None:
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        v = self.view()
        if v is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        if QPrintDialog(printer, self).exec():
            self._printer = printer
            v.print(printer)

    def update_status(self) -> None:
        tab = self.current_qt_tab()
        n = self.interceptor.per_page.get(tab.view.url().host(), 0) if tab else 0
        if tab:
            tab.blocked_requests = n
        self.shield.setText(f'🛡 {n}')
        self.shield.setAccessibleName(f"Protections de ce site, {n} élément{'s' if n > 1 else ''} "
                                      f"bloqué{'s' if n > 1 else ''}")

    def dispose(self) -> None:
        """Supprime les pages avant le profil (sinon Qt WebEngine avertit à la fermeture)."""
        self._dl_page = None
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
        if not self.host.downloads_confirm_quit():
            event.ignore()
            return
        if getattr(self.host, '_tv_window', None) is not None:
            self.host._tv_window.close()
        self.dispose()
        super().closeEvent(event)

    # --- onglets ---
    def view(self) -> QWebEngineView | None:
        return self.tabs.currentWidget()

    def current_qt_tab(self) -> 'QtTab | None':
        v = self.view()
        return getattr(v, '_pb_tab', None) if v is not None else None

    def tab_for_page(self, page) -> 'QtTab | None':
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if w.page() is page:
                return getattr(w, '_pb_tab', None)
        return None

    def new_tab(self, url: str | None, private: bool = False, background: bool = False) -> QWebEngineView:
        view = QWebEngineView()
        page = Page(self.profile_for(private), self, view)
        view.setPage(page)
        page.permissionRequested.connect(page._on_permission)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        view.customContextMenuRequested.connect(lambda pos, v=view: self.page_menu(v, pos).popup(v.mapToGlobal(pos)))
        view._pb_tab = QtTab(self, view, private=private)
        self.host._tabs.append(view._pb_tab)
        page.fullScreenRequested.connect(lambda req: (req.accept(), self.set_fullscreen(req.toggleOn())))
        view.loadStarted.connect(lambda v=view: self.interceptor.per_page.pop(v.url().host(), None))
        view.loadStarted.connect(lambda: self._refresh_nostr_scripts())
        view.loadStarted.connect(lambda v=view: self._sync_stop(v, True))
        view.loadFinished.connect(lambda _ok, v=view: self._sync_stop(v, False))
        view.loadFinished.connect(lambda ok, t=view._pb_tab: self._on_loaded(t, ok))
        view.loadFinished.connect(lambda ok, t=view._pb_tab: ok and self.host.text_check_loaded(t))
        view.titleChanged.connect(lambda t, v=view: self._set_title(v, t))
        view.iconChanged.connect(lambda ic, v=view: self._set_icon(v, ic))
        view.urlChanged.connect(lambda u, v=view: self._set_icon(v, v.icon()))
        view.iconChanged.connect(lambda ic, v=view: self.tabs.setTabIcon(self.tabs.indexOf(v), ic))
        view.urlChanged.connect(lambda _u, v=view: v is self.view() and self._sync_address())
        view.urlChanged.connect(lambda _u, t=view._pb_tab: self.host._apply_zoom(t))
        view.loadFinished.connect(lambda _ok, t=view._pb_tab: self.host._apply_zoom(t))
        idx = self.tabs.addTab(view, '🔒 Privé' if private else 'Nouvel onglet')
        if not background:
            self.tabs.setCurrentIndex(idx)
        if url:
            view._pb_tab.load(self.to_url(url))
        return view

    def page_menu(self, view: QWebEngineView, pos):
        """Clic droit : menu habituel, précédé sur un réseau social de l'enregistrement de la publication cliquée."""
        menu = view.createStandardContextMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        req, zoom = view.lastContextMenuRequest(), view.zoomFactor() or 1
        choices = [] if req is not None and req.isContentEditable() else self.host.menu_choices((pos.x() / zoom, pos.y() / zoom))
        first = menu.actions()[0] if menu.actions() else None
        for label, run in choices:
            a = QAction(label, menu)
            a.triggered.connect(lambda _=False, r=run: r())
            menu.insertAction(first, a)
        if choices:
            menu.insertSeparator(first)
        return menu

    def close_popup(self, view, opener) -> None:
        """Le site ferme sa fenêtre (connexion terminée) : retour à la page de départ."""
        index = self.tabs.indexOf(view)
        if index < 0:
            return
        shown = index == self.tabs.currentIndex()
        self.close_tab(index)
        back = next((i for i in range(self.tabs.count()) if getattr(self.tabs.widget(i), 'page', lambda: None)() is opener), -1)
        if shown and back >= 0:
            self.tabs.setCurrentIndex(back)

    def close_tab(self, index: int) -> None:
        if self.tabs.count() <= 1:
            self.close()
            return
        w = self.tabs.widget(index)
        if w is not None and not self.host.text_confirm_close(getattr(w, '_pb_tab', None)):
            return
        self.tabs.removeTab(index)
        if w is not None:
            tab = getattr(w, '_pb_tab', None)
            if tab in self.host._tabs:
                self.host._tabs.remove(tab)
            w.deleteLater()

    def load_in_current(self, url: str) -> None:
        tab = self.current_qt_tab()
        if tab is None:
            self.new_tab(url)
        else:
            tab.load(self.to_url(url))

    def _sync_stop(self, view=None, loading: bool = False) -> None:
        if view is not None:
            view._pb_loading = loading
        cur = self.view()
        if view is not None and view is not cur:
            return
        if cur is not None and getattr(cur, '_pb_loading', False):
            self._stop_timer.start(250)         # une page rapide ne fait pas clignoter le bouton
        else:
            self._stop_timer.stop()
            self.stop_act.setVisible(False)

    def _on_loaded(self, tab: 'QtTab', ok: bool) -> None:
        u = tab.view.url()
        if ok and not tab.private and u.scheme() in ('http', 'https'):
            try:
                gtkapp.add_history(self.host.base_dir, u.toString(), tab.view.title())
            except Exception:
                pass
        self.update_status()

    def _letter_icon(self, url: str, title: str = '') -> QIcon:
        from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
        from core.favicons import color_for, letter_for
        key = letter_for(url, title) + color_for(url)
        cache = self.__dict__.setdefault('_letter_icons', {})
        if key not in cache:
            pm = QPixmap(32, 32)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor(color_for(url)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(0, 0, 32, 32)
            f = QFont()
            f.setBold(True)
            f.setPixelSize(19)
            p.setFont(f)
            p.setPen(QColor('white'))
            p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, letter_for(url, title))
            p.end()
            cache[key] = QIcon(pm)
        return cache[key]

    def _set_icon(self, view, icon: QIcon) -> None:
        """Icône du site dans l'onglet ; sinon sa première lettre dans un rond de couleur."""
        i = self.tabs.indexOf(view)
        if i < 0:
            return
        tab = getattr(view, '_pb_tab', None)
        url = (tab._internal_uri if tab is not None and tab._internal_uri else '') or view.url().toString()
        if icon is not None and not icon.isNull():
            self.tabs.setTabIcon(i, icon)
            if tab is not None and not tab.private and view.url().scheme() in ('http', 'https'):
                try:  # gardée pour les favoris de la page d'accueil (même site)
                    from core.favicons import cache_path
                    p = cache_path(self.host.base_dir, view.url().toString())
                    if p is not None:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        icon.pixmap(32, 32).save(str(p), 'PNG')
                except Exception:
                    pass
        else:
            self.tabs.setTabIcon(i, self._letter_icon(url, view.title()))

    def _set_title(self, view, title: str) -> None:
        i = self.tabs.indexOf(view)
        if i >= 0:
            short = (title or 'Sans titre')
            if getattr(getattr(view, '_pb_tab', None), 'private', False):
                short = '🔒 ' + short
            self.tabs.setTabText(i, short[:28] + ('…' if len(short) > 28 else ''))
            self.tabs.setTabToolTip(i, title)
        if view is self.view():
            self.setWindowTitle((title + ' — ' if title and title != 'Private Browser' else '') + 'Private Browser')

    def _sync_address(self) -> None:
        v = self.view()
        if v is not None:
            tab = getattr(v, '_pb_tab', None)
            u = v.url().toString()
            if u.startswith('pb:') and tab is not None and tab._internal_uri:
                u = tab._internal_uri
                if u.startswith('pb://text?'):
                    u = self.host.text_source(u) or u     # adresse du fichier, comme pour un PDF
            self.address.setText(u)
            from core.videotext import is_video
            self.transcript_action.setVisible(is_video(u))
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


def apply_dns_settings() -> None:
    """DNS chiffré (DoH) pour toutes les pages, avec le résolveur choisi dans les réglages.

    Doit être appelé avant la création du premier profil web.
    """
    try:
        from PySide6.QtWebEngineCore import QWebEngineGlobalSettings as G
        st = gtkapp.Settings.load(gtkapp.default_config_path(gtkapp.BASE_DIR))
        endpoint = (getattr(st, 'doh_endpoint', '') or '').strip()
        mode = G.DnsMode()
        if getattr(st, 'dns_blocking_enabled', True) and endpoint.startswith('https://'):
            # SecureOnly : le mode « avec repli » de Chromium n'utilise pas un serveur DoH choisi
            # (vérifié : le domaine publicitaire restait résolu par le DNS du système).
            mode.secureMode = G.SecureDnsMode.SecureOnly
            mode.serverTemplates = [endpoint]
        else:
            mode.secureMode = G.SecureDnsMode.SystemOnly
        G.setDnsMode(mode)
    except Exception as exc:  # pragma: no cover
        print('DoH :', exc, file=sys.stderr)


def register_scheme() -> None:
    scheme = QWebEngineUrlScheme(QByteArray(b'pb'))
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme
                    | QWebEngineUrlScheme.Flag.LocalAccessAllowed
                    | QWebEngineUrlScheme.Flag.ContentSecurityPolicyIgnored)
    QWebEngineUrlScheme.registerScheme(scheme)


class App(QApplication):
    """macOS transmet les liens et les fichiers à ouvrir par un évènement, pas par la ligne de commande."""

    def __init__(self, argv):
        super().__init__(argv)
        self.on_open = None                 # posé quand la fenêtre est prête
        self.waiting: list[str] = []

    def event(self, ev):
        if ev.type() == QEvent.Type.FileOpen:
            targets = launch.targets_from_argv([ev.file() or bytes(ev.url().toEncoded().data()).decode('ascii')], os.getcwd())
            if self.on_open is None:
                self.waiting += targets
            elif targets:
                self.on_open(targets)
            return True
        return super().event(ev)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    register_scheme()
    app = App(argv)
    app.setApplicationName('Private Browser')
    app.setApplicationVersion(__version__)
    app.setDesktopFileName('private-browser')  # aussi utilisé par Qt Positioning
    targets = launch.targets_from_argv(argv[1:], os.getcwd())
    single = None
    if macos.MAC and os.environ.get('PB_MAC_CHECK'):
        return macos.check_app(os.environ['PB_MAC_CHECK'])
    if not os.environ.get('PB_QT_SELFTEST') and not os.environ.get('PB_MULTI_INSTANCE'):
        single = QtSingleInstance(gtkapp.BASE_DIR)
        if not single.acquire():
            # Une fenêtre est déjà ouverte : elle ouvre les adresses, cette copie s'arrête.
            if single.send(targets):
                return 0
            print("Private Browser déjà ouvert mais injoignable : ouverture d'une seconde fenêtre.")
            single = None
    apply_dns_settings()
    win = MainWindow(start_urls=targets)
    if single is not None:
        single.listen(win, win.open_from_launcher)
    win.show()
    app.on_open = win.open_from_launcher
    if app.waiting:
        app.on_open(app.waiting)
    if not os.environ.get('PB_QT_SELFTEST'):
        win.host.start_update_check()
        win.host.files_index_later()
    rc = selftest(app, win) if os.environ.get('PB_QT_SELFTEST') else app.exec()
    if single is not None:
        single.close()
    app.on_open = None
    win.dispose()
    del win
    return rc


class QtSingleInstance:
    """Instance unique (Windows, macOS, Linux) : QLockFile désigne la première fenêtre,
    QLocalServer (tube nommé sous Windows) reçoit les adresses des copies suivantes."""

    def __init__(self, base_dir):
        self.key = launch.instance_key(base_dir)
        self.lock = QLockFile(str(Path(base_dir) / f'{self.key}.lock'))
        self.lock.setStaleLockTime(0)       # verrou d'une copie arrêtée brutalement : repris
        self.server: QLocalServer | None = None
        self._buffers: dict = {}

    def acquire(self) -> bool:
        return self.lock.tryLock(0)

    def send(self, targets: list[str], timeout: float = 5.0) -> bool:
        import time
        if os.name == 'nt':
            try:                            # autorise la première fenêtre à passer au premier plan
                import ctypes
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
        payload = QByteArray(launch.encode_message(targets))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            sock = QLocalSocket()
            sock.connectToServer(self.key)
            if sock.waitForConnected(500):
                sock.write(payload)
                sock.waitForBytesWritten(2000)
                ok = sock.waitForReadyRead(3000) and bytes(sock.readAll().data()).startswith(b'ok')
                sock.disconnectFromServer()
                if ok:
                    return True
            time.sleep(0.2)
        return False

    def listen(self, parent, on_targets) -> None:
        srv = QLocalServer(parent)
        srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not srv.listen(self.key):
            QLocalServer.removeServer(self.key)    # reste d'une copie arrêtée brutalement (Unix)
            if not srv.listen(self.key):
                print('écoute des liens externes indisponible :', srv.errorString())
                return
        self.server = srv

        def on_new():
            while srv.hasPendingConnections():
                conn = srv.nextPendingConnection()
                self._buffers[conn] = b''
                conn.readyRead.connect(lambda c=conn: on_ready(c))
                conn.disconnected.connect(lambda c=conn: (self._buffers.pop(c, None), c.deleteLater()))

        def on_ready(conn):
            data = self._buffers.get(conn, b'') + bytes(conn.readAll().data())
            if len(data) > launch.MAX_MESSAGE:
                self._buffers.pop(conn, None)
                conn.abort()
                return
            self._buffers[conn] = data
            if not data.endswith(b'\n'):
                return
            targets = launch.decode_message(data)
            if targets is None:
                conn.abort()
                return
            conn.write(QByteArray(b'ok\n'))
            conn.flush()
            conn.disconnectFromServer()
            try:
                on_targets(targets)
            except Exception as e:
                print('open from launcher failed:', e)

        srv.newConnection.connect(on_new)

    def close(self) -> None:
        if self.server is not None:
            self.server.close()
            self.server = None
        self.lock.unlock()


def selftest(app: QApplication, win: MainWindow) -> int:
    """Ouvre quelques pages internes et vérifie qu'elles s'affichent (utilisé par la CI Windows)."""
    pages = ['pb://home', 'pb://play', 'pb://donate', 'pb://about', 'pb://play/flappy']
    pages += [p for p in os.environ.get('PB_QT_SELFTEST_EXTRA', '').split(',') if p]
    shots = os.environ.get('PB_QT_SHOTS', '')
    results: dict[str, str] = {}
    try:        # le menu ☰ doit se construire : il était cassé dans la 0.8.4
        menu_ok = len(win.host._main_menu()._build(win).actions()) >= 8
    except Exception as exc:
        menu_ok = False
        print('menu principal :', repr(exc))
    print('ok   ' if menu_ok else 'ECHEC', 'menu principal')

    def next_page():
        if not pages:
            ok = all(r == 'ok' for r in results.values()) and menu_ok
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
                results[u] = 'ok' if success and title and 'Erreur' not in title and 'Error' not in title else f'ECHEC({title!r})'
                if shots:
                    QTimer.singleShot(1500, lambda: (win.grab().save(str(Path(shots) / (
                        ''.join(c if c.isalnum() else '_' for c in u)[:60] + '.png'))), next_page()))
                else:
                    QTimer.singleShot(50, next_page)
            v.page().runJavaScript('document.title', 0, check)
        view.loadFinished.connect(done)
        view._pb_tab.load(url)

    QTimer.singleShot(1500, next_page)
    QTimer.singleShot(60000, lambda: (print('SELFTEST délai dépassé'), app.exit(2)))
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
