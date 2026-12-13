#!/usr/bin/env python3
"""Return bounded Fallow advice for an exact TypeScript/JavaScript edit scope.

This canonical detector is a stateless completion advisory. An adapter supplies
the normalized project root, the explicit paths changed by one native execution
scope, and an in-memory unified diff reconstructed from that scope. Fallow reads
the diff on stdin. With no Git commit, complexity advice can use verified new
files as its baseline.

Audit findings must be attributed as newly introduced and intersect the supplied
paths. Without a base commit, only measured complexity on a verified new file
is reported. Unused-file findings are reported only for files
the adapter identifies as wholly created or replaced by the same scope. Missing
tools, invalid input, timeouts, analyzer errors, and unsupported output return a
bounded unavailable-check advisory and never block completion.

Product events, edit-scope capture, subagent lineage, delivery encoding, and
deduplication belong to the installed adapter. This source creates no state,
logs, telemetry, baseline files, or repository changes.
"""

from __future__ import annotations

from contextlib import ExitStack
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from typing import Iterable, NamedTuple


JS_EXTENSIONS = frozenset(
    {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte"}
)
MAX_DIFF_BYTES = 2_000_000
MAX_SCREEN_BYTES = 1024  # One line can contain a whole function.
MAX_PATHS = 64
MAX_MESSAGE_ROWS = 6
MAX_ROW_CHARS = 240
ANALYZE_TIMEOUT_SECONDS = 180
CREATION_DIFF_PREFIX = "--- /dev/null\n+++ b/"
UNRESOLVED_HEAD_MESSAGE = "could not determine changed files for base ref 'HEAD'. Verify the ref exists in this git repository"


class FallowResult(NamedTuple):
    advisory: str | None = None
    unavailable: str | None = None


def _unavailable() -> FallowResult:
    return FallowResult(
        unavailable=(
            "Fallow structural review was unavailable for this TS/JS edit. "
            "Completion was not blocked. Structural quality remains unverified."
        )
    )


def _inside(root: Path, value: str | os.PathLike[str]) -> Path | None:
    try:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = root / candidate
        candidate = candidate.resolve(strict=False)
        candidate.relative_to(root)
        return candidate
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _paths(
    root: Path,
    values: Iterable[str | os.PathLike[str]],
) -> set[Path] | None:
    try:
        raw = list(values)
    except (TypeError, ValueError):
        return None
    if len(raw) > MAX_PATHS:
        return None
    result: set[Path] = set()
    for value in raw:
        path = _inside(root, value)
        if path is None:
            return None
        result.add(path)
    return result


def _finding_path(root: Path, value: object) -> Path | None:
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
        return None
    return _inside(root, value)


def _clone_member(root: Path, value: object, names: set[str]) -> Path | None:
    # A report can contain every clone in the repository. Reject unrelated
    # regular children of the resolved root with one lookup. Resolve all
    # potential matches, links and nested paths through the normal boundary.
    if isinstance(value, str):
        parent, name = os.path.split(value)
        if parent in ("", str(root)) and name not in names:
            try:
                if stat.S_ISREG(os.lstat(root / name).st_mode):
                    return None
            except (OSError, ValueError):
                pass
    return _finding_path(root, value)


def _display(root: Path, value: object) -> str:
    path = _finding_path(root, value)
    if path is None:
        return "?"
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return "?"


def _introduced(rows):
    for row in rows or ():
        if row.get("introduced") is True:
            yield row


def _gate(report: object):
    attribution = report.get("attribution") if isinstance(report, dict) else None
    return attribution.get("gate") if isinstance(attribution, dict) else None


def _supported_report(report: object, *, required_gate: str | None = None) -> bool:
    if not isinstance(report, dict) or report.get("kind") != "audit" or report.get("error") is True:
        return False
    if required_gate:
        count = report.get("changed_files_count")
        if (_gate(report) != required_gate or "error" in report or report.get("command") != "audit"
                or report.get("version") != "2.92.1" or report.get("schema_version") != 7
                or report.get("base_ref") != "HEAD" or type(count) is not int or count < 1):
            return False
    elif _gate(report) == "all":
        return False
    collections = {
        "dead_code": (
            "unused_files", "circular_dependencies", "boundary_violations",
            "boundary_call_violations",
        ),
        "complexity": ("findings",),
        "duplication": ("clone_groups",),
    }
    for key, names in collections.items():
        section = report.get(key)
        if section is None and not required_gate:
            continue
        if not isinstance(section, dict):
            return False
        for name in names:
            rows = section.get(name)
            if rows is None and not required_gate:
                continue
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                return False
            if required_gate == "all":
                # Both gates run identical head checks in 2.92.1. A partial
                # edit cannot own an unused file. Any other row needs attribution.
                if rows and name != "unused_files":
                    return False
            elif any(not isinstance(row.get("introduced"), bool) for row in rows):
                return False
    return True


def _bounded_row(value: str) -> str:
    safe = "".join(character if character.isprintable() else "?" for character in value)
    if len(safe) <= MAX_ROW_CHARS:
        return safe
    # Keep the finding kind and the diagnostic location/measurement at the end.
    prefix = (MAX_ROW_CHARS - 3) // 2
    suffix = MAX_ROW_CHARS - 3 - prefix
    return safe[:prefix] + "..." + safe[-suffix:]


def _number(value: object) -> str:
    return str(value) if type(value) is int and 0 <= value <= 1_000_000_000 else "?"


def _complexity_row(root: Path, finding: dict[str, object]) -> str:
    exceeded = finding.get("exceeded")
    metrics = ("cognitive",) if exceeded == "cognitive" else ("cyclomatic",)
    if exceeded in ("both", "all"):
        metrics = ("cyclomatic", "cognitive")
    scores = ", ".join(f"{key} {_number(finding.get(key))}" for key in metrics)
    return (
        f"complexity: {_display(root, finding.get('path'))}:{_number(finding.get('line'))} "
        f"`{finding.get('name', '?')}` ({scores})"
    )


class _Advice:
    """Count every attributed finding and format only the visible rows."""
    def __init__(self):
        self.total = 0
        self.shown = []

    def visible(self):
        self.total += 1
        return self.total <= MAX_MESSAGE_ROWS

    def message(self, introduction):
        if not self.shown:
            return None
        remainder = self.total - len(self.shown)
        more = f"\n  - ...and {remainder} more" if remainder else ""
        return (
            "Fallow (non-blocking). Verify findings before acting. Fix in-scope issues. "
            "If authorized, report evidenced out-of-scope issues via the configured issue route.\n"
            + introduction + ":\n  - " + "\n  - ".join(map(_bounded_row, self.shown)) + more
        )


def build_advisory(
    report: object,
    project_root: str | os.PathLike[str],
    affected_paths: Iterable[str | os.PathLike[str]],
    *,
    wholly_owned_paths: Iterable[str | os.PathLike[str]] = (),
) -> str | None:
    """Build advice from one Fallow audit envelope without changing state."""
    if not _supported_report(report):
        return None
    return _render_advisory(report, project_root, affected_paths, wholly_owned_paths=wholly_owned_paths)


def _render_advisory(report, project_root, affected_paths, *, wholly_owned_paths):
    # The envelope was validated once. Recheck filesystem boundaries after the audit.
    try:
        root = Path(project_root).resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    affected = _paths(root, affected_paths)
    wholly_owned = _paths(root, wholly_owned_paths)
    if not affected or wholly_owned is None:
        return None
    wholly_owned &= affected

    dead = report.get("dead_code") or {}
    complexity = report.get("complexity") or {}
    duplication = report.get("duplication") or {}
    if not isinstance(dead, dict) or not isinstance(complexity, dict) or not isinstance(duplication, dict):
        return None

    rows = _Advice()
    if wholly_owned:
        for finding in _introduced(dead.get("unused_files")):
            path = _finding_path(root, finding.get("path"))
            if path in wholly_owned and rows.visible():
                rows.shown.append(f"unused file: {path.relative_to(root).as_posix()}")

    for finding in _introduced(dead.get("circular_dependencies")):
        files = finding.get("files")
        if not isinstance(files, list):
            continue
        for index, file in enumerate(files):
            if _finding_path(root, file) in affected:
                if not rows.visible():
                    break
                # Put the edited path at an edge so row compaction keeps it visible.
                segment = files[max(0, index - 2):index + 1] if index else files[:3]
                rows.shown.append("import cycle: " + " -> ".join(_display(root, p) for p in segment))
                break
    boundaries = chain(dead.get("boundary_violations") or (), dead.get("boundary_call_violations") or ())
    for finding in _introduced(boundaries):
        if not any(_finding_path(root, finding.get(key)) in affected
                   for key in ("path", "from_path", "to_path", "callee")) or not rows.visible():
            continue
        rows.shown.append(
            "boundary: "
            f"{_display(root, finding.get('from_path') or finding.get('path'))}:"
            f"{_number(finding.get('line'))} -> "
            f"{_display(root, finding.get('to_path') or finding.get('callee'))}"
        )
    for finding in _introduced(complexity.get("findings")):
        if _finding_path(root, finding.get("path")) in affected and rows.visible():
            rows.shown.append(_complexity_row(root, finding))
    names = {path.name for path in affected}
    for finding in _introduced(duplication.get("clone_groups")):
        instances = finding.get("instances")
        if not isinstance(instances, list):
            continue
        for instance in instances:
            if not isinstance(instance, dict):
                continue
            path = _clone_member(root, instance.get("file"), names)
            if path in affected:
                if not rows.visible():
                    break
                rows.shown.append(
                    f"duplication: {path.relative_to(root).as_posix()}:{_number(instance.get('start_line'))} "
                    f"({_number(finding.get('line_count'))} lines)"
                )
                break

    return rows.message(f"TS/JS edit · newly introduced findings ({rows.total})")


def _creation_advice(report: object, root: Path, created: Path) -> FallowResult:
    if not isinstance(report, dict) or report.get("kind") != "health" or report.get("error") is True:
        return _unavailable()
    findings = report.get("findings")
    if not isinstance(findings, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("path"), str)
        or not isinstance(row.get("exceeded"), str) for row in findings
    ):
        return _unavailable()
    # Fallow's estimated coverage can raise a score in the first edit. Only
    # report measured complexity thresholds on files created by this edit.
    rows = _Advice()
    for row in findings:
        if (_finding_path(root, row["path"]) == created
                and row["exceeded"] in {"cyclomatic", "cognitive", "both", "all"} and rows.visible()):
            rows.shown.append(_complexity_row(root, row))
    return FallowResult(advisory=rows.message("High complexity in newly created file"))


