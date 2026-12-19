"""Split a shared Semgrep report into per-snapshot reports."""

import json
import os


MAX_REPORT_BYTES = 2_000_000


def _unique_object(pairs):
    item = {}
    for key, value in pairs:
        if key in item:
            raise ValueError("duplicate Semgrep report field")
        item[key] = value
    return item


def _invalid_constant(_):
    raise ValueError("invalid Semgrep report number")


def _line(position):
    if not isinstance(position, dict) or type(position.get("line")) is not int:
        raise ValueError("invalid Semgrep finding location")
    return position["line"]


def split(data: bytes, paths: list[str]) -> list[bytes]:
    """Return one complete parser input per exact target, in request order."""
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("Semgrep batch report is too large")
    if not paths or any(not isinstance(path, str) or not os.path.isabs(path) for path in paths):
        raise ValueError("invalid Semgrep batch targets")
    rows_by_target = {path: [] for path in paths}
    if len(rows_by_target) != len(paths):
        raise ValueError("duplicate Semgrep batch target")

    try:
        report = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_constant=_invalid_constant)
    except RecursionError as error:
        raise ValueError("Semgrep batch report is too deeply nested") from error
    if not isinstance(report, dict) or report.get("errors") != []:
        raise ValueError("invalid or failed Semgrep batch report")
    results = report.get("results")
    targets = report.get("paths")
    timing = report.get("time", {})
    if not isinstance(results, list) or not isinstance(targets, dict) or not isinstance(timing, dict):
        raise ValueError("invalid Semgrep batch report fields")
    if (targets.get("skipped", []) != [] or report.get("skipped_rules", []) != []
            or timing.get("fixpoint_timeouts", []) != []):
        raise ValueError("Semgrep batch skipped a target or rule, or timed out")
    scanned = targets.get("scanned")
    if (not isinstance(scanned, list) or len(scanned) != len(paths)
            or any(not isinstance(path, str) for path in scanned)
            or set(scanned) != rows_by_target.keys()):
        raise ValueError("incomplete Semgrep batch target manifest")

    seen = set()
    for row in results:
        if not isinstance(row, dict):
            raise ValueError("invalid Semgrep finding")
        path, rule, extra = row.get("path"), row.get("check_id"), row.get("extra")
        if not isinstance(path, str) or path not in rows_by_target:
            raise ValueError("unrecognized Semgrep finding target")
        if (not isinstance(rule, str) or not rule or not isinstance(extra, dict)
                or not isinstance(extra.get("message"), str)):
            raise ValueError("invalid Semgrep finding metadata")
        if not 1 <= _line(row.get("start")) <= _line(row.get("end")):
            raise ValueError("invalid Semgrep finding location")
        encoded = json.dumps(
            row, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
        ).encode()
        if encoded in seen:
            raise ValueError("duplicate Semgrep finding")
        seen.add(encoded)
        rows_by_target[path].append(encoded)
    return [b'{"results":[' + b",".join(rows) + b'],"errors":[]}'
            for rows in rows_by_target.values()]
