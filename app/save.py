"""Write a turned or cropped picture without risking the original.

The new file is written next to the original, synced, read back and compared; only then does it replace the original
in one step. When pixels are cut off or encoded again with a loss, the original also goes to the trash.
"""

import contextlib
import io
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass, field

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QImage, QImageReader, QTransform

import metadata
import trash

LOSSLESS, LOSSY, COPY_ONLY = "lossless", "lossy", "copy"


class SaveError(Exception):
    """`key` names the message in the translations."""

    def __init__(self, key, detail=""):
        super().__init__(key + (f": {detail}" if detail else ""))
        self.key, self.detail = key, detail


@dataclass(frozen=True)
class Edit:
    """What the user did: a crop in pixels of the upright original, then quarter turns clockwise."""
    turns: int = 0
    crop: tuple | None = None  # x, y, width, height

    def __bool__(self):
        return self.turns % 4 != 0 or self.crop is not None

    def size(self, full):
        width, height = self.crop[2:] if self.crop else full
        return (height, width) if self.turns % 2 else (width, height)

    def apply(self, image):
        if self.crop:
            image = image.copy(QRect(*self.crop))
        if self.turns % 4:
            image = image.transformed(QTransform().rotate(90 * (self.turns % 4)))
        return image


@dataclass(frozen=True)
class Plan:
    """How an edit can be saved. `kind`: lossless, lossy (say so first), copy (this file can't be replaced)."""
    kind: str
    format: str
    reason: str = ""  # translation key: what gets lost, or why only a copy is possible


@dataclass
class Saved:
    path: str
    stamp: tuple
    backup: trash.Item | None = None
    lost: list = field(default_factory=list)


def stamp(path):
    info = os.stat(path)
    return info.st_mtime_ns, info.st_size, info.st_ino


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def _format(data):
    if data[:2] == b"\xff\xd8":
        return "jpeg"
    if data[:8] == metadata.PNG_SIGNATURE:
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] in (b"II*\0", b"MM\0*"):
        return "tiff"
    return "bmp" if data[:2] == b"BM" else ""


def plan(data, edit):
    """Decide how to save. Works on the file's bytes, not on its name."""
    kind = _format(data)
    try:
        if kind == "jpeg":
            if not edit.crop:
                metadata.rotate_jpeg(data, edit.turns)
                return Plan(LOSSLESS, kind)
            frame = next((data[start + 4:end] for marker, start, end in metadata.jpeg_segments(data)
                          if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC)), b"")
            if len(frame) < 6 or frame[0] != 8 or frame[5] not in (1, 3):
                return Plan(COPY_ONLY, kind, "why.format")
            metadata.jpeg_with_metadata(data, data, 1, 1)  # damaged metadata shows now, not while saving
            return Plan(LOSSY, kind, "loss.extras" if metadata.jpeg_has_extras(data) else "loss.recompress")
        if kind == "png":
            names = [name for name, _ in metadata.png_chunks(data)]
            return Plan(COPY_ONLY, kind, "why.animated") if b"acTL" in names else Plan(LOSSLESS, kind)
        if kind == "webp":
            chunks = dict(metadata.webp_chunks(data))
            if b"ANIM" in chunks or b"ANMF" in chunks:
                return Plan(COPY_ONLY, kind, "why.animated")
            return Plan(LOSSLESS, kind) if b"VP8L" in chunks else Plan(LOSSY, kind, "loss.recompress")
        if kind == "tiff":
            if metadata.Tiff(data).next:
                return Plan(COPY_ONLY, kind, "why.pages")
            return Plan(COPY_ONLY, kind, "why.format") if edit.crop else Plan(LOSSLESS, kind)
    except metadata.MetadataError:
        return Plan(COPY_ONLY, kind, "why.damaged")
    return Plan(LOSSLESS, kind) if kind == "bmp" else Plan(COPY_ONLY, kind, "why.format")


# -- encoding ------------------------------------------------------------------------------------------------------

def decode(data):
    """The upright picture from a file's bytes, with its own color space."""
    raw = QByteArray(data)
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise SaveError("save.unreadable", reader.errorString())
    return upright(image, data)


