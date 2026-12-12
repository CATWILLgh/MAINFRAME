---
name: mainframe-testing
description: Design, run or repair tests and CI for TDD, regressions, performance, database checks, migrations and GitHub or GitLab gates. Plan or review transactions, lock contention and shared API queues.
---

# Verify the changed behavior

Define what must work through the normal entrypoint, what must stay unchanged
and which side effects are forbidden. Pair the relevant method below with
stack-specific guidance. For a test-system audit or evidence of missed
regressions, misleading passes, flakes or excess cost, use `mainframe-test-audit`.
Keep audit-only work read-only. Establish findings before authorized repairs.

- For behavior changes, observe or reuse a focused failure of the contract,
  correct the cause and refactor with checks green. Setup, syntax and dependency
  errors cannot demonstrate the regression. Validate prose and reversible
  low-impact edits directly.
- Exercise relevant failure, rejection, retry, concurrency and cleanup paths.
  Preserve coverage and surface failures. Use bounded replays for diagnosis,
  retaining failures. Never retry until green.
- Use the existing runner and nearest fast tests. Prefer runner-managed
  resources. Reuse fresh task-owned scratch space across compatible checks,
  then clean up separately from independent diagnostics.
- Keep local checks in-process or on verified isolated local PostgreSQL when
  its semantics matter. Default other services, costly checks, compatibility
  and end-to-end runs to CI. Broaden locally only with authority. A substitute
  engine leaves the real integration unproved.

## Load the method needed now

| Decision | Reference |
| --- | --- |
| Project strategy, test levels, or the project verification map | [Shared strategy](references/strategy.md) |
| Concurrent reads or writes, isolation, ACID, lock scope or commit recovery | [Transactions](references/transactions.md) |
| Shared API limits, duplicate marketplace requests, durable handoff or dependent jobs | [Provider queues](references/provider-queues.md) |
| Latency, resource use, queries, index benefit or contention | [Performance and database checks](references/performance.md) |
| Schema, migration, index, constraint, or data rollout design and verification | [Migration method](references/migrations.md) |
| Red/green/refactor, regression design, or an inherited implementation | [Behavior and TDD](references/tdd.md) |
| Local scope, fixtures, a runaway check, PostgreSQL identity, or an unavailable dependency | [Local test boundary](references/local.md) |
| Analyzer selection, installation, reuse, or hook execution | [Small tool profiles](references/tooling.md) |
| CI runs, retries, required checks, triggers, cost or caching | [CI contract](references/ci.md) |
| GitHub workflow authoring or troubleshooting | [GitHub Actions](references/github.md) |
| GitLab pipeline authoring or troubleshooting | [GitLab CI](references/gitlab.md) |

## Finish with evidence

- For behavior or CI work, connect the changed guarantee to an executable
  check, route, and pass condition in the existing project verification map.
  Reconcile only relevant gaps. Include actual latency, resource, and DB
  progress where those are the risk.
- Give delegated implementers the behavior, local/CI boundary, permitted
  infrastructure, and required proof. They report observed red/green and
  pending jobs. The primary agent checks the integrated behavior and CI coverage.
- Distinguish local results, configuration checks, actual CI for the revision
  and event, and live acceptance. If local reproduction cannot observe the
  behavior, exercise the faithful CI boundary where authorized. State any
  missing red/green evidence and the exact pending check or job.
