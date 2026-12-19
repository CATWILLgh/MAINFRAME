# Data and migrations

Use the project's actual data layer and database semantics. Do not assume PostgreSQL, SQLAlchemy, Django ORM, or any other engine or library. Trace the query, transaction owner, constraints, isolation behavior, connection lifecycle, callers, and externally visible outcome.

Keep a unit of work bounded to one request, job, or explicit operation unless the library documents another safe pattern. For SQLAlchemy, do not share `Session` or `AsyncSession` instances across concurrent threads or tasks. Keep factory lifetime distinct from session lifetime. After a failed flush or transaction, follow the library's required rollback and cleanup behavior.

Make atomicity explicit. Keep related writes and state transitions in the intended transaction, and schedule irreversible side effects only at the correct commit boundary. Use constraints and atomic operations for invariants that concurrent writers can violate. Application checks alone may race.

Distinguish transaction exit from connection release. A SQLite connection
context commits or rolls back without closing. Pair asyncpg checkouts with
`async with` or release in `finally`, including cancellation. Where possible,
release before queue, quota or network waits and recheck mutable inputs after
reacquiring. Measure holder, waiter and request progress on the actual engine.

Review loading strategy and query count at the affected path. Avoid accidental lazy I/O after a session closes, implicit I/O in async code, unbounded reads, per-row queries, and serialization that changes query behavior.

For query cost or blocking use [diagnosis](../../mainframe-testing/references/performance.md#diagnose-database-cost-and-blocking).
For index decisions use [index checks](../../mainframe-testing/references/performance.md#prove-index-usefulness-and-cost).
Check actual ORM/client SQL and bindings against read benefit,
write cost and concurrent progress where each is at risk.

For schema, migration, index, constraint, or backfill changes, use the shared
[migration method](../../mainframe-testing/references/migrations.md). Inspect the
active framework's migration graph, generated operations, transaction settings,
and actual runner.

For engine-specific behavior use the actual database under the shared
[local and CI rules](../../mainframe-testing/references/local.md). Verify
dialect, isolation, locking, constraints and migration behavior there.
