"""Thin Codex hook transport installed beside canonical detectors."""

from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
import fcntl
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from typing import BinaryIO


ROOT = Path(__file__).resolve().parent
PRE_SHELL_HOOKS = (
    "mainframe-secret-access",
    "mainframe-rg-short-replace",
    "mainframe-destructive-operations",
    "mainframe-commit-secrets",
)
PRE_SHELL_TRANSPORT = "mainframe-pre-shell"
PRE_EVENT_TRANSPORT = "mainframe-before-shell"
POST_EDIT_TRANSPORT = "mainframe-post-edit"
POST_EDIT_HOOKS = ("mainframe-code-quality", "mainframe-fallow-quality", "mainframe-commit-checkpoint")
SUPPORTED_HOOKS = frozenset({*PRE_SHELL_HOOKS, PRE_SHELL_TRANSPORT, PRE_EVENT_TRANSPORT, POST_EDIT_TRANSPORT, *POST_EDIT_HOOKS, "mainframe-skill-reminder", "mainframe-subagent-selection", "mainframe-todo-limits"})
# Exact verified V2 surface; V1 uses different fork controls.
SUBAGENT_TOOLS = {"collaborationspawn_agent"}
MAX_INPUT_BYTES = 262_144
MAX_EDIT_INPUT_BYTES = 4 * 1024 * 1024
MAX_MESSAGE_CHARS = 1_600
MAX_OUTPUT_BYTES = 8_192
MAX_EVENTS = 4_096
EVENT_TTL = 7 * 24 * 60 * 60
COMMIT_BUDGET_SECONDS = 3.0
ADAPTER_NAMESPACE = "mainframe-codex-v2"
PATCH_PATH = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$")
PATCH_MOVE = re.compile(r"^\*\*\* Move to: (.+?)\s*$")
FALLOW_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte"}
FALLOW_MAX_BYTES = 2_000_000
FALLOW_MAX_PATHS = 64
FALLOW_PRE_TTL = 15 * 60
FALLOW_ATTRIBUTION_UNAVAILABLE = "Fallow unavailable (non-blocking). Ambiguous TS/JS patch. Review the changed structure manually."


def _begin_write(connection):
    import sqlite3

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


def _event_key(data: dict, kind: str) -> str | None:
    scope, operation = _scope(data), _identity(data, "tool_use_id")
    if scope and operation and isinstance(kind, str) and kind:
        return hashlib.sha256((kind + "\0" + scope + "\0" + operation).encode()).hexdigest()
    return None


def _event_database(state: Path, *, create: bool) -> Path | None:
    if state.is_symlink():
        return None
    if create:
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not state.is_dir():
        return None
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        return None
    database = state / "events.sqlite3"
    if create:
        # Opening and closing an existing DB outside SQLite can drop another thread's POSIX locks.
        try:
            os.close(os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
    elif not database.is_file():
        return None
    info = database.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        return None
    return database


@contextmanager
def _event_writer(database):
    import sqlite3

    with closing(sqlite3.connect(database, timeout=0.75)) as connection, connection:
        _begin_write(connection)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, expires REAL)"
        )
        now = time.time()
        connection.execute("DELETE FROM events WHERE expires <= ?", (now,))
        yield connection, now


def claim_event(data: dict, state: Path, kind: str = "advisory", *, ttl: int = EVENT_TTL) -> bool:
    """Record one kind for one native tool event and report its first delivery."""
    key = _event_key(data, kind)
    database = _event_database(state, create=True) if key else None
    if database is None:
        return False
    with _event_writer(database) as (connection, now):
        if connection.execute(
            "SELECT 1 FROM events WHERE id = ?", (key,)
        ).fetchone():
            return False
        if connection.execute("SELECT count(*) FROM events").fetchone()[0] >= MAX_EVENTS:
            return False
        connection.execute("INSERT INTO events VALUES (?, ?)", (key, now + ttl))
    return True


def _read_bounded(stream: BinaryIO, limit: int) -> bytes:
    """Keep the overflow byte and allow short reads before EOF."""
    data = BytesIO()
    while data.tell() <= limit:
        chunk = stream.read(min(8192, limit + 1 - data.tell()))
        if chunk == b"":
            break
        data.write(chunk)
    return data.getvalue()


