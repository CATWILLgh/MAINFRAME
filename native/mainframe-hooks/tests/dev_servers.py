"""Exercise the actual registered callbacks against isolated Git worktrees and TCP listeners."""

from contextlib import contextmanager, ExitStack
import hashlib
import json
from pathlib import Path
import re
import selectors
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from installer.dev_servers import _registration


@contextmanager
def serve(directory):
    child = subprocess.Popen(
        [sys.executable, "-u", "-m", "http.server", "0", "--bind", "127.0.0.1"],
        cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            assert selector.select(5), "temporary listener failed to start in five seconds"
        line = child.stdout.readline()
        match = re.search(r" port (\d+) ", line)
        assert match, "temporary listener did not report its assigned port"
        yield int(match[1])
    finally:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=3)
        child.stdout.close()
        child.stderr.close()


def git(directory, *args):
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                   cwd=directory, capture_output=True, check=True, timeout=5)


def check(binary, directory):
    installed = directory / "mainframe-dev-servers"
    shutil.copy(binary, installed)
    checksum = hashlib.sha256(installed.read_bytes()).hexdigest()
    commands = {}
    for product in ("codex", "zcode"):
        handler = _registration(product, installed, checksum)["hooks"][0]
        commands[product] = (shlex.split(handler["command"]) if product == "codex" else
                             [handler["command"], *handler["args"]])

    def send(product, cwd, payload):
        run = subprocess.run(commands[product], input=payload, cwd=cwd,
                             text=True, capture_output=True, check=True, timeout=3)
        assert not run.stderr
        return run.stdout

    def invoke(product, cwd, source="compact", event="SessionStart", reported=None, session="test-session"):
        body = {"hook_event_name": event, "cwd": str(reported or cwd),
                "source": source, "session_id": session}
        stdout = send(product, cwd, json.dumps(body))
        if not stdout:
            return ""
        output = json.loads(stdout)
        extra = output["hookSpecificOutput"]
        assert set(output) == {"hookSpecificOutput"}
        assert set(extra) == {"hookEventName", "additionalContext"}
        assert extra["hookEventName"] == "SessionStart"
        message = extra["additionalContext"]
        assert len(message.encode()) <= 224 and "\n" not in message and str(cwd) not in message
        return message

    project = directory / "checkout"
    project.mkdir()
    git(project, "init", "-q")
    git(project, "commit", "-q", "--allow-empty", "-m", "fixture")
    sibling = directory / "second worktree"
    git(project, "worktree", "add", "-q", "--detach", str(sibling), "HEAD")
    frontend = project / "frontend"
    backend = project / "backend"
    frontend.mkdir()
    backend.mkdir()
    with ExitStack() as live:
        web_port = live.enter_context(serve(frontend))
        foreign_port = live.enter_context(serve(sibling))
        with serve(backend) as api_port:
            for product in commands:
                hint = invoke(product, backend)
                assert f"frontend Python http.server TCP {web_port}" in hint
                assert f"backend Python http.server TCP {api_port}" in hint
                assert f"TCP {foreign_port}" not in hint
                assert hint == invoke(product, backend, "resume")
                other = invoke(product, sibling)
                assert f"TCP {foreign_port}" in other and f"TCP {web_port}" not in other
                assert not invoke(product, directory)
                assert not invoke(product, project, reported=sibling)
                assert not invoke(product, project, reported=".")
                assert not invoke(product, project, session="")
                assert not send(product, project, '{"hook_event_name":')
                assert not invoke(product, project, session="x" * 65_536)
                for source in ("startup", "clear", "fork"):
                    assert not invoke(product, project, source)
                for event in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SubagentStart"):
                    assert not invoke(product, project, event=event)
        for product in commands:
            hint = invoke(product, project)
            assert f"TCP {web_port}" in hint and f"TCP {api_port}" not in hint
            samples = []
            for _ in range(12):
                start = time.monotonic()
                assert invoke(product, project) == hint
                samples.append(1000 * (time.monotonic() - start))
            print(f"{product}: 12 registered callbacks, median {sorted(samples)[6]:.1f} ms, "
                  f"max {max(samples):.1f} ms, {len(hint.encode())} bytes of context")
    for product in commands:
        assert not invoke(product, project)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: dev_servers.py PATH_TO_MAINFRAME_HOOKS")
    with tempfile.TemporaryDirectory() as temporary:
        check(Path(sys.argv[1]).resolve(), Path(temporary).resolve())
