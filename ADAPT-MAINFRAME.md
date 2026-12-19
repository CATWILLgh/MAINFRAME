# Install MAINFRAME into the running product

Apply the [file-selection rule](AGENTS.md). In Codex or ZCode Desktop this
file alone requests installation or update without another launch phrase.
Follow any separate task instead. Incidental reading never starts installation.
For DeepSeek Harness open the [DSH guide](docs/installation/dsh-adapter.md)
for orientation. Install or update only explicitly selected plugins in the
specified profile through its native package manager.

## Establish the source and target

Require this file, [ADAPTATION.example.json](ADAPTATION.example.json),
`install.py`, `installer/`, `docs/installation/` and every listed source in
the current MAINFRAME workspace. Run from that root. Never search other
checkouts, archives, backups or home for replacement sources.

Target only the requesting surface. Desktop may run installer shell commands
without launching a CLI agent or separate app-server. CLI must leave Desktop
alone. Shared files grant no additional authority.

Preserve authentication, credentials, protected stores, sessions, history,
projects, worktrees, user instructions, unrelated config and dirty work.
Keep canonical sources unchanged. Limit repository writes to ignored
adaptation state, the non-secret credential index and authorized feedback.
Exclude repository documentation, tests, development skills and local state from payload.

## Select the maintained installer

Read only the matching [Codex](docs/installation/codex-installer.md) or
[ZCode Desktop](docs/installation/zcode-installer.md) procedure. Use its
mapping for rendering, ownership, writes and recovery. Resolve semantic
conflicts and unexpected environments. Never use manual copying, generic
adaptation loops, replacement installers and model-based adaptation.

For unsupported products or versions report the exact missing mapping or
compatibility work. Native orientation pages support separately assigned
adapter development.

## Complete the bounded delivery pass

1. Run the read-only `plan`. Address reported conflicts. For instruction
   review read the current owner and canonical body. Compatible text needs
   no extra approval.
2. Run `apply` on the reviewed plan. Use explicit legacy adoption only when
   its checks recognize the installation.
3. Run deterministic `verify` once for files, resources, substitutions,
   configuration, preservation and convergence. Investigate failures at
   their owner. Avoid unchanged retries and preserve user edits.
4. Finish independent delivery despite unresolved native capabilities.
   Report limitations and the required activation or new-session handoff.

Reserve model turns, operational commands, credential tests, browsers and
native hook exercises for separately authorized [adapter validation](docs/installation/verification.md#routine-installation-and-adapter-validation).

## Keep state small and truthful

The [inventory](ADAPTATION.example.json) owns schema and identities. Let
the installer create or migrate ignored state, reconcile actual files and
conservatively retain applicable verification. Keep session reports separate.

- `delivery: pending` means files or a representable binding remain undelivered.
- `delivery: installed` covers checked files and registrations only.
- `delivery: unsupported` requires an established capability gap and `reason`.
  Omit verification for that row. Untested capabilities remain unverified.
- `verification: pending` or `passed` tracks native behavior separately.
  File presence, parsing, old schema-1 status and unsupported claims cannot
  prove it.
- Reserve `next_action` for a component-specific step. Record shared activation
  or reload once in `next_actions`.

## Recovery and final report

Use only maintained recovery, disable and removal operations. Follow
[safe retirement](docs/installation/problems/rollback-and-recovery.md#retire-hooks-safely).
Keep callable inert callbacks and cleanup instructions until old scopes
unload them. Preserve scoped rollback material until recovery finishes.
Do not create full-profile archives or logs.

Report product, surface, delivery verification, missing or unsupported
components, activation and recovery blockers once. Omit successful file
lists. Delivery may finish with native verification pending. Full acceptance
needs separate evidence.
