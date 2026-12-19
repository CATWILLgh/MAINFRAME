# ZCode Desktop adaptation

The latest reviewed full Desktop delivery mapping is **4.2.1.11467**. Its
[shipped runtime checks](zcode-evidence.md#desktop-42111467)
cover hook dispatch, resource discovery, task restart and subagent settings.
The [installer](../zcode-installer.md) applies a minimum version policy.
The source probes require a reviewed build and identical runtime bytes. To exercise
current MAINFRAME output through the pinned loaders, pipe
`python3 -B tests/probes/zcode_payload.py` into
`node tests/probes/zcode_current_contract.cjs /path/to/zcode.cjs 4.2.1.11467 --payload`.
This uses in-memory files and checks global rules, 27 skills, one automation
projection, ten command expansions and seven roles. It cannot prove live loading.

Earlier full mappings include [4.2.0.11320](zcode-evidence.md#desktop-42011320-hook-transport),
[4.1.2.11125](zcode-evidence.md#desktop-41211125-public-contract),
[3.18.2.10443](zcode-evidence.md#desktop-318210443-hook-contract),
3.18.0.10300 and [3.17.1.9553](zcode-evidence.md#desktop-31719553-full-delivery).
Installed build **3.17.2.9661** has
[selected-skill reader evidence](zcode-evidence.md#desktop-31729661-private-skill-reader)
and a [bounded hook source probe](zcode-evidence.md#desktop-31729661-hook-contract-probe).
Desktop **4.0.0.10870** supports a [selected update of the project harness skill](../zcode-installer.md#deliver-one-skill).
Its [public-contract probe](zcode-evidence.md#desktop-40010870-public-contract)
covers discovery, hooks and the child runtime.
The [goal pause probe](zcode-evidence.md#desktop-40010870-goal-verification-and-pause)
exercises interruption and resumption in this build.
The historical mapping was reviewed 2026-09-08 against official documentation and the installed macOS
application, version 3.11.2 (build 3.11.2.6792), with a bounded skill-update
compatibility review on 2026-09-22 for 3.14.3.7762 and
[shipped-code reminder revalidation](zcode-evidence.md#31447912-reminder-revalidation-2026-10-06)
on 2026-10-06 for 3.14.4.7912. Live acceptance below belongs to the older build;
it is not acceptance of the newer one. Use the [maintained installer](../zcode-installer.md) for delivery. This page
records mapping evidence and the boundaries still requiring native acceptance. Target Desktop; the configuration directory's `cli` name does
not require launching a CLI agent.

## Native destinations

| Inventory category | Global destination and adaptation |
| --- | --- |
| Global instruction | Merge canonical `instructions/global.md` into `~/.zcode/AGENTS.md`, preserving user instructions and resolving actual conflicts |
| Skills | `~/.zcode/skills/<name>/SKILL.md`, including every required relative resource; resolve MAINFRAME root and credential-index placeholders in target copies |
| Agents | `~/.zcode/agents/<name>.md`; translate role metadata and required-method links to native skills |
| Commands | `~/.zcode/commands/<name>.md`; keep explicit workflows as native slash commands |
| Hooks | User configuration `~/.zcode/cli/config.json`, under `hooks.events`; preserve unrelated keys and registrations |
| Credentials | Follow the shared [credential component](../components/credentials.md); reuse a compatible helper and the canonical non-secret index |

The application's bundled `zcode-configuration-guide` and diagnostic skills
confirm these roots and precedence. Read the corresponding bundled guide only
for an unresolved schema detail. The [hook guide](https://zcode.z.ai/en/docs/hooks)
also describes reviewed workspace hooks. This adapter writes only user hooks.

## Skills and explicit commands

Keep skill `name` and `description` as native top-level frontmatter. Put the
concrete trigger and benefit early: ZCode presents only an initial description
excerpt to the model. Keep supporting material behind relevant links instead of
expanding the entrypoint. The documented description limit is 1,024 characters.
[Skill documentation](https://zcode.z.ai/en/docs/skill)

Native commands use the filename as their identity and accept `description` and
`argument-hint` metadata. Preserve each canonical command's invocation boundary
and body; do not introduce model/tool overrides without a specific need.
[Command documentation](https://zcode.z.ai/en/docs/commands)

Scheduled-task instructions are sent directly to the Agent and do not pass
through the interactive input box that expands native slash commands. The
`mainframe-tickets-find` workflow therefore also has a narrow skill
projection with the same name. It may write local tickets and campaign
state. The body and catalog require an explicit `/mainframe-tickets-find`
or `$mainframe-tickets-find` request. Implicit loading alone grants no writes.
Keep the native command for interactive use. Do not mirror other mutating or
session-ownership commands into automatically selectable skills without a
separate demonstrated noninteractive need.

Invoke a native command by itself, for example `/mainframe-project-skill`. ZCode treats
everything after the built-in `/goal` as goal text, so `/goal /mainframe-project-skill`
sets or replaces a goal instead of invoking `mainframe-project-skill`; slash commands do
not nest. The `$name` form selects a skill and is a different native mechanism.
If diagnosis finds `~/.agents/skills/mainframe-project-skill`, first inspect the actual
native command at `~/.zcode/commands/mainframe-project-skill.md`. An empty shared
directory is migration residue, not a missing skill that should be recreated.

ZCode also discovers `~/.agents/skills`. An older coexisting MAINFRAME Codex installation can put
command-shaped skills there. The current maintained Codex adapter uses its
private skill root; see [migration](../codex-installer.md#migration-from-the-shared-skill-root). Its `agents/openai.yaml` does not establish ZCode's
explicit-only behavior. Before adding a native command, inspect only matching
inventory identities for this collision. The bundled `diagnosing-skills` guide
documents disabling an individual skill by absolute path with `enable: false`.
Use ZCode's supported setting after verifying its actual container schema; do
not guess JSON, disable all skills, delete Codex files, or edit their shared
bodies. Keep a command pending until its native invocation exists without an
automatically selectable duplicate.

## Applying changes

After skill changes, refresh **Settings → Skills** once. Start a new Desktop
task after a full update or a command change. Check the delivered names in the
native catalog and command menu. Matching files alone cannot confirm discovery.

On a connected task that offers [`/reload`](https://zcode.z.ai/en/docs/commands#reload-the-current-task),
the user can reload rules, project memory, skills, hooks, subagents, MCP and
plugins while keeping the conversation, model, permissions and mode. Use it
only in an idle task with no queued or background work and no active goal.
It interrupts replies, background commands, subagents and workflows, pauses
goals and clears queued messages. Send `/reload` alone without references or
attachments. Wait for the reload result and check the affected resource in
that task. A successful restart alone does not establish that a hook fired.
The documented list omits custom slash commands.

## Roles

Use native `name` and `description`. The documented model field supports a
specific available model or `inherit`; `thoughtLevel` applies with a specific
model. `reasoningEffort` is not the native field. Select an available model and
level only when the role and task justify them. Preserve the MAINFRAME required
skill as an actual method, not merely a role label. If narrowing tools, verify
the exact skill-invocation tool remains available. Roles direct the agent to call
`Skill` for their required method. In 4.2 a role's `skills` list filters both
discovery and loading, so omit it to keep supporting and project skills visible.
Implementation roles check edits directly because child hooks may be absent.
Use a new task or [reload an idle task](#applying-changes) for changed
agent definitions.

Read-only roles disable direct Edit and Write. Parent-authorized Bash and
MCP tools may remain available. The read-only instruction still applies,
and the native tool filter alone cannot guarantee isolation.

ZCode Settings rewrites agent files when the user selects a model, thought
level, color, or AGENTS.md injection policy. Treat those four supported fields
as per-installation native settings: preserve compatible edits and reconcile
their exact bytes into the ownership receipt. Continue to reject edits to the
role body, description, name, or tool boundary. New installations inherit the
current session defaults unless the user configures a role; do not hard-pin one
account's provider model in canonical source.
[Subagent documentation](https://zcode.z.ai/en/docs/subagents)

## Hook transport and acceptance gates

Use the existing canonical detectors; a ZCode binding must normalize native
input/output without changing detector semantics. Configuration-file hooks need
`hooks.enabled: true`. Prefer a bounded synchronous `process` registration with
separate `command` and `args`; native `timeoutMs` is milliseconds. Sessions capture
hook configuration, so [apply changes](#applying-changes) before testing.
A disabled registration
must not invoke a missing executable.
[Hook documentation](https://zcode.z.ai/en/docs/hooks)

ZCode runs hooks from one source in array order. New and all-enabled mappings
register the four Bash pre-action detectors through one private
`mainframe-before-shell` bridge. Successful-edit quality, Fallow, and checkpoint
advice share `mainframe-post-edit`. Preserve existing split callbacks when native
disable choices would be lost by merging them. The bridge isolates detector
exceptions, preserves individual disable markers, deduplicates advice, and
aggregates output with denial taking precedence. Recheck guards on replay.
Concurrent post-edit copies yield to one live handler per session and
operation. Conflicting native response aliases cannot establish authorship.
For a missing file created by `Edit`, require empty requested and reported
originals and matching replacement and current content. Apply the same 4 MiB
input bound to grouped and individual edit callbacks, including pre-edit
capture. Bash keeps its 256 KiB limit.
SessionStart root capture and the Write/Edit/Stop quality lifecycle remain
separate registrations because they consume different events and state.

| MAINFRAME hook | Mapping and proof required before activation |
| --- | --- |
| `mainframe-secret-access` | `PreToolUse` shell input to canonical command; positively recognized denial to native `permissionDecision: deny`; ordinary commands retain native permission handling |
| `mainframe-rg-short-replace` | `PreToolUse` command plus `additionalContext`; prove the advice arrives and execution is not denied |
| `mainframe-destructive-operations` | Capture initialized root at `SessionStart` startup, clear, resume, or fork. Combine it with the actual pre-Bash cwd. Without a root, retain context-free denials. |
| `mainframe-commit-secrets` | Native pre-Bash cwd is the execution cwd; pass it to canonical staged-content inspection. |
| `mainframe-code-quality` | Retain `PreToolUse` capture and matching `PostToolUse` or `PostToolUseFailure` attribution for native `Write|Edit`; use `Stop` only for a positive revalidating block. The full contract remains unsupported because advisory-only Stop output is discarded unless it requests another model turn. |
| `mainframe-fallow-quality` | On reviewed 3.17.1, 3.18, 4.1.2 and 4.2 builds, retain immediate PostToolUse advice for native Write/Edit TS/JS responses. Build an exact addressed diff in memory and verify the postimage. Full completion timing remains unsupported. |
| `mainframe-subagent-selection` | Current Agent input has no per-call model or effort. Report unsupported without a strict runtime denial. Preserve native role model/thoughtLevel presets as configuration, without claiming preventive selection enforcement. |
| `mainframe-todo-limits` | PreToolUse Write/Edit projects addressed content or replacements through the detector. An empty old string can create or fill a blank note. Fuzzy edits and shell writes are outside the preventive binding. |
| `mainframe-commit-checkpoint` | PostToolUse Write/Edit provides bounded non-blocking advice. |
| `mainframe-skill-reminder` | Reviewed 4.2 builds retain delegation advice for the primary caller after Agent or Task. Bash and Read callbacks lack effective skill policy and stay silent. |

Operation and read reminders both require an eligible skill. Native discovery
resolves overrides and host-provided skill services inside the session. A hook's
file roots or one configuration file cannot identify the effective catalog.
[Pinned runtime evidence](zcode-evidence.md#desktop-318210443-hook-contract)

This is the smallest event set that preserves the canonical timing and effect:

- `PreToolUse` is required for the four shell rules and the edit baseline.
  `PermissionRequest` runs only when ZCode would ask the user, so it would miss
  automatically admitted calls; post events are too late for a guard.
- `PostToolUse` reports a successful edit while the responsible model can still
  act. `PostToolUseFailure` retires the matching baseline when the handler or
  serialization fails. Earlier permission and validation failures can bypass
  this event. The corresponding unmatched snapshots expire.
- `Stop` is used only to revalidate and block a still-live attributed quality
  finding. ZCode ignores matchers for Stop and caps continuation at three, so
  the clean path must remain silent. Completion-only advisories are left
  unsupported instead of forcing another model turn. The adapter requests at
  most one repair continuation and returns neutral on `stop_hook_active`, while
  retaining unresolved findings for a later ordinary completion check. The
  native cap does not prove repair.
- `SessionStart` supplies the initialized runtime root before later Bash calls
  can change cwd. The current bundle emits startup, resume, and fork. The
  compatibility matcher accepts clear. Compact can pass a mutable subdirectory
  and must never initialize or overwrite the protected root.

The `ApplyPatch` matcher alias does not establish an executable native edit tool
with an attributable payload in this build. The retained guards and advice use
the reviewed `Write` and `Edit` tools. Reconciliation preserves the positions of
unchanged groups and keeps each event's native enable toggle independent.

`UserPromptSubmit` has no exact tool input and is not a substitute for any of
these bindings. Do not add a hook there merely to remind the model of policy.

The official hook page documents snake_case event fields and camelCase aliases,
JSON denial/context output, and empty successful output. This establishes a
candidate transport, not successful delivery of any MAINFRAME hook. Before
activation, use harmless fixtures for relevant command fields, neutral output,
denial, advisory, and disable/re-enable behavior. Retire callbacks before moving
executables and keep any cached entrypoint inert after disable. Never consume
transcripts to reconstruct missing operation context.

## Bounded installation and separate acceptance

Follow [zcode-installer.md](../zcode-installer.md), which owns the finite
plan/apply/verify route and recognized manual-installation adoption. Do not
regenerate wrappers or replay the probes above during ordinary installation.
Those probes describe separately assigned adapter validation.

The maintained mapping delivers four pre-shell hooks and retains the supported
`mainframe-code-quality` edit and blocking lifecycle for the primary runtime.
The current mapping also retains per-edit Fallow advice. The complete completion
contracts and per-call subagent-selection guard remain unsupported. Ordinary
Agent/Task children omit the hook runner, including custom Markdown roles.
Workflow children can receive the configured runtime. Their hook delivery and
delivery to attached remote hosts remain unverified. See the
[reproducible native code evidence](zcode-evidence.md) for exact functions,
source fingerprint, extracted-function experiments, and live acceptance. The
four pre-shell effects and the primary-runtime `mainframe-code-quality` post-edit and
positive Stop lifecycle have live Desktop evidence on the historical 3.11.2 build. The
advisory-only Stop limitation, default-subagent omission, and cached-callback
retirement boundary remain unproven or unsupported as stated above.

## Commit checkpoint advisory

`mainframe-commit-checkpoint` uses PostToolUse (Write/Edit) to deliver bounded
model context after successful edits. It is independently disableable and never
registers checkpoint advice at Stop or forces continuation. Defaults, metadata
bounds, reset/deduplication, failure behavior and coverage are owned by the
[canonical checkpoint contract](../../../hooks/README.md#adapt-mainframe-commit-checkpoint).
The maintained installer includes its detector and post-edit binding; native
activation remains a separate observation after installation.
