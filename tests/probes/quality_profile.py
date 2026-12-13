"""Opt-in PostToolUse diagnostics. Imported only in the probe, never installed."""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time


def observe(command, folder, index):
    # Keep the shell guards, selected Python, environment and installed bytes.
    # Only the probe's command copy loads this recorder before the bridge.
    pattern = '-B "$1/bridge.py"'
    if command[2].count(pattern) != 1:
        raise ValueError("unrecognized quality launcher")
    prefix = shlex.join([str(Path(__file__).resolve()), str(folder / str(index))])
    cmd = command.copy()
    cmd[2] = cmd[2].replace(pattern, f'-B {prefix} "$1/bridge.py"')
    return cmd


def read(folder, index):
    path = folder / str(index)
    if not path.is_file():
        raise ValueError(f"missing profile for callback {index}")
    data = json.loads(path.read_bytes())
    if not data.get("python") or data.pop("started") != data.pop("reaped"):
        raise ValueError("incomplete child accounting")
    return data


def report(folder, workers):
    traces = [read(folder, i) for i in range(workers)]
    print("stage calls wall_ms_per_callback cpu_ms_per_callback max_wall_ms")
    for name in sorted(set().union(*traces)):
        calls, wall, cpu = zip(*(data.get(name, (0, 0, 0)) for data in traces))
        print(name, sum(calls), round(sum(wall)/workers, 2), round(sum(cpu)/workers, 2), round(max(wall), 2))


def _command(argv, env):
    name = Path(argv[0]).name
    if name.startswith(("mainframe-hooks-", "mainframe-web-", "mainframe-systems-", "mainframe-kotlin-")):
        return "rust"
    if name == "fallow" and "--gate" in argv:
        return "fallow.screen_requested" if env.get("MAINFRAME_FALLOW_SCREEN") else "fallow.audit"
    return name if name in {"git", "oxlint", "semgrep", "xcrun", "fallow"} else "other"


def _record(path):
    started = time.monotonic()
    events = []
    counts = {"started": 0, "reaped": 0}

    class Child(subprocess.Popen):
        def __init__(self, args, **kwargs):
            self.stage = _command(args, kwargs.get("env") or os.environ)
            self.start = time.monotonic()
            super().__init__(args, **kwargs)
            counts["started"] += 1

        def poll(self):
            # POSIX poll (also called before kill) otherwise bypasses _try_wait.
            try:
                return self.wait(timeout=0)
            except subprocess.TimeoutExpired:
                return None

        # Use the same pid and wait flags as CPython's POSIX Popen. Charging
        # process-wide RUSAGE_CHILDREN deltas would double-count parallel scans.
        def _try_wait(self, wait_flags):
            pid, status, usage = os.wait4(self.pid, wait_flags)
            if pid:
                events.append((self.stage, time.monotonic() - self.start, usage.ru_utime + usage.ru_stime))
                counts["reaped"] += 1
            return pid, status

    def timed(fn, name):
        def call(*args, **kwargs):
            start, cpu = time.monotonic(), time.thread_time()
            try:
                return fn(*args, **kwargs)
            finally:
                events.append((name, time.monotonic() - start, time.thread_time() - cpu))
        return call

    def scanner(fn):
        def run(command, **options):
            start, cpu = time.monotonic(), time.thread_time()
            try:
                return fn(command, **options)
            except (subprocess.TimeoutExpired, TimeoutError) as error:
                reason = "timeout" if isinstance(error, subprocess.TimeoutExpired) else "expired"
                name = _command(command, options.get("env") or os.environ)
                events.append((f"{name}.{reason}", time.monotonic() - start, time.thread_time() - cpu))
                raise
        return run

    def admission(fn, name):
        @contextmanager
        def enter(*args, **kwargs):
            start, cpu = time.monotonic(), time.thread_time()
            try:
                with fn(*args, **kwargs) as result:
                    stage = "slot.denied" if name == "slot.enter" and result is False else name
                    events.append((stage, time.monotonic() - start, time.thread_time() - cpu))
                    start = None
                    yield result
            finally:
                if start is not None:
                    events.append((name, time.monotonic() - start, time.thread_time() - cpu))
        return enter

    def loader(fn):
        def load(name):
            module = fn(name)
            if module is not None and not getattr(module, "_profiled", False):
                instrument(module)
            return module
        return load

    def instrument(module):
        module._profiled = True
        if hasattr(module, "_run_scanner"):
            module._run_scanner = scanner(module._run_scanner)
        for key, label in (("_begin_write", "sqlite.begin"), ("_claim", "fifo.elect"),
                           ("_receive", "fifo.reply"), ("_exchange", "fifo.total"),
                           ("_fallow_diff", "diff"), ("build_advisory", "render"),
                           ("_verify", "rust.verify"), ("_dispatch_checkpoint", "checkpoint"),
                           ("_scan_slot", "slot.enter"), ("_locked", "state.enter")):
            if hasattr(module, key):
                wrap = admission if key in {"_scan_slot", "_locked"} else timed
                setattr(module, key, wrap(getattr(module, key), label))
        for key in ("_load_detector", "_quality_module"):
            if hasattr(module, key):
                setattr(module, key, loader(timed(getattr(module, key), "load")))

    subprocess.Popen = Child
    spec = importlib.util.spec_from_file_location("profiled_bridge", sys.argv[0])
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    instrument(bridge)
    bridge.main()
    events.append(("python", time.monotonic() - started, time.process_time()))
    data = {}
    for key, wall, cpu in events:
        row = data.setdefault(key, [0, 0, 0])
        row[0] += 1
        row[1] += 1000 * wall
        row[2] += 1000 * cpu
    with path.open("x") as stream:
        json.dump({**counts, **data}, stream)


if __name__ == "__main__":
    output = Path(sys.argv[1])
    sys.argv = sys.argv[2:]
    if not getattr(sys.flags, "safe_path", False):
        sys.path[0] = str(Path(sys.argv[0]).resolve().parent)
    _record(output)
