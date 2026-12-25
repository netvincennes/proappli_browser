"""Page pb://tv (onglet « TV en direct » de pb://videos) : chaînes par pays, programme, flux ajoutés. Partagée GTK et Qt."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from gi.repository import GLib

from core import iptv
from core.books import esc

SHOWN = 600
CSP = ("default-src 'none'; img-src data: https: http:; media-src http: https: blob:; connect-src https: http:; worker-src blob:; "
       "style-src 'unsafe-inline'; script-src 'unsafe-inline'")
TV_CSS = """
.tabs2{display:flex;gap:8px;margin:0 0 14px}.tabs2 a[aria-current]{background:var(--accent);color:var(--accent-text);border-color:var(--accent)}
#tv{position:sticky;top:0;z-index:5;background:#000;border-radius:12px;padding:8px;margin:0 0 14px;color:#fff}#tv[hidden]{display:none}
#tv video{width:100%;max-height:62vh;background:#000;display:block;border-radius:8px}#tv .acts{margin:8px 0 0;align-items:center}
#tv:fullscreen{padding:0;border-radius:0}#tv:fullscreen video{max-height:100vh;height:100vh}#tv:fullscreen .acts{display:none}
#tv-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.chan{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}
.chan li{display:flex;gap:10px;align-items:center;border:1px solid var(--border);border-radius:12px;background:var(--surface);padding:10px}
.chan li.off{opacity:.55}.chan li.on-air{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}
.chan .logo{width:58px;height:42px;flex:0 0 58px;display:flex;align-items:center;justify-content:center;background:#e9edf3;border-radius:8px;overflow:hidden;font-size:11px;color:#333}
.chan .logo img{max-width:52px;max-height:38px}.chan .t{flex:1;min-width:0}.chan h3{margin:0;font-size:15px}.chan small{display:block;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar2{height:4px;background:var(--border);border-radius:3px;margin:4px 0}.bar2 i{display:block;height:100%;background:var(--accent);border-radius:3px}
body:not(.all) .chan li.off,.chan li.miss{display:none!important}
"""
TV_JS = """
var box=document.getElementById('tv'),v=document.getElementById('tv-v'),cur='',url='',timer=0,hls=null,tries=[];
function drop(){clearTimeout(timer);if(hls){hls.destroy();hls=null}v.removeAttribute('src');v.load()}
function attempt(){drop();var how=tries.shift();if(!how)return next();
 timer=setTimeout(attempt,how==='hls'?8000:14000);
 if(how==='hls'){hls=new Hls({liveDurationInfinity:true});var mine=hls,again=1;hls.on(Hls.Events.ERROR,function(e,x){if(mine!==hls||!x.fatal)return;
   if(x.type===Hls.ErrorTypes.MEDIA_ERROR&&again--)hls.recoverMediaError();else setTimeout(attempt,0)});hls.loadSource(url);hls.attachMedia(v)}
 else v.src=url;
 var p=v.play();if(p)p.catch(function(){})}

function li(k){return document.getElementById('c-'+k)}
window.__pbTv=function(d){
 (d.ok||[]).forEach(function(k){var e=li(k);if(e)e.classList.remove('off')});
 (d.off||[]).forEach(function(k){var e=li(k);if(e&&k!==cur)e.classList.add('off')});
 if(d.info!==undefined)document.getElementById('tv-info').textContent=d.info;
 if(d.msg)say(d.msg)};
function hint(t){document.getElementById('tv-msg').textContent=t;say(t)}
window.__pbPlay=function(d){
 document.querySelectorAll('.on-air').forEach(function(e){e.classList.remove('on-air')});var e=li(d.key);if(e)e.classList.add('on-air');
 if(!d.url){if(d.native)return;box.hidden=true;stop();return}
 cur=d.key;url=d.url;box.hidden=false;document.getElementById('tv-name').textContent=d.name+(d.show?' — '+d.show:'');
 hint(d.wait);tries=window.Hls&&Hls.isSupported()?['hls','direct']:['direct'];attempt();
 box.scrollIntoView({block:'nearest'});document.getElementById('tv-fs').focus({preventScroll:true})};
function next(){if(!cur)return;clearTimeout(timer);location.href=ACT+'tv-next?k='+cur+'&u='+encodeURIComponent(url)}
function stop(){cur='';tries=[];v.pause();drop()}
if(v){v.addEventListener('playing',function(){clearTimeout(timer);hint(T.live)});
v.addEventListener('timeupdate',function(){var m=document.getElementById('tv-msg');if(cur&&v.currentTime>0&&m.textContent!==T.live){clearTimeout(timer);m.textContent=T.live}});
v.addEventListener('waiting',function(){document.getElementById('tv-msg').textContent=T.wait});
v.addEventListener('error',function(){if(cur&&!hls&&v.getAttribute('src'))attempt()});
function full(){var f=document.fullscreenElement||document.webkitFullscreenElement;
 if(f)(document.exitFullscreen||document.webkitExitFullscreen).call(document);else (box.requestFullscreen||box.webkitRequestFullscreen).call(box)}
document.getElementById('tv-fs').addEventListener('click',full);v.addEventListener('dblclick',full);
document.getElementById('tv-stop').addEventListener('click',function(){var k=cur;stop();box.hidden=true;var e=li(k);if(e)e.querySelector('button').focus()});
document.addEventListener('keydown',function(e){if(e.ctrlKey||e.altKey||/^(input|select|textarea)$/i.test(e.target.tagName))return;
 if(box.hidden)return;var k=e.key.toLowerCase();if(k==='f')full();else if(k==='m')v.muted=!v.muted;
 else if(k==='pagedown'||k==='pageup'){var l=[].filter.call(document.querySelectorAll('.chan li'),function(x){return x.offsetParent});
  var i=l.findIndex(function(x){return x.id==='c-'+cur})+(k==='pagedown'?1:-1);if(l[i]){l[i].querySelector('button').click()}}
 else return;e.preventDefault()})}
var fi=document.getElementById('fi');
function norm(s){return s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'')}
if(fi)fi.addEventListener('input',function(){var q=norm(fi.value.trim()),n=0;document.querySelectorAll('.chan li').forEach(function(e){
 var m=!q||norm(e.textContent).indexOf(q)>=0;e.classList.toggle('miss',!m);n+=m});clearTimeout(fi.t);fi.t=setTimeout(function(){say(n+T.found)},700)});
var al=document.getElementById('al');if(al)al.addEventListener('change',function(){document.body.classList.toggle('all',al.checked)});
try{var dn=new Intl.DisplayNames([document.documentElement.lang],{type:'region'}),g=document.getElementById('pays');
 var o=[].slice.call(g.children);o.forEach(function(x){try{x.textContent=x.dataset.f+' '+dn.of(x.value)}catch(e){}});
 o.sort(function(a,b){return a.textContent.slice(a.dataset.f.length).localeCompare(b.textContent.slice(b.dataset.f.length))}).forEach(function(x){g.appendChild(x)});
 var s=document.getElementById('c');s.value=s.dataset.v}catch(e){}
"""


HLS_JS = Path(__file__).parent / 'hlsjs' / 'hls.min.js'      # hls.js 1.7.5, licence Apache 2.0


class TvMixin:
    """À mélanger dans PrivateBrowser. Une interface sans lecture H.264 dans les pages (Qt) fournit _ui_tv_play."""
    # Lecture dans la page (hls.js). La page a l'adresse pb://tv, sinon WebKit refuse les vidéos « blob: ».
    TV_IN_PAGE = True

    def _tv(self) -> iptv.Tv:
        if getattr(self, '_tv_data', None) is None:
            self._tv_data = iptv.Tv(self.base_dir)
            self._tv_pages = {}         # (source, programme) -> (heure, chaînes) ; en mémoire
            self._tv_stop = threading.Event()
        return self._tv_data

    def _ui_tv_play(self, name: str, url: str, failed) -> bool:
        """True : lu par un lecteur de l'interface ; False : par la page."""
        return False

    @staticmethod
    def video_tabs(lang: str, tv: bool) -> str:
        a, b = ('Videos', 'Live TV') if lang == 'en' else ('Vidéos', 'TV en direct')
        now = " aria-current='page'"
        return (f"<nav class='tabs2' aria-label='{a}'><a class='btn v-btn'{'' if tv else now} href='pb://videos'>🎬 {a}</a>"
                f"<a class='btn v-btn'{now if tv else ''} href='pb://tv'>📺 {b}</a></nav>")

    def tv_load(self, tab, url: str) -> None:
        q = parse_qs(urlsplit(url).query, keep_blank_values=True)
        tab._internal_uri = self._tv_uri(q)
        self._tv_show(tab, self.render_tv_page(self._effective_lang() or 'fr', q))

    def _tv_show(self, tab, html: str, address: str = 'pb://tv') -> None:
        tab._tv_html = address      # autorise ce seul chargement (voir decide-policy)
        tab.webview.load_html(html, address if self.TV_IN_PAGE else None)

    def _tv_uri(self, q) -> str:
        keep = {k: q[k][0][:60] for k in ('c', 'when', 'g', 'q') if q.get(k) and q[k][0]}
        return 'pb://tv' + ('?' + urlencode(keep) if keep else '')

    def _tv_find(self, key: str):
        for _t, chans in getattr(self, '_tv_pages', {}).values():
            for c in chans:
                if c['key'] == key:
                    return c
        return None

    # --- actions ----------------------------------------------------------------------------------
    def handle_tv_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('tv-'):
            return False
        get = lambda k: (qs.get(k) or [''])[0]  # noqa: E731
        tr, tv = self._tf, self._tv()
        tab = self.current_tab()
        uri = str(getattr(tab, '_internal_uri', '') or '')

        def back(msg='', url=''):
            self._memory()
            self._files_flash = msg
            tab.load(url or (uri if uri.startswith('pb://tv') else 'pb://tv'))
        if action in ('tv-play', 'tv-next'):
            c = self._tv_find(get('k'))
            if c is None:
                back()
                return True
            if action == 'tv-next' and get('u') in c['urls']:
                tv.fail(get('u'))
            self._tv_play(c, uri)
        elif action == 'tv-fav':
            c = self._tv_find(get('k'))
            if c is not None and not self.private_refused():
                on = tv.toggle_fav(c)
                back(tr(f'{c["name"]} : ajoutée aux favoris.', f'{c["name"]}: added to favourites.') if on
                     else tr(f'{c["name"]} : retirée des favoris.', f'{c["name"]}: removed from favourites.'))
        elif action == 'tv-add' and not self.private_refused():
            name, url = get('name'), get('url')

            def work():
                try:
                    where, n = tv.add(name, url)
                    msg = tr(f'Ajouté : {n} chaîne(s).', f'Added: {n} channel(s).')
                    GLib.idle_add(lambda: (self._tv_pages.clear(), back(msg, 'pb://tv?' + urlencode({'c': where}))) and False)
                except iptv.TvError as e:
                    err = str(e)
                    GLib.idle_add(lambda: self._message(tr('TV en direct', 'Live TV'), err) and False)
            self._files_js(uri, 'say(' + json.dumps(tr('Vérification de l’adresse…', 'Checking the address…')) + ')')
            threading.Thread(target=work, daemon=True).start()
        elif action == 'tv-del':
            src = get('c')
            if src.startswith('l:') and self._ui_confirm(tr('Retirer cette liste ?', 'Remove this list?'), tr('Ses chaînes ne seront plus proposées ici.', 'Its channels will no longer appear here.')):
                tv.lists = [x for x in tv.lists if x['id'] != src[2:]]
            elif get('k'):
                c = self._tv_find(get('k'))
                tv.mine = [x for x in tv.mine if not c or x['url'] not in c['urls']]
            else:
                return True
            tv.save()
            self._tv_pages.clear()
            back(tr('Retiré.', 'Removed.'), 'pb://tv?c=mine' if get('k') else 'pb://tv')
        return True

    def _tv_play(self, c: dict, uri: str) -> None:
        tr, tv = self._tf, self._tv()

        def push(**d):
            self._files_js(uri, self._js('__pbPlay', {'key': c['key'], **d}))
        urls = tv.best(c)
        if not urls:
            push(url='')
            self._files_js(uri, self._js('__pbTv', {'off': [c['key']], 'msg': tr(f'{c["name"]} ne répond pas en ce moment.', f'{c["name"]} is not available right now.')}))
            return
        now = iptv.at(c.get('shows') or [], time.time())[0]
        if self._ui_tv_play(c['name'], urls[0], lambda: (tv.fail(urls[0]), self._tv_play(c, uri))):
            push(url='', native=True)
            return
        push(url=urls[0], name=c['name'], show=now[2] if now else '', wait=tr('Connexion à la chaîne…', 'Connecting…'))

    # --- page -------------------------------------------------------------------------------------
    def render_tv_page(self, lang: str = 'fr', query=None) -> str:
        tr, tv = self._tf, self._tv()
        self._memory()
        get = lambda k: ((query or {}).get(k) or [''])[0]  # noqa: E731
        src, soir, more = get('c') or tv.country, get('when') == 'soir', get('g') == '1'
        if src != tv.country and src.isalpha() and src.isupper():
            tv.country = src
            tab = self.current_tab()
            if not getattr(tab, 'private', False):
                tv.save()
        uri = self._tv_uri(query or {})
        self._tv_stop.set()                     # page précédente : arrêter ses vérifications
        stop = self._tv_stop = threading.Event()
        held = self._tv_pages.get((src, more))
        chans = held[1] if held and time.time() - held[0] < 1800 else None
        if src in ('mine', 'favs'):
            chans = tv.channels(src)
            self._tv_pages[(src, more)] = (time.time(), chans)
        err = get('err')
        if chans is None and not err:
            def load():
                try:
                    found, bad = tv.channels(src, more), ''
                    self._tv_pages[(src, more)] = (time.time(), found)
                except Exception as e:
                    print('tv list:', type(e).__name__, e)
                    bad = tr('Aucune chaîne libre connue ici, ou liste inaccessible.', 'No free channel known here, or the list is unavailable.')
                    if more:
                        bad = tr('Le programme de ce pays n’est pas disponible.', 'The programme for this country is not available.')

                def show():
                    for t in list(getattr(self, '_tabs', [])):
                        if str(getattr(t, '_internal_uri', '') or '') == uri and not stop.is_set():
                            self._tv_show(t, self.render_tv_page(lang, {**(query or {}), 'err': [bad]} if bad else query))
                    return False
                GLib.idle_add(show)
            threading.Thread(target=load, daemon=True).start()
        words, total = get('q')[:60], len(chans or [])
        if chans and words:
            chans = iptv.search(chans, words)
        if chans:
            self._tv_check(chans, uri, stop)

        # choix du pays ou de la liste
        def opt(v, label, extra=''):
            return f"<option value='{esc(v)}'{' selected' if v == src else ''}{extra}>{esc(label)}</option>"
        opts = opt('favs', '★ ' + tr('Mes favoris', 'My favourites')) + opt('mine', '➕ ' + tr('Mes chaînes ajoutées', 'Channels I added'))
        opts += ''.join(opt('l:' + x['id'], '📃 ' + x['name']) for x in tv.lists)
        for fr, en, rows in iptv.PACKS:
            opts += f"<optgroup label='{esc(tr(fr, en))}'>" + ''.join(opt('w:' + c, tr(f, e)) for c, f, e, _u in rows) + '</optgroup>'
        pays = ''.join(opt(c['code'], c['flag'] + ' ' + c['name'], f" data-f='{esc(c['flag'])}'") for c in tv.countries())
        when = ''.join(f"<option value='{v}'{' selected' if soir == bool(v) else ''}>{esc(n)}</option>" for v, n in (('', tr('Maintenant', 'Now')), ('soir', tr('Ce soir', 'Tonight'))))
        guide = "<input type='hidden' name='g' value='1'>" if more else ''
        head = (self._local_nav(lang, 'videos') + self.video_tabs(lang, True) + f"<h1>{esc(tr('TV en direct', 'Live TV'))}</h1><p id='status' role='status'></p>"
                f"<section id='tv' hidden aria-label='{esc(tr('Lecteur', 'Player'))}'><video id='tv-v' controls playsinline></video><div class='acts'><strong id='tv-name'></strong><span id='tv-msg'></span>"
                f"<button type='button' class='btn' id='tv-fs'>{esc(tr('Plein écran (F)', 'Full screen (F)'))}</button><button type='button' class='btn' id='tv-stop'>{esc(tr('Fermer', 'Close'))}</button></div></section>"
                f"<form action='pb://tv' method='get' class='box'>{guide if src not in ('favs', 'mine') else ''}<div class='fields'><div><label for='c'>{esc(tr('Pays ou liste', 'Country or list'))}</label>"
                f"<select id='c' name='c' data-v='{esc(src)}'>{opts}<optgroup id='pays' label='{esc(tr('Pays', 'Countries'))}'>{pays}</optgroup></select></div>"
                f"<div><label for='when'>{esc(tr('Programme', 'Programme'))}</label><select id='when' name='when'>{when}</select></div><button type='submit'>{esc(tr('Afficher', 'Show'))}</button>"
                f"<div class='big'><label for='fi'>{esc(tr('Chercher : chaîne, émission, thème', 'Search: channel, show, topic'))}</label><input type='text' id='fi' name='q' maxlength='60' value='{esc(words)}'></div></div>"
                f"<label><input type='checkbox' id='al'> {esc(tr('Montrer aussi les chaînes qui ne répondent pas', 'Also show channels that do not respond'))}</label></form>")
        if chans is None:
            body = f"<p>{esc(err or tr('Chargement des chaînes…', 'Loading channels…'))}</p>"
            self._files_flash = self._files_flash or err
        elif not chans and total:
            body = f"<p>{esc(tr(f'Aucune chaîne trouvée pour « {words} ».', f'No channel found for “{words}”.'))}</p>"
        elif not chans:
            body = f"<p>{esc(tr('Rien ici pour le moment. Ajoutez une chaîne en favori avec ★, ou un flux ci-dessous.', 'Nothing here yet. Add a favourite with ★, or a stream below.'))}</p>"
        else:
            body = "<p class='note' id='tv-info'></p><ul class='chan'>" + ''.join(self._tv_card(c, soir, src) for c in chans[:SHOWN]) + '</ul>'
            if len(chans) > SHOWN:
                body += f"<p class='note'>{esc(tr(f'Les {SHOWN} premières chaînes sur {len(chans)} sont affichées. Pour les autres, écrivez un mot dans « Chercher », puis Entrée.', f'First {SHOWN} of {len(chans)} channels shown. For the others, type a word in “Search”, then Enter.'))}</p>"
        foot = ''
        if chans and not more and src != 'FR' and src.isalpha() and src.isupper():
            foot += f"<p><a class='btn' href='pb://tv?{urlencode({'c': src, 'g': 1})}'>{esc(tr('Charger le programme de ce pays (peut prendre une minute)', 'Load the programme for this country (may take a minute)'))}</a></p>"
        if src.startswith('l:'):
            foot += f"<div class='acts'>{self._book_btn('tv-del?c=' + src, tr('Retirer cette liste', 'Remove this list'))}</div>"
        foot += (f"<section class='box' aria-labelledby='h-add'><h2 id='h-add'>{esc(tr('Ajouter un flux ou une liste IPTV', 'Add an IPTV stream or list'))}</h2>"
                 f"<form action='pb://action/tv-add' method='get'><div class='fields'><div class='big'><label for='au'>{esc(tr('Adresse (.m3u ou .m3u8)', 'Address (.m3u or .m3u8)'))}</label>"
                 f"<input type='text' id='au' name='url' required placeholder='https://'></div><div><label for='an'>{esc(tr('Nom', 'Name'))}</label><input type='text' id='an' name='name' maxlength='80'></div>"
                 f"<button type='submit'>{esc(tr('Ajouter', 'Add'))}</button></div></form></section>"
                 f"<p class='note'>{esc(tr('Au clavier, pendant la lecture : F plein écran, M son, Page suivante / précédente pour changer de chaîne.', 'Keyboard while playing: F full screen, M mute, Page Down / Up to change channel.'))} "
                 f"{esc(tr('Chaînes : listes publiques iptv-org, Free-TV et TVradioZap. Programme : xmltvfr.fr et iptv-epg.org. ProAppli n’héberge aucune chaîne.', 'Channels: public lists by iptv-org, Free-TV and TVradioZap. Programme: xmltvfr.fr and iptv-epg.org. ProAppli hosts no channel.'))}</p>")
        foot += (f"<section class='box' aria-labelledby='h-links'><h2 id='h-links'>{esc(tr('Autres sites et outils', 'Other sites and tools'))}</h2><ul>"
                 + ''.join(f"<li><a href='{esc(u)}'>{esc(n)}</a> : {esc(tr(f, e))}</li>" for n, u, f, e in iptv.LINKS) + '</ul></section>')
        texts = {'live': tr('En direct.', 'Live.'), 'wait': tr('Chargement…', 'Loading…'), 'found': tr(' chaîne(s) trouvée(s).', ' channel(s) found.')}
        script = 'var T=' + json.dumps(texts) + ",ACT='pb://action/';" + TV_JS
        if self.TV_IN_PAGE and HLS_JS.is_file():
            script = HLS_JS.read_text(encoding='utf-8') + ';' + script
        self._books()
        self._book_flash, self._files_flash = self._files_flash, ''
        self._book_focus = ''
        return self._books_html(lang, tr('TV en direct', 'Live TV'), head + body + foot, script, TV_CSS, CSP)

    def _tv_card(self, c, soir, src) -> str:
        tr, tv = self._tf, self._tv()
        shows, now = c.get('shows') or [], time.time()
        cur, nxt = iptv.tonight(shows) if soir else iptv.at(shows, now)
        info, pct = '', ''
        hour = lambda t: time.strftime('%H:%M', time.localtime(t))  # noqa: E731
        if cur:
            info = f"<small>{hour(cur[0])} – {hour(cur[1])}{' · ' + esc(cur[3]) if cur[3] else ''}</small><div>{esc(cur[2])}</div>"
            if not soir:
                pct = f"<div class='bar2' aria-hidden='true'><i style='width:{max(0, min(100, 100 * (now - cur[0]) / max(1, cur[1] - cur[0]))):.0f}%'></i></div>"
        elif c.get('group') and c['group'] != 'TNT':
            info = f"<small>{esc(c['group'].replace(';', ', '))}</small>"
        if nxt:
            pct += f"<small>{esc(tr('Puis', 'Then'))} {hour(nxt[0])} · {esc(nxt[2])}</small>"
        if c.get('geo'):
            pct += f"<small>{esc(tr('réservée à certains pays', 'limited to some countries'))}</small>"
        k, name = c['key'], c['name']
        fav = any(f['key'] == k for f in tv.favs)
        logo = f"<img src='{esc(c['logo'])}' alt='' loading='lazy' referrerpolicy='no-referrer'>" if c.get('logo') else esc(name[:8])
        acts = self._icon_btn(f'tv-play?k={k}', 'play', tr('Regarder ', 'Watch ') + name, cls='main')
        acts += self._icon_btn(f'tv-fav?k={k}', 'starfill' if fav else 'star', (tr('Retirer des favoris : ', 'Remove from favourites: ') if fav else tr('Ajouter aux favoris : ', 'Add to favourites: ')) + name)
        if src == 'mine':
            acts += self._icon_btn(f'tv-del?k={k}', 'delete', tr('Retirer ', 'Remove ') + name)
        off = " class='off'" if tv.state(c) is False else ''
        return f"<li id='c-{k}'{off}><div class='logo' aria-hidden='true'>{logo}</div><div class='t'><h3>{esc(name)}</h3>{info}{pct}</div>{acts}</li>"

    def _tv_check(self, chans, uri, stop) -> None:
        """Vérifie les flux en arrière-plan ; la page cache au fur et à mesure ceux qui ne répondent pas."""
        tr, tv = self._tf, self._tv()
        chans = chans[:SHOWN]
        lock, batch = threading.Lock(), {'ok': [], 'off': []}
        total = len(chans)

        def info():
            st = [tv.state(c) for c in chans]
            good, left = sum(s is True for s in st), sum(s is None for s in st)
            return tr(f'{good} chaînes marchent sur {total}.', f'{good} of {total} channels work.') + (
                tr(f' Vérification en cours : encore {left}.', f' Checking: {left} left.') if left else '')

        def flush():
            with lock:
                d = {'ok': batch['ok'][:], 'off': batch['off'][:], 'info': info()}
                batch['ok'].clear()
                batch['off'].clear()
            if not stop.is_set():
                GLib.idle_add(lambda: self._files_js(uri, self._js('__pbTv', d)) and False)

        def got(c, ok):
            with lock:
                batch['ok' if ok else 'off'].append(c['key'])
                full = len(batch['ok']) + len(batch['off']) >= 12
            if full:
                flush()

        def work():
            try:
                tv.check(chans, got, stop)
            except Exception as e:
                print('tv check:', type(e).__name__, e)
            flush()
        flush()
        threading.Thread(target=work, daemon=True).start()
