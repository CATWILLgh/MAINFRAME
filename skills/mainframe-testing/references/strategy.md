# Choose the test boundary

Start with the smallest check that can reject the concrete regression.
Combine levels for distinct risks and keep required coverage. Use project
suite names and actual exercised boundaries. No framework, quota or fixed
sequence applies to all changes.

| Level | What it proves | Typical evidence and execution |
| --- | --- | --- |
| Business rules | Calculations, validation, permission decisions and state transitions | Deterministic pure/in-process tests in the fast local loop |
| Components and contracts | Actual handler/module behavior, serialization, error mapping and collaborator protocols | In-process component tests and consumer/provider checks at their real boundary. A fake alone does not establish provider compatibility |
| Real integrations | Database constraints, transactions, migrations, queue delivery and external-service semantics | Use the actual engine. Run on isolated verified local PostgreSQL where appropriate. Default other services to CI. |
| Critical journeys | Essential user or system outcomes across the assembled application | A small selected set of end-to-end checks in CI. Passing component tests do not establish the assembled journey |
| Performance and database cost | Critical-path latency, useful throughput, progress under contention, and bounded resource use | Fast causal regressions and correct-engine contention checks. Use controlled benchmark or CI budgets when elapsed time or capacity is the guarantee |
| Specialized risks | Relevant security, recovery, upgrade or compatibility guarantees | Focused evidence at the affected boundary, with expensive environments and campaigns in CI |

Security, recovery and compatibility cut across levels. Keep required proof
before acceptance. Test the actual artifact, configuration or contract where
application journeys or database fixtures do not apply.

Use [local boundaries](local.md) for infrastructure authority and the
[CI contract](ci.md) for events, results and cost.

## Protect performance and progress

Use [performance and database checks](performance.md) for changes to critical
paths, shared capacity, and data access. Keep the workload, acceptance
condition, and executable check in the existing project verification map.

## Keep one project verification map

Use the existing test documentation, project skill or equivalent owner and
link it from project knowledge. Preserve tracked or ignored ownership. Group
guarantees sharing the same proof and route. Adapt these fields to the
project's format.

| Field | Evidence |
| --- | --- |
| Guarantee | Observable behavior and concrete failure to catch |
| Level and boundary | Actual engine, collaborator or execution path |
| Owner and command | Test link and verified invocation, including broad or service-starting effects |
| Local or CI route | Required environment, job, configuration and event |
| Acceptance | Observable pass condition and any missing, unrun or justifiably inapplicable proof |

For a new project, map accepted requirements to available checks and gaps
before declaring setup complete. Otherwise reconcile only affected entries
against source and CI when a guarantee, owner, command, environment, gate or
durable gap changes. Link revision-specific evidence separately. Keep volatile
run history out of the map.

During implementation, use [red, green, refactor](tdd.md) and nearby fast
regressions. Trace higher-level proof to real jobs and triggers. During a
read-only `mainframe-test-audit`, inspect assertions and actual test selection.
Propose corrections without editing the map. A documented test may never run
or may pass despite the defect. A missing level or preferred format alone
cannot establish a coverage gap.
