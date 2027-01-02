# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ce que chaque site peut demander au compte Nostr sans reposer la question (window.nostr, NIP-07).

Quatre droits séparés. Connaître l'identité ne donne jamais le droit de lire les messages privés.
Fichier nip07_sites.json : {"site": "identity sign"}. L'ancienne valeur "always" vaut identité et signature."""
from __future__ import annotations

import json
import os
from pathlib import Path

RIGHTS = ('identity', 'sign', 'encrypt', 'decrypt')
METHODS = {'getPublicKey': 'identity', 'signEvent': 'sign', 'nip04.encrypt': 'encrypt', 'nip44.encrypt': 'encrypt',
           'nip04.decrypt': 'decrypt', 'nip44.decrypt': 'decrypt'}


def perms_path(base_dir: Path) -> Path:
    return Path(base_dir) / 'profiles' / 'default' / 'nip07_sites.json'


def parse(value) -> set[str]:
    words = set(str(value or '').split())
    return {'identity', 'sign'} if words == {'always'} else words & set(RIGHTS)


def load(base_dir: Path) -> dict[str, set[str]]:
    try:
        data = json.loads(perms_path(base_dir).read_text(encoding='utf-8'))
        return {str(s): parse(v) for s, v in data.items() if parse(v)}
    except (OSError, ValueError, AttributeError):
        return {}


def save(base_dir: Path, perms: dict[str, set[str]]) -> None:
    path = perms_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {s: ' '.join(r for r in RIGHTS if r in rights) for s, rights in sorted(perms.items()) if rights}
    tmp = path.with_suffix('.json.tmp')
    with os.fdopen(os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def allowed(base_dir: Path, site: str, right: str) -> bool:
    return bool(site) and right in load(base_dir).get(site, ())


def allow(base_dir: Path, site: str, right: str) -> None:
    if site and site != 'pb' and right in RIGHTS:
        perms = load(base_dir)
        perms.setdefault(site, set()).add(right)
        save(base_dir, perms)


def revoke(base_dir: Path, site: str) -> None:
    perms = load(base_dir)
    if perms.pop(site, None) is not None:
        save(base_dir, perms)
