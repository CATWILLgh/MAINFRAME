# Credentials index

Keep the local catalog `shared/credentials/credentials-index.md` ignored by Git.
Store only service metadata and credential references here. Keep all values
(passwords, tokens, private keys, cookies, recovery codes) outside the repository.
Use `mainframe-secret` or native authentication for delivery.

Credential names used with `mainframe-secret` must match `[A-Z_][A-Z0-9_]*`.

## Servers

<!--
### <service name>

- Purpose:
- Environment:
- Address:
- Access:
- Credentials:
  - `SERVICE_NAME_PASSWORD`
- Notes:
-->

## APIs and external services

<!--
### <service name>

- Purpose:
- Dashboard:
- Credentials:
  - `SERVICE_NAME_API_KEY`
- Notes:
-->

## Git and package registries

<!--
### <provider>

- Account:
- Native authentication:
- Credentials:
  - `PROVIDER_TOKEN`
- Notes:
-->
