# Codex orientation

Last reviewed 2026-12-19 for Desktop engine `0.179.0-alpha.5.1`.

Use the [maintained Codex installer](../codex-installer.md) for its inspected
runtime mapping. This page owns native evidence and revalidation decisions;
the installer owns repeatable packaging and lifecycle operations. Recheck the
version, effective home/configuration layers, and requested Desktop/CLI surface.
Revisit the relevant official contract when a mapping or observed behavior
changes instead of repeating full adaptation research for an unchanged runtime.

## Desktop 0.179.0-alpha.5.1 catalog and hooks

ChatGPT Desktop `26.1215.41732` build `45005` on macOS ARM64 bundled
[`0.179.0-alpha.5.1`](https://github.com/openai/codex/releases/tag/rust-v0.179.0-alpha.5.1).
The package metadata and executable agreed. The engine SHA-256 was
`226621cc5defa64283db7e38f9dca4ce3a83fc0502101b30a6f17a95eef19991`.
The [disposable catalog probe](../../../tests/probes/codex_desktop_contract.py)
found all 27 skills, ten command-shaped skills and ten hook identities.
Local acceleration with the optional dev-server advisory yielded eleven
hook identities. Both runs reported zero diagnostics and untrusted hooks.
Neither exercised a model turn, live trust, callbacks or role enforcement.

- A second `skills/list` after disabling `mainframe-testing` by name
  reported that skill disabled and the other 36 user entries enabled at
  their expected private paths. [Name and path selectors](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/config/src/skills_config.rs#L103-L138)
  already existed at the [0.177.1 minimum](https://github.com/openai/codex/blob/rust-v0.177.1/codex-rs/config/src/skills_config.rs#L99-L134).
  Keep reminders for unrelated skills. The native reader applies ordered
  overrides, whereas the reminder conservatively honors explicit disables
  in readable local layers. The [new catalog layout](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/ext/skills/src/preparation.rs#L30-L35)
  depends on configuration and model capabilities. Preserve that selection.
- Compared with 0.177.4, the [generated command schemas](https://github.com/openai/codex/tree/rust-v0.179.0-alpha.5.1/codex-rs/hooks/schema/generated)
  add only optional `workspace_roots` for PreToolUse, PostToolUse, Stop
  and SubagentStop. The [readable roots](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/hook_environment_executor.rs#L84-L109)
  may be empty or multiple. They cannot establish the [actual shell directory](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/hook_runtime.rs#L306-L328).
  Leave `includeWorkspaceRoots` unset to preserve [hook trust hashes](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/hooks/src/engine/discovery.rs#L1577-L1620).
  Stop still lacks a non-blocking model advice channel.
- [Spawn results](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/tools/handlers/multi_agents_v2/spawn.rs#L189-L200)
  retain the canonical child path through the [shared JSON serializer](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/tools/handlers/multi_agents_common.rs#L71-L90).
  [Role overrides](https://github.com/openai/codex/blob/rust-v0.179.0-alpha.5.1/codex-rs/core/src/agent/role.rs#L77-L117)
  still leave the sandbox to the parent.

The [stable 0.179.0 tag](https://github.com/openai/codex/releases/tag/rust-v0.179.0)
has the same generated hook schemas and revises [pathless skill routing](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/ext/skills/src/prompt_catalog/mod.rs#L278-L294).
The [0.180.0-alpha.8 preview](https://github.com/openai/codex/blob/rust-v0.180.0-alpha.8/codex-rs/hooks/src/engine/dispatcher.rs#L260-L292)
adds native timing diagnostics for slow or failed hooks. These are source
comparisons only. Desktop discovery above applies to the bundled engine.

## Desktop 0.177.4 delegation advice

The [0.177.1](https://github.com/openai/codex/tree/rust-v0.177.1/codex-rs)
and [0.177.4](https://github.com/openai/codex/tree/rust-v0.177.4/codex-rs)
tags have identical hook, tool dispatch, skill and role loading sources.
On these two Desktop engines, review the new `PostToolUse` registration for
`^collaborationspawn_agent$` after a full update. Preserve intentional disables.
The existing pre-launch model selection check stays separate.

The [V2 spawn result](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/core/src/tools/handlers/multi_agents_v2/spawn.rs#L189-L200)
includes the canonical child path even when nickname metadata is hidden.
The [tool dispatcher](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/core/src/tools/registry.rs#L1293-L1340)
uses the successful response body as JSON text. The
[post event](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/hooks/src/events/post_tool_use.rs#L155-L174)
identifies the caller. See the [reminder contract](../../../hooks/README.md#adapt-mainframe-skill-reminder)
for delivery limits.

The bundled 0.177.4 engine (SHA-256
`f991064ea7a2557d663c68eacc5767a18cf5022217b7e2e0f3d30babcef99b9a`)
discovered 27 skills, ten commands and ten hook identities with no diagnostics
in the [disposable catalog probe](../../../tests/probes/codex_desktop_contract.py).
With local acceleration and the optional dev-server hook, the same probe
found eleven hook identities and no diagnostics. The new registration
shares the reminder identity. The probe leaves hooks
untrusted. [Callback tests](../../../tests/test_codex_current.py) use synthetic
events. Live caller receipt and actual review of delegated work remain unverified.

## Desktop 0.177.1 hook transport

ChatGPT Desktop `26.1209.22210` build `38863` ships engine `0.177.1` with
SHA-256 `8dfbdacd12c84dcb0e709eafd7372f160c1b07d25c444ef60ca5854a01edf301`.
Compared with the preceding mapping, the reviewed instruction, skill and
role loaders, hook output schemas and SessionStart advisory contract remain
compatible. Command trust still depends on the declaration at a given
[event and handler position](https://github.com/openai/codex/blob/rust-v0.177.1/codex-rs/hooks/src/lib.rs#L119-L130).
Review [changed declarations](https://github.com/openai/codex/blob/rust-v0.177.1/codex-rs/hooks/src/engine/discovery.rs#L1046-L1094)
after upgrading, retaining user disables.

The [tool event schema](https://github.com/openai/codex/blob/rust-v0.177.1/codex-rs/hooks/schema/generated/pre-tool-use.command.input.schema.json)
distinguishes recorded reviews from execution and flags remote targets.
The bridge keeps local review decisions without creating pending quality
or Fallow state. Explicitly remote patches skip local file checks. Remote
Bash retains context-free guards. For [intercepted shell patches](https://github.com/openai/codex/blob/rust-v0.177.1/codex-rs/core/tests/suite/hooks_intercepted_patch_tests.rs#L741-L770)
the matched pre/post pair uses the inner tool ID. Paths resolve from the
effective tool directory and attribution uses the outer workspace.
The stateless TODO guard checks both the outer workspace and a distinct
Git root at the tool directory.

The [catalog probe](../../../tests/probes/codex_desktop_contract.py) ran
with the bundled engine in two disposable homes, once with Python and once
with the [local build options](../native-hook-releases.md#local-desktop-acceleration).
The probe compares all delivered descriptions with native metadata and checks
errors and warnings separately from hook trust. Both runs discovered
27 skills, ten command projections and ten hooks with zero diagnostics.
A third disposable run with `--dev-servers`, `--native-hooks-binary` and
`--native-hooks-sha256` also matched the optional eleventh binding on
compact and resume. New hooks were untrusted. Catalog discovery leaves live
activation, event execution and role permission enforcement unverified.

## Desktop 0.173.0-alpha.4.1 full upgrade

ChatGPT Desktop `26.1123.101703`, build `33106`, bundles engine
`0.173.0-alpha.4.1`. Its package metadata and the intact executable agree.
The executable SHA-256 is `07d2b5b341ca6ec990d603d0ad616dfb7722c59e04bdc8bcce0de254ba089f38`.
The tagged OpenAI source resolves to commit
`3bfb8fc4d7cc324c5b7cbe30557317ba59fdfbd9`. The source archive SHA-256 is
`84030030b36feaa0e6caae565f79ec300367295934a5b793ae8fcf4b296195dc`.
[OpenAI release](https://github.com/openai/codex/releases/tag/rust-v0.173.0-alpha.4.1)

- Comparison with the preceding 0.169 mapping found identical instruction,
  skill and role parsers, role loader, child permission overrides and
  multi-agent tool specification. The engine batches repository skill-root
  lookups and retains the private user root. Seven native role files remain
  deliverable. Three of them describe read-only roles whose permissions still
  depend on the parent. [Skill roots](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4.1/codex-rs/ext/skills/src/host_roots.rs) ·
  [Child role overrides](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4.1/codex-rs/core/src/agent/role.rs)
- The generated command-hook input and output schemas for the installed
  events and the hook output parser match the preceding release. The new
  optional `onFailure` policy defaults to continuing on handler failure.
  MAINFRAME omits the option. Hook discovery still derives user identities
  from source, event, group index and handler index. The Bash callback still
  receives a local tool workdir override and falls back to the host directory
  for remote execution. The shell guards retain that workdir limitation.
  Quality and Fallow still lack non-blocking advice at completion.
  [Hook discovery](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4.1/codex-rs/hooks/src/engine/discovery.rs) ·
  [Tool workdir](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4.1/codex-rs/core/src/tools/handlers/unified_exec/exec_command.rs#L344-L360)

The public installer upgraded a disposable installation created from
`46d5599` with the previous split hook registrations and existing Python
selection binding. The fixture included foreign settings, a foreign role
and hook, user instructions and a deliberate disable marker. Full apply
updated 34 payload files and two bookkeeping files. The native registrations
and configuration retained their exact bytes. Full verification checked all
11 required tools and reported zero changes. A previously elected dev-server
advisory keeps its binary, native registration and disable control during
subsequent full updates of this build.
[Upgrade regression](../../../tests/test_codex_current.py) ·
[Scoped advisory](../native-hook-releases.md#dev-server-advisory)

The bundled app-server discovered 27 skills, ten command-shaped skills and
ten hook identities with zero diagnostics in both fresh and upgraded profiles.
After scoped delivery in the upgraded profile, it also listed the expected
`SessionStart` advisory. Newly discovered hooks were untrusted. Repeat the
fresh-profile catalog probe with
`python3 -B tests/probes/codex_desktop_contract.py --engine /path/to/CodexCLI.app/Contents/MacOS/codex`.
Fresh-chat activation, callback execution by Desktop and role enforcement
require separate observations in the requested profile.
[Catalog probe](../../../tests/probes/codex_desktop_contract.py)

## Desktop 0.169.0-alpha.11.1 delivery compatibility

ChatGPT Desktop `26.1111.21308`, build `27194`, bundles engine
`0.169.0-alpha.11.1`, identified by its shipped `codex-cli/codex-package.json`.
The exact [OpenAI release](https://github.com/openai/codex/releases/tag/rust-v0.169.0-alpha.11.1)
resolves to commit [226fa88979b1a9d76dc36f339ee9c5fbdb2c8e7f](https://github.com/openai/codex/commit/226fa88979b1a9d76dc36f339ee9c5fbdb2c8e7f).
The downloaded [tag archive](https://codeload.github.com/openai/codex/tar.gz/refs/tags/rust-v0.169.0-alpha.11.1)
had SHA-256 `9e70ef495ada2b43f2cba273b6a6ab2f96be71f2e732ab135c5dd63d083c45a2`.
Comparison with the previously inspected `0.167.0-alpha.4.1` supports the same
Desktop delivery mapping:

- The [skill parser](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/skills/src/parser.rs),
  [role parser](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/agent-roles/src/agent_role_config.rs),
  [role loader](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/agent-roles/src/loader.rs)
  and [instruction reader](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/codex-home/src/instructions/mod.rs)
  are byte-identical. Skill host access was refactored, but the
  [private compatibility root](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/ext/skills/src/host_roots.rs#L150-L171)
  remains `$CODEX_HOME/skills`. Relevant agents, skills, permissions, sandbox,
  hooks and MCP [configuration schemas](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/config.schema.json)
  retain the installed representation.
- The generated hook schemas, [discovery/trust implementation](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/hooks/src/engine/discovery.rs)
  and [output parser](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/hooks/src/engine/output_parser.rs)
  are byte-identical. The [dispatcher](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/src/hook_runtime.rs)
  retains the existing events, identities and output effects. The
  [exec handler](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/src/tools/handlers/unified_exec/exec_command.rs#L349-L364)
  retains local overridden `cwd` attribution and remote fallback; its changed
  environment accessor does not broaden shell protection.
- The [MultiAgentV2 defaults](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/src/config/mod.rs#L1424-L1478)
  retain the `collaboration` namespace and both selection fields. The
  [tool specification](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/src/tools/handlers/multi_agents_spec.rs)
  is byte-identical. Role configuration now uses a session layer, but
  [child overrides](https://github.com/openai/codex/blob/rust-v0.169.0-alpha.11.1/codex-rs/core/src/agent/role.rs#L174-L238)
  still do not replace parent sandbox/approval permissions. Read-only role
  enforcement remains unsupported.

An intact copy of the bundled `CodexCLI.app` reported the expected version;
its executable SHA-256 was
`3ea20787e106af94573d3d6c19480aed93a1334b0dd32b6b04e2f780ce82cf4b`.
The explicit [disposable catalog probe](../../../tests/probes/codex_desktop_contract.py)
used temporary source, home and workspace trees, file-backed empty auth and
disabled analytics. `skills/list`, `hooks/list` and `config/read` discovered
27 skills, nine commands and ten hook identities with zero diagnostics.
All new hooks remained untrusted. To repeat assigned discovery, pass the intact
bundle's executable with `python3 -B tests/probes/codex_desktop_contract.py
--engine /path/to/CodexCLI.app/Contents/MacOS/codex`.

No model turn, hook execution, native trust or live-profile activation was
performed. The [0.167 hook contract](#desktop-01670-alpha41-hook-contract)
and four partial-hook limitations remain the mapping boundary; its historical
behavioral probes are not new 0.169 acceptance. An upgrade fixture preserves
existing hook coordinates byte-for-byte and converges. This admits only the
exact Desktop engine, including its existing skill-only and backlog routes;
CLI and neighboring versions remain excluded. Observe fresh-task discovery,
trust and affected role/hook execution on the running profile before claiming
live acceptance.

## Desktop 0.167.0-alpha.4.1 hook contract

ChatGPT Desktop `26.1106.51428` build `26605` bundles this engine. The exact
[OpenAI release](https://github.com/openai/codex/releases/tag/rust-v0.167.0-alpha.4.1)
resolves to `d2c035639366e0bf2c316aa2065c24aabc12bcdc`. The checked skill
parser, role parser and loader, and global instruction reader match the
`0.165.0-alpha.1.2` sources. The private `$CODEX_HOME/skills` root remains
available. In a disposable profile the bundled app-server discovered all ten
hook identities, 26 skills and nine explicit commands, with zero diagnostics.
The new hook definitions were untrusted. The separately resolved PATH CLI
reported `0.153.4` and retains its own mapping.
[Private skill roots](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/ext/skills/src/host_roots.rs)

- `exec_command` maps to `Bash` before and after execution. The payload contains
  `command`, plus a top-level `cwd`. A local workdir override is reflected in
  that `cwd` while the callback process runs in the host fallback directory.
  Remote execution supplies the fallback and has no executor identity in the
  hook payload. An unequal resolved `cwd` enables relative-target and
  staged-content checks on this exact runtime. An equal `cwd` retains the
  context-free shell checks. Interactive `write_stdin` has no preventive Bash
  callback. [Exec handler](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/core/src/tools/handlers/unified_exec/exec_command.rs#L319-L394)
- The native `apply_patch` route delivers the addressed patch before execution
  and on success. A rejected or failed patch lacks that post event, as does a
  shell-intercepted patch. Native `Add File` can overwrite. Quality and Fallow
  share a 15-minute claim on each absent path. Store only path and operation
  hashes. Competing claims invalidate creation evidence. The first matching
  post releases the path and preserves the result for the other detector.
  This cannot detect an intervening writer outside these callbacks.
  Remote edit delivery and path attribution remain unverified.
  [Patch handler](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/core/src/tools/handlers/apply_patch.rs)
- Role-start advice uses `SubagentStart`. Worker completion uses
  `SubagentStop` and a separate agent identity. An active quality retry emits
  a visible unresolved warning without canceling another hook's continuation.
  Stop has no non-blocking model context channel for Fallow or unavailable
  advice. [Hook dispatcher](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/core/src/hook_runtime.rs)
  [Output contract](https://learn.chatgpt.com/docs/hooks#common-output-fields)
- The default MultiAgentV2 `collaboration` namespace still supplies both
  selection fields and emits `collaborationspawn_agent`. A custom namespace
  or an interface without both fields has no strict binding. On both
  inspected extended runtimes, the child inherits its parent's permissions.
  The installed role file supplies a method, but its `sandbox_mode` does not
  enforce read-only access in that child. [Configuration defaults](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/core/src/config/mod.rs)
  [Role override implementation](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/core/src/agent/role.rs)

An isolated run of the bundled engine with a deterministic loopback provider
observed pre- and post-Bash events, model receipt of ripgrep advice, a staged
fixture secret denied before commit, an oversized todo patch denied, a clean
native patch applied with pre/post callbacks, a failed patch with pre only,
and primary `Stop`. Fallow distinguished a creation from an overwrite. The
selection guard blocked a spawn request without model and effort. An explicit
valid spawn delivered native `SubagentStart` and `SubagentStop`. The run used
a temporary profile. Desktop activation, user trust and remote delivery
require their own evidence.

Fresh extended Desktop mappings group successful-edit quality, Fallow, and
checkpoint advice in the private `mainframe-post-edit` transport.
`mainframe-before-shell` also groups shell guards and skill advice. Both isolate
detector failures and emit one bounded context. Concurrent post-edit copies
yield to one live handler per recipient and operation. Shell replays still
check denials without gaining extra reminder space. For patch attribution,
honor named context, the first matching block and end-of-file placement.
For a single deletion without surviving context, quality checks a bounded
set of possible originals against the pre-edit digest. Unproven locations
stay unattributed. Existing split layouts keep their group/handler positions
and counts, preserving independent native
disable choices. Older mappings retain their supported detector set.
These source changes require delivery and native trust review before a live
activation claim. Preserve owned-group positions and unrelated callbacks when
upgrading. Codex identifies native trust and enabled state by source, event,
group and handler position, with a separate definition hash for each handler.
[Hook discovery](https://github.com/openai/codex/blob/rust-v0.167.0-alpha.4.1/codex-rs/hooks/src/engine/discovery.rs#L769-L808)

## Desktop 0.167.0-alpha.3.2 skill-only delivery

The signed ChatGPT Desktop release `26.1103.41825`, build `25679`, bundles
engine `0.167.0-alpha.3.2`. The [exact OpenAI tag](https://github.com/openai/codex/releases/tag/rust-v0.167.0-alpha.3.2)
resolves to `c40729ea5cf8e947481b130c59807273eda2f8e9`. Comparing Git blob
identities with `0.166.0-alpha.5.1` found identical runtime skill roots,
manifest and metadata loaders, disabled-path handling, and watcher code.
This extends private skill-only delivery to the inspected engine. Use a fresh
Desktop task to observe discovery.

## Desktop 0.166.0-alpha.5.1 skill-only delivery

On 2026-11-04 macOS verified the signed, notarized Desktop release
`26.1027.61615`, build `24141`, and nested engine. The sealed engine manifest
identifies `0.166.0-alpha.5.1`. The [exact OpenAI release](https://github.com/openai/codex/releases/tag/rust-v0.166.0-alpha.5.1)
retains the [$CODEX_HOME skill root](https://github.com/openai/codex/blob/rust-v0.166.0-alpha.5.1/codex-rs/ext/skills/src/host_roots.rs#L125-L142)
and the same [frontmatter parser](https://github.com/openai/codex/blob/rust-v0.166.0-alpha.5.1/codex-rs/skills/src/parser.rs),
loader, disabled-path handling and skill watcher as the prior skill mapping.
This supports the existing private skill-only route on the new engine. A fresh
Desktop task still owns discovery evidence. Other native mappings retain their
previous version boundaries.

## Desktop 0.165.0-alpha.1.2 full delivery

The installed app evidence identifies ChatGPT release `26.1023.51421`, build
`22530`, and bundled `codex-package.json` engine `0.165.0-alpha.1.2`. The engine
identity is unchanged from the inspected delivery runtime; the Desktop app
release is tracked separately and does not extend native acceptance. The exact official tag resolves to
`720fec862a608ae1e5878d1eecb04fb93192e93c`. The relevant downloaded native files
were checked against the complete tag tree's Git blob hashes. This admits full
Desktop delivery for this exact runtime; it does not extend current-version CLI
or nearby prereleases, and does not establish live native acceptance.

| Canonical inventory | Closest native delivery and verification boundary |
| --- | --- |
| Shared credential helper: 1 | Preserve the existing helper/index mechanism; installation never reads protected credential values |
| Skills | All approved packages from the [current inventory](../../../ADAPTATION.example.json) under `$CODEX_HOME/skills`, with placeholders resolved through the existing selector |
| Roles: 7 | Private `$CODEX_HOME/agents/*.toml` with canonical role bodies and method links. The three read-only profiles inherit parent permissions in the native child. |
| Commands | Explicit-only native skills. `todo` accepts caller prose. Actual slash-menu discovery remains pending |
| Hooks: 10 | Every canonical detector is delivered; six contracts are represented directly and four remain explicitly unsupported with useful partial bindings |
| Global instruction: 1 | Managed block in the existing global owner, preserving user text and override precedence |

The tagged [skill roots](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/ext/skills/src/host_roots.rs)
retain the private compatibility root. MAINFRAME never writes the shared user
skill root. The tagged
[role loader](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/agent-roles/src/loader.rs),
[role parser](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/agent-roles/src/agent_role_config.rs),
[configuration schema](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/config.schema.json)
and [instruction reader](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/codex-home/src/instructions/mod.rs)
support the maintained TOML definitions, narrow feedback permission and global
managed block. These source checks prove representation, not permission behavior.

The [hook dispatcher](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/src/hook_runtime.rs)
and exact
[PreToolUse](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/hooks/src/events/pre_tool_use.rs),
[PostToolUse](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/hooks/src/events/post_tool_use.rs)
and [Stop/SubagentStop](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/hooks/src/events/stop.rs)
implementations retain the documented deny, attributed tool input, model context
and completion output shapes. Native pre/post events carry agent identity for
thread-spawned workers; worker completion uses `SubagentStop`. The adapter combines
session and agent identity, never consumes parent quality state for a worker,
and resolves relative patch paths from the native environment directory before
passing project-confined paths to the canonical detector.

Four full contracts remain unsupported for verified reasons:

- The [exec handler](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/src/tools/handlers/unified_exec/exec_command.rs)
  resolves an overridden `workdir` separately but sends only `command` to the
  hook. Common `cwd` is the local environment directory. It therefore cannot
  supply the actual shell working directory needed by full destructive and
  staged/worktree secret protection. Their context-free preventive subsets remain.
- Quality has attributed edit advice and positive completion revalidation, but
  no non-blocking model channel for completion-only unavailable advice. The
  [native turn loop](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/src/session/turn.rs)
  continues after every block without a hook-specific retry cap. After one
  repair continuation, a still-positive callback emits only a visible
  `systemMessage` and retains state. Other hooks can still request continuation.
  Repeated positive-guard parity remains unsupported.
- Fallow cannot provide its completion-time non-blocking model advisory. The
  immediate post-edit fallback reverses uniquely anchored updates against
  bounded addressed TS/JS postimages and includes new files verified by a pre
  event. It builds the diff in memory and calls the unchanged detector. Moves,
  deletes, overwrites, ambiguous hunks and unavailable postimages produce at
  most one bounded unavailable advisory per native operation. A clean result
  is silent.

The existing `collaborationspawn_agent` selection binding is retained. The
tagged [native spawn schema](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/src/tools/handlers/multi_agents_spec.rs)
removes both model and reasoning controls unless its exposure option is enabled.
An unconditional strict `spawn_agent` alias would block interfaces which cannot
supply those fields, so that unverified alias remains neutral. The observed
collaboration interface exposes both controls; its valid, invalid and disable
boundaries remain covered. This does not certify every native feature variant.

The [current hook guide](https://learn.chatgpt.com/docs/hooks) requires review and
trust of non-managed definitions. Full reconciliation preserves existing native
definitions in place, deliberate disables, compatible user settings/roles and
foreign files. New definitions remain untrusted until the user's native review;
the installer never writes trust hashes. Disposable-home tests cover all 50
rows, full update/removal and convergence, state isolation, bounded retry
behavior, exact-edit Fallow advice/privacy, and the dependency dispatch split.
No CLI/model probe or live hook execution follows from those tests.

## Desktop 0.159.2 delivery revalidation

The current Desktop task reported engine `0.159.2`. Compare the exact upstream
tags [0.153.4](https://github.com/openai/codex/tree/rust-v0.153.4) and
[0.159.2](https://github.com/openai/codex/tree/rust-v0.159.2), not a latest branch.
The non-truncated Git trees resolve to `3d2ee51ca2d5db578f328aa75e20aa22c0197c9a`
and `ff6aec96948b70d94983af2641a6b67c94faeff5`. Downloaded relevant files were
checked against their Git blob hashes.

- Native config definitions used by MAINFRAME (`AgentsToml`, `SkillsConfig`,
  `HooksToml`, `HookHandlerConfig`, `SandboxWorkspaceWrite`, `SandboxMode`,
  `PermissionsToml`) are unchanged in the tagged
  [config schema](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/core/config.schema.json).
  The [custom-role configuration](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/agent-roles/src/agent_role_config.rs)
  is also unchanged. This preserves packaging, not proof of parent permission
  enforcement for read-only roles.
- [Host skill roots](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/ext/skills/src/host_roots.rs),
  metadata parsing and host merge rules are unchanged. `$CODEX_HOME/skills`
  remains a supported compatibility root. Host discovery now passes an
  unrestricted filesystem accessor; it preserves that root's previous access
  semantics. Cloud-provider renaming does not change local skill packaging.
- [Global instructions](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/codex-home/src/instructions/mod.rs)
  still prefer `AGENTS.override.md` then `AGENTS.md`. The newer reader retains
  its last good value on read failures and deduplicates warnings. Confirmed
  absence still clears the cache; a failed read does not prove an update loaded.
- `PreToolUse`, `PostToolUse`, and `Stop` event implementations and generated
  input/output schemas, hook configuration, and tool-name mapping have identical
  Git blob hashes. The actual-tool-workdir, exact attributed diff, and
  non-blocking completion-context limitations remain. Preserve useful partial
  bindings and do not claim those missing guarantees became supported.
- The [runtime dispatcher](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/core/src/hook_runtime.rs)
  now supplies the local environment's `cwd` for pre/post tool events, falling
  back to the turn directory. This still does not identify a shell call's own
  working directory. `Stop` retains the turn directory. Forked subagents now
  receive start events; the later reminder extension below binds exact specialized roles.
- The [command runner](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/hooks/src/engine/command_runner.rs)
  drains output while writing input and includes both in the timeout. Unix
  handlers launch in a new process session; restricted environment names are
  filtered from both the session snapshot and hook overrides. No MAINFRAME
  transport change follows from these inspected differences.

The maintained adapter permits this exact Desktop version; unknown versions and
CLI 0.159.2 remain outside this revalidation. Disposable-home checks cover full
skill resource delivery, state truthfulness, convergence, preservation and
rejection before writes for an uninspected surface/version. Native discovery,
trust, lifecycle execution and read-only role behavior remain separate pending
acceptance. A fresh task is the shared loading handoff after delivery changes.

## Desktop 0.165.0-alpha.1.2 skill-only delivery

The official [0.165.0-alpha.1.2 release](https://github.com/openai/codex/releases/tag/rust-v0.165.0-alpha.1.2)
and its complete Git tree resolve to commit
`720fec862a608ae1e5878d1eecb04fb93192e93c`. Inspection was limited to the
skill-package mechanism at that exact tag:

- [host_roots.rs](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/ext/skills/src/host_roots.rs)
  retains `$CODEX_HOME/skills` as a backward-compatible user root alongside
  the shared `.agents/skills` root.
- The [loader constants](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/ext/skills/src/loader/mod.rs)
  name `SKILL.md` and optional `agents/openai.yaml`.
  The [host loader](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/ext/skills/src/loader/host.rs)
  reads the manifest through the frontmatter parser; optional
  [metadata loading](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/ext/skills/src/loader/metadata.rs)
  does not prevent manifest loading when metadata is absent.
- The [frontmatter parser](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/skills/src/parser.rs)
  accepts YAML `name` and `description`; it validates a nonempty description
  and a name of at most 64 characters. This supports the maintained package
  format without rewriting canonical content.

The maintained `--skill` route therefore delivers one complete canonical
package into an existing same-source Desktop installation. It merges only
that package's receipt records and adaptation row, preserving unrelated
installation metadata and native definitions. Disposable-home CLI regressions
cover package bytes/modes, preservation, convergence, ownership conflicts,
unknown identities and rejection of other runtimes, products, actions and
surfaces. Missing unrelated analyzers do not affect this scoped operation.
No whole-product runtime allowance, native hook claim, fresh installation,
CLI compatibility or observed discovery follows from this source inspection.
Discovery remains pending until the new skill appears in a fresh Desktop task.

## Desktop 0.165.0-alpha.1.2 backlog command and guard

The same exact tagged skill loader supports the explicit-only `todo` package.
The current official [slash-command guide](https://learn.chatgpt.com/docs/reference/slash-commands)
places enabled skills in the Desktop slash menu; the
[skill guide](https://learn.chatgpt.com/docs/build-skills) and
[app-server contract](https://learn.chatgpt.com/docs/app-server#skills) document
explicit `$todo <prose>` invocation. Literal `/todo <prose>` on this build and
actual menu discovery remain unobserved. The exact-tag
[hook dispatcher](https://github.com/openai/codex/blob/rust-v0.165.0-alpha.1.2/codex-rs/core/src/hook_runtime.rs)
constructs `PreToolUse` from the tool's JSON input and local environment `cwd`,
and returns a blocked result when the hook outcome requests it. The current
[hook contract](https://learn.chatgpt.com/docs/hooks) specifies `apply_patch`,
`tool_input.command` and `permissionDecision: deny`; it requires trust for
non-managed definitions. This supports the bounded `--todo` delivery route,
without expanding the full runtime mapping. Its transport passes the attributed
patch to the canonical detector; patches without usable `cwd`, shell
writes and other editing tools have no preventive coverage. Disposable-home
checks prove preservation, convergence, ownership rejection and dispatch;
native command discovery, user trust and observed pre-edit denial remain pending.

## Desktop 0.164.0-alpha.11.1 text update

The running Desktop app's engine path and its bundled `codex-package.json`
identify `0.164.0-alpha.11.1`; the older current-thread creation version is not
the installed engine version. The exact official tags
[0.163.0-alpha.11](https://github.com/openai/codex/tree/rust-v0.163.0-alpha.11) and
[0.164.0-alpha.11.1](https://github.com/openai/codex/tree/rust-v0.164.0-alpha.11.1)
have byte-identical global instruction readers
([instructions/mod.rs](https://github.com/openai/codex/blob/rust-v0.164.0-alpha.11.1/codex-rs/codex-home/src/instructions/mod.rs)),
private skill roots
([host_roots.rs](https://github.com/openai/codex/blob/rust-v0.164.0-alpha.11.1/codex-rs/ext/skills/src/host_roots.rs))
and skill frontmatter parser
([metadata.rs](https://github.com/openai/codex/blob/rust-v0.164.0-alpha.11.1/codex-rs/ext/skills/src/loader/metadata.rs)).

This supports only existing Markdown reconciliation: same source, instruction
owner, file set and modes, with native skill metadata except descriptions
preserved. The maintained validator refuses changed hooks, executable support,
role definitions, permissions, fresh installs and another source or surface.
The existing subagent-selection files and registration are retained without
claiming runtime behavior from source comparison. Analyzer readiness remains
visible but text delivery does not install or repair unrelated analyzers.

Disposable-home regressions exercise delivery, convergence, native-file
preservation, rejection boundaries and the ordinary installer entrypoint with
an unavailable analyzer. Structural delivery and convergence do not establish
fresh-session discovery or improved model behavior; use the delivered guidance
in a fresh task for that evaluation.

## Desktop 0.162.0-alpha.17.2 detector repair

Current-task metadata identified this exact Desktop engine on 2026-10-12. The
installed pre-shell transport delivered a denial before execution for a literal
compound shell command containing `git push` followed by `gh workflow run` with
`-f profile=v2`. Inspection
traced the false denial to the canonical destructive detector's handling of
unquoted newlines. This establishes the current command-to-detector-to-denial
path; it does not revalidate unrelated native events, roles or discovery.

The current [official hook reference](https://learn.chatgpt.com/docs/hooks)
still specifies `Bash` with `tool_input.command` and the
`PreToolUse` `permissionDecision: "deny"` result used by the existing bridge.
Its trust rule requires review when the native hook definition changes. The
repair therefore preserves the exact existing registration and bridge rather
than migrating an interpreter or trust definition. No trust record is edited.

The maintained adapter accepts only replacement bytes for the existing owned
`mainframe-destructive-operations.py` detector plus its ownership receipt and
adaptation state. It requires the same source root, unchanged file modes and
all other installation changes absent. Unknown neighboring versions, CLI,
fresh installations, source moves, executable transport, registrations,
permissions and other payload changes are rejected. Dependency provisioning is
not part of this scoped repair; full dependency readiness remains reported.

Disposable-home installer tests cover allowed replacement, convergence,
unchanged native definitions, rejection boundaries, and entrypoint behavior
with an unavailable unrelated analyzer. The existing full mapping guard is
unchanged. Native acceptance after delivery must establish the repaired
allowed command and continued denial of recognized destructive commands on
this Desktop surface; fixture convergence alone does not establish that result.

## Official sources

- [AGENTS.md discovery](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [Skills](https://learn.chatgpt.com/docs/build-skills)
- [Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [Hooks](https://learn.chatgpt.com/docs/hooks)
- [Custom prompts](https://learn.chatgpt.com/docs/custom-prompts)
- [App-server](https://learn.chatgpt.com/docs/app-server)

## Current orientation

| MAINFRAME concern | Native direction to verify |
| --- | --- |
| Global instruction | Codex's global `AGENTS.md` or override layer, preserving user-owned content and precedence |
| Skills | Use the verified private `$CODEX_HOME/skills` mapping below; preserve bundled `.system` skills |
| Agents | Custom agent configuration with per-role instructions, model defaults, sandbox, tools, and skill attachment where supported |
| Commands | Explicit user invocation is required; current custom prompts are documented as deprecated, so first determine whether a user-only skill or another current native command surface preserves the command contract |
| Hooks | `hooks.json` or inline hook configuration at an effective native config layer, with a thin wrapper around canonical detectors |
| Settings and permissions | Effective Codex configuration and sandbox/approval layers, preserving managed and user precedence |

Codex currently documents matching hooks as concurrent. Do not use registration
order as a safety dependency. Each MAINFRAME wrapper must be independently
correct, bounded, and safe when several hooks, sessions, or subagents run at
once.

For the inspected 0.153.4 Desktop engine, all four pre-shell identities share
one `PreToolUse` `^Bash$` command transport. The bridge still dispatches and
disables each canonical identity independently, but starts one Python process
and emits one bounded native result. A denial wins while any distinct advisory
is retained. A clean event emits no stdout or stderr and adds no model context.

## Adaptation decisions

1. Identify the current surface's runtime version, configuration home, skill
   catalog, agent registry, and hook dispatcher. Compare Desktop and CLI only
   when the user explicitly requested both, under the
   [surface rule](../verification.md#desktop-and-cli).
2. Resolve the effective global instruction chain before merging the
   MAINFRAME-owned section. Root [AGENTS.md](../../../AGENTS.md) in this
   repository remains project guidance, not the global payload source.
3. Use the maintained private skill destination below and prove catalog
   visibility and body loading when revalidating a runtime.
4. Generate native custom-agent files or configuration from each role matrix.
   Preserve task-specific model selection under the
   [agent guide](../components/agents.md), including explicit user choices.
5. For commands, prefer a current mechanism that keeps content out of routine
   context and is only user-invocable. Record a degradation if Codex cannot
   represent both properties.
6. Bind hooks only to documented events whose timing and output contract match
   the canonical rule. Verify subagent delivery separately where relevant.

## Decisions that require separate proof

### Explicit commands

The [skills documentation](https://learn.chatgpt.com/docs/build-skills) provides
`policy.allow_implicit_invocation: false` in an installed skill's
`agents/openai.yaml`; explicit `$skill-name` invocation remains available. Check
this route before declaring a command unsupported. Keep the canonical command
body unchanged apart from documented adaptation, and report any remaining
catalog exposure or change from slash syntax as a degradation.

The [deprecated prompt mechanism](https://learn.chatgpt.com/docs/custom-prompts)
is documented for CLI and IDE extension. An interactive CLI rejecting
`/prompts:name` establishes a failure on that CLI version only. It neither
disproves the explicit skill route nor tests Desktop. Passing slash text to a
non-interactive model prompt also does not test the interactive command parser.

### Agent identity and restrictions

The [custom-agent contract](https://learn.chatgpt.com/docs/agent-configuration/subagents)
uses each TOML file's `name` as its identity and requires `description` and
`developer_instructions`. Parsing these fields proves structure only. Check the
effective catalog for every MAINFRAME identity, then perform the role probes
in the [agent guide](../components/agents.md).

Codex documents that live parent sandbox and approval overrides are reapplied
when spawning children. A role file containing `sandbox_mode = "read-only"`
therefore does not prove read-only enforcement under the active parent mode.
Test the effective restriction without changing the user's permission posture;
record an enforcement gap instead of claiming the file guarantees isolation.

Codex documents that explicit `model` and `model_reasoning_effort` fields in a
custom-agent file override spawn choices. When those fields are absent, native
spawn values precede `[agents]` defaults and parent settings. Avoid unnecessary
role-file pins; verify the actual child's model and effort, including their
compatibility, through the installed interface. Recheck its current schema and
any context-inheritance restrictions before claiming per-task selection works.

In the 2026-09-07 installation probe on runtime 0.153.4, a custom-role spawn
from `exec --ephemeral` failed with a missing parent-thread error. The same role
loaded from a disposable persisted parent. If this recurs, use that supported
parent lifecycle only for the role check, record its exact identity, and clean
up only probe-owned tasks. The first failure does not establish an unsupported
role, and successful loading does not establish its permissions.

### Hook input and output

The [hook reference](https://learn.chatgpt.com/docs/hooks) currently describes
`tool_input.command` for both shell and patch tools. Verify the actual shape
for each tool in each installed runtime before writing normalization. A wrapper
tested only with a hand-authored payload can agree with its own wrong field
assumption. Use an actual harmless edit to prove pre/post operation pairing,
finding delivery, completion continuation, and resolution. Retain only the
minimal sanitized fixture needed for the adapter check, never a transcript or
raw sensitive payload.

The 2026-09-07 probes on CLI 0.153.4 and the Desktop-bundled 0.153.4 executable
established these narrower facts; they do not prove live Desktop UI dispatch:

| Observation | Consequence for adaptation |
| --- | --- |
| A shell tool ran in an explicit working directory different from the session directory; its hook input contained the command and session `cwd`, but no actual tool workdir | Do not substitute session `cwd` for the directory-dependent destructive or commit guard inputs |
| A denied patch emitted a pre event without a failed post event; an allowed patch emitted the matching successful pair | Use the catalog's unmatched-snapshot expiry path; test successful edit attribution, completion blocking, repair, and release separately |
| The documented completion output offered blocking continuation or a UI message, with no documented non-blocking model context | Do not treat a UI message as Fallow's model advisory or as proof of the mainframe-code-quality unavailable-check channel |
| A probe override passed through `thread/start.config` did not activate its fixture; process-level configuration did | Confirm the exact probe registration and actual callback delivery before interpreting silence; recheck current configuration APIs instead of copying an old injection attempt |

The first observation is a demonstrated input gap for those runtimes; the
completion-channel limitation follows the current official contract. Recheck
each after a relevant runtime change. A missing failed post alone is not proof
that `mainframe-code-quality` cannot be adapted, and its supported expiry does not settle
the separate completion advisory requirement.

The maintained adapter therefore retains the supported core instead of dropping
the whole component. `PreToolUse` on `apply_patch` captures the explicit patch
paths, matching `PostToolUse` reports newly introduced findings, and `Stop`
revalidates and blocks only unresolved attributed findings. A true native
`stop_hook_active` bounds automatic repair continuation to one. The current
transport terminates a still-positive retry with a visible unresolved reason;
its state remains for revalidation on the next user turn. Completion-only
unavailable-check advice stays silent because forcing another model turn would
change its non-blocking contract. This partial binding remains explicit in the
installation report and does not make the full component supported.

The two shell guards whose full contracts need the Bash tool's actual working
directory also retain the strongest safe subset. Codex supplies the exact
command to `PreToolUse`, but its common `cwd` is the session directory and can
differ from the Bash tool's execution directory. The adapter therefore keeps
only decisions independent of that missing field:

- `mainframe-destructive-operations` blocks its narrow destructive Git forms,
  recursive deletion of `/` or the current user's home, and a relative
  recursive deletion after an in-command directory change;
- `mainframe-commit-secrets` blocks high-confidence secrets in literal commit
  metadata and absolute commit-message files.

Active-project-root deletion, ordinary relative deletion targets, staged or
worktree commit content, and relative commit-message files remain unsupported.
Using the session `cwd` for those decisions would create false blocks.
`PermissionRequest` is not an equivalent alternative because it fires only
when Codex already intends to ask for approval; `PostToolUse` cannot prevent a
side effect.

In the older mappings, `mainframe-fallow-quality` remains wholly unbound after
the earlier fallback audit. Its contract requires an exact attributed in-memory diff. The available
Codex events cannot provide that diff after the edit without persisting source
content or reconstructing it from a dirty worktree that may include unrelated
user changes. A `Stop` placement would also force another model turn for an
advisory. Those placements are misleading or noisier than their decision
value, so omission is intentional rather than inferred from a missing preferred
event. The current Desktop mapping above adds a bounded attributed per-edit
advisory without claiming completion parity.

Do not guess patch input from a shell-tool example, infer subagent delivery from
a primary-session event, or label a missing snapshot as a clean result. Use the
[hook guide](../components/hooks.md) for the shared lifecycle and cleanup rules.

Live Desktop checks on 2026-09-08, engine 0.153.4, confirmed activation in an
existing primary task immediately after the user granted trust, without an app
restart. `mainframe-secret-access` denied harmless fake `mainframe-secret get` and value-bearing
`mainframe-secret set` actions before execution; an allowed fake action ran. The
`mainframe-rg-short-replace` advisory reached the model while the command succeeded, and
explicit `--replace` remained silent. Disabling the hooks silenced the live
ripgrep advisory and both cached callbacks, including synthetic Stop input.
Re-enabling restored both native findings with unchanged registrations and
ownership receipt. These checks establish current-task activation and bounded
disable/enable behavior; fresh-task and subagent delivery, and live uninstall,
still require separate evidence.

The restored `mainframe-code-quality` binding was added after that live pass. Its detector
and transport lifecycle have deterministic fixture coverage, while current
Desktop discovery, trust, and behavior remain pending until a fresh-task check.

### Hook disable and removal

The [hook reference](https://learn.chatgpt.com/docs/hooks) documents `/hooks` in
CLI for disabling individual non-managed hooks. Verify the available control
and its effect on the actual Desktop or CLI runtime; deleting `hooks.json` is
not evidence that running callbacks unloaded.

During the 2026-09-07 Desktop reset, removing the registered adapter file after
its on-disk registration caused cached `PreToolUse` calls to block tools and
cached `Stop` calls to continue the task repeatedly. Python's missing-script
exit code was `2`, which Codex also uses for hook denial or continuation.
This is an observed failure, not a documented guarantee about reload timing.

Guard the launch boundary and distinguish process failure from an actual
finding. Verify a native neutral result on both pre-tool and completion events;
do not pass through raw interpreter exit codes or use a permission-allow result
to suppress failure. Follow the
[retirement sequence](../problems/rollback-and-recovery.md#retire-hooks-safely)
before removing files; retain the disabled entrypoint while reload is pending.

The maintained installer retains that entrypoint in the native command itself:
`/bin/sh` executes an inline disabled-marker and implementation-existence guard,
then suppresses raw interpreter failures. Removing owned implementation files
therefore leaves a callable neutral command. Isolated shell tests cover missing
implementation, exit `2`, disable, and uninstall with cached commands; they do
not prove live Desktop unloading. Older file-only launchers still require the
general retirement sequence.

## Useful probes

On 2026-09-08 the current Desktop task exposed `CODEX_THREAD_ID`; an exact
read-only lookup of that ID in `state_5.sqlite`, column `threads.cli_version`,
returned engine 0.153.4. The installer uses only this one metadata field for
Desktop version selection. It never reads a rollout, scans other task rows, or
uses the app release number as the engine version. Missing metadata requires
explicit current app evidence; it does not trigger CLI discovery.

These are adapter validation recipes, not an ordinary installation checklist.
Stay within the [requested surface](../verification.md#desktop-and-cli).

For CLI zero-model discovery, `skills/list` and `hooks/list` on the inspected 0.153.4
app-server both take **`cwds`**, an array. Its generated schema and a read-only
round trip on 2026-09-07 confirmed both returned the requested temporary scope.
Passing `cwd` to `hooks/list` does not establish that scope. The maintained
client checks the response scope, exact identities, native hook source, trust,
and enabled state. Catalog success alone does not prove body loading, child
permissions, event delivery, or Desktop reload.

- Identify the current surface's engine version without changing it. In Desktop,
  use app runtime metadata; do not invoke the CLI to obtain a substitute version.
- Use the native skills surface or listing, then invoke one harmless installed
  skill and confirm a referenced file loads.
- Start a fresh session to prove instruction changes.
- List or invoke one custom agent in an isolated scope and test its permission
  boundary.
- Trigger each hook with a harmless synthetic action on the requested surface;
  test both surfaces only when both were explicitly requested.

Do not report the desktop app as verified because the CLI parsed the same file.
Do not install deprecated prompt copies alongside a working current command
representation merely for compatibility.

## Private user skill destination

On 2026-09-08, the current Desktop task's newly created native child session
received an ordinary probe skill from `$CODEX_HOME/skills` in its supplied
catalog. It read the skill and its linked resource successfully without being
given the path or marker. This proves discovery and resource loading in that
native child; primary-session refresh and explicit-command UI selection remain
separate boundaries. No CLI process or standalone app-server was launched.

On 2026-09-11, a fresh primary Desktop task on the same engine exposed all 14
MAINFRAME private-root skills and all six then-current custom roles in its native catalog.
The current official skill page still lists `$HOME/.agents/skills`, not the
private Codex root, while documenting `allow_implicit_invocation: false` and
explicit `$skill` invocation. Keep the private destination grounded in observed
runtime behavior and revalidate it when the engine changes.

The maintained 0.153.4 mapping now places MAINFRAME skills and command-shaped
skills under `$CODEX_HOME/skills`, keeping Codex-specific invocation metadata out
of the shared `$HOME/.agents/skills` root that ZCode also reads. The current
public skill guide lists the shared user root; this private-root choice relies
on the observed runtime evidence above, not on a claim that the documentation
lists it. Recheck it when changing the supported runtime.

Receipt reconciliation migrates only unchanged installer-owned shared copies,
updates role method links, and preserves unowned or edited files. It never
moves bundled `.system` skills. A preserved foreign shared copy may still need
an explicit cross-product collision decision; do not delete it to hide a
remaining duplicate.

## Prerelease content updates

On 2026-09-15 the current Desktop task's `threads.cli_version` reported
`0.154.0-alpha.6.2`. Its active catalog exposed the existing 14 ordinary
MAINFRAME skills from the private root and six then-current custom roles. This is evidence
for the existing text-loading format, not new hook dispatch or permission proof.
The former stable-version-only parser incorrectly reported this metadata as
missing; the parser now preserves prerelease identity and rejects a conflicting
explicit version instead of falling back to a different engine.

The maintained installer permits only an existing same-source bounded update
invoked from Desktop on this exact version. On 2026-09-15 Desktop reported that
`additionalContextLimit` was ignored on the installer-owned `Stop` hook because
that event cannot emit additional context. The [native Hooks documentation](https://learn.chatgpt.com/docs/hooks) confirms
that unsupported event/field combination is ignored with a configuration warning;
`Stop` instead uses its blocking decision and reason output. The generator now
omits the field from `Stop` while retaining it on `PreToolUse` and `PostToolUse`.
The prerelease validator allows exactly that removal from the receipt-owned
registration.

Prior installation surface is not an authorization input: other native bindings
must remain byte-identical, and current runtime/surface changes reset native
verification independently. Its validator rejects new/removal/mode changes,
executable resources, other native registration or permission changes, skill identity
or invocation metadata changes, and role fields other than description and body.
The normal receipt, concurrent-write, and transaction checks still apply.
Fixture tests cover successful update/convergence with protected native files
unchanged, refusal of fresh installs and altered boundaries, and preservation
of unknown hook compatibility as pending. No CLI or app-server is launched.

Full 0.154.0-alpha.6.2 installation and native hook acceptance remain unverified.
Do not generalize this bounded-update support to another runtime or use it
to introduce bindings. The [procedure](../codex-installer.md) reports the mode and
retains a fresh-task handoff for updated text.

## Commit checkpoint advisory

`mainframe-commit-checkpoint` uses PostToolUse (apply_patch) to deliver bounded
model context after successful edits. It is independently disableable and never
registers checkpoint advice at Stop or forces continuation. Defaults, metadata
bounds, reset/deduplication, failure behavior and coverage are owned by the
[canonical checkpoint contract](../../../hooks/README.md#adapt-mainframe-commit-checkpoint).
The maintained installer includes its detector and post-edit binding; native
activation remains a separate observation after installation.

## Skill reminder and Desktop 0.159.0-alpha.12.1

On 2026-10-03 the current parent and native child task metadata and bundled
`codex-package.json` identified **0.159.0-alpha.12.1**. The installed executable's
embedded `post-tool-use.command.input` schema includes optional `agent_id` and
`agent_type`; an in-place, keys-only temporary probe observed root and child
`Bash` callbacks with string output and `tool_input.command` only. No actual
shell working directory is supplied. These findings validate the reminder's
native payload/output route; they do not establish discovery or behavior of all
other installed components. Disposable-home packaging checks cover delivery.

[Hooks](https://learn.chatgpt.com/docs/hooks) documents nonblocking
`PostToolUse.additionalContext`. Nearby public source
[`rust-v0.159.0-alpha.12` hook runtime](https://github.com/openai/codex/blob/rust-v0.159.0-alpha.12/codex-rs/core/src/hook_runtime.rs)
corroborates child attribution. The exact local schema/probe is stronger evidence
for the current build than assuming nearby source is identical.

The maintained reminder reads at most 256 KiB of the current native transcript
in memory to find explicit literal command/workdir hints. Prefer a matching
native call or parent ID. For random nested IDs without a parent, require
agreement among matching calls. An opaque outer call rules out this fallback.
Omitted workdir, dynamic arguments and conflicts leave the cwd unknown. No raw
source is retained. Installed readable skill paths are distinguished from native
catalog exposure, which is budgeted. See the
[canonical contract](../../../hooks/README.md#adapt-mainframe-skill-reminder).

The installer retires only the exact receipted experimental registration and
sets its configuration disabled in the same transaction. Original experiment
files/backups remain for recovery and harmless late callbacks. Changed or foreign
registrations are preserved for reconciliation. Normal enable/disable/remove
then follows the maintained hook lifecycle. New registration trust remains a
user action; do not claim active delivery from installer convergence alone.

Trusted live acceptance exposed raw stdout/stderr in Bash `tool_response`, with
no exit status (including failed commands). Advice therefore concerns a bounded
read attempt when success is unknown; known structured failures stay silent.
Raw output is never parsed as status or successful skill-read evidence.

Live acceptance on 2026-10-03 after native user trust: root and a native child
each received a project-method suggestion and a testing-method suggestion, then
a third read produced no further context. The child used an explicit-workdir
relative read for the testing suggestion and read/applied the suggested method
to distinguish synthetic test assertions from native delivery evidence. This
proves those two recipient sequences, not a universal rate of useful selection
or coverage of arbitrary shell syntax. Temporary callback probes were removed.


### Expanded reminder bindings

The same current Desktop binary embeds `subagent-start.command.input/output`:
`agent_id`, `agent_type`, and nonblocking `additionalContext` are available. The
[official event contract](https://learn.chatgpt.com/docs/hooks) directs this
context to the child before work. The adapter matches only its seven exact
MAINFRAME roles, retaining recipient isolation. Generic roles remain silent.

Explicit supported operations use `PreToolUse` Bash; bounded source/package
profiles use `PostToolUse` Bash. A pre-tool advisory is not a guard and does not
prove the model reconsidered its already-submitted command. Both share the same
three-suggestion budget and once-per-method state with role-start advice.
One allowed Bash request may combine several literal operations in a single
notice. Each suggestion counts separately. In the combined handler a shell
denial skips the reminder without spending its budget. Preserved split
handlers cannot observe sibling denials. Native context limits still apply.
Explicit attempts to read an available skill suppress redundant advice as
awareness evidence, without claiming successful reading or application.

Backup, rollout, possible deployment trigger and CI retry notes use the
same Bash callback and shared budget. Attributed Argo and Kubernetes
manifest reads use the existing read callback. Neither route adds a
registration or completion event. Check
the notes and their silent controls through the existing disposable-home
reminder tests before claiming delivery.

On 2026-11-12, an isolated app-server probe using the Desktop-bundled
`0.167.0-alpha.4.1` engine listed the Bash registration as enabled and
untrusted and discovered the Argo CD, infrastructure and testing skills.
The launcher returned bounded context for synthetic backup and rollout events
and silence for an ordinary read. This verifies catalog and callback behavior
in the fixture. Full installer support remains version-scoped.

Disposable-home tests exercise all three native output envelopes, packaging,
disablement, reconciliation and duplicate suppression. Native activation of new
registrations remains separate from these checks and may require user trust.
See the [routing matrix](../../../hooks/skill-reminder-routing.md) for supported
forms and deliberate silence; historical acceptance above covers the earlier
read-only bindings, not these new event sequences.

Expanded bindings were delivered on 2026-10-03; managed verification converged
with zero changes. Before user trust a bounded HTTP probe produced no new state
or model receipt. After trust, the root received `mainframe-curl-requests` on
PreToolUse, read the method and applied its request guidance; a second bounded
HTTP request produced no duplicate. Existing recipient state was not reset.

A fresh native `mainframe-test-auditor` received `mainframe-test-audit` context
before its first tool and applied that method. An absolute test-file read then
received `mainframe-testing` through PostToolUse; the identical repeated read
was silent. Earlier relative reads without explicit workdir remained silent,
as designed. Reading a supporting reference alone does not mark SKILL.md as
read. These sequences establish all three event routes and recipient-level
repeat suppression, not universal relevance or every command/profile variant.

## Explicit subagent selection

On the supported full Desktop mappings, a pinned MAINFRAME Release can
accelerate selection through the native CLI. The ordinary update preserves
existing Python command registrations. Use `--native-selection` with a
Desktop `plan` to inspect an intentional migration and with `apply` to
perform it. Recheck trust for the new command and verify the binding on the
selected Desktop. See the [release and recovery guide](../native-hook-releases.md).

On 2026-10-23, Desktop's live app-server reported **0.163.0-alpha.11**.
The current thread's creation metadata still reported 0.159.0-alpha.12.1;
that historical field is not authoritative after an app upgrade. A supplied
`--runtime-version` must come from the running app's engine evidence and takes
precedence over thread creation metadata. It does not bypass mapping validation.

`PreToolUse` can prevent native subagent creation. In this version,
MultiAgentV2's `collaboration.spawn_agent` is exposed to hooks as
**`collaborationspawn_agent`**, without a separator. The namespace wrapper plus
`flat_tool_name` explain the spelling: only plain and `multi_agent_v1` spawn
receive the canonical `spawn_agent` identity. A matcher containing only
`spawn_agent`, `Agent`, or `collaboration.spawn_agent` silently misses V2.
Keep recognition in both registration and the adapter consistent, and verify
callback receipt separately from a successful registration/trust listing.

Exact source: [namespace wrapper](https://github.com/openai/codex/blob/rust-v0.163.0-alpha.11/codex-rs/core/src/tools/multi_agent_tool.rs),
[hook dispatch](https://github.com/openai/codex/blob/rust-v0.163.0-alpha.11/codex-rs/core/src/tools/registry.rs),
[name flattening](https://github.com/openai/codex/blob/rust-v0.163.0-alpha.11/codex-rs/core/src/tools/mod.rs).

A trusted session-scoped candidate denied a missing-selection call before child
creation. An explicit `gpt-6-luna` / `low` call succeeded, and the child's actual
turn metadata confirmed those settings. Its hook payload used the flattened
V2 name. These are real Desktop observations, not CLI or fixture evidence.

After maintained delivery and fresh native trust, the temporary candidate was
disabled and its exact registration removed. The installed bridge then denied
the missing-selection probe and allowed an explicit child; actual child turn
metadata again confirmed `gpt-6-luna` / `low`. The maintained installer converged
with `scoped_update_matches: true` and `structure_matches: true`. Other hooks,
roles and the complete runtime mapping were not reaccepted by these probes.

The maintained binding matches the verified `collaborationspawn_agent` V2
surface only; V1 uses different fork controls and is not claimed covered.
It uses `permissionDecision: deny` only for a recognized
creation with missing explicit controls or an incompatible full-history fork.
V2 requires `fork_turns="none"` for overrides; send a self-contained brief.
The hook does not evaluate model quality or replace native availability checks.
A valid call is silent; there is no persistent event log. Role-specific native
configuration may still affect effective settings and remains native policy.

Delivery on this runtime is a bounded update of an existing same-source
installation: one new standard-library detector, the owned bridge, and one
additional PreToolUse group, plus ownership/state bookkeeping. Other payload,
permissions, existing hook groups and analyzer dependencies must remain unchanged.
Fresh installation and the complete runtime mapping remain separate work.
Older inspected runtimes and other adapters leave this new component pending
rather than claiming delivery or inventing unsupported behavior.
