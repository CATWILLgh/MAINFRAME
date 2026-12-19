"""Complete portable material, independently of native execution parity."""
import re
import tempfile
import tomllib
import unittest
from pathlib import Path

from installer.codex import Codex, READ_ONLY_ROLES
from installer.codex_skill_reminder import ROLE_SKILLS
from installer.shared import inventory, skill_resources
from installer.zcode import ZCode

ROOT = Path(__file__).resolve().parents[1]
ADAPTERS = (Codex, ZCode)


def normalized(text):
    return " ".join(text.split())


class DeliveryParityTests(unittest.TestCase):
    def test_data_checks_resolve_in_both_installed_layouts(self):
        source = inventory(ROOT)
        with tempfile.TemporaryDirectory() as directory:
            for kind in ADAPTERS:
                with self.subTest(adapter=kind.__name__):
                    adapter = kind(ROOT, Path(directory) / kind.__name__)
                    artifacts = adapter.artifacts(source, {}) if kind is Codex else adapter.artifacts(source)
                    command, = (p for p, row in artifacts.items()
                                if row[2] == "commands.mainframe-review-branch" and p.suffix == ".md")
                    link = re.search(r"\[index checks\]\(([^)#]+)#", artifacts[command][0].decode())
                    self.assertIsNotNone(link)
                    target = (command.parent / link[1]).resolve()
                    self.assertEqual(target, adapter.skills / "mainframe-testing/references/performance.md")
                    self.assertEqual(artifacts[target][2], "skills.mainframe-testing")
                    entries = [command] + [
                        adapter.skills / f"mainframe-{name}/SKILL.md"
                        for name in ("testing", "go-backend", "python-backend", "typescript-backend", "rust")
                    ]
                    for entry in entries:
                        with self.subTest(entry=entry):
                            links = re.findall(r"\]\(([^)#]+\.md)(?:#[^)]+)?\)", artifacts[entry][0].decode())
                            targets = {(entry.parent / link).resolve() for link in links}
                            for method in ("transactions.md", "provider-queues.md"):
                                target = adapter.skills / "mainframe-testing/references" / method
                                self.assertIn(target, targets)
                                self.assertEqual(artifacts[target][2], "skills.mainframe-testing")

    def test_all_codex_commands_are_explicit_with_their_own_argument_policy(self):
        source = inventory(ROOT)
        with tempfile.TemporaryDirectory(prefix="mainframe-command-prose-") as directory:
            adapter = Codex(ROOT, Path(directory))
            artifacts = adapter.command_artifacts(source)
            for name in source["components"]["commands"]:
                with self.subTest(name=name):
                    root = adapter.skills / name
                    skill = artifacts[root / "SKILL.md"][0].decode()
                    header = skill.split("---", 2)[1]
                    if name in {"todo", "mainframe-review-branch", "mainframe-review-incoming"}:
                        self.assertIn("accepts the caller's prose as arguments", header)
                        self.assertNotIn("takes no arguments", header)
                    else:
                        self.assertIn("takes no arguments", header)
                        self.assertNotIn("accepts the caller's prose as arguments", header)
                    self.assertEqual(artifacts[root / "agents/openai.yaml"][0],
                                     b"policy:\n  allow_implicit_invocation: false\n")

    def test_every_skill_resource_and_role_and_command_body_is_delivered(self):
        source = inventory(ROOT)
        resources = skill_resources(ROOT, source)
        with tempfile.TemporaryDirectory(prefix="mainframe-delivery-parity-") as directory:
            for kind in ADAPTERS:
                adapter = kind(ROOT, Path(directory) / kind.__name__)
                artifacts = adapter.artifacts(source, {}) if kind is Codex else adapter.artifacts(source)
                for name, files in resources.items():
                    with self.subTest(adapter=kind.__name__, skill=name):
                        delivered = {p: row for p, row in artifacts.items() if row[2] == "skills." + name}
                        self.assertEqual(len(files), len(delivered))
                        base = ROOT / source["components"]["skills"][name]["source"]
                        for path in files:
                            relative = path.relative_to(base if path.is_relative_to(base) else ROOT).as_posix()
                            matches = [row for p, row in delivered.items()
                                       if p.as_posix().endswith("/" + name + "/" + relative)]
                            self.assertEqual(len(matches), 1, relative)
                            expected = path.read_bytes()
                            if path.is_relative_to(base):
                                expected = expected.replace(b"{{MAINFRAME_ROOT}}", str(ROOT).encode()).replace(
                                    b"{{CREDENTIALS_INDEX}}", str(adapter.index).encode())
                            self.assertEqual(matches[0][0], expected, relative)
                            self.assertEqual(matches[0][1], path.stat().st_mode & 0o777, relative)
                for category in ("agents", "commands"):
                    for name, row in source["components"][category].items():
                        with self.subTest(adapter=kind.__name__, component=name):
                            copies = [data for path, (data, _, component, _) in artifacts.items()
                                      if component == category + "." + name and path.suffix in {".md", ".toml"}]
                            self.assertTrue(copies, name)
                            text = (ROOT / row["source"]).read_text()
                            if category == "agents":
                                method = re.search(r"^Required method: \[([^]]+)\]", text, re.M).group(1)
                                self.assertEqual(method, ROLE_SKILLS[name])
                                text = text[text.index("## Role"):]
                                if kind is Codex:
                                    raw_role, = copies
                                    role = tomllib.loads(raw_role.decode())
                                    self.assertTrue({"model", "model_reasoning_effort"}.isdisjoint(role))
                                    self.assertEqual(role.get("sandbox_mode"), "read-only" if name in READ_ONLY_ROLES else None)
                                    copies = [role["developer_instructions"].encode()]
                                else:
                                    role, = copies
                                    header, body = role.decode().split("---", 2)[1:]
                                    self.assertNotRegex(header, r"(?m)^skills:")
                                    self.assertEqual("disallowedTools:\n  - Edit\n  - Write" in header, name in READ_ONLY_ROLES)
                                    self.assertIn(f"call Skill for `{method}`", body)
                                    self.assertNotRegex(role.decode().split("---", 2)[1],
                                                        r"(?m)^(?:model|thoughtLevel):")
                                self.assertTrue(any(method in data.decode() for data in copies))
                            else:
                                text = re.sub(r"<!-- MAINFRAME OPTIONAL BLOCK: native-primary-memory.*?<!-- END MAINFRAME OPTIONAL BLOCK: native-primary-memory -->\n?", "", text, flags=re.S)
                                if kind is Codex:
                                    text = text.replace("](../skills/", "](../")
                            # Check every representation, including ZCode automation skills.
                            for data in copies:
                                self.assertTrue(normalized(text) in normalized(data.decode()), name)
