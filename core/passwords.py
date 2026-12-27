"""Mots de passe enregistrés : coffre chiffré, import et export CSV (Firefox, Chrome, Bitwarden, KeePassXC).

Stockage (dans le profil, dossier lisible par l'utilisateur seul) :
  profiles/default/passwords.enc  : identifiants chiffrés en AES-256-GCM
  profiles/default/passwords.key  : clé aléatoire de 32 octets (droits 0600) ; sur Mac, cette clé est
                                    elle-même chiffrée par la clé du profil, gardée dans le Trousseau

Comme Firefox sans « mot de passe principal » : les mots de passe ne sont jamais écrits en clair sur
le disque, mais une personne qui copie tout le profil (clé comprise) peut les lire.

Aucune fonction de ce module n'utilise le réseau.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import secrets
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core import secret_box

# En-têtes exacts de l'export Firefox (about:logins → Exporter).
FIREFOX_HEADER = ['url', 'username', 'password', 'httpRealm', 'formActionOrigin', 'guid',
                  'timeCreated', 'timeLastUsed', 'timePasswordChanged']
CHROME_HEADER = ['name', 'url', 'username', 'password', 'note']


def origin_of(url: str) -> str:
    """https://www.exemple.fr/login?x → https://www.exemple.fr (port gardé s'il n'est pas standard)."""
    u = (url or '').strip()
    if not u:
        return ''
    if '://' not in u:
        u = 'https://' + u
    try:
        p = urlsplit(u)
        port = p.port
    except ValueError:
        return ''
    scheme = (p.scheme or '').lower()
    host = (p.hostname or '').lower()
    if scheme not in ('http', 'https') or not host:
        return ''
    if port and not ((scheme == 'https' and port == 443) or (scheme == 'http' and port == 80)):
        return f'{scheme}://{host}:{port}'
    return f'{scheme}://{host}'


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Login:
    origin: str
    username: str
    password: str
    form_action: str = ''
    realm: str = ''
    title: str = ''
    note: str = ''
    guid: str = field(default_factory=lambda: '{' + str(uuid.uuid4()) + '}')
    created: int = field(default_factory=_now_ms)
    last_used: int = 0
    changed: int = field(default_factory=_now_ms)

    @property
    def host(self) -> str:
        return urlsplit(self.origin).hostname or self.origin


@dataclass
class ImportResult:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    fmt: str = ''

    def summary_fr(self) -> str:
        parts = [f'{self.added} ajouté(s)', f'{self.updated} mis à jour', f'{self.unchanged} déjà présent(s)']
        if self.skipped:
            parts.append(f'{self.skipped} ligne(s) ignorée(s) (adresse ou mot de passe manquant)')
        return f'Import {self.fmt} : ' + ', '.join(parts) + '.'


