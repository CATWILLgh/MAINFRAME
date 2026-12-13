# Desktop callback budgets

See [Python startup and Fallow](#python-startup-and-fallow) for the latest
comparison and [concurrent launches](#coalescing-simultaneous-edits) for
saturation failures. The earlier measurements establish the baseline protocol.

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

## Coalescing simultaneous edits

Compare `af89937` and the change to [scanner coordination](../../hooks/quality/scan_peers.py)
using the same native binary and versions above. The additional Python
support needs no service, installation step or persistent cache. The build
completed with a local debug-symbol stripping warning. Use the same binary
on both sides when comparing callbacks.

The [FIFO transport](https://man7.org/linux/man-pages/man7/fifo.7.html)
uses short-lived names in the private profile directory. The kernel carries
the data. Normal exit removes the names and a later exchange can reclaim
abandoned FIFOs over a minute old. Only eligible edits pay the collection
window. Each analyzer still uses its own private temporary directory.
[Oxlint](https://oxc.rs/docs/guide/usage/linter/cli) runs with one thread.
Validate generated target names and file count. Require
[Semgrep JSON](https://docs.semgrep.dev/semgrep-appsec-platform/json-and-sarif)
to identify every scanned file exactly, including files with zero findings.
Keep each [Fallow audit](https://fallow.tools/docs/cli/audit/) separate.
Another edit can change the project graph or introduce a clone involving
the current file. A merged diff cannot establish which edit owns it.

An earlier run under load returned 50/50 correct heavy edits on Codex
(p95 5240 ms) and 23/50 on ZCode (10526 ms). The other 27 lacked all
three expected scanner findings. The host also slowed on unrelated phases.
The following update run was interrupted to stop stressing the machine.
A focused test reproduced an avoidable early fallback when a shared scan
needed 1.6 s. The first implementation allowed 1.25 s and collected for
18 ms. The revised version collects for 28 ms, allows up to 2 s within
the original deadline and reserves 2.85 s for individual work. Neither
the cause of every miss nor reliability under arbitrary saturation is
established.

### Timing and coverage

Use `--git --case combined --workers 1 2 5 10 20 50` without launch
counting. Timings in ms for one burst per row, CPU in ms per callback.
The baseline here was collected earlier in the session.

| Adapter | Workers | Baseline p95 | Revised p50 | Revised p95 | Revised max | CPU before → after | Correct under 2 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| codex | 1 | 697 | 611 | 611 | 611 | 336 → 339 | 1 |
| codex | 2 | 263 | 294 | 295 | 295 | 318 → 246 | 2 |
| codex | 5 | 384 | 331 | 341 | 341 | 434 → 239 | 5 |
| codex | 10 | 646 | 503 | 525 | 525 | 493 → 331 | 10 |
| codex | 20 | 1287 | 1432 | 1466 | 1468 | 520 → 487 | 20 |
| codex | 50 | 3541 | 3395 | 4159 | 4229 | 557 → 609 | 0 |
| zcode | 1 | 241 | 354 | 354 | 354 | 292 → 396 | 1 |
| zcode | 2 | 688 | 346 | 350 | 350 | 592 → 297 | 2 |
| zcode | 5 | 340 | 477 | 487 | 487 | 414 → 346 | 5 |
| zcode | 10 | 645 | 819 | 833 | 833 | 493 → 466 | 10 |
| zcode | 20 | 1311 | 2072 | 2435 | 2449 | 518 → 635 | 7 |
| zcode | 50 | 3657 | 4575 | 4721 | 4961 | 574 → 661 | 0 |

All 704 revised phase calls passed the content checks. When the original
code ran immediately afterwards at 50 workers, only 16 Codex and 25 ZCode
post-edit responses passed. Baseline p95 reached 9010 and 7708 ms. Both
revisions varied substantially with host load. For example, the 50-worker
Codex replay p95 rose from 919 to 1393 ms despite no scanner work
in that phase. These samples do not demonstrate a stable end-to-end
speedup or a two-second guarantee.

### Actual launches

Separate runs used `--count-launches --git` with 50 workers. Counters
in the disposable launchers record only tool names across the four phases.
On `mixed`, four workers first produced one launch per tool on each
adapter. Each file had a different expected line and one of four outcomes
(clean, Oxlint only, Semgrep only, both). All files reached both scanners.
The combined and mixed cases normally need a launch per tool per edit.
The patch case already grouped eight files within each edit on each pass.

| Case | Adapter | Oxlint | Semgrep | Correct posts | Correct under 5 s |
| --- | --- | ---: | ---: | ---: | ---: |
| Combined | Codex | 11 | 11 | 50 | 50 |
| Combined | ZCode | 16 | 15 | 50 | 50 |
| Mixed | Codex | 26 | 19 | 50 | 50 |
| Mixed | ZCode | 20 | 20 | 50 | 50 |
| Eight-file patch | Codex | 20 | 0 | 50 | 0 |

All 1,032 phase calls in the instrumented runs passed their content checks.
Combined p95 was 2921 ms on Codex and 3190 ms on ZCode, with 0 and 11
correct posts under two seconds respectively. For the patch case, p95
reached 7136 ms and max 7144 ms. This fixture repeats the same eight
sources across callers. Distinct groups cannot share that Oxlint work.
A five-second cutoff could drop every patch reply. Peak child RSS including
setup reached 144,032 KiB on that run. This excludes simultaneous siblings.

## Python startup and Fallow

Compared with `0df721b` on the same platform and tool versions. Registered
commands are unchanged. Rebuild the native dispatcher with the updated
bridges. A previous dispatcher falls back to Python when the bridge differs.
Bounded updates list verified older files they keep in `preserved_hook_files`.

Twenty alternating warm pairs per adapter used the quality command alone
in a temporary non-Git directory. Median elapsed ms for a PostToolUse
missing its operation ID fell from 102 to 47 on Codex and 67 to 31 on ZCode.
An empty Stop went from 99 to 96 and 68 to 66 respectively. Valid edits
still need workspace discovery and state checks.

For eight 100-line replacements with 98 repeated lines, the median cost
of formatting the eight diffs in process fell from 7.64 to 0.06 ms over
101 samples. The renderer matched [difflib](https://docs.python.org/3/library/difflib.html#difflib.unified_diff)
on all 132,496 ordered pairs of sequences of length 0–5 over three lines.
Use the standard matcher for ambiguous alignment or replacements with
either side at least 200 lines. The verified launcher now uses one
[Git invocation](https://git-scm.com/docs/git#Documentation/git.txt---work-treepath)
instead of two to discover the repository and populate the private checkout.
Each audit retains its own diff, Git view and attribution.

The full probe ran combined edits on both adapters and eight-file patches
on Codex at 1, 2, 5, 10, 20 and 50 workers, then repeated at 2 and 50.
Tracked updates ran at 1, 2, 10 and 50. All 2,184 revised phase calls passed
content checks including replay and Stop. Times below are milliseconds for
50 PostToolUse callbacks, baseline → revised, CPU per call.

| Case | First p95 | Repeat p95 | Repeat CPU | Revised under 2 s (first / repeat) |
| --- | ---: | ---: | ---: | ---: |
| Codex combined | 2395 → 3574 | 4029 → 3214 | 625 → 504 | 0 / 1 |
| ZCode combined | 2667 → 3597 | 3803 → 3607 | 608 → 602 | 6 / 4 |
| Codex eight-file patch | 6749 → 7937 | 7205 → 5866 | 1141 → 965 | 0 / 0 |

The direction reversed between runs. These results establish savings in
specific stages only. At 50 workers all combined responses finished within
five seconds, but just one of 100 patch responses did. Peak child RSS in
the patch repeats was 134,112 → 147,728 KiB including setup. Setting
`FALLOW_THREADS=1 RAYON_NUM_THREADS=1` on the baseline gave a patch p95
of 7352 ms. No worker cap or shared audit cache was introduced.

A separate check exposed a probe error on both revisions. Concurrent
complexity fixtures repeat branches across files. The probe now requires
the exact additional Fallow clone (37, 6 or 17 lines for creation, large
update or threshold crossing). All three Git cases passed on both adapters
at 1, 2 and 10 workers, including snapshot traces on the two update cases.
These diagnostic runs are outside the timing comparison.

## Callback costs

On the same host and versions, run the current probe with `--profile --git
--workers 10 50` for `combined` and `batch`. The table shows milliseconds
per callback at 50 workers on 4b6152e, rounded. Each cell gives wall / CPU.

| Stage | Codex combined | ZCode combined | Codex eight files |
| --- | ---: | ---: | ---: |
| Python | 1745 / 133 | 1587 / 132 | 4358 / 161 |
| Module loading | 283 / 55 | 274 / 56 | 251 / 53 |
| SQLite write admission | 61 / 0.7 | 2 / 0.3 | 83 / 0.7 |
| Fallow | 536 / 117 | 263 / 119 | 3106 / 567 |

The probe observes Python through bridge return, including waits. Python CPU
covers the process since startup. Nested spans use thread CPU. Child wall
includes spawn through reap and CPU uses [wait4](https://docs.python.org/3/library/os.html#os.wait4)
for each PID including reaped descendants. Stage totals overlap. Do not
sum rows or use profile runs for release timings. Max wall is the largest
per-callback total for that stage. Entry spans end upon admission or failure.
A screen request does not prove which gate ran. Use `--check-snapshot` on
tracked updates to trace Git separately.

### Fallow reuse boundary

With 2.92.1, commit a package whose main is `index.ts` containing `export {};`.
Add untracked `new.ts` containing `export const item = 1;`. Feed the same
`git diff --no-index /dev/null new.ts` to each `fallow audit --base HEAD
--gate new-only --root "$PWD" --diff-stdin --format json --quiet --no-cache`.
Changing only the entry point to `export {item} from "./new";` and back
produced 1, 0, 1 unused files. Even an exact edit and HEAD cannot identify
the live graph. A shared checkout is also unsafe because the same commit
can produce [path-dependent filter output](../../tests/test_fallow_snapshot.py).
Keep Git object sharing, private snapshots and process-local discovery.

## Repeated scanner inputs

Compared with 4b6152e using `--git --count-launches --workers 20 50`.
At 50 workers the same TLS example in different files (`--case security`)
used 19 → 7 Oxlint and 12 → 8 Semgrep launches on Codex, 16 → 10 and
12 → 10 on ZCode. For distinct `mixed` edits the respective counts were
13 → 9 and 11 → 10, 10 → 11 and 9 → 10. For Codex `batch`, Oxlint used
22 → 23 launches across both passes. Scheduling changes group sizes.
These observations do not establish a general speedup. All bursts passed
content and ownership checks. [Transport tests](../../hooks/tests/test_peer_transport.py)
synchronize publication to check both bounds independently of analyzer
startup. [Scanner tests](../../hooks/tests/test_scan_peers.py) compare
individual output and force incomplete-manifest recovery for duplicates.
