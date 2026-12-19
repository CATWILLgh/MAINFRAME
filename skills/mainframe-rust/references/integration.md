# Choose the smallest useful Rust boundary

Keep the computation independent of transport. Move the loop over a bounded
batch when per-item crossings dominate. Preserve ordering, partial failures,
cancellation and backpressure. Check peak memory and the caller's thread
budget before adding parallelism.

| Caller need | Boundary and cost to check |
| --- | --- |
| Independent tool or occasional calls from several runtimes | CLI with explicit input, machine-readable stdout, diagnostics on stderr and defined exit codes. Include startup, framing, stream limits and timeout cleanup. |
| Rust callers | Reuse a crate API. Keep CLI parsing and process exits outside it. |
| Frequent in-process calls | Consider PyO3 for Python, napi-rs for Node or a C ABI for other hosts. Count conversion, blocking, platform packaging and runtime compatibility. |
| Existing sandbox or browser | Consider WebAssembly within its actual host imports, memory and data-transfer limits. |

At native boundaries specify layout, lengths, ownership, allocator, lifetimes
and error mapping. Keep panics and foreign exceptions from crossing incompatible
ABIs. Exercise the binding from the actual host, including invalid input.

Consider a persistent worker only if measured startup costs survive batching
and justify process supervision, protocol versioning, resource limits and
restart recovery. Account for the new operational owner.
