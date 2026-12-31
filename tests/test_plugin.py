"""The plugin's scripts on Luau, with a small stand-in for Noctalia. Needs `luau`; `noctalia plugins lint` runs if it is there."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "noctalia-viewer"
NOCTALIA = r"""
local ran, shown, toggled, settings = {}, nil, 0, 0
local files, folder, config = {}, "~/Walls", "noctalia-viewer"
local listing = { "10.jpg", "2.png", "notes.txt", ".hidden.jpg", "B1.JPG", "no-extension" }
local recent = { pictures = { { path = "/p/a.jpg", preview = "/c/a.jpg" }, { path = "/p/gone.jpg", preview = "/c/gone.jpg" }, 5, { path = 1 } } }
for _, path in ipairs({ "/p/a.jpg", "/c/a.jpg", "/c/gone.jpg", "/opt/Viewer.AppImage" }) do files[path] = true end
noctalia = {
  getenv = function() return nil end,
  expandPath = function(path) return (string.gsub(path, "^~", "/home/me")) end,
  readFile = function(path) return path == "/home/me/.local/share/noctalia-viewer/recent.json" and "json" or nil end,
  json = { decode = function() return recent end },
  fileExists = function(path) return files[path] == true end,
  commandExists = function(name) return name == "noctalia-viewer" end,
  wallpaperDirectory = function() return folder end,
  listDir = function(path) return path == "/home/me/Walls" and listing or nil end,
  getConfig = function() return config end,
  getSetting = function() return 1.5 end,
  runAsync = function(arguments) table.insert(ran, table.concat(arguments, "|")) end,
  togglePanel = function() toggled = toggled + 1 end,
  openSettings = function() settings = settings + 1 end,
  tr = function(key, values) return key .. (values and ":" .. values.page .. "/" .. values.pages or "") end,
}
ui = setmetatable({}, { __index = function(_, kind) return function(props, children) return { kind = kind, props = props, children = children } end end })
panel = { render = function(tree) shown = tree end }
local function find(key, node)
  node = node or shown
  if node.props.key == key then return node end
  for _, child in ipairs(node.children or {}) do
    local hit = find(key, child)
    if hit then return hit end
  end
  return nil
end
"""
CHECKS = r"""
local names = {}
for _, entry in ipairs(pictures.wallpapers()) do table.insert(names, string.match(entry.path, "[^/]+$")) end
assert(table.concat(names, " ") == "2.png 10.jpg B1.JPG", table.concat(names, " "))
assert(#pictures.recent() == 1 and pictures.recent()[1].path == "/p/a.jpg")

onOpen()
assert(find("tab:recent").props.variant == "primary" and find("picture:/p/a.jpg").props.path == "/c/a.jpg")
assert(find("missing") == nil and find("picture:/p/a.jpg").props.radius == 12)
find("picture:/p/a.jpg").props.onClick()
assert(ran[1] == "setsid|-f|noctalia-viewer|/p/a.jpg" and toggled == 1)
find("settings").props.onClick()
assert(settings == 1)
find("tab:wallpapers").props.onClick()
assert(find("picture:/home/me/Walls/2.png") and find("pages") == nil)

for n = 100, 130 do table.insert(listing, n .. ".jpg") end
onOpen()
assert(find("pages").children[2].props.text == "panel.page:1/3" and find("previous").props.enabled == false)
find("next").props.onClick()
find("next").props.onClick()
assert(find("next").props.enabled == false and find("picture:/home/me/Walls/B1.JPG"))

recent, folder, config = {}, "", "/opt/Viewer.AppImage"
onOpen()
assert(find("empty").children[1].props.text == "panel.no_folder" and find("missing") == nil)
config = "/opt/Gone.AppImage"
onOpen()
assert(find("missing") and find("open").props.enabled == false)
pictures.open("/p/a.jpg")
assert(ran[#ran] == "setsid|-f|xdg-open|/p/a.jpg")
local count = #ran
pictures.open()
assert(#ran == count)
print("ok")
"""


@unittest.skipUnless(shutil.which("luau"), "luau is not installed")
class PluginTests(unittest.TestCase):
    def test_panel(self):
        library = (PLUGIN / "lib" / "pictures.luau").read_text()
        panel = (PLUGIN / "panel.luau").read_text().replace('local pictures = require("./lib/pictures.luau")', "")
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "test.luau")
            script.write_text(f"{NOCTALIA}\nlocal pictures = (function()\n{library}\nend)()\n{panel}\n{CHECKS}")
            result = subprocess.run(["luau", str(script)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "ok"), result.stdout + result.stderr)


class ManifestTests(unittest.TestCase):
    def test_every_text_exists(self):
        texts = json.loads((PLUGIN / "translations" / "en.json").read_text())
        for source in (PLUGIN / "panel.luau", PLUGIN / "bar.luau", PLUGIN / "plugin.toml"):
            for key in re.findall(r'"((?:panel|bar|settings)\.[a-z_.]+)"', source.read_text()):
                if key.endswith(".luau"):
                    continue
                node = texts
                for part in key.rstrip(".").split("."):
                    node = node[part]

    def test_the_catalog_matches(self):
        sys.path.insert(0, str(PLUGIN.parent / "tools"))
        import catalog
        self.assertEqual(catalog.CATALOG.read_text(encoding="utf-8"), catalog.render(), "run tools/catalog.py")

    @unittest.skipUnless(shutil.which("noctalia"), "noctalia is not installed")
    def test_lint(self):
        result = subprocess.run(["noctalia", "plugins", "lint", str(PLUGIN)], capture_output=True, text=True)
        self.assertIn("0 errors, 0 warnings", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
