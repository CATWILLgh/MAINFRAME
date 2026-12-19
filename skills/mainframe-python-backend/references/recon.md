# Reconnaissance

Reuse current evidence. If wiring remains unclear, inspect directly or run
`python3 <skill-path>/scripts/recon.py <package-root>` for the affected
package. Avoid home directories and unrelated workspaces. The helper checks
bounded manifests and conventional paths without importing the app, running
package commands, reading environment variables, networking or writing files.
It lists up to 48 literal script names. Check omissions at the source.

- Treat `status: invalid` as a manifest failure. Resolve `status: partial`
  or other limitations with existing tools. If `tomllib` is missing, inspect
  TOML manually without installing a parser.
- If no manifest is recognized, check the root. Legacy `setup.py`, `setup.cfg`,
  Pipfile or requirements files may establish a package without `pyproject.toml`.
- Confirm declared signals against installed versions, imports, registration,
  effective configuration, generated owners, entrypoints, callers and tests.
  Multiple listed frameworks can serve different paths.
