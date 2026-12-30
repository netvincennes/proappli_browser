"""Private Browser comme navigateur par défaut (pages web et fichiers HTML).

Linux : le paquet installe private-browser.desktop (avec MimeType) ; on le choisit ici avec
xdg-settings et xdg-mime, comme le font Firefox ou Chromium.

Windows : l'installeur déclare le navigateur dans le registre de l'utilisateur (Capabilities,
RegisteredApplications). Depuis Windows 10, un programme n'a pas le droit de se choisir lui-même :
on ouvre la page « Applications par défaut » sur Private Browser et c'est l'utilisateur qui valide.

Les PDF et les livres EPUB sont des choix séparés (make_pdf_default, make_epub_default) : choisir le
navigateur par défaut ne change ni l'un ni l'autre.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

DESKTOP_ID = 'private-browser.desktop'
LINUX_TYPES = ['x-scheme-handler/http', 'x-scheme-handler/https', 'text/html', 'application/xhtml+xml']

WIN_APP_NAME = 'Private Browser'          # nom sous HKCU\Software\RegisteredApplications
WIN_PROGID_URL = 'PrivateBrowserURL'
WIN_PROGID_HTML = 'PrivateBrowserHTML'
WIN_PROGID_PDF = 'PrivateBrowserPDF'
WIN_PROGID_EPUB = 'PrivateBrowserEPUB'
PDF_TYPE = 'application/pdf'
EPUB_TYPE = 'application/epub+zip'
MAC_EPUB = 'org.idpf.epub-container'


def _run(cmd: List[str], timeout: float = 10.0) -> Tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or r.stderr or '').strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


# --- Linux -----------------------------------------------------------------

def _data_dirs() -> List[Path]:
    home = Path(os.environ.get('XDG_DATA_HOME') or (Path.home() / '.local' / 'share'))
    dirs = [home] + [Path(d) for d in (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':') if d]
    return dirs


def linux_desktop_file() -> Optional[Path]:
    """Fichier .desktop installé (paquet .deb/.rpm), ou None pour une copie de développement."""
    for d in _data_dirs():
        f = d / 'applications' / DESKTOP_ID
        if f.is_file():
            return f
    return None


def linux_status() -> dict:
    """{'installed': bool, 'browser': id du navigateur par défaut, 'html': id pour text/html, 'is_default': bool}."""
    st = {'installed': linux_desktop_file() is not None, 'browser': '', 'html': '', 'is_default': False}
    if shutil.which('xdg-settings'):
        rc, out = _run(['xdg-settings', 'get', 'default-web-browser'])
        if rc == 0:
            st['browser'] = out.splitlines()[-1].strip() if out else ''
    if shutil.which('xdg-mime'):
        rc, out = _run(['xdg-mime', 'query', 'default', 'text/html'])
        if rc == 0:
            st['html'] = out.strip()
    st['is_default'] = st['browser'] == DESKTOP_ID and st['html'] in ('', DESKTOP_ID)
    for key, mime in (('pdf', PDF_TYPE), ('epub', EPUB_TYPE)):
        rc, out = _run(['xdg-mime', 'query', 'default', mime]) if shutil.which('xdg-mime') else (1, '')
        st[key] = out.strip() if rc == 0 else ''
        st[key + '_default'] = st[key] == DESKTOP_ID
    return st


def _linux_set_type(mime: str, key: str, reader: str, files: str) -> Tuple[bool, str]:
    if in_flatpak():
        return False, FLATPAK_HINT
    if linux_desktop_file() is None:
        return False, ("Private Browser n'est pas installé par un paquet (.deb ou .rpm) : "
                       f"le système ne le connaît pas encore comme {reader}.")
    if not shutil.which('xdg-mime'):
        return False, "Les outils xdg-utils sont absents : installez le paquet xdg-utils."
    rc, out = _run(['xdg-mime', 'default', DESKTOP_ID, mime])
    if linux_status().get(key):
        return True, f"Private Browser ouvre maintenant les {files}."
    return False, "Le choix n'a pas pu être enregistré." + (f'\nxdg-mime : {out}' if rc != 0 and out else '')


def linux_set_pdf_default() -> Tuple[bool, str]:
    """Choisit Private Browser pour ouvrir les fichiers PDF."""
    return _linux_set_type(PDF_TYPE, 'pdf_default', 'lecteur PDF', 'fichiers PDF')


def linux_set_epub_default() -> Tuple[bool, str]:
    return _linux_set_type(EPUB_TYPE, 'epub_default', 'lecteur de livres EPUB', 'livres EPUB')


def in_flatpak() -> bool:
    return bool(os.environ.get('FLATPAK_ID')) or Path('/.flatpak-info').exists()


FLATPAK_HINT = ("Version Flatpak : le navigateur ne peut pas changer ce réglage lui-même depuis son bac à sable. "
                "Ouvrez les Paramètres du système › Applications par défaut (ou Applications préférées) "
                "et choisissez Private Browser.")


def linux_set_default() -> Tuple[bool, str]:
    """Choisit Private Browser pour les liens http/https et les fichiers HTML. (succès, message)."""
    if in_flatpak():
        return False, FLATPAK_HINT
    if linux_desktop_file() is None:
        return False, ("Private Browser n'est pas installé par un paquet (.deb ou .rpm) : "
                       "le système ne le connaît pas encore comme navigateur.")
    if not shutil.which('xdg-settings') and not shutil.which('xdg-mime'):
        return False, "Les outils xdg-utils sont absents : installez le paquet xdg-utils."
    errors = []
    if shutil.which('xdg-settings'):
        rc, out = _run(['xdg-settings', 'set', 'default-web-browser', DESKTOP_ID])
        if rc != 0:
            errors.append(f'xdg-settings : {out}')
    if shutil.which('xdg-mime'):
        rc, out = _run(['xdg-mime', 'default', DESKTOP_ID] + LINUX_TYPES)
        if rc != 0:
            errors.append(f'xdg-mime : {out}')
    st = linux_status()
    if st['is_default']:
        return True, "Private Browser ouvre maintenant les liens et les fichiers HTML."
    return False, "Le choix n'a pas pu être enregistré." + (('\n' + '\n'.join(errors)) if errors else '')


# --- Windows ---------------------------------------------------------------

def _win_read(path: str, name: str = '') -> Optional[str]:
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):     # « pour moi », puis « pour tous »
            try:
                with winreg.OpenKey(hive, path) as k:
                    return str(winreg.QueryValueEx(k, name)[0])
            except OSError:
                continue
        raise OSError(path)
    except OSError:
        return None


def windows_status() -> dict:
    """{'installed': déclaré par l'installeur, 'is_default': choisi pour https et .html}."""
    registered = _win_read(r'Software\RegisteredApplications', WIN_APP_NAME) is not None
    https = _win_read(r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice', 'ProgId')
    html = _win_read(r'Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.html\UserChoice', 'ProgId')
    pdf = _win_read(r'Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.pdf\UserChoice', 'ProgId')
    epub = _win_read(r'Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.epub\UserChoice', 'ProgId')
    return {'epub': epub or '', 'epub_default': epub == WIN_PROGID_EPUB, 'installed': registered, 'https': https or '', 'html': html or '', 'pdf': pdf or '',
            'is_default': https == WIN_PROGID_URL, 'pdf_default': pdf == WIN_PROGID_PDF}


def windows_open_settings() -> Tuple[bool, str]:
    """Ouvre « Applications par défaut » sur Private Browser (l'utilisateur valide lui-même)."""
    if not windows_status()['installed']:
        return False, ("Private Browser n'a pas été installé avec son installeur : "
                       "Windows ne le connaît pas encore comme navigateur.")
    from urllib.parse import quote
    for uri in (f'ms-settings:defaultapps?registeredAppUser={quote(WIN_APP_NAME)}', 'ms-settings:defaultapps'):
        try:
            os.startfile(uri)  # type: ignore[attr-defined]
            return True, ("Dans la fenêtre de Windows, choisissez « Définir par défaut » "
                          "(ou Private Browser pour HTTP, HTTPS et .html).")
        except OSError:
            continue
    return False, "Impossible d'ouvrir les paramètres de Windows."


# --- macOS -----------------------------------------------------------------

MAC_HELP = ("Vous pouvez aussi le choisir dans Réglages Système › Bureau et Dock › Navigateur web par défaut "
            "(macOS 12 : Préférences Système › Général).")


def _mac_installed() -> bool:
    return bool(getattr(sys, 'frozen', False))


def mac_status() -> dict:
    from core import macos
    me = macos.BUNDLE_ID.lower()
    https, pdf = macos.default_app('https'), macos.default_app('com.adobe.pdf')
    epub = macos.default_app(MAC_EPUB)
    return {'epub': epub, 'epub_default': epub.lower() == me, 'installed': _mac_installed(), 'https': https, 'pdf': pdf,
            'is_default': https.lower() == me, 'pdf_default': pdf.lower() == me}


def mac_set_default() -> Tuple[bool, str]:
    from core import macos
    if not _mac_installed():
        return False, "Copie de développement : macOS ne connaît que l'application installée dans Applications."
    if not all([macos.ask_default('http'), macos.ask_default('https')]):
        return False, "macOS a refusé la demande. " + MAC_HELP
    return True, "Si macOS vous le demande, confirmez Private Browser. " + MAC_HELP


def mac_set_pdf_default() -> Tuple[bool, str]:
    from core import macos
    if _mac_installed() and macos.ask_default('com.adobe.pdf') and mac_status()['pdf_default']:
        return True, "Private Browser ouvre maintenant vos fichiers PDF."
    return False, ("Dans le Finder : clic droit sur un PDF › Lire les informations › Ouvrir avec › Private Browser, "
                   "puis « Tout modifier ».")


def mac_set_epub_default() -> Tuple[bool, str]:
    from core import macos
    if _mac_installed() and macos.ask_default(MAC_EPUB) and mac_status()['epub_default']:
        return True, "Private Browser ouvre maintenant vos livres EPUB."
    return False, ("Dans le Finder : clic droit sur un fichier .epub › Lire les informations › Ouvrir avec › Private Browser, "
                   "puis « Tout modifier ».")


# --- commun ----------------------------------------------------------------

def status() -> dict:
    if sys.platform == 'darwin':
        return mac_status()
    return windows_status() if os.name == 'nt' else linux_status()


def make_default() -> Tuple[bool, str]:
    if sys.platform == 'darwin':
        return mac_set_default()
    return windows_open_settings() if os.name == 'nt' else linux_set_default()


def make_pdf_default() -> Tuple[bool, str]:
    """Windows : même page des paramètres, où l'utilisateur choisit Private Browser pour .pdf."""
    if os.name == 'nt':
        ok, msg = windows_open_settings()
        return ok, (msg.replace('HTTP, HTTPS et .html', '.pdf') if ok else msg)
    if sys.platform == 'darwin':
        return mac_set_pdf_default()
    return linux_set_pdf_default()


def make_epub_default() -> Tuple[bool, str]:
    """Livres EPUB : même principe que les PDF."""
    if os.name == 'nt':
        ok, msg = windows_open_settings()
        return ok, ("Dans la fenêtre de Windows, choisissez Private Browser pour .epub." if ok else msg)
    if sys.platform == 'darwin':
        return mac_set_epub_default()
    return linux_set_epub_default()
