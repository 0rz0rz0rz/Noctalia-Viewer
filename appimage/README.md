# The AppImage

<img src="recipe/noctalia-viewer.png" alt="Icon of Noctalia Viewer" width="96">

```sh
appimage/build-appimage.sh
```

builds `dist/Noctalia-Viewer-<version>-<arch>.AppImage` (63 MB). It needs `python3`, `curl`, `readelf` (binutils) and, the
first time, a network connection. Only x86_64 has been built and tested.

| File | Job |
| --- | --- |
| `build-appimage.sh` | Builds the AppImage |
| `prune-qt.py` | Leaves out the parts of Qt that the app does not use |
| `fetch-pinned.sh` | Downloads Python, Qt with FFmpeg, Pillow, jeepney and the build tools into `cache/` and checks every file |
| `pins.sh`, `*.lock` | The versions and checksums of those files |
| `requirements.txt` | The Python packages inside the AppImage |
| `licenses/` | The licenses of everything inside, and where to get the source code |
| `recipe/` | Desktop entry, start script and icon |
| `icon.svg` | The icon's source: `rsvg-convert -w 256 appimage/icon.svg -o appimage/recipe/noctalia-viewer.png` |

## Formats

The AppImage can't use the image plugins of the system. The self-test opens a small sample of each format:

```sh
dist/Noctalia-Viewer-*.AppImage --selftest /tmp/noctalia-viewer.png
```

| | Formats |
| --- | --- |
| Open | JPEG, PNG, WebP, AVIF, GIF, SVG, TIFF, BMP, ICO, JPEG 2000, TGA, QOI, DDS, PCX, PPM, PSD with 8 bits per channel |
| Play | MP4, MOV, MKV, WebM and others with H.264, HEVC, VP8, VP9 or MPEG-4 |
| Play as songs | MP3, FLAC, OGG, Opus, M4A, AAC, WAV, WMA, AIFF |
| Don't open | AV1 videos, HEIC, JPEG XL, EXR, HDR, PSD with 16 bits per channel. XCF, KRA and RAW have no sample and are not expected to work. |

FFmpeg decodes AV1 only with the help of dav1d, which Qt's build leaves out, or of a graphics card. From source, AV1 plays.

The self-test's PSD sample has 16 bits, so it is listed as not opening. From source, with `kimageformats` installed, all
samples open.

## Licenses

Everything inside must be compatible with the MIT license, and nothing may be available under the GPL only. That is why
HEIC and JPEG XL are missing: the Pillow plugins for them come with GPL code.

**Always check the license before you add or update something**, also of the libraries inside a wheel. Then:

1. Add it to [`licenses/THIRD-PARTY.md`](licenses/THIRD-PARTY.md), with its license text if it brings none.
2. Add it to the list of checked packages in `build-appimage.sh`.
3. After a new version of Qt or Python, run `python3 tools/collect_licenses.py`. It collects the texts of the libraries
   inside them from the official source code.

FFmpeg can be built as LGPL or as GPL. The one in PySide6 is LGPL: it has no `--enable-gpl` and no x264 or x265. The build
checks that every time.

The build stops at packages that are not on that list, at the GPL libraries it knows, and when a version in the notice is
out of date. It can't judge a license for you. In the finished AppImage the texts are in
`usr/share/licenses/noctalia-viewer/`.
