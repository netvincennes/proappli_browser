"""Télévision en direct (pb://tv) : chaînes publiques par pays, programme TV, flux ajoutés par l'utilisateur.

Repris de la télécommande de projecteur ProAppli (tv.py). Les listes viennent d'iptv-org (chaînes diffusées librement) ;
un flux n'est gardé que s'il répond vraiment."""
from __future__ import annotations

import gzip
import hashlib
import io
import ipaddress
import json
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from core.userfiles import write_json

AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15'
from core.iptv_hidden import HIDDEN, MINOR  # noqa: E402

COUNTRY = 'https://iptv-org.github.io/iptv/countries/{cc}.m3u'
# Pays proposés : Europe, États-Unis, Israël et Philippines.
SHOWN = set('''AL AD AT BA BE BG BY CH CY CZ DE DK EE ES FI FR GR HR HU IE IS IT LI LT LU LV MC MD ME MK 
    MT NL NO PL PT RO RS RU SE SI SK SM UA UK VA XK IL PH US'''.split())
COUNTRIES = 'https://iptv-org.github.io/api/countries.json'
EXTRA = {'FR': 'https://tvradiozap.eu/index.php/d/tvrztv.m3u'}     # complète seulement les chaînes du programme
GUIDE_FR = 'https://xmltvfr.fr/xmltv/xmltv_tnt.zip'
GUIDE = 'https://iptv-epg.org/files/epg-{cc}.xml.gz'
PAID = {'CanalPlus.fr', 'CanalPlusSport.fr', 'CanalPlusCinema.fr', 'PlanetePlus.fr', 'ParisPremiere.fr'}
ALIAS = {  # anciens identifiants du programme -> noms actuels
    'NT1.fr': ['TFX'], 'LaChaineParlementaire.fr': ['LCP', 'LCP Assemblée nationale'], 'Numero23.fr': ['RMC Story'],
    'LEquipe21.fr': ["L'Équipe", "La chaîne L'Équipe"], 'FranceInfo.fr': ['franceinfo'], 'NOVO19.fr': ['Novo19'],
    'T18.fr': ['T18'], 'CStar.fr': ['CStar'], 'Cherie25.fr': ['Chérie 25'],
}
_ORG = 'https://iptv-org.github.io/iptv/'
# Listes proposées avec les pays : (code, français, anglais, adresse).
PACKS = [
    ('Langues', 'Languages', [(c, fr, en, f'{_ORG}languages/{c}.m3u') for c, fr, en in (
        ('fra', 'Français', 'French'), ('eng', 'Anglais', 'English'), ('spa', 'Espagnol', 'Spanish'),
        ('ita', 'Italien', 'Italian'), ('heb', 'Hébreu', 'Hebrew'), ('fil', 'Filipino', 'Filipino'))]),
    ('Thèmes', 'Topics', [(c, fr, en, f'{_ORG}categories/{c}.m3u') for c, fr, en in (
        ('news', 'Actualités', 'News'), ('documentary', 'Documentaires', 'Documentaries'),
        ('movies', 'Films', 'Movies'), ('series', 'Séries', 'Series'), ('kids', 'Enfants (kids)', 'Kids'), ('sports', 'Sport', 'Sports'))]),
    ('Monde', 'World', [
        ('free', 'Sélection Free-TV', 'Free-TV selection', 'https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8'),
        ('all', 'Toutes les chaînes de ces pays', 'All channels from these countries', _ORG + 'index.m3u')]),
]
LINKS = [  # (nom, adresse, français, anglais)
    ('Famelack', 'https://famelack.com/', 'parcourir des chaînes', 'browse channels'),
    ('m3u-ip.tv', 'https://m3u-ip.tv/browser/', 'parcourir des flux', 'browse streams'),
    ('Tunarr', 'https://tunarr.com/', 'créer ses propres chaînes avec Plex, Jellyfin ou Emby', 'make your own channels with Plex, Jellyfin or Emby'),
    ('ErsatzTV', 'https://ersatztv.org/', 'créer ses propres chaînes avec ses vidéos', 'make your own channels from your videos'),
]
KEEP = 6 * 3600
MAX_LIST = 25_000_000
MAX_CHANNELS = 2000


class TvError(Exception):
    pass


def key_of(name: str) -> str:
    """« France 2 HD (1080p) » -> « france2 »."""
    n = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    n = re.sub(r'\(.*?\)|\[.*?\]', '', n)
    n = re.sub(r'\b(hd|fhd|uhd|sd|4k|fr|france tv|tv)\b$', '', n.strip())
    return re.sub(r'[^a-z0-9]', '', n)


