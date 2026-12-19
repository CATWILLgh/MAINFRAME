# Measure the whole path

Use the [shared workload and acceptance criteria](../../mainframe-testing/references/performance.md#choose-the-workload-and-what-passes).
Profile the usual command or request on representative inputs. Compare
self time with inclusive time and call count. Trace costly callees, native
libraries, I/O and waits before attributing cost to the host language.
Estimate the best possible saving from the removable portion of the critical
path. Use the actual budget to decide whether to pursue it.

Compare the simplest viable improvement in the host with an optimized Rust
build. Hold algorithm and thread budget constant where possible. Separate
gains from batching, parallelism and algorithm changes. Measure both the
kernel and useful completion through the caller, including conversion, copies,
serialization and process startup where paid. Separate cold launches from
warmed throughput. Check small and large batches for the break-even point.

Verify [equivalent work and actual dispatch](behavioral-parity.md). Interleave
repeated comparisons and run the unchanged baseline against itself (A/A)
to estimate noise. Report absolute times, variability, resource tradeoffs
and end-to-end gain separately from per-call gain. Treat results inside noise,
unstable controls or unexplained output variation as inconclusive even when
the benchmark exits successfully. A confirmed mismatch fails parity.
