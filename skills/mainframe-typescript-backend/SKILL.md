---
name: mainframe-typescript-backend
description: Design, change, debug, or review TypeScript services on Node.js and Next.js server code, including APIs, Server Actions, databases, migrations, workers and tests.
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
test conventions. Check version-sensitive assumptions against installed
versions and primary documentation. For new isolated components, choose
tools that fit project decisions, runtime support and operating constraints.

Keep business rules separate from transport where supported. Validate input at
runtime and authorize the action and resource server-side. Check transaction,
retry, cache and side-effect boundaries for duplicate work or stale state.
Protect secrets in source, client bundles, errors, fixtures, traces,
telemetry and serialized output.

Use `mainframe-testing` for behavior changes and local/CI decisions. During
design and review pair the relevant stack method with
[transactions](../mainframe-testing/references/transactions.md) for database concurrency,
[provider queues](../mainframe-testing/references/provider-queues.md) for shared limits,
dependent API calls or durable handoff, and [migrations](../mainframe-testing/references/migrations.md)
for schema, index, constraint and data rollout work.

## Read for the affected behavior

| Changed concern | Read |
|---|---|
| Package, runtime, TypeScript, modules, monorepos, or generated ownership | [runtime](references/runtime.md) |
| NestJS, Express, Fastify, or another established Node server | [frameworks](references/frameworks.md) |
| App Router, Pages Router, Route Handlers, Server Actions, or server rendering | [Next.js server layer](references/nextjs-server.md) |
| HTTP or event contracts, validation, authentication, authorization, or webhooks | [contracts and security](references/contracts-and-security.md) |
| Database access, transactions, concurrency, schema changes, or data rollout | [data and migrations](references/data-and-migrations.md) |
| Queues, schedulers, workers, WebSockets, or event delivery | [background and realtime](references/background-and-realtime.md) |
| Files, object storage, outbound calls, retries, rate limits, or caches | [files, cache, and resilience](references/files-cache-and-resilience.md) |
| Logging, metrics, tracing, readiness, shutdown, or resource ownership | [observability and lifecycle](references/observability-and-lifecycle.md) |
| Focused tests and dependency boundaries | [testing](references/testing.md) |