class PasswordStore:
    def __init__(self, profile_dir: Path):
        self.dir = Path(profile_dir)
        self.path = self.dir / 'passwords.enc'
        self.key_path = self.dir / 'passwords.key'
        self.logins: list[Login] = []
        self.never_save: list[str] = []
        self.load()

    # --- chiffrement ---
    def _key(self, create: bool) -> bytes | None:
        try:
            raw = self.key_path.read_bytes()
            if secret_box.is_encrypted(raw.decode('ascii', 'replace')):
                # Trousseau fermé ou accès refusé : erreur, et surtout pas une nouvelle clé.
                return base64.b64decode(secret_box.decrypt(self.dir, raw.decode('ascii').strip(), 'passwords.key'))
            if len(raw) == 32:
                if sys.platform == 'darwin':
                    self._protect(raw)
                return raw
        except FileNotFoundError:
            pass
        if not create:
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        key = secrets.token_bytes(32)
        if sys.platform == 'darwin' and self._protect(key):
            return key
        fd = os.open(str(self.key_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as fh:
            fh.write(key)
        return key

    def _protect(self, key: bytes) -> bool:
        """Range la clé chiffrée par le Trousseau ; relue avant de remplacer le fichier."""
        text = base64.b64encode(key).decode()
        try:
            sealed = secret_box.encrypt(self.dir, text, 'passwords.key')
            if secret_box.decrypt(self.dir, sealed, 'passwords.key') != text:
                return False
            secret_box.write_private(self.key_path, sealed.encode('ascii'))
            return True
        except (secret_box.SecretError, OSError):
            return False

    def load(self) -> None:
        self.logins, self.never_save = [], []
        if not self.path.exists():
            return
        key = self._key(create=False)
        if key is None:
            raise RuntimeError('Clé des mots de passe introuvable (passwords.key).')
        blob = json.loads(self.path.read_text(encoding='ascii'))
        nonce = base64.b64decode(blob['nonce'])
        data = AESGCM(key).decrypt(nonce, base64.b64decode(blob['data']), b'private-browser-passwords-v1')
        obj = json.loads(data.decode('utf-8'))
        known = set(Login.__dataclass_fields__)
        self.logins = [Login(**{k: v for k, v in row.items() if k in known}) for row in obj.get('logins', [])]
        self.never_save = [o for o in obj.get('never_save', []) if isinstance(o, str)]

    def save(self) -> None:
        key = self._key(create=True)
        payload = json.dumps({'logins': [asdict(x) for x in self.logins], 'never_save': self.never_save},
                             ensure_ascii=False).encode('utf-8')
        nonce = secrets.token_bytes(12)
        ct = AESGCM(key).encrypt(nonce, payload, b'private-browser-passwords-v1')
        text = json.dumps({'v': 1, 'nonce': base64.b64encode(nonce).decode(),
                           'data': base64.b64encode(ct).decode()})
        tmp = self.path.with_suffix('.tmp')
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='ascii') as fh:
            fh.write(text)
        os.replace(tmp, self.path)

    # --- consultation ---
    def for_origin(self, url: str) -> list[Login]:
        o = origin_of(url)
        rows = [x for x in self.logins if x.origin == o]
        return sorted(rows, key=lambda x: -(x.last_used or x.changed))

    def get(self, guid: str) -> Login | None:
        return next((x for x in self.logins if x.guid == guid), None)

    def search(self, text: str = '') -> list[Login]:
        t = (text or '').strip().lower()
        rows = [x for x in self.logins if not t or t in x.origin.lower() or t in x.username.lower()
                or t in x.title.lower()]
        return sorted(rows, key=lambda x: (x.host.removeprefix('www.'), x.username.lower()))

    # --- modification ---
    def upsert(self, url: str, username: str, password: str, form_action: str = '', realm: str = '',
               title: str = '', note: str = '', created: int = 0, last_used: int = 0, changed: int = 0,
               guid: str = '') -> str:
        """Ajoute ou met à jour (même site + même identifiant). Renvoie added, updated ou unchanged."""
        o = origin_of(url)
        if not o or not password:
            return 'skipped'
        for x in self.logins:
            if x.origin == o and x.username == (username or ''):
                if x.password == password:
                    if note and not x.note:
                        x.note = note
                    return 'unchanged'
                x.password = password
                x.changed = changed or _now_ms()
                if form_action:
                    x.form_action = origin_of(form_action) or x.form_action
                return 'updated'
        row = Login(origin=o, username=username or '', password=password,
                    form_action=origin_of(form_action) if form_action else '', realm=realm or '',
                    title=title or '', note=note or '')
        if created:
            row.created = created
        if last_used:
            row.last_used = last_used
        if changed:
            row.changed = changed
        if guid and not self.get(guid):
            row.guid = guid
        self.logins.append(row)
        return 'added'

    def delete(self, guid: str) -> bool:
        n = len(self.logins)
        self.logins = [x for x in self.logins if x.guid != guid]
        return len(self.logins) != n

    def delete_all(self) -> int:
        n = len(self.logins)
        self.logins = []
        return n

    def mark_used(self, guid: str) -> None:
        x = self.get(guid)
        if x:
            x.last_used = _now_ms()

    def is_never(self, url: str) -> bool:
        return origin_of(url) in self.never_save

    def add_never(self, url: str) -> None:
        o = origin_of(url)
        if o and o not in self.never_save:
            self.never_save.append(o)

    def remove_never(self, origin: str) -> None:
        self.never_save = [o for o in self.never_save if o != origin]

    # --- import / export ---
    def import_csv_text(self, text: str) -> ImportResult:
        text = text.lstrip('\ufeff')
        rows = list(csv.reader(io.StringIO(text)))
        res = ImportResult()
        if not rows:
            return res
        head = [h.strip().lower() for h in rows[0]]

        def col(*names):
            for n in names:
                if n in head:
                    return head.index(n)
            return None

        i_url = col('url', 'login_uri', 'website', 'web site', 'origin')
        i_user = col('username', 'login_username', 'user name', 'login', 'email')
        i_pass = col('password', 'login_password')
        if i_url is None or i_pass is None:
            raise ValueError('Format CSV non reconnu : il faut au moins les colonnes « url » et « password ».')
        i_title = col('name', 'title')
        i_note = col('note', 'notes', 'extra')
        i_action = col('formactionorigin')
        i_realm = col('httprealm')
        i_guid = col('guid')
        i_created = col('timecreated')
        i_used = col('timelastused')
        i_changed = col('timepasswordchanged')
        if 'formactionorigin' in head:
            res.fmt = 'Firefox'
        elif 'login_uri' in head:
            res.fmt = 'Bitwarden'
        elif 'group' in head and 'title' in head:
            res.fmt = 'KeePassXC'
        elif head[:5] == CHROME_HEADER or ('name' in head and 'url' in head):
            res.fmt = 'Chrome / Edge / Brave'
        else:
            res.fmt = 'CSV'

        def get(r, i):
            return r[i].strip() if i is not None and i < len(r) else ''

        def raw(r, i):      # mot de passe : les espaces du début et de la fin comptent
            return r[i] if i is not None and i < len(r) else ''

        def num(r, i):
            try:
                return int(get(r, i) or 0)
            except ValueError:
                return 0

        for r in rows[1:]:
            if not any(c.strip() for c in r):
                continue
            url = get(r, i_url)
            if res.fmt == 'Bitwarden' and ',' in url:
                url = url.split(',')[0]
            status = self.upsert(url, get(r, i_user), raw(r, i_pass), form_action=get(r, i_action),
                                 realm=get(r, i_realm), title=get(r, i_title), note=get(r, i_note),
                                 created=num(r, i_created), last_used=num(r, i_used),
                                 changed=num(r, i_changed), guid=get(r, i_guid))
            setattr(res, status, getattr(res, status) + 1)
        return res

    def import_csv(self, path: Path) -> ImportResult:
        raw = Path(path).read_bytes()
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            text = raw.decode('cp1252')
        res = self.import_csv_text(text)
        self.save()
        return res

    def export_csv_text(self, fmt: str = 'firefox', logins: Iterable[Login] | None = None) -> str:
        out = io.StringIO()
        w = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator='\r\n')
        rows = list(self.search() if logins is None else logins)
        if fmt == 'chrome':
            w.writerow(CHROME_HEADER)
            for x in rows:
                w.writerow([x.title or x.host, x.origin + '/', x.username, x.password, x.note])
        else:
            w.writerow(FIREFOX_HEADER)
            for x in rows:
                w.writerow([x.origin, x.username, x.password, x.realm, x.form_action or x.origin,
                            x.guid, x.created, x.last_used or x.created, x.changed])
        return out.getvalue()

    def export_csv(self, path: Path, fmt: str = 'firefox') -> int:
        text = self.export_csv_text(fmt)
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        return len(self.logins)


def password_store_for(base_dir: Path) -> PasswordStore:
    return PasswordStore(Path(base_dir) / 'profiles' / 'default')
