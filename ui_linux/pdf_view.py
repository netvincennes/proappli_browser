"""Affichage des PDF dans la version Linux avec pdf.js (WebKitGTK ne sait pas les afficher).

Un petit protocole interne, pb-pdf://, sert uniquement :
- les fichiers de pdf.js (dossier ui_linux/pdfjs) : pb-pdf://view/web/viewer.html…
- les PDF ouverts par le navigateur, chacun sous un identifiant secret : pb-pdf://view/doc/<id>/<nom>.pdf

Un PDF venant d'un site est d'abord téléchargé par WebKit (avec les cookies du site) dans un dossier
temporaire privé, effacé à la fermeture ; un fichier local est lu sur place.

Le protocole n'est pas déclaré « local » (WebKitGTK interdirait alors le worker de pdf.js) : un site web
ne peut pas y naviguer (pdf_navigation_ok), ne peut lire aucune réponse (CORS réservé au lecteur) et
ne connaît pas les identifiants des documents.
"""
from __future__ import annotations

import mimetypes
import os
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import quote, unquote, urlsplit

import gi

try:
    gi.require_version('Soup', '3.0')
except (AttributeError, ValueError):
    pass
from gi.repository import Gio, GLib, WebKit2  # noqa: E402

SCHEME = 'pb-pdf'
PDFJS_DIR = Path(__file__).resolve().parent / 'pdfjs'
PDF_TYPES = ('application/pdf', 'application/x-pdf')

_TYPES = {
    '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css',
    '.svg': 'image/svg+xml', '.png': 'image/png', '.gif': 'image/gif', '.json': 'application/json',
    '.ftl': 'text/plain', '.wasm': 'application/wasm', '.bcmap': 'application/octet-stream',
    '.pfb': 'application/octet-stream', '.ttf': 'font/ttf', '.icc': 'application/octet-stream',
}


def pdf_viewer_available() -> bool:
    return (PDFJS_DIR / 'web' / 'viewer.html').is_file()


