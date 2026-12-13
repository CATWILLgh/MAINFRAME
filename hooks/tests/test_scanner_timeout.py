"""Timeouts must reclaim the scanner tree before a recovery gets its slot."""
import fcntl
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

from test_code_quality import QUALITY as q


class ScannerTimeoutTests(unittest.TestCase):
    def test_timeout_releases_descendant_and_preserves_caller_group(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            launcher = root / "semgrep"
            ready = root / "ready"
            lease = root / "lease"
            # A bounded helper models a CLI waiting on a separate analyzer.
            helper = """import fcntl, os, sys, time
with open(sys.argv[1], "w") as hold:
    fcntl.flock(hold, fcntl.LOCK_EX)
    with open(sys.argv[2], "w") as marker:
        marker.write(str(os.getpgrp()))
    time.sleep(2)
"""
            command = shlex.join([sys.executable, "-I", "-B", "-c", helper, str(lease), str(ready)])
            for native in (True, False):
                # Also cover a wrapper which exits while the core still owns stderr.
                action = "wait" if native else "exit 0"
                launcher.write_text(f"#!/bin/sh\n{command} &\n{action}\n")
                launcher.chmod(0o700)
                ready.unlink(missing_ok=True)
                token = q._SCAN_DEADLINE.set(time.monotonic() + 0.6)
                try:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        q._semgrep_report(str(launcher), ["let a = 0"], ".ts", {}, native=native)
                finally:
                    q._SCAN_DEADLINE.reset(token)
                self.assertTrue(ready.is_file(), "fixture did not start its analyzer")
                with lease.open("r") as stream:
                    end = time.monotonic() + 0.5
                    while True:
                        try:
                            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            break
                        except BlockingIOError:
                            if time.monotonic() >= end:
                                self.fail("scanner descendant survived timeout")
                            time.sleep(0.01)
                self.assertNotEqual(int(ready.read_text()), os.getpgrp())
