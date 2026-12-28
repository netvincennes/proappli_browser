"""Étudier un livre ou un projet : glossaire, sommaire par thème, questions et réponses, enquête.

L'IA lit tout le texte, morceau par morceau. Les citations sont prises dans le texte par ce module, jamais écrites par l'IA :
elles sont donc exactes, et chacune dit d'où elle vient. Les fichiers restent lisibles et modifiables dans Tabler et Writer."""
from __future__ import annotations

import math
import re
import time
from collections import Counter
from pathlib import Path

from core import ai, critique as CR, notebook as NB, outline as OL, studio as ST, tomd

S, L, O = ST.S, ST.L, ST.O
KINDS = {'terme': ('Termes', 'Terms'), 'sigle': ('Sigles', 'Acronyms'), 'personne': ('Personnes et personnages', 'People and characters'), 'lieu': ('Lieux', 'Places'), 'date': ('Dates clés', 'Key dates')}
TERMS = O(entrees=L(O(nom=S, genre={'type': 'string', 'enum': list(KINDS)}, sens=S), 0, 10))
ASKS = O(questions=L(O(question=S, reponse=S, phrase=S), 1, 3))
TOO_BIG = 'Ce texte est trop long ({} 000 mots environ). Choisissez-en une partie : un livre, ou quelques chapitres.'
HEADS = {'glossaire': ['genre', 'terme', 'sens', 'citation', 'renvois', 'mentions'], 'faq': ['question', 'réponse', 'citation', 'renvoi'],
         'enquete': ['question', 'piste_1', 'piste_2', 'piste_3', 'réponse', 'citation', 'renvoi', 'ma_réponse']}


def _cell(s) -> str:
    return re.sub(r'\s+', ' ', str(s or '')).strip().replace('|', '/')


def _stems(s: str) -> set:
    return {w[:7] for w in re.findall(r'\w{4,}', s.casefold())} - {w[:7] for w in ai._STOP}


class Source:
    """Le texte et ses repères : passages, chapitres, phrases."""

    def __init__(self, texts):
        self.rows, self.many = [], len(texts) > 1        # (n° du document, passage, repère)
        self.names = [(rel, title) for rel, title, _cs in texts]
        for d, (_rel, title, cs) in enumerate(texts):
            head = ''
            for k, c in enumerate(cs, 1):
                heads = [ST.line(m[1], 90) for m in re.finditer(r'(?m)^#{1,3}\s+(.+)$', c)]
                head = head or (heads[0] if heads else '')
                here = heads[0] if heads and re.match(r'\s*#', c) else head
                place = here or f'passage {k}/{len(cs)}'
                self.rows.append((d, c, ST.line(f'{title}, {place}' if self.many else place, 160)))
                head = heads[-1] if heads else head
        self.plain = [f' {CR._plain(c)} ' for _d, c, _p in self.rows]
        self.titles = {CR._plain(m[1]) for _d, c, _p in self.rows for m in re.finditer(r'(?m)^#{1,6}\s+(.+)$', c)}
        self.bags = [_stems(c) for _d, c, _p in self.rows]
        self.df = Counter(w for b in self.bags for w in b)

    def pieces(self, room: int) -> list[list[int]]:
        out, size = [[]], 0
        for i, (_d, c, _p) in enumerate(self.rows):
            if out[-1] and size + len(c) > room:
                out.append([])
                size = 0
            out[-1].append(i)
            size += len(c)
        return [p for p in out if p]

    def text(self, ids: list[int]) -> str:
        out, last = [], ''
        for i in ids:
            _d, c, place = self.rows[i]
            out += ([f'[{place}]'] if place != last else []) + [c]
            last = place
        return '\n'.join(out)

    def find(self, quote: str) -> int:
        """Numéro du passage qui contient cette phrase ; -1 sinon."""
        bits = [b for b in map(CR._plain, re.split(r'\.{3}|…', quote)) if b]
        if not bits:
            return -1
        return next((i for i, p in enumerate(self.plain) if all(f' {b} ' in p for b in bits)), -1)

    def sentences(self, i: int) -> list[str]:
        out = []
        for ln in self.rows[i][1].split('\n'):
            if re.match(r'\s*(#|\||!\[|```|\[\d+\])', ln):     # titre, tableau, image, note de bas de page
                continue
            ln = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', re.sub(r'^\s*(?:[-*•>]|\d+[.)])\s+', '', ln))
            for s in re.split(r'(?<=[.!?…])\s+(?=[«“"—A-ZÀ-Ý0-9])', re.sub(r'[*_`]{1,3}', '', ln)):
                s = _cell(s)
                if len(s) > 420:
                    s = s[:400].rsplit(' ', 1)[0] + '…'
                p = CR._plain(s)            # la table des matières répète les titres : ce ne sont pas des phrases
                if len(s.split()) >= 4 and not any(p in t or (len(t) > 20 and t in p and len(p) < len(t) + 25) for t in self.titles):
                    out.append(s)
        return out

    def best(self, idea: str, ids: list[int], skip=(), least: int = 2) -> tuple[str, int]:
        """(phrase du texte qui parle le mieux de cette idée, n° du passage) ; ('', -1) si rien n'en parle."""
        want, top = _stems(idea), (0.0, '', -1)
        for i in ids:
            if len(want & self.bags[i]) < least:
                continue
            for s in self.sentences(i):
                hit = want & _stems(s)
                if len(hit) < least or s in skip:
                    continue
                mark = sum(math.log(1 + len(self.rows) / self.df[w]) if self.df[w] else 0.1 for w in hit) / (1 + len(s) / 600)
                if mark > top[0]:
                    top = (mark, s, i)
        return top[1], top[2]

    def around(self, i: int) -> list[str]:
        """[passage d'avant, passage, passage d'après], dans le même document."""
        near = lambda k: self.rows[k][1] if 0 <= k < len(self.rows) and self.rows[k][0] == self.rows[i][0] else ''  # noqa: E731
        return [near(i - 1), self.rows[i][1], near(i + 1)]

    def where(self, ids) -> str:
        return ' ; '.join(list(dict.fromkeys(self.rows[i][2] for i in ids))[:4])


