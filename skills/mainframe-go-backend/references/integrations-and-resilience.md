# Integrations and resilience

Use the established client and inject the narrow transport or endpoint needed
for tests. Build requests with the caller's context, set bounded operation and
transport timeouts, close response bodies, validate status and content type,
limit reads and validate remote schemas before they enter business logic.
Call derived context cancel functions on every exit or transfer ownership.
Release per-attempt resources before retrying.

Classify operations by replay safety. Retry safe reads only with a bounded
policy, backoff/jitter as appropriate, rate-limit handling, and a termination
condition. For mutations, use the provider's stable idempotency identity when
available. A timeout, connection loss, HTTP 408, or server error after dispatch
can leave acceptance unknown. Reconcile before marking success or resending.

When duplicate external effects are materially harmful, persist admission or an
attempt identity before dispatch. Retain `pending` or `unknown` across rollback
and restart, fence later sends, and require an authorized compare-and-set
reconciliation against current business state. Commit confirmed outcome,
business-state change, and audit together. Keep simulated crash recovery
separate from an actual process-kill test and local mocks separate from live
provider acceptance.

Keep provider-specific payloads, pagination, errors, and credentials behind an
adapter. Normalize only supplied facts. Preserve unknown states. Store raw payloads only for a defined
diagnostic or audit need with an explicit retention and privacy boundary.

For rate gates, caches, and circuit breakers, define sharing scope, key identity,
clock source, cancellation, persistence, and multi-process behavior. Process
memory is not a distributed guarantee.