def _outside_git(created: Path, environment: dict[str, str]) -> bool:
    """Skip a doomed audit only when repository discovery is unambiguous."""
    if any(key in environment for key in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
        "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM",
    )):
        return False
    try:
        if len(created.parents) > 64 or not created.is_file():
            return False
        # A worktree can have a .git file. Bare repositories have HEAD.
        # lstat also leaves broken symlinks on the ordinary audit path.
        for directory in created.parents:
            for name in (".git", "HEAD"):
                try:
                    (directory / name).lstat()
                except FileNotFoundError:
                    continue
                return False
    except OSError:
        return False
    return True


def edit_diff(before: list[str], after: list[str], *, fromfile: str, tofile: str):
    """Match unified_diff on newline-terminated lines with three lines of context."""
    if before == after:
        return
    start = end = 0
    if before and after:
        # Below SequenceMatcher's autojunk threshold, disjoint replacement
        # lines leave only the common prefix and suffix as matching blocks.
        # Either longer side wins intact, then the other. Insertions and
        # deletions can align across the gap, so leave those to difflib.
        limit = min(len(before), len(after))
        small = max(len(before), len(after)) < 200
        if small:
            while start < limit and before[start] == after[start]:
                start += 1
            while end < limit - start and before[-1 - end] == after[-1 - end]:
                end += 1
        if (not small or start + end == limit
                or not set(before[start:len(before) - end]).isdisjoint(after)
                or not set(after[start:len(after) - end]).isdisjoint(before)):
            from difflib import unified_diff
            yield from unified_diff(before, after, fromfile=fromfile, tofile=tofile)
            return

    first = max(0, start - 3)
    skip = max(0, end - 3)

    def span(lines):
        count = len(lines) - first - skip
        if not count:
            return "0,0"
        return str(first + 1) if count == 1 else f"{first + 1},{count}"

    yield f"--- {fromfile}\n"
    yield f"+++ {tofile}\n"
    yield f"@@ -{span(before)} +{span(after)} @@\n"
    for line in before[first:start]:
        yield " " + line
    for line in before[start:len(before) - end]:
        yield "-" + line
    for line in after[start:len(after) - end]:
        yield "+" + line
    for line in after[len(after) - end:len(after) - skip]:
        yield " " + line


