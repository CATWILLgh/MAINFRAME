---
name: mainframe-rust
description: Rust crates, CLIs, services, Cargo, Tokio and FFI. Assess or implement Rust ports of hot paths or stable code, including standalone binaries without an existing Rust project.
---

# Rust engineering

## Assess or implement a port

For assessment alone, stay read-only. Use existing evidence and identify
missing checks. Start from the caller and load only relevant methods.

- [Find candidates](references/candidate-discovery.md) for speed or lower upkeep.
- [Measure performance](references/performance.md) across the actual call path.
- [Choose the boundary](references/integration.md) for a CLI, library or binding.
- [Verify behavior](references/behavioral-parity.md) before switching callers.
- [Plan binary upkeep](references/binary-lifecycle.md) for delivery, rollback and retirement.

## Work on a crate

Find the Cargo package, target and features that exercise the change.
Check the crate manifest, inherited workspace settings, `rust-toolchain.toml`
when present and relevant CI command. Preserve edition, minimum supported Rust
version, feature defaults, platforms, dependencies and API compatibility.

When a responsibility moves into a child module, preserve public paths and
`cfg` gates. Use the narrowest visibility callers need, often `pub(super)`.
Choose helper boundaries that preserve borrows and drop order. Avoid cloning
or extending lock lifetimes just to shorten a function.

For competing database operations check [transactions](../mainframe-testing/references/transactions.md).
Check [query counts and pool waits](../mainframe-testing/references/performance.md#diagnose-database-cost-and-blocking)
for per-item or repeated fetches. SQLx rolls back an unfinished transaction
on drop. Check the commit result before acknowledging success.
For shared or dependent API work check [provider queues](../mainframe-testing/references/provider-queues.md).
Use the shared [migration method](../mainframe-testing/references/migrations.md)
with the crate's database client and runner for schema, migration, index
or constraint work.

## Failure and ownership

- Return fallible I/O, parsing and configuration errors as `Result` with
  causal context. Reserve panics for proven invariants. Check every discarded
  result or task handle. Dropping a Tokio `JoinHandle` detaches the task.
  Pass a mutable reference to `timeout` to retain the handle for abort and join.
  Give background work an owner, shutdown path and observable failure.
- Keep synchronous I/O and substantial CPU work off the async executor.
  Bound blocking work and queues. Keep transactions and locks short. Check
  that a guard held across `.await` cannot block unrelated work.
- Document caller and memory invariants beside FFI or `unsafe` operations.
  Validate inputs and ownership at the boundary. Exercise the relevant target
  and preserve compatibility with callers and stored data.

## Verify the owning target

Use `mainframe-testing` for behavior changes. Pair focused tests with
`cargo check` or Clippy for the owning features and target. Keep the project's
toolchain, lint flags and locked dependencies. Account for build scripts and
procedural macros that Cargo can run. Leave broad matrices to CI. Exercise
the actual CLI or service when wiring matters.

For hot paths compare correct outputs, allocations, blocking time and throughput
as relevant under the same workload. For async workers verify failure or
cancellation releases owned tasks and resources.

Use [The Cargo Book](https://doc.rust-lang.org/cargo/) for manifest and
feature behavior, the [Rust Reference](https://doc.rust-lang.org/reference/)
for language rules, and the [Tokio documentation](https://docs.rs/tokio/)
for runtime and task semantics.
