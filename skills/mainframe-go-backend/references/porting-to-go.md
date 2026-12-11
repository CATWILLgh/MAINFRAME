# Move backend behavior to Go incrementally

## Choose a useful slice

Start from the migration goal. Consolidating the stack can justify a port
without a speed claim. For a performance goal, [measure the whole request
or job](../../mainframe-testing/references/performance.md#choose-the-workload-and-what-passes)
and separate computation from database, network and queue waits.

Trace real entrypoints, including dynamic routes, middleware, scheduled jobs,
consumers, configuration and failure paths. Match each in-scope behavior to
its callers, state and effect owners, current implementation and evidence.
Cross-check generated inventories against registration and usage. Flag
uncovered cases and intentional differences. For assessment alone, stay
read-only and rank slices by value, coupling, risk and ease of verification.

Choose a bounded route, job or operation that can be tested and switched
independently. Preserve transaction boundaries. Use idiomatic Go behind the
existing contract. Reuse the current dispatcher when possible. A temporary
bridge needs a specific compatibility gap, owner and removal condition.

## Compare before switching

Pin the baseline revision, configuration and starting state. Exercise the
original and Go through equivalent entrypoints on independent copies of that
state. Use synthetic or authorized sanitized inputs, including existing tests,
withheld cases, invalid input, denial, retries and partial failures.

- Compare the [HTTP contract](http-and-security.md), error mapping and
  durable results. Check omitted, null and zero values, nil versus empty
  slices, large IDs, time precision, ordering and Unicode where relevant.
  Normalize only differences the contract permits.
- Check committed rows, emitted jobs, acknowledgements, files and outbound
  calls for content, count and order where required. Capture external effects
  at isolated test boundaries. Never duplicate live writes for comparison.
- Preserve independent assertions. Turn mismatches into regressions. Resolve
  conflicts with intended behavior explicitly. Recheck the original for drift
  when it changes before refreshing expectations.

Optional tools such as `go-anything` can execute the workload, save inputs,
change routing or agent configuration and invoke other agents. Check the
chosen operation and its scope first. Inspect skipped cases and untested
effects even when replay passes.

## Prove the handoff

Track which implementation handled each case separately from whether the
result matched. Allow legacy routing for unmigrated work only as planned.
Give each mutation one active owner across versions. Fence old workers and
reconcile [uncertain writes](integrations-and-resilience.md) before retrying.
Check [data compatibility](../../mainframe-testing/references/migrations.md)
through rollout and rollback when persisted contracts change.

Before retiring the old path, exercise the migrated scope with the original
unavailable in isolation. Require coverage of the agreed contract, no hidden
fallback, working recovery and retained regression checks. Report remaining
legacy dependencies and gaps separately from the cases that passed.
