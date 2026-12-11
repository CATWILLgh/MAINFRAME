# Initialize or normalize the project's ticket system

Run only on explicit invocation, without arguments. Establish `docs/tickets/`
and migrate current project tickets. No investigation, deduplication, fixes
or inferred approval.

## Resolve ownership before migration

Inspect effective instructions, locations, schemas, links and Git ownership
only in this project and configured issue routes. Preserve unrelated files,
work and user config. Reuse tracking or ignore policy. Resolve uncertain
sharing before changing ignore rules.

Authority covers local migration and ticket rules. Use authorized exports
for external trackers and retain IDs and URLs. Never mutate the service here.
Create no competing queue without an explicit source-of-truth decision.
Report unresolved ownership as incomplete.

Inventory records and map old to new paths first. Determine state from metadata
and history beyond folder names. Preserve IDs, content, history, evidence and
relationships. Assign missing IDs by the managed rules below. Resolve ambiguous
identities first. Never overwrite or silently replace conflicting IDs.

## Map records conservatively

Map each existing record to one destination:

| Evidence already in the record | Destination |
| --- | --- |
| New finding with no completed investigation | `open/observations/` |
| Unclear open state, missing investigation, or unsupported readiness | `open/needs-scope-review/` |
| A specific unresolved user-owned decision or authority requirement | `open/needs-decision/` |
| Completed investigation, fixed expected behavior and explicit autonomous boundary | `open/ready/`, `execution: autonomous` |
| Completed investigation plus recorded user approval for one bounded implementation | `open/ready/`, `execution: user-approved` |
| Completed implementation with evidence awaiting an independent check | `open/needs-verification/`, preserve its evidenced execution route |
| Existing explicit terminal resolution | `archive/resolved/` |
| Existing explicit rejection, supersession, or duplicate outcome | `archive/rejected/` |

Resolve ambiguous open or terminal status. Preserve legacy closure evidence
and uncertainty without claiming fresh independent verification. Route legacy
implementations lacking an execution route to scope review. Only this command
may normalize legacy terminal paths and metadata after a recovery snapshot.
Leave canonical terminal records intact. Recurrences get new linked tickets.

## Migrate recoverably

Before editing existing tickets save original bytes, modes, identities,
path mapping and completion markers in `docs/tickets/.migration/`. Exclude
credentials and unrelated files. Resume from mapping and actual files.
Leave unresolved material in place and initialization incomplete.

Create the seven lifecycle directories below and `.campaigns/`. Normalize
records to the managed format. Preserve legacy facts and fields. Retain
old `status` only in recovery evidence. Use `unknown` for unavailable legacy
origin, component or date. Move one record at a time. Verify destination and
recovery mapping before removing an old path. Update mutable ticket and
inbound documentation links locally. Preserve external links, unrelated
prose, code and config. Repeat runs on a canonical system must change nothing,
including snapshots.

## Install the ticket-root instructions

Reconcile the exact managed blocks in `docs/tickets/AGENTS.md` and
`docs/tickets/README.md`. Preserve outside material and resolve actual
conflicts. Working commands read AGENTS.md even without native nested loading.

AGENTS.md managed block:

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

README.md managed block:

```markdown
<!-- MAINFRAME ticket entry: begin -->
# Project tickets

Read [AGENTS.md](AGENTS.md) for directory, record and lifecycle rules before working on tickets.
<!-- MAINFRAME ticket entry: end -->
```

New observation template; substitute facts and do not leave placeholders:

```markdown
---
id: "<new-id>"
title: "<problem>"
component: "<component>"
created: <YYYY-MM-DD>
created-from: "<task or investigation>"
---
# <problem>

## Evidence

- Trigger and location: <specific conditions and source link>
- Actual behavior: <supported observation or demonstrated defect>
- Expected behavior: <requirement and source>
- Consequence: <supported impact>
- Uncertainty: <material unknowns, or none>
```

## Verify initialization

Validate every changed record's YAML, string ID, facts, filename, directory,
execution route, evidence and links. Report historical links in untouched
terminal records separately. Reconcile counts and identities with the original
inventory to detect loss, overwrites and duplicates. Exclude recovery and
campaign files from ticket selection.

Check the next command for synthetic in-memory examples of a new observation,
autonomous ready work and completed implementation. Verify a second pass
would change nothing. Report root, counts, legacy exceptions, recovery path
and unresolved mappings or ownership. Require contract compliance and
preserved evidence before declaring success.
