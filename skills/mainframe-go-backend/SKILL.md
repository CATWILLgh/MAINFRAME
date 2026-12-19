---
name: mainframe-go-backend
description: Go API, service and worker design, debugging and review. Includes ports to Go, Air reload, concurrency, persistence, retries and tests.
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

Use `mainframe-testing` for behavior changes and local/CI decisions.
In design and review check [concurrent reads or writes](../mainframe-testing/references/transactions.md),
[shared quotas, dependent calls and durable handoff](../mainframe-testing/references/provider-queues.md)
and [schema, index, constraint and data changes](../mainframe-testing/references/migrations.md)
where relevant.

## Read for the affected behavior

- [Modules, workspaces, build tags, commands, generated code ownership and toolchain](references/runtime-and-packaging.md)
- [HTTP, middleware, contracts, sessions, authentication and authorization](references/http-and-security.md)
- [Queries, transactions, locks, pools, migrations and concurrent transitions](references/data-and-concurrency.md)
- [API calls, retries, rate limits, idempotency and uncertain writes](references/integrations-and-resilience.md)
- [Goroutines, workers, schedulers, synchronization, pagination checkpoints and realtime](references/background-and-lifecycle.md)
- [Structured logs, correlation and diagnostic coverage](../mainframe-logging/SKILL.md)
- [Focused tests, races and dependency boundaries](references/testing.md)
