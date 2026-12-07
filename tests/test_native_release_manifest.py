import hashlib
from pathlib import Path
import tempfile
import unittest

from native.release_manifest import PLATFORMS, PREFIX, release_manifest


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        for platform in PLATFORMS:
            (self.directory / (PREFIX + platform)).write_bytes(platform.encode())

    def test_hashes_the_exact_downloadable_bytes(self):
        result = release_manifest(self.directory, "0.1.0")
        self.assertEqual(result, {"version": "0.1.0", "sha256": {
            platform: hashlib.sha256(platform.encode()).hexdigest() for platform in PLATFORMS}})
        with self.assertRaises(ValueError):
            release_manifest(self.directory, "latest")

    def test_refuses_partial_mixed_or_empty_assets(self):
        binary = self.directory / (PREFIX + "linux-arm64")
        binary.rename(self.directory / "another-asset")
        with self.assertRaises(ValueError):
            release_manifest(self.directory, "0.1.0")
        (self.directory / "another-asset").unlink()
        binary.touch()
        with self.assertRaises(ValueError):
            release_manifest(self.directory, "0.1.0")
        binary.unlink()
        binary.symlink_to(self.directory / (PREFIX + "darwin-amd64"))
        with self.assertRaises(ValueError):
            release_manifest(self.directory, "0.1.0")
