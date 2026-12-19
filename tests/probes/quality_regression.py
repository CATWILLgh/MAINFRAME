"""Compare two complete, matching quality_sustained JSONL streams."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
from statistics import median


def require(condition):
    if not condition:
        raise ValueError("incomplete or invalid sustained workload")


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate(spec):
    require(spec.get("profile", False) is False)
    require(spec["case"] == "tracked-v3" and type(spec["native"]) is bool and type(spec["screen"]) is bool)
    require(type(spec["checkpoint"]) is int and spec["checkpoint"] > 0)
    require(type(spec["delayed"]) is bool and number(spec["pause"]) and 0 <= spec["pause"] <= 30)
    require(type(spec["workers"]) is int and 2 <= spec["workers"] <= 50)
    require(type(spec["projects"]) is int and 1 <= spec["projects"] <= spec["workers"] // 2)
    require(type(spec["waves"]) is int and 1 <= spec["waves"] < 50)
    require(isinstance(spec["host"], list) and len(spec["host"]) == 5 and all(spec["host"]))
    require(all(isinstance(spec["versions"].get(tool), str) and spec["versions"][tool].strip()
                for tool in ("oxlint", "semgrep", "fallow")))


def collect(rows):
    stream = iter(rows)

    def read():
        value = next(stream, None)
        require(isinstance(value, dict))
        return value

    first = read()
    require(re.fullmatch("[0-9a-f]{64}", first["hooks_sha256"]) and re.fullmatch("[0-9a-f]{32}", first["run"]))
    spec = first["workload"]
    validate(spec)
    lanes = {"codex": (spec["workers"] + 1) // 2, "zcode": spec["workers"] // 2}
    samples = defaultdict(list)
    metrics = {"cpu_ms": 0}
    for wave in range(1, spec["waves"] + 1):
        header = read()
        require(type(header["wave"]) is int and header["wave"] == wave)
        extra = ["delayed"] if wave == 1 and spec["delayed"] else []
        for phase in ["PreToolUse", *extra, "PostToolUse", "replay", "Stop"]:
            row = read()
            require("profiles" not in row)
            require(row["phase"] == phase and type(row["cpu_ms"]) is int and row["cpu_ms"] >= 0)
            metrics["cpu_ms"] += row["cpu_ms"]
            times = row["elapsed_ms"]
            require(isinstance(times, list) and len(times) == spec["workers"] and all(number(t) and t > 0 for t in times))
            for i, (name, count) in enumerate(lanes.items()):
                passed = row["results"][name]["passed"]
                require(type(passed) is int and passed == count)
                samples[f"{name}.{phase}"].extend(times[i::2])
        for name, count in lanes.items():
            state = read()
            require(state["product"] == name)
            expected = dict(events=wave * count, operations=wave * count, pending=0, scopes=count, receipts=count, scans=count,
                            warned=count if wave >= spec["checkpoint"] else 0)
            require(all(type(state[k]) is int and state[k] == v for k, v in expected.items()))
            require(type(state["claims"]) is int and wave * count <= state["claims"] <= 4096)
            require(type(state["bytes"]) is int and state["bytes"] > 0)
            key = name + ".peak_state_bytes"
            metrics[key] = max(metrics.get(key, 0), state["bytes"])
    footer = read()
    end = object()
    require(footer["complete"] is True and footer["fallow_controls"] == list(lanes) and next(stream, end) is end)
    peak = footer["peak_child_kib"]
    require(type(peak) is int and peak > 0)
    metrics["peak_child_kib"] = peak
    for name, values in samples.items():
        values.sort()
        metrics[name + ".p50_ms"] = median(values)
        metrics[name + ".max_ms"] = values[-1]
        for seconds in (2, 5):
            metrics[f"{name}.missed_{seconds}s"] = sum(t >= 1000 * seconds for t in values)
        for percentile in (95, 99):
            metrics[f"{name}.p{percentile}_ms"] = values[math.ceil(len(values) * percentile / 100) - 1]
    return spec, metrics, first["run"], first["hooks_sha256"]


def compare(before, after, tolerance, *, same_build=False):
    if before[2] == after[2]:
        raise ValueError("two independent runs required")
    if before[0] != after[0]:
        raise ValueError("workloads or runtime profiles differ")
    if (before[3] == after[3]) != same_build:
        raise ValueError("check hook fingerprints or use --same-build for repeats of identical hooks")
    require(number(tolerance) and tolerance >= 0)
    return [k for k, v in before[1].items() if after[1][k] > v * (1 + tolerance / 100)]


def load(path):
    with path.open(encoding="utf-8") as file:
        return collect(json.loads(line) for line in file)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--same-build", action="store_true", help="require identical hook fingerprints for a noise check")
    parser.add_argument("--max-growth-percent", type=float, required=True,
                        help="fail if any measured cost grows beyond this tolerance")
    args = parser.parse_args()
    try:
        base, candidate = load(args.baseline), load(args.candidate)
        failed = compare(base, candidate, args.max_growth_percent, same_build=args.same_build)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError) as error:
        parser.error(str(error))
    print("hooks_sha256", base[3], candidate[3])
    print("metric baseline candidate")
    for key, value in base[1].items():
        print(key, value, candidate[1][key])
    if failed:
        raise SystemExit("cost limit exceeded: " + ", ".join(failed))


if __name__ == "__main__":
    main()
