# PyInstaller (sur un Mac) : pyinstaller --noconfirm packaging/macos/private-browser-mac.spec
# Produit « dist/Private Browser.app » pour le processeur de la machine qui fabrique.
import os
import platform
import re
from pathlib import Path

import certifi

ROOT = Path(SPECPATH).resolve().parents[1]
ARCH = platform.machine()                                  # arm64 ou x86_64
MIN_MACOS = os.environ.get('PB_MIN_MACOS') or ('15.0' if ARCH == 'arm64' else '12.0')
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / 'core/__init__.py').read_text(encoding='utf-8')).group(1)
SHORT = re.match(r'[\d.]+', VERSION).group(0)              # Apple n'accepte que des chiffres : 0.8.4-beta -> 0.8.4

# Modules importés à la demande : tous ceux du projet, sans liste à tenir à jour.
MODULES = [f'{d}.{p.stem}' for d in ('core', 'ui_linux', 'ui_qt') for p in sorted((ROOT / d).glob('*.py')) if not p.stem.startswith('__')]

# ffmpeg, ffprobe et qjs : fabriqués avant par packaging/macos/build_tools.sh, dossier build/outils.
TOOLS = Path(os.environ.get('PB_MAC_TOOLS') or ROOT / 'build/outils')

a = Analysis(
    [str(ROOT / 'packaging/windows/pb_qt_entry.py')],
    pathex=[str(ROOT)],
    binaries=[(str(TOOLS / n), 'bin') for n in ('ffmpeg', 'ffprobe', 'qjs')],
    datas=[
        (str(ROOT / 'data'), 'data'),
        (str(ROOT / 'ui_linux/icons'), 'ui_linux/icons'),
        (str(ROOT / 'packaging/windows/.installed'), '.'),
        (str(ROOT / 'LICENSE'), '.'),
        (certifi.where(), 'certifi'),
        *((str(TOOLS / n), 'bin') for n in ('FFMPEG-LICENSE.txt', 'QUICKJS-LICENSE.txt')),
        (str(ROOT / 'README.md'), '.'),
        (str(ROOT / 'THIRD_PARTY_LICENSES.md'), '.'),
    ],
    hiddenimports=MODULES + ['PIL.Image', 'PIL.ImageDraw', 'PIL.ImageFont', 'PIL.ImageOps', 'PySide6.QtPdf', 'PySide6.QtMultimedia',
                             'PySide6.QtMultimediaWidgets', 'PySide6.QtNetwork', 'PySide6.QtPositioning', 'PySide6.QtPrintSupport',
                             'sqlite3', 'qrcode', 'websockets', 'cryptography'],
    excludes=['gi', 'cairo', 'tkinter', 'pyzbar'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PrivateBrowser', console=False, target_arch=ARCH)
# Second programme de l'application : yt-dlp, pour enregistrer les vidéos.
y = Analysis([str(ROOT / 'packaging/macos/ytdlp_entry.py')], pathex=[str(ROOT)], excludes=['tkinter', 'PySide6', 'curl_cffi'])
yt = EXE(PYZ(y.pure), y.scripts, [], exclude_binaries=True, name='yt-dlp', console=True, target_arch=ARCH)
coll = COLLECT(exe, a.binaries, a.datas, yt, y.binaries, y.datas, name='PrivateBrowser')
app = BUNDLE(
    coll,
    name='Private Browser.app',
    icon=str(ROOT / 'ui_linux/icons/private-browser-512.png'),
    bundle_identifier='com.proappli.PrivateBrowser',
    version=SHORT,
    info_plist={
        'CFBundleDisplayName': 'Private Browser',
        'LSMinimumSystemVersion': MIN_MACOS,
        # yt-dlp (console=True) ferait de toute l'application un programme d'arrière-plan : ni Dock, ni clavier.
        'LSBackgroundOnly': False,
        'LSApplicationCategoryType': 'public.app-category.productivity',
        'NSHighResolutionCapable': True,
        # Proposé par macOS comme navigateur et comme lecteur de PDF et de livres EPUB.
        'CFBundleURLTypes': [{'CFBundleURLName': 'Page web', 'CFBundleTypeRole': 'Viewer', 'CFBundleURLSchemes': ['http', 'https']}],
        'CFBundleDocumentTypes': [
            {'CFBundleTypeName': 'Page web', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate', 'LSItemContentTypes': ['public.html', 'public.xhtml']},
            {'CFBundleTypeName': 'Document PDF', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate', 'LSItemContentTypes': ['com.adobe.pdf']},
            {'CFBundleTypeName': 'Livre EPUB', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate', 'LSItemContentTypes': ['org.idpf.epub-container']},
            {'CFBundleTypeName': 'Livre protégé EPUBX', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate', 'LSItemContentTypes': ['com.proappli.epubx']},
        ],
        # .epubx est notre format ouvert : macOS ne le connaît pas encore.
        'UTImportedTypeDeclarations': [{'UTTypeIdentifier': 'com.proappli.epubx', 'UTTypeDescription': 'Livre protégé EPUBX', 'UTTypeConformsTo': ['public.data'],
                                        'UTTypeTagSpecification': {'public.filename-extension': ['epubx'], 'public.mime-type': ['application/epubx']}}],
        'NSMicrophoneUsageDescription': 'Un site ou une fonction que vous utilisez demande le microphone.',
        'NSLocalNetworkUsageDescription': 'Pour ouvrir un appareil de votre réseau ou utiliser votre propre serveur d’IA.',
        'NSCameraUsageDescription': 'Un site que vous utilisez demande la caméra.',
        'NSLocationWhenInUseUsageDescription': 'Un site que vous utilisez demande votre position.',
    },
)
