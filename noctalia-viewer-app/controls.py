"""The small building blocks of the window: buttons, sliders, cards, a message, a question."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget

from icons import ICONS


class Button(QPushButton):
    """Takes the keyboard only with Tab, so that a click leaves the arrow keys to the pictures."""

    def __init__(self, text, look, tooltip="", clicked=None, checkable=False):
        super().__init__(ICONS[text] if look == "icon" else text)
        self.setProperty("look", look)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCheckable(checkable)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip.split("  ")[0])
        if clicked:
            self.clicked.connect(lambda *_: clicked())

    def set_icon(self, name):
        self.setText(ICONS[name])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.ignore()  # Qt would move the focus instead
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)


class Slider(QSlider):
    """Jumps to where it is clicked. Leaves the keyboard to the pictures."""

    picked = Signal(int)  # by the user

    def __init__(self, name, largest, width):
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setRange(0, largest)
        self.setFixedSize(width, 30)
        self.setAccessibleName(name)
        self.setToolTip(name)

    def _pick(self, event):
        handle = 12  # as in the style sheet
        share = (event.position().x() - handle / 2) / max(1, self.width() - handle)
        self.setValue(round(min(max(share, 0), 1) * self.maximum()))
        self.picked.emit(self.value())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._pick(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._pick(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(False)

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps:
            self.setValue(self.value() + round(steps * self.maximum() / 20))
            self.picked.emit(self.value())
        event.accept()


def label(text="", look="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)  # file names are not markup
    widget.setWordWrap(wrap)
    if look:
        widget.setProperty("look", look)
    return widget


class ElidedLabel(QLabel):
    """One line that ends in … when there is no room."""

    def __init__(self, look="", mode=Qt.TextElideMode.ElideMiddle):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("look", look)
        self.full, self.mode, self.limit = "", mode, 420
        self.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def set_text(self, text, limit=None):
        self.full, self.limit = text, limit or self.limit
        self.ensurePolished()
        self.setText(self.fontMetrics().elidedText(text, self.mode, self.limit))
        self.adjustSize()


class Card(QFrame):
    """A surface over the picture. Clicks on it don't reach the picture."""

    def __init__(self, parent, vertical=False, margin=6, gap=4):
        super().__init__(parent)
        self.setProperty("look", "card")
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.box = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        self.box.setContentsMargins(margin, margin, margin, margin)
        self.box.setSpacing(gap)

    def add(self, *widgets):
        for widget in widgets:
            if isinstance(self.box, QHBoxLayout):
                self.box.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
            else:
                self.box.addWidget(widget)
        return self

    def line(self):
        widget = QFrame()
        widget.setProperty("look", "line")
        widget.setFixedSize(1, 18)
        self.box.addWidget(widget)
        return widget


class Message(QWidget):
    """What stands in the middle when there is no picture."""

    def __init__(self, parent):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setSpacing(8)
        self.glyph, self.title, self.text = label(look="glyph"), label(look="heading", wrap=True), label(look="muted", wrap=True)
        for widget in (self.glyph, self.title, self.text):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(widget)
        self.buttons = QWidget()
        self.row = QHBoxLayout(self.buttons)
        self.row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.buttons)

    def show_message(self, glyph, title, text, buttons=False):
        self.glyph.setText(ICONS[glyph])
        self.title.setText(title)
        self.text.setText(text)
        self.buttons.setVisible(buttons)
        self.show()


class Toast(Card):
    def __init__(self, parent):
        super().__init__(parent)
        self.box.setContentsMargins(14, 6, 6, 6)
        self.text = label()
        self.action = Button("", "outline")
        self.action.clicked.connect(self._act)
        self.add(self.text, self.action)
        self.then = None

    def tell(self, text, action="", then=None):
        self.text.setText(text)
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.box.setContentsMargins(14, 6, 6 if action else 14, 6)
        self.setMinimumHeight(46)
        self.then = then
        self.adjustSize()
        self.show()
        self.raise_()

    def _act(self):
        self.hide()
        self.window().setFocus()
        if self.then:
            self.then()


class Question(QWidget):
    """A card over the darkened window. Escape answers with `cancel`."""

    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("look", "shade")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.card = Card(self, vertical=True, margin=20, gap=10)
        self.card.setFixedWidth(400)
        self.title, self.text = label(look="heading", wrap=True), label(wrap=True)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        self.card.add(self.title, self.text)
        self.card.box.addSpacing(6)
        self.card.box.addLayout(self.row)
        outer.addWidget(self.card)
        self.answers = []
        self.hide()

    def ask(self, title, text, answers):
        """answers: [(text, look, function or None)]; the last one has the keyboard, the first one is Escape."""
        self.title.setText(title)
        self.text.setText(text)
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.answers = answers
        self.row.addStretch(1)
        for number, (name, look, _) in enumerate(answers):
            button = Button(name, look, clicked=lambda number=number: self.answer(number))
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.row.addWidget(button)
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        button.setFocus()

    def answer(self, number):
        if self.isVisible():
            self.hide()
            self.closed.emit()
            if self.answers[number][2]:
                self.answers[number][2]()

    def focusNextPrevChild(self, forward):
        buttons = [self.row.itemAt(n).widget() for n in range(self.row.count()) if self.row.itemAt(n).widget()]
        at = next((n for n, button in enumerate(buttons) if button.hasFocus()), 0)
        buttons[(at + (1 if forward else -1)) % len(buttons)].setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.answer(0)
        event.accept()  # nothing reaches the picture behind it
