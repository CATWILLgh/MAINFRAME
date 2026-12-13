"""Diagnostic-only profiling of isolated Desktop callbacks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from probes import quality_profile as profile


class ProfileTests(unittest.TestCase):
    def test_child_cost_and_entry_wait_with_unmodified_input(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            script = folder / "bridge.py"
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
def main():
    _begin_write()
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
            args = ["/bin/sh", "-c", '"$2" -B "$1/bridge.py" "$3"', "hook", home, sys.executable, "token"]
            cmd = profile.observe(args, folder, 1)
            self.assertEqual(subprocess.check_output(cmd, input=b"payload", timeout=5), b"token payload\n")
            self.assertEqual(args[2], '"$2" -B "$1/bridge.py" "$3"')
            data = profile.read(folder, 1)
            self.assertGreaterEqual(data["sqlite.begin"][1], 9)
            self.assertEqual(data["other"][0], 3)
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
