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

    def test_idle_import_defers_scanner_patterns_until_needed(self):
        detector = Path(__file__).resolve().parents[1] / "hooks/mainframe-code-quality.py"
        script = """
import importlib.util, re, sys
spec = importlib.util.spec_from_file_location('quality', sys.argv[1])
quality = importlib.util.module_from_spec(spec)
compile_pattern = re.compile
requests = []
def observe(pattern, *args, **kwargs):
    if sys._getframe(1).f_globals is vars(quality):
        requests.append(pattern)
    return compile_pattern(pattern, *args, **kwargs)
re.compile = observe
spec.loader.exec_module(quality)
print(len(requests), [r.line for r in quality.scan_text('const a = 1;\\n// TODO: review', '.ts')])
"""
        output = subprocess.check_output([sys.executable, "-IBS", "-c", script, detector], timeout=5)
        self.assertEqual(output.strip(), b"0 [2]")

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

    def test_codex_checkpoint_splits_a_large_patch_only_once(self):
        class Patch(str):
            calls = 0

            def splitlines(self, *args, **kwargs):
                self.calls += 1
                return super().splitlines(*args, **kwargs)

        body = Patch("*** Begin Patch\n*** Update File: a.ts\n*** Move to: b.ts\n-old\n+new\n*** End Patch")
        data = dict(session_id="test", tool_use_id="op", tool_name="apply_patch", cwd=str(self.base),
                    tool_input={"command": body})
        with patch.object(codex_hook, "_workspace", return_value=str(self.base)), \
                patch.object(codex_hook, "_load_detector") as load:
            load.return_value.observe.return_value = None
            codex_hook._dispatch_checkpoint(data, self.state, "PostToolUse")
            self.assertEqual(load.return_value.observe.call_args.args[3], 2)
        self.assertEqual(body.calls, 1)

    def test_zcode_edit_checks_size_before_expansion_without_reencoding_original(self):
        class Source(str):
            calls = 0

            def encode(self, *args, **kwargs):
                self.calls += 1
                return super().encode(*args, **kwargs)

        text = Source("éé")
        data = dict(tool_input={"file_path": "a.ts"},
                    tool_response=dict(filePath="a.ts", originalFile=text, oldString="é", newString="界",
                                       replaceAll=True))
        args = data, str(self.base), str(self.base), "Edit"
        with patch.object(zcode_hook, "FALLOW_MAX_BYTES", 10):
            self.assertEqual(zcode_hook._edit_images(*args)[2], "界界")
        self.assertEqual(text.calls, 1)
        with patch.object(zcode_hook, "FALLOW_MAX_BYTES", 9):
            with self.assertRaises(ValueError):
                zcode_hook._edit_images(*args)
