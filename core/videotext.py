"""Texte d'une vidéo (sous-titres) pour les projets : YouTube, Odysee, CrowdBunker, PeerTube, Dailymotion, Vimeo, Rumble…

Pour YouTube, des sites alternatifs (Piped, Invidious) sont essayés d'abord, YouTube seulement s'ils ne répondent pas.
Aucun compte, aucun cookie. La vidéo elle-même n'est pas téléchargée."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

UA = 'Mozilla/5.0'
PIPED = ['https://api.piped.private.coffee', 'https://pipedapi.kavin.rocks', 'https://pipedapi.adminforge.de']
INVIDIOUS = ['https://yt.chocolatemoo53.com', 'https://inv.nadeko.net', 'https://invidious.nerdvpn.de', 'https://yewtu.be']
HOSTS = ('youtube.com', 'youtu.be', 'youtube-nocookie.com', 'odysee.com', 'crowdbunker.com', 'dailymotion.com', 'dai.ly', 'vimeo.com', 'rumble.com',
         'bitchute.com', 'tiktok.com', 'twitch.tv', 'arte.tv', 'france.tv', 'ted.com')
_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or '').lower().removeprefix('www.').removeprefix('m.')


def youtube_id(url: str) -> str:
    """Identifiant YouTube, y compris depuis une page Piped ou Invidious."""
    u, h = urlsplit(url), _host(url)
    known = h.endswith(('youtube.com', 'youtube-nocookie.com')) or 'piped' in h or h in {_host(x) for x in INVIDIOUS} or 'invidious' in h
    vid = ''
    if h == 'youtu.be':
        vid = u.path.strip('/').split('/')[0]
    elif known:
        m = re.match(r'/(?:shorts|embed|live|v)/([\w-]{11})', u.path)
        vid = m[1] if m else (parse_qs(u.query).get('v') or [''])[0]
    return vid if re.fullmatch(r'[\w-]{11}', vid) else ''


def is_video(url: str) -> bool:
    """Page d'une vidéo (et non l'accueil d'un site de vidéos)."""
    u, h = urlsplit(url), _host(url)
    if u.scheme not in ('http', 'https'):
        return False
    if youtube_id(url):
        return True
    if re.match(r'/(w|videos/watch)/[\w-]{10,}', u.path):       # PeerTube, sur n'importe quel serveur
        return True
    if h == 'odysee.com':
        return ':' in u.path and u.path.strip('/').count('/') >= 1 or bool(re.match(r'/[^@$/][^/]*:', u.path))
    if h == 'crowdbunker.com':
        return u.path.startswith('/v/')
    return any(h == x or h.endswith('.' + x) for x in HOSTS[5:]) and len(u.path.strip('/')) > 3


def _get(url: str, timeout: float = 12, limit: int = 8_000_000) -> bytes:
    if not url.startswith('https://'):
        raise ValueError('adresse refusée')
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=timeout) as r:
        return r.read(limit)


def _clock(s: float) -> str:
    s = int(s)
    return (f'{s // 3600}:' if s >= 3600 else '') + f'{s // 60 % 60:02d}:{s % 60:02d}'


def _secs(t: str) -> float:
    n = 0.0
    for p in t.replace(',', '.').split(':'):
        n = n * 60 + float(p)
    return n


def cues(text: str) -> list[tuple[float, str]]:
    """(début en secondes, texte) d'un fichier VTT, SRT ou TTML, sans les répétitions des sous-titres automatiques."""
    rows = []
    if '<tt' in text[:600] or '<timedtext' in text[:600] or '<transcript' in text[:300]:
        for m in re.finditer(r'(?s)<(?:p|text)\b([^>]*)>(.*?)</(?:p|text)>', text):
            b = re.search(r'\b(?:begin|start|t)="([\d:.,]+)', m[1])
            if b:
                t = _secs(b[1]) / (1000 if re.search(r'\bt="\d+"', m[1]) else 1)
                rows.append((t, re.sub(r'<br\s*/?>', ' ', m[2])))
    else:
        for block in re.split(r'\r?\n\s*\r?\n', text):
            m = re.search(r'(?m)^\s*((?:\d+:)?\d\d:\d\d[.,]\d+)\s*-->.*$', block)
            if m:
                rows += [(_secs(m[1]), ln) for ln in block[m.end():].splitlines()]
    out, recent = [], []
    for t, raw in rows:
        line = re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', unescape(raw)))).strip()
        if line and line not in recent:
            out.append((t, line))
            recent = (recent + [line])[-3:]
    return out


