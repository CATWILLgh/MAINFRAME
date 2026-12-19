# Design and verify a database operation

Before coding or reviewing, name the business rule, every competing path
(including imports and repairs), and a sequence of reads, writes or failures
that would break it. Check the actual engine, client, isolation and read route.
Use the simplest operation that protects the rule under that sequence.

## Apply ACID to the outcome

- **Atomicity.** One statement may suffice. Commit related writes together
  through the transaction's client, including required history and durable
  work. Check affected rows and commit errors. Roll back on partial failure.
  An HTTP effect cannot roll back with SQL. For required follow-up work use
  a [recoverable handoff](provider-queues.md#depend-on-a-result).
- **Consistency.** Enforce invariants across all writers. Prefer constraints
  and conditional updates. To reserve stock, decrement only if enough remains
  and insert the reservation in the same transaction only on success. Handle
  zero matches and duplicate intents explicitly.
- **Isolation.** Decide which reads need one snapshot, which need a prior
  write visible and which decisions must exclude a competing change. Check
  replica lag. PostgreSQL Read Committed can change snapshots between
  statements. Even Repeatable Read can let two workers check the same total
  and insert different rows that together exceed a limit. Row locks on the
  matches cannot lock an absent PostgreSQL row. Use a constraint, a shared
  guard updated by every writer before rechecking, or a serializable protocol
  covering all participants. Verify visibility after waiting on the chosen engine.
- **Durability.** Define what acknowledged success must survive, including
  failover where promised. Verify persistence and replication settings when
  relevant. Preserve that guarantee when tuning. A lost commit reply leaves
  the outcome unknown. Reconcile by stable operation identity. A missing row
  can mean replica lag or a commit still in flight. Replay only after confirmed
  abort or with atomic duplicate protection covering the effect.

## Bound contention and prove progress

Acquire only necessary locks in a consistent order. Keep the protected work
short. Measure acquisition to release across slow paths. Move preparation
outside when safe and recheck mutable inputs after acquiring or reacquiring.
Release connections and locks before quota waits, retries or network calls
unless a required protocol justifies the measured capacity cost. Bound pool,
lock and statement waits within the caller's deadline. Ensure cancellation
ends the transaction and releases resources.

For retryable aborts (PostgreSQL `40001`, applicable `40P01`), roll back
and retry the **whole transaction**, including reads and decisions, with a
bounded budget and backoff. Keep external effects outside replay. Classify
constraint violations before considering retry.

For concurrency risks, coordinate separate sessions on the real engine
at the vulnerable step.
Check the committed invariant, losing caller's outcome, rollback and recovery.
Hold a conflicting operation while an independent one runs. Verify both
[cost and progress](performance.md#diagnose-database-cost-and-blocking)
under representative load within the [test boundary](local.md).

PostgreSQL [isolation](https://www.postgresql.org/docs/current/transaction-iso.html),
[locking](https://www.postgresql.org/docs/current/explicit-locking.html),
[retries](https://www.postgresql.org/docs/current/mvcc-serialization-failure-handling.html)
and [commit durability](https://www.postgresql.org/docs/current/wal-async-commit.html).
