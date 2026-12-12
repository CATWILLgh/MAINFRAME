---
name: mainframe-openspec
description: Explore, propose, revise, implement or archive an OpenSpec change when the caller opts in or assigns an existing package.
---

# Develop a change with OpenSpec

Keep ordinary feature work and idea capture on their existing route.
Complexity alone never selects OpenSpec.

## Resolve the planning location

- Identify the active repository and worktree. Check `.docs/openspec/` and
  root `openspec/` for configuration, changes and specs. Resume in the assigned
  tree. For new adoption, track artifacts in `<repo>/.docs/openspec/`. Verify
  symlinks and store redirects. Resolve ownership before using a shared store,
  creating a second tree or moving artifacts.
- Run OpenSpec from the selected tree's parent (`<repo>/.docs` or `<repo>`).
  Use the actual project and its normal entrypoints for code and checks.
  Use the project-required executable. Otherwise try
  `~/.local/share/mainframe/runtime/bin/openspec`, then `openspec` on `PATH`.
  Check version and relevant help. Use that executable throughout.
- For an authorized first proposal with no tree, create `.docs` if needed and
  run `openspec init --tools none` there. Keep agent integration in MAINFRAME.
  Before changing a package, verify local configuration and CLI root via
  `openspec list --json` or that release's equivalent read-only command.
  Request a missing CLI through the MAINFRAME installer outside the project.
  If the root is uncertain, report the gap. Continue read-only exploration
  while setup is pending.

## Explore, propose and revise

**Explore** the code, contracts and tests. Distinguish current behavior from
desired outcomes. Resolve consequential unknowns with the caller. Stay
read-only until artifact work is requested.

**Propose or revise** in place. Reuse the verified listing to identify
the package. Use `openspec new change <id>` only for a new one.
Follow the selected schema and dependency order from
`openspec status --change <id> --json` and
`openspec instructions <artifact> --change <id> --json`. Verify resolved
paths belong to the change before writing. Leave implementation for apply.

In the default schema, capture purpose and scope in the proposal, observable
capability changes in delta specs, technical decisions in design when needed,
and implementation and checks in tasks. Preserve full modified requirements
and applicable scenarios at actual capability paths. Specify tests of user-visible
outcomes through normal entrypoints. Join conditions that can drift apart,
such as list order and the timestamp displayed on the same row. Use a
supported no-spec path when no specification-level behavior changes.

Resolve ownership with the caller before transferring existing contracts.
Keep one authoritative account. Link requested `/todo` updates briefly to
the package. Maintain governance and durable agreements only at their
instruction or skill owner when a decision changes and scope permits.

## Apply, verify and archive

- **Apply** under implementation authority. Reload current artifacts for the
  exact ID on resumption. Read `openspec instructions apply --change <id> --json`
  and resolve prerequisites before code changes. Mark tasks complete only
  with evidence of results and required project checks. Reconcile material
  behavior changes with the caller before implementing them. For staged
  integrations, verify authorized account, mode, live calls, lasting effects
  and who performs the first real action. Reuse authority and continue with
  approved fixtures and checks while live decisions wait.
- **Verify** using `openspec validate <id> --type change --strict`. Inspect
  findings and archive merge conflicts even on success. Check behavior
  against scenarios separately and report missing evidence.
- **Archive** only the authorized ID. Read
  `openspec instructions archive --change <id> --json` when supported.
  Resolve unchecked tasks, validation failures and conflicting requirement
  deltas before `openspec archive <id>`. Use non-interactive `--yes` only
  after those checks pass because it also accepts incomplete-work warnings.
  Inspect resulting specs and archive. On failure also inspect the active
  package before retrying.

Use the installed release's help and the official [CLI reference](https://openspec.dev/docs/cli)
for version-specific flags, the [schema guide](https://openspec.dev/docs/schemas/spec-driven)
for artifact formats, and the [quickstart](https://openspec.dev/docs/quickstart)
for the workflow. Manage the shared CLI version through MAINFRAME. Follow the
receiving project's tooling policy for any project-specific dependency change.
