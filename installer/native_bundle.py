"""Fixed local bundle layout. Never discover executables from a profile or PATH."""
from dataclasses import dataclass
import os
from pathlib import Path

from .core import Conflict, digest, regular_bytes
from .function_metrics import (ALL_PINS, BUNDLE, GROUPS, OPTIONAL, PARSER, PINS,
                               bundle_digest, bundle_parts, verified_metadata)


def read_build(directory):
    if not directory.is_absolute():
        raise Conflict("Supply an absolute native bundle directory.")
    payloads = {}
    for name in ("dispatch", *GROUPS):
        path = directory / f"mainframe-{name}"
        if not os.access(path, os.X_OK) or not path.is_file() or path.stat().st_size > 64 * 1024 * 1024:
            raise Conflict(f"Expected a local executable up to 64 MiB at {path}")
        payloads[name] = regular_bytes(path)
        if not payloads[name]:
            raise Conflict(f"Missing native bundle member at {path}")
    parts = {name: digest(data) for name, data in payloads.items()}
    return payloads, parts


@dataclass(frozen=True)
class Bundle:
    directory: Path
    checksum: str

    def verified(self):
        payloads, parts = read_build(self.directory)
        if bundle_digest(parts) != self.checksum:
            raise Conflict("The selected native bundle does not match --native-hooks-sha256.")
        return payloads, parts


def report(metrics):
    return {BUNDLE: metrics[BUNDLE]} if BUNDLE in metrics else {}


def retained_parts(receipt):
    try:
        return bundle_parts(receipt)
    except ValueError as exc:
        raise Conflict("Invalid recorded native bundle.") from exc


def parser_paths(root, parts):
    for group in GROUPS:
        yield group, root / f"mainframe-{group}-{parts[group]}"


def prepare_parsers(root, previous, artifacts, parts, payloads):
    for group, path in parser_paths(root, parts):
        record = previous.get("files", {}).get(str(path), {})
        data = regular_bytes(path)
        if data is not None and (not verified_metadata(record, path.lstat(), parts[group], PARSER)
                                 or digest(data) != parts[group]):
            raise Conflict("Preserve the unowned or edited native parser.")
        if payloads is not None:
            data = payloads[group]
        if data is None:
            raise Conflict("Restore the verified parser bundle or select --python-hooks.")
        artifacts[path] = (data, 0o700, PARSER, False)
    pins = {PINS[lang]: parts[group] for group, members in GROUPS.items() for lang in members}
    if payloads is None:
        for group, keys in OPTIONAL.items():
            pins.update({ALL_PINS[key]: parts[group] for key in keys
                         if previous.get(ALL_PINS[key]) == parts[group]})
    return {BUNDLE: bundle_digest(parts), **pins}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Print the checksum of a reviewed native hook bundle")
    parser.add_argument("directory", type=Path)
    print(bundle_digest(read_build(parser.parse_args().directory)[1]))
