"""Maintained Codex packaging and reconciliation, with no duplicated content."""

from __future__ import annotations

from copy import deepcopy
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sqlite3
import sys
import tempfile
import tomllib

from . import native_dispatch
from .desktop import CODEX
from .codex_skill_reminder import ROLE_MATCHER
from .dev_servers import (NAME as DEV_SERVERS, controlled_hooks, dev_servers_handoff, retain_dev_servers,
                          retained_registration, retirement_report, retire_marker, retire_registration)
from .core import (Change, Conflict, digest, encode_json, migrate_disabled_markers,
                   observed, reconcile_files, regular_bytes, retire_recorded_legacy_file)
from .shared import (BEGIN, END, DSH_PLUGINS, _instruction, inventory, plan_skill_delivery, quality_support,
                     MAPPED_ROLES, READ_ONLY_ROLES, required_method, render_skill_artifacts, unsupported_dsh_plugins)
from .state import component_keys, reconcile_state, set_component
from .runtime import CODE_QUALITY_TOOLS, FALLOW_TOOLS, download_hook_release, hook_release_pin, runtime_bin

SHELL_HOOK_NAMES = (
    "mainframe-secret-access",
    "mainframe-rg-short-replace",
    "mainframe-destructive-operations",
    "mainframe-commit-secrets",
)
PRE_SHELL_TRANSPORT = "mainframe-pre-shell"
PRE_EVENT_TRANSPORT = "mainframe-before-shell"
POST_EDIT_TRANSPORT = "mainframe-post-edit"
POST_EDIT_HOOKS = {"mainframe-code-quality", "mainframe-commit-checkpoint", "mainframe-fallow-quality"}
HOOK_NAMES = (*SHELL_HOOK_NAMES, "mainframe-code-quality", "mainframe-commit-checkpoint", "mainframe-skill-reminder", "mainframe-subagent-selection", "mainframe-todo-limits", "mainframe-fallow-quality")
RUNTIME_TOOLS = CODE_QUALITY_TOOLS
HOOK_RENAMES = {
    "secret-access": "mainframe-secret-access",
    "rg-short-replace": "mainframe-rg-short-replace",
    "code-quality": "mainframe-code-quality",
}
READ_ONLY_ROLE_ACTION = "Verify parent permission overrides preserve the read-only role boundary."
DISABLED_HOOK_ACTION = "Enable the hook only on request, then verify its callback."
READ_ONLY_ROLE_LIMIT = "The role profile and method are delivered. The native child inherits parent permissions; its role file cannot enforce read-only access."
KNOWN_RUNTIME = "0.153.4"
# Earlier mappings retain only their individually inspected capabilities.
TOOL_CWD_DESKTOP_RUNTIME = "0.167.0-alpha.4.1"
CURRENT_DESKTOP_RUNTIME = CODEX.reviewed[-1]
TOOL_CWD_DESKTOP_RUNTIMES = {TOOL_CWD_DESKTOP_RUNTIME, "0.169.0-alpha.11.1", "0.173.0-alpha.4.1"}
EXTENDED_DESKTOP_RUNTIMES = {"0.165.0-alpha.1.2"} | TOOL_CWD_DESKTOP_RUNTIMES
INSPECTED_DESKTOP_RUNTIMES = {"0.159.2", "0.159.0-alpha.12.1"} | EXTENDED_DESKTOP_RUNTIMES
# Current Desktop PreToolUse command/deny transport was observed unchanged.
# This is an existing detector repair boundary, never a full native mapping.
DETECTOR_UPDATE_RUNTIMES = {"0.162.0-alpha.17.2"}
# The older prerelease allows text formats and an exact Stop schema repair;
# detector-update versions use the separate, narrower validator below.
SELECTION_UPDATE_RUNTIMES = {"0.163.0-alpha.11"}
# Same instruction reader and private skill roots; existing Markdown only.
# Retain the previous selection binding, without revalidating its execution.
TEXT_UPDATE_RUNTIMES = {"0.164.0-alpha.11.1"}
SELECTION_BINDING_RUNTIMES = SELECTION_UPDATE_RUNTIMES | TEXT_UPDATE_RUNTIMES | EXTENDED_DESKTOP_RUNTIMES
CONTENT_UPDATE_RUNTIMES = {"0.154.0-alpha.6.2"} | DETECTOR_UPDATE_RUNTIMES | SELECTION_UPDATE_RUNTIMES | TEXT_UPDATE_RUNTIMES
# Only private skill-root discovery and SKILL.md parsing were inspected here.
# This does not authorize reconciliation of hooks or any other native binding.
SKILL_DELIVERY_DESKTOP_RUNTIMES = EXTENDED_DESKTOP_RUNTIMES | {"0.166.0-alpha.5.1", "0.167.0-alpha.3.2"}
SELECTION_MATCHER = "^collaborationspawn_agent$"
LIMITATIONS = {
    "mainframe-destructive-operations": "The context-free command and root/home/Git guard subset is installed. Native shell hooks omit the actual tool workdir, so active-project-root and ordinary relative-target protection remain unsupported.",
    "mainframe-commit-secrets": "The context-free literal and absolute-file commit-metadata guard is installed. Native shell hooks omit the actual tool workdir needed to inspect staged and worktree content.",
    "mainframe-code-quality": "The core pre-edit, post-edit, and revalidating completion guard is installed. The full contract remains unsupported because Stop lacks non-blocking model context for completion-only unavailable-check advice.",
    "mainframe-fallow-quality": "No safe partial binding is installed: Codex lacks the exact attributed post-edit diff, dirty-worktree reconstruction can include unrelated changes, persisting source content violates the hook state boundary, and Stop would force a model continuation for an advisory.",
}
EXTENDED_LIMITATIONS = {
    **LIMITATIONS,
    "mainframe-code-quality": "The attributed pre/post-edit advisory and revalidating Stop/SubagentStop guard are installed. Completion-only unavailable advice has no non-blocking model channel. After one repair continuation, a still-positive check gives a visible unresolved warning and leaves other hooks' continuation decisions intact.",
    "mainframe-fallow-quality": "An immediate PostToolUse advisory is installed for uniquely reconstructable TS/JS updates and verified new files, with in-memory diffs and no source retention. Stop/SubagentStop cannot deliver non-blocking completion advice. Overwritten, moved, deleted or ambiguous hunks produce bounded unavailable advice.",
}
TOOL_CWD_LIMITATIONS = {
    **EXTENDED_LIMITATIONS,
    "mainframe-destructive-operations": "The context-free guard is installed. Project-root and relative-target protection also run when native Bash payload cwd proves a local workdir override. The unchanged host fallback cwd cannot identify the command's execution environment.",
    "mainframe-commit-secrets": "The context-free literal and absolute-file metadata guard is installed. Staged and worktree inspection also runs when native Bash payload cwd proves a local workdir override. The unchanged host fallback cwd cannot identify the command's execution environment.",
}


def extended_desktop(version: str | None) -> bool:
    return version in EXTENDED_DESKTOP_RUNTIMES or CODEX.includes(version)


def mapping_supported(version: str | None, surface: str | None) -> bool:
    return version == KNOWN_RUNTIME or (
        surface == "desktop" and (version in INSPECTED_DESKTOP_RUNTIMES or CODEX.includes(version))
    )


def runtime_tools(version: str | None, surface: str | None) -> tuple[str, ...]:
    return CODE_QUALITY_TOOLS + FALLOW_TOOLS if surface == "desktop" and extended_desktop(version) else RUNTIME_TOOLS


def _validate_mapping(source: dict) -> None:
    components = source["components"]
    for category in ("mcp", "runtime", "settings"):
        if components[category]:
            raise Conflict(f"The Codex adapter has no mapping for the new {category} inventory.")
    if any(name not in DSH_PLUGINS or DSH_PLUGINS[name] != row.get("source")
           for name, row in components["plugins"].items()):
        raise Conflict("The Codex adapter has no mapping for the new plugins inventory.")
    if set(components["hooks"]) != set(HOOK_NAMES) | set(LIMITATIONS) | {"mainframe-dev-servers"}:
        raise Conflict("A new hook requires a tested Codex event mapping.")
    if set(components["agents"]) != MAPPED_ROLES:
        raise Conflict("A new role requires a Codex permission mapping.")


def desktop_version(config_home: Path, thread_id: str | None) -> str | None:
    """Read only this task's engine version, never a rollout or another task."""
    database = config_home / "state_5.sqlite"
    if not thread_id or not database.is_file():
        return None
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as connection:
            row = connection.execute("SELECT cli_version FROM threads WHERE id = ?", (thread_id,)).fetchone()
        return row[0] if row and isinstance(row[0], str) and re.fullmatch(
            r"\d+\.\d+\.\d+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?", row[0]
        ) else None
    except sqlite3.Error:
        return None


def native_version(executable: str | None) -> str | None:
    if not executable:
        return None
    result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=10)
    match = re.fullmatch(r"codex-cli (\S+)\s*", result.stdout)
    return match.group(1) if result.returncode == 0 and match else None


