"""Livres protégés .epubx : python -m unittest tests.test_epubx"""
import base64, io, json, tempfile, unittest, zipfile
from pathlib import Path

from core import books as B, epubx as X, nostr, nostr_nip as N, nostr_nip44 as N44

V = json.loads((Path(__file__).parent / 'data/epubx-v2.json').read_text(encoding='utf-8'))


def epub() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr('a.xhtml', '<html><body><p>Le texte secret du livre.</p></body></html>')
        z.writestr('c.opf', '<package><metadata><title>Mon livre</title><creator>Une autrice</creator></metadata><manifest>'
                            '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/></spine></package>')
    return b.getvalue()


def seal(clear: bytes, npub: str) -> bytes:
    """Petit écrivain d'essai : un seul emplacement nip44."""
    import os, struct
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pub, (spriv, spub) = N.pubhex_from_npub(npub), N.keypair_hex()
    key, nonce = os.urandom(32), os.urandom(12)
    h = json.dumps({'format': 'epubx', 'version': 2, 'alg': 'AES-256-GCM', 'curve': 'secp256k1', 'recipient': npub, 'recipient_pubkey': pub,
                    'nonce': base64.b64encode(nonce).decode(), 'key_slots': [{'type': 'nip44', 'sender_pubkey': spub,
                    'ciphertext': N44.encrypt(spriv, pub, 'epubx:v2:cek:' + key.hex())}]}).encode()
    return X.MAGIC + struct.pack('>I', len(h)) + h + AESGCM(key).encrypt(nonce, clear, h)


class Vectors(unittest.TestCase):
    def test_valid(self):
        for v in V['valid']:
            with self.subTest(v['name']):
                self.assertEqual(X.decrypt(base64.b64decode(v['file_base64']), lambda _p: v['priv'])[0], base64.b64decode(v['plaintext_base64']))

    def test_invalid(self):
        n = 0
        for v in V['invalid']:
            if 'SIGNER_NOT_SUPPORTED' in v['expect_error_codes']:
                continue            # propre aux signataires
            with self.subTest(v['name']), self.assertRaises(X.EpubxError) as e:
                priv = v.get('decrypt_with_private_key_hex') or v.get('signer_private_key_hex') or ''
                X.decrypt(base64.b64decode(v['file_base64']), lambda _p: priv)
            self.assertIn(e.exception.code, v['expect_error_codes'], v['name'])
            n += 1
        self.assertGreaterEqual(n, 18)


class Shelf(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        (self.base / 'profiles/default').mkdir(parents=True)
        self.other, self.buyer = nostr.create_identity('Autre'), nostr.create_identity('Acheteur')
        self.file = self.base / 'livre.epubx'
        self.file.write_bytes(seal(epub(), self.buyer.npub))

    def save(self, *ids):
        nostr.save_identity_store(self.base, nostr.IdentityStore(active_id=self.other.id, identities=list(ids)))

    def test_opens_with_any_account(self):
        self.save(self.other, self.buyer)       # l'acheteur n'est pas le compte actif
        lib = B.Library(self.base)
        it = lib.add_file(self.file)
        self.assertEqual((it['title'], it['buyer'], lib.file(it).suffix), ('Mon livre', self.buyer.npub, '.epubx'))
        again = B.Library(self.base)
        self.assertIn('secret', again.open(again.items[0]).chapter(0)['html'])
        for f in self.base.rglob('*'):          # rien en clair sur le disque
            if f.is_file():
                self.assertNotIn(b'c.opf', f.read_bytes(), f)

    def test_wrong_account_says_which(self):
        self.save(self.other)
        with self.assertRaises(B.BookError) as e:
            B.Library(self.base).add_file(self.file)
        self.assertIn(X.short(self.buyer.npub), str(e.exception))

    def test_closed_to_everything_else(self):
        self.save(self.other, self.buyer)
        with self.assertRaises(B.BookError):    # IA, mémoire, conversions
            B.open_book(self.file)


if __name__ == '__main__':
    unittest.main()
