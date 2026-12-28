"""Recherche dans les sources d'actualité choisies (pb://news?find=…). Partagée par les versions GTK et Qt."""
from __future__ import annotations

import secrets
import threading
import time
from urllib.parse import quote, urlsplit

from gi.repository import GLib

from core import ai, newssearch as NS
from core.books import esc
from core.feed_catalog import catalog_by_category
from core.rss import load_feeds

NEWS_FIND = 'pb://news?find='
SHOWN = 150
NEWS_CSS = """
.srcs{list-style:none;margin:6px 0;padding:0;display:grid;gap:4px 16px;grid-template-columns:repeat(auto-fill,minmax(210px,1fr))}
.srcs label,.opt{display:flex;gap:8px;align-items:center;margin:0;padding:4px 0;font-weight:400;overflow-wrap:anywhere}.srcs input,.opt input{width:20px;height:20px;margin:0;flex:none}
.found{list-style:none;margin:0;padding:0}.found li{padding:12px 0;border-top:1px solid var(--border)}.found h3{margin:0;font-size:17px;overflow-wrap:anywhere}
.found p{margin:4px 0 0}.found small{color:var(--muted)}
"""
NEWS_JS = """
(function(){var box=document.getElementById('srcs');if(!box)return;
 function count(){var n=box.querySelectorAll('input[name=f]:checked').length;document.getElementById('nsrc').textContent=n}
 box.addEventListener('change',count);
 box.addEventListener('click',function(e){var b=e.target.closest('button[data-all]');if(!b)return;
  box.querySelectorAll('#mine input[name=f]').forEach(function(i){i.checked=b.dataset.all==='1'});count()})})();
"""


