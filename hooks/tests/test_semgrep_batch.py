"""Only complete Semgrep reports can supply a result for each snapshot."""

import json
import shutil
import unittest

from test_code_quality import QUALITY as q


BATCH = q._quality_module("semgrep_batch")
FIRST = "/fixture/source0.ts"
SECOND = "/fixture/source1.ts"


def finding(path, *, line=1):
    return {"check_id": "mainframe.test", "path": path, "start": {"line": line},
            "end": {"line": line}, "extra": {"message": "matched metavariable"}}


def report(results=(), *, scanned=(FIRST, SECOND), **overrides):
    return json.dumps({"results": list(results), "errors": [],
                       "paths": {"scanned": list(scanned)}, **overrides}).encode()


class SemgrepBatchTests(unittest.TestCase):
    def test_scanner_target_order_does_not_change_request_order(self):
        first = finding(FIRST)
        second = finding(SECOND, line=4)
        another = finding(FIRST, line=3)
        result = BATCH.split(report([another, second, first], scanned=[SECOND, FIRST]), [FIRST, SECOND])
        self.assertEqual([json.loads(item) for item in result], [
            {"results": [another, first], "errors": []},
            {"results": [second], "errors": []},
        ])

    def test_clean_target_requires_explicit_complete_manifest(self):
        expected = {"results": [], "errors": []}
        self.assertEqual(json.loads(BATCH.split(report([finding(FIRST)]), [FIRST, SECOND])[1]), expected)
        for scanned in ([], [FIRST], [FIRST, FIRST], [FIRST, SECOND, SECOND], [FIRST, "source1.ts"],
                        [FIRST, "/wrong/source1.ts"], [FIRST, {"path": SECOND}]):
            with self.subTest(scanned=scanned), self.assertRaises(ValueError):
                BATCH.split(report([finding(FIRST)], scanned=scanned), [FIRST, SECOND])

    def test_ambiguous_request_or_finding_is_rejected(self):
        for targets in ([], [FIRST, FIRST], [FIRST, "source1.ts"]):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                BATCH.split(report(), targets)
        for bad in ([finding("source1.ts")], [finding("/different/source1.ts")],
                    [finding(FIRST), finding(FIRST)], [finding(FIRST, line=True)],
                    [{**finding(FIRST), "extra": {"message": ["wrong type"]}}],
                    [{**finding(FIRST), "end": {"line": 0}}], [{}], [None]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                BATCH.split(report(bad), [FIRST, SECOND])

    def test_partial_or_malformed_report_is_rejected(self):
        for malformed in (
            b"no JSON", b"\xff", b"[]", b'{"results":[],"paths":{}}', report(paths={}),
            report(errors=[{"type": "Timeout"}]), report(errors=None),
            report(paths={"scanned": [FIRST, SECOND], "skipped": [{"path": SECOND}]}),
            report(skipped_rules=[{"rule_id": "mainframe.test"}]),
            report(time={"fixpoint_timeouts": [{"path": SECOND}]}),
            report(time=False), report(time={"fixpoint_timeouts": False}),
            report().replace(b'"results": []', b'"results": [], "results": []'),
            report().replace(b'"errors": []', b'"errors": [], "time": NaN'),
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                BATCH.split(malformed, [FIRST, SECOND])

    def test_oversized_report_is_rejected(self):
        oversized = report().ljust(BATCH.MAX_REPORT_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "too large"):
            BATCH.split(oversized, [FIRST, SECOND])

    def test_native_semgrep_reports_each_absolute_target(self):
        executable = shutil.which("semgrep")
        self.assertIsNotNone(executable, "The prepared Semgrep analyzer is required")
        source = "check(value);\n"
        config = {"rules": [{
            "id": "mainframe.test", "languages": ["javascript", "typescript"],
            "pattern": "check($X)", "severity": "WARNING", "message": "checked $X",
        }]}
        data, targets = q._semgrep_report(executable, [source, "const ok = 0;\n"], ".ts", config, native=True)
        clean_report, positive_report = BATCH.split(data, targets[::-1])
        self.assertEqual(json.loads(clean_report), {"results": [], "errors": []})
        self.assertEqual(json.loads(positive_report)["results"][0]["extra"]["message"], "checked value")
        rows = q._parse_semgrep_findings(positive_report, source, {"mainframe.test": "checked"}, "test")
        self.assertEqual([(row.label, row.line) for row in rows], [("checked", 1)])