def _screen_update(root: Path, path: Path, diff: str) -> bool:
    relative = path.relative_to(root).as_posix()
    # Larger patches are more likely to pay for both passes. Limit the
    # shortcut to a single line replacement in an adapter-generated hunk.
    if (not diff.startswith(f"--- a/{relative}\n+++ b/{relative}\n@@ ")
            or diff.count("\n-") != 1 or diff.count("\n+") != 2 or "\ndiff --git " in diff):
        return False
    # An opted-in Impact store records every audit, including the screen.
    try:
        (root / ".fallow/impact.json").lstat()
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False


def _audit_environment(env: dict[str, str], stack: ExitStack, remaining: float) -> dict[str, str]:
    """Resolve Apple's Git dispatcher once for the many child calls in one audit."""
    if (sys.platform != "darwin" or remaining <= 0
            or not all(os.path.isabs(part) for part in os.get_exec_path(env))
            or shutil.which("git", path=env.get("PATH", os.defpath)) != "/usr/bin/git"):
        return env
    try:
        selected = subprocess.run(
            ["/usr/bin/xcrun", "--find", "git"], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=min(remaining, 0.3), env=env, check=False,
        )
        git = Path(selected.stdout.rstrip("\n"))
        if (selected.returncode or not git.is_absolute() or git.name != "git"
                or not git.is_file() or not os.access(git, os.X_OK)):
            return env
        # Expose only git. Other tools must keep the original lookup order.
        private = stack.enter_context(tempfile.TemporaryDirectory(prefix="mainframe-audit-"))
        if os.pathsep not in private:
            (Path(private) / "git").symlink_to(git)
            return {**env, "PATH": private + os.pathsep + env.get("PATH", os.defpath)}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return env


