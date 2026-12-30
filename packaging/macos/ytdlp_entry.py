"""yt-dlp fourni avec l'application Mac (Contents/MacOS/yt-dlp) et Windows (yt-dlp.exe), avec qjs, que YouTube rend nécessaire."""
import sys
from pathlib import Path

import yt_dlp

qjs = Path(getattr(sys, '_MEIPASS', '.')) / 'bin' / ('qjs.exe' if sys.platform == 'win32' else 'qjs')
yt_dlp.main((['--js-runtimes', f'quickjs:{qjs}'] if qjs.is_file() else []) + sys.argv[1:])
