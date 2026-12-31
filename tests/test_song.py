"""Songs in the real window, offscreen and without sound: tags, order, shuffle, and the media controls on a D-Bus of their own."""

import base64
import concurrent.futures
import os
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

import sandbox
from sandbox import folder, picture

import driver
import folder as folders
import loader
import main
import mpris
import recent
import selftest
import tags
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

K, M = Qt.Key, Qt.KeyboardModifier
SONG = selftest.samples()["mp3"]
FFMPEG, BUS = shutil.which("ffmpeg"), shutil.which("dbus-daemon")
NAMED = {"title": "Tïtle", "artist": "Somebody", "album": "Things"}


def ogg(*packets):
    """An Ogg stream with one page per packet, or more for the large ones."""
    out = b""
    for packet in packets:
        sizes = [255] * (len(packet) // 255) + [len(packet) % 255]
        while sizes:
            now, sizes = sizes[:255], sizes[255:]
            data, packet = packet[:sum(now)], packet[sum(now):]
            out += b"OggS" + bytes(10) + b"abcd" + bytes(8) + bytes([len(now), *now]) + data
    return out


def comments(*lines):
    return b"OpusTags" + struct.pack("<I", 3) + b"enc" + struct.pack("<I", len(lines)) + b"".join(
        struct.pack("<I", len(line)) + line for line in lines)


class SongCase(unittest.TestCase):
    app = None

    @classmethod
    def setUpClass(cls):
        SongCase.app = SongCase.app or main.create_app()

    def setUp(self):
        (sandbox.HOME / "data" / "noctalia-viewer" / "state.json").unlink(missing_ok=True)
        recent.clear()
        self.dir = folder(self.id().split(".")[-1])

    def window(self):
        self.win = main.create_window(self.app)
        self.win.resize(1200, 800)
        self.win.show()
        self.addCleanup(lambda: driver.close(self.win))

    def songs(self, count):
        paths = [str(self.dir / f"{number}.mp3") for number in range(1, count + 1)]
        for path in paths:
            shutil.copy(SONG, path)
        return paths

    def open(self, path):
        self.win.open(str(path))
        driver.shown(self.win, path)
        driver.wait(lambda: not self.win.jobs.waiting)

    def press(self, key, modifiers=M.NoModifier):
        QTest.keyClick(QApplication.focusWidget() or self.win, key, modifiers)


class TagTests(SongCase):
    def test_the_sample(self):
        song = loader.decode(SONG)
        self.assertEqual(song.song, {"title": "Red", "artist": "Noctalia Viewer", "album": "Samples"})
        self.assertGreater(song.length, 900)
        self.assertEqual((song.width, song.height), (64, 64))

    @unittest.skipUnless(FFMPEG, "needs ffmpeg")
    def test_every_format(self):
        codecs = {"mp3": "libmp3lame", "flac": "flac", "ogg": "libvorbis", "opus": "libopus", "m4a": "aac", "wav": "pcm_s16le",
                  "wma": "wmav2", "aac": "aac", "aiff": "pcm_s16be"}
        for kind, codec in codecs.items():
            with self.subTest(kind):
                path = self.dir / f"song.{kind}"
                subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", *(
                    part for name, value in NAMED.items() for part in ("-metadata", f"{name}={value}")), "-c:a", codec, path],
                    check=True, stdin=subprocess.DEVNULL)
                song = loader.decode(str(path))
                self.assertAlmostEqual(song.length, 1000, delta=150)
                if kind == "aiff":
                    self.assertEqual(song.song.get("title"), NAMED["title"])
                elif kind != "aac":  # has no room for tags
                    self.assertEqual(song.song, NAMED)

    def test_ogg_tags_and_cover(self):
        cover = self.dir / "c.png"
        picture().save(cover)
        data = cover.read_bytes() + bytes(200_000)  # so that it needs several pages
        block = struct.pack(">I", 3) + struct.pack(">I", 9) + b"image/png" + struct.pack(">I", 0) + bytes(16) + struct.pack(">I", len(data)) + data
        path = self.dir / "a.opus"
        path.write_bytes(ogg(b"OpusHead", comments("title=Tïtle".encode(), b"ARTIST=A", b"METADATA_BLOCK_PICTURE=" + base64.b64encode(block))))
        self.assertEqual(tags.read(path), {"title": "Tïtle", "artist": "A", "cover": data})

    def test_damaged_ogg_tags(self):
        good = ogg(b"OpusHead", comments(b"TITLE=A", b"METADATA_BLOCK_PICTURE=AAAA"))
        path = self.dir / "a.ogg"
        for size in range(0, len(good), 3):
            path.write_bytes(good[:size])
            tags.read(path)
        path.write_bytes(good)
        self.assertEqual(tags.read(path), {"title": "A"})
        path.write_bytes(ogg(b"OpusHead", b"OpusTags" + b"\xff" * 40))
        self.assertEqual(tags.read(path), {})
        path.write_bytes((b"OggS" + bytes(22) + b"\xff" + b"\xff" * 255 + bytes(65025)) * 500)  # one packet without an end
        self.assertEqual(tags.read(path), {})

    def test_a_cover_in_the_folder(self):
        path = self.dir / "a.wav"
        path.write_bytes(b"RIFF" + struct.pack("<I", 8036) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 8000, 1, 8)
                         + b"data" + struct.pack("<I", 8000) + b"\x80" * 8000)
        self.assertEqual((loader.decode(str(path)).levels, loader.decode(str(path)).song), ([], {}))
        picture().save(self.dir / "Cover.JPG", "JPEG")
        self.assertEqual(sandbox.corners(loader.decode(str(path)).levels[0]), ["red", "green", "blue", "yellow"])

    def test_broken_songs(self):
        for name, data in (("empty.mp3", b""), ("text.flac", b"no song" * 900), ("picture.ogg", Path(selftest.samples()["png"]).read_bytes())):
            (self.dir / name).write_bytes(data)
            with self.subTest(name), self.assertRaises(loader.LoadError):
                loader.decode(str(self.dir / name))