def _snapshot_environment(env: dict[str, str], stack: ExitStack, binary: str, root: Path) -> dict[str, str]:
    # Only a verified, compatible launcher puts this link on PATH.
    if (not os.path.isabs(binary) or not os.path.isfile(binary)
            or not all(os.path.isabs(part) for part in os.get_exec_path(env))):
        return env
    try:
        parent = Path(tempfile.gettempdir()).resolve()
        if parent.is_relative_to(root) or os.pathsep in str(parent):
            return env
        private = stack.enter_context(tempfile.TemporaryDirectory(dir=parent, prefix="mainframe-base-"))
        (Path(private) / "git").symlink_to(binary)
        return {**env, "MAINFRAME_FALLOW_SNAPSHOT": private}
    except OSError:
        return env


def _run_snapshot(args, root, env, diff, remaining):
    # A timeout must stop checkout and filter children before the parent
    # removes their private directory. Fallow's handlers cannot run on SIGKILL.
    with subprocess.Popen(args, cwd=root, env=env, text=True, start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            stdout, stderr = child.communicate(diff, timeout=remaining)
        except BaseException:
            # The private checkout must outlive the group. Never signal an
            # ID that may already have been reused after a launcher exit.
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
            raise
        return subprocess.CompletedProcess(args, child.returncode, stdout, stderr)


def analyze(
    project_root: str | os.PathLike[str],
    affected_paths: Iterable[str | os.PathLike[str]],
    diff_text: str,
    *,
    wholly_owned_paths: Iterable[str | os.PathLike[str]] = (),
    executable: str | None = None,
    timeout_seconds: int = ANALYZE_TIMEOUT_SECONDS,
) -> FallowResult:
    """Run Fallow for one exact edit scope and return advisory-only output."""
    try:
        root = Path(project_root).resolve(strict=True)
        affected = _paths(root, affected_paths)
        wholly_owned = _paths(root, wholly_owned_paths)
        if affected is None or wholly_owned is None:
            return _unavailable()
        relevant = {path for path in affected if path.suffix.lower() in JS_EXTENSIONS}
        if not relevant:
            return FallowResult()
        if not isinstance(diff_text, str):
            return _unavailable()
        if not diff_text:
            return FallowResult()
        diff_bytes = len(diff_text.encode("utf-8", errors="replace"))
        if diff_bytes > MAX_DIFF_BYTES:
            return _unavailable()
        binary = shutil.which(executable or "fallow")
        if not binary:
            return _unavailable()
        environment = os.environ.copy()
        environment.pop("MAINFRAME_FALLOW_SNAPSHOT", None)
        environment.pop("MAINFRAME_FALLOW_SCREEN", None)
        environment.setdefault("GIT_OPTIONAL_LOCKS", "0")
        environment["FALLOW_TELEMETRY"] = "off"
        environment["FALLOW_TELEMETRY_DISABLED"] = "1"
        environment["FALLOW_UPDATE_CHECK"] = "off"
        options = ["--root", str(root), "--diff-stdin", "--format", "json", "--quiet", "--no-cache"]
        timeout = max(1, int(timeout_seconds))
        started = time.monotonic()
        created = None
        if diff_text.startswith(CREATION_DIFF_PREFIX) and len(relevant) == 1:
            relative = diff_text[len(CREATION_DIFF_PREFIX):].partition("\n")[0]
            path = _finding_path(root, relative)
            if path in wholly_owned and path in relevant:
                created = path
        # Explicit executables include installer compatibility probes, which
        # must still exercise audit even in a fresh temporary directory.
        direct = (
            executable is None and created is not None and len(affected) == len(wholly_owned) == 1
            and diff_text.startswith(f"{CREATION_DIFF_PREFIX}{created.relative_to(root).as_posix()}\n@@ -0,0 +1")
            and "\n--- " not in diff_text and "\ndiff --git " not in diff_text
            and _outside_git(created, environment)
        )

        def run(*command, env=environment):
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise TimeoutError
            args = [binary, *command, *options]
            if "MAINFRAME_FALLOW_SNAPSHOT" in env:
                return _run_snapshot(args, root, env, diff_text, remaining)
            return subprocess.run(
                args, input=diff_text,
                capture_output=True, text=True, cwd=root, env=env, timeout=remaining, check=False,
            )

        if not direct:
            with ExitStack() as stack:
                env = _audit_environment(environment, stack, timeout - (time.monotonic() - started))
                if executable is None:
                    env = _snapshot_environment(env, stack, binary, root)
                audit = ("audit", "--base", "HEAD", "--gate", "new-only")
                screen = (diff_bytes <= MAX_SCREEN_BYTES and executable is None
                          and not wholly_owned and len(affected) == 1
                          and _screen_update(root, next(iter(relevant)), diff_text))
                # Only the verified launcher understands the hint. Other tools
                # execute new-only immediately, without a second invocation.
                process = run(*audit, env={**env, "MAINFRAME_FALLOW_SCREEN": "1"} if screen else env)
                report = json.loads(process.stdout)
                screened = screen and process.returncode in (0, 1) and _gate(report) == "all"
                if screened:
                    if _supported_report(report, required_gate="all"):
                        return FallowResult()
                    process = run(*audit, env=env)
                    report = json.loads(process.stdout)
            if process.returncode in (0, 1):
                if not _supported_report(report, required_gate="new-only" if screened else None):
                    return _unavailable()
                return FallowResult(advisory=_render_advisory(
                    report, root, relevant, wholly_owned_paths=wholly_owned,
                ))
            if (process.returncode != 2 or not isinstance(report, dict)
                    or report.get("error") is not True or report.get("message") != UNRESOLVED_HEAD_MESSAGE):
                return _unavailable()
        if created is None:
            return _unavailable()
        health = run("health", "--complexity")
        if health.returncode not in (0, 1):
            return _unavailable()
        return _creation_advice(json.loads(health.stdout), root, created)
    except (
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        TypeError,
        ValueError,
    ):
        return _unavailable()
