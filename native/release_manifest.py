"""Generate installer pins from the four tested binaries downloaded by release CI."""

import argparse
import hashlib
import json
from pathlib import Path
import re

PLATFORMS = ("darwin-amd64", "darwin-arm64", "linux-amd64", "linux-arm64")
PREFIX = "mainframe-hooks-"


def release_manifest(directory: Path, version: str) -> dict:
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError(f"Expected a stable three-part release version, got {version!r}")
    expected = {PREFIX + platform for platform in PLATFORMS}
    if {entry.name for entry in directory.iterdir()} != expected:
        raise ValueError("Expected exactly one binary for each of the four supported platforms")
    checksums = {}
    for platform in PLATFORMS:
        path = directory / (PREFIX + platform)
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 64_000_000:
            raise ValueError(f"Invalid release binary for {platform}")
        checksums[platform] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"version": version, "sha256": checksums}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("version")
    args = parser.parse_args()
    print(json.dumps(release_manifest(args.directory, args.version), indent=2))
