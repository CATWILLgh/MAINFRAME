"""One edit can share Oxlint startup without sharing evidence across files."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


class NodeBatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def files(self, entries):
        paths = []
        for name, source in entries.items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(source)
            paths.append(path)
        return paths

    def scan(self, paths):
        return q._read_edit_scans(paths, self.root, time.monotonic() + 5)

    def test_batch_matches_individual_lint_and_keeps_test_rules_separate(self):
        paths = self.files({
            "a/login.ts": "eval(input);",
            "b/login.ts": "const safe = 1;",
            "parse.mjs": "const broken = ;",
            "view.tsx": "const el = <div />;\nnew Function(body);",
            "app.js": "expect(task).resolves.toEqual(1);",
            "a/login.test.ts": "expect(task).resolves.toEqual(1);",
            "__tests__/view.jsx": "const el = <div />;\nexpect(task).resolves.toEqual(1);",
        })
        expected = {p: self.scan([p])[p] for p in paths}
        self.assertTrue(expected[paths[0]].rows[0].blocking)
        self.assertFalse(expected[paths[1]].rows)
        self.assertIn("syntax", expected[paths[2]].rows[0].label)
        self.assertFalse(expected[paths[4]].rows)
        for path in paths[5:]:
            self.assertIn("valid-expect", expected[path].rows[0].label)
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            actual = self.scan(paths)
        self.assertEqual(list(actual), paths)
        self.assertEqual(actual, expected)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(sum("--vitest-plugin" in c.args[0] for c in run.call_args_list), 1)

    def test_later_revision_is_rescanned_before_attribution(self):
        paths = self.files({"a.ts": "eval(a);", "b.ts": "eval(b);"})
        scan = q._run_scanner

        def change(*args, **kwargs):
            result = scan(*args, **kwargs)
            paths[1].write_text("new Function(code);")
            return result

        with patch.object(q, "_run_scanner", side_effect=change) as run:
            result = self.scan(paths)
        self.assertEqual(run.call_count, 2)
        self.assertIn("Function", result[paths[1]].rows[0].label)
        self.assertIn("eval", result[paths[0]].rows[0].label)

    def test_unknown_filename_or_incomplete_count_retries_individually(self):
        paths = self.files({"a.ts": "eval(a);", "b.ts": "const safe = 1;"})
        scan = q._run_scanner
        for broken in ("path", "count", "end"):
            def corrupt(command, **kwargs):
                result = scan(command, **kwargs)
                data = json.loads(result.stdout)
                if data["number_of_files"] > 1:
                    if broken == "path":
                        data["diagnostics"][0]["filename"] = "../source0.ts"
                    elif broken == "end":
                        data["diagnostics"][0]["labels"][0]["span"]["line_end"] = "invalid"
                    else:
                        data["number_of_files"] = 1
                    result.stdout = json.dumps(data)
                return result

            with self.subTest(broken=broken), patch.object(q, "_run_scanner", side_effect=corrupt) as run:
                result = self.scan(paths)
                self.assertEqual(run.call_count, 3)
                self.assertTrue(result[paths[0]].rows[0].blocking)
                self.assertFalse(result[paths[1]].rows)

    def test_slow_peer_does_not_spend_individual_fallback_on_local_batch(self):
        paths = self.files({"a.ts": "eval(input);", "b.ts": "const safe = 1;"})
        clock = [0.0]
        calls = []
        run = q.subprocess.run

        def delayed(*args):
            clock[0] = 3.5
            return None

        def stall(command, **kwargs):
            calls.append(kwargs["timeout"])
            if len(calls) == 1:
                clock[0] += kwargs["timeout"]
                raise q.subprocess.TimeoutExpired(command, kwargs["timeout"])
            return run(command, **kwargs)

        with patch.object(q.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(q, "_peer_result", side_effect=delayed), \
                patch.object(q.subprocess, "run", side_effect=stall):
            scans = q._read_edit_scans(paths, self.root, 5, self.root)
        self.assertAlmostEqual(calls[0], 0.7)
        self.assertEqual(len(calls), 3)
        self.assertTrue(scans[paths[0]].rows[0].blocking)
        self.assertFalse(scans[paths[1]].rows)
        self.assertFalse(any(scan.issues for scan in scans.values()))

    def test_slow_batch_reserves_time_for_individual_scan_and_stops_batching(self):
        paths = self.files({f"p{i}.ts": "eval(input);" for i in range(10)})
        clock = [0.0]
        calls = []
        scan = q.subprocess.run

        def slow(command, **kwargs):
            calls.append(kwargs["timeout"])
            if len(calls) == 1:
                clock[0] += kwargs["timeout"]
                raise q.subprocess.TimeoutExpired(command, kwargs["timeout"])
            return scan(command, **kwargs)

        with patch.object(q.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(q.subprocess, "run", side_effect=slow):
            result = self.scan(paths)
        self.assertLess(calls[0], 5)
        self.assertEqual(len(calls), 11)
        self.assertTrue(all(rows.rows[0].blocking for rows in result.values()))

    def test_file_count_and_combined_source_limits(self):
        paths = self.files({f"p{i}.ts": "const safe = 1;" for i in range(9)})
        paths.extend(self.files({"large.ts": "//" + "x" * 66000, "last.ts": "eval(input);"}))
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            scans = self.scan(paths)
        self.assertTrue(scans[paths[-1]].rows[0].blocking)
        self.assertEqual(run.call_count, 4)
