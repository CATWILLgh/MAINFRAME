# Adapt hooks

Use this guide for every entry under `components.hooks`. The exact semantic
catalog, trigger contract, failure behavior, attribution model, dependencies,
and representative source cases live in [hooks/README.md](../../../hooks/README.md).
Read that catalog once before adapting the first hook, then revisit only the
active hook section.

## Reviewed Codex and ZCode events

This table covers Codex Desktop `0.177.1` and ZCode Desktop
`4.2.0.11320`. On Codex, skip target reads for explicitly remote operations.
Recorded reviews can evaluate decisions but never start edit tracking.
Evidence and activation details are version-specific.
[Codex](../native/codex.md) · [ZCode](../native/zcode-evidence.md#desktop-42011320-hook-transport)

| Canonical hook | Codex | ZCode |
| --- | --- | --- |
| `mainframe-secret-access` | `PreToolUse Bash` denial | `PreToolUse Bash` denial |
| `mainframe-rg-short-replace` | `PreToolUse Bash` advice | `PreToolUse Bash` advice |
| `mainframe-destructive-operations` | `PreToolUse Bash`. Relative checks require a verified local workdir override. | `SessionStart` captures the root. `PreToolUse Bash` checks the actual local cwd. |
| `mainframe-commit-secrets` | `PreToolUse Bash`. Staged inspection requires a verified local workdir override. | `PreToolUse Bash` inspects staged content in the actual local cwd. |
| `mainframe-todo-limits` | `PreToolUse apply_patch` | `PreToolUse Write\|Edit` |
| `mainframe-code-quality` | Pre/post `apply_patch`, then `Stop` or `SubagentStop` | Pre/post `Write\|Edit` with failure cleanup, then `Stop` |
| `mainframe-commit-checkpoint` | `PostToolUse apply_patch` | `PostToolUse Write\|Edit` |
| `mainframe-fallow-quality` | `PreToolUse apply_patch` checks new-file existence. `PostToolUse` emits advice for exact edits. | `PostToolUse Write\|Edit` with exact reconstruction |
| `mainframe-skill-reminder` | Pre/post `Bash`, `SubagentStart` for known roles and caller advice after spawn on 0.177.1 and 0.177.4 | 4.2.0.11320 retains primary caller advice after Agent or Task. Skill suggestions lack effective policy. |
| `mainframe-subagent-selection` | `PreToolUse collaborationspawn_agent` when both fields are exposed | Unsupported by the ordinary `Agent` tool's per-call input schema |
| `mainframe-dev-servers` (opt-in) | `SessionStart` resume or compact | Primary `SessionStart` resume or compact |

Fallow advice stays on the successful edit event because neither reviewed
product offers non-blocking model advice at `Stop`. ZCode ordinary subagents
also lack a runner for these callbacks.

Fresh reviewed Desktop mappings combine quality, Fallow, and checkpoint advice
into one successful-edit callback and one context message. Both combine the
Bash guards. Codex also includes eligible skill advice in that callback.
Keep distinct detectors and disable markers behind these private transports.
Isolate detector exceptions so an unavailable advisory cannot suppress a
recognized denial from another detector. Limit combined text to 1600 characters
and serialized output to 8 KiB, allocating space across active channels. A clean
event emits nothing. The post-edit callback has a 20-second native timeout.
Reuse a successful Git root lookup only inside that callback at the worktree
root with the same repository marker. Retry discovery for overrides, nested
paths or failures. Checkpoint still verifies its own Git identity and HEAD.
Existing Codex split layouts retain native group/handler positions and their
independent controls. ZCode split callbacks with native disable choices retain
that layout and those choices. Replacing Codex hook definitions requires native
trust review during delivery. Source tests alone establish neither trust nor
live receipt.

## Keep native integration thin

Prefer the canonical detector unchanged behind a small installed wrapper. Keep
native event names, payload extraction, output encoding, paths, timeout,
registration, and permissions in that installed wrapper or native settings.
Never add target event schemas to canonical Python sources. For every bound
native tool, resolve its actual input fields, success and failure shape, path
base, and event timing. Do not assume shell edits, patch tools, and dedicated
file editors carry interchangeable payloads.

Canonical behavior does not prescribe one native event name or phase for every
product. Choose the event, or the smallest combination of events, that best
preserves the hook's timing, recipient, evidence, and effect. If an ideal
preventive event cannot safely block while otherwise deferring to the product,
evaluate documented later bindings such as post-action remediation,
completion-time revalidation, or another lifecycle event. Preserve the
strongest useful behavior the product can guarantee and record any lost
prevention or attribution explicitly; do not describe a post-action advisory as
a preventive guard. Reassess the mapping against current native documentation
and runtime evidence instead of copying another adapter's event choices.

Each detector rule has one fixed effect:

- a `guard` runs before the protected effect and is silent or hard-blocking;
- an `advisory` is silent or returns bounded decision-useful context and never
  blocks.

Neither asks permission, grants permission, reads conversational authority, or
changes effect based on role, agent lineage, or topology. Native permission
prompts remain separate.

## Preserve failure behavior

A guard blocks only a positively recognized dangerous condition or a forbidden
command form explicitly defined by the catalog. Missing input,
timeouts, unavailable dependencies, parser limits, wrapper errors, and detector
exceptions must not hard-lock unrelated work. When a protection failure itself
is decision-relevant, use the catalog's distinct non-blocking advisory if the
target supports it; otherwise return no hook decision and record the native
limitation. Leave native permissions authoritative.

Keep clean paths silent. Deduplicate only the scope defined by the catalog.
Never emit secret values, successful-check notices, generic status, raw payloads,
or telemetry.

Cover launch failures as well as detector exceptions. The registered command
or a small retained launcher must handle an unavailable implementation before
importing or invoking it. Do not forward an interpreter's error exit code or
raw stderr as a guard finding or completion continuation. Encode only positively
recognized findings as native denials; use the target's neutral result for
operational failures. A try/except inside a file cannot protect its own absence.

Provide a verified disable path before activation. Prefer native disable
controls that take effect in existing sessions. If a product retains callbacks,
keep their entrypoint callable and make an explicitly disabled MAINFRAME hook
return the native neutral result without loading detectors, scanning, writing
state, injecting context, or requesting continuation. This disables only the
owned hook; it does not grant permission or override another hook. Keep this
small behavior in the adapter, without adding a separate supervisor or service.
Use the [recovery sequence](../problems/rollback-and-recovery.md#retire-hooks-safely)
for disable, replacement, rollback, and removal.

## Concurrency and state

Stateless detectors stay stateless. For `mainframe-code-quality`, preserve one private
temporary state file per adapter namespace, native execution scope, and
workspace with atomic updates and bounded retention. `mainframe-fallow-quality` may reuse
the same proven short-lived attribution mechanics but remains a separate
component and state.

Do not invent product, task, agent, or lineage identifiers. Use only stable
identifiers the native event actually supplies. If exact edit pairing,
attribution, advisory delivery, or completion continuation is unavailable,
record the affected canonical rule as `delivery: unsupported` with its precise
limitation in `reason` instead of scanning the dirty
worktree, guessing by time, or simulating enforcement with a prompt.

Distinguish missing successful-edit pairing from a missing failed-edit callback.
For `mainframe-code-quality`, the catalog permits an unmatched snapshot to expire without
creating a finding. Probe that path before declaring attribution unsupported.
Missing non-blocking completion advice is a separate output limitation; expiry
does not prove that advice can reach its required recipient.

Adapter-owned deduplication must be atomic for one native event, silent on its
redelivery, independent across events and scopes, and temporary. Check expiry
when the same key returns and when old entries follow a large live population;
repeatedly inspecting only one fixed directory prefix can starve cleanup.

## Runtime support

Ruff, Oxlint, Semgrep, yamllint, ShellCheck, actionlint, KubeLinter, Squawk,
Fallow, and Modern Web Guidance are hook runtime dependencies. The installer
prepares them before changing hook files or registration. It can reuse a stable
executable at the
[tested minimum version](../../../installer/runtime.py) or a newer stable
release that passes a bounded synthetic check through the hook's parser.
If no candidate is compatible, it provisions the tested official release
in shared MAINFRAME-owned user storage. Native archives are verified against
pinned SHA256s for Linux and macOS on x86-64 and ARM64.

For [Fallow 2.92.1](https://github.com/fallow-rs/fallow/releases/tag/v2.92.1),
the [runtime launcher](../../../installer/fallow_runtime.py) can use the bundled
CLI for audit and health. Verify the npm entry, runner and release CLI by SHA-256
during preparation and on each direct launch. Keep the original launcher for
version probes, explicit verification logging, changed or ambiguous packages
and unavailable system OpenSSL. Preserve launcher ownership on upgrades.
Only the verified launcher handles the detector's
[private HEAD snapshot and single-line shortcut](../../../hooks/README.md#adapt-mainframe-fallow-quality).
Both Desktop adapters use the shared launcher. It uses the system
`/bin/dash` when executable and otherwise `/bin/sh`. Other launchers receive
the usual `--gate new-only` and may still register Git worktrees. No extra
binary is installed.

For [Semgrep 1.164.0](https://github.com/semgrep/semgrep/blob/v1.164.0/cli/src/semgrep/console_scripts/entrypoint.py),
the [managed launcher](../../../installer/analyzer_launch.py) can dispatch
experimental OSS scans directly to the same virtual environment's core.
Verify the pip or uv entry script and Python dispatcher together by SHA-256.
Keep the standard CLI for unknown layouts, Python path overrides, legacy
or Pro commands, missing system Bash or OpenSSL, and version probes.

The native launchers use the shared runtime path. Plan reports missing support
without mutation. Apply and verify check the actual executable and report its
version. Preparation and verification check executable versions and required
modules; newer stable candidates also pass bounded compatibility samples.
Both Desktop installers ship [resource cost](../../../hooks/README.md#resource-cost-advice),
[object structure](../../../hooks/README.md#object-structure-advice) and
[database and lock rules](../../../hooks/README.md#database-and-lock-advice)
under `detectors/quality/` with the code-quality hook. They reuse Python and
managed Semgrep without project dependencies, SDKs or Rust acceleration.
Probe the shipped Semgrep parsers and preserve standalone Node security review.
Keep hook execution bounded with isolated scanner configuration and disabled
telemetry. Check a new tool release against the full hook suite before raising
the tested minimum or changing the provisioned release.
Compatibility probes keep child temporary files inside the parent's probe
directory, which is removed after a process-group timeout as well as success.

Modern Web Guidance uses the prepared CLI and requires Node.js 22 or later.
The same managed Node.js generation includes the Svelte compiler and requests
the optional `cssomnom` parser pinned to the version in the tested web scanner.
The hook checks the scanner build and parser before using the shorter CSS path. The ordinary
CLI still serves guide lookup and broad scans. Its maintained launcher also
provides an internal mode for the hook's embedded rules using local parser
modules. A legacy launcher or missing/incompatible compiler requires runtime
preparation before activating new hook files. Compatible newer releases must
pass the own-rule samples, including Svelte and multiple resource attribution.
During explicit preparation, an older MAINFRAME-owned Node.js generation can
gain the CSS parser through a staged replacement. If optional acquisition
fails, the installer reports it and retains the working full scanner.
Externally managed npm installations can supply `cssomnom@0.1.11` alongside
`modern-web-guidance`. Ordinary edits and read-only verification install nothing.
Prepare dependencies during delivery, before changing hook files or registrations.
Keep the official package's license and third-party notices intact; see
[provenance](../../../THIRD_PARTY_NOTICES.md).
Dependency preparation preserves active analyzers until a separate generation
is ready. After activation remove only superseded generations explicitly
recorded as installer allocations in the previous runtime receipt; reusing an
executable never grants ownership of its directory. Remove newly staged
generations on caught preparation failure. Reject ancestor symlinks before
package creation or cleanup. Preserve unregistered directories and legacy files
without allocation proof. Preparation gives child installers owned scratch paths;
npm also uses a disposable cache and log directory. OpenSpec replacement removes
only its previously receipted generation after activation, preserving active
references and pending recovery. Activation uses the existing rollback journal;
retain it until rollback and stage cleanup finish. Stop owned preparation
process groups before cleaning their temporary files. Commit exact pending
retirement receipts with new bindings and retry cleanup before returning ready;
keep those receipts until deletion succeeds, including while a generation remains
in use. A hard interruption before a stage is recorded can leave an unregistered
directory; preserve it
rather than sweeping directories by name. pip preparation constrains destination,
log and report paths while retaining index and CA configuration. Refuse edited
launchers and preserve concurrent changes before activation. Semgrep version
probes use temporary log/settings paths without the user's application token.

The Go, Dart, and Rust syntax checks use existing SDK executables. Rust also
discovers local rustup toolchains when `rustfmt` is absent from `PATH`. A
missing SDK produces one advisory per execution scope when a file of that
language is edited. For Go, JS/TS, Rust, PHP, Java and Kotlin spans, install the shared
[Desktop transport](../../../installer/function_metrics.py) beside the quality
detector. Only a [verified local build](../native-hook-releases.md#local-desktop-acceleration)
activates this optional pass. Keep SDK syntax evidence independent.

Product uninstall retains this shared runtime because another MAINFRAME adapter
may still use it.

The local runtime lifecycle checks are `python3 -B -m unittest discover -s tests
-p 'test_runtime*.py'`. They use disposable
homes to cover reuse, failed preparation, activation rollback/recovery and
preservation of foreign files. The full-apply cases in
[`test_codex_current`](../../../tests/test_codex_current.py) and
[`test_zcode_current`](../../../tests/test_zcode_current.py) require runtime
preparation before hook activation; a dependency failure leaves product payload
and registration unchanged.

## Verify

Run these native event and lifecycle checks during adapter development or
explicitly requested acceptance, not as an ordinary maintained-installation
tail.

Run canonical regressions first without installing tests globally. Then prove
native event delivery, payload filtering, clean silence, safe finding behavior,
operational failure behavior, context bounds, and the required advisory or
blocking effect. Use synthetic payloads and isolated temporary files or Git
repositories. Never test destructive behavior against a real root, home, or
project path.

The local regression routes are `python3 -B -m unittest discover -s hooks/tests`
for canonical behavior and `python3 -B -m unittest discover -s tests` for
adapters and lifecycle. Their cases cover duplicate callbacks, bounded scanner
waits, nonregular files, disabled legacy layouts, per-detector fault isolation,
Unicode wire budgets, and multi-channel consolidation. Native installed-build
contract tests remain separate from disposable source fixtures and can reject
an unreviewed application upgrade.

For prospective commits, the canonical [regressions](../../../hooks/tests/test_commit_secrets.py)
and the disposable [Codex](../../../tests/test_codex_current.py) and
[ZCode](../../../tests/test_zcode_hook.py) bridge tests cover incomplete
message input. An unreadable message file yields advice on the full binding.
After preparation, a separate commit call checks the resulting file and
selected content. For a subdirectory commit, compare two same-named files
and check the one selected by Git, including previously staged content when
the commit mode includes it. A binding without a verified shell directory
retains its metadata-only scope.

For edit-dependent hooks, perform a real harmless native edit, observe the
newly introduced finding, repair it, and prove the finding clears. For a
completion guard, also prove the blocked completion and subsequent release.
Exercise each materially different bound tool payload and failed-edit path; a
synthetic normalized dictionary does not prove native extraction or attribution.
For `mainframe-fallow-quality`, prove exact scope attribution and advisory delivery; do not
require a completion block for this advisory.

Verify primary and subagent delivery when both are supported execution paths.
Confirm the responsible agent receives actionable context once, unrelated scopes
remain silent, and the wrapper uses identities supplied by that runtime. Probe
concurrent scopes where the hook retains attribution state. Missing scope proof
leaves verification pending; proven missing native attribution makes delivery
unsupported.

A completion hook that can continue the model must have a finite native or
adapter-owned repetition bound. Use a documented re-entry or execution identity
to prevent the same finding from autonomously continuing one execution forever;
retain unresolved state for a later user turn or execution. Verify the first
positive continuation, the repeated-event stop, a later execution's recheck,
and release after repair. A missing implementation or detector failure remains
neutral at every repetition.

If both Desktop and CLI are explicitly requested and dispatch hooks differently,
verify each under the [surface rule](../verification.md#desktop-and-cli). A detector unit test
does not prove native registration. In an isolated native scope, retain the
previous callback command while disabling its hook and removing its detector
body. Prove repeated tool and completion callbacks remain neutral and produce
no injected feedback. Also probe a missing implementation and interpreter
failure while enabled, and confirm a real guard finding still blocks. Prove
reload drops the obsolete callback before removing its entrypoint. A simulated
dispatcher is useful source evidence but does not establish native unloading.
Keep missing lifecycle proof at `verification: pending`. Remove probe-owned temporary state and
registrations through the [recovery guide](../problems/rollback-and-recovery.md).
