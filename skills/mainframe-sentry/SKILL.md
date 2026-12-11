---
name: mainframe-sentry
description: Operate or troubleshoot self-hosted Sentry, including install, upgrade, recovery, and event ingestion. Excludes application SDK work.
---

# Operate self-hosted Sentry

Identify environment, host, release/commit, deployment owner, topology,
overrides, persistent storage, public URL and authority. Check scope for
deployment, destructive maintenance, event submission and alert recipients.

Use the maintained Docker Compose distribution for ordinary deployments.
Preserve existing Kubernetes and custom installations and their procedures.
Determine capacity and availability from workload and storage evidence.
Minimum hardware and successful startup cannot establish either.

## Read for the current decision

| Task | Reference |
| --- | --- |
| Choose errors-only/full features, external infrastructure, or air-gap/egress policy | [Deployment choices](references/deployment-choices.md) |
| Install, size, upgrade, back up, restore, or move a deployment | [Lifecycle](references/lifecycle.md) |
| Configure TLS/proxy/email, diagnose missing events, inspect queues or manage retention | [Operations](references/operations.md) |

Verify commands, hard stops, services and settings against the deployment's
release, tooling and docs. Only for the Compose distribution, match the
`getsentry/self-hosted` tag and keep images compatible with its Compose file.

## Work against the correct evidence

- Use the deployment's existing configuration and backup owners. Inspect selected
  non-secret fields; full environment, Compose expansion, logs and event payloads
  can expose credentials or personal data.
- Separate configuration health, service health, ingestion, processing and query
  visibility. A login page, `/_health/` response or accepted envelope proves only
  its own boundary. Validate the behavior the user actually needs.
- Before migrations or storage changes, establish the recovery point and which
  data it covers. A Sentry configuration export is not a backup of event history.
  Rollback may require restoring data as well as old images.
- Diagnose failures before changing state. Queue offset resets, topic deletion,
  volume removal and blind installer retries can lose data or repeat migrations.
  An interrupted operation requires inspection of its partial result first.

Finish with the exact target/release, changes or diagnosis, observations that
support the result and remaining gaps. For a plan, give the next executable
step and its prerequisites without claiming a live installation was tested.

Official orientation: [self-hosted documentation](https://develop.sentry.dev/self-hosted/)
and [release repository](https://github.com/getsentry/self-hosted).
