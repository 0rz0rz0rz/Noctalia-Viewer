"""Plays animated pictures (GIF, WebP, AVIF, APNG): a thread decodes one frame ahead, so the window never waits."""

import threading

from PySide6.QtCore import QObject, QTimer, Signal

import loader


class Animation(QObject):
    frame = Signal(object)  # QImage
    _ready = Signal(object, int)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path, self.stopped = path, False
        self.next, self.due = None, True
        self.go = threading.Semaphore(1)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self._time_up)
        self._ready.connect(self._decoded)
        threading.Thread(target=self._decode, daemon=True).start()

    def stop(self):
        self.stopped = True
        self.timer.stop()
        self.go.release()

    def _decode(self):
        rounds, shown = None, 0
        try:
            while not self.stopped:
                reader = loader.make_reader(self.path)
                if rounds is None:
                    rounds = reader.loopCount()  # -1: forever
                frames = 0
                while True:
                    self.go.acquire()
                    if self.stopped:
                        return
                    image = reader.read()
                    if image.isNull():
                        self.go.release()
                        break
                    frames += 1
                    delay = reader.nextImageDelay()
                    self._ready.emit(loader.to_screen(image), delay if delay > 10 else 100)  # like browsers do
                shown += 1
                if frames < 2 or (rounds >= 0 and shown > rounds):
                    return
        except (loader.LoadError, RuntimeError):  # the file is gone, or the window is
            return

    def _decoded(self, image, delay):
        if self.stopped:
            return
        self.next = (image, delay)
        if self.due:
            self._show()

    def _show(self):
        (image, delay), self.next = self.next, None
        self.due = False
        self.timer.start(delay)
        self.frame.emit(image)
        self.go.release()

    def _time_up(self):
        self.due = True
        if self.next:
            self._show()
