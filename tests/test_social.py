"""Publications des réseaux sociaux : python -m unittest tests.test_social"""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import social as S, videos

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 50
POST = {'url': 'https://www.instagram.com/p/AbC/?igsh=1', 'by': 'zoé', 'text': 'Bonjour à tous\nsuite', 'video': True, 'images': []}


class Social(unittest.TestCase):
    def test_reseaux(self):
        for u, n in (('https://m.facebook.com/reel/1', 'Facebook'), ('https://vm.tiktok.com/ZM1/', 'TikTok'), ('https://twitter.com/a/status/1', 'X'),
                     ('https://notx.com/a/status/1', ''), ('https://x.com.evil.org/a/status/1', ''), ('file:///x.com', ''), ('pb://social', '')):
            self.assertEqual(S.network(u), n, u)
        for u in ('https://vm.tiktok.com/ZM1/', 'https://www.facebook.com/watch/?v=12', 'https://fb.watch/ab/', 'https://x.com/a/status/1',
                  'https://www.instagram.com/reel/Ab_-1/', 'https://www.facebook.com/permalink.php?story_fbid=1&id=2'):
            self.assertTrue(S.is_post(u), u)
        for u in ('https://x.com/home', 'https://www.facebook.com/', 'https://www.instagram.com/zoe/', 'https://www.tiktok.com/foryou'):
            self.assertFalse(S.is_post(u), u)

    def test_adresse_sans_suivi(self):
        self.assertEqual(S.clean('https://www.facebook.com/watch/?v=12&__cft__=zz#a'), 'https://www.facebook.com/watch/?v=12')
        self.assertIn('name=orig', S.big('https://pbs.twimg.com/media/A?format=jpg&name=small'))

    def test_page_non_fiable(self):
        p = S.read({'url': 'https://evil.org/status/1', 'by': 5, 'text': None, 'images': [{'u': 'http://a/b.jpg'}, {'u': 'https://a/"x'}, 3, {'u': 'https://a/b.jpg'}, {'u': 'https://a/b.jpg'}]}, 'https://x.com/a/status/1')
        self.assertEqual(p['url'], 'https://x.com/a/status/1')
        self.assertEqual([x['url'] for x in p['images']], ['https://a/b.jpg'])
        self.assertEqual((p['by'], p['text']), ('a', ''))
        self.assertEqual(S.read([], 'https://x.com/home')['by'], '')
        self.assertEqual(S.read({}, 'https://www.tiktok.com/@lea.b/video/71')['by'], 'lea.b')

    def test_video_reconnue_par_l_adresse(self):
        for u, v in (('https://www.tiktok.com/@a/video/71', True), ('https://www.facebook.com/reel/1', True), ('https://www.instagram.com/p/Ab/', False), ('https://www.tiktok.com/@a/photo/7', False)):
            self.assertEqual(S.read({}, u)['video'], v, u)

    def test_message_du_lecteur(self):
        self.assertEqual(S.read({'text': 'Nous rencontrons des problèmes pour lire cette vidéo.'}, 'https://www.facebook.com/reel/1')['text'], '')

    def test_autre_site(self):
        p = S.read_page({'title': 'Un film - YouTube', 'images': [{'u': 'https://a/b.jpg'}]}, 'https://www.youtube.com/watch?v=aircAruvnKk&list=PL1', 'Texte')
        self.assertEqual((p['url'], p['net'], p['video'], p['post']), ('https://www.youtube.com/watch?v=aircAruvnKk', 'youtube.com', True, True))
        self.assertEqual(S.name(p), 'youtube.com - Un film - YouTube')
        p = S.read_page({}, 'https://journal.fr/a?id=3', 'Texte')
        self.assertEqual((p['url'], p['video'], p['text']), ('https://journal.fr/a?id=3', False, 'Texte'))

    def test_image_du_reseau_local_refusee(self):
        with mock.patch.object(S, '_open') as o:
            self.assertEqual(S._image('https://127.0.0.1/a.png'), (b'', ''))
            o.assert_not_called()

    def test_nom_et_texte(self):
        p = S.read(POST, POST['url'])
        self.assertEqual(S.name(p), 'Instagram - zoé - Bonjour à tous')
        self.assertIn('https://www.instagram.com/p/AbC/\n\nBonjour à tous\nsuite', S.document(p))
        self.assertLessEqual(len(S.name({**p, 'text': '🐸' * 200}).encode()), 110)

    def test_cookies_du_seul_site(self):
        c = [{'name': 's', 'value': 'v', 'domain': '.instagram.com', 'path': '/', 'secure': True}, {'name': 'b', 'value': 'SECRET', 'domain': '.banque.fr', 'path': '/'},
             {'name': 'n', 'value': 'SECRET', 'domain': 'notinstagram.com', 'path': '/'}]
        f = S.cookie_file(c, POST['url'])
        try:
            text = Path(f).read_text()
            self.assertIn('.instagram.com\tTRUE\t/\tTRUE', text)
            self.assertNotIn('SECRET', text)
            if os.name == 'posix':
                self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        finally:
            os.unlink(f)
        self.assertEqual(S.cookie_file(c[1:], POST['url']), '')

    def test_enregistrer_sans_remplacer(self):
        p, jars = S.read(POST, POST['url']), []

        def fake(url, fmt, out, name='', cookies=''):
            jars.append(cookies)
            Path(out, f'{name}.{fmt}').write_bytes(b'new')
        with tempfile.TemporaryDirectory() as d, mock.patch.object(videos, 'download_media', fake):
            old = Path(d, S.name(p) + '.mp4')
            old.write_bytes(b'old')
            got = S.save_media(p, 'mp4', Path(d), [{'name': 's', 'value': 'v', 'domain': '.instagram.com', 'path': '/'}])
            self.assertEqual(old.read_bytes(), b'old')
            self.assertEqual([x.name for x in got], [S.name(p) + ' (2).mp4'])
            self.assertFalse(os.path.exists(jars[0]))
            self.assertEqual(len(list(Path(d).iterdir())), 2)       # dossier temporaire effacé
            with mock.patch.object(videos, 'download_media', side_effect=RuntimeError('x')), self.assertRaises(RuntimeError):
                S.save_media(p, 'mp4', Path(d))
            self.assertEqual(len(list(Path(d).iterdir())), 2)
            self.assertEqual(S.write_new(Path(d), old.name, PNG).name, S.name(p) + ' (3).mp4')

    def test_erreurs(self):
        self.assertEqual(S.why('ERROR: [twitter] 1: No video could be found in this tweet'), 'none')
        self.assertEqual(S.why('Account authentication is required. Use --cookies'), 'login')
        self.assertEqual(S.why('HTTP Error 400: Bad Request on webpage'), 'other')


if __name__ == '__main__':
    unittest.main()
