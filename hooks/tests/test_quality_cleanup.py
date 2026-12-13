"""Bound the quality state sweep and preserve live or replaced entries."""
from contextlib import nullcontext
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from test_code_quality import QUALITY


class QualityCleanupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snapshot = self.root / ("a" * 32 + ".json")
        self.old = time.time() - QUALITY.STATE_MAX_AGE_SECONDS - 1
        self.snapshot.touch()
        os.utime(self.snapshot, (self.old, self.old))

    def test_failed_sweep_cannot_suppress_committed_advice_or_block(self):
        path = self.root / "work.py"
        opts = {"state_root": self.root / "state"}
        with mock.patch.object(QUALITY, "_python_findings", return_value=[]):
            QUALITY.capture_before("scope", self.root, "edit", [path], **opts)
            path.write_text("# TODO: finish\n")
            with mock.patch.object(os, "scandir", side_effect=PermissionError):
                post = QUALITY.record_after("scope", self.root, "edit", **opts)
                self.assertIn("TODO", post.advisory or "")
                stop = QUALITY.check_completion("scope", self.root, **opts)
                self.assertIn("TODO", stop.block_reason or "")

    def test_sweep_stops_reading_at_512_including_unrelated_entries(self):
        with os.scandir(self.root) as entries:
            snapshot = next(entries)
        other = mock.Mock()
        other.name = "events.sqlite3"

        def directory():
            for _ in range(511):
                yield other
            yield snapshot
            self.fail("read past the directory sweep budget")

        with mock.patch.object(os, "scandir", return_value=nullcontext(directory())):
            QUALITY._cleanup_stale(self.root)
        self.assertFalse(self.snapshot.exists())
        other.stat.assert_not_called()

    def test_recheck_does_not_follow_a_replacement_link(self):
        original = self.root / "other.json"
        mkdir = Path.mkdir

        def replace_before_lock(path, *args, **kwargs):
            if path == Path(f"{self.snapshot}.lock"):
                self.snapshot.rename(original)
                self.snapshot.symlink_to(original)
            return mkdir(path, *args, **kwargs)

        with mock.patch.object(Path, "mkdir", replace_before_lock):
            QUALITY._cleanup_stale(self.root)
        self.assertTrue(self.snapshot.is_symlink())
        self.assertTrue(original.is_file())

    def test_sweep_recovers_abandoned_locks_but_respects_live_owners(self):
        live = Path(f"{self.snapshot}.lock")
        abandoned = Path(f"{self.snapshot}.{'b' * 24}.lock")
        abandoned.mkdir()
        with QUALITY._try_claim(live) as acquired:
            self.assertTrue(acquired)
            for lock in (live, abandoned):
                os.utime(lock, (self.old, self.old))
            QUALITY._cleanup_stale(self.root)
            self.assertTrue(live.is_dir())
            self.assertTrue(self.snapshot.exists())
            self.assertFalse(abandoned.exists())

    def test_existing_directory_needs_no_mkdir_and_is_always_revalidated(self):
        with mock.patch.object(Path, "mkdir", side_effect=AssertionError("redundant mkdir")):
            QUALITY._ensure_private_directory(self.root)
            self.root.chmod(0o755)
            try:
                with self.assertRaises(PermissionError):
                    QUALITY._ensure_private_directory(self.root)
            finally:
                self.root.chmod(0o700)

    def test_reused_temp_name_belongs_to_the_next_writer(self):
        replace = os.replace
        later = []

        def reuse(source, dest):
            replace(source, dest)
            source.write_bytes(b"other writer")
            later.append(source)

        with mock.patch.object(os, "replace", side_effect=reuse):
            QUALITY._save(self.snapshot, {"notices": {"operation:test": 1}})
        self.assertTrue(later[0].exists())
        self.assertEqual(later[0].read_bytes(), b"other writer")
        with mock.patch.object(os, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                QUALITY._save(self.snapshot, {"notices": {"operation:failed": 2}})
        self.assertEqual(list(self.root.glob(".quality-*")), later)

    def test_contending_sweep_cannot_repeat_the_same_directory_walk(self):
        original = QUALITY._try_claim
        with mock.patch.object(QUALITY, "_try_claim", wraps=original) as claim:
            with mock.patch.object(os, "scandir", wraps=os.scandir) as walk:
                def overlap(*args, **kwargs):
                    claim.side_effect = None
                    QUALITY._cleanup_stale(self.root)
                    return original(*args, **kwargs)
                claim.side_effect = overlap
                QUALITY._cleanup_stale(self.root)
                self.assertEqual(walk.call_count, 1)
        self.assertFalse(self.snapshot.exists())
