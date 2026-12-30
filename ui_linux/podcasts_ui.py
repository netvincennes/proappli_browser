"""Podcasts dans pb://music : abonnements, liste prête, recherche, épisodes. Partagé par les versions GTK et Qt."""
from __future__ import annotations

import json
import secrets
import threading
import time
from urllib.parse import quote

from gi.repository import GLib

from core import podcasts as P
from core.books import esc
from core.podcast_catalog import PODCAST_CATALOG
from ui_linux.tv_ui import TvMixin

POD, POD_FIND = 'pb://music?pod=', 'pb://music?podfind='
CSP = "default-src 'none'; img-src data:; media-src http: https:; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
POD_CSS = """
.pods .vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.pods{list-style:none;margin:6px 0;padding:0;display:grid;gap:8px;grid-template-columns:repeat(auto-fill,minmax(250px,1fr))}
.pods li{display:flex;gap:8px;align-items:center;justify-content:space-between;background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:10px;min-width:0}
.pods a{font-weight:700;overflow-wrap:anywhere}.pods small{display:block;color:var(--muted);font-weight:400}.pods .btn{flex:none}
.pod-form{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin:10px 0}.pod-form>div{flex:1;min-width:220px}
#ep-box{position:sticky;top:0;z-index:5;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:10px;margin:10px 0}#ep-box[hidden]{display:none}
#ep-box audio{width:100%}#ep-now{font-weight:700;margin:0 0 6px;overflow-wrap:anywhere}
.eps{list-style:none;margin:8px 0;padding:0}.eps li{padding:12px 0;border-top:1px solid var(--border)}.eps p{margin:4px 0 0}.eps small{color:var(--muted)}
.eps button{text-align:left;background:none;border:0;color:var(--accent);font:inherit;font-weight:700;padding:4px 0;cursor:pointer;overflow-wrap:anywhere}
.eps button[aria-current]{border-left:4px solid var(--accent);padding-left:8px}
"""
# Lecture dans la page ; si elle ne sait pas lire ce format (Qt), le lecteur de l'interface prend le relais.
POD_JS = """
(function(){var act=__ACT__,other=__OTHER__,out={},bad=__BAD__,box=document.getElementById('ep-box'),el=document.getElementById('ep-el'),now=document.getElementById('ep-now'),cur=null;
function native(){el.pause();box.hidden=true;location.href=act+cur.dataset.n}
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('button[data-src]');if(!b)return;
 [].forEach.call(document.querySelectorAll('button[data-src][aria-current]'),function(x){x.removeAttribute('aria-current')});
 b.setAttribute('aria-current','true');cur=b;
 if(out[b.dataset.n]||!el.canPlayType(b.dataset.type)){native();return}
 box.hidden=false;now.textContent=b.dataset.t;el.src=b.dataset.src;var p=el.play();if(p)p.catch(function(){})});
el.addEventListener('error',function(){if(!cur||!el.getAttribute('src'))return;
 if(other&&!out[cur.dataset.n]){out[cur.dataset.n]=1;el.removeAttribute('src');native()}else say(bad+cur.dataset.t)});
})();
"""