def _read_payload(stream: BinaryIO, limit: int = MAX_INPUT_BYTES) -> dict | None:
    raw = _read_bounded(stream, limit)
    if len(raw) > limit:
        return None
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _load_detector(name: str):
    path = ROOT / "detectors" / (name + ".py")
    if not path.is_file() or path.is_symlink():
        return None
    specification = importlib.util.spec_from_file_location(
        "mainframe_codex_detector_" + name.replace("-", "_"), path
    )
    if specification is None or specification.loader is None:
        return None
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def _context(event: str, message: str) -> dict:
    output = {
        "hookSpecificOutput": {
            "hookEventName": event,
            "additionalContext": message[:MAX_MESSAGE_CHARS],
        }
    }
    return _bound_output(output)


def _deny(reason: str) -> dict:
    return _bound_output({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason[:MAX_MESSAGE_CHARS],
        }
    })


def _bound_output(output: dict) -> dict:
    specific = output.get("hookSpecificOutput", output)
    fields = [key for key in ("additionalContext", "permissionDecisionReason", "reason", "systemMessage")
              if isinstance(specific.get(key), str)]
    for field in fields:
        message = specific[field]
        if len(message) > MAX_MESSAGE_CHARS:
            specific[field] = message[:MAX_MESSAGE_CHARS - 2].rstrip() + " …"
    while len(json.dumps(output, ensure_ascii=True, separators=(",", ":")).encode()) + 1 > MAX_OUTPUT_BYTES:
        field = max(fields, key=lambda key: len(specific[key]))
        specific[field] = specific[field][:len(specific[field]) // 2].rstrip() + " …"
    return output


def _command(data: dict) -> str | None:
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    value = tool_input.get("command")
    return value if isinstance(value, str) else None


def _patch(data: dict) -> str | None:
    tool_input = data.get("tool_input")
    if isinstance(tool_input, str):
        return tool_input
    if not isinstance(tool_input, dict):
        return None
    for key in ("patch", "input", "text", "command"):
        value = tool_input.get(key)
        if isinstance(value, str):
            return value
    return None


def _patch_paths(patch: str) -> list[str]:
    return _header_paths(patch.splitlines())


def _header_paths(lines: list[str]) -> list[str]:
    paths = []
    for line in lines:
        match = PATCH_PATH.match(line) or PATCH_MOVE.match(line)
        if match:
            paths.append(match.group(1))
    return list(dict.fromkeys(paths))


def _cwd(data: dict) -> Path | None:
    value = data.get("cwd")
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        return None
    try:
        cwd = Path(value).resolve(strict=True)
        return cwd if cwd.is_dir() else None
    except (OSError, RuntimeError):
        return None


def _edit_patch(data: dict, patch: str) -> str:
    cwd = _cwd(data)
    if cwd is None:
        return patch
    lines = []
    for line in patch.splitlines(keepends=True):
        match = PATCH_PATH.match(line) or PATCH_MOVE.match(line)
        if match and not Path(match[1]).is_absolute():
            line = line[:match.start(1)] + str(cwd / match[1]) + line[match.end(1):]
        lines.append(line)
    return "".join(lines)


# Only reuse a successful root lookup at the worktree root, in this callback.
# Nested cwd discovery and the checkpoint's current HEAD probe stay independent.
_EDIT_ROOT = ContextVar("post_edit_root", default=None)


def _root_marker(cwd):
    if _EDIT_ROOT.get() is None or "GIT_DIR" in os.environ or "GIT_WORK_TREE" in os.environ:
        return None
    try:
        info = (Path(cwd) / ".git").lstat()
    except OSError:
        return None
    if stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode):
        # Worktree creation changes the directory mtime. A gitfile edit
        # can redirect discovery, so retain its timestamp.
        return str(cwd), info.st_dev, info.st_ino, info.st_mtime_ns if stat.S_ISREG(info.st_mode) else None
    return None


def _workspace(data: dict, *, timeout: float = 2) -> str | None:
    # Intercepted shell patches resolve filenames at the tool cwd, while
    # completion and attribution belong to the outer workspace.
    cwd = (_cwd({"cwd": data["workspace_cwd"]})
           if data.get("parent_tool_use_id") and "workspace_cwd" in data else _cwd(data))
    if cwd is None:
        return None
    marker = _root_marker(cwd)
    if marker and _EDIT_ROOT.get() == marker:
        return str(cwd)
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            root = str(Path(result.stdout.strip()).resolve(strict=True))
            if marker and root == str(cwd):
                _EDIT_ROOT.set(marker)
            return root
        return str(cwd)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None


def _identity(data: dict, key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) and 0 < len(value) <= 512 and value.isprintable() and value.strip() else None


def _tool_succeeded(data: dict) -> bool:
    response = data.get("tool_response")
    return not (isinstance(response, dict) and response.get("isError") is True)


