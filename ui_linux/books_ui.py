"""Page pb://books : recherche, bibliothèque et lecture de livres, partagées par les versions GTK et Qt.

Tout se fait au clavier et avec un lecteur d'écran : vrais titres, vrais boutons nommés, annonces dans une
zone « status », et le focus reste ou arrive à un endroit utile après chaque action.
"""
from __future__ import annotations

import json
import secrets
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import url2pathname

from gi.repository import GLib

from core.i18n import pick as _t
from core import books as B
from core.books import BookError, esc
from core.config import SEARCH_ENGINES
from core import speech as SP
from core.speech import Speaker, available as speech_available


# Icônes SVG des boutons d'action (trait currentColor, aucune ressource externe).
# Le libellé traduit reste dans title et aria-label (nom accessible / alt du bouton).
BTN_ICONS = {
    'edit': "<path d='M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17v3z'/><path d='M13.5 6.5l3 3'/>",
    'save': "<path d='M5 3h11l3 3v15H5z'/><path d='M8 3v6h7V3'/><path d='M8 21v-7h8v7'/>",
    'saveas': "<path d='M5 3h10l3 3v5'/><path d='M5 3v18h7'/><path d='M8 3v6h7V3'/><path d='M8 21v-6h5'/><path d='M18 14v6M15 17h6'/>",
    'print': "<path d='M6 9V3h12v6'/><rect x='3' y='9' width='18' height='8' rx='2'/><path d='M6 14h12v7H6z'/>",
    'read': "<path d='M12 6.5C10 4.8 7 4.3 3 4.5v14c4-.2 7 .3 9 2 2-1.7 5-2.2 9-2v-14c-4-.2-7 .3-9 2z'/><path d='M12 6.5v14'/>",
    'play': "<path d='M7 4l13 8-13 8z'/>",
    'pause': "<rect x='6' y='4' width='4' height='16' rx='1'/><rect x='14' y='4' width='4' height='16' rx='1'/>",
    'restart': "<path d='M4 12a8 8 0 1 0 2.4-5.7'/><path d='M4 4v5h5'/>",
    'prev': "<path d='M15 5l-7 7 7 7'/>",
    'next': "<path d='M9 5l7 7-7 7'/>",
    'bookadd': "<path d='M12 6.5C10 4.8 7 4.3 3 4.5v14c4-.2 7 .3 9 2 2-1.7 5-2.2 9-2v-14c-4-.2-7 .3-9 2z'/><path d='M12 6.5v9'/><path d='M8.5 11h7'/>",
    'bookmarkadd': "<path d='M6 3h12v18l-6-4-6 4z'/><path d='M12 7v6M9 10h6'/>",
    'display': "<rect x='3' y='4' width='18' height='13' rx='2'/><path d='M8 21h8M12 17v4'/>",
    'code': "<path d='M8 7l-5 5 5 5'/><path d='M16 7l5 5-5 5'/><path d='M13.5 5l-3 14'/>",
    'file': "<path d='M6 3h8l4 4v14H6z'/><path d='M14 3v4h4'/>",
    'library': "<path d='M4 5h4v15H4zM9.5 5h4v15h-4z'/><path d='M15 6l4-1 3 14-4 1z'/>",
    'downloadbook': "<path d='M5 4h9l4 4v6'/><path d='M5 4v16h7'/><path d='M14 4v4h4'/><path d='M17 14v6'/><path d='M14.5 17.5 17 20l2.5-2.5'/>",
    'download': "<path d='M12 4v11'/><path d='M7.5 11.5 12 16l4.5-4.5'/><path d='M5 20h14'/>",
    'star': "<path d='M12 3.5l2.6 5.3 5.9.9-4.3 4.2 1 5.8L12 17l-5.2 2.7 1-5.8-4.3-4.2 5.9-.9z'/>",
    'starfill': "<path fill='currentColor' d='M12 3.5l2.6 5.3 5.9.9-4.3 4.2 1 5.8L12 17l-5.2 2.7 1-5.8-4.3-4.2 5.9-.9z'/>",
    'delete': "<path d='M4 7h16'/><path d='M9 7V4h6v3'/><path d='M6 7l1 13h10l1-13'/><path d='M10 11v6M14 11v6'/>",
    'external': "<path d='M14 4h6v6'/><path d='M20 4l-9 9'/><path d='M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5'/>",
    'addfile': "<path d='M6 3h8l4 4v14H6z'/><path d='M14 3v4h4'/><path d='M12 11v6M9 14h6'/>",
}


def btn_icon(name: str) -> str:
    """Icône SVG décorative (aria-hidden) : le nom accessible est porté par le bouton."""
    return ("<svg class='ico' viewBox='0 0 24 24' width='20' height='20' fill='none' stroke='currentColor' "
            "stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
            + BTN_ICONS.get(name, '') + "</svg>")


def _q(query, key, default=''):
    v = (query or {}).get(key, default)
    return (v[0] if isinstance(v, list) else v) if v else default


def _int(v, default=0):
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return default


LANG_CHOICES = (('fr', 'Français', 'French'), ('en', 'Anglais', 'English'), ('es', 'Espagnol', 'Spanish'),
                ('de', 'Allemand', 'German'), ('it', 'Italien', 'Italian'), ('pt', 'Portugais', 'Portuguese'),
                ('', 'Toutes les langues', 'All languages'))

CSS = """
.wrap{max-width:980px;margin:0 auto}
.btn,button.btn{display:inline-block;margin:0;padding:9px 13px;border-radius:10px;border:1px solid var(--border);background:var(--surface2);color:var(--text);text-decoration:none;font-weight:600;font-size:14px;box-shadow:none;cursor:pointer;min-height:40px}
button.main,.btn.main{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
.btn.ico-btn{display:inline-flex;align-items:center;justify-content:center;width:40px;min-width:40px;height:40px;padding:0;line-height:1;vertical-align:middle}
.btn.ico-btn .ico{display:block;width:20px;height:20px;flex:none}
.btn.ico-btn .ic-play,.btn.ico-btn .ic-pause{display:inline-flex;align-items:center}
.btn.ico-btn .ic-pause{display:none}
.btn.ico-btn.playing .ic-play{display:none}
.btn.ico-btn.playing .ic-pause{display:inline-flex}
.books{list-style:none;margin:0;padding:0}
.books>li{padding:14px 0;border-top:1px solid var(--border)}
.books>li:first-child{border-top:0}
.books h3{margin:0;font-size:18px;overflow-wrap:anywhere}
.books h3:focus{outline-offset:4px}
.acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;align-items:center}
.fields{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}
.fields>div{flex:1;min-width:170px}.fields>div.big{flex:3;min-width:240px}
.fields button{margin-bottom:10px}
details>summary{cursor:pointer;font-weight:600;padding:8px 0}
.skip{position:absolute;left:-9999px}.skip:focus{left:12px;top:12px;z-index:50;background:var(--surface);color:var(--text);padding:12px}
[role=status]{min-height:1.5em;font-weight:600}
kbd{border:1px solid var(--border);border-radius:5px;padding:1px 6px;font-family:var(--font-mono)}
"""

READER_CSS = """
.reader{padding:26px 24px;border-radius:12px;border:1px solid var(--border);background:var(--surface);color:var(--text);line-height:1.7;margin:16px auto;overflow-wrap:break-word}
.reader.light{background:#fff;color:#1a1a1a}.reader.sepia{background:#f6ecd6;color:#3b2f1e}
.reader.dark{background:#16181c;color:#dcdcdc}.reader.contrast{background:#000;color:#fff}
.reader.contrast a,.reader.dark a{color:#8ecbff}.reader.light a,.reader.sepia a{color:#0b4f9e}
.reader.narrow{max-width:32em}.reader.normal{max-width:42em}.reader.wide{max-width:none}
.reader.serif{font-family:Georgia,'DejaVu Serif',serif}.reader.sans{font-family:Verdana,'DejaVu Sans',sans-serif}
.reader.dys{font-family:OpenDyslexic,'Atkinson Hyperlegible',Verdana,'DejaVu Sans',sans-serif;letter-spacing:.05em;word-spacing:.15em;line-height:2}
.reader img{max-width:100%;height:auto}.reader p{margin:0 0 .9em}.reader td,.reader th{padding:4px 8px;vertical-align:top}
.reader .say{background:#ffe27a;color:#111;box-shadow:0 0 0 5px #ffe27a;border-radius:2px}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--border)}
.toc{max-height:50vh;overflow:auto}
@media print{.noprint,.pb-footer,.topnav{display:none!important}body{margin:0;background:#fff}
.reader,.reader *{background:#fff!important;color:#000!important}
.reader{border:0;padding:0;margin:0;max-width:none!important}.reader section{break-before:page}.reader section:first-of-type{break-before:auto}}
"""

