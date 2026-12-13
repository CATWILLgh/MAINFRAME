"""Generate optional shortcuts for recognized analyzer launchers."""
import os
from pathlib import Path
import shlex

from .core import digest


SEMGREP_ENTRY = {
    # distlib (pip) and uv console script bodies, excluding the venv shebang.
    "70381a0384dd89d54882e9a9fb209ed1f179268a87d8b41a5260a6f969ca03a6",
    "ed359f5ede0b1a52ca6c26d0fdda083e6b0f80e3f80c8e782fa85114dd741012",
}
SEMGREP_RUNNER = "5293f6a74102d559c0adcc6d273982577ae64131c2db910c16d57edad7b555bc"


def pin_check(pins: tuple[tuple[Path, str], ...]) -> str:
    """Verify all paths in one call. Any output format mismatch selects the original CLI."""
    paths = shlex.join(str(path) for path, _ in pins)
    expected = "\n".join(f"{sha} *{path}" for path, sha in pins)
    return f"""pinned() {{
      [ -x {shlex.quote(str(pins[0][0]))} ] || return 1
      for file in {paths}; do
        [ -f "$file" ] && [ ! -L "$file" ] || return 1
      done
      sums=$(/usr/bin/openssl dgst -sha256 -r {paths} </dev/null 2>/dev/null) &&
        [ "$sums" = {shlex.quote(expected)} ]
    }}"""


def semgrep_commands(entry: Path, version: str | None) -> str:
    # Mirror exec_osemgrep in semgrep v1.164.0 cli/src/semgrep/console_scripts/entrypoint.py.
    if (version != "1.164.0" or entry.parts[-2:] != ("bin", "semgrep")
            or not all(os.access(tool, os.X_OK) for tool in ("/usr/bin/openssl", "/bin/bash"))):
        return ""
    venv = entry.parents[1]
    try:
        if not (venv / "pyvenv.cfg").is_file() or entry.stat().st_size > 4096:
            return ""
        script = entry.read_bytes()
        header, _, body = script.partition(b"\n")
        python = entry.with_name("python")
        if header != b"#!" + os.fsencode(python) or digest(body) not in SEMGREP_ENTRY:
            return ""
        package, = (venv / "lib").glob("python3.*/site-packages/semgrep")
        runner = package / "console_scripts/entrypoint.py"
        core = package / "bin/semgrep-core"
        if (any(p.resolve(strict=True) != p or not p.is_file() for p in (entry, runner, core))
                or runner.stat().st_size > 65536 or digest(runner.read_bytes()) != SEMGREP_RUNNER
                or not os.access(core, os.X_OK)):
            return ""
    except (OSError, RuntimeError, ValueError):
        return ""
    pins = ((entry, digest(script)), (runner, SEMGREP_RUNNER))
    return f"""if [ "$1" = scan ] && [ "$2" = --experimental ] && [ "$3" = --config ] &&
   [ "$5" = --oss-only ] && [ -z "${{PYTHONHOME-}}${{PYTHONPATH-}}" ] && [ -x /bin/bash ]; then
    {pin_check(pins)}
    core={shlex.quote(str(core))}
    for arg do
      case "$arg" in --legacy|--pro*) core= ;; esac
    done
    if [ -f "$core" ] && [ ! -L "$core" ] && [ -x "$core" ] &&
       [ -x {shlex.quote(str(python))} ] && [ -f {shlex.quote(str(venv / "pyvenv.cfg"))} ] && pinned; then
      export PATH="$PATH":{shlex.quote(str(entry.parent))}
      if [ ! -t 2 ] && [ -z "${{NO_COLOR-}}${{FORCE_COLOR-}}${{SEMGREP_FORCE_COLOR-}}" ]; then
        export NO_COLOR=1
      fi
      exec /bin/bash -p -c 'exec -a osemgrep "$0" "$@"' "$core" "$@"
    fi
fi
"""
