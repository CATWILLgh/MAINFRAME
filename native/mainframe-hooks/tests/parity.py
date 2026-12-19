"""Compare installed-layout Codex selection outputs with the Python transport."""

import json
import os
from pathlib import Path
import py_compile
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parents[3]
HOOK = "mainframe-subagent-selection"
LIMIT = 262_144
EVENT = {"hook_event_name": "PreToolUse", "tool_name": "collaborationspawn_agent"}
VALID = {"model": "test-model", "reasoning_effort": "medium", "fork_turns": "none"}


def pack(value):
    return json.dumps(value, ensure_ascii=True).encode("ascii")


def event(args):
    return pack({**EVENT, "tool_input": args})


def cases():
    bad = event({})
    good = event(VALID)
    yield "ordinary explicit choice", good, False
    yield "no choices", bad, True
    for key in VALID:
        yield f"missing {key}", event({k: v for k, v in VALID.items() if k != key}), True
    for key, values in {
        "fork_turns": [None, "all", 0, {}],
        "model": [[], "", " AuTo ", "\u3000InHeRiT\u0085", "\xa0", "\x1f", "default"],
        "reasoning_effort": [1, False, {}, "AUTO", " default ", "\t"],
    }.items():
        for value in values:
            yield f"{key}={value!r}", event({**VALID, key: value}), True
    for changes in [
        {"model": "雪🍎", "fork_turns": "\x1cNoNE\u2009"},
        {"model": "auto\0"}, {"model": "\ud800"}, {"model": "x"},
        {"reasoning_effort": "available-new-effort"},
    ]:
        yield f"explicit alternative {changes!r}", event({**VALID, **changes}), False
    for changes in [
        {"tool_name": "Bash"}, {"hook_event_name": "PostToolUse"}, {"tool_name": []},
        {"tool_input": "{}"}, {"tool_input": []},
    ]:
        yield f"unrecognized {changes!r}", pack({**EVENT, "tool_input": {}, **changes}), False
    yield "camelCase event", pack({"hookEventName": "PreToolUse", "toolName": EVENT["tool_name"], "toolInput": {}}), False
    yield "missing arguments", pack(EVENT), False
    yield "array root", pack([{}]), False
    yield "positional envelope", pack(["PreToolUse", EVENT["tool_name"], {}]), False
    yield "positional args", event([None, "high", "all"]), False
    yield "ordinary model-only", event({"model": "test-model", "message": "Review the example"}), True
    yield "metadata + missing effort", pack({**EVENT, "cwd": "/tmp", "session_id": "id",
          "tool_input": {"message": "Review the example", "model": "test-model", "fork_turns": "none"}}), True
    yield "truncated object", b'{"hook_event_name":"PreToolUse",', False
    yield "trailing garbage", bad + b" oops", False
    yield "invalid UTF-8", b"\xff" + bad, False
    yield "empty", b"", False
    yield "exact byte limit", bad.ljust(LIMIT), True
    yield "over limit", bad.ljust(LIMIT + 1), False
    yield "UTF-8 BOM", b"\xef\xbb\xbf" + bad, True
    for encoding in ("utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"):
        yield encoding, bad.decode().encode(encoding), True
    yield "duplicate valid then missing", good[:-1] + b', "tool_input":{}}', True
    yield "duplicate missing then valid", bad[:-1] + b', "tool_input":' + pack(VALID) + b'}', False
    yield "escaped duplicate model", good.replace(b'"test-model"', br'"test-model","mo\u0064el":"auto"'), True
    yield "unpaired surrogate", pack({**EVENT, "tool_input": {}, "extra": "\ud800"}), True
    yield "trailing comma", bad[:-1] + b",}", False
    for name, value in [
        ("NaN", b"NaN"), ("infinity", b"-Infinity"), ("large integer", b"9" * 500),
        ("nesting beyond serde limit", b"[" * 150 + b"0" + b"]" * 150),
    ]:
        yield name, bad[:-1] + b',"extra":' + value + b"}", True
    yield "Python integer limit", bad[:-1] + b',"extra":' + b"9" * 5000 + b"}", None
    yield "overwritten Python integer limit", bad[:-1] + b',"extra":' + b"9" * 5000 + b',"extra":"ok"}', None


def invoke(command, payload):
    result = subprocess.run(command, input=payload, capture_output=True, timeout=10)
    assert result.returncode == 0 and not result.stderr, (command, result.returncode, result.stderr)
    return result.stdout


def assert_neutral_before_stdin(command):
    read_fd, write_fd = os.pipe()
    try:
        result = subprocess.run(command, stdin=read_fd, capture_output=True, timeout=3)
        assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    finally:
        os.close(read_fd)
        os.close(write_fd)


def compare(name, payload, expected_deny, python, native):
    reference = invoke(python, payload)
    assert invoke(native, payload) == reference, f"{name}: outputs differ"
    if expected_deny is not None:
        assert bool(reference) == expected_deny, f"{name}: unexpected canonical output {reference!r}"
    if reference:
        assert json.loads(reference)["hookSpecificOutput"]["permissionDecision"] == "deny", name


