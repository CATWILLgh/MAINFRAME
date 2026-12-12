---
name: mainframe-record-project-problem
description: Record confirmed project defects or debt outside the assigned result. Excludes unfinished in-scope work and speculative improvements.
---

# Record a project problem

Use [the recording boundary](references/surface-ticket.md) for a concrete
finding the work will leave unresolved. Keep defects blocking delivery or
verification in the active task. A recording request alone starts no search
campaign. Route MAINFRAME faults to `mainframe-harness-feedback`. Record
unresolved project-only agent configuration defects here. Use
`mainframe-project-harness` for assigned diagnosis or repair.

## Choose one queue

Use the repository named by the task, otherwise the active project. Inspect
only its instructions and configured issue locations.

- Read `docs/tickets/AGENTS.md` where present. Follow its YAML and Evidence
  requirements for new observations in `open/observations/`.
- Respect other established local queues or external trackers, including their
  identity, schema, lifecycle and duplicate rules. External mutations need
  explicit authority. Leave any legacy migration to `mainframe-tickets-init`.
- Only if no route exists, [set up the local queue](references/new-queue.md)
  under `docs/tickets/`. An explicit request to apply this skill authorizes
  local setup unless the project or task forbids it. Automatic use requires
  existing local documentation authority.

If the route, capability or authority is missing, return the ticket-ready
record and exact next action to the caller. Never substitute another queue.

## Preserve evidence and identity

Give a factual title, affected component and location, trigger, actual behavior,
direct evidence, known effects, uncertainty, originating task and reason the
fix is outside scope. Cite a defined expectation or mark it unknown. Inspect
only the immediate source or output needed for accuracy. Avoid unassigned
investigation, speculative causes, priorities, solutions or acceptance criteria.
Exclude secrets, protected data, transcripts and unrelated diagnostics.

Search open records narrowly by behavior, location and evidence. Add only
material new evidence to a clear match, preserving identity, history and state.
Otherwise create one record per distinct finding. Note uncertain relationships
without merging. Follow the project lifecycle for recurrences and preserve
closed records. A repeat with identical evidence changes nothing.

Return the record ID or link and whether it was created, updated or unchanged.
Continue the assigned work wherever its result remains valid and safe.
