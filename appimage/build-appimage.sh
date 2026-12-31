#!/usr/bin/env bash
# Build the Noctalia Viewer AppImage into ./dist (run from anywhere).
#
#   appimage/build-appimage.sh
#
# Needs network access. Every download (python-appimage, the Python base image,
# appimagetool, the runtime and the wheels from requirements.txt with their dependencies) is
# checked against appimage/pins.sh and the *.lock files first (fetch-pinned.sh;
# downloads are cached under appimage/cache/); the AppImage's pip then installs
# only from those verified wheels.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$here")"
dist="$root/dist"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# One version for the plugin, the AppImage and the release tag.
version="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$root/noctalia-viewer/plugin.toml" | head -n 1)"
[ -n "$version" ] || { echo "No version in plugin.toml" >&2; exit 1; }
arch="$(uname -m)"

"$here/fetch-pinned.sh" "$work" "$arch"

# Stage a clean copy: noctalia-viewer/ inside the AppImage is noctalia-viewer-app/ plus the icon.
mkdir -p "$work/recipe" "$work/extra"
cp "$here"/recipe/* "$work/recipe/"
cp "$here/requirements.txt" "$work/recipe/requirements.txt"
stage="$work/extra/noctalia-viewer"
cp -R "$root/noctalia-viewer-app" "$stage"
cp "$here/recipe/noctalia-viewer.png" "$stage/"
# "Open with" should not offer what only the system's image plugins can read.
sed -i -E '/^MimeType=/s#image/(heic|heif|jxl|x-xcf|x-exr|vnd\.radiance|x-adobe-dng|x-(canon|nikon|sony|olympus|panasonic|fuji|pentax)-[a-z0-9]+);##g' \
    "$work/recipe/noctalia-viewer.desktop"
rm -f "$stage/README.md"
find "$work/extra" -name __pycache__ -type d -prune -exec rm -rf {} +

# --no-packaging leaves an AppDir; appimagetool is run here because
# python-appimage mishandles output names derived from a desktop entry name
# containing spaces. PIP_NO_INDEX: the base image's pip installs the
# requirements from the verified wheels only, never PyPI.
(
    cd "$work"
    PIP_NO_INDEX=1 PIP_FIND_LINKS="$work/wheels" PIP_DISABLE_PIP_VERSION_CHECK=1 \
        "$work/venv/bin/python-appimage" build app --no-packaging \
        -b "$(echo "$work"/base/python*.AppImage)" -n noctalia-viewer \
        "$work/recipe" \
        -x "$work/extra/noctalia-viewer"
)

appdir="$(find "$work" -maxdepth 1 -mindepth 1 -type d -name '*-'"$arch" | head -n 1)"
[ -n "$appdir" ] || { echo "AppDir was not produced" >&2; exit 1; }
chmod -R a+rX "$appdir"

# The app uses six Qt modules and a few plugins. Everything that none of them needs goes.
pyside="$(find "$appdir" -type d -name PySide6 -path '*site-packages*' | head -n 1)"
[ -n "$pyside" ] || { echo "PySide6 not found in AppDir" >&2; exit 1; }
command -v readelf >/dev/null || { echo "readelf (binutils) is required" >&2; exit 1; }
python3 -I "$here/prune-qt.py" "$pyside"

# python-appimage ships pip/build tooling, Tk, the stdlib test suite and a folder
# of C libraries, some of them GPL (readline, gdbm). The app needs none of them.
stdlib="$(find "$appdir/opt" -maxdepth 3 -type d -name 'python3.*' -path '*/lib/*' | head -n 1)"
[ -n "$stdlib" ] || { echo "Python stdlib not found in AppDir" >&2; exit 1; }
find "$stdlib" -maxdepth 1 \( -name test -o -name tkinter -o -name idlelib -o -name turtledemo \
    -o -name lib2to3 -o -name ensurepip -o -name 'config-*' \) -exec rm -rf {} +
for module in "$stdlib"/lib-dynload/*.so; do
    for library in $(readelf -d "$module" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p'); do
        if [ -e "$appdir/usr/lib/$library" ]; then rm -f "$module"; break; fi
    done
done
rm -rf "$appdir/usr/lib" "$appdir/usr/share/tcltk" "$stdlib"/lib-dynload/{_test,_ctypes_test,_xx,xx}*
for name in pip build pyproject_hooks certifi packaging; do
    rm -rf "${stdlib:?}/site-packages/$name" "${stdlib:?}/site-packages/$name"-*.dist-info
done
find "$appdir/usr/bin" "$stdlib/../../bin" -mindepth 1 ! -name 'python*' -delete

# Everything inside must work together with the MIT license. These packages were
# checked; a new one stops the build until it is, too.
for info in "$stdlib"/site-packages/*.dist-info; do
    case "$(basename "$info")" in
        pillow-*|jeepney-*|pyside6_essentials-*|pyside6_addons-*|shiboken6-*) ;;
        *) echo "Check the license first: $(basename "$info")" >&2; exit 1 ;;
    esac
done
gpl="$(find "$appdir" | grep -iE '(readline|gdbm|heif|x265|pillow_jxl)[^/]*\.so' || true)"
[ -z "$gpl" ] || { echo "GPL library in the AppImage: $gpl" >&2; exit 1; }

# FFmpeg is LGPL only when it was built without its GPL parts. It says so itself.
for library in "$pyside"/Qt/lib/lib{av,sw}*.so*; do
    if ! grep -aqE 'lib[a-z]+ license: LGPL version 2.1 or later' "$library" || grep -aqE -e '--enable-(gpl|nonfree|version3)' "$library"; then
        echo "Not an LGPL build of FFmpeg: $library" >&2; exit 1
    fi
done

licenses="$appdir/usr/share/licenses/noctalia-viewer"
mkdir -p "$licenses"
cp -R "$here"/licenses/. "$licenses/"
cp "$root/LICENSE" "$licenses/LICENSE"
cp "$root/noctalia-viewer-app/fonts/LICENSE-tabler-icons.txt" "$licenses/tabler-icons.txt"
cp "$stdlib"/site-packages/pillow-*.dist-info/licenses/LICENSE "$licenses/pillow.txt"
cp "$stdlib"/site-packages/jeepney-*.dist-info/licenses/LICENSE "$licenses/jeepney.txt"
# The versions in the notice and the collected texts must be the ones inside.
qt="$(sed -n 's/^PySide6-Essentials==//p' "$here/requirements.txt")"
grep -qF "inside Qt $qt and PySide6 $qt" "$licenses/qt-third-party.txt" && compgen -G "$pyside/Qt/lib/libicuuc.so.73*" >/dev/null \
    || { echo "Run tools/collect_licenses.py for Qt $qt, and check ICU_VERSION there" >&2; exit 1; }
for version_of in "Qt | $qt" "PySide6 and Shiboken6 | $qt" \
    "Pillow and the libraries in it | $(sed -n 's/^pillow==//p' "$here/requirements.txt")" \
    "jeepney | $(sed -n 's/^jeepney==//p' "$here/requirements.txt")" \
    "FFmpeg, as built by Qt | $(grep -aoE 'FFmpeg version [0-9.]+' "$pyside"/Qt/lib/libavutil.so.* | head -n 1 | sed 's/.* //')" \
    "Python | $(basename "$work"/base/python*.AppImage | sed 's/^python\([0-9.]*\)-.*/\1/')" \
    "AppImage runtime | $(sed -n "s#^RUNTIME_URL_$arch=.*/download/\([^/]*\)/.*#\1#p" "$here/pins.sh")"; do
    grep -qF "| $version_of |" "$licenses/THIRD-PARTY.md" \
        || { echo "licenses/THIRD-PARTY.md does not say: $version_of" >&2; exit 1; }
