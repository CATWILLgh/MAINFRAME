---
name: mainframe-ops-app-server-safety
description: Start, stop or restart local app servers, managed services or Compose stacks safely. Excludes one-shot commands.
---

# Local application server safety

Limit lifecycle changes to the requested local target. Discovery grants no
permission to start, stop, restart or reconfigure services.

## Establish identity and lifecycle

Before launch resolve project root, working directory, exact command or
managed service, Compose project where applicable, user and relevant parent
or process group. Identify known listeners, sockets and containers. Establish
intended lifetime, readiness signal, log source and graceful shutdown path.

For a local preview, use the project's fixture mode when it exercises the
requested behavior. Pass live provider credentials only when that behavior
requires the provider and the task authorizes its use.

Use [native lifecycle controls](references/native-processes.md) for processes
and managed services, or [Compose controls](references/compose.md) for a
verified local Compose project.

## Decide from observed state

- For a start request reuse the exact healthy instance unless a restart or
  configuration change is required.
- If a similar process is visible but ownership is not proven, do not stop it
  or start a conflicting instance. Report the missing identity evidence.
- If the intended instance exists but is unhealthy, do not create a duplicate.
  Diagnose within scope and restart only when the task authorizes it.
- If a resolved start was requested and no matching instance exists, launch it
  once without an extra approval round.
- If stop or restart was requested but no exact instance exists, report that
  fact. Do not silently convert restart into a fresh start.

A matching name, occupied port, live PID, or running container is only one
signal. It does not alone prove project ownership, health, or readiness.

## Change the resolved instance

Revalidate identity immediately before each signal or lifecycle command.
Use the documented manager or graceful shutdown path. A restart covers only
the resolved instance. Wait the documented shutdown window and recheck the
process tree, listener and manager. If shutdown fails, report survivors and
escalation consequences. Force requires explicit authority.

Launch or reconcile once only for a required start or restart after any
required shutdown succeeds. Verify stops and preserve unrelated resources.
Check readiness only for services expected to run.

## Verify readiness

Use the narrowest project-provided readiness signal: an expected socket,
bounded readiness command, declared health check, or documented endpoint. Do
not invent `/health`. Confirm that the listener belongs to the intended
process, notice early exit, and inspect only relevant bounded logs.

Keep the resolved command, cwd, identity, port or URL, lifecycle expectation,
and log source in active task context.

## Bind race

A generic shell lock cannot reserve the socket between preflight and bind.
On `EADDRINUSE`, identify the new listener before deciding whether to reuse
the intended instance or report a conflict. Avoid restart loops.