class SongWindowTests(SongCase):
    def setUp(self):
        super().setUp()
        self.window()

    def test_songs_and_pictures_do_not_mix(self):
        paths = self.songs(2)
        image = str(self.dir / "0.png")
        picture().save(image)
        self.assertEqual(folders.list_folder(str(self.dir)), [image])
        self.open(image)
        self.assertEqual(self.win.paths, [image])
        self.open(paths[0])
        driver.wait(lambda: self.win.paths == paths)
        self.assertTrue(self.win.song_view.isVisible() and self.win.buttons["shuffle"].isVisible())
        self.assertFalse(self.win.buttons["slideshow"].isVisible() or self.win.buttons["crop"].isVisible())
        self.assertEqual((self.win.song_view.title.text(), self.win.song_view.text.text()), ("Red", "Noctalia Viewer  ·  Samples"))
        self.assertEqual(recent.paths(), [image])
        self.open(image)
        driver.wait(lambda: self.win.paths == [image])
        self.assertFalse(self.win.song_view.isVisible() or self.win.buttons["shuffle"].isVisible())
        self.assertIsNone(self.win.film)

    def test_a_folder_with_only_songs(self):
        paths = self.songs(2)
        self.win.open(str(self.dir))
        driver.shown(self.win, paths[0])
        self.assertEqual(self.win.paths, paths)

    def test_the_next_song_starts_by_itself_and_a_broken_one_is_skipped(self):
        paths = self.songs(4)
        Path(paths[2]).write_bytes(b"broken")
        self.open(paths[0])
        for path in (paths[1], paths[3]):
            driver.shown(self.win, path)
        driver.wait(lambda: self.win.film.position >= self.win.film.length - 1 > 0 and not self.win.film.playing)
        driver.pause(0.3)
        self.assertEqual(self.win.path, paths[3])  # it ends after the last one
        self.press(K.Key_Space)
        driver.wait(lambda: self.win.film.playing)

    def test_a_song_that_vanishes_before_its_turn(self):
        paths = self.songs(3)
        self.win.watcher.blockSignals(True)
        self.open(paths[0])
        driver.wait(lambda: paths[1] in self.win.previews)
        os.unlink(paths[1])
        driver.wait(lambda: self.win.path == paths[1] and self.win.failed)
        driver.shown(self.win, paths[2])

    def test_shuffle_plays_each_song_once(self):
        paths = self.songs(12)
        self.open(paths[4])
        self.press(K.Key_S)
        self.assertTrue(self.win.settings.values["shuffle"] and self.win.buttons["shuffle"].isChecked())
        order = list(self.win.sequence())
        self.assertEqual((order[0], sorted(order)), (paths[4], sorted(paths)))
        self.assertNotEqual(order, [paths[4], *paths[:4], *paths[5:]])
        for path in order[1:4]:
            self.press(K.Key_Right)
            driver.shown(self.win, path)
        self.press(K.Key_Left)
        driver.shown(self.win, order[2])
        self.assertEqual(self.win.sequence(), order)
        shutil.copy(SONG, self.dir / "new.mp3")  # comes later, and what was played stays where it was
        driver.wait(lambda: len(self.win.paths) == 13)
        self.assertEqual(self.win.sequence()[:3], order[:3])
        self.assertIn(str(self.dir / "new.mp3"), self.win.sequence()[3:])
        after = self.win.sequence()[3]
        self.press(K.Key_Delete)
        driver.shown(self.win, after)
        self.press(K.Key_S)
        self.assertEqual(self.win.sequence(), self.win.paths)

    def end(self):
        driver.wait(lambda: self.win.film and self.win.film.playing and self.win.film.length > 0)
        self.win.film.seek(self.win.film.length - 150)

    def test_repeat_one(self):
        paths = self.songs(2)
        self.open(paths[0])
        self.press(K.Key_R)
        self.assertEqual(self.win.settings.values["repeat"], "all")
        self.press(K.Key_R)
        self.assertEqual((self.win.settings.values["repeat"], self.win.buttons["repeat"].isChecked()), ("one", True))
        film, ends = self.win.film, []
        film.ended.connect(lambda: ends.append(1))
        for count in (1, 2):
            self.end()
            driver.wait(lambda count=count: len(ends) == count and film.playing and film.position < 600)
        self.assertEqual((self.win.path, self.win.film), (paths[0], film))
        self.press(K.Key_Right)  # still goes on when asked to
        driver.shown(self.win, paths[1])
        self.press(K.Key_R)
        self.assertEqual((self.win.settings.values["repeat"], self.win.buttons["repeat"].isChecked()), ("off", False))

    def test_repeat_all(self):
        paths = self.songs(2)
        self.win.settings.values["repeat"] = "all"
        self.open(paths[1])
        driver.wait(lambda: len(self.win.paths) == 2)
        self.end()
        driver.shown(self.win, paths[0])
        driver.wait(lambda: self.win.film.playing)
        os.unlink(paths[1])
        driver.wait(lambda: self.win.paths == paths[:1])
        film, ends = self.win.film, []
        film.ended.connect(lambda: ends.append(1))
        self.end()
        driver.wait(lambda: ends and film.playing)  # the only one

    def test_repeat_all_shuffles_again(self):
        paths = self.songs(6)
        self.win.settings.values.update(repeat="all", shuffle=True)
        self.open(paths[0])
        driver.wait(lambda: len(self.win.paths) == 6)
        for _ in range(5):
            last = self.win.sequence()[-1]
            self.win._select(last)
            self.win._advance()
            self.assertNotEqual(self.win.path, last)
            self.assertEqual((self.win.sequence()[0], sorted(self.win.sequence())), (self.win.path, paths))

    def test_repeat_ends_when_every_song_is_broken(self):
        paths = self.songs(3)
        self.win.settings.values["repeat"] = "all"
        self.open(paths[0])
        driver.wait(lambda: len(self.win.paths) == 3)
        for path in paths:
            Path(path).write_bytes(b"broken")
        self.win.previews.clear()
        seen, advance = [], self.win._advance
        self.win._advance = lambda: (seen.append(self.win.path), advance())
        self.end()
        driver.wait(lambda: self.win.skipped == 3)
        driver.pause(1.2)
        self.assertEqual((len(seen), self.win.skipped), (3, 3))

    def test_what_is_for_pictures_does_nothing(self):
        path = self.songs(2)[0]
        before = Path(path).read_bytes()
        self.open(path)
        for key in (K.Key_R, K.Key_C, K.Key_W, K.Key_A, K.Key_T, K.Key_F5, K.Key_Z, K.Key_Plus):
            self.press(key)
        self.press(K.Key_S, M.ControlModifier)
        self.assertFalse(self.win.canvas.edit or self.win.canvas.crop or self.win.sliding or self.win.settings.values["strip"])
        self.assertEqual(Path(path).read_bytes(), before)

    def test_the_song_fits_into_every_window(self):
        self.open(self.songs(2)[0])
        self.win.act("details")
        rows = dict(self.win.detail_rows())
        self.assertEqual((rows["title"], rows["artist"], rows["album"], rows["length"]), ("Red", "Noctalia Viewer", "Samples", "0:01"))
        self.win.act("details")
        for size in ((420, 400), (640, 480), (1200, 800)):
            self.win.resize(*size)
            driver.pause(0.05)
            view, bar = self.win.song_view.geometry(), self.win.bar.geometry()
            self.assertTrue(view.left() >= 0 and view.right() < size[0] and view.bottom() < bar.top(), (size, view, bar))
            self.assertTrue(bar.left() >= 0 and bar.right() < size[0], (size, bar))


