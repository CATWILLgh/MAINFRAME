---
name: mainframe-python-backend
description: Design, change, debug, or review Python web services and workers, including APIs, async lifecycle, persistence, migrations and tests. Excludes data and ML pipelines.
---

# Python backend engineering

Trace the request or job from the served WSGI/ASGI app or worker through
validation, business rules, persistence, external effects and the result
seen by the caller. If packages or frameworks coexist, resolve ownership
from imports, registration, configuration and tests. Use the bounded
[recon script](scripts/recon.py) or [manual checks](references/recon.md)
when wiring is unclear.

Preserve interpreter support, packaging, framework, sync/async model,
architecture, validation, authentication, persistence, observability and
testing conventions. Check version-sensitive assumptions against installed
versions and primary documentation. For new isolated components, choose
tools that fit project decisions, runtime support and operating constraints.

Keep business rules separate from transport where supported. Validate input and
authorize the action and resource server-side. Check transaction, retry,
cache and side-effect boundaries for duplicate work or stale state. Verify
context cleanup. Protect secrets in source, errors, traces, fixtures,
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
| Package root, interpreter, packaging, imports, WSGI/ASGI, typing, or generated ownership | [runtime and packaging](references/runtime-and-packaging.md) |
| FastAPI or Starlette routing, dependencies, lifespan, or async behavior | [FastAPI](references/fastapi.md) |
| Django, Django REST Framework, apps, middleware, ORM, or migrations | [Django](references/django.md) |
| Flask, blueprints, application factories, extensions, or WSGI behavior | [Flask](references/flask.md) |
| HTTP or event contracts, validation, authentication, authorization, sessions, or webhooks | [contracts and security](references/contracts-and-security.md) |
| Database access, ORM lifecycle, transactions, schema changes, or data rollout | [data and migrations](references/data-and-migrations.md) |
| Sync/async ownership, concurrent updates, request context, or tenant isolation | [concurrency and tenancy](references/concurrency-and-tenancy.md) |
| Queues, schedulers, workers, WebSockets, or event delivery | [background and realtime](references/background-and-realtime.md) |
| Files, object storage, outbound calls, retries, rate limits, or caches | [files, cache, and integrations](references/files-cache-and-integrations.md) |
| Logging, metrics, tracing, readiness, shutdown, or resource ownership | [observability and lifecycle](references/observability-and-lifecycle.md) |
| Focused tests and dependency boundaries | [testing](references/testing.md) |
