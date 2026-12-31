"""tools/install.sh in a temporary home."""

import os
import re
import shutil
import subprocess
import unittest

import sandbox
from sandbox import ROOT


class InstallTests(unittest.TestCase):
    def install(self, home, *arguments):
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "XDG_DATA_HOME": str(home / "data"), "XDG_CONFIG_HOME": str(home / "config"),
               "XDG_DATA_DIRS": str(home / "none"), "XDG_CONFIG_DIRS": str(home / "none")}
        subprocess.run([ROOT / "tools/install.sh", *arguments], env=env, check=True, capture_output=True)
        return home / "data/applications/noctalia-viewer.desktop"

    def test_the_command_has_quotes_only_when_it_needs_them(self):
        """xdg-open looks for a program with the quotes in its name."""
        for name, wanted in (("plain", "Exec={}/.local/bin/noctalia-viewer %f"), ("with space", 'Exec="{}/.local/bin/noctalia-viewer" %f')):
            with self.subTest(name):
                home = sandbox.folder(name)
                entry = self.install(home)
                self.assertEqual(re.search("^Exec=.*$", entry.read_text(), re.M)[0], wanted.format(home))
                self.assertTrue(os.access(home / ".local/bin/noctalia-viewer", os.X_OK))
                self.install(home, "--remove")
                self.assertEqual([path for path in home.rglob("*noctalia-viewer*")], [])

    def test_a_command_from_elsewhere_is_left_alone(self):
        home = sandbox.folder("elsewhere")
        command = home / ".local/bin/noctalia-viewer"
        command.parent.mkdir(parents=True)
        command.write_text("mine")
        for arguments in ((), ("--remove",)):
            with self.assertRaises(subprocess.CalledProcessError):
                self.install(home, *arguments)
            self.assertEqual(command.read_text(), "mine")
            self.assertFalse((home / "data").exists())

    @unittest.skipUnless(shutil.which("gtk-update-icon-cache"), "needs gtk-update-icon-cache")
    def test_an_icon_cache_is_kept_up_to_date(self):
        """GTK shows a broken picture for an icon that the cache does not list."""
        home = sandbox.folder("icons")
        theme = home / "data/icons/hicolor"
        cache = theme / "icon-theme.cache"
        self.install(home)
        self.assertFalse(cache.exists(), "a cache was made where there was none")
        self.install(home, "--remove")
        # The tool writes no cache for a theme without icons.
        shutil.copy(ROOT / "appimage/recipe/noctalia-viewer.png", theme / "256x256/apps/another-app.png")
        subprocess.run(["gtk-update-icon-cache", "-q", "-f", "-t", theme], check=True)
        self.assertNotIn(b"noctalia-viewer", cache.read_bytes())
        self.install(home)
        self.assertIn(b"noctalia-viewer", cache.read_bytes())
        self.install(home, "--remove")
        self.assertNotIn(b"noctalia-viewer", cache.read_bytes())
        self.assertIn(b"another-app", cache.read_bytes())


if __name__ == "__main__":
    sandbox.run()
