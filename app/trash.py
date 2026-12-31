"""The desktop's trash (freedesktop.org Trash specification 1.0), with undo. Qt-free.

Nothing here ever deletes a picture: when the trash can't take a file, TrashError is raised and the file stays.
"""

import contextlib
import os
import stat
import time
import urllib.parse
from dataclasses import dataclass


class TrashError(Exception):
    pass


@dataclass(frozen=True)
class Item:
    original: str  # where the file was
    file: str      # where it is now, in the trash
    info: str      # its .trashinfo


def _mount_point(path):
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def _home_trash():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "Trash")


def _device(path):
    """The device of `path` or of its nearest existing parent."""
    while True:
        try:
            return os.stat(path).st_dev
        except FileNotFoundError:
            path = os.path.dirname(path)


def _trash_for(path):
    """(trash folder, top folder or None) on the same filesystem as `path`, so that moving never copies."""
    device = os.lstat(path).st_dev
    home = _home_trash()
    if _device(home) == device:
        return home, None
    top = _mount_point(os.path.dirname(path))
    shared = os.path.join(top, ".Trash")
    with contextlib.suppress(OSError):
        info = os.lstat(shared)
        if stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX:
            return os.path.join(shared, str(os.getuid())), top
    return os.path.join(top, f".Trash-{os.getuid()}"), top


def _reserve(path):
    """Create the .trashinfo first (the specification's order); returns the Item to fill."""
    trash, top = _trash_for(path)
    files, infos = os.path.join(trash, "files"), os.path.join(trash, "info")
    for folder in (trash, files, infos):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if os.path.islink(folder) and top is not None:
            raise TrashError(f"unsafe trash folder: {folder}")
    shown = os.path.relpath(path, top) if top else path
    text = f"[Trash Info]\nPath={urllib.parse.quote(os.fsencode(shown))}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
    stem, extension = os.path.splitext(os.path.basename(path))
    for number in range(1, 100000):
        name = f"{stem}{extension}" if number == 1 else f"{stem}.{number}{extension}"
        info = os.path.join(infos, name + ".trashinfo")
        try:
            handle = os.open(info, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(handle, "w", encoding="ascii") as out:
            out.write(text)
        item = Item(path, os.path.join(files, name), info)
        if not os.path.lexists(item.file):
            return item
        os.unlink(info)
    raise TrashError("no free name in the trash")


def _fill(path, action):
    path = os.path.abspath(path)
    try:
        item = _reserve(path)
    except OSError as error:
        raise TrashError(error.strerror or str(error)) from error
    try:
        action(path, item.file)
    except OSError as error:
        with contextlib.suppress(OSError):
            os.unlink(item.info)
        raise TrashError(error.strerror or str(error)) from error
    return item


def move(path):
    """Move `path` to the trash (a link itself, not what it points to)."""
    return _fill(path, os.rename)


def keep(path):
    """Put a second name of the file `path` into the trash. The file also stays where it is, so that a new version
    can replace it afterwards without a moment in which no file is there."""
    def link_or_copy(source, target):
        try:
            os.link(source, target)
        except OSError:  # a filesystem without hard links
            _copy(source, target)
    return _fill(path, link_or_copy)


def _copy(source, target):
    import shutil
    try:
        with open(source, "rb") as read, open(target, "xb") as write:
            shutil.copyfileobj(read, write, 1 << 20)
            write.flush()
            os.fsync(write.fileno())
        shutil.copystat(source, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(target)
        raise


def forget(item):
    """Take back keep(): the file is still at its place, so only the trash's own name of it goes."""
    if not os.path.lexists(item.original):
        raise TrashError("the original is gone; its copy stays in the trash")
    for path in (item.file, item.info):
        with contextlib.suppress(OSError):
            os.unlink(path)


def restore(item, replace=False):
    """Move a file back. Without `replace`, a file that took its place meanwhile is never overwritten."""
    try:
        os.makedirs(os.path.dirname(item.original), exist_ok=True)
        if replace:
            os.replace(item.file, item.original)
        else:
            place(item.file, item.original)
    except FileExistsError as error:
        raise TrashError("another file has this name now") from error
    except OSError as error:
        raise TrashError(error.strerror or str(error)) from error
    with contextlib.suppress(OSError):
        os.unlink(item.info)


def place(source, target):
    """Move a file to a free name; FileExistsError when there is one already."""
    if os.path.islink(source):
        linked = False
    else:
        try:
            os.link(source, target)  # fails when target exists, unlike rename
            linked = True
        except FileExistsError:
            raise
        except OSError:
            linked = False
    if linked:
        os.unlink(source)
    elif os.path.lexists(target):
        raise FileExistsError(target)
    else:
        os.rename(source, target)
