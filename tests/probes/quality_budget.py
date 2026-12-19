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
from probes.quality_edits import Overlap, edit
from test_native_dispatch import BINARY, NativeDispatchTests, runtime


CASES = {
    "clean": (),
    "mixed": ("TLS verification disabled", "no-async-promise-executor"),
    "combined": ("TLS verification disabled", "Node DB resource:", "Node concurrency:"),
    "security": ("TLS verification disabled",),
    "complexity": ("complexity:",),
    "update-pair": ("no-async-promise-executor",),
    "update-overlap": ("no-async-promise-executor",),
    "update": ("no-async-promise-executor",),
    "update-complexity": ("complexity:",),
    "update-threshold": ("complexity:",),
    "update-pair-threshold": ("complexity:",),
    "batch": ("no-async-promise-executor",) + (("work7", "100 -> 101") if BINARY else ()),
}


def expected_labels(case, index):
    if case == "mixed":
        return tuple(label for bit, label in enumerate(CASES[case]) if index & (1 << bit))
    return CASES[case]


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


def post_issues(out, case, index, changes, checkpoints, git, workers, overlap=None):
    stale = overlap is not None and index < workers - 1
    if overlap and not stale:
        case = "update"
    labels = expected_labels(case, index)
    if not out:
        return [] if stale else ["missing " + label for label in labels]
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
    if stale:
        notes = [part for part in message.split("\n\n") if part != CHECKPOINT.MESSAGE]
        return overlap.accept(index, "\n\n".join(notes))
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
            if case == "combined" else {"security": 1, "update": 2, "update-pair": 3, "batch": 100}[case])
    return f"  - {paths[0].name}:{line} — "


def _consume_clones(case, workers, paths, rows):
    # Concurrent workers introduce the same branches in distinct files.
    sizes = {"complexity": 37, "update-complexity": 6, "update-threshold": 17, "update-pair-threshold": 18}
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


def _unavailable(message):
    if "unavailable" not in message:
        return ""
    reasons = ("Fallow structural review", "Fallow unavailable", "Oxlint", "Semgrep",
               "growth review", "Modern web review", "protection unavailable")
    matched = [key for key in reasons if key in message]
    return "unavailable " + ", ".join(matched) if matched else "unavailable"


def unexpected_output(raw):
    # Keep silent phases strict without exposing paths or analyzer output.
    reason = _unavailable(raw.decode(errors="replace"))
    return "unexpected output" + (": " + reason if reason else "")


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
    if reason := _unavailable(message):
        problems.append(reason)
    if case in ("update", "update-pair") and "Fallow" in message:
        problems.append("unexpected Fallow advice")

    return problems


def measure(product, commands, home, workers, git, case, check_snapshot=False, profile=False, companions=0):
    root = home / f"{product}-{workers}"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), PYTHONPATH="", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    # Only batch creates preimages that must stay outside the fixture commit.
    if case != "batch":
        events = [edit(product, root, i, case) for i in range(workers)]
    overlap = Overlap(product, workers) if case == "update-overlap" else None
    if git:
        for i in range(companions):
            (root / f"lib{i}.ts").write_text(f"export const value{i} = {i};\n")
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
        if phase == "PreToolUse" and not overlap:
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
            problems.extend(post_issues(out, case, index, changes, checkpoints, git, workers, overlap))
        elif out:
            problems.append(unexpected_output(out))
        return elapsed, problems

    failures = 0
    with ThreadPoolExecutor(workers) as pool:
        for step, phase in enumerate(("PreToolUse", "PostToolUse", "PostToolUse", "Stop")):
            command = commands(phase)
            start_cpu = child_cpu()
            rows = list(pool.map(invoke, range(workers), events))
            cpu = (child_cpu() - start_cpu) * 1000 / workers
            if step == 0 and overlap:
                # Model competing writes that all took the same before image.
                for changes, _, _ in events:
                    for path, source in changes.items():
                        path.write_text(source)
            if step == 1 and overlap:
                errors = overlap.issues()
                for _, problems in rows:
                    problems.extend(errors)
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
            if step == 1 and profile:
                try:
                    quality_profile.report(traces, workers)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    failures += 1
                    print("incomplete profile", type(error).__name__)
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
    parser.add_argument("--companions", type=int, default=0, help="commit up to 1000 additional TS files")
    parser.add_argument("--profile", action="store_true", help="diagnose PostToolUse costs separately from timings")
    parser.add_argument("--count-launches", action="store_true",
                        help="count Oxlint and Semgrep invocations per burst, adds timing overhead")
    parser.add_argument("--check-snapshot", action="store_true",
                        help="trace Git on tracked updates to verify the pinned snapshot path, adds overhead")
    args = parser.parse_args()
    if args.companions and (not args.git or not 1 <= args.companions <= 1000):
        parser.error("--companions requires --git and 1 to 1000 files")
    if args.check_snapshot and args.case == "update-overlap":
        parser.error("superseded edits do not run snapshot discovery")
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
        print("case", args.case, "git", args.git, "native metrics", bool(BINARY), "companions", args.companions)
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
                                        fixture.home, workers, args.git, args.case, args.check_snapshot, args.profile,
                                        args.companions)
        # Process-wide high water mark including setup, not aggregate burst memory.
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        print("probe_max_child_rss_kib", peak // 1024 if sys.platform == "darwin" else peak)
        if failures:
            raise SystemExit(f"{failures} callback or burst failures")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
