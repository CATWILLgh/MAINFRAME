from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/mainframe-typescript-backend/scripts/recon.mjs"
MARKER = "SYNTHETIC_PRIVATE_MARKER"


class TypeScriptReconTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="typescript-recon-")
        self.root = Path(self.temporary.name)
        self.write_package({"name": "@example/service"})

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_package(self, value: object) -> None:
        (self.root / "package.json").write_text(json.dumps(value), encoding="utf-8")

    def run_recon(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["node", str(SCRIPT), str(self.root)], capture_output=True, text=True,
            timeout=5, check=False, cwd=self.root,
        )

    def successful_result(self) -> dict[str, object]:
        process = self.run_recon()
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        return json.loads(process.stdout)

    def test_preserves_declarations_and_jsonc_without_running_project_code(self) -> None:
        self.write_package({
            "name": "@example/service", "type": "module", "packageManager": "pnpm@10.2.1",
            "engines": {"node": ">=22 <25"},
            "dependencies": {"next": "^15.0.0", "zod": "workspace:^"},
            "devDependencies": {"typescript": "~5.8.0"},
            "scripts": {"test:unit": f"touch {MARKER}", "lint": MARKER, "unrelated": MARKER},
            "main": "source-must-not-load.cjs",
        })
        (self.root / "source-must-not-load.cjs").write_text(f'throw Error("{MARKER}");', encoding="utf-8")
        (self.root / "pnpm-lock.yaml").touch()
        (self.root / "src/app").mkdir(parents=True)
        (self.root / "tsconfig.json").write_text('''{
            // A direct JSONC config; inherited values are not resolved.
            "extends": ["@tsconfig/node22/tsconfig.json", "./config/base.json",],
            "compilerOptions": {"module": "NodeNext", "moduleResolution": "Bundler",
                "strict": true, "strictNullChecks": false, "noImplicitAny": true,
                "useUnknownInCatchVariables": false,},
        }''', encoding="utf-8")
        before = {file.relative_to(self.root): file.read_bytes() for file in self.root.rglob("*") if file.is_file()}
        result = self.successful_result()
        self.assertEqual(result["package"], "@example/service")
        self.assertEqual(result["frameworks"], {"next": "^15.0.0"})
        self.assertEqual(result["validation"], {"zod": "workspace:^"})
        self.assertEqual(result["package_manager"]["declared"], "pnpm@10.2.1")
        self.assertEqual(result["package_manager"]["nearest_lockfile"]["manager"], "pnpm")
        self.assertEqual(result["next_router_hint"], "app")
        self.assertEqual(result["relevant_script_names"], ["lint", "test:unit"])
        runtime = result["runtime"]
        self.assertEqual(runtime["node_declared"], ">=22 <25")
        self.assertEqual(runtime["typescript_declared"], "~5.8.0")
        self.assertEqual(runtime["tsconfig_extends"], ["@tsconfig/node22/tsconfig.json", "./config/base.json"])
        self.assertEqual(runtime["direct_compiler_options"], {
            "module": "NodeNext", "moduleResolution": "Bundler", "strict": True,
            "strictNullChecks": False, "noImplicitAny": True, "useUnknownInCatchVariables": False,
        })
        self.assertEqual(result["metadata_omissions"], [])
        self.assertNotIn(MARKER, json.dumps(result))
        self.assertFalse((self.root / MARKER).exists())
        after = {file.relative_to(self.root): file.read_bytes() for file in self.root.rglob("*") if file.is_file()}
        self.assertEqual(after, before)
        self.assertTrue(any("inherited" in limit for limit in result["evidence_limits"]))

    def test_invalid_package_json_is_machine_readable_without_parser_excerpt(self) -> None:
        for source in (f"{MARKER} malformed", "[]", "null"):
            with self.subTest(source=source):
                (self.root / "package.json").write_text(source, encoding="utf-8")
                process = self.run_recon()
                self.assertEqual(process.returncode, 2)
                self.assertEqual(process.stdout, "")
                self.assertIn("package.json", json.loads(process.stderr)["error"])
                self.assertNotIn(MARKER, process.stderr)

    def test_unavailable_config_is_distinct_from_absent_or_valid_config(self) -> None:
        missing = self.successful_result()["runtime"]
        self.assertFalse(missing["tsconfig_present"])
        self.assertIsNone(missing["tsconfig_error"])
        for source in (f"{MARKER} malformed", "[]", "null"):
            with self.subTest(source=source):
                (self.root / "tsconfig.json").write_text(source, encoding="utf-8")
                result = self.successful_result()
                self.assertTrue(result["runtime"]["tsconfig_present"])
                self.assertIsNotNone(result["runtime"]["tsconfig_error"])
                self.assertNotIn(MARKER, json.dumps(result))

    def test_invalid_and_oversized_metadata_is_explicitly_omitted(self) -> None:
        self.write_package({
            "name": "x" * 10_000, "packageManager": "pnpm@" + "1" * 10_000,
            "dependencies": {"next": "1" * 10_000, "zod": {"source": MARKER},
                             "axios": f"https://user:{MARKER}@example.invalid/archive.tgz"},
            "scripts": {"test:" + "x" * 10_000: MARKER, "lint": MARKER, "test:invalid": {"source": MARKER}},
        })
        (self.root / "tsconfig.json").write_text(json.dumps({
            "extends": {"source": MARKER}, "compilerOptions": {
                "strict": {"source": MARKER}, "module": "x" * 10_000,
                "moduleResolution": [MARKER], "noImplicitAny": False,
            },
        }), encoding="utf-8")
        result = self.successful_result()
        self.assertIsNone(result["package"])
        self.assertIsNone(result["package_manager"]["declared"])
        self.assertIsNone(result["frameworks"]["next"])
        self.assertIsNone(result["validation"]["zod"])
        self.assertIsNone(result["http_clients"]["axios"])
        self.assertEqual(result["relevant_script_names"], ["lint"])
        self.assertIsNone(result["runtime"]["tsconfig_extends"])
        self.assertIsNone(result["runtime"]["direct_compiler_options"]["strict"])
        self.assertIsNone(result["runtime"]["direct_compiler_options"]["module"])
        self.assertIsNone(result["runtime"]["direct_compiler_options"]["moduleResolution"])
        self.assertIs(result["runtime"]["direct_compiler_options"]["noImplicitAny"], False)
        omissions = " ".join(result["metadata_omissions"])
        for field in ("package", "package_manager", "next", "zod", "axios", "script", "extends", "strict", "module"):
            self.assertIn(field, omissions)
        self.assertNotIn(MARKER, json.dumps(result))
        self.assertLess(len(json.dumps(result)), 16_000)

    def test_unfamiliar_module_declarations_are_preserved_with_evidence_limits(self) -> None:
        self.write_package({"name": "not a package", "type": MARKER, "dependencies": [], "engines": [], "scripts": []})
        (self.root / "tsconfig.json").write_text(json.dumps({
            "extends": ["./base.json", {"source": MARKER}],
            "compilerOptions": {"module": "madeup", "moduleResolution": "madeup", "strict": "true"},
        }), encoding="utf-8")
        result = self.successful_result()
        self.assertIsNone(result["package"])
        self.assertEqual(result["frameworks"], {})
        self.assertIsNone(result["runtime"]["package_type"])
        self.assertEqual(result["runtime"]["tsconfig_extends"], ["./base.json"])
        for name in ("module", "moduleResolution"):
            self.assertEqual(result["runtime"]["direct_compiler_options"][name], "madeup")
            self.assertNotIn(f"compilerOptions.{name}:", " ".join(result["metadata_omissions"]))
        self.assertTrue(any("not compiler-validated" in limit for limit in result["evidence_limits"]))
        self.assertIsNone(result["runtime"]["direct_compiler_options"]["strict"])
        self.assertIn("strict", " ".join(result["metadata_omissions"]))
        for field in ("package", "package_type", "dependencies", "engines", "scripts", "extends"):
            self.assertIn(field, " ".join(result["metadata_omissions"]))
        self.assertNotIn(MARKER, json.dumps(result))

    def test_total_declaration_and_collection_limits_are_reported(self) -> None:
        self.write_package({
            "name": "@example/service", "dependencies": {"next": "1" * 250},
            "scripts": {f"test:{index:04}:" + "x" * 100: MARKER for index in range(500)},
        })
        (self.root / "tsconfig.json").write_text(json.dumps({
            "extends": [f"./config/base-{index}.json" for index in range(100)],
        }), encoding="utf-8")
        result = self.successful_result()
        self.assertLessEqual(len(result["relevant_script_names"]), 48)
        self.assertLessEqual(len(result["runtime"]["tsconfig_extends"]), 16)
        declarations = [result["package"], result["frameworks"]["next"],
                        *result["runtime"]["tsconfig_extends"], *result["relevant_script_names"]]
        self.assertLessEqual(sum(len(value) for value in declarations if isinstance(value, str)), 4096)
        self.assertTrue(result["metadata_omissions"])
        self.assertIn("total declaration limit", " ".join(result["metadata_omissions"]))
        self.assertIn("reference count limit", " ".join(result["metadata_omissions"]))
        self.assertLess(len(json.dumps(result)), 16_000)
        self.write_package({"scripts": {f"test:{index:04}": MARKER for index in range(500)}})
        counted = self.successful_result()
        self.assertEqual(len(counted["relevant_script_names"]), 48)
        self.assertIn("name count limit", " ".join(counted["metadata_omissions"]))

    def test_oversized_and_nonregular_input_files_are_unavailable(self) -> None:
        package = self.root / "package.json"
        package.write_text(" " * (1024 * 1024 + 1), encoding="utf-8")
        oversized = self.run_recon()
        self.assertEqual(oversized.returncode, 2)
        self.assertIn("size", json.loads(oversized.stderr)["error"])
        package.unlink()
        package.mkdir()
        nonregular = self.run_recon()
        self.assertEqual(nonregular.returncode, 2)
        self.assertIn("regular", json.loads(nonregular.stderr)["error"])
        package.rmdir()
        self.write_package({})
        config = self.root / "tsconfig.json"
        config.write_text(" " * (1024 * 1024 + 1), encoding="utf-8")
        result = self.successful_result()["runtime"]
        self.assertTrue(result["tsconfig_present"])
        self.assertIn("size", result["tsconfig_error"])
        config.unlink()
        if hasattr(os, "mkfifo"):
            os.mkfifo(config)
            result = self.successful_result()["runtime"]
            self.assertTrue(result["tsconfig_present"])
            self.assertIn("regular", result["tsconfig_error"])


