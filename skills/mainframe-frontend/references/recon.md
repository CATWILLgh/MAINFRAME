# Reconnaissance

Run `node <skill-path>/scripts/recon.mjs <package-root>` against the affected
frontend package. Avoid home directories and unrelated workspaces. Reuse
current results or inspect the relevant files directly if unavailable.

The helper checks `package.json`, conventional configuration markers, framework
directories and the nearest lockfile up to the repository boundary. It skips
script execution, environment access, networking, recursive scans and writes.
Its JSON omits dependency versions and sources, script bodies, URLs, arbitrary
component settings and source contents.

Treat malformed manifests as failures and evidence limits as unresolved.
Confirm the active renderer, routes, component system and behavior from
imports, providers, configuration, call sites, tests and the running UI.
