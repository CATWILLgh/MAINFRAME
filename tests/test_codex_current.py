"""Current Desktop delivery and exact-edit advisory boundaries, without services."""

from copy import deepcopy
import io
import os
import importlib.util
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from installer import codex, codex_hook, runtime
from installer.core import Conflict, digest, encode_json, observed, transact
from installer.shared import inventory

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.165.0-alpha.1.2"


class CurrentCodexDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_source = tempfile.TemporaryDirectory(prefix="mainframe-current-source-")
        cls.source = Path(cls.temporary_source.name).resolve()
        for directory in ("LICENSES", "instructions", "skills", "agents", "commands", "hooks", "plugins"):
            shutil.copytree(ROOT / directory, cls.source / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("ADAPTATION.example.json", ".gitignore", "install.py"):
            shutil.copyfile(ROOT / name, cls.source / name)
        (cls.source / "shared/credentials").mkdir(parents=True)
        for name in ("mainframe-secret", "credentials-index.template.md"):
            shutil.copyfile(ROOT / "shared/credentials" / name, cls.source / "shared/credentials" / name)

    @classmethod
    def tearDownClass(cls):
        cls.temporary_source.cleanup()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="mainframe-current-home-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.adapter = codex.Codex(self.source, self.home, version=VERSION, surface="desktop")
        self.adapter.state_path.unlink(missing_ok=True)
        self.adapter.index.unlink(missing_ok=True)
        self.addCleanup(self.adapter.clean_event_state)

    def apply(self):
        changes, report = self.adapter.plan(instructions_reviewed=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        return report

    def pin_selection(self, body, version="0.1.0"):
        release = self.source / "installer/native-hooks-release.json"
        release.parent.mkdir(exist_ok=True)
        self.addCleanup(release.unlink, missing_ok=True)
        checksum = digest(body)
        release.write_bytes(encode_json({"version": version, "sha256": {
            f"{os_name}-{arch}": checksum for os_name in ("darwin", "linux") for arch in ("amd64", "arm64")
        }}))
        return checksum

    def selection_command(self):
        groups = json.loads((self.adapter.codex / "hooks.json").read_bytes())["hooks"]["PreToolUse"]
        return next(g for g in groups if g.get("matcher") == codex.SELECTION_MATCHER)["hooks"][0]["command"]

    def invoke_selection(self, command, arguments=None):
        event = {"hook_event_name": "PreToolUse", "tool_name": "collaborationspawn_agent", "tool_input": arguments or {}}
        result = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(event), text=True,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        return result.stdout

    def test_spawn_advice_reaches_only_the_successful_caller_once_per_turn(self):
        self.adapter.version = codex.CURRENT_DESKTOP_RUNTIME
        self.apply()
        groups = json.loads((self.adapter.codex / "hooks.json").read_bytes())["hooks"]
        spawn = [g for g in groups["PostToolUse"] if g["matcher"] == codex.SELECTION_MATCHER]
        self.assertEqual(len(spawn), 1)
        command = spawn[0]["hooks"][0]["command"]
        self.assertEqual(self.adapter.plan()[1]["changes"], [])
        event = dict(hook_event_name="PostToolUse", tool_name="collaborationspawn_agent",
                     cwd=str(self.home), session_id="session", turn_id="turn", tool_use_id="call",
                     tool_input={"task_name": "worker", "message": "private brief"},
                     tool_response=json.dumps({"task_name": "/root/worker", "nickname": "private nickname"}))

        def invoke(**changes):
            result = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(event | changes),
                                    capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stderr, "")
            return result.stdout

        for invalid in (dict(turn_id=""), dict(session_id=""), dict(agent_id=[]),
                        dict(tool_use_id=None), dict(tool_response="failed"),
                        dict(tool_response='{"task_name":"/root/other"}'),
                        dict(tool_response='{"task_name":"/root//worker"}'),
                        dict(tool_response='{"task_name":"/root/worker","nickname":false}'),
                        dict(tool_response='{"task_name":"/root/worker","isError":true}'),
                        dict(hook_event_name="SubagentStart"), dict(hook_event_name="PreToolUse"),
                        dict(tool_name="spawn_agent"), dict(review_only=True)):
            self.assertEqual(invoke(**invalid), "", invalid)
        output = json.loads(invoke())
        context = output["hookSpecificOutput"]
        self.assertEqual(set(output), {"hookSpecificOutput"})
        self.assertEqual(set(context), {"hookEventName", "additionalContext"})
        self.assertEqual(context["hookEventName"], "PostToolUse")
        self.assertIn("original goal", context["additionalContext"])
        self.assertNotIn("private", context["additionalContext"])
        self.assertEqual(invoke(), "")
        self.assertEqual(invoke(tool_use_id="sibling", tool_input={"task_name": "next"},
                                tool_response='{"task_name":"/root/next"}'), "")
        self.assertTrue(invoke(agent_id="child", tool_response='{"task_name":"/root/child/worker"}'))
        self.assertTrue(invoke(turn_id="next"))
        self.assertTrue(invoke(session_id="other"))
        transact(self.adapter.control(False, "mainframe-skill-reminder"),
                 self.adapter.journal, self.adapter.allowed)
        self.assertEqual(invoke(turn_id="disabled"), "")
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(invoke(turn_id="removed"), "")

    def test_spawn_upgrade_preserves_handler_positions_and_rejects_edited_matcher(self):
        self.adapter.version = "0.173.0-alpha.4.1"
        self.apply()
        path = self.adapter.codex / "hooks.json"
        document = json.loads(path.read_bytes())
        before = document["hooks"]["PostToolUse"]
        self.assertFalse(any(g["matcher"] == codex.SELECTION_MATCHER for g in before))
        before.append({"matcher": "^Foreign$", "hooks": [{"type": "command", "command": "true"}]})
        path.write_bytes(encode_json(document))
        self.adapter.version = "0.177.1"
        self.apply()
        upgraded = json.loads(path.read_bytes())
        post = upgraded["hooks"]["PostToolUse"]
        self.assertEqual(post[:-1], before)
        self.assertEqual(post[-1]["matcher"], codex.SELECTION_MATCHER)
        self.adapter.version = "0.177.4"
        self.apply()
        self.assertEqual(json.loads(path.read_bytes()), upgraded)
        post[-1]["matcher"] = "^custom$"
        path.write_bytes(encode_json(upgraded))
        with self.assertRaisesRegex(Conflict, "registration was edited"):
            self.adapter.plan()

    def test_pinned_native_selection_through_installer(self):
        specification = importlib.util.spec_from_file_location("mainframe_release_entrypoint", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        body = (b'#!/bin/sh\nif [ "$1" = --version ]; then echo "mainframe-hooks 0.1.0"; exit; fi\n'
                b'echo native-ran > "$3.observed"\nexec "$2" -B "$3" mainframe-subagent-selection "$4"\n')
        native_artifact = os.environ.get("MAINFRAME_TEST_NATIVE_BINARY")
        version = "0.1.0"
        if native_artifact:
            body = Path(native_artifact).read_bytes()
            version = tomllib.loads((ROOT / "native/mainframe-hooks/Cargo.toml").read_text())["package"]["version"]
        checksum = self.pin_selection(body, version)
        target = self.adapter.selection_executable(checksum)
        python_calls = self.home / "selection-python-calls"
        python_calls.write_bytes(b"")
        interpreter = self.home / "counting-python"
        interpreter.write_text(f'#!/bin/sh\nif [ "$3" = mainframe-subagent-selection ]; then '
                               f'printf x >> {shlex.quote(str(python_calls))}; fi\n'
                               f'exec {shlex.quote(sys.executable)} "$@"\n')
        interpreter.chmod(0o700)
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", VERSION]
        output = io.StringIO()

        def run(action, *extra):
            output.seek(0)
            output.truncate()
            self.assertEqual(entrypoint.main(["codex", action, *options, *extra]), 0)
            return json.loads(output.getvalue())

        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(sys, "executable", str(interpreter)),
              patch.object(entrypoint, "ensure_runtime", return_value={"ready": True}),
              patch.object(entrypoint, "runtime_status", return_value={"ready": True}),
              patch.object(runtime, "_download_release", return_value=body) as download,
              patch("sys.stdout", output)):
            plan = run("plan")
            self.assertEqual(plan["native_selection"], "pending download")
            self.assertEqual(plan["native_selection_asset"], {
                "action": "create", "path": str(target), "version": version, "sha256": checksum,
            })
            self.assertEqual(self.adapter.plan()[0], [])
            self.assertFalse(target.exists())
            download.assert_not_called()
            self.assertEqual(run("apply")["native_selection"], "pinned release")
            download.assert_called_once()
            self.assertEqual(target.read_bytes(), body)
            self.assertEqual(run("verify")["file_change_count"], 0)
            self.assertEqual(run("apply")["file_change_count"], 0)
            download.assert_called_once()
            hooks_file = self.adapter.codex / "hooks.json"
            registration = hooks_file.read_bytes()
            binary_record = self.adapter.receipt()["files"][str(target)]
            for selector in (("--todo",), ("--skill", "mainframe-sentry")):
                run("apply", *selector)
                self.assertEqual(run("verify", *selector)["file_change_count"], 0)
                self.assertEqual(target.read_bytes(), body)
                self.assertEqual(hooks_file.read_bytes(), registration)
                self.assertEqual(self.adapter.receipt()["files"][str(target)], binary_record)
            download.assert_called_once()
            command = self.selection_command()
            self.assertIn(checksum, command)
            canonical = self.invoke_selection(codex.hook_command(
                self.adapter.hooks, "mainframe-subagent-selection", self.adapter.event_state))
            self.assertIn('"permissionDecision":"deny"', canonical)
            if native_artifact:
                count = python_calls.stat().st_size
                valid = {"model": "fixture-model", "reasoning_effort": "high", "fork_turns": "none"}
                self.assertEqual(self.invoke_selection(command, valid), "")
                self.assertEqual(python_calls.stat().st_size, count)
            self.assertEqual(self.invoke_selection(command), canonical)
            count = python_calls.stat().st_size
            self.assertEqual(self.invoke_selection(command, {"extra": [1]}), canonical)
            self.assertEqual(python_calls.stat().st_size, count + 1)
            if not native_artifact:
                self.assertEqual((self.adapter.hooks / "bridge.py.observed").read_text(), "native-ran\n")
            transact(self.adapter.control(False, "mainframe-subagent-selection"), self.adapter.journal, self.adapter.allowed)
            self.assertEqual(self.invoke_selection(command), "")
            transact(self.adapter.control(True, "mainframe-subagent-selection"), self.adapter.journal, self.adapter.allowed)
            count = python_calls.stat().st_size
            target.write_bytes(b"#!/bin/sh\necho foreign-ran\n")
            self.assertEqual(self.invoke_selection(command), canonical)
            target.unlink()
            self.assertEqual(self.invoke_selection(command), canonical)
            self.assertEqual(python_calls.stat().st_size, count + 2)
            repair = run("plan")
            self.assertEqual(repair["native_selection_asset"]["action"], "repair")
            self.assertEqual(run("apply")["native_selection"], "pinned release")
            self.assertEqual(target.read_bytes(), body)
            changes, _ = self.adapter.plan(remove=True)
            transact(changes, self.adapter.journal, self.adapter.allowed)
            self.assertFalse(target.exists())
            self.assertEqual(self.invoke_selection(command), "")

    def test_native_delivery_rolls_back_with_registration_and_preserves_old_trust(self):
        from installer import core
        body = b"#!/bin/sh\necho 'mainframe-hooks 0.1.0'\n"
        self.pin_selection(body)
        self.adapter.codex.mkdir()
        path = self.adapter.codex / "hooks.json"
        foreign = b'{"hooks":{"PreToolUse":[{"matcher":"Foreign","hooks":[{"command":"true"}]}]}}'
        path.write_bytes(foreign)
        trust = self.adapter.codex / "trust.fixture"
        trust.write_bytes(b"native trust")
        with patch.object(runtime, "_download_release", return_value=body):
            changes, _ = self.adapter.plan(prepare_native=True)
        executable = self.adapter.selection_executable(digest(body))
        write = core.atomic_write

        def fail_registration(target, data, mode=0o600):
            if target == path:
                self.assertEqual(executable.read_bytes(), body)
                raise OSError("fixture registration failure")
            write(target, data, mode)

        with (patch.object(core, "atomic_write", side_effect=fail_registration),
              self.assertRaisesRegex(OSError, "fixture registration failure")):
            transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertFalse(executable.exists())
        self.assertFalse(self.adapter.receipt_path.exists())
        self.assertFalse(self.adapter.journal.exists())
        self.assertEqual(path.read_bytes(), foreign)
        self.assertEqual(trust.read_bytes(), b"native trust")

    def test_native_pin_update_and_withdrawal_leave_cached_commands_callable(self):
        marker = self.adapter.hooks / "bridge.py.observed"
        path = self.adapter.codex / "hooks.json"
        def install_pin(version):
            body = (f'#!/bin/sh\nif [ "$1" = --version ]; then echo "mainframe-hooks {version}"; exit; fi\n'
                    f'echo "{version}" > "$3.observed"\nexec "$2" -B "$3" mainframe-subagent-selection "$4"\n').encode()
            self.pin_selection(body, version)
            with patch.object(runtime, "_download_release", return_value=body):
                changes, _ = self.adapter.plan(prepare_native=True)
            transact(changes, self.adapter.journal, self.adapter.allowed)
            target = self.adapter.selection_executable(digest(body))
            self.assertEqual(target.read_bytes(), body)
            return self.selection_command(), target

        first, first_target = install_pin("0.1.0")
        before = json.loads(path.read_bytes())
        canonical = self.invoke_selection(codex.hook_command(
            self.adapter.hooks, "mainframe-subagent-selection", self.adapter.event_state))
        self.assertIn('"permissionDecision":"deny"', canonical)
        first_snapshot = (first_target.read_bytes(), self.adapter.receipt_path.read_bytes(), path.read_bytes())
        self.pin_selection(b"new release", "0.1.1")
        with patch.object(runtime, "_download_release", side_effect=OSError("offline")):
            changes, report = self.adapter.plan(prepare_native=True)
            self.assertEqual(report["native_selection"], "previous pinned release (download unavailable)")
            transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(first_snapshot, (first_target.read_bytes(), self.adapter.receipt_path.read_bytes(),
                                         path.read_bytes()))
        second, second_target = install_pin("0.1.1")
        self.assertNotEqual(first_target, second_target)
        self.assertFalse(first_target.exists())
        self.assertTrue(second_target.exists())
        self.assertNotEqual(first, second)
        after = json.loads(path.read_bytes())
        for group in after["hooks"]["PreToolUse"]:
            if group.get("matcher") == codex.SELECTION_MATCHER:
                group["hooks"][0]["command"] = first
        self.assertEqual(after, before)
        self.assertEqual(self.invoke_selection(first), canonical)
        self.assertFalse(marker.exists())
        self.assertEqual(self.invoke_selection(second), canonical)
        self.assertEqual(marker.read_text(), "0.1.1\n")
        restored, restored_target = install_pin("0.1.0")
        self.assertEqual(first_target, restored_target)
        self.assertFalse(second_target.exists())
        self.assertEqual(restored, first)
        self.assertEqual(self.invoke_selection(restored), canonical)
        self.assertEqual(marker.read_text(), "0.1.0\n")
        (self.source / "installer/native-hooks-release.json").unlink()
        self.apply()
        self.assertFalse(restored_target.exists())
        self.assertNotIn("codex-selection", self.selection_command())
        for command in (first, second, self.selection_command()):
            self.assertEqual(self.invoke_selection(command), canonical)

    def test_native_missing_interpreter_preserves_stdin_and_canonical_denial(self):
        interpreter = self.home / "interpreter"
        interpreter.symlink_to("/bin/sh")
        body = f"#!{interpreter}\necho 'mainframe-hooks 0.1.0'\n".encode()
        self.pin_selection(body)
        with patch.object(runtime, "_download_release", return_value=body):
            changes, _ = self.adapter.plan(prepare_native=True)
            transact(changes, self.adapter.journal, self.adapter.allowed)
        command = self.selection_command()
        canonical = self.invoke_selection(codex.hook_command(
            self.adapter.hooks, "mainframe-subagent-selection", self.adapter.event_state))
        self.assertIn('"permissionDecision":"deny"', canonical)
        interpreter.unlink()
        self.assertEqual(self.invoke_selection(command), canonical)

    def test_native_pin_keeps_existing_python_trust_and_foreign_executable(self):
        self.apply()
        path = self.adapter.codex / "hooks.json"
        registrations = path.read_bytes()
        self.pin_selection(b"not used")
        with patch.object(runtime, "_download_release") as download:
            changes, report = self.adapter.plan(prepare_native=True)
            self.assertEqual(report["native_selection"], "existing Python binding")
            self.assertFalse(any(c.needed for c in changes))
            # A matching Python group reused from an earlier/manual installation
            # also remains byte-identical without an ownership receipt.
            self.adapter.receipt_path.unlink()
            self.assertEqual(self.adapter._selection_release({}, True)[2], "existing Python binding")
            path.unlink()
            foreign = self.adapter.selection_executable(digest(b"not used"))
            foreign.write_bytes(b"not used")
            self.assertEqual(self.adapter._selection_release({}, True)[2],
                             "Python (preserved foreign executable)")
            self.assertEqual(foreign.read_bytes(), b"not used")
            download.assert_not_called()
        self.assertNotIn(b"codex-selection", registrations)

    def test_native_explicit_promotion_after_offline_install_preserves_disable_and_foreign_groups(self):
        specification = importlib.util.spec_from_file_location("mainframe_promotion", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", VERSION]
        output = io.StringIO()
        body = (b'#!/bin/sh\nif [ "$1" = --version ]; then echo "mainframe-hooks 0.1.0"; exit; fi\n'
                b'exec "$2" -B "$3" mainframe-subagent-selection "$4"\n')
        self.pin_selection(body)
        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(entrypoint, "ensure_runtime", return_value={"ready": True}),
              patch.object(entrypoint, "runtime_status", return_value={"ready": True}),
              patch.object(runtime, "_download_release", side_effect=OSError("offline")) as download,
              patch("sys.stdout", output)):
            self.assertEqual(entrypoint.main(["codex", "apply", *options]), 0)
            self.assertEqual(json.loads(output.getvalue())["native_selection"], "Python (release unavailable)")
            command = self.selection_command()
            self.assertNotIn("codex-selection", command)
            self.assertIn('"permissionDecision":"deny"', self.invoke_selection(command))
            transact(self.adapter.control(False, "mainframe-subagent-selection"),
                     self.adapter.journal, self.adapter.allowed)
            path = self.adapter.codex / "hooks.json"
            hooks = json.loads(path.read_bytes())
            hooks["hooks"]["PreToolUse"].insert(0, {"matcher": "Foreign", "hooks": [{"command": "true"}]})
            path.write_bytes(encode_json(hooks))
            before = path.read_bytes()
            trust = self.adapter.codex / "trust.fixture"
            trust.write_bytes(b"native trust")
            with self.assertRaisesRegex(Conflict, "download unavailable"):
                entrypoint.main(["codex", "apply", *options, "--native-selection"])
            self.assertEqual(path.read_bytes(), before)
            download.side_effect = None
            download.return_value = body
            self.assertEqual(entrypoint.main(["codex", "apply", *options]), 0)
            self.assertEqual(self.selection_command(), command)
            self.assertEqual(entrypoint.main(["codex", "plan", *options, "--native-selection"]), 0)
            self.assertEqual(entrypoint.main(["codex", "verify", *options, "--native-selection"]), 1)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(download.call_count, 2)
            self.assertEqual(entrypoint.main(["codex", "apply", *options, "--native-selection"]), 0)
            self.assertEqual(download.call_count, 3)
            self.assertEqual(entrypoint.main(["codex", "verify", *options, "--native-selection"]), 0)
            promoted = self.selection_command()
            self.assertIn("codex-selection", promoted)
            self.assertEqual(self.invoke_selection(promoted), "")
            self.assertEqual(self.invoke_selection(command), "")
            self.assertEqual(trust.read_bytes(), b"native trust")
            after = json.loads(path.read_bytes())
            group = next(g for g in after["hooks"]["PreToolUse"] if g.get("matcher") == codex.SELECTION_MATCHER)
            group["hooks"][0]["command"] = command
            self.assertEqual(after, hooks)
            transact(self.adapter.control(True, "mainframe-subagent-selection"),
                     self.adapter.journal, self.adapter.allowed)
            self.assertIn('"permissionDecision":"deny"', self.invoke_selection(promoted))
            self.assertEqual(self.invoke_selection(promoted), self.invoke_selection(command))
            with self.assertRaisesRegex(Conflict, "fully mapped"):
                entrypoint.main(["codex", "apply", *options, "--native-selection",
                                 "--runtime-version", next(iter(codex.SELECTION_UPDATE_RUNTIMES))])

    def test_native_promotion_recognizes_valid_prior_interpreter_after_python_move(self):
        old = self.home / "previous-python"
        old.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
        old.chmod(0o700)
        with patch.object(sys, "executable", str(old)):
            self.apply()
        previous = self.selection_command()
        self.assertIn(str(old), previous)
        body = b'#!/bin/sh\nif [ "$1" = --version ]; then echo "mainframe-hooks 0.1.0"; exit; fi\nexec "$2" -B "$3" mainframe-subagent-selection "$4"\n'
        self.pin_selection(body)
        self.apply()
        self.assertEqual(self.selection_command(), previous)
        self.assertIn('"permissionDecision":"deny"', self.invoke_selection(previous))
        self.adapter.promote_selection = True
        with patch.object(runtime, "_download_release", return_value=body):
            changes, report = self.adapter.plan(prepare_native=True)
            self.assertIn("native_selection_activation", report)
            transact(changes, self.adapter.journal, self.adapter.allowed)
        current = self.selection_command()
        self.assertNotIn(str(old), current)
        self.assertIn(str(Path(sys.executable).resolve()), current)
        self.assertEqual(self.invoke_selection(previous), self.invoke_selection(current))

    def test_native_promotion_rejects_unpinned_foreign_and_edited_installations_before_download(self):
        self.apply()
        self.adapter.promote_selection = True
        download = self.enterContext(patch.object(runtime, "_download_release"))
        with self.assertRaisesRegex(Conflict, "No repository hook release pin"):
            self.adapter.plan(prepare_native=True)
        self.pin_selection(b"not used")
        receipt = self.adapter.receipt()
        path = self.adapter.codex / "hooks.json"
        hooks = path.read_bytes()
        group = self.adapter.selection_group()
        receipt["hook_groups"]["PreToolUse"].remove(group)
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        with self.assertRaisesRegex(Conflict, "unchanged, installer-owned selection registration"):
            self.adapter.plan(prepare_native=True)
        receipt["hook_groups"]["PreToolUse"].append(group)
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        bridge = self.adapter.hooks / "bridge.py"
        bridge.write_bytes(bridge.read_bytes() + b"\n# local edit\n")
        with self.assertRaisesRegex(Conflict, "unchanged, installer-owned hook support"):
            self.adapter.plan(prepare_native=True)
        self.assertEqual(path.read_bytes(), hooks)
        download.assert_not_called()

    def test_exact_current_desktop_mapping_keeps_other_surfaces_out(self):
        for version, neighbor in ((VERSION, "0.165.0-alpha.1.3"),
                                  ("0.167.0-alpha.4.1", "0.167.0-alpha.4.2")):
            with self.subTest(version=version):
                self.assertTrue(codex.mapping_supported(version, "desktop"))
                self.assertFalse(codex.mapping_supported(version, "cli"))
                self.assertFalse(codex.mapping_supported(neighbor, "desktop"))
                self.assertEqual(codex.runtime_tools(version, "desktop"), codex.CODE_QUALITY_TOOLS + ("fallow",))
        self.assertEqual(codex.runtime_tools("0.153.4", "cli"), codex.CODE_QUALITY_TOOLS)

    def test_0169_desktop_mapping_preserves_inspected_contract_and_upgrade_coordinates(self):
        current = "0.169.0-alpha.11.1"
        self.assertTrue(codex.mapping_supported(current, "desktop"))
        self.assertFalse(codex.mapping_supported(current, "cli"))
        self.assertFalse(codex.mapping_supported("0.169.0-alpha.11.2", "desktop"))
        self.assertEqual(codex.runtime_tools(current, "desktop"), codex.CODE_QUALITY_TOOLS + ("fallow",))

        self.adapter.version = "0.167.0-alpha.4.1"
        self.apply()
        hooks = self.adapter.codex / "hooks.json"
        previous = hooks.read_bytes()
        self.adapter.version = current
        report = self.apply()
        self.assertEqual(hooks.read_bytes(), previous)
        self.assertIn("local workdir override", report["retained_partial_bindings"]["mainframe-commit-secrets"])
        self.assertIn("mainframe-subagent-selection", {
            name for name, row in json.loads(self.adapter.state_path.read_bytes())["components"]["hooks"].items()
            if row["delivery"] == "installed"
        })
        state = json.loads(self.adapter.state_path.read_bytes())
        for name in codex.READ_ONLY_ROLES:
            self.assertIn("inherits parent permissions", state["components"]["agents"][name]["reason"])
        self.assertEqual(self.adapter.plan()[1]["changes"], [])

    def test_0173_full_upgrade_preserves_split_registrations_user_disables_and_foreign_settings(self):
        version = "0.173.0-alpha.4.1"
        detector = self.source / "hooks/mainframe-code-quality.py"
        current = detector.read_bytes()
        self.addCleanup(detector.write_bytes, current)
        detector.write_bytes(current + b"\n# Earlier owned detector\n")
        # Older installations have independently controllable handler coordinates.
        self.adapter.version = "0.159.2"
        self.apply()
        self.adapter.version = "0.169.0-alpha.11.1"
        self.apply()
        hook_path = self.adapter.codex / "hooks.json"
        hooks = json.loads(hook_path.read_bytes())
        foreign = {"matcher": "^foreign$", "hooks": [{"type": "command", "command": "true"}]}
        hooks["hooks"]["PreToolUse"].insert(1, foreign)
        hooks["hooks"]["UserPromptSubmit"] = []
        hook_path.write_bytes(encode_json(hooks))
        old_hooks = observed(hook_path)
        config_path = self.adapter.codex / "config.toml"
        disabled_key = json.dumps(f"{hook_path}:pre_tool_use:0:1")
        native_settings = f'\n[hooks.state.{disabled_key}]\nenabled = false\n'
        config_path.write_bytes(config_path.read_bytes() + native_settings.encode())
        config = observed(config_path)
        disabled = self.adapter.hooks / ".disabled-mainframe-subagent-selection"
        disabled.write_bytes(b"")
        disabled_snapshot = observed(disabled)
        detector.write_bytes(current)

        specification = importlib.util.spec_from_file_location("mainframe_0173_upgrade", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        options = ["--surface", "desktop", "--runtime-version", version, "--home", str(self.home)]
        output = io.StringIO()
        def run(action):
            output.seek(0)
            output.truncate()
            self.assertEqual(entrypoint.main(["codex", action, *options]), 0)
            return json.loads(output.getvalue())

        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(entrypoint, "ensure_runtime", return_value={"ready": True}),
              patch.object(entrypoint, "runtime_status", return_value={"ready": True}),
              patch("sys.stdout", output)):
            self.assertIn("hooks.mainframe-code-quality", run("plan")["components_changed"])
            self.assertEqual(run("apply")["native_selection"], "existing Python binding")
            verified = run("verify")
            self.assertTrue(verified["structure_matches"])
            self.assertEqual(verified["file_change_count"], 0)
            self.assertEqual(run("apply")["file_change_count"], 0)
        self.assertEqual(observed(hook_path), old_hooks)
        self.assertEqual(observed(config_path), config)
        self.assertEqual(observed(disabled), disabled_snapshot)
        state = json.loads(self.adapter.state_path.read_bytes())
        row = state["components"]["hooks"]["mainframe-subagent-selection"]
        self.assertEqual(row["verification"], "pending")
        self.assertIn("Enable the hook", row["next_action"])
        self.assertEqual((self.adapter.hooks / "detectors" / detector.name).read_bytes(), current)
        self.assertFalse(codex.mapping_supported(version, "cli"))
        self.assertFalse(codex.mapping_supported("0.173.0-alpha.4.2", "desktop"))

    def test_desktop_tool_cwd_upgrade_changes_only_owned_shell_binding(self):
        self.apply()
        path = self.adapter.codex / "hooks.json"
        before = json.loads(path.read_bytes())
        foreign = {"matcher": "^Bash$", "hooks": [{"type": "command", "command": "true"}]}
        before["hooks"]["PreToolUse"].insert(1, foreign)
        path.write_bytes(encode_json(before))

        self.adapter.version = "0.167.0-alpha.4.1"
        report = self.apply()
        after = json.loads(path.read_bytes())
        old = before["hooks"]["PreToolUse"][0]["hooks"][0]
        new = after["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertNotIn("--tool-cwd-override", old["command"])
        self.assertIn("--tool-cwd-override", new["command"])
        old["command"] = new["command"]
        self.assertEqual(after, before)
        self.assertIn("local workdir override", report["retained_partial_bindings"]["mainframe-commit-secrets"])
        state = json.loads(self.adapter.state_path.read_bytes())
        for name in codex.READ_ONLY_ROLES:
            self.assertIn("inherits parent permissions", state["components"]["agents"][name]["reason"])
            self.assertTrue((self.adapter.codex / "agents" / (name + ".toml")).is_file())
        self.assertNotIn(codex.READ_ONLY_ROLE_ACTION, state["next_actions"])
        self.assertEqual(self.adapter.plan()[1]["changes"], [])

    def test_every_canonical_component_has_a_truthful_private_delivery(self):
        source = inventory(self.source)
        report = self.apply()
        state = json.loads(self.adapter.state_path.read_bytes())
        self.assertEqual(
            {category: set(rows) for category, rows in state["components"].items()},
            {category: set(rows) for category, rows in source["components"].items()},
        )
        for category, rows in state["components"].items():
            for name, row in rows.items():
                with self.subTest(category=category, name=name):
                    if (category, name) == ("hooks", "mainframe-dev-servers"):
                        self.assertEqual(row["delivery"], "pending")
                        self.assertEqual(row["verification"], "pending")
                        continue
                    self.assertIn(row["delivery"], {"installed", "unsupported"})
                    if row["delivery"] == "installed":
                        self.assertEqual(row["verification"], "pending")
        for name in source["components"]["hooks"]:
            self.assertEqual((self.adapter.hooks / "detectors" / (name + ".py")).is_file(),
                             name != "mainframe-dev-servers", name)
        for name in (*source["components"]["skills"], *source["components"]["commands"]):
            self.assertTrue((self.adapter.skills / name / "SKILL.md").is_file(), name)
        self.assertFalse((self.home / ".agents").exists())
        self.assertIn("mainframe-fallow-quality", report["retained_partial_bindings"])
        self.assertIn("mainframe-subagent-selection", {
            name for name, row in state["components"]["hooks"].items() if row["delivery"] == "installed"})
        groups = json.loads((self.adapter.codex / "hooks.json").read_bytes())["hooks"]
        self.assertTrue(any("mainframe-subagent-selection" in handler["command"]
                            for group in groups["PreToolUse"] for handler in group["hooks"]))
        self.assertTrue(any("mainframe-post-edit" in handler["command"]
                            for group in groups["PostToolUse"] for handler in group["hooks"]))
        self.assertIn("SubagentStop", groups)
        self.assertEqual(self.adapter.plan()[1]["changes"], [])

    def test_full_upgrade_preserves_foreign_files_settings_disables_and_trust(self):
        self.adapter.version = "0.164.0-alpha.11.1"
        self.apply()
        config = self.adapter.codex / "config.toml"
        config.write_bytes(config.read_bytes() + b"\n# private preference\nmodel = 'user-model'\n")
        role = self.adapter.codex / "agents/user-role.toml"
        role.write_bytes(b"# user role\n")
        trust = self.adapter.codex / "hook-trust.fixture"
        trust.write_bytes(b"untouched native trust")
        disabled = self.adapter.hooks / ".disabled-mainframe-todo-limits"
        disabled.write_bytes(b"")
        protected = {path: observed(path) for path in (config, role, trust, disabled)}
        hooks_path = self.adapter.codex / "hooks.json"
        hooks = json.loads(hooks_path.read_bytes())
        user = {"matcher": "^Foreign$", "hooks": [{"type": "command", "command": "true"}]}
        hooks["hooks"]["PreToolUse"].insert(1, user)
        before_groups = deepcopy(hooks["hooks"]["PreToolUse"])
        hooks_path.write_bytes(encode_json(hooks))
        self.adapter.version = VERSION
        self.apply()
        after_groups = json.loads(hooks_path.read_bytes())["hooks"]["PreToolUse"]
        self.assertEqual(after_groups[:-1], before_groups)
        self.assertEqual(after_groups[-1]["matcher"], "^apply_patch$")
        self.assertIn("mainframe-fallow-quality", after_groups[-1]["hooks"][0]["command"])
        for path, snapshot in protected.items():
            self.assertEqual(observed(path), snapshot, str(path))
        self.assertEqual(self.adapter.plan()[1]["changes"], [])
        receipt = self.adapter.receipt()
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.adapter.clean_directories(receipt)
        self.assertTrue(role.exists())
        self.assertEqual(trust.read_bytes(), b"untouched native trust")
        self.assertEqual(json.loads(hooks_path.read_bytes())["hooks"]["PreToolUse"], [user])

    def test_split_upgrade_preserves_native_control_coordinates(self):
        history = {"hook_groups": {
            "PreToolUse": [{"hooks": [{"command": codex.hook_command(
                self.adapter.hooks, codex.PRE_SHELL_TRANSPORT, self.adapter.event_state,
            )}]}],
            "PostToolUse": [{"hooks": [{"command": codex.hook_command(
                self.adapter.hooks, "mainframe-code-quality", self.adapter.event_state,
            )}]}],
        }}
        legacy = self.adapter.native_hook_groups(history)
        with patch.object(self.adapter, "native_hook_groups", return_value=legacy):
            self.apply()
        path = self.adapter.codex / "hooks.json"
        document = json.loads(path.read_bytes())
        foreign = {"matcher": "^Foreign$", "hooks": [{"type": "command", "command": "true"}]}
        document["hooks"]["PreToolUse"].insert(1, foreign)
        document["hooks"]["PostToolUse"].append(foreign)
        path.write_bytes(encode_json(document))

        def coordinates(value):
            return {
                (event, index, handler_index): handler["command"]
                for event, groups in value["hooks"].items()
                for index, group in enumerate(groups)
                for handler_index, handler in enumerate(group["hooks"])
            }

        before = coordinates(document)
        self.apply()
        after = coordinates(json.loads(path.read_bytes()))
        # Codex resolves enabled/trusted state using these native coordinates.
        # Every possible independent disable still addresses the same handler.
        self.assertEqual(after, before)
        self.assertFalse(any("mainframe-post-edit" in command for command in after.values()))
        self.assertEqual(self.adapter.plan()[1]["changes"], [])

    def test_older_surfaces_keep_fallow_out_of_the_post_transport(self):
        for version, surface in (("0.153.4", "cli"), ("0.159.2", "desktop")):
            with self.subTest(version=version, surface=surface):
                self.adapter.version, self.adapter.surface = version, surface
                groups = self.adapter.native_hook_groups({})
                commands = [handler["command"] for group in groups["PostToolUse"]
                            for handler in group["hooks"]]
                self.assertFalse(any(codex.POST_EDIT_TRANSPORT in command for command in commands))
                self.assertFalse(any("mainframe-fallow-quality" in command for command in commands))

    def test_entrypoint_full_apply_requests_fallow_and_scoped_routes_skip_dependencies(self):
        specification = importlib.util.spec_from_file_location("mainframe_current_entrypoint", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", codex.CURRENT_DESKTOP_RUNTIME]
        required = codex.CODE_QUALITY_TOOLS + ("fallow", "openspec")
        ready = {"ready": True, "required": list(required), "missing": []}
        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(entrypoint, "ensure_runtime", return_value=ready) as ensure,
              patch.object(entrypoint, "runtime_status", return_value=ready) as status,
              patch("sys.stdout", new_callable=io.StringIO)):
            self.assertEqual(entrypoint.main(["codex", "apply", *options, "--instructions-reviewed"]), 0)
            ensure.assert_called_once_with(self.home, required)
            ensure.reset_mock()
            self.assertEqual(entrypoint.main(["codex", "verify", *options]), 0)
            status.assert_called_once_with(self.home, required)
            status.reset_mock()
            for selector in (["--skill", "mainframe-sentry"], ["--todo"]):
                self.assertEqual(entrypoint.main(["codex", "apply", *options, *selector]), 0)
                self.assertEqual(entrypoint.main(["codex", "verify", *options, *selector]), 0)
            ensure.assert_not_called()
            status.assert_not_called()

    def test_full_apply_does_not_activate_hooks_when_runtime_preparation_fails(self):
        specification = importlib.util.spec_from_file_location("mainframe_failed_runtime", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        foreign = self.home / "foreign-native-state"
        foreign.write_bytes(b"preserve user state")
        before = {path: path.read_bytes() for path in self.home.rglob("*") if path.is_file()}
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", codex.CURRENT_DESKTOP_RUNTIME]
        required = codex.CODE_QUALITY_TOOLS + ("fallow", "openspec")
        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(entrypoint, "ensure_runtime", side_effect=Conflict("fixture runtime unavailable")) as ensure,
              patch("sys.stdout", new_callable=io.StringIO)):
            with self.assertRaisesRegex(Conflict, "fixture runtime unavailable"):
                entrypoint.main(["codex", "apply", *options, "--instructions-reviewed"])
            ensure.assert_called_once_with(self.home, required)
        # Preserve the lock inode used for mutual exclusion.
        self.assertEqual(before, {path: path.read_bytes() for path in self.home.rglob("*")
                                  if path.is_file() and path != self.adapter.lock_path})
        self.assertFalse(self.adapter.receipt_path.exists())
        self.assertFalse(self.adapter.state_path.exists())
        self.assertFalse(self.adapter.index.exists())

    def test_scoped_openspec_checks_and_provisions_only_its_cli(self):
        self.apply()
        specification = importlib.util.spec_from_file_location("mainframe_openspec_entrypoint", self.source / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", VERSION,
                   "--skill", "mainframe-openspec"]
        missing = {"ready": False, "required": ["openspec"], "missing": ["openspec"]}
        ready = {"ready": True, "required": ["openspec"], "missing": []}
        installed = self.adapter.skills / "mainframe-openspec/SKILL.md"
        before = observed(installed)
        receipt = observed(self.adapter.receipt_path)
        with (patch.object(Path, "cwd", return_value=self.source),
              patch.object(entrypoint, "runtime_status", return_value=missing) as status,
              patch.object(entrypoint, "ensure_runtime", side_effect=Conflict("OpenSpec unavailable")) as ensure,
              patch("sys.stdout", new_callable=io.StringIO)):
            self.assertEqual(entrypoint.main(["codex", "verify", *options]), 1)
            status.assert_called_once_with(self.home, ("openspec",))
            ensure.assert_not_called()

            source = self.source / "skills/mainframe-openspec/SKILL.md"
            original = source.read_bytes()
            self.addCleanup(source.write_bytes, original)
            source.write_bytes(original + b"\nTest revision.\n")
            with self.assertRaisesRegex(Conflict, "OpenSpec unavailable"):
                entrypoint.main(["codex", "apply", *options])
            ensure.assert_called_once_with(self.home, ("openspec",))
            self.assertEqual(observed(installed), before)
            self.assertEqual(observed(self.adapter.receipt_path), receipt)

            ensure.side_effect = None
            ensure.return_value = ready
            status.return_value = ready
            self.assertEqual(entrypoint.main(["codex", "apply", *options]), 0)
            self.assertEqual(installed.read_bytes(), source.read_bytes())
            self.assertEqual(entrypoint.main(["codex", "verify", *options]), 0)


class CurrentCodexAdvisoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="mainframe-current-advisory-")
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name).resolve() / "workspace"
        self.workspace.mkdir()
        self.state = self.workspace.parent / "state"
        self.support = self.workspace.parent / "support"
        self.support.mkdir()
        self.root_patch = patch.object(codex_hook, "ROOT", self.support)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def payload(self, patch_text, operation="edit"):
        return {"hook_event_name": "PostToolUse", "tool_name": "apply_patch", "cwd": str(self.workspace),
                "session_id": "session", "tool_use_id": operation, "tool_input": {"command": patch_text},
                "tool_response": {"ok": True}}

    def invoke(self, name, data):
        return codex_hook.dispatch(name, self.state, io.BytesIO(json.dumps(data).encode()))

    def test_post_edit_reports_sql_migration_risk_once_and_releases_after_repair(self):
        detectors = self.support / "detectors"
        detectors.mkdir()
        shutil.copyfile(ROOT / "hooks/mainframe-code-quality.py", detectors / "mainframe-code-quality.py")
        migrations = self.workspace / "prisma/migrations"
        migrations.mkdir(parents=True)
        (migrations / "migration_lock.toml").write_text('provider = "postgresql"\n')
        relative = "prisma/migrations/20261115000000_index/migration.sql"
        target = self.workspace / relative
        sql = "SET lock_timeout = '1s';\nCREATE INDEX idx ON events (status);\n"
        patch_text = "*** Begin Patch\n*** Add File: " + relative + "\n" + "".join(
            "+" + line for line in sql.splitlines(keepends=True)
        ) + "*** End Patch\n"
        event = self.payload(patch_text, "sql-create")
        self.assertIsNone(self.invoke("mainframe-code-quality", {**event, "hook_event_name": "PreToolUse"}))
        target.parent.mkdir()
        target.write_text(sql)
        result = self.invoke(codex_hook.POST_EDIT_TRANSPORT, event)
        context = result["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Squawk require-concurrent-index-creation", context)
        self.assertNotIn("CREATE INDEX idx ON", context)
        self.assertNotIn("permissionDecision", result["hookSpecificOutput"])
        self.assertIsNone(self.invoke(codex_hook.POST_EDIT_TRANSPORT, event))
        self.assertIsNone(self.invoke("mainframe-code-quality", {**event, "hook_event_name": "Stop"}))

        repair = self.payload("*** Begin Patch\n*** Update File: " + relative
                              + "\n@@\n-CREATE INDEX idx ON events (status);\n"
                              + "+CREATE INDEX CONCURRENTLY idx ON events (status);\n*** End Patch\n", "sql-repair")
        self.assertIsNone(self.invoke("mainframe-code-quality", {**repair, "hook_event_name": "PreToolUse"}))
        target.write_text(sql.replace("CREATE INDEX", "CREATE INDEX CONCURRENTLY"))
        self.assertIsNone(self.invoke(codex_hook.POST_EDIT_TRANSPORT, repair))

    def test_post_edit_checks_web_files_without_project_setup(self):
        detectors = self.support / "detectors"
        detectors.mkdir()
        shutil.copyfile(ROOT / "hooks/mainframe-code-quality.py", detectors / "mainframe-code-quality.py")
        source = "input:invalid { border-color: red; }\n"
        patch_text = "*** Begin Patch\n*** Add File: form.css\n+" + source + "*** End Patch\n"
        event = self.payload(patch_text, "web-create")
        self.assertIsNone(self.invoke("mainframe-code-quality", {**event, "hook_event_name": "PreToolUse"}))
        target = self.workspace / "form.css"
        target.write_text(source)
        result = self.invoke(codex_hook.POST_EDIT_TRANSPORT, event)
        specific = result["hookSpecificOutput"]
        self.assertIn("validate-input-after-interaction", specific["additionalContext"])
        self.assertNotIn("permissionDecision", specific)
        self.assertLessEqual(len(specific["additionalContext"]), 1600)
        self.assertIsNone(self.invoke(codex_hook.POST_EDIT_TRANSPORT, event))
        self.assertIsNone(self.invoke("mainframe-code-quality", {**event, "hook_event_name": "Stop"}))

        repair = self.payload("*** Begin Patch\n*** Update File: form.css\n@@\n-" + source
                              + "+" + source.replace(":invalid", ":user-invalid") + "*** End Patch\n", "web-repair")
        self.assertIsNone(self.invoke("mainframe-code-quality", {**repair, "hook_event_name": "PreToolUse"}))
        target.write_text(source.replace(":invalid", ":user-invalid"))
        self.assertIsNone(self.invoke(codex_hook.POST_EDIT_TRANSPORT, repair))

    def test_verified_shell_cwd_override_keeps_ambiguous_calls_context_free(self):
        detectors = self.support / "detectors"
        detectors.mkdir()
        bridge = self.support / "bridge.py"
        shutil.copyfile(ROOT / "installer/codex_hook.py", bridge)
        for name in ("mainframe-destructive-operations", "mainframe-commit-secrets"):
            shutil.copyfile(ROOT / "hooks" / (name + ".py"), detectors / (name + ".py"))
        child = self.workspace / "child"
        child.mkdir()
        subprocess.run(["git", "-C", str(self.workspace), "init", "-q"], check=True)
        secret = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789"
        (child / "staged.txt").write_text(secret + "\n")
        subprocess.run(["git", "-C", str(self.workspace), "add", "child/staged.txt"], check=True)
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "session_id": "fixture", "tool_use_id": "operation"}

        def callback(command, cwd, verified):
            arguments = [sys.executable, "-B", str(bridge), "mainframe-pre-shell", str(self.state)]
            if verified:
                arguments.append("--tool-cwd-override")
            result = subprocess.run(arguments, cwd=self.workspace, input=json.dumps({
                **payload, "cwd": str(cwd), "tool_input": {"command": command},
            }), text=True, capture_output=True, check=True, timeout=5)
            return result.stdout

        for command in ("rm -rf ..", "git commit -m test", "git commit -m test --only -- staged.txt"):
            with self.subTest(command=command):
                self.assertEqual(callback(command, child, False), "")
                self.assertEqual(callback(command, self.workspace, True), "")
                result = callback(command, child, True)
                self.assertTrue(result)
                self.assertEqual(json.loads(result)["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertNotIn(secret, result)

        command = "git commit -F pending-message.txt"
        self.assertEqual(callback(command, child, False), "")
        advice = json.loads(callback(command, child, True))["hookSpecificOutput"]
        self.assertIn("metadata_file_read_failed", advice["additionalContext"])
        self.assertNotIn("permissionDecision", advice)
        (child / "pending-message.txt").write_text("ready\n")
        decision = json.loads(callback(command, child, True))["hookSpecificOutput"]
        self.assertEqual(decision.get("permissionDecision"), "deny")
        self.assertNotIn(secret, json.dumps(decision))

    def test_fallow_discards_finding_when_an_addressed_file_changes_during_analysis(self):
        target = self.workspace / "file.ts"
        target.write_text("after\n")
        text = "*** Begin Patch\n*** Update File: file.ts\n@@\n-before\n+after\n*** End Patch\n"
        def analyze(*args, **kwargs):
            target.write_text("other\n")
            return SimpleNamespace(advisory="stale finding", unavailable=None)
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(analyze=analyze)):
            self.assertIsNone(self.invoke("mainframe-fallow-quality", self.payload(text)))
        self.assertEqual(target.read_text(), "other\n")

    def test_fallow_discards_same_bytes_on_a_replaced_inode(self):
        target = self.workspace / "file.ts"
        target.write_text("after\n")
        text = "*** Begin Patch\n*** Update File: file.ts\n@@\n-before\n+after\n*** End Patch\n"
        def analyze(*args, **kwargs):
            replacement = target.with_suffix(".new")
            replacement.write_text("after\n")
            replacement.replace(target)
            return SimpleNamespace(advisory="stale finding", unavailable=None)
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(analyze=analyze)):
            self.assertIsNone(self.invoke("mainframe-fallow-quality", self.payload(text)))
        self.assertEqual(target.read_text(), "after\n")

    def test_two_add_operations_on_the_same_absent_path_cannot_claim_creation(self):
        target = self.workspace / "shared.ts"
        analyze = unittest.mock.Mock(return_value=SimpleNamespace(advisory="structure", unavailable=None))
        quality = "mainframe-code-quality"
        fallow = "mainframe-fallow-quality"
        detectors = self.support / "detectors"
        detectors.mkdir()
        shutil.copyfile(ROOT / "hooks/mainframe-code-quality.py", detectors / (quality + ".py"))
        original = codex_hook._load_detector
        def load(name):
            return SimpleNamespace(analyze=analyze) if name == fallow else original(name)
        with patch.object(codex_hook, "_load_detector", side_effect=load):
            for actor in ("a", "b"):
                content = "// TODO: finish behavior\n" + ("const b = 1;\n" if actor == "b" else "")
                text = "*** Begin Patch\n*** Add File: shared.ts\n" + "".join("+" + line for line in content.splitlines(True)) + "*** End Patch\n"
                event = dict(self.payload(text), agent_id=actor)
                for hook in (quality, fallow):
                    self.invoke(hook, dict(event, hook_event_name="PreToolUse"))
            target.write_text("// TODO: finish behavior\n")
            target.write_text(content)
            self.invoke(fallow, event)
            self.invoke(quality, event)
            self.assertIsNone(self.invoke(quality, dict(event, hook_event_name="SubagentStop")))
            analyze.assert_not_called()

    def test_consumed_add_claim_does_not_prevent_later_recreation(self):
        target = self.workspace / "shared.ts"
        analyze = unittest.mock.Mock(return_value=SimpleNamespace(advisory="structure", unavailable=None))
        text = "*** Begin Patch\n*** Add File: shared.ts\n+export const x = 1;\n*** End Patch\n"
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(analyze=analyze)):
            for operation in ("create", "recreate"):
                event = self.payload(text, operation)
                self.invoke("mainframe-fallow-quality", dict(event, hook_event_name="PreToolUse"))
                target.write_text("export const x = 1;\n")
                result = self.invoke("mainframe-fallow-quality", event)
                self.assertEqual(result["hookSpecificOutput"]["additionalContext"], "structure")
                self.assertIsNone(self.invoke("mainframe-fallow-quality", event))
                target.unlink()
        self.assertEqual(analyze.call_count, 2)

    def test_exact_post_patch_diff_excludes_unrelated_changes_and_retains_no_source(self):
        target = self.workspace / "file.ts"
        target.write_text("unrelated user line\nconst newValue = 2;\nanchor\n")
        patch_text = "*** Begin Patch\n*** Update File: file.ts\n@@\n-const oldValue = 1;\n+const newValue = 2;\n anchor\n*** End Patch\n"
        calls = []
        def analyze(root, paths, diff, **options):
            calls.append((root, paths, diff, options))
            return SimpleNamespace(advisory="bounded structural finding", unavailable=None)
        detector = SimpleNamespace(analyze=analyze)
        with patch.object(codex_hook, "_load_detector", return_value=detector):
            result = self.invoke("mainframe-fallow-quality", self.payload(patch_text))
            self.assertIn("bounded structural finding", result["hookSpecificOutput"]["additionalContext"])
            self.assertNotIn("permissionDecision", result["hookSpecificOutput"])
            self.assertIsNone(self.invoke("mainframe-fallow-quality", self.payload(patch_text)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], [str(target)])
        self.assertIn("-const oldValue = 1;", calls[0][2])
        self.assertIn("+const newValue = 2;", calls[0][2])
        self.assertNotIn("+unrelated user line", calls[0][2])
        self.assertEqual(calls[0][3]["wholly_owned_paths"], [])
        for path in self.state.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"const oldValue", path.read_bytes())
                self.assertNotIn(b"unrelated user line", path.read_bytes())

    def test_add_whole_ownership_ambiguity_and_failure_are_bounded(self):
        target = self.workspace / "new.ts"
        patch_text = "*** Begin Patch\n*** Add File: new.ts\n+export const value = 2;\n*** End Patch\n"
        analyze = unittest.mock.Mock(return_value=SimpleNamespace(advisory=None, unavailable=None))
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(analyze=analyze)):
            addition = self.payload(patch_text)
            self.assertIsNone(self.invoke("mainframe-fallow-quality", {**addition, "hook_event_name": "PreToolUse"}))
            target.write_text("export const value = 2;\n")
            self.assertIsNone(self.invoke("mainframe-fallow-quality", addition))
            self.assertEqual(analyze.call_args.kwargs["wholly_owned_paths"], [str(target)])
            self.assertTrue(analyze.call_args.args[2].startswith("--- /dev/null\n+++ b/new.ts\n"))
            analyze.reset_mock()
            overwrite = self.payload(patch_text, "overwrite")
            self.assertIsNone(self.invoke("mainframe-fallow-quality", {**overwrite, "hook_event_name": "PreToolUse"}))
            self.assertIn("unavailable", self.invoke("mainframe-fallow-quality", overwrite)["hookSpecificOutput"]["additionalContext"])
            self.assertIsNone(self.invoke("mainframe-fallow-quality", overwrite))
            analyze.assert_not_called()
            target.write_text("duplicate\nduplicate\n")
            ambiguous = "*** Begin Patch\n*** Update File: new.ts\n@@\n-before\n+duplicate\n*** End Patch\n"
            data = self.payload(ambiguous, "ambiguous")
            output = self.invoke("mainframe-fallow-quality", data)
            self.assertIsNone(output)
            self.assertIsNone(self.invoke("mainframe-fallow-quality", data))
            analyze.assert_not_called()
            self.assertIsNone(self.invoke("mainframe-fallow-quality", {**data, "tool_use_id": "failure", "tool_response": {"isError": True}}))
        (self.support / ".disabled-mainframe-fallow-quality").write_bytes(b"")
        self.assertIsNone(self.invoke("mainframe-fallow-quality", self.payload(patch_text, "disabled")))

    def test_subagent_completion_uses_its_scope_and_reports_unresolved_retry_without_loop(self):
        seen = []
        def completion(scope, workspace, **options):
            seen.append((scope, workspace))
            return SimpleNamespace(block_reason="attributed unresolved finding", advisory=None)
        detector = SimpleNamespace(check_completion=completion)
        data = {"hook_event_name": "SubagentStop", "session_id": "shared-parent", "agent_id": "child",
                "cwd": str(self.workspace)}
        with patch.object(codex_hook, "_load_detector", return_value=detector):
            first = self.invoke("mainframe-code-quality", data)
            self.assertEqual(first["decision"], "block")
            terminal = self.invoke("mainframe-code-quality", {**data, "stop_hook_active": True})
            self.assertEqual(set(terminal), {"systemMessage"})
            self.assertIn("unresolved", terminal["systemMessage"])
        self.assertNotEqual(seen[0][0], "shared-parent")
        self.assertEqual(seen[0], seen[1])

    def test_reverse_patch_honors_named_context_and_end_of_file(self):
        before = ["func a() {", "}", "func b() {", "}"]
        marker = "// TODO: finish behavior"
        for body, good, moved in (
            (["@@ func a() {", "+" + marker, " }"], 1, 3),
            (["@@ func b() {", "+" + marker, " }"], 3, 1),
            (["@@", "+" + marker, " }"], 1, 3),
            (["@@", "+" + marker], 4, 1),
            (["@@", " }", "+" + marker, "*** End of File"], 4, 2),
        ):
            def reverse(index):
                return codex_hook._reverse_update(before[:index] + [marker] + before[index:],
                                                  body, matches_before=lambda lines: lines == before)
            with self.subTest(body=body):
                self.assertEqual(reverse(good), before)
                with self.assertRaises(ValueError):
                    reverse(moved)

    def test_scoped_update_with_repeated_postimage_uses_original_digest(self):
        nested = self.workspace / "child"
        nested.mkdir()
        target = self.workspace / "worker.py"
        before = "# TODO: finish\nvalue = 1\n"
        after = "# TODO: finish\n" * 2
        data = self.payload("*** Begin Patch\n*** Update File: ../worker.py\n@@\n-value = 1\n+# TODO: finish\n*** End Patch\n")
        data["cwd"] = str(nested)
        verify = codex_hook._edit_verifier(data)
        revision = codex_hook.hashlib.sha256(before.encode()).hexdigest()
        self.assertTrue(verify(target, revision, SimpleNamespace(exists=True, text=after)))
        self.assertFalse(verify(target, revision, SimpleNamespace(exists=True, text=after + "other = 2\n")))

    def test_quality_resolves_native_relative_paths_from_environment_cwd(self):
        subprocess.run(["git", "-C", str(self.workspace), "init", "-q"], check=True)
        subdirectory = self.workspace / "subdirectory"
        subdirectory.mkdir()
        capture = unittest.mock.Mock(return_value=SimpleNamespace(advisory=None))
        detector = SimpleNamespace(capture_before=capture)
        data = self.payload("*** Begin Patch\n*** Add File: edited.py\n+print('work')\n*** End Patch\n")
        data.update(hook_event_name="PreToolUse", cwd=str(subdirectory))
        with patch.object(codex_hook, "_load_detector", return_value=detector):
            self.assertIsNone(self.invoke("mainframe-code-quality", data))
        self.assertEqual(capture.call_args.args[3], [str(subdirectory / "edited.py")])

    def test_fallow_handles_multifile_edits_and_reports_unsupported_moves_without_reading_foreign_files(self):
        first = self.workspace / "first.ts"
        second = self.workspace / "second.ts"
        first.write_text("first new\nanchor one\n")
        second.write_text("second new\nanchor two\n")
        text = ("*** Begin Patch\n*** Update File: first.ts\n@@\n-first old\n+first new\n anchor one\n"
                "*** Update File: second.ts\n@@\n-second old\n+second new\n anchor two\n*** End Patch\n")
        analyze = unittest.mock.Mock(return_value=SimpleNamespace(advisory=None, unavailable="Fallow unavailable"))
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(analyze=analyze)):
            output = self.invoke("mainframe-fallow-quality", self.payload(text))
            self.assertNotIn("decision", output)
            self.assertEqual(analyze.call_args.args[1], [str(first), str(second)])
            self.assertIn("--- a/first.ts", analyze.call_args.args[2])
            self.assertIn("--- a/second.ts", analyze.call_args.args[2])
            analyze.reset_mock()
            moved = "*** Begin Patch\n*** Update File: first.ts\n*** Move to: renamed.ts\n@@\n-first old\n+first new\n*** End Patch\n"
            result = self.invoke("mainframe-fallow-quality", self.payload(moved, "move"))
            self.assertIn("unavailable", result["hookSpecificOutput"]["additionalContext"])
            analyze.assert_not_called()

    def test_parent_and_child_completion_state_are_isolated_and_clean_retry_is_silent(self):
        checked = []
        def completion(scope, workspace, **options):
            checked.append(scope)
            return SimpleNamespace(block_reason=None, advisory="unavailable")
        with patch.object(codex_hook, "_load_detector", return_value=SimpleNamespace(check_completion=completion)):
            for data in [{"hook_event_name": "Stop", "session_id": "parent", "cwd": str(self.workspace)},
                         {"hook_event_name": "SubagentStop", "session_id": "parent", "agent_id": "child", "cwd": str(self.workspace), "stop_hook_active": True}]:
                self.assertIsNone(self.invoke("mainframe-code-quality", data))
            missing_child = {"hook_event_name": "SubagentStop", "session_id": "parent", "cwd": str(self.workspace)}
            self.assertIsNone(self.invoke("mainframe-code-quality", missing_child))
        self.assertEqual(checked[0], "parent")
        self.assertEqual(len(checked), 2)
        self.assertNotEqual(checked[0], checked[1])
        self.assertFalse(self.state.exists())

    def test_plain_native_spawn_with_unverified_selectable_schema_is_neutral(self):
        detector = SimpleNamespace(decision_reason=lambda model, effort: "Choose both controls" if not model or not effort else None)
        data = {"hook_event_name": "PreToolUse", "tool_name": "spawn_agent", "tool_input": {}}
        with patch.object(codex_hook, "_load_detector", return_value=detector):
            self.assertIsNone(self.invoke("mainframe-subagent-selection", data))
            data["tool_input"] = {"model": "selected", "reasoning_effort": "high", "fork_context": False}
            self.assertIsNone(self.invoke("mainframe-subagent-selection", data))


if __name__ == "__main__":
    unittest.main()
