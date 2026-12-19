"""Scoped native hook delivery through install.py, using disposable Desktop homes."""
import json
import os
import re
import select
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

from installer.core import digest, encode_json

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = {"codex": "0.177.4", "zcode": "4.2.0.11320"}
COMPONENT = "mainframe-dev-servers"


class DevServersDeliveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.source = base / "source"
        self.home = base / "home with 'quotes'"
        self.source.mkdir()
        for directory in ("LICENSES", "installer", "agents", "commands", "hooks", "skills", "plugins", "instructions", "shared"):
            shutil.copytree(ROOT / directory, self.source / directory, ignore=shutil.ignore_patterns(
                "__pycache__", "credentials-index.md", ".git", "node_modules", ".venv"))
        for filename in ("install.py", ".gitignore", "ADAPTATION.example.json"):
            shutil.copyfile(ROOT / filename, self.source / filename)
        crate = Path("native/mainframe-hooks/Cargo.toml")
        (self.source / crate).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / crate, self.source / crate)
        self.binary = base / "local build"
        self.version = tomllib.loads((ROOT / crate).read_text())["package"]["version"]
        self.binary.write_text(f'#!/bin/sh\ncase "$1" in\n--version) echo "mainframe-hooks {self.version}";;\n'
                               'dev-servers) read -r event; [ "$event" != "{}" ] && echo fixture; exit 0;;\n*) exit 1;;\nesac\n')
        self.binary.chmod(0o700)

    def seed(self, product):
        profile = self.home / ("." + product)
        self.hooks = profile / "mainframe/hooks"
        self.hooks.mkdir(parents=True)
        self.receipt = profile / "mainframe/installation.json"
        self.state = self.source / f"ADAPTATION.{product}.json"
        self.initial_receipt = {"version": 1, "target": str(profile), "source": str(self.source),
                                "files": {}, "hook_groups": {"PreToolUse": []}, "keep": "user"}
        self.receipt.write_bytes(encode_json(self.initial_receipt))
        self.state.write_bytes(encode_json({"schema_version": 2, "components": {"hooks": {}},
                                          "target": {"product": product, "mainframe_root": str(self.source),
                                                     "surface": "desktop", "config_home": str(profile)}}))
        self.config = profile / ("hooks.json" if product == "codex" else "cli/config.json")
        self.config.parent.mkdir(exist_ok=True)
        groups = {"SessionStart": [{"matcher": "startup", "hooks": []}], "Stop": []}
        self.initial_config = {"hooks": groups if product == "codex" else {"enabled": False, "events": groups},
                               "user": "keep"}
        self.config.write_bytes(encode_json(self.initial_config))

    def invoke(self, product, action, *options, ok=True, version=None):
        call = subprocess.run([sys.executable, "-B", "install.py", product, action, "--surface", "desktop",
                               "--dev-servers", "--home", str(self.home), "--runtime-version",
                               version or VERSIONS[product], *map(str, options)], cwd=self.source,
                              text=True, capture_output=True, timeout=15)
        if ok:
            self.assertEqual(call.returncode, 0, call.stderr)
            return json.loads(call.stdout)
        self.assertNotEqual(call.returncode, 0)
        return call

    def flags(self):
        return ["--dev-servers-binary", self.binary, "--dev-servers-sha256", digest(self.binary.read_bytes())]

    def exercise(self, product):
        self.seed(product)
        flags = self.flags()
        before = self.config.read_bytes()
        self.assertGreater(self.invoke(product, "plan", *flags)["file_change_count"], 0)
        self.assertEqual(self.config.read_bytes(), before)
        self.invoke(product, "apply", *flags)
        self.assertTrue(self.invoke(product, "verify")["scoped_update_matches"])
        self.assertEqual(self.invoke(product, "apply")["file_change_count"], 0)
        doc = json.loads(self.config.read_bytes())
        groups = doc["hooks"] if product == "codex" else doc["hooks"]["events"]
        group = groups["SessionStart"][-1]
        self.assertEqual(group["matcher"], "^(compact|resume)$" if product == "codex" else "compact|resume")
        hook = group["hooks"][0]
        command = shlex.split(hook["command"]) if product == "codex" else [hook["command"], *hook["args"]]
        def cached():
            return subprocess.run(command, input="fixture\n", capture_output=True, text=True, check=True).stdout
        self.assertEqual(cached(), "fixture\n")
        marker = self.hooks / (".disabled-" + COMPONENT)
        marker.touch()
        self.assertEqual(cached(), "")
        if product == "zcode":
            self.assertFalse(doc["hooks"]["enabled"])
            hook["enabled"] = False
            self.config.write_bytes(encode_json(doc))
            self.invoke(product, "apply")
            self.assertEqual(json.loads(self.config.read_bytes()), doc)
        state = json.loads(self.state.read_bytes())
        self.assertEqual(state["components"]["hooks"][COMPONENT]["delivery"], "installed")
        self.invoke(product, "uninstall")
        self.assertTrue(marker.exists())
        marker.unlink()
        self.assertEqual(cached(), "")
        self.assertEqual(json.loads(self.config.read_bytes()), self.initial_config)
        self.assertEqual(json.loads(self.receipt.read_bytes()), self.initial_receipt)
        self.assertEqual(self.invoke(product, "uninstall")["file_change_count"], 0)

    def test_codex_component_lifecycle(self):
        self.exercise("codex")

    def test_zcode_component_lifecycle(self):
        self.exercise("zcode")

    def test_cached_codex_command_rejects_replaced_bytes_and_releases_after_explicit_update(self):
        self.seed("codex")
        self.invoke("codex", "apply", *self.flags())
        def current_command():
            data = json.loads(self.config.read_bytes())
            return shlex.split(data["hooks"]["SessionStart"][-1]["hooks"][0]["command"])
        def call(command):
            return subprocess.run(command, input="fixture\n", text=True, capture_output=True, check=True).stdout
        original = current_command()
        old_path = Path(original[-3])
        self.assertEqual(old_path.name, COMPONENT + "-" + digest(self.binary.read_bytes()))
        marker = self.hooks / (".disabled-" + COMPONENT)
        marker.touch()
        self.binary.write_text(self.binary.read_text().replace("echo fixture", "echo updated"))
        self.invoke("codex", "apply", *self.flags())
        current = current_command()
        new_path = Path(current[-3])
        self.assertEqual(new_path.name, COMPONENT + "-" + digest(self.binary.read_bytes()))
        self.assertNotEqual(old_path, new_path)
        self.assertFalse(old_path.exists(), "an old callback cannot execute replacement bytes after having checked its digest")
        self.assertEqual(call(current), "")
        marker.unlink()
        self.assertEqual(call(original), "")
        self.assertEqual(call(current), "updated\n")
        new_path.write_text("#!/bin/sh\necho unexpected\n")
        self.assertEqual(call(current), "")

    def test_unowned_identical_executable_is_preserved_and_no_registration_is_created(self):
        self.seed("zcode")
        foreign = self.hooks / (COMPONENT + "-" + digest(self.binary.read_bytes()))
        shutil.copy2(self.binary, foreign)
        self.invoke("zcode", "apply", *self.flags(), ok=False)
        self.assertEqual(foreign.read_bytes(), self.binary.read_bytes())
        self.assertEqual(json.loads(self.config.read_bytes()), self.initial_config)
        self.assertEqual(json.loads(self.receipt.read_bytes()), self.initial_receipt)

    def test_missing_zcode_state_tracks_only_the_scoped_component_and_upgraded_build_can_remove(self):
        self.seed("zcode")
        self.state.unlink()
        self.invoke("zcode", "plan", *self.flags())
        self.assertFalse(self.state.exists())
        self.invoke("zcode", "apply", *self.flags())
        state = json.loads(self.state.read_bytes())
        installed = [name for group in state["components"].values() for name, row in group.items()
                     if row["delivery"] == "installed"]
        self.assertEqual(installed, [COMPONENT])
        self.assertEqual(state["target"]["config_home"], str(self.home / ".zcode"))
        self.invoke("zcode", "uninstall", version="99.0")
        self.assertEqual(json.loads(self.config.read_bytes()), self.initial_config)

    def test_scoped_delivery_preserves_adaptation_state_copied_from_another_checkout(self):
        for product in VERSIONS:
            with self.subTest(product=product):
                self.seed(product)
                state = json.loads(self.state.read_bytes())
                state["target"]["mainframe_root"] = str(self.source.with_name("old-checkout"))
                self.state.write_bytes(encode_json(state))
                result = self.invoke(product, "apply", *self.flags(), ok=False)
                self.assertIn("matching Desktop adaptation state", result.stderr)
                self.assertEqual(json.loads(self.state.read_bytes()), state)
                self.assertEqual(json.loads(self.config.read_bytes()), self.initial_config)
                self.assertEqual(json.loads(self.receipt.read_bytes()), self.initial_receipt)

    def test_full_reconciliation_reports_retirement_on_a_different_build_and_full_uninstall_removes_it(self):
        for product, version in (("codex", "0.153.4"), ("zcode", "3.11.2.6792")):
            with self.subTest(product=product):
                self.seed(product)
                self.invoke(product, "apply", *self.flags())
                config, receipt = self.config.read_bytes(), self.receipt.read_bytes()
                result = subprocess.run([sys.executable, "-B", "install.py", product, "plan",
                                         "--surface", "desktop", "--runtime-version", version, "--home", str(self.home)],
                                        cwd=self.source, text=True, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertIn("--dev-servers", report["dev_servers_retirement"])
                self.assertIn("remove", report["components_changed"]["hooks." + COMPONENT]["actions"])
                self.assertEqual(self.config.read_bytes(), config)
                self.assertEqual(self.receipt.read_bytes(), receipt)

                from installer.codex import Codex
                from installer.core import transact
                from installer.zcode import ZCode
                adapter = (Codex(self.source, self.home, version=version, surface="desktop")
                           if product == "codex" else ZCode(self.source, self.home, version=version))
                changes, _ = adapter.plan(remove=True)
                transact(changes, adapter.journal, adapter.allowed)
                self.assertFalse(list(self.hooks.glob(COMPONENT + "-*")))
                self.assertNotIn(COMPONENT, self.config.read_text())
                self.assertFalse(self.receipt.exists())

    def test_full_upgrade_preserves_prior_scoped_binary_and_rejects_missing_bytes(self):
        previous = {"codex": "0.173.0-alpha.4.1", "zcode": "4.1.2.11125"}
        for product, version in (("codex", "0.200.0"), ("zcode", "4.10.0.1")):
            with self.subTest(product=product):
                self.seed(product)
                self.invoke(product, "apply", *self.flags(), version=previous[product])
                executable = next(self.hooks.glob(COMPONENT + "-*"))
                command = [sys.executable, "-B", "install.py", product, "plan", "--details",
                           "--surface", "desktop", "--runtime-version", version, "--home", str(self.home)]
                result = subprocess.run(command, cwd=self.source, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertNotIn("dev_servers_retirement", report)
                self.assertNotIn(str(executable), [row["path"] for row in report["changes"]])

                executable.unlink()
                result = subprocess.run(command, cwd=self.source, text=True, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("development server executable", result.stderr.lower())

    def test_full_uninstall_accepts_a_native_zcode_disable_and_preserves_a_codex_registration_edit(self):
        for product in VERSIONS:
            with self.subTest(product=product):
                self.seed(product)
                self.state.unlink()
                self.invoke(product, "apply", *self.flags())
                config = json.loads(self.config.read_bytes())
                if product == "zcode":
                    config["hooks"]["events"]["SessionStart"][-1]["hooks"][0]["enabled"] = False
                else:
                    config["hooks"]["SessionStart"][-1]["hooks"][0]["command"] += " "
                self.config.write_bytes(encode_json(config))
                result = subprocess.run([sys.executable, "-B", "install.py", product, "uninstall",
                                         "--surface", "desktop", "--home", str(self.home)],
                                        cwd=self.source, text=True, capture_output=True, timeout=15)
                if product == "zcode":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(self.config.read_bytes())["hooks"]["events"]["SessionStart"],
                                     self.initial_config["hooks"]["events"]["SessionStart"])
                    self.assertFalse(self.receipt.exists())
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("registration was edited", result.stderr)
                    self.assertEqual(json.loads(self.config.read_bytes()), config)
                    self.assertTrue(self.receipt.exists())

    @unittest.skipUnless(os.environ.get("MAINFRAME_TEST_NATIVE_BINARY"), "requires a supplied native release build")
    def test_release_binary_through_both_registered_desktop_callbacks(self):
        self.binary = Path(os.environ["MAINFRAME_TEST_NATIVE_BINARY"]).resolve(strict=True)
        project = self.home / "test worktree"
        project.mkdir(parents=True)
        subprocess.run(["git", "init", "--template=", "-q", str(project)], check=True)
        with subprocess.Popen([sys.executable, "-u", "-m", "http.server", "0", "--bind", "127.0.0.1"],
                              cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as server:
            try:
                self.assertTrue(select.select([server.stdout], [], [], 5)[0], "fixture listener did not start")
                announcement = server.stdout.readline()
                port = re.search(r" port (\d+)", announcement)
                self.assertIsNotNone(port, announcement)
                payload = {"hook_event_name": "SessionStart", "source": "resume", "cwd": str(project),
                           "session_id": "fixture-primary"}
                for product in VERSIONS:
                    with self.subTest(product=product):
                        self.seed(product)
                        self.invoke(product, "plan", *self.flags())
                        self.invoke(product, "apply", *self.flags())
                        self.assertTrue(self.invoke(product, "verify")["scoped_update_matches"])
                        config = json.loads(self.config.read_bytes())["hooks"]
                        groups = config if product == "codex" else config["events"]
                        hook = groups["SessionStart"][-1]["hooks"][0]
                        command = (shlex.split(hook["command"]) if product == "codex"
                                   else [hook["command"], *hook["args"]])
                        def callback():
                            result = subprocess.run(command, cwd=project, input=json.dumps(payload),
                                                    text=True, capture_output=True, timeout=3, check=True)
                            self.assertEqual(result.stderr, "")
                            return result.stdout
                        context = json.loads(callback())["hookSpecificOutput"]
                        self.assertEqual(context["hookEventName"], "SessionStart")
                        self.assertIn("Python http.server TCP " + port[1], context["additionalContext"])
                        marker = self.hooks / (".disabled-" + COMPONENT)
                        marker.touch()
                        self.assertEqual(callback(), "")
                        self.invoke(product, "uninstall")
                        self.assertTrue(marker.exists())
                        marker.unlink()
                        self.assertEqual(callback(), "")
            finally:
                server.terminate()

    def test_zcode_hook_does_not_depend_on_an_unavailable_retained_credential_index(self):
        self.seed("zcode")
        previous_source = self.home / "former checkout"
        index = previous_source / "shared/credentials/credentials-index.md"
        self.initial_receipt["credential_source"] = str(previous_source)
        row = {"component": "shared.credentials index", "retain": True, "owned": False,
               "sha256": "0" * 64, "mode": 0o600}
        self.initial_receipt["files"][str(index)] = row
        self.receipt.write_bytes(encode_json(self.initial_receipt))
        self.invoke("zcode", "plan", *self.flags())
        self.invoke("zcode", "apply", *self.flags())
        self.assertEqual(json.loads(self.receipt.read_bytes())["files"][str(index)], row)
        self.assertTrue(self.invoke("zcode", "verify")["scoped_update_matches"])
        self.invoke("zcode", "uninstall")
        self.assertEqual(json.loads(self.receipt.read_bytes()), self.initial_receipt)
        self.assertFalse(index.exists())
        from installer.core import Conflict
        from installer.zcode import ZCode
        with self.assertRaisesRegex(Conflict, "credential index is unavailable"):
            ZCode(self.source, self.home)

    def test_named_and_global_hook_controls_follow_scoped_ownership(self):
        from installer.codex import Codex
        from installer.core import transact
        from installer.zcode import ZCode
        for product in VERSIONS:
            with self.subTest(product=product):
                self.seed(product)
                self.state.unlink()  # Reconstruct complete pending inventory, as for a previously absent state.
                if product == "zcode":
                    old_index = self.home / "other/shared/credentials/credentials-index.md"
                    self.initial_receipt["credential_source"] = str(old_index.parents[2])
                    self.initial_receipt["files"][str(old_index)] = {
                        "component": "shared.credentials index", "retain": True, "owned": False, "mode": 0o600,
                        "sha256": "0"*64}
                    self.receipt.write_bytes(encode_json(self.initial_receipt))
                marker = self.hooks / (".disabled-" + COMPONENT)
                def control(action, ok=True):
                    result = subprocess.run([sys.executable, "-B", "install.py", product, action,
                                             "--home", str(self.home), "--hook", COMPONENT], cwd=self.source,
                                            text=True, capture_output=True, timeout=12)
                    if ok:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertNotIn("runtime_support", json.loads(result.stdout))
                    else:
                        self.assertNotEqual(result.returncode, 0)
                control("disable", ok=False)
                self.assertFalse(marker.exists())
                self.assertFalse((self.hooks.parents[1] / ".mainframe-install.lock").exists())
                self.invoke(product, "apply", *self.flags())
                if product == "zcode":
                    config = json.loads(self.config.read_bytes())
                    config["hooks"]["events"]["SessionStart"][-1]["hooks"][0]["enabled"] = False
                    self.config.write_bytes(encode_json(config))
                native_settings = self.config.read_bytes()
                control("disable")
                self.assertEqual(marker.read_bytes(), b"")
                self.assertTrue(json.loads(self.receipt.read_bytes())["disabled_markers"][COMPONENT])
                marker.write_bytes(b"edited")
                control("enable", ok=False)
                self.invoke(product, "uninstall", ok=False)
                self.assertEqual(marker.read_bytes(), b"edited")
                marker.write_bytes(b"")
                control("enable")
                self.assertFalse(marker.exists())
                self.assertEqual(self.config.read_bytes(), native_settings)

                adapter = (Codex(self.source, self.home) if product == "codex" else
                           ZCode(self.source, self.home, require_credential_index=False))
                transact(adapter.control(False, None), adapter.journal, adapter.allowed)
                self.assertTrue(marker.exists())
                self.invoke(product, "uninstall")
                self.assertFalse(marker.exists())
                self.assertNotIn(COMPONENT, json.loads(self.receipt.read_bytes())["disabled_markers"])
                self.assertFalse(any(c.path == marker for c in adapter.control(False, None)))

    def test_refuses_untrusted_binary_wrong_runtime_and_obsolete_subcommand(self):
        self.seed("codex")
        before = self.config.read_bytes()
        executed = self.home / "ran-untrusted-file"
        self.binary.write_text("#!/bin/sh\ntouch " + shlex.quote(str(executed)) + "\n")
        for flags, version, error in (([], None, "absolute --dev-servers-binary"),
                                      (self.flags()[:-1] + ["0" * 64], None, "unexpected SHA-256"),
                                      (self.flags(), "0.1", "requires codex Desktop")):
            self.assertIn(error, self.invoke("codex", "apply", *flags, ok=False, version=version).stderr)
            self.assertFalse(executed.exists())
        self.binary.write_text(f'#!/bin/sh\n[ "$1" = "--version" ] || exit 1\necho "mainframe-hooks {self.version}"\n')
        self.assertIn("dev-servers contract", self.invoke("codex", "apply", *self.flags(), ok=False).stderr)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(list(self.hooks.iterdir()), [])

    def test_preserves_edited_registration_and_binary(self):
        self.seed("codex")
        self.invoke("codex", "apply", *self.flags())
        doc = json.loads(self.config.read_bytes())
        doc["hooks"]["SessionStart"][-1]["matcher"] = "startup"
        self.config.write_bytes(encode_json(doc))
        self.invoke("codex", "uninstall", ok=False)
        self.assertEqual(json.loads(self.config.read_bytes()), doc)
        doc["hooks"]["SessionStart"][-1]["matcher"] = "^(compact|resume)$"
        self.config.write_bytes(encode_json(doc))
        binary = next(Path(k) for k, v in json.loads(self.receipt.read_bytes())["files"].items()
                      if v["component"] == "hooks." + COMPONENT)
        binary.write_bytes(b"user-owned edit")
        self.invoke("codex", "apply", *self.flags(), ok=False)
        self.invoke("codex", "uninstall", ok=False)
        self.assertEqual(binary.read_bytes(), b"user-owned edit")
