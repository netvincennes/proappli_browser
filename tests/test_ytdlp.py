"""Où yt-dlp est cherché : python -m unittest tests.test_ytdlp"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import videos, videotext


class YtDlp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        env = {'HOME': str(self.dir / 'home'), 'USERPROFILE': str(self.dir / 'home'), 'PATH': str(self.dir / 'systeme')}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(sys, 'executable', str(self.dir / 'app' / 'PrivateBrowser'))):
            p.start()
            self.addCleanup(p.stop)

    def tool(self, *where) -> str:
        f = self.dir.joinpath(*where) / ('yt-dlp.exe' if os.name == 'nt' and where[0] != 'home' else 'yt-dlp')
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('#!/bin/sh\n')
        f.chmod(0o755)
        return str(f)

    def test_ordre(self):
        self.assertEqual(videos.ytdlp_path(), '')
        system, app = self.tool('systeme'), self.tool('app')
        self.assertEqual(videos.ytdlp_path(), system)           # lancé depuis les sources : rien à côté de Python
        with mock.patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(videos.ytdlp_path(), app)
            self.assertEqual(videotext.ytdlp(), app)
            mine = self.tool('home', '.local', 'bin')
            self.assertEqual(videos.ytdlp_path(), mine)

    def test_absent(self):
        for system, text in (('linux', 'sudo apt install yt-dlp'), ('win32', 'dernière version de Private Browser')):
            with mock.patch.object(videos, '_which', lambda cmd: ''), mock.patch.object(sys, 'platform', system), self.assertRaisesRegex(RuntimeError, text):
                videos.download_media('https://x.fr/v', 'mp4', str(self.dir))

    def test_crowdbunker(self):
        got = {'title': 'A/B : 100 % « é » ?', 'variants': [{'mime': 'application/vnd.apple.mpegurl', 'url': 'https://m/x.m3u8'}, {'mime': 'application/dash+xml', 'url': 'https://m/x.mpd'}]}
        with mock.patch.object(videos, '_resolve_crowdbunker', return_value=got) as ask:
            self.assertEqual(videos._crowdbunker_download('https://crowdbunker.com/v/abc?t=1'), ('https://m/x.mpd', 'A B   100 % « é »'))
            ask.assert_called_once_with({'id': 'abc'})
            for other in ('https://www.youtube.com/watch?v=x', 'https://crowdbunker.com/@Nom', 'https://crowdbunker.com.evil.fr/v/abc'):
                self.assertEqual(videos._crowdbunker_download(other), ('', ''))


if __name__ == '__main__':
    unittest.main()
