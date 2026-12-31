# Noctalia Viewer

A bar icon that opens a panel with your recent pictures and the wallpaper folder. A click opens a picture in the
[Noctalia Viewer](../../README.md) app.

![The panel with the wallpaper folder](screenshots/panel.png)

## Plugin

| | |
| --- | --- |
| ID | `0rz0rz0rz/image-viewer` |
| Entries | `bar` (bar widget), `main` (panel) |
| Version | 0.1.0 |
| Needs | Noctalia 5.4 or newer (plugin API 43), the Noctalia Viewer app, `setsid` (util-linux) |

## Setup

1. Install the app with [`tools/install.sh`](../../README.md#setup).
2. Add the plugin's folder, here in `~/Noctalia-Viewer`. Its path must not contain spaces:

   ```sh
   noctalia msg plugins source add image-viewer path ~/Noctalia-Viewer/noctalia-plugin
   noctalia msg plugins enable 0rz0rz0rz/image-viewer
   ```
3. Add the **Noctalia Viewer** widget in **Settings → Bar**.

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