# Boutons data-go : une action interne. Les liens d'action portent le jeton secret ajouté au chargement.
JS_COMMON = """
var seen=__SEEN__;  // numéro de la dernière mise à jour reçue : une plus ancienne, répétée, est ignorée
function say(t){var s=document.getElementById('status');if(!s)return;s.textContent='';setTimeout(function(){s.textContent=t},60)}
var used=null;      // dernier bouton utilisé : le focus y revient quand sa ligne est refaite
function unbadge(){var b=document.getElementById('__pb_loading_badge');if(b)b.style.display='none'}
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('button');if(!b||b.type==='submit')return;
 used=b;setTimeout(unbadge,0);
 if(b.dataset.go){e.preventDefault();location.href=b.dataset.go}});
function focusOn(id){var f=id&&document.getElementById(id);if(f){if(!f.matches('a,button,input,select,summary'))f.tabIndex=-1;f.focus()}}
window.__pbBooks=function(d){if(d.n<=seen)return;seen=d.n;
 if(d.html!==undefined){var r=document.getElementById('results');if(r)r.innerHTML=d.html}
 if(d.row){var x=document.getElementById(d.row);if(x){var a=document.activeElement,c=x.contains(a)?a:x.contains(used)?used:null,q='button,a,[tabindex]';
   var i=c?[].indexOf.call(x.querySelectorAll(q),c):-1;x.innerHTML=d.rowHtml;
   if(c){var l=x.querySelectorAll(q),b=l[Math.max(0,Math.min(i,l.length-1))];if(b){b.focus();used=b}}}}
 if(d.msg)say(d.msg);if(d.focus)focusOn(d.focus)};
"""

# Livre protégé : on lit et on écoute librement ; copie et impression de courts extraits seulement.
EXTRACT = B.EXTRACT
LOCKED_CSS = """
#extract{display:none}
@media print{article.reader{display:none!important}#extract{display:block;white-space:pre-wrap;font:12pt/1.6 serif;color:#000}}
"""
LOCKED_JS = """
function picked(){return String(getSelection()||'').trim()}
function cut(s){return (s.length>X.max?s.slice(0,X.max)+'…':s)+'\\n\\n'+X.from}
['copy','cut'].forEach(function(n){document.addEventListener(n,function(e){if(/^(input|textarea)$/i.test(e.target.tagName||''))return;
 var s=picked();e.preventDefault();if(!s)return;e.clipboardData.setData('text/plain',cut(s));say(s.length>X.max?X.tCut:X.tCopied)})});
document.addEventListener('dragstart',function(e){e.preventDefault()});
document.getElementById('b-extract').addEventListener('click',function(){var s=picked();if(!s){say(X.tPick);return}
 document.getElementById('extract').textContent=cut(s);location.href='pb://action/book-print'});
"""

READER_JS = """
var R=__CFG__,engine=R.engine,on=false,cur=-1,timer=0,sent=R.p;
var art=document.getElementById('text'),btn=document.getElementById('b-say');
function para(n){return document.getElementById('p'+n)}
function first(){var top=document.querySelector('.bar').getBoundingClientRect().bottom,l=art.querySelectorAll('[id^=p]');
 for(var i=0;i<l.length;i++){if(/^p\\d+$/.test(l[i].id)&&l[i].getBoundingClientRect().bottom>top+4)return +l[i].id.slice(1)}return 0}
function act(a,q){location.href=R.act+a+'?id='+R.id+'&ch='+R.ch+(q||'')}
function pos(n){if(!R.nopos)act('book-pos','&p='+n)}
function mark(n){var o=art.querySelector('.say');if(o)o.classList.remove('say');cur=n;var e=para(n);
 if(e&&on){e.classList.add('say');var r=e.getBoundingClientRect(),t=document.querySelector('.bar').getBoundingClientRect().bottom;
  if(r.top<t+10||r.bottom>innerHeight-20)window.scrollBy(0,r.top-t-40)}}
function state(v){on=v;btn.classList.toggle('playing',v);var l=v?R.tPause:R.tPlay;btn.title=l;btn.setAttribute('aria-label',l);if(!v){var o=art.querySelector('.say');if(o)o.classList.remove('say')}}
function next(){if(R.next)location.href=R.next+'&say=1';else{state(false);say(R.tEnd)}}
function webSay(n){if(!on)return;var e=para(n);if(!e){next();return}var x=R.texts.length?R.texts[n]:e.innerText;if(!x){webSay(n+1);return}mark(n);
 var parts=x.match(/[^.!?;:]{1,220}[.!?;:]*\\s*/g)||[' '],i=0;
 (function go(){if(!on)return;if(i>=parts.length){webSay(n+1);return}
  var u=new SpeechSynthesisUtterance(parts[i++]);u.lang=R.lang;u.rate=R.rate/100;
  var v=speechSynthesis.getVoices().filter(function(x){return x.lang.slice(0,2)===R.lang.slice(0,2)}).sort(function(a,b){var g=/natural|neural|online|google/i;return g.test(b.name)-g.test(a.name)})[0];if(v)u.voice=v;
  u.onend=go;u.onerror=function(){if(on){state(false);say(R.tNoVoice)}};window.__u=u;speechSynthesis.speak(u)})()}
function toggle(){
 if(on){if(engine==='web'){on=false;speechSynthesis.cancel();pos(Math.max(0,cur))}else act(R.pre+'-stop');state(false);return}
 var n=cur>=0?cur:first();
 if(engine==='web'){if(!window.speechSynthesis){say(R.tNoVoice);return}state(true);speechSynthesis.cancel();webSay(n)}
 else if(engine==='host'){state(true);act(R.pre+'-say','&p='+n)}else say(R.tNoVoice)}
function restart(){cur=-1;if(on){toggle()}cur=0;toggle()}
btn.addEventListener('click',toggle);document.getElementById('b-restart').addEventListener('click',restart);
window.__pbSay=function(d){if(d.id!==R.id||d.ch!==R.ch)return;
 if(d.p>=0){if(!on)state(true);mark(d.p)}else{state(false);if(d.done)next();else if(d.err)say(R.tNoVoice)}};
function step(d){var ls=[].slice.call(art.querySelectorAll('[id^=p]')).filter(function(x){return/^p\\d+$/.test(x.id)});
 var c=cur>=0?cur:first(),n=c+d;if(!para(n))return;var was=on;if(on&&engine!=='web')state(false);
 if(engine==='web'){on=false;speechSynthesis.cancel()}cur=n;if(was)setTimeout(toggle,150);else{var e=para(n);e.tabIndex=-1;e.focus()}}
document.addEventListener('keydown',function(e){if(!e.ctrlKey||!e.shiftKey||e.altKey)return;
 var k=(e.key||'').toLowerCase(),f=/^(input|select|textarea)$/i.test((e.target||{}).tagName||'');
 if(k==='l')toggle();else if(k==='m'){var t=document.getElementById('toc');t.open=true;t.querySelector('summary').focus()}
 else if(f)return;
 else if(k==='arrowright'){if(R.next)location.href=R.next;else say(R.tLast)}
 else if(k==='arrowleft'){if(R.prev)location.href=R.prev;else say(R.tFirst)}
 else if(k==='arrowdown')step(1);else if(k==='arrowup')step(-1);else return;
 e.preventDefault()});
addEventListener('scroll',function(){if(on)return;cur=-1;clearTimeout(timer);timer=setTimeout(function(){var n=first();
 if(n!==sent&&!R.all){sent=n;pos(n)}},2500)});
var target=(R.a&&document.getElementById(R.a))||(R.p>0&&para(R.p));
if(target){target.scrollIntoView();scrollBy(0,-document.querySelector('.bar').offsetHeight-12)}
var place=target?(/^p\\d+$/.test(target.id)?target:target.closest('[id^=p]')||target):document.getElementById('book-title');
place.tabIndex=-1;place.focus({preventScroll:true});
if(R.say){cur=target&&/^p\\d+$/.test(place.id)?+place.id.slice(1):0;setTimeout(toggle,300)}
"""