def upright(image, data):
    """Qt turns JPEG, TIFF and HEIF by their orientation, but not PNG and WebP."""
    if data[:4] not in (b"\x89PNG", b"RIFF"):
        return image
    blob = metadata.find_exif(data)
    try:
        orientation = metadata.Tiff(blob).orientation() if blob else 1
    except metadata.MetadataError:
        return image
    if orientation in (2, 4, 5, 7):
        image = image.transformed(QTransform().scale(1, -1) if orientation == 4 else QTransform().scale(-1, 1))
    quarter = {6: 1, 7: 1, 3: 2, 5: 3, 8: 3}.get(orientation, 0)
    return image.transformed(QTransform().rotate(90 * quarter)) if quarter else image


def _qt_encode(image, name):
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, name):
        raise SaveError("save.encode")
    return bytes(raw.data())


def encode(data, edit, how):
    """The bytes of the edited picture in the same format, with the metadata of `data`."""
    if how.format == "jpeg" and not edit.crop:
        return metadata.rotate_jpeg(data, edit.turns)
    if how.format == "tiff":
        return metadata.with_orientation(data, metadata.turned(metadata.Tiff(data).orientation(), edit.turns))
    if how.format == "png" and metadata.png_chunks(data)[0][1][8] == 16:  # Pillow has no 16 bit color
        image = edit.apply(decode(data))
        return metadata.png_with_metadata(_qt_encode(image, "PNG"), data, image.width(), image.height())
    from PIL import Image, ImageOps
    from PIL.JpegImagePlugin import get_sampling
    Image.MAX_IMAGE_PIXELS = None  # the viewer has already shown it; its own limit applies
    out = io.BytesIO()
    with Image.open(io.BytesIO(data)) as source:
        source.load()
        options = {}
        if how.format == "jpeg":
            options = {"qtables": source.quantization, "subsampling": get_sampling(source), "optimize": True,
                       "progressive": bool(source.info.get("progressive")), "dpi": source.info.get("dpi", (0, 0))}
        elif how.format == "webp":
            options = {"lossless": True, "exact": True} if how.kind == LOSSLESS else {"quality": 95, "method": 5}
            options |= {"icc_profile": source.info.get("icc_profile"), "xmp": metadata.xmp_with_orientation(
                source.info.get("xmp") or b"", 1)}
        image = ImageOps.exif_transpose(source) if how.format != "bmp" else source.copy()
        if edit.crop:
            x, y, width, height = edit.crop
            image = image.crop((x, y, x + width, y + height))
        if edit.turns % 4:
            image = image.transpose({1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180,
                                     3: Image.Transpose.ROTATE_90}[edit.turns % 4])
        blob = metadata.find_exif(data)
        if how.format == "webp":
            options["exif"] = metadata.for_new_pixels(blob, *image.size) if blob else b""
        image.save(out, how.format.upper(), **options)
        size = image.size
    if how.format == "jpeg":
        return metadata.jpeg_with_metadata(out.getvalue(), data, *size)
    if how.format == "png":
        return metadata.png_with_metadata(out.getvalue(), data, *size)
    return out.getvalue()


