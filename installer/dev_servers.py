"""Scoped delivery of the Rust SessionStart advisory to existing Desktop installations."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import tomllib

from .core import Change, Conflict, digest, encode_json, observed, reconcile_files, regular_bytes
from .shared import inventory
from .state import reconcile_state, set_component

NAME = "mainframe-dev-servers"
COMPONENT = "hooks." + NAME
VERSIONS = {"codex": "0.173.0-alpha.4.1", "zcode": "4.1.2.11125"}


def _owned_executable(receipt, hooks_dir):
    selected = {path: row for path, row in receipt.get("files", {}).items() if row.get("component") == COMPONENT}
    if len(selected) > 1:
        raise Conflict("Development server receipt contains multiple executables.")
    old = next(iter(selected.values()), None)
    if old:
        previous = _binary_path(hooks_dir, old.get("sha256"))
        if str(previous) not in selected or old.get("owned") is not True or old.get("retain"):
            raise Conflict("The development server executable has conflicting receipt ownership.")
    return selected, old


def controlled_hooks(names, receipt, hooks_dir):
    return (*names, NAME) if _owned_executable(receipt, hooks_dir)[1] else names


def retain_dev_servers(adapter, product, receipt, artifacts, remove):
    """Keep the elected binary during a full update of its exact Desktop mapping."""
    if remove or adapter.surface != "desktop" or adapter.version != VERSIONS[product]:
        return False
    _, old = _owned_executable(receipt, adapter.hooks)
    if not old:
        return False
    executable = _binary_path(adapter.hooks, old["sha256"])
    data, mode = observed(executable)
    if data is None or digest(data) != old["sha256"] or mode != old.get("mode") or mode != 0o700:
        raise Conflict("The installed development server executable is missing or changed; reconcile it before updating.")
    artifacts[executable] = (data, mode, COMPONENT, False)
    return True


def retire_marker(receipt, hooks_dir):
    markers = receipt.get("disabled_markers", {})
    if not markers.pop(NAME, False):
        return []
    path = hooks_dir / (".disabled-" + NAME)
    snapshot = observed(path)
    if snapshot[0] is not None and snapshot != (b"", 0o600):
        raise Conflict("The owned development server disable marker was edited; preserve it for review.")
    return [Change.from_snapshot(path, snapshot, None, component="disabled hook marker")]


def retirement_report(previous, remove, product):
    if remove or not any(row.get("component") == COMPONENT for row in previous.get("files", {}).values()):
        return {}
    return {"dev_servers_retirement": f"This full mapping removes the version-scoped development server hook. "
            f"Reinstall it with --dev-servers on {product} Desktop {VERSIONS[product]}."}


def _binary_path(hooks, checksum):
    if not isinstance(checksum, str) or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise Conflict("Expected a complete development server executable SHA-256.")
    return hooks / (NAME + "-" + checksum)


def _registration(product, executable, checksum, enabled=True):
    # The digest also binds cached callbacks to the reviewed executable after replacement.
    script = ('[ ! -e "$1" ] && [ -f "$2" ] && [ ! -L "$2" ] && [ -x "$2" ] || exit 0; '
              'sum=$(/usr/bin/openssl dgst -sha256 -r < "$2" 2>/dev/null) || exit 0; '
              '[ "${sum%% *}" = "$3" ] || exit 0; "$2" dev-servers "$4" 2>/dev/null || :')
    arguments = ["/bin/sh", "-c", script, NAME, str(executable.with_name(".disabled-" + NAME)),
                 str(executable), checksum, product]
    if product == "codex":
        return {"matcher": "^(compact|resume)$", "hooks": [
            {"type": "command", "command": shlex.join(arguments), "timeout": 2}]}
    return {"matcher": "compact|resume", "hooks": [
        {"type": "process", "command": arguments[0], "args": arguments[1:], "enabled": enabled, "timeoutMs": 2000}]}


def _checked_build(root, path, checksum, product):
    if (path is None or not path.is_absolute() or not isinstance(checksum, str)
            or not re.fullmatch(r"[a-f0-9]{64}", checksum)):
        raise Conflict("Supply an absolute --dev-servers-binary and its trusted --dev-servers-sha256.")
    data = regular_bytes(path)
    if data is None or digest(data) != checksum or not os.access(path, os.X_OK):
        raise Conflict("Development server executable is missing, unexecutable or has an unexpected SHA-256.")
    package = tomllib.loads((root / "native/mainframe-hooks/Cargo.toml").read_text())["package"]
    expected_version = f"{package['name']} {package['version']}\n".encode()
    # Probe these exact hashed bytes; the operator's build path may be replaced by a concurrent rebuild.
    with tempfile.TemporaryDirectory(prefix="mainframe-dev-servers-check-") as directory:
        probe = Path(directory) / "mainframe-hooks"
        probe.write_bytes(data)
        probe.chmod(0o700)
        for arguments, expected in ((["--version"], expected_version), (["dev-servers", product], b"")):
            result = subprocess.run([str(probe), *arguments], input=b"{}\n", capture_output=True, timeout=2)
            if result.returncode or result.stdout != expected or result.stderr:
                raise Conflict("The selected build does not provide the expected mainframe-hooks dev-servers contract.")
    if not os.access("/usr/bin/openssl", os.X_OK):
        raise Conflict("The registered callback requires /usr/bin/openssl for executable verification.")
    return data


def _find_registrations(events, paths):
    if not isinstance(events, dict):
        raise Conflict("Expected a native hooks event map.")
    found = []
    for event, groups in events.items():
        if not isinstance(groups, list) or not all(isinstance(group, dict) for group in groups):
            raise Conflict("Unexpected native hook group format.")
        for group in groups:
            callbacks = group.get("hooks")
            if not isinstance(callbacks, list) or not all(isinstance(hook, dict) for hook in callbacks):
                raise Conflict("Unexpected native hook callback format.")
            for hook in callbacks:
                command = hook.get("command", "")
                arguments = hook.get("args")
                if any((isinstance(command, str) and (path in command or shlex.quote(path) in command))
                       or (isinstance(arguments, list) and path in arguments) for path in paths):
                    found.append((event, group))
                    break
    return found


def _registration_pair(events, owned, product, hooks_dir, old, checksum):
    previous = _binary_path(hooks_dir, old["sha256"]) if old else None
    executable = _binary_path(hooks_dir, checksum) if checksum else None
    paths = {str(path) for path in (previous, executable, hooks_dir / (".disabled-" + NAME)) if path is not None}
    actual, recorded = _find_registrations(events, paths), _find_registrations(owned, paths)
    enabled = True
    if old:
        # ZCode's native per-callback switch belongs to the user.
        for occurrences in (recorded, actual):
            if len(occurrences) != 1 or occurrences[0][0] != "SessionStart":
                raise Conflict("The owned development server registration is missing, moved or duplicated.")
            group = occurrences[0][1]
            if product == "zcode":
                enabled = group["hooks"][0].get("enabled")
                if not isinstance(enabled, bool):
                    raise Conflict("Unexpected development server callback enable setting.")
            if group != _registration(product, previous, old["sha256"], enabled):
                raise Conflict("The development server registration was edited; preserve it for review.")
    elif actual or recorded:
        raise Conflict("An existing development server registration lacks matching installer ownership.")
    return actual, recorded, enabled


def retained_registration(events, receipt, product, hooks_dir):
    _, old = _owned_executable(receipt, hooks_dir)
    if not old:
        raise Conflict("The development server registration has no owned executable.")
    actual, _, _ = _registration_pair(events, receipt.get("hook_groups", {}), product, hooks_dir, old, old["sha256"])
    return actual[0][1]


def _merge_registration(events, receipt, product, hooks_dir, old, checksum):
    owned = receipt.setdefault("hook_groups", {})
    actual, recorded, enabled = _registration_pair(events, owned, product, hooks_dir, old, checksum)
    executable = _binary_path(hooks_dir, checksum) if checksum else None
    if not old and not checksum:
        return
    if not old:
        receipt["dev_servers_created_events"] = [
            key for key, mapping in (("config", events), ("receipt", owned)) if "SessionStart" not in mapping]
    created = receipt.get("dev_servers_created_events", [])
    for key, mapping, occurrences in (("config", events, actual), ("receipt", owned, recorded)):
        groups = mapping.setdefault("SessionStart", [])
        if old:
            index = groups.index(occurrences[0][1])
            if checksum:
                groups[index] = _registration(product, executable, checksum, enabled)
            else:
                groups.pop(index)
                if not groups and key in created:
                    del mapping["SessionStart"]
        else:
            groups.append(_registration(product, executable, checksum))
    if not checksum:
        receipt.pop("dev_servers_created_events", None)
    return enabled


def _json_change(path, snapshot, value, component):
    before, mode = snapshot
    after = before if before is not None and json.loads(before) == value else encode_json(value)
    return Change.from_snapshot(path, snapshot, after, mode or 0o600, component)


def retire_registration(events, receipt, product, hooks_dir):
    """Apply the scoped removal contract before a full adapter reconciles its other groups."""
    groups = deepcopy(receipt.get("hook_groups", {}))
    _, old = _owned_executable(receipt, hooks_dir)
    if old:
        _merge_registration(events, {**receipt, "hook_groups": groups}, product, hooks_dir, old, None)
    return groups


def dev_servers_handoff(product, version, disabled):
    if disabled:
        return "The hook is disabled. Preserve the current setting until the user requests activation."
    return (f"Reload {product} Desktop {version}, review native hook activation, "
            "and confirm the advisory on a primary local resume or compaction.")


def plan_dev_servers(adapter, product, source_binary=None, checksum=None, *, remove=False):
    if adapter.surface != "desktop" or (not remove and adapter.version != VERSIONS[product]):
        raise Conflict(f"The development server hook requires {product} Desktop {VERSIONS[product]}.")
    if regular_bytes(adapter.journal) is not None:
        raise Conflict("Recover the interrupted installation before changing the development server hook.")
    receipt_snapshot = observed(adapter.receipt_path)
    receipt = adapter.receipt(receipt_snapshot)
    if not receipt or receipt.get("source") != str(adapter.root):
        raise Conflict("Development server delivery requires an existing same-source Desktop installation.")
    state_snapshot = observed(adapter.state_path)
    target = adapter.codex if product == "codex" else adapter.zcode
    source = inventory(adapter.root, product)
    state = None
    if state_snapshot[0] is not None:
        state = json.loads(state_snapshot[0])
        if (state.get("schema_version") != 2 or state.get("target", {}).get("config_home") != str(target)
                or state["target"].get("mainframe_root") != str(adapter.root)
                or state["target"].get("product") != product or state["target"].get("surface") != "desktop"
                or not isinstance(state.get("components", {}).get("hooks"), dict)):
            raise Conflict("Development server delivery requires matching Desktop adaptation state.")
    elif not remove:
        state = reconcile_state(source, {}, {"product": product, "surface": "desktop", "version": adapter.version,
                                "mainframe_root": str(adapter.root), "config_home": str(target)}, unchanged=False)
    files = receipt["files"]
    selected, old = _owned_executable(receipt, adapter.hooks)
    artifacts = {}
    if not remove:
        if source_binary is None and old:
            checksum = old["sha256"]
            source_binary = _binary_path(adapter.hooks, checksum)
        data = _checked_build(adapter.root, source_binary, checksum, product)
        binary = _binary_path(adapter.hooks, checksum)
        if str(binary) not in selected and (str(binary) in files or regular_bytes(binary) is not None):
            raise Conflict("Existing development server executable has no matching installer ownership.")
        artifacts[binary] = (data, 0o700, COMPONENT, False)
    changes, records = reconcile_files(artifacts, selected, adapter.allowed)
    if remove and old:
        changes.extend(retire_marker(receipt, adapter.hooks))
    for path in selected:
        del files[path]
    files.update(records)
    config_path = target / "hooks.json" if product == "codex" else adapter.config
    config_snapshot = observed(config_path)
    config = json.loads(config_snapshot[0] or b"{}")
    hooks = config.get("hooks") if isinstance(config, dict) else None
    events = hooks.get("events") if product == "zcode" and isinstance(hooks, dict) else hooks
    callback_enabled = _merge_registration(events, receipt, product, adapter.hooks, old, checksum)
    disabled = ((adapter.hooks / (".disabled-" + NAME)).exists()
                or (product == "zcode" and (hooks.get("enabled") is False or not callback_enabled)))
    handoff = dev_servers_handoff(product, adapter.version, disabled)
    changes.append(_json_change(config_path, config_snapshot, config, "hook registration"))
    if state is not None and (not remove or old):
        row = source["components"]["hooks"][NAME]
        prior_row = state["components"]["hooks"].get(NAME, {})
        if remove:
            state["components"]["hooks"][NAME] = deepcopy(row)
        elif (any(change.needed for change in changes) or prior_row.get("delivery") != "installed"
              or prior_row.get("source") != row["source"]):
            state["components"]["hooks"][NAME] = deepcopy(row)
            set_component(state, ("hooks", NAME), delivery="installed", verification="pending", next_action=handoff)
        changes.append(_json_change(adapter.state_path, state_snapshot, state, "adaptation state"))
    changes.append(_json_change(adapter.receipt_path, receipt_snapshot, receipt, "ownership receipt"))
    changes = [change for change in changes if change.needed]
    return changes, {"target": str(target), "surface": adapter.surface, "runtime_version": adapter.version,
                     "delivery_mode": "existing-installation development server hook only",
                     "changes": [change.summary() for change in changes],
                     "native_acceptance": "Removed registrations may remain cached until reload." if remove else handoff}
