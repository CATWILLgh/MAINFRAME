---
name: mainframe-k3s
description: K3s cluster design, install, troubleshooting, security, upgrade, or recovery. Covers networking, storage, and datastore backups.
---

# Operate K3s with evidence

Resolve the intended outcome, environment, cluster, versions, datastore, node
roles and affected workload. Verify the API endpoint and node identities without
printing credentials. Local CLI, kubeconfig, loopback and SSH tunnels can target
shared clusters. Resolve material gaps before acting.

Use `mainframe-infrastructure` for the project map and cross-service work,
`mainframe-secrets` for credentials. Reuse verified authority for the target.

## Load the relevant method

| Decision | Read |
| --- | --- |
| Choose topology, provision nodes, join servers or preserve configuration | [Topology and installation](references/topology-installation.md) |
| CNI, DNS, ingress, ServiceLB, registry or connectivity failure | [Network and components](references/network-components.md) |
| Access control, hardening, certificates or encryption | [Security](references/security.md) |
| Persistent data, backup, disaster recovery or rollback | [Data and recovery](references/data-recovery.md) |
| Upgrade, drain, capacity or incident investigation | [Operations](references/operations.md) |
| A flag, version gate, compatibility decision or missing detail | [Official source map](references/sources.md), then the applicable live documentation |

Verify flags and compatibility against the installed binary and matching release
docs. Inspect actual configuration before applying examples or channel defaults.

## Make the result reviewable

For a design, explain the selected topology, failure tolerance, data durability,
resource/network assumptions, and alternatives that materially change cost or
risk. For a change, identify its configuration owner, exact targets, expected
impact, recovery path and bounded verification. Preserve unrelated settings and
existing GitOps or configuration-management ownership.

Withhold actions missing target identity, permission or necessary recovery.
Continue authorized work. Never use uninstall, killall, cluster reset, forced
eviction or data-directory deletion for routine troubleshooting.

Verify the affected path across API, nodes, DNS, networking, ingress, application
and persistent data as relevant. A snapshot listing cannot prove recovery, and
node readiness cannot establish application availability. Report observations,
gaps and the exact next action for any blocker.