def hook_command(base: Path, name: str, state: Path, analyzer_bin: Path | None = None,
                 *, tool_cwd_override: bool = False, native_sha256: str | None = None,
                 interpreter: Path | None = None, dispatch_sha256=None) -> str:
    # This guard is in the registered command itself. It stays callable even
    # after Codex caches it and every MAINFRAME-owned file has been removed.
    script = ('[ -e "$1/.disabled-$3" ] && exit 0; '
              '[ -f "$1/bridge.py" ] || exit 0; '
              '[ -x "$2" ] || exit 0; ')
    script += native_dispatch.prefix("codex", dispatch_sha256, tool_cwd_override)
    if native_sha256:
        # The registered digest also protects cached commands from a replaced
        # executable. Hash stdin is redirected from the file, never the event.
        script += ('bin="$1/mainframe-hooks-$6"; '
                   'if [ -f "$bin" ] && [ ! -L "$bin" ] && [ -x "$bin" ] && '
                   'hash=$(/usr/bin/openssl dgst -sha256 -r 2>/dev/null < "$bin") && '
                   '[ "${hash%% *}" = "$6" ]; then '
                   '"$bin" codex-selection "$2" "$1/bridge.py" "$4" 2>/dev/null; '
                   'case $? in 126|127) ;; *) exit 0 ;; esac; fi; ')
    script += 'PATH="${5:+$5:}$PATH" PYTHONDONTWRITEBYTECODE=1 "$2" -B "$1/bridge.py" "$3" "$4"'
    if tool_cwd_override:
        script += " --tool-cwd-override"
    script += " 2>/dev/null || :"
    arguments = ["/bin/sh", "-c", script, "mainframe-hook", str(base),
                 str(interpreter or Path(sys.executable).resolve()), name, str(state),
                 str(analyzer_bin) if analyzer_bin else ""]
    if native_sha256:
        arguments.append(native_sha256)
    return shlex.join(arguments)


def _legacy_hook_command(base: Path, name: str, state: Path) -> str:
    script = ('[ -e "$1/.disabled-$3" ] && exit 0; '
              '[ -f "$1/bridge.py" ] || exit 0; '
              '[ -x "$2" ] || exit 0; '
              'PYTHONDONTWRITEBYTECODE=1 "$2" -B "$1/bridge.py" "$3" "$4" 2>/dev/null || :')
    return shlex.join(["/bin/sh", "-c", script, "mainframe-hook", str(base),
                       str(Path(sys.executable).resolve()), name, str(state)])


def _commands(group: dict) -> set[str]:
    return {hook.get("command", "") for hook in group.get("hooks", []) if isinstance(hook, dict)}


def hook_binding_name(command: str | None, base: Path) -> str | None:
    if not isinstance(command, str):
        return None
    try:
        arguments = shlex.split(command)
    except ValueError:
        return None
    if len(arguments) >= 7 and arguments[3:5] == ["mainframe-hook", str(base)]:
        return arguments[6]
    return None


def _binding_names(group: dict, base: Path) -> set[str]:
    return {name for command in _commands(group) if (name := hook_binding_name(command, base))}


def _is_validated_hook_registration_update(change: Change, previous: dict,
                                           base: Path, state: Path,
                                           analyzer_bin: Path) -> bool:
    """Accept exact owned runtime-path migration and Stop schema repair."""
    if change.before is None or change.after is None:
        return False
    try:
        before = json.loads(change.before)
        after = json.loads(change.after)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    expected = deepcopy(before)
    stop_groups = expected.get("hooks", {}).get("Stop", []) if isinstance(expected, dict) else []
    all_prior_groups = previous.get("hook_groups", {})
    owned_commands = {
        command for groups in all_prior_groups.values()
        for group in groups for command in _commands(group)
    }
    replacements = {
        _legacy_hook_command(base, transport, state):
        hook_command(base, transport, state, analyzer_bin)
        for transport in (PRE_SHELL_TRANSPORT, "mainframe-code-quality")
    }
    changed = 0
    if not isinstance(stop_groups, list):
        return False
    for event, groups in expected.get("hooks", {}).items():
        if not isinstance(groups, list):
            return False
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks", []), list):
                return False
            for handler in group.get("hooks", []):
                if not isinstance(handler, dict):
                    return False
                command = handler.get("command")
                if command in replacements and command in owned_commands:
                    handler["command"] = replacements[command]
                    changed += 1
    for group in stop_groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks", []), list):
            return False
        for handler in group.get("hooks", []):
            if (isinstance(handler, dict)
                    and handler.get("command") in {*owned_commands, *replacements.values()}
                    and handler.get("additionalContextLimit") == 6000):
                handler.pop("additionalContextLimit")
                changed += 1
    return changed > 0 and expected == after


def retire_reminder_pilot(raw: bytes | None, support: Path):
    """Retire only the exact receipted pilot; keep its backups and executable."""
    pilot = support / "experiments/skill-reminder"
    receipt_raw = regular_bytes(pilot / "receipt.json")
    if raw is None or receipt_raw is None:
        return raw, []
    record = json.loads(receipt_raw)
    registration = record.get("registration")
    document = json.loads(raw)
    groups = document.get("hooks", {}).get("PostToolUse", [])
    if registration not in groups:
        return raw, []
    commands = _commands(registration)
    if len(commands) != 1 or str(pilot / "codex.py") not in next(iter(commands)):
        raise Conflict("Pilot reminder receipt has an unexpected registration; preserve it for review.")
    config_path = pilot / "config.json"
    snapshot = observed(config_path)
    if snapshot[0] is None:
        raise Conflict("Pilot reminder configuration is missing; reconcile its registration first.")
    config = json.loads(snapshot[0])
    config["disabled"] = True
    changes = [Change.from_snapshot(config_path, snapshot, encode_json(config),
                                   mode=snapshot[1] or 0o600, component="retire reminder pilot")]
    document["hooks"]["PostToolUse"] = [g for g in groups if g != registration]
    return encode_json(document), changes


def merge_hooks(raw: bytes | None, desired: dict, prior: dict, base: Path, *, keep_dev_servers=False):
    document = json.loads(raw) if raw is not None else {}
    if not isinstance(document, dict) or not isinstance(document.get("hooks", {}), dict):
        raise Conflict("hooks.json is not a native hooks object.")
    hooks = document.setdefault("hooks", {})
    if keep_dev_servers:
        desired.setdefault("SessionStart", []).append(retained_registration(hooks, prior, "codex", base))
        prior_groups = prior["hook_groups"]
    else:
        prior_groups = retire_registration(hooks, prior, "codex", base)
    owned = {}
    for event, groups in list(hooks.items()):
        if not isinstance(groups, list) or not all(isinstance(g, dict) for g in groups):
            raise Conflict("A hooks.json event does not contain hook groups.")
        # One reminder command serves distinct Bash and spawn matchers. Check
        # the original groups against the receipt before replacing any of them.
        recorded = prior_groups.get(event, [])
        owned_commands = {cmd for group in recorded for cmd in _commands(group)}
        for current in groups:
            if _commands(current) & owned_commands and current not in recorded:
                raise Conflict("An owned hook registration was edited; preserve it for review.")
        for previous in recorded:
            if previous in desired.get(event, []) and previous in groups:
                # Native trust identities can depend on registration position.
                # Keep an unchanged owned group where the user last saw it.
                first = groups.index(previous)
                groups = [g for index, g in enumerate(groups) if g != previous or index == first]
                owned.setdefault(event, []).append(previous)
            else:
                replacements = [g for g in desired.get(event, [])
                                if (g.get("matcher") == previous.get("matcher")
                                    and _binding_names(g, base) == _binding_names(previous, base))]
                if previous in groups and len(replacements) == 1:
                    replacement = replacements[0]
                    first = groups.index(previous)
                    groups = [replacement if index == first else g
                              for index, g in enumerate(groups) if g != previous or index == first]
                    owned.setdefault(event, []).append(replacement)
                else:
                    groups = [g for g in groups if g != previous]
        if groups:
            hooks[event] = groups
        elif prior_groups.get(event):
            hooks.pop(event, None)
    for event, groups in desired.items():
        for group in groups:
            existing = hooks.setdefault(event, [])
            if group in existing:
                continue  # Existing identical registrations remain user-owned.
            for candidates in hooks.values():
                for candidate in candidates:
                    if _binding_names(candidate, base) or any(str(base) in command for command in _commands(candidate)):
                        if candidate not in sum(desired.values(), []):
                            raise Conflict("An unowned MAINFRAME hook registration needs scoped migration.")
            existing.append(group)
            owned.setdefault(event, []).append(group)
    if document == {"hooks": {}} and prior.get("hook_file_created"):
        return None, owned
    if raw is None and document == {"hooks": {}}:
        return None, owned
    # Keep the user's formatting when the resulting native data is unchanged.
    result = raw if raw is not None and document == json.loads(raw) else encode_json(document)
    return result, owned


