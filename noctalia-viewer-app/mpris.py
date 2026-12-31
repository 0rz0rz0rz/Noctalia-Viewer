"""The desktop's media controls (MPRIS): shows what plays in the bar, and obeys media keys. Only there while something plays.

Uses jeepney, because PySide can't send all the number types that MPRIS asks for. Without jeepney there are no controls.
"""

from PySide6.QtCore import QObject, QSocketNotifier, Signal

try:
    from jeepney import DBusAddress, HeaderFields, MessageType, message_bus, new_error, new_method_return, new_signal
    from jeepney.io.blocking import open_dbus_connection
except ImportError:
    open_dbus_connection = None

NAME, PATH = "org.mpris.MediaPlayer2.noctalia-viewer", "/org/mpris/MediaPlayer2"
ROOT, PLAYER, PROPERTIES = "org.mpris.MediaPlayer2", "org.mpris.MediaPlayer2.Player", "org.freedesktop.DBus.Properties"
TRACK = "/noctalia_viewer/track"
METHODS = {"Play": "", "Pause": "", "PlayPause": "", "Stop": "", "Next": "", "Previous": "", "Seek": "x", "SetPosition": "ox", "OpenUri": "s"}
WRITABLE = {"Volume": "d", "Shuffle": "b", "LoopStatus": "s", "Rate": "d"}
ABOUT = {"CanQuit": ("b", True), "CanRaise": ("b", True), "HasTrackList": ("b", False), "Identity": ("s", "Noctalia Viewer"),
         "DesktopEntry": ("s", "noctalia-viewer"), "SupportedUriSchemes": ("as", []), "SupportedMimeTypes": ("as", [])}
FIXED = {"Rate": ("d", 1.0), "MinimumRate": ("d", 1.0), "MaximumRate": ("d", 1.0), "CanPlay": ("b", True), "CanPause": ("b", True),
         "CanSeek": ("b", True), "CanControl": ("b", True)}


def _describe():
    def properties(values):
        return "".join(f'<property name="{name}" type="{kind}" access="{"readwrite" if name in WRITABLE else "read"}"/>'
                       for name, kind in values.items())
    root = {name: kind for name, (kind, _) in ABOUT.items()}
    player = {name: kind for name, (kind, _) in FIXED.items()} | {
        "PlaybackStatus": "s", "Metadata": "a{sv}", "Volume": "d", "Position": "x", "Shuffle": "b", "LoopStatus": "s", "CanGoNext": "b", "CanGoPrevious": "b"}
    methods = "".join(f'<method name="{name}">' + "".join(f'<arg direction="in" type="{kind}"/>' for kind in kinds) + "</method>"
                      for name, kinds in METHODS.items())
    return (f'<node><interface name="{ROOT}"><method name="Raise"/><method name="Quit"/>{properties(root)}</interface>'
            f'<interface name="{PLAYER}">{methods}<signal name="Seeked"><arg type="x"/></signal>{properties(player)}</interface>'
            f'<interface name="{PROPERTIES}"><method name="Get"><arg direction="in" type="s"/><arg direction="in" type="s"/>'
            '<arg direction="out" type="v"/></method><method name="GetAll"><arg direction="in" type="s"/>'
            '<arg direction="out" type="a{sv}"/></method><method name="Set"><arg direction="in" type="s"/>'
            '<arg direction="in" type="s"/><arg direction="in" type="v"/></method></interface></node>')


