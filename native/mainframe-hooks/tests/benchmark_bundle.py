"""Interleave trusted local builds in disposable Desktop profiles."""
import argparse
import importlib.util
import random
import shlex
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from installer.native_bundle import Bundle, bundle_digest, read_build
from test_native_dispatch import NativeDispatchTests, digest, run

SAMPLES = {
    "go": ("package p\nfunc Load() {\n", "}\n", "Load", 2),
    "tsx": ("const Panel = () => {\n", "};\n", "Panel", 1),
    "kotlin": ("class Store {\n    suspend fun String.load(n: Int) {\n", "}\n}\n", "Store.String::load(Int)", 2),
}


def source(lang, lines):
    header, footer, _, _ = SAMPLES[lang]
    return header + "    paint();\n" * (lines - 3) + "    finish();\n" + footer


class Profile:
    def __init__(self, fixture, product, build):
        self.product = product
        adapter = fixture.adapter(product)
        fixture.apply(adapter, dispatch_build=build)
        self.commands = fixture.quality_commands(adapter, product)
        groups = adapter.receipt()["hook_groups"]["PreToolUse"]
        shell = next(h for g in groups for h in g["hooks"] if "mainframe-before-shell" in str(h))
        self.shell = (shlex.split(shell["command"]) if product == "codex" else [shell["command"], *shell["args"]])
        self.work = fixture.home / "project"
        self.work.mkdir()
        spec = importlib.util.spec_from_file_location("metrics", adapter.hooks / "detectors/function_metrics.py")
        self.metrics = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.metrics)

    def silent(self, index):
        event = dict(cwd=str(self.work), session_id=str(index), tool_use_id=str(index),
                     hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "git status --short"})
        if run(self.shell, event, cwd=self.work):
            raise AssertionError("Unexpected shell advice")

    def pair(self, languages, size):
        samples = {lang: (source(lang, size), SAMPLES[lang][2:]) for lang in languages}

        def measure(_):
            for _ in range(2):
                paths = self.metrics.resolve(set(samples))
                for lang, (text, (name, line)) in samples.items():
                    rows = self.metrics.spans(paths[lang], lang, text, run=subprocess.run)
                    if rows != [[name, line, size]]:
                        raise AssertionError(rows)
        return measure

    def edit(self, lang, *, groups=False):
        path = self.work / ("Store.kt" if lang == "kotlin" else "Store.go")
        before, after = source(lang, 100), source(lang, 101)

        if groups:
            extra = "func A() { B() }\nfunc B() {}\nfunc C() { D() }\nfunc D() {}\n"
            before += extra
            after += extra
        check_groups = groups and "structure-go" in self.metrics.resolve({"structure-go"})

        def measure(index):
            path.write_text(before)
            data = dict(cwd=str(self.work), session_id=f"{lang}-{groups}-{index}", tool_use_id=str(index))
            if self.product == "codex":
                cmd = (f"*** Begin Patch\n*** Update File: {path.name}\n@@\n"
                       "+    paint();\n     finish();\n*** End Patch\n")
                data.update(tool_name="apply_patch", tool_input={"command": cmd})
                response = {"ok": True}
            else:
                data.update(tool_name="Write", tool_input={"file_path": str(path), "content": after})
                response = dict(type="update", filePath=str(path), originalFile=before, content=after)
            pre = run(self.commands("PreToolUse"), dict(data, hook_event_name="PreToolUse"), cwd=self.work)
            path.write_text(after)
            post = run(self.commands("PostToolUse"), dict(data, hook_event_name="PostToolUse",
                                                        tool_response=response), cwd=self.work)
            if (b"shared state at 103/105" in post) != check_groups:
                raise AssertionError(post)
            if (pre or post.count(b"100 -> 101") != 1 or SAMPLES[lang][2].encode() not in post
                    or b"unavailable" in post or b"permissionDecision" in post):
                raise AssertionError((pre, post))
        return measure


def compare(label, cases, count=20):
    values = [[] for _ in cases]
    for i in range(count + 2):
        for j in random.Random(i).sample(range(len(cases)), len(cases)):
            start = time.perf_counter()
            cases[j](i)
            elapsed = time.perf_counter() - start
            if i >= 2:
                values[j].append(elapsed * 1000)
    print(label, *(f"{statistics.median(v):.2f}/{statistics.quantiles(v, n=10, method='inclusive')[8]:.2f}"
                   for v in values), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    base = args.baseline.resolve()
    directory = args.bundle.resolve()
    payloads, parts = read_build(directory)
    if base.is_dir():
        prior, hashes = read_build(base)
        previous = Bundle(base, bundle_digest(hashes))
        size = sum(map(len, prior.values()))
    else:
        previous = (base, digest(base.read_bytes()))
        size = base.stat().st_size
    print("bytes", size, {k: len(v) for k, v in payloads.items()})
    builds = [previous, Bundle(directory, bundle_digest(parts))]
    print("median/p90 ms    baseline    split")
    for product in ("codex", "zcode"):
        fixtures = []
        profiles = []
        try:
            for build in builds:
                fixture = NativeDispatchTests()
                fixtures.append(fixture)
                fixture.setUp()
                profiles.append(Profile(fixture, product, build))
            compare(product + " shell", [p.silent for p in profiles])
            for lang in (*SAMPLES, "mixed"):
                languages = tuple(SAMPLES) if lang == "mixed" else (lang,)
                for size in (100, 800):
                    compare(f"{product} {lang} {size}", [p.pair(languages, size) for p in profiles])
            for lang in ("go", "kotlin"):
                compare(f"{product} edit {lang}", [p.edit(lang) for p in profiles], 9)
            compare(product + " edit groups", [p.edit("go", groups=True) for p in profiles], 9)
        finally:
            for fixture in fixtures:
                fixture.doCleanups()


if __name__ == "__main__":
    main()
