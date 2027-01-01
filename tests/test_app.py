"""The real window, offscreen, used with keys and clicks on generated pictures."""

import json
import os
import stat
import subprocess
import sys
import unittest

import sandbox
from sandbox import Image, corners, exif, folder, picture

import driver
import instance
import main
import recent
import save
import window
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt, QUrl
from PySide6.QtGui import QDropEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

K, M = Qt.Key, Qt.KeyboardModifier
CTRL, SHIFT = M.ControlModifier, M.ShiftModifier
UPRIGHT, RIGHT = ["red", "green", "blue", "yellow"], ["blue", "red", "yellow", "green"]

BIN = folder("bin")
(BIN / "noctalia").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{sandbox.HOME}/noctalia-called"\ncase "$*" in *refuse*) echo "error: no"; exit 1;; esac\n')
(BIN / "noctalia").chmod(0o755)
os.environ["PATH"] = f"{BIN}:{os.environ['PATH']}"


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.create_app()

    def setUp(self):
        self.state = sandbox.HOME / "data" / "noctalia-viewer" / "state.json"
        self.state.unlink(missing_ok=True)
        recent.clear()
        self.dir = folder(self.id().split(".")[-1])
        self.win = main.create_window(self.app)
        self.win.resize(1200, 800)  # the offscreen screen is small
        self.win.show()
        self.addCleanup(lambda: driver.close(self.win))

    def test_the_window_fits_on_small_screens(self):
        big, laptop, small = QSize(1920, 1200), QSize(1366, 768), QSize(1280, 720)
        self.assertEqual(window.start_size([big]), QSize(1200, 800))
        self.assertEqual(window.start_size([laptop]), QSize(1161, 652))
        self.assertEqual(window.start_size([big, small]), QSize(1088, 612))
        self.assertEqual(window.start_size([]), QSize(1200, 800))
        other = main.create_window(self.app)
        self.addCleanup(lambda: driver.close(other))
        room = QApplication.primaryScreen().availableSize()
        self.assertTrue(other.width() < room.width() and other.height() < room.height())

    def album(self, count=3, name="{}.jpg", size=(1600, 1200)):
        paths = [str(self.dir / name.format(n)) for n in range(1, count + 1)]
        for path in paths:
            picture(*size).save(path, quality=95, exif=exif(1))
        return paths

    def open(self, path):
        self.win.open(path)
        driver.shown(self.win, path)
        driver.settled(self.win)

    def press(self, key, modifiers=M.NoModifier):
        QTest.keyClick(QApplication.focusWidget() or self.win, key, modifiers)

    def saved(self):
        driver.wait(lambda: not self.win.saving)

    def answer(self, text):
        question = self.win.question
        driver.wait(question.isVisible)
        self.assertIn(text, [answer[0] for answer in question.answers])
        question.answer([answer[0] for answer in question.answers].index(text))

    def look(self, path):
        return save.decode(save.read_bytes(path))

    def screen(self):
        return self.win.canvas.grab().toImage()

    def on_screen(self):
        """The colors in the four quarters of the picture as drawn."""
        self.win.canvas.update()
        area = self.win.canvas.picture_rect().toRect()
        return corners(self.win.canvas.grab(area).toImage())

    # -- opening and moving
    def test_the_arrow_keys_move_in_natural_order_and_around(self):
        paths = self.album(12, "p{}.jpg", (80, 60))
        self.open(paths[1])
        self.assertEqual(self.win.place_label.text(), "2 of 12")
        for key, wanted in ((K.Key_Right, 2), (K.Key_Left, 1), (K.Key_Left, 0), (K.Key_Left, 11), (K.Key_Right, 0), (K.Key_End, 11),
                            (K.Key_Home, 0), (K.Key_Space, 1), (K.Key_Backspace, 0)):
            self.press(key)
            driver.shown(self.win, paths[wanted])
        self.assertIn("p1.jpg", self.win.windowTitle())

    def test_the_neighbors_are_ready_before_they_are_asked_for(self):
        paths = self.album(6)
        self.open(paths[2])
        driver.wait(lambda: set(self.win.previews) == {paths[1], paths[2], paths[3], paths[4]})
        self.win.act("next")
        self.assertEqual(self.win.canvas.picture.path, paths[3])  # at once, without a worker

    def test_a_folder_a_drop_and_an_empty_folder(self):
        paths = self.album(2)
        self.win.open(str(self.dir))
        driver.shown(self.win, paths[0])
        self.win.open(str(folder("nothing-in-here")))
        driver.wait(lambda: self.win.message.isVisible())
        self.assertEqual(self.win.message.title.text(), "No pictures, videos or songs in this folder")
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(paths[1])])
        event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, data, Qt.MouseButton.LeftButton, M.NoModifier)
        self.win.dropEvent(event)
        self.assertEqual(event.dropAction(), Qt.DropAction.CopyAction)
        driver.shown(self.win, paths[1])

    def test_five_thousand_pictures(self):
        import time
        first = self.album(1, "{}.jpg", (80, 60))[0]
        data = save.read_bytes(first)
        for n in range(2, 5001):
            (self.dir / f"{n}.jpg").write_bytes(data)
        self.win.act("strip")
        start = time.monotonic()
        self.win.open(first)
        driver.shown(self.win, first)
        self.assertLess(time.monotonic() - start, 0.5)
        driver.wait(lambda: len(self.win.paths) == 5000)
        self.assertLess(time.monotonic() - start, 1.5)
        self.win.act("last")
        driver.shown(self.win, str(self.dir / "5000.jpg"))
        driver.wait(lambda: self.win.strip.images.get(self.win.path))
        self.assertLess(len(self.win.strip.images), 100)  # only what was visible

    def test_pictures_that_come_go_and_change(self):
        paths = self.album(3)
        self.open(paths[1])
        os.unlink(paths[1])
        driver.shown(self.win, paths[2])
        picture(300, 200).save(self.dir / "2.jpg")
        driver.wait(lambda: len(self.win.paths) == 3)
        picture(500, 200).save(paths[2])
        driver.wait(lambda: self.win.canvas.picture and self.win.canvas.picture.size == (500, 200))

    def test_broken_files_show_a_message_and_do_not_stop_the_tour(self):
        good = self.album(1)[0]
        for name, data in (("2.jpg", b""), ("3.jpg", b"no picture at all"), ("4.jpg", save.read_bytes(good)[:40])):
            (self.dir / name).write_bytes(data)
        self.open(good)
        for text in ("The file is empty.", "The file is not a picture, or its format is not supported.", "The file is damaged."):
            self.press(K.Key_Right)
            driver.wait(lambda: self.win.failed)
            self.assertEqual(self.win.message.text.text(), text)
            self.assertFalse(self.win.buttons["rotate_right"].isEnabled())
        self.press(K.Key_Right)
        driver.shown(self.win, good)
        self.assertTrue(self.win.message.isHidden())

    def test_a_button_that_vanishes_does_not_pass_the_keyboard_on(self):
        paths = self.album(3)
        self.open(paths[0])
        self.assertIs(QApplication.focusWidget(), self.win)
        self.press(K.Key_R)
        button = self.win.buttons["undo"]
        button.setFocus()
        self.press(K.Key_Space)
        self.assertFalse(self.win.canvas.edit or button.isVisible())
        self.assertIs(QApplication.focusWidget(), self.win)
        self.press(K.Key_Space)
        driver.shown(self.win, paths[1])
        self.assertEqual(len(os.listdir(self.dir)), 3)

    # -- zoom
    def test_zoom_keeps_the_point_under_the_pointer(self):
        path = self.album(1)[0]
        self.open(path)
        canvas = self.win.canvas
        self.assertTrue(canvas.fit)
        self.assertAlmostEqual(canvas.zoom, 0.6666, 2)
        at = QPointF(canvas.width() * 0.4, canvas.height() * 0.4)
        before = canvas.to_picture(at)
        for _ in range(6):
            QApplication.sendEvent(canvas, QWheelEvent(at, canvas.mapToGlobal(at), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                                                       M.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
        after = canvas.to_picture(at)
        self.assertGreater(canvas.zoom, 1.5)
        self.assertLess((after - before).manhattanLength(), 1)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(600, 400))
        QTest.mouseMove(canvas, QPoint(500, 350))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(500, 350))
        self.assertAlmostEqual((canvas.to_picture(at) - after).x(), 100 / canvas.scale(), 0)
        self.press(K.Key_1)
        self.assertEqual(canvas.zoom, 1.0)
        self.press(K.Key_0)
        self.assertTrue(canvas.fit)
        self.press(K.Key_Plus)
        self.press(K.Key_Minus)
        self.assertTrue(canvas.fit)

    def test_small_pictures_are_not_blown_up(self):
        path = str(self.dir / "small.png")
        picture(40, 30).save(path)
        self.open(path)
        self.assertEqual(self.win.canvas.zoom, 1.0)
        self.assertEqual(self.on_screen(), UPRIGHT)

    def test_the_whole_picture_is_read_for_a_closer_look(self):
        path = self.album(1, size=(5000, 3750))[0]
        self.win.open(path)
        driver.shown(self.win, path)
        self.assertEqual(self.win.canvas.picture.size, (5000, 3750))
        driver.wait(lambda: self.win.canvas.picture.complete)
        self.assertEqual(self.on_screen(), UPRIGHT)

    # -- editing
    def test_turning_and_saving(self):
        paths = self.album(2)
        before = save.read_bytes(paths[0])
        self.open(paths[0])
        self.press(K.Key_R)
        self.assertEqual(self.on_screen(), RIGHT)
        self.assertEqual(save.read_bytes(paths[0]), before)  # nothing is written before the user saves
        self.assertTrue(self.win.save_bar.isVisible())
        self.press(K.Key_S, CTRL)
        self.saved()
        driver.wait(lambda: self.win.canvas.picture.size == (1200, 1600))
        self.assertFalse(self.win.question.isVisible())  # lossless: no question
        self.assertEqual(corners(self.look(paths[0])), RIGHT)
        self.assertEqual(self.on_screen(), RIGHT)
        self.press(K.Key_Z, CTRL)  # turns it back, to be saved again
        self.assertEqual(self.on_screen(), UPRIGHT)
        self.press(K.Key_S, CTRL)
        self.saved()
        self.assertEqual(save.read_bytes(paths[0]), before)

    def test_undo_and_redo(self):
        self.open(self.album(1)[0])
        self.press(K.Key_R)
        self.press(K.Key_R, SHIFT)
        self.press(K.Key_R)
        self.press(K.Key_Z, CTRL)
        self.assertEqual(self.win.canvas.edit.turns, 0)
        self.press(K.Key_Z, CTRL | SHIFT)
        self.assertEqual(self.win.canvas.edit.turns, 1)
        for _ in range(5):
            self.press(K.Key_Z, CTRL)
        self.assertFalse(self.win.canvas.edit)

    def test_crop_on_every_turn_cuts_what_the_frame_shows(self):
        for turns in range(4):
            path = self.album(1)[0]
            before = save.read_bytes(path)
            self.open(path)
            for _ in range(turns):
                self.press(K.Key_R)
            wanted = self.on_screen()[1]  # the top right quarter, as seen
            self.press(K.Key_C)
            width, height = self.win.canvas.shown_size()
            self.win.canvas.crop.setRect(width / 2, 0, width / 2, height / 2)
            self.press(K.Key_Return)
            self.assertEqual(self.win.canvas.shown_size(), (width // 2, height // 2))
            self.assertEqual(set(self.on_screen()), {wanted})
            self.press(K.Key_S, CTRL)
            self.assertEqual(save.read_bytes(path), before)
            self.answer("Replace")
            self.saved()
            driver.wait(lambda: self.win.canvas.picture and self.win.canvas.picture.size == (width // 2, height // 2))
            self.assertEqual(set(corners(self.look(path))), {wanted})
            self.press(K.Key_Z, CTRL)  # the original comes back from the trash
            self.assertEqual(save.read_bytes(path), before)
            driver.wait(lambda: self.win.canvas.picture and self.win.canvas.picture.size == (1600, 1200))

    def test_the_crop_frame_follows_the_pointer_and_keeps_its_ratio(self):
        self.open(self.album(1)[0])
        self.press(K.Key_C)
        canvas = self.win.canvas
        frame = canvas.crop_on_screen()
        start, end = frame.bottomRight().toPoint(), frame.center().toPoint()
        for ratio in (None, 1.0, 16 / 9):
            self.win._set_ratio(ratio)
            start = canvas.crop_on_screen().bottomRight().toPoint()
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(canvas, end)
            QTest.mouseMove(canvas, end + QPoint(3000, 3000))
            QTest.mouseMove(canvas, end)
            QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
            x, y, width, height = canvas.crop_pixels()
            self.assertTrue(0 <= x < x + width <= 1600 and 0 <= y < y + height <= 1200)
            self.assertLess(width, 1300)
            if ratio:
                self.assertAlmostEqual(width / height, ratio, 1)
            self.assertEqual([r for r, button in self.win.ratio_buttons if button.isChecked()], [ratio])
        self.press(K.Key_Right)  # no moving on while cropping
        self.assertIsNotNone(canvas.crop)
        self.press(K.Key_Escape)
        self.assertIsNone(canvas.crop)
        self.assertFalse(canvas.edit)

    def test_unsaved_changes_are_never_lost_silently(self):
        paths = self.album(3)
        self.open(paths[0])
        self.press(K.Key_R)
        self.press(K.Key_Right)
        self.answer("Cancel")
        self.assertEqual((self.win.path, self.win.canvas.edit.turns), (paths[0], 1))
        self.win.open(paths[2])  # a second start of the app
        self.answer("Discard")
        driver.shown(self.win, paths[2])
        self.assertEqual(corners(self.look(paths[0])), UPRIGHT)
        self.press(K.Key_R)
        self.press(K.Key_Left)
        self.answer("Save")
        driver.shown(self.win, paths[1])
        self.assertEqual(corners(self.look(paths[2])), RIGHT)
        self.press(K.Key_R)
        self.win.close()
        self.assertTrue(self.win.isVisible())
        self.press(K.Key_Escape)
        self.assertTrue(self.win.isVisible())
        self.win.close()
        self.answer("Save as copy")
        driver.wait(lambda: not self.win.isVisible())
        self.assertEqual(corners(self.look(str(self.dir / "2-edited.jpg"))), RIGHT)
        self.assertEqual(corners(self.look(paths[1])), UPRIGHT)

    def test_save_as_copy_and_files_that_can_not_be_replaced(self):
        path = str(self.dir / "film.gif")
        picture().save(path, save_all=True, append_images=[picture().rotate(180)])
        before = save.read_bytes(path)
        self.open(path)
        self.press(K.Key_R)
        self.press(K.Key_S, CTRL)
        self.answer("Save as copy")
        self.saved()
        driver.shown(self.win, self.dir / "film-edited.png")
        self.assertEqual(self.on_screen(), RIGHT)
        self.assertEqual(save.read_bytes(path), before)

    def test_a_save_that_fails_says_so(self):
        path = self.album(1)[0]
        self.open(path)
        self.press(K.Key_R)
        os.chmod(self.dir, 0o555)
        self.addCleanup(os.chmod, self.dir, 0o755)
        self.press(K.Key_S, CTRL)
        driver.wait(self.win.question.isVisible)
        self.assertEqual(self.win.question.title.text(), "Not saved")
        self.answer("OK")
        self.assertEqual(self.win.canvas.edit.turns, 1)
        self.press(K.Key_Delete)
        driver.wait(self.win.question.isVisible)
        self.assertEqual(self.win.question.title.text(), "Not moved to the trash")
        self.assertTrue(os.path.exists(path))

    def test_delete_and_undo(self):
        paths = self.album(3)
        before = save.read_bytes(paths[1])
        self.open(paths[1])
        self.press(K.Key_Delete)
        driver.shown(self.win, paths[2])
        self.assertFalse(os.path.exists(paths[1]))
        self.press(K.Key_Delete)
        driver.shown(self.win, paths[0])
        self.assertTrue(self.win.toast.isVisible())
        self.press(K.Key_Z, CTRL)
        driver.shown(self.win, paths[2])
        self.press(K.Key_Z, CTRL)
        driver.shown(self.win, paths[1])
        self.assertEqual(save.read_bytes(paths[1]), before)
        self.assertEqual(self.win.paths, paths)
        for _ in paths:
            self.press(K.Key_Delete)
        driver.wait(lambda: self.win.message.isVisible())
        self.assertEqual(self.win.message.title.text(), "No pictures, videos or songs in this folder")
        self.press(K.Key_Z, CTRL)
        driver.wait(lambda: self.win.canvas.picture)

    # -- the rest
    def test_details(self):
        path = self.album(1, "<b>bold</b>.jpg".replace("/", "∕"))[0]
        self.open(path)
        self.press(K.Key_I)
        driver.wait(lambda: "camera" in self.win.info)
        rows = dict(self.win.detail_rows())
        self.assertEqual(rows["size"], "1.600 × 1.200 (1,9 MP)")
        self.assertEqual(rows["taken"], "06.05.24 07:08")
        self.assertEqual(rows["camera"], "Test Camera")
        self.assertEqual(rows["settings"], "1/250 s  f/5,6  ISO 200  35 mm")
        self.assertIn("<b>", rows["name"])

    def test_copy_wallpaper_and_annotate(self):
        path = self.album(1)[0]
        called = sandbox.HOME / "noctalia-called"
        self.open(path)
        self.press(K.Key_W)
        driver.wait(lambda: self.win.toast.text.text() == "Set as wallpaper")
        self.assertEqual(called.read_text().split("\n")[:3], ["msg", "wallpaper-set", path])
        self.press(K.Key_A)
        driver.wait(lambda: "annotate" in called.read_text())
        self.press(K.Key_R)
        self.press(K.Key_C, CTRL)
        driver.wait(lambda: self.win.toast.text.text() == "Picture copied")
        self.assertEqual(corners(QApplication.clipboard().image()), RIGHT)
        self.assertEqual(QApplication.clipboard().image().size().toTuple(), (1200, 1600))

    def test_noctalia_refusing(self):
        path = self.album(1, "refuse{}.jpg")[0]
        self.open(path)
        self.press(K.Key_W)
        driver.wait(lambda: "didn't accept" in self.win.toast.text.text())

    def test_slideshow_and_fullscreen(self):
        paths = self.album(2, size=(80, 60))
        self.win.settings.values["seconds"] = 0.1
        self.open(paths[0])
        self.press(K.Key_F5)
        self.assertTrue(self.win.isFullScreen())
        driver.shown(self.win, paths[1])
        driver.shown(self.win, paths[0])
        self.press(K.Key_Escape)
        self.assertFalse(self.win.isFullScreen() or self.win.sliding)
        QTest.mouseDClick(self.win.canvas, Qt.MouseButton.LeftButton)
        self.assertTrue(self.win.isFullScreen())
        self.press(K.Key_F)
        self.assertFalse(self.win.isFullScreen())

    def test_animation_plays(self):
        path = str(self.dir / "a.gif")
        frames = [Image.new("RGB", (40, 30), color) for color in ("red", "blue")]
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=30, loop=0)
        self.open(path)
        seen = set()
        self.win.film.frame.connect(lambda image: seen.add(image.pixelColor(3, 3).name()))
        driver.wait(lambda: seen == {"#ff0000", "#0000ff"})

    def test_controls_hide_and_come_back(self):
        self.open(self.album(1)[0])
        self.win.hide_timer.stop()
        self.win._hide_controls()
        driver.wait(lambda: not self.win.bar.isVisible() and not self.win.name_card.isVisible())
        QTest.mouseMove(self.win.canvas, QPoint(300, 300))
        self.assertTrue(self.win.bar.isVisible() and self.win.name_card.isVisible())

    def test_controls_fade(self):
        self.open(self.album(1)[0])
        self.win.hide_timer.stop()
        bar, spot = self.win.bar, self.win.bar.geometry().topLeft() + QPoint(20, 4)

        def color():
            return self.win.grab().toImage().pixelColor(spot).name()
        solid = color()
        self.win._hide_controls()
        driver.wait(lambda: 0.2 < bar.opacity.opacity() < 0.8)
        half = color()
        before = bar.opacity.opacity()
        self.win.wake()  # turns around without a jump
        self.assertAlmostEqual(bar.opacity.opacity(), before, delta=0.1)
        driver.wait(lambda: not bar.opacity.isEnabled())
        self.assertEqual(color(), solid)
        self.win.hide_timer.stop()
        self.win._hide_controls()
        bar_button = self.win.buttons["trash"]
        bar_button.setFocus()  # Tab, while it fades
        driver.wait(lambda: not bar.isVisible())
        self.assertIs(QApplication.focusWidget(), self.win)
        self.assertEqual(len({solid, half, color()}), 3)

    def test_cropping_does_not_wait_for_the_fade(self):
        self.open(self.album(1)[0])
        self.win._hide_controls()
        self.assertTrue(self.win.bar.isVisible())
        self.win.act("crop")
        self.assertFalse(self.win.bar.isVisible())
        self.assertTrue(self.win.crop_bar.isVisible())

    def test_the_theme_changes_while_open(self):
        config = sandbox.HOME / "config" / "noctalia-viewer"
        config.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: (config / "noctalia-palette.conf").unlink())
        for surface, primary in (("#101020", "#f0e0a0"), ("#fafafa", "#305090")):
            self.win.theme.refresh()  # the folder is new: it was not watched before
            (config / "noctalia-palette.conf").write_text(f"surface={surface}\non_surface=#808080\nprimary={primary}\n")
            driver.wait(lambda surface=surface: self.win.theme.roles["surface"] == surface)
            self.assertEqual(self.screen().pixelColor(5, 300).name(), surface)
            self.assertEqual(self.win.canvas.accent.name(), primary)

    def test_settings_are_private_and_survive_damage(self):
        path = self.album(1)[0]
        self.open(path)
        self.press(K.Key_T)
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o600)
        self.assertTrue(json.loads(self.state.read_text())["strip"])
        for damage in ("", "[]", '{"strip": "yes", "seconds": null, "repeat": "often"}'):
            self.state.write_text(damage)
            driver.close(main.create_window(self.app))

    def test_recent_pictures_for_the_plugin(self):
        folder_path = self.state.parent
        listing, previews = folder_path / "recent.json", folder_path / "recent"
        paths = self.album(3)
        for path in (paths[0], paths[1], paths[0]):
            self.open(path)
        self.win.act("last")  # only passing by: not remembered
        driver.shown(self.win, paths[2])
        stored = json.loads(listing.read_text())["pictures"]
        self.assertEqual([entry["path"] for entry in stored], [paths[0], paths[1]])
        self.assertEqual(stat.S_IMODE(os.stat(listing).st_mode), 0o600)
        for entry in stored:
            with Image.open(entry["preview"]) as preview:
                self.assertEqual(max(preview.size), 240)
            self.assertEqual(stat.S_IMODE(os.stat(entry["preview"]).st_mode), 0o600)
        for damage in ("", "[]", '{"pictures": [1, {"path": 5}]}'):
            listing.write_text(damage)
            self.win._remember(paths[1])
        self.assertEqual([entry["path"] for entry in json.loads(listing.read_text())["pictures"]], [paths[1]])
        self.win._toggle_remember()
        self.assertFalse(listing.exists() or list(previews.iterdir()))
        self.open(paths[1])
        self.assertFalse(listing.exists())

    def test_a_second_start_hands_its_picture_over(self):
        server = type(self).server = instance.claim({"path": ""})  # like in the app, it lives until the end
        self.addCleanup(server.server.close)
        heard = []
        server.activated.connect(heard.append)
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); import main; code = main.main(); "
                "sys.exit(code or 'PySide6' in sys.modules)")  # loading Qt would take most of the time
        second = subprocess.Popen([sys.executable, "-c", code, str(sandbox.ROOT / "noctalia-viewer-app"), "some/picture.jpg"], cwd=self.dir)
        driver.wait(lambda: heard)
        self.assertEqual(second.wait(5), 0)
        self.assertEqual(heard[0]["path"], str(self.dir / "some/picture.jpg"))


if __name__ == "__main__":
    sandbox.run()
