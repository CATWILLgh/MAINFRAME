---
name: mainframe-go-backend
description: Design, change, debug or review Go APIs, services and workers, including migration to Go, Air live reload, transactions, locks, concurrency, retries, schema migrations and tests.
---

# Go backend engineering

For a [migration to Go](references/porting-to-go.md), start from existing
behavior even without a Go module. For a new service, derive success,
rejection and failure cases from the agreed contract. Default to Air when
setting up [local reload](references/local-reload.md) without an established
reloader.

Trace the request or job from the running command through registration,
middleware, business rules, persistence, external effects and the result
seen by the caller. If ownership is unclear, use [reconnaissance](references/recon.md)
to distinguish active packages, build tags and wiring.

Preserve Go and toolchain support, module layout, router, persistence,
error contracts, concurrency, observability, deployment and test conventions.
Check version-sensitive assumptions against selected versions, source and
primary documentation. Keep business rules separate from transport where supported.
Validate input and authorize the action and resource server-side. Preserve
causal errors. Exclude credentials and sensitive payloads from source,
logs, errors, fixtures and serialized output.

Pass `context.Context` through request, database, provider and worker calls.
Derive deadlines where the operation owns them. Give goroutines, channels,
timers, transactions, connections and response bodies explicit lifetimes.
Check that cancellation or retry leaves the intended durable state, releases
resources and prevents duplicate effects.

Use `mainframe-testing` for behavior changes and local/CI decisions. During
design and review pair the relevant stack method with
[transactions](../mainframe-testing/references/transactions.md) for database concurrency,
[provider queues](../mainframe-testing/references/provider-queues.md) for shared limits,
dependent API calls or durable handoff, and [migrations](../mainframe-testing/references/migrations.md)
for schema, index, constraint and data rollout work.

## Read for the affected behavior

| Changed concern | Read |
|---|---|
| Module, workspace, commands, build tags, generated ownership, or toolchain | [runtime and packaging](references/runtime-and-packaging.md) |
| HTTP, middleware, request/response contracts, sessions, authentication, or authorization | [HTTP and security](references/http-and-security.md) |
| Queries, transactions, locks, pool pressure, migrations, or concurrent state transitions | [data and concurrency](references/data-and-concurrency.md) |
| Outbound APIs, retries, rate limits, idempotency, or ambiguous external writes | [integrations and resilience](references/integrations-and-resilience.md) |
| Goroutines, workers, schedulers, synchronization, pagination checkpoints, or realtime delivery | [background and lifecycle](references/background-and-lifecycle.md) |
| Structured logs, correlation, and diagnostic coverage | [logging baseline](../mainframe-logging/SKILL.md) |
| Focused tests, race checks and dependency boundaries | [testing](references/testing.md) |
