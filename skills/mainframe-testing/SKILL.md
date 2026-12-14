---
name: mainframe-testing
description: Design, run or fix tests and CI gates. Check performance, database migrations, transactions, locks and shared API queues.
---

# Verify the changed behavior

Define what must work through the normal entrypoint, what must stay unchanged
and which side effects are forbidden. Pair the relevant method below with
stack-specific guidance. For a test-system audit or evidence of missed
regressions, misleading passes, flakes or excess test or CI cost, use `mainframe-test-audit`.
Keep audit-only work read-only. Establish findings before authorized repairs.

- For behavior changes, observe or reuse a focused failure of the contract,
  correct the cause and refactor with checks green. Setup, syntax and dependency
  errors cannot demonstrate the regression. Validate prose and reversible
  low-impact edits directly.
- Exercise relevant failure, rejection, retry, concurrency and cleanup paths.
  Preserve assertions and coverage. Surface failures. Use bounded replays
  to diagnose intermittent failures. Never retry until green. Compare
  causes before attributing a failure to an existing baseline issue.
- Use the existing runner and nearest fast tests. Prefer runner-managed
  resources. Reuse fresh task-owned scratch space across compatible checks,
  then clean up separately from independent diagnostics.
- Keep local checks in-process or on verified isolated local PostgreSQL when
  its semantics matter. Default other services, costly checks, compatibility
  and end-to-end runs to CI. Broaden locally only with authority. A substitute
  engine leaves the real integration unproved.

## Load the method needed now

For CI changes or diagnosis, use the relevant platform guide with the CI
method. Check existing runs for the revision and event before starting another.

- [Project strategy, test levels and verification map](references/strategy.md)
- [Concurrent reads and writes, isolation, ACID, lock scope and commit recovery](references/transactions.md)
- [Shared API quotas, duplicate marketplace requests, durable handoff and dependent jobs](references/provider-queues.md)
- [Latency, resource use, queries, index benefit and contention](references/performance.md)
- [Design and verify schema, migration, index, constraint and data rollouts](references/migrations.md)
- [Red/green/refactor, regression design and inherited implementations](references/tdd.md)
- [Local scope, fixtures, runaway checks, PostgreSQL identity and missing dependencies](references/local.md)
- [Analyzer selection, installation, reuse and hook execution](references/tooling.md)
- [CI runs, retries, required checks, triggers, cost and caching](references/ci.md)
- [Author or debug GitHub Actions workflows](references/github.md)
- [Author or debug GitLab CI pipelines](references/gitlab.md)

## Finish with evidence

- For behavior or CI work, update affected entries in the existing project
  verification map with the guarantee, executable check, route and pass
  condition. Without write authority propose corrections. For hot paths,
  shared capacity or database contention, compare successful completion
  and affected cost or wait under the same workload.
- Give delegated implementers the behavior, local/CI boundary, permitted
  infrastructure, and required proof. They report observed red/green and
  pending jobs. The primary agent checks the integrated behavior and CI coverage.
- If local reproduction cannot observe the behavior, exercise the faithful
  CI boundary where authorized. Identify missing red/green evidence and
  pending checks or jobs. Relate each gap to the claim it leaves unverified.
