# Verification boundaries

Keep local tests in-process with a fake OIDC provider. Add verified isolated
local PostgreSQL only for relational behavior. Use CI or an authorized test
environment for real Keycloak, containers and browser integration. Never probe
production by default.

| Guarantee | Evidence to obtain |
| --- | --- |
| Login correlation | Valid code flow; wrong/missing state or nonce, expired/replayed transaction, wrong PKCE, concurrent tabs and callback on another replica |
| Token trust | Invalid signature/algorithm, missing ID token, wrong/case-altered issuer, audience/azp failures, expired token, UserInfo subject mismatch, key rotation |
| Identity safety | Same username/different subject cannot link; same subject/different issuer stays separate; explicit linking checks, concurrent JIT, disabled local user |
| Roles | Missing, malformed or unmapped groups deny by default. Verify explicit policy, full-path/case collisions; explicit precedence; invalid role rejected; no silent privilege union or recovery-admin linking |
| Session lifecycle | Session regeneration, refresh handling, replay, logout and defined offboarding/role-change delay; no credentials in redirects or logs |
| Settings | Unauthorized/CSRF requests rejected; keep/replace/clear secret; validation, stale revision, failed save, persisted disable and replica consistency |
| Diagnostics | Draft does not persist; blocked targets/redirects, timeout, bad TLS, oversized discovery, issuer mismatch; partial result never reported as full login success |
| UX | All states in the interface contract, actual controls/persistence, local login preserved, inaccessible admin routes, localized callback errors |

A fake provider should assert PKCE challenge/verifier correspondence and nonce,
not merely that fields are nonempty. Use synthetic keys/accounts; do not commit
live realm exports, cookies, secrets, tokens or user profiles.

In the authorized Keycloak test environment, verify client authentication type,
standard authorization-code flow, PKCE configuration, exact redirect URIs and the
group mapper/claim source against the installed version's docs. Do not enable
password grants or service accounts just to make a diagnostic pass. Request only
necessary scopes and expose group membership only to the client that needs it.

For live acceptance check browser login, unmapped access under policy and any
configured recovery login. Exercise group changes and local deactivation only
with authority for those effects. Separate login-time updates from the
verified deadline for existing-session revocation. Test the public proxy origin
and multiple replicas where deployed. Keep synthetic/mock, CI and live results
separate, including any operator action that remains unperformed.
