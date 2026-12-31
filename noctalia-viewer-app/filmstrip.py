"""The row of small previews. Only the visible ones are read and drawn, so a folder can have any number of pictures."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import folder

HEIGHT, EDGE, GAP, MARGIN = 84, 68, 6, 8
KEPT = 300


class Filmstrip(QWidget):
    picked = Signal(int)
    wanted = Signal(list)  # paths without a preview, most urgent first
    active = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(HEIGHT)
        self.setMouseTracking(True)
        self.paths, self.current, self.offset, self.hover = [], -1, 0.0, -1
        self.images = {}  # path → QImage, or None when it can't be shown; the least recently drawn first
        self.colors, self.radius = {}, 8

    def set_paths(self, paths, current):
        moved = current != self.current or len(paths) != len(self.paths)
        self.paths, self.current = paths, current
        if moved:
            self.center()
        self.update()

    def forget(self, path):
        self.images.pop(path, None)
        self.update()

    def center(self):
        self.offset = self.current * (EDGE + GAP) - (self.width() - EDGE) / 2
        self._clamp()

    def _clamp(self):
        length = len(self.paths) * (EDGE + GAP) - GAP + 2 * MARGIN
        if length <= self.width():
            self.offset = -(self.width() - length) / 2 - MARGIN
        else:
            self.offset = min(max(self.offset, -MARGIN), length - self.width() - MARGIN)
        self.update()

    def visible_range(self):
        first = max(0, int(self.offset // (EDGE + GAP)))
        return range(first, min(len(self.paths), int((self.offset + self.width()) // (EDGE + GAP)) + 1))

    def add(self, path, image):
        self.images[path] = image
        while len(self.images) > KEPT:
            del self.images[next(iter(self.images))]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        missing = []
        for index in self.visible_range():
            path = self.paths[index]
            place = QRectF(index * (EDGE + GAP) - self.offset, (HEIGHT - EDGE) / 2, EDGE, EDGE)
            shape = QPainterPath()
            shape.addRoundedRect(place, self.radius, self.radius)
            painter.fillPath(shape, QColor(self.colors.get("surface_container_high", "#333")))
            image = self.images.get(path)
            if image is not None:
                self.images[path] = self.images.pop(path)
                side = min(image.width(), image.height())
                painter.save()
                painter.setClipPath(shape)
                painter.drawImage(place, image, QRectF((image.width() - side) / 2, (image.height() - side) / 2, side, side))
                painter.restore()
                if folder.is_video(path):
                    self._paint_mark(painter, place)
            elif path not in self.images:
                missing.append((abs(index - self.current), path))
            if index in (self.current, self.hover):
                painter.setPen(QPen(QColor(self.colors.get("primary" if index == self.current else "outline", "#fff")), 2))
                painter.drawRoundedRect(place.adjusted(1, 1, -1, -1), max(0, self.radius - 1), max(0, self.radius - 1))
        if missing:
            self.wanted.emit([path for _, path in sorted(missing)])

    def _paint_mark(self, painter, place):
        """A small play sign: this one is a video."""
        middle = place.bottomLeft() + QPointF(13, -13)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawEllipse(middle, 9, 9)
        painter.setBrush(QColor("#ffffff"))
        painter.drawPolygon([middle + QPointF(x, y) for x, y in ((-2.5, -4), (4.5, 0), (-2.5, 4))])
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _index(self, point):
        index = int((point.x() + self.offset) // (EDGE + GAP))
        inside = (point.x() + self.offset) % (EDGE + GAP) <= EDGE
        return index if inside and 0 <= index < len(self.paths) else -1

    def mouseMoveEvent(self, event):
        self.active.emit()
        self.hover = self._index(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.hover >= 0 else Qt.CursorShape.ArrowCursor)
        self.update()

    def leaveEvent(self, event):
        self.hover = -1
        self.update()

    def mousePressEvent(self, event):
        index = self._index(event.position())
        if event.button() == Qt.MouseButton.LeftButton and index >= 0:
            self.picked.emit(index)

    def wheelEvent(self, event):
        delta = event.angleDelta()
        self.offset -= (delta.y() or delta.x()) / 120 * 2 * (EDGE + GAP)
        self._clamp()

    def resizeEvent(self, event):
        self.center()
