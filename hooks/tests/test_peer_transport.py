"""Private, one-shot exchanges must fail back to the caller's own scan."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


peers = q._quality_module("scan_peers")


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.state = self.home / "profile"
        self.state.mkdir(mode=0o700)
        self.scope = q._ScanScope(self.state, self.home, False, False)

    def send(self, submit, text="hello", *, seconds=5):
        return peers.exchange(self.scope, time.monotonic() + seconds, sys.executable, ["test"], text, submit)

    def test_namespace_covers_effective_launcher_workspace_and_full_rule_profile(self):
        def key(workspace=self.home, rule="x", pre=True):
            return peers._identity(workspace, sys.executable, (pre, ["lint", {"id": 1, "pattern": rule}]))

        original = key()
        self.assertNotEqual(original, key(pre=False))
        self.assertNotEqual(original, key(rule="y"))
        self.assertNotEqual(original, key(workspace=self.home / "other"))
        with patch.dict(os.environ, PYTHONPATH="/different"):
            self.assertNotEqual(original, key())

    def test_launcher_replacement_during_exchange_invalidates_result(self):
        launcher = self.home / "shim"
        launcher.write_text("before")

        def replace(*args):
            launcher.write_text("different launcher")
            return b"[]"

        with patch.object(peers, "_exchange", side_effect=replace):
            result = peers.exchange(self.scope, time.monotonic() + 5, str(launcher), [], "test", None)
        self.assertIsNone(result)

    def test_missing_capacity_and_untrusted_state_skip_before_sharing(self):
        with patch.object(peers, "_exchange", side_effect=AssertionError):
            for text in ("", "x" * 8193, "й" * 4097):
                self.assertIsNone(self.send(None, text))
            self.assertIsNone(self.send(None, seconds=3))
            self.state.chmod(0o755)
            self.assertIsNone(self.send(None))
            self.state.chmod(0o700)
            (self.state / "scan-peers-v1").symlink_to(self.home)
            self.assertIsNone(self.send(None))

    def test_replacement_and_stale_fifo_cleanup_preserve_foreign_entries(self):
        with peers._directory(self.state) as folder:
            name = "a" * 64 + "." + "b" * 32 + "."
            old, foreign, link = [folder / (name + suffix) for suffix in ("in", "out", "ready")]
            os.mkfifo(old, 0o600)
            foreign.write_text("untouched")
            link.symlink_to(foreign)
            os.utime(old, (1, 1))
            self.assertIsNone(self.send(None))
            self.assertFalse(old.exists())
            self.assertEqual(foreign.read_text(), "untouched")
            self.assertTrue(link.is_symlink())
            for path in (foreign, link):
                with self.assertRaises(PermissionError):
                    peers._open(path, os.O_RDONLY)

    def test_broken_frames_cannot_supply_a_clean_answer(self):
        with ExitStack() as stack:
            read_fd, write_fd = os.pipe()
            stack.callback(os.close, read_fd)
            stack.callback(os.close, write_fd)
            for packet in (peers._stamp(b"a", b"[]")[:-1], peers._stamp(b"other", b"[]"),
                           b"[]", peers._stamp(b"a", b"")):
                os.write(write_fd, packet)
                self.assertIsNone(peers._receive(read_fd, b"a", time.monotonic() + 5))

    def test_slow_native_pass_keeps_its_budget_without_consuming_recovery_time(self):
        waited = []

        def delayed(readers, writers, errors, timeout):
            waited.append(timeout)
            return (readers if timeout >= 1.6 else [], [], [])

        with patch.object(peers.select, "select", side_effect=delayed), \
                patch.object(peers.os, "read", return_value=peers._stamp(b"a", b"[]")):
            self.assertEqual(peers._receive(12, b"a", time.monotonic() + 5), b"[]")
            self.assertIsNone(peers._receive(12, b"a", time.monotonic() + 4))
        self.assertLessEqual(waited[0], 5 - peers.RESERVE)
        self.assertLessEqual(waited[1], 4 - peers.RESERVE)
        self.assertEqual(waited[2:], [0])

    def test_reply_buffered_while_timeout_is_returning_avoids_a_second_scan(self):
        select = peers.select.select
        for data, resumed, expected in ((b"item", 3, b"[]"), (b"other", 3, None), (b"item", 5, None)):
            clock = [0]
            waits = []
            with self.subTest(data=data, resumed=resumed), ExitStack() as stack:
                reader, writer = os.pipe()
                stack.callback(os.close, reader)
                stack.callback(os.close, writer)

                def delayed(readers, writers, errors, timeout):
                    waits.append(timeout)
                    if timeout == 0:
                        return select(readers, writers, errors, 0)
                    clock[0] = resumed
                    os.write(writer, peers._stamp(data, b"[]"))
                    return [], [], []

                with patch.object(peers.select, "select", side_effect=delayed), \
                        patch.object(peers, "time", SimpleNamespace(monotonic=lambda: clock[0])):
                    self.assertEqual(peers._receive(reader, b"item", 5), expected)
                self.assertEqual(waits, [5 - peers.RESERVE] + ([0] if resumed < 5 else []))

    def test_descheduled_leader_leaves_younger_requests_available(self):
        # The candidate had time at publication but lost it before election.
        clock = [100.0]
        with peers._directory(self.state) as folder, ExitStack() as stack:
            key = "a" * 64
            prefix = key + "." + "b" * 32
            ready = folder / (prefix + ".ready")
            peers._pipe(stack, folder / (prefix + ".out"))
            peers._pipe(stack, ready)
            writer = peers._open(ready, os.O_WRONLY)
            stack.callback(os.close, writer)
            os.write(writer, b"younger")

            def deschedule(_):
                clock[0] += 2

            with patch.object(peers, "time", SimpleNamespace(
                    monotonic=lambda: clock[0], sleep=deschedule, time=time.time)):
                result = peers._exchange(folder, key, "old", b"old", 105, self.fail)
            self.assertIsNone(result)
            self.assertTrue(ready.exists())
            submitted = []

            def submit(items):
                submitted.extend(items)
                return [b"[]" for _ in items]

            self.assertEqual(peers._exchange(folder, key, "new", b"new", time.monotonic() + 5, submit), b"[]")
            self.assertEqual(submitted, ["new", "younger"])

    def test_late_follower_consumes_only_ready_valid_output_without_waiting(self):
        with ExitStack() as stack:
            reader, writer = os.pipe()
            stack.callback(os.close, reader)
            stack.callback(os.close, writer)
            remaining = time.monotonic() + 1
            with patch.object(peers.select, "select", wraps=peers.select.select) as poll:
                self.assertIsNone(peers._receive(reader, b"target", remaining))
                os.write(writer, peers._stamp(b"other", b"[]"))
                self.assertIsNone(peers._receive(reader, b"target", remaining))
                os.write(writer, peers._stamp(b"target", b"[]"))
                self.assertEqual(peers._receive(reader, b"target", remaining), b"[]")
                self.assertTrue(all(call.args[-1] == 0 for call in poll.call_args_list))
                os.write(writer, peers._stamp(b"target", b"[]"))
                self.assertIsNone(peers._receive(reader, b"target", time.monotonic() - 1))

    def test_leader_process_exit_returns_no_result_and_removes_pipes(self):
        def take_and_exit(ready, key, stack, targets, cutoff):
            # Leave the response writer open until the simulated crash.
            script = """
