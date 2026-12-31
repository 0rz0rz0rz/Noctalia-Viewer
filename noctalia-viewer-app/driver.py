"""Run the window without a user: for --selftest, tests/ and tools/screenshots.py."""

import os
import time


def pause(seconds=0.05):
    wait(lambda: False, seconds, strict=False)


def wait(condition, seconds=10, strict=True):
    """Keep the window running until `condition()`. The short sleeps let the worker threads run."""
    from PySide6.QtCore import QCoreApplication
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            if strict:
                raise RuntimeError("timed out")
            return
        QCoreApplication.processEvents()
        time.sleep(0.002)


def shown(window, path):
    """Wait until `path` is on the screen."""
    wait(lambda: window.path == str(path) and window.canvas.picture and window.canvas.picture.path == str(path))


def settled(window):
    """Wait until the worker threads are done and the window has their results, which arrive a moment later."""
    wait(lambda: not window.jobs.waiting)
    pause()


def isolate(home):
    """Keep the user's settings, recent pictures and trash out of it, and the window off the desktop."""
    os.environ.update(XDG_DATA_HOME=f"{home}/data", XDG_CONFIG_HOME=f"{home}/config", XDG_STATE_HOME=f"{home}/state",
                      QT_QPA_PLATFORM="offscreen")
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE"):
        os.environ.pop(name, None)


def close(window):
    from PySide6.QtCore import QCoreApplication, QEvent
    from save import Edit
    window.canvas.edit = Edit()
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
