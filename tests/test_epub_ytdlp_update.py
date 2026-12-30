"""Livres ouverts depuis le système et mise à jour de yt-dlp : python -m unittest tests.test_epub_ytdlp_update"""
import datetime as dt
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import default_browser as D, launch, ytdlp_update as Y


class Update(unittest.TestCase):
    def test_age(self):
        day = dt.date(2026, 12, 30)
        for text, old in (('2026.12.12', False), ('2026.12.12.232', False), ('2026.03.17', True), ('', True), ('2026.99.99', True)):
            self.assertEqual(Y.is_old(text, day), old, text)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux seulement')
    def test_install(self):
        tool = b'#!/bin/sh\necho 2026.12.12\n'
        good = hashlib.sha256(tool).hexdigest()
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {'PRIVATE_BROWSER_HOME': t}):
            for digest, ok in (('0' * 64, False), (good, True)):
                sums = f'{"1" * 64}  yt-dlp.exe\n{digest}  yt-dlp\n'.encode()
                with mock.patch.object(Y, '_get', lambda url, limit, sums=sums: sums if url.endswith('SUMS') else tool):
                    if ok:
                        self.assertEqual(Y.install(), '2026.12.12')
                    else:
                        with self.assertRaisesRegex(RuntimeError, 'somme'):
                            Y.install()
                self.assertEqual(Y.own_path().is_file(), ok)
            self.assertEqual([p.name for p in Y.own_path().parent.iterdir()], ['yt-dlp'])


class Epub(unittest.TestCase):
    def test_declared_everywhere(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn(D.EPUB_TYPE + ';', (root / 'packaging/linux/private-browser.desktop').read_text(encoding='utf-8'))
        self.assertIn(D.MAC_EPUB, (root / 'packaging/macos/private-browser-mac.spec').read_text(encoding='utf-8'))
        self.assertIn(D.WIN_PROGID_EPUB, (root / 'packaging/windows/installer-qt.nsi').read_text(encoding='utf-8'))
        self.assertNotIn(D.EPUB_TYPE, D.LINUX_TYPES)            # le navigateur par défaut ne prend pas les livres

    def test_path(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, 'Un livre é.epub')
            f.write_bytes(b'x')
            self.assertEqual(launch.targets_from_argv(['--', str(f)]), [f.resolve().as_uri()])


if __name__ == '__main__':
    unittest.main()
