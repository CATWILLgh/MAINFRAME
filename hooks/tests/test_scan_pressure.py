"""Controlled admission pressure, without CPU load or real sleeps."""
from contextlib import contextmanager
import errno
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_database_advice import JS, TLS, q


class ScanPressureTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.now = 0.0
        self.enterContext(patch.object(q, "time", SimpleNamespace(
            monotonic=lambda: self.now, sleep=self.advance, time=q.time.time)))

    def advance(self, seconds):
        self.now += seconds

    def test_stalled_shared_oxlint_preserves_individual_recovery_time(self):
        path = self.home / "service.ts"
        path.write_text("eval(input);")
        peers = q._quality_module("scan_peers")

        def exchange(scope, deadline, tool, profile, text, submit):
            return submit([text, "const ok = 1;"])[0]

        def scan(command, **options):
            grouped = "source0.ts" in command
            calls.append((grouped, options["timeout"]))
            duration = slow if grouped else direct
            self.advance(min(duration, options["timeout"]))
            if duration > options["timeout"]:
                raise subprocess.TimeoutExpired(command, options["timeout"])
            name = "source0.ts" if grouped else "source.ts"
            row = dict(code="no-eval", filename=name, message="eval", labels=[dict(span=dict(line=1))])
            report = dict(number_of_files=2 if grouped else 1, diagnostics=[row])
            return subprocess.CompletedProcess(command, 1, q.json.dumps(report))

        # A 2 s shared launch would lose the 3.2 s recovery case.
        for start, slow, direct in ((0, .95, .1), (0, 1.25, .1), (0, 4, 3.2), (1.4, 4, 2.8), (1.4, 4, 4)):
            self.now = start
            calls = []
            with self.subTest(start=start, slow=slow, direct=direct), patch.object(peers, "exchange", exchange), \
                    patch.object(q.shutil, "which", return_value="/tools/oxlint"), \
                    patch.object(q.subprocess, "run", scan):
                result = q._read_edit_scans([path], self.home, 5, self.home, after_edit=True)[path]
                self.assertEqual([shared for shared, _ in calls], [True] if slow < 1 else [True, False])
                self.assertAlmostEqual(calls[0][1], .75 if start else 1)
                if len(calls) == 2:
                    self.assertAlmostEqual(calls[1][1], peers.RESERVE if start else 4)
                if direct == 4:
                    self.assertAlmostEqual(self.now, 5)
                    self.assertEqual([issue.key for issue in result.issues], ["scanner:node-security"])
                    self.assertTrue(result.channels.isdisjoint(
                        {q._NODE_SECURITY_CHANNEL, q._NODE_CORRECTNESS_CHANNEL, q._SYNTAX_CHANNEL}))
                    continue
                self.assertFalse(result.issues)
                self.assertEqual([(r.line, r.blocking) for r in result.rows], [(1, True)])

    def test_release_outside_last_pair_is_claimed_before_reserve(self):
        for capacity, name in ((8, "go-db-slot"), (10, "node-edit")):
            calls = []
            self.now = 0

            @contextmanager
            def claim(path, *, lease):
                self.assertFalse(lease)
                calls.append(path)
                # The last slot from the initial sweep frees shortly before cutoff.
                yield self.now >= 0.045 and path == calls[capacity - 1]

            with patch.object(q, "_try_claim", claim):
                with q._scan_slot(self.home, name, capacity, 0.061) as acquired:
                    self.assertTrue(acquired)
            self.assertLess(self.now, 0.061)
            self.assertLessEqual(len(calls), 2 * capacity + 2)

    def test_descheduled_peer_does_not_start_inside_reserved_window(self):
        @contextmanager
        def delayed(*args, **kwargs):
            self.now = 1.8
            yield True

        with patch.object(q, "_try_claim", delayed):
            with q._scan_slot(self.home, "go-db-slot", 8, 1.75) as acquired:
                self.assertFalse(acquired)

    def test_busy_shared_scan_does_not_reserve_security_recovery_twice(self):
        @contextmanager
        def slot(state, group, capacity, deadline):
            self.now = min(deadline, 1.35)
            yield self.now < deadline

        def exchange(scope, deadline, tool, profile, text, submit):
            return submit([text, text + "\n"])[0]

        peers = q._quality_module("scan_peers")
        scope = q._ScanScope(self.home, self.home, True, False)
        token = q._PEER_SCOPE.set(scope)
        self.addCleanup(q._PEER_SCOPE.reset, token)
        limit = q._SCAN_DEADLINE.set(5)
        self.addCleanup(q._SCAN_DEADLINE.reset, limit)
        calls = []

        def report(executable, inputs, *args, **kwargs):
            calls.append((len(inputs), q._SCAN_DEADLINE.get()))
            paths = ["/source0.ts", "/source1.ts"]
            return b'{"results":[],"errors":[],"paths":{"scanned":["/source0.ts","/source1.ts"]}}', paths

        with patch.object(peers, "exchange", exchange), patch.object(q, "_scan_slot", slot), \
                patch.object(q, "_semgrep_report", report):
            self.assertEqual(q._database_findings(JS + TLS, ".ts", self.home), [])
        self.assertEqual(calls, [(2, 2)])
        self.assertEqual(q._SCAN_DEADLINE.get(), 5)

    def test_launch_pressure_preserves_standard_recovery_for_incompatible_native_cli(self):
        path = self.home / "service.ts"
        path.write_text(JS + TLS)
        launch = subprocess.Popen
        modes = []

        def busy(command, **options):
            modes.append("--experimental" in command)
            if len(modes) == 1:
                raise BlockingIOError(errno.EAGAIN, "could not start")
            if "--experimental" in command:
                raise RuntimeError("unsupported native CLI")
            return launch(command, **options)

        with patch.object(q, "_node_findings", return_value=[]), \
                patch.object(q.subprocess, "Popen", side_effect=busy):
            scan = q._read_edit_scans([path], self.home, 5)[path]
        self.assertEqual(modes, [True, False])
        self.assertEqual([issue.key for issue in scan.issues], ["scanner:database-node"])
        self.assertNotIn(q._DB_CHANNEL, scan.channels)
        self.assertEqual([(row.channel, row.line) for row in scan.rows], [(q._SEMGREP_SECURITY_CHANNEL, 6)])

    def test_late_combined_success_retains_all_results_without_hedging(self):
        path = self.home / "service.ts"
        path.write_text(JS + TLS + "await Promise.all(urls.map(url => fetch(url)));\n")
        launch = q._run_semgrep
        timeouts = []

        @contextmanager
        def slot(state, group, capacity, deadline):
            self.now = deadline - 0.01
            yield True

        def late(command, **options):
            timeouts.append(options["timeout"])
            # Simulate the late return without imposing a subsecond CI cutoff.
            result = launch(command, **{**options, "timeout": 5})
            self.now = 4.99
            return result

        with patch.object(q, "_scan_slot", slot), patch.object(q, "_run_semgrep", late), \
                patch.object(q, "_node_findings", return_value=[]), patch.object(q, "_peer_result", return_value=None):
            scan = q._read_edit_scans([path], self.home, 5, self.home)[path]
        self.assertEqual(len(timeouts), 1)
        self.assertAlmostEqual(timeouts[0], 0.81)
        self.assertFalse(scan.issues)
        self.assertEqual(sorted(row.line for row in scan.rows), [4, 6, 7])

    def test_slow_late_batch_restores_original_budget_for_full_individual_scan(self):
        path = self.home / "service.ts"
        path.write_text(JS + TLS + "await Promise.all(urls.map(url => fetch(url)));\n")
        launch = q._run_semgrep
        calls = []

        @contextmanager
        def slot(state, group, capacity, deadline):
            self.now = max(self.now, min(deadline, 1.35))
            yield self.now < deadline

        def exchange(scope, deadline, tool, profile, text, submit):
            return submit([text, text + "\n"])[0]

        def delayed(command, **options):
            calls.append((q._SCAN_DEADLINE.get(), options["timeout"]))
            if options["timeout"] < 0.7:
                self.advance(options["timeout"])
                raise subprocess.TimeoutExpired(command, options["timeout"])
            self.advance(0.7)
            return launch(command, **options)

        peers = q._quality_module("scan_peers")
        with patch.object(peers, "exchange", exchange), patch.object(q, "_scan_slot", slot), \
                patch.object(q, "_run_semgrep", delayed), patch.object(q, "_node_findings", return_value=[]):
            scan = q._read_edit_scans([path], self.home, 5, self.home)[path]
        self.assertEqual(len(calls), 2)
        self.assertAlmostEqual(calls[0][1], 0.65)
        self.assertEqual(calls[0][0], 2)
        self.assertEqual(calls[1], (5, 2))
        self.assertAlmostEqual(self.now, 2.7)
        self.assertFalse(scan.issues)
        self.assertEqual(sorted(row.line for row in scan.rows), [4, 6, 7])
