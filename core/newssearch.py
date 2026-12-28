"""Recherche par mots dans les flux choisis par l'utilisateur. Tout se passe sur cet ordinateur :
les flux sont lus comme d'habitude et les mots cherchés ne partent nulle part (sauf option « plus loin », voir fetch)."""
from __future__ import annotations

import html
import json
import re
import threading
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote

from core import ai, rss

FRESH = 600             # un flux lu il y a moins de dix minutes n'est pas relu
MAX_BYTES = 12_000_000
_cache: dict = {}
_lock = threading.Lock()
_STOP = set('le la les l un une des de du d au aux et ou en a dans sur pour par avec sans ce cet cette ces se s sa son ses qui que qu quoi dont est sont '
            'the a an of to in on for and or with by at from is are'.split())
SCHEMA = {'type': 'object', 'properties': {'mots': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['mots']}


# --- lecture des flux ------------------------------------------------------------------------------
def _plain(s: str, limit: int = 0) -> str:
    s = html.unescape(re.sub(r'<[^>]*>', ' ', html.unescape(s or '')))
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:limit] if limit else s


def _when(s: str) -> float:
    s = (s or '').strip()
    if not s:
        return 0.0
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = datetime.fromisoformat(re.sub(r'\.\d+', '', s).replace('Z', '+00:00'))
        except ValueError:
            return 0.0
    try:
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (OverflowError, ValueError, OSError):
        return 0.0


def parse(data: bytes) -> tuple[list[dict], bool]:
    """(articles, le site est fait avec WordPress). Lit RSS et Atom : title, url, text, when."""
    root = ET.fromstring(data)
    name = lambda e: e.tag.rsplit('}', 1)[-1].lower() if isinstance(e.tag, str) else ''  # noqa: E731
    wp, rows = False, []
    for e in root.iter():
        if name(e) == 'generator':
            wp = wp or 'wordpress.org' in (e.text or '')
        if name(e) not in ('item', 'entry'):
            continue
        got = {'title': '', 'url': '', 'text': '', 'when': 0.0}
        for c in e:
            n, t = name(c), ''.join(c.itertext()).strip()
            if n == 'title' and not got['title']:
                got['title'] = _plain(t, 400)
            elif n == 'link':
                u = t or (c.get('href') or '').strip()
                if u and (not got['url'] or c.get('rel') == 'alternate') and c.get('rel', 'alternate') == 'alternate':
                    got['url'] = u
            elif n in ('description', 'summary', 'encoded', 'content', 'category'):
                got['text'] += ' ' + _plain(t or c.get('term') or '', 30_000)
            elif n in ('pubdate', 'date', 'published', 'updated') and not got['when']:
                got['when'] = _when(t)
        got['text'] = got['text'].strip()
        if got['title'] and got['url'].startswith(('http://', 'https://')):
            rows.append(got)
    return rows, wp


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'PrivateBrowser/0.1'}), timeout=12) as r:
        return r.read(MAX_BYTES)


def fetch(url: str, deeper: str = '') -> list[dict]:
    """Articles d'un flux. deeper : mots demandés au site lui-même s'il est fait avec WordPress (articles anciens)."""
    with _lock:
        t, rows, wp = _cache.get(url, (0, [], False))
    if time.time() - t > FRESH:
        if rss.is_telegram_source(url):
            rows, wp = [{'text': '', 'when': 0.0, **r} for r in rss.fetch_telegram_channel(url, limit=40)], False
        else:
            rows, wp = parse(_get(url))
        with _lock:
            while len(_cache) >= 200:
                _cache.pop(next(iter(_cache)))
            _cache[url] = (time.time(), rows, wp)
    if deeper and wp:
        try:
            old = parse(_get(url + ('&' if '?' in url else '?') + 's=' + quote(deeper)))[0]
        except (OSError, ValueError, ET.ParseError):
            old = []
        known = {r['url'] for r in rows}
        if {r['url'] for r in old} != known:            # sinon le site a ignoré les mots
            rows = rows + [{**r, 'site': True} for r in old if r['url'] not in known]
    return rows


# --- comparaison des mots ----------------------------------------------------------------------------
def fold(s: str) -> str:
    s = unicodedata.normalize('NFKD', s.casefold().replace('œ', 'oe').replace('æ', 'ae'))
    return ''.join(c for c in s if not unicodedata.combining(c))


def words(s: str) -> list[str]:
    all_ = re.findall(r'\w+', fold(s))
    return [w for w in dict.fromkeys(all_) if w not in _STOP] or list(dict.fromkeys(all_))


_ENDS = '(?:ien|ienne|ais|aise|ois|oise|al|ale|aux|ique|ier|iere|aire|ain|aine)s?'


def _pattern(word: str) -> str:
    """Le mot, son pluriel et ses formes proches : « ukraine » trouve « ukrainien », mais « santé » ne trouve pas « Santa »."""
    if len(word) < 4 or word.isdigit():
        return rf'\b{re.escape(word)}s?\b'
    one = re.sub(r'[sx]$', '', word) if len(word) > 4 else word
    root = re.sub(r'e$', '', one) if len(one) > 4 else one
    return rf'\b(?:{re.escape(one)}\w{{0,3}}|{re.escape(root)}{_ENDS})\b'


