"""Measure registered desktop callbacks with preinstalled tools in isolated homes."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import os
import resource
import shlex
from statistics import median
import subprocess
import sys
import threading
import time
from unittest.mock import patch

from test_commit_checkpoint import HOOK as CHECKPOINT
from test_database_advice import JS, TLS
from test_native_dispatch import BINARY, NativeDispatchTests, runtime


CASES = {
    "clean": (),
    "mixed": ("TLS verification disabled", "no-async-promise-executor"),
    "combined": ("TLS verification disabled", "Node DB resource:", "Node concurrency:"),
    "security": ("TLS verification disabled",),
    "complexity": ("complexity:",),
    "update": ("no-async-promise-executor",),
    "update-complexity": ("complexity:",),
    "update-threshold": ("complexity:",),
    "batch": ("no-async-promise-executor",) + (("work7", "100 -> 101") if BINARY else ()),
}


def expected_labels(case, index):
    if case == "mixed":
        return tuple(label for bit, label in enumerate(CASES[case]) if index & (1 << bit))
    return CASES[case]


def batch_edit(root, index):
    # One real multi-path tool call. All eight functions need metrics on both passes.
    changes = {}
    blocks = []
    for i in range(8):
        path = root / f"part{index}-{i}.ts"
        old = f"  return {i};"
        new = ("  record();\n" if i == 7 else "") + f"  return {i + 1};"
        if i == 0:
            new = "  return new Promise(async resolve => resolve(1));"
        body = f"export function work{i}() {{\n" + "  tick();\n" * (98 if i < 7 else 97) + old + "\n}\n"
        path.write_text(body)
        changes[path] = body.replace(old, new)
        lines = "".join("+" + line + "\n" for line in new.splitlines())
        blocks.append(f"*** Update File: {path.name}\n@@\n-{old}\n{lines}")
    change = "*** Begin Patch\n" + "".join(blocks) + "*** End Patch\n"
    data = dict(session_id="shared", agent_id=f"{root.name}-agent{index}", tool_use_id=f"{root.name}-op{index}",
                cwd=str(root), tool_name="apply_patch", tool_input={"command": change})
    return changes, data, {"ok": True}


def edit(product, root, index, case):
    if case == "batch":
        return batch_edit(root, index)
    name = f"{root.name}-service{index}.ts"
    path = root / name
    data = dict(session_id="shared", tool_use_id=name, cwd=str(root))
    if case.startswith("update"):
        old = f"  return {index};"
        new = f"  return new Promise(async resolve => resolve({index}));"
        before = f"export function work{index}() {{\n{old}\n}}\n"
        if case == "update-complexity":
            new = "  " + "".join(f"if (v === {i}) return {i}; " for i in range(35)) + "return -1;"
            before = (f"export function inherited{index}(v) {{\n{new.replace('===', '>')}\n}}\n"
                      f"export function work{index}(v) {{\n{old}\n}}\n")
        if case == "update-threshold":
            before = (f"export function work{index}(v) {{\n"
                      + "".join(f"  if (v === {i}) return {i};\n" for i in range(15))
                      + old + "\n}\n")
            new = f"  return v === 15 ? 15 : {index};"
        path.write_text(before)
        if product == "codex":
            change = f"*** Begin Patch\n*** Update File: {name}\n@@\n-{old}\n+{new}\n*** End Patch\n"
            data.update(agent_id=name, tool_name="apply_patch", tool_input={"command": change})
            response = {"ok": True}
        else:
            data.update(tool_name="Edit", tool_input=dict(file_path=str(path), old_string=old, new_string=new))
            response = dict(filePath=str(path), originalFile=before, oldString=old, newString=new, replaceAll=False)
        return {path: before.replace(old, new)}, data, response
    if case == "complexity":
        source = (f"export function work{index}(value) {{\n"
                  + "".join(f"  if (value === {i}) return {i};\n" for i in range(35))
                  + "  return -1;\n}\n")
    elif case == "clean":
        source = TLS.replace("rejectUnauthorized: false", "rejectUnauthorized: true")
    elif case == "mixed":
        # All files reach the same scanners. Vary findings and exact lines independently.
        source = "\n" * index + ("" if index & 1 else "// ") + TLS
        source += "new Promise(" + ("async " if index & 2 else "") + "resolve => resolve(1));\n"
    elif case == "security":
        source = TLS
    else:
        source = JS + TLS + f"await Promise.all(urls{index}.map(url => fetch(url)));\n"
    if product == "codex":
        lines = "".join("+" + line for line in source.splitlines(True))
        change = f"*** Begin Patch\n*** Add File: {name}\n{lines}*** End Patch\n"
        data.update(agent_id=name, tool_name="apply_patch", tool_input={"command": change})
        response = {"ok": True}
    else:
        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})
        response = dict(filePath=str(path), content=source, type="create", originalFile=None)
    return {path: source}, data, response


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def summary(rows, cpu=0):
    # All attempts contribute to latency. Only correct results count towards deadlines.
    durations = sorted(dt for dt, _ in rows)
    n = len(rows)
    correct = [dt for dt, problems in rows if not problems]
    return {
        "passed": len(correct),
        "median_ms": round(median(durations)),
        "max_ms": round(durations[-1]),
        "child_cpu_ms_per_call": round(cpu),
        # Nearest rank. At fewer than 20/100 samples these equal the observed maximum.
        "p95_ms": round(durations[n - n // 20 - 1]),
        "passed_under_5s": sum(dt < 5000 for dt in correct),
        "p99_ms": round(durations[n - n // 100 - 1]),
        "passed_under_2s": sum(dt < 2000 for dt in correct),
    }


def post_issues(out, case, index, changes, checkpoints, git, workers):
    labels = expected_labels(case, index)
    if not out:
        return ["missing " + label for label in labels]
    try:
        payload = json.loads(out)
        message = payload["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        return ["invalid PostToolUse advice"]
    expected = {"hookEventName": "PostToolUse", "additionalContext": message}
    if not isinstance(message, str) or payload != {"hookSpecificOutput": expected}:
        return ["invalid PostToolUse advice"]
    if CHECKPOINT.MESSAGE in message:
        if checkpoints is None or message.count(CHECKPOINT.MESSAGE) != 1:
            return ["unexpected checkpoint"]
        checkpoints[index] = True
        if not labels and message == CHECKPOINT.MESSAGE:
            return []
    if not labels:
        return ["unexpected output"]
    return finding_issues(message, case, index, list(changes), git, workers=workers)


def _location(case, label, paths, index):
    if case == "mixed":
        return f"  - {paths[0].name}:{index + 1 + CASES[case].index(label)} — "
    if label == "complexity:":
        line = 4 if case == "update-complexity" else 1
        return f"  - complexity: {paths[0].name}:{line} `work{index}` "
    if case == "batch" and label in ("work7", "100 -> 101"):
        return f"  - TypeScript function: {paths[7].name}:1 `work7` "
    line = ({"TLS verification disabled": 6, "Node DB resource:": 4, "Node concurrency:": 7}[label]
            if case == "combined" else {"security": 1, "update": 2, "batch": 100}[case])
    return f"  - {paths[0].name}:{line} — "


def _consume_clones(case, workers, paths, rows):
    # Concurrent workers introduce the same branches in distinct files.
    sizes = {"complexity": 37, "update-complexity": 6, "update-threshold": 17}
    if case == "batch" and workers == 1:
        clones = {f"  - duplication: {path.name}:2 (99 lines)" for path in paths}
        clone = next((row for row in rows if row in clones), None)
        if clone:
            rows.remove(clone)
        return bool(clone)
    if case == "batch":
        expected = [f"  - duplication: {path.name}:1 (100 lines)" for path in paths[:6]]
        expected.append("  - ...and 2 more")
    elif workers > 1 and case in sizes:
        expected = [f"  - duplication: {paths[0].name}:1 ({sizes[case]} lines)"]
    else:
        return True
    if rows[-len(expected):] != expected:
        return False
    del rows[-len(expected):]
    return True


def finding_issues(message, case, index, paths, git, *, workers=1):
    labels = expected_labels(case, index)
    problems = []
    rows = [line for line in message.splitlines() if line.startswith("  - ")]
    if git and case in ("combined", "security", "complexity"):
        # These new files have no importers. Fallow must report the owned file.
        unused = f"  - unused file: {paths[0].name}"
        if unused in rows:
            rows.remove(unused)
        else:
            problems.append("missing unused file")
    if git and not _consume_clones(case, workers, paths, rows):
        problems.append("missing or misplaced duplication")
    matched = set()
    for label in labels:
        count = message.count(label)
        if count != 1:
            problems.append(("missing " if not count else "duplicate ") + label)
            continue
        prefix = _location(case, label, paths, index)
        row = next((line for line in rows if line.startswith(prefix) and label in line), None)
        if not row:
            problems.append("wrong attribution for " + label)
        else:
            matched.add(row)
    if len(matched) < len(rows):
        problems.append("unexpected finding")
    if not problems and len(matched) != len(labels) - int(case == "batch" and bool(BINARY)):
        problems.append("wrong finding count")
    if "complexity:" in labels and "inherited" in message:
        problems.append("wrong complexity attribution")
    if "unavailable" in message:
        reasons = ("Fallow structural review", "Fallow unavailable", "Oxlint", "Semgrep",
                   "growth review", "Modern web review", "protection unavailable")
        reasons = [key for key in reasons if key in message]
        problems.append("unavailable " + ", ".join(reasons) if reasons else "unavailable")
    if case == "update" and "Fallow" in message:
        problems.append("unexpected Fallow advice")

    return problems


def measure(product, commands, home, workers, git, case, check_snapshot=False, profile=False):
    root = home / f"{product}-{workers}"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), PYTHONPATH="", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    # Only batch creates preimages that must stay outside the fixture commit.
    if case != "batch":
        events = [edit(product, root, i, case) for i in range(workers)]
    if git:
        if case in ("clean", "mixed"):
            # Keep each new module reachable so Fallow should have nothing to report.
            imports = [f'import "./{path.stem}";\n' for changes, _, _ in events for path in changes]
            (root / "index.ts").write_text("".join(imports))
        for args in (["init", "-q", "--template="],
                     ["add", "."],
                     ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
                      "commit", "-q", "--allow-empty", "-m", "fixture"]):
            subprocess.run(["git", *args], cwd=root, env=env, check=True, timeout=5)

    if case == "batch":
        events = [edit(product, root, i, case) for i in range(workers)]
    if profile:
        from probes import quality_profile
        traces = home / f"{root.name}-profiles"
        traces.mkdir(mode=0o700)
    start = 0.0

    def release():
        nonlocal start
        start = time.monotonic()

    # Charge all workers from the same release, including scheduling delays.
    barrier = threading.Barrier(workers, action=release, timeout=20)
    # ZCode shares one recipient. Codex has a separate agent per edit.
    due = git and product == "zcode" and workers >= CHECKPOINT.EDIT_THRESHOLD
    checkpoints = [False] * workers if due else None

    def invoke(index, event):
        changes, data, response = event
        payload = dict(data, hook_event_name=phase)
        if phase == "PostToolUse":
            payload["tool_response"] = response
        raw = json.dumps(payload).encode()
        trace = home / f"{root.name}-{index}.trace"
        child_env = {**env, "GIT_TRACE": str(trace)} if check_snapshot and step == 1 else env
        cmd = quality_profile.observe(command, traces, index) if profile and step == 1 else command
        barrier.wait()
        try:
            result = subprocess.run(cmd, input=raw, cwd=root, env=child_env, capture_output=True,
                                    timeout=21, check=True)
            out, problems = result.stdout, []
        except subprocess.TimeoutExpired:
            out, problems = b"", ["timeout"]
        except subprocess.CalledProcessError as error:
            out, problems = b"", [f"exit {error.returncode}"]
        except OSError as error:
            out, problems = b"", [f"launch errno {error.errno}"]
        elapsed = (time.monotonic() - start) * 1000
        if phase == "PreToolUse":
            for path, source in changes.items():
                path.write_text(source)
        if problems:
            return elapsed, problems
        if step == 1:
            if check_snapshot:
                calls = trace.read_bytes() if trace.is_file() else b""
                if b"built-in: git worktree " in calls:
                    problems.append("registered Git worktree command")
                if calls.count(b"built-in: git read-tree ") != int(case != "update"):
                    problems.append("unexpected HEAD snapshot count")
                if b"built-in: git diff --name-only HEAD" not in calls:
                    problems.append("missing changed-path discovery")
            problems.extend(post_issues(out, case, index, changes, checkpoints, git, workers))
        elif out:
            problems.append("unexpected output")
        return elapsed, problems

    failures = 0
    with ThreadPoolExecutor(workers) as pool:
        for step, phase in enumerate(("PreToolUse", "PostToolUse", "PostToolUse", "Stop")):
            command = commands(phase)
            start_cpu = child_cpu()
            rows = list(pool.map(invoke, range(workers), events))
            cpu = (child_cpu() - start_cpu) * 1000 / workers
            if step == 1 and profile:
                quality_profile.report(traces, workers)
            if step == 1 and due and sum(checkpoints) != 1:
                # The shared recipient is part of every worker's contract. A
                # broken burst has no valid throughput or deadline successes.
                issue = f"expected one shared checkpoint, observed {sum(checkpoints)}"
                for _, problems in rows:
                    problems.append(issue)
            stats = summary(rows, cpu)
            print(product, workers, "replay" if step == 2 else phase, *stats.values(), flush=True)
            if stats["passed"] != workers:
                counts = Counter(issue for _, problems in rows for issue in problems)
                print("issues", json.dumps(counts, sort_keys=True), flush=True)
            failures += workers - stats["passed"]
    return failures


@contextmanager
def count_launches(home, enabled):
    """Instrument only the disposable shims, outside the normal timing run."""
    with ExitStack() as stack:
        log = home / "launches"
        if enabled:
            log.write_bytes(b"")
            for name in ("oxlint", "semgrep"):
                path = runtime.runtime_bin(home) / name
                if path.is_symlink() or not path.is_file():
                    raise ValueError("expected private analyzer shim")
                original = path.read_bytes()
                header, body = original.split(b"\n", 1)
                if header not in (b"#!/bin/sh", b"#!/bin/dash"):
                    raise ValueError("unexpected analyzer shim")
                stack.callback(path.write_bytes, original)
                counter = f"echo {name} >> {shlex.quote(str(log))}\n".encode()
                path.write_bytes(header + b"\n" + counter + body)
        yield
        if enabled:
            print("analyzer_launches", json.dumps(Counter(log.read_text().splitlines()), sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2], choices=range(1, 51))
    parser.add_argument("--git", action="store_true", help="use a disposable repository with a commit")
    parser.add_argument("--case", choices=CASES, default="combined")
    parser.add_argument("--profile", action="store_true", help="diagnose PostToolUse costs separately from timings")
    parser.add_argument("--count-launches", action="store_true",
                        help="count Oxlint and Semgrep invocations per burst, adds timing overhead")
    parser.add_argument("--check-snapshot", action="store_true",
                        help="trace Git on tracked updates to verify the pinned snapshot path, adds overhead")
    args = parser.parse_args()
    if args.check_snapshot and not args.case.startswith("update"):
        parser.error("--check-snapshot requires an update case")
    if args.case.startswith("update") and not args.git:
        parser.error("update cases require --git for tracked preimages")
    fixture = NativeDispatchTests()
    fixture.setUp()
    try:
        missing = AssertionError("Preinstall the managed analyzers on PATH")
        with patch.object(runtime, "_managed_node", side_effect=missing), \
             patch.object(runtime, "_managed_python", side_effect=missing):
            fixture.assertTrue(runtime.ensure(fixture.home, ("semgrep", "oxlint", "fallow"))["ready"])
        print("case", args.case, "git", args.git, "native metrics", bool(BINARY))
        if args.case.startswith("update"):
            launcher = runtime.runtime_bin(fixture.home) / "fallow"
            print("Fallow screen capable", b"MAINFRAME_FALLOW_SCREEN" in launcher.read_bytes()
                  and not (os.getenv("FALLOW_VERIFY_LOG") or os.getenv("FALLOW_SKIP_BINARY_VERIFY")))
        print("product workers phase passed median_ms max_ms child_cpu_ms_per_call p95_ms passed_under_5s"
              " p99_ms passed_under_2s")
        failures = 0
        # ZCode Write and Edit identify a single file per event.
        products = ("codex",) if args.case == "batch" else ("codex", "zcode")
        for product in products:
            adapter = fixture.adapter(product)
            fixture.apply(adapter, dispatch_build=(fixture.binary, fixture.checksum) if BINARY else None)
            for workers in dict.fromkeys(args.workers):
                with count_launches(fixture.home, args.count_launches):
                    failures += measure(product, fixture.quality_commands(adapter, product),
                                        fixture.home, workers, args.git, args.case, args.check_snapshot, args.profile)
        # Process-wide high water mark including setup, not aggregate burst memory.
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        print("probe_max_child_rss_kib", peak // 1024 if sys.platform == "darwin" else peak)
        if failures:
            raise SystemExit(f"{failures} callback or burst failures")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
