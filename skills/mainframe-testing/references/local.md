# Lightweight local verification

Use existing runners and focused selectors. Inspect unknown or changed side
effects and reuse current evidence. Measure setup and test cost before claiming
improvement. Avoid universal time or test-count quotas.

| Risk | Default local proof | Additional CI proof when needed |
| --- | --- | --- |
| Calculations, validation, state transitions | Pure/in-process tests | Whole-suite regression and supported-version checks |
| HTTP or component contract | Real in-process handler/component with bounded collaborators | Actual browser, service and integration journeys |
| PostgreSQL constraints, SQL or transaction behavior | Isolated schema/database on verified disposable local PostgreSQL | Supported server versions, migrations, concurrency and upgrades beyond the local slice |
| Another engine, broker, object store or distributed protocol | Local orchestration/contract tests that state their limits | Correct engine/service, failure, delivery and persistence semantics |
| Layout/browser/device behavior | Existing lightweight component checks and assigned available preview observations | Browser journeys and platform coverage. Mocks do not prove layout or device behavior |
| Deployment/topology/recovery | Scoped parsing, rendering and authorized dry-run | Relevant isolated environment and separately authorized runtime acceptance |

Default broad suites, images, service stacks, brokers, Redis, ClickHouse,
Kubernetes, full-stack browsers, compatibility matrices and performance
campaigns to CI. Local exceptions need specific caller or project authority.
Availability or a generic development assignment alone is insufficient.

## Contain a known runaway test

Start with existing failure evidence and static inspection when a test or its
diagnostics can exhaust the host. In failure messages, compare or render
bounded scalar facts while preserving the actual assertion. A live DOM,
request, or error graph can consume resources before an output cap takes
effect. Before a necessary run, verify an independent bound on elapsed time
and resources for the process and its children. Use an already authorized
isolated runner when the local boundary cannot enforce the needed limits.
Keep a setup refusal distinct from the product failure the test should show.

## Isolate PostgreSQL tests

When PostgreSQL semantics matter, reuse a local instance where possible.
Installation and startup require applicable process and infrastructure
authority. Verify process or service ownership and connection routing entirely
on this machine. Exclude tunnels, proxies and remote endpoints. A local
address, port, client or container label alone proves nothing about the server.

Under effective disposal authority, use uniquely named task-owned databases
or schemas, synthetic data and bounded connections. Apply migrations there.
Clean up only resources created or expressly assigned for disposal. Exclude
unrelated databases, shared targets and other engines.

Automatic rollback can hide commits, visibility across connections, locks,
migrations and after-commit effects. Isolate workers' schemas, ports, globals
and pool budgets. Bound query, lock and statement waits and diagnose timeouts.

## When local evidence is insufficient

When a fixture, account or real dependency is unavailable, exercise what
authorized local scenarios can show. Report the exact outstanding observation,
target, CI job and trigger. A substitute engine leaves compatibility open.
Add a missing required job if CI changes are in scope. Identify remaining
infrastructure or authority gaps. Distinguish configuration and unrun tests
from browser or live acceptance.

Use `mainframe-infrastructure` for substantial provisioning and
`mainframe-secrets` for credential delivery within current authority.
