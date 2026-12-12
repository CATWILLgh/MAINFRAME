"""Opt-in local acceleration of existing Desktop callbacks, with Python fallback."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

from . import native_bundle
from .function_metrics import BUNDLE, GROUPS, PINS
from .core import Conflict, digest, observed, regular_bytes


def preserve_bounded_transport(adapter, previous, artifacts):
    """Content-only runtimes cannot activate or replace the optional parser transport."""
    path = adapter.hooks / "detectors/function_metrics.py"
    record = previous.get("files", {}).get(str(path))
    if not record or not record.get("owned") or record.get("retain"):
        return
    _, mode, component, retain = artifacts[path]
    data, actual_mode = observed(path)
    if (record.get("component") != component or data is None or digest(data) != record.get("sha256")
            or actual_mode != mode or record.get("mode") != mode):
        raise Conflict("Preserve the missing or edited function metrics transport.")
    artifacts[path] = (data, mode, component, retain)


def _probe_metrics(probe, checksum, languages=PINS):
    samples = {
        "go": (b"package p\nfunc F() {}\n", "F", 2),
        "rust": (b"async fn F() {}\n", "F", 1),
        "php": (b"<main><?php\nfunction F() { ?>text<?php }", "F", 2),
        "js": (b"const F = () => <div/>;", "F", 1),
        "ts": (b"const F = (v: unknown) => <string>v;", "F", 1),
        "tsx": (b"const F = React.memo((p: Props) => <div/>);", "F", 1),
        "java": (b"class X { void f(int n) {} }", "X.f(int)", 1),
        "kotlin": (b"suspend fun String.f(n: Int) = n", "String::f(Int)", 1),
    }
    pins = {}
    # Keep receipt bytes stable when the next plan retains this build.
    for language in languages:
        source, name, line = samples[language]
        try:
            result = subprocess.run([probe, "functions-v1", language], input=source,
                                    capture_output=True, timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if (result.returncode, result.stdout, result.stderr) == (0, f'[["{name}",{line},1]]'.encode(), b""):
            pins[PINS[language]] = checksum
    return pins


def prepare(adapter, product, previous, artifacts, build, python_hooks):
    """Probe only explicitly supplied binaries, never run a profile file in plan."""
    prior = previous.get("dispatch_sha256")
    if python_hooks or (build is None and prior is None):
        return None, {}
    payloads = parts = None
    if isinstance(build, native_bundle.Bundle):
        payloads, parts = build.verified()
        checksum = parts["dispatch"]
    elif build is not None:
        source, checksum = build
        if not source.is_absolute() or not os.access(source, os.X_OK):
            raise Conflict("Supply the absolute path to an executable native hook build.")
    else:
        checksum = prior
        if BUNDLE in previous:
            parts = native_bundle.retained_parts(previous)
        metrics = {pin: checksum for pin in PINS.values() if previous.get(pin) == checksum}
    if not isinstance(checksum, str) or not re.fullmatch("[0-9a-f]{64}", checksum):
        raise Conflict("Expected a complete native hook SHA-256.")
    path = adapter.hooks / ("mainframe-hooks-" + checksum)
    record = previous.get("files", {}).get(str(path), {})
    data, mode = observed(path)
    if data is not None and (not record.get("owned") or record.get("sha256") != checksum
                             or digest(data) != checksum or mode != record.get("mode")):
        raise Conflict("Preserve the unowned or edited native hook executable.")
    if parts:
        metrics = native_bundle.prepare_parsers(adapter.hooks, previous, artifacts, parts, payloads)
    if build is None:
        if data is None or mode != 0o700 or record.get("component") != "hook transport native":
            raise Conflict("Restore the verified native hook build or select --python-hooks.")
    else:
        data = payloads["dispatch"] if payloads else regular_bytes(source)
        if not data or digest(data) != checksum:
            raise Conflict("The selected build does not match --native-hooks-sha256.")
        # Verify the exact bytes that will be installed against planned support files.
        with tempfile.TemporaryDirectory(prefix="mainframe-dispatch-") as directory:
            root = Path(directory)
            probe = root / "probe"
            probe.write_bytes(data)
            probe.chmod(0o700)
            for target, (payload, *_) in artifacts.items():
                if target.is_relative_to(adapter.hooks) and target.suffix == ".py":
                    dest = root / target.relative_to(adapter.hooks)
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    dest.write_bytes(payload)
            result = subprocess.run([probe, "--check-dispatch", product, root], stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=5)
            if (result.returncode, result.stdout, result.stderr) != (0, b"dispatch-v1\n", b""):
                raise Conflict("Rebuild mainframe-hooks against the current bridge and detectors.")
            if payloads:
                for group, languages in GROUPS.items():
                    parser = root / group
                    parser.write_bytes(payloads[group])
                    parser.chmod(0o700)
                    if len(_probe_metrics(parser, parts[group], languages)) != len(languages):
                        raise Conflict(f"Rebuild the native {group} parser against the current dialects.")
            else:
                metrics = _probe_metrics(probe, checksum)
    if not os.access("/usr/bin/openssl", os.X_OK):
        raise Conflict("Native callback verification requires /usr/bin/openssl.")
    artifacts[path] = (data, 0o700, "hook transport native", False)
    return checksum, metrics


def prefix(product, checksum, override=False):
    """Run before the original Python command. Keep stdin untouched until verified."""
    if not checksum:
        return ""
    if not re.fullmatch("[0-9a-f]{64}", checksum):
        raise Conflict("Invalid native callback checksum.")
    name, state, path = (("$3", "$4", '${5:+$5:}$PATH') if product == "codex"
                         else ("$4", "$5", '${3:+$3:}$PATH'))
    flag = " --tool-cwd-override" if override else ""
    # When a ZCode session DB exists every Bash call refreshes it. Avoid two launches.
    ready = ('{ [ "$4" != mainframe-before-shell ] || [ ! -e "$5/events.sqlite3" ]; } && '
             if product == "zcode" else "")
    return (f'bin="$1/mainframe-hooks-{checksum}"; if {ready}'
            '[ -f "$bin" ] && [ ! -L "$bin" ] && [ -x "$bin" ] && '
            'hash=$(/usr/bin/openssl dgst -sha256 -r 2>/dev/null < "$bin") && '
            f'[ "${{hash%% *}}" = "{checksum}" ]; then '
            f'PATH="{path}" "$bin" dispatch {product} "$2" "$1/bridge.py" '
            f'"{name}" "{state}"{flag} 2>/dev/null; '
            'case $? in 126|127) ;; *) exit 0 ;; esac; fi; ')
