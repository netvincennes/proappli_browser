"""Page pb://etude : lit un glossaire, un sommaire par thème, des questions et réponses ou une enquête écrits par l'Atelier (voir core.study).

Chaque citation se déplie pour montrer le passage du texte. Partagée par les versions GTK et Qt."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from core import studio as ST, study as SY, tomd, userfiles as UF
from core.memory import chunks
from ui_linux.books_ui import esc
from ui_linux.images_ui import href

STUDY_CSS = """
.etu{list-style:none;margin:0;padding:0}.etu>li{padding:12px 0;border-top:1px solid var(--border)}.etu>li:first-child{border-top:0}.etu p{margin:6px 0}
.etu dfn{font-style:normal;font-weight:700;font-size:1.08em}.ou{color:var(--muted);font-size:14px}
details.cit>summary{font-weight:400;font-style:italic;padding:6px 0}details.cit mark{background:#fde68a;color:#111;padding:0 2px}.near{color:var(--muted)}
.frise{list-style:none;margin:10px 0 0 8px;padding:0;border-left:3px solid var(--accent)}.frise>li{position:relative;padding:4px 0 14px 20px}
.frise>li::before{content:'';position:absolute;left:-9px;top:10px;width:15px;height:15px;border-radius:50%;background:var(--accent)}
.etu textarea{width:100%;box-sizing:border-box;font:inherit;padding:8px 10px;border-radius:10px}
"""
STUDY_JS = """
var f=document.getElementById('cherche');if(f)f.addEventListener('input',function(){var q=this.value.toLowerCase().trim(),n=0;
 document.querySelectorAll('section[data-g]').forEach(function(s){var some=false;s.querySelectorAll('li[data-t]').forEach(function(l){var y=!q||l.dataset.t.indexOf(q)>=0;l.hidden=!y;if(y){some=true;n++}});s.hidden=!some});
 document.getElementById('combien').textContent=q?n+' '+(n>1?W.many:W.one):''});
document.querySelectorAll('button[data-open]').forEach(function(b){b.addEventListener('click',function(){var y=b.dataset.open==='1';document.querySelectorAll('details.rep').forEach(function(d){d.open=y})})});
"""


class StudyMixin:
    def is_study(self, path: Path) -> bool:
        if not path.name.lower().endswith(('.table.md', '.doc.md')):
            return False
        try:
            with open(path, encoding='utf-8-sig', errors='replace') as f:
                return tomd.split_front(f.read(6000))[0].get('type') in ST.STUDY
        except OSError:
            return False

    @staticmethod
    def study_url(rel: str) -> str:
        return 'pb://etude?' + urlencode({'p': rel})

    def study_load(self, tab, url: str) -> None:
        rel = (parse_qs(urlsplit(url).query).get('p') or [''])[0]
        tab._internal_uri = self.study_url(rel)
        tab.webview.load_html(self.render_study_page(self._effective_lang() or 'fr', rel), None)

    def handle_study_action(self, action: str, qs: dict) -> bool:
        if action != 'etude-save':
            return False
        if self.private_refused():
            return True
        rel, tab = (qs.get('p') or [''])[0], self.current_tab()
        try:
            path = UF.resolve(self.base_dir, rel)
            if not self.is_study(path):
                raise OSError(self._tf('Ce fichier n’est pas une étude.', 'This file is not a study.'))
            SY.answer(path, {int(k[1:]): v[0][:4000] for k, v in qs.items() if re.fullmatch(r'r\d{1,3}', k)})
            self._book_flash = self._tf('Vos réponses sont enregistrées.', 'Your answers are saved.')
        except OSError as e:
            self._book_flash = e.strerror or str(e)
        if tab is not None:
            self.study_load(tab, self.study_url(rel))
        return True

    def _study_source(self, origin: str):
        """Le texte étudié ; None s'il n'existe plus."""
        try:
            if origin.startswith('projet:'):
                mem = self._memory()
                texts, key = None, (origin, mem.size(origin))
            else:
                path = UF.resolve(self.base_dir, origin)
                texts, key = path, (origin, path.stat().st_mtime)
            if getattr(self, '_study_src', (None,))[0] != key:
                if texts is None:
                    texts = mem.texts(origin)
                else:
                    meta, text = tomd.split_front(path.read_text('utf-8', 'replace'))
                    texts = [(origin, meta.get('title') or path.stem, chunks(text))]
                self._study_src = (key, SY.Source(texts))
            return self._study_src[1]
        except Exception as e:                  # projet supprimé, fichier déplacé : l'étude reste lisible
            print('study source:', type(e).__name__)
            return None

    def _study_quote(self, src, quote: str, where: str = '') -> str:
        """Une citation ; dépliée, elle montre le passage du texte d'où elle vient."""
        if not quote:
            return f"<p class='ou'>{esc(where)}</p>" if where else ''
        tr, i = self._tf, src.find(quote) if src else -1
        head = f"« {esc(quote)} »" + (f" <span class='ou'>— {esc(where)}</span>" if where else '')
        if i < 0:
            return f"<p><em>{head}</em></p>" + (f"<p class='ou'>{esc(tr('Phrase introuvable : le texte ou l’étude a changé.', 'Sentence not found: the text or the study has changed.'))}</p>" if src else '')
        before, here, after = (re.sub(r'(?m)^#+\s*|[*_`]{2,}', '', x) for x in src.around(i))
        words = [re.escape(w) for w in re.findall(r'\w+', quote)]
        m = re.search(r'\W+'.join(words), here) if words else None
        body = f"{esc(here[:m.start()])}<mark>{esc(m[0])}</mark>{esc(here[m.end():])}" if m else esc(here)
        rel, title = src.names[src.rows[i][0]]
        link = self._book_btn('nb-open?' + urlencode({'p': rel}), tr('Ouvrir le document', 'Open the document'), title) if rel else ''
        return (f"<details class='cit'><summary>{head}</summary>" + (f"<p class='near'>…{esc(before[-300:])}</p>" if before else '') + f"<p>{body}</p>"
                + (f"<p class='near'>{esc(after[:300])}…</p>" if after else '') + f'{link}</details>')

    def render_study_page(self, lang: str, rel: str) -> str:
        lang, tr = 'en' if lang == 'en' else 'fr', self._tf
        self._books()
        try:
            path = UF.resolve(self.base_dir, rel)
            meta, data = SY.load(path) if self.is_study(path) else ({}, [])
        except (OSError, ValueError):
            meta, data = {}, []
        title = meta.get('title') or tr('Étude', 'Study')
        head = f"{self._local_nav(lang, 'files')}<h1>{esc(title)}</h1><p id='status' role='status'></p>"
        if not data:
            return self._books_html(lang, title, head + f"<p>{esc(tr('Ce fichier est vide, ou n’est pas une étude de l’Atelier.', 'This file is empty, or is not a study from the Studio.'))}</p>", '')
        kind, src = meta['type'], self._study_source(meta.get('source') or '')
        cite, body = lambda q, w='': self._study_quote(src, q, w), []  # noqa: E731
        both = f"<div class='acts'><button type='button' class='btn' data-open='1'>{esc(tr('Tout déplier', 'Unfold all'))}</button><button type='button' class='btn' data-open='0'>{esc(tr('Tout replier', 'Fold all'))}</button></div>"
        if kind == 'glossaire':
            body.append(f"<section class='box'><label for='cherche'>{esc(tr('Chercher dans le glossaire', 'Search the glossary'))}</label><input type='text' id='cherche' autocomplete='off'><p id='combien' role='status' class='note'></p></section>")
            for k, names in SY.KINDS.items():
                rows = [r for r in data if r.get('genre') == k]
                if not rows:
                    continue
                items = ''.join(f"<li data-t='{esc((r.get('terme', '') + ' ' + r.get('sens', '')).lower())}'><dfn>{esc(r.get('terme', ''))}</dfn>" + (f" <span class='ou'>({esc(r['mentions'])}×)</span>" if r.get('mentions', '').isdigit() and int(r['mentions']) > 1 else '')
                                + f"<p>{esc(r.get('sens', ''))}</p>{cite(r.get('citation', ''), r.get('renvois', ''))}</li>" for r in rows)
                body.append(f"<section class='box' data-g='{k}'><h2>{esc(names[lang == 'en'])} ({len(rows)})</h2><ul class='{'frise' if k == 'date' else 'etu'}'>{items}</ul></section>")
        elif kind == 'themes':
            links = ''.join(f"<li><a href='#t{i}'>{esc(t['titre'])}</a></li>" for i, t in enumerate(data, 1))
            body.append(f"<nav class='box' aria-label='{esc(tr('Thèmes', 'Themes'))}'><ol>{links}</ol></nav>")
            for i, t in enumerate(data, 1):
                points = ''.join(f"<li><strong>{esc(p['titre'])}</strong><ul>{''.join(f'<li>{esc(x)}</li>' for x in p['idees'])}</ul>{cite(p['citation'], p['renvoi'])}</li>" for p in t['points'])
                body.append(f"<section class='box'><h2 id='t{i}'>{i}. {esc(t['titre'])}</h2><p>{esc(t['resume'])}</p><ul class='etu'>{points}</ul></section>")
        elif kind == 'faq':
            rows = ''.join(f"<li><details class='rep'><summary>{esc(r.get('question', ''))}</summary><p>{esc(r.get('réponse', ''))}</p>{cite(r.get('citation', ''), r.get('renvoi', ''))}</details></li>" for r in data)
            body.append(f"<section class='box'>{both}<ul class='etu'>{rows}</ul></section>")
        else:
            rows = []
            for n, r in enumerate(data):
                clues = []
                for c in filter(None, (r.get(f'piste_{k}', '') for k in (1, 2, 3))):
                    m = re.fullmatch(r'(.*\S)\s\((.*)\)', c)
                    clues.append(cite(m[1], m[2]) if m else cite(c))
                shown = ''.join(f"<details class='rep'><summary>{esc(tr('Extrait', 'Extract'))} {k}</summary>{c}</details>" for k, c in enumerate(clues, 1))
                rows.append(f"<li><h2>{n + 1}. {esc(r.get('question', ''))}</h2><label for='r{n}'>{esc(tr('Votre réponse, avec vos mots', 'Your answer, in your own words'))}</label>"
                            f"<textarea id='r{n}' name='r{n}' rows='3' maxlength='4000'>{esc(r.get('ma_réponse', ''))}</textarea><p>{esc(tr('Besoin d’aide ? Lisez un extrait à la fois :', 'Need help? Read one extract at a time:'))}</p>{shown}"
                            f"<details class='rep'><summary>{esc(tr('Comparer avec la réponse de l’IA', 'Compare with the AI’s answer'))}</summary><p>{esc(r.get('réponse', ''))}</p>{cite(r.get('citation', ''), r.get('renvoi', ''))}</details></li>")
            body.append(f"<p>{esc(tr('Cherchez d’abord la réponse vous-même. Les extraits viennent du texte ; le premier n’est pas toujours le bon.', 'Look for the answer yourself first. The extracts come from the text; the first one is not always the right one.'))}</p>"
                        f"<form class='box' action='pb://action/etude-save' method='get'><input type='hidden' name='p' value='{esc(rel)}'><ul class='etu'>{''.join(rows)}</ul><p><button type='submit' class='btn main'>{esc(tr('Enregistrer mes réponses', 'Save my answers'))}</button></p></form>")
        body.append(f"<p class='note'>{esc(tr('Les citations sont copiées du texte. Les explications sont écrites par une IA : elle peut se tromper.', 'The quotes are copied from the text. The explanations are written by an AI: it can be wrong.'))} "
                    f"<a href='{href('pb://files?' + urlencode({'d': rel.rpartition('/')[0]}))}'>{esc(tr('Voir le fichier', 'See the file'))}</a></p>")
        words = json.dumps({'one': tr('résultat', 'result'), 'many': tr('résultats', 'results')})
        return self._books_html(lang, title, head + ''.join(body), f'var W={words};' + STUDY_JS, STUDY_CSS)
