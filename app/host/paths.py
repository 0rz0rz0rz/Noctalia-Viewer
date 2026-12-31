# Vendored from Umbriel-Settings (MIT), adapted for Noctalia Viewer.
"""Where the app keeps its own data, and how it watches files."""

import os


def app_data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "noctalia-viewer")


def watch_with_parents(watcher, files, prune=False):
    """Watch the existing `files` and their folders on a QFileSystemWatcher; return the paths added.

    Editors and theme tools replace files atomically, which ends a file watch; the folder's change signal
    lets the caller call this again to re-add it. `prune` drops watches on anything else.
    """
    wanted = [path for path in files if os.path.exists(path)]
    wanted += sorted({os.path.dirname(path) for path in files if os.path.isdir(os.path.dirname(path))})
    current = watcher.files() + watcher.directories()
    if prune:
        stale = [path for path in current if path not in wanted]
        if stale:
            watcher.removePaths(stale)
    missing = [path for path in wanted if path not in current]
    if missing:
        watcher.addPaths(missing)
    return missing