class _Reader:
    """Interroge l'IA morceau par morceau. Chaque lecture est gardée : un travail arrêté reprend où il en était."""

    def __init__(self, job, kept, what: str):
        o = job.o
        self.job, self.kept = job, kept
        self.base = (what, job.model['model'] if isinstance(job.model, dict) else job.model, o['lang'], o['level'], o['note'])

    def read(self, pieces: list[str], task: str, form: dict, key: str, predict: int) -> list[list[dict]]:
        tell, out, spent, asked = self.job.tell, [], 0.0, 0
        keys = [OL.Kept.key(*self.base, task, p) for p in pieces]
        missing = sum(self.kept.get(k) is None for k in keys)
        for n, (p, k) in enumerate(zip(pieces, keys), 1):
            mins = round(spent / asked * (missing - asked) / 60) if asked > 1 else 0
            tell(f'Lecture : {n} sur {len(pieces)}{OL._left(mins, "encore")}…', f'Reading: {n} of {len(pieces)}{OL._left(mins, "about", " left")}…')
            rows = self.kept.get(k)
            if rows is None:
                t = time.monotonic()
                d = self.job.ask(p, task, form, predict)
                rows = NB._items(d, key)
                spent, asked = spent + time.monotonic() - t, asked + 1
                if rows or key in d:                # une réponse illisible n'est pas gardée
                    self.kept.put(k, rows)
            out.append(rows)
        return out


