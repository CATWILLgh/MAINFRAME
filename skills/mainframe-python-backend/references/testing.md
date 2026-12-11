# Python backend testing

Use `mainframe-testing` for TDD, cost, authority and local/CI decisions.
Reuse project runners, fixtures, factories, async plugins and framework clients.

- Test pure rules directly. For HTTP, exercise production validation,
  authentication, authorization, middleware, dependency injection and
  serialization through the framework.
- Exercise transaction, locking, constraint and migration behavior on the
  actual engine. Use real queue delivery or process lifecycle only where
  those semantics matter. Run ASGI lifespan for startup and shutdown.
- Control concurrency with events or barriers. Assert the resulting
  invariant and clean up tasks, contexts, sessions and other resources.
- Keep fixtures minimal and synthetic. Preserve assertions and verify that
  mocks and snapshots expose relevant contract failures.

Run the focused proof and nearest fast checks. Identify any missing evidence.
