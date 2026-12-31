"""The pictures that were opened last, with small previews, for the panel of the Noctalia plugin.

recent.json: {"pictures": [{"path": …, "preview": …}]}, the newest first. Only the user can read these files.
"""

import contextlib
import hashlib
import json
import os
import tempfile

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt

from paths import app_data_dir

COUNT, EDGE = 24, 240


def _listing():
    return os.path.join(app_data_dir(), "recent.json")


def _preview(path):
    name = hashlib.sha256(os.fsencode(path)).hexdigest()[:24]
    return os.path.join(app_data_dir(), "recent", name + ".jpg")


def write_private(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".new.")  # mode 600
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temporary, path)
    except OSError:
        os.unlink(temporary)
        raise


def paths():
    try:
        with open(_listing(), encoding="utf-8") as handle:
            stored = json.load(handle)
        return [entry["path"] for entry in stored["pictures"] if isinstance(entry["path"], str)][:COUNT]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def add(path):
    if not path.isprintable():  # not a name that JSON and the plugin could carry
        return
    kept = [path, *(other for other in paths() if other != path)][:COUNT]
    text = json.dumps({"pictures": [{"path": name, "preview": _preview(name)} for name in kept]}, ensure_ascii=False, indent=1)
    with contextlib.suppress(OSError):
        write_private(_listing(), text.encode())
        wanted = {os.path.basename(_preview(name)) for name in kept}
        folder = os.path.join(app_data_dir(), "recent")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        for name in os.listdir(folder):
            if name not in wanted:
                os.unlink(os.path.join(folder, name))


def jpeg(image, edge):
    image = image.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    return bytes(data.data()) if image.save(buffer, "JPEG", 85) else b""


def add_preview(picture):
    """Store the small picture of a loader.Picture if it is one of the recent ones."""
    if picture.path not in paths():
        return
    data = jpeg(picture.levels[-1], EDGE)
    if data:
        with contextlib.suppress(OSError):
            write_private(_preview(picture.path), data)


def clear():
    folder = os.path.join(app_data_dir(), "recent")
    with contextlib.suppress(OSError):
        os.unlink(_listing())
    with contextlib.suppress(OSError):
        for name in os.listdir(folder):
            os.unlink(os.path.join(folder, name))
