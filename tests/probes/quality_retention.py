"""Inspect quiescent state of a disposable registered hook profile."""
from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3
import stat


def _database(path, totals):
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
        rows = db.execute("SELECT count(*) FROM events").fetchone()[0]
        if rows > 4096:
            raise ValueError("event capacity exceeded")
        if path.name == "events.sqlite3":
            # Fallow claims have a short TTL. Their count can shrink between waves.
            totals["claims"] = rows
            return
        scopes, warned = db.execute("SELECT count(*), count(warned) FROM counters").fetchone()
        if scopes > min(rows, 128) or rows and not scopes:
            raise ValueError("invalid checkpoint scopes")
        totals.update(events=rows, scopes=scopes, warned=warned)


def _timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _quality(path, totals, delayed):
    state = json.loads(path.read_bytes())
    if not isinstance(state, dict) or state.get("version") != 1 or not all(
        isinstance(state.get(k), dict) for k in ("pending", "findings", "notices")
    ):
        raise ValueError("invalid quality receipt")
    notices = state["notices"]
    # Stop can observe an in-flight edit. The once-only notice outlives its recovery.
    if delayed and "boundary:incomplete-edit" in notices:
        if not _timestamp(notices.pop("boundary:incomplete-edit")):
            raise ValueError("invalid delayed Stop timestamp")
    for key, stamp in notices.items():
        if not re.fullmatch(r"operation:[a-f0-9]{24}", key):
            raise ValueError("unexpected quality notice or unavailable check")
        if not _timestamp(stamp):
            raise ValueError("invalid operation timestamp")
    for key, record in state["pending"].items():
        if (not re.fullmatch(r"[a-f0-9]{24}", key) or "operation:" + key in notices
                or not isinstance(record, dict) or not _timestamp(record.get("created"))
                or not isinstance(record.get("paths"), dict)):
            raise ValueError("invalid pending operation")
    if len(notices) > 512:
        raise ValueError("operation retention limit exceeded after Stop")
    totals["pending"] += len(state["pending"])
    totals["operations"] += len(notices)
    totals["receipts"] += 1


def inspect_state(root: Path, expected: int, pending: int = 0, *, delayed=False) -> dict[str, int]:
    """Read only after a wave drains. Never emit file names or receipt contents."""
    totals = dict(events=0, claims=0, scopes=0, warned=0, bytes=0, pending=0, operations=0, receipts=0)
    try:
        if root.is_symlink():
            raise ValueError("unsafe state directory")
        for path in root.iterdir() if root.exists() else ():
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("unexpected state entry or live lock")
            totals["bytes"] += info.st_size
            if path.name in ("commit-checkpoint.sqlite3", "events.sqlite3"):
                _database(path, totals)
            elif re.fullmatch(r"[a-f0-9]{32}\.json", path.name):
                _quality(path, totals, delayed)
            else:
                raise ValueError("unexpected residual file")
    except (OSError, sqlite3.Error, OverflowError) as error:
        raise ValueError("unreadable hook state") from error
    if totals["events"] != expected or totals["pending"] != pending:
        raise ValueError("checkpoint or pending count mismatch")
    # Each tracked update must produce an operation and a week-lived advisory claim.
    # The fixture stays below the operation retention limit for every lane.
    if totals["operations"] != expected or totals["claims"] < expected:
        raise ValueError("quality operation or claim count mismatch")
    return totals
