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

## Locating the slow responses

The first pair above spent 5.98 extra child CPU seconds across 450 calls.
The first PostToolUse wave alone added 7.41 seconds (28.06 → 35.47), and
accounted for all eight responses past five seconds, two Codex and six
ZCode. Other phases together saved 1.44 seconds. In the reverse pair the
first PostToolUse and second PreToolUse added 2.81 and 2.31 CPU seconds.
No callback in that pair crossed five seconds. The totals measure
[child process time](https://docs.python.org/3/library/resource.html#resource.RUSAGE_CHILDREN)
across callers. They do not measure host utilization or isolate the cost
of a code change. The original runs lack per-callback scanner traces.

In a separate profiled run of `4115bff`, 13 shared Oxlint launches timed
out in one 50-edit wave. All 50 then ran individually, for 63 starts.
In an experiment allowing two seconds for shared Oxlint, another wave
had eight slow responses (5.049–5.115 s). Three callers timed out on
shared work and five spent 1.96–2.03 seconds waiting for replies.
All eight started individual checks and delivered the expected findings.
This reproduces a failure mode without identifying the original eight.

Keep the one-second Oxlint limit inside the two-second shared budget.
Extending it saves a retry at 1.25 seconds but loses a blocking finding
when a stalled batch precedes a 3.2-second individual scan in a fresh
five-second window. [Pressure tests](../../hooks/tests/test_scan_pressure.py)
exercise both cases. Withdraw pending work atomically on election timeout
so another leader cannot take a request already returning to direct work.
If taken first, keep the bounded reply path. After a timed wait returns
empty, poll once without waiting for a frame buffered before the caller
resumed. Preserve the deadline, content stamp and launcher checks.

## Recovery and startup comparison

The detector now compiles language and comment patterns on demand. In
32 alternating pairs with a cleared regex cache and precompiled Python
source, median module execution fell from 5.90 to 2.27 ms of process CPU.
Including source compilation it fell from 46.91 to 42.88 ms. This isolates
module execution from interpreter startup and scanner work.

Use the same two-wave workload against `d60ee16`. At ten workers all
four runs passed the 90 calls and both Fallow controls. Across two
comparisons, all 40 revised PostToolUse responses arrived within two
seconds. Total CPU seconds changed from 16.74 to 31.91 in forward order
and 33.83 to 29.99 in reverse order. Only the latter passed the 20%
comparison. Even the same baseline varied by a factor of two.

At 50 workers neither order established a clean comparison. Before the
last nonblocking poll, one revised run stopped on unexpected PreToolUse
output and one baseline run missed 11 Oxlint findings. Comparing just
the two complete runs would omit those failures. They used 181.16 and
183.32 CPU seconds, with 81 and 73 late posts respectively. The final
pair stopped on missing Oxlint coverage in both builds. The revised
build delivered 28/50 expected findings in wave one. The baseline
delivered 50/50 then 41/50. All these posts exceeded five seconds.
Keep this overload case open. Do not infer a speedup or a safe concurrency
limit from isolated stages.

To isolate scanner grouping, use the [peer test](../../hooks/tests/test_scan_peers.py)
rendezvous at publication with 50 threads, separate adapter state roots,
two workspaces, and one distinct updated Promise per file. Use the same
lane mapping as the sustained probe. In five bursts per build all 500
edits returned the exact finding and left no peer state. Four revised
bursts and all baseline bursts used eight Oxlint launches each. The
other revised burst used twelve. Each burst submitted exactly 50 targets.
This excludes concurrent interpreter startup, Git and Fallow.
