"""Only a complete negative screen may avoid Fallow base attribution."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from test_fallow_quality import FALLOW, report


DIFF = "--- a/src/new.ts\n+++ b/src/new.ts\n@@ -1 +1 @@\n-a\n+b\n"
SCREEN = dict(kind="audit", command="audit", version="2.92.1", schema_version=7,
              base_ref="HEAD", changed_files_count=1, attribution={"gate": "all"},
              dead_code=dict(unused_files=[{"path": "src/new.ts"}], circular_dependencies=[],
                             boundary_violations=[], boundary_call_violations=[]),
              complexity={"findings": []}, duplication={"clone_groups": []})

ATTRIBUTED = {**SCREEN, **report(), "attribution": {"gate": "new-only"}}


class FallowScreenTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(FALLOW.os.environ, {}, clear=True))

    def invoke(self, first, *rest, patch=DIFF, **kwargs):
        responses = [mock.Mock(returncode=1, stdout=json.dumps(r)) if isinstance(r, dict) else r
                     for r in (first, *rest)]
        with (mock.patch.dict(FALLOW.os.environ, {"MAINFRAME_FALLOW_SCREEN": "inherited"}),
              mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
              mock.patch.object(FALLOW.subprocess, "run", side_effect=responses) as run):
            result = FALLOW.analyze(self.root, ["src/new.ts"], patch, timeout_seconds=7, **kwargs)
        for call in run.call_args_list:
            self.assertIn("new-only", call.args[0])
            self.assertEqual(call.kwargs["input"], patch)
            self.assertEqual(call.kwargs["env"]["GIT_OPTIONAL_LOCKS"],
                             FALLOW.os.environ.get("GIT_OPTIONAL_LOCKS", "0"))
        return result, [c.kwargs for c in run.call_args_list]

    def test_partial_update_screens_only_complete_empty_candidates(self):
        result, calls = self.invoke(SCREEN)
        self.assertEqual(result, FALLOW.FallowResult())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["env"]["MAINFRAME_FALLOW_SCREEN"], "1")
        for variation in ({"version": "3.0.0"}, {"changed_files_count": 0}, {"complexity": {}},
                          {"dead_code": []}, {"duplication": None}, {"error": True},
                          {"complexity": {"findings": [{"path": "fake.ts"}]}},
                          {"duplication": {"clone_groups": [{}]}},
                          *({"dead_code": dict(SCREEN["dead_code"], **{key: [{}]})} for key in
                            ("boundary_violations", "boundary_call_violations", "circular_dependencies"))):
            with self.subTest(variation=variation):
                result, calls = self.invoke({**SCREEN, **variation}, ATTRIBUTED)
                self.assertIn("import cycle", result.advisory or "")
                self.assertNotIn("fake.ts", result.advisory)
                self.assertEqual(len(calls), 2)
                self.assertNotIn("MAINFRAME_FALLOW_SCREEN", calls[1]["env"])
                self.assertLessEqual(calls[1]["timeout"], calls[0]["timeout"])

    def test_failed_attribution_never_counts_as_clean(self):
        candidate = {**SCREEN, "complexity": {"findings": [{"path": "src/new.ts"}]}}
        for failure in ({"kind": "audit"}, SCREEN, {**ATTRIBUTED, "complexity": {}},
                        mock.Mock(returncode=2, stdout=json.dumps(ATTRIBUTED)),
                        mock.Mock(returncode=0, stdout="{"), subprocess.TimeoutExpired("fallow", 1)):
            with self.subTest(failure=failure):
                result, calls = self.invoke(candidate, failure)
                self.assertIsNone(result.advisory)
                self.assertIsNotNone(result.unavailable)
                self.assertEqual(len(calls), 2)

    def test_attribution_uses_remaining_budget_and_preserves_git_override(self):
        candidate = {**SCREEN, "complexity": {"findings": [{"path": "src/new.ts"}]}}
        inherited = {**SCREEN, "attribution": {"gate": "new-only"},
                     "dead_code": {**SCREEN["dead_code"], "unused_files": []},
                     "complexity": {"findings": [{"path": "src/new.ts", "introduced": False}]}}
        with (mock.patch.dict(FALLOW.os.environ, GIT_OPTIONAL_LOCKS="1"),
              mock.patch.object(FALLOW.time, "monotonic", side_effect=[0, 0, 1, 5])):
            result, calls = self.invoke(candidate, inherited)
        self.assertEqual(result, FALLOW.FallowResult())
        self.assertEqual([call["timeout"] for call in calls], [6, 2])

    def test_other_launchers_ownership_and_impact_keep_one_pass(self):
        # Ordinary launchers ignore the hint and produce attributed results directly.
        result, calls = self.invoke(report())
        self.assertIn("import cycle", result.advisory or "")
        self.assertEqual(len(calls), 1)
        for options in (dict(wholly_owned_paths=["src/new.ts"]), dict(executable="/tools/fallow"),
                        dict(patch=DIFF + "+c\n"), dict(patch=DIFF + DIFF),
                        dict(patch=DIFF.replace("+b", "+" + "я" * 512)), {}):
            if not options:
                (self.root / ".fallow").mkdir()
                (self.root / ".fallow/impact.json").touch()
            result, calls = self.invoke(report(), **options)
            self.assertIn("import cycle", result.advisory or "")
            self.assertNotIn("MAINFRAME_FALLOW_SCREEN", calls[0]["env"])

    def test_paired_replacement_retains_full_attribution_budget(self):
        pair = DIFF.replace("-1 +1", "-1,2 +1,2").replace("-a\n+b", "-a\n-c\n+b\n+d")
        candidate = {**SCREEN, "complexity": {"findings": [{"path": "src/new.ts"}]}}
        def launch(args, **opts):
            if opts["env"].get("MAINFRAME_FALLOW_SCREEN"):
                return mock.Mock(returncode=1, stdout=json.dumps(candidate))
            if opts["timeout"] < 5:
                raise subprocess.TimeoutExpired(args, opts["timeout"])
            return mock.Mock(returncode=1, stdout=json.dumps(ATTRIBUTED))
        with mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"), \
                mock.patch.object(FALLOW.time, "monotonic", side_effect=[0, 0, 0, 3]), \
                mock.patch.object(FALLOW.subprocess, "run", side_effect=launch) as run:
            result = FALLOW.analyze(self.root, ["src/new.ts"], pair, timeout_seconds=7)
        self.assertIn("import cycle", result.advisory or "")
        run.assert_called_once()

    def test_large_audit_validates_once_and_renders_only_visible_rows(self):
        rows = [dict(path="src/new.ts", name=f"work{i}", introduced=True) for i in range(1000)]
        audit = dict(kind="audit", complexity={"findings": rows})
        with mock.patch.object(FALLOW, "_supported_report", wraps=FALLOW._supported_report) as validate, \
                mock.patch.object(FALLOW, "_complexity_row", wraps=FALLOW._complexity_row) as render:
            result, _ = self.invoke(audit, executable="/tools/fallow")
        self.assertIn("newly introduced findings (1000)", result.advisory)
        self.assertIn("...and 994 more", result.advisory)
        self.assertEqual(render.call_count, 6)
        validate.assert_called_once()
        rows[-1]["introduced"] = "invalid"
        bad, _ = self.invoke(audit, executable="/tools/fallow")
        self.assertTrue(bad.unavailable)

    def test_snapshot_interruption_does_not_leave_live_group_or_signal_reaped_pid(self):
        for status in (None, 0):
            child = mock.MagicMock(pid=321, returncode=status)
            child.__enter__.return_value = child
            child.communicate.side_effect = KeyboardInterrupt
            with mock.patch.object(subprocess, "Popen", return_value=child), \
                    mock.patch.object(FALLOW.os, "killpg") as stop:
                with self.assertRaises(KeyboardInterrupt):
                    FALLOW._run_snapshot(["fallow"], self.root, {}, DIFF, 1)
            if status is None:
                stop.assert_called_once_with(child.pid, FALLOW.signal.SIGKILL)
                child.wait.assert_called_once_with()
            else:
                stop.assert_not_called()
