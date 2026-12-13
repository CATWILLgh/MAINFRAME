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
