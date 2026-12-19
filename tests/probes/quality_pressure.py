"""Measure Semgrep handoff after a controlled period without available slots."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import hashlib
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch

from test_database_advice import JS, TLS, q


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_stime + usage.ru_utime


@contextmanager
def occupied_slots(state):
    with ExitStack() as stack:
        for i in range(8):
            name = hashlib.sha256(f"go-db-slot:{i}".encode()).hexdigest()[:32]
            if not stack.enter_context(q._try_claim(state / f"{name}.json.lock", lease=False)):
                raise AssertionError("fixture failed to acquire all slots")
        yield


def burst(root):
    state = root / "state"
    state.mkdir(mode=0o700)
    paths = [root / f"item{i}.ts" for i in range(8)]
    for i, path in enumerate(paths):
        path.write_text("\n" * i + JS + TLS + f"await Promise.all(urls{i}.map(url => fetch(url)));\n")

    peers = q._quality_module("scan_peers")
    claim, admission = peers._claim, q._database_scan_slot
    published = threading.Barrier(len(paths), timeout=4)
    waiting = threading.Event()
    started = []
    launches = []

    class ObservedChild(subprocess.Popen):
        def __init__(self, command, **options):
            super().__init__(command, **options)
            if Path(command[0]).name == "semgrep":
                launches.append(sum(str(arg).endswith(".ts") for arg in command))

    def elect(*args):
        published.wait()
        return claim(*args)

    @contextmanager
    def admit(*args, **kwargs):
        # Only the shared attempt excludes the caller's recovery budget.
        if q._SCAN_DEADLINE.get() <= deadline - peers.RESERVE:
            started.append(time.monotonic())
            waiting.set()
        with admission(*args, **kwargs) as result:
            yield result

    def scan(i, path):
        result = q._read_edit_scans([path], root, deadline, state)[path]
        expected = [(i + 4, q._DB_CHANNEL), (i + 6, q._SEMGREP_SECURITY_CHANNEL), (i + 7, q._COST_CHANNEL)]
        if result.issues or sorted((row.line, row.channel) for row in result.rows) != expected:
            raise AssertionError(f"missing or incorrect scanner results for {path.name}")

    # Isolate Semgrep. Full registered pressure and replay use quality_budget.py.
    with patch.object(peers, "_claim", elect), patch.object(q, "_database_scan_slot", admit), \
            patch.object(subprocess, "Popen", ObservedChild), \
            patch.object(q, "_node_findings", return_value=[]), ThreadPoolExecutor(len(paths)) as pool:
        with occupied_slots(state):
            cpu, start = child_cpu(), time.monotonic()
            deadline = start + 5
            tasks = [pool.submit(scan, i, path) for i, path in enumerate(paths)]
            if not waiting.wait(4):
                raise AssertionError("no batch reached admission")
            time.sleep(1.35)
        held = time.monotonic() - started[0]
        for task in tasks:
            task.result()
        elapsed = time.monotonic() - start
        if list(state.iterdir()):
            raise AssertionError("leaked claims or pipes")
        if sum(launches) < len(paths):
            raise AssertionError("incomplete Semgrep launch accounting")
        print(launches, round(1000 * held), round(1000 * (child_cpu() - cpu)), round(1000 * elapsed), flush=True)


if __name__ == "__main__":
    print("targets_per_launch hold_ms child_cpu_ms wall_ms")
    for _ in range(3):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, PYTHONPATH=""):
            burst(Path(temp).resolve())
