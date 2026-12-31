"""All texts of the interface come from translations/en.json. Numbers and dates follow the user's region."""

import json
import os
from datetime import datetime

from PySide6.QtCore import QDateTime, QLocale

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "translations", "en.json"), encoding="utf-8") as _handle:
    TEXTS = json.load(_handle)


def t(key, **values):
    text = TEXTS[key]
    return text.format(**values) if values else text


def readable(name):
    """A file name that is safe to show: no control characters, no broken encoding."""
    return "".join(char if char.isprintable() else "\ufffd" for char in name)


def number(value, decimals=0):
    return QLocale.system().toString(float(value), "f", decimals)


def date(when):
    """`when`: a timestamp, or the (year, month, day, hour, minute, second) of a camera."""
    try:
        moment = datetime(*when) if isinstance(when, tuple) else datetime.fromtimestamp(when)
    except (ValueError, OverflowError, OSError):
        return ""
    return QLocale.system().toString(QDateTime(moment), QLocale.FormatType.ShortFormat)


def duration(milliseconds):
    """1:05, or 1:02:03 from an hour on."""
    seconds = max(0, milliseconds) // 1000
    hours, minutes, seconds = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def file_size(count):
    return QLocale.system().formattedDataSize(count, 1, QLocale.DataSizeFormat.DataSizeTraditionalFormat)
