# Implement project tickets

Run only on explicit invocation, without arguments. Process the whole eligible
queue, continuing any existing goal across turns without starting another.
Implement and validate each correction, then route for independent verification.
No unrelated discovery, refinement, self-acceptance, closure of implemented
work or deployment.

## Scope and authority

Read the current project's `docs/tickets/AGENTS.md` before writing. Check
layout, format and lifecycle. If missing or conflicting, report the need for
explicit `mainframe-tickets-init`. Preserve directory states, string IDs,
YAML, evidence, links and tracked or ignored ownership. Exclude `.campaigns/`
and `.migration/` from ticket scans.

Select only `docs/tickets/open/ready/` records with `execution: autonomous`
and an evidenced `Autonomous implementation boundary`. Never consume
`user-approved` records in this campaign. The invocation permits necessary
reversible local project and ticket edits in the current checkout and, unless
forbidden by caller or project, a local Conventional Commit per verified fix.
Preserve branch, unrelated changes, processes and user config. No authority
here for remote or shared writes, destructive data or history operations,
material infrastructure changes, deployment or push.

## Work one ticket at a time

Refresh the queue before each selection. Keep the active ticket in ready until
routed. Limit delegates to that ticket. Inspect their changes, evidence,
limits and assumptions. Save progress and evidence in the ticket as established.
Under `.campaigns/` retain active ticket, completed steps, remaining work,
handled IDs, validation, commit references and pending writes. On resume,
check actual diff, tickets and commits before repeating work. Revisit blocked
or rerouted tickets only on material changes.

If a write is unavailable, preserve the complete proposed update and missing
action in permitted campaign state. Continue independent ready work when
the checkout remains safe. Never claim unsaved transitions.

## Revalidate readiness before editing code

Establish the current observable problem, supported expected behavior, affected
scope and testable acceptance. Reuse applicable refinement evidence. Resolve
external contracts, compatibility, APIs and uncertain choices with current
primary web sources and available MCP resources when relevant. Record source,
version, conclusion and uncertainty. Keep private data and credentials out of
queries. Inspect commands, scripts, fixtures, setup, services and dependencies
first. Minimize local infrastructure. Remote, shared, staging or production
access needs existing explicit authority. Public research remains available.

Check whether the correction would decide anything beyond established
requirements, project instructions or recorded decisions. Consider product
and business rules, user-visible behavior, public contracts, data meaning,
ownership, retention, migration, destructive transformation, compatibility,
security, privacy, access, infrastructure topology, shared or live resources,
availability, operational risk, recurring cost, irreversible rollout and
authority. Choose ordinary reversible engineering details within scope.

Route ineligible work without implementing it.

- `open/needs-scope-review/` for materially incomplete or stale evidence,
  scope, behavior or acceptance. State the gap and what would resolve it.
- `open/needs-decision/` for a material choice left to the user or another
  authority. Record the question, viable options, consequences and why
  existing authority falls short.
- `archive/rejected/` for a disproved or duplicate claim with evidence.

If new scope or decisions emerge mid-fix, stop that implementation. Make
partial work safe, record changes and remaining work, reroute and leave it
uncommitted. Continue other tickets only with a safe checkout.

## Correct and verify

Use `mainframe-testing`. Before changing behavior confirm a faithful focused
failure and its cause. Follow the shared CI method for CI-only boundaries.
Validate nonbehavioral prose or structure directly. Changed generated-output
contracts require behavioral proof through their consumers.

Deliver the smallest complete fix across affected locations with regression
protection. Preserve unrelated behavior. Leave no placeholders, TODOs,
suppressed failures, weakened assertions, skipped checks, obsolete compatibility
code or hidden follow-ups in place of required work. Record separate evidenced
issues through the authorized project route and return to this ticket.

Confirm the original failure now passes for the intended reason. Run nearby
fast checks for affected business rules, logic, functional and adjacent paths.
Broaden only for changed risk or an assigned full pass within authority.
Diagnose flakes, surface failures and distinguish local results from required
CI evidence. Record locations, sources, red/green evidence, checks, meaning,
limits and checkpoint references under `Implementation` for independent replay.

After complete correction and proportionate local validation move to
`open/needs-verification/`. For every transition preserve investigation,
acceptance, identity and execution metadata. Verify YAML, Markdown, links and
destination with no stale ready copy.

## Checkpoint before advancing

Inspect the diff. Commit only this ticket's verified changes including tracked
ticket moves. Reference the ID in the Conventional Commit. Preserve unrelated
and partially staged changes. Never force-add ignored tickets. Record the
commit in campaign state or the established ticket mechanism without amending
a commit to include its own hash. For no code changes explain and route
appropriately without an empty commit. If policy forbids commits or ownership
cannot be isolated, preserve verified work and report the exact limitation.

Continue until a fresh pass finds no further permitted implementation. Account
for every reroute, including missing decisions, evidence and authority. Require
saved outcomes and transitions and all required permitted checkpoints before
success. Preserve stopped or resumable status for user stops, native limits
or unresolved writes or checkpoints. Report queue, tickets, states, paths,
locations, checks, commits or exceptions, remaining work and decisions or
missing actions. Distinguish proposals from persisted changes.
