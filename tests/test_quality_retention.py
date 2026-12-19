"""Quiescent state checks use disposable receipts, no subprocesses."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer import codex_hook, zcode_hook
from probes.quality_retention import inspect_state, scan_claims

with patch.object(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "hooks/tests")]):
    from test_commit_checkpoint import HOOK


class RetentionTests(unittest.TestCase):
    def test_require_the_current_scan_claim_for_each_recipient(self):
        codex = dict(session_id="test", tool_use_id="op", agent_id="first")
        zcode = dict(session_id="test", tool_use_id="op")
        kind = "mainframe-fallow-quality:scan"
        self.assertTrue(codex_hook.claim_event(codex, self.root, kind, ttl=30))
        self.assertTrue(zcode_hook.claim_event(zcode, self.root, "mainframe-code-quality:post"))
        self.assertEqual(scan_claims(self.root, "codex", [codex]), 1)
        with self.assertRaises(ValueError):
            scan_claims(self.root, "codex", [dict(codex, agent_id="second")])
        with self.assertRaises(ValueError):
            scan_claims(self.root, "zcode", [zcode])
        self.assertTrue(zcode_hook.claim_event(zcode, self.root, kind, ttl=30))
        self.assertEqual(scan_claims(self.root, "zcode", [zcode]), 1)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.receipt = self.root / ("a" * 32 + ".json")
        self.operation = "b" * 24
        self.state = dict(version=1, pending={}, findings={}, notices={"operation:" + self.operation: 1.0})

    def checkpoint(self, lane="lane"):
        with patch.object(HOOK, "_git_identity", return_value=(str(self.root), "head")), \
                patch.object(HOOK, "_has_changes", return_value=True):
            self.assertEqual(HOOK.observe(lane, str(self.root), "op", HOOK.LINE_THRESHOLD,
                                          state_root=self.root), HOOK.MESSAGE)
        data = dict(session_id=lane, tool_use_id="op")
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

    def test_equal_totals_cannot_hide_uneven_operation_counts(self):
        self.checkpoint()
        self.checkpoint("other")
        other = self.root / ("d" * 32 + ".json")
        own = self.state["notices"]
        second = {"operation:" + "c" * 24: 2.0}
        self.receipt.write_text(json.dumps(self.state))
        other.write_text(json.dumps({**self.state, "notices": second}))
        self.assertEqual(inspect_state(self.root, 2)["receipts"], 2)
        self.receipt.write_text(json.dumps({**self.state, "notices": {**own, **second}}))
        other.write_text(json.dumps({**self.state, "notices": {}}))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 2)

    def test_delayed_stop_requires_one_pending_edit_in_each_lane(self):
        other = self.root / ("d" * 32 + ".json")
        pending = {"created": 1.0, "paths": {}}
        before = {**self.state, "notices": {"boundary:incomplete-edit": 2.0}}
        first, second = {self.operation: pending}, {"c" * 24: pending}
        self.receipt.write_text(json.dumps({**before, "pending": first}))
        other.write_text(json.dumps({**before, "pending": second}))
        self.assertEqual(inspect_state(self.root, 0, pending=2, delayed=True)["receipts"], 2)
        self.receipt.write_text(json.dumps({**before, "pending": {**first, **second}}))
        other.write_text(json.dumps(before))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0, pending=2, delayed=True)
        other.unlink()
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0, pending=2, delayed=True)

    def test_delayed_stop_must_leave_evidence_before_and_after_recovery(self):
        pending = {self.operation: {"created": 1.0, "paths": {}}}
        self.receipt.write_text(json.dumps({**self.state, "pending": pending, "notices": {}}))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 0, pending=1, delayed=True)
        self.checkpoint()
        self.receipt.write_text(json.dumps(self.state))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1, delayed=True)

    def test_advisory_only_fixture_must_not_retain_blocking_findings(self):
        self.checkpoint()
        self.state["findings"]["work.ts"] = {"unresolved": {}}
        self.receipt.write_text(json.dumps(self.state))
        with self.assertRaises(ValueError):
            inspect_state(self.root, 1)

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
