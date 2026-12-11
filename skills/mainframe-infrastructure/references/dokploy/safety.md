# Dokploy safety

Use actual effects to determine scope.

- access loss: API keys, users, SSO, Git providers, registries, SSH keys;
- shared infrastructure: servers, clusters, queues, Traefik, Redis, platform
  settings;
- data loss or cascade: projects, environments, applications, Compose stacks,
  databases, volumes, destinations, certificates, and backups;
- downtime: stop, reload, rebuild, redeploy, queue cancellation, process kill;
- routing and trust: domains, ports, redirects, TLS, certificates;
- recovery: restore and rollback operations that replace current state.

Reads are not automatically safe to disclose. Logs, environment views, API
specifications, and resource responses can contain credentials or private data.

Apply the [mutation checks](../dokploy.md#discover-the-live-contract) to the
resource and its hierarchy. Enumerate affected children and consumers before
a possible cascade. Authority for a child excludes siblings and does
not extend to a parent, environment or instance. Establish recovery for the
affected data separately from deployment rollback. Verify undo and dry-run
support before relying on either for deletion. After reconciliation, check
service and user-facing behavior.
