"""Timeouts must reclaim the scanner tree before a recovery gets its slot."""
import fcntl
import os
from pathlib import Path
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from test_code_quality import QUALITY as q


# Hold the lease through the assertion unless the group is actually killed.
# The pipe also bounds cleanup if the test fails or its parent exits.
HELPER = """import fcntl, os, select, sys
with open(sys.argv[1], "w") as hold, open(sys.argv[2], "rb") as control:
    fcntl.flock(hold, fcntl.LOCK_EX)
    print(os.getpgrp(), file=sys.stderr, flush=True)
    select.select([control], [], [], 15)
"""


class ScannerTimeoutTests(unittest.TestCase):
    def test_timeout_releases_descendant_and_preserves_caller_group(self):
        for native in (True, False):
            with self.subTest(native=native), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                control = root / "control"
                os.mkfifo(control, 0o600)
                # Keep the controller open until the lease check is complete.
                with os.fdopen(os.open(control, os.O_RDONLY | os.O_NONBLOCK), "rb"), \
                        os.fdopen(os.open(control, os.O_WRONLY | os.O_NONBLOCK), "wb"):
                    self.check_group(root, control, native)

    def check_group(self, root, control, native):
        launcher, lease = root / "semgrep", root / "lease"
        command = shlex.join([sys.executable, "-I", "-B", "-c", HELPER, str(lease), str(control)])
        # Also cover a wrapper which exits while the core still owns stderr.
        action = "wait" if native else "exit 0"
        launcher.write_text(f"#!/bin/sh\n{command} &\n{action}\n")
        launcher.chmod(0o700)

        child_pids = []
        kill_group = os.killpg

        def guarded_stop(group, sig):
            self.assertGreater(group, 1)
            self.assertNotEqual(group, os.getpgrp())
            self.assertEqual([group], child_pids)
            self.assertEqual(sig, signal.SIGKILL)
            kill_group(group, sig)

        class SynchronizedChild(subprocess.Popen):
            def communicate(self, *args, **kwargs):
                child_pids.append(self.pid)
                if not select.select([self.stderr], [], [], 4)[0]:
                    self.kill()
                    raise AssertionError("analyzer did not signal readiness")
                # Start the short timeout only after the analyzer holds the lease.
                return super().communicate(timeout=0.1)

        with patch.object(subprocess, "Popen", SynchronizedChild), \
                patch.object(os, "killpg", side_effect=guarded_stop) as stop, \
                self.assertRaises(subprocess.TimeoutExpired) as caught:
            q._semgrep_report(str(launcher), ["let a = 0"], ".ts", {}, native=native)
        group = int(caught.exception.stderr)
        self.assertNotEqual(group, os.getpgrp())
        stop.assert_called_once_with(group, signal.SIGKILL)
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

    def test_interruption_signals_only_a_still_owned_group(self):
        for status in (None, 0):
            child = MagicMock(pid=321, returncode=status)
            child.__enter__.return_value = child
            child.communicate.side_effect = KeyboardInterrupt
            with patch.object(subprocess, "Popen", return_value=child), patch.object(os, "killpg") as stop:
                with self.assertRaises(KeyboardInterrupt):
                    q._run_semgrep(["semgrep"], timeout=1)
            if status is None:
                stop.assert_called_once_with(child.pid, signal.SIGKILL)
                child.wait.assert_called_once_with()
            else:
                stop.assert_not_called()
