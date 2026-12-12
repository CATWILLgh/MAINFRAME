# Reliable and economical CI

## Establish the verification contract

Link each guarantee to its job, platform, version, trigger, runner and
required result in the [verification map](strategy.md). Name new jobs for
the behavior or artifact they verify. Preserve required checks and names
unless an authorized migration updates protections too. Confirm merge rules
on the server or report missing access.

Separate fast validation, real integrations, builds, security and compatibility
when that improves cost or feedback. Run required checks before acceptance.
Reserve optional schedules for exploratory performance, extended combinations
or resilience checks outside required coverage.

## Trigger and result correctness

Check applicable PR/MR, branch, default-branch, tag, manual, scheduled and
merge-queue or train routes. Remove duplicate pipelines without dropping
coverage. Include shared libraries, lockfiles, generated inputs, test config
and CI changes in path filters. Run needed checks when scope is uncertain.

For conditional graphs, use a stable gate that knows expected jobs. Require
positive evidence of justified non-applicability. Reject missing, skipped,
empty, canceled, unavailable or failed required work, even if allowed to fail.
Inspect test collection, platform skip semantics and subprocess exit codes.
Preserve failures through pipelines and artifact steps. Avoid `|| true` and
unconditional success. Retain reports on failure. JUnit and coverage
uploads alone cannot establish successful execution.

## Choose the next CI action

After a push or merge request update, look for the run triggered for the tested
revision, event and required checks. Follow it if queued or running. Reuse its
completed results and valid artifacts for the checks they cover.

Find the first failed job. Distinguish blocked dependents, queue delay,
resource exhaustion and deterministic failures. On the same revision limit
retries to diagnosed transient infrastructure failures. Bound attempts and
rerun only the affected jobs and dependents needing fresh output where
supported. For publication or deployment, check authority, current revision
and partial effects first.

For a code or CI fix, exercise the affected check first and group related
corrections before the next authorized push. Verify the new revision through
its own run. If a required result is missing, choose the smallest available
run that can supply it. Use a full run when the caller requests one, the project
requires it, or narrower checks cannot cover the remaining risk.

## Speed without changing the guarantee

Measure a real run's critical path, runner queue, cache and setup, tests,
deployment wait and total compute. Locate the slow phase before extending
timeouts or adding capacity. Build once per compatible target and trust
boundary. Parallelize independent jobs and keep optional analysis off the
release path. Shard long suites with disjoint membership, isolated
fixtures and bounded runner and database concurrency. Balance fail-fast
feedback against lost compatibility diagnostics. Compare under equal
coverage and resource limits.

Cache reproducible dependencies by lockfile, OS, architecture, toolchain
and trust boundary. Exclude secrets. A miss must work and a hit must preserve
validation. Pass downstream outputs as artifacts with producer, revision,
platform, expiry and failure diagnostics. Caches cannot prove provenance.

Bound timeouts and cleanup. Track flaky quarantine with an owner, repair
and explicit impact on acceptance. Cancel superseded validation only when
safe and authorized. Serialize writes by shared target across triggers.
After queueing, reject stale promotions against the intended release.
Protect active migrations and publication. Use `mainframe-infrastructure`
for deployment handoff, interruption and recovery.

Follow [small tool profiles](tooling.md) for analyzer reuse, failures and the
explicit agreement required for hosted or server analysis even in CI.

## Trust boundaries

Keep privileged tokens, production credentials, writable deployment targets
and persistent trusted runner state away from untrusted changes. Separate
test and release identities and minimize permissions. Use short-lived
identity wherever supported. Review external actions, includes and images.
Where supported, pin verified immutable references and maintain an update
path. Never invent pins. Treat artifacts and caches according
to producer trust. Keep untrusted event text out of executable shell source.
External runs, publication, deployment and protection changes each require
applicable authority beyond workflow edits.

## Verify the pipeline itself

Use project tooling and available host validators on merged configuration
and event rules. Check job selection for representative paths and events
including forks, skips, failure, cancellation and missing artifacts. Apply
[GitHub](github.md) or [GitLab](gitlab.md) semantics. Verify actual jobs,
results and retained artifacts through authorized runs for the exact event
and tested head or merge revision. Report static checks and pending hosted
or protection evidence separately.
