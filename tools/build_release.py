#!/usr/bin/env python3
"""Construit et vérifie les paquets de Private Browser (Linux .deb, Windows zip + setup.exe).

    python3 tools/build_release.py [--version 0.1.4]

Sécurités :
  - liste blanche stricte des fichiers copiés (jamais profiles/, .git, dist/, build/, caches) ;
  - refus si un fichier contient une clé privée Nostr (nsec1...) ou un fichier identities.json ;
  - vérification aussi sur les artefacts produits.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import secret_box  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / 'dist'
DEBROOT = ROOT / 'build/pkg/debroot'
DEBSHARE = DEBROOT / 'usr/share/private-browser'
WINDOWS = ROOT / 'build/windows'
PAYLOAD = WINDOWS / 'payload/private-browser'
DOCS = ['README.md', 'LICENSE', 'SECURITY.md', 'CHANGELOG.md', 'THIRD_PARTY_LICENSES.md',
        'browser_technicaldoc.md', 'videos_technicaldoc.md']
DIRS = ['core', 'ui_linux', 'data']
FILES = ['run.sh']
NSEC_RE = re.compile(rb'nsec1[0-9a-z]{30,}')


def profile_secrets() -> list[bytes]:
    """Clés privées présentes dans le profil local (pour s'assurer qu'elles ne partent pas)."""
    out: list[bytes] = []
    p = ROOT / 'profiles/default/identities.json'
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding='utf-8'))
            for it in data.get('identities', []):
                for k in ('nsec',):
                    v = (it.get(k) or '').strip()
                    if secret_box.is_encrypted(v):
                        v = secret_box.decrypt(p.parent, v, 'nsec:' + str(it.get('id') or ''))
                    if v:
                        out.append(v.encode())
        except Exception:
            pass
    return out


def clean_dir(dst: Path) -> None:
    if dst.exists():
        for child in dst.iterdir():
            if child.name == 'bin':
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()


def copy_payload(dst: Path, windows: bool) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for d in DIRS:
        src = ROOT / d
        if src.exists():
            shutil.copytree(src, dst / d, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.log'))
    for f in FILES + DOCS:
        src = ROOT / f
        if src.exists():
            shutil.copy2(src, dst / f)
    # Marqueur « version installée » : les données vont dans le dossier de l'utilisateur
    # (~/.local/share/private-browser ou %APPDATA%\\PrivateBrowser), jamais dans le dossier du programme.
    (dst / '.installed').write_text('installed\n', encoding='ascii')
    if windows:
        (dst / 'run-private-browser.bat').write_text(
            '@echo off\r\ncd /d %~dp0\r\npython -m ui_linux.app\r\n', encoding='ascii')


def scan_tree(root: Path, secrets: list[bytes]) -> list[str]:
    problems = []
    for p in root.rglob('*'):
        if not p.is_file():
            continue
        if p.name == 'identities.json' or 'profiles' in p.parts:
            problems.append(f'fichier de profil interdit : {p}')
            continue
        try:
            data = p.read_bytes()
        except Exception:
            continue
        if NSEC_RE.search(data):
            problems.append(f'clé privée trouvée dans {p}')
        for s in secrets:
            if s and s in data:
                problems.append(f'clé privée du profil trouvée dans {p}')
    return problems


def bump_version(version: str) -> None:
    init = ROOT / 'core/__init__.py'
    txt = init.read_text(encoding='utf-8')
    init.write_text(re.sub(r'(?m)^__version__ = .*$', f'__version__ = "{version}"', txt), encoding='utf-8')
    ctl = DEBROOT / 'DEBIAN/control'
    if ctl.exists():
        txt = ctl.read_text(encoding='utf-8')
        txt = re.sub(r'(?m)^Version: .*$', f'Version: {version}', txt)
        txt = re.sub(r'(?m)^Maintainer: .*$', 'Maintainer: ProAppli <contact@proappli.com>', txt)
        # Dépendances (même liste que packaging/rpm/private-browser.spec). cryptography est indispensable
        # au démarrage ; websockets (Nostr), qrcode et Pillow (QR) sont facultatifs.
        # gstreamer1.0-libav et plugins-bad : vidéos H.264 et son AAC des sites (CrowdBunker…).
        txt = re.sub(r'(?m)^Depends: .*$', 'Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, python3-cryptography', txt)
        txt = re.sub(r'(?m)^Recommends: .*$', 'Recommends: ffmpeg, yt-dlp, gstreamer1.0-libav, gstreamer1.0-plugins-bad, espeak-ng, libgomp1, python3-websockets, python3-qrcode, python3-pil', txt)
        ctl.write_text(txt, encoding='utf-8')
    nsi = WINDOWS / 'installer.nsi'
    if nsi.exists():
        txt = nsi.read_text(encoding='utf-8')
        txt = re.sub(r'OutFile "[^"]*"', f'OutFile "{DIST}/private-browser_{version}-setup.exe"', txt)
        nsi.write_text(txt, encoding='utf-8')


def write_debian_copyright() -> None:
    """Fichier copyright attendu par Debian (/usr/share/doc/private-browser/copyright)."""
    doc = DEBROOT / 'usr/share/doc/private-browser'
    doc.mkdir(parents=True, exist_ok=True)
    (doc / 'copyright').write_text(
        'Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n'
        'Upstream-Name: private-browser\n'
        'Source: https://github.com/netvincennes/proappli_browser\n\n'
        'Files: *\n'
        'Copyright: ProAppli contributors\n'
        'License: GPL-3+\n'
        ' On Debian systems, the full text of the GNU General Public License\n'
        ' version 3 can be found in /usr/share/common-licenses/GPL-3.\n',
        encoding='utf-8')


def install_icons(root: Path) -> None:
    """Logo de l'application dans le thème d'icônes standard (menu, barre des tâches)."""
    src = ROOT / 'ui_linux/icons'
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        f = src / f'private-browser-{size}.png'
        if f.exists():
            dst = root / f'usr/share/icons/hicolor/{size}x{size}/apps'
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst / 'private-browser.png')


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print('$', ' '.join(cmd))
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', default='0.1.4')
    args = ap.parse_args()
    v = args.version
    if subprocess.run([sys.executable, str(ROOT / 'tools/check_compat.py')]).returncode:
        return 1
    secrets = profile_secrets()
    DIST.mkdir(exist_ok=True)
    bump_version(v)

    clean_dir(DEBSHARE)
    copy_payload(DEBSHARE, windows=False)
    write_debian_copyright()
    install_icons(DEBROOT)
    # Entrée du menu (types de fichiers et liens que le navigateur sait ouvrir) : même fichier que le .rpm.
    (DEBROOT / 'usr/share/applications').mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / 'packaging/linux/private-browser.desktop', DEBROOT / 'usr/share/applications/private-browser.desktop')
    (DEBROOT / 'usr/share/mime/packages').mkdir(parents=True, exist_ok=True)        # type des livres protégés .epubx
    shutil.copy2(ROOT / 'packaging/linux/private-browser-epubx.xml', DEBROOT / 'usr/share/mime/packages/private-browser-epubx.xml')
    clean_dir(PAYLOAD)
    copy_payload(PAYLOAD, windows=True)

    problems = scan_tree(DEBSHARE, secrets) + scan_tree(PAYLOAD, secrets)
    if problems:
        for p in problems:
            print('ERREUR:', p)
        return 1
    print('Contrôle secrets : OK (aucune clé, aucun profil dans les contenus)')

    deb = DIST / f'private-browser_{v}_all.deb'
    run(['chmod', '-R', 'go-w', str(DEBROOT)])  # pas de fichiers modifiables par d'autres comptes
    run(['dpkg-deb', '--root-owner-group', '--build', str(DEBROOT), str(deb)])
    exe = DIST / f'private-browser_{v}-setup.exe'
    if exe.exists():
        exe.unlink()
    run(['makensis', 'installer.nsi'], cwd=WINDOWS)
    zip_path = DIST / f'private-browser_{v}-windows-source.zip'
    if zip_path.exists():
        zip_path.unlink()
    run(['zip', '-rq', str(zip_path), 'private-browser', '-x', '*__pycache__*', '*.pyc'], cwd=WINDOWS / 'payload')

    for art in (deb, exe, zip_path):
        data = art.read_bytes()
        if NSEC_RE.search(data):
            print('ERREUR: clé privée dans', art)
            return 1
        print(f'OK {art.relative_to(ROOT)} ({art.stat().st_size} octets)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
