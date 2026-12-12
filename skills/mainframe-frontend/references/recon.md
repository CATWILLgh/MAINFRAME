# Reconnaissance

Run `node <skill-path>/scripts/recon.mjs <package-root>` against the affected
frontend package. Avoid home directories and unrelated workspaces. Reuse
current results or inspect the relevant files directly if unavailable.

The helper checks `package.json`, conventional configuration markers, framework
directories and the nearest lockfile up to the repository boundary. It reports
up to 48 conventional task names and 48 TypeScript configs, prioritizing
exact tasks and `tsconfig.json`. Omissions mark the report partial.
`design_candidates` reports `.docs/DESIGN.md` then `DESIGN.md` at the
package root and again at the Git root when different. It also reports
conventional theme/token files and common control roles from at most 128
entries per known UI directory. These are filename clues. Check aliases,
workspace libraries, custom names and actual consumers before concluding
that a component is missing. The helper skips
script execution, environment access, networking, recursive scans and writes.
Its JSON omits dependency versions and sources, script bodies, URLs, arbitrary
component settings and source contents.

Treat malformed manifests as failures and evidence limits as unresolved.
Confirm the active renderer, routes, component system and behavior from
imports, providers, configuration, call sites, tests and the running UI.
