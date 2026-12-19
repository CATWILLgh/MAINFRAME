# Observability and lifecycle

- For logging changes use the [logging baseline](../../mainframe-logging/SKILL.md) with the
  project's logger, tracing and error reporting. Keep metric labels bounded
  and preserve tenant isolation.
- Distinguish liveness, readiness, startup completion, and degraded dependency state. A remote dependency outage should not automatically create a liveness restart loop.
- Give each long-lived resource one owner. On termination, stop accepting new work, bound drain behavior, and close servers, pools, workers, queues, sockets, file handles, and telemetry in the framework's supported order.
- Verify correlation through queues, schedulers and external events where
  process-local context can be lost.
- Keep startup and shutdown repeatable under development reloads and test isolation. Do not register duplicate handlers, consumers, timers, or exporters.
- Test deterministically at the affected process boundary. Use live telemetry
  only when its integration is at risk and authorized.

See [Node.js process documentation](https://nodejs.org/api/process.html), [NestJS lifecycle events](https://docs.nestjs.com/fundamentals/lifecycle-events), and [OpenTelemetry JavaScript](https://opentelemetry.io/docs/languages/js/).
