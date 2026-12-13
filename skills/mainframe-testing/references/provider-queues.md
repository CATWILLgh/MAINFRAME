# Coordinate outbound API work

Before adding a queue or client, trace manual actions, scheduled jobs,
backfills, retries and other services to actual sends, including SDK retries
and pagination. Find the existing dispatcher and its bypasses. Route shared
work through it. Keep simple calls direct where safe. Justify separate queues
by a real scheduling or isolation need and preserve shared limits.

## Separate the keys

| Decision | Scope |
| --- | --- |
| Who can send now? | Every applicable provider quota across callers and replicas. Check current docs, account, credential scope, method groups, cost, rate, burst and in-flight limits. |
| What must wait? | Order conflicting effects by business key. Gate dependencies on the required result. Let unrelated keys progress within budget. |
| Can reads share work? | Reuse an in-flight call or cached result only for equivalent inputs, tenant, access, version and freshness. One cancelled waiter must leave other consumers intact. |
| Is this a replay? | Bind a stable identity to one authorized intent and its payload. Reject conflicting reuse. Preserve distinct intentional writes even with identical bodies. |

Enforce each quota across replicas through one owner, coordinated admission
or safe allocations. Count every attempt at dispatch and reconcile actual
cost. For hard weighted limits, reserve a safe upper bound first. Until limits
are known, cap aggregate rate, burst and in-flight work conservatively.
Queue a deferred operation. Creating the request task before admission can
bypass the limit. A new limiter per job replenishes its budget independently.
A concurrency cap alone cannot enforce a time-based quota. Measure sends.
Honor provider throttle signals and retry times across the affected scope.
Give retries one owner, a deadline, backoff and jitter.
Bound backlog, expire obsolete work safely and prevent starvation
when prioritizing interactive traffic. Let other eligible work run while
one key waits for a prerequisite or cooldown.

## Depend on a result

When B depends on A, build B from A's validated result for the same
account, item and operation version. FIFO cannot prove A succeeded.
Check per-item outcomes. A `202`, timeout or partial response
alone cannot establish completion. Resolve missing results before advancing.
Recheck authorization and version before dispatch. Define when newer work
supersedes older work and prevent late responses from overwriting newer state.

For durable jobs commit A's result and B's eligibility together, or recover
B from committed state after restart. Reuse an outbox where appropriate.
An after-commit callback alone can lose work on crash. Claim only eligible
jobs in a short transaction. PostgreSQL `SKIP LOCKED` can skip a predecessor.
Release DB resources before sending. Fence stale worker updates by ownership
and version. Lease expiry or an empty provider lookup cannot rule out a late
send by a paused worker or an in-flight effect. For harmful duplicates
record intent before dispatch, use provider idempotency where
available and reconcile uncertain effects before resending. Idempotency
per intent cannot order different writes. Hold conflicting sends until the
prior effect is resolved unless the provider enforces the required order
or rejects stale versions.

## Prove the schedule

Exercise the risks present in the actual topology. For shared limits
overlap operator, scheduler and retry paths across replicas. Use controlled
time and capture actual transport attempts with synthetic inputs. Assert
aggregate cost and concurrency, cooldown, payload version, ordering and
[useful progress](performance.md#choose-the-workload-and-what-passes).
Hold A unresolved and check that B cannot send while unrelated work
progresses. Release A with partial success and verify the actual payloads
and eligible keys. Exercise late sends and responses, rejection, crashes
after send or commit, and replay.
Check durable outcomes and duplicate effects through the normal worker path.
Verify real store coordination within the [test boundary](local.md).

Examples of differing limits include [WB](https://dev.wildberries.ru/en/docs/openapi/api-information)
and [Yandex Market](https://yandex.ru/dev/market/partner-api/doc/ru/concepts/limits).
See [locking reads](https://www.postgresql.org/docs/current/sql-select.html),
[transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)
and [retry ownership](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/).
