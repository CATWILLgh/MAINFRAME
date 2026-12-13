"""Preserve per-snapshot ownership with a verified batch parser."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from test_code_quality import QUALITY as q


class GrowthBatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.paths = [self.root / f"{n}.ts" for n in range(3)]
        for i, path in enumerate(self.paths):
            path.write_text(f"function f{i}() {{}}\n")
        self.binary = Path("verified")
        self.transport = Mock(MAX_SOURCE=256 * 1024, ALL_PINS={"ts": "single", "batch-ts": "batch"})
        self.transport.resolve.side_effect = lambda languages: dict.fromkeys(languages, self.binary)
        self.transport.spans.side_effect = lambda binary, lang, text, run: [[text.split()[1][:2], 1, 1]]
        self.transport.batch_spans.return_value = [[["f0", 1, 1]], None, [["f2", 1, 1]]]
        self.enterContext(patch.object(q, "NATIVE_FUNCTIONS", return_value=self.transport))
        self.enterContext(patch.object(q, "_node_findings", return_value=[]))

    def scan(self):
        scans = q._read_edit_scans(self.paths, self.root, time.monotonic() + 5)
        self.assertFalse(any(scan.issues for scan in scans.values()))
        return [s.growth.functions for s in scans.values()]

    def test_batch_keeps_order_and_isolates_incomplete_tree(self):
        rows = self.scan()
        self.transport.batch_spans.assert_called_once()
        self.transport.spans.assert_not_called()
        self.assertIsNone(rows[1])
        for i in (0, 2):
            self.assertIn(q._state_key(f"f{i}"), rows[i])

    def test_missing_batch_pin_retains_single_protocol(self):
        del self.transport.ALL_PINS["batch-ts"]
        self.assertTrue(all(self.scan()))
        self.transport.batch_spans.assert_not_called()
        self.assertEqual(self.transport.spans.call_count, 3)

    def test_broken_batch_cannot_remove_single_metrics(self):
        self.transport.batch_spans.side_effect = ValueError("invalid envelope")
        self.assertTrue(all(self.scan()))
        self.transport.batch_spans.assert_called_once()
        self.assertEqual(self.transport.spans.call_count, 3)

    def test_slow_parser_batch_leaves_time_for_individual_retry(self):
        clock = [0.0]
        calls = []

        def stall(command, **kwargs):
            calls.append(kwargs["timeout"])
            if command[1] == "functions-batch-v1":
                clock[0] += kwargs["timeout"]
                raise q.subprocess.TimeoutExpired(command, kwargs["timeout"])

        def parse(binary, lang, texts, *, run):
            run([binary, "functions-batch-v1", lang], timeout=0.6)

        def single(binary, lang, text, *, run):
            run([binary, "functions-v1", lang], timeout=0.6)
            return [["F", 1, 1]]

        self.transport.batch_spans.side_effect = parse
        self.transport.spans.side_effect = single
        with patch.object(q.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(q.subprocess, "run", side_effect=stall):
            scans = q._read_edit_scans(self.paths, self.root, 0.4)
        self.assertLessEqual(calls[0], 0.25)
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(scan.growth.functions for scan in scans.values()))
