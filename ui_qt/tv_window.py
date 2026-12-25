"""Lecteur de télévision en direct de la version Qt : Qt WebEngine ne lit pas la vidéo H.264, Qt Multimedia (FFmpeg) oui."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class TvWindow(QWidget):
    def __init__(self, tr, announce):
        super().__init__(None)
        self.tr2, self.announce, self.failed, self.ended = tr, announce, None, None
        self.resize(960, 600)
        self.video = QVideoWidget(self)
        self.video.setMinimumHeight(120)
        self.info = QLabel('')
        self.sound = QPushButton(tr('Couper le son (M)', 'Mute (M)'))
        full = QPushButton(tr('Plein écran (F)', 'Full screen (F)'))
        close = QPushButton(tr('Fermer (Échap)', 'Close (Esc)'))
        self.bar = QWidget(self)
        row = QHBoxLayout(self.bar)
        row.addWidget(self.info, 1)
        for b, fn in ((self.sound, self.mute), (full, self.full), (close, self.close)):
            b.clicked.connect(fn)
            row.addWidget(b)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.video, 1)
        box.addWidget(self.bar)
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.errorOccurred.connect(lambda *_a: self._fail())
        self.player.mediaStatusChanged.connect(self._status)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._fail)
        for key, fn in (('F', self.full), ('F11', self.full), ('M', self.mute), ('Escape', self.escape)):
            QShortcut(QKeySequence(key), self, activated=fn)

    def play(self, name: str, url: str, failed, ended=None) -> None:
        """ended : fichier de l'utilisateur (et non une chaîne en direct), appelé à la fin."""
        self.failed = self.ended = None         # l'arrêt du précédent ne compte pas comme une fin
        self.player.stop()
        self.failed, self.ended = failed, ended
        self.setWindowTitle(name + ' — Private Browser')
        self.info.setText(name + ' : ' + self.tr2('connexion…', 'connecting…'))
        self.name = name
        self.player.setSource(QUrl(url))
        self.show()
        self.raise_()
        self.activateWindow()
        self.player.play()
        self.timer.start(20000)

    def _status(self, st) -> None:
        S = QMediaPlayer.MediaStatus
        if st in (S.BufferedMedia, S.BufferingMedia) and self.timer.isActive():
            self.timer.stop()
            self.info.setText(self.name)
            self.announce(self.name + ('' if self.ended else self.tr2(' : en direct', ': live')))
        elif st == S.EndOfMedia and self.ended:
            self.timer.stop()
            fn, self.failed, self.ended = self.ended, None, None
            QTimer.singleShot(0, fn)
        elif st in (S.InvalidMedia, S.EndOfMedia):
            self._fail()

    def _fail(self) -> None:
        self.timer.stop()
        fn, self.failed = self.failed, None
        if fn:
            self.info.setText(self.name + ' : ' + self.tr2('ne répond pas', 'not responding'))
            QTimer.singleShot(0, fn)            # essaie le flux suivant de la chaîne

    def mute(self) -> None:
        self.audio.setMuted(not self.audio.isMuted())
        self.sound.setText(self.tr2('Remettre le son (M)', 'Unmute (M)') if self.audio.isMuted() else self.tr2('Couper le son (M)', 'Mute (M)'))

    def full(self) -> None:
        on = not self.isFullScreen()
        self.bar.setVisible(not on)
        self.showFullScreen() if on else self.showNormal()

    def escape(self) -> None:
        self.full() if self.isFullScreen() else self.close()

    def closeEvent(self, ev) -> None:
        self.failed = self.ended = None
        self.timer.stop()
        self.player.stop()
        self.player.setSource(QUrl())
        super().closeEvent(ev)
