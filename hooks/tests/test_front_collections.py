"""Repeated front removal needs the same typed collection and loop."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


RUST = '''fn drain(mut queue: Vec<String>) {
    while !queue.is_empty() {
        let item = queue.remove(0);
        consume(item);
    }
}'''
JAVA = '''import java.util.ArrayList;
class Drain { void drain(ArrayList<String> queue) {
    while (!queue.isEmpty()) {
        String item = queue.remove(0);
        consume(item);
    }
} }'''
KT = '''import java.util.ArrayList
fun drain(queue: ArrayList<String>) {
    while (queue.isNotEmpty()) {
        val item = queue.removeAt(0)
        consume(item)
    }
}'''
PHP = '''<?php
function drain(array $queue) {
    while (!empty($queue)) {
        $item = array_shift($queue);
        consume($item);
    }
}'''
CASES = ((".rs", RUST, "Rust"), (".java", JAVA, "Java"), (".kt", KT, "Kotlin"), (".php", PHP, "PHP"))


class FrontCollectionTests(unittest.TestCase):
    def test_typed_queue_drain(self):
        for suffix, source, language in CASES:
            with self.subTest(suffix=suffix), patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
                hits = q._database_findings(source, suffix)
                self.assertEqual(len(hits), 1)
                self.assertTrue(hits[0].label.startswith(language + " CPU:"))
                self.assertEqual(hits[0].channel, q._FRONT_CHANNEL)
                self.assertEqual(hits[0].line, 3 if suffix == ".rs" else 4)
                self.assertFalse(hits[0].blocking)
                run.assert_called_once()

    def test_direct_and_inline_removal(self):
        for suffix, source, _ in CASES:
            lines = source.splitlines()
            start = next(i for i, line in enumerate(lines) if "item =" in line)
            call = lines[start].split(" = ")[1].rstrip(";")
            for body in (call, f"consume({call})"):
                with self.subTest(suffix=suffix, body=body):
                    lines[start:start+2] = [body + ("" if suffix == ".kt" else ";"), ""]
                    hits = q._database_findings("\n".join(lines), suffix)
                    self.assertEqual([row.line for row in hits], [start + 1])

    def test_wrong_type_or_shadowed_name(self):
        for suffix, source in (
            (".rs", RUST.replace("Vec<", "other::Vec<")),
            (".rs", "use other::Vec;\n" + RUST),
            (".rs", RUST.replace("while", "let mut queue = custom(); while")),
            (".java", JAVA.replace("java.util", "other.util")),
            (".java", JAVA.replace("import java.util.ArrayList;", "/*\nimport java.util.ArrayList;\n*/")),
            (".java", JAVA.replace("ArrayList<String>", "LinkedList<String>")),
            (".kt", KT.replace("java.util", "other.util")),
            (".kt", KT.replace("import java.util.ArrayList", "/*\nimport java.util.ArrayList\n*/")),
            (".kt", KT.replace("fun drain", "class ArrayList<T>\nfun drain")),
            (".php", PHP.replace("array $queue", "$queue")),
            (".php", PHP.replace("while", "$queue = other(); while")),
            (".php", PHP.replace("$item", "$queue")),
            (".php", PHP.replace("consume($item);", "if ($done) break;")),
            (".rs", RUST.replace("consume(item);", "if done { return; }")),
            (".java", JAVA.replace("consume(item);", "queue.clear();")),
            (".kt", KT.replace("consume(item)", "if (done) return")),
            (".php", PHP.replace("<?php", "<?php namespace custom;")),
        ):
            with self.subTest(source=source):
                self.assertFalse(q._database_findings(source, suffix))

    def test_not_draining_or_early_exit(self):
        for suffix, source, _ in CASES:
            for other in (
                source.replace("queue.remove", "other.remove").replace("array_shift($queue)", "array_shift($other)"),
                source.replace("consume(item)", "break").replace("consume($item)", "break"),
            ):
                with self.subTest(source=other):
                    self.assertFalse(q._database_findings(other, suffix))

    def test_jvm_requeue_is_not_a_drain_but_a_different_consumer_is(self):
        for suffix, source in ((".java", JAVA), (".kt", KT)):
            lines = source.splitlines()
            removal = lines[3].split(" = ")[1].rstrip(";")
            end = ";" if suffix == ".java" else ""
            for consumer, hits in (("queue.add", 0), ("output.add", 1)):
                assigned = source.replace("consume(item)", f"{consumer}(item)")
                inline = "\n".join([*lines[:3], f"        {consumer}({removal}){end}", *lines[5:]])
                for code in (assigned, inline):
                    with self.subTest(code=code):
                        self.assertEqual(len(q._database_findings(code, suffix)), hits)

    def test_php_import_alias_can_replace_array_shift(self):
        for binding in (r"use Vendor\{function replace as array_shift};",
                        r"USE FUNCTION Vendor\replace AS array_shift;"):
            with self.subTest(binding=binding):
                self.assertEqual(q._database_findings(PHP.replace("<?php", "<?php\n" + binding), ".php"), [])

    def test_non_front_operations_do_not_start_semgrep(self):
        with patch.object(q, "_run_scanner", side_effect=AssertionError("unexpected scanner")):
            for suffix, source, _ in CASES:
                other = source.replace("remove(0)", "remove(1)").replace("removeAt(0)", "removeAt(1)")
                self.assertFalse(q._database_findings(other.replace("array_shift", "array_pop"), suffix))
