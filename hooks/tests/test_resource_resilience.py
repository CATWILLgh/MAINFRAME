"""Explicit lost cancellation and disabled transfer boundaries."""
import unittest
from test_code_quality import QUALITY as q

RUST = '''async fn run() {
    let result = tokio::time::timeout(limit, tokio::spawn(job())).await;
}'''
JAVA = '''class Service { void run() {
    while (true) {
        try { Thread.sleep(1000); } catch (InterruptedException ex) { continue; }
    }
} }'''
KOTLIN = '''import kotlinx.coroutines.CancellationException
suspend fun run() {
    try { fetch() } catch (e: CancellationException) {}
}'''
PHP = '''<?php
function run($url) {
    $ch = curl_init($url);
    curl_setopt($ch, CURLOPT_TIMEOUT, 0);
    $res = curl_exec($ch);
}'''


class ResourceResilienceTests(unittest.TestCase):
    def test_explicit_cancellation_and_timeout_losses(self):
        for suffix, source in [('.rs', RUST), ('.java', JAVA), ('.kt', KOTLIN), ('.php', PHP),
                               ('.php', PHP.replace('TIMEOUT', 'TIMEOUT_MS'))]:
            with self.subTest(suffix=suffix, text=source):
                hits = q._database_findings(source, suffix)
                self.assertEqual(len(hits), 1)
                self.assertIn(' resilience:', hits[0].label)
                self.assertFalse(hits[0].blocking)

    def test_no_assumption_about_other_deadlines_or_client_behavior(self):
        for suffix, source in [
            ('.rs', RUST.replace('tokio::spawn(job())', '&mut task')),
            ('.rs', 'mod tokio;\n' + RUST),
            ('.java', JAVA.replace('continue;', 'Thread.currentThread().interrupt(); return;')),
            ('.java', JAVA.replace('while (true)', 'while (running)')),
            ('.kt', KOTLIN.replace('kotlinx.coroutines', 'other')),
            ('.kt', KOTLIN.replace(') {}', ') { throw e }')),
            ('.php', PHP.replace('TIMEOUT, 0', 'TIMEOUT, 2')),
            ('.php', PHP.replace('curl_exec($ch)', 'curl_exec($other)')),
            ('.php', PHP.replace('$res =', 'configure($ch); $res =')),
        ]:
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))
