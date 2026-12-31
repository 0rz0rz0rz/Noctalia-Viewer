"""Decode pictures in background threads and keep the ones next to the current picture ready.

Every picture file is untrusted: a broken, huge or unreadable one ends in a LoadError with a message, never in a
frozen window.
"""

import contextlib
import itertools
import os
import queue
import stat
import sys
import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QColorSpace, QImage, QImageIOHandler, QImageReader

import folder
import metadata
import save
import tags

LIMIT_MB = 2048  # of decoded pixels: about 500 megapixels
SMALLEST_LEVEL = 1200
SVG_SIZE = 4096  # drawings are rendered this large, so that zooming in stays sharp
WORKERS = 3
COVER = 1000  # pixels, of a song


class LoadError(Exception):
    def __init__(self, key, **values):
        super().__init__(key)
        self.key, self.values = key, values


@dataclass
class Picture:
    path: str
    width: int  # upright, in pixels of the file
    height: int
    levels: list  # QImages of the whole picture, largest first
    complete: bool  # the largest level has every pixel of the file
    stamp: tuple
    animated: bool = False
    alpha: bool = False
    video: bool = False
    length: int = 0  # of a video or song, in ms
    song: dict | None = None  # title, artist and album, as far as they are known; `levels` has the cover or nothing

    @property
    def size(self):
        return self.width, self.height


