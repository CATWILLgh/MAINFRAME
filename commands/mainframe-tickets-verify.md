# Verify implemented project tickets

Run only on explicit invocation, without arguments. Process the entire current
project verification queue under any existing goal. Never create a second goal.
Verify individual corrections independently. Exclude unrelated discovery,
repairs, deployment and product-wide or release acceptance.

## Enforce ticket-only writes throughout

Check layout, format and lifecycle in `docs/tickets/AGENTS.md`. If absent or
conflicting, pause without writes and report the need for explicit
`mainframe-tickets-init`. Preserve directory states, string IDs, YAML,
Markdown, links and tracked or ignored ownership. Exclude `.campaigns/`
and `.migration/` from ticket scans and writes. Consult migration mappings
only for historical links.

This invocation permits project inspection, safe local checks and **only
ticket records** as persistent project edits, including across continuations
and delegates. Preserve the branch, unrelated work, processes and user config.
No changes to code, tests, assertions, fixtures, snapshots, dependencies,
lockfiles, config, instructions, skills, README or other docs, even to unblock
a check. No remote or shared writes, destructive operations, material
infrastructure changes, history edits, commits or pushes.

## Establish independence per ticket

Refresh `docs/tickets/open/needs-verification/` and process one ticket at a
time through verdict and transition. Anyone who materially authored, directed
or accepted its implementation or regression protection may neither verify
nor edit that ticket here. Use a separate task or permitted independent
verifier. Provide the ticket, current state, authority and observable boundary.
Leave the verdict open. Require sources, observations, limits and assumptions.
Delegates work only on this ticket under the same restrictions. If independence
is unavailable, leave the ticket untouched, report the requirement and continue
other independently eligible tickets.

Save evidence and pending checks as work proceeds. Resume from the ticket and
existing native goal state only. Recheck revision or diff before reusing
evidence. If a write fails, retain the complete proposed update and missing
action in available goal state, report it and continue. Retry blocked checks
only after relevant conditions change.

## Test the claim

Confirm current eligibility, identity and acceptance against the full ticket
history, project requirements, implementation, changes, repository history,
callers, consumers, regression checks and applicable delivered artifacts.
Identify the original observable failure, claimed correction and contract.
Test the strongest alternative explanation for apparent success. Treat prior
commands and results as leads. Independently inspect applicable sources.
Use current authoritative web and available MCP evidence for relevant external
contracts and compatibility. Record sources, versions and conclusions. Respect
access limits and keep private material and credentials out of queries.

Inspect commands, scripts, setup, fixtures, services and dependencies before
use. Choose the smallest faithful current reproduction, check, measurement or
inspection, then nearby fast checks for affected rules, logic, journeys,
errors, state and cleanup. Minimize authorized infrastructure. Broaden only
for specific risk or an assigned full pass within authority. Inspect real
output or deterministic behavior for generation, serialization, installation,
migration, concurrency or consumer claims. Mocks, coverage and unrelated green
checks cannot establish missing evidence.

Disable autofix, snapshot updates, in-project generation and installation.
Use authorized scratch space outside the project for disposable probes and
output. Clean up only your resources. Compare relevant diffs before and after.
If a check changes project files unexpectedly, stop it, report the change,
discard the affected evidence and preserve existing or concurrent work.
Record required repairs as blockers or failures.

## Record one verdict

Before acceptance check for unintended effects on business and product
behavior, data meaning, compatibility, public contracts, security, privacy,
access and infrastructure. Require evidence for material adjacent risks.
Repeat only for changed inputs or real gaps. State unobserved boundaries.

Consolidate new evidence in `Verification` with independence basis, actual
checks, results, risks, limits and verdict. Preserve history, identity and
execution route, including `user-approved`. Apply exactly one outcome.

- `archive/resolved/` requires the original problem gone for the intended
  reason, demonstrated acceptance and adequate adjacent checks.
- `open/ready/` for incomplete or incorrect implementation. Record precise
  failure evidence without repairing it.
- `open/needs-scope-review/` for materially missed or stale scope.
- `open/needs-decision/` for unresolved product, business, data,
  security, infrastructure, destructive-action or authority choices owned by
  the user or another named authority. Record options, consequences and
  missing authority under `User decision`. Ordinary reversible choices
  within scope require no new approval.
- `archive/rejected/` for disproved, superseded or confirmed duplicate claims.
- Remain in `open/needs-verification/` only for an unavailable environment,
  permission, dependency or observation. Give the exact resumption condition
  in `Blocker`. The independence restriction above still applies.

Validate YAML, Markdown, identity, destination and writable ticket links.
Report links in ineligible tickets by ID without editing them.
Leave no stale copy. Never edit existing terminal records or repeat identical
evidence or transitions. For a recurrence use a new linked observation.
Route incidental proven issues through the project's authorized ticket-only
route without investigating or fixing them here. Return evidence if that
route would exceed authority.

Refresh after each ticket. Finish only when no further independent work can
proceed and required observations and transitions are saved. Follow native
status rules for stops, limits or blockers. Report queue, independence,
verdicts, states, decisive evidence, gaps and remaining eligible work.
Distinguish proposals from saved changes and queue completion from acceptance.
