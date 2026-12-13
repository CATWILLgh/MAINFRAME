"""Verify the managed Fallow entry point without installing npm packages."""
import json
import os
from pathlib import Path
import shlex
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

    def test_system_dash_is_optional_and_only_selected_for_verified_launchers(self):
        wrapper = runtime._analyzer_shim("fallow", self.original, "2.92.1")
        shell = b"#!/bin/dash" if os.access("/bin/dash", os.X_OK) else b"#!/bin/sh"
        self.assertEqual(wrapper.splitlines()[0], shell)
        self.assertTrue(runtime._analyzer_shim("fallow", self.original).startswith(b"#!/bin/sh\n"))
        access = os.access
        with patch.object(os, "access", side_effect=lambda path, mode: path != "/bin/dash" and access(path, mode)):
            self.assertTrue(runtime._analyzer_shim("fallow", self.original, "2.92.1").startswith(b"#!/bin/sh\n"))

    def invoke(self, command, native=False):
        result = subprocess.run([self.shim, command, "two words"], input="diff", text=True,
                                capture_output=True, timeout=3)
        self.assertEqual(result.returncode, int(native))
        expected = f"native {command} two words\ndiff" if native else f"npm 2.92.1 {command}\n"
        self.assertEqual(result.stdout, expected)

    def test_screen_hint_only_changes_a_pinned_hook_audit(self):
        self.binary.write_text('#!/bin/sh\necho "$@"\ncat\n')
        with patch.dict("installer.fallow_runtime.RELEASE", {"darwin-arm64": digest(self.binary.read_bytes())}):
            self.prepare()
        args = ["audit", "--base", "HEAD", "--gate", "new-only", "--root", "/project path",
                "--diff-stdin", "--format", "json", "--quiet", "--no-cache"]

        def launch(command):
            return subprocess.run([self.shim, *command], input="diff", capture_output=True,
                                  text=True, timeout=3, check=True).stdout

        os.environ.pop("MAINFRAME_FALLOW_SCREEN", None)
        self.assertEqual(launch(args), " ".join(args) + "\ndiff")
        with patch.dict(os.environ, MAINFRAME_FALLOW_SCREEN="1"):
            self.assertEqual(launch(args), " ".join(args).replace("new-only", "all") + "\ndiff")
            self.assertEqual(launch(args[:5]), " ".join(args[:5]) + "\ndiff")
            self.runner.write_text("changed")
            self.assertEqual(launch(args), "npm 2.92.1 audit\n")

    def test_one_digest_process_checks_all_three_files_and_fails_closed(self):
        self.prepare()
        calls = self.home / "calls"
        probe = self.home / "openssl"
        probe.write_text(
            "#!/bin/sh\n"
            f"echo call >> {shlex.quote(str(calls))}\n"
            "cat >/dev/null\n"
            '/usr/bin/openssl "$@" || exit 1\n'
            'if [ -n "${PROBE_EXTRA:-}" ]; then echo unexpected; fi\n'
            'exit "${PROBE_STATUS:-0}"\n'
        )
        probe.chmod(0o755)
        self.shim.write_text(self.shim.read_text().replace("/usr/bin/openssl", shlex.quote(str(probe))))
        self.invoke("audit", True)
        self.assertEqual(calls.read_text().splitlines(), ["call"])
        with patch.dict(os.environ, PROBE_STATUS="1"):
            self.invoke("health")
        with patch.dict(os.environ, PROBE_EXTRA="1"):
            self.invoke("health")
        self.original.write_text(self.original.read_text() + "# customized\n")
        self.invoke("audit")

    def test_disabled_entry_cannot_run_the_bundled_cli(self):
        self.prepare()
        self.original.chmod(0o644)
        result = subprocess.run([self.shim, "audit"], capture_output=True, timeout=3)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"native", result.stdout)

    def test_post_install_symlink_or_directory_preserves_npm_path(self):
        self.prepare()
        target = self.runner.rename(self.runner.with_suffix(".other"))
        self.runner.symlink_to(target)
        self.invoke("health")
        self.runner.unlink()
        self.runner.mkdir()
        self.invoke("audit")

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
