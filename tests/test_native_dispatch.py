"""Full Desktop installation with an explicitly trusted local hook build."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from installer import runtime
from installer.shared import QUALITY_RULES
from installer.codex import Codex, CURRENT_DESKTOP_RUNTIME as CODEX
from installer.zcode import ZCode, CURRENT_DESKTOP_RUNTIME as ZCODE, hook_registration, TODO_HOOK
from installer.core import Conflict, digest, encode_json, transact

ROOT = Path(__file__).resolve().parents[1]
BINARY = os.environ.get("MAINFRAME_TEST_NATIVE_BINARY")


def run(cmd, data, **options):
    return subprocess.run(cmd, input=json.dumps(data).encode(), capture_output=True,
                          check=True, timeout=5, **options).stdout


class NativeDispatchTests(unittest.TestCase):
    metric_pins = ("function_metrics_sha256", "js_function_metrics_sha256", "ts_function_metrics_sha256",
                   "tsx_function_metrics_sha256", "rust_function_metrics_sha256", "php_function_metrics_sha256",
                   "java_function_metrics_sha256", "kotlin_function_metrics_sha256")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home = base / "home with 'quotes'"
        self.root = base / "source"
        for name in ("LICENSES", "installer", "agents", "commands", "instructions", "skills", "hooks", "plugins"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__", "native-hooks-release.json"))
        for name in ("shared/credentials/mainframe-secret", "shared/credentials/credentials-index.template.md",
                     ".gitignore", "install.py", "ADAPTATION.example.json", "native/mainframe-hooks/Cargo.toml"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, self.root / name)
        self.binary = base / "build"
        if BINARY:
            shutil.copy(BINARY, self.binary)
        else:
            self.binary.write_text('#!/bin/sh\ncase "$1" in\n--check-dispatch) echo dispatch-v1;;\n'
                                   'dispatch) echo accelerated;;\n*) exit 1;;\nesac\n')
        self.binary.chmod(0o700)
        self.checksum = digest(self.binary.read_bytes())

    def adapter(self, product):
        cls, version = (Codex, CODEX) if product == 'codex' else (ZCode, ZCODE)
        adapter = cls(self.root, self.home, version=version, surface="desktop")
        self.addCleanup(adapter.clean_event_state)
        return adapter

    def apply(self, adapter, **options):
        changes, report = adapter.plan(instructions_reviewed=True, **options)
        transact(changes, adapter.journal, adapter.allowed)
        return report

    def test_delivery(self):
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.adapter(product)
                self.apply(adapter)
                self.assertFalse(any(k.endswith("function_metrics_sha256") for k in adapter.receipt()))
                build = (self.binary, self.checksum)
                report = self.apply(adapter, dispatch_build=build)
                if product == "codex":
                    self.assertIn("mainframe-todo-limits", str(report["dispatch_activation"]))
                self.assertEqual(adapter.plan()[1]["changes"], [])
                receipt = adapter.receipt()
                self.assertEqual(receipt["dispatch_sha256"], self.checksum)
                for pin in self.metric_pins:
                    self.assertEqual(receipt.get(pin), self.checksum if BINARY else None)
                binary = adapter.hooks / ("mainframe-hooks-" + self.checksum)
                self.assertEqual(binary.read_bytes(), self.binary.read_bytes())
                self.assertEqual(binary.stat().st_mode & 0o777, 0o700)
                self.assertEqual(adapter.plan_todo()[1]["changes"], [])
                guard, danger = self.check_callbacks(product, adapter, receipt, binary)
                if product == "zcode":
                    config = json.loads(adapter.config.read_bytes())
                    config["hooks"]["events"]["PreToolUse"][0]["hooks"][0]["enabled"] = False
                    adapter.config.write_text(json.dumps(config))
                report = self.apply(adapter, python_hooks=True)
                if product == "codex":
                    self.assertIn("mainframe-todo-limits", str(report["dispatch_activation"]))
                self.assertFalse(binary.exists())
                self.assertNotIn("dispatch_sha256", adapter.receipt())
                self.assertFalse(any(k.endswith("function_metrics_sha256") for k in adapter.receipt()))
                if product == "zcode":
                    self.assertFalse(adapter.receipt()["hook_groups"]["PreToolUse"][0]["hooks"][0]["enabled"])
                self.assertIn(b"deny", run(guard, danger))
                self.apply(adapter, dispatch_build=build)
                self.apply(adapter, remove=True)
                self.assertFalse(binary.exists())
                self.assertEqual(run(guard, danger), b"")

    def check_callbacks(self, product, adapter, receipt, binary):
        todo = next(h for g in receipt["hook_groups"]["PreToolUse"] for h in g["hooks"]
                    if "mainframe-todo-limits" in str(h))
        command = shlex.split(todo["command"]) if product == "codex" else [todo["command"], *todo["args"]]
        self.assertIn(self.checksum, str(command))
        tool, args = (("apply_patch", "*** Begin Patch\n*** Update File: README.md\n*** End Patch")
                      if product == "codex" else ("Edit", {"file_path": "README.md"}))
        event = dict(tool_name=tool, tool_input=args, hook_event_name="PreToolUse", cwd=str(self.home))
        self.assertEqual(run(command, event), b"" if BINARY else b"accelerated\n")
        shell = receipt["hook_groups"]["PreToolUse"][0]["hooks"][0]
        guard = shlex.split(shell["command"]) if product == "codex" else [shell["command"], *shell["args"]]
        self.assertIn(self.checksum, str(guard))
        danger = dict(event, tool_name="Bash", tool_input={"command": "mainframe-secret get SYNTHETIC"})
        if BINARY:
            self.assertIn(b"deny", run(guard, danger))
        marker = adapter.hooks / ".disabled-mainframe-todo-limits"
        marker.touch()
        self.assertEqual(run(command, event), b"")
        marker.unlink()
        binary.rename(binary.with_suffix(".missing"))
        self.assertIn(b"deny", run(guard, danger))
        binary.with_suffix(".missing").rename(binary)
        binary.write_bytes(b"#!/bin/sh\necho untrusted\n")
        self.assertIn(b"deny", run(guard, danger))
        with self.assertRaises(Conflict):
            adapter.plan()
        binary.write_bytes(self.binary.read_bytes())
        return guard, danger

    def quality_commands(self, adapter, product):
        groups = adapter.receipt()["hook_groups"]

        def command(event):
            hook = next(h for group in groups[event] for h in group["hooks"]
                        if any(key in str(h) for key in ("mainframe-code-quality", "mainframe-post-edit")))
            return shlex.split(hook["command"]) if product == "codex" else [hook["command"], *hook["args"]]

        return command

    def test_database_companions_in_registered_desktop_callbacks(self):
        cases = {
            "pair.py": ("".join(
                f"def {name}(data):\n    value = data.strip().lower()\n    if not value:\n"
                "        raise ValueError('empty')\n    parts = value.split('-')\n"
                "    prefix = parts[0].strip()\n    return prefix + ':' + str(len(parts))\n"
                for name in ("left", "right")) + "# padding\n" * 400, "matching bodies at 1/8"),
            "drain.ts": ("let queue = [...items];\nwhile (queue.length) { consume(queue[0]); "
                         "queue = queue.slice(1); }\n", "Node memory:"),
            "sample.ts": ("import { Pool } from 'pg';\nconst pool = new Pool();\n"
                          "async function load() { return await pool.query('SELECT id FROM items "
                          "ORDER BY random() LIMIT 1'); }\n", "DB sampling:"),
            "page.py": ('import sqlite3\ndb = sqlite3.connect(path)\n'
                        'rows = db.execute("SELECT id FROM items ORDER BY id LIMIT 25 OFFSET 10000").fetchall()\n',
                        "DB pagination:"),
            "group.py": ("class Handler:\n" + "".join(
                f"    def run{i}(self, n):\n        self.{field} += n\n        return self.{field}\n"
                for i, field in enumerate(["first"] * 4 + ["second"] * 4)), "Python structure:"),
            "group.ts": ("class Handler {\n" + "".join(
                f"run{i}() {{\nthis.{field}++;\nthis.{field} += 2;\n}}\n"
                for i, field in enumerate(["first"] * 4 + ["second"] * 4)) + "}\n", "Object structure:"),
            "wait.go": ('package service\nimport "context"\nfunc run(ctx context.Context) {\n'
                        'child, _ := context.WithCancel(ctx); work(child)\n}\n', "Go resilience:"),
            "gate.ts": ("import Queue from 'p-queue';\nconst queue = new Queue({concurrency: 2});\n"
                        "queue.add(fetch(url));\n", "Node dispatch:"),
            "cpu.ts": ("const ids = [...input]; ids.map(id => ids.indexOf(id));\n", "Node CPU:"),
            "read.rs": ("fn read(path: &str) { for line in std::fs::read_to_string(path)?.lines() "
                        "{ consume(line); } }\n", "Rust memory:"),
            "fetch.ts": ("await Promise.all(urls.map(url => fetch(url)));\n", "Node concurrency:"),
            "acquire.rs": ("async fn run(pool: &sqlx::PgPool) { let a = pool.acquire().await?; "
                           "let b = pool.acquire().await?; }\n", "Rust concurrency:"),
            "fetch.py": ("import asyncio, asyncpg\nasync def run(pool: asyncpg.Pool, keys):\n"
                         "    await asyncio.gather(*(pool.fetchrow(sql, k) for k in keys))\n",
                         "Python concurrency:"),
            "send.go": ('package service\nimport "net/http"\nfunc run(urls []string) {\n'
                        'for _, url := range urls { go http.Get(url) }\n}\n', "Go concurrency:"),
            "store.py": ("import sqlite3\nsqlite3.connect(path)\n", "Python DB resource:"),
            "store.ts": ("import { Pool } from 'pg';\nconst pool = new Pool();\n"
                         "async function load() { await pool.connect(); }\n", "Node DB resource:"),
            "store.rs": ("async fn run(pool: &sqlx::PgPool) -> Result<(), Error> {\n"
                         "let _ = pool.begin().await?;\nOk(())\n}\n", "Rust DB resource:"),
            "Store.java": ("import java.sql.DriverManager;\nclass Store { void open() throws Exception {\n"
                           "DriverManager.getConnection(url);\n} }\n", "JDBC DB resource:"),
            "store.kt": ("import java.sql.DriverManager\nfun open() {\n"
                         "DriverManager.getConnection(url)\n}\n", "JDBC DB resource:"),
            "store.php": ("<?php\nfunction load(PDO $db) { $db->beginTransaction(); sleep(2); }\n",
                          "PDO DB wait:"),
        }
        with patch.object(runtime, "_managed_python", side_effect=AssertionError("install Semgrep before tests")):
            self.assertTrue(runtime.ensure(self.home, ("semgrep",))["ready"])
        for product in ("codex", "zcode"):
            adapter = self.adapter(product)
            # Exercise the same bridge with and without native metrics
            # in the respective CI jobs.
            if BINARY:
                self.apply(adapter, dispatch_build=(self.binary, self.checksum))
            else:
                self.apply(adapter)
            command = self.quality_commands(adapter, product)
            work = self.home / product
            work.mkdir()
            env = dict(os.environ, HOME=str(self.home), PYTHONPATH="")
            for name, (source, label) in cases.items():
                with self.subTest(product=product, file=name):
                    path = work / name
                    data = dict(session_id="test", tool_use_id=name, cwd=str(work))
                    if product == "codex":
                        change = (f"*** Begin Patch\n*** Add File: {name}\n"
                                  + "".join("+" + line for line in source.splitlines(True)) + "*** End Patch\n")
                        data.update(tool_name="apply_patch", tool_input={"command": change})
                    else:
                        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})
                    run(command("PreToolUse"), dict(data, hook_event_name="PreToolUse"), cwd=work, env=env)
                    path.write_text(source)
                    response = ({"filePath": str(path), "originalFile": None, "content": source, "type": "create"}
                                if product == "zcode" else {"ok": True})
                    post = dict(data, hook_event_name="PostToolUse", tool_response=response)
                    out = run(command("PostToolUse"), post, cwd=work, env=env)
                    self.assertNotIn(b"Native edit attribution failed", out)
                    self.assertEqual(out.count(label.encode()), 1, out)
                    self.assertFalse(run(command("PostToolUse"), post, cwd=work, env=env))
                    self.assertFalse(run(command("Stop"), dict(data, hook_event_name="Stop"), cwd=work, env=env))

    def test_go_read_rules_ship_with_standard_desktop_callbacks(self):
        # Prepare the real shared shim, then remove Semgrep from the caller's PATH.
        with patch.object(runtime, "_managed_python", side_effect=AssertionError("install Semgrep before tests")):
            self.assertTrue(runtime.ensure(self.home, ("semgrep",))["ready"])
        self.assertTrue(runtime._check_analyzer("semgrep", runtime.runtime_bin(self.home) / "semgrep"))
        clean_path = os.pathsep.join(folder for folder in os.defpath.split(os.pathsep)
                                     if not shutil.which("semgrep", path=folder))
        environment = dict(os.environ, PATH=clean_path or str(self.home), HOME=str(self.home), PYTHONPATH="")
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.adapter(product)
                self.apply(adapter)
                command = self.quality_commands(adapter, product)
                project = self.home / ("project-" + product)
                project.mkdir()
                path = project / "store.go"
                source = (
                    'package store\nimport ("context"; "database/sql"; "net/http"; "sync")\n'
                    'func work(db *sql.DB, ids []int) {\n'
                    '  for _, id := range ids {\n'
                    '    db.QueryRow("SELECT name FROM customers WHERE id = ?", id).Scan(&name)\n'
                    '  }\n'
                    '  _, _ = db.Begin()\n}\n'
                    'func fetch(ctx context.Context, db *sql.DB, url string) error {\n'
                    '  tx, err := db.BeginTx(ctx, nil)\n  if err != nil { return err }\n'
                    '  defer tx.Rollback()\n'
                    '  resp, err := http.Get(url)\n  if err != nil { return err }\n'
                    '  defer resp.Body.Close()\n  return tx.Commit()\n}\n'
                    'func refresh(mu *sync.Mutex, url string) error {\n'
                    '  mu.Lock()\n  defer mu.Unlock()\n'
                    '  resp, err := http.Get(url)\n  if err != nil { return err }\n'
                    '  return resp.Body.Close()\n}\n'
                )
                data = dict(session_id="test", tool_use_id="add", cwd=str(project))
                if product == "codex":
                    patch_text = ("*** Begin Patch\n*** Add File: store.go\n"
                                  + "".join("+" + line for line in source.splitlines(True))
                                  + "*** End Patch\n")
                    data.update(tool_name="apply_patch", tool_input={"command": patch_text})
                else:
                    data.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})
                run(command("PreToolUse"), dict(data, hook_event_name="PreToolUse"), cwd=project, env=environment)
                path.write_text(source)
                post = dict(data, hook_event_name="PostToolUse", tool_response={"ok": True})
                result = json.loads(run(command("PostToolUse"), post, cwd=project, env=environment))
                advice = result["hookSpecificOutput"]["additionalContext"]
                self.assertIn("store.go:5 — Go sql.QueryRow: per-item", advice)
                self.assertIn("store.go:7 — Go sql.Begin:", advice)
                self.assertIn("store.go:13 — Go open transaction:", advice)
                self.assertIn("store.go:21 — Go held lock:", advice)
                self.assertEqual(advice.count("Code review advice (non-blocking)"), 1)
                self.assertNotIn("customers", advice)
                self.assertFalse(run(command("PostToolUse"), post, cwd=project, env=environment))
                self.assertFalse(run(command("Stop"), dict(data, hook_event_name="Stop"), cwd=project, env=environment))
                companion = adapter.hooks / "detectors/quality/go_database.py"
                self.assertEqual(adapter.receipt()["files"][str(companion)]["component"],
                                 "hooks.mainframe-code-quality")
                self.assertEqual(adapter.plan()[1]["changes"], [])
                companion.write_bytes(b"# user changes\n")
                with self.assertRaises(Conflict):
                    adapter.plan()
                self.assertEqual(companion.read_bytes(), b"# user changes\n")

    @unittest.skipUnless(BINARY, "requires the compiled hook CLI")
    def test_go_growth_in_registered_edit_callbacks(self):
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.adapter(product)
                self.apply(adapter, dispatch_build=(self.binary, self.checksum))
                command = self.quality_commands(adapter, product)
                workspace = self.home / "project"
                workspace.mkdir(exist_ok=True)
                path = workspace / "service.go"

                def edit(i, size, receiver="s"):
                    body = f"package p\nfunc ({receiver} *Store[T]) Sync() {{\n" + "\tprintln(1)\n" * (size - 2) + "}\n"
                    data = dict(session_id="test", tool_use_id=str(i), cwd=str(workspace))
                    if product == "codex":
                        patch_text = ("*** Begin Patch\n*** Update File: service.go\n@@\n"
                                      + "".join("-" + line for line in path.read_text().splitlines(True))
                                      + "".join("+" + line for line in body.splitlines(True)) + "*** End Patch\n")
                        data.update(tool_name="apply_patch", tool_input={"command": patch_text})
                    else:
                        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": body})
                    pre = run(command("PreToolUse"), dict(data, hook_event_name="PreToolUse"), cwd=workspace)
                    if i == 5:
                        self.assertIn(b"Go function growth review was unavailable", pre)
                    elif i == 1 and not shutil.which("gofmt"):
                        self.assertIn(b"gofmt syntax", pre)
                    else:
                        self.assertFalse(pre)
                    for state in adapter.event_state.rglob("*.json"):
                        self.assertNotIn(b"Store.Sync", state.read_bytes())
                    path.write_text(body)
                    return run(command("PostToolUse"), dict(data, hook_event_name="PostToolUse",
                                                           tool_response={"ok": True}), cwd=workspace)

                path.write_text("package p\n")
                self.assertFalse(edit(1, 100))
                first = edit(2, 101)
                self.assertIn(b"Store.Sync", first)
                self.assertIn(b"100 -> 101", first)
                self.assertNotIn(b"permissionDecision", first)
                self.assertFalse(edit(3, 140, "renamed"))
                self.assertIn(b"101 -> 141", edit(4, 141))
                binary = adapter.hooks / ("mainframe-hooks-" + self.checksum)
                binary.write_bytes(self.binary.read_bytes() + b"bad")
                self.assertFalse(edit(5, 181))
                self.assertIn(b"400", edit(6, 401))

    @unittest.skipUnless(BINARY, "requires the compiled hook CLI")
    def test_react_growth_in_registered_edit_callbacks(self):
        self.check_growth("View.tsx", b"Panel", "export const Panel = React.memo((p: Props) => {",
                          "    return <div/>;", "});")

    @unittest.skipUnless(BINARY, "requires the compiled hook CLI")
    def test_rust_growth_in_registered_edit_callbacks(self):
        self.check_growth("lib.rs", b"Store::refresh", "impl Store {\n    pub async fn refresh(&self) {",
                          "    finish();", "    }\n}")

    @unittest.skipUnless(BINARY, "requires the compiled hook CLI")
    def test_php_growth_in_registered_edit_callbacks(self):
        self.check_growth("component.php", b"Catalog::render", "<?php\ntrait Catalog {\npublic function render() {",
                          "    ?><b><?= $title ?></b><?php", "}\n}")
        self.check_growth("view.phtml", b"paintView", "<section><?php function paintView() {",
                          "    ?><?= $title ?><?php", "} ?></section>")

    @unittest.skipUnless(BINARY, "requires the compiled hook CLI")
    def test_jvm_growth_in_registered_edit_callbacks(self):
        self.check_growth("Store.java", b"Store.load(String)",
                          "class Store {\nvoid load(int id) {}\nvoid load(String id) {", "    finish();", "}\n}")
        self.check_growth("Store.kt", b"Store.String::load(Int)",
                          "class Store {\nfun Int.load(id: Int) {}\nsuspend fun String.load(id: Int) {",
                          "    finish()", "}\n}")
        self.check_growth("build.gradle.kts", b"configureProject()",
                          "fun configureProject() {", "    finish()", "}")

    def check_growth(self, filename, binding, header, anchor, footer, *, build=None, line="    paint();", tips=()):
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.adapter(product)
                self.apply(adapter, dispatch_build=build or (self.binary, self.checksum))
                command = self.quality_commands(adapter, product)
                workspace = self.home / product / filename.replace(".", "-")
                workspace.mkdir(parents=True)
                path = workspace / filename

                def body(size):
                    return header + "\n" + (line + "\n") * (size - 3) + f"{anchor}\n{footer}\n"

                def edit(i, size):
                    before, after = path.read_text(), body(size)
                    data = dict(session_id=filename, tool_use_id=str(i), cwd=str(workspace))
                    if product == "codex":
                        patch_text = (f"*** Begin Patch\n*** Update File: {filename}\n@@\n"
                                      + f"+{line}\n" * (after.count("\n") - before.count("\n"))
                                      + f" {anchor}\n*** End Patch\n")
                        data.update(tool_name="apply_patch", tool_input={"command": patch_text})
                    else:
                        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": after})
                    pre = run(command("PreToolUse"), dict(data, hook_event_name="PreToolUse"), cwd=workspace)
                    self.assertNotIn(b"function growth review was unavailable", pre)
                    path.write_text(after)
                    response = ({"ok": True} if product == "codex" else
                                dict(type="update", filePath=str(path), originalFile=before, content=after))
                    post = run(command("PostToolUse"), dict(data, hook_event_name="PostToolUse",
                                                           tool_response=response), cwd=workspace)
                    self.assertNotIn(b"permissionDecision", post)
                    self.assertNotIn(b"function growth review was unavailable", post)
                    return post

                path.write_text(body(100))
                first = edit(1, 101)
                self.assertIn(binding, first)
                for tip in tips:
                    self.assertIn(tip, first)
                self.assertEqual(first.count(b"100 -> 101"), 1)
                self.assertNotIn(b"Code structure review", edit(2, 140))
                self.assertIn(b"101 -> 141", edit(3, 141))
                stop = dict(session_id=filename, cwd=str(workspace), hook_event_name="Stop")
                self.assertFalse(run(command("Stop"), stop, cwd=workspace))
                for state in adapter.event_state.rglob("*.json"):
                    self.assertNotIn(binding, state.read_bytes())

    def test_retained_go_only_build_skips_other_languages(self):
        adapter = self.adapter("codex")
        self.binary.write_text(
            '#!/bin/sh\ncase "$1 $2" in\n'
            '"--check-dispatch codex") echo dispatch-v1;;\n'
            '"functions-v1 go") printf \'[["F",2,1]]\';;\n'
            '*) exit 1;;\nesac\n')
        checksum = digest(self.binary.read_bytes())
        self.apply(adapter, dispatch_build=(self.binary, checksum))
        self.assertEqual(adapter.plan()[1]["changes"], [])
        self.assertEqual(adapter.receipt()["function_metrics_sha256"], checksum)
        companion = adapter.hooks / "detectors/function_metrics.py"
        spec = importlib.util.spec_from_file_location("metrics", companion)
        transport = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(transport)
        self.assertEqual(transport.resolve({"js", "ts", "tsx", "rust", "php", "java", "kotlin"}), {})
        self.assertEqual(set(transport.resolve({"ts", "go"})), {"go"})

    def test_optional_probe_timeout_keeps_dispatch(self):
        adapter = self.adapter("codex")
        original = subprocess.run

        def probe(command, **kwargs):
            if "functions-v1" in command:
                raise subprocess.TimeoutExpired(command, 5)
            return original(command, **kwargs)

        with patch("installer.native_dispatch.subprocess.run", side_effect=probe):
            self.apply(adapter, dispatch_build=(self.binary, self.checksum))
        self.assertEqual(adapter.receipt()["dispatch_sha256"], self.checksum)
        self.assertFalse(any(k.endswith("function_metrics_sha256") for k in adapter.receipt()))

    def test_reject_unverified_build(self):
        adapter = self.adapter("codex")
        for checksum in ("", "a" * 64):
            with self.assertRaises(Conflict):
                adapter.plan(dispatch_build=(self.binary, checksum))
        self.assertFalse(adapter.receipt_path.exists())
        self.binary.write_text("#!/bin/sh\necho obsolete\n")
        with self.assertRaisesRegex(Conflict, "Rebuild"):
            adapter.plan(dispatch_build=(self.binary, digest(self.binary.read_bytes())))

    def installer(self):
        spec = importlib.util.spec_from_file_location("install_fixture", self.root / "install.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        return cli

    def test_installer_entrypoint(self):
        cli = self.installer()
        flags = ["--native-hooks-binary", str(self.binary), "--native-hooks-sha256", self.checksum]
        # On 4.2 these flags intentionally require an existing installation.
        for product, version in (("codex", CODEX), ("zcode", "4.1.2.11125")):
            options = ["--home", str(self.home), "--surface", "desktop", "--runtime-version", version]

            def invoke(action, *extra):
                with patch("sys.stdout", new_callable=io.StringIO) as out:
                    self.assertEqual(cli.main([product, action, *options, *extra]), 0)
                    return json.loads(out.getvalue())

            with (self.subTest(product=product), patch.object(Path, "cwd", return_value=self.root),
                  patch.object(cli, "ensure_runtime", return_value={"ready": True}) as provision,
                  patch.object(cli, "runtime_status", return_value={"ready": True})):
                for bad in (flags[:2], [*flags, "--python-hooks"], [*flags, "--todo"]):
                    with patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
                        invoke("plan", *bad)
                self.assertEqual(invoke("plan", *flags)["dispatch_sha256"], self.checksum)
                provision.assert_not_called()
                self.assertFalse(self.adapter(product).receipt_path.exists())
                self.assertTrue(invoke("apply", *flags)["applied"])
                self.assertTrue(invoke("verify")["structure_matches"])
                self.assertTrue(invoke("apply", "--python-hooks")["applied"])
                self.assertTrue(invoke("verify")["structure_matches"])

    def test_zcode_scoped_upgrade_of_legacy_todo_preserves_toggle(self):
        adapter = self.adapter("zcode")
        self.apply(adapter)
        for path in (adapter.config, adapter.receipt_path):
            doc = json.loads(path.read_bytes())
            events = doc["hook_groups"] if path == adapter.receipt_path else doc["hooks"]["events"]
            todo = next(h for group in events["PreToolUse"] for h in group["hooks"] if TODO_HOOK in h["args"])
            todo["args"][1] = todo["args"][1].replace('${3:+$3:}$PATH', '$3:$PATH')
            if path == adapter.config:
                todo["enabled"] = False
            path.write_text(json.dumps(doc))
        transact(adapter.plan_todo()[0], adapter.journal, adapter.allowed)
        self.assertEqual(adapter.plan_todo()[1]["changes"], [])
        groups = json.loads(adapter.config.read_bytes())["hooks"]["events"]["PreToolUse"]
        callback, = [h for group in groups for h in group["hooks"] if TODO_HOOK in h["args"]]
        self.assertFalse(callback["enabled"])
        self.assertNotIn('PATH="$3:$PATH"', callback["args"][1])

    def test_zcode_420_explicit_dispatch_stays_scoped_across_full_updates(self):
        from installer.runtime import CODE_QUALITY_TOOLS, FALLOW_TOOLS
        cli = self.installer()
        adapter = self.adapter("zcode")
        options = ["--surface", "desktop", "--runtime-version", "4.2.0.11320", "--home", str(self.home)]
        flags = ["--native-hooks-binary", str(self.binary), "--native-hooks-sha256", self.checksum]

        def invoke(action, *extra, fails=False):
            args = ["zcode", action, *options, *extra]
            with (patch.object(Path, "cwd", return_value=self.root),
                  patch.object(cli, "ensure_runtime", return_value={"ready": True}) as provision,
                  patch.object(cli, "runtime_status", return_value={"ready": True}) as status,
                  patch("sys.stdout", new_callable=io.StringIO) as out):
                if fails:
                    with self.assertRaises(Conflict):
                        cli.main(args)
                    provision.assert_not_called()
                    return
                self.assertEqual(cli.main(args), 0)
                expected = provision if action == "apply" else status
                expected.assert_called_once_with(self.home, CODE_QUALITY_TOOLS + FALLOW_TOOLS)
                return json.loads(out.getvalue())

        invoke("plan", *flags, fails=True)
        adapter.version = "4.1.2.11125"
        self.apply(adapter)
        adapter.version = "4.2.0.11320"
        self.apply(adapter)
        # First scoped upgrade from a receipt predating the quality companions.
        metrics = adapter.hooks / "detectors/function_metrics.py"
        rules = adapter.hooks / "detectors/quality/go_database.py"
        companions = [metrics, *(adapter.hooks / "detectors" / name for name in QUALITY_RULES)]
        previous = adapter.receipt()
        for companion in companions:
            del previous["files"][str(companion)]
        previous["directories"].remove(str(rules.parent))
        adapter.receipt_path.write_text(json.dumps(previous))
        for companion in companions:
            invoke("plan", *flags, fails=True)  # Existing unowned support must be preserved.
            companion.unlink()
        rules.parent.rmdir()
        doc = json.loads(adapter.config.read_bytes())
        events = doc["hooks"]["events"]
        events["PreToolUse"][0]["hooks"][0]["enabled"] = False
        events["SessionStart"].append({"matcher": "resume", "hooks": [{"command": "custom"}]})
        adapter.config.write_text(json.dumps(doc))
        role = next(adapter.agents.glob("*.md"))
        original = role.read_bytes()
        role.write_text("custom role")
        invoke("plan", fails=True)
        detector = self.root / "hooks/mainframe-code-quality.py"
        detector.write_bytes(detector.read_bytes() + b"\n")
        handoff = invoke("apply", *flags)["native_acceptance"]
        self.assertIn(str(rules.parent), adapter.receipt()["directories"])
        for name in QUALITY_RULES:
            path = adapter.hooks / "detectors" / name
            self.assertEqual(path.read_bytes(), (self.root / "hooks" / name).read_bytes())
            self.assertTrue(adapter.receipt()["files"][str(path)]["owned"])
        for event in ("Bash", "TODO", "Stop", "Edit", "Fallow"):
            self.assertIn(event, handoff)
        self.assertEqual((adapter.hooks / "detectors" / detector.name).read_bytes(), detector.read_bytes())
        self.assertTrue(invoke("verify", *flags)["scoped_update_matches"])
        self.assertEqual(adapter.receipt()["dispatch_sha256"], self.checksum)
        for pin in self.metric_pins:
            self.assertEqual(adapter.receipt().get(pin), self.checksum if BINARY else None)
        self.assertFalse(adapter.receipt()["hook_groups"]["PreToolUse"][0]["hooks"][0]["enabled"])
        self.assertEqual(role.read_text(), "custom role")
        role.write_bytes(original)
        adapter.version = ZCODE
        options[3] = adapter.version
        self.apply(adapter)
        self.assertFalse(adapter.plan()[0])
        self.assertEqual(adapter.receipt()["dispatch_sha256"], self.checksum)
        for pin in self.metric_pins:
            self.assertEqual(adapter.receipt().get(pin), self.checksum if BINARY else None)
        role.write_text("custom role")
        adapter.index.rename(adapter.index.with_suffix(".saved"))
        options[3] = "4.10.0.1"
        rollback = invoke("apply", "--python-hooks")
        self.assertIn("compatibility_warning", rollback)
        self.assertIn("/reload", rollback["reload_option"])
        self.assertTrue(invoke("verify", "--python-hooks")["scoped_update_matches"])
        self.assertFalse(adapter.index.exists())
        self.assertNotIn("dispatch_sha256", adapter.receipt())
        self.assertFalse(any(k.endswith("function_metrics_sha256") for k in adapter.receipt()))
        self.assertEqual(json.loads(adapter.config.read_bytes()), doc)
        self.assertEqual(role.read_text(), "custom role")
        events["PreToolUse"].append(events["PreToolUse"][0])
        adapter.config.write_text(json.dumps(doc))
        invoke("plan", *flags, fails=True)

    def test_codex_split_upgrade_keeps_indices_and_runs_fast_and_blocking_paths(self):
        adapter = self.adapter("codex")
        adapter.version = "0.159.2"
        self.apply(adapter)
        adapter.version = "0.173.0-alpha.4.1"
        self.apply(adapter)
        path = adapter.codex / "hooks.json"
        original = path.read_bytes()
        adapter.version = "0.177.1"
        report = self.apply(adapter, dispatch_build=(self.binary, self.checksum))
        accelerated = path.read_bytes()
        for version in (CODEX, "0.200.0-alpha.10.2"):
            adapter.version = version
            self.apply(adapter)
            self.assertEqual(adapter.receipt()["dispatch_sha256"], self.checksum)
            self.assertEqual(path.read_bytes(), accelerated)
        groups = json.loads(path.read_bytes())["hooks"]
        self.assertIn("mainframe-pre-shell", report["dispatch_activation"]["callbacks"]["PreToolUse"])
        self.assertEqual(len(groups["PreToolUse"][0]["hooks"]), 2)
        self.assertEqual(len(groups["PostToolUse"][0]["hooks"]), 2)
        spawn = groups["PostToolUse"][-1]
        self.assertEqual(spawn["matcher"], "^collaborationspawn_agent$")
        self.assertIn(self.checksum, spawn["hooks"][0]["command"])
        if BINARY:
            event = dict(tool_name="collaborationspawn_agent", hook_event_name="PostToolUse",
                         session_id="caller", turn_id="turn", tool_use_id="call", cwd=str(self.home),
                         tool_input={"task_name": "demo"}, tool_response='{"task_name":"/root/demo"}')
            callback = shlex.split(spawn["hooks"][0]["command"])
            self.assertIn(b"additionalContext", run(callback, event))
            self.assertFalse(run(callback, event))
            marker = self.home / "interpreter-used"
            spy = self.home / "spy"
            spy.write_text(f'#!/bin/sh\ntouch {shlex.quote(str(marker))}\nexec {shlex.quote(sys.executable)} "$@"\n')
            spy.chmod(0o700)
            for hook in groups["PreToolUse"][0]["hooks"]:
                command = shlex.split(hook["command"])
                command[5] = str(spy)
                event = dict(tool_name="Bash", tool_input={"command": "git status"}, hook_event_name="PreToolUse")
                self.assertEqual(run(command, event), b"")
                self.assertFalse(marker.exists())
            command = shlex.split(groups["PreToolUse"][0]["hooks"][0]["command"])
            command[5] = str(spy)
            event["tool_input"]["command"] = "git reset --hard"
            self.assertIn(b"deny", run(command, event))
            self.assertTrue(marker.exists())
        self.apply(adapter, python_hooks=True)
        restored = json.loads(path.read_bytes())
        # The runtime upgrade adds exactly one registration even without acceleration.
        reminder = restored["hooks"]["PostToolUse"].pop()
        self.assertEqual(reminder["matcher"], spawn["matcher"])
        self.assertEqual(reminder["hooks"], next(
            group["hooks"] for group in restored["hooks"]["PostToolUse"] if group["matcher"] == "^Bash$"
        ))
        self.assertEqual(encode_json(restored), original)

    def test_zcode_fallback_does_not_add_the_worktree_to_path(self):
        adapter = self.adapter("zcode")
        self.apply(adapter)
        fake_git = self.home / "git"
        fake_git.write_text("#!/bin/sh\ntouch unexpected-git\n")
        fake_git.chmod(0o700)
        event = dict(hook_event_name="PreToolUse", tool_name="Write", cwd=str(self.home),
                     tool_input={"file_path": ".docs/todos/sample.md", "content": "incomplete"})
        for options in ({}, {"dispatch_build": (self.binary, self.checksum)}):
            if options:
                self.apply(adapter, **options)
                # The native callback must also fall back safely without a binary.
                if not BINARY:
                    (adapter.hooks / ("mainframe-hooks-" + self.checksum)).unlink()
            callback = next(h for g in adapter.receipt()["hook_groups"]["PreToolUse"]
                            for h in g["hooks"] if TODO_HOOK in h.get("args", []))
            result = run([callback["command"], *callback["args"]], event, cwd=self.home)
            self.assertFalse((self.home / "unexpected-git").exists())
            self.assertIn(b"deny", result)

    def test_native_migration_preserves_foreign_todo(self):
        for product in ("codex", "zcode"):
            with self.subTest(product=product):
                adapter = self.adapter(product)
                if product == "codex":
                    path = adapter.codex / "hooks.json"
                    document = {"hooks": {"PreToolUse": [adapter.todo_group()]}}
                else:
                    path = adapter.config
                    todo = hook_registration(adapter.hooks, TODO_HOOK, adapter.event_state)
                    document = {"hooks": {"events": {"PreToolUse": [{"matcher": "Write|Edit", "hooks": [todo]}]}}}
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(document))
                self.apply(adapter)
                existing = path.read_bytes()
                with self.assertRaises(Conflict):
                    adapter.plan(dispatch_build=(self.binary, self.checksum))
                self.assertEqual(existing, path.read_bytes())
