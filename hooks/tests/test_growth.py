"""Size advice across a sequence of attributed edits."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_code_quality import QUALITY, source_lines


class GrowthTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        self.state = root / "state"
        self.file = self.project / "service.java"
        self.file.write_text(source_lines(805))
        self.count = 0

    def edit(self, content, *, scope="scope", success=True):
        self.count += 1
        args = scope, self.project, str(self.count)
        self.assertEqual(QUALITY.capture_before(*args, [self.file], state_root=self.state),
                         QUALITY.QualityResult())
        if success:
            self.file.write_text(content)
        result = QUALITY.record_after(*args, succeeded=success, state_root=self.state)
        self.assertIsNone(result.block_reason)
        self.assertEqual(QUALITY.record_after(*args, state_root=self.state), QUALITY.QualityResult())
        return result.advisory or ""

    def test_file_and_component_growth_survive_other_findings(self):
        path = self.project / ("parent/" * 24 + "Feature.tsx")
        findings = [QUALITY.GrowthFinding(path, "file", None, None, 400, 401),
                    QUALITY.GrowthFinding(path, "TypeScript function", "Feature", 17, 100, 101)]
        growth = QUALITY._growth_advisory(findings, self.project)
        note = QUALITY._join_notes("Code quality\n  - TODO", "Code review\n  - Review this change",
                                   growth, "Unavailable\n  - scanner")
        self.assertLessEqual(len(note), QUALITY.MAX_ADVISORY_CHARS)
        for word in ("TODO", "no forced split", "400 -> 401", "`Feature`", "100 -> 101", "scanner"):
            self.assertIn(word, note)

    def test_javascript_dialects_are_routed_only_on_reliable_edit_snapshots(self):
        dialects = {"js": "js", "jsx": "js", "mjs": "js", "cjs": "js",
                    "ts": "ts", "cts": "ts", "mts": "ts", "tsx": "tsx"}
        self.assertEqual({"." + ext for ext in dialects}, QUALITY._NODE_EXTENSIONS)
        for ext, dialect in dialects.items():
            with self.subTest(ext=ext):
                self.file = self.project / ("service." + ext)
                self.file.write_text("function Service() {\n" + "    paint();\n" * 98 + "}\n")
                transport = Mock(MAX_SOURCE=256 * 1024)
                transport.resolve.return_value = {dialect: Path("verified")}
                transport.spans.side_effect = [[["Service", 1, 100]], [["Service", 1, 101]]]
                with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                        patch.object(QUALITY, "_node_findings", return_value=[]):
                    note = self.edit(self.file.read_text().replace("}", "    paint();\n}"))
                    self.assertIn("Service", note)
                    self.assertIn("100 -> 101", note)
                    self.assertEqual(QUALITY.check_completion("scope", self.project, state_root=self.state),
                                     QUALITY.QualityResult())
                self.assertEqual([call.args[1] for call in transport.spans.call_args_list], [dialect] * 2)

    def test_php_identity_folds_only_ascii_and_preserves_display_spelling(self):
        self.file = self.project / "catalog.php"
        self.file.write_text("<?php namespace App; class Item { function Render() {} }\n"
                             "if ($test) { function Load() {} } else { function LOAD() {} }\n"
                             "function Ä() {} function ä() {}\n")
        transport = Mock(MAX_SOURCE=256 * 1024)
        transport.resolve.return_value = {"php": Path("verified")}
        transport.spans.return_value = [
            [r"App\Item::Render", 1, 1], [r"App\Load", 2, 1], [r"App\LOAD", 2, 1],
            [r"App\Ä", 3, 1], [r"App\ä", 3, 1],
        ]
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport):
            scan = QUALITY._read_edit_scans([self.file], self.project, QUALITY.time.monotonic() + 5)[self.file]
        functions = scan.growth.functions
        self.assertEqual(functions[QUALITY._state_key(r"app\item::render")].name, r"App\Item::Render")
        self.assertIsNone(functions[QUALITY._state_key(r"app\load")])
        self.assertEqual(len(functions), 4)

    def test_templates_cannot_displace_blocking_paths_in_a_bulk_edit(self):
        templates = [self.project / f"{i}.phtml" for i in range(QUALITY.MAX_FILES_PER_EDIT)]
        result = QUALITY.capture_before("scope", self.project, "batch", [*templates, self.file],
                                        state_root=self.state)
        self.assertIn("more code paths", result.advisory)
        self.file.write_text("// TODO: verify this change\n")
        QUALITY.record_after("scope", self.project, "batch", succeeded=True, state_root=self.state)
        stop = QUALITY.check_completion("scope", self.project, state_root=self.state)
        self.assertIn("service.java", stop.block_reason or "")

    def test_existing_reviews_get_first_use_of_the_shared_budget(self):
        files = [self.project / name for name in (
            "View.kt", "item.php", "lib.rs", "View.tsx", "Store.java", "worker.go", "helper.js", "build.gradle.kts",
        )]
        for path in files:
            path.write_text("")
        transport = Mock(MAX_SOURCE=256 * 1024)
        order = ["go", "tsx", "js", "rust", "php", "kotlin", "java", "kotlin"]
        transport.resolve.return_value = dict.fromkeys(order, Path("verified"))
        transport.spans.return_value = []
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_node_findings", return_value=[]), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]):
            QUALITY._read_edit_scans(files, self.project, QUALITY.time.monotonic() + 5)
        self.assertEqual([call.args[1] for call in transport.spans.call_args_list], order)

    def test_incomplete_transport_does_not_drop_core_scans(self):
        path = self.project / "service.go"
        path.write_text("package p\n// TODO: keep this finding\n")
        broken = Mock(spec=["resolve"])
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=broken), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]):
            scan = QUALITY._read_edit_scans([path], self.project, QUALITY.time.monotonic() + 5)[path]
        self.assertEqual(scan.growth.lines, 2)
        self.assertTrue(any(row.blocking and "TODO" in row.label for row in scan.rows))
        self.assertEqual([issue.key for issue in scan.issues], ["scanner:go-functions"])

    def test_first_mac_parser_launch_can_be_cold_but_never_extends_scan_deadline(self):
        paths = [self.project / name for name in ("first.go", "next.go")]
        for path in paths:
            path.write_text("package p\n")
        transport = Mock(resolve=Mock(return_value={"go": Path("verified")}), MAX_SOURCE=256 * 1024)
        def analyze(binary, language, text, *, run):
            run([binary, "functions-v1", language], timeout=0.6)
            return []
        transport.spans.side_effect = analyze
        with patch("sys.platform", "darwin"), patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]), \
                patch.object(QUALITY.subprocess, "run") as run:
            QUALITY._read_edit_scans(paths, self.project, QUALITY.time.monotonic() + 5)
            self.assertEqual([call.kwargs["timeout"] for call in run.call_args_list], [1.5, 0.6])
            run.reset_mock()
            QUALITY._read_edit_scans(paths[:1], self.project, QUALITY.time.monotonic() + 0.4)
            self.assertLessEqual(run.call_args.kwargs["timeout"], 0.4)

    def test_native_timeout_and_ambiguity_are_local_to_each_snapshot(self):
        slow, fast = (self.project / name for name in ("slow.go", "fast.go"))
        for path in (slow, fast):
            path.write_text("package p\nfunc F() {}\n")
        transport = Mock(resolve=Mock(return_value={"go": Path("verified")}), MAX_SOURCE=256 * 1024)
        transport.spans.side_effect = [subprocess.TimeoutExpired("go", 0.6),
                                    [["init", 1, 1], ["init", 2, 1], ["F", 2, 1]]]
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]):
            scans = QUALITY._read_edit_scans([slow, fast], self.project, QUALITY.time.monotonic() + 5)
        self.assertIn("scanner:go-functions", [issue.key for issue in scans[slow].issues])
        self.assertIsNone(scans[slow].growth.functions)
        functions = scans[fast].growth.functions
        self.assertIsNone(functions[QUALITY._state_key("init")])
        self.assertEqual(functions[QUALITY._state_key("F")].lines, 1)

    def test_go_without_two_reliable_snapshots_keeps_file_and_blocker(self):
        self.file = self.project / "service.go"
        self.file.write_text("package p\n")
        transport = Mock(resolve=Mock(return_value={"go": Path("verified")}), MAX_SOURCE=256 * 1024)
        transport.spans.side_effect = [None, [["F", 2, 401]]]
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]):
            note = self.edit("package p\nfunc F() {\n" + "\tprintln(1)\n" * 399 + "}\n// TODO: finish\n")
            self.assertIn("crossed 400", note)
            self.assertNotIn("Go function", note)
            self.assertIn("TODO", QUALITY.check_completion("scope", self.project, state_root=self.state).block_reason)
            self.assertEqual(transport.spans.call_count, 2)

    def test_native_pass_skips_gofmt_errors_and_oversize_sources(self):
        path = self.project / "broken.go"
        path.write_text("package p\nprintln(1)\n")
        transport = Mock(resolve=Mock(return_value={"go": Path("verified")}), MAX_SOURCE=128)
        issue = QUALITY._syntax_finding("Go", 2, "expected declaration", path.read_text())
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_sdk_syntax_findings", side_effect=[[issue], []]):
            QUALITY._read_edit_scans([path], self.project, QUALITY.time.monotonic() + 5)
            path.write_text("package p\n" + "// pad\n" * 100)
            scans = QUALITY._read_edit_scans([path], self.project, QUALITY.time.monotonic() + 5)
        self.assertEqual(scans[path].growth.lines, 101)
        transport.spans.assert_not_called()

    def test_many_small_edits_report_only_net_growth_and_restart_after_notice(self):
        for size in (845, 945, 905, 1004):
            self.assertEqual(self.edit(source_lines(size)), "")
        self.assertEqual(self.edit("", success=False), "")
        note = self.edit(source_lines(1005))
        self.assertIn("service.java", note)
        self.assertIn("805 -> 1005", note)
        self.assertNotIn("crossed 400", note)
        self.assertEqual(self.edit(source_lines(1204)), "")
        self.assertIn("1005 -> 1505", self.edit(source_lines(1505)))
        self.assertEqual(self.edit(source_lines(550)), "")
        self.assertIn("550 -> 750", self.edit(source_lines(750)))
        self.assertEqual(QUALITY.check_completion("scope", self.project, state_root=self.state),
                         QUALITY.QualityResult())

    def test_growth_step_depends_on_unreported_base_even_across_bands(self):
        for base, step in ((1199, 200), (1200, 100), (1999, 100), (2000, 50),
                           (2999, 50), (3000, 25), (7000, 25)):
            with self.subTest(base=base):
                self.file = self.project / f"worker{base}.java"
                self.file.write_text(source_lines(base))
                self.assertEqual(self.edit(source_lines(base + step - 1)), "")
                self.assertEqual(self.edit(source_lines(base + 1)), "")
                self.assertIn(f"{base} -> {base + step}", self.edit(source_lines(base + step)))
        self.assertEqual(self.edit(source_lines(410)), "")
        self.assertEqual(self.edit(source_lines(609)), "")
        self.assertIn("410 -> 610", self.edit(source_lines(610)))

    def test_test_advice_is_specific_to_relative_path_and_preserves_assertions(self):
        workspace = self.project / "tests"
        def advice(*names):
            return QUALITY._growth_advisory([
                QUALITY.GrowthFinding(workspace / name, "file", None, None, 3000, 3025)
                for name in names], workspace)
        for name in ("tests/api.rs", "test_api.py", "api_test.go", "View.spec.tsx",
                     "api.test.js", "__tests__/view.ts", "ServiceTest.java", "test-upgrade.sh"):
            note = advice(name)
            self.assertIn("assertions", note, name)
            self.assertNotIn("Trace callers", note)
        for name in ("app.go", "contest.ts", "latest/api.php", "Testament.java"):
            self.assertNotIn("assertions", advice(name))
        mixed = advice("api.go", "api_test.go")
        for text in ("Trace callers", "assertions", "api_test.go"):
            self.assertIn(text, mixed)

    def test_file_policy_covers_code_except_sql_and_includes_php_templates(self):
        for extension in QUALITY._EDIT_EXTENSIONS:
            with self.subTest(extension=extension):
                current = QUALITY._growth_metrics("\n" * 800, extension)
                if extension not in QUALITY.CODE_EXTENSIONS | {".phtml", ".css"} or extension == ".sql":
                    self.assertIsNone(current)
                    continue
                before = {"available": True, "growth": {"lines": 600}}
                scan = QUALITY.ScanResult([], frozenset(), (), "current", current)
                row, = QUALITY._growth_findings(self.file.with_suffix(extension), before, scan, {}, 0)
                self.assertEqual((row.before, row.after), (600, 800))

    def test_low_confidence_marker_scan_still_measures_ruby_growth(self):
        self.file = self.project / "service.rb"
        self.file.write_text(source_lines(510))
        with patch.object(QUALITY, "_code_and_comments", return_value=None):
            capture = QUALITY.capture_before("ruby", self.project, "edit", [self.file], state_root=self.state)
            self.assertIn("marker parsing is unavailable", capture.advisory)
            self.file.write_text(source_lines(710))
            result = QUALITY.record_after("ruby", self.project, "edit", state_root=self.state)
        self.assertIn("510 -> 710", result.advisory)

    def test_same_size_external_change_and_scope_break_continuity(self):
        self.assertEqual(self.edit(source_lines(990)), "")
        self.file.write_text(source_lines(990).replace("value_", "other_"))
        self.assertEqual(self.edit(source_lines(1010)), "")
        self.assertEqual(self.edit(source_lines(1190), scope="other"), "")
        self.assertEqual(self.edit(source_lines(1260)), "")
        self.assertIn("1190 -> 1390", self.edit(source_lines(1390)))

    def test_overlap_cannot_count_the_same_postimage_twice(self):
        args = "scope", self.project
        for operation, size in (("a", 905), ("b", 1005)):
            QUALITY.capture_before(*args, operation, [self.file], state_root=self.state)
            self.file.write_text(source_lines(size))
        first = QUALITY.record_after(*args, "a", state_root=self.state)
        self.assertIn("805 -> 1005", first.advisory)
        self.assertEqual(QUALITY.record_after(*args, "b", state_root=self.state), QUALITY.QualityResult())
        self.assertEqual(self.edit(source_lines(1105)), "")
        self.assertIn("1005 -> 1205", self.edit(source_lines(1205)))

    def test_duplicate_qualified_names_do_not_transfer_growth(self):
        self.file = self.project / "conditional.py"
        long = "def run():\n" + "    pass\n" * 100
        short = "def run():\n" + "    pass\n" * 60
        self.file.write_text(long + short)
        with patch.object(QUALITY, "_python_findings", return_value=[]):
            self.assertEqual(self.edit(long), "")
            self.assertEqual(self.edit(short + long), "")
            self.assertIn("other", self.edit(short + long + long.replace("run", "other")))

    def test_excess_growth_state_is_discarded_without_losing_other_checks(self):
        self.file = self.project / "many.py"
        def methods(n):
            return "".join(f"def run{i}():\n" + "    pass\n" * n for i in range(5))
        self.file.write_text(methods(61))
        with patch.object(QUALITY, "_python_findings", return_value=[]), patch.object(QUALITY, "MAX_GROWTH_BASES", 3):
            self.assertEqual(self.edit(methods(62)), "")
            state = QUALITY._state_path("scope", self.project, "mainframe", self.state)
            data = json.loads(state.read_text())
            entry, = data["growth"].values()
            self.assertEqual(len(entry["bases"]), 3)
            data["growth"]["invalid"] = {**entry, "bases": dict.fromkeys("abcd", 61)}
            state.write_text(json.dumps(data))
            self.assertIn("grew by 40", self.edit(methods(101)))
            self.assertNotIn("invalid", json.loads(state.read_text()).get("growth", {}))

    def test_file_and_python_method_have_independent_review_points(self):
        self.file = self.project / "module.py"
        def module(lines, padding):
            return ("class Owner:\n    async def private_method(self):\n"
                    + "        pass\n" * (lines - 1) + "# padding\n" * padding)
        self.file.write_text(module(60, 339))
        with patch.object(QUALITY, "_python_findings", return_value=[]):
            first = self.edit(module(61, 339))
            self.assertIn("400 -> 401", first)
            self.assertIn("60 -> 61", first)
            self.assertEqual(self.edit(module(100, 440)), "")
            data = QUALITY._state_path("scope", self.project, "mainframe", self.state).read_text()
            for private in ("private_method", "padding", "module.py"):
                self.assertNotIn(private, data)
            method = self.edit(module(101, 440))
            self.assertIn("Owner.private_method", method)
            self.assertIn("61 -> 101", method)
            self.assertNotIn("crossed 60", method)
            self.assertIn("401 -> 601", self.edit(module(101, 499)))

    def test_growth_cannot_hide_a_blocking_finding(self):
        self.assertEqual(self.edit(source_lines(810)), "")
        state = QUALITY._state_path("scope", self.project, "mainframe", self.state)
        data = json.loads(state.read_text())
        data["growth"] = {"invalid": {"updated": "yesterday"}}
        state.write_text(json.dumps(data))
        note = self.edit(source_lines(1010) + "// TODO: finish this change\n")
        self.assertIn("Code structure review", note)
        self.assertIn("TODO", note)
        self.assertLessEqual(len(note), QUALITY.MAX_ADVISORY_CHARS)
        stop = QUALITY.check_completion("scope", self.project, state_root=self.state)
        self.assertIn("TODO", stop.block_reason)
        self.assertNotIn("structure", stop.block_reason)

    def test_growth_window_expires_and_does_not_store_a_path_history(self):
        self.assertEqual(self.edit(source_lines(995)), "")
        state = QUALITY._state_path("scope", self.project, "mainframe", self.state)
        now = QUALITY.time.time()
        with patch.object(QUALITY.time, "time", return_value=now + 3601):
            self.assertEqual(self.edit(source_lines(1010)), "")
        with patch.object(QUALITY, "MAX_GROWTH_PATHS", 2):
            for i in range(3):
                self.file = self.project / f"another_{i}.java"
                self.file.write_text(source_lines(410))
                self.assertEqual(self.edit(source_lines(420)), "")
        self.assertEqual(len(json.loads(state.read_text())["growth"]), 2)

    def test_native_metrics_skip_missing_inputs_and_short_outputs_only(self):
        transport = Mock(MAX_SOURCE=256 * 1024)
        transport.resolve.return_value = {"ts": Path("verified")}
        transport.spans.side_effect = lambda binary, lang, text, **kw: [["run", 1, len(text.splitlines())]]

        def body(size):
            return "function run() {\n" + "    paint();\n" * (size - 2) + "}\n"

        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_node_findings", return_value=[]):
            self.file = self.project / "work.ts"
            self.assertFalse(self.edit(body(5)))
            transport.resolve.assert_not_called()
            self.assertIn("5 -> 101", self.edit(body(101)))
            self.assertEqual(transport.spans.call_count, 2)
            self.file = self.project / "service.ts"
            self.assertIn("0 -> 101", self.edit(body(101)))
            self.assertEqual(transport.spans.call_count, 3)
