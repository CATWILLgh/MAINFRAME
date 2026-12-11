# Background work and realtime delivery

- Preserve the established queue, scheduler, worker, event bus, or realtime transport. Do not add infrastructure for work that can safely remain in the owning process.
- Trace producer, consumer, ordering, concurrency, retries, terminal failures,
  dead-letter handling and observability. Acknowledge only after durable handoff
  or completion. Check replay after a lost acknowledgement.
- Trace what the caller waits for and what the worker owns. Every terminal outcome, including a no-op, must release capacity for the next eligible item. Exercise shared limits under [concurrent workload](../../mainframe-testing/references/strategy.md#protect-performance-and-progress).
- Assume retries, duplicate messages, delay, reordering, and stale payloads unless the actual transport contract proves otherwise. Make handlers idempotent when duplicate effects can cause harm.
- Keep payloads minimal, version-tolerant, and free of secrets. Re-read canonical state when stale embedded data could violate current rules.
- Bound retry and backoff. Distinguish transient from permanent failures and avoid unbounded poison-message loops.
- Authenticate realtime connections and authorize each privileged subscription, room, channel, or event. Validate payloads and handle reconnect and duplicate delivery.
- Define ownership of presence, fan-out, ordering, and cleanup. Process-local memory is not shared across replicas and disappears on restart.
- Test business rules in process. Exercise the [actual transport](testing.md)
  when acknowledgement, ordering, retry, connection or delivery is at risk.

See [BullMQ documentation](https://docs.bullmq.io/), [pg-boss](https://github.com/timgit/pg-boss), [NestJS queues](https://docs.nestjs.com/techniques/queues), and [Socket.IO delivery guarantees](https://socket.io/docs/v4/delivery-guarantees).