def _has(text: str, term: str) -> int:
    """Nombre de mots de term absents du texte."""
    return sum(not re.search(_pattern(w), text) for w in words(term))


def match(rows: list[dict], query: str, close: list[str] = ()) -> list[dict]:
    """Articles trouvés : d'abord ceux dont le titre répond, puis les plus récents.
    rank : 0 titre, 1 mot proche dans le titre, 2 résumé, 3 mot proche dans le résumé, 4 trouvé par le site, 5 une partie des mots."""
    out, seen, n = [], set(), len(words(query))
    if not n:
        return []
    near = [c for c in close if words(c)]
    for r in rows:
        title = fold(r['title'])
        if r['url'] in seen or (r.get('source'), title) in seen:
            continue
        text, by = title + ' \n ' + fold(r['text']), ''
        miss = _has(text, query)
        if not _has(title, query):
            rank = 0
        elif by := next((c for c in near if not _has(title, c)), ''):
            rank = 1
        elif not miss:
            rank = 2
        elif by := next((c for c in near if not _has(text, c)), ''):
            rank = 3
        else:
            rank = 4 if r.get('site') else 5 if miss < n else 9
        if rank < 9:
            seen.update((r['url'], (r.get('source'), title)))
            out.append({**r, 'rank': rank, 'by': by})
    if any(r['rank'] < 5 for r in out):
        out = [r for r in out if r['rank'] < 5]
    return sorted(out, key=lambda r: (r['rank'], -r['when']))


def gather(feeds: list[dict], deeper: str = '', on_step=None) -> tuple[list[dict], list[str]]:
    """(articles de tous les flux, noms des flux qui ne répondent pas)."""
    rows, bad, done = [], [], 0
    with ThreadPoolExecutor(12) as pool:
        jobs = {pool.submit(fetch, f['url'], deeper): f for f in feeds}
        for j in as_completed(jobs):
            f, done = jobs[j], done + 1
            try:
                rows += [{**r, 'source': f['name']} for r in j.result()]
            except Exception:       # flux fermé, abîmé ou injoignable : les autres continuent
                bad.append(f['name'])
            if on_step:
                on_step(done, len(feeds))
    return rows, sorted(bad)


def excerpt(text: str, terms: list[str], size: int = 230) -> str:
    """Passage du résumé autour du premier mot trouvé."""
    flat = fold(text)
    at = min((m.start() for t in terms for w in words(t) for m in [re.search(_pattern(w), flat)] if m), default=0) if len(flat) == len(text) else 0
    a = max(0, at - 70)
    if a:
        a = text.find(' ', a) + 1 or a
    cut = text[a:a + size]
    if a + size < len(text):
        cut = cut.rsplit(' ', 1)[0] + '…'
    return ('…' if a else '') + cut


# --- mots proches, donnés par l'IA ---------------------------------------------------------------------
def close_words(model, query: str, stop=None) -> list[str]:
    ask = ('Tu aides à chercher dans des titres de presse. Donne 8 mots ou courtes expressions (1 à 3 mots) qui désignent la même chose que la recherche : '
           'synonymes, sigle ou nom complet, et la traduction en français et en anglais. Reste précis : pas de mot général, pas de thème voisin. '
           'Réponds en JSON : {"mots": ["…"]}.')
    raw = ai.chat(model, [{'role': 'system', 'content': ask}, {'role': 'user', 'content': 'Recherche : ' + query[:200]}], SCHEMA, stop, None, 250)
    try:
        got = json.loads(raw)['mots']
    except (ValueError, KeyError, TypeError):
        return []
    out, mine = {}, words(query)
    for g in got if isinstance(got, list) else []:
        g = re.sub(r'\s+', ' ', str(g)).strip(' .,;:"«»')
        w = words(g)
        # Un seul des mots cherchés n'est pas un synonyme : il ramènerait n'importe quoi.
        if w and len(g) <= 40 and len(g.split()) <= 4 and not (set(w) <= set(mine)) and any(len(x) > 2 for x in w):
            out.setdefault(' '.join(w), g)
    return list(out.values())[:10]


# --- choix gardés ----------------------------------------------------------------------------------------
def _file(base) -> Path:
    return Path(base) / 'profiles' / 'default' / 'news_search.json'


def load(base) -> dict:
    """off : abonnements décochés ; on : sources du catalogue cochées sans abonnement ; ai ; deeper."""
    try:
        d = json.loads(_file(base).read_text('utf-8'))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    urls = lambda k: [str(u) for u in d.get(k) or []] if isinstance(d.get(k), list) else []  # noqa: E731
    return {'off': urls('off'), 'on': urls('on'), 'ai': bool(d.get('ai')), 'deeper': bool(d.get('deeper'))}


def save(base, d: dict) -> None:
    p = _file(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(p)
