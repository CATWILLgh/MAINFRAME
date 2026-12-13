"""Coalesce independent callbacks without sharing ownership or hook state."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_database_advice import JS, TLS, q
from test_go_reads import LOOP, function


class PeerScanTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.state = self.home / "state"
        self.state.mkdir(mode=0o700)

    def rendezvous(self, n):
        # Release contenders after publication, independent of host startup jitter.
        peers = q._quality_module("scan_peers")
        original = peers._claim
        barrier = threading.Barrier(n, timeout=3)

        def release(*args):
            barrier.wait()
            return original(*args)

        return patch.object(peers, "_claim", side_effect=release)

    def test_concurrent_edits_match_individual_results_with_fewer_launches(self):
        inputs = [JS + TLS + f"await Promise.all(urls{i}.map(url => fetch(url)));\n" for i in range(4)]
        inputs[1] += "eval(arg);\n"
        inputs[2] += "new Promise(async resolve => resolve(1));\n"
        files = []
        for i, source in enumerate(inputs):
            path = self.home / str(i) / "same.ts"
            path.parent.mkdir()
            path.write_text(source)
            files.append(path)

        def scan(path, state=None):
            return q._read_edit_scans([path], self.home, time.monotonic() + 5, state)[path]

        expected = [scan(path) for path in files]
        self.assertTrue(any(r.blocking for r in expected[1].rows))
        self.assertFalse(any(r.blocking for r in expected[0].rows))
        self.assertTrue(all(not s.issues and len(s.rows) >= 3 for s in expected))
        barrier = threading.Barrier(len(inputs), timeout=3)

        def concurrent(path):
            barrier.wait()
            return scan(path, self.state)

        with self.rendezvous(8), patch.object(q, "_run_scanner", wraps=q._run_scanner) as run, \
                ThreadPoolExecutor(4) as pool:
            actual = list(pool.map(concurrent, files))
        self.assertEqual(actual, expected)
        self.assertFalse(list(self.state.iterdir()))
        for analyzer in ("semgrep", "oxlint"):
            commands = [c.args[0] for c in run.call_args_list if Path(c.args[0][0]).name == analyzer]
            with self.subTest(analyzer=analyzer):
                self.assertGreater(len(commands), 0)
                self.assertLess(len(commands), len(files))

    def test_identical_snapshots_match_individual_scans_and_recover_from_bad_manifest(self):
        source = JS + TLS + "eval(arg);\n"
        paths = [self.home / f"worker{i}.ts" for i in range(3)]
        for path in paths:
            path.write_text(source)
        expected = q._read_edit_scans(paths[:1], self.home, time.monotonic() + 5)[paths[0]]
        self.assertTrue(any(row.blocking for row in expected.rows))
        self.assertFalse(expected.issues)
        original = q._semgrep_report

        def scan(path):
            return q._read_edit_scans([path], self.home, deadline, self.state)[path]

        def report(executable, inputs, *args, **kwargs):
            if corrupt and q._SCAN_DEADLINE.get() < deadline:
                return b'{"results":[],"errors":[],"paths":{"scanned":[]}}', ["/missing.ts"]
            return original(executable, inputs, *args, **kwargs)

        for corrupt in (False, True):
            deadline = time.monotonic() + 5
            with self.rendezvous(6), patch.object(q, "_semgrep_report", side_effect=report) as semgrep, \
                    patch.object(q, "_run_oxlint", wraps=q._run_oxlint) as lint, ThreadPoolExecutor(3) as pool:
                self.assertEqual(list(pool.map(scan, paths)), [expected] * 3)
            self.assertEqual(lint.call_count, 1)
            self.assertEqual(list(lint.call_args.args[0].values()), [source])
            self.assertEqual(semgrep.call_count, 4 if corrupt else 1)
            for call in semgrep.call_args_list:
                self.assertEqual(call.args[1], [source])
            self.assertFalse(list(self.state.iterdir()))

    def test_equal_groups_share_one_lint_but_changed_group_gets_its_own_report(self):
        groups = []
        for i in range(3):
            directory = self.home / str(i)
            directory.mkdir()
            paths = [directory / "a.ts", directory / "b.ts"]
            paths[0].write_text("eval(arg);" if i < 2 else "const ok = 1;")
            paths[1].write_text("new Promise(async resolve => resolve(1));")
            groups.append(paths)
        barrier = threading.Barrier(3, timeout=3)

        def scan(paths):
            barrier.wait()
            result = q._read_edit_scans(paths, self.home, time.monotonic() + 5, self.state)
            return [any(row.blocking for row in result[p].rows) for p in paths]

        with self.rendezvous(3), patch.object(q, "_run_scanner", wraps=q._run_scanner) as run, \
                ThreadPoolExecutor(3) as pool:
            self.assertEqual(list(pool.map(scan, groups)), [[True, False], [True, False], [False, False]])
        self.assertEqual(run.call_count, 2)

    def test_unparseable_peer_diagnostic_rechecks_single_snapshot(self):
        malformed = [{"code": "no-eval", "labels": [{"span": {"line": "unknown"}}]}]
        with patch.object(q, "_peer_result", return_value=json.dumps(malformed).encode()):
            path = self.home / "a.ts"
            path.write_text("eval(arg);")
            result = q._read_edit_scans([path], self.home, time.monotonic() + 5, self.state)[path]
        self.assertTrue(any(row.blocking for row in result.rows))
        self.assertFalse(result.issues)

    def test_go_same_path_different_scopes_consume_one_slot_and_keep_each_receipt(self):
        path = self.home / "db.go"
        path.write_text(function(LOOP))

        def scan(i):
            return q.capture_before(str(i), self.home, "operation", [path], state_root=self.state)

        with self.rendezvous(4), patch.object(q, "_database_scan_slot", wraps=q._database_scan_slot) as slot, \
                patch.object(q, "_scan_syntax_advice", return_value=([], set(), None)), \
                patch.object(q, "_semgrep_report", wraps=q._semgrep_report) as run, ThreadPoolExecutor(4) as pool:
            self.assertTrue(all(result.advisory is None for result in pool.map(scan, range(4))))
        self.assertEqual(len(list(self.state.glob("*.json"))), 4)
        self.assertEqual(slot.call_count, 1)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[1], [function(LOOP)])
        self.assertFalse(list(self.state.glob("*.lock")))

    def test_scanner_timeouts_preserve_recovery_and_never_report_clean_channels(self):
        def scan(path):
            return q._read_edit_scans([path], self.home, deadline, self.state)[path]

        def timeout(executable, inputs, *args, **kwargs):
            calls.append((len(inputs), kwargs["native"], q._SCAN_DEADLINE.get()))
            raise subprocess.TimeoutExpired("semgrep", 2)

        paths = [self.home / f"worker{i}.ts" for i in range(4)]
        for distinct in (True, False):
            for i, path in enumerate(paths):
                path.write_text(JS + TLS + f"await Promise.all(urls{i if distinct else 0}.map(url => fetch(url)));\n")
            calls = []
            deadline = time.monotonic() + 5
            with self.rendezvous(4), patch.object(q, "_semgrep_report", side_effect=timeout), \
                    patch.object(q, "_node_findings", return_value=[]), ThreadPoolExecutor(4) as pool:
                for result in pool.map(scan, paths):
                    self.assertEqual({issue.key for issue in result.issues},
                                     {"scanner:database-node", "scanner:semgrep-security"})
                    self.assertFalse(result.channels & {q._DB_CHANNEL, q._SEMGREP_SECURITY_CHANNEL})
            self.assertEqual(calls[0][:2], (4 if distinct else 1, True))
            self.assertLessEqual(calls[0][2], deadline - 2.8)
            self.assertCountEqual(calls[1:], [(1, True, deadline), (1, False, deadline)] * 4)
            self.assertFalse(list(self.state.iterdir()))

    def test_failed_shared_scan_rechecks_every_source_under_original_deadline(self):
        paths = [self.home / f"worker{i}.ts" for i in range(2)]
        for index, path in enumerate(paths):
            path.write_text("\n" * index + JS + TLS)
        deadlines = []
        original = q._semgrep_report
        deadline = time.monotonic() + 5

        def fail_group(executable, inputs, *args, **kwargs):
            deadlines.append((len(inputs), q._SCAN_DEADLINE.get()))
            if len(inputs) > 1:
                return b'{"results":[],"errors":[],"paths":{"scanned":[]}}', ["a", "b"]
            return original(executable, inputs, *args, **kwargs)

        def scan(path):
            return q._read_edit_scans([path], self.home, deadline, self.state)[path]

        with self.rendezvous(2), patch.object(q, "_semgrep_report", side_effect=fail_group), \
                patch.object(q, "_node_findings", return_value=[]), ThreadPoolExecutor(2) as pool:
            for result in pool.map(scan, paths):
                self.assertEqual({row.channel for row in result.rows}, {q._DB_CHANNEL, q._SEMGREP_SECURITY_CHANNEL})
                self.assertFalse(result.issues)
        self.assertEqual(deadlines[0][0], 2)
        self.assertLessEqual(deadlines[0][1], deadline - 2.8)
        self.assertEqual(deadlines[1:], [(1, deadline)] * 2)
