"""Sommaire détaillé des longs textes, puis un document par chapitre.

Même organisation que le mode projet de ProAppli Writer : un dossier, 00a-plan.doc.md (phase: plan), puis 01.doc.md, 02.doc.md…
Le plan est un document ordinaire : l'utilisateur peut le corriger, c'est lui qui est relu avant d'écrire chaque chapitre."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

from core import ai, studio as ST, tomd, userfiles as UF

PLAN_NAME = '00a-plan.doc.md'
LONG = 18000            # caractères, soit environ 3 000 mots : au-delà, on commence par le sommaire
MOST = 400              # lectures au plus (250 000 mots avec une IA locale) : au-delà, l'utilisateur choisit une partie du texte
MANY = 40               # sujets regroupés en une fois : une petite IA perd le fil au-delà
S, L, O = ST.S, ST.L, ST.O
TOPICS = O(sujets=L(O(titre=S, idees=L(S, 2, 5)), 1, 4))


def size(texts) -> int:
    return sum(len(c) for _r, _t, cs in texts for c in cs)


def is_long(texts, model, opts: dict) -> bool:
    """Un discours s'analyse d'un bloc tant que l'IA peut le lire en entier."""
    limit = LONG
    if ST.clean(opts)['goal'] == 'analyse':
        limit = max(LONG, ST.piece_size(model) * (6 if isinstance(model, dict) else 4))
    return size(texts) > limit


def split(texts, room: int) -> list[str]:
    """Tout le texte, en morceaux qui se suivent. Chaque document commence un nouveau morceau s'il est long."""
    out, cur = [], ''
    for _rel, title, cs in texts:
        if cur and len(cur) > room // 2:
            out.append(cur)
            cur = ''
        cur += f'\n\n[{title}]'
        for c in cs:
            if len(cur) + len(c) > room:
                out.append(cur)
                cur = f'[{title}]'
            cur += '\n\n' + c
    return [p.strip() for p in out + [cur] if p.strip()]


# --- chapitres de l'auteur ---
_RANK = r'(?:\d+|[ivxlc]+|premi[eè]re?|deuxi[eè]me|seconde?|troisi[eè]me|quatri[eè]me|cinqui[eè]me|sixi[eè]me|septi[eè]me|huiti[eè]me|neuvi[eè]me|dixi[eè]me)\b.*'
_HEADS = [re.compile(p, re.I) for p in (r'#\s+(.+)', r'##\s+(.+)', *(rf'(?:#+\s*)?({w}\s+{_RANK})' for w in ('(?:chapitre|chapter)', '(?:livre|book)', '(?:partie|part)')))]
SHORT = 1500            # caractères : un chapitre plus court rejoint son voisin


def _title(s: str) -> str:
    return ST.line(re.sub(r'[*_`\\]+', '', s).strip(' :'), 120)


def same(title: str) -> str:
    return ' '.join(re.findall(r'\w+', title.casefold()))


def chapters(texts) -> list[tuple[str, list[str]]]:
    """[(titre, passages)] si l'auteur a déjà découpé son texte en chapitres utilisables, sinon []."""
    if len(texts) != 1:
        return []
    lines = [(k, ln) for k, c in enumerate(texts[0][2]) for ln in c.split('\n')]
    total = sum(len(ln) for _k, ln in lines)
    for head in _HEADS:
        found, times = {}, Counter()            # titre répété (table des matières) : la dernière place est la bonne
        for i, (_k, ln) in enumerate(lines):
            m = head.fullmatch(ln.strip()) if len(ln) <= 160 else None
            if m and _title(m[1]):
                found[same(_title(m[1]))] = (i, _title(m[1]))
                times[same(_title(m[1]))] += 1
        marks = sorted(found.values())
        # Trois fois le même titre : la numérotation recommence dans chaque partie, ou c'est une rubrique répétée.
        if len(marks) < 3 or max(times.values()) > 2:
            continue
        out = []
        for (i, title), (end, _t) in zip(marks, marks[1:] + [(len(lines), '')]):
            rows = {}
            for k, ln in lines[i:end]:
                rows.setdefault(k, []).append(ln)
            out.append([title, ['\n'.join(r) for r in rows.values()]])
        long = lambda s: sum(map(len, s[1]))  # noqa: E731
        kept = []
        for s in out:
            if kept and min(long(s), long(kept[-1])) < SHORT:
                big = kept[-1] if long(kept[-1]) >= long(s) else s
                kept[-1] = [big[0], kept[-1][1] + s[1]]
            else:
                kept.append(s)
        covered = sum(map(long, kept))
        if 3 <= len(kept) <= 40 and covered >= 0.85 * total and max(map(long, kept)) <= 0.6 * covered:
            return [(t, cs) for t, cs in kept]
    return []