def allowed_mb():
    """Never more than half of the free memory."""
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            free = next(int(line.split()[1]) for line in handle if line.startswith("MemAvailable:")) // 1024
        return max(128, min(LIMIT_MB, free // 2))
    except (OSError, StopIteration, ValueError):
        return LIMIT_MB


def check_file(path):
    try:
        info = os.stat(path)
        if stat.S_ISDIR(info.st_mode):
            raise LoadError("error.folder")
        if not stat.S_ISREG(info.st_mode):  # reading a pipe or a device could wait forever
            raise LoadError("error.special")
        with open(path, "rb") as handle:
            head = handle.read(16)
    except FileNotFoundError as error:
        raise LoadError("error.missing") from error
    except PermissionError as error:
        raise LoadError("error.permission") from error
    except OSError as error:
        raise LoadError("error.read", detail=error.strerror or "") from error
    if not head:
        raise LoadError("error.empty")
    return (info.st_mtime_ns, info.st_size, info.st_ino), head


def make_reader(path):
    reader = QImageReader(path)
    if not reader.canRead():  # a wrong extension: look at the content instead
        reader = QImageReader(path)
        reader.setDecideFormatFromContent(True)
        if not reader.canRead():
            raise LoadError("error.format")
    reader.setAutoTransform(True)
    return reader


def decode_with_pillow(path):
    """For formats that this Qt has no plugin for: the AppImage's Qt lacks AVIF and some old ones."""
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = None  # the limit below counts instead
    try:
        source = Image.open(path)
    except Exception as error:  # Pillow's plugins raise all kinds of errors for files that are not theirs
        raise LoadError("error.format") from error
    with source:
        if source.width * source.height * 4 > QImageReader.allocationLimit() << 20:
            raise LoadError("error.huge", width=source.width, height=source.height)
        try:
            profile = source.info.get("icc_profile")
            picture = ImageOps.exif_transpose(source)
            alpha = "A" in picture.getbands() or "transparency" in picture.info
            picture = picture.convert("RGBA" if alpha else "RGB")
            data = picture.tobytes()
        except MemoryError:
            raise
        except Exception as error:
            raise LoadError("error.broken") from error
    depth, form = (4, QImage.Format.Format_RGBA8888) if alpha else (3, QImage.Format.Format_RGB888)
    image = QImage(data, picture.width, picture.height, picture.width * depth, form).copy()  # copy: data goes away
    space = QColorSpace.fromIccProfile(profile) if profile else QColorSpace()
    if space.isValid() and space.colorModel() == QColorSpace.ColorModel.Rgb:
        image.setColorSpace(space)
    return image


def decode_video(path):
    """The first frame of a video, and its length in ms."""
    return player().first_frame(path)


def player():
    try:
        import player
    except ImportError as error:
        library = str(error).split(":")[0]  # "libpulse.so.0: cannot open shared object file: …"
        raise (LoadError("error.library", name=library) if ".so" in library else LoadError("error.multimedia")) from error
    return player


def folder_cover(path):
    """cover.jpg and the like, next to the song."""
    names = {f"{name}.{kind}" for name in ("cover", "folder", "front", "album") for kind in ("jpg", "jpeg", "png", "webp")}
    place = os.path.dirname(path)
    with contextlib.suppress(OSError, LoadError):
        for name in sorted(os.listdir(place)):
            if name.lower() in names:
                return decode(os.path.join(place, name), (COVER, COVER)).levels[0]
    return None


def decode_song(path, seen):
    found, length = player().song_tags(path)
    if folder.extension(path) in ("ogg", "oga", "opus"):
        more = tags.read(path)
        cover = QImage.fromData(more.pop("cover", b""))
        found = {**more, **({} if cover.isNull() else {"cover": cover}), **found}
    cover = found.pop("cover", None) or folder_cover(path)
    levels = []
    if cover is not None and not cover.isNull():
        if max(cover.width(), cover.height()) > COVER:
            cover = cover.scaled(QSize(COVER, COVER), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        levels = [to_screen(cover)]
    width, height = levels[0].size().toTuple() if levels else (1, 1)
    return Picture(path, width, height, levels, True, seen, length=length, song=found)


def is_turned(reader):
    return bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)


def to_screen(image):
    """sRGB in a format that is fast to draw."""
    space, srgb = image.colorSpace(), QColorSpace(QColorSpace.NamedColorSpace.SRgb)
    alpha = image.hasAlphaChannel()
    target = QImage.Format.Format_ARGB32_Premultiplied if alpha else QImage.Format.Format_RGB32
    if space.isValid() and space != srgb:
        converted = image.convertedToColorSpace(srgb, target)
        if not converted.isNull():
            return converted
    return image if image.format() == target else image.convertToFormat(target)


def build_levels(image):
    """The picture and halved copies of it. Drawing from the closest one is fast and doesn't flicker when zoomed out."""
    levels = [image]
    while max(levels[-1].width(), levels[-1].height()) > 2 * SMALLEST_LEVEL:
        last = levels[-1]
        levels.append(last.scaled(max(1, last.width() // 2), max(1, last.height() // 2), Qt.AspectRatioMode.IgnoreAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation))
    return levels


def decode(path, box=None):
    """A Picture. With `box` (pixels), only as large as needed to fill it, which saves time and a lot of memory."""
    QImageReader.setAllocationLimit(allowed_mb())
    seen, head = check_file(path)
    if folder.is_video(path):
        image, length = decode_video(path)
        picture = finish(path, seen, image, None)
        picture.video, picture.length, picture.alpha = True, length, False
        return picture
    if folder.is_song(path):
        return decode_song(path, seen)
    try:
        reader = make_reader(path)
    except LoadError:
        return finish(path, seen, decode_with_pillow(path), box)
    form = bytes(reader.format().data())
    drawing = form in (b"svg", b"svgz")
    size, turned = reader.size(), is_turned(reader)
    if size.isValid():
        if size.width() * size.height() * 4 > QImageReader.allocationLimit() << 20:
            raise LoadError("error.huge", width=size.width(), height=size.height())
        whole = size.transposed() if turned else size
        wanted = None
        if drawing:
            wanted = size.scaled(QSize(SVG_SIZE, SVG_SIZE), Qt.AspectRatioMode.KeepAspectRatio)
        elif box and form == b"jpeg":
            fit = whole.scaled(QSize(*box), Qt.AspectRatioMode.KeepAspectRatio)
            if fit.width() * 1.4 < whole.width():
                wanted = fit.transposed() if turned else fit
        if wanted and not wanted.isEmpty():
            reader.setScaledSize(wanted)
    else:
        whole = wanted = None
    image = reader.read()
    if image.isNull():
        if reader.error() == QImageReader.ImageReaderError.UnsupportedFormatError:
            raise LoadError("error.format")
        raise LoadError("error.broken")
    if head[:4] in (b"\x89PNG", b"RIFF"):
        old = image.size()
        image = save.upright(image, save.read_bytes(path))
        if whole is None or image.size() != old:
            whole = image.size()
    if whole is None or (wanted is None and image.size() != whole):
        whole = image.size()
    animated = reader.supportsAnimation() and reader.imageCount() != 1
    return finish(path, seen, image, None if drawing else box, whole, drawing or wanted is None, animated)


def finish(path, seen, image, box, whole=None, complete=True, animated=False):
    whole = whole or image.size()
    image = to_screen(image)
    if image.isNull():
        raise LoadError("error.memory")
    if box and complete and image.width() > 1.4 * box[0] and image.height() > 1.4 * box[1]:
        # a neighbor in a format that can't be read smaller: keep only what the window shows
        image = image.scaled(QSize(*box), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        complete = False
    levels = build_levels(image) if complete else [image]
    return Picture(path, whole.width(), whole.height(), levels, complete, seen, animated, image.hasAlphaChannel())


def decode_thumbnail(path, edge):
    QImageReader.setAllocationLimit(allowed_mb())
    head = check_file(path)[1]
    if folder.is_video(path):
        return to_screen(decode_video(path)[0].scaled(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                      Qt.TransformationMode.SmoothTransformation))
    try:
        reader = make_reader(path)
    except LoadError:
        image = to_screen(decode_with_pillow(path))
        return image.scaled(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    size = reader.size()
    if size.isValid():
        if size.width() * size.height() * 4 > QImageReader.allocationLimit() << 20:
            raise LoadError("error.huge", width=size.width(), height=size.height())
        if bytes(reader.format().data()) in (b"jpeg", b"svg", b"svgz") and max(size.width(), size.height()) > edge:
            reader.setScaledSize(size.scaled(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    image = reader.read()
    if image.isNull():
        raise LoadError("error.broken")
    if max(image.width(), image.height()) > edge:
        image = image.scaled(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
    if head[:4] in (b"\x89PNG", b"RIFF"):
        image = save.upright(image, save.read_bytes(path))
    return to_screen(image)


def details(path):
    """What the details card shows about the file; runs in a worker."""
    info = os.stat(path)
    if folder.is_video(path) or folder.is_song(path):
        return {"bytes": info.st_size, "modified": info.st_mtime}
    with open(path, "rb") as handle:
        blob = metadata.find_exif(handle.read())
    return {"bytes": info.st_size, "modified": info.st_mtime, **(metadata.camera_details(blob) if blob else {})}


class Loader(QObject):
    """Runs jobs in worker threads, the most urgent first. A job that nobody waits for any more is skipped."""

    done = Signal(object, object)  # job key, result (a LoadError when it failed)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs, self.order, self.lock = queue.PriorityQueue(), itertools.count(), threading.Lock()
        self.waiting = {}  # key → job number; the newest request for a key counts
        self.closed = False
        for _ in range(WORKERS):
            threading.Thread(target=self._work, daemon=True).start()

    def request(self, key, priority, function, *args):
        with self.lock:
            if self.closed or key in self.waiting:
                return
            number = next(self.order)
            self.waiting[key] = number
        self.jobs.put((priority, number, key, function, args))

    def cancel(self, unwanted):
        """Forget queued jobs whose key makes `unwanted(key)` true. One that is running finishes unheard."""
        with self.lock:
            for key in [key for key in self.waiting if unwanted(key)]:
                del self.waiting[key]

    def close(self):
        with self.lock:
            self.closed = True
            self.waiting.clear()

    def _work(self):
        while True:
            _, number, key, function, args = self.jobs.get()
            with self.lock:
                if self.waiting.get(key) != number:
                    continue
            try:
                result = function(*args)
            except (LoadError, save.SaveError) as error:
                result = error
            except MemoryError:
                result = LoadError("error.memory")
            except Exception as error:
                print(f"Noctalia Viewer: {type(error).__name__} while reading a picture", file=sys.stderr)  # no file names in logs
                result = LoadError("error.broken")
            with self.lock:
                if self.closed or self.waiting.get(key) != number:
                    continue
                del self.waiting[key]
            self.done.emit(key, result)
