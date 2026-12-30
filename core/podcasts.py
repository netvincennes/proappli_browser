"""Podcasts : abonnements de l'utilisateur, épisodes d'un flux, recherche dans l'annuaire Apple Podcasts.
Rien ne part sur le réseau sans un clic ; les mots cherchés sont envoyés à Apple, sans compte ni identifiant."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit

from core import rss
from core.newssearch import _plain, _when

FRESH = 600             # un flux lu il y a moins de dix minutes n'est pas relu
MAX_BYTES = 10_000_000  # au-delà, seuls les premiers épisodes sont lus (les plus récents)
MAX_EPISODES = 300
AUDIO = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac', '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.wav': 'audio/wav', '.flac': 'audio/flac'}
_cache: dict = {}
_lock = threading.Lock()


class PodcastError(Exception):
    """code : net (pas de réponse), feed (pas un podcast), private (pas de flux public)."""


def ident(url: str) -> str:
    return hashlib.sha1((url or '').strip().encode('utf-8', 'ignore')).hexdigest()[:12]


def web(url: str) -> bool:
    try:
        return url.startswith(('http://', 'https://')) and bool(urlsplit(url).hostname)
    except ValueError:
        return False


# --- abonnements -----------------------------------------------------------------------------------
def path(base: Path) -> Path:
    return Path(base) / 'profiles' / 'default' / 'podcasts.json'


def _clean(rows) -> list[dict]:
    out, seen = [], set()
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        url = str(r.get('url') or '').strip()
        if web(url) and url not in seen:
            seen.add(url)
            out.append({'name': str(r.get('name') or '').strip()[:200] or url, 'by': str(r.get('by') or '').strip()[:200], 'url': url})
    return out


def load(base: Path) -> list[dict]:
    try:
        return _clean(json.loads(path(base).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return []


def save(base: Path, rows: list[dict]) -> None:
    p = path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(_clean(rows), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tmp.replace(p)


def add(base: Path, p: dict) -> bool:
    rows = load(base)
    if any(r['url'] == p['url'] for r in rows):
        return False
    save(base, rows + [p])
    return True


def remove(base: Path, url: str) -> None:
    save(base, [r for r in load(base) if r['url'] != url])


# --- épisodes --------------------------------------------------------------------------------------
# Compteurs d'écoute placés devant l'adresse du son : retirés, car ils pistent l'auditeur et sont souvent bloqués.
_COUNTERS = re.compile(r'^https?://(?:(?:(?:www|dts)\.)?podtrac\.com/(?:pts/)?redirect\.(?:mp3|mp4|mp|m4a|aac)|play\.podtrac\.com/[^/.]+|prefix\.up\.audio/s|(?:chrt\.fm|chtbl\.com|(?:tracking\.)?swap\.fm)/track/[^/]+|pdst\.fm/e|op3\.dev/e(?:,[^/]*)?|'
                       r'mgln\.ai/e/[^/]+|prfx\.byspotify\.com/e|(?:pscrb\.fm|verifi\.podscribe\.com)/rss/p|(?:claritaspod\.com/measure|clrtpod\.com/m)|arttrk\.com/p/[^/]+|pfx\.vpixl\.com/[^/]+)/(?=(?:https?://)?[a-z0-9.-]+\.[a-z]{2,}/)', re.I)


def direct(url: str) -> str:
    for _ in range(12):
        m = _COUNTERS.match(url)
        if not m:
            break
        rest = url[m.end():]
        url = rest if rest.lower().startswith(('http://', 'https://')) else 'https://' + rest
    return url


def _seconds(s: str) -> int:
    s = (s or '').strip()
    if not re.fullmatch(r'\d{1,6}(?:\.\d+)?|\d{1,3}(?::\d{1,2}){1,2}', s):
        return 0
    n = 0
    for part in s.split('.')[0].split(':'):
        n = n * 60 + int(part)
    return n


def parse(data: bytes) -> dict:
    """{name, by, episodes: [{title, url, type, when, seconds, text}]}, les plus récents d'abord."""
    if len(data) >= MAX_BYTES:          # flux coupé : refermé après son dernier épisode entier
        end = data.rfind(b'</item>')
        data = data[:end + 7] + b'</channel></rss>' if end > 0 else data
    root = rss.xml_root(data)
    name = lambda e: e.tag.rsplit('}', 1)[-1].lower() if isinstance(e.tag, str) else ''  # noqa: E731
    out = {'name': '', 'by': '', 'episodes': []}
    top = root.find('channel')
    for e in (top if top is not None else root):
        t = ''.join(e.itertext())
        if name(e) == 'title' and not out['name']:
            out['name'] = _plain(t, 200)
        elif name(e) == 'author' and not out['by']:
            out['by'] = _plain(t, 200)
    for e in root.iter():
        if name(e) not in ('item', 'entry'):
            continue
        got = {'title': '', 'url': '', 'type': '', 'when': 0.0, 'seconds': 0, 'text': ''}
        for c in e:
            n, t = name(c), ''.join(c.itertext()).strip()
            if n == 'title' and not got['title']:
                got['title'] = _plain(t, 300)
            elif n == 'enclosure' or (n == 'link' and c.get('rel') == 'enclosure'):
                u, kind = (c.get('url') or c.get('href') or '').strip(), (c.get('type') or '').lower().split(';')[0].strip()
                if got['url'] or not web(u):
                    continue
                known = AUDIO.get(Path(urlsplit(u).path).suffix.lower(), '')
                if kind.startswith('audio/') or known:
                    got['url'], got['type'] = direct(u), known or {'audio/mp3': 'audio/mpeg', 'audio/x-m4a': 'audio/mp4', 'audio/m4a': 'audio/mp4'}.get(kind, kind)
            elif n in ('description', 'summary', 'subtitle') and not got['text']:
                got['text'] = _plain(t[:4000], 300)
            elif n in ('pubdate', 'published', 'date') and not got['when']:
                got['when'] = _when(t)
            elif n == 'duration' and not got['seconds']:
                got['seconds'] = _seconds(t)
        if got['url']:
            got['title'] = got['title'] or out['name']
            out['episodes'].append(got)
    out['episodes'] = sorted(out['episodes'], key=lambda e: -e['when'])[:MAX_EPISODES]
    return out


