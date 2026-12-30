"""Podcasts : lecture des flux, adresses, abonnements : python -m unittest tests.test_podcasts"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import podcasts as P
from core.podcast_catalog import PODCAST_CATALOG


def item(title='Un', url='https://x.fr/1.mp3', extra='', kind='audio/mpeg') -> str:
    return f'<item><title>{title}</title><enclosure url="{url}" type="{kind}" length="1"/>{extra}</item>'


def feed(*items: str, head='<title>Mon podcast</title><itunes:author>Moi</itunes:author>') -> bytes:
    return f'<rss xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>{head}{"".join(items)}</channel></rss>'.encode()


class Podcasts(unittest.TestCase):
    def setUp(self):
        P._cache.clear()

    def one(self, *a, **k) -> dict:
        got = P.parse(feed(item(*a, **k)))['episodes']
        self.assertEqual(len(got), 1)
        return got[0]

    def test_flux(self):
        got = P.parse(feed(item(extra='<pubDate>Wed, 30 Dec 2026 10:00:00 +0100</pubDate><itunes:duration>1:02:03</itunes:duration><description>&lt;p&gt;Bon&lt;/p&gt; jour</description>')))
        self.assertEqual((got['name'], got['by']), ('Mon podcast', 'Moi'))
        e = got['episodes'][0]
        self.assertEqual((e['title'], e['url'], e['type'], e['seconds'], e['text']), ('Un', 'https://x.fr/1.mp3', 'audio/mpeg', 3723, 'Bon jour'))
        self.assertGreater(e['when'], 1_790_000_000)

    def test_mal_forme(self):
        self.assertEqual(self.one('Foot & rugby', 'https://x.fr/1.mp3?a=1&b=2')['url'], 'https://x.fr/1.mp3?a=1&b=2')

    def test_sans_son(self):
        for u, k in (('https://x.fr/1.jpg', 'image/jpeg'), ('javascript:alert(1)', 'audio/mpeg'), ('file:///etc/passwd', 'audio/mpeg'), ('https://x.fr/1.mp4', 'video/mp4')):
            self.assertEqual(P.parse(feed(item(url=u, kind=k)))['episodes'], [], u)
        self.assertEqual(self.one(url='https://x.fr/1.m4a', kind='')['type'], 'audio/mp4')

    def test_plus_recent_d_abord(self):
        d = '<pubDate>{} Dec 2026 10:00:00 +0000</pubDate>'
        got = P.parse(feed(item('vieux', extra=d.format('01')), item('neuf', extra=d.format('20'))))
        self.assertEqual([e['title'] for e in got['episodes']], ['neuf', 'vieux'])

    def test_flux_coupe(self):
        data = feed(*(item(str(i)) for i in range(50)))
        with mock.patch.object(P, 'MAX_BYTES', 2000):
            self.assertGreater(len(P.parse(data[:2000])['episodes']), 5)

    def test_durees(self):
        for s, n in (('90', 90), ('02:05', 125), ('1:00:00', 3600), ('90.5', 90), ('', 0), ('bientôt', 0), ('1:2:3:4', 0)):
            self.assertEqual(P._seconds(s), n, s)

    def test_compteurs_retires(self):
        end = 'https://cdn.x.fr/a/1.mp3?k=1'
        for pre in ('https://pdst.fm/e/', 'https://www.podtrac.com/pts/redirect.mp3/', 'https://podtrac.com/pts/redirect.mp3/pscrb.fm/rss/p/', 'https://chrt.fm/track/ABC/',
                    'https://pdst.fm/e/pscrb.fm/rss/p/mgln.ai/e/294/clrtpod.com/m/', 'https://prfx.byspotify.com/e/play.podtrac.com/npr-510318/', 'https://op3.dev/e/https://'):
            self.assertEqual(P.direct(pre + 'cdn.x.fr/a/1.mp3?k=1'), end, pre)
        for u in (end, 'https://pdst.fm/e/', 'https://media.x.fr/pdst.fm/e/cdn.x.fr/1.mp3'):
            self.assertEqual(P.direct(u), u)

    def test_abonnements(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(P.load(base), [])
            self.assertTrue(P.add(base, {'name': 'A', 'by': 'B', 'url': 'https://x.fr/f'}))
            self.assertFalse(P.add(base, {'name': 'A', 'by': 'B', 'url': 'https://x.fr/f'}))
            self.assertEqual(P.load(base), [{'name': 'A', 'by': 'B', 'url': 'https://x.fr/f'}])
            P.path(base).write_text(json.dumps([{'url': 'file:///x'}, 3, {'url': 'https://y.fr/f'}]), encoding='utf-8')
            self.assertEqual([r['name'] for r in P.load(base)], ['https://y.fr/f'])
            P.remove(base, 'https://y.fr/f')
            self.assertEqual(P.load(base), [])
            P.path(base).write_text('cassé', encoding='utf-8')
            self.assertEqual(P.load(base), [])

    def web(self, pages: dict):
        def get(url, limit=0):
            if url not in pages:
                raise OSError('404')
            return pages[url]
        return mock.patch.object(P, '_get', get)

    def test_adresse_directe(self):
        with self.web({'https://x.fr/f': feed(item())}):
            for a in ('https://x.fr/f', ' x.fr/f ', 'feed://x.fr/f', 'feed:https://x.fr/f'):
                self.assertEqual(P.resolve(a), {'name': 'Mon podcast', 'by': 'Moi', 'url': 'https://x.fr/f'}, a)

    def test_page_apple(self):
        q = 'https://itunes.apple.com/lookup?id=42&country=fr'
        with self.web({q: json.dumps({'results': [{'collectionName': 'A', 'feedUrl': 'https://x.fr/f'}]}).encode(), 'https://x.fr/f': feed(item())}):
            self.assertEqual(P.resolve('https://podcasts.apple.com/fr/podcast/truc/id42?i=1')['url'], 'https://x.fr/f')
        with self.web({q: json.dumps({'results': [{'collectionName': 'A'}]}).encode()}), self.assertRaisesRegex(P.PodcastError, 'private'):
            P.resolve('https://podcasts.apple.com/fr/podcast/truc/id42')

    def test_page_de_site(self):
        page = b'<!doctype html><html><head><link rel="alternate" type="application/rss+xml" href="/actu"><link href="/f?a=1&amp;b=2" type="application/rss+xml"></head><p>x<br>'
        with self.web({'https://x.fr/': page, 'https://x.fr/actu': b'<rss><channel><item><title>Texte</title></item></channel></rss>', 'https://x.fr/f?a=1&b=2': feed(item())}):
            self.assertEqual(P.resolve('https://x.fr/')['url'], 'https://x.fr/f?a=1&b=2')
            for a, code in (('https://x.fr/actu', 'feed'), ('https://rien.fr/', 'net'), ('https://', 'feed')):
                with self.assertRaisesRegex(P.PodcastError, code):
                    P.resolve(a)

    def test_recherche(self):
        rows = [{'collectionName': 'A', 'artistName': 'B', 'feedUrl': 'https://x.fr/f'}, {'collectionName': 'Sans flux'}, {'feedUrl': 'https://z.fr'}]
        with mock.patch.object(P, '_get', lambda *a: json.dumps({'results': rows}).encode()):
            self.assertEqual(P.search('a b'), ([{'name': 'A', 'by': 'B', 'url': 'https://x.fr/f'}], 1))
        with mock.patch.object(P, '_get', lambda *a: b'<html>'), self.assertRaisesRegex(P.PodcastError, 'net'):
            P.search('a')

    def test_catalogue(self):
        self.assertEqual(len(P._clean(PODCAST_CATALOG)), len(PODCAST_CATALOG))
        self.assertTrue(all(r['name'] and r['by'] and r['category'] for r in PODCAST_CATALOG))


if __name__ == '__main__':
    unittest.main()
