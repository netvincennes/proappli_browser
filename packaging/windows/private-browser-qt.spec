# PyInstaller : pyinstaller --noconfirm packaging/windows/private-browser-qt.spec
# Produit dist/PrivateBrowser/ (dossier autonome : Python, Qt WebEngine et le navigateur).
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]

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
    ],
    hiddenimports=['ui_linux.app', 'core', 'qrcode', 'PIL.Image', 'websockets', 'cryptography'],
    excludes=['gi', 'cairo', 'tkinter', 'pyzbar'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PrivateBrowser',
          icon=str(ROOT / 'ui_linux/icons/private-browser.ico'), console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='PrivateBrowser')
