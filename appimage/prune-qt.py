#!/usr/bin/env python3
"""Leave only what the app uses in a PySide6 folder: prune-qt.py <PySide6 folder>

Starts from the Qt modules and plugins listed here and follows the libraries they link to.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

MODULES = ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtDBus", "QtMultimedia")
PLUGINS = ("platforms/libqxcb.so", "platforms/libqwayland*.so", "platforms/libqoffscreen.so", "platformthemes/libqxdgdesktopportal.so",
           "imageformats/*.so", "iconengines/*.so", "platforminputcontexts/*.so", "xcbglintegrations/*.so",
           "multimedia/*.so", "wayland-shell-integration/*.so", "wayland-decoration-client/*.so", "wayland-graphics-integration-client/*.so")
UNUSED = {"libqpdf.so", "libqtvirtualkeyboardplugin.so"}


def needed(path):
    text = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True, check=True).stdout
    return re.findall(r"NEEDED.*\[(.+?)\]", text)


def main(root):
    lib, plugins = root / "Qt" / "lib", root / "Qt" / "plugins"
    keep = {path for name in MODULES for path in root.glob(f"{name}.abi3.so")}
    if len(keep) != len(MODULES):
        raise SystemExit("a Qt module is missing")
    keep |= {path for pattern in PLUGINS for path in plugins.glob(pattern) if path.name not in UNUSED}
    keep |= set(root.glob("libpyside6.abi3.so*"))
    queue = list(keep)
    while queue:
        for name in needed(queue.pop()):
            for folder in (lib, root):
                path = folder / name
                if path.exists() and path not in keep:
                    keep.add(path)
                    queue.append(path)
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            if not any(path.iterdir()):
                path.rmdir()
        elif path not in keep and not (path.parent == root and path.suffix == ".py"):
            path.unlink()
    shutil.rmtree(root / "scripts", ignore_errors=True)
    print(f"kept {sum(1 for path in keep if path.parent == lib)} Qt libraries")


main(Path(sys.argv[1]))
