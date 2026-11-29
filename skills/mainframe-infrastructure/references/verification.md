# Infrastructure verification

Select the smallest observation that proves the changed infrastructure
contract. Do not start infrastructure, install validators, deploy, contact
production, update snapshots, or widen scope solely to satisfy a ritual.

Use the applicable layers:

- parse or validate edited configuration with the provider's native tool;
- render configuration, plan, diff, or dry-run before mutation when faithful;
- build an image or artifact when buildability is the changed guarantee;
- observe the exact live resource after an authorized apply;
- inspect health, logs, metrics, routing, certificates, storage, or database
  state according to the guarantee;
- exercise the user-facing route when networking, identity, or managed-service
  integration is part of the change;
- verify rollback or recovery when the change depends on it and the authorized
  environment permits a safe test.

Treat syntax, command exit status, API acceptance, asynchronous completion,
resource health, and user-facing behavior as distinct evidence. One does not
substitute for the others.

Before relying on an inbound provider callback, identify the permitted route
from the sender to the receiver. A successful request from inside the network
only verifies that internal route. If provider-side delivery cannot be tested
within scope, report it as unverified and preserve the agreed exposure boundary.

Before promoting a revision, trace the project's actual route from the source
branch through CI to the deployed artifact. Confirm which ref triggers each
external effect before pushing. An environment name alone does not establish
that its namesake branch should be pushed or deployed.

CI/CD parsing does not prove runner permissions, secrets, protected-branch
behavior, artifact publication, or deployment. A health endpoint does not by
itself prove the product workflow. A deployment rollback does not restore
deleted data.

If required evidence is unavailable within scope, report the exact unverified
guarantee. After verified topology changes, update only checked map facts and
validate every newly referenced runbook path. Preserve `lastVerified` when the
environment entry was only partially checked.
