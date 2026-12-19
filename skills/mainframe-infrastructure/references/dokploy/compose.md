# Dokploy Compose and Stack resources

Resolve whether the resource uses Docker Compose or Docker Stack/Swarm. Validate
the actual Compose file with the applicable engine and inspect source, project
name, environment interpolation, secrets, mounts, networks, ports, health
checks, and persistent data before changing it.

Locate the configuration in Dokploy, a provider or a repository. Check whether
source updates preserve local files and relative bind mounts. Verify source and
deployment behavior for the target version.

Environment values stored by the platform are not necessarily injected into
containers unless the Compose file references or loads them. Inspect the
rendered configuration without exposing secret values.

Before mutation, obtain the live schemas for the exact Compose operation and
identify every affected service. Track asynchronous deployment
to completion. Inspect relevant logs and verify each changed service and
the routed product contract.

Treat stop, rebuild, queue cancellation, container removal, volume changes, and
Stack topology changes according to [safety.md](safety.md).
