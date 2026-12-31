"""Reading videos: first frames, broken files, and nothing that goes online or into the log."""

import gc
import http.server
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import sandbox
from sandbox import corners, folder, picture

import loader
import main
import selftest
import shiboken6

SAMPLES = selftest.samples()
FFMPEG = shutil.which("ffmpeg")
UPRIGHT = ["red", "green", "blue", "yellow"]


def ffmpeg(*arguments):
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", *map(str, arguments)], check=True, stdin=subprocess.DEVNULL)


def quarters(path, seconds=1, turned=0, codec=("-c:v", "libx264", "-pix_fmt", "yuv420p")):
    """The colored quarters of sandbox.picture() as a video."""
    still = path.with_suffix(".png")
    picture().save(still)
    ffmpeg("-loop", 1, "-i", still, "-t", seconds, "-r", 10, *codec, path)
    still.unlink()
    if turned:
        upright = path.with_name("upright" + path.suffix)
        path.rename(upright)
        ffmpeg("-display_rotation", turned, "-i", upright, "-c", "copy", path)
        upright.unlink()
    return str(path)


class VideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = main.create_app()

    def setUp(self):
        self.dir = folder(self.id().split(".")[-1])

    def fails(self, path, key):
        start = time.monotonic()
        for read in (loader.decode, lambda path: loader.decode_thumbnail(path, 68)):
            with self.assertRaises(loader.LoadError) as caught:
                read(str(path))
            self.assertEqual(caught.exception.key, key)
        self.assertLess(time.monotonic() - start, 4)

    def test_the_first_frame_and_the_length(self):
        for name in ("mp4", "webm"):
            found = loader.decode(SAMPLES[name])
            color = found.levels[0].pixelColor(5, 5)
            self.assertTrue(found.video and found.complete and found.size == (64, 48), name)
            self.assertTrue(color.red() > 180 and color.green() < 80 and color.blue() < 80, name)
            self.assertTrue(900 <= found.length <= 1200, found.length)
        self.assertGreaterEqual(min(loader.decode_thumbnail(SAMPLES["mp4"], 68).size().toTuple()), 68)
        self.assertEqual(set(loader.details(SAMPLES["mp4"])), {"bytes", "modified"})

    def test_broken_files_end_in_a_message(self):
        data = Path(SAMPLES["mp4"]).read_bytes()
        for name, content, key in (("empty", b"", "error.empty"), ("text", b"hello " * 500, "error.video"),
                                   ("zeros", bytes(50000), "error.video"), ("half", data[:len(data) // 2], "error.video"),
                                   ("head", data[:40], "error.video")):
            path = self.dir / f"{name}.mp4"
            path.write_bytes(content)
            self.fails(path, key)
        self.fails(self.dir / "missing.mp4", "error.missing")

    def test_damaged_data_does_not_crash(self):
        data = Path(SAMPLES["mp4"]).read_bytes()
        for place in range(0, len(data) - 32, 97):
            path = self.dir / "damaged.mp4"
            path.write_bytes(data[:place] + b"\xff" * 32 + data[place + 32:])
            try:
                loader.decode(str(path))
            except loader.LoadError as error:
                self.assertIn(error.key, ("error.video", "error.no_video", "error.huge"))

    @unittest.skipUnless(FFMPEG, "needs ffmpeg")
    def test_turned_and_silent_and_soundless_files(self):
        self.assertEqual(corners(loader.decode(quarters(self.dir / "plain.mp4")).levels[0]), UPRIGHT)
        turned = loader.decode(quarters(self.dir / "turned.mp4", turned=90))  # counterclockwise, like a phone held upright
        self.assertEqual(turned.size, (160, 240))
        self.assertEqual(corners(turned.levels[0]), ["green", "yellow", "red", "blue"])
        ffmpeg("-f", "lavfi", "-i", "anullsrc", "-t", 1, self.dir / "sound.mp4")
        self.fails(self.dir / "sound.mp4", "error.no_video")

    def test_players_end_in_the_thread_that_made_them(self):
        """Left to Python, they could go in any thread, which Qt doesn't allow."""
        from PySide6.QtMultimedia import QMediaPlayer
        for name in ("mp4", "webm"):
            loader.decode(SAMPLES[name])
        self.assertEqual([thing for thing in gc.get_objects() if isinstance(thing, QMediaPlayer) and shiboken6.isValid(thing)], [])

    def test_a_file_can_not_make_the_app_go_online(self):
        asked = []

        class Server(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                self.send_error(404)
        server = http.server.HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}/part.ts"
        for name, text in (("list.mp4", f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:9\n#EXTINF:9,\n{address}\n#EXT-X-ENDLIST\n"),
                           ("concat.mkv", f"ffconcat version 1.0\nfile '{address}'\n"),
                           ("ref.mov", f'<?xml version="1.0"?><?quicktime type="x"?><embed src="{address}"/>')):
            (self.dir / name).write_text(text)
            self.fails(self.dir / name, "error.video")
        self.assertEqual(asked, [])

    def test_no_file_names_in_the_log(self):
        path = self.dir / "private-name.mp4"
        shutil.copy(SAMPLES["mp4"], path)
        broken = self.dir / "private-broken.mp4"
        broken.write_bytes(b"nothing" * 99)
        code = ("import sys, os; sys.path[:0] = sys.argv[1:3]; import main; app = main.create_app(); import loader\n"
                "for path in sys.argv[3:]:\n    try: print(loader.decode(path).size)\n    except loader.LoadError as error: print(error.key)\n"
                "sys.stdout.flush(); os._exit(0)")
        app = str(sandbox.ROOT / "noctalia-viewer-app")
        done = subprocess.run([sys.executable, "-c", code, app, app + "/host", str(path), str(broken)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout, "(64, 48)\nerror.video\n", done.stderr)
        self.assertNotIn("private", done.stderr)


if __name__ == "__main__":
    sandbox.run()
