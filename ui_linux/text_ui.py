"""Fichiers texte (pb://text) : lire, écouter, modifier, enregistrer, imprimer, traduire, interroger une IA locale.

Un .txt ouvert dans un onglet est affiché ici au lieu du texte brut, comme un PDF dans son lecteur. Les textes
ouverts restent en mémoire ; seuls « Enregistrer » et « Enregistrer sous » écrivent sur le disque.
Le panneau d'IA est commun aux livres (ui_linux.books_ui).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from gi.repository import GLib

from core import ai
from core import books as B
from core.books import BookError, esc

TEXT_URL = re.compile(r'\.(txt|text|md|log)(\.utf-?8)?$', re.I)
MAX_TEXT = 20 * 1024 * 1024
TEXT_CSS = """
textarea{width:100%;min-height:62vh;padding:14px;border-radius:12px;border:1px solid var(--field-border);background:var(--surface);color:var(--text);line-height:1.5;font-family:var(--font-mono)}
.reader .raw{white-space:pre-wrap;font-family:var(--font-mono);line-height:1.45}
#ai-out{white-space:pre-wrap;line-height:1.6;margin-top:10px}#ai-out:not(:empty){border:1px solid var(--border);border-radius:12px;padding:14px;background:var(--surface)}
"""

AI_JS = """
function chosen(){var s=String(getSelection()||'').trim();if(s)window.__sel=s;return (s||window.__sel||'').slice(0,3500)}
document.addEventListener('selectionchange',function(){var s=getSelection();if(s&&!s.isCollapsed&&art&&art.contains(s.anchorNode))window.__sel=String(s).trim();
 else if(s&&s.anchorNode&&art&&art.contains(s.anchorNode))window.__sel=''});
function aiGo(mode){var q=document.getElementById('ai-q'),m=document.getElementById('ai-m'),l=document.getElementById('ai-l');
 if(mode==='ask'&&!q.value.trim()){q.focus();say(R.tAsk);return}
 if(mode!=='web'){document.getElementById('ai-out').textContent='';say(R.tThink)}
 location.href=R.act+'ai-ask?src='+R.pre+'&id='+R.id+'&ch='+R.ch+'&p='+first()+'&mode='+mode+'&l='+l.value+'&m='+encodeURIComponent(m?m.value:'')
  +'&q='+encodeURIComponent(q?q.value:'')+'&sel='+encodeURIComponent(chosen())}
window.__pbAi=function(d){if(d.id!==R.id)return;var o=document.getElementById('ai-out');o.textContent=d.text||o.textContent;
 if(d.done){say(d.msg);o.tabIndex=-1;if(!d.err&&document.activeElement===document.body)o.focus()}};
var aq=document.getElementById('ai-q');if(aq)aq.addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();aiGo('ask')}});
"""

EDIT_JS = """
var ed=document.getElementById('ed'),t=0;ed.focus();ed.setSelectionRange(0,0);
ed.addEventListener('input',function(){clearTimeout(t);t=setTimeout(function(){location.href='pb://action/text-draft?id='+ed.dataset.id},900)});
document.addEventListener('keydown',function(e){if(e.ctrlKey&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='s'){e.preventDefault();
 location.href='pb://action/text-save?id='+ed.dataset.id}});
