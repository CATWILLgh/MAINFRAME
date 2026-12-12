"""Checks for explicitly selected parser sets and legacy single-file installs."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer import function_metrics as metrics
from installer.core import Conflict, digest
from installer.native_bundle import Bundle, read_build

DIRECTORY = os.environ.get("MAINFRAME_TEST_NATIVE_BUNDLE")


def bundle_hash(parts):
    return digest("".join(f"{sha}  mainframe-{name}\n" for name, sha in parts.items()).encode())


class TransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "hooks"
        (self.root / "detectors").mkdir(parents=True)
        self.receipt = self.root.parent / "installation.json"
        files = {}
        self.paths = {}
        self.parts = {}
        for group in ("dispatch", "systems", "web", "kotlin"):
            data = group.encode()
            sha = self.parts[group] = digest(data)
            prefix = "hooks" if group == "dispatch" else group
            path = self.paths[group] = self.root / f"mainframe-{prefix}-{sha}"
            path.write_bytes(data)
            path.chmod(0o700)
            files[str(path)] = dict(owned=True, sha256=sha, mode=0o700,
                                    component="hook transport native" if group == "dispatch" else "hook transport parser")
        self.info = dict(dispatch_sha256=self.parts["dispatch"], native_bundle_sha256=bundle_hash(self.parts), files=files)
        for lang, pin in metrics.PINS.items():
            group = "web" if lang in ("js", "ts", "tsx") else "kotlin" if lang == "kotlin" else "systems"
            self.info[pin] = self.parts[group]
        self.write()
        monkey = patch.object(metrics, "__file__", str(self.root / "detectors/function_metrics.py"))
        monkey.start()
        self.addCleanup(monkey.stop)

    def write(self):
        self.receipt.write_text(json.dumps(self.info))
        self.receipt.chmod(0o600)

    def test_hash_only_requested_groups_once(self):
        with patch.object(hashlib, "file_digest", wraps=hashlib.file_digest) as hashed:
            paths = metrics.resolve({"go", "php", "tsx"})
            self.assertEqual(paths, {"go": self.paths["systems"], "php": self.paths["systems"],
                                     "tsx": self.paths["web"]})
            self.assertEqual(hashed.call_count, 2)

    def test_damaged_parser_never_runs_or_suppresses_other_groups(self):
        self.paths["kotlin"].write_bytes(b"edited")
        paths = metrics.resolve({"kotlin", "java"})
        self.assertEqual(paths["java"], self.paths["systems"])
        with self.assertRaises(ValueError):
            metrics.spans(paths["kotlin"], "kotlin", "", run=lambda *a, **k: self.fail("untrusted parser"))

    def test_receipt_must_bind_the_whole_set_to_dispatch(self):
        for key in ("dispatch_sha256", "native_bundle_sha256", "java_function_metrics_sha256"):
            with self.subTest(key=key), patch.dict(self.info, {key: "1" * 64}):
                self.write()
                with self.assertRaises(ValueError):
                    metrics.resolve({"go"})

    def test_invalid_parser_record_is_local(self):
        self.info["files"][str(self.paths["web"])] = None
        self.write()
        self.assertEqual(metrics.resolve({"go", "ts"}), {"go": self.paths["systems"], "ts": None})

    def test_skip_missing_unowned_and_linked_parsers(self):
        path = self.paths["web"]
        with patch.dict(self.info["files"][str(path)], owned=False):
            self.write()
            self.assertIsNone(metrics.resolve({"ts"})["ts"])
        self.write()
        path.chmod(0o755)
        self.assertIsNone(metrics.resolve({"ts"})["ts"])
        path.chmod(0o700)
        moved = path.with_suffix(".missing")
        path.rename(moved)
        self.assertIsNone(metrics.resolve({"ts"})["ts"])
        path.symlink_to(moved)
        self.assertIsNone(metrics.resolve({"ts"})["ts"])


class BoundedUpdateTests(unittest.TestCase):
    def test_content_only_update_preserves_receipted_metrics_transport(self):
        import test_native_dispatch as fixtures
        fixture = fixtures.NativeDispatchTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        for product, version in (("codex", "0.164.0-alpha.11.1"), ("zcode", "3.14.3.7762")):
            with self.subTest(product=product):
                adapter = fixture.adapter(product)
                adapter.version = version
                fixture.apply(adapter)
                path = adapter.hooks / "detectors/function_metrics.py"
                path.write_bytes(b"# previously installed transport\n")
                info = adapter.receipt()
                info["files"][str(path)]["sha256"] = digest(path.read_bytes())
                adapter.receipt_path.write_text(json.dumps(info))
                changes, _ = adapter.plan()
                adapter.validate_content_update(changes, info)
                self.assertFalse(any(c.path == path and c.needed for c in changes))
                if product == "zcode":
                    adapter.version = "3.14.5.7961"
                    adapter.validate_skill_delivery(adapter.plan()[0], info)
                path.write_bytes(b"# local edits\n")
                with self.assertRaises(Conflict):
                    adapter.plan()


@unittest.skipUnless(DIRECTORY, "requires explicitly selected native bundle")
class BundleDeliveryTests(unittest.TestCase):
    def setUp(self):
        import test_native_dispatch as fixtures
        self.f = fixtures.NativeDispatchTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.directory = Path(DIRECTORY)
        self.payloads, self.parts = read_build(self.directory)
        self.sha = bundle_hash(self.parts)
        self.build = Bundle(self.directory, self.sha)

    def test_bundle_boundaries(self):
        self.assertEqual(subprocess.check_output(
            [sys.executable, "-B", "-m", "installer.native_bundle", self.directory],
            cwd=Path(__file__).resolve().parents[1]).decode().strip(), self.sha)
        # Pin the routing contract independently of the installer's probe list.
        for lang, group, sample in [
            ("go", "systems", b"package p\nfunc G(){}"), ("php", "systems", b"<?php function F(){}"),
            ("rust", "systems", b"fn g(){}"), ("java", "systems", b"class X { void f() {} }"),
            ("js", "web", b"function G(){}"), ("ts", "web", b"function G(a: number){}"),
            ("tsx", "web", b"const G = () => <div/>;"), ("kotlin", "kotlin", b"fun G() {}"),
        ]:
            for name in self.parts:
                with self.subTest(language=lang, binary=name):
                    result = subprocess.run([self.directory / f"mainframe-{name}", "functions-v1", lang],
                                            input=sample, capture_output=True, timeout=5)
                    self.assertFalse(result.stderr)
                    if name == group:
                        self.assertEqual(result.returncode, 0)
                        self.assertEqual(len(json.loads(result.stdout)), 1)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertFalse(result.stdout)

    def test_reject_incomplete_or_wrong_bundle_before_profile_mutation(self):
        adapter = self.f.adapter("codex")
        root = self.f.root / "build"
        root.mkdir()
        for name, data in self.payloads.items():
            path = root / f"mainframe-{name}"
            path.write_bytes(data)
            path.chmod(0o700)
        kotlin = root / "mainframe-kotlin"
        kotlin.write_bytes(self.payloads["systems"])
        with patch("installer.native_dispatch.subprocess") as native:
            with self.assertRaises(Conflict):
                adapter.plan(dispatch_build=Bundle(root, self.sha))
            native.run.assert_not_called()
        wrong = bundle_hash(read_build(root)[1])
        with self.assertRaisesRegex(Conflict, "kotlin parser"):
            adapter.plan(dispatch_build=Bundle(root, wrong))
        kotlin.unlink()
        with self.assertRaises(Conflict):
            adapter.plan(dispatch_build=Bundle(root, self.sha))
        self.assertFalse(adapter.receipt_path.exists())

    def test_installer_retention_and_rollback(self):
        cli = self.f.installer()
        flags = ["--native-hooks-bundle", str(self.directory), "--native-hooks-sha256", self.sha]
        for product in ("codex", "zcode"):
            with self.subTest(product=product), patch.object(Path, "cwd", return_value=self.f.root), \
                    patch.object(cli, "ensure_runtime", return_value={"ready": True}), \
                    patch.object(cli, "runtime_status", return_value={"ready": True}):
                adapter = self.f.adapter(product)
                self.f.apply(adapter, dispatch_build=(self.f.binary, self.f.checksum))
                options = ["--home", str(self.f.home), "--surface", "desktop", "--runtime-version", adapter.version]

                def invoke(action, *extra):
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(cli.main([product, action, *options, *extra]), 0)
                    if "--native-hooks-bundle" in extra:
                        self.assertEqual(json.loads(out.getvalue())["native_bundle_sha256"], self.sha)

                invoke("plan", *flags)
                invoke("apply", *flags)
                invoke("verify", *flags)
                receipt = adapter.receipt()
                self.assertEqual(receipt["native_bundle_sha256"], self.sha)
                self.assertEqual(receipt["dispatch_sha256"], self.parts["dispatch"])
                self.assertFalse((adapter.hooks / ("mainframe-hooks-" + self.f.checksum)).exists())
                paths = [adapter.hooks / f"mainframe-{name}-{sha}" for name, sha in self.parts.items()
                         if name != "dispatch"]
                self.assertTrue(all(path.stat().st_mode & 0o777 == 0o700 for path in paths))
                self.f.apply(adapter)
                self.assertEqual(adapter.plan()[1]["changes"], [])
                invoke("verify", *flags)
                paths[0].chmod(0o1700)
                with self.assertRaises(Conflict):
                    adapter.plan()
                paths[0].chmod(0o700)
                paths[0].write_bytes(b"edited")
                with self.assertRaises(Conflict):
                    invoke("plan", "--python-hooks")
                paths[0].write_bytes(self.payloads["systems"])
                invoke("apply", "--python-hooks")
                invoke("verify", "--python-hooks")
                self.assertFalse(any(path.exists() for path in paths))
                self.assertNotIn("native_bundle_sha256", adapter.receipt())
                self.assertFalse(any(pin in adapter.receipt() for pin in metrics.PINS.values()))

    def test_parser_only_upgrade_keeps_dispatch_and_removes_obsolete_files(self):
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.f.adapter(product)
                if product == "zcode":
                    adapter.version = "4.1.2.11125"
                self.f.apply(adapter, dispatch_build=self.build)
                receipt = adapter.receipt()
                # Model an earlier owned parser without executing it.
                current = adapter.hooks / ("mainframe-web-" + self.parts["web"])
                data = b"previous parser"
                sha = digest(data)
                stale = adapter.hooks / ("mainframe-web-" + sha)
                current.rename(stale)
                stale.write_bytes(data)
                record = receipt["files"].pop(str(current))
                receipt["files"][str(stale)] = dict(record, sha256=sha)
                receipt["native_bundle_sha256"] = bundle_hash(dict(self.parts, web=sha))
                for lang in ("js", "ts", "tsx"):
                    receipt[metrics.PINS[lang]] = sha
                adapter.receipt_path.write_text(json.dumps(receipt))
                report = self.f.apply(adapter, dispatch_build=self.build)
                self.assertNotIn("dispatch_activation", report)
                self.assertEqual(adapter.receipt()["hook_groups"], receipt["hook_groups"])
                self.assertFalse(stale.exists())
                self.assertEqual(current.read_bytes(), self.payloads["web"])
                self.f.apply(adapter, dispatch_build=(self.f.binary, self.f.checksum))
                self.assertFalse(current.exists())
                self.assertNotIn("native_bundle_sha256", adapter.receipt())
                self.f.apply(adapter, dispatch_build=self.build)
                self.f.apply(adapter, remove=True)
                self.assertFalse(any(adapter.hooks.glob("mainframe-*-*")))

    def test_registered_edits(self):
        self.f.check_growth("Store.kt", b"Store.String::load(Int)",
                            "class Store {\nsuspend fun String.load(n: Int) {", "    finish()", "}\n}",
                            build=self.build)
