"""The pictures and videos of a folder, or its songs, in natural order (2.jpg before 10.jpg). Qt-free."""

import os
import re

# A fixed list: asking Qt for its formats would load every image plugin before the first picture appears.
# A file with another name still opens when it is named directly.
PICTURES = frozenset((
    "jpg jpeg jpe jfif png webp avif heic heif hif jxl gif svg svgz tif tiff bmp ico jp2 j2k tga qoi psd psb xcf kra ora exr hdr dds "
    "pbm pgm ppm pcx xbm xpm "
    "3fr arw cr2 cr3 crw dcr dng erf fff iiq k25 kdc mef mos mrw nef nrw orf pef raf raw rw2 rwl sr2 srf srw x3f").split())
VIDEOS = frozenset("mp4 m4v mov mkv webm avi mpg mpeg ogv wmv flv 3gp 3g2 mts m2ts".split())
SONGS = frozenset("mp3 flac ogg oga opus m4a m4b aac wav wma aif aiff".split())

DIGITS = re.compile(r"(\d+)")


def extension(name):
    return os.path.splitext(name)[1][1:].lower()


def is_video(name):
    return extension(name) in VIDEOS


def is_song(name):
    return extension(name) in SONGS


def list_folder(folder, songs=None):
    """Its pictures and videos, or its songs: they don't mix. None: the songs only when there is nothing else."""
    if songs is None:
        return _list(folder, PICTURES | VIDEOS) or _list(folder, SONGS)
    return _list(folder, SONGS if songs else PICTURES | VIDEOS)


def natural_key(path):
    """Numbers compare by value; the name itself settles ties such as 1.jpg and 01.jpg."""
    name = os.path.basename(path)
    # \d also matches digits like "²" or Arabic ones; int() reads the latter, isdecimal() keeps the former out
    parts = [(0, int(part), "") if part.isdecimal() and len(part) < 40 else (1, 0, part.casefold())
             for part in DIGITS.split(name) if part]
    return parts, name


def _list(folder, extensions):
    """Every such file directly in `folder`; raises OSError when it can't be read."""
    paths = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if not entry.name.startswith(".") and extension(entry.name) in extensions:
                try:
                    if entry.is_file():  # follows links
                        paths.append(os.path.join(folder, entry.name))
                except OSError:
                    continue
    paths.sort(key=natural_key)
    return paths
