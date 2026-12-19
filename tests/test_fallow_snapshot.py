"""Exercise the pinned audit's Git protocol against disposable repositories."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from installer import runtime, runtime_checks
from installer.core import digest


@unittest.skipUnless(os.access("/usr/bin/openssl", os.X_OK), "requires system openssl")
class FallowSnapshotTests(unittest.TestCase):
    def setUp(self):
        outer = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = outer / "project"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "FALLOW_", "MAINFRAME_"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "--template=", "-q")
        (self.root / ".gitattributes").write_text("lib.ts export-ignore\n")
        (self.root / "lib.ts").write_text("original\n")
        (self.root / "sub").mkdir()
        (self.root / "sub/index.ts").write_text("tracked\n")
        self.git("add", ".")
        self.git("-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        (self.root / "lib.ts").write_text("staged\n")
        self.git("add", "lib.ts")
        (self.root / "lib.ts").write_text("dirty\n")
        self.tmp = outer / "private 'audit"
        self.tmp.mkdir()
        self.launcher = outer / "fallow"
        package = outer / "node_modules/fallow"
        entry = package / "bin/fallow"
        runner = package / "scripts/run-binary.js"
        binary = package / "node_modules/@fallow-cli/darwin-arm64/fallow"
        for path in (entry, runner, binary):
            path.parent.mkdir(parents=True)
            path.write_text("#!/bin/sh\nexit 9\n")
            path.chmod(0o755)
        self.entry, self.runner, self.binary = entry, runner, binary
        self.prepare("""#!/bin/sh
set -eu
dest="$TMPDIR/fallow-audit-base-$$-123"
git worktree list --porcelain
git worktree add --detach --quiet "$dest" HEAD
cat "$dest/lib.ts" "$dest/sub/index.ts"
git worktree remove --force "$dest"
""")
        (self.tmp / "git").symlink_to(self.launcher)

    def prepare(self, script):
        entry, runner, binary = self.entry, self.runner, self.binary
        binary.write_text(script)
        with (patch.dict(os.environ, self.env, clear=True),
              patch.object(runtime, "_release_platform", return_value=("darwin", "arm64")),
              patch("installer.fallow_runtime.ENTRY", digest(entry.read_bytes())),
              patch("installer.fallow_runtime.RUNNER", digest(runner.read_bytes())),
              patch.dict("installer.fallow_runtime.RELEASE", {"darwin-arm64": digest(binary.read_bytes())})):
            self.launcher.write_bytes(runtime._analyzer_shim("fallow", entry, "2.92.1"))
        self.launcher.chmod(0o755)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True, timeout=5,
                              capture_output=True).stdout

    def test_pinned_launcher_reads_head_without_registering_worktrees(self):
        self.env.update(MAINFRAME_FALLOW_SNAPSHOT=str(self.tmp), GIT_TRACE=str(self.tmp / "trace"))
        index = self.root / ".git/index"
        original = index.read_bytes()
        result = subprocess.run([self.launcher, "audit", "--base", "HEAD", "--gate", "new-only",
                                 "--root", self.root / "sub", "--diff-stdin", "--format", "json",
                                 "--quiet", "--no-cache"], env=self.env, cwd=self.root / "sub",
                                capture_output=True, timeout=5, check=True)
        self.assertNotIn("git worktree", (self.tmp / "trace").read_text())
        self.assertEqual(result.stdout, b"original\ntracked\n")
        self.assertEqual(index.read_bytes(), original)
        self.assertEqual((self.root / "lib.ts").read_text(), "dirty\n")
        self.assertFalse((self.root / ".git/worktrees").exists())

    def private_git(self):
        self.env.update(MAINFRAME_FALLOW_SNAPSHOT=str(self.tmp), TMPDIR=str(self.tmp),
                        MAINFRAME_FALLOW_ROOT=str(self.root), PATH=str(self.tmp) + ":" + self.env["PATH"])

    def test_single_git_checkout_preserves_filter_cwd_and_live_index(self):
        self.git("config", "filter.where.smudge", "pwd && cat")
        (self.root / ".gitattributes").write_text("lib.ts filter=where\n")
        self.git("add", ".gitattributes")
        self.git("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "filter", "--only", ".gitattributes")
        linked = self.tmp.parent / "linked"
        self.git("worktree", "add", "--detach", "--quiet", str(linked), "HEAD")
        self.private_git()
        for i, (cwd, overrides) in enumerate((
            (self.root, {}), (linked, {}),
            (self.root / "sub", {"GIT_DIR": "../.git", "GIT_WORK_TREE": ".."}),
        )):
            with self.subTest(cwd=cwd):
                scratch = self.tmp / f"scratch{i}"
                scratch.mkdir()
                (scratch / "git").symlink_to(self.launcher)
                trace = scratch / "trace"
                env = dict(self.env, **overrides, MAINFRAME_FALLOW_SNAPSHOT=str(scratch),
                           TMPDIR=str(scratch), GIT_TRACE=str(trace))
                dest = scratch / f"fallow-audit-base-23-{i}"
                index = cwd / self.git("-C", str(cwd), "rev-parse", "--git-path", "index").decode().rstrip("\n")
                before = index.read_bytes()
                subprocess.run([scratch / "git", "worktree", "add", "--detach", "--quiet", dest, "HEAD"],
                               env=env, cwd=cwd, timeout=5, capture_output=True, check=True)
                self.assertEqual((dest / "lib.ts").read_text(), f"{dest}\noriginal\n")
                self.assertEqual(index.read_bytes(), before)
                self.assertEqual(trace.read_text().count("built-in: git "), 1)

    def test_checkout_filter_cannot_redirect_the_snapshot_marker(self):
        self.git("config", "filter.move.smudge",
                 'mv "$PWD" "$PWD.old" && ln -s "$TMPDIR/other" "$PWD" && cat')
        (self.root / ".gitattributes").write_text("lib.ts filter=move\n")
        self.git("add", ".gitattributes")
        self.git("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "filter", "--only", ".gitattributes")
        self.private_git()
        other = self.tmp / "other"
        other.mkdir()
        dest = self.tmp / "fallow-audit-base-23-456"
        result = subprocess.run(["git", "worktree", "add", "--detach", "--quiet", dest, "HEAD"],
                                env=self.env, cwd=self.root, timeout=5, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(dest.is_symlink())
        self.assertFalse((other / ".git").exists())

    def test_discovery_reuses_only_one_process_and_preserves_bytes(self):
        for i in range(32):
            (self.root / f"word  {i}-ё.ts").touch()
        (self.root / "escape\nline.ts").touch()
        (self.root / "back\\slash.ts").touch()
        self.private_git()
        trace = self.tmp / "trace"
        self.env["GIT_TRACE"] = str(trace)
        for args in (["rev-parse", "--show-toplevel"], ["diff", "--name-only", "HEAD"],
                     ["ls-files", "--full-name", "--others", "--exclude-standard"]):
            expected = subprocess.check_output(["git", *args], cwd=self.root, timeout=5,
                                               env={**self.env, "PATH": self.env["PATH"].split(":", 1)[1]})
            trace.write_bytes(b"")
            self.assertEqual(self.git(*args), expected)
            self.assertEqual(self.git(*args), expected)
            self.assertEqual(trace.read_bytes().count(b"built-in: git "), 1)
        (self.root / "later.ts").touch()
        self.assertNotIn(b"later.ts", self.git(*args))
        fresh = subprocess.check_output(["/bin/sh", "-c", 'git "$@"; exit $?', "query", *args],
                                        cwd=self.root, env=self.env, timeout=5)
        self.assertIn(b"later.ts", fresh)

    def test_reject_other_worktree_actions(self):
        self.private_git()
        for args in (["worktree", "prune"], ["worktree", "list", "--porcelain", "extra"],
                     ["worktree", "add", "--detach", "--quiet", str(self.tmp / "outside"), "HEAD"],
                     ["worktree", "remove", "--force", str(self.tmp / "fallow-audit-base-2-3"), "extra"]):
            with self.assertRaises(subprocess.CalledProcessError):
                self.git(*args)
        self.assertFalse((self.tmp / "outside").exists())

    def test_failed_path_discovery_is_not_replayed_as_clean(self):
        self.private_git()
        args = ["diff", "--name-only", "HEAD"]
        with patch.dict(self.env, GIT_DIR=str(self.tmp / "missing")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.git(*args)
        self.assertEqual(self.git(*args), b"lib.ts\n")

    def test_snapshot_respects_sparse_checkout(self):
        self.git("sparse-checkout", "set", "--no-cone", "/lib.ts")
        self.assertFalse((self.root / "sub/index.ts").exists())
        self.private_git()
        dest = self.tmp / "fallow-audit-base-23-456"
        self.git("worktree", "add", "--detach", "--quiet", str(dest), "HEAD")
        self.assertEqual((dest / "lib.ts").read_text(), "original\n")
        self.assertFalse((dest / "sub/index.ts").exists())

    def test_detector_isolates_overlapping_audits_and_cleans_up(self):
        detector = runtime_checks._load(Path(__file__).resolve().parents[1], "fallow-quality")
        self.prepare("""#!/bin/sh
