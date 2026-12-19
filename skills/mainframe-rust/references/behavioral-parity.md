# Prove the replacement preserves behavior

Freeze the source revision, configuration and observable contract. Compare
the original and candidate on identical inputs in isolation. Use synthetic
cases or authorized sanitized samples. Keep independent holdouts and
boundary failures beyond the examples used to develop the port.

- Check empty, malformed and large inputs, numeric range, overflow, rounding,
  Unicode indexing (bytes, code points, UTF-16 units or graphemes), ordering
  and duplicates as relevant. Match the caller's semantics.
- Compare values, bytes where contractual, error types, status, streams and
  effects. Control time, randomness and state. Isolate writes and external
  calls to avoid duplicate effects. Allow only contract-defined tolerances.
- Preserve the oracle and tests. Block cutover on mismatches. Reproduce
  and fix them in the port or resolve a disputed contract explicitly. When
  the source or contract changes, revalidate stale recordings before reuse.
- Exercise the normal caller with evidence of which path ran. A silent
  fallback can hide a broken port. Test the actual failure or fallback path
  separately. Keep parity checks in CI with independent expected results
  that survive retirement of the original.

If using optional automation such as `fast-anything`, check the selected
command's effects first. It may rerun the app, capture arguments and results
in generated files such as `TASK.md`, modify dispatch, install dependencies
or invoke another agent. Keep inputs, outputs and every action within scope.
Read the verdict and verify the active path after a failed replay.
