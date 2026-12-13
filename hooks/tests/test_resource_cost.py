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
