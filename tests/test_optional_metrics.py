"""Optional parser protocols must coexist with older local accelerators."""
import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

import test_native_bundle
import test_native_dispatch
from installer import function_metrics as metrics
from installer import native_dispatch
from installer.core import transact
from installer.native_bundle import Bundle, read_build


OPTIONAL = {"systems": ("bash", "structure-go", "structure-rust", "structure-java", "structure-php"),
            "web": ("css", "structure-js", "structure-ts", "structure-tsx"),
            "kotlin": ("structure-kotlin",)}
REQUESTED = {"go", "ts", *OPTIONAL["systems"], *OPTIONAL["web"], *OPTIONAL["kotlin"]}
REPEATED = "paint();" * 16


class TransportTests(unittest.TestCase):
    def test_batch_capabilities_require_independent_pins(self):
        fixture = test_native_bundle.TransportTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        expected = {"systems": ("go", "rust", "php", "java", "bash"),
                    "web": ("js", "ts", "tsx", "css"), "kotlin": ("kotlin",)}
        requested = {f"batch-{lang}": fixture.paths[group]
                     for group, languages in expected.items() for lang in languages}
        self.assertEqual(metrics.resolve(set(requested)), {})
        for group, languages in expected.items():
            fixture.info.update({f"{lang}_batch_sha256": fixture.parts[group] for lang in languages})
        fixture.write()
        self.assertEqual(metrics.resolve(set(requested)), requested)
        fixture.info["ts_batch_sha256"] = fixture.parts["systems"]
        fixture.write()
        self.assertEqual(metrics.resolve({"ts", "batch-ts"}), {"ts": fixture.paths["web"]})

    def test_batch_probe_requires_ordered_spans_and_null_failure(self):
        key = "batch-go"
        correct = b'[[["F",2,1]],null,[["F",3,1]]]'
        for output in (correct, b'[[["F",3,1]],null,[["F",2,1]]]', correct.replace(b"null", b"[]")):
            with self.subTest(output=output), patch.object(native_dispatch.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, output, b"")
                pins = native_dispatch._probe_metrics("parser", "sha", [key])
                self.assertEqual(pins, {"go_batch_sha256": "sha"} if output == correct else {})
                self.assertEqual(run.call_args.args[0], ["parser", "functions-batch-v1", "go"])
                first, invalid, last = json.loads(run.call_args.kwargs["input"])
                self.assertEqual((invalid, last), ("\0", "\n" + first))

    def test_batch_preserves_per_source_rows_and_utf8(self):
        binary = Path("test")
        texts = ["é\nF", "\0", ""]
        rows = [[["F", 2, 1]], None, []]
        run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(rows).encode(), b""))
        self.assertEqual(metrics.batch_spans(binary, "ts", texts, run=run), rows)
        run.assert_called_once_with([binary, "functions-batch-v1", "ts"],
                                    input='["é\\nF","\\u0000",""]'.encode(), capture_output=True, timeout=0.6)
        run.reset_mock()
        for invalid in (["x"], [""] * 9, ["", None], ["", "\ufffd"], ["", "a" * metrics.MAX_SOURCE],
                        ["", "é" * (metrics.MAX_SOURCE // 2)], ["", "\n" * (metrics.MAX_SOURCE // 2)]):
            with self.assertRaises(ValueError):
                metrics.batch_spans(binary, "ts", invalid, run=run)
        with self.assertRaises(ValueError):
            metrics.batch_spans(None, "ts", texts, run=run)
        run.assert_not_called()

    def test_batch_accepts_the_exact_envelope_limits(self):
        texts = [""] * 8
        texts[0] = "x" * (metrics.MAX_SOURCE - len(json.dumps(texts, separators=(",", ":"))))
        rows = [[] for _ in texts]
        run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(rows).encode().ljust(65536), b""))
        self.assertEqual(metrics.batch_spans(Path("test"), "css", texts, run=run), rows)
        self.assertEqual(len(run.call_args.kwargs["input"]), metrics.MAX_SOURCE)

    def test_batch_rejects_an_invalid_envelope_or_any_invalid_item(self):
        for invalid in (None, {}, [None], [[], [], []], [[], 1], [[], ["bad"]], [[["F", 1]], []],
                        [[], [["F", True, 1]]], [[], [["F", 2, 1]]], [[["F", 1, 1]] * 1025, []],
                        [[["", 1, 1]], []], [[["F", 1, 0]], []], [[["x" * 257, 1, 1]], []]):
            with self.subTest(kind=type(invalid)), self.assertRaises(ValueError):
                run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(invalid).encode(), b""))
                metrics.batch_spans(Path("test"), "go", ["a\nb", "c"], run=run)
        for rc, stdout, stderr in ((2, b"", b""), (0, b"[[],[]]", b"secret"),
                                   (0, b"secret", b""), (0, b"[[],[]]" + b" " * 65536, b"")):
            with self.assertRaises(ValueError) as error:
                run = Mock(return_value=subprocess.CompletedProcess([], rc, stdout, stderr))
                metrics.batch_spans(Path("test"), "go", ["secret", "x"], run=run)
            self.assertNotIn("secret", str(error.exception))

    def test_old_receipts_do_not_infer_support_from_existing_pins(self):
        fixture = test_native_bundle.TransportTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.assertEqual(metrics.resolve(REQUESTED),
                         {"go": fixture.paths["systems"], "ts": fixture.paths["web"]})
        del fixture.info[metrics.BUNDLE]
        fixture.info["function_metrics_sha256"] = fixture.parts["dispatch"]
        fixture.write()
        self.assertEqual(metrics.resolve(REQUESTED | {"batch-go"}), {"go": fixture.paths["dispatch"]})
        fixture.info["go_batch_sha256"] = fixture.parts["dispatch"]
        fixture.write()
        self.assertEqual(metrics.resolve({"batch-go"}), {"batch-go": fixture.paths["dispatch"]})

    def test_optional_pins_are_independent_and_bound_to_the_correct_parser(self):
        fixture = test_native_bundle.TransportTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.info.update(bash_function_metrics_sha256=fixture.parts["systems"],
                            css_function_metrics_sha256=fixture.parts["systems"],
                            rust_structure_sha256=fixture.parts["kotlin"],
                            java_structure_sha256=fixture.parts["systems"],
                            kotlin_structure_sha256=fixture.parts["kotlin"],
                            ts_structure_sha256=fixture.parts["web"])
        fixture.write()
        fixture.paths["web"].write_bytes(b"edited")
        self.assertEqual(metrics.resolve(REQUESTED),
                         {"go": fixture.paths["systems"], "bash": fixture.paths["systems"],
                          "structure-java": fixture.paths["systems"], "structure-kotlin": fixture.paths["kotlin"],
                          "ts": None, "structure-ts": None})

    def test_structure_protocol(self):
        binary = Path("test")
        source = "function f() {}\nfunction g() {}\nfunction h() {}"
        rows = [["groups", 1, 2], ["clone", 2, 3]]
        run = Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(rows).encode(), b""))
        self.assertEqual(metrics.structure(binary, "ts", source, run=run), rows)
        run.assert_called_once_with([binary, "structure-v1", "ts"], input=source.encode(),
                                    capture_output=True, timeout=0.6)
        for invalid in [None, {}, [None], [["clone", 1]], [["groups", True, 2]],
                        [["other", 1, 2]], [["clone", 1, 4]], [["groups", 0, 1]],
                        [["clone", 2, 2]], [["groups", 2, 1]], rows * 3]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                run.return_value.stdout = json.dumps(invalid).encode()
                metrics.structure(binary, "js", source, run=run)
        run.return_value = subprocess.CompletedProcess([], 2, b"", b"")
        self.assertIsNone(metrics.structure(binary, "go", source, run=run))
        run.reset_mock()
        with self.assertRaises(ValueError):
            metrics.structure(None, "go", source, run=run)
        for invalid in ("\ufffd", "é" * metrics.MAX_SOURCE):
            self.assertIsNone(metrics.structure(binary, "tsx", invalid, run=run))
        run.assert_not_called()


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_native_dispatch.NativeDispatchTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    @unittest.skipUnless(test_native_dispatch.BINARY, "requires explicitly selected native binary")
    def test_combined(self):
        self.check_delivery("codex", (self.fixture.binary, self.fixture.checksum))

    @unittest.skipUnless(test_native_bundle.DIRECTORY, "requires explicitly selected native bundle")
    def test_split(self):
        directory = Path(test_native_bundle.DIRECTORY)
        _, parts = read_build(directory)
        self.check_delivery("zcode", Bundle(directory, test_native_bundle.bundle_hash(parts)))

    @unittest.skipUnless(test_native_dispatch.BINARY, "requires explicitly selected native binary")
    def test_styles_and_shell_registered_callbacks(self):
        self.fixture.check_growth("panel.css", b"CSS rule", ".panel {", "    color: red;", "}",
                                  line="    /* spacing */", tips=(b"cascade",))
        self.fixture.check_growth("ops.sh", b"reconcile_orders", "reconcile_orders() {", "    return 0", "}",
                                  line="    :", tips=(b"exit status",))

    @unittest.skipUnless(test_native_bundle.DIRECTORY, "requires explicitly selected native bundle")
    def test_structure_registered_callbacks(self):
        directory = Path(test_native_bundle.DIRECTORY)
        _, parts = read_build(directory)
        build = Bundle(directory, test_native_bundle.bundle_hash(parts))
        header = ("function alpha() { beta() }\nfunction beta() {" + REPEATED +
                  "}\nfunction gamma() { delta() }\nfunction delta() {" + REPEATED +
                  "}\nfunction drawPanel() {")
        self.fixture.check_growth("scene.ts", b"drawPanel", header, "    finish();", "}", build=build,
                                  tips=(b"matching bodies at 2/4", b"shared state at 1/3"))

    @unittest.skipUnless(test_native_dispatch.BINARY, "requires explicitly selected native binary")
    def test_clone_registered_callbacks(self):
        header = ("<?php\nfunction alpha() {" + REPEATED + "}\n\nfunction beta() {" + REPEATED +
                  "}\nfunction drawPanel() {")
        self.fixture.check_growth("scene.php", b"drawPanel", header, "    finish();", "}",
                                  tips=(b"matching bodies at 2/4",))

    def check_delivery(self, product, build):
        adapter = self.fixture.adapter(product)
        companion = adapter.hooks / "detectors/function_metrics.py"
        run = subprocess.run

        def legacy(command, **kwargs):
            if ("functions-batch-v1" in command or "structure-v1" in command
                    or ("functions-v1" in command and command[-1] in ("bash", "css"))):
                return subprocess.CompletedProcess(command, 1, b"", b"")
            return run(command, **kwargs)

        batch_keys = {f"batch-{lang}" for lang in ("go", "java", "rust", "php", "bash",
                                                    "js", "ts", "tsx", "css", "kotlin")}
        with patch.object(metrics, "__file__", str(companion)):
            with patch("installer.native_dispatch.subprocess.run", side_effect=legacy):
                self.fixture.apply(adapter, dispatch_build=build)
            self.assertEqual(set(metrics.resolve(REQUESTED | batch_keys)), {"go", "ts"})
            with patch("installer.native_dispatch._probe_metrics", side_effect=AssertionError):
                self.assertEqual(adapter.plan()[1]["changes"], [])
            self.fixture.apply(adapter, dispatch_build=build)
            with patch.object(hashlib, "file_digest", wraps=hashlib.file_digest) as hashed:
                paths = metrics.resolve(REQUESTED | {"kotlin"})
                self.assertEqual(set(paths), REQUESTED | {"kotlin"})
                self.assertEqual(hashed.call_count, 1 if product == "codex" else 3)
            batch = metrics.resolve(batch_keys)
            self.assertEqual(set(batch), batch_keys)
            self.assertTrue(all(batch.values()))
            self.assertEqual(metrics.batch_spans(batch["batch-ts"], "ts",
                                                ["function f() {}", "function bad(", "\nfunction g() {}"],
                                                run=run), [[["f", 1, 1]], None, [["g", 2, 1]]])
            for core, group in (("go", "systems"), ("ts", "web"), ("kotlin", "kotlin")):
                self.assertIsNotNone(paths[core])
                for key in OPTIONAL[group]:
                    self.assertEqual(paths[key], paths[core])
            for lang, prefix, keyword, suffix, first in (
                    ("rust", "", "fn", "", 1), ("kotlin", "", "fun", "", 1),
                    ("java", "class Panel {\n", "void", "}", 2), ("php", "<?php\n", "function", "", 2)):
                with self.subTest(lang=lang):
                    source = (f"{prefix}{keyword} alpha() {{{REPEATED}}}\n\n"
                              f"{keyword} beta() {{{REPEATED}}}\n{suffix}")
                    self.assertEqual(metrics.structure(paths[f"structure-{lang}"], lang, source, run=run),
                                     [["clone", first, first + 2]])
            with patch("installer.native_dispatch._probe_metrics", side_effect=AssertionError):
                self.assertEqual(adapter.plan()[1]["changes"], [])
            if product == "zcode":
                changes, _ = adapter.plan_dispatch(python_hooks=True)
                transact(changes, adapter.journal, adapter.allowed)
            else:
                self.fixture.apply(adapter, python_hooks=True)
            self.assertTrue(set(metrics.ALL_PINS.values()).isdisjoint(adapter.receipt()))
            self.assertEqual(metrics.resolve(REQUESTED | batch_keys), {})
