"""Thin ZCode hook transport installed beside unchanged canonical detectors.

Native event normalization and private session state live here; canonical
detector semantics remain unchanged.
Operational failure is neutral: only a positive canonical finding produces
native output.
"""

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
import signal
import stat
import subprocess
import sys
import time
from typing import BinaryIO


ROOT = Path(__file__).resolve().parent
PRE_SHELL_HOOKS = ("mainframe-secret-access", "mainframe-rg-short-replace", "mainframe-destructive-operations", "mainframe-commit-secrets")
PRE_SHELL_TRANSPORT = "mainframe-pre-shell"
PRE_EVENT_TRANSPORT = "mainframe-before-shell"
POST_EDIT_TRANSPORT = "mainframe-post-edit"
SKILL_REMINDER = "mainframe-skill-reminder"
POST_EDIT_HOOKS = ("mainframe-code-quality", "mainframe-fallow-quality", "mainframe-commit-checkpoint")
SUPPORTED_HOOKS = frozenset({*PRE_SHELL_HOOKS, PRE_SHELL_TRANSPORT, PRE_EVENT_TRANSPORT,
                             POST_EDIT_TRANSPORT, *POST_EDIT_HOOKS, "mainframe-todo-limits", SKILL_REMINDER})
MAX_INPUT_BYTES = 262_144
MAX_POST_INPUT_BYTES = 4 * 1024 * 1024
MAX_MESSAGE_CHARS = 1_600
MAX_OUTPUT_BYTES = 8_192
MAX_ROOTS = 4_096
COMMIT_BUDGET_SECONDS = 3.0
MAX_EVENTS = 4_096
EVENT_TTL = 7 * 24 * 60 * 60
MAX_ID_CHARS = 512
_MISSING = object()
# ECMAScript String.trim() whitespace and line terminators used by empty-old Edit.
EDIT_BLANK_CHARACTERS = (" \t\r\n\v\f\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
                         "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
FALLOW_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte"})
FALLOW_MAX_BYTES = 2_000_000
FALLOW_UNAVAILABLE = "Fallow unavailable (non-blocking). Native edit attribution failed. Review the TS/JS edit manually."


def _native_value(data: dict, snake: str, camel: str):
    """Return one documented alias, rejecting conflicting duplicate fields."""
    first = data.get(snake, _MISSING)
    second = data.get(camel, _MISSING)
    if first is not _MISSING and second is not _MISSING and first != second:
        return _MISSING
    return second if first is _MISSING else first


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


def _valid_id(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= MAX_ID_CHARS and value.isprintable() and bool(value.strip())


def _event_identity(data: dict) -> tuple[str, str] | None:
    scope = _native_value(data, "session_id", "sessionId")
    operations = [data[key] for key in ("tool_use_id", "toolUseId", "toolCallId") if key in data]
    if not operations or any(value != operations[0] for value in operations):
        return None
    operation = operations[0]
    if not _valid_id(scope) or not _valid_id(operation):
        return None
    return scope, operation


def _private_database(state: Path) -> Path | None:
    """Validate private ownership before opening bounded correctness state."""
    if state.is_symlink():
        return None
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = state.stat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        return None

    database = state / "events.sqlite3"
    # Opening and closing an existing DB outside SQLite can drop another thread's POSIX locks.
    try:
        os.close(os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass
    info = database.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.getuid() or info.st_mode & 0o077):
        return None
    return database


def claim_event(data: dict, state: Path, kind: str, *, ttl: int = EVENT_TTL) -> bool:
    """Atomically claim one advisory delivery for a real native event."""
    identity = _event_identity(data)
    if identity is None or not isinstance(kind, str) or not kind:
        return False
    return _claim(state, kind, *identity, ttl)


def _claim(state: Path, kind: str, scope: str, operation: str, ttl: int) -> bool:
    database = _private_database(state)
    if not database:
        return False
    key = hashlib.sha256(
        ("zcode\0" + kind + "\0" + scope + "\0" + operation).encode()
    ).hexdigest()
    import sqlite3

    with closing(sqlite3.connect(database, timeout=0.75)) as connection, connection:
        _begin_write(connection)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, expires REAL)"
        )
        now = time.time()
        connection.execute("DELETE FROM events WHERE expires <= ?", (now,))
        if connection.execute(
            "SELECT 1 FROM events WHERE id = ?", (key,)
        ).fetchone():
            return False
        if connection.execute("SELECT count(*) FROM events").fetchone()[0] >= MAX_EVENTS:
            return False
        connection.execute("INSERT INTO events VALUES (?, ?)", (key, now + ttl))
    return True


