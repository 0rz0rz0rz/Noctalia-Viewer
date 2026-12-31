"""Draws the picture: fit, zoom around the pointer, pan, and the crop frame."""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTransform
from PySide6.QtWidgets import QWidget

from save import Edit

MAX_ZOOM = 32.0
STEP = 1.2
HANDLE = 14  # how close the pointer has to be to an edge of the crop frame
SMALLEST_CROP = 8


class Canvas(QWidget):
    zoomed = Signal()
    active = Signal()          # the pointer moved
    fullscreen_wanted = Signal()
    menu_wanted = Signal(object)
    side_button = Signal(int)  # -1 back, 1 forward
    crop_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.picture, self.edit, self.film = None, Edit(), None
        self.fit, self.zoom, self.center = True, 1.0, QPointF()  # center: the point of the picture in the middle
        self.dragged = None
        self.crop, self.ratio, self.grip = None, None, None      # the frame being drawn, in pixels of the shown picture
        self.background, self.accent, self.checks = QColor("#16162c"), QColor("#ffffff"), (QColor("#888"), QColor("#aaa"))
        self.setAccessibleName("Picture")

    # -- what is shown -------------------------------------------------------------------------------------------------
    def show_picture(self, picture, edit=None, keep_view=False):
        same = keep_view and self.picture and picture and self.picture.size == picture.size
        self.picture, self.film = picture, None
        if not same:
            self.edit = edit or Edit()
            self.fit, self.crop = True, None
        self._settle()

    def set_edit(self, edit):
        self.edit, self.fit, self.crop = edit, True, None
        self._settle()

    def show_frame(self, image):
        self.film = image
        self.update()

    def shown_size(self):
        return self.edit.size(self.picture.size) if self.picture else (0, 0)

    def fit_zoom(self):
        """Large pictures shrink to the window; small ones stay at 100 %. A video fills it."""
        width, height = self.shown_size()
        if not width or not height:
            return 1.0
        ratio, space = self.devicePixelRatioF(), 90 if self.crop is not None else 0
        largest = MAX_ZOOM if self.picture.video else 1.0
        return min(largest, max(1, self.width() - space) * ratio / width, max(1, self.height() - 2 * space) * ratio / height)

    def scale(self):
        """Window units per pixel of the picture; at 100 % one pixel of the picture is one of the screen."""
        return self.zoom / self.devicePixelRatioF()

    # -- zoom and pan --------------------------------------------------------------------------------------------------
    def _settle(self):
        """Keep the picture inside the window, and tell the toolbar."""
        width, height = self.shown_size()
        lowest = self.fit_zoom()
        if self.fit:
            self.zoom = lowest
        scale = self.scale()
        for size, window, get, put in ((width, self.width(), self.center.x, self.center.setX),
                                       (height, self.height(), self.center.y, self.center.setY)):
            half = window / 2 / scale
            put(size / 2 if size <= 2 * half else min(max(get(), half), size - half))
        self.update()
        self._cursor(None)
        self.zoomed.emit()

    def zoom_to(self, zoom, at=None):
        """`at`: the point of the window that stays in place."""
        if not self.picture or self.picture.song is not None or self.crop is not None:
            return
        lowest = self.fit_zoom()
        zoom = min(MAX_ZOOM, max(zoom, min(lowest, 1.0)))
        at = at if at is not None else QPointF(self.width() / 2, self.height() / 2)
        fixed = self.to_picture(at)
        self.fit = zoom <= lowest * 1.0001 if lowest < 1.0 else abs(zoom / lowest - 1) < 1e-6
        self.zoom = zoom
        middle = QPointF(self.width() / 2, self.height() / 2)
        self.center = fixed - (at - middle) / self.scale()
        self._settle()

    def zoom_by(self, steps, at=None):
        wanted = self.zoom * STEP ** steps
        for stop in (1.0, self.fit_zoom()):  # don't jump over 100 % and fit
            if min(self.zoom, wanted) < stop * 0.999 and stop * 1.001 < max(self.zoom, wanted):
                wanted = stop
                break
        self.zoom_to(wanted, at)

    def zoom_fit(self):
        if self.picture:
            self.fit = True
            self._settle()

    def toggle_actual(self, at=None):
        if self.fit and self.fit_zoom() != 1.0:
            self.zoom_to(1.0, at)
        else:
            self.zoom_fit()

    def to_picture(self, point):
        return self.center + (point - QPointF(self.width() / 2, self.height() / 2)) / self.scale()

    def from_picture(self, point):
        return (point - self.center) * self.scale() + QPointF(self.width() / 2, self.height() / 2)

    def picture_rect(self):
        width, height = self.shown_size()
        return QRectF(self.from_picture(QPointF(0, 0)), self.from_picture(QPointF(width, height)))

    def needs_more_pixels(self):
        return bool(self.picture and not self.picture.complete and
                    self.zoom * self.picture.width > self.picture.levels[0].width() * 1.05)

    # -- painting ------------------------------------------------------------------------------------------------------
    def _level(self):
        """The smallest copy that still has a pixel for every pixel on the screen."""
        if self.film is not None:
            return self.film
        needed = self.zoom * self.picture.width
        fitting = [level for level in self.picture.levels if level.width() >= needed * 0.99]
        return fitting[-1] if fitting else self.picture.levels[0]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.background)
        if not self.picture or self.picture.song is not None:  # the window shows the cover of a song
            return
        area = self.picture_rect()
        ratio = self.devicePixelRatioF()
        if self.fit or self.zoom == 1.0:  # on whole screen pixels, or 100 % would look soft
            area.moveTo(round(area.x() * ratio) / ratio, round(area.y() * ratio) / ratio)
        painter.setClipRect(self.rect())
        if self.picture.alpha:
            self._paint_checks(painter, area)
        image, full = self._level(), self.picture.size
        source = QRectF(*self.edit.crop) if self.edit.crop else QRectF(0, 0, *full)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.zoom < 3 or self.picture.video or self.picture.width != image.width())
        painter.save()
        painter.translate(area.center())
        painter.rotate(90 * (self.edit.turns % 4))
        scale = self.scale()
        painter.scale(scale, scale)
        painter.translate(-source.center())
        # only the visible part, or a large zoom would work through the whole picture
        visible = painter.transform().inverted()[0].mapRect(QRectF(self.rect())).adjusted(-2, -2, 2, 2).intersected(source)
        if self.zoom >= 1:
            visible = QRectF(visible.toAlignedRect()).intersected(source)
        across, down = image.width() / full[0], image.height() / full[1]
        painter.drawImage(visible, image, QTransform.fromScale(across, down).mapRect(visible))
        painter.restore()
        if self.crop is not None:
            self._paint_crop(painter)

    def _paint_checks(self, painter, area):
        size, (light, dark) = 10, self.checks
        shown = area.intersected(QRectF(self.rect()))
        painter.fillRect(shown, light)
        painter.save()
        painter.setClipRect(shown)
        for row in range(int(shown.height() // size) + 1):
            for column in range(row % 2, int(shown.width() // size) + 1, 2):
                painter.fillRect(QRectF(shown.x() + column * size, shown.y() + row * size, size, size), dark)
        painter.restore()

    def _paint_crop(self, painter):
        frame = self.crop_on_screen()
        shade = QColor(0, 0, 0, 150)
        whole = QRectF(self.rect())
        for part in (QRectF(whole.left(), whole.top(), whole.width(), frame.top()),
                     QRectF(whole.left(), frame.bottom(), whole.width(), whole.bottom() - frame.bottom() + 1),
                     QRectF(whole.left(), frame.top(), frame.left(), frame.height()),
                     QRectF(frame.right(), frame.top(), whole.right() - frame.right() + 1, frame.height())):
            painter.fillRect(part, shade)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1))
        for third in (1, 2):
            x, y = frame.left() + frame.width() * third / 3, frame.top() + frame.height() * third / 3
            painter.drawLine(QPointF(x, frame.top()), QPointF(x, frame.bottom()))
            painter.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(0, 0, 0, 120), 4))
        painter.drawRect(frame)
        painter.setPen(QPen(self.accent, 2))
        painter.drawRect(frame)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.accent)
        for x in (frame.left(), frame.center().x(), frame.right()):
            for y in (frame.top(), frame.center().y(), frame.bottom()):
                if (x, y) != (frame.center().x(), frame.center().y()):
                    painter.drawEllipse(QPointF(x, y), 5, 5)

    # -- crop ----------------------------------------------------------------------------------------------------------
    def start_crop(self):
        self.fit, self.crop, self.ratio = True, QRectF(0, 0, *self.shown_size()), None
        self._settle()
        self.crop_changed.emit()

    def end_crop(self):
        self.crop = self.grip = None
        self.fit = True
        self._settle()

    def crop_on_screen(self):
        return QRectF(self.from_picture(self.crop.topLeft()), self.from_picture(self.crop.bottomRight()))

    def crop_pixels(self):
        """(x, y, width, height) in whole pixels of the shown picture."""
        width, height = self.shown_size()
        left, top = max(0, round(self.crop.left())), max(0, round(self.crop.top()))
        right, bottom = min(width, round(self.crop.right())), min(height, round(self.crop.bottom()))
        return left, top, max(1, right - left), max(1, bottom - top)

    def set_ratio(self, ratio):
        """Width divided by height, or None. The frame becomes the largest one that fits into the old one."""
        self.ratio = ratio
        if ratio:
            middle, width, height = self.crop.center(), self.crop.width(), self.crop.height()
            width, height = min(width, height * ratio), min(height, width / ratio)
            self.crop = QRectF(middle.x() - width / 2, middle.y() - height / 2, width, height)
        self.update()
        self.crop_changed.emit()

    def _grip_at(self, point):
        """Which edges the pointer has: a set of l r t b, "move", or None."""
        frame = self.crop_on_screen()
        if not frame.adjusted(-HANDLE, -HANDLE, HANDLE, HANDLE).contains(point):
            return None
        edges = set()
        if abs(point.x() - frame.left()) <= HANDLE or abs(point.x() - frame.right()) <= HANDLE:
            edges.add("l" if abs(point.x() - frame.left()) < abs(point.x() - frame.right()) else "r")
        if abs(point.y() - frame.top()) <= HANDLE or abs(point.y() - frame.bottom()) <= HANDLE:
            edges.add("t" if abs(point.y() - frame.top()) < abs(point.y() - frame.bottom()) else "b")
        return edges or "move"

    def _drag_crop(self, point):
        grip, (start, frame) = self.grip, self.dragged
        moved = (point - start) / self.scale()
        width, height = self.shown_size()
        if grip == "move":
            x = min(max(frame.x() + moved.x(), 0), width - frame.width())
            y = min(max(frame.y() + moved.y(), 0), height - frame.height())
            self.crop = QRectF(x, y, frame.width(), frame.height())
        else:
            left, right, top, bottom = frame.left(), frame.right(), frame.top(), frame.bottom()
            least = min(SMALLEST_CROP, width, height)
            if "l" in grip:
                left = min(max(left + moved.x(), 0), right - least)
            if "r" in grip:
                right = max(min(right + moved.x(), width), left + least)
            if "t" in grip:
                top = min(max(top + moved.y(), 0), bottom - least)
            if "b" in grip:
                bottom = max(min(bottom + moved.y(), height), top + least)
            if self.ratio:
                left, top, right, bottom = self._with_ratio(grip, left, top, right, bottom)
            self.crop = QRectF(QPointF(left, top), QPointF(right, bottom))
        self.update()
        self.crop_changed.emit()

    def _with_ratio(self, grip, left, top, right, bottom):
        """The edge or corner opposite to the pointer stays; the frame shrinks until it has the ratio and fits."""
        width, height = self.shown_size()
        wide, high = right - left, bottom - top
        if grip <= {"l", "r"}:
            high = wide / self.ratio
        elif grip <= {"t", "b"}:
            wide = high * self.ratio
        else:
            wide, high = max(wide, high * self.ratio), max(high, wide / self.ratio)
        middle_x, middle_y = (left + right) / 2, (top + bottom) / 2
        room_x = right if "l" in grip else width - left if "r" in grip else 2 * min(middle_x, width - middle_x)
        room_y = bottom if "t" in grip else height - top if "b" in grip else 2 * min(middle_y, height - middle_y)
        shrink = min(1.0, room_x / wide, room_y / high)
        wide, high = wide * shrink, high * shrink
        x = right - wide if "l" in grip else left if "r" in grip else middle_x - wide / 2
        y = bottom - high if "t" in grip else top if "b" in grip else middle_y - high / 2
        return x, y, x + wide, y + high

    # -- pointer -------------------------------------------------------------------------------------------------------
    def can_pan(self):
        area = self.picture_rect()
        return self.picture is not None and self.picture.song is None and (area.width() > self.width() + 1 or area.height() > self.height() + 1)

    def _cursor(self, point):
        shape = Qt.CursorShape.ArrowCursor
        if self.crop is not None and point is not None:
            grip = self.grip or self._grip_at(point)
            if grip == "move":
                shape = Qt.CursorShape.SizeAllCursor
            elif grip:
                shape = (Qt.CursorShape.SizeHorCursor if grip <= {"l", "r"} else Qt.CursorShape.SizeVerCursor if grip <= {"t", "b"} else
                         Qt.CursorShape.SizeFDiagCursor if grip in ({"l", "t"}, {"r", "b"}) else Qt.CursorShape.SizeBDiagCursor)
        elif self.crop is None and self.can_pan():
            shape = Qt.CursorShape.ClosedHandCursor if self.dragged else Qt.CursorShape.OpenHandCursor
        self.setCursor(shape)

    def mousePressEvent(self, event):
        self.active.emit()
        button, point = event.button(), event.position()
        if button == Qt.MouseButton.LeftButton:
            if self.crop is not None:
                self.grip = self._grip_at(point)
                self.dragged = (point, QRectF(self.crop)) if self.grip else None
            elif self.can_pan():
                self.dragged = (point, QPointF(self.center))
            self._cursor(point)
        elif button == Qt.MouseButton.MiddleButton:
            self.toggle_actual(point)
        elif button in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
            self.side_button.emit(-1 if button == Qt.MouseButton.BackButton else 1)

    def mouseMoveEvent(self, event):
        self.active.emit()
        if self.dragged and self.crop is not None:
            self._drag_crop(event.position())
        elif self.dragged:
            start, center = self.dragged
            self.center = center - (event.position() - start) / self.scale()
            self._settle()
        self._cursor(event.position())

    def mouseReleaseEvent(self, event):
        self.dragged = self.grip = None
        self._cursor(event.position())

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.crop is None:
            self.dragged = None
            self.fullscreen_wanted.emit()

    def contextMenuEvent(self, event):
        self.menu_wanted.emit(event.globalPos())

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom_by(steps, event.position())

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom_to(self.zoom * math.exp(event.value()), event.position())
            return True
        return super().event(event)

    def resizeEvent(self, event):
        self._settle()
        QTimer.singleShot(0, self.crop_changed.emit)
