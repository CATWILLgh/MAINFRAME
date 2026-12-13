# Resource review evidence

Use the [quality contracts](../../CONTRIBUTING.md#run-the-quality-analyzer-contracts)
for acceptance. Treat the measurements below as local comparisons. The
[rule boundaries](../../hooks/README.md#resource-cost-advice) specify where
manual inspection still matters. See [Desktop callback timings](callback-latency.md)
for complete processes released together in groups of up to 50.

## Implementation decisions

- Use import and binding evidence before inferring an API. A pool can stall
  when a caller holding one connection waits for another. Check actual limits
  and waits with [Go](https://go.dev/doc/database/manage-connections) or
  [node-postgres](https://node-postgres.com/features/pooling). Check client
  lifetimes before moving construction out of a loop, as in
  [HTTPX](https://www.python-httpx.org/async/#opening-and-closing-clients).
- Check whether [regex compilation](https://docs.rs/regex/latest/regex/#avoid-re-compiling-regexes-especially-in-a-loop)
  repeats with identical inputs. For immediate iteration over
  [fully buffered lines](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/nio/file/Files.html#readAllLines(java.nio.file.Path)),
  confirm peak memory, stream lifetime and partial failure semantics.
- [PostgreSQL](https://www.postgresql.org/docs/current/queries-limit.html)
  and [SQLite](https://www.sqlite.org/rowvalue.html#scrolling_window_queries)
  can compute rows that a page discards. Compare the chosen
  [ordering plan](https://www.postgresql.org/docs/current/indexes-ordering.html)
  on representative data. A random sort and a block sample can select
  [different distributions](https://www.postgresql.org/docs/current/sql-select.html#SQL-FROM).
- Draining a [Python list](https://docs.python.org/3/library/collections.html#collections.deque)
  or [Rust vector](https://doc.rust-lang.org/std/vec/struct.Vec.html#method.remove)
  from the front can move the remainder on each removal. Distinguish an
  [array copy](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Array/slice)
  from a [Go reslice](https://go.dev/wiki/SliceTricks). Check aliasing and
  retained memory as well as work per item.
- [Method connectivity](https://www.isys.uni-klu.ac.at/PDF/1995-0043-MHBM.pdf#page=9)
  motivates reviewing explicit linked groups. The minimum sizes and exclusions
  are local noise controls. A split needs evidence about actual responsibilities.
- Check [retry safety and backoff](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/),
  [when a queued callback starts](https://github.com/sindresorhus/p-queue#addfn-options)
  and [when a transfer completes](https://www.php.net/manual/en/function.curl-multi-exec.php).
  Follow dependencies across callers before merging queues. Check cancellation
  at the transport and task boundary for [Go](https://pkg.go.dev/context),
  [Python](https://docs.python.org/3/library/asyncio-task.html#task-cancellation),
  [Tokio](https://docs.rs/tokio/latest/tokio/task/struct.JoinHandle.html) and
  [JS](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Promise/race).
- The [Semgrep CLI](https://docs.semgrep.dev/cli-reference) runs one native
  pass for combined rules. Bound the JSON read through a temporary file.
  A selectable diagnostic stream avoids [timed polling](https://docs.python.org/3.14/library/subprocess.html#subprocess.Popen.wait)
  on the tested Python runtime. Redirecting both streams to files added
  about 50 ms per native scan here.

## Local comparison on macOS ARM64

Baseline `031a8ff` and `ac5e7fa`, same tools and inputs. Median milliseconds
over seven warm calls to `_read_edit_scans` on one file with a five-second
budget. The last column counts Semgrep invocations after the change. Ruff,
Oxlint and other existing checks are included in the elapsed time.

| Input | Baseline | With rules | Semgrep |
| --- | ---: | ---: | ---: |
| TS identity function | 56.65 | 56.82 | 0 |
| Python print | 6.84 | 7.37 | 0 |
| TS pg checkout, TLS and concurrent fetch | 151.54 | 150.96 | 1 |
| Python list count in its own loop | 6.77 | 7.28 | 0 |
| Go per-item HTTP goroutine | 3.59 | 93.75 | 1 |
| Rust whole-file line iteration | 11.97 | 103.52 | 1 |
| TS disconnected class | 57.14 | 149.55 | 1 |

A separate warm allocation sample peaked at 2,086 vs 2,139 KiB of traced
Python allocations. Maximum single-child RSS was about 98 MiB in both
runs. These exclude aggregate parallel memory. The new native candidates
pay roughly one scanner startup. No additional analyzer package is required.

## Concurrent callbacks

Use isolated homes with the managed tools. Exercise the
[registered callback fixtures](../../tests/test_native_dispatch.py) with
unique files and operation IDs, a shared session, and a barrier per phase.
Check one copy of each expected label, silent replay and silent Stop. For
the heavy case combine the pg and mapped fetch fixtures with the TLS
fixture from [database advice](../../hooks/tests/test_database_advice.py).

On `ac5e7fa`, two and fifty mixed edits and fifty combined TS edits per
adapter returned all expected labels. At fifty concurrent edits the mixed
PostToolUse median/max was 1.68/2.67 s for Codex and 2.00/2.80 s for ZCode.
Combined TS reached 3.90/4.70 s and 3.94/4.84 s respectively. These are
observed callback times including startup. They do not predict live product
scheduling, agent inheritance or larger project costs.

With native metrics enabled, one ZCode callback in the initial combined
burst returned TLS advice and an unavailable notice for the other checks.
Native function scans ran even for nonexistent inputs and short results.
After excluding those scans, all 204 operations passed, followed by another
100 combined edits. Mixed median/max was 1.81/2.72 s for Codex and
1.83/2.77 s for ZCode. The slowest full callbacks across both combined runs
took 5.23 s and 5.05 s respectively. The five-second budget applies to
quality scanning within a callback. Keep the existing unavailable notice
and independent TLS check for saturation.

## Callback startup and contention

The [callback probe](../../tests/probes/quality_budget.py) exercises the
registered quality pre-check, combined post-edit, replay and Stop. It times
each command separately. It excludes other registrations, host scheduling
and model turns. Files and operation IDs are unique. Codex uses distinct
agent IDs in one session, ZCode shares the session. The combined fixture
requires one pg resource, one concurrency and one TLS warning, with no
unavailable notice. The complexity case checks Fallow output independently.

Local paired run on macOS arm64, ten logical CPUs, Python 3.14, Semgrep
1.164.0, Oxlint 1.67.0, Fallow 2.92.1 from npm, system Git, no optional
native metrics. Both revisions used identical commands in disposable homes
and repositories with one empty commit. Times below are milliseconds for
PostToolUse. CPU is the change in child user plus system CPU per callback
reported by getrusage. Each row represents one burst.

| Adapter | Workers | Median / max at `daa3251` | Median / max after | Mean child CPU before → after |
| --- | ---: | ---: | ---: | ---: |
| Codex | 1 | 576 / 576 | 464 / 464 | 600 → 344 |
| Codex | 2 | 570 / 578 | 361 / 361 | 596 → 361 |
| Codex | 50 | 4519 / 6127 | 3068 / 4257 | 910 → 651 |
| ZCode | 1 | 516 / 516 | 348 / 348 | 538 → 350 |
| ZCode | 2 | 514 / 514 | 348 / 349 | 531 → 347 |
| ZCode | 50 | 4810 / 6326 | 3047 / 4134 | 953 → 640 |

All 106 edits on each side passed the output checks in this pair. In an
earlier slower baseline burst only 64/100 passed at 50 workers. Two bursts
with the Git optimization returned all 100 each. Outside Git the updated
combined check peaked at 3098 ms for Codex and 3282 ms for ZCode. A separate
security-only Git burst with shared admission peaked at 3914 and 3968 ms.
Both adapters returned complexity advice with and without Git at 1 and 2
workers. Timing depends on load, repository size, CLI packaging and OS.
Keep timeouts and saturation recovery independent of these samples.

On synthetic 100 KB TypeScript inputs, three-run median Python CPU for
10,000 debugger markers fell from 166.6 to 24.2 ms. Parsing 1,000 simulated
Oxlint syntax diagnostics fell from 132.2 to 2.8 ms. Both comparisons
matched the complete original finding sequences and exclude analyzer time.

## Native callback comparison against `33ab960`

Same macOS host, tool versions and combined Git fixture as above. Enable
native metrics with each revision's own release build. Run the current
probe on the updated checkout first, then on the baseline, without other
builds. All 83 edits per adapter per revision passed, including silent
replay and Stop. Times in ms include callback startup.

| Adapter | Workers | Median before → after | p95 before → after | Max before → after | Mean child CPU before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Codex | 2 | 366 → 317 | — | 367 → 317 | 369 → 320 |
| Codex | 10 | 700 → 611 | — | 816 → 706 | 585 → 504 |
| Codex | 20 | 1417 → 1131 | 1697 → 1322 | 1718 → 1324 | 660 → 535 |
| Codex | 50 | 3279 → 2345 | 4410 → 3607 | 4422 → 3639 | 712 → 587 |
| ZCode | 2 | 354 → 314 | — | 355 → 315 | 353 → 317 |
| ZCode | 10 | 740 → 625 | — | 850 → 692 | 611 → 527 |
| ZCode | 20 | 1476 → 1256 | 1652 → 1484 | 1668 → 1523 | 666 → 567 |
| ZCode | 50 | 3714 → 2503 | 4942 → 3587 | 5001 → 3793 | 820 → 614 |

The five-second target is not guaranteed. Earlier, slower 50-worker
bursts returned all three labels for 23/50 Codex and 24/50 ZCode edits at
baseline. With staggered starts, 50/50 and 39/50 passed, of which 33 and
24 finished below five seconds. Maxima reached 5989 and 6767 ms. Eleven
ZCode edits lacked all three labels, with one shared unavailable notice.
These runs expose saturation risk. Host load was not controlled across
runs. A single Codex callback also varied from 508 to 893 ms after the
change. Keep failed callbacks visible when comparing timing results.

For one 15-byte regular file, median peak allocation tracked by Python
`tracemalloc` around `_read_source` fell from 2,133,244 to 10,379 bytes
over eleven warm reads. This excludes child processes and other callback
work. The input and analyzer output limits remain unchanged.

## Multiple files per edit against `a9b52cd`

The [batch probe](../../tests/probes/quality_budget.py) uses a disposable
Git repository with an empty commit and eight existing TypeScript files
per Codex patch. One file introduces an async Promise executor and another
crosses 100 function lines. The two signals exercise [Oxlint](https://oxc.rs/docs/guide/usage/linter/cli)
and the native parser separately. Check both once, then silent replay and
Stop. Run each revision with its own local release binary. The same macOS
host and tools as above produced these callback times in ms. CPU includes
child user and system time per PostToolUse callback.

| Concurrent patches | Pre median before → after | Post median before → after | Post max before → after | Post CPU before → after | Complete Post before → after |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 750 → 341 | 764 → 370 | 764 → 370 | 680 → 278 | 1 → 1 |
| 2 | 564 → 151 | 683 → 277 | 685 → 280 | 707 → 285 | 2 → 2 |
| 10 | 1097 → 279 | 1448 → 616 | 1472 → 631 | 1126 → 477 | 10 → 10 |
| 20 | 2163 → 627 | 3234 → 1547 | 3362 → 1656 | 1269 → 631 | 20 → 20 |
| 50 | 5631 → 1414 | 10301 → 6434 | 10764 → 6834 | 1637 → 1019 | 5 → 50 |

At 50 patches, 21 baseline Pre calls emitted unexpected output and 45
Post calls missed growth advice. All 50 updated Post calls still took over
five seconds. The scanner deadline does not bound the full command, which
also includes Fallow's project audit and checkpoint work.

For 24 short TS functions, nine warm, rotating comparisons checked the
complete ordered spans on every pass. Median elapsed time including CLI
launches was 62.48 ms for the previous parser, 55.85 ms for the updated
parser with individual requests, and 6.58 ms for three batches of eight.
The combined release binary grew by 3,024 bytes on this host.

Both adapters now read events and Fallow postimages in small chunks.
Median peak Python allocations over eleven warm reads fell from 4,194,650
to 8,768 bytes for a 42-byte pipe event and from 2,132,450 to 17,938 bytes
for a 15-byte regular file. These figures exclude the rest of the callback.

Single-file edits cannot share analyzer startup. ZCode Write and Edit each
identify one path. For both adapters, the combined single-file fixture
still showed substantial run-to-run variation at 50 workers:

| 50 workers per adapter | Codex complete | ZCode complete | Codex / ZCode max ms |
| --- | ---: | ---: | ---: |
| Baseline | 50 | 50 | 3521 / 3453 |
| First updated run | 49 | 49 | 4060 / 4747 |
| Diagnostic repeat | 50 | 50 | 5739 / 5911 |
| Slower baseline | 49 | 44 | 5978 / 6724 |
| Slower updated run | 45 | 48 | 6670 / 6354 |
| After skipping web rereads for known non-candidates | 50 | 50 | 4611 / 4605 |

The first updated run had three unavailable notices across 20 and 50
workers despite all three required labels. The slower pair lost database
and concurrency labels on seven edits per revision. Two baseline edits
also lacked TLS advice. The final 20-worker run passed with maxima of
1417 and 1583 ms. No consistent single-file latency gain or guaranteed
upper bound follows from these samples. Keep separate timing and coverage
checks for the single-file and multiple-file cases.

## Tracked edits against `30c56ef`

In [Fallow 2.92.1](https://github.com/fallow-rs/fallow/blob/v2.92.1/crates/cli/src/audit.rs#L1053-L1146)
both gates use the same head analysis. The
[JSON writer](https://github.com/fallow-rs/fallow/blob/v2.92.1/crates/cli/src/audit_output.rs#L351-L428)
adds attribution for `new-only`. On one tracked line replacement, a complete
negative screen avoided the temporary base worktree and reduced traced Git
built-ins from 22 to 14. With a candidate the two passes used 36. Never
reuse another edit's Git state. Preserve explicit
[optional-lock settings](https://git-scm.com/docs/git#Documentation/git.txt-GITOPTIONALLOCKS).

Paired macOS ARM64 runs used release binaries and disposable Desktop homes.
Each worker replaced one line in its own committed TS file. Both adapters
ran 1, 2, 10, 20 and 50 workers with replay and Stop. Times below are
milliseconds per PostToolUse callback at 50 workers. Child CPU is a mean.

| Fixture | Adapter | Median before → after | Max before → after | CPU before → after | Complete before → after |
| --- | --- | ---: | ---: | ---: | ---: |
| Update | Codex | 2590 → 1765 | 3843 → 2541 | 643 → 415 | 50 → 50 |
| Update | ZCode | 3062 → 1948 | 4289 → 2717 | 708 → 460 | 50 → 50 |
| Large complexity edit | Codex | 2217 → 2360 | 3178 → 3483 | 539 → 561 | 49 → 49 |
| Large complexity edit | ZCode | 2539 → 2145 | 3235 → 3185 | 548 → 545 | 50 → 50 |

Load varied. An earlier update comparison showed smaller median gains
(1825 → 1686 and 1986 → 1893). Before the 1 KiB cap, screening a single
line containing 35 branches cost about 20% more CPU. Whole-file edits
and larger diffs now retain one audit. A short edit with a candidate,
including inherited complexity, still costs another launch within the same
seven seconds. In the threshold case both adapters reported all 50 expected
functions, with maxima of 4814 and 5404 ms. Only 31 ZCode calls finished
under five seconds. The scanner deadline does not bound PostToolUse.
Concurrent full audits can still race. A separate trace of 350 audits
showed one failed Git worktree add while reading another registration's
`commondir`. The two missing Codex reports above were unavailable. Their
exact cause is unknown. A traced repeat passed 50/50 per adapter with
maxima of 6533 and 6518 ms. Private temporary directories left stale Git
registrations in stress tests.

Despite [upstream 3.x gains](https://github.com/fallow-rs/fallow/releases/tag/v3.55.0#performance),
five rotating warm samples of the bare CLI on a 500-file fixture gave
median `new-only` times of 162 ms on 2.92.1 and 174 ms on 3.57.0. Median
child CPU rose from 345 to 622 ms. Recheck on representative projects
before changing the dependency.

## Private HEAD snapshots against `815b5f9`

The [pinned Fallow implementation](https://github.com/fallow-rs/fallow/blob/v2.92.1/crates/cli/src/base_worktree.rs#L17-L59)
requests a detached checkout for full comparisons. The verified launcher
serves that request with [Git read-tree](https://git-scm.com/docs/git-read-tree)
in a fresh directory using a [separate index](https://git-scm.com/docs/git#Documentation/git.txt-GITINDEXFILE).
This still materializes files, including configured checkout filters. It
avoids updating shared worktree registrations or running their cleanup.
The [discovery queries](https://github.com/fallow-rs/fallow/blob/v2.92.1/crates/core/src/changed_files.rs#L225-L269)
return the same path list to each analysis within one invocation. Repeat
the Git trace and attribution checks on any Fallow upgrade.

Five alternating warm runs per fixture on macOS ARM64, Fallow 2.92.1 and
system Git 2.39.5 used both generated launchers. Median times in ms below
include detector and launcher work. Counts come from separate Git traces.

| Edit | Git commands before → after | Elapsed before → after | Child CPU before → after |
| --- | ---: | ---: | ---: |
| No candidates | 14 → 5 | 71 → 62 | 55 → 46 |
| New complex file | 22 → 8 | 77 → 73 | 86 → 72 |
| New complexity | 22 → 8 | 78 → 71 | 86 → 69 |
| Inherited complexity | 36 → 13 | 142 → 128 | 135 → 111 |
| New complexity with 500 companion files | 22 → 8 | 183 → 171 | 358 → 294 |

Interpreter cost matters for short Git calls. The same full edit with
the system `/bin/sh` took 97 ms versus 78 ms before. The measured
improvements above use `/bin/dash`. No additional shell is installed.

The registered callbacks used native release builds in disposable profiles.
With 50 concurrent edits per adapter, each case returned 50 correct
PostToolUse results on both revisions. The table shows elapsed milliseconds.
Separate traced runs with two workers verified zero Git worktree commands,
one private checkout per positive edit and none for the negative case.

| Edit | Adapter | Median before → after | Max before → after |
| --- | --- | ---: | ---: |
| No candidates | Codex | 1736 → 2302 | 2394 → 3261 |
| No candidates | ZCode | 1737 → 2875 | 2403 → 4017 |
| Large complexity edit | Codex | 1966 → 1959 | 2965 → 3019 |
| Large complexity edit | ZCode | 2170 → 2027 | 3176 → 3173 |
| Short threshold crossing | Codex | 2479 → 2401 | 3739 → 3566 |
| Short threshold crossing | ZCode | 2879 → 2983 | 3965 → 4103 |

In a second 50-worker run without candidates, the medians moved in the
opposite direction. Codex went from 3797 to 3554 ms and ZCode from 3949
to 3206 ms. All 100 updated calls passed, with maxima of 4812 and 4383 ms.
This establishes isolation for the traced route, with no reliable speedup
or five-second guarantee for the complete callback. A hard kill of the
parent can still interrupt cleanup of the private directory.
