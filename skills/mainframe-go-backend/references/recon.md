# Reconnaissance

Check the owning `go.mod`, effective `go.work`, toolchain settings and project
instructions before running package commands. For unclear selection use
process-scoped
`GOTOOLCHAIN=local go env GOMOD GOWORK GOVERSION GOOS GOARCH` from the package
root for discovery without automatic toolchain downloads. This observes the
bundled toolchain, not the normally selected or deployed version, process wiring,
or build tags. If versions conflict, report the mismatch and continue static inspection.
Do not implicitly install a toolchain.
Keep `go list` bounded and avoid module downloads or rewrites unless authorized.
See the official [toolchain selection contract](https://go.dev/doc/toolchain#select).

Trace from the actual `cmd/...` entrypoint, service constructor, router or
worker registration, and process command into the affected package. Locate
interfaces with both their implementations and construction sites. Check build
constraints, generated-file headers, `replace` directives, embedded files, and
platform-specific variants before choosing an owner.

For data or integration behavior, identify the concrete driver/client,
transaction owner, timeout source, retry layer, and focused test infrastructure.
For concurrency behavior, identify every goroutine and scarce resource retained
across the operation. Resolve ambiguity from the actual callers.