"""


class TextDoc:
    def __init__(self, text: str, name: str, src: str = '', path: str = '', encoding: str = 'utf-8', crlf: bool = False):
        self.id = secrets.token_hex(16)
        self.text, self.name, self.src, self.path = text, name, src, path
        self.encoding, self.crlf = encoding, crlf
        self.dirty = False
        self.exact = bool(re.search(r'\.log$', name, re.I)) or self._looks_exact(text)
        self.lang = ''
        self._parts = None

    @staticmethod
    def _looks_exact(text: str) -> bool:
        """Tableaux, code, dessins en caractères : la mise en page compte."""
        lines = [x for x in text[:20000].split('\n') if x.strip()]
        odd = sum(bool(re.search(r'\t|\S {3,}\S|[|{};=<>+_-]{3,}|^ {4,}\S', x)) for x in lines)
        return bool(lines) and odd / len(lines) > 0.3

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text, self.dirty, self._parts = text, True, None

    @property
    def count(self) -> int:
        return len(self._split())

    def _split(self):
        if self._parts is None:
            if self.exact:
                parts, cur, size = [], [], 0
                for b in re.split(r'\n\s*\n', self.text):
                    if not b.strip():
                        continue
                    cur.append(b.strip('\n'))
                    size += len(b)
                    if size > B.TEXT_CHAPTER:
                        parts.append(cur)
                        cur, size = [], 0
                self._parts = [{'html': ''.join(f"<p class='raw' id='p{i}'>{esc(x)}</p>\n" for i, x in enumerate(c)), 'paras': c}
                               for c in parts + ([cur] if cur else [])]
            else:
                try:
                    book = B.PlainBook(self.text)
                    self._parts = [book.chapter(i) for i in range(book.count)]
                except BookError:
                    self._parts = []
            self._parts = self._parts or [{'html': '', 'paras': []}]
        return self._parts

    def chapter(self, i: int) -> dict:
        return self._split()[max(0, min(i, self.count - 1))]


def decode_text(data: bytes) -> tuple[str, str, bool]:
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        text, enc = data.decode('utf-16', 'replace'), 'utf-16'
    else:
        enc = 'utf-8-sig' if data[:3] == b'\xef\xbb\xbf' else 'utf-8'
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            enc = 'cp1252'
            text = data.decode(enc, 'replace')
    crlf = '\r\n' in text
    return text.replace('\r\n', '\n').replace('\r', '\n'), enc, crlf


class TextViewMixin:
    """À mélanger dans PrivateBrowser. L'interface fournit _ui_eval(tab, js, retour) et _ui_pick_book."""

    def _texts(self) -> dict:
        if not hasattr(self, '_text_docs'):
            self._text_docs = {}
            self._text_pending = {}
            self._ai = ai.Asker()
        return self._text_docs

    # --- ouverture --------------------------------------------------------------------------------
    def text_open_bytes(self, tab, data: bytes, src: str, path: str = '') -> None:
        text, enc, crlf = decode_text(data)
        name = os.path.basename(path) or os.path.basename(unquote(urlsplit(src).path)) or 'texte.txt'
        self._text_show(tab, TextDoc(text, name, src, path, enc, crlf))

    def _text_show(self, tab, doc: TextDoc) -> None:
        docs = self._texts()
        used = {_doc_id(t) for t in getattr(self, '_tabs', [])}
        for k in [k for k, d in docs.items() if k not in used and not d.dirty][:-10]:
            docs.pop(k)                     # textes qui ne sont plus affichés nulle part
        docs[doc.id] = doc
        if tab in getattr(self, '_tabs', []):
            tab.load('pb://text?doc=' + doc.id)

    def text_open_file(self, path, tab=None) -> None:
        try:
            p = Path(path)
            if p.stat().st_size > MAX_TEXT:
                raise OSError(self._tt('Ce fichier est trop gros (20 Mo au maximum).', 'This file is too big (20 MB max).'))
            data = p.read_bytes()
        except OSError as e:
            self._message(self._tt('Texte', 'Text'), str(e))
            return
        if tab is None:
            self.new_tab('pb://books')
            tab = self.current_tab()
        self.text_open_bytes(tab, data, p.resolve().as_uri(), str(p.resolve()))

    def text_wants(self, tab, url: str) -> bool:
        """Cette adresse doit-elle s'ouvrir dans la page Texte ? (« Voir le fichier d'origine » : non, une fois.)"""
        if getattr(tab, '_text_raw', '') == url:
            return False
        return bool(TEXT_URL.search(unquote(urlsplit(url).path)))

    def text_handle_response(self, tab, decision) -> bool:
        """GTK : réponse text/plain d'un .txt reçue par WebKit (avec les cookies du site)."""
        resp = decision.get_response()
        try:
            if resp is None or not decision.is_main_frame_main_resource():
                return False
        except AttributeError:
            pass
        uri = resp.get_uri() or ''
        mime = (resp.get_mime_type() or '').split(';')[0].strip().lower()
        if mime not in ('text/plain', 'text/markdown', 'text/x-log') or not self.text_wants(tab, uri):
            return False
        if uri.startswith('file://'):
            path = GLib.filename_from_uri(uri)[0]
            decision.ignore()
            GLib.idle_add(lambda: (self.text_open_file(path, tab), False)[1])
            return True
        try:
            if (resp.get_http_headers().get_one('Content-Disposition') or '').lower().startswith('attachment'):
                return False
        except Exception:
            pass
        if resp.get_status_code() != 200 or (resp.get_content_length() or 0) > MAX_TEXT:
            return False
        self._texts()
        self._text_pending[uri] = tab
        decision.download()
        return True

    def text_take_download(self, download) -> bool:
        self._texts()
        uri = download.get_request().get_uri() or ''
        tab = self._text_pending.pop(uri, None)
        if tab is None:
            return False
        # Fichier de passage, en mémoire si possible, effacé dès qu'il est lu.
        base = os.environ.get('XDG_RUNTIME_DIR')
        folder = tempfile.mkdtemp(prefix='pb-txt-', dir=base if base and os.path.isdir(base) else None)
        target = Path(folder) / 'texte'
        state = {}

        def decide(dl, _name):
            dl.set_destination(GLib.filename_to_uri(str(target), None))
            return True

        def clean():
            target.unlink(missing_ok=True)
            Path(folder).rmdir()

        def failed(_dl, error):
            state['failed'] = True
            print('text download failed:', error.message)
            clean()
            self._message(self._tt('Texte', 'Text'), self._tt('Ce texte n’a pas pu être chargé.', 'This text could not be loaded.'))

        def finished(_dl):
            if state.get('failed') or not target.is_file():
                return
            data = target.read_bytes()
            clean()
            if len(data) <= MAX_TEXT:
                self.text_open_bytes(tab, data, uri)
        download.connect('decide-destination', decide)
        download.connect('failed', failed)
        download.connect('finished', finished)
        return True

    def text_source(self, internal: str) -> str:
        """Adresse d'origine d'une page pb://text (barre d'adresse, marque-pages, historique)."""
        doc = self._texts().get((parse_qs(urlsplit(internal).query).get('doc') or [''])[0])
        return doc.src if doc and doc.src else ''

    def text_load(self, tab, url: str) -> None:
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.books_quiet(tab)
        doc = self._texts().get(q.get('doc', ''))
        if doc is None:
            tab.load('pb://books')
            return
        keep = {k: q[k] for k in ('doc', 'ch', 'p', 'edit') if q.get(k)}
        tab._internal_uri = 'pb://text?' + urlencode(keep)
        tab.webview.load_html(self.render_text_page(self._effective_lang() or 'fr', q), None)

    # --- fermeture --------------------------------------------------------------------------------
    def _text_confirm(self, docs) -> bool:
        docs = [d for d in docs if d and d.dirty]
        if not docs:
            return True
        return self._ui_confirm(self._tt('Fermer sans enregistrer ?', 'Close without saving?'),
                                self._tt('Modifications non enregistrées : ', 'Unsaved changes: ') + ', '.join(d.name for d in docs))

    def text_confirm_close(self, tab) -> bool:
        doc = self._texts().get(_doc_id(tab))
        if not self._text_confirm([doc]):
            return False
        if doc:
            self._texts().pop(doc.id, None)
        return True

    def text_confirm_quit(self) -> bool:
        return self._text_confirm(self._texts().values())

    # --- actions ----------------------------------------------------------------------------------
    def _tt(self, fr, en):
        return en if self._effective_lang() == 'en' else fr

    def handle_text_action(self, action: str, qs: dict) -> bool:
        if not action.startswith(('text-', 'ai-')):
            return False
        get = lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        try:
            if action.startswith('ai-'):
                self._ai_action(action, get)
            else:
                doc = self._texts().get(get('id'))
                if doc:
                    self._text_action(action, doc, get)
        except Exception as e:
            print('text action failed:', action, repr(e))
            self._message(self._tt('Texte', 'Text'), str(e) or repr(e))
        return True

    def _text_action(self, action, doc, get) -> None:
        tab, tr = self.current_tab(), self._tt
        page = 'pb://text?doc=' + doc.id
        editing = 'edit=1' in str(getattr(tab, '_internal_uri', ''))

        def with_text(then):
            """Récupère le texte de la zone de saisie avant d'agir."""
            if not editing:
                then()
                return

            def got(value):
                if isinstance(value, str):
                    doc.set_text(value)
                then()
            self._ui_eval(tab, "document.getElementById('ed').value", got)

        def back(msg):
            self._books()
            self._book_flash = msg
            if tab in self._tabs:
                tab.load(page + ('&edit=1' if editing else ''))

        def note(msg):        # sans recharger : le curseur ne bouge pas pendant la saisie
            tab.webview.run_javascript('say(' + json.dumps(msg) + ')', None, None, None)

        def write(path):
            text = doc.text.replace('\n', '\r\n') if doc.crlf else doc.text
            try:
                data = text.encode(doc.encoding)
            except UnicodeEncodeError:            # caractère absent de l'ancien codage
                doc.encoding = 'utf-8'
                data = text.encode('utf-8')
            p = Path(path).resolve()              # suit un lien symbolique au lieu de le remplacer
            tmp = p.with_name(f'.{p.name}.{secrets.token_hex(4)}.tmp')
            try:
                tmp.write_bytes(data)
                if p.exists():
                    os.chmod(tmp, p.stat().st_mode & 0o777)
                os.replace(tmp, p)
            finally:
                tmp.unlink(missing_ok=True)
            doc.path, doc.name, doc.dirty = str(p), p.name, False
            if not doc.src or doc.src.startswith('file:'):
                doc.src = p.as_uri()
            (note if editing else back)(tr('Enregistré : ', 'Saved: ') + str(p))

        def save_as():
            name = B_safe(doc.name)
            path = self._ui_pick_book(True, tr('Enregistrer sous', 'Save as'), name if name.lower().endswith(('.txt', '.md', '.log', '.text')) else name + '.txt')
            if path:
                write(path)
        if action == 'text-draft':
            with_text(lambda: None)
        elif action == 'text-edit':
            tab.load(page + '&edit=1')
        elif action == 'text-read':
            with_text(lambda: tab.load(page))
        elif action == 'text-save':
            with_text(lambda: write(doc.path) if doc.path else save_as())
        elif action == 'text-saveas':
            with_text(save_as)
        elif action == 'text-print':
            self._print_page()
        elif action == 'text-exact':
            doc.exact, doc._parts = not doc.exact, None
            back(tr('Mise en page changée.', 'Layout changed.'))
        elif action in ('text-mark', 'text-book') and self.private_refused():
            pass
        elif action == 'text-mark':
            from core.bookmarks import add_bookmark
            if doc.src:
                add_bookmark(self.base_dir, doc.name, doc.src)
                self._refresh_bookmarks_sidebar()
                note(tr('Ajouté aux marque-pages.', 'Added to bookmarks.'))
        elif action == 'text-book':
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / (B_safe(re.sub(r'\.(txt|text|md|log)(\.utf-?8)?$', '', doc.name, flags=re.I))[:100] + '.txt')
                p.write_text(doc.text, encoding='utf-8')
                web = doc.src if doc.src.startswith('http') else ''
                it = self._books().add_file(p, {'page': web, 'source': urlsplit(web).hostname or ''})
                it['favorite'] = True
                self._books().save()
            note(tr('Ajouté à « Mes livres », en favori.', 'Added to “My books”, as a favourite.'))
        elif action == 'text-raw':
            tab._text_raw = doc.src
            tab.load(doc.src)
        elif action == 'text-prefs':
            self._books().set_prefs({k: get(k) for k in ('size', 'font', 'colors', 'width', 'rate')})
            back(tr('Présentation modifiée.', 'Display updated.'))
        elif action == 'text-say':
            ch = _num(get('ch'))
            self._books_speak(doc.id, ch, _num(get('p')), doc.chapter(ch)['paras'], self._text_lang(doc), None)
        elif action == 'text-stop':
            self.books_quiet()

    def _text_lang(self, doc) -> str:
        """Langue du texte, pour la voix : comptage de petits mots courants."""
        if not doc.lang:
            words = re.findall(r"[^\W\d_]+", doc.text[:40000].casefold())
            sets = {'fr': 'le la les des et est une dans que pour', 'en': 'the of and to in is that it was for',
                    'es': 'el los las una que por con para del es', 'de': 'der die das und ist nicht ein zu den mit',
                    'it': 'il che di una per non con sono della gli', 'pt': 'o os uma que não com para em do da'}
            best = max(sets, key=lambda k: sum(w in sets[k].split() for w in words))
            doc.lang = best if words else self._effective_lang()
        return doc.lang

    # --- IA et traduction (textes et livres) --------------------------------------------------------
    def _ai_action(self, action, get) -> None:
        self._texts()
        if action == 'ai-stop':
            self._ai.stop()
            return
        tr, tab = self._tt, self.current_tab()
        ident, ch, mode = get('id'), _num(get('ch')), get('mode')
        if get('src') == 'book':
            it = self._books().get(ident)
            paras = self._books().open(it).chapter(ch)['paras'] if it else []
        else:
            doc = self._texts().get(ident)
            paras = doc.chapter(ch)['paras'] if doc else []
        p = min(_num(get('p')), max(0, len(paras) - 1))
        sel, lang = get('sel').strip(), get('l') if get('l') in ai.NAMES else 'fr'
        limit = 1500 if mode in ('translate', 'web') else ai.PASSAGE
        passage = sel or ai.pick_passage(paras, get('q') if mode == 'ask' else '', p, limit)
        if not passage:
            raise ValueError(tr('Ce passage est vide.', 'This passage is empty.'))
        if mode == 'web':
            if self._ui_confirm(tr('Envoyer ce passage à Google Traduction ?', 'Send this passage to Google Translate?'),
                                tr('Le texte quittera cet ordinateur :\n\n', 'The text will leave this computer:\n\n') + passage[:300] + '…'):
                self.open_url_in_new_tab(f'https://translate.google.com/?sl=auto&tl={lang}&op=translate&text=' + quote(passage[:1500], safe=''))
            return
        if mode == 'copy':
            q = get('q').strip()
            tab.webview.run_javascript('say(' + json.dumps(tr('Passage copié. Collez-le où vous voulez.', 'Passage copied. Paste it anywhere.')) + ')', None, None, None)
            self._ui_clipboard((q + '\n\n' if q else '') + passage, keep=True)
            return
        known = ai.models()
        if not known:
            raise ValueError(tr('Aucune IA locale trouvée. Installez Ollama (ollama.com) et un modèle, puis réessayez.',
                                'No local AI found. Install Ollama (ollama.com) and a model, then try again.'))
        model = get('m') if get('m') in known else known[0]
        url = str(getattr(tab, '_internal_uri', ''))

        def push(**d):
            if tab not in getattr(self, '_tabs', []) or str(getattr(tab, '_internal_uri', '')) != url:
                self._ai.stop()             # page quittée : inutile de continuer à calculer
                return False
            tab.webview.run_javascript('window.__pbAi&&window.__pbAi(' + json.dumps({'id': ident, **d}) + ')', None, None, None)
            return False
        system, message = ai.prompt(mode, passage, get('q')[:1000], lang)
        self._ai.ask(model, system, message, lambda t: GLib.idle_add(lambda: push(text=t)),
                     lambda err: GLib.idle_add(lambda: push(done=True, err=bool(err), msg=tr('L’IA a échoué : ', 'The AI failed: ') + err if err
                                                            else tr('Réponse prête.', 'Answer ready.'))))

    def _ai_panel(self, lang: str) -> str:
        tr = self._tt
        opts = ''.join(f"<option value='{k}'{' selected' if k == lang else ''}>{esc(v)}</option>" for k, v in ai.NAMES.items())
        known = ai.models()

        def b(mode, label):
            return f"<button type='button' class='btn' onclick=\"aiGo('{mode}')\">{esc(label)}</button>"
        local = web = ''
        if known:
            pick = ''.join(f'<option>{esc(m)}</option>' for m in known)
            local = (f"<div class='fields'><div class='big'><label for='ai-q'>{esc(tr('Votre question sur ce texte', 'Your question about this text'))}</label><input type='text' id='ai-q' maxlength='1000'></div>"
                     f"<div><label for='ai-m'>{esc(tr('IA de cet ordinateur (la première est la plus rapide)', 'AI on this computer (first is fastest)'))}</label><select id='ai-m'>{pick}</select></div></div>"
                     f"<div class='acts'>{b('ask', tr('Poser la question', 'Ask'))}{b('summary', tr('Résumer', 'Summarise'))}{b('explain', tr('Expliquer simplement', 'Explain simply'))}"
                     f"{b('translate', tr('Traduire', 'Translate'))}"
                     f"<button type='button' class='btn' data-go='pb://action/ai-stop' onclick=\"say('{esc(tr('Arrêté.', 'Stopped.'))}')\">{esc(tr('Arrêter l’IA', 'Stop the AI'))}</button></div>")
            hint = tr('L’IA locale n’envoie rien sur Internet. Elle lit un court passage et peut mettre une minute. Elle peut se tromper.',
                      'The local AI sends nothing to the Internet. It reads a short passage and may take a minute. It can be wrong.')
        else:
            hint = tr('Aucune IA locale trouvée sur cet ordinateur (Ollama). ', 'No local AI found on this computer (Ollama). ')
            local = f"<label for='ai-q'>{esc(tr('Votre question (pour la copie)', 'Your question (for copying)'))}</label><input type='text' id='ai-q'>"
        web = (f"<div class='acts'>{b('web', tr('Traduire avec Google (envoie le passage)', 'Translate with Google (sends the passage)'))}"
               f"{b('copy', tr('Copier le passage et la question pour une autre IA', 'Copy passage and question for another AI'))}</div>")
        return (f"<details id='ai'><summary>{esc(tr('Traduire, poser une question à l’IA', 'Translate, ask the AI'))}</summary>"
                f"<p class='note'>{esc(tr('Sélectionnez un passage, sinon celui qui est affiché est utilisé.', 'Select a passage, otherwise the visible one is used.'))} {esc(hint)}</p>"
                f"<div style='max-width:260px'><label for='ai-l'>{esc(tr('Répondre ou traduire en', 'Answer or translate into'))}</label><select id='ai-l'>{opts}</select></div>"
                f"{local}{web}<div id='ai-out' role='region' aria-label='{esc(tr('Réponse', 'Answer'))}'></div></details>")

    def _ai_cfg(self, pre: str) -> dict:
        return {'pre': pre, 'tAsk': self._tt('Écrivez d’abord votre question.', 'Type your question first.'),
                'tThink': self._tt('L’IA lit le passage… cela peut prendre une minute.', 'The AI is reading… this may take a minute.')}

    # --- page -------------------------------------------------------------------------------------
    def render_text_page(self, lang: str = 'fr', query=None) -> str:
        q = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        tr, doc = self._tt, self._texts().get(q.get('doc', ''))
        self._books()
        if doc is None:
            return self.render_books_page(lang=lang)
        edit = q.get('edit') == '1'
        btn = lambda act, label, ident='', cls='': self._book_btn(f'text-{act}?id={doc.id}', label, cls=cls, ident=ident)  # noqa: E731
        ibtn = lambda act, icon, label, ident='', cls='': self._icon_btn(  # noqa: E731
            f'text-{act}?id={doc.id}', icon, label, cls=cls, ident=ident)
        saves = ibtn('save', 'save', tr('Enregistrer', 'Save')) + ibtn('saveas', 'saveas', tr('Enregistrer sous…', 'Save as…'))
        state = tr(' — modifié, non enregistré', ' — changed, not saved') if doc.dirty else ''
        where = unquote(doc.src) if not doc.path else doc.path
        head = (f"<div class='noprint'>{self._local_nav(lang, 'books')}</div><h1 id='book-title'>{esc(doc.name)}</h1>"
                f"<p class='sub noprint'>{esc(where)}{esc(state)}</p>")
        status = "<p id='status' role='status' style='margin:4px 0 0'></p></div>"
        if edit:
            body = (head + f"<div class='bar noprint'><div class='acts' style='margin:0'>{ibtn('read', 'read', tr('Terminer et lire', 'Finish and read'), cls='main')}{saves}</div>{status}"
                    f"<label for='ed'>{esc(tr('Texte du fichier (Ctrl+S pour enregistrer)', 'File text (Ctrl+S to save)'))}</label>"
                    f"<textarea id='ed' data-id='{doc.id}' spellcheck='true' style='font-size:{self._books().prefs['size']}px'>\n{esc_area(doc.text)}</textarea>")
            return self._books_html(lang, doc.name, body, EDIT_JS, self._reader_css() + TEXT_CSS)
        ch = min(_num(q.get('ch')), doc.count - 1)
        base = f'pb://text?doc={doc.id}&ch='
        prev, nxt = f'{base}{ch - 1}' if ch else '', f'{base}{ch + 1}' if ch + 1 < doc.count else ''
        moves = (self._icon_link(prev, 'prev', tr('Partie précédente', 'Previous part')) if prev else '') + \
                (self._icon_link(nxt, 'next', tr('Partie suivante', 'Next part')) if nxt else '')
        toc = ''
        if doc.count > 1:
            toc = f"<details id='toc'><summary>{esc(tr(f'Partie {ch + 1} sur {doc.count}', f'Part {ch + 1} of {doc.count}'))}</summary><nav class='toc'><ul>" + ''.join(
                f"<li><a href='{base}{n}'>{esc(tr('Partie', 'Part'))} {n + 1}{esc(' : ' + doc.chapter(n)['paras'][0][:70]) if doc.chapter(n)['paras'] else ''}</a></li>" for n in range(doc.count)) + '</ul></nav></details>'
        speech, cfg = self._reader_speech(lang)
        pr = self._books().prefs
        text = doc.chapter(ch)['html'] or f"<p>{esc(tr('Ce fichier est vide.', 'This file is empty.'))}</p>"
        body = (
            f"<a class='skip noprint' href='#text' onclick=\"focusOn('text');return false\">{esc(tr('Aller au texte', 'Skip to text'))}</a>{head}"
            f"<div class='bar noprint'><div class='acts' style='margin:0'>{speech}{ibtn('edit', 'edit', tr('Modifier', 'Edit'), 'b-edit')}{saves}"
            f"{ibtn('print', 'print', tr('Imprimer', 'Print'))}{moves}</div>{status}"
            f"<div class='noprint'><div class='acts'>{ibtn('book', 'bookadd', tr('Ajouter à Mes livres', 'Add to My books'))}{ibtn('mark', 'bookmarkadd', tr('Ajouter aux marque-pages', 'Add to bookmarks')) if doc.src else ''}"
            f"{ibtn('exact', 'display' if doc.exact else 'code', tr('Affichage confortable', 'Comfortable layout') if doc.exact else tr('Affichage exact (colonnes, code)', 'Exact layout (columns, code)'))}"
            f"{ibtn('raw', 'file', tr('Voir le fichier d’origine', 'View original file')) if doc.src else ''}</div>"
            f"{self._ai_panel(lang)}{toc}{self._reader_prefs(lang, 'text-prefs', {'id': doc.id})}</div>"
            f"<article id='text' tabindex='-1' class='reader {pr['colors']} {pr['font']} {pr['width']}' style='font-size:{pr['size']}px' "
            f"lang='{self._text_lang(doc)}' aria-label='{esc(doc.name)}'>{text}</article><div class='acts noprint'>{moves}</div>")
        cfg.update({'id': doc.id, 'ch': ch, 'p': _num(q.get('p')), 'a': '', 'say': q.get('say') == '1', 'prev': prev, 'next': nxt,
                    'lang': self._text_lang(doc), 'nopos': True, **self._ai_cfg('text')})
        return self._books_html(lang, doc.name, body, self._reader_js(cfg) + AI_JS, self._reader_css() + TEXT_CSS)


def esc_area(text: str) -> str:
    """Contenu d'une zone de saisie : exact (il sera enregistré), mais sans former d'adresse d'action."""
    import html
    return html.escape(text).replace('pb://', 'pb:&#47;/')


def B_safe(name: str) -> str:
    from core.downloads import safe_name
    return safe_name(name)


def _num(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def _doc_id(tab) -> str:
    u = str(getattr(tab, '_internal_uri', '') or '')
    return (parse_qs(urlsplit(u).query).get('doc') or [''])[0] if u.startswith('pb://text?') else ''
