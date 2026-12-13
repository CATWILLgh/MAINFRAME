# Resource review evidence

Use the [quality contracts](../../CONTRIBUTING.md#run-the-quality-analyzer-contracts)
for acceptance. Treat the measurements below as local comparisons. The
[rule boundaries](../../hooks/README.md#resource-cost-advice) specify where
manual inspection still matters.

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
