# Data, state, and forms

Keep the current fetching and state mechanisms. Use local or URL state
where appropriate. Avoid a new cache or global store for one local need.

Give each fact one owner. Avoid copying remote snapshots into another global store. An optimistic value or form draft may diverge only with an explicit reconciliation path. Include every parameter that changes a result in its cache identity without leaking state across users or tenants.

Define cancellation, retry, pagination, invalidation, freshness, optimistic rollback, and conflict behavior from the product contract. Never show durable success before the authoritative operation succeeds.

Use native controls and the simplest established form model that faithfully covers the interaction. Keep visible labels, programmatic descriptions and errors, keyboard submission, duplicate-submission prevention, server field-error reconciliation, and preservation of entered values after recoverable failure.

Use client validation for feedback and server rules for protected operations.
Reuse the project's validator for uncertain runtime data. Static types and
assertions alone cannot establish validity.
