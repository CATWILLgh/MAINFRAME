"""Quiescent state checks use disposable receipts, no subprocesses."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer import codex_hook, zcode_hook
from probes.quality_retention import inspect_state

with patch.object(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "hooks/tests")]):
    from test_commit_checkpoint import HOOK


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.receipt = self.root / ("a" * 32 + ".json")
        self.operation = "b" * 24
        self.state = dict(version=1, pending={}, findings={}, notices={"operation:" + self.operation: 1.0})

    def checkpoint(self):
        with patch.object(HOOK, "_git_identity", return_value=(str(self.root), "head")), \
                patch.object(HOOK, "_has_changes", return_value=True):
            self.assertEqual(HOOK.observe("lane", str(self.root), "op", HOOK.LINE_THRESHOLD,
                                          state_root=self.root), HOOK.MESSAGE)
        data = dict(session_id="test", tool_use_id="op")
        self.assertTrue(codex_hook.claim_event(data, self.root, "mainframe-code-quality:post"))

    def test_silent_loss_on_one_channel_must_fail(self):
        self.checkpoint()
        self.receipt.write_text(json.dumps(self.state))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 2)
        self.state["notices"]["scanner:database-node"] = 2.0
        self.receipt.write_text(json.dumps(self.state))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1)

    def test_registered_databases_and_quality_receipts_counted_without_writes(self):
        self.checkpoint()
        self.receipt.write_text(json.dumps(self.state))
        data = dict(session_id="test", tool_use_id="op")
        self.assertTrue(zcode_hook.claim_event(data, self.root, "mainframe-code-quality:post"))
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        info = inspect_state(self.root, 1)
        self.assertEqual(info["events"], 1)
        self.assertEqual(info["claims"], 2)
        self.assertEqual(info["warned"], 1)
        self.assertEqual(info["scopes"], 1)
        self.assertEqual(info["pending"], 0)
        self.assertEqual(info["bytes"], sum(map(len, before.values())))
        self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_before_post_and_missing_pending(self):
        self.assertEqual(inspect_state(self.root / "absent", 0)["bytes"], 0)
        self.assertEqual(inspect_state(self.root, 0)["pending"], 0)
        self.state.update(notices={}, pending={self.operation: {"created": 1.0, "paths": {}}})
        self.receipt.write_text(json.dumps(self.state))
        self.assertEqual(inspect_state(self.root, 0, pending=1)["pending"], 1)
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0)
        self.receipt.unlink()
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0, pending=1)

    def test_missing_corrupt_or_unexpected_retention(self):
        self.checkpoint()
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1)
        for data in ("{", "[]", "{}", json.dumps({**self.state, "notices": {"operation:bad": 1}})):
            self.receipt.write_text(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                inspect_state(self.root, 1)
        self.receipt.write_text(json.dumps(self.state))
        (self.root / "events.sqlite3").unlink()
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1)
        (self.root / "events.sqlite3").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1)

    def test_delayed_stop_notice_remains_after_recovery(self):
        notice = {"boundary:incomplete-edit": 2.0}
        before = {**self.state, "pending": {self.operation: {"created": 1.0, "paths": {}}}, "notices": notice}
        self.receipt.write_text(json.dumps(before))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0, pending=1)
        self.assertEqual(inspect_state(self.root, 0, pending=1, delayed=True)["pending"], 1)
        self.checkpoint()
        self.state["notices"].update(notice)
        self.receipt.write_text(json.dumps(self.state))
        self.assertEqual(inspect_state(self.root, 1, delayed=True)["operations"], 1)
        self.state["notices"]["boundary:missing-snapshot"] = 3.0
        self.receipt.write_text(json.dumps(self.state))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1, delayed=True)

    def test_rejects_abandoned_claims_and_unsafe_entries(self):
        for name in ("scan-peers-v1", self.receipt.name + ".lock", ".quality-temporary"):
            artifact = self.root / name
            artifact.mkdir()
            with self.subTest(name=name), self.assertRaises(ValueError):
                inspect_state(self.root, 0)
            artifact.rmdir()
        self.receipt.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0)