set -eu
dest="$TMPDIR/fallow-audit-base-$$-123"
git worktree add --detach --quiet "$dest" HEAD
grep -q original "$dest/lib.ts"
git worktree remove --force "$dest"
echo '{"kind":"audit","complexity":{"findings":[{"path":"lib.ts","name":"read","introduced":true}]}}'
""")
        trace = self.tmp / "commands"
        self.env.update(GIT_TRACE=str(trace), PATH=str(self.launcher.parent) + ":" + self.env["PATH"])
        with patch.dict(os.environ, self.env, clear=True), ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: detector.analyze(self.root, ["lib.ts"], "diff"), range(8)))
        for result in results:
            self.assertIn("complexity: lib.ts", result.advisory or "")
        self.assertNotIn("git worktree", trace.read_text())
        self.assertEqual(trace.read_text().count("read-tree "), 8)
        self.assertFalse((self.root / ".git/worktrees").exists())

    def test_timeout_stops_descendants_before_removing_snapshot(self):
        detector = runtime_checks._load(Path(__file__).resolve().parents[1], "fallow-quality")
        ready = self.root.parent / "ready"
        late = self.root.parent / "late"
        self.launcher.write_text("""#!/bin/sh
echo "$MAINFRAME_FALLOW_SNAPSHOT" > "$READY"
(sleep 1.3; echo survived > "$LATE") &
wait
""")
        self.env.update(READY=str(ready), LATE=str(late),
                        PATH=str(self.launcher.parent) + os.pathsep + self.env["PATH"])
        with patch.dict(os.environ, self.env, clear=True):
            result = detector.analyze(self.root, ["lib.ts"], "diff", timeout_seconds=1)
        self.assertIsNotNone(result.unavailable)
        private = Path(ready.read_text().strip())
        self.assertTrue(private.is_absolute())
        self.assertFalse(private.exists())
        time.sleep(0.6)
        self.assertFalse(late.exists())
