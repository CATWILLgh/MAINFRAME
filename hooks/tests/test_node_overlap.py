"""One bounded Oxlint invocation can overlap independent security analysis."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_database_advice import JS, TLS, q


class NodeOverlapTests(unittest.TestCase):
    def test_literal_filter_avoids_security_patterns_only_when_both_tokens_are_absent(self):
        with patch.object(q.re, "search", side_effect=AssertionError):
            self.assertFalse(q._semgrep_candidate("export const answer = 42;"))
        self.assertTrue(q._semgrep_candidate("require('node:child_process')\n  .execSync('cmd')"))
        self.assertTrue(q._semgrep_candidate("rejectUnauthorized\n : false"))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "source.ts"
        self.deadline = time.monotonic() + 5

    def scan(self, source):
        self.path.write_text(source)
        return q._read_edit_scans([self.path], self.root, self.deadline, self.root)[self.path]

    def test_overlap_preserves_deadline_and_emission_order(self):
        for source in (TLS, JS + TLS):
            barrier = threading.Barrier(2, timeout=1)
            deadlines = []

            def observe(channel):
                def scan(*args, **kwargs):
                    deadlines.append(q._SCAN_DEADLINE.get())
                    barrier.wait()
                    return [q._occurrence(channel, 1, "scanner", "code", channel=channel)]
                return scan

            with self.subTest(source=source), patch.object(q, "_node_findings", observe("oxlint")), \
                 patch.object(q, "_semgrep_findings", observe("semgrep")):
                result = self.scan(source)
                self.assertEqual([r.label for r in result.rows], ["oxlint", "semgrep"])
                self.assertFalse(result.issues)
                self.assertEqual(deadlines, [self.deadline] * 2)

    def test_thread_creation_failure_preserves_both_checks_once(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("busy")), \
             patch.object(q, "_node_findings", side_effect=RuntimeError("offline")) as ox, \
             patch.object(q, "_semgrep_findings", return_value=[]) as sg:
            result = self.scan(JS + TLS)
            ox.assert_called_once()
            sg.assert_called_once()
            self.assertEqual([i.key for i in result.issues], ["scanner:node-security"])
            self.assertIn(q._SEMGREP_SECURITY_CHANNEL, result.channels)

    def test_independent_failures_retain_both_notices(self):
        with patch.object(q, "_node_findings", side_effect=RuntimeError("offline")), \
             patch.object(q, "_semgrep_security_findings", side_effect=RuntimeError("offline")):
            result = self.scan(TLS)
            self.assertEqual([i.key for i in result.issues],
                             ["scanner:node-security", "scanner:semgrep-security"])
            self.assertFalse(result.channels & {q._NODE_SECURITY_CHANNEL, q._SEMGREP_SECURITY_CHANNEL})

    def test_no_thread_for_plain_node_source(self):
        with patch.object(threading.Thread, "start") as start, patch.object(q, "_node_findings", return_value=[]):
            self.scan("export const scope = 1;\n")
            start.assert_not_called()

    def test_cold_concurrent_peer_loads_execute_once(self):
        from concurrent.futures import ThreadPoolExecutor
        import importlib.machinery
        import runpy
        quality = runpy.run_path(q.__file__)
        loader = importlib.machinery.SourceFileLoader
        execute = loader.exec_module
        started = threading.Event()
        concurrent = threading.Event()
        calls = []

        def observe(self, module):
            if self.path.endswith("/scan_peers.py"):
                calls.append(module)
                started.set()
                concurrent.wait(0.1)
            return execute(self, module)

        def second():
            if not started.wait(2):
                raise AssertionError("first loader did not start")
            concurrent.set()
            return quality["_quality_module"]("scan_peers")

        with patch.object(loader, "exec_module", observe), ThreadPoolExecutor(2) as pool:
            later = pool.submit(second)
            first = quality["_quality_module"]("scan_peers")
            self.assertIs(later.result(), first)
        self.assertEqual(len(calls), 1)