def markdown(rows: list[tuple[float, str]]) -> str:
    """Paragraphes d'environ une minute, chacun précédé de son moment dans la vidéo."""
    out, start, cur = [], 0.0, []
    for t, line in rows:
        if cur and (t - start > 75 or (t - start > 40 and cur[-1][-1:] in '.!?…')):
            out.append(f'**{_clock(start)}** ' + ' '.join(cur))
            cur = []
        if not cur:
            start = t
        cur.append(line)
    if cur:
        out.append(f'**{_clock(start)}** ' + ' '.join(cur))
    return '\n\n'.join(out)


def document(d: dict, title: str, url: str, plain: bool = False) -> str:
    """Transcription à enregistrer : Markdown, ou texte simple."""
    text = markdown(d['text'])
    if plain:
        return '\n'.join(x for x in (title, d.get('author') or '', url) if x) + '\n\n' + text.replace('**', '') + '\n'
    from core import tomd
    return tomd.front(title=title, source=url, auteur=d.get('author'), sous_titres=d.get('via')) + f'# {title}\n\n{text}\n'


def _pick(rows: list[dict], lang: str) -> dict | None:
    """Sous-titres écrits à la main d'abord, dans la langue demandée si possible. rows : code, auto, url."""
    def rank(r):
        same = r['code'].split('-')[0].lower() == lang
        return (not same or r['auto'], r['auto'], not same)
    return min(rows, key=rank) if rows else None


def _piped(base: str, vid: str, lang: str) -> dict | None:
    d = json.loads(_get(f'{base}/streams/{vid}', 9))
    row = _pick([{'code': s.get('code') or '', 'auto': bool(s.get('autoGenerated')), 'url': s.get('url') or ''} for s in d.get('subtitles') or []], lang)
    if not row:
        return None
    text = cues(_get(row['url'], 10).decode('utf-8', 'replace'))
    from core import tomd
    return {'title': d.get('title'), 'author': d.get('uploader'), 'text': text, 'about': tomd.html(d.get('description') or ''), 'via': _host(base)} if text else None


def _invidious(base: str, vid: str, lang: str) -> dict | None:
    rows = json.loads(_get(f'{base}/api/v1/captions/{vid}', 9))['captions']
    row = _pick([{'code': s.get('languageCode') or s.get('language_code') or '', 'auto': 'auto' in (s.get('label') or ''), 'url': s['url']} for s in rows], lang)
    if not row:
        return None
    text = cues(_get(urljoin(base, quote(row['url'], safe='/?=&%:')), 10).decode('utf-8', 'replace'))
    return {'title': '', 'author': '', 'text': text, 'about': '', 'via': _host(base)} if text else None


def _crowdbunker(url: str, lang: str) -> dict:
    uid = urlsplit(url).path.split('/')[2]
    v = json.loads(_get(f'https://api.crowdbunker.com/post/{quote(uid)}/details', 12)).get('video') or {}
    row = _pick([{'code': str(c.get('languageCode') or c.get('language') or ''), 'auto': bool(c.get('isAuto') or c.get('autoGenerated')),
                  'url': str(c.get('contentUrl') or c.get('url') or '')} for c in v.get('captions') or []], lang)
    text = cues(_get(row['url']).decode('utf-8', 'replace')) if row and row['url'] else []
    return {'title': v.get('title'), 'author': '', 'text': text, 'about': str(v.get('description') or ''), 'via': 'crowdbunker.com'}


def _odysee(url: str) -> dict:
    """Titre et description : Odysee ne publie pas de sous-titres par son interface publique."""
    lbry = 'lbry://' + unquote(urlsplit(url).path).strip('/').replace(':', '#')
    ask = urllib.request.Request('https://api.na-backend.odysee.com/api/v1/proxy?m=resolve', json.dumps({'method': 'resolve', 'params': {'urls': [lbry]}}).encode(),
                                 {'Content-Type': 'application/json', 'User-Agent': UA})
    with urllib.request.urlopen(ask, timeout=15) as r:
        c = json.loads(r.read(4_000_000))['result'][lbry]
    v = c['value']
    return {'title': v.get('title') or c.get('name'), 'author': ((c.get('signing_channel') or {}).get('value') or {}).get('title') or '', 'text': [], 'about': str(v.get('description') or ''), 'via': 'odysee.com'}


