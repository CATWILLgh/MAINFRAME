# Official source map

Reviewed 2026-10-09. Stable and master move. Verify flags and requests with
the observed server release, installed CLI help and server Swagger UI.

| Question | Primary source |
| --- | --- |
| CLI authentication/environment | [Environment variables](https://argo-cd.readthedocs.io/en/stable/user-guide/environment-variables/) |
| CLI flags and operation support | [Command reference](https://argo-cd.readthedocs.io/en/stable/user-guide/commands/argocd/) |
| REST authorization and Swagger discovery | [API docs](https://argo-cd.readthedocs.io/en/stable/developer-guide/api-docs/) |
| Release-specific request/response schema | [Upstream Swagger](https://github.com/argoproj/argo-cd/blob/master/assets/swagger.json) at the matching release tag |
| Application namespace vs destination namespace | [Applications in any namespace](https://argo-cd.readthedocs.io/en/stable/operator-manual/app-any-namespace/) |
| Least-privilege actions/object identity | [RBAC](https://argo-cd.readthedocs.io/en/stable/operator-manual/rbac/), [security](https://argo-cd.readthedocs.io/en/stable/operator-manual/security/) |
| Automation, pruning and rollback limits | [Automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) |
| Resource recreation and data protection | [Sync options](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/) |
| Generated-app ownership | [ApplicationSet modification](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Controlling-Resource-Modification/), [deletion](https://argo-cd.readthedocs.io/en/stable/operator-manual/applicationset/Application-Deletion/) |
| Ordering and partial-sync limits | [Phases and waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/), [selective sync](https://argo-cd.readthedocs.io/en/stable/user-guide/selective_sync/) |

Resolve targets and authority independently of examples. Argo Workflows,
Rollouts and Events have separate CLI and API contracts.
