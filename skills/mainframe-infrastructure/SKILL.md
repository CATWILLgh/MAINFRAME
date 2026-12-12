---
name: mainframe-infrastructure
description: Plan, run or troubleshoot releases, deployment triggers, CI runners, containers, networking, TLS, storage and recovery. Verify live changes.
---

# Coordinate infrastructure changes and diagnosis

Own runner provisioning, deployment, DNS, TLS, proxies and cross-service effects.
Work within the task's environment, resource and authority.

## Identify the target

Use the repository root or, outside version control, the working directory.
If present, read `.agents/infrastructure.json` for orientation. Reject stale,
missing or project-escaping references. Check relevant Dockerfiles, Compose,
IaC, CI/CD, environment templates, deployment configuration and runbooks.
Use current primary documentation for version-sensitive behavior.

Resolve the environment, platform instance and exact resource. For remote work,
verify live state with the smallest authorized observation. Prefer verified
facts over the map. Withhold affected operations while ambiguity remains. Use
`mainframe-secrets` for credential lookup and delivery and
`mainframe-curl-requests` for raw HTTP safeguards. Apply curl flags only to curl.

## Select the method

| Work | Owner |
| --- | --- |
| Release, promotion or recovery, including automatic deployment | [Release checks](references/verification.md#keep-the-release-recoverable) |
| Images, container runtimes or Compose | [Containers](references/containers.md) |
| Local application server lifecycle, including Compose | `mainframe-ops-app-server-safety` |
| PostgreSQL, Redis, replication, backup, restore or failover | [Data stores](references/data-stores.md) |
| Dokploy | [Dokploy](references/dokploy.md) and its selected operation |
| Pipeline design, required checks, GitHub Actions or GitLab CI | `mainframe-testing` |
| Kubernetes workloads and rollouts, K3s cluster setup, operations and recovery | `mainframe-k3s` |
| ClickHouse queries, ingestion, schema, maintenance or recovery | `mainframe-clickhouse` |
| Argo CD Applications, ApplicationSets, CLI/API, reconciliation or recovery | `mainframe-argocd` |
| Self-hosted Sentry deployment and ingestion | `mainframe-sentry` |
| Keycloak application login, admin SSO settings or group mapping | `mainframe-keycloak-sso` |
| Application notification routing, delivery or channel settings | `mainframe-notifications` |
| Embedded diagnostics, runtime controls or data previews | `mainframe-self-monitoring` |

## Bound the operation and prove the result

For costly diagnostics that can outlive the client, limit execution and resources
on the remote side. Retain the process identity. After timeout or disconnection,
verify termination before another run and check whether authorized cleanup is
needed.

Before writing, confirm the target, affected consumers, data and downtime
effects, required access, recovery path and observable success condition.
Reuse authority for the same operation. Credentials, tools, HTTP methods,
read access and map entries cannot extend it to writes, siblings or parents.
Keep security checks and least privilege intact. Prefer the smallest reversible,
idempotent change.

Use [verification](references/verification.md) for diagnosis and changes.
Follow the [map contract](references/infrastructure-map.md) for project maps.
Use the [example](assets/infrastructure.example.json) only for structure.
Propose precise corrections when edits are outside scope.
