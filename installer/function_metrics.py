"""Desktop transport for bounded spans and structural hints from an opted-in local build."""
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
# Extra protocols are independently probed. They never define the identity of an older bundle.
OPTIONAL = {
    "systems": ("bash", "structure-go", "structure-rust", "structure-php", "structure-java",
                "batch-go", "batch-rust", "batch-php", "batch-java", "batch-bash"),
    "web": ("css", "structure-js", "structure-ts", "structure-tsx", "batch-js", "batch-ts", "batch-tsx", "batch-css"),
    "kotlin": ("structure-kotlin", "batch-kotlin"),
}
ALL_PINS = {
    **PINS,
    "css": "css_function_metrics_sha256",
    "bash": "bash_function_metrics_sha256",
    **{f"structure-{lang}": f"{lang}_structure_sha256" for lang in PINS},
    **{f"batch-{lang}": f"{lang}_batch_sha256" for lang in (*PINS, "bash", "css")},
}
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
            sha = parts[group]
            requested = {key for key in languages.intersection(members + OPTIONAL.get(group, ()))
                         if data.get(ALL_PINS[key]) == sha}
            if not requested:
                continue
            binary = root / f"mainframe-{group}-{sha}"
            try:
                _verify(data, binary, sha, PARSER)
            except (KeyError, OSError, ValueError):
                binary = None  # Report this group through the existing per-path advisory.
            result.update(dict.fromkeys(requested, binary))
        return result

    checksum = data.get("dispatch_sha256")
    enabled = {key for key in languages.intersection(ALL_PINS) if checksum and data.get(ALL_PINS[key]) == checksum}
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


def _rows(binary, protocol, language, text, run):
    if binary is None:
        raise ValueError("unverified function analyzer")
    source = text.encode("utf-8")
    if len(source) > MAX_SOURCE or "\ufffd" in text:
        return None
    result = run([binary, protocol, language], input=source, capture_output=True, timeout=0.6)
    if result.returncode == 2 and not result.stdout and not result.stderr:
        return None  # Incomplete source or a parser limit.
    if result.returncode or result.stderr or len(result.stdout) > 65536:
        raise ValueError("function analyzer failed")
    try:
        rows = json.loads(result.stdout)
    except (ValueError, RecursionError):
        raise ValueError("invalid function analyzer output") from None
    if not isinstance(rows, list):
        raise ValueError("invalid function analyzer output")
    return rows


def _validate_rows(rows, limit):
    if (not isinstance(rows, list) or len(rows) > limit
            or any(not isinstance(row, list) or len(row) != 3 for row in rows)):
        raise ValueError("invalid function list")


def _spans(rows, text):
    if rows is None:
        return None
    _validate_rows(rows, 1024)
    last = text.count("\n") + 1
    for name, line, lines in rows:
        if (not isinstance(name, str) or not name or len(name) > 256 or not name.isprintable()
                or type(line) is not int or type(lines) is not int or min(line, lines) < 1
                or line + lines - 1 > last):
            raise ValueError("invalid function span")
    return rows


def spans(binary: Path | None, language: str, text: str, *, run) -> list | None:
    return _spans(_rows(binary, "functions-v1", language, text, run), text)


def batch_spans(binary: Path | None, language: str, texts, *, run) -> list[list | None]:
    if (f"batch-{language}" not in ALL_PINS or not isinstance(texts, (list, tuple))
            or not 2 <= len(texts) <= 8 or not all(isinstance(text, str) for text in texts)
            or sum(map(len, texts)) > MAX_SOURCE):
        raise ValueError("invalid function batch")
    payload = json.dumps(texts, ensure_ascii=False, separators=(",", ":"))
    rows = _rows(binary, "functions-batch-v1", language, payload, run)
    if rows is None or len(rows) != len(texts):
        raise ValueError("invalid function batch")
    return [_spans(item, text) for item, text in zip(rows, texts)]


def structure(binary: Path | None, language: str, text: str, *, run) -> list | None:
    rows = _rows(binary, "structure-v1", language, text, run)
    if rows is None:
        return None
    _validate_rows(rows, 4)
    last = text.count("\n") + int(not text.endswith("\n"))
    for kind, first, second in rows:
        if (kind not in ("clone", "groups") or type(first) is not int or type(second) is not int
                or not 1 <= first < second <= last):
            raise ValueError("invalid structure hint")
    return rows
