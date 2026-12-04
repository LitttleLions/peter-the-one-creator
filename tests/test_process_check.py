from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from lib.dashboard_jobs import process_running  # noqa: E402


class ProcessRunningTests(unittest.TestCase):
    def test_eigener_prozess_laeuft(self) -> None:
        self.assertTrue(process_running(os.getpid()))

    def test_ungueltige_und_beendete_prozesse(self) -> None:
        self.assertFalse(process_running(0))
        self.assertFalse(process_running(-5))
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(process_running(child.pid))


if __name__ == "__main__":
    unittest.main()
