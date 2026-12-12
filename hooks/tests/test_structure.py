"""Optional ownership and structure hints never supersede quality checks."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_code_quality import QUALITY


class StructureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.work, self.state = root / "work", root / "state"
        self.work.mkdir()
        self.args = "session", self.work, "edit"

    def test_existing_entrypoint_before_creation_both_directions(self):
        for i, (new, other) in enumerate((
                ("View.tsx", "View/index.tsx"), ("form/index.jsx", "form.ts"),
                ("store.py", "store/__init__.py"), ("orders/mod.rs", "orders.rs"),
                ("review.ts", "review.js"), ("Panel.tsx", "Panel.ts"),
                ("Widget.tsx", "Widget.js"))):
            with self.subTest(new=new):
                path, owner = self.work / new, self.work / other
                owner.parent.mkdir(exist_ok=True)
                owner.write_text("private_body")
                args = "session", self.work, str(i)
                with patch.object(QUALITY, "_read_scan", return_value=QUALITY.ScanResult(
                        [], frozenset(), (), "missing", QUALITY.GrowthMetrics(0, None))):
                    result = QUALITY.capture_before(*args, [path], state_root=self.state)
                self.assertIsNone(result.block_reason)
                self.assertIn(other, result.advisory or "")
                self.assertNotIn("private_body", result.advisory)

    def test_test_guidance_and_pairs_survive_a_short_blocking_note(self):
        rows = [QUALITY.GrowthFinding(self.work / "tests" / "test_metrics.ts",
                                      "TypeScript function", name, i, 100, 101)
                for i, name in enumerate(("testPricing", "testQuantity"), 1)]
        hint = "compare matching bodies at 3/5 · check groups for shared state at 2/4"
        review = QUALITY._growth_advisory(rows, self.work, hint)
        note = QUALITY._join_notes("Code quality\n  - TODO", review)
        for word in ("TODO", "assertions", "3/5", "2/4", "testPricing"):
            self.assertIn(word, note)
        crowded = QUALITY._join_notes("a"*240, "b"*240, "c"*240, review)
        self.assertIn("assertions", crowded)
        self.assertLessEqual(len(crowded), QUALITY.MAX_ADVISORY_CHARS)

    def test_owner_search_skips_existing_targets_and_linked_candidates(self):
        file = self.work / "orders.rs"
        (self.work / "orders").mkdir()
        owner = self.work / "orders/mod.rs"
        owner.touch()
        file.touch()
        self.assertIsNone(QUALITY.capture_before(*self.args, [file], state_root=self.state).advisory)
        (self.work / "linked").symlink_to(self.work / "orders")
        args = "session", self.work, "link"
        result = QUALITY.capture_before(*args, [self.work / "linked.rs"], state_root=self.state)
        self.assertIsNone(result.advisory)

    def test_retained_transport_sees_only_its_supported_languages(self):
        go, css = self.work / "orders.go", self.work / "view.css"
        go.write_text("package orders\n")
        css.write_text(".x {}")
        old = Mock(spec=["PINS", "MAX_SOURCE", "resolve", "spans"], PINS={"go": "go_pin"}, MAX_SOURCE=512)
        old.resolve.side_effect = lambda languages: {lang: Path(old.PINS[lang]) for lang in languages}
        old.spans.return_value = []
        scans = {p: QUALITY.ScanResult([], frozenset(), (),
                                      QUALITY._read_source(p, self.work).revision,
                                      QUALITY.GrowthMetrics(1, None)) for p in (go, css)}
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=old):
            QUALITY._add_native_growth(scans, self.work, QUALITY.time.monotonic() + 1)
        self.assertEqual(scans[go].growth.functions, {})
        self.assertIsNone(scans[css].growth.functions)
        self.assertFalse(any(scan.issues for scan in scans.values()))

    def test_stale_and_expired_hints_never_run(self):
        path = self.work / "view.ts"
        path.write_text("changed")
        transport = Mock(MAX_SOURCE=256)
        args = transport, Path("verified"), "ts"
        now = QUALITY.time.monotonic()
        revision = QUALITY._read_source(path, self.work).revision
        self.assertFalse(QUALITY._structure_hint(path, self.work, revision, 0, *args))
        self.assertFalse(QUALITY._structure_hint(path, self.work, "old", now + 1, *args))
        transport.structure.assert_not_called()

    def growth(self, error=None):
        file = self.work / "orders.go"
        source = "package orders\nfunc a() { b() }\nfunc b() {}\nfunc c() { d() }\nfunc d() {}\n"
        file.write_text(source)
        transport = Mock(MAX_SOURCE=262144, resolve=Mock(return_value={
            "go": Path("verified"), "structure-go": Path("verified")}))
        transport.spans.return_value = [[name, i, 1] for i, name in enumerate("abcd", 2)]
        transport.structure.side_effect = error
        transport.structure.return_value = [["clone", 3, 5], ["groups", 2, 4]]
        with patch.object(QUALITY, "NATIVE_FUNCTIONS", return_value=transport), \
                patch.object(QUALITY, "_sdk_syntax_findings", return_value=[]):
            QUALITY.capture_before(*self.args, [file], state_root=self.state)
            transport.structure.assert_not_called()
            file.write_text(source + "// pad\n" * 400 + "// TODO: finish\n")
            result = QUALITY.record_after(*self.args, state_root=self.state)
            self.assertIn("TODO", result.advisory)
            self.assertIn("5 -> 406", result.advisory)
            self.assertIsNone(result.block_reason)
            self.assertIn("TODO", QUALITY.check_completion(
                "session", self.work, state_root=self.state).block_reason)
            self.assertEqual(transport.resolve.call_count, 2)
            transport.structure.assert_called_once()
            return result.advisory

    def test_match_lines_and_group_lines_reach_growth_note(self):
        note = self.growth()
        self.assertIn("3/5", note)
        self.assertIn("2/4", note)

    def test_unavailable_optional_inspection_keeps_file_and_blocker(self):
        self.assertNotIn("3/5", self.growth(TimeoutError()))

    def test_rule_key_is_never_the_display_name(self):
        for extension, language in ((".css", "css"), (".sh", "bash"), (".bash", "bash")):
            path = self.work / ("source" + extension)
            current = QUALITY._growth_metrics("\n" * 101, extension)
            self.assertIsNotNone(current)
            key = QUALITY._state_key("opaque")
            metric = QUALITY.FunctionMetric("opaque", 1, 101)
            current = current._replace(functions={key: metric})
            scan = QUALITY.ScanResult([], frozenset(), (), "current", current)
            before = {"available": True, "growth": {"functions": {key: 100}, "lines": 100}}
            rows = QUALITY._growth_findings(path, before, scan, {}, 0)
            note = QUALITY._growth_advisory(rows, self.work)
            self.assertIn("100 -> 101", note)
            self.assertIn("CSS rule" if language == "css" else "Shell function", note)
            if language == "css":
                self.assertNotIn("opaque", note)
        self.assertNotIn(".zsh", QUALITY._NATIVE_DIALECT)
