# Find code worth moving to Rust

Start from real entrypoints, including scripts, hooks, scheduled jobs and
build tools. Trace callers, inputs, outputs, effects and how often the work
runs. Use available profiles, usage evidence, tests and history. Assessment
alone does not authorize tool installation, call capture or workload replay.

Evaluate two benefits independently.

- **Speed or capacity.** Locate repeated computation, parsing, allocation,
  large transformations or interpreter startup on the critical path. Separate
  work done here from dependencies and waits. If uncertain, identify the
  [measurement](performance.md) that would change the decision.
- **Lower upkeep.** Look for a stable operation shared across callers, or
  a runtime and dependencies maintained solely for one utility. Check what
  actually disappears on each target. Compare with an existing library,
  packaging the current tool or removing duplicate work. Count the new
  [build and support costs](binary-lifecycle.md) even when speed is irrelevant.

Inspect representative diffs across releases, following renames. Distinguish
behavior changes from formatting and moves. Check callers, schemas, fixtures
and upcoming changes too. An untouched file may be unused or depend on
volatile rules. Flag shallow history and missing usage evidence.

Prefer a deterministic operation with explicit inputs and a testable result.
Draw the smallest useful boundary. For example, keep frequently revised
pricing policy and remote reads in the host while evaluating a stable batch
decoder. Check that the split actually removes the targeted cost.

Compare expected savings at actual usage with one-time migration and recurring
support costs. Prefer the simpler option when it meets the goal. Flag estimates
and missing data instead of assuming a payback period.

Rank supported candidates. Give the path and callers, stability evidence,
benefit and uncertainty, cheaper option, integration cost and next check.
Recommend **port**, **measure first**, **isolate the stable core first**,
**optimize in place** or **leave unchanged**. Explain when none qualify.
