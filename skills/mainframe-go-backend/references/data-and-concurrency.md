# Data and concurrency

Use the project's concrete database API and engine semantics. Trace query,
transaction and connection ownership, constraints, isolation, lock order, pool
limits, cancellation, callers, and externally visible outcome. On every exit,
close rows, finish transactions and return dedicated connections with
`sql.Conn.Close` or `pgxpool.Conn.Release`. Check iteration errors and scan
single rows. Close pgx batch results and check the error before reuse.

Keep related state changes and audit/history records in one transaction when
they describe one outcome. Use constraints, ordered row locks, compare-and-set
updates, or another engine-backed mechanism for invariants exposed to concurrent
writers. Application prechecks alone may race. Choose lock strength deliberately
and keep a stable lock order across code paths.

End transactions and release locks and pooled connections before slow
external I/O, retries or sleeps unless the protocol requires otherwise and
the measured capacity cost is acceptable. Deferred cleanup runs at function
exit. Measure acquisition to release on slow paths. Revalidate mutable inputs
after reacquiring a lock. Keep required external effects [recoverable](../../mainframe-testing/references/provider-queues.md#depend-on-a-result).
Count every simultaneously retained pooled and dedicated connection.
Prove progress at minimum supported capacity. A second connection can prevent
self-deadlock, but it also changes the resource bound and atomicity model.

When background writes and a user request contend, identify the lock holder,
waiting query, and time spent waiting. Reproduce overlap with the actual
engine. Verify that the request can progress at the intended capacity or
returns its defined bounded failure without losing or duplicating work.

Treat context cancellation, serialization conflicts, deadlocks, and stale
versions as defined outcomes. For retryable aborts bound retries of the whole
transaction including decisions. Use `errors.Is` with the selected database package's
documented sentinel errors rather than comparing error text.

For query cost or blocking use [diagnosis](../../mainframe-testing/references/performance.md#diagnose-database-cost-and-blocking).
For index decisions use [index checks](../../mainframe-testing/references/performance.md#prove-index-usefulness-and-cost).
Check SQL and bindings emitted by the Go client against read benefit,
write cost and concurrent progress where each is at risk.

For schema, migration, index, constraint, or backfill changes, use the shared
[migration method](../../mainframe-testing/references/migrations.md). Inspect the
project runner's actual Go transaction and connection handling.

Database collation and Unicode behavior are part of correctness. Verify
case-insensitive or normalized uniqueness with the actual engine and locale
instead of assuming a lowercase expression covers every script.
