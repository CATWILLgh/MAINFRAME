"""Repeated tail copies through the shared native cost scan."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


GO = """package queue
func drain(queue, other []int) {
    for len(queue) > 0 {
        consume(queue[0])
        copy(queue, queue[1:])
        queue = queue[:len(queue)-1]
    }
}
"""
NODE = """let queue = [...items];
while (queue.length) {
    consume(queue[0]);
    queue = queue.slice(1);
}
"""


class FrontCopyTests(unittest.TestCase):
    def check_sites(self, source, suffix, expected):
        rows = q._database_findings(source, suffix)
        self.assertEqual(sorted(row.line for row in rows), expected)
        label = "Go memory:" if suffix == ".go" else "Node memory:"
        for row in rows:
            self.assertTrue(row.label.startswith(label))
            self.assertEqual(row.channel, q._FRONT_CHANNEL)
            self.assertFalse(row.blocking)

    def test_go_same_slice_through_copy_and_shrink(self):
        self.check_sites(GO, ".go", [5])
        self.check_sites(GO.replace("consume(queue[0])", ""), ".go", [5])
        for before, after in (("len(queue) >", "len(other) >"), ("queue[1:]", "other[1:]"),
                              ("queue = queue", "other = queue"), ("len(queue)-1", "len(other)-1"),
                              ("consume(queue[0])", "if ok { break }"), ("-1]", "-1]; return"),
                              ("copy(queue", "local.copy(queue")):
            with self.subTest(after=after):
                self.check_sites(GO.replace(before, after), ".go", [])

    def test_go_shadowed_builtins(self):
        for extra in ("func copy(a, b []int) {}", "func len(a []int) int { return 1 }",
                      "func /* local */ copy(a, b []int) {}"):
            self.check_sites(GO + extra, ".go", [])
        for name in ("copy", "len"):
            self.check_sites(GO.replace("for len", f"{name} := custom\n    for len"), ".go", [])
        self.check_sites(GO.replace("func drain", 'import . "other"\nfunc drain'), ".go", [])

    def test_go_parenthesized_callback_is_not_the_builtin(self):
        for parameter in ("copy (func(a, b []int))", "len (func([]int) int)"):
            with self.subTest(parameter=parameter):
                self.check_sites(GO.replace("other []int", "other []int, " + parameter), ".go", [])

    def test_node_replaced_slice_is_not_a_known_tail_copy(self):
        for target in ("Array.prototype.slice", "Array.prototype['slice']"):
            with self.subTest(target=target):
                self.check_sites(f"{target} = function() {{ return []; }};\n" + NODE, ".js", [])
        self.check_sites("const saved = Array.prototype.slice;\n" + NODE, ".js", [5])
        self.check_sites("CustomArray.prototype.slice = custom;\n" + NODE, ".js", [5])

    def test_node_only_adjacent_known_array_and_same_binding(self):
        self.check_sites(NODE, ".ts", [4])
        self.check_sites(NODE.replace("queue.length", "queue.length > 0").replace("consume(queue[0]);", ""),
                         ".js", [4])
        for before, after in (("[...items]", "custom"), ("[...items]", '"abc"'),
                              ("queue.length", "other.length"), ("queue.slice", "other.slice"),
                              ("queue = queue", "other = queue"), ("while", "queue = other; while"),
                              ("while", "queue.slice = custom; while"), ("slice(1)", "slice(1, 3)"),
                              ("consume(queue[0])", "(queue = custom)(queue[0])"),
                              ("consume(queue[0]);", "if (ok) break;"), ("slice(1);", "slice(1); break;")):
            with self.subTest(after=after):
                self.check_sites(NODE.replace(before, after), ".ts", [])

    def test_cheap_reslice_and_shift_do_not_start_semgrep(self):
        with patch.object(q, "_run_scanner", side_effect=AssertionError("unexpected scanner")):
            self.check_sites(GO.replace("copy(queue, queue[1:])", "").replace("[:len(queue)-1]", "[1:]"),
                             ".go", [])
            self.check_sites(NODE.replace("queue = queue.slice(1);", "queue.shift();"), ".js", [])
