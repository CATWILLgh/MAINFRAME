import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer.zcode import (ZCode, HOOK_NAMES, SHELL_HOOK_NAMES,
    _is_validated_hook_config_update, _legacy_hook_registration,
    role_body, command_body)
from installer.core import Change, Conflict, transact, restore
from installer.runtime import CODE_QUALITY_TOOLS, OPENSPEC_VERSION, WEB_COMPILER_VERSION, runtime_bin, TOOL_SPECS

ROOT = Path(__file__).resolve().parents[1]


class ZCodeInstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mainframe-zcode-install-test-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name).resolve()
        self.source = base / "source"
        self.source.mkdir()
        for name in ('LICENSES', 'instructions', 'skills', 'agents', 'commands', 'hooks', 'plugins', 'installer'):
            shutil.copytree(ROOT / name, self.source / name, ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('ADAPTATION.example.json', '.gitignore', 'install.py'):
            shutil.copyfile(ROOT / name, self.source / name)
        credentials = self.source / 'shared/credentials'
        credentials.mkdir(parents=True)
        for name in ('mainframe-secret', 'credentials-index.template.md'):
            shutil.copyfile(ROOT / 'shared/credentials' / name, credentials / name)
        self.home = base / "home with 'quotes'"
        self.home.mkdir()
        self.adapter = ZCode(self.source, self.home, version='3.11.2.6792')
        self.addCleanup(self.adapter.clean_event_state)

    def apply(self, reviewed=False):
        changes, report = self.adapter.plan(reviewed)
        self.assertIsNone(report['instruction_review'])
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.adapter.clean_directories(self.adapter.receipt())
        return report

    def entrypoint_environment(self):
        # These tests cover delivery routing with local version probes.
        tools = self.home / 'version-fixtures'
        tools.mkdir(exist_ok=True)
        for name in CODE_QUALITY_TOOLS:
            tool = tools / name
            tool.write_text('#!/bin/sh\nprintf "%s\\n" "' + name + ' ' + TOOL_SPECS[name][2] + '"\n')
            tool.chmod(0o755)
        # Match the pinned web runtime's presence/version boundary; no analyzer is run.
        (tools / 'legacy-scan.mjs').write_text('export const synthetic = true;\n')
        compiler = tools / 'node_modules/svelte/compiler/index.js'
        compiler.parent.mkdir(parents=True, exist_ok=True)
        compiler.write_text('exports.parse = () => ({});\n')
        (compiler.parent.parent / 'package.json').write_text(json.dumps({'version': WEB_COMPILER_VERSION}))
        npm = tools / 'npm'
        npm.write_text('#!/bin/sh\nexit 91\n')
        npm.chmod(0o755)
        openspec = tools / 'openspec'
        openspec.write_text(f"#!/bin/sh\nprintf '%s\\n' '{OPENSPEC_VERSION}'\n")
        openspec.chmod(0o755)
        return {**os.environ, 'PATH': str(tools) + os.pathsep + os.environ.get('PATH', '')}

    def test_source_relocation_preserves_existing_credential_index(self):
        changes, _ = self.adapter.plan(instructions_reviewed=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        index = self.adapter.index
        index.write_text("# Credentials index\n\nSynthetic retained metadata\n")
        relocated = self.source.with_name("relocated-source")
        shutil.copytree(self.source, relocated)
        adapter = ZCode(relocated, self.home, version="3.11.2.6792")
        changes, _ = adapter.plan(instructions_reviewed=True)
        self.assertEqual(adapter.index, index)
        self.assertFalse(any(c.path == index for c in changes))
        transact(changes, adapter.journal, adapter.allowed)
        self.assertEqual(index.read_text(), "# Credentials index\n\nSynthetic retained metadata\n")
        repeated = ZCode(relocated, self.home, version="3.11.2.6792")
        self.assertEqual(repeated.index, index)
        self.assertEqual(repeated.plan()[1]["changes"], [])

    def test_explicit_rebind_recovers_missing_index_without_touching_catalog_or_other_content(self):
        self.apply()
        old = self.adapter.index
        relocated = self.source.with_name("relocated")
        shutil.copytree(self.source, relocated)
        moved = ZCode(relocated, self.home, version="3.11.2.6792")
        changes, _ = moved.plan(instructions_reviewed=True)
        transact(changes, moved.journal, moved.allowed)
        target = relocated / "shared/credentials/credentials-index.md"
        target.write_text("# Existing local catalog\n")
        command = [sys.executable, "-B", "install.py", "zcode"]
        options = ["--surface", "desktop", "--runtime-version", "3.11.2.6792",
                   "--home", str(self.home), "--rebind-credential-index", "--details"]

        def invoke(action):
            return subprocess.run(command + [action] + options, cwd=relocated,
                                  text=True, capture_output=True, timeout=15)

        self.assertIn("still exists", invoke("apply").stderr)
        old.unlink()
        before = moved.receipt_path.read_bytes()
        skill = moved.skills / "mainframe-secrets/SKILL.md"
        prior = skill.read_bytes()
        skill.write_bytes(prior + b"\nuser edit\n")
        self.assertIn("edited", invoke("apply").stderr)
        self.assertEqual(moved.receipt_path.read_bytes(), before)
        skill.write_bytes(prior)
        target.unlink()
        self.assertIn("existing catalog", invoke("apply").stderr)
        target.write_text("# Existing local catalog\n")
        result = invoke("plan")
        self.assertEqual(result.returncode, 0, result.stderr)
        options[3] = "4.10.0.1"
        self.assertIn("compatibility_warning", json.loads(invoke("plan").stdout))
        options[3] = moved.version
        paths = {Path(c["path"]) for c in json.loads(result.stdout)["changes"]}
        self.assertTrue({skill, moved.receipt_path} <= paths <= {skill, moved.receipt_path, moved.state_path})
        self.assertEqual(moved.receipt_path.read_bytes(), before)
        from installer import core
        from installer.zcode_catalog import plan_catalog_rebind
        atomic_write = core.atomic_write
        def interrupt_after_skill(path, *args):
            if path == moved.receipt_path:
                raise KeyboardInterrupt
            return atomic_write(path, *args)
        changes, _ = plan_catalog_rebind(moved)
        with patch.object(core, "atomic_write", side_effect=interrupt_after_skill), self.assertRaises(KeyboardInterrupt):
            transact(changes, moved.journal, moved.allowed)
        recovered = subprocess.run(command + ["recover", "--home", str(self.home)], cwd=relocated,
                                   text=True, capture_output=True, timeout=15)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(skill.read_bytes(), prior)
        result = invoke("apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(skill.read_bytes(), prior.replace(str(old).encode(), str(target).encode()))
        self.assertEqual(target.read_text(), "# Existing local catalog\n")
        self.assertFalse(old.exists())
        adapter = ZCode(relocated, self.home, version="3.11.2.6792")
        self.assertEqual(adapter.index, target)
        self.assertFalse(adapter.receipt()["files"][str(target)]["owned"])
        self.assertNotIn(str(old), adapter.receipt()["files"])
        self.assertTrue(json.loads(invoke("verify").stdout)["scoped_update_matches"])
        self.assertEqual(json.loads(invoke("apply").stdout)["changes"], [])

    def test_uninstall_preserves_shared_helper_updated_by_another_consumer(self):
        self.apply()
        helper = self.home / ".local/bin/mainframe-secret"
        self.assertTrue(self.adapter.receipt()["files"][str(helper)]["owned"])
        updated = helper.read_bytes() + b"\n# Updated by another consumer.\n"
        helper.write_bytes(updated)

        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)

        self.assertFalse(self.adapter.receipt_path.exists())
        self.assertEqual(helper.read_bytes(), updated)
        self.assertEqual(helper.stat().st_mode & 0o777, 0o755)

    def test_delivery_reuses_a_compatible_helper_from_another_revision(self):
        helper = self.home / ".local/bin/mainframe-secret"
        helper.parent.mkdir(parents=True)
        canonical = self.source / "shared/credentials/mainframe-secret"
        existing = canonical.read_bytes() + b"\n# Compatible helper from a different revision.\n"
        helper.write_bytes(existing)
        helper.chmod(0o755)

        self.apply()

        self.assertNotIn(str(helper), self.adapter.receipt()["files"])
        self.assertEqual(helper.read_bytes(), existing)
        self.assertEqual(self.adapter.plan()[1]["changes"], [])

    def test_fresh_delivery_converges_without_native_calls(self):
        _, report = self.adapter.plan()
        self.assertTrue(report['changes'])
        self.assertFalse(self.adapter.zcode.exists())
        self.apply()
        _, second = self.adapter.plan()
        self.assertEqual(second['changes'], [])
        state = json.loads(self.adapter.state_path.read_text())
        reminder = state["components"]["hooks"]["mainframe-skill-reminder"]
        self.assertEqual(reminder["delivery"], "unsupported")
        self.assertNotIn("verification", reminder)
        self.assertIn("effective skill policy", reminder["reason"])
        self.assertFalse((self.adapter.hooks / "detectors" / "mainframe-skill-reminder.py").exists())
        self.assertFalse(any(record["component"] == "hooks.mainframe-skill-reminder"
                             for record in self.adapter.receipt()["files"].values()))
        self.assertNotIn("mainframe-skill-reminder", self.adapter.config.read_text())
        init_command = (self.adapter.commands / "mainframe-tickets-init.md").read_text()
        self.assertIn("<!-- MAINFRAME ticket rules: begin -->", init_command)
        self.assertIn("<!-- MAINFRAME ticket entry: end -->", init_command)
        self.assertIn("execution: user-approved", init_command)
        self.assertFalse((self.home / "docs/tickets").exists())

        testing_source = ROOT / "skills/mainframe-testing"
        testing_delivered = (self.adapter.skills) / "mainframe-testing"
        for source in testing_source.rglob("*.md"):
            with self.subTest(testing_resource=str(source.relative_to(testing_source))):
                self.assertEqual(
                    (testing_delivered / source.relative_to(testing_source)).read_bytes(),
                    source.read_bytes(),
                )

        self.assertEqual(state['components']['commands']['mainframe-project-skill']['delivery'], 'installed')
        self.assertEqual(state['components']['commands']['mainframe-project-skill']['verification'], 'pending')
        self.assertEqual(state['components']['hooks']['mainframe-code-quality']['delivery'], 'unsupported')
        self.assertNotIn('status', state['components']['commands']['mainframe-project-skill'])
        self.assertFalse((self.adapter.commands / 'mainframe-init.md').read_text().find('MAINFRAME OPTIONAL BLOCK') >= 0)
        self.assertIn('disallowedTools:', (self.adapter.agents / 'mainframe-researcher.md').read_text())
        automation_skill = self.adapter.skills / 'mainframe-tickets-find/SKILL.md'
        self.assertTrue(automation_skill.is_file())
        self.assertIn('explicitly request /mainframe-tickets-find', automation_skill.read_text())
        self.assertFalse((self.adapter.skills / 'mainframe-tickets-implement').exists())
        self.assertFalse((self.home / '.agents').exists())
        self.assertEqual(
            self.adapter.plan()[1]['next_actions'],
            ['In ZCode Settings, refresh Skills once, then open a new Desktop session to load the delivered registrations.'],
        )

    def test_native_role_settings_and_command_newline_normalization_are_preserved(self):
        self.apply()
        name = 'mainframe-typescript-backend-engineer'
        role = self.adapter.agents / (name + '.md')
        source = (self.source / 'agents' / (name + '.md')).read_text()
        settings = {
            'color': 'yellow',
            'model': 'account:fixture-provider/Example-Model',
            'thoughtLevel': 'low',
            'injectAgentsMd': False,
        }
        skills = json.loads((self.source / 'ADAPTATION.example.json').read_text())['components']['skills']
        role.write_bytes(role_body(source, name, skills, settings))
        (self.source / 'agents' / (name + '.md')).write_text(source + '\nUpdated canonical method boundary.\n')
        command = self.adapter.commands / 'mainframe-tickets-find.md'
        command.write_bytes(command.read_bytes().rstrip(b'\n'))

        self.apply()
        body = role.read_text()
        self.assertIn('model: "account:fixture-provider/Example-Model"', body)
        self.assertIn('thoughtLevel: low', body)
        self.assertIn('Updated canonical method boundary.', body)
        self.assertIn('injectAgentsMd: false', body)
        self.assertFalse(command.read_bytes().endswith(b'\n'))
        self.assertEqual(self.adapter.plan()[1]['changes'], [])

        role.write_text(body + '\nChanged role body.\n')
        with self.assertRaisesRegex(Conflict, 'was edited'):
            self.adapter.plan()

    def test_shell_guards_and_quality_lifecycle_are_registered_with_explicit_limits(self):
        report = self.apply()
        cfg = json.loads(self.adapter.config.read_text())
        events = cfg['hooks']['events']
        self.assertEqual(set(events), {
            'PreToolUse', 'PostToolUse', 'PostToolUseFailure', 'Stop', 'SessionStart'
        })
        self.assertEqual(len(events['PreToolUse'][0]['hooks']), 1)
        self.assertEqual(events['PreToolUse'][0]['hooks'][0]['args'][-2], 'mainframe-before-shell')
        self.assertEqual(sum(group.get('matcher') == 'Bash' for group in events['PreToolUse']), 1)
        self.assertEqual(events['PreToolUse'][0]['hooks'][0]['args'][-3], str(runtime_bin(self.home)))
        self.assertEqual(events['PreToolUse'][1]['matcher'], 'Write|Edit')
        self.assertEqual(events['PreToolUse'][1]['hooks'][0]['args'][-2], 'mainframe-code-quality')
        self.assertEqual(events['PostToolUse'][0]['matcher'], 'Write|Edit')
        self.assertEqual(events['PostToolUse'][0]['hooks'][0]['args'][-2], 'mainframe-post-edit')
        self.assertEqual(events['PostToolUse'][0]['hooks'][0]['args'][-3], str(runtime_bin(self.home)))
        self.assertEqual(events['PostToolUseFailure'][0]['matcher'], 'Write|Edit')
        self.assertEqual(events['PostToolUseFailure'][0]['hooks'][0]['args'][-2], 'mainframe-code-quality')
        self.assertNotIn('matcher', events['Stop'][0])
        self.assertEqual(events['Stop'][0]['hooks'][0]['args'][-2], 'mainframe-code-quality')
        start = events['SessionStart'][0]
        self.assertEqual(start['matcher'], 'startup|clear|resume|fork')
        self.assertEqual(start['hooks'][0]['args'][-2], 'mainframe-destructive-operations')
        self.assertIn('subagent', report['hook_scope'])
        state = json.loads(self.adapter.state_path.read_text())
        self.assertEqual(state['components']['hooks']['mainframe-commit-secrets']['delivery'], 'installed')
        self.assertEqual(state['components']['hooks']['mainframe-destructive-operations']['delivery'], 'installed')
        for name in ('mainframe-code-quality', 'mainframe-fallow-quality'):
            row = state['components']['hooks'][name]
            self.assertEqual(row['delivery'], 'unsupported')
            self.assertIn('Stop', row['reason'])
            self.assertNotIn('verification', row)

    def test_bounded_update_accepts_only_the_exact_runtime_path_upgrade(self):
        self.apply()
        after = json.loads(self.adapter.config.read_text())
        before = json.loads(self.adapter.config.read_text())
        for groups in before['hooks']['events'].values():
            for group in groups:
                for index, callback in enumerate(group['hooks']):
                    name = callback['args'][-2]
                    group['hooks'][index] = _legacy_hook_registration(
                        self.adapter.hooks, name, self.adapter.event_state,
                        callback['timeoutMs'],
                    )
        self.assertTrue(_is_validated_hook_config_update(
            (json.dumps(before) + '\n').encode(),
            (json.dumps(after) + '\n').encode(),
            self.adapter.hooks, self.adapter.event_state, runtime_bin(self.home),
        ))
        after['unrelated'] = True
        self.assertFalse(_is_validated_hook_config_update(
            (json.dumps(before) + '\n').encode(),
            (json.dumps(after) + '\n').encode(),
            self.adapter.hooks, self.adapter.event_state, runtime_bin(self.home),
        ))

    def test_native_evidence_survives_non_rendering_adapter_change_and_clears_reload_handoff(self):
        self.apply()
        state = json.loads(self.adapter.state_path.read_text())
        for name in SHELL_HOOK_NAMES:
            state['components']['hooks'][name]['verification'] = 'passed'
        self.adapter.state_path.write_text(json.dumps(state))
        receipt = json.loads(self.adapter.receipt_path.read_text())
        receipt['fingerprint'] = 'historical-adapter-fingerprint'
        self.adapter.receipt_path.write_text(json.dumps(receipt))

        changes, report = self.adapter.plan()
        self.assertNotIn(
            'Open a new ZCode Desktop session to load the delivered registrations.',
            report['next_actions'],
        )
        self.assertEqual(report['planned_verification']['passed'], len(SHELL_HOOK_NAMES))
        resulting_state = next(
            change.after for change in changes if change.path == self.adapter.state_path
        )
        reconciled = json.loads(resulting_state)
        self.assertTrue(all(
            reconciled['components']['hooks'][name]['verification'] == 'passed'
            for name in SHELL_HOOK_NAMES
        ))

    def test_entrypoint_hook_selection_reflects_shared_shell_support(self):
        self.apply()
        result = subprocess.run([
            sys.executable, '-B', str(self.source / 'install.py'), 'zcode', 'enable',
            '--home', str(self.home), '--hook', 'mainframe-commit-secrets',
        ], cwd=self.source, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['hooks'], ['mainframe-commit-secrets'])
        result = subprocess.run([
            sys.executable, '-B', str(self.source / 'install.py'), 'codex', 'enable',
            '--home', str(self.home), '--hook', 'mainframe-commit-secrets',
        ], cwd=self.source, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        # Codex now recognizes the safe context-free subset of this identity;
        # this separate fixture home simply has no Codex installation to control.
        self.assertIn('No installer-owned hooks', result.stderr)

    def test_instruction_review_and_unrelated_config_preservation(self):
        self.adapter.zcode.mkdir()
        instruction = self.adapter.zcode / 'AGENTS.md'
        instruction.write_text('User instruction.\n')
        self.adapter.config.parent.mkdir()
        before = {'plugins': {'sample': True}, 'hooks': {'enabled': False, 'events': {'Stop': [{'hooks': [{'type': 'process', 'command': 'true'}]}]}}}
        self.adapter.config.write_text(json.dumps(before))
        _, report = self.adapter.plan()
        self.assertIsNotNone(report['instruction_review'])
        self.assertEqual(instruction.read_text(), 'User instruction.\n')
        self.apply(reviewed=True)
        cfg = json.loads(self.adapter.config.read_text())
        self.assertEqual(cfg['plugins'], before['plugins'])
        report = self.adapter.plan()[1]
        self.assertFalse(report['hooks_globally_enabled'])
        self.assertTrue(any('deliberately disabled' in action for action in report['next_actions']))
        self.assertFalse(cfg['hooks']['enabled'])
        self.assertEqual(cfg['hooks']['events']['Stop'][0], before['hooks']['events']['Stop'][0])
        self.assertEqual(len(cfg['hooks']['events']['Stop']), 2)
        self.assertTrue(instruction.read_text().startswith('User instruction.\n'))
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(instruction.read_text(), 'User instruction.\n')
        self.assertEqual(json.loads(self.adapter.config.read_text()), before)

    def test_update_and_user_edits_are_preserved(self):
        self.apply()
        body = self.source / 'skills/mainframe-research/SKILL.md'
        body.write_text(body.read_text() + '\nUpdated canonical guidance.\n')
        self.apply()
        target = self.adapter.skills / 'mainframe-research/SKILL.md'
        self.assertTrue(target.read_text().endswith('Updated canonical guidance.\n'))
        target.write_text(target.read_text() + '\nUser change.\n')
        receipt = self.adapter.receipt_path.read_bytes()
        with self.assertRaisesRegex(Conflict, 'was edited'):
            self.apply()
        self.assertEqual(self.adapter.receipt_path.read_bytes(), receipt)

    def test_shared_command_override_is_scoped_and_restored(self):
        shared = self.home / '.agents/skills/mainframe-project-skill/SKILL.md'
        shared.parent.mkdir(parents=True)
        shared.write_text('Foreign Codex command; do not edit.')
        self.adapter.config.parent.mkdir(parents=True)
        self.adapter.config.write_text(json.dumps({'skills': {'unrelated': {'enable': False}}}))
        self.apply()
        cfg = json.loads(self.adapter.config.read_text())
        self.assertEqual(cfg['skills'][str(shared)], {'enable': False})
        self.assertEqual(shared.read_text(), 'Foreign Codex command; do not edit.')
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(json.loads(self.adapter.config.read_text()), {'skills': {'unrelated': {'enable': False}}})

    def test_disable_enable_and_cached_callback_after_uninstall(self):
        self.apply()
        cfg = json.loads(self.adapter.config.read_text())
        callback = cfg['hooks']['events']['PreToolUse'][0]['hooks'][0]
        payload = json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'mainframe-secret get TEST_FIXTURE'}, 'session_id': 'fixture', 'tool_use_id': 'fixture1'})
        def invoke():
            return subprocess.run([callback['command'], *callback['args']], input=payload, text=True, capture_output=True, timeout=5)
        self.assertIn('deny', invoke().stdout)
        state = json.loads(self.adapter.state_path.read_text())
        state['components']['hooks']['mainframe-secret-access']['verification'] = 'passed'
        state['components']['skills']['mainframe-research']['verification'] = 'passed'
        self.adapter.state_path.write_text(json.dumps(state))
        transact(self.adapter.control(False), self.adapter.journal, self.adapter.allowed)
        self.assertEqual(invoke().stdout, '')
        state = json.loads(self.adapter.state_path.read_text())
        self.assertEqual(state['components']['hooks']['mainframe-secret-access']['delivery'], 'installed')
        self.assertEqual(state['components']['hooks']['mainframe-secret-access']['verification'], 'pending')
        self.assertEqual(state['components']['skills']['mainframe-research']['verification'], 'passed')
        self.assertEqual(self.adapter.plan()[1]['changes'], [])
        transact(self.adapter.control(True), self.adapter.journal, self.adapter.allowed)
        self.assertIn('deny', invoke().stdout)
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        result = invoke()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_interrupted_write_rolls_back_and_foreign_file_survives(self):
        foreign = self.adapter.skills / 'mainframe-research/SKILL.md'
        foreign.parent.mkdir(parents=True)
        foreign.write_bytes((self.source / 'skills/mainframe-research/SKILL.md').read_bytes())
        before = foreign.read_bytes()
        changes, _ = self.adapter.plan()
        from installer import core
        real = core.atomic_write
        writes = 0
        def fail_once(path, data, mode=0o600):
            nonlocal writes
            writes += 1
            if writes == 4: raise OSError('fixture interrupted write')
            return real(path, data, mode)
        with patch.object(core, 'atomic_write', side_effect=fail_once):
            with self.assertRaisesRegex(OSError, 'fixture interrupted'):
                transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(foreign.read_bytes(), before)
        self.assertFalse(self.adapter.receipt_path.exists())
        self.assertFalse(self.adapter.journal.exists())
        self.apply()
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(foreign.read_bytes(), before)

    def test_adopt_recognized_manual_components_and_reject_changed_copy(self):
        source = json.loads((self.source / 'ADAPTATION.example.json').read_text())
        artifacts = self.adapter.artifacts(source)
        for path, (data, mode, component, retain) in artifacts.items():
            if component.startswith(('skills.', 'agents.', 'commands.')):
                path.parent.mkdir(parents=True, exist_ok=True)
                if path == self.adapter.commands / 'mainframe-init.md':
                    data = command_body((self.source / 'commands/mainframe-init.md').read_text(), legacy=True)
                path.write_bytes(data);path.chmod(mode)
        (self.adapter.zcode / 'AGENTS.md').write_bytes((self.source / 'instructions/global.md').read_bytes())
        self.adapter.state_path.write_text(json.dumps({'target': {'product_id': 'zcode'}}))
        self.adapter.adopt_existing = True
        self.apply()
        self.assertTrue(self.adapter.receipt()['adopted_legacy'])
        self.assertNotIn('MAINFRAME OPTIONAL BLOCK', (self.adapter.commands / 'mainframe-init.md').read_text())
        self.assertEqual(self.adapter.plan()[1]['changes'], [])

    def test_legacy_hook_adoption_keeps_cached_entrypoint_inert(self):
        from installer import zcode
        self.adapter.version = zcode.CURRENT_DESKTOP_RUNTIME
        legacy = self.adapter.legacy
        (legacy / 'detectors').mkdir(parents=True)
        bridge = legacy / 'zcode_hook.py'
        bridge.write_text("import pathlib,sys\nif not (pathlib.Path(__file__).parent / ('.disabled-' + sys.argv[1])).exists(): print('legacy active')\n")
        for name in zcode.LEGACY_HOOKS:
            shutil.copyfile(self.source / 'hooks' / (name + '.py'), legacy / 'detectors' / (name + '.py'))
        callback = {'type': 'process', 'command': '/usr/local/bin/python3', 'args': [str(bridge), 'mainframe-secret-access'], 'enabled': True, 'timeoutMs': 10000}
        second = {**callback, 'args': [str(bridge), 'mainframe-rg-short-replace']}
        cfg = {'plugins': {'unrelated': True}, 'hooks': {'enabled': True, 'events': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [callback, second]}]}}}
        self.adapter.config.parent.mkdir(parents=True)
        self.adapter.config.write_text(json.dumps(cfg))
        self.adapter.state_path.write_text(json.dumps({'target': {'product_id': 'zcode'}}))
        with self.assertRaisesRegex(Conflict, 'adoption'):
            self.adapter.plan()
        self.adapter.adopt_existing = True
        with patch.object(zcode, 'LEGACY_BRIDGE_SHA256', zcode.digest(bridge.read_bytes())):
            self.apply()
        result = subprocess.run([sys.executable, str(bridge), 'mainframe-secret-access'], capture_output=True, text=True)
        self.assertEqual(result.stdout, '')
        self.assertTrue(bridge.exists())
        self.assertEqual(self.adapter.plan()[1]['changes'], [])
        (legacy / '.disabled-mainframe-secret-access').unlink()
        self.apply()
        result = subprocess.run([sys.executable, str(bridge), 'mainframe-secret-access'], capture_output=True, text=True)
        self.assertEqual(result.stdout, '')
        self.apply()
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertTrue(bridge.exists())
        self.assertTrue((legacy / '.disabled-mainframe-secret-access').exists())
        self.assertEqual(json.loads(self.adapter.config.read_text())['plugins'], {'unrelated': True})

    def test_adoption_rejects_changed_manual_component_before_writes(self):
        self.adapter.state_path.write_text(json.dumps({'target': {'product_id': 'zcode'}}))
        p = self.adapter.commands / 'mainframe-project-skill.md'
        p.parent.mkdir(parents=True)
        p.write_text('User replacement; must survive.')
        self.adapter.adopt_existing = True
        with self.assertRaisesRegex(Conflict, 'differs from the known adaptation'):
            self.adapter.plan()
        self.assertEqual(p.read_text(), 'User replacement; must survive.')
        self.assertFalse(self.adapter.receipt_path.exists())

    def test_edited_owned_disable_marker_is_not_removed(self):
        self.apply()
        transact(self.adapter.control(False), self.adapter.journal, self.adapter.allowed)
        marker = self.adapter.hooks / '.disabled-mainframe-secret-access'
        marker.write_text('User annotation; preserve it.')
        with self.assertRaisesRegex(Conflict, 'was edited'):
            self.adapter.control(True)
        with self.assertRaisesRegex(Conflict, 'was edited'):
            self.adapter.plan(remove=True)
        self.assertEqual(marker.read_text(), 'User annotation; preserve it.')
        marker.write_bytes(b'')

    def test_update_preserves_disabled_state_across_hook_prefix_migration(self):
        self.apply()
        transact(
            self.adapter.control(False, 'mainframe-secret-access'),
            self.adapter.journal,
            self.adapter.allowed,
        )
        current = self.adapter.hooks / '.disabled-mainframe-secret-access'
        legacy = self.adapter.hooks / '.disabled-secret-access'
        current.rename(legacy)
        receipt = json.loads(self.adapter.receipt_path.read_text())
        receipt['disabled_markers'] = {'secret-access': True}
        self.adapter.receipt_path.write_text(json.dumps(receipt))

        self.apply()
        self.assertFalse(legacy.exists())
        self.assertTrue(current.exists())
        self.assertEqual(
            self.adapter.receipt()['disabled_markers'],
            {'mainframe-secret-access': True},
        )

    def test_cleanup_refuses_nonprivate_state_directory(self):
        p = self.adapter.event_state
        p.mkdir(mode=0o755)
        (p / 'events.sqlite3').write_text('foreign state')
        try:
            with self.assertRaisesRegex(Conflict, 'not a private directory'):
                self.adapter.clean_event_state()
            self.assertEqual((p / 'events.sqlite3').read_text(), 'foreign state')
        finally:
            (p / 'events.sqlite3').unlink();p.rmdir()

    def test_duplicate_owned_registration_is_not_silently_claimed(self):
        self.apply()
        cfg = json.loads(self.adapter.config.read_text())
        group = cfg['hooks']['events']['PreToolUse'][0]
        cfg['hooks']['events']['PreToolUse'].append(group)
        self.adapter.config.write_text(json.dumps(cfg))
        with self.assertRaisesRegex(Conflict, 'duplicated'):
            self.adapter.plan()

    def test_split_foreign_registration_is_not_duplicated(self):
        from installer.zcode import hook_registration
        callback = hook_registration(self.adapter.hooks, HOOK_NAMES[0], self.adapter.event_state)
        self.adapter.config.parent.mkdir(parents=True)
        cfg = {'hooks': {'events': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [callback]}]}}}
        self.adapter.config.write_text(json.dumps(cfg))
        with self.assertRaisesRegex(Conflict, 'split or duplicated'):
            self.adapter.plan()
        self.assertEqual(json.loads(self.adapter.config.read_text()), cfg)

    def test_owned_shared_helper_updates_but_survives_removal(self):
        self.apply()
        source = self.source / 'shared/credentials/mainframe-secret'
        source.write_bytes(source.read_bytes() + b'\n# Canonical fixture update\n')
        self.apply()
        helper = self.home / '.local/bin/mainframe-secret'
        self.assertEqual(helper.read_bytes(), source.read_bytes())
        changes, _ = self.adapter.plan(remove=True)
        transact(changes, self.adapter.journal, self.adapter.allowed)
        self.assertEqual(helper.read_bytes(), source.read_bytes())

    def test_entrypoint_delivery_stops_after_file_verification(self):
        reports = []
        for action in ('plan', 'apply', 'verify'):
            result = subprocess.run([
                sys.executable, '-B', str(self.source / 'install.py'), 'zcode', action,
                '--surface', 'desktop', '--home', str(self.home), '--runtime-version', '3.11.2.6792',
            ], cwd=self.source, env=self.entrypoint_environment(), capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            reports.append(json.loads(result.stdout))
        self.assertTrue(reports[1]['applied'])
        self.assertTrue(reports[2]['structure_matches'])
        self.assertEqual(reports[2]['file_change_count'], 0)
        manifest = json.loads((self.source / 'ADAPTATION.example.json').read_text())
        component_count = sum(len(group) for group in manifest['components'].values())
        expected_delivery = {'pending': 2, 'unsupported': 7}
        expected_delivery['installed'] = component_count - sum(expected_delivery.values())
        self.assertEqual(reports[2]['planned_delivery'], expected_delivery)
        self.assertEqual(reports[2]['planned_verification'], {
            'passed': 0, 'pending': component_count - expected_delivery['unsupported'],
        })
        self.assertEqual(len(reports[2]['next_actions']), 1)
        state = json.loads(self.adapter.state_path.read_text())
        self.assertEqual(state['components']['hooks']['mainframe-dev-servers']['delivery'], 'pending')
        self.assertFalse(any(row.get('verification') == 'passed' for group in state['components'].values() for row in group.values()))

    def test_current_build_allows_only_bounded_existing_skill_updates(self):
        self.apply()
        skill_source = self.source / 'skills/mainframe-research/SKILL.md'
        skill_source.write_bytes(skill_source.read_bytes() + b'\nFixture content update.\n')
        options = ['--surface', 'desktop', '--home', str(self.home), '--runtime-version', '3.14.3.7762']
        result = subprocess.run([
            sys.executable, '-B', str(self.source / 'install.py'), 'zcode', 'apply', *options,
        ], cwd=self.source, env=self.entrypoint_environment(), capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('bounded update', json.loads(result.stdout)['delivery_mode'])

        role_source = self.source / 'agents/mainframe-researcher.md'
        role_source.write_bytes(role_source.read_bytes() + b'\nFixture role change.\n')
        result = subprocess.run([
            sys.executable, '-B', str(self.source / 'install.py'), 'zcode', 'plan', *options,
        ], cwd=self.source, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertIn('cannot change native packaging', result.stderr)

    def test_unknown_build_is_rejected_before_plan_or_writes(self):
        other_home = self.home.parent / 'unknown-build-home'
        other_home.mkdir()
        result = subprocess.run([
            sys.executable, '-B', str(self.source / 'install.py'), 'zcode', 'plan',
            '--surface', 'desktop', '--home', str(other_home), '--runtime-version', '9.9.9',
        ], cwd=self.source, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertIn('Revalidate the maintained ZCode mapping', result.stderr)
        self.assertFalse((other_home / '.zcode').exists())

    def test_existing_build_updates_instruction_and_detector_without_native_changes(self):
        self.apply()
        adapter = ZCode(self.source, self.home, version='3.14.5.7961', surface='desktop')
        for relative in ['instructions/global.md', 'hooks/mainframe-destructive-operations.py']:
            source = self.source / relative
            source.write_text(source.read_text() + '\n# Synthetic content update.\n')
        changes, _ = adapter.plan()
        adapter.validate_skill_delivery(changes, adapter.receipt())
        config_before = adapter.config.read_bytes()
        transact(changes, adapter.journal, adapter.allowed)
        self.assertEqual(adapter.config.read_bytes(), config_before)
        adapter.validate_skill_delivery(adapter.plan()[0], adapter.receipt())
        bridge = adapter.hooks / 'bridge.py'
        original = bridge.read_bytes()
        unvalidated = Change(bridge, original, original + b'\n# Transport change\n',
                             0o600, 'hook transport', 0o600)
        with self.assertRaises(Conflict):
            adapter.validate_skill_delivery([unvalidated], adapter.receipt())

    def test_skill_only_build_adds_markdown_but_rejects_other_changes(self):
        self.apply()
        adapter = ZCode(self.source, self.home, version='3.14.5.7961', surface='desktop')
        new_resource = self.source / 'skills/mainframe-argocd/references/fixture.md'
        new_resource.write_text('Synthetic new reference.\n')
        changes, _ = adapter.plan()
        adapter.validate_skill_delivery(changes, adapter.receipt())
        transact(changes, adapter.journal, adapter.allowed)
        self.assertEqual((adapter.skills / 'mainframe-argocd/references/fixture.md').read_text(),
                         'Synthetic new reference.\n')
        adapter.validate_skill_delivery(adapter.plan()[0], adapter.receipt())

        role = self.source / 'agents/mainframe-researcher.md'
        role.write_text(role.read_text() + '\nUnapproved role update.\n')
        with self.assertRaisesRegex(Conflict, 'bounded content'):
            adapter.validate_skill_delivery(adapter.plan()[0], adapter.receipt())
        role.write_text((ROOT / 'agents/mainframe-researcher.md').read_text())
        script = self.source / 'skills/mainframe-argocd/references/fixture.py'
        script.write_text('print("unapproved executable")\n')
        with self.assertRaisesRegex(Conflict, 'bounded content'):
            adapter.validate_skill_delivery(adapter.plan()[0], adapter.receipt())
        script.unlink()
        new_resource.unlink()
        with self.assertRaisesRegex(Conflict, 'bounded content'):
            adapter.validate_skill_delivery(adapter.plan()[0], adapter.receipt())

    def test_skill_only_build_requires_existing_same_source_installation(self):
        adapter = ZCode(self.source, self.home, version='3.14.5.7961', surface='desktop')
        with self.assertRaisesRegex(Conflict, 'existing same-source'):
            adapter.validate_skill_delivery(adapter.plan()[0], {})

    def test_cli_product_rejects_wrong_surface(self):
        result = subprocess.run([sys.executable, '-B', str(self.source / 'install.py'), 'zcode', 'plan', '--surface', 'cli'], cwd=self.source, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Desktop only', result.stderr)


if __name__ == '__main__': unittest.main()
