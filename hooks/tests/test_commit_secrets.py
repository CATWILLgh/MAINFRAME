from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "mainframe-commit-secrets.py"
SPEC = importlib.util.spec_from_file_location("commit_secrets", SOURCE)
assert SPEC is not None and SPEC.loader is not None
DETECTOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = DETECTOR
SPEC.loader.exec_module(DETECTOR)

ALNUM = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _token() -> str:
    return "ghp_" + (ALNUM * 2)[:36]


class CommitSecretsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="mainframe-commit-secrets-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "base.txt")
        self.git("commit", "-qm", "base")

    def git(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=10,
        )

    def check(self, command: str, cwd: Path | None = None):
        return DETECTOR.check_command(command, str(cwd or self.root))

    def test_clean_and_non_commit_commands_are_silent(self) -> None:
        (self.root / "clean.txt").write_text("clean\n", encoding="utf-8")
        self.git("add", "clean.txt")
        for command in (
            "git status --short",
            "echo git commit -m example",
            "git commit --dry-run",
            "git commit -m clean",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.check(command), DETECTOR.CheckResult())

    def test_context_free_binding_checks_only_independent_commit_metadata(self) -> None:
        token = _token()
        inline = DETECTOR.check_context_free_metadata(f"git commit -m {token}")
        self.assertIn("github_pat in message", inline.block_reason or "")
        self.assertNotIn(token, inline.block_reason or "")

        absolute = self.root / "message.txt"
        absolute.write_text(token, encoding="utf-8")
        file_result = DETECTOR.check_context_free_metadata(
            f"git commit -F {absolute}"
        )
        self.assertIn("github_pat in commit-message-file", file_result.block_reason or "")
        link = self.root / "message-link"
        link.symlink_to(absolute)
        self.assertIn(
            "github_pat in commit-message-file",
            DETECTOR.check_context_free_metadata(f"git commit -F {link}").block_reason or "",
        )

        relative = self.root / "relative.txt"
        relative.write_text(token, encoding="utf-8")
        self.assertEqual(
            DETECTOR.check_context_free_metadata("git commit -F relative.txt"),
            DETECTOR.CheckResult(),
        )
        self.assertEqual(
            DETECTOR.check_context_free_metadata("git commit -m '$TOKEN'"),
            DETECTOR.CheckResult(),
        )

    def test_fifo_reads_are_bounded_and_never_block_the_commit(self) -> None:
        fifo = self.root / "pipe"
        os.mkfifo(fifo)
        script = """import importlib.util, sys
spec = importlib.util.spec_from_file_location('commit_secrets', sys.argv[1])
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
root, fifo = sys.argv[2:]
assert module.check_command('git commit -F pipe', root).block_reason is None
assert module.check_context_free_metadata('git commit -F ' + fifo).block_reason is None
try:
    module._working_tree_bytes(root, 'pipe')
except module.InspectionUnavailable:
    pass
else:
    raise AssertionError('FIFO must be unavailable')
from pathlib import Path
path = Path(fifo)
path.unlink()
path.write_text('regular')
real_open = module.os.open
def swap_then_open(name, flags, *args):
    path.unlink()
    module.os.mkfifo(path)
    return real_open(name, flags, *args)
module.os.open = swap_then_open
assert module.check_context_free_metadata('git commit -F ' + fifo).block_reason is None
"""
        subprocess.run([sys.executable, "-c", script, str(SOURCE), str(self.root), str(fifo)],
                       check=True, timeout=3)

    def test_commit_comments_newlines_and_script_arguments(self):
        (self.root / "fixture").write_text(_token())
        self.git("add", "fixture")
        for command in ("# git commit -m ignored", "pwd # ; git commit -m ignored", "false && git commit -m x",
                        "false && git commit -m 'text; more'; echo ok", "true || git commit -m x",
                        "bash script.sh git commit", "bash script.sh -c 'git commit -m ignored'"):
            with self.subTest(command=command):
                self.assertEqual(self.check(command), DETECTOR.CheckResult())
        for command in ("printf ready\ngit commit -m ok", "pwd # 'comment\ngit commit -m ok",
                        "git commit -m ok > log", "git commit -m ok 2>/dev/null",
                        "git commit -m ok > log 2>&1", r"echo ready\&" + "\ngit commit -m ok",
                        "git commit -m ok # --dry-run", "git commit -m 'line\n# quoted'",
                        "false && echo nope; git commit -m ok", "bash -o pipefail -lc 'git commit -m ok'"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.check(command).block_reason)

    def test_commit_at_a_shell_boundary_still_inspects_the_index(self):
        (self.root / "fixture").write_text(_token())
        self.git("add", "fixture")
        for command in ("git commit>log", "git commit; pwd", "git commit&&echo done",
                        "bash -lc 'git commit'", "</dev/null git commit -m ok",
                        "git commit -m ok < '-h'", "cat <<'SCRIPT' | sh\ngit commit -m ok\nSCRIPT"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.check(command).block_reason)
        for command in ("sh <<'EOF' </dev/null\ngit commit -m ignored\nEOF",
                        "cat <<'EOF' | sh </dev/null\ngit commit -m ignored\nEOF",
                        "echo ready; false && git commit -m ignored",
                        "cat <<'EXAMPLE' | wc -l\ngit commit -m ignored\nEXAMPLE"):
            self.assertEqual(self.check(command), DETECTOR.CheckResult())

    def test_help_and_unrelated_oversized_input_need_no_commit_inspection(self):
        (self.root / "fixture").write_text(_token())
        self.git("add", "fixture")
        for command in ("git commit -h", "git commit --help", "printf " + "x" * 100001,
                        "env -i true; printf '%s' 'git commit example '"):
            with self.subTest(command=command[:25]):
                self.assertEqual(self.check(command), DETECTOR.CheckResult())
        self.assertIsNone(DETECTOR.check_context_free_metadata("git commit -h -m " + _token()).block_reason)
        self.assertIsNotNone(self.check("git commit -m -h").block_reason)
        self.assertIsNotNone(self.check("git commit -m " + _token() + " -- -h").block_reason)

    def test_staged_secret_blocks_without_exposing_value(self) -> None:
        token = _token()
        (self.root / ".env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".env")
        result = self.check("git commit -m secret")
        self.assertIsNotNone(result.block_reason)
        self.assertIsNone(result.advisory)
        self.assertIn("github_pat in .env:1", result.block_reason or "")
        self.assertNotIn(token, result.block_reason or "")

    def test_recorded_commit_is_reported_without_claiming_a_block(self) -> None:
        token = _token()
        (self.root / ".env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".env")
        self.git("commit", "-qm", "recorded")
        result = DETECTOR.check_recorded_command("git commit -m recorded", str(self.root))
        self.assertIsNone(result.block_reason)
        self.assertIn("newly recorded", result.advisory or "")
        self.assertIn("github_pat in .env:1", result.advisory or "")
        self.assertNotIn(token, result.advisory or "")

    def test_failed_late_commit_attempt_does_not_attribute_an_old_head(self) -> None:
        (self.root / ".env").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", ".env")
        self.git("commit", "-qm", "old")
        result = DETECTOR.check_recorded_command(
            "git commit -m failed", str(self.root), started_at=10**12
        )
        self.assertEqual(result, DETECTOR.CheckResult())

    def test_initial_commit_is_checked(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="mainframe-initial-commit-"))
        self.addCleanup(shutil.rmtree, root)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        (root / ".env").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        subprocess.run(["git", "add", ".env"], cwd=root, check=True)
        result = DETECTOR.check_command("git commit -m initial", str(root))
        self.assertIsNotNone(result.block_reason)

    def test_unusual_repository_relative_path_is_reported_safely(self) -> None:
        target = self.root / "space name.env"
        target.write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", target.name)
        result = self.check("git commit -m path")
        self.assertIn("github_pat in space name.env:1", result.block_reason or "")

    def test_secret_shaped_filename_is_redacted_from_output(self) -> None:
        token = _token()
        target = self.root / f"{token}.env"
        target.write_text(f"TOKEN={_token()}z\n", encoding="utf-8")
        self.git("add", target.name)
        result = self.check("git commit -m path")
        self.assertIsNotNone(result.block_reason)
        self.assertNotIn(token, result.block_reason or "")
        self.assertIn("<redacted>.env", result.block_reason or "")

    def test_partial_staging_uses_the_index_not_dirty_worktree(self) -> None:
        target = self.root / "partial.txt"
        target.write_text("clean\n", encoding="utf-8")
        self.git("add", "partial.txt")
        target.write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.assertEqual(self.check("git commit -m partial"), DETECTOR.CheckResult())

    def test_commit_all_and_named_path_use_worktree_content(self) -> None:
        for command in ("git commit -am update", "git commit base.txt -m update"):
            with self.subTest(command=command):
                (self.root / "base.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
                result = self.check(command)
                self.assertIsNotNone(result.block_reason)
                (self.root / "base.txt").write_text("base\n", encoding="utf-8")

    def test_attached_message_does_not_change_partial_staging_scope(self) -> None:
        target = self.root / "base.txt"
        target.write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", "base.txt")
        target.write_text("base\n", encoding="utf-8")
        for command in ("git commit -mupdate", "git commit -qmupdate"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.check(command).block_reason)
        self.git("commit", "-qmupdate")
        self.assertIn(_token().encode(), self.git("show", "HEAD:base.txt").stdout)

    def test_attached_metadata_and_clustered_flags_preserve_option_boundaries(self) -> None:
        message = self.root / "message.txt"
        message.write_text(f"release {_token()}\n", encoding="utf-8")
        self.assertIn(
            "commit-message-file", self.check("git commit -Fmessage.txt").block_reason or ""
        )
        (self.root / "base.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.assertIsNotNone(self.check("git commit -qamupdate").block_reason)
        self.assertIsNotNone(self.check("git commit -mupdate -a").block_reason)

    def test_commit_all_matches_git_for_staged_new_file_changed_after_add(self) -> None:
        token = _token()
        target = self.root / "new.env"
        target.write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", "new.env")
        target.write_text("clean\n", encoding="utf-8")
        result = self.check("git commit -am update")
        self.git("commit", "-qam", "update")
        committed = self.git("show", "HEAD:new.env").stdout
        self.assertEqual(token.encode() in committed, result.block_reason is not None)

    def test_include_checks_index_and_named_worktree_paths(self) -> None:
        (self.root / "staged.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", "staged.txt")
        (self.root / "base.txt").write_text("changed\n", encoding="utf-8")
        result = self.check("git commit --include base.txt -m update")
        self.assertIsNotNone(result.block_reason)

    def test_include_replaces_staged_copy_when_worktree_matches_head(self) -> None:
        nested = self.root / "package"
        nested.mkdir()
        selected = nested / "service.txt"
        selected.write_text("original\n", encoding="utf-8")
        self.git("add", "package/service.txt")
        self.git("commit", "-qm", "base package")
        selected.write_text(_token() + "\n", encoding="utf-8")
        (self.root / "base.txt").write_text("ordinary staged update\n", encoding="utf-8")
        self.git("add", "base.txt", "package/service.txt")
        selected.write_text("original\n", encoding="utf-8")
        result = self.check("git commit --include -m update -- service.txt", nested)
        self.git("-C", "package", "commit", "--include", "-qm", "update", "--", "service.txt")
        self.assertEqual(self.git("show", "HEAD:package/service.txt").stdout, b"original\n")
        self.assertEqual(result, DETECTOR.CheckResult())

    def test_only_ignores_unrelated_staged_secret(self) -> None:
        (self.root / "staged.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", "staged.txt")
        (self.root / "base.txt").write_text("changed\n", encoding="utf-8")
        result = self.check("git commit --only base.txt -m update")
        self.assertEqual(result, DETECTOR.CheckResult())

    def test_nested_commit_selects_paths_from_the_invocation_directory(self) -> None:
        nested = self.root / "nested"
        nested.mkdir()
        for path in (self.root / "report.txt", nested / "report.txt"):
            path.write_text("ordinary content\n", encoding="utf-8")
        self.git("add", "report.txt", "nested/report.txt")
        self.git("commit", "-qm", "add ordinary fixtures")
        (self.root / "report.txt").write_text(_token() + "\n", encoding="utf-8")
        (nested / "report.txt").write_text("ordinary change\n", encoding="utf-8")
        self.git("config", "diff.relative", "true")

        for flag in ("--only", "--include"):
            with self.subTest(flag=flag):
                self.assertEqual(self.check(f"git commit -m update {flag} -- report.txt", nested),
                                 DETECTOR.CheckResult())
        for selection in ("--only -- ../report.txt", "--all"):
            with self.subTest(selection=selection):
                result = self.check(f"git commit -m update {selection}", nested)
                self.assertIn("in report.txt:1", result.block_reason or "")

        (nested / "report.txt").write_text(_token() + "\n", encoding="utf-8")
        self.git("add", "report.txt")
        result = self.check("git commit -m update --include -- report.txt", nested)
        self.assertIn("in nested/report.txt:1", result.block_reason or "")
        self.assertIn("in report.txt:1", result.block_reason or "")

    def test_literal_metadata_is_checked(self) -> None:
        token = _token()
        result = self.check(f"git commit -m token-{token}")
        self.assertIn("github_pat in message", result.block_reason or "")
        self.assertNotIn(token, result.block_reason or "")

        message = self.root / "message.txt"
        message.write_text(f"release {token}\n", encoding="utf-8")
        result = self.check("git commit -F message.txt")
        self.assertIn("github_pat in commit-message-file", result.block_reason or "")

    def test_multiline_commit_message_preserves_staged_content_inspection(self) -> None:
        token = _token()
        (self.root / ".env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".env")

        result = self.check(
            'git status --short | head; git commit -m "feat: release\n\n'
            'Explain the change across physical shell lines." | tail -3'
        )

        self.assertIsNotNone(result.block_reason)
        self.assertIsNone(result.advisory)
        self.assertIn("github_pat in .env:1", result.block_reason or "")
        self.assertNotIn(token, result.block_reason or "")

    def test_stdin_message_preserves_staged_content_inspection(self) -> None:
        token = _token()
        (self.root / "staged.env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", "staged.env")
        for command in (
            "git commit -q -F -",
            "git commit -qF-",
            "git commit --file=-",
            "printf 'fixture message' | git commit --file -",
        ):
            with self.subTest(command=command):
                result = self.check(command)
                self.assertIn("github_pat in staged.env:1", result.block_reason or "")
                self.assertIsNone(result.advisory)
                self.assertNotIn(token, result.block_reason or "")

    def test_final_file_option_selects_the_effective_message_source(self) -> None:
        message = self.root / "second.txt"
        message.write_text("selected message\n", encoding="utf-8")
        self.assertEqual(self.check("git commit --allow-empty -F missing.txt -F second.txt"),
                         DETECTOR.CheckResult())
        self.git("commit", "--allow-empty", "-F", "missing.txt", "-F", "second.txt")
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout, b"selected message\n")
        result = self.check("git commit --allow-empty -F missing.txt -F -")
        self.assertIn("stdin_commit_metadata", result.advisory or "")

    def test_stdin_message_preserves_worktree_selection(self) -> None:
        (self.root / "base.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        for command in (
            "git commit -aF-",
            "git commit --file - --only -- base.txt",
            "git commit --include base.txt --file=-",
        ):
            with self.subTest(command=command):
                self.assertIn("github_pat in base.txt:1", self.check(command).block_reason or "")

    def test_stdin_message_preserves_independent_metadata_inspection(self) -> None:
        token = _token()
        command = f"git commit --file=- --trailer='Review: {token}'"
        for check in (self.check, DETECTOR.check_context_free_metadata):
            with self.subTest(check=check.__name__):
                result = check(command)
                self.assertIn("github_pat in trailer", result.block_reason or "")
                self.assertIsNone(result.advisory)
                self.assertNotIn(token, result.block_reason or "")

    def test_stdin_message_warns_only_where_precommit_coverage_is_incomplete(self) -> None:
        (self.root / "base.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        result = self.check("printf 'fixture message' | git commit --file=-")
        self.assertIsNone(result.block_reason)
        self.assertIn("stdin_commit_metadata", result.advisory or "")
        self.assertIn("commit message", result.advisory or "")
        self.assertEqual(self.check("git commit --dry-run --file=-"), DETECTOR.CheckResult())
        self.assertEqual(
            DETECTOR.check_context_free_metadata("git commit --file=-"), DETECTOR.CheckResult()
        )

    def test_unreadable_message_file_advises_preparing_commit_separately(self) -> None:
        staged_path = self.root / "staged.txt"
        message_path = self.root / "pending-message.txt"
        marker = b"staged fixture marker\n"
        staged_path.write_bytes(marker)
        self.git("add", "staged.txt")
        staged_path.write_bytes(b"ready staged content\n")
        standalone = "git commit -F pending-message.txt"
        combined = (
            "git add staged.txt && cat >pending-message.txt <<'MESSAGE'\n"
            "ordinary fixture message\nMESSAGE\n" + standalone
        )

        def scan_fixture_marker(_old: bytes, new: bytes) -> list[DETECTOR.SecretOccurrence]:
            if new == marker:
                return [DETECTOR.SecretOccurrence("fixture marker", marker, 1)]
            return []

        with mock.patch.object(DETECTOR, "_introduced", side_effect=scan_fixture_marker):
            pending = self.check(combined)
            self.assertIsNone(pending.block_reason)
            advice = pending.advisory or ""
            self.assertIn("metadata_file_read_failed", advice)
            self.assertIn("Make the commit message file readable", advice)
            self.assertIn("any staging the chosen commit requires", advice)
            self.assertIn("invoke the commit separately", advice)
            path_only = self.check("git commit --only -F pending-message.txt -- staged.txt")
            self.assertIsNone(path_only.block_reason)
            self.assertEqual(path_only.advisory, advice)
            self.assertNotIn(message_path.name, advice)
            self.assertNotIn("ordinary fixture message", advice)
            self.assertNotIn(marker.decode().strip(), advice)
            self.assertFalse(message_path.exists())
            self.assertEqual(self.git("show", ":staged.txt").stdout, marker)

            self.git("add", "staged.txt")
            message_path.write_text("ordinary fixture message\n", encoding="utf-8")
            self.assertEqual(self.check(standalone), DETECTOR.CheckResult())

            staged_path.write_bytes(marker)
            self.git("add", "staged.txt")
            finding = self.check(standalone)
            self.assertIn("fixture marker in staged.txt:1", finding.block_reason or "")
            self.assertIsNone(finding.advisory)

    def test_existing_secret_and_unchanged_rename_do_not_create_a_new_finding(self) -> None:
        token = _token()
        source = self.root / "tracked.env"
        source.write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", "tracked.env")
        self.git("commit", "-qm", "fixture")
        self.git("mv", "tracked.env", "renamed.env")
        self.assertEqual(self.check("git commit -m rename"), DETECTOR.CheckResult())

    def test_binary_staged_content_is_checked(self) -> None:
        token = _token()
        (self.root / "blob.bin").write_bytes(b"\x00\x01" + token.encode() + b"\xff")
        self.git("add", "blob.bin")
        result = self.check("git commit -m binary")
        self.assertIn("github_pat in blob.bin:1", result.block_reason or "")

    def test_encrypted_repository_marker_does_not_disable_other_paths(self) -> None:
        (self.root / ".sops.yaml").write_text("creation_rules: []\n", encoding="utf-8")
        (self.root / "plain.env").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", ".sops.yaml", "plain.env")
        self.assertIsNotNone(self.check("git commit -m secret").block_reason)

    def test_filtered_staged_blob_passes_naturally(self) -> None:
        token = _token()
        self.git(
            "config",
            "filter.redact.clean",
            "sed 's/ghp_[0-9A-Za-z]*/CIPHERTEXT/g'",
        )
        self.git("config", "filter.redact.smudge", "cat")
        (self.root / ".gitattributes").write_text(
            "encrypted.env filter=redact\n",
            encoding="utf-8",
        )
        (self.root / "encrypted.env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".gitattributes", "encrypted.env")
        staged = self.git("show", ":encrypted.env").stdout
        self.assertNotIn(token.encode(), staged)
        self.assertEqual(self.check("git commit -m encrypted"), DETECTOR.CheckResult())

    def test_git_c_cd_nested_shell_and_heredoc_are_parsed(self) -> None:
        token = _token()
        (self.root / ".env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".env")
        parent = self.root.parent
        commands = (
            f"git -C {self.root.name} commit -m secret",
            f"cd {self.root.name} && git commit -m secret",
            f"sh -c 'cd {self.root.name} && git commit -m secret'",
            (
                "cat <<'TEXT'\ngit commit -m not-executed\nTEXT\n"
                f"git -C {self.root.name} commit -m secret"
            ),
        )
        for command in commands:
            with self.subTest(command=command):
                self.assertIsNotNone(self.check(command, parent).block_reason)

    def test_quoted_control_text_is_commit_message_data(self) -> None:
        for literal in ("';'", '";"', r"\;", "'<<'"):
            with self.subTest(literal=literal):
                invocations = DETECTOR.parse_commit_invocations(f"git commit -m {literal}", str(self.root))
                self.assertEqual(len(invocations), 1)
                self.assertEqual(self.check(f"git commit -m {literal}"), DETECTOR.CheckResult())
        self.assertEqual(DETECTOR.parse_commit_invocations(
            "printf %s ';' git commit -m example", str(self.root),
        ), [])

    def test_unrelated_pipelines_do_not_make_a_literal_cd_uninspectable(self) -> None:
        token = _token()
        (self.root / ".env").write_text(f"TOKEN={token}\n", encoding="utf-8")
        self.git("add", ".env")
        parent = self.root.parent

        result = self.check(
            f"printf ready | head -1; cd {self.root.name} && "
            'git commit -m "feat: release\n\nDetails." | tail -1',
            parent,
        )

        self.assertIsNotNone(result.block_reason)
        self.assertIsNone(result.advisory)

    def test_cd_in_pipeline_or_or_list_remains_uninspectable(self) -> None:
        parent = self.root.parent
        for command in (
            f"cd {self.root.name} | cat; git commit -m update",
            f"false || cd {self.root.name}; git commit -m update",
        ):
            with self.subTest(command=command):
                result = self.check(command, parent)
                self.assertIsNone(result.block_reason)
                self.assertIn("conditional_directory_change", result.advisory or "")

    def test_unavailable_inspection_warns_without_blocking(self) -> None:
        for command in (
            "git commit --pathspec-from-file=paths.txt -m update",
            "git commit -F -",
            "cd $TARGET && git commit -m update",
            "git commit -m '$DYNAMIC_MESSAGE'",
            "xargs git commit -m update",
            "git commit -m 'unterminated",
        ):
            with self.subTest(command=command):
                result = self.check(command)
                self.assertIsNone(result.block_reason)
                self.assertIn("was not blocked", result.advisory or "")

    def test_runtime_failure_warns_without_blocking(self) -> None:
        with mock.patch.object(DETECTOR, "_git", side_effect=DETECTOR.InspectionUnavailable("git_timeout")):
            result = self.check("git commit -m update")
        self.assertIsNone(result.block_reason)
        self.assertIn("git_timeout", result.advisory or "")

        with mock.patch.object(DETECTOR, "parse_commit_invocations", side_effect=RuntimeError("boom")):
            result = self.check("git commit -m update")
        self.assertIsNone(result.block_reason)
        self.assertIn("detector_failure", result.advisory or "")

    def test_filtered_worktree_is_not_misreported_as_committed_plaintext(self) -> None:
        self.git("config", "filter.test-clean.clean", "cat")
        (self.root / ".gitattributes").write_text("filtered.txt filter=test-clean\n", encoding="utf-8")
        (self.root / "filtered.txt").write_text("clean\n", encoding="utf-8")
        self.git("add", ".gitattributes", "filtered.txt")
        self.git("commit", "-qm", "filtered")
        (self.root / "filtered.txt").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        result = self.check("git commit -am update")
        self.assertIsNone(result.block_reason)
        self.assertIn("filtered_worktree_content", result.advisory or "")

    def test_parallel_calls_are_read_only_and_independent(self) -> None:
        (self.root / ".env").write_text(f"TOKEN={_token()}\n", encoding="utf-8")
        self.git("add", ".env")
        before = self.git("status", "--porcelain=v1", "-z").stdout
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.check("git commit -m secret"), range(64)))
        after = self.git("status", "--porcelain=v1", "-z").stdout
        self.assertTrue(all(result.block_reason for result in results))
        self.assertTrue(all(result.advisory is None for result in results))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
