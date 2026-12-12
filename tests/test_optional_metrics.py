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
from installer.core import transact
from installer.native_bundle import Bundle, read_build


OPTIONAL = {"systems": ("bash", "structure-go"),
            "web": ("css", "structure-js", "structure-ts", "structure-tsx")}
REQUESTED = {"go", "ts", *OPTIONAL["systems"], *OPTIONAL["web"]}


class TransportTests(unittest.TestCase):
    def test_old_receipts_do_not_infer_support_from_existing_pins(self):
        fixture = test_native_bundle.TransportTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.assertEqual(metrics.resolve(REQUESTED),
                         {"go": fixture.paths["systems"], "ts": fixture.paths["web"]})
        del fixture.info[metrics.BUNDLE]
        fixture.info["function_metrics_sha256"] = fixture.parts["dispatch"]
        fixture.write()
        self.assertEqual(metrics.resolve(REQUESTED), {"go": fixture.paths["dispatch"]})

    def test_optional_pins_are_independent_and_bound_to_the_correct_parser(self):
        fixture = test_native_bundle.TransportTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.info.update(bash_function_metrics_sha256=fixture.parts["systems"],
                            css_function_metrics_sha256=fixture.parts["systems"],
                            ts_structure_sha256=fixture.parts["web"])
        fixture.write()
        fixture.paths["web"].write_bytes(b"edited")
        self.assertEqual(metrics.resolve(REQUESTED),
                         {"go": fixture.paths["systems"], "bash": fixture.paths["systems"],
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
        repeated = "paint();" * 12
        header = ("function alpha() { beta() }\nfunction beta() {" + repeated +
                  "}\nfunction gamma() { delta() }\nfunction delta() {" + repeated +
                  "}\nfunction drawPanel() {")
        self.fixture.check_growth("scene.ts", b"drawPanel", header, "    finish();", "}", build=build,
                                  tips=(b"matching bodies at 2/4", b"shared state at 1/3"))

    def check_delivery(self, product, build):
        adapter = self.fixture.adapter(product)
        companion = adapter.hooks / "detectors/function_metrics.py"
        run = subprocess.run

        def legacy(command, **kwargs):
            if "structure-v1" in command or ("functions-v1" in command and command[-1] in ("bash", "css")):
                return subprocess.CompletedProcess(command, 1, b"", b"")
            return run(command, **kwargs)

        with patch.object(metrics, "__file__", str(companion)):
            with patch("installer.native_dispatch.subprocess.run", side_effect=legacy):
                self.fixture.apply(adapter, dispatch_build=build)
            self.assertEqual(set(metrics.resolve(REQUESTED)), {"go", "ts"})
            with patch("installer.native_dispatch._probe_metrics", side_effect=AssertionError):
                self.assertEqual(adapter.plan()[1]["changes"], [])
            self.fixture.apply(adapter, dispatch_build=build)
            with patch.object(hashlib, "file_digest", wraps=hashlib.file_digest) as hashed:
                paths = metrics.resolve(REQUESTED)
                self.assertEqual(set(paths), REQUESTED)
                self.assertEqual(hashed.call_count, 1 if product == "codex" else 2)
            for core, group in (("go", "systems"), ("ts", "web")):
                self.assertIsNotNone(paths[core])
                for key in OPTIONAL[group]:
                    self.assertEqual(paths[key], paths[core])
            with patch("installer.native_dispatch._probe_metrics", side_effect=AssertionError):
                self.assertEqual(adapter.plan()[1]["changes"], [])
            if product == "zcode":
                changes, _ = adapter.plan_dispatch(python_hooks=True)
                transact(changes, adapter.journal, adapter.allowed)
            else:
                self.fixture.apply(adapter, python_hooks=True)
            self.assertTrue(set(metrics.ALL_PINS.values()).isdisjoint(adapter.receipt()))
