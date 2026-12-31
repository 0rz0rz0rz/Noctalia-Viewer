"""Decoding: formats, colors, damaged and huge files, animations."""

import io
import os
import struct
import threading
import time
import unittest
import zlib
from unittest import mock

import sandbox  # first: it moves the home folder
from sandbox import Image, corners, exif, folder, picture

import loader
import metadata
from PIL import ImageCms
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QColorSpace, QGuiApplication, QImage

UPRIGHT = ["red", "green", "blue", "yellow"]


def wait(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("timed out")
        QCoreApplication.processEvents()
        time.sleep(0.002)


class LoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.dir = folder(self.id().split(".")[-1])

    def write(self, name, data):
        (self.dir / name).write_bytes(data)
        return str(self.dir / name)

    def error(self, path):
        with self.assertRaises(loader.LoadError) as caught:
            loader.decode(path)
        return caught.exception.key

    def test_formats(self):
        for name in ("a.jpg", "a.png", "a.webp", "a.avif", "a.gif", "a.tif", "a.bmp", "a.jp2", "a.ppm", "a.ico"):
            path = str(self.dir / name)
            picture().save(path)
            shown = loader.decode(path)
            self.assertEqual(corners(shown.levels[0]), UPRIGHT, name)
        svg = self.write("a.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="30" height="20"><rect width="30" height="20" fill="red"/></svg>')
        shown = loader.decode(svg)
        self.assertEqual(shown.size, (30, 20))
        self.assertEqual(shown.levels[0].width(), 4096)
        for name in ("a.jxl", "a.heic"):
            if QImage(picture().tobytes(), 240, 160, 720, QImage.Format.Format_RGB888).save(str(self.dir / name)):
                self.assertEqual(corners(loader.decode(str(self.dir / name)).levels[0]), UPRIGHT, name)

    def test_portrait_photos_stand_upright_small_and_large(self):
        path = str(self.dir / "a.jpg")
        picture(1600, 2400).transpose(Image.Transpose.ROTATE_90).save(path, exif=exif(6))
        whole, small = loader.decode(path), loader.decode(path, (600, 600))
        for shown in (whole, small):
            self.assertEqual(shown.size, (1600, 2400))
            self.assertEqual(corners(shown.levels[0]), UPRIGHT)
        self.assertTrue(whole.complete)
        self.assertFalse(small.complete)
        self.assertEqual(small.levels[0].size().toTuple(), (400, 600))
        self.assertEqual(corners(loader.decode_thumbnail(path, 100)), UPRIGHT)

    def test_a_wrong_extension_still_opens(self):
        path = str(self.dir / "really-a-png.jpg")
        picture().save(path, "PNG")
        self.assertEqual(corners(loader.decode(path).levels[0]), UPRIGHT)

    def test_color_profiles_are_applied(self):
        profile = bytes(QColorSpace(QColorSpace.NamedColorSpace.AdobeRgb).iccProfile().data())
        path = str(self.dir / "a.png")
        Image.new("RGB", (8, 8), (100, 180, 60)).save(path, icc_profile=profile)
        color = loader.decode(path).levels[0].pixelColor(4, 4)
        with Image.open(path) as stored:  # LittleCMS as a second opinion
            wanted = ImageCms.profileToProfile(stored, ImageCms.ImageCmsProfile(io.BytesIO(profile)), ImageCms.createProfile("sRGB"),
                                               renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC).getpixel((4, 4))
        for got, value in zip((color.red(), color.green(), color.blue()), wanted, strict=True):
            self.assertLessEqual(abs(got - value), 2)
        self.assertNotEqual((color.red(), color.green(), color.blue()), (100, 180, 60))

    def test_messages_for_files_that_are_no_pictures(self):
        self.assertEqual(self.error(str(self.dir / "gone.jpg")), "error.missing")
        self.assertEqual(self.error(str(self.dir)), "error.folder")
        self.assertEqual(self.error(self.write("empty.jpg", b"")), "error.empty")
        self.assertEqual(self.error(self.write("text.jpg", b"hello, this is text" * 50)), "error.format")
        self.assertEqual(self.error(self.write("cut.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF")), "error.broken")
        secret = self.write("secret.jpg", b"x")
        os.chmod(secret, 0)
        self.assertEqual(self.error(secret), "error.permission")
        os.mkfifo(self.dir / "pipe.jpg")
        self.assertEqual(self.error(str(self.dir / "pipe.jpg")), "error.special")

    def test_huge_pictures_are_refused_before_they_take_the_memory(self):
        def chunk(name, body):
            return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
        header = chunk(b"IHDR", struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0))
        path = self.write("bomb.png", metadata.PNG_SIGNATURE + header + chunk(b"IDAT", zlib.compress(bytes(1000))) + chunk(b"IEND", b""))
        start = time.monotonic()
        self.assertEqual(self.error(path), "error.huge")
        with self.assertRaises(loader.LoadError):
            loader.decode_thumbnail(path, 100)
        self.assertLess(time.monotonic() - start, 1)

    def test_damaged_bytes_never_escape_as_other_errors(self):
        import random
        rng = random.Random(4)
        for name in ("jpg", "png", "webp", "gif", "tif", "avif"):
            data = io.BytesIO()
            picture().save(data, {"jpg": "JPEG", "tif": "TIFF"}.get(name, name.upper()))
            for _ in range(25):
                broken = bytearray(data.getvalue())
                for _ in range(rng.randint(1, 30)):
                    broken[rng.randrange(len(broken))] = rng.randrange(256)
                path = self.write("broken." + name, bytes(broken[:rng.randint(len(broken) // 3, len(broken))]))
                try:
                    loader.decode(path)
                    loader.details(path)
                except loader.LoadError:
                    pass

    def test_the_window_stays_awake_while_a_large_picture_loads(self):
        path = str(self.dir / "large.jpg")
        Image.effect_noise((7000, 5000), 60).convert("RGB").save(path, quality=92)
        jobs, result = loader.Loader(), []
        jobs.done.connect(lambda key, value: result.append(value))
        jobs.request("large", 0, loader.decode, path, None)
        longest, last = 0, time.monotonic()
        while not result:
            QCoreApplication.processEvents()
            time.sleep(0.001)
            now = time.monotonic()
            longest, last = max(longest, now - last), now
        jobs.close()
        self.assertTrue(result[0].complete)
        self.assertLess(longest, 0.06)

    def test_jobs_run_by_priority_and_can_be_dropped(self):
        jobs, gate, ran, done = loader.Loader(), threading.Event(), [], []
        jobs.done.connect(lambda key, value: done.append(key))
        for n in range(loader.WORKERS):
            jobs.request(("block", n), 0, gate.wait)
        time.sleep(0.05)
        for n in range(20):
            jobs.request(("job", n), 20 - n, ran.append, n)
        jobs.cancel(lambda key: key[0] == "job" and key[1] % 2)
        gate.set()
        wait(lambda: len(done) == loader.WORKERS + 10)
        self.assertEqual(sorted(ran), list(range(0, 20, 2)))
        self.assertGreater(ran[0], ran[-1])
        jobs.close()

    def test_animation(self):
        from animation import Animation
        frames = [Image.new("RGB", (40, 30), color) for color in ("red", "lime", "blue")]
        for name in ("a.gif", "a.webp"):
            path = str(self.dir / name)
            frames[0].save(path, save_all=True, append_images=frames[1:], duration=30, loop=0, lossless=True)
            self.assertTrue(loader.decode(path).animated)
            seen = []
            film = Animation(path)
            film.frame.connect(lambda image, seen=seen: seen.append(image.pixelColor(5, 5).name()))
            wait(lambda seen=seen: len(seen) >= 7)
            film.stop()
            self.assertEqual(seen[:7], ["#ff0000", "#00ff00", "#0000ff"] * 2 + ["#ff0000"], name)
        with mock.patch.object(loader, "make_reader", side_effect=loader.LoadError("error.missing")):
            Animation(path)  # a file that vanished ends quietly


if __name__ == "__main__":
    sandbox.run()
