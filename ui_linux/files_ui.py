"""Page pb://files : les fichiers de l'utilisateur (dossier proappli) — liens, projets, livres, images… —,
la recherche dans tout le dossier et les questions à l'IA locale sur un projet. Partagée par les versions GTK et Qt."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from gi.repository import GLib

from core import i18n
from core import ai, bookmarks as BM, engine, userfiles as UF
from core.media_server import IMAGE
from core.books import BOOK_SUFFIXES, esc
from core.downloads import RISKY_SUFFIXES
from core.memory import HTML_SUFFIXES, TEXT_SUFFIXES, Memory, snippet

VIEWABLE = HTML_SUFFIXES | {'.pdf', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.mp4', '.webm', '.mp3', '.ogg', '.oga', '.wav', '.flac', '.m4a'}
SYSTEM_OPEN = {'.docx', '.doc', '.odt', '.ods', '.odp', '.xls', '.xlsx', '.ppt', '.pptx', '.rtf', '.mkv', '.avi', '.mov', '.bmp', '.tif', '.tiff', '.zip'}
MAX_ROWS = 500
OPEN_ALL = 15
FILES_CSS = """
.files{list-style:none;padding:0;margin:10px 0}.files li{display:flex;gap:10px;align-items:center;padding:8px 4px;border-bottom:1px solid var(--border)}
.files .t{flex:1;min-width:0;overflow-wrap:anywhere}.files .t a{font-weight:600}.files small{color:var(--muted);display:block}
#answer{white-space:pre-wrap;line-height:1.6}#answer:empty{display:none}
"""
FILES_JS = """
window.__pbAsk=function(d){if(d.key!==KEY)return;var o=document.getElementById('answer');if(!o)return;if(d.text)o.textContent=d.text;
 if(d.src!==undefined)document.getElementById('sources').innerHTML=d.src;
 if(d.done){say(d.msg);if(!d.err&&(document.activeElement===document.body||document.activeElement.id==='b-ask')){o.tabIndex=-1;o.focus()}}
 else if(d.msg)say(d.msg)};
