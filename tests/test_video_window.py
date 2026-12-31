"""Playing videos in the real window, offscreen, used with keys and clicks, without sound."""

import shutil
import sys
import time
import unittest
from pathlib import Path

import sandbox
from sandbox import folder, picture

import driver
import main
import recent
import selftest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

K, M = Qt.Key, Qt.KeyboardModifier
SAMPLES = selftest.samples()


class VideoWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.create_app()

    def setUp(self):
        (sandbox.HOME / "data" / "noctalia-viewer" / "state.json").unlink(missing_ok=True)
        recent.clear()
        self.dir = folder(self.id().split(".")[-1])
        self.win = main.create_window(self.app)
        self.win.resize(1200, 800)
        self.win.show()
        self.addCleanup(lambda: driver.close(self.win))

    def mixed(self):
        """A picture, a video, a picture."""
        paths = [str(self.dir / name) for name in ("1.png", "2.mp4", "3.png")]
        picture().save(paths[0])
        shutil.copy(SAMPLES["mp4"], paths[1])
        picture().save(paths[2])
        return paths

    def open(self, path):
        self.win.open(path)
        driver.shown(self.win, path)
        driver.wait(lambda: not self.win.jobs.waiting)

    def press(self, key, modifiers=M.NoModifier):
        QTest.keyClick(QApplication.focusWidget() or self.win, key, modifiers)

    def ended(self):
        driver.wait(lambda: self.win.film.position >= self.win.film.length - 1 > 0 and not self.win.film.playing)

    def test_a_video_plays_between_the_pictures(self):
        paths = self.mixed()
        self.open(paths[0])
        self.assertEqual(self.win.paths, paths)
        self.assertTrue(self.win.buttons["crop"].isVisible())
        self.assertFalse(self.win.buttons["play"].isVisible())
        self.press(K.Key_Right)
        driver.shown(self.win, paths[1])
        frames = []
        self.win.film.frame.connect(frames.append)
        driver.wait(lambda: len(frames) > 3)
        self.assertTrue(self.win.buttons["play"].isVisible() and not self.win.buttons["crop"].isVisible())
        self.ended()
        self.assertIsNotNone(self.win.canvas.film)  # the last frame stays
        self.assertEqual(self.win.time_label.text(), "0:01 / 0:01")
        self.press(K.Key_Space)  # again from the start
        driver.wait(lambda: self.win.film.playing and self.win.film.position < 600)
        self.press(K.Key_Right)
        driver.shown(self.win, paths[2])
        self.assertIsNone(self.win.film)
        self.press(K.Key_Space)  # still the next one for a picture
        driver.shown(self.win, paths[0])

    def test_pause_seek_and_sound(self):
        path = self.mixed()[1]
        self.open(path)
        video = self.win.film
        driver.wait(lambda: video.playing and video.position > 0)
        self.press(K.Key_Space)
        self.assertFalse(video.playing)
        held = video.position
        driver.pause(0.3)
        self.assertEqual(video.position, held)
        slider = self.win.position_slider
        QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() // 2, 15))
        driver.wait(lambda: abs(video.position - video.length / 2) < 120)
        self.assertFalse(video.playing)
        self.press(K.Key_Left, M.ShiftModifier)
        driver.wait(lambda: video.position == 0)
        self.press(K.Key_Right, M.ShiftModifier)
        driver.wait(lambda: video.position > video.length - 200)
        self.press(K.Key_M)
        self.assertTrue(video.audio.isMuted() and self.win.settings.values["muted"])
        volume = self.win.volume_slider
        QTest.mouseClick(volume, Qt.MouseButton.LeftButton, pos=QPoint(6, 15))
        self.assertEqual((video.audio.volume(), video.audio.isMuted(), self.win.settings.values["volume"]), (0, False, 0))
        driver.wait(lambda: '"volume": 0' in Path(self.win.settings.path).read_text())

    def test_a_seek_after_the_end_shows_a_frame(self):
        self.open(self.mixed()[1])
        self.ended()
        frames = []
        self.win.film.frame.connect(frames.append)
        self.win.film.seek(300)
        driver.wait(lambda: frames)
        driver.wait(lambda: abs(self.win.film.position - 300) < 150)

    def test_nothing_changes_the_file(self):
        path = self.mixed()[1]
        before = Path(path).read_bytes()
        self.open(path)
        for key, modifiers in ((K.Key_R, M.NoModifier), (K.Key_C, M.NoModifier), (K.Key_S, M.ControlModifier), (K.Key_W, M.NoModifier),
                               (K.Key_S, M.ControlModifier | M.ShiftModifier), (K.Key_C, M.ControlModifier), (K.Key_A, M.NoModifier)):
            self.press(key, modifiers)
        driver.pause(0.1)
        self.assertFalse(self.win.canvas.edit or self.win.canvas.crop or self.win.saving or self.win.question.isVisible())
        self.assertEqual(Path(path).read_bytes(), before)
        self.assertEqual(len(list(self.dir.iterdir())), 3)

    def test_trash_and_undo(self):
        paths = self.mixed()
        self.open(paths[1])
        self.press(K.Key_Delete)
        driver.shown(self.win, paths[2])
        self.assertFalse((self.dir / "2.mp4").exists())
        self.press(K.Key_Z, M.ControlModifier)
        driver.shown(self.win, paths[1])
        driver.wait(lambda: self.win.film.playing)

    def test_the_slideshow_waits_for_the_end(self):
        paths = self.mixed()
        self.win.settings.values["seconds"] = 1
        self.open(paths[1])
        start = time.monotonic()
        self.win.act("slideshow")
        self.win._hide_controls()
        self.win.wake()
        self.assertTrue(self.win.controls_shown)
        driver.shown(self.win, paths[2])
        self.assertGreater(time.monotonic() - start, 0.5)
        driver.shown(self.win, paths[0])
        driver.shown(self.win, paths[1])
        driver.wait(lambda: self.win.film.playing)
        self.press(K.Key_Escape)

    def test_it_fills_the_window_and_zooms(self):
        self.open(self.mixed()[1])
        canvas = self.win.canvas
        self.assertAlmostEqual(canvas.picture_rect().height(), canvas.height(), delta=1)
        self.press(K.Key_Z)
        self.assertEqual((canvas.zoom, canvas.fit), (1.0, False))
        self.press(K.Key_Z)
        self.assertTrue(canvas.fit and canvas.zoom > 5)

    def test_the_controls_fit_into_the_smallest_window(self):
        self.open(self.mixed()[1])
        for width in (420, 640, 1200):
            self.win.resize(width, 400)
            driver.pause(0.05)
            bar = self.win.bar.geometry()
            self.assertTrue(bar.left() >= 0 and bar.right() < width, (width, bar))

    def test_a_file_that_grows_is_not_started_again(self):
        path = self.mixed()[1]
        self.open(path)
        video = self.win.film
        with open(path, "ab") as out:
            out.write(bytes(10))
        driver.pause(0.6)
        self.assertIs(self.win.film, video)

    def test_details_previews_and_recent(self):
        paths = self.mixed()
        self.win.act("strip")
        self.win.act("details")
        self.open(paths[1])
        driver.wait(lambda: self.win.info and self.win.strip.images.get(paths[1]))
        rows = dict(self.win.detail_rows())
        self.assertEqual((rows["length"], rows["size"]), ("0:01", "64 × 48"))
        self.assertEqual(recent.paths(), [paths[1]])
        self.assertTrue((sandbox.HOME / "data" / "noctalia-viewer" / "recent").exists())

    def test_without_qt_multimedia(self):
        paths = self.mixed()
        known, sys.modules["player"] = sys.modules.get("player"), None
        self.addCleanup(lambda: sys.modules.update(player=known) if known else sys.modules.pop("player"))
        self.win.open(paths[1])
        driver.wait(lambda: self.win.failed and len(self.win.paths) == 3)
        self.assertIn("qt6-multimedia", self.win.message.text.text())
        self.press(K.Key_Right)
        driver.shown(self.win, paths[2])


if __name__ == "__main__":
    sandbox.run()