@unittest.skipUnless(BUS and mpris.open_dbus_connection, "needs dbus-daemon and jeepney")
class MediaControlTests(SongCase):
    def setUp(self):
        super().setUp()
        self.bus = subprocess.Popen([BUS, "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(lambda: (self.bus.terminate(), self.bus.wait(), self.bus.stdout.close()))
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = self.bus.stdout.readline().strip()
        self.addCleanup(os.environ.pop, "DBUS_SESSION_BUS_ADDRESS")
        self.window()
        self.client = mpris.open_dbus_connection("SESSION")
        self.addCleanup(self.client.close)
        self.pool = concurrent.futures.ThreadPoolExecutor(1)
        self.addCleanup(self.pool.shutdown)

    def call(self, interface, name, signature=None, body=()):
        from jeepney import new_method_call
        message = new_method_call(mpris.DBusAddress(mpris.PATH, mpris.NAME, interface), name, signature, body)
        answer = self.pool.submit(self.client.send_and_get_reply, message, timeout=5)
        driver.wait(answer.done)
        return answer.result()

    def do(self, name, signature=None, *body):
        self.assertEqual(self.call(mpris.PLAYER, name, signature, body).header.message_type, mpris.MessageType.method_return)

    def state(self):
        return {name: value for name, (_, value) in self.call(mpris.PROPERTIES, "GetAll", "s", (mpris.PLAYER,)).body[0].items()}

    def there(self):
        answer = self.pool.submit(self.client.send_and_get_reply, mpris.message_bus.NameHasOwner(mpris.NAME), timeout=5)
        driver.wait(answer.done)
        return answer.result().body[0]

    def test_they_show_and_control_a_song(self):
        paths = self.songs(3)
        self.open(paths[0])
        driver.wait(lambda: self.win.film.playing and self.win.film.length > 0)
        self.do("Pause")
        self.assertFalse(self.win.film.playing)
        state = self.state()
        about = {name: value for name, (_, value) in state["Metadata"].items()}
        self.assertEqual((state["PlaybackStatus"], state["CanGoNext"], state["CanControl"], state["Volume"]), ("Paused", True, True, 0.8))
        self.assertEqual((about["xesam:title"], about["xesam:artist"], about["xesam:album"]), ("Red", ["Noctalia Viewer"], "Samples"))
        self.assertEqual(state["Metadata"]["mpris:length"], ("x", self.win.film.length * 1000))
        art = Path(about["mpris:artUrl"].removeprefix("file://"))
        self.assertEqual((art.read_bytes()[:2], art.stat().st_mode & 0o777), (b"\xff\xd8", 0o600))
        self.do("SetPosition", "ox", about["mpris:trackid"], 500_000)
        driver.wait(lambda: abs(self.win.film.position - 500) < 100)
        self.do("SetPosition", "ox", "/another", 0)
        self.assertGreater(self.win.film.position, 300)
        self.do("Seek", "x", -200_000)
        driver.wait(lambda: abs(self.win.film.position - 300) < 100)
        self.call(mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "Volume", ("d", 0.25)))
        self.call(mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "Shuffle", ("b", True)))
        self.assertEqual((self.win.settings.values["volume"], self.win.settings.values["shuffle"]), (25, True))
        self.call(mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "Shuffle", ("b", False)))
        self.assertEqual(state["LoopStatus"], "None")
        for loop, mode in (("Track", "one"), ("Playlist", "all"), ("Nonsense", "all"), ("None", "off")):
            self.call(mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "LoopStatus", ("s", loop)))
            self.assertEqual(self.win.settings.values["repeat"], mode)
        self.do("PlayPause")
        self.assertTrue(self.win.film.playing)
        self.do("Next")
        driver.shown(self.win, paths[1])
        self.do("Previous")
        driver.shown(self.win, paths[0])
        self.do("Stop")
        self.assertFalse(self.win.film.playing)
        self.assertIn(b"PlaybackStatus", self.call("org.freedesktop.DBus.Introspectable", "Introspect").body[0].encode())

    def test_nonsense_is_refused(self):
        self.open(self.songs(1)[0])
        for interface, name, signature, body in (
                (mpris.PLAYER, "Seek", "s", ("a",)), (mpris.PLAYER, "Explode", None, ()), (mpris.PROPERTIES, "Get", "ss", ("a", "b")),
                (mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "Volume", ("s", "loud"))), (mpris.PROPERTIES, "GetAll", None, ())):
            with self.subTest(name):
                self.assertEqual(self.call(interface, name, signature, body).header.message_type, mpris.MessageType.error)
        self.call(mpris.PROPERTIES, "Set", "ssv", (mpris.PLAYER, "Volume", ("d", float("nan"))))
        self.assertEqual(self.win.settings.values["volume"], 80)

    def test_videos_have_them_and_pictures_do_not(self):
        video, image = str(self.dir / "1.mp4"), str(self.dir / "2.png")
        shutil.copy(selftest.samples()["mp4"], video)
        picture().save(image)
        self.assertFalse(self.there())
        self.open(video)
        driver.wait(self.there)
        self.assertEqual(self.state()["Metadata"]["xesam:title"], ("s", "1"))
        art = self.win.art
        self.assertTrue(os.path.exists(art))
        self.press(K.Key_Right)
        driver.shown(self.win, image)
        driver.wait(lambda: not self.there())
        self.assertFalse(os.path.exists(art))

    def test_the_bus_goes_away(self):
        self.open(self.songs(1)[0])
        driver.wait(self.there)
        self.bus.terminate()
        self.bus.wait()
        driver.wait(lambda: self.win.controls_on_desktop.bus is False)
        self.press(K.Key_Space)
        driver.pause(0.1)


if __name__ == "__main__":
    sandbox.run()
