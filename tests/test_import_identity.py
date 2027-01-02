# SPDX-License-Identifier: AGPL-3.0-or-later
"""Importer une clé ajoute un compte et ne remplace jamais celle d'un autre."""
import tempfile
import unittest
from pathlib import Path

from core import nostr as N


class ImportIdentity(unittest.TestCase):
    def setUp(self):
        self.store = N.IdentityStore(active_id='', identities=[])
        self.first = N.create_identity('Premier')
        N.upsert_identity(self.store, self.first)
        self.key = N.create_identity('Téléphone').nsec

    def test_adds_without_replacing(self):
        before = (self.first.id, self.first.npub, self.first.nsec)
        ident, added = N.import_identity(self.store, ' ' + self.key + '\n', 'Mon téléphone')
        self.assertTrue(added)
        self.assertEqual(len(self.store.identities), 2)
        self.assertEqual((self.first.id, self.first.npub, self.first.nsec), before)
        self.assertEqual((ident.name, ident.nsec), ('Mon téléphone', self.key))
        self.assertEqual(self.store.active_id, self.first.id)

    def test_twice_gives_one_account(self):
        N.import_identity(self.store, self.key)
        self.assertFalse(N.import_identity(self.store, self.key)[1])
        self.assertEqual(len(self.store.identities), 2)

    def test_bad_key(self):
        for bad in ('', 'nsec1abc', self.first.npub):
            with self.assertRaises(ValueError):
                N.import_identity(self.store, bad)
        self.assertEqual(len(self.store.identities), 1)

    def test_replaced_key_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            N.save_identity_store(base, self.store)
            N.save_identity_store(base, self.store)
            folder = N.identities_path(base).parent
            self.assertEqual(list(folder.glob('identities.backup-*')), [])
            old = self.first.npub
            other = N.create_identity('x')
            self.first.npub, self.first.nsec = other.npub, other.nsec
            N.save_identity_store(base, self.store)
            kept = list(folder.glob('identities.backup-*'))
            self.assertEqual(len(kept), 1)
            self.assertIn(old, kept[0].read_text(encoding='utf-8'))
            self.assertNotIn('nsec1', kept[0].read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
