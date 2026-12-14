"""Opt-in registered Desktop waves across shared repositories and isolated profiles."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
import hashlib
import io
import json
import os
import platform
from pathlib import Path
import resource
import subprocess
import sys
import threading
import time
from typing import NamedTuple
from unittest.mock import patch

from probes import quality_budget as budget

PRODUCTS = ("codex", "zcode")


class Event(NamedTuple):
    product: str
    root: Path
    changes: dict
    data: dict
    response: dict


def wave_events(roots, workers, wave):
    events = []
    for lane in range(workers):
        product = PRODUCTS[lane % 2]
        root = roots[(lane // 2) % len(roots)]
        index = workers * wave + lane
        changes, data, response = budget.edit(product, root, index, "update")
        data["session_id"] = f"recipient-{lane}"
        if product == "codex":
            data["agent_id"] = f"agent-{lane}"
        events.append(Event(product, root, changes, data, response))
    return events


def wave_summary(rows):
    return {name: {k: v for k, v in budget.summary(rows[i::2]).items() if k != "child_cpu_ms_per_call"}
            for i, name in enumerate(PRODUCTS)}


def identity(hooks, checksum):
    digest = hashlib.sha256()
    for product in PRODUCTS:
        root = hooks[product]
        digest.update(product.encode())
        paths = [root / "bridge.py", *sorted((root / "detectors").rglob("*.py"))]
        if checksum:
            paths.append(root / ("mainframe-hooks-" + checksum))
        for path in paths:
            digest.update(str(path.relative_to(root)).encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def verify_fallow(commands, home):
    for product in PRODUCTS:
        with redirect_stdout(io.StringIO()):
            failures = budget.measure(product, commands[product], home, 1, True, "update-threshold")
        if failures:
            raise ValueError(f"{product} failed positive Fallow control")
    return list(PRODUCTS)


@contextmanager
def profiles():
    fixture = budget.NativeDispatchTests()
    fixture.setUp()
    try:
        missing = AssertionError("Preinstall the managed analyzers on PATH")
        runtime = budget.runtime
        with patch.object(runtime, "_managed_node", side_effect=missing), \
                patch.object(runtime, "_managed_python", side_effect=missing):
            status = runtime.ensure(fixture.home, ("semgrep", "oxlint", "fallow"))
            fixture.assertTrue(status["ready"])
        commands, states, hooks = {}, {}, {}
        for product in PRODUCTS:
            adapter = fixture.adapter(product)
            fixture.apply(adapter, dispatch_build=(fixture.binary, fixture.checksum) if budget.BINARY else None)
            commands[product] = fixture.quality_commands(adapter, product)
            states[product] = adapter.event_state
            hooks[product] = adapter.hooks
        yield fixture.home, commands, states, status["versions"], identity(hooks, fixture.checksum if budget.BINARY else None)
    finally:
        fixture.doCleanups()


def prepare(home, workers, waves, projects):
    scratch = home / "scratch"
    scratch.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), TMPDIR=str(scratch), PYTHONPATH="", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull)
    roots = [home / f"project-{i}" for i in range(projects)]
    for root in roots:
        root.mkdir()
    events = [wave_events(roots, workers, i) for i in range(waves)]
    for root in roots:
        for args in (["init", "-q", "--template="], ["add", "."],
                     ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
                      "commit", "-q", "-m", "fixture"]):
            subprocess.run(["git", *args], cwd=root, env=env, check=True, timeout=5)
    return events, env


def run_phase(pool, commands, events, phase, env, checkpoint, *, traces=None):
    name = {"replay": "PostToolUse", "delayed": "Stop"}.get(phase, phase)
    launch = {key: command(name) for key, command in commands.items()}
    if traces:
        from probes import quality_profile
        traces.mkdir(mode=0o700)
    start = []

    def release():
        start.append(time.monotonic())

    barrier = threading.Barrier(len(events), action=release, timeout=20)

    def invoke(index, event):
        command = launch[event.product]
        if traces:
            command = quality_profile.observe(command, traces, index)
        payload = dict(event.data, hook_event_name=name)
        if name == "PostToolUse":
            payload["tool_response"] = event.response
        raw = json.dumps(payload).encode()
        barrier.wait()
        try:
            out = subprocess.run(command, input=raw, cwd=event.root, env=env,
                                 capture_output=True, timeout=21, check=True).stdout
            problems = []
        except (OSError, subprocess.SubprocessError) as error:
            out, problems = b"", [type(error).__name__]
        elapsed = (time.monotonic() - start[0]) * 1000
        if phase == "PostToolUse":
            receipt = [False] if checkpoint else None
            problems.extend(budget.post_issues(out, "update", 0, event.changes, receipt, True, 1))
            if checkpoint and not receipt[0]:
                problems.append("missing checkpoint")
        elif out:
            problems.append(budget.unexpected_output(out))
        return elapsed, problems

    cpu = budget.child_cpu()
    rows = list(pool.map(invoke, range(len(events)), events))
    # Process-wide deltas are valid for the whole phase only.
    total = round(1000 * (budget.child_cpu() - cpu))
    record = dict(phase=phase, cpu_ms=total, results=wave_summary(rows), elapsed_ms=[dt for dt, _ in rows])
    if traces:
        record["profiles"] = [quality_profile.read(traces, i) for i in range(len(events))]
    print(json.dumps(record), flush=True)
    failed = [(i, issues) for i, (_, issues) in enumerate(rows) if issues]
    if failed:
        raise ValueError(f"{phase} failures: {failed}")


def run(args):
    from probes.quality_retention import inspect_state, scan_claims

    with profiles() as (home, commands, states, versions, digest), ThreadPoolExecutor(args.workers) as pool:
        waves, env = prepare(home, args.workers, args.waves, args.projects)
        launcher = budget.runtime.runtime_bin(home) / "fallow"
        screen = b"MAINFRAME_FALLOW_SCREEN" in launcher.read_bytes() and not (
            env.get("FALLOW_VERIFY_LOG") or env.get("FALLOW_SKIP_BINARY_VERIFY"))
        host = [sys.platform, platform.machine(), platform.release(), os.cpu_count(), platform.python_version()]
        spec = dict(vars(args), case="tracked-v3", native=bool(budget.BINARY),
                    checkpoint=budget.CHECKPOINT.EDIT_THRESHOLD, versions=versions, host=host, screen=screen)
        print(json.dumps(dict(workload=spec, hooks_sha256=digest, run=os.urandom(16).hex())), flush=True)
        scratch = Path(env["TMPDIR"])
        initial = set(scratch.iterdir())  # Git setup can create toolchain caches.
        begin = time.monotonic()
        for number, events in enumerate(waves, 1):
            if number > 1:
                time.sleep(args.pause)
            print(json.dumps(dict(wave=number, elapsed_s=round(time.monotonic() - begin, 2))), flush=True)
            def measure(phase, checkpoint=False):
                traces = home / f"profile-{number}-{phase}" if args.profile else None
                run_phase(pool, commands, events, phase, env, checkpoint, traces=traces)

            measure("PreToolUse")
            if args.delayed and number == 1:
                measure("delayed")
                for i, product in enumerate(PRODUCTS):
                    inspect_state(states[product], 0, pending=len(events[i::2]), delayed=True)
            for event in events:
                for path, source in event.changes.items():
                    path.write_text(source)
            measure("PostToolUse", number == budget.CHECKPOINT.EDIT_THRESHOLD)
            scans = {name: scan_claims(states[name], name, [e.data for e in events[i::2]])
                     for i, name in enumerate(PRODUCTS)}
            for phase in ("replay", "Stop"):
                measure(phase)
            for i, product in enumerate(PRODUCTS):
                lanes = len(events[i::2])
                stats = inspect_state(states[product], number * lanes, delayed=args.delayed)
                if stats["receipts"] != lanes:
                    raise ValueError(f"operation mismatch: {product} {stats}")
                if stats["scopes"] != lanes or stats["warned"] != lanes * (number >= budget.CHECKPOINT.EDIT_THRESHOLD):
                    raise ValueError(f"checkpoint scope mismatch: {product} {stats}")
                print(json.dumps(dict(product=product, scans=scans[product], **stats)), flush=True)
            if set(scratch.iterdir()) != initial:
                raise ValueError("temporary entries changed after Stop")
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        elapsed = round(time.monotonic() - begin, 2)
        controls = verify_fallow(commands, home)
    print(json.dumps(dict(complete=True, peak_child_kib=peak // 1024 if sys.platform == "darwin" else peak,
                          elapsed_s=elapsed, fallow_controls=controls)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, choices=range(2, 51))
    parser.add_argument("--projects", type=int, default=1)
    parser.add_argument("--waves", type=int, default=3, choices=range(1, 50))
    parser.add_argument("--pause", type=float, default=0)
    parser.add_argument("--delayed", action="store_true", help="Stop before the first postimage, then resume")
    parser.add_argument("--profile", action="store_true", help="record per-lane stages, excluded from timing comparisons")
    args = parser.parse_args()
    if not 1 <= args.projects <= args.workers // 2 or not 0 <= args.pause <= 30:
        parser.error("require one worker per product per project and pause in 0..30 s")
    run(args)


if __name__ == "__main__":
    main()