class PdfViewMixin:
    """À mélanger dans PrivateBrowser (fenêtre GTK)."""

    _pdf_docs: Dict[str, dict]
    _pdf_contexts: set

    def _pdf_state(self):
        if not hasattr(self, '_pdf_docs'):
            self._pdf_docs = {}          # id -> {'path': str, 'src': adresse d'origine, 'temp': bool}
            self._pdf_contexts = set()
            self._pdf_pending = {}       # adresse -> onglet, PDF en cours de téléchargement pour affichage
            self._pdf_tmp = None
        return self._pdf_docs

    # --- protocole pb-pdf:// ---
    def pdf_install_scheme(self, context) -> None:
        """Déclare pb-pdf:// sur un contexte WebKit (une seule fois par contexte)."""
        self._pdf_state()
        if not pdf_viewer_available() or id(context) in self._pdf_contexts:
            return
        try:
            context.register_uri_scheme(SCHEME, self._pdf_on_request)
            sm = context.get_security_manager()
            sm.register_uri_scheme_as_secure(SCHEME)
            sm.register_uri_scheme_as_cors_enabled(SCHEME)   # modules JavaScript et worker de pdf.js
            self._pdf_contexts.add(id(context))
        except Exception as e:
            print('pdf viewer unavailable:', e)

    def _pdf_on_request(self, request, *_a) -> None:
        try:
            path = unquote(urlsplit(request.get_uri() or '').path or '').lstrip('/')
            if path.startswith('doc/'):
                parts = path.split('/')
                doc = self._pdf_state().get(parts[1] if len(parts) > 1 else '')
                if not doc or not os.path.isfile(doc['path']):
                    raise FileNotFoundError('document')
                self._pdf_send(request, doc['path'], 'application/pdf')
                return
            base = (PDFJS_DIR / 'web').parent.resolve()
            f = (PDFJS_DIR / path).resolve()
            if base not in f.parents or not f.is_file():
                raise FileNotFoundError(path)
            ctype = _TYPES.get(f.suffix.lower()) or mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
            self._pdf_send(request, str(f), ctype)
        except Exception as e:
            request.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), str(e), Gio.IOErrorEnum.NOT_FOUND))

    @staticmethod
    def _pdf_send(request, path: str, ctype: str) -> None:
        stream = Gio.File.new_for_path(path).read(None)
        size = os.path.getsize(path)
        try:
            # Modules JavaScript et worker de pdf.js : WebKit exige l'autorisation CORS, même pour
            # la même origine sur un protocole personnalisé. Seul le lecteur lui-même est autorisé.
            from gi.repository import Soup
            resp = WebKit2.URISchemeResponse.new(stream, size)
            headers = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
            headers.append('Content-Type', ctype)
            headers.append('Access-Control-Allow-Origin', f'{SCHEME}://view')
            headers.append('X-Content-Type-Options', 'nosniff')
            resp.set_http_headers(headers)
            resp.set_content_type(ctype)        # après les en-têtes, qui le remplaceraient sinon
            request.finish_with_response(resp)
        except (AttributeError, ImportError, ValueError):
            request.finish(stream, size, ctype)     # WebKitGTK ancien : sans en-têtes

    # --- ouverture ---
    def pdf_register(self, path: str, src: str, temp: bool = False) -> str:
        """Enregistre un fichier PDF et renvoie l'adresse du lecteur qui l'affiche."""
        docs = self._pdf_state()
        token = secrets.token_urlsafe(18)
        docs[token] = {'path': path, 'src': src, 'temp': temp}
        name = quote(os.path.basename(path) or 'document.pdf')
        file_url = f'{SCHEME}://view/doc/{token}/{name}'
        return f'{SCHEME}://view/web/viewer.html?file={quote(file_url, safe="")}'

    def pdf_navigation_ok(self, tab, url: str) -> bool:
        """Navigation vers pb-pdf:// : seulement celle demandée par le navigateur, ou depuis le lecteur."""
        if getattr(tab, '_pdf_allowed', '') == url:
            return True
        return (tab.webview.get_uri() or '').startswith(f'{SCHEME}://')

    def _pdf_load(self, tab, viewer: str) -> None:
        tab._pdf_allowed = viewer
        tab.webview.load_uri(viewer)

    def pdf_display_uri(self, viewer_url: str) -> str:
        """Adresse à montrer dans la barre d'adresse : celle du PDF d'origine."""
        try:
            from urllib.parse import parse_qs
            file_url = parse_qs(urlsplit(viewer_url).query).get('file', [''])[0]
            token = urlsplit(file_url).path.split('/')[2]
            return self._pdf_state()[token]['src']
        except Exception:
            return viewer_url

    def _pdf_temp_dir(self) -> Path:
        self._pdf_state()
        if self._pdf_tmp is None:
            base = os.environ.get('XDG_RUNTIME_DIR') or None
            self._pdf_tmp = tempfile.mkdtemp(prefix='pb-pdf-', dir=base if base and os.path.isdir(base) else None)
            os.chmod(self._pdf_tmp, 0o700)
        return Path(self._pdf_tmp)

    def pdf_cleanup(self) -> None:
        if getattr(self, '_pdf_tmp', None):
            shutil.rmtree(self._pdf_tmp, ignore_errors=True)
            self._pdf_tmp = None

    def pdf_handle_response(self, tab, decision) -> bool:
        """Réponse PDF reçue dans un onglet : affichée avec pdf.js. True si prise en charge."""
        if not pdf_viewer_available():
            return False
        resp = decision.get_response()
        if resp is None:
            return False
        try:        # PDF dans un cadre (iframe) : on ne remplace pas toute la page
            if not decision.is_main_frame_main_resource():
                return False
        except AttributeError:
            pass
        mime = (resp.get_mime_type() or '').split(';')[0].strip().lower()
        uri = resp.get_uri() or ''
        if mime not in PDF_TYPES and not (mime in ('application/octet-stream', 'binary/octet-stream')
                                           and urlsplit(uri).path.lower().endswith('.pdf')):
            return False
        # « Content-Disposition: attachment » : le site veut un téléchargement, on le respecte.
        try:
            disp = (resp.get_http_headers().get_one('Content-Disposition') or '').lower()
        except Exception:
            disp = ''
        if disp.startswith('attachment'):
            return False
        self.pdf_install_scheme(tab.context)
        if uri.startswith('file://'):
            try:
                path = GLib.filename_from_uri(uri)[0]
            except Exception:
                return False
            decision.ignore()
            viewer = self.pdf_register(path, uri)
            GLib.idle_add(lambda: (self._pdf_load(tab, viewer), False)[1])
            return True
        self._pdf_state()
        self._pdf_pending[uri] = tab
        decision.download()
        return True

    def pdf_take_download(self, download) -> bool:
        """Appelé au début d'un téléchargement : True si c'est un PDF à afficher (pas un vrai téléchargement)."""
        self._pdf_state()
        uri = download.get_request().get_uri() or ''
        tab = self._pdf_pending.pop(uri, None)
        if tab is None:
            return False
        name = os.path.basename(unquote(urlsplit(uri).path)).replace('\x00', '')[-120:] or 'document.pdf'
        if not name.lower().endswith('.pdf'):
            name += '.pdf'
        folder = self._pdf_temp_dir() / secrets.token_hex(6)     # un dossier par PDF : on garde son vrai nom
        folder.mkdir(mode=0o700)
        target = folder / name

        def decide(dl, _suggested):
            dl.set_allow_overwrite(True)
            dl.set_destination(GLib.filename_to_uri(str(target), None))
            return True

        def failed(_dl, error):
            if not error.matches(WebKit2.DownloadError.quark(), WebKit2.DownloadError.CANCELLED_BY_USER):
                print('pdf download failed:', error.message)
            state['failed'] = True

        def finished(_dl):
            if state.get('failed') or not target.is_file():
                return
            viewer = self.pdf_register(str(target), uri, temp=True)
            try:
                self._pdf_load(tab, viewer)
            except Exception as e:
                print('pdf open failed:', e)

        state: dict = {}
        download.connect('decide-destination', decide)
        download.connect('failed', failed)
        download.connect('finished', finished)
        return True
