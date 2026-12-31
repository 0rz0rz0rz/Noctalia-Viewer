# Vendored from Umbriel-Settings (MIT), adapted for Noctalia Viewer.
"""One app window per user: a second launch raises the running window and exits.

The running window shows the picture that the second launch asked for.
"""

import contextlib
import fcntl
import json
import os
import socket
import sys


def socket_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        import tempfile
        runtime = tempfile.gettempdir()
    return os.path.join(runtime, f"noctalia-viewer-{os.getuid()}.sock")


def hand_over(message, path=None, timeout=1.0):
    """Send `message` to a running app; False when none answers (then this process becomes the app). Without Qt, which takes
    longer to load than all the rest: showing a picture in the window that runs is meant to be instant."""
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    with connection:
        try:
            connection.connect(path or socket_path())
        except OSError:
            return False
        with contextlib.suppress(OSError):
            connection.sendall(json.dumps(message).encode("utf-8"))
    return True  # an app is running even if the message got lost; a second window must not start


def _make_server():
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtNetwork import QLocalServer

    class InstanceServer(QObject):
        """Listens for later launches; emits `activated` with each launch's message (a dict)."""

        activated = Signal(dict)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.server = QLocalServer(self)
            self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            self.server.newConnection.connect(self._accept)

        def listen(self, path=None):
            path = path or socket_path()
            QLocalServer.removeServer(path)  # left behind by an app that crashed; nobody answered on it
            return self.server.listen(path)

        def _accept(self):
            while self.server.hasPendingConnections():
                caller = self.server.nextPendingConnection()
                caller.setParent(self)
                chunks = []
                caller.readyRead.connect(lambda s=caller, c=chunks: c.append(bytes(s.readAll().data())))
                caller.disconnected.connect(lambda s=caller, c=chunks: self._finish(s, c))

        def _finish(self, caller, chunks):
            chunks.append(bytes(caller.readAll().data()))
            caller.deleteLater()
            try:
                message = json.loads(b"".join(chunks).decode("utf-8") or "{}")
            except (UnicodeError, ValueError):
                return
            if isinstance(message, dict):
                self.activated.emit(message)

    return InstanceServer


def claim(message, path=None, meanwhile=None):
    """Return an InstanceServer when this process is the app, or None after handing over to a running one.
    Asking and listening happen under a lock: Qt's listen replaces any socket file, so of two launches at once
    the second would otherwise take the socket from the first and both would open a window.
    `meanwhile` runs before Qt is loaded, when it is clear that this process is the app."""
    path = path or socket_path()
    with open(path + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if hand_over(message, path):
            return None
        if meanwhile:
            meanwhile()
        server = _make_server()()
        if not server.listen(path):
            print(f"Noctalia Viewer: single-instance socket unavailable: {server.server.errorString()}",
                  file=sys.stderr)
        return server
