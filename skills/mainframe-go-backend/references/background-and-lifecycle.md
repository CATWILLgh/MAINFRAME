# Background work and lifecycle

Every goroutine needs an owner, cancellation source, completion signal, and
cleanup path. Prefer structured groups when sibling failure should cancel the
operation. Do not start unbounded goroutines from request paths, retain request
objects after completion, close channels from the receiving side, or send on a
channel without a cancellation path.

Stop timers and tickers when their owner ends. Avoid `time.Sleep` as coordination
in production logic and tests when a channel, clock, barrier, or stored schedule
can express the condition. Bound queues and concurrent work, and define what
happens during overload and shutdown.

Trace what the caller waits for and what a worker owns after acknowledgement.
Every terminal outcome, including a successful no-op, must release its slot
and allow the next eligible item to progress. Keep interactive work within
its latency budget while background work uses the shared pool or rate limit.
Prove the relevant overlap with [performance and progress checks](../../mainframe-testing/references/strategy.md#protect-performance-and-progress).

For polling and synchronization, make page import and its durable checkpoint
atomic when replay or skipping would violate correctness. Detect repeated or
non-advancing cursors, bound pages per pass, preserve a high-water rule suited to
the provider, and make replay idempotent. A successful page fetch without its
checkpoint is not a completed sync step.

Reload current state and authorization in durable work. Track worker ownership,
leases, locks and retry state. On shutdown stop admission, then cancel or drain
within the configured grace period.

For SSE, WebSockets, or notifications, authenticate subscriptions, scope data,
bound fan-out, handle slow consumers, and design reconnect/replay behavior.
For delivery across processes, test beyond local broadcast. When
notifications signal durable changes, recheck the underlying state.
