---
name: mainframe-testing
description: Design, run, or repair tests and CI. Use for TDD, regressions, performance, database migrations and checks, and GitHub/GitLab test gates.
---

# Own the behavior and its verification

Use this method for authorized behavior changes and test or CI work. Pair
it with stack-specific guidance when the changed contract needs it.

- State the observable result and protected side effects. Choose the smallest
  faithful boundary. For a behavior change, see the focused failure for that
  behavior, make the complete correction, then refactor with checks green.
  Reuse an existing red. Setup, syntax, and dependency failures are not red
  evidence. For prose and reversible low-impact changes use direct validation.
- Cover reachable failure, rejection, retry, concurrency, and cleanup as
  relevant. Assert the real contract. Preserve meaningful coverage, report
  failures, and diagnose flakes instead of repeating them until green.
- Prefer a focused test in the project's existing runner when it can exercise
  the behavior directly. Use runner-managed temporary resources when available.
  If a separate scratch directory is needed, create a fresh one, reuse it
  across compatible checks, and clean it up after its last use. Run independent
  diagnostics separately from cleanup.
- Start with the nearest fast suite. Broaden for changed risk, integration,
  or an actual gate. Keep the local loop in-process or on verified
  isolated PostgreSQL where needed. Use CI for other real dependencies and
  expensive, compatibility, or end-to-end checks by default. Broaden locally
  only with authority. A substitute engine cannot prove real semantics.

Use `mainframe-test-audit` to assess an existing test system for an assigned
audit or a concrete escaped regression, false green, flake, or cost problem.
An audit-only assignment stays read-only. When both audit and repair are
authorized, establish findings first, then use this method for the repair.

## Load the method needed now

Read only the reference for the current decision. Reuse guidance still in context.

| Decision | Reference |
| --- | --- |
| Project strategy, test levels, or the project verification map | [Shared strategy](references/strategy.md) |
| Latency, resource use, database access, index usefulness, or capacity shared by reports, background jobs and user requests | [Performance and database checks](references/performance.md) |
| Schema, migration, index, constraint, or data rollout design and verification | [Migration method](references/migrations.md) |
| Red/green/refactor, regression design, or an inherited implementation | [Behavior and TDD](references/tdd.md) |
| Local scope, fixtures, a runaway check, PostgreSQL identity, or an unavailable dependency | [Local test boundary](references/local.md) |
| Analyzer selection, installation, reuse, or hook execution | [Small tool profiles](references/tooling.md) |
| Decide whether to start, follow, or retry CI, or change its required checks, triggers, cost, or caching | [CI contract](references/ci.md) |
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