def web_url(url: str) -> bool:
    return bool(re.match(r'https?://[^\s/]', url or '', re.I)) and len(url) < 4000


def public_url(url: str) -> bool:
    """Adresse d'Internet : une liste publique ne doit pas faire appeler un appareil de la maison."""
    if not web_url(url):
        return False
    try:
        host = (urllib.parse.urlsplit(url).hostname or '').rstrip('.')
        if '.' not in host and ':' not in host or host.endswith(('.local', '.lan', '.home', '.internal')):
            return False
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return bool(re.search(r'[a-z]', host, re.I)) if host else False


def parse_m3u(text: str, trusted: bool = False) -> list[dict]:
    """Chaînes d'un fichier M3U. Les flux qui exigent un réglage spécial du lecteur sont laissés de côté."""
    out, info, special = [], None, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXTINF'):
            info, special = line, 'http-user-agent' in line or 'http-referrer' in line
        elif line.startswith(('#EXTVLCOPT', '#KODIPROP')):
            special = True
        elif line and not line.startswith('#') and info:
            attr = dict(re.findall(r'([\w-]+)="([^"]*)"', info))
            label = re.sub(r'^#EXTINF[^,]*(?:"[^"]*"[^",]*)*,', '', info).strip() or attr.get('tvg-name', '')
            tags = ' '.join(re.findall(r'\[(.*?)\]', label)).lower()
            name = re.sub(r'\s*(\[[^\]]*\]|\(\d{3,4}[pi]\))', '', label).strip()
            logo = attr.get('tvg-logo', '')
            if name and not special and (web_url(line) if trusted else public_url(line)):
                out.append({'name': name[:120], 'id': attr.get('tvg-id', '').split('@')[0], 'feed': attr.get('tvg-id', ''), 'group': attr.get('group-title', '')[:60],
                            'logo': logo if public_url(logo) else '', 'url': line, 'geo': 'geo-blocked' in tags})
            info = None
    return out


def spoken(e: dict) -> bool:
    """Langue d'Europe, hébreu, langue des Philippines, ou langue inconnue."""
    return e['id'].lower() not in HIDDEN and e['feed'].lower() not in HIDDEN


def shown(e: dict) -> bool:
    """Chaîne d'un pays proposé, d'après son identifiant (« Arte.fr »), et d'une langue principale. Sans pays connu : non."""
    return '.' in e['id'] and e['id'].rsplit('.', 1)[1].upper() in SHOWN and spoken(e) and not MINOR & {e['id'].lower(), e['feed'].lower()}


def _weak(url: str) -> bool:
    """Lien à clé temporaire ou serveur de particulier : essayé en dernier."""
    host = urllib.parse.urlsplit(url).hostname or ''
    return bool(re.fullmatch(r'[\d.]+', host)) or host.endswith('githubusercontent.com') or 'pages-perso' in host


def merge(entries: list[dict]) -> list[dict]:
    """Une fiche par chaîne, avec tous ses flux, les plus sûrs d'abord."""
    by, out = {}, []
    for e in entries:
        k = (e['id'].lower() or key_of(e['name']) or e['url'])
        c = by.get(k)
        if c is None:
            c = by[k] = {'name': e['name'], 'id': e['id'], 'logo': e['logo'], 'group': e['group'], 'urls': [], 'geo': e['geo']}
            out.append(c)
        if e['url'] not in c['urls']:
            c['urls'].append(e['url'])
        c['logo'] = c['logo'] or e['logo']
    for c in out:
        c['urls'].sort(key=_weak)
    return out


def _open(url, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT}), timeout=timeout)


def alive(url: str) -> bool:
    """Suit la playlist jusqu'à un morceau de vidéo et vérifie qu'il arrive."""
    try:
        for _ in range(4):
            with _open(url, 8) as r:
                url, data, kind = r.geturl(), r.read(65536), (r.headers.get('Content-Type') or '').lower()
            text = data.decode('utf-8', 'replace')
            if '#EXTM3U' not in text[:200]:
                return kind.startswith('video/') or data[:1] == b'G' and data[188:189] == b'G'
            lines = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith('#')]
            if not lines:
                return False
            if '#EXT-X-KEY' in text and 'METHOD=SAMPLE-AES' in text:
                return False                    # chaîne protégée
            if '#EXT-X-STREAM-INF' in text:
                url = urllib.parse.urljoin(url, lines[0])
                continue
            with _open(urllib.parse.urljoin(url, lines[-1]), 10) as r:
                return len(r.read(20000)) > 10000
    except Exception:                           # réseau, adresse ou réponse invalide : flux inutilisable
        pass
    return False


