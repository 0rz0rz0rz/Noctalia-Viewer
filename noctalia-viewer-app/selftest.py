"""--selftest: open, turn, save and delete generated pictures, play a video and a song in a temporary folder, and list the formats that work."""

import os
import sys
import tempfile
import traceback

import driver

# One small red picture or video per format, and a song with a red cover
SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")


def samples():
    """{format: path}"""
    with os.scandir(SAMPLES) as entries:
        return {os.path.splitext(entry.name)[1][1:]: entry.path for entry in sorted(entries, key=lambda entry: entry.name)}


def main(picture):
    picture = os.path.abspath(picture) if picture else ""
    with tempfile.TemporaryDirectory(prefix="noctalia-viewer-") as home:
        driver.isolate(home)
        try:
            check(home, picture or os.path.join(tempfile.gettempdir(), "noctalia-viewer-selftest.png"))
        except Exception as error:
            traceback.print_exc()
            print(f"selftest FAILED: {error}", file=sys.stderr)
            return 1
    return 0


def check(home, target):
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

    import loader
    import main as entry
    app = entry.create_app()
    pictures = os.path.join(home, "pictures")
    os.mkdir(pictures)
    for number, colors in enumerate((("#4b3f8f", "#f5e6a3"), ("#1d5c63", "#edc7a3")), 1):
        image = QImage(1600, 1000, QImage.Format.Format_RGB32)
        gradient = QLinearGradient(0, 0, 1600, 1000)
        gradient.setColorAt(0, QColor(colors[0]))
        gradient.setColorAt(1, QColor(colors[1]))
        painter = QPainter(image)
        painter.fillRect(image.rect(), gradient)
        painter.end()
        if not image.save(os.path.join(pictures, f"{number}.jpg"), "JPEG", 92):
            raise RuntimeError("cannot write a JPEG")
    first, second = (os.path.join(pictures, f"{number}.jpg") for number in (1, 2))

    works, fails = [], []
    for name, path in samples().items():
        try:
            color = loader.decode(path).levels[0].pixelColor(1, 1)
            (works if color.red() > 180 and color.green() < 80 and color.blue() < 80 else fails).append(name)
        except loader.LoadError:
            fails.append(name)
    print("formats that open: " + " ".join(works))
    if fails:
        print("formats that don't: " + " ".join(fails))
    needed = {"jpg", "png", "webp", "gif", "svg", "tif", "bmp", "avif", "mp4", "webm", "mp3"} - set(works)
    if needed:
        raise RuntimeError(f"cannot open {' '.join(sorted(needed))}")

    window = entry.create_window(app)
    window.resize(1200, 800)  # the offscreen screen is small
    window.show()
    window.open(first)
    driver.shown(window, first)
    driver.wait(lambda: len(window.paths) == 2)
    window.act("next")
    driver.shown(window, second)
    window.act("previous")
    driver.shown(window, first)
    window.act("rotate_right")
    window.act("save")
    driver.wait(lambda: not window.saving and window.canvas.picture and window.canvas.picture.size == (1000, 1600))
    for name in ("webm", "mp3"):
        window.open(samples()[name])
        driver.shown(window, samples()[name])
        driver.wait(lambda: window.playing() and window.film.playing and window.film.position > 300)
    window.open(first)
    driver.shown(window, first)
    driver.wait(lambda: len(window.paths) == 2)
    window.act("trash")
    driver.shown(window, second)
    window.act("undo")
    driver.shown(window, first)
    driver.pause(0.2)
    if not window.grab().save(target):
        raise RuntimeError(f"cannot write {target}")
    driver.close(window)
    print(f"selftest passed, picture: {target}")
