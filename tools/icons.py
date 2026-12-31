#!/usr/bin/env python3
"""Cut the icons the app uses out of the Tabler Icons font: tools/icons.py <tabler-icons.ttf> <tabler-map.json>

The whole font has 2.4 MB and would be read on every start. Needs fonttools. Writes noctalia-viewer-app/fonts/icons.ttf and noctalia-viewer-app/icons.py.
"""

import json
import subprocess
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FAMILY = "Noctalia Viewer Icons"
NAMES = """alert-triangle arrow-back-up arrow-forward-up arrows-maximize arrows-minimize check chevron-left chevron-right
copy crop device-floppy folder folder-open info-circle layout-bottombar minus pencil photo photo-off player-pause player-play plus
rotate-clockwise-2 rotate-2 trash wallpaper x zoom-in zoom-out dots loader-2 aspect-ratio slideshow volume volume-off
music arrows-shuffle repeat repeat-once""".split()

if __name__ == "__main__":
    font, names = sys.argv[1], json.loads(Path(sys.argv[2]).read_text())
    codes = {name: names[name] for name in sorted(NAMES)}
    path = ROOT / "noctalia-viewer-app" / "fonts" / "icons.ttf"
    subprocess.run(["pyftsubset", font, "--unicodes=" + ",".join(f"U+{code:X}" for code in codes.values()),
                    f"--output-file={path}"], check=True)
    cut = TTFont(path)  # a name of its own: Noctalia installs the whole font under the old one
    for record in cut["name"].names:
        if record.nameID in (1, 3, 4, 6, 16):
            record.string = FAMILY.replace(" ", "") if record.nameID == 6 else FAMILY
    cut.save(path)
    lines = "".join(f'    "{name}": "\\u{code:04x}",\n' for name, code in codes.items())
    (ROOT / "noctalia-viewer-app" / "icons.py").write_text(f'"""Written by tools/icons.py."""\n\nICONS = {{\n{lines}}}\n')
