# Data access and migrations

## Active data boundary

- Identify the actual database, client or ORM, schema owner, migrations, connection lifecycle, and transaction boundary used by the affected path.
- Preserve the installed data-access mechanism and major version. Do not introduce a second ORM or database abstraction for convenience.
- Select only required fields and relations. Correct demonstrated query or loading problems rather than imposing universal eager loading or repository patterns.
- Parameterize raw queries and preserve the target engine's types, collation, null, transaction, locking, isolation, constraint, and index semantics.
- Use the transaction client throughout when operations need atomic commit, a consistent snapshot or shared locks. Verify isolation, callback, nesting, retry, timeout and connection behavior on the installed client.
- Make concurrency ownership explicit. A read followed by a write is not atomic unless the database contract makes it so.
- Own pools and clients once per intended process or request lifecycle. Prevent connection multiplication in hot-reload, serverless, worker, and test environments.
- Return a checked-out `pg` client in `finally`. Release transactions and pool slots before queue, quota or network waits where possible, including Prisma callbacks. Measure holder, waiter and request progress on the actual engine.
- Check emitted queries before rewriting awaited loops. Prisma can batch compatible lookups in the same tick. Unbounded `Promise.all` can saturate the pool.

For query cost or blocking use [diagnosis](../../mainframe-testing/references/performance.md#diagnose-database-cost-and-blocking).
For index decisions use [index checks](../../mainframe-testing/references/performance.md#prove-index-usefulness-and-cost).
Check client/ORM SQL, bindings and prepared queries against read benefit,
write cost and concurrent progress where each is at risk.

## Schema and data rollout

Use the shared [migration method](../../mainframe-testing/references/migrations.md)
for schema, migration, index, constraint, or backfill changes. Inspect generated
SQL and the actual CLI or deployment runner, including transaction opt-outs.

Use the actual engine for engine-specific behavior under the shared
[local and CI rules](../../mainframe-testing/references/local.md). Shared or
live migrations and data transformations require authority for that target.

See [Prisma documentation](https://www.prisma.io/docs/orm), [TypeORM documentation](https://typeorm.io/docs/), [Drizzle documentation](https://orm.drizzle.team/docs/overview), and [PostgreSQL documentation](https://www.postgresql.org/docs/current/). Use the owning documentation for any other active engine or client.
