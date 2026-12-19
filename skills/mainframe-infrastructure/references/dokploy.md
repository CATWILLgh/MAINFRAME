# Dokploy operations

Resolve the instance through stable non-secret project metadata and the central
credential index. Current Dokploy API documentation uses an `x-api-key` header,
but verify authentication and endpoint behavior for the target version. Use
`mainframe-secrets` for value delivery and `mainframe-curl-requests` for bounded
HTTP mechanics.

## Discover the live contract

The target instance may expose its OpenAPI document through
`GET /api/settings.getOpenApiDocument`. Prefer extracting only the required
path, method, parameters, request schema, response schema, and error behavior
outside model context. Do not load a large authenticated specification or raw
environment response into the conversation. Filter logs, metadata, specs and
environment responses for private data before displaying even short excerpts.

For a mutation, reuse verified facts about instance, version, project,
environment, resource IDs and schema. Resolve gaps through bounded reads and
official documentation. Check authority, impact, recovery and success criteria
against actual endpoint effects regardless of HTTP method. Send one bounded
request with protected credentials. Track asynchronous work to terminal state
and re-read the resource. Reconcile uncertain outcomes before any retry.

## Load the requested operation only

- Application source, build, configuration, and deployment:
  [applications.md](dokploy/applications.md)
- Docker Compose or Stack resources: [compose.md](dokploy/compose.md)
- Managed databases: [databases.md](dokploy/databases.md)
- Domains, ports, redirects, and TLS: [domains-tls.md](dokploy/domains-tls.md)
- Database, volume, platform backups, and rollback:
  [backups.md](dokploy/backups.md)
- Deployment, build, remote, or cluster servers: [servers.md](dokploy/servers.md)
- Any disruptive, destructive, access-changing, or recovery operation:
  [safety.md](dokploy/safety.md)

For an operation outside these guides, use the current API specification and
official documentation rather than inventing an endpoint or copying an old
payload.

See the official [API](https://docs.dokploy.com/docs/api) and
[platform documentation](https://docs.dokploy.com/docs/core).
