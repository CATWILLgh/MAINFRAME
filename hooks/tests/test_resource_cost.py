"""Resource cost contracts across the installed quality entrypoint."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

RUST = """async fn job(pool: &sqlx::PgPool) {
    let a = pool.acquire().await?;
    let b = pool.acquire().await?;
}
"""
JAVA = """import java.net.http.HttpClient;
class Store { void run() {
    for (Request req : requests) {
        HttpClient client = HttpClient.newHttpClient();
        client.send(req, handler);
    }
} }
"""
KOTLIN = """import java.net.http.HttpClient
fun run() {
    for (req in requests) {
        val client = HttpClient.newHttpClient()
        client.send(req, handler)
    }
}
"""
PHP = """<?php
function run($urls) {
    $multi = curl_multi_init();
    foreach ($urls as $url) {
        $h = curl_init($url);
        curl_multi_add_handle($multi, $h);
    }
}
"""


class ResourceCostTests(unittest.TestCase):
    def test_removing_inline_comment_does_not_repeat_existing_advice(self):
        source = "Promise.all(xs.map(x => /* request */ fetch(x)));\n"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / "load.ts"
            args = ("scope", work, "remove-note")
            state = dict(state_root=work / "state")
            path.write_text(source)
            self.assertTrue(q._database_findings(source, ".ts"))
            q.capture_before(*args, [path], **state)
            path.write_text(source.replace("/* request */ ", ""))
            self.assertEqual(q.record_after(*args, **state), q.QualityResult())

    def test_review_key_preserves_literals_and_line_boundaries(self):
        def key(text):
            spans = []
            self.assertIsNotNone(q._scan_text(text, ".ts", spans))
            return q._review_key(text, spans)

        self.assertEqual(key("return /* note */ value;"), key("return value;"))
        self.assertEqual(key("return/* note */value;"), key("return value;"))
        self.assertEqual(key("run(/* a */value);"), key("run(value);"))
        self.assertEqual(key("return /* a */ /* b */ value;"), key("return value;"))
        self.assertNotEqual(key("a+/**/+b;"), key("a++b;"))
        self.assertNotEqual(key("return /* note\n */ value;"), key("return value;"))
        self.assertNotEqual(key("return '/* a */';"), key("return '/* b */';"))
        self.assertNotEqual(key("return 'a  b';"), key("return 'a b';"))
        self.assertNotEqual(key("return /* note */ x;"), key("return y;"))

    def test_installed_shapes_and_replay(self):
        for suffix, source in [('.rs', RUST), ('.java', JAVA), ('.kt', KOTLIN), ('.php', PHP)]:
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp).resolve()
                path = work / ('example' + suffix)
                state = dict(state_root=work / 'state')
                args = ('scope', work, 'op')
                q.capture_before(*args, [path], **state)
                path.write_text(source)
                post = q.record_after(*args, **state)
                self.assertIn('concurrency:', post.advisory or '')
                self.assertFalse(q.record_after(*args, **state).advisory)
                self.assertEqual(q.check_completion('scope', work, **state), q.QualityResult())

    def test_transfers_bounds_and_other_clients(self):
        for suffix, source in [
            ('.rs', RUST.replace('let b', 'drop(a); let b')),
            ('.rs', RUST.replace('let b = pool', 'let b = other')),
            ('.rs', RUST.replace('sqlx::PgPool', 'other::PgPool')),
            ('.java', JAVA.replace('java.net.http', 'other')),
            ('.kt', KOTLIN.replace('client.send', 'other.send')),
            ('.php', PHP.replace('$h =', 'if ($n > 8) break; $h =')),
            ('.php', PHP.replace('$multi,', '$other,')),
        ]:
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))

    def test_native_pass_is_shared_with_db_and_old_snapshots_do_not_gain_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            path = work / 'job.rs'
            path.write_text(RUST.replace('let a', 'let _ = pool.begin().await?; let a'))
            with patch.object(q, '_run_scanner', wraps=q._run_scanner) as run:
                scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertEqual(sum('--experimental' in c.args[0] for c in run.call_args_list), 1)
            self.assertEqual({row.channel for row in scan.rows if 'Rust ' in row.label},
                             {q._DB_CHANNEL, 'resource-cost'})
            state = dict(state_root=work / 'state')
            args = ('scope', work, 'upgrade')
            with patch.object(q, '_COST_CHANNEL', 'older-cost'):
                q.capture_before(*args, [path], **state)
            path.write_text(path.read_text() + '\n')
            self.assertNotIn('concurrency:', q.record_after(*args, **state).advisory or '')

    def test_out_of_budget_cost_is_silent_and_never_credits_an_unchecked_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(q, '_python_findings', return_value=[]):
            work = Path(tmp).resolve()
            path = work / 'job.py'
            code = 'ids = list(items)\nfor i in ids: n = ids.count(i)\n'
            self.assertTrue(q._database_findings(code, '.py'))
            for padding in ('\n' * 8_000, '#' + 'x' * 128_000):
                path.write_text(code + padding)
                scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
                self.assertFalse(scan.issues)
                self.assertIn(q._DB_CHANNEL, scan.channels)
                self.assertNotIn(q._COST_CHANNEL, scan.channels)
                args = ('scope', work, str(len(padding)))
                state = dict(state_root=work / 'state')
                q.capture_before(*args, [path], **state)
                path.write_text(code)
                self.assertNotIn('Python CPU:', q.record_after(*args, **state).advisory or '')

    def test_cost_admission_once_and_only_relevant_rules(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(q, '_node_findings', return_value=[]):
            work = Path(tmp).resolve()
            path = work / 'job.ts'
            path.write_text('await Promise.all(urls.map(url => fetch(url)));\n')
            cost = q._quality_module('node_cost')
            with patch.object(cost, 'candidate', wraps=cost.candidate) as check, \
                 patch.object(q._database_module('node'), 'rules_for', return_value=([], {})) as db, \
                 patch.object(q, '_semgrep_findings', return_value=[]) as run:
                scan = q._read_edit_scans([path], work, time.monotonic() + 5)[path]
            self.assertFalse(scan.issues)
            run.assert_called_once()
            check.assert_called_once()
            db.assert_not_called()

    def test_native_results_over_budget_are_rejected_before_parsing(self):
        def oversized(command, **options):
            self.assertIs(options["stderr"], q.subprocess.PIPE)
            options["stdout"].write(b" " * q.MAX_FILE_BYTES + b'{"results":[]}')
            return q.subprocess.CompletedProcess(command, 0)
        with patch.object(q.subprocess, "run", side_effect=oversized), \
             patch.object(q, "_parse_semgrep_findings") as parse:
            with self.assertRaisesRegex(ValueError, "output exceeds"):
                q._database_findings(RUST, '.rs')
            parse.assert_not_called()
