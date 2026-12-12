"""Desktop transport for bounded function spans from an opted-in local build."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MAX_SOURCE = 256 * 1024
PINS = {
    "go": "function_metrics_sha256",  # Retain Go-only installations.
    "rust": "rust_function_metrics_sha256",
    "php": "php_function_metrics_sha256",
    "js": "js_function_metrics_sha256",
    "ts": "ts_function_metrics_sha256",
    "tsx": "tsx_function_metrics_sha256",
    "java": "java_function_metrics_sha256",
    "kotlin": "kotlin_function_metrics_sha256",
}


# This order and the fixed basenames define the local bundle digest.
GROUPS = {"systems": ("go", "rust", "php", "java"), "web": ("js", "ts", "tsx"), "kotlin": ("kotlin",)}
BUNDLE = "native_bundle_sha256"
PARSER = "hook transport parser"


def bundle_digest(parts):
    rows = (f"{parts[name]}  mainframe-{name}\n" for name in ("dispatch", *GROUPS))
    return hashlib.sha256("".join(rows).encode()).hexdigest()


def bundle_parts(data):
    parts = {"dispatch": data.get("dispatch_sha256")}
    for group, languages in GROUPS.items():
        first = data.get(PINS[languages[0]])
        if any(data.get(PINS[lang]) != first for lang in languages):
            raise ValueError("inconsistent parser pins")
        parts[group] = first
    if (any(not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha) for sha in parts.values())
            or bundle_digest(parts) != data[BUNDLE]):
        raise ValueError("invalid native bundle")
    return parts


def resolve(languages: set[str]) -> dict[str, Path | None]:
    """Only the adapter's private installation can select a local build."""
    root = Path(__file__).resolve().parents[1]
    receipt = root.parent / "installation.json"
    if not receipt.exists():
        return {}
    info = receipt.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022 or info.st_size > 4_000_000):
        return {}
    data = json.loads(receipt.read_bytes())
    if BUNDLE in data:
        parts = bundle_parts(data)
        result = {}
        for group, members in GROUPS.items():
            requested = languages.intersection(members)
            if not requested:
                continue
            sha = parts[group]
            binary = root / f"mainframe-{group}-{sha}"
            try:
                _verify(data, binary, sha, PARSER)
            except (KeyError, OSError, ValueError):
                binary = None  # Report this group through the existing per-path advisory.
            result.update(dict.fromkeys(requested, binary))
        return result

    checksum = data.get("dispatch_sha256")
    enabled = {lang for lang in languages if checksum and data.get(PINS[lang]) == checksum}
    if not enabled:
        return {}
    if not re.fullmatch("[0-9a-f]{64}", checksum):
        raise ValueError("invalid function analyzer pin")
    binary = root / ("mainframe-hooks-" + checksum)
    _verify(data, binary, checksum, "hook transport native")
    return dict.fromkeys(enabled, binary)


def verified_metadata(record, info, checksum, component):
    return (isinstance(record, dict) and record.get("owned") is True and not record.get("retain")
            and record.get("component") == component and record.get("sha256") == checksum
            and record.get("mode") == 0o700 and info.st_uid == os.getuid() and stat.S_ISREG(info.st_mode)
            and stat.S_IMODE(info.st_mode) == 0o700 and 0 < info.st_size <= 64 * 1024 * 1024)


def _verify(data, binary, checksum, component):
    if not verified_metadata(data["files"][str(binary)], binary.lstat(), checksum, component):
        raise ValueError("unverified function analyzer")
    with binary.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("function analyzer changed")


def spans(binary: Path | None, language: str, text: str, *, run) -> list | None:
    if binary is None:
        raise ValueError("unverified function analyzer")
    source = text.encode("utf-8")
    if len(source) > MAX_SOURCE or "\ufffd" in text:
        return None
    result = run([binary, "functions-v1", language], input=source, capture_output=True, timeout=0.6)
    if result.returncode == 2 and not result.stdout and not result.stderr:
        return None  # Incomplete source or a parser limit.
    if result.returncode or result.stderr or len(result.stdout) > 65536:
        raise ValueError("function analyzer failed")
    rows = json.loads(result.stdout)
    if not isinstance(rows, list) or len(rows) > 1024:
        raise ValueError("invalid function list")
    last = text.count("\n") + 1
    for name, line, lines in rows:
        if (not isinstance(name, str) or not name or len(name) > 256 or not name.isprintable()
                or type(line) is not int or type(lines) is not int or min(line, lines) < 1
                or line + lines - 1 > last):
            raise ValueError("invalid function span")
    return rows
