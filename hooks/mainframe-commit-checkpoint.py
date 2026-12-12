#!/usr/bin/env python3
"""Bounded post-edit checkpoint advice; never execute Git mutations or block.

Retain only expiring hashes, counters and timestamps. Successful edit evidence
and native recipient identity are supplied by the adapter. Read Git identity to
reset after a new HEAD; do not scan file bodies or infer completed work.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import time

EDIT_THRESHOLD = 25
LINE_THRESHOLD = 2000
COOLDOWN_SECONDS = 600
TTL_SECONDS = 6 * 60 * 60
MAX_EVENTS = 4096
MAX_SCOPES = 128

MESSAGE = (
    "Commit checkpoint. If permitted, verify and locally commit only your completed changes "
    "as a Conventional Commit. Preserve unrelated work. This reminder never authorizes a push."
)


def text_lines(*texts: str) -> int:
    """Estimate touched text volume without keeping content or computing a diff."""
    return min(100_000, sum(text.count("\n") + int(bool(text) and not text.endswith("\n"))
                            for text in texts if isinstance(text, str)))


def _git_identity(workspace: str) -> tuple[str, str] | None:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")

    def git(*args):
        return subprocess.run(["git", "-C", workspace, *args], env=env,
                              capture_output=True, text=True, timeout=1, check=False)

    identity = git("rev-parse", "--show-toplevel", "--quiet", "--verify", "HEAD")
    if identity.returncode == 0:
        # HEAD is the last line. The worktree path itself can contain newlines.
        root, _, head = identity.stdout.rstrip("\n").rpartition("\n")
    elif identity.returncode == 1 and identity.stdout:
        # Quiet verification emits the root before it encounters an unborn HEAD.
        root = identity.stdout.removesuffix("\n")
        branch = git("symbolic-ref", "HEAD")
        if branch.returncode != 0 or not branch.stdout.strip():
            return None
        head = "unborn:" + branch.stdout.strip()
    else:
        return None
    if not root or not head:
        return None
    return str(Path(root).resolve()), head


def _has_changes(workspace: str, paths=()) -> bool | None:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(["git", "-C", workspace, "--literal-pathspecs", "status", "--porcelain",
                             "--untracked-files=normal", "--", *paths],
                            env=env, capture_output=True, timeout=1, check=False)
    return bool(result.stdout) if result.returncode == 0 else None


def _begin_write(connection):
    # SQLite's long busy backoff can starve the last writers in a synchronized burst.
    # Retry only lock acquisition, before any effects, within one bounded window.
    deadline = time.monotonic() + 0.75
    connection.execute("PRAGMA busy_timeout=10")
    while True:
        try:
            connection.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                raise
    connection.execute("PRAGMA busy_timeout=750")


def observe(scope: str, workspace: str, event_id: str, changed_lines: int = 0,
            *, state_root: Path, paths=None) -> str | None:
    """Observe one successful native edit. Failure is neutral and creates no advice."""
    if (not all(isinstance(value, str) and 0 < len(value) <= 4096
                for value in (scope, workspace, event_id))
            or not Path(workspace).is_absolute()
            or not isinstance(changed_lines, int) or isinstance(changed_lines, bool)
            or not 0 <= changed_lines <= 100_000):
        return None
    try:
        now = time.time()
        identity = _git_identity(workspace)
        if identity is None:
            return None
        root, head = identity
        state = Path(state_root)
        if Path(state_root).is_symlink() or state.is_symlink():
            return None
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
            return None
        database = state / "commit-checkpoint.sqlite3"
        # Opening and closing an existing DB outside SQLite can drop another thread's POSIX locks.
        try:
            os.close(os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        info = database.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            return None
        key = hashlib.sha256((scope + "\0" + root).encode()).hexdigest()
        event_key = hashlib.sha256((key + "\0" + event_id).encode()).hexdigest()
        head_key = hashlib.sha256(head.encode()).hexdigest()
        with closing(sqlite3.connect(database, timeout=0.75)) as connection, connection:
            _begin_write(connection)
            connection.execute("CREATE TABLE IF NOT EXISTS counters "
                               "(scope TEXT PRIMARY KEY, head TEXT, edits INTEGER, lines INTEGER, warned REAL, expires REAL)")
            connection.execute("CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, expires REAL)")
            connection.execute("DELETE FROM events WHERE expires <= ?", (now,))
            connection.execute("DELETE FROM counters WHERE expires <= ?", (now,))
            if connection.execute("SELECT 1 FROM events WHERE id=?", (event_key,)).fetchone():
                return None
            if connection.execute("SELECT count(*) FROM events").fetchone()[0] >= MAX_EVENTS:
                return None
            row = connection.execute("SELECT head, edits, lines, warned, expires, rowid FROM counters WHERE scope=?", (key,)).fetchone()
            if row is None and connection.execute("SELECT count(*) FROM counters").fetchone()[0] >= MAX_SCOPES:
                return None
            expires = now + TTL_SECONDS
            if row:
                if row[0] != head_key and row[4] > expires:
                    return None  # An older Git observation cannot replace a newer HEAD.
                expires = max(expires, row[4])
            edits, lines, warned = row[1:4] if row and row[0] == head_key else (0, 0, None)
            # Reuse the row only within one accumulation. After a clean reset
            # or HEAD change SQLite assigns the next rowid even for the same scope.
            generation = row[5] if edits else None
            previous = edits, lines
            edits, lines = min(edits + 1, 1_000_000), min(lines + changed_lines, 1_000_000)
            due = (edits >= EDIT_THRESHOLD or lines >= LINE_THRESHOLD)
            due = due and (warned is None or now - warned >= COOLDOWN_SECONDS)
            connection.execute("INSERT INTO events VALUES (?, ?)", (event_key, now + TTL_SECONDS))
            generation = connection.execute(
                "INSERT OR REPLACE INTO counters(rowid,scope,head,edits,lines,warned,expires) VALUES (?,?,?,?,?,?,?)",
                (generation, key, head_key, edits, lines, warned, expires)).lastrowid
            if not due:
                return None
            # Never keep the writer while Git inspects the worktree.
            connection.commit()
            retained = (0, 0)
            if paths is not None:
                if not 0 < len(paths) <= 64:
                    return None
                relative = [str(Path(path).resolve().relative_to(root)) for path in paths]
                changes = _has_changes(root, relative)
                if changes is False and _has_changes(root) is not False:
                    retained = previous  # A clean last path cannot erase earlier work.
            else:
                changes = _has_changes(root)
            if changes is None or _git_identity(workspace) != identity:
                return None
            _begin_write(connection)
            if changes:
                # A later clean path cannot steal this verified crossing. Preserve
                # later work and refuse a different HEAD, reset or competing notice.
                updated = connection.execute(
                    "UPDATE counters SET edits=edits-?, lines=lines-?, warned=? "
                    "WHERE rowid=? AND scope=? AND head=? AND edits>=? AND lines>=? AND warned IS ?",
                    (edits, lines, now, generation, key, head_key, edits, lines, warned))
                return MESSAGE if updated.rowcount else None
            connection.execute(
                "UPDATE counters SET edits=?, lines=? "
                "WHERE rowid=? AND scope=? AND head=? AND edits=? AND lines=? AND warned IS ?",
                (*retained, generation, key, head_key, edits, lines, warned))
            return None
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError, UnicodeError):
        return None
