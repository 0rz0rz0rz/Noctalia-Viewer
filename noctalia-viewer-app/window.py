"""The window: shows a folder's pictures, videos or songs one at a time and connects the controls, the loader and saving."""

import contextlib
import hashlib
import json
import os
import random
import shutil

from PySide6.QtCore import QEvent, QFileSystemWatcher, QMimeData, QPoint, QProcess, QProcessEnvironment, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QGridLayout, QMenu, QWidget

import folder
import loader
import recent
import save
import style
import trash
from animation import Animation
from canvas import Canvas
from controls import Button, Card, ElidedLabel, FadingCard, Message, Question, Slider, SongView, Toast, label
from filmstrip import HEIGHT as STRIP_HEIGHT
from filmstrip import Filmstrip
from paths import app_data_dir, watch_with_parents
from save import Edit
from strings import date, duration, file_size, number, readable, t

MARGIN = 12
START_SIZE = (1200, 800)
HIDE_AFTER = 2500
SPEEDS = (3, 5, 10, 30)
SKIP = 5000  # ms, in a video
RATIOS = (("crop.free", None), ("crop.original", 0), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9))
SHORTCUTS = {
    "previous": "Left", "next": "Right", "first": "Home", "last": "End", "zoom_in": "+", "zoom_out": "-", "fit": "0", "actual": "1",
    "rotate_left": "Shift+R", "rotate_right": "R", "crop": "C", "trash": "Delete", "undo": "Ctrl+Z", "redo": "Ctrl+Shift+Z",
    "save": "Ctrl+S", "save_copy": "Ctrl+Shift+S", "details": "I", "strip": "T", "slideshow": "F5", "fullscreen": "F",
    "copy": "Ctrl+C", "open": "Ctrl+O", "open_folder": "Ctrl+Shift+O", "wallpaper": "W", "annotate": "A", "show_file": "O", "quit": "Ctrl+Q",
    "play": "Space", "mute": "M", "back": "Shift+Left", "forward": "Shift+Right",
    "shuffle": "S", "repeat": "R",
}
K, M = Qt.Key, Qt.KeyboardModifier
KEYS = {
    (K.Key_Left, False, False): "previous", (K.Key_Right, False, False): "next", (K.Key_Up, False, False): "previous",
    (K.Key_Down, False, False): "next", (K.Key_PageUp, False, False): "previous", (K.Key_PageDown, False, False): "next",
    (K.Key_Backspace, False, False): "previous", (K.Key_Space, False, False): "next", (K.Key_Home, False, False): "first",
    (K.Key_End, False, False): "last", (K.Key_0, False, False): "fit", (K.Key_1, False, False): "actual",
    (K.Key_0, True, False): "fit", (K.Key_Z, False, False): "toggle_zoom",
    (K.Key_R, False, False): "rotate_right", (K.Key_R, False, True): "rotate_left", (K.Key_R, True, False): "rotate_right",
    (K.Key_L, True, False): "rotate_left", (K.Key_C, False, False): "crop", (K.Key_Delete, False, False): "trash",
    (K.Key_Z, True, False): "undo", (K.Key_Z, True, True): "redo", (K.Key_Y, True, False): "redo", (K.Key_S, True, False): "save",
    (K.Key_S, True, True): "save_copy", (K.Key_I, False, False): "details", (K.Key_T, False, False): "strip",
    (K.Key_F5, False, False): "slideshow", (K.Key_F, False, False): "fullscreen", (K.Key_F11, False, False): "fullscreen",
    (K.Key_C, True, False): "copy", (K.Key_O, True, False): "open", (K.Key_O, True, True): "open_folder",
    (K.Key_W, False, False): "wallpaper", (K.Key_A, False, False): "annotate", (K.Key_O, False, False): "show_file",
    (K.Key_Q, True, False): "quit", (K.Key_W, True, False): "quit",
    (K.Key_M, False, False): "mute", (K.Key_S, False, False): "shuffle", (K.Key_Left, False, True): "back", (K.Key_Right, False, True): "forward",
}
REPEATING = {"previous", "next", "zoom_in", "zoom_out", "back", "forward"}


def hint(name):
    return f"{t('action.' + name)}  ({SHORTCUTS[name]})" if name in SHORTCUTS else t("action." + name)


REPEATS = {"off": "None", "all": "Playlist", "one": "Track"}  # and what MPRIS calls them


class Settings:
    """state.json: a few switches."""

    DEFAULTS = {"strip": False, "details": False, "seconds": 5, "remember": True, "volume": 80, "muted": False, "shuffle": False,
                "repeat": "off"}

    def __init__(self):
        self.path = os.path.join(app_data_dir(), "state.json")
        self.values = dict(self.DEFAULTS)
        with contextlib.suppress(OSError, ValueError):
            with open(self.path, encoding="utf-8") as handle:
                stored = json.load(handle)
            for name, value in self.DEFAULTS.items():
                if isinstance(stored, dict) and type(stored.get(name)) is type(value):
                    self.values[name] = stored[name]
        if self.values["repeat"] not in REPEATS:
            self.values["repeat"] = "off"

    def set(self, name, value):
        if self.values[name] != value:
            self.values[name] = value
            self.write()

    def write(self):
        with contextlib.suppress(OSError):
            recent.write_private(self.path, json.dumps(self.values, indent=1).encode())


