#!/usr/bin/env bash
# Add Noctalia Viewer to the menu and to "Open with", for this user only:
#
#   tools/install.sh                     run it from this folder (keep the folder)
#   tools/install.sh <file.AppImage>     run this AppImage (keep the file where it is)
#   tools/install.sh --remove            take all of it away again
#
# It does not change which app opens pictures by default. An app of the user comes before those of the system, so it would
# take over every type without a chosen default. The entry leaves out the types that another app would lose that way.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
command="$HOME/.local/bin/noctalia-viewer"
entry="$data/applications/noctalia-viewer.desktop"
recipe="$root/appimage/recipe/noctalia-viewer.desktop"
icon="$data/icons/hicolor/256x256/apps/noctalia-viewer.png"

refresh() { if command -v update-desktop-database >/dev/null; then update-desktop-database -q "$(dirname "$entry")" || true; fi; }
# GTK shows a broken picture for an icon that an existing cache does not list. A cache older than its folder is ignored,
# which is enough where the tool is missing. No cache is made where there is none: it would go stale for other apps.
refresh_icons() {
    local theme="$data/icons/hicolor"
    if [ -d "$theme" ]; then touch "$theme"; fi
    if [ -f "$theme/icon-theme.cache" ] && command -v gtk-update-icon-cache >/dev/null; then
        gtk-update-icon-cache -q -f -t "$theme" || true
    fi
}

if [ -e "$command" ] && ! grep -q '^# Written by tools/install.sh' "$command"; then
    echo "$command exists and is not from this script; nothing was changed" >&2
    exit 1
fi
if [ "${1:-}" = "--remove" ]; then
    rm -f "$command" "$entry" "$icon"
    if [ -d "$(dirname "$entry")" ]; then refresh; fi
    refresh_icons
    echo "Removed $command, $entry and $icon"
    exit 0
fi
if [ $# -gt 0 ]; then
    target="$(realpath -e "$1")"
    [ -x "$target" ] || { echo "Not executable: $target" >&2; exit 1; }
    start="$(printf 'exec %q "$@"' "$target")"
    # The AppImage opens fewer formats, so its own entry lists fewer.
    unpacked="$(mktemp -d)"
    trap 'rm -rf "$unpacked"' EXIT
    (cd "$unpacked" && "$target" --appimage-extract usr/share/applications/noctalia-viewer.desktop >/dev/null)
    recipe="$unpacked/squashfs-root/usr/share/applications/noctalia-viewer.desktop"
    [ -f "$recipe" ] || { echo "Not an AppImage of Noctalia Viewer: $target" >&2; exit 1; }
else
    start="$(printf 'exec python3 %q "$@"' "$root/noctalia-viewer-app/main.py")"
fi
opens() {  # the app that opens this type by default, or nothing
    if command -v gio >/dev/null; then LC_ALL=C gio mime "$1" 2>/dev/null | sed -n '1s/.*: //p'
    elif command -v xdg-mime >/dev/null; then xdg-mime query default "$1"; fi
}
declare -A before
IFS=';' read -ra types <<<"$(sed -n 's/^MimeType=//p' "$recipe")"
for type in "${types[@]}"; do before[$type]="$(opens "$type")"; done

mkdir -p "$(dirname "$command")" "$(dirname "$entry")" "$(dirname "$icon")"
printf '#!/usr/bin/env bash\n# Written by tools/install.sh of Noctalia Viewer\n%s\n' "$start" > "$command"
chmod +x "$command"
# Quotes only where the path needs them: xdg-open takes them for a part of the name.
run="$command"
[[ "$run" =~ ^[A-Za-z0-9_./+@:,-]+$ ]] || run="\"$command\""
sed "s|^Exec=noctalia-viewer|Exec=$run|" "$recipe" > "$entry"
cp "$root/appimage/recipe/noctalia-viewer.png" "$icon"
refresh
refresh_icons
kept="" left=""
for type in "${types[@]}"; do
    if [ -n "${before[$type]}" ] && [ "$(opens "$type")" != "${before[$type]}" ]; then left+=" $type"; else kept+="$type;"; fi
done
if [ -n "$left" ]; then
    sed -i "s|^MimeType=.*|MimeType=$kept|" "$entry"
    refresh
fi
echo "Installed $command and $entry"
if [ -n "$left" ]; then
    echo "Not in \"Open with\" for these types, because it would replace the app that opens them now:$left"
    echo "To use it for one of them: xdg-mime default noctalia-viewer.desktop <type>"
fi
