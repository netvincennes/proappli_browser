# PyInstaller : pyinstaller --noconfirm packaging/windows/private-browser-qt.spec
# Produit dist/PrivateBrowser/ (dossier autonome : Python, Qt WebEngine et le navigateur).
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]

import sys
EXTRA = []
# ffmpeg (téléchargement de vidéos) : ajouté par la CI Windows dans bin/ (build LGPL, somme vérifiée).
if sys.platform == 'win32' and (ROOT / 'bin/ffmpeg.exe').is_file():
    EXTRA = [(str(ROOT / 'bin/ffmpeg.exe'), 'bin'), (str(ROOT / 'bin/FFMPEG-LICENSE.txt'), 'bin')]
# qjs (interpréteur JavaScript demandé par yt-dlp pour YouTube) : ajouté de la même façon.
if sys.platform == 'win32' and (ROOT / 'bin/qjs.exe').is_file():
    EXTRA += [(str(ROOT / 'bin/qjs.exe'), 'bin'), (str(ROOT / 'bin/QUICKJS-LICENSE.txt'), 'bin')]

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
    hiddenimports=['ui_linux.app', 'ui_linux.passwords_ui', 'ui_linux.books_ui', 'ui_linux.files_ui', 'ui_linux.ask_ui', 'ui_linux.studio_ui', 'core.studio', 'ui_linux.study_ui', 'core.study', 'ui_linux.share_ui', 'core.browser_import', 'core.critique', 'core.outline', 'core.company', 'core.ai_server', 'core.engine', 'core.linktext', 'ui_linux.media_ui', 'ui_linux.images_ui', 'ui_linux.news_ui', 'core.newssearch', 'ui_linux.podcasts_ui', 'ui_linux.social_ui', 'ui_linux.links_ui', 'core.blossom', 'core.social', 'core.cookies', 'core.podcasts', 'core.podcast_catalog', 'core.pictures', 'core.webimages', 'core.retouch', 'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageFont', 'PIL.ImageOps', 'core.media_server', 'PySide6.QtPdf', 'ui_linux.tv_ui', 'core.iptv', 'ui_qt.tv_window', 'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets', 'core.userfiles', 'core.memory', 'core.bookmarks', 'core.favtree', 'core.credits', 'sqlite3', 'core.books', 'core.speech', 'core.transcribe', 'ui_linux.text_ui', 'core.ai', 'core.ai_choice', 'core.notebook', 'core.outside', 'core.tomd', 'core.videotext', 'core.launch', 'PySide6.QtNetwork', 'PySide6.QtPositioning', 'PySide6.QtPrintSupport', 'core', 'qrcode', 'PIL.Image', 'websockets', 'cryptography'],
    excludes=['gi', 'cairo', 'tkinter', 'pyzbar'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PrivateBrowser',
          icon=str(ROOT / 'ui_linux/icons/private-browser.ico'), console=False)
# Second programme : yt-dlp.exe, pour enregistrer les vidéos (même point d'entrée que sur Mac).
y = Analysis([str(ROOT / 'packaging/macos/ytdlp_entry.py')], pathex=[str(ROOT)], excludes=['tkinter', 'PySide6', 'curl_cffi'])
yt = EXE(PYZ(y.pure), y.scripts, [], exclude_binaries=True, name='yt-dlp', console=True)
coll = COLLECT(exe, a.binaries, a.datas, yt, y.binaries, y.datas, name='PrivateBrowser')
