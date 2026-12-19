---
name: mainframe-harness-feedback
description: Report evidenced MAINFRAME instruction, discovery, hook or adapter faults. Excludes valid denials, project-only settings and app bugs.
---

# Report a MAINFRAME harness fault

Use this route for faults in MAINFRAME semantics or adaptation, including
precedence, registration, agents and differences between invocation paths.
Use `mainframe-project-harness` for authorized local configuration repairs and
`mainframe-record-project-problem` for application, data, infrastructure or
project documentation defects.

## Preserve evidence

Give a factual title, affected component, product, known version and surface,
execution path (such as delegated review), trigger, actual behavior, sourced
expectation where available, and practical consequence. Include minimal
redacted evidence. Distinguish observation, reproduction, inference and
remaining uncertainty. Preserve useful findings even before diagnosis.

Exclude secrets, protected stores, telemetry payloads, transcripts, unrelated
project data and speculative severity or cause. Never create a test ticket
in a real queue.

## Use the configured destination

`{{MAINFRAME_ROOT}}/docs/tickets/open/observations/`

In an installed copy an unresolved placeholder is a defect. Never search other
locations, projects, home or app data, archives, backups, mounts or Trash to
guess the root. Read-only recipients return the record to the caller. With write authority
list only open observations and create or update the matching record. Create this exact directory only for the first
real report with authority.

Compare component, trigger, behavior and evidence in open observations. Add
only material new evidence to a clear match, preserving identity and history.
Otherwise create one observation and note uncertain relationships separately.
Repeating a report with identical evidence changes nothing. Leave archives
untouched.

Confirm the record and return its path or ID and whether it was created,
updated or unchanged. A hook message alone cannot prove filing. If the root,
path, capability or authority is unavailable, return the complete redacted
record and exact missing prerequisite to the caller. Keep it out of the
receiving project's queue.

Continue work wherever safe and valid. Fix MAINFRAME only under an authorized
assignment. Never disable a guard to avoid its refusal.
