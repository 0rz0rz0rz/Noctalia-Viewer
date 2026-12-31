# The app

<img src="../docs/screenshots/viewer.png" alt="The viewer" width="520">

```sh
python3 noctalia-viewer-app/main.py [picture, video, song or folder]
python3 noctalia-viewer-app/main.py --selftest      # checks itself without a window, lists the formats and saves a picture
```

Only one window opens. Starting the app again shows the new picture in it, after asking about unsaved changes.

## Speed

Measured on 2026-12-31 (Ryzen 7 5800X3D, Umbriel, 1920 × 1200) from starting the program until the picture was on the
screen, and from pressing `Right` until the next one was. Median of three runs, with the files already in the disk cache.

| | First picture, 12 MP | 50 MP | Next picture | Memory, 12 MP | 50 MP |
| --- | --- | --- | --- | --- | --- |
| **Noctalia Viewer** | 214 ms | 340 ms | 7 ms | 234 MB | 610 MB |
| **Noctalia Viewer**, AppImage | 388 ms | 516 ms | 7 ms | 246 MB | 635 MB |
| Gwenview 26.12 | 341 ms | 572 ms | 318 to 359 ms | 269 MB | 804 MB |

### Why Qt and not WebEngine

Noctalia Calc draws its interface in Qt WebEngine. Two small prototypes decided against that here:

| Prototype | First picture, 12 MP | 50 MP | Next picture | Memory, 12 MP | 50 MP |
| --- | --- | --- | --- | --- | --- |
| Qt widgets | 154 ms | 328 ms | 9 to 14 ms | 176 MB | 613 MB |
| Qt WebEngine | 887 ms | 1258 ms | 41 to 63 ms | 451 MB | 774 MB |

WebEngine also can't read HEIC, TIFF, PSD or RAW. So the app uses plain Qt widgets, and shares only the theme code with
Noctalia Calc.

## How it works

| File | Job |
| --- | --- |
| `main.py`, `instance.py` | Command line, single window |
| `window.py` | The window: moving, saving, trash, menu |
| `canvas.py` | Draws the picture: zoom, pan, crop frame |
| `controls.py`, `filmstrip.py`, `style.py` | Buttons, cards, questions, previews, and Noctalia's look |
| `loader.py`, `animation.py` | Decode in the background |
| `player.py`, `tags.py` | Play videos and songs with Qt Multimedia; titles and covers from OGG and Opus files |
| `mpris.py` | The media controls in the bar, and the media keys |
| `save.py`, `metadata.py`, `trash.py` | Everything that touches a picture file |
| `folder.py`, `recent.py`, `strings.py` | Folder lists, recent pictures, texts and number formats |
| `host/` | Colors, font and corners |
| `selftest.py`, `driver.py`, `samples/` | The self-test |

- A JPEG is first read at screen size, which saves memory. The full picture follows right after it. The next two pictures
  and the previous one are kept ready at screen size.
- A picture may take at most 2 GB, or half of the free memory. Larger ones show a message before anything is read.
- Pictures with a color profile are converted to sRGB. The result was checked against LittleCMS. Gwenview 26.12 shows
  such pictures more saturated here; its values fit a profile that is applied twice.
- Qt Multimedia is loaded with the first video, so pictures open as fast as without it. On the same computer as above,
  1080p and 4K videos (H.264) played with their full 60 frames per second.
- Videos are decoded by the processor. To try the graphics card, start the app with
  `QT_FFMPEG_DECODING_HW_DEVICE_TYPES=vaapi` (Intel, AMD) or `cuda` (NVIDIA).
- A video or song can't make the app go online: FFmpeg may only read files.
- Songs and pictures of a folder don't mix: the arrow keys stay with the kind that you opened. A folder shows its songs only
  if it has no pictures or videos. The music ends with the last song, unless it repeats, and when the window closes.
- A song without a cover of its own shows `cover`, `folder`, `front` or `album` (JPEG, PNG or WebP) from its folder.
- The media controls (MPRIS) are there while a video or song is open. They get the cover as a file in `$XDG_RUNTIME_DIR`,
  readable only for you, which is deleted afterwards.

## Files

| Path | Content |
| --- | --- |
| `~/.local/share/noctalia-viewer/state.json` | Which cards are open, the slideshow speed, the volume, shuffle, repeat |
| `~/.local/share/noctalia-viewer/recent.json`, `recent/` | The last 24 opened pictures and videos, never songs, with small previews, for the plugin |

Only you can read them. Switch off **⋯ → Remember recent files** and the list and its previews are deleted.

## Colors

The app takes the first of these that exists, and follows changes while it is open:

1. `~/.config/noctalia-viewer/noctalia-palette.conf`, written by a Noctalia user template
2. `~/.config/umbriel-settings/noctalia-palette.conf`, the same file of
   [Umbriel-Settings](https://github.com/0rz0rz0rz/Umbriel-Settings)
3. The color scheme chosen in qt6ct, which Noctalia can write
4. The colors of your desktop

For exact colors without Umbriel-Settings, save this as `~/.config/noctalia/templates/noctalia-viewer-palette.conf`:

```
<* for name, value in colors *>
{{ name }}={{ value.default.hex }}
<* endfor *>
```

and register it in Noctalia's configuration:

```toml
[theme.templates.user.noctalia_viewer]
input_path = "$XDG_CONFIG_HOME/noctalia/templates/noctalia-viewer-palette.conf"
output_path = "$XDG_CONFIG_HOME/noctalia-viewer/noctalia-palette.conf"
```

The font and the corner radius come from Noctalia's `[shell]` settings.
