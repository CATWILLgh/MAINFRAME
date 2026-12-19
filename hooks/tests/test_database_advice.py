"""Contracts shared by the database companions and Desktop callbacks."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

PY = 'import sqlite3\n\ndef connect(path):\n    sqlite3.connect(path)\n'
JS = """import { Pool } from 'pg';
const pool = new Pool();
async function leak() {
  await pool.connect();
}
"""
TLS = "const agent = new https.Agent({ rejectUnauthorized: false });\n"


class DatabaseAdviceTests(unittest.TestCase):
    def test_python_add_move_replay_and_fix_without_external_analyzer(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(q, "_python_findings", return_value=[]), \
             patch.object(q, "_run_scanner", side_effect=AssertionError("unexpected external process")):
            root = Path(temp).resolve()
            work = root / 'project'
            work.mkdir()
            path = work / 'store.py'
            state = dict(state_root=root / "state")
            for n, source in enumerate((PY, "\n" + PY, PY.replace("    sqlite", "    return sqlite"))):
                args = ('scope', work, str(n))
                q.capture_before(*args, [path], **state)
                path.write_text(source)
                note = q.record_after(*args, **state).advisory or ""
                self.assertEqual(note.count("Python DB resource:"), int(n == 0))
                self.assertNotIn("sqlite3.connect", note)
                self.assertEqual(q.record_after(*args, **state), q.QualityResult())
                self.assertEqual(q.check_completion("scope", work, **state), q.QualityResult())

    def test_node_security_and_database_use_one_pass(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(q, "_node_findings", return_value=[]), \
             patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            work = Path(temp).resolve()
            path = work / 'index.mts'
            path.write_text(JS + TLS)
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertFalse(scan.issues)
            self.assertEqual(run.call_count, 1)
            self.assertEqual({row.channel for row in scan.rows}, {q._SEMGREP_SECURITY_CHANNEL, q._DB_CHANNEL})
            self.assertFalse(any(row.blocking for row in scan.rows))

    def test_saturated_database_slots_do_not_starve_existing_security_review(self):
        from contextlib import ExitStack
        import hashlib
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack, \
             patch.object(q, "_node_findings", return_value=[]):
            work = Path(temp).resolve()
            path = work / 'index.ts'
            path.write_text(JS + TLS)
            for i in range(8):
                name = hashlib.sha256(f"go-db-slot:{i}".encode()).hexdigest()[:32] + ".json.lock"
                self.assertTrue(stack.enter_context(q._try_claim(work / name, lease=False)))
            with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
                scan = q._read_edit_scans([path], work, time.monotonic() + 2, work)[path]
            self.assertEqual(run.call_count, 1)
            self.assertIn("--experimental", run.call_args.args[0])
            self.assertTrue(any("TLS verification disabled" in row.label for row in scan.rows))
            self.assertNotIn(q._DB_CHANNEL, scan.channels)
            self.assertEqual([issue.key for issue in scan.issues], ["scanner:database-node"])

    def test_missing_companion_does_not_remove_existing_security_finding(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(q, "_node_findings", return_value=[]), \
             patch.object(q, "_database_module", side_effect=FileNotFoundError):
            work = Path(temp).resolve()
            path = work / 'index.ts'
            path.write_text(JS + TLS)
            scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertIn(q._SEMGREP_SECURITY_CHANNEL, scan.channels)
            self.assertNotIn(q._DB_CHANNEL, scan.channels)
            self.assertTrue(any("TLS verification disabled" in row.label for row in scan.rows))

    def test_slot_recreated_between_observation_and_open_has_one_cleanup_owner(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve() / "scan.lock"
            path.mkdir()
            real_open = q.os.open

            def recreate(name, flags):
                # The previous worker released its slot and another recreated
                # the directory but has not flocked it yet.
                path.rename(path.with_suffix(".old"))
                path.mkdir()
                return real_open(name, flags)

            with patch.object(q.os, "open", side_effect=recreate):
                with q._try_claim(path, lease=False) as acquired:
                    self.assertTrue(acquired)
            self.assertFalse(path.exists())

    def test_short_contention_keeps_both_node_checks_in_one_pass(self):
        from contextlib import contextmanager
        attempts = 0

        @contextmanager
        def busy_then_available(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            yield attempts > 8

        with tempfile.TemporaryDirectory() as temp, patch.object(q, "_node_findings", return_value=[]), \
             patch.object(q, "_try_claim", busy_then_available), \
             patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            work = Path(temp).resolve()
            path = work / 'index.ts'
            path.write_text(JS + TLS)
            scan = q._read_edit_scans([path], work, time.monotonic() + 5, work)[path]
            self.assertFalse(scan.issues)
            self.assertEqual({row.channel for row in scan.rows}, {q._SEMGREP_SECURITY_CHANNEL, q._DB_CHANNEL})
            self.assertEqual(run.call_count, 1)

    def test_security_only_uses_one_native_pass_for_both_rules_across_dialects(self):
        source = (TLS + 'child_process.execSync(`echo ${value}`);\n'
                  '// child_process.execSync(`echo ${value}`);\n'
                  'const safe = new https.Agent({ rejectUnauthorized: true });\n')
        for suffix in sorted(q._NODE_EXTENSIONS):
            with self.subTest(suffix=suffix), patch.object(q, '_run_scanner', wraps=q._run_scanner) as run:
                rows = q._semgrep_security_findings(source, suffix)
                self.assertEqual(sorted(row.line for row in rows), [1, 2])
                self.assertEqual({row.label for row in rows}, set(q._SEMGREP_LABELS.values()))
                self.assertTrue(all(not row.blocking and row.channel == q._SEMGREP_SECURITY_CHANNEL for row in rows))
                run.assert_called_once()
                self.assertIn('--experimental', run.call_args.args[0])

    def test_native_security_failure_can_use_legacy_parser_inside_remaining_budget(self):
        with patch.object(q, '_semgrep_findings', side_effect=[RuntimeError('unsupported'), ['tls']]) as run:
            self.assertEqual(q._semgrep_security_findings(TLS, '.ts'), ['tls'])
        self.assertEqual([call.kwargs['native'] for call in run.call_args_list], [True, False])

    def test_failed_combined_pass_has_only_one_security_recovery(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(q, "_node_findings", return_value=[]), \
             patch.object(q, "_semgrep_findings", side_effect=RuntimeError("failed")) as scan:
            work = Path(temp).resolve()
            path = work / "index.ts"
            path.write_text(JS + TLS)
            result = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertEqual([call.kwargs["native"] for call in scan.call_args_list], [True, False])
            self.assertEqual({issue.key for issue in result.issues},
                             {"scanner:database-node", "scanner:semgrep-security"})

    def test_standalone_security_shares_capacity_but_survives_saturation(self):
        for error in (None, q._ScanBudgetExpired("saturated"), PermissionError("lock")):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as temp, \
                 patch.object(q, "_node_findings", return_value=[]), \
                 patch.object(q, "_database_scan_slot", wraps=q._database_scan_slot) as slot, \
                 patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
                if error:
                    slot.side_effect = error
                work = Path(temp).resolve()
                path = work / "security.ts"
                path.write_text(TLS)
                result = q._read_edit_scans([path], work, time.monotonic() + 5, work)[path]
                self.assertFalse(result.issues)
                self.assertEqual(len(result.rows), 1)
                slot.assert_called_once_with(work, reserve=0.8)
                run.assert_called_once()
                self.assertIn("--experimental", run.call_args.args[0])

    def test_scoped_node_pressure_releases_after_failure_and_preserves_budget(self):
        from contextlib import ExitStack
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            root = Path(temp).resolve()
            work = root / "work"
            work.mkdir()
            path = work / "one.ts"
            args = ("scope", work, "node")
            q.capture_before(*args, [path], state_root=root)
            path.write_text("debugger;\n")
            deadline = time.monotonic() + 5
            for _ in range(10):
                stack.enter_context(q._node_edit_slot(root, [path], deadline))
            self.assertEqual(len(list(root.glob("*.json.lock"))), 10)
            # Saturation must still scan with the original deadline.
            clock = [100.0]
            def advance(delay):
                clock[0] += delay

            with patch.object(q.time, "monotonic", side_effect=lambda: clock[0]), \
                 patch.object(q.time, "sleep", side_effect=advance), \
                 patch.object(q, "_run_oxlint", return_value={"diagnostics": []}) as lint, \
                 patch.object(q, "_read_edit_scans", wraps=q._read_edit_scans) as scans:
                note = q.record_after(*args, state_root=root)
                self.assertIn("debugger", note.advisory or "")
                lint.assert_called_once()
                self.assertEqual(scans.call_args.args[2], 105.0)
                self.assertAlmostEqual(clock[0], 102.0)
                for paths in ([work / "x.py"], [path, work / "y.ts"]):
                    with q._node_edit_slot(root, paths, clock[0] + 5):
                        self.assertAlmostEqual(clock[0], 102.0)
            stack.close()
            with self.assertRaisesRegex(RuntimeError, "scanner"):
                with q._node_edit_slot(root, [path], deadline):
                    raise RuntimeError("scanner")
            self.assertFalse(list(root.glob("*.lock")))

    def test_node_admission_error_allows_work_but_does_not_retry_scanner_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / "one.ts"
            deadline = time.monotonic() + 5
            with patch.object(q, "_try_claim", side_effect=PermissionError("slot")):
                with q._node_edit_slot(root, [path], deadline):
                    pass
            with self.assertRaisesRegex(OSError, "scanner"):
                with q._node_edit_slot(root, [path], deadline):
                    raise OSError("scanner")
            self.assertFalse(list(root.glob("*.lock")))

    def test_foreign_content_in_a_slot_cannot_discard_blocking_results(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(q, "_node_findings", return_value=[]):
            root = Path(temp).resolve()
            work = root / "work"
            work.mkdir()
            path = work / "one.ts"
            args = ("scope", work, "node")
            q.capture_before(*args, [path], state_root=root)
            path.write_text("debugger;\n")
            index = (q.os.getpid() + 1) % 10
            name = q.hashlib.sha256(f"node-edit:{index}".encode()).hexdigest()[:32]
            slot = root / f"{name}.json.lock"
            slot.mkdir()
            marker = slot / "foreign"
            marker.touch()
            note = q.record_after(*args, state_root=root)
            self.assertIn("debugger", note.advisory or "")
            self.assertTrue(marker.exists())
            self.assertIn("debugger", q.check_completion("scope", work, state_root=root).block_reason or "")
