---
name: mainframe-test-audit
description: Assess existing tests or CI for missed regressions, misleading passes, flakiness or excessive cost. Keep the audit read-only.
---

# Audit existing tests and CI

Use the relevant [shared testing method](../mainframe-testing/SKILL.md#load-the-method-needed-now)
as the standard, including [performance and database checks](../mainframe-testing/references/performance.md)
for speed, cost or contention. State any unavailable criteria and continue
the supported assessment. Establish findings before authorized repairs
with `mainframe-testing`. Keep audit-only delegates read-only.

## Examine the evidence path

- Name the guarantee, changed risk, and scope. Inspect the owning behavior,
  tests, fixtures, lifecycle, runner commands, effective instructions, and CI
  configuration as relevant. Reconcile the project's verification map against
  observed checks and propose needed corrections. Evidence can live in
  multiple suites and formats.
- Trace the focused, fast local, real-dependency, and broader CI checks that
  actually support the claim. Check that the assertion can reject a real
  defect through the boundary where it occurs. Inspect mocks and fixtures for
  semantic fidelity, isolation, and unintended side effects. Look for assertions
  tied to private implementation, redundant work, unstable timing, and hidden
  setup or maintenance cost.
- Challenge the strongest alternative explanation. Use the owning source and
  repeatable observations for local claims, and current primary documentation
  for material external contracts. Missing historical red output alone is
  insufficient to conclude a test is weak.

| Finding | Evidence needed |
| --- | --- |
| Coverage gap | Observable regression that no existing check catches |
| Misleading green | Demonstrated pass while the claimed contract is broken |
| Reliability | Reproducible nondeterminism, order dependence, state leakage, or equivalent |
| Cost | Measured or directly observed excess and its source |

Coverage percentage, preferred ratios, style, and hypothetical improvements
are insufficient evidence on their own.

## Keep the audit read-only

Leave code, tests, fixtures, snapshots, configuration and verification maps
unchanged. Run existing focused checks only for needed evidence, inspecting
unknown commands, side effects, environment and fixtures first. Installation,
services, deployed targets and costly or broad checks need specific authority
and a prepared environment. Keep fix modes outside read-only audits. Preserve failures
and use the authorized issue route for out-of-scope findings, otherwise return
them to the caller.

## Return actionable findings

Lead with scope and conclusion. For each confirmed issue, give the guarantee,
evidence path, reproduced failure or false-green mechanism, consequence, and
smallest acceptance condition. Keep distinct causes independently actionable.
Report observed commands and durations, disproved hypotheses, primary sources
for material external claims, and limits. Leave implementation
and product acceptance with their owners.
