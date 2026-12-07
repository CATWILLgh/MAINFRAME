"""Measure standalone CSS findings under one or more simultaneous edit scans."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
from statistics import median
import tempfile
from threading import Barrier
import time

SOURCE = Path(__file__).resolve().parents[2] / "hooks/mainframe-code-quality.py"
spec = importlib.util.spec_from_file_location("quality", SOURCE)
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=12)
    workers = parser.parse_args().workers
    gate = Barrier(workers)
    with tempfile.TemporaryDirectory(prefix="mainframe-css-budget-") as directory:
        workspace = Path(directory).resolve()
        target = workspace / "form.css"
        target.write_text("input:invalid { border-color: red; }\n")

        def scan(_):
            gate.wait(timeout=10)
            start = time.monotonic()
            result = quality._read_edit_scans([target], workspace, start + quality.SCAN_BUDGET_SECONDS)[target]
            expected = [(1, "Modern Web validate-input-after-interaction: " +
                         quality._WEB_LABELS["validate-input-after-interaction"])]
            findings = [(row.line, row.label) for row in result.rows]
            return (time.monotonic() - start) * 1000, findings == expected and not result.issues, result.issues

        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(scan, range(workers)))
    matched = sum(match for _, match, _ in rows)
    print(json.dumps({"workers": workers, "matched": matched, "median_ms": round(median(ms for ms, _, _ in rows), 1),
                      "issues": sorted({issue.message for _, _, issues in rows for issue in issues})}))
    return 0 if matched == workers else 1


if __name__ == "__main__":
    raise SystemExit(main())
