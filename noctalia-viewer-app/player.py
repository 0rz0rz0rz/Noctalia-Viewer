"""Plays videos and songs with Qt Multimedia. Only imported when one is shown: pictures should not wait for it.

The canvas draws every frame as a QImage, so zoom, fullscreen and the controls work as they do with a picture.
"""

import concurrent.futures

import shiboken6
from PySide6.QtCore import QEventLoop, QLoggingCategory, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudio, QAudioBufferOutput, QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoSink

import folder
import loader

LOADING, FIRST_FRAME = 8000, 2500  # ms to wait at most

QLoggingCategory.setFilterRules("qt.multimedia.*.info=false")  # it would print the names of the files

# One thread for all first looks at a file: each thread that turns frames into images keeps a graphics context of its own.
_grabber = concurrent.futures.ThreadPoolExecutor(1)


def first_frame(path):
    """(QImage, length in ms). Called by the loader's workers."""
    def loaded(player):
        size = player.metaData().value(QMediaMetaData.Key.Resolution)
        if not player.hasVideo():
            return loader.LoadError("error.no_video")
        if size and size.width() * size.height() * 4 > loader.allowed_mb() << 20:
            return loader.LoadError("error.huge", width=size.width(), height=size.height())
        return None  # wait for the frame

    def found(frame, player):
        image = frame.toImage()
        if image.isNull():
            raise loader.LoadError("error.video")
        return image, player.duration()
    return _grabber.submit(_grab, path, loaded, found, "error.video").result()


def song_tags(path):
    """({"title", "artist", "album", "cover": QImage}, length in ms), with only the tags that are there."""
    key = QMediaMetaData.Key

    def loaded(player):  # then wait for the first sound: FFmpeg takes many a file for a song
        return None if player.hasAudio() else loader.LoadError("error.song")

    def found(_, player):
        data, tags = player.metaData(), {}
        for name, one in (("title", key.Title), ("artist", key.ContributingArtist), ("album", key.AlbumTitle), ("cover", key.CoverArtImage)):
            value = data.value(one)
            value = ", ".join(value) if isinstance(value, list) else value
            if value and not (isinstance(value, QImage) and value.isNull()):
                tags[name] = value
        return tags, player.duration()
    return _grabber.submit(_grab, path, loaded, found, "error.song").result()


def _grab(path, loaded, convert, error):
    """Open a file and wait for its first frame, or the first sound of a song. loaded(player) can give an error before that."""
    player, sink, sound, loop, found = QMediaPlayer(), QVideoSink(), QAudioBufferOutput(), QEventLoop(), []
    status = QMediaPlayer.MediaStatus

    def finish(result):
        if not found:
            found.append(result)
        loop.quit()

    def arrived(frame):
        if frame.isValid() and not found:
            finish(frame)

    def status_changed(now):
        if now == status.LoadedMedia:
            timer.start(FIRST_FRAME)
            result = loaded(player)
            if result is not None:
                finish(result)
        elif now in (status.InvalidMedia, status.EndOfMedia):
            finish(loader.LoadError(error))
    timer = QTimer(singleShot=True)
    timer.timeout.connect(lambda: finish(loader.LoadError(error)))
    player.setVideoSink(sink)
    sink.videoFrameChanged.connect(arrived)
    if folder.is_song(path):
        player.setAudioBufferOutput(sound)
        sound.audioBufferReceived.connect(arrived)
    player.mediaStatusChanged.connect(status_changed)
    player.errorOccurred.connect(lambda *_: finish(loader.LoadError(error)))
    timer.start(LOADING)
    player.setSource(QUrl.fromLocalFile(path))
    player.play()  # silent, without an audio output
    if not found:
        loop.exec()
    timer.stop()
    try:
        if isinstance(found[0], loader.LoadError):
            raise found[0]
        return convert(found[0], player)
    finally:
        player.stop()
        for thing in (player, sink, sound, timer, loop):  # now: Python might do it later in another thread, which Qt doesn't allow
            shiboken6.delete(thing)


class Player(QObject):
    """One playing video or song. Has the `frame` and `stop` of an Animation."""

    frame = Signal(object)  # QImage
    changed = Signal()      # playing or not, or the length
    moved = Signal()        # the position
    ended = Signal()
    broken = Signal()       # it can't be opened any more

    def __init__(self, path, volume, muted, parent=None):
        super().__init__(parent)
        self.path, self.stopped, self.waiting = path, False, False
        self.player, self.sink, self.audio = QMediaPlayer(self), QVideoSink(self), QAudioOutput(self)
        self.set_volume(volume, muted)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._arrived)
        self.player.playbackStateChanged.connect(self._tell)
        self.player.durationChanged.connect(self._tell)
        self.player.positionChanged.connect(lambda _: self.stopped or self.moved.emit())
        self.player.mediaStatusChanged.connect(self._status)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    @property
    def playing(self):
        return not self.stopped and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def length(self):
        return self.player.duration()

    @property
    def position(self):
        return min(self.player.position(), self.length)

    def set_volume(self, percent, muted):
        """The ear hears loudness logarithmically, so the slider is, too."""
        scale = QAudio.VolumeScale
        self.audio.setVolume(QAudio.convertVolume(percent / 100, scale.LogarithmicVolumeScale, scale.LinearVolumeScale))
        self.audio.setMuted(muted)

    def play(self):
        self.player.play()  # from the start when it was at the end

    def toggle(self):
        if self.playing:
            self.player.pause()
        else:
            self.play()

    def seek(self, position):
        if self.length <= 0:  # still loading
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
            self.player.pause()  # at the end; a stopped player shows no new frame
        self.player.setPosition(max(0, min(position, self.length)))

    def stop(self):
        self.stopped = True
        self.player.stop()

    def _tell(self, *_):
        if not self.stopped:
            self.changed.emit()

    def _status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia and not self.stopped:
            self.ended.emit()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia and not self.stopped:
            self.broken.emit()

    def _arrived(self, frame):
        """When drawing takes longer than a frame lasts, skip to the newest one, or the picture would lag behind the sound."""
        if frame.isValid() and not self.waiting:
            self.waiting = True
            QTimer.singleShot(0, self._show)

    def _show(self):
        self.waiting = False
        if not self.stopped:
            image = self.sink.videoFrame().toImage()
            if not image.isNull():  # the empty frame after the end: keep the last one
                self.frame.emit(image)


class StayAwake:
    """Asks the desktop not to dim or lock the screen while a video plays.

    The request ends with the connection it came over, so it gets one of its own. PySide can't send the unsigned number
    that would end it otherwise.
    """

    NAME = "noctalia-viewer-video"

    def __init__(self):
        self.wanted = False

    def set(self, wanted):
        if wanted == self.wanted:
            return
        from PySide6.QtDBus import QDBusConnection, QDBusMessage
        self.wanted = wanted
        if wanted:
            message = QDBusMessage.createMethodCall("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                                                    "org.freedesktop.ScreenSaver", "Inhibit")
            message.setArguments(["noctalia-viewer", "Playing a video"])
            QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, self.NAME).asyncCall(message)
        else:
            QDBusConnection.disconnectFromBus(self.NAME)
