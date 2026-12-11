# Project infrastructure map

`.agents/infrastructure.json` is the shared, project-owned, non-secret map of
current environments. It reduces repeated discovery but never replaces live
checks or grants authority.

## Contract

- `schemaVersion` is `1`.
- `environments` is keyed by stable human-readable environment identifiers.
- Each entry records `purpose`, `platform`, `deployment`, `resources`,
  `credentialRefs`, `references`, `approvalRequired`, `lastVerified`, and
  optional short `notes`.
- `credentialRefs` contains names or native access aliases only. Never store
  values, password-bearing DSNs, keys, cookies, or authorization headers.
- Each reference has a short `purpose` and a repository-relative `path` that
  resolves inside the project and exists.
- Prefer stable aliases and platform resource identifiers over transient
  addresses. Store an address only when it is itself the durable identifier.
- `approvalRequired` highlights operations whose authority must be present in
  the active task. It neither grants authority nor requires asking twice when
  the task already supplies it.
- `lastVerified` is an ISO date or `null`. Update it only after every material
  fact in the environment entry has been verified. A partial check may correct
  individual facts but must preserve the date.
- `notes` contains concise exceptional facts, not procedures or chronology.

Validate and preserve an existing map. For a new one, replace every example
value. After a verified change, update only affected facts within editing
authority and validate new reference paths. Otherwise return exact proposed
corrections. Keep procedures in project runbooks and history in Git.