def search(chans: list[dict], words: str) -> list[dict]:
    """Chaînes dont le nom, le thème ou une émission contient tous les mots, sans tenir compte des accents."""
    def plain(t):
        return ''.join(c for c in unicodedata.normalize('NFD', t.lower()) if not unicodedata.combining(c))
    want = plain(words).split()
    return [c for c in chans if all(w in t for t in [plain(' '.join([c['name'], c.get('group') or ''] + [str(s[2]) for s in c.get('shows') or []]))] for w in want)]


def final_url(url: str) -> str:
    """Adresse après redirections : certains sites refusent les lecteurs, pas les navigateurs."""
    try:
        with _open(url, 8) as r:
            return r.geturl()
    except Exception:
        return url


# --- programme ---------------------------------------------------------------------------------------
class _Limited(io.RawIOBase):
    """Lecture limitée : un fichier compressé piégé ne remplit pas la mémoire."""

    def __init__(self, f, limit=600_000_000):
        self.f, self.left = f, limit

    def readable(self):
        return True

    def read(self, n=-1):
        d = self.f.read(n if 0 < n < 1 << 20 else 1 << 16)
        self.left -= len(d)
        if self.left < 0:
            raise TvError('programme trop gros')
        return d


def read_guide(path: Path, only: set | None = None) -> dict:
    """{identifiant: {'name', 'logo', 'shows': [[début, fin, titre, genre], …]}} pour les 36 heures à venir."""
    raw = open(path, 'rb')
    try:
        head = raw.read(4)
        raw.seek(0)
        if head[:2] == b'PK':
            z = zipfile.ZipFile(raw)
            f = z.open(next(n for n in z.namelist() if n.endswith('.xml')))
        else:
            f = gzip.GzipFile(fileobj=raw) if head[:2] == b'\x1f\x8b' else raw
        now, out, n = time.time(), {}, 0
        root = None

        def stamp(s):
            s = (s or '').strip()
            return datetime.strptime(s if ' ' in s else s + ' +0000', '%Y%m%d%H%M%S %z').timestamp()
        for ev, el in ET.iterparse(_Limited(f), events=('start', 'end')):
            if ev == 'start':
                root = el if root is None else root
                continue
            if el.tag not in ('channel', 'programme'):
                continue
            n += 1
            if n % 300 == 0:
                time.sleep(0.002)               # laisser l'interface répondre
            cid = el.get('id') or el.get('channel') or ''
            if only is None or cid.lower() in only:
                if el.tag == 'channel':
                    icon = el.find('icon')
                    logo = icon.get('src') or '' if icon is not None else ''
                    out[cid] = {'name': el.findtext('display-name') or cid, 'logo': logo if public_url(logo) else '', 'shows': []}
                elif cid in out:
                    try:
                        a, b = stamp(el.get('start')), stamp(el.get('stop'))
                    except ValueError:
                        a = b = 0
                    if b > now - 3600 and a < now + 36 * 3600:
                        out[cid]['shows'].append([int(a), int(b), (el.findtext('title') or '')[:200], (el.findtext('category') or '')[:60]])
            root.clear()
        for c in out.values():
            c['shows'].sort()
        return out
    finally:
        raw.close()


def at(shows, moment):
    """(émission en cours, émission suivante)."""
    for i, p in enumerate(shows):
        if p[0] <= moment < p[1]:
            return p, (shows[i + 1] if i + 1 < len(shows) else None)
        if p[0] > moment:
            return None, p
    return None, None


def tonight(shows, now: float | None = None):
    """Émission principale de la soirée : la première d'au moins 40 minutes entre 20 h 45 et 22 h, sinon celle de 21 h 05."""
    d = datetime.fromtimestamp(now or time.time()).astimezone()
    if d.hour < 4:
        d -= timedelta(days=1)
    a, b = d.replace(hour=20, minute=45, second=0).timestamp(), d.replace(hour=22, minute=0, second=0).timestamp()
    for i, p in enumerate(shows):
        if a <= p[0] <= b and p[1] - p[0] >= 2400:
            return p, (shows[i + 1] if i + 1 < len(shows) else None)
    return at(shows, d.replace(hour=21, minute=5, second=0).timestamp())


