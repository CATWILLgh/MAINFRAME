"""Line pairs supplement size reviews without retaining source or weakening checks."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


BODY = """    data = read(source)
    result = normalize(data)
    if not result:
        raise ValueError("invalid input")
    for item in result:
        validate(item)
        store(item)
    return len(result)
"""
SOURCE = "def first(source):\n" + BODY + "def second(source):\n" + BODY


class CloneGrowthTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "store.py"
        self.path.write_text(SOURCE)
        self.enterContext(patch.object(q, "_python_findings", return_value=[]))

    def test_growth_uses_same_python_parse_and_reports_only_locations(self):
        args = "scope", self.root, "op"
        opts = dict(state_root=self.root / "state")
        q.capture_before(*args, [self.path], **opts)
        self.path.write_text(SOURCE + "# padding\n" * 400 + "# TODO: finish\n")
        with patch.object(q.ast, "parse", wraps=q.ast.parse) as parse:
            note = q.record_after(*args, **opts).advisory
            parse.assert_called_once()
        self.assertIn("compare matching bodies at 1/10", note)
        self.assertNotIn("normalize", note)
        self.assertIn("18 -> 419", note)
        self.assertEqual(q.record_after(*args, **opts), q.QualityResult())
        self.assertIn("TODO", q.check_completion("scope", self.root, **opts).block_reason)

    def test_hint_checks_revision_and_preserves_growth_on_optional_failure(self):
        def scan():
            return q._read_edit_scans([self.path], self.root, time.monotonic() + 5, after_edit=True)[self.path]

        self.assertIsNone(scan().inspect)
        self.path.write_text(SOURCE + "# padding\n" * 400)
        pending = scan()
        self.path.write_text(SOURCE + "# changed\n" * 400)
        self.assertFalse(pending.inspect())
        with patch.object(q._quality_module("python_structure"), "clone_pair", side_effect=ValueError):
            failed = scan()
        self.assertIsNone(failed.inspect)
        self.assertEqual(failed.growth.lines, 418)
