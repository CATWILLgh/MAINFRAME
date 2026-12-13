# Sustained Desktop load

Use the [local commands](../../CONTRIBUTING.md#run-the-quality-analyzer-contracts)
and [registered callback protocol](callback-latency.md). Run each build in
fresh disposable homes. Keep the projects, recipients and homes fixed across
waves. Each lane edits a new tracked TypeScript file in every wave. Workers
alternate Codex and ZCode, so 50 means 25 of each. Use the same probe for
both builds, with each checkout's own installer, detectors and native binary.
The fingerprint covers installed bridges, Python detectors and selected
native binaries. It does not identify a Git revision or the host scheduler.

The [runner](../../tests/probes/quality_sustained.py) checks PreToolUse,
optional early Stop, attributed Oxlint advice, checkpoint delivery, silent
replay and final Stop. Check each Fallow scan claim before replay. A claim
proves admission. Separate positive edits after timing require the exact
Fallow finding in each product. Use the [combined case](callback-latency.md#combined-typescript-creation)
for positive findings under concurrency. Inspect state after each drained
wave. The runner fails on missing operations, pending edits after Stop,
unexpected notices and leftover scratch entries.

The [comparator](../../tests/probes/quality_regression.py) uses all attempts
in complete runs, including slow responders. Compare products and phases
separately. Child CPU sums phase deltas. Peak child RSS covers setup through
the final wave, excluding the positive controls. It can hide growth below
the setup peak and cannot measure concurrent total RSS. File counters in
separate instrumented runs cover [Python audit events](https://docs.python.org/3/library/sys.html#sys.addaudithook)
only. Retain the same tool versions, host and background load. Reverse the
order and compare same-build repeats to expose noise before assigning a cause.

## Local observations

macOS arm64, ten logical CPUs, Python 3.14.8, Semgrep 1.164.0, Oxlint 1.67.0
and Fallow 2.92.1. Baseline `6cc7673`. Both 41-wave runs used six workers,
two projects, early Stop and 15 seconds between waves. Each passed 990
phase calls including 246 updates and ended with three scopes per product,
123 operation receipts per product across three files and no pending edits.
The baseline took 644 s and the intermediate build 666 s. These runs
overlapped other tests and preceded per-operation Fallow claim validation.
They establish retention and recovery behavior only.

In an isolated rendering check with 1,000 attributed complexity rows,
median Python process CPU over seven calls fell from 48.41 to 22.27 ms.
Both returned 537 characters. Six rows took 0.36 and 0.34 ms. Validation
still covers hidden rows. This excludes analyzer runtime. Two-line edits
retain a direct full audit because a preliminary screen can spend the
remaining attribution budget.

Cold concurrent Python scans loaded the peer module eight times over
five processes before serialization and five times after it. The lock
covers only module lookup and initialization. A [cached function](https://docs.python.org/3/library/functools.html#functools.lru_cache)
can run twice on concurrent misses. Idle receipt refresh preserves expiry
without serializing the same data again. Concurrent sweeps share a
nonblocking directory lock. Scanner limits and SQLite schemas are unchanged.

## Alternating runs

Compare `4115bff` with the baseline using two projects, 50 workers, two
waves and early Stop. Each run has 450 phase calls, including 100 updates.
An earlier comparison with the same runtime builds, before per-operation
scan checks, passed all 200 updates per build under five seconds. The
baseline passed 58 under two seconds and the revised build 12. Do not
pool different probe versions or treat a correct response as on time.

The final runner checked both installed profiles and scan claims. All
1,800 phase calls passed correctness checks in this sequence. PostToolUse
p95 is in milliseconds. The two deadline columns count updates across
both products. CPU seconds cover all phases.

| Build in run order | Codex p95 | ZCode p95 | Under 2 s | Under 5 s | Child CPU s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 4030 | 3688 | 0/100 | 100/100 | 140.5 |
| Revised | 4960 | 5120 | 0/100 | 92/100 | 146.5 |
| Revised | 3459 | 3444 | 5/100 | 100/100 | 136.2 |
| Baseline | 3588 | 3582 | 4/100 | 100/100 | 130.4 |

Both comparisons exceeded the illustrative 20% growth limit. The first
exceeded it on PostToolUse and the second on PreToolUse. Comparing the
two revised runs also exceeded the limit. Total CPU increased about 4%
in both pairs. This evidence does not establish a general speedup or
exclude a regression. The worst revised response took 5.17 s.

A separate instrumented `update --workers 50` per product showed 50
Fallow screen requests each, 15 and 20 Oxlint starts, and 215 and 238
direct children started and reaped respectively. There were three Oxlint
timeouts across the two products. All expected findings still arrived.
The instrumented workload uses one project and one product at a time.
It cannot attribute the slow mixed wave to an individual stage.
