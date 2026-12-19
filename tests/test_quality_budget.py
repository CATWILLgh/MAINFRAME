"""In-process checks for the registered callback probe, without launching tools."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "hooks/tests")]):
    from probes import quality_budget as probe


def advice(message):
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": message,
    }}).encode()


class QualityBudgetTests(unittest.TestCase):
    def test_silent_phase_failures_only_expose_known_reasons(self):
        notice = b"private path: Oxlint safety rules were not checked. protection unavailable"
        self.assertEqual(probe.unexpected_output(notice), "unexpected output: unavailable Oxlint, protection unavailable")
        for raw in (b"secret", b"unavailable private \xff"):
            self.assertNotIn("private", probe.unexpected_output(raw))
            self.assertTrue(probe.unexpected_output(raw).startswith("unexpected output"))

    def test_overlap_shares_preimage_but_not_operations_or_postimages(self):
        for product in ("codex", "zcode"):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                events = [probe.edit(product, root, i, "update-overlap") for i in range(3)]
                self.assertEqual(len({next(iter(paths)) for paths, _, _ in events}), 1)
                self.assertEqual(len({next(iter(paths.values())) for paths, _, _ in events}), 3)
                self.assertEqual(len({event["tool_use_id"] for _, event, _ in events}), 3)
                for i, (paths, event, response) in enumerate(events):
                    self.assertIn(f"resolve({i})", json.dumps(event["tool_input"]))
                    self.assertIn(f"resolve({i})", next(iter(paths.values())))
                    self.assertIn("return 0;", next(iter(paths)).read_text())

    def test_stale_edits_require_only_their_own_attribution_notices(self):
        from probes.quality_edits import Overlap
        quality = ("Code-quality protection unavailable (non-blocking), verify directly:\n"
                   "  - Cannot isolate this edit. Review the affected diff directly.")
        for product in ("codex", "zcode"):
            group = Overlap(product, 3)
            self.assertTrue(group.issues())
            self.assertTrue(group.accept(0, "no-async-promise-executor"))
            self.assertFalse(group.accept(0, quality + "\n\n" + group.fallow))
            self.assertEqual(bool(group.issues()), product == "codex")
            self.assertFalse(group.accept(1, quality + "\n\n" + group.fallow))
            self.assertEqual(bool(group.issues()), product == "zcode")

    def test_incomplete_profile_keeps_callback_failures_replay_and_stop(self):
        silent = subprocess.CompletedProcess([], 0, stdout=b"")
        responses = [silent, subprocess.TimeoutExpired("post", 21), silent, silent]
        cmd = ["sh", "-c", 'python -B "$1/bridge.py"']
        with tempfile.TemporaryDirectory() as home, redirect_stdout(StringIO()) as output, \
                patch.object(probe.subprocess, "run", side_effect=responses) as run:
            failures = probe.measure("codex", lambda phase: cmd, Path(home), 1, False, "clean", profile=True)
        self.assertEqual(failures, 2)
        self.assertEqual(run.call_count, 4)
        for label in ("incomplete profile", "timeout", "replay 1", "Stop 1"):
            self.assertIn(label, output.getvalue())

    def test_launch_counting_restores_private_shims_on_error(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "path with 'quotes'"
            directory = probe.runtime.runtime_bin(home)
            directory.mkdir(parents=True)
            paths = [directory / name for name in ("oxlint", "semgrep")]
            original = b"#!/bin/sh\nexit 0\n"
            for path in paths:
                path.write_bytes(original)
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with probe.count_launches(home, True):
                    for path in paths:
                        self.assertIn(f"echo {path.name} >>", path.read_text())
                    raise RuntimeError("interrupted")
            for path in paths:
                self.assertEqual(path.read_bytes(), original)
            with probe.count_launches(home, False):
                self.assertEqual(paths[0].read_bytes(), original)

    def burst(self, post, case="update", product="codex", git=False):
        silent = subprocess.CompletedProcess([], 0, stdout=b"")
        result = post if isinstance(post, Exception) else subprocess.CompletedProcess([], 0, stdout=post)
        responses = [silent] * (3 if git else 0) + [silent, result, silent, silent]
        with tempfile.TemporaryDirectory() as home, redirect_stdout(StringIO()) as output, \
                patch.object(probe.subprocess, "run", side_effect=responses):
            failures = probe.measure(product, lambda phase: [phase], Path(home), 1, git, case)
            return failures, output.getvalue()

    def test_only_the_expected_finding_for_this_file_counts(self):
        warning = "  - codex-1-service0.ts:2 — JavaScript no-async-promise-executor: rejection"
        self.assertEqual(self.burst(advice(warning))[0], 0)
        for invalid in (warning.replace("service0", "service1"), warning.replace("codex-", "other-codex-"),
                        warning.replace(".ts:2 ", ".ts:29 "), warning + "\n  - unrelated finding",
                        warning + "\n" + warning, warning + "\nunavailable", ""):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.burst(advice(invalid))[0], 1)
        self.assertEqual(self.burst(warning.encode())[0], 1)

    def test_clean_control_requires_silence(self):
        source, _, _ = probe.edit("zcode", Path("sample"), 0, "clean")
        self.assertIn("rejectUnauthorized: true", next(iter(source.values())))
        self.assertEqual(self.burst(b"", "clean")[0], 0)
        self.assertEqual(self.burst(advice("unexpected advice"), "clean")[0], 1)

    def test_mixed_workers_require_their_own_scanners_and_line_numbers(self):
        labels = probe.CASES["mixed"]
        for i, expected in enumerate(((), labels[:1], labels[1:], labels)):
            self.assertEqual(probe.expected_labels("mixed", i), expected)
            changes, _, _ = probe.edit("codex", Path("test"), i, "mixed")
            lines = next(iter(changes.values())).splitlines()
            self.assertEqual(lines[i].startswith("// "), not bool(i & 1))
            self.assertEqual("async " in lines[i + 1], bool(i & 2))
        paths = [Path("service3.ts")]
        rows = "  - service3.ts:4 — TLS verification disabled\n  - service3.ts:5 — no-async-promise-executor"
        self.assertEqual(probe.finding_issues(rows, "mixed", 3, paths, True), [])
        self.assertTrue(probe.finding_issues(rows.replace(":4", ":3"), "mixed", 3, paths, True))
        self.assertTrue(probe.finding_issues(rows, "mixed", 2, paths, True))

    def test_clean_git_burst_allows_only_the_due_shared_checkpoint(self):
        notice = advice(probe.CHECKPOINT.MESSAGE)
        with patch.object(probe.CHECKPOINT, "EDIT_THRESHOLD", 1):
            self.assertEqual(self.burst(notice, "clean", "zcode", True)[0], 0)
            failures, report = self.burst(b"", "clean", "zcode", True)
            self.assertEqual(failures, 1)
            self.assertNotIn("zcode 1 PostToolUse 1", report)
            self.assertEqual(self.burst(notice, "clean", "zcode", False)[0], 1)
            extra = advice(probe.CHECKPOINT.MESSAGE + "\n\nunexpected advice")
            self.assertEqual(self.burst(extra, "clean", "zcode", True)[0], 1)

    def test_combined_requires_three_distinct_findings_and_no_block(self):
        rows = [f"  - codex-1-service0.ts:{line} — {label}"
                for line, label in ((4, "Node DB resource:"), (6, "TLS verification disabled"),
                                    (7, "Node concurrency:"))]
        valid = advice("\n".join(rows))
        self.assertEqual(self.burst(valid, "combined")[0], 0)
        self.assertEqual(self.burst(advice(" ".join(rows)), "combined")[0], 1)
        blocked = json.dumps({**json.loads(valid), "decision": "block"}).encode()
        self.assertEqual(self.burst(blocked, "combined")[0], 1)

    def test_git_creation_also_requires_fallow_for_the_unreferenced_file(self):
        warning = "  - codex-1-service0.ts:1 — JavaScript security review: TLS verification disabled"
        unused = "\n  - unused file: codex-1-service0.ts"
        self.assertEqual(self.burst(advice(warning + unused), "security", git=True)[0], 0)
        for extra in ("", unused.replace("service0", "service1"), unused + unused):
            self.assertEqual(self.burst(advice(warning + extra), "security", git=True)[0], 1)
        self.assertEqual(self.burst(advice(warning + unused), "security")[0], 1)

    def test_concurrent_complexity_requires_exact_owned_clone_only_with_git(self):
        paths = [Path("service0.ts")]
        for case, line, size in (("complexity", 1, 37), ("update-complexity", 4, 6), ("update-threshold", 1, 17),
                                 ("update-pair-threshold", 1, 18)):
            with self.subTest(case=case):
                complexity = f"  - complexity: service0.ts:{line} `work0` (cyclomatic 17)"
                warning = ("  - unused file: service0.ts\n" if case == "complexity" else "") + complexity
                clone = f"\n  - duplication: service0.ts:1 ({size} lines)"
                self.assertEqual(probe.finding_issues(warning + clone, case, 0, paths, True, workers=2), [])
                for extra in ("", clone * 2, clone.replace("service0", "service1"), clone.replace(":1 ", ":2 "),
                              clone.replace(f"({size} ", "(99 ")):
                    self.assertTrue(probe.finding_issues(warning + extra, case, 0, paths, True, workers=2))
                self.assertTrue(probe.finding_issues(warning + clone, case, 0, paths, True))
                self.assertEqual(probe.finding_issues(warning, case, 0, paths, True), [])
                if case == "complexity":
                    self.assertEqual(probe.finding_issues(complexity, case, 0, paths, False, workers=2), [])
                    self.assertTrue(probe.finding_issues(complexity + clone, case, 0, paths, False, workers=2))

    def test_batch_checks_the_clone_in_this_patch(self):
        warning = "  - part0-0.ts:100 — JavaScript no-async-promise-executor: rejection"
        if probe.BINARY:
            warning += "\n  - TypeScript function: part0-7.ts:1 `work7` crossed 100 lines (100 -> 101)"
        clone = "\n  - duplication: part0-0.ts:2 (99 lines)"
        self.assertEqual(self.burst(advice(warning + clone), "batch", git=True)[0], 0)
        for extra in ("", clone.replace("part0", "part1"), clone + clone):
            self.assertEqual(self.burst(advice(warning + extra), "batch", git=True)[0], 1)

    def test_concurrent_patches_require_the_six_visible_clones_and_overflow(self):
        paths = [Path(f"part1-{i}.ts") for i in range(8)]
        warning = "  - part1-0.ts:100 — JavaScript no-async-promise-executor: rejection"
        if probe.BINARY:
            warning += "\n  - TypeScript function: part1-7.ts:1 `work7` crossed 100 lines (100 -> 101)"
        clones = [f"  - duplication: {path.name}:1 (100 lines)" for path in paths[:6]]
        overflow = "  - ...and 2 more"

        def issues(rows):
            message = "\n".join([warning, *rows])
            return probe.finding_issues(message, "batch", 1, paths, True, workers=2)

        self.assertEqual(issues([*clones, overflow]), [])
        for invalid in (clones, [*clones, "  - ...and 1 more"], [*clones[1:], overflow],
                        [clones[1], *clones[1:], overflow], [*clones, clones[0], overflow],
                        [clones[0].replace("part1", "part0"), *clones[1:], overflow],
                        [clones[0].replace(":1 ", ":2 "), *clones[1:], overflow]):
            with self.subTest(invalid=invalid):
                self.assertTrue(issues(invalid))

    def test_command_failures_are_counted_and_replay_and_stop_still_run(self):
        for error, issue in ((BlockingIOError(11, "busy"), "launch errno 11"),
                             (subprocess.TimeoutExpired("post", 21), "timeout"),
                             (subprocess.CalledProcessError(2, "post"), "exit 2")):
            with self.subTest(error=error):
                failures, report = self.burst(error)
                self.assertEqual(failures, 1)
                self.assertIn(issue, report)
                self.assertIn("codex 1 replay 1", report)
                self.assertIn("codex 1 Stop 1", report)

    def test_tail_includes_failures_but_deadlines_require_correct_results(self):
        rows = [(dt, []) for dt in range(1, 17)]
        rows.extend([(1999.9, []), (2000, []), (5000, []), (21000, ["timeout"])])
        report = probe.summary(rows)
        self.assertEqual(report["passed"], 19)
        self.assertEqual(report["median_ms"], 10)
        self.assertEqual(report["p95_ms"], 5000)
        self.assertEqual(report["p99_ms"], 21000)
        self.assertEqual(report["max_ms"], 21000)
        self.assertEqual(report["passed_under_2s"], 17)
        self.assertEqual(report["passed_under_5s"], 18)
        failed = probe.summary([(1, ["missing finding"])])
        self.assertEqual(failed["p95_ms"], 1)
        self.assertEqual(failed["passed_under_2s"], 0)
        self.assertEqual(failed["passed_under_5s"], 0)
