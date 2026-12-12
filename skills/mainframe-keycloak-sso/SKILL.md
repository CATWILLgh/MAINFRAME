---
name: mainframe-keycloak-sso
description: Keycloak OIDC application login, admin settings, group-to-role mapping, account linking, and sessions. Excludes server deployment and theming.
---

# Keycloak SSO integration

Connect corporate login and its admin controls to the app's existing sessions,
users, authorization, roles, settings, navigation, localization and design.
Check public origin, proxies and tests. Reuse a maintained OIDC library for the
actual architecture. Keep client secrets on a trusted backend, never in a public
browser client. Avoid custom JWT cryptography.

Verify authority for production IAM changes, account linking, deployment and
access changes. Reuse JIT provisioning, linking, role precedence, local login
and session revocation policies. Ask only for unresolved access decisions. For new
integrations default to disabled SSO, exact group matching and denial when no
mapping grants access. Never silently grant a default role or merge accounts.

## Choose by decision

- [Protocol and identities](references/protocol.md): callbacks, tokens, account
  linking, authorization, multi-instance operation and lifecycle.
- [Settings and API](references/settings.md): storage, secret updates, safe
  connection diagnostics and configuration transitions.
- [Admin and login UX](references/interface.md): the required screen, visible
  states, mapping editor and functional acceptance, in the app's own style.
- [Verification](references/verification.md): negative cases, browser acceptance
  and the boundary between mock evidence and an actual Keycloak login.
- [Primary sources](references/sources.md): current contracts to consult when
  selecting a library or resolving version-sensitive behavior.

Use the relevant backend/frontend method for implementation and
`mainframe-testing` for its local/CI boundaries. Use `mainframe-infrastructure`
for an authorized deployment or proxy change and `mainframe-secrets` for actual
credential delivery; public documentation work needs no credentials.

## Verify the login flow

For repairs check affected contracts. For full integration connect discovery,
start, callback, identity resolution and app sessions to
the admin settings and role editor. Use project migrations with uniqueness
and race handling. Before migration plan rollback that preserves existing
users. Keep recovery login separate from SSO privileges.

Draft tests never save or activate settings. Apply saved revisions, including
enablement, consistently across instances. Finish login under its starting
revision or reject it as stale. Never mix realms or secrets.

Exercise real controls and login states with synthetic data. Report observed
security and UI behavior, unresolved policy and remaining operator actions.
Separate mock and connection checks from live Keycloak acceptance.
