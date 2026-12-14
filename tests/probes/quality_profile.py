"""Opt-in callback diagnostics. Imported only in the probe, never installed.

Count-only stages have zero timing fields. File counters measure CPython
audit attempts during bridge import and execution, including failed opens
and descriptor wrappers. Write intent is a subset of opens. These counts
exclude native SQLite I/O and work inside children. Child counts track
direct successful Popen launches and wait4 reaps, including timeouts.
"""
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from threading import Lock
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
    started, reaped = data.pop("started", None), data.pop("reaped", None)
    if (not data.get("python") or type(started) is not int or type(reaped) is not int
            or started < 0 or started != reaped):
        raise ValueError("incomplete child accounting")
    data["child.started"] = [started, 0, 0]
    data["child.reaped"] = [reaped, 0, 0]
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


class _FileCounts:
    """Keep only fixed-size counters, never the audit arguments."""
    write = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
    names = {"open": "fs.open", "os.rename": "fs.rename", "os.remove": "fs.unlink"}

    def __init__(self):
        self.lock = Lock()
        self.counts = dict.fromkeys((*self.names.values(), "fs.write_intent"), 0)

    def __call__(self, event, args):
        stage = self.names.get(event)
        if stage:
            with self.lock:
                self.counts[stage] += 1
                if event == "open" and len(args) == 3 and type(args[2]) is int and args[2] & self.write:
                    self.counts["fs.write_intent"] += 1


def _record(path):
    started = time.monotonic()
    events = []
    counts = {"started": 0, "reaped": 0}
    child_lock = Lock()

    class Child(subprocess.Popen):
        def __init__(self, args, **kwargs):
            self.stage = _command(args, kwargs.get("env") or os.environ)
            self.start = time.monotonic()
            super().__init__(args, **kwargs)
            with child_lock:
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
                with child_lock:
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

    module_lock = Lock()

    def loader(fn):
        def load(name):
            module = fn(name)
            with module_lock:
                if module is not None and not getattr(module, "_profiled", False):
                    instrument(module)
            return module
        return load

    def instrument(module):
        if hasattr(module, "_exchange"):
            module._claim = timed(module._claim, "fifo.elect")
        if hasattr(module, "_dispatch_data"):
            dispatch = module._dispatch_data
            channels = {name: timed(dispatch, "channel." + label) for name, label in (
                ("mainframe-code-quality", "quality"), ("mainframe-fallow-quality", "fallow"),
                ("mainframe-commit-checkpoint", "checkpoint"))}
            module._dispatch_data = lambda name, *a, **kw: channels.get(name, dispatch)(name, *a, **kw)
        if hasattr(module, "_run_oxlint"):
            lint = module._run_oxlint

            def measure(sources, *args, **kwargs):
                # Direct scans use source.ts, peer and multi-file batches source0.ts.
                group = "batch" if any(name.startswith("source0.") for name in sources) else "direct"
                events.append((f"oxlint.{group}.targets.{len(sources)}", 0, 0))
                return lint(sources, *args, **kwargs)
            module._run_oxlint = measure
        if hasattr(module, "_gate"):
            gate = module._gate
            observed = set()

            def reported_gate(report):
                value = gate(report)
                if value in ("all", "new-only") and value not in observed:
                    observed.add(value)
                    events.append(("gate." + value, 0, 0))
                return value
            module._gate = reported_gate
        if hasattr(module, "_run_scanner"):
            module._run_scanner = scanner(module._run_scanner)
        for key, label in (("_begin_write", "sqlite.begin"),
                           ("_receive", "fifo.reply"), ("_exchange", "fifo.total"),
                           ("_fallow_diff", "diff"),
                           ("_render_advisory" if hasattr(module, "_render_advisory") else "build_advisory", "render"),
                           ("_verify", "rust.verify"), ("_dispatch_checkpoint", "checkpoint"),
                           ("_scan_slot", "slot.enter"), ("_locked", "state.enter")):
            if hasattr(module, key):
                wrap = admission if key in {"_scan_slot", "_locked"} else timed
                setattr(module, key, wrap(getattr(module, key), label))
        for key in ("_load_detector", "_quality_module"):
            if hasattr(module, key):
                setattr(module, key, loader(timed(getattr(module, key), "load")))
        module._profiled = True

    subprocess.Popen = Child
    files = _FileCounts()
    sys.addaudithook(files)
    spec = importlib.util.spec_from_file_location("profiled_bridge", sys.argv[0])
    bridge = importlib.util.module_from_spec(spec)
    timed(spec.loader.exec_module, "bridge.load")(bridge)
    instrument(bridge)
    bridge.main()
    events.append(("python", time.monotonic() - started, time.process_time()))
    # Bridge loading must open its source or bytecode. Reject a suppressed
    # audit hook and snapshot before writing the trace itself.
    if not files.counts["fs.open"]:
        raise ValueError("missing bridge file accounting")
    data = {stage: [count, 0, 0] for stage, count in files.counts.items()}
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