def merge_permission(raw: bytes | None, target: str | None, prior: dict):
    """Edit one simple native array; unusual syntax remains an explicit handoff."""
    text = (raw or b"").decode()
    parsed = tomllib.loads(text)
    section = parsed.get("sandbox_workspace_write", {})
    roots = section.get("writable_roots", [])
    if not isinstance(roots, list) or not all(isinstance(root, str) for root in roots):
        raise Conflict("sandbox_workspace_write.writable_roots must be a string array.")
    desired = [root for root in roots if not (prior.get("owned") and root == prior.get("root"))]
    owned = bool(target and target not in desired)
    if owned:
        desired.append(target)
    record = {"root": target, "owned": owned, "file_created": prior.get("file_created", raw is None),
              "key_created": prior.get("key_created", "writable_roots" not in section),
              "table_created": prior.get("table_created", "sandbox_workspace_write" not in parsed)}
    if roots == desired:
        return raw, record, None
    header = re.search(r"(?m)^\[sandbox_workspace_write\][ \t]*\n", text)
    if not header:
        if "sandbox_workspace_write" in parsed:
            return raw, prior, "Reconcile the feedback permission in the nonstandard TOML table syntax."
        result = text + ("\n" if text and not text.endswith("\n\n") else "")
        result += "[sandbox_workspace_write]\nwritable_roots = " + json.dumps(desired) + "\n"
    else:
        next_header = re.search(r"(?m)^\[", text[header.end():])
        end = header.end() + next_header.start() if next_header else len(text)
        segment = text[header.end():end]
        key = re.search(r"(?m)^writable_roots[ \t]*=[ \t]*", segment)
        if key:
            start = header.end() + key.start()
            stop = header.end() + key.end()
            while stop < end:
                stop = text.find("\n", stop, end)
                if stop == -1:
                    stop = end
                try:
                    value = tomllib.loads(text[start:stop])
                except tomllib.TOMLDecodeError:
                    stop += 1
                    continue
                if value == {"writable_roots": roots}:
                    break
                raise Conflict("Cannot isolate the writable_roots value.")
            else:
                raise Conflict("Cannot isolate the writable_roots value.")
            if "#" in text[start:stop]:
                return raw, prior, "Preserve array comments while reconciling the feedback writable_roots entry."
            replacement = "writable_roots = " + json.dumps(desired)
            if not desired and record["key_created"]:
                replacement = ""
            result = text[:start] + replacement + text[stop:]
        elif "writable_roots" in section:
            return raw, prior, "Reconcile the feedback permission in the quoted or dotted writable_roots key."
        else:
            result = text[:header.end()] + "writable_roots = " + json.dumps(desired) + "\n" + text[header.end():]
        if not target and record["table_created"]:
            result = re.sub(r"(?m)^\[sandbox_workspace_write\]\n(?=\s*(?:\[|\Z))", "", result)
    expected = deepcopy(parsed)
    expected.setdefault("sandbox_workspace_write", {})["writable_roots"] = desired
    actual = tomllib.loads(result)
    actual_roots = actual.get("sandbox_workspace_write", {}).get("writable_roots", [])
    for value in (expected, actual):
        value.get("sandbox_workspace_write", {}).pop("writable_roots", None)
        if value.get("sandbox_workspace_write") == {}:
            value.pop("sandbox_workspace_write")
    if expected != actual or actual_roots != desired:
        raise Conflict("Permission merge would change an unrelated TOML value.")
    return (None if not result.strip() and record["file_created"] else result.encode()), record, None


