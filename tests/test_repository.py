import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "ADAPTATION.example.json"

def load_manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def markdown_files():
    roots = [
        ROOT / "README.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / "THIRD_PARTY_NOTICES.md",
        ROOT / "SECURITY.md",
        ROOT / "AGENTS.md",
        ROOT / "CLAUDE.md",
        ROOT / "ADAPT-MAINFRAME.md",
    ]
    for directory in ("docs/installation", "instructions", "skills", "agents", "commands", "hooks"):
        roots.extend((ROOT / directory).rglob("*.md"))
    roots.extend((ROOT / "docs").glob("*.md"))
    return sorted(set(roots))


def prose_without_fenced_code(text):
    lines = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            lines.append(line)
    return re.sub(r"`[^`\n]*`", "", "\n".join(lines))


class RepositoryContractTests(unittest.TestCase):
    def test_skill_reminder_matrix_covers_the_delivered_skill_inventory(self):
        matrix = (ROOT / "hooks/skill-reminder-routing.md").read_text(encoding="utf-8")
        rows = matrix.split("## Per-skill candidates\n", 1)[1].split("\n## ", 1)[0]
        self.assertCountEqual(re.findall(r"^\| `([^`]+)` \|", rows, re.M),
                              load_manifest()["components"]["skills"])

    def test_retired_products_have_no_installation_entrypoint(self):
        for product in ("cline", "minimax"):
            with self.subTest(product=product):
                result = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "install.py"), product, "plan"],
                    cwd=ROOT, text=True, capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"invalid choice: {product!r}", result.stderr)

    def test_manifest_uses_the_supported_state_model(self):
        manifest = load_manifest()
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(
            manifest["delivery_values"], ["pending", "installed", "unsupported"]
        )
        self.assertEqual(manifest["verification_values"], ["pending", "passed"])
        self.assertNotIn("status_values", manifest)
        self.assertNotIn("mainframe_root", manifest)

        for group in manifest["components"].values():
            for component in group.values():
                self.assertEqual(
                    set(component), {"source", "delivery", "verification"}
                )
                self.assertEqual(component["delivery"], "pending")
                self.assertEqual(component["verification"], "pending")

    def test_manifest_matches_the_delivered_component_inventory(self):
        components = load_manifest()["components"]
        self.assertEqual(set(components), {
            "shared", "instructions", "skills", "agents", "commands", "hooks",
            "mcp", "plugins", "runtime", "settings",
        })
        self.assertEqual(
            components["shared"],
            {
                "credentials": {
                    "source": "shared/credentials/mainframe-secret",
                    "delivery": "pending",
                    "verification": "pending",
                }
            },
        )
        self.assertEqual(
            {name: row["source"] for name, row in components["plugins"].items()},
            {
                "activity-analytics": "plugins/dsh/activity-analytics",
                "message-time": "plugins/dsh/message-time",
                "secrets-vault": "plugins/dsh/secrets-vault",
                "session-collaboration": "plugins/dsh/session-collaboration",
            },
        )
        for group in ("mcp", "runtime", "settings"):
            self.assertEqual(components[group], {}, group)

    def test_manifest_inventory_matches_files_on_disk(self):
        actual = {
            "instructions": {
                path.stem: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "instructions").glob("*.md")
            },
            "skills": {
                path.name: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "skills").iterdir() if path.is_dir()
            },
            "agents": {
                path.stem: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "agents").glob("*.md")
            },
            "commands": {
                path.stem: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "commands").glob("*.md")
            },
            "hooks": {
                path.stem: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "hooks").iterdir() if path.suffix in {".py", ".rs"}
            },
            "plugins": {
                path.name: path.relative_to(ROOT).as_posix()
                for path in (ROOT / "plugins/dsh").iterdir()
                if path.is_dir()
                # Retained development source, deliberately deferred from delivery.
                and path.name != "workspace-transfer-safe"
            },
        }
        components = load_manifest()["components"]
        for group, sources in actual.items():
            self.assertEqual(
                {name: row["source"] for name, row in components[group].items()},
                sources, group,
            )
        for source in actual["skills"].values():
            self.assertTrue((ROOT / source / "SKILL.md").is_file(), source)

    def test_every_manifest_source_exists_inside_the_repository(self):
        components = load_manifest()["components"]
        sources = []
        for group in components.values():
            for component in group.values():
                if isinstance(component, dict) and "source" in component:
                    sources.append(component["source"])

        self.assertEqual(len(sources), 61, "unexpected payload identity count")
        self.assertEqual(len(sources), len(set(sources)), "duplicate payload source")

        forbidden = {
            "README.md",
            "CONTRIBUTING.md",
            "SECURITY.md",
            "AGENTS.md",
            "CLAUDE.md",
            "ADAPT-MAINFRAME.md",
        }
        for source in sources:
            with self.subTest(source=source):
                path = (ROOT / source).resolve()
                self.assertTrue(path.is_relative_to(ROOT.resolve()))
                self.assertTrue(path.exists())
                self.assertNotIn(source, forbidden)
                self.assertFalse(source.startswith(("docs/", "tests/", ".github/")))

    def test_bootstrap_source_paths_resolve(self):
        bootstrap = (ROOT / "ADAPT-MAINFRAME.md").read_text(encoding="utf-8")
        _, heading, body = bootstrap.partition("\n## Establish the source and target\n")
        self.assertTrue(heading, "Bootstrap source requirements are missing.")
        requirements = body.partition("\n## ")[0]
        for reference in re.findall(r"`([\w./-]+)`", requirements):
            if "/" not in reference and "." not in reference:
                continue
            with self.subTest(reference=reference):
                relative = Path(reference)
                self.assertFalse(relative.is_absolute(), reference)
                path = (ROOT / relative).resolve()
                self.assertTrue(path.is_relative_to(ROOT) and path.exists(), reference)

    def test_readme_compatibility_versions_match_adapters(self):
        from installer import codex, zcode
        from installer.desktop import CODEX, ZCODE

        versions = {
            "Codex Desktop": ([CODEX.minimum, codex.CURRENT_DESKTOP_RUNTIME], codex.SKILL_DELIVERY_DESKTOP_RUNTIMES),
            "Codex CLI": ([codex.KNOWN_RUNTIME], set()),
            "ZCode Desktop": ([ZCODE.minimum, zcode.CURRENT_DESKTOP_RUNTIME],
                              zcode.SINGLE_SKILL_RUNTIMES | zcode.SKILL_DELIVERY_RUNTIMES
                              | {zcode.PROJECT_HARNESS_SKILL_RUNTIME}),
        }
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.partition("\n## Where MAINFRAME installs\n")[2].partition("\n## ")[0]
        rows = [line.strip().strip("|").split("|") for line in section.splitlines()
                if line.lstrip().startswith("|")]
        for product, (expected, skill_updates) in versions.items():
            with self.subTest(product=product):
                matches = [cells[1:] for cells in rows if cells[0].strip().startswith(f"[{product}](")]
                self.assertEqual(len(matches), 1, f"README.md must list {product} once.")
                full_delivery, other_paths = matches[0]
                self.assertEqual(re.findall(r"`([^`]+)`", full_delivery), expected,
                                 "README.md full delivery version differs from the adapter.")
                for version in re.findall(r"`([^`]+)`", other_paths):
                    self.assertIn(version, skill_updates, "README.md lists an unsupported skill update version.")

    def test_local_markdown_links_resolve(self):
        pattern = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
        failures = []
        for document in markdown_files():
            text = prose_without_fenced_code(document.read_text(encoding="utf-8"))
            for raw_target in pattern.findall(text):
                target = raw_target.strip()
                if target.startswith("<") and ">" in target:
                    target = target[1 : target.index(">")]
                else:
                    target = target.split(maxsplit=1)[0]
                target = unquote(target.split("#", maxsplit=1)[0])
                if not target or target.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (document.parent / target).resolve()
                if not resolved.exists():
                    failures.append(f"{document.relative_to(ROOT)} -> {raw_target}")
        self.assertEqual(failures, [])

    def test_problem_recording_queue_matches_initialization_contract(self):
        command = (ROOT / "commands/mainframe-tickets-init.md").read_text()
        resource = (ROOT / "skills/mainframe-record-project-problem/references/new-queue.md").read_text()
        for identity in ("MAINFRAME ticket rules", "MAINFRAME ticket entry"):
            start, end = f"<!-- {identity}: begin -->", f"<!-- {identity}: end -->"
            def block(text):
                return text[text.index(start):text.index(end) + len(end)]
            self.assertEqual(block(command), block(resource), identity)

    def test_root_agent_files_are_product_entrypoints(self):
        self.assertEqual((ROOT / "CLAUDE.md").read_text(encoding="utf-8"), "@AGENTS.md\n")
        manifest_text = MANIFEST.read_text(encoding="utf-8")
        self.assertNotIn('"AGENTS.md"', manifest_text)
        self.assertNotIn('"CLAUDE.md"', manifest_text)
        self.assertNotIn('"docs/', manifest_text)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    unittest.main()
