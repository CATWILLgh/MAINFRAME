---
name: mainframe-python-backend
description: Build, debug or review Python web services and workers, including FastAPI, Flask, Django, async and ORM migrations. Excludes data and ML pipelines.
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
testing conventions. Verify version-sensitive behavior against installed
versions and primary docs. Fit new components to project decisions, runtime
support and operating constraints.

Keep business rules separate from transport where supported. Validate input and
authorize the action and resource server-side. Check transaction, retry,
cache and side-effect boundaries for duplicate work or stale state. Verify
context cleanup. Protect secrets in source, errors, traces, fixtures,
telemetry and serialized output.

Use `mainframe-testing` for behavior changes and local/CI decisions.
In design and review check [concurrent reads or writes](../mainframe-testing/references/transactions.md),
[shared quotas, dependent calls and durable handoff](../mainframe-testing/references/provider-queues.md)
and [schema, index, constraint and data changes](../mainframe-testing/references/migrations.md)
where relevant.

## Read for the affected behavior

- [Package root, interpreter, packaging, imports, WSGI/ASGI, types and generated code ownership](references/runtime-and-packaging.md)
- [FastAPI and Starlette routing, dependencies, lifespan and async](references/fastapi.md)
- [Django, DRF, apps, middleware, ORM and migrations](references/django.md)
- [Flask, blueprints, app factories, extensions and WSGI](references/flask.md)
- [HTTP and event contracts, validation, authentication, authorization, sessions and webhooks](references/contracts-and-security.md)
- [Database access, ORM lifecycle, transactions, schema and data rollout](references/data-and-migrations.md)
- [Sync/async ownership, concurrency, request context and tenant isolation](references/concurrency-and-tenancy.md)
- [Queues, schedulers, workers, WebSockets and event delivery](references/background-and-realtime.md)
- [Files, object storage, outbound calls, retries, rate limits and caching](references/files-cache-and-integrations.md)
- [Logs, metrics, tracing, readiness, shutdown and resource ownership](references/observability-and-lifecycle.md)
- [Focused tests and dependency boundaries](references/testing.md)
