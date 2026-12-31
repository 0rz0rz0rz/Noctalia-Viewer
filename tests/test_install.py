"""tools/install.sh in a temporary home."""

import os
import re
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


if __name__ == "__main__":
    sandbox.run()