def _scope(data: dict) -> str | None:
    session = _identity(data, "session_id")
    if data.get("agent_id") is not None and _identity(data, "agent_id") is None:
        return None
    agent = _identity(data, "agent_id")
    return "agent:" + hashlib.sha256((session + "\0" + agent).encode()).hexdigest() if session and agent else session


def _patch_blocks(patch: str):
    lines = patch.splitlines()
    if not lines or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise ValueError("unsupported patch frame")
    index = 1
    while index < len(lines) - 1:
        match = re.fullmatch(r"\*\*\* (Add|Update|Delete) File: (.+)", lines[index])
        if match is None:
            raise ValueError("unsupported patch header")
        index += 1
        body = []
        while index < len(lines) - 1 and PATCH_PATH.match(lines[index]) is None:
            body.append(lines[index])
            index += 1
        yield match[1], match[2], body


def _reverse_update(after: list[str], body: list[str], *, matches_before=None) -> list[str]:
    hunks = []
    end_of_file = body[-1:] == ["*** End of File"]
    for line in body[:-1] if end_of_file else body:
        if line == "@@" or line.startswith("@@ "):
            hunks.append((line[3:], []))
        elif hunks and line.startswith((" ", "+", "-")):
            hunks[-1][1].append(line)
        else:
            raise ValueError("unsupported update hunk")
    if not hunks or len(hunks) * len(after) > 16_000_000:
        raise ValueError("missing or oversized update hunks")
    replacements = []
    previous_end = 0
    postimage = "\n" + "\n".join(after) + "\n"
    for index, (context, hunk) in enumerate(hunks):
        old = [line[1:] for line in hunk if line[0] != "+"]
        new = [line[1:] for line in hunk if line[0] != "-"]
        anchor = "\n" + "\n".join(new) + "\n"
        # Match the forward edit's search position as well as the reverse hash.
        cursor = previous_end
        if context:
            cursor = after.index(context, cursor) + 1
        at_end = not old or (end_of_file and index == len(hunks) - 1)
        if not new:
            if not old or len(hunks) != 1 or not matches_before:
                raise ValueError("unanchored deletion")
            # No surviving anchor. Test only a bounded set against the captured digest.
            limit = min(512, 8_000_000 // (len(postimage) + sum(map(len, old)) + len(old)))
            positions = (len(after),) if at_end else range(cursor, min(len(after) + 1, cursor + limit))
            for start in positions:
                candidate = after[:start] + old + after[start:]
                if matches_before(candidate):
                    return candidate
            raise ValueError("unverified deletion")
        if at_end:
            start = len(after) - len(new)
            if start < cursor or after[start:] != new:
                raise ValueError("missing end-of-file update")
        else:
            position = postimage.find(anchor)
            if position < 0:
                raise ValueError("missing update")
            if postimage.find(anchor, position + 1) >= 0:
                if not matches_before or len(hunks) != 1:
                    raise ValueError("ambiguous update")
                for _ in range(8):
                    start = postimage.count("\n", 0, position)
                    if start >= cursor and matches_before(after[:start] + old + after[start + len(new):]):
                        break
                    position = postimage.find(anchor, position + 1)
                    if position < 0:
                        raise ValueError("missing original")
                else:
                    raise ValueError("ambiguous update")
            start = postimage.count("\n", 0, position)
            original = "\n" + "\n".join(old) + "\n"
            prior = "\n" + "\n".join(after[cursor:start] + old) + "\n"
            if start < cursor or prior.find(original) != len(prior) - len(original):
                raise ValueError("earlier matching context")
        previous_end = start + len(new)
        replacements.append((start, previous_end, old))
    before = list(after)
    for start, end, old in reversed(replacements):
        before[start:end] = old
    return before


def _fallow_path(raw: str, root: Path, cwd: Path) -> Path:
    path = Path(raw)
    path = path if path.is_absolute() else cwd / path
    path.relative_to(root)
    if ".." in path.parts or any(parent.is_symlink() for parent in (path, *path.parents) if parent.is_relative_to(root)):
        raise ValueError("unsafe path")
    return path


def _addition_claims(data, state, workspace, patch, *, capture=False):
    """Both pre hooks share one expiring claim per absent path. A rival voids it for both."""
    if "\n*** Add File:" not in patch:
        return set()
    import sqlite3

    try:
        owner = _event_key(data, "add:" + hashlib.sha256(patch.encode()).hexdigest())
        root, cwd = Path(workspace), Path(data["cwd"]).resolve(strict=True)
        additions = [raw for action, raw, _ in _patch_blocks(patch) if action == "Add"]
        if not owner or not 0 < len(additions) <= FALLOW_MAX_PATHS:
            return set()
        keys = {}
        for raw in additions:
            path = _fallow_path(raw, root, cwd)
            if capture:
                try:
                    path.lstat()
                    continue  # Add can overwrite an existing file.
                except FileNotFoundError:
                    pass
            keys[path] = "add:" + hashlib.sha256(os.fsencode(path)).hexdigest() + ":"
        database = _event_database(state, create=capture) if keys else None
        if not database:
            return set()
        verified = set()
        with _event_writer(database) as (con, now):
            if capture:
                remaining = MAX_EVENTS - con.execute("SELECT count(*) FROM events").fetchone()[0]
            for path, prefix in keys.items():
                active, disputed = prefix + owner, prefix + "-" + owner
                receipt = "done:" + active
                if con.execute("SELECT 1 FROM events WHERE id=?", (receipt,)).fetchone():
                    verified.add(path)
                    continue
                if not capture:
                    # Release the path on the first post. Both detectors can read the proof.
                    if con.execute("UPDATE events SET id=? WHERE id=?", (receipt, active)).rowcount:
                        verified.add(path)
                    else:
                        con.execute("DELETE FROM events WHERE id=?", (disputed,))
                    continue
                if con.execute("SELECT 1 FROM events WHERE id IN (?,?)", (active, disputed)).fetchone():
                    continue
                rival = con.execute("SELECT id FROM events WHERE id GLOB ? LIMIT 1", (prefix + "*",)).fetchone()
                if rival and not rival[0].startswith(prefix + "-"):
                    con.execute("UPDATE events SET id=? WHERE id=?",
                                (prefix + "-" + rival[0][len(prefix):], rival[0]))
                if remaining > 0:
                    con.execute("INSERT INTO events VALUES (?,?)",
                                (disputed if rival else active, now + FALLOW_PRE_TTL))
                    remaining -= 1
        return verified
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        pass
    return set()


def _fallow_postimage(path: Path, limit: int):
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb", buffering=8192) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("nonregular addressed postimage")
        return _read_bounded(stream, limit), (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)


def _fallow_diff(data: dict, workspace: str, patch: str, *, additions_verified: set[Path], render=None):
    if render is None:  # Older installed detectors.
        from difflib import unified_diff as render

    root, cwd = Path(workspace), Path(data["cwd"]).resolve(strict=True)
    diffs, affected, created, images = [], [], [], {}
    total = 0
    if any(PATCH_MOVE.match(line) for line in patch.splitlines()):
        raise ValueError("unsupported move attribution")
    for operation, raw, body in _patch_blocks(patch):
        if Path(raw).suffix.lower() not in FALLOW_SUFFIXES:
            continue
        path = _fallow_path(raw, root, cwd)
        if operation == "Delete" or not path.is_file():
            raise ValueError("missing addressed postimage")
        images[path] = _fallow_postimage(path, FALLOW_MAX_BYTES - total)
        raw_after = images[path][0]
        total += len(raw_after)
        if total > FALLOW_MAX_BYTES or len(affected) >= FALLOW_MAX_PATHS or str(path) in affected:
            raise ValueError("oversized or repeated edit scope")
        after = raw_after.decode("utf-8").splitlines()
        if operation == "Add":
            if path not in additions_verified or any(not line.startswith("+") for line in body) or after != [line[1:] for line in body]:
                raise ValueError("unverified creation or changed postimage")
            before = []
            created.append(str(path))
        else:
            before = _reverse_update(after, body)
        relative = path.relative_to(root).as_posix()
        diffs.extend(render([line + "\n" for line in before], [line + "\n" for line in after],
                            fromfile="/dev/null" if operation == "Add" else "a/" + relative,
                            tofile="b/" + relative))
        affected.append(str(path))
    diff = "".join(diffs)
    if len(diff.encode("utf-8")) > FALLOW_MAX_BYTES:
        raise ValueError("oversized diff")
    return affected, created, diff, images


def _dispatch_fallow(data: dict, state: Path, event: str) -> dict | None:
    if event not in {"PreToolUse", "PostToolUse"} or data.get("tool_name") != "apply_patch":
        return None
    patch = _patch(data)
    if not patch or not _identity(data, "tool_use_id") or not _scope(data):
        return None
    has_add = "\n*** Add File:" in patch
    if event == "PreToolUse" and not has_add:
        return None
    if event == "PostToolUse" and not _tool_succeeded(data):
        return None
    if not any(Path(path).suffix.lower() in FALLOW_SUFFIXES for path in _patch_paths(patch)):
        return None
    workspace = _workspace(data, timeout=0.5)
    if not workspace:
        return None
    if event == "PreToolUse":
        _addition_claims(data, state, workspace, patch, capture=True)
        return None
    detector = _load_detector("mainframe-fallow-quality")
    if detector is None:
        return None
    import sqlite3

    unavailable = None
    try:
        additions_verified = _addition_claims(data, state, workspace, patch)
        affected, created, diff, images = _fallow_diff(
            data, workspace, patch, additions_verified=additions_verified, render=getattr(detector, "edit_diff", None),
        )
        if not affected or not diff:
            return None
        if not claim_event(data, state, "mainframe-fallow-quality:scan", ttl=30):
            return None
        result = detector.analyze(workspace, affected, diff, wholly_owned_paths=created, timeout_seconds=7)
        # The analyzer reads live files. Discard stale findings before claiming delivery.
        if result.advisory:
            for path, image in images.items():
                if path.resolve() != path or _fallow_postimage(path, len(image[0])) != image:
                    return None
        message = result.advisory or result.unavailable
        unavailable = "scanner" if result.unavailable else None
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        message = FALLOW_ATTRIBUTION_UNAVAILABLE
        unavailable = "attribution"
    if unavailable:
        data = {**data, "tool_use_id": f"fallow-unavailable:{unavailable}:{workspace}"}
    if message and claim_event(data, state, "mainframe-fallow-quality:post"):
        return _context(event, message)
    return None


def _edit_verifier(data: dict, additions=()):
    """Match the actual update against its own preimage, even on a shared path."""
    edits = {}
    try:
        for action, raw, body in _patch_blocks(_edit_patch(data, _patch(data) or "")):
            path = Path(raw).resolve()
            edits[path] = None if path in edits else (action, body)
    except (OSError, RuntimeError, ValueError):
        edits.clear()

    def matches(path, revision, source):
        entry = edits.get(path)
        if not entry or not revision:
            return False
        action, body = entry
        if action == "Delete":
            return not source.exists
        if not source.exists:
            return False
        after = source.text.splitlines()
        if action == "Add":
            return (path in additions and revision == "missing" and all(line.startswith("+") for line in body)
                    and after == [line[1:] for line in body])
        # Context-free patches can omit the initial @@.
        if body and body[0].startswith((" ", "+", "-")):
            body = ["@@", *body]
        def matches_before(lines):
            for separator in ("\n", "\r\n"):
                text = separator.join(lines)
                if any(hashlib.sha256(candidate.encode()).hexdigest() == revision
                       for candidate in (text, text + separator)):
                    return True
            return False

        try:
            return matches_before(_reverse_update(after, body, matches_before=matches_before))
        except ValueError:
            return False

    return matches


def _dispatch_quality(data: dict, state: Path, event: str) -> dict | None:
    if event == "SubagentStop" and _identity(data, "agent_id") is None:
        return None
    scope = _scope(data)
    if scope is None:
        return None
    if event in {"PreToolUse", "PostToolUse"}:
        operation = _identity(data, "tool_use_id")
        if data.get("tool_name") != "apply_patch" or operation is None:
            return None
        patch = _patch(data)
        if event == "PreToolUse":
            if patch is None:
                return None
            paths = _patch_paths(_edit_patch(data, patch))
            if not paths:
                return None
    elif event not in {"Stop", "SubagentStop"}:
        return None
    workspace = _workspace(data)
    if workspace is None:
        return None
    detector = _load_detector("mainframe-code-quality")
    if detector is None:
        return None
    detector.NATIVE_FUNCTIONS = lambda: _load_detector("function_metrics")

    if event == "PreToolUse":
        _addition_claims(data, state, workspace, patch, capture=True)
        result = detector.capture_before(
            scope, workspace, operation, paths,
            state_namespace=ADAPTER_NAMESPACE, state_root=state,
        )
        if result.advisory and claim_event(data, state, "mainframe-code-quality:pre"):
            return _context(event, result.advisory)
        return None

    if event == "PostToolUse":
        additions = _addition_claims(data, state, workspace, patch or "")
        result = detector.record_after(
            scope,
            workspace,
            operation,
            succeeded=_tool_succeeded(data),
            **({"verify_edit": _edit_verifier(data, additions)} if "verify_edit" in
               (getattr(detector.record_after, "__kwdefaults__", None) or {}) else {}),
            state_namespace=ADAPTER_NAMESPACE,
            state_root=state,
        )
        if result.advisory and claim_event(data, state, "mainframe-code-quality:post"):
            return _context(event, result.advisory)
        return None

    if event in {"Stop", "SubagentStop"}:
        result = detector.check_completion(
            scope, workspace, state_namespace=ADAPTER_NAMESPACE, state_root=state
        )
        if result.block_reason and data.get("stop_hook_active") is not True:
            return _bound_output({
                "decision": "block",
                "reason": result.block_reason,
            })
        if result.block_reason:
            detail = result.block_reason.removeprefix("Completion blocked: ")
            reason = f"MAINFRAME quality issues unresolved on recheck: {detail}"
            # A hard stop here would suppress another hook's continuation.
            return _bound_output({"systemMessage": reason})
        # Keep unresolved state without starting a repeated automatic Stop loop.
        # Stop has no non-blocking model-context channel. Protection
        # availability advice is emitted on edit events when possible and is
        # deliberately silent here instead of forcing another model turn.
    return None


def _combine_pre_shell(outputs: list[dict], event: str) -> dict | None:
    reasons: list[str] = []
    advice: list[str] = []
    for output in outputs:
        specific = output.get("hookSpecificOutput", {})
        reason = specific.get("permissionDecisionReason")
        context = specific.get("additionalContext")
        if isinstance(reason, str) and reason and reason not in reasons:
            reasons.append(reason)
        if isinstance(context, str) and context and context not in advice:
            advice.append(context)
    if not reasons and not advice:
        return None

    def join(messages, budget):
        # Short notices leave room for details in longer ones. Keep delivery order.
        remaining = budget - 2 * (len(messages) - 1)
        parts = messages.copy()
        for count, index in enumerate(sorted(range(len(parts)), key=lambda i: len(parts[i]))):
            limit = max(2, remaining // (len(parts) - count))
            if len(parts[index]) > limit:
                prefix = parts[index][:limit - 2].rstrip()
                boundary = prefix.rfind("\n")
                if event == "PostToolUse" and boundary >= limit // 2:
                    prefix = prefix[:boundary]
                parts[index] = prefix + " …"
            remaining -= len(parts[index])
        return "\n\n".join(parts)

    specific: dict[str, str] = {"hookEventName": event}
    output = {"hookSpecificOutput": specific}
    budget = MAX_MESSAGE_CHARS
    while True:
        if reasons:
            specific.update(
                permissionDecision="deny",
                permissionDecisionReason=join(reasons, budget if not advice else budget * 3 // 4),
            )
        if advice:
            specific["additionalContext"] = join(advice, budget if not reasons else budget // 4)
        if len(json.dumps(output, ensure_ascii=True, separators=(",", ":")).encode()) + 1 <= MAX_OUTPUT_BYTES:
            break
        budget = budget * 3 // 4
    return output


def _dispatch_combined(names: tuple[str, ...], state: Path, data: dict,
                       *, shell_cwd: Path | None = None) -> dict | None:
    outputs = []
    owner = None
    for name in names:
        try:
            if name == "mainframe-skill-reminder":
                prior = [item["hookSpecificOutput"] for item in outputs]
                if owner is False or any(item.get("permissionDecision") == "deny" for item in prior):
                    continue
                used = sum(len(item["additionalContext"]) + 2 for item in prior if item.get("additionalContext"))
                output = _dispatch_data(name, state, data, budget=MAX_MESSAGE_CHARS - used)
            else:
                output = _dispatch_data(name, state, data, shell_cwd=shell_cwd, grouped=True)
                if name in PRE_SHELL_HOOKS and output and output["hookSpecificOutput"].get("additionalContext"):
                    # Share one advisory receipt. Every delivery still evaluates every guard.
                    if owner is None:
                        owner = False
                        owner = claim_event(data, state, PRE_SHELL_TRANSPORT)
                    if not owner:
                        continue
        except Exception:
            continue
        if output is not None:
            outputs.append(output)
    event = data.get("hook_event_name")
    return _combine_pre_shell(outputs, event) if isinstance(event, str) else None


def _post_edit(data: dict, state: Path) -> dict | None:
    """One live owner for all channels. Never hold a shared writer during scans."""
    key = _event_key(data, POST_EDIT_TRANSPORT)
    if not key or state.is_symlink():
        return None
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = state.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        return None
    lock = state / (key[:32] + ".json.lock")
    try:
        lock.mkdir(mode=0o700, exist_ok=True)
        fd = os.open(lock, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not os.path.samestat(os.fstat(fd), lock.lstat()):
                return None
        except (BlockingIOError, FileNotFoundError):
            return None
        token = _EDIT_ROOT.set(())
        try:
            return _dispatch_combined(POST_EDIT_HOOKS, state, data)
        finally:
            _EDIT_ROOT.reset(token)
            lock.rmdir()
    finally:
        os.close(fd)


def _dispatch_checkpoint(data: dict, state: Path, event: str) -> dict | None:
    if event != "PostToolUse" or data.get("tool_name") != "apply_patch" or not _tool_succeeded(data):
        return None
    scope, operation, workspace = _scope(data), _identity(data, "tool_use_id"), _workspace(data)
    patch = _patch(data)
    if not scope or not operation or not workspace or not patch:
        return None
    lines = patch.splitlines()
    headers = _header_paths(lines)
    if not headers:
        return None
    try:
        root = Path(workspace)
        cwd = Path(data["cwd"])
        paths = []
        for raw in headers:
            path = Path(raw)
            absolute = (path if path.is_absolute() else cwd / path).resolve()
            absolute.relative_to(root)
            paths.append(absolute)
    except (OSError, RuntimeError, ValueError):
        return None
    detector = _load_detector("mainframe-commit-checkpoint")
    if detector is None:
        return None
    size = min(100_000, sum(line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
                            for line in lines))
    options = {"paths": paths} if "paths" in (getattr(detector.observe, "__kwdefaults__", None) or {}) else {}
    message = detector.observe(scope, workspace, operation, size, state_root=state, **options)
    return _context(event, message) if message else None


def _dispatch_selection(data: dict) -> dict | None:
    if data.get("hook_event_name") != "PreToolUse" or data.get("tool_name") not in SUBAGENT_TOOLS:
        return None
    args = data.get("tool_input")
    if not isinstance(args, dict):
        return None
    detector = _load_detector("mainframe-subagent-selection")
    if detector is None:
        return None
    reason = detector.decision_reason(args.get("model"), args.get("reasoning_effort"))
    # V2 defaults to full history, which rejects model overrides natively.
    fork = args.get("fork_turns", "all")
    if reason or not isinstance(fork, str) or fork.strip().lower() != "none":
        return _deny((reason + " " if reason else "") +
                     'Use fork_turns="none" with a self-contained task brief; full-history inheritance cannot accept model overrides.')
    return None


def _dispatch_data(name: str, state: Path, data: dict, *, shell_cwd: Path | None = None,
                   budget: int = MAX_MESSAGE_CHARS, grouped: bool = False) -> dict | None:
    if name not in SUPPORTED_HOOKS or (ROOT / (".disabled-" + name)).exists():
        return None
    event = data.get("hook_event_name")
    # A remote target can carry the host cwd. A recorded review has no
    # matching post event. Keep decision hooks, avoid false observations.
    remote = data.get("tool_target_is_remote") is True
    review = data.get("review_only") is True
    if remote and data.get("tool_name") == "apply_patch":
        return None
    if review and name in {"mainframe-code-quality", "mainframe-fallow-quality"}:
        return None
    if (remote or review) and name == "mainframe-skill-reminder":
        return None
    if name == "mainframe-subagent-selection":
        return _dispatch_selection(data)
    if name == "mainframe-fallow-quality":
        return _dispatch_fallow(data, state, event)
    if name == "mainframe-todo-limits":
        if event != "PreToolUse" or data.get("tool_name") != "apply_patch":
            return None
        patch = _patch(data)
        if patch is None:
            return None
        # A relative header can still address a note when cwd is inside .docs.
        # Searching the whole patch conservatively includes moves and mixed edits.
        if patch.startswith("*** Begin Patch") and ".docs" not in patch:
            cwd = _cwd(data)
            if cwd is not None and ".docs" not in cwd.parts:
                return None
        detector = _load_detector(name)
        if detector is None:
            return None
        workspace = _workspace(data)
        edit = _edit_patch(data, patch)
        reason = detector.check_patch(workspace, edit)
        # A shell patch may also address the tool cwd's own repository.
        if not reason and data.get("parent_tool_use_id") and "workspace_cwd" in data:
            local = _workspace({"cwd": data.get("cwd")})
            if local and local != workspace:
                reason = detector.check_patch(local, edit)
        return _deny(reason) if isinstance(reason, str) and reason else None
    if name == PRE_SHELL_TRANSPORT:
        return _dispatch_combined(PRE_SHELL_HOOKS, state, data, shell_cwd=shell_cwd)
    if name == PRE_EVENT_TRANSPORT:
        checks = () if (ROOT / (".disabled-" + PRE_SHELL_TRANSPORT)).exists() else PRE_SHELL_HOOKS
        return _dispatch_combined((*checks, "mainframe-skill-reminder"), state, data, shell_cwd=shell_cwd)
    if name == POST_EDIT_TRANSPORT:
        if event == "PostToolUse" and data.get("tool_name") == "apply_patch":
            return _post_edit(data, state)
        return None
    if name == "mainframe-skill-reminder":
        spawn = event == "PostToolUse" and data.get("tool_name") in SUBAGENT_TOOLS
        shell = event in {"PreToolUse", "PostToolUse"} and data.get("tool_name") == "Bash"
        if event != "SubagentStart" and not (spawn or shell):
            return None
        helper = ROOT / "skill_reminder.py"
        if not helper.is_file() or helper.is_symlink():
            return None
        spec = importlib.util.spec_from_file_location("mainframe_codex_skill_reminder", helper)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        detector = _load_detector(name)
        if detector is None:
            return None
        # A scoped /todo upgrade can leave the earlier helper beside this bridge.
        options = {"budget": budget} if "budget" in (module.advisory.__kwdefaults__ or {}) else {}
        message = module.advisory(data, state, ROOT, detector, **options)
        return _context(event, message) if message else None
    if name == "mainframe-commit-checkpoint":
        return _dispatch_checkpoint(data, state, event)
    if name == "mainframe-code-quality":
        return _dispatch_quality(data, state, event)
    if event != "PreToolUse" or data.get("tool_name") != "Bash":
        return None
    command = _command(data)
    if command is None:
        return None
    detector = _load_detector(name)
    if detector is None:
        return None
    if name == "mainframe-secret-access":
        reason = detector.decision_reason(command)
        return _deny(reason) if isinstance(reason, str) and reason else None
    if name == "mainframe-destructive-operations":
        reason = detector.context_free_decision_reason(command)
        if reason is None and shell_cwd is not None and detector.RM_HINT_RE.search(command):
            root = _workspace({"cwd": str(Path.cwd())}, timeout=0.5)
            if root is not None:
                reason = detector.decision_reason(command, str(shell_cwd), root)
        return _deny(reason) if isinstance(reason, str) and reason else None
    if name == "mainframe-commit-secrets":
        result = detector.check_context_free_metadata(command)
        if result.block_reason is None and shell_cwd is not None:
            result = detector.check_command(command, str(shell_cwd), budget_seconds=COMMIT_BUDGET_SECONDS)
        if isinstance(result.block_reason, str):
            return _deny(result.block_reason)
        message = result.advisory
    else:
        message = detector.advisory_message(command)
    if isinstance(message, str) and message and not review and (grouped or claim_event(data, state, name)):
        return _context(event, message)
    return None


def dispatch(name: str, state: Path, stream: BinaryIO, *, tool_cwd_override: bool = False) -> dict | None:
    if name not in SUPPORTED_HOOKS or (ROOT / (".disabled-" + name)).exists():
        return None
    edit = name in {POST_EDIT_TRANSPORT, *POST_EDIT_HOOKS, "mainframe-todo-limits"}
    data = _read_payload(stream, MAX_EDIT_INPUT_BYTES if edit else MAX_INPUT_BYTES)
    if data is None:
        return None
    shell_cwd = None
    if (tool_cwd_override and name in {PRE_SHELL_TRANSPORT, PRE_EVENT_TRANSPORT}
            and data.get("tool_target_is_remote") is not True
            and data.get("hook_event_name") == "PreToolUse" and data.get("tool_name") == "Bash"):
        # The reviewed host runs the callback in its fallback cwd. Only local
        # exec can override cwd in stdin. Equality also occurs for remote tools.
        candidate = _cwd(data)
        if candidate is not None and candidate != Path.cwd().resolve():
            shell_cwd = candidate
    return _dispatch_data(name, state, data, shell_cwd=shell_cwd)


def main() -> None:
    if len(sys.argv) not in (3, 4) or not sys.argv[2] or sys.argv[3:] not in ([], ["--tool-cwd-override"]):
        return
    try:
        result = dispatch(sys.argv[1], Path(sys.argv[2]), sys.stdin.buffer, tool_cwd_override=len(sys.argv) == 4)
        if result is not None:
            print(json.dumps(_bound_output(result), ensure_ascii=True, separators=(",", ":")))
    except Exception:
        return


if __name__ == "__main__":
    main()
