"""Interleave synthetic callbacks using the adapters' actual launch commands."""
from pathlib import Path
import random
import shlex
import shutil
import statistics
import sys
import tempfile
import time

from dispatch import BEFORE, DESTRUCTIVE, FALLOW, Layout, ROOT, SHELL, SKILL, TODO, pack

sys.path.insert(0, str(ROOT))
from installer.codex import hook_command
from installer.core import digest
from installer.zcode import hook_registration


def measure(layout, checksum, label, name, event, *, active=False):
    hooks = layout.bridge.parent
    state = layout.states / ("active" if active else "empty")
    if active:
        layout.invoke(layout.python(DESTRUCTIVE, state), pack(layout.event("", {}, "SessionStart", source="startup")))
        assert (state / "events.sqlite3").is_file()

    def command(pin):
        if layout.product == "codex":
            return shlex.split(hook_command(hooks, name, state, dispatch_sha256=pin))
        hook = hook_registration(hooks, name, state, dispatch_sha256=pin)
        return [hook["command"], *hook["args"]]

    commands = [command(None), command(None), command(checksum)]
    payload = pack(event)
    reference = layout.invoke(commands[0], payload)
    samples = [[], [], []]
    rng = random.Random(72)
    for trial in range(17):
        for index in rng.sample(range(3), 3):
            start = time.perf_counter_ns()
            response = layout.invoke(commands[index], payload)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            assert response == reference, (label, index)
            if trial >= 2:
                samples[index].append(elapsed)
    def summary(times):
        low, middle, high = statistics.quantiles(times, n=4, method="inclusive")
        return f"{middle:.1f} [{low:.1f}..{high:.1f}]"
    print(layout.product, label, *(summary(row) for row in samples), flush=True)


def benchmark(binary):
    checksum = digest(binary.read_bytes())
    print("15 samples, ms median [Q1..Q3], Python A / Python A / native registration")
    for product in ("codex", "zcode"):
        with tempfile.TemporaryDirectory() as temp:
            layout = Layout(binary, Path(temp).resolve(), product)
            shutil.copy(binary, layout.bridge.parent / ("mainframe-hooks-" + checksum))
            status = layout.bash("git status --short")
            measure(layout, checksum, "combined", BEFORE, status)
            if product == "codex":
                measure(layout, checksum, "shell", SHELL, status)
                measure(layout, checksum, "reminder-pre", SKILL, status)
                post = layout.bash("git status --short", event="PostToolUse", tool_response="A" * 100000)
                measure(layout, checksum, "reminder-post-100K", SKILL, post)
                edit = layout.patch("*** Update File: README.md\n@@\n-Before\n+After\n")
                measure(layout, checksum, "Fallow", FALLOW, edit)
            else:
                measure(layout, checksum, "active-session", BEFORE, status, active=True)
                edit = layout.event("Edit", {"file_path": "README.md", "old_string": "Before", "new_string": "After"})
            measure(layout, checksum, "TODO", TODO, edit)
            measure(layout, checksum, "fallback", BEFORE, layout.bash("git status && cat README.md"))


if __name__ == "__main__":
    benchmark(Path(sys.argv[1]).resolve())