def _cwd(data: dict) -> str | None:
    value = data.get("cwd")
    if not isinstance(value, str) or not value or len(value) > 4096:
        return None
    path = Path(value)
    if not path.is_absolute() or not path.is_dir():
        return None
    return str(path.resolve())


def session_root(data: dict, state: Path, *, capture: bool = False) -> str | None:
    """Keep only a root delivered by a verified native session event."""
    scope = _native_value(data, "session_id", "sessionId")
    if not isinstance(scope, str) or not 0 < len(scope) <= MAX_ID_CHARS or not scope.isprintable() or not scope.strip():
        return None
    root = _cwd(data) if capture else None
    if capture and (
        # Compact uses the mutable working directory, not the session root.
        data.get("source") not in {"startup", "clear", "resume", "fork"}
        or root is None
    ):
        return None
    if not capture and not (state / "events.sqlite3").exists():
        return None
    database = _private_database(state)
    if not database:
        return None
    key = hashlib.sha256(("zcode\0session-root\0" + scope).encode()).hexdigest()
    import sqlite3

    with closing(sqlite3.connect(database, timeout=0.75)) as connection, connection:
        if not capture:
            # Frequent shell calls need no writer until the retained root ages.
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='roots'").fetchone():
                return None
            current = connection.execute("SELECT root, expires FROM roots WHERE id=?", (key,)).fetchone()
            if not current:
                return None
            if current[1] > time.time() + EVENT_TTL / 2:
                return current[0]
        _begin_write(connection)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS roots (id TEXT PRIMARY KEY, root TEXT, expires REAL)"
        )
        now = time.time()
        connection.execute("DELETE FROM roots WHERE expires <= ?", (now,))
        existing = connection.execute("SELECT root FROM roots WHERE id = ?", (key,)).fetchone()
        if capture:
            # A verified native lifecycle event may replace an earlier capture;
            # a shell event's mutable cwd never may.
            if existing:
                connection.execute(
                    "UPDATE roots SET root = ?, expires = ? WHERE id = ?",
                    (root, now + EVENT_TTL, key),
                )
                return root
            if connection.execute("SELECT count(*) FROM roots").fetchone()[0] >= MAX_ROOTS:
                return None
            connection.execute("INSERT INTO roots VALUES (?, ?, ?)", (key, root, now + EVENT_TTL))
            return root
        if existing:
            connection.execute("UPDATE roots SET expires = ? WHERE id = ?", (now + EVENT_TTL, key))
            return existing[0]
        return None


def _load_detector(name: str):
    path = ROOT / "detectors" / (name + ".py")
    if not path.is_file() or path.is_symlink():
        return None
    module_name = "mainframe_zcode_detector_" + name.replace("-", "_")
    specification = importlib.util.spec_from_file_location(module_name, path)
    if specification is None or specification.loader is None:
        return None
    module = importlib.util.module_from_spec(specification)
    sys.modules[module_name] = module
    specification.loader.exec_module(module)
    return module


@contextmanager
def _commit_budget(detector):
    """Bound the scan even when a scoped bridge update retains an older detector."""
    def expired(signum, frame):
        raise detector.InspectionUnavailable("native_time_budget")

    previous_handler = signal.getsignal(signal.SIGALRM)
    started = time.monotonic()
    signal.signal(signal.SIGALRM, expired)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, COMMIT_BUDGET_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0]:
            remaining = max(0.000001, previous_timer[0] - (time.monotonic() - started))
            signal.setitimer(signal.ITIMER_REAL, remaining, previous_timer[1])


