"""One newly introduced queue drain, even when other cost checks coexist."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q

DRAIN = "queue = list(items)\nwhile queue:\n    item = queue.pop(0)\n    consume(item)\n"
SEARCH = "ids = list(items)\nfor i in ids: n = ids.count(i)\n"


class FrontAdviceTests(unittest.TestCase):
    def test_quiet_on_upgrade_and_move_then_emit_once_with_other_costs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(q, "_python_findings", return_value=[]):
            root = Path(tmp).resolve()
            path = root / "consumer.py"
            opts = {"state_root": root / "state"}
            path.write_text("")
            for i, body in enumerate((DRAIN, "# header\n" + DRAIN, "", DRAIN + SEARCH)):
                args = "scope", root, str(i)
                with patch.object(q, "_FRONT_CHANNEL", "legacy" if not i else q._FRONT_CHANNEL):
                    q.capture_before(*args, [path], **opts)
                path.write_text(body)
                note = q.record_after(*args, **opts).advisory or ""
                self.assertEqual(note.count("consumer.py:"), 2 if i == 3 else 0)
                self.assertNotIn("queue.pop", note)
                self.assertEqual(q.record_after(*args, **opts), q.QualityResult())
                self.assertEqual(q.check_completion("scope", root, **opts), q.QualityResult())

    def test_oversized_inputs_do_not_establish_a_clean_baseline(self):
        self.assertNotIn(q._FRONT_CHANNEL, q._review(DRAIN + " " * 128_000, ".py", []).channels)
        self.assertIn(q._FRONT_CHANNEL, q._review("", ".ts", []).channels)
