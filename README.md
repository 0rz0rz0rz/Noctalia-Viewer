# Noctalia Viewer

A picture viewer that looks like a part of the [Noctalia](https://noctalia.dev) shell. A double click shows the picture at
once, the arrow keys move through the folder, and the controls hide when you don't need them.

It runs from **source** or as an **AppImage** on any Linux desktop. A small **Noctalia plugin** adds your recent pictures
to the bar.

<p align="center">
  <img src="docs/screenshots/details.png" alt="A picture with the details and the previews of its folder" width="820">
</p>

<table>
  <tr>
    <td valign="top"><img src="docs/screenshots/viewer.png" alt="Only the picture and the toolbar" width="270"></td>
    <td valign="top"><img src="docs/screenshots/crop.png" alt="Cropping" width="270"></td>
    <td valign="top"><img src="docs/screenshots/light.png" alt="The same window with a light palette" width="270"></td>
  </tr>
  <tr>
    <td align="center">Just the picture</td>
    <td align="center">Crop</td>
    <td align="center">Light palette</td>
  </tr>
</table>

- **Fast**: the next picture is ready before you ask for it. See the [measurements](app/README.md#speed).
- **Zoom** with the wheel around the pointer, drag to move, fit or 100 %, fullscreen, slideshow, animated GIF and WebP.
- **Rotate and crop**. Nothing is written until you save.
- **Careful with your photos**: see [below](#what-happens-to-your-pictures).
- **Details**: size, date taken, camera, lens and exposure.
- **Delete** to the trash, with undo.
- **Set as wallpaper**, **annotate** (both with Noctalia), copy, and show in the file manager.
- **Follows your theme and your region**: Noctalia's colors, font and corners, also while it is open.
- **Offline**: it never goes online.

## Setup

| Choose | If you |
| --- | --- |
| [**A: AppImage**](#a-appimage) | want one file to download and open, on any desktop |
| [**B: Source code**](#b-source-code) | want the fastest start and the most formats |
| [**C: Noctalia plugin**](#c-noctalia-plugin) | want your pictures in the bar, with or without the app |

### A: AppImage

1. Open the [latest release](https://github.com/0rz0rz0rz/Noctalia-Viewer/releases/latest) and download the file that ends
   in `.AppImage`, under **Assets**.
2. Allow the file to run: right click it, open **Properties** and switch on **Executable**.
3. Double click the file.

To add it to the menu and to *Open with*, use the script from the [source code](#b-source-code):

```sh
tools/install.sh ~/Downloads/Noctalia-Viewer-0.1.0-x86_64.AppImage
```

### B: Source code

You need Python 3.11 or newer with PySide6 and Pillow. On Arch Linux:

```sh
sudo pacman -S --needed git pyside6 python-pillow qt6-imageformats kimageformats
git clone https://github.com/0rz0rz0rz/Noctalia-Viewer.git ~/Noctalia-Viewer
~/Noctalia-Viewer/tools/install.sh
```

Keep the folder: the app runs from there. `tools/install.sh --remove` takes everything away again.

Neither way changes your default apps. For types that another app opens without you having chosen it, the viewer stays out of
*Open with*, or it would take them over; the script lists them. To make it the default for JPEG, for example:

```sh
xdg-mime default noctalia-viewer.desktop image/jpeg
```

### C: Noctalia plugin

You need Noctalia 5.4 or newer. Paste these lines into a terminal, then add the **Noctalia Viewer** widget in **Settings → Bar**:

```sh
noctalia msg plugins source add image-viewer git https://github.com/0rz0rz0rz/Noctalia-Viewer
noctalia msg plugins enable 0rz0rz0rz/image-viewer
```

The plugin is a picture browser for the bar, not a viewer. With the app, a click opens the picture in it. Without the app,
it shows your wallpaper folder and opens pictures in your default app. More in its [README](image-viewer/README.md).

## Keys

| Key | What it does |
| --- | --- |
| `Left`, `Right`, `Space`, `Backspace`, `Home`, `End` | Move through the folder |
| Wheel, `+`, `-` | Zoom |
| `0`, `1`, `Z` or middle click | Fit, 100 %, switch between them |
| `F`, `F11` or double click | Fullscreen |
| `F5` | Slideshow |
| `R`, `Shift+R` | Rotate right, left |
| `C` | Crop; `Enter` accepts, `Escape` cancels |
| `Ctrl+S`, `Ctrl+Shift+S` | Save, save as copy |
| `Ctrl+Z`, `Ctrl+Shift+Z` | Undo (also a deletion or a saved crop), redo |
| `Delete` | Move to the trash |
| `I`, `T` | Details, previews |
| `Ctrl+C`, `O`, `W`, `A` | Copy, show in the file manager, set as wallpaper, annotate |
| `Ctrl+O`, `Ctrl+Shift+O` | Open a picture, a folder |
| `Ctrl+Q` | Close |

A right click shows all of this as a menu.

## What happens to your pictures

| You | The app |
| --- | --- |
| rotate a JPEG or TIFF | changes only its orientation mark. The picture data stays the same, bit by bit. |
| rotate or crop a PNG, BMP or lossless WebP | writes it again without any loss |
| crop a JPEG, or edit a lossy WebP | tells you that it costs a little quality, and puts the original into the trash |
| edit an animation, several pages, HEIC, AVIF, JPEG XL, RAW … | leaves the file alone and offers a copy as PNG |

Every new file is written next to the original, read back and compared before it takes its place. Date, camera, color
profile and other metadata stay. If another program changed the file in the meantime, nothing is overwritten.

## Problems

| Problem | Solution |
| --- | --- |
| A format doesn't open | From source: install `kimageformats` and `qt6-imageformats`. The AppImage opens [fewer formats](appimage/README.md#formats). |
| The app does not use Noctalia's colors | See [Colors](app/README.md#colors). |
| *Set as wallpaper* and *Annotate* are missing | They need the `noctalia` command. |
| The AppImage does not start | Start it in a terminal and read the message. Without FUSE, run it with `--appimage-extract-and-run`. |

## Development

| Folder | Content |
| --- | --- |
| [`app/`](app/README.md) | The viewer |
| [`image-viewer/`](image-viewer/README.md), `catalog.toml` | The plugin for the bar, and the list that Noctalia reads to install it |
| [`appimage/`](appimage/README.md) | The AppImage build |
| [`tests/`](tests/README.md) | Tests, on generated pictures only |
| `tools/` | `install.sh`, `screenshots.py` (takes the pictures above), `icons.py` (cuts the icons out of the Tabler font), `collect_licenses.py` (license texts for the AppImage), `catalog.py` (writes `catalog.toml`) |

The version is written once, in `image-viewer/plugin.toml`; the AppImage takes it from there. Run `tools/catalog.py` after
changing it.

**Always check that everything is license compatible.** Before you add a package, library, icon, font or somebody else's
code, make sure that it fits the MIT license. [More on this](appimage/README.md#licenses)

## License

[MIT](LICENSE). The theme code is based on [Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings) (MIT). The icons are
[Tabler Icons](https://tabler.io/icons) (MIT).

The app uses Qt and PySide6 (LGPL-3.0) and Pillow (MIT-CMU). The AppImage contains them, with
[their licenses and source links](appimage/licenses/THIRD-PARTY.md).
