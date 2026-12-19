---
name: mainframe-argocd
description: Argo CD Applications and ApplicationSets, GitOps ownership, sync, drift, rollback and deletion. Excludes Argo Workflows.
---

# Operate Argo CD against an explicit target

Use the project's release runbook. Keep diagnosis read-only. Verify authority
for release, pruning, deletion, access changes or cluster repair separately.
When a target, permission or recovery path is unclear, continue safe inspection
and withhold only the affected action.

## Identify what will actually change

Before contact verify authority, environment, API server and transport,
including the remote owner behind contexts, localhost, forwards or aliases.
Use narrow authorized reads to establish these facts before changes.

- Observed client and server versions.
- Application name **and its metadata namespace**, AppProject, destination
  cluster identity and workload namespace. Resolve each namespace independently,
  even if the names match.
- Source repository/path or chart, requested revision, and all sources/overrides
  for a multi-source Application.
- Configuration owner (Git, parent Application, ApplicationSet or explicitly
  unmanaged Application), automated sync, self-heal, prune, sync options and
  pending operation.

Treat uncertain targets as shared. Keep identity consistent across CLI and REST.

## Load the relevant reference

| Decision | Read |
| --- | --- |
| Connect, authenticate, inspect an app or invoke bounded CLI commands | [CLI](references/cli.md) |
| Build authenticated REST requests, interpret errors or handle uncertain outcomes | [API](references/api.md) |
| Configure GitOps, sync, diagnose drift, recover or remove an app | [Operations](references/operations.md) |
| A version-sensitive flag, schema or behavior | [Official sources](references/sources.md), then the target release documentation/help |

Use `mainframe-secrets` for credential delivery, `mainframe-curl-requests` for
raw curl transport, and `mainframe-infrastructure` for deployment coordination.
Use `mainframe-k3s` for Kubernetes workload handoff or K3s cluster issues.

## Separate inspection from deployment

Inspect only the app and fields needed. Do not dump CLI config, tokens,
repository/cluster credentials, Secret manifests, full parameter values or
unreviewed logs. Generated manifests and diffs may also contain sensitive data.

Review the exact app, revisions, affected resources, rendered diff, hooks,
migrations, deletion and data effects, required access, recovery and acceptance.
A merge or push to a watched source can deploy automatically. Verify release
authority before triggering it. Preview alone cannot establish hook safety.

Correct the declarative owner. Never patch generated children, select all apps,
force, replace, skip checks, prune or strip finalizers as generic recovery.

## Prove the requested result

Match the operation and resolved revisions to the release. Verify terminal
result, sync, health, live resources, images and application behavior separately.
A timeout or disconnect can hide accepted work and a failed sync can have
partial effects. Reconcile operation state and live effects before any further
write, including a retry, migration hook, deletion or rollback.

Report the target, action, revisions, evidence and gaps. For plans or diagnosis,
say explicitly when no release occurred.
