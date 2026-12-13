"""Decision-useful hook text survives the maintained native context boundaries."""
import importlib.util
import io
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from installer import codex_hook, codex_skill_reminder, zcode_hook
from installer.shared import quality_support

ROOT = Path(__file__).resolve().parents[1]


def detector(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "hooks" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class HookContextTests(unittest.TestCase):
    def test_partial_event_reads_reach_eof_or_the_overflow_byte(self):
        class Pipe(io.BytesIO):
            def read(self, size):
                return super().read(min(size, 3))

        payload = json.dumps({"input": "x" * 9000}).encode()
        for bridge in (codex_hook, zcode_hook):
            with self.subTest(bridge=bridge.__name__):
                self.assertEqual(bridge._read_payload(Pipe(payload), len(payload)), json.loads(payload))
                stream = Pipe(payload + b"  ")
                self.assertIsNone(bridge._read_payload(stream, len(payload)))
                self.assertEqual(stream.tell(), len(payload) + 1)

    def test_bridge_small_reads_do_not_reserve_the_full_budget(self):
        for bridge in (codex_hook, zcode_hook):
            with self.subTest(bridge=bridge.__name__), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "tiny.ts"
                path.write_bytes(b"abc")
                stream = io.BytesIO(b"{}")
                with patch.object(stream, "read", wraps=stream.read) as read:
                    self.assertEqual(bridge._read_payload(stream), {})
                    self.assertTrue(all(0 < call.args[0] <= 65536 for call in read.call_args_list))
                self.assertEqual(bridge._fallow_postimage(path, bridge.FALLOW_MAX_BYTES)[0], b"abc")
                self.assertEqual(bridge._fallow_postimage(path, 1)[0], b"ab")

    def test_codex_post_uses_the_addition_receipt_without_counting_events(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            data = dict(cwd=str(root), session_id="scope", tool_use_id="add")
            args = (data, root / "state", str(root), "*** Begin Patch\n*** Add File: a.ts\n+x\n*** End Patch\n")
            codex_hook._addition_claims(*args, capture=True)
            statements = []
            connect = codex_hook.sqlite3.connect

            def traced(*args, **kwargs):
                connection = connect(*args, **kwargs)
                connection.set_trace_callback(statements.append)
                return connection

            with patch.object(codex_hook.sqlite3, "connect", traced):
                for _ in range(2):
                    self.assertEqual(codex_hook._addition_claims(*args), {root / "a.ts"})
            self.assertFalse(any("count(" in sql.lower() for sql in statements))

    @patch.dict(os.environ)
    def test_git_root_reused_only_for_one_event_and_unchanged_repository(self):
        os.environ.pop("GIT_DIR", None)
        os.environ.pop("GIT_WORK_TREE", None)
        for bridge in (codex_hook, zcode_hook):
            with self.subTest(bridge=bridge.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                marker = root / ".git"
                marker.mkdir()
                state = root / "state"
                data = dict(hook_event_name="PostToolUse", tool_name="apply_patch" if bridge is codex_hook else "Edit",
                            session_id="shared", tool_use_id="op", cwd=str(root))
                success = subprocess.CompletedProcess([], 0, str(root) + "\n")
                observed = []

                def child(name, state, event, **options):
                    result = (bridge._workspace(event) if bridge is codex_hook
                              else bridge._project_root(event["cwd"]))
                    observed.append(result)
                    if marker.is_dir():
                        (marker / f"worktree-{len(observed)}").touch()

                with patch.object(bridge, "_dispatch_data", side_effect=child), \
                     patch.object(bridge.subprocess, "run", return_value=success) as run:
                    bridge._post_edit(data, state)
                    self.assertEqual(observed, [str(root)] * 3)
                    self.assertEqual(run.call_count, 1)
                    bridge._post_edit(data, state)
                    self.assertEqual(run.call_count, 2)
                    run.side_effect = [subprocess.TimeoutExpired("git", 2), success]
                    bridge._post_edit(data, state)
                    self.assertEqual(run.call_count, 4)
                    self.assertEqual(observed[-2:], [str(root)] * 2)

                    def change(name, state, event, **options):
                        child(name, state, event)
                        if name == bridge.POST_EDIT_HOOKS[0]:
                            marker.rename(root / "old")
                            marker.write_text("gitdir: other")
                    run.side_effect = None
                    with patch.object(bridge, "_dispatch_data", side_effect=change):
                        bridge._post_edit(data, state)
                    self.assertEqual(run.call_count, 6)
                    with patch.dict(os.environ, GIT_DIR="other"):
                        bridge._post_edit(data, state)
                    self.assertEqual(run.call_count, 9)

    def test_parallel_replay_cannot_split_a_post_edit_message(self):
        for adapter in (codex_hook, zcode_hook):
            with self.subTest(adapter=adapter.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                entered, release = Event(), Event()
                original = adapter._dispatch_data
                def invoke(operation):
                    event = dict(hook_event_name="PostToolUse", session_id="shared", tool_use_id=operation,
                                 tool_name="apply_patch" if adapter is codex_hook else "Edit")
                    return adapter.dispatch(adapter.POST_EDIT_TRANSPORT, root, io.BytesIO(json.dumps(event).encode()))

                def child(name, state, data, **kwargs):
                    if name == adapter.POST_EDIT_TRANSPORT:
                        return original(name, state, data, **kwargs)
                    if data["tool_use_id"] == "first" and name == adapter.POST_EDIT_HOOKS[0]:
                        if entered.is_set():
                            return None  # The first delivery already owns the quality scan.
                        entered.set()
                        release.wait(5)
                    return {"hookSpecificOutput": {"additionalContext": name}}

                with patch.object(adapter, "_dispatch_data", side_effect=child), ThreadPoolExecutor(12) as pool:
                    owner = pool.submit(invoke, "first")
                    try:
                        self.assertTrue(entered.wait(2))
                        duplicates = list(pool.map(invoke, ["first"] * 49))
                        self.assertFalse(any(duplicates))
                        self.assertTrue(pool.submit(invoke, "other").result(2))
                    finally:
                        release.set()
                    result = owner.result(2)["hookSpecificOutput"]["additionalContext"]
                    self.assertEqual(result.split(), list(adapter.POST_EDIT_HOOKS))
                    self.assertFalse(list(root.glob("*.lock")))

    def test_codex_verified_deletion_preserves_earlier_finding_only_for_its_revision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / "file.go"
            path.write_text("package p\nvar remove = 2\nvar keep = 3\n")
            name = "mainframe-code-quality"
            def invoke(stage, op, body):
                command = f"*** Begin Patch\n*** Update File: file.go\n@@\n{body}\n*** End Patch\n"
                event = dict(tool_name="apply_patch", tool_input={"command": command}, cwd=str(root),
                             session_id="scope", tool_use_id=op, hook_event_name=stage)
                return codex_hook.dispatch(name, root / "state", io.BytesIO(json.dumps(event).encode()))
            with patch.object(codex_hook, "_load_detector", return_value=detector(name)):
                for op, body, after in (
                    ("add", " package p\n+// TODO: finish behavior", "var remove = 2\nvar keep = 3\n"),
                    ("remove", "-var remove = 2", "var keep = 3\n"),
                    ("raced", "-var keep = 3", "var other = 4\n"),
                ):
                    invoke("PreToolUse", op, body)
                    path.write_text("package p\n// TODO: finish behavior\n" + after)
                    invoke("PostToolUse", op, body)
                    result = invoke("Stop", op, body)
                    self.assertEqual((result or {}).get("decision"), None if op == "raced" else "block", op)

    def test_zcode_empty_edit_creation_and_large_write_keep_pre_and_post_paired(self):
        name = "mainframe-code-quality"
        for tool in ("Edit", "Write"):
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                path = root / "sample.go"
                content = "package p\n// TODO: finish behavior\n"
                inputs = dict(file_path=str(path))
                if tool == "Edit":
                    inputs.update(old_string="", new_string=content)
                    response = dict(filePath=str(path), originalFile="", oldString="", newString=content, replaceAll=False)
                else:
                    content += "// " + "x" * zcode_hook.MAX_INPUT_BYTES + "\n"
                    inputs.update(content=content)
                    response = dict(filePath=str(path), originalFile=None, content=content, type="create")
                def invoke(stage):
                    event = dict(hook_event_name=stage, session_id="a", tool_use_id="op", tool_name=tool,
                                 cwd=str(root), tool_input=inputs)
                    if stage == "PostToolUse":
                        event.update(tool_response=response)
                    return zcode_hook.dispatch(name, root / "state", io.BytesIO(json.dumps(event).encode()))
                with patch.object(zcode_hook, "_load_detector", return_value=detector(name)):
                    invoke("PreToolUse")
                    path.write_text(content)
                    self.assertIn("TODO", str(invoke("PostToolUse")))
                    self.assertEqual(invoke("Stop")["decision"], "block")

    def test_codex_add_over_existing_file_cannot_prove_introduction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            path = root / "file.go"
            path.write_text("package demo\n")
            patch_text = ("*** Begin Patch\n*** Add File: file.go\n"
                          "+package demo\n+// TODO: finish behavior\n*** End Patch\n")
            event = dict(tool_name="apply_patch", tool_input={"command": patch_text},
                         session_id="shared", agent_id="a", tool_use_id="add", cwd=str(root))
            name = "mainframe-code-quality"

            def invoke(stage):
                payload = json.dumps(dict(event, hook_event_name=stage)).encode()
                return codex_hook.dispatch(name, root / "state", io.BytesIO(payload))

            with patch.object(codex_hook, "_load_detector", return_value=detector(name)):
                invoke("PreToolUse")
                path.write_text("package demo\n// TODO: finish behavior\n")
                self.assertNotIn("TODO", str(invoke("PostToolUse")))
                self.assertIsNone(invoke("SubagentStop"))

    def test_zcode_edit_accepts_workspace_alias_but_not_linked_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            alias = root / "alias"
            alias.symlink_to(project, target_is_directory=True)
            path = project / "sample.go"
            path.write_text("after")
            (project / "link.go").symlink_to(path)

            def images(target):
                data = dict(tool_input={"file_path": str(target)},
                            tool_response=dict(filePath=str(target), originalFile="before",
                                               oldString="before", newString="after", replaceAll=False))
                return zcode_hook._edit_images(data, str(project), str(project), "Edit")

            self.assertEqual(images(alias / path.name)[:3], (path, "before", "after"))
            with self.assertRaises(ValueError):
                images(alias / "link.go")

    def test_parallel_recipients_share_storage_but_never_receipts_or_budgets(self):
        checkpoint = detector("mainframe-commit-checkpoint")
        checkpoint._git_identity = lambda path: (path, "head")
        checkpoint._has_changes = lambda path: True
        for width in (2, 10, 25, 50):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                start = Barrier(width)

                def deliver(index):
                    who = str(index)
                    codex = dict(session_id="shared", agent_id=who, tool_use_id="edit")
                    zcode = dict(session_id=who, tool_use_id="edit")
                    start.wait(timeout=10)
                    return (
                        codex_hook.claim_event(codex, root / "codex", "post"),
                        zcode_hook.claim_event(zcode, root / "zcode", "post"),
                        codex_skill_reminder.reserve_many(root / "skills", who, ["a", "b"]),
                        checkpoint.observe(who, str(root), "edit", 2200, state_root=root / "git"),
                    )

                with ThreadPoolExecutor(max_workers=width) as pool:
                    first = list(pool.map(deliver, range(width)))
                    replay = list(pool.map(deliver, range(width)))
                self.assertEqual(first, [(True, True, ["a", "b"], checkpoint.MESSAGE)] * width)
                self.assertEqual(replay, [(False, False, [], None)] * width)
                for index in range(width):
                    self.assertEqual(codex_skill_reminder.reserve_many(
                        root / "skills", str(index), ["a", "b", "c", "d"]), ["c"])

    def test_go_database_advice_shares_post_edit_and_never_blocks_stop(self):
        source = ('package store\nimport "database/sql"\nfunc work(db *sql.DB) {\n'
                  '    _, _ = db.Begin()\n    _, _ = db.Query("private query")\n}\n')
        for adapter in (codex_hook, zcode_hook):
            with self.subTest(adapter=adapter.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                work = root / "repo"
                work.mkdir()
                path = work / "store.go"
                event = dict(cwd=str(work), session_id="shared", tool_use_id="add")
                if adapter is codex_hook:
                    lines = "".join("+" + line for line in source.splitlines(keepends=True))
                    command = f"*** Begin Patch\n*** Add File: store.go\n{lines}*** End Patch\n"
                    event.update(tool_name="apply_patch", tool_input={"command": command})
                else:
                    event.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})

                def invoke(stage):
                    name = adapter.POST_EDIT_TRANSPORT if stage == "PostToolUse" else "mainframe-code-quality"
                    payload = json.dumps(dict(event, hook_event_name=stage)).encode()
                    return adapter.dispatch(name, root / "state", io.BytesIO(payload))

                with patch.object(adapter, "_load_detector", side_effect=detector):
                    invoke("PreToolUse")
                    path.write_text(source)
                    response = invoke("PostToolUse")
                    advice = response["hookSpecificOutput"]["additionalContext"]
                    self.assertEqual(advice.count("Code review advice"), 1)
                    self.assertIn("store.go:4 — Go sql.Begin", advice)
                    self.assertIn("store.go:5 — Go sql.Query", advice)
                    self.assertNotIn("private query", advice)
                    self.assertIsNone(invoke("PostToolUse"))
                    self.assertIsNone(invoke("Stop"))

    def test_another_editors_todo_cannot_block_a_clean_edit(self):
        for adapter in (codex_hook, zcode_hook):
            with self.subTest(adapter=adapter.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                work = root / "workspace"
                work.mkdir()
                name = "mainframe-code-quality"
                quality = detector(name)
                path = work / "file.go"
                original = "package demo\nvar a = 1\n"
                clean = original.replace("1", "2")
                dirty = clean + "// TODO: finish behavior\n"
                path.write_text(original)

                def invoke(who, event, op="edit"):
                    data = dict(session_id="shared" if adapter is codex_hook else who,
                                cwd=str(work), tool_use_id=op, hook_event_name=event)
                    if adapter is codex_hook:
                        body = "-var a = 1\n+var a = 2" if who == "a" else " var a = 2\n+// TODO: finish behavior"
                        command = f"*** Begin Patch\n*** Update File: file.go\n@@\n{body}\n*** End Patch\n"
                        data.update(tool_name="apply_patch", agent_id=who, tool_input={"command": command})
                    elif who == "a":
                        data.update(tool_name="Edit", tool_input={"file_path": str(path),
                                    "old_string": "1", "new_string": "2"},
                                    tool_response=dict(originalFile=original, oldString="1", newString="2",
                                                       replaceAll=False, filePath=str(path)))
                    else:
                        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": dirty},
                                    tool_response={"userModified": who == "user"})
                    if who == "stale":
                        data["tool_response"] = {"originalFile": original + "// TODO: finish behavior\n"}
                    if who == "aliases":
                        data["toolResponse"] = {"userModified": True}
                    if who == "conflict":
                        data["tool_response"] = {"filePath": "other.go"}
                    return adapter.dispatch(name, root / "state", io.BytesIO(json.dumps(data).encode()))

                with patch.object(adapter, "_load_detector", return_value=quality):
                    invoke("a", "PreToolUse")
                    path.write_text(clean)
                    invoke("b", "PreToolUse")
                    invoke("user", "PreToolUse")
                    if adapter is zcode_hook:
                        invoke("stale", "PreToolUse")
                        invoke("conflict", "PreToolUse")
                        invoke("aliases", "PreToolUse")
                    path.write_text(dirty)
                    self.assertNotIn("TODO", str(invoke("a", "PostToolUse")))
                    self.assertIsNone(invoke("a", "SubagentStop" if adapter is codex_hook else "Stop"))
                    self.assertIn("TODO", str(invoke("b", "PostToolUse")))
                    self.assertEqual(invoke("b", "Stop")["decision"], "block")
                    if adapter is zcode_hook:
                        self.assertIsNone(invoke("user", "PostToolUse"))
                        self.assertIsNone(invoke("user", "Stop"))
                        for who in ("stale", "conflict", "aliases"):
                            self.assertNotIn("TODO", str(invoke(who, "PostToolUse")))
                            self.assertIsNone(invoke(who, "Stop"))

    def test_module_hint_reaches_both_pre_edit_transports_once(self):
        for adapter in (codex_hook, zcode_hook):
            with self.subTest(adapter=adapter.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                work = root / "workspace"
                (work / "orders").mkdir(parents=True)
                (work / "orders/mod.rs").write_text("private_body")
                detectors = root / "detectors"
                detectors.mkdir()
                name = "mainframe-code-quality"
                (detectors / (name + ".py")).write_bytes((ROOT / "hooks" / (name + ".py")).read_bytes())
                for target, (content, *_) in quality_support(ROOT, root).items():
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(content)
                event = dict(session_id="test", tool_use_id="add", cwd=str(work), hook_event_name="PreToolUse")
                if adapter is codex_hook:
                    command = "*** Begin Patch\n*** Add File: orders.rs\n+fn a() {}\n*** End Patch\n"
                    event.update(tool_name="apply_patch", tool_input={"command": command})
                else:
                    event.update(tool_name="Write", tool_input={"file_path": str(work / "orders.rs"),
                                                               "content": "fn a() {}"})
                def invoke():
                    return adapter.dispatch(name, root / "state", io.BytesIO(json.dumps(event).encode()))
                with patch.object(adapter, "ROOT", root):
                    output = invoke()["hookSpecificOutput"]
                    self.assertIn("orders/mod.rs", output["additionalContext"])
                    self.assertNotIn("private_body", str(output))
                    self.assertNotIn("permissionDecision", output)
                    self.assertIsNone(invoke())

    def test_growth_reaches_both_post_edit_transports_once(self):
        for adapter in (codex_hook, zcode_hook):
            with self.subTest(adapter=adapter.__name__), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                state = root / "state"
                work = root / "workspace"
                work.mkdir()
                path = work / "ServiceTest.java"
                path.write_text("// existing\n" * 800)
                detectors = root / "detectors"
                detectors.mkdir()
                name = "mainframe-code-quality"
                (detectors / (name + ".py")).write_bytes((ROOT / "hooks" / (name + ".py")).read_bytes())
                for target, (content, *_) in quality_support(ROOT, root).items():
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(content)

                def invoke(hook, event):
                    return adapter.dispatch(hook, state, io.BytesIO(json.dumps(event).encode()))

                with patch.object(adapter, "ROOT", root):
                    for i in (1, 2):
                        added = f"// change {i}\n" * 100
                        content = path.read_text() + added
                        event = {"session_id": "session", "cwd": str(work), "tool_use_id": str(i),
                                 "hook_event_name": "PreToolUse"}
                        if adapter is codex_hook:
                            command = (f"*** Begin Patch\n*** Update File: {path.name}\n@@\n"
                                       + "".join("+" + line for line in added.splitlines(True)) + "*** End Patch\n")
                            event.update(tool_name="apply_patch", tool_input={"command": command})
                        else:
                            event.update(tool_name="Write", tool_input={"file_path": str(path), "content": content})
                        self.assertIsNone(invoke(name, event))
                        path.write_text(content)
                        event.update(hook_event_name="PostToolUse", tool_response={"ok": True})
                        result = invoke(adapter.POST_EDIT_TRANSPORT, event)
                        if i == 1:
                            self.assertIsNone(result)
                    output = result["hookSpecificOutput"]
                    self.assertIn("assertions", output["additionalContext"])
                    self.assertIn("800 -> 1000", output["additionalContext"])
                    self.assertNotIn("permissionDecision", output)
                    self.assertIsNone(invoke(adapter.POST_EDIT_TRANSPORT, event))
                    self.assertIsNone(invoke(name, {"hook_event_name": "Stop", "session_id": "session",
                                                     "cwd": str(work)}))

    def test_fallow_guidance_and_locus_survive_three_channel_delivery(self):
        fallow = detector("mainframe-fallow-quality")
        with tempfile.TemporaryDirectory(prefix="mainframe-fallow-context-") as temporary:
            root = Path(temporary)
            path = "/".join(["feature_segment" * 5] * 4 + ["worker.ts"])
            report = {"kind": "audit", "complexity": {"findings": [
                {"path": path, "line": line, "name": "handler", "cyclomatic": 32, "introduced": True}
                for line in range(15, 21)
            ]}}
            note = fallow.build_advisory(report, root, [path])
            self.assertIsNotNone(note)
            quality = detector("mainframe-code-quality")
            growth = quality._growth_advisory([
                quality.GrowthFinding(root / path, "TypeScript function", "handler", 15, 100, 101),
            ], root)
            messages = (growth.ljust(470), note,
                        detector("mainframe-commit-checkpoint").MESSAGE)
            data = dict(hook_event_name="PostToolUse", tool_name="apply_patch", session_id="s", tool_use_id="op")
            with (
                patch.object(codex_hook, "_dispatch_quality", return_value=codex_hook._context("PostToolUse", messages[0])),
                patch.object(codex_hook, "_dispatch_fallow", return_value=codex_hook._context("PostToolUse", messages[1])),
                patch.object(codex_hook, "_dispatch_checkpoint", return_value=codex_hook._context("PostToolUse", messages[2])),
            ):
                output = codex_hook.dispatch(codex_hook.POST_EDIT_TRANSPORT, root / "state",
                                             io.BytesIO(json.dumps(data).encode()))
            native = zcode_hook._combine_post_edit([
                zcode_hook._native_output("PostToolUse", "additionalContext", message) for message in messages
            ])
            for output in (output, native):
                context = output["hookSpecificOutput"]["additionalContext"]
                for required in ("non-blocking", "Verify findings before acting", "in-scope", "configured issue route",
                                 "worker.ts:15", "handler", "100 -> 101", "cyclomatic 32", "Commit checkpoint"):
                    self.assertIn(required, context)
                self.assertLessEqual(len(context), 1600)
                self.assertLessEqual(len(json.dumps(output, ensure_ascii=True, separators=(",", ":")).encode()) + 1, 8192)
                self.assertNotIn("decision", output)

    def test_completion_keeps_repair_protection_through_native_encoding(self):
        quality = detector("mainframe-code-quality")
        with tempfile.TemporaryDirectory(prefix="mainframe-hook-context-") as temporary:
            root = Path(temporary)
            workspace, state = root / "workspace", root / "state"
            for directory in ("feature_segment" * 5, "каталог" * 10):
                with self.subTest(directory=directory), patch.object(quality, "_python_findings", return_value=[]):
                    parent = workspace.joinpath(*([directory] * 3))
                    parent.mkdir(parents=True)
                    paths = [parent / f"worker_{index}.py" for index in range(6)]
                    for path in paths:
                        path.write_text("value = 1\n")
                    quality.capture_before(directory, workspace, "edit", paths, state_root=state)
                    for path in paths:
                        path.write_text("# TODO: finish the implementation\nvalue = 1\n")
                    quality.record_after(directory, workspace, "edit", state_root=state)
                    result = quality.check_completion(directory, workspace, state_root=state)
                    self.assertIsNotNone(result.block_reason)
                    outputs = (
                        codex_hook._bound_output({"decision": "block", "reason": result.block_reason}),
                        zcode_hook._stop_block(result.block_reason),
                    )
                    for output in outputs:
                        message = output["reason"]
                        for required in ("introduced in this execution scope", "underlying implementation",
                                         "verification", "Do not remove a marker", "suppress a diagnostic"):
                            self.assertIn(required, message)
                        self.assertIn("worker_0.py:1", message)
                        self.assertLessEqual(len(message), 1600)
                        self.assertLessEqual(len(json.dumps(output, ensure_ascii=True, separators=(",", ":")).encode()) + 1, 8192)


if __name__ == "__main__":
    unittest.main()
