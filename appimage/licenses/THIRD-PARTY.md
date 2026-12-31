# Software inside the AppImage

Noctalia Viewer itself is under the MIT License. The AppImage also contains the software below, unchanged and as separate
files. Each keeps its own license. In the AppImage, this list and all texts are in `usr/share/licenses/noctalia-viewer/`.

| Software | Version | License | Text |
| --- | --- | --- | --- |
| Qt | 6.12.0 | LGPL-3.0 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| PySide6 and Shiboken6 | 6.12.0 | LGPL-3.0 | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| Libraries inside Qt and PySide6 | | mostly MIT, BSD and Apache-2.0; two small parts LGPL-2.1 and MPL-2.0 | `qt-third-party.txt` |
| FFmpeg, as built by Qt | 9.0.1 | LGPL-2.1 or later, parts of it MIT, BSD, MPL-2.0 and similar | `LGPL-2.1.txt`, `qt-third-party.txt` |
| ICU | 73 | Unicode-3.0 | `icu.txt` |
| Python | 3.12.15 | PSF-2.0, the libraries in it MIT, BSD and similar | `python.txt` |
| Pillow and the libraries in it | 13.0.0 | MIT-CMU, the libraries BSD, MIT and similar | `pillow.txt` |
| jeepney | 0.9.0 | MIT | `jeepney.txt` |
| Tabler Icons | | MIT | `tabler-icons.txt` |
| Start files of python-appimage | 1.4.7 | MIT | `python-appimage.txt` |
| AppImage runtime | 20251108 | MIT | `appimage-runtime/` |
| libfuse, inside the runtime | 3.15.0 | LGPL-2.1 | `appimage-runtime/` |
| musl, squashfuse, zstd, zlib, inside the runtime | | MIT, BSD, zlib | `appimage-runtime/` |

`GPL-3.0.txt` is here because the LGPL-3.0 is written as an addition to it. Nothing in the AppImage is available under the
GPL only.

Where a part offers a choice that includes the GPL, such as FreeType, the other license is used. The LGPL-2.1 and MPL-2.0
parts are the description of KDE's menu protocol and the Public Suffix List; their source is part of Qt's.

FFmpeg was built without its GPL parts (`--enable-gpl`) and without x264, x265 or other GPL libraries. It plays videos and
songs and is not used to write any. Its copies of three files from the Independent JPEG Group's library were changed by the FFmpeg project.

This software is based in part on the work of the Independent JPEG Group. Portions of this software are copyright The
FreeType Project (<https://freetype.org>). All rights reserved.

## Source code

- Qt: <https://download.qt.io/official_releases/qt/6.12/6.12.0/single/>
- ICU: <https://github.com/unicode-org/icu/tree/release-73-2>
- FFmpeg: <https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz>; Qt's build scripts and options for it:
  <https://github.com/qt/qt5/tree/v6.12.0/coin/provisioning/common> (`linux`, `shared`, `unix`)
- PySide6 and Shiboken6: <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/>
- libfuse: <https://github.com/libfuse/libfuse/releases/tag/fuse-3.15.0>; its patch and the source and build scripts of the
  runtime: <https://github.com/AppImage/type2-runtime/tree/20251108>

## Using your own version of them

You may change these libraries and run Noctalia Viewer with your version:

1. Unpack the AppImage: `./Noctalia-Viewer-*.AppImage --appimage-extract`
2. Replace the files in `squashfs-root/opt/python3.12/lib/python3.12/site-packages/`, in `PySide6` or `shiboken6`.
   FFmpeg's are `PySide6/Qt/lib/libav*` and `libsw*`.
3. Start `squashfs-root/AppRun`, or pack the folder again with
   [appimagetool](https://github.com/AppImage/appimagetool). Its option `--runtime-file` takes your own runtime.

You may also reverse engineer the AppImage to find errors in such changes.
