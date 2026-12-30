"""Fabrication Windows : le yt-dlp livré enregistre une vidéo locale, en MP4 et en MP3, par le code du navigateur.
python packaging/windows/test_ytdlp.py dist/PrivateBrowser"""
import functools
import http.server
import os
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import videos  # noqa: E402

app = Path(sys.argv[1]).resolve()
exe, ff = app / 'yt-dlp.exe', app / '_internal/bin/ffmpeg.exe'
assert exe.is_file() and ff.is_file() and (app / '_internal/bin/qjs.exe').is_file(), 'yt-dlp, ffmpeg ou qjs absent du paquet'
# Comme dans l'application installée : elle cherche yt-dlp à côté d'elle.
sys.frozen, sys.executable = True, str(app / 'PrivateBrowser.exe')
os.environ['PRIVATE_BROWSER_FFMPEG'] = str(ff)
assert videos.ytdlp_path() == str(exe), videos.ytdlp_path()
print('yt-dlp', subprocess.run([exe, '--version'], capture_output=True, text=True, check=True, timeout=120).stdout.strip())

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    web, out = Path(t, 'web'), Path(t, 'Vidéos é')
    web.mkdir()
    subprocess.run([ff, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=15', '-f', 'lavfi', '-i', 'sine=440', '-t', '4', '-c:v', 'mpeg4', '-c:a', 'aac', web / 'essai.mp4'], check=True)
    socket.getfqdn = lambda name='': name
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for fmt in ('mp4', 'mp3'):
        got = videos.download_media(f'http://127.0.0.1:{srv.server_port}/essai.mp4', fmt, str(out), timeout=120)
        f = Path(got['path'])
        assert f.is_file() and f.suffix == '.' + fmt and f.stat().st_size > 5000, got
        print('OK', fmt, f.name, f.stat().st_size, 'octets')

# YouTube refuse souvent les machines de GitHub : pour information seulement.
r = subprocess.run([exe, '--ignore-config', '--simulate', '--print', '%(title)s | %(format)s', 'https://www.youtube.com/watch?v=aircAruvnKk'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
print('YouTube (information) :', ((r.stdout or '').strip() or (r.stderr or '').strip())[-500:].encode('ascii', 'replace').decode())
