"""Transcription des fichiers : python -m unittest tests.test_transcription"""
import io
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from core import transcribe as T, videotext


class Transcription(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def test_lignes(self):
        self.assertEqual(T.parse('22.630 -- 24.172: les Champs - Élysées .'), (22.63, 'les Champs-Élysées.'))
        for x in ('', 'Started!', '1.0 -- 2.0:  ', 'num threads: 2'):
            self.assertIsNone(T.parse(x))
        self.assertIn('**00:00** Un. Deux.', videotext.markdown([(0.9, 'Un.'), (4, 'Deux.')]))

    def test_fichiers_gardes(self):
        for p, want in (('s/bin/sherpa-onnx-vad-with-offline-asr', 'bin/sherpa-onnx-vad-with-offline-asr'), ('s/bin/sherpa-onnx', ''), ('s/include/a/b.h', ''), ('s/../../x', '')):
            self.assertEqual(T._engine_file(p), want)
        for p, want in (('./m/model.int8.onnx', 'model.int8.onnx'), ('m/tokens.txt', 'tokens.txt'), ('m/test_wavs/a.wav', '')):
            self.assertEqual(T._model_file(p), want)

    def test_archive(self):
        a = self.d / 'a.tar.bz2'
        with tarfile.open(a, 'w:bz2') as t:
            for n in ('s/bin/sherpa-onnx-vad-with-offline-asr', 's/bin/autre', '../dehors'):
                i = tarfile.TarInfo(n)
                i.size = 3
                t.addfile(i, io.BytesIO(b'abc'))
        T._take(a, self.d / 'moteur', T._engine_file)
        self.assertEqual([p.name for p in (self.d / 'moteur').rglob('*') if p.is_file()], ['sherpa-onnx-vad-with-offline-asr'])

    def test_a_telecharger(self):
        with mock.patch.object(T.speech, '_share', return_value=self.d), mock.patch.object(T, '_build', return_value=('x', 40_000_000, 'y')):
            self.assertEqual(T.missing(), 144)
            m = self.d / 'private-browser-transcription'
            for f in ('modele/model.int8.onnx', 'modele/tokens.txt', 'modele/silero_vad.onnx', T._program().relative_to(m).as_posix()):
                (m / f).parent.mkdir(parents=True, exist_ok=True)
                (m / f).write_bytes(b'x')
            self.assertEqual(T.missing(), 0)

    def test_sous_titres_a_cote(self):
        (self.d / 'film.mp4').write_bytes(b'')
        self.assertEqual(T.subtitles(self.d / 'film.mp4'), [])
        (self.d / 'film.fr.srt').write_text('1\n00:00:01,000 --> 00:00:02,000\nBonjour\n', 'utf-8')
        (self.d / 'filmographie.srt').write_text('1\n00:00:01,000 --> 00:00:02,000\nNon\n', 'utf-8')
        self.assertEqual(T.subtitles(self.d / 'film.mp4'), [(1.0, 'Bonjour')])

    @unittest.skipUnless(T.videos.ffmpeg_path(), 'ffmpeg absent')
    def test_fichier_illisible(self):
        (self.d / 'a.mp3').write_bytes(b'pas du son')
        with self.assertRaises(OSError):
            T.run(self.d / 'a.mp3', lambda _p: None, threading.Event())


if __name__ == '__main__':
    unittest.main()
