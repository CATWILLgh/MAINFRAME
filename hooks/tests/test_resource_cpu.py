"""Static repeated work should be tied to the same loop and data."""
import unittest
from test_code_quality import QUALITY as q

RUST = '''fn parse(lines: Vec<String>) {
    for line in lines {
        let p = regex::Regex::new("x+").unwrap();
        consume(p, line);
    }
}'''
JAVA = '''import java.util.regex.Pattern;
class Parser { void parse() {
    for (String line : lines) {
        Pattern p = Pattern.compile("x+");
        consume(p, line);
    }
} }'''
KOTLIN = '''fun parse() {
    for (line in lines) {
        val p = Regex("x+")
        consume(p, line)
    }
}'''
PHP = '''<?php
function run(array $xs) {
    foreach ($xs as $v) {
        $n = array_search($v, $xs, true);
        consume($n);
    }
}'''


class ResourceCpuTests(unittest.TestCase):
    def test_literal_and_same_list_only(self):
        for suffix, source in [('.rs', RUST), ('.java', JAVA), ('.kt', KOTLIN), ('.php', PHP)]:
            with self.subTest(suffix=suffix):
                hits = q._database_findings(source, suffix)
                self.assertEqual(len(hits), 1)
                self.assertIn(' CPU:', hits[0].label)
                self.assertEqual(hits[0].channel, 'resource-cost')
                self.assertFalse(hits[0].blocking)

    def test_avoid_foreign_dynamic_and_single_pass_cases(self):
        for suffix, source in [
            ('.rs', RUST.replace('"x+"', 'line')),
            ('.rs', 'mod regex;\n' + RUST),
            ('.rs', RUST.replace('consume(p, line);', 'break;')),
            ('.java', JAVA.replace('java.util.regex', 'foreign')),
            ('.java', JAVA.replace('parse()', 'parse(Mock Pattern)')),
            ('.php', PHP.replace('<?php', '<?php use function Custom\\array_search;')),
            ('.java', JAVA.replace('"x+"', 'line')),
            ('.kt', KOTLIN.replace('x+', 'x$line')),
            ('.kt', 'import other.Regex\n' + KOTLIN),
            ('.php', PHP.replace('$xs, true', '$other, true')),
            ('.php', PHP.replace('consume($n);', 'return $n;')),
        ]:
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))
