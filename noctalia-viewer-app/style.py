"""Noctalia's look as a Qt style sheet, with the sizes of Noctalia Calc."""

import os

from PySide6.QtGui import QColor, QFont, QFontDatabase

ICON_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "icons.ttf")
CARD, BUTTON = 12, 8  # corner radius before Noctalia's own scale


def load_icon_font():
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(ICON_FONT))
    return families[0] if families else ""


def app_font(style):
    font = QFont()
    if style.get("font_family"):
        font.setFamilies([style["font_family"], "sans-serif"])
    font.setPixelSize(13)
    return font


def translucent(color, alpha):
    color = QColor(color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def sheet(roles, style, icons):
    scale = style.get("radius_scale", 1.0)
    # Half of the height at most, or Qt draws square corners: a card with one row is 46 pixels high, a button 32.
    card, button = min(round(CARD * scale), 23), min(round(BUTTON * scale), 16)
    r = roles
    return f"""
    QLabel {{ color: {r['on_surface']}; background: transparent; }}
    QLabel[look="muted"] {{ color: {r['on_surface_variant']}; font-size: 12px; }}
    QLabel[look="title"] {{ font-size: 14px; font-weight: bold; }}
    QLabel[look="heading"] {{ font-size: 18px; font-weight: bold; }}
    QLabel[look="glyph"] {{ font-family: "{icons}"; font-size: 44px; color: {r['on_surface_variant']}; }}
    QFrame[look="card"] {{ background: {r['surface_container']}; border: 1px solid {r['outline_variant']}; border-radius: {card}px; }}
    QFrame[look="line"] {{ background: {r['outline_variant']}; border: none; }}
    QWidget[look="shade"] {{ background: {translucent(r['surface'], 0.6)}; }}
    QPushButton {{ color: {r['on_surface']}; background: transparent; border: 1px solid transparent; border-radius: {button}px;
                   min-height: 30px; max-height: 30px; padding: 0 10px; font-size: 13px; }}
    QPushButton[look="icon"] {{ font-family: "{icons}"; font-size: 18px; padding: 0; min-width: 30px; max-width: 30px; }}
    QPushButton[look="outline"] {{ border-color: {r['outline_variant']}; }}
    QPushButton[look="primary"], QPushButton:checked {{ background: {r['primary']}; color: {r['on_primary']}; }}
    QPushButton[look="destructive"] {{ background: {r['error']}; color: {r['on_error']}; }}
    QPushButton:focus {{ border-color: {r['primary']}; }}
    QPushButton:hover:enabled {{ background: {r['hover']}; color: {r['on_hover']}; border-color: transparent; }}
    QPushButton:disabled {{ color: {translucent(r['on_surface'], 0.35)}; background: transparent; }}
    QSlider {{ background: transparent; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {r['surface_container_highest']}; }}
    QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {r['primary']}; }}
    QSlider::handle:horizontal {{ width: 12px; margin: -4px 0; border-radius: 6px; background: {r['primary']}; }}
    QToolTip {{ background: {r['surface_container_highest']}; color: {r['on_surface']}; border: 1px solid {r['outline_variant']};
                padding: 5px 8px; font-size: 12px; }}
    QMenu {{ background: {r['surface_container']}; color: {r['on_surface']}; border: 1px solid {r['outline_variant']};
             border-radius: {min(card, 20)}px; padding: 6px; }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: {min(button, 13)}px; }}
    QMenu::item:selected {{ background: {r['hover']}; color: {r['on_hover']}; }}
    QMenu::item:disabled {{ color: {translucent(r['on_surface'], 0.35)}; background: transparent; }}
    QMenu::separator {{ height: 1px; background: {r['outline_variant']}; margin: 5px 8px; }}
    """