def _get(url: str, limit: int = MAX_BYTES) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'PrivateBrowser/0.1'}), timeout=15) as r:
        return r.read(limit)


def fetch(url: str, again: bool = False) -> dict:
    with _lock:
        t, got = _cache.get(url, (0, None))
    if got is not None and not again and time.time() - t < FRESH:
        return got
    try:
        data = _get(url)
    except (OSError, ValueError) as e:
        raise PodcastError('net') from e
    try:
        got = parse(data)
    except (ET.ParseError, ValueError) as e:
        raise PodcastError('feed') from e
    if not got['episodes']:
        raise PodcastError('feed')
    with _lock:
        while len(_cache) >= 20:
            _cache.pop(next(iter(_cache)))
        _cache[url] = (time.time(), got)
    return got


# --- annuaire --------------------------------------------------------------------------------------
def _apple(where: str, args: dict) -> list[dict]:
    try:
        rows = json.loads(_get(f'https://itunes.apple.com/{where}?' + urlencode(args), 3_000_000)).get('results')
    except (OSError, ValueError, AttributeError) as e:
        raise PodcastError('net') from e
    return [r for r in rows if isinstance(r, dict) and r.get('collectionName')] if isinstance(rows, list) else []


def search(words: str, country: str = 'FR') -> tuple[list[dict], int]:
    """(podcasts trouvés, nombre de ceux qui n'ont pas de flux public)."""
    rows = _apple('search', {'term': words[:200], 'media': 'podcast', 'country': country, 'limit': 40})
    found = _clean([{'name': r['collectionName'], 'by': r.get('artistName'), 'url': r.get('feedUrl')} for r in rows])
    return found, sum(not r.get('feedUrl') for r in rows)


def resolve(address: str) -> dict:
    """Podcast d'une adresse donnée par l'utilisateur : flux, page Apple Podcasts, ou page d'un site qui annonce son flux."""
    url = re.sub(r'^(?:feed|itpc|podcast|pcast):(?://)?', '', (address or '').strip(), flags=re.I)
    if not re.match(r'https?://', url, re.I):
        url = 'https://' + url
    if not web(url):
        raise PodcastError('feed')
    parts = urlsplit(url)
    if parts.hostname in ('podcasts.apple.com', 'itunes.apple.com') and (m := re.search(r'/id(\d+)', parts.path)):
        rows = _apple('lookup', {'id': m.group(1), 'country': (re.match(r'/([a-z]{2})/', parts.path) or [0, 'fr'])[1]})
        if not rows:
            raise PodcastError('feed')
        if not web(str(rows[0].get('feedUrl') or '')):
            raise PodcastError('private')
        url = rows[0]['feedUrl']
    try:
        got = fetch(url)
    except PodcastError as e:
        if str(e) != 'feed':
            raise
        try:
            page = _get(url, 2_000_000).decode('utf-8', 'replace')
        except (OSError, ValueError):
            raise e from None
        for tag in re.findall(r'<link\b[^>]*>', page, re.I)[:80]:
            href = re.search(r'''href\s*=\s*["']([^"']+)''', tag, re.I)
            if href and re.search(r'application/(?:rss|atom)\+xml', tag, re.I):
                other = urljoin(url, href.group(1).replace('&amp;', '&').replace('&#038;', '&'))
                try:
                    got = fetch(other)
                except PodcastError:
                    continue
                url = other
                break
        else:
            raise e from None
    return {'name': got['name'] or parts.hostname or url, 'by': got['by'], 'url': url}
