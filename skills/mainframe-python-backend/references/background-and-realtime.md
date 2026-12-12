# Background work and realtime

Trace the actual delivery guarantee. Preserve the existing queue, worker,
scheduler, retry, routing, serialization and observability conventions.

For required work use the existing outbox or a recoverable after-commit
path. Check recovery on crash or enqueue failure after commit. Acknowledge only after
the required durable outcome. Bound retries, distinguish permanent failures
and protect irreversible effects with stable identities and reconciliation
on replay or partial completion.

Trace what the caller waits for and what the worker owns. Verify that terminal
outcomes, including a no-op, release capacity for the next eligible item.
Exercise worker and request overlap at the [actual contention boundary](../../mainframe-testing/references/strategy.md#protect-performance-and-progress).

Pass identifiers and minimal durable data across process boundaries. Re-load current state and authorization context in the worker. Do not pass live ORM sessions, request objects, context proxies, unbounded payloads, or secret values through the queue.

Own database sessions, clients, context variables, and event loops per worker or task as required. Clean them up after success, failure, cancellation, and retry. Verify graceful shutdown and what happens to in-flight work.

For WebSockets, server-sent events, and socket libraries, authenticate the connection, authorize each subscription and action, validate messages, bound size and rate, handle reconnect and duplicate events, and define behavior for the target topology. For delivery across workers or instances, test beyond process-local connection maps.
