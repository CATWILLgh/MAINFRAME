# Canonical installation guide

Use the [bootstrap](../../ADAPT-MAINFRAME.md) for installation. This
repository-only guide routes product procedures and adapter development.
The installer translates canonical sources. Resolve conflicts, unexpected
environments, current-surface discovery and activation at the receiving
product. Keep generated content outside the source tree.

## Authority map

| Source | Owns | Does not own |
| --- | --- | --- |
| [ADAPT-MAINFRAME.md](../../ADAPT-MAINFRAME.md) | Fixed entry path, sequence, state loop, completion boundary | Per-product syntax or component semantics |
| [ADAPTATION.example.json](../../ADAPTATION.example.json) | Exact installable identities, source paths, and state shape | Discovery mechanics or evidence |
| This guide | Adaptation method, native orientation, verification, and recovery | Canonical component behavior |
| [Maintained installer](../../install.py) | Deterministic packaging, owned writes, update, recovery, and executable checks | Rewriting canonical content, deciding user instruction conflicts, or assuming untested native behavior |
| Canonical component source | Product-neutral behavior and boundaries | Target paths, metadata, registration, or permissions |
| Component tests | Executable source guarantees covered by those tests | Native discovery or host enforcement |
| [README.md](../../README.md) | Human-facing product overview | Installation procedure |

When text conflicts, do not combine both versions. Identify the owner in this
table, use current evidence, and correct or escalate the actual owner.

## Progressive reading route

For Codex Desktop or CLI, use the [Codex procedure](codex-installer.md). For
ZCode Desktop, use the [ZCode procedure](zcode-installer.md). For an ordinary
installation follow only that procedure and the [verification boundary](verification.md#routine-installation-and-adapter-validation).

For DeepSeek Harness, use the separate [plugin package guide](dsh-adapter.md).
It covers source checks, independent `.tgz` archives, and profile installation
and lifecycle through DSH's native `plugin_manager`.

Products without a maintained installer require separately assigned adapter
development. Use native pages to orient that work and to verify adapter
behavior against the current product.

## Desktop version policy

The [Desktop ranges](../../installer/desktop.py) use the bundled Codex engine
or the ZCode build from the application plist. Compare numeric fields in order.
A Codex prerelease precedes its stable release. Older individual mappings keep
their existing scope. Codex CLI and DSH use separate rules.

For builds in range, `desktop_compatibility` reports the minimum, the latest
reviewed build and whether this exact build was reviewed. A
`compatibility_warning` allows delivery with the usual configuration, ownership,
dependency and convergence checks. Stop on conflicts. Treat native limitations
as provisional on unreviewed builds. Verify discovery, trust and activation on
the target surface before relying on them. A full update invalidates earlier
native proof when the version changes. Scoped updates cover only their scope.

Follow these steps when updating MAINFRAME for a new Desktop release.

1. Compare the [Codex changelog](https://developers.openai.com/codex/changelog/)
   or [ZCode changelog](https://zcode.z.ai/en/changelog) with the last review.
   Inspect the actual engine schemas or shipped bundle for changes to loaders,
   permissions, event data, lifecycle and delegation.
2. Revisit partial mappings and existing features that could improve them.
   Adapt affected bindings first. Check fresh delivery, upgrades, preserved
   user choices, conflicts and repeat verification in disposable profiles.
   Run the relevant native probes and record their limits in the native guide.
3. Add a reviewed build only after those checks. Raise the minimum only when
   required by the adapter, with an explicit decision about older installations.
   Keep the product guide and compatibility table in sync.

## Adapter development and acceptance

For separately assigned adaptation, load only what the current decision needs.

1. Read [process.md](process.md) once to establish how delivery and state work.
2. Read [verification.md](verification.md) before assigning any final status.
3. For the active inventory entry, read one component guide and one native
   product page.
4. Read the canonical component source and its directly linked resources.
5. Open one problem note only when its `Use when` condition matches.
6. For assigned native acceptance, record the result of each scoped probe.

This route is both a context budget and an ownership rule. A native page is an
orientation map, not permission to skip current official documentation.

## Component guides

- [Credentials](components/credentials.md)
- [Global instruction](components/instructions.md)
- [Skills](components/skills.md)
- [Agents and subagents](components/agents.md)
- [Commands](components/commands.md)
- [Hooks](components/hooks.md)
- [Integrations, runtime, settings, and permissions](components/integrations.md)

## Native product pages

Each page records a dated orientation to likely native mechanisms and the
questions that still require verification against the installed version.

- [Codex](native/codex.md)
- [ZCode Desktop](native/zcode.md)

These research notes support separately assigned adapter development.

- [Claude Code](native/claude-code.md)
- [OpenCode](native/opencode.md)
- [Pi](native/pi.md)

If the product is not listed, apply [process.md](process.md) directly and add a
native page only after authoritative documentation and a reproducible probe
establish a stable mapping. Do not derive a new product from a similar one.

## Problem notes

- [Existing installation](problems/existing-installation.md)
- [Ownership collision](problems/ownership-collision.md)
- [Discovery and reload](problems/discovery-and-reload.md)
- [Desktop and CLI divergence](problems/desktop-cli-divergence.md)
- [Permissions and secrets](problems/permissions-and-secrets.md)
- [Unsupported capability](problems/unsupported-capability.md)
- [Rollback and recovery](problems/rollback-and-recovery.md)

Every problem note uses the same shape: `Use when`, `Desired result`, `Inspect`,
`Adapt`, `Verify`, `Record`, and `Never do`. Keep fixes bounded to the exact
failure instead of restarting the full installation or scanning unrelated user
data.

## Repository and payload boundary

The repository is both canonical product source and installation workspace.
The [inventory](../../ADAPTATION.example.json) identifies the exact sources.
The Codex and ZCode adapters install the MAINFRAME components they support.
The inventory's four plugin entries are built separately for DSH profiles.
Root instructions, this documentation, adaptation state, tests, installers,
templates, local `.agents/` knowledge, archives, tickets, caches, and Git data
remain repository support.

A listed hook may require the maintained adapter's small native transport.
That support is installed only as part of its binding; it does not make the
whole installer directory or another component installable.

The exception is not a directory: the inventory explicitly lists the exact
`shared/credentials/mainframe-secret` file as payload. Its sibling installer, template,
index, and tests remain here.

## Maintaining this guide

Update the narrow owner whenever product behavior changes:

- inventory or source identity: `ADAPTATION.example.json`;
- canonical behavior: the component and its tests;
- cross-product adaptation rule: the matching component guide;
- documented product mechanism: the matching dated native page;
- repeated recovery case: the matching problem note;
- fixed trajectory or completion boundary: `ADAPT-MAINFRAME.md`.

Do not paste the same rule into several layers. Link to its owner and keep the
caller readable from zero prior context.
