# Testing

Use `mainframe-testing` for TDD, cost, authority and local/CI decisions.
Use native Go commands and project fixtures. Test pure rules at package
level, HTTP contracts
through the real handler/middleware, provider behavior through a bounded fake
transport, and locking, constraints, migrations, sessions, or SQL through the
actual database engine.

Run focused packages first. Add `-race` when the changed code or invariant
involves goroutines, shared state, connection ownership, cancellation, or
concurrent requests. A clean race check cannot establish
transaction isolation, deadlock freedom, idempotency, ordering, or business
correctness. Run the project's configured `go vet`, static analysis, and broader
suite only as justified by the changed surface.

Make concurrent tests deterministic with barriers, channels, database locks, or
observable state instead of sleeps. Assert the final invariant and resource
release. Use the shared [local test boundary](../../mainframe-testing/references/local.md)
for engine identity, isolation and cleanup. Avoid `t.Parallel`
when fixtures share process globals, ports, clocks, schemas, or pool limits.

With `httptest`, exercise authentication, authorization, middleware, invalid
input, safe output projection, headers, and status mapping. With fake HTTP
providers, assert request method/path/query/body and cover malformed responses,
pagination traps, rate limits, timeouts, and ambiguous mutation outcomes without
printing credentials.

Report what ran and what remains unverified. Distinguish a recreated store,
handler or session manager from a process restart, an abandoned transaction
from a process kill, a fake provider from live compatibility and a health
response from end-to-end readiness.