class BooksMixin:
    """À mélanger dans PrivateBrowser. L'interface fournit _ui_pick_book, _ui_confirm, _message, _print_page."""

    def _books(self) -> B.Library:
        lib = getattr(self, '_book_lib', None)
        if lib is not None and lib.missing and lib.dir.is_dir():      # clé USB rebranchée : relire la vraie bibliothèque
            self._book_lib = lib = B.Library(self.base_dir)
        if lib is None:
            lib = self._book_lib = B.Library(self.base_dir)
            self._book_searches = {}      # clé -> recherche ; en mémoire seulement, jamais dans l'historique
            self._book_flash = ''
            self._book_focus = ''
            self._book_speaker = Speaker()
            self._book_speaking = None
        return lib

    # --- chargement -------------------------------------------------------------------------------
    def books_load(self, tab, url: str) -> None:
        lib = self._books()
        query = parse_qs(urlsplit(url).query, keep_blank_values=True)
        if not _q(query, 'read'):
            lib.sync()
        q = _q(query, 'q').strip()[:200]
        topic = next((t for t in B.GUT_TOPICS if t[0] == _q(query, 't')), None)
        if topic or ('q' in query and q):
            engine = 'gut' if topic else _q(query, 'src', 'free')
            if engine in SEARCH_ENGINES:
                from urllib.parse import quote
                tab.load(SEARCH_ENGINES[engine].replace('{query}', quote(q + ' epub', safe='')))
                return
            key = self._books_search(q, _q(query, 'l', ''), 'gut' if engine == 'gut' else engine == 'web', topic[0] if topic else '', max(1, _int(_q(query, 'n'))))
            query = {'find': [key]}
        keep = {k: _q(query, k) for k in ('read', 'ch', 'p', 'a', 'all', 'find', 'f', 'voices') if _q(query, k)}
        self.books_quiet(tab)
        tab._internal_uri = 'pb://books' + ('?' + urlencode(keep) if keep else '')
        tab.webview.load_html(self.render_books_page(lang=self._effective_lang() or 'fr', query=query), None)

    def _books_reload(self, msg: str = '', focus: str = '', url: str = '') -> None:
        self._book_flash, self._book_focus = msg, focus
        tab = self.current_tab()
        if tab is None:
            return
        cur = str(getattr(tab, '_internal_uri', '') or '')
        tab.load(url or (cur if cur.startswith('pb://books') else 'pb://books'))

    def _books_push(self, key: str, data: dict, page: str = 'pb://books?find=') -> None:
        """Met à jour la page de résultats sans la recharger (le lecteur d'écran garde sa place)."""
        self._book_seq = data['n'] = getattr(self, '_book_seq', 0) + 1
        for k in ('html', 'rowHtml'):
            if k in data:       # jeton d'action seulement : ce n'est pas une page entière
                data[k] = self.sign_internal_html(data[k])
        js = 'window.__pbBooks&&window.__pbBooks(' + json.dumps(data).replace('</', '<\\/') + ');'

        def send(left):
            wait = False
            for t in list(getattr(self, '_tabs', [])):
                if str(getattr(t, '_internal_uri', '') or '') == page + key:
                    loading = getattr(t.webview, 'is_loading', None)
                    if loading and loading():     # du JavaScript lancé maintenant annulerait le chargement
                        wait = True
                        continue
                    try:
                        t.webview.run_javascript(js, None, None, None)
                    except Exception:
                        pass
            if wait and left > 0:
                GLib.timeout_add(150, send, left - 1)
            return False
        GLib.timeout_add(60, send, 60)
        GLib.timeout_add(900, send, 0)        # sans effet si la page l'a déjà reçu (même numéro)

    # --- recherche --------------------------------------------------------------------------------
    def _books_search(self, q: str, lang: str, web, topic: str = '', start: int = 1) -> str:
        for k, s in self._book_searches.items():
            if (s['q'], s['lang'], s['web'], s['topic'], s['start']) == (q, lang, web, topic, start) and not s['failed']:
                return k
        key = secrets.token_hex(6)
        if len(self._book_searches) >= 20:
            self._book_searches.pop(next(iter(self._book_searches)))
        s = self._book_searches[key] = {'q': q, 'lang': lang, 'web': web, 'topic': topic, 'start': start, 'results': None, 'failed': [], 'busy': set()}

        def work():
            try:
                res, failed = B.search(q, lang, web, topic, start)
            except Exception as e:
                print('books search failed:', e)
                res, failed = [], ['?']
            GLib.idle_add(done, res, failed)

        def done(res, failed):
            s['results'], s['failed'] = res, failed
            self._books_formats(key)
            ui = self._effective_lang()
            self._books_push(key, {'html': self._books_results(key, ui), 'msg': self._books_count(s, ui)})
            return False
        threading.Thread(target=work, daemon=True).start()
        return key

    def _books_formats(self, key: str) -> None:
        """Formats proposés pour chaque résultat ; pour Internet Archive, demandés au site puis ajoutés à la page."""
        s = self._book_searches[key]
        later = []
        for i, r in enumerate(s['results']):
            if B.archive_id(r):
                later.append(i)
            else:
                r['formats'] = B.formats(r)
        if not later:
            return

        def one(i):
            try:
                return i, B.formats(s['results'][i])
            except Exception as e:
                print('book formats:', type(e).__name__, e)
                return i, None

        def done(i, found):
            r = s['results'][i]
            if found is None:
                return False
            r['formats'] = found
            r['get'] = any(f['kind'] == 'EPUB' for f in found)
            if r['get'] and not r['ref'].startswith('archive:'):
                r['ref'] = 'archive:' + B.archive_id(r)
            if i not in s['busy']:
                self._books_push(key, {'row': f'r{i}', 'rowHtml': self._books_result_buttons(key, i, self._effective_lang())})
            return False

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(4) as pool:
                for i, found in pool.map(one, later):
                    GLib.idle_add(done, i, found)
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _books_count(s, lang) -> str:
        n = len(s['results'] or [])
        msg = _t(lang, f'{n} résultat{"s" if n > 1 else ""}.', f'{n} result{"" if n == 1 else "s"}.')
        if s['failed']:
            msg += ' ' + _t(lang, 'Sans réponse : ', 'No answer from: ') + ', '.join(s['failed']) + '.'
        return msg

    def _books_result_buttons(self, key: str, i: int, lang: str) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        s = self._book_searches[key]
        r = s['results'][i]
        it = self._books().find_ref(r['ref'])
        if it and it.get('file'):
            out = self._icon_link(self._book_link(it).replace('&', '&amp;'), 'read', f"{tr('Lire', 'Read')} : {r['title']}")
        elif i in s['busy']:
            return f"<span tabindex='-1'>{esc(tr('Téléchargement…', 'Downloading…'))}</span>"
        elif r['get']:
            out = self._icon_btn(f'book-get?s={key}&i={i}', 'downloadbook',
                                 f"{tr('Télécharger et lire', 'Download and read')} : {r['title']}", 'main')
        elif r.get('epub'):
            out = self._icon_link(esc(r['epub']), 'download',
                                  f"{tr('Télécharger l’EPUB (nouvel onglet)', 'Download EPUB (new tab)')} : {r['title']}")
        else:
            out = ''
        fav = bool(it and it.get('favorite'))
        fav_label = tr('Retirer des favoris', 'Remove from favourites') if fav else tr('Ajouter aux favoris', 'Add to favourites')
        out += self._icon_btn(f'book-fav?s={key}&i={i}', 'starfill' if fav else 'star', f"{fav_label} : {r['title']}")
        for f in r.get('formats') or []:
            if f['kind'] == 'EPUB':        # déjà proposé par « Télécharger et lire »
                continue
            label = {'HTML': tr('Lire en ligne', 'Read online')}.get(f['kind'], f['kind'])
            out += (f"<a class='btn' href='{esc(f['url'])}'>{esc(label)}{esc(' (' + f['size'] + ')' if f['size'] else '')}"
                    f"<span class='vh'>{esc(' : ' + r['title'])}</span></a>")
        return out + self._icon_link(esc(r['page']), 'external',
                                     f"{tr('Voir la page (nouvel onglet)', 'View page (new tab)')} : {r['title']}")

    def _books_results(self, key: str, lang: str) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        s = self._book_searches[key]
        if s['results'] is None:
            return f"<p>{esc(tr('Recherche en cours…', 'Searching…'))}</p>"
        rows = []
        for i, r in enumerate(s['results']):
            sub = ' — '.join(x for x in (r['author'], r['source']) if x)
            rows.append(f"<li><h3>{esc(r['title'])}</h3><div class='note'>{esc(sub)}</div>"
                        + (f"<div class='note'>{esc(r['excerpt'])}</div>" if r.get('excerpt') else '')
                        + f"<div class='acts' id='r{i}'>{self._books_result_buttons(key, i, lang)}</div></li>")
        more = s['results'][-1].get('more') if s['results'] and s['web'] == 'gut' else 0
        nxt = "<div class='acts'><a class='btn main' href='" + esc('pb://books?' + urlencode({'q': s['q'], 'src': 'gut', 't': s['topic'], 'l': s['lang'], 'n': more})).replace('pb:&#8203;//', 'pb://') + f"'>{esc(tr('Livres suivants', 'More books'))}</a></div>" if more else ''
        return (f"<p>{esc(self._books_count(s, lang))}</p>"
                + (f"<ul class='books'>{''.join(rows)}</ul>{nxt}" if rows else
                   f"<p>{esc(tr('Essayez avec moins de mots, ou une autre langue.', 'Try fewer words, or another language.'))}</p>"))

    def _books_get(self, key: str, i: int) -> None:
        s = self._book_searches.get(key)
        if not s or not s['results'] or i >= len(s['results']) or i in s['busy']:
            return
        r, lang = s['results'][i], self._effective_lang()
        s['busy'].add(i)
        self._books_push(key, {'row': f'r{i}', 'rowHtml': self._books_result_buttons(key, i, lang),
                               'msg': _t(lang, 'Téléchargement de ', 'Downloading ') + r['title']})

        def work():
            err, tmp = '', None
            try:
                data = B.download(r)
                with tempfile.NamedTemporaryFile(suffix='.epub', delete=False) as f:
                    tmp = f.name
                    f.write(data)
            except BookError as e:
                err = str(e)
            except Exception as e:
                print('book download failed:', e)
                err = _t(lang, 'Téléchargement impossible. Vérifiez la connexion, puis réessayez.',
                         'Download failed. Check your connection and try again.')
            GLib.idle_add(done, tmp, err)

        def done(tmp, err):
            s['busy'].discard(i)
            if tmp:
                try:
                    self._books().add_file(tmp, r)
                    self.files_refresh_index()
                except (BookError, OSError) as e:
                    err = str(e)
                Path(tmp).unlink(missing_ok=True)
            self._books_push(key, {'row': f'r{i}', 'rowHtml': self._books_result_buttons(key, i, lang),
                                   'msg': err or r['title'] + _t(lang, ' : prêt à lire.', ': ready to read.'),
                                   })
            return False
        threading.Thread(target=work, daemon=True).start()

    def books_on_download(self, path, private: bool) -> bool:
        """Un EPUB vient d'être téléchargé par le navigateur : copie prête à lire dans la bibliothèque."""
        if private or not str(path).lower().endswith(('.epub', '.epubx')) or not self._books().prefs['auto_epub']:
            return False
        try:
            it = self._books().add_file(path)
            self.files_refresh_index()
        except (BookError, OSError) as e:
            print('book import failed:', e)
            return False
        self._announce(_t(self._effective_lang(), 'Ajouté à pb://books : ', 'Added to pb://books: ') + it['title'])
        GLib.idle_add(lambda: self.new_tab(self._book_link(it)) and False)      # s'ouvre comme un PDF
        return True

    def books_open_target(self, url) -> bool:
        """Livre ouvert depuis le système (double-clic sur un .epub) : ajouté à la bibliothèque, puis affiché."""
        u = urlsplit(str(url or ''))
        if u.scheme.lower() != 'file' or u.netloc not in ('', 'localhost') or not u.path.lower().endswith(('.epub', '.epubx')):
            return False
        try:
            link = self._book_link(self._books().add_file(url2pathname(u.path)))
            self.files_refresh_index()
        except (BookError, OSError) as e:
            why = str(e)
            GLib.idle_add(lambda: self._message(_t(self._effective_lang(), 'Livres', 'Books'), why) and False)
            link = 'pb://books'
        self.new_tab(link)
        return True

    def books_open_file(self, path) -> None:
        try:
            self.new_tab(self._book_link(self._books().add_file(path)))
        except (BookError, OSError) as e:
            self._message(_t(self._effective_lang(), 'Livres', 'Books'), str(e))

    def _books_fetch(self, it: dict) -> None:
        """Télécharge un livre gardé en favori, puis l'ouvre."""
        lang, tab = self._effective_lang(), self.current_tab()
        self._announce(_t(lang, 'Téléchargement de ', 'Downloading ') + it['title'])

        def work():
            data, err = b'', ''
            try:
                data = B.download(it)
            except BookError as e:
                err = str(e)
            except Exception as e:
                print('book download failed:', e)
                err = _t(lang, 'Téléchargement impossible. Vérifiez la connexion, puis réessayez.',
                         'Download failed. Check your connection and try again.')
            GLib.idle_add(done, data, err)

        def done(data, err):
            if not err:
                try:
                    with tempfile.TemporaryDirectory() as d:
                        p = Path(d) / 'livre.epub'
                        p.write_bytes(data)
                        new = self._books().add_file(p, it)
                    if tab in getattr(self, '_tabs', []):
                        tab.load(self._book_link(new))
                    return False
                except (BookError, OSError) as e:
                    err = str(e)
            self._message(_t(lang, 'Livres', 'Books'), err)
            return False
        threading.Thread(target=work, daemon=True).start()

    # --- lecture vocale ---------------------------------------------------------------------------
    def books_quiet(self, tab=None) -> None:
        """Arrête la voix (de cet onglet seulement si précisé)."""
        cur = getattr(self, '_book_speaking', None)
        if cur and (tab is None or cur['tab'] is tab):
            self._book_speaking = None
            self._book_speaker.stop()

    def _books_say(self, it: dict, ch: int, p: int) -> None:
        lib = self._books()

        def moved(n):
            if n is None:
                lib.save()
            else:
                it['pos'] = [ch, n]
        self._books_speak(it['id'], ch, p, lib.open(it).chapter(ch)['paras'], self._book_lang(it), moved)

    def _book_lang(self, it: dict) -> str:
        """Langue du livre ; beaucoup de livres numérisés ne la disent pas : elle est alors reconnue dans le texte."""
        known = SP._short(it.get('lang') or 'x')
        if known in SP._WORDS:
            return known
        if not it.get('heard'):
            book = self._books().open(it)
            text = ' '.join(' '.join(book.chapter(i)['paras']) for i in sorted({min(1, book.count - 1), book.count // 2}))
            it['heard'] = SP.detect_lang(text, self._effective_lang() or 'fr')
        return it['heard']

    def _voice_install(self, name: str) -> None:
        tr, tab = lambda fr, en: _t(self._effective_lang(), fr, en), self.current_tab()  # noqa: E731
        if name not in SP.VOICES or getattr(self, '_voice_busy', False):
            return
        label, size, _sha = SP.VOICES[name]
        if not self._ui_confirm(tr(f'Installer la voix {label} ?', f'Install the voice {label}?'),
                                tr(f'{size} Mo à télécharger, et 25 Mo de plus la première fois. La voix parle ensuite sans Internet : vos textes restent sur cet ordinateur.',
                                   f'{size} MB to download, plus 25 MB the first time. The voice then speaks offline: your texts stay on this computer.')):
            return
        self.books_quiet()
        self._voice_busy, url, last = True, str(getattr(tab, '_internal_uri', '') or ''), [-10]

        def tell(text):
            def run():
                self._announce(text)
                if tab in getattr(self, '_tabs', []) and str(getattr(tab, '_internal_uri', '') or '') == url:
                    tab.webview.run_javascript('say(' + json.dumps(text) + ')', None, None, None)
                return False
            GLib.idle_add(run)

        def progress(pc):
            if pc >= last[0] + 10 or pc < last[0]:
                last[0] = pc
                tell(tr(f'Téléchargement de la voix : {pc} %', f'Downloading the voice: {pc}%'))

        def work():
            try:
                SP.install(name, progress)
                msg = tr(f'Voix {label} installée.', f'Voice {label} installed.')
                GLib.idle_add(lambda: self._voice_ready(name, tab, url) and False)
            except Exception as e:
                print('voice install:', repr(e))
                msg = tr('La voix n’a pas pu être installée : ', 'The voice could not be installed: ') + (getattr(e, 'strerror', None) or str(e))[:160]
            self._voice_busy = False
            tell(msg)
        threading.Thread(target=work, daemon=True).start()

    def _voice_ready(self, name, tab, url) -> None:
        self._books().set_prefs({'voice': name})
        if tab in getattr(self, '_tabs', []) and str(getattr(tab, '_internal_uri', '') or '') == url:
            tab.load(url)

    def _books_speak(self, ident: str, ch: int, p: int, paras, voice: str, moved) -> None:
        """Lit des paragraphes dans l'onglet actuel ; moved(n) à chaque paragraphe, moved(None) à la fin."""
        tab = self.current_tab()
        self.books_quiet()
        cur = self._book_speaking = {'tab': tab}
        url = str(getattr(tab, '_internal_uri', '') or '')

        def push(**d):
            js = 'window.__pbSay&&window.__pbSay(' + json.dumps({'id': ident, 'ch': ch, **d}) + ');'
            try:
                tab.webview.run_javascript(js, None, None, None)
            except Exception:
                pass

        def para(n):
            if self._book_speaking is not cur:
                return False
            # onglet fermé ou parti sur une autre page : on se tait
            if tab not in getattr(self, '_tabs', []) or str(getattr(tab, '_internal_uri', '') or '') != url:
                self.books_quiet()
                return False
            if moved:
                moved(n)
            push(p=n)
            return False

        def end(done):
            if self._book_speaking is cur:
                self._book_speaking = None
                if moved:
                    moved(None)
                push(p=-1, done=done, err=not done)
            return False
        def watch():       # onglet fermé ou page quittée au milieu d'un paragraphe : silence tout de suite
            if self._book_speaking is not cur:
                return False
            if tab not in getattr(self, '_tabs', []) or str(getattr(tab, '_internal_uri', '') or '') != url:
                self.books_quiet()
                return False
            return True
        GLib.timeout_add(400, watch)
        self._book_speaker.start(paras, p, voice, self._books().prefs['rate'],
                                 lambda n: GLib.idle_add(para, n), lambda d: GLib.idle_add(end, d),
                                 self._books().prefs.get('voices', {}).get(SP._short(voice), ''))

    # --- actions pb://action/book-* ---------------------------------------------------------------
    def handle_books_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('book-'):
            return False
        lib, lang = self._books(), self._effective_lang()
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        if action in ('book-get', 'book-fav', 'book-import', 'book-fetch') and self.private_refused():
            return True
        try:
            self._books_action(action, qs, lib, tr)
        except (BookError, OSError) as e:
            self._message(tr('Livres', 'Books'), str(e))
        except Exception as e:           # jamais de bouton qui ne fait rien sans rien dire
            print('book action failed:', action, repr(e))
            self._message(tr('Livres', 'Books'), tr('Cette action a échoué : ', 'This action failed: ') + repr(e)[:200])
        return True

    def _books_action(self, action, qs, lib, tr) -> None:
        it = lib.get(_q(qs, 'id'))
        if action == 'book-get':
            self._books_get(_q(qs, 's'), _int(_q(qs, 'i')))
        elif action == 'book-fav':
            key, i = _q(qs, 's'), _int(_q(qs, 'i'))
            s = self._book_searches.get(key)
            if s and s['results'] and i < len(s['results']):
                old = lib.find_ref(s['results'][i]['ref'])
                on = not (old and old.get('favorite'))
                if on:
                    lib.add_favorite(s['results'][i])
                elif old.get('file'):
                    old['favorite'] = False
                    lib.save()
                else:
                    lib.remove(old)
                self._books_push(key, {'row': f'r{i}', 'rowHtml': self._books_result_buttons(key, i, self._effective_lang()),
                                       'msg': tr('Ajouté aux favoris, dans « Mes livres ».', 'Added to favourites, in “My books”.') if on
                                       else tr('Retiré des favoris.', 'Removed from favourites.')})
        elif action == 'book-import':
            path = self._ui_pick_book(False, tr('Ajouter un livre', 'Add a book'))
            if path:
                it = lib.add_file(path)
                self.files_refresh_index()
                self._books_reload(it['title'] + tr(' : ajouté.', ': added.'), 'b-' + it['id'], 'pb://books')
        elif action == 'book-auto':
            lib.set_prefs({'auto_epub': not lib.prefs['auto_epub']})
            self._books_reload(tr('Réglage enregistré.', 'Setting saved.'), 'b-auto')
        elif action == 'book-default':
            self._default_epub_dialog()
        elif action == 'book-print':
            self._print_page()
        elif action == 'book-stop':
            self.books_quiet()
            lib.save()
        elif action == 'book-voice':
            self._voice_install(_q(qs, 'n'))
        elif action == 'book-voice-use':
            lib.set_prefs({'voice': _q(qs, 'n')})
            self._books_reload(tr('Voix choisie.', 'Voice chosen.'))
        elif action == 'book-voice-try':
            name = _q(qs, 'n')
            code = name.split('_')[0]
            words = {'fr': 'Bonjour ! Voici ma voix. Je peux vous lire un livre, un texte ou une page.', 'en': 'Hello! This is my voice. I can read you a book, a text or a page.',
                     'es': '¡Hola! Esta es mi voz. Puedo leerle un libro.', 'de': 'Guten Tag! Das ist meine Stimme. Ich kann Ihnen ein Buch vorlesen.',
                     'it': 'Buongiorno! Questa è la mia voce. Posso leggerle un libro.', 'pt': 'Olá! Esta é a minha voz. Posso ler um livro para você.'}
            if name in SP.installed(code):
                self.books_quiet()
                self._book_speaker.start([words.get(code, words['en'])], 0, code, lib.prefs['rate'], lambda _n: None, lambda _d: None, name)
        elif action == 'book-prefs':
            lib.set_prefs({k: _q(qs, k) for k in ('size', 'font', 'colors', 'width', 'rate', 'voice')})
            if not it:
                self._books_reload(tr('Réglage enregistré.', 'Setting saved.'), 'rate')
            else:
                pos = it.get('pos') or [0, 0]
                self._books_reload(tr('Présentation modifiée.', 'Display updated.'), '',
                                   self._book_link(it, _int(_q(qs, 'ch')), pos[1] if pos[0] == _int(_q(qs, 'ch')) else 0))
        elif action == 'book-folder-del':
            f = next((x for x in lib.folders if x['id'] == _q(qs, 'f')), None)
            if f and self._ui_confirm(tr('Supprimer ce dossier ?', 'Delete this folder?'),
                                      tr(f'« {f["name"]} » sera supprimé. Ses livres seront gardés, sans dossier.',
                                         f'"{f["name"]}" will be deleted. Its books are kept, without a folder.')):
                lib.remove_folder(f['id'])
                self._books_reload(tr('Dossier supprimé.', 'Folder deleted.'), 'h-lib', 'pb://books')
        elif it is None:
            return
        elif action == 'book-fetch':
            self._books_fetch(it)
        elif action == 'book-pos':
            it['pos'] = [_int(_q(qs, 'ch')), _int(_q(qs, 'p'))]
            lib.save()
        elif action == 'book-say':
            self._books_say(it, _int(_q(qs, 'ch')), _int(_q(qs, 'p')))
        elif action == 'book-star':
            it['favorite'] = not it.get('favorite')
            lib.save()
            self._books_reload(tr('Ajouté aux favoris.', 'Added to favourites.') if it['favorite']
                               else tr('Retiré des favoris.', 'Removed from favourites.'), 's-' + it['id'])
        elif action == 'book-move':
            name = _q(qs, 'new').strip()
            fid = lib.folder(name) if name else _q(qs, 'folder')
            lib.move(it, fid if any(x['id'] == fid for x in lib.folders) else '')
            where = next((x['name'] for x in lib.folders if x['id'] == it['folder']), tr('sans dossier', 'no folder'))
            self._books_reload(it['title'] + tr(' : rangé dans ', ': moved to ') + where + '.', 'h-lib')
        elif action == 'book-del':
            if self._ui_confirm(tr('Supprimer ce livre ?', 'Delete this book?'),
                                tr(f'« {it["title"]} » sera retiré de la bibliothèque et sa copie effacée.',
                                   f'"{it["title"]}" will be removed from the library and its copy erased.')):
                self.books_quiet()
                lib.remove(it)
                self._books_reload(tr('Livre supprimé.', 'Book deleted.'), 'h-lib')
        elif action == 'book-export':
            if it.get('buyer') and _q(qs, 'as') != 'epubx':
                raise BookError(tr('Ce livre est protégé : il ne peut pas être converti.', 'This book is protected: it cannot be converted.'))
            kind = 'epubx' if it.get('buyer') else 'html' if _q(qs, 'as') == 'html' else 'epub' if _q(qs, 'as') == 'epub' else 'txt'
            from core.downloads import safe_name
            path = self._ui_pick_book(True, tr('Enregistrer sous', 'Save as'), safe_name(it['title'])[:120] + '.' + kind)
            if path:
                if kind in ('epub', 'epubx'):
                    Path(path).write_bytes(lib.file(it).read_bytes())
                else:
                    book = lib.open(it)
                    Path(path).write_text(B.book_text(book) if kind == 'txt' else
                                          B.book_html(book, it['title'], it.get('author', ''), it.get('lang', '')), encoding='utf-8')
                self._message(tr('Livre enregistré', 'Book saved'), str(path))

    # --- rendu ------------------------------------------------------------------------------------
    @staticmethod
    def _book_btn(action: str, label: str, title: str = '', cls: str = '', ident: str = '') -> str:
        hidden = f"<span class='vh'>{esc(' : ' + title)}</span>" if title else ''
        return (f"<button type='button' class='btn {cls}'" + (f" id='{ident}'" if ident else '')
                + f" data-go='pb://action/{esc(action)}'>{esc(label)}{hidden}</button>")

    def _book_ai_btn(self, it: dict) -> str:
        """Tout le livre dans le Carnet IA, en un clic. Jamais pour un livre protégé."""
        if not it.get('file') or it.get('buyer'):
            return ''
        label = _t(self._effective_lang(), 'Analyser avec l’IA', 'Analyse with the AI')
        return self._book_btn('nb-book?id=' + it['id'], label, it.get('title') or '')

    @staticmethod
    def _icon_btn(action: str, icon: str, label: str, cls: str = '', ident: str = '') -> str:
        """Bouton d'action en icône seule ; le texte traduit reste dans title et aria-label."""
        title = esc(label)
        return (f"<button type='button' class='btn ico-btn {cls}'" + (f" id='{ident}'" if ident else '')
                + f" title='{title}' aria-label='{title}' data-go='pb://action/{esc(action)}'>{btn_icon(icon)}</button>")

    @staticmethod
    def _icon_link(href: str, icon: str, label: str, cls: str = '', ident: str = '') -> str:
        """Lien d'action en icône seule ; le texte traduit reste dans title et aria-label."""
        title = esc(label)
        return (f"<a class='btn ico-btn {cls}'" + (f" id='{ident}'" if ident else '')
                + f" href='{href}' title='{title}' aria-label='{title}'>{btn_icon(icon)}</a>")

    @staticmethod
    def _book_link(it: dict, ch=None, p=None) -> str:
        """Adresse de lecture. Dans un href : ne pas passer par esc(), qui neutralise « pb:// »."""
        pos = it.get('pos') or [0, 0]
        ch, p = pos[0] if ch is None else ch, (pos[1] if ch is None else 0) if p is None else p
        return f"pb://books?read={it['id']}&ch={_int(ch)}" + (f'&p={_int(p)}' if p else '')

    def _books_html(self, lang, title, body, script, extra_css='', csp='') -> str:
        flash, focus = self._book_flash, self._book_focus
        self._book_flash = self._book_focus = ''
        tail = (f'setTimeout(function(){{say({json.dumps(flash)})}},400);' if flash else '') + \
               (f'focusOn({json.dumps(focus)});' if focus else '')
        vh = '.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}'
        # Pas de « form-action » ici : WebKitGTK annule alors tous les chargements suivants de l'onglet.
        return (f"<!doctype html>\n<html lang=\"{lang}\">\n<head>\n<meta charset=\"utf-8\">"
                "<meta http-equiv=\"Content-Security-Policy\" content=\"" + (csp or "default-src 'none'; img-src data:; "
                "style-src 'unsafe-inline'; script-src 'unsafe-inline'") + "\">"
                f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>{esc(title)}</title>"
                f"{self._page_style(CSS + vh + extra_css)}</head>\n<body><div class=\"wrap\">{body}{self._local_footer(lang)}</div>"
                f"<script>{JS_COMMON.replace('__SEEN__', str(getattr(self, '_book_seq', 0)))}{script}{tail.replace('</', '<' + chr(92) + '/')}</script></body></html>")

    def render_books_page(self, lang: str = 'fr', query=None) -> str:
        lang = 'en' if lang == 'en' else 'fr'
        lib = self._books()
        it = lib.get(_q(query, 'read'))
        if it is not None:
            try:
                return self._render_reader(lang, it, query)
            except (BookError, OSError) as e:
                self._book_flash = str(e)
        return self._render_voices(lang) if _q(query, 'voices') else self._render_library(lang, query)

    def _render_voices(self, lang) -> str:
        """Paramètres › Voix de lecture : une voix par langue, à écouter et à installer."""
        tr, pr = lambda fr, en: _t(lang, fr, en), self._books().prefs  # noqa: E731
        ui = lang if lang in SP._WORDS else 'fr'
        body = [self._local_nav(lang, 'books'), f"<h1>{esc(tr('Voix de lecture', 'Reading voices'))}</h1><p id='status' role='status'></p>",
                f"<p>{esc(tr('Ces voix lisent les livres, les textes et les podcasts. Elles parlent sur cet ordinateur, sans Internet.', 'These voices read books, texts and podcasts. They speak on this computer, offline.'))}</p>",
                f"<form action='pb://action/book-prefs' method='get' class='box'><div class='fields'><div><label for='rate'>{esc(tr('Vitesse', 'Speed'))}</label><select id='rate' name='rate'>"
                + ''.join(f"<option value='{n}'{' selected' if n == pr['rate'] else ''}>{n} %</option>" for n in B.RATES) + f"</select></div><button type='submit'>{esc(tr('Appliquer', 'Apply'))}</button></div></form>"]
        for code, fr, en in sorted(LANG_CHOICES[:-1], key=lambda c: c[0] != ui):
            have, more = SP.installed(code) if SP.piper_voice(code) else [], SP.offered(code)
            now = pr.get('voices', {}).get(code)
            now = now if now in have else have[0] if have else ''
            rows = []
            for n in have:
                label = SP.VOICES[n][0] if n in SP.VOICES else n
                rows.append(f"<li><strong>{esc(label)}</strong>{' ✓ ' + esc(tr('choisie', 'chosen')) if n == now else ''}<div class='acts'>{self._book_btn('book-voice-try?n=' + n, tr('Écouter', 'Listen'), label)}"
                            + ('' if n == now else self._book_btn('book-voice-use?n=' + n, tr('Choisir', 'Choose'), label)) + '</div></li>')
            for n in more:
                rows.append(f"<li>{esc(SP.VOICES[n][0])} ({SP.VOICES[n][1]} {tr('Mo', 'MB')})<div class='acts'>{self._book_btn('book-voice?n=' + n, tr('Installer', 'Install'), SP.VOICES[n][0])}</div></li>")
            if not have:
                rows.insert(0, f"<li>{esc(tr('Pour le moment : la voix simple de l’ordinateur.', 'For now: the computer’s basic voice.'))}</li>")
            body.append(f"<section class='box'><h2>{esc(tr(fr, en))}</h2><ul class='books'>{''.join(rows)}</ul></section>")
        return self._books_html(lang, tr('Voix de lecture', 'Reading voices'), ''.join(body), '')

    def _render_library(self, lang, query) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        lib, key = self._books(), _q(query, 'find')
        s = self._book_searches.get(key)
        src_now = 'gut' if s and s['web'] == 'gut' else 'web' if s and s['web'] else 'free'
        sources = [('free', tr('Livres libres et gratuits (Gutenberg, Wikisource, Internet Archive)',
                               'Free books (Gutenberg, Wikisource, Internet Archive)')),
                   ('gut', tr('Projet Gutenberg seulement', 'Project Gutenberg only')),
                   ('web', tr('Tous les livres et livres audio, avec ProAppli Search', 'All books and audiobooks, with ProAppli Search'))]
        sources += [(n, n + tr(' (nouvelle page)', ' (new page)')) for n in SEARCH_ENGINES if n != 'ProAppli Search']
        opts = ''.join(f"<option value='{esc(v)}'{' selected' if v == src_now else ''}>{esc(n)}</option>" for v, n in sources)
        now = s['lang'] if s else lang
        langs = ''.join(f"<option value='{c}'{' selected' if c == now else ''}>{esc(tr(f, e))}</option>" for c, f, e in LANG_CHOICES)
        body = [self._local_nav(lang, 'books'), f"<h1>{esc(tr('Livres', 'Books'))}</h1><p id='status' role='status'></p>",
                f"<section class='box' aria-labelledby='h-find'><h2 id='h-find'>{esc(tr('Chercher un livre', 'Find a book'))}</h2>"
                f"<form action='pb://books' method='get' role='search'><div class='fields'>"
                f"<div class='big'><label for='q'>{esc(tr('Titre ou auteur', 'Title or author'))}</label>"
                f"<input type='text' id='q' name='q' required value='{esc(s['q'] if s else '')}'></div>"
                f"<div class='big'><label for='src'>{esc(tr('Où chercher', 'Where to search'))}</label><select id='src' name='src'>{opts}</select></div>"
                f"<div><label for='l'>{esc(tr('Langue du livre', 'Book language'))}</label><select id='l' name='l'>{langs}</select></div>"
                f"<button type='submit'>{esc(tr('Chercher', 'Search'))}</button></div></form></section>"]
        shelf = ''.join(f"<li><a class='btn' href='pb://books?t={c}&amp;l={esc(now)}'{' aria-current=' + chr(39) + 'true' + chr(39) if s and s['topic'] == c else ''}>{esc(tr(f, e))}</a></li>" for c, f, e, _x in B.GUT_TOPICS)
        body.append(f"<section class='box' aria-labelledby='h-gut'><h2 id='h-gut'>{esc(tr('Projet Gutenberg : des milliers de livres gratuits', 'Project Gutenberg: thousands of free books'))}</h2>"
                    f"<ul class='acts' style='list-style:none;padding:0'>{shelf}</ul><p class='note'><a href='https://www.gutenberg.org/'>gutenberg.org</a> : {esc(tr('livres libres de droits aux États-Unis. En France, un livre récent peut encore être protégé.', 'books out of copyright in the USA. Elsewhere, a recent book may still be protected.'))}</p></section>")
        if s:
            def shop_list(title, links):
                return f"<h3>{esc(title)}</h3><ul class='acts' style='list-style:none;padding:0'>" + ''.join(
                    f"<li><a class='btn' href='{esc(u)}'>{esc(n)}</a></li>" for n, u in links) + '</ul>'
            what = tr(*next((t[1:3] for t in B.GUT_TOPICS if t[0] == s['topic']), ('', ''))) or s['q']
            buy, other = B.shops(s['q'])
            shops = (f"<section class='box' aria-labelledby='h-buy'><h2 id='h-buy'>{esc(tr('Acheter ou chercher ailleurs', 'Buy or search elsewhere'))}</h2>"
                     f"<p class='note'>{esc(tr('Chaque lien s’ouvre dans un nouvel onglet. Rien n’est envoyé à ces sites avant votre clic. Les livres achetés avec un verrou numérique (DRM) se lisent dans l’application du vendeur.', 'Each link opens in a new tab. Nothing is sent to these sites before you click. Books bought with DRM must be read in the seller’s app.'))}</p>"
                     + shop_list(tr('Librairies', 'Bookshops'), buy) + shop_list(tr('Autres catalogues', 'Other catalogues'), other) + '</section>')
            body.append(f"<section class='box' aria-labelledby='h-res'><h2 id='h-res'>{esc(tr('Résultats pour', 'Results for'))} "
                        f"« {esc(what)} »</h2><div id='results'>{self._books_results(key, lang)}</div></section>" + (shops if s['q'] else ''))
            if s['results'] is None and not self._book_flash:
                self._book_flash = tr('Recherche en cours…', 'Searching…')
            self._book_focus = self._book_focus or 'h-res'

        # bibliothèque
        folder = _q(query, 'f')
        names = {x['id']: x['name'] for x in lib.folders}
        shown = [x for x in lib.items if not folder or (x.get('favorite') if folder == 'fav' else x.get('folder') == folder)]
        shown.sort(key=lambda x: (x.get('title') or '').casefold())

        def tab(fid, label, n):
            cur = " aria-current='page'" if fid == folder else ''
            return f"<a class='btn'{cur} href='pb://books{'?f=' + fid if fid else ''}'>{esc(label)} ({n})</a>"
        nav = tab('', tr('Tous les livres', 'All books'), len(lib.items)) + \
            tab('fav', '★ ' + tr('Favoris', 'Favourites'), sum(bool(x.get('favorite')) for x in lib.items)) + \
            ''.join(tab(x['id'], '📁 ' + x['name'], sum(b.get('folder') == x['id'] for b in lib.items)) for x in lib.folders)
        rows = ''.join(self._books_row(x, names, lang) for x in shown) or \
            f"<li>{esc(tr('Aucun livre ici pour le moment.', 'No books here yet.'))}</li>"
        body.append(
            f"<section class='box' aria-labelledby='h-lib'><h2 id='h-lib'>{esc(tr('Mes livres', 'My books'))}</h2>"
            f"<div class='acts'>{self._icon_btn('book-import', 'addfile', tr('Ajouter un fichier (EPUB, EPUBX, TXT, HTML)', 'Add a file (EPUB, EPUBX, TXT, HTML)'), cls='main', ident='b-import')}</div>"
            f"<nav class='acts' aria-label='{esc(tr('Dossiers de livres', 'Book folders'))}'>{nav}</nav>"
            + (f"<div class='acts'>{self._icon_btn('book-folder-del?f=' + folder, 'delete', tr('Supprimer ce dossier', 'Delete this folder'))}</div>"
               if folder in names else '')
            + f"<ul class='books'>{rows}</ul>"
            f"<p>{esc(tr('Quand je clique sur un fichier EPUB, l’ajouter ici et l’ouvrir :', 'When I click an EPUB file, add it here and open it:'))} "
            f"<strong>{esc(tr('oui', 'yes') if lib.prefs['auto_epub'] else tr('non', 'no'))}</strong> "
            f"{self._book_btn('book-auto', tr('Changer', 'Change'), tr('ajout automatique', 'automatic adding'), ident='b-auto')}</p>"
            f"<p>{esc(tr('Vos fichiers .epub peuvent aussi s’ouvrir ici par un double-clic :', 'Your .epub files can also open here with a double-click:'))} "
            f"{self._book_btn('book-default', tr('Lire les EPUB avec Private Browser', 'Read EPUB files with Private Browser'), '', ident='b-default')}</p>"
            f"<p class='note'>{esc(tr('Vos livres restent sur cet ordinateur. Un fichier protégé par un verrou numérique (DRM) ne peut pas être lu ici.', 'Your books stay on this computer. DRM-protected files cannot be read here.'))}</p></section>")
        sites = 'Sci-Hub, Library Genesis, Anna’s Archive, UbuWeb'
        body.append(f"<p class='note' id='not-related' style='text-align:center'>{esc(tr(f'Sans lien avec {sites} ou The Pirate Bay.', f'Not related to {sites}, or The Pirate Bay.'))}</p>")
        return self._books_html(lang, tr('Livres', 'Books'), ''.join(body), '')

    def _book_owner(self, it: dict) -> str:
        """« Livre protégé, exemplaire de David (npub1…) », ou rien pour un livre ordinaire."""
        npub = str(it.get('buyer') or '')
        if not npub:
            return ''
        from core import epubx, nostr
        name = next((x.name for x in nostr.load_identity_store(self.base_dir).identities if x.npub == npub), '')
        who = f'{name} ({epubx.short(npub)})' if name else epubx.short(npub)
        return '🔒 ' + _t(self._effective_lang(), 'Livre protégé, exemplaire de ', 'Protected book, copy of ') + who

    def book_page_locked(self, tab=None) -> bool:
        """La page affichée est-elle un livre protégé ? Alors ni enregistrement de la page, ni envoi à l'IA."""
        tab = tab or self.current_tab()
        u = urlsplit(str(getattr(tab, '_internal_uri', '') or getattr(tab, 'uri', '') or ''))
        if u.scheme != 'pb' or u.netloc != 'books':
            return False
        it = self._books().get(_q(parse_qs(u.query), 'read'))
        return bool(it and it.get('buyer'))

    def book_locked_refused(self) -> bool:
        if not self.book_page_locked():
            return False
        self._message(_t(self._effective_lang(), 'Livres', 'Books'), _t(self._effective_lang(), 'Ce livre est protégé : sa page ne peut pas être enregistrée. Vous pouvez copier ou imprimer un court extrait.',
                                                                       'This book is protected: its page cannot be saved. You can copy or print a short excerpt.'))
        return True

    def _books_row(self, it, names, lang) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        title, ident = it.get('title') or '?', it['id']
        pos = it.get('pos') or [0, 0]
        info = [self._book_owner(it), it.get('author'), names.get(it.get('folder'), ''), it.get('source')]
        if it.get('file') and pos != [0, 0]:
            info.append(tr(f"lu jusqu’à la partie {pos[0] + 1} sur {it.get('chapters', 1)}", f"read up to part {pos[0] + 1} of {it.get('chapters', 1)}"))
        fav = bool(it.get('favorite'))
        star = tr('Retirer des favoris', 'Remove from favourites') if fav else tr('Ajouter aux favoris', 'Add to favourites')
        acts, more = '', ''
        if it.get('file'):
            go = tr('Continuer la lecture', 'Continue reading') if pos != [0, 0] else tr('Lire', 'Read')
            acts = self._icon_link(self._book_link(it).replace('&', '&amp;'), 'read', f"{go} : {title}", ident='b-' + ident)
            formats = ((('epubx', tr('Copier le fichier protégé (EPUBX)', 'Copy the protected file (EPUBX)')),) if it.get('buyer') else (
                ('txt', tr('Enregistrer en texte (TXT)', 'Save as text (TXT)')),
                ('html', tr('Enregistrer en page web (HTML)', 'Save as web page (HTML)')),
                *((('epub', tr('Copier le fichier EPUB', 'Copy the EPUB file')),) if it['file'].endswith('.epub') else ())))
            more = ''.join(self._icon_btn(f'book-export?id={ident}&as={k}', 'saveas', f"{label} : {title}") for k, label in formats)
        elif str(it.get('page', '')).startswith(('https://', 'http://')):
            if str(it.get('ref', '')).startswith(('gutenberg:', 'archive:')):
                acts = self._icon_btn(f'book-fetch?id={ident}', 'downloadbook',
                                      f"{tr('Télécharger et lire', 'Download and read')} : {title}", 'main')
            acts += self._icon_link(esc(it['page']), 'external',
                                    f"{tr('Ouvrir la page (nouvel onglet)', 'Open page (new tab)')} : {title}", ident='b-' + ident)
        folders = f"<option value=''>{esc(tr('Sans dossier', 'No folder'))}</option>" + ''.join(
            f"<option value='{esc(k)}'{' selected' if k == it.get('folder') else ''}>{esc(v)}</option>" for k, v in names.items())
        delete_label = tr('Supprimer', 'Delete') + ' : ' + title
        return (f"<li><h3>{'★ ' if it.get('favorite') else ''}{esc(title)}</h3>"
                f"<div class='note'>{esc(' — '.join(x for x in info if x))}</div>"
                f"<div class='acts'>{acts}{self._icon_btn(f'book-star?id={ident}', 'starfill' if fav else 'star', f'{star} : {title}', ident='s-' + ident)}{self._book_ai_btn(it)}</div>"
                f"<details><summary>{esc(tr('Ranger, convertir, supprimer', 'Organise, convert, delete'))}<span class='vh'>{esc(' : ' + title)}</span></summary>"
                f"<form action='pb://action/book-move' method='get'><input type='hidden' name='id' value='{ident}'><div class='fields'>"
                f"<div><label for='fo-{ident}'>{esc(tr('Dossier', 'Folder'))}</label><select id='fo-{ident}' name='folder'>{folders}</select></div>"
                f"<div><label for='fn-{ident}'>{esc(tr('ou nouveau dossier', 'or new folder'))}</label><input type='text' id='fn-{ident}' name='new' maxlength='80'></div>"
                f"<button type='submit' class='btn'>{esc(tr('Ranger', 'Move'))}</button></div></form>"
                f"<div class='acts'>{more}{self._icon_btn(f'book-del?id={ident}', 'delete', delete_label)}</div></details></li>")

    def _render_reader(self, lang, it, query) -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        lib = self._books()
        book, pr = lib.open(it), lib.prefs
        locked = bool(book.buyer)
        whole = _q(query, 'all') == '1' and not locked
        ch = min(_int(_q(query, 'ch')), book.count - 1)
        ident, title = it['id'], it.get('title') or '?'
        if whole:
            import re
            text = ''.join('<section>' + re.sub(r"id='(p\d+|a-[^']*)'", lambda m, i=i: f"id='c{i}-{m.group(1)}'", book.chapter(i)['html'])
                           + '</section>' for i in range(book.count))
        else:
            text = book.chapter(ch)['html'] or f"<p>{esc(tr('Cette partie ne contient pas de texte.', 'This part has no text.'))}</p>"
            if not _q(query, 'p') and not _q(query, 'a'):
                it['pos'] = [ch, 0]
                lib.save()
        base = f'pb://books?read={ident}&ch='
        links = ''.join(
            f"<li style='margin-left:{lvl * 1.2:.1f}em'><a href='{base}{n}{'&amp;a=' + esc(a) if a else ''}'"
            f"{' aria-current=' + chr(39) + 'true' + chr(39) if n == ch and not a else ''}>{esc(name)}</a></li>"
            for name, n, a, lvl in book.toc)
        if book.count > 1 and len({x[1] for x in book.toc}) < book.count:
            parts = ''.join(f"<li><a href='{base}{n}'>{esc(tr('Partie', 'Part'))} {n + 1}</a></li>" for n in range(book.count))
            links += parts
        prev = f'{base}{ch - 1}' if ch > 0 and not whole else ''
        nxt = f'{base}{ch + 1}' if ch + 1 < book.count and not whole else ''
        moves = (self._icon_link(prev, 'prev', tr('Partie précédente', 'Previous part')) if prev else '') + \
                (self._icon_link(nxt, 'next', tr('Partie suivante', 'Next part')) if nxt else '')

        keys = ''.join(f"<li><kbd>{k}</kbd> : {esc(v)}</li>" for k, v in (
            ('Ctrl+Maj+L', tr('lire à voix haute ou mettre en pause', 'read aloud or pause')),
            ('Ctrl+Maj+↓', tr('paragraphe suivant', 'next paragraph')), ('Ctrl+Maj+↑', tr('paragraphe précédent', 'previous paragraph')),
            ('Ctrl+Maj+→', tr('partie suivante', 'next part')), ('Ctrl+Maj+←', tr('partie précédente', 'previous part')),
            ('Ctrl+Maj+M', tr('aller au sommaire', 'go to contents')), ('Ctrl+P', tr('imprimer', 'print'))))
        where = tr('Livre entier', 'Whole book') if whole else tr(f'Partie {ch + 1} sur {book.count}', f'Part {ch + 1} of {book.count}')
        speech, cfg = ('', {}) if whole else self._reader_speech(lang, self._book_lang(it), book.chapter(ch)['paras'])
        prints = self._icon_btn('book-print', 'print',
                                tr('Imprimer', 'Print') if whole or book.count == 1 else tr('Imprimer cette partie', 'Print this part'))
        if locked:
            label = esc(tr('Imprimer l’extrait sélectionné', 'Print the selected excerpt'))
            prints = (f"<button type='button' class='btn ico-btn' id='b-extract' title='{label}' aria-label='{label}'>"
                      f"{btn_icon('print')}</button>")
        elif not whole and book.count > 1:
            prints += self._icon_link(f'pb://books?read={ident}&amp;all=1&amp;print=1', 'print',
                                      tr('Imprimer tout le livre', 'Print the whole book'))
        extract = f"<div id='extract'>{esc(tr('Livre protégé : sélectionnez un court extrait, puis touchez « Imprimer l’extrait sélectionné ».', 'Protected book: select a short excerpt, then press “Print the selected excerpt”.'))}</div>" if locked else ''
        body = (
            f"<a class='skip noprint' href='#text' onclick=\"focusOn('text');return false\">{esc(tr('Aller au texte', 'Skip to text'))}</a>"
            f"<div class='noprint'>{self._local_nav(lang, 'books')}</div>"
            f"<h1 id='book-title' lang='{esc(it.get('lang') or lang)}'>{esc(title)}</h1><p class='sub'>{esc(' — '.join(x for x in (it.get('author'), where) if x))}</p>"
            + (f"<p class='note noprint'>{esc(self._book_owner(it))}</p>" if locked else '') +
                        f"<div class='bar noprint'><div class='acts' style='margin:0'>{self._icon_link('pb://books', 'library', tr('Mes livres', 'My books'))}{speech}{moves}{self._book_ai_btn(it)}</div>"
            "<p id='status' role='status' style='margin:4px 0 0'></p></div>"
            "<div class='noprint'>"
            + (f"<details id='toc'><summary>{esc(tr('Sommaire', 'Contents'))}</summary><nav class='toc' aria-label='{esc(tr('Sommaire', 'Contents'))}'><ul style='list-style:none;padding-left:0'>{links or '<li>' + esc(where) + '</li>'}</ul></nav></details>" if not whole else '')
            + self._reader_prefs(lang, 'book-prefs', {'id': ident, 'ch': ch}, self._book_lang(it)) + self._ai_panel(lang) +
            f"<details><summary>{esc(tr('Raccourcis clavier', 'Keyboard shortcuts'))}</summary><ul>{keys}</ul></details>"
              f"<div class='acts'>{prints}</div></div>"
              f"<article id='text' tabindex='-1' class='reader {pr['colors']} {pr['font']} {pr['width']}' style='font-size:{pr['size']}px' "
              f"lang='{self._book_lang(it)}' aria-label='{esc(title)}'>{text}</article>{extract}<div class='acts noprint'>{moves}</div>")
        if whole:
            script = "focusOn('book-title');" + ("setTimeout(function(){location.href='pb://action/book-print'},800);" if _q(query, 'print') == '1' else '')
            return self._books_html(lang, title, body, script, READER_CSS)
        a = _q(query, 'a')
        cfg.update({'id': ident, 'ch': ch, 'p': _int(_q(query, 'p')), 'a': a if a.startswith('a-') else '', 'say': _q(query, 'say') == '1',
                    'prev': prev, 'next': nxt, 'lang': self._book_lang(it), **self._ai_cfg('book')})
        from ui_linux.text_ui import AI_JS, TEXT_CSS
        js, css = self._reader_js(cfg) + AI_JS, READER_CSS + TEXT_CSS
        if locked:
            x = {'max': EXTRACT, 'from': ' — '.join(v for v in (title, it.get('author')) if v), 'tPick': tr('Sélectionnez d’abord un court extrait.', 'Select a short excerpt first.'),
                 'tCopied': tr('Extrait copié.', 'Excerpt copied.'), 'tCut': tr(f'Livre protégé : seuls les {EXTRACT} premiers caractères sont copiés.', f'Protected book: only the first {EXTRACT} characters are copied.')}
            js, css = js + 'var X=' + json.dumps(x).replace('</', '<\\/') + ';' + LOCKED_JS, css + LOCKED_CSS
        return self._books_html(lang, title, body, js, css)

    # --- morceaux communs avec pb://text ------------------------------------------------------------
    @staticmethod
    def _reader_css() -> str:
        return READER_CSS

    @staticmethod
    def _reader_js(cfg: dict) -> str:
        return READER_JS.replace('__CFG__', json.dumps(cfg).replace('</', '<\\/'))

    def _reader_speech(self, lang, spoken, paras):
        """Boutons de lecture vocale et réglages du script."""
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        play = tr('Lire à voix haute', 'Read aloud')
        pause = tr('Pause', 'Pause')
        restart = tr('Relire depuis le début de la partie', 'Read again from the start of this part')
        fine = bool(SP.piper_voice(spoken))
        engine = 'host' if fine else 'web' if sys.platform == 'win32' else 'host' if speech_available() else 'none'
        more = SP.offered(spoken)
        better = '' if fine or not more else self._book_btn('book-voice?n=' + more[0], tr('Installer une belle voix', 'Install a natural voice'))
        return (f"<button type='button' class='btn main ico-btn' id='b-say' title='{esc(play)}' aria-label='{esc(play)}'>"
                f"<span class='ic-play'>{btn_icon('play')}</span><span class='ic-pause'>{btn_icon('pause')}</span></button>"
                f"<button type='button' class='btn ico-btn' id='b-restart' title='{esc(restart)}' aria-label='{esc(restart)}'>{btn_icon('restart')}</button>{better}",
                {'act': 'pb://action/', 'engine': engine, 'rate': self._books().prefs['rate'], 'all': False, 'texts': [SP.clean(p) for p in paras] if engine == 'web' else [],
                 'tPlay': play, 'tPause': pause, 'tEnd': tr('Fin du texte.', 'End of the text.'),
                 'tFirst': tr('C’est la première partie.', 'This is the first part.'), 'tLast': tr('C’est la dernière partie.', 'This is the last part.'),
                 'tNoVoice': tr('Aucune voix disponible. Sous Linux, installez espeak-ng. Un lecteur d’écran peut aussi lire cette page.',
                                'No voice available. On Linux, install espeak-ng. A screen reader can also read this page.')})

    def _reader_prefs(self, lang, action: str, hidden: dict, spoken: str = 'fr') -> str:
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        pr = self._books().prefs

        def select(name, label, options):
            o = ''.join(f"<option value='{v}'{' selected' if str(v) == str(pr[name]) else ''}>{esc(n)}</option>" for v, n in options)
            return f"<div><label for='pf-{name}'>{esc(label)}</label><select id='pf-{name}' name='{name}'>{o}</select></div>"
        prefs = (
            select('size', tr('Taille du texte', 'Text size'), [(n, f'{n} pixels') for n in B.SIZES])
            + select('font', tr('Police', 'Font'), [('serif', tr('Livre (avec empattements)', 'Book (serif)')), ('sans', tr('Simple (sans empattements)', 'Plain (sans serif)')), ('dys', tr('Espacée (dyslexie)', 'Spaced (dyslexia)'))])
            + select('colors', tr('Couleurs', 'Colours'), [('theme', tr('Comme le navigateur', 'Same as browser')), ('light', tr('Clair', 'Light')), ('sepia', tr('Sépia', 'Sepia')), ('dark', tr('Sombre', 'Dark')), ('contrast', tr('Contraste maximal', 'Maximum contrast'))])
            + select('width', tr('Largeur', 'Width'), [('narrow', tr('Étroite', 'Narrow')), ('normal', tr('Normale', 'Normal')), ('wide', tr('Toute la page', 'Full page'))])
            + select('rate', tr('Vitesse de la voix', 'Voice speed'), [(n, f'{n} %') for n in B.RATES]))
        name = lambda n: SP.VOICES[n][0] if n in SP.VOICES else n  # noqa: E731
        have, more = SP.installed(spoken) if SP.piper_voice(spoken) else [], SP.offered(spoken)
        if have:
            now = pr.get('voices', {}).get(spoken) or have[0]
            prefs += (f"<div><label for='pf-voice'>{esc(tr('Voix pour cette langue', 'Voice for this language'))} ({spoken})</label><select id='pf-voice' name='voice'>"
                      + ''.join(f"<option value='{esc(n)}'{' selected' if n == now else ''}>{esc(name(n))}</option>" for n in have) + '</select></div>')
        extra = (f"<div class='acts'>" + ''.join(self._book_btn('book-voice?n=' + n, tr('Installer la voix ', 'Install the voice ') + name(n)) for n in more) + '</div>') if more else ''
        fields = ''.join(f"<input type='hidden' name='{k}' value='{esc(v)}'>" for k, v in hidden.items())
        return (f"<details><summary>{esc(tr('Présentation et voix', 'Display and voice'))}</summary><form action='pb://action/{action}' method='get'>{fields}"
                f"<div class='fields'>{prefs}<button type='submit'>{esc(tr('Appliquer', 'Apply'))}</button></div></form>{extra}</details>")