def scope(texts, part: dict) -> list[tuple[str, str, list[str]]]:
    """Le chapitre de l'auteur qui porte ce titre ; sinon tout le texte."""
    cs = next((c for t, c in chapters(texts) if same(t) == same(part['titre'])), None)
    return [(texts[0][0], texts[0][1], cs)] if cs else texts


class Kept:
    """Lectures déjà faites, gardées sur cet ordinateur : un travail interrompu reprend où il s'est arrêté."""

    def __init__(self, base):
        self.path = Path(base) / 'profiles' / 'default' / 'index' / 'atelier-lectures.json'
        try:
            d = json.loads(self.path.read_text('utf-8'))
            self.d = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            self.d = {}

    @staticmethod
    def key(*parts) -> str:
        return hashlib.sha256('\0'.join(map(str, parts)).encode()).hexdigest()[:32]

    def get(self, key: str):
        return self.d.get(key)

    def put(self, key: str, value) -> None:
        self.d[key] = value
        while len(self.d) > 3 * MOST:
            self.d.pop(next(iter(self.d)))
        UF.write_json(self.path, self.d)


def build(texts, model, opts: dict, stop, tell, kept) -> dict:
    """Lit tout le texte. {titre, resume, parties: [{titre, resume, points}]}"""
    o, name = ST.clean(opts), model['model'] if isinstance(model, dict) else model
    room, own = ST.piece_size(model), chapters(texts)
    each = [split([(texts[0][0], texts[0][1], cs)], room) for _t, cs in own]
    pieces = [p for ps in each for p in ps] if own else split(texts, room)
    if len(pieces) > MOST:
        raise OSError(f'Ce texte est trop long ({size(texts) // 6000} 000 mots environ). Choisissez-en une partie : un livre, ou quelques chapitres.')
    job = ST.Job(texts, model, {**o, 'note': ''}, stop, tell, 'x')
    topics, spent, asked, ends = [], 0.0, 0, []
    missing = sum(kept.get(Kept.key(name, o['lang'], p)) is None for p in pieces)
    for i, p in enumerate(pieces, 1):
        mins = round(spent / asked * (missing - asked) / 60) if asked > 1 else 0
        tell(f'Lecture : {i} sur {len(pieces)}{_left(mins, "encore")}…', f'Reading: {i} of {len(pieces)}{_left(mins, "about", " left")}…')
        key = Kept.key(name, o['lang'], p)
        rows = kept.get(key)
        if rows is None:
            start = time.monotonic()
            d = job.ask(p, 'Quels sujets ce passage traite-t-il, dans l’ordre ? 1 à 4 sujets. Pour chacun : titre (court et précis) ; idees (2 à 5 idées clés, une phrase chacune, avec les noms et les chiffres).', TOPICS, 900)
            rows = [{'titre': ST.line(r.get('titre'), 120), 'idees': job.rows(r, 'idees', 300)} for r in ST.NB._items(d, 'sujets')]
            rows = [r for r in rows if r['titre'] and r['idees']]
            spent, asked = spent + time.monotonic() - start, asked + 1
            if rows:                        # une réponse vide n'est pas gardée : elle sera redemandée
                kept.put(key, rows)
        topics += rows
        ends.append(len(topics))
    if not topics:
        raise OSError('L’IA n’a pas su lire ce texte. Réessayez, ou choisissez une IA plus forte.')
    if own:
        return _follow(job, texts, [t for t, _cs in own], [len(ps) for ps in each], topics, ends)
    want = max(3, min(12, round(size(texts) / 9000) + ST.LENGTHS[o['length']][2]))
    # Beaucoup de sujets : d'abord des sections de sujets voisins, puis des sections de sections, jusqu'à une liste lisible d'un coup.
    groups = [[t['titre'], '', [n]] for n, t in enumerate(topics)]
    while len(groups) > max(MANY, 2 * want):
        out, steps = [], range(0, len(groups), MANY)
        for k, at in enumerate(steps, 1):
            tell(f'Regroupement des sujets : {k} sur {len(steps)}…', f'Grouping the topics: {k} of {len(steps)}…')
            some = groups[at:at + MANY]
            out += _group(job, some, max(1, len(some) // 8, min(14, len(some) * 32 // len(groups))))[0]
        groups = out
    tell('Écriture du sommaire détaillé…', 'Writing the detailed outline…')
    groups, d = _group(job, groups, want)
    out = [{'titre': title, 'resume': about, 'points': _spread([topics[n]['idees'] for n in nums], 14)} for title, about, nums in groups]
    return {'titre': ST.line(d.get('titre'), 100) or texts[0][1], 'resume': ST.line(d.get('resume'), 1500), 'parties': out}


def _follow(job, texts, titles, counts, topics, ends) -> dict:
    """Sommaire qui garde les chapitres de l'auteur : l'IA les résume, elle ne les change pas."""
    out, piece, at = [], 0, 0
    for k, (title, n) in enumerate(zip(titles, counts), 1):
        job.tell(f'Résumé des chapitres : {k} sur {len(titles)}…', f'Summary of the chapters: {k} of {len(titles)}…')
        piece += n
        rows, at = topics[at:ends[piece - 1]], ends[piece - 1]
        points = _spread([r['idees'] for r in rows], 14)
        about = job.ask('\n'.join('- ' + p for p in points), f'Voici les idées du chapitre « {title} ». Résume-le en 2 ou 3 phrases.', O(resume=S), 400) if points else {}
        out.append({'titre': title, 'resume': ST.line(about.get('resume') if isinstance(about, dict) else '', 700), 'points': points})
    job.tell('Écriture du sommaire détaillé…', 'Writing the detailed outline…')
    listing = '\n'.join(f"{i}. {p['titre']} : {p['resume'][:220]}" for i, p in enumerate(out, 1))
    d = job.ask(listing, 'Voici les chapitres d’un livre. resume : ce dont parle le livre, en 3 à 5 phrases.', O(resume=S), 600)
    return {'titre': ST.line(texts[0][1], 100), 'resume': ST.line(d.get('resume') if isinstance(d, dict) else '', 1500), 'parties': out, 'auteur': True}


def _left(mins: int, before: str, after: str = '') -> str:
    """Temps restant, pour patienter : « (encore 25 min) »."""
    if mins < 1:
        return ''
    return f" ({before} {f'{mins // 60} h {mins % 60:02d}' if mins >= 60 else f'{mins} min'}{after})"


def _spread(ideas: list[list[str]], most: int) -> list[str]:
    """Idées de tout le chapitre, pas seulement de son début : une par sujet d'abord, puis les suivantes."""
    out = []
    for rank in range(max(map(len, ideas), default=0)):
        row = [(n, i[rank]) for n, i in enumerate(ideas) if len(i) > rank and i[rank] not in [x for _n, x in out]]
        room = most - len(out)
        if room <= 0:
            break
        out += row if len(row) <= room else [row[k * len(row) // room] for k in range(room)]
    return list(dict.fromkeys(x for _n, x in sorted(out, key=lambda r: r[0])))


def _group(job, items: list, want: int) -> tuple[list, dict]:
    """Regroupe des sujets qui se suivent. items et résultat : [titre, résumé, numéros des sujets d'origine]."""
    listing = '\n'.join(f'{i}. {x[0]}' for i, x in enumerate(items, 1))
    d = job.ask(listing, f'Voici les sujets d’un long texte, dans l’ordre. Regroupe-les en {want} chapitres qui se suivent. titre : le titre de l’ensemble ; resume : ce dont parle l’ensemble, en 3 à 5 phrases ; '
                'chapitres : titre, resume (2 ou 3 phrases), sujets (les numéros des sujets qu’il contient). Chaque numéro va dans un seul chapitre.',
                O(titre=S, resume=S, chapitres=L(O(titre=S, resume=S, sujets=L({'type': 'integer'}, 1, 40)), min(2, want), 14)), 1900)
    parts = [(ST.line(c.get('titre'), 120), ST.line(c.get('resume'), 700), sorted({n for n in c.get('sujets') or [] if isinstance(n, int) and 0 < n <= len(items)})) for c in ST.NB._items(d, 'chapitres')]
    parts, seen, groups = [p for p in parts if p[0]], set(), []
    for title, about, nums in parts:
        nums = [n for n in nums if n not in seen]
        seen.update(nums)
        if nums:
            groups.append([title, about, nums])
    # Une petite IA met parfois presque tout dans un seul groupe : des suites de sujets voisins valent mieux.
    if not groups or (len(items) > 12 and max(len(g[2]) for g in groups) > 0.7 * len(items)):
        step = -(-len(items) // want)
        groups = [[items[i][0], '', list(range(i + 1, min(len(items), i + step) + 1))] for i in range(0, len(items), step)]
        seen = set(range(1, len(items) + 1))
    for n in range(1, len(items) + 1):      # rien n'est perdu : un sujet oublié rejoint le chapitre voisin
        if n not in seen:
            min(groups, key=lambda g: min(abs(n - x) for x in g[2]))[2].append(n)
    groups.sort(key=lambda g: min(g[2]))
    return [[title, about, sorted(o for n in nums for o in items[n - 1][2])] for title, about, nums in groups], d


def save(folder: Path, plan: dict, opts: dict, source: str, model: str, before: str = '') -> Path:
    """Nouveau dossier au nom de l'ouvrage, avec son plan."""
    o = ST.clean(opts)
    w = lambda f, e: f if o['lang'] == 'fr' else e  # noqa: E731
    name, n = UF.clean_name(plan['titre'], 'ouvrage', 80), 1
    while (target := folder / (name + (f' ({n})' if n > 1 else ''))).exists():
        n += 1
    body = [f"# {plan['titre']} — {w('Plan du projet', 'Project outline')}", f"## {w('Résumé général', 'General summary')}", plan['resume'], f"## {w('Plan détaillé', 'Detailed outline')}"]
    if before.strip():
        body[1:1] = [f"## {w('Ce que je pensais avant', 'What I thought before')}", ST.quoted(before)]
    for i, p in enumerate(plan['parties'], 1):
        body += [f"### {i}. {p['titre']}", p['resume'], ST.bullets(p['points'])]
    if plan.get('auteur'):
        body.insert(1, '*' + w('Ce sommaire suit les chapitres de l’auteur.', 'This outline follows the author’s own chapters.') + '*')
    body += ['---', '*' + w(f'Sommaire écrit par une IA ({model}) après lecture de tout le texte. Vous pouvez le corriger : les chapitres suivront vos changements.',
                            f'Outline written by an AI ({model}) after reading the whole text. You can correct it: the chapters will follow your changes.') + '*']
    return tomd.save(target, plan['titre'], 'doc', '\n\n'.join(x for x in body if x), '00a-plan', type='book', genre=o['goal'], total_chapters=len(plan['parties']), phase='plan', lang=o['lang'], source=source, auteur='IA', ia=model)


def read(path: Path) -> dict:
    """Relit un plan, corrigé ou non par l'utilisateur : {titre, resume, source, parties}. Un plan de Writer convient aussi."""
    meta, text = tomd.split_front(path.read_text('utf-8', 'replace'))
    out = {'titre': meta.get('title') or path.parent.name, 'resume': '', 'source': meta.get('source') or '', 'goal': meta.get('genre') or '', 'parties': []}
    where = ''
    for ln in text.splitlines():
        ln = ln.strip()
        head = re.match(r'(#{1,6})\s+(.+)', ln)
        chapter = re.match(r'[-*]\s+\*\*(.+?)\*\*\s*:?\s*(.*)', ln) if where == 'plan' and not any(p.get('h') for p in out['parties']) else None
        if head and len(head[1]) <= 2:
            low = head[2].casefold()
            where = 'plan' if re.search(r'plan détaillé|detailed outline', low) else 'resume' if re.search(r'résumé|summary', low) else ''
        elif where == 'plan' and (head or chapter):
            title = re.sub(r'^\s*(?:chapitre\s+|chapter\s+)?\d+\s*[.):—-]\s*', '', head[2] if head else chapter[1], flags=re.I).strip()
            if title:
                out['parties'].append({'titre': ST.line(title, 120), 'resume': '' if head else ST.line(chapter[2], 700), 'points': [], 'h': bool(head)})
        elif not ln or ln == '---' or re.fullmatch(r'\*[^*].*\*', ln):
            continue
        elif where == 'resume':
            out['resume'] = (out['resume'] + ' ' + ln).strip()
        elif where == 'plan' and out['parties']:
            p = out['parties'][-1]
            if re.match(r'[-*]\s+', ln):
                p['points'].append(ST.line(ln[1:], 400))
            else:
                p['resume'] = (p['resume'] + ' ' + ln).strip()
    return out


def done(folder: Path, n: int) -> str:
    """Fichier du chapitre n, s'il est écrit."""
    return next((f'{n:02d}{end}' for end in ('.doc.md', '.md') if (folder / f'{n:02d}{end}').is_file()), '')


def found(base) -> list[tuple[str, dict]]:
    """[(dossier, plan)] des sommaires déjà faits, le plus récent d'abord."""
    root, rows = UF.app_dir(base), []
    if root is None:
        return []
    for p in UF.projects(base):
        for f in (root / 'documents' / p / 'ia').glob('*/' + PLAN_NAME):
            try:
                rows.append((f.stat().st_mtime, f.parent.relative_to(root).as_posix(), read(f)))
            except OSError:
                pass
    return [(rel, plan) for _t, rel, plan in sorted(rows, key=lambda r: -r[0]) if plan['parties']]


def ideas(part: dict) -> list[str]:
    """Ce que l'on cherche par le sens pour un chapitre : son sujet, puis chacune de ses idées."""
    return [f"{part['titre']}. {part['resume']}".strip()] + part['points']


def select(texts, part: dict, room: int, sense: dict | None = None) -> list[tuple[str, str, list[str]]]:
    """Passages qui parlent de ce chapitre, dans l'ordre du texte. Un mot rare compte plus qu'un mot répété partout.
    sense : {(fichier, passage): proximité de sens}, pour trouver aussi ce qui est dit avec d'autres mots."""
    words = lambda s: {w[:7] for w in re.findall(r'\w{4,}', s.casefold())} - {w[:7] for w in ai._STOP}  # noqa: E731
    flat = [(i, c) for i, (_r, _t, cs) in enumerate(texts) for c in cs]
    bags = [words(c) for _i, c in flat]
    many = Counter(w for b in bags for w in b)
    want = words(' '.join([part['titre'], part['resume']] + part['points']))
    marks = [sum(math.log(1 + len(flat) / many[w]) for w in want & b) for b in bags]
    close = [(sense or {}).get((texts[i][0], c), 0.0) for i, c in flat]
    known = [x for x in close if x > 0]
    if known and max(known) > min(known):   # deux mesures ramenées entre 0 et 1 ; le sens compte double (réglé sur 20 chapitres de Candide)
        low, high, top = min(known), max(known), max(marks) or 1.0
        marks = [m / top + 2 * max(0.0, x - low) / (high - low) for m, x in zip(marks, close)]
    near = [m + 0.7 * ((marks[k - 1] if k else 0) + (marks[k + 1] if k + 1 < len(marks) else 0)) for k, m in enumerate(marks)]     # un passage entouré de bons passages est à sa place
    keep, used = set(), 0
    for k in sorted(range(len(flat)), key=lambda k: -near[k]):
        if near[k] <= 0 or used + len(flat[k][1]) > room:
            continue
        keep.add(k)
        used += len(flat[k][1])
    out = []
    for i, (rel, title, _cs) in enumerate(texts):
        rows = [c for k, (d, c) in enumerate(flat) if d == i and k in keep]
        if rows:
            out.append((rel, title, rows))
    return out
