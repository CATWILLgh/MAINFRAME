"""One-shot coalescing for small, independently attributable scanner inputs.

Only FIFO names exist on disk. A peer can take a request by unlinking its
ready FIFO after opening the reply writer. A lost race, short I/O, abandoned
writer or invalid batch returns control to the original single-file scan.
"""
from contextlib import ExitStack, contextmanager, suppress
import fcntl
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import select
import stat
import time


MAX_INPUT = 8192
MAX_FILES = 8
MAX_CALLBACKS = 16
MAX_REPLY = 16384
WINDOW = 0.028
BATCH_TIME = 2.0
RESERVE = 2.85
_NAME = re.compile(r"[0-9a-f]{64}\.[0-9a-f]{32}\.(in|ready|out)")


def _identity(workspace, tool, profile):
    info = os.stat(tool)
    if not os.path.isabs(tool) or not stat.S_ISREG(info.st_mode):
        raise ValueError("unverified launcher")
    # Runtime search paths and pinned launcher selection can differ even
    # when the outer executable is the same.
    runtime = [os.environ.get(name) for name in (
        "PATH", "HOME", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "NODE_OPTIONS",
        "SEMGREP_CORE_BIN",
    )]
    key = [str(workspace), __file__, runtime, tool, info.st_dev, info.st_ino, info.st_size,
           info.st_mtime_ns, info.st_ctime_ns, profile]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def _remove(path):
    with suppress(OSError):
        path.unlink()


def _open(path, flags):
    info = path.lstat()
    if not stat.S_ISFIFO(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError
    fd = os.open(path, flags | os.O_NONBLOCK | os.O_NOFOLLOW)
    if not os.path.samestat(info, os.fstat(fd)):
        os.close(fd)
        raise PermissionError
    return fd


def _pipe(stack, path):
    os.mkfifo(path, 0o600)
    stack.callback(_remove, path)
    reader = _open(path, os.O_RDONLY)
    stack.callback(os.close, reader)
    return reader


@contextmanager
def _directory(state):
    folder = state / "scan-peers-v1"
    for path in (state, folder):
        if path == folder:
            path.mkdir(mode=0o700, exist_ok=True)
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError
    try:
        yield folder
    finally:
        with suppress(OSError):
            folder.rmdir()


def _take(ready, stack):
    # Open only kernel pipes. Keep the writer alive through the analyzer so
    # a crashed leader immediately wakes any follower waiting for its reply.
    source = _open(ready, os.O_RDONLY)
    try:
        writer = _open(ready.with_suffix(".out"), os.O_WRONLY)
        try:
            ready.unlink()
            data = os.read(source, MAX_INPUT + 1)
            if not 0 < len(data) <= MAX_INPUT:
                raise ValueError
            text = data.decode()
        except BaseException:
            os.close(writer)
            raise
        stack.callback(os.close, writer)
        return text, writer
    finally:
        os.close(source)


def _claim(ready, key, stack, targets, cutoff):
    # Serialize election only. Bound contention and never hold this lock
    # while waiting for results, a scanner slot or an analyzer.
    fd = os.open(ready.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for attempt in range(21):
            if not ready.exists():
                return None
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = cutoff - time.monotonic()
                if attempt == 20 or remaining <= 0:
                    # Race _take's unlink atomically. Once we fall back,
                    # no later leader should launch another scan for us.
                    try:
                        ready.unlink()
                    except FileNotFoundError:
                        return None
                    raise
                time.sleep(min(0.002, remaining))
        try:
            ready.unlink()
        except FileNotFoundError:
            return None  # Another callback owns this request.
        # A descheduled leader must leave younger requests for the next group.
        if time.monotonic() >= cutoff:
            return []
        peers = []
        stale = time.time() - 60
        with os.scandir(ready.parent) as entries:
            for i, entry in enumerate(islice(entries, 256)):
                candidate = entry.name.startswith(key + ".") and entry.name.endswith(".ready")
                if (not candidate and i >= 8) or not _NAME.fullmatch(entry.name):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if not stat.S_ISFIFO(info.st_mode) or info.st_uid != os.getuid():
                        continue
                    if info.st_mtime < stale:
                        _remove(Path(entry))
                    elif candidate:
                        if time.monotonic() >= cutoff:
                            break
                        item, writer = _take(Path(entry), stack)
                        peers.append((item, writer))
                        targets.setdefault(item, len(targets))
                        # Leave further requests available for another leader.
                        if len(targets) == MAX_FILES or len(peers) == MAX_CALLBACKS - 1:
                            break
                except (OSError, ValueError):
                    continue
        return peers
    finally:
        os.close(fd)


def _stamp(data, result):
    return hashlib.sha256(data).digest() + len(result).to_bytes(4, "big") + result


def _receive(fd, data, deadline):
    remaining = deadline - time.monotonic()
    # A reply may already be buffered when the follower gets CPU again.
    # Inside the fallback reserve, poll once without waiting.
    if remaining <= 0:
        return None
    wait = max(0, remaining - RESERVE)
    if not select.select([fd], [], [], wait)[0]:
        # A writer can finish after the kernel timeout but before this
        # caller resumes. Never extend the wait or accept an expired reply.
        if not wait or time.monotonic() >= deadline or not select.select([fd], [], [], 0)[0]:
            return None
    packet = os.read(fd, MAX_REPLY + 37)
    result = packet[36:]
    return result if 0 < len(result) <= MAX_REPLY and packet == _stamp(data, result) else None


def _exchange(folder, key, text, data, deadline, submit):
    name = folder / (key + "." + os.urandom(16).hex())
    source, ready = Path(str(name) + ".in"), Path(str(name) + ".ready")
    with ExitStack() as stack:
        output = _pipe(stack, Path(str(name) + ".out"))
        _pipe(stack, source)
        writer = _open(source, os.O_WRONLY)
        try:
            if os.write(writer, data) != len(data):
                return None
        finally:
            os.close(writer)
        source.rename(ready)
        stack.callback(_remove, ready)
        cutoff = deadline - RESERVE - 0.25
        remaining = cutoff - time.monotonic()
        if remaining > 0:
            time.sleep(min(WINDOW, remaining))
        # Only exact matches inside the same tool, rule and workspace profile.
        targets = {text: 0}
        peers = _claim(ready, key, stack, targets, cutoff)
        if peers is None:
            return _receive(output, data, deadline)
        if not peers or time.monotonic() >= cutoff:
            return None
        results = submit(list(targets))
        if len(results) != len(targets) or not all(isinstance(r, bytes) for r in results):
            return None
        for item, fd in peers:
            result = results[targets[item]]
            if 0 < len(result) <= MAX_REPLY:
                with suppress(OSError):
                    os.write(fd, _stamp(item.encode(), result))
        return results[0]


def exchange(scope, deadline, tool, profile, text, submit):
    if not scope or not deadline or not text or len(text) > MAX_INPUT or deadline - time.monotonic() < RESERVE + 0.4:
        return None
    try:
        data = text.encode()
        if len(data) > MAX_INPUT:
            return None
        profile = (scope.after_edit, profile)
        key = _identity(scope.workspace, tool, profile)
        with _directory(scope.state) as folder:
            result = _exchange(folder, key, text, data, deadline, submit)
        if result is not None and key == _identity(scope.workspace, tool, profile):
            return result
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, ImportError, AttributeError):
        return None
