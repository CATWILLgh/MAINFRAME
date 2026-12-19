"""Maintained ZCode Desktop mapping; no model calls or native acceptance campaign."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from . import native_bundle, native_dispatch
from .desktop import ZCODE
from .dev_servers import (NAME as DEV_SERVERS, supported as supports_dev_servers, controlled_hooks,
                          dev_servers_handoff, retain_dev_servers, retained_registration,
                          retirement_report, retire_marker, retire_registration)
from .core import (Change, Conflict, digest, encode_json, json_change, migrate_disabled_markers,
                   observed, regular_bytes, reconcile_files, retire_recorded_legacy_file)
from .runtime import CODE_QUALITY_TOOLS, FALLOW_TOOLS, runtime_bin
from .shared import (QUALITY_RULES, inventory, _instruction, plan_skill_delivery, quality_support, render_skill_artifacts,
                     MAPPED_ROLES, READ_ONLY_ROLES as READ_ONLY, required_method, unsupported_dsh_plugins)
from .state import reconcile_state, set_component

KNOWN_RUNTIME = "3.11.2.6792"
CURRENT_DESKTOP_RUNTIME = ZCODE.reviewed[-1]
EXTENDED_HOOK_RUNTIMES = {"3.17.1.9553", "3.18.0.10300", "3.18.2.10443", "4.1.2.11125"}
FULL_MAPPING_RUNTIMES = {KNOWN_RUNTIME, "3.14.4.7912"} | EXTENDED_HOOK_RUNTIMES
CONTENT_UPDATE_RUNTIMES = {"3.14.3.7762"}
SKILL_DELIVERY_RUNTIMES = {"3.14.5.7961"}
SINGLE_SKILL_RUNTIMES = FULL_MAPPING_RUNTIMES | {"3.17.2.9661"}
PROJECT_HARNESS_SKILL_RUNTIME = "4.0.0.10870"
TODO_HOOK = "mainframe-todo-limits"
ROOT_START_MATCHER = "startup|clear|resume|fork"
SHELL_HOOK_NAMES = ("mainframe-secret-access", "mainframe-rg-short-replace", "mainframe-destructive-operations", "mainframe-commit-secrets")
PRE_SHELL_TRANSPORT = "mainframe-pre-shell"
PRE_EVENT_TRANSPORT = "mainframe-before-shell"
POST_EDIT_TRANSPORT = "mainframe-post-edit"
SKILL_REMINDER = "mainframe-skill-reminder"
DELEGATION_MATCHER = "Agent|Task"
HOOK_NAMES = (*SHELL_HOOK_NAMES, "mainframe-code-quality", "mainframe-commit-checkpoint", TODO_HOOK, "mainframe-fallow-quality")
RUNTIME_TOOLS = CODE_QUALITY_TOOLS
HOOK_RENAMES = {
    "secret-access": "mainframe-secret-access",
    "rg-short-replace": "mainframe-rg-short-replace",
    "destructive-operations": "mainframe-destructive-operations",
    "commit-secrets": "mainframe-commit-secrets",
    "code-quality": "mainframe-code-quality",
}
LEGACY_HOOKS = (*SHELL_HOOK_NAMES, "mainframe-code-quality", "mainframe-commit-checkpoint")
LEGACY_BRIDGE_SHA256 = "5761f656b9ead923dd48b91adb02935bcba3d922155464a19ae0205a520e75d8"
COMPATIBLE_UPDATE_BRIDGE_SHA256 = {
    # Split four-process transport delivered before the bounded consolidation.
    "7f106b9fd50bf03f11dcbad11c83a24ffb9b94a1f2a9fa06422abcc03e9736fe",
    # First consolidated transport, before current clear/compact root capture.
    "bf1ed8e64b9cbcb94baaefc23f15efefdef33583d80856d0250cf2ea4321e7c5",
}
UNSUPPORTED = {
    "mainframe-code-quality": "The core edit lifecycle and revalidating completion guard are installed. The full contract remains unsupported because Stop drops advisory-only output unless it forces another model turn.",
    "mainframe-fallow-quality": "ZCode Stop delivers completion advice only by continuing the model; the canonical non-blocking completion advisory is unsupported in this build.",
    SKILL_REMINDER: "ZCode hook callbacks do not expose the effective skill policy. Automatic skill suggestions are unavailable.",
}
CURRENT_UNSUPPORTED = {
    **UNSUPPORTED,
    "mainframe-code-quality": "The attributed Write/Edit lifecycle and revalidating Stop guard are retained. Non-blocking completion advice has no model channel. The adapter requests at most one repair continuation and retains unresolved findings for a later completion check. Ordinary Agent/Task subagents do not inherit hook runners.",
    "mainframe-fallow-quality": "Immediate PostToolUse advice is retained for exact native Write/Edit TS/JS responses, using an in-memory diff without source retention. Stop advice reaches the model only through another continuation. Ordinary Agent/Task subagents do not inherit hook runners.",
    "mainframe-subagent-selection": "The native Agent input exposes neither per-call model nor reasoning effort; a strict guard requires both controls. User role model/thoughtLevel presets are preserved, but they are not explicit per-call selection. No safe preventive binding is installed.",
}
HOOK_SCOPE = "Primary runtime mapping. Ordinary Agent/Task subagents do not inherit the hook runner. Workflow-child delivery is unverified."
DELEGATION_LIMIT = (UNSUPPORTED[SKILL_REMINDER] + " PostToolUse retains delegation advice for the primary caller only.")
AUTOMATION_SKILL_COMMANDS = {"mainframe-tickets-find"}
NATIVE_AGENT_SETTING_KEYS = ("color", "model", "thoughtLevel", "injectAgentsMd")
RELOAD_OPTION = (
    "If /reload is available, send it alone only in an idle task with no queued messages, "
    "active goal, background jobs, subagents or workflows. It interrupts work and clears the queue. "
    "Otherwise use a new session."
)
OPEN_SESSION_ACTION = "Open a new ZCode Desktop session to load the delivered registrations."
REFRESH_SKILLS_ACTION = "In ZCode Settings, refresh Skills once, then open a new Desktop session to load the delivered registrations."


def mapping_supported(version: str | None) -> bool:
    return version in FULL_MAPPING_RUNTIMES or ZCODE.includes(version)


def extended_desktop(version: str | None) -> bool:
    return version in EXTENDED_HOOK_RUNTIMES or ZCODE.includes(version)


def runtime_tools(version: str | None, surface: str | None) -> tuple[str, ...]:
    extended = extended_desktop(version)
    return CODE_QUALITY_TOOLS + FALLOW_TOOLS if extended and surface == "desktop" else RUNTIME_TOOLS


def supports_single_skill(version: str | None, name: str) -> bool:
    return version in SINGLE_SKILL_RUNTIMES or ZCODE.includes(version) or (
        version == PROJECT_HARNESS_SKILL_RUNTIME and name == "mainframe-project-harness"
    )


def desktop_version(app: Path) -> str:
    info = app / "Contents/Info.plist"
    with info.open("rb") as stream:
        data = plistlib.load(stream)
    if data.get("CFBundleIdentifier") != "dev.zcode.app":
        raise Conflict("The selected application is not ZCode Desktop.")
    version = data.get("CFBundleVersion")
    if not isinstance(version, str):
        raise Conflict("ZCode Desktop has no usable build version.")
    return version


def hook_registration(base: Path, name: str, state: Path, timeout_ms: int = 5000,
                      analyzer_bin: Path | None = None, *, dispatch_sha256=None) -> dict:
    # The system-shell guard is stored in native config, not in a removable file.
    script = ('[ -e "$1/.disabled-$4" ] && exit 0; '
              '[ -f "$1/bridge.py" ] || exit 0; [ -x "$2" ] || exit 0; '
              + native_dispatch.prefix("zcode", dispatch_sha256)
              + ('PATH="${3:+$3:}$PATH" ' if not analyzer_bin else 'PATH="$3:$PATH" ')
              + 'PYTHONDONTWRITEBYTECODE=1 '
              '"$2" -B "$1/bridge.py" "$4" "$5" 2>/dev/null || :')
    return {"type": "process", "command": "/bin/sh", "args": ["-c", script, "mainframe-hook",
            str(base), str(Path(sys.executable).resolve()), str(analyzer_bin or ""), name, str(state)],
            "enabled": True, "timeoutMs": timeout_ms}


def _has_delegation(receipt):
    return any(group.get("matcher") == DELEGATION_MATCHER and hook.get("args", [])[-2:-1] == [SKILL_REMINDER]
               for group in receipt.get("hook_groups", {}).get("PostToolUse", []) for hook in group["hooks"])


def _refresh_owned_groups(events, prior_groups, desired_groups):
    """Keep each validated transport in place across interpreter and wrapper changes."""
    def transport(hook):
        args = hook.get("args")
        if isinstance(args, list) and len(args) == 2 and isinstance(args[1], str):
            return args[1]  # Adopted Python bridge: [script, detector].
        if not isinstance(args, list) or len(args) < 2 or not isinstance(args[-2], str):
            raise Conflict("Unrecognized owned ZCode callback.")
        return args[-2]

    def transports(group):
        return [transport(hook) for hook in group["hooks"]]

    for event, groups in prior_groups.items():
        if not groups:
            continue
        current = events[event]
        desired = desired_groups.get(event, [])
        toggles = {transport(hook): hook["enabled"] for group in groups for hook in group["hooks"]}
        if len(toggles) != sum(len(group["hooks"]) for group in groups):
            raise Conflict("Duplicate owned ZCode transport.")
        for group in desired:
            for hook in group["hooks"]:
                hook["enabled"] = toggles.get(transport(hook), hook["enabled"])
        for old in groups:
            matches = [group for group in desired if transports(group) == transports(old)]
            if not matches:
                continue  # Split and combined transports have separate migration rules.
            if len(matches) != 1:
                raise Conflict("Ambiguous ZCode callback migration.")
            replacement = matches[0]
            current[current.index(old)] = deepcopy(replacement)
            old.update(replacement)


def _scoped_binding(groups, name):
    try:
        matches = [(event, group) for event, entries in groups.items() for group in entries
                   if any(name in hook.get("args", []) for hook in group["hooks"])]
    except (AttributeError, TypeError, KeyError) as error:
        raise Conflict("Unexpected ZCode hook configuration.") from error
    if len(matches) != 1 or matches[0][0] != "PreToolUse":
        raise Conflict("Missing or duplicate ZCode hook binding: " + name)
    return matches[0][1]


def _legacy_todo(group):
    legacy = deepcopy(group)
    args = legacy["hooks"][0]["args"]
    args[1] = args[1].replace('PATH="${3:+$3:}$PATH"', 'PATH="$3:$PATH"')
    return legacy


def _legacy_hook_registration(base: Path, name: str, state: Path,
                              timeout_ms: int = 5000) -> dict:
    """Return the exact pre-runtime-path callback for bounded upgrades."""
    script = ('[ -e "$1/.disabled-$3" ] && exit 0; '
              '[ -f "$1/bridge.py" ] || exit 0; [ -x "$2" ] || exit 0; '
              'PYTHONDONTWRITEBYTECODE=1 "$2" -B "$1/bridge.py" "$3" "$4" 2>/dev/null || :')
    return {"type": "process", "command": "/bin/sh", "args": ["-c", script, "mainframe-hook",
            str(base), str(Path(sys.executable).resolve()), name, str(state)],
            "enabled": True, "timeoutMs": timeout_ms}


def _is_validated_hook_config_update(before: bytes, after: bytes, base: Path, state: Path,
                                     analyzer_bin: Path) -> bool:
    try:
        old = json.loads(before)
        new = json.loads(after)
        old_group = old["hooks"]["events"]["PreToolUse"][0]
        new_group = new["hooks"]["events"]["PreToolUse"][0]
        old_start = old["hooks"]["events"]["SessionStart"][0]
        new_start = new["hooks"]["events"]["SessionStart"][0]
        old_names = [hook["args"][-2] for hook in old_group["hooks"]]
        new_names = [hook["args"][-2] for hook in new_group["hooks"]]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        return False
    if old_group.get("matcher") != "Bash" or new_group.get("matcher") != "Bash":
        return False
    expected = deepcopy(old)
    changed = False
    if old_names != new_names:
        if old_names != list(SHELL_HOOK_NAMES) or new_names != [PRE_SHELL_TRANSPORT]:
            return False
        expected["hooks"]["events"]["PreToolUse"][0]["hooks"] = new_group["hooks"]
        changed = True
    if old_start.get("matcher") != new_start.get("matcher"):
        if (
            old_start.get("matcher") not in {"startup|resume", "startup|clear|compact|resume"}
            or new_start.get("matcher") != ROOT_START_MATCHER
            or set(old_start) != {"matcher", "hooks"}
            or set(new_start) != {"matcher", "hooks"}
        ):
            return False
        expected["hooks"]["events"]["SessionStart"][0]["matcher"] = new_start["matcher"]
        changed = True
    variants = {
        ("PreToolUse", "Bash"): [(PRE_SHELL_TRANSPORT, 5000), (PRE_EVENT_TRANSPORT, 7000)],
        ("PreToolUse", "Write|Edit"): [("mainframe-code-quality", 30000), (TODO_HOOK, 5000)],
        ("PostToolUse", "Write|Edit"): [("mainframe-code-quality", 60000), ("mainframe-commit-checkpoint", 5000), (POST_EDIT_TRANSPORT, 20000)],
        ("PostToolUseFailure", "Write|Edit"): [("mainframe-code-quality", 30000)],
        ("Stop", None): [("mainframe-code-quality", 60000)],
        ("SessionStart", ROOT_START_MATCHER): [("mainframe-destructive-operations", 5000)],
    }
    for event, groups in expected.get("hooks", {}).get("events", {}).items():
        for group in groups:
            for name, timeout in variants.get((event, group.get("matcher")), []):
                old_callback = _legacy_hook_registration(base, name, state, timeout)
                new_callback = hook_registration(base, name, state, timeout,
                                                 None if name == TODO_HOOK else analyzer_bin)
                for index, callback in enumerate(group.get("hooks", [])):
                    if callback == old_callback:
                        group["hooks"][index] = new_callback
                        changed = True
    return changed and expected == new


def command_body(text: str, legacy=False) -> bytes:
    if legacy:
        text = re.sub(r"<!-- (?:END )?MAINFRAME OPTIONAL BLOCK: [^\n]*\n?", "", text)
    else:
        text = re.sub(r"<!-- MAINFRAME OPTIONAL BLOCK: native-primary-memory.*?<!-- END MAINFRAME OPTIONAL BLOCK: native-primary-memory -->\n?", "", text, flags=re.S)
    title = text.splitlines()[0].lstrip("# ")
    # A plain scalar exactly matches the inspected legacy format for these titles.
    if any(token in title for token in (": ", "\n", "#")):
        title = json.dumps(title)
    return ("---\ndescription: " + title + "\n---\n\n" + text.strip() + "\n").encode()


def command_skill_body(text: str, name: str) -> bytes:
    description = (
        "Load only when the user or automation instructions "
        f"explicitly request /{name} or ${name}."
    )
    return (
        "---\nname: " + name + "\ndescription: " + json.dumps(description) +
        "\n---\n\nImplicit selection grants no authority. Check the original request "
        f"for /{name} or ${name} before proceeding.\n\n" + text.strip() + "\n"
    ).encode()


def _yaml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value))


def _frontmatter(data: bytes) -> tuple[dict, str] | None:
    try:
        lines = data.decode().splitlines()
    except UnicodeDecodeError:
        return None
    if not lines or lines[0] != "---":
        return None
    try:
        end = lines.index("---", 1)
    except ValueError:
        return None
    fields = {}
    index = 1
    while index < end:
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*):(?: (.*))?", lines[index])
        if not match:
            return None
        key, raw = match.groups()
        if raw not in (None, ""):
            try:
                fields[key] = json.loads(raw)
            except json.JSONDecodeError:
                fields[key] = raw
            index += 1
            continue
        values = []
        index += 1
        while index < end and lines[index].startswith("  - "):
            item = lines[index][4:]
            try:
                values.append(json.loads(item))
            except json.JSONDecodeError:
                values.append(item)
            index += 1
        fields[key] = values
    return fields, "\n".join(lines[end + 1:]).strip()


def _agent_settings(data: bytes) -> dict | None:
    parsed = _frontmatter(data)
    if parsed is None:
        return None
    fields, _ = parsed
    return {key: fields[key] for key in NATIVE_AGENT_SETTING_KEYS if key in fields}


def _agent_core_digest(data: bytes) -> str | None:
    parsed = _frontmatter(data)
    if parsed is None:
        return None
    fields, body = parsed
    core = {key: value for key, value in fields.items()
            if key not in NATIVE_AGENT_SETTING_KEYS}
    return digest(encode_json({"fields": core, "body": body}))


def _compatible_agent_settings(current: bytes, expected: bytes) -> dict | None:
    current_parsed, expected_parsed = _frontmatter(current), _frontmatter(expected)
    if current_parsed is None or expected_parsed is None:
        return None
    current_fields, current_body = current_parsed
    expected_fields, expected_body = expected_parsed
    current_core = {key: value for key, value in current_fields.items()
                    if key not in NATIVE_AGENT_SETTING_KEYS}
    if current_core != expected_fields or current_body != expected_body:
        return None
    return {key: current_fields[key] for key in NATIVE_AGENT_SETTING_KEYS
            if key in current_fields}


def role_body(text: str, name: str, skills: dict, native_settings: dict | None = None) -> bytes:
    description = re.search(r"^Description: (.+)$", text, re.M).group(1)
    method = required_method(text, name, skills)
    body = text[text.index("Required method:"):]
    # A skills allowlist would hide project methods and supporting skills.
    directive = f"Required method: call Skill for `{method}` before work unless already loaded."
    if name not in READ_ONLY:
        directive += " Check edits directly. Parent hooks may be absent."
    body = re.sub(r"^Required method: .+$", lambda _: directive, body, flags=re.M)
    native_settings = native_settings or {}
    quoted = bool(native_settings)
    header = "---\nname: " + (json.dumps(name) if quoted else name) + "\ndescription: " + (
        json.dumps(description) if quoted else description
    ) + "\n"
    for key in ("color", "model", "thoughtLevel"):
        if key in native_settings:
            value = native_settings[key]
            rendered = (str(value) if key in {"color", "thoughtLevel"}
                        and isinstance(value, str)
                        and re.fullmatch(r"[A-Za-z0-9_.:-]+", value)
                        else _yaml_scalar(value))
            header += key + ": " + rendered + "\n"
    if name in READ_ONLY:
        header += "disallowedTools:\n  - Edit\n  - Write\n"
    if "injectAgentsMd" in native_settings:
        header += "injectAgentsMd: " + _yaml_scalar(native_settings["injectAgentsMd"]) + "\n"
    return (header + "---\n\n" + body.strip() + "\n").encode()


class ZCode:
    def __init__(self, root: Path, home: Path, zcode_home: Path | None = None,
                 version: str | None = None, surface="desktop", adopt_existing=False, *, require_credential_index=True):
        self.root, self.home = root.resolve(), home.resolve()
        self.zcode = (zcode_home or self.home / ".zcode").resolve()
        self.skills, self.agents, self.commands = [self.zcode / n for n in ("skills", "agents", "commands")]
        self.support = self.zcode / "mainframe"
        self.hooks = self.support / "hooks"
        self.legacy = self.zcode / "hooks/mainframe"
        self.receipt_path = self.support / "installation.json"
        self.journal = self.support / "recovery.json"
        self.lock_path = self.zcode / ".mainframe-install.lock"
        self.config = self.zcode / "cli/config.json"
        self.state_path = self.root / "ADAPTATION.zcode.json"
        self.index = self.root / "shared/credentials/credentials-index.md"
        # Credential metadata stays at its established source when code moves.
        # The exact retained path is anchored to the receipt's credential source,
        # never accepted from an arbitrary out-of-bound file row.
        raw_receipt = regular_bytes(self.receipt_path)
        if raw_receipt is not None:
            prior = json.loads(raw_receipt)
            if prior.get("version") == 1 and prior.get("target") == str(self.zcode):
                credential_source = Path(prior.get("credential_source", prior.get("source", "")))
                if not credential_source.is_absolute() or ".." in credential_source.parts:
                    raise Conflict("ZCode receipt has no valid absolute credential source.")
                index = credential_source / "shared/credentials/credentials-index.md"
                row = prior.get("files", {}).get(str(index), {})
                if row.get("retain") is True and row.get("component") == "shared.credentials index":
                    if require_credential_index and (not index.is_file() or index.is_symlink()):
                        raise Conflict("Retained ZCode credential index is unavailable; reconcile it before updating.")
                    self.index = index
        self.event_state = Path(tempfile.gettempdir()).resolve() / ("mainframe-zcode-rg-" + digest(str(self.zcode).encode())[:24])
        self.version, self.surface, self.adopt_existing = version, surface, adopt_existing

    def allowed(self, path: Path) -> bool:
        if not path.is_absolute() or ".." in path.parts:
            return False
        if path in {self.config, self.zcode / "AGENTS.md", self.state_path, self.index,
                    self.home / ".local/bin/mainframe-secret", self.home / ".local/bin/secret",
                    self.receipt_path}:
            return True
        if path == self.support or path.is_relative_to(self.hooks) or path == self.legacy or path.is_relative_to(self.legacy):
            return True
        for base in (self.skills, self.agents, self.commands):
            if path.is_relative_to(base):
                parts = path.relative_to(base).parts
                if base == self.commands and parts == ("todo.md",):
                    return True
                return bool(parts and re.fullmatch(
                    r"(?:mainframe-[a-z0-9-]+|project-skill|tickets-(?:find|refine|implement|verify))(?:\.md)?",
                    parts[0],
                ))
        return False

    def receipt(self, snapshot=None):
        raw = snapshot[0] if snapshot is not None else regular_bytes(self.receipt_path)
        if raw is None:
            return {}
        record = json.loads(raw)
        if record.get("version") != 1 or record.get("target") != str(self.zcode):
            raise Conflict("ZCode receipt has a different target or unsupported format.")
        for path in record.get("files", {}):
            if not self.allowed(Path(path)):
                raise Conflict("Unexpected owned ZCode file: " + path)
        return record

    def skill_artifacts(self, source: dict) -> dict:
        return render_skill_artifacts(self.root, self.skills, self.index, source)

    def plan_skill(self, name: str):
        if self.surface != "desktop" or not supports_single_skill(self.version, name):
            raise Conflict("Skill-only delivery is not validated for this ZCode build and surface.")
        destination = self.skills / name
        changes, report = plan_skill_delivery(
            self, name, "zcode", destination, self.skill_artifacts, refresh=REFRESH_SKILLS_ACTION
        )
        if self.version == PROJECT_HARNESS_SKILL_RUNTIME:
            for change in changes:
                if not change.needed or change.path in (self.state_path, self.receipt_path):
                    continue
                if (not change.path.is_relative_to(destination) or change.path.suffix != ".md"
                        or change.after is None or change.mode != 0o644
                        or change.before_mode not in (None, change.mode)):
                    raise Conflict("This ZCode build supports additions and updates of non-executable Markdown only: "
                                   + str(change.path))
        return changes, report

    def hook_artifacts(self, *, delegation=False):
        names = (*HOOK_NAMES, SKILL_REMINDER) if delegation else HOOK_NAMES
        detectors = {self.hooks / "detectors" / (name + ".py"): (
            (self.root / "hooks" / (name + ".py")).read_bytes(), 0o600, "hooks." + name, False)
            for name in names if name != "mainframe-fallow-quality"
            or extended_desktop(self.version)}
        detectors[self.hooks / "bridge.py"] = (
            Path(__file__).with_name("zcode_hook.py").read_bytes(), 0o600, "hook transport", False)
        detectors.update(quality_support(self.root, self.hooks))
        return detectors

    def artifacts(self, source, previous=None):
        result = self.skill_artifacts(source)

        def add(path, data, component, mode=0o600, retain=False):
            if path in result:
                raise Conflict("Duplicate ZCode destination: " + str(path))
            result[path] = (data, mode, component, retain)

        if set(source["components"]["agents"]) != MAPPED_ROLES:
            raise Conflict("A new role requires a ZCode permission mapping.")
        for name, entry in source["components"]["agents"].items():
            role = role_body((self.root / entry["source"]).read_text(), name, source["components"]["skills"])
            add(self.agents / (name + ".md"), role, "agents." + name)
        for name, entry in source["components"]["commands"].items():
            text = (self.root / entry["source"]).read_text()
            add(self.commands / (name + ".md"), command_body(text), "commands." + name)
            if name in AUTOMATION_SKILL_COMMANDS:
                add(self.skills / name / "SKILL.md", command_skill_body(text, name), "commands." + name)
        hook_files = self.hook_artifacts(delegation=ZCODE.includes(self.version))
        for path, (data, mode, component, retain) in hook_files.items():
            add(path, data, component, mode, retain)
        helper = self.home / ".local/bin/mainframe-secret"
        located = shutil.which("mainframe-secret") if self.home == Path.home().resolve() else None
        active = Path(located) if located else helper
        expected = (self.root / "shared/credentials/mainframe-secret").read_bytes()
        prior_helper = (previous or {}).get("files", {}).get(str(helper), {})
        if active == helper and (prior_helper.get("owned") or regular_bytes(helper) in (None, expected)):
            add(helper, expected, "shared.credentials", 0o755)
        else:
            probe = subprocess.run([str(active), "help"], capture_output=True, timeout=10)
            if probe.returncode or not all(t in probe.stdout for t in (b"mainframe-secret run NAME", b"mainframe-secret get NAME", b"mainframe-secret copy NAME", b"mainframe-secret set NAME --clipboard")):
                raise Conflict("Existing mainframe-secret helper needs compatibility review; no credential stores were read.")
        add(self.index, (self.root / "shared/credentials/credentials-index.template.md").read_bytes(), "shared.credentials index", retain=True)
        return result

    def adopt(self, source, artifacts, state, config):
        if state.get("target", {}).get("product_id") != "zcode":
            raise Conflict("--adopt-existing requires the inspected manual ZCode state; it does not claim arbitrary files.")
        previous = {"version": 1, "target": str(self.zcode), "source": str(self.root), "files": {},
                    "hook_groups": {}, "adopted_legacy": True}
        for path, (data, mode, component, retain) in artifacts.items():
            raw = regular_bytes(path)
            if raw is None or component in ("shared.credentials", "shared.credentials index"):
                continue
            compatible = [data]
            if path == self.commands / "mainframe-init.md":
                compatible.append(command_body((self.root / "commands/mainframe-init.md").read_text(), legacy=True))
            if raw not in compatible:
                raise Conflict("Manual ZCode file differs from the known adaptation; preserve and review: " + str(path))
            previous["files"][str(path)] = {"sha256": digest(raw), "mode": path.stat().st_mode & 0o777,
                                           "owned": True, "retain": retain, "component": component}
        bridge = regular_bytes(self.legacy / "zcode_hook.py")
        if bridge is not None:
            if digest(bridge) != LEGACY_BRIDGE_SHA256:
                raise Conflict("Manual ZCode hook wrapper changed; use scoped retirement before adoption.")
            # Retain old callable files for cached sessions. Disable markers are
            # created before config switches; old callbacks then remain neutral.
            for p in (self.legacy / "zcode_hook.py", *(self.legacy / "detectors" / (n + ".py") for n in LEGACY_HOOKS)):
                raw = regular_bytes(p)
                if raw is None or (p.name != "zcode_hook.py" and raw != (self.root / "hooks" / p.name).read_bytes()):
                    raise Conflict("Manual detector changed or missing: " + str(p))
                artifacts[p] = (raw, p.stat().st_mode & 0o777, "retained legacy callback", True)
            for n in LEGACY_HOOKS:
                artifacts[self.legacy / (".disabled-" + n)] = (b"", 0o600, "legacy hook disable", True)
            for event, groups in config.get("hooks", {}).get("events", {}).items():
                owned = []
                for group in groups:
                    callbacks = group.get("hooks", [])
                    matches = [h for h in callbacks if str(self.legacy / "zcode_hook.py") in h.get("args", [])]
                    if matches:
                        expected_matcher = None if event == "Stop" else "Bash" if group.get("matcher") == "Bash" and event == "PreToolUse" else "Write|Edit"
                        expected_keys = {"hooks"} if event == "Stop" else {"hooks", "matcher"}
                        if (event not in {"PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"}
                                or set(group) != expected_keys or group.get("matcher") != expected_matcher
                                or len(matches) != len(callbacks)):
                            raise Conflict("Mixed or edited manual hook group needs scoped retirement.")
                        seen = set()
                        for h in matches:
                            name = h["args"][-1]
                            allowed_names = set(LEGACY_HOOKS) - {"mainframe-code-quality"} if expected_matcher == "Bash" else {"mainframe-code-quality"}
                            timeout = 10000 if expected_matcher == "Bash" else 60000 if event == "Stop" else 30000
                            expected = {"type": "process", "command": "/usr/local/bin/python3",
                                        "args": [str(self.legacy / "zcode_hook.py"), name],
                                        "enabled": True, "timeoutMs": timeout}
                            if name not in allowed_names or name in seen or h != expected:
                                raise Conflict("Edited manual hook callback needs scoped retirement.")
                            seen.add(name)
                        owned.append(deepcopy(group))
                if owned:
                    previous["hook_groups"][event] = owned
        return previous

    def merge_config(self, raw, previous, remove, keep_dev_servers=False, dispatch_sha256=None):
        cfg = json.loads(raw) if raw else {}
        if not isinstance(cfg, dict):
            raise Conflict("ZCode config must be a JSON object.")
        hooks = cfg.setdefault("hooks", {})
        if (not isinstance(hooks, dict) or not isinstance(hooks.get("events", {}), dict)
                or not isinstance(hooks.get("enabled", True), bool)):
            raise Conflict("ZCode hooks configuration has an unsupported shape.")
        events = hooks.setdefault("events", {})
        for event, groups in events.items():
            if not isinstance(event, str) or not isinstance(groups, list) or any(
                not isinstance(group, dict) or not isinstance(group.get("hooks"), list)
                or any(not isinstance(hook, dict) for hook in group["hooks"]) for group in groups
            ):
                raise Conflict("ZCode hook groups have an unsupported shape; preserve the configuration.")
        if "skills" in cfg and not isinstance(cfg["skills"], dict):
            raise Conflict("ZCode skill overrides must be an object.")
        dev_group = None
        if keep_dev_servers:
            dev_group = retained_registration(events, previous, "zcode", self.hooks)
            prior_groups = deepcopy(previous["hook_groups"])
        else:
            prior_groups = retire_registration(events, previous, "zcode", self.hooks)
        def callback_key(callback):
            return json.dumps({key: value for key, value in callback.items() if key != "enabled"}, sort_keys=True)
        def group_key(group):
            return {**group, "hooks": [callback_key(hook) for hook in group["hooks"]]}
        if extended_desktop(self.version):
            for event, groups in prior_groups.items():
                for index, group in enumerate(groups):
                    matches = [candidate for candidate in events.get(event, [])
                               if group_key(candidate) == group_key(group)]
                    if len(matches) != 1 or any(not isinstance(hook.get("enabled"), bool) for hook in matches[0]["hooks"]):
                        raise Conflict("An owned ZCode hook registration was edited or duplicated; preserve it for review.")
                    groups[index] = deepcopy(matches[0])
        owned = {}
        desired_groups = {}
        if not remove:
            quality = lambda timeout: hook_registration(
                self.hooks, "mainframe-code-quality", self.event_state, timeout,
                runtime_bin(self.home),
            )
            desired_groups = {
                "PreToolUse": [
                    {"matcher": "Bash", "hooks": [hook_registration(
                        self.hooks, PRE_EVENT_TRANSPORT, self.event_state, 7000, runtime_bin(self.home), dispatch_sha256=dispatch_sha256,
                    )]},
                    {"matcher": "Write|Edit", "hooks": [quality(30000)]},
                    {"matcher": "Write|Edit", "hooks": [hook_registration(self.hooks, TODO_HOOK, self.event_state, dispatch_sha256=dispatch_sha256)]},
                ],
                "PostToolUse": [{"matcher": "Write|Edit", "hooks": [quality(60000), hook_registration(self.hooks, "mainframe-commit-checkpoint", self.event_state, 5000, runtime_bin(self.home))]}],
                "PostToolUseFailure": [{"matcher": "Write|Edit", "hooks": [quality(30000)]}],
                "Stop": [{"hooks": [quality(60000)]}],
                "SessionStart": [{"matcher": ROOT_START_MATCHER, "hooks": [hook_registration(
                    self.hooks, "mainframe-destructive-operations", self.event_state,
                    analyzer_bin=runtime_bin(self.home),
                )]}],
            }
            if dev_group is not None:
                desired_groups["SessionStart"].append(dev_group)
            prior_shell = [group for group in prior_groups.get("PreToolUse", [])
                           if group.get("matcher") == "Bash"
                           and any(hook.get("args", [])[-2:-1] in
                                   ([PRE_SHELL_TRANSPORT], *([name] for name in SHELL_HOOK_NAMES))
                                   for hook in group.get("hooks", []))]
            shell_split_disabled = any(hook.get("enabled") is False
                                       for group in prior_shell for hook in group.get("hooks", []))
            if shell_split_disabled:
                desired_groups["PreToolUse"][:1] = prior_shell
            if extended_desktop(self.version):
                desired_groups["PostToolUse"].append({"matcher": "Write|Edit", "hooks": [hook_registration(
                    self.hooks, "mainframe-fallow-quality", self.event_state, 10000, runtime_bin(self.home))]})
            # Preserve independently disabled native callbacks until the user
            # chooses to re-enable them. A migrated composite keeps its own bit.
            split_disabled = any(
                hook.get("enabled") is False
                and hook.get("args", [])[-2:-1] in (["mainframe-code-quality"], ["mainframe-commit-checkpoint"], ["mainframe-fallow-quality"])
                for group in prior_groups.get("PostToolUse", [])
                if group.get("matcher") == "Write|Edit"
                for hook in group.get("hooks", [])
            )
            if not split_disabled:
                desired_groups["PostToolUse"] = [
                    group for group in desired_groups["PostToolUse"]
                    if group.get("matcher") != "Write|Edit"
                ]
                post = hook_registration(self.hooks, POST_EDIT_TRANSPORT, self.event_state, 20000, runtime_bin(self.home))
                for group in prior_groups.get("PostToolUse", []):
                    for hook in group.get("hooks", []):
                        if group.get("matcher") == "Write|Edit" and hook.get("args", [])[-2:-1] == [POST_EDIT_TRANSPORT]:
                            post["enabled"] = hook["enabled"]
                desired_groups["PostToolUse"].insert(0, {"matcher": "Write|Edit", "hooks": [post]})
            if ZCODE.includes(self.version):
                desired_groups["PostToolUse"].append({"matcher": DELEGATION_MATCHER, "hooks": [
                    hook_registration(self.hooks, SKILL_REMINDER, self.event_state, 2000)]})
            if extended_desktop(self.version):
                _refresh_owned_groups(events, prior_groups, desired_groups)
        for event, groups in prior_groups.items():
            current = events.get(event, [])
            for group in groups:
                if current.count(group) != 1:
                    raise Conflict("An owned ZCode hook registration was edited or duplicated; preserve it for review.")
                if group not in desired_groups.get(event, []):
                    current.remove(group)
            if not current:
                events.pop(event, None)
        if not remove:
            expected_callbacks = [h for groups in desired_groups.values() for group in groups for h in group["hooks"]]
            for event, candidates in events.items():
                for candidate in candidates:
                    if candidate in desired_groups.get(event, []):
                        continue
                    callbacks = candidate.get("hooks", [])
                    has_related_binding = any(
                        str(self.hooks) in hook.get("args", [])
                        and len(hook.get("args", [])) >= 2
                        and hook["args"][-2] in {*SHELL_HOOK_NAMES, PRE_SHELL_TRANSPORT, PRE_EVENT_TRANSPORT, TODO_HOOK}
                        for hook in callbacks
                    )
                    if has_related_binding or any(h in expected_callbacks for h in callbacks):
                        raise Conflict("A split or duplicated maintained ZCode hook registration needs scoped reconciliation.")
            for event, desired in desired_groups.items():
                current = events.setdefault(event, [])
                for group in desired:
                    if current.count(group) > 1:
                        raise Conflict("Duplicate maintained ZCode hook registrations need scoped reconciliation.")
                    if group not in current:
                        current.append(group)
                        owned.setdefault(event, []).append(group)
                    elif group in prior_groups.get(event, []):
                        owned.setdefault(event, []).append(group)
        enabled_added = previous.get("enabled_added", "enabled" not in hooks)
        if remove:
            if enabled_added and hooks.get("enabled") is True:
                hooks.pop("enabled")
        else:
            hooks.setdefault("enabled", True)  # Preserve a deliberate global disable.
        overrides = deepcopy(previous.get("skill_overrides", {}))
        for path, record in list(overrides.items()):
            if cfg.get("skills", {}).get(path) != record["after"]:
                raise Conflict("An owned ZCode skill override changed; preserve it for review.")
            if remove or not Path(path).exists():
                if record["before"] is None:
                    cfg["skills"].pop(path)
                else:
                    cfg["skills"][path] = record["before"]
                del overrides[path]
        if not remove:
            for name in inventory(self.root, "zcode")["components"]["commands"]:
                p = self.home / ".agents/skills" / name / "SKILL.md"
                if p.exists() and str(p) not in overrides:
                    skills = cfg.setdefault("skills", {})
                    before = deepcopy(skills.get(str(p)))
                    if before != {"enable": False}:
                        after = {**(before or {}), "enable": False}
                        skills[str(p)] = after
                        overrides[str(p)] = {"before": before, "after": after}
        if not hooks.get("events"):
            hooks.pop("events", None)
        if not hooks:
            cfg.pop("hooks", None)
        if cfg.get("skills") == {} and (raw is None or "skills" not in json.loads(raw)):
            cfg.pop("skills")
        config = None if not cfg and previous.get("config_created", raw is None) else encode_json(cfg)
        dev_servers_enabled = bool(dev_group and hooks.get("enabled") and dev_group["hooks"][0]["enabled"])
        return config, owned, enabled_added, overrides, dev_servers_enabled

    def plan_instruction(self, previous, instructions_reviewed, remove=False):
        ipath = self.zcode / "AGENTS.md"; ins_snapshot = observed(ipath); raw = ins_snapshot[0]
        body = "" if remove else (self.root / "instructions/global.md").read_text()
        prior = previous.get("instruction")
        reused = not prior and raw is not None and not remove and raw == body.encode() and not self.adopt_existing
        if prior and prior.get("reused"):
            if raw is None or digest(raw) != prior["sha256"]:
                raise Conflict("Reused global instruction changed; review its ownership.")
            if not remove and raw != body.encode():
                raise Conflict("Canonical instruction changed; adopt the existing compatible installation before updating this owner.")
            reused = True
        if reused:
            instruction, irecord = raw, {"reused": True, "sha256": digest(raw)}
            review = None
        else:
            base = raw
            if self.adopt_existing and not prior and raw == body.encode():
                base = None
            outside, _ = _instruction(base, "", prior, remove=True)
            instruction, irecord = _instruction(base, body, prior, remove)
            review = None
            if not remove and outside and (not prior or prior.get("user_sha256") != digest(outside) or prior.get("sha256") != irecord["sha256"]) and not instructions_reviewed:
                review = "Read the existing ZCode AGENTS.md and canonical global instruction; resolve conflicts, then use --instructions-reviewed."
            if irecord: irecord["user_sha256"] = digest(outside or b"")
        change = Change.from_snapshot(ipath, ins_snapshot, instruction, ins_snapshot[1] or 0o600, "instructions.global")
        return change, irecord, review

    def plan(self, instructions_reviewed=False, remove=False, *, dispatch_build=None, python_hooks=False):
        if regular_bytes(self.journal) is not None:
            raise Conflict("Recover the interrupted ZCode transaction first.")
        source = {} if remove else inventory(self.root, "zcode")
        receipt_snapshot = observed(self.receipt_path); previous = self.receipt(receipt_snapshot)
        if remove and not previous:
            return [], {"changes": [], "note": "No maintained ZCode installation to remove."}
        config_snapshot = observed(self.config); old_config = config_snapshot[0]
        old_state = observed(self.state_path); prior_state = json.loads(old_state[0]) if old_state[0] else {}
        artifacts = {} if remove else self.artifacts(source, previous)
        if self.adopt_existing and not previous and not remove:
            previous = self.adopt(source, artifacts, prior_state, json.loads(old_config or b"{}"))
        elif not previous and regular_bytes(self.legacy / "zcode_hook.py") is not None:
            raise Conflict("Existing manual ZCode hooks need adoption. Review plan with --adopt-existing; no native probes are required.")
        if not remove:
            for raw_path, record in previous.get("files", {}).items():
                path = Path(raw_path)
                if record.get("retain") and path.is_relative_to(self.legacy):
                    data = regular_bytes(path)
                    if data is None and record.get("owned") and record["component"] == "legacy hook disable":
                        artifacts[path] = (b"", 0o600, record["component"], True)
                    elif data is not None:
                        artifacts[path] = (data, path.stat().st_mode & 0o777, record["component"], True)
        if not remove and previous:
            for name in source["components"]["agents"]:
                path = self.agents / (name + ".md")
                prior_file = previous.get("files", {}).get(str(path))
                current = regular_bytes(path)
                if not prior_file or not prior_file.get("owned") or current is None:
                    continue
                expected = artifacts[path][0]
                if digest(current) == prior_file["sha256"]:
                    settings = _agent_settings(current)
                else:
                    settings = (_agent_settings(current)
                                if prior_file.get("native_core_sha256")
                                and _agent_core_digest(current) == prior_file["native_core_sha256"]
                                else _compatible_agent_settings(current, expected))
                    if settings is not None:
                        prior_file["sha256"] = digest(current)
                        prior_file["mode"] = path.stat().st_mode & 0o777
                if settings is not None:
                    source_text = (self.root / source["components"]["agents"][name]["source"]).read_text()
                    _, mode, component, retain = artifacts[path]
                    artifacts[path] = (role_body(source_text, name, source["components"]["skills"], settings), mode, component, retain)
            for name in source["components"]["commands"]:
                path = self.commands / (name + ".md")
                prior_file = previous.get("files", {}).get(str(path))
                current = regular_bytes(path)
                if not prior_file or not prior_file.get("owned") or current is None:
                    continue
                expected, mode, component, retain = artifacts[path]
                if current.rstrip(b"\n") == expected.rstrip(b"\n"):
                    artifacts[path] = (current, mode, component, retain)
                    if digest(current) != prior_file["sha256"]:
                        prior_file["sha256"] = digest(current)
                        prior_file["mode"] = path.stat().st_mode & 0o777
        marker_changes = [] if remove else migrate_disabled_markers(
            previous, self.hooks, HOOK_RENAMES, "disabled hook marker"
        )
        dispatch_sha256 = None
        metrics = {}
        preserved = []
        if not remove:
            if (dispatch_build or python_hooks or previous.get("dispatch_sha256")) and (
                    self.surface != "desktop" or not extended_desktop(self.version)):
                raise Conflict("Local acceleration requires a fully mapped ZCode Desktop runtime.")
            if self.surface == "desktop" and self.version in CONTENT_UPDATE_RUNTIMES | SKILL_DELIVERY_RUNTIMES:
                bridge = previous.get("files", {}).get(str(self.hooks / "bridge.py"), {})
                preserved = native_dispatch.preserve_bounded_transport(
                    self, previous, artifacts, update_bridge=(self.version in CONTENT_UPDATE_RUNTIMES
                                                            and bridge.get("sha256") in COMPATIBLE_UPDATE_BRIDGE_SHA256),
                )
            dispatch_sha256, metrics = native_dispatch.prepare(
                self, "zcode", previous, artifacts, dispatch_build, python_hooks)
        keep_dev_servers = retain_dev_servers(self, "zcode", previous, artifacts, remove)
        if not keep_dev_servers and controlled_hooks((), previous, self.hooks):
            marker_changes.extend(retire_marker(previous, self.hooks))
        changes, records = reconcile_files(
            artifacts, previous.get("files", {}), self.allowed,
            preserve_obsolete=(self.home / ".local/bin/mainframe-secret",),
        )
        changes.extend(marker_changes)
        if not remove:
            changes.extend(retire_recorded_legacy_file(
                previous, self.home / ".local/bin/secret", "shared.credentials"
            ))
        instruction_change, irecord, review = self.plan_instruction(previous, instructions_reviewed, remove)
        changes.append(instruction_change)
        config, groups, enabled_added, overrides, dev_servers_enabled = self.merge_config(
            old_config, previous, remove, keep_dev_servers, dispatch_sha256,
        )
        changes.append(Change.from_snapshot(self.config, config_snapshot, config, config_snapshot[1] or 0o600, "native registrations"))
        if remove:
            for name, owned in previous.get("disabled_markers", {}).items():
                if name not in {*HOOK_NAMES, *HOOK_RENAMES, SKILL_REMINDER}:
                    raise Conflict("Unknown disabled hook in ZCode receipt.")
                if owned:
                    marker = self.hooks / (".disabled-" + name)
                    snapshot = observed(marker)
                    if snapshot[0] is not None and snapshot != (b"", 0o600):
                        raise Conflict("Owned ZCode disable marker was edited; preserve it for review.")
                    changes.append(Change.from_snapshot(marker, snapshot, None, component="disabled hook marker"))
            new_receipt = None
            target = prior_state.get("target", {})
        else:
            for path, artifact in artifacts.items():
                if artifact[2].startswith("agents.") and str(path) in records:
                    records[str(path)]["native_core_sha256"] = _agent_core_digest(artifact[0])
            new_receipt = {"version": 1, "target": str(self.zcode), "source": str(self.root), "credential_source": str(self.index.parents[2]), "files": records,
                           "instruction": irecord, "hook_groups": groups, "enabled_added": enabled_added,
                           "config_created": previous.get("config_created", old_config is None), "skill_overrides": overrides,
                           "disabled_markers": previous.get("disabled_markers", {}),
                           "adopted_legacy": previous.get("adopted_legacy", False)}
            if dispatch_sha256:
                new_receipt["dispatch_sha256"] = dispatch_sha256
                new_receipt.update(metrics)
            if keep_dev_servers and "dev_servers_created_events" in previous:
                new_receipt["dev_servers_created_events"] = previous["dev_servers_created_events"]
            directories = set(previous.get("directories", []))
            for p in artifacts:
                for parent in p.parents:
                    if self.allowed(parent) and not parent.exists(): directories.add(str(parent))
            new_receipt["directories"] = sorted(directories)
            fingerprint = digest(encode_json({"files": records, "instruction": digest(instruction_change.after or b""),
                                             "config": digest(config or b""), "version": self.version,
                                             "adapter": digest(Path(__file__).read_bytes())}))
            new_receipt["fingerprint"] = fingerprint
            target = {"product": "zcode", "surface": self.surface, "version": self.version,
                      "config_home": str(self.zcode), "mainframe_root": str(self.root), "installer": "maintained ZCode adapter",
                      "hook_scope": ZCODE.evidence_prefix(self.version) + HOOK_SCOPE}
        if old_state[0] or not remove:
            unchanged = bool(
                not remove
                and prior_state.get("target", {}).get("config_home") == str(self.zcode)
                and prior_state.get("target", {}).get("surface") == self.surface
                and prior_state.get("target", {}).get("version") == self.version
                and not any(change.needed for change in changes)
            )
            state_source = source if not remove else inventory(self.root, "zcode")
            limitations = CURRENT_UNSUPPORTED if extended_desktop(self.version) else UNSUPPORTED
            if ZCODE.includes(self.version):
                limitations = {**limitations, SKILL_REMINDER: DELEGATION_LIMIT}
            unreviewed = ZCODE.needs_review(self.version)
            unsupported = unsupported_dsh_plugins(state_source) if not remove else {}
            if not remove and not unreviewed:
                unsupported.update({("hooks", n): why for n, why in limitations.items()})
            pending = {} if extended_desktop(self.version) else {("hooks", "mainframe-subagent-selection"): "Native subagent-selection binding is pending adapter validation; currently delivered only to Codex."}
            if unreviewed:
                pending.update({("hooks", n): "Recheck this hook limitation on the installed build."
                                for n in limitations})
            if not remove and not keep_dev_servers and supports_dev_servers("zcode", self.version):
                pending[("hooks", DEV_SERVERS)] = "Use --dev-servers with a trusted build to install the scoped advisory."
            delivered = [(cat, n) for cat, group in state_source["components"].items() for n in group
                         if not remove and (cat != "hooks" or n in HOOK_NAMES)
                         and (cat, n) not in unsupported and (cat, n) not in pending]
            if keep_dev_servers:
                delivered.append(("hooks", DEV_SERVERS))
            hooks_loaded = bool(
                unchanged
                and all(
                    prior_state.get("components", {}).get("hooks", {}).get(name, {}).get("verification") == "passed"
                    for name in SHELL_HOOK_NAMES
                )
            )
            skill_refresh_pending = bool(
                not remove
                and (
                    any(change.needed and change.path.is_relative_to(self.skills) for change in changes)
                    or REFRESH_SKILLS_ACTION in prior_state.get("next_actions", [])
                )
            )
            actions = []
            if skill_refresh_pending:
                actions.append(REFRESH_SKILLS_ACTION)
            elif not remove and not hooks_loaded:
                actions.append(OPEN_SESSION_ACTION)
            if not remove and json.loads(config or b"{}").get("hooks", {}).get("enabled") is False:
                actions.append("ZCode hooks are deliberately disabled globally; enable them in the app only when the user requests activation.")
            if not remove and new_receipt["adopted_legacy"]:
                actions.append("Legacy callable files remain inert for old sessions; retire them only after those sessions stop using their callbacks.")
            state = reconcile_state(state_source, prior_state, target, unchanged=unchanged,
                                    delivered=delivered, unsupported=unsupported,
                                    pending=pending if not remove else {}, next_actions=actions)
            if not remove:
                for n in HOOK_NAMES:
                    if n in limitations:
                        continue
                    if regular_bytes(self.hooks / (".disabled-" + n)) is not None:
                        set_component(state, ("hooks", n), delivery="installed", verification="pending",
                                      next_action="Explicitly disabled; enable before native verification.")
            if keep_dev_servers:
                disabled = (not dev_servers_enabled
                            or regular_bytes(self.hooks / (".disabled-" + DEV_SERVERS)) is not None)
                if disabled or state["components"]["hooks"][DEV_SERVERS]["verification"] == "pending":
                    set_component(state, ("hooks", DEV_SERVERS), delivery="installed", verification="pending",
                                  next_action=dev_servers_handoff("zcode", self.version, disabled))
            changes.append(Change.from_snapshot(self.state_path, old_state, encode_json(state), component="adaptation state"))
        changes.append(Change.from_snapshot(self.receipt_path, receipt_snapshot, encode_json(new_receipt) if new_receipt else None, component="ownership receipt"))
        # Retire old callbacks first; keep all dependencies for in-flight legacy calls.
        def order(change):
            prefixes = ("legacy hook disable", "shared.", "skills.", "agents.", "commands.",
                        "hooks.", "hook transport", "retained legacy callback", "native registrations",
                        "instructions.", "disabled hook marker", "adaptation state", "ownership receipt")
            for rank, prefix in enumerate(prefixes):
                if change.component.startswith(prefix): return rank
            raise Conflict("Unmapped ZCode change category.")
        changes.sort(key=order)
        changes = [c for c in changes if c.needed]
        planned = {"installed": 0, "pending": 0, "unsupported": 0}
        verified = {"passed": 0, "pending": 0}
        if old_state[0] or not remove:
            for group in state["components"].values():
                for row in group.values():
                    planned[row["delivery"]] += 1
                    if row.get("verification") in verified:
                        verified[row["verification"]] += 1
        retirement = {} if keep_dev_servers else retirement_report(previous, remove, "zcode")
        partial = ["mainframe-code-quality"]
        if extended_desktop(self.version):
            partial.append("mainframe-fallow-quality")
        if ZCODE.includes(self.version):
            partial.append(SKILL_REMINDER)
        prefix = ZCODE.evidence_prefix(self.version)
        return changes, {**retirement, "dispatch_sha256": dispatch_sha256, "planned_delivery": planned,
                         **native_bundle.report(metrics),
                         **({"preserved_hook_files": preserved} if preserved else {}),
                         "planned_verification": verified,
                         "unsupported_full_contracts": ({
                             **({} if unreviewed else limitations),
                             **{name: reason for (_, name), reason in unsupported_dsh_plugins(state_source).items()},
                         } if not remove else {}),
                         "retained_partial_bindings": {name: prefix + limitations[name] for name in partial} if not remove else {},
                         "hook_scope": prefix + HOOK_SCOPE,
                         "read_only_role_limits": None if remove else (
                             "Read-only roles exclude Edit and Write. Parent-authorized Bash and MCP tools "
                             "may remain available. Verify the actual tool boundary."
                         ),
                         "hooks_globally_enabled": json.loads(config or b"{}").get("hooks", {}).get("enabled", False),
                         "next_actions": state.get("next_actions", []) if old_state[0] or not remove else [],
                         "target": str(self.zcode), "runtime_version": self.version, "surface": self.surface,
                         "instruction_review": review, "changes": [{"path": str(c.path), "component": c.component,
                            "action": "remove" if c.after is None else "create" if c.before is None else "update"} for c in changes],
                         "handoff": "Delivery checks only; no agent, browser, credential, or native-hook probes are run."}

    def _dispatch_files(self, receipt, dispatch_build, python_hooks):
        artifacts = self.hook_artifacts(delegation=_has_delegation(receipt))
        files = receipt["files"]
        selected = {}
        old = receipt.get("dispatch_sha256")
        if old is not None:
            if not isinstance(old, str) or not re.fullmatch("[0-9a-f]{64}", old):
                raise Conflict("Invalid recorded hook digest.")
            path = str(self.hooks / ("mainframe-hooks-" + old))
            selected[path] = files.get(path, {})
            if selected[path].get("component") != "hook transport native" or selected[path].get("sha256") != old:
                raise Conflict("Invalid recorded native executable ownership.")
        if native_bundle.BUNDLE in receipt:
            parts = native_bundle.retained_parts(receipt)
            for group, path in native_bundle.parser_paths(self.hooks, parts):
                record = files.get(str(path), {})
                if record.get("component") != native_bundle.PARSER or record.get("sha256") != parts[group]:
                    raise Conflict("Invalid recorded parser ownership.")
                selected[str(path)] = record
        companions = {self.hooks / "detectors" / name for name in ("function_metrics.py", *QUALITY_RULES)}
        for path, (_, _, component, _) in artifacts.items():
            record = files.get(str(path), {})
            if path in companions and str(path) not in files:
                # First scoped upgrade from a profile predating this companion.
                if observed(path)[0] is not None:
                    raise Conflict(f"Preserve the unowned quality companion: {path}")
                continue
            if record.get("component") != component or not path.is_file():
                raise Conflict("Missing receipted ZCode hook support file.")
            selected[str(path)] = record
        if any(not row.get("owned") or row.get("retain") for row in selected.values()):
            raise Conflict("Scoped hook updates require owned hook files.")
        checksum, metrics = native_dispatch.prepare(self, "zcode", receipt, artifacts, dispatch_build, python_hooks)
        changes, records = reconcile_files(artifacts, selected, self.allowed)
        directories = set(receipt.get("directories", []))
        directories.update(str(p.parent) for p in artifacts if not p.parent.exists())
        receipt["directories"] = sorted(directories)
        for path in selected.keys() - records.keys():
            del files[path]
        files.update(records)
        return changes, checksum, metrics

    def _dispatch_config(self, receipt, checksum):
        config_snapshot = observed(self.config)
        config = json.loads(config_snapshot[0] or b"{}")
        hooks = config.get("hooks") if isinstance(config, dict) else None
        events = hooks.get("events") if isinstance(hooks, dict) else None
        old = receipt.get("dispatch_sha256")
        for name, matcher, timeout, tools in ((PRE_EVENT_TRANSPORT, "Bash", 7000, runtime_bin(self.home)),
                                               (TODO_HOOK, "Write|Edit", 5000, None)):
            actual = _scoped_binding(events, name)
            prior = _scoped_binding(receipt.get("hook_groups"), name)
            expected = {"matcher": matcher, "hooks": [hook_registration(
                self.hooks, name, self.event_state, timeout, tools, dispatch_sha256=old)]}
            for group in (actual, prior):
                enabled = group["hooks"][0].get("enabled")
                expected["hooks"][0]["enabled"] = enabled
                if not isinstance(enabled, bool) or (group != expected and not (
                        name == TODO_HOOK and not old and group == _legacy_todo(expected))):
                    raise Conflict("Preserve the edited ZCode hook registration: " + name)
            callback = hook_registration(self.hooks, name, self.event_state, timeout, tools, dispatch_sha256=checksum)
            callback["enabled"] = actual["hooks"][0]["enabled"]
            actual["hooks"] = prior["hooks"] = [callback]
        return json_change(self.config, config_snapshot, config, "native registrations")

    def plan_dispatch(self, *, dispatch_build=None, python_hooks=False):
        """Upgrade the owned hook stack without generating roles, skills or unrelated settings."""
        if (not ZCODE.includes(self.version) or self.surface != "desktop"
                or bool(dispatch_build) == python_hooks or regular_bytes(self.journal) is not None):
            raise Conflict("Scoped hook delivery requires a compatible Desktop build and no interrupted update.")
        snapshot = observed(self.receipt_path)
        receipt = self.receipt(snapshot)
        state_snapshot = observed(self.state_path)
        state = json.loads(state_snapshot[0] or b"{}")
        target = state.get("target", {})
        if (receipt.get("source") != str(self.root) or state.get("schema_version") != 2
                or target.get("product") != "zcode" or target.get("surface") != "desktop"
                or target.get("config_home") != str(self.zcode) or target.get("mainframe_root") != str(self.root)):
            raise Conflict("Scoped hook delivery requires an existing same-source Desktop installation.")
        changes, checksum, metrics = self._dispatch_files(receipt, dispatch_build, python_hooks)
        changes.append(self._dispatch_config(receipt, checksum))
        if checksum:
            receipt["dispatch_sha256"] = checksum
        else:
            receipt.pop("dispatch_sha256", None)
        for pin in (native_bundle.BUNDLE, *native_dispatch.ALL_PINS.values()):
            if pin not in metrics:
                receipt.pop(pin, None)
        receipt.update(metrics)
        handoff = ("Reload ZCode and preserve disabled callbacks. In the primary session, check Bash and TODO "
                   "guards, Write/Edit attribution and Fallow advice, failed edits, Stop blocking and repair, "
                   "and the commit checkpoint.")
        if any(change.needed for change in changes):
            for name in HOOK_NAMES:
                row = state.get("components", {}).get("hooks", {}).get(name)
                if not isinstance(row, dict):
                    raise Conflict("Scoped hook delivery requires matching adaptation state.")
                if row.get("delivery") == "installed":
                    row.update(verification="pending", next_action=handoff)
        changes.append(json_change(self.state_path, state_snapshot, state, "adaptation state"))
        changes.append(json_change(self.receipt_path, snapshot, receipt, "ownership receipt"))
        changes = [change for change in changes if change.needed]
        return changes, {"runtime_version": self.version, "target": str(self.zcode), "dispatch_sha256": checksum,
                         **native_bundle.report(metrics),
                         "delivery_mode": "existing Desktop hook files and Bash/TODO registrations only",
                         "changes": [change.summary() for change in changes], "native_acceptance": handoff}

    def plan_todo(self, instructions_reviewed=False):
        """Deliver the idea-capture command and guard to an owned Desktop installation."""
        if regular_bytes(self.journal) is not None:
            raise Conflict("Recover the interrupted ZCode transaction first.")
        receipt_snapshot = observed(self.receipt_path)
        previous = self.receipt(receipt_snapshot)
        if (self.surface != "desktop" or not mapping_supported(self.version)
                or not previous or previous.get("source") != str(self.root)):
            raise Conflict("ZCode /todo delivery requires a compatible build and an existing same-source Desktop installation.")
        source = inventory(self.root, "zcode")
        state_snapshot = observed(self.state_path)
        state = json.loads(state_snapshot[0] or b"{}")
        if (state.get("schema_version") != 2
                or state.get("target", {}).get("config_home") != str(self.zcode)):
            raise Conflict("Reconcile the existing ZCode adaptation state before /todo delivery.")

        command = self.commands / "todo.md"
        detector = self.hooks / "detectors" / (TODO_HOOK + ".py")
        bridge = self.hooks / "bridge.py"
        bridge_record = previous.get("files", {}).get(str(bridge), {})
        if bridge_record.get("component") != "hook transport" or bridge_record.get("retain"):
            raise Conflict("ZCode /todo delivery requires the existing receipted hook bridge.")
        artifacts = {
            command: (command_body((self.root / source["components"]["commands"]["todo"]["source"]).read_text()),
                      0o600, "commands.todo", False),
            detector: ((self.root / source["components"]["hooks"][TODO_HOOK]["source"]).read_bytes(),
                       0o600, "hooks." + TODO_HOOK, False),
            bridge: (Path(__file__).with_name("zcode_hook.py").read_bytes(),
                     bridge_record["mode"], "hook transport", False),
        }
        selected = {str(path): previous["files"][str(path)] for path in artifacts
                    if str(path) in previous.get("files", {})}
        if any(record.get("component") != artifacts[Path(path)][2]
               for path, record in selected.items()):
            raise Conflict("A /todo destination belongs to another receipted component.")
        components = {artifact[2] for artifact in artifacts.values()}
        if any(record.get("component") in components and path not in selected
               for path, record in previous.get("files", {}).items()):
            raise Conflict("Scoped /todo delivery cannot migrate existing component destinations.")
        changes, records = reconcile_files(artifacts, selected, self.allowed)

        config_snapshot = observed(self.config)
        cfg = json.loads(config_snapshot[0] or b"{}")
        if not isinstance(cfg, dict):
            raise Conflict("ZCode config must be a JSON object.")
        hooks = cfg.setdefault("hooks", {})
        if not isinstance(hooks, dict) or not isinstance(hooks.get("events", {}), dict):
            raise Conflict("ZCode hooks configuration has an unsupported shape.")
        events = hooks.setdefault("events", {})
        for groups in events.values():
            if (not isinstance(groups, list) or any(
                    not isinstance(group, dict) or not isinstance(group.get("hooks"), list)
                    or any(not isinstance(hook, dict) for hook in group["hooks"])
                    for group in groups)):
                raise Conflict("ZCode hook groups have an unsupported shape; preserve the configuration.")
        desired = {"matcher": "Write|Edit", "hooks": [hook_registration(self.hooks, TODO_HOOK, self.event_state, dispatch_sha256=previous.get("dispatch_sha256"))]}
        groups = events.setdefault("PreToolUse", [])
        owned = deepcopy(previous.get("hook_groups", {}))
        # A native per-entry enable toggle is user state. Other changes to this
        # registration need reconciliation rather than a second callback.
        prior_groups = [group for group in owned.get("PreToolUse", [])
                        if any(TODO_HOOK in hook.get("args", []) for hook in group["hooks"])]
        candidates = [(event, group) for event, entries in events.items() for group in entries
                      if any(TODO_HOOK in hook.get("args", []) for hook in group["hooks"])]
        if len(prior_groups) > 1 or len(candidates) > 1:
            raise Conflict("Duplicate ZCode /todo hook registrations need scoped reconciliation.")
        if prior_groups:
            if not candidates or candidates[0][0] != "PreToolUse":
                raise Conflict("The owned ZCode /todo hook registration changed; preserve it for review.")
            actual = candidates[0][1]
            enabled = actual.get("hooks", [{}])[0].get("enabled")
            if not isinstance(enabled, bool):
                raise Conflict("The owned ZCode /todo hook registration changed; preserve it for review.")
            desired["hooks"][0]["enabled"] = enabled
            if actual != desired:
                legacy = _legacy_todo(desired)
                recorded = deepcopy(prior_groups[0])
                recorded["hooks"][0]["enabled"] = enabled
                if previous.get("dispatch_sha256") or actual != legacy or recorded != legacy:
                    raise Conflict("The owned ZCode /todo hook registration changed; preserve it for review.")
                groups[groups.index(actual)] = desired
            owned["PreToolUse"][owned["PreToolUse"].index(prior_groups[0])] = deepcopy(desired)
        elif candidates:
            if candidates != [("PreToolUse", desired)]:
                raise Conflict("An unowned ZCode /todo hook registration needs scoped reconciliation.")
        else:
            groups.append(desired)
            owned.setdefault("PreToolUse", []).append(deepcopy(desired))
        enabled_added = previous.get("enabled_added", "enabled" not in hooks)
        hooks.setdefault("enabled", True)
        changes.append(Change.from_snapshot(self.config, config_snapshot, encode_json(cfg),
                                            config_snapshot[1] or 0o600, "native registrations"))
        changed = any(change.needed for change in changes)
        for category, name in (("commands", "todo"), ("hooks", TODO_HOOK)):
            rows = state.setdefault("components", {}).setdefault(category, {})
            prior = rows.get(name, {})
            rows[name] = deepcopy(source["components"][category][name])
            set_component(state, (category, name), delivery="installed",
                          verification=prior.get("verification", "pending") if not changed else "pending",
                          next_action=("Explicitly disabled; enable before native verification."
                                       if category == "hooks" and (
                                           not desired["hooks"][0]["enabled"]
                                           or regular_bytes(self.hooks / (".disabled-" + TODO_HOOK)) is not None)
                                       else prior.get("next_action") if not changed else None))
        if SKILL_REMINDER in state["components"]["hooks"] and not _has_delegation(previous):
            set_component(state, ("hooks", SKILL_REMINDER), delivery="unsupported",
                          reason=UNSUPPORTED[SKILL_REMINDER])
        actions = state.setdefault("next_actions", [])
        if changed and OPEN_SESSION_ACTION not in actions:
            actions.append(OPEN_SESSION_ACTION)
        receipt = deepcopy(previous)
        receipt["files"].update(records)
        receipt["hook_groups"] = owned
        receipt["enabled_added"] = enabled_added
        directories = set(receipt.get("directories", []))
        for path in artifacts:
            for parent in path.parents:
                if self.allowed(parent) and not parent.exists():
                    directories.add(str(parent))
        receipt["directories"] = sorted(directories)
        changes.extend([
            Change.from_snapshot(self.state_path, state_snapshot, encode_json(state),
                                 state_snapshot[1] or 0o600, "adaptation state"),
            Change.from_snapshot(self.receipt_path, receipt_snapshot, encode_json(receipt),
                                 receipt_snapshot[1] or 0o600, "ownership receipt"),
        ])
        changes = [change for change in changes if change.needed]
        return changes, {
            "delivery_mode": "existing-installation /todo only",
            "target": str(self.zcode), "runtime_version": self.version, "surface": self.surface,
            "hook_scope": ZCODE.evidence_prefix(self.version) + HOOK_SCOPE, "hooks_globally_enabled": hooks.get("enabled") is True,
            "instruction_review": None, "next_actions": state.get("next_actions", []),
            "changes": [{"path": str(change.path), "component": change.component,
                         "action": "create" if change.before is None else "update"} for change in changes],
            "handoff": "Delivery checks only; open a new Desktop session for /todo. Native event acceptance remains separate.",
        }

    def validate_skill_delivery(self, changes, previous):
        """Update reviewed content while preserving unrelated native controls."""
        if (self.surface != "desktop" or self.version not in SKILL_DELIVERY_RUNTIMES
                or not previous or previous.get("source") != str(self.root)):
            raise Conflict("ZCode skill-only delivery requires an existing same-source Desktop installation.")
        for change in changes:
            if not change.needed or change.component in {"adaptation state", "ownership receipt"}:
                continue
            existing_content = (
                (change.component == "instructions.global"
                 and change.path == self.zcode / "AGENTS.md"
                 and previous.get("instruction"))
                or (change.component == "hooks.mainframe-destructive-operations"
                    and change.path == self.hooks / "detectors/mainframe-destructive-operations.py")
            )
            if (existing_content and change.before is not None and change.after is not None
                    and change.before_mode == change.mode):
                continue
            if (not change.component.startswith("skills.")
                    or not change.path.is_relative_to(self.skills)
                    or change.path.suffix != ".md" or change.after is None
                    or change.mode != 0o644
                    or (change.before is not None and change.before_mode != change.mode)):
                raise Conflict("ZCode bounded content delivery cannot change unvalidated hooks, roles, settings, executables, modes or remove files: " + str(change.path))

    def validate_content_update(self, changes, previous):
        """Allow bounded skill updates and exact validated hook migrations."""
        if (self.surface != "desktop" or self.version not in CONTENT_UPDATE_RUNTIMES
                or not previous or previous.get("source") != str(self.root)):
            raise Conflict("This ZCode build supports only bounded skill updates to an existing same-source installation; revalidate the native mapping for other changes.")
        automation_skill = self.skills / "mainframe-tickets-find/SKILL.md"
        for change in changes:
            if not change.needed or change.component in {"adaptation state", "ownership receipt"}:
                continue
            if change.path == automation_skill and change.component == "commands.mainframe-tickets-find":
                if change.before is None and change.after is not None and change.mode == 0o600:
                    continue
                raise Conflict("The automation skill projection has an unexpected existing shape: " + str(change.path))
            record = previous.get("files", {}).get(str(change.path))
            if (change.component == "hook transport"
                    and change.path == self.hooks / "bridge.py"
                    and record and record.get("sha256") in COMPATIBLE_UPDATE_BRIDGE_SHA256
                    and digest(change.before or b"") in COMPATIBLE_UPDATE_BRIDGE_SHA256
                    and change.after is not None and change.before_mode == change.mode):
                continue
            if (change.component == "native registrations" and change.before is not None
                    and change.after is not None and change.before_mode == change.mode
                    and _is_validated_hook_config_update(
                        change.before, change.after, self.hooks, self.event_state,
                        runtime_bin(self.home),
                    )):
                continue
            if (not change.component.startswith("skills.") or not record
                    or change.before is None or change.after is None
                    or change.before_mode != change.mode):
                raise Conflict("Bounded ZCode update cannot change native packaging, hooks, roles, commands, or permissions: " + str(change.path))

    def controlled_names(self, receipt, enabled):
        names = controlled_hooks(HOOK_NAMES, receipt, self.hooks)
        if _has_delegation(receipt) or (not enabled and str(self.hooks / "native_skill_reminder.py") in receipt["files"]):
            return (*names, SKILL_REMINDER)
        return names

    def control(self, enabled, name=None):
        snapshot = observed(self.receipt_path); receipt = self.receipt(snapshot)
        if not receipt: raise Conflict("No maintained ZCode hook installation.")
        changes = []; markers = receipt.setdefault("disabled_markers", {})
        supported = self.controlled_names(receipt, enabled)
        names = (name,) if name else supported
        for hook in names:
            if hook not in supported:
                raise Conflict("Unknown maintained ZCode hook.")
            path = self.hooks / (".disabled-" + hook); old = observed(path)
            if markers.get(hook) and old[0] is not None and old != (b"", 0o600):
                raise Conflict("Owned ZCode disable marker was edited; preserve it for review.")
            if enabled and old[0] is not None and not markers.get(hook):
                raise Conflict("Preserve the user-owned hook disable marker.")
            if enabled: markers.pop(hook, None)
            else: markers.setdefault(hook, old[0] is None)
            if enabled or old[0] is None:
                changes.append(Change.from_snapshot(path, old, None if enabled else b"", component="hook control"))
        state_snapshot = observed(self.state_path)
        if state_snapshot[0]:
            state = json.loads(state_snapshot[0])
            if state.get("target", {}).get("config_home") == str(self.zcode):
                if state.get("schema_version") != 2:
                    raise Conflict("Reconcile the ZCode delivery state before controlling hooks.")
                for hook in names:
                    if hook == SKILL_REMINDER and not _has_delegation(receipt) and hook in state.get("components", {}).get("hooks", {}):
                        set_component(state, ("hooks", hook), delivery="unsupported", reason=UNSUPPORTED[hook])
                    if hook in UNSUPPORTED:
                        continue
                    set_component(state, ("hooks", hook), delivery="installed", verification="pending",
                                  next_action=("Open a new session to capture the project root, then verify on a native event." if hook == "mainframe-destructive-operations" else "Verify the enabled hook on a native event.") if enabled else
                                              "Explicitly disabled; enable before native verification.")
                changes.append(Change.from_snapshot(self.state_path, state_snapshot, encode_json(state), component="adaptation state"))
        changes.append(Change.from_snapshot(self.receipt_path, snapshot, encode_json(receipt), component="ownership receipt"))
        return changes

    def clean_directories(self, receipt):
        for raw in sorted(receipt.get("directories", []), key=len, reverse=True):
            p = Path(raw)
            if self.allowed(p) and not p.is_symlink():
                try: p.rmdir()
                except OSError: pass

    def clean_event_state(self):
        if self.event_state.is_symlink() or not self.event_state.exists(): return
        metadata = self.event_state.stat()
        if not self.event_state.is_dir() or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
            raise Conflict("Temporary ZCode hook state is not a private directory owned by this user.")
        for name in ("events.sqlite3", "events.sqlite3-journal", "events.sqlite3-wal", "events.sqlite3-shm",
                     "commit-checkpoint.sqlite3", "commit-checkpoint.sqlite3-journal", "commit-checkpoint.sqlite3-wal", "commit-checkpoint.sqlite3-shm"):
            p = self.event_state / name
            if p.is_file() and not p.is_symlink(): p.unlink()
        for p in self.event_state.iterdir():
            if re.fullmatch(r"[0-9a-f]{32}\.json", p.name) and p.is_file() and not p.is_symlink(): p.unlink()
            elif re.fullmatch(r"[0-9a-f]{32}\.json\.lock", p.name) and p.is_dir() and not p.is_symlink(): p.rmdir()
        try: self.event_state.rmdir()
        except OSError: pass