def _native_output(event: str, field: str, message: str) -> dict:
    specific = {
        "hookEventName": event,
        field: message[:MAX_MESSAGE_CHARS],
    }
    if field == "permissionDecisionReason":
        specific["permissionDecision"] = "deny"
    output = {"hookSpecificOutput": specific}
    # ensure_ascii expands supplementary Unicode to twelve bytes per character.
    # Bound the complete serialized object (including print's newline), not text.
    while len(_serialize(output).encode("utf-8")) + 1 > MAX_OUTPUT_BYTES:
        specific[field] = specific[field][:len(specific[field]) // 2]
    return output


def _stop_block(message: str) -> dict:
    output = {"decision": "block", "reason": message[:MAX_MESSAGE_CHARS]}
    while len(_serialize(output).encode("utf-8")) + 1 > MAX_OUTPUT_BYTES:
        output["reason"] = output["reason"][:len(output["reason"]) // 2]
    return output


def _serialize(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":"))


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
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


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


def _project_root(cwd: str) -> str:
    marker = _root_marker(cwd)
    if marker and _EDIT_ROOT.get() == marker:
        return str(cwd)
    try:
        result = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            root = str(Path(result.stdout.strip()).resolve())
            if marker and root == str(cwd):
                _EDIT_ROOT.set(marker)
            return root
    except (OSError, RuntimeError, subprocess.SubprocessError):
        pass
    return cwd


def _edit_paths(data: dict, cwd: str) -> list[str]:
    tool_input = _native_value(data, "tool_input", "toolInput")
    if not isinstance(tool_input, dict):
        return []
    values = [tool_input[key] for key in ("file_path", "filePath", "path") if key in tool_input]
    if not values or any(value != values[0] for value in values):
        return []
    value = values[0]
    if not isinstance(value, str) or not value:
        return []
    path = Path(value)
    return [str(path if path.is_absolute() else Path(cwd) / path)]


def _addressed_path(raw, root):
    """Allow a workspace alias, never a link or traversal inside that workspace."""
    path = Path(raw)
    if ".." in path.parts:
        raise ValueError("unsafe addressed path")
    resolved = path.resolve()
    if path.is_relative_to(root):
        if resolved != path:
            raise ValueError("unsafe addressed path")
        return path
    relative = resolved.relative_to(root)
    depth = len(relative.parts)
    if (not depth or depth >= len(path.parts) or path.parts[-depth:] != relative.parts
            or path.parents[depth - 1].resolve() != root):
        raise ValueError("unsafe addressed path")
    return resolved


def _edit_verifier(data, cwd, workspace, tool):
    def matches(path, revision, source):
        paths = _edit_paths(data, cwd)
        if not source.exists or not paths:
            return False
        if tool == "Write":
            root = Path(workspace)
            if _addressed_path(paths[0], root) != path:
                return False
            inputs = _native_value(data, "tool_input", "toolInput")
            response = _native_value(data, "tool_response", "toolResponse")
            if isinstance(response, dict):
                if "filePath" in response and _addressed_path(Path(cwd) / response["filePath"], root) != path:
                    return False
                if response.get("content", source.text) != source.text:
                    return False
                if "originalFile" in response:
                    original = response["originalFile"]
                    if original is not None and not isinstance(original, str):
                        return False
                    prior = "missing" if original is None else hashlib.sha256(original.encode()).hexdigest()
                    if prior != revision:
                        return False
            return source.text == inputs.get("content")
        target, before, after, _, _ = _edit_images(data, cwd, workspace, tool)
        if target != path or source.text != after:
            return False
        if revision == "missing":
            inputs = _native_value(data, "tool_input", "toolInput")
            return before == "" and inputs.get("old_string") == "" and inputs.get("new_string") == after
        return hashlib.sha256(before.encode()).hexdigest() == revision
    return matches


def _unattributed_edit(data):
    response = _native_value(data, "tool_response", "toolResponse")
    if response is _MISSING and "tool_response" in data and "toolResponse" in data:
        return True
    return isinstance(response, dict) and any(response.get(key) is True for key in
                                              ("userModified", "isError", "is_error", "error"))


def _quality_dispatch(data: dict, state: Path, event: str) -> dict | None:
    if event == "Stop" and _native_value(data, "stop_hook_active", "stopHookActive") is True:
        return None
    cwd = _cwd(data)
    scope = _native_value(data, "session_id", "sessionId")
    tool = _native_value(data, "tool_name", "toolName")
    if cwd is None or not isinstance(scope, str) or not 0 < len(scope) <= MAX_ID_CHARS or not scope.isprintable() or not scope.strip():
        return None
    if event in {"PreToolUse", "PostToolUse", "PostToolUseFailure"}:
        identity = _event_identity(data)
        if tool not in {"Write", "Edit"} or identity is None:
            return None
        if event == "PreToolUse":
            paths = _edit_paths(data, cwd)
            if not paths:
                return None
    elif event != "Stop":
        return None
    detector = _load_detector("mainframe-code-quality")
    if detector is None:
        return None
    detector.NATIVE_FUNCTIONS = lambda: _load_detector("function_metrics")
    workspace = _project_root(cwd)

    if event == "PreToolUse":
        result = detector.capture_before(
            scope,
            workspace,
            identity[1],
            paths,
            state_namespace="mainframe-zcode-v2",
            state_root=state,
        )
        if result.advisory and claim_event(data, state, "mainframe-code-quality:pre"):
            return _native_output(event, "additionalContext", result.advisory)
        return None

    if event in {"PostToolUse", "PostToolUseFailure"}:
        result = detector.record_after(
            scope,
            workspace,
            identity[1],
            succeeded=event == "PostToolUse" and not _unattributed_edit(data),
            **({"verify_edit": _edit_verifier(data, cwd, workspace, tool)} if "verify_edit" in
               (getattr(detector.record_after, "__kwdefaults__", None) or {}) else {}),
            state_namespace="mainframe-zcode-v2",
            state_root=state,
        )
        if result.advisory and claim_event(data, state, "mainframe-code-quality:post"):
            return _native_output(event, "additionalContext", result.advisory)
        return None

    if event == "Stop":
        result = detector.check_completion(
            scope, workspace, state_namespace="mainframe-zcode-v2", state_root=state
        )
        if result.block_reason:
            return _stop_block(result.block_reason)
        # Stop advice is not visible to the responsible model unless it forces
        # another turn. Keep advisory-only results silent at this event.
    return None


def _deletion_match(before: str, old: str) -> str:
    # Native Edit removes the following line break with an empty replacement.
    return old + "\n" if not old.endswith("\n") and old + "\n" in before else old


def _todo_dispatch(data: dict, event: str) -> dict | None:
    if event != "PreToolUse":
        return None
    tool = _native_value(data, "tool_name", "toolName")
    inputs = _native_value(data, "tool_input", "toolInput")
    cwd = _cwd(data)
    if tool not in {"Write", "Edit"} or not isinstance(inputs, dict) or cwd is None:
        return None
    paths = _edit_paths(data, cwd)
    if not paths or ".docs" not in Path(paths[0]).parts:
        return None
    detector = _load_detector("mainframe-todo-limits")
    if detector is None:
        return None
    workspace = _project_root(cwd)
    if tool == "Write":
        content = inputs.get("content")
        if not isinstance(content, str):
            return None
        reason = detector.check_write(workspace, paths[0], content)
    else:
        old, new = inputs.get("old_string"), inputs.get("new_string")
        replace_all = inputs.get("replace_all", False)
        if not isinstance(old, str) or not isinstance(new, str) or not isinstance(replace_all, bool):
            return None
        if old:
            options = {"deletion_match": _deletion_match} if "deletion_match" in (
                getattr(detector.check_edit, "__kwdefaults__", None) or {}) else {}
            reason = detector.check_edit(workspace, paths[0], old, new, replace_all=replace_all, **options)
        else:
            reason = detector.check_edit(workspace, paths[0], old, new, blank_characters=EDIT_BLANK_CHARACTERS)
    return (_native_output(event, "permissionDecisionReason", reason)
            if isinstance(reason, str) and reason else None)


def _edit_images(data: dict, cwd: str, workspace: str, tool: str):
    paths = _edit_paths(data, cwd)
    root = Path(workspace)
    path = _addressed_path(paths[0], root)
    response = _native_value(data, "tool_response", "toolResponse")
    if not isinstance(response, dict) or response.get("userModified") is True:
        raise ValueError("unattributed native result")
    response_path = response.get("filePath")
    if not isinstance(response_path, str):
        raise ValueError("missing result path")
    if _addressed_path(Path(cwd) / response_path, root) != path:
        raise ValueError("conflicting result path")
    original = response.get("originalFile", _MISSING)
    wholly_owned = []
    created = tool == "Write" and response.get("type") == "create"
    if tool == "Write":
        after = response.get("content")
        kind = response.get("type")
        if (kind not in {"create", "update"} or not isinstance(after, str)
                or (kind == "create" and original is not None)
                or (kind == "update" and not isinstance(original, str))):
            raise ValueError("missing Write postimage")
        before = original or ""
        wholly_owned = [str(path)]
    else:
        old, new, replace_all = response.get("oldString"), response.get("newString"), response.get("replaceAll")
        if not (isinstance(original, str) and isinstance(old, str)
                and isinstance(new, str) and isinstance(replace_all, bool)):
            raise ValueError("missing Edit response")
        before = original
        if old:
            if old not in before or (not replace_all and before.count(old) != 1):
                raise ValueError("ambiguous Edit response")
            matched = _deletion_match(before, old) if not new else old
            count = before.count(matched) if replace_all else 1
            before_bytes = len(before.encode("utf-8"))
            after_bytes = before_bytes + count * (len(new.encode("utf-8")) - len(matched.encode("utf-8")))
            if before_bytes + after_bytes > FALLOW_MAX_BYTES:
                raise ValueError("oversized native edit")
            after = before.replace(matched, new, -1 if replace_all else 1)
            # The exact UTF-8 size was checked before expanding the replacement.
            return path, before, after, created, wholly_owned
        else:
            if before.strip(EDIT_BLANK_CHARACTERS):
                raise ValueError("empty-old Edit did not address a blank file")
            after = new
            wholly_owned = [str(path)]
    if len(before.encode("utf-8")) + len(after.encode("utf-8")) > FALLOW_MAX_BYTES:
        raise ValueError("oversized native edit")
    return path, before, after, created, wholly_owned


def _fallow_postimage(path: Path, limit: int):
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb", buffering=8192) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("nonregular addressed postimage")
        return _read_bounded(stream, limit), (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)


def _fallow_diff(data: dict, cwd: str, workspace: str, tool: str, *, render=None):
    if render is None:  # Older installed detectors.
        from difflib import unified_diff as render

    root = Path(workspace)
    path, before, after, created, wholly_owned = _edit_images(data, cwd, workspace, tool)
    observed = _fallow_postimage(path, FALLOW_MAX_BYTES)
    if observed[0] != after.encode("utf-8"):
        raise ValueError("addressed postimage changed")
    relative = path.relative_to(root).as_posix()
    diff = "".join(render([line + "\n" for line in before.splitlines()], [line + "\n" for line in after.splitlines()],
                          fromfile="/dev/null" if created else "a/" + relative,
                          tofile="b/" + relative))
    if len(diff.encode("utf-8")) > FALLOW_MAX_BYTES:
        raise ValueError("oversized edit diff")
    return [str(path)], wholly_owned, diff, {path: observed}


def _fallow_dispatch(data: dict, state: Path, event: str) -> dict | None:
    tool = _native_value(data, "tool_name", "toolName")
    cwd = _cwd(data)
    if (event != "PostToolUse" or tool not in {"Write", "Edit"} or cwd is None
            or _event_identity(data) is None or _unattributed_edit(data)):
        return None
    paths = _edit_paths(data, cwd)
    if not paths or Path(paths[0]).suffix.lower() not in FALLOW_SUFFIXES:
        return None
    detector = _load_detector("mainframe-fallow-quality")
    if detector is None:
        return None
    workspace = _project_root(cwd)
    try:
        affected, owned, diff, images = _fallow_diff(
            data, cwd, workspace, tool, render=getattr(detector, "edit_diff", None),
        )
        if not diff:
            return None
        if not claim_event(data, state, "mainframe-fallow-quality:scan", ttl=30):
            return None
        result = detector.analyze(workspace, affected, diff, wholly_owned_paths=owned, timeout_seconds=7)
        # The analyzer reads live files. Discard stale findings before claiming delivery.
        if result.advisory:
            for path, image in images.items():
                if path.resolve() != path or _fallow_postimage(path, len(image[0])) != image:
                    return None
        message = result.advisory or result.unavailable
        unavailable = "scanner" if not result.advisory and result.unavailable else None
    except (OSError, ValueError, RuntimeError, UnicodeError):
        message = FALLOW_UNAVAILABLE
        unavailable = "attribution"
    claim_data = data
    if unavailable:
        claim_data = {key: value for key, value in data.items()
                      if key not in {"tool_use_id", "toolUseId", "toolCallId"}}
        identity = f"fallow-unavailable:{unavailable}:{workspace}"
        claim_data["tool_use_id"] = (identity if len(identity) <= MAX_ID_CHARS else
                                     "fallow-unavailable:" + hashlib.sha256(identity.encode()).hexdigest())
    return (_native_output(event, "additionalContext", message)
            if message and claim_event(claim_data, state, "mainframe-fallow-quality:post") else None)


def _combine_pre_shell(outputs: list[dict], event: str) -> dict | None:
    reasons = []
    advice = []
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
    specific = {"hookEventName": event}
    output = {"hookSpecificOutput": specific}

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

    budget = MAX_MESSAGE_CHARS
    while True:
        if reasons:
            specific.update(permissionDecision="deny", permissionDecisionReason=join(
                reasons, budget if not advice else budget * 3 // 4))
        if advice:
            specific["additionalContext"] = join(advice, budget if not reasons else budget // 4)
        if len(_serialize(output).encode("utf-8")) + 1 <= MAX_OUTPUT_BYTES:
            break
        budget = budget * 3 // 4
    return output


def _dispatch_composite(names: tuple[str, ...], data: dict, state: Path) -> list[dict]:
    outputs = []
    owner = None
    for name in names:
        try:
            if name in PRE_SHELL_HOOKS:
                output = _dispatch_data(name, state, data, grouped=True)
                if output and output["hookSpecificOutput"].get("additionalContext"):
                    if owner is None:
                        owner = claim_event(data, state, PRE_SHELL_TRANSPORT)
                    if not owner:
                        continue
            else:
                output = _dispatch_data(name, state, data)
            if output is not None:
                outputs.append(output)
        except Exception:
            continue
    return outputs


def _combine_post_edit(outputs: list[dict]) -> dict | None:
    # Post-edit can advise only. Never propagate a decision from a detector.
    advice = [{"hookSpecificOutput": {"additionalContext": item.get("hookSpecificOutput", {}).get("additionalContext")}}
              for item in outputs]
    return _combine_pre_shell(advice, "PostToolUse")


def _post_edit(data: dict, state: Path) -> dict | None:
    """One live owner for all channels. Never hold a shared writer during scans."""
    identity = _event_identity(data)
    key = hashlib.sha256("\0".join((POST_EDIT_TRANSPORT, *identity)).encode()).hexdigest() if identity else None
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
            return _combine_post_edit(_dispatch_composite(POST_EDIT_HOOKS, data, state))
        finally:
            _EDIT_ROOT.reset(token)
            lock.rmdir()
    finally:
        os.close(fd)


def _dispatch_checkpoint(data: dict, state: Path, event: str) -> dict | None:
    if event != "PostToolUse" or _native_value(data, "tool_name", "toolName") not in {"Write", "Edit"}:
        return None
    cwd, identity = _cwd(data), _event_identity(data)
    inputs = _native_value(data, "tool_input", "toolInput")
    if _unattributed_edit(data):
        return None
    if cwd is None or identity is None or not isinstance(inputs, dict) or not _edit_paths(data, cwd):
        return None
    try:
        paths = _edit_paths(data, cwd)
        root = Path(_project_root(cwd))
        for path in paths:
            Path(path).resolve().relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None
    detector = _load_detector("mainframe-commit-checkpoint")
    if detector is None:
        return None
    size = detector.text_lines(*(inputs.get(key, "") for key in ("content", "old_string", "new_string")))
    options = {"paths": paths} if "paths" in (getattr(detector.observe, "__kwdefaults__", None) or {}) else {}
    message = detector.observe(identity[0], cwd, identity[1], size, state_root=state, **options)
    return _native_output(event, "additionalContext", message) if message else None


def _delegation_advice(data: dict, state: Path, event: str) -> dict | None:
    if event != "PostToolUse" or _native_value(data, "tool_name", "toolName") not in ("Agent", "Task"):
        return None
    result = _native_value(data, "tool_response", "toolResponse")
    if not isinstance(result, dict) or result.get("status") not in ("async_launched", "completed"):
        return None
    if (not _valid_id(result.get("agentId")) or result.get("isError") or result.get("is_error")
            or result.get("error") or not isinstance(_native_value(data, "tool_input", "toolInput"), dict)):
        return None
    identity = _event_identity(data)
    turn = _native_value(data, "turn_id", "turnId")
    if not identity or not _valid_id(turn):
        return None
    message = getattr(_load_detector(SKILL_REMINDER), "DELEGATION_ADVICE", None)
    # Sibling calls have different tool IDs but share the initiating session and turn.
    if not message or not _claim(state, "delegation", identity[0], turn, EVENT_TTL):
        return None
    return _native_output(event, "additionalContext", message)


def _dispatch_data(name: str, state: Path, data: dict, *, grouped=False) -> dict | None:
    if name not in SUPPORTED_HOOKS or (ROOT / (".disabled-" + name)).exists():
        return None
    event = _native_value(data, "hook_event_name", "hookEventName")
    if name == SKILL_REMINDER:
        return _delegation_advice(data, state, event)
    if name == "mainframe-fallow-quality":
        return _fallow_dispatch(data, state, event)
    if name == "mainframe-todo-limits":
        return _todo_dispatch(data, event)
    if name == PRE_EVENT_TRANSPORT:
        return _dispatch_data(PRE_SHELL_TRANSPORT, state, data)
    if name == PRE_SHELL_TRANSPORT:
        outputs = _dispatch_composite(PRE_SHELL_HOOKS, data, state)
        return _combine_pre_shell(outputs, event) if isinstance(event, str) else None
    if name == POST_EDIT_TRANSPORT:
        if event != "PostToolUse" or _native_value(data, "tool_name", "toolName") not in {"Write", "Edit"}:
            return None
        return _post_edit(data, state)
    if name == "mainframe-destructive-operations" and event == "SessionStart":
        session_root(data, state, capture=True)
        return None
    if name == "mainframe-commit-checkpoint":
        return _dispatch_checkpoint(data, state, event)
    if name == "mainframe-code-quality":
        return _quality_dispatch(data, state, event)
    if event != "PreToolUse":
        return None
    if _native_value(data, "tool_name", "toolName") != "Bash":
        return None
    tool_input = _native_value(data, "tool_input", "toolInput")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if not isinstance(command, str):
        return None

    detector = _load_detector(name)
    if detector is None:
        return None
    if name == "mainframe-secret-access":
        reason = detector.decision_reason(command)
        if isinstance(reason, str) and reason:
            return _native_output(event, "permissionDecisionReason", reason)
        return None

    if name == "mainframe-destructive-operations":
        reason = detector.context_free_decision_reason(command)
        if isinstance(reason, str) and reason:
            return _native_output(event, "permissionDecisionReason", reason)
        cwd = _cwd(data)
        root = session_root(data, state) if cwd else None
        reason = detector.decision_reason(command, cwd, root) if root else None
        return (_native_output(event, "permissionDecisionReason", reason)
                if isinstance(reason, str) and reason else None)
    if name == "mainframe-commit-secrets":
        cwd = _cwd(data)
        if cwd is None:
            return None
        with _commit_budget(detector):
            result = detector.check_command(command, cwd)
        if isinstance(result.block_reason, str) and result.block_reason:
            return _native_output(event, "permissionDecisionReason", result.block_reason)
        message = result.advisory
    else:
        message = detector.advisory_message(command)
    if not isinstance(message, str) or not message:
        return None
    if not grouped and not claim_event(data, state, name):
        return None
    return _native_output(event, "additionalContext", message)


def dispatch(name: str, state: Path, stream: BinaryIO) -> dict | None:
    """Return one native decision/context object, or the neutral result."""
    if name not in SUPPORTED_HOOKS or (ROOT / (".disabled-" + name)).exists():
        return None
    # ZCode includes both aliases of the complete edit or foreground agent result.
    large_payload = name in {POST_EDIT_TRANSPORT, *POST_EDIT_HOOKS, "mainframe-todo-limits", SKILL_REMINDER}
    data = _read_payload(stream, MAX_POST_INPUT_BYTES if large_payload else MAX_INPUT_BYTES)
    if data is None:
        return None
    return _dispatch_data(name, state, data)


def main() -> None:
    if len(sys.argv) != 3 or not sys.argv[2]:
        return
    try:
        payload = dispatch(sys.argv[1], Path(sys.argv[2]), sys.stdin.buffer)
        if payload is not None:
            # Bound message fields before serialization. Never truncate JSON.
            print(_serialize(payload))
    except Exception:
        # Failure is neutral, never a denial or evidence that the action is clean.
        return


if __name__ == "__main__":
    main()
