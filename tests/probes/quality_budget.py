"""Measure registered desktop callbacks with preinstalled tools in isolated homes."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
import resource
from statistics import median
import subprocess
import threading
import time
from unittest.mock import patch

from test_database_advice import JS, TLS
from test_native_dispatch import BINARY, NativeDispatchTests, runtime


CASES = {
    "combined": (b"TLS verification disabled", b"Node DB resource:", b"Node concurrency:"),
    "security": (b"TLS verification disabled",),
    "complexity": (b"complexity:",),
    "update": (b"no-async-promise-executor",),
    "update-complexity": (b"complexity:",),
    "update-threshold": (b"complexity:",),
    "batch": (b"no-async-promise-executor",) + ((b"work7", b"100 -> 101") if BINARY else ()),
}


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


def measure(product, commands, home, workers, git, case, check_snapshot=False):
    root = home / f"{product}-{workers}"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), PYTHONPATH="", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    tracked = case.startswith("update")
    if tracked:
        events = [edit(product, root, i, case) for i in range(workers)]
    if git:
        for args in (["init", "-q", "--template="],
                     ["add", "."],
                     ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
                      "commit", "-q", "--allow-empty", "-m", "fixture"]):
            subprocess.run(["git", *args], cwd=root, env=env, check=True, timeout=5)

    if not tracked:
        events = [edit(product, root, i, case) for i in range(workers)]
    labels = CASES[case]
    barrier = threading.Barrier(workers, timeout=20)

    def invoke(index, event):
        changes, data, response = event
        payload = dict(data, hook_event_name=phase)
        if phase == "PostToolUse":
            payload["tool_response"] = response
        raw = json.dumps(payload).encode()
        trace = home / f"{root.name}-{index}.trace"
        child_env = {**env, "GIT_TRACE": str(trace)} if check_snapshot and step == 1 else env
        barrier.wait()
        start = time.monotonic()
        result = subprocess.run(command, input=raw, cwd=root, env=child_env, capture_output=True,
                                timeout=21, check=True)
        elapsed = (time.monotonic() - start) * 1000
        if phase == "PreToolUse":
            for path, source in changes.items():
                path.write_text(source)
        out = result.stdout
        problems = []
        if step == 1:
            if check_snapshot:
                calls = trace.read_bytes() if trace.is_file() else b""
                if b"built-in: git worktree " in calls:
                    problems.append("registered Git worktree command")
                if calls.count(b"built-in: git read-tree ") != int(case != "update"):
                    problems.append("unexpected HEAD snapshot count")
                if b"built-in: git diff --name-only HEAD" not in calls:
                    problems.append("missing changed-path discovery")
            if case in ("update-complexity", "update-threshold"):
                name = next(iter(changes)).name
                line = 4 if case == "update-complexity" else 1
                if b"inherited" in out or f"complexity: {name}:{line} `work{index}`".encode() not in out:
                    problems.append("wrong complexity attribution")
            if case == "update" and b"Fallow" in out:
                problems.append("unexpected Fallow advice")
            for label in labels:
                count = out.count(label)
                if count != 1:
                    problems.append(("missing " if not count else "duplicate ") + label.decode())
            if b"unavailable" in out:
                reasons = (b"Fallow structural review", b"Fallow unavailable", b"Oxlint", b"Semgrep",
                           b"growth review", b"Modern web review", b"protection unavailable")
                reasons = [key.decode() for key in reasons if key in out]
                problems.append("unavailable " + ", ".join(reasons) if reasons else "unavailable")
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
            durations = sorted(dt for dt, _ in rows)
            passed = sum(not problems for _, problems in rows)
            # Nearest rank. Reserve the tail estimate for bursts of at least 20.
            p95 = round(durations[workers - workers // 20 - 1]) if workers >= 20 else "-"
            within = sum(not problems and dt < 5000 for dt, problems in rows)
            print(product, workers, "replay" if step == 2 else phase, passed,
                  round(median(durations)), round(max(durations)), round(cpu), p95, within, flush=True)
            if passed != workers:
                counts = Counter(issue for _, problems in rows for issue in problems)
                print("issues", json.dumps(counts, sort_keys=True), flush=True)
            failures += workers - passed
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2], choices=range(1, 51))
    parser.add_argument("--git", action="store_true", help="use a disposable repository with a commit")
    parser.add_argument("--case", choices=CASES, default="combined")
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
        print("product workers phase passed median_ms max_ms child_cpu_ms_per_call p95_ms passed_under_5s")
        failures = 0
        # ZCode Write and Edit identify a single file per event.
        products = ("codex",) if args.case == "batch" else ("codex", "zcode")
        for product in products:
            adapter = fixture.adapter(product)
            fixture.apply(adapter, dispatch_build=(fixture.binary, fixture.checksum) if BINARY else None)
            for workers in dict.fromkeys(args.workers):
                failures += measure(product, fixture.quality_commands(adapter, product),
                                    fixture.home, workers, args.git, args.case, args.check_snapshot)
        if failures:
            raise SystemExit(f"{failures} callbacks with missing, unavailable or duplicate advice")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
