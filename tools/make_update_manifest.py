#!/usr/bin/env python3
"""Crée pb-update.json (manifeste de mise à jour signé). N'envoie rien sur Internet.

    python3 tools/make_update_manifest.py --version 0.3.2 \\
        --notes "Mises à jour automatiques, …" \\
        --file windows-qt=dist/private-browser_0.3.2-windows-setup.exe \\
        --file deb=dist/private-browser_0.3.2_all.deb \\
        --file rpm=dist/private-browser-0.3.2-1.fc41.noarch.rpm

Le fichier est écrit dans dist/pb-update.json ; à envoyer ensuite, avec les fichiers, dans
_resources/downloads/ de proappli.com. La clé privée est lue dans
~/.config/private-browser-release/update-signing-key.pem (à sauvegarder hors ligne : sans elle,
on ne peut plus publier de mise à jour pour les navigateurs déjà installés).
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import updates  # noqa: E402

KEY = Path.home() / '.config/private-browser-release/update-signing-key.pem'
BASE = 'https://proappli.com/_resources/downloads/'
PAGE = 'https://proappli.com/appli/webpages/desktop.php'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', required=True)
    ap.add_argument('--notes', default='')
    ap.add_argument('--notes-en', default='')
    ap.add_argument('--file', action='append', default=[], metavar='TYPE=CHEMIN',
                    help='windows-qt, deb, rpm, macos-apple-silicon ou macos-intel')
    ap.add_argument('--base-url', default=BASE)
    ap.add_argument('--page', default=PAGE)
    ap.add_argument('--key', default=str(KEY))
    ap.add_argument('--out', default=str(ROOT / 'dist' / 'pb-update.json'))
    a = ap.parse_args()

    files = {}
    for spec in a.file:
        kind, _, path = spec.partition('=')
        p = Path(path)
        if kind not in ('windows-qt', 'deb', 'rpm', 'macos-apple-silicon', 'macos-intel') or not p.is_file():
            ap.error(f'--file invalide : {spec}')
        files[kind] = {'url': a.base_url.rstrip('/') + '/' + p.name, 'sha256': updates.sha256_file(p),
                       'size': p.stat().st_size}
    payload = {'product': updates.PRODUCT, 'version': a.version, 'date': dt.date.today().isoformat(),
               'notes_fr': a.notes, 'notes_en': a.notes_en, 'page': a.page, 'files': files}
    raw = updates.sign_manifest(payload, Path(a.key).read_bytes())
    info = updates.verify_manifest(raw)          # relu avec la clé publique du navigateur
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    print(f'{out} : version {info.version}, fichiers {", ".join(info.files) or "aucun"} (signature vérifiée)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
