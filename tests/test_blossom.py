"""Liens Blossom : python -m unittest tests.test_blossom"""
import json
import tempfile
import unittest
import urllib.error
from unittest import mock

from core import blossom as B
from core.nostr_nip import pubkey_from_priv

H = 'a' * 64
U = f'https://s.example/{H}.txt'
SK = '11' * 32


class Liens(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = self.t.name
        self.pk = pubkey_from_priv(bytes.fromhex(SK)).hex()

    def test_garder(self):
        self.assertEqual(B.links(self.d), [])
        self.assertEqual(B.remember(self.d, [{'url': U, 'name': 'é.txt', 'ts': 1}]), 1)
        self.assertEqual(B.remember(self.d, [{'url': U, 'name': '', 'ts': 5}, {'url': U + 'x', 'ts': 9}]), 1)
        self.assertEqual([r['url'] for r in B.links(self.d)], [U + 'x', U])
        self.assertEqual(B.links(self.d)[1]['name'], 'é.txt')
        self.assertEqual(B._store(self.d).stat().st_mode & 0o77, 0) if B.os.name == 'posix' else None
        B.forget(self.d, U)
        self.assertEqual(len(B.links(self.d)), 1)
        B._store(self.d).write_text('abîmé')
        self.assertEqual(B.links(self.d), [])

    def test_retrouver(self):
        body = json.dumps([{'url': U, 'size': 3, 'uploaded': 7}, {'url': 'javascript:alert(1)'}, {'url': 'https://s.example/x'}, 4]).encode()
        with mock.patch.object(B, '_call', return_value=body):
            self.assertEqual(B.fetch_links('https://s.example', SK, self.pk), [{'url': U, 'name': '', 'size': 3, 'ts': 7, 'pk': self.pk}])

    def test_supprimer(self):
        seen = []

        def opened(req, timeout=0):
            seen.append((req.method, req.full_url, req.headers['Authorization'][:6]))
            return mock.MagicMock()
        with mock.patch.object(B.urllib.request, 'urlopen', opened):
            self.assertEqual(B.delete_link(U, SK, self.pk), '')
        self.assertEqual(seen, [('DELETE', 'https://s.example/' + H, 'Nostr ')])
        for code, want in ((404, ''), (403, 'HTTP 403')):
            with mock.patch.object(B, '_call', side_effect=urllib.error.HTTPError(U, code, '', {}, None)):
                self.assertEqual(B.delete_link(U, SK, self.pk), want)
        self.assertTrue(B.delete_link('https://s.example/x', SK, self.pk))


if __name__ == '__main__':
    unittest.main()
