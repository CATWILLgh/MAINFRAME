"""Verify the managed Fallow entry point without installing npm packages."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from installer import runtime
from installer.core import Conflict, digest


@unittest.skipUnless(os.access("/usr/bin/openssl", os.X_OK), "requires system openssl")
class FallowRuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "a user's home"
        self.package = self.home / "node_modules/fallow"
        self.original = self.package / "bin/fallow"
        self.runner = self.package / "scripts/run-binary.js"
        self.binary = self.package / "node_modules/@fallow-cli/darwin-arm64/fallow"
        self.shim = runtime.runtime_bin(self.home) / "fallow"
        for file in (self.original, self.binary, self.runner):
            file.parent.mkdir(parents=True)
        self.original.write_text('#!/bin/sh\necho "npm 2.92.1 $1"\n')
        self.original.chmod(0o755)
        self.runner.write_text("official runner")
        self.binary.write_text('#!/bin/sh\necho "native $1 $2"\ncat\nexit 1\n')
        self.binary.chmod(0o755)
        self.enterContext(patch.dict(os.environ, PATH=f"{self.original.parent}:/usr/bin:/bin"))
        os.environ.pop("FALLOW_SKIP_BINARY_VERIFY", None)
        os.environ.pop("FALLOW_VERIFY_LOG", None)
        self.enterContext(patch.object(runtime, "_release_platform", return_value=("darwin", "arm64")))
        self.enterContext(patch("installer.fallow_runtime.ENTRY", digest(self.original.read_bytes())))
        self.enterContext(patch("installer.fallow_runtime.RUNNER", digest(self.runner.read_bytes())))
        self.enterContext(patch.dict("installer.fallow_runtime.RELEASE",
                                     {"darwin-arm64": digest(self.binary.read_bytes())}))

    def prepare(self):
        self.assertTrue(runtime.ensure(self.home, ("fallow",))["ready"])

    def invoke(self, command, native=False):
        result = subprocess.run([self.shim, command, "two words"], input="diff", text=True,
                                capture_output=True, timeout=3)
        self.assertEqual(result.returncode, int(native))
        expected = f"native {command} two words\ndiff" if native else f"npm 2.92.1 {command}\n"
        self.assertEqual(result.stdout, expected)

    def test_exact_pins_forward_stdin_arguments_and_exit_status(self):
        self.prepare()
        self.prepare()
        self.invoke("audit", True)
        self.invoke("health", True)
        self.invoke("--version")
        self.invoke("other")
        with patch.dict(os.environ, FALLOW_VERIFY_LOG="1"):
            self.invoke("audit")
        self.runner.write_text("custom")
        self.invoke("health")
        self.runner.write_text("official runner")
        self.binary.write_text("#!/bin/sh\nexit 3\n")
        self.invoke("audit")
        self.binary.unlink()
        self.invoke("audit")
        self.prepare()
        self.invoke("health")

    def test_upgrade_legacy_launcher_preserves_ownership(self):
        with patch.dict(os.environ, FALLOW_SKIP_BINARY_VERIFY="1"):
            self.prepare()
            self.invoke("audit")
        receipt = self.shim.parent.parent / "installation.json"
        data = json.loads(receipt.read_bytes())
        del data["tools"]["fallow"]["launcher_sha256"]
        receipt.write_text(json.dumps(data))
        self.prepare()
        self.invoke("audit", True)
        self.shim.write_bytes(self.shim.read_bytes() + b"# user changes\n")
        with self.assertRaises(Conflict):
            self.prepare()

    def test_mismatched_target_is_not_executed_or_adopted(self):
        self.prepare()
        receipt = self.shim.parent.parent / "installation.json"
        data = json.loads(receipt.read_bytes())
        data["tools"]["fallow"]["executable"] = str(self.original.with_suffix(".other"))
        receipt.write_text(json.dumps(data))
        with patch.object(runtime, "_analyzer_version", return_value="2.92.1") as probe:
            self.assertFalse(runtime.status(self.home, ("fallow",))["ready"])
            with self.assertRaises(Conflict):
                self.prepare()
            probe.assert_not_called()

    def test_hoisted_linux_package_and_ambiguous_libc(self):
        binary = self.package.parent / "@fallow-cli/linux-x64-gnu/fallow"
        binary.parent.mkdir(parents=True)
        self.binary.rename(binary)
        sha = digest(binary.read_bytes())
        with patch.object(runtime, "_release_platform", return_value=("linux", "amd64")), \
             patch.dict("installer.fallow_runtime.RELEASE", {"linux-x64-gnu": sha, "linux-x64-musl": sha}):
            self.prepare()
            self.invoke("audit", True)
            other = self.package.parent / "@fallow-cli/linux-x64-musl/fallow"
            other.parent.mkdir(parents=True)
            other.write_bytes(binary.read_bytes())
            other.chmod(0o755)
            self.prepare()
            self.invoke("audit")

    def test_custom_entry_and_symlinks_stay_on_npm(self):
        self.original.write_text(self.original.read_text() + "# user\n")
        self.prepare()
        self.invoke("audit")
        self.original.write_text(self.original.read_text().split("# user")[0])
        target = self.binary.rename(self.binary.with_suffix(".other"))
        self.binary.symlink_to(target)
        self.prepare()
        self.invoke("audit")
