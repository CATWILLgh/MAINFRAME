# Small, reusable tool profiles

Inspect the affected workspace's language, manifests, lockfiles, scripts,
configuration and CI. Reuse suitable checks for formatting, lint, types,
unused code or dependencies, and security. Add tools only for concrete gaps.
One tool may cover several needs. For unfamiliar languages start with native
build checks and verify package names, flags, compatibility and parser support
from current authoritative documentation.

Run a bounded check on relevant files with the actual configuration. A
version command proves availability only. Record the scope, read-only command,
configuration and version owners, limits and result semantics in the existing
verification map. Link scripts and manifests. Distinguish findings, clean
results and execution failure. Static checks alone cannot prove behavior.

## Reuse these installation patterns

| Owner | Pattern |
| --- | --- |
| Project toolchain provides the check | Use its established version and native command. Add no competing runtime |
| Project dependency provides the check | Use the project's package manager, manifest and lockfile. Reuse its compatible environment and CI setup |
| Standalone helper is justified | Use a maintained isolated tool environment with a recorded package source/version and update route. Avoid polluting system packages |
| Managed hook depends on an analyzer | Use the hook's maintained installer and its tested compatibility contract. A project tool is not an interchangeable replacement merely because its executable name matches |

Provision explicitly during authorized setup or installation. Hooks run
prepared executables without downloads, implicit installs or updates. Retain
a tested release for provisioning and regression checks. Verify any newer
tool with the actual hook invocation and parser before reuse. Align rules
and configuration across local checks, hooks and CI for equivalent claims.

## Bound execution

Use read-only modes unless the assignment covers fixes with an attributable
diff. Limit time, parallelism and output. Analyze affected files where faithful,
widening for dependency graphs or types as needed. State actual coverage.
Move broad checks to defined CI jobs.

Hooks must not provision services, repeat toolchain discovery, run full suites
or trigger automatic continuations merely to repeat advice. Deduplicate
findings. Report timeouts or unavailable tools and configuration once per
unchanged problem.
Reuse results only for matching inputs, configuration and version.

Add SonarQube or comparable hosted or server analysis only on explicit user
request with agreed purpose, scope, infrastructure, code and data transfer,
cost and maintenance. Generic CI improvement does not authorize adoption.
Reuse approved platforms within agreed scope.

For `mainframe-test-audit`, inspect actual coverage, configuration, versions
and failure reporting. Show the effect of duplication, setup cost or missing
dependencies. A preferred tool's absence alone establishes no defect.
