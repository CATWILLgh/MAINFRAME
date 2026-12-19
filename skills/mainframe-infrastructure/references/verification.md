# Infrastructure verification

Choose the smallest checks that prove the affected guarantee. Start services,
install validators, deploy, contact production or update snapshots only when
required and authorized.

- Validate edited configuration with native tools. Render, plan, diff or
  dry-run before mutation when faithful. Build affected artifacts when
  checking buildability.
- After authorized changes inspect the exact resource and relevant health,
  logs, metrics, routes, certificates, storage or database state. Exercise
  the user route for networking, identity and managed-service changes.
- Test required recovery or rollback where safe and authorized.

Treat syntax, command exit status, API acceptance, asynchronous completion,
resource health and user-facing behavior as distinct evidence.

Trace inbound callbacks from provider to receiver within agreed exposure.
Internal requests prove only the internal route. Report untested provider delivery.

CI/CD parsing does not prove runner permissions, secrets, protected-branch
behavior, artifact publication, or deployment. A health endpoint does not by
itself prove the product workflow. A deployment rollback does not restore
deleted data.

Report each unverified guarantee and the missing evidence. Follow the
[map contract](infrastructure-map.md) after verified topology changes.

## Keep the release recoverable

1. Before a push, merge, retry or sync, trace the ref through CI and any
   watched source to the target, artifact and deployment owner. Verify release
   authority. Environment names alone cannot select a ref. Serialize competing
   writers through handoff and recheck the intended revision after waiting.
2. Build and qualify before downtime. Preload images where feasible.
   Reuse valid checks, tested artifacts and suitable
   [recovery points](data-stores.md#own-the-backup-lifecycle). Preserve
   required gates and any consistency point required after writes stop.
   Use `mainframe-testing` for CI retries and migration safety.
3. Check version overlap with `mainframe-k3s` for Kubernetes and sync order
   with `mainframe-argocd` for Argo CD. Before interruption agree on scope,
   deadline and recovery owner. Secure approvals early or have the required
   approver present. Use an authorized runner, host or controller that can
   finish or recover without this chat or laptop. Require observable progress
   and a time limit for each critical phase. Withhold disruption until this
   is feasible. Reserve recovery time before irreversible steps.
4. Start bounded sampling of an authorized read through the user entry point
   before the first change. Check status, content, latency and served version
   where observable. Continue through handoff and recovery.
5. Keep compatible versions serving. Fence only incompatible writers, including
   workers, and settle in-flight work. Preserve safe reads. Report stalled
   phases and window risk while recovery remains possible.

Record failures and the largest sampling gap. Separate observed disruption
from CI and rollout time. A gap in coverage leaves continuity unverified.

On failure or lost contact, reconcile active operations, applied data changes
and traffic before retry or rollback. Resume only missing safe steps. Verify
the intended serving version, writes, workers and reconciliation policy.
Name any remaining restriction and who can lift it.
