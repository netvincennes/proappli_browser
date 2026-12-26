"""Recherche d'images libres sur le web (Openverse), sans compte ni clé."""
from __future__ import annotations

import html
import json
import re
import urllib.request
from urllib.parse import urlencode

UA = 'PrivateBrowser/0.1'
API = 'https://api.openverse.org/v1/images/'
PER_PAGE = 20                       # maximum accepté sans compte
MAX_BYTES = 40 * 1024 * 1024
# Autres moteurs, ouverts comme des sites ordinaires.
ENGINES = (('DuckDuckGo', 'https://duckduckgo.com/?ia=images&iax=images&q={q}'), ('Google Images', 'https://www.google.com/search?udm=2&q={q}'),
           ('Bing', 'https://www.bing.com/images/search?q={q}'), ('Wikimedia Commons', 'https://commons.wikimedia.org/w/index.php?title=Special:MediaSearch&type=image&search={q}'),
           ('Pixabay', 'https://pixabay.com/images/search/{q}/'), ('Pexels', 'https://www.pexels.com/search/{q}/'))


class WebImageError(Exception):
    pass


def _get(url: str, limit: int, timeout: int) -> bytes:
    if not url.startswith('https://'):
        raise WebImageError('Adresse refusée.')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=timeout) as r:
        if not r.geturl().startswith('https://'):
            raise WebImageError('Adresse refusée.')
        data = r.read(limit + 1)
    if len(data) > limit:
        raise WebImageError('Image trop grosse.')
    return data


def _line(v, size: int) -> str:
    return re.sub(r'\s+', ' ', html.unescape(str(v or ''))).strip()[:size]


def _https(v) -> str:
    v = re.sub(r'^http://', 'https://', str(v or ''))
    return v if re.match(r'https://[^\s"\'<>]+$', v) else ''


def licence(x: dict) -> str:
    code, ver = str(x.get('license') or ''), str(x.get('license_version') or '')
    if code in ('pdm', 'cc0'):
        return {'pdm': 'domaine public', 'cc0': 'CC0'}[code]
    return ' '.join(filter(None, ['CC', code.upper(), ver])) if code else ''


def parse(data: dict) -> list[dict]:
    out = []
    for x in data.get('results') or []:
        url, thumb = _https(x.get('url')), _https(x.get('thumbnail'))
        if not url or not thumb.startswith(API) or x.get('mature'):
            continue
        out.append({'title': _line(x.get('title'), 100) or 'Image', 'by': _line(x.get('creator'), 80), 'licence': licence(x), 'url': url, 'thumb': thumb,
                    'page': _https(x.get('foreign_landing_url')), 'w': int(x.get('width') or 0), 'h': int(x.get('height') or 0)})
    return out


def search(q: str, page: int = 1) -> tuple[list[dict], bool]:
    """(images, il y en a d'autres)"""
    d = json.loads(_get(API + '?' + urlencode({'q': q[:200], 'page_size': PER_PAGE, 'page': page}), 4 * 1024 * 1024, 20))
    return parse(d), page < int(d.get('page_count') or 0)


def kind(data: bytes) -> str:
    """Extension d'après le contenu ; vide si ce n'est pas une image courante."""
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return '.gif'
    return '.webp' if data[:4] == b'RIFF' and data[8:12] == b'WEBP' else ''


def download(r: dict) -> tuple[bytes, str]:
    data = _get(r['url'], MAX_BYTES, 40)
    ext = kind(data)
    if not ext:
        raise WebImageError('Ce site n’a pas renvoyé une image.')
    return data, ext


def credit(r: dict) -> str:
    return ' — '.join(filter(None, [r['by'], r['licence'], r['page']]))
