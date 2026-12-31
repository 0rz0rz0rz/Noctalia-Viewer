#!/usr/bin/env python3
"""Run all tests at the same time, each file in a process of its own: python3 tests/run.py"""

import subprocess
import sys
from pathlib import Path

files = sorted(Path(__file__).parent.glob("test_*.py"))
running = [(file, subprocess.Popen([sys.executable, str(file)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
           for file in files]
failed = False
for file, process in running:
    output = process.communicate()[0]
    failed = failed or process.returncode != 0
    print(f"== {file.name}: {'ok' if process.returncode == 0 else 'FAILED'}\n{output}")
sys.exit(1 if failed else 0)