class Codex:
    def __init__(self, root: Path, home: Path, codex_home: Path | None = None, version: str | None = None, surface: str | None = None, *, promote_selection=False):
        self.root, self.home = root.resolve(), home.resolve()
        self.codex = (codex_home or self.home / ".codex").resolve()
        self.skills = self.codex / "skills"
        self.support = self.codex / "mainframe"
        self.hooks = self.support / "hooks"
        self.receipt_path = self.support / "installation.json"
        self.journal = self.support / "recovery.json"
        self.lock_path = self.codex / ".mainframe-install.lock"
        namespace = digest(str(self.codex).encode())[:24]
        self.event_state = Path(tempfile.gettempdir()).resolve() / ("mainframe-codex-rg-" + namespace)
        self.state_path = self.root / "ADAPTATION.codex.json"
        self.index = self.root / "shared/credentials/credentials-index.md"
        self.version = version
        self.surface = surface
        self.promote_selection = promote_selection

    @property
    def selection_binding(self):
        return self.version in SELECTION_BINDING_RUNTIMES or (
            self.surface == "desktop" and CODEX.includes(self.version)
        )

    @property
    def tool_cwd_override(self):
        return self.version in TOOL_CWD_DESKTOP_RUNTIMES or CODEX.includes(self.version)

    def allowed(self, path: Path) -> bool:
        if not path.is_absolute() or ".." in path.parts:
            return False
        exact = {self.codex / "AGENTS.md", self.codex / "AGENTS.override.md", self.codex / "hooks.json",
                 self.codex / "config.toml", self.receipt_path, self.state_path, self.index,
                 self.support / "experiments/skill-reminder/config.json",
                 self.home / ".local/bin/mainframe-secret", self.home / ".local/bin/secret"}
        if path in exact or path in (self.hooks, self.support) or path.is_relative_to(self.hooks):
            return True
        # Keep the former shared root readable by receipt reconciliation only:
        # unchanged owned files migrate; foreign or edited files are preserved.
        for skill_root in (self.skills, self.home / ".agents/skills"):
            if path.is_relative_to(skill_root):
                parts = path.relative_to(skill_root).parts
                return bool(parts and re.fullmatch(
                    r"mainframe-[a-z0-9-]+|project-skill|tickets-(?:find|refine|implement|verify)|todo",
                    parts[0],
                ))
        return path.parent == self.codex / "agents" and bool(re.fullmatch(r"mainframe-[a-z0-9-]+\.toml", path.name))

    def receipt(self, snapshot=None) -> dict:
        raw = snapshot[0] if snapshot is not None else regular_bytes(self.receipt_path)
        if raw is None:
            return {}
        result = json.loads(raw)
        if result.get("version") != 1 or result.get("target") != str(self.codex):
            raise Conflict("Installation receipt belongs to another target or format.")
        old_source = Path(result.get("source", ""))
        if not old_source.is_absolute():
            raise Conflict("Receipt has no absolute source root.")
        for path, record in result.get("files", {}).items():
            old_index = (record.get("retain") is True and record.get("component") == "shared.credentials index"
                         and Path(path) == old_source / "shared/credentials/credentials-index.md")
            if not self.allowed(Path(path)) and not old_index:
                raise Conflict(f"Receipt contains an unexpected path: {path}")
        return result

    def skill_artifacts(self, source: dict) -> dict:
        return render_skill_artifacts(self.root, self.skills, self.index, source)

    def artifacts(self, source: dict, previous: dict) -> dict:
        artifacts = self.skill_artifacts(source)
        def add(path, data, component, mode=0o600, retain=False):
            if path in artifacts:
                raise Conflict(f"Two components map to the same destination: {path}")
            artifacts[path] = (data, mode, component, retain)
        for name, entry in source["components"]["agents"].items():
            text = (self.root / entry["source"]).read_text()
            description = re.search(r"^Description: (.+)$", text, re.M).group(1)
            method = required_method(text, name, source["components"]["skills"])
            text = re.sub(r"^(?:Identifier|Description): .+\n\n", "", text, flags=re.M)
            text = re.sub(r"^Required method: .+$", lambda _: f"Required method: [{method}](<{self.skills / method / 'SKILL.md'}>)", text, flags=re.M)
            result = "name = " + json.dumps(name) + "\ndescription = " + json.dumps(description)
            result += "\ndeveloper_instructions = " + json.dumps(text) + "\n"
            if name in READ_ONLY_ROLES:
                result += 'sandbox_mode = "read-only"\n'
            tomllib.loads(result)
            add(self.codex / "agents" / (name + ".toml"), result.encode(), "agents." + name)
        for path, (data, mode, component, retain) in self.command_artifacts(source).items():
            add(path, data, component, mode, retain)
        for name in HOOK_NAMES:
            if name == "mainframe-subagent-selection" and not self.selection_binding:
                continue
            if name == "mainframe-fallow-quality" and not (self.surface == "desktop" and extended_desktop(self.version)):
                continue
            source_path = self.root / source["components"]["hooks"][name]["source"]
            add(self.hooks / "detectors" / source_path.name, source_path.read_bytes(), "hooks." + name)
        add(self.hooks / "bridge.py", Path(__file__).with_name("codex_hook.py").read_bytes(), "hook transport")
        for path, (data, mode, component, retain) in quality_support(self.root, self.hooks).items():
            add(path, data, component, mode, retain)
        add(self.hooks / "skill_profiles.py", Path(__file__).with_name("skill_profiles.py").read_bytes(), "hooks.mainframe-skill-reminder")
        add(self.hooks / "skill_reminder.py", Path(__file__).with_name("codex_skill_reminder.py").read_bytes(), "hooks.mainframe-skill-reminder")
        helper = self.home / ".local/bin/mainframe-secret"
        existing_helper = helper if helper.exists() else None
        if self.home == Path.home().resolve():
            located = shutil.which("mainframe-secret")
            existing_helper = Path(located) if located else existing_helper
        if existing_helper and str(existing_helper) not in previous.get("files", {}):
            probe = subprocess.run([str(existing_helper), "help"], capture_output=True, timeout=10)
            if probe.returncode or not all(token in probe.stdout for token in (b"mainframe-secret run NAME", b"mainframe-secret get NAME", b"mainframe-secret set NAME --clipboard", b"mainframe-secret copy NAME")):
                raise Conflict("An existing mainframe-secret command is incompatible; preserve it and reconcile that dependency.")
        else:
            add(helper, (self.root / source["components"]["shared"]["credentials"]["source"]).read_bytes(), "shared.credentials", 0o755)
        index_seed = (self.root / "shared/credentials/credentials-index.template.md").read_bytes()
        if previous and previous["source"] != str(self.root):
            old_index = Path(previous["source"]) / "shared/credentials/credentials-index.md"
            old_data, new_data = regular_bytes(old_index), regular_bytes(self.index)
            if old_data is None and new_data is None:
                raise Conflict("The prior credential index is unavailable; recover its non-secret metadata before switching source roots.")
            if old_data is not None:
                if new_data is not None and new_data != old_data:
                    raise Conflict("Reconcile the two existing non-secret credential indexes before switching source roots.")
                index_seed = old_data
        add(self.index, index_seed, "shared.credentials index", retain=True)
        return artifacts

    def command_artifacts(self, source: dict) -> dict:
        artifacts = {}
        for name, entry in source["components"]["commands"].items():
            body = (self.root / entry["source"]).read_text()
            # Codex places each command beside the other installed skill directories.
            body = body.replace("](../skills/", "](../")
            if name == "mainframe-init":
                body = re.sub(r"<!-- MAINFRAME OPTIONAL BLOCK: native-primary-memory.*?<!-- END MAINFRAME OPTIONAL BLOCK: native-primary-memory -->\n?", "", body, flags=re.S)
            arguments = (
                "accepts the caller's prose as arguments"
                if name in {"todo", "mainframe-review-branch", "mainframe-review-incoming"}
                else "takes no arguments"
            )
            description = "Explicit user command only: " + body.splitlines()[0].lstrip("# ") + ". It " + arguments + "."
            packaged = "---\nname: " + name + "\ndescription: " + json.dumps(description) + "\n---\n\n" + body
            artifacts[self.skills / name / "SKILL.md"] = (packaged.encode(), 0o600, "commands." + name, False)
            artifacts[self.skills / name / "agents/openai.yaml"] = (b"policy:\n  allow_implicit_invocation: false\n", 0o600, "commands." + name, False)
        return artifacts

    def native_hook_groups(self, previous: dict | None = None, *, native_sha256=None, dispatch_sha256=None) -> dict:
        """Native registrations shared by planning and catalog verification."""
        extended = self.surface == "desktop" and extended_desktop(self.version)
        if previous is None:
            previous = self.receipt()
            native_sha256 = previous.get("native_selection_sha256") if extended else None
            dispatch_sha256 = previous.get("dispatch_sha256") if extended else None
        prior_groups = previous.get("hook_groups", {})
        split_shell = any(PRE_SHELL_TRANSPORT in _binding_names(group, self.hooks)
                          for group in prior_groups.get("PreToolUse", []))
        split_post = any(_binding_names(group, self.hooks) & POST_EDIT_HOOKS
                         for group in prior_groups.get("PostToolUse", []))
        shell = hook_command(self.hooks, PRE_SHELL_TRANSPORT,
                             self.event_state, runtime_bin(self.home),
                             dispatch_sha256=dispatch_sha256, tool_cwd_override=self.surface == "desktop" and self.tool_cwd_override)
        groups = {"PreToolUse": [
            {"matcher": "^Bash$", "hooks": [{"type": "command", "command": shell,
              "timeout": 5, "additionalContextLimit": 6000},
              {"type": "command", "command": hook_command(self.hooks, "mainframe-skill-reminder", self.event_state, dispatch_sha256=dispatch_sha256),
               "timeout": 2, "additionalContextLimit": 300}]},
            {"matcher": "^apply_patch$", "hooks": [{"type": "command",
              "command": hook_command(self.hooks, "mainframe-code-quality", self.event_state, runtime_bin(self.home)),
              "timeout": 180, "additionalContextLimit": 6000}]}],
        "SubagentStart": [{"matcher": ROLE_MATCHER, "hooks": [{"type": "command",
              "command": hook_command(self.hooks, "mainframe-skill-reminder", self.event_state),
              "timeout": 2, "additionalContextLimit": 300}]}],
        "PostToolUse": [{"matcher": "^apply_patch$", "hooks": [{"type": "command",
              "command": hook_command(self.hooks, "mainframe-code-quality", self.event_state, runtime_bin(self.home)),
              "timeout": 180, "additionalContextLimit": 6000},
              {"type": "command", "command": hook_command(self.hooks, "mainframe-commit-checkpoint", self.event_state),
               "timeout": 5, "additionalContextLimit": 1000}]},
            {"matcher": "^Bash$", "hooks": [{"type": "command",
              "command": hook_command(self.hooks, "mainframe-skill-reminder", self.event_state, dispatch_sha256=dispatch_sha256),
              "timeout": 2, "additionalContextLimit": 300}]}],
        "Stop": [{"hooks": [{"type": "command",
              "command": hook_command(self.hooks, "mainframe-code-quality", self.event_state, runtime_bin(self.home)),
              "timeout": 180}]}]}
        if self.selection_binding:
            selection = self.selection_group(native_sha256)
            recorded, interpreter = self._recorded_selection(previous)
            if (recorded and native_sha256 == previous.get("native_selection_sha256")
                    and interpreter.is_file() and os.access(interpreter, os.X_OK)):
                selection = recorded
            groups["PreToolUse"].append(selection)
        groups["PreToolUse"].append(self.todo_group(dispatch_sha256))
        if extended:
            # Native controls use group/handler indices. Retain split layouts
            # on upgrades so independent disables and foreign keys keep meaning.
            if not split_shell:
                groups["PreToolUse"][0]["hooks"] = [{"type": "command",
                    "command": hook_command(self.hooks, PRE_EVENT_TRANSPORT, self.event_state,
                                            runtime_bin(self.home),
                                            dispatch_sha256=dispatch_sha256, tool_cwd_override=self.tool_cwd_override),
                    "timeout": 7, "additionalContextLimit": 1600}]
            if not split_post:
                groups["PostToolUse"][0]["hooks"] = [{"type": "command",
                    "command": hook_command(self.hooks, POST_EDIT_TRANSPORT, self.event_state, runtime_bin(self.home)),
                    "timeout": 20, "additionalContextLimit": 1600}]
            fallow = hook_command(self.hooks, "mainframe-fallow-quality", self.event_state, runtime_bin(self.home), dispatch_sha256=dispatch_sha256)
            groups["PreToolUse"].append({"matcher": "^apply_patch$", "hooks": [{
                "type": "command", "command": fallow, "timeout": 2}]})
            if split_post:
                groups["PostToolUse"].append({"matcher": "^apply_patch$", "hooks": [{
                    "type": "command", "command": fallow,
                    "timeout": 10, "additionalContextLimit": 2000}]})
            groups["SubagentStop"] = [{"hooks": [{
                "type": "command", "command": hook_command(self.hooks, "mainframe-code-quality", self.event_state, runtime_bin(self.home)),
                "timeout": 180}]}]
            if CODEX.includes(self.version):
                groups["PostToolUse"].append({"matcher": SELECTION_MATCHER, "hooks": [{
                    "type": "command",
                    "command": hook_command(self.hooks, "mainframe-skill-reminder", self.event_state, dispatch_sha256=dispatch_sha256),
                    "timeout": 2, "additionalContextLimit": 300}]})
        return groups

    def todo_group(self, dispatch_sha256=None):
        return {"matcher": "^apply_patch$", "hooks": [{"type": "command",
                "command": hook_command(self.hooks, "mainframe-todo-limits", self.event_state, dispatch_sha256=dispatch_sha256),
                "timeout": 5}]}

    def plan_todo(self):
        """Deliver the explicit backlog command and its pre-edit guard only."""
        if self.surface != "desktop" or not extended_desktop(self.version):
            raise Conflict("Todo delivery is not validated for this Codex runtime and surface.")
        if regular_bytes(self.journal) is not None:
            raise Conflict(f"Interrupted transaction needs recovery: {self.journal}")
        source = inventory(self.root)
        receipt_snapshot = observed(self.receipt_path)
        previous = self.receipt(receipt_snapshot)
        if not previous or previous.get("source") != str(self.root):
            raise Conflict("Todo delivery requires an existing same-source installation.")
        selected = {"components": {"commands": {"todo": source["components"]["commands"]["todo"]}}}
        artifacts = self.command_artifacts(selected)
        detector = self.root / source["components"]["hooks"]["mainframe-todo-limits"]["source"]
        artifacts[self.hooks / "detectors" / detector.name] = (detector.read_bytes(), 0o600, "hooks.mainframe-todo-limits", False)
        bridge = self.hooks / "bridge.py"
        bridge_mode = previous.get("files", {}).get(str(bridge), {}).get("mode", 0o600)
        artifacts[bridge] = (Path(__file__).with_name("codex_hook.py").read_bytes(), bridge_mode, "hook transport", False)
        components = {"commands.todo", "hooks.mainframe-todo-limits", "hook transport"}
        old_records = {path: record for path, record in previous.get("files", {}).items()
                       if record.get("component") in components}
        if str(bridge) not in old_records:
            raise Conflict("Todo delivery requires an existing receipted hook transport.")
        if any(Path(path) not in artifacts for path in old_records):
            raise Conflict("Todo delivery cannot migrate existing component destinations.")
        if any(str(path) in previous.get("files", {}) and str(path) not in old_records for path in artifacts):
            raise Conflict("Todo destination belongs to another receipted component.")
        changes, records = reconcile_files(artifacts, old_records, self.allowed)
        receipt = deepcopy(previous)
        receipt["files"].update(records)
        directories = set(previous.get("directories", []))
        for path in artifacts:
            parent = path.parent
            while self.allowed(parent):
                if not parent.exists():
                    directories.add(str(parent))
                parent = parent.parent
        receipt["directories"] = sorted(directories)

        hook_path = self.codex / "hooks.json"
        hook_snapshot = observed(hook_path)
        document = json.loads(hook_snapshot[0]) if hook_snapshot[0] is not None else {}
        if not isinstance(document, dict) or not isinstance(document.get("hooks", {}), dict):
            raise Conflict("hooks.json is not a native hooks object.")
        groups = document.setdefault("hooks", {}).setdefault("PreToolUse", [])
        if not isinstance(groups, list) or not all(isinstance(group, dict) for group in groups):
            raise Conflict("PreToolUse does not contain native hook groups.")
        group = self.todo_group(previous.get("dispatch_sha256"))
        def related(current):
            return ("mainframe-todo-limits" in _binding_names(current, self.hooks)
                    or any(str(self.hooks) in command and "mainframe-todo-limits" in command
                           for command in _commands(current)))
        for current in groups:
            if related(current) and current != group:
                raise Conflict("The todo hook registration was edited; preserve it for review.")
        prior_groups = receipt.setdefault("hook_groups", {}).setdefault("PreToolUse", [])
        if any(related(current) and current != group for current in prior_groups):
            raise Conflict("The receipted todo hook registration was edited; preserve it for review.")
        if group not in groups:
            groups.append(group)
            if group not in prior_groups:
                prior_groups.append(group)
        hooks = hook_snapshot[0] if hook_snapshot[0] is not None and document == json.loads(hook_snapshot[0]) else encode_json(document)
        changes.append(Change.from_snapshot(hook_path, hook_snapshot, hooks,
                       mode=hook_snapshot[1] or 0o600, component="hook registration"))
        state_snapshot = observed(self.state_path)
        state = json.loads(state_snapshot[0]) if state_snapshot[0] else {}
        if (state.get("schema_version") != 2
                or state.get("target", {}).get("config_home") != str(self.codex)
                or state.get("target", {}).get("mainframe_root") != str(self.root)
                or any(not isinstance(state.get("components", {}).get(category), dict) for category in ("commands", "hooks"))):
            raise Conflict("Todo delivery requires matching existing adaptation state.")
        changed = {change.component for change in changes if change.needed}
        for category, name, handoff in (
                ("commands", "todo", "Confirm todo appears in the slash menu after reload; explicit $todo <prose> is the documented native invocation."),
                ("hooks", "mainframe-todo-limits", "Review and trust the new PreToolUse hook in Codex Desktop; confirm an addressed over-limit patch is denied before editing.")):
            row = state["components"][category].get(name)
            if (f"{category}.{name}" in changed or (category == "hooks" and changed & {"hook transport", "hook registration"})
                    or not row or row.get("source") != source["components"][category][name]["source"]
                    or row.get("delivery") != "installed"):
                state["components"][category][name] = deepcopy(source["components"][category][name])
                set_component(state, (category, name), delivery="installed", verification="pending", next_action=handoff)
        changes.append(Change.from_snapshot(self.state_path, state_snapshot, encode_json(state), component="adaptation state"))
        changes.append(Change.from_snapshot(self.receipt_path, receipt_snapshot, encode_json(receipt), component="ownership receipt"))
        return changes, {"target": str(self.codex), "runtime_version": self.version, "surface": self.surface,
                         "delivery_mode": "existing-installation todo delivery",
                         "changes": [change.summary() for change in changes if change.needed],
                         "native_acceptance": "Reload for todo skill discovery in the slash menu; explicit $todo <prose> is documented. Literal /todo invocation remains unobserved. Review and trust the new PreToolUse hook; native acceptance remains pending."}

    def plan_skill(self, name: str):
        if self.surface != "desktop" or (self.version not in SKILL_DELIVERY_DESKTOP_RUNTIMES and not CODEX.includes(self.version)):
            raise Conflict("Skill-only delivery is not validated for this Codex runtime and surface.")
        return plan_skill_delivery(self, name, "codex", self.skills / name, self.skill_artifacts)

    def _recorded_selection(self, previous):
        """Recognize the exact old shell command, including its original interpreter."""
        groups = [g for g in previous.get("hook_groups", {}).get("PreToolUse", [])
                  if g.get("matcher") == SELECTION_MATCHER]
        if len(groups) != 1:
            return None, None
        commands = _commands(groups[0])
        if len(commands) != 1:
            return None, None
        try:
            arguments = shlex.split(next(iter(commands)))
        except ValueError:
            return None, None
        if len(arguments) < 7 or not Path(arguments[5]).is_absolute():
            return None, None
        interpreter = Path(arguments[5])
        expected = self.selection_group(previous.get("native_selection_sha256"), interpreter)
        return (expected, interpreter) if groups[0] == expected else (None, None)

    def selection_executable(self, checksum):
        return self.hooks / ("mainframe-hooks-" + checksum)

    def _selection_release(self, previous, prepare):
        """Keep existing Python trust, bind a release only on a full Desktop mapping."""
        if not self.selection_binding:
            return None, None, "not mapped"
        if self.surface != "desktop" or not extended_desktop(self.version):
            return None, None, "Python"
        prior_digest = previous.get("native_selection_sha256")
        if previous and not prior_digest and not self.promote_selection:
            return None, None, "existing Python binding"
        prior_version = previous.get("native_selection_version")
        if prior_digest and (not isinstance(prior_digest, str) or not re.fullmatch("[0-9a-f]{64}", prior_digest)
                             or not isinstance(prior_version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", prior_version)):
            raise Conflict("Unexpected hook release record in the installation receipt.")
        pin = hook_release_pin(self.root)
        if not pin:
            if self.promote_selection:
                raise Conflict("No repository hook release pin for this platform.")
            return None, None, "Python (no platform pin)"
        version, platform_key, checksum = pin
        raw = regular_bytes(self.codex / "hooks.json")
        document = json.loads(raw) if raw is not None else {}
        hooks = document.get("hooks", {}) if isinstance(document, dict) else None
        if not isinstance(hooks, dict) or not isinstance(hooks.get("PreToolUse", []), list):
            raise Conflict("Expected a native hooks object and PreToolUse hook groups.")
        existing = [g for g in hooks.get("PreToolUse", []) if isinstance(g, dict)
                    and (g.get("matcher") == SELECTION_MATCHER
                         or "mainframe-subagent-selection" in _binding_names(g, self.hooks))]
        expected, _ = self._recorded_selection(previous)
        owned = expected is not None
        if self.promote_selection and previous:
            if existing != [expected] or not owned:
                raise Conflict("Promotion requires one unchanged, installer-owned selection registration.")
            for path in (self.hooks / "bridge.py", self.hooks / "detectors/mainframe-subagent-selection.py"):
                record = previous.get("files", {}).get(str(path), {})
                data, mode = observed(path)
                if (record.get("owned") is not True or data is None or digest(data) != record.get("sha256")
                        or mode != record.get("mode")):
                    raise Conflict(f"Promotion requires unchanged, installer-owned hook support: {path}")
        elif existing and (not owned or existing != [expected]):
            if self.promote_selection or prior_digest:
                raise Conflict("Preserve the unowned or edited selection registration.")
            return None, None, "existing Python binding"
        path = self.selection_executable(checksum)
        record = previous.get("files", {}).get(str(path), {})
        if not record.get("owned") and (path.exists() or path.is_symlink()):
            if self.promote_selection or prior_digest:
                raise Conflict(f"Preserve the unowned native executable: {path}")
            return None, None, "Python (preserved foreign executable)"
        installed = regular_bytes(path)
        if installed is not None and digest(installed) == checksum:
            if prior_digest == checksum and prior_version != version:
                raise Conflict("Hook release version changed without new executable bytes.")
            return pin, installed, "pinned release"
        if not prepare:
            return pin, None, "pending download"
        data = download_hook_release(version, platform_key, checksum)
        if data is None:
            if prior_digest:
                old_path = self.selection_executable(prior_digest)
                old_record = previous.get("files", {}).get(str(old_path), {})
                old_data = regular_bytes(old_path) if old_record.get("owned") else None
                if old_data is not None and digest(old_data) == prior_digest:
                    old_pin = prior_version, platform_key, prior_digest
                    return old_pin, old_data, "previous pinned release (download unavailable)"
                raise Conflict("Hook release download unavailable. Existing registration preserved for retry.")
            if self.promote_selection:
                raise Conflict("Hook release download unavailable. Retry the requested promotion when online.")
            return None, None, "Python (release unavailable)"
        return pin, data, "pinned release"

    def plan_instruction(self, previous, instructions_reviewed, remove=False):
        instruction_path = Path(previous.get("instruction", {}).get("path", str(self.codex / "AGENTS.md")))
        if not previous.get("instruction") and (self.codex / "AGENTS.override.md").exists():
            instruction_path = self.codex / "AGENTS.override.md"
        if instruction_path not in {self.codex / "AGENTS.md", self.codex / "AGENTS.override.md"}:
            raise Conflict("Unexpected global instruction owner in receipt.")
        if previous.get("instruction") and instruction_path.name == "AGENTS.md" and (self.codex / "AGENTS.override.md").exists():
            raise Conflict("A new global override shadows the installed instruction; reconcile the owner first.")
        instruction_snapshot = observed(instruction_path)
        old_instruction = instruction_snapshot[0]
        prior_instruction = previous.get("instruction")
        outside, _ = _instruction(old_instruction, "", prior_instruction, remove=True)
        body = "" if remove else (self.root / "instructions/global.md").read_text()
        instruction, instruction_record = _instruction(old_instruction, body, prior_instruction, remove)
        user_digest = digest(outside or b"")
        review_needed = bool(not remove and outside and (
            not prior_instruction or prior_instruction.get("user_sha256") != user_digest
            or prior_instruction["sha256"] != instruction_record["sha256"]
        ))
        if review_needed and not instructions_reviewed:
            review_note = "Read the existing global instruction and canonical instructions/global.md; resolve semantic conflicts, then apply with --instructions-reviewed."
        else:
            review_note = None
        if instruction_record:
            instruction_record["path"] = str(instruction_path)
            instruction_record["user_sha256"] = user_digest
        change = Change.from_snapshot(instruction_path, instruction_snapshot, instruction,
                       mode=instruction_snapshot[1] or 0o600, component="instructions.global")
        return change, instruction_record, review_note

    def plan(self, instructions_reviewed=False, remove=False, *, prepare_native=False, dispatch_build=None, python_hooks=False):
        if regular_bytes(self.journal) is not None:
            raise Conflict(f"Interrupted transaction needs recovery: {self.journal}")
        receipt_snapshot = observed(self.receipt_path)
        source, previous = ({} if remove else inventory(self.root)), self.receipt(receipt_snapshot)
        if not remove:
            _validate_mapping(source)
        if remove and not previous:
            return [], {"changes": [], "note": "No installer-owned installation to remove."}
        artifacts = {} if remove else self.artifacts(source, previous)
        keep_dev_servers = retain_dev_servers(self, "codex", previous, artifacts, remove)
        native_sha256 = dispatch_sha256 = None
        preserved = []
        if not remove:
            if (dispatch_build or python_hooks or previous.get("dispatch_sha256")) and (
                    self.surface != "desktop" or not extended_desktop(self.version)):
                raise Conflict("Local acceleration requires a fully mapped Codex Desktop runtime.")
            if self.surface == "desktop" and self.version in CONTENT_UPDATE_RUNTIMES:
                preserved = native_dispatch.preserve_bounded_transport(
                    self, previous, artifacts, update_bridge=self.version in SELECTION_UPDATE_RUNTIMES,
                )
            dispatch_sha256, metrics = native_dispatch.prepare(
                self, "codex", previous, artifacts, dispatch_build, python_hooks)
            if dispatch_sha256 or python_hooks:
                if self.promote_selection:
                    raise Conflict("Remove local acceleration before switching to release selection.")
                if previous:
                    expected, _ = self._recorded_selection(previous)
                    current = json.loads(regular_bytes(self.codex / "hooks.json") or b"{}")
                    actual = [g for g in current.get("hooks", {}).get("PreToolUse", [])
                              if g.get("matcher") == SELECTION_MATCHER]
                    if not expected or actual != [expected]:
                        raise Conflict("Changing native dispatch requires an unchanged owned selection callback.")
                native_sha256 = dispatch_sha256
                selection_status = "local dispatch" if dispatch_sha256 else "Python"
            else:
                native_pin, executable, selection_status = self._selection_release(previous, prepare_native)
                native_sha256 = native_pin[2] if native_pin else None
                if executable is not None:
                    artifacts[self.selection_executable(native_sha256)] = (
                        executable, 0o700, "hooks.mainframe-subagent-selection", False
                    )
        marker_changes = [] if remove else migrate_disabled_markers(
            previous, self.hooks, HOOK_RENAMES, "disabled hook marker"
        )
        if not keep_dev_servers and controlled_hooks((), previous, self.hooks):
            marker_changes.extend(retire_marker(previous, self.hooks))
        changes, records = reconcile_files(
            artifacts, previous.get("files", {}), self.allowed,
            preserve_obsolete=(self.home / ".local/bin/mainframe-secret",),
        )
        if native_sha256 and selection_status != "pending download" and not records[str(self.selection_executable(native_sha256))]["owned"]:
            raise Conflict("Refusing to bind a hook executable created outside this installation.")
        changes.extend(marker_changes)
        if not remove:
            changes.extend(retire_recorded_legacy_file(
                previous, self.home / ".local/bin/secret", "shared.credentials"
            ))
        instruction_change, instruction_record, review_note = self.plan_instruction(previous, instructions_reviewed, remove)
        changes.append(instruction_change)
        desired_hooks = {} if remove else self.native_hook_groups(previous, native_sha256=native_sha256, dispatch_sha256=dispatch_sha256)
        hook_path = self.codex / "hooks.json"
        hook_snapshot = observed(hook_path)
        old_hooks = hook_snapshot[0]
        if not remove:
            old_hooks, retirement = retire_reminder_pilot(old_hooks, self.support)
            changes.extend(retirement)
        hooks, hook_groups = merge_hooks(old_hooks, desired_hooks, previous, self.hooks,
                                         keep_dev_servers=keep_dev_servers)
        changes.append(Change.from_snapshot(hook_path, hook_snapshot, hooks,
                       mode=hook_snapshot[1] or 0o600, component="hook registration"))
        config_path = self.codex / "config.toml"
        target_permission = None if remove else str(self.root / "docs/tickets/open/observations")
        config_snapshot = observed(config_path)
        config, permission, permission_note = merge_permission(config_snapshot[0], target_permission, previous.get("permission", {}))
        if remove and permission_note:
            raise Conflict(permission_note + " Preserve the ownership receipt until removal is complete.")
        changes.append(Change.from_snapshot(config_path, config_snapshot, config,
                       mode=config_snapshot[1] or 0o600, component="feedback permission"))
        report = {"target": str(self.codex), "runtime_version": self.version, "surface": self.surface,
                  "instruction_review": review_note, "permission_handoff": permission_note}
        if preserved:
            report["preserved_hook_files"] = preserved
        if remove:
            # Remove owned Codex adapter artifacts and preserve shared credential
            # support, native trust caches, and sessions.
            changes.append(Change.from_snapshot(self.receipt_path, receipt_snapshot, None, component="ownership receipt"))
            for name, owned in previous.get("disabled_markers", {}).items():
                if name not in {*HOOK_NAMES, *HOOK_RENAMES}:
                    raise Conflict("Unknown disabled hook in the receipt.")
                if owned:
                    changes.append(Change.to(self.hooks / (".disabled-" + name), None, component="disabled hook marker"))
            state_snapshot = observed(self.state_path)
            raw_state = state_snapshot[0]
            if raw_state is not None:
                prior_state = json.loads(raw_state)
                if prior_state.get("target", {}).get("config_home") == str(self.codex):
                    state_source = inventory(self.root)
                    state = reconcile_state(
                        state_source, prior_state, prior_state.get("target", {}),
                        unchanged=False,
                        pending={component: "Reinstall to restore the component."
                                 for component in component_keys(state_source)},
                        next_actions=("Codex adapter artifacts were removed. Cached callbacks remain neutral.",),
                    )
                    changes.append(Change.from_snapshot(self.state_path, state_snapshot, encode_json(state), component="adaptation state"))
        else:
            receipt = {"version": 1, "target": str(self.codex), "source": str(self.root), "files": records,
                       "instruction": instruction_record, "hook_groups": hook_groups,
                       "hook_file_created": previous.get("hook_file_created", old_hooks is None), "permission": permission,
                       "disabled_markers": previous.get("disabled_markers", {})}
            if keep_dev_servers and "dev_servers_created_events" in previous:
                receipt["dev_servers_created_events"] = previous["dev_servers_created_events"]
            report["native_selection"] = selection_status
            if previous.get("dispatch_sha256") != dispatch_sha256:
                prior_groups = previous.get("hook_groups", {})
                changed = {}
                for event, groups in hook_groups.items():
                    old = {cmd for group in prior_groups.get(event, []) for cmd in _commands(group)}
                    names = {hook_binding_name(cmd, self.hooks) for group in groups
                             for cmd in _commands(group) if cmd not in old} - {None}
                    if names:
                        changed[event] = sorted(names)
                report["dispatch_activation"] = {
                    "callbacks": changed,
                    "next": "Reload Desktop, review trust for every changed command, preserve intentional disables "
                            "and confirm the Bash and TODO guards before relying on them."
                }
            if native_sha256:
                receipt["native_selection_sha256"] = native_sha256
                if dispatch_sha256:
                    receipt["dispatch_sha256"] = report["dispatch_sha256"] = dispatch_sha256
                    receipt.update(metrics)
                    if native_dispatch.BUNDLE in metrics:
                        report[native_dispatch.BUNDLE] = metrics[native_dispatch.BUNDLE]
                else:
                    receipt["native_selection_version"] = native_pin[0]
                old_group, _ = self._recorded_selection(previous)
                if old_group not in desired_hooks.get("PreToolUse", []):
                    report["native_selection_activation"] = (
                        "After applying, review the new PreToolUse selection command in Codex Desktop "
                        "and grant native trust to activate it. Keep deliberate disables in place."
                    )
            directories = set(previous.get("directories", []))
            for path in artifacts:
                parent = path.parent
                while self.allowed(parent):
                    if not parent.exists():
                        directories.add(str(parent))
                    parent = parent.parent
            receipt["directories"] = sorted(directories)
            configuration = tomllib.loads((config or b"").decode())
            policy = {key: configuration.get(key) for key in ("sandbox_mode", "approval_policy", "permissions",
                      "permission_profile", "sandbox_workspace_write", "agents", "skills", "features")}
            fingerprint = digest(encode_json({"files": {p: r for p, r in records.items() if not r["retain"]},
                "instruction": digest(instruction_change.after or b""), "hooks": desired_hooks, "permission": permission,
                "policy": policy, "version": self.version, "adapter": digest(Path(__file__).read_bytes())}))
            receipt["fingerprint"] = fingerprint
            state_snapshot = observed(self.state_path)
            raw_state = state_snapshot[0]
            prior_state = json.loads(raw_state) if raw_state else {}
            target = {
                "product": "codex", "version": self.version, "surface": self.surface,
                "config_home": str(self.codex), "mainframe_root": str(self.root),
                "installer": "maintained Codex adapter",
            }
            unchanged = (
                prior_state.get("target", {}).get("config_home") == str(self.codex)
                and prior_state.get("target", {}).get("surface") == self.surface
                and prior_state.get("target", {}).get("version") == self.version
                and not any(change.needed for change in changes)
            )
            unsupported = unsupported_dsh_plugins(source)
            pending = {} if keep_dev_servers else {
                ("hooks", DEV_SERVERS): "Use the version-scoped Desktop dev-server installation."
            }
            if self.version not in SELECTION_UPDATE_RUNTIMES and not (
                    self.surface == "desktop" and extended_desktop(self.version)):
                pending[("hooks", "mainframe-subagent-selection")] = "Subagent-selection controls and binding require runtime validation; tested on Desktop 0.163.0-alpha.11."
            limitations = LIMITATIONS
            role_limits = {}
            unreviewed = self.surface == "desktop" and CODEX.needs_review(self.version)
            if self.surface == "desktop" and extended_desktop(self.version):
                limitations = TOOL_CWD_LIMITATIONS if self.tool_cwd_override else EXTENDED_LIMITATIONS
                role_limits = {name: READ_ONLY_ROLE_LIMIT for name in READ_ONLY_ROLES}
                if not unreviewed:
                    unsupported.update({("agents", name): reason for name, reason in role_limits.items()})
            for name, limitation in limitations.items():
                component = ("hooks", name)
                if mapping_supported(self.version, self.surface) and not unreviewed:
                    unsupported[component] = limitation + f" Confirmed mapping for Codex {self.version}."
                else:
                    pending[component] = "Recheck this hook limitation for the current runtime."
            if permission_note:
                pending[("skills", "mainframe-harness-feedback")] = permission_note
            delivered = set(component_keys(source)) - set(unsupported) - set(pending)
            if unchanged and prior_state.get("schema_version") == 2:
                next_actions = prior_state.get("next_actions", [])
                if not isinstance(next_actions, list):
                    next_actions = []
            else:
                next_actions = [
                    f"Confirm discovery in a fresh Codex {self.surface or 'current-surface'} task after any required activation or reload."
                ]
            if role_limits:
                next_actions = [action for action in next_actions if action != READ_ONLY_ROLE_ACTION]
            state = reconcile_state(
                source, prior_state, target, unchanged=unchanged,
                delivered=delivered, unsupported=unsupported, pending=pending,
                next_actions=next_actions,
            )
            for name in HOOK_NAMES:
                key = ("hooks", name)
                if key in delivered and (self.hooks / (".disabled-" + name)).exists():
                    set_component(state, key, delivery="installed", verification="pending",
                                  next_action=DISABLED_HOOK_ACTION)
            if keep_dev_servers:
                marker = self.hooks / (".disabled-" + DEV_SERVERS)
                disabled = regular_bytes(marker) is not None
                if disabled or state["components"]["hooks"][DEV_SERVERS]["verification"] == "pending":
                    set_component(state, ("hooks", DEV_SERVERS), delivery="installed", verification="pending",
                                  next_action=dev_servers_handoff("codex", self.version, disabled))
            read_only_pending = False
            for name in READ_ONLY_ROLES:
                component = ("agents", name)
                row = state["components"]["agents"][name]
                if row.get("verification") == "pending":
                    read_only_pending = True
                    set_component(
                        state, component, delivery="installed", verification="pending",
                    )
            if read_only_pending:
                state.setdefault("next_actions", [])
                if READ_ONLY_ROLE_ACTION not in state["next_actions"]:
                    state["next_actions"].append(READ_ONLY_ROLE_ACTION)
            changes.append(Change.from_snapshot(self.state_path, state_snapshot, encode_json(state), component="adaptation state"))
            changes.append(Change.from_snapshot(self.receipt_path, receipt_snapshot, encode_json(receipt), component="ownership receipt"))
        # Dependencies precede their users; registrations follow implementations;
        # the global instruction is last, followed only by local bookkeeping.
        def order(change):
            for rank, prefix in enumerate(("shared.", "skills.", "agents.", "commands.", "hooks.",
                                            "hook transport", "feedback permission", "retire reminder pilot", "hook registration",
                                            "instructions.", "disabled hook marker", "adaptation state", "ownership receipt")):
                if change.component.startswith(prefix):
                    return rank
            raise Conflict("Unmapped installation change category.")
        changes.sort(key=order)
        if not keep_dev_servers:
            report.update(retirement_report(previous, remove, "codex"))
        report["changes"] = [change.summary() for change in changes if change.needed]
        if not remove:
            report["unsupported_full_contracts"] = {
                **({**limitations, **role_limits} if mapping_supported(self.version, self.surface) and not unreviewed else {}),
                **{name: reason for (_, name), reason in unsupported_dsh_plugins(source).items()},
            }
            partial = ["mainframe-destructive-operations", "mainframe-commit-secrets", "mainframe-code-quality"]
            if self.surface == "desktop" and extended_desktop(self.version):
                partial.append("mainframe-fallow-quality")
            prefix = CODEX.evidence_prefix(self.version) if self.surface == "desktop" else ""
            report["retained_partial_bindings"] = {name: prefix + limitations[name] for name in partial}
        if not remove and selection_status == "pending download":
            path = self.selection_executable(native_sha256)
            prior = previous.get("native_selection_sha256")
            action = "repair" if prior == native_sha256 else "replace" if prior else "create"
            report["native_selection_asset"] = {
                "action": action, "path": str(path), "sha256": native_sha256, "version": native_pin[0],
            }
            report["changes"].append({"action": "create", "path": str(path),
                                      "component": "hooks.mainframe-subagent-selection"})
            # Only the read-only preview is complete. A caller must materialize
            # authenticated bytes before it can transact any part of this plan.
            return [], report
        return changes, report

    def selection_group(self, native_sha256=None, interpreter=None):
        return {"matcher": SELECTION_MATCHER, "hooks": [{"type": "command",
                "command": hook_command(self.hooks, "mainframe-subagent-selection", self.event_state,
                                        native_sha256=native_sha256, interpreter=interpreter), "timeout": 2}]}

    def bounded_update_mode(self):
        if self.version in TEXT_UPDATE_RUNTIMES:
            return "existing-installation bounded update; existing Markdown only; native definitions and executable payload unchanged"
        if self.version in SELECTION_UPDATE_RUNTIMES:
            return "existing-installation subagent-selection hook update; unrelated payload and native definitions preserved"
        if self.version in DETECTOR_UPDATE_RUNTIMES:
            return "existing-installation bounded update; owned destructive detector only; native definitions and dependencies unchanged"
        return "existing-installation bounded update; content changes and validated Stop schema repair only"

    def validate_selection_update(self, changes, previous):
        """Admit the verified new binding without expanding the runtime mapping."""
        detector = self.hooks / "detectors/mainframe-subagent-selection.py"
        bridge = self.hooks / "bridge.py"
        record = previous.get("files", {}).get(str(bridge), {})
        if record.get("owned") is not True or record.get("component") != "hook transport":
            raise Conflict("Subagent-selection update requires the existing owned hook bridge.")
        for change in changes:
            if not change.needed:
                continue
            if change.path in {self.state_path, self.receipt_path}:
                continue
            if change.path == detector and change.after is not None and change.mode == 0o600:
                continue
            if (change.path == bridge and change.after is not None
                    and change.before_mode == change.mode == record.get("mode")
                    and digest(change.before or b"") == record.get("sha256")):
                continue
            if (change.path == self.codex / "hooks.json" and change.before and change.after
                    and change.before_mode == change.mode):
                before, after = json.loads(change.before), json.loads(change.after)
                before_groups = before.get("hooks", {}).get("PreToolUse", [])
                after_groups = after.get("hooks", {}).get("PreToolUse", [])
                group = self.selection_group()
                if group not in before_groups and after_groups.count(group) == 1:
                    after_groups.remove(group)
                    if before == after:
                        continue
            raise Conflict("Subagent-selection update cannot change unrelated payload or native definitions: " + str(change.path))

    def validate_detector_update(self, changes, previous):
        """Accept only the existing canonical destructive detector's bytes."""
        detector = self.hooks / "detectors/mainframe-destructive-operations.py"
        component = "hooks.mainframe-destructive-operations"
        record = previous.get("files", {}).get(str(detector), {})
        if (record.get("component") != component or record.get("owned") is not True
                or record.get("retain")):
            raise Conflict("Detector update requires the existing installer-owned destructive detector.")
        bookkeeping = {"adaptation state": self.state_path,
                       "ownership receipt": self.receipt_path}
        for change in changes:
            if not change.needed:
                continue
            if (change.before is None or change.after is None
                    or change.before_mode != change.mode):
                raise Conflict("Detector update cannot create, remove, or change file modes: " + str(change.path))
            if change.component in bookkeeping and change.path == bookkeeping[change.component]:
                continue
            if (change.component == component and change.path == detector
                    and digest(change.before) == record.get("sha256")
                    and change.before_mode == record.get("mode")):
                continue
            raise Conflict("Detector update cannot change native definitions, dependencies, or other payload: " + str(change.path))

    def validate_content_update(self, changes, previous):
        """Select the exact existing-installation update boundary for this runtime."""
        if (self.surface != "desktop" or self.version not in CONTENT_UPDATE_RUNTIMES
                or not previous or previous.get("source") != str(self.root)):
            raise Conflict("This runtime supports only content updates to an existing same-source installation invoked from Desktop; revalidate the native mapping for other changes.")
        if self.version in SELECTION_UPDATE_RUNTIMES:
            self.validate_selection_update(changes, previous)
            return
        if self.version in DETECTOR_UPDATE_RUNTIMES:
            self.validate_detector_update(changes, previous)
            return
        self.validate_existing_text(changes, previous, markdown_only=self.version in TEXT_UPDATE_RUNTIMES)

    def validate_existing_text(self, changes, previous, *, markdown_only=False):
        """Preserve native metadata; the narrow mode excludes roles and migrations."""
        for change in changes:
            if not change.needed or change.component in {"adaptation state", "ownership receipt"}:
                continue
            if (change.before is None or change.after is None
                    or change.before_mode != change.mode):
                raise Conflict("Content update cannot create, remove, or change file modes: " + str(change.path))
            component = change.component
            if markdown_only and not (component == "instructions.global"
                    or (component.startswith(("skills.", "commands.")) and change.path.suffix == ".md")):
                raise Conflict("Text update cannot change native definitions or executable payload: " + str(change.path))
            if (component == "hook registration"
                    and _is_validated_hook_registration_update(
                        change, previous, self.hooks, self.event_state,
                        runtime_bin(self.home),
                    )):
                continue
            if component == "instructions.global":
                if previous.get("instruction", {}).get("path") != str(change.path):
                    raise Conflict("Content update cannot change the global instruction owner.")
                continue
            if str(change.path) not in previous.get("files", {}):
                raise Conflict("Content update requires an existing receipt entry: " + str(change.path))
            if component.startswith("agents."):
                before = tomllib.loads(change.before.decode())
                after = tomllib.loads(change.after.decode())
                for field in ("description", "developer_instructions"):
                    before.pop(field, None)
                    after.pop(field, None)
                if before == after:
                    continue
            elif component.startswith(("skills.", "commands.")) and change.path.suffix == ".md":
                if change.path.name != "SKILL.md":
                    continue
                # Preserve native discovery and invocation metadata except description.
                def metadata(data):
                    parts = data.decode().split("---", 2)
                    if len(parts) != 3 or parts[0].strip():
                        raise Conflict("Content update requires the existing skill frontmatter shape.")
                    return re.sub(r"^description:.*$", "", parts[1], flags=re.M)
                if metadata(change.before) == metadata(change.after):
                    continue
            raise Conflict("Content update cannot change native packaging, executable support, or permissions: " + str(change.path))

    def control(self, enabled: bool, name: str | None):
        receipt_snapshot = observed(self.receipt_path)
        receipt = self.receipt(receipt_snapshot)
        supported = controlled_hooks(HOOK_NAMES, receipt, self.hooks)
        if name is not None and name not in supported:
            raise Conflict("Unknown or uninstalled maintained Codex hook.")
        names = (name,) if name else supported
        if not receipt:
            raise Conflict("No installer-owned hooks; use the existing adapter's documented disable path.")
        markers = receipt.setdefault("disabled_markers", {})
        changes = []
        for hook in names:
            path = self.hooks / (".disabled-" + hook)
            marker_snapshot = observed(path)
            before = marker_snapshot[0]
            if hook == DEV_SERVERS and markers.get(hook) and before is not None and marker_snapshot != (b"", 0o600):
                raise Conflict("The owned development server disable marker was edited; preserve it for review.")
            if enabled:
                if before is not None and not markers.get(hook):
                    raise Conflict(f"Preserve the user-owned disable marker: {path}")
                changes.append(Change.from_snapshot(path, marker_snapshot, None, component="hook enable"))
                markers.pop(hook, None)
            else:
                markers.setdefault(hook, before is None)
                if before is None:
                    changes.append(Change.from_snapshot(path, marker_snapshot, b"", component="hook disable"))
        changes.append(Change.from_snapshot(self.receipt_path, receipt_snapshot, encode_json(receipt), component="ownership receipt"))
        state_snapshot = observed(self.state_path)
        raw_state = state_snapshot[0]
        if raw_state:
            state = json.loads(raw_state)
            if state.get("target", {}).get("config_home") == str(self.codex):
                for hook in names:
                    if hook in LIMITATIONS:
                        continue
                    set_component(
                        state, ("hooks", hook), delivery="installed", verification="pending",
                        next_action=(
                            DISABLED_HOOK_ACTION
                            if not enabled else "Verify the enabled hook on the current surface."
                        ),
                    )
                changes.insert(-1, Change.from_snapshot(self.state_path, state_snapshot, encode_json(state), component="adaptation state"))
        return changes

    def clean_event_state(self):
        # Only this transport's exact database files, after callback quiescence.
        if self.event_state.is_symlink() or not self.event_state.exists():
            return
        if self.event_state.stat().st_uid != os.getuid():
            raise Conflict("Temporary hook state has unexpected ownership.")
        for name in ("skill-reminders.sqlite3", "skill-reminders.sqlite3-journal", "skill-reminders.sqlite3-wal", "skill-reminders.sqlite3-shm",
                     "events.sqlite3", "events.sqlite3-journal", "events.sqlite3-wal", "events.sqlite3-shm",
                     "commit-checkpoint.sqlite3", "commit-checkpoint.sqlite3-journal", "commit-checkpoint.sqlite3-wal", "commit-checkpoint.sqlite3-shm"):
            path = self.event_state / name
            if path.exists() and not path.is_symlink() and path.is_file():
                path.unlink()
        for path in self.event_state.iterdir():
            if re.fullmatch(r"[0-9a-f]{32}\.json", path.name) and path.is_file() and not path.is_symlink():
                path.unlink()
            elif re.fullmatch(r"[0-9a-f]{32}\.json\.lock", path.name) and path.is_dir() and not path.is_symlink():
                path.rmdir()
        try:
            self.event_state.rmdir()
        except OSError:
            pass

    def clean_directories(self, receipt: dict):
        for raw in sorted(receipt.get("directories", []), key=len, reverse=True):
            path = Path(raw)
            if self.allowed(path) and not path.is_symlink():
                try:
                    path.rmdir()
                except OSError:
                    pass
