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
}


def edit(product, root, index, case):
    name = f"{root.name}-service{index}.ts"
    path = root / name
    if case == "complexity":
        source = (f"export function work{index}(value) {{\n"
                  + "".join(f"  if (value === {i}) return {i};\n" for i in range(35))
                  + "  return -1;\n}\n")
    elif case == "security":
        source = TLS
    else:
        source = JS + TLS + f"await Promise.all(urls{index}.map(url => fetch(url)));\n"
    data = dict(session_id="shared", tool_use_id=name, cwd=str(root))
    if product == "codex":
        lines = "".join("+" + line for line in source.splitlines(True))
        change = f"*** Begin Patch\n*** Add File: {name}\n{lines}*** End Patch\n"
        data.update(agent_id=name, tool_name="apply_patch", tool_input={"command": change})
        response = {"ok": True}
    else:
        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})
        response = dict(filePath=str(path), content=source, type="create", originalFile=None)
    return path, source, data, response


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def measure(product, commands, home, workers, git, case):
    root = home / f"{product}-{workers}"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(HOME=str(home), PYTHONPATH="", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    if git:
        for args in (["init", "-q", "--template="],
                     ["-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
                      "commit", "-q", "--allow-empty", "-m", "fixture"]):
            subprocess.run(["git", *args], cwd=root, env=env, check=True, timeout=5)

    events = [edit(product, root, i, case) for i in range(workers)]
    labels = CASES[case]
    barrier = threading.Barrier(workers, timeout=20)

    def invoke(event):
        path, source, data, response = event
        payload = dict(data, hook_event_name=phase)
        if phase == "PostToolUse":
            payload["tool_response"] = response
        raw = json.dumps(payload).encode()
        barrier.wait()
        start = time.monotonic()
        result = subprocess.run(command, input=raw, cwd=root, env=env, capture_output=True,
                                timeout=21, check=True)
        elapsed = (time.monotonic() - start) * 1000
        if phase == "PreToolUse":
            path.write_text(source)
        out = result.stdout
        problems = []
        if step == 1:
            for label in labels:
                count = out.count(label)
                if count != 1:
                    problems.append(("missing " if not count else "duplicate ") + label.decode())
            if b"unavailable" in out:
                problems.append("unavailable")
        elif out:
            problems.append("unexpected output")
        return elapsed, problems

    failures = 0
    with ThreadPoolExecutor(workers) as pool:
        for step, phase in enumerate(("PreToolUse", "PostToolUse", "PostToolUse", "Stop")):
            command = commands(phase)
            start_cpu = child_cpu()
            rows = list(pool.map(invoke, events))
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
    args = parser.parse_args()
    fixture = NativeDispatchTests()
    fixture.setUp()
    try:
        missing = AssertionError("Preinstall the managed analyzers on PATH")
        with patch.object(runtime, "_managed_node", side_effect=missing), \
             patch.object(runtime, "_managed_python", side_effect=missing):
            fixture.assertTrue(runtime.ensure(fixture.home, ("semgrep", "oxlint", "fallow"))["ready"])
        print("case", args.case, "git", args.git, "native metrics", bool(BINARY))
        print("product workers phase passed median_ms max_ms child_cpu_ms_per_call p95_ms passed_under_5s")
        failures = 0
        for product in ("codex", "zcode"):
            adapter = fixture.adapter(product)
            fixture.apply(adapter, dispatch_build=(fixture.binary, fixture.checksum) if BINARY else None)
            for workers in dict.fromkeys(args.workers):
                failures += measure(product, fixture.quality_commands(adapter, product),
                                    fixture.home, workers, args.git, args.case)
        if failures:
            raise SystemExit(f"{failures} callbacks with missing, unavailable or duplicate advice")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