done

# Compile all Python files once. The AppImage is read-only, so Python would compile the ones without a .pyc again at every
# start. "unchecked-hash": don't compare them with the source dates.
find "$appdir" -name __pycache__ -type d -prune -exec rm -rf {} +
"$(find "$appdir/opt" -path '*/bin/python3.*' -type f | head -n 1)" -I -m compileall -q -j 0 \
    --invalidation-mode unchecked-hash -s "$appdir" \
    "$appdir/noctalia-viewer" "$stdlib" \
    || { echo "Compiling the Python files failed" >&2; exit 1; }

chmod -R a+rX "$appdir"
# The verified appimagetool, extracted so packaging needs no FUSE.
(cd "$work" && ./appimagetool.AppImage --appimage-extract >/dev/null && mv squashfs-root appimagetool)
appimagetool="$work/appimagetool/AppRun"

mkdir -p "$dist"
output="$dist/Noctalia-Viewer-$version-$arch.AppImage"
# zstd 22 costs no start time; block size does (FUSE decompresses whole blocks
# on every launch). 256K blocks measured best for this kind of app.
ARCH="$arch" "$appimagetool" --no-appstream --runtime-file "$work/runtime" --comp zstd \
    --mksquashfs-opt -Xcompression-level --mksquashfs-opt 22 \
    --mksquashfs-opt -b --mksquashfs-opt 256K "$appdir" "$output"
chmod +x "$output"
echo "Built $output"
