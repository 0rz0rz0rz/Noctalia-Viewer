# Noctalia Viewer

A viewer for pictures and videos, and a simple player for songs, that looks like a part of the
[Noctalia](https://noctalia.dev) shell. A double click shows the picture at once, the arrow keys move through the folder,
and the controls hide when you don't need them.

A small **Noctalia plugin** shows your recent pictures in the bar. The viewer itself runs as an **AppImage** on any Linux
desktop or from **source**.

<p align="center">
  <img src="docs/screenshots/details.png" alt="A picture with the details and the previews of its folder" width="820">
</p>

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/viewer.png" alt="Only the picture and the toolbar" width="200"></td>
    <td valign="top"><img src="docs/screenshots/video.png" alt="A video with its controls" width="200"></td>
    <td valign="top"><img src="docs/screenshots/song.png" alt="A song with its cover" width="200"></td>
    <td valign="top"><img src="docs/screenshots/crop.png" alt="Cropping" width="200"></td>
    <td valign="top"><img src="docs/screenshots/light.png" alt="The same window with a light palette" width="200"></td>
  </tr>
  <tr>
    <td align="center">Just the picture</td>
    <td align="center">Video</td>
    <td align="center">Song</td>
    <td align="center">Crop</td>
    <td align="center">Light palette</td>
  </tr>
</table>

- **Fast**: the next picture is ready before you ask for it. See the [measurements](noctalia-viewer-app/README.md#speed).
- **Zoom** with the wheel around the pointer, drag to move, fit or 100 %, fullscreen, slideshow, animated GIF and WebP.
- **Videos** play between the pictures of the same folder, with sound, and keep the screen awake.
- **Songs** play one after the other or shuffled, and repeat one or all, with cover, title and artist. Open one and the app stays with the songs of its
  folder. MP3, FLAC, OGG, Opus, M4A, AAC, WAV, WMA and AIFF.
- **Media controls**: videos and songs show up in Noctalia's bar, and the media keys work.
- **Rotate and crop** pictures. Nothing is written until you save.
- **Careful with your photos**: see [below](#what-happens-to-your-pictures).
- **Details**: size, date taken, camera, lens and exposure.
- **Delete** to the trash, with undo.
- **Set as wallpaper**, **annotate** (both with Noctalia), copy, and show in the file manager.
- **Follows your theme and your region**: Noctalia's colors, font and corners, also while it is open.
- **Offline**: it never goes online.

## Setup

| Choose | If you |
| --- | --- |
| [**A: Noctalia plugin**](#a-noctalia-plugin) | use the Noctalia shell and want your pictures in the bar, with or without the app |
| [**B: AppImage**](#b-appimage) | want one file to download and open, on any desktop. **Not sure? Take this one.** |
| [**C: Source code**](#c-source-code) | want the fastest start and the most formats, or to change the code |

<a id="c-noctalia-plugin"></a>

### A: Noctalia plugin

You need Noctalia 5.4 or newer and `git`.

1. Paste these lines into a terminal:

   ```sh
   noctalia msg plugins source add noctalia-viewer git https://github.com/0rz0rz0rz/Noctalia-Viewer
   noctalia msg plugins enable 0rz0rz0rz/noctalia-viewer
   ```
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Noctalia Viewer** widget in the
   tab **Widget List**. A picture icon appears in the bar.
3. Click it.

The plugin is a picture browser for the bar, not a viewer. With the app (B or C), a click opens the picture in it. Without the
app, it shows your wallpaper folder and opens pictures in your default app.

To open it with a key instead, bind this command in your compositor:

```sh
noctalia msg panel-toggle 0rz0rz0rz/noctalia-viewer:main
```

**To update**, run `noctalia msg plugins update noctalia-viewer`. Noctalia also looks for new versions by itself, unless you switched
that off.

**To remove it**, take the widget off your bar and run:

```sh
noctalia msg plugins disable 0rz0rz0rz/noctalia-viewer
noctalia msg plugins source remove noctalia-viewer
```

**Installed as `image-viewer` before?** The plugin has a new ID. Take the old widget off your bar, run the two lines above with
`image-viewer` in place of `noctalia-viewer`, and then do steps 1 and 2.

More about the plugin is in its [README](noctalia-viewer/README.md).

### B: AppImage

1. Open the [latest release](https://github.com/0rz0rz0rz/Noctalia-Viewer/releases/latest) and download the file that ends in
   `.AppImage`, under **Assets**.
2. Allow the file to run: right click it, open **Properties** and switch on **Executable** (some file managers call it
   "Allow running as a program").
3. Double click the file.

Or in a terminal, in the folder with the download:

```sh
chmod +x Noctalia-Viewer-0.2.0-x86_64.AppImage
./Noctalia-Viewer-0.2.0-x86_64.AppImage
```

To add it to the menu and to *Open with*, [install it](#install).

**To update**, download the new file and use it instead of the old one.

### C: Source code

You need `git`, Python 3.11 or newer, PySide6 and Pillow, Qt Multimedia for videos and songs, and jeepney for the media
controls. On Arch Linux and its relatives:

```sh
sudo pacman -S --needed git pyside6 python-pillow qt6-imageformats kimageformats qt6-multimedia-ffmpeg python-jeepney
git clone https://github.com/0rz0rz0rz/Noctalia-Viewer.git ~/Noctalia-Viewer
python3 ~/Noctalia-Viewer/noctalia-viewer-app/main.py
```

To add it to the menu and to *Open with*, [install it](#install).

**To update**, run `git -C ~/Noctalia-Viewer pull`.

### Install

`tools/install.sh` from the source code adds the app to the menu and to *Open with*, for your user only. It needs `git`,
but no admin password. It works for both B and C.

Get the source code, unless you have it already:

```sh
git clone https://github.com/0rz0rz0rz/Noctalia-Viewer.git ~/Noctalia-Viewer
```

Then run this line for the source code:

```sh
~/Noctalia-Viewer/tools/install.sh
```

Or this one for the AppImage, with the place where you keep it:

```sh
~/Noctalia-Viewer/tools/install.sh ~/Downloads/Noctalia-Viewer-0.2.0-x86_64.AppImage
```

Keep the folder or the AppImage where it is: the app runs from there. **After an update**, run the same line again; an
AppImage has a new name each time.

### Uninstall

```sh
~/Noctalia-Viewer/tools/install.sh --remove
```

This takes the app out of the menu again. Then delete the folder `~/Noctalia-Viewer` and the AppImage. Your options and
the list of recent pictures stay in `~/.local/share/noctalia-viewer/`; delete that folder too if you don't want to keep
them.

The plugin is separate: [remove it in Noctalia](#a-noctalia-plugin).

### Default app

Neither way changes your default apps. For types that another app opens without you having chosen it, the viewer stays out of
*Open with*, or it would take them over; `tools/install.sh` lists them. To make it the default for JPEG, for example:

```sh
xdg-mime default noctalia-viewer.desktop image/jpeg
```

## Keys

| Key | What it does |
| --- | --- |
| `Left`, `Right`, `Space`, `Backspace`, `Home`, `End` | Move through the folder |
| Wheel, `+`, `-` | Zoom |
| `0`, `1`, `Z` or middle click | Fit, 100 %, switch between them |
| `F`, `F11` or double click | Fullscreen |
| `F5` | Slideshow; a video plays to its end |
| `Space`, `M` | In a video or song: play or pause, sound on or off |
| `Shift+Left`, `Shift+Right` | In a video or song: 5 seconds back, forward |
| `S` | Shuffle the songs of the folder, or stop shuffling |
| `R` | With a song: repeat all, repeat one, don't repeat |
| `R`, `Shift+R` | Rotate right, left |
| `C` | Crop; `Enter` accepts, `Escape` cancels |
| `Ctrl+S`, `Ctrl+Shift+S` | Save, save as copy |
| `Ctrl+Z`, `Ctrl+Shift+Z` | Undo (also a deletion or a saved crop), redo |
| `Delete` | Move to the trash |
| `I`, `T` | Details, previews |
| `Ctrl+C`, `O`, `W`, `A` | Copy, show in the file manager, set as wallpaper, annotate |
| `Ctrl+O`, `Ctrl+Shift+O` | Open a file, a folder |
| `Ctrl+Q` | Close |

A right click shows all of this as a menu.

## What happens to your pictures

| You | The app |
| --- | --- |
| rotate a JPEG or TIFF | changes only its orientation mark. The picture data stays the same, bit by bit. |
| rotate or crop a PNG, BMP or lossless WebP | writes it again without any loss |
| crop a JPEG, or edit a lossy WebP | tells you that it costs a little quality, and puts the original into the trash |
| edit an animation, several pages, HEIC, AVIF, JPEG XL, RAW … | leaves the file alone and offers a copy as PNG |

Videos and songs are only played, never changed. *Delete* moves them to the trash like pictures.

Every new file is written next to the original, read back and compared before it takes its place. Date, camera, color
profile and other metadata stay. If another program changed the file in the meantime, nothing is overwritten.

## Problems

| Problem | Solution |
| --- | --- |
| A format doesn't open | From source: install `kimageformats` and `qt6-imageformats`. The AppImage opens [fewer formats](appimage/README.md#formats). |
| Videos or songs don't play | From source: install `qt6-multimedia-ffmpeg`. The AppImage can't play [AV1](appimage/README.md#formats). |
| The bar doesn't show what plays | From source: install `python-jeepney`. |
| The app does not use Noctalia's colors | See [Colors](noctalia-viewer-app/README.md#colors). |
| *Set as wallpaper* and *Annotate* are missing | They need the `noctalia` command. |
| The AppImage does not open | Start it in a terminal to see the reason. If it mentions `fuse`, install your distribution's `fuse3` package, or add `--appimage-extract-and-run` after the file name. |

## Development

| Path | Content |
| --- | --- |
| [`noctalia-viewer-app/`](noctalia-viewer-app/README.md) | The viewer |
| [`noctalia-viewer/`](noctalia-viewer/README.md) | The plugin for the bar |
| `catalog.toml` | What Noctalia reads to install the plugin by its link |
| [`appimage/`](appimage/README.md) | The AppImage build |
| [`tests/`](tests/README.md) | Tests, on generated pictures only |
| `tools/` | `install.sh`, `screenshots.py` (takes the pictures above), `icons.py` (cuts the icons out of the Tabler font), `collect_licenses.py` (license texts for the AppImage), `catalog.py` (writes `catalog.toml`) |

```sh
python3 tests/run.py                    # all tests
noctalia plugins lint noctalia-viewer      # the manifest and the scripts
appimage/build-appimage.sh              # dist/Noctalia-Viewer-<version>-x86_64.AppImage
```

The version is written once, in `noctalia-viewer/plugin.toml`; the AppImage takes it from there. Run `tools/catalog.py` after
changing it.

**Always check that everything is license compatible.** Before you add a package, library, icon, font or somebody else's
code, make sure that it fits the MIT license. [More on this](appimage/README.md#licenses)

## License

The code is under the [MIT License](LICENSE). The theme code is based on
[Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings) (MIT). The icons are
[Tabler Icons](https://tabler.io/icons) (MIT).

The AppImage also contains software by others under their own licenses, above all **Qt and PySide6 under the
LGPL 3** and **FFmpeg under the LGPL 2.1**, which plays the videos and songs.
[THIRD-PARTY.md](appimage/licenses/THIRD-PARTY.md) lists every part with its license and source code.
