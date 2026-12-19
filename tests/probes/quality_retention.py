"""Inspect quiescent state of a disposable registered hook profile."""
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import stat


def scan_claims(root, product, payloads):
    """Read each short-lived claim immediately after PostToolUse, before replay."""
    from installer import codex_hook

    kind = "mainframe-fallow-quality:scan"
    expected = set()
    for data in payloads:
        if product == "codex":
            expected.add(codex_hook._event_key(data, kind))
        else:
            parts = ("zcode", kind, data["session_id"], data["tool_use_id"])
            expected.add(hashlib.sha256("\0".join(parts).encode()).hexdigest())
    path = root / "events.sqlite3"
    if root.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("missing or unsafe events database")
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
        if len(expected) != len(payloads) or not all(
            db.execute("SELECT 1 FROM events WHERE id = ?", (key,)).fetchone() for key in expected
        ):
            raise ValueError(f"{product} missing Fallow scan claim")
    return len(expected)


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


def _quality(path, totals, delayed, expect_pending):
    state = json.loads(path.read_bytes())
    if not isinstance(state, dict) or state.get("version") != 1 or not all(
        isinstance(state.get(k), dict) for k in ("pending", "findings", "notices")
    ):
        raise ValueError("invalid quality receipt")
    if state["findings"]:
        raise ValueError("blocking findings in advisory-only fixture")
    if len(state["pending"]) != int(expect_pending):
        raise ValueError("wrong number of pending edits in one lane")
    notices = state["notices"]
    # Both bridges silence Stop advice but the once-only receipt survives recovery.
    if delayed and not _timestamp(notices.pop("boundary:incomplete-edit", None)):
        raise ValueError("missing or invalid delayed Stop receipt")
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
    return len(notices)


def inspect_state(root: Path, expected: int, pending: int = 0, *, delayed=False) -> dict[str, int]:
    """Read only after a wave drains. Never emit file names or receipt contents."""
    totals = dict(events=0, claims=0, scopes=0, warned=0, bytes=0, pending=0, operations=0, receipts=0)
    counts = set()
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
                counts.add(_quality(path, totals, delayed, pending > 0))
            else:
                raise ValueError("unexpected residual file")
    except (OSError, sqlite3.Error, OverflowError) as error:
        raise ValueError("unreadable hook state") from error
    lanes = pending or totals["scopes"]
    if totals["events"] != expected or totals["receipts"] != lanes:
        raise ValueError("checkpoint or receipt count mismatch")
    # Each tracked update must produce an operation and a week-lived advisory claim.
    # The fixture stays below the operation retention limit for every lane.
    if len(counts) > 1 or totals["operations"] != expected or totals["claims"] < expected:
        raise ValueError("quality operation or claim count mismatch")
    return totals