def start_size(screens):
    """Smaller where a screen has no room for START_SIZE, a bar included. Wayland doesn't tell beforehand which screen
    the window will open on, so it has to fit on each."""
    return QSize(min([START_SIZE[0]] + [screen.width() * 85 // 100 for screen in screens]),
                 min([START_SIZE[1]] + [screen.height() * 85 // 100 for screen in screens]))


class ViewerWindow(QWidget):
    def __init__(self, theme, jobs):
        super().__init__()
        self.theme, self.jobs, self.settings = theme, jobs, Settings()
        self.paths, self.index, self.path, self.folder = [], -1, "", ""
        self.previews = {}          # the current picture and its neighbors, as large as the screen
        self.failed = None          # why the current one can't be shown
        self.history, self.future = [], []  # what Ctrl+Z takes back; edits to do again
        self.film, self.sliding, self.saving, self.after_save, self.after_load = None, False, False, None, None
        self.awake, self.controls_on_desktop, self.shown_position = None, None, None  # while something plays
        self.order, self.advancing, self.art = [], False, None  # of songs: shuffled, moving on by itself, the cover's file
        self.skipped = 0  # broken songs in a row
        self.info, self.shown_rows, self.chosen_ratio = {}, None, None
        self.noctalia = shutil.which("noctalia")
        self.icon_family = style.load_icon_font()

        self.setWindowTitle(t("app.name"))
        self.setAcceptDrops(True)
        self.setAutoFillBackground(True)
        self.setMinimumSize(420, 320)
        self.resize(start_size([screen.availableSize() for screen in QApplication.screens()]))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._build()
        self.jobs.done.connect(self._job_done)

        self.hide_timer = QTimer(self, singleShot=True, interval=HIDE_AFTER)
        self.hide_timer.timeout.connect(self._hide_controls)
        self.slow_timer = QTimer(self, singleShot=True, interval=250)
        self.slow_timer.timeout.connect(self._show_loading)
        self.full_timer = QTimer(self, singleShot=True, interval=150)
        self.full_timer.timeout.connect(self._load_full)
        self.slide_timer = QTimer(self, singleShot=True)
        self.slide_timer.timeout.connect(self._next_slide)
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(self._hide_toast)
        self.seek_timer = QTimer(self, singleShot=True, interval=60)  # while the slider is dragged
        self.seek_timer.timeout.connect(self._seek)
        self.volume_timer = QTimer(self, singleShot=True, interval=500)  # not a write for every step of the slider
        self.volume_timer.timeout.connect(self.settings.write)
        self.watcher = QFileSystemWatcher(self)
        self.watch_timer = QTimer(self, singleShot=True, interval=300)
        self.watch_timer.timeout.connect(self._folder_changed)
        self.watcher.directoryChanged.connect(self.watch_timer.start)
        self.watcher.fileChanged.connect(self.watch_timer.start)

        self.theme.changed.connect(self.apply_theme)
        self.apply_theme()
        self._refresh()
        self.setFocus()  # or the first button would get the keyboard

    # -- building ------------------------------------------------------------------------------------------------------
    def _icon(self, icon, action, checkable=False):
        button = Button(icon, "icon", hint(action), lambda: self.act(action), checkable)
        self.buttons[action] = button
        return button

    def _build(self):
        self.buttons = {}
        self.canvas = Canvas(self)
        self.canvas.active.connect(self.wake)
        self.canvas.zoomed.connect(self._zoomed)
        self.canvas.fullscreen_wanted.connect(lambda: self.act("fullscreen"))
        self.canvas.menu_wanted.connect(self.show_menu)
        self.canvas.side_button.connect(lambda way: self.act("next" if way > 0 else "previous"))
        self.canvas.crop_changed.connect(self._crop_changed)

        self.song_view = SongView(self)
        self.message = Message(self)
        self.message.row.addWidget(Button(t("empty.file"), "primary", clicked=lambda: self.act("open")))
        self.message.row.addWidget(Button(t("empty.folder"), "outline", clicked=lambda: self.act("open_folder")))

        self.name_card = FadingCard(self, gap=10)
        self.name_card.box.setContentsMargins(14, 6, 14, 6)
        self.name_label, self.place_label = ElidedLabel("title"), label(look="muted")
        self.name_card.add(self.name_label, self.place_label).setFixedHeight(46)

        self.top_card = FadingCard(self)
        self.top_card.add(self._icon("info-circle", "details", True), self._icon("arrows-maximize", "fullscreen"))
        self.more = Button("dots", "icon", t("action.more"), lambda: self.show_menu(None))
        self.top_card.add(self.more)

        self.bar = FadingCard(self)
        self.bar.add(self._icon("chevron-left", "previous"), self._icon("chevron-right", "next"))
        self.picture_tools, self.player_tools = [self.bar.line()], [self.bar.line()]
        self.zoom_button = Button("100 %", "text", hint("toggle_zoom") + "  (Z)", lambda: self.act("toggle_zoom"))
        self.zoom_button.setFixedWidth(64)
        zoom = [self._icon("zoom-out", "zoom_out"), self.zoom_button, self._icon("zoom-in", "zoom_in")]
        self.bar.add(*zoom)
        self.picture_tools += [*zoom, self.bar.line()]
        turn = [self._icon("rotate-2", "rotate_left"), self._icon("rotate-clockwise-2", "rotate_right"), self._icon("crop", "crop")]
        self.bar.add(*turn)
        self.picture_tools += turn
        self.position_slider, self.time_label = Slider(t("video.position"), 1000, 200), label(look="muted")
        self.position_slider.picked.connect(lambda _: self.seek_timer.isActive() or self.seek_timer.start())
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.volume_slider = Slider(t("video.volume"), 100, 70)
        self.volume_slider.setValue(self.settings.values["volume"])
        self.volume_slider.picked.connect(self._set_volume)
        play = [self._icon("player-play", "play"), self.position_slider, self.time_label, self._icon("volume", "mute"), self.volume_slider]
        self.bar.add(*play)
        self.player_tools += play
        self.bar.line()
        self.bar.add(self._icon("arrows-shuffle", "shuffle", True), self._icon("repeat", "repeat", True),
                     self._icon("slideshow", "slideshow", True), self._icon("layout-bottombar", "strip", True))
        self.bar.line()
        self.bar.add(self._icon("trash", "trash"))

        self.crop_bar = Card(self)
        self.ratio_buttons = []
        for name, ratio in RATIOS:
            button = Button(t(name) if "." in name else name, "text", clicked=lambda ratio=ratio: self._set_ratio(ratio), checkable=True)
            self.ratio_buttons.append((ratio, button))
            self.crop_bar.add(button)
        self.crop_bar.line()
        self.crop_size = label(look="muted")
        self.crop_size.setMinimumWidth(90)
        self.crop_size.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.crop_bar.add(self.crop_size, Button(t("crop.cancel"), "outline", clicked=self._cancel_crop),
                          Button(t("crop.apply"), "primary", clicked=self._apply_crop))

        self.save_bar = Card(self, gap=6)
        self.save_bar.box.setContentsMargins(14, 6, 6, 6)
        self.save_bar.add(label(t("unsaved"), "muted"), self._icon("arrow-back-up", "undo"), self._icon("arrow-forward-up", "redo"),
                          Button(t("action.save_copy"), "outline", hint("save_copy"), lambda: self.act("save_copy")),
                          Button(t("action.save"), "primary", hint("save"), lambda: self.act("save")))

        self.strip_card = FadingCard(self, margin=1)
        self.strip = Filmstrip()
        self.strip.picked.connect(self.go)
        self.strip.active.connect(self.wake)
        self.strip.wanted.connect(self._want_thumbnails)
        self.strip_card.add(self.strip)

        self.details_card = Card(self, vertical=True, margin=16, gap=10)
        self.details_card.setFixedWidth(300)
        self.details_card.add(label(t("details.title"), "title"))
        self.details_grid = QGridLayout()
        self.details_grid.setHorizontalSpacing(12)
        self.details_grid.setVerticalSpacing(8)
        self.details_grid.setColumnStretch(1, 1)
        self.details_card.box.addLayout(self.details_grid)

        self.loading_card = Card(self)
        self.loading_label = label(look="muted")
        self.loading_card.box.setContentsMargins(14, 6, 14, 6)
        self.loading_card.add(self.loading_label)
        self.toast = Toast(self)
        self.question = Question(self)
        self.question.closed.connect(self.setFocus)
        for card in (self.name_card, self.top_card, self.bar, self.crop_bar, self.save_bar, self.strip_card, self.details_card):
            card.installEventFilter(self)
        for widget in (self.song_view, self.message, self.crop_bar, self.save_bar, self.details_card, self.loading_card, self.toast):
            widget.hide()
        self.controls = (self.name_card, self.top_card, self.bar)
        self.controls_shown = True

    def apply_theme(self):
        roles = self.theme.roles
        app = QApplication.instance()
        app.setFont(style.app_font(self.theme.style))
        app.setStyleSheet(style.sheet(roles, self.theme.style, self.icon_family))
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(roles["surface"]))
        self.setPalette(palette)
        self.canvas.background, self.canvas.accent = QColor(roles["surface"]), QColor(roles["primary"])
        self.canvas.checks = (QColor(roles["surface_container_high"]), QColor(roles["surface_container_highest"]))
        self.strip.colors, self.strip.radius = roles, style.BUTTON * self.theme.style.get("radius_scale", 1.0)
        self.canvas.update()
        self.strip.update()
        self._arrange()

    # -- layout and hiding ---------------------------------------------------------------------------------------------
    def _arrange(self, fade=False):
        width, height = self.width(), self.height()
        strip = self.settings.values["strip"] and len(self.paths) > 1 and self.canvas.crop is None and not self.is_song()
        taken = STRIP_HEIGHT + 2 + 2 * MARGIN if strip else 0
        # beside the picture in a window, over it in fullscreen
        self.canvas.setGeometry(0, 0, width, height - (taken if not self.isFullScreen() else 0))
        self.strip_card.setGeometry(MARGIN, height - taken + MARGIN, width - 2 * MARGIN, STRIP_HEIGHT + 2)
        self.strip_card.appear(strip, self.controls_shown or not self.isFullScreen(), fade)
        self.message.setFixedWidth(min(460, width - 2 * MARGIN))
        for card in (self.message, self.name_card, self.top_card, self.bar, self.crop_bar, self.save_bar, self.loading_card, self.toast):
            if card is self.bar and (self.is_video() or self.is_song()):
                self._fit_player_tools(width)
            card.adjustSize()
        self.top_card.move(width - MARGIN - self.top_card.width(), MARGIN)
        room = self.top_card.x() - 2 * MARGIN - 38 - self.place_label.sizeHint().width()
        self.name_label.set_text(self.name_label.full, max(60, min(460, room)))
        self.name_card.adjustSize()
        self.name_card.move(MARGIN, MARGIN)
        self.message.move((width - self.message.width()) // 2, (height - taken - self.message.height()) // 2)
        bottom = height - taken - MARGIN if taken else height - MARGIN
        if taken and not self.isFullScreen():
            bottom = height - taken - MARGIN
        for card in (self.bar, self.crop_bar):
            card.move((width - card.width()) // 2, bottom - card.height())
        above = bottom - self.bar.height() - MARGIN
        if not self.song_view.isHidden():
            top = 2 * MARGIN + self.top_card.height()
            radius = min(style.CARD * self.theme.style.get("radius_scale", 1.0), 40)
            self.song_view.fit(width - 4 * MARGIN, above - top - MARGIN, radius)
            self.song_view.move((width - self.song_view.width()) // 2, top + (above - top - self.song_view.height()) // 2)
        for card in (self.save_bar, self.toast):
            if card is self.save_bar or not self.save_bar.isVisibleTo(self):
                card.move((width - card.width()) // 2, above - card.height())
            else:
                card.move((width - card.width()) // 2, above - self.save_bar.height() - MARGIN - card.height())
        self.loading_card.move((width - self.loading_card.width()) // 2, (height - taken - self.loading_card.height()) // 2)
        self.details_card.adjustSize()
        self.details_card.move(width - MARGIN - self.details_card.width(), self.top_card.geometry().bottom() + MARGIN)
        self.question.setGeometry(self.rect())

    def resizeEvent(self, event):
        self._arrange()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            self.buttons["fullscreen"].set_icon("arrows-minimize" if self.isFullScreen() else "arrows-maximize")
            self._arrange()
            self.wake()
        super().changeEvent(event)

    def wake(self):
        """Show the controls; they go again when the pointer rests."""
        if self.sliding and self.controls_shown is False and self.slide_timer.isActive() is False and not self.is_video():
            return
        self.unsetCursor()
        if not self.controls_shown:
            self.controls_shown = True
            self._refresh(fade=True)
            self.canvas._cursor(None)
        self.hide_timer.start()

    def _hide_controls(self):
        in_use = any(card.isVisible() and card.underMouse() for card in (*self.controls, self.strip_card, self.save_bar))
        focused = QApplication.focusWidget()
        if in_use or isinstance(focused, Button) or QApplication.activePopupWidget() or self.question.isVisible():
            self.hide_timer.start()
        elif self.canvas.picture and self.canvas.crop is None and (not self.is_song() or self.isFullScreen()):
            self.controls_shown = False
            self._refresh(fade=True)
            if self.isFullScreen():
                self.canvas.setCursor(Qt.CursorShape.BlankCursor)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Enter, QEvent.Type.MouseMove):
            self.wake()
        return False

    def _refresh(self, fade=False):
        """Bring every control in line with the state. `fade`: the controls come or go because of the pointer."""
        focused = QApplication.focusWidget()
        has_file, picture = bool(self.path), self.canvas.picture
        cropping, editable = self.canvas.crop is not None, bool(picture) and not self.saving and not self.failed
        is_song = self.is_song()
        plays = is_song or self.is_video()
        for widget in self.picture_tools:
            widget.setVisible(not plays)
        for widget in self.player_tools:
            widget.setVisible(plays)
        for action in ("slideshow", "strip"):
            self.buttons[action].setVisible(not is_song)
        self.buttons["shuffle"].setVisible(is_song)
        self.buttons["shuffle"].setEnabled(len(self.paths) > 1)
        self.buttons["shuffle"].setChecked(self.settings.values["shuffle"])
        repeat = self.settings.values["repeat"]
        self.buttons["repeat"].setVisible(is_song)
        self.buttons["repeat"].setChecked(repeat != "off")
        self.buttons["repeat"].set_icon("repeat-once" if repeat == "one" else "repeat")
        self.buttons["repeat"].setToolTip(f"{t('repeat.' + repeat)}  ({SHORTCUTS['repeat']})")
        self.buttons["repeat"].setAccessibleName(t("repeat." + repeat))
        if picture and picture.song is not None and not self.failed:
            self.song_view.show_song(picture.levels[0] if picture.levels else None, *self._song_texts(picture))
        else:
            self.song_view.hide()
        several = len(self.paths) > 1
        self.name_label.full = readable(os.path.basename(self.path))
        self.place_label.setText(t("position", index=number(self.index + 1), count=number(len(self.paths))) if several else "")
        self.place_label.setVisible(several)
        self.setWindowTitle(t("title", name=self.name_label.full) if has_file else t("app.name"))
        self.name_card.appear(has_file, self.controls_shown, fade)
        self.top_card.appear(not cropping, self.controls_shown, fade)
        self.bar.appear(has_file and not cropping, self.controls_shown, fade)
        self.crop_bar.setVisible(cropping)
        self.save_bar.setVisible(bool(self.canvas.edit) and not cropping and not self.saving)
        for action in ("previous", "next"):
            self.buttons[action].setEnabled(several and not self.saving)
        for action in ("zoom_in", "zoom_out", "rotate_left", "rotate_right", "crop"):
            self.buttons[action].setEnabled(editable)
        self.zoom_button.setEnabled(editable)
        self.buttons["trash"].setEnabled(has_file and not self.saving)
        self.buttons["slideshow"].setEnabled(several)
        self.buttons["strip"].setEnabled(several)
        self.buttons["details"].setEnabled(has_file)
        self.buttons["redo"].setEnabled(bool(self.future))
        self.buttons["strip"].setChecked(self.settings.values["strip"])
        self.buttons["details"].setChecked(self.settings.values["details"])
        self.buttons["slideshow"].setChecked(self.sliding)
        self._player_changed()
        self.details_card.setVisible(self.settings.values["details"] and has_file and not cropping and not self.sliding)
        if not self.details_card.isHidden():
            self._fill_details()
        self.strip.set_paths(self.paths, self.index)
        if self.failed:
            self.message.show_message("photo-off", t("error.title"), t(self.failed.key, **{
                name: number(value) if isinstance(value, int) else value for name, value in self.failed.values.items()}))
        elif has_file:
            self.message.hide()
        elif self.folder:
            self.message.show_message("photo", t("folder.none"), t("folder.none.text"), buttons=True)
        else:
            self.message.show_message("photo", t("empty.title"), t("empty.text"), buttons=True)
        self._arrange(fade)
        self._release_focus(focused)

    def _release_focus(self, focused):
        """Qt hands the keyboard of a vanished button to the next one, which could be the trash: take it back."""
        if isinstance(focused, Button) and not (focused.isVisible() and focused.isEnabled()) and not self.question.isVisible():
            self.setFocus()

    def _hide_toast(self):
        focused = QApplication.focusWidget()
        self.toast.hide()
        self._release_focus(focused)

    def _zoomed(self):
        self.zoom_button.setText(t("zoom.percent", percent=number(self.canvas.zoom * 100)))
        if self.canvas.needs_more_pixels():
            self._load_full()

    # -- opening and moving --------------------------------------------------------------------------------------------
    def open(self, path):
        """A picture or a folder, from the command line, a second start, a drop or a dialog."""
        path = os.path.abspath(path)
        self.leave(lambda: self._open(path))

    def _open(self, path):
        self._stop_slideshow()
        if os.path.isdir(path):
            self._select("", [])
            self.folder = path
            self._list(0)
            self._refresh()
        else:
            self.folder = os.path.dirname(path)
            known = path in self.paths
            self.order = []  # shuffle again from here
            self._remember(path)  # first: a picture that is loaded already gets its preview right away
            self._select(path, self.paths if known else [path])
            if not known:
                self._list(1)

    def _list(self, priority):
        songs = self.is_song() if self.path else None
        self.jobs.request(("list", self.folder, songs), priority, folder.list_folder, self.folder, songs)

    def box(self):
        screen = self.screen()
        ratio = screen.devicePixelRatio()
        return round(screen.size().width() * ratio), round(screen.size().height() * ratio)

    def _select(self, path, paths=None):
        """Make `path` the current picture. The old one stays visible until the new one is there."""
        if paths is not None:
            self.paths = paths
        self.advancing = False
        self._stop_film()
        self.full_timer.stop()
        self.index = self.paths.index(path) if path in self.paths else -1
        self.path, self.failed, self.info = path, None, {}
        self.history = [step for step in self.history if step[0] != "edit"]
        self.future = []
        near = self._neighbors()
        wanted = {path, *near}
        self.previews = {name: picture for name, picture in self.previews.items() if name in wanted}
        self.jobs.cancel(lambda key: key[0] in ("preview", "full", "details") and key[1] not in wanted)
        self.jobs.cancel(lambda key: key[0] == "full")
        if not path:
            self.slow_timer.stop()
            self.loading_card.hide()
            self.canvas.show_picture(None)
        elif path in self.previews:
            self._show(self.previews[path])
        else:
            self.canvas.edit = Edit() if not self.canvas.picture or self.canvas.picture.path != path else self.canvas.edit
            self.slow_timer.start()
            self.jobs.request(("preview", path), 0, loader.decode, path, self.box())
        self._watch()
        self._refresh()

    def _neighbors(self):
        if self.index < 0 or len(self.paths) < 2:
            return []
        paths = self.sequence()
        here = paths.index(self.path)
        places = [(here + step) % len(paths) for step in (1, -1, 2)]
        return list(dict.fromkeys(paths[place] for place in places if place != here))

    def sequence(self):
        """The files in the order in which Next goes through them."""
        if not (self.settings.values["shuffle"] and self.is_song() and self.path in self.paths):
            return self.paths
        if len(self.order) != len(self.paths) or set(self.order) != set(self.paths):
            there, known = set(self.paths), set(self.order)
            order = [path for path in self.order if path in there]
            if self.path not in known:
                order.insert(0, self.path)
            here = order.index(self.path)
            rest = [path for path in self.paths if path not in known and path != self.path] + order[here + 1:]
            random.shuffle(rest)
            self.order = order[:here + 1] + rest
        return self.order

    def _step(self, step):
        paths = self.sequence()
        if self.path in paths:
            self.go(self.paths.index(paths[(paths.index(self.path) + step) % len(paths)]))
        else:
            self.go(0)

    def go(self, index):
        if self.paths and index != self.index and not self.saving:
            path = self.paths[index % len(self.paths)]
            self.leave(lambda: self._select(path))

    def _show(self, picture):
        self.slow_timer.stop()
        self.loading_card.hide()
        self.previews[picture.path] = picture
        same = self.canvas.picture is not None and self.canvas.picture.path == picture.path
        self.canvas.show_picture(picture, keep_view=same)
        if picture.animated and not self.film:
            self.film = Animation(picture.path, self)
            self.film.frame.connect(self.canvas.show_frame)
        elif (picture.video or picture.song is not None) and not self.film:
            self._play(picture)
        if not picture.complete:
            self.full_timer.start()
        for near in self._neighbors():
            if near not in self.previews:
                self.jobs.request(("preview", near), 2, loader.decode, near, self.box())
        self._load_details()
        self.hide_timer.start()
        if self.settings.values["remember"]:
            recent.add_preview(picture)
        self._time_slide()
        if self.after_load:
            then, self.after_load = self.after_load, None
            then()

    def _load_full(self):
        picture = self.canvas.picture
        if picture and not picture.complete and picture.path == self.path:
            self.jobs.request(("full", self.path), 3 if self.canvas.fit else 1, loader.decode, self.path)

    def _show_loading(self):
        """The new picture takes a while: don't keep showing the old one as if it were the new one."""
        self.canvas.show_picture(None)
        self.loading_label.setText(t("saving" if self.saving else "loading"))
        self.loading_card.show()
        self._refresh()

    def _stop_film(self):
        if self.film:
            self.film.stop()
            self.film.deleteLater()
            self.film = None
            if self.awake:
                self.awake.set(False)

    # -- videos and songs ----------------------------------------------------------------------------------------------
    def is_video(self):
        return folder.is_video(self.path)

    def is_song(self):
        return folder.is_song(self.path)

    def _song_texts(self, picture):
        """(title, artist and album)"""
        song = picture.song or {}
        title = song.get("title") or os.path.splitext(os.path.basename(picture.path))[0]
        return readable(title), "  ·  ".join(readable(song[name]) for name in ("artist", "album") if song.get(name))

    def playing(self):
        """The player, if a video or song is on."""
        return self.film if self.film and not isinstance(self.film, Animation) else None

    def _play(self, picture):
        from mpris import Controls
        from player import Player, StayAwake
        self.awake = self.awake or StayAwake()
        if not self.controls_on_desktop:
            self.controls_on_desktop = Controls(lambda: self.playing().position if self.playing() else 0, self)
            self.controls_on_desktop.asked.connect(self._asked)
        self._write_art(picture)
        self.film = Player(picture.path, self.settings.values["volume"], self.settings.values["muted"], self)
        self.film.frame.connect(self.canvas.show_frame)
        self.film.changed.connect(self._player_changed)
        self.film.moved.connect(self._player_moved)
        self.film.broken.connect(self._player_broken)
        self.film.ended.connect(self._next_song if picture.song is not None else self._next_slide)

    def _player_broken(self):
        self._stop_film()
        self.previews.pop(self.path, None)
        self._show_error(loader.LoadError("error.song" if self.is_song() else "error.video"))

    def _fit_player_tools(self, width):
        """The sliders take what is left: first the volume goes, then the position gets shorter."""
        longest = duration(self.canvas.picture.length if self.canvas.picture else 0)
        self.time_label.ensurePolished()
        self.time_label.setFixedWidth(self.time_label.fontMetrics().horizontalAdvance(f"{longest} / {longest}") + 8)
        self.volume_slider.setVisible(width >= 640)
        self.position_slider.setFixedWidth(60)
        self.bar.box.activate()
        room = width - 2 * MARGIN - self.bar.sizeHint().width()
        self.position_slider.setFixedWidth(60 + min(max(room, 0), 300))

    def _player_changed(self):
        video, muted = self.playing(), self.settings.values["muted"]
        for widget in self.player_tools:
            widget.setEnabled(bool(video))
        self.buttons["play"].set_icon("player-pause" if video and video.playing else "player-play")
        self.buttons["mute"].set_icon("volume-off" if muted else "volume")
        if self.awake:
            self.awake.set(bool(video and video.playing and not self.is_song()))
        if self.controls_on_desktop:
            self._tell_desktop(video)
        self.shown_position = None
        self._player_moved()

    def _tell_desktop(self, player):
        """For the media controls in the bar and the media keys."""
        picture = self.canvas.picture
        if self.failed or not (self.is_video() or self.is_song()):
            self.controls_on_desktop.hide()
            self._remove_art()
        elif player and picture:  # between two songs there is none for a moment
            song = {name: readable(value) for name, value in (picture.song or {}).items()}
            self.controls_on_desktop.show(
                player.playing or player.length <= 0, self._song_texts(picture)[0], song.get("artist", ""), song.get("album", ""),
                player.length, self.art and QUrl.fromLocalFile(self.art).toString(QUrl.ComponentFormattingOption.FullyEncoded),
                self.settings.values["volume"], self.settings.values["shuffle"],
                REPEATS[self.settings.values["repeat"] if self.is_song() else "off"], len(self.paths) > 1,
                hashlib.sha256(os.fsencode(picture.path)).hexdigest()[:16])

    def _write_art(self, picture):
        """The media controls want the cover as a file. It is only there while it plays, in memory."""
        self._remove_art()
        place = os.environ.get("XDG_RUNTIME_DIR")
        if place and picture.levels:
            name = hashlib.sha256(os.fsencode(picture.path)).hexdigest()[:16]
            data = recent.jpeg(picture.levels[-1], 512)
            with contextlib.suppress(OSError):
                path = os.path.join(place, f"noctalia-viewer-{name}.jpg")
                recent.write_private(path, data)
                self.art = path

    def _remove_art(self):
        if self.art:
            with contextlib.suppress(OSError):
                os.unlink(self.art)
            self.art = None

    def _asked(self, what, value):
        """Somebody used the media controls or a media key."""
        player = self.playing()
        if what == "Raise":
            self.raise_()
            self.activateWindow()
        elif what == "Quit":
            QTimer.singleShot(0, self.close)
        elif what in ("Next", "Previous"):
            self.act(what.lower())
        elif what == "Shuffle" and self.is_song() and value != self.settings.values["shuffle"]:
            self.act("shuffle")
        elif what == "LoopStatus" and self.is_song() and value in REPEATS.values():
            self._set_repeat(next(name for name, other in REPEATS.items() if other == value))
        elif what == "Volume" and value == value:  # not NaN
            self._set_volume(round(100 * min(max(value, 0), 1)))
            self.volume_slider.setValue(self.settings.values["volume"])
        elif player and (what == "PlayPause" or what == "Play" and not player.playing or what == "Pause" and player.playing):
            self.act("play")
        elif player and what == "Stop":
            if player.playing:
                player.toggle()
            self._jump(0)
        elif player and what in ("Seek", "SetPosition"):
            wanted = value // 1000 + (player.position if what == "Seek" else 0)
            if what == "Seek" and wanted > player.length > 0:
                self.act("next")  # as MPRIS wants it
            elif what == "Seek" or 0 <= wanted <= player.length:
                self._jump(wanted)

    def _jump(self, position):
        self.film.seek(position)
        if self.controls_on_desktop:
            self.controls_on_desktop.jumped()

    def _next_song(self):
        """A song has ended."""
        self.skipped = 0
        if self.settings.values["repeat"] == "one" or self.settings.values["repeat"] == "all" and len(self.paths) == 1:
            QTimer.singleShot(0, lambda film=self.film: self.film is film and film and not film.playing and self.do_play())
        else:
            self._advance()

    def _skip_song(self):
        """A song is broken. When all of them are, repeating would never end."""
        self.skipped += 1
        if self.skipped < len(self.paths):
            self._advance()

    def _advance(self):
        """On to the next song. After the last one it is quiet, or it starts over, shuffled again."""
        paths = self.sequence()
        if self.path in paths[:-1]:
            following = paths[paths.index(self.path) + 1]
        elif self.path in paths and self.settings.values["repeat"] == "all" and len(paths) > 1:
            if self.settings.values["shuffle"]:
                others = [path for path in paths if path != self.path]
                following = random.choice(others)  # not the same one twice in a row
                rest = [path for path in paths if path != following]
                random.shuffle(rest)
                self.order = [following, *rest]
            else:
                following = paths[0]
        else:
            return
        self._select(following)
        self.advancing = True

    def do_repeat(self):
        modes = list(REPEATS)
        self._set_repeat(modes[(modes.index(self.settings.values["repeat"]) + 1) % len(modes)])

    def _set_repeat(self, mode):
        self.settings.set("repeat", mode)
        self._refresh()

    def do_shuffle(self):
        self.settings.set("shuffle", not self.settings.values["shuffle"])
        self.order = []
        for near in self._neighbors():
            if near not in self.previews:
                self.jobs.request(("preview", near), 2, loader.decode, near, self.box())
        self._refresh()

    def _player_moved(self):
        video = self.playing()
        length, position = (video.length, video.position) if video else (0, 0)
        step = position // 100
        if self.controls_shown and step != self.shown_position:
            self.shown_position = step
            if not self.position_slider.isSliderDown() and not self.seek_timer.isActive():
                self.position_slider.setValue(round(1000 * position / length) if length > 0 else 0)
            self.time_label.setText(f"{duration(position)} / {duration(length)}")

    def _seek(self):
        video = self.playing()
        if video and video.length > 0:
            self._jump(self.position_slider.value() * video.length // 1000)

    def _set_volume(self, percent):
        self.settings.values.update(volume=percent, muted=False)
        self.volume_timer.start()
        self._apply_volume()

    def _apply_volume(self):
        if self.playing():
            self.film.set_volume(self.settings.values["volume"], self.settings.values["muted"])
        self._player_changed()

    def do_play(self):
        again = not self.film.playing and self.film.position >= self.film.length > 0
        self.film.toggle()
        if again and self.controls_on_desktop:
            self.controls_on_desktop.jumped()

    def do_mute(self):
        self.settings.set("muted", not self.settings.values["muted"])
        self._apply_volume()

    def do_back(self):
        self._jump(self.film.position - SKIP)

    def do_forward(self):
        self._jump(self.film.position + SKIP)

    def _want_thumbnails(self, paths):
        wanted = set(paths)
        self.jobs.cancel(lambda key: key[0] == "thumb" and key[1] not in wanted)
        edge = round(68 * self.devicePixelRatioF())
        for place, path in enumerate(paths):
            self.jobs.request(("thumb", path), 4 + place / 1000, loader.decode_thumbnail, path, edge)

    # -- results of the worker threads ---------------------------------------------------------------------------------
    def _job_done(self, key, result):
        kind, path = key[0], key[1]
        failed = result if isinstance(result, Exception) else None
        if kind == "preview":
            if failed:
                if path == self.path:
                    self._show_error(failed)
            elif path == self.path:
                self._show(result)
                self._refresh()
            elif path in self._neighbors():
                self.previews[path] = result
        elif kind == "full" and path == self.path and not failed:
            self.canvas.show_picture(result, keep_view=True)
            self._refresh()
        elif kind == "thumb":
            self.strip.add(path, None if failed else result)
        elif kind == "details" and path == self.path and not failed:
            self.info = result
            self._fill_details()
        elif kind == "list" and path == self.folder and key[2] == (self.is_song() if self.path else None):
            self._listed(result if not failed else [], failed)
        elif kind == "plan":
            self._planned(path, key[2], result)
        elif kind == "replace":
            self._saved(key[2], result)
        elif kind == "save_copy":
            self._saved_copy(result)
        elif kind == "copy":
            self._copied(result)

    def _show_error(self, error):
        self.slow_timer.stop()
        self.loading_card.hide()
        self.canvas.show_picture(None)
        self.failed, self.after_load = error, None
        if self.sliding:
            self.slide_timer.start(1000)
        elif self.advancing:  # a broken song doesn't end the music
            QTimer.singleShot(1000, lambda path=self.path: self.path == path and self.failed and self._skip_song())
        self.controls_shown = True
        self._refresh()

    def _listed(self, paths, failed):
        if failed and not self.path:
            self.message.show_message("photo-off", t("error.folder_read"), "", buttons=True)
            self._arrange()
            return
        if self.path and self.path not in paths and os.path.exists(self.path):
            paths = sorted([*paths, self.path], key=folder.natural_key)  # opened by name, whatever its extension
        if self.path in paths:
            self.paths, self.index = paths, paths.index(self.path)
            for near in self._neighbors():
                if near not in self.previews and self.canvas.picture:
                    self.jobs.request(("preview", near), 2, loader.decode, near, self.box())
            self._watch()
            self._refresh()
        elif paths:
            gone = bool(self.path)
            self._select(paths[min(max(self.index, 0), len(paths) - 1)], paths)
            if gone:
                self.tell(t("toast.gone"))
        else:
            self._select("", [])

    # -- changes by other programs -------------------------------------------------------------------------------------
    def _watch(self):
        if self.folder:
            watch_with_parents(self.watcher, [self.path or os.path.join(self.folder, "-")], prune=True)

    def _folder_changed(self):
        if self.saving or not self.folder:
            return
        self._list(1)
        for path, picture in list(self.previews.items()):
            with contextlib.suppress(OSError):
                if save.stamp(path) != picture.stamp:
                    if path == self.path and (picture.video or picture.song is not None):
                        continue  # don't start it again while it is still being recorded or copied
                    self.strip.forget(path)
                    if path != self.path:
                        del self.previews[path]
                    elif self.canvas.edit:
                        self.tell(t("toast.changed"), seconds=8)
                        self._watch()
                    else:
                        self.reload()
        if self.failed:
            self.reload()

    def reload(self):
        """Read the current file again."""
        self.previews.pop(self.path, None)
        self.canvas.edit = Edit()
        self.strip.forget(self.path)
        self._select(self.path)

    # -- actions -------------------------------------------------------------------------------------------------------
    def act(self, name):
        if self.question.isVisible():
            return
        if self.canvas.crop is not None and name not in ("fullscreen", "quit"):
            return
        only_pictures = {"rotate_left", "rotate_right", "crop", "save", "save_copy", "copy", "wallpaper", "annotate"}
        if name in only_pictures and (self.is_video() or self.is_song()):
            return
        if self.is_song() and name in ("zoom_in", "zoom_out", "fit", "actual", "toggle_zoom", "slideshow", "strip"):
            return
        if name in ("shuffle", "repeat") and not self.is_song():
            return
        if name in ("play", "mute", "back", "forward") and not self.playing():
            return
        needs_picture = {"rotate_left", "rotate_right", "crop", "save", "save_copy", "copy", "zoom_in", "zoom_out", "fit", "actual", "toggle_zoom"}
        needs_file = {"trash", "wallpaper", "annotate", "show_file"}
        picture = self.canvas.picture
        if name in needs_picture and (not picture or picture.path != self.path or self.saving):
            return
        if name in needs_file and (not self.path or self.saving):
            return
        if name in ("wallpaper", "annotate") and not self.noctalia:
            return
        getattr(self, "do_" + name)()

    def do_previous(self):
        self._step(-1)

    def do_next(self):
        self._step(1)

    def do_first(self):
        self._jump_to(0)

    def do_last(self):
        self._jump_to(-1)

    def _jump_to(self, place):
        if self.paths:
            self.go(self.paths.index(self.sequence()[place]))

    def do_zoom_in(self):
        self.canvas.zoom_by(1)

    def do_zoom_out(self):
        self.canvas.zoom_by(-1)

    def do_fit(self):
        self.canvas.zoom_fit()

    def do_actual(self):
        self.canvas.zoom_to(1.0)

    def do_toggle_zoom(self):
        self.canvas.toggle_actual()

    def do_fullscreen(self):
        if self.isFullScreen():
            self._stop_slideshow()
            self.showNormal()
        else:
            self.showFullScreen()

    def do_details(self):
        self.settings.set("details", not self.settings.values["details"])
        self._load_details()
        self._refresh()

    def do_strip(self):
        self.settings.set("strip", not self.settings.values["strip"])
        self._refresh()
        self.strip.center()

    def do_quit(self):
        self.close()

    def _file_dialog(self, folder_only):
        from PySide6.QtWidgets import QFileDialog
        if folder_only:
            return QFileDialog.getExistingDirectory(self, t("open.folder"), self.folder)
        patterns = " ".join(f"*.{name}" for name in sorted(folder.PICTURES | folder.VIDEOS | folder.SONGS))
        return QFileDialog.getOpenFileName(self, t("open.file"), self.folder, f"{t('open.filter')} ({patterns});;{t('open.all')} (*)")[0]

    def do_open(self):
        path = self._file_dialog(False)
        if path:
            self.open(path)

    def do_open_folder(self):
        path = self._file_dialog(True)
        if path:
            self.open(path)

    # editing
    def _change(self, edit):
        self.history.append(("edit", self.canvas.edit))
        self.future = []
        self.canvas.set_edit(edit)
        self._refresh()

    def do_rotate_left(self):
        self._rotate(3)

    def do_rotate_right(self):
        self._rotate(1)

    def _rotate(self, turns):
        self._change(Edit((self.canvas.edit.turns + turns) % 4, self.canvas.edit.crop))

    def do_crop(self):
        self.hide_timer.stop()
        self.chosen_ratio = None
        self.canvas.start_crop()
        self.controls_shown = True
        self._refresh()

    def _set_ratio(self, ratio):
        self.chosen_ratio = ratio
        width, height = self.canvas.shown_size()
        self.canvas.crop.setRect(0, 0, width, height)
        if ratio is not None and ratio != 0 and height > width:
            ratio = 1 / ratio  # a portrait picture gets 3:4 instead of 4:3
        self.canvas.set_ratio(width / height if ratio == 0 else ratio)

    def _crop_changed(self):
        if self.canvas.crop is None:
            return
        _, _, width, height = self.canvas.crop_pixels()
        self.crop_size.setText(t("crop.size", width=number(width), height=number(height)))
        for ratio, button in self.ratio_buttons:
            button.setChecked(ratio == self.chosen_ratio)

    def _cancel_crop(self):
        self.canvas.end_crop()
        self._refresh()
        self.wake()

    def _apply_crop(self):
        """The frame is drawn on the turned picture; the edit keeps it in pixels of the original."""
        x, y, width, height = self.canvas.crop_pixels()
        old, (full_width, full_height) = self.canvas.edit, self.canvas.shown_size()
        self.canvas.end_crop()
        if (width, height) != (full_width, full_height):
            for _ in range(old.turns % 4):  # one quarter turn back at a time
                x, y, width, height = y, full_width - x - width, height, width
                full_width, full_height = full_height, full_width
            left, top = old.crop[:2] if old.crop else (0, 0)
            self._change(Edit(old.turns, (left + x, top + y, width, height)))
        self._refresh()
        self.wake()

    def do_undo(self):
        if self.saving:
            return
        if not self.history:
            return
        kind, *step = self.history.pop()
        if kind == "edit":
            self.future.append(self.canvas.edit)
            self.canvas.set_edit(step[0])
            self._refresh()
        elif kind == "trash":
            self._restore(step[0])
        elif kind == "replaced":
            self._undo_replace(step[0])
        elif kind == "turned":
            path, turns = step

            def turn_back():
                self._change(Edit(turns))
                self.tell(t("toast.turned_back"))
            if path == self.path:
                turn_back()
            else:
                def then():
                    self.after_load = turn_back
                    self._open(path)
                self.leave(then)

    def do_redo(self):
        if self.future and not self.saving:
            self.history.append(("edit", self.canvas.edit))
            self.canvas.set_edit(self.future.pop())
            self._refresh()

    # trash
    def do_trash(self):
        path, order = self.path, list(self.sequence())
        place = order.index(path) if path in order else 0
        self._stop_film()
        try:
            item = trash.move(path)
        except trash.TrashError as error:
            self.question.ask(t("trash.failed"), t("trash.failed.text", detail=str(error)), [(t("dialog.close"), "primary", None)])
            return
        self.canvas.edit = Edit()
        order = [other for other in order if other != path]
        self._select(order[min(place, len(order) - 1)] if order else "", [other for other in self.paths if other != path])
        self.history.append(("trash", item))
        self.tell(t("toast.trashed"), t("action.undo"), self.do_undo, seconds=8)

    def _restore(self, item):
        try:
            trash.restore(item)
        except trash.TrashError as error:
            self.question.ask(t("trash.restore_failed"), t("trash.restore_failed.text", detail=str(error)),
                              [(t("dialog.close"), "primary", None)])
            return

        def show():
            if os.path.dirname(item.original) == self.folder and folder.is_song(item.original) == self.is_song():
                paths = sorted({*self.paths, item.original}, key=folder.natural_key)
                self._select(item.original, paths)
            else:
                self._open(item.original)
            self.tell(t("toast.restored"))
        self.leave(show)

    # saving
    def leave(self, then):
        """Do `then`, after asking what to do with unsaved changes."""
        if self.saving:
            return
        if self.canvas.crop is not None:
            self._cancel_crop()
        if not self.canvas.edit:
            then()
            return

        def discard():
            self.canvas.set_edit(Edit())
            self.history = [step for step in self.history if step[0] != "edit"]
            then()
        self._stop_slideshow()
        self.question.ask(t("dialog.unsaved"), t("dialog.unsaved.text"), [
            (t("dialog.cancel"), "text", None), (t("dialog.discard"), "outline", discard),
            (t("action.save_copy"), "outline", lambda: self._save_then("save_copy", then)),
            (t("action.save"), "primary", lambda: self._save_then("save", then))])

    def _save_then(self, how, then):
        self.after_save = then
        getattr(self, "do_" + how)()

    def _busy(self, busy):
        self.saving = busy
        self.loading_label.setText(t("saving"))
        self.loading_card.setVisible(busy)
        self._refresh()

    def do_save(self):
        if self.canvas.edit:
            self._busy(True)
            path, edit = self.path, self.canvas.edit
            self.jobs.request(("plan", path, edit), 0, lambda: save._guard(lambda: save.plan(save.read_bytes(path), edit)))

    def _planned(self, path, edit, how):
        self._busy(False)
        if isinstance(how, Exception):
            self._save_failed(how)
        elif how.kind == save.LOSSLESS and not edit.crop:
            self._replace()
        else:
            cancel = (t("dialog.cancel"), "text", self._forget_then)
            copy = (t("action.save_copy"), "primary" if how.kind == save.COPY_ONLY else "outline", self.do_save_copy)
            if how.kind == save.COPY_ONLY:
                self.question.ask(t("dialog.copy.title"), t("dialog.copy.text", reason=t(how.reason)), [cancel, copy])
            else:
                text = [t("dialog.crop.text")] if how.kind == save.LOSSLESS else [t(how.reason)]
                self.question.ask(t("dialog.replace.title"), "\n".join(text), [cancel, copy, (t("dialog.replace"), "primary", self._replace)])

    def _forget_then(self):
        self.after_save = None

    def _replace(self):
        self._busy(True)
        path, edit = self.path, self.canvas.edit
        self.jobs.request(("replace", path, edit), 0, save.replace, path, edit, self.canvas.picture.stamp)

    def _saved(self, edit, saved):
        self._busy(False)
        if isinstance(saved, Exception):
            self._save_failed(saved)
            return
        self.history = [step for step in self.history if step[0] != "edit"]
        if saved.backup:
            self.history.append(("replaced", saved))
            self.tell(t("toast.saved_trash"), t("action.undo"), self.do_undo, seconds=8)
        else:
            self.history.append(("turned", saved.path, -edit.turns % 4))
            self.tell(t("toast.saved"))
        self.canvas.edit = Edit()
        self._finish_save(reload=True)

    def _finish_save(self, reload):
        then, self.after_save = self.after_save, None
        if reload and not then:
            self.reload()
        elif then:
            self.previews.pop(self.path, None)
            self.strip.forget(self.path)
            then()

    def _save_failed(self, error):
        self.after_save = None
        self.question.ask(t("dialog.failed"), t(error.key), [(t("dialog.close"), "primary", None)])

    def _undo_replace(self, saved):
        try:
            save.undo_replace(saved)
        except save.SaveError as error:
            self._save_failed(error)
            return
        self.tell(t("toast.undone"))
        if saved.path == self.path:
            self.reload()
        else:
            self.leave(lambda: self._open(saved.path))

    def do_save_copy(self):
        self._busy(True)
        path, edit = self.path, self.canvas.edit
        self.jobs.request(("save_copy", path, edit), 0, save.save_copy, path, edit, self.canvas.picture.stamp)

    def _saved_copy(self, saved):
        self._busy(False)
        if isinstance(saved, Exception):
            self._save_failed(saved)
            return
        self.canvas.set_edit(Edit())
        self.history = [step for step in self.history if step[0] != "edit"]
        self.future = []
        name = readable(os.path.basename(saved.path))
        self.tell(t(saved.lost[0] if saved.lost else "toast.saved_copy", name=name), seconds=5)
        if self.after_save:
            self._finish_save(reload=False)
        else:
            self._select(saved.path, sorted({*self.paths, saved.path}, key=folder.natural_key))

    # desktop
    def do_copy(self):
        path, edit = self.path, self.canvas.edit

        def work():
            return edit.apply(loader.decode(path).levels[0])
        self.jobs.request(("copy", path), 0, work)

    def _copied(self, image):
        if isinstance(image, QImage):
            data = QMimeData()
            data.setImageData(image)
            QApplication.clipboard().setMimeData(data)
            self.tell(t("toast.copied"))
        else:
            self.tell(t(image.key, **image.values))

    def _noctalia(self, *args, done=""):
        process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        for name in ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH"):  # of the AppImage
            environment.remove(name)
        process.setProcessEnvironment(environment)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        def finished(code=1, *_):
            output = bytes(process.readAll().data()).decode("utf-8", "replace").strip()
            if code or output.lower().startswith("error"):
                self.tell(t("toast.command_failed", detail=readable(output.split("\n")[0][:120])), seconds=6)
            elif done:
                self.tell(done)
            process.deleteLater()
        process.finished.connect(finished)
        process.errorOccurred.connect(lambda error: finished() if error == QProcess.ProcessError.FailedToStart else None)
        process.start(self.noctalia, ["msg", *args])

    def do_wallpaper(self):
        self.leave(lambda: self._noctalia("wallpaper-set", self.path, done=t("toast.wallpaper")))

    def do_annotate(self):
        self.leave(lambda: self._noctalia("annotate", self.path))

    def do_show_file(self):
        from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
        message = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                                "org.freedesktop.FileManager1", "ShowItems")
        message.setArguments([[QUrl.fromLocalFile(self.path).toString(QUrl.ComponentFormattingOption.FullyEncoded)], ""])
        watcher = QDBusPendingCallWatcher(QDBusConnection.sessionBus().asyncCall(message), self)

        def answered(call):
            if call.isError():
                self.tell(t("toast.show_failed"))
            call.deleteLater()
        watcher.finished.connect(answered)

    # slideshow
    def do_slideshow(self):
        if self.sliding:
            self._stop_slideshow()
        elif len(self.paths) > 1:
            def start():
                self.sliding = True
                self.controls_shown = False
                if not self.isFullScreen():
                    self.showFullScreen()
                self.canvas.zoom_fit()
                self._time_slide()
                self._refresh()
                self.hide_timer.start(400)
            self.leave(start)

    def _stop_slideshow(self):
        if self.sliding:
            self.sliding = False
            self.slide_timer.stop()
            self.wake()
            self._refresh()

    def _time_slide(self):
        """A picture stays for some seconds, a video until its end."""
        if self.sliding and self.playing():
            self.film.play()
        elif self.sliding:
            self.slide_timer.start(self.settings.values["seconds"] * 1000)

    def _next_slide(self):
        if self.sliding and len(self.paths) > 1:
            self.go(self.index + 1)

    # -- details, messages, menu ---------------------------------------------------------------------------------------
    def _load_details(self):
        if self.settings.values["details"] and self.path:
            self._fill_details()
            if not self.info:
                self.jobs.request(("details", self.path), 2, loader.details, self.path)

    def detail_rows(self):
        info, picture = self.info, self.canvas.picture
        rows = [("name", readable(os.path.basename(self.path))), ("folder", readable(os.path.basename(self.folder) or self.folder))]
        if picture and picture.path == self.path and picture.song is not None:
            rows += [(name, readable(picture.song[name])) for name in ("title", "artist", "album") if picture.song.get(name)]
            rows.append(("length", duration(picture.length)))
        elif picture and picture.path == self.path:
            width, height = self.canvas.shown_size()
            megapixels = width * height / 1e6
            rows.append(("size", t("details.megapixels" if megapixels >= 0.95 else "details.pixels", width=number(width),
                                   height=number(height), mp=number(megapixels, 1))))
            if picture.video:
                rows.append(("length", duration(picture.length)))
        if info:
            rows.append(("file", file_size(info["bytes"])))
            rows.append(("taken", date(info["taken"])) if "taken" in info else ("modified", date(info["modified"])))
            rows += [(name, readable(info[name])) for name in ("camera", "lens") if name in info]
            parts = []
            if "exposure" in info:
                seconds = info["exposure"]
                parts.append(t("details.exposure", value=f"1/{number(1 / seconds)}" if 0 < seconds < 0.3 else number(seconds, 1)))
            if "aperture" in info:
                parts.append(t("details.aperture", value=number(info["aperture"], 1)))
            if "iso" in info:
                parts.append(t("details.iso", value=number(info["iso"])))
            if "focal" in info:
                parts.append(t("details.focal", value=number(info["focal"])))
            if parts:
                rows.append(("settings", "  ".join(parts)))
        return rows

    def _fill_details(self):
        rows = self.detail_rows()
        if rows == self.shown_rows:
            return
        self.shown_rows = rows
        while self.details_grid.count():
            widget = self.details_grid.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for row, (name, value) in enumerate(rows):
            text = label("\u200b".join(value) if len(value) > 26 and " " not in value else value, wrap=True)  # long names may break anywhere
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            title = label(t("details." + name), "muted")
            self.details_grid.addWidget(title, row, 0, Qt.AlignmentFlag.AlignTop)
            self.details_grid.addWidget(text, row, 1)
            title.show()  # a hidden label takes no room, and Qt would show these only later
            text.show()
        self.details_card.box.activate()
        self._arrange()

    def tell(self, text, action="", then=None, seconds=3):
        self.toast.tell(text, action, then)
        self._arrange()
        self.toast_timer.start(seconds * 1000)

    def show_menu(self, place):
        """At `place`, or below the button that opens it."""
        if self.question.isVisible() or self.canvas.crop is not None:
            return
        menu = QMenu(self)
        has_file, plays = bool(self.path), self.is_video() or self.is_song()
        picture = bool(self.canvas.picture) and not self.saving and not plays

        def add(name, enabled=True):
            menu.addAction(f"{t('action.' + name)}\t{SHORTCUTS.get(name, '')}", lambda: self.act(name)).setEnabled(enabled)
        if self.playing():
            for name in ("play", "back", "forward", "mute", *(["shuffle"] if self.is_song() else [])):
                add(name)
            if self.is_song():
                modes = menu.addMenu(t("action.repeat"))
                for mode in REPEATS:
                    entry = modes.addAction(t("repeat." + mode), lambda mode=mode: self._set_repeat(mode))
                    entry.setCheckable(True)
                    entry.setChecked(mode == self.settings.values["repeat"])
            menu.addSeparator()
        add("open")
        add("open_folder")
        menu.addSeparator()
        add("copy", picture)
        add("show_file", has_file)
        if self.noctalia:
            add("wallpaper", has_file and not plays)
            add("annotate", has_file and not plays)
        menu.addSeparator()
        add("save", bool(self.canvas.edit))
        add("save_copy", picture)
        add("undo", bool(self.history))
        add("trash", has_file)
        menu.addSeparator()
        add("fullscreen")
        speeds = menu.addMenu(t("menu.interval"))
        for seconds in SPEEDS:
            entry = speeds.addAction(t("menu.seconds", seconds=seconds), lambda seconds=seconds: self.settings.set("seconds", seconds))
            entry.setCheckable(True)
            entry.setChecked(seconds == self.settings.values["seconds"])
        remember = menu.addAction(t("menu.recent"), self._toggle_remember)
        remember.setCheckable(True)
        remember.setChecked(self.settings.values["remember"])
        add("quit")
        for popup in (menu, speeds):
            popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # for the round corners
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(place or self.top_card.mapToGlobal(self.top_card.rect().bottomRight()) + QPoint(1 - menu.sizeHint().width(), 6))

    def _remember(self, path):
        if self.settings.values["remember"] and not folder.is_song(path):  # the plugin shows pictures
            recent.add(path)

    def _toggle_remember(self):
        self.settings.set("remember", not self.settings.values["remember"])
        if not self.settings.values["remember"]:
            recent.clear()

    # -- keyboard, drops, closing --------------------------------------------------------------------------------------
    def keyPressEvent(self, event):
        key, modifiers = event.key(), event.modifiers()
        control, shift = bool(modifiers & M.ControlModifier), bool(modifiers & M.ShiftModifier)
        if self.canvas.crop is not None:
            if key in (K.Key_Return, K.Key_Enter):
                self._apply_crop()
                return
            if key == K.Key_Escape:
                self._cancel_crop()
                return
        if key == K.Key_Escape:
            if self.sliding or self.isFullScreen():
                self._stop_slideshow()
                self.showNormal()
            return
        if modifiers & (M.AltModifier | M.MetaModifier):
            return
        action = KEYS.get((key, control, shift))
        if action is None and key in (K.Key_Plus, K.Key_Equal):
            action = "zoom_in"
        elif action is None and key in (K.Key_Minus, K.Key_Underscore):
            action = "zoom_out"
        if key == K.Key_Space and action == "next" and (self.is_video() or self.is_song()):
            action = "play"
        elif action == "rotate_right" and self.is_song():
            action = "repeat"
        if action and (not event.isAutoRepeat() or action in REPEATING):
            self.act(action)

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = next((url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()), "")
        if path and not self.question.isVisible():
            event.setDropAction(Qt.DropAction.CopyAction)  # never let the source move its file away
            event.accept()
            self.open(path)

    def closeEvent(self, event):
        if self.saving:
            event.ignore()
            return
        if self.canvas.edit:
            event.ignore()
            if not self.question.isVisible():
                self.leave(lambda: QTimer.singleShot(0, self.close))
            return
        if self.path and not self.failed:
            self._remember(self.path)
        self._stop_film()
        if self.controls_on_desktop:
            self.controls_on_desktop.close()
        self._remove_art()
        if self.volume_timer.isActive():
            self.settings.write()
        self.jobs.close()
        event.accept()
