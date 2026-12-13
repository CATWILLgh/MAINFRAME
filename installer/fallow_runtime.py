"""Use the pinned Fallow CLI already bundled with a verified npm installation."""
import hashlib
import os
from pathlib import Path
import shlex

from .analyzer_launch import pin_check

# fallow@2.92.1 bin/fallow, scripts/run-binary.js and the CLI asset digests
# from https://github.com/fallow-rs/fallow/releases/tag/v2.92.1
ENTRY = "871e25151b2f6e78d0e7964e4f5af7efaf4a3ee9045406e73a6188605c564942"
RUNNER = "bcb78c159050b6fb0f7c7e8dc5f5e54a28a283f5c7a3b242c0cb0fd5040ae563"
RELEASE = {
    "darwin-arm64": "0dae6c45c175ed7eb48e861b5ad556821e614809c8cb2d1eb76469b12b0d1709",
    "darwin-x64": "0b36b97a16c060fec369bbad23e6165573042077d92bc03e663cc7848c931625",
    "linux-arm64-gnu": "2b09eadd2f02aa788e8c7a2da290a8d0db98088ffc0143855a9bb34c1be8e4bd",
    "linux-arm64-musl": "02049b565d2d12531044014b6e0335a1c749f38488dd5b43cc9ca2e96252dc07",
    "linux-x64-gnu": "4aac40d6ffd06c9e4959f4feb3ded04f8cd1a6bf8f4c700e1589755a998725bb",
    "linux-x64-musl": "69bf2afee846ac42a5e7b969fa03098a89a14adf2bd90c08778522e9e3aab915",
}


def _matches(path: Path, expected: str) -> bool:
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 32 << 20:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def fast_commands(entry: Path, version: str | None, platform: tuple[str, str]) -> str:
    """Only accelerate the hook commands. Always leave npm as the fallback."""
    if (version != "2.92.1" or entry.parts[-4:] != ("node_modules", "fallow", "bin", "fallow")
            or os.environ.get("FALLOW_SKIP_BINARY_VERIFY") or not os.access("/usr/bin/openssl", os.X_OK)):
        return ""
    package = entry.parents[1]
    runner = package / "scripts/run-binary.js"
    system, arch = platform
    prefix = f"{system}-{'x64' if arch == 'amd64' else arch}"
    try:
        if not _matches(entry, ENTRY) or not _matches(runner, RUNNER):
            return ""
        candidates = [(path, sha) for base in (package / "node_modules", package.parent)
                      for target, sha in RELEASE.items() if target == prefix or target.startswith(prefix + "-")
                      if (path := base / "@fallow-cli" / target / "fallow").exists()]
        if len(candidates) != 1:
            return ""
        binary, sha = candidates[0]
        if not _matches(binary, sha) or not os.access(binary, os.X_OK):
            return ""
    except (OSError, RuntimeError):
        return ""
    pins = ((entry, ENTRY), (runner, RUNNER), (binary, sha))
    return f"""case "$1" in
  audit|health)
    {pin_check(pins)}
    binary={shlex.quote(str(binary))}
    if [ -z "${{FALLOW_SKIP_BINARY_VERIFY-}}${{FALLOW_VERIFY_LOG-}}" ] && [ -x "$binary" ] &&
       pinned; then
      if [ "${{MAINFRAME_FALLOW_SCREEN-}}" = 1 ] && [ "$#" = 12 ] &&
         [ "$1 $2 $3 $4 $5 $6" = 'audit --base HEAD --gate new-only --root' ] &&
         [ "$8 $9 ${{10}} ${{11}} ${{12}}" = '--diff-stdin --format json --quiet --no-cache' ]; then
        unset MAINFRAME_FALLOW_SCREEN
        shift 5
        set -- audit --base HEAD --gate all "$@"
      fi
      exec "$binary" "$@"
    fi
    ;;
esac
"""
