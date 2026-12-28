# PyInstaller : pyinstaller --noconfirm packaging/windows/private-browser-qt.spec
# Produit dist/PrivateBrowser/ (dossier autonome : Python, Qt WebEngine et le navigateur).
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]

import sys
EXTRA = []
# ffmpeg (téléchargement de vidéos) : ajouté par la CI Windows dans bin/ (build LGPL, somme vérifiée).
if sys.platform == 'win32' and (ROOT / 'bin/ffmpeg.exe').is_file():
    EXTRA = [(str(ROOT / 'bin/ffmpeg.exe'), 'bin'), (str(ROOT / 'bin/FFMPEG-LICENSE.txt'), 'bin')]

a = Analysis(
    [str(ROOT / 'packaging/windows/pb_qt_entry.py')],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / 'data'), 'data'),
        (str(ROOT / 'ui_linux/icons'), 'ui_linux/icons'),
        (str(ROOT / 'packaging/windows/.installed'), '.'),
        (str(ROOT / 'LICENSE'), '.'),
        (str(ROOT / 'README.md'), '.'),
        (str(ROOT / 'THIRD_PARTY_LICENSES.md'), '.'),
    ] + EXTRA,
    hiddenimports=['ui_linux.app', 'ui_linux.passwords_ui', 'ui_linux.books_ui', 'ui_linux.files_ui', 'ui_linux.ask_ui', 'ui_linux.studio_ui', 'core.studio', 'ui_linux.study_ui', 'core.study', 'ui_linux.share_ui', 'core.browser_import', 'core.critique', 'core.outline', 'core.company', 'core.ai_server', 'core.engine', 'core.linktext', 'ui_linux.media_ui', 'ui_linux.images_ui', 'ui_linux.news_ui', 'core.newssearch', 'core.pictures', 'core.webimages', 'core.retouch', 'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageFont', 'PIL.ImageOps', 'core.media_server', 'PySide6.QtPdf', 'ui_linux.tv_ui', 'core.iptv', 'ui_qt.tv_window', 'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets', 'core.userfiles', 'core.memory', 'core.bookmarks', 'core.favtree', 'core.credits', 'sqlite3', 'core.books', 'core.speech', 'ui_linux.text_ui', 'core.ai', 'core.ai_choice', 'core.notebook', 'core.tomd', 'core.videotext', 'core.launch', 'PySide6.QtNetwork', 'PySide6.QtPositioning', 'PySide6.QtPrintSupport', 'core', 'qrcode', 'PIL.Image', 'websockets', 'cryptography'],
    excludes=['gi', 'cairo', 'tkinter', 'pyzbar'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PrivateBrowser',
          icon=str(ROOT / 'ui_linux/icons/private-browser.ico'), console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='PrivateBrowser')
