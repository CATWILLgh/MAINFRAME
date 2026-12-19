"""Compare native dispatch with the installed Python bridge and observe delegation."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[3]
BEFORE = "mainframe-before-shell"
SHELL = "mainframe-pre-shell"
SKILL = "mainframe-skill-reminder"
FALLOW = "mainframe-fallow-quality"
TODO = "mainframe-todo-limits"
DESTRUCTIVE = "mainframe-destructive-operations"


def pack(data):
    return json.dumps(data, ensure_ascii=True).encode("ascii")


class Layout:
    def __init__(self, binary, root, product):
        self.binary = binary
        self.product = product
        self.home = root / ("." + product)
        self.bridge = self.home / "mainframe/hooks/bridge.py"
        self.detectors = self.bridge.parent / "detectors"
        self.detectors.mkdir(parents=True)
        (self.detectors / "quality").mkdir()
        for source in (ROOT / "hooks/quality").glob("*.py"):
            shutil.copyfile(source, self.detectors / "quality" / source.name)
        shutil.copyfile(ROOT / "installer" / (product + "_hook.py"), self.bridge)
        for source in (ROOT / "hooks").glob("*.py"):
            shutil.copyfile(source, self.detectors / source.name)
        for source, destination in (
            ("codex_skill_reminder.py", "skill_reminder.py"),
            ("skill_profiles.py", "skill_profiles.py"),
        ):
            shutil.copyfile(ROOT / "installer" / source, self.bridge.with_name(destination))
        self.project = root / "project"
        self.project.mkdir()
        (self.project / "README.md").write_text("Before\n")
        (self.project / ".docs/todos").mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("GIT_", "PYTHON"))}
        self.env.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "init", "-q"], cwd=self.project, env=self.env, check=True)
        self.states = root / "states"
        self.cases = 0

        self.calls = root / "calls"
        self.spy = root / "python-spy"
        self.spy.write_text(
            "#!/bin/sh\n"
            f"echo called >> {shlex.quote(str(self.calls))}\n"
            f"exec {shlex.quote(sys.executable)} \"$@\"\n"
        )
        self.spy.chmod(0o700)

    def invoke(self, command, payload):
        result = subprocess.run(command, input=payload, capture_output=True, timeout=10,
                                cwd=self.project, env=self.env)
        assert (result.returncode, result.stderr) == (0, b""), (
            command, result.returncode, result.stderr,
        )
        return result.stdout

    def event(self, tool, inputs, event="PreToolUse", **metadata):
        return {
            "hook_event_name": event,
            "tool_name": tool,
            "tool_input": inputs,
            "cwd": str(self.project),
            "session_id": "dispatch-fixture",
            "tool_use_id": "fixture",
            **metadata,
        }

    def bash(self, command, **metadata):
        return self.event("Bash", {"command": command}, **metadata)

    def patch(self, body, **metadata):
        return self.event("apply_patch", {"patch": "*** Begin Patch\n" + body + "*** End Patch\n"}, **metadata)

    def python(self, hook, state, flags=()):
        return [sys.executable, "-B", self.bridge, hook, state, *flags]

    def native(self, hook, state, flags=()):
        return [self.binary, "dispatch", self.product, self.spy, self.bridge, hook, state, *flags]

    def compare(self, name, hook, data, *, delegated=None, expected=None, flags=(), seed_root=False):
        self.cases += 1
        name = f"{self.product} {hook}: {name}"
        payload = data if isinstance(data, bytes) else pack(data)
        reference_state = self.states / str(self.cases) / "reference"
        native_state = reference_state.with_name("native")
        if seed_root:
            seed = pack(self.event("", {}, "SessionStart", source="startup"))
            expires = time.time() + 60
            for state in (reference_state, native_state):
                assert self.invoke(self.python(DESTRUCTIVE, state), seed) == b"", name
                assert (state / "events.sqlite3").is_file(), name
                with closing(sqlite3.connect(state / "events.sqlite3")) as database, database:
                    database.execute("UPDATE roots SET expires = ?", (expires,))
        reference = self.invoke(self.python(hook, reference_state, flags), payload)
        if expected is not None:
            canonical = json.dumps(json.loads(reference), ensure_ascii=False) if reference else ""
            assert ((expected in canonical) if expected else not canonical), (name, reference)
        self.calls.write_text("")
        actual = self.invoke(self.native(hook, native_state, flags), payload)
        assert actual == reference, (name, actual, reference)
        if delegated is not None:
            expected_calls = ["called"] if delegated else []
            assert self.calls.read_text().splitlines() == expected_calls, name
        if delegated is False:
            assert not native_state.exists() and not reference_state.exists(), name
        if seed_root:
            for state in (reference_state, native_state):
                with closing(sqlite3.connect(state / "events.sqlite3")) as database:
                    root, refreshed = database.execute("SELECT root, expires FROM roots").fetchone()
                assert root == str(self.project) and refreshed > expires, name
        return reference_state, native_state


def shell_cases(layout):
    hooks = (SHELL, BEFORE) if layout.product == "codex" else (BEFORE,)
    for hook in hooks:
        layout.compare("status is silent", hook, layout.bash("git status --short"),
                       delegated=False, expected="")
        layout.compare("plain read is silent", hook, layout.bash("cat README.md"),
                       delegated=False, expected="")
        layout.compare("secret policy blocks", hook, layout.bash("mainframe-secret get synthetic"),
                       delegated=True, expected='"permissionDecision": "deny"')
        layout.compare("nested Unicode replacement advises", hook,
                       layout.bash("bash -lc 'rg -r замена поиск .'"),
                       delegated=True, expected='"additionalContext"')
        layout.compare("destructive command blocks", hook, layout.bash("git reset --hard"),
                       delegated=True, expected='"permissionDecision": "deny"')
        layout.compare("shell operators remain ambiguous", hook, layout.bash("git status; cat README.md"),
                       delegated=True, expected="")
        layout.compare("truncated event stays silent", hook, b'{"hook_event_name":', expected="")
        layout.compare("invalid UTF-8 stays silent", hook, b"\xff", expected="")
    for name, command, expected in (
        ("status with paths", "git status --short -- src README.md", ""),
        ("diff with paths", "git diff --cached --stat -- src/main.rs", ""),
        ("recent commits", "git log -n 5 --oneline", ""),
        ("list files", "rg --files src tests", ""),
    ):
        layout.compare(name, BEFORE, layout.bash(command), delegated=False, expected=expected)
    for name, command, expected in (
        ("replacement option after files", "rg --files -nr foo .", '"additionalContext"'),
        ("command after paths", "git diff -- src && git reset --hard", '"permissionDecision": "deny"'),
        ("quoted path", "git status -- 'README.md'", ""),
        ("stdin is not a guard option", "git reset --hard < -h", '"permissionDecision": "deny"'),
        ("comment preserves direct output", "mainframe-secret get FIXTURE # note", '"permissionDecision": "deny"'),
        ("skipped continuation", "false &&\n git reset --hard", ""),
        ("quoted document", "cat <<'DOC' | wc -l\nrg -r value foo\nDOC", ""),
    ):
        layout.compare(name, BEFORE, layout.bash(command), delegated=True, expected=expected)
    if layout.product == "zcode":
        camel = {"hookEventName": "PreToolUse", "toolName": "Bash",
                 "toolInput": {"command": "mainframe-secret get synthetic"}}
        layout.compare("camelCase denial", BEFORE, camel,
                       delegated=True, expected='"permissionDecision": "deny"')
        layout.compare("conflicting aliases stay silent", BEFORE, {**camel, "tool_name": "Read"},
                       expected="")
        layout.compare("a captured session root retains the bridge", BEFORE,
                       layout.bash("git status --short"), delegated=True, expected="", seed_root=True)
        layout.compare("file listing still refreshes captured root", BEFORE,
                       layout.bash("rg --files src"), delegated=True, expected="", seed_root=True)
    else:
        layout.compare("cwd override keeps neutral status cheap", SHELL,
                       layout.bash("git status --short", cwd=str(layout.project / ".docs")),
                       delegated=False, expected="", flags=("--tool-cwd-override",))
        layout.compare("cwd override reaches nested destructive check", SHELL,
                       layout.bash("bash -lc 'rm -rf ..'", cwd=str(layout.project / ".docs")),
                       delegated=True, expected="recursive rm targets the active project root",
                       flags=("--tool-cwd-override",))


def skill_cases(layout):
    def install_skill(root, name):
        path = root / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"---\nname: {name}\ndescription: Synthetic fixture\n---\n")

    install_skill(layout.home / "skills", "mainframe-curl-requests")
    for skill, command, expected in (
        ("mainframe-k3s", "kubectl rollout restart deployment/web", "user route"),
        ("mainframe-infrastructure", "git push origin stage", "auto-deploy"),
        ("mainframe-testing", "glab ci retry 321", "mainframe-testing"),
    ):
        install_skill(layout.home / "skills", skill)
        layout.compare(skill, BEFORE, layout.bash(command), delegated=True, expected=expected)
    install_skill(layout.home / "skills", "mainframe-secrets")
    layout.compare("combined wrapper and consumer", BEFORE,
                   layout.bash("mainframe-secret run TOKEN -- curl https://example.invalid/status"),
                   delegated=True, expected="mainframe-curl-requests")
    request = layout.bash("curl https://example.invalid/status")
    for hook in (SKILL, BEFORE):
        layout.compare("operation advice", hook, request, delegated=True,
                       expected="mainframe-curl-requests")
    for event in ("PreToolUse", "PostToolUse"):
        layout.compare(f"{event} status is silent", SKILL,
                       layout.bash("git status --short", event=event, tool_response={"exit_code": 0}),
                       delegated=False, expected="")
    layout.compare("pre-tool plain read is silent", SKILL, layout.bash("cat README.md"),
                   delegated=False, expected="")
    layout.compare("file listing retains post-tool read handling", SKILL,
                   layout.bash("rg --files src", event="PostToolUse", tool_response={"exit_code": 0}),
                   delegated=True, expected="")
    post_read = layout.bash("cat README.md", event="PostToolUse", tool_response={"exit_code": 0})
    layout.compare("post-tool read without attribution", SKILL, post_read,
                   delegated=True, expected="")

    install_skill(layout.project / ".agents/skills", "example-engineering")
    (layout.project / "AGENTS.md").write_text("Use example-engineering for substantive changes.\n")
    transcript = layout.home / "sessions" / "fixture.jsonl"
    transcript.parent.mkdir()
    transcript.write_bytes(pack({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "exec",
            "arguments": "await tools.exec_command(" + json.dumps({
                "cmd": "cat README.md",
                "workdir": str(layout.project),
            }) + ")",
        },
    }) + b"\n")
    layout.compare("attributed read advises the project method", SKILL,
                   {**post_read, "transcript_path": str(transcript)},
                   delegated=True, expected="example-engineering")


def edit_cases(layout):
    if layout.product == "codex":
        readme = layout.patch("*** Update File: README.md\n@@\n-Before\n+After\n")
        for hook in (TODO, FALLOW):
            layout.compare("plain documentation update", hook, readme, delegated=False, expected="")
        for flag in ("review_only", "tool_target_is_remote"):
            states = layout.compare(flag + " leaves no receipt", FALLOW,
                                    layout.patch("*** Add File: example.ts\n+export const n = 1;\n", **{flag: True}),
                                    expected="")
            assert not any(state.exists() for state in states)
        layout.compare("remote patch ignores local note", TODO,
                       layout.patch("*** Add File: .docs/todos/fixture.md\n+incomplete\n", tool_target_is_remote=True),
                       expected="")
        layout.compare("local review still checks TODO", TODO,
                       layout.patch("*** Add File: .docs/todos/fixture.md\n+incomplete\n", review_only=True),
                       expected='"permissionDecision": "deny"')
        states = layout.compare("TypeScript addition captures pre-edit state", FALLOW,
                                layout.patch("*** Add File: example.ts\n+export const n = 1;\n"),
                                delegated=True, expected="")
        records = []
        for state in states:
            with closing(sqlite3.connect(state / "events.sqlite3")) as database:
                records.append(database.execute("SELECT id FROM events ORDER BY id").fetchall())
        assert len(records[0]) == 1 and records[0] == records[1], records

        layout.compare("relative note under .docs is still checked", TODO,
                       layout.patch("*** Add File: todos/fixture.md\n+incomplete\n",
                                    cwd=str(layout.project / ".docs")),
                       delegated=True, expected='"permissionDecision": "deny"')
        nested = layout.project / "nested"
        subprocess.run(["git", "init", "-q", str(nested)], env=layout.env, check=True)
        (nested / ".docs").mkdir()
        for owner in (nested, layout.project):
            layout.compare("intercepted patch checks " + owner.name, TODO,
                           layout.patch(f"*** Add File: {owner}/.docs/todo\n+invalid\n",
                                        cwd=str(nested), workspace_cwd=str(layout.project),
                                        parent_tool_use_id="parent"),
                           delegated=True, expected='"permissionDecision": "deny"')
    else:
        readme = layout.event("Edit", {"file_path": "README.md", "old_string": "Before", "new_string": "After"})
        layout.compare("plain documentation update", TODO, readme, delegated=False, expected="")
        layout.compare("camelCase note edit is still checked", TODO, {
            "hookEventName": "PreToolUse", "toolName": "Write",
            "toolInput": {"filePath": "todos/fixture.md", "content": "incomplete"},
            "cwd": str(layout.project / ".docs"),
        }, delegated=True, expected='"permissionDecision": "deny"')


def boundary_cases(layout):
    status = layout.bash("git status --short")
    secret = layout.bash("mainframe-secret get synthetic")
    marker = layout.bridge.with_name(".disabled-" + BEFORE)
    marker.touch()
    layout.compare("disabled transport is neutral", BEFORE, secret, delegated=False, expected="")
    marker.unlink()

    detector = layout.detectors / "mainframe-secret-access.py"
    original = detector.read_bytes()
    replacement = b"def decision_reason(command):\n    return 'Installed policy changed.'\n"
    detector.write_bytes(replacement.ljust(len(original)))
    layout.compare("same-length changed detector wins over the shortcut", BEFORE,
                   status, delegated=True, expected="Installed policy changed.")
    detector.write_bytes(original)

    original = layout.bridge.read_bytes()
    replacement = b"print('installed bridge changed')\n"
    layout.bridge.write_bytes(replacement.ljust(len(original)))
    layout.calls.write_text("")
    expected = layout.invoke(layout.python(BEFORE, layout.states / "changed-reference"), pack(status))
    actual = layout.invoke(layout.native(BEFORE, layout.states / "changed-native"), pack(status))
    assert actual == expected == b"installed bridge changed\n"
    assert layout.calls.read_text().splitlines() == ["called"]
    layout.bridge.write_bytes(original)

    # Replace the interpreter with an echo process so decoding, truncation,
    # and incomplete writes are detectable independently of Python's parser.
    layout.spy.write_text("#!/bin/sh\nexec /bin/cat\n")
    raw = pack(secret).decode("ascii").encode("utf-16").ljust(262_144, b" ")
    assert layout.invoke(layout.native(BEFORE, layout.states / "echo"), raw) == raw, (
        layout.product, "fallback changed the original bytes",
    )
    # Python-only callbacks have their own input limits above the shell limit.
    large = pack(layout.event("Edit", {"content": "x" * 300_000}, "PostToolUse"))
    hooks = ["mainframe-post-edit", "mainframe-code-quality", "mainframe-commit-checkpoint", FALLOW, TODO]
    for hook in hooks:
        assert layout.invoke(layout.native(hook, layout.states / "echo"), large) == large, (
            layout.product, hook, "oversized shell limit applied to an edit",
        )


def main(binary):
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        total = 0
        for product in ("codex", "zcode"):
            layout = Layout(binary, root / product, product)
            shell_cases(layout)
            if product == "codex":
                skill_cases(layout)
            edit_cases(layout)
            boundary_cases(layout)
            total += layout.cases
    print(f"{total} dispatch cases matched byte-for-byte, with process and fallback boundary checks.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: dispatch.py PATH_TO_MAINFRAME_HOOKS")
    main(Path(sys.argv[1]).resolve())