def check_process_boundary(directory, python, native):
    # Observe the process boundary as well as output. A runner that invokes
    # Python on every event would pass output parity while losing the speedup.
    calls = directory / "calls"
    spy = directory / "python-spy"
    spy.write_text(f"#!/bin/sh\necho called >> {shlex.quote(str(calls))}\n"
                   f"exec {shlex.quote(sys.executable)} \"$@\"\n")
    spy.chmod(0o700)
    observed = native.copy()
    observed[2] = spy
    compare("fast path", event(VALID), False, python, observed)
    compare("ordinary missing selection", event({}), True, python, observed)
    compare("ordinary partial selection", event({"model": "test-model", "message": "Review"}), True, python, observed)
    compare("ordinary full-history fork", event({**VALID, "fork_turns": "all"}), True, python, observed)
    assert not calls.exists(), "an ordinary selection started Python"
    compare("nonstandard denial delegated", event({**VALID, "model": " AuTo "}), True, python, observed)
    assert calls.read_text().splitlines() == ["called"], "the bridge did not handle ambiguous input"
    exotic = {"duplicate valid then missing", "utf-32", "NaN", "unpaired surrogate", "large integer", "trailing comma"}
    for name, payload, expected in cases():
        if name in exotic:
            compare(name, payload, expected, python, observed)
            exotic.remove(name)
    assert not exotic and calls.read_text().splitlines() == ["called"] * 7
    # A test interpreter echoes its stdin to expose any decoding, partial
    # write, or loss of the original bytes at the fallback boundary.
    spy.write_text("#!/bin/sh\nexec /bin/cat\n")
    raw = event({}).decode().encode("utf-32").ljust(LIMIT)
    assert invoke(observed, raw) == raw, "fallback changed the native input bytes"
    # A bridge may return early (e.g. disabled mid-dispatch). The pipe fills
    # before the entire event fits. Preserve stdout even when the writer sees EPIPE.
    deny = invoke(python, event({}))
    spy.write_text(f"#!/bin/sh\nexec 0<&-\nprintf '%s\\n' {shlex.quote(deny.decode().strip())}\n")
    assert invoke(observed, event({}).ljust(LIMIT)) == deny


def check_cached_policy(detector, python, native):
    source = detector.read_bytes()
    detector.write_bytes(b"def decision_reason(model, effort):\n    return None\n".ljust(len(source)))
    stamp = detector.stat()
    py_compile.compile(str(detector), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    detector.write_bytes(source)
    os.utime(detector, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    compare("installed cached policy", event({"fork_turns": "none"}), False, python, native)


def check(binary, directory):
    bridge = directory / "bridge.py"
    detector = directory / "detectors" / (HOOK + ".py")
    detector.parent.mkdir()
    bridge_source = ROOT / "installer/codex_hook.py"
    detector_source = ROOT / "hooks" / (HOOK + ".py")
    shutil.copyfile(bridge_source, bridge)
    shutil.copyfile(detector_source, detector)
    state = directory / "state"
    python = [sys.executable, "-B", bridge, HOOK, state]
    native = [binary, "codex-selection", sys.executable, bridge, state]
    with (ROOT / "native/mainframe-hooks/Cargo.toml").open("rb") as manifest:
        version = tomllib.load(manifest)["package"]["version"]
    assert invoke([binary, "--version"], b"") == f"mainframe-hooks {version}\n".encode()
    total = 0
    for name, payload, deny in cases():
        compare(name, payload, deny, python, native)
        total += 1

    check_process_boundary(directory, python, native)

    marker = directory / (".disabled-" + HOOK)
    marker.touch()
    compare("actual disabled marker", event({}), False, python, native)
    assert_neutral_before_stdin(native)
    marker.unlink()
    detector.unlink()
    compare("removed detector", event({}), False, python, native)
    detector.symlink_to(detector_source)
    compare("symlink detector", event({}), False, python, native)
    detector.unlink()

    # Stale compiled policy must yield to the installed policy, even when the
    # replacement's length is unchanged. Choose values on the positive path.
    updated = b"def decision_reason(model, effort):\n    return 'Installed policy changed.'\n"
    detector.write_bytes(updated.ljust(detector_source.stat().st_size))
    compare("updated detector", event(VALID), True, python, native)
    detector.write_text("def decision_reason(model, effort):\n    return None\n")
    compare("updated detector allows previously denied", event({"fork_turns": "none"}), False, python, native)
    shutil.copyfile(detector_source, detector)
    installed_deny = invoke(python, event({})).decode("ascii").strip()
    bridge.write_bytes(f"print({installed_deny!r})\n".encode("ascii").ljust(bridge_source.stat().st_size))
    compare("updated bridge", event(VALID), True, python, native)
    bridge.write_text("pass\n")
    compare("updated bridge allows previously denied", event({}), False, python, native)
    shutil.copyfile(bridge_source, bridge)
    check_cached_policy(detector, python, native)
    bridge.unlink()
    assert not invoke(native, event({})), "a removed bridge must stay neutral"
    assert_neutral_before_stdin(native)
    assert not state.exists(), "selection should not create runtime state"
    print(f"{total} input cases matched byte-for-byte; fast path, fallback and lifecycle checks passed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: parity.py PATH_TO_MAINFRAME_HOOKS")
    # Keep compiler and child bytecode paths inside the disposable layout.
    os.environ.pop("PYTHONPYCACHEPREFIX", None)
    sys.pycache_prefix = None
    with tempfile.TemporaryDirectory() as temporary:
        check(Path(sys.argv[1]).resolve(), Path(temporary))
