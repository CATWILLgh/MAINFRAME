"""Contracts for disposable multi-product runs, without installed tools."""
from pathlib import Path
import sys
import tempfile
import unittest

from unittest.mock import patch

with patch.object(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "hooks/tests")]):
    from probes import quality_sustained as probe


class SustainedTests(unittest.TestCase):
    def test_recipient_stays_stable_and_operations_never_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            roots = [Path(temp) / str(i) for i in range(2)]
            for root in roots:
                root.mkdir()
            rows = [probe.wave_events(roots, 4, wave) for wave in range(3)]
            self.assertEqual(len({event.data["tool_use_id"] for row in rows for event in row}), 12)
            self.assertEqual(len({next(iter(event.changes)) for row in rows for event in row}), 12)
            for lane in zip(*rows):
                self.assertEqual(len({(e.product, e.root, e.data["session_id"]) for e in lane}), 1)
            self.assertEqual({(e.product, e.root) for e in rows[0]},
                             {(p, r) for p in ("codex", "zcode") for r in roots})

    def test_phase_failure_is_counted_even_if_the_other_product_passes(self):
        rows = [(90, []), (110, ["missing finding"]), (80, []), (70, [])]
        self.assertEqual(probe.wave_summary(rows)["zcode"]["passed"], 1)
        self.assertEqual(probe.wave_summary(rows)["codex"]["passed"], 2)
