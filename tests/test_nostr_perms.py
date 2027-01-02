# SPDX-License-Identifier: AGPL-3.0-or-later
"""Droits des sites sur le compte Nostr, et échanges NIP-04 / NIP-44."""
import tempfile
import unittest
from pathlib import Path

from core import nostr_nip04, nostr_nip44, nostr_perms as P
from core.nostr_nip import keypair_nip19


class Perms(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.base = Path(self._d.name)
        self.addCleanup(self._d.cleanup)

    def test_rights_are_separate(self):
        P.allow(self.base, 'exemple.org', 'identity')
        self.assertTrue(P.allowed(self.base, 'exemple.org', 'identity'))
        for right in ('sign', 'encrypt', 'decrypt'):
            self.assertFalse(P.allowed(self.base, 'exemple.org', right))
        self.assertFalse(P.allowed(self.base, 'autre.org', 'identity'))

    def test_old_always_never_opens_messages(self):
        path = P.perms_path(self.base)
        path.parent.mkdir(parents=True)
        path.write_text('{"exemple.org": "always"}', encoding='utf-8')
        self.assertEqual(P.load(self.base), {'exemple.org': {'identity', 'sign'}})
        P.allow(self.base, 'exemple.org', 'decrypt')
        self.assertEqual(P.load(self.base)['exemple.org'], {'identity', 'sign', 'decrypt'})

    def test_revoke_and_bad_input(self):
        P.allow(self.base, 'exemple.org', 'sign')
        P.allow(self.base, 'pb', 'sign')
        P.allow(self.base, '', 'sign')
        P.allow(self.base, 'exemple.org', 'tout')
        self.assertEqual(P.load(self.base), {'exemple.org': {'sign'}})
        P.revoke(self.base, 'exemple.org')
        self.assertEqual(P.load(self.base), {})
        P.perms_path(self.base).write_text('[abîmé', encoding='utf-8')
        self.assertEqual(P.load(self.base), {})

    def test_messages_both_ways(self):
        (_, _, sk1, pk1), (_, _, sk2, pk2) = keypair_nip19(), keypair_nip19()
        for mod in (nostr_nip04, nostr_nip44):
            for text in ('a', 'Été à Paris 🗼', 'x' * 5000):
                self.assertEqual(mod.decrypt(sk2, pk1, mod.encrypt(sk1, pk2, text)), text)


if __name__ == '__main__':
    unittest.main()
