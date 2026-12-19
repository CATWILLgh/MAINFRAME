"""Current Desktop delivery and exact native post-edit attribution fixtures."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import io
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from installer import zcode_hook
from installer.desktop import ZCODE
from installer.core import Conflict, digest, encode_json, transact
from installer.runtime import CODE_QUALITY_TOOLS, FALLOW_TOOLS
from installer.zcode import ZCode, FULL_MAPPING_RUNTIMES, hook_registration, mapping_supported
from installer.runtime import runtime_bin

ROOT = Path(__file__).resolve().parents[1]
CURRENT = "4.2.1.11467"
ZCODE_400 = "4.0.0.10870"
ZCODE_412 = "4.1.2.11125"
PROJECT_HARNESS = "mainframe-project-harness"
FALLOW = "mainframe-fallow-quality"


class CurrentZCodeInstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mainframe-zcode-current-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name).resolve()
        self.root, self.home = base / "source", base / "home"
        self.root.mkdir(); self.home.mkdir()
        for name in ("LICENSES", "instructions", "skills", "agents", "commands", "hooks", "plugins", "installer"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        credentials = self.root / "shared/credentials"
        credentials.mkdir(parents=True)
        for name in ("mainframe-secret", "credentials-index.template.md"):
            shutil.copyfile(ROOT / "shared/credentials" / name, credentials / name)
        for name in ("ADAPTATION.example.json", ".gitignore", "install.py"):
            shutil.copyfile(ROOT / name, self.root / name)
        self.adapter = ZCode(self.root, self.home, version=CURRENT)

    def test_current_full_delivery_maps_every_component_and_converges(self):
        self.assertTrue(mapping_supported(CURRENT))
        self.assertTrue(mapping_supported("4.2.0.11320"))
        self.assertIn(ZCODE_412, FULL_MAPPING_RUNTIMES)
        self.assertIn("3.18.2.10443", FULL_MAPPING_RUNTIMES)
        self.assertIn("3.18.0.10300", FULL_MAPPING_RUNTIMES)
        from installer.zcode import runtime_tools
        self.assertEqual(runtime_tools(CURRENT, "desktop"), CODE_QUALITY_TOOLS + FALLOW_TOOLS)
        self.assertEqual(runtime_tools("unknown", "desktop"), CODE_QUALITY_TOOLS)
        changes, report = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(self.adapter.plan()[0], [])
        self.assertTrue((self.adapter.hooks / "detectors" / (FALLOW + ".py")).is_file())
        cfg = json.loads(self.adapter.config.read_bytes())
        callbacks = [hook for group in cfg["hooks"]["events"]["PostToolUse"] for hook in group["hooks"]]
        self.assertEqual(sum(hook["args"][-2] == "mainframe-post-edit" for hook in callbacks), 1)
        self.assertEqual(next(hook["timeoutMs"] for hook in callbacks if hook["args"][-2] == "mainframe-post-edit"), 20000)
        self.assertNotIn("SubagentStop", cfg["hooks"]["events"])
        state = json.loads(self.adapter.state_path.read_bytes())
        rows = [row for group in state["components"].values() for row in group.values()]
        source = json.loads((self.root / "ADAPTATION.example.json").read_text())
        self.assertEqual(
            {category: set(entries) for category, entries in state["components"].items()},
            {category: set(entries) for category, entries in source["components"].items()},
        )
        self.assertEqual([row["source"] for row in rows if row["delivery"] == "pending"],
                         ["hooks/mainframe-dev-servers.rs"])
        self.assertIn("--dev-servers", state["components"]["hooks"]["mainframe-dev-servers"]["next_action"])
        selection = state["components"]["hooks"]["mainframe-subagent-selection"]
        self.assertEqual(selection["delivery"], "unsupported")
        self.assertIn("both", selection["reason"])
        self.assertIn(FALLOW, report["retained_partial_bindings"])
        self.assertIn("Primary", report["hook_scope"])
        self.assertIn("Bash", report["read_only_role_limits"])
        projection = self.adapter.skills / "mainframe-tickets-find/SKILL.md"
        self.assertIn("Implicit selection grants no authority", projection.read_text().split("---", 2)[2])

    def _install_delegation(self):
        self.addCleanup(self.adapter.clean_event_state)
        name = "mainframe-skill-reminder"
        self.adapter.version = ZCODE_412
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        before = json.loads(self.adapter.config.read_bytes())["hooks"]["events"]["PostToolUse"]
        self.assertFalse(any(g["matcher"] == "Agent|Task" for g in before))
        self.adapter.version = CURRENT
        changes, report = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        cfg = json.loads(self.adapter.config.read_bytes())
        groups = cfg["hooks"]["events"]["PostToolUse"]
        self.assertEqual(len(groups), len(before) + 1)
        self.assertEqual(groups[:-1], before)
        self.assertEqual(groups[-1]["matcher"], "Agent|Task")
        self.assertIn(name, report["retained_partial_bindings"])
        self.assertEqual(self.adapter.plan()[0], [])
        callback, = groups[-1]["hooks"]
        self.assertTrue(callback["enabled"])
        return cfg, callback

    def test_delegation_advice_through_registered_callback(self):
        _, callback = self._install_delegation()
        response = dict(status="async_launched", agentId="private-id", prompt="private task",
                        description="private", outputFile="private path")
        event = dict(session_id="session", turnId="first", tool_use_id="call", cwd=str(self.home),
                     tool_name="Agent", hook_event_name="PostToolUse", tool_response=response,
                     tool_input={"prompt": "private task", "description": "private"})

        def invoke(**changes):
            payload = event | changes
            result = subprocess.run([callback["command"], *callback["args"]], input=json.dumps(payload),
                                    capture_output=True, text=True, timeout=5, check=True)
            self.assertEqual(result.stderr, "")
            return result.stdout

        for invalid in (dict(turnId=None), dict(turn_id="other"), dict(session_id=""),
                        dict(tool_use_id=""), dict(tool_name="Bash"), dict(toolName="Write"),
                        dict(hook_event_name="PreToolUse"), dict(hook_event_name="PostToolUseFailure"),
                        dict(tool_response=None), dict(tool_response={}), dict(toolResponse={}),
                        dict(tool_response=dict(response, status="failed")),
                        dict(tool_response=dict(response, isError=True)), dict(tool_response=dict(response, agentId=""))):
            self.assertEqual(invoke(**invalid), "", invalid)
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(lambda i: invoke(tool_use_id=str(i)), range(8)))
        advice, = [json.loads(reply) for reply in replies if reply]
        self.assertEqual(set(advice), {"hookSpecificOutput"})
        context = advice["hookSpecificOutput"]
        self.assertEqual(set(context), {"hookEventName", "additionalContext"})
        self.assertEqual(context["hookEventName"], "PostToolUse")
        self.assertIn("original goal", context["additionalContext"])
        self.assertNotIn("private", context["additionalContext"])
        completed = dict(status="completed", agentId="private-id", prompt="private task",
                         content=[{"type": "text", "text": "private " * 18000}], totalToolUseCount=0, totalDurationMs=1)
        self.assertFalse(invoke(tool_name="Task", tool_response=completed))
        foreground = invoke(tool_name="Task", tool_response=completed, toolResponse=completed, turnId="next")
        self.assertEqual(json.loads(foreground), advice)
        self.assertEqual(json.loads(invoke(session_id="other")), advice)
        self.assertNotIn(b"private", (self.adapter.event_state / "events.sqlite3").read_bytes())

    def test_delegation_disable_and_removal(self):
        cfg, callback = self._install_delegation()
        name = "mainframe-skill-reminder"

        def invoke():
            payload = dict(hookEventName="PostToolUse", toolName="Task", toolCallId="task",
                           toolInput={"prompt": "review"}, sessionId="session", turnId="turn",
                           toolResponse={"status": "async_launched", "agentId": "worker"})
            return subprocess.check_output([callback["command"], *callback["args"]],
                                           input=json.dumps(payload).encode(), timeout=5)

        for enabled in (False, True):
            transact(self.adapter.control(enabled, name), self.adapter.journal, self.adapter.allowed)
            self.assertEqual(bool(invoke()), enabled)
        callback["enabled"] = False
        self.adapter.config.write_bytes(encode_json(cfg))
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(json.loads(self.adapter.config.read_bytes()), cfg)
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertFalse(invoke())

    def test_skill_only_checks_nested_sibling_links_without_following_aliases(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        name = "mainframe-go-backend"
        page = self.root / "skills" / name / "references/testing.md"
        page.write_text(page.read_text() + '\n[Other](<../../mainframe-testing/references/other.md> "Guide")\n')
        link = self.adapter.skills / "mainframe-testing/references/other.md"
        link.symlink_to(page)
        changes, report = self.adapter.plan_skill(name)
        self.assertEqual(report["missing_skill_references"], ["mainframe-testing/references/other.md"])
        transact(changes, self.adapter.journal, self.adapter.allowed)
        row = json.loads(self.adapter.state_path.read_bytes())["components"]["skills"][name]
        self.assertEqual(row["next_action"], report["native_acceptance"])
        self.assertIn("refresh Skills once", row["next_action"])
        self.assertTrue(link.is_symlink())

    def test_newer_desktop_is_admitted_only_for_the_selected_skill(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        target = self.adapter.skills / "mainframe-openspec/SKILL.md"
        target.unlink()
        config = self.adapter.config.read_bytes()
        self.adapter.version = "3.17.2.9661"
        changes, report = self.adapter.plan_skill("mainframe-openspec")
        self.assertEqual({row["path"] for row in report["changes"]},
                         {str(target), str(self.adapter.state_path)})
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(target.read_bytes(), (self.root / "skills/mainframe-openspec/SKILL.md").read_bytes())
        self.assertEqual(self.adapter.config.read_bytes(), config)
        self.assertEqual(self.adapter.plan_skill("mainframe-openspec")[1]["changes"], [])

    def run_zcode_400(self, action, *selectors):
        return subprocess.run(
            [sys.executable, "-B", str(self.root / "install.py"), "zcode", action,
             "--surface", "desktop", "--home", str(self.home), "--runtime-version",
             ZCODE_400, "--details", *selectors],
            cwd=self.root, capture_output=True, text=True, timeout=10,
        )

    def test_zcode_400_cli_updates_only_the_project_harness_skill(self):
        source = self.root / "skills" / PROJECT_HARNESS
        entry = source / "SKILL.md"
        reference = source / "references/zcode-goals.md"
        current_entry, current_reference = entry.read_bytes(), reference.read_bytes()
        entry.write_text("---\nname: mainframe-project-harness\ndescription: Existing skill\n---\nOld body\n")
        reference.unlink()
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        entry.write_bytes(current_entry)
        reference.write_bytes(current_reference)
        for path in ("commands/mainframe-review-branch.md", "instructions/global.md",
                     "skills/mainframe-testing/SKILL.md", "hooks/mainframe-code-quality.py"):
            file = self.root / path
            file.write_bytes(file.read_bytes() + b"\nUnrelated source edit.\n")

        state = json.loads(self.adapter.state_path.read_bytes())
        state["components"]["skills"][PROJECT_HARNESS]["verification"] = "passed"
        self.adapter.state_path.write_bytes(encode_json(state))
        before = self.adapter.receipt()
        other_files = {
            path: (Path(path).read_bytes(), Path(path).stat().st_mode)
            for path, row in before["files"].items()
            if row["component"] != "skills." + PROJECT_HARNESS
        }
        target = self.adapter.skills / PROJECT_HARNESS
        selected = ("--skill", PROJECT_HARNESS)
        plan = self.run_zcode_400("plan", *selected)
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertEqual({(row["action"], row["path"]) for row in json.loads(plan.stdout)["changes"]},
                         {("update", str(target / "SKILL.md")),
                          ("create", str(target / "references/zcode-goals.md")),
                          ("update", str(self.adapter.state_path)),
                          ("update", str(self.adapter.receipt_path))})
        self.assertEqual(self.run_zcode_400("verify", *selected).returncode, 1)
        applied = self.run_zcode_400("apply", *selected)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual((target / "SKILL.md").read_bytes(), current_entry)
        self.assertEqual((target / "references/zcode-goals.md").read_bytes(), current_reference)
        self.assertEqual((target / "references/zcode-goals.md").stat().st_mode & 0o777, 0o644)
        after = self.adapter.receipt()
        for path, (data, mode) in other_files.items():
            self.assertEqual(after["files"][path], before["files"][path], path)
            self.assertEqual((Path(path).read_bytes(), Path(path).stat().st_mode), (data, mode), path)
        self.assertEqual(after["hook_groups"], before["hook_groups"])
        updated_state = json.loads(self.adapter.state_path.read_bytes())
        self.assertEqual(updated_state["components"]["skills"][PROJECT_HARNESS]["verification"], "pending")
        for snapshot in (state, updated_state):
            del snapshot["components"]["skills"][PROJECT_HARNESS]
        self.assertEqual(updated_state, state)
        verified = self.run_zcode_400("verify", *selected)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertTrue(json.loads(verified.stdout)["scoped_update_matches"])
        self.assertEqual(json.loads(verified.stdout)["changes"], [])

    def test_zcode_400_cli_keeps_existing_installation_and_version_boundaries(self):
        selected = ("--skill", PROJECT_HARNESS)
        new_home = self.run_zcode_400("apply", *selected)
        self.assertEqual(new_home.returncode, 2)
        self.assertIn("existing same-source installation", new_home.stderr)
        self.assertFalse(self.adapter.zcode.exists())
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)

        for flags in ((), ("--todo",), ("--skill", "mainframe-testing"),
                      ("--skill", "mainframe-openspec"), (*selected, "--runtime-version", "4.0.0.10871")):
            with self.subTest(flags=flags):
                rejected = self.run_zcode_400("apply", *flags)
                self.assertEqual(rejected.returncode, 2)
                self.assertIn("Revalidate the maintained ZCode mapping", rejected.stderr)
        receipt = self.adapter.receipt()
        receipt["source"] = str(self.root.parent / "foreign")
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        foreign = self.run_zcode_400("apply", *selected)
        self.assertEqual(foreign.returncode, 2)
        self.assertIn("existing same-source installation", foreign.stderr)
        receipt["source"] = str(self.root)
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        self.adapter.state_path.unlink()
        missing_state = self.run_zcode_400("apply", *selected)
        self.assertEqual(missing_state.returncode, 2)
        self.assertIn("matching existing adaptation state", missing_state.stderr)
        self.assertFalse(self.adapter.lock_path.exists())

    def test_zcode_400_cli_checks_the_explicit_app_even_for_an_isolated_home(self):
        app = self.root.parent / "Synthetic ZCode.app"
        plist = app / "Contents/Info.plist"
        plist.parent.mkdir(parents=True)
        info = {"CFBundleIdentifier": "dev.zcode.app", "CFBundleVersion": CURRENT}
        plist.write_bytes(plistlib.dumps(info))
        selectors = ("--skill", PROJECT_HARNESS, "--zcode-app", str(app))
        mismatch = self.run_zcode_400("apply", *selectors)
        self.assertEqual(mismatch.returncode, 2)
        self.assertIn("Supplied ZCode build conflicts", mismatch.stderr)
        self.assertFalse(self.adapter.zcode.exists())
        info["CFBundleVersion"] = ZCODE_400
        plist.write_bytes(plistlib.dumps(info))
        matching = self.run_zcode_400("plan", *selectors)
        self.assertEqual(matching.returncode, 2)
        self.assertIn("existing same-source installation", matching.stderr)

    def test_zcode_400_cli_checks_the_resolved_default_profile_and_keeps_fixture_overrides(self):
        specification = importlib.util.spec_from_file_location("zcode_400_entrypoint", self.root / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        local_home = self.root.parent / "synthetic-local-home"
        local_profile = local_home / ".zcode"
        local_profile.mkdir(parents=True)
        profile_alias = self.root.parent / "profile-alias"
        profile_alias.symlink_to(local_profile, target_is_directory=True)
        options = ["zcode", "apply", "--surface", "desktop", "--home", str(self.home),
                   "--runtime-version", ZCODE_400, "--skill", PROJECT_HARNESS]
        with (patch.object(Path, "cwd", return_value=self.root),
              patch.object(Path, "home", return_value=local_home),
              patch("installer.zcode.desktop_version", return_value=CURRENT) as version):
            with self.assertRaisesRegex(Conflict, "existing same-source installation"):
                entrypoint.main(options)
            version.assert_not_called()
            with self.assertRaisesRegex(Conflict, "Supplied ZCode build conflicts"):
                entrypoint.main([*options, "--zcode-home", str(profile_alias)])
            version.assert_called_once_with(Path("/Applications/ZCode.app"))
        self.assertEqual(list(local_profile.iterdir()), [])
        self.assertFalse(self.adapter.zcode.exists())

    def test_zcode_400_cli_rejects_executables_and_unowned_markdown(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        source = self.root / "skills" / PROJECT_HARNESS / "references"
        target = self.adapter.skills / PROJECT_HARNESS / "references"
        for name, mode in (("fixture.py", 0o644), ("fixture.md", 0o755)):
            with self.subTest(name=name):
                resource = source / name
                resource.write_text("Unexpected package content.\n")
                resource.chmod(mode)
                rejected = self.run_zcode_400("apply", "--skill", PROJECT_HARNESS)
                self.assertEqual(rejected.returncode, 2)
                self.assertIn("non-executable Markdown", rejected.stderr)
                self.assertFalse((target / name).exists())
                resource.unlink()
        foreign = target / "fixture.md"
        foreign.write_text("Preserve this user file.\n")
        (source / foreign.name).write_text("Unexpected package content.\n")
        rejected = self.run_zcode_400("apply", "--skill", PROJECT_HARNESS)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("no installer ownership", rejected.stderr)
        self.assertEqual(foreign.read_text(), "Preserve this user file.\n")

    def test_current_upgrade_preserves_role_settings_and_native_disables(self):
        self.adapter.version = "3.14.4.7912"
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        role = self.adapter.agents / "mainframe-researcher.md"
        role.write_bytes(role.read_bytes().replace(b"name: mainframe-researcher\n", b'name: mainframe-researcher\nmodel: "specific/provider-model"\nthoughtLevel: high\ncolor: blue\ninjectAgentsMd: false\n'))
        cfg = json.loads(self.adapter.config.read_bytes()); cfg["user"] = {"preserve": True}
        cfg["hooks"]["enabled"] = False
        cfg["hooks"]["events"]["PreToolUse"][0]["hooks"][0]["enabled"] = False
        cfg["hooks"]["events"]["PreToolUse"][1]["hooks"][0]["enabled"] = False
        cfg["hooks"]["events"]["Stop"][0]["hooks"][0]["enabled"] = False
        old_matcher = "startup|clear|compact|resume"
        cfg["hooks"]["events"]["SessionStart"][0]["matcher"] = old_matcher
        receipt = self.adapter.receipt()
        receipt["hook_groups"]["SessionStart"][0]["matcher"] = old_matcher
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        user_hook = {"matcher": "Write", "hooks": [{"type": "process", "command": "user-check", "enabled": True}]}
        cfg["hooks"]["events"]["PreToolUse"].append(user_hook)
        self.adapter.config.write_bytes(encode_json(cfg))
        self.adapter.version = CURRENT
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        current = json.loads(self.adapter.config.read_bytes())
        self.assertFalse(current["hooks"]["enabled"])
        self.assertFalse(current["hooks"]["events"]["PreToolUse"][0]["hooks"][0]["enabled"])
        self.assertFalse(current["hooks"]["events"]["PreToolUse"][1]["hooks"][0]["enabled"])
        self.assertTrue(current["hooks"]["events"]["PostToolUseFailure"][0]["hooks"][0]["enabled"])
        self.assertFalse(current["hooks"]["events"]["Stop"][0]["hooks"][0]["enabled"])
        self.assertTrue(current["hooks"]["events"]["PostToolUse"][0]["hooks"][0]["enabled"])
        self.assertEqual(current["hooks"]["events"]["PreToolUse"][-1], user_hook)
        self.assertEqual([group["matcher"] for group in current["hooks"]["events"]["SessionStart"]],
                         ["startup|clear|resume|fork"])
        self.assertEqual(current["user"], {"preserve": True})
        for value in (b"specific/provider-model", b"thoughtLevel: high", b"color: blue", b"injectAgentsMd: false"):
            self.assertIn(value, role.read_bytes())
        self.assertEqual(self.adapter.plan()[0], [])

    def test_current_full_upgrade_keeps_installed_scoped_advisory_and_both_disable_controls(self):
        from installer.dev_servers import NAME, plan_dev_servers

        self.adapter.version = "3.18.2.10443"
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.adapter.version = CURRENT
        crate = Path("native/mainframe-hooks/Cargo.toml")
        (self.root / crate).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / crate, self.root / crate)
        version = tomllib.loads((self.root / crate).read_text())["package"]["version"]
        binary = self.home / "advisory-fixture"
        binary.write_text(f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo "mainframe-hooks {version}"; fi\n')
        binary.chmod(0o700)
        selected, _ = plan_dev_servers(self.adapter, "zcode", binary, digest(binary.read_bytes()))
        transact(selected, self.adapter.journal, self.adapter.allowed)
        transact(self.adapter.control(False, NAME), self.adapter.journal, self.adapter.allowed)
        config = json.loads(self.adapter.config.read_bytes())
        group = next(group for group in config["hooks"]["events"]["SessionStart"]
                     if group["matcher"] == "compact|resume")
        group["hooks"][0]["enabled"] = False
        self.adapter.config.write_bytes(encode_json(config))
        marker = self.adapter.hooks / (".disabled-" + NAME)
        executable = next(self.adapter.hooks.glob(NAME + "-*"))
        previous = self.adapter.receipt()
        changes, report = self.adapter.plan()
        self.assertNotIn("dev_servers_retirement", report)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        current = self.adapter.receipt()
        self.assertEqual(current["dev_servers_created_events"], previous["dev_servers_created_events"])
        self.assertEqual(current["files"][str(executable)], previous["files"][str(executable)])
        self.assertTrue(current["disabled_markers"][NAME])
        self.assertTrue(marker.exists())
        self.assertEqual(executable.read_bytes(), binary.read_bytes())
        self.assertIn(group, current["hook_groups"]["SessionStart"])
        config["hooks"]["events"]["PostToolUse"].append({
            "matcher": "Agent|Task", "hooks": [hook_registration(
                self.adapter.hooks, "mainframe-skill-reminder", self.adapter.event_state, 2000)]})
        self.assertEqual(json.loads(self.adapter.config.read_bytes()), config)
        state = json.loads(self.adapter.state_path.read_bytes())
        self.assertEqual(state["components"]["hooks"][NAME]["delivery"], "installed")
        self.assertIn("disabled", state["components"]["hooks"][NAME]["next_action"].lower())
        self.assertEqual(self.adapter.plan()[0], [])
        self.assertEqual(plan_dev_servers(self.adapter, "zcode")[0], [])
        transact(self.adapter.control(True, NAME), self.adapter.journal, self.adapter.allowed)
        group["hooks"][0]["enabled"] = True
        self.adapter.config.write_bytes(encode_json(config))
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        state = json.loads(self.adapter.state_path.read_bytes())
        self.assertIn("resume or compaction", state["components"]["hooks"][NAME]["next_action"])
        self.assertEqual(self.adapter.plan()[0], [])


    def test_split_post_callbacks_migrate_only_when_all_are_enabled(self):
        for toggles in ((True, True, True), (False, True, True), (False, False, False)):
            with self.subTest(toggles=toggles):
                # Install once, then emulate the previous owned split registration.
                if not self.adapter.receipt_path.exists():
                    changes, _ = self.adapter.plan()
                    transact(changes, self.adapter.journal, self.adapter.allowed)
                cfg = json.loads(self.adapter.config.read_bytes())
                receipt = self.adapter.receipt()
                callbacks = [hook_registration(self.adapter.hooks, name, self.adapter.event_state, timeout, runtime_bin(self.home))
                             for name, timeout in (("mainframe-code-quality", 60000),
                                                   ("mainframe-commit-checkpoint", 5000),
                                                   (FALLOW, 10000))]
                for callback, enabled in zip(callbacks, toggles):
                    callback["enabled"] = enabled
                groups = [{"matcher": "Write|Edit", "hooks": callbacks[:2]},
                          {"matcher": "Write|Edit", "hooks": callbacks[2:]}]
                for target in (cfg["hooks"]["events"], receipt["hook_groups"]):
                    target["PostToolUse"] = groups + [group for group in target["PostToolUse"]
                                                      if group.get("matcher") != "Write|Edit"]
                self.adapter.config.write_bytes(encode_json(cfg))
                self.adapter.receipt_path.write_bytes(encode_json(receipt))
                changes, _ = self.adapter.plan()
                transact(changes, self.adapter.journal, self.adapter.allowed)
                result = json.loads(self.adapter.config.read_bytes())["hooks"]["events"]["PostToolUse"]
                actual = [hook for group in result if group.get("matcher") == "Write|Edit" for hook in group["hooks"]]
                if all(toggles):
                    self.assertEqual([hook["args"][-2] for hook in actual], ["mainframe-post-edit"])
                else:
                    self.assertEqual([hook["enabled"] for hook in actual], list(toggles))
                self.assertEqual(self.adapter.plan()[0], [])

    def test_python_relocation_preserves_each_native_switch_and_callback_order(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        cfg = json.loads(self.adapter.config.read_bytes())
        receipt = self.adapter.receipt()
        events = cfg["hooks"]["events"]
        for groups in receipt["hook_groups"].values():
            for group in groups:
                for hook in group["hooks"]:
                    hook["args"][4] = "/previous/python3"
        cfg["hooks"]["events"] = deepcopy(receipt["hook_groups"])
        for groups in events.values():
            groups[0]["hooks"][0]["enabled"] = False
            groups.append({"hooks": [{"type": "process", "command": "custom", "enabled": True}]})
        for event, groups in cfg["hooks"]["events"].items():
            groups[0]["hooks"][0]["enabled"] = False
            groups.append(events[event][-1])
        self.adapter.config.write_bytes(encode_json(cfg))
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(json.loads(self.adapter.config.read_bytes())["hooks"]["events"], events)
        self.assertEqual(self.adapter.plan()[0], [])

    def test_combined_post_native_disable_survives_update(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        cfg = json.loads(self.adapter.config.read_bytes())
        receipt = self.adapter.receipt()
        for events in (cfg["hooks"]["events"], receipt["hook_groups"]):
            callback = events["PostToolUse"][0]["hooks"][0]
            callback["timeoutMs"] = 75000
            callback["enabled"] = False
        self.adapter.config.write_bytes(encode_json(cfg))
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        groups = json.loads(self.adapter.config.read_bytes())["hooks"]["events"]["PostToolUse"]
        post = next(group["hooks"][0] for group in groups if group.get("matcher") == "Write|Edit")
        self.assertFalse(post["enabled"])
        self.assertEqual(post["timeoutMs"], 20000)

    def test_split_pre_callbacks_preserve_native_disables_or_consolidate(self):
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        for toggles in ((True, True), (False, True), (True, False), (False, False)):
            with self.subTest(toggles=toggles):
                cfg = json.loads(self.adapter.config.read_bytes())
                receipt = self.adapter.receipt()
                callbacks = [hook_registration(self.adapter.hooks, name, self.adapter.event_state, timeout, runtime_bin(self.home))
                             for name, timeout in (("mainframe-pre-shell", 5000), ("mainframe-skill-reminder", 2000))]
                groups = [{"matcher": "Bash", "hooks": [callback]} for callback in callbacks]
                for group, enabled in zip(groups, toggles):
                    group["hooks"][0]["enabled"] = enabled
                for events in (cfg["hooks"]["events"], receipt["hook_groups"]):
                    events["PreToolUse"] = groups + [group for group in events["PreToolUse"] if group.get("matcher") != "Bash"]
                self.adapter.config.write_bytes(encode_json(cfg))
                self.adapter.receipt_path.write_bytes(encode_json(receipt))
                changes, _ = self.adapter.plan()
                transact(changes, self.adapter.journal, self.adapter.allowed)
                result = json.loads(self.adapter.config.read_bytes())["hooks"]["events"]["PreToolUse"]
                actual = [hook for group in result if group.get("matcher") == "Bash" for hook in group["hooks"]]
                if toggles[0]:
                    self.assertEqual([hook["args"][-2] for hook in actual], ["mainframe-before-shell"])
                    self.assertTrue(actual[0]["enabled"])
                else:
                    self.assertEqual([hook["args"][-2] for hook in actual], ["mainframe-pre-shell"])
                    self.assertFalse(actual[0]["enabled"])
                self.assertEqual(self.adapter.plan()[0], [])

    def test_reminder_upgrade_retires_owned_files_and_preserves_native_policy(self):
        self._check_reminder_upgrade(ZCODE_412)

    def test_delegation_upgrade_replaces_legacy_read_advice_and_keeps_disables(self):
        self._check_reminder_upgrade(CURRENT)

    def _install_legacy_read_reminder(self):
        # Start without the delegation binding, then install the old Read fixture.
        self.adapter.version = ZCODE_412
        changes, _ = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        name = "mainframe-skill-reminder"
        receipt = self.adapter.receipt()
        cfg = json.loads(self.adapter.config.read_bytes())
        callback = hook_registration(self.adapter.hooks, name, self.adapter.event_state,
                                     2000, runtime_bin(self.home))
        callback["enabled"] = False
        group = {"matcher": "Bash|Read", "hooks": [callback]}
        cfg["hooks"]["events"]["PostToolUse"].append(group)
        receipt["hook_groups"]["PostToolUse"].append(group)
        foreign = {"matcher": "Read", "hooks": [{"type": "process", "command": "user-check", "enabled": True}]}
        cfg["hooks"]["events"]["PostToolUse"].append(foreign)
        skill = self.adapter.skills / "mainframe-testing/SKILL.md"
        cfg["skills"] = {str(skill): {"enable": False}}
        retired_paths = [
            self.adapter.hooks / filename for filename in
            ("detectors/mainframe-skill-reminder.py", "native_skill_reminder.py",
             "skill_reminder.py", "skill_profiles.py")
        ]
        retained = retired_paths[-1]
        for path in retired_paths:
            path.write_bytes(b"# synthetic former reminder artifact\n")
            path.chmod(0o600)
            receipt["files"][str(path)] = {
                "component": "hooks." + name, "mode": 0o600, "owned": path != retained,
                "retain": False, "sha256": digest(path.read_bytes()),
            }
        self.adapter.config.write_bytes(encode_json(cfg))
        self.adapter.receipt_path.write_bytes(encode_json(receipt))
        return name, cfg, group, foreign, skill, retired_paths

    def _check_reminder_upgrade(self, version):
        name, cfg, group, foreign, skill, retired_paths = self._install_legacy_read_reminder()
        retained = retired_paths[-1]

        for older, validate in (("3.14.3.7762", "validate_content_update"),
                                ("3.14.5.7961", "validate_skill_delivery")):
            bounded = ZCode(self.root, self.home, version=older)
            with self.subTest(version=version), self.assertRaisesRegex(Conflict, "Bounded|bounded"):
                getattr(bounded, validate)(bounded.plan()[0], bounded.receipt())
        self.assertEqual(json.loads(self.adapter.config.read_bytes()), cfg)
        self.assertTrue(all(path.is_file() for path in retired_paths))

        transact(self.adapter.control(False, name), self.adapter.journal, self.adapter.allowed)
        marker = self.adapter.hooks / (".disabled-" + name)
        self.assertTrue(marker.is_file())
        with self.assertRaisesRegex(Conflict, "Unknown maintained ZCode hook"):
            self.adapter.control(True, name)
        self.adapter.version = version
        changes, report = self.adapter.plan()
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertIn(name, report["unsupported_full_contracts"])
        if version == CURRENT:
            self.assertIn(name, report["retained_partial_bindings"])
            self.assertEqual(retired_paths[0].read_bytes(), (ROOT / "hooks" / (name + ".py")).read_bytes())
            retired_paths = retired_paths[1:]
        else:
            self.assertNotIn(name, report["retained_partial_bindings"])
        self.assertTrue(skill.is_file())
        self.assertTrue(all(not path.exists() for path in retired_paths[:-1]))
        self.assertTrue(retained.is_file())
        updated = json.loads(self.adapter.config.read_bytes())
        self.assertEqual(updated["skills"], cfg["skills"])
        self.assertNotIn(group, updated["hooks"]["events"]["PostToolUse"])
        self.assertIn(foreign, updated["hooks"]["events"]["PostToolUse"])
        self.assertEqual(self.adapter.plan()[0], [])
        if version == CURRENT:
            self.assertTrue(marker.exists())
            delegation, = [g for g in updated["hooks"]["events"]["PostToolUse"] if g["matcher"] == "Agent|Task"]
            self.assertFalse(delegation["hooks"][0]["enabled"])
        else:
            with self.assertRaisesRegex(Conflict, "Unknown maintained ZCode hook"):
                self.adapter.control(False, name)
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertFalse(marker.exists())
        self.assertTrue(retained.is_file())
        remaining = json.loads(self.adapter.config.read_bytes())
        self.assertEqual(remaining["skills"], cfg["skills"])
        self.assertEqual(remaining["hooks"]["events"]["PostToolUse"], [foreign])

    def test_full_apply_does_not_activate_hooks_when_runtime_preparation_fails(self):
        specification = importlib.util.spec_from_file_location("mainframe_zcode_failed_runtime", self.root / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        foreign = self.home / "foreign-native-state"
        foreign.write_bytes(b"preserve user state")
        before = {path: path.read_bytes() for path in self.home.rglob("*") if path.is_file()}
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", CURRENT]
        required = CODE_QUALITY_TOOLS + FALLOW_TOOLS + ("openspec",)
        with (patch.object(Path, "cwd", return_value=self.root),
              patch.object(entrypoint, "ensure_runtime", side_effect=Conflict("fixture runtime unavailable")) as ensure,
              patch("sys.stdout", new_callable=io.StringIO)):
            with self.assertRaisesRegex(Conflict, "fixture runtime unavailable"):
                entrypoint.main(["zcode", "apply", *options])
            ensure.assert_called_once_with(self.home, required)
        # Preserve the lock inode used for mutual exclusion.
        self.assertEqual(before, {path: path.read_bytes() for path in self.home.rglob("*")
                                  if path.is_file() and path != self.adapter.lock_path})
        self.assertFalse(self.adapter.receipt_path.exists())
        self.assertFalse(self.adapter.state_path.exists())
        self.assertFalse(self.adapter.index.exists())

    def test_entrypoint_full_routes_require_fallow_and_enable_infers_receipted_binding(self):
        specification = importlib.util.spec_from_file_location("mainframe_zcode_current_entrypoint", self.root / "install.py")
        entrypoint = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(entrypoint)
        options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", CURRENT]
        required = CODE_QUALITY_TOOLS + FALLOW_TOOLS
        package_tools = (*required, "openspec")
        ready = {"ready": True, "required": list(package_tools), "missing": []}
        with (patch.object(Path, "cwd", return_value=self.root),
              patch.object(entrypoint, "ensure_runtime", return_value=ready) as ensure,
              patch.object(entrypoint, "runtime_status", return_value=ready) as status,
              patch("sys.stdout", new_callable=io.StringIO)):
            self.assertEqual(entrypoint.main(["zcode", "plan", *options]), 0)
            status.assert_called_once_with(self.home, package_tools)
            status.reset_mock()
            self.assertEqual(entrypoint.main(["zcode", "apply", *options]), 0)
            ensure.assert_called_once_with(self.home, package_tools)
            ensure.reset_mock()
            self.assertEqual(entrypoint.main(["zcode", "verify", *options]), 0)
            status.assert_called_once_with(self.home, package_tools)
            status.reset_mock()
            self.assertEqual(entrypoint.main(["zcode", "enable", "--home", str(self.home)]), 0)
            ensure.assert_called_once_with(self.home, required)
            ensure.reset_mock()
            for action in ("apply", "verify"):
                self.assertEqual(entrypoint.main(["zcode", action, *options, "--todo"]), 0)
            ensure.assert_not_called(); status.assert_not_called()


class CurrentZCodeFallowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mainframe-zcode-fallow-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.path = self.root / "file.ts"
        self.state = self.root / "private-state"
        self.payload = {"hook_event_name": "PostToolUse", "tool_name": "Write",
                        "session_id": "session", "tool_use_id": "operation", "cwd": str(self.root),
                        "tool_input": {"file_path": str(self.path), "content": "const after = 2;\n"},
                        "tool_response": {"filePath": str(self.path), "type": "update", "originalFile": "const before = 1;\n", "content": "const after = 2;\n", "userModified": False}}
        self.path.write_text("const after = 2;\n")
        self.calls = []
        self.detector = SimpleNamespace(analyze=lambda *args, **kwargs: self.analyze(*args, **kwargs))

    def analyze(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return SimpleNamespace(advisory="bounded fallow finding", unavailable=None)

    def invoke(self, payload=None):
        with patch.object(zcode_hook, "_load_detector", return_value=self.detector):
            return zcode_hook.dispatch(FALLOW, self.state, io.BytesIO(json.dumps(payload or self.payload).encode()))

    def test_fallow_discards_finding_when_the_target_changes_during_analysis(self):
        def analyze(*args, **kwargs):
            self.path.write_text("const after = 3;\n")
            return SimpleNamespace(advisory="stale finding", unavailable=None)
        self.detector.analyze = analyze
        self.assertIsNone(self.invoke())
        self.assertEqual(self.path.read_text(), "const after = 3;\n")

    def test_post_transport_combines_and_deduplicates_independent_advice(self):
        messages = {"mainframe-code-quality": "quality", FALLOW: "fallow",
                    "mainframe-commit-checkpoint": "checkpoint"}
        def dispatch(name, state, data):
            return zcode_hook._native_output("PostToolUse", "additionalContext", messages[name])
        original = zcode_hook._dispatch_data
        def nested(name, state, data):
            return original(name, state, data) if name == "mainframe-post-edit" else dispatch(name, state, data)
        with patch.object(zcode_hook, "_dispatch_data", side_effect=nested):
            output = zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(json.dumps(self.payload).encode()))
        self.assertEqual(output["hookSpecificOutput"]["additionalContext"], "quality\n\nfallow\n\ncheckpoint")

    def test_post_transport_claims_each_advice_once_for_same_event(self):
        seen = set()
        quality = SimpleNamespace(record_after=lambda *args, **kwargs: SimpleNamespace(advisory="quality"))
        def observe(scope, cwd, operation, size, **kwargs):
            if operation in seen:
                return None
            seen.add(operation)
            return "checkpoint"
        checkpoint = SimpleNamespace(text_lines=lambda *args: 1, observe=observe)
        detectors = {"mainframe-code-quality": quality, FALLOW: self.detector,
                     "mainframe-commit-checkpoint": checkpoint}
        with patch.object(zcode_hook, "_load_detector", side_effect=detectors.get):
            raw = json.dumps(self.payload).encode()
            first = zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(raw))
            second = zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(raw))
        self.assertEqual(first["hookSpecificOutput"]["additionalContext"],
                         "quality\n\nbounded fallow finding\n\ncheckpoint")
        self.assertIsNone(second)

    def test_post_transport_isolates_failures_and_bounds_serialized_context(self):
        original = zcode_hook._dispatch_data
        def nested(name, state, data):
            if name == "mainframe-post-edit":
                return original(name, state, data)
            if name == "mainframe-code-quality":
                raise RuntimeError("synthetic failure")
            return zcode_hook._native_output("PostToolUse", "additionalContext", "😀" * 6000)
        with patch.object(zcode_hook, "_dispatch_data", side_effect=nested):
            output = zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(json.dumps(self.payload).encode()))
        context = output["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(context), 1600)
        self.assertLessEqual(len(zcode_hook._serialize(output).encode()) + 1, 8192)
        self.assertTrue(context)

    def test_post_transport_preserves_all_long_diagnostic_channels(self):
        outputs = [zcode_hook._native_output("PostToolUse", "additionalContext", label + ":" + "x" * 3000)
                   for label in ("quality", "fallow", "checkpoint")]
        result = zcode_hook._combine_post_edit(outputs)
        context = result["hookSpecificOutput"]["additionalContext"]
        for label in ("quality:", "fallow:", "checkpoint:"):
            self.assertIn(label, context)
        self.assertLessEqual(len(context), 1600)

    def test_post_transport_accepts_large_payload_and_enforces_own_limit(self):
        payload = deepcopy(self.payload)
        payload["tool_response"]["originalFile"] = "x" * (zcode_hook.MAX_INPUT_BYTES + 1)
        calls = []
        with patch.object(zcode_hook, "_quality_dispatch", side_effect=lambda *args: calls.append(1)):
            zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(json.dumps(payload).encode()))
            self.assertEqual(calls, [1])
            raw = b" " * (zcode_hook.MAX_POST_INPUT_BYTES + 1)
            self.assertIsNone(zcode_hook.dispatch("mainframe-post-edit", self.state, io.BytesIO(raw)))
            self.assertEqual(calls, [1])

    def test_fifo_postimage_returns_unavailable_without_waiting(self):
        self.path.unlink()
        os.mkfifo(self.path)
        script = """import json, sys
