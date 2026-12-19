"""Diagnostic-only profiling of isolated Desktop callbacks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from probes import quality_profile as profile


class ProfileTests(unittest.TestCase):
    def test_file_counters_exclude_unrelated_events_and_never_serialize_arguments(self):
        tracker = profile._FileCounts()
        for flags in (os.O_RDONLY, os.O_RDONLY | os.O_CREAT, os.O_WRONLY, os.O_RDWR | os.O_APPEND):
            tracker("open", ("private-path", None, flags))
        tracker("os.rename", ("private-path", "private-dest", -1, -1))
        tracker("os.remove", ("private-dest", -1))
        tracker("os.rmdir", ("private-dir", -1))
        tracker("subprocess.Popen", ("private-command", ["private-arg"], None, {"PRIVATE": "value"}))
        self.assertEqual(tracker.counts, {"fs.open": 4, "fs.write_intent": 3, "fs.rename": 1, "fs.unlink": 1})

    def test_disabled_auditing_cannot_report_zero_cost(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            script = folder / "bridge.py"
            script.write_text("def main(): pass\n")
            with patch.object(sys, "addaudithook"), patch.object(sys, "argv", [str(script)]), \
                    patch.object(subprocess, "Popen", subprocess.Popen), self.assertRaisesRegex(ValueError, "missing"):
                profile._record(folder / "trace")
            self.assertFalse((folder / "trace").exists())

    def test_existing_trace_exposes_only_balanced_successful_child_starts(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            for count in (1, 0, -1, True):
                (folder / "0").write_text(json.dumps({"started": count, "reaped": count, "python": [1, 2, 3]}))
                if type(count) is int and count >= 0:
                    data = profile.read(folder, 0)
                    self.assertEqual(data.get("child.started"), [count, 0, 0])
                    self.assertEqual(data.get("child.reaped"), [count, 0, 0])
                    self.assertEqual(data["python"], [1, 2, 3])
                else:
                    with self.assertRaises(ValueError):
                        profile.read(folder, 0)

    @staticmethod
    def write_bridge(script):
        script.write_text('''import subprocess, sys
from contextlib import contextmanager
@contextmanager
def _scan_slot():
    yield False
def _run_scanner(command, **options):
    if not options:
        raise TimeoutError
    return subprocess.run(command, **options)
def _begin_write():
    import time
    time.sleep(.01)
def _claim():
    _begin_write()
def _gate(report):
    return report["gate"]
def _dispatch_data(name):
    _claim()
def main():
    _dispatch_data("mainframe-code-quality")
    for gate in ("all", "all", "new-only", "private"):
        assert _gate({"gate": gate}) == gate
    import os
    lint = os.path.join(os.path.dirname(__file__), "oxlint")
    try:
        subprocess.run([lint, "source.ts"])
    except FileNotFoundError:
        pass
    os.symlink("/usr/bin/true", lint)
    subprocess.run([lint, "--config", "config.json", "source0.ts", "source1.ts"], check=True)
    subprocess.run([lint, "source.ts"], check=True)
    scratch = __file__ + ".private"
    with open(scratch, "x") as stream:
        stream.write("private")
    os.replace(scratch, scratch + ".moved")
    os.unlink(scratch + ".moved")
    try:
        subprocess.run([scratch])
    except FileNotFoundError:
        pass
    subprocess.run([sys.executable, "-c", "print('private')"], capture_output=True, check=True)
    import time
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    while proc.poll() is None:
        time.sleep(0.001)
    try:
        _run_scanner([sys.executable, "-c", "import time; time.sleep(8)"], timeout=.05)
    except subprocess.TimeoutExpired:
        pass
    with _scan_slot() as acquired:
        assert not acquired
    try:
        _run_scanner(["semgrep"])
    except TimeoutError:
        pass
    print(sys.argv[1], sys.stdin.read())
''')

    def test_child_cost_and_entry_wait_with_unmodified_input(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            self.write_bridge(folder / "bridge.py")
            args = ["/bin/sh", "-c", '"$2" -B "$1/bridge.py" "$3"', "hook", home, sys.executable, "token"]
            cmd = profile.observe(args, folder, 1)
            self.assertEqual(subprocess.check_output(cmd, input=b"payload", timeout=5), b"token payload\n")
            self.assertEqual(args[2], '"$2" -B "$1/bridge.py" "$3"')
            data = profile.read(folder, 1)
            self.assertGreaterEqual(data["sqlite.begin"][1], 9)
            self.assertNotIn("fifo.elect", data)
            self.assertEqual(data["channel.quality"][0], 1)
            self.assertEqual(data["bridge.load"][0], 1)
            for stage in ("gate.all", "gate.new-only", "oxlint.batch.targets.2", "oxlint.direct.targets.1"):
                self.assertEqual(data[stage][0], 1)
            self.assertEqual(data["oxlint"][0], 2)
            self.assertEqual(data["other"][0], 3)
            self.assertEqual(data["child.started"], [5, 0, 0])
            self.assertEqual(data["child.started"], data["child.reaped"])
            self.assertGreater(data["fs.open"][0], data["fs.write_intent"][0])
            self.assertGreaterEqual(data["fs.write_intent"][0], 1)
            self.assertEqual(data["fs.rename"], [1, 0, 0])
            self.assertEqual(data["fs.unlink"], [1, 0, 0])
            for stage in ("slot.denied", "other.timeout", "semgrep.expired"):
                self.assertEqual(data[stage][0], 1)
            self.assertGreater(data["other"][2], 0)
            self.assertNotIn("private", json.dumps(data))

    def test_child_classification_and_unreaped_work(self):
        for name in ("hooks", "web", "systems", "kotlin"):
            self.assertEqual(profile._command([f"/tmp/mainframe-{name}-abc"], {}), "rust")
        self.assertEqual(profile._command(["fallow", "--gate"], {"MAINFRAME_FALLOW_SCREEN": "1"}),
                         "fallow.screen_requested")
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            (folder / "1").write_text(json.dumps({"started": 2, "reaped": 1, "python": [1, 0, 0]}))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                profile.read(folder, 1)

    def test_missing_trace_and_unknown_launcher_are_errors(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            with self.assertRaises(ValueError):
                profile.observe(["sh", "-c", "true"], folder, 1)
            with self.assertRaises(ValueError):
                profile.read(folder, 1)