"""


class FilesMixin:
    """À mélanger dans PrivateBrowser. L'interface fournit _ui_pick_folder, _ui_pick_files, _ui_trash, _ui_confirm, _dl_open_path."""

    def _tf(self, fr: str, en: str) -> str:
        return i18n.pick(self._effective_lang(), fr, en)

    def _memory(self) -> Memory:
        if getattr(self, '_mem', None) is None:
            self._mem = Memory(self.base_dir)
            self._mem_busy = self._mem_again = False
            self._files_flash = self._files_focus = ''
            self._files_ai = ai.Asker()
        return self._mem

    def files_first_run(self) -> bool:
        """Faut-il proposer le dossier au démarrage ? Une seule fois."""
        d = UF.read_config(self.base_dir)
        if d.get('root') or d.get('asked'):
            return False
        try:
            UF.write_json(UF._config(self.base_dir), {**d, 'asked': True})
        except OSError:
            return False
        return True

    def private_refused(self) -> bool:
        """Navigation privée : rien n'est gardé. Dit pourquoi, et renvoie True."""
        tab = self.current_tab()
        if tab is None or not getattr(tab, 'private', False):
            return False
        self._message(self._tf('Onglet privé', 'Private tab'),
                      self._tf('En navigation privée, rien n’est enregistré : ni marque-page, ni livre, ni fichier. Utilisez un onglet normal.',
                               'In private browsing nothing is saved: no bookmark, book or file. Use a normal tab.'))
        return True

    # --- index, en arrière-plan ---------------------------------------------------------------------
    def files_refresh_index(self, then=None) -> None:
        mem = self._memory()
        if self._mem_busy:
            self._mem_again = True
            if then:
                threading.Thread(target=then, daemon=True).start()
            return
        self._mem_busy = True

        def work():
            try:
                while True:
                    self._mem_again = False
                    mem.update()
                    if then:
                        then()
                    model = ai.embed_model()
                    while model and not self._mem_again:
                        while self._studio()['run']:        # l'IA travaille pour l'utilisateur : elle d'abord
                            time.sleep(1)
                        start = time.monotonic()
                        if not mem.embed_step(model):
                            break
                        time.sleep(max(0.4, (time.monotonic() - start) / 2))    # laisser respirer l'ordinateur
                    if not self._mem_again:
                        break
            except Exception as e:
                print('files index:', type(e).__name__, e)
            finally:
                self._mem_busy = False
        threading.Thread(target=work, daemon=True).start()

    def files_index_later(self, seconds: int = 60) -> None:
        """Au démarrage : reprend, un peu plus tard, la lecture des nouveaux livres et documents."""
        def run():
            try:
                if UF.available(self.base_dir):
                    self.files_refresh_index()
            except Exception as e:
                print('files index:', repr(e))
            return False
        GLib.timeout_add(seconds * 1000, run)

    # --- chargement -------------------------------------------------------------------------------
    def files_load(self, tab, url: str) -> None:
        self._memory()
        q = parse_qs(urlsplit(url).query, keep_blank_values=True)
        keep = {k: q[k][0][:1000] for k in ('d', 'q', 's', 'edit', 'place', 'links') if q.get(k) and q[k][0]}
        tab._internal_uri = 'pb://files' + ('?' + urlencode(keep) if keep else '')
        tab.webview.load_html(self.render_files_page(self._effective_lang() or 'fr', q), None)

    def _files_go(self, msg='', focus='', url='') -> None:
        self._memory()
        self._files_flash, self._files_focus = msg, focus
        tab = self.current_tab()
        if tab is not None:
            cur = str(getattr(tab, '_internal_uri', '') or '')
            tab.load(url or (cur if cur.startswith('pb://files') else 'pb://files'))

    def _files_js(self, uri: str, js: str) -> None:
        """Lance du JavaScript dans la page, une fois chargée (sinon le chargement serait annulé)."""
        def send(left):
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '') == uri:
                    loading = getattr(t.webview, 'is_loading', None)
                    if loading and loading():
                        if left > 0:
                            GLib.timeout_add(150, send, left - 1)
                        return False
                    t.webview.run_javascript(js, None, None, None)
            return False
        GLib.timeout_add(80, send, 60)

    @staticmethod
    def _js(name: str, data: dict) -> str:
        return f'window.{name}&&window.{name}(' + json.dumps(data).replace('</', '<\\/') + ');'

    # --- actions ----------------------------------------------------------------------------------
    def handle_files_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('uf-'):
            return False
        try:
            self._files_action(action[3:], lambda k: (qs.get(k) or [''])[0])
        except UF.FilesUnavailable as e:
            self._message(self._tf('Mes fichiers', 'My files'), self._tf(str(e), f'Your files folder was not found: {e.path}. Reconnect the drive, or choose another folder in pb://files.'))
        except OSError as e:
            self._message(self._tf('Mes fichiers', 'My files'), e.strerror or str(e))
        except Exception as e:
            print('files action failed:', action, repr(e))
            self._message(self._tf('Mes fichiers', 'My files'), self._tf('Cette action a échoué : ', 'This action failed: ') + repr(e)[:200])
        return True

    def _files_page(self, rel: str) -> str:
        return 'pb://files' + ('?' + urlencode({'d': rel}) if rel else '')

    def _files_action(self, action, get) -> None:
        tr = self._tf
        self._memory()
        if action == 'later':
            self._files_go(url='pb://home')
            return
        if action in ('setup', 'choose'):
            chosen = None
            if action == 'choose':
                chosen = self._ui_pick_folder(tr('Où ranger vos fichiers ?', 'Where should your files go?'))
                if not chosen:
                    return
            self._files_setup(chosen)
            return
        if action == 'embed':
            self._files_install_model()
            return
        if action == 'stop':
            self._files_ai.stop()
            return
        if action == 'ask':
            self._files_ask(get('q').strip()[:1000], get('s'), get('m'))
            return
        rel = get('p').strip('/')
        path = UF.resolve(self.base_dir, rel)
        if action == 'open':
            self._files_open(path, rel)
        elif action == 'show':
            self._dl_open_path(path if path.is_dir() else path.parent)
        elif action == 'openall':
            links = [b for b in BM.load_bookmarks(self.base_dir) if 'bookmarks/' + b.folder == rel or (rel == 'bookmarks' and not b.folder)][:OPEN_ALL]
            if len(links) > 5 and not self._ui_confirm(tr('Tout ouvrir ?', 'Open all?'), tr(f'{len(links)} onglets vont s’ouvrir.', f'{len(links)} tabs will open.')):
                return
            for b in links:
                self.new_tab(b.url)
        elif self.private_refused():
            return
        elif action == 'link':
            url = get('url').strip()
            if not url:
                raise OSError(tr('Donnez l’adresse du site.', 'Enter the site address.'))
            if not url.lower().startswith(('http://', 'https://', 'pb://', 'file://')):
                url = 'https://' + url
            BM.add_bookmark(self.base_dir, get('title').strip() or url, url, rel.partition('/')[2])
            self._files_done(tr('Lien ajouté.', 'Link added.'), rel)
        elif action == 'folder':
            name = UF.clean_name(get('name'), '')
            if not name:
                raise OSError(tr('Donnez un nom.', 'Enter a name.'))
            if rel == 'documents':
                new = UF.new_project(self.base_dir, name)
                self._files_done(tr(f'Projet « {name} » créé.', f'Project “{name}” created.'), new)
            else:
                new = path / name
                if new.exists():
                    raise OSError(tr(f'« {name} » existe déjà.', f'“{name}” already exists.'))
                new.mkdir()
                self._files_done(tr(f'Dossier « {name} » créé.', f'Folder “{name}” created.'), f'{rel}/{name}'.strip('/'))
        elif action == 'sort':
            on = UF.read_config(self.base_dir).get('sort') is False
            UF.set_option(self.base_dir, 'sort', on)
            self._files_done(tr('Téléchargements rangés par type.', 'Downloads sorted by type.') if on else tr('Téléchargements dans leur dossier habituel.', 'Downloads go to their usual folder.'), '')
        elif action == 'add':
            n = 0
            for f in self._ui_pick_files(tr('Ajouter des fichiers', 'Add files')) or []:
                src = Path(f)
                if src.is_file():
                    UF.copy_checked(src, UF.free_path(path, UF.clean_name(src.name)))
                    n += 1
            if n:
                self._files_done(tr(f'{n} fichier(s) copié(s). Les originaux restent à leur place.', f'{n} file(s) copied. The originals stay where they are.'), rel)
        elif action in ('rename', 'move', 'trash'):
            if '/' not in rel or rel == 'bookmarks/' + UF.DAILY or rel == 'books/library.json':
                raise OSError(tr('Ce dossier est nécessaire au navigateur.', 'The browser needs this folder.'))
            if not path.exists():
                raise OSError(tr('Ce fichier n’existe plus.', 'This file no longer exists.'))
            parent = rel.rpartition('/')[0]
            self._files_release(path)
            if action == 'rename':
                suffix = '' if path.is_dir() else path.suffix
                name = UF.clean_name(get('name'), '')
                if suffix and name.lower().endswith(suffix.lower()):
                    name = name[:-len(suffix)].rstrip(' .')
                if not name:
                    raise OSError(tr('Donnez un nom.', 'Enter a name.'))
                target = path.with_name(name + suffix)
                if target.exists() and target.name.casefold() != path.name.casefold():
                    raise OSError(tr(f'« {name} » existe déjà ici.', f'“{name}” already exists here.'))
                os.rename(path, target)
                self._files_done(tr('Renommé.', 'Renamed.'), parent)
            elif action == 'move':
                to = UF.resolve(self.base_dir, get('to'))
                if not to.is_dir() or to == path or path in to.parents:
                    raise OSError(tr('Ce déplacement est impossible.', 'This move is not possible.'))
                if to != path.parent:
                    shutil.move(str(path), str(UF.free_path(to, path.name)))
                self._files_done(tr('Déplacé dans ', 'Moved to ') + get('to') + '.', parent)
            else:
                name = path.stem if path.is_file() else path.name
                if not self._ui_confirm(tr('Mettre à la corbeille ?', 'Move to trash?'), name + (tr('\n\nLe dossier et tout son contenu.', '\n\nThe folder and everything in it.') if path.is_dir() else '')):
                    return
                if not self._ui_trash(path):
                    raise OSError(tr('La corbeille n’est pas disponible sur ce disque. Rien n’a été supprimé.', 'The trash is not available on this drive. Nothing was deleted.'))
                self._files_done(tr('Mis à la corbeille.', 'Moved to trash.'), parent)

    def _files_release(self, path) -> None:
        """Ferme le livre ouvert : Windows refuse de déplacer un fichier utilisé."""
        lib = getattr(self, '_book_lib', None)
        it = lib.get(lib._open[0]) if lib is not None and lib._open[0] else None
        if it:
            lib._close(it)

    def _files_done(self, msg: str, rel: str) -> None:
        if getattr(self, '_book_lib', None) is not None:
            self._book_lib.sync()
        self._refresh_bookmarks_sidebar()
        self.files_refresh_index()
        self._files_go(msg, 'h-list', self._files_page(rel))

    def _files_setup(self, chosen) -> None:
        tr = self._tf
        old = UF.app_dir(self.base_dir)
        r = UF.setup(self.base_dir, chosen)
        self._book_lib = None                   # relue dans le nouveau dossier
        if old != UF.app_dir(self.base_dir):
            self._memory().clear()
        self._refresh_bookmarks_sidebar()
        self.files_refresh_index()
        msg = tr(f'Dossier prêt : {r["root"]}. {r["bookmarks"]} lien(s) et {r["books"]} livre(s) copiés.',
                 f'Folder ready: {r["root"]}. {r["bookmarks"]} link(s) and {r["books"]} book(s) copied.')
        if r['skipped']:
            msg += tr(f' {r["skipped"]} lien(s) dangereux laissé(s) de côté.', f' {r["skipped"]} unsafe link(s) left out.')
        self._files_go(msg, 'h-list', 'pb://files')

    def fav_open(self, kind: str, url: str) -> None:
        """Ouvre une ligne du panneau « Favoris » (voir core.favtree)."""
        try:
            if kind == 'file':
                self._files_open(UF.resolve(self.base_dir, url), url)
            elif kind in ('bookmark', 'page') and url:
                self.open_url(url)
        except OSError as e:
            self._message(self._tf('Favoris', 'Favourites'), e.strerror or str(e))

    def _files_open(self, path: Path, rel: str) -> None:
        tr, suffix = self._tf, path.suffix.lower()
        if path.is_dir():
            self._files_go(url=self._files_page(rel), focus='h-list')
        elif not path.is_file():
            raise OSError(tr('Ce fichier n’existe plus.', 'This file no longer exists.'))
        elif suffix == '.url':
            d = BM.read_url_file(path)
            if not d:
                raise OSError(tr('Ce lien est vide ou dangereux : il n’a pas été ouvert.', 'This link is empty or unsafe: it was not opened.'))
            self.open_url_in_new_tab(d['url'])
        elif rel.startswith('books/') and suffix in BOOK_SUFFIXES:
            lib = self._books()
            lib.sync()
            it = next((x for x in lib.items if x.get('file') == rel[6:]), None)
            if it is None:
                raise OSError(tr('Ce livre ne peut pas être lu.', 'This book cannot be read.'))
            self.open_url_in_new_tab(self._book_link(it))
        elif suffix in ('.epub', '.epubx'):
            if not self.private_refused():
                self.books_open_file(path)
        elif self.is_study(path):
            self.open_url_in_new_tab(self.study_url(rel))
        elif self.is_quiz(path):
            self.open_url_in_new_tab('pb://quiz?' + urlencode({'p': rel}))
        elif rel.startswith('images/') and suffix in IMAGE:
            self.open_url_in_new_tab('pb://images?' + urlencode({'p': rel}))
        elif self.media_page(rel):
            self.open_url_in_new_tab(self.media_page(rel))
        elif suffix in TEXT_SUFFIXES:
            self.text_open_file(path)
        elif suffix in VIEWABLE:
            self.open_url_in_new_tab(path.as_uri())
        elif suffix in SYSTEM_OPEN and suffix not in RISKY_SUFFIXES:
            self._dl_open_path(path)
        else:                                   # programme ou type inconnu : jamais lancé d'ici
            self._dl_open_path(path.parent)
            self._announce(tr('Type de fichier inconnu : son dossier est ouvert.', 'Unknown file type: its folder is open.'))

    # --- IA ---------------------------------------------------------------------------------------
    def _files_install_model(self) -> None:
        tr = self._tf
        built = engine.supported()
        size = (f'{engine.missing(engine.EMBED) * 1000:.0f} Mo' if built else ai.EMBED_SIZE)
        size_en = size.replace('Mo', 'MB')
        if not built and not ai.running():
            raise OSError(tr('Le programme Ollama n’est pas installé ou pas démarré (ollama.com).', 'Ollama is not installed or not running (ollama.com).'))
        if not self._ui_confirm(tr('Installer la recherche par le sens ?', 'Install search by meaning?'),
                                tr(f'Un petit programme d’IA ({ai.EMBED_MODEL}, {size}) sera téléchargé. Il fonctionne ensuite sur cet ordinateur, sans Internet.',
                                   f'A small AI model ({ai.EMBED_MODEL}, {size_en}) will be downloaded. It then runs on this computer, offline.')):
            return
        uri = str(getattr(self.current_tab(), '_internal_uri', ''))

        def tell(text):
            GLib.idle_add(lambda: self._files_js(uri, 'say(' + json.dumps(text) + ')') and False)

        def work():
            try:
                progress = lambda pc: tell(tr(f'Téléchargement : {pc} %', f'Download: {pc}%'))  # noqa: E731
                if built:
                    engine.install([engine.EMBED], progress)
                else:
                    ai.pull(ai.EMBED_MODEL, progress)
                tell(tr('Installé. Vos fichiers sont en cours de lecture.', 'Installed. Your files are being read.'))
                self.files_refresh_index()
            except Exception as e:
                tell(tr('Échec du téléchargement : ', 'Download failed: ') + str(e)[:150])
        tell(tr('Téléchargement commencé…', 'Download started…'))
        threading.Thread(target=work, daemon=True).start()

    def _files_ask(self, question, scope, model) -> None:
        tr = self._tf
        if not question:
            raise OSError(tr('Écrivez d’abord votre question.', 'Type your question first.'))
        known = ai.models()
        if not known:
            raise OSError(self._ai_none())
        model, lang = model if model in known else ai.default(known), self._effective_lang() or 'fr'
        uri, mem, asker = str(getattr(self.current_tab(), '_internal_uri', '')), self._memory(), self._files_ai

        def push(**d):
            def run():
                if not any(str(getattr(t, '_internal_uri', '')) == uri for t in getattr(self, '_tabs', [])):
                    asker.stop()                # page quittée : inutile de continuer à calculer
                else:
                    self._files_js(uri, self._js('__pbAsk', {'key': uri, **d}))
                return False
            GLib.idle_add(run)

        def work():
            try:
                passage, used = mem.passage(question, scope, ai.embed_model())
            except Exception as e:
                push(done=True, err=True, msg=str(e)[:200])
                return
            if not passage:
                push(done=True, err=True, msg=tr('Rien trouvé dans vos fichiers sur ce sujet.', 'Nothing found in your files on this subject.'))
                return
            push(src=self.sign_internal_html('<p>' + esc(tr('D’après vos fichiers :', 'From your files:')) + '</p>' + self._files_hits(used, '')),
                 msg=tr('L’IA lit vos fichiers… cela peut prendre une minute.', 'The AI is reading your files… this may take a minute.'))
            system, message = ai.prompt('ask', passage, question, lang)
            asker.ask(model, system, message, lambda t: push(text=t),
                      lambda err: push(done=True, err=bool(err), msg=tr('L’IA a échoué : ', 'The AI failed: ') + err if err else tr('Réponse prête.', 'Answer ready.')))
        threading.Thread(target=work, daemon=True).start()

    # --- page -------------------------------------------------------------------------------------
    def _files_names(self) -> dict:
        tr = self._tf
        return {'bookmarks': '🔖 ' + tr('Liens', 'Links'), 'documents': '📂 ' + tr('Projets', 'Projects'), 'books': '📖 ' + tr('Livres', 'Books'),
                'images': '🖼 ' + tr('Images', 'Images'), 'videos': '🎬 ' + tr('Vidéos', 'Videos'), 'music': '🎵 ' + tr('Musique', 'Music'),
                'webpages': '🌐 ' + tr('Pages web', 'Web pages'), 'databases': '🗄 ' + tr('Bases de données', 'Databases')}

    @staticmethod
    def _files_act(action: str, rel: str) -> str:
        return f"pb://action/uf-{action}?p={quote(rel, safe='')}"

    def _files_hits(self, hits, query) -> str:
        names = self._files_names()
        rows = []
        for h in hits:
            top, _, rest = h['rel'].partition('/')
            where = names.get(top, top) + (' › ' + rest.rpartition('/')[0] if '/' in rest else '')
            rows.append(f"<li><div class='t'><a href='{self._files_act('open', h['rel'])}'>{esc(h['title'])}</a>"
                        f"<small>{esc(where)}</small>{esc(snippet(h['text'], query)) if query else ''}</div></li>")
        return f"<ul class='files'>{''.join(rows)}</ul>"

    def render_files_page(self, lang: str = 'fr', query=None) -> str:
        tr = self._tf
        self._memory()
        get = lambda k: ((query or {}).get(k) or [''])[0]  # noqa: E731
        app = UF.app_dir(self.base_dir)
        head = [self._local_nav(lang, 'files'), f"<h1>{esc(tr('Mes fichiers', 'My files'))}</h1><p id='status' role='status'></p>"]
        if get('links'):
            body = self.links_html()
        elif app is None or get('place'):
            body = self._files_place(app)
        elif not app.is_dir():
            body = (f"<section class='box'><h2>{esc(tr('Dossier introuvable', 'Folder not found'))}</h2>"
                    f"<p>{esc(tr('Votre dossier est ici, mais il ne répond pas :', 'Your folder is here, but it is not available:'))} <strong>{esc(str(app))}</strong></p>"
                    f"<p>{esc(tr('Rebranchez le disque ou la clé USB, puis rechargez cette page (F5). Rien n’a été effacé par le navigateur.', 'Reconnect the drive, then reload this page (F5). The browser deleted nothing.'))}</p>"
                    f"<div class='acts'>{self._book_btn('uf-choose', tr('Choisir un autre dossier', 'Choose another folder'))}</div></section>")
        else:
            try:
                rel = get('edit') or get('d')
                path = UF.resolve(self.base_dir, rel)
                rel = '/'.join(p for p in rel.split('/') if p)
                if not path.exists() or (path.is_file() and not get('edit')):
                    rel, path = '', app
            except OSError:
                rel, path = '', app
            if get('edit') and '/' in rel:
                body = self._files_edit(app, path, rel)
            else:
                body = self._files_find(get('q').strip()[:200], get('s') or self._files_scope(rel)) + self._files_list(app, path, rel)
                self.files_refresh_index()
        flash, focus = self._files_flash, self._files_focus
        self._files_flash = self._files_focus = ''
        self._books()                           # variables partagées avec la page des livres
        self._book_flash, self._book_focus = flash, focus
        key = 'pb://files' + ('?' + urlencode({k: get(k)[:1000] for k in ('d', 'q', 's', 'edit', 'place', 'links') if get(k)}) if any(get(k) for k in ('d', 'q', 's', 'edit', 'place', 'links')) else '')
        script = 'var KEY=' + json.dumps(key).replace('pb://', 'pb:"+"//').replace('<', '\\u003c') + ';' + FILES_JS
        return self._books_html(lang, tr('Mes fichiers', 'My files'), ''.join(head) + body, script, FILES_CSS)

    def _files_place(self, app) -> str:
        tr = self._tf
        here = UF.default_root(self.base_dir)
        if app is None:
            title = tr('Un dossier pour toutes vos affaires', 'One folder for all your things')
            intro = tr('Vos livres, vos liens, vos projets et vos images seront rangés dans un vrai dossier, facile à ouvrir et à sauvegarder. '
                       'Il est commun à tous vos profils. Vos clés et vos mots de passe n’y sont jamais mis.',
                       'Your books, links, projects and images will be kept in a real folder, easy to open and back up. '
                       'All your profiles share it. Your keys and passwords are never put there.')
            keep = tr('Vos livres et vos liens actuels y seront copiés. Les anciens restent en place, comme sauvegarde.',
                      'Your current books and links will be copied there. The old ones stay in place as a backup.')
            btns = (self._book_btn('uf-setup', tr('Utiliser ce dossier (conseillé)', 'Use this folder (recommended)'), cls='main', ident='b-setup')
                    + self._book_btn('uf-choose', tr('Choisir un autre endroit…', 'Choose another place…'))
                    + self._book_btn('uf-later', tr('Plus tard', 'Later')))
        else:
            here = app.parent
            title = tr('Emplacement de vos fichiers', 'Where your files are')
            intro = tr('Vous pouvez les mettre ailleurs, par exemple sur un autre disque.', 'You can put them elsewhere, for example on another drive.')
            keep = tr('Vos livres et vos liens seront copiés dans le nouveau dossier. Pour vos projets, images et autres fichiers, copiez vous-même '
                      'le dossier « monapp » avant de changer. L’ancien dossier n’est pas effacé.',
                      'Your books and links will be copied to the new folder. For projects, images and other files, copy the “monapp” folder yourself first. '
                      'The old folder is not deleted.')
            btns = self._book_btn('uf-choose', tr('Choisir un autre endroit…', 'Choose another place…')) + f"<a class='btn' href='pb://files'>{esc(tr('Retour', 'Back'))}</a>"
        return (f"<section class='box' aria-labelledby='h-place'><h2 id='h-place'>{esc(title)}</h2><p>{esc(intro)}</p>"
                f"<p>{esc(tr('Dossier :', 'Folder:'))} <strong>{esc(str(here))}</strong></p><p>{esc(keep)}</p><div class='acts'>{btns}</div></section>")

    @staticmethod
    def _files_scope(rel: str) -> str:
        parts = rel.split('/')
        return 'projet:' + parts[1] if parts[0] == 'documents' and len(parts) > 1 else (parts[0] if rel else '')

    def _files_find(self, q: str, scope: str) -> str:
        tr, names, mem = self._tf, self._files_names(), self._memory()
        opts = [('', tr('Tout le dossier', 'The whole folder'))] + [(k, v) for k, v in names.items()]
        opts += [('projet:' + p, tr('Projet : ', 'Project: ') + p) for p in UF.projects(self.base_dir)]
        sel = ''.join(f"<option value='{esc(v)}'{' selected' if v == scope else ''}>{esc(n)}</option>" for v, n in opts)
        out = (f"<section class='box' aria-labelledby='h-find'><h2 id='h-find'>{esc(tr('Chercher dans mes fichiers', 'Search my files'))}</h2>"
               f"<form action='pb://files' method='get' role='search'><div class='fields'><div class='big'><label for='q'>{esc(tr('Mots ou question', 'Words or question'))}</label>"
               f"<input type='text' id='q' name='q' required maxlength='200' value='{esc(q)}'></div>"
               f"<div><label for='s'>{esc(tr('Où', 'Where'))}</label><select id='s' name='s'>{sel}</select></div>"
               f"<button type='submit'>{esc(tr('Chercher', 'Search'))}</button></div></form>")
        if q:
            try:
                hits = mem.search(q, scope, 20, ai.embed_model())
            except Exception as e:
                print('files search:', repr(e))
                hits = []
            n = len(hits)
            title = tr(f'{n} résultat(s) pour « {q} »', f'{n} result(s) for “{q}”')
            self._files_flash = self._files_flash or title
            self._files_focus = self._files_focus or 'h-res'
            out += f"<h3 id='h-res'>{esc(title)}</h3>" + (self._files_hits(hits, q) if hits else f"<p>{esc(tr('Essayez un autre mot, ou « Tout le dossier ».', 'Try another word, or “The whole folder”.'))}</p>")
            known = ai.models()
            if known:
                pick = ''.join(f'<option>{esc(m)}</option>' for m in known)
                out += (f"<form action='pb://action/uf-ask' method='get'><input type='hidden' name='q' value='{esc(q)}'><input type='hidden' name='s' value='{esc(scope)}'>"
                        f"<div class='fields'><div><label for='m'>{esc(tr('IA de cet ordinateur', 'AI on this computer'))}</label><select id='m' name='m'>{pick}</select></div>"
                        f"<button type='submit' id='b-ask' class='btn'>{esc(tr('Demander à l’IA, d’après mes fichiers', 'Ask the AI, from my files'))}</button>"
                        f"{self._book_btn('uf-stop', tr('Arrêter l’IA', 'Stop the AI'))}</div></form>"
                        f"<p class='note'>{esc(tr('L’IA locale n’envoie rien sur Internet. Elle peut se tromper : vérifiez dans les fichiers cités.', 'The local AI sends nothing to the Internet. It can be wrong: check the files it cites.'))}</p>"
                        f"<div id='answer' role='region' aria-label='{esc(tr('Réponse', 'Answer'))}'></div><div id='sources'></div>")
        try:
            st = mem.stats()
        except Exception:
            st = {'files': 0, 'chunks': 0, 'vectors': 0}
        if ai.embed_model():
            left = st['chunks'] - st['vectors']
            info = tr('Recherche par les mots et par le sens.', 'Search by words and by meaning.') + (
                tr(f' Lecture en cours : encore {left} passages.', f' Reading in progress: {left} passages left.') if left > 0 else '')
            out += f"<p class='note'>{esc(info)}</p>"
        elif engine.supported() or ai.models() or ai.running():
            size = f'{engine.missing(engine.EMBED) * 1000:.0f} Mo' if engine.supported() else ai.EMBED_SIZE
            out += (f"<p class='note'>{esc(tr('Recherche par les mots. Pour trouver aussi par le sens (« voiture » trouve « automobile ») :', 'Search by words. To also search by meaning (“car” finds “automobile”):'))} "
                    f"{self._book_btn('uf-embed', tr(f'Installer ({size})', 'Install (' + size.replace('Mo', 'MB') + ')'))}</p>")
        return out + '</section>'

    def _files_list(self, app: Path, path: Path, rel: str) -> str:
        tr, names = self._tf, self._files_names()
        parts = rel.split('/') if rel else []
        label = lambda i: names.get(parts[0], parts[0]) if i == 0 else parts[i]  # noqa: E731
        tabs = ''.join(f"<a class='btn'{' aria-current=' + chr(39) + 'page' + chr(39) if parts and parts[0] == k else ''} href='{esc_url(self._files_page(k))}'>{esc(v)}</a>"
                       for k, v in names.items() if (app / k).is_dir() and (k != 'databases' or any((app / k).iterdir())))
        tabs += f"<a class='btn' href='pb://files?links=1'>☁ {esc(tr('Liens partagés et envoi', 'Shared links and sending'))}</a>"
        crumbs = f"<a href='pb://files'>{esc(tr('Mes fichiers', 'My files'))}</a>" + ''.join(
            f" › <a href='{esc_url(self._files_page('/'.join(parts[:i + 1])))}'>{esc(label(i))}</a>" for i in range(len(parts)))
        try:
            entries = [x for x in path.iterdir() if not x.name.startswith('.') and not x.is_symlink()]
        except OSError:
            entries = []
        if rel == 'books':
            entries = [x for x in entries if x.name != 'library.json']
        if not rel:
            entries = [x for x in entries if x.name not in names]
        entries.sort(key=lambda x: (not x.is_dir(), x.name.casefold()))
        if parts and parts[0] == 'bookmarks':       # ordre choisi par l'utilisateur
            rank = {b.path: i for i, b in enumerate(BM.load_bookmarks(self.base_dir))}
            entries.sort(key=lambda x: (not x.is_dir(), rank.get(x.relative_to(app / 'bookmarks').as_posix(), 10 ** 6), x.name.casefold()))
        rows, links = [], 0
        for x in entries[:MAX_ROWS]:
            r = x.relative_to(app.resolve() if app.resolve() in x.parents else app).as_posix()
            title, info = x.name, ''
            if x.is_dir():
                icon, info = '📁', tr('dossier', 'folder')
                if r == 'bookmarks/' + UF.DAILY:
                    info = tr('liens de tous les jours', 'everyday links')
            elif x.suffix.lower() == '.url':
                d = BM.read_url_file(x)
                icon, title, info = '🔗', (d or {}).get('title') or x.stem, urlsplit(d['url']).hostname or d['url'] if d else tr('lien vide ou dangereux', 'empty or unsafe link')
                links += bool(d)
            else:
                icon = '📄'
                info = _size(x)
            acts = '' if '/' not in r or r == 'bookmarks/' + UF.DAILY else self._icon_link(
                esc_url('pb://files?' + urlencode({'edit': r})), 'edit', tr('Renommer, déplacer, supprimer : ', 'Rename, move, delete: ') + title)
            href = esc_url(self._files_page(r)) if x.is_dir() else self._files_act('open', r)
            rows.append(f"<li><span aria-hidden='true'>{icon}</span><div class='t'><a href='{href}'>{esc(title)}</a><small>{esc(info)}</small></div>{acts}</li>")
        if rel or rows:
            empty = '' if rows else f"<p>{esc(tr('Rien ici pour le moment.', 'Nothing here yet.'))}</p>"
        else:
            empty = f"<p>{esc(tr('Choisissez une rubrique ci-dessus.', 'Choose a section above.'))}</p>"
        more = f"<p>{esc(tr(f'Seuls les {MAX_ROWS} premiers sont affichés.', f'Only the first {MAX_ROWS} are shown.'))}</p>" if len(entries) > MAX_ROWS else ''
        here = quote(rel, safe='')
        acts = []
        if links:
            acts.append(self._book_btn('uf-openall?p=' + here, tr('Ouvrir tous ces liens', 'Open all these links')))
        if parts and parts[0] == 'images':
            acts.append(f"<a class='btn main' href='{esc_url('pb://images' + ('?' + urlencode({'a': rel[7:]}) if rel[7:] else ''))}'>🖼 {esc(tr('Voir les images', 'View images'))}</a>")
        if rel in ('music', 'videos') and rows:
            acts.append(f"<a class='btn main' href='{'pb://music' if rel == 'music' else 'pb://videos?mine=1'}'>▶ {esc(tr('Écouter', 'Listen') if rel == 'music' else tr('Regarder', 'Watch'))}</a>")
        if rel and rel != 'bookmarks' and parts[0] != 'bookmarks':
            acts.append(self._book_btn('uf-add?p=' + here, tr('Ajouter des fichiers…', 'Add files…')))
        acts.append(self._book_btn('uf-show?p=' + here, tr('Ouvrir le dossier de l’ordinateur', 'Open the folder on this computer')))
        if not rel:
            acts.append(f"<a class='btn' href='{esc_url(self._files_page('bookmarks/' + UF.DAILY))}'>⭐ {esc(tr('Mes liens de tous les jours', 'My everyday links'))}</a>")
            sort = UF.read_config(self.base_dir).get('sort') is not False
            acts.append(self._book_btn('uf-sort', tr('Ranger mes téléchargements par type : ', 'Sort my downloads by type: ') + (tr('oui', 'yes') if sort else tr('non', 'no'))))
            acts.append(f"<a class='btn' href='pb://files?place=1'>{esc(tr('Changer d’emplacement', 'Change location'))}</a>")
        forms = ''
        hid = f"<input type='hidden' name='p' value='{esc(rel)}'>"
        if parts and parts[0] == 'bookmarks':
            forms += (f"<form action='pb://action/uf-link' method='get'>{hid}<div class='fields'><div class='big'><label for='nl'>{esc(tr('Ajouter un lien : adresse', 'Add a link: address'))}</label>"
                      f"<input type='text' id='nl' name='url' required placeholder='https://'></div><div><label for='nt'>{esc(tr('Titre', 'Title'))}</label><input type='text' id='nt' name='title' maxlength='200'></div>"
                      f"<button type='submit' class='btn'>{esc(tr('Ajouter', 'Add'))}</button></div></form>")
        if rel:
            what = tr('Nouveau projet', 'New project') if rel == 'documents' else tr('Nouveau dossier', 'New folder')
            forms += (f"<form action='pb://action/uf-folder' method='get'>{hid}<div class='fields'><div class='big'><label for='nf'>{esc(what)}</label>"
                      f"<input type='text' id='nf' name='name' required maxlength='80'></div><button type='submit' class='btn'>{esc(tr('Créer', 'Create'))}</button></div></form>")
        note = ''
        if rel == 'documents':
            note = tr('Un projet est un simple dossier. Un dossier du même nom dans Liens, Livres ou Images fait aussi partie du projet pour la recherche et l’IA.',
                      'A project is just a folder. A folder with the same name in Links, Books or Images is also part of the project for search and AI.')
        elif rel == 'books':
            note = tr('Pour chercher, lire et écouter des livres : page Livres (Ctrl+Maj+B).', 'To find, read and listen to books: Books page (Ctrl+Shift+B).')
        title = label(len(parts) - 1) if parts else tr('Rubriques', 'Sections')
        return (f"<nav class='acts' aria-label='{esc(tr('Rubriques', 'Sections'))}'>{tabs}</nav>"
                f"<section class='box' aria-labelledby='h-list'><nav aria-label='{esc(tr('Chemin', 'Path'))}'>{crumbs}</nav><h2 id='h-list'>{esc(title)}</h2>"
                + (f"<p class='note'>{esc(note)}</p>" if note else '') + (f"<ul class='files'>{''.join(rows)}</ul>" if rows else '') + empty + more
                + f"<div class='acts'>{''.join(acts)}</div>{forms}</section>")

    def _files_edit(self, app: Path, path: Path, rel: str) -> str:
        tr = self._tf
        parent, isdir = rel.rpartition('/')[0], path.is_dir()
        name = path.name if isdir else path.stem
        folders = []
        for cur, dirs, _files in os.walk(app):
            p = Path(cur)
            depth = len(p.relative_to(app).parts)
            dirs[:] = sorted((d for d in dirs if not d.startswith('.') and not (p / d).is_symlink()), key=str.casefold) if depth < 4 else []
            if depth and p != path and path not in p.parents and len(folders) < 400:
                folders.append(p.relative_to(app).as_posix())
        top = rel.split('/')[0]
        folders.sort(key=lambda f: (f.split('/')[0] != top, f.casefold()))
        opts = ''.join(f"<option value='{esc(f)}'{' selected' if f == parent else ''}>{esc(f)}</option>" for f in folders)
        hid, here = f"<input type='hidden' name='p' value='{esc(rel)}'>", quote(rel, safe='')
        return (f"<section class='box' aria-labelledby='h-list'><h2 id='h-list'>{esc(name)}</h2>"
                f"<form action='pb://action/uf-rename' method='get'>{hid}<div class='fields'><div class='big'><label for='rn'>{esc(tr('Nom', 'Name'))}</label>"
                f"<input type='text' id='rn' name='name' required maxlength='120' value='{esc(name)}'></div><button type='submit'>{esc(tr('Renommer', 'Rename'))}</button></div></form>"
                f"<form action='pb://action/uf-move' method='get'>{hid}<div class='fields'><div class='big'><label for='mv'>{esc(tr('Déplacer dans', 'Move to'))}</label>"
                f"<select id='mv' name='to'>{opts}</select></div><button type='submit'>{esc(tr('Déplacer', 'Move'))}</button></div></form>"
                f"<div class='acts'>{self._book_btn('uf-show?p=' + here, tr('Montrer dans le dossier de l’ordinateur', 'Show in the folder on this computer'))}"
                f"{'' if isdir else self._book_btn('bl-send?p=' + here, tr('Partager par un lien public…', 'Share with a public link…'))}"
                f"{self._book_btn('uf-trash?p=' + here, tr('Mettre à la corbeille', 'Move to trash'), cls='danger')}"
                f"<a class='btn' href='{esc_url(self._files_page(parent))}'>{esc(tr('Retour', 'Back'))}</a></div></section>")


def esc_url(url: str) -> str:
    """Adresse pb:// interne pour un attribut href : ses paramètres sont déjà encodés, il ne reste que « & »."""
    return url.replace('&', '&amp;').replace("'", '%27')


def _size(p: Path) -> str:
    try:
        return _bytes(p.stat().st_size)
    except OSError:
        return ''


def _bytes(n: int) -> str:
    return f'{n} o' if n < 1000 else f'{n / 1000:.0f} Ko' if n < 1e6 else f'{n / 1e6:.1f} Mo'.replace('.', ',')