from installer import zcode_hook
data = json.loads(sys.stdin.read())
try:
    zcode_hook._fallow_diff(data, data['cwd'], data['cwd'], 'Write')
except (ValueError, OSError):
    pass
else:
    raise AssertionError('FIFO must be unavailable')
"""
        subprocess.run([sys.executable, "-c", script], input=json.dumps(self.payload), text=True,
                       cwd=ROOT, check=True, timeout=3)

    def test_large_replace_all_is_rejected_before_materializing(self):
        class Tracked(str):
            def replace(self, *args):
                raise AssertionError("oversized replacement was materialized")
        payload = deepcopy(self.payload)
        payload["tool_name"] = "Edit"
        payload["tool_response"] = {"filePath": str(self.path), "originalFile": Tracked("a" * 800_000),
                                    "oldString": "a", "newString": "x" * 64, "replaceAll": True}
        with self.assertRaises(ValueError):
            zcode_hook._fallow_diff(payload, str(self.root), str(self.root), "Edit")

    def test_exact_write_and_edit_diffs_are_memory_only_and_deduplicated(self):
        result = self.invoke()
        self.assertEqual(result["hookSpecificOutput"]["additionalContext"], "bounded fallow finding")
        args, kwargs = self.calls[0]
        self.assertEqual(args[:2], (str(self.root), [str(self.path)]))
        self.assertIn("-const before = 1;", args[2]); self.assertIn("+const after = 2;", args[2])
        self.assertEqual(kwargs["wholly_owned_paths"], [str(self.path)])
        self.assertIsNone(self.invoke())
        self.assertEqual(len(self.calls), 1)
        edit = deepcopy(self.payload); edit["tool_name"] = "Edit"; edit["tool_use_id"] = "edit"
        edit["tool_input"] = {"file_path": str(self.path), "old_string": "before", "new_string": "after"}
        edit["tool_response"] = {"filePath": str(self.path), "originalFile": "const before = 2;\n", "oldString": "before", "newString": "after", "replaceAll": False, "userModified": False}
        self.assertIsNotNone(self.invoke(edit))
        self.assertEqual(self.calls[-1][1]["wholly_owned_paths"], [])
        create = deepcopy(self.payload)
        create["tool_use_id"] = "create"
        create["tool_response"].update(type="create", originalFile=None)
        self.assertIsNotNone(self.invoke(create))
        self.assertTrue(self.calls[-1][0][2].startswith("--- /dev/null\n+++ b/"))
        for path in self.state.rglob("*"):
            if path.is_file():
                raw = path.read_bytes()
                self.assertNotIn(b"const before", raw); self.assertNotIn(b"const after", raw)

    def test_changed_postimage_or_unattributed_response_returns_bounded_unavailable(self):
        self.path.write_text("concurrent change\n")
        output = self.invoke()
        self.assertIn("unavailable", output["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.calls, [])
        missing = deepcopy(self.payload); missing["tool_use_id"] = "missing"; missing.pop("tool_response")
        self.assertIsNone(self.invoke(missing))
        other = deepcopy(missing); other["session_id"] = "other"
        self.assertIn("unavailable", self.invoke(other)["hookSpecificOutput"]["additionalContext"])
        with patch.object(zcode_hook, "_project_root", return_value=str(self.root / "another-workspace")):
            self.assertIn("unavailable", self.invoke(missing)["hookSpecificOutput"]["additionalContext"])
        self.path.write_text("const after = 2;\n")
        recovered = deepcopy(self.payload); recovered["tool_use_id"] = "recovered"
        self.assertEqual(self.invoke(recovered)["hookSpecificOutput"]["additionalContext"], "bounded fallow finding")

    def test_empty_old_edit_uses_the_exact_new_file_or_blank_replacement(self):
        payload = {**self.payload, "tool_name": "Edit", "tool_input": {
            "file_path": str(self.path), "old_string": "", "new_string": "const after = 2;\n"}}
        for operation, original in (("create", ""), ("blank", " \n\t"), ("unicode", "\u00a0\ufeff\u2028")):
            with self.subTest(operation=operation):
                payload["tool_use_id"] = operation
                payload["tool_response"] = {"filePath": str(self.path), "originalFile": original,
                    "oldString": "", "newString": "const after = 2;\n", "replaceAll": False, "userModified": False}
                output = self.invoke(payload)
                self.assertEqual(output["hookSpecificOutput"]["additionalContext"], "bounded fallow finding")
                self.assertIn("+const after = 2;\n", self.calls[-1][0][2])
                self.assertEqual(self.calls[-1][1]["wholly_owned_paths"], [str(self.path)])
        payload["tool_use_id"] = "nonblank"
        payload["tool_response"]["originalFile"] = "const unrelated = 1;\n"
        self.assertIn("unavailable", self.invoke(payload)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(len(self.calls), 3)

    def test_non_js_failed_or_unidentified_events_are_neutral(self):
        for field in ("userModified", "isError", "is_error", "error"):
            payload = deepcopy(self.payload)
            payload["tool_response"][field] = True
            self.assertIsNone(self.invoke(payload))
        for update in ({"hook_event_name": "PostToolUseFailure"}, {"tool_name": "Bash"}, {"session_id": ""}):
            payload = {**self.payload, **update}
            self.assertIsNone(self.invoke(payload))
        payload = deepcopy(self.payload); payload["tool_input"]["file_path"] = str(self.root / "readme.md")
        self.assertIsNone(self.invoke(payload))
        self.assertEqual(self.calls, [])

    def test_deletion_uses_native_line_break_rule_and_path_conflicts_are_unavailable(self):
        payload = deepcopy(self.payload); payload["tool_name"] = "Edit"
        payload["tool_response"] = {"filePath": str(self.path), "originalFile": "remove\nkeep\n", "oldString": "remove", "newString": "", "replaceAll": False, "userModified": False}
        self.path.write_text("keep\n")
        self.assertIsNotNone(self.invoke(payload))
        self.assertIn("-remove\n", self.calls[-1][0][2])
        payload["tool_use_id"] = "conflict"; payload["tool_response"]["filePath"] = str(self.root / "other.ts")
        self.assertIn("unavailable", self.invoke(payload)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(len(self.calls), 1)


class CurrentZCodeBundleTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to run the source probe")
    def test_probe_rejects_unknown_build_and_changed_bytes_before_extraction(self):
        probe = Path(__file__).with_name("probes") / "zcode_current_contract.cjs"
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "zcode.cjs"
            bundle.write_text("throw new Error('fixture must never run');")
            for build, message in (("4.0.0.10871", "Unreviewed ZCode build"),
                                   ("4.1.2.11126", "Unreviewed ZCode build"),
                                   ("4.10.0.1", "Unreviewed ZCode build"),
                                   (ZCODE_400, "Different bundle for ZCode"),
                                   (ZCODE_412, "Different bundle for ZCode"),
                                   ("4.2.0.11320", "Different bundle for ZCode"),
                                   (CURRENT, "Different bundle for ZCode"),
                                   ("3.18.2.10443", "Different bundle for ZCode")):
                with self.subTest(build=build):
                    result = subprocess.run(["node", str(probe), str(bundle), build],
                                            capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{message} {build}", result.stderr)

    def test_installed_public_contract_with_pure_extracted_functions(self):
        contents = Path("/Applications/ZCode.app/Contents")
        bundle = contents / "Resources/glm/zcode.cjs"
        node = shutil.which("node")
        if not bundle.is_file() or not node:
            self.skipTest("Current macOS ZCode bundle and Node are needed for this source-only probe")
        with (contents / "Info.plist").open("rb") as plist:
            build = plistlib.load(plist)["CFBundleVersion"]
        if ZCODE.needs_review(build):
            self.skipTest(f"ZCode {build} meets the delivery minimum but has no pinned source probe")
        probe = Path(__file__).with_name("probes") / "zcode_current_contract.cjs"
        result = subprocess.run([node, str(probe), str(bundle), build],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        contract = ("hook transport, lifecycle, discovery, roles and child boundary"
                    if build in {"4.2.0.11320", CURRENT} else "hook, exact edit response, Stop cap, selection and child-boundary")
        self.assertIn(f"ZCode {build} source-only {contract} probes passed.", result.stdout.splitlines())

    @unittest.skipUnless(shutil.which("node"), "Node is needed to run the source probe")
    def test_goal_skill_probe_rejects_unknown_build_and_wrong_runtime(self):
        probe = Path(__file__).with_name("probes") / "zcode_412_goal_skill.cjs"
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "glm/zcode.cjs"
            bundle.parent.mkdir()
            bundle.write_text("throw new Error('fixture must never run');")
            for build, message in (("4.1.2.11126", "Unreviewed goal and skill contract"),
                                   (ZCODE_412, "Different ZCode 4.1.2.11125 runtime")):
                with self.subTest(build=build):
                    result = subprocess.run(["node", str(probe), directory, build],
                                            capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)

    def test_installed_412_goal_and_skill_source_contract(self):
        contents = Path("/Applications/ZCode.app/Contents")
        resources = contents / "Resources"
        node = shutil.which("node")
        if not (resources / "glm/zcode.cjs").is_file() or not node:
            self.skipTest("Current macOS ZCode bundle and Node are needed for this source-only probe")
        with (contents / "Info.plist").open("rb") as plist:
            build = plistlib.load(plist)["CFBundleVersion"]
        if build != ZCODE_412:
            self.skipTest(f"The separate goal and skill probe applies to ZCode {ZCODE_412}")
        probe = Path(__file__).with_name("probes") / "zcode_412_goal_skill.cjs"
        result = subprocess.run([node, str(probe), str(resources), build],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         f"ZCode {build} source-only goal pause, verification, resume and Markdown skill checks passed.")


if __name__ == "__main__":
    unittest.main()
