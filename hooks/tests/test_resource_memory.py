"""One-pass whole-file reads and repeated copies."""
import unittest
from test_code_quality import QUALITY as q

RUST = '''fn run(path: &str) {
    for line in std::fs::read_to_string(path)?.lines() { consume(line); }
}'''
JAVA = '''import java.nio.file.Files;
class Job { void run() {
    for (String line : Files.readAllLines(path)) { consume(line); }
} }'''
KOTLIN = '''import java.io.File
fun run(file: File) {
    for (line in file.readLines()) { consume(line) }
}'''
PHP = '''<?php
function run(array $parts) {
    $out = [];
    foreach ($parts as $part) { $out = array_merge($out, $part); }
    return $out;
}'''


class ResourceMemoryTests(unittest.TestCase):
    def test_direct_data_only(self):
        for suffix, source in [('.rs', RUST), ('.java', JAVA), ('.kt', KOTLIN), ('.php', PHP)]:
            with self.subTest(suffix=suffix):
                hits = q._database_findings(source, suffix)
                self.assertEqual(len(hits), 1)
                self.assertIn(' memory:', hits[0].label)
                self.assertEqual(hits[0].channel, 'resource-cost')
                self.assertFalse(hits[0].blocking)

    def test_no_assumption_about_other_sources_or_snapshots(self):
        for suffix, source in [
            ('.rs', RUST.replace('std::fs', 'app::fs')),
            ('.rs', 'mod std;\n' + RUST),
            ('.java', JAVA.replace('java.nio.file', 'other')),
            ('.java', JAVA.replace('path)', 'path).subList(1, 3)')),
            ('.kt', KOTLIN.replace('java.io', 'other')),
            ('.kt', KOTLIN.replace('file.readLines', 'other.readLines')),
            ('.php', PHP.replace('$out, $part', '$other, $part')),
            ('.php', PHP.replace('$out, $part', '$out, $fixed')),
            ('.php', PHP.replace('$part);', '$part); snapshot($out);')),
        ]:
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))
