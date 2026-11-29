# Adapt commands

Use this guide for every entry under `components.commands`.

## Preserve explicit user invocation

Every MAINFRAME command is a user-facing explicit operation. Require a native
global representation that:

- exposes the stable command name to the user;
- keeps the full body out of routine context until invocation;
- preserves explicit user activation rather than autonomous execution;
- preserves the source's input contract, including free-form text in the same
  message for `todo` and the two review commands;
- runs in the user's current project rather than the MAINFRAME source project
  unless the command itself says otherwise.

Prefer native slash syntax and suppress model invocation through native controls
where available. Alternate invocation syntax and unavoidable catalog metadata
are packaging degradations: report them, but they do not make a representation
unsupported when the required behavior above is preserved and proven. An
established missing required behavior makes delivery `unsupported` with its
limitation in `reason`; missing proof leaves verification `pending`.

Reinstall by stable identity. Do not create aliases or turn a command into an
always-on instruction.

## `todo`

Deliver [the source command](../../../commands/todo.md) with its prose argument
contract. It captures ideas in the receiving worktree's tracked `.docs/todo`
index and `.docs/todos/` notes; installation does not create project records.
The dedicated `mainframe-todo-limits` hook is a separate capability whose native
edit coverage and activation must be reported independently. Preserve its
four-group lifecycle, retained completed notes and address-only validation.

## `mainframe-init`

Preserve the primary-session boundary. The command applies outcome ownership to
the user-facing coordinating session that was explicitly invoked. A bounded
subagent does not become the primary owner merely because it can see inherited
text.

Background delegation is an optional working agreement, not a default duty.
Keep or prefer it only when the user or receiving project has established that
agreement and the product can preserve ownership and handoff.

The source contains a block delimited by `MAINFRAME OPTIONAL BLOCK:
native-primary-memory`. These comments are adaptation metadata. Keep and
natively adapt the block only when current documentation and a harmless probe
prove persistent memory for the user-facing primary session. Otherwise remove
the whole block from the installed copy. Remove delimiter comments either way.
Do not simulate missing memory with a global file or transcript scan.

## `mainframe-project-skill`

Install this command globally but do not execute it during MAINFRAME
installation. Later, when the user invokes it from a receiving project, it must
stay inside that project, preserve tracked/ignored/split ownership, reconcile
one deterministic evolving skill, and bind it through one minimal effective
root-instruction reference. It must not create every product's root file or scan
other projects.

## Ticket commands

`mainframe-tickets-init` owns local initialization and legacy normalization under
`docs/tickets/`. Deliver its embedded AGENTS.md, README.md and record templates
verbatim as command content; do not execute them during installation or treat
nested instruction examples as instructions for the installer.

The four working commands explicitly read the receiving project's ticket-root
AGENTS.md. Preserve their exact queue paths, stage fields and allowed transitions.
Find tracks duplicate saturation for the full campaign and preserves its state
after a caller-scoped batch. Refine, implement and verify process their
eligible queue one item at a time. Do not turn project
tickets into MAINFRAME harness feedback or implicitly invoke initialization.

## `mainframe-review-branch`

Deliver the [current-branch review command](../../../commands/mainframe-review-branch.md)
as an explicit workflow in the receiving worktree. Preserve the caller's scope
and questions in the invocation. In a delivery review it starts from the
version running in the intended environment. Preserve its local checkpoint
and read-only assignment boundaries. A push, merge, or rollout needs separate
authority.

## `mainframe-review-incoming`

Deliver the [incoming review command](../../../commands/mainframe-review-incoming.md)
as an explicit workflow. Preserve plain text alongside the invocation. It can
identify the repository, narrow the review, ask questions, or supply specific
approval. The command owns PR/MR discovery and verified engineering repairs in
the source branch. Preserve its approval boundary for merge and deployment.
Apply the host's ordinary prose handling and the existing explicit invocation
policy.

## Verify

Run these native checks during adapter development or explicitly requested
acceptance, not as an ordinary maintained-installation tail.

Use native command listing or UI discovery for every exact identity. Prefer a
native template preview or request inspection that shows its full body loads
only on explicit invocation. If execution is the only available loading path,
use a disposable context and an explicit probe boundary that prevents the
workflow from performing project or external mutations. Keep that probe
boundary in the test task; do not add arguments to a no-argument command. Do not
execute `mainframe-project-skill`, ticket campaigns, or actual initialization as an installation
side effect. If the target cannot expose loading safely, keep that proof at
`verification: pending`; file contents alone do not prove invocation.

For the review commands, put a synthetic target and a read-only constraint in the
invocation message and confirm the host passes both with the command body.

For optional native-memory adaptation, check actual persistent primary-session
recall through the documented mechanism without real user content. Lack of a
probe leaves memory unverified, so omit the optional block as its source directs.

Verify that a repeated reconciliation updates one identity and that no default
agent, model, subtask mode, or arguments were introduced accidentally.
