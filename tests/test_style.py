"""The look: round corners with every setting of Noctalia."""

import unittest

import sandbox
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QRegion
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QWidget

import controls
import style
from theme import Theme

app = QApplication.instance() or QApplication([])
EMPTY = QColor("#ff00ff")


class CornerTests(unittest.TestCase):
    def test_corners_are_round(self):
        """Qt draws square corners when a radius is more than half of the height. Noctalia's setting goes from 0 to 2."""
        for scale in (1.0, 2.0):
            host = QWidget()
            host.setStyleSheet(style.sheet(Theme(app.palette, app).roles, {"radius_scale": scale}, "none"))
            host.resize(400, 300)
            host.show()
            card = controls.Card(host)
            card.resize(200, 46)
            self.assert_round(card, f"card at {scale}")
            for look in ("icon", "outline", "primary"):
                button = QPushButton("x" if look == "icon" else "Save", host)
                button.setProperty("look", look)
                button.setCheckable(True)
                button.setChecked(True)     # filled, like under the pointer
                button.show()
                button.adjustSize()
                self.assert_round(button, f"{look} button at {scale}")
            menu = QMenu(host)
            entry = menu.addAction("Some entry")
            menu.ensurePolished()
            small = menu.font()
            small.setPointSize(8)           # a row is as high as its font
            menu.setFont(small)
            menu.resize(menu.sizeHint())
            menu.setActiveAction(entry)
            self.assert_round(menu, f"menu at {scale}")
            self.assert_round(menu, f"menu row at {scale}", menu.actionGeometry(entry))

    def assert_round(self, widget, name, area=None):
        image = QImage(widget.size(), QImage.Format.Format_ARGB32)
        image.fill(EMPTY)
        widget.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        outside = image.pixelColor(area.left() - 2, area.center().y()) if area else EMPTY
        area = area or widget.rect()
        self.assertEqual(image.pixelColor(area.topLeft() + QPoint(1, 1)), outside, f"{name}: square corner")
        self.assertNotEqual(image.pixelColor(area.center().x(), area.top() + 1), outside, f"{name}: nothing is painted")


if __name__ == "__main__":
    sandbox.run()
