import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from installer import codex_skill_reminder as reminder

ROOT = Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('skill_detector',ROOT/'hooks/mainframe-skill-reminder.py')
detector=importlib.util.module_from_spec(spec);spec.loader.exec_module(detector)

class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.home=self.base/'.codex';self.project=self.base/'project'
        (self.home/'sessions').mkdir(parents=True);(self.project/'.git').mkdir(parents=True)
        self.state=self.base/'state';self.hooks=self.home/'mainframe/hooks'
        (self.project/'server').mkdir()
        (self.project/'server/app.py').write_text('from fastapi import FastAPI\napp = FastAPI()\n')
        self.skill=self.home/'skills/mainframe-python-backend/SKILL.md'
        self.skill.parent.mkdir(parents=True);self.skill.write_text('---\nname: mainframe-python-backend\ndescription: Backend\n---\n')
        self.data={'session_id':'parent','tool_use_id':'nested','cwd':str(self.project),
                   'tool_input':{'command':'cat server/app.py'},'tool_response':{'exit_code':0}}
        self.transcript=self.home/'sessions/test.jsonl';self.data['transcript_path']=str(self.transcript)
        self.write_call({'cmd':'cat server/app.py','workdir':str(self.project)})

    def write_call(self,values,extra=''):
        record={'timestamp':datetime.now(timezone.utc).isoformat(),'type':'response_item',
                'payload':{'type':'function_call','name':'exec','call_id':'outer','arguments':'await tools.exec_command('+json.dumps(values)+')'+extra}}
        self.transcript.write_text(json.dumps(record)+'\n')

    def invoke(self):
        return reminder.advisory(self.data,self.state,self.hooks,detector)

    def test_relative_read_and_recipient_dedup(self):
        self.assertIn('mainframe-python-backend',self.invoke())
        self.assertIsNone(self.invoke())
        self.data['agent_id']='child'
        self.assertIn('mainframe-python-backend',self.invoke())

    def test_concurrent_spawns_share_one_private_turn_claim_separate_from_skills(self):
        from concurrent.futures import ThreadPoolExecutor

        def spawn(index):
            task = f'private_task_{index}'
            event = dict(self.data, hook_event_name='PostToolUse', tool_name='collaborationspawn_agent',
                         turn_id='private_turn', tool_use_id=f'spawn-{index}', tool_input={'task_name': task},
                         tool_response=json.dumps({'task_name': '/root/' + task}))
            return reminder.advisory(event, self.state, self.hooks, detector)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(spawn, range(8)))
        self.assertEqual([msg for msg in results if msg], [detector.DELEGATION_ADVICE])
        self.assertNotIn(b'private_', (self.state / 'skill-reminders.sqlite3').read_bytes())
        self.assertIn('mainframe-python-backend', self.invoke())

    def test_rust_manifest_routes_to_installed_skill(self):
        skill = self.home / 'skills/mainframe-rust/SKILL.md'
        skill.parent.mkdir()
        shutil.copyfile(ROOT / 'skills/mainframe-rust/SKILL.md', skill)
        (self.project / 'Cargo.toml').write_text('[package]\nname = "worker"\n')
        command = 'cat Cargo.toml'
        self.data['tool_input']['command'] = command
        self.write_call({'cmd': command, 'workdir': str(self.project)})
        self.assertIn('mainframe-rust', self.invoke())
        self.assertIsNone(self.invoke())

    def test_workdir_conflict_and_dynamic_are_unknown(self):
        self.write_call({'cmd':'cat server/app.py','workdir':str(self.project)}, '; await tools.exec_command({cmd:"cat server/app.py",workdir:"/other"})')
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())
        self.transcript.write_text('')
        self.assertIsNone(self.invoke())
        self.assertEqual(reminder.literal_calls('tools.exec_command({cmd:"cat x",workdir: variable})'),[])
        self.assertEqual(reminder.literal_calls('tools.exec_command({...args,cmd:"cat x"})'),[])

    def test_literal_plus_dynamic_matching_call_rejects_hint(self):
        self.write_call({'cmd':'cat server/app.py','workdir':str(self.project)}, '; tools.exec_command({cmd:"cat server/app.py",workdir:other})')
        self.assertIsNone(self.invoke())
        self.assertFalse(self.state.exists())

    def test_no_default_cwd_guess(self):
        self.write_call({'cmd':'cat server/app.py'})
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())

    def test_failure_and_native_disabled_skill(self):
        self.data['tool_response']={'exit_code':1,'output':'Process exited with code 0'}
        self.assertIsNone(self.invoke())
        self.data['tool_response']={'exit_code':0}
        (self.home/'config.toml').write_text('[[skills.config]]\npath = '+json.dumps(str(self.skill))+'\nenabled = false\n')
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())

    def test_disabled_name_excludes_only_that_method_across_roots(self):
        self.install_methods("testing")
        local = self.project / ".agents/skills/another-dir/SKILL.md"
        local.parent.mkdir(parents=True)
        local.write_text("---\nname: demo-engineering\n---\n")
        (self.project / "AGENTS.md").write_text("Use demo-engineering for substantive work.")
        (self.home / "config.toml").write_text('[[skills.config]]\nname = " mainframe-testing "\nenabled = false\n')
        config = self.project / ".codex/config.toml"
        config.parent.mkdir()
        config.write_text('[[skills.config]]\nname = "demo-engineering"\nenabled = false\n')
        available, project = reminder.catalog(self.home, self.project)
        self.assertNotIn("mainframe-testing", available)
        self.assertIsNone(project)
        self.assertIn("mainframe-python-backend", self.invoke())

    def test_ambiguous_disabled_selectors_never_enable_advice(self):
        for selector in ('name = " "', 'name = 1', 'name = "other"\npath = "/tmp/example"'):
            with self.subTest(selector=selector):
                (self.home / "config.toml").write_text(f'[[skills.config]]\n{selector}\nenabled = false\n')
                self.assertIsNone(self.invoke())
        self.assertFalse(self.state.exists())

    def test_project_method_precedence_and_user_only(self):
        skill=self.project/'.agents/skills/demo-engineering/SKILL.md';skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: demo-engineering\ndescription: project\n---\n')
        (self.project/'AGENTS.md').write_text('Use demo-engineering for substantive project work.')
        self.assertIn('mainframe-python-backend',self.invoke())
        self.assertIsNone(self.invoke())
        (self.project/'README.md').write_text('Project')
        self.data['tool_input']['command']='cat '+str(self.project/'README.md')
        self.assertIn('demo-engineering',self.invoke())

    def test_absolute_read_without_transcript(self):
        self.data.pop('transcript_path')
        self.data['tool_input']['command']='cat '+str(self.project/'server/app.py')
        self.assertIn('mainframe-python-backend',self.invoke())

    def test_foreign_path_and_catalog_absence(self):
        self.write_call({'cmd':'cat server/app.py','workdir':'/foreign'})
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())
        self.write_call({'cmd':'cat server/app.py','workdir':str(self.project)})
        self.skill.unlink();self.assertIsNone(self.invoke())

    def test_project_disable_and_unreadable_config(self):
        config=self.project/'.codex/config.toml';config.parent.mkdir()
        config.write_text('[[skills.config]]\npath = '+json.dumps(str(self.skill))+'\nenabled = false\n')
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())
        config.unlink()
        config.symlink_to(self.base/'missing')
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())

    def test_indirect_call_invalidates_literal_source(self):
        self.write_call({'cmd':'cat server/app.py','workdir':str(self.project)}, '; tools.exec_command(args)')
        self.assertIsNone(self.invoke());self.assertFalse(self.state.exists())
        self.assertEqual(reminder.literal_calls('tools.exec_command({cmd:"cat x",workdir:"/p"});'*33),[])

    def test_budget_expiry_and_observed_skill_read(self):
        from unittest.mock import patch
        self.assertFalse(reminder.reserve_many(self.state, 'scope', [], seen=['already-read']))
        self.assertFalse(reminder.reserve_many(self.state, 'scope', ['already-read']))
        for name in ('first', 'second', 'third'):
            self.assertTrue(reminder.reserve_many(self.state, 'scope', [name]))
        self.assertFalse(reminder.reserve_many(self.state, 'scope', ['fourth']))
        self.assertTrue(reminder.reserve_many(self.state, 'other-recipient', ['fourth']))
        with patch.object(reminder.time, 'time', return_value=reminder.time.time()+reminder.TTL+1):
            self.assertTrue(reminder.reserve_many(self.state, 'scope', ['first']))
        self.assertEqual((self.state/'skill-reminders.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_reading_skill_suppresses_later_suggestion(self):
        self.data['tool_input']['command']='cat '+str(self.skill)
        self.assertIsNone(self.invoke())
        self.data['tool_input']['command']='cat server/app.py'
        self.assertIsNone(self.invoke())

    def test_initial_skill_cat_in_complex_command_suppresses_advice(self):
        self.data['tool_input']['command']='cat '+str(self.skill)+'; sed -n "1,40p" server/app.py 2>/dev/null || true'
        self.assertIsNone(self.invoke())
        self.data['tool_input']['command']='cat server/app.py'
        self.assertIsNone(self.invoke())

    def test_initial_skill_read_fallback_does_not_expand_routing(self):
        skill=str(self.skill)
        for command in ('echo "cat '+skill+'"; true',
                        'false && cat '+skill,
                        'cat "$(echo '+skill+')"; true',
                        'cat server/app.py; unsupported > /dev/null'):
            with self.subTest(command=command):
                self.assertEqual(reminder.initial_skill_read(command,None,detector),[])
        self.assertEqual(reminder.initial_skill_read('cat "'+skill+'" 2>/dev/null || true',None,detector),[skill])

    def test_native_raw_output_is_not_a_status_envelope(self):
        self.data['tool_response']='ordinary file content'
        self.assertIn('mainframe-python-backend', self.invoke())

    def test_explicit_skill_attempt_suppresses_redundant_reminder(self):
        self.data['tool_response']='Read outcome is unknown'
        self.data['tool_input']['command']='cat '+str(self.skill)
        self.assertIsNone(self.invoke())
        self.data['tool_input']['command']='cat server/app.py'
        self.assertIsNone(self.invoke())

    def test_backend_read_and_each_backend_role_get_one_shared_advisory(self):
        note = detector.SKILL_ADVISORIES.get("mainframe-python-backend")
        self.assertTrue(note)
        self.assertEqual(self.invoke().count(note), 1)
        self.assertIsNone(self.invoke())
        for language in ("go", "python", "typescript"):
            name = f"mainframe-{language}-backend"
            skill = self.home / "skills" / name / "SKILL.md"
            skill.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / "skills" / name / "SKILL.md", skill)
            self.data.update(hook_event_name="SubagentStart", agent_id=name,
                             agent_type=f"{name}-engineer")
            with self.subTest(role=name):
                message = self.invoke()
                self.assertIn(name, message)
                self.assertEqual(message.count(note), 1)
                self.assertIsNone(self.invoke())

    def test_react_read_and_role_get_one_reuse_hint_each(self):
        skill = self.home / "skills/mainframe-frontend/SKILL.md"
        skill.parent.mkdir()
        shutil.copyfile(ROOT / "skills/mainframe-frontend/SKILL.md", skill)
        (self.project / "package.json").write_text('{"dependencies":{"react":"19","react-dom":"19"}}')
        (self.project / "src").mkdir()
        (self.project / "src/components/ui").mkdir(parents=True)
        (self.project / ".docs").mkdir()
        (self.project / ".docs/DESIGN.md").write_text("private-marker")
        (self.project / "DESIGN.md").write_text("private-marker")
        (self.project / "src/theme.ts").symlink_to(self.project / "DESIGN.md")
        (self.project / "src/main.tsx").write_text('import {createRoot} from "react-dom/client";\ncreateRoot(el).render(<App/>);')
        (self.project / "src/Page.tsx").write_text('export const Page = () => <div>private-marker</div>')
        self.data["tool_input"]["command"] = "cat src/Page.tsx"
        self.write_call({"cmd": "cat src/Page.tsx", "workdir": str(self.project)})
        for recipient in ("parent", "child"):
            if recipient == "child":
                self.data.update(hook_event_name="SubagentStart", agent_id="child",
                                 agent_type="mainframe-react-frontend-engineer")
            message = self.invoke()
            self.assertIn("mainframe-frontend", message)
            self.assertIn("recon.mjs", message)
            self.assertNotIn(detector.SKILL_ADVISORIES["mainframe-python-backend"], message)
            self.assertIn("within assigned authority", message)
            self.assertNotIn("Check these package paths first", message)
            if recipient == "parent":
                self.assertIn("if relevant", message)
                self.assertIn(".docs/DESIGN.md, DESIGN.md", message)
                self.assertIn("src/components/ui", message)
            else:
                self.assertIn("Required by this role", message)
                self.assertNotIn("if relevant", message)
                self.assertNotIn("DESIGN.md", message)
            self.assertNotIn("src/theme.ts", message)
            self.assertNotIn("private-marker", message)
            self.assertIsNone(self.invoke())

        from unittest.mock import patch
        is_file = Path.is_file
        def inaccessible_marker(path):
            if path == self.project.resolve() / ".docs/DESIGN.md":
                raise PermissionError("marker inaccessible")
            return is_file(path)

        self.data.update(hook_event_name="PostToolUse", agent_id="marker-race")
        with patch.object(Path, "is_file", inaccessible_marker):
            message = self.invoke()
        self.assertIn("mainframe-frontend", message)
        self.assertNotIn(".docs/DESIGN.md", message)
        self.assertIsNone(self.invoke())

    def test_role_start_is_exact_and_deduplicates_with_reads(self):
        skill=self.home/'skills/mainframe-research/SKILL.md';skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: mainframe-research\ndescription: research\n---\n')
        self.data.update(hook_event_name='SubagentStart',agent_id='research-child',agent_type='mainframe-researcher')
        self.data.pop('tool_response');self.data.pop('tool_use_id');self.data.pop('tool_input')
        self.assertIn('mainframe-research',self.invoke())
        self.assertIsNone(self.invoke())
        self.data['agent_id']='ordinary';self.data['agent_type']='explorer'
        self.assertIsNone(self.invoke())

    def install_methods(self, *names):
        for name in names:
            skill = self.home / "skills" / ("mainframe-" + name) / "SKILL.md"
            skill.parent.mkdir()
            shutil.copyfile(ROOT / "skills" / skill.parent.name / "SKILL.md", skill)

    def test_fixed_note_marks_the_method_seen_but_preserves_distinct_cautions(self):
        self.install_methods("argocd", "infrastructure", "curl-requests")
        self.data.update(hook_event_name="PreToolUse")
        def advise(command):
            self.data.update(tool_input={"command": command}, tool_use_id=command)
            return self.invoke()
        self.assertIn("user route", advise("argocd app sync service"))
        self.assertIsNone(advise("argocd app diff service"))
        self.assertIn("auto-deploy", advise("git push origin HEAD:stage"))
        self.assertIn("mainframe-curl-requests", advise("curl https://example.invalid"))

    def test_advice_only_spends_budget_for_complete_notices(self):
        self.assertIsNone(reminder.advisory(self.data, self.state, self.hooks, detector, budget=10))
        self.assertIn("mainframe-python-backend", self.invoke())
        self.install_methods("testing", "secrets")
        self.data["hook_event_name"] = "PreToolUse"
        self.data["tool_input"]["command"] = "mainframe-secret run KEY -- pytest"
        self.assertIsNone(reminder.advisory(self.data, self.state, self.hooks, detector, budget=10))
        self.assertEqual(self.invoke().count("SKILL.md"), 2)

    def test_wrapper_and_consumer_share_one_message_and_keep_budget(self):
        self.install_methods("secrets", "curl-requests", "testing", "infrastructure")
        self.data["hook_event_name"] = "PreToolUse"
        self.data["tool_input"]["command"] = "mainframe-secret run PRIVATE_KEY -- curl https://example.invalid/"
        note = self.invoke()
        self.assertIn("mainframe-secrets", note)
        self.assertIn("mainframe-curl-requests", note)
        self.assertNotIn("PRIVATE_KEY", note)
        self.assertNotIn("example.invalid", note)
        self.assertEqual(note.count("within assigned authority"), 1)
        self.assertIsNone(self.invoke())
        self.data["tool_input"]["command"] = "pytest -q"
        self.assertIn("mainframe-testing", self.invoke())
        self.data["tool_input"]["command"] = "git push origin stage"
        self.assertIsNone(self.invoke())

    def test_distinct_release_signals_combine_without_repeating_the_path(self):
        self.install_methods("infrastructure", "testing")
        self.data["hook_event_name"] = "PreToolUse"
        self.data["tool_input"]["command"] = (
            "git push origin stage && kubectl scale deployment/api --replicas=0 && glab ci retry deploy"
        )
        note = self.invoke()
        self.assertIn("auto-deploy", note)
        self.assertIn("Zero replicas", note)
        self.assertIn("partial deployment", note)
        self.assertEqual(note.count("mainframe-infrastructure/SKILL.md"), 1)
        self.assertIsNone(self.invoke())

    def test_no_project_or_test_hint_for_ignored_or_sensitive_reads(self):
        self.install_methods("testing")
        target = self.project / ".agents/skills/demo-engineering/SKILL.md"
        target.parent.mkdir(parents=True)
        target.write_text("---\nname: demo-engineering\ndescription: project\n---\n")
        (self.project / "AGENTS.md").write_text("Use demo-engineering for substantive work.")
        for path in ("tests/.env", "tests/secrets.yml", "docs/tests/example.md",
                     "generated/tests/main.go", ".github/workflows/README.md", "examples/main.py",
                     ".docs/tests/README.md", "docs/test_signing.md", "tests/types.generated.ts"):
            file = self.project / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("fixture")
            self.data["tool_input"]["command"] = f"cat {file}"
            self.data["session_id"] = path
            with self.subTest(path=path):
                self.assertIsNone(self.invoke())
        generated = self.project / "server/app.py"
        generated.write_text("# Code generated by tool. DO NOT EDIT.\nfrom fastapi import FastAPI")
        self.data["tool_input"]["command"] = f"cat {generated}"
        self.assertIsNone(self.invoke())
        self.assertFalse(self.state.exists())

    def test_concurrent_compound_claims_respect_scope_and_message_size(self):
        from concurrent.futures import ThreadPoolExecutor
        keys = ["mainframe-curl-requests", "mainframe-secrets", "mainframe-infrastructure"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: reminder.reserve_many(self.state, "same", keys), range(4)))
        self.assertEqual([result for result in outcomes if result], [keys])
        methods = {key: Path("/" + "x" * 800 + "/" + key + "/SKILL.md") for key in keys}
        first = reminder.operation_message(self.state, "next", set(keys), detector, methods)
        self.assertLessEqual(len(first), 1600)
        self.assertIn("mainframe-secrets", first)
        self.assertNotIn("mainframe-curl-requests", first)
        self.assertIn("mainframe-curl-requests", reminder.operation_message(
            self.state, "next", {keys[0]}, detector, methods))

    def test_replayed_partial_message_cannot_spend_another_slot(self):
        self.install_methods("testing", "secrets")
        self.data.update(hook_event_name="PreToolUse", tool_input={"command":"mainframe-secret run KEY -- pytest"})
        # Both skill paths include the platform's temporary directory.
        full = reminder.advisory(self.data, self.base / "baseline", self.hooks, detector)
        self.assertEqual(full.count("SKILL.md"), 2)

        def limited():
            return reminder.advisory(self.data, self.state, self.hooks, detector, budget=len(full) - 1)

        first = limited()
        self.assertIn("mainframe-secrets", first)
        self.assertEqual(first.count("SKILL.md"), 1)
        self.assertIsNone(limited())
        self.data["tool_use_id"] = "new"
        self.assertIn("mainframe-testing", limited())

    def test_actor_identity_and_literal_workdir_are_unambiguous(self):
        for key in ("agent_id", "session_id", "tool_use_id"):
            for value in (" ", "x\0y", "x\ny"):
                with self.subTest(key=key, value=value):
                    self.data[key] = value
                    self.assertIsNone(self.invoke())
            self.data[key] = "valid"
        self.data.pop("agent_id")
        self.assertIn("mainframe-python-backend", self.invoke())
        self.data["agent_id"] = "root"
        self.assertIn("mainframe-python-backend", self.invoke())
        self.data["agent_id"] = "other"
        self.write_call({"cmd": "cat server/app.py", "workdir": str(self.project)},
                        '; tools.exec_command({cmd:"cat server/app.py",workdir:"/other"},)')
        self.assertIsNone(self.invoke())
        self.transcript.write_text('{"timestamp": 42}\n')
        self.assertIsNone(self.invoke())

    def test_mixed_rollout_keeps_specific_warning_and_specialist(self):
        self.install_methods("argocd", "infrastructure")
        self.data["hook_event_name"] = "PreToolUse"
        self.data["tool_input"]["command"] = "argocd app diff app; kubectl scale deploy/api --replicas=0"
        note = self.invoke()
        self.assertIn("mainframe-argocd", note)
        self.assertIn("Zero replicas", note)
        self.assertEqual(note.count("user route"), 1)
        self.assertIsNone(self.invoke())

    def test_concurrent_outer_calls_need_agreement_or_an_exact_parent(self):
        first = self.transcript.read_text()
        current = json.loads(first)
        current["payload"].update(call_id="other", arguments='tools.exec_command({cmd:"cat server/app.py",workdir:"/other"})')
        self.transcript.write_text(json.dumps(current) + "\n" + first)
        self.assertIsNone(self.invoke())
        self.data["parent_tool_use_id"] = "outer"
        self.assertIn("mainframe-python-backend", self.invoke())

    def test_unknown_outer_call_cannot_reuse_a_sibling_workdir(self):
        first = self.transcript.read_text()
        current = json.loads(first)
        for code in ('await tools[shell](args)', 'await tools.exec_command({cmd:"pwd"}); await tools[shell](args)'):
            current['payload'].update(call_id='current', arguments=code)
            self.transcript.write_text(first + json.dumps(current) + '\n')
            self.assertIsNone(self.invoke())
        self.data['parent_tool_use_id'] = 'outer'
        self.assertIn('mainframe-python-backend', self.invoke())

    def test_direct_call_identity_outweighs_unrelated_opaque_rows(self):
        row = json.loads(self.transcript.read_text())
        row["payload"].update(name="exec_command", call_id=self.data["tool_use_id"],
                              arguments=json.dumps({"cmd": "cat server/app.py", "workdir": str(self.project)}))
        direct = json.dumps(row) + "\n"
        row["payload"].update(name="exec", call_id="other", arguments="await tools.clock__curr_time({})")
        other = json.dumps(row) + "\n"
        for index, text in enumerate((direct + other, other + direct)):
            self.transcript.write_text(text)
            self.data["agent_id"] = str(index)
            self.assertIn("mainframe-python-backend", self.invoke() or "")

    def test_latest_opaque_call_cannot_borrow_earlier_workdir(self):
        first = self.transcript.read_text()
        current = json.loads(first)
        current['payload'].update(call_id='current', arguments='const shell = tools.exec_command; await shell(args)')
        self.transcript.write_text(first + json.dumps(current) + '\n')
        self.assertIsNone(self.invoke())
        self.data['parent_tool_use_id'] = 'current'
        self.assertIsNone(self.invoke())
        self.data['parent_tool_use_id'] = 'outer'
        self.assertIn('mainframe-python-backend', self.invoke())
        self.data.update(parent_tool_use_id='missing', agent_id='other')
        self.assertIsNone(self.invoke())

    def test_multiple_independent_reads_share_one_message_and_budget(self):
        self.install_methods("testing", "rust", "secrets")
        test = self.project / "test_app.py"
        test.write_text("def test_api(): pass")
        src = self.project / "server/app.py"
        rust = self.project / "lib.rs"
        rust.write_text("fn main() {}")
        self.data["tool_input"]["command"] = f"cat {src} {test} {rust} {test}"
        result = self.invoke()
        self.assertEqual(result.count("SKILL.md"), 3)
        self.assertEqual(result.count("within assigned authority"), 1)
        self.assertEqual(result.count("MAINFRAME"), 1)
        self.assertEqual(result.count("ACID"), 1)
        self.assertIsNone(self.invoke())
        self.data.update(agent_id="child")
        self.data["tool_input"]["command"] += f" {self.skill}"
        child = self.invoke()
        self.assertNotIn("mainframe-python-backend", child)
        self.assertEqual(child.count("SKILL.md"), 2)
        self.data.update(hook_event_name="PreToolUse", tool_input={"command":"mainframe-secret list"})
        self.assertIn("mainframe-secrets", self.invoke())
        self.data.pop("agent_id")
        self.assertIsNone(self.invoke())

    def test_project_skill_needs_exact_binding_and_local_root(self):
        skill = self.project / ".agents/skills/demo-engineering/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: demo-engineering\ndescription: project\n---\n")
        rules = self.project / "AGENTS.md"
        rules.write_text("Use other-demo-engineering or demo-engineering-extra.")
        self.assertIsNone(reminder.catalog(self.home, self.project)[1])
        for text in ("Do not use demo-engineering.", "Archived demo-engineering instructions."):
            rules.write_text(text)
            self.assertIsNone(reminder.catalog(self.home, self.project)[1])
        rules.write_text("Use `demo-engineering`.")
        self.assertIsNotNone(reminder.catalog(self.home, self.project)[1])
        root = self.project / ".agents"
        moved = root.rename(self.base / "outside")
        root.symlink_to(moved, target_is_directory=True)
        self.assertIsNone(reminder.catalog(self.home, self.project)[1])

    def test_operation_advice_is_before_tool_and_once(self):
        skill=self.home/'skills/mainframe-curl-requests/SKILL.md';skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: mainframe-curl-requests\ndescription: HTTP\n---\n')
        self.data['tool_input']['command']='curl https://example.invalid/status'
        self.data['hook_event_name']='PreToolUse';self.data.pop('tool_response')
        self.assertIn('mainframe-curl-requests',self.invoke())
        self.assertIsNone(self.invoke())

    def test_manifest_then_rollout_and_retry_have_distinct_budgeted_advice(self):
        self.hooks.mkdir(parents=True)
        shutil.copyfile(ROOT / "installer/skill_profiles.py", self.hooks / "skill_profiles.py")
        for name in ("mainframe-infrastructure", "mainframe-k3s", "mainframe-testing"):
            dest = self.home / "skills" / name
            dest.mkdir()
            shutil.copyfile(ROOT / "skills" / name / "SKILL.md", dest / "SKILL.md")
        path = self.project / "workload.yaml"
        path.write_text("apiVersion: apps/v1\nkind: Deployment\n")
        self.data["tool_input"]["command"] = f"cat {path}"
        self.assertIn("mainframe-k3s", self.invoke())
        self.data["hook_event_name"] = "PreToolUse"
        self.data["tool_input"]["command"] = "kubectl rollout restart deployment/private-workload"
        note = self.invoke()
        self.assertIn("user route", note)
        self.assertIn("disconnect", note)
        self.assertNotIn("private-workload", note)
        self.assertIsNone(self.invoke())
        self.data["tool_input"]["command"] = "glab ci retry 421855"
        retry = self.invoke()
        self.assertIn("mainframe-testing", retry)
        self.assertNotIn("421855", retry)
        self.assertIsNone(self.invoke())

    def test_backup_and_release_advice_remains_relevant_after_skill_read(self):
        for name in ('mainframe-infrastructure', 'mainframe-argocd'):
            skill = self.home / 'skills' / name / 'SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text(f'---\nname: {name}\ndescription: Operations\n---\n')
            self.data['tool_input']['command'] = f'cat {skill}'
            self.assertIsNone(self.invoke())

        self.data['hook_event_name'] = 'PreToolUse'
        self.data['tool_input']['command'] = (
            "ssh stage 'sudo -n k3s kubectl -n app exec db-0 -- pg_dump -Fc app > private.dump'"
        )
        backup = self.invoke()
        self.assertIsNotNone(backup)
        self.assertIn('cleanup', backup)
        self.assertIn('mainframe-infrastructure', backup)
        self.assertNotIn('private.dump', backup)
        self.assertLess(len(backup), 600)
        self.assertIsNone(self.invoke())

        self.data['tool_input']['command'] = 'argocd app diff service --revision candidate'
        self.assertIsNone(self.invoke())
        self.data['tool_input']['command'] = 'argocd app sync service --revision candidate'
        release = self.invoke()
        self.assertIsNotNone(release)
        self.assertIn('user route', release)
        self.assertIn('mainframe-argocd', release)
        self.assertNotIn('candidate', release)
        self.assertLess(len(release), 600)
        self.data['tool_input']['command'] = 'kubectl scale deployment/web --replicas=0'
        self.assertIsNone(self.invoke())

    def test_openspec_apply_reminds_to_raise_material_risks_before_implementation(self):
        skill = self.home / 'skills/mainframe-openspec/SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_text('---\nname: mainframe-openspec\ndescription: OpenSpec\n---\n')
        self.data['tool_input']['command'] = f'cat {skill}'
        self.assertIsNone(self.invoke())

        self.data['hook_event_name'] = 'PreToolUse'
        self.data['tool_input']['command'] = 'openspec instructions archive --change example --json'
        self.assertIsNone(self.invoke())
        self.data['tool_input']['command'] = (
            '/opt/bin/openspec instructions apply --change example --json'
        )
        note = self.invoke()
        self.assertIsNotNone(note)
        self.assertIn('agreed outcome', note)
        self.assertIn('Raise material risks before implementation', note)
        self.assertIn('live account', note)
        self.assertIn('mainframe-openspec', note)
        self.assertNotIn('example', note)
        self.assertIsNone(self.invoke())

    def test_symlink_parent_and_large_read_batch_stay_silent(self):
        alias=self.project/'api';alias.symlink_to(self.project/'server',target_is_directory=True)
        self.data['tool_input']['command']='cat '+str(alias/'app.py')
        self.assertIsNone(self.invoke())
        self.assertFalse(self.state.exists())
        paths=[]
        for i in range(9):
            path=self.project/f'server/app{i}.py';path.write_text('from fastapi import FastAPI\n')
            paths.append(str(path))
        self.data['tool_input']['command']='cat '+' '.join(paths)
        self.assertIsNone(self.invoke())

    def test_quoted_or_unreadable_invocation_policy_stays_silent(self):
        policy=self.skill.parent/'agents/openai.yaml';policy.parent.mkdir()
        for body in ('policy:\n  "allow_implicit_invocation": false\n', 'x' * 4097):
            with self.subTest(body=body[:60]):
                policy.write_text(body)
                self.assertIsNone(self.invoke())
                self.assertFalse(self.state.exists())
        policy.unlink()
        target=self.base/'policy.yaml';target.write_text('policy:\n  allow_implicit_invocation: false\n')
        policy.symlink_to(target)
        self.assertIsNone(self.invoke())
        self.assertFalse(self.state.exists())

    def test_simple_explicit_invocation_opt_in_is_readable(self):
        policy=self.skill.parent/'agents/openai.yaml';policy.parent.mkdir()
        policy.write_text('"policy":\n  "allow_implicit_invocation": true\n')
        self.assertIn('mainframe-python-backend',self.invoke())
