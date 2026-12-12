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

Trace promotion from source ref through CI to deployed artifact. Verify
triggers and effects before pushing. Environment names alone cannot select a ref.

For long releases, separate qualification time from downtime. Reuse valid
checks and [recovery points](data-stores.md#own-the-backup-lifecycle).
Before repeating costly work, identify what failed or changed and which
stage must rerun. Keep required gates. Report the active stage, observed
progress and risk to the agreed window while alternatives remain viable.

CI/CD parsing does not prove runner permissions, secrets, protected-branch
behavior, artifact publication, or deployment. A health endpoint does not by
itself prove the product workflow. A deployment rollback does not restore
deleted data.

Report each unverified guarantee and the missing evidence. Follow the
[map contract](infrastructure-map.md) after verified topology changes.
