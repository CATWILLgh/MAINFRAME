"""Time paired quality callbacks around ten edits to an already large file."""

import argparse
import importlib.util
import json
from pathlib import Path
from statistics import median
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[2] / "hooks/mainframe-code-quality.py"


def load(path):
    spec = importlib.util.spec_from_file_location("quality", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source(language, lines):
    if language == "java":
        fields = "".join(f"    int value{i};\n" for i in range(lines - 2))
        return "class Service {\n" + fields + "}\n"
    if language == "go":
        return "package service\n" + "".join(f"var value{i} = {i}\n" for i in range(lines - 1))
    if language == "py":
        return "".join(f"value_{i} = {i}\n" for i in range(lines))
    return "".join(f"export const value{i} = {i};\n" for i in range(lines))


def cycle(hook, language):
    timings, peak, notices = [], 0, []
    with tempfile.TemporaryDirectory(prefix="mainframe-growth-") as directory:
        root = Path(directory).resolve()
        workspace, state = root / "project", root / "state"
        workspace.mkdir()
        target = workspace / ("Service." + language)
        target.write_text(source(language, 800))
        for step in range(1, 11):
            args = "scope", workspace, str(step)
            content = source(language, 800 + step * 20)
            start = time.perf_counter_ns()
            before = hook.capture_before(*args, [target], state_root=state)
            target.write_text(content)
            after = hook.record_after(*args, state_root=state)
            timings.append((time.perf_counter_ns() - start) / 1e6)
            if before != hook.QualityResult() or after.block_reason:
                raise RuntimeError((before, after))
            if after.advisory:
                if "800 -> 1000" not in after.advisory or "unavailable" in after.advisory:
                    raise RuntimeError(after.advisory)
                notices.append(step)
            peak = max(peak, sum(file.stat().st_size for file in state.glob("*.json")))
        stop = hook.check_completion("scope", workspace, state_root=state)
        if stop != hook.QualityResult():
            raise RuntimeError(stop)
    return timings, peak, notices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Trusted earlier detector source to execute alongside current")
    parser.add_argument("--rounds", type=int, choices=range(2, 21), default=4)
    args = parser.parse_args()
    hooks = {"current": load(SOURCE)}
    if args.baseline:
        hooks["baseline"] = load(args.baseline)
    for language in ("java", "go", "py", "ts"):
        samples = {name: [] for name in hooks}
        for index in range(args.rounds + 1):
            for name in (hooks if index % 2 else reversed(hooks)):
                row = cycle(hooks[name], language)
                if name == "current" and row[2] != [10]:
                    raise RuntimeError((language, row[2]))
                if index:
                    samples[name].append(row)
        for name, rows in samples.items():
            times = sorted(ms for timings, _, _ in rows for ms in timings)
            print(json.dumps({"language": language, "revision": name, "edits": len(times),
                              "median_ms": round(median(times), 2), "p95_ms": round(times[-1 - len(times)//20], 2),
                              "max_post_state_bytes": max(row[1] for row in rows),
                              "advisories": sum(len(row[2]) for row in rows)}), flush=True)


if __name__ == "__main__":
    main()