# --- chaînes, vérification et choix de l'utilisateur ----------------------------------------------------
class Tv:
    def __init__(self, base_dir):
        profile = Path(base_dir) / 'profiles' / 'default'
        self.cache = profile / 'tv'
        self.path = profile / 'tv.json'         # mes chaînes, mes listes, favoris : jamais publié
        self.lock = threading.Lock()
        try:
            d = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            d = {}
        self.mine = [c for c in d.get('mine') or [] if web_url(c.get('url', ''))]
        self.lists = [x for x in d.get('lists') or [] if web_url(x.get('url', ''))]
        self.favs = [c for c in d.get('favs') or [] if c.get('name')]
        self.country = str(d.get('country') or 'FR')[:12]
        if self.country not in SHOWN:
            self.country = 'FR'
        try:
            self.checked = json.loads((self.cache / 'verifies.json').read_text())
        except (OSError, ValueError):
            self.checked = {}

    def save(self):
        write_json(self.path, {'country': self.country, 'mine': self.mine, 'lists': self.lists, 'favs': self.favs})

    def _fetch(self, url: str, keep: int = KEEP, limit: int = MAX_LIST) -> Path:
        self.cache.mkdir(parents=True, exist_ok=True)
        p = self.cache / hashlib.sha256(url.encode()).hexdigest()[:24]
        if p.exists() and time.time() - p.stat().st_mtime < keep:
            return p
        try:
            with _open(url, 40) as r:
                data = r.read(limit + 1)
            if len(data) > limit:
                raise TvError('Cette liste est trop grosse.')
            tmp = p.with_suffix('.tmp')
            tmp.write_bytes(data)
            tmp.replace(p)
        except (OSError, ValueError) as e:
            if not p.exists():                  # sinon : l'ancienne copie sert encore
                raise TvError('Liste inaccessible : ' + str(e)[:120]) from e
        return p

    def countries(self) -> list[dict]:
        try:
            rows = json.loads(self._fetch(COUNTRIES, 30 * 86400).read_text(encoding='utf-8'))
            return [{'code': c['code'], 'name': c['name'], 'flag': c.get('flag', '')} for c in rows if c['code'] in SHOWN]
        except (TvError, OSError, ValueError, KeyError):
            return [{'code': 'FR', 'name': 'France', 'flag': '🇫🇷'}]

    def channels(self, src: str, guide: bool = False) -> list[dict]:
        """src : « FR »…, « mine », « favs » ou « l:<liste> ». guide : charger aussi le programme des autres pays."""
        if src == 'mine':
            return self._keys([{'name': c['name'], 'id': '', 'logo': '', 'group': '', 'urls': [c['url']], 'geo': False} for c in self.mine])
        if src == 'favs':
            return self._keys([dict(c, urls=list(c.get('urls') or [])) for c in self.favs])
        if src.startswith('l:'):
            row = next((x for x in self.lists if x['id'] == src[2:]), None)
            if row is None:
                raise TvError('Liste inconnue.')
            text = self._fetch(row['url']).read_text(encoding='utf-8', errors='replace')
            return self._keys(merge(parse_m3u(text, True))[:MAX_CHANNELS])
        if src.startswith('w:'):
            url = next((x[3] for _f, _e, rows in PACKS for x in rows if x[0] == src[2:]), None)
            if url is None:
                raise TvError('Liste inconnue.')
            return self._keys(merge([e for e in parse_m3u(self._fetch(url).read_text(encoding='utf-8', errors='replace')) if shown(e)]))
        if not re.fullmatch('[A-Z]{2}', src):
            raise TvError('Pays inconnu.')
        entries = [e for e in parse_m3u(self._fetch(COUNTRY.format(cc=src.lower())).read_text(encoding='utf-8', errors='replace')) if spoken(e)]
        if src != 'FR':
            chans = merge(entries)
            if guide:
                shows = read_guide(self._fetch(GUIDE.format(cc=src.lower()), 20 * 3600, 80_000_000), {c['id'].lower() for c in chans if c['id']})
                low = {k.lower(): v for k, v in shows.items()}
                for c in chans:
                    g = low.get(c['id'].lower())
                    if g:
                        c['shows'], c['logo'] = g['shows'], c['logo'] or g['logo']
                chans.sort(key=lambda c: not c.get('shows'))
            return self._keys(chans)
        try:
            tnt = read_guide(self._fetch(GUIDE_FR))
        except (TvError, OSError, ValueError, ET.ParseError, zipfile.BadZipFile, StopIteration) as e:
            print('tv guide:', e)
            tnt = {}
        try:
            extra = parse_m3u(self._fetch(EXTRA['FR']).read_text(encoding='utf-8', errors='replace'))
        except (TvError, OSError):
            extra = []
        out, used = [], set()
        for gid, g in tnt.items():
            if gid in PAID:
                continue
            names = {key_of(g['name']), key_of(gid.split('.')[0])} | {key_of(n) for n in ALIAS.get(gid, [])}
            ids = {gid.lower()} | {key_of(n) + '.fr' for n in ALIAS.get(gid, [])}
            found = [e for e in entries + extra if e['id'].lower() in ids or key_of(e['name']) in names]
            urls = sorted(dict.fromkeys(e['url'] for e in found), key=_weak)
            used |= set(urls)
            out.append({'name': g['name'], 'id': gid, 'logo': g['logo'] or next((e['logo'] for e in found if e['logo']), ''), 'group': 'TNT',
                        'urls': urls, 'geo': bool(found) and all(e['geo'] for e in found), 'shows': g['shows']})
        return self._keys(out + merge([e for e in entries if e['url'] not in used]))

    @staticmethod
    def _keys(chans):
        for c in chans:
            c['key'] = hashlib.sha256((c['id'].lower() or c['name'] + '|' + (c['urls'][0] if c['urls'] else '')).encode()).hexdigest()[:12]
        return chans

    def state(self, c) -> bool | None:
        """True : un flux marche ; False : aucun ; None : pas encore vérifié."""
        now, unknown = time.time(), False
        for u in c['urls']:
            t, ok = self.checked.get(u, (0, None))
            if now - t > KEEP:
                unknown = True
            elif ok:
                return True
        return None if unknown else False

    def best(self, c) -> list[str]:
        """Flux à essayer, les vérifiés d'abord, sans ceux qui viennent d'échouer."""
        good = [u for u in c['urls'] if self.checked.get(u, (0, None))[1]]
        return good + [u for u in c['urls'] if u not in good and self.state(dict(c, urls=[u])) is None]

    def fail(self, url: str):
        self.checked[url] = [time.time(), False]

    def check(self, chans, on_result, stop: threading.Event) -> None:
        """Vérifie chaque chaîne jusqu'au premier flux qui répond ; on_result(chaîne, bool)."""
        todo = [c for c in chans if self.state(c) is None][:600]

        def one(c):
            for u in c['urls'][:6]:
                if stop.is_set():
                    return
                t, ok = self.checked.get(u, (0, None))
                if time.time() - t > KEEP:
                    ok = alive(u)
                    self.checked[u] = [time.time(), ok]
                if ok:
                    break
            if not stop.is_set():
                on_result(c, bool(self.state(c)))
        with ThreadPoolExecutor(16) as ex:
            list(ex.map(one, todo))
        with self.lock:
            old = time.time() - KEEP
            write_json(self.cache / 'verifies.json', {u: v for u, v in list(self.checked.items()) if v[0] > old})

    def add(self, name: str, url: str) -> tuple[str, int]:
        """Ajoute une chaîne ou une liste entière. (où la voir, nombre de chaînes)"""
        url, name = url.strip(), re.sub(r'\s+', ' ', name).strip()[:80]
        if not web_url(url):
            raise TvError('L’adresse doit commencer par http:// ou https://.')
        try:
            with _open(url, 20) as r:
                data, kind = r.read(300_000), (r.headers.get('Content-Type') or '').lower()
        except (OSError, ValueError) as e:
            raise TvError('Cette adresse ne répond pas : ' + str(e)[:120]) from e
        text = data.decode('utf-8', 'replace')
        host = urllib.parse.urlsplit(url).hostname or url
        if '#EXTINF' in text and '#EXT-X-TARGETDURATION' not in text:
            n = len(merge(parse_m3u(text[:text.rfind('\n')] if len(data) >= 300_000 else text, True)))
            if not n:
                raise TvError('Cette liste ne contient aucune chaîne lisible.')
            row = next((x for x in self.lists if x['url'] == url), None)
            if row is None:
                row = {'id': hashlib.sha256(url.encode()).hexdigest()[:10], 'name': name or host, 'url': url}
                self.lists.append(row)
            row['name'] = name or row['name']
            self.save()
            return 'l:' + row['id'], n
        if '#EXTM3U' not in text[:200] and not kind.startswith('video/') and data[:1] != b'G':
            raise TvError('Ce n’est ni un flux de télévision ni une liste M3U.')
        if not any(c['url'] == url for c in self.mine):
            self.mine.append({'name': name or host, 'url': url})
            self.save()
        return 'mine', 1

    def toggle_fav(self, c) -> bool:
        k = c['key']
        old = next((x for x in self.favs if x['key'] == k), None)
        if old:
            self.favs.remove(old)
        else:
            self.favs.append({x: c.get(x) for x in ('key', 'name', 'id', 'logo', 'group', 'urls', 'geo')})
        self.save()
        return old is None
