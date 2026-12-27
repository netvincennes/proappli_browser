"""yt-dlp fourni dans l'application Mac (Contents/MacOS/yt-dlp), avec qjs, que YouTube rend nécessaire."""
import sys
from pathlib import Path

import yt_dlp

qjs = Path(getattr(sys, '_MEIPASS', '.')) / 'bin' / 'qjs'
yt_dlp.main((['--js-runtimes', f'quickjs:{qjs}'] if qjs.is_file() else []) + sys.argv[1:])