def _peertube(url: str, lang: str) -> dict:
    u = urlsplit(url)
    base, vid = f'https://{u.netloc}', re.match(r'/(?:w|videos/watch)/([\w-]+)', u.path)[1]
    v = json.loads(_get(f'{base}/api/v1/videos/{vid}'))
    rows = json.loads(_get(f'{base}/api/v1/videos/{vid}/captions')).get('data') or []
    row = _pick([{'code': c['language']['id'], 'auto': bool(c.get('automaticallyGenerated')), 'url': c.get('fileUrl') or urljoin(base, c.get('captionPath') or '')} for c in rows], lang)
    text = cues(_get(row['url']).decode('utf-8', 'replace')) if row else []
    return {'title': v.get('name'), 'author': (v.get('channel') or {}).get('displayName'), 'text': text, 'about': str(v.get('description') or ''), 'via': u.netloc}


def ytdlp() -> str:
    home = Path.home() / '.local/bin/yt-dlp'
    return str(home) if home.is_file() else shutil.which('yt-dlp') or ''


def _run(args: list[str], timeout: int) -> str:
    r = subprocess.run([ytdlp(), '--ignore-config', '--no-playlist', '--skip-download', '--no-warnings'] + args, capture_output=True, timeout=timeout, creationflags=_FLAGS)
    return r.stdout.decode('utf-8', 'replace')


def _direct(url: str, lang: str) -> dict:
    d = json.loads(_run(['-J', '--', url], 60) or '{}')
    if not d:
        raise OSError('Ce site ne donne pas d’informations sur cette vidéo.')
    hand, auto = d.get('subtitles') or {}, d.get('automatic_captions') or {}
    orig = (d.get('language') or '').split('-')[0].lower()
    rows = [{'code': c, 'auto': False, 'url': ''} for c in hand if c != 'live_chat']
    # Automatiques : la langue parlée ; les traductions automatiques ne servent pas.
    rows += [{'code': c, 'auto': True, 'url': ''} for c in auto if c.endswith('-orig') or c.split('-')[0].lower() == orig or not orig and len(auto) < 4]
    row, text = _pick(rows, lang), []
    if row:
        with tempfile.TemporaryDirectory(prefix='pb-video-') as tmp:
            _run(['--write-auto-subs' if row['auto'] else '--write-subs', '--sub-langs', re.escape(row['code']), '--sub-format', 'vtt/srt/ttml/best', '-o', str(Path(tmp, 'v')), '--', url], 90)
            f = next((x for x in Path(tmp).iterdir() if x.suffix in ('.vtt', '.srt', '.ttml')), None)
            text = cues(f.read_text('utf-8', 'replace')) if f else []
    return {'title': d.get('title'), 'author': d.get('uploader') or d.get('channel'), 'text': text, 'about': str(d.get('description') or ''), 'via': _host(url)}


def fetch(url: str, lang: str = 'fr') -> dict:
    """{title, author, text: [(secondes, ligne)], about, via}. text est vide si la vidéo n'a pas de sous-titres."""
    vid, best, err = youtube_id(url), None, None
    if vid:
        pool = ThreadPoolExecutor(8)
        jobs = [pool.submit(_piped, b, vid, lang) for b in PIPED] + [pool.submit(_invidious, b, vid, lang) for b in INVIDIOUS]
        try:
            for j in as_completed(jobs, timeout=22):
                try:
                    best = j.result() or best
                except Exception:
                    continue
                if best and best['title']:
                    break
        except TimeoutError:
            pass
        pool.shutdown(wait=False, cancel_futures=True)
        url = f'https://www.youtube.com/watch?v={vid}'
    try:
        if not best and _host(url) == 'crowdbunker.com':
            best = _crowdbunker(url, lang)
        elif not best and _host(url) == 'odysee.com':
            return _odysee(url)
        elif not best and re.match(r'/(w|videos/watch)/', urlsplit(url).path):
            best = _peertube(url, lang)
    except Exception as e:
        err = e
    if (not best or not best['text']) and ytdlp():
        try:
            best = _direct(url, lang)
        except Exception as e:
            err = e
    if not best:
        print('video text:', repr(err))
        raise OSError('Cette vidéo n’a pas donné son texte. Réessayez plus tard.')
    return best
