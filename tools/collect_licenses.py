#!/usr/bin/env python3
"""Collect the license texts of what is inside Qt, PySide6 and Python into appimage/licenses/.

    python3 tools/collect_licenses.py

Run it after changing PySide6 in requirements.lock or Python in pins.sh, and commit the result: the build only copies the
files. The texts come from the source archives of exactly the bundled Qt version, checked against Qt's checksums, and from
the official sources of Python and ICU. Downloads are kept in appimage/cache/licenses/. From Noctalia Calc (MIT).
"""

import concurrent.futures
import hashlib
import json
import os
import posixpath
import re
import sys
import tarfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "appimage", "licenses")
CACHE = os.path.join(ROOT, "appimage", "cache", "licenses")
QT_MODULES = ("qtbase", "qtimageformats", "qtsvg", "qtwayland", "qtdeclarative", "qtmultimedia")
QT = "https://download.qt.io/official_releases"
ICU_VERSION = "73"  # the number of libicuuc.so in PySide6
# Parts of Qt's sources that are not in a Linux build, or belong to Qt modules the AppImage leaves out.
RAW = "https://raw.githubusercontent.com"
NOT_SHIPPED = re.compile(r"Qt Test module|D3D12|Direct 3D|macOS\.|for macOS|for Windows|Android platform|WebAssembly|build system")
RULE = "=" * 100


def fetch(url, name=None, md5=None):
    path = os.path.join(CACHE, name or url.rsplit("/", 1)[1])
    if not os.path.exists(path):
        with urllib.request.urlopen(url, timeout=60) as reply:
            data = reply.read()
        with open(path + ".part", "wb") as out:
            out.write(data)
        os.replace(path + ".part", path)
    with open(path, "rb") as handle:
        data = handle.read()
    if md5 and hashlib.md5(data, usedforsecurity=False).hexdigest() != md5:
        os.unlink(path)
        sys.exit(f"Checksum mismatch: {url}")
    return path, data


def pinned(package):
    with open(os.path.join(ROOT, "appimage", "requirements.lock"), encoding="utf-8") as handle:
        return re.search(rf"^{package}==(\S+)", handle.read(), re.M).group(1)


def write(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as out:
        out.write(text.rstrip() + "\n")
    print(f"{name}: {len(text) // 1024} KiB")


def grouped(title, entries):
    """`entries` are (heading, license text) pairs; components with the same text share it."""
    texts = {}
    for heading, text in entries:
        texts.setdefault(re.sub(r"\s+", " ", text).strip(), (text.strip("\n"), []))[1].append(heading)
    parts = [title]
    for text, headings in texts.values():
        parts.append(RULE + "\n" + "\n".join(headings) + "\n" + RULE + "\n\n" + text + "\n")
    return "\n".join(parts)


def attributions(archive):
    """Third-party components that a Qt source archive declares in its qt_attribution.json files."""
    entries = []
    with tarfile.open(archive) as tar:
        files = {member.name: member for member in tar.getmembers() if member.isfile()}
        top = next(iter(files)).split("/", 1)[0]

        def read(name):
            return tar.extractfile(files[name]).read().decode("utf-8", "replace") if name in files else None

        for name in sorted(files):
            if not name.endswith("/qt_attribution.json"):
                continue
            found = json.loads(read(name), strict=False)
            for item in found if isinstance(found, list) else [found]:
                if "libs" not in item.get("QtParts", ["libs"]) or NOT_SHIPPED.search(item.get("QtUsage", "")):
                    continue
                listed = item.get("LicenseFiles") or item.get("LicenseFile") or []
                paths = [posixpath.normpath(posixpath.join(posixpath.dirname(name), file))
                         for file in ([listed] if isinstance(listed, str) else listed)]
                ids = re.findall(r"[A-Za-z][\w.+-]+", re.sub(r"\b(AND|OR|WITH)\b", " ", item.get("LicenseId", "")))
                if not paths:
                    paths = [next((path for path in (f"{posixpath.dirname(name)}/LICENSE.{one}.txt", f"{top}/LICENSES/{one}.txt")
                                   if path in files), one) for one in ids]
                texts = [read(path) for path in paths]
                if None in texts or not texts:
                    if "Public-Domain" not in item.get("LicenseId", "") and "blessing" not in ids:
                        sys.exit(f"No license text for {item['Name']} in {name}: {paths}")
                    texts = ["Public domain."]
                copyrights = item.get("Copyright", "")
                heading = f"{item['Name']} {item.get('Version', '')}".strip() + f"  [{item.get('LicenseId') or item.get('License')}]"
                note = copyrights if isinstance(copyrights, str) else "\n".join(copyrights)
                heading += "".join(f"\n    {line.strip()}" for line in note.splitlines() if line.strip())
                entries.append((heading, "\n\n".join(texts)))
    return entries


def main():
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    version = pinned("PySide6-Essentials")
    base = f"{QT}/qt/{version.rsplit('.', 1)[0]}/{version}/submodules"
    sums = dict(reversed(line.split()) for line in
                fetch(f"{base}/md5sums.txt", f"md5sums-{version}.txt")[1].decode().splitlines() if line.strip())
    names = [f"{module}-everywhere-src-{version}.tar.xz" for module in QT_MODULES]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        archives = [path for path, _ in pool.map(lambda name: fetch(f"{base}/{name}", md5=sums[name]), names)]
    pyside = f"pyside-setup-everywhere-src-{version}.tar.xz"
    archives.append(fetch(f"{QT}/QtForPython/pyside6/PySide6-{version}-src/{pyside}")[0])
    with concurrent.futures.ProcessPoolExecutor(4) as pool:
        entries = [entry for found in pool.map(attributions, archives) for entry in found]
    write("qt-third-party.txt", grouped(f"Third-party components inside Qt {version} and PySide6 {version}\n", entries))

    with open(os.path.join(ROOT, "appimage", "pins.sh"), encoding="utf-8") as handle:
        python = re.search(r"python(3\.\d+\.\d+)-cp", handle.read()).group(1)
    write("python.txt", fetch(f"{RAW}/python/cpython/v{python}/Doc/license.rst", f"python-{python}.rst")[1].decode())
    write("icu.txt", fetch(f"{RAW}/unicode-org/icu/release-{ICU_VERSION}-2/icu4c/LICENSE", f"icu-{ICU_VERSION}.txt")[1].decode())


if __name__ == "__main__":
    main()