def _spread(rows: list, most: int) -> list:
    return rows if len(rows) <= most else [rows[k * len(rows) // most] for k in range(most)]


def _year(s: str) -> tuple:
    """Pour ranger les dates : l'année, le mois, le jour. « av. J.-C. » passe avant."""
    m = re.search(r'\b(\d{3,4})\b', s) or re.search(r'\b(\d{1,2})\b(?=\s*(?:av|bc))', s, re.I)
    c = re.search(r'\b([IVXL]+)e\b', s)
    y = int(m[1]) if m else (100 * _roman(c[1]) - 100 if c else 9999)
    if re.search(r'av(ant|\.)?\s*J|\bBC', s, re.I):
        y = -y
    months = 'janv févr mars avr mai juin juil août sept oct nov déc'.split()
    mo = next((i for i, w in enumerate(months, 1) if w in s.casefold()), 0)
    d = re.match(r'\D{0,4}(\d{1,2})(?:er)?\s+[^\W\d]', s)
    return y, mo, int(d[1]) if d else 0


def _roman(s: str) -> int:
    v = [{'I': 1, 'V': 5, 'X': 10, 'L': 50}[c] for c in s]
    return sum(-a if a < b else a for a, b in zip(v, v[1:] + [0]))


# --- les quatre études ------------------------------------------------------------------------------
def _glossary(j, src: Source, reader: _Reader, most: int) -> list[list[str]]:
    pieces = src.pieces(j.size)
    got = reader.read([src.text(p) for p in pieces], 'Relève ce qu’un lecteur doit connaître pour suivre ce passage, 0 à 10 entrées : mots difficiles ou importants (terme), sigles (sigle), personnes et personnages (personne), '
                      'lieux importants (lieu), dates marquantes (date). nom : tel qu’il est écrit dans le texte, sans article ; sens : ce que c’est ou qui c’est d’après ce passage, en une phrase courte ; pour une date, ce qui s’est passé. '
                      'Laisse de côté ce qui est banal.', TERMS, 'entrees', 1000)
    found: dict = {}
    for ids, rows in zip(pieces, got):
        here = ' '.join(src.plain[i] for i in ids)
        for r in rows:
            name = re.sub(r'^(?:l[’\']|les? |la |une? |des |the )', '', ST.line(r.get('nom'), 70), flags=re.I).strip(' .:,«»"')
            kind, sense, p = r.get('genre'), ST.line(r.get('sens'), 300), CR._plain(name)
            # Un nom absent du passage est une invention de l'IA.
            if kind not in KINDS or not p or not sense or CR._plain(sense) == p or f' {p} ' not in here or (kind == 'date' and not re.search(r'\d|\b[IVX]+e\b', name)):
                continue
            e = found.setdefault(p, {'nom': name, 'genres': Counter(), 'sens': []})
            e['genres'][kind] += 1
            e['sens'].append(sense)
    out = []
    for p, e in found.items():
        ids = [i for i, t in enumerate(src.plain) if f' {p} ' in t]
        quotes = [(s, i) for i in ids[:12] for s in src.sentences(i) if f' {p} ' in f' {CR._plain(s)} ']
        kind = e['genres'].most_common(1)[0][0]
        # Pour un sigle, la phrase qui le développe ; sinon celle qui ressemble le plus à la définition.
        near = lambda q: (kind == 'sigle' and bool(re.search(r'\(' + re.escape(e['nom']) + r'\)', q[0])), len(_stems(q[0]) & _stems(' '.join(e['sens']))), -len(q[0]))  # noqa: E731
        sense = max(e['sens'], key=lambda s: min(len(s), 160))
        out.append([kind, e['nom'], sense, max(quotes, key=near)[0] if quotes else '', src.where(ids), sum(src.plain[i].count(f' {p} ') for i in ids)])
    kept = []
    for kind in KINDS:                      # les plus cités de chaque sorte, puis rangés pour la lecture
        rows = sorted((r for r in out if r[0] == kind), key=lambda r: -r[5])[:most]
        kept += sorted(rows, key=(lambda r: _year(r[1])) if kind == 'date' else (lambda r: CR._plain(r[1])))
    if not kept:
        raise OSError('L’IA n’a trouvé aucun terme à expliquer. Réessayez, ou choisissez une IA plus forte.')
    return [[*r[:5], str(r[5])] for r in kept]


def _themes(j, src: Source, reader: _Reader, want: int) -> list[dict]:
    # Des morceaux pas trop gros : sinon l'IA ne donne que quelques sujets vagues, et les thèmes se répètent.
    pieces = src.pieces(max(6000, min(j.size, sum(len(c) for _d, c, _p in src.rows) // 12)))
    got = reader.read([src.text(p) for p in pieces], 'Quels sujets ce passage traite-t-il ? 1 à 4 sujets. Pour chacun : titre (court et précis : l’idée ou la question traitée, pas « les aventures de… ») ; idees (2 à 4 idées clés, une phrase chacune, avec les noms et les chiffres).', OL.TOPICS, 'sujets', 900)
    topics = [(t, ids, ideas) for ids, rows in zip(pieces, got) for r in rows for t, ideas in [(ST.line(r.get('titre'), 110), j.rows(r, 'idees', 300))] if t and ideas]
    if not topics:
        raise OSError('L’IA n’a pas su lire ce texte. Réessayez, ou choisissez une IA plus forte.')
    want = min(want, len(topics))
    listing = lambda rows: '\n'.join(f'{n}. {topics[n - 1][0]}' for n in rows)  # noqa: E731
    every, room = list(range(1, len(topics) + 1)), 150 if j.far else OL.MANY
    j.tell('Recherche des grands thèmes…', 'Looking for the main themes…')
    d = j.ask(listing(_spread(every, room)), f'Voici les sujets d’un texte. Trouve ses {want} grands thèmes : des idées bien différentes les unes des autres, qui reviennent à plusieurs endroits, pas des chapitres. Pour chacun : titre (court) ; resume (ce que le texte en dit, 2 ou 3 phrases) ; '
              'sujets (les numéros des sujets qui en parlent ; un sujet peut aller dans deux thèmes).', O(themes=L(O(titre=S, resume=S, sujets=L({'type': 'integer'}, 1, 40)), min(2, want), want)), 1800)
    themes = []
    for r in NB._items(d, 'themes'):
        t = ST.line(r.get('titre'), 110)
        if t and OL.same(t) not in [OL.same(x['titre']) for x in themes]:
            themes.append({'titre': t, 'resume': ST.line(r.get('resume'), 900), 'n': {n for n in r.get('sujets') or [] if isinstance(n, int) and 0 < n <= len(topics)}})
    if not themes:
        raise OSError(ST.WEAK)
    left = [n for n in every if not any(n in t['n'] for t in themes)]
    if left and len(topics) > room:         # l'IA n'a vu qu'une partie de la liste : elle classe le reste par petits paquets
        names = '\n'.join(f'{n}. {t["titre"]}' for n, t in enumerate(themes, 1))
        for k in range(0, len(left), room):
            j.tell(f'Classement par thème : {k // room + 1} sur {-(-len(left) // room)}…', f'Sorting by theme: {k // room + 1} of {-(-len(left) // room)}…')
            some = left[k:k + room]
            d = j.ask(f'Thèmes :\n{names}\n\nSujets :\n{listing(some)}', 'Range chaque sujet dans le thème qui lui va le mieux. sujet et theme sont des numéros. theme vaut 0 si aucun ne convient.',
                      O(classement=L(O(sujet={'type': 'integer'}, theme={'type': 'integer'}), 1, room)), 40 * len(some))
            for r in NB._items(d, 'classement'):
                if r.get('sujet') in some and isinstance(r.get('theme'), int) and 0 < r['theme'] <= len(themes):
                    themes[r['theme'] - 1]['n'].add(r['sujet'])
    out = []
    for t in themes:
        rows, used = [], set()
        for n in _spread(sorted(t['n']), 8):
            title, ids, ideas = topics[n - 1]
            quote, i = src.best(title + ' ' + ' '.join(ideas), ids, used)
            used.add(quote)
            rows.append({'titre': title, 'idees': ideas, 'citation': quote, 'renvoi': src.rows[i][2] if i >= 0 else src.where(ids)})
        if rows:
            out.append({'titre': t['titre'], 'resume': t['resume'], 'points': rows})
    if not out:
        raise OSError(ST.WEAK)
    return out


def _asked(j, src: Source, reader: _Reader, n: int, task: str) -> list[tuple[str, str, str, int, list[int]]]:
    """[(question, réponse, phrase exacte, son passage, passages lus)] prises d'un bout à l'autre du texte."""
    total = sum(len(c) for _d, c, _p in src.rows)
    pieces = _spread(src.pieces(max(6000, min(j.size, total // max(1, n // 2)))), n)      # peu de questions à la fois : elles sont meilleures
    each = max(1, min(6, -(-n // len(pieces))))
    form = O(questions=L(ASKS['properties']['questions']['items'], 1, each))
    got = reader.read([src.text(p) for p in pieces], task.format(n=each), form, 'questions', 300 + 600 * each)
    out, seen = [], set()
    for ids, rows in zip(pieces, got):
        for r in rows[:each]:
            q, a, said = ST.line(r.get('question'), 300), ST.line(re.sub(r'\s*(?:La|Une) phrase (?:la plus utile|du texte)[^.]*?:\s*«.*$', '', _cell(r.get('reponse'))), 900), _cell(r.get('phrase'))
            a = a if len(a) < 90 else re.sub(r'\s*«[^»]*»\s*\.?$', '', a) if re.search(r'[.!?…]\s*«[^»]*»\s*\.?$', a) else a      # la citation est montrée à part
            if len(q) < 8 or len(a) < 2 or OL.same(q) in seen:
                continue
            i = src.find(said) if CR.is_quoted(said, src.text(ids)) else -1
            if i < 0:
                said, i = src.best(q + ' ' + a, ids)
            if i < 0:                       # rien dans le texte ne soutient la réponse
                continue
            seen.add(OL.same(q))
            out.append((q, a, said, i, ids))
    if not out:
        raise OSError(ST.WEAK)
    return out[:n]


def _faq(j, src, reader, n) -> list[list[str]]:
    rows = _asked(j, src, reader, n, 'Écris {n} questions qu’un lecteur se pose vraiment sur ce passage, avec la réponse. question : complète, compréhensible sans avoir le texte sous les yeux ; reponse : 1 à 4 phrases, tirées du texte ; '
                  'phrase : la phrase du texte qui le montre, recopiée mot pour mot.')
    return [[q, a, said, src.rows[i][2]] for q, a, said, i, _ids in rows]


def _hunt(j, src, reader, n) -> list[list[str]]:
    rows = _asked(j, src, reader, n, 'Écris {n} questions ouvertes qui font réfléchir sur ce passage : pourquoi, comment, quelle différence, que se passerait-il si… Jamais une question à laquelle on répond par oui, non, un nom ou une date. '
                  'question : compréhensible sans le texte sous les yeux, sans donner la réponse ; reponse : ce qu’on peut répondre d’après le texte, 2 à 4 phrases ; phrase : la phrase du texte la plus utile pour trouver, recopiée mot pour mot.')
    out = []
    for q, a, said, i, ids in rows:
        # Pistes : d'abord des extraits qui parlent de la question, ici ou ailleurs ; la phrase décisive vient en dernier.
        clues, used = [], {said}
        for pool in (range(len(src.rows)), ids):
            s, k = src.best(q, pool, used)
            if s:
                used.add(s)
                clues.append(f'{s} ({src.rows[k][2]})')
        clues.append(f'{said} ({src.rows[i][2]})')
        out.append([q, *(clues + ['', ''])[:3], a, said, src.rows[i][2], ''])
    return out


def build(texts, model, opts: dict, stop, tell, kept) -> tuple[str, dict, object]:
    """(genre d'étude, renseignements, contenu). Lit tout le texte."""
    j = ST.Job(texts, model, opts, stop, tell, 'x')
    kind, src, longer = j.o['goal'], Source(texts), {'court': 0, 'auto': 1, 'detaille': 2}[j.o['length']]
    if len(src.pieces(j.size)) > OL.MOST:
        raise OSError(TOO_BIG.format(OL.size(texts) // 6000))
    reader, parts = _Reader(j, kept, kind), len(src.pieces(j.size))
    if kind == 'glossaire':
        data = _glossary(j, src, reader, (15, 40, 100)[longer])
    elif kind == 'themes':
        data = _themes(j, src, reader, min((4, 6, 10)[longer], 2 + 2 * parts))
    else:
        n = min((6, 12, 24)[longer] if kind == 'faq' else (4, 8, 15)[longer], max(4 * parts, OL.size(texts) // 1500, 1))
        data = (_faq if kind == 'faq' else _hunt)(j, src, reader, n)
    return kind, {'niveau': j.o['level'], 'sources': j.info['sources']}, data


# --- fichiers -------------------------------------------------------------------------------------
def save(folder: Path, kind: str, name: str, data, info: dict, lang: str, model: str, source: str) -> tuple[Path, list[Path]]:
    """(l'étude, documents en plus : la chronologie d'un glossaire)"""
    en = lang == 'en'
    title = f"{ST.GOALS[kind][en].split(' :')[0].split(':')[0]} - {name}"
    meta = {'type': kind, 'lang': lang, 'source': source, 'auteur': 'IA', 'ia': model, **info}
    if kind != 'themes':
        made = tomd.save(folder, title, 'table', tomd.table([HEADS[kind]] + [[_cell(c) for c in r] for r in data]) + '\n', **meta)
        dates = [r for r in data if kind == 'glossaire' and r[0] == 'date']
        draw = NB.timeline(name, [(r[1], r[2]) for r in dates]) if len(dates) > 2 else ''
        if not draw:
            return made, []
        head = f"{'Timeline' if en else 'Chronologie'} - {name}"
        rows = '\n'.join(f'- **{r[1]}** : {r[2]} ({r[4]})' for r in dates)
        return made, [tomd.save(folder, head, 'doc', f'# {head}\n\n{draw}\n\n{rows}\n', **{**meta, 'type': 'document'})]
    body = [f'# {title}', NB.mindmap(name, [(t['titre'], [p['titre'] for p in t['points']]) for t in data])]
    for i, t in enumerate(data, 1):
        body += [f"## {i}. {t['titre']}", t['resume']]
        for p in t['points']:
            body += [f"### {p['titre']}", ST.bullets(p['idees'])] + ([f"> {p['citation']}"] if p['citation'] else []) + [f"— {p['renvoi']}"]
    body += ['---', '*' + (f'Written by an AI ({model}) after reading the whole text. The quotes are exact; the rest can be wrong: please check.' if en else
                           f'Écrit par une IA ({model}) après lecture de tout le texte. Les citations sont exactes ; le reste peut être faux : vérifiez.') + '*']
    return tomd.save(folder, title, 'doc', '\n\n'.join(x for x in body if x), **meta), []


def _split_row(ln: str) -> list[str]:
    return [c.strip() for c in re.split(r'(?<!\\)\|', ln.strip()[1:].rstrip()[:-1])]


def load(path: Path) -> tuple[dict, list]:
    """(en-tête, contenu) d'une étude, même corrigée dans Tabler ou Writer. Contenu : des lignes {colonne: valeur}, ou des thèmes."""
    meta, text = tomd.split_front(path.read_text('utf-8-sig', 'replace'))
    if meta.get('type') != 'themes':
        rows = [_split_row(ln) for ln in text.splitlines() if ln.strip().startswith('|')]
        return meta, [dict(zip(rows[0], r)) for r in rows[2:] if any(r)] if len(rows) > 2 else []
    out: list = []
    for ln in map(str.strip, re.sub(r'(?s)```.*?```', '', text).splitlines()):
        if not ln or ln == '---' or re.match(r'#\s|\*[^*]', ln):
            continue
        if ln.startswith('## '):
            out.append({'titre': re.sub(r'^\d+\.\s*', '', ln[3:]), 'resume': '', 'points': []})
        elif out and ln.startswith('### '):
            out[-1]['points'].append({'titre': ln[4:], 'idees': [], 'citation': '', 'renvoi': ''})
        elif out and not out[-1]['points']:
            out[-1]['resume'] = (out[-1]['resume'] + ' ' + ln).strip()
        elif out:
            p = out[-1]['points'][-1]
            if ln.startswith('> '):
                p['citation'] = (p['citation'] + ' ' + ln[2:]).strip()
            elif ln.startswith('— '):
                p['renvoi'] = ln[2:]
            else:
                p['idees'].append(re.sub(r'^[-*]\s+', '', ln))
    return meta, out


def answer(path: Path, said: dict[int, str]) -> None:
    """Garde les réponses de l'utilisateur dans le fichier de l'enquête, sans toucher au reste."""
    lines, n, at = path.read_text('utf-8').split('\n'), -2, -1
    for k, ln in enumerate(lines):
        if not ln.strip().startswith('|'):
            continue
        cells = _split_row(ln)
        if n == -2:
            at = cells.index('ma_réponse') if 'ma_réponse' in cells else -1
            if at < 0:
                raise OSError('Ce fichier n’a plus de colonne « ma_réponse ».')
        elif n >= 0 and n in said and at < len(cells):
            cells[at] = _cell(said[n])
            lines[k] = '| ' + ' | '.join(cells) + ' |'
        n += 1
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text('\n'.join(lines), encoding='utf-8')
    tmp.replace(path)
