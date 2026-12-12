"""Render only model-facing Markdown for the pinned ZCode fixture. No live profile."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from installer.shared import _instruction, inventory
from installer.zcode import CURRENT_DESKTOP_RUNTIME, ZCode


def render():
    with tempfile.TemporaryDirectory() as temporary:
        adapter = ZCode(ROOT, Path(temporary), version=CURRENT_DESKTOP_RUNTIME)
        files = adapter.artifacts(inventory(ROOT, "zcode"))
        instructions, _ = _instruction(None, (ROOT / "instructions/global.md").read_text(), None)
        payload = {"instructions": instructions.decode()}
        for name, folder, pattern in (
            ("skills", adapter.skills, "*/SKILL.md"),
            ("agents", adapter.agents, "*.md"),
            ("commands", adapter.commands, "*.md"),
        ):
            payload[name] = {
                (path.parent.name if name == "skills" else path.stem): data.decode()
                for path, (data, *_) in files.items() if path.is_relative_to(folder)
                and path.match(str(folder / pattern))
            }
        return payload


if __name__ == "__main__":
    print(json.dumps(render()))
