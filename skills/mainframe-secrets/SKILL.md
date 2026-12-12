---
name: mainframe-secrets
description: Find credential references, deliver secrets to processes or manage entries through the MAINFRAME index and helper.
---

# Credential handling

Keep values outside model-visible commands and output even when no hook or
permission control enforces this. Check authority for the service, environment
and purpose. Credential access alone never authorizes external actions.

## Resolve the credential

Reuse suitable native authentication or a reference already resolved for this
task. For unresolved identity, delivery or catalog questions look up only
relevant entries in `{{CREDENTIALS_INDEX}}`. Use non-secret
service, address, name, access and notes for routine discovery. Reserve
`mainframe-secret list` for checking registered names when needed.

If a local reference is missing, check the relevant runbook and catalog for
an authorized consumer already configured for that operation and environment.
Report missing records, configuration or authority to the immediate caller.
Never guess names, search unrelated projects or memory for values, initialize
a replacement catalog, install the helper or migrate indexes under usage
authority. Never read, search, print, summarize, diff or archive the store.

## Deliver the value to a consumer

Prefer native SSH agent, `gh`, system credential service or consumer-managed
file authentication. For environment delivery, scope registered names to the
child process.

```bash
mainframe-secret run REGISTERED_NAME -- consumer-command
```

Never load the complete store from shell startup files.

Use nested `mainframe-secret get REGISTERED_NAME` only for one protected
input with no safer route and a consumer that stops on retrieval failure.
Otherwise report the missing delivery path. Shell substitution alone is
insufficient. Never use standalone `get` for inspection.

Never manually echo, log, serialize, retain, or place a value in a response,
prompt, ticket, URL, commit, patch, manifest, telemetry event, diagnostic trace,
model-authored shell variable, or temporary file. Avoid process arguments when
a safer delivery channel exists. Never weaken TLS, certificate, or SSH host-key
verification to make authentication succeed.

## Administer a credential

Explicit instructions to register, update, delete or copy a credential for
an identified service and purpose authorize that operation alone. Reuse this
authority without extra confirmation or generic warnings. Registration may
include choosing a unique catalog name. Check for collisions before registration.
`set` replaces existing entries, including uncatalogued ones. Require replacement
authority for those. Distinguish project and shared provider credentials.
Never create persistent state without registration authority.

When the recipient identifies a value in the helper's native clipboard,
register or replace it directly.

```bash
mainframe-secret set REGISTERED_NAME --clipboard
```

The helper accepts a nonempty single-line value, writes under lock and leaves
the clipboard unchanged. Only the name and status appear. Never relay input
through arguments, expansion, environment, temporary files, diagnostics or
intermediate tool calls.

A browser clipboard may be separate. If the helper cannot access the value,
use recipient-controlled native secret input where supported, otherwise an
interactive terminal.

```bash
mainframe-secret set REGISTERED_NAME --prompt
```

Never simulate protected input through a tool or repeat a value supplied in
chat. When protected transfer needs recipient action, specify the single
clipboard or prompt step and continue independent work.

On explicit retrieval, copy directly to the recipient's clipboard.

```bash
mainframe-secret copy REGISTERED_NAME
```

Use `mainframe-secret del REGISTERED_NAME` only for explicit deletion.
After new registration, preserve existing entries and add metadata for owner,
purpose, projects/environments, source and rotation. Omit any suspected secret.

## Verify safely

Check administration and consumption by outcome alone. Return the registered
name, status, resource identity or error class. If blocked, identify the exact
missing helper or transfer capability. Withhold headers, environment dumps,
authenticated URLs, verbose traces and unreviewed response bodies.
