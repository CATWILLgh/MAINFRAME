"""Small records exercise performance acceptance without running a benchmark."""
import unittest

from probes import quality_regression as check


def report():
    yield {"run": "a"*32, "hooks_sha256": "b"*64,
           "workload": dict(case="tracked-v3", checkpoint=25, workers=3, waves=2, projects=1, pause=0,
                            delayed=True, native=True, versions=dict.fromkeys(("fallow", "oxlint", "semgrep"), "test"),
                            screen=True, host=["os", "arch", "release", 2, "python"])}
    for wave in (1, 2):
        yield {"wave": wave}
        for name in (["PreToolUse"] + (["delayed"] if wave == 1 else []) + ["PostToolUse", "replay", "Stop"]):
            yield dict(phase=name, cpu_ms=50, elapsed_ms=[10, 15, 20], results=dict(codex={"passed": 2},
                                                                                  zcode={"passed": 1}))
        for product, count in (("codex", 2), ("zcode", 1)):
            yield dict(product=product, events=wave*count, operations=wave*count, pending=0,
                       scopes=count, receipts=count, scans=count, bytes=100, warned=0, claims=wave*count)
    yield {"complete": True, "peak_child_kib": 1000, "fallow_controls": ["codex", "zcode"]}


class RegressionTests(unittest.TestCase):
    def test_instrumented_load_cannot_be_a_timing_baseline(self):
        rows = list(report())
        rows[0]["workload"]["profile"] = True
        with self.assertRaises(ValueError):
            check.collect(rows)
        del rows[0]["workload"]["profile"]
        rows[4]["profiles"] = [{}, {}, {}]
        with self.assertRaises(ValueError):
            check.collect(rows)

    def test_tail_uses_all_attempts_and_keeps_each_adapter_separate(self):
        rows = list(report())
        rows[4]["elapsed_ms"] = [5, 15, 100]
        metrics = check.collect(rows)[1]
        self.assertEqual(metrics["codex.PostToolUse.max_ms"], 100)
        self.assertEqual(metrics["codex.PostToolUse.p95_ms"], 100)
        self.assertEqual(metrics["zcode.PostToolUse.p99_ms"], 15)
        self.assertEqual(metrics["cpu_ms"], 450)

    def test_truncated_divergent_and_failed_series_never_count_as_clean(self):
        base = list(report())
        for rows in (base[:-1], base + base[-1:], base + [False], base[:3] + base[4:]):
            with self.assertRaises(ValueError):
                check.collect(rows)
        for index, key, value in ((2, "phase", "Stop"), (3, "elapsed_ms", [1]), (4, "cpu_ms", True),
                                  (4, "elapsed_ms", [10, 15, float("nan")]), (7, "pending", 1),
                                  (7, "events", 1), (7, "warned", 1), (7, "claims", 0), (-1, "complete", False),
                                  (7, "scans", 1), (-1, "fallow_controls", ["codex"]), (0, "hooks_sha256", "incomplete")):
            rows = list(report())
            rows[index][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check.collect(rows)
        base[4]["results"]["zcode"]["passed"] = 0
        with self.assertRaises(ValueError):
            check.collect(base)

    def test_budget_and_workload_are_independent(self):
        before = check.collect(report())
        rows = list(report())
        with self.assertRaisesRegex(ValueError, "independent"):
            check.compare(before, check.collect(rows), 20)
        rows[0]["run"] = "c"*32
        with self.assertRaisesRegex(ValueError, "fingerprints"):
            check.compare(before, check.collect(rows), 20)
        self.assertEqual(check.compare(before, check.collect(rows), 20, same_build=True), [])
        rows[0]["hooks_sha256"] = "d"*64
        with self.assertRaisesRegex(ValueError, "fingerprints"):
            check.compare(before, check.collect(rows), 20, same_build=True)
        rows[-1]["peak_child_kib"] = 1200
        self.assertEqual(check.compare(before, check.collect(rows), 20), [])
        self.assertEqual(check.compare(before, check.collect(rows), 19), ["peak_child_kib"])
        rows[0]["workload"]["native"] = False
        with self.assertRaises(ValueError):
            check.compare(before, check.collect(rows), 50)

    def test_deadline_miss_cannot_hide_inside_a_small_relative_latency_change(self):
        rows = list(report())
        rows[4]["elapsed_ms"] = [1999, 4999, 10]
        before = check.collect(rows)
        rows[0].update(run="d"*32, hooks_sha256="e"*64)
        rows[4]["elapsed_ms"] = [2000, 5000, 10]
        self.assertCountEqual(check.compare(before, check.collect(rows), 20),
                              ["codex.PostToolUse.missed_2s", "zcode.PostToolUse.missed_5s"])
