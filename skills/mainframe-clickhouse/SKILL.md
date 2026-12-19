---
name: mainframe-clickhouse
description: ClickHouse integration, queries, cost, ingestion, schema changes, deletion, operations and recovery.
---

# Use ClickHouse within a verified boundary

Resolve the endpoint and route, environment, database/table, credential
identity and authorized operation from project configuration and caller scope.
Use `mainframe-infrastructure` for broader deployment and `mainframe-secrets`
for credential delivery. Keep credentials and connection configuration private.

| Target | Operating boundary |
| --- | --- |
| Production | Bound authorized reads. Verify exact write authority and recovery before changes. |
| Shared staging/test | Preserve other users, persistent data, and shared capacity. Test naming does not authorize resets. |
| Verified disposable fixture | Use representative tests. Create, change or remove only resources covered by explicit disposal authority. |
| Unknown or conflicting identity | Do not write, reset, or run an expensive query. Resolve identity through configuration and the smallest permitted metadata read. Continue offline work. |

Trace local clients, containers, loopback and tunnels to the server and storage
owner. A test schema on production still consumes production capacity. Neither
a read-only account nor another database's disposal policy grants write or
cleanup authority.

## Read only the relevant method

| Current decision | Read |
| --- | --- |
| Target ambiguity, environment classification, or permission boundary | [Target and authority](references/target-authority.md) |
| SQL analysis, index/pruning benefit, diagnostics, query correctness, or resource limits | [Safe queries](references/queries.md) |
| Ingestion, retries, schema/index rollout, updates, deletes, or cluster-wide changes | [Writes and schema](references/writes.md) |
| Capacity, maintenance, incident cancellation, backup, or restore | [Operations and recovery](references/operations.md) |
| Version-sensitive syntax, settings, engine behavior, or missing details | [Official source map](references/sources.md), then applicable current documentation |

Use the established client and fully qualified targets. Check the relevant
version, engine, settings and topology. PostgreSQL transaction, uniqueness and
rollback assumptions can fail here. Bound read cost and disclosure even for
read-only users.

Never bypass denial with admin access, disabled limits, guessed endpoints
or `ON CLUSTER`. Never use drops, partition removal, forced merges, Keeper
edits or data-file deletion as generic fixes. Reconcile uncertain outcomes
before retrying or declaring failure.
Continue independent work and identify the specific missing fact or authority.

Report target, scope, cost and recovery bounds, evidence and uncertainty.
Distinguish acceptance, local completion, replica/shard completion, reader
correctness and physical removal. Local tests or health checks alone cannot
establish production safety.
