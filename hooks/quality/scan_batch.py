"""Small groups of compatible snapshots within one edit pass. No persisted cache."""
from collections import defaultdict
import subprocess
import time

MAX_FILES = 8
MAX_BYTES = 64 * 1024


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

    def diagnostics(self, path, text, run, labels, check_tests):
        def submit(sources):
            # Leave time in the original deadline for the first individual scan.
            timeout = min(2, self.deadline - time.monotonic() - 0.8)
            if timeout < 0.25:
                raise TimeoutError
            names = {f"source{i}{p.suffix.lower()}": p for i, p in enumerate(sources)}
            report = run({name: sources[p] for name, p in names.items()}, labels, check_tests, timeout=timeout)
            count = report.get("number_of_files")
            if type(count) is not int or count != len(names):
                raise ValueError("incomplete Oxlint batch")
            results = {p: [] for p in sources}
            for item in report["diagnostics"]:
                # Never guess from a suffix, absolute path or diagnostic order.
                results[names[item["filename"]]].append(item)
            return results

        return self._result(path, text, check_tests, submit)

    def spans(self, path, text, language, binary, analyze, run):
        def submit(sources):
            if self.deadline - time.monotonic() < 0.25:
                raise TimeoutError
            rows = analyze(binary, language, list(sources.values()), run=run)
            return dict(zip(sources, rows, strict=True))

        return self._result(path, text, language, submit)
