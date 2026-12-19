"""The managed launcher may shortcut only the recognized OSS scan."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from installer import runtime
from installer.core import digest


@unittest.skipUnless(all(os.access(p, os.X_OK) for p in ("/usr/bin/openssl", "/bin/bash")), "optional tools")
class SemgrepRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "a'path"
        self.entry = self.root / "bin/semgrep"
        package = self.root / "lib/python3.12/site-packages/semgrep"
        self.runner = package / "console_scripts/entrypoint.py"
        self.core = package / "bin/semgrep-core"
        for file in (self.entry, self.core, self.runner):
            file.parent.mkdir(parents=True)
        self.runner.write_text("test runner")
        (self.root / "pyvenv.cfg").touch()
        (self.root / "bin/python").symlink_to("/bin/sh")
        self.entry.write_text(f"#!{self.root}/bin/python\necho 'wrapper 1.164.0'\n")
        self.entry.chmod(0o755)
        self.core.write_text('#!/bin/sh\necho "native $4 $NO_COLOR"\ncat\nexit 1\n')
        self.core.chmod(0o755)
        self.enterContext(patch.dict(os.environ, PATH=f"{self.root}/bin:/usr/bin:/bin"))
        for key in ("PYTHONPATH", "PYTHONHOME", "NO_COLOR", "FORCE_COLOR", "SEMGREP_FORCE_COLOR"):
            os.environ.pop(key, None)
        self.shim = runtime.runtime_bin(self.root) / "semgrep"

    def prepare(self):
        self.assertTrue(runtime.ensure(self.root, ("semgrep",))["ready"])

    def invoke(self, *args, native=False):
        result = subprocess.run([self.shim, *args], input="input", text=True,
                                capture_output=True, timeout=3)
        self.assertEqual(result.returncode, int(native))
        expected = "native rules with spaces 1\ninput" if native else "wrapper 1.164.0\n"
        self.assertEqual(result.stdout, expected)

    args = ("scan", "--experimental", "--config", "rules with spaces", "--oss-only")

    def test_unknown_wrapper_stays_on_standard_cli(self):
        self.prepare()
        self.invoke(*self.args)

    def test_only_known_entry_and_oss_scan_use_direct_core(self):
        self.prepare()
        body = self.entry.read_bytes().partition(b"\n")[2]
        with patch("installer.analyzer_launch.SEMGREP_ENTRY", {digest(body)}), \
             patch("installer.analyzer_launch.SEMGREP_RUNNER", digest(self.runner.read_bytes())):
            self.prepare()
            self.invoke(*self.args, native=True)
            self.invoke("--version")
            self.invoke("scan", "--config", "rules.json")
            self.invoke(*self.args, "--legacy")
            self.invoke(*self.args, "--pro")
            with patch.dict(os.environ, PYTHONPATH="/custom"):
                self.invoke(*self.args)
            self.entry.chmod(0o644)
            result = subprocess.run([self.shim, *self.args], text=True, capture_output=True, timeout=3)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("native", result.stdout)
            self.entry.chmod(0o755)
            (self.root / "pyvenv.cfg").unlink()
            self.invoke(*self.args)
            (self.root / "pyvenv.cfg").touch()
            self.runner.write_text("custom runner")
            self.invoke(*self.args)
            self.runner.write_text("test runner")
            self.core.unlink()
            self.invoke(*self.args)
            self.prepare()
            self.invoke(*self.args)
