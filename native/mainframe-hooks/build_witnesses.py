"""Generate the distributed response bytes through the canonical installed layout."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def build(destination):
    root = Path(__file__).resolve().parents[2]
    hook = "mainframe-subagent-selection"
    with tempfile.TemporaryDirectory() as temporary:
        layout = Path(temporary)
        bridge = layout / "bridge.py"
        shutil.copyfile(root / "installer/codex_hook.py", bridge)
        (layout / "detectors").mkdir()
        shutil.copyfile(root / "hooks" / (hook + ".py"), layout / "detectors" / (hook + ".py"))
        for name, args in (
            ("missing-selection", {}),
            ("inherited-fork", {"model": "model-id", "reasoning_effort": "high", "fork_turns": "all"}),
        ):
            event = {"hook_event_name": "PreToolUse", "tool_name": "collaborationspawn_agent", "tool_input": args}
            result = subprocess.run(
                [sys.executable, "-B", bridge, hook, layout / "state"],
                input=json.dumps(event).encode(), capture_output=True, check=True, timeout=10,
            )
            if json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] != "deny":
                raise ValueError(f"{name} did not produce the canonical denial")
            (destination / name).write_bytes(result.stdout)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