class ReconReadBoundaryTests(unittest.TestCase):
    scripts = {
        "frontend": ("node", "skills/mainframe-frontend/scripts/recon.mjs"),
        "typescript": ("node", "skills/mainframe-typescript-backend/scripts/recon.mjs"),
        "python": (sys.executable, "skills/mainframe-python-backend/scripts/recon.py"),
    }
    manifests = {"frontend": "package.json", "typescript": "package.json", "python": "pyproject.toml"}

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="recon-read-boundary-")
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name).resolve()
        self.project = self.scratch / "project"
        self.root = self.project / "package"
        self.root.mkdir(parents=True)

    def run_recon(self, skill: str) -> subprocess.CompletedProcess[str]:
        executable, script = self.scripts[skill]
        return subprocess.run(
            [executable, str(Path(__file__).resolve().parents[1] / script), str(self.root)],
            capture_output=True, text=True, timeout=3, check=False, cwd=self.root,
        )

    def write_manifest(self, skill: str, path: Path) -> None:
        manifest = (
            '[project]\ndependencies = ["fastapi"]\n' if skill == "python"
            else '{"name":"example","dependencies":{"react":"^19","express":"^5"}}'
        )
        path.write_text(manifest, encoding="utf-8")

    def test_frontend_finds_preview_and_lifecycle_scripts_without_running_them(self):
        names = ["dev", "preview", "preview:local", "prepreview", "pretest", "postbuild"]
        (self.root / "package.json").write_text(json.dumps({
            "scripts": dict.fromkeys([*names, "view", "previewer"], f"touch {MARKER}"),
        }))
        output = self.run_recon("frontend")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertNotIn(MARKER, output.stdout)
        self.assertFalse((self.root / MARKER).exists())
        self.assertEqual(json.loads(output.stdout)["runtime"]["declared_script_names"], sorted(names))

    def test_frontend_bounds_script_names_and_omits_urls(self):
        names = [f"test:{i}" for i in range(60)]
        (self.root / "package.json").write_text(json.dumps({
            "scripts": dict.fromkeys([f"dev:https://example.invalid/{MARKER}", *names], "true"),
        }))
        output = self.run_recon("frontend")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertNotIn(MARKER, output.stdout)
        report = json.loads(output.stdout)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["runtime"]["declared_script_names"], sorted(names)[:48])

    def test_frontend_keeps_entrypoints_when_aliases_fill_the_report(self):
        names = ["dev", "preview", "start", "test"]
        aliases = [f"build:target{i}" for i in range(60)]
        (self.root / "package.json").write_text(json.dumps({"scripts": dict.fromkeys(names + aliases, "true")}))
        for i in range(60):
            (self.root / f"tsconfig.{i}.json").touch()
        (self.root / "tsconfig.json").touch()
        report = json.loads(self.run_recon("frontend").stdout)
        runtime = report["runtime"]
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(runtime["declared_script_names"]), 48)
        self.assertTrue(set(names) <= set(runtime["declared_script_names"]))
        self.assertIn("tsconfig.json", runtime["typescript_config_files"])
        self.assertLessEqual(len(runtime["typescript_config_files"]), 48)
        self.assertIn("tsconfig", " ".join(report["limitations"]))
        self.write_manifest("frontend", self.root / "package.json")
        for i in range(47, 60):
            (self.root / f"tsconfig.{i}.json").unlink()
        (self.root / "tsconfig.zz.json").mkdir()
        self.assertEqual(json.loads(self.run_recon("frontend").stdout)["status"], "complete")

    def test_frontend_design_locations_agree_across_recon_and_reminders(self):
        from installer.skill_profiles import design_markers

        self.write_manifest("frontend", self.root / "package.json")
        (self.project / ".git").mkdir()
        page = self.root / "Page.tsx"
        page.touch()

        def check(paths, boundary):
            output = self.run_recon("frontend")
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertNotIn(MARKER, output.stdout)
            self.assertEqual(json.loads(output.stdout)["design_candidates"]["guidance"], paths)
            self.assertEqual(design_markers(page, boundary), paths)

        check([], self.project)
        self.assertFalse((self.root / ".docs").exists())
        self.assertFalse((self.project / ".docs").exists())
        for base in (self.root, self.project):
            (base / ".docs").mkdir()
            (base / ".docs/DESIGN.md").write_text(MARKER)
            (base / "DESIGN.md").write_text(MARKER)
        check([".docs/DESIGN.md", "DESIGN.md", "../.docs/DESIGN.md", "../DESIGN.md"], self.project)
        (self.root / ".git").mkdir()
        check([".docs/DESIGN.md", "DESIGN.md"], self.root)
        self.assertEqual(design_markers(page, self.project), [".docs/DESIGN.md", "DESIGN.md"])
        (self.root / ".git").rmdir()
        (self.project / ".git").rmdir()
        check([".docs/DESIGN.md", "DESIGN.md"], self.project)
        (self.project / ".git").mkdir()
        (self.root / ".docs/DESIGN.md").unlink()
        (self.root / ".docs").rmdir()
        (self.root / ".docs").symlink_to(self.project / ".docs", target_is_directory=True)
        (self.project / ".docs/DESIGN.md").unlink()
        (self.project / ".docs/DESIGN.md").symlink_to(self.project / "DESIGN.md")
        check(["DESIGN.md", "../DESIGN.md"], self.project)

    def test_frontend_design_hints_are_local_bounded_and_content_free(self):
        self.write_manifest("frontend", self.root / "package.json")
        (self.project / ".git").mkdir()
        (self.project / "DESIGN.md").write_text("private design notes")
        ui = self.root / "src/components/ui"
        ui.mkdir(parents=True)
        (ui / "Button.tsx").write_text("private implementation")
        (ui / "input").mkdir()
        (ui / "private-example.tsx").touch()
        (self.root / "src/tokens.css").touch()
        (self.root / "components").symlink_to(ui, target_is_directory=True)
        (ui / "dialog.tsx").symlink_to(self.project / "DESIGN.md")
        result = self.run_recon("frontend")
        self.assertEqual(result.returncode, 0, result.stderr)
        hints = json.loads(result.stdout)["design_candidates"]
        self.assertEqual(hints["guidance"], ["../DESIGN.md"])
        self.assertEqual(hints["styles"], ["src/tokens.css"])
        self.assertEqual(hints["controls"]["src/components/ui"], ["button", "input"])
        self.assertNotIn("components", hints["controls"])
        for marker in ("private design notes", "private implementation", "private-example"):
            self.assertNotIn(marker, result.stdout)
        for i in range(160):
            (ui / f"private-{i}.tsx").touch()
        limited = json.loads(self.run_recon("frontend").stdout)
        self.assertEqual(limited["status"], "partial")
        self.assertIn("src/components/ui", " ".join(limited["limitations"]))

    def test_required_manifests_cannot_redirect_outside_the_project(self) -> None:
        for skill, filename in self.manifests.items():
            with self.subTest(skill=skill):
                manifest = self.root / filename
                redirected = self.project / f"unowned-{filename}"
                self.write_manifest(skill, redirected)
                manifest.symlink_to(redirected)
                try:
                    process = self.run_recon(skill)
                finally:
                    manifest.unlink()
                if skill == "python":
                    result = json.loads(process.stdout)
                    self.assertEqual(result["status"], "partial")
                    self.assertIn("outside", " ".join(result["limitations"]))
                    self.assertEqual(result["signals"]["frameworks"], [])
                else:
                    self.assertEqual(process.returncode, 2)
                    self.assertIn("outside", process.stderr)
                    self.assertEqual(process.stdout, "")

    def test_manifest_aliases_inside_a_repository_still_work(self) -> None:
        (self.project / ".git").mkdir()
        for skill, filename in self.manifests.items():
            with self.subTest(skill=skill):
                manifest = self.root / filename
                shared = self.project / f"shared-{filename}"
                self.write_manifest(skill, shared)
                manifest.symlink_to(shared)
                try:
                    process = self.run_recon(skill)
                finally:
                    manifest.unlink()
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                signals = result["frameworks"] if skill == "typescript" else result["signals"]["frameworks"]
                self.assertIn({"frontend": "react", "typescript": "express", "python": "fastapi"}[skill], signals)
                self.assertEqual(result["repository_boundary"], str(self.project))

    def test_optional_inputs_report_outside_project_without_losing_available_evidence(self) -> None:
        (self.project / ".git").mkdir()
        (self.root / "package.json").write_text('{"dependencies":{"react":"^19"}}', encoding="utf-8")
        self.write_manifest("python", self.root / "pyproject.toml")
        fixtures = {
            "components.json": ("frontend", "{}"),
            "tsconfig.json": ("typescript", '{"compilerOptions":{"strict":true}}'),
            "requirements-extra.txt": ("python", "flask\n"),
        }
        for filename, (skill, content) in fixtures.items():
            with self.subTest(skill=skill):
                outside = self.scratch / filename
                outside.write_text(content, encoding="utf-8")
                (self.root / filename).symlink_to(outside)
                process = self.run_recon(skill)
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                if skill == "typescript":
                    self.assertTrue(result["runtime"]["tsconfig_present"])
                    self.assertIn("outside", result["runtime"]["tsconfig_error"])
                    self.assertIsNone(result["runtime"]["direct_compiler_options"]["strict"])
                else:
                    self.assertEqual(result["status"], "partial")
                    self.assertIn("outside", " ".join(result["limitations"]))
                    self.assertEqual(result["signals"]["frameworks"], ["react" if skill == "frontend" else "fastapi"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires a named pipe")
    def test_nonregular_manifests_dont_block(self) -> None:
        os.mkfifo(self.root / "package.json")
        for skill in ("frontend", "typescript"):
            with self.subTest(skill=skill):
                process = self.run_recon(skill)
                self.assertEqual(process.returncode, 2)
                self.assertIn("regular", process.stderr)
        os.mkfifo(self.root / "pyproject.toml")
        process = self.run_recon("python")
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "partial")
        self.assertIn("regular", " ".join(result["limitations"]))

    def test_python_reports_literal_bounded_script_names_and_partial_metadata(self):
        manifest = self.root / "pyproject.toml"
        names = ["Run_CLI", "run-cli", "a.b"]
        scripts = "".join(f'"{name}" = "private:entry"\n' for name in names)
        manifest.write_text('[project.scripts]\n' + scripts)
        output = self.run_recon("python")
        self.assertEqual(output.returncode, 0)
        report = json.loads(output.stdout)
        self.assertEqual(report["runtime"]["declared_script_names"], sorted(names))
        self.assertEqual(report["status"], "complete")
        manifest.write_text('[project]\nrequires-python = "' + "1" * 2048 +
                            '"\n[project.scripts]\n"bad/name" = "private:entry"\n' + scripts +
                            "".join(f'job_{i} = "private:entry"\n' for i in range(4000)))
        output = self.run_recon("python")
        self.assertEqual(output.returncode, 0)
        report = json.loads(output.stdout)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(len(report["runtime"]["declared_script_names"]), 48)
        self.assertIsNone(report["runtime"]["requires_python"])
        self.assertNotIn("bad/name", output.stdout)
        self.assertNotIn("private:entry", output.stdout)

    def test_python_oversized_inputs_are_unavailable_before_parsing(self) -> None:
        padding = " " * (1024 * 1024)
        (self.root / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi"]\n' + padding, encoding="utf-8")
        (self.root / "requirements.txt").write_text("flask\n" + padding, encoding="utf-8")
        process = self.run_recon("python")
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["signals"]["frameworks"], [])
        self.assertTrue(all("size" in message for message in result["limitations"]))
        self.assertEqual(len(result["limitations"]), 2)


if __name__ == "__main__":
    unittest.main()
