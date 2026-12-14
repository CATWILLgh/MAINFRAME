"""Contracts for disposable multi-product runs, without installed tools."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shlex
import sys
import tempfile
import unittest

from unittest.mock import patch

with patch.object(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "hooks/tests")]):
    from probes import quality_sustained as probe


class SustainedTests(unittest.TestCase):
    def test_profile_keeps_lane_order_and_rejects_missing_traces(self):
        with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor(2) as pool:
            root = Path(temp)
            events = probe.wave_events([root], 2, 0)
            commands = {p: lambda event: ["sh", "-c", 'python -B "$1/bridge.py"'] for p in probe.PRODUCTS}
            log = StringIO()

            def invoke(command, **options):
                path = Path(shlex.split(command[2])[-2])
                data = dict(started=0, reaped=0, python=[1, 0, 0], lane=json.loads(options["input"])["session_id"])
                with path.open("x") as stream:
                    json.dump(data, stream)
                return probe.subprocess.CompletedProcess(command, 0, b"")

            with patch.object(probe.subprocess, "run", side_effect=invoke), redirect_stdout(log):
                probe.run_phase(pool, commands, events, "Stop", {}, False, traces=root / "traces")
            record = json.loads(log.getvalue())
            self.assertEqual([p["lane"] for p in record["profiles"]], ["recipient-0", "recipient-1"])
            self.assertEqual(len(record["elapsed_ms"]), 2)
            with patch.object(probe.subprocess, "run", return_value=probe.subprocess.CompletedProcess([], 0, b"")), \
                    self.assertRaisesRegex(ValueError, "missing profile"):
                probe.run_phase(pool, commands, events, "Stop", {}, False, traces=root / "missing")

    def test_fingerprint_covers_both_installed_bridges_detectors_and_native_build(self):
        with tempfile.TemporaryDirectory() as temp:
            hooks = {p: Path(temp) / p for p in probe.PRODUCTS}
            paths = []
            for root in hooks.values():
                (root / "detectors").mkdir(parents=True)
                paths.extend([root / "bridge.py", root / "detectors/test.py", root / "mainframe-hooks-pin"])
            for path in paths:
                path.write_bytes(b"before")
            original = probe.identity(hooks, "pin")
            for path in paths:
                path.write_bytes(b"after")
                self.assertNotEqual(probe.identity(hooks, "pin"), original)
                path.write_bytes(b"before")

    def test_require_a_positive_fallow_control_for_each_profile(self):
        commands = {p: object() for p in probe.PRODUCTS}
        with patch.object(probe.budget, "measure", side_effect=[0, 1]) as measure:
            with self.assertRaisesRegex(ValueError, "zcode"):
                probe.verify_fallow(commands, Path("."))
            self.assertEqual([call.args for call in measure.call_args_list],
                             [(p, commands[p], Path("."), 1, True, "update-threshold") for p in commands])
        with patch.object(probe.budget, "measure", return_value=0):
            self.assertEqual(probe.verify_fallow(commands, Path(".")), ["codex", "zcode"])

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
