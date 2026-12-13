# Desktop callback budgets

Local macOS ARM64, 10 logical CPUs, Python 3.14, Semgrep 1.164.0, Oxlint 1.67.0
and Fallow 2.92.1. Compare `559dcd9` and `a3012f5` with the same
[probe](../../tests/probes/quality_budget.py) and the corresponding combined
release binaries. Follow the [setup](../../CONTRIBUTING.md#run-the-quality-analyzer-contracts)
with the source executables on PATH and `MAINFRAME_TEST_NATIVE_BINARY` set.
Use fresh temporary profiles and `--git` for all cases. To test an older
checkout, run the current probe by absolute path from that checkout with
`PYTHONPATH=tests:hooks/tests:.`.

Each phase releases all workers from one barrier and times the full registered
quality command through process exit. This includes scheduling, startup and
coordination within the burst. The four phases are measured separately.
Other registrations, Desktop scheduling and model time are outside the probe.
Codex has distinct agents in one session. ZCode shares the recipient and
requires one checkpoint at the edit threshold. Every operation has its own file
and tool ID. A new profile's first use can be substantially slower.

## Combined TypeScript creation

Use `--case combined --workers 1 2 5 10 20 50`. Require the TLS, pg resource
and concurrency locations plus Fallow's unused-file result. Reject missing,
duplicate, misplaced and unavailable results. Replay and Stop must stay quiet.

One burst per row, milliseconds. Each nearest-rank p99 equals the maximum
at these sizes. For fewer than 20 samples p95 also equals the maximum.
The one-worker rows are individual observations. CPU per call is summed child user
and system time divided by invocations. Elapsed times include waits.

| Adapter | Calls | Target p95 | Baseline p95 | Final p50 | Final p95 | Final max | Correct under 2 s | CPU per call |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| codex | 1 | 200 | 533 | 810 | 810 | 810 | 1 | 328 |
| codex | 2 | 400 | 311 | 262 | 263 | 263 | 2 | 311 |
| codex | 5 | 400 | 371 | 354 | 363 | 363 | 5 | 431 |
| codex | 10 | 700 | 653 | 603 | 670 | 670 | 10 | 498 |
| codex | 20 | 1000 | 1345 | 1316 | 1525 | 1530 | 20 | 553 |
| codex | 50 | 2000 | 3419 | 2519 | 3546 | 3581 | 15 | 606 |
| zcode | 1 | 200 | 284 | 237 | 237 | 237 | 1 | 288 |
| zcode | 2 | 400 | 303 | 244 | 245 | 245 | 2 | 300 |
| zcode | 5 | 400 | 387 | 333 | 349 | 349 | 5 | 412 |
| zcode | 10 | 700 | 777 | 557 | 628 | 628 | 10 | 491 |
| zcode | 20 | 1000 | 1270 | 1049 | 1258 | 1264 | 20 | 520 |
| zcode | 50 | 2000 | 3359 | 2495 | 3458 | 3482 | 17 | 593 |

Both adapters met the p95 targets at 2, 5 and 10 workers in this run.
The baseline returned 17 replies inside two seconds per adapter at 50.
An intermediate run before the last PHP parser change returned 15 and 16.
A second comparison ran only 50 workers, final first. Codex p95 was
3168 ms vs 3319 ms baseline, ZCode 3054 vs 3157. The final version
returned 18 and 24 replies inside two seconds vs 18 and 20 baseline.
The direction changed between runs. There is no reliable improvement
at 50. Both final runs missed median 1 s, p95 2 s, p99 2.5 s and max 3 s.

Fifty callbacks at 0.52–0.61 CPU seconds each required roughly 26–30 CPU
seconds. Ten logical CPUs provide at most 20 CPU seconds in two seconds.
A two-second goal on this host would require reducing CPU below 400 ms
per callback on average, with room for scheduling and other processes.
Changing the wait limit alone would risk losing findings.

## Other cases and phases

Each entry below is a 50-worker burst. Times are milliseconds. Use the same
worker list for `update`, 1/2/50 for `clean` and 1/2/10 then 20/50 for `batch`.
The first three rows use the combined case.

| Phase or case | Codex p95 / max | ZCode p95 / max | Codex under 2 s | ZCode under 2 s |
| --- | ---: | ---: | ---: | ---: |
| PreToolUse | 800 / 806 | 782 / 788 | 50 | 50 |
| Replay | 907 / 918 | 933 / 962 | 50 | 50 |
| Stop | 765 / 778 | 847 / 855 | 50 | 50 |
| Tracked update, PostToolUse | 2570 / 2579 | 2668 / 2692 | 27 | 25 |
| Clean creation, PostToolUse | 2664 / 2704 | 3136 / 3148 | 28 | 21 |
| Eight-file patch, PostToolUse | 5652 / 5663 | — | 0 | — |

The first batch probe expected a single 99-line partial clone even when
concurrent patches repeated eight files. After correcting the probe, the
rerun required the six displayed locations and the count of two hidden
matches. At 10 workers the maximum was 550 ms and at 20 it was 1312 ms.
At 50 patches (400 files), all 50 results were correct, but only eight
finished within five seconds. The baseline had two within five seconds,
p95 5748 ms and max 5755 ms. A host enforcing five seconds could lose most
replies. ZCode's single-file Write and Edit cannot express this fixture.

Across the final runs above, including the 50-worker repeat, all 2,564
phase calls passed the content checks. The probe allows 21 seconds per
process to observe late replies. Peak child RSS including setup reached
103,920 KiB on single-file cases and 149,136 KiB on patches. Aggregate
memory under concurrency remains unmeasured.

## Isolated costs

- Profiling a warm combined edit showed sequential Oxlint and Semgrep waits
  of roughly 55 and 80 ms. A single worker now overlaps them on eligible
  snapshots under the original [context deadline](https://docs.python.org/3/library/contextvars.html).
  Batched Oxlint and completion checks keep their original sequencing.
- Direct `mainframe-before-shell` dispatch across 16 literal Git and
  `rg --files` reads per product fell from a median 58.25 to 2.12 ms on
  Codex and 49.29 to 2.23 ms on ZCode without a session database.
  These exclude the wrapper. ZCode still needs Python to refresh existing
  session state.
- A 120,000-character TypeScript marker pass fell from 15.78 to 0.75 ms
  on plain statements. At 124,000 characters with strings and comments
  it fell from 13.78 to 6.48 ms. Nine warm calls per sample. Matched
  masked text, comments and spans on 15,000 seeded inputs across 30 profiles.
- Python in-process review of 801 functions with Ruff stubbed fell from
  33.82 to 26.58 ms median over nine runs. The successful parse lives only
  within the edit. The [cache](https://docs.python.org/3/library/functools.html#functools.lru_cache)
  releases its references before returning to the caller.
- The combined release grew from 15,547,872 to 15,565,440 bytes. No new
  grammar, managed analyzer, service or persistent cache was added.
