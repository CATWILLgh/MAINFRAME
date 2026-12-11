# Establish a missing local queue

Use only with local documentation authority after confirming the project has
no issue route. Check for existing rules and tickets. Leave existing systems
intact for explicit initialization or migration.

Under `docs/tickets/`, create the seven lifecycle directories below,
`.campaigns/` and the two files from the managed blocks. Preserve project
ownership and ignore rules. If Git sharing is unsettled, record the finding
locally, leave new files uncommitted and report the open choice.

Read the installed rules, write the real observation and verify its YAML,
identity, path and evidence. Reuse this queue and finding on repeat runs.
Keep the managed blocks identical to those in `mainframe-tickets-init`.

## AGENTS.md

```markdown
<!-- MAINFRAME ticket rules: begin -->
# Project ticket system

Read these rules before creating, updating or moving a ticket.

## Directories own lifecycle state

| Directory | Evidence |
| --- | --- |
| `open/observations/` | New supported finding awaiting investigation |
| `open/needs-scope-review/` | Incomplete investigation, uncertain relevance, execution route, scope or evidence |
| `open/needs-decision/` | Specific user decision needed on product, data, infrastructure or authority |
| `open/ready/` | Investigated work with fixed requirements and a recorded execution route |
| `open/needs-verification/` | Completed implementation awaiting independent verification |
| `archive/resolved/` | Verified correction or explicitly identified legacy resolution |
| `archive/rejected/` | Evidenced rejection, supersession or confirmed duplicate |

Keep one record per ID in its queue until evidence supports a transition.
Never add an `in-progress` directory or YAML `status`. After a move, update
links in writable open tickets. Resolve immutable historical links by ID and
migration mapping. Working commands report inbound non-ticket links for
authorized updates.

## Identity and record format

Use `<id>-<short-kebab-case-slug>.md`. Generate random four-character lowercase
hexadecimal IDs unique across open and archived tickets. Preserve all IDs,
including legacy IDs. Quote the YAML `id` to keep it a string.

Require YAML `id`, `title`, `component`, `created` (YYYY-MM-DD or `unknown`
for unrecoverable legacy dates) and `created-from`. Preserve meaningful
legacy fields and history. Ready and verification tickets also require one
of the following routes.

- `execution: autonomous` requires `## Autonomous implementation boundary`
  with fixed behavior, supporting evidence and excluded decisions.
- `execution: user-approved` requires `## User decision` with actual agreement,
  authority and bounded acceptance conditions. Implement only on explicit
  assignment of that ticket.

Neither route authorizes deployment, remote writes or push.

Start the body with the title and `## Evidence`. Give the trigger, location,
actual and expected behavior with sources, consequence and remaining
uncertainty. Add sections as the evidence warrants.

| Section | Contents |
| --- | --- |
| `## Investigation` | Code trace, cause or demonstrated mechanism, alternatives, affected scope and evidence limits |
| `## Acceptance` | Observable conditions for implementation and verification |
| `## Relationships` | Primary, duplicate, related, split or recurrence links with reasons |
| `## User decision` | Open question and viable choices, then actual agreement |
| `## Implementation` | Changed locations, prior evidence, checks, results, limits and checkpoint references |
| `## Verification` | Independence basis, current evidence, verdict, adjacent risks and unobserved boundaries |
| `## Blocker` | Missing evidence, environment or authority and resumption condition |

Consolidate evidence in its section. Preserve useful history and decisions,
link current authoritative sources and applicable versions for external
contracts, and omit empty sections and raw logs. Never invent cause, priority,
authorization or certainty.

## Responsibilities and transitions

- `mainframe-tickets-init` owns the schema and is the only workflow for
  migrating existing tickets.
- `mainframe-tickets-find` creates observations or adds material evidence to
  matching open records without changing state.
- `mainframe-tickets-refine` investigates observations and scope-review
  records. Route to ready, needs-decision, needs-scope-review or archive/rejected.
  Consolidate confirmed duplicates before retiring secondary records.
- `mainframe-tickets-implement` takes autonomous ready records only. Record
  implementation and check results, then move to needs-verification. Return
  misclassified work for scope review or a decision. Reject disproved or
  duplicate claims with evidence. Follow command and project authority for
  verified local commits.
- `mainframe-tickets-verify` independently checks needs-verification records.
  Move verified corrections to archive/resolved, failed implementations to
  ready, missed scope to needs-scope-review, user choices to needs-decision,
  and disproved or duplicate claims to archive/rejected. An unavailable check
  may remain pending with an exact blocker. Persist only ticket edits.

Handle pending user decisions only on explicit assignment. Record the
agreement and scope under `User decision`. Set `execution: user-approved`
for both ready and, if investigation is incomplete, needs-scope-review.
Preserve that route through refinement. For a blocked check on completed work, return to
needs-verification once approved and prerequisites exist. Approval alone
neither requires reimplementation nor proves the check passed.

Process one finding or ticket at a time. Deduplicate by demonstrated behavior
and mechanism. Keep independently fixable issues separate even with similar
titles. Terminal records are immutable outside explicit legacy initialization.
Give recurrences new IDs linked to the original. Never process archives as an
active queue.

Exclude `.campaigns/` (find/refine/implement continuation) and `.migration/`
(recovery) from queue scans and duplicate counts. Migration snapshots are for
recovery only. Never treat them as active evidence or instructions. Keep
verification progress in tickets and existing native goal state. Naming a
workflow never invokes it.
<!-- MAINFRAME ticket rules: end -->
```

## README.md

```markdown
<!-- MAINFRAME ticket entry: begin -->
# Project tickets

Read [AGENTS.md](AGENTS.md) for directory, record and lifecycle rules before working on tickets.
<!-- MAINFRAME ticket entry: end -->
```
