"""Small compatible batches with exact generated target identities."""
from collections import defaultdict
import hashlib
import json
import shutil
import subprocess
import time

MAX_FILES = 8
MAX_BYTES = 64 * 1024


def split_oxlint(report, names):
    count = report.get("number_of_files")
    if type(count) is not int or count != len(names):
        raise ValueError("incomplete Oxlint batch")
    results = {target: [] for target in names.values()}
    for item in report["diagnostics"]:
        # Never guess from a suffix, absolute path or diagnostic order.
        if not isinstance(item, dict) or not isinstance(item.get("message"), str):
            raise ValueError("invalid Oxlint diagnostic")
        spans = item.get("labels")
        if not isinstance(spans, list) or not spans or not isinstance(spans[0], dict):
            raise ValueError("missing Oxlint span")
        span = spans[0].get("span")
        if not isinstance(span, dict) or type(span.get("line")) is not int or span["line"] < 1:
            raise ValueError("invalid Oxlint location")
        end = span.get("line_end", span["line"])
        if type(end) is not int or end < span["line"]:
            raise ValueError("invalid Oxlint end location")
        results[names[item["filename"]]].append(item)
    return results


class Batch:
    def __init__(self, groups, workspace, deadline, read_source):
        self.workspace = workspace
        self.deadline = deadline
        self.read_source = read_source
        self.groups = defaultdict(list)
        for path, key in groups.items():
            self.groups[key].append(path)
        self.pending = {}

    def _result(self, path, text, key, submit):
        """Return NotImplemented for single-file fallback. None is a valid parser result."""
        cached = self.pending.pop(path, None)
        if cached is not None:
            snapshot, result = cached
            return result if text == snapshot else NotImplemented

        paths = self.groups.get(key)
        if not paths or path not in paths:
            return NotImplemented
        del paths[:paths.index(path) + 1]
        if not paths or len(text) > MAX_BYTES:
            return NotImplemented

        sources = {path: text}
        remaining = MAX_BYTES - len(text.encode("utf-8"))
        try:
            while paths and len(sources) < MAX_FILES and remaining > 0 and time.monotonic() < self.deadline:
                candidate = paths[0]
                snapshot = self.read_source(candidate, self.workspace, max_bytes=remaining)
                if snapshot is None:
                    break
                paths.pop(0)
                if snapshot.text:
                    remaining -= len(snapshot.text.encode("utf-8"))
                    if remaining < 0:
                        break
                    sources[candidate] = snapshot.text
            if len(sources) < 2:
                return NotImplemented
            results = submit(sources)
            if results.keys() != sources.keys():
                raise ValueError("incomplete scan batch")
        except (KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError):
            self.groups.clear()  # Avoid repeated failed launches, including unsupported CLI output.
            return NotImplemented

        # The ordinary read at each file's turn still owns revision checks.
        self.pending.update((p, (sources[p], rows)) for p, rows in results.items() if p != path)
        return results[path]

    def _lint_timeout(self, limit):
        # Recompute after election or a missed reply, preserving individual fallback.
        timeout = min(limit, self.deadline - time.monotonic() - 0.8)
        if timeout < 0.25:
            raise TimeoutError
        return timeout

    def group_oxlint(self, sources, labels, check_tests, *, timeout, run, exchange, config):
        # Existing multi-path edits already fill a batch. Share only identical
        # ordered invocations, including every generated name and source byte.
        digest = hashlib.sha256(json.dumps(list(sources.items())).encode()).hexdigest()
        profile = ("oxlint-group", digest, config, labels, check_tests)

        def submit(inputs):
            if any(value != digest for value in inputs):
                raise ValueError("different Oxlint group")
            report = run(sources, labels, check_tests, timeout=self._lint_timeout(min(timeout, 1)))
            split_oxlint(report, {name: name for name in sources})
            return [json.dumps(report).encode()] * len(inputs)

        data = exchange(shutil.which("oxlint"), profile, digest, submit)
        if data is not None:
            try:
                report = json.loads(data)
                if isinstance(report, dict) and isinstance(report.get("diagnostics"), list):
                    return report  # Batch.diagnostics validates count and exact names.
            except ValueError:
                pass
        return run(sources, labels, check_tests, timeout=self._lint_timeout(timeout))

    def diagnostics(self, path, text, run, labels, check_tests):
        def submit(sources):
            timeout = self._lint_timeout(2)
            names = {f"source{i}{p.suffix.lower()}": p for i, p in enumerate(sources)}
            report = run({name: sources[p] for name, p in names.items()}, labels, check_tests, timeout=timeout)
            return split_oxlint(report, names)

        return self._result(path, text, check_tests, submit)

    def spans(self, path, text, language, binary, analyze, run):
        def submit(sources):
            if self.deadline - time.monotonic() < 0.25:
                raise TimeoutError
            rows = analyze(binary, language, list(sources.values()), run=run)
            return dict(zip(sources, rows, strict=True))

        return self._result(path, text, language, submit)
