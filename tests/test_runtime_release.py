"""Native dependency preparation preserves foreign files and leaves no failed payload."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from installer import core, runtime


class NativeRuntimePreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="mainframe-native-runtime-")
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name).resolve() / "home"
        self.root = runtime.runtime_root(self.home)

    def download(self, version=None):
        version = version or runtime.TOOL_SPECS["squawk"][2]
        binary = f"#!/bin/sh\nprintf 'squawk {version}\\n'\n".encode()
        release = ("sbdchd/squawk", "v" + runtime.TOOL_SPECS["squawk"][2],
                   "synthetic-squawk", None, core.digest(binary))
        return binary, release

    def test_hook_release_pins_platform_and_validates_bytes_before_execution(self):
        manifest = self.home / "installer/native-hooks-release.json"
        manifest.parent.mkdir(parents=True)
        self.assertIsNone(runtime.hook_release_pin(self.home))
        for document in ({}, {"version": "0.1.0", "sha256": {}}):
            manifest.write_bytes(core.encode_json(document))
            with self.subTest(document=document), self.assertRaises(core.Conflict):
                runtime.hook_release_pin(self.home)
        hashes = {"darwin-amd64": "1" * 64, "darwin-arm64": "2" * 64,
                  "linux-amd64": "3" * 64, "linux-arm64": "4" * 64}
        manifest.write_bytes(core.encode_json({"version": "0.1.0", "sha256": hashes}))
        for system, machine, key in (("Darwin", "arm64", "darwin-arm64"),
                                     ("Darwin", "x86_64", "darwin-amd64"),
                                     ("Linux", "aarch64", "linux-arm64"),
                                     ("Linux", "x86_64", "linux-amd64"),
                                     ("Linux", "riscv64", None)):
            with (self.subTest(system=system, machine=machine),
                  mock.patch.object(runtime.platform, "system", return_value=system),
                  mock.patch.object(runtime.platform, "machine", return_value=machine)):
                expected = ("0.1.0", key, hashes[key]) if key else None
                self.assertEqual(runtime.hook_release_pin(self.home), expected)
        marker = self.home / "release-was-executed"
        body = f"#!/bin/sh\ntouch '{marker}'\necho 'mainframe-hooks 0.1.0'\n".encode()
        with (mock.patch.object(runtime, "_download_release", return_value=body) as download,
              self.assertRaisesRegex(core.Conflict, "checksum")):
            runtime.download_hook_release("0.1.0", "darwin-amd64", hashes["darwin-amd64"])
        download.assert_called_once_with("CATWILLgh/MAINFRAME", "mainframe-hooks-v0.1.0",
                                         "mainframe-hooks-darwin-amd64")
        self.assertFalse(marker.exists())
        for data, error in ((b"invalid executable bytes", "could not run on this platform"),
                            (b"#!/bin/sh\necho 'other-tool 0.1.0'\n", "version probe"),
                            (b"#!/bin/sh\necho 'mainframe-hooks 0.2.0'\n", "version probe")):
            with (self.subTest(error=error, data=data),
                  mock.patch.object(runtime, "_download_release", return_value=data),
                  self.assertRaisesRegex(core.Conflict, error)):
                runtime.download_hook_release("0.1.0", "linux-arm64", core.digest(data))
        manifest.write_bytes(core.encode_json({"version": "0.1.0", "sha256": {"linux-arm64": "bad"}}))
        with self.assertRaisesRegex(core.Conflict, "Invalid MAINFRAME hook release pin"):
            runtime.hook_release_pin(self.home)

    def test_rejected_native_binary_does_not_leave_a_package_payload(self):
        binary, release = self.download("0.0.1")
        with (
            mock.patch.object(runtime, "_native_release", return_value=release),
            mock.patch.object(runtime, "_download_release", return_value=binary),
            self.assertRaisesRegex(core.Conflict, "version probe"),
        ):
            runtime._managed_release(self.root, "squawk")
        self.assertFalse([path for path in self.root.rglob("*") if path.is_file()])

    def test_later_preparation_failure_discards_the_new_native_payload(self):
        binary, release = self.download()
        with (
            mock.patch.dict(os.environ, {"PATH": str(self.home / "no-tools")}),
            mock.patch.object(runtime, "_native_release", return_value=release),
            mock.patch.object(runtime, "_download_release", return_value=binary),
            mock.patch.object(runtime, "_managed_python", side_effect=core.Conflict("synthetic Python failure")),
            self.assertRaisesRegex(core.Conflict, "synthetic Python failure"),
        ):
            runtime.ensure(self.home, ("squawk", "yamllint"))
        packages = self.root / "packages"
        self.assertFalse([path for path in packages.rglob("*") if path.is_file()])
        self.assertFalse((self.root / "installation.json").exists())

    def test_failure_of_a_second_native_download_discards_the_first_payload(self):
        version = runtime.TOOL_SPECS["actionlint"][2]
        binary = f"#!/bin/sh\nprintf 'actionlint {version}\\n'\n".encode()

        def release(name):
            return ("synthetic/release", "v" + runtime.TOOL_SPECS[name][2], name, None,
                    core.digest(binary))

        def download(repo, tag, asset):
            if asset == "squawk":
                raise OSError("synthetic download failure")
            return binary

        with (
            mock.patch.dict(os.environ, {"PATH": str(self.home / "no-tools")}),
            mock.patch.object(runtime, "_native_release", side_effect=release),
            mock.patch.object(runtime, "_download_release", side_effect=download),
            self.assertRaises(core.Conflict),
        ):
            runtime.ensure(self.home, ("actionlint", "squawk"))
        self.assertFalse([path for path in (self.root / "packages").rglob("*") if path.is_file()])

    def test_preparation_preserves_an_unregistered_file_at_the_legacy_release_path(self):
        binary, release = self.download()
        existing = self.root / "packages/release/squawk" / release[1] / "squawk"
        existing.parent.mkdir(parents=True)
        existing.write_text("user-owned file without a MAINFRAME receipt\n")
        before = existing.read_bytes()
        with (
            mock.patch.object(runtime, "_native_release", return_value=release),
            mock.patch.object(runtime, "_download_release", return_value=binary),
        ):
            prepared = runtime._managed_release(self.root, "squawk")
        self.assertEqual(existing.read_bytes(), before)
        self.assertNotEqual(prepared, existing)
        self.assertEqual(prepared.read_bytes(), binary)


if __name__ == "__main__":
    unittest.main()