class Controls(QObject):
    asked = Signal(str, object)  # what somebody wants: the name of a method or property, and its value

    def __init__(self, position, parent=None):
        """position(): where the playback is, in ms"""
        super().__init__(parent)
        self.position = lambda: max(0, position())  # it is -1 while a file loads
        self.state, self.bus, self.notifier, self.shown = {}, None, None, False

    def _connect(self):
        if self.bus is None and open_dbus_connection:
            try:
                self.bus = open_dbus_connection("SESSION")
            except Exception:  # no bus, or one that doesn't answer
                self.bus = False
                return
            self.notifier = QSocketNotifier(self.bus.sock.fileno(), QSocketNotifier.Type.Read, self)
            self.notifier.activated.connect(self._read)

    def _send(self, message):
        if self.bus:
            try:
                self.bus.send(message)
            except OSError:
                self._lost()

    def _lost(self):
        self.notifier.setEnabled(False)
        self.bus.close()
        self.bus, self.shown = False, False

    def show(self, playing, title, artist, album, length, art, volume, shuffle, loop, several, track):
        """Tell the desktop what is on. `length` in ms, `volume` in percent, `art` a file:// address or nothing,
        `loop` None, Track or Playlist, as text."""
        self._connect()
        if not self.bus:
            return
        about = {"mpris:trackid": ("o", f"{TRACK}/{track}"), "xesam:title": ("s", title)}
        if length > 0:
            about["mpris:length"] = ("x", length * 1000)
        if artist:
            about["xesam:artist"] = ("as", [artist])
        if album:
            about["xesam:album"] = ("s", album)
        if art:
            about["mpris:artUrl"] = ("s", art)
        new = {"PlaybackStatus": ("s", "Playing" if playing else "Paused"), "Metadata": ("a{sv}", about), "Volume": ("d", volume / 100),
               "Shuffle": ("b", shuffle), "LoopStatus": ("s", loop), "CanGoNext": ("b", several), "CanGoPrevious": ("b", several)}
        changed = {name: value for name, value in new.items() if self.state.get(name) != value}
        self.state = new
        if not self.shown:
            self.shown = True
            self._send(message_bus.RequestName(NAME, 4))  # 4: don't wait for it when another one has it
        elif changed:
            self._signal(PROPERTIES, "PropertiesChanged", "sa{sv}as", (PLAYER, changed, []))

    def hide(self):
        if self.shown:
            self.shown, self.state = False, {}
            self._send(message_bus.ReleaseName(NAME))

    def close(self):
        if self.bus:  # the desktop forgets the name with the connection
            self._lost()

    def jumped(self):
        """The position is not where it would be from playing on."""
        if self.shown:
            self._signal(PLAYER, "Seeked", "x", (self.position() * 1000,))

    def _signal(self, interface, name, signature, body):
        self._send(new_signal(DBusAddress(PATH, interface=interface), name, signature, body))

    def _read(self, *_):
        while self.bus:
            try:
                message = self.bus.receive(timeout=0)
            except TimeoutError:
                return
            except Exception:  # the bus is gone, or sends nonsense
                self._lost()
                return
            if message.header.message_type == MessageType.method_call:
                self._answer(message)

    def _answer(self, call):
        fields = call.header.fields
        interface, name = fields.get(HeaderFields.interface, ""), fields.get(HeaderFields.member, "")
        kinds = fields.get(HeaderFields.signature, "")
        known = {ROOT: ABOUT, PLAYER: {**FIXED, **self.state, "Position": ("x", self.position() * 1000)}}
        wish, reply = None, new_method_return(call)
        if interface == "org.freedesktop.DBus.Introspectable" and name == "Introspect":
            reply = new_method_return(call, "s", (_describe(),))
        elif interface == "org.freedesktop.DBus.Peer" and name == "Ping":
            pass
        elif not self.shown:
            reply = new_error(call, "org.freedesktop.DBus.Error.Failed")
        elif interface == PROPERTIES and name == "GetAll" and kinds == "s" and call.body[0] in known:
            reply = new_method_return(call, "a{sv}", (known[call.body[0]],))
        elif interface == PROPERTIES and name == "Get" and kinds == "ss" and call.body[1] in known.get(call.body[0], {}):
            reply = new_method_return(call, "v", (known[call.body[0]][call.body[1]],))
        elif interface == PROPERTIES and name == "Set" and kinds == "ssv" and call.body[0] == PLAYER \
                and WRITABLE.get(call.body[1]) == call.body[2][0]:
            wish = (call.body[1], call.body[2][1])
        elif interface == ROOT and name in ("Raise", "Quit") and not kinds:
            wish = (name, None)
        elif interface == PLAYER and name in METHODS and kinds == METHODS[name]:
            wish = (name, call.body[-1] if call.body else None)
            if name == "SetPosition" and call.body[0] != self.state["Metadata"][1]["mpris:trackid"][1]:
                wish = None  # meant for the one before
        else:
            reply = new_error(call, "org.freedesktop.DBus.Error.UnknownMethod")
        self._send(reply)
        if wish:
            self.asked.emit(*wish)
