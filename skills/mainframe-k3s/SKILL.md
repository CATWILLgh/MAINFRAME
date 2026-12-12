---
name: mainframe-k3s
description: Kubernetes workload rollouts, availability and troubleshooting, including Helm and Kustomize. K3s cluster design, installation, networking, storage, security, upgrades, datastore backup and recovery.
---

# Kubernetes workloads and K3s operations

Resolve the outcome, environment, cluster, namespace, versions and workload.
Verify the API endpoint without printing credentials. Local CLI, kubeconfig,
loopback and SSH tunnels can target shared clusters. For cluster work verify
the distribution, datastore, node identities and roles before using K3s procedures.

Use `mainframe-infrastructure` for release checks, project maps and cross-service work,
`mainframe-secrets` for credentials. Reuse verified authority for the target.

## Load the relevant method

| Decision | Read |
| --- | --- |
| Deploy or roll back an application, investigate lost traffic or stalled Pods | [Workloads](references/workloads.md) |
| Choose topology, provision nodes, join servers or preserve configuration | [Topology and installation](references/topology-installation.md) |
| CNI, DNS, ingress, ServiceLB, registry or connectivity failure | [Network and components](references/network-components.md) |
| Access control, hardening, certificates or encryption | [Security](references/security.md) |
| Persistent data, backup, disaster recovery or cluster rollback | [Data and recovery](references/data-recovery.md) |
| Node upgrade, drain, capacity or cluster incident | [Operations](references/operations.md) |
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
