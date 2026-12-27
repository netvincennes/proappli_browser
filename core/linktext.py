"""Adresse d'un lien survolé, montrée avant le clic. Le site est toujours visible en entier : c'est lui qui compte."""
from __future__ import annotations

import re
from urllib.parse import quote, urlsplit

ACTION = 'pb://action/'
MOST = 110
# Caractères invisibles ou qui inversent le sens de lecture : ils permettraient de déguiser une adresse.
_TRICKS = re.compile('[\x00-\x20\x7f-\xa0\xad\u061c\u115f\u1160\u180e\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\u3164\ufeff\uffa0\ufff9-\uffff]')


def _cut(text: str, room: int) -> str:
    return text if len(text) <= room else text[:max(1, room - 1)] + '…'


def shown(url: str, lang: str = 'fr') -> tuple[str, str, str]:
    """(avant, site à mettre en valeur, après) ; trois chaînes vides s'il n'y a rien à montrer."""
    url = (url or '').strip()
    if not url or url.startswith(ACTION):           # bouton du navigateur : son adresse contient un jeton secret
        return '', '', ''
    url = _TRICKS.sub(lambda m: quote(m[0]), url[:4000])
    scheme = url.split(':', 1)[0].lower()
    if scheme == 'javascript':
        return ('Action de la page (script)' if lang != 'en' else 'Page action (script)'), '', ''
    if scheme not in ('http', 'https'):
        return _cut(url, MOST), '', ''
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or '', parts.port
    except ValueError:
        return _cut(url, MOST), '', ''
    if not host.isascii():                          # « аpple.com » avec un « а » russe devient « xn--pple-43d.com »
        try:
            host = host.encode('idna').decode()
        except UnicodeError:
            host = quote(host)
    if ':' in host:
        host = f'[{host}]'
    user = _cut(parts.netloc.rpartition('@')[0], 20) + '@' if '@' in parts.netloc else ''   # https://banque.fr@pirate.com va chez pirate.com
    before = f'{scheme}://{user}'
    after = (f':{port}' if port else '') + parts.path + ('?' + parts.query if parts.query else '') + ('#' + parts.fragment if parts.fragment else '')
    return before, host, _cut(after, max(12, MOST - len(before) - len(host))) if after not in ('', '/') else ''
