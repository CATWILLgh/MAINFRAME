# Stack reconnaissance

Reuse current evidence. If wiring remains unclear, inspect directly or run
`node <skill-path>/scripts/recon.mjs <package-root>` with the explicit
affected package. This read-only helper checks bounded package metadata and
ancestors for repository and lockfile boundaries. It does not search for a
package, execute scripts, inspect environment variables or secret files, use
the network or write files.

Manifest reads stop at 1 MiB. Treat `metadata_omissions` and `tsconfig_error`
as unresolved evidence. Check declared dependencies against installed versions,
the lockfile and imports. Resolve compiler options against extended configuration
and the actual compiler.

If the helper is unavailable, inspect the relevant evidence directly.

- Find the nearest `package.json`, workspace, lockfile, package manager,
  Node.js/TypeScript versions, module format and compiler settings.
- Trace the registered framework, entrypoint, target and Next.js router.
  Confirm which persistence, migrations, validation, authentication, queues,
  realtime, storage, cache and observability systems serve this path.
- Locate package scripts and test configuration for that path.
