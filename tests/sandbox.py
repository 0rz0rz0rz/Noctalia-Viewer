"""A temporary home for the tests: generated pictures, their own trash and settings, no window on the desktop.

Import this before anything of the app. Nothing outside the temporary folder is ever read or written.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "noctalia-viewer-app"), str(ROOT / "noctalia-viewer-app" / "host")]
HOME = Path(tempfile.mkdtemp(prefix="noctalia-viewer-test-"))
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ.update(HOME=str(HOME), XDG_DATA_HOME=str(HOME / "data"), XDG_CONFIG_HOME=str(HOME / "config"),
                  XDG_STATE_HOME=str(HOME / "state"), XDG_RUNTIME_DIR=str(HOME), QT_QPA_PLATFORM="offscreen",
                  LANG="en_US.UTF-8", LC_NUMERIC="de_DE.UTF-8", LC_TIME="de_DE.UTF-8")
for name in ("LC_ALL", "DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE", "DBUS_SESSION_BUS_ADDRESS"):
    os.environ.pop(name, None)

from PIL import Image  # noqa: E402
from PIL.TiffImagePlugin import IFDRational  # noqa: E402

QUADRANTS = ((220, 30, 30), (30, 200, 30), (30, 30, 220), (230, 230, 30))  # top left, top right, bottom left, bottom right


def picture(width=240, height=160, mode="RGB"):
    """Four colored quarters, so that every turn and flip can be told apart."""
    image = Image.new("RGB", (width, height))
    for number, color in enumerate(QUADRANTS):
        x, y = number % 2 * width // 2, number // 2 * height // 2
        image.paste(color, (x, y, x + width // 2, y + height // 2))
    return image.convert(mode)


def exif(orientation=None, camera="Test Camera", taken="2024:05:06 07:08:09", thumbnail=False):
    """An Exif block as cameras write it, big-endian on purpose."""
    data = Image.Exif()
    data.endian = ">"
    if orientation:
        data[0x0112] = orientation
    data[0x010F], data[0x0110] = "Test", camera
    sub = data.get_ifd(0x8769)
    sub[0x9003], sub[0xA002], sub[0xA003] = taken, 240, 160
    sub[0x829A], sub[0x829D], sub[0x8827], sub[0x920A] = IFDRational(1, 250), IFDRational(28, 5), 200, IFDRational(35, 1)
    sub[0x927C] = b"MAKERNOTE-stays-as-it-is"
    return data.tobytes()


def folder(name):
    path = HOME / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def corners(image):
    """The colors of the four quarters of a QImage, as names."""
    names = dict(zip(QUADRANTS, ("red", "green", "blue", "yellow"), strict=True))
    found = []
    for y in (1, 3):
        for x in (1, 3):
            color = image.pixelColor(image.width() * x // 4, image.height() * y // 4)
            here = (color.red(), color.green(), color.blue())
            found.append(names[min(names, key=lambda c: sum(abs(a - b) for a, b in zip(c, here, strict=True)))])
    return found


def run():
    """Like the app, leave without taking Qt and the worker threads apart."""
    import unittest
    result = unittest.main(exit=False).result
    shutil.rmtree(HOME, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(not result.wasSuccessful())