class NewsSearchMixin:
    def _news_finds(self) -> dict:
        """Recherches faites depuis l'ouverture : en mémoire seulement, jamais dans l'adresse ni l'historique."""
        if getattr(self, '_news_found', None) is None:
            self._news_found = {}
        return self._news_found

    def _news_sources(self) -> tuple[list[dict], dict]:
        """(abonnements, {thème: sources du catalogue sans abonnement})."""
        mine = load_feeds(self.base_dir)
        have = {f['url'].lower() for f in mine}
        return mine, {c: left for c, rows in catalog_by_category().items() if (left := [f for f in rows if f['url'].lower() not in have])}

    def _news_ai(self):
        """IA de cet ordinateur ou serveur de l'utilisateur ; jamais OpenRouter, pour que les mots cherchés restent chez lui. None s'il n'y en a pas."""
        if self._nb_far() == 'serveur':
            return self._nb_server()
        known, chosen = ai.models(), self._nb()['model']
        return (chosen if chosen in known else ai.default(known)) or None

    def news_search_form(self, words: str = '') -> str:
        tr, prefs = self._tf, NS.load(self.base_dir)
        mine, others = self._news_sources()
        off, on = set(prefs['off']), set(prefs['on'])
        box = lambda f, yes: (f"<li><label><input type='checkbox' name='f' value='{self._news_feed_id(f['url'])}'{' checked' if yes else ''}>{esc(f['name'])}</label></li>")  # noqa: E731
        n = sum(f['url'] not in off for f in mine) + sum(f['url'] in on for rows in others.values() for f in rows)
        cats = ''.join(f"<details{' open' if any(f['url'] in on for f in rows) else ''}><summary>{esc(c)} ({len(rows)})</summary><ul class='srcs'>{''.join(box(f, f['url'] in on) for f in rows)}</ul></details>"
                       for c, rows in others.items())
        where = [('mine', tr('Mes sources cochées', 'My ticked sources')), ('news', tr('Toute la presse (ProAppli, Google Actualités)', 'All the press (ProAppli, Google News)')),
                 ('web', tr('Tout le web (ProAppli)', 'The whole web (ProAppli)')), ('wordpress', 'WordPress.com'), ('mastodon', tr('Mastodon (un mot-dièse)', 'Mastodon (one hashtag)'))]
        tick = lambda name, yes, t: f"<label class='opt'><input type='checkbox' name='{name}' value='1'{' checked' if yes else ''}>{esc(t)}</label>"  # noqa: E731
        return (f"<style>{NEWS_CSS}</style><form method='get' action='pb://action/news-search' role='search'><div style='display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end'>"
                f"<div style='flex:3;min-width:220px'><label for='nq'>{esc(tr('Mots à chercher', 'Words to find'))}</label><input type='text' id='nq' name='q' required maxlength='200' value='{esc(words)}'></div>"
                f"<div style='flex:2;min-width:200px'><label for='nsource'>{esc(tr('Où chercher', 'Where to search'))}</label><select id='nsource' name='src'>{''.join(f'<option value={v!r}>{esc(t)}</option>' for v, t in where)}</select></div>"
                f"<div><button type='submit'>{esc(tr('Rechercher', 'Search'))}</button></div></div>"
                + tick('ai', prefs['ai'], tr('Chercher aussi des mots proches et leur traduction, avec l’IA', 'Also search similar words and their translation, with AI'))
                + tick('deeper', prefs['deeper'], tr('Remonter plus loin dans le passé (les mots sont alors envoyés aux sites qui le permettent)', 'Go further back in time (the words are then sent to sites that allow it)'))
                + f"<details id='srcs'><summary>{esc(tr('Choisir les sources', 'Choose sources'))} (<span id='nsrc'>{n}</span> {esc(tr('cochées', 'ticked'))})</summary>"
                f"<div id='mine'><p><strong>{esc(tr('Mes abonnements', 'My subscriptions'))}</strong> <button type='button' data-all='1'>{esc(tr('Tout cocher', 'Tick all'))}</button> "
                f"<button type='button' data-all='0'>{esc(tr('Tout décocher', 'Untick all'))}</button></p><ul class='srcs'>{''.join(box(f, f['url'] not in off) for f in mine)}</ul></div>"
                f"<p><strong>{esc(tr('Autres sources, sans s’abonner', 'Other sources, without subscribing'))}</strong></p>{cats}</details></form><script>{NEWS_JS}</script>")

    def news_find(self, qs: dict) -> None:
        """Bouton « Rechercher » avec « Mes sources cochées »."""
        words, picked = (qs.get('q') or [''])[0].strip()[:200], set(qs.get('f') or [])
        mine, others = self._news_sources()
        flat = [f for rows in others.values() for f in rows]
        feeds = list({f['url'].lower(): f for f in mine + flat if self._news_feed_id(f['url']) in picked}.values())
        prefs = {'off': [f['url'] for f in mine if self._news_feed_id(f['url']) not in picked], 'on': list(dict.fromkeys(f['url'] for f in flat if self._news_feed_id(f['url']) in picked)),
                 'ai': bool(qs.get('ai')), 'deeper': bool(qs.get('deeper'))}
        if feeds and not getattr(self.current_tab(), 'private', False):       # navigation privée : rien n'est gardé
            try:
                NS.save(self.base_dir, prefs)
            except OSError as e:
                print('news search choices not saved:', type(e).__name__)
        found = self._news_finds()
        while len(found) >= 20:
            found.pop(next(iter(found))).get('stop', threading.Event()).set()
        for old in found.values():
            old['stop'].set()                       # une seule recherche travaille à la fois
        key = secrets.token_hex(6)
        s = found[key] = {'q': words, 'n': len(feeds), 'rows': [], 'res': None, 'bad': [], 'close': [], 'note': '', 'busy': True, 'step': '', 'stop': threading.Event()}
        if not feeds:
            s.update(res=[], busy=False, note=self._tf('Aucune source n’est cochée. Ouvrez « Choisir les sources ».', 'No source is ticked. Open “Choose sources”.'))
        elif not NS.words(words):
            s.update(res=[], busy=False, note=self._tf('Écrivez au moins un mot.', 'Type at least one word.'))
        else:
            threading.Thread(target=self._news_find_work, args=(key, s, feeds, prefs), daemon=True).start()
        self.open_url(NEWS_FIND + key)

    def _news_find_work(self, key: str, s: dict, feeds: list[dict], prefs: dict) -> None:
        tr = self._tf

        def show(**k):
            def go():
                s.update(k)
                self._books_push(key, {'html': self._news_results(s), 'msg': s['step'] or self._news_count(s)}, NEWS_FIND)
                return False
            if not s['stop'].is_set() or not k.get('busy', True):
                GLib.idle_add(go)
        rows, bad = NS.gather(feeds, s['q'] if prefs['deeper'] else '')
        res = NS.match(rows, s['q'])
        if not prefs['ai'] or s['stop'].is_set():
            return show(res=res, bad=bad, busy=False)
        show(res=res, bad=bad, step=tr('L’IA cherche des mots proches…', 'The AI is looking for similar words…'))
        note, close = '', []
        try:
            model = self._news_ai()
            if model is None:
                note = tr('Pas d’IA sur cet ordinateur : seuls vos mots ont été cherchés. Pour l’installer, ouvrez le Carnet IA.', 'No AI on this computer: only your words were searched. To install it, open the AI notebook.')
            else:
                close = NS.close_words(model, s['q'], s['stop'])
                note = '' if close else tr('L’IA n’a pas trouvé de mot proche.', 'The AI found no similar word.')
        except Exception as e:
            print('close words failed:', type(e).__name__)
            note = tr('L’IA n’a pas répondu : seuls vos mots ont été cherchés.', 'The AI did not answer: only your words were searched.')
        show(res=NS.match(rows, s['q'], close) if close else res, bad=bad, close=close, note=note, step='', busy=False)

    def _news_count(self, s: dict) -> str:
        tr, n = self._tf, len(s['res'] or [])
        if s['note'] and not n:
            return s['note']
        if not n:
            return tr('Aucun article trouvé.', 'No article found.')
        if s['res'][0]['rank'] == 5:
            return tr(f'Aucun article ne contient tous vos mots. {n} en contiennent une partie.', f'No article has all your words. {n} have some of them.')
        return tr(f'{n} article{"s" if n > 1 else ""} dans {s["n"]} source{"s" if s["n"] > 1 else ""}.', f'{n} article{"s" if n > 1 else ""} in {s["n"]} source{"s" if s["n"] > 1 else ""}.')

    def _news_results(self, s: dict) -> str:
        tr = self._tf
        if s['res'] is None:
            return f"<p>{esc(tr('Lecture de vos sources…', 'Reading your sources…'))}</p>"
        out = [f"<p><strong>{esc(self._news_count(s))}</strong></p>"]
        if s['step']:
            out.append(f"<p>{esc(s['step'])}</p>")
        if s['close']:
            out.append(f"<p class='note'>{esc(tr('Mots proches cherchés aussi : ', 'Similar words also searched: ') + ', '.join(s['close']))}</p>")
        if s['note'] and s['res']:
            out.append(f"<p class='note'>{esc(s['note'])}</p>")
        if s['bad']:
            out.append(f"<p class='note'>{esc(tr('Sources qui ne répondent pas : ', 'Sources not answering: ') + ', '.join(s['bad']))}</p>")
        rows = []
        for r in s['res'][:SHOWN]:
            day = time.strftime('%d/%m/%Y %H:%M', time.localtime(r['when'])) if r['when'] else ''
            why = tr('mot proche : ', 'similar word: ') + r['by'] if r['by'] else tr('trouvé par le site', 'found by the site') if r['rank'] == 4 else ''
            text = NS.excerpt(r['text'], [r['by']] if r['by'] else [s['q']])
            rows.append(f"<li><h3><a href='{esc(r['url'])}'>{esc(r['title'])}</a></h3><small>{esc(' · '.join(filter(None, [r['source'], day, why])))}</small>" + (f'<p>{esc(text)}</p>' if text else '') + '</li>')
        if rows:
            out.append(f"<ul class='found'>{''.join(rows)}</ul>")
        if len(s['res']) > SHOWN:
            out.append(f"<p class='note'>{esc(tr(f'Les {SHOWN} premiers sont affichés. Ajoutez un mot pour préciser.', f'The first {SHOWN} are shown. Add a word to narrow down.'))}</p>")
        return ''.join(out)

    def render_news_find(self, lang: str, key: str) -> str:
        lang, tr, s = 'en' if lang == 'en' else 'fr', self._tf, self._news_finds()[key]
        self._books()
        title, q = tr('Recherche dans mes sources', 'Search in my sources'), quote(s['q'], safe='')
        body = (self._local_nav(lang, 'news') + f"<h1>{esc(title)}</h1><p id='status' role='status'></p><p><a class='btn' href='pb://news'>← {esc(tr('Actualités', 'News'))}</a></p>"
                f"<section class='box'>{self.news_search_form(s['q'])}</section>"
                f"<section class='box' aria-labelledby='h-res'><h2 id='h-res'>{esc(tr('Résultats : ', 'Results: ') + s['q'])}</h2><div id='results'>{self._news_results(s)}</div>"
                f"<p class='note'>{esc(tr('Un flux ne contient que les derniers articles de chaque site. Pour chercher plus largement :', 'A feed only holds each site’s latest articles. To search more widely:'))} "
                f"<a href='https://proappli.com/websearch.php?q={q}&amp;type=news&amp;lang={lang}&amp;format=html'>{esc(tr('toute la presse', 'all the press'))}</a></p></section>")
        self._book_flash, self._book_focus = '', 'h-res'
        return self._books_html(lang, title, body, '')

    def news_find_load(self, tab, url: str) -> bool:
        key = urlsplit(url).query.partition('=')[2]
        if key not in self._news_finds():
            return False
        tab._internal_uri = NEWS_FIND + key
        tab.webview.load_html(self.render_news_find(self._effective_lang() or 'fr', key), None)
        return True
