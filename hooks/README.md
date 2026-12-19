# Canonical hooks

Hooks are deterministic event reactions that cannot be represented reliably by
instructions alone. This file owns their exact semantic catalog, trigger and
failure contracts, attribution, dependencies, and representative cases. The
cross-product installation method lives in the
[hook component guide](../docs/installation/components/hooks.md).

The files in this directory define product-agnostic behavior; globally installed
adapter copies supply native event names, payload and output encoding, paths,
timeouts, registration, and permissions.
The optional [Rust callback path](../docs/installation/native-hook-releases.md#local-desktop-acceleration)
uses the same event and detector contracts. Keep source checks and differential
fixtures current when changing an accelerated path.

Automatic project checks must work after supported adapter installation and
native activation, without additional consumer-project setup or agent invocation.
Select applicable checks from the native event, addressed files and unambiguous
existing metadata. Do not require project-specific configuration, custom test/CI
integration, database endpoints or new services. Prepare required tool dependencies
through the maintained installer, not in the consuming project or on each event.
Keep inapplicable checks silent. Where the available evidence cannot establish a
runtime guarantee, state the coverage limit rather than presenting a project
integration proposal as an automatic MAINFRAME capability. Skills may guide
project engineering; that method is distinct from an installed automatic check.

Install only hooks listed in `ADAPTATION.<product-id>.json`. Preserve their
trigger timing, filtering, blocking or advisory effect, failure behavior,
attribution, deduplication, and bounded context. Do not add telemetry or claim
equivalence when the product lacks a required event or enforcement mechanism.

Every rule has one fixed semantic class:

- A `guard` returns either silence or a hard block. Use it only before the
  protected side effect and only for an exact dangerous condition or hard
  invariant. It never requests permission, infers authority, or substitutes a
  warning for a required block.
- An `advisory` returns either silence or a bounded warning to the recipient
  responsible for the next action. Use it only for new, evidence-backed,
  actionable information. It never blocks, grants permission, or records
  generic status.

There is no hook-level `ask` result. Native product permission prompts remain
separate from MAINFRAME hooks. A rule must not change between blocking and
advisory behavior based on a guessed role, authority, conversation, or
execution topology. If two distinct conditions require different effects,
represent and verify them as distinct detector rules with fixed effects.

Both classes stay silent when there is no finding. Do not emit success notices,
repeat global instructions, or retain input as logs. Deduplicate repeated
advisories, omit secrets and unnecessary raw input, and bound each message to
the finding, its exact locus when available, and the decision-useful next
action. An advisory failure does not block the original action; report an
unavailable advisory check only when that fact can change the next decision.
A guard blocks only a positively recognized dangerous condition or explicitly
documented forbidden command form. Missing input,
timeouts, unavailable dependencies, parser limits, and detector exceptions are
not dangerous findings and must not create a hard lock. Represent a
decision-relevant protection failure as a distinct non-blocking advisory rule;
otherwise fail silently. Test both semantic findings and operational failures
during adaptation.

For grouped shell events, claim advice once per native operation. Recheck
every guard even on replay. Separate script arguments, literal input/output
redirects, comments and quoted data from executable commands. Honor simple
short circuits across line breaks. Check later commands independently.
Keep parsing bounded.

An explicitly disabled hook produces no finding, state, injected context, or
completion continuation. Its adapter must tolerate late callbacks and launch
failures under the [hook component guide](../docs/installation/components/hooks.md#preserve-failure-behavior);
removing a registered executable is not a disable mechanism.

| Hook | Class | Trigger and result | State |
| --- | --- | --- | --- |
| `mainframe-dev-servers` | `advisory` | When a primary chat recovers context, report recognized development processes with local listening ports in the observed Git worktree | Stateless, up to 224 bytes of model context. [Scope and delivery](../docs/installation/native-hook-releases.md#dev-server-advisory) |
| `mainframe-todo-limits` | `guard` | Before a supported addressed file edit, reject a changed idea-index row over 500 characters, a note over 5000 characters, malformed record structure/link, or missing rejection reason | Stateless; only addressed content and its index/link dependencies |
| `mainframe-destructive-operations` | `guard` | Before a shell action, hard-block a recognized catastrophic filesystem deletion or a narrow Git operation that bypasses recovery and safety mechanisms | Stateless |
| `mainframe-secret-access` | `guard` | Before a shell action, hard-block direct credential output or value-bearing registration through the `mainframe-secret` helper and point to its protected route | Stateless |
| `mainframe-rg-short-replace` | `advisory` | Before a shell action, warn when an actual ripgrep invocation uses short `-r`, which selects output replacement rather than recursion | Stateless; adapter deduplicates duplicate delivery of one native event |
| `mainframe-commit-secrets` | `guard` plus unavailable-check `advisory` | Before an agent-initiated `git commit`, block newly introduced high-confidence secret material; warn without blocking when the prospective commit cannot be inspected | Stateless |
| `mainframe-commit-checkpoint` | `advisory` | After a successful native edit, remind the responsible agent to checkpoint a coherent verified part when editing has accumulated | Expiring hashes, counters and timestamps only |
| `mainframe-code-quality` | Post-edit quality, security, and structure advisories plus an attributed-finding completion guard | After a successful edit, report new high-confidence residue, security findings or significant growth. Before completion, revalidate and block only attributed blocking findings. | One private temporary JSON file per adapter namespace, native execution scope, and workspace |
| `mainframe-fallow-quality` | `advisory` | At a continuation-capable completion event after exact-scope TS/JS edits, report newly introduced structural findings or a decision-relevant unavailable check without blocking | Canonical detector is stateless; adapter may retain only bounded short-lived attribution state |
| `mainframe-skill-reminder` | `advisory` | Group readable methods for a recognized operation, read or specialized role start without changing authority | Expiring recipient/workspace hashes and skill identities; bounded suggestion count |
| `mainframe-subagent-selection` | `guard` | Before native subagent creation with selectable model and reasoning effort, reject omitted or implicit choices | Stateless |

## Adapt `mainframe-todo-limits`

The command [todo](../commands/todo.md) owns the record format. Normalize a
supported native edit into `check_write(workspace, path, content)`,
`check_edit(workspace, path, old, new, replace_all=False)`, or
`check_patch(workspace, patch)`. A returned string is a preventive denial;
`None` is neutral. No raw record content is returned, written or retained.
If native Edit uses an empty old string to create or fill a blank file, pass
the verified native `blank_characters` set to `check_edit`.

Codex and ZCode can skip Git workspace discovery and loading the detector
when the resolved working directory and edit input rule out a `.docs` target.
The adapter checks in `test_todo_codex` and `test_todo_zcode` cover that cost
boundary and relative addresses from inside the notes directory.

Validate only the root `.docs/todo` index's changed entries (including a group
move) and changed `.docs/todos/<name>.md` notes. Inspect their direct link/index
dependencies as needed; never walk all notes. Count Python/Unicode characters,
including whitespace and newlines in the note. The summary excludes its list
prefix and final link. Meaning, factual completion and semantic duplicates
remain agent judgments. This check does not authorize execution of an idea.

Reject only positively reconstructed violations. Unresolved workspace, unsafe
path/symlink, unreadable or oversized input, ambiguous replacement or unsupported
patch syntax is unavailable evidence and stays neutral. Supported patch forms
are Add/Update/Delete with unambiguous context hunks; moves and shell writes are
outside this preventive binding. A complete supplied note over the limit is a
known violation even when it exceeds the bounded file-read size. A clean call
has no state or output. Native adapters preserve deliberate disables and use
their ordinary safe launcher lifecycle. Other products retain this hook pending
adaptation rather than claiming protection from command delivery alone.

## Adapt `mainframe-subagent-selection`

This stateless `guard` requires explicit model and reasoning-effort choices
before creating a subagent when the native interface supports both controls.
Missing, blank, non-string or implicit `inherit`/`default`/`auto` selections are
denied with a short instruction to choose according to complexity, importance,
error cost and budget. Valid explicit choices are silent. Native model catalogs
and validation own availability and supported combinations; the hook does not
judge whether a selected model is sufficiently capable.

The adapter must positively identify subagent creation and normalize its actual
argument fields. A recognized empty argument object is a violation; an absent
or unreadable event is unavailable evidence, not a violation. Keep unsupported
selection interfaces pending adaptation; do not block all delegation merely
because a product cannot expose these fields. Disable and uninstall must stay
silent, including late callbacks. No state, logs, network or external tools are
needed. Product-specific history-fork constraints belong to the adapter.

Codex Desktop 0.163.0-alpha.11 has a verified preventive binding. Other product
bindings await separately scoped validation; this is not proof they cannot
support the hook. See [Codex evidence](../docs/installation/native/codex.md#explicit-subagent-selection).

## Adapt `mainframe-destructive-operations`

Copy `mainframe-destructive-operations.py` unchanged when the product can call a Python
detector from its native hook. Keep any required payload/output wrapper in the
installed adapter, not in the canonical file. Pass the exact shell command,
tool working directory, active project root, and current user's home root to
`decision_reason`.

When a product exposes the exact command and a pre-action denial but does not
expose the shell tool's actual working directory, call
`context_free_decision_reason` as an explicit degraded binding. It preserves
only command-structural Git decisions, filesystem/home-root targets, and the
fixed directory-change plus relative-recursive-delete form. Keep the inventory
row unsupported for the missing project-root and ordinary-relative-target
guarantees; never pass a session or workspace cwd as if it were the tool cwd.

A returned reason must become a documented native hard denial for the action.
`None` means no decision: emit nothing and leave the product's native permission
layer authoritative. Never convert `None` into an allow decision. If the
product cannot intercept and deny a shell action before execution, mark the
component `unsupported`; an instruction, reminder, or after-action message is
not equivalent.

The filesystem check blocks recursive deletion of the filesystem root, current
user's home root, or active project root. It also blocks a relative recursive
deletion after an earlier directory-changing command when the effective target
cannot be determined without emulating the shell. That combination is a fixed
forbidden command form; it does not assert that an unknown target is a root.
Carry that directory
uncertainty into supported nested shells, but inspect the actual command and
target: nonrecursive deletion, quoted examples, and absolute narrower targets
do not become catastrophic merely because a prior command changed directory.

The Git check is a hallucination circuit breaker, not an authorization system.
It blocks force or mirror push, verification and low-level delivery bypasses,
hard reset, non-dry-run clean, deletion of reflog or unreachable-object recovery
data, immediate garbage-collection pruning, mass history rewriting, forced
branch or worktree deletion, clearing every stash, and direct low-level ref
mutation. Ordinary commits, pushes, merges, rebases, branch and tag work,
configuration, remote management, narrower cleanup, and all unclassified Git
operations remain governed by the global instruction and native permissions.
An intentionally required blocked operation is performed manually outside the
agent or enabled through a deliberate installed-policy change.

Keep the successful path silent. Do not create state, logs, history, telemetry,
permission prompts, transcript inspection, or inferred approval. Missing
required payload fields and detector exceptions are non-blocking unavailable
protection, not reasons to deny the action. Emit a bounded advisory only when
the failure can change the next decision. An intentionally unrecognized shell
expression remains under the native permission boundary and must not be
reported as checked.

## Adapt `mainframe-secret-access`

Call `decision_reason` immediately before a shell action with the exact command.
A returned reason must become a documented native hard denial. `None` emits
nothing and leaves the product's native permission layer authoritative. A
missing or malformed command and detector failure are unavailable protection,
not reasons to deny the action.

The detector blocks only two direct helper mistakes: standalone `mainframe-secret get
NAME`, which would print the value into agent context, and `mainframe-secret set NAME
VALUE`, which would place the value in command arguments. It allows `mainframe-secret set
NAME --clipboard`, the protected `--prompt` fallback, `mainframe-secret copy NAME`,
`mainframe-secret run NAME -- COMMAND`, and a nested `mainframe-secret get` used only inside its
consumer invocation. Its denial never quotes the credential name or value.
For a direct `set`, a following unquoted shell control operator ends that
invocation; the next command is not a positional credential value. Quoted or
escaped operator literals remain arguments, and an actual extra value still
causes a denial. Ignore trailing literal redirects for `set`. For `get`,
comments, stdin and stderr redirects leave direct stdout exposure intact.
Piping or redirecting stdout to a consumer is outside this standalone check.

Keep the detector stateless and silent on allowed actions. It is deliberately
not a shell parser, authorization mechanism, or credential sandbox. Protect
direct reads and searches of the installed store through the product's native
filesystem permissions when available, and report the exact enforcement gap
when no such boundary exists. If the product cannot deny a recognized command
before execution, mark this hook `unsupported` instead of replacing it with a
warning.

## Adapt `mainframe-rg-short-replace`

During native verification, inspect the resolved ripgrep help and confirm that
short `-r` takes replacement text and recursion is the default. Record
`unsupported` for demonstrably different semantics. Leave behavioral
verification pending when the native executable or semantics are unknown.
Registration establishes the advisory binding.

Call `advisory_message` immediately before a shell action with the exact
command. A returned message is non-blocking context for the recipient
responsible for the next command; `None` emits nothing. Malformed input and
detector failure stay silent and never block the shell action.

Preserve the detector's parsing of executable position, shell segments, quoted
values, options that consume values, `--`, supported wrappers, and bounded
nested shell commands. Warn for short `-r` even when replacement may be
intentional, because the message points intentional use to explicit
`--replace=...`; do not warn for that long form, option values, quoted examples,
or other executables.

Keep the advisory fixed and bounded rather than echoing the raw command. The
canonical detector creates no state. Suppress only duplicate delivery of the
same native event identity in the adapter; do not suppress a later, separately
executed mistaken command merely because an earlier event warned about it.

## Adapt `mainframe-commit-secrets`

Call `check_command` immediately before a shell action with the exact command
and native working directory. A non-empty `block_reason` is a hard denial. A
non-empty `advisory` is non-blocking context for the recipient responsible for
the next action. An empty result emits nothing. Never turn an advisory or a
detector exception into a denial.

When the same pre-action event omits the shell tool's actual working directory,
`check_context_free_metadata` is the safe degraded binding. It inspects literal
commit metadata and absolute commit-message files only. It deliberately emits
no unavailable advisory and does not claim staged, worktree, or relative-file
coverage. Keep the full inventory row unsupported and name those missing
guarantees.

The detector activates only for an agent-initiated `git commit`. It examines
new high-confidence credential shapes in the effective index, supported
auto-staged or path-selected worktree content, literal commit metadata, and
binary blobs. It compares prospective content with the base tree so removed
values, pre-existing values, and unchanged renames do not create a finding.
Partial staging remains isolated from unrelated dirty worktree content.
Interpret selected paths in the commit's working directory and report findings
using repository-relative names, including when invoked from a subdirectory.
With `--include`, selected working files replace their staged copies even when
their content matches HEAD. Other staged paths retain their index content.
Preserve option-value boundaries: `-mupdate` supplies a message, `-Fmessage.txt`
supplies a metadata file, and `-amupdate` additionally selects auto-staging.
When `-F` or `--file` is repeated, inspect the final message source.
Letters inside an attached value must never change the prospective commit scope.
When the message comes from standard input, continue inspecting independently
available paths and metadata. Emit unavailable-message context when the command
contains no confirmed finding. If a literal message file cannot be read, advise
preparing the file and any required staging before a separate commit call. The full
binding can then inspect the prepared inputs.

The detector does not scan repository history, unrelated files, credential
stores, commands outside the receiving agent, or generic password and entropy
patterns. An encrypted staged blob passes naturally; the mere presence of SOPS
or git-crypt configuration never disables checks for other repository content.
When a worktree filter makes the exact prospective blob unavailable without
executing project code, emit the unavailable-check advisory instead of scanning
plaintext that Git may transform.

Keep the detector stateless and read-only. Never print a matched value. Bound a
denial to finding class, sanitized repository-relative path or metadata locus,
and line when available. The adapter must allow the original action when Git is
unavailable, a timeout occurs, input is malformed, or a supported boundary
cannot be established; deliver the canonical advisory when the product has a
documented non-blocking context channel.

Run `python3 -B -m unittest discover -s hooks/tests -p test_commit_secrets.py`
to check prospective findings against disposable Git repositories, including
partial staging, nested pathspecs and repeated message options.

## Adapt `mainframe-code-quality`

Treat `mainframe-code-quality.py` as one component with these fixed effects:

- a pre-edit suggestion to check an existing module with the same import stem
  when creating a file, without reading that module or scanning the project
- a post-edit advisory for newly introduced high-confidence quality residue;
- a post-edit advisory for newly introduced high-confidence Ruff or Oxlint
  security findings;
- a post-edit advisory for newly introduced blocking calls in Python async code;
- a post-edit advisory for newly introduced swallowed exceptions, unsafe control
  flow in `finally`, and async Promise executors;
- a post-edit advisory for newly introduced assertions that can pass without
  testing their intended behavior, and Python background tasks without a
  retained reference;
- a post-edit advisory for new syntax errors or duplicate configuration keys
  in the supported formats, starting with file creation;
- a post-edit advisory for new composition-unsafe Enter actions, premature form
  error styling, and missing integrity/CORS on supported external resources;
- a post-edit advisory for newly introduced errors in shell scripts, GitHub
  Actions workflows, Kubernetes workloads, or recognized PostgreSQL migrations;
- a post-edit advisory for discarded database resources, per-item and
  adjacent repeat reads, and waits inside transactions or locks;
- context-dependent Semgrep review advice that never blocks completion;
- a `new-growth-pressure` structure advisory on first crossing or substantial
  further growth of a file or supported function;
- a completion guard for attributed blocking findings that remain after a
  fresh scan.

Operational failure is a separate bounded advisory, emitted once per execution
scope for each unavailable check. It never blocks. Do not turn the completion
guard into a warning, infer completion from a transcript, or claim parity when
the product cannot prevent completion. Record the guard as unsupported for that
product while preserving separately supported advisories only when their native
delivery can be proven.

The inventory intentionally keeps one row for this canonical component. If the
advisory is proven but the guard is unavailable, leave that row `unsupported`
and add one concise note such as `new-residue advisory installed;
unresolved-residue guard unavailable: <documented reason>`. Do not mark the
component `installed`, add sub-status machinery, or hide the useful advisory.

Use the smallest native identities the product actually provides. Pass a stable
adapter-owned namespace, the native session or conversation identifier as
`scope_id`, the normalized current workspace root, and the native tool-call or
step identifier as `operation_id`. The namespace is an installation constant,
not a field the product must supply. Do not require a universal task or agent
identifier. Aggregate subagent edits only when the product demonstrably shares
the same scope identifier or exposes reliable lineage; otherwise record that
limitation instead of scanning unrelated sessions or the whole machine.

Immediately before a file-edit tool, resolve only its explicit code paths inside
the current workspace and call `capture_before`. Immediately after the same
successful operation, call `record_after` with the same identifiers; pass
`succeeded=False` when a native failed-edit callback is available so its snapshot
is consumed without creating a finding. When the product emits no failed-edit
callback, retain the unmatched snapshot until its bounded expiry. Never invent
success or failure, consume it for another operation, or discard it at completion.
Prove that a later successful edit is still attributed independently and that
the unmatched snapshot alone cannot block completion. Deliver a returned
advisory once to the recipient responsible for the edit. Do not call the component for unrelated tools,
unsupported extensions, paths outside the current workspace, or changes not
made through the bound native event.

Preserve the first snapshot. Skip repeated pre-edit scans when a pending or
completed operation is already visible. Never change permissions on a shared
or linked state directory. Claim each operation before scanning its post
event and publish the result once. Interrupted scans can retry. Completion
must leave in-flight snapshots for the matching event or expiry. Check
the current file against the captured revision and native edit evidence
before assigning findings. Missing evidence or overlapping edits that
prevent attribution permit only non-blocking advice. Carry a blocking finding
across edits only while each verified starting revision matches the last
attributed result. A matching fingerprint alone cannot restore ownership.
Older records without a revision cannot block completion.
If a matching finding already existed, report the increase and file without
guessing which identical occurrence was added.

From a documented continuation-capable completion event, call
`check_completion`. Map a returned `block_reason` to native continuation of that
same execution scope and feed the bounded reason back to the responsible agent.
An empty result permits completion silently. A returned `advisory` means the
check was operationally unavailable; it never blocks and must be delivered only
through a documented non-blocking channel. Bound automatic repair to one
continuation per completion attempt. On an already-active Stop callback,
preserve unresolved findings without requesting another continuation. Use a
non-blocking unresolved message only where the native event supports it. A later
ordinary completion attempt revalidates the current files before blocking.

The detector owns one private state file below the system temporary directory
for each adapter namespace, scope, and workspace. It stores only hashes,
counts, paths, line metrics, hashed function identities, notice keys, and
short-lived operation metadata, never source text, function names, transcripts,
prompts, or telemetry. Preserve its atomic replacement,
bounded lock recovery, one-hour pending-operation expiry, at most 512 recent
completed-operation receipts plus the current receipt, seven-day
abandoned-state expiry, workspace confinement, source-size bounds, successful
cleanup, and revalidation before blocking. Scanners run outside the state lock;
unique temporary scanner directories are removed after each call. Do not
replace this with a repository-wide scan or persist it in the receiving project.
Expiry must also apply when the abandoned scope itself resumes; cleanup by
another scope is not a prerequisite.

Share a five-second external-scanner budget across the addressed files in each
capture, post-edit check, or completion check. Exhaustion produces deduplicated
unavailable-check advice. Bound regular-file reads before scanning and reject
nonregular inputs without waiting for a writer. Bound each finding row to 240
characters, preserving its path prefix and diagnostic suffix. Compact combined
quality advice to 480 characters, reserving evidence for each subsection before
omitting extra rows and explanatory footers. Keep decision boundaries in the
retained headings: review advice is non-blocking, size alone does not require
a split, and unavailable protection requires direct verification. The mixed
advice lifecycle regression in `hooks/tests/test_code_quality.py` checks these
boundaries, redelivery silence, completion blocking, and release after repair.
Native adapters own the combined event-message and serialized-output limits.
Blocking-finding text reserves repair, verification, and no-suppression
instructions before rows within 1600 characters; adapters bound the final
output with any availability notice. The native
context regression in `tests/test_hook_context.py` exercises six long-path
findings through both maintained encoders, including Unicode wire limits.

Preserve high-signal findings for leading or punctuated TODO/FIXME/HACK/XXX
markers, diagnostic suppressions, skipped or focused tests, explicit debugger
residue, and temporary process comments. Treat ordinary domain prose and `/todo`
command references as prose. Ordinary comments, docstrings, `print`,
`console.log`, and structured logs need a specific finding. Keep comment
extraction string-aware and conservative. Unsupported syntax or an unreadable
boundary makes inspection unavailable and provides no finding.

For a missing source path, check up to 32 adjacent entrypoints per operation.
Match JS/TS counterparts by extension family, file versus directory index,
Python packages and Rust module layouts. Skip links, expired budgets and
ambiguous paths. Report the first candidate for import and reuse review.
Other names and behavior still require a targeted search of callers and tests.

Keep `new-growth-pressure` on the same successful edit and snapshot pair.
It never blocks or runs at completion. Count physical lines, including blanks
and comments. New files and functions start at zero. Compare only unambiguous
named functions and methods with usable measurements on both sides.
A confirmed missing file supplies an empty baseline. Preserve exact measurements
of existing inputs. Skip the native growth parser for results shorter than
the function threshold.

| Scope | First review | Further review |
| --- | --- | --- |
| `CODE_EXTENSIONS` except SQL, plus `.phtml` and `.css` | Cross from ≤400 to >400 lines | +200 below 1200, +100 from 1200, +50 from 2000, +25 from 3000 |
| Python via AST | Cross from ≤60 to >60 lines | 40 more lines |
| Go, JS/JSX, TS/TSX, Rust, PHP, Java, Kotlin, Shell and CSS rules with [local native hooks](../docs/installation/native-hook-releases.md#local-desktop-acceleration) | Cross from ≤100 to >100 lines | 40 more lines |

For Go, count from `func` through the closing brace. Match methods by
[receiver base type](https://go.dev/ref/spec#Method_declarations) and name,
independent of parameter names, pointer syntax and type arguments. Skip
anonymous functions, blank names, declarations without bodies, ambiguous
names such as repeated `init`, partial parses and reported syntax errors.
This measures structure without resolving types or building the package.

For Rust (`.rs`), count from visibility or the first function qualifier
through the closing brace, excluding outer attributes. Include `async fn`,
nested items and default trait bodies. Qualify by lexical scope and distinguish
`Store::load` from `<Store as Cache>::load`. Keep concrete type names, masking
impl parameters, lifetimes, literal values and macro inputs. Skip duplicate
keys (including some specializations and `cfg` alternatives), declarations
without bodies and closures. Never expand macros, resolve types or select
features. A failed parse leaves file review intact.

For PHP (`.php`, `.phtml`), count from the first modifier or `function`
through the closing brace, including inline HTML but excluding attributes.
Qualify functions by namespace even inside a method. Include the declaring
class, trait or enum for methods. Match ASCII letters case-insensitively
and preserve display spelling. Skip closures, anonymous-class methods,
bodyless signatures, ambiguous names and files with `__halt_compiler()`.
The parser recognizes short `<?` tags for legacy templates regardless of
server configuration. XML prologs can prevent a reliable parse. Keep file
advice on parse failure. Review `.phtml` for growth only, using remaining
path slots after existing checks.

For Java (`.java`) and Kotlin (`.kt`, `.kts`), count from the first modifier
or declaration token after leading annotations through the body. Include
Java record constructors, Kotlin secondary constructors with bodies, local
functions, `suspend` and expression bodies. Distinguish overloads by lexical
owner, parameter types, type parameter bounds and Kotlin extension receiver.
Ignore parameter names and defaults. Skip anonymous classes and objects,
lambdas, free-form test labels and bodyless declarations. Names are syntactic.
Imports and type aliases are unresolved, so changing type spelling can reset
growth history. No project code runs.

For JS/JSX (`.js`, `.jsx`, `.mjs`, `.cjs`) and TypeScript (`.ts`, `.mts`,
`.cts`, `.tsx`), count the callable from its syntax start through its body,
including expression-bodied arrows. Use the lexical owner and binding name
for declarations, variables, class members and object properties. Ignore
bodyless overloads, dynamic keys and unbound callbacks. Use `default` for
anonymous default exports. Follow the first argument of `memo`, `forwardRef`
and `useCallback`, including nested calls and the `React.` prefix. These are
spelling conventions, without import resolution. Aliases may be missed and
same-named helpers may match. Do not infer framework identity.
Keep [Fallow](#adapt-mainframe-fallow-quality) complexity and clone advice
independent. A simple, long function can warrant a size review alone.

For standalone CSS, count each style rule including its nested blocks.
Match a hash of the selector and enclosing headers. Different media queries
and layers stay separate. Header edits can restart tracking. Skip repeated
keys. Show lines only and check scope, cascade and specificity before reuse.
For `.sh` and `.bash`, measure named functions through the end of their body.
Skip heredoc text and unsupported interpreters. Preserve quoting, status
and traps. ShellCheck and modern web checks keep their separate roles.

For the first file reported for growth, compare matching bodies at the
suggested lines. [Native review](../docs/installation/native-hook-releases.md#local-desktop-acceleration)
supports Go, JS/TS, Rust, PHP, Java and Kotlin. Go and JS/TS can also
suggest separate reference groups. Python compares distinct module functions
or methods of one plain class on bounded production files. Reuse the growth
parse for single-file edits. Only line numbers survive that comparison. These matches may
predate the edit. Check callers, shared state and dynamic references before
extracting anything. A missing pair cannot establish uniqueness or cohesion.

For already large code, measure net growth from the first observed size or
the last reported size. Pick the step from that baseline, subtract reductions
and restart from a new low.
Report a large jump once within the existing row and message bounds.
Advise tracing callers, reusing an existing owner and separating independent
responsibilities. Line counts alone cannot justify splitting cohesive code.
For test paths, group cases by behavior and preserve visible assertions and
isolated fixtures. Path conventions are hints. SQL, configuration and
standalone markup retain their own checks.

These are local review defaults. [ESLint](https://eslint.org/docs/latest/rules/max-lines)
and [Checkstyle](https://checkstyle.org/checks/sizes/filelength.html) use different
file limits. Consider complexity and nesting alongside length, as in the
[Linux function guidance](https://docs.kernel.org/process/coding-style.html#functions).

Carry unreported growth only across matching content revisions in the same
adapter, workspace and execution scope. Keep at most 64 recent paths and 32
baselines per path as hashes, counts and timestamps. Restart after an hour of
inactivity, missing continuity or eviction. Intervening writes inside one
snapshot pair cannot be distinguished. The numbers describe observed file
changes, not individual authorship.

For Python files, run Ruff in isolated, no-cache, ignore-noqa mode. Keep security
rules `S102`, `S307`, `S506`, `S602`, `S605`, `S501`, and `S324`. Discard Ruff's
explicitly safe shell-call variants. The same before/after invocation also checks
`ASYNC210`, `ASYNC212`, `ASYNC221`, `ASYNC230`, and `ASYNC251` for blocking
calls, and `S110` and `B012` for suppressed exceptions.
Also select `F631` for truthy tuple assertions, `PT012` for multi-statement
`pytest.raises` blocks, and `RUF006` for discarded `asyncio` task references.

For JavaScript and TypeScript, run Oxlint with nested configuration and ignores
disabled. Apply the TypeScript checks to `.ts`, `.tsx`, `.mts`, and `.cts`.
Select `no-eval`, `no-new-func`, `no-script-url`, and `no-implied-eval`
for security and `no-unsafe-finally` and `no-async-promise-executor` for review.
Supply the canonical read-only `setTimeout`, `setInterval`, and `window` globals
so `no-implied-eval` works without consuming project lint settings.

Within one edit pass, [batch](quality/scan_batch.py) up to eight snapshots
and 64 KiB of source per invocation. Keep Oxlint test and regular rules
separate. Match the reported file count and exact generated filenames.
Group native function metrics by independently verified dialect. Recheck
each snapshot before reuse. Retry ambiguous output individually within
the original deadline.

Concurrent edits in one private adapter profile and workspace may
[share a scanner launch](quality/scan_peers.py). Stop collecting at eight
distinct targets or 16 callers, whichever comes first. Scan exact duplicates
once and return the validated result to each caller. Single-file inputs
are limited to 8 KiB each. Match pre/post phase, launcher,
runtime search paths, suffix and full ordered rule configuration. Keep
Oxlint test rules separate. For existing two-to-eight-file JS/TS patches,
share an Oxlint batch only when its ordered generated names and all
contents match. Keep Fallow audits and completion checks independent.

Use temporary owner-only FIFOs. Wait 28 ms for peers, release the election
lock before scanning and cap shared work at two seconds, reserving 2.85
seconds for individual checks and security recovery. Late leaders leave
unclaimed requests for peers. During the reserve, followers can consume
an already buffered reply without waiting. Recompute the Oxlint batch
timeout after a missed exchange to preserve 0.8 seconds for individual
fallback. Reject missing or foreign targets, partial replies and changed
launchers. Require the exact
[Semgrep target manifest](quality/semgrep_batch.py). On failure or limited
capacity use normal scanning within the original deadline. Each caller
interprets its own diagnostics, verifies revisions and owns its receipts,
notices and completion decisions. Never persist inputs or results for reuse.

In `*.test.*`, `*.spec.*`, and `__tests__/` sources, use Oxlint's
`vitest/valid-expect` rule for the async assertion syntax shared by Jest
and Vitest. Report only unawaited assertions whose result is clearly
discarded. The pinned analyzer also flags some valid code, such as an
assertion that is saved and awaited later.

Report Python and JavaScript/TypeScript parser diagnostics from the existing
Ruff and Oxlint invocations. A failed parse cannot confirm that an existing
security finding was removed. Keep its attribution until a successful scan
can revalidate it.

Both scanners include the review rules on the first supported edit, including
new files, without project configuration. Report only newly introduced
findings. Completion revalidation keeps the security rules and leaves the
correctness rules advisory.

Keep Semgrep advice for dynamic child-process commands and disabled TLS
verification on JavaScript and TypeScript candidates.

### Database and lock advice

Compare only completed channels on the same edited path. Group new locations
by file and message. Report a potential cost or ownership issue. Verify the
actual path before changing release, batching or transaction boundaries.

| Owner | Direct evidence in the edited snapshot |
| --- | --- |
| [Python](quality/python_database.py) | SQLite, Psycopg and asyncpg connections, pool checkouts and bound lookups. HTTP or sleep in explicit Psycopg/asyncpg transaction or threading/asyncio lock contexts. |
| [JavaScript and TypeScript](quality/node_database.py) | Visible pg pool/client or Prisma construction. Lost pg checkouts, serial for-of or repeated awaited lookups, fetch or promise timers in explicit transactions. |
| [Rust](quality/rust_database.py) | Ignored SQLx begin or commit results, bound fetches and direct waits in SQLx transactions or with Tokio guards. Automatic rollback alone implies no leak. |
| [Java, Kotlin and PHP](quality/statement_database.py) | Dropped JDBC connections or PDO prepares, prepared point reads, selected synchronous calls after a JDBC write with autocommit disabled or a PDO transaction start. |
| [Go](quality/go_database.py) | See the resource, read and wait patterns below. |

[SQL access advice](quality/sql_access.py) checks direct literal single-table
reads on known clients. Review ordered pages skipping 10,000 or more rows
and `ORDER BY random() LIMIT n`. This threshold selects reviews, not a query
budget. Skip dynamic SQL, joins and wrappers. For Node, require plain
single or double quotes. Verify
[actual plans and result semantics](../skills/mainframe-testing/references/performance.md#prove-index-usefulness-and-cost).
No database access or separate analyzer pass is required.

Python shares one successful parse per single-file edit across docstrings,
growth and eligible deferred checks. Revalidate the source revision first.
Release trees between files and edits. Python database analysis covers up to 128,000 characters and
fewer than 8,000 newlines. Other stacks share eight native Semgrep slots per private
adapter state directory. Use up to two seconds per native invocation
inside the five-second edit budget. Defer DB work until
core checks finish and verify the source revision. For simultaneous JS/TS
security and advisory candidates, combine at the earlier security check.
Combined and standalone security scans use the same slots. Stop waiting
for an individual slot with 0.8 seconds left when security applies.
This limits waiting only. A late scan can exhaust the budget. A shared
Semgrep attempt already excludes the last 2.85 seconds of the edit, so
stop waiting 250 ms before its own cutoff.
If the native scan fails, try the standard security parser once within the
remaining budget. Run each Semgrep CLI in a private process group. On
timeout or interruption, signal the group while the launcher is unreaped so a
[separate core](https://github.com/semgrep/semgrep/blob/v1.164.0/cli/src/semgrep/core_runner.py#L431-L486)
in that group cannot keep scanning. If the launcher was already reaped,
skip the signal to avoid a reused group ID. Discard timed-out output.
Never retry a failed combined scan as two separate native scans.
Unrecognized clients, dynamic SQL, wrappers and indirect handoffs need review.

Reuse the Go slot names across upgrades. Only scanner launchers occupy
slots. Shared single-file Oxlint launches use the same ten slots as
independent JS/TS post-edit launches per adapter state directory.
Independent launches wait until three seconds remain in the original
five-second budget, then proceed even without a slot. Keep the
Semgrep limit independent. For a single-file security candidate, overlap
Oxlint with Semgrep under the same deadline, then merge in Oxlint-first
order. Fall back to serial execution if thread creation fails. Both pools
use short-lived directory locks outside the state writer. Check all slots
on entry and in the last 25 ms, rotating through pairs in between.
A dead owner releases capacity. Scan expiry
reports unavailable coverage once per scope.

| Go API | Review explicit discards of |
| --- | --- |
| [database/sql](https://pkg.go.dev/database/sql) | Connections, prepared statements, transactions, rows and unscanned single rows, including context variants |
| [pgx v5](https://pkg.go.dev/github.com/jackc/pgx/v5) and [pgxpool](https://pkg.go.dev/github.com/jackc/pgx/v5/pgxpool) | Pool acquisitions, transactions, rows, unscanned single rows and batch results |

Match blank resource assignments and narrow assign-discard-return sequences.
Suppress the latter when a prior binding, defer or callback makes cleanup
uncertain. Skip ambiguous import names, dot imports and unknown types. Bare calls,
constructor inference, transfers across files and cleanup on arbitrary paths
are outside this check. A finding cannot establish pool saturation or query cost.

The Go rules also flag potential N+1 reads when a
range element, field, indexed value or scanned row key feeds a typed lookup.
Check adjacent `QueryRow` / `QueryRowContext` scans for the same simple key
and literal lookup outside loops. Require a narrow SELECT with parameterized
equality predicates. Skip dynamic SQL, locks, pagination, prepared statements
without visible SQL and unknown receivers. Neither equal inputs at runtime
nor safe caching follows from syntax.
Verify query count and freshness with the [database cost method](../skills/mainframe-testing/references/performance.md#diagnose-database-cost-and-blocking).

In the same scan, flag synchronous [HTTP](https://pkg.go.dev/net/http) calls
and direct `time.Sleep` or `<-time.After` waits with [explicit durations](https://pkg.go.dev/time)
of at least a second. Exclude timer creation and `select` timeouts. Require
the same block after a checked `Begin` or `BeginTx`, or a typed
[`Mutex` or `RWMutex`](https://pkg.go.dev/sync) acquisition. Report the wait,
including when cleanup is deferred. Skip visible releases, simple handoffs,
deferred calls and goroutines. Wrappers, inferred durations and arbitrary
control flow need review. Measure [hold time and progress](../skills/mainframe-testing/references/transactions.md#bound-contention-and-prove-progress)
before changing boundaries. An open transaction alone proves neither row
locking nor excessive latency.

Semgrep runs the selected embedded rules locally with one job, bounded file
and memory limits, disposable settings, version checks disabled, and metrics
off. Findings are review advice and stay outside completion revalidation.

### Object structure advice

Review an object when at least eight substantial methods include two groups
of three or more linked by explicit member use within each group. Short
helpers and method calls can connect them. Inspect callers, shared state and
implicit references before proposing a boundary. This local heuristic uses
[connected components](https://www.isys.uni-klu.ac.at/PDF/1995-0043-MHBM.pdf#page=9)
and cannot establish separate responsibilities. Skip test paths.

Python uses the existing growth AST for plain classes. Other backend dialects
use bounded method spans and direct receiver accesses from the shared Semgrep
pass. Count methods with access on two lines. Skip ambiguous spans, duplicate
methods, missing links and dynamic receiver forms. Only explicit references
are visible, particularly for Java and Kotlin. Keep identifiers out of messages
and persisted evidence. Skip sources above 128,000 characters, and native
candidates above 512 opening braces or 1,024 possible selectors.

### Resource cost advice

Use the same bounded pass for resource findings. Compare cost and structure
only across covered snapshots. Skip comment-only changes and sources over
128,000 characters for these checks. Narrow syntax filters can miss intervening
comments or complex expressions. Reject Semgrep reports above 2,000,000 bytes
before parsing. See the [local measurements](../.docs/hooks/resource-cost.md).

Direct per-item sends, simultaneous checkouts from the same pool and repeated
client construction warrant checking [peak work and pool waits](../skills/mainframe-testing/references/performance.md#bound-work-before-dispatch).
Require known operations. A loop or join alone proves no capacity problem.

- Go checks typed pool use, goroutine launches and new pools or transports.
- JS/TS checks pg clients and direct mapped fetches. Python checks asyncpg
  and HTTPX with the same AST as database advice.
- Rust checks SQLx checkouts and reqwest client construction. JVM checks
  HttpClient creation. PHP checks bulk cURL handle registration.

Check growing input before changing repeated work. Go, Python and JS/TS
flag selected same-collection searches and sorting after each append. PHP
covers same-array searches. Go, Rust, Java and Kotlin check recompiled
literal patterns. Preserve equality, first matches, error timing and order.

For queue drains, check repeated tail copies in Go and JS/TS and front
removal in known Python lists, Rust vectors, JVM array lists and PHP arrays.
Require a narrow loop over the same collection. Cheap Go reslices and a JS
`shift()` alone do not qualify. Check movement, retained storage and aliasing
before replacing the data structure.

For memory, check direct whole-file or result buffering and repeated
copying of a growing result. Node file copies require literal paths or
string-typed parameters. Inspect [peak live data](../skills/mainframe-testing/references/performance.md#bound-live-data)
and resource lifetimes. Syntax cannot establish input size.

Check explicit timeout and cancellation loss, including discarded Go
cancel functions, Node timeout races, swallowed Python or Kotlin cancellation,
ignored Java interrupts, detached Tokio tasks and disabled cURL transfer limits.
Go, Node and Python also check immediate retry loops. A missing local timeout
alone does not establish an unbounded operation. Verify outer deadlines.

Check [shared dispatch](../skills/mainframe-testing/references/provider-queues.md)
when a fresh gate covers an individual send, work starts before admission,
or separate Node queues launch the same request. Check cURL multi completion
before consuming results. These local patterns cannot prove quota identity,
cross-replica coordination or a dependency between arbitrary requests.

### File-specific checks

Run the file-specific analyzers against the exact before and after source text
in an isolated temporary directory. Use the analyzer-specific limits above
and bound the following file checks to one second each.
Use static diagnostic descriptions and compare only new findings. See
[the tested runtime versions](../installer/runtime.py) and
[the executable tests](tests/test_code_quality.py).

| Tool | Automatic scope | Reported findings |
| --- | --- | --- |
| `gofmt` and `dart format` | `.go` and `.dart` with the corresponding local SDK executable on `PATH`. Use the existing Dart SDK bundled with Flutter when present. | Syntax errors. Invoke the parser on the snapshot without formatting the project file or fetching dependencies. |
| `rustfmt` | `.rs` with the formatter on `PATH` or in a local rustup toolchain. | Syntax errors from stdin using the owning Cargo edition, including workspace inheritance. Standalone files use Edition 2024. The hook does not run Cargo, expand macros, or apply formatting. |
| Python standard library | `.json`, `.jsonc`, and `.toml`. Accept JSON comments and trailing commas in `.jsonc`, TypeScript and JavaScript config names, `devcontainer.json`, and files in `.vscode/`. | Syntax errors and duplicate keys. JSON reports the file when a duplicate has no parser position. TOML reports the first parser diagnostic using the hook's Python version. |
| yamllint | `.yml` and `.yaml`. Skip Helm template sources and honor yamllint's inline directives. | YAML syntax errors and repeated keys in the same mapping. YAML syntax and key review runs alongside workflow and Kubernetes checks. |
| ShellCheck | `.sh` and `.bash` with a supported interpreter or no shebang. | Shell parse errors, masked command failure, unchecked `cd`, and a pipeline that reads and writes the same file. |
| actionlint | `.github/workflows/*.yml` and `.github/workflows/*.yaml` at the repository root. | Workflow YAML or schema errors, missing or cyclic job dependencies, and invalid identifiers, expressions, conditions, or matrices. |
| KubeLinter | Plain Kubernetes deployment, stateful set, and daemon set YAML with a container specification. Skip Helm templates and recognized Kustomize overlays and patches. | A workload selector that does not match its pod template, or a container without a readiness probe. Check service selectors and routes against the rendered manifest set. |
| Squawk | Versioned `.sql` migrations under a PostgreSQL Prisma lock, PostgreSQL Drizzle journal, or the embedded CSS migration layout. | Destructive drops, cascading truncation, type changes, ordinary index creation/removal/rebuilding, overlong SQL identifiers, SQL parser diagnostics, immediate constraint validation, required columns, rewrite-prone defaults, rolling-deployment renames, missing lock timeouts, and concurrent index operations inside an explicit SQL transaction. |
| Modern web rules | `.html`, `.htm`, `.css`, JS/TS module extensions, JSX/TSX, Vue and Svelte. Use isolated snapshots, Modern Web Guidance's AST/DOM/CSS parser APIs, and the official Svelte compiler for Svelte templates. | IME, validation, external resources and local transition and control reuse advice. |

These migration findings are advisory, attributed to the current edit, and
deduplicated against its before snapshot. Connection-setting advice follows
specific schema risks so a truncated message retains the actionable operation.
Squawk recognizes file-level timeout declarations. Actual connection settings,
runner-owned transactions, server/version restrictions, data volume, and progress
under contention require the normal-runner engine checks in the shared
[migration method](../skills/mainframe-testing/references/migrations.md).

Index rebuild advice requires review of the actual target/version, constraints
and runner before choosing `CONCURRENTLY`; it is not an automatic rewrite.
Identifier advice concerns SQL names generally, including index names, and the
default 63-byte PostgreSQL limit. Preserve upstream inline ignores. SQL parse
diagnostics identify the first parser error only: a parser/server syntax mismatch
is possible, so do not claim the live database rejected the statement. Actual
analyzer failure remains a distinct unavailable check. These rules share the
existing Squawk invocation per snapshot, attribution, combined message and limits.
They do not connect to a database or prove index readiness, application use or
performance.
The existing [quality tests](tests/test_code_quality.py) cover first-edit advice,
safe forms, byte boundaries, repetition/repair, dialect exclusion and failures;
the [runtime probes](../installer/runtime_checks.py) require the new diagnostics
and clean counterparts before reusing a newer analyzer. Run the quality tests
locally with the prepared runtime; CI prepares dependencies and runs the full
hook suite. Native delivery and live database behavior remain separate evidence.

Modern Web Guidance runs only for candidate syntax in an addressed web file.
Skip generated/vendor/build paths, minified bundles, and recognized JS test
files. Check small JS/TS snapshots for relevant guides during the initial
read. An expired web budget does not affect a known non-candidate.
The scanner receives one temporary snapshot, with telemetry and file
logging disabled and no project configuration. Limit its input to 128 KB and
2000 characters per line, and read at most 2 MB of JSON from a private temporary
stdout file. Keep all child temporary files inside the snapshot directory so
the parent removes them after failure or timeout.
Finish established checks for every path before adding web advice from the
same source revision. All web subprocesses together have at most one second
within the unchanged shared scan budget. Include upstream-supported tagged
`css` templates in JS/TS files. Keep output in the ordinary combined advisory. A reached
bound or unavailable scanner emits one deduplicated availability notice.
An expired scan deadline is identified in that notice.
For validation-only standalone CSS, the hook can load the same CSS parser directly
and apply the existing matcher. Embedded styles, potentially excluded sources,
and launchers without this capability use the full scanner. Exercise the
content and attribution contract with [the web hook tests](tests/test_web_quality.py).
To measure the deadline on a particular machine, put the prepared runtime bin
directory on `PATH` and run `python3 -B tests/probes/web_css_budget.py --workers 12`.
The [load probe](../tests/probes/web_css_budget.py) counts only edits that return
the expected finding without a scanner issue.
Preserve relevant exclusions for composition guards, modifier shortcuts,
post-interaction styles, intentional support fallbacks, and mutable CDN URLs.
Return only fixed rule labels and validated source locations. Keep these
findings advisory and preserve existing completion guards if web review fails.
The hook supplies its own narrow rules through the prepared parser API. Check
every supported static external resource, require a same-event composition
guard before a reachable Enter action, exclude non-text controls, and evaluate
validation timing per CSS rule. Resolve local callbacks, simple selectors and
framework bindings; leave imported callbacks, complex/dynamic targets and cross-function data flow outside
static coverage. Reached unsupported control flow or an exhausted AST budget
reports unavailable. Version the web channel when semantics change so old
snapshots cannot attribute inherited findings to a new edit. A clean static
result does not replace affected browser interaction checks.
The maintained rules are `ime-safe-enter-submit`, `validate-input-after-interaction`
and `secure-external-subresources`. Two MAINFRAME advisories use the same parsers.

- `explicit-transition-properties` reviews a transition shorthand starting
  with `all` and an explicit positive duration. It cannot infer runtime motion.
- `review-control-reuse` reviews styled native buttons, inputs, selects and
  textareas in JSX/TSX with a matching control import in that file. Exclude
  type-only imports, obvious icon imports and literal hidden inputs. Check
  semantic fit before changing the control. This does not resolve imports,
  prove duplication or judge visual quality.

Broader modernization uses the [frontend method](../skills/mainframe-frontend/references/modern-web.md).

The code-quality hook uses its existing edit events and configured analyzer
runtime paths. Use the shared runtime's
[compatibility and provisioning policy](../docs/installation/components/hooks.md#runtime-support).
A missing, timed-out, malformed, or failed scanner must leave the action and
completion unblocked and emit only its deduplicated unavailable-check advisory.
For full quality contract tests, use the contributor
[analyzer preparation and preflight route](../CONTRIBUTING.md#run-the-quality-analyzer-contracts).
Keep missing prerequisites distinct from detector regressions; the focused
in-process route does not require installing analyzers.

## Adapt `mainframe-fallow-quality`

Keep [mainframe-fallow-quality.py](mainframe-fallow-quality.py) as a separate stateless advisory
detector. It complements the per-edit `mainframe-code-quality` checks with Fallow's
cross-file structural view; it does not share the completion guard, create a
second blocking gate, or own project architecture policy.

Reuse Fallow under the shared runtime compatibility policy and verify
that its `audit` command supports `--diff-stdin`, `--gate new-only`, JSON output,
an explicit project root, and `--no-cache`. Set `FALLOW_TELEMETRY=off`, the
stronger `FALLOW_TELEMETRY_DISABLED=1` kill switch, and
`FALLOW_UPDATE_CHECK=off` for every invocation. Do not install or invoke
Fallow's own product-hook registration as the MAINFRAME integration, because
its event scope and delivery contract are not equivalent to this component.

At a documented continuation-capable completion event, call `analyze` only
when the current native execution scope changed one of the supported TS/JS
extensions. Supply:

- the normalized current project root;
- only paths positively attributed to that execution scope;
- an in-memory unified diff reconstructed from those exact edits; and
- the subset of paths wholly created or replaced by that scope.

Do not infer scope from the whole dirty worktree, recent timestamps, a process
list, or unrelated session history. Include subagent edits only when the native
product exposes reliable lineage to the same result. If short-lived attribution
state is required, keep it outside the receiving repository, key it by a fixed
adapter namespace plus native session and workspace identities, use atomic
replacement and locking, expire abandoned state, and never retain source or
diff text. Reuse the proven state mechanics of `mainframe-code-quality` when practical;
do not merge the semantic components or inventory rows. The Desktop adapters
claim a scan for 30 seconds and recheck file identity, timestamps and addressed
bytes before sending findings.
Grouped callbacks give one live process the quality, Fallow and checkpoint
channels per operation. Concurrent copies skip without waiting or holding
a shared database writer. Process exit releases the group lock. An interrupted
quality scan can retain its own lock for 60 seconds. A claim before a crash
does not prove delivery.

The detector runs Fallow with the diff on standard input and reports
newly introduced findings that intersect the supplied paths. It reports
an unused file only when the adapter also supplied whole-file ownership. Mark
verified file creation with a `/dev/null` before path. If Fallow cannot resolve
`HEAD`, use `health --complexity` for a single verified new file within the
same timeout. Go straight to this complexity check for one verified creation
clearly outside Git. Keep audit first for uncertain discovery or Git overrides.
With a Git baseline, audit preserves import graphs and clone comparisons.
For one line replaced in a diff of at most 1 KiB, without whole-file ownership
or a Fallow Impact store, the verified 2.92.1 launcher can check the current tree first
with `--gate all`. Only a complete report with no candidate in any relevant
category can end the check early. Ignore unused files on partial edits.
Never emit findings from this pass. Candidates need a full `new-only` audit
within the remaining time. Keep both passes under one deadline and treat
failed attribution as unavailable. Other launchers keep the original audit.
Default `GIT_OPTIONAL_LOCKS` to `0` for analyzer children.
On macOS, resolve system Git once per audit with `xcrun --find git`. Only
Fallow and its children see the temporary Git link. Preserve custom Git paths.

The verified 2.92.1 launcher handles the audit's worktree commands in a
private directory outside the project. Git reads HEAD into a separate index
and checks out the baseline there. Fallow still compares both trees. Reuse
successful path lists only within that process and project root. Remove
the snapshot and path lists on exit. On timeout, stop the child process
group before cleanup. Unknown worktree commands fail the check. Keep stock
behavior for explicit probes, incompatible launchers, relative search paths
or unavailable private storage.

Limit output to six rows of at most 240 displayed characters, including middle
elision that preserves the path prefix and diagnostic suffix. Neutralize control
characters. Put verification, non-blocking effect, and scoped issue routing
before findings, including the creation fallback, so native composite limits
retain those boundaries. `tests/test_hook_context.py` checks the actual detector
text in both three-channel native encoders. Validate
the audit envelope, finding-list shapes, and Boolean `introduced` attribution;
an unsupported analyzer shape is an unavailable check, not a clean result.

A normal clean result is silent. Missing Fallow, invalid input, oversized
scope, timeout, nonzero analyzer failure, or unsupported output returns at most
one bounded unavailable-check advisory and never prevents completion. Deliver
advice only through a documented non-blocking channel. Deduplicate native event
redelivery and repeated generic unavailable-check advice within the same
recipient/workspace scope. A recovery can make a later failure actionable
again. Newly introduced findings in a separate edit remain independently
reportable. If exact attribution or non-blocking
completion delivery is unavailable, record this component as `unsupported`;
do not substitute a whole-repository scan or an always-on instruction.

Run the canonical regressions without executing any destructive command:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s hooks/tests -p 'test_*.py'
```

After installation, separately verify native event delivery, hard denial, and
any non-blocking advisory with a synthetic command payload or an isolated fake
runner. Never test a destructive guard by targeting a real filesystem, home,
or project root.

## Adapt `mainframe-commit-checkpoint`

Call `observe(scope, workspace, event_id, changed_lines, state_root=...)` only
after a successful native edit with a stable recipient/session identity, a
stable native operation ID, and an unambiguous Git workspace. Never substitute
completion, elapsed time alone, transcript volume, or guessed shell side effects
for edit evidence. Estimate touched text volume from supported edit payloads;
this counts editing effort, not unique net lines or completed logical units.
`text_lines` counts text without retaining it. Do not read protected stores,
untracked file bodies or bulk source diffs to fill gaps in native input.

The default thresholds are 25 successful edit operations or 2000 estimated
touched lines since the observed HEAD or previous reminder. Emit a short native
advisory only after crossing a threshold and confirming uncommitted Git changes
through bounded metadata-only status. Check literal touched paths when
available. A clean last path alone cannot trigger advice or erase prior work
in a dirty tree. Run Git outside the write transaction and recheck HEAD and
counters before claiming the reminder. A delayed positive check can consume
only its own accumulated edits. Preserve later increments. Start fresh on a
clean tree or HEAD change, including the first commit. Deduplicate atomically
per scope and repository. Require a new threshold crossing and at least ten
minutes before reminding again. Bound counters, scopes and events. Prune
expired state on subsequent observations after six hours. Retain no raw
IDs, paths, commands or source text.

The reminder cannot establish that work is finished or that a diff belongs to
the agent. It directs the agent to select and verify a coherent owned part,
follow existing local-commit authority, preserve unrelated staging and avoid
pushing. Canonical local-commit authority belongs to
[instructions/global.md](../instructions/global.md), not to this detector.
Do not turn a reminder into a quota, automatic `git add`, commit-message lint,
permission denial or a mandatory new approval step.

Codex and ZCode deliver the advice through `PostToolUse` model context.
Unsupported or ambiguous edit forms remain silent.
Keep this hook independent of code-quality disablement. Never force a Stop continuation for checkpoint
advice. Missing Git, missing IDs, unavailable/unsafe state, unknown outcomes,
failed edits, non-Git workspaces and runtime exceptions fail silently.

Coverage is limited to supported native edit events. Changes made by arbitrary
shell commands, external editors, or unexposed subagent tools are not counted;
this hook does not claim to intercept all ways a repository can change. The
agent's semantic checkpoint rule still applies to those workflows. Installation
copies the canonical detector and native binding; source/fixture tests do not
prove a live app has trusted or activated it.

## Adapt `mainframe-skill-reminder`

After confirmed delegation, remind the caller to verify the result against
the original goal and check combined effects. On Codex Desktop 0.177.1 or
later use [the V2 spawn post event](../docs/installation/native/codex.md#desktop-01774-delegation-advice).
Require the returned child path to match the requested task. Missing caller
context, failure or ambiguous evidence stays silent. Deliver fixed text once
per caller, session, working directory and turn, including nested callers.
Use the existing expiring hash store with a separate claim so this consumes
no skill suggestions. Never copy the assignment or child metadata into
advice or state. This reminder cannot enforce review.

On [ZCode Desktop 4.2.0.11320](../docs/installation/native/zcode-evidence.md#desktop-42011320-hook-transport) or later
send the same text to the primary caller once per session and turn.
Match successful `Agent` or `Task` results at background launch or
foreground completion. Ordinary children have no hook runner. Use the
existing private event store and keep failed or ambiguous calls silent.

This advisory suggests a readable relevant method at a recognized work boundary. The canonical
parser extracts bounded literal file/directory targets and conservative skill
candidates without IO or execution. The adapter owns workspace context, catalog
and policy, native events and recipient-scoped state. It must never execute shell
text, infer permissions, block a tool, force a continuation or inject file content
or skill descriptions as instructions.

On Codex use `PreToolUse` Bash for explicit operation advice, `PostToolUse`
Bash for read-related advice, and `SubagentStart` for exact specialized native
roles. Only the role event supplies advice before the child starts work. A
pre-tool callback does not prove that the model reconsidered its first submitted
operation. Reject a known failed read outcome; raw output may leave success unknown.
Require a session identity and tool-operation identity for tool events, and a
child identity for role-start events; distinguish child `agent_id` from root. Literal absolute targets remain useful without a workdir. For relative
reads, prefer the matching native call. Otherwise require recent matching
arguments to agree on a literal workdir. This is only an advisory hint. Unknown,
dynamic, conflicting or nonlocal execution contexts stay silent. Never treat
session cwd as shell cwd by default. The bounded hint parser reads only the native
transcript tail in memory, retains no source/commands/output and fails silently
on format changes. This approximation must not be reused for blocking guards.

Use readable native skills and explicit invocation policy; an on-disk skill is
not proof that the budgeted native catalog displayed it. Include its canonical
path so the recipient can read it. Respect user-only commands. Honor explicit skill disables
by name or absolute path in readable configuration layers. A valid name
disables only that skill. Ambiguous selectors suppress suggestions. Existing unreadable or complex
invocation-policy metadata stays silent; the bounded fallback accepts only a
simple explicit opt-in mapping, rather than guessing YAML semantics.
A uniquely identified project engineering skill must be bound by project guidance.
Testing routes to the implementation method, not automatically to test audit.
Go, Python and TypeScript backend suggestions include one conditional reminder
about transaction safety, database cost, shared API quotas and dependent calls.
This uses existing read and role candidates without inferring a database or provider.
React candidates need package and application-entry evidence. Standalone
component libraries and React Native stay silent. A frontend suggestion
points to sibling components and visual verification. For one confirmed
React read, mention up to four package-relative markers without reading
their contents. Check `.docs/DESIGN.md` and `DESIGN.md` in the package and
its worktree before component and theme markers. Role starts have no source attribution.
Source profiles use bounded
reads of relevant non-secret source and nearest package metadata. At most eight
targets are profiled; symlinks, fixtures, generated files and obvious credential
files stay silent. Do not infer a backend from a language extension alone. Unknown domains remain governed by ordinary proactive selection.

Group independent literal actions and unambiguous file matches in one
conditional message per event. Include each method path once and count each suggestion
against the shared limit. Never wait for another event or defer a guard.
Ambiguous source profiles stay silent. On exact role starts name the
method already required by that role. Deduplicate by session, recipient,
workspace and skill or operation, with at most three suggestions per scope and
seven-day expiry. Explicit PostgreSQL or K3s backup commands get one lifecycle
note. A named Argo CD diff suggests the method only.
Named sync or rollback, supported Kubernetes or Helm changes and scaling
to zero share one continuity note. Literal pushes to stage, staging, prod or
production prompt a trigger check. Explicit GitLab or GitHub CLI retries
prompt a partial-effects check. Neither establishes that a release is running.
A named OpenSpec apply instruction request
gets one note on challenging material risks, acceptance evidence, and live-operation authority. These fixed notes point to a readable
method and remain useful after an explicit skill read. Either a delivered
note or an explicit read attempt suppresses the generic suggestion. Raw
output cannot prove read success; never parse content as a status envelope. Bounded private state contains hashes and skill identities,
fixed operation keys, and expiry, never source or raw native IDs. Disable/missing identity/state failures are silent;
a cached launcher must remain harmless after files are retired. Native receipt
and useful application require separate observations from a successful callback.

Run `python3 -B -m unittest tests.test_hook_context` locally or in CI for
message bounds, overlapping edits and concurrent delivery. At 2, 10, 25 and
50 recipients sharing SQLite storage, each gets an independent budget and
one receipt per event. Also race 49 copies against one paused post-edit
callback. Require one grouped response and independent progress on another
operation. Bound lock acquisition before writes. Exhaustion skips advice.

The maintained Codex adapter delivers skill suggestions. ZCode lacks
effective skill policy in callbacks, so only delegation advice is available
on the reviewed 4.2 build. The
[native binding table](skill-reminder-routing.md#native-bindings) gives the
timing, identity requirements, and verification boundary.

Implemented routes, deferred candidates and per-skill counterexamples are
documented in [the routing design](skill-reminder-routing.md). Its status table
distinguishes delivered bindings from ideas that still lack sufficient evidence.
