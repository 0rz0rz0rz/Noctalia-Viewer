# Noctalia Viewer

A bar icon that opens a panel with your recent pictures and the wallpaper folder. A click opens a picture in the
[Noctalia Viewer](../README.md) app.

![The panel with the wallpaper folder](screenshots/panel.png)

## Plugin

| | |
| --- | --- |
| ID | `0rz0rz0rz/image-viewer` |
| Entries | `bar` (bar widget), `main` (panel) |
| Version | 0.1.0 |
| Needs | Noctalia 5.4 or newer (plugin API 43), `setsid` (util-linux), `xdg-open` |
| Best with | the Noctalia Viewer app |

## Setup

1. Paste these lines into a terminal:

   ```sh
   noctalia msg plugins source add image-viewer git https://github.com/0rz0rz0rz/Noctalia-Viewer
   noctalia msg plugins enable 0rz0rz0rz/image-viewer
   ```
2. Add the **Noctalia Viewer** widget in **Settings → Bar**.
3. Install the [app](../README.md#setup). If you use the AppImage without `tools/install.sh`, enter its full path in the
   plugin's settings.

### Without the app

The plugin also works alone. It is not a viewer then: it shows your wallpaper folder, and a click opens the picture in your
default app. *Recent* stays empty, because the app writes that list.

## Usage

A click opens the panel, a right click opens the app. Or bind a key in your compositor to:

```sh
noctalia msg panel-toggle 0rz0rz0rz/image-viewer:main
```

## Settings

| Setting | Default | What it does |
| --- | --- | --- |
| `command` | `noctalia-viewer` | Starts the app: a name in `PATH`, or the full path of the AppImage |

## Notes

- *Recent* shows what you opened in the app. It is empty while **Remember recent pictures** is off there.
- *Wallpapers* shows the folder set in Noctalia, without its subfolders.
- It works offline and changes no files.
