"""Payload isolation at maintained adapter boundaries."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from installer.codex import Codex
from installer.core import Conflict, encode_json, observed, transact
from installer.shared import inventory, plan_instruction_delivery
from installer.zcode import ZCode


ROOT = Path(__file__).resolve().parents[1]
ADAPTERS = (Codex, ZCode)


class PayloadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mainframe-payload-boundary-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "source"
        self.root.mkdir()
        for name in ("LICENSES", "skills", "instructions", "agents", "commands", "hooks", "plugins"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "ADAPTATION.example.json", self.root)
        shutil.copy2(ROOT / ".gitignore", self.root)
        credentials = self.root / "shared/credentials"
        credentials.mkdir(parents=True)
        for name in ("mainframe-secret", "credentials-index.template.md"):
            shutil.copy2(ROOT / "shared/credentials" / name, credentials / name)
        self.skill = self.root / "skills/mainframe-research"
        self.home = Path(self.temp.name).resolve() / "home"
        self.home.mkdir()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              capture_output=True)

    def instruction_cli(self, product, version, home):
        def invoke(action, *extra, ok=True):
            result = subprocess.run([sys.executable, "-B", "install.py", product, action,
                                     "--surface", "desktop", "--runtime-version", version,
                                     "--home", str(home), "--instructions-only", *extra],
                                    cwd=self.root, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode == 0, ok, result.stderr or result.stdout)
            return json.loads(result.stdout) if ok else result.stderr

        return invoke

    def test_instruction_only_rejects_mixed_or_unmapped_routes(self):
        for product, action, options in (
            ("codex", "apply", ["--skill", "mainframe-sentry"]), ("zcode", "apply", ["--todo"]),
            ("codex", "apply", ["--python-hooks"]), ("zcode", "apply", ["--adopt-existing"]),
            ("dsh", "plan", []), ("codex", "uninstall", []), ("codex", "apply", ["--surface", "cli"]),
            ("codex", "plan", ["--runtime-version", "0.162.0-alpha.17.2"]),
            ("zcode", "plan", ["--runtime-version", "3.14.3.7762"]),
        ):
            with self.subTest(product=product, options=options):
                result = subprocess.run([sys.executable, "-B", "install.py", product, action, "--surface",
                                         "desktop", "--home", str(self.home), "--instructions-only", *options],
                                        cwd=ROOT, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertRegex(result.stderr, "standalone|fully mapped")
        self.assertFalse(list(self.home.iterdir()))

    def test_instruction_only_requires_current_ownership_and_evidence(self):
        adapter = Codex(self.root, self.home, surface="desktop", version="0.177.1")
        self.addCleanup(adapter.clean_event_state)
        changes, _ = adapter.plan(instructions_reviewed=True)
        transact(changes, adapter.journal, adapter.allowed)
        state = json.loads(adapter.state_path.read_bytes())
        state["components"]["instructions"]["global"]["verification"] = "passed"
        adapter.state_path.write_bytes(encode_json(state))
        self.assertFalse(plan_instruction_delivery(adapter, "codex", False)[1]["changes"])
        owner = adapter.codex / "AGENTS.md"
        owner.write_bytes(b"New user rule\n" + owner.read_bytes())
        changes, report = plan_instruction_delivery(adapter, "codex", False)
        self.assertTrue(report["instruction_review"])
        self.assertEqual({c.path for c in changes if c.needed}, {adapter.receipt_path, adapter.state_path})
        for path, data, reason in (
            (adapter.journal, b"{}", "recovery"),
            (adapter.codex / "AGENTS.override.md", b"Other owner", "shadows"),
            (adapter.receipt_path, encode_json(dict(adapter.receipt(), source=str(self.home))), "same-source"),
            (adapter.state_path, encode_json(dict(state, target={})), "matching"),
            (adapter.state_path, encode_json(dict(state, components=None)), "matching"),
        ):
            with self.subTest(reason=reason):
                original = observed(path)[0]
                path.write_bytes(data)
                with self.assertRaisesRegex(Conflict, reason):
                    plan_instruction_delivery(adapter, "codex", True)
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)

        zcode = ZCode(self.root, self.home, surface="desktop", version="4.2.0.11320")
        self.addCleanup(zcode.clean_event_state)
        zcode.zcode.mkdir(exist_ok=True)
        shutil.copyfile(self.root / "instructions/global.md", zcode.zcode / "AGENTS.md")
        changes, _ = zcode.plan(instructions_reviewed=True)
        transact(changes, zcode.journal, zcode.allowed)
        with self.assertRaisesRegex(Conflict, "managed instruction"):
            plan_instruction_delivery(zcode, "zcode", True)

    def test_instruction_only_preserves_other_components_and_user_text(self):
        shutil.copytree(ROOT / "installer", self.root / "installer", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "install.py", self.root)
        canonical = self.root / "instructions/global.md"
        for kind, version in ((Codex, "0.177.1"), (ZCode, "4.2.0.11320")):
            product = kind.__name__.lower()
            home = self.home / product
            adapter = kind(self.root, home, surface="desktop", version=version)
            self.addCleanup(adapter.clean_event_state)
            profile = home / ("." + product)
            owner = profile / ("AGENTS.override.md" if kind is Codex else "AGENTS.md")

            invoke = self.instruction_cli(product, version, home)
            with self.subTest(product=product):
                self.assertIn("existing", invoke("apply", ok=False))
                self.assertFalse(profile.exists())
                owner.parent.mkdir(parents=True)
                owner.write_bytes(b"User prefix\n")
                owner.chmod(0o640)
                changes, _ = adapter.plan(instructions_reviewed=True)
                transact(changes, adapter.journal, adapter.allowed)
                original = owner.read_bytes() + b"User suffix\n"
                owner.write_bytes(original)
                state = json.loads(adapter.state_path.read_bytes())
                row = state["components"]["instructions"]["global"]
                row["verification"] = "passed"
                adapter.state_path.write_bytes(encode_json(state))
                receipt = adapter.receipt()
                before = canonical.read_bytes()
                canonical.write_bytes(before + b"\nNew guidance.\n")
                (self.root / "hooks/mainframe-code-quality.py").write_text("# Pending hook change\n")
                def protected_files():
                    return {p: observed(p) for p in home.rglob("*")
                            if p.is_file() and p not in (owner, adapter.receipt_path, adapter.lock_path)}

                protected = protected_files()
                plan = invoke("plan")
                self.assertTrue(plan["instruction_review"])
                self.assertEqual(set(plan["components_changed"]),
                                 {"instructions.global", "ownership receipt", "adaptation state"})
                self.assertNotIn("runtime_support", plan)
                invoke("apply", ok=False)
                self.assertEqual(observed(owner), (original, 0o640))
                self.assertEqual(adapter.receipt(), receipt)
                invoke("apply", "--instructions-reviewed")
                expected = original.replace(before, canonical.read_bytes())
                self.assertEqual(observed(owner), (expected, 0o640))
                self.assertEqual(owner.read_bytes().count(b"MAINFRAME managed instructions: begin"), 1)
                self.assertTrue(invoke("verify")["scoped_update_matches"])
                self.assertEqual(invoke("plan")["file_change_count"], 0)
                receipt["instruction"] = adapter.receipt()["instruction"]
                self.assertEqual(adapter.receipt(), receipt)
                row["verification"] = "pending"
                self.assertEqual(json.loads(adapter.state_path.read_bytes()), state)
                self.assertEqual(protected_files(), protected)
                owner.write_bytes(expected.replace(b"New guidance.", b"Manual edit."))
                invoke("apply", "--instructions-reviewed", ok=False)
                self.assertIn(b"Manual edit.", owner.read_bytes())
                canonical.write_bytes(before)
                shutil.copyfile(ROOT / "hooks/mainframe-code-quality.py", self.root / "hooks/mainframe-code-quality.py")

    def artifacts(self, adapter_type):
        adapter = adapter_type(self.root, self.home)
        source = inventory(self.root)
        if adapter_type is Codex:
            return adapter.artifacts(source, {})
        return adapter.artifacts(source)

    def add_resource(self, name, data=b"private synthetic marker"):
        path = self.skill / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_only_selected_notices_accompany_each_skill(self):
        (self.root / "LICENSES/unrelated.txt").write_text("unrelated")
        (self.root / "LICENSES/REA-MIT.txt").write_bytes(b"Unmodified {{MAINFRAME_ROOT}}")
        notices = {
            "mainframe-frontend": ("Unslop-CC-BY-4.0.txt",),
            "mainframe-go-backend": ("GoAnything-MIT.txt",),
            "mainframe-leanrea": ("LeanREA-MIT.txt", "REA-MIT.txt"),
            "mainframe-rust": ("FastAnything-MIT.txt",),
        }
        for kind in ADAPTERS:
            with self.subTest(adapter=kind.__name__):
                artifacts = self.artifacts(kind)
                skills = kind(self.root, self.home).skills
                expected = {skills / skill / "LICENSES" / name: "skills." + skill
                            for skill, names in notices.items() for name in names}
                self.assertEqual({p for p in artifacts if "LICENSES" in p.parts}, set(expected))
                for skill in notices:
                    self.assertNotIn(skills / skill / "LICENSE", artifacts)
                for path, component in expected.items():
                    data, _, owner, _ = artifacts[path]
                    self.assertEqual(owner, component)
                    self.assertEqual(data, (self.root / "LICENSES" / path.name).read_bytes())

    def test_required_notice_cannot_be_missing_or_redirected(self):
        notice = self.root / "LICENSES/LeanREA-MIT.txt"
        notice.unlink()
        for kind in ADAPTERS:
            with self.assertRaises(Conflict):
                self.artifacts(kind)
            source = inventory(self.root)
            source["components"]["skills"].pop("mainframe-leanrea")
            self.assertTrue(kind(self.root, self.home).skill_artifacts(source))
        notice.symlink_to(self.root / "LICENSES/Apache-2.0.txt")
        for kind in ADAPTERS:
            with self.assertRaises(Conflict):
                self.artifacts(kind)

    def test_leanrea_skill_update_retires_only_unmodified_owned_license(self):
        for kind, version in ((Codex, "0.167.0-alpha.3.2"), (ZCode, "4.1.2.11125")):
            with self.subTest(adapter=kind.__name__):
                adapter = kind(self.root, self.home / kind.__name__, surface="desktop", version=version)
                self.addCleanup(adapter.clean_event_state)
                changes, _ = adapter.plan(instructions_reviewed=True)
                transact(changes, adapter.journal, adapter.allowed)
                package = adapter.skills / "mainframe-leanrea"
                old = package / "LICENSE"
                notice = package / "LICENSES/LeanREA-MIT.txt"
                receipt = adapter.receipt()
                receipt["files"][str(old)] = receipt["files"].pop(str(notice))
                notice.rename(old)
                adapter.receipt_path.write_bytes(encode_json(receipt))
                original = old.read_bytes()
                old.write_bytes(b"edited")
                with self.assertRaisesRegex(Conflict, "user changes"):
                    adapter.plan_skill("mainframe-leanrea")
                self.assertEqual(old.read_bytes(), b"edited")
                old.write_bytes(original)
                changes, _ = adapter.plan_skill("mainframe-leanrea")
                transact(changes, adapter.journal, adapter.allowed)
                self.assertFalse(old.exists())
                self.assertEqual(notice.read_bytes(), original)
                self.assertFalse(any(c.needed for c in adapter.plan_skill("mainframe-leanrea")[0]))
                old.write_bytes(b"unmanaged")
                self.assertFalse(any(c.needed for c in adapter.plan_skill("mainframe-leanrea")[0]))
                self.assertEqual(old.read_bytes(), b"unmanaged")

    def test_archive_excludes_local_ignored_material_in_every_adapter(self):
        resources = (".env", "references/.env.production", "references/cache.pyc",
                     "scripts/__pycache__/cached.pyc", "assets/node_modules/private.txt")
        for name in resources:
            self.add_resource(name)
        self.add_resource("assets/fixture.bin", b"\0\xffportable binary")
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                artifacts = self.artifacts(adapter)
                delivered = {path.as_posix(): row
                             for path, row in artifacts.items() if row[2] == "skills.mainframe-research"}
                paths = list(delivered)
                for name in resources:
                    self.assertFalse(any(path.endswith("mainframe-research/" + name)
                                         for path in paths), name)
                self.assertTrue(any(row[0] == b"\0\xffportable binary" for row in delivered.values()))
        self.assertFalse((self.root / ".git").exists())
        self.assertEqual(list(self.home.iterdir()), [])

    def test_checkout_rejects_untracked_nonignored_resource_before_delivery(self):
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        self.add_resource("references/local-session.md")
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                with self.assertRaisesRegex(Conflict, "[Uu]ntracked.*resource"):
                    self.artifacts(adapter)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_checkout_keeps_tracked_binary_and_excludes_ignored_files(self):
        self.add_resource("assets/fixture.bin", b"\0\xffportable binary")
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        self.add_resource(".env")
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                files = self.artifacts(adapter)
                self.assertFalse(any(path.name == ".env" for path in files))
                self.assertTrue(any(row[0] == b"\0\xffportable binary" for row in files.values()))

    def test_symlink_resource_rejected_in_every_adapter(self):
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_text("private synthetic marker")
        (self.skill / "references/escape.md").symlink_to(outside)
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                with self.assertRaisesRegex(Conflict, "symlink"):
                    self.artifacts(adapter)

    def test_forcibly_tracked_ignored_resource_is_rejected(self):
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        self.add_resource(".env")
        self.git("add", "-f", "skills/mainframe-research/.env")
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                with self.assertRaisesRegex(Conflict, "Ignored local material"):
                    self.artifacts(adapter)

    def test_archive_obeys_nested_ignore_and_preserves_explicit_example(self):
        self.add_resource("references/.gitignore", b"local-state/\n")
        self.add_resource("references/local-state/session.md")
        self.add_resource("assets/.env.example", b"SERVICE_URL=https://example.test\n")
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                files = self.artifacts(adapter)
                self.assertFalse(any(path.name in ("session.md", ".gitignore") for path in files))
                self.assertTrue(any(path.name == ".env.example" for path in files))

    def test_tracked_missing_resource_cannot_silently_disappear(self):
        resource = self.add_resource("references/required.md", b"portable guidance")
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        resource.unlink()
        for adapter in ADAPTERS:
            with self.subTest(adapter=adapter.__name__):
                with self.assertRaisesRegex(Conflict, "missing.*regular file"):
                    self.artifacts(adapter)


if __name__ == "__main__":
    unittest.main()
