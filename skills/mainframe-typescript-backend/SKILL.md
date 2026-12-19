---
name: mainframe-typescript-backend
description: Build, debug or review TypeScript services and workers on Node.js, including NestJS, Express, Fastify and Next.js server code.
---

# TypeScript backend engineering

Trace the request or job from the active route, Server Action or worker
through validation, business rules, persistence, external effects and the
result seen by the caller. Resolve overlapping packages, routers and clients
from imports, registration, configuration and tests. Use the bounded
[recon script](scripts/recon.mjs) or [manual checks](references/recon.md)
when wiring is unclear.

Preserve runtime support, package manager, framework, module format,
architecture, validation, authentication, persistence, observability and
test conventions. Verify version-sensitive behavior against installed
versions and primary docs. Fit new components to project decisions, runtime
support and operating constraints.

Keep business rules separate from transport where supported. Validate input at
runtime and authorize the action and resource server-side. Check transaction,
retry, cache and side-effect boundaries for duplicate work or stale state.
Protect secrets in source, client bundles, errors, fixtures, traces,
telemetry and serialized output.

Use `mainframe-testing` for behavior changes and local/CI decisions.
In design and review check [concurrent reads or writes](../mainframe-testing/references/transactions.md),
[shared quotas, dependent calls and durable handoff](../mainframe-testing/references/provider-queues.md)
and [schema, index, constraint and data changes](../mainframe-testing/references/migrations.md)
where relevant.

## Read for the affected behavior

- [Packages, runtime, TypeScript, modules, monorepos and generated code ownership](references/runtime.md)
- [NestJS, Express, Fastify and other Node servers](references/frameworks.md)
- [Next.js App and Pages Routers, Route Handlers, Server Actions and SSR](references/nextjs-server.md)
- [HTTP and event contracts, validation, authentication, authorization and webhooks](references/contracts-and-security.md)
- [Database access, transactions, concurrency, schema and data rollout](references/data-and-migrations.md)
- [Queues, schedulers, workers, WebSockets and event delivery](references/background-and-realtime.md)
- [Files, object storage, outbound calls, retries, rate limits and caching](references/files-cache-and-resilience.md)
- [Logs, metrics, tracing, readiness, shutdown and resource ownership](references/observability-and-lifecycle.md)
- [Focused tests and dependency boundaries](references/testing.md)
