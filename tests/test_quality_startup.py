"""Costs paid before Desktop quality scans, including silent callbacks."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer import codex_hook, zcode_hook


class QualityStartupTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.state = self.base / "state"

    def test_empty_completion_does_not_load_python_tokenizer(self):
        detector = Path(__file__).resolve().parents[1] / "hooks/mainframe-code-quality.py"
        script = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location('quality', sys.argv[1])
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)
result = quality.check_completion("test", sys.argv[2], state_root=sys.argv[3])
print(result.advisory, result.block_reason, 'tokenize' in sys.modules)
"""
        result = subprocess.run([sys.executable, "-IBS", "-c", script, detector, self.base, self.state],
                                check=True, timeout=5, capture_output=True)
        self.assertEqual(result.stdout.strip(), b"None None False")

    def test_bridges_defer_sqlite_until_state_is_needed(self):
        for name in ("codex_hook", "zcode_hook"):
            bridge = Path(__file__).resolve().parents[1] / "installer" / f"{name}.py"
            result = subprocess.run([sys.executable, "-IBS", "-c",
                                     "import runpy, sys; runpy.run_path(sys.argv[1]); print('sqlite3' in sys.modules)",
                                     bridge], capture_output=True, check=True, timeout=5)
            self.assertEqual(result.stdout.strip(), b"False")

    def test_rejected_edits_skip_workspace_and_detector(self):
        for bridge, dispatch, lookup, tool in (
            (codex_hook, codex_hook._dispatch_quality, "_workspace", "apply_patch"),
            (zcode_hook, zcode_hook._quality_dispatch, "_project_root", "Edit"),
        ):
            data = dict(session_id="test", cwd=str(self.base), tool_name=tool)
            with self.subTest(tool=tool), patch.object(bridge, lookup) as root, \
                    patch.object(bridge, "_load_detector") as load:
                for event in ("PreToolUse", "PostToolUse"):
                    self.assertIsNone(dispatch(data, self.state, event))
                    self.assertIsNone(dispatch(dict(data, tool_name="Bash", tool_use_id="op"), self.state, event))
                self.assertIsNone(dispatch(dict(data, tool_use_id="op"), self.state, "PreToolUse"))
                root.assert_not_called()
                load.assert_not_called()