import os, sys
out = os.open(sys.argv[1], os.O_WRONLY | os.O_NONBLOCK)
os.unlink(sys.argv[2])
os._exit(17)
"""
            self.assertTrue(all(stat.S_ISFIFO(p.lstat().st_mode) for p in ready.parent.iterdir()))
            child = subprocess.run([sys.executable, "-I", "-B", "-c", script,
                                    ready.with_suffix(".out"), ready], timeout=3, check=False)
            self.assertEqual(child.returncode, 17)
            return None

        with patch.object(peers, "_claim", side_effect=take_and_exit):
            self.assertIsNone(self.send(None))
        self.assertFalse(list(self.state.iterdir()))

    def test_equal_snapshots_share_targets_with_bounded_fanout(self):
        for inputs, sizes in ((["ё"] * 16, [16]), (["é", "e", "é"] * 6, [2, 16]), ([str(i) for i in range(16)], [8, 8])):
            original = peers._claim
            barrier = threading.Barrier(len(inputs), timeout=5)
            groups, targets = [], []

            def collect(*args):
                barrier.wait()
                result = original(*args)
                if result is not None:
                    groups.append(1 + len(result))
                return result

            def submit(items):
                targets.append(items)
                return [("reply" + value).encode() for value in items]

            with patch.object(peers, "_claim", side_effect=collect), ThreadPoolExecutor(len(inputs)) as pool:
                replies = list(pool.map(lambda value: self.send(submit, value, seconds=9), inputs))
            self.assertEqual(replies, [("reply" + value).encode() for value in inputs])
            self.assertEqual(sorted(groups), sizes)
            self.assertEqual(len(targets), len(sizes))
            for items in targets:
                self.assertEqual(len(items), len(set(items)))
                self.assertLessEqual(len(items), 8)
            self.assertFalse(list(self.state.iterdir()))

    def test_failure_after_collection_wakes_every_waiter_and_cleans_up(self):
        original = peers._claim
        barrier = threading.Barrier(3, timeout=3)
        seen = []

        def collect(*args):
            barrier.wait()
            return original(*args)

        def fail(inputs):
            seen.extend(inputs)
            raise RuntimeError("analyzer rejected the group")

        with patch.object(peers, "_claim", side_effect=collect), ThreadPoolExecutor(3) as pool:
            self.assertEqual(list(pool.map(lambda text: self.send(fail, text), ("a", "b", "c"))), [None] * 3)
        self.assertCountEqual(seen, ["a", "b", "c"])
        self.assertFalse(list(self.state.iterdir()))

    def test_busy_election_never_sleeps_past_shared_cutoff(self):
        clock = [0.0]
        def sleep(delay):
            clock[0] += delay
        with peers._directory(self.state) as folder, ExitStack() as stack:
            ready = folder / "mine.ready"
            peers._pipe(stack, ready)
            peers._pipe(stack, ready.with_suffix(".out"))
            writer = peers._open(ready, os.O_WRONLY)
            stack.callback(os.close, writer)
            os.write(writer, b"mine")
            open_pipe = peers._open

            def withdraw(path, flags):
                fd = open_pipe(path, flags)
                if path.suffix == ".out":
                    # The leader has opened both pipes but has not taken ownership.
                    with self.assertRaises(BlockingIOError):
                        peers._claim(ready, "key", stack, {}, 0.003)
                return fd

            with patch.object(peers.fcntl, "flock", side_effect=BlockingIOError), \
                    patch.object(peers, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)), \
                    patch.object(peers, "_open", side_effect=withdraw):
                with self.assertRaises(FileNotFoundError):
                    peers._take(ready, stack)
            self.assertFalse(ready.exists(), "a late leader could take the withdrawn request")
            self.assertLessEqual(clock[0], 0.003)

    def test_taken_while_contending_at_cutoff_receives_ready_reply(self):
        clock = [0.0]
        with peers._directory(self.state) as folder:
            def concurrent_take(*args):
                ready, = folder.glob("*.ready")
                with ready.with_suffix(".out").open("wb") as writer:
                    ready.unlink()
                    writer.write(peers._stamp(b"item", b"[]"))
                clock[0] = 2.2
                raise BlockingIOError

            with patch.object(peers.fcntl, "flock", side_effect=concurrent_take), \
                    patch.object(peers, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda _: None)):
                result = peers._exchange(folder, "a" * 64, "item", b"item", 5, self.fail)
            self.assertEqual(result, b"[]")
