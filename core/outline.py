"""Sommaire détaillé des longs textes, puis un document par chapitre.

Même organisation que le mode projet de ProAppli Writer : un dossier, 00a-plan.doc.md (phase: plan), puis 01.doc.md, 02.doc.md…
Le plan est un document ordinaire : l'utilisateur peut le corriger, c'est lui qui est relu avant d'écrire chaque chapitre."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

from core import ai, studio as ST, tomd, userfiles as UF

PLAN_NAME = '00a-plan.doc.md'
LONG = 18000            # caractères, soit environ 3 000 mots : au-delà, on commence par le sommaire
MOST = 60               # lectures au plus : au-delà, l'utilisateur choisit une partie du texte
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
        while len(self.d) > 400:
            self.d.pop(next(iter(self.d)))
        UF.write_json(self.path, self.d)


def build(texts, model, opts: dict, stop, tell, kept) -> dict:
    """Lit tout le texte. {titre, resume, parties: [{titre, resume, points}]}"""
    o, name = ST.clean(opts), model['model'] if isinstance(model, dict) else model
    pieces = split(texts, ST.piece_size(model))
    if len(pieces) > MOST:
        raise OSError(f'Ce texte est trop long ({size(texts) // 6000} 000 mots environ). Choisissez-en une partie : un livre, ou quelques chapitres.')
    job = ST.Job(texts, model, {**o, 'note': ''}, stop, tell, 'x')
    topics = []
    for i, p in enumerate(pieces, 1):
        tell(f'Lecture : {i} sur {len(pieces)}…', f'Reading: {i} of {len(pieces)}…')
        key = Kept.key(name, o['lang'], p)
        rows = kept.get(key)
        if rows is None:
            d = job.ask(p, 'Quels sujets ce passage traite-t-il, dans l’ordre ? 1 à 4 sujets. Pour chacun : titre (court et précis) ; idees (2 à 5 idées clés, une phrase chacune, avec les noms et les chiffres).', TOPICS, 900)
            rows = [{'titre': ST.line(r.get('titre'), 120), 'idees': job.rows(r, 'idees', 300)} for r in ST.NB._items(d, 'sujets')]
            rows = [r for r in rows if r['titre'] and r['idees']]
            if rows:                        # une réponse vide n'est pas gardée : elle sera redemandée
                kept.put(key, rows)
        topics += rows
    if not topics:
        raise OSError('L’IA n’a pas su lire ce texte. Réessayez, ou choisissez une IA plus forte.')
    tell('Écriture du sommaire détaillé…', 'Writing the detailed outline…')
    want = max(3, min(12, round(size(texts) / 9000) + ST.LENGTHS[o['length']][2]))
    listing = '\n'.join(f"{i}. {t['titre']}" for i, t in enumerate(topics, 1))
    d = job.ask(listing, f'Voici les sujets d’un long texte, dans l’ordre. Regroupe-les en {want} chapitres qui se suivent. titre : le titre de l’ensemble ; resume : ce dont parle l’ensemble, en 3 à 5 phrases ; '
                'chapitres : titre, resume (2 ou 3 phrases), sujets (les numéros des sujets qu’il contient). Chaque numéro va dans un seul chapitre.',
                O(titre=S, resume=S, chapitres=L(O(titre=S, resume=S, sujets=L({'type': 'integer'}, 1, 40)), 2, 14)), 1900)
    parts = [(ST.line(c.get('titre'), 120), ST.line(c.get('resume'), 700), sorted({n for n in c.get('sujets') or [] if isinstance(n, int) and 0 < n <= len(topics)})) for c in ST.NB._items(d, 'chapitres')]
    parts, seen = [p for p in parts if p[0]], set()
    groups = []
    for title, about, nums in parts:
        nums = [n for n in nums if n not in seen]
        seen.update(nums)
        if nums:
            groups.append([title, about, nums])
    if not groups:                          # l'IA n'a pas su regrouper : des suites de sujets voisins
        step = -(-len(topics) // want)
        groups = [[topics[i]['titre'], '', list(range(i + 1, min(len(topics), i + step) + 1))] for i in range(0, len(topics), step)]
        seen = set(range(1, len(topics) + 1))
    for n in range(1, len(topics) + 1):     # rien n'est perdu : un sujet oublié rejoint le chapitre voisin
        if n not in seen:
            min(groups, key=lambda g: min(abs(n - x) for x in g[2]))[2].append(n)
    groups.sort(key=lambda g: min(g[2]))
    out = []
    for title, about, nums in groups:
        ideas = [x for n in sorted(nums) for x in topics[n - 1]['idees']]
        out.append({'titre': title, 'resume': about, 'points': list(dict.fromkeys(ideas))[:14]})
    return {'titre': ST.line(d.get('titre'), 100) or texts[0][1], 'resume': ST.line(d.get('resume'), 1500), 'parties': out}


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


def select(texts, part: dict, room: int) -> list[tuple[str, str, list[str]]]:
    """Passages qui parlent de ce chapitre, dans l'ordre du texte. Un mot rare compte plus qu'un mot répété partout."""
    words = lambda s: {w[:7] for w in re.findall(r'\w{4,}', s.casefold())} - {w[:7] for w in ai._STOP}  # noqa: E731
    flat = [(i, c) for i, (_r, _t, cs) in enumerate(texts) for c in cs]
    bags = [words(c) for _i, c in flat]
    many = Counter(w for b in bags for w in b)
    want = words(' '.join([part['titre'], part['resume']] + part['points']))
    marks = [sum(math.log(1 + len(flat) / many[w]) for w in want & b) for b in bags]
    near = [m + 0.35 * ((marks[k - 1] if k else 0) + (marks[k + 1] if k + 1 < len(marks) else 0)) for k, m in enumerate(marks)]     # un passage entouré de bons passages est à sa place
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
