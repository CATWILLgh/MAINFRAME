# Concurrency and tenancy

Identify participating threads, asyncio tasks, processes, greenlets and workers.
Scope mutable state, sessions, request context, clients and caches according
to library support. Test overlapping requests before claiming shared safety.

Keep blocking work out of event loops and avoid awaiting while holding a synchronous lock or scarce resource unless the design requires it. Use structured cancellation for spawned tasks. Release transactions, semaphores, leases and context state on timeout or cancellation. Normally re-raise `CancelledError` after cleanup.

Keep `ContextVar` local to an execution flow. Use durable storage and trusted
authorization separately. Reset with the token from `set` and check propagation
into threads, callbacks, background jobs and tests.

Protect concurrent state transitions with database constraints, compare-and-set updates, transactions, locks, idempotency keys, or other mechanisms supported by the actual store. Define retry scope and termination for serialization failures, deadlocks, optimistic conflicts, and duplicate delivery.

Derive tenant identity and accessible scope from trusted server-side context. Apply it to every read, write, relation, cache key, background payload, export, and realtime subscription. If the project uses database-enforced isolation, verify connection-pool reset and transaction-local context. Confirm existing row-level security before relying on it. Avoid incidental policy changes.