def _check(new, data, edit, how):
    """Read the new file back. Anything unexpected stops the save while the original is still untouched."""
    before, after = decode(data), decode(new)
    expected = edit.apply(before)
    if after.size() != expected.size():
        raise SaveError("save.check")
    if how.kind == LOSSLESS:
        depth = QImage.Format.Format_RGBA64 if before.depth() > 32 else QImage.Format.Format_ARGB32
        if after.convertToFormat(depth) != expected.convertToFormat(depth):
            raise SaveError("save.check")
        return
    small = [image.scaled(32, 32, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
             .convertToFormat(QImage.Format.Format_RGB888) for image in (after, expected)]
    lines = [b"".join(bytes(image.constScanLine(y))[:96] for y in range(32)) for image in small]
    if max(abs(a - b) for a, b in zip(*lines, strict=True)) > 24:
        raise SaveError("save.check")


# -- writing -------------------------------------------------------------------------------------------------------

def _temporary(folder, name, data, like=None):
    handle, path = tempfile.mkstemp(dir=folder, prefix=".", suffix=f".{name[-40:]}.tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            if like:
                shutil.copymode(like, path)
                with contextlib.suppress(OSError):  # tags and ratings of the file manager
                    for attribute in os.listxattr(like):
                        with contextlib.suppress(OSError):
                            os.setxattr(path, attribute, os.getxattr(like, attribute))
            else:
                mask = os.umask(0)
                os.umask(mask)
                os.chmod(path, 0o666 & ~mask)
            os.fsync(out.fileno())
        if read_bytes(path) != data:
            raise SaveError("save.check")
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(path)
        raise
    return path


def _sync_folder(folder):
    with contextlib.suppress(OSError):
        handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)


def _guard(work):
    """Turn whatever goes wrong while saving into a SaveError; the original is untouched then."""
    try:
        return work()
    except SaveError:
        raise
    except trash.TrashError as error:
        raise SaveError("save.trash", str(error)) from error
    except PermissionError as error:
        raise SaveError("save.permission") from error
    except OSError as error:
        raise SaveError("save.failed", error.strerror or str(error)) from error
    except MemoryError as error:
        raise SaveError("save.memory") from error
    except Exception as error:  # a decoder or encoder that gives up on a damaged file
        raise SaveError("save.failed", f"{type(error).__name__}: {error}") from error


def replace(path, edit, seen):
    """Save over the original. `seen` is its stamp() from when it was shown."""
    def work():
        real = os.path.realpath(path)  # a link keeps pointing to the picture
        if not os.access(real, os.W_OK):
            raise SaveError("save.permission")  # a read-only file is meant to stay as it is
        if stamp(real) != seen:
            raise SaveError("save.changed")
        data = read_bytes(real)
        how = plan(data, edit)
        if how.kind == COPY_ONLY:
            raise SaveError(how.reason)
        new = encode(data, edit, how)
        _check(new, data, edit, how)
        temporary, backup = _temporary(os.path.dirname(real), os.path.basename(real), new, like=real), None
        try:
            if edit.crop or how.kind == LOSSY:
                backup = trash.keep(real)
            if stamp(real) != seen:
                raise SaveError("save.changed")
            os.replace(temporary, real)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            if backup:
                with contextlib.suppress(trash.TrashError):
                    trash.forget(backup)
            raise
        _sync_folder(os.path.dirname(real))
        return Saved(path, stamp(real), backup)
    return _guard(work)


def undo_replace(saved):
    """Bring back the original that a crop put into the trash."""
    def work():
        if stamp(saved.backup.original) != saved.stamp:
            raise SaveError("save.changed")
        trash.restore(saved.backup, replace=True)
    return _guard(work)


def copy_name(path, extension=None, number=1):
    stem, own = os.path.splitext(path)
    return f"{stem}-edited{'' if number == 1 else f'-{number}'}{extension or own}"


def save_copy(path, edit, seen=None):
    """Save next to the original under a free name; the original stays. Formats that can't be written become PNG."""
    def work():
        data = read_bytes(path)
        if seen and stamp(path) != seen:
            raise SaveError("save.changed")
        how, lost, extension = plan(data, edit), [], None
        if how.kind == COPY_ONLY:
            image = edit.apply(decode(data))
            if image.format() == QImage.Format.Format_CMYK8888:
                from loader import to_screen
                image = to_screen(image)
            new, extension = _qt_encode(image, "PNG"), ".png"
            if decode(new).size() != image.size():
                raise SaveError("save.check")
            lost.append("loss.metadata")
        else:
            new = encode(data, edit, how) if edit else data
            if edit:
                _check(new, data, edit, how)
        temporary = _temporary(os.path.dirname(os.path.abspath(path)), os.path.basename(path), new)
        try:
            for number in range(1, 10000):
                target = copy_name(path, extension, number)
                try:
                    trash.place(temporary, target)
                    break
                except FileExistsError:
                    continue
            else:
                raise SaveError("save.failed")
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise
        _sync_folder(os.path.dirname(target))
        return Saved(target, stamp(target), None, lost)
    return _guard(work)
