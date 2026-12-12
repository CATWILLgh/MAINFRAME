from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import importlib.util
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'mainframe-commit-checkpoint.py'
SPEC = importlib.util.spec_from_file_location('checkpoint', SOURCE)
HOOK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HOOK)


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mainframe-checkpoint-test-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.state = self.base / 'state'
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.repo / 'work.txt').write_text('work in progress\n')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout

    def observe(self, event, lines=0, scope='session'):
        return HOOK.observe(scope, str(self.repo), event, lines, state_root=self.state)

    def test_small_work_is_silent_until_edit_threshold_then_deduplicates(self):
        for i in range(HOOK.EDIT_THRESHOLD - 1):
            self.assertIsNone(self.observe(str(i)))
        self.assertIn('Conventional', self.observe('crossing'))
        self.assertIsNone(self.observe('crossing', HOOK.LINE_THRESHOLD))

    def test_unrelated_dirty_path_does_not_trigger_ignored_edit(self):
        (self.repo / ".gitignore").write_text("ignored.txt\n")
        ignored = self.repo / "ignored.txt"
        ignored.write_text("x\n" * 2500)
        def edit(path):
            return HOOK.observe("agent", str(self.repo), path.name, 2500, state_root=self.state, paths=[path])
        self.assertIsNone(edit(ignored))
        self.assertIsNone(HOOK.observe("agent", str(self.repo), "tiny", 1, state_root=self.state,
                                       paths=[self.repo / "work.txt"]))
        self.assertIn("Commit checkpoint", edit(self.repo / "work.txt"))

    def test_clean_last_path_preserves_earlier_accumulation(self):
        self.observe("owned", 1999)
        self.assertIsNone(HOOK.observe("session", str(self.repo), "net-zero", 1, state_root=self.state,
                                       paths=[self.repo / "missing.txt"]))
        self.assertIsNotNone(self.observe("more", 1))

    def test_slow_old_identity_cannot_replace_later_counter(self):
        with patch.object(HOOK, "_git_identity", return_value=(str(self.repo), "new")), patch.object(
                HOOK.time, "time", return_value=200):
            self.observe("new", 1999)
        with patch.object(HOOK, "_git_identity", return_value=(str(self.repo), "old")), patch.object(
                HOOK.time, "time", return_value=100):
            self.assertIsNone(self.observe("late", 1))
        with patch.object(HOOK, "_git_identity", return_value=(str(self.repo), "new")), patch.object(
                HOOK.time, "time", return_value=201):
            self.assertIsNotNone(self.observe("after", 1))

    def test_large_single_edit_reminds_even_before_first_commit(self):
        self.assertIn('Commit checkpoint', self.observe('large', HOOK.LINE_THRESHOLD))
        self.assertIsNone(self.observe('next', HOOK.LINE_THRESHOLD))

    def test_git_identity_uses_one_read_for_a_born_head_and_two_for_unborn(self):
        self.repo = self.repo.rename(self.repo.with_name('repo\npath '))
        nested = self.repo / 'nested'
        nested.mkdir()
        with patch.object(HOOK.subprocess, 'run', wraps=subprocess.run) as git:
            branch = self.git('symbolic-ref', 'HEAD').strip()
            git.reset_mock()
            self.assertEqual(HOOK._git_identity(str(nested)),
                             (str(self.repo.resolve()), 'unborn:' + branch))
            self.assertEqual(git.call_count, 2)

            self.git('commit', '--allow-empty', '-qm', 'chore: fixture baseline')
            head = self.git('rev-parse', 'HEAD').strip()
            git.reset_mock()
            self.assertEqual(HOOK._git_identity(str(nested)), (str(self.repo.resolve()), head))
            self.assertEqual(git.call_count, 1)

    def test_cooldown_requires_new_accumulation_not_just_elapsed_time(self):
        with patch.object(HOOK.time, 'time', return_value=1000):
            self.assertIsNotNone(self.observe('first', HOOK.LINE_THRESHOLD))
            self.assertIsNone(self.observe('during', 1))
        with patch.object(HOOK.time, 'time', return_value=1601):
            self.assertIsNone(self.observe('later', 1))
            self.assertIsNotNone(self.observe('more', HOOK.LINE_THRESHOLD))

    def test_new_head_resets_accumulation_and_real_commit_is_not_performed_by_hook(self):
        for i in range(HOOK.EDIT_THRESHOLD - 1): self.observe(str(i))
        self.git('commit', '--allow-empty', '-qm', 'chore: fixture checkpoint')
        head = self.git('rev-parse', 'HEAD')
        self.assertIsNone(self.observe('after-commit'))
        self.assertEqual(head, self.git('rev-parse', 'HEAD'))
        self.assertIn('work.txt', self.git('status', '--porcelain'))

    def test_clean_worktree_does_not_remind_even_after_large_edit_activity(self):
        self.git('add', 'work.txt')
        self.git('commit', '-qm', 'chore: fixture baseline')
        self.assertIsNone(self.observe('net-zero', HOOK.LINE_THRESHOLD))

    def test_scope_and_repository_are_isolated(self):
        self.assertIsNotNone(self.observe('large', HOOK.LINE_THRESHOLD))
        self.assertIsNotNone(self.observe('large', HOOK.LINE_THRESHOLD, scope='other'))
        other = self.base / 'other'; other.mkdir()
        subprocess.run(['git', '-C', str(other), 'init', '-q'], check=True)
        (other / 'work.txt').write_text('dirty\n')
        self.assertIsNotNone(HOOK.observe('session', str(other), 'large', HOOK.LINE_THRESHOLD, state_root=self.state))

    def test_dirty_crossing_survives_later_clean_path_without_blocking_its_status(self):
        from threading import Event
        dirty, clean, release = Event(), Event(), Event()
        def changes(root, paths=()):
            if paths == ["work.txt"]:
                dirty.set()
                clean.wait(3)
                return True
            if paths:
                clean.set()
                release.wait(3)
                return False
            return True

        def edit(path, lines):
            return HOOK.observe("scope", str(self.repo), path, lines, state_root=self.state, paths=[self.repo / path])
        with patch.object(HOOK, "_has_changes", side_effect=changes), ThreadPoolExecutor(2) as pool:
            first = pool.submit(edit, "work.txt", HOOK.LINE_THRESHOLD)
            try:
                self.assertTrue(dirty.wait(2))
                last = pool.submit(edit, "clean.txt", 1)
                self.assertTrue(clean.wait(2))
                self.assertEqual(first.result(2), HOOK.MESSAGE)
            finally:
                release.set()
            self.assertIsNone(last.result(2))

    def test_old_dirty_status_cannot_claim_new_work_after_clean_reset(self):
        from threading import Event
        first, later, release, finish = (Event() for _ in range(4))
        def changes(root, paths=()):
            if paths == ["first"]:
                first.set()
                release.wait(4)
                return True
            if paths == ["later"]:
                later.set()
                finish.wait(4)
                return True
            return False

        def edit(path, lines):
            return HOOK.observe("scope", str(self.repo), path, lines, state_root=self.state, paths=[self.repo / path])
        with patch.object(HOOK, "_has_changes", side_effect=changes), ThreadPoolExecutor(2) as pool:
            try:
                stale = pool.submit(edit, "first", 2000)
                self.assertTrue(first.wait(2))
                self.assertIsNone(edit("clean", 1))
                current = pool.submit(edit, "later", 2500)
                self.assertTrue(later.wait(2))
                release.set()
                self.assertIsNone(stale.result(2))
            finally:
                release.set()
                finish.set()
            self.assertEqual(current.result(2), HOOK.MESSAGE)

    def test_git_status_never_holds_writer_and_stale_result_cannot_reset_another_head(self):
        database = self.state / 'commit-checkpoint.sqlite3'
        def changes(root):
            with closing(sqlite3.connect(database, timeout=0)) as con, con:
                con.execute('BEGIN IMMEDIATE')
                con.execute("UPDATE counters SET head='new-head', edits=4")
            return True

        with patch.object(HOOK, '_has_changes', side_effect=changes):
            self.assertIsNone(self.observe('large', HOOK.LINE_THRESHOLD))
        with closing(sqlite3.connect(database)) as con:
            self.assertEqual(con.execute('SELECT head, edits FROM counters').fetchall(), [('new-head', 4)])

    def test_concurrent_duplicate_delivery_counts_once(self):
        self.observe('initialize')
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.observe('duplicate', HOOK.LINE_THRESHOLD), range(16)))
        self.assertEqual(sum(value is not None for value in results), 1)
        with closing(sqlite3.connect(self.state / 'commit-checkpoint.sqlite3')) as con:
            self.assertEqual(con.execute('SELECT count(*) FROM events').fetchone()[0], 2)

    def test_non_git_missing_identity_and_unsafe_storage_fail_silently(self):
        self.assertIsNone(HOOK.observe('', str(self.repo), 'event', state_root=self.state))
        self.assertIsNone(HOOK.observe('session', str(self.base), 'event', 10000, state_root=self.state))
        self.assertFalse(self.state.exists())
        self.state.mkdir(mode=0o755)
        self.assertIsNone(self.observe('event', 10000))
        self.assertFalse((self.state / 'commit-checkpoint.sqlite3').exists())

    def test_symlink_and_hardlinked_database_are_rejected(self):
        target = self.base / 'target'; target.write_text('preserve')
        self.state.mkdir(mode=0o700)
        db = self.state / 'commit-checkpoint.sqlite3'
        db.symlink_to(target)
        self.assertIsNone(self.observe('symlink', 10000))
        self.assertEqual(target.read_text(), 'preserve')
        db.unlink(); db.hardlink_to(target)
        self.assertIsNone(self.observe('hardlink', 10000))
        self.assertEqual(target.read_text(), 'preserve')

    def test_bounded_capacity_and_expiration(self):
        with patch.object(HOOK, 'MAX_EVENTS', 1), patch.object(HOOK.time, 'time', return_value=1000):
            self.assertIsNotNone(self.observe('one', HOOK.LINE_THRESHOLD))
            self.assertIsNone(self.observe('two', HOOK.LINE_THRESHOLD))
        with patch.object(HOOK.time, 'time', return_value=1000 + HOOK.TTL_SECONDS + 1):
            self.assertIsNotNone(self.observe('two', HOOK.LINE_THRESHOLD))

    def test_retained_state_has_no_source_paths_payloads_or_raw_native_identity(self):
        self.observe('native-sensitive-id', HOOK.LINE_THRESHOLD, scope='native-sensitive-scope')
        raw = (self.state / 'commit-checkpoint.sqlite3').read_bytes()
        for value in (str(self.repo), 'native-sensitive-id', 'native-sensitive-scope', 'unborn:'):
            self.assertNotIn(value.encode(), raw)

    def test_no_source_text_reads_or_git_mutations_are_needed(self):
        secret = self.repo / '.env'; secret.write_text('do not read')
        before = self.git('status', '--porcelain')
        self.assertIsNotNone(self.observe('editing', HOOK.LINE_THRESHOLD))
        self.assertEqual(before, self.git('status', '--porcelain'))
        self.assertFalse((self.repo / '.git/index').exists())


if __name__ == '__main__': unittest.main()
