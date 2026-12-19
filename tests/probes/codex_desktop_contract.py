"""Explicit, auth-free catalog probe for an already inspected Desktop engine.

Run only for assigned adapter acceptance. It uses disposable source/home trees,
starts no model turn, and does not exercise or trust the discovered hooks.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from installer.codex import CURRENT_DESKTOP_RUNTIME, Codex
from installer.codex_native import Native, summarize
from installer.core import transact
from installer.shared import inventory
from installer.dev_servers import NAME as DEV_SERVERS, plan_dev_servers


def probe(engine: Path, expected_version: str, build=None, *, dev_servers=False) -> dict:
    with tempfile.TemporaryDirectory(prefix="mainframe-codex-contract-") as temporary:
        base = Path(temporary).resolve()
        source, home, workspace = (base / name for name in ("source", "home", "workspace"))
        source.mkdir()
        (workspace / ".git").mkdir(parents=True)
        for directory in ("LICENSES", "instructions", "skills", "agents", "commands", "hooks", "plugins"):
            shutil.copytree(ROOT / directory, source / directory,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ("ADAPTATION.example.json", ".gitignore", "install.py"):
            shutil.copyfile(ROOT / name, source / name)
        credentials = source / "shared/credentials"
        credentials.mkdir(parents=True)
        for name in ("mainframe-secret", "credentials-index.template.md"):
            shutil.copyfile(ROOT / "shared/credentials" / name, credentials / name)
        adapter = Codex(source, home, version=expected_version, surface="desktop")
        changes, _ = adapter.plan(instructions_reviewed=True, dispatch_build=build)
        transact(changes, adapter.journal, adapter.allowed)
        if dev_servers:
            manifest = Path("native/mainframe-hooks/Cargo.toml")
            (source / manifest.parent).mkdir(parents=True)
            shutil.copyfile(ROOT / manifest, source / manifest)
            changes, _ = plan_dev_servers(adapter, "codex", *build)
            transact(changes, adapter.journal, adapter.allowed)
        config = adapter.codex / "config.toml"
        config.write_text('cli_auth_credentials_store = "file"\n' + config.read_text()
                          + '\n[analytics]\nenabled = false\n')
        environment = {"PATH": os.defpath, "HOME": str(home), "CODEX_HOME": str(adapter.codex),
                       "RUST_LOG": "error"}
        version = subprocess.run([str(engine), "--version"], env=environment, cwd=workspace,
                                 capture_output=True, text=True, timeout=10, check=True)
        if version.stdout.strip() != f"codex-cli {expected_version}":
            raise AssertionError("The supplied engine differs from the assigned version.")
        with patch.dict(os.environ, environment, clear=True):
            with Native(str(engine)) as native:
                skill_result = native.rpc("skills/list", {"cwds": [str(workspace)], "forceReload": True})
                hook_result = native.rpc("hooks/list", {"cwds": [str(workspace)]})
                native.rpc("config/read", {"cwd": str(workspace), "includeLayers": False})
                # Exercise a real name selector without disabling the whole catalog.
                disabled = "mainframe-testing"
                with config.open("a") as stream:
                    stream.write(f'\n[[skills.config]]\nname = "{disabled}"\nenabled = false\n')
                filtered = native.rpc("skills/list", {"cwds": [str(workspace)], "forceReload": True})
        result = summarize(adapter, inventory(source), skill_result, hook_result, workspace)
        for category in ("skills", "commands", "hooks"):
            missing = [name for name, row in result[category].items() if not row["discovered"]]
            if missing:
                raise AssertionError(f"Native {category} discovery mismatch: {missing}")
        if dev_servers:
            registration, = [group for group in adapter.receipt()["hook_groups"]["SessionStart"]
                             if DEV_SERVERS in group["hooks"][0]["command"]]
            expected = registration["hooks"][0]
            actual, = [row for row in hook_result["data"][0]["hooks"]
                       if row.get("command") == expected["command"]]
            if (actual.get("eventName") != "sessionStart" or actual.get("matcher") != registration["matcher"]
                    or actual.get("timeoutSec") != expected["timeout"] or actual.get("enabled") is not True):
                raise AssertionError("Native development server binding mismatch")
            result["hooks"][DEV_SERVERS] = {"discovered": True}
        # Only read metadata from the disposable copies created by this probe.
        for skill in skill_result["data"][0]["skills"]:
            name = skill["name"]
            if name in result["skills"] or name in result["commands"]:
                metadata = (adapter.skills / name / "SKILL.md").read_text().split("---", 2)[1]
                raw = next(line.removeprefix("description: ") for line in metadata.splitlines()
                           if line.startswith("description: "))
                expected = json.loads(raw) if raw.startswith('"') else raw
                if skill.get("description") != expected:
                    raise AssertionError(f"Native description differs for {name}")
        catalog, = filtered["data"]
        if Path(catalog["cwd"]).resolve() != workspace:
            raise AssertionError("Skill policy probe inspected the wrong workspace.")
        names = result["skills"].keys() | result["commands"].keys()
        expected = sorted((name, "user", str(adapter.skills / name / "SKILL.md"), name != disabled)
                          for name in names)
        actual = sorted((s["name"], s["scope"], s["path"], s["enabled"])
                        for s in catalog["skills"] if s["name"] in names)
        if disabled not in names or actual != expected:
            raise AssertionError("User skill name disable did not isolate the selected skill.")
        diagnostics = [entry for group in (*skill_result["data"], *hook_result["data"], catalog)
                       for field in ("errors", "warnings", "diagnostics") for entry in group.get(field, [])]
        if diagnostics:
            raise AssertionError("Native discovery returned diagnostics.")
        return {
            "version": expected_version,
            "binary_sha256": sha256(engine.read_bytes()).hexdigest(),
            "discovered": {category: len(result[category]) for category in ("skills", "commands", "hooks")},
            "diagnostics": len(diagnostics),
            "disabled_by_name": disabled,
            "hook_trust": sorted({row.get("trustStatus", "unreported")
                                  for group in hook_result["data"] for row in group["hooks"]}),
            "scope": "disposable app-server catalog/config parsing; no model turns, hook execution, trust or live-profile acceptance",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--expected-version", default=CURRENT_DESKTOP_RUNTIME)
    parser.add_argument("--native-hooks-binary", type=Path)
    parser.add_argument("--native-hooks-sha256")
    parser.add_argument("--dev-servers", action="store_true", help="Also check the optional local-build registration")
    arguments = parser.parse_args()
    if bool(arguments.native_hooks_binary) != bool(arguments.native_hooks_sha256):
        parser.error("Supply both a trusted native hook executable and its SHA-256.")
    build = (arguments.native_hooks_binary, arguments.native_hooks_sha256) if arguments.native_hooks_binary else None
    if arguments.dev_servers and not build:
        parser.error("--dev-servers requires the verified local binary.")
    print(json.dumps(probe(arguments.engine.resolve(), arguments.expected_version, build,
                           dev_servers=arguments.dev_servers), indent=2))
