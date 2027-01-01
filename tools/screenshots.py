#!/usr/bin/env python3
"""Take the pictures of the app for the README: tools/screenshots.py [folder]   (default: docs/screenshots)

Needs ffmpeg for the video and the songs. Runs offscreen in a temporary home, with drawn landscapes and Noctalia's default colors: nothing personal gets into them.
"""

import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "noctalia-viewer-app"), str(ROOT / "noctalia-viewer-app" / "host")]
DARK = """primary=#f5e6a3 on_primary=#2c2a14 secondary=#a9aefe on_secondary=#11112d tertiary=#9bdfc4 on_tertiary=#11112d error=#fd4663
on_error=#11112d surface=#16162c on_surface=#f3edf7 on_surface_variant=#9a9cc0 surface_container=#20213d surface_container_high=#2a2b4d
surface_container_highest=#3a3c63 secondary_container=#444567 on_secondary_container=#b8bbf5 outline_variant=#3f4168"""
LIGHT = """primary=#5d65f5 on_primary=#eff0ff secondary=#8e93d8 on_secondary=#eff0ff tertiary=#0e0e43 on_tertiary=#eff0ff error=#fd4663
on_error=#0e0e43 surface=#e6e8fa on_surface=#0e0e43 surface_container=#eff0ff on_surface_variant=#4b55c8 outline=#8288fc
outline_variant=#c3c7f0 hover=#0e0e43 on_hover=#eff0ff"""
SKIES = (("#1b1f4b", "#e8a07a", "#f7e3a1"), ("#23395d", "#9ec5d8", "#fdf6e0"), ("#2a1a40", "#c0567a", "#ffd9a0"), ("#0f2a3a", "#4f9a94", "#e9f3c9"),
         ("#101430", "#4b4a8a", "#f3f0ff"), ("#43254f", "#ee8a5d", "#fff0b8"), ("#17324a", "#77a6c9", "#ffffff"))


def landscape(path, number):
    """A sky, a sun and five rows of hills."""
    from PIL import Image as Pillow
    from PIL.TiffImagePlugin import IFDRational as Rational
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF
    rng, (top, low, sun) = random.Random(number), SKIES[number % len(SKIES)]
    width, height = (2400, 3600) if number == 3 else (3600, 2400)
    image = QImage(width, height, QImage.Format.Format_RGB888)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    sky = QLinearGradient(0, 0, 0, height * 0.75)
    sky.setColorAt(0, QColor(top))
    sky.setColorAt(1, QColor(low))
    painter.fillRect(image.rect(), sky)
    painter.setPen(QColor(0, 0, 0, 0))
    painter.setBrush(QColor(sun))
    painter.drawEllipse(QPointF(width * rng.uniform(0.25, 0.75), height * rng.uniform(0.25, 0.42)), height * 0.06, height * 0.06)
    for row in range(5):
        waves = [(rng.uniform(1.5, 4) * (row + 1) ** 0.5, rng.uniform(0, 6.3), rng.uniform(0.02, 0.05)) for _ in range(3)]
        base = 0.52 + row * 0.1
        points = [QPointF(x, height * (base + sum(size * math.sin(speed * x / width * 3 + shift) for speed, shift, size in waves)))
                  for x in range(0, width + 1, 12)]
        color, near = QColor(low), QColor(top).darker(130)
        share = (row + 1) / 5
        painter.setBrush(QColor(*(round(a + (b - a) * share) for a, b in zip(color.getRgb()[:3], near.getRgb()[:3], strict=True))))
        painter.drawPolygon(QPolygonF([QPointF(0, height), *points, QPointF(width, height)]))
    painter.end()
    exif = Pillow.Exif()
    exif[0x010F], exif[0x0110] = "Example", "Example Camera"
    more = exif.get_ifd(0x8769)
    more[0x9003], more[0x829A], more[0x829D], more[0x8827], more[0x920A] = "2026:07:14 20:41:00", Rational(1, 250), Rational(28, 5), 200, Rational(35, 1)
    Pillow.frombytes("RGB", (width, height), bytes(image.constBits()), "raw", "RGB", image.bytesPerLine()).save(path, quality=90, exif=exif)


def take(home, target):
    import driver
    import main
    from PySide6.QtWidgets import QApplication
    palette = Path(home, "config", "noctalia-viewer", "noctalia-palette.conf")
    palette.parent.mkdir(parents=True)
    palette.write_text("\n".join(DARK.split()))
    app = main.create_app()
    album = Path(home, "Summer")
    album.mkdir()
    for number in range(12):
        landscape(album / f"Summer {number + 1}.jpg", number)
    window = main.create_window(app)
    window.resize(1100, 720)
    window.show()

    def ready():
        driver.wait(lambda: not window.jobs.waiting and window.canvas.picture)
        driver.pause(0.2)

    def shot(name):
        QApplication.focusWidget() and window.setFocus()
        driver.pause(0.7)  # the controls may be fading in
        if not window.grab().save(str(target / f"{name}.png")):
            raise SystemExit(f"cannot write {target / name}.png")
    window.open(str(album / "Summer 1.jpg"))
    ready()
    shot("viewer")
    window.act("strip")
    window.act("details")
    ready()
    shot("details")
    palette.write_text("\n".join(LIGHT.split()))
    driver.wait(lambda: window.theme.roles["surface"] == "#e6e8fa")
    shot("light")
    palette.write_text("\n".join(DARK.split()))
    driver.wait(lambda: window.theme.roles["surface"] == "#16162c")
    window.act("details")
    window.open(str(album / "Summer 3.jpg"))
    ready()
    window.act("crop")
    window._set_ratio(3 / 2)
    window.canvas.crop.setRect(700, 500, 2100, 1400)
    window._crop_changed()
    shot("crop")
    window._cancel_crop()
    clip = album / "Summer 5.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-loop", "1", "-i", album / "Summer 5.jpg", "-vf", "crop=3600:2024,scale=1280:-2",
                    "-t", "95", "-r", "10", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", clip], check=True)
    window.open(str(clip))
    driver.wait(lambda: window.playing() and window.film.playing)
    window.film.seek(36000)
    driver.wait(lambda: window.film.position > 36000)
    ready()
    window.wake()
    shot("video")
    music = Path(home, "Music")
    music.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", album / "Summer 6.jpg", "-vf", "crop=2400:2400,scale=800:-1", music / "cover.jpg"], check=True)
    for number, title in enumerate(("Evening Hills", "Long Way Down", "First Light"), 1):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "214", "-metadata", f"title={title}",
                        "-metadata", "artist=Example Artist", "-metadata", "album=Summer", music / f"{number}.flac"], check=True)
    window.open(str(music / "1.flac"))
    driver.wait(lambda: window.playing() and window.film.playing and len(window.paths) == 3)
    window.film.seek(83000)
    driver.wait(lambda: window.film.position > 83000)
    ready()
    window.wake()
    shot("song")
    driver.close(window)


if __name__ == "__main__":
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "screenshots").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    import driver
    with tempfile.TemporaryDirectory(prefix="noctalia-viewer-shots-") as temporary:
        driver.isolate(temporary)
        os.environ["LC_ALL"] = "en_US.UTF-8"
        take(temporary, folder)
        sys.stdout.flush()
