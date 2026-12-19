"""Fresh permits cannot coordinate separate callers."""
import unittest
from test_code_quality import QUALITY as q

RUST = '''async fn run(url: String) {
    let gate = tokio::sync::Semaphore::new(1);
    let permit = gate.acquire().await?;
    let result = reqwest::get(url).await?;
}'''
JAVA = '''import java.util.concurrent.Semaphore;
import java.net.http.HttpClient;
class Service { void run(HttpClient client) {
    Semaphore gate = new Semaphore(1);
    gate.acquire();
    client.send(req, handler);
} }'''
KOTLIN = '''import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
suspend fun run() {
    return Semaphore(1).withPermit { client.send(req) }
}'''
PHP = '''<?php
function run($multi, $h) {
    curl_multi_add_handle($multi, $h);
    curl_multi_exec($multi, $running);
    return curl_multi_getcontent($h);
}'''


class ResourceDispatchTests(unittest.TestCase):
    def test_isolated_admission_and_completion(self):
        for suffix, source in [('.rs', RUST), ('.java', JAVA), ('.kt', KOTLIN), ('.php', PHP)]:
            with self.subTest(suffix=suffix):
                hits = q._database_findings(source, suffix)
                self.assertEqual(len(hits), 1)
                self.assertIn(' dispatch:', hits[0].label)
                self.assertFalse(hits[0].blocking)

    def test_no_assumption_about_shared_gates_and_confirmed_work(self):
        for suffix, source in [
            ('.rs', RUST.replace('gate.acquire', 'shared.acquire')),
            ('.rs', RUST.replace('new(1)', 'new(0)')),
            ('.rs', 'mod tokio;\n' + RUST),
            ('.java', JAVA.replace('concurrent.Semaphore', 'other.Semaphore')),
            ('.java', JAVA.replace('gate.acquire', 'other.acquire')),
            ('.kt', KOTLIN.replace('Semaphore(1)', 'gate')),
            ('.kt', KOTLIN.replace('kotlinx.coroutines', 'other')),
            ('.php', PHP.replace('getcontent($h)', 'getcontent($other)')),
            ('.php', PHP.replace('return curl', 'finish($multi); return curl')),
        ]:
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))
