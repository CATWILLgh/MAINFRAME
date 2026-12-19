"""One exact, local Python snapshot across independent advisory consumers."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_database_advice import PY, q
from test_python_structure import example


class PythonReuseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "service.py"
        self.ruff = self.enterContext(patch.object(q, "_python_findings", return_value=[]))

    def scan(self):
        return q._read_edit_scans([self.path], self.root, time.monotonic() + 10)[self.path]

    def test_consumers_share_one_exact_tree_and_release_it_between_edits(self):
        source = '"""TODO: finish"""\n' + PY + 'ids = list(items)\nfor i in ids: n = ids.count(i)\n' + example()
        self.path.write_text(source)
        with patch.object(q.ast, "parse", wraps=q.ast.parse) as parse:
            for n in (1, 2):
                result = self.scan()
                self.assertFalse(result.issues)
                self.assertEqual({r.channel for r in result.rows},
                                 {"markers", q._OBJECT_CHANNEL, q._DB_CHANNEL, q._COST_CHANNEL})
                self.assertTrue(result.growth.functions)
                self.assertEqual(parse.call_count, n)

    def test_batch_drops_trees_between_files_and_after_the_pass(self):
        second = self.path.with_name("second.py")
        for path in (self.path, second):
            path.write_text('"""TODO: finish"""\n' + PY)
        with patch.object(q.ast, "parse", wraps=q.ast.parse) as parse:
            scans = q._read_edit_scans([self.path, second], self.root, time.monotonic() + 10)
            self.assertEqual(parse.call_count, 4)
            self.assertTrue(all(q._DB_CHANNEL in s.channels for s in scans.values()))
        self.assertIsNone(q._PYTHON_PARSER.get())

    def test_deferred_database_revalidates_the_file(self):
        self.path.write_text(PY)
        def replace(*args, **kwargs):
            self.path.write_text("# changed\n" + PY)
            return []
        self.ruff.side_effect = replace
        scan = self.scan()
        self.assertNotIn(q._DB_CHANNEL, scan.channels)
        self.assertIn("scanner:database-python", [i.key for i in scan.issues])

    def test_incomplete_syntax_keeps_marker_and_missing_coverage(self):
        self.path.write_text("# TODO: finish\n" + PY + "invalid =\n")
        result = self.scan()
        self.assertIn("markers", {r.channel for r in result.rows})
        self.assertIsNone(result.growth.functions)
        self.assertFalse(result.channels & {q._OBJECT_CHANNEL, q._DB_CHANNEL})
        self.ruff.assert_called_once()

    def test_plain_completion_avoids_ast_and_escaped_docstring_is_preserved(self):
        with patch.object(q.ast, "parse", wraps=q.ast.parse) as parse:
            self.assertTrue(q.scan_text("# TODO: plain\n", ".py"))
            parse.assert_not_called()
            self.assertTrue(q.scan_text(r'("\x54O" "DO: escaped")', ".pyi"))
            parse.assert_called_once()
