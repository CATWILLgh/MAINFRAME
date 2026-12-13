from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import difflib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "mainframe-fallow-quality.py"
SPEC = importlib.util.spec_from_file_location("fallow_quality", SOURCE)
assert SPEC is not None and SPEC.loader is not None
FALLOW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FALLOW)


def report() -> dict[str, object]:
    return {
        "kind": "audit",
        "dead_code": {
            "unused_files": [
                {"path": "src/new.ts", "introduced": True},
                {"path": "src/other.ts", "introduced": True},
            ],
            "circular_dependencies": [
                {"files": ["src/new.ts", "src/cycle.ts"], "introduced": True},
                {"files": ["src/other.ts", "src/old.ts"], "introduced": True},
                {"files": ["src/new.ts", "src/inherited.ts"], "introduced": False},
            ],
            "boundary_violations": [
                {
                    "from_path": "src/new.ts",
                    "to_path": "src/private.ts",
                    "line": 4,
                    "introduced": True,
                }
            ],
            "boundary_call_violations": [],
        },
        "complexity": {
            "findings": [
                {
                    "path": "src/new.ts",
                    "line": 8,
                    "name": "work",
                    "cyclomatic": 19,
                    "introduced": True,
                }
            ]
        },
        "duplication": {
            "clone_groups": [
                {
                    "instances": [{"file": "src/new.ts", "start_line": 2}],
                    "line_count": 24,
                    "introduced": True,
                }
            ]
        },
    }


class FallowQualityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="mainframe-fallow-")
        self.root = Path(self.temporary.name)
        (self.root / "src").mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_owned_creation_outside_git_needs_one_health_launch(self) -> None:
        path = self.root / "src/new.ts"
        path.write_text("export {};\n")
        diff = "--- /dev/null\n+++ b/src/new.ts\n@@ -0,0 +1 @@\n+export {};\n"
        health = mock.Mock(returncode=0, stdout=json.dumps({"kind": "health", "findings": []}))
        with (mock.patch.dict(FALLOW.os.environ, {}, clear=True),
              mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
              mock.patch.object(FALLOW.subprocess, "run", return_value=health) as run):
            result = FALLOW.analyze(self.root, [path], diff, wholly_owned_paths=[path], timeout_seconds=7)
        self.assertEqual(result, FALLOW.FallowResult())
        run.assert_called_once()
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["/tools/fallow", "health", "--complexity"])
        self.assertIn("--no-cache", command)
        self.assertIn("--diff-stdin", command)
        self.assertEqual(run.call_args.kwargs["input"], diff)
        self.assertLessEqual(run.call_args.kwargs["timeout"], 7)
        self.assertEqual(run.call_args.kwargs["env"]["FALLOW_TELEMETRY_DISABLED"], "1")

    def test_git_evidence_and_unverified_creations_keep_audit_first(self) -> None:
        root = self.root / "src"
        path = root / "new.ts"
        path.write_text("export {};\n")
        diff = "--- /dev/null\n+++ b/new.ts\n@@ -0,0 +1 @@\n+export {};\n"
        audit = mock.Mock(returncode=0, stdout='{"kind":"audit"}')

        def check(body=diff, affected=(path,), owned=(path,), **options):
            with (mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
                  mock.patch.object(FALLOW.subprocess, "run", return_value=audit) as run):
                result = FALLOW.analyze(root, affected, body, wholly_owned_paths=owned, **options)
            self.assertEqual(result, FALLOW.FallowResult())
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][1:4], ["audit", "--base", "HEAD"])

        with mock.patch.dict(FALLOW.os.environ, {}, clear=True):
            check(owned=())
            check(owned=(path, root / "other.ts"))
            check(body=diff.partition("@@")[0])
            check(body=diff.replace("new.ts", "./new.ts"))
            check(body=diff.replace("/dev/null", "a/new.ts"))
            check(body=diff.replace("new.ts", "other.ts"))
            check(body=diff + diff.replace("new.ts", "other.ts"))
            check(affected=(path, root / "other.ts"))
            check(executable="/tools/fallow")
            with mock.patch.dict(FALLOW.os.environ, {"GIT_DIR": "external"}):
                check()
            for marker in (root / ".git", self.root / ".git", self.root / "HEAD"):
                marker.touch()
                check()
                marker.unlink()
            with mock.patch.object(Path, "lstat", side_effect=PermissionError()):
                check()

    def test_reports_only_introduced_current_scope_and_wholly_owned_unused(self) -> None:
        note = FALLOW.build_advisory(
            report(),
            self.root,
            ["src/new.ts"],
            wholly_owned_paths=["src/new.ts"],
        )
        self.assertIn("unused file: src/new.ts", note or "")
        self.assertIn("import cycle: src/new.ts -> src/cycle.ts", note or "")
        self.assertIn("boundary: src/new.ts:4 -> src/private.ts", note or "")
        self.assertIn("complexity: src/new.ts:8", note or "")
        self.assertIn("duplication: src/new.ts:2", note or "")
        self.assertNotIn("src/other.ts", note or "")
        self.assertNotIn("src/inherited.ts", note or "")

    def test_unused_file_requires_whole_file_ownership(self) -> None:
        isolated = {
            "kind": "audit",
            "dead_code": {
                "unused_files": [{"path": "src/new.ts", "introduced": True}]
            },
            "complexity": {},
            "duplication": {},
        }
        self.assertIsNone(
            FALLOW.build_advisory(isolated, self.root, ["src/new.ts"])
        )

    def test_edit_diff_matches_stdlib_and_skips_matching_only_for_proven_hunks(self):
        def check(old, new, fast):
            args = ([line + "\n" for line in old], [line + "\n" for line in new])
            names = dict(fromfile="a/a b.ts", tofile="b/a b.ts")
            expected = "".join(difflib.unified_diff(*args, **names))
            with mock.patch.object(difflib, "unified_diff", wraps=difflib.unified_diff) as full:
                self.assertEqual("".join(FALLOW.edit_diff(*args, **names)), expected)
                self.assertEqual(full.call_count, int(not fast))

        for left, right in ((0, 0), (1, 3), (3, 1), (6, 6), (0, 30), (98, 1), (1, 196)):
            for before, after in (("x", "yy"), ("xx", "y")):
                check("a" * left + before + "a" * right, "a" * left + after + "a" * right, True)
        for old, new in (("", ""), ("", "a"), ("", "a" * 250), ("a", ""), ("a" * 150, "a" * 150)):
            check(old, new, True)
        for old, new in (("ab", "acab"), ("aaabc", "aaac"), ("axbyc", "a1b2c"),
                         ("abc", "bac"), ("ab", "ba"), ("x" + "a" * 199, "y" + "a" * 199)):
            check(old, new, False)

    def test_partial_edit_skips_unused_paths_and_unrelated_plain_clone_members(self):
        root = self.root.resolve()
        edited = root / "src/new.ts"
        edited.touch()
        plain = root / "other.ts"
        plain.touch()
        (root / "alias.ts").symlink_to(edited)
        (root / "nested").symlink_to(edited.parent, target_is_directory=True)
        audit = report()
        audit["dead_code"] = {"unused_files": [{"path": "unowned.ts", "introduced": True}]}
        audit["complexity"] = {}
        instances = [{"file": name, "start_line": i} for i, name in enumerate(
            ("other.ts", str(plain), "alias.ts", "nested/new.ts"), 1)]
        group = audit["duplication"]["clone_groups"][0]
        group["instances"] = instances
        with mock.patch.object(FALLOW, "_inside", wraps=FALLOW._inside) as resolve:
            note = FALLOW.build_advisory(audit, root, [edited])
        self.assertIn("duplication: src/new.ts:3", note)
        walked = [str(call.args[1]) for call in resolve.call_args_list]
        self.assertFalse({"unowned.ts", "other.ts", str(plain)}.intersection(walked))
        (root / "alias.ts").unlink()
        (root / "alias.ts").symlink_to(root.parent / "outside.ts")
        self.assertIn("duplication: src/new.ts:4", FALLOW.build_advisory(audit, root, [edited]))
        group["instances"] = instances[:3]
        self.assertIsNone(FALLOW.build_advisory(audit, root, [edited]))

    def test_long_cycle_and_clone_point_to_the_edited_file(self) -> None:
        audit = report()
        cycle = ["src/a.ts", "src/b.ts", "src/c.ts", "src/new.ts", "src/d.ts"]
        audit["dead_code"]["circular_dependencies"][0]["files"] = cycle
        audit["duplication"]["clone_groups"][0]["instances"].insert(
            0, {"file": "src/other.ts", "start_line": 99},
        )
        note = FALLOW.build_advisory(audit, self.root, ["src/new.ts"]) or ""
        self.assertIn("duplication: src/new.ts:2", note)
        self.assertIn("src/c.ts -> src/new.ts", note)
        self.assertNotIn("src/other.ts:99", note)

    def test_complexity_identifies_the_exceeded_metric_in_audit_and_creation(self) -> None:
        audit = report()
        row = audit["complexity"]["findings"][0]
        row["cognitive"] = 37
        for exceeded, expected in (("cognitive", "(cognitive 37)"),
                                   ("both", "(cyclomatic 19, cognitive 37)")):
            with self.subTest(exceeded=exceeded):
                row["exceeded"] = exceeded
                self.assertIn(expected, FALLOW.build_advisory(audit, self.root, ["src/new.ts"]) or "")
                root = self.root.resolve()
                health = {"kind": "health", "findings": [row]}
                result = FALLOW._creation_advice(health, root, root / "src/new.ts")
                self.assertIn(expected, result.advisory or "")

    def assert_early_decision_guidance(self, note: str) -> None:
        prefix = note[:180].lower()
        for guidance in (
            "non-blocking", "verify findings before acting", "in-scope",
            "evidenced out-of-scope", "configured issue route", "if authorized",
        ):
            self.assertIn(guidance, prefix)
        self.assertLess(note.index("configured issue route"), note.index("\n  - "))

    def test_audit_guidance_precedes_findings_within_bounded_prefix(self) -> None:
        note = FALLOW.build_advisory(
            report(), self.root, ["src/new.ts"], wholly_owned_paths=["src/new.ts"],
        )
        self.assertIsNotNone(note)
        self.assert_early_decision_guidance(note or "")

    def test_long_nested_paths_retain_diagnostic_suffixes_within_row_budget(self) -> None:
        path = "src/" + "deeply-nested-module/" * 24 + "order-handler.ts"
        audit = {
            "kind": "audit",
            "complexity": {"findings": [{
                "path": path, "line": 87, "name": "processOrder",
                "cyclomatic": 41, "introduced": True,
            }]},
            "duplication": {"clone_groups": [{
                "instances": [{"file": path, "start_line": 92}],
                "line_count": 36, "introduced": True,
            }]},
        }
        note = FALLOW.build_advisory(audit, self.root, [path]) or ""
        rows = [line.removeprefix("  - ") for line in note.splitlines() if line.startswith("  - ")]
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].startswith("complexity: src/"))
        self.assertIn("order-handler.ts:87 `processOrder` (cyclomatic 41)", rows[0])
        self.assertTrue(rows[1].startswith("duplication: src/"))
        self.assertIn("order-handler.ts:92 (36 lines)", rows[1])
        for row in rows:
            self.assertIn("...", row)
            self.assertLessEqual(len(row), 240)

    def test_creation_fallback_retains_early_guidance_and_long_path_diagnostic(self) -> None:
        path = "src/" + "deeply-nested-module/" * 24 + "order-handler.ts"
        missing_head = mock.Mock(returncode=2, stdout=json.dumps({
            "error": True, "message": FALLOW.UNRESOLVED_HEAD_MESSAGE,
        }))
        health = mock.Mock(returncode=1, stdout=json.dumps({
            "kind": "health", "findings": [{
                "path": path, "line": 87, "name": "processOrder",
                "cyclomatic": 41, "exceeded": "cyclomatic",
            }],
        }))
        with (
            mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
            mock.patch.object(FALLOW.subprocess, "run", side_effect=[missing_head, health]) as run,
        ):
            result = FALLOW.analyze(
                self.root, [path], f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+export {{}};\n",
                wholly_owned_paths=[path],
            )
        self.assertIsNone(result.unavailable)
        note = result.advisory or ""
        self.assert_early_decision_guidance(note)
        self.assertIn("order-handler.ts:87 `processOrder` (cyclomatic 41)", note)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][1:3], ["health", "--complexity"])

    def test_new_file_complexity_without_a_git_commit(self) -> None:
        def source(name):
            branches = "".join(f"    if (value === {n}) return {n};\n" for n in range(27))
            return f"export function {name}(value) {{\n{branches}    return -1;\n}}\n"

        (self.root / "src/unrelated.js").write_text(source("unrelated"), encoding="utf-8")
        new = self.root / "src/new.js"
        clean = self.root / "src/clean.js"
        new.write_text(source("newWork"), encoding="utf-8")
        clean.write_text("export const value = 1;\n", encoding="utf-8")

        def creation_diff(path):
            return "".join(difflib.unified_diff(
                [], path.read_text(encoding="utf-8").splitlines(keepends=True),
                fromfile="/dev/null", tofile="b/" + path.relative_to(self.root).as_posix(),
            ))

        for initialized in (False, True):
            with self.subTest(initialized=initialized):
                if initialized:
                    subprocess.run(["git", "init", "-q", str(self.root)], check=True, timeout=5)
                diff = creation_diff(new)
                result = FALLOW.analyze(self.root, [new], diff, wholly_owned_paths=[new])
                self.assertIsNone(result.unavailable)
                self.assertIn("complexity: src/new.js:1", result.advisory or "")
                self.assertNotIn("unrelated.js", result.advisory or "")
                self.assertNotIn("clean.js", result.advisory or "")
                self.assertEqual(FALLOW.analyze(
                    self.root, [clean], creation_diff(clean), wholly_owned_paths=[clean]
                ), FALLOW.FallowResult())
                changed = FALLOW.analyze(
                    self.root, [new], diff.replace("--- /dev/null", "--- a/src/new.js", 1),
                    wholly_owned_paths=[new],
                )
                self.assertIsNone(changed.advisory)
                self.assertIsNotNone(changed.unavailable)
                self.assertEqual((self.root / ".git").exists(), initialized)

    def test_non_javascript_scope_is_silent_without_invoking_fallow(self) -> None:
        with mock.patch.object(FALLOW.subprocess, "run") as run:
            result = FALLOW.analyze(self.root, ["src/module.py"], "diff")
        self.assertEqual(result, FALLOW.FallowResult())
        run.assert_not_called()

    def test_out_of_project_scope_is_unavailable_without_invoking_fallow(self) -> None:
        outside = self.root.parent / "outside.ts"
        with mock.patch.object(FALLOW.subprocess, "run") as run:
            result = FALLOW.analyze(self.root, [outside], "diff")
        self.assertIsNone(result.advisory)
        self.assertIn("unavailable", result.unavailable or "")
        run.assert_not_called()

    def test_invocation_is_bounded_new_only_and_disables_telemetry(self) -> None:
        process = mock.Mock(returncode=0, stdout=json.dumps(report()), stderr="")
        with (
            mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
            mock.patch.object(FALLOW.subprocess, "run", return_value=process) as run,
        ):
            result = FALLOW.analyze(
                self.root,
                ["src/new.ts"],
                "diff --git a/src/new.ts b/src/new.ts\n",
                wholly_owned_paths=["src/new.ts"],
            )
        self.assertIn("newly introduced", result.advisory or "")
        self.assertIsNone(result.unavailable)
        arguments, keywords = run.call_args
        self.assertEqual(arguments[0][0:2], ["/tools/fallow", "audit"])
        self.assertIn("--diff-stdin", arguments[0])
        self.assertIn("new-only", arguments[0])
        self.assertEqual(keywords["input"], "diff --git a/src/new.ts b/src/new.ts\n")
        self.assertEqual(keywords["env"]["FALLOW_TELEMETRY"], "off")
        self.assertEqual(keywords["env"]["FALLOW_TELEMETRY_DISABLED"], "1")
        self.assertEqual(keywords["env"]["FALLOW_UPDATE_CHECK"], "off")
        self.assertIn("--no-cache", arguments[0])
        self.assertFalse(keywords["check"])

    def test_darwin_audit_resolves_only_system_git_and_cleans_up(self):
        from contextlib import ExitStack
        path = self.root / "tools/git"
        path.parent.mkdir()
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
        env = {"PATH": "/usr/bin:/bin"}
        with mock.patch.object(FALLOW.sys, "platform", "darwin"), \
             mock.patch.object(FALLOW.shutil, "which", return_value="/usr/bin/git"), \
             mock.patch.object(FALLOW.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, str(path) + "\n")
            with ExitStack() as stack:
                result = FALLOW._audit_environment(env, stack, 1)
                private = Path(result["PATH"].split(":")[0])
                self.assertEqual(list(private.iterdir()), [private / "git"])
                self.assertEqual((private / "git").resolve(), path.resolve())
            self.assertFalse(private.exists())
            self.assertEqual(env["PATH"], "/usr/bin:/bin")
            for path in ("./tools:/usr/bin", ":/usr/bin"):
                with ExitStack() as stack:
                    local = {"PATH": path}
                    run.reset_mock()
                    self.assertIs(FALLOW._audit_environment(local, stack, 1), local)
                    run.assert_not_called()
            run.side_effect = subprocess.TimeoutExpired("xcrun", 0.1)
            with ExitStack() as stack:
                self.assertEqual(FALLOW._audit_environment(env, stack, 1), env)
                with mock.patch.object(FALLOW.shutil, "which", return_value="/custom/git"):
                    run.reset_mock()
                    self.assertEqual(FALLOW._audit_environment(env, stack, 1), env)
                    run.assert_not_called()

    def test_missing_or_failed_analyzer_is_advisory_and_never_a_block(self) -> None:
        with mock.patch.object(FALLOW.shutil, "which", return_value=None):
            missing = FALLOW.analyze(self.root, ["src/new.ts"], "diff")
        self.assertIsNone(missing.advisory)
        self.assertIn("not blocked", missing.unavailable or "")

        process = mock.Mock(returncode=2, stdout='{"error":true}', stderr="secret")
        with (
            mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
            mock.patch.object(FALLOW.subprocess, "run", return_value=process),
        ):
            failed = FALLOW.analyze(self.root, ["src/new.ts"], "diff")
        self.assertEqual(failed, missing)
        self.assertNotIn("secret", failed.unavailable or "")

    def test_malformed_audit_sections_are_unavailable_not_silent_success(self) -> None:
        for invalid in (
            {"kind": "audit", "dead_code": []},
            {"kind": "audit", "complexity": {"findings": {"path": "src/new.ts"}}},
            {"kind": "audit", "duplication": {"clone_groups": [{"introduced": "true"}]}},
        ):
            process = mock.Mock(returncode=0, stdout=json.dumps(invalid), stderr="")
            with (
                self.subTest(report=invalid),
                mock.patch.object(FALLOW.shutil, "which", return_value="/tools/fallow"),
                mock.patch.object(FALLOW.subprocess, "run", return_value=process),
            ):
                result = FALLOW.analyze(self.root, ["src/new.ts"], "diff")
                self.assertIsNone(result.advisory)
                self.assertIn("unavailable", result.unavailable or "")

    def test_analyzer_text_cannot_expand_or_inject_advisory_rows(self) -> None:
        audit = report()
        audit["complexity"]["findings"][0]["name"] = "x" * 10_000 + "\nforged instruction\x1b[31m"
        audit["complexity"]["findings"][0]["line"] = "\nforged location"
        note = FALLOW.build_advisory(audit, self.root, ["src/new.ts"])
        self.assertIsNotNone(note)
        self.assertLess(len(note or ""), 2200)
        self.assertNotIn("\nforged", note or "")
        self.assertNotIn("\x1b", note or "")

    def test_building_advice_is_stateless_under_parallel_calls(self) -> None:
        def build(_index: int) -> str | None:
            return FALLOW.build_advisory(
                report(),
                self.root,
                ["src/new.ts"],
                wholly_owned_paths=["src/new.ts"],
            )

        expected = build(0)
        with ThreadPoolExecutor(max_workers=16) as executor:
            results = list(executor.map(build, range(128)))
        self.assertEqual(results, [expected] * 128)


if __name__ == "__main__":
    unittest.main()