class PodcastsMixin:
    def _pod_state(self) -> dict:
        """seen : podcasts affichés, par identifiant ; finds : recherches faites depuis l'ouverture. En mémoire seulement."""
        if getattr(self, '_pods', None) is None:
            self._pods = {'seen': {P.ident(r['url']): r for r in PODCAST_CATALOG}, 'finds': {}}
        return self._pods

    def _pod_know(self, rows: list[dict]) -> list[dict]:
        seen = self._pod_state()['seen']
        for r in rows:
            seen.setdefault(P.ident(r['url']), r)
        return rows

    def _pod_error(self, code: str) -> str:
        tr = self._tf
        return {'net': tr('Pas de réponse. Vérifiez votre connexion, ou réessayez plus tard.', 'No answer. Check your connection, or try again later.'),
                'private': tr('Ce podcast n’a pas de flux public : il ne s’écoute que sur le site ou l’application de son éditeur.', 'This podcast has no public feed: it can only be played on its publisher’s site or app.'),
                }.get(code, tr('Aucun épisode à écouter à cette adresse. Collez l’adresse du flux RSS du podcast, ou celle de sa page Apple Podcasts.',
                               'No episode to play at this address. Paste the address of the podcast’s RSS feed, or of its Apple Podcasts page.'))

    # --- listes ----------------------------------------------------------------------------------------
    def _pod_list(self, rows: list[dict], mine: set, delete: bool = False) -> str:
        tr, out = self._tf, []
        for r in rows:
            i = P.ident(r['url'])
            if delete:
                act = self._book_btn('podcast-del?id=' + i, tr('Retirer', 'Remove'), r['name'])
            elif r['url'] in mine:
                act = f"<small>{esc(tr('Abonné', 'Subscribed'))}</small>"
            else:
                act = self._book_btn('podcast-add?id=' + i, tr('S’abonner', 'Subscribe'), r['name'])
            out.append(f"<li><a href='{POD}{i}'>{esc(r['name'])}{'<small>' + esc(r['by']) + '</small>' if r.get('by') else ''}</a>{act}</li>")
        return f"<ul class='pods'>{''.join(out)}</ul>"

    def _pod_search_form(self, words: str = '') -> str:
        tr = self._tf
        return (f"<form class='pod-form' method='get' action='pb://action/podcast-search' role='search'><div><label for='pq'>{esc(tr('Chercher un podcast (titre, sujet, radio…)', 'Find a podcast (title, topic, station…)'))}</label>"
                f"<input type='text' id='pq' name='q' required maxlength='200' value='{esc(words)}'></div><button type='submit'>{esc(tr('Rechercher', 'Search'))}</button></form>"
                f"<p class='note'>{esc(tr('Les mots cherchés sont envoyés à l’annuaire Apple Podcasts, sans compte.', 'Your words are sent to the Apple Podcasts directory, without an account.'))}</p>")

    def podcasts_section(self) -> str:
        """Partie « Podcasts » de la page musique."""
        tr = self._tf
        rows = self._pod_know(P.load(self.base_dir))
        mine, cats = {r['url'] for r in rows}, {}
        for r in PODCAST_CATALOG:
            cats.setdefault(r['category'], []).append(r)
        ready = ''.join(f"<details><summary>{esc(c)} ({len(rs)})</summary>{self._pod_list(rs, mine)}</details>" for c, rs in cats.items())
        return (f"<section class='box' id='podcasts' aria-labelledby='h-pod'><h2 id='h-pod'>Podcasts</h2>"
                + (self._pod_list(rows, mine, True) if rows else f"<p>{esc(tr('Aucun abonnement. Cliquez sur un podcast de la liste pour l’écouter, avec ou sans abonnement.', 'No subscription yet. Click a podcast in the list to play it, subscribed or not.'))}</p>")
                + self._pod_search_form()
                + f"<h3>{esc(tr('Podcasts connus', 'Popular podcasts'))}</h3>{ready}"
                f"<h3>{esc(tr('Ajouter une adresse', 'Add an address'))}</h3><form class='pod-form' method='get' action='pb://action/podcast-add'>"
                f"<div><label for='purl'>{esc(tr('Flux RSS du podcast, ou sa page Apple Podcasts', 'The podcast’s RSS feed, or its Apple Podcasts page'))}</label>"
                f"<input type='text' id='purl' name='url' required maxlength='2000' placeholder='https://…'></div><button type='submit'>{esc(tr('Ajouter', 'Add'))}</button></form></section>")

    # --- actions pb://action/podcast-* -------------------------------------------------------------------
    def handle_podcast_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('podcast-'):
            return False
        get, tr, st = lambda k: (qs.get(k) or [''])[0].strip(), self._tf, self._pod_state()  # noqa: E731
        pod = st['seen'].get(get('id'))
        if action == 'podcast-search' and get('q'):
            finds, key = st['finds'], secrets.token_hex(6)
            while len(finds) >= 20:
                finds.pop(next(iter(finds)))
            s = finds[key] = {'q': get('q')[:200], 'rows': None, 'hidden': 0, 'error': ''}
            threading.Thread(target=self._pod_search_work, args=(key, s, 'US' if self._effective_lang() == 'en' else 'FR'), daemon=True).start()
            self.open_url(POD_FIND + key)
        elif action == 'podcast-play' and pod:
            self._pod_play(pod, get('n'))
        elif action == 'podcast-del' and pod:
            if self._ui_confirm(tr('Retirer ce podcast ?', 'Remove this podcast?'), pod['name']):
                P.remove(self.base_dir, pod['url'])
                self.open_url('pb://music')
        elif action == 'podcast-add' and (pod or get('url')) and not self.private_refused():
            if pod:
                self._pod_added(pod)
            else:
                threading.Thread(target=self._pod_add_work, args=(get('url'),), daemon=True).start()
        return True

    def _pod_added(self, pod: dict) -> bool:
        tr = self._tf
        try:
            new = P.add(self.base_dir, pod)
        except OSError as e:
            self._message('Podcasts', e.strerror or str(e))
            return False
        self._pod_know([pod])
        self._books()
        self._book_flash = tr('Podcast ajouté à vos abonnements.', 'Podcast added to your subscriptions.') if new else tr('Vous êtes déjà abonné à ce podcast.', 'You already subscribe to this podcast.')
        self.open_url(POD + P.ident(pod['url']))
        return False

    def _pod_add_work(self, address: str) -> None:
        try:
            pod = P.resolve(address)
        except P.PodcastError as e:
            code = str(e)
            GLib.idle_add(lambda: self._message('Podcasts', self._pod_error(code)) and False)
            return
        GLib.idle_add(self._pod_added, pod)

    def _pod_play(self, pod: dict, n: str) -> None:
        """Lecteur de l'interface (Qt), quand la page ne sait pas lire le format."""
        tr = self._tf
        try:
            ep = P.fetch(pod['url'])['episodes'][int(n)]      # déjà en mémoire : la page vient de l'afficher
        except (P.PodcastError, ValueError, IndexError):
            return
        failed = lambda: self._announce(tr('Lecture impossible : ', 'Cannot play: ') + ep['title'])  # noqa: E731
        if not self._ui_tv_play(ep['title'], ep['url'], failed):
            self._message('Podcasts', tr('Il manque un décodeur sur cet ordinateur pour ce format audio.\n\nSous Ubuntu ou Debian, ouvrez un terminal et tapez :\nsudo apt install gstreamer1.0-libav gstreamer1.0-plugins-bad\n\nPuis relancez le navigateur. Cela permet aussi de lire les vidéos de nombreux sites.',
                                           'This computer lacks a decoder for this audio format.\n\nOn Ubuntu or Debian, open a terminal and type:\nsudo apt install gstreamer1.0-libav gstreamer1.0-plugins-bad\n\nThen restart the browser. It also lets many sites play their videos.'))

    # --- recherche ---------------------------------------------------------------------------------------
    def _pod_search_work(self, key: str, s: dict, country: str) -> None:
        try:
            rows, hidden, error = *P.search(s['q'], country), ''
        except P.PodcastError as e:
            rows, hidden, error = [], 0, str(e)

        def go():
            s.update(rows=self._pod_know(rows), hidden=hidden, error=error)
            self._books_push(key, {'html': self._pod_results(s), 'msg': self._pod_count(s)}, POD_FIND)
            return False
        GLib.idle_add(go)

    def _pod_count(self, s: dict) -> str:
        n = len(s['rows'])
        if s['error']:
            return self._pod_error(s['error'])
        return self._tf(f'{n} podcast{"s" if n > 1 else ""} trouvé{"s" if n > 1 else ""}.' if n else 'Aucun podcast trouvé.', f'{n} podcast{"s" if n > 1 else ""} found.' if n else 'No podcast found.')

    def _pod_results(self, s: dict) -> str:
        tr = self._tf
        if s['rows'] is None:
            return f"<p>{esc(tr('Recherche…', 'Searching…'))}</p>"
        hidden = tr(f'{s["hidden"]} autre(s) sans flux public (certaines émissions de Radio France, par exemple) ne peuvent pas être lus ici.', f'{s["hidden"]} more without a public feed cannot be played here.')
        return (f"<p><strong>{esc(self._pod_count(s))}</strong></p>" + (self._pod_list(s['rows'], {r['url'] for r in P.load(self.base_dir)}) if s['rows'] else '')
                + (f"<p class='note'>{esc(hidden)}</p>" if s['hidden'] else ''))

    # --- épisodes ----------------------------------------------------------------------------------------
    def _pod_episodes_work(self, i: str, pod: dict) -> None:
        try:
            P.fetch(pod['url'])
            code = ''
        except P.PodcastError as e:
            code = str(e)

        def go():
            page = self._pod_error(code) if code else ''
            html, msg = (f'<p>{esc(page)}</p>', page) if code else self._pod_episodes(P.fetch(pod['url']))
            self._books_push(i, {'html': html, 'msg': msg}, POD)
            return False
        GLib.idle_add(go)

    def _pod_episodes(self, got: dict) -> tuple[str, str]:
        tr, rows = self._tf, []
        for n, e in enumerate(got['episodes']):
            m = round(e['seconds'] / 60)
            long = '' if not e['seconds'] else f'{m // 60} h {m % 60:02d}' if m >= 60 else f'{max(m, 1)} min'
            info = ' · '.join(filter(None, [time.strftime('%d/%m/%Y', time.localtime(e['when'])) if e['when'] else '', long]))
            rows.append(f"<li><button type='button' data-n='{n}' data-src='{esc(e['url'])}' data-type='{esc(e['type'])}' data-t='{esc(e['title'])}'>▶ {esc(e['title'])}</button>"
                        f"<br><small>{esc(info)}</small>{'<p>' + esc(e['text']) + '</p>' if e['text'] else ''}</li>")
        n = len(rows)
        return f"<ul class='eps'>{''.join(rows)}</ul>", tr(f'{n} épisode{"s" if n > 1 else ""}.', f'{n} episode{"s" if n > 1 else ""}.')

    def render_podcast_page(self, key: str = '', find: str = '') -> str | None:
        """Page d'un podcast ou d'une recherche ; None si elle n'est plus en mémoire."""
        lang, tr, st = 'en' if self._effective_lang() == 'en' else 'fr', self._tf, self._pod_state()
        self._pod_know(P.load(self.base_dir))
        self._books()
        top = lambda t: (self._local_nav(lang, 'music') + f"<h1>{esc(t)}</h1><p id='status' role='status'></p><p><a class='btn' href='pb://music'>← {esc(tr('Musique et podcasts', 'Music and podcasts'))}</a></p>")  # noqa: E731
        if find:
            s = st['finds'].get(find)
            if s is None:
                return None
            self._book_focus = 'h-res'
            return self._books_html(lang, tr('Recherche de podcasts', 'Podcast search'), top(tr('Recherche de podcasts', 'Podcast search')) + f"<section class='box'>{self._pod_search_form(s['q'])}</section>"
                                    f"<section class='box'><h2 id='h-res'>{esc(tr('Résultats : ', 'Results: ') + s['q'])}</h2><div id='results'>{self._pod_results(s)}</div></section>", '', POD_CSS)
        pod = st['seen'].get(key)
        if pod is None:
            return None
        threading.Thread(target=self._pod_episodes_work, args=(key, pod), daemon=True).start()
        mine = any(r['url'] == pod['url'] for r in P.load(self.base_dir))
        act = self._book_btn('podcast-del?id=' + key, tr('Se désabonner', 'Unsubscribe')) if mine else self._book_btn('podcast-add?id=' + key, tr('S’abonner', 'Subscribe'))
        js = POD_JS.replace('__ACT__', json.dumps('pb://action/podcast-play?id=' + quote(key) + '&n=')).replace('__OTHER__', json.dumps(type(self)._ui_tv_play is not TvMixin._ui_tv_play)).replace('__BAD__', json.dumps(tr('Lecture impossible : ', 'Cannot play: ')))
        name = pod['name']
        return self._books_html(lang, name, top(name) + f"<p>{esc(pod.get('by') or '')}</p><p>{act}</p><div id='ep-box' hidden><p id='ep-now'></p><audio id='ep-el' controls preload='none'></audio></div>"
                                f"<section class='box'><h2>{esc(tr('Épisodes', 'Episodes'))}</h2><div id='results'><p>{esc(tr('Lecture du flux…', 'Reading the feed…'))}</p></div></section>", js, POD_CSS, CSP)

    def podcast_query(self, query: dict) -> str | None:
        return self.render_podcast_page((query.get('pod') or [''])[0], (query.get('podfind') or [''])[0])
