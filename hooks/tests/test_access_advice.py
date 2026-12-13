"""SQL plan hints require a covered, newly introduced direct query."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

SQL = "SELECT id FROM items ORDER BY id LIMIT 25 OFFSET 10000"
BODY = 'import sqlite3\ndb = sqlite3.connect(path)\nrows = db.execute("{}").fetchall()\n'


class AccessAdviceTests(unittest.TestCase):
    def test_limit_and_shape(self):
        for sql, hits in ((SQL, 1), (SQL.replace("10000", "9999"), 0),
                          (SQL.replace("id LIMIT", "created DESC, id LIMIT"), 1),
                          (SQL.replace("10000", "?"), 0), (SQL + "; DELETE FROM items", 0),
                          (SQL.replace("items", "items /* no */"), 0),
                          ("SELECT id FROM items ORDER BY random() LIMIT 1", 1),
                          ("SELECT id FROM items ORDER BY id LIMIT 1", 0)):
            with self.subTest(sql=sql):
                rows = q._database_findings(BODY.format(sql), ".py")
                self.assertEqual(len(rows), hits)
                self.assertTrue(all(not r.blocking and r.channel == q._ACCESS_CHANNEL for r in rows))

    def test_legacy_or_unchanged_snapshot_is_quiet(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(q, "_python_findings", return_value=[]):
            root = Path(tmp).resolve()
            path = root / "store.py"
            opts = {"state_root": root / "state"}
            path.write_text("")
            for i, body in enumerate((BODY.format(SQL), "\n" + BODY.format(SQL), "", BODY.format(SQL))):
                args = "scope", root, str(i)
                with patch.object(q, "_ACCESS_CHANNEL", "legacy" if not i else q._ACCESS_CHANNEL):
                    q.capture_before(*args, [path], **opts)
                path.write_text(body)
                note = q.record_after(*args, **opts).advisory or ""
                self.assertEqual(note.count("DB pagination:"), int(i == 3))
                self.assertNotIn("items", note)
                self.assertEqual(q.record_after(*args, **opts), q.QualityResult())
                self.assertEqual(q.check_completion("scope", root, **opts), q.QualityResult())
