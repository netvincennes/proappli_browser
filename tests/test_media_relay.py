"""Serveurs acceptés par le relais vidéo : python -m unittest tests.test_media_relay"""
import unittest

try:
    import gi
    gi.require_version('WebKit2', '4.1')
    from ui_linux.media_relay import allowed
except (ImportError, ValueError):      # WebKitGTK absent (Windows, Mac)
    allowed = None


@unittest.skipUnless(allowed, 'WebKitGTK absent')
class Relay(unittest.TestCase):
    def test_hosts(self):
        for ok in ('https://r1.googlevideo.com/x', 'https://manifest.video-cdn.divulg.org/a.m3u8', 'https://d.video-cdn.divulg.org:443/a'):
            self.assertTrue(allowed(ok), ok)
        for bad in ('http://d.video-cdn.divulg.org/a', 'https://evilvideo-cdn.divulg.org/', 'https://api.divulg.org/', 'https://d.video-cdn.divulg.org.evil.fr/',
                    'https://d.video-cdn.divulg.org:8443/', 'https://127.0.0.1/', 'file:///etc/passwd'):
            self.assertFalse(allowed(bad), bad)


if __name__ == '__main__':
    unittest.main()
