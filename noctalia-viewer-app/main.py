#!/usr/bin/env python3
"""Entry point of the picture viewer.

    main.py [picture, video or folder]    open it; a window that is already open shows it instead
    main.py --selftest [picture.png]   check the app without a window, save a picture of it and exit
"""

import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (os.path.join(APP_DIR, "host"), APP_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

APP_ID = "noctalia-viewer"


def create_app():
    # The desktop portal brings the desktop's own file dialog (in Noctalia: Luciole's). KDE's theme has one itself.
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"):
        os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"
    # Qt Multimedia would try out every graphics interface first, which takes a second. The frames are drawn without the
    # graphics card, so decoding on it gains little; to use it anyway, set DECODING to "vaapi" or "cuda".
    for kind in ("ENCODING", "DECODING"):
        os.environ.setdefault(f"QT_FFMPEG_{kind}_HW_DEVICE_TYPES", ",")
    os.environ["QT_FFMPEG_PROTOCOL_WHITELIST"] = "file"  # a file must not make the app go online
    from PySide6.QtWidgets import QApplication
    from strings import t
    QApplication.setStyle("Fusion")  # the style sheet draws everything; don't load the desktop's style for it
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(t("app.name"))
    app.setDesktopFileName(APP_ID)  # the Wayland app id
    return app


def quit_on_signals(app, window):
    """Ctrl+C and SIGTERM close the window like the close button. Python runs signal handlers only between its own
    steps, so a wakeup socket gives Qt's event loop something to do."""
    import signal
    import socket
    from PySide6.QtCore import QSocketNotifier
    reader, writer = socket.socketpair()
    writer.setblocking(False)
    signal.set_wakeup_fd(writer.fileno())
    notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(lambda *_: reader.recv(64))
    app._signal_wakeup = (reader, writer, notifier)
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: window.close())


def create_window(app):
    from loader import Loader
    from theme import Theme
    from window import ViewerWindow
    return ViewerWindow(Theme(app.palette, app), Loader(app))


def run(path):
    import instance
    made = {}

    def prepare():
        made["app"] = create_app()  # Qt's sockets need it; a second start is done before Qt loads
    # A launcher's activation token lets the running window take the focus on Wayland.
    server = instance.claim({"path": path, "token": os.environ.get("XDG_ACTIVATION_TOKEN", "")}, meanwhile=prepare)
    if server is None:
        return 0
    app = made["app"]
    window = create_window(app)
    quit_on_signals(app, window)

    def activated(message):
        if isinstance(message.get("token"), str) and message["token"]:
            os.environ["XDG_ACTIVATION_TOKEN"] = message["token"]
        window.raise_()
        window.activateWindow()
        if isinstance(message.get("path"), str) and message["path"]:
            window.open(message["path"])
    server.activated.connect(activated)
    if path:
        window.open(path)
    window.show()
    status = app.exec()
    server.server.close()
    sys.stdout.flush()
    os._exit(status)  # a worker may still be busy with a picture nobody waits for; there is nothing left to write


def main():
    import argparse
    parser = argparse.ArgumentParser(prog=APP_ID, description="A picture viewer that looks like the Noctalia shell.")
    parser.add_argument("path", nargs="?", default="", help="a picture, a video or a folder")
    parser.add_argument("--selftest", nargs="?", metavar="PICTURE", const="", default=None,
                        help="check the app without a window, save a picture of it and exit")
    args = parser.parse_args()
    if args.selftest is not None:
        import selftest
        return selftest.main(args.selftest)
    path = args.path
    if path.startswith("file://"):
        from PySide6.QtCore import QUrl
        path = QUrl(path).toLocalFile()
    return run(os.path.abspath(path) if path else "")


if __name__ == "__main__":
    sys.exit(main())
