---
name: mainframe-self-monitoring
description: Design, diagnose or change an app’s embedded diagnostics page for health, metrics, logs, scoped controls or data previews. Excludes standalone monitoring.
---

# Embedded system diagnostics

Build the operator view in the application's stack and design system. Reuse
existing checks, telemetry, identities, clients and authorization. Resolve
environment, deployment, tenant and resource ownership and each operator's
information needs. A failed app may lose its own diagnostics. Keep external
monitoring independent.

Start with observation. Require a product need and separate permissions for
container actions, privileged sockets or data previews. Development authority
alone excludes production restarts, image deletion and unrelated data access.
Do not install Docker, a metrics platform or a new framework by default.

## Read for the current decision

- [Signals](references/signals.md): bounded collection, health semantics, freshness,
  units, missing data and failure isolation.
- [Docker and Compose](references/docker.md): optional runtime adapter, actual
  target identity, scope enforcement, actions and configuration display.
- [Data previews](references/data-previews.md): optional PostgreSQL, Redis and
  Kafka inspection with explicit cost, disclosure and access boundaries.
- [Interface and verification](references/interface-verification.md): operator
  journey, truthful actions, tests and actual UI/runtime acceptance.

Use the relevant backend/frontend engineering method and `mainframe-testing` for
implementation checks. Use `mainframe-infrastructure` for actual platform access
or changes, `mainframe-k3s` for Kubernetes operations and `mainframe-clickhouse`
for that database's query safety. Use `mainframe-notifications` only if this work
also requires event-driven outbound alerts.

## Prove what operators can observe and control

Define typed server responses with authorized resource identity, observation
time, freshness, status, optional value/unit and safe error. Check server-side
scope for every request, direct ID and job. Separate metadata, logs, data and
mutations. Authentication alone cannot grant host-wide access.

Bound collection and polling. Show loading, unavailable, stale, forbidden
and partial states. Keep missing samples unknown. Name action targets and
environments and report observed outcomes.

Exercise the page with synthetic data, hostile IDs, sensitive fields,
unavailable dependencies, collection limits and action races. Distinguish mock
results, authorized live reads, observed mutations and gaps. Route one-off
restarts, Dockerfile optimization and standalone monitoring to operations.
