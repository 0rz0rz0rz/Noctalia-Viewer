# Tests

```sh
python3 tests/run.py          # everything, in about 10 seconds
python3 tests/test_files.py   # one part
```

| File | What it checks |
| --- | --- |
| `test_files.py` | Saving, metadata, trash and folder order: every orientation, every format, and that a failure at any step leaves the original alone |
| `test_loader.py` | Formats, color profiles, animations, and broken, empty, huge and unreadable files |
| `test_app.py` | The real window, used with keys and clicks: moving, zoom, turning, cropping, saving, deleting, undo, a folder with 5,000 pictures, theme changes |
| `test_video.py`, `test_video_window.py` | First frames, broken files, no network and no file names in the log; playing, seeking, sound, slideshow and the trash |
| `test_song.py` | Tags and covers of every format, broken songs, order, shuffle and repeat; the media controls on a D-Bus of their own |
| `test_style.py`, `test_install.py` | Round corners with every setting of Noctalia, and `tools/install.sh` in a temporary home |
| `test_plugin.py` | The plugin's panel on Luau, its texts and `noctalia plugins lint` |
| `sandbox.py` | A temporary home with generated pictures. Nothing outside it is read or written, and no window opens. |

They need PySide6 and Pillow; `luau` and `noctalia` for the plugin; Qt Multimedia and `ffmpeg` for the videos and songs; jeepney and `dbus-daemon` for the media controls.
