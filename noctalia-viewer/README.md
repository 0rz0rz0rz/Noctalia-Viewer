# Noctalia Viewer

A bar icon that opens a panel with your recent pictures and the wallpaper folder. A click opens a picture in the
[Noctalia Viewer](https://github.com/0rz0rz0rz/Noctalia-Viewer) app.

![The panel with the wallpaper folder](screenshots/panel.png)

## Plugin

| Field | Value |
| --- | --- |
| ID | `0rz0rz0rz/noctalia-viewer` |
| Entries | Bar widget: `bar`; panel: `main` |
| Version | `0.1.0` |
| Needs Noctalia | `5.4.0` or newer (plugin API 43) |

## Requirements

- `setsid` (util-linux) and `xdg-open` (xdg-utils) open the pictures.
- Recommended: the [Noctalia Viewer](https://github.com/0rz0rz0rz/Noctalia-Viewer#setup) app.

## Setup

1. Install the plugin: [how](https://github.com/0rz0rz0rz/Noctalia-Viewer#a-noctalia-plugin). If it is already in
   Noctalia's list, enable it in the settings under **Plugins**.
2. Open Noctalia's settings, click your bar (for example **Bar: default**) and add the **Noctalia Viewer** widget
   (`bar`) in the tab **Widget List**. A picture icon appears in the bar.
3. Install the [app](https://github.com/0rz0rz0rz/Noctalia-Viewer#setup). If you use the AppImage without
   `tools/install.sh`, enter its full path in the plugin's settings.

### Without the app

The plugin also works alone. It is not a viewer then: it shows your wallpaper folder, and a click opens the picture in your
default app. *Recent* stays empty, because the app writes that list.

## Usage

On the icon in the bar:

- **Click** opens or closes the panel.
- **Right click** opens the app.

The panel also opens from a terminal or a keybind:

```sh
noctalia msg panel-toggle 0rz0rz0rz/noctalia-viewer:main
```

## Settings

The gear in the panel opens them.

| Setting | Type | Default | Description |
| --- | --- | --- | --- |
| `command` | `string` | `noctalia-viewer` | Starts the app: a name in `PATH`, or the full path of the AppImage |

## Problems

| Problem | Solution |
| --- | --- |
| Pictures open in another app | The plugin does not find Noctalia Viewer. Install it, or enter its command in the settings. |
| *Recent* is empty | Switch on **⋯ → Remember recent pictures** in the app. |

## Notes

- *Recent* shows what you opened in the app.
- *Wallpapers* shows the folder set in Noctalia, without its subfolders.
- It works offline and changes no files.
- The code is under the MIT License, see `LICENSE`.
